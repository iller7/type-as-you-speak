"""#1026: settings auto-save — changes persist on their own, state visible.

The bottom row's Save/Revert buttons are gone: a field edit settles
(debounced), validates, and writes without a click, while a label beside
the row's buttons shows the state — "All changes saved" / "Unsaved
changes" / "Not saved". An external edit to the config file reloads when
nothing is pending and asks keep-mine-vs-reload when something is; the
window's own writes never trigger that question.
"""

import re
import time
from pathlib import Path

import pytest

from gui_support import wait_until


@pytest.fixture
def settings(idle_status, monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    # The state dir stays in this session's tmp dir too: the own-write
    # record (#1069) lives there, and no test may write the real one.
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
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
    # Keep the cleanup row off the machine's real model cache (the guardrail
    # test_gui_save.py's fixture uses): this session's tmp dir only.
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
    # The conflict question (#1026): recorded, and answered from a queue —
    # each test decides keep-mine vs reload; an empty queue answers
    # NoButton (a closed dialog), which the handler must treat safely.
    answers = []

    def question(*args):
        dialogs.append(("question",) + args)
        from PySide6.QtWidgets import QMessageBox

        return answers.pop(0) if answers else QMessageBox.StandardButton.NoButton

    monkeypatch.setattr(gui.QMessageBox, "question", question)
    # #1072: the parse path no longer modals at all — a broken file is
    # backed up and written over, and the callout names the problems.
    # The conflict question above stays the only modal the auto-save
    # path can raise, and it is recorded.
    # Save applies the tray checkbox immediately (issue #207): record
    # instead of spawning a real tray process in the test environment.
    launched = []
    monkeypatch.setattr(
        gui.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )
    window = gui.SettingsWindow()
    window._dialogs = dialogs
    window._answers = answers
    window._launched = launched
    yield window
    window._autosave_timer.stop()
    destroy_window(window)
    assert application is not None


def _cfg_path() -> Path:
    from type_as_you_speak import config

    return config.user_config_path()


def _file_value(key):
    from type_as_you_speak import config

    return config.load_config().get(key)


def _spin_field(settings):
    """A plain integer spin field to drive — the cadence spin floats with
    the engine default (#874), so it is never the driver. It must also
    have headroom for the test's +5: a spin whose maximum clamps the
    value (no_repeat_ngram_size tops out early) would make the file and
    the widget disagree and the wait would never settle."""
    from PySide6.QtWidgets import QSpinBox

    candidates = [
        (key, widget)
        for key, widget in settings._fields.items()
        if isinstance(widget, QSpinBox)
        and key != "transcribe_every_s"
        and widget.maximum() >= widget.value() + 5
    ]
    for key, widget in candidates:
        if key == "cpu_threads":
            return key, widget
    if candidates:
        return candidates[0]
    raise AssertionError("no spin field with headroom to drive")


def _rewritten_key(key: str, value: int, text: str) -> str:
    """The config text with one integer key's value swapped. The
    replacement keeps the key and its separator (referencing only the
    separator group would drop the key itself — the line would become a
    bare " = 7" and the file unparseable)."""
    rewritten = re.sub(
        rf"(?m)^{re.escape(key)}(\s*=\s*)\d+",
        lambda m: f"{key}{m.group(1)}{value}",
        text,
    )
    assert rewritten != text, f"{key} is not an integer line in the file"
    return rewritten


def _rewrite_key_in_file(key: str, value: int) -> None:
    """An external edit of one integer key in the saved config file."""
    path = _cfg_path()
    path.write_text(
        _rewritten_key(key, value, path.read_text(encoding="utf-8")),
        encoding="utf-8",
    )


def test_the_row_has_no_save_or_revert_button(settings):
    """#1026: the bottom row unbusies — auto-save replaces Save, and
    Revert's job (restoring the disk state) belongs to the file watcher
    and Reset now. What stays: the state label, Reset, Open config file."""
    assert not hasattr(settings, "save_btn")
    assert not hasattr(settings, "revert_btn")
    assert hasattr(settings, "reset_btn")
    assert hasattr(settings, "open_btn")
    assert settings.save_state_text() == "All changes saved"


def test_editing_a_field_saves_on_its_own(settings):
    """A field edit persists without a Save click: the debounce settles,
    the validated write lands, and the label says so."""
    key, spin = _spin_field(settings)
    new_value = spin.value() + 1
    spin.setValue(new_value)
    wait_until(lambda: _file_value(key) == new_value)
    assert settings.save_state_text() == "All changes saved"


def test_toggling_back_before_the_settle_writes_nothing(settings):
    """The debounce coalesces: an edit that returns to its saved value
    before the timer fires writes nothing, and the label comes home."""
    from PySide6.QtWidgets import QApplication

    key, spin = _spin_field(settings)
    original = spin.value()
    spin.setValue(original + 1)
    assert settings.save_state_text() == "Unsaved changes"
    spin.setValue(original)  # back before the settle
    wait_until(lambda: not settings._autosave_timer.isActive())
    QApplication.processEvents()
    assert not _cfg_path().is_file(), "a net-zero edit must not write"
    assert settings.save_state_text() == "All changes saved"


def test_an_unreadable_corrections_file_gates_the_auto_save(settings, tmp_path):
    """#1026: the auto-save path validates before it writes — a
    corrections file the fields point at that cannot be read gates the
    write: the label says Not saved, the file stays untouched, and no
    modal fires on the auto-save path (an explicit save() still does).
    The check is fresh on every settle, never latched: fixing the path
    un-gates the next change — there is no Revert button to press."""
    from type_as_you_speak import gui_settings

    spec = next(
        s
        for s in gui_settings._CORRECTIONS
        if s.area is not None and s.key in settings._fields
    )
    # Point the corrections file field at a directory: reading it fails.
    original_path = settings._fields[spec.key].text()
    settings._fields[spec.key].setText(str(tmp_path))
    modals_before = sum(1 for d in settings._dialogs if d[0] in ("critical", "warning"))
    key, spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Not saved")
    assert not _cfg_path().is_file(), "the gated auto-save must not write"
    assert settings._corrections_error, "the gate must carry the reason"
    assert "Revert" not in settings._corrections_error, (
        "the message must not point at the button that left the row"
    )
    modals_after = sum(1 for d in settings._dialogs if d[0] in ("critical", "warning"))
    assert modals_after == modals_before, (
        "the auto-save path labels the failure; it never modals"
    )
    # Fix the path: the next settle reads it, clears the gate and writes.
    settings._fields[spec.key].setText(original_path)
    spin.setValue(spin.value() + 2)
    wait_until(
        lambda: (
            settings.save_state_text() == "All changes saved" and _cfg_path().is_file()
        )
    )
    assert not settings._corrections_error


def test_an_external_change_reloads_when_nothing_is_pending(settings):
    """A config.toml edited outside the window reloads into the widgets
    when no edit is pending — the watcher's silent path."""
    settings.save()  # seed the file
    key, spin = _spin_field(settings)
    new_value = spin.value() + 3
    _rewrite_key_in_file(key, new_value)
    wait_until(lambda: spin.value() == new_value)
    assert settings.save_state_text() == "All changes saved"


def test_an_external_change_with_pending_edits_asks_and_keep_mine_wins(settings):
    """An external edit while one is pending is a genuine conflict — the
    window asks, and "keep mine" flushes the pending write: the user's
    direct action wins."""
    from PySide6.QtWidgets import QMessageBox

    key, spin = _spin_field(settings)
    settings.save()  # seed the file
    original = spin.value()
    pending = original + 1
    external = original + 5
    spin.setValue(pending)  # pending: the debounce is running
    _rewrite_key_in_file(key, external)
    settings._answers.append(QMessageBox.StandardButton.Yes)  # keep mine
    wait_until(lambda: any(d[0] == "question" for d in settings._dialogs))
    question = next(d for d in settings._dialogs if d[0] == "question")
    assert "Config changed on disk" in str(question[2])
    wait_until(lambda: _file_value(key) == pending)
    assert settings.save_state_text() == "All changes saved"


def test_an_external_change_with_pending_edits_reloads_when_chosen(settings):
    """The "reload" answer discards the pending edit and shows the file's
    state — both outcomes are the user's choice, never silent."""
    from PySide6.QtWidgets import QMessageBox

    key, spin = _spin_field(settings)
    settings.save()  # seed the file
    original = spin.value()
    pending = original + 1
    external = original + 5
    spin.setValue(pending)  # pending: the debounce is running
    _rewrite_key_in_file(key, external)
    settings._answers.append(QMessageBox.StandardButton.No)  # reload
    wait_until(lambda: any(d[0] == "question" for d in settings._dialogs))
    wait_until(lambda: spin.value() == external)
    assert _file_value(key) == external
    assert settings.save_state_text() == "All changes saved"


def test_the_window_s_own_write_never_asks(settings):
    """The watcher's content guard: the window's own save echoing back is
    not an external change — no question, the label stays saved."""
    from PySide6.QtWidgets import QApplication

    key, spin = _spin_field(settings)
    settings.save()  # seed the file (the window's own write)
    new_value = spin.value() + 1
    spin.setValue(new_value)
    wait_until(
        lambda: (
            settings.save_state_text() == "All changes saved"
            and _file_value(key) == new_value
        )
    )
    # Let any watcher echo of the window's own write land.
    deadline = time.monotonic() + 0.5
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert not [d for d in settings._dialogs if d[0] == "question"]


def test_another_app_instance_s_write_never_asks(settings):
    """#1069: the restart-overlap race — an old window's settle lands
    while this window holds a pending edit. The write is the app's own
    (the same save path the CLI and the pill ride), not an external
    change: no question, and the pending edit stays pending — its own
    settle lands next. A real external edit still asks (the tests
    above)."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import settings_store

    key, spin = _spin_field(settings)
    settings.save()  # seed the file (the window's own write)
    original = spin.value()
    spin.setValue(original + 1)  # pending: the debounce is running
    # The other instance settles its own write through the app's own
    # save path — the store sees it; this window's in-memory guard
    # cannot, which is why the record exists.
    path = _cfg_path()
    settings_store.save_settings(
        [
            (
                "config",
                path,
                _rewritten_key(key, original + 5, path.read_text(encoding="utf-8")),
            )
        ],
        path.parent,
    )
    # Let the watcher event and the pending settle land.
    wait_until(lambda: _file_value(key) == original + 1)
    deadline = time.monotonic() + 0.5
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert not [d for d in settings._dialogs if d[0] == "question"], (
        "the app's own write must never read as an external conflict"
    )


def test_quiet_save_skips_the_status_line(settings, monkeypatch):
    """The auto-save path writes silently — the label carries the state;
    an explicit save still says where it wrote."""
    said = []
    monkeypatch.setattr(settings, "_say", lambda text, timeout=0: said.append(text))
    settings.save(quiet=True)
    assert not any("Saved to" in s for s in said)
    settings.save()
    assert any("Saved to" in s for s in said)


def test_recording_a_dictation_combo_saves_on_its_own(settings, monkeypatch):
    """#1026: the recorder is its own widget family, and its record lives
    in monitor.conf rather than config.toml — but a recorded change must
    still settle: the snapshot carries the combo, the save path runs, and
    the record lands without any other edit."""
    from PySide6.QtGui import QKeySequence

    from type_as_you_speak import keybind

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    applied = []
    monkeypatch.setattr(
        keybind,
        "apply_binding",
        lambda combo, de=None, cmd=None: (
            applied.append((combo, de)),
            (True, f"bound {combo}"),
        )[1],
    )
    settings.save()  # seed the config file (the recorder's home is monitor.conf)
    settings._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    wait_until(lambda: applied == [("Ctrl+M", "xfce")])
    assert settings._monitor_settings().value("dictation/key", "", str) == "Ctrl+M"
    assert settings.save_state_text() == "All changes saved"


def test_an_unparseable_file_is_backed_up_and_written_over(settings):
    """#1072: no popup — the auto-save path over an unparseable file
    backs it up once per episode and writes over it (the sample seed +
    the widget values), the file parses after, the state settles, and
    nothing modals. The callout that names the problems is pinned in
    test_gui_settings.py."""
    _cfg_path().parent.mkdir(parents=True, exist_ok=True)
    _cfg_path().write_text("not = = valid toml\n", encoding="utf-8")
    # #1160: the window now watches the config's directory, so the write
    # above is an external change it reloads. Let that settle before the
    # spin edit makes a pending change out of the window — otherwise the
    # reload lands on a pending edit and reads as a #1026 conflict.
    wait_until(lambda: settings._seen_config_content == "not = = valid toml\n")
    key, spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    wait_until(lambda: settings.save_state_text() == "All changes saved")
    assert not [
        d for d in settings._dialogs if d[0] in ("critical", "warning", "question")
    ], "the parse path never modals"
    # The broken file is backed up byte-identical under the .bak- naming.
    backups = sorted(_cfg_path().parent.glob("config.toml.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "not = = valid toml\n"
    # The written file parses and carries the widget's value.
    import tomllib

    with open(_cfg_path(), "rb") as f:
        data = tomllib.load(f)
    assert data[key] == spin.value()


def test_a_second_episode_backs_up_again(settings):
    """#1072: the backup is per episode — the file written over parses,
    so a later breakage is a new episode and backs up again."""
    _cfg_path().parent.mkdir(parents=True, exist_ok=True)
    _cfg_path().write_text("not = = valid toml\n", encoding="utf-8")
    # #1160: let the watcher reload the write before the spin edit makes
    # it a pending change (else the reload reads as a #1026 conflict).
    wait_until(lambda: settings._seen_config_content == "not = = valid toml\n")
    key, spin = _spin_field(settings)
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    wait_until(lambda: settings.save_state_text() == "All changes saved")
    # A fresh breakage: a new episode, a second backup.
    _cfg_path().write_text("also = = broken\n", encoding="utf-8")
    wait_until(lambda: settings._seen_config_content == "also = = broken\n")
    spin.setValue(spin.value() + 1)
    wait_until(lambda: settings.save_state_text() == "Unsaved changes")
    wait_until(lambda: settings.save_state_text() == "All changes saved")
    backups = sorted(_cfg_path().parent.glob("config.toml.bak-*"))
    assert len(backups) == 2
    contents = {p.read_text(encoding="utf-8") for p in backups}
    assert contents == {"not = = valid toml\n", "also = = broken\n"}
