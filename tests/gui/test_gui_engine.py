# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Settings window engine selection: the engine radios, the per-engine model
slider (Whisper notches vs Qwen3-ASR sizes), the whisper-only options greyed
out under Qwen, the save/reload round-trip (engine + qwen_model), and the
qwen download child command."""

import json
import subprocess

import pytest


@pytest.fixture
def settings(monkeypatch, tmp_path):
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
    monkeypatch.setattr(gui.gui_system, "_qwen_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_qwen_extra_installed", lambda: False)
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_tays",
        lambda *args: subprocess.CompletedProcess(
            [], 0, json.dumps({"running": False})
        ),
    )
    dialogs = []
    record = lambda *args: dialogs.append(args)  # noqa: E731
    monkeypatch.setattr(gui.QMessageBox, "critical", record)
    monkeypatch.setattr(gui.QMessageBox, "warning", record)
    monkeypatch.setattr(gui.QMessageBox, "information", record)
    window = gui.SettingsWindow()
    window._dialogs = dialogs
    yield window
    window._timer.stop()
    window.close()
    assert application is not None


def _cfg_path(tmp_path):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _read_cfg(tmp_path):
    import tomlkit

    return tomlkit.parse(_cfg_path(tmp_path).read_text(encoding="utf-8"))


def test_engine_radios_exist_and_whisper_is_the_default(settings):
    from type_as_you_speak import gui

    assert set(settings._engine_btns) == {"whisper", "qwen"}
    assert settings._engine() == "whisper"
    assert settings.model_slider.maximum() == len(gui.MODEL_RANKS) - 1
    assert "Whisper" not in settings.model_label.text()
    assert "Qwen3-ASR" not in settings.model_label.text()


def test_selecting_qwen_switches_notches_and_greys_whisper_only(settings):
    from type_as_you_speak import gui

    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    assert settings._engine() == "qwen"
    assert settings.model_slider.maximum() == len(gui.QWEN_RANKS) - 1
    assert "Qwen3-ASR 0.6b" in settings.model_label.text()

    # whisper-only options are greyed out (with an explanatory tip)
    grey = (
        settings._fields["cpu_threads"],
        settings._fields["no_repeat_ngram_size"],
        settings._fields["condition_on_previous_text"],
        settings._dev_btns["rocm"],
        settings.hw_area,
    )
    for w in grey:
        assert not w.isEnabled()
        assert "Whisper engine only" in w.toolTip()

    # shared options stay available (cuda reflects the fixture's no-GPU probe)
    for key in ("language", "commit_lag_s", "transcribe_every_s", "strict_offline"):
        assert settings._fields[key].isEnabled()
    assert settings._dev_btns["auto"].isEnabled()
    assert settings._dev_btns["cpu"].isEnabled()
    assert settings.tails_area.isEnabled()


def test_selecting_whisper_again_reenables_everything(settings):
    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    settings._engine_btns["whisper"].setChecked(True)
    settings._engine_clicked()
    from type_as_you_speak import gui

    assert settings.model_slider.maximum() == len(gui.MODEL_RANKS) - 1
    for w in (
        settings._fields["cpu_threads"],
        settings._fields["no_repeat_ngram_size"],
        settings._fields["condition_on_previous_text"],
        settings._dev_btns["rocm"],
        settings.hw_area,
    ):
        assert w.isEnabled()
    assert "Whisper engine only" not in settings.hw_area.toolTip()


def test_save_qwen_engine_writes_engine_and_qwen_model(settings, tmp_path):
    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    settings.model_slider.setValue(1)  # 1.7b
    settings.save()
    doc = _read_cfg(tmp_path)
    assert doc["engine"] == "qwen"
    assert doc["qwen_model"] == "1.7b"
    assert doc["model_name"] == "small.en"  # the Whisper choice is untouched


def test_switching_back_to_whisper_keeps_the_qwen_choice(settings, tmp_path):
    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    settings.model_slider.setValue(1)
    settings.save()
    settings._engine_btns["whisper"].setChecked(True)
    settings._engine_clicked()
    settings.model_slider.setValue(2)  # small.en
    settings.save()
    doc = _read_cfg(tmp_path)
    assert doc["engine"] == "whisper"
    assert doc["model_name"] == "small.en"
    assert doc["qwen_model"] == "1.7b"  # preserved across the switch


def test_reload_shows_the_qwen_state(settings, tmp_path):
    _cfg_path(tmp_path).write_text(
        'engine = "qwen"\nqwen_model = "1.7b"\n', encoding="utf-8"
    )
    settings.reload()
    assert settings._engine_btns["qwen"].isChecked()
    assert settings.model_slider.maximum() == 1
    assert settings.model_slider.value() == 1
    assert "Qwen3-ASR 1.7b" in settings.model_label.text()
    assert settings._selected_model() == "1.7b"


def test_qwen_model_not_on_the_slider_is_noted(settings, tmp_path):
    _cfg_path(tmp_path).write_text(
        'engine = "qwen"\nqwen_model = "org/custom-asr"\n', encoding="utf-8"
    )
    settings.reload()
    assert settings._engine() == "qwen"
    assert settings.model_custom == "org/custom-asr"
    assert "not on this slider" in settings.model_label.text()
    assert settings._selected_model() == "org/custom-asr"


def test_missing_qwen_extra_is_said_in_the_label(settings, monkeypatch):
    from type_as_you_speak import gui

    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    assert "[qwen] extra is not installed" in settings.model_label.text()

    monkeypatch.setattr(gui.gui_system, "_qwen_extra_installed", lambda: True)
    settings._engine_clicked()
    assert "extra is not installed" not in settings.model_label.text()


def test_download_child_command_is_engine_aware(settings):
    from type_as_you_speak import gui_download

    cmd, _env = gui_download.download_process_command("0.6b", engine="qwen")
    code = cmd[cmd.index("-c") + 1]
    assert "download_qwen" in code
    assert "download_command" not in code

    cmd, _env = gui_download.download_process_command("small.en")
    code = cmd[cmd.index("-c") + 1]
    assert "download_command" in code
    assert "download_qwen" not in code

    job = gui_download.ModelDownload()
    assert job.engine == "whisper"
    job = gui_download.ModelDownload(engine="qwen")
    assert job.engine == "qwen"


def test_whisper_language_twin_sync_is_skipped_on_qwen(settings):
    settings._engine_btns["qwen"].setChecked(True)
    settings._engine_clicked()
    # A non-English language: whisper would switch the notch to the
    # multilingual twin; qwen has no twins — the notch must not move.
    settings.lang_combo.setCurrentText("🇩🇪 Deutsch (de)")
    assert settings.model_slider.value() == 0
    assert "English-only" not in settings.statusBar().currentMessage()

    # ... and the whisper engine still does the twin switch
    settings._engine_btns["whisper"].setChecked(True)
    settings._engine_clicked()
    settings.model_slider.setValue(0)  # tiny.en
    settings.lang_combo.setCurrentText("🇩🇪 Deutsch (de)")
    assert settings._selected_model() == "tiny"
