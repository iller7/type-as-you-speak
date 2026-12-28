import subprocess
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, config


def test_strict_offline_is_default_and_bad_values_cannot_enable_network(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    assert config.load_config()["strict_offline"] is True
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('strict_offline = "false"\n')
    assert config.load_config()["strict_offline"] is True
    path.write_text("strict_offline = false\n")
    assert config.load_config()["strict_offline"] is False
    monkeypatch.setenv("DICTATE_STRICT_OFFLINE", "typo")
    assert config.load_config()["strict_offline"] is True
    monkeypatch.setenv("DICTATE_STRICT_OFFLINE", "0")
    assert config.load_config()["strict_offline"] is False


@pytest.mark.parametrize("command", [cli.cmd_start, cli.cmd_toggle])
def test_guard_failure_stops_start_before_helpers_or_microphone(
    monkeypatch, capsys, command
):
    from type_as_you_speak import offline

    def fail():
        raise RuntimeError("network protection unavailable")

    monkeypatch.setattr(offline, "enforce", fail)
    monkeypatch.setattr(
        cli.system, "_prepare_env", lambda: pytest.fail("helpers started")
    )
    monkeypatch.setattr(cli._config, "load_config", lambda: {"strict_offline": True})
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    assert command(SimpleNamespace()) == 2
    assert "network protection unavailable" in capsys.readouterr().err


def test_guard_failure_refuses_the_session_before_preparation_or_capture(
    monkeypatch, capsys
):
    """The session-side twin of the CLI guard test above: strict-offline
    enforcement gates engine.main() itself, and a guard failure refuses the
    session with exit 2 before any session machinery runs.

    The stub mirrors the real guard's failure shape: a system-diagnostic
    cause embedded into the RuntimeError message and chained `from error`.
    What the session logs is the guard's own composed message — never the
    cause chain: no traceback, no cause type name. The real causes are
    always system-level diagnostics (seccomp library/errno/operation
    labels — enforce() never touches audio, config or user data), so the
    line carries no dictated text or hotwords."""
    from type_as_you_speak import engine

    def fail():
        try:
            raise OSError("libseccomp.so.2: cannot open shared object file")
        except OSError as cause:
            raise RuntimeError(
                f"Strict offline protection unavailable: {cause}"
            ) from cause

    monkeypatch.setattr(engine._offline, "enforce", fail)
    monkeypatch.setattr(engine.runtime, "CFG", {"strict_offline": True})
    monkeypatch.setattr(
        engine.signal, "signal", lambda *a: pytest.fail("signal handlers installed")
    )
    monkeypatch.setattr(
        engine.models,
        "_preload_nvidia",
        lambda: pytest.fail("model preparation started"),
    )
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda *a, **kw: pytest.fail("capture opened")
    )
    assert engine.main() == 2
    err = capsys.readouterr().err
    # The guard's composed message surfaces verbatim — the same `str(error)`
    # convention as `tays start` — and nothing else: no traceback, no cause
    # type name, the cause chain stays behind `from error`.
    assert "Strict offline protection unavailable" in err
    assert "libseccomp.so.2" in err
    assert "Traceback" not in err
    assert "OSError" not in err


@pytest.mark.skipif(sys.platform != "linux", reason="Linux seccomp process enforcement")
def test_network_guard_blocks_native_threads_and_exec_but_preserves_unix_ipc():
    code = r"""
import ctypes, errno, socket, subprocess, sys, threading
from type_as_you_speak import offline
ready = threading.Event()
run = threading.Event()
failures = []
def denied():
    for family in (socket.AF_INET, socket.AF_INET6):
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
            try:
                socket.socket(family, kind)
            except OSError as e:
                assert e.errno == errno.EPERM
            else:
                failures.append('network socket permitted')
def existing_thread():
    ready.set()
    run.wait()
    denied()
t = threading.Thread(target=existing_thread)
t.start()
ready.wait()
offline.enforce()
run.set()
t.join()
denied()
t = threading.Thread(target=denied)
t.start()
t.join()
assert not failures, failures
libc = ctypes.CDLL(None, use_errno=True)
assert libc.socket(socket.AF_INET, socket.SOCK_STREAM, 0) == -1
assert ctypes.get_errno() == errno.EPERM
library = offline._library()
for name in (b'io_uring_setup', b'io_uring_enter', b'io_uring_register'):
    number = library.seccomp_syscall_resolve_name(name)
    assert libc.syscall(number, 0, 0, 0, 0, 0, 0) == -1
    assert ctypes.get_errno() == errno.EPERM
left, right = socket.socketpair()
left.sendall(b'local IPC')
assert right.recv(9) == b'local IPC'
left.close(); right.close()
child = subprocess.run([sys.executable, '-c', 'import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM)'], capture_output=True)
assert child.returncode != 0 and b'Operation not permitted' in child.stderr
print('guard passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    assert "guard passed" in result.stdout


@pytest.mark.skipif(sys.platform != "linux", reason="Linux inherited descriptor policy")
def test_existing_internet_socket_prevents_strict_start():
    code = """
import socket
from type_as_you_speak import offline
existing = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    offline.enforce()
except RuntimeError as error:
    assert 'inherited' in str(error)
else:
    raise AssertionError('inherited network descriptor accepted')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr


def test_generated_setup_config_preserves_strict_default():
    import tomllib

    loaded = tomllib.loads(cli._sample_config_text())
    assert loaded["strict_offline"] is True
    assert loaded["condition_on_previous_text"] is False


@pytest.mark.parametrize(
    "live", [None, {"strict_offline": False, "network_guard": False}]
)
def test_status_uses_active_privacy_not_the_saved_checkbox(monkeypatch, live):
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 123))
    monkeypatch.setattr(cli.status, "_read_live_state", lambda pid: live)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    monkeypatch.setattr(
        cli._config,
        "load_config",
        lambda: {
            "model_name": "tiny.en",
            "device": "cpu",
            "strict_offline": True,
        },
    )
    status = cli._status_dict()
    assert status["strict_offline"] is (None if live is None else False)
    assert status["network_guard"] is (None if live is None else False)


@pytest.mark.parametrize("failure", ["init", "nnp", "tsync", "rule", "resolve", "load"])
def test_native_filter_failures_cannot_silently_enable_network(monkeypatch, failure):
    from type_as_you_speak import offline

    library = SimpleNamespace(
        seccomp_init=lambda action: None if failure == "init" else 1,
        seccomp_release=lambda context: None,
        seccomp_attr_set=lambda context, attr, value: (
            -1 if (failure, attr) in [("nnp", 3), ("tsync", 4)] else 0
        ),
        seccomp_syscall_resolve_name=lambda name: -1 if failure == "resolve" else 1,
        seccomp_rule_add_array=lambda *args: -1 if failure == "rule" else 0,
        seccomp_load=lambda context: -1 if failure == "load" else 0,
    )
    monkeypatch.setattr(offline, "_active", False)
    monkeypatch.setattr(offline.sys, "platform", "linux")
    monkeypatch.setattr(offline, "_library", lambda: library)
    with pytest.raises(RuntimeError, match="Strict offline protection unavailable"):
        offline.enforce()
    assert offline.active() is False


def test_inherited_ring_is_rejected_without_closing_it(monkeypatch, tmp_path):
    from type_as_you_speak import offline

    monkeypatch.setattr(offline.Path, "iterdir", lambda path: iter([tmp_path / "123"]))
    monkeypatch.setattr(offline.os, "readlink", lambda path: "anon_inode:[io_uring]")
    with pytest.raises(RuntimeError, match="inherited io_uring"):
        offline._reject_inherited_network()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux inherited descriptor policy")
def test_exec_inherited_live_io_uring_ring_fails_without_closing_it():
    """A real io_uring ring (SQPOLL where the kernel provides it) must block strict
    startup in a child that inherits it, with the descriptor left open.

    The kernel marks new rings close-on-exec, so the helper clears that flag
    first, modelling a parent that deliberately hands the ring over. The helper
    then replaces itself with the checked child via exec, so no process that
    created the ring goes through interpreter shutdown.
    """
    helper = r"""
import ctypes, fcntl, os, struct, sys
try:
    from type_as_you_speak import offline
    number = offline._library().seccomp_syscall_resolve_name(b"io_uring_setup")
except RuntimeError:
    os._exit(3)
if number == -1:
    os._exit(3)
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.argtypes = [ctypes.c_long, ctypes.c_int, ctypes.c_void_p]
libc.syscall.restype = ctypes.c_long
# Zeroed buffer sized for the largest current io_uring_params, so the
# kernel's read/write never overflows it on any kernel generation.
buffer = (ctypes.c_uint8 * 128)()
base = ctypes.addressof(buffer)
def create(flags, poll):
    # io_uring_params is sq_entries@0, cq_entries@4, flags@8, sq_thread_idle@16
    # on every kernel that ships io_uring; a 128-byte buffer absorbs the
    # kernel's write-back of its full struct on any generation.
    ctypes.memset(base, 0, 128)
    if flags:
        ctypes.memmove(base + 8, struct.pack("<I", flags), 4)
    if poll:
        ctypes.memmove(base + 16, struct.pack("<I", poll), 4)
    return libc.syscall(number, 256, ctypes.cast(buffer, ctypes.c_void_p))
fd = create(2, 200)  # IORING_SETUP_SQPOLL (1U << 1) with its required poll period
if fd < 0:
    fd = create(0, 0)  # no SQPOLL on this kernel: a plain ring still proves the guard
if fd < 0:
    os._exit(3)
fcntl.fcntl(fd, fcntl.F_SETFD, fcntl.fcntl(fd, fcntl.F_GETFD) & ~1)
check = sys.stdin.read()
os.execve(sys.executable, [sys.executable, "-c", check, str(fd)], dict(os.environ))
"""
    check = """
import os, sys
from type_as_you_speak import offline
fd = int(sys.argv[1])
try:
    offline.enforce()
except RuntimeError as error:
    assert 'inherited io_uring' in str(error)
    os.fstat(fd)  # descriptor must remain open
else:
    raise AssertionError('inherited io_uring ring accepted')
"""
    result = subprocess.run(
        [sys.executable, "-c", helper],
        input=check,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode == 3:
        pytest.skip("io_uring_setup unavailable or blocked on this kernel")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("flags,force", [([], False), (["--force"], True)])
def test_explicit_download_is_available_while_strict_mode_is_enabled(
    monkeypatch, capsys, flags, force
):
    from type_as_you_speak import model_cache, offline

    monkeypatch.setattr(
        cli._config,
        "load_config",
        lambda: {"engine": "whisper", "strict_offline": True, "model_name": "tiny.en"},
    )
    monkeypatch.setattr(
        offline,
        "enforce",
        lambda: pytest.fail("Downloads must stay outside the dictation guard"),
    )

    def download(name, requested_force):
        assert name == "tiny.en"
        assert requested_force is force

    monkeypatch.setattr(model_cache, "_download_and_validate", download)
    assert cli.main(["download", *flags]) == 0
    assert "Model downloaded" in capsys.readouterr().out


def test_missing_native_library_cannot_silently_enable_network(monkeypatch):
    from type_as_you_speak import offline

    monkeypatch.setattr(offline, "_active", False)
    monkeypatch.setattr(offline.sys, "platform", "linux")
    monkeypatch.setattr(offline.ctypes.util, "find_library", lambda name: None)
    with pytest.raises(RuntimeError, match="install libseccomp"):
        offline.enforce()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux-only libseccomp")
def test_library_exposes_working_seccomp_signatures():
    from type_as_you_speak import offline

    lib = offline._library()
    assert lib.seccomp_syscall_resolve_name(b"socket") >= 0


def test_check_passes_zero_and_fails_nonzero():
    from type_as_you_speak import offline

    assert offline._check(0, "op") is None
    with pytest.raises(RuntimeError, match="op failed"):
        offline._check(-1, "op")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux /proc descriptor policy")
def test_reject_inherited_allows_unix_but_rejects_internet_sockets():
    import socket as _socket

    from type_as_you_speak import offline

    # A local IPC socketpair is fine; an Internet socket must be refused.
    left, right = _socket.socketpair()
    try:
        offline._reject_inherited_network()  # unix sockets are allowed
        with _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM) as net:
            with pytest.raises(RuntimeError, match="inherited network socket"):
                offline._reject_inherited_network()
            assert net.fileno() > 0  # the offending fd stays open
    finally:
        left.close()
        right.close()


def test_enforce_is_a_noop_once_active(monkeypatch):
    from type_as_you_speak import offline

    monkeypatch.setattr(offline, "_active", True)
    offline.enforce()  # must return immediately without touching the library
    assert offline.active() is True


def test_enforce_refuses_non_linux_before_touching_any_library(monkeypatch):
    from type_as_you_speak import offline

    monkeypatch.setattr(offline, "_active", False)
    monkeypatch.setattr(offline.sys, "platform", "darwin")
    with pytest.raises(RuntimeError, match="requires Linux"):
        offline.enforce()
    assert offline.active() is False


def test_uncached_strict_model_does_not_open_the_microphone(monkeypatch, capsys):
    from type_as_you_speak import engine, offline

    monkeypatch.setattr(offline, "enforce", lambda: None)
    monkeypatch.setattr(offline, "active", lambda: True)
    monkeypatch.setattr(
        engine.runtime, "CFG", {**engine.runtime.CFG, "strict_offline": True}
    )
    monkeypatch.setattr(engine.runtime, "RUNTIME", {})
    monkeypatch.setattr(engine.signal, "signal", lambda *args: None)
    monkeypatch.setattr(engine.models, "_preload_nvidia", lambda: None)

    def missing():
        raise RuntimeError("Use tays download before strict offline dictation")

    monkeypatch.setattr(engine.models, "build_model", missing)
    monkeypatch.setattr(
        engine.audio, "AudioReader", lambda: pytest.fail("microphone opened")
    )
    assert engine.main() == 2
    assert "tays download" in capsys.readouterr().err


def test_successful_start_enforces_policy_before_session_helpers(monkeypatch):
    from type_as_you_speak import engine, offline

    events = []
    monkeypatch.setattr(cli._config, "load_config", lambda: {"strict_offline": True})
    monkeypatch.setattr(offline, "enforce", lambda: events.append("guard"))
    monkeypatch.setattr(
        cli.system, "_prepare_env", lambda: events.append("environment")
    )
    monkeypatch.setattr(
        cli.system, "_ensure_ydotool_daemon", lambda: events.append("helpers")
    )
    monkeypatch.setattr(
        cli.lifecycle, "_acquire_lock", lambda filename, pid=None: cli._NullLock()
    )
    # Order-of-operations only — the start preflight has its own tests
    # (test_single_instance.py, #288 first-load walk).
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    monkeypatch.setattr(cli.system, "_remove_pid", lambda expected_pid=None: True)
    monkeypatch.setattr(cli.system, "_log_line", lambda *args: None)
    monkeypatch.setattr(cli.system, "_duck_restore_stale", lambda: None)
    monkeypatch.setattr(cli.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(cli.system, "_duck_off", lambda: None)
    monkeypatch.setattr(engine, "main", lambda: events.append("engine") or 0)
    assert cli.cmd_start(SimpleNamespace()) == 0
    assert events == ["guard", "environment", "helpers", "engine"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux inherited descriptor policy")
@pytest.mark.parametrize("stdio", [False, True])
def test_exec_inherited_internet_socket_fails_without_closing_it(stdio):
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as network:
        descriptor = 0 if stdio else network.fileno()
        code = f"""
import os
from type_as_you_speak import offline
try:
    offline.enforce()
except RuntimeError as error:
    assert 'inherited network socket' in str(error)
    os.fstat({descriptor})
else:
    raise AssertionError('inherited socket accepted')
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            pass_fds=() if stdio else (network.fileno(),),
            stdin=network if stdio else None,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
