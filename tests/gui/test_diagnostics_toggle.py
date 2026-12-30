"""The diagnostics master switch in the settings window (#965): a
System-tab checkbox, on by default, that mutes the whole diagnostic log
family when turned off.

The window's save/reload flow is generic over the field registry, so
these tests pin the three things only this feature decides: the checkbox
exists on the System page with its contract label, the switch round-trips
through Save/reload like every other key, and the model download's
outcome line — the one log writer outside the session family — rides the
switch too."""

import pytest


@pytest.fixture
def application(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


@pytest.fixture
def settings(idle_status, application, monkeypatch, tmp_path, destroy_window):
    """A real SettingsWindow under temporary config/state trees — the
    same guardrails as the cleanup suite: record dialogs instead of
    running a modal loop, record tray launches instead of spawning a
    real tray, keep the hardware probes deterministic."""
    from type_as_you_speak import gui

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("DICTATE_CLEANUP_MODEL", raising=False)
    monkeypatch.delenv("DICTATE_DIAGNOSTICS", raising=False)
    from type_as_you_speak import gpus

    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    # Keep any cleanup-model state off the machine's real cache: the
    # window's construction must never read whatever a real download
    # left behind (the full-suite import order can freeze huggingface's
    # cache constant before the fixture's HF_HOME applies).
    from type_as_you_speak import cleanup_model

    monkeypatch.setattr(
        cleanup_model, "cleanup_model_dir", lambda: tmp_path / "cleanup-model"
    )
    dialogs = []
    record = lambda *args: dialogs.append(args)  # noqa: E731
    monkeypatch.setattr(gui.QMessageBox, "critical", record)
    monkeypatch.setattr(gui.QMessageBox, "warning", record)
    monkeypatch.setattr(gui.QMessageBox, "information", record)
    launched = []
    monkeypatch.setattr(
        gui.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )  # noqa: E731
    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)


def test_the_system_page_carries_the_diagnostics_switch(settings):
    # #965: the master switch is a System-tab checkbox — on by default,
    # so an existing install's logging never changes under it.
    box = settings._fields.get("diagnostics")
    assert box is not None, "the System page must carry the diagnostics checkbox"
    assert box.text() == "Write diagnostic logs"
    assert box.isChecked() is True


def test_the_switch_round_trips_through_save_and_reload(settings):
    # #965: off saves as diagnostics = false, and a reload brings the
    # saved state back — the widget's dirty state never wins.
    from type_as_you_speak import config

    settings._fields["diagnostics"].setChecked(False)
    settings.save()
    assert config.load_config()["diagnostics"] is False
    settings._fields["diagnostics"].setChecked(True)
    settings.reload()
    assert settings._fields["diagnostics"].isChecked() is False


def test_disabled_diagnostics_write_no_download_outcome(settings):
    # #965: the model download's outcome line is the one log writer
    # outside the session family — it rides the switch too.
    from type_as_you_speak import session_log, system

    target = system.ensure_state_dir() / "model-download.log"
    session_log.set_enabled(False)
    try:
        settings._log_download("ready", 0)
        assert not target.exists()
    finally:
        session_log.set_enabled(True)
