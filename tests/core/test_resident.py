"""The optional resident engine (#427): an opt-in holder process that keeps
the ASR model loaded between dictation sessions, served over local Unix IPC.

The contract under test, settled in the #427 design decision (2026-12-23):

- off by default (``resident_engine = false``); Linux/POSIX-only — an
  unsupported platform gets a ``config_warnings()`` entry naming the key,
  never a value; every registered engine is a valid holder engine
  (maintainer decision 2026-12-28, recorded on #427);
- the holder owns its own lock/pid pair (``resident.pid`` + ``resident.lock``
  through the existing ``_acquire_lock`` machinery): a double spawn loses the
  flock and exits quietly — exactly one holder per user;
- the holder applies the irreversible network guard BEFORE it imports the
  inference stack and fails closed (exit, no model load) when the guard is
  unavailable; it runs under strict offline (first-party code, unlike the
  #456 user hook);
- the socket binds only AFTER model load + the throwaway warmup decode:
  socket presence is the warmth signal;
- the idle timer (``holder_idle_s``, default 300 s) ages the holder out —
  process exit, releasing RAM/VRAM completely — but never fires mid-session
  (an open connection pins it) and never mid-request (an in-flight decode
  always completes);
- the holder re-reads its config on every new connection and exits when the
  feature was turned off or engine/model/device changed;
- the session side is best-effort: a warm holder is reused through the
  existing ``prepared=(model, vad)`` seam; a cold one spawns the holder
  without blocking and loads the model locally exactly as today;
- a holder that dies mid-session costs nothing: every proxy failure raises
  ResidentError, which the session's existing transcribe error path turns
  into the in-process CPU fallback;
- IPC is JSON lines over AF_UNIX; audio travels as base64 float32; segments
  serialize exactly the fields the session consumes (segment text/start/end/
  words; word word/start/end); logging is type-only;
- ``tays status`` gains one additive key (#436 pattern) disclosing the
  memory cost — enabled flag, holder pid, MEASURED RSS from /proc, idle
  bound — and the human-readable status prints the same.

Real AF_UNIX sockets under the hermetic tmp state dir exercise the wire
contract; no network, no model download, no real speech anywhere."""

import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import (
    config,
    engines,
    lifecycle,
    models,
    offline,
    resident,
    runtime,
    session_log,
    status,
    system,
)


def _write_user_config(text: str) -> None:
    """Write the hermetic user config file (XDG_CONFIG_HOME is tmp)."""
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def _fp():
    return resident._config_fingerprint(config.load_config())


@pytest.fixture(autouse=True)
def _keep_the_real_guard_out_of_the_test_process(monkeypatch):
    """serve() runs in THIS process, but the guard must not land here.

    offline.enforce() loads a seccomp filter that cannot be removed and sets
    a process-global flag; both outlive the test and the filter is inherited
    by every child process. In production the holder runs in its own
    process, and the repo's own guard tests (tests/privacy/test_offline.py)
    isolate enforce() in a subprocess for the same reason. So the fixture
    makes it a no-op here; the tests that assert the guard's behaviour
    (fail-closed exit 2) patch on top of it."""
    monkeypatch.setattr(offline, "enforce", lambda: None)


# ---- config surface ----------------------------------------------------------


def test_resident_defaults_are_off():
    # The feature is opt-in: off by default, 300 s idle bound (the design's
    # numbers, verbatim).
    assert config.DEFAULTS["resident_engine"] is False
    assert config.DEFAULTS["holder_idle_s"] == 300.0
    cfg = config.load_config()
    assert cfg["resident_engine"] is False
    assert cfg["holder_idle_s"] == 300.0


def test_env_overrides_reach_load_config(monkeypatch):
    monkeypatch.setenv("DICTATE_RESIDENT_ENGINE", "1")
    monkeypatch.setenv("DICTATE_HOLDER_IDLE_S", "42.5")
    cfg = config.load_config()
    assert cfg["resident_engine"] is True
    assert cfg["holder_idle_s"] == 42.5
    # The _env_bool contract (the DICTATE_REPLACE_AT_END pattern): only the
    # documented truthy spellings enable it.
    for raw in ("true", "yes", "on", "TRUE"):
        monkeypatch.setenv("DICTATE_RESIDENT_ENGINE", raw)
        assert config.load_config()["resident_engine"] is True
    for raw in ("0", "false", "no", "off", "maybe"):
        monkeypatch.setenv("DICTATE_RESIDENT_ENGINE", raw)
        assert config.load_config()["resident_engine"] is False


def test_bad_idle_override_warns_by_name_only(monkeypatch):
    # The _ENV_MAP warning contract: the variable and the key are named, the
    # raw value never is; load_config()'s value stands (the default).
    monkeypatch.setenv("DICTATE_HOLDER_IDLE_S", "not-a-number")
    warnings = config.config_warnings()
    joined = " | ".join(warnings)
    assert "DICTATE_HOLDER_IDLE_S" in joined
    assert "holder_idle_s" in joined
    assert "not-a-number" not in joined
    assert config.load_config()["holder_idle_s"] == 300.0


def test_idle_bound_only_tightens_to_the_safe_default():
    # The text_hook_timeout_s pattern (#456 Q2): the bound never disappears —
    # there is no 0-means-forever sentinel, because a forgotten resident
    # holder pinning VRAM forever is a footgun.
    bound = runtime._holder_idle_bound
    assert runtime.DEFAULT_HOLDER_IDLE_S == 300.0
    # Bool values in numeric slots never reach the bound: the config layer's
    # type check already reports them (the _type_expectation contract).
    for bad in (0, -1, float("inf"), float("nan"), None, "x"):
        assert bound(bad) == 300.0
    assert bound(42.5) == 42.5
    assert bound(1) == 1.0
    assert runtime.HOLDER_IDLE_S == 300.0


def test_unsupported_platform_ignores_with_a_warning(monkeypatch):
    # Linux-only feature (flock + AF_UNIX + the process guard): elsewhere the
    # key is ignored with a warning naming the key, never a value. The probe
    # deletes AF_UNIX rather than patching os.name: pathlib dispatches on
    # os.name at CALL time, so patching it to "nt" makes Path() itself raise
    # UnsupportedOperation on this interpreter — a simulation artifact, not
    # the product's behaviour. Dropping AF_UNIX exercises the same
    # ignore-with-a-warning branch of the gate, side-effect free.
    _write_user_config("resident_engine = true\n")
    monkeypatch.delattr(socket, "AF_UNIX")
    warnings = config.config_warnings()
    joined = " | ".join(warnings)
    assert "resident_engine" in joined
    # load_config()'s behaviour is untouched: additive signal only.
    assert config.load_config()["resident_engine"] is True


def test_every_registered_engine_is_a_valid_holder_engine(monkeypatch):
    # Maintainer decision (2026-12-28, recorded on #427): the holder serves
    # every registered engine — the v1 whisper-only warning is gone. Each
    # engine is a valid combination; no resident warning names any of them.
    for name in ("whisper", "granite", "parakeet", "cohere"):
        monkeypatch.setenv("DICTATE_RESIDENT_ENGINE", "1")
        monkeypatch.setenv("DICTATE_ENGINE", name)
        joined = " | ".join(config.config_warnings())
        assert "resident_engine" not in joined


def test_supported_gate_matches_the_platform():
    expected = os.name == "posix" and hasattr(socket, "AF_UNIX")
    assert resident.supported() is expected


# ---- holder lifecycle ---------------------------------------------------------


@pytest.fixture
def holder_lock():
    """Hold the resident flock for the duration of a test."""
    lock = lifecycle._acquire_lock("resident.pid", os.getpid())
    assert lock is not None, "the hermetic state dir must be free"
    yield lock
    lifecycle._release_lock(lock)


def test_the_holder_lock_is_single_instance(holder_lock):
    # flock on the same inode through a second fd is denied: the machinery
    # the holder relies on really is atomic within one user.
    assert lifecycle._acquire_lock("resident.pid", os.getpid()) is None


def _patch_engines(monkeypatch, provider=None):
    """Point engines.get at a stand-in provider; build() fails the test if it
    runs and no provider was given."""
    calls = []

    def fake_get(name):
        calls.append(name)
        if provider is not None:
            return provider
        return SimpleNamespace(
            build=lambda: (_ for _ in ()).throw(AssertionError("build must not run")),
            warmup=None,
        )

    monkeypatch.setattr(engines, "get", fake_get)
    monkeypatch.setattr(models, "_preload_nvidia", lambda: None)
    return calls


def test_serve_exits_quietly_when_the_feature_is_off(monkeypatch):
    # Off by default: serve() is a no-op — no lock contention, no load.
    _patch_engines(monkeypatch)
    assert resident.serve() == 0


def test_serve_loads_a_non_whisper_engine(monkeypatch):
    # Maintainer decision (2026-12-28, recorded on #427): every registered
    # engine is a valid holder engine — granite loads and warms like whisper.
    _write_user_config('resident_engine = true\nengine = "granite"\n')
    loaded = []
    provider = SimpleNamespace(
        name="granite",
        build=lambda: loaded.append("build") or SimpleNamespace(),
        warmup=lambda model: loaded.append("warmup"),
        transcribe_words=None,
        has_word_timestamps=False,
        transcribe=lambda model, audio, prompt=None: "",
    )
    calls = _patch_engines(monkeypatch, provider=provider)
    monkeypatch.setattr(runtime, "HOLDER_IDLE_S", 0.05)
    assert resident.serve() == 0
    assert loaded[:2] == ["build", "warmup"]
    assert calls == ["granite"]


def test_serve_exits_quietly_when_another_holder_owns_the_lock(
    monkeypatch, holder_lock
):
    # The double-spawn race: the loser of the flock exits quietly (0), never
    # loading a model — exactly one holder per user.
    _write_user_config("resident_engine = true\n")
    _patch_engines(monkeypatch)
    assert resident.serve() == 0


def test_serve_fails_closed_without_the_network_guard(monkeypatch):
    # Strict offline is the default: the holder applies the same irreversible
    # guard before importing the inference stack, and exits WITHOUT loading a
    # model when the guard cannot be installed. Type-only logging.
    _write_user_config("resident_engine = true\n")
    _patch_engines(monkeypatch)
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)

    def boom():
        raise RuntimeError("install libseccomp2 (Debian/Ubuntu)")

    monkeypatch.setattr(offline, "enforce", boom)
    assert resident.serve() == 2
    joined = " | ".join(logs)
    assert "RuntimeError" in joined
    assert "libseccomp" not in joined  # type-only: never the message


def test_serve_loads_and_warms_before_the_socket_exists(monkeypatch):
    # Socket presence is the warmth signal: bind happens only AFTER the model
    # load and the throwaway warmup decode (#427 design).
    _write_user_config("resident_engine = true\n")
    _patch_engines(monkeypatch)
    monkeypatch.setattr(runtime, "HOLDER_IDLE_S", 0.2)

    path = resident.socket_path()
    seen = {}

    def build():
        seen["socket_at_build"] = path.exists()
        return SimpleNamespace(transcribe=lambda audio, **kw: ([], None))

    def warmup(model):
        seen["socket_at_warmup"] = path.exists()

    monkeypatch.setattr(
        engines, "get", lambda name: SimpleNamespace(build=build, warmup=warmup)
    )
    assert resident.serve() == 0
    assert seen == {"socket_at_build": False, "socket_at_warmup": False}
    # The holder exited (idle): the socket is gone, RAM/VRAM released.
    assert not path.exists()


def test_serve_records_a_warmup_failure_never_silent(monkeypatch):
    # Best-effort warmup (#427) must not be silent (#553): the holder still
    # binds — dictation is never lost to the holder — but the failure is
    # recorded: the type on the live log, the classified cause on the
    # system log, never the exception message.
    _write_user_config("resident_engine = true\n")
    monkeypatch.setattr(runtime, "HOLDER_IDLE_S", 0.2)
    live = []
    monkeypatch.setattr(session_log, "log", live.append)
    system_lines = []
    monkeypatch.setattr(system, "_log_line", system_lines.append)

    def warmup(model):
        raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")

    monkeypatch.setattr(
        engines,
        "get",
        lambda name: SimpleNamespace(
            build=lambda: SimpleNamespace(transcribe=lambda audio, **kw: ([], None)),
            warmup=warmup,
        ),
    )
    assert resident.serve() == 0
    assert any("warmup failed (RuntimeError)" in line for line in live)
    assert any(
        "GPU runtime library missing or unloadable" in line for line in system_lines
    )
    assert not any("libcublas" in line for line in live + system_lines)


def test_serve_ignores_an_unsupported_platform(monkeypatch):
    # The platform gate runs first: without flock + AF_UNIX the holder never
    # starts, whatever the config says (the same AF_UNIX-dropping simulation
    # the config-gate test uses).
    _write_user_config("resident_engine = true\n")
    monkeypatch.delattr(socket, "AF_UNIX")
    assert resident.serve() == 0


def test_serve_runs_without_the_guard_when_strict_is_off(monkeypatch):
    # strict_offline = false: the user opted out, so the holder skips the
    # guard entirely (enforce never runs) and serves as usual. The provider
    # carries warmup=None: the skip branch of the warmup gate.
    _write_user_config("resident_engine = true\nstrict_offline = false\n")
    calls = []
    monkeypatch.setattr(offline, "enforce", lambda: calls.append(True))
    monkeypatch.setattr(runtime, "HOLDER_IDLE_S", 0.2)
    _patch_engines(
        monkeypatch,
        provider=SimpleNamespace(
            build=lambda: SimpleNamespace(transcribe=lambda audio, **kw: ([], None)),
            warmup=None,
        ),
    )
    assert resident.serve() == 0
    assert calls == []


def test_serve_exits_two_when_the_model_load_fails(monkeypatch):
    # A failed model load exits 2 (the fail-closed code, mirroring
    # engine.main()) and logs the TYPE only — never the message.
    _write_user_config("resident_engine = true\n")
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)

    def boom():
        raise RuntimeError("the model boom")

    _patch_engines(monkeypatch, provider=SimpleNamespace(build=boom, warmup=None))
    assert resident.serve() == 2
    joined = " | ".join(logs)
    assert "RuntimeError" in joined
    assert "the model boom" not in joined  # type-only logging


def test_a_failing_warmup_never_blocks_the_holder(monkeypatch):
    # The throwaway decode is best-effort: a failing warmup is swallowed and
    # the socket still binds — exactly as in run_session's warmup().
    _write_user_config("resident_engine = true\n")
    monkeypatch.setattr(runtime, "HOLDER_IDLE_S", 0.2)
    warmed = []

    def warmup(model):
        warmed.append(model)
        raise RuntimeError("warmup boom")

    _patch_engines(
        monkeypatch,
        provider=SimpleNamespace(
            build=lambda: SimpleNamespace(transcribe=lambda audio, **kw: ([], None)),
            warmup=warmup,
        ),
    )
    assert resident.serve() == 0
    assert len(warmed) == 1  # the warmup really ran — and failed quietly


# ---- the serve loop ------------------------------------------------------------


def _fake_segments():
    return [
        SimpleNamespace(
            text="Hello world.",
            start=0.0,
            end=0.8,
            words=[
                SimpleNamespace(word="Hello", start=0.0, end=0.4),
                SimpleNamespace(word="world.", start=0.4, end=0.8),
            ],
        ),
        SimpleNamespace(text="Tail.", start=0.8, end=1.0, words=None),
    ]


def _serve_thread(model, fingerprint, idle_s, stop=None, provider=None):
    srv = resident._bind_socket()
    result = {}

    def run():
        result["rc"] = resident._serve_loop(
            srv, model, fingerprint, idle_s, stop, provider=provider
        )

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return srv, thread, result


def _wait_for_socket(path, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            return True
        time.sleep(0.02)
    return False


def test_the_loop_serves_a_real_proxy_roundtrip():
    # The full wire: holder loop in, session-side Proxy out — audio as base64
    # float32, kwargs verbatim, and the reply carries exactly the fields the
    # session consumes (segment text/start/end/words; word word/start/end).
    srv, thread, result = _serve_thread(
        SimpleNamespace(transcribe=lambda audio, **kw: (_fake_segments(), None)),
        _fp(),
        2.0,
    )
    proxy = None
    try:
        assert _wait_for_socket(resident.socket_path())
        proxy = resident.try_connect()
        assert proxy is not None
        assert proxy.resident is True  # the warmup-skip marker
        audio = np.array([0.1, -0.2, 0.3], dtype=np.float32)
        segments, info = proxy.transcribe(
            audio, language="en", word_timestamps=True, initial_prompt="ctx"
        )
        segs = list(segments)
        assert [s.text for s in segs] == ["Hello world.", "Tail."]
        assert (segs[0].start, segs[0].end) == (0.0, 0.8)
        assert [w.word for w in segs[0].words] == ["Hello", "world."]
        assert (segs[0].words[1].start, segs[0].words[1].end) == (0.4, 0.8)
        assert not segs[1].words  # words=None stays falsy: the gate skips it
        assert info is None
    finally:
        if proxy is not None:
            proxy.close()
        thread.join(timeout=5)
    assert result.get("rc") == 0


def test_the_loop_serves_a_word_engine_roundtrip():
    # Maintainer decision (2026-12-28, recorded on #427): adapter engines
    # with word timestamps ride the holder too — the wire carries the word
    # list, and the proxy hands back the attribute shape the word round
    # consumes.
    def transcribe_words(model, audio, prompt=None):
        assert prompt is None  # the word round never sends a prompt
        return [
            SimpleNamespace(word="Hello", start=0.0, end=0.4),
            SimpleNamespace(word="world.", start=0.4, end=0.8),
        ]

    provider = SimpleNamespace(
        name="test-adapter",
        transcribe_words=transcribe_words,
        has_word_timestamps=True,
    )
    srv, thread, result = _serve_thread(
        SimpleNamespace(), _fp(), 2.0, provider=provider
    )
    proxy = None
    try:
        assert _wait_for_socket(resident.socket_path())
        proxy = resident.try_connect()
        audio = np.array([0.1, -0.2, 0.3], dtype=np.float32)
        words = proxy.transcribe_words(audio)
        assert [(w.word, w.start, w.end) for w in words] == [
            ("Hello", 0.0, 0.4),
            ("world.", 0.4, 0.8),
        ]
    finally:
        if proxy is not None:
            proxy.close()
        thread.join(timeout=5)
    assert result.get("rc") == 0


def test_the_loop_serves_a_blob_engine_roundtrip():
    # The wordless engine: the wire carries the text blob and the prompt the
    # blob round passes, verbatim.
    seen = {}

    def transcribe(model, audio, prompt=None):
        seen["prompt"] = prompt
        return "Hello world."

    provider = SimpleNamespace(
        name="test-blob",
        transcribe_words=None,
        has_word_timestamps=False,
        transcribe=transcribe,
    )
    srv, thread, result = _serve_thread(
        SimpleNamespace(), _fp(), 2.0, provider=provider
    )
    proxy = None
    try:
        assert _wait_for_socket(resident.socket_path())
        proxy = resident.try_connect()
        audio = np.array([0.1, -0.2, 0.3], dtype=np.float32)
        assert proxy.transcribe_blob(audio, "the committed tail") == "Hello world."
        assert seen["prompt"] == "the committed tail"
    finally:
        if proxy is not None:
            proxy.close()
        thread.join(timeout=5)
    assert result.get("rc") == 0


def test_a_holder_decode_error_surfaces_as_resident_error(monkeypatch):
    # A failed decode replies with the error TYPE only; the proxy turns it
    # into ResidentError — the session's existing transcribe error path then
    # engages the in-process CPU fallback. Dictation is never lost.
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)

    def boom(audio, **kwargs):
        raise MemoryError("out of memory")

    srv, thread, result = _serve_thread(SimpleNamespace(transcribe=boom), _fp(), 2.0)
    proxy = None
    try:
        assert _wait_for_socket(resident.socket_path())
        proxy = resident.try_connect()
        with pytest.raises(resident.ResidentError):
            proxy.transcribe(np.zeros(16, dtype=np.float32))
        joined = " | ".join(logs)
        assert "MemoryError" in joined
        assert "out of memory" not in joined  # type-only logging
    finally:
        if proxy is not None:
            proxy.close()
        thread.join(timeout=5)


def test_idle_exit_never_fires_while_a_session_holds_a_connection():
    # "A running session holds one persistent connection for its lifetime, so
    # the timer can never fire mid-session; the connection drop at session end
    # starts the countdown."
    srv, thread, result = _serve_thread(SimpleNamespace(), _fp(), 0.25)
    client = None
    try:
        assert _wait_for_socket(resident.socket_path())
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(resident.socket_path()))
        time.sleep(0.6)  # more than twice the idle bound
        assert thread.is_alive(), "an open connection must pin the holder"
        client.close()
        client = None
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert result["rc"] == 0
    finally:
        if client is not None:
            client.close()


def test_an_inflight_decode_always_completes():
    # "The timer never fires mid-request: an in-flight decode always
    # completes; the check happens between requests and on connection
    # close."
    def slow_transcribe(audio, **kwargs):
        time.sleep(0.5)  # far beyond the idle bound below
        return _fake_segments(), None

    srv, thread, result = _serve_thread(
        SimpleNamespace(transcribe=slow_transcribe), _fp(), 0.1
    )
    client = None
    try:
        assert _wait_for_socket(resident.socket_path())
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(resident.socket_path()))
        # The holder announces its engine on the fresh connection (#427):
        # the raw client reads the hello before its first request.
        hello = b""
        while b"\n" not in hello:
            hello += client.recv(4096)
        request = {
            "op": "transcribe",
            "audio_b64": base64.b64encode(np.zeros(160, np.float32).tobytes()).decode(),
            "kwargs": {},
        }
        client.sendall((json.dumps(request) + "\n").encode())
        client.settimeout(5)
        reply = json.loads(client.recv(65536))
        assert len(reply["segments"]) == 2  # the slow decode completed
        client.close()
        client = None
        thread.join(timeout=5)
        assert result["rc"] == 0
    finally:
        if client is not None:
            client.close()


def test_a_config_change_at_connection_time_unloads_the_holder():
    # "The holder re-reads its config on every new connection: if
    # resident_engine turned off, or the engine/model/device config changed,
    # it exits."
    _write_user_config('resident_engine = true\nmodel_name = "small.en"\n')
    fingerprint = _fp()
    assert "small.en" in fingerprint
    srv, thread, result = _serve_thread(SimpleNamespace(), fingerprint, 5.0)
    client = None
    try:
        assert _wait_for_socket(resident.socket_path())
        # The user changed the model between sessions.
        _write_user_config('resident_engine = true\nmodel_name = "base.en"\n')
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(resident.socket_path()))
        thread.join(timeout=5)
        assert not thread.is_alive(), "a config change must exit the holder"
        assert result["rc"] == 0
        client.settimeout(2)
        assert client.recv(65536) == b""  # the connecting session sees EOF
    finally:
        if client is not None:
            client.close()


def test_the_stop_flag_ends_the_loop_at_once():
    # The stop signal a shutting-down session raises: the loop breaks before
    # selecting, and the socket file goes with the holder.
    srv = resident._bind_socket()
    rc = resident._serve_loop(srv, SimpleNamespace(), _fp(), 5.0, stop={"flag": True})
    assert rc == 0
    assert not resident.socket_path().exists()


def test_a_gone_file_descriptor_ends_the_loop_quietly():
    # select() on a fd that went away (OSError/ValueError) ends the loop
    # without raising; the cleanup copes with the socket file's absence too.
    srv = resident._bind_socket()
    resident.socket_path().unlink()
    srv.close()
    assert resident._serve_loop(srv, SimpleNamespace(), _fp(), 5.0) == 0


class _ScriptedConn:
    """A connection stand-in: recv replays a script (bytes or an exception to
    raise), sendall records or fails on command."""

    def __init__(self, recv_script, sendall_error=None):
        self._recv_script = list(recv_script)
        self._sendall_error = sendall_error
        self.sent = []

    def recv(self, _n):
        if not self._recv_script:
            return b""  # EOF: the peer closed
        item = self._recv_script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def sendall(self, data):
        if self._sendall_error is not None:
            raise self._sendall_error
        self.sent.append(data)


def test_a_broken_connection_is_dropped_without_raising():
    # Two ways a connection dies mid-flight — the reply's sendall fails (the
    # peer is gone) or recv raises — both end _serve_connection quietly; the
    # caller drops the connection and the idle countdown starts.
    model = SimpleNamespace(transcribe=lambda audio, **kw: (_fake_segments(), None))
    request = (
        json.dumps({"op": "transcribe", "audio_b64": "", "kwargs": {}}) + "\n"
    ).encode()
    resident._serve_connection(
        _ScriptedConn([request], sendall_error=OSError("the peer is gone")), model
    )
    resident._serve_connection(_ScriptedConn([OSError("connection reset")]), model)


def test_an_unsupported_op_replies_with_the_error_type_only():
    # The wire contract: an unknown op replies with the error TYPE (never a
    # message, never the payload); the proxy turns it into ResidentError.
    conn = _ScriptedConn([])
    model = SimpleNamespace(transcribe=lambda audio, **kw: ([], None))
    assert resident._serve_request(conn, model, b'{"op": "bogus"}\n') is True
    assert json.loads(conn.sent[0]) == {"error": "ValueError"}


# ---- the session-side client ---------------------------------------------------


def test_spawn_is_best_effort_detached_and_typed(monkeypatch):
    # "Spawning is best-effort: a failed holder spawn never blocks a session."
    spawned = []
    monkeypatch.setattr(
        resident,
        "subprocess",
        SimpleNamespace(
            Popen=lambda args, **kwargs: (
                spawned.append((args, kwargs)) or SimpleNamespace(pid=4242)
            ),
            DEVNULL=subprocess.DEVNULL,
            STDOUT=subprocess.STDOUT,
        ),
    )
    assert resident.spawn_holder() is True
    args, kwargs = spawned[0]
    # The module entry, detached, with the session's own environment (so
    # per-run DICTATE_* overrides reach the holder) and the strict-offline
    # marker — the cmd_toggle spawn shape.
    assert args == [sys.executable, "-m", "type_as_you_speak.resident"]
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert "PYTHONPATH" in kwargs["env"]
    assert kwargs["env"]["DICTATE_STRICT_OFFLINE"] == "1"  # hermetic default


def test_a_failed_spawn_never_touches_the_session(monkeypatch):
    logs = []
    monkeypatch.setattr(session_log, "log", logs.append)

    def boom(args, **kwargs):
        raise OSError("spawn refused")

    monkeypatch.setattr(
        resident,
        "subprocess",
        SimpleNamespace(
            Popen=boom, DEVNULL=subprocess.DEVNULL, STDOUT=subprocess.STDOUT
        ),
    )
    assert resident.spawn_holder() is False
    joined = " | ".join(logs)
    assert "OSError" in joined
    assert "spawn refused" not in joined  # type-only logging


def test_spawn_carries_no_strict_marker_when_the_user_opted_out(monkeypatch):
    # strict_offline = false: the holder spawns with the session's own
    # environment only — no DICTATE_STRICT_OFFLINE override to re-enable it.
    monkeypatch.setitem(runtime.CFG, "strict_offline", False)
    spawned = []
    monkeypatch.setattr(
        resident,
        "subprocess",
        SimpleNamespace(
            Popen=lambda args, **kwargs: (
                spawned.append(kwargs) or SimpleNamespace(pid=4242)
            ),
            DEVNULL=subprocess.DEVNULL,
            STDOUT=subprocess.STDOUT,
        ),
    )
    assert resident.spawn_holder() is True
    assert "DICTATE_STRICT_OFFLINE" not in spawned[0]["env"]


def test_try_connect_is_zero_wait_and_never_raises():
    # Cold is the normal first-session state, not an error: no socket file,
    # then a bound-but-unlistening file (a dead holder's leftover) — both
    # None, neither raises, neither hangs.
    assert resident.try_connect() is None
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(resident.socket_path()))
    assert resident.try_connect() is None
    stale.close()


def test_try_connect_refuses_a_holder_of_another_engine():
    # The #769 guarantee, engine-agnostic (maintainer decision 2026-12-28,
    # recorded on #427): the holder announces the engine it loaded on the
    # fresh connection, and a session whose engine differs refuses it — a
    # per-run --engine override must never meet a holder whose model
    # interface is another engine's (observed shape: cohere session + warm
    # whisper holder). The matching session connects.
    srv, thread, result = _serve_thread(SimpleNamespace(), _fp(), 2.0)
    try:
        assert _wait_for_socket(resident.socket_path())
        assert resident.try_connect("cohere") is None  # the holder is whisper
        proxy = resident.try_connect("whisper")
        assert proxy is not None
        proxy.close()
    finally:
        thread.join(timeout=5)
    assert result.get("rc") == 0


def test_try_connect_refuses_a_holder_that_does_not_announce():
    # A holder that does not announce its engine (an older build, a protocol
    # mismatch) is refused: warmth is a bonus, and an unverifiable holder is
    # treated as cold — the session loads locally. Never raises, never hangs.
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(resident.socket_path()))
    srv.listen(1)

    def run():
        try:
            conn, _ = srv.accept()
        except OSError:
            return
        try:
            conn.sendall(b"not json\n")
        finally:
            conn.close()

    threading.Thread(target=run, daemon=True).start()
    try:
        assert resident.try_connect("whisper") is None
    finally:
        srv.close()


@pytest.mark.parametrize(
    "behaviour",
    ["error-reply", "close-without-reply", "malformed-reply"],
)
def test_every_holder_failure_raises_resident_error(behaviour):
    # "A holder that dies mid-session must never cost the dictation": the
    # proxy turns every failure into ResidentError, which the session's
    # existing transcribe error path routes to the in-process CPU fallback.
    def handler(conn):
        # The real holder announces its engine on the fresh connection
        # (#427); the probe reads the hello before the first request.
        conn.sendall((json.dumps({"hello": {"engine": "whisper"}}) + "\n").encode())
        if behaviour == "close-without-reply":
            return  # the peer just closes: no reply at all
        if behaviour == "error-reply":
            line = json.dumps({"error": "MemoryError"}) + "\n"
        elif behaviour == "malformed-reply":
            line = "this is not json\n"
        else:  # pragma: no cover - parametrization guard
            raise AssertionError(behaviour)
        conn.sendall(line.encode())

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(resident.socket_path()))
    srv.listen(1)

    def run():
        try:
            conn, _ = srv.accept()
        except OSError:
            return
        try:
            handler(conn)
        finally:
            conn.close()

    threading.Thread(target=run, daemon=True).start()
    proxy = resident.try_connect()
    try:
        with pytest.raises(resident.ResidentError):
            proxy.transcribe(np.zeros(16, dtype=np.float32))
    finally:
        proxy.close()
        srv.close()


class _FakeSock:
    """The minimum surface the Proxy touches: sendall, recv, close."""

    def __init__(self, replies=()):
        self._replies = list(replies)
        self.sent = []
        self.closed = 0
        self.close_error = None

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, _n):
        if not self._replies:
            return b""  # EOF: the holder closed the connection
        item = self._replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed += 1
        if self.close_error is not None:
            raise self.close_error


def test_the_proxy_rejects_a_reply_that_is_not_an_object():
    # Valid JSON that is not an object is still unusable: ResidentError with
    # the failure TYPE — the same fallback route as any holder failure.
    proxy = resident.Proxy(_FakeSock(replies=[b"[1, 2]\n"]))
    with pytest.raises(resident.ResidentError) as excinfo:
        proxy.transcribe(np.zeros(4, dtype=np.float32))
    assert "ValueError" in str(excinfo.value)


def test_the_proxy_reports_a_holder_that_closes_without_replying():
    # Clean EOF with no reply at all: the holder died between requests.
    proxy = resident.Proxy(_FakeSock())
    with pytest.raises(resident.ResidentError, match="closed"):
        proxy.transcribe(np.zeros(4, dtype=np.float32))


def test_the_proxy_close_is_idempotent_and_swallows_errors():
    # The session's finally block and any retry may both call close(): the
    # second call finds no socket, and a close() that raises must never turn
    # cleanup into a failure.
    sock = _FakeSock()
    proxy = resident.Proxy(sock)
    proxy.close()
    proxy.close()
    assert sock.closed == 1
    sock.close_error = OSError("already gone")
    resident.Proxy(sock).close()  # must not raise


# ---- the session-side hook (engine.main) ---------------------------------------


@pytest.fixture
def main_harness(monkeypatch):
    """Everything engine.main() touches except the resident decision."""
    from type_as_you_speak import audio, devices, engine, session

    monkeypatch.delenv("DICTATE_WAV", raising=False)
    monkeypatch.setattr(offline, "enforce", lambda: None)
    monkeypatch.setattr(models, "_preload_nvidia", lambda: None)
    # The established pattern (test_session.py): never install real handlers.
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)
    monkeypatch.setattr(runtime, "_stop", {"flag": False, "cancel": False})
    monkeypatch.setattr(devices, "resolve_input", lambda cfg: "default")
    monkeypatch.setattr(devices, "list_sources", lambda: [])
    monkeypatch.setattr(
        audio,
        "AudioReader",
        lambda **kwargs: SimpleNamespace(close=lambda: None),
    )
    captured = {}

    def fake_run_session(reader, t0, prepared=None):
        captured["prepared"] = prepared
        return 0

    monkeypatch.setattr(session, "run_session", fake_run_session)
    return captured


def _provider(build_result):
    return SimpleNamespace(build=lambda: build_result, warmup=None)


def test_engine_main_reuses_a_warm_holder(monkeypatch, main_harness):
    # Feature on + holder reachable: the session goes through the existing
    # prepared=(model, vad) seam with the proxy — no local model load, no
    # spawn. VAD stays in the session process (~1.2 MB, loads fast).
    monkeypatch.setitem(runtime.CFG, "resident_engine", True)
    closed = []
    stub_proxy = SimpleNamespace(
        resident=True, transcribe=None, close=lambda: closed.append(True)
    )
    offered = []
    monkeypatch.setattr(
        resident,
        "try_connect",
        lambda engine: offered.append(engine) or stub_proxy,
    )
    monkeypatch.setattr(
        resident,
        "spawn_holder",
        lambda: pytest.fail("a warm holder needs no spawn"),
    )

    # get_vad() is a zero-arg factory returning the VAD callable (the real
    # models.get_vad shape); the identity check below pins that the session
    # receives exactly what the local VAD seam provides.
    def fake_vad(arr):
        return np.zeros(1, dtype=np.float32)

    monkeypatch.setattr(models, "get_vad", lambda: fake_vad)
    monkeypatch.setattr(
        engines,
        "get",
        lambda name: pytest.fail("a warm holder means no local model load"),
    )
    from type_as_you_speak import engine

    assert engine.main() == 0
    model, vad = main_harness["prepared"]
    assert model is stub_proxy
    assert vad is fake_vad
    assert offered == [runtime.ENGINE]  # the probe gets this session's engine
    assert closed == [True]  # the connection drop starts the idle countdown


def test_engine_main_spawns_best_effort_when_cold(monkeypatch, main_harness):
    # Feature on + holder cold: best-effort spawn (never blocks), and the
    # session loads the model locally exactly as today — the first session
    # after the holder starts still pays the cold load.
    monkeypatch.setitem(runtime.CFG, "resident_engine", True)
    monkeypatch.setattr(resident, "try_connect", lambda engine: None)
    spawned = []
    monkeypatch.setattr(resident, "spawn_holder", lambda: spawned.append(True))
    built = object()
    monkeypatch.setattr(engines, "get", lambda name: _provider(built))

    def fake_vad(arr):
        return np.zeros(1, dtype=np.float32)

    monkeypatch.setattr(models, "get_vad", lambda: fake_vad)
    from type_as_you_speak import engine

    assert engine.main() == 0
    assert spawned == [True]
    model, _vad = main_harness["prepared"]
    assert model is built


def test_engine_main_connects_a_matching_non_whisper_session(monkeypatch, main_harness):
    # Maintainer decision (2026-12-28, recorded on #427): every engine may
    # ride a warm holder — a cohere session with the feature on connects
    # exactly like whisper does, and the probe gets the engine THIS session
    # decodes with (per-run --engine overrides included).
    monkeypatch.setattr(runtime, "ENGINE", "cohere")
    monkeypatch.setitem(runtime.CFG, "resident_engine", True)
    proxy = SimpleNamespace(close=lambda: None)
    offered = []
    monkeypatch.setattr(
        resident,
        "try_connect",
        lambda engine: offered.append(engine) or proxy,
    )
    monkeypatch.setattr(
        resident, "spawn_holder", lambda: pytest.fail("warm holder: no spawn")
    )
    monkeypatch.setattr(engines, "get", lambda name: _provider(object()))
    monkeypatch.setattr(models, "get_vad", lambda: lambda arr: None)
    from type_as_you_speak import engine

    assert engine.main() == 0
    assert offered == ["cohere"]
    model, _vad = main_harness["prepared"]
    assert model is proxy


def test_engine_main_falls_back_when_the_probe_refuses(monkeypatch, main_harness):
    # The #769 guarantee, engine-agnostic (maintainer decision 2026-12-28,
    # recorded on #427): the gate is the connection-time handshake — the
    # holder announces its engine and the probe refuses a mismatch (a
    # per-run --engine override must never meet a holder whose model
    # interface is another engine's; observed shape: cohere session + warm
    # whisper holder, issue #769). A refused probe falls through to the
    # local load plus a best-effort spawn — the flock makes a duplicate
    # spawn exit quietly inside the holder.
    monkeypatch.setattr(runtime, "ENGINE", "cohere")
    monkeypatch.setitem(runtime.CFG, "resident_engine", True)
    offered = []
    monkeypatch.setattr(
        resident,
        "try_connect",
        lambda engine: (
            offered.append(engine) or None
        ),  # refused: the holder is another engine
    )
    spawned = []
    monkeypatch.setattr(resident, "spawn_holder", lambda: spawned.append(True))
    built = object()
    monkeypatch.setattr(engines, "get", lambda name: _provider(built))
    monkeypatch.setattr(models, "get_vad", lambda: lambda arr: None)
    from type_as_you_speak import engine

    assert engine.main() == 0
    assert offered == ["cohere"]
    assert spawned == [True]
    model, _vad = main_harness["prepared"]
    assert model is built


def test_engine_main_is_untouched_when_the_feature_is_off(monkeypatch, main_harness):
    # Off by default: no probe, no spawn — the status quo path, verbatim.
    monkeypatch.setattr(
        resident, "try_connect", lambda: pytest.fail("the feature is off")
    )
    monkeypatch.setattr(
        resident, "spawn_holder", lambda: pytest.fail("the feature is off")
    )
    built = object()
    monkeypatch.setattr(engines, "get", lambda name: _provider(built))
    monkeypatch.setattr(models, "get_vad", lambda: lambda arr: None)
    from type_as_you_speak import engine

    assert engine.main() == 0
    model, _vad = main_harness["prepared"]
    assert model is built


# ---- the warmup-skip seam (run_session) ----------------------------------------


def _mini_session_harness(monkeypatch):
    """The test_engine.py _fake_session shape, trimmed to what run_session
    touches before the chunk loop ends on an exhausted reader."""
    from type_as_you_speak import engine

    settings = dict(
        SR=16000,
        CHUNK_S=0.3,
        TRANSCRIBE_EVERY_S=1e12,
        MIN_PENDING_S=0.7,
        MAX_SESSION_S=600,
        VAD_THRESHOLD=0.5,
        PREROLL_S=2.0,
        LANG="en",
        PROMPT_TAIL_WORDS=12,
        HOTWORDS="",
        HOTWORD_ENTRIES=[],
        NO_REPEAT_NGRAM_SIZE=2,
        CONDITION_ON_PREVIOUS_TEXT=False,
        SILENCE_TIMEOUT_S=1.0,
        _stop={"flag": False, "cancel": False},
        RUNTIME={"model": "fake", "device": "cpu"},
    )
    for name, value in settings.items():
        monkeypatch.setattr(engine.runtime, name, value)
    monkeypatch.setattr(
        engine.session, "time", SimpleNamespace(time=lambda: 1e6, sleep=lambda _s: None)
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(engine.typing, "make_type", lambda: lambda text: True)
    vad_calls = []

    def fake_vad(arr):
        vad_calls.append(len(arr))
        return np.zeros(max(1, len(arr) // 512), dtype=np.float32)

    def exhausted_reader():
        # The EOF log line reads _buf/_thread/_src directly (test_engine.py
        # _fake_session shape).
        return SimpleNamespace(
            read_chunk=lambda **kw: None,
            close=lambda: None,
            _src="",
            _buf=b"",
            _thread=SimpleNamespace(is_alive=lambda: False),
        )

    return engine, fake_vad, vad_calls, exhausted_reader


def test_run_session_skips_the_provider_warmup_for_a_resident_model(monkeypatch):
    # The holder already ran the throwaway decode at load; a session using
    # the proxy must not re-warm it (the VAD warm loop still runs — VAD is
    # loaded locally either way).
    engine, fake_vad, vad_calls, exhausted_reader = _mini_session_harness(monkeypatch)
    warmed = []
    monkeypatch.setattr(
        engines.get("whisper"), "warmup", lambda model: warmed.append(model)
    )
    marker = SimpleNamespace(resident=True, transcribe=lambda audio, **kw: ([], None))
    engine.run_session(exhausted_reader(), 1e6, prepared=(marker, fake_vad))
    assert warmed == []
    assert len(vad_calls) == 3  # the local VAD still warms


def test_run_session_warms_a_local_model_as_today(monkeypatch):
    # Control: without the resident marker the warmup decode runs exactly as
    # before — the skip is additive, never a behaviour change by default.
    engine, fake_vad, vad_calls, exhausted_reader = _mini_session_harness(monkeypatch)
    warmed = []
    monkeypatch.setattr(
        engines.get("whisper"), "warmup", lambda model: warmed.append(model)
    )
    local = SimpleNamespace(transcribe=lambda audio, **kw: ([], None))
    engine.run_session(exhausted_reader(), 1e6, prepared=(local, fake_vad))
    assert warmed == [local]
    assert len(vad_calls) == 3


# ---- status disclosure ----------------------------------------------------------


def test_status_discloses_the_resident_engine_off_by_default():
    st = status._status_dict()
    # One additive key (#436 pattern): older consumers ignore unknown fields.
    assert st["resident"] == {
        "enabled": False,
        "holder_pid": None,
        "rss_kb": None,
        "idle_s": 300.0,
    }


def test_status_reports_the_measured_holder_rss():
    # "tays status reports the holder's measured RSS from /proc, never an
    # estimate" — the holder's own pid is the test process here, so the
    # reading is real.
    _write_user_config("resident_engine = true\n")
    (system._state_dir() / "resident.pid").write_text(f"{os.getpid()}\n")
    st = status._status_dict()
    assert st["resident"]["enabled"] is True
    assert st["resident"]["holder_pid"] == os.getpid()
    rss = st["resident"]["rss_kb"]
    assert rss is None or (isinstance(rss, int) and rss > 0)
    assert st["resident"]["idle_s"] == 300.0


def test_status_hides_a_dead_holder(monkeypatch):
    _write_user_config("resident_engine = true\n")
    (system._state_dir() / "resident.pid").write_text("424242\n")
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    st = status._status_dict()
    assert st["resident"]["holder_pid"] is None
    assert st["resident"]["rss_kb"] is None


def test_status_human_twin_prints_the_same(capsys, monkeypatch):
    monkeypatch.setattr(system, "_is_running", lambda: (False, None))
    # Off by default.
    status.cmd_status(SimpleNamespace(json=False))
    assert "resident engine: off" in capsys.readouterr().out
    # On with a running holder: the memory cost is disclosed, never hidden.
    _write_user_config("resident_engine = true\n")
    (system._state_dir() / "resident.pid").write_text(f"{os.getpid()}\n")
    status.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "resident engine: on" in out
    assert str(os.getpid()) in out
