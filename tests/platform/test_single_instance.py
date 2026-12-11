from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli
import type_as_you_speak


def _install_fake_gui(monkeypatch, calls: list) -> None:
    """Stand in for the real PySide6 module so cmd_gui can run in tests.

    Both the sys.modules entry and the package attribute must point at the
    fake: `from . import gui` resolves the package attribute first, and the
    real module may already be imported (and set as that attribute) by
    other tests in the same session."""
    fake = SimpleNamespace(main=lambda: calls.append("gui.main") or 0)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.gui", fake)
    monkeypatch.setattr(type_as_you_speak, "gui", fake, raising=False)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_second_acquire_is_denied_while_held(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 1111)
    try:
        assert holder is not None
        assert cli._acquire_lock("live.pid", 2222) is None
        # the holder's pid is what status / refusal messages read back
        assert cli._read_pid_file(tmp_path / "live.pid") == 1111
    finally:
        cli._release_lock(holder)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_lock_is_released_when_the_holder_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 1111)
    assert cli._acquire_lock("live.pid", 2222) is None
    cli._release_lock(holder)  # what the kernel does when the process dies
    again = cli._acquire_lock("live.pid", 2222)
    assert again is not None
    cli._release_lock(again)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_start_refuses_a_live_holder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 12345)
    try:
        monkeypatch.setattr(
            cli._config, "load_config", lambda: {"strict_offline": False}
        )
        monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
        assert cli.cmd_start(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    out = capsys.readouterr().out
    assert "already running" in out
    assert "12345" in out
    assert "tays stop" in out


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_refuses_without_calling_gui_main(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("gui.pid", 999)
    try:
        calls = []
        _install_fake_gui(monkeypatch, calls)
        monkeypatch.setattr(
            cli.system, "_notify", lambda summary, body: calls.append("notify")
        )
        assert cli.cmd_gui(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    assert calls == ["notify"]
    assert "settings already open" in capsys.readouterr().out


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_holds_the_lock_for_gui_mains_lifetime(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main():
        # while the window is open, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("gui.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.gui", fake)
    monkeypatch.setattr(type_as_you_speak, "gui", fake, raising=False)

    assert cli.cmd_gui(SimpleNamespace()) == 0
    assert observed["second_acquire"] is None, "a second window slipped through"
    # once the window has closed, the lock is free for the next launch
    after = cli._acquire_lock("gui.pid", 4242)
    assert after is not None
    cli._release_lock(after)


def _install_fake_monitor(monkeypatch, calls: list) -> None:
    """Stand in for the real PySide6 window module so cmd_monitor runs in
    tests (same both-sites patching as the gui fake)."""

    def fake_main(initial_tab: int = 0):
        calls.append(("monitor.main", initial_tab))
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", fake)
    monkeypatch.setattr(type_as_you_speak, "monitor", fake, raising=False)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_already_open_switches_tab_not_second_window(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("monitor.pid", 999)
    try:
        calls = []
        _install_fake_monitor(monkeypatch, calls)
        assert cli.cmd_monitor(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    assert calls == [], "an already-open window must not spawn a second one"
    assert "window already open" in capsys.readouterr().out
    assert (tmp_path / "window.request").read_text().strip().startswith("monitor:")


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_already_open_with_settings_targets_settings_tab(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("monitor.pid", 999)
    try:
        calls = []
        _install_fake_monitor(monkeypatch, calls)
        assert cli.cmd_monitor(SimpleNamespace(settings=True)) == 0
    finally:
        cli._release_lock(holder)
    assert calls == []
    assert (tmp_path / "window.request").read_text().strip().startswith("settings:")


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_opens_on_requested_tab(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    for settings, want_tab in ((False, 0), (True, 1)):
        calls = []
        _install_fake_monitor(monkeypatch, calls)
        assert cli.cmd_monitor(SimpleNamespace(settings=settings)) == 0
        assert calls == [("monitor.main", want_tab)], calls


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_holds_the_lock_for_monitor_mains_lifetime(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main(initial_tab: int = 0):
        # while the monitor is open, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("monitor.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", fake)
    monkeypatch.setattr(type_as_you_speak, "monitor", fake, raising=False)

    assert cli.cmd_monitor(SimpleNamespace()) == 0
    assert observed["second_acquire"] is None, "a second monitor slipped through"
    # once the monitor has closed, the lock is free for the next launch
    after = cli._acquire_lock("monitor.pid", 4242)
    assert after is not None
    cli._release_lock(after)


_WORKER = """
import os
from pathlib import Path
import sys
from type_as_you_speak import lifecycle, system
system._state_dir = lambda: Path(sys.argv[1])
print('ready', flush=True)
sys.stdin.readline()
lock = lifecycle._acquire_lock('live.pid', os.getpid())
print('held' if lock is not None else 'denied', flush=True)
sys.stdin.readline()
lifecycle._release_lock(lock)
"""


def _reply(process):
    ready, _, _ = select.select([process.stdout], [], [], 10)
    assert ready, "lock worker did not reach its synchronisation barrier"
    reply = process.stdout.readline().strip()
    assert reply, process.stderr.read()
    return reply


def _acquire_in_worker(process):
    process.stdin.write("acquire\n")
    process.stdin.flush()
    return _reply(process)


@contextmanager
def _worker(state):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", _WORKER, str(state)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert _reply(process) == "ready"
        yield process
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


@pytest.fixture
def isolated_start(tmp_path, monkeypatch):
    from type_as_you_speak import engine

    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(
        cli.system._config, "load_config", lambda: {"strict_offline": False}
    )
    for name in ("_prepare_env", "_duck_restore_stale", "_duck_off"):
        monkeypatch.setattr(cli.system, name, lambda: None)
    monkeypatch.setattr(cli.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(cli.system, "_log_line", lambda message: None)
    monkeypatch.setattr(engine, "main", lambda: 0)
    return tmp_path


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
@pytest.mark.parametrize("filename", ["live.pid", "gui.pid"])
def test_metadata_removal_keeps_the_same_lock_inode(tmp_path, monkeypatch, filename):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    lock = cli._acquire_lock(filename, os.getpid())
    try:
        inode = os.fstat(lock.fileno()).st_ino
        (tmp_path / filename).unlink()
        contender = cli._acquire_lock(filename, os.getpid())
        try:
            assert contender is None, "removing metadata bypassed the active lock"
        finally:
            cli._release_lock(contender)
        assert (tmp_path / filename).with_suffix(".lock").stat().st_ino == inode
    finally:
        cli._release_lock(lock)


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_shutdown_cannot_delete_successors_metadata(isolated_start, monkeypatch):
    state = isolated_start
    release = cli.lifecycle._release_lock
    with _worker(state) as successor:

        def handover(lock):
            release(lock)
            assert _acquire_in_worker(successor) == "held"
            (state / "live.json").write_text(json.dumps({"pid": successor.pid}))

        monkeypatch.setattr(cli.lifecycle, "_release_lock", handover)
        assert cli.cmd_start(SimpleNamespace()) == 0
        assert cli.system._read_pid() == successor.pid
        assert json.loads((state / "live.json").read_text())["pid"] == successor.pid
        contender = cli._acquire_lock("live.pid", os.getpid())
        try:
            assert contender is None
        finally:
            release(contender)


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_concurrent_start_has_only_one_winner(tmp_path):
    with _worker(tmp_path) as first, _worker(tmp_path) as second:
        for process in (first, second):
            process.stdin.write("acquire\n")
            process.stdin.flush()
        assert sorted([_reply(first), _reply(second)]) == ["denied", "held"]


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_killed_holder_releases_lock_despite_stale_pid(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    with _worker(tmp_path) as holder:
        assert _acquire_in_worker(holder) == "held"
        holder.kill()
        holder.wait(timeout=5)
        assert cli.system._read_pid() == holder.pid
        successor = cli._acquire_lock("live.pid", os.getpid())
        try:
            assert successor is not None
            assert cli.system._read_pid() == os.getpid()
        finally:
            cli._release_lock(successor)


def test_status_cannot_remove_metadata_published_after_its_read(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    (tmp_path / "live.pid").write_text("111\n")

    def publish_successor(pid):
        assert pid == 111
        (tmp_path / "live.pid").write_text("222\n")
        (tmp_path / "live.json").write_text('{"pid": 222}')
        return False

    monkeypatch.setattr(cli.system, "_alive", publish_successor)
    assert cli.system._is_running() == (False, None)
    assert cli.system._read_pid() == 222
    assert json.loads((tmp_path / "live.json").read_text())["pid"] == 222


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_late_stop_preserves_successor_state(isolated_start, monkeypatch):
    state = isolated_start
    duck_calls = []
    with _worker(state) as successor:
        monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 111))
        monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
        monkeypatch.setattr(
            cli.system, "_duck_off", lambda: duck_calls.append("restore")
        )
        monkeypatch.setattr(cli.system, "_notify", lambda *args: None)

        def stop_old(pid, sig):
            assert pid == 111
            assert _acquire_in_worker(successor) == "held"
            (state / "live.json").write_text(json.dumps({"pid": successor.pid}))

        monkeypatch.setattr(cli.lifecycle.os, "kill", stop_old)
        assert cli.cmd_stop(SimpleNamespace()) == 0
        assert cli.system._read_pid() == successor.pid
        assert (state / "live.json").exists()
        assert duck_calls == []


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_failed_startup_releases_guard_and_cleans_metadata(isolated_start, monkeypatch):
    def fail(pid):
        raise RuntimeError("synthetic audio setup failure")

    monkeypatch.setattr(cli.system, "_duck_on", fail)
    with pytest.raises(RuntimeError, match="synthetic audio setup failure"):
        cli.cmd_start(SimpleNamespace())
    assert cli.system._read_pid() is None
    successor = cli._acquire_lock("live.pid", os.getpid())
    try:
        assert successor is not None
    finally:
        cli._release_lock(successor)


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_failed_pid_write_does_not_leak_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    write_text = Path.write_text

    def fail(path, *args, **kwargs):
        if path.name == "live.pid":
            raise OSError("synthetic metadata write failure")
        return write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail)
    with pytest.raises(OSError, match="synthetic metadata write failure"):
        cli._acquire_lock("live.pid", os.getpid())
    monkeypatch.setattr(Path, "write_text", write_text)
    successor = cli._acquire_lock("live.pid", os.getpid())
    try:
        assert successor is not None
    finally:
        cli._release_lock(successor)


def test_late_cleanup_preserves_a_different_owners_metadata(
    isolated_start, monkeypatch
):
    state = isolated_start
    (state / "live.pid").write_text("222\n")
    (state / "live.json").write_text('{"pid": 222}')
    restored = []
    monkeypatch.setattr(cli.system, "_duck_off", lambda: restored.append(True))
    cli.lifecycle._cleanup_session(111)
    assert cli.system._read_pid() == 222
    assert json.loads((state / "live.json").read_text())["pid"] == 222
    assert restored == []


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_forced_stop_waits_for_guard_release_before_cleanup(
    isolated_start, monkeypatch
):
    state = isolated_start
    real_kill = os.kill
    requested = []
    restored = []
    with _worker(state) as holder:
        assert _acquire_in_worker(holder) == "held"
        monkeypatch.setattr(cli.system, "_alive", lambda pid: holder.poll() is None)
        monkeypatch.setattr(cli.system, "_duck_off", lambda: restored.append(True))
        monkeypatch.setattr(cli.system, "_notify", lambda *args: None)

        def delayed_kill(pid, sig):
            assert pid == holder.pid
            requested.append(sig)

        terminated = False

        def advance_exit(_seconds):
            nonlocal terminated
            if signal.SIGKILL in requested and not terminated:
                terminated = True
                real_kill(holder.pid, signal.SIGKILL)
                holder.wait(timeout=5)

        monkeypatch.setattr(cli.lifecycle.os, "kill", delayed_kill)
        monkeypatch.setattr(cli.lifecycle.time, "sleep", advance_exit)
        assert cli.cmd_stop(SimpleNamespace()) == 0
        assert cli.system._read_pid() is None
        assert restored == [True]


# ---- --detach: the applet's launch contract -----------------------------------


def _detach_env(monkeypatch, tmp_path):
    """Everything around the Popen call, stubbed; returns a launcher log."""
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(
        cli.system, "_privacy", SimpleNamespace(python_environment=lambda: {})
    )
    launched = []

    def _popen(cmd, **kw):
        launched.append((cmd, kw))
        return SimpleNamespace()

    monkeypatch.setattr(cli.subprocess, "Popen", _popen)
    return launched


def test_cmd_gui_detach_launches_a_detached_window_and_returns(tmp_path, monkeypatch):
    launched = _detach_env(monkeypatch, tmp_path)
    assert cli.cmd_gui(SimpleNamespace(detach=True)) == 0
    cmd, kw = launched[0]
    assert cmd == [sys.executable, "-m", "type_as_you_speak", "gui"]
    assert kw.get("start_new_session") is True, (
        "the window must outlive the caller (the applet)"
    )
    assert (tmp_path / "gui.log").is_file(), "window output goes to the log"


@pytest.mark.parametrize("settings,tab", [(False, "monitor"), (True, "settings")])
def test_cmd_monitor_detach_forwards_the_requested_tab(
    tmp_path, monkeypatch, settings, tab
):
    launched = _detach_env(monkeypatch, tmp_path)
    args = SimpleNamespace(detach=True, settings=settings)
    assert cli.cmd_monitor(args) == 0
    cmd, kw = launched[0]
    assert cmd[0:3] == [sys.executable, "-m", "type_as_you_speak"]
    if tab == "settings":
        assert cmd[-2:] == ["monitor", "--settings"]
    else:
        assert cmd[-1:] == ["monitor"]
    assert kw.get("start_new_session") is True


def test_detach_failure_reports_and_returns_one(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(
        cli.system, "_privacy", SimpleNamespace(python_environment=lambda: {})
    )

    def _popen(*a, **kw):
        raise OSError("fork failed")

    monkeypatch.setattr(cli.subprocess, "Popen", _popen)
    assert cli.cmd_gui(SimpleNamespace(detach=True)) == 1
    assert "failed to launch GUI" in capsys.readouterr().err


def test_cmd_gui_reports_the_missing_gui_extra(tmp_path, monkeypatch, capsys):
    # `from . import gui` reuses an already-imported module via the package
    # attribute WITHOUT touching sys.modules — so both the attribute and the
    # sys.modules entry must be cleared (the None entry is the documented way
    # to make a real import attempt raise ImportError).
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.delattr(type_as_you_speak, "gui", raising=False)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.gui", None)
    rc = cli.cmd_gui(SimpleNamespace())
    err = capsys.readouterr().err
    assert rc == 1
    assert "'gui' extra" in err
    assert "config" in err  # points at the config file as the alternative


def _fake_toggle(monkeypatch, tmp_path, log_text):
    """cmd_toggle with a detached child that dies within the 1.2 s poll."""
    from type_as_you_speak import lifecycle

    log = tmp_path / "live.log"
    log.write_text(log_text, encoding="utf-8")
    monkeypatch.setattr(lifecycle.system, "_prepare_env", lambda: None)
    monkeypatch.setattr(lifecycle.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(
        lifecycle.system, "_privacy", SimpleNamespace(python_environment=lambda: {})
    )
    monkeypatch.setattr(lifecycle.system, "_bounded_log", lambda *a: None)
    monkeypatch.setattr(lifecycle.system, "_logfile", lambda: log)
    monkeypatch.setattr(lifecycle.system, "_notify", lambda *a: None)
    monkeypatch.setattr(lifecycle, "_cleanup_session", lambda pid: None)
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        lifecycle.subprocess,
        "Popen",
        lambda *a, **k: SimpleNamespace(pid=4242, poll=lambda: 1, returncode=1),
    )
    return lifecycle.cmd_toggle(SimpleNamespace(model=None, json=False))


def test_toggle_failure_echoes_the_cause_line(tmp_path, monkeypatch, capsys):
    """The applet surfaces the last stderr line: it must carry the fix
    (the engine prints its error + remedy as its final log line)."""
    log_text = (
        "[live] START (foreground) pid=4242\n"
        "[live] engine=qwen needs the optional [qwen] extra: "
        "`pip install type-as-you-speak[qwen]` (installs the official "
        'qwen-asr package). Whisper is unaffected — set engine = "whisper" '
        "to keep the default.\n"
    )
    assert _fake_toggle(monkeypatch, tmp_path, log_text) == 1
    err = capsys.readouterr().err
    assert "session failed to start (exit 1)" in err
    lines = [line for line in err.splitlines() if line.strip()]
    assert lines[-1].startswith("  cause: [live] engine=qwen needs")
    assert "pip install type-as-you-speak[qwen]" in lines[-1]


def test_toggle_failure_with_an_empty_log_has_no_cause_line(
    tmp_path, monkeypatch, capsys
):
    assert _fake_toggle(monkeypatch, tmp_path, "") == 1
    err = capsys.readouterr().err
    assert "session failed to start (exit 1)" in err
    assert "cause:" not in err
