"""The system tray icon (``tays tray``, tray.py) — the always-present
surface on every desktop (issue #207).

Pins the contracts the icon is built on:

  * the grey/red mic pair ships inside the package and renders (a null SVG
    icon would be an invisible tray icon);
  * the status poll drives the icon swap and the tooltip status (the
    applet's words, so every desktop reads the same line), and keeps the
    last known state when the poll fails;
  * the left-click is the quick dictate control — stopped: start
    dictation + open the Monitor window; recording: stop it, the Monitor
    stays open (issue #221: no app-drawn popup on any desktop — Wayland
    cannot place one) — with the double-click contract pinned; the
    right-click menu drives the applet's exact command set;
  * ``tays tray`` is single-instance, ``--detach`` spawns in its own
    session, and a missing 'gui' extra is refused cleanly;
  * the settings window applies the checkbox immediately (autostart entry +
    start/stop), and the autostart entry disables with ``Hidden=true``.
"""

import argparse
import subprocess
import sys

import pytest

from gui_support import wait_until


# ---- fixtures ----------------------------------------------------------------


@pytest.fixture
def offscreen(idle_status, monkeypatch, tmp_path):
    """An offscreen QApplication plus the patches needed to construct real
    windows in a test (no GPU probes, no real ``tays`` subprocess)."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    # HOME too: SettingsWindow.save() writes autostart entries through
    # _command, which prefers a stable ~/.local/bin/tays (#565).
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)

    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gpus, gui

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    yield app
    assert app is not None


@pytest.fixture
def tray(offscreen, destroy_window):
    """A real TrayIcon; the poll timer is stopped after the test."""
    from type_as_you_speak import tray as tray_mod

    t = tray_mod.TrayIcon()
    yield t
    t._t_status.stop()
    # deleteLater alone would leak: no event loop runs in tests, so the
    # deferred delete never fires and the icon survives to interpreter
    # shutdown, where Qt 6.12 crashes on it.
    destroy_window(t)


@pytest.fixture
def settings(monkeypatch, offscreen, tmp_path, destroy_window):
    """A real SettingsWindow with the tray side-effects recorded instead of
    performed (no real tray process in tests)."""
    from type_as_you_speak import gui

    launched = []
    monkeypatch.setattr(
        gui.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )
    dialogs = []

    def record(*args):
        dialogs.append(args)

    monkeypatch.setattr(gui.QMessageBox, "critical", record)
    monkeypatch.setattr(gui.QMessageBox, "warning", record)
    monkeypatch.setattr(gui.QMessageBox, "information", record)
    window = gui.SettingsWindow()
    window._launched = launched
    window._dialogs = dialogs
    yield window
    window._timer.stop()
    destroy_window(window)


# ---- the shipped icon pair ------------------------------------------------------


def test_tray_icon_pair_ships_and_renders(offscreen):
    """The tray icons are package data next to the module; a null icon (e.g.
    a missing SVG plugin or a missing file) would be an invisible tray."""
    from type_as_you_speak import tray as tray_mod

    idle, active = tray_mod._tray_icons()
    assert idle is not None and active is not None
    assert not idle.isNull(), "the idle icon would be invisible in the tray"
    assert not active.isNull(), "the active icon would be invisible in the tray"


def test_tray_icons_prefer_the_theme_and_carry_its_name(monkeypatch):
    """The theme is the primary source (#1146): a resolved theme icon keeps
    its name, and the name is what the StatusNotifier wire sends as
    IconName — hosts that render by theme name then show the real icon."""
    from type_as_you_speak import tray as tray_mod
    from PySide6.QtGui import QIcon

    class ThemedIcon(QIcon):
        def __init__(self, name):
            super().__init__()
            self._theme_name = name

        def name(self):
            return self._theme_name

        def isNull(self):
            return False

    monkeypatch.setattr(
        tray_mod.QIcon, "fromTheme", staticmethod(lambda n: ThemedIcon(n))
    )
    idle, active = tray_mod._tray_icons()
    assert idle.name() == "type-as-you-speak-idle"
    assert active.name() == "type-as-you-speak-active"


def test_tray_icons_fall_back_to_the_packaged_svg(monkeypatch):
    """With no theme copy (a stripped install) the packaged SVGs render,
    nameless exactly as before #1146 — the degraded path is unchanged."""
    from type_as_you_speak import tray as tray_mod
    from PySide6.QtGui import QIcon

    monkeypatch.setattr(tray_mod.QIcon, "fromTheme", staticmethod(lambda n: QIcon()))
    idle, active = tray_mod._tray_icons()
    assert not idle.isNull() and not active.isNull()
    assert idle.name() == "" and active.name() == ""


def test_the_tray_guarantees_the_status_pair_before_building_icons(
    monkeypatch, tmp_path
):
    """#1196: a checkout, or a theme an uninstall emptied, misses the
    themed lookup and the wire carries a nameless icon the name-rendering
    hosts show statically, never red. The tray's startup installs the pair
    into the theme first, so the lookup resolves and the wire carries the
    name."""
    from type_as_you_speak import autostart, tray as tray_mod

    theme = tmp_path / "icons"
    monkeypatch.setattr(autostart, "status_icon_path", lambda name: theme / name)
    tray_mod._ensure_status_icons()
    assert (theme / "type-as-you-speak-idle.svg").is_file()
    assert (theme / "type-as-you-speak-active.svg").is_file()


# ---- the one-line status (the applet's words) ----------------------------------


@pytest.mark.parametrize(
    "st,expected",
    [
        (
            {
                "running": True,
                "state": "listening",
                "model": "small.en",
                "device": "cuda",
                "gpu": "NVIDIA GeForce RTX 5090",
            },
            "● Listening - small.en on NVIDIA GeForce RTX 5090 (CUDA)",
        ),
        (
            {
                "running": True,
                "state": "preparing",
                "model": "small.en",
                "device": "cpu",
                "cpu": "Ryzen 9",
            },
            "● Preparing - small.en on Ryzen 9 (CPU)",
        ),
        (
            {
                "running": True,
                "state": "ready",
                "model": "small.en",
                "device": "cpu",
                "cpu": "Ryzen 9",
            },
            "● Ready - small.en on Ryzen 9 (CPU)",
        ),
        (
            # #797: the phase the mirrors used to collapse into "Preparing".
            {
                "running": True,
                "state": "processing",
                "model": "small.en",
                "device": "cuda",
                "gpu": "NVIDIA GeForce RTX 5090",
            },
            "● Processing - small.en on NVIDIA GeForce RTX 5090 (CUDA)",
        ),
        (
            {"running": False, "model": "small.en", "device": "auto"},
            "● Stopped - small.en (device: auto)",
        ),
        (
            # #1149: under auto the resolved device is not known when
            # stopped, so the CPU model must not ride along — the walk saw
            # "device: auto - Ryzen 9" while the sessions ran on cuda.
            {
                "running": False,
                "model": "small.en",
                "device": "auto",
                "cpu": "Ryzen 9",
            },
            "● Stopped - small.en (device: auto)",
        ),
        (
            {"running": False, "model": "base.en", "device": "cpu", "cpu": "Ryzen 9"},
            "● Stopped - base.en (device: cpu - Ryzen 9)",
        ),
    ],
)
def test_status_text(tray, st, expected):
    from type_as_you_speak import tray as tray_mod

    assert tray_mod._status_text(st) == expected


def test_status_tick_swaps_icon_and_tooltip(tray):
    st = {"running": True, "state": "preparing", "model": "small.en", "device": "cuda"}
    tray._reader.updated.emit(st)
    assert "Preparing" in tray.tray_icon.toolTip()
    tray._reader.updated.emit(dict(st, state="listening"))
    assert "Listening" in tray.tray_icon.toolTip()
    tray._reader.updated.emit(dict(st, state="listening", gpu="Synthetic GPU"))
    assert "Synthetic GPU" in tray.tray_icon.toolTip()
    assert tray._running is True
    assert not tray.tray_icon.icon().isNull()
    assert "Stop" in tray.act_session.text()
    tray._reader.updated.emit({"running": False, "model": "small.en", "device": "cpu"})
    assert tray._running is False
    assert "Stopped" in tray.tray_icon.toolTip()
    assert "Start" in tray.act_session.text()


def test_status_tick_keeps_last_state_when_the_poll_fails(tray):
    tray._reader.updated.emit(
        {"running": True, "state": "listening", "model": "m", "device": "cpu"}
    )
    tip = tray.tray_icon.toolTip()
    tray._reader.updated.emit(None)
    assert tray._running is True, "a failed poll must not flip the icon"
    assert tray.tray_icon.toolTip() == tip


def test_cancel_menu_item_shows_only_while_a_session_runs(tray):
    # Cancel (#458) sits beside Start/Stop in the right-click menu and shows
    # only while a session runs: Stop finalises the session, Cancel discards
    # it — the two must be visible side by side while live, and Cancel must
    # never offer to discard a session that does not exist.
    assert not tray.act_cancel.isVisible()
    tray._reader.updated.emit(
        {"running": True, "state": "listening", "model": "m", "device": "cpu"}
    )
    assert tray.act_cancel.isVisible()
    assert "Cancel" in tray.act_cancel.text()
    tray._reader.updated.emit({"running": False, "model": "m", "device": "cpu"})
    assert not tray.act_cancel.isVisible()


def test_cancel_menu_item_drives_the_cancel_command(tray, monkeypatch):
    # Every surface drives the one CLI command — the tray launches
    # ``tays cancel`` as its one-shot, like toggle and monitor.
    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    tray.act_cancel.trigger()
    assert runs == [("cancel",)]


def test_history_menu_item_shows_only_when_history_is_on(tray):
    # The menu reflects the saved config: write the file the way the
    # settings window does and the next refresh follows. (#807 caches
    # the flag by the file's mtime — driving a real file keeps the test
    # honest about what invalidates the cache.)
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("transcript_history = false\n")
    tray._refresh_history_visibility()
    assert not tray.act_history.isVisible()
    path.write_text("transcript_history = true\n")
    tray._refresh_history_visibility()
    assert tray.act_history.isVisible()


def test_history_visibility_parses_the_config_only_when_it_moves(tray, monkeypatch):
    # #807: the tray polls at 1 Hz and the history flag changes only
    # when the settings window saves — the full config parse runs only
    # when config.toml's mtime moves, not once per poll for a boolean.
    from type_as_you_speak import config

    path = config.user_config_path()
    calls: list = []
    real = config.load_config
    monkeypatch.setattr(
        config,
        "load_config",
        lambda *a, **k: (calls.append(1), real(*a, **k))[1],
    )
    for _ in range(3):
        tray._refresh_history_visibility()
    assert len(calls) == 0, "the cached flag must not re-parse the config"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("transcript_history = false\n")
    tray._refresh_history_visibility()
    assert len(calls) == 1, "a moved config must invalidate the cache"
    assert not tray.act_history.isVisible()


def test_history_and_about_menu_items_open_the_named_tab(tray, monkeypatch):
    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    tray.act_history.trigger()
    tray.act_about.trigger()
    assert runs == [
        ("monitor", "--tab", "history", "--detach"),
        ("monitor", "--tab", "about", "--detach"),
    ]


# ---- the left-click: the quick dictate control (issue #221) ---------------------


def test_left_click_starts_dictation_and_opens_the_monitor(tray, monkeypatch):
    """Stopped: the left-click starts dictation AND opens the Monitor
    window (single-instance: opens when closed, comes forward when
    already open). No app-drawn popup on any desktop — on Wayland it
    cannot be placed, and the Monitor window is the visual surface
    everywhere (issue #221)."""
    from PySide6.QtWidgets import QSystemTrayIcon

    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    tray._running = False

    tray._activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert runs == [("toggle",), ("monitor", "--detach")]


def test_left_click_while_recording_stops_and_leaves_the_monitor_open(
    tray, monkeypatch
):
    """Recording: the left-click stops the dictation and does nothing to
    the Monitor window — it stays open and keeps the transcript."""
    from PySide6.QtWidgets import QSystemTrayIcon

    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    tray._running = True

    tray._activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert runs == [("toggle",)]


def test_double_click_counts_as_one_click(tray, monkeypatch):
    """kwin delivers a double left-click as two Activates (issue #221).
    The pair counts as one click — load-bearing here: two toggles inside
    one gesture would start the session and stop it again immediately."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QSystemTrayIcon

    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    tray._running = False
    trigger = QSystemTrayIcon.ActivationReason.Trigger

    tray._activated(trigger)
    tray._activated(trigger)
    assert runs == [("toggle",), ("monitor", "--detach")], "the pair is one click"

    interval = QGuiApplication.styleHints().mouseDoubleClickInterval() / 1000.0
    tray._last_trigger -= interval + 0.1
    tray._activated(trigger)
    assert len(runs) == 4, "a click after the interval acts as usual"


# ---- `tays tray`: single instance, detach, missing extra -----------------------


def test_cmd_tray_refuses_a_second_instance(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import cli

    state = tmp_path / "type-as-you-speak"
    state.mkdir(parents=True)
    (state / "tray.pid").write_text("4242\n")
    monkeypatch.setattr(cli.lifecycle, "_acquire_lock", lambda *a, **k: None)

    rc = cli.cmd_tray(argparse.Namespace(detach=False))
    assert rc == 0
    assert "already running (pid 4242)" in capsys.readouterr().out


def test_cmd_tray_detach_spawns_in_its_own_session(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import cli

    spawned = []

    class _FakeProc:
        pid = 999

    monkeypatch.setattr(
        cli.subprocess,
        "Popen",
        lambda *a, **k: (spawned.append((a, k)), _FakeProc())[1],
    )

    rc = cli.cmd_tray(argparse.Namespace(detach=True))
    assert rc == 0
    args, kwargs = spawned[0]
    assert args[0][-1] == "tray"
    assert kwargs["start_new_session"] is True
    assert (tmp_path / "type-as-you-speak" / "tray.log").is_file()


def test_cmd_tray_refuses_cleanly_without_the_gui_extra(monkeypatch, tmp_path, capsys):
    import sys as sys_mod

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import cli

    import type_as_you_speak as pkg

    # The gui extra IS installed in the test env, so simulate its absence
    # the way a missing PySide6 would appear to the import: the module is
    # gone from sys.modules (None is the documented "halt the import"
    # sentinel) AND the package attribute is removed — earlier tests
    # imported the real module, and `from . import tray` would otherwise
    # short-circuit on that attribute and enter a live event loop.
    monkeypatch.delattr(pkg, "tray", raising=False)
    monkeypatch.setitem(sys_mod.modules, "type_as_you_speak.tray", None)

    rc = cli.cmd_tray(argparse.Namespace(detach=False))
    assert rc == 1
    assert "'gui' extra" in capsys.readouterr().err


def test_main_exits_when_no_tray_host_exists(offscreen, monkeypatch, capsys):
    """A desktop with no StatusNotifier host has no tray — say so and exit
    cleanly instead of running a process with no visible surface. The
    platform is patched to a real one: a headless platform now refuses
    earlier (#732), so the no-host path needs a non-headless platform to
    be reachable."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QSystemTrayIcon

    from type_as_you_speak import tray as tray_mod

    monkeypatch.setattr(QGuiApplication, "platformName", lambda self: "wayland")
    monkeypatch.setattr(QSystemTrayIcon, "isVisible", lambda self: False)
    assert tray_mod.main() == 1
    assert "no system tray" in capsys.readouterr().err


def test_main_refuses_a_headless_platform(offscreen, capsys):
    """#732: QSystemTrayIcon.isVisible() reports True on the offscreen
    platform, so the no-host check cannot catch a headless launch — the
    tray used to run invisible forever (and every settings-save test run
    leaked one such process). Refuse loudly instead."""
    from type_as_you_speak import tray as tray_mod

    assert tray_mod.main() == 1
    assert "headless" in capsys.readouterr().err


def test_main_defers_to_the_active_panel_addon(offscreen, monkeypatch, capsys):
    """#1207: when the panel add-on is the active surface, the tray exits
    before building its icon so the panel shows one icon, not two. The
    platform is patched to a real one so the headless refusal does not
    fire first."""
    from PySide6.QtGui import QGuiApplication

    from type_as_you_speak import addons, tray as tray_mod

    monkeypatch.setattr(QGuiApplication, "platformName", lambda self: "wayland")
    monkeypatch.setattr(addons, "active_panel_addon", lambda: "gnome")
    assert tray_mod.main() == 0
    assert "panel add-on is the active surface" in capsys.readouterr().out


# ---- the autostart entry (enable / disable / Hidden) ----------------------------


def test_autostart_enable_and_disable_roundtrip(monkeypatch, tmp_path):
    # HOME stays synthetic: the stable-launcher check (#565) must not see
    # the machine's real ~/.local/bin/tays, or the fallback breaks there.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from type_as_you_speak import autostart

    p = autostart.enable("/usr/bin/python3.12")
    assert p == tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    text = p.read_text(encoding="utf-8")
    assert 'Exec="/usr/bin/python3.12" -m type_as_you_speak tray --detach' in text
    assert "Hidden" not in text

    p2 = autostart.disable()
    assert p2 == p
    assert "Hidden=true" in p.read_text(encoding="utf-8")

    autostart.enable("/usr/bin/python3.12")
    assert "Hidden" not in p.read_text(encoding="utf-8")


def test_stop_tray_ignores_an_unrelated_live_process(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import lifecycle

    state = tmp_path / "type-as-you-speak"
    state.mkdir(parents=True)
    proc = subprocess.Popen(["sleep", "30"])
    try:
        (state / "tray.pid").write_text(f"{proc.pid}\n")
        assert lifecycle.stop_tray() is False
        assert proc.poll() is None
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux pidfds and /proc/locks")
def test_stop_tray_signals_the_lock_holder(monkeypatch, tmp_path):
    from type_as_you_speak import lifecycle

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    script = """
import os, time
from type_as_you_speak import lifecycle
lock = lifecycle._acquire_lock("tray.pid",os.getpid())
assert lock
print("ready",flush=True)
time.sleep(10)
"""
    with subprocess.Popen(
        [sys.executable, "-c", script], stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            assert proc.stdout.readline().strip() == "ready"
            assert lifecycle.stop_tray()
            assert proc.wait(timeout=5) == -15
        finally:
            if proc.poll() is None:
                proc.terminate()


def test_stop_tray_is_a_noop_without_a_live_holder(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import lifecycle

    assert lifecycle.stop_tray() is False, "absent pidfile = nothing to stop"

    proc = subprocess.Popen(["sleep", "30"])
    proc.kill()
    proc.wait()
    state = tmp_path / "type-as-you-speak"
    state.mkdir(parents=True, exist_ok=True)  # stop_tray above already created it
    (state / "tray.pid").write_text(f"{proc.pid}\n")
    assert lifecycle.stop_tray() is False, "a dead holder = nothing to stop"


# ---- the settings checkbox: immediate apply on Save -----------------------------


def test_tray_checkbox_defaults_on(settings):
    from type_as_you_speak import config

    assert config.DEFAULTS["tray_visible"] is True
    assert settings._fields["tray_visible"].isChecked() is True, (
        "the agreed default is ON everywhere (KDE users can turn it off)"
    )


def test_save_enables_tray_autostart_and_launches(settings, tmp_path):
    from type_as_you_speak import config

    # #1061: the tray is applied only when it moves, so "enabling" is a
    # real move — the checkbox walks off and back on, and the on-save is
    # the one that writes the autostart entry and (re)starts the icon.
    settings._fields["tray_visible"].setChecked(False)
    settings.save()
    settings._fields["tray_visible"].setChecked(True)
    settings.save()
    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert entry.is_file(), "enabling the icon must write the autostart entry"
    assert "Hidden" not in entry.read_text(encoding="utf-8")
    assert settings._launched == [1], "enabling must (re)start the icon"
    assert config.load_config()["tray_visible"] is True


def test_save_disables_tray_and_hides_the_autostart(settings, tmp_path, monkeypatch):
    from type_as_you_speak import lifecycle

    stopped = []
    monkeypatch.setattr(lifecycle, "stop_tray", lambda: (stopped.append(1), True)[1])

    settings._fields["tray_visible"].setChecked(False)
    settings.save()

    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert "Hidden=true" in entry.read_text(encoding="utf-8"), (
        "disabling must hide the entry (which also shadows a system entry)"
    )
    assert stopped == [1], "disabling must stop a running icon"
    assert settings._launched == [], "disabling must not launch the icon"


def test_launch_tray_runs_off_the_ui_thread(offscreen, monkeypatch, destroy_window):
    # #582: _launch_tray dispatches to the QThreadPool and returns at
    # once; the child itself runs on a worker thread.
    import threading

    from type_as_you_speak import gui, gui_settings, gui_wave

    # The portal probe reads through subprocess; this test patches
    # subprocess.run to capture the tray launch, so the probe is silenced
    # to keep its busctl call out of the capture.
    monkeypatch.setattr(gui_wave, "_read_portal_scheme", lambda: None)
    seen = []
    ran = threading.Event()

    def fake_run(argv, **kwargs):
        seen.append((argv, threading.get_ident()))
        ran.set()

    monkeypatch.setattr(gui_settings.subprocess, "run", fake_run)
    window = gui.SettingsWindow()
    try:
        window._launch_tray()
        wait_until(ran.is_set)
        argv, ident = seen[0]
        assert argv[1:4] == ["-m", "type_as_you_speak", "tray"]
        assert argv[-1] == "--detach"
        assert ident != threading.get_ident()
    finally:
        window._timer.stop()
        destroy_window(window)


def test_tray_launch_failure_keeps_the_saved_value(settings, monkeypatch):
    """A failure applying the tray effect must never undo the config write —
    the saved value is the source of truth and the next save retries."""

    def boom():
        raise RuntimeError("no tray available")

    settings._launch_tray = boom
    # #1061: the apply rides a real move — the checkbox walks off and back
    # on, and the on-save reaches the failing _launch_tray. The config
    # write lands before the tray apply, so it survives the failure and
    # the saved value stays the source of truth.
    settings._fields["tray_visible"].setChecked(False)
    settings.save()
    settings._fields["tray_visible"].setChecked(True)
    settings.save()
    from type_as_you_speak import config

    assert config.load_config()["tray_visible"] is True
    assert any("could not be started/stopped" in str(a) for a in settings._dialogs)


# ---- #925: the save feedback names the effect and stops contradicting itself ----


def _capture_say(settings, monkeypatch):
    """Record every status-line message the save path emits."""
    said: list[str] = []
    monkeypatch.setattr(settings, "_say", lambda text, timeout=0: said.append(text))
    return said


def test_save_feedback_names_the_tray_effect_when_on(settings, monkeypatch):
    said = _capture_say(settings, monkeypatch)
    # #1061: the tray is applied only when it moves — walk off then on;
    # the on-save is the one that names the visible effect (#925).
    settings._fields["tray_visible"].setChecked(False)
    settings.save()
    said.clear()  # the off-move's line is not what this test is about
    settings._fields["tray_visible"].setChecked(True)
    settings.save()
    tray_line = next(m for m in said if "Tray icon" in m)
    assert "shown in the system tray" in tray_line, (
        "the feedback must name the visible effect, not just the state (#925)"
    )


def test_save_feedback_names_the_tray_effect_when_off(settings, monkeypatch):
    said = _capture_say(settings, monkeypatch)
    settings._fields["tray_visible"].setChecked(False)
    settings.save()
    tray_line = next(m for m in said if "Tray icon" in m)
    assert "hidden from the system tray" in tray_line


def test_save_confirmation_drops_the_blanket_next_session_claim(settings, monkeypatch):
    # The tray and appearance apply immediately; a blanket "applies to the
    # next session" contradicts the tray's own "applied now" line (#925).
    said = _capture_say(settings, monkeypatch)
    settings.save()
    assert "applies to the next session" not in said[0]
    assert said[0].startswith("Saved to")


# ---- the settings tip: it must describe the tray that exists (#453) -------------


def test_tray_visible_tip_describes_the_tray_that_exists():
    """#453: the settings tip once promised "the live voice-level meter and
    Start/Stop, Monitor and Settings in a click-shown popup" — the surface
    #208 added and #227 removed: an xdg_popup needs a transient parent a
    tray process does not have, so no app-drawn popup exists on any desktop
    and the Monitor window is the visual surface instead. The tip must
    therefore describe the tray that actually exists (tray.py): the grey/red
    icon with its once-a-second status tooltip, the left-click quick control
    (the Monitor window opens on start), the right-click menu, login
    autostart and the KDE applet note. The guard reads the rendered string,
    not the source (the #288 lesson)."""
    from type_as_you_speak import gui_data

    tip = gui_data.TIPS["tray_visible"]
    assert "popup" not in tip.lower(), "no app-drawn popup exists (#227)"
    assert "tooltip" in tip, "the icon's once-a-second status tooltip"
    assert "Monitor" in tip, "the Monitor window is the visual surface"
    assert "Quit" in tip, "the right-click menu"
    assert "login" in tip, "the login autostart"
    assert "KDE" in tip, "the KDE panel-applet note"


def test_autostart_prefers_native_launcher_over_private_python(monkeypatch, tmp_path):
    from type_as_you_speak import autostart

    monkeypatch.setenv("HOME", str(tmp_path))  # no real stable launcher (#565)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    binary = tmp_path / "native/bin"
    binary.mkdir(parents=True)
    launcher = binary / "tays"
    launcher.write_text("#!/bin/sh\nexit 0\n")
    launcher.chmod(0o755)
    entry = autostart.enable(str(binary / "python3"))
    assert f'Exec="{launcher}" tray --detach' in entry.read_text()


def test_autostart_uses_stable_source_launcher(monkeypatch, tmp_path):
    from type_as_you_speak import autostart

    monkeypatch.setenv("HOME", str(tmp_path))  # no real stable launcher (#565)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    root = tmp_path / "source install"
    binary = root / "environments/generation/bin"
    binary.mkdir(parents=True)
    launcher = root / "tays"
    launcher.write_text("#!/bin/sh\nexit 0\n")
    launcher.chmod(0o755)
    entry = autostart.enable(str(binary / "python"))
    assert f'Exec="{launcher}" tray --detach' in entry.read_text()


def test_autostart_escapes_desktop_entry_special_characters(monkeypatch, tmp_path):
    from type_as_you_speak import autostart

    monkeypatch.setenv("HOME", str(tmp_path))  # no real stable launcher (#565)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    executable = '/example/space $`"%\\python'
    entry = autostart.enable(executable).read_text()
    command = next(line for line in entry.splitlines() if line.startswith("Exec="))
    assert "\\\\$" in command
    assert "\\\\`" in command
    assert '\\\\"' in command
    assert "%%" in command
    assert "\\" * 4 in command


# ---- install-path and wiring disclosure (issue #469) --------------------------------


def test_status_text_discloses_source_first_wiring(tray):
    from type_as_you_speak import tray as tray_mod

    st = {"running": False, "model": "small.en", "device": "cpu"}
    base = tray_mod._status_text(st)
    wired = dict(st, wired_checkout="/home/x/code/tays")
    text = tray_mod._status_text(wired)
    assert text.startswith(base), "the disclosure is a suffix, not a replacement"
    assert "source-first: /home/x/code/tays" in text
    mismatch = dict(
        wired,
        install_path="/home/x/.local/share/type-as-you-speak",
        wiring_mismatch=True,
    )
    text = tray_mod._status_text(mismatch)
    assert "/home/x/code/tays" in text
    assert "/home/x/.local/share/type-as-you-speak" in text
    assert "WARNING" in text


def test_tray_tooltip_carries_the_version(tray):
    tray._reader.updated.emit(
        {"running": False, "model": "small.en", "device": "cpu", "version": "1.2.3"}
    )
    assert "1.2.3" in tray.tray_icon.toolTip()
