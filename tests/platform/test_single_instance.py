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


@pytest.fixture(autouse=True)
def _no_real_tray_launch(monkeypatch):
    """#926 wired a tray reconcile into cmd_monitor's fresh-launch path.
    These tests are about the single-instance lock, not the tray — without
    a stub the reconcile really runs ``tays tray --detach``, and the child
    outlives the test: it flocks the temporary state dir but registers on
    the real session bus, leaving orphan tray icons on the developer's
    panel (observed 2026-12-29: one run of this file leaked 9 processes)."""
    monkeypatch.setattr(cli, "_reconcile_tray_on_start", lambda: None)


# The fake monitor modules below stand in for monitor.TAB_INDEX — the one
# tab name→index map (#801; it lives in monitor.py, which needs the gui
# extra, so it is not imported here). The guard test below pins the
# stand-in to the real map by parsing the source.
_TAB_INDEX_STANDIN = {
    "monitor": 0,
    "history": 1,
    "settings": 2,
    "model": 2,
    "system": 3,
    "corrections": 4,
    "typing_stability": 5,
    "advanced": 5,
    "about": 6,
}


def test_fake_tab_index_stands_in_for_the_real_owner():
    # Parse monitor.py's source (find_spec does not execute the module, so
    # no PySide6 import happens here) and pin the stand-in above to it —
    # the fakes may not drift from the map they stand in for.
    import ast
    import importlib.util
    from pathlib import Path

    spec = importlib.util.find_spec("type_as_you_speak.monitor")
    assert spec is not None and spec.origin
    tree = ast.parse(Path(spec.origin).read_text(encoding="utf-8"))
    real = None
    for node in tree.body:  # module level only
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "TAB_INDEX" for t in node.targets
        ):
            real = ast.literal_eval(node.value)
    assert real is not None, "monitor.py must own TAB_INDEX"
    assert real == _TAB_INDEX_STANDIN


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


@pytest.mark.parametrize(
    "scenario",
    ["live-holder", "stale-holder", "no-metadata", "no-pid-metadata"],
    ids=["live-holder", "stale-holder", "no-metadata", "no-pid-metadata"],
)
def test_windows_lock_fallback_follows_pid_liveness(tmp_path, monkeypatch, scenario):
    # Windows has no flock: the pid file plus a liveness probe is the whole
    # ownership guard there. A live foreign session must be refused; a stale
    # or missing one may be taken over — _NullLock stands in for the
    # unavailable kernel lock.
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(os, "name", "nt")
    if scenario == "live-holder":
        (tmp_path / "live.pid").write_text("999999\n")
        monkeypatch.setattr(cli.system, "_alive", lambda pid: True)
        assert cli._acquire_lock("live.pid", 12345) is None
        assert cli._read_pid_file(tmp_path / "live.pid") == 999999
        return
    if scenario == "no-pid-metadata":
        # The monitor probe passes pid=None: the lock is taken but no pid
        # metadata is written — the pid file belongs to whoever holds the
        # window, not to the probe.
        lock = cli._acquire_lock("live.pid", None)
        assert isinstance(lock, cli._NullLock)
        assert not (tmp_path / "live.pid").exists()
        return
    if scenario == "stale-holder":
        (tmp_path / "live.pid").write_text("999999\n")
        monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
    lock = cli._acquire_lock("live.pid", 12345)
    assert isinstance(lock, cli._NullLock)
    lock.close()  # the placeholder accepts close() like a real lock handle
    assert cli._read_pid_file(tmp_path / "live.pid") == 12345


def test_ownership_rejects_a_pidfile_naming_another_process(tmp_path):
    # The guard matches the pidfile against the kernel's flock on the exact
    # inode. A pidfile rewritten to name someone else fails the match before
    # any signal could reach the wrong process.
    (tmp_path / "live.pid").write_text("2222\n")
    assert cli.lifecycle._owns_guard(tmp_path / "live.pid", 1111) is False


@pytest.mark.skipif(not hasattr(select, "poll"), reason="select.poll is Unix-only")
def test_wait_for_exit_reports_when_the_guard_fd_becomes_readable():
    # The exit wait polls the pidfd: readable means the process is gone,
    # silence within the budget means it is still running.
    read_fd, write_fd = os.pipe()
    try:
        assert cli.lifecycle._wait_for_exit(read_fd, 0) is False
        os.write(write_fd, b"x")
        assert cli.lifecycle._wait_for_exit(read_fd, 0) is True
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_stop_owner_refuses_pids_it_must_not_signal(tmp_path):
    # The guard never falls back to a bare PID: pid <= 0, the caller
    # itself, or a platform without pidfd support — all refuse before any
    # signal could be sent.
    pidfile = tmp_path / "live.pid"
    assert cli.lifecycle._stop_owner(pidfile, 0, escalate=False) is False
    assert cli.lifecycle._stop_owner(pidfile, -1, escalate=False) is False
    assert cli.lifecycle._stop_owner(pidfile, os.getpid(), escalate=False) is False


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_start_refuses_a_live_holder(monkeypatch, capsys):
    # #798: the lock and the pid read both resolve through the owner's
    # directory — no seam stub needed for them to meet.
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
def test_cmd_start_json_already_running_is_idempotent_zero(
    tmp_path, monkeypatch, capsys
):
    # #587: `tays start` is idempotent — a live holder is a success, not
    # an error, in both human and JSON modes (callers distinguish via
    # the message / status payload, not the exit code).
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("live.pid", 12345)
    try:
        monkeypatch.setattr(
            cli._config, "load_config", lambda: {"strict_offline": False}
        )
        monkeypatch.setattr(cli.system, "_prepare_env", lambda: None)
        monkeypatch.setattr(
            cli.status, "_status_dict", lambda: {"running": True, "pid": 12345}
        )
        assert cli.cmd_start(SimpleNamespace(json=True)) == 0
    finally:
        cli._release_lock(holder)
    assert json.loads(capsys.readouterr().out)["running"] is True


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_alias_brings_the_open_window_to_the_settings_tab(
    tmp_path, monkeypatch, capsys
):
    # `tays gui` is an alias that rides the monitor's single-instance
    # protocol: an open window is switched to the Settings tab and raised,
    # never duplicated.
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("monitor.pid", 999)
    try:
        calls = []
        _install_fake_monitor(monkeypatch, calls)
        assert cli.cmd_gui(SimpleNamespace()) == 0
    finally:
        cli._release_lock(holder)
    assert calls == [], "an already-open window must not spawn a second one"
    assert "window already open" in capsys.readouterr().out
    assert (tmp_path / "window.request").read_text().strip().startswith("settings:")


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_gui_alias_opens_the_monitor_on_the_settings_tab_and_holds_its_lock(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main(initial_tab: int = 0, **_kw):
        observed["tab"] = initial_tab
        # while the window is open, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("monitor.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main, TAB_INDEX=_TAB_INDEX_STANDIN)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", fake)
    monkeypatch.setattr(type_as_you_speak, "monitor", fake, raising=False)

    assert cli.cmd_gui(SimpleNamespace()) == 0
    assert observed["tab"] == 2, "the alias must open on the Settings tab"
    assert observed["second_acquire"] is None, "a second window slipped through"
    # once the window has closed, the lock is free for the next launch
    after = cli._acquire_lock("monitor.pid", 4242)
    assert after is not None
    cli._release_lock(after)


def _install_fake_monitor(monkeypatch, calls: list) -> None:
    """Stand in for the real PySide6 window module so cmd_monitor runs in
    tests (same both-sites patching as the gui fake)."""

    def fake_main(initial_tab: int = 0, **_kw):
        # Records any extra kwargs too: since #647 the Monitor hosts no
        # pill, so monitor.main must be called with the tab alone.
        calls.append(("monitor.main", initial_tab, _kw))
        return 0

    fake = SimpleNamespace(main=fake_main, TAB_INDEX=_TAB_INDEX_STANDIN)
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
@pytest.mark.parametrize(
    "tab,want", [("history", 1), ("about", 6), ("system", 3), ("monitor", 0)]
)
def test_cmd_monitor_tab_opens_the_named_tab(tmp_path, monkeypatch, tab, want):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    calls = []
    _install_fake_monitor(monkeypatch, calls)
    assert cli.cmd_monitor(SimpleNamespace(tab=tab, settings=False)) == 0
    assert calls == [("monitor.main", want, {})], calls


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
    for settings, want_tab in ((False, 0), (True, 2)):
        calls = []
        _install_fake_monitor(monkeypatch, calls)
        assert cli.cmd_monitor(SimpleNamespace(settings=settings)) == 0
        assert calls == [("monitor.main", want_tab, {})], calls


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_holds_the_lock_for_monitor_mains_lifetime(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main(initial_tab: int = 0, **_kw):
        # while the monitor is open, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("monitor.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main, TAB_INDEX=_TAB_INDEX_STANDIN)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", fake)
    monkeypatch.setattr(type_as_you_speak, "monitor", fake, raising=False)

    assert cli.cmd_monitor(SimpleNamespace()) == 0
    assert observed["second_acquire"] is None, "a second monitor slipped through"
    # once the monitor has closed, the lock is free for the next launch
    after = cli._acquire_lock("monitor.pid", 4242)
    assert after is not None
    cli._release_lock(after)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_monitor_does_not_host_the_pill(tmp_path, monkeypatch):
    # #647: the pill is its own process — the Monitor window no longer
    # hosts it, even with pill_mode on.
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.system._config, "load_config", lambda: {"pill_mode": True})
    calls: list = []
    _install_fake_monitor(monkeypatch, calls)
    assert cli.cmd_monitor(SimpleNamespace(tab=None, settings=False)) == 0
    assert calls == [("monitor.main", 0, {})], calls


# ---- the pill is its own window (#647) ---------------------------------------


def _install_fake_pill(monkeypatch, calls: list) -> None:
    """Stand-in for the real PySide6 pill module so cmd_pill runs in tests
    (same both-sites patching as the monitor fake)."""

    def fake_main():
        calls.append("pill.main")
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.pill", fake)
    monkeypatch.setattr(type_as_you_speak, "pill", fake, raising=False)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_pill_opens_and_holds_the_lock(tmp_path, monkeypatch):
    # #647: the pill is its own single-instance window — mirroring the
    # tray's pattern. While it is up a second launch is denied; once it
    # closes the lock is free for the next dictation.
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    observed = {}

    def fake_main():
        observed["called"] = True
        # while the pill is up, a second launch must be denied
        observed["second_acquire"] = cli._acquire_lock("pill.pid", 4242)
        return 0

    fake = SimpleNamespace(main=fake_main)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.pill", fake)
    monkeypatch.setattr(type_as_you_speak, "pill", fake, raising=False)

    assert cli.cmd_pill(SimpleNamespace(detach=False)) == 0
    assert observed.get("called") is True
    assert observed["second_acquire"] is None, "a second pill slipped through"
    # once the pill has closed, the lock is free for the next launch
    after = cli._acquire_lock("pill.pid", 4242)
    assert after is not None
    cli._release_lock(after)


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_pill_already_running_is_a_clean_noop(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("pill.pid", 999)
    try:
        calls: list = []
        _install_fake_pill(monkeypatch, calls)
        assert cli.cmd_pill(SimpleNamespace(detach=False)) == 0
    finally:
        cli._release_lock(holder)
    assert calls == [], "an already-open pill must not spawn a second one"
    assert "already running" in capsys.readouterr().out


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_start_launches_the_pill_when_pill_mode_is_on(isolated_start, monkeypatch):
    # #647/#834: starting dictation launches the pill as its own detached
    # process while no Monitor window is open, and no longer leaves the
    # orphan-prone window.request hand-off behind. An open Monitor suppresses
    # the auto-launch (its Live tab already shows the same surface).
    _notes, launched = _preflight_env(
        monkeypatch, isolated_start, {"strict_offline": False, "pill_mode": True}
    )
    assert cli.cmd_start(SimpleNamespace()) == 0
    assert len(launched) == 1, launched
    cmd, kw = launched[0]
    assert cmd[-1] == "pill"
    assert kw.get("start_new_session") is True, "the pill must outlive the start"
    assert not (isolated_start / "window.request").exists()


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_start_leaves_an_already_open_pill_alone(isolated_start, monkeypatch):
    # Single instance: with a pill up, starting dictation spawns nothing.
    _notes, launched = _preflight_env(
        monkeypatch, isolated_start, {"strict_offline": False, "pill_mode": True}
    )
    holder = cli.lifecycle._acquire_lock("pill.pid", 999)
    try:
        assert cli.cmd_start(SimpleNamespace()) == 0
    finally:
        cli.lifecycle._release_lock(holder)
    assert launched == []


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_start_does_not_launch_the_pill_when_the_monitor_is_open(
    isolated_start, monkeypatch
):
    # #834: the Monitor's Live tab already renders the same phase/waveform/
    # transcript card, so an auto-launched pill would only duplicate it (and
    # on Wayland it re-centres, which reads as a glitch). While a Monitor
    # window is open the start path skips the pill; the Monitor's Show Pill
    # button remains the manual path for users who want both surfaces.
    _notes, launched = _preflight_env(
        monkeypatch, isolated_start, {"strict_offline": False, "pill_mode": True}
    )
    holder = cli.lifecycle._acquire_lock("monitor.pid", 999)
    try:
        assert cli.cmd_start(SimpleNamespace()) == 0
    finally:
        cli.lifecycle._release_lock(holder)
    assert launched == []


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_start_without_pill_mode_launches_no_pill(isolated_start, monkeypatch):
    _notes, launched = _preflight_env(
        monkeypatch, isolated_start, {"strict_offline": False}
    )
    assert cli.cmd_start(SimpleNamespace()) == 0
    assert launched == []
    assert not (isolated_start / "window.request").exists()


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

    # #798: the owner's state directory is the one seam. conftest isolates
    # XDG_STATE_HOME per test; system._state_dir delegates to the owner and
    # creates the directory 0700; every protocol path resolves through it —
    # in this process and in the _worker children, which inherit the same
    # environment. No stub: the lock, the pid read and the worker all meet.
    state = cli.system._state_dir()
    monkeypatch.setattr(
        cli.system._config, "load_config", lambda: {"strict_offline": False}
    )
    for name in (
        "_prepare_env",
        "_ensure_ydotool_daemon",
        "_duck_restore_stale",
        "_duck_off",
    ):
        monkeypatch.setattr(cli.system, name, lambda: None)
    monkeypatch.setattr(cli.system, "_duck_on", lambda pid: None)
    monkeypatch.setattr(cli.system, "_log_line", lambda message: None)
    monkeypatch.setattr(engine, "main", lambda: 0)
    return state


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
def test_killed_holder_releases_lock_despite_stale_pid(monkeypatch):
    # #798: the worker and the parent meet on the owner's directory — the
    # child inherits the isolated XDG environment and the argv seam points
    # at the same place.
    state = cli.system._state_dir()
    with _worker(state) as holder:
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


def test_status_cannot_remove_metadata_published_after_its_read(monkeypatch):
    # #798: the metadata resolves through the owner, so the race is between
    # two writers of the owner's directory, not a stubbed one.
    state = cli.system._state_dir()
    (state / "live.pid").write_text("111\n")

    def publish_successor(pid):
        assert pid == 111
        (state / "live.pid").write_text("222\n")
        (state / "live.json").write_text('{"pid": 222}')
        return False

    monkeypatch.setattr(cli.system, "_alive", publish_successor)
    assert cli.system._is_running() == (False, None)
    assert cli.system._read_pid() == 222
    assert json.loads((state / "live.json").read_text())["pid"] == 222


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

        def stop_old(fd, sig):
            assert fd == 112
            assert _acquire_in_worker(successor) == "held"
            (state / "live.json").write_text(json.dumps({"pid": successor.pid}))

        _fake_handle(monkeypatch, stop_old, 111)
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

        def delayed_kill(fd, sig):
            assert fd == holder.pid + 1
            requested.append(sig)

        terminated = False

        def advance_exit(_seconds):
            nonlocal terminated
            if signal.SIGKILL in requested and not terminated:
                terminated = True
                real_kill(holder.pid, signal.SIGKILL)
                holder.wait(timeout=5)

        _fake_handle(monkeypatch, delayed_kill, holder.pid)

        def wait(fd, seconds):
            advance_exit(seconds)
            return terminated

        monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", wait)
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


def test_cmd_gui_detach_launches_the_monitor_detached_on_the_settings_tab(
    tmp_path, monkeypatch
):
    launched = _detach_env(monkeypatch, tmp_path)
    assert cli.cmd_gui(SimpleNamespace(detach=True)) == 0
    cmd, kw = launched[0]
    assert cmd[-2:] == ["monitor", "--settings"], (
        "the alias launches the monitor window on the Settings tab"
    )
    assert kw.get("start_new_session") is True, (
        "the window must outlive the caller (the applet)"
    )
    assert (tmp_path / "monitor.log").is_file(), "window output goes to the log"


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
    assert "failed to launch window" in capsys.readouterr().err


def test_cmd_gui_reports_the_missing_gui_extra(tmp_path, monkeypatch, capsys):
    # The alias rides the monitor's import path, so the missing-extra report
    # is the monitor's (one message, not a copy). `from . import monitor`
    # reuses an already-imported module via the package attribute WITHOUT
    # touching sys.modules — so both the attribute and the sys.modules entry
    # must be cleared (the None entry is the documented way to make a real
    # import attempt raise ImportError).
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.delattr(type_as_you_speak, "monitor", raising=False)
    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", None)
    rc = cli.cmd_gui(SimpleNamespace())
    err = capsys.readouterr().err
    assert rc == 1
    assert "'gui' extra" in err


# ---- stop / toggle: the remaining branches ---------------------------------------


def _stop_env(monkeypatch, state, running):
    """Everything cmd_stop/cmd_toggle touch around the signal, stubbed."""
    monkeypatch.setattr(cli.system, "_state_dir", lambda: state)
    monkeypatch.setattr(cli.system, "_is_running", lambda: running)
    monkeypatch.setattr(cli.system, "_log_line", lambda message: None)
    monkeypatch.setattr(cli.system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(cli.system, "_notify", lambda *args: None)
    monkeypatch.setattr(cli.lifecycle.time, "sleep", lambda _: None)


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_stop_when_not_running_cleans_stale_state_and_reports(
    isolated_start, monkeypatch, capsys, as_json
):
    # A stop with nothing running is not an error: clean stale session state
    # and report success (the applet calls stop blindly).
    _stop_env(monkeypatch, isolated_start, (False, None))
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": False})
    assert cli.cmd_stop(SimpleNamespace(json=as_json)) == 0
    out = capsys.readouterr().out
    if as_json:
        assert json.loads(out)["running"] is False
    else:
        assert "not running" in out


def _fake_handle(monkeypatch, send, pid=111):
    closed = []
    monkeypatch.setattr(
        cli.lifecycle,
        "os",
        SimpleNamespace(
            name=os.name,
            getpid=lambda: 99999999,
            pidfd_open=lambda number: number + 1,
            close=closed.append,
        ),
    )
    monkeypatch.setattr(
        cli.lifecycle,
        "signal",
        SimpleNamespace(
            SIGTERM=signal.SIGTERM,
            SIGKILL=signal.SIGKILL,
            SIGUSR1=signal.SIGUSR1,  # cancel (#458)
            pidfd_send_signal=send,
        ),
    )
    monkeypatch.setattr(cli.lifecycle, "_owns_guard", lambda path, owner: owner == pid)
    monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", lambda fd, seconds: True)
    return closed


@pytest.mark.parametrize("vanish_on", [signal.SIGTERM, signal.SIGKILL])
def test_stop_tolerates_exit_before_signal(isolated_start, monkeypatch, vanish_on):
    signals = []
    _stop_env(monkeypatch, isolated_start, (True, 111))

    def send(fd, sig):
        signals.append(sig)
        if sig == vanish_on:
            monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
            raise ProcessLookupError

    closed = _fake_handle(monkeypatch, send)
    monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", lambda *args: False)
    assert cli.cmd_stop(SimpleNamespace()) == 0
    assert signals == (
        [signal.SIGTERM]
        if vanish_on == signal.SIGTERM
        else [signal.SIGTERM, signal.SIGKILL]
    )
    assert closed == [112]


@pytest.mark.parametrize("current,expected", [(222, 0), (111, 1)])
def test_timeout_requires_confirmed_ownership(
    isolated_start, monkeypatch, current, expected
):
    signals = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    closed = _fake_handle(monkeypatch, lambda fd, sig: signals.append(sig))
    owners = iter([True, False])
    monkeypatch.setattr(cli.lifecycle, "_owns_guard", lambda *a: next(owners))
    monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", lambda *a: False)
    observations = iter([(True, 111), (True, current)])
    monkeypatch.setattr(cli.system, "_is_running", lambda: next(observations))
    assert cli.cmd_toggle(SimpleNamespace()) == expected
    assert signals == [signal.SIGTERM]
    assert closed == [112]


def test_stop_reports_failure_when_holder_survives_both_signals(
    isolated_start, monkeypatch
):
    signals = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    closed = _fake_handle(monkeypatch, lambda fd, sig: signals.append(sig))
    monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", lambda *a: False)
    assert cli.cmd_stop(SimpleNamespace()) == 1
    assert signals == [signal.SIGTERM, signal.SIGKILL]
    assert closed == [112]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux kernel flock ownership")
def test_wrong_pid_with_a_held_lock_cannot_be_signalled(isolated_start, monkeypatch):
    with _worker(isolated_start) as holder, _worker(isolated_start) as unrelated:
        assert _acquire_in_worker(holder) == "held"
        path = isolated_start / "live.pid"
        assert cli.lifecycle._owns_guard(path, holder.pid)
        path.write_text(str(unrelated.pid))
        assert cli.cmd_stop(SimpleNamespace()) == 1
        assert unrelated.poll() is None
        assert holder.poll() is None


def test_stop_reports_json_when_asked(isolated_start, monkeypatch, capsys):
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
    _fake_handle(monkeypatch, lambda pid, sig: None)
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": False})
    assert cli.cmd_stop(SimpleNamespace(json=True)) == 0
    assert json.loads(capsys.readouterr().out)["running"] is False


def test_toggle_stops_a_running_session(isolated_start, monkeypatch, capsys):
    signals = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
    _fake_handle(monkeypatch, lambda pid, sig: signals.append(sig))
    assert cli.cmd_toggle(SimpleNamespace()) == 0
    assert signals == [signal.SIGTERM]
    assert "stopped" in capsys.readouterr().out


def test_stop_announces_the_state_via_notify(isolated_start, monkeypatch):
    # Push-to-talk's release leg is `tays stop` (issue #432): the stop must
    # announce the state change through _notify, like every other surface -
    # no state change is silent (docs/accessibility.md).
    notes = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.system, "_notify", lambda *args: notes.append(args))
    monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
    _fake_handle(monkeypatch, lambda fd, sig: None)
    assert cli.cmd_stop(SimpleNamespace()) == 0
    assert ("Dictation", "Stopped.") in notes


# ---- cancel (#458): the discard twin of stop ----------------------------------------


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_cancel_when_not_running_cleans_stale_state_and_reports(
    isolated_start, monkeypatch, capsys, as_json
):
    # Cancel with nothing running is not an error (the stop contract): sweep
    # stale session state and report honestly.
    _stop_env(monkeypatch, isolated_start, (False, None))
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": False})
    assert cli.cmd_cancel(SimpleNamespace(json=as_json)) == 0
    out = capsys.readouterr().out
    if as_json:
        assert json.loads(out)["running"] is False
    else:
        assert "not running" in out


def test_cancel_signals_the_session_with_sigusr1(isolated_start, monkeypatch, capsys):
    # Cancel differs from stop in exactly one process-level respect: the
    # session is told to discard via SIGUSR1 — still pidfd-pinned with lock
    # ownership (never a bare PID), the fd closed on the way out. The
    # announcement follows the _notify pattern: "Cancelled." beside "Stopped."
    signals = []
    notifications = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.system, "_notify", lambda *args: notifications.append(args))
    closed = _fake_handle(monkeypatch, lambda fd, sig: signals.append(sig))
    assert cli.cmd_cancel(SimpleNamespace()) == 0
    assert signals == [signal.SIGUSR1]
    assert closed == [112]
    assert notifications == [("Dictation", "Cancelled.")]
    assert "cancelled" in capsys.readouterr().out


def test_cancel_reports_failure_when_holder_survives_both_signals(
    isolated_start, monkeypatch
):
    # A session wedged past SIGUSR1 is escalated to SIGKILL — a killed
    # session commits nothing either — and an unconfirmed shutdown is a
    # failure, never a silent success.
    signals = []
    _stop_env(monkeypatch, isolated_start, (True, 111))
    closed = _fake_handle(monkeypatch, lambda fd, sig: signals.append(sig))
    monkeypatch.setattr(cli.lifecycle, "_wait_for_exit", lambda *args: False)
    assert cli.cmd_cancel(SimpleNamespace()) == 1
    assert signals == [signal.SIGUSR1, signal.SIGKILL]
    assert closed == [112]


def test_cancel_reports_json_when_asked(isolated_start, monkeypatch, capsys):
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.system, "_alive", lambda pid: False)
    _fake_handle(monkeypatch, lambda fd, sig: None)
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": False})
    assert cli.cmd_cancel(SimpleNamespace(json=True)) == 0
    assert json.loads(capsys.readouterr().out)["running"] is False


@pytest.mark.parametrize(
    "command", [cli.cmd_stop, cli.cmd_cancel], ids=["stop", "cancel"]
)
def test_unconfirmed_shutdown_reports_json_when_asked(
    isolated_start, monkeypatch, capsys, command
):
    # A shutdown that cannot be confirmed is a failure — and the JSON
    # contract still carries the status dict, like every other exit.
    _stop_env(monkeypatch, isolated_start, (True, 111))
    monkeypatch.setattr(cli.lifecycle, "_stop_owner", lambda *a, **kw: False)
    monkeypatch.setattr(
        cli.status, "_status_dict", lambda: {"running": True, "pid": 111}
    )
    assert command(SimpleNamespace(json=True)) == 1
    assert json.loads(capsys.readouterr().out)["pid"] == 111


def test_parser_wires_cancel_to_the_command():
    # The surfaces drive ``tays cancel``; the parser must route it to
    # cmd_cancel with the same --json contract stop carries (#458).
    args = cli.build_parser().parse_args(["cancel", "--json"])
    assert args.cmd == "cancel"
    assert args.json is True
    assert args.func is cli.cmd_cancel


def _toggle_launch_env(monkeypatch, state, child):
    """Everything cmd_toggle needs to launch a detached session, stubbed."""
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(
        cli.system,
        "_privacy",
        SimpleNamespace(python_environment=lambda: {"PATH": "/synthetic"}),
    )
    monkeypatch.setattr(cli.system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(cli.system, "_log_line", lambda message: None)
    monkeypatch.setattr(cli.system, "_notify", lambda *args: None)
    monkeypatch.setattr(cli.lifecycle.time, "sleep", lambda _: None)
    # The launch mechanics are what these tests pin; the start preflight
    # has its own section below (#288 first-load walk).
    monkeypatch.setattr(cli.lifecycle, "_start_blocked_hint", lambda engine, model: "")
    launched = []

    def popen(cmd, **kw):
        launched.append((cmd, kw))
        return child

    monkeypatch.setattr(cli.subprocess, "Popen", popen)
    return launched


def test_toggle_launches_a_detached_session_with_the_model_override(
    isolated_start, monkeypatch, capsys
):
    class Child:
        pid = 4242

        def poll(self):
            return None  # still running

    launched = _toggle_launch_env(monkeypatch, isolated_start, Child())
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": True})
    assert cli.cmd_toggle(SimpleNamespace(model="small.en")) == 0
    cmd, kw = launched[0]
    assert cmd == [sys.executable, "-m", "type_as_you_speak", "start"]
    assert kw["env"]["DICTATE_MODEL"] == "small.en"
    assert kw["start_new_session"] is True
    assert "launched" in capsys.readouterr().out


def test_toggle_launches_a_detached_session_with_the_engine_override(
    isolated_start, monkeypatch, capsys
):
    """The per-run engine override rides the same env channel as the model
    one (DICTATE_ENGINE, issue #274 step 5)."""

    class Child:
        pid = 4243

        def poll(self):
            return None  # still running

    launched = _toggle_launch_env(monkeypatch, isolated_start, Child())
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": True})
    assert cli.cmd_toggle(SimpleNamespace(engine="granite")) == 0
    cmd, kw = launched[0]
    assert kw["env"]["DICTATE_ENGINE"] == "granite"
    assert "DICTATE_MODEL" not in kw["env"]
    assert "launched" in capsys.readouterr().out


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_toggle_reports_a_session_that_died_at_launch(
    isolated_start, monkeypatch, capsys, as_json
):
    # The child exited before the grace period ended: clean up after it, say
    # why, and return 1 (json mode reports through stdout instead).
    class DeadChild:
        pid = 4242
        returncode = 1

        def poll(self):
            return 1

    launched = _toggle_launch_env(monkeypatch, isolated_start, DeadChild())
    monkeypatch.setattr(cli.status, "_status_dict", lambda: {"running": False})
    assert cli.cmd_toggle(SimpleNamespace(json=as_json)) == 1
    assert "session failed to start (exit 1)" in capsys.readouterr().err
    assert launched, "the launch itself must still have been attempted"


def test_toggle_reports_an_unopenable_log(isolated_start, monkeypatch, capsys):
    # A log file that cannot be opened for append must fail the launch
    # cleanly — no child, no half-started session.
    _stop_env(monkeypatch, isolated_start, (False, None))
    blocked = isolated_start / "blocked.log"
    blocked.mkdir()
    monkeypatch.setattr(cli.system, "_logfile", lambda: str(blocked))
    monkeypatch.setattr(
        cli.system,
        "_privacy",
        SimpleNamespace(python_environment=lambda: {}),
    )
    assert cli.cmd_toggle(SimpleNamespace()) == 1
    assert "cannot open log" in capsys.readouterr().err


def test_toggle_reports_a_failed_launch(isolated_start, monkeypatch, capsys):
    _stop_env(monkeypatch, isolated_start, (False, None))
    monkeypatch.setattr(
        cli.system,
        "_privacy",
        SimpleNamespace(python_environment=lambda: {}),
    )

    def fail_popen(cmd, **kw):
        raise OSError("fork failed")

    monkeypatch.setattr(cli.subprocess, "Popen", fail_popen)
    assert cli.cmd_toggle(SimpleNamespace()) == 1
    assert "failed to launch session" in capsys.readouterr().err


# ---- start preflight: refuse before the duck and the spawn (#288 walk) ---------


def _preflight_env(monkeypatch, state, cfg, cached=()):
    """The toggle/start world with the preflight's inputs controlled: `cfg`
    is what load_config returns, `cached` the model names the cache holds.
    Returns (notifications, launched) for the assertions."""
    monkeypatch.setattr(cli.system, "_state_dir", lambda: state)
    monkeypatch.setattr(cli.system._config, "load_config", lambda: cfg)
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(
        cli.system,
        "_privacy",
        SimpleNamespace(python_environment=lambda: {"PATH": "/synthetic"}),
    )
    monkeypatch.setattr(cli.system, "_bounded_log", lambda path: None)
    monkeypatch.setattr(cli.system, "_log_line", lambda message: None)
    notes = []
    monkeypatch.setattr(cli.system, "_notify", lambda *args: notes.append(args))
    monkeypatch.setattr(cli.lifecycle.time, "sleep", lambda _: None)
    from type_as_you_speak import gpus, model_cache, models, offline

    # The #854 refusal reads the card and runtime probes; the hermetic world
    # claims no card, so the runtime check stays inert and the cache check
    # below governs these tests. (The real probes would run nvidia-smi —
    # the conftest's subprocess guard rejects it.)
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(models, "cuda_runtime_present", lambda: True)
    monkeypatch.setattr(offline, "enforce", lambda: None)
    monkeypatch.setattr(
        model_cache,
        "cached_model_path",
        lambda name: Path(f"/synthetic/{name}") if name in cached else None,
    )
    launched = []

    def popen(cmd, **kw):
        launched.append((cmd, kw))
        return SimpleNamespace(pid=4242, poll=lambda: None)

    monkeypatch.setattr(cli.subprocess, "Popen", popen)
    return notes, launched


def test_toggle_refuses_a_start_with_nothing_cached(
    isolated_start, monkeypatch, capsys
):
    # #288 first-load walk: Start with no model downloaded ducked the audio,
    # died inside the detached child and restored the volume — with no word
    # in the UI. The refusal must carry its instruction instead, and must
    # not touch the audio or spawn anything.
    notes, launched = _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": True, "engine": "whisper", "device": "cuda"},
    )
    assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 2
    assert "not cached" in capsys.readouterr().out
    assert launched == [], "a refused start must not spawn a session"
    assert notes and "not cached" in notes[0][1], (
        "the tray discards toggle's output — the notification carries it"
    )


def test_toggle_allows_a_start_when_a_ladder_model_is_cached(
    isolated_start, monkeypatch, capsys
):
    # The session falls back down the GPU ladder, so a cached smaller model
    # is not a refusal — only a cache with no rung in it is.
    notes, launched = _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": True, "engine": "whisper", "device": "cuda"},
        cached=("base.en",),
    )
    assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 0
    assert len(launched) == 1


def test_toggle_preflight_honours_the_model_override(
    isolated_start, monkeypatch, capsys
):
    # `tays toggle --model tiny.en` checks the override, not the saved name.
    notes, launched = _preflight_env(
        monkeypatch,
        isolated_start,
        {
            "strict_offline": True,
            "engine": "whisper",
            "device": "cpu",
            "model_name": "medium.en",
        },
        cached=("tiny.en",),
    )
    assert (
        cli.cmd_toggle(SimpleNamespace(model="tiny.en", engine=None, json=False)) == 0
    )
    assert len(launched) == 1


def test_toggle_does_not_refuse_an_uncached_model_when_not_strict(
    isolated_start, monkeypatch, capsys
):
    # strict_offline off: the session downloads what it needs on start, so
    # an empty cache is not a refusal.
    notes, launched = _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": False, "engine": "whisper", "device": "cuda"},
    )
    assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 0
    assert len(launched) == 1


@pytest.mark.parametrize(
    ("engine", "module_name", "fragment"),
    [
        ("granite", "granite_asr", "[granite] extra"),
        ("parakeet", "parakeet_asr", "[parakeet] extra"),
    ],
)
def test_toggle_refuses_a_torch_engine_without_its_tools(
    isolated_start, monkeypatch, capsys, engine, module_name, fragment
):
    # The torch-chain tools never install themselves mid-session, so a
    # missing extra is a refusal whatever the offline mode says.
    import importlib

    mod = importlib.import_module(f"type_as_you_speak.{module_name}")
    _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": False, "engine": engine},
    )
    monkeypatch.setattr(mod, "native_tools_dir", lambda: None)
    monkeypatch.setattr(
        mod, "missing_deps", lambda: ["torch", "transformers", "torchaudio"]
    )
    assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 2
    assert fragment in capsys.readouterr().out


@pytest.mark.parametrize(
    ("engine", "module_name"),
    [("granite", "granite_asr"), ("parakeet", "parakeet_asr")],
)
@pytest.mark.parametrize("cached", [False, True], ids=["not-cached", "cached"])
def test_start_blocked_hint_torch_engines_need_a_cached_model(
    engine, module_name, cached, monkeypatch
):
    # The cache-miss half of the first-load walk (#288) for the torch-chain
    # engines: strict offline with the tools present but the model absent
    # is a refusal carrying the download instruction; a cached model is
    # not. (The tools-missing refusal is the test above.)
    import importlib

    mod = importlib.import_module(f"type_as_you_speak.{module_name}")
    monkeypatch.setattr(mod, "missing_deps", lambda: [])
    monkeypatch.setattr(
        mod,
        f"cached_{engine}",
        lambda name: Path("/synthetic/model") if cached else None,
    )
    monkeypatch.setattr(
        cli.system._config, "load_config", lambda: {"strict_offline": True}
    )
    hint = cli.lifecycle._start_blocked_hint(engine, None)
    assert hint == ("" if cached else mod.not_cached_message())


def test_start_blocked_hint_whisper_ladder_uses_the_session_owner(monkeypatch):
    # The preflight cache check walks the same ladder the session builds —
    # the single owner (models.fallback_ladder), not a private copy (#782).
    # Patching the owner's order must move the preflight's candidates: if
    # the preflight kept its own tuple, it would not.
    from type_as_you_speak import model_cache, models

    monkeypatch.setattr(
        cli.system._config,
        "load_config",
        lambda: {
            "strict_offline": True,
            "engine": "whisper",
            "model_name": "large-v3",
            "device": "auto",
        },
    )
    monkeypatch.setattr(models, "FALLBACK_ORDER", ("sentinel-a", "sentinel-b"))
    seen = []

    def record(c):
        seen.append(c)
        return None

    monkeypatch.setattr(model_cache, "cached_model_path", record)
    hint = cli.lifecycle._start_blocked_hint("whisper", None)
    assert seen == ["large-v3", "sentinel-a", "sentinel-b"]
    assert hint == models.NOT_CACHED_HINT


def test_a_refused_start_asks_an_open_window_to_guide(
    isolated_start, monkeypatch, capsys
):
    # #288 walk — one logic, every surface: the tray, a keybind and the
    # CLI all discard toggle's output, so a refusal also writes the guide
    # request the Monitor window polls — while a window holds the lock.
    _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": True, "engine": "whisper", "device": "cuda"},
    )
    lock = cli.lifecycle._acquire_lock("monitor.pid", 4242)
    assert lock is not None
    try:
        assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 2
        req = (isolated_start / "window.request").read_text()
    finally:
        cli.lifecycle._release_lock(lock)
    assert req.startswith("guide:")


def test_a_refused_start_with_no_window_open_writes_no_request(
    isolated_start, monkeypatch
):
    # No window, nothing to guide — the lock probe gives the lock back at
    # once and no request file is left behind for a future window.
    _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": True, "engine": "whisper", "device": "cuda"},
    )
    assert cli.cmd_toggle(SimpleNamespace(model=None, engine=None, json=False)) == 2
    assert not (isolated_start / "window.request").exists()


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_a_refused_start_survives_an_unwritable_window_request(tmp_path, monkeypatch):
    # The guide request is best-effort: a window holds the monitor lock (so
    # a window counts as open) but the request file cannot be written — the
    # refusal must still complete, not crash on the guidance step.
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    holder = cli._acquire_lock("monitor.pid", 4242)
    assert holder is not None
    try:
        (tmp_path / "window.request").mkdir()  # a directory: writes fail
        cli.lifecycle._request_window_guidance()  # must not raise
        assert (tmp_path / "window.request").is_dir()
    finally:
        cli._release_lock(holder)


def test_cmd_start_refuses_before_the_duck(isolated_start, monkeypatch, capsys):
    # The direct CLI path checks too — and the check sits before the duck
    # and the START line: a refused start must not touch the volume.
    from type_as_you_speak import offline

    _preflight_env(
        monkeypatch,
        isolated_start,
        {"strict_offline": True, "engine": "whisper", "device": "cpu"},
    )
    monkeypatch.setattr(offline, "enforce", lambda: None)
    ducked = []
    monkeypatch.setattr(cli.system, "_duck_on", ducked.append)
    monkeypatch.setattr(
        cli.system, "_duck_off", lambda: pytest.fail("restored unrelated audio")
    )
    assert cli.cmd_start(SimpleNamespace(model=None, engine=None)) == 2
    assert ducked == [], "a refused start must not duck the output"
    assert "not cached" in capsys.readouterr().err


def test_cmd_start_reports_already_running_as_json(isolated_start, monkeypatch, capsys):
    holder = cli._acquire_lock("live.pid", 12345)
    try:
        monkeypatch.setattr(
            cli.status, "_status_dict", lambda: {"running": True, "pid": 12345}
        )
        assert cli.cmd_start(SimpleNamespace(json=True)) == 0
        assert json.loads(capsys.readouterr().out)["pid"] == 12345
    finally:
        cli._release_lock(holder)


class _ExecAttempted(Exception):
    """Raised by the os.execve stand-in: the re-exec was attempted, and the
    real execve would never return."""


def _capture_execve(monkeypatch):
    captured: dict = {}

    def fake_execve(path, argv, env):
        captured["path"], captured["argv"], captured["env"] = path, argv, env
        raise _ExecAttempted()

    monkeypatch.setattr(os, "execve", fake_execve)
    return captured


def test_cmd_start_model_override_reaches_the_session(isolated_start, monkeypatch):
    # #793: the per-run override must reach the config the session RUNS —
    # not just os.environ. This process's runtime loaded at import, so
    # cmd_start re-execs a fresh process carrying the override in its env;
    # the child reads DICTATE_MODEL into runtime at import (test_config pins
    # the env->config half; test_fresh_process below pins the derived
    # globals half). The parent must not run the session on stale config.
    from type_as_you_speak import engine, runtime

    monkeypatch.setitem(runtime.CFG, "model_name", "medium.en")
    captured = _capture_execve(monkeypatch)
    started = []
    monkeypatch.setattr(engine, "main", lambda: started.append(True) or 0)

    with pytest.raises(_ExecAttempted):
        cli.cmd_start(SimpleNamespace(model="small.en"))
    assert captured["env"]["DICTATE_MODEL"] == "small.en"
    assert captured["argv"][1:3] == ["-m", "type_as_you_speak"]
    assert not started, "the parent must not run the session on stale config"
    assert not (isolated_start / "live.pid").exists(), "the parent must not lock"


def test_cmd_start_engine_override_reaches_the_session(isolated_start, monkeypatch):
    # Same re-exec rule for the engine override (DICTATE_ENGINE -> engine,
    # config._ENV_MAP): the session must run the engine the user asked for,
    # not the one the import-time config happened to name (#793).
    from type_as_you_speak import runtime

    monkeypatch.setitem(runtime.CFG, "engine", "whisper")
    captured = _capture_execve(monkeypatch)

    with pytest.raises(_ExecAttempted):
        cli.cmd_start(SimpleNamespace(engine="granite"))
    assert captured["env"]["DICTATE_ENGINE"] == "granite"


def test_cmd_start_no_reexec_when_runtime_already_reads_the_override(
    isolated_start, monkeypatch
):
    # The equality check: when this process's runtime already reads the
    # override, a restart would be pure ceremony — the session runs it as
    # is (#793). And the parent must not mutate os.environ: the override
    # travels in the exec env, and a leaked DICTATE_* would mislead later
    # children (the pill) about the session's config.
    from type_as_you_speak import engine, runtime

    monkeypatch.setitem(runtime.CFG, "model_name", "small.en")
    monkeypatch.delenv("DICTATE_MODEL", raising=False)
    monkeypatch.setattr(os, "execve", lambda *a: pytest.fail("no re-exec needed"))
    started = []
    monkeypatch.setattr(engine, "main", lambda: started.append(True) or 0)

    assert cli.cmd_start(SimpleNamespace(model="small.en")) == 0
    assert started, "the session runs in this process"
    assert "DICTATE_MODEL" not in os.environ


def test_fresh_process_reads_the_override_into_the_runtime_globals():
    # The child side of #793's chain, end to end: a fresh process — what
    # cmd_start re-execs into — reads DICTATE_MODEL into the derived runtime
    # globals the engine's main() actually runs on, not just into
    # load_config()'s return value.
    script = (
        "from type_as_you_speak import runtime;"
        "print(runtime.MODEL_NAME, runtime.CFG['model_name'])"
    )
    done = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "DICTATE_MODEL": "tiny.en"},
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["tiny.en", "tiny.en"]


def test_cmd_start_surfaces_config_warnings(isolated_start, capsys):
    # #436: config problems the session would absorb silently are shown
    # before the engine starts — additive; the start itself never blocks.
    from type_as_you_speak import config

    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("moodle_name = 1\n")
    assert cli.cmd_start(SimpleNamespace()) == 0
    out = capsys.readouterr().out
    assert "moodle_name" in out, "session start must show absorbed config problems"


def test_cmd_start_keeps_json_output_clean(isolated_start, capsys):
    # The JSON contract of a start is the status dict (which carries the
    # warnings itself); stray warning lines would break its parser.
    from type_as_you_speak import config

    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("moodle_name = 1\n")
    assert cli.cmd_start(SimpleNamespace(json=True)) == 0
    assert capsys.readouterr().out == ""


def test_stop_tray_tolerates_a_tray_that_vanished(isolated_start, monkeypatch):
    # The tray can exit between the liveness check and SIGTERM: the race is
    # not a failure — report "nothing to stop".
    (isolated_start / "tray.pid").write_text("111\n")
    monkeypatch.setattr(cli.system, "_alive", lambda pid: True)

    def vanish(pid, sig):
        raise ProcessLookupError

    _fake_handle(monkeypatch, vanish)
    assert cli.lifecycle.stop_tray() is False


def test_toggle_stop_never_starts_helpers(isolated_start, monkeypatch):
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 111))
    monkeypatch.setattr(
        cli.system, "_prepare_env", lambda: pytest.fail("prepared start")
    )
    monkeypatch.setattr(
        cli.lifecycle, "_stop_session", lambda args, pid: 0 if pid == 111 else 1
    )
    assert cli.cmd_toggle(SimpleNamespace()) == 0


@pytest.mark.parametrize("command", [cli.cmd_start, cli.cmd_toggle])
def test_refused_start_never_launches_typing_helper(
    isolated_start, monkeypatch, command
):
    def unexpected():
        pytest.fail("started daemon")

    monkeypatch.setattr(cli.system, "_ensure_ydotool_daemon", unexpected)
    monkeypatch.setattr(
        cli.lifecycle, "_start_blocked_hint", lambda *a: "missing model"
    )
    assert command(SimpleNamespace(json=True)) == 2


def test_toggle_checks_policy_before_preflight_and_pins_child(
    isolated_start, monkeypatch
):
    from type_as_you_speak import offline

    _, launches = _preflight_env(monkeypatch, isolated_start, {"strict_offline": True})
    events = []
    monkeypatch.setattr(offline, "enforce", lambda: events.append("guard"))
    monkeypatch.setattr(
        cli.system,
        "_ensure_ydotool_daemon",
        lambda: pytest.fail("parent started daemon"),
    )
    monkeypatch.setattr(
        cli.lifecycle,
        "_start_blocked_hint",
        lambda *a: events.append("preflight") or "",
    )
    assert cli.cmd_toggle(SimpleNamespace()) == 0
    assert events == ["guard", "preflight"]
    assert launches[0][1]["env"]["DICTATE_STRICT_OFFLINE"] == "1"


def test_engine_tracebacks_never_reach_detached_stderr(
    isolated_start, monkeypatch, capsys
):
    from type_as_you_speak import engine

    def fail():
        raise PermissionError("private-sentinel")

    monkeypatch.setattr(engine, "main", fail)
    assert cli.cmd_start(SimpleNamespace()) == 2
    err = capsys.readouterr().err
    assert "private-sentinel" not in err
    assert "permission denied" in err
    assert cli.system._read_pid() is None


# ---- source environment lock (source-install marker) -----------------------------


def test_source_environment_lock_is_a_noop_off_posix(monkeypatch):
    # Outside posix there is no flock to hold: the command runs unlocked.
    monkeypatch.setattr(os, "name", "nt")
    with cli.lifecycle.source_environment_lock() as held:
        assert held is None


@pytest.mark.skipif(os.name != "posix", reason="the marker check runs on posix")
def test_source_environment_lock_tolerates_a_missing_marker(monkeypatch, tmp_path):
    # A detached child may arrive after cleanup removed the marker: with no
    # install running, that is not an error — the command proceeds unlocked.
    environment = tmp_path / "environments" / "source-fixture"
    environment.mkdir(parents=True)
    monkeypatch.setattr(sys, "prefix", str(environment))
    with cli.lifecycle.source_environment_lock() as held:
        assert held is None


@pytest.mark.skipif(os.name != "posix", reason="the marker check runs on posix")
def test_source_environment_lock_fails_closed_while_an_install_runs(
    monkeypatch, tmp_path
):
    # The same missing marker IS an error while .install.lock exists: the
    # environment may be mid-swap, so starting against it is refused.
    environment = tmp_path / "environments" / "source-fixture"
    environment.mkdir(parents=True)
    (tmp_path / ".install.lock").write_text("")
    monkeypatch.setattr(sys, "prefix", str(environment))
    with pytest.raises(OSError, match="Missing source environment marker"):
        cli.lifecycle.source_environment_lock()


@pytest.mark.skipif(os.name != "posix", reason="fcntl flock is POSIX-only")
def test_source_environment_lock_detects_a_swapped_marker(monkeypatch, tmp_path):
    # The marker must still be the same file after opening it: a swap
    # between open and flock means the environment changed underneath us.
    environment = tmp_path / "environments" / "source-fixture"
    environment.mkdir(parents=True)
    (environment / ".tays-source-v1").write_text("v1\n")
    monkeypatch.setattr(sys, "prefix", str(environment))
    monkeypatch.setattr(os.path, "samefile", lambda a, b: False)
    with pytest.raises(OSError, match="changed during startup"):
        cli.lifecycle.source_environment_lock()


# ---- the pill link (#1046) --------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_pill_records_the_setting_open(tmp_path, monkeypatch):
    """#1046: the manual actor leaves the setting on — ``tays pill`` opens
    the pill and records the choice, so the pill's state and the Desktop
    checkbox never visibly disagree. The write is the comment-preserving
    path "Turn off" uses, and best-effort: a failed record never blocks
    the open."""
    from type_as_you_speak import cli, config

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    config_path = config.user_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        "# my dictation setup\npill_mode = false\n", encoding="utf-8"
    )
    calls: list = []
    _install_fake_pill(monkeypatch, calls)
    assert cli.cmd_pill(SimpleNamespace(detach=False)) == 0
    assert calls == ["pill.main"]
    text = config_path.read_text(encoding="utf-8")
    assert "# my dictation setup" in text, "comments survive the write"
    assert config.load_config().get("pill_mode") is True


@pytest.mark.skipif(os.name == "nt", reason="flock is POSIX-only")
def test_cmd_pill_leaves_an_agreeing_setting_alone(tmp_path, monkeypatch):
    """#1046: the record skips when the file already agrees — the GUI's
    own save lands before the child it spawns starts, and a dictation
    launch always had the setting on; neither is echoed back."""
    from type_as_you_speak import cli, config

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    config_path = config.user_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("# my dictation setup\npill_mode = true\n", encoding="utf-8")
    before = config_path.read_text(encoding="utf-8")
    calls: list = []
    _install_fake_pill(monkeypatch, calls)
    assert cli.cmd_pill(SimpleNamespace(detach=False)) == 0
    assert calls == ["pill.main"]
    assert config_path.read_text(encoding="utf-8") == before, "no echo, no churn"
