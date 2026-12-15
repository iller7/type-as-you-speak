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
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_tays",
        lambda *args: subprocess.CompletedProcess(
            [], 0, json.dumps({"running": False})
        ),
    )
    # Record dialogs instead of running a modal event loop (offscreen + no
    # interaction), so failure paths are testable and assertions can check
    # which message was shown.
    dialogs = []
    record = lambda *args: dialogs.append(args)  # noqa: E731
    monkeypatch.setattr(gui.QMessageBox, "critical", record)
    monkeypatch.setattr(gui.QMessageBox, "warning", record)
    monkeypatch.setattr(gui.QMessageBox, "information", record)
    # Save applies the tray checkbox immediately (issue #207): record instead
    # of spawning a real tray process in the test environment.
    launched = []
    monkeypatch.setattr(
        gui.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )  # noqa: E731
    window = gui.SettingsWindow()
    window._dialogs = dialogs
    window._launched = launched
    yield window
    window._timer.stop()
    destroy_window(window)
    assert application is not None


def _cfg():
    from type_as_you_speak import config

    return config.load_config()


# ---- A. single source of truth: file target vs inline settings --------------


def test_save_with_file_target_writes_file_and_clears_inline(settings, tmp_path):
    target = tmp_path / "lists" / "hotwords.txt"
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("alpha\nbeta")
    settings.save()
    assert target.is_file(), "the list file was not created"
    stored = {
        line.strip()
        for line in target.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    assert stored == {"alpha", "beta"}
    cfg = _cfg()
    assert str(cfg.get("hotwords", "")).strip() == "", (
        "inline copy must be cleared once a file target holds the list"
    )
    assert str(cfg.get("hotwords_file", "")).strip() == str(target)


def test_save_preserves_list_file_header_comments(settings, tmp_path):
    target = tmp_path / "hotwords.txt"
    target.write_text(
        "# Hotwords for dictation\n# One per line, comma/semicolon free.\n\noldword\n",
        encoding="utf-8",
    )
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("newword")
    settings.save()
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# Hotwords for dictation"), "header comments were stripped"
    assert "# One per line, comma/semicolon free." in text
    assert "newword" in text
    assert "oldword" not in text, "old content should be replaced by the editor's"


def test_switch_file_inline_file_roundtrips_without_dangling_reference(
    settings, tmp_path
):
    target = tmp_path / "hotwords.txt"
    # 1) save to a file
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("word1")
    settings.save()
    assert target.is_file()
    # 2) move the list back into the inline settings
    settings._fields["hotwords_file"].setText("")
    settings.hw_area.setPlainText("word1\nword2")
    settings.save()
    cfg = _cfg()
    assert str(cfg.get("hotwords_file", "")).strip() == "", (
        "the file reference should clear when the list moves inline"
    )
    inline = str(cfg.get("hotwords", ""))
    assert "word1" in inline and "word2" in inline
    # 3) back to a file — no reference may be left pointing at a missing file
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("word2\nword3")
    settings.save()
    cfg = _cfg()
    ref = str(cfg.get("hotwords_file", "")).strip()
    assert ref == str(target) and target.is_file()
    assert "word3" in target.read_text(encoding="utf-8")


# ---- B. failure paths --------------------------------------------------------


def test_unwritable_config_path_leaves_no_partial_config(settings, monkeypatch):
    from pathlib import Path
    from type_as_you_speak import config

    cfg_path = config.user_config_path()
    settings._fields["strict_offline"].setChecked(True)
    settings.save()
    before = cfg_path.read_bytes()
    assert cfg_path.is_file()

    original = Path.write_text

    def deny(path, data, encoding=None, **kwargs):
        if Path(path) == cfg_path:
            raise PermissionError(13, "Permission denied", str(path))
        return original(path, data, encoding=encoding, **kwargs)

    monkeypatch.setattr(Path, "write_text", deny)
    settings._fields["strict_offline"].setChecked(False)
    settings.save()

    after = cfg_path.read_bytes()
    assert after == before, "config changed despite the write failing"
    import tomllib

    tomllib.loads(after.decode("utf-8"))  # still valid TOML
    assert any("Save failed" in str(a) for a in settings._dialogs)


def test_failed_list_file_write_leaves_no_dangling_reference(settings, tmp_path):
    from type_as_you_speak import config

    # Make the list file's parent a regular file, so it can never be written.
    blocker = tmp_path / "block"
    blocker.write_text("i am a file, not a directory", encoding="utf-8")
    target = blocker / "hotwords.txt"

    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("keepme")
    settings.save()

    cfg = config.load_config()
    ref = str(cfg.get("hotwords_file", "")).strip()
    assert ref != str(target), (
        "config was left pointing at a corrections file that could not be "
        "written — the list would be silently lost"
    )
    assert any("Save failed" in str(a) for a in settings._dialogs)


# ---- B. round-trip guard -----------------------------------------------------


def test_save_then_reload_roundtrips(settings, tmp_path):
    target = tmp_path / "hotwords.txt"
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("round")
    settings._fields["strict_offline"].setChecked(False)
    settings.save()

    settings.reload()
    assert settings._fields["strict_offline"].isChecked() is False
    assert "round" in settings.hw_area.toPlainText()
    assert str(settings._fields["hotwords_file"].text()).strip() == str(target)


def test_save_writes_the_selected_engine(settings):
    """The engine radios are a first-class saved setting (issue #274 step
    5): picking granite and saving writes engine + granite_model, and a
    reload brings the whole granite state back."""
    settings._eng_btns["granite"].setChecked(True)
    settings.save()
    cfg = _cfg()
    assert cfg["engine"] == "granite"
    assert cfg["granite_model"] == "470m"

    settings._eng_btns["whisper"].setChecked(True)
    settings.reload()
    assert settings._engine_value() == "granite"  # the file wins over the widget
    assert not settings.lang_combo.isEnabled()


def test_granite_repository_survives_unrelated_save(settings):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "granite"\ngranite_model = "example/ctc"\n')
    settings.reload()
    assert settings.granite_size_label.text() == "example/ctc"
    assert settings._selected_download() == ("granite", "example/ctc")
    settings._eng_btns["whisper"].setChecked(True)
    settings.save()
    assert _cfg()["engine"] == "whisper"
    assert _cfg()["granite_model"] == "example/ctc"


def test_browse_cancel_preserves_the_corrections_target(
    settings, monkeypatch, tmp_path
):
    from type_as_you_speak import gui_settings as gs

    target = tmp_path / "chosen.txt"
    choices = iter([(str(target), "Text files (*.txt)"), ("", "")])
    monkeypatch.setattr(gs.QFileDialog, "getOpenFileName", lambda *args: next(choices))
    for _ in range(2):
        settings._browse_file("hotwords_file", "Choose file")
        assert settings._fields["hotwords_file"].text() == str(target)


def test_open_editor_expands_home_and_reports_missing_files(
    settings, monkeypatch, tmp_path
):
    from type_as_you_speak import gui_settings as gs

    monkeypatch.setenv("HOME", str(tmp_path))
    opened = []
    monkeypatch.setattr(
        gs.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    settings._open_config_file()
    assert not opened
    assert "No such file" in settings._dialogs[-1][-1]

    target = tmp_path / "list with spaces.txt"
    target.touch()
    settings._open_file("~/list with spaces.txt")
    assert opened == [str(target)]
    assert len(settings._dialogs) == 1


def test_save_preserves_unreadable_corrections(settings, monkeypatch, tmp_path):
    from pathlib import Path
    from type_as_you_speak import config

    target = tmp_path / "existing.txt"
    target.write_bytes(b"# header\nalpha\n")
    settings._fields["hallucination_tails_file"].setText(str(target))
    settings.tails_area.setPlainText("beta")
    read = Path.read_text

    def deny(path, *args, **kwargs):
        if path == target:
            raise PermissionError("Access denied")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", deny)
    settings.save()
    assert target.read_bytes() == b"# header\nalpha\n"
    assert not config.user_config_path().exists()
    assert not (config.user_config_path().parent / "hotwords.txt").exists()
    assert settings._dialogs[-1][1] == "Save failed"


def test_custom_whisper_model_survives_language_change_and_save(settings):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('model_name = "example/custom"\n', encoding="utf-8")
    settings.reload()
    settings.lang_combo.setEditText("fr")
    assert "example/custom" in settings.model_label.text()
    settings.save()
    assert _cfg()["model_name"] == "example/custom"
    assert _cfg()["language"] == "fr"

    settings.model_slider.setValue(0)
    assert settings._selected_download() == ("whisper", "tiny")


def test_reload_merges_default_and_inline_entries_and_tolerates_missing_file(
    settings, tmp_path
):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'hotwords = "alpha; beta"\n'
        'hallucination_tails = ["gamma"]\n'
        f'hallucination_tails_file = "{tmp_path / "absent.txt"}"\n',
        encoding="utf-8",
    )
    (path.parent / "hotwords.txt").write_text(
        "# header\nALPHA\n\nDelta # comment\n", encoding="utf-8"
    )
    settings.reload()
    assert settings.hw_area.toPlainText() == "alpha\nbeta\nDelta"
    assert settings.tails_area.toPlainText() == "gamma"
    settings.save()
    assert not settings._dialogs
    assert (tmp_path / "absent.txt").read_text(encoding="utf-8") == "gamma\n"


def test_failed_load_requires_revert_before_overwriting_recovered_file(settings):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    original = b"hallucination_tails = []\n"
    path.write_bytes(original)
    target = path.parent / "hallucination-tails.txt"
    target.write_bytes(b"\xff")
    settings.reload()
    target.write_bytes(b"alpha\n")
    settings.save()
    assert settings._dialogs[-1][1] == "Save failed"
    assert target.read_bytes() == b"alpha\n"
    assert not (path.parent / "hotwords.txt").exists()
    assert path.read_bytes() == original

    settings.revert_btn.click()
    assert settings.tails_area.toPlainText() == "alpha"
    settings.save()
    assert path.read_bytes() != original
    assert target.read_bytes() == b"alpha\n"


def test_invalid_home_in_file_field_shows_a_dialog(settings, monkeypatch):
    from pathlib import Path
    from type_as_you_speak import config

    def missing_home(path):
        raise RuntimeError("No home directory")

    monkeypatch.setattr(Path, "expanduser", missing_home)
    settings._fields["hotwords_file"].setText("~/list.txt")
    settings._open_file("~/list.txt")
    assert settings._dialogs[-1][1] == "Open"
    settings.save()
    assert settings._dialogs[-1][1] == "Save failed"
    assert not config.user_config_path().exists()


def test_directory_as_a_corrections_target_is_rejected(settings, tmp_path):
    settings._fields["hotwords_file"].setText(str(tmp_path))
    settings.save()
    assert settings._dialogs[-1][1] == "Save failed"
