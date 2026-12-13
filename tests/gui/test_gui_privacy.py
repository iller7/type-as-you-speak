import json
import subprocess

import pytest


@pytest.fixture
def settings(monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import gui

    application = QApplication.instance() or QApplication([])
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
    # Save applies the tray checkbox immediately (issue #207): record instead
    # of spawning a real tray process in the test environment.
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_launch_tray",
        lambda self: None,
    )
    window = gui.SettingsWindow()
    yield window
    window._timer.stop()
    destroy_window(window)
    assert application is not None


def test_strict_checkbox_is_default_and_survives_save_reload(settings):
    from type_as_you_speak import config

    checkbox = settings._fields["strict_offline"]
    assert checkbox.isChecked()
    assert "Download" in settings.dl_btn.text()
    checkbox.setChecked(False)
    settings.save()
    assert config.load_config()["strict_offline"] is False
    checkbox.setChecked(True)
    settings.reload()
    assert checkbox.isChecked() is False
    checkbox.setChecked(True)
    settings.save()
    assert config.load_config()["strict_offline"] is True


def test_listening_bar_keeps_only_model_and_device(settings, monkeypatch):
    from type_as_you_speak import gui_settings

    monkeypatch.setattr(
        gui_settings, "load_config", lambda: {"strict_offline": True, "device": "auto"}
    )
    line = settings._status_line(
        {
            "running": True,
            "state": "listening",
            "model": "small.en",
            "device": "cuda",
            "gpu": "NVIDIA GeForce RTX 5090",
            "pid": 4242,
            "strict_offline": True,
            "network_guard": True,
        }
    )
    assert "Listening" in line
    assert "small.en on NVIDIA GeForce RTX 5090 (CUDA)" in line
    # The always-on tails are gone (#226): no pid, no privacy or device noise.
    assert "(pid" not in line
    assert "strict offline" not in line
    assert "privacy" not in line
    assert "configured:" not in line


def test_privacy_tail_needs_a_known_policy_that_differs_from_config(
    settings, monkeypatch
):
    from type_as_you_speak import gui_settings

    monkeypatch.setattr(
        gui_settings, "load_config", lambda: {"strict_offline": True, "device": "auto"}
    )
    base = {"running": True, "state": "listening", "model": "tiny.en", "device": "cpu"}
    # Preparing: the runtime has not reported a policy yet — silence, not a
    # false alarm (the old bar compared the config against None).
    unknown = settings._status_line(dict(base))
    assert "privacy" not in unknown
    assert "strict offline" not in unknown
    # The runtime is unprotected while the saved policy is on: say so,
    # honestly — the bar never claims protection it does not have.
    mismatch = settings._status_line(dict(base, strict_offline=False))
    assert "privacy setting changed; stop and restart to apply" in mismatch
    # Both agree: the bar stays quiet.
    agreed = settings._status_line(dict(base, strict_offline=True))
    assert "privacy" not in agreed


def test_device_tail_needs_a_genuine_mismatch(settings, monkeypatch):
    from type_as_you_speak import gui_settings

    base = {"running": True, "state": "listening", "model": "small.en"}
    # "auto" resolves to the device the session runs on — never out of sync.
    monkeypatch.setattr(
        gui_settings, "load_config", lambda: {"strict_offline": True, "device": "auto"}
    )
    auto = settings._status_line(dict(base, device="cuda", gpu="RTX 5090"))
    assert "configured:" not in auto
    # The configured device matches the running session — silence.
    monkeypatch.setattr(
        gui_settings, "load_config", lambda: {"strict_offline": True, "device": "cpu"}
    )
    same = settings._status_line(dict(base, device="cpu"))
    assert "configured:" not in same
    # A real divergence — explain it.
    diverged = settings._status_line(dict(base, device="cuda", gpu="RTX 5090"))
    assert "(configured: cpu — applies to the next session)" in diverged


def test_environment_override_is_visible_and_does_not_overwrite_saved_policy(
    settings, monkeypatch, destroy_window
):
    import tomllib
    from type_as_you_speak import config, gui

    settings.save()
    monkeypatch.setenv("DICTATE_STRICT_OFFLINE", "0")
    overridden = gui.SettingsWindow()
    try:
        checkbox = overridden._fields["strict_offline"]
        assert checkbox.isChecked() is False
        assert checkbox.isEnabled() is False
        overridden.save()
        saved = tomllib.loads(config.user_config_path().read_text())
        assert saved["strict_offline"] is True
    finally:
        overridden._timer.stop()
        destroy_window(overridden)


def test_settings_use_utf8_even_with_a_windows_style_default_encoding(
    settings, monkeypatch
):
    from pathlib import Path
    from type_as_you_speak import config

    original_write = Path.write_text
    target = config.user_config_path()

    def platform_default(path, data, encoding=None, **kwargs):
        if path == target and encoding is None:
            encoding = "cp1252"
        return original_write(path, data, encoding=encoding, **kwargs)

    monkeypatch.setattr(Path, "write_text", platform_default)
    settings._fields["strict_offline"].setChecked(False)
    settings.save()
    target.read_bytes().decode("utf-8")
    assert config.load_config()["strict_offline"] is False


@pytest.mark.parametrize(
    "phase,caption",
    [(None, "Preparing"), ("preparing", "Preparing"), ("listening", "Listening")],
)
def test_status_caption_distinguishes_preparation(settings, phase, caption):
    assert caption in settings._status_line({"running": True, "state": phase})
