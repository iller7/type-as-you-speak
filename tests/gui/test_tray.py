"""The system tray icon (``tays tray``, tray.py) — the always-present surface
for desktops without the Plasma applet (issue #207).

Pins the contracts the icon is built on:

  * the grey/red mic pair ships inside the package and renders (a null SVG
    icon would be an invisible tray icon);
  * the status poll drives the icon swap and the one-line status (the
    applet's words, so every desktop reads the same line), and keeps the
    last known state when the poll fails;
  * the scope feed keeps the monitor's 1 s freshness gate (stale = freeze)
    and feeds the shared scope by REASSIGNING ``samples`` (the contract the
    monitor's tests pin — the applet's blank-popup bug);
  * the popup controls are NoFocus (the start/stop loop) and drive the
    applet's exact command set; the popup is a transient Qt.Popup (it closes
    on outside click);
  * ``tays tray`` is single-instance, ``--detach`` spawns in its own
    session, and a missing 'gui' extra is refused cleanly;
  * the settings window applies the checkbox immediately (autostart entry +
    start/stop), and the autostart entry disables with ``Hidden=true``.
"""

import argparse
import json
import subprocess
import time

import pytest


# ---- fixtures ----------------------------------------------------------------


@pytest.fixture
def offscreen(monkeypatch, tmp_path):
    """An offscreen QApplication plus the patches needed to construct real
    windows in a test (no GPU probes, no real ``tays`` subprocess)."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)

    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(gui.gui_system, "_nvidia_gpu", lambda: None)
    monkeypatch.setattr(gui.gui_system, "_amd_gpu", lambda: None)
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_tays",
        lambda *args: subprocess.CompletedProcess(
            [], 0, json.dumps({"running": False})
        ),
    )
    yield app
    assert app is not None


@pytest.fixture
def tray(offscreen):
    """A real TrayIcon with its state files in a temp dir; the poll timers
    are stopped after the test."""
    from type_as_you_speak import tray as tray_mod

    t = tray_mod.TrayIcon()
    yield t
    t._t_status.stop()
    t._t_wave.stop()
    t.close()


@pytest.fixture
def settings(monkeypatch, offscreen, tmp_path):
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
    window.close()


class _FakeScopeRoot:
    def __init__(self) -> None:
        self.props = {}

    def setProperty(self, name, value) -> None:
        self.props[name] = value


class _FakeWave:
    """A stand-in for ``_ScopeView`` whose ``rootObject()`` records writes, so
    the feed contract is tested without depending on QML load timing."""

    def __init__(self) -> None:
        self.root = _FakeScopeRoot()

    def rootObject(self):
        return self.root


# ---- the shipped icon pair ------------------------------------------------------


def test_tray_icon_pair_ships_and_renders(offscreen):
    """The tray icons are package data next to the module; a null icon (e.g.
    a missing SVG plugin or a missing file) would be an invisible tray."""
    from type_as_you_speak import tray as tray_mod

    idle, active = tray_mod._tray_icons()
    assert idle is not None and active is not None
    assert not idle.isNull(), "the idle icon would be invisible in the tray"
    assert not active.isNull(), "the active icon would be invisible in the tray"


def test_icon_files_are_the_applet_pair():
    """The package copy must be byte-identical to the applet's pair (the
    design source of truth) — one artwork, not two drifting copies."""
    from pathlib import Path

    import type_as_you_speak.tray as tray_mod

    pkg = Path(tray_mod.__file__).resolve().parent / "icons"
    applet = Path(__file__).resolve().parents[2] / "applet" / "contents" / "icons"
    assert (pkg / "type-as-you-speak-idle.svg").read_bytes() == (
        applet / "type-as-you-speak.svg"
    ).read_bytes()
    assert (pkg / "type-as-you-speak-active.svg").read_bytes() == (
        applet / "type-as-you-speak-active.svg"
    ).read_bytes()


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
            "● Listening — small.en on NVIDIA GeForce RTX 5090 (CUDA)",
        ),
        (
            {
                "running": True,
                "state": "preparing",
                "model": "small.en",
                "device": "cpu",
                "cpu": "Ryzen 9",
            },
            "● Preparing — small.en on Ryzen 9 (CPU)",
        ),
        (
            {"running": False, "model": "small.en", "device": "auto"},
            "● Stopped — small.en (device: auto)",
        ),
        (
            {"running": False, "model": "base.en", "device": "cpu", "cpu": "Ryzen 9"},
            "● Stopped — base.en (device: cpu — Ryzen 9)",
        ),
    ],
)
def test_status_text(tray, st, expected):
    from type_as_you_speak import tray as tray_mod

    assert tray_mod._status_text(st) == expected


def test_status_tick_swaps_icon_and_label(tray, monkeypatch):
    monkeypatch.setattr(
        tray,
        "_status_json",
        lambda: {
            "running": True,
            "state": "listening",
            "model": "small.en",
            "device": "cpu",
        },
    )
    tray._tick_status()
    assert tray._running is True
    assert "Listening" in tray.status_label.text()
    assert not tray.tray_icon.icon().isNull()
    assert "Stop" in tray.act_session.text()

    monkeypatch.setattr(
        tray,
        "_status_json",
        lambda: {"running": False, "model": "small.en", "device": "cpu"},
    )
    tray._tick_status()
    assert tray._running is False
    assert "Stopped" in tray.status_label.text()
    assert "Start" in tray.act_session.text()


def test_status_tick_keeps_last_state_when_the_poll_fails(tray, monkeypatch):
    monkeypatch.setattr(
        tray,
        "_status_json",
        lambda: {"running": True, "state": "listening", "model": "m", "device": "cpu"},
    )
    tray._tick_status()
    label = tray.status_label.text()

    def boom():
        raise RuntimeError("no status")

    monkeypatch.setattr(tray, "_status_json", boom)
    tray._tick_status()
    assert tray._running is True, "a failed poll must not flip the icon"
    assert tray.status_label.text() == label


# ---- the live scope feed (same contract as the monitor) ------------------------


def test_wave_feed_reassigns_the_scope_samples(tray, monkeypatch):
    """The shared scope is fed by REASSIGNING ``samples`` (setProperty) — a
    mutation-only feed would not repaint (the applet's blank-popup bug)."""
    fake = _FakeWave()
    monkeypatch.setattr(tray, "wave", fake)
    tray._wave_samples = []

    now = time.time()
    tray._push_wave(now, 0.5)

    assert fake.root.props["samples"] == [{"ts": now, "lvl": 0.5}]
    assert fake.root.props["animating"] is True


def test_wave_freshness_gate_freezes_stale_data(tray, monkeypatch, tmp_path):
    fake = _FakeWave()
    monkeypatch.setattr(tray, "wave", fake)
    tray._wave_samples = []

    # A stale sample (session over) is ignored — the scope holds its value.
    stale = {"ts": time.time() - 5.0, "level": 0.9}
    tray._level_file.write_text(json.dumps(stale))
    tray._tick_wave()
    assert tray._wave_samples == []

    # A fresh sample (a live session writes ~30x/sec) is pushed into the ring.
    fresh = {"ts": time.time(), "level": 0.7}
    tray._level_file.write_text(json.dumps(fresh))
    tray._tick_wave()
    assert len(tray._wave_samples) == 1
    assert abs(tray._wave_samples[0][1] - 0.7) < 1e-9


# ---- the popup: transient + NoFocus controls + the applet's command set --------


def test_popup_is_transient_and_toggles(tray):
    """A Qt.Popup closes itself on any outside click — the documented way to
    do a transient panel from a tray icon (never a second window)."""
    from PySide6.QtCore import Qt

    assert tray.windowFlags() & Qt.WindowType.Popup
    assert not tray.isVisible()
    tray._toggle_popup()
    assert tray.isVisible()
    tray._toggle_popup()
    assert not tray.isVisible()


def test_popup_controls_are_nofocus_and_drive_the_applet_commands(tray, monkeypatch):
    """NoFocus guards against the start/stop loop (a focused Start/Stop
    re-triggers `tays toggle` on every transcribed space/enter); the command
    set is the applet's exact one."""
    from PySide6.QtCore import Qt

    runs = []
    monkeypatch.setattr(tray, "_run", lambda *args: runs.append(args))
    for b in (tray.session_btn, tray.monitor_btn, tray.settings_btn):
        assert b.focusPolicy() == Qt.FocusPolicy.NoFocus

    tray.session_btn.click()
    tray.monitor_btn.click()
    tray.settings_btn.click()
    assert runs == [
        ("toggle",),
        ("monitor", "--detach"),
        ("monitor", "--settings", "--detach"),
    ]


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
    cleanly instead of running a process with no visible surface."""
    from PySide6.QtWidgets import QSystemTrayIcon

    from type_as_you_speak import tray as tray_mod

    monkeypatch.setattr(QSystemTrayIcon, "isVisible", lambda self: False)
    assert tray_mod.main() == 1
    assert "no system tray" in capsys.readouterr().err


# ---- the autostart entry (enable / disable / Hidden) ----------------------------


def test_autostart_enable_and_disable_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from type_as_you_speak import autostart

    p = autostart.enable("/usr/bin/python3.12")
    assert p == tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    text = p.read_text(encoding="utf-8")
    assert "Exec=/usr/bin/python3.12 -m type_as_you_speak tray --detach" in text
    assert "Hidden" not in text

    p2 = autostart.disable()
    assert p2 == p
    assert "Hidden=true" in p.read_text(encoding="utf-8")

    autostart.enable("/usr/bin/python3.12")
    assert "Hidden" not in p.read_text(encoding="utf-8")


def test_stop_tray_signals_a_live_process(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from type_as_you_speak import lifecycle

    state = tmp_path / "type-as-you-speak"
    state.mkdir(parents=True)
    proc = subprocess.Popen(["sleep", "30"])
    try:
        (state / "tray.pid").write_text(f"{proc.pid}\n")
        assert lifecycle.stop_tray() is True
        deadline = time.time() + 5
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        assert proc.poll() is not None, "the tray process was not stopped"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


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


def test_tray_launch_failure_keeps_the_saved_value(settings, monkeypatch):
    """A failure applying the tray effect must never undo the config write —
    the saved value is the source of truth and the next save retries."""

    def boom():
        raise RuntimeError("no tray available")

    settings._launch_tray = boom
    settings.save()
    from type_as_you_speak import config

    assert config.load_config()["tray_visible"] is True
    assert any("could not be started/stopped" in str(a) for a in settings._dialogs)
