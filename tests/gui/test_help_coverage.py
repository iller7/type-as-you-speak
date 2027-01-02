"""#1025: the help philosophy, enforced by CI.

Every interactive control in the Monitor window and the standalone
settings window must carry a Help-panel entry (hover OR focus — the
same words reach both), or sit on an explicit, reviewed exemption list
below. A new unregistered control fails this suite: the leaks in the
issue (the settings bottom row, Clear's native tooltip, the dead About
rows) cannot come back unnoticed.

Three registries feed the scan, one per widget family — the philosophy
enforced where each family's help stream lives: the settings window's
`_tips` (fields and explicitly registered surfaces), the Monitor's
`_help_targets` (its own row and Live-tab views) and the shared status
panel's `_help_tips` (the session buttons, which both hosts share —
the Monitor relocates them onto its global bottom row, #991). Embedded
settings fields register through the embedded window, which the host
feeds into the same panel.

Scope notes, reviewed:
- A control's Qt-internal children (a spin box's line edit, an
  editable combo's line edit, the recorder's inner field) are parts of
  their control, not controls of their own — the scan skips anything
  with an interactive ancestor.
- The history list's per-row controls are built with the store: this
  scan runs against an empty store, and the row-level hover contract
  (#683 — every row streams its entry's own words) is pinned in
  tests/gui/test_gui_history.py.
- The About tab's text rows are views, not interactive controls —
  their hover contract (#1025) is pinned in tests/gui/test_about_view.py.
- The Help panel's own ✕ is chrome of the help surface, not a control
  feeding it; it is not scanned (QToolButton) and keeps its own words.
"""

import pytest
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QKeySequenceEdit,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTabBar,
    QWidget,
)

# ---- the reviewed exemption list ------------------------------------------------
# Keyed by "ClassName:identity" (identity = objectName, accessible name,
# text, or placeholder). Each entry says WHY the control carries no Help
# entry — the list is the review, not a dumping ground.

EXEMPT = {
    # Navigation chrome: the tab names self-describe the pages they carry.
    "QTabBar:qt_tabwidget_tabbar": (
        "the tab strip is navigation, not a control with behaviour to "
        "explain — each tab's name names its page"
    ),
    # The About command table streams its own per-row reference through
    # cellEntered/selection (the #285 walk's contract), so a registered
    # tip would duplicate the words the rows already carry.
    "QTableWidget:": (
        "every row streams its own verbatim reference on hover and "
        "selection (#285/#930) — the table is its own help surface"
    ),
}

INTERACTIVE = (
    QPushButton,
    QCheckBox,
    QRadioButton,
    QComboBox,
    QSlider,
    QSpinBox,
    QDoubleSpinBox,
    QKeySequenceEdit,
    QLineEdit,
    QPlainTextEdit,
    QTableWidget,
    QTabBar,
)


def _identity(w: QWidget) -> str:
    for getter in (w.objectName, w.accessibleName):
        value = getter()
        if value:
            return value
    for attr in ("text", "currentText"):
        candidate = getattr(w, attr, None)
        if candidate is not None:
            value = candidate()
            if value:
                return value
    placeholder = getattr(w, "placeholderText", None)
    if placeholder is not None and placeholder():
        return placeholder()
    return ""


def _has_interactive_ancestor(w: QWidget) -> bool:
    """True when w sits inside another scanned control — a spin box's
    inner line edit is part of the spin, not a control of its own."""
    parent = w.parentWidget()
    while parent is not None:
        if isinstance(parent, INTERACTIVE):
            return True
        parent = parent.parentWidget()
    return False


def _unregistered(window: QWidget, registry: dict) -> list[str]:
    keys = []
    for w in window.findChildren(QWidget):
        if not isinstance(w, INTERACTIVE):
            continue
        if w in registry or _has_interactive_ancestor(w):
            continue
        keys.append(f"{type(w).__name__}:{_identity(w)}")
    return keys


def _merge_registries(window: QWidget) -> dict:
    """The three registries that feed one help philosophy, merged: the
    window's own, its embedded settings window's (standalone: the window
    is the settings window) and the shared status panel's session
    buttons. The Monitor's `_help_targets` and its embedded window's
    `_tips` are the same two families under different names."""
    registry: dict = {}
    own = getattr(window, "_help_targets", None)
    if own is not None:
        registry.update(own)
    inner = getattr(window, "_settings", None)
    if inner is not None:
        registry.update(inner._tips)
    elif window is not None and hasattr(window, "_tips"):
        registry.update(window._tips)
    status = getattr(window, "_status", None)
    if status is not None:
        registry.update(getattr(status, "_help_tips", {}))
    return registry


@pytest.fixture
def settings(idle_status, monkeypatch, tmp_path, destroy_window):
    """The standalone settings window, offscreen and hermetic — the same
    construction contract tests/gui/test_gui_save.py uses."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import gpus, gui

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *a: None)
    window = gui.SettingsWindow()
    yield window
    window._autosave_timer.stop()
    destroy_window(window)


@pytest.fixture
def make_help_monitor(idle_status, monkeypatch, tmp_path, destroy_window):
    """A real MonitorWindow offscreen with its state files in a temp dir
    (the construction contract tests/gui/test_monitor_window.py uses),
    polling timers stopped."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gpus, gui, monitor as m, state_files

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)

    made = []

    def factory():
        win = m.MonitorWindow(0)
        for t in (win._t_wave, win._t_text, win._t_req):
            t.stop()
        win._status.stop()
        made.append(win)
        return win

    yield factory
    for w in made:
        destroy_window(w)


def test_standalone_settings_every_control_has_help(settings):
    """The standalone window: every interactive control registered in one
    of its help registries, or exempted above with a reason."""
    leaks = _unregistered(settings, _merge_registries(settings))
    offenders = sorted(k for k in set(leaks) if k not in EXEMPT)
    assert not offenders, (
        "unregistered controls (no Help entry, no exemption): " + ", ".join(offenders)
    )


def test_monitor_every_control_has_help(make_help_monitor):
    """The Monitor window: its own row and Live-tab views register through
    `_help_targets`; the lifted settings pages register through the
    embedded settings window's registry; the shared bar's session buttons
    register through the panel — one philosophy, both hosts."""
    mon = make_help_monitor()
    leaks = _unregistered(mon, _merge_registries(mon))
    offenders = sorted(k for k in set(leaks) if k not in EXEMPT)
    assert not offenders, (
        "unregistered controls (no Help entry, no exemption): " + ", ".join(offenders)
    )


def _registered(window: QWidget) -> list[QWidget]:
    return list(_merge_registries(window))


def test_registered_controls_carry_no_native_tooltip(settings, make_help_monitor):
    """#688 parity, enforced: a help-registered control's panel is its
    only help surface, so no registered widget may also carry a native
    tooltip — the second copy of the words is exactly the leak #688
    removed (Clear's was the last one this issue found)."""
    for window in (settings, make_help_monitor()):
        for w in _registered(window):
            assert w.toolTip() == "", (
                f"{type(w).__name__} '{_identity(w)}' is help-registered "
                "and still carries a native tooltip — #688: the panel is "
                "the only help surface"
            )


def test_session_buttons_stream_their_help(settings):
    """The shared bar's session buttons belong to the panel, and both
    hosts feed their panel from the one signal (#991 relocates them):
    the tips name the toggle and its discard twin."""
    panel = settings._status
    assert panel is not None
    assert panel.session_btn in panel._help_tips
    title, tip = panel._help_tips[panel.session_btn]
    assert "session" in tip.lower() or "dictation" in tip.lower()
    if panel.cancel_btn is not None:
        assert panel.cancel_btn in panel._help_tips
        seen = []
        panel.help_tip.connect(lambda t, x: seen.append((t, x)))
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication

        QApplication.sendEvent(panel.session_btn, QEvent(QEvent.Type.Enter))
        assert seen and seen[0] == panel._help_tips[panel.session_btn]


def test_help_panel_body_follows_the_scheme(monkeypatch, tmp_path):
    """#1208: the body is a QTextBrowser whose document viewport resolves
    its palette at construction and never re-resolves when the application
    palette moves; a panel built before the dark palette landed kept the
    default white document while the rest of the window went dark. The body
    re-wears the active palette's document colours at construction and on
    every scheme change, so it goes dark with the rest of the window."""
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    QApplication.instance() or QApplication([])
    from type_as_you_speak import gui_help, gui_wave

    R = QPalette.ColorRole
    # the portal's answer, light at first — the same stub the theme pins use
    scheme = {"value": False}
    monkeypatch.setattr(gui_wave, "_read_portal_scheme", lambda: scheme["value"])
    monkeypatch.setattr(gui_wave, "_portal_probed", False)
    monkeypatch.setattr(gui_wave, "_portal_value", None)

    panel = gui_help.HelpPanel()  # built while the portal reads light
    assert panel._body.viewport().palette().color(R.Base).lightness() >= 128
    # the desktop moves dark and the bridge emits the new scheme
    scheme["value"] = True
    monkeypatch.setattr(gui_wave, "_portal_probed", False)
    gui_wave.scheme_changed.emit(gui_wave._effective_scheme())
    assert panel._body.viewport().palette().color(R.Base).lightness() < 128
    panel.close()
    panel.deleteLater()
