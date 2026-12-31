from pathlib import Path

import pytest


@pytest.fixture
def settings(idle_status, monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import gpus, gui

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    # Keep the cleanup row off the machine's real model cache (the same
    # guardrail test_cleanup_settings.py uses): the row's state must come
    # from this test session's temporary directory, never from whatever a
    # real download left in the user's cache. This is also the file copr's
    # %check runs, and its buildroot ships without the download chain.
    from type_as_you_speak import cleanup_model

    monkeypatch.setattr(
        cleanup_model, "cleanup_model_dir", lambda: tmp_path / "cleanup-model"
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


def test_save_creates_an_empty_list_file_prepopulated(settings, tmp_path):
    """#868: the save that would create a missing list file with no content
    (an empty editor, no inline entries) writes the bundled worked sample
    instead of an empty file — the created file teaches the format. The
    starter lines are the file's content afterwards: the editor shows them
    on reload, and saving again is stable."""
    from type_as_you_speak import setup

    target = tmp_path / "lists" / "hotwords.txt"
    settings._fields["hotwords_file"].setText(str(target))
    settings.hw_area.setPlainText("")
    settings.save()
    assert target.is_file(), "the list file was not created"
    sample = setup.bundled_correction_sample("hotwords_file")
    assert target.read_text(encoding="utf-8") == sample
    assert "Linux" in sample, "the sample must carry worked lines, not just the header"

    # The starters are real entries now: reload shows them, a re-save
    # preserves them byte for byte — the round trip is stable.
    settings.reload()
    assert "Linux" in settings.hw_area.toPlainText()
    settings.save()
    assert target.read_text(encoding="utf-8") == sample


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


def _fail_sync(monkeypatch, *paths):
    """Inject one late write failure per destination, after bytes have changed."""
    import os

    sync = os.fsync
    pending = list(paths)

    def fail(fd):
        if (
            pending
            and pending[0].exists()
            and os.path.samestat(pending[0].stat(), os.fstat(fd))
        ):
            pending.pop(0)
            raise OSError("Simulated write failure")
        sync(fd)

    monkeypatch.setattr(os, "fsync", fail)
    return pending


@pytest.mark.parametrize(
    "failed", ["hotwords.txt", "hallucination-tails.txt", "config.toml"]
)
@pytest.mark.parametrize("existing", [True, False])
def test_late_write_error_restores_originals_or_removes_new_files(
    settings, monkeypatch, failed, existing
):
    from type_as_you_speak import config

    path = config.user_config_path()
    root = path.parent
    root.mkdir(parents=True, exist_ok=True)
    original = {}
    if existing:
        original = {
            root / "hotwords.txt": b"# header\r\nalpha\r\n",
            root / "hallucination-tails.txt": b"beta\n",
            path: b"strict_offline = true\n",
        }
        for target, content in original.items():
            target.write_bytes(content)
    settings.hw_area.setPlainText("longer synthetic entry")
    settings.tails_area.setPlainText("x")
    settings._fields["strict_offline"].setChecked(False)
    pending = _fail_sync(monkeypatch, root / failed)
    settings.save()
    assert not pending
    assert {p: p.read_bytes() for p in root.iterdir()} == original
    assert not settings._launched
    assert settings._dialogs[-1][1] == "Save failed"
    assert "No changes saved" in settings._dialogs[-1][-1]

    settings.save()
    assert _cfg()["strict_offline"] is False
    # #1061: this unrelated save leaves the tray where it was, so nothing
    # launches — the tray is applied only when its checkbox moves (the
    # every-save re-apply that used to launch here is gone; the silence is
    # pinned in test_gui_settings.py).
    assert not list(root.glob("*.bak"))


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


def test_cleanup_lists_roundtrip_inline(settings):
    """Fillers split like hotwords (comma/semicolon free list); rules are
    one per line — a comma inside a rule phrase is content, not a separator
    (#454). With no file target the lists live inline in config.toml."""
    settings._fields["cleanup_fillers_file"].setText("")
    settings._fields["cleanup_rules_file"].setText("")
    settings._fields["cleanup_text"].setChecked(True)
    settings.fillers_area.setPlainText("euh, bah\nhmm")
    settings.rules_area.setPlainText("drop-after: note, the real\nkeep-after: oops")
    settings.save()
    cfg = _cfg()
    assert cfg["cleanup_text"] is True
    assert cfg["cleanup_fillers"] == ["euh", "bah", "hmm"]
    assert cfg["cleanup_rules"] == ["drop-after: note, the real", "keep-after: oops"]

    settings.reload()
    assert settings._fields["cleanup_text"].isChecked() is True
    assert settings.fillers_area.toPlainText() == "euh\nbah\nhmm"
    assert settings.rules_area.toPlainText() == (
        "drop-after: note, the real\nkeep-after: oops"
    )


def test_cleanup_file_targets_write_files_and_clear_inline(settings, tmp_path):
    fillers_target = tmp_path / "fillers.txt"
    rules_target = tmp_path / "rules.txt"
    settings._fields["cleanup_fillers_file"].setText(str(fillers_target))
    settings._fields["cleanup_rules_file"].setText(str(rules_target))
    settings.fillers_area.setPlainText("euh")
    settings.rules_area.setPlainText("drop-after: the bold")
    settings.save()

    assert fillers_target.read_text(encoding="utf-8") == "euh\n"
    assert rules_target.read_text(encoding="utf-8") == "drop-after: the bold\n"
    cfg = _cfg()
    assert cfg["cleanup_fillers"] == []
    assert cfg["cleanup_rules"] == []
    assert str(cfg["cleanup_fillers_file"]).strip() == str(fillers_target)
    assert str(cfg["cleanup_rules_file"]).strip() == str(rules_target)

    settings.reload()
    assert settings.fillers_area.toPlainText() == "euh"
    assert settings.rules_area.toPlainText() == "drop-after: the bold"


def test_voice_commands_toggle_and_file_roundtrip(settings):
    """The matcher toggle and the commands-file path survive a save/reload
    cycle (#430). There is no inline list area — user commands live in the
    file only, the built-in vocabulary is code."""
    settings._fields["voice_commands"].setChecked(False)
    settings._fields["voice_commands_file"].setText("")
    settings.save()
    cfg = _cfg()
    assert cfg["voice_commands"] is False
    assert cfg["voice_commands_file"] == ""

    settings.reload()
    assert settings._fields["voice_commands"].isChecked() is False
    # An empty path re-fills with the natural home (the reload convention
    # for file rows), never an empty box.
    assert settings._fields["voice_commands_file"].text().endswith("voice-commands.txt")

    # The opt-in state: on, with the natural file home pre-filled.
    settings._fields["voice_commands"].setChecked(True)
    settings.save()
    settings.reload()
    assert settings._fields["voice_commands"].isChecked() is True
    assert settings._fields["voice_commands_file"].text().endswith("voice-commands.txt")


def test_save_creates_the_voice_commands_file(settings):
    """Saving with the path the field shows creates the file (#719): the
    commands row has no editor, but the save contract covers it like the
    five list files — _default_file_for promises "saving with it creates
    the file". An existing file is the source of truth for its content,
    so a later save must not touch it. #868: the created file carries the
    worked sample — the row has no editor, so the sample is the whole
    file and never empty."""
    from type_as_you_speak import setup

    field = settings._fields["voice_commands_file"]
    target = Path(field.text().strip()).expanduser()
    assert target.name == "voice-commands.txt"
    assert not target.exists()

    settings.save()
    assert target.is_file(), "the commands file was not created on save"
    assert target.read_text(encoding="utf-8") == setup.bundled_correction_sample(
        "voice_commands_file"
    )
    assert "insert newline => shift+enter" in target.read_text(encoding="utf-8")
    cfg = _cfg()
    assert str(cfg["voice_commands_file"]).strip() == str(target)

    # The file holds the user's commands; saving settings must never
    # truncate or rewrite it. CRLF on purpose: a text round-trip would
    # translate the line endings, so byte-exactness is the real contract.
    target.write_bytes(b"save document => ctrl+s\r\n")
    settings.save()
    assert target.read_bytes() == b"save document => ctrl+s\r\n"


def test_save_with_empty_commands_path_creates_no_file(settings):
    """An empty path means "no file" (#719): nothing is created, and the
    config keeps the empty value."""
    from type_as_you_speak.config import user_config_path

    settings._fields["voice_commands_file"].setText("")
    settings.save()
    cfg = _cfg()
    assert cfg["voice_commands_file"] == ""
    natural = user_config_path().parent / "voice-commands.txt"
    assert not natural.exists(), "an empty path must not create the file"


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


def test_save_writes_the_parakeet_engine(settings):
    """The #288 twin: picking parakeet and saving writes engine +
    parakeet_model, and a reload brings the whole parakeet state back."""
    settings._eng_btns["parakeet"].setChecked(True)
    settings.save()
    cfg = _cfg()
    assert cfg["engine"] == "parakeet"
    assert cfg["parakeet_model"] == "0.6b-v3"

    settings._eng_btns["whisper"].setChecked(True)
    settings.reload()
    assert settings._engine_value() == "parakeet"  # the file wins over the widget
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


def test_parakeet_repository_survives_unrelated_save(settings):
    """The granite repository twin (#288): a full owner/repo id in the
    config shows on the size row and survives an unrelated save."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "parakeet"\nparakeet_model = "example/tdt"\n')
    settings.reload()
    assert settings.parakeet_size_label.text() == "example/tdt"
    assert settings._selected_download() == ("parakeet", "example/tdt")
    settings._eng_btns["whisper"].setChecked(True)
    settings.save()
    assert _cfg()["engine"] == "whisper"
    assert _cfg()["parakeet_model"] == "example/tdt"


def test_save_writes_the_cohere_engine(settings):
    """The #690 twin: picking cohere and saving writes engine +
    cohere_model, and a reload brings the whole cohere state back."""
    settings._eng_btns["cohere"].setChecked(True)
    settings.save()
    cfg = _cfg()
    assert cfg["engine"] == "cohere"
    assert cfg["cohere_model"] == "2.0-nano"

    settings._eng_btns["whisper"].setChecked(True)
    settings.reload()
    assert settings._engine_value() == "cohere"  # the file wins over the widget
    # The language row is cohere's matrix now: live, auto-detect by
    # default, one item per code the model accepts plus auto.
    assert settings.lang_combo.isEnabled()
    assert settings.lang_combo.count() == 15
    assert settings._selected_lang() == "auto"


# ---- cadence stays floating until the user chooses it (#874) --------------------


def test_save_does_not_flatten_a_floating_cadence_default(settings):
    """#874: with no explicit key the cadence spin floats with the engine
    default (#752); saving must not flatten that default into a permanent
    choice — user_set_keys' contract: a default is never a choice. A fresh
    file's seeded sample carries the key too, and the skip drops it there
    as well, so a product-created file never invents a choice."""
    from type_as_you_speak import config

    settings._eng_btns["cohere"].setChecked(True)
    settings.save()
    assert "transcribe_every_s" not in config.user_set_keys()
    # the float survives a later engine switch
    settings._eng_btns["whisper"].setChecked(True)
    spin = settings._fields["transcribe_every_s"]
    assert spin.value() == config.DEFAULTS["transcribe_every_s"]


def test_save_with_a_minimal_file_does_not_invent_a_cadence_choice(settings):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\n', encoding="utf-8")
    settings.reload()
    settings.save()
    assert "transcribe_every_s" not in config.user_set_keys()


def test_save_keeps_an_explicit_cadence_choice(settings):
    # An explicit key is the user's choice: the spin never moved with the
    # engine, and saving stores it unchanged.
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("transcribe_every_s = 0.8\n", encoding="utf-8")
    settings.reload()
    spin = settings._fields["transcribe_every_s"]
    assert spin.value() == 0.8
    settings.save()
    assert config.load_config()["transcribe_every_s"] == 0.8


def test_save_records_a_user_edited_cadence(settings):
    # No explicit key; the user moves the spin to a value distinct from
    # the engine default — that edit is a choice and saves as one.
    from type_as_you_speak import config

    settings._eng_btns["cohere"].setChecked(True)
    spin = settings._fields["transcribe_every_s"]
    assert spin.value() == 1.2  # floating on cohere's bundle
    spin.setValue(2.0)
    settings.save()
    assert config.load_config()["transcribe_every_s"] == 2.0
    assert "transcribe_every_s" in config.user_set_keys()


def test_save_does_not_write_back_a_clamped_spinner(settings):
    """#1080: cpu_threads = 80 sits outside the 1-32 range; the spinner
    clamps the DISPLAY to 32. Saving must not write that clamped 32 back
    over the user's 80 — the callout (test_gui_settings) is the signal, and
    the user's value survives the save untouched."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cpu_threads = 80\n", encoding="utf-8")
    settings.reload()
    assert settings._fields["cpu_threads"].value() == 32  # the clamped display
    settings.save()
    assert config.load_config()["cpu_threads"] == 80  # the user's value survives


def test_save_records_a_user_fixed_spinner(settings):
    """#1080: once the user moves the clamped spinner to a representable
    value, that edit is a choice and saves as one (the skip lifts)."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cpu_threads = 80\n", encoding="utf-8")
    settings.reload()
    settings._fields["cpu_threads"].setValue(8)  # the user's fix
    settings.save()
    assert config.load_config()["cpu_threads"] == 8


def test_save_does_not_write_back_an_unknown_cohere_model(settings):
    """#1083 QA walk #3: cohere_model = "2.0-nsano" falls the slider back to
    the first notch; saving must not write that notch back over the user's
    value — the callout (test_gui_settings) is the signal, and the picker
    family joins the write-back skip the spinner and the combo already
    carried."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\ncohere_model = "2.0-nsano"\n', encoding="utf-8")
    settings.reload()
    assert settings._fields["cohere_model"].value() == 0  # the fallback display
    settings.save()
    assert config.load_config()["cohere_model"] == "2.0-nsano"  # survives


def test_save_records_a_user_fixed_cohere_model(settings):
    """#1083 QA walk #3: moving the fallback slider is a real edit — the
    user's choice saves as one (the skip lifts), the slider's own path."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\ncohere_model = "2.0-nsano"\n', encoding="utf-8")
    settings.reload()
    settings._fields["cohere_model"].setValue(1)  # the user's fix
    settings.save()
    assert config.load_config()["cohere_model"] == "2.0"


def test_save_does_not_write_back_an_unknown_appearance(settings):
    """#1080: appearance = "ayu-lightd" falls back to Dictation Default;
    saving must not write the default back over the user's value."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('appearance = "ayu-lightd"\n', encoding="utf-8")
    settings.reload()
    settings.save()
    assert config.load_config()["appearance"] == "ayu-lightd"  # survives


def test_save_records_a_user_picked_theme(settings):
    """#1080: a theme the user picks from the combo is a choice and saves."""
    from type_as_you_speak import config, gui_wave

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('appearance = "ayu-lightd"\n', encoding="utf-8")
    settings.reload()
    combo = settings._fields["appearance"]
    try:
        combo.setCurrentIndex(combo.findData("dracula"))
        settings.save()
        assert config.load_config()["appearance"] == "dracula"
    finally:
        # The pick applied the theme in-process (#830): leave no cache
        # behind for other tests (the suite's convention).
        gui_wave.set_appearance(None)


def test_cohere_repository_survives_unrelated_save(settings):
    """The granite/parakeet repository twin (#690): a full owner/repo id
    in the config stays the selection (the slider carries the whisper
    slider's custom-value note) and survives an unrelated save."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\ncohere_model = "example/asr"\n')
    settings.reload()
    assert settings._cohere_selected() == "example/asr"
    assert settings._selected_download() == ("cohere", "example/asr")
    settings._eng_btns["whisper"].setChecked(True)
    settings.save()
    assert _cfg()["engine"] == "whisper"
    assert _cfg()["cohere_model"] == "example/asr"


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

    settings.reload()  # #1026: Revert left the row — the method stays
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


def test_rollback_failure_preserves_only_the_required_private_backup(
    settings, monkeypatch
):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    first = path.parent / "hotwords.txt"
    second = path.parent / "hallucination-tails.txt"
    first.write_bytes(b"alpha\n")
    second.write_bytes(b"beta\n")
    settings.hw_area.setPlainText("changed")
    settings.tails_area.setPlainText("changed")
    pending = _fail_sync(monkeypatch, second, second)
    settings.save()
    assert not pending
    assert first.read_bytes() == b"alpha\n"
    assert not path.exists()
    (backup,) = path.parent.glob("*.bak")
    assert backup.read_bytes() == b"beta\n"
    assert backup.stat().st_mode & 0o777 == 0o600
    dialog = settings._dialogs[-1][-1]
    assert "Could not restore" in dialog
    assert str(backup) in dialog
    assert "beta" not in dialog
    assert not settings._launched


def test_save_preserves_links_modes_and_creates_private_files(settings, tmp_path):
    from type_as_you_speak import config

    target = tmp_path / "target.txt"
    target.write_bytes(b"old\n")
    target.chmod(0o640)
    alias = tmp_path / "other.txt"
    alias.hardlink_to(target)
    link = tmp_path / "linked.txt"
    link.symlink_to(target.name)
    settings._fields["hotwords_file"].setText(str(link))
    settings.hw_area.setPlainText("alpha")
    settings.save()
    assert link.is_symlink()
    assert target.samefile(alias)
    assert alias.read_bytes() == b"alpha\n"
    assert target.stat().st_mode & 0o777 == 0o640
    path = config.user_config_path()
    assert path.stat().st_mode & 0o777 == 0o600
    assert (path.parent / "hallucination-tails.txt").stat().st_mode & 0o777 == 0o600
    assert not list(path.parent.glob("*.bak"))


def test_invalid_config_is_backed_up_and_the_save_completes(settings):
    """#1072: an unparseable config.toml no longer dead-ends the save —
    the file is backed up byte-identical under the .bak- naming, the
    save completes over it (the sample seed + the widgets' values, the
    inline corrections list included), and nothing modals. #896's
    never-overwrite failsafe is superseded by back-up-then-write, the
    maintainer's call; the dialog it pinned is gone — the callout names
    the problems (pinned in test_gui_settings.py)."""
    import tomllib

    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"broken = [\n")
    # Keep the list inline: reload resolves the path field to the default
    # file home, and a file target would move the content out of the
    # config — this pin is about the config file.
    settings._fields["hotwords_file"].setText("")
    settings.hw_area.setPlainText("alpha")

    settings.save()
    assert not settings._dialogs, "the parse path never modals"
    # The broken file is backed up byte-identical...
    backups = sorted(path.parent.glob("config.toml.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == b"broken = [\n"
    # ...and the save completed: the file parses, carrying the widgets'
    # values — the inline corrections list included.
    written = path.read_text(encoding="utf-8")
    cfg = tomllib.loads(written)
    assert "alpha" in cfg["hotwords"]
    assert not settings._launched


def test_same_destination_through_links_rejected_before_save(settings, tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    first.write_bytes(b"original\n")
    second.hardlink_to(first)
    settings._fields["hotwords_file"].setText(str(first))
    settings._fields["hallucination_tails_file"].setText(str(second))
    settings.hw_area.setPlainText("alpha")
    settings.tails_area.setPlainText("beta")
    settings.save()
    assert first.read_bytes() == b"original\n"
    assert settings._dialogs[-1][1] == "Save failed"
    assert not settings._launched


def test_missing_parent_cannot_redirect_save_to_an_unread_file(settings, tmp_path):
    target = tmp_path / "existing.txt"
    target.write_bytes(b"# header\noriginal\n")
    settings._fields["hotwords_file"].setText(
        str(tmp_path / "missing" / ".." / target.name)
    )
    settings.hw_area.setPlainText("changed")
    settings.save()
    assert target.read_bytes() == b"# header\noriginal\n"
    assert settings._dialogs[-1][1] == "Save failed"


@pytest.mark.parametrize("fail_save", [False, True])
def test_leftover_backups_are_reported_even_after_rollback(
    settings, monkeypatch, fail_save
):
    from pathlib import Path
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    original = path.parent / "hotwords.txt"
    original.write_bytes(b"alpha\n")
    settings.hw_area.setPlainText("changed")
    if fail_save:
        _fail_sync(monkeypatch, original)
    unlink = Path.unlink

    def deny_backup_cleanup(file, **kwargs):
        if file.suffix == ".bak":
            raise PermissionError("Simulated cleanup failure")
        unlink(file, **kwargs)

    monkeypatch.setattr(Path, "unlink", deny_backup_cleanup)
    settings.save()
    (backup,) = path.parent.glob("*.bak")
    assert str(backup) in settings._dialogs[-1][-1]
    assert settings._dialogs[-1][1] == (
        "Save failed" if fail_save else "Settings saved"
    )
    assert original.read_bytes() == (b"alpha\n" if fail_save else b"changed\n")


def test_delayed_close_failure_keeps_a_private_recovery_copy(settings, monkeypatch):
    from type_as_you_speak import config
    import os

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"strict_offline = true\n")
    settings._fields["strict_offline"].setChecked(False)
    fdopen = os.fdopen

    def delayed_error(fd, *args, **kwargs):
        stream = fdopen(fd, *args, **kwargs)
        if os.path.samestat(path.stat(), os.fstat(fd)):
            close = stream.close

            def fail():
                close()
                raise OSError("Simulated close failure")

            stream.close = fail
        return stream

    monkeypatch.setattr(os, "fdopen", delayed_error)
    settings.save()
    (backup,) = path.parent.glob("*.bak")
    assert backup.read_bytes() == b"strict_offline = true\n"
    assert str(backup) in settings._dialogs[-1][-1]
    assert "verify" in settings._dialogs[-1][-1].lower()


def test_backup_failure_before_first_write_leaves_originals_untouched(
    settings, monkeypatch
):
    import os
    from type_as_you_speak import config

    root = config.user_config_path().parent
    root.mkdir(parents=True, exist_ok=True)
    original = root / "hotwords.txt"
    original.write_bytes(b"alpha\n")
    settings.hw_area.setPlainText("beta")

    def no_space(fd):
        raise OSError("No space left")

    monkeypatch.setattr(os, "fsync", no_space)
    settings.save()
    assert list(root.iterdir()) == [original]
    assert original.read_bytes() == b"alpha\n"
    assert "No changes saved" in settings._dialogs[-1][-1]
    assert not settings._launched


def test_recovery_never_unlinks_a_replaced_new_file(settings, monkeypatch):
    import os
    from type_as_you_speak import config

    root = config.user_config_path().parent
    first = root / "hotwords.txt"
    replacement = root / "other.txt"

    def replace_during_save(fd):
        replacement.write_bytes(b"independent\n")
        replacement.replace(first)
        raise OSError("Simulated write failure")

    monkeypatch.setattr(os, "fsync", replace_during_save)
    settings.save()
    assert list(root.iterdir()) == [first]
    assert first.read_bytes() == b"independent\n"
    assert str(first) in settings._dialogs[-1][-1]
    assert not settings._launched


def test_a_first_save_seeds_the_commented_sample(settings):
    # #807: the save path seeded the generated all-keys text (one header
    # comment, no explanations) while the reset button and `tays setup`
    # write the bundled commented sample — two GUI seeding paths, two
    # different files. All seeding surfaces share one owner now
    # (setup.bundled_sample_text), so a first save carries the comments
    # the user reads the config by.
    from type_as_you_speak import config

    path = config.user_config_path()
    assert not path.is_file()
    settings.save()
    text = path.read_text(encoding="utf-8")
    comments = [ln for ln in text.splitlines() if ln.lstrip().startswith("#")]
    assert len(comments) > 1, (
        f"a first save wrote the commentless generated text "
        f"({len(comments)} comment line(s)); the bundled sample has 258"
    )
    # The bundle's own guidance survives the tomlkit round-trip.
    assert any("Copy this file to" in ln for ln in comments), comments[:5]


def test_the_seeding_decision_has_one_owner():
    # #807: "bundled sample, else generated text" was written out twice
    # outside its owner; the fallback expression lives in
    # setup.bundled_sample_text() alone.
    import re
    from pathlib import Path

    import type_as_you_speak

    pkg = Path(type_as_you_speak.__file__).parent
    pattern = '_bundled_sample("default.toml") or'
    offenders = [
        p.name
        for p in sorted(pkg.glob("*.py"))
        if p.name != "setup.py"
        and re.search(re.escape(pattern), p.read_text(encoding="utf-8"))
    ]
    assert not offenders, f"the seeding fallback left setup.py: {offenders}"
