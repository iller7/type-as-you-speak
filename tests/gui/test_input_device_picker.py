"""The input-device picker on the Model & device tab (#431).

The picker is fed by the same discovery as `tays devices` — but
in-process: the idle_status fixture makes any SettingsWindow._tays call
fail, and the listing itself is stubbed there, so these tests pin the
Qt plumbing (off-thread enumeration, signal arrival, persistence)
without an audio server or a real device.
"""

import time

import pytest


@pytest.fixture
def picker_env(idle_status, monkeypatch, tmp_path):
    """Offscreen QApplication plus the patches a real SettingsWindow needs
    at construction (mirrors the save-test fixture, minus the window —
    tests write their config before building it)."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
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
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    # Save applies the tray checkbox immediately: record, never spawn.
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_launch_tray",
        lambda self: None,  # noqa: E731
    )
    return app, tmp_path


def _window():
    from type_as_you_speak import gui_settings

    win = gui_settings.SettingsWindow()
    win._timer.stop()
    return win


def _settle(app, condition, timeout=3.0):
    """Pump the event loop until the off-thread listing lands (the
    gui_status pattern: pool thread -> signal -> main thread)."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "the picker never settled"
        app.processEvents()
        time.sleep(0.002)


def _write_config(tmp_path, text):
    path = tmp_path / "type-as-you-speak" / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_picker_lists_the_sources_with_default_first(picker_env, destroy_window):
    app, _tmp = picker_env
    win = _window()
    try:
        _settle(app, lambda: win.input_combo.findText("SyntheticMic") >= 0)
        texts = [win.input_combo.itemText(i) for i in range(win.input_combo.count())]
        assert texts[0] == "default"
        # the same listing `tays devices` prints (stubbed in idle_status)
        assert "SyntheticMic" in texts and "WebcamMic" in texts
        # …and the picker carries its plain-English help like every field
        assert win._tips.get(win.input_combo)
    finally:
        destroy_window(win)


def test_a_saved_device_the_listing_does_not_know_stays_visible(
    picker_env, destroy_window, monkeypatch, tmp_path
):
    # The session-start validator warns about an unknown name and falls
    # back; the picker must not silently drop it — the user fixes it here.
    app, _tmp = picker_env
    _write_config(tmp_path, 'input_device = "Ghost.Mic"\n')
    win = _window()
    try:
        _settle(app, lambda: win.input_combo.findText("SyntheticMic") >= 0)
        assert win.input_combo.currentText() == "Ghost.Mic"
        assert win.input_combo.findText("Ghost.Mic") >= 0
    finally:
        destroy_window(win)


def test_an_unlisted_input_name_rises_a_callout_not_only_a_log_line(
    picker_env, destroy_window, tmp_path
):
    """#1080: "Ghost.Mic" is not a capture source — the session falls back
    to default and warns in the log only. The callout is the user-facing
    signal: it rises when the listing lands, names the real sources and
    the fallback, and stands down once the selection names one."""
    app, _tmp = picker_env
    _write_config(tmp_path, 'input_device = "Ghost.Mic"\n')
    win = _window()
    try:
        _settle(app, lambda: win.input_combo.findText("SyntheticMic") >= 0)
        callout = win._problem_callouts.get("input_device")
        assert callout is not None, "no callout for an unlisted input name"
        assert not callout.isHidden()
        text = callout.text()
        assert "Ghost.Mic" in text
        assert "SyntheticMic" in text and "default" in text
        # Picking a real source stands the row down.
        win.input_combo.setCurrentText("WebcamMic")
        app.processEvents()
        assert callout.isHidden()
    finally:
        destroy_window(win)


def test_selection_saves_and_survives_a_restart(picker_env, destroy_window, tmp_path):
    from type_as_you_speak import config

    app, _tmp = picker_env
    win = _window()
    try:
        _settle(app, lambda: win.input_combo.findText("WebcamMic") >= 0)
        win.input_combo.setCurrentText("WebcamMic")
        win.save()
        assert config.load_config()["input_device"] == "WebcamMic"
    finally:
        destroy_window(win)
    # A fresh window (the "restart") shows the saved choice.
    win2 = _window()
    try:
        _settle(app, lambda: win2.input_combo.currentText() == "WebcamMic")
    finally:
        destroy_window(win2)


def test_reload_reflects_a_changed_config(picker_env, destroy_window, tmp_path):
    app, _tmp = picker_env
    win = _window()
    try:
        _settle(app, lambda: win.input_combo.findText("SyntheticMic") >= 0)
        _write_config(tmp_path, 'input_device = "WebcamMic"\n')
        win.reload()
        assert win.input_combo.currentText() == "WebcamMic"
    finally:
        destroy_window(win)
