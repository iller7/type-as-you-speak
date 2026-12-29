"""#924: starting the app reconciles the tray surface.

"Quit tray icon" hides the icon for now and writes no config, so the saved
``tray_visible`` is the source of truth: config on + no tray process → the
next app start brings the icon back. These tests pin that decision at the
seams — the non-mutating lock probe, the reconcile's launch decision, and
where ``cmd_monitor`` hooks the reconcile in (a fresh launch yes, an
already-open switch no). The launch itself is a desktop-layer effect; the
decision and the wiring are what is pinned here.
"""

import argparse
import os
import sys
import types

from type_as_you_speak import cli, config, lifecycle


# ---- the non-mutating lock probe (mirrors pill_up / monitor_up) --------------


def test_tray_up_is_false_when_no_process_holds_the_lock():
    assert lifecycle.tray_up() is False


def test_tray_up_is_true_while_a_process_holds_the_lock():
    held = lifecycle._acquire_lock("tray.pid", os.getpid())
    assert held is not None  # the fixture state dir is fresh, so we get it
    try:
        assert lifecycle.tray_up() is True
    finally:
        lifecycle._release_lock(held)
    # given the lock back, the probe reads "down" again
    assert lifecycle.tray_up() is False


def test_tray_up_does_not_disturb_the_pid_metadata():
    """The probe acquires and gives the lock back; it must not write a pid
    over the holder's (pid metadata belongs to the owning process)."""
    held = lifecycle._acquire_lock("tray.pid", 4242)
    assert held is not None
    try:
        lifecycle.tray_up()  # probe while 4242 holds it
        from type_as_you_speak import system

        pid_file = system._state_dir() / "tray.pid"
        assert pid_file.read_text().strip() == "4242"
    finally:
        lifecycle._release_lock(held)


# ---- the reconcile decision (config + probe → launch) -----------------------


def _record_launch(monkeypatch, *, visible, up):
    """Patch the three seams the decision reads; return the launch recorder."""
    launched: list = []
    monkeypatch.setattr(config, "load_config", lambda: {"tray_visible": visible})
    monkeypatch.setattr(lifecycle, "tray_up", lambda: up)
    monkeypatch.setattr(cli.subprocess, "Popen", lambda *a, **k: launched.append(a[0]))
    return launched


def test_reconcile_launches_the_tray_when_visible_and_down(monkeypatch):
    launched = _record_launch(monkeypatch, visible=True, up=False)
    cli._reconcile_tray_on_start()
    assert len(launched) == 1
    # reuses the autostart/settings launch path: `tays tray --detach`
    assert launched[0][-2:] == ["tray", "--detach"]


def test_reconcile_is_a_noop_when_the_config_hides_the_tray(monkeypatch):
    launched = _record_launch(monkeypatch, visible=False, up=False)
    cli._reconcile_tray_on_start()
    assert launched == []


def test_reconcile_is_a_noop_when_the_tray_is_already_up(monkeypatch):
    launched = _record_launch(monkeypatch, visible=True, up=True)
    cli._reconcile_tray_on_start()
    assert launched == []


def test_reconcile_defaults_to_visible_when_the_key_is_absent(monkeypatch):
    """An old config without the key reads as the product default (on)."""
    launched: list = []
    monkeypatch.setattr(config, "load_config", lambda: {})
    monkeypatch.setattr(lifecycle, "tray_up", lambda: False)
    monkeypatch.setattr(cli.subprocess, "Popen", lambda *a, **k: launched.append(a[0]))
    cli._reconcile_tray_on_start()
    assert len(launched) == 1


def test_reconcile_swallows_a_failed_launch(monkeypatch):
    """Best effort by contract: a failed launch never blocks the window."""
    monkeypatch.setattr(config, "load_config", lambda: {"tray_visible": True})
    monkeypatch.setattr(lifecycle, "tray_up", lambda: False)

    def boom(*a, **k):
        raise OSError("no tray")

    monkeypatch.setattr(cli.subprocess, "Popen", boom)
    cli._reconcile_tray_on_start()  # must not raise


# ---- where cmd_monitor hooks the reconcile in --------------------------------


def _fake_monitor(monkeypatch):
    fake = types.SimpleNamespace(main=lambda index: 0, TAB_INDEX={"monitor": 0})
    import type_as_you_speak

    monkeypatch.setitem(sys.modules, "type_as_you_speak.monitor", fake)
    monkeypatch.setattr(type_as_you_speak, "monitor", fake, raising=False)


def test_cmd_monitor_reconciles_the_tray_on_a_fresh_launch(monkeypatch):
    calls: list = []
    monkeypatch.setattr(cli, "_reconcile_tray_on_start", lambda: calls.append(True))
    monkeypatch.setattr(lifecycle, "_acquire_lock", lambda *a, **k: object())
    monkeypatch.setattr(lifecycle, "_release_lock", lambda lock: None)
    _fake_monitor(monkeypatch)
    rc = cli.cmd_monitor(
        argparse.Namespace(tab="monitor", settings=False, detach=False)
    )
    assert rc == 0
    assert calls == [True]


def test_cmd_monitor_skips_the_reconcile_when_a_window_is_already_open(monkeypatch):
    calls: list = []
    monkeypatch.setattr(cli, "_reconcile_tray_on_start", lambda: calls.append(True))
    # the lock is held by another window → the already-open switch path
    monkeypatch.setattr(lifecycle, "_acquire_lock", lambda *a, **k: None)
    rc = cli.cmd_monitor(
        argparse.Namespace(tab="monitor", settings=False, detach=False)
    )
    assert rc == 0
    assert calls == []
