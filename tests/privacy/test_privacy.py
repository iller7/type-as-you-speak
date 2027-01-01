import os
from pathlib import Path
import subprocess
import shutil
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from type_as_you_speak import cli, commands, engine, privacy, runtime, state_files


def test_dry_run_does_not_log_dictation(monkeypatch, capsys):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.setenv("YDOTOOL_SOCKET", "/unused")
    type_text = engine.make_type()
    assert type_text("private account number 123456")
    output = capsys.readouterr().err
    assert "private account" not in output
    assert "123456" not in output
    assert "chars" in output


def test_session_diagnostics_do_not_include_transcripts(monkeypatch, capsys):
    # Privacy contract: the live log is diagnostics — char counts, not text.
    secret = "confidential customer account"
    word = SimpleNamespace(word=secret, start=0.0, end=0.8)
    segment = SimpleNamespace(text=secret, start=0.0, end=0.8, words=[word])
    model = SimpleNamespace(transcribe=lambda *a, **kw: ([segment], None))
    chunks = iter([np.ones(16000, dtype=np.float32), None])
    reader = SimpleNamespace(
        read_chunk=lambda **kw: next(chunks),
        close=lambda: None,
        is_realtime=False,
        describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
    )
    typed = []
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(engine.models, "build_model", lambda: model)
    monkeypatch.setattr(
        engine.models, "get_vad", lambda: lambda a: np.ones((len(a) + 511) // 512)
    )
    monkeypatch.setattr(state_files, "write_live_state", lambda: None)
    # Keep the per-commit state-file writes hermetic (this test does not set
    # XDG_STATE_HOME) — they are the capture panel + level meter, asserted
    # elsewhere; here we only care that the log carries no transcript.
    monkeypatch.setattr(state_files, "write_level", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_transcript", lambda *a, **kw: None)
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda text: typed.append(text) or True,
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    assert engine.run_session(reader) == 0
    assert secret in " ".join(typed)
    output = capsys.readouterr().err
    assert secret not in output
    assert "chars" in output


def test_decoded_text_logging_is_explicit_and_source_tagged(monkeypatch, capsys):
    # #470 attribution: decoded text reaches the log ONLY when the user
    # explicitly enables log_decoded_text (default off — the contract above
    # holds), tagged by source so one evidence dictation attributes the
    # injection path: the main decode vs the tail-recovery re-decode.
    secret = "confidential customer account"

    def decode(audio, **kwargs):
        if kwargs.get("initial_prompt"):
            return (
                iter(
                    [
                        SimpleNamespace(
                            text="world",
                            start=0.0,
                            end=0.3,
                            words=[SimpleNamespace(word="world", start=0.0, end=0.3)],
                        )
                    ]
                ),
                None,
            )
        return (
            iter(
                [
                    SimpleNamespace(
                        text=secret,
                        start=0.0,
                        end=0.2,
                        words=[SimpleNamespace(word=secret, start=0.0, end=0.2)],
                    )
                ]
            ),
            None,
        )

    chunks = iter([np.ones(16000, dtype=np.float32), None])
    reader = SimpleNamespace(
        read_chunk=lambda **kw: next(chunks),
        close=lambda: None,
        is_realtime=False,
        describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
    )
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(
        engine.models, "build_model", lambda: SimpleNamespace(transcribe=decode)
    )
    # Hermetic fallback too: a privacy test must never load a real model
    # (or reach the network) even if the stubbed path unexpectedly fails.
    monkeypatch.setattr(
        engine.models,
        "_load_model",
        lambda *a, **kw: SimpleNamespace(transcribe=decode),
    )
    monkeypatch.setattr(
        engine.models, "get_vad", lambda: lambda a: np.ones((len(a) + 511) // 512)
    )
    monkeypatch.setattr(state_files, "write_live_state", lambda: None)
    monkeypatch.setattr(state_files, "write_level", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_transcript", lambda *a, **kw: None)
    typed = []
    monkeypatch.setattr(
        engine.typing,
        "make_type",
        lambda: lambda text: typed.append(text) or True,
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    monkeypatch.setattr(engine.runtime, "LOG_DECODED_TEXT", True)
    assert engine.run_session(reader) == 0
    assert secret in " ".join(typed)  # the tail recovery must not lose it
    output = capsys.readouterr().err
    assert "[decode:main]" in output
    assert "[decode:tail-recovery]" in output
    assert "tail recovered text: 'world'" in output  # what the tail path typed
    assert secret in output  # explicitly enabled: the text is in the log


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_session_state_and_log_are_private(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    state = tmp_path / "type-as-you-speak"
    state.mkdir(mode=0o755)
    log = state / "live.log"
    log.write_text("old log\n")
    log.chmod(0o644)
    cli._log_line("session started")
    assert state.stat().st_mode & 0o777 == 0o700
    assert log.stat().st_mode & 0o777 == 0o600


def test_dry_run_does_not_require_linux_user_ids(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.delattr(os, "getuid", raising=False)
    type_text = engine.make_type()
    assert type_text("portable dry run")


@pytest.mark.parametrize("inherited", [None, "0"])
def test_app_startup_disables_telemetry_before_loading_dependencies(inherited):
    env = dict(os.environ)
    for name in ("ORT_DISABLE_TELEMETRY", "HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK"):
        env.pop(name, None)
        if inherited is not None:
            env[name] = inherited
    env["HF_XET_TELEMETRY_ENABLED"] = "1"
    code = """
import os, sys
import type_as_you_speak
assert os.environ['ORT_DISABLE_TELEMETRY'] == '1'
assert os.environ['HF_HUB_DISABLE_TELEMETRY'] == '1'
assert os.environ['DO_NOT_TRACK'] == '1'
assert os.environ['HF_XET_TELEMETRY_ENABLED'] == '0'
assert 'onnxruntime' not in sys.modules
assert 'faster_whisper' not in sys.modules
from huggingface_hub import constants
assert constants.HF_HUB_DISABLE_TELEMETRY
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_vad_cannot_start_before_runtime_telemetry_is_disabled(monkeypatch):
    runtime = SimpleNamespace(enabled=True)

    def disable():
        runtime.enabled = False

    def vad():
        assert not runtime.enabled, "VAD created before telemetry was disabled"
        return "local VAD"

    monkeypatch.setitem(
        sys.modules, "onnxruntime", SimpleNamespace(disable_telemetry_events=disable)
    )
    monkeypatch.setitem(
        sys.modules, "faster_whisper.vad", SimpleNamespace(get_vad_model=vad)
    )
    assert engine.get_vad() == "local VAD"


def test_gui_download_child_uses_app_privacy_policy(monkeypatch, tmp_path):
    from type_as_you_speak import gui, gui_download

    private = tmp_path / "private-deps"
    shutil.copytree(Path(gui.__file__).parent, private / "type_as_you_speak")
    monkeypatch.setattr(
        gui.privacy, "__file__", str(private / "type_as_you_speak/privacy.py")
    )
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("ORT_DISABLE_TELEMETRY", "0")
    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "0")
    model = tmp_path / "model"
    model.mkdir()
    for name in ("config.json", "tokenizer.json"):
        (model / name).write_text("{}", encoding="utf-8")
    (model / "model.bin").write_bytes(b"synthetic")
    (model / "vocabulary.txt").write_text("token", encoding="utf-8")
    (private / "onnxruntime.py").write_text(
        "enabled = True\n"
        "def disable_telemetry_events():\n"
        "    global enabled\n"
        "    enabled = False\n"
    )
    faster = private / "faster_whisper"
    faster.mkdir()
    (faster / "__init__.py").write_text(
        "import os, onnxruntime\n"
        "assert os.environ['ORT_DISABLE_TELEMETRY'] == '1'\n"
        "assert os.environ['HF_HUB_DISABLE_TELEMETRY'] == '1'\n"
        "assert os.environ['DO_NOT_TRACK'] == '1'\n"
        "assert os.environ['HF_XET_TELEMETRY_ENABLED'] == '0'\n"
        "assert not onnxruntime.enabled\n"
        "def WhisperModel(path, **kwargs):\n"
        "    assert kwargs == dict(local_files_only=True, device='cpu', compute_type='int8')\n"
    )
    (faster / "utils.py").write_text("_MODELS = {'tiny.en': 'public/tiny'}\n")
    (private / "huggingface_hub.py").write_text(
        "from types import SimpleNamespace\n"
        f"constants = SimpleNamespace(HF_HUB_CACHE={str(tmp_path / 'hub')!r})\n"
        "def snapshot_download(repo, **kwargs):\n"
        "    assert kwargs['token'] is False\n"
        f"    return {str(model)!r}\n"
    )
    command, env = gui_download.download_process_command("whisper", "tiny.en")
    result = subprocess.run(
        [command[0], "-S", *command[1:]],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def _stub_broken_opt_out(monkeypatch):
    """Make the runtime opt-out API fail, the way a broken ONNX install would."""

    def broken_opt_out():
        raise RuntimeError("telemetry opt-out unavailable")

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(disable_telemetry_events=broken_opt_out),
    )


@pytest.mark.parametrize("boundary", ["get_vad", "build_model"])
def test_inference_fails_closed_when_runtime_opt_out_fails(monkeypatch, boundary):
    # Hermetic: the outcome must not depend on the host's device setting —
    # this test used to read the real config (green on a CPU CI host, red on
    # a GPU machine with device = "cuda").
    monkeypatch.setattr(engine.runtime, "CFG", {**engine.runtime.CFG, "device": "cpu"})
    _stub_broken_opt_out(monkeypatch)
    with pytest.raises(RuntimeError, match="telemetry opt-out unavailable"):
        getattr(engine, boundary)()


@pytest.mark.parametrize("device", ["cuda", "rocm", "auto"])
def test_opt_out_failure_escapes_the_gpu_ladder(monkeypatch, device):
    # The ladder's "fall back down / fail clearly" loop must never mistake
    # the opt-out failure for "this model doesn't fit" (issue #231): the
    # guard's error escapes as TelemetryOptOutError — not masked by the
    # device-failure error, and not logged as a per-model unavailability.
    monkeypatch.setattr(engine.runtime, "CFG", {**engine.runtime.CFG, "device": device})
    _stub_broken_opt_out(monkeypatch)
    with pytest.raises(
        privacy.TelemetryOptOutError, match="telemetry opt-out unavailable"
    ):
        engine.build_model()


@pytest.mark.parametrize(
    "loader,inline", [("load_hotwords", "safe"), ("load_tail_lines", ["safe"])]
)
def test_phrase_file_warnings_never_log_the_private_path(
    loader, inline, tmp_path, capsys
):
    # The invariant is the path: a configured path carrying private
    # content never rides the log, in any file state. #958: a missing
    # file is worded "missing" (the exception type is self-evident);
    # the unreadable wording (type-only) is pinned in
    # tests/core/test_runtime_loaders.py, path-free like this one.
    secret_path = tmp_path / "private-customer-phrase-list"
    getattr(engine, loader)(inline, str(secret_path))
    output = capsys.readouterr().err
    assert "missing" in output
    assert str(secret_path) not in output


@pytest.mark.parametrize("kind", ["invalid-utf8", "fifo"])
def test_runtime_starts_with_invalid_corrections_without_logging_content(
    tmp_path, kind
):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('hallucination_tails = ["beta"]', encoding="utf-8")
    invalid = tmp_path / "synthetic-list.txt"
    if kind == "fifo":
        if not hasattr(os, "mkfifo"):
            pytest.skip("POSIX FIFO regression")
        os.mkfifo(invalid)
    else:
        invalid.write_bytes(b"private-sentinel\n\xff\n")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from type_as_you_speak import runtime as r\n"
            "assert r.HOTWORDS == 'alpha'\n"
            "assert r.WHISPER_HALLUCINATION_TAILS == ['beta']",
        ],
        env={
            **os.environ,
            "DICTATE_HOTWORDS_FILE": str(invalid),
            "DICTATE_TAILS_FILE": str(invalid),
            "DICTATE_HOTWORDS": "alpha",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr.count("unreadable") == 2
    assert str(invalid) not in result.stderr
    assert "private-sentinel" not in result.stderr


def test_gpu_load_failure_does_not_log_exception_payload(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(engine.runtime, "CFG", {**engine.runtime.CFG, "device": "cuda"})

    def fail(*args, **kwargs):
        raise RuntimeError("private access-token and customer phrase")

    monkeypatch.setattr(engine.models, "_load_model", fail)
    with pytest.raises(RuntimeError, match="device=cuda"):
        engine.build_model()
    output = capsys.readouterr().err
    assert "RuntimeError" in output
    output += engine.system._logfile().read_text()
    assert "private access-token" not in output
    assert "customer phrase" not in output


def test_live_metadata_is_atomic_and_private(monkeypatch, tmp_path):
    import json

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(runtime, "RUNTIME", {"state": "preparing"})
    target = state_files.live_state_file()
    target.parent.mkdir(mode=0o755)
    target.write_text('{"state":"old"}')
    target.chmod(0o644)
    state_files.write_live_state()
    assert json.loads(target.read_text())["state"] == "preparing"
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o600
        assert target.parent.stat().st_mode & 0o777 == 0o700


def test_transcript_file_is_private_and_atomic(monkeypatch, tmp_path):
    # Capture-panel bridge: the committed text lands in a 0600 file inside a
    # 0700 dir (owner-only, like live.json) and round-trips verbatim.
    import json

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = state_files.transcript_file()
    target.parent.mkdir(mode=0o755)
    target.write_text("old")
    target.chmod(0o644)
    state_files.write_transcript("confidential customer account")
    payload = json.loads(target.read_text())
    assert payload["text"] == "confidential customer account"
    assert "ts" in payload
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o600
        assert target.parent.stat().st_mode & 0o777 == 0o700


def test_failed_live_metadata_replace_preserves_previous_state(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = state_files.live_state_file()
    target.parent.mkdir()
    target.write_text('{"state":"old"}')

    def fail_replace(*args, **kwargs):
        raise OSError("disk failure")

    monkeypatch.setattr(state_files.os, "replace", fail_replace)
    state_files.write_live_state()
    assert target.read_text() == '{"state":"old"}'
    assert list(target.parent.iterdir()) == [target]


# ---- log-redaction regressions (#26) ---------------------------------------
# The sentinels below stand in for private content — transcript text, hotwords
# and credentials — that must never reach any log channel. The synthetic
# session helper touches no microphone, model download or GPU.


def _privacy_seg(text):
    """One synthetic transcript segment (a single stamped word)."""
    word = SimpleNamespace(word=text, start=0.0, end=0.8)
    return SimpleNamespace(text=text, start=0.0, end=0.8, words=[word])


def _run_synthetic_session(
    monkeypatch,
    segments,
    typed,
    transcribe_kwargs=None,
    cleanup=False,
    replacements=None,
    text_hook=None,
):
    """Run one synthetic dictation session; return the engine exit code.

    `segments` are emitted by the fake model exactly once; `typed` collects
    everything the session would type; `transcribe_kwargs` (optional dict)
    captures the keyword arguments the model actually received. `cleanup`
    enables the tier-1 cleanup pass with synthetic fillers/rules (#454);
    `replacements` sets the substitution table (#457); `text_hook` sets the
    user hook's path (#456). All optional tables are pinned here —
    off/empty by default — so the rest of the suite never depends on the
    developer's config; the voice-command table (#430) is pinned off the
    same way (tests that exercise commands pin it on themselves). Running
    a hook additionally requires strict offline off (#456 decision 2) —
    the tests that want it to run pin the mode themselves.
    """
    chunks = iter([np.ones(16000, dtype=np.float32), None])
    reader = SimpleNamespace(
        read_chunk=lambda **kw: next(chunks),
        close=lambda: None,
        is_realtime=False,
        describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
    )

    def transcribe(*args, **kwargs):
        if transcribe_kwargs is not None:
            transcribe_kwargs.update(kwargs)
        return (list(segments), None)

    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(
        engine.models, "build_model", lambda: SimpleNamespace(transcribe=transcribe)
    )
    monkeypatch.setattr(
        engine.models, "get_vad", lambda: lambda a: np.ones((len(a) + 511) // 512)
    )
    monkeypatch.setattr(state_files, "write_live_state", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_level", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_transcript", lambda *a, **kw: None)
    monkeypatch.setattr(
        engine.typing, "make_type", lambda: lambda text: typed.append(text) or True
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    monkeypatch.setattr(engine.runtime, "CLEANUP_TEXT", cleanup)
    if cleanup:
        monkeypatch.setattr(engine.runtime, "CLEANUP_FILLERS", ["sentinel-filler-word"])
        monkeypatch.setattr(
            engine.runtime,
            "CLEANUP_RULES",
            [("drop-after", "sentinel-phrase")],
        )
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", replacements or [])
    # Voice commands (#430): off with an empty table unless a test opts in —
    # the feature is always-on in production, but no existing test may depend
    # on the built-in vocabulary or the developer's commands file.
    monkeypatch.setattr(engine.runtime, "VOICE_COMMANDS", False)
    monkeypatch.setattr(engine.runtime, "VOICE_COMMAND_TABLE", {})
    # User text hook (#456): off unless the test passes a path — no existing
    # test may ever spawn the developer's real hook executable.
    monkeypatch.setattr(engine.runtime, "TEXT_HOOK", text_hook or "")
    return engine.run_session(reader)


def test_readable_private_word_files_feed_inference_without_logging(tmp_path, capsys):
    hotwords = tmp_path / "hotwords.txt"
    hotwords.write_text("zebrafish observatory\n# sentinel-comment stays out\n")
    tails = tmp_path / "tails.txt"
    tails.write_text("sentinel tail phrase\n")

    entries = engine.runtime.load_hotwords("", str(hotwords))
    tail_lines = engine.runtime.load_tail_lines([], str(tails))

    # Positive controls: the file contents really do feed inference...
    assert entries == "zebrafish observatory"
    assert tail_lines == ["sentinel tail phrase"]
    # ...and reading them logs nothing — not even the comment line.
    err = capsys.readouterr().err
    assert err == ""


def test_cleanup_list_files_feed_without_logging(tmp_path, capsys):
    # The cleanup fillers/rules files hold the same kind of private content
    # as hotwords (#454): the loaders parse them, and nothing — not the
    # entries, not a comment, not a malformed line — reaches the log.
    fillers = tmp_path / "fillers.txt"
    fillers.write_text("sentinel-filler-word\n# sentinel-comment stays out\n")
    rules = tmp_path / "rules.txt"
    rules.write_text("drop-after: sentinel-phrase\nbogus sentinel-line\n")

    entries = engine.runtime._load_corrections([], str(fillers), "cleanup-fillers")
    parsed = engine.runtime.load_cleanup_rules([], str(rules))

    assert entries == ["sentinel-filler-word"]
    assert parsed == [("drop-after", "sentinel-phrase")]
    err = capsys.readouterr().err
    # Positive control: the malformed line really was detected...
    assert "malformed" in err
    # ...and its content (or any file content) is never logged.
    for sentinel in (
        "sentinel-filler-word",
        "sentinel-comment",
        "sentinel-phrase",
        "bogus sentinel-line",
    ):
        assert sentinel not in err


def test_cleanup_unreadable_file_warns_without_content(tmp_path, capsys):
    # A directory where the rules file should be: the warning names the
    # exception type only, the inline rules still apply.
    blocker = tmp_path / "block"
    blocker.mkdir()
    rules = engine.runtime.load_cleanup_rules(
        ["drop-after: inline-phrase"], str(blocker)
    )
    assert rules == [("drop-after", "inline-phrase")]
    err = capsys.readouterr().err
    assert "unreadable" in err
    assert str(blocker) not in err


def test_cleanup_drops_content_from_logs(monkeypatch, capsys):
    # Synthetic segments whose fillers and rule phrases stand in for private
    # dictation (#454): cleanup must act on them, and no log channel may
    # carry the content — the log stays char-counts-only. One round decodes
    # both segments into a single committed blob, so the filler and the
    # rule act on the joined text.
    filler_secret = "sentinel-filler-word"
    rule_secret = "sentinel-phrase"

    typed = []
    segments = [
        _privacy_seg(f"hello {filler_secret} world"),
        _privacy_seg(f"keep this {rule_secret} more"),
    ]
    # 0 = session ended with something typed.
    assert _run_synthetic_session(monkeypatch, segments, typed, cleanup=True) == 0
    # Positive controls: cleanup really ran on the synthetic content...
    assert typed == ["hello world keep this"]
    err = capsys.readouterr().err
    for secret in (filler_secret, rule_secret):
        assert secret not in err


def test_cleanup_emptied_segment_logs_a_fact_only(monkeypatch, capsys):
    # A segment cleanup empties completely: the drop is logged as a fact
    # only, the content never is, and nothing is typed (exit 3).
    filler_secret = "sentinel-filler-word"
    typed = []
    assert (
        _run_synthetic_session(
            monkeypatch, [_privacy_seg(f"{filler_secret}.")], typed, cleanup=True
        )
        == 3
    )
    assert typed == []
    err = capsys.readouterr().err
    assert "cleanup dropped a segment" in err
    assert filler_secret not in err


def test_replacement_table_feeds_without_logging(tmp_path, capsys):
    # The replacements file holds the same kind of private content as the
    # cleanup lists (#457): the loader parses it, and nothing — not an
    # entry, not a comment, not a malformed line — reaches the log.
    table = tmp_path / "replacements.txt"
    table.write_text(
        "sentinel-source => sentinel-target\n# sentinel-comment stays out\n"
        "bogus sentinel-line\n"
    )

    pairs = engine.runtime.load_replacements(["inline-one => two"], str(table))

    assert pairs == [("inline-one", "two"), ("sentinel-source", "sentinel-target")]
    err = capsys.readouterr().err
    # Positive control: the malformed line really was detected...
    assert "malformed" in err
    # ...and its content (or any file content) is never logged.
    for sentinel in (
        "sentinel-source",
        "sentinel-target",
        "sentinel-comment",
        "bogus sentinel-line",
        "inline-one",
    ):
        assert sentinel not in err


def test_replacement_unreadable_file_warns_without_content(tmp_path, capsys):
    # A directory where the table file should be: the warning names the
    # exception type only, the inline entries still apply.
    blocker = tmp_path / "block"
    blocker.mkdir()
    pairs = engine.runtime.load_replacements(["inline => two"], str(blocker))
    assert pairs == [("inline", "two")]
    err = capsys.readouterr().err
    assert "unreadable" in err
    assert str(blocker) not in err


def test_voice_command_file_feeds_without_logging(tmp_path, capsys):
    # The voice-commands file holds the same kind of private content as the
    # cleanup lists and the replacements table (#430): the loader parses it,
    # and nothing — not an entry, not a comment, not a malformed line —
    # reaches the log.
    cmds = tmp_path / "commands.txt"
    cmds.write_text(
        "sentinel-phrase => ctrl+shift+p\n# sentinel-comment stays out\n"
        "bogus sentinel-line\n"
    )

    table = engine.runtime.load_voice_commands(["sentinel-inline => ctrl+j"], str(cmds))

    # Positive controls: the file entry and the inline entry really feed the
    # table (built-ins included)...
    assert table[commands.phrase_key("sentinel-inline")] == [(29, 36)]  # ctrl+j
    assert table[commands.phrase_key("sentinel-phrase")] == [(29, 42, 25)]
    assert len(table) >= 10
    # ...and the malformed line was counted...
    err = capsys.readouterr().err
    assert "malformed" in err
    # ...with its content (or any file content) never logged.
    for sentinel in (
        "sentinel-inline",
        "sentinel-phrase",
        "sentinel-comment",
        "bogus sentinel-line",
        "ctrl+shift+p",
    ):
        assert sentinel not in err


def test_voice_commands_unreadable_file_warns_without_content(tmp_path, capsys):
    # A directory where the commands file should be: the warning names the
    # exception type only, the inline entries still apply.
    blocker = tmp_path / "block"
    blocker.mkdir()
    table = engine.runtime.load_voice_commands(
        ["sentinel-inline => ctrl+j"], str(blocker)
    )
    assert table[commands.phrase_key("sentinel-inline")] == [(29, 36)]
    err = capsys.readouterr().err
    assert "unreadable" in err
    assert str(blocker) not in err
    assert "sentinel-inline" not in err


def test_voice_command_phrase_never_reaches_the_model_or_the_log(monkeypatch, capsys):
    # Voice commands (#430): the match is local and post-decode. The command
    # phrase is delivered as key events — never typed, never committed (so it
    # never primes a decode prompt), and the log carries counts only. The
    # session here is the inline shape: one chunk, a held cadence decode,
    # and the final flush that commits it and fires the command.
    secret = "sentinel private command"
    sent = []
    monkeypatch.setattr(engine.runtime, "VOICE_COMMANDS", True)
    monkeypatch.setattr(
        engine.runtime,
        "VOICE_COMMAND_TABLE",
        commands.build_table([(secret, "ctrl+s")]),
    )
    # Pin the sibling tables too: the command match must act on the raw
    # utterance, and no developer-config table may interfere.
    monkeypatch.setattr(engine.runtime, "REPLACEMENTS", [])
    monkeypatch.setattr(engine.runtime, "CLEANUP_TEXT", False)
    # Size-faithful harness (#871): the chunk below is 1.0 s of audio — a
    # full chunk at the pinned cadence. The loop books pending by the
    # chunk's true length, so 1.0 s crosses MIN_PENDING_S (0.7) and the
    # cadence round decodes it but holds (the whisper floor clamps
    # commit_lag to 2.5 s, beyond the region); the command fires on the
    # final flush, which commits the whole thing.
    monkeypatch.setattr(engine.runtime, "CHUNK_S", 1.0)
    monkeypatch.setattr(
        engine.typing,
        "send_key_events",
        lambda combos: sent.append(list(combos)) or True,
    )

    calls = []

    def decode(audio, **kwargs):
        calls.append(kwargs)
        # One segment, word ending at 0.8 s of a 1.0 s region: the final
        # flush commits it whole and the untranscribed tail (0.2 s) is too
        # short for tail recovery. (A startup readiness probe decodes
        # first; the cadence round decodes the utterance but holds it at
        # the clamped lag; the final flush — the third call — commits and
        # fires the command.)
        word = SimpleNamespace(word=secret, start=0.0, end=0.8)
        return (
            [SimpleNamespace(text=secret, start=0.0, end=0.8, words=[word])],
            None,
        )

    chunks = iter([np.ones(16000, dtype=np.float32), None])
    reader = SimpleNamespace(
        read_chunk=lambda **kw: next(chunks),
        close=lambda: None,
        is_realtime=False,
        describe=lambda: "drain=EOF, buf=0b, thread_alive=False",
    )
    typed = []
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(
        engine.models, "build_model", lambda: SimpleNamespace(transcribe=decode)
    )
    monkeypatch.setattr(
        engine.models, "get_vad", lambda: lambda a: np.ones((len(a) + 511) // 512)
    )
    monkeypatch.setattr(state_files, "write_live_state", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_level", lambda *a, **kw: None)
    monkeypatch.setattr(state_files, "write_transcript", lambda *a, **kw: None)
    monkeypatch.setattr(
        engine.typing, "make_type", lambda: lambda text: typed.append(text) or True
    )
    monkeypatch.setattr(engine.typing, "notify_done", lambda: None)
    monkeypatch.setattr(engine.typing, "notify_ready", lambda: None)
    monkeypatch.setattr(engine.runtime, "STOPS", {"flag": False})
    # 3 = session ended, nothing typed: the command fired instead.
    assert engine.run_session(reader) == 3
    assert sent == [[(29, 31)]]  # ctrl+s
    assert typed == []
    # The command never reached the model as text: no decode ran primed
    # (committed stays empty after a command) and no kwarg carries the
    # phrase. (First call: the startup readiness probe. Second: the
    # cadence round — decodes, holds at the clamped lag, commits nothing.
    # Third: the final flush — commits the whole reading, command fires.)
    assert len(calls) == 3
    assert all("initial_prompt" not in kw for kw in calls)
    assert all(secret not in str(v) for kw in calls for v in kw.values())
    err = capsys.readouterr().err
    # The fact is logged — counts only, never the phrase.
    assert "voice command" in err
    assert secret not in err


def test_replacements_drop_content_from_logs(monkeypatch, capsys):
    # Synthetic segments whose substitution sources stand in for private
    # dictation (#457): the pass must act on them, and no log channel may
    # carry the content — the log stays char-counts-only.
    source_secret = "sentinel-source-phrase"
    typed = []
    segments = [_privacy_seg(f"call the {source_secret} now")]
    # 0 = session ended with something typed.
    assert (
        _run_synthetic_session(
            monkeypatch,
            segments,
            typed,
            replacements=[(source_secret, "HQ")],
        )
        == 0
    )
    # Positive control: the substitution really ran on the synthetic content...
    assert typed == ["call the HQ now"]
    err = capsys.readouterr().err
    assert source_secret not in err


def test_replacements_emptied_segment_logs_a_fact_only(monkeypatch, capsys):
    # A removal-only table that empties the segment: the drop is logged as
    # a fact only, the content never is, and nothing is typed (exit 3).
    source_secret = "sentinel-filler-word"
    typed = []
    assert (
        _run_synthetic_session(
            monkeypatch,
            [_privacy_seg(source_secret)],
            typed,
            replacements=[(source_secret, "")],
        )
        == 3
    )
    assert typed == []
    err = capsys.readouterr().err
    assert "replacements dropped a segment" in err
    assert source_secret not in err


def test_text_hook_rewrites_without_logging_content(tmp_path, monkeypatch, capsys):
    # The user hook (#456) receives the dictation text on its stdin and its
    # reply is typed: the private content travels through the child process,
    # and no log channel may carry it — not the text, not the hook's output,
    # not even the configured path.
    secret = "confidential customer account"
    hook = tmp_path / "sentinel-private-hook.sh"
    hook.write_text('#!/bin/sh\nprintf "[rewritten] %s" "$(cat)"\n')
    hook.chmod(0o755)
    # Running a hook is an explicit opt-out of strict offline (#456 decision
    # 2): the guard exists only under strict mode and strict refuses the
    # hook — so the run that exercises the hook is a non-strict run.
    monkeypatch.setitem(engine.runtime.CFG, "strict_offline", False)
    typed = []
    assert (
        _run_synthetic_session(
            monkeypatch, [_privacy_seg(secret)], typed, text_hook=str(hook)
        )
        == 0
    )
    # Positive controls: the hook really ran on the synthetic content and
    # its reply is what got typed...
    assert typed == [f"[rewritten] {secret}"]
    err = capsys.readouterr().err
    for forbidden in (secret, "[rewritten]", str(hook)):
        assert forbidden not in err


def test_strict_offline_refuses_the_hook_without_logging_it(
    tmp_path, monkeypatch, capsys
):
    # Decision 2 (#456): under strict offline the hook is refused — the
    # original text is typed, the script never runs (no marker in its
    # output), and the refusal names neither the path nor any content.
    # The hermetic config is strict offline by default.
    secret = "confidential customer account"
    hook = tmp_path / "sentinel-private-hook.sh"
    hook.write_text('#!/bin/sh\nprintf "[rewritten] %s" "$(cat)"\n')
    hook.chmod(0o755)
    typed = []
    assert (
        _run_synthetic_session(
            monkeypatch, [_privacy_seg(secret)], typed, text_hook=str(hook)
        )
        == 0
    )
    assert typed == [secret]  # the original, untouched
    err = capsys.readouterr().err
    assert "[rewritten]" not in err  # the script never ran
    assert str(hook) not in err
    assert secret not in err


def test_text_hook_child_env_carries_only_the_allowlist(tmp_path, monkeypatch, capsys):
    # Decision Q3 (#456, 2026-12-23): the hook child's environment is the
    # minimal documented allowlist — PATH, HOME, LANG, every LC_* and the
    # hook's own DICTATE_TEXT_HOOK* variables. This pins it in the REAL
    # child process (the unit suite pins the allowlist on a mocked
    # subprocess): a sentinel variable the application holds must never
    # reach the hook, and the hook's own PATH lookup must still work.
    secret = "sentinel-env-value"
    monkeypatch.setenv("SENTINEL_HOOK_ENV", secret)
    marker = tmp_path / "sentinel-env-marker.txt"
    hook = tmp_path / "sentinel-env-hook.sh"
    hook.write_text(
        "#!/bin/sh\n"
        f'printf "%s" "${{SENTINEL_HOOK_ENV-absent}}" > "{marker}"\n'
        'printf "[rewritten] %s" "$(cat)"\n'
    )
    hook.chmod(0o755)
    # Running a hook is an explicit opt-out of strict offline (#456
    # decision 2): pin the mode like the sibling hook tests do.
    monkeypatch.setitem(engine.runtime.CFG, "strict_offline", False)
    typed = []
    assert (
        _run_synthetic_session(
            monkeypatch, [_privacy_seg("hello there")], typed, text_hook=str(hook)
        )
        == 0
    )
    # Positive control: the hook really ran — its reply is what got typed
    # (printf/cat found through the allowlisted PATH).
    assert typed == ["[rewritten] hello there"]
    # The sentinel variable stayed with the application: the child saw it
    # unset, and its value never reached a log channel either.
    assert marker.read_text() == "absent"
    err = capsys.readouterr().err
    assert secret not in err


def test_hotword_leak_logging_omits_content(monkeypatch, capsys):
    secret = "zebrafish observatory per-disk glue"
    monkeypatch.setattr(
        engine.runtime, "HOTWORDS", "zebrafish observatory, per-disk, glue"
    )
    monkeypatch.setattr(
        engine.runtime, "HOTWORD_ENTRIES", ["zebrafish observatory", "per-disk", "glue"]
    )
    leaked = SimpleNamespace(text=secret, start=0.0, end=0.8, words=[])
    kwargs = {}
    typed = []
    # 3 = session ended, nothing typed: the dropped leak must not be typed.
    assert _run_synthetic_session(monkeypatch, [leaked], typed, kwargs) == 3
    assert typed == []

    # Positive controls: the hotwords reached the model and the leak path ran...
    assert kwargs.get("hotwords") == "zebrafish observatory, per-disk, glue"
    err = capsys.readouterr().err
    assert "hotword leak dropped" in err
    # ...and the dropped segment is logged as a character count only.
    assert "zebrafish" not in err
    assert "per-disk" not in err
    assert "glue" not in err


def test_session_sentinels_never_reach_the_log_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("HF_TOKEN", "sentinel-credential-token")
    secret = "confidential customer account"
    word = SimpleNamespace(word=secret, start=0.0, end=0.8)
    segment = SimpleNamespace(text=secret, start=0.0, end=0.8, words=[word])
    monkeypatch.setattr(engine.runtime, "HOTWORDS", "zebrafish observatory")
    monkeypatch.setattr(engine.runtime, "HOTWORD_ENTRIES", ["zebrafish observatory"])
    typed = []
    # Bracket the session the way the CLI brackets a real one.
    cli._log_line(f"START (foreground) pid={os.getpid()}")
    assert _run_synthetic_session(monkeypatch, [segment], typed) == 0
    cli._log_line("STOP (manual) session_pid=1")

    log = (tmp_path / "type-as-you-speak" / "live.log").read_text(encoding="utf-8")
    err = capsys.readouterr().err
    # Positive controls: the sentinel transcript was really typed and the
    # session's diagnostics (char counts) really were logged.
    assert secret in " ".join(typed)
    assert "chars" in err
    for channel in (log, err):
        assert secret not in channel
        assert "zebrafish" not in channel
        assert "sentinel-credential-token" not in channel


@pytest.mark.parametrize(
    "error,category",
    [
        (MemoryError("private-sentinel"), "insufficient memory"),
        (ImportError("private-sentinel"), "missing dependency"),
        (RuntimeError("CUDA driver private-sentinel"), "device unavailable"),
        (PermissionError("private-sentinel"), "permission denied"),
        (FileNotFoundError("private-sentinel"), "missing file"),
        (ValueError("private-sentinel"), "backend failure"),
        # CTranslate2's first-inference library-load message (#553): the
        # library pattern is the precise diagnosis and wins over the generic
        # cuda/cudnn token (a libcudnn load failure carries both).
        (
            RuntimeError("Library libcublas.so.12 is not found or cannot be loaded"),
            "GPU runtime library missing or unloadable",
        ),
        (
            RuntimeError("Library libcudnn.so.9 is not found or cannot be loaded"),
            "GPU runtime library missing or unloadable",
        ),
    ],
)
def test_backend_diagnostic_is_a_fixed_category(error, category):
    assert engine.engines.error_detail(error) == category


def test_unexpected_backend_startup_failure_keeps_payload_out_of_both_logs(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(engine.runtime, "CFG", {"strict_offline": False})
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *a: None)

    def fail():
        raise RuntimeError("CUDA driver private-sentinel")

    monkeypatch.setattr(engine.models, "_preload_nvidia", fail)
    assert engine.main() == 2
    log = engine.system._logfile().read_text()
    assert "device unavailable" in log
    assert "RuntimeError @" in log  # the payload-free fingerprint (#378)
    assert "private-sentinel" not in log + capsys.readouterr().err


def test_crash_fingerprint_carries_positions_not_content():
    try:
        raise RuntimeError("a private-sentinel phrase")
    except RuntimeError as error:
        fingerprint = engine.engines.crash_fingerprint(error)
    assert fingerprint.startswith("RuntimeError @ ")
    # The frame's own function name proves positions are recorded...
    assert "test_crash_fingerprint_carries_positions_not_content" in fingerprint
    # ...while the exception message never reaches the fingerprint.
    assert "private-sentinel" not in fingerprint


def test_crash_fingerprint_without_a_traceback_is_just_the_type():
    assert engine.engines.crash_fingerprint(RuntimeError("x")) == "RuntimeError"


def test_session_crash_logs_a_payload_free_fingerprint(monkeypatch, tmp_path, capsys):
    # #378: an uncaught session crash records a payload-free fingerprint —
    # exception type and frame positions — in the private log, so the log
    # regains root-cause ability. The status surfaces stay category-only.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(cli._config, "load_config", lambda: {"strict_offline": False})
    monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(cli.system, "_ensure_ydotool_daemon", lambda: None)
    monkeypatch.setattr(
        cli.lifecycle, "_acquire_lock", lambda filename, pid=None: cli._NullLock()
    )
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    monkeypatch.setattr(cli.system, "_remove_pid", lambda expected_pid=None: True)
    monkeypatch.setattr(cli.system, "_duck_restore_stale", lambda: None)
    monkeypatch.setattr(cli.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(cli.system, "_duck_off", lambda: None)

    def fail():
        raise RuntimeError("a private-sentinel phrase")

    monkeypatch.setattr(engine, "main", fail)
    assert cli.cmd_start(SimpleNamespace()) == 2
    output = capsys.readouterr()
    assert "Dictation interrupted: backend failure" in output.err
    assert "private-sentinel" not in output.err
    log = engine.system._logfile().read_text()
    assert "session crash: RuntimeError @ " in log
    assert "in cmd_start" in log  # the crash frame is recorded
    assert "private-sentinel" not in log
