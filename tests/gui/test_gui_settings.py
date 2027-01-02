"""The settings window's composition contracts (issue #222 — flattened tabs).

One implementation of every settings page, two hosts: the standalone window
(``tays gui``) tabs the pages itself (Settings / Corrections / Advanced /
About), the embedded one is a hidden logic owner the monitor composes through
``page()`` / ``actions_widget``. These tests pin that split — and the
``feedback`` routing that keeps every status-line message visible from
either host (the embedded window is never visible, so it has no status bar
of its own to speak through).
"""

import pytest

from gui_support import wait_until
from type_as_you_speak import toolchain


@pytest.fixture
def gui_env(idle_status, monkeypatch, tmp_path):
    """An offscreen QApplication plus the patches a real SettingsWindow needs
    at construction (no GPU probes, no real ``tays`` subprocess)."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    # HOME too: SettingsWindow.save() writes autostart entries through
    # _command, which prefers a stable ~/.local/bin/tays (#565).
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    # The History page (#409) reads its store from the data directory — keep
    # the suite off the developer's real ~/.local/share.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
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
    yield app


@pytest.fixture
def standalone(gui_env, destroy_window):
    from type_as_you_speak import gui_settings

    win = gui_settings.SettingsWindow()
    win._timer.stop()
    yield win
    destroy_window(win)


@pytest.fixture
def embedded(gui_env, destroy_window):
    from type_as_you_speak import gui_settings

    win = gui_settings.SettingsWindow(embedded=True)
    yield win
    destroy_window(win)


def test_every_field_carries_a_help_tip(standalone):
    # Issue #230 (fixing #223): the Help panel is the context-help surface —
    # every field-shaped widget must carry its plain-English explanation (the
    # help stream's text), so no field is ever help-less. The panel is the
    # surface now: the fields no longer double it as a native tooltip.
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QDoubleSpinBox,
        QKeySequenceEdit,
        QLineEdit,
        QPlainTextEdit,
        QRadioButton,
        QSlider,
        QSpinBox,
        QWidget,
    )

    field_types = (
        QCheckBox,
        QRadioButton,
        QComboBox,
        QSpinBox,
        QDoubleSpinBox,
        QLineEdit,
        QKeySequenceEdit,  # the Dictation key recorder (issue #241)
        QPlainTextEdit,
        QSlider,
    )
    missing = []
    for w in standalone.findChildren(QWidget):
        if not isinstance(w, field_types) or standalone._tips.get(w):
            continue
        parent = w.parent()
        if isinstance(parent, field_types) and standalone._tips.get(parent):
            continue  # internal part of a widget that carries its own help
        missing.append(f"{type(w).__name__}({w.objectName()!r})")
    assert not missing, f"fields without help: {missing}"
    # …and the panel is the ONLY surface for it: no duplicate tooltips
    assert all(not w.toolTip() for w in standalone._tips)


def test_pill_checkbox_carries_a_visible_contract_hint(standalone):
    # #925/#1046: "Show the floating dictation pill" is the pill's
    # switch — checked means the pill is up, clearing hides it (the ✕
    # close's "just this time" is the one deliberate exception: checked
    # while snoozed). The label itself is a #660 contract (the pill's
    # close prompt points at the exact string), so the contract becomes
    # visible through a hint line under the checkbox, not a hover and
    # not a reword.
    from PySide6.QtWidgets import QLabel

    hint = standalone.findChild(QLabel, "pill_hint")
    assert hint is not None, "the pill contract must be visible without hovering"
    assert "Checked means the pill is up" in hint.text(), (
        "the hint must state the switch contract"
    )


# ---- the standalone window: one flat strip, the shared action row inside -----


def test_standalone_tabs_the_pages_in_one_flat_strip(standalone):
    assert [standalone.tabs.tabText(i) for i in range(standalone.tabs.count())] == [
        "Model && device",
        "System",
        "Corrections",
        "Typing/Stability",
        "History",
        "About",
    ]


def test_standalone_tabs_are_the_same_widgets_page_returns(standalone):
    for index, key in (
        (0, "model"),
        (1, "system"),
        (2, "corrections"),
        (3, "typing_stability"),
        (4, "history"),
    ):
        assert standalone.tabs.widget(index) is standalone.page(key), (
            "the standalone strip must tab the SAME page widgets page() "
            "hands the monitor — one implementation"
        )


def test_standalone_places_the_action_row_in_its_window(standalone):
    assert standalone.centralWidget().isAncestorOf(standalone.actions_widget), (
        "standalone: the Save row belongs to the window itself"
    )


def test_standalone_tab_strip_wears_the_shared_tokens_and_restyles(standalone):
    """#836: the standalone window's strip is styled from the ONE
    implementation the Monitor's strip calls (gui_wave.style_tab_bar) —
    no second tab-strip look — and the scheme bridge restyles it live.
    The stylesheet at the tab bar stops Qt's app-palette propagation at
    the QTabWidget (the #677/#830 finding), so the restyle also re-wears
    the app palette there, resuming propagation into the pane subtree."""
    from PySide6.QtGui import QColor, QPalette

    from type_as_you_speak import gui_wave

    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("light")
        tokens = ("panel", "muted", "stroke", "face", "ink", "accent")
        light = gui_wave.current_palette()
        style = standalone.tabs.tabBar().styleSheet()
        for token in tokens:
            assert light[token] in style, f"the light {token} is not on the strip"
        gui_wave.set_appearance("dark")
        dark = gui_wave.current_palette()
        style = standalone.tabs.tabBar().styleSheet()
        for token in tokens:
            assert dark[token] in style, f"the dark {token} is not on the strip"
        worn = standalone.tabs.palette().color(QPalette.ColorRole.Window)
        assert worn == QColor(dark["face"]), (
            "the pane subtree must resume palette propagation after the flip"
        )
    finally:
        gui_wave.set_appearance(None)


# ---- the embedded window: a hidden logic owner, no tabs of its own -----------


def test_embedded_window_builds_no_tab_widget_of_its_own(embedded):
    from PySide6.QtWidgets import QTabWidget

    assert embedded.findChildren(QTabWidget) == [], (
        "the embedded window must not build tabs — the host composes its "
        "pages into the window's own strip (no tabs within tabs)"
    )
    assert not hasattr(embedded, "tabs"), (
        "an embedded window has no tab strip — the host owns it"
    )


def test_embedded_pages_and_actions_are_available_for_composition(embedded):
    from PySide6.QtWidgets import QPushButton

    for key in ("model", "system", "corrections", "typing_stability"):
        assert embedded.page(key) is not None
    row = embedded.actions_widget
    texts = [b.text() for b in row.findChildren(QPushButton)]
    assert {"Reset to defaults…", "Open config file"} <= set(texts), (
        "the action row carries the remaining settings actions (#1026: "
        "Save and Revert left the row — auto-save and the config-file "
        "watcher took their jobs)"
    )
    assert not ({"Save", "Revert"} & set(texts)), (
        "#1026: the unbusy row has no Save or Revert"
    )


# ---- status-line routing: feedback when embedded, own bar standalone ---------


def test_embedded_feedback_carries_status_messages(embedded):
    got: list[tuple[str, int]] = []
    embedded.feedback.connect(lambda text, timeout: got.append((text, timeout)))

    embedded.reload()

    assert any("reloaded" in text.lower() for text, _ in got), (
        "the embedded window's status-line messages must travel via feedback "
        "to the host (it is never visible itself)"
    )


def test_standalone_status_messages_stay_in_its_own_status_bar(standalone):
    standalone.reload()
    assert "reloaded" in standalone.statusBar().currentMessage().lower()


# ---- help stream (issue #230): help_tip carries hover/focus help -------------


def test_hover_streams_help_tip_not_the_status_line(embedded):
    """Hover help travels on ``help_tip`` (the monitor's Help panel is the
    listener); the ``feedback`` -> status-bar path is for save/reload/
    download messages only. That replacement is the #223 fix."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    tips: list[tuple[str, str]] = []
    feedback: list[str] = []
    embedded.help_tip.connect(lambda title, tip: tips.append((title, tip)))
    embedded.feedback.connect(lambda text, timeout: feedback.append(text))

    from type_as_you_speak import gui_data

    field = embedded._fields["cpu_threads"]
    QApplication.sendEvent(field, QEvent(QEvent.Type.Enter))

    assert tips == [("CPU threads", gui_data.TIPS["cpu_threads"])]
    assert feedback == [], "hover must not ride the feedback/status-bar path"


def test_every_field_names_itself_for_the_panel_heading(embedded):
    """Every registered field's panel heading names the field — not the
    generic fallback. (The coverage test above: every field carries a tip.)"""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    titles: list[str] = []
    embedded.help_tip.connect(lambda title, tip: titles.append(title))
    for w in embedded._tips:
        QApplication.sendEvent(w, QEvent(QEvent.Type.Enter))

    assert len(titles) == len(embedded._tips)
    assert all(t and t != embedded.tr("Help") for t in titles), titles


def test_hovering_a_form_label_streams_the_field_help(embedded):
    """Issue #244: the label is the natural hover target - hovering it must
    stream the field's help under the label's own heading, not leave the
    panel on the previous field's words."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    tips: list[tuple[str, str]] = []
    embedded.help_tip.connect(lambda title, tip: tips.append((title, tip)))

    spin = embedded._fields["duck_ramp_ms"]
    lay = spin.parentWidget().layout()
    label = lay.labelForField(spin)
    assert label is not None, "the fade-time row must carry its label"
    QApplication.sendEvent(label, QEvent(QEvent.Type.Enter))

    assert tips == [("Fade time (ms)", gui_data.TIPS["duck_ramp_ms"])]

    # Rows whose value column is a nested layout resolve too: the model
    # slider shares its row with the Download button, the radios share the
    # device row (issue #244 follow-up).
    from PySide6.QtWidgets import QLabel

    for text, heading, key in (
        ("Model size:", "Model size", "model_name"),
        ("Device:", "Device", "device"),
    ):
        label = next(lbl for lbl in embedded.findChildren(QLabel) if lbl.text() == text)
        QApplication.sendEvent(label, QEvent(QEvent.Type.Enter))
        assert tips[-1] == (heading, gui_data.TIPS[key]), text


def test_hovering_an_engine_blurb_streams_that_engine_help(embedded):
    """#824 (user report 2026-12-28): the muted blurb riding an engine radio
    ("accuracy · 25 languages") is the row's biggest text target, but it was
    not registered for the hover stream — hovering it left the Help panel on
    the previous field's words. The blurb is part of its engine's field: it
    must stream that engine's help, under the engine's own name."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QLabel

    from type_as_you_speak import gui_data

    tips: list[tuple[str, str]] = []
    embedded.help_tip.connect(lambda title, tip: tips.append((title, tip)))

    for blurb, heading, key in (
        ("default · no extra deps · CPU-friendly", "Whisper", "engine_whisper"),
        ("quiet on silence · 14 languages", "Cohere Transcribe", "engine_cohere"),
        ("accuracy · 7 languages", "Granite Speech", "engine_granite"),
        ("accuracy · 25 languages", "Parakeet", "engine_parakeet"),
    ):
        label = next(
            lbl for lbl in embedded.findChildren(QLabel) if lbl.text() == blurb
        )
        QApplication.sendEvent(label, QEvent(QEvent.Type.Enter))
        assert tips[-1] == (heading, gui_data.TIPS[key]), blurb


# ---- dictation key recorder (issue #241) -----------------------------------------


def test_dictation_key_persists_and_applies(standalone, monkeypatch):
    """The recorder is desktop chrome: the combo persists to monitor.conf
    (never config.toml), a changed combo applies on save - XFCE here, via a
    captured apply_binding - and an unchanged save does nothing. Reload
    restores the recorded combo."""
    from PySide6.QtGui import QKeySequence

    from type_as_you_speak import gui_settings, keybind

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)
    applied = []
    monkeypatch.setattr(
        keybind,
        "apply_binding",
        lambda combo, de=None, cmd=None: (
            applied.append((combo, de)),
            (True, f"bound {combo}"),
        )[1],
    )

    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()

    assert applied == [("Ctrl+M", "xfce")]
    assert "bound Ctrl+M" in standalone.statusBar().currentMessage()
    conf = gui_settings.user_config_path().parent / "monitor.conf"
    assert conf.is_file()
    assert "Ctrl+M" in conf.read_text(encoding="utf-8")
    # an unchanged combo does not re-apply
    standalone.save()
    assert applied == [("Ctrl+M", "xfce")]
    # reload restores the recorded combo into the recorder
    standalone._dictation_edit.setKeySequence(QKeySequence())
    standalone.reload()
    assert standalone._dictation_edit.keySequence().toString() == "Ctrl+M"


def test_dictation_key_refuses_a_bare_key(standalone, monkeypatch):
    """A one-key global binding would fire while typing: the recorder refuses
    a combo without a modifier, persists nothing, and never reaches apply."""
    from PySide6.QtGui import QKeySequence

    from type_as_you_speak import gui_settings, keybind

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    def _no_apply(*args, **kwargs):
        raise AssertionError("a bare key must never reach apply_binding")

    monkeypatch.setattr(keybind, "apply_binding", _no_apply)
    standalone._dictation_edit.setKeySequence(QKeySequence("M"))
    standalone.save()

    assert "modifier" in standalone.statusBar().currentMessage()
    conf = gui_settings.user_config_path().parent / "monitor.conf"
    assert not conf.is_file()


def test_dictation_key_guidance_dialog_for_kde(standalone, monkeypatch):
    """KDE has no app-writable shortcut store: save shows the desktop's own
    steps personalised with the recorded combo (never a real modal box)."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMessageBox

    from unittest.mock import Mock
    from type_as_you_speak import gui_settings, keybind

    clipboard = Mock()
    monkeypatch.setattr(gui_settings.QApplication, "clipboard", lambda: clipboard)
    monkeypatch.setattr(keybind, "_toggle_command", lambda: "tays toggle")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    class RecordingBox(QMessageBox):
        shown = []

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            RecordingBox.shown.append(self)

        def exec(self):
            next(btn for btn in self.buttons() if btn.text() == "Copy command").click()
            return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(gui_settings, "QMessageBox", RecordingBox)
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()

    assert len(RecordingBox.shown) == 1
    text = RecordingBox.shown[0].text()
    assert "Ctrl+M" in text  # the recorded combo, personalised
    assert "toggle" in text  # the resolved command
    assert "**" not in text  # terminal emphasis stripped for the dialog
    clipboard.setText.assert_called_once_with("tays toggle")


def test_dictation_key_records_the_instructed_command_for_kde(standalone, monkeypatch):
    """Issue #566: on a desktop with no app-writable shortcut store, the
    recorder keeps the command the guidance instructs (monitor.conf), so
    `tays doctor` can later detect a binding whose launcher is gone - and
    clearing the combo clears the record with it."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMessageBox, QToolButton

    from type_as_you_speak import gui_settings, keybind

    monkeypatch.setattr(keybind, "_toggle_command", lambda: "/opt/tays toggle")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    class QuietBox(QMessageBox):
        def exec(self):  # never block: the test only reads the record
            return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(gui_settings, "QMessageBox", QuietBox)
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()

    conf = gui_settings.user_config_path().parent / "monitor.conf"
    assert conf.is_file()
    assert "instructed=/opt/tays toggle" in conf.read_text(encoding="utf-8")

    # Clearing the combo clears the record too (issue #271's × path).
    standalone._dictation_edit.findChildren(QToolButton)[0].click()
    standalone.save()
    assert "instructed" not in conf.read_text(encoding="utf-8")


def test_app_applied_binding_supersedes_the_instructed_record(standalone, monkeypatch):
    """Issue #566: once the app applies the binding itself (XFCE), the
    instructed record is superseded - removed, not left pointing at a
    command the desktop no longer holds."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMessageBox

    from type_as_you_speak import gui_settings, keybind

    monkeypatch.setattr(keybind, "_toggle_command", lambda: "/opt/tays toggle")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    class QuietBox(QMessageBox):
        def exec(self):
            return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(gui_settings, "QMessageBox", QuietBox)
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()
    conf = gui_settings.user_config_path().parent / "monitor.conf"
    assert "instructed=/opt/tays toggle" in conf.read_text(encoding="utf-8")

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
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+Shift+M"))
    standalone.save()

    assert applied == [("Ctrl+Shift+M", "xfce")]
    text = conf.read_text(encoding="utf-8")
    assert "instructed" not in text
    assert "applied" in text


def test_dictation_key_clear_button_removes_the_record(standalone, monkeypatch):
    """The × inside the recorder is the way to remove a combo (issue #271):
    it names itself for hover discovery, clicking it empties the recorder,
    saving persists the empty record without re-binding, and the record
    stays empty across reload."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QToolButton

    from type_as_you_speak import gui_settings, keybind

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)
    applied = []
    monkeypatch.setattr(
        keybind,
        "apply_binding",
        lambda combo, de=None, cmd=None: (
            applied.append((combo, de)),
            (True, f"bound {combo}"),
        )[1],
    )

    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()
    assert applied == [("Ctrl+M", "xfce")]

    buttons = standalone._dictation_edit.findChildren(QToolButton)
    assert len(buttons) == 1, "Qt's built-in clear button is the only clear path"
    assert buttons[0].toolTip(), "the clear button names itself for discovery"
    buttons[0].click()
    assert standalone._dictation_edit.keySequence().toString() == ""

    standalone.save()
    assert applied == [("Ctrl+M", "xfce")], "clearing never re-binds"
    conf = gui_settings.user_config_path().parent / "monitor.conf"
    assert "Ctrl+M" not in conf.read_text(encoding="utf-8")
    assert "cleared" in standalone.statusBar().currentMessage()
    # the record stays empty across a reload
    standalone.reload()
    assert standalone._dictation_edit.keySequence().toString() == ""


def test_dictation_key_cleared_record_never_reopens_guidance(standalone, monkeypatch):
    """Clearing a saved combo and saving never reopens the guidance dialog
    (issue #271): the cleared branch answers with the status message on
    every desktop — the generic combo example lives in `tays keybind`, not
    in a box personalised around nothing."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMessageBox, QToolButton

    from type_as_you_speak import gui_settings

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    class RecordingBox(QMessageBox):
        shown = []

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            RecordingBox.shown.append(self)

        def exec(self):  # never block: the test reads the box afterwards
            return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(gui_settings, "QMessageBox", RecordingBox)
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone.save()
    assert len(RecordingBox.shown) == 1
    assert "Ctrl+M" in RecordingBox.shown[0].text()

    standalone._dictation_edit.findChildren(QToolButton)[0].click()
    standalone.save()
    assert len(RecordingBox.shown) == 1, "clearing shows the status, not a box"
    assert "cleared" in standalone.statusBar().currentMessage()
    assert standalone._dictation_edit.keySequence().toString() == ""


def test_group_titles_keep_a_literal_ampersand(standalone):
    """Issue #225: a single & in a Qt title is the mnemonic prefix - Qt
    swallows it and underlines the next character, which rendered the
    heading as a stray underline between the words. The stored titles
    escape it as &&, and the Help heading unescapes it back to a plain
    ampersand. The model page's name lives on its tab now (the strip test
    pins it); this checks the group boxes that remain."""
    from PySide6.QtWidgets import QGroupBox, QWidget

    groups = {g.title() for g in standalone.findChildren(QGroupBox)}
    assert "Typing && pacing" in groups, groups
    assert "Model && device" not in groups  # the tab carries it, not a box
    typing = next(
        g for g in standalone.findChildren(QGroupBox) if g.title() == "Typing && pacing"
    )
    # a widget with no form row and no own text: the only path that reads
    # the group-box title as heading text
    throwaway = QWidget(typing)
    assert standalone._title_for(throwaway) == "Typing & pacing"


def test_dictation_recorder_accepts_only_one_stroke(standalone):
    assert standalone._dictation_edit.maximumSequenceLength() == 1


def test_failed_dictation_binding_retries_after_reload(standalone, monkeypatch):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMessageBox
    from type_as_you_speak import keybind

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    calls = []

    def apply(combo, **kwargs):
        calls.append(combo)
        return (len(calls) > 1, "bound" if len(calls) > 1 else "missing tool")

    monkeypatch.setattr(keybind, "apply_binding", apply)
    standalone._dictation_edit.setKeySequence(QKeySequence("Ctrl+M"))
    standalone._apply_dictation_key()
    standalone._load_dictation_key()
    standalone._apply_dictation_key()
    standalone._apply_dictation_key()
    assert calls == ["Ctrl+M", "Ctrl+M"]


def test_loading_multistroke_record_does_not_silently_truncate(standalone):
    settings = standalone._monitor_settings()
    settings.setValue("dictation/key", "Ctrl+M, Alt+N")
    settings.sync()
    standalone._load_dictation_key()
    assert standalone._dictation_edit.keySequence().isEmpty()
    assert "single" in standalone.statusBar().currentMessage().lower()


def test_unchanged_empty_shortcut_does_not_replace_save_feedback(
    standalone, monkeypatch
):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "xfce")
    messages = []
    monkeypatch.setattr(standalone, "_say", lambda *args: messages.append(args))
    standalone._apply_dictation_key()
    assert messages == []


# ---- engine surface (issue #274 step 5): picker, greying, download -----------


def test_engine_defaults_to_whisper_and_shows_its_model_picker(standalone):
    assert standalone._engine_value() == "whisper"
    assert not standalone.model_slider.isHidden()
    assert standalone.granite_size_label.isHidden()
    assert standalone.parakeet_size_label.isHidden()
    assert standalone.cohere_slider.isHidden()
    assert standalone.lang_combo.isEnabled()


def test_engine_surfaces_explain_their_own_words(standalone):
    """Issue #274 step 5, #288, #690: five hover surfaces, five jobs — the
    row label explains what an engine is, each radio explains its own
    engine and the trade-off from that side. No surface may carry another's
    paragraph, and the wire pass must not lend the row label the first
    radio's tip."""
    from type_as_you_speak import gui_data

    tips = (
        gui_data.TIPS["engine"],
        gui_data.TIPS["engine_whisper"],
        gui_data.TIPS["engine_granite"],
        gui_data.TIPS["engine_parakeet"],
        gui_data.TIPS["engine_cohere"],
    )
    assert len(set(tips)) == 5, "the five surfaces must differ"
    generic = [w for w, t in standalone._tips.items() if t == tips[0]]
    assert len(generic) == 1, "the generic engine tip belongs to one surface"
    assert standalone._titles[generic[0]] == "Engine"
    assert standalone._tips[standalone._eng_btns["whisper"]] == tips[1]
    assert standalone._tips[standalone._eng_btns["granite"]] == tips[2]
    assert standalone._tips[standalone._eng_btns["parakeet"]] == tips[3]
    assert standalone._tips[standalone._eng_btns["cohere"]] == tips[4]


def test_engine_list_order_puts_the_default_first_and_cohere_second(standalone):
    """#692 (maintainer's walk, 2026-12-27): the engine list's order is a
    rule, not an accident — the default engine leads and a promoted
    engine sits right behind it. Whisper is the default, so Cohere is
    second; the walk caught Cohere last. Read the radios' visual order
    from the layout, not the build dict's insertion order."""
    btns = standalone._eng_btns
    page = btns["whisper"].parent()

    def flatten(lay):
        out = []
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item.layout() is not None:
                out += flatten(item.layout())
            elif item.widget() is not None:
                out.append(item.widget())
        return out

    order = [name for w in flatten(page.layout()) for name, b in btns.items() if w is b]
    assert order == ["whisper", "cohere", "granite", "parakeet"]


def test_engine_switch_swaps_the_picker_and_greys_whisper_knobs(standalone):
    standalone._eng_btns["granite"].setChecked(True)
    # the model row shows the granite picker…
    assert standalone.granite_size_label.isHidden() is False
    assert standalone.model_slider.isHidden()
    # …and whisper-only knobs grey out (granite handles language itself and
    # has no hotword injection or decode-stability settings)
    for key in (
        "language",
        "cpu_threads",
        "no_repeat_ngram_size",
        "condition_on_previous_text",
    ):
        assert not standalone._fields[key].isEnabled(), key
    assert not standalone.hw_area.isEnabled()
    assert not standalone._fields["hotwords_file"].isEnabled()
    # engine-independent controls stay live
    assert standalone._fields["strict_offline"].isEnabled()
    assert standalone._fields["type_ms"].isEnabled()
    # …and switching back restores everything
    standalone._eng_btns["whisper"].setChecked(True)
    assert not standalone.model_slider.isHidden()
    assert standalone.granite_size_label.isHidden()
    for key in (
        "language",
        "cpu_threads",
        "no_repeat_ngram_size",
        "condition_on_previous_text",
    ):
        assert standalone._fields[key].isEnabled(), key
    assert standalone.hw_area.isEnabled()


def test_engine_switch_to_parakeet_swaps_the_picker_and_greys_whisper_knobs(
    standalone,
):
    """The #288 twin of the granite switch: the model row shows the
    parakeet size text, the slider hides, and the whisper-only knobs
    grey out exactly as under granite (parakeet detects the language
    itself and has no hotword injection or decode-stability settings)."""
    standalone._eng_btns["parakeet"].setChecked(True)
    assert standalone.parakeet_size_label.isHidden() is False
    assert standalone.granite_size_label.isHidden()
    assert standalone.model_slider.isHidden()
    for key in (
        "language",
        "cpu_threads",
        "no_repeat_ngram_size",
        "condition_on_previous_text",
    ):
        assert not standalone._fields[key].isEnabled(), key
    assert not standalone.hw_area.isEnabled()
    # engine-independent controls stay live
    assert standalone._fields["strict_offline"].isEnabled()
    # …and switching back restores everything
    standalone._eng_btns["whisper"].setChecked(True)
    assert not standalone.model_slider.isHidden()
    assert standalone.parakeet_size_label.isHidden()
    assert standalone.cohere_slider.isHidden()
    assert standalone.hw_area.isEnabled()


def test_engine_switch_to_cohere_swaps_the_picker_and_greys_whisper_knobs(
    standalone,
):
    """The #690 twin: the model row shows the cohere slider, the other
    pickers hide, and the whisper-only knobs grey out exactly as under
    granite/parakeet (cohere has no hotword injection or decode-stability
    settings). The language row is the exception: it is cohere's matrix
    now — live, auto-detect by default, one item per accepted code."""
    standalone._eng_btns["cohere"].setChecked(True)
    assert standalone.cohere_slider.isHidden() is False
    assert standalone.granite_size_label.isHidden()
    assert standalone.parakeet_size_label.isHidden()
    assert standalone.model_slider.isHidden()
    for key in (
        "cpu_threads",
        "no_repeat_ngram_size",
        "condition_on_previous_text",
    ):
        assert not standalone._fields[key].isEnabled(), key
    assert standalone.lang_combo.isEnabled()
    assert standalone.lang_combo.count() == 15
    assert standalone._selected_lang() == "auto"
    assert not standalone.hw_area.isEnabled()
    # engine-independent controls stay live
    assert standalone._fields["strict_offline"].isEnabled()
    # …and switching back restores everything
    standalone._eng_btns["whisper"].setChecked(True)
    assert not standalone.model_slider.isHidden()
    assert standalone.cohere_slider.isHidden()
    assert standalone.hw_area.isEnabled()


def test_language_matrix_follows_the_engine(standalone):
    """The language row is each engine's matrix (user walk, 2026-12-27):
    whisper gets every code, cohere only the codes its API accepts plus
    auto-detect, granite/parakeet accept no hint at all and are reduced
    to the single auto-detect row, disabled."""
    from type_as_you_speak import cohere_asr, gui_data

    whisper_items = [
        standalone.lang_combo.itemText(i) for i in range(standalone.lang_combo.count())
    ]
    assert whisper_items == [
        gui_data.lang_item(c, native, flag) for c, native, flag in gui_data.LANGUAGES
    ]
    standalone._eng_btns["cohere"].setChecked(True)
    cohere_items = [
        standalone.lang_combo.itemText(i) for i in range(standalone.lang_combo.count())
    ]
    assert cohere_items == [
        gui_data.lang_item(c, native, flag)
        for c, native, flag in gui_data.lang_entries(cohere_asr.COHERE_LANGUAGES)
    ]
    assert cohere_items[0] == "🌐 Auto-detect"  # auto stays the default row
    for engine in ("granite", "parakeet"):
        standalone._eng_btns[engine].setChecked(True)
        assert not standalone.lang_combo.isEnabled()
        assert standalone.lang_combo.count() == 1
        assert standalone.lang_combo.itemText(0) == "🌐 Auto-detect"


def test_language_choice_is_per_engine(standalone):
    """One engine's choice never leaks into another: the combo is a view
    of the active engine's slot, so whisper's en stays whisper's while
    cohere keeps its own (auto-detect by default)."""
    from type_as_you_speak import gui_data

    fr = gui_data._lang_display("fr")
    standalone._eng_btns["cohere"].setChecked(True)
    standalone.lang_combo.setCurrentText(fr)
    assert standalone._lang_values == {"whisper": "en", "cohere": "fr"}
    standalone._eng_btns["whisper"].setChecked(True)
    assert standalone.lang_combo.currentText() == gui_data._lang_display("en")
    standalone._eng_btns["cohere"].setChecked(True)
    assert standalone.lang_combo.currentText() == fr
    assert standalone._lang_values["whisper"] == "en"


def test_an_invalid_language_rises_no_callout_on_a_dead_control(standalone):
    """#1161: an invalid `language` value under a torch-chain engine must
    not raise a callout the disabled combo cannot fix. The widget pass
    writes the config's language into the combo under whichever engine is
    active; under granite/parakeet that value is not their knob, so the
    store is guarded and the auto-only matrix stands the row down. Under
    whisper the same value is real: the callout rises and the combo is
    operable, so the GUI recovers from its own detected error."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Granite with an invalid language: reload twice — the second reload
    # runs the widget pass with the granite radio already active, the exact
    # state the walkthrough hit. Neither may raise a callout.
    path.write_text('engine = "granite"\nlanguage = "eng"\n', encoding="utf-8")
    standalone.reload()
    standalone.reload()
    assert not standalone.lang_combo.isEnabled()
    assert standalone._problem_callouts.get("language") is None
    # Whisper with the same value: the callout rises and the combo is live.
    path.write_text('engine = "whisper"\nlanguage = "eng"\n', encoding="utf-8")
    standalone.reload()
    assert standalone.lang_combo.isEnabled()
    callout = standalone._problem_callouts.get("language")
    assert callout is not None, "no language callout on an invalid whisper value"
    assert not callout.isHidden()
    assert "eng" in callout.text()


def test_save_writes_both_language_keys(standalone):
    """Save resolves the effective language per engine: whisper's key
    keeps whisper's value even while cohere is showing, cohere's key
    carries its own (the session reads them separately)."""
    import tomllib

    from type_as_you_speak import config, gui_data

    standalone._eng_btns["cohere"].setChecked(True)
    standalone.lang_combo.setCurrentText(gui_data._lang_display("de"))
    standalone.save()
    saved = tomllib.loads(config.user_config_path().read_text(encoding="utf-8"))
    assert saved["language"] == "en"
    assert saved["cohere_language"] == "de"


def test_reload_reads_both_language_keys(standalone):
    from type_as_you_speak import config, gui_data

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'engine = "cohere"\nlanguage = "fr"\ncohere_language = "de"\n',
        encoding="utf-8",
    )
    standalone.reload()
    assert standalone._lang_values == {"whisper": "fr", "cohere": "de"}
    assert standalone.lang_combo.currentText() == gui_data._lang_display("de")
    standalone._eng_btns["whisper"].setChecked(True)
    assert standalone.lang_combo.currentText() == gui_data._lang_display("fr")


def test_seeded_corrections_files_fill_the_boxes_on_reload(standalone):
    """#868 round 2 acceptance: setup seeds every corrections file next to
    the config from its worked sample, and the boxes read the file at the
    offered default path — so a fresh install shows real entries and the
    format is learned by seeing it, not by guessing from a placeholder."""
    from type_as_you_speak import config, setup

    home = config.user_config_path().parent
    home.mkdir(parents=True, exist_ok=True)
    for key in setup._CORRECTION_SAMPLES:
        (home / setup._CORRECTION_DEFAULT_NAMES[key]).write_text(
            setup.bundled_correction_sample(key), encoding="utf-8"
        )
    standalone.reload()
    rules = standalone.rules_area.toPlainText()
    repl = standalone.replacements_area.toPlainText()
    assert "drop-after: oops" in rules
    assert "keep-after: I mean" in rules
    assert "teh => the" in repl


# ---- appearance picker (#830) ------------------------------------------------


def test_appearance_override_drives_scheme_is_dark(gui_env, monkeypatch):
    """#830: the appearance choice wins over the platform scheme - "dark"
    and "light" force the palette; "system" follows the desktop (an unknown
    platform scheme reads as light, the docs' light theme)."""
    from type_as_you_speak import gui_wave

    # A silent portal: the scheme seam reads the platform alone (#1194).
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    gui_wave.set_appearance("dark")
    try:
        assert gui_wave.scheme_is_dark() is True
        gui_wave.set_appearance("light")
        assert gui_wave.scheme_is_dark() is False
        gui_wave.set_appearance("system")
        assert gui_wave.scheme_is_dark() is False
    finally:
        gui_wave.set_appearance(None)


def test_appearance_is_read_from_config(gui_env):
    """#830: with no in-process override set, the appearance is read from
    config.toml (once per process - the cache is what set_appearance clears)."""
    from type_as_you_speak import config, gui_wave

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('appearance = "dark"\n', encoding="utf-8")
    gui_wave.set_appearance(None)  # clear the cache so the next read hits config
    try:
        assert gui_wave.scheme_is_dark() is True
    finally:
        gui_wave.set_appearance(None)


def test_appearance_combo_round_trips(standalone):
    """#830: the Appearance combo stores its data value ("system"/"light"/
    "dark") in config.toml and reload reads it back - the same prose-text /
    stored-data pattern as history_retention. Saving also applies the choice
    in-process (the palette cache updates)."""
    import tomllib

    from type_as_you_speak import config, gui_wave

    combo = standalone._fields["appearance"]
    assert combo.currentData() == "system"  # the default, from config defaults
    combo.setCurrentIndex(combo.findData("dark"))
    standalone.save()
    saved = tomllib.loads(config.user_config_path().read_text(encoding="utf-8"))
    assert saved["appearance"] == "dark"
    assert gui_wave.scheme_is_dark() is True  # the save applied it in-process
    # Reload reads the stored value back into the combo.
    combo.setCurrentIndex(combo.findData("system"))
    standalone.reload()
    assert standalone._fields["appearance"].currentData() == "dark"
    gui_wave.set_appearance(None)  # leave no cache behind for other tests


def test_picking_a_theme_applies_without_saving(standalone):
    """The maintainer picked themes from the list and saw no difference:
    the choice only landed on Save. Selecting is a preview — it applies
    right away, auto-save persists it, so the list never feels dead."""
    from type_as_you_speak import gui_wave

    combo = standalone._fields["appearance"]
    gui_wave.set_appearance(None)
    try:
        combo.setCurrentIndex(combo.findData("dracula"))
        assert gui_wave._appearance() == "dracula"
        combo.setCurrentIndex(combo.findData("light"))
        assert gui_wave._appearance() == "light"
    finally:
        combo.setCurrentIndex(combo.findData("system"))
        gui_wave.set_appearance(None)


def test_theme_entries_carry_their_swatch(standalone):
    """#938/#1074: every appearance entry shows a mark beside the prose,
    the way the model rows show their vendor marks — the theme rows their
    colour chip, and the System Default entry the same chip built from
    the palette it resolves to, so the combo reads as one swatch family
    instead of half marked."""
    combo = standalone._fields["appearance"]
    assert not combo.itemIcon(0).isNull()
    for index in range(1, combo.count()):
        assert not combo.itemIcon(index).isNull(), combo.itemText(index)


def test_language_sync_under_cohere_does_not_speak_whisper(standalone):
    """The model-family twin note is whisper's story: under cohere a
    language change must not claim the slider's notch is English-only."""
    from type_as_you_speak import gui_data

    standalone._eng_btns["cohere"].setChecked(True)
    standalone.lang_combo.setCurrentText(gui_data._lang_display("fr"))
    assert "English-only" not in standalone.statusBar().currentMessage()


def test_install_row_tracks_the_extra_under_the_torch_engines(
    standalone, monkeypatch, _fake_toolchain_probe
):
    """Issue #274 step 5, #288: the tools row exists under granite and
    parakeet — one shared tools directory, one row; its button greys out
    "Tools installed ✓" once the extra is present AND the toolchain proof
    passes (#909 — presence earns the attempt, the child's verdict earns
    the ✓)."""
    from PySide6.QtWidgets import QSizePolicy

    from type_as_you_speak import torch_backend, toolchain

    monkeypatch.setattr(
        torch_backend, "missing_deps", lambda: ["torch", "transformers"]
    )
    # whisper (the fixture default): the row is hidden entirely
    assert standalone.install_btn.isHidden()
    assert standalone.install_label.isHidden()
    # granite + missing extra: a live button, nothing running
    standalone._eng_btns["granite"].setChecked(True)
    assert not standalone.install_btn.isHidden()
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    # parakeet shares the row — the tools directory serves both engines
    standalone._eng_btns["parakeet"].setChecked(True)
    assert not standalone.install_btn.isHidden()
    assert standalone.install_btn.text() == "Install system tools"
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_progress.isHidden()
    # no reserved space when idle — the click opens the output area, and
    # its height is fixed so phase lines never resize the window. The
    # width policy is Ignored: a long unbreakable token (a wheel
    # filename) must not widen the row enough to trip a scroll area's
    # horizontal scrollbar — that reflow is the flicker this pins down.
    assert standalone.install_status.isHidden()
    assert (
        standalone.install_status.minimumHeight()
        == standalone.install_status.maximumHeight()
    )
    assert (
        standalone.install_status.sizePolicy().horizontalPolicy()
        == QSizePolicy.Policy.Ignored
    )
    # extra present: the proof runs (#909) — and with it scripted to pass,
    # the button greys out with the ✓ state
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    _fake_toolchain_probe.verdict = (
        toolchain.CAT_OK,
        {"cuda_visible": True, "cuda_executable": True},
    )
    standalone._apply_engine_state()
    assert not standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Tools installed ✓"
    # …and under whisper the row hides again, reserved space included
    standalone._eng_btns["whisper"].setChecked(True)
    assert standalone.install_btn.isHidden()
    assert standalone.install_status.isHidden()
    # the button explains WHY the extra is required through the help
    # stream — and per #230 the panel is its only surface (no native
    # tooltip doubling it)
    from type_as_you_speak import gui_data

    assert standalone._tips[standalone.install_btn] == gui_data.TIPS["install_tools"]
    assert standalone._titles[standalone.install_btn] == "Install system tools"
    assert not standalone.install_btn.toolTip()
    # #909 deliverable 4: the tip carries the lesson — the CUDA runtime
    # ships inside the wheels; a system CUDA install neither provides nor
    # replaces it.
    assert (
        "system CUDA install neither provides nor replaces it"
        in (gui_data.TIPS["install_tools"])
    )


def test_install_click_runs_the_child_and_a_failure_shows_the_manual_command(
    standalone, monkeypatch
):
    from type_as_you_speak import torch_backend, gui_settings as gs

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: ["torch"])
    started = []

    class FakeTool:
        running = False

        def __init__(self, parent=None):
            self.command = []
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, device="auto", *, force_torch=False):
            started.append((device, force_torch))
            self.command = ["pip", "install", "tays[granite]"]
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ToolInstall", FakeTool)
    standalone._eng_btns["granite"].setChecked(True)
    standalone._install_clicked()
    standalone._install_clicked()  # Ignore re-entry while the child is running.
    assert started == [("auto", False)]
    # running: the button greys out "Installing…", the bar is busy
    assert not standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Installing…"
    assert standalone.install_progress.isHidden() is False
    # the click opened the output area…
    assert standalone.install_status.isHidden() is False
    # …and pip's phase lines flow into it as a rolling tail — real names
    # and sizes, no fake percentage
    standalone._install_phase("Collecting torch")
    assert standalone.install_status.text() == "Collecting torch"
    standalone._install_phase("Downloading torch-2.15.0-py3-none-any.whl (88.8 MB)")
    standalone._install_phase("Installing collected packages…")
    assert standalone.install_status.text() == "\n".join(
        (
            "Collecting torch",
            "Downloading torch-2.15.0-py3-none-any.whl (88.8 MB)",
            "Installing collected packages…",
        )
    )
    standalone._install_phase("Collecting transformers")
    assert not standalone.install_status.text().startswith("Collecting torch")
    assert len(standalone.install_status.text().splitlines()) == 3
    # failure: the exact manual command stays on screen, button live for retry
    standalone._install_finished("install-failed", 1)
    assert "pip install" in standalone.install_status.text()
    assert "tays[granite]" in standalone.install_status.text()
    assert standalone.install_status.isHidden() is False
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    standalone._install_clicked()
    standalone._install_finished("installed", 0)
    assert "still missing" in standalone.install_status.text()
    assert standalone.install_btn.isEnabled()

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    # success closes the area again (no wasted space in an idle window)
    # and clears the job; a phase arriving after the child finished is
    # stale and must not reopen it
    standalone._install_clicked()
    standalone._install_finished("installed", 0)
    assert standalone.install_status.text() == ""
    assert standalone.install_status.isHidden()
    assert standalone._install is None
    standalone._install_phase("Collecting torch")
    assert standalone.install_status.text() == ""
    assert standalone.install_status.isHidden()


def test_an_install_failure_wears_the_error_ink(standalone, monkeypatch):
    """#1083 QA walk's ruling, the install row's twin: the failure text
    wears the scheme's danger ink — never the callout treatment — and a
    successful install clears it. The still-missing verdict is an error
    state too, so it keeps the ink until the proof passes."""
    from type_as_you_speak import gui_card, gui_settings as gs, gui_wave, torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: ["torch"])

    class FakeTool:
        running = False

        def __init__(self, parent=None):
            self.command = []
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, device="auto", *, force_torch=False):
            self.command = ["pip", "install", "tays[granite]"]
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ToolInstall", FakeTool)
    standalone._eng_btns["granite"].setChecked(True)
    standalone._install_clicked()
    standalone._install_finished("install-failed", 1)
    assert standalone.install_status.property(gui_card.ERROR_INK_PROPERTY) is True
    danger = gui_wave.current_palette()["danger"]
    assert danger in standalone.install_status.styleSheet()
    # The still-missing verdict keeps the ink (an error state until the
    # proof passes).
    standalone._install_clicked()
    # A retry starts clean: the previous failure's ink went with the text
    # it described — the running retry wears no ink until its own verdict.
    assert standalone.install_status.property(gui_card.ERROR_INK_PROPERTY) is not True
    standalone._install_finished("installed", 0)
    assert "still missing" in standalone.install_status.text()
    assert standalone.install_status.property(gui_card.ERROR_INK_PROPERTY) is True
    # The proof passes: success clears the ink.
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    standalone._install_clicked()
    standalone._install_finished("installed", 0)
    assert standalone.install_status.text() == ""
    assert standalone.install_status.property(gui_card.ERROR_INK_PROPERTY) is not True


def test_install_button_offers_the_gpu_switch_when_torch_is_cpu_only(
    standalone, monkeypatch, _fake_toolchain_probe
):
    """The later-switch case (issue #274 step 5): the extra is present
    but torch is the +cpu build while the Device choice demands a GPU —
    the button must not claim ✓. Auto never flags: the runtime ladder
    falls back to CPU honestly. The toggled wiring refreshes the button
    on every device change — no explicit state call needed. #909: the ✓
    additionally waits for the toolchain proof — scripted to pass here,
    because the contract under test is the switch case, not the verdict."""
    from type_as_you_speak import torch_backend, toolchain

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    monkeypatch.setattr(torch_backend, "cpu_torch_build", lambda: True)
    _fake_toolchain_probe.verdict = (toolchain.CAT_OK, {})
    standalone._eng_btns["granite"].setChecked(True)
    # Auto + CPU torch: ready — no nagging
    standalone._dev_btns["auto"].setChecked(True)
    assert not standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Tools installed ✓"
    # GPU-CUDA + CPU torch: a gap — the button offers the switch (the
    # radio is enabled here as a machine with a GPU would leave it)
    standalone._dev_btns["cuda"].setEnabled(True)
    standalone._dev_btns["cuda"].setChecked(True)
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    # CPU device: ready — a CPU build is exactly right
    standalone._dev_btns["cpu"].setChecked(True)
    assert not standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Tools installed ✓"
    # a GPU-capable torch closes the gap again
    monkeypatch.setattr(torch_backend, "cpu_torch_build", lambda: False)
    standalone._dev_btns["cuda"].setChecked(True)
    assert standalone.install_btn.text() == "Tools installed ✓"


def test_install_click_passes_the_device_choice_and_the_switch_flag(
    standalone, monkeypatch
):
    """The window passes its device radio value — never re-read from
    config — and the switch flag when the gap is live."""
    from type_as_you_speak import torch_backend, gui_settings as gs

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    monkeypatch.setattr(torch_backend, "cpu_torch_build", lambda: True)
    started = []

    class FakeTool:
        running = False

        def __init__(self, parent=None):
            self.command = []
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, device="auto", *, force_torch=False):
            started.append((device, force_torch))
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ToolInstall", FakeTool)
    standalone._eng_btns["granite"].setChecked(True)
    standalone._dev_btns["cpu"].setChecked(True)
    standalone._install_clicked()
    assert started == [("cpu", False)]
    standalone._install_finished("installed", 0)  # clears the job
    # CPU torch + GPU-CUDA device: the click must carry the switch flag
    standalone._dev_btns["cuda"].setEnabled(True)
    standalone._dev_btns["cuda"].setChecked(True)
    standalone._install_clicked()
    assert started == [("cpu", False), ("cuda", True)]


# ---- #909: the toolchain proof earns the install row's ✓ --------------------------


def test_install_row_pends_the_proof_and_names_a_proven_gap(
    standalone, monkeypatch, _fake_toolchain_probe
):
    """#909 deliverable 1: presence earns the attempt, the child's verdict
    earns the ✓. While the proof runs the row says so; a proven gap keeps
    the button live, names itself in the output area — carrying the
    system-CUDA lesson — and guides to the install button."""
    import json

    from type_as_you_speak import torch_backend, toolchain

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    standalone._eng_btns["granite"].setChecked(True)
    # No scripted verdict: the proof child runs, the ✓ is not yet earned.
    assert standalone.install_btn.text() == "Checking tools…"
    assert not standalone.install_btn.isEnabled()
    assert _fake_toolchain_probe.started == ["auto"]
    # The pending child's verdict arrives: CUDA is not visible.
    verdict = {
        "category": toolchain.CAT_CUDA_HIDDEN,
        "missing": [],
        "cpu_build": False,
        "cuda_visible": False,
        "cuda_executable": None,
    }
    standalone._probe_phase(f"{toolchain.PROBE_FLAG} {json.dumps(verdict)}")
    standalone._probe_finished("proved", 0)
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    assert "CUDA is not visible" in standalone.install_status.text()
    # The row carries the lesson: the runtime ships inside the wheels.
    assert "system CUDA install does not provide it" in standalone.install_status.text()
    # The open window guides to the button that fixes the gap.
    button, why = standalone.guidance_target()
    assert button is standalone.install_btn
    assert why == "the Install system tools button"


def test_a_proof_that_could_not_run_never_claims_the_check(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # A crash, kill or timeout leaves no verdict line: the row says the
    # proof could not run — the ✓ stays unearned, the button stays live.
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_btn.text() == "Checking tools…"
    standalone._probe_finished("crashed", -1)
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    assert "could not run" in standalone.install_status.text()


@pytest.mark.parametrize(
    ("category", "fields", "expected"),
    [
        (
            toolchain.CAT_MISSING,
            {"missing": ["torch", "transformers"]},
            "does not import (torch, transformers)",
        ),
        (
            toolchain.CAT_BROKEN,
            {},
            "installed torch chain does not import",
        ),
        (
            toolchain.CAT_CPU_BUILD,
            {"cpu_build": True},
            "CPU-only build while the Device choice demands a GPU",
        ),
        (
            toolchain.CAT_CUDA_FAILED,
            {"cuda_visible": True},
            "a test computation failed",
        ),
    ],
)
def test_every_proven_gap_names_itself_on_the_row(
    standalone, monkeypatch, _fake_toolchain_probe, category, fields, expected
):
    # #909: each proven category keeps the button live and names its own
    # gap in the output area — one fixed phrase per category, the shared
    # vocabulary the notification and doctor read.
    import json

    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    verdict = {"category": category, "missing": [], **fields}
    standalone._eng_btns["granite"].setChecked(True)
    standalone._probe_phase(f"{toolchain.PROBE_FLAG} {json.dumps(verdict)}")
    standalone._probe_finished("proved", 0)
    assert standalone.install_btn.isEnabled()
    assert standalone.install_btn.text() == "Install system tools"
    assert expected in standalone.install_status.text()


def test_a_device_change_re_proves_the_toolchain(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # The proof's mode depends on the Device: switching re-spawns the
    # child, and the ✓ waits for the new verdict.
    from type_as_you_speak import torch_backend, toolchain

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    _fake_toolchain_probe.verdict = (toolchain.CAT_OK, {})
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_btn.text() == "Tools installed ✓"
    standalone._dev_btns["cuda"].setEnabled(True)
    standalone._dev_btns["cuda"].setChecked(True)
    assert _fake_toolchain_probe.started == ["auto", "cuda"]
    assert standalone.install_btn.text() == "Tools installed ✓"


def test_a_verdict_for_another_device_never_claims_the_check(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # The auto verdict says nothing about the cuda toolchain: the row is
    # pending until the cuda proof lands — a stale ✓ is the same lie.
    from type_as_you_speak import torch_backend, toolchain

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    _fake_toolchain_probe.verdict = (toolchain.CAT_OK, {})
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_btn.text() == "Tools installed ✓"
    _fake_toolchain_probe.verdict = None
    standalone._dev_btns["cuda"].setEnabled(True)
    standalone._dev_btns["cuda"].setChecked(True)
    assert standalone.install_btn.text() == "Checking tools…"
    assert not standalone.install_btn.isEnabled()


def test_a_finished_install_earns_a_fresh_proof(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # Whatever verdict the previous installation earned says nothing about
    # the new one: the finished install invalidates it and re-proves.
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    _fake_toolchain_probe.verdict = None  # every proof stays pending
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_btn.text() == "Checking tools…"
    # The pending child ends without a verdict (as a real crash would);
    # the row says so — then the install finishes and re-proves from
    # scratch.
    standalone._probe_finished("crashed", -1)
    assert "could not run" in standalone.install_status.text()

    class _Job:
        command = ["uv", "pip", "install"]

        def deleteLater(self):
            pass

    standalone._install = _Job()
    standalone._install_finished("installed", 0)
    # The finished install invalidates the old verdict: the fresh proof
    # is pending again — and it is a NEW child.
    assert standalone.install_btn.text() == "Checking tools…"
    assert _fake_toolchain_probe.started == ["auto", "auto"]


def test_a_missing_extra_never_spawns_a_proof_child(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # Absence is already named by the presence branch — a child would
    # only repeat it, so the row spends no process on it.
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(
        torch_backend, "missing_deps", lambda: ["torch", "transformers"]
    )
    standalone._eng_btns["granite"].setChecked(True)
    assert standalone.install_btn.text() == "Install system tools"
    assert _fake_toolchain_probe.started == []


def test_closing_the_window_stops_the_proof_child(
    standalone, monkeypatch, _fake_toolchain_probe
):
    # The proof child joins the job lifetime: closeEvent stops it like
    # every other in-flight child.
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    standalone._eng_btns["granite"].setChecked(True)
    (probe,) = _fake_toolchain_probe.instances
    assert probe.running
    standalone.shutdown_downloads()
    assert not probe.running


def test_the_probe_guards_hold_against_direct_calls(
    standalone, monkeypatch, _fake_toolchain_probe
):
    """The delegate surface is re-entrant: every guard holds when the
    window calls it directly — no child under whisper, chatter on the
    phase channel is not a verdict, a second finish is harmless, and a
    proven gap never overwrites a pip failure's manual command."""
    import json

    from type_as_you_speak import torch_backend, toolchain

    # The row's state under test is the toolchain's, not the machine's:
    # the extra is present on every runner (CI's matrix has no torch —
    # the real missing_deps there would answer a different question).
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])
    # Under whisper no proof child is spawned, ever.
    standalone._lifecycle._maybe_probe_tools()
    assert _fake_toolchain_probe.started == []
    standalone._eng_btns["granite"].setChecked(True)
    # Chatter on the phase channel is not a verdict: the ✓ stays pending.
    standalone._probe_phase("some torch chatter")
    assert standalone.install_btn.text() == "Checking tools…"
    # A second finish without a running child is harmless.
    standalone._probe_finished("crashed", -1)
    standalone._probe_finished("crashed", -1)
    assert "could not run" in standalone.install_status.text()
    # A proven gap names itself — but a pip failure's manual command
    # stays on screen until the next run.
    standalone.install_status.setText("uv pip install --extra-index ... (failed)")
    verdict = {"category": toolchain.CAT_CUDA_HIDDEN, "missing": []}
    standalone._probe_phase(f"{toolchain.PROBE_FLAG} {json.dumps(verdict)}")
    standalone._update_install_btn()
    assert standalone.install_status.text() == (
        "uv pip install --extra-index ... (failed)"
    )
    assert standalone.install_btn.isEnabled()


def test_reload_reflects_a_granite_config(standalone):
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "granite"\n', encoding="utf-8")
    standalone.reload()
    assert standalone._engine_value() == "granite"
    assert standalone.granite_size_label.isHidden() is False
    assert not standalone.lang_combo.isEnabled()
    assert standalone._granite_selected() == "470m"  # the config default


def test_granite_size_is_text_and_saves_the_supported_size(standalone):
    """One supported size: the row shows it as text (a single-notch slider
    controls nothing), an unknown config value changes nothing on screen,
    and save writes the size name back."""
    from type_as_you_speak import gui_data

    assert standalone.granite_size_label.text() == ", ".join(gui_data._granite_sizes())
    standalone._set_widget("granite_model", standalone.granite_size_label, "999x")
    assert standalone._granite_selected() == list(gui_data._granite_sizes())[0]
    assert (
        standalone._value_for("granite_model", standalone.granite_size_label) == "470m"
    )


def test_reload_reflects_a_parakeet_config(standalone):
    """The #288 twin of the granite reload: the radio follows the file,
    the size row swaps, the whisper knobs grey, and the default size is
    the configured one."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "parakeet"\n', encoding="utf-8")
    standalone.reload()
    assert standalone._engine_value() == "parakeet"
    assert standalone.parakeet_size_label.isHidden() is False
    assert not standalone.lang_combo.isEnabled()
    assert standalone._parakeet_selected() == "0.6b-v3"  # the config default


def test_parakeet_size_is_text_and_saves_the_supported_size(standalone):
    """The granite size row's twin (#288): text, not a control; an unknown
    config value changes nothing on screen; save writes the size name back."""
    from type_as_you_speak import gui_data

    assert standalone.parakeet_size_label.text() == ", ".join(
        gui_data._parakeet_sizes()
    )
    standalone._set_widget("parakeet_model", standalone.parakeet_size_label, "999x")
    assert standalone._parakeet_selected() == list(gui_data._parakeet_sizes())[0]
    assert (
        standalone._value_for("parakeet_model", standalone.parakeet_size_label)
        == "0.6b-v3"
    )


def test_reload_reflects_a_cohere_config(standalone):
    """The #690 twin of the parakeet reload: the radio follows the file,
    the slider row swaps in, the whisper-only knobs grey (the language row
    is cohere's matrix now, not one of them), and the default weight is
    the configured one."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\n', encoding="utf-8")
    standalone.reload()
    assert standalone._engine_value() == "cohere"
    assert standalone.cohere_slider.isHidden() is False
    assert standalone.lang_combo.isEnabled()
    assert standalone.lang_combo.count() == 15  # auto + the 14 accepted codes
    assert standalone._selected_lang() == "auto"
    assert standalone._cohere_selected() == "2.0-nano"  # the config default


def test_cohere_slider_moves_and_saves_the_notch(standalone):
    """The slider's notches control something (unlike the text rows):
    each follows the engine module's size order, and save writes the
    notch's name back."""
    from type_as_you_speak import gui_data

    names = list(gui_data._cohere_sizes())
    assert names == ["2.0-nano", "2.0"]  # light → heavy, the engine's order
    standalone._set_engine("cohere")
    standalone.cohere_slider.setValue(1)
    assert standalone._cohere_selected() == "2.0"
    assert standalone._value_for("cohere_model", standalone.cohere_slider) == "2.0"
    # An unknown config value leaves the slider on the first notch — the
    # selection falls back to it, the text rows' stance.
    standalone._set_widget("cohere_model", standalone.cohere_slider, "999x")
    assert standalone.cohere_slider.value() == 0
    assert standalone._cohere_selected() == "2.0-nano"


def test_cohere_custom_repo_shows_the_note_until_the_slider_moves(
    standalone, monkeypatch
):
    """The whisper slider's custom-value stance (#690): an off-slider
    repo id stays visible as a note — never silently shown as the first
    notch; moving the slider switches back to the standard weights.
    #1079: the note wears the callout family's treatment — consistent
    with the other guidance rows — and names what Download does with the
    name, so a typo's consequence is visible before the failed download;
    it stays informational, never alarm."""
    from type_as_you_speak import gui_card, gui_wave

    standalone._set_engine("cohere")
    standalone._set_widget("cohere_model", standalone.cohere_slider, "example/asr")
    assert standalone._cohere_selected() == "example/asr"
    standalone._refresh_model_label()
    label = standalone.model_label.text()
    assert "Currently set to" in label
    assert "example/asr" in label
    # The download consequence is on the row.
    assert "Download uses this name as-is" in label
    # The callout family's treatment, not the error's: guidance, not alarm.
    sheet = standalone.model_label.styleSheet()
    t = gui_wave.current_palette()
    assert t["tint"] in sheet and t["accent"] in sheet
    assert standalone.model_label.property(gui_card.ERROR_INK_PROPERTY) is not True
    # The treatment bakes the scheme's tokens: a flip re-derives it.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    assert gui_wave.current_palette()["tint"] in standalone.model_label.styleSheet()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    gui_wave.scheme_changed.emit(None)
    # The slider moves back to the standard models: the note and its
    # treatment both stand down.
    standalone.cohere_slider.setValue(1)  # fires _cohere_slider_moved
    assert standalone._cohere_repo is None
    assert standalone._cohere_selected() == "2.0"
    standalone._refresh_model_label()
    assert "Currently set to" not in standalone.model_label.text()
    assert t["tint"] not in standalone.model_label.styleSheet()


def test_a_syntactically_broken_model_name_rises_the_callout(standalone):
    """#1079's other half: an unquoted model_name line is a parse
    failure — the #1072 callout beside the Model size row rises and names
    the problem. The two guidance surfaces stay split by cause: broken
    syntax calls out, an off-slider but valid name informs (#1079)."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("model_name = smallew.en\n", encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts["model_name"]
    assert not callout.isHidden()
    assert "smallew.en" in callout.text()


def test_download_dispatches_the_engine_and_the_selected_model(standalone, monkeypatch):
    from type_as_you_speak import gui_settings as gs

    started = []

    class FakeJob:
        running = False

        def __init__(self, parent=None):
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, engine, model, *, force=False):
            started.append((engine, model, force))

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ModelDownload", FakeJob)
    standalone._eng_btns["granite"].setChecked(True)
    standalone._download_clicked()
    assert started == [("granite", "470m", False)]
    standalone._eng_btns["parakeet"].setChecked(True)
    standalone._download_clicked()
    assert started[-1] == ("parakeet", "0.6b-v3", False)
    standalone._eng_btns["whisper"].setChecked(True)
    standalone._download_clicked()
    assert started[-1] == ("whisper", standalone._selected_model(), False)


def test_download_output_area_lifecycle(standalone, monkeypatch):
    """Issue #274 step 5 walk feedback: the model download gets the
    install row's output-area lifecycle — the click opens a fixed
    three-line area, the hub's piped lines flow into it as a rolling
    tail, success and cancel close it, failure keeps it (the failure
    texts stay copyable there). No space is reserved when idle."""
    from PySide6.QtWidgets import QSizePolicy

    from type_as_you_speak import gui_settings as gs

    class FakeJob:
        running = False

        def __init__(self, parent=None):
            self.finished = type("Sig", (), {"connect": lambda self, fn: None})()
            self.phase = type("Sig", (), {"connect": lambda self, fn: None})()

        def start(self, engine, model, *, force=False):
            self.running = True

        def deleteLater(self):
            pass

        def shutdown(self):
            pass

    monkeypatch.setattr(gs, "ModelDownload", FakeJob)
    # idle: no reserved space
    assert standalone.model_status.isHidden()
    # the click opens the fixed area — height fixed (phase lines must
    # not resize the window) and width Ignored (a long token must not
    # trip a horizontal scrollbar): the install area's anti-flicker rules
    standalone._download_clicked()
    assert not standalone.model_status.isHidden()
    assert (
        standalone.model_status.minimumHeight()
        == standalone.model_status.maximumHeight()
    )
    assert (
        standalone.model_status.sizePolicy().horizontalPolicy()
        == QSizePolicy.Policy.Ignored
    )
    # the hub's lines flow in as a rolling three-line tail
    standalone._download_phase("Fetching 14 files — 6/14 (43%)")
    assert standalone.model_status.text() == "Fetching 14 files — 6/14 (43%)"
    standalone._download_phase("Fetching 14 files — 7/14 (50%)")
    standalone._download_phase(
        "Model validation failed. Check memory, model compatibility and cache integrity."
    )
    standalone._download_phase("Fetching 14 files — 8/14 (57%)")
    lines = standalone.model_status.text().splitlines()
    assert len(lines) == 3
    assert lines[0] == "Fetching 14 files — 7/14 (50%)"  # oldest rolled out
    # success closes the area again — an idle window wastes no space
    standalone._download_finished("ready", 0)
    assert standalone.model_status.isHidden()
    assert standalone.model_status.text() == ""
    # failure keeps the area — the texts stay there, copyable
    standalone._download_clicked()
    standalone._download_phase("Model validation failed. Check memory.")
    standalone._download_finished("validation-failed", 4)
    assert not standalone.model_status.isHidden()
    assert "validation failed" in standalone.model_status.text()
    # cancel closes it — the label carries the cancellation message
    standalone._download_clicked()
    standalone._download_finished("cancelled", -1)
    assert standalone.model_status.isHidden()
    assert standalone.model_status.text() == ""
    # a phase arriving after the child finished is stale
    standalone._download_phase("Fetching 14 files — 14/14 (100%)")
    assert standalone.model_status.isHidden()
    assert standalone.model_status.text() == ""


def test_model_label_reflects_granite_availability(standalone, monkeypatch):
    from type_as_you_speak import gui

    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: True)
    standalone._eng_btns["granite"].setChecked(True)
    label = standalone.model_label.text()
    assert "granite-speech-470m" in label
    assert "946 MB" in label  # the size is part of the journey
    assert "cached locally" in label
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    standalone._refresh_model_label()
    assert "not downloaded" in standalone.model_label.text()


def test_model_label_reflects_parakeet_availability(standalone, monkeypatch):
    """The granite label's twin (#288): the engine's size label plus the
    download size, flipping with the cache state."""
    from type_as_you_speak import gui

    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: True)
    standalone._eng_btns["parakeet"].setChecked(True)
    label = standalone.model_label.text()
    assert "parakeet-tdt-0.6b-v3" in label
    assert "2.5 GB" in label  # the size is part of the journey
    assert "cached locally" in label
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    standalone._refresh_model_label()
    assert "not downloaded" in standalone.model_label.text()


def test_model_label_reflects_cohere_availability(standalone, monkeypatch):
    """The parakeet label's twin (#690): the slider's notch plus the
    download size, flipping with the cache state."""
    from type_as_you_speak import gui

    monkeypatch.setattr(gui.gui_system, "_cohere_available", lambda name: True)
    standalone._eng_btns["cohere"].setChecked(True)
    label = standalone.model_label.text()
    assert "cohere-transcribe-2.0-nano" in label
    assert "0.9 GB" in label  # the size is part of the journey
    assert "cached locally" in label
    monkeypatch.setattr(gui.gui_system, "_cohere_available", lambda name: False)
    standalone._refresh_model_label()
    assert "not downloaded" in standalone.model_label.text()


def test_toggle_failure_warns_and_refreshes_session_state(standalone, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    def command(*args):
        assert args == ("toggle",)
        raise OSError("unavailable")

    panel = standalone._status
    monkeypatch.setattr(
        panel._reader,
        "refresh",
        lambda **_: panel._reader.updated.emit({"running": True}),
    )

    warnings = []
    monkeypatch.setattr(standalone, "_tays", command)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    # #888: the deferred idle emit lands on the event loop — let it land so
    # the Start button is in its post-construction state (enabled) before
    # the click; the re-patch above simulates the running session.
    wait_until(lambda: panel.session_btn.isEnabled())
    standalone.session_btn.click()
    wait_until(lambda: not standalone._status._action_in_flight)
    assert "toggle failed" in warnings[0]
    assert standalone.session_btn.text() == "Stop"


def test_help_keeps_last_tip_when_focus_has_no_description(embedded):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QLineEdit
    from type_as_you_speak import gui_settings as gs

    panel = gs.HelpPanel(embedded)
    embedded.help_tip.connect(panel.show_tip)
    field = QLineEdit(embedded)
    embedded._register(field, "Synthetic tip")
    QApplication.sendEvent(field, QEvent(QEvent.Type.FocusIn))
    assert panel._heading.text() == "Help"
    panel.show_tip("Unused", "")
    assert panel._body.toPlainText() == "Synthetic tip"
    assert panel._heading.text() == "Help"


@pytest.mark.parametrize(
    "nvidia, amd, count, enabled",
    [
        (True, True, 1, "cuda"),
        (False, True, 1, "rocm"),
        (True, False, 0, None),
    ],
)
def test_gpu_options_require_a_usable_backend(
    gui_env, monkeypatch, destroy_window, nvidia, amd, count, enabled
):
    from type_as_you_speak import gpus, gui_settings as gs

    def probe(name):
        return (
            gpus.GpuProbe(gpus.ProbeState.FOUND, name=name)
            if name
            else gpus.GpuProbe(gpus.ProbeState.NONE)
        )

    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: probe("Card A" if nvidia else None)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: probe("Card B" if amd else None))
    monkeypatch.setattr(gs.gui_system, "_gpu_count", lambda: count)
    win = gs.SettingsWindow(embedded=True)
    try:
        for key, detected, name in (
            ("cuda", nvidia, "Card A"),
            ("rocm", amd, "Card B"),
        ):
            button = win._dev_btns[key]
            assert button.isEnabled() == (key == enabled)
            assert (name in win._tips[button]) == detected
            assert name not in button.text()
            win._set_device(key)
            assert win._device_value() == (key if key == enabled else "auto")
    finally:
        destroy_window(win)


def test_a_failed_gpu_probe_is_not_called_absence(gui_env, monkeypatch, destroy_window):
    # #784: a probe that failed must not read as "no card" — the radio
    # stays unusable (nothing confirmed) but the tip says detection
    # failed and why, never "Unavailable on this machine".
    from type_as_you_speak import gpus, gui_settings as gs

    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.UNKNOWN, reason="nvidia-smi exited 1"),
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    win = gs.SettingsWindow(embedded=True)
    try:
        button = win._dev_btns["cuda"]
        assert not button.isEnabled()
        tip = win._tips[button]
        assert "Unavailable" not in tip
        assert "nvidia-smi exited 1" in tip
    finally:
        destroy_window(win)


def test_device_radios_are_built_from_the_vocabulary(gui_env, destroy_window):
    # One home for the device vocabulary (#1080): the row's membership
    # and order are config.DEVICE_VALUES' — the radios read it instead
    # of keeping a copy, so vocabulary and row cannot drift apart.
    from type_as_you_speak import config, gui_settings as gs

    win = gs.SettingsWindow(embedded=True)
    try:
        assert list(win._dev_btns.keys()) == list(config.DEVICE_VALUES)
    finally:
        destroy_window(win)


@pytest.mark.parametrize("cached", [False, True])
def test_language_switch_tracks_the_multilingual_model(standalone, monkeypatch, cached):
    from type_as_you_speak import gui_system

    monkeypatch.setattr(
        gui_system, "_model_available", lambda name: cached and name == "tiny"
    )
    standalone.model_slider.setValue(0)
    assert standalone._selected_model() == "tiny.en"
    standalone.lang_combo.setEditText("fr")
    assert standalone._selected_download() == ("whisper", "tiny")
    assert "tiny.en is English-only" in standalone.statusBar().currentMessage()
    assert ("cached locally" in standalone.model_label.text()) == cached
    # #990's stepper: cached reads as the done step (grey + tick) and
    # Verify as the enabled standing re-check.
    assert (standalone.dl_btn.text() == "Downloaded ✓") == cached
    assert standalone.verify_btn.isEnabled() == cached


@pytest.mark.parametrize(
    "uv_command",
    [
        ["uv", "pip", "install"],
        # #994: the resolved absolute path must hit the same uv guidance —
        # the guard cannot match the bare name only.
        ["/home/user/.local/bin/uv", "pip", "install"],
    ],
)
def test_missing_uv_explains_the_prerequisite(standalone, monkeypatch, uv_command):
    from types import SimpleNamespace
    from type_as_you_speak import torch_backend

    monkeypatch.setattr(torch_backend, "missing_deps", lambda: ["torch"])
    standalone._set_engine("granite")
    standalone._install = SimpleNamespace(command=uv_command, deleteLater=lambda: None)
    standalone._install_finished("launch-failed", -1)
    # #994 reword: no apt command (the Ubuntu archives do not package uv) —
    # pipx and the official installer are the routes that work everywhere.
    assert "uv could not be started" in standalone.install_status.text()
    assert "pipx install uv" in standalone.install_status.text()
    assert standalone.install_btn.isEnabled()


def test_missing_uv_offers_a_guided_step_not_a_dead_end(standalone):
    """#994: the uv-missing outcome carries the exact install command and
    the retry path — the button must never dead-end on a missing uv."""
    standalone._install_finished("uv-missing", -1)
    text = standalone.install_status.text()
    assert "pipx install uv" in text
    assert standalone.install_btn.isEnabled()


def test_the_commit_lag_spin_obey_the_engine_floor(standalone):
    """#288 walk: the spin showed 0.5 under whisper while the session ran
    2.5 — the control must not offer what the engine will not run. Granite
    tolerates the shorter lag, so the floor follows the radio."""
    lag = standalone._fields["commit_lag_s"]
    # The window opens on whisper: the default value sits below the floor,
    # so it is lifted to it — and nothing below the floor is settable.
    assert lag.minimum() == 2.5
    assert lag.value() >= 2.5
    lag.setValue(1.0)
    assert lag.value() == 2.5
    standalone._set_engine("granite")
    standalone._apply_engine_state()
    assert lag.minimum() == 0.5
    lag.setValue(1.0)
    assert lag.value() == 1.0
    standalone._set_engine("parakeet")
    standalone._apply_engine_state()
    assert lag.minimum() == 2.5
    assert lag.value() == 2.5
    # Cohere's floor is #753's measured sweet spot — its readings drift
    # the longer the hold, below whisper's word-gate precedent.
    standalone._set_engine("cohere")
    standalone._apply_engine_state()
    assert lag.minimum() == 1.5
    lag.setValue(0.5)
    assert lag.value() == 1.5


def test_download_phase_passes_heartbeats():
    from type_as_you_speak.gui_download import download_phase

    # the download child's cache-growth heartbeat is a phase line
    line = "Downloaded 1.23 GB — 01:02 elapsed"
    assert download_phase(line) == line
    assert (
        download_phase("Downloaded 950 KB — 00:03 elapsed")
        == "Downloaded 950 KB — 00:03 elapsed"
    )
    # lookalikes from arbitrary child output still never pass
    assert download_phase("Downloaded 1.23 GB") == ""
    assert download_phase("Downloaded secret payload — 01:02 elapsed") == ""


def test_every_install_button_mention_uses_the_renamed_label():
    """The #288 rename ("Install tools" -> "Install system tools") searched
    whole strings; the Granite tip was split mid-phrase across two source
    lines ("the Install " / "tools button installs for you."), so it was
    missed — the window then showed "Install tools button" in the tip
    beside an "Install system tools" button (the walk's screenshot caught
    it). The guard reads the rendered strings, not the source."""
    from type_as_you_speak import gui_data

    for key, tip in gui_data.TIPS.items():
        assert "Install tools button" not in tip, key
        if "button installs for you" in tip:
            assert "Install system tools button installs for you" in tip, key


def test_pending_status_prevents_accidental_second_toggle(standalone, monkeypatch):
    import subprocess
    from type_as_you_speak.gui_settings import StatusPanel

    calls = []

    def toggle(*args):
        calls.append(args)
        return subprocess.CompletedProcess([], 0, "stopped")

    monkeypatch.setattr(standalone, "_tays", toggle)
    monkeypatch.setattr(
        type(standalone._status._reader), "refresh", lambda self, **kw: None
    )
    panel = StatusPanel(standalone, standalone)
    assert not panel.session_btn.isEnabled()
    panel._reader.updated.emit({"running": True})
    assert panel.session_btn.text() == "Stop"
    panel.session_btn.click()
    panel.session_btn.click()
    assert not panel.session_btn.isEnabled()
    wait_until(lambda: not panel._action_in_flight)
    assert calls == [("toggle",)]
    panel._reader.updated.emit({"running": False})
    assert panel.session_btn.isEnabled()
    assert panel.session_btn.text() == "Start"
    panel._reader.updated.emit(None)
    assert panel.session_btn.text() == "Toggle"
    panel.stop()


def test_session_buttons_carry_their_glyphs_and_state_colours(standalone, monkeypatch):
    # #688: Start/Stop/Cancel carry real button icons — Start in the
    # scheme's accent, Stop in the amber that complements it (#714),
    # Cancel's ✕ in the ink — and a scheme flip redraws them. The
    # unavailable Toggle state promises no action, so it carries
    # neither glyph nor colour.
    from type_as_you_speak import gui_wave
    from type_as_you_speak.gui_settings import StatusPanel

    monkeypatch.setattr(
        type(standalone._status._reader), "refresh", lambda self, **kw: None
    )
    panel = StatusPanel(standalone, standalone)
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    assert panel.session_btn.icon().isNull()  # the Toggle state
    assert not panel.cancel_btn.icon().isNull()
    panel._reader.updated.emit({"running": False})
    assert panel.session_btn.text() == "Start"
    assert not panel.session_btn.icon().isNull()
    assert "a413ec" in panel.session_btn.styleSheet()
    panel._reader.updated.emit({"running": True})
    assert panel.session_btn.text() == "Stop"
    assert "9a6a00" in panel.session_btn.styleSheet()
    # The scheme flip redraws the state's colour.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    panel._apply_button_chrome()
    assert "f2b632" in panel.session_btn.styleSheet()
    panel._reader.updated.emit(None)
    assert panel.session_btn.text() == "Toggle"
    assert panel.session_btn.icon().isNull()
    panel.stop()


def test_cancel_button_runs_only_while_a_session_is_live(standalone, monkeypatch):
    # Cancel (#458): the discard twin of Start/Stop on the shared bar — the
    # button exists always (a dead button explains the app better than a
    # missing one) but is enabled only while a session runs, and drives the
    # one ``tays cancel`` command every surface shares. Its result reaches
    # the host's status bar through sessionFeedback, in the app's own words.
    import subprocess
    from type_as_you_speak.gui_settings import StatusPanel

    calls = []

    def tays(*args):
        calls.append(args)
        return subprocess.CompletedProcess([], 0, "tays: cancelled\n")

    monkeypatch.setattr(standalone, "_tays", tays)
    monkeypatch.setattr(
        type(standalone._status._reader), "refresh", lambda self, **kw: None
    )
    panel = StatusPanel(standalone, standalone)
    assert not panel.cancel_btn.isEnabled()
    from PySide6.QtCore import Qt

    assert panel.cancel_btn.focusPolicy() == Qt.FocusPolicy.NoFocus, (
        "a focusable Cancel would be re-triggered by the dictation it mirrors "
        "(the same loop, one button over — #458)"
    )
    panel._reader.updated.emit({"running": True})
    assert panel.cancel_btn.isEnabled()
    feedback = []
    panel.sessionFeedback.connect(feedback.append)
    panel.cancel_btn.click()
    wait_until(lambda: not panel._action_in_flight)
    assert calls == [("cancel",)]
    assert feedback == ["tays Dictation: cancelled"]
    panel._reader.updated.emit({"running": False})
    assert not panel.cancel_btn.isEnabled()
    panel.stop()


def test_an_unchanged_save_does_not_announce_the_tray(standalone, monkeypatch):
    """#1061: the save path applies the tray on every settle, so without a
    change guard every unrelated save — the pill walk's immediate writes
    (#1046) included — re-applied the tray and popped "Tray icon: on/off", a
    notice the maintainer never asked for. The tray is applied and announced
    only when the checkbox actually moves (the dictation key's
    _dictation_saved guard), and the baseline is the state reload loaded, so
    the first save after opening stays silent too."""
    from type_as_you_speak import autostart, gui_settings, lifecycle

    launched = []
    applied = []
    monkeypatch.setattr(
        gui_settings.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )
    monkeypatch.setattr(autostart, "enable", lambda exe: applied.append("enable"))
    monkeypatch.setattr(autostart, "disable", lambda: applied.append("disable"))
    monkeypatch.setattr(lifecycle, "stop_tray", lambda: None)
    monkeypatch.setattr(standalone, "_apply_dictation_key", lambda: None)

    # The loaded tray is on by default; nothing about it changed.
    standalone.save()

    assert "tray icon" not in standalone.statusBar().currentMessage().lower(), (
        "an unchanged save announced the tray - #1061"
    )
    assert applied == [], f"an unchanged save re-applied the tray ({applied}) - #1061"
    assert launched == [], f"an unchanged save spawned the tray ({launched}) - #1061"


def test_save_discloses_a_stable_launcher_from_another_install(
    standalone, monkeypatch, tmp_path
):
    # #581: the GUI login toggle writes through the stable launcher too —
    # when it resolves into another install, the save reports that
    # instead of silently rewiring the entry. #1061: the tray is applied
    # only when it moves, so the toggle walks off and back on — the save
    # that turns it back on rewrites the autostart entry and carries the
    # disclosure (the every-save re-apply that used to carry it is gone).
    target = tmp_path / "snapshot" / "bin" / "tays"
    target.parent.mkdir(parents=True)
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    target.chmod(0o755)
    stable = tmp_path / ".local" / "bin" / "tays"
    stable.parent.mkdir(parents=True)
    stable.symlink_to(target)
    monkeypatch.setattr(standalone, "_launch_tray", lambda: None)
    monkeypatch.setattr(standalone, "_apply_dictation_key", lambda: None)
    # The reload baseline is on (the default); off-then-on is a real move,
    # and the on-save is the one that rewrites the entry.
    standalone._fields["tray_visible"].setChecked(False)
    standalone.save()
    standalone._fields["tray_visible"].setChecked(True)
    standalone.save()
    message = standalone.statusBar().currentMessage()
    assert "points at" in message
    assert str(target) in message


def test_changing_the_tray_applies_it_and_says_so(standalone, monkeypatch):
    """#1061's guard must not silence a real move: flipping the tray
    checkbox applies the tray and names the visible effect (#925)."""
    from type_as_you_speak import autostart, gui_settings, lifecycle

    launched = []
    monkeypatch.setattr(
        gui_settings.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )
    monkeypatch.setattr(autostart, "enable", lambda exe: None)
    monkeypatch.setattr(autostart, "disable", lambda: None)
    monkeypatch.setattr(lifecycle, "stop_tray", lambda: None)
    monkeypatch.setattr(standalone, "_apply_dictation_key", lambda: None)

    # The loaded tray is on; turning it off is a real move.
    standalone._fields["tray_visible"].setChecked(False)
    standalone.save()

    message = standalone.statusBar().currentMessage().lower()
    assert "tray icon" in message and "off" in message, (
        f"a real tray move must say so (#925): {message!r}"
    )
    assert launched == [], "turning the tray off stops it; it must not launch"


def test_slow_child_does_not_block_the_event_loop(standalone, monkeypatch):
    # #582: the child runs on the QThreadPool. While it is still blocked,
    # the UI thread must keep pumping events, the buttons stay down, and
    # a second click must not start a second child.
    import subprocess
    import threading

    from PySide6.QtWidgets import QApplication

    started = threading.Event()
    release = threading.Event()
    idents = []
    calls = []

    def slow_tays(*args):
        calls.append(args)
        idents.append(threading.get_ident())
        started.set()
        release.wait(timeout=10)
        return subprocess.CompletedProcess([], 0, "stopped\n")

    monkeypatch.setattr(standalone, "_tays", slow_tays)
    monkeypatch.setattr(
        type(standalone._status._reader), "refresh", lambda self, **kw: None
    )
    panel = standalone._status
    panel._reader.updated.emit({"running": True})
    panel.session_btn.click()
    wait_until(started.is_set)
    assert panel._action_in_flight
    assert not panel.session_btn.isEnabled()
    assert not panel.cancel_btn.isEnabled()
    QApplication.processEvents()  # the event loop still pumps
    panel.session_btn.click()  # ignored: one child in flight
    assert calls == [("toggle",)]
    release.set()
    wait_until(lambda: not panel._action_in_flight)
    assert calls == [("toggle",)]
    assert idents and idents[0] != threading.get_ident()
    panel.stop()


def test_system_and_typing_pages_can_be_built_without_a_window(gui_env, monkeypatch):
    from type_as_you_speak import config, gui_pages

    def unexpected_read():
        pytest.fail("page read config")

    monkeypatch.setattr(config, "load_config", unexpected_read)
    monkeypatch.setattr(gui_pages, "load_config", unexpected_read, raising=False)
    system = gui_pages.SystemPage()
    typing = gui_pages.TypingPage()
    try:
        assert set(system.fields) == {
            "duck_volume_pct",
            "duck_ramp_ms",
            "tray_visible",
            "resident_engine",
            "pill_mode",
            "keep_above",  # #1029: KDE-only pin preference
            "appearance",
            "diagnostics",  # #965: the log family's master switch
        }
        assert system.dictation_edit.maximumSequenceLength() == 1
        assert typing.fields["type_ms"].minimum() == 1
        assert typing.fields["commit_lag_s"].decimals() == 2
        assert "replace_at_end" in typing.fields  # the end-of-session group (#468)
        assert typing.scope_widgets == (
            ("no_repeat_ngram_size", typing.fields["no_repeat_ngram_size"]),
            ("condition_on_previous_text", typing.fields["condition_on_previous_text"]),
        )
    finally:
        system.deleteLater()
        typing.deleteLater()


def test_system_page_puts_desktop_above_background_audio(gui_env):
    """#851: the maintainer's order — the Desktop section on top, the
    Background audio section below it. #965 appended a third section
    (Diagnostics — the log family's master switch governs the whole
    process, not one surface) and #989 a fourth (Typing input — the
    first-run requirements report and the guided fix, the GUI end of the
    CLI's parity); the order between the first two holds."""
    from PySide6.QtWidgets import QGroupBox

    from type_as_you_speak import gui_pages

    page = gui_pages.SystemPage()
    try:
        layout = page.layout()
        sections = [
            layout.itemAt(i).widget()
            for i in range(layout.count())
            if layout.itemAt(i).widget() is not None
        ]
        titles = [s.title() for s in sections if isinstance(s, QGroupBox)]
        assert titles == [
            "Desktop",
            "Background audio while dictating",
            "Typing input",
            "Diagnostics",
        ]
    finally:
        page.deleteLater()


# ---- delivery controls (#468) ----------------------------------------------------


def test_replace_at_end_control_exists_on_by_default_with_tip(standalone):
    from type_as_you_speak import gui_data

    standalone.reload()
    # The end-of-session replacement is on by default (D3): the final
    # transcript silently replaces the dictated span.
    replace = standalone._fields["replace_at_end"]
    assert replace.isChecked() is True
    assert standalone._tips.get(replace) == gui_data.TIPS["replace_at_end"]


def test_copy_on_end_control_exists_on_by_default_with_tip(standalone):
    from type_as_you_speak import gui_data

    standalone.reload()
    # #1030: the end-of-session clipboard copy is on by default — the
    # clipboard carries the final transcript unless the user opts out.
    copy_end = standalone._fields["copy_on_end"]
    assert copy_end.isChecked() is True
    assert standalone._tips.get(copy_end) == gui_data.TIPS["copy_on_end"]


def test_the_end_of_session_group_is_named_for_the_moment(standalone):
    """#1030: moment, not mechanism — the group that owns the
    end-of-session behaviour (replace-at-end and copy-on-end) is named
    for the moment the user experiences it, not the plumbing."""
    from PySide6.QtWidgets import QGroupBox

    standalone.reload()
    page = standalone._pages["typing_stability"]
    titles = [group.title() for group in page.findChildren(QGroupBox)]
    assert "When dictation ends" in titles, (
        f"the end-of-session group is not named for the moment: {titles}"
    )


# ---- text cleanup controls (#454) ------------------------------------------------


def test_cleanup_controls_exist_on_by_default_with_tips(standalone):
    from type_as_you_speak import gui_data

    standalone.reload()
    # The master switch is on by default (#1078): fillers and self-
    # corrections are tidied unless the user turns the pass off.
    assert standalone._fields["cleanup_text"].isChecked() is True
    # The fillers area shows the conservative defaults; the rules area
    # shows the worked sample lines the same way (#865) — active values,
    # active now that cleanup is on by default.
    assert standalone.fillers_area.toPlainText() == "um\nuh\nerm"
    assert standalone.rules_area.toPlainText() == (
        "drop-after: oops\nkeep-after: I mean\nkeep-after: no wait"
    )
    # Every new control carries its help tip, like the rest of the page.
    widgets = {
        "cleanup_text": standalone._fields["cleanup_text"],
        "cleanup_fillers": standalone.fillers_area,
        "cleanup_fillers_file": standalone._fields["cleanup_fillers_file"],
        "cleanup_rules": standalone.rules_area,
        "cleanup_rules_file": standalone._fields["cleanup_rules_file"],
    }
    for key, widget in widgets.items():
        assert standalone._tips.get(widget) == gui_data.TIPS[key], key


def test_cleanup_controls_stay_live_under_the_torch_engines(standalone):
    # Cleanup acts on committed text, not on the decode: engine-agnostic,
    # so unlike the hotwords row nothing here greys out (#454).
    standalone._eng_btns["granite"].setChecked(True)
    for widget in (
        standalone._fields["cleanup_text"],
        standalone.fillers_area,
        standalone._fields["cleanup_fillers_file"],
        standalone.rules_area,
        standalone._fields["cleanup_rules_file"],
    ):
        assert widget.isEnabled()
    standalone._eng_btns["whisper"].setChecked(True)


def test_replacement_controls_exist_empty_by_default_with_tips(standalone):
    from type_as_you_speak import gui_data

    standalone.reload()
    # An empty table is off — the area starts empty.
    assert standalone.replacements_area.toPlainText() == ""
    # The file entry comes pre-filled with the natural home next to settings.
    assert standalone._fields["replacements_file"].text().endswith("replacements.txt")
    # Both new controls carry their help tip, like the rest of the page.
    widgets = {
        "replacements": standalone.replacements_area,
        "replacements_file": standalone._fields["replacements_file"],
    }
    for key, widget in widgets.items():
        assert standalone._tips.get(widget) == gui_data.TIPS[key], key


def test_replacement_controls_stay_live_under_the_torch_engines(standalone):
    # Replacements act on committed text like the rest of the corrections —
    # engine-agnostic, so nothing here greys out under granite/parakeet
    # (#457).
    standalone._eng_btns["granite"].setChecked(True)
    for widget in (
        standalone.replacements_area,
        standalone._fields["replacements_file"],
    ):
        assert widget.isEnabled()
    standalone._eng_btns["whisper"].setChecked(True)


def test_corrections_examples_are_concrete_and_true(standalone):
    """#826 (user request 2026-12-28): the Cleanup rules and Replacements
    areas spoke in abstract grammar only — "<phrase>", "from => to" — so a
    first-time user had to mentally run the pass. They now carry worked
    before→after examples: concrete phrases in the placeholder, a full
    example in the help tip. This test pins copy and behaviour together —
    every example the surfaces show must be true of the real pass."""
    from type_as_you_speak import gui_data, text

    standalone.reload()
    # The placeholders name real phrases, not <phrase> tokens.
    rules_ph = standalone.rules_area.placeholderText()
    repl_ph = standalone.replacements_area.placeholderText()
    assert "<phrase>" not in rules_ph
    assert "drop-after: the bold" in rules_ph
    assert "keep-after: I mean" in rules_ph
    assert "teh => the" in repl_ph
    # The tips carry the worked examples ...
    tips = gui_data.TIPS["cleanup_rules"]
    assert "let's go the bold part" in tips
    assert "the red one, I mean the blue" in tips
    repl_tips = gui_data.TIPS["replacements"]
    assert "I saw teh cat" in repl_tips
    # ... and the real functions reproduce them exactly, so the copy can
    # never drift from the behaviour.
    assert (
        text.cleanup_dictation(
            "let's go the bold part", [], [("drop-after", "the bold")]
        )
        == "let's go"
    )
    assert (
        text.cleanup_dictation(
            "the red one, I mean the blue", [], [("keep-after", "I mean")]
        )
        == "the blue"
    )
    assert text.apply_replacements("I saw teh cat", [("teh", "the")]) == "I saw the cat"


# ---- voice-command controls (#430) ------------------------------------------------


def test_voice_command_controls_exist_off_by_default_with_tips(standalone):
    from type_as_you_speak import gui_data

    standalone.reload()
    # The opt-in decision (#968): after #430 desktop QA the matcher is off
    # by default — the toggle is how you turn it on.
    commands_cb = standalone._fields["voice_commands"]
    assert commands_cb.isChecked() is False
    # The file entry comes pre-filled with the natural home next to settings.
    assert (
        standalone._fields["voice_commands_file"].text().endswith("voice-commands.txt")
    )
    # Both controls carry their help tip, like the rest of the page.
    widgets = {
        "voice_commands": commands_cb,
        "voice_commands_file": standalone._fields["voice_commands_file"],
    }
    for key, widget in widgets.items():
        assert standalone._tips.get(widget) == gui_data.TIPS[key], key


def test_voice_command_controls_stay_live_under_the_torch_engines(standalone):
    # Voice commands act on committed text before injection, like the rest
    # of the corrections — engine-agnostic, so nothing here greys out under
    # granite/parakeet (#430).
    standalone._eng_btns["granite"].setChecked(True)
    for widget in (
        standalone._fields["voice_commands"],
        standalone._fields["voice_commands_file"],
    ):
        assert widget.isEnabled()
    standalone._eng_btns["whisper"].setChecked(True)


# ---- corrections line contracts (#463) -----------------------------------------


def _stub_corrections_config(monkeypatch, updates):
    """Point the window at a deterministic config: DEFAULTS plus the updates
    (a real load would read the environment and any user file). The engine
    argument is accepted and ignored — reload() calls with none, the save
    side passes the selected engine (#874: it reads the engine's floating
    cadence default through the same load), and the determinism here is the
    config content, not the call shape."""
    from type_as_you_speak import config, gui_settings

    base = {
        k: (list(v) if isinstance(v, list) else v) for k, v in config.DEFAULTS.items()
    }
    base.update(updates)
    monkeypatch.setattr(gui_settings, "load_config", lambda engine=None: dict(base))


def test_rules_and_replacements_editors_keep_mid_line_hashes(
    standalone, monkeypatch, tmp_path
):
    # #463: the cleanup-rule and replacement parsers treat only a leading '#'
    # as a comment; the editors must show whole lines, or merely displaying
    # the list truncates a phrase like 'C# => C Sharp'.
    rules_file = tmp_path / "cleanup-rules.txt"
    repl_file = tmp_path / "replacements.txt"
    hw_file = tmp_path / "hotwords.txt"
    rules_file.write_text("# a comment\nkeep-after: C# and F#\n", encoding="utf-8")
    repl_file.write_text("# a comment\nC# => C Sharp\n", encoding="utf-8")
    hw_file.write_text("C#\n", encoding="utf-8")
    _stub_corrections_config(
        monkeypatch,
        {
            "cleanup_rules": ["drop-after: inline"],
            "cleanup_rules_file": str(rules_file),
            "replacements": [],
            "replacements_file": str(repl_file),
            "hotwords": "",
            "hotwords_file": str(hw_file),
        },
    )
    standalone.reload()

    # Inline entries come first; file lines stay whole; comments stay out.
    assert standalone.rules_area.toPlainText() == (
        "drop-after: inline\nkeep-after: C# and F#"
    )
    assert standalone.replacements_area.toPlainText() == "C# => C Sharp"
    # The hotwords contract is deliberately unchanged: the runtime cuts at
    # ANY '#', and the editor shows what the runtime actually uses.
    assert standalone.hw_area.toPlainText() == "C"


def test_save_names_the_stable_launcher_in_the_autostart_entry(
    standalone, monkeypatch, tmp_path
):
    # #565 at the real caller: saving with the tray visible writes the
    # autostart entry through autostart.enable, which must prefer the
    # stable ~/.local/bin/tays over the running interpreter. #1061: the
    # tray is applied only when it moves, so the toggle walks off and back
    # on — the on-save is the one that writes the entry.
    launcher = tmp_path / ".local" / "bin" / "tays"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)
    monkeypatch.setattr(standalone, "_launch_tray", lambda: None)
    monkeypatch.setattr(standalone, "_apply_dictation_key", lambda: None)
    # The reload baseline is on (the default); off-then-on is a real move.
    standalone._fields["tray_visible"].setChecked(False)
    standalone.save()
    standalone._fields["tray_visible"].setChecked(True)
    standalone.save()
    entry = (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").read_text(
        encoding="utf-8"
    )
    assert f'Exec="{launcher}" tray --detach' in entry


def test_reopen_then_save_round_trip_keeps_mid_line_hash_lines(
    standalone, monkeypatch, tmp_path
):
    # #463: reopening Settings and pressing Save without editing anything must
    # not corrupt a corrections file whose phrase contains '#'.
    repl_file = tmp_path / "replacements.txt"
    original = "# a comment\nC# => C Sharp\num =>\n"
    repl_file.write_text(original, encoding="utf-8")
    _stub_corrections_config(
        monkeypatch,
        {
            "replacements": [],
            "replacements_file": str(repl_file),
        },
    )
    # The tray/key side effects are orthogonal to the file round trip.
    monkeypatch.setattr(standalone, "_apply_tray_visible", lambda: None)
    monkeypatch.setattr(standalone, "_apply_dictation_key", lambda: None)
    standalone.reload()
    assert standalone.replacements_area.toPlainText() == "C# => C Sharp\num =>"

    standalone.save()

    # The file keeps its header and every whole line — unchanged here, since
    # nothing was edited.
    assert repl_file.read_text(encoding="utf-8") == original
    # The parsers see the same rules the editor showed.
    from type_as_you_speak import config

    pairs, bad = config.replacement_entries([], original)
    assert pairs == [("C#", "C Sharp"), ("um", "")]
    assert bad == 0
    # Reopening shows the same fixed point.
    standalone.reload()
    assert standalone.replacements_area.toPlainText() == "C# => C Sharp\num =>"


def test_reset_to_defaults_backs_up_then_reloads(standalone, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from type_as_you_speak import config, gui_settings

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('model_name = "tiny.en"\n')
    monkeypatch.setattr(
        gui_settings.QMessageBox,
        "question",
        lambda *a, **k: QMessageBox.StandardButton.Yes,
    )
    standalone.reset_to_defaults()
    assert 'model_name = "tiny.en"' not in path.read_text()
    backups = list(path.parent.glob("config.toml.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_text() == 'model_name = "tiny.en"\n'


def test_reset_to_defaults_cancelled_changes_nothing(standalone, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from type_as_you_speak import config, gui_settings

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('model_name = "tiny.en"\n')
    monkeypatch.setattr(
        gui_settings.QMessageBox,
        "question",
        lambda *a, **k: QMessageBox.StandardButton.No,
    )
    standalone.reset_to_defaults()
    assert path.read_text() == 'model_name = "tiny.en"\n'
    assert not list(path.parent.glob("config.toml.bak-*"))


def test_lifecycle_controller_owns_the_window_surface(standalone):
    """#701: the window HOLDS the lifecycle controller and routes every
    historical name to it at call time — the delegate surface is
    complete, the captured widget references ARE the window's widgets,
    and the job/repo state lives on the controller (the window's
    historical names forward to it)."""
    from type_as_you_speak.gui_lifecycle import SettingsLifecycleController

    lc = standalone._lifecycle
    for name in SettingsLifecycleController.HOST_FACING:
        assert callable(getattr(standalone, name)), name
    for name in (
        "model_slider",
        "dl_btn",
        "install_btn",
        "cleanup_dl_btn",
        "model_label",
        "lang_combo",
        "input_combo",
    ):
        assert getattr(lc, name) is getattr(standalone, name), name
    sentinel = object()
    standalone._download = sentinel
    assert lc._download is sentinel
    standalone._download = None
    standalone._cohere_repo = "example/asr"
    assert lc._cohere_repo == "example/asr"
    standalone._cohere_repo = None


def test_a_renamed_widget_fails_the_window_build(gui_env, monkeypatch):
    """#701: the controller captures its widget references at
    construction — a builder that stops assigning one fails the window
    build loudly, right here, instead of silently breaking a lifecycle
    method at some later tick (the mixin's failure mode).

    Embedded: the partial window must not leave a LIVE StatusPanel
    timer behind — a 1s timer still ticking after this test could
    deliver a status-line refresh to a window that never finished
    building, during some LATER test's event loop (#701 review). The
    embedded path builds no panel, so the partial window is inert."""
    from type_as_you_speak import gui_settings
    from type_as_you_speak.gui_settings_pages import ModelPage

    monkeypatch.setattr(ModelPage, "_model_rows", lambda self, f: None)
    with pytest.raises(AttributeError):
        gui_settings.SettingsWindow(embedded=True)


def test_every_greyed_control_declares_its_registry_key(standalone):
    """#752: the grey-out rule has one source — config.ENGINE_SCOPE. Every
    scope-registered control declares the config key its scope comes from,
    and the two sets are equal: a registry key with no control or a control
    with no registry entry both fail here."""
    from type_as_you_speak import config

    declared = {key for key, _ in standalone._scope_widgets}
    assert declared == set(config.ENGINE_SCOPE), (
        f"unwired scope keys: {sorted(set(config.ENGINE_SCOPE) - declared)}; "
        f"undeclared controls: {sorted(declared - set(config.ENGINE_SCOPE))}"
    )
    for key, widget in standalone._scope_widgets:
        assert widget is not None, key


def test_every_file_row_stacks_the_field_above_the_buttons(standalone):
    """#1077: each corrections file row keeps its path field on its own
    full-width line with Browse / Open in editor below it — a vertical
    stack, not the old horizontal squeeze that chopped the path. All six
    rows ride the one _file_row builder, so the shape is pinned per row."""
    from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

    corrections = standalone.page("corrections")

    def all_layouts(lay):
        yield lay
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item is None:
                continue
            sub = item.layout()
            if sub is not None:
                yield from all_layouts(sub)
            child = item.widget()
            if child is not None and child.layout() is not None:
                yield from all_layouts(child.layout())

    def row_of(field):
        for lay in all_layouts(corrections.layout()):
            for i in range(lay.count()):
                item = lay.itemAt(i)
                if item is not None and item.widget() is field:
                    return lay
        return None

    for key in (
        "hotwords_file",
        "hallucination_tails_file",
        "cleanup_fillers_file",
        "cleanup_rules_file",
        "replacements_file",
        "voice_commands_file",
    ):
        field = standalone._fields[key]
        row = row_of(field)
        assert row is not None, f"{key}: no containing row layout"
        assert isinstance(row, QVBoxLayout), f"{key}: the row must stack vertically"
        assert row.itemAt(0).widget() is field, f"{key}: the field is the first line"
        btns = row.itemAt(1).layout()
        assert isinstance(btns, QHBoxLayout), f"{key}: the buttons form the second line"
        buttons = [
            btns.itemAt(i).widget()
            for i in range(btns.count())
            if btns.itemAt(i).widget() is not None
        ]
        assert len(buttons) == 2, f"{key}: Browse + Open in editor below the field"


def test_the_hotwords_file_row_greys_its_nested_buttons(standalone):
    """#1077: the row's buttons nest a level below the field, but the #752
    scope registry reaches them — under granite they grey out with the
    field, not the field alone."""
    from PySide6.QtWidgets import QPushButton

    hotwords_file = [
        w for key, w in standalone._scope_widgets if key == "hotwords_file"
    ]
    assert len(hotwords_file) == 3, "the field and both buttons are registered"
    assert sum(isinstance(w, QPushButton) for w in hotwords_file) == 2
    standalone._eng_btns["granite"].setChecked(True)
    try:
        for w in hotwords_file:
            assert not w.isEnabled()
    finally:
        standalone._eng_btns["whisper"].setChecked(True)


def test_cadence_spin_follows_the_engine_default(standalone, monkeypatch, tmp_path):
    """#752: with no explicit user key, the cadence spin shows the selected
    engine's default — cohere's provisional bundle spaces its costlier
    rounds further apart. An explicit key is the user's choice and never
    moves with the engine."""
    from type_as_you_speak import config

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = config.user_config_path()
    path.parent.mkdir()
    path.write_text('engine = "whisper"\n')
    standalone._eng_btns["whisper"].setChecked(True)
    standalone.reload()
    spin = standalone._fields["transcribe_every_s"]
    assert spin.value() == config.DEFAULTS["transcribe_every_s"]
    standalone._eng_btns["cohere"].setChecked(True)
    assert spin.value() == 1.2
    standalone._eng_btns["whisper"].setChecked(True)
    assert spin.value() == config.DEFAULTS["transcribe_every_s"]
    # an explicit user key survives the engine switch
    path.write_text('engine = "whisper"\ntranscribe_every_s = 2.0\n')
    standalone.reload()
    assert spin.value() == 2.0
    standalone._eng_btns["cohere"].setChecked(True)
    assert spin.value() == 2.0


def test_teardown_shutdown_runs_even_if_the_timer_stop_raises(standalone, monkeypatch):
    # #803: the monitor's old closeEvent swallowed everything around the
    # embedded window's timer stop and download shutdown — a raising stop
    # could skip the shutdown. teardown()'s ordering makes the skip
    # impossible: the shutdown runs whatever the stop does, and the
    # failure stays visible instead of being swallowed.
    calls = []
    monkeypatch.setattr(
        standalone._lifecycle, "shutdown_downloads", lambda: calls.append("shutdown")
    )

    class _RaisingTimer:
        def stop(self):
            raise RuntimeError("timer stop failed")

    monkeypatch.setattr(standalone, "_timer", _RaisingTimer())
    with pytest.raises(RuntimeError):
        standalone.teardown()
    assert calls == ["shutdown"], "the shutdown must not be skipped"


def test_construction_is_silent_and_the_idle_status_lands(
    gui_env, destroy_window, capfd
):
    """#888: the idle_status double honours the production contract — the
    status emit lands on the event loop after construction, never
    synchronously inside StatusPanel.__init__. Pre-fix the synchronous
    emit reached the window's status_line delegate before the lifecycle
    controller existed, and PySide6 printed an AttributeError traceback
    per window: captured-stderr noise that dragged an unrelated traceback
    into every failing GUI test, with the label's setText never running.
    """
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_settings

    # Constructed in the body, not a fixture: the point of the pin is what
    # construction writes to stderr, and capfd must be active for all of
    # it (fixture-instantiation order would make that a silent contract).
    win = gui_settings.SettingsWindow()
    try:
        win._timer.stop()
        QApplication.instance().processEvents()  # the deferred emit lands here
        _, err = capfd.readouterr()
        assert "_lifecycle" not in err
        # The emit still does its job: the bar shows the idle status line,
        # formatted by the controller that exists by now.
        assert "Stopped" in win._status.status_label.text()
    finally:
        destroy_window(win)


def test_unexpected_save_exception_fails_fast_instead_of_hanging(
    standalone, monkeypatch
):
    """#889: an unexpected exception in the save path used to open a modal
    nobody can close in the offscreen suite — the one-second failure became
    an unbounded, reportless hang (45 minutes before a /proc wchan read
    located it). The conftest guard fails the test with the dialog's text
    instead."""
    from type_as_you_speak import gui_settings

    # The concrete instance that found the trap (#874): a zero-argument
    # load_config double where the save side passes the engine.
    monkeypatch.setattr(gui_settings, "load_config", lambda: {})
    with pytest.raises(AssertionError) as excinfo:
        standalone.save()
    message = str(excinfo.value)
    assert "QMessageBox.critical" in message
    assert "Save failed" in message  # the dialog's title
    assert "Could not prepare settings." in message  # the dialog's text


def test_a_broken_config_rises_a_callout_and_a_fixed_file_stands_it_down(standalone):
    """#1072: the broken file's callouts — no popup: one row per setting
    that could not be read, rising beside the affected control and naming
    what the config specifies, what is valid and where (the maintainer's
    shape: "the valid values are x and y, your config specifies z"; the
    row sits with its control, not at the page's top), and a file that
    parses again stands them down. #896's dialog is superseded by these
    rows plus back-up-then-write (pinned in test_gui_save.py and
    test_gui_autosave.py)."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'engine = \ndevice = cuda\nduck_volume_pct = "loud"\nbad [ =\n',
        encoding="utf-8",
    )
    standalone.reload()
    model = standalone._pages["model"]
    # The engine's row: the registry's valid set, the empty value said
    # plainly, the line named.
    eng = standalone._problem_callouts["engine"]
    assert not eng.isHidden()
    text = eng.text()
    assert "engine: valid values are" in text
    assert "whisper" in text
    assert "leaves it empty" in text
    assert "(line 1)" in text
    # Placement: below the WHOLE engine row, as a form row right after
    # it — beside the affected control, not at the page's top and not
    # inside one of the column's rows.
    form = model.layout()

    def holds_widget(lay, target):
        for j in range(lay.count()):
            it = lay.itemAt(j)
            if it is None:
                continue
            wd = it.widget()
            if wd is not None and wd is target:
                return True
            sub = it.layout()
            if sub is not None and holds_widget(sub, target):
                return True
        return False

    last_eng = list(standalone._eng_btns.values())[-1]
    eng_item = None
    for i in range(form.count()):
        sub = form.itemAt(i).layout()
        if sub is not None and holds_widget(sub, last_eng):
            eng_item = i
            break
    assert eng_item is not None, "no engine column found on the model page"
    callout_item = None
    for i in range(form.count()):
        if form.itemAt(i).widget() is eng:
            callout_item = i
            break
    assert callout_item is not None, "the engine callout is not a form row"
    assert (
        form.getItemPosition(callout_item)[0] == form.getItemPosition(eng_item)[0] + 1
    )
    # The device's row: the Device row's own option set, the missing
    # quotes named.
    dev = standalone._problem_callouts["device"]
    assert "device: valid values are auto, cuda, rocm, cpu" in dev.text()
    assert "(line 2)" in dev.text()
    # A setting on another page rises beside its own control: the duck
    # row's callout shares the field's parent (the Desktop group box),
    # not the page.
    duck = standalone._problem_callouts["duck_volume_pct"]
    assert "duck_volume_pct: expected a whole number" in duck.text()
    assert '"loud"' in duck.text()
    assert "(line 3)" in duck.text()
    assert duck.parentWidget() is standalone._fields["duck_volume_pct"].parentWidget()
    assert duck.parentWidget() is not model
    # The unattributable line: the landing page's top row.
    top = standalone._problem_top_callouts[model]
    assert "Line 4 could not be read" in top.text()
    assert not top.isHidden()
    # A file that parses stands the rows down.
    path.write_text('engine = "whisper"\n', encoding="utf-8")
    standalone.reload()
    for label in list(standalone._problem_callouts.values()) + [top]:
        assert label.isHidden()


def test_a_newly_risen_callout_is_scrolled_into_view(standalone):
    """#1198: the callout rises beside its control and the view follows
    it — a user scrolled elsewhere still sees the guidance the moment it
    rises. A callout that merely persists stays put: the second reload
    leaves the view where the user put it."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "whispera"\n', encoding="utf-8")
    standalone.resize(700, 420)
    scr = QScrollArea()
    scr.setWidgetResizable(True)
    scr.setWidget(standalone)
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(scr)
    host.resize(700, 420)
    host.show()
    QApplication.processEvents()
    standalone.reload()
    QApplication.processEvents()
    eng = standalone._problem_callouts["engine"]
    pos = eng.mapTo(scr.viewport(), QPoint(0, 0))
    assert pos.y() >= 0, "the risen callout is above the viewport"
    assert pos.y() + eng.height() <= scr.viewport().height(), (
        "the risen callout is below the viewport"
    )
    # The view follows the user from here: a reload with the file
    # unchanged scrolls nothing.
    bar = scr.verticalScrollBar()
    bar.setValue(bar.maximum())
    QApplication.processEvents()
    standalone.reload()
    QApplication.processEvents()
    assert bar.value() == bar.maximum()


def test_an_unknown_engine_value_rises_a_callout_on_a_clean_file(standalone):
    """#1072: the file parses, but "coherae" names no engine the app can
    honour — the resolution would fall back to whisper in silence (the
    warnings channel's position-only note is the only other signal). The
    callout says it on screen instead: the valid values, what the config
    specifies, and where. The maintainer's report: 'i changed the engine
    to engine = "coherae" but got no callout'."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "coherae"\n', encoding="utf-8")
    standalone.reload()
    # The app runs on the fallback — the callout explains the substitution.
    eng_callout = standalone._problem_callouts.get("engine")
    assert eng_callout is not None, "no engine callout on an unknown value"
    assert not eng_callout.isHidden()
    text = eng_callout.text()
    assert "engine: valid values are" in text
    # The registry's order is registration order, not a contract — pin
    # the SET, not the sequence.
    clause = text.split("valid values are ")[1].split(" — your config")[0]
    assert set(clause.split(", ")) == {"whisper", "granite", "parakeet", "cohere"}
    assert "coherae" in text  # what the config specifies
    assert "(line 1)" in text
    # A value the app can honour stands the row down.
    path.write_text('engine = "cohere"\n', encoding="utf-8")
    standalone.reload()
    assert eng_callout.isHidden()


def test_the_engine_callout_re_derives_for_a_later_mistake(standalone):
    # #1160: the callout re-derives from the CURRENT config on every reload
    # — one message per current problem, not the first one seen. A later,
    # different invalid engine replaces the callout's text instead of the
    # first message lingering while the config moves on.
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "granite2"\n', encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts.get("engine")
    assert callout is not None and not callout.isHidden()
    assert "granite2" in callout.text()
    # A LATER, different invalid value re-derives the callout.
    path.write_text('engine = "coehare"\n', encoding="utf-8")
    standalone.reload()
    assert "coehare" in callout.text(), "the callout kept the first message"
    assert "granite2" not in callout.text()


def test_a_hand_created_config_rises_a_callout_without_a_save(standalone):
    # #1160: a fresh install's first run — the window opened before
    # config.toml existed, so the watcher watched the directory, not the
    # file (addPath on an absent path is a no-op). The user hand-creates
    # the file with an invalid engine; the directory watch detects the
    # creation, the window reloads, and the callout rises without any save
    # establishing the watch first. A later hand edit re-derives it — the
    # watch moved onto the file, so every external edit reloads.
    from type_as_you_speak import config

    path = config.user_config_path()
    assert not path.is_file(), "the fresh-install premise: no config yet"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "coehare"\n', encoding="utf-8")
    wait_until(lambda: "engine" in standalone._problem_callouts)
    callout = standalone._problem_callouts["engine"]
    assert not callout.isHidden()
    assert "coehare" in callout.text()
    path.write_text('engine = "whispera"\n', encoding="utf-8")
    wait_until(lambda: "whispera" in callout.text())
    assert "coehare" not in callout.text(), "the callout kept the first message"


# ---- one setting-validation layer every control shares (#1080) --------------


def test_an_out_of_range_spinner_rises_a_callout_naming_the_range(standalone):
    """#1080: cpu_threads = 80 sits outside the spinner's 1-32 range. The
    display clamps to 32 in silence today — the callout says what the valid
    range is and what the config specifies, beside the control (the #1072
    mechanism + placement). One shared layer keyed on widget type: the
    spinner checks its own range, no per-setting handler."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cpu_threads = 80\n", encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts.get("cpu_threads")
    assert callout is not None, "no cpu_threads callout on an out-of-range value"
    assert not callout.isHidden()
    text = callout.text()
    assert "cpu_threads" in text
    # The valid range and the config's value are both named.
    assert "1" in text and "32" in text
    assert "80" in text
    assert "(line 1)" in text
    # A value inside the range stands the row down.
    path.write_text("cpu_threads = 8\n", encoding="utf-8")
    standalone.reload()
    assert callout.isHidden()


def test_a_cohere_model_outside_the_family_vocabulary_rises_a_callout(standalone):
    """#1083 QA walk #3: cohere_model = "2.0-nsano" fell back to the first
    notch in silence — the slider's open-vocabulary exemption was written
    for whisper (any faster-whisper Hub name is legitimate), but cohere's
    bare-name set is the product's own two weights plus the owner/repo
    escape. The callout names the valid values, the escape and the line,
    beside the picker; a known size or a full owner/repo id stands it
    down."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "cohere"\ncohere_model = "2.0-nsano"\n', encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts.get("cohere_model")
    assert callout is not None, "no cohere_model callout on an unknown size"
    assert not callout.isHidden()
    text = callout.text()
    assert "cohere_model" in text
    assert "2.0-nano" in text and "2.0" in text  # the family's valid set
    assert "owner/repo" in text  # the open escape is named too
    assert "2.0-nsano" in text  # what the config specifies
    assert "(line 2)" in text
    # A size the load path WOULD honour stands the row down.
    path.write_text('engine = "cohere"\ncohere_model = "2.0"\n', encoding="utf-8")
    standalone.reload()
    assert callout.isHidden()
    # So does a full owner/repo Hub id (the family's documented escape).
    path.write_text(
        'engine = "cohere"\ncohere_model = "someone/cohere-model"\n', encoding="utf-8"
    )
    standalone.reload()
    assert callout.isHidden()


def test_the_model_picker_family_checks_every_member(standalone):
    """#1083 QA walk #3: one implementation for the family — granite's
    single weight closes its bare-name set the same way cohere's does, so
    the callout and the valid set come from the one home the picker and
    the validation layer both read."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('engine = "granite"\ngranite_model = "470x"\n', encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts.get("granite_model")
    assert callout is not None, "no granite_model callout on an unknown size"
    assert not callout.isHidden()
    text = callout.text()
    assert "granite_model" in text
    assert "470m" in text and "owner/repo" in text
    assert "470x" in text
    assert "(line 2)" in text


def test_an_off_slider_whisper_name_stays_exempt_from_the_validation_layer(
    standalone,
):
    """#1083 QA walk #3: whisper's model_name is NOT in the picker family —
    any faster-whisper Hub name is legitimate, so a name the Hub does not
    carry is the Download/Verify path's to surface (the maintainer's
    "error as expected"), never this layer's callout."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('model_name = "medium2.en"\n', encoding="utf-8")
    standalone.reload()
    assert standalone._problem_callouts.get("model_name") is None


def test_the_user_s_edit_stands_the_widget_callout_down(standalone):
    """#1083 QA walk #4: "when i switched to something from the dropdown
    the callout doesn't disappear" — the row outlived the edit that
    resolved it. The edit hook re-derives through the validation layer's
    own check: a resolved defect stands its callout down at once, the one
    hook for every widget family (the dropdown's option set, the
    spinner's range)."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('appearance = "ayu-lightd"\ncpu_threads = 80\n', encoding="utf-8")
    standalone.reload()
    combo = standalone._fields["appearance"]
    callout = standalone._problem_callouts.get("appearance")
    assert callout is not None and not callout.isHidden()
    idx = next(i for i in range(combo.count()) if combo.itemData(i) == "dark")
    combo.setCurrentIndex(idx)
    assert callout.isHidden(), "the callout outlived the edit that resolved it"
    # The same hook for the spinner family: a value inside the range
    # resolves the range problem at once.
    spin_callout = standalone._problem_callouts.get("cpu_threads")
    assert spin_callout is not None and not spin_callout.isHidden()
    standalone._fields["cpu_threads"].setValue(8)
    assert spin_callout.isHidden()


def test_an_unknown_appearance_theme_rises_a_callout_naming_the_themes(standalone):
    """#1080: appearance = "ayu-lightd" names no theme. The combo falls back
    to System Default in silence today — the callout names the valid
    themes and what the config specifies. The combo library checks the
    option set the combo itself carries (its item data)."""
    from type_as_you_speak import config, gui_wave

    assert "ayu-lightd" not in gui_wave.THEMES  # the premise of the report
    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('appearance = "ayu-lightd"\n', encoding="utf-8")
    try:
        standalone.reload()
        callout = standalone._problem_callouts.get("appearance")
        assert callout is not None, "no appearance callout on an unknown theme"
        assert not callout.isHidden()
        text = callout.text()
        assert "appearance" in text
        assert "ayu-lightd" in text  # what the config specifies
        # A real theme is named among the valid values.
        assert "dracula" in text
        assert "(line 1)" in text
        # A theme the app can honour stands the row down.
        path.write_text('appearance = "dracula"\n', encoding="utf-8")
        standalone.reload()
        assert callout.isHidden()
    finally:
        # The reload applied the theme in-process (#830): leave no cache
        # behind for other tests (this file's convention).
        gui_wave.set_appearance(None)


def test_a_clean_file_rises_no_widget_validation_callout(standalone):
    """#1080: the shared layer is silent when every value is representable —
    the callout exists for the defect, not as standing chrome."""
    from type_as_you_speak import config, gui_wave

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('cpu_threads = 8\nappearance = "dracula"\n', encoding="utf-8")
    try:
        standalone.reload()
        assert "cpu_threads" not in standalone._problem_callouts
        assert "appearance" not in standalone._problem_callouts
    finally:
        gui_wave.set_appearance(None)  # leave no cache behind for other tests


def test_the_validation_library_stays_in_its_lane(standalone):
    """#1080: the one library per widget family stays in its lane. A value
    that is not a number is the config layer's type salvage (#1072), an
    empty combo value is an absent value (the default applies, nothing is
    mis-specified), and edit-lifting is wired once per widget — a second
    reload on the same bad value (the file watcher's path) does not
    double-wire the control."""
    from type_as_you_speak import config, gui_wave

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    spin = standalone._fields["cpu_threads"]
    combo = standalone._fields["appearance"]
    assert standalone._widget_value_problem("cpu_threads", spin, "lots") is None
    assert standalone._widget_value_problem("appearance", combo, "") is None
    assert standalone._widget_value_problem("appearance", combo, "  ") is None
    path.write_text('appearance = "ayu-lightd"\n', encoding="utf-8")
    try:
        standalone.reload()
        standalone.reload()  # the watcher's path: same value, second pass
        assert len(standalone._unrep_edit_wired) == 1  # wired once, not twice
        assert not standalone._problem_callouts["appearance"].isHidden()
    finally:
        gui_wave.set_appearance(None)


def test_an_unknown_language_code_rises_a_callout_naming_the_matrix(standalone):
    """#1080: language = "enf" names no language in the engine's matrix.
    The row is editable, but its items are the vocabulary — the active
    engine's matrix, swapped per engine — so a loaded value outside them
    is the same defect family: the callout names the codes and what the
    config specifies, and a code in the matrix stands the row down."""
    from type_as_you_speak import config

    path = config.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('language = "enf"\n', encoding="utf-8")
    standalone.reload()
    callout = standalone._problem_callouts.get("language")
    assert callout is not None, "no language callout on an unknown code"
    assert not callout.isHidden()
    assert "enf" in callout.text()
    assert "(line 1)" in callout.text()
    path.write_text('language = "af"\n', encoding="utf-8")
    standalone.reload()
    assert callout.isHidden()


# ---- one UI language (#992): the settings family wears the register -------


def _assert_register(sheet, what):
    """The designed register's chrome, every state — the one language
    every raised action control wears (#992)."""
    assert "border-radius: 8px" in sheet, f"{what} lost the radius"
    assert "padding: 6px 14px" in sheet, f"{what} lost the padding"
    for state in (":hover", ":focus", ":checked", ":pressed", ":disabled"):
        assert state in sheet, f"{what} lacks the {state} state"


def test_the_settings_action_row_wears_the_register(standalone):
    """#992/#1026: Reset to defaults / Open config file stop being native
    holdouts — the settings action row wears the designed register (the
    panel step, the stroke border, the radius and the padding, every
    state) like the Live row always did. (#1026: Save and Revert left
    the row — auto-save and the file watcher took their jobs.)"""
    from type_as_you_speak import gui_wave

    t = gui_wave.current_palette()
    for btn in (
        standalone.reset_btn,
        standalone.open_btn,
    ):
        sheet = btn.styleSheet()
        assert t["panel"] in sheet, f"{btn.text()!r} wears no panel step"
        assert t["stroke"] in sheet, f"{btn.text()!r} wears no stroke border"
        assert t["ink"] in sheet, f"{btn.text()!r}'s word rides the ink"
        _assert_register(sheet, btn.text())


def test_the_settings_page_actions_wear_the_register(standalone):
    """#992: the rest of the settings family — the bug report, the
    model row's Install/Download, the cleanup model's Download and the
    file rows' Browse/Open in editor — wear the register too, or the
    window still shows two widget languages."""
    from PySide6.QtWidgets import QPushButton

    from type_as_you_speak import gui_wave

    t = gui_wave.current_palette()
    system_page = standalone.page("system")
    model_page = standalone.page("model")
    corrections_page = standalone.page("corrections")
    controls = [
        system_page.bug_report_button,
        model_page.install_btn,
        model_page.dl_btn,
        model_page.cleanup_dl_btn,
    ]
    # The file rows' Browse/Open in editor are locals of the row builder —
    # find them by their words on the corrections page.
    for word in ("Browse…", "Open in editor"):
        found = [
            b for b in corrections_page.findChildren(QPushButton) if b.text() == word
        ]
        assert found, f"the corrections page has no {word!r} button"
        controls.extend(found)
    for btn in controls:
        sheet = btn.styleSheet()
        assert t["panel"] in sheet, f"{btn.text()!r} wears no panel step"
        assert t["stroke"] in sheet, f"{btn.text()!r} wears no stroke border"
        _assert_register(sheet, btn.text())


def test_the_settings_flip_rewears_the_register(standalone, monkeypatch):
    """#992: the standalone window owns its flip (the embedded window's
    host walks its subtree instead) — a scheme flip re-wears the whole
    register from the new palette, the action row and the pages alike."""
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    dark = gui_wave.current_palette()
    for btn in (
        standalone.reset_btn,
        standalone.open_btn,
        standalone.page("model").install_btn,
    ):
        sheet = btn.styleSheet()
        assert dark["panel"] in sheet, f"{btn.text()!r} kept the light panel"
        assert dark["stroke"] in sheet, f"{btn.text()!r} kept the light stroke"
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    gui_wave.scheme_changed.emit(None)
    light = gui_wave.current_palette()
    assert light["panel"] in standalone.reset_btn.styleSheet()


# ---- the pill link (#1046) --------------------------------------------------


@pytest.fixture
def make_pill_window(gui_env, destroy_window):
    """Build a real SettingsWindow on the isolated config, optionally
    seeded — the seed lands before construction so the reload loads it.
    The window is destroyed at teardown (the make_monitor pattern)."""
    made = []

    def factory(seed: str | None = None):
        from type_as_you_speak import gui_settings

        if seed is not None:
            path = gui_settings.user_config_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(seed, encoding="utf-8")
        win = gui_settings.SettingsWindow()
        made.append(win)
        return win

    yield factory
    for w in made:
        destroy_window(w)


def test_checking_the_pill_checkbox_opens_the_pill(make_pill_window, monkeypatch):
    """#1046: the checkbox is the pill's switch — checking opens the pill
    right away (not only with the next dictation) and the debounce
    persists the choice."""
    from type_as_you_speak import config, lifecycle

    calls: list = []
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    win = make_pill_window()
    check = win._fields["pill_mode"]
    check.setChecked(True)
    assert calls == ["show"], "checking is the switch — it opens the pill now"
    wait_until(lambda: config.load_config().get("pill_mode") is True)


def test_unchecking_the_pill_checkbox_closes_the_pill(make_pill_window, monkeypatch):
    """#1046: clearing the checkbox is the switch's other hand — the pill
    closes right away and the choice persists."""
    from type_as_you_speak import config, lifecycle

    calls: list = []
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    win = make_pill_window("pill_mode = true\n")
    check = win._fields["pill_mode"]
    assert check.isChecked(), "the seeded setting loads into the checkbox"
    check.setChecked(False)
    assert calls == ["stop"], "clearing is the switch — it closes the pill now"
    wait_until(lambda: config.load_config().get("pill_mode") is False)


def test_reload_never_moves_the_pill(make_pill_window, monkeypatch):
    """#1046 with #1028/#1029's lesson: a config reload restores the
    stored state silently — the snoozed pill's checkbox comes back
    checked, and the pill itself stays put (the restore is no choice)."""
    from type_as_you_speak import lifecycle

    calls: list = []
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    win = make_pill_window("pill_mode = true\n")
    assert win._fields["pill_mode"].isChecked()
    win.reload()
    assert calls == [], "a reload is not a choice — the pill stays put"
    assert win._fields["pill_mode"].isChecked()


def test_apply_pill_state_persists_without_acting(make_pill_window, monkeypatch):
    """#1046: the Monitor's Show/Hide button mirrors the pill into the
    setting — the programmatic set carries the guard (no pill action),
    and the write settles immediately: the child the button spawns must
    not read a stale false back and echo it."""
    from type_as_you_speak import config, lifecycle

    calls: list = []
    monkeypatch.setattr(lifecycle, "show_pill", lambda: calls.append("show"))
    monkeypatch.setattr(lifecycle, "stop_pill", lambda: calls.append("stop") or True)
    win = make_pill_window()
    win.apply_pill_state(True)
    assert calls == [], "the guard: a programmatic set is not a choice"
    assert win._fields["pill_mode"].isChecked()
    assert config.load_config().get("pill_mode") is True, "the settle is immediate"


# ---- the KDE pin checkbox (#1029) -----------------------------------------------


def test_the_keep_above_checkbox_is_kde_only(gui_env, destroy_window, monkeypatch):
    """#1029: the checkbox carries the pin preference on KDE — where the
    Monitor's button is hidden — and is not there on any other desktop,
    where the button carries the preference unchanged. The visibility is
    a build-time decision (the desktop does not change mid-session), so
    each window is built under its own pinned env."""
    from type_as_you_speak import gui_settings

    for desktop, kde in (("KDE", True), ("GNOME", False)):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
        monkeypatch.delenv("DESKTOP_SESSION", raising=False)
        win = gui_settings.SettingsWindow()
        try:
            win._timer.stop()
            check = win._fields["keep_above"]
            if kde:
                assert not check.isHidden(), f"KDE must carry the checkbox ({desktop})"
            else:
                assert check.isHidden(), f"non-KDE must not ({desktop})"
        finally:
            destroy_window(win)
