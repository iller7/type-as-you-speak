# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window (``tays gui``) and its entry point.

One implementation of every settings page, two hosts that compose it (issue
#222 — no window shows tabs within tabs): the standalone window tabs the
pages itself (Model & device / System / Corrections /
Typing/Stability / About), while the combined monitor window lifts the SAME
page widgets to its own top-level tabs and places the shared action row
below its strip. An embedded ``SettingsWindow``
is therefore a hidden logic owner (fields, tips, save/revert, downloads) —
never shown itself — and its status-line messages travel to the host through
the ``feedback`` signal.

The window reads the data tables (gui_data) and the system probing
(gui_system) through their owning modules, so a test that patches
``gui.gui_data.<name>`` / ``gui.gui_system.<name>`` reaches every caller.
The shared modules it calls into directly (privacy, cli, config) are patch
targets by identity, as before.
"""

import importlib
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QEvent, QSettings, QTimer, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QPlainTextEdit,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import tomlkit

from . import __version__
from . import cli
from . import privacy, settings_store
from .gui_pages import HistoryPage, SystemPage, TypingPage, spin_box
from .gui_status import StatusReader
from .gui_help import AboutView, HelpPanel as HelpPanel
from .config import (
    COMMIT_LAG_FLOORS_S,
    correction_entries,
    load_config,
    read_corrections,
    user_config_path,
)
from . import devices, gui_data, gui_system
from .gui_download import CleanupModelDownload, ModelDownload, ToolInstall, OUTCOMES


# The idle state's words (issue #224): the shared bar opens on them on load
# and shows them again after a session ends, so one state never carries two
# names. The CLI's own stop line stays terminal copy.
IDLE_STATUS = "Dictation: stopped"


class _DevicesResult(QObject):
    """Carrier for the off-thread capture-source listing (#431). Outlives a
    closed window until the worker finishes — Qt disconnects deleted
    receivers, so a late listing can never touch a destroyed picker."""

    ready = Signal(object)


class StatusPanel(QWidget):
    """The shared session bar: the live status line plus the Start/Stop button
    and its Cancel twin (#458 — Cancel discards the session, Stop finalises
    it; Cancel is only enabled while a session runs).

    One implementation, reused by both the standalone settings window and the
    combined main window (where it sits above every tab, so the bar is identical
    on all of them and any future tab inherits it automatically). ``sessionFeedback``
    carries a toggle's one-line result to the host window's status bar, because a
    plain QWidget has no status bar of its own."""

    sessionFeedback = Signal(str)
    # A toggle that was refused (no model, tools missing): the host window
    # can point at what to do first, not only say why (#288 first-load walk).
    startRefused = Signal()

    def __init__(self, owner, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._owner = owner
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel()
        self.session_btn = QPushButton(self.tr("Toggle"))
        self.session_btn.setEnabled(False)
        self._feedback = None
        # The live dictation types synthetic keystrokes into whatever window is
        # focused. If this Start/Stop button holds keyboard focus, every
        # transcribed space/enter re-activates it and fires `tays toggle` in a
        # loop (audible duck/un-duck). The panel applet already guards its buttons
        # with NoFocus for exactly this; do the same so the monitor can't be
        # toggled by the dictation that is itself being mirrored.
        self.session_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.session_btn.clicked.connect(self._session_clicked)
        # Cancel (#458): the discard twin of Start/Stop — enabled only while a
        # session runs. Same NoFocus guard as the toggle button: dictated
        # spaces/enters must never re-fire it.
        self.cancel_btn = QPushButton(self.tr("Cancel"))
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.clicked.connect(self._cancel_clicked)
        lay.addWidget(self.status_label, 1)
        lay.addWidget(self.session_btn)
        lay.addWidget(self.cancel_btn)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._reader = StatusReader(self)
        self._reader.updated.connect(self._show_status)
        self._timer.timeout.connect(self._reader.refresh)
        self._reader.refresh()
        self._timer.start()

    def add_end_widget(self, w: QWidget) -> None:
        """Append a widget to the end of the bar (after Start/Stop). The
        monitor uses this for the Help toggle; the standalone settings
        window never calls it, so its bar stays status + Start/Stop."""
        self.layout().addWidget(w)

    def stop(self) -> None:
        self._timer.stop()

    def _show_status(self, st: dict | None) -> None:
        self.session_btn.setEnabled(True)
        self.cancel_btn.setEnabled(st is not None and st["running"])
        if st is None:
            self.session_btn.setText(self.tr("Toggle"))
            self.status_label.setText(self.tr("status: (unavailable)"))
        else:
            self.status_label.setText(self._owner._status_line(st))
            self.session_btn.setText(
                self.tr("Stop") if st["running"] else self.tr("Start")
            )
        if self._feedback is not None:
            line, self._feedback = self._feedback, None
            if st is not None and not st["running"]:
                self.sessionFeedback.emit(IDLE_STATUS)
            elif line:
                self.sessionFeedback.emit(line)

    def _session_clicked(self) -> None:
        self.session_btn.setEnabled(False)
        line = ""
        refused = False
        try:
            p = self._owner._tays("toggle")
            detail = (p.stdout or p.stderr).strip().splitlines()
            if detail:
                line = detail[-1]
            refused = p.returncode != 0
        except Exception as e:
            QMessageBox.warning(
                self, self.tr("Session"), self.tr("toggle failed: {e!r}").format(e=e)
            )
        # The bar speaks the app's name, not the CLI's (#288 walk): a
        # toggle line arrives as "type-as-you-speak: ..." and the status
        # bar re-labels it "Dictation: ...".
        if line.startswith("type-as-you-speak: "):
            line = "Dictation: " + line[len("type-as-you-speak: ") :]
        # A refusal must remain visible. For successful toggles, wait for a fresh snapshot before choosing the launch line or idle message.
        self._feedback = None if refused else line
        if refused and line:
            self.sessionFeedback.emit(line)
            self.startRefused.emit()
        self._reader.refresh(force=True)

    def _cancel_clicked(self) -> None:
        # Cancel (#458): the CLI tells the session to discard pending audio
        # and held text — nothing is typed. Unlike the toggle's deferred
        # feedback, the result is announced right away: cancel never starts
        # a new session, so there is no stale-line race to wait out.
        self.cancel_btn.setEnabled(False)
        line = ""
        try:
            p = self._owner._tays("cancel")
            detail = (p.stdout or p.stderr).strip().splitlines()
            if detail:
                line = detail[-1]
        except Exception as e:
            QMessageBox.warning(
                self, self.tr("Session"), self.tr("cancel failed: {e!r}").format(e=e)
            )
        # The bar speaks the app's name, not the CLI's (the #288 relabel).
        if line.startswith("type-as-you-speak: "):
            line = "Dictation: " + line[len("type-as-you-speak: ") :]
        if line:
            self.sessionFeedback.emit(line)
        self._reader.refresh(force=True)


def _heading_of(label_text: str) -> str:
    """The Help-panel heading a form label reads as: its first line, colon
    stripped - the words the field itself resolves for its heading."""
    lines = label_text.strip().splitlines()
    return lines[0].rstrip(":").strip() if lines else ""


class SettingsWindow(QMainWindow):
    """The settings logic owner: builds every page once, owns the fields,
    tips, save/revert and the model download. Standalone (``tays gui``) it
    shows itself — status panel + tab strip + action row. Embedded (a tab of
    the monitor window) it is a hidden child the host composes through
    :meth:`page` / :attr:`actions_widget`, and its status-line messages go
    out through :attr:`feedback` instead of a status bar of its own."""

    # One status-line message for the host to show (embedded mode): the host
    # displays it in its own status bar (above every tab in the monitor),
    # because the embedded window is never visible itself. The int is the
    # showMessage timeout in ms (0 = until the next message), passed through
    # unchanged — the signal drops straight onto QStatusBar.showMessage.
    feedback = Signal(str, int)

    # The context-help stream (issue #230): (field title, help text), emitted
    # when the cursor enters a field OR a field takes keyboard focus — mouse
    # and keyboard users read the same help. The monitor docks a Help panel
    # and listens; the standalone window has no panel (native tooltips only).
    help_tip = Signal(str, str)

    def __init__(self, embedded: bool = False) -> None:
        super().__init__()
        self._embedded = embedded
        self.setWindowTitle(self.tr("Dictation {v} - settings").format(v=__version__))
        icon = gui_system._icon()
        if icon:
            self.setWindowIcon(icon)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # ---- shared session bar (status line + Start/Stop) ------------------
        # The one StatusPanel implementation, shared with the combined window.
        # When this window is embedded as a tab, the parent already shows that
        # bar above every tab, so we don't build a second one here (no duplicate
        # status bar, no duplicate Start/Stop).
        self._status = None if embedded else StatusPanel(self, central)
        if self._status is not None:
            self._status.sessionFeedback.connect(self.statusBar().showMessage)
            root.addWidget(self._status)

        # ---- pages (built once; the hosts compose them) ------------------------
        # key -> widget; populated by the builders below.
        self._fields: dict[str, QWidget] = {}
        # widgets that only apply to the whisper decode (issue #274 step 5):
        # the engine switch greys them out while a torch-chain engine is
        # selected (granite, parakeet).
        self._whisper_only: list[QWidget] = []
        # widget -> context-help text (Help panel on hover/focus)
        self._tips: dict[QWidget, str] = {}
        # widget -> explicit heading for the panel (when the form label or
        # the widget's own text can't name the field)
        self._titles: dict[QWidget, str] = {}

        self._download: ModelDownload | None = None
        self._install: ToolInstall | None = None
        self._cleanup_download: CleanupModelDownload | None = None
        self._repair_model: tuple[str, str] | None = None
        self._download_target: tuple[str, str] | None = None
        self._granite_repo: str | None = None
        self._parakeet_repo: str | None = None
        # issue #241: the dictation key recorder is desktop chrome, persisted
        # in monitor.conf (never the engine's config.toml). _dictation_saved
        # tracks the persisted value so a save only acts when the combo
        # actually changed - no re-apply, no dialog on an unchanged save.
        self._dictation_saved = ""

        # Every page starts parented to this window: the standalone host tabs
        # them (addTab reparents), the embedded host lifts them into its own
        # strip (also a reparent). A parentless page would outlive the window
        # and be torn down by the GC at interpreter shutdown — Qt 6.12 crashes
        # on objects deleted directly during finalization.
        model_page = QWidget(self)
        mf = QFormLayout(model_page)
        self._model_rows(mf)

        system_page = SystemPage(self)
        self._dictation_edit = system_page.dictation_edit
        self._register(self._dictation_edit, gui_data.TIPS["dictation_key"])

        corrections = QWidget(self)
        cl = QVBoxLayout(corrections)
        cl.addWidget(self._corrections_group())
        cl.addStretch(1)

        typing_page = TypingPage(self)
        history_page = HistoryPage(self)
        for page in (system_page, typing_page, history_page):
            for key, widget in page.fields.items():
                self._fields[key] = widget
                self._register(widget, gui_data.TIPS[key])
        self._whisper_only.extend(typing_page.whisper_only)

        # The settings pages, keyed. The standalone window tabs them (plus
        # About); the combined monitor window lifts the SAME widgets to its
        # own top-level tabs — one navigation level, no tabs within tabs.
        self._pages: dict[str, QWidget] = {
            "model": model_page,
            "system": system_page,
            "corrections": corrections,
            "typing_stability": typing_page,
            "history": history_page,
        }

        # ---- actions (one row, shared by every settings page) ------------------
        # Parented like the pages: the host places this widget once (standalone
        # layout or monitor action row); a parentless actions widget would
        # outlive the window and crash the shutdown walk (Qt 6.12).
        self._actions_widget = QWidget(self)
        av = QVBoxLayout(self._actions_widget)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(4)
        actions = QHBoxLayout()
        self.save_btn = QPushButton(self.tr("Save"))
        self.save_btn.clicked.connect(self.save)
        self.revert_btn = QPushButton(self.tr("Revert"))
        self.revert_btn.clicked.connect(self.reload)
        self.open_btn = QPushButton(self.tr("Open config file"))
        self.open_btn.clicked.connect(self._open_config_file)
        actions.addStretch(1)
        for b in (self.revert_btn, self.open_btn, self.save_btn):
            actions.addWidget(b)
        av.addLayout(actions)

        if not embedded:
            # Standalone: status panel above, tab strip, then the action row.
            # && in a label is Qt's escaped ampersand (issue #225): the tab
            # displays as "Model & device".
            tabs = QTabWidget()
            self.tabs = tabs
            tabs.addTab(self._pages["model"], self.tr("Model && device"))
            tabs.addTab(self._pages["system"], self.tr("System"))
            tabs.addTab(self._pages["corrections"], self.tr("Corrections"))
            tabs.addTab(self._pages["typing_stability"], self.tr("Typing/Stability"))
            tabs.addTab(self._pages["history"], self.tr("History"))
            # About is a sub-tab only in the standalone window. In the combined
            # window (embedded) it is promoted to a top-level tab by the parent, so
            # it is not shown twice here.
            tabs.addTab(AboutView(self), self.tr("About"))
            root.addWidget(tabs, 1)
            root.addWidget(self._actions_widget)
        # Embedded: the host lifts page() widgets into its own tab strip and
        # places actions_widget where it wants; this window shows nothing
        # itself (stays a hidden child of the host).

        self.reload()
        # The pages exist now, so each field's form-row label can join the
        # hover stream (issue #244) - see _wire_row_labels.
        self._wire_row_labels()
        # Forward the shared bar's controls so the window's public interface is
        # unchanged for callers and tests (status line, Start/Stop, timer, the
        # status-line builder and the toggle helper all live on the panel now).
        if self._status is not None:
            # Expose the shared bar's controls under the window's old names so
            # callers/tests see the same interface. _tays / _status_line are
            # plain class methods (NOT instance attrs) so they stay patchable.
            self.status_label = self._status.status_label
            self.session_btn = self._status.session_btn
            self._timer = self._status._timer
        else:
            self._timer = QTimer(self)

    # ---- composition (the hosts build the window around these) ----------------
    def page(self, key: str) -> QWidget:
        """One settings page — ``model``, ``system``, ``corrections``,
        ``typing_stability`` or ``history``.
        The standalone window tabs them (plus About) itself; the combined
        monitor window lifts them to its own top-level tabs instead, so no
        window shows tabs within tabs. (An embedded window has no ``tabs``
        attribute of its own — the host owns the strip.)"""
        return self._pages[key]

    @property
    def actions_widget(self) -> QWidget:
        """The Save / Revert / Open-config row — ONE widget, placed once per
        host: every settings page saves through this same row, so it shows on
        whichever settings-family tab is active."""
        return self._actions_widget

    def _say(self, text: str, timeout: int = 0) -> None:
        """One status-line message. Standalone: this window's own status bar.
        Embedded: the window is never visible, so the ``feedback`` signal
        carries the message to the host's status bar instead (the monitor
        shows it above every tab)."""
        if self._embedded:
            self.feedback.emit(text, timeout)
        else:
            self.statusBar().showMessage(text, timeout)

    # ---- context help (Help panel) + tooltips ---------------------------------
    def _register(self, w: QWidget, tip: str, title: str = "") -> None:
        """Wire a widget for context-sensitive help: the ``help_tip`` stream
        on hover OR focus (keyboard users read the same help). The Help panel
        is the help surface now, so the per-field native tooltip is gone —
        hovering never shows a second copy of the same words. ``title`` names
        the field for the panel heading; left empty it is resolved from the
        form label when help is shown."""
        w.setAttribute(Qt.WA_Hover, True)
        w.installEventFilter(self)
        if tip:
            self._tips[w] = tip
        if title:
            self._titles[w] = title

    def _wire_row_labels(self) -> None:
        """One pass after the pages are built: every registered field's form-
        row label joins the hover stream (issue #244). The label is the
        biggest, most natural hover target, and an unwired one left the Help
        panel on the previous field's words while the cursor sat on this
        field's name; the label carries the field's tip and its own text as
        the heading. The pass has to come after construction because the
        builders register a field while they still hold it - before addRow
        parents it - so the form row does not exist yet at registration.
        A field without a form row (radios, corrections editors) keeps
        today's behaviour."""
        for w in list(self._tips):
            tip = self._tips.get(w, "")
            if not tip:
                continue
            lab = self._row_label_for(w)
            if lab is not None and lab not in self._tips:
                lab.setAttribute(Qt.WA_Hover, True)
                lab.installEventFilter(self)
                self._tips[lab] = tip
                self._titles[lab] = _heading_of(lab.text())

    def _row_label_for(self, w: QWidget) -> QLabel | None:
        """The form-row label whose value column holds w - directly, or inside
        a nested layout: the model slider shares its row with the Download
        button and the device radios share theirs, so a plain labelForField()
        finds nothing for either (issue #244). The first registered widget of
        a row lends the label its tip - the auto device radio and the model
        slider carry the field's generic tip.

        PySide6's form layout enumerates ITEMS, not rows: itemAt(i) walks
        label/field items in order and getItemPosition(i) says which row and
        role each is, while rowCount() can lag the last rows - hence the
        generous bound and the position-based pairing."""
        p = w.parentWidget()
        while p is not None:
            lay = p.layout()
            if isinstance(lay, QFormLayout):
                labels: dict[int, QWidget] = {}
                fields: dict[int, object] = {}
                for i in range(2 * lay.rowCount() + 4):
                    item = lay.itemAt(i)
                    if item is None:
                        continue
                    row, role = lay.getItemPosition(i)
                    widget = item.widget() or item.layout()
                    if widget is None:
                        continue
                    if role == QFormLayout.ItemRole.LabelRole:
                        labels[row] = widget
                    else:
                        fields[row] = widget
                for row, holder in fields.items():
                    if self._holds(holder, w):
                        return labels.get(row)
            p = p.parentWidget()
        return None

    @classmethod
    def _holds(cls, holder, w) -> bool:
        """w is holder itself, or sits inside holder's layout tree."""
        if isinstance(holder, QWidget):
            if holder is w:
                return True
            holder = holder.layout()
        if holder is None:
            return False
        for i in range(holder.count()):
            item = holder.itemAt(i)
            if item is None:
                continue
            if item.widget() is w:
                return True
            sub = item.layout()
            if sub is not None and cls._holds(sub, w):
                return True
        return False

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            tip = self._tips.get(obj)
            if tip:
                self.help_tip.emit(self._title_for(obj), tip)
        return super().eventFilter(obj, ev)

    def _title_for(self, w: QWidget) -> str:
        """A short human name for a field, for the Help panel heading: the
        explicit title, the widget's own label (checkbox/radio), its form
        row's label, its group box's title — or just "Help"."""
        title = self._titles.get(w)
        if title:
            return title
        if isinstance(w, (QCheckBox, QRadioButton)) and w.text().strip():
            return w.text().strip()
        p = w.parentWidget()
        while p is not None:
            lay = p.layout()
            if isinstance(lay, QFormLayout):
                lbl = lay.labelForField(w)
                if lbl is not None:
                    heading = _heading_of(lbl.text())
                    if heading:
                        return heading
            if isinstance(p, QGroupBox) and p.title().strip():
                # the stored title escapes a literal ampersand as && (Qt's
                # mnemonic prefix, issue #225); the heading shows a plain &
                return p.title().strip().replace("&&", "&")
            p = p.parentWidget()
        return self.tr("Help")

    # ---- widget builders ------------------------------------------------------
    def _listarea(self, placeholder: str) -> QPlainTextEdit:
        w = QPlainTextEdit()
        w.setTabChangesFocus(True)
        w.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        w.setPlaceholderText(placeholder)
        w.setFixedHeight(120)
        return w

    # ---- model picker: notched slider + availability + download ----------------
    def _slider_moved(self, _value: int) -> None:
        """A notch was picked: it is one of the standard models again."""
        self.model_custom = None
        self._refresh_model_label()
        self._update_download_btn()

    def _selected_model(self) -> str:
        if self.model_custom is not None:
            return self.model_custom
        return gui_data._model_name_at(self.model_slider.value(), self._selected_lang())

    def _selected_lang(self) -> str:
        return gui_data._lang_code(self.lang_combo.currentText())

    def _granite_selected(self) -> str:
        """Keep explicit Hub repository IDs separate from the built-in size list."""
        if self._granite_repo:
            return self._granite_repo
        names = list(gui_data._granite_sizes())
        return names[0] if names else ""

    def _parakeet_selected(self) -> str:
        """The parakeet twin of _granite_selected (#288)."""
        if self._parakeet_repo:
            return self._parakeet_repo
        names = list(gui_data._parakeet_sizes())
        return names[0] if names else ""

    def _torch_engine_selected(self) -> str | None:
        """The selected model name under a torch-chain engine (granite or
        parakeet, #288), else None — whisper picks from the slider."""
        engine = self._engine_value()
        if engine == "granite":
            return self._granite_selected()
        if engine == "parakeet":
            return self._parakeet_selected()
        return None

    def _refresh_model_label(self) -> None:
        """The line under the model picker: the model for the current
        selection (engine-aware, issue #274 step 5) plus its download
        state."""
        if self._download is not None and self._download.running:
            self.model_label.setText(self.tr("Downloading and validating model…"))
            return
        engine = self._engine_value()
        if engine in ("granite", "parakeet"):
            name = self._torch_engine_selected()
            if engine == "granite":
                from . import granite_asr

                base = granite_asr.model_label({"granite_model": name})
                size = gui_data._granite_size(name)
                cached = gui_system._granite_available(name)
            else:
                from . import parakeet_asr

                base = parakeet_asr.model_label({"parakeet_model": name})
                size = gui_data._parakeet_size(name)
                cached = gui_system._parakeet_available(name)
            if size:
                base += f"  ({size})"
            if cached:
                self.model_label.setText(base + " - " + self.tr("cached locally ✓"))
            else:
                self.model_label.setText(
                    base + " - " + self.tr("not downloaded (press Download)")
                )
            return
        if self.model_custom is not None:
            self.model_label.setText(
                self.tr(
                    "Currently set to '{m}' (not on this slider - moving the slider "
                    "switches to the standard models)."
                ).format(m=self.model_custom)
            )
            return
        name = gui_data._model_name_at(self.model_slider.value(), self._selected_lang())
        size = gui_data._model_size(name)
        base = name + (f"  ({size})" if size else "")
        if gui_system._model_available(name):
            self.model_label.setText(base + " - " + self.tr("cached locally ✓"))
        else:
            self.model_label.setText(
                base + " - " + self.tr("not downloaded (press Download)")
            )

    def _model_lang_sync(self) -> None:
        """Language changed: the current notch now stands for its
        multilingual twin (same size class, right language) — just say so
        and refresh the label/button."""
        lang = self._selected_lang()
        en, ml = gui_data.MODEL_RANKS[self.model_slider.value()]
        if self.model_custom is None and lang not in ("auto", "en", "") and en != ml:
            native = next((n for c, n, _f in gui_data.LANGUAGES if c == lang), lang)
            state = (
                self.tr("downloaded")
                if gui_system._model_available(ml)
                else self.tr("not downloaded yet - press Download")
            )
            self._say(
                self.tr("{e} is English-only - using {m} for {n} ({state}).").format(
                    e=en, m=ml, n=native, state=state
                )
            )
        self._refresh_model_label()
        self._update_download_btn()

    def _update_download_btn(self) -> None:
        engine, name = self._selected_download()
        self.dl_btn.setEnabled(True)
        if self._download is not None and self._download.running:
            self.dl_btn.setText(self.tr("Cancel download"))
        elif self._repair_model == (engine, name) and not Path(name).is_dir():
            self.dl_btn.setText(self.tr("Repair download"))
        elif self._model_cached(name):
            self.dl_btn.setText(self.tr("Download / verify"))
        else:
            self.dl_btn.setText(self.tr("Download"))

    def _download_clicked(self) -> None:
        if self._download is not None and self._download.running:
            self._download.cancel()
            self.dl_btn.setEnabled(False)
            return
        engine, name = self._selected_download()
        if not name:
            return
        force = self._repair_model == (engine, name) and not Path(name).is_dir()
        self._download_target = (engine, name)
        job = ModelDownload(self)
        self._download = job
        job.finished.connect(self._download_finished)
        job.phase.connect(self._download_phase)
        self.model_status.setText("")
        self._model_lines = []
        self.model_label.setText(self.tr("Downloading and validating model…"))
        self.dl_btn.setText(self.tr("Cancel download"))
        # engine + model cross into the download child via argv — it only
        # ever sees saved config on disk, never unsaved window state.
        job.start(engine, name, force=force)
        self._update_model_status()  # after start: running is set

    def _download_phase(self, text: str) -> None:
        """The hub's piped output as a rolling three-line tail — the
        install area's lifecycle. A phase arriving after the child
        finished is stale."""
        if self._download is None:
            return
        self._model_lines.append(text)
        del self._model_lines[:-3]
        self.model_status.setText("\n".join(self._model_lines))

    def _update_model_status(self) -> None:
        """The output area exists only while a download runs or failure
        text asks it to stay — no reserved space when idle."""
        running = self._download is not None and self._download.running
        self.model_status.setVisible(running or bool(self.model_status.text()))

    def _download_finished(self, outcome: str, exit_code: int) -> None:
        job = self._download
        self._download = None
        self._log_download(outcome, exit_code)
        if job is not None:
            job.deleteLater()
        if outcome in ("ready", "prefetched"):
            self._repair_model = None
            self._model_lines = []
            self.model_status.setText("")
            self._refresh_model_label()
            self._say(
                self.tr(
                    "Model files downloaded. Select Install system tools, then Download / verify to check the model."
                )
                if outcome == "prefetched"
                else self.tr("Model downloaded and validated for offline use.")
            )
        else:
            if outcome == "validation-failed":
                self._repair_model = self._download_target
            elif outcome == "tools-failed":
                self._repair_model = None
            if outcome == "cancelled":
                # the label carries the cancellation message; the area
                # closes — there is nothing left to act on in its tail
                self._model_lines = []
                self.model_status.setText("")
            messages = {
                "cancelled": self.tr(
                    "Download cancelled. Cached partial files were kept."
                ),
                "timed-out": self.tr("Download timed out. Retry when ready."),
                "disk-full": self.tr(
                    "Not enough disk space. Free space in the model cache and retry."
                ),
                "unavailable": self.tr(
                    "Model unavailable or access denied. Check the repository and Hub authentication."
                ),
                "tools-failed": self.tr(
                    "Engine tools could not load. Repair the [granite]/[parakeet] extra, then verify the model again."
                ),
                "validation-failed": self.tr(
                    "Model validation failed. Check memory and model compatibility; repair the cache if files are corrupt."
                ),
                "launch-failed": self.tr("Could not start the model downloader."),
            }
            self.model_label.setText(
                messages.get(
                    outcome,
                    self.tr(
                        "Download failed. Check connectivity, free space and the model name."
                    ),
                )
            )
        self._update_model_status()
        self._update_download_btn()

    # ---- install tools: the shared torch chain, one click (#274 step 5, #288) ----
    def _tools_missing(self) -> list[str]:
        """Inspect the shared tools without importing either recognizer."""
        from . import torch_backend

        return torch_backend.missing_deps()

    def _gpu_tools_gap(self) -> bool:
        """True when the extra is present but torch is the CPU build while
        the Device choice explicitly demands a GPU — the button must offer
        the switch, not claim ✓ (a plain reinstall would leave the +cpu
        build in place: it already satisfies the extra, verified
        2026-12-15). 'auto' never flags: the runtime ladder falls back to
        CPU honestly, so nagging it would be wrong."""
        if self._device_value() != "cuda":
            return False
        from . import torch_backend

        return not torch_backend.missing_deps() and torch_backend.cpu_torch_build()

    def _update_install_btn(self) -> None:
        """The install row's state: hidden under whisper; under the
        torch-chain engines (granite, parakeet — one shared tools
        directory) the button greys out "Tools installed ✓" when the extra
        is present AND its wheels fit the Device choice, runs the pip child
        on click, and shows the indeterminate bar while it runs. A CPU-only
        torch under GPU-CUDA re-activates it (the switch case). A failure
        keeps its exact manual command on screen until the next run."""
        tools = self._engine_value() in ("granite", "parakeet")
        self.install_label.setVisible(tools)
        self.install_btn.setVisible(tools)
        running = self._install is not None and self._install.running
        self.install_progress.setVisible(tools and running)
        # the output area appears for the install (running) or stays for
        # a failure's manual command — never blank reserved space
        self.install_status.setVisible(
            tools and (running or bool(self.install_status.text()))
        )
        if not tools:
            return
        if running:
            self.install_btn.setEnabled(False)
            self.install_btn.setText(self.tr("Installing…"))
        elif self._tools_missing() or self._gpu_tools_gap():
            self.install_btn.setEnabled(True)
            self.install_btn.setText(self.tr("Install system tools"))
        else:
            self.install_btn.setEnabled(False)
            self.install_btn.setText(self.tr("Tools installed ✓"))

    def _install_clicked(self) -> None:
        """One-click installation of the engine tools: the child runs
        under the privacy environment like the model download does; the
        button greys out while it runs (no cancel in v1)."""
        if self._install is not None and self._install.running:
            return
        self.install_status.setText("")
        self._install_lines = []
        job = ToolInstall(self)
        self._install = job
        job.finished.connect(self._install_finished)
        job.phase.connect(self._install_phase)
        job.start(self._device_value(), force_torch=self._gpu_tools_gap())
        self._update_install_btn()

    def _install_phase(self, text: str) -> None:
        """pip's output, piped from the child into the three-line area: a
        rolling tail of phase lines (real package names and sizes — pip
        emits no percentage, so the bar stays indeterminate and nothing
        is faked). A phase arriving after the child finished is stale."""
        if self._install is None:
            return
        self._install_lines.append(text)
        del self._install_lines[:-3]
        self.install_status.setText("\n".join(self._install_lines))

    def _install_finished(self, outcome: str, exit_code: int) -> None:
        job = self._install
        self._install = None
        # the command that actually ran — a switch install's failure text
        # must quote that, not a fresh install's
        command = list(job.command) if job is not None else []
        if job is not None:
            job.deleteLater()
        if outcome == "installed":
            importlib.invalidate_caches()
            if self._tools_missing() or self._gpu_tools_gap():
                self.install_status.setText(
                    self.tr(
                        "Required tools are still missing for this device. Retry Install system tools."
                    )
                )
            else:
                self.install_status.setText("")
                self._say(
                    self.tr(
                        "Tools installed. Select Download / verify to check the model."
                    )
                )
        elif outcome == "launch-failed" and command[:1] == ["uv"]:
            self.install_status.setText(
                self.tr(
                    "Install uv or add it to your desktop PATH, then retry Install system tools."
                )
            )
        else:
            quoted = " ".join(shlex.quote(part) for part in command)
            self.install_status.setText(
                self.tr("Install failed ({o}, exit {c}). Run it manually: {q}").format(
                    o=outcome, c=exit_code, q=quoted
                )
            )
            self._say(
                self.tr(
                    "Install system tools failed - the manual command is shown on the "
                    "Model & device page."
                )
            )
        self._update_install_btn()

    def _log_download(self, outcome: str, exit_code: int) -> None:
        import datetime
        import stat

        allowed = set(OUTCOMES.values()) | {
            "cancelled",
            "timed-out",
            "launch-failed",
            "crashed",
        }
        if outcome not in allowed:
            outcome = "download-failed"
        if type(exit_code) is not int or not -(2**31) <= exit_code < 2**31:
            exit_code = -1
        # A platform without safe no-follow/nonblocking opens needs its own log adapter.
        if not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_NONBLOCK")):
            return
        try:
            path = cli._state_dir() / "model-download.log"
            descriptor = os.open(
                path,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
            )
            with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    return
                os.fchmod(stream.fileno(), 0o600)
                if info.st_size > cli.system.MAX_LOG_BYTES:
                    os.ftruncate(stream.fileno(), 0)
                stamp = datetime.datetime.now().isoformat(timespec="seconds")
                stream.write(f"{stamp} outcome={outcome} exit={exit_code}\n")
        except OSError:
            pass

    def closeEvent(self, event) -> None:
        self._timer.stop()
        if self._download is not None:
            self._download.shutdown()
        if self._install is not None:
            self._install.shutdown()
        if self._cleanup_download is not None:
            self._cleanup_download.shutdown()
        super().closeEvent(event)

    # ---- session control -----------------------------------------------------
    # These are plain methods on the window (not the panel) so callers and tests
    # can patch ``SettingsWindow._tays``; the shared StatusPanel drives itself
    # through the window's instances of them.
    def _tays(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", *args],
            capture_output=True,
            text=True,
            timeout=30,
            env=privacy.python_environment(),
        )

    def _status_line(self, st: dict) -> str:
        model = st.get("model", "?")
        dev = str(st.get("device", "?"))
        if st.get("running"):
            gpu = st.get("gpu")
            if gpu:
                on = f"{gpu} ({dev.upper()})"
            elif dev == "cpu":
                cpu = st.get("cpu")
                on = f"{cpu} (CPU)" if cpu else self.tr("CPU (int8)")
            else:
                on = dev.upper()
            caption = (
                self.tr("● Listening - {m} on {d}")
                if st.get("state") == "listening"
                else self.tr("● Preparing - {m} on {d}")
            )
            line = caption.format(m=model, d=on)
            # The bar states what runs and stays quiet otherwise (#226): the
            # always-on privacy and device tails were noise, and a config
            # device of "auto" resolves to the device the session runs on —
            # agreement, not drift. A tail fires only on a genuine
            # disagreement with the saved config. The runtime reports no
            # policy until it is up (Preparing), so only a known bool
            # counts; the bar never claims protection it does not have.
            policy = st.get("strict_offline")
            if isinstance(policy, bool) and policy != st.get(
                "configured_offline", policy
            ):
                line += " - " + self.tr(
                    "privacy setting changed; stop and restart to apply"
                )
            cfg_dev = str(st.get("configured_device", "auto"))
            if cfg_dev != "auto" and cfg_dev != dev:
                line += "  " + self.tr(
                    "(configured: {c} - applies to the next session)"
                ).format(c=cfg_dev)
            return line
        cpu = st.get("cpu")
        extra = f" - {cpu}" if cpu and dev in ("cpu", "auto") else ""
        return self.tr("● Stopped - {m} (device: {d}{x})").format(
            m=model, d=dev, x=extra
        )

    def _model_rows(self, f: QFormLayout) -> None:
        # The model page's form rows — the page has no group box: the tab
        # label carries the "Model && device" name (&& escapes the
        # ampersand: a single & is Qt's mnemonic prefix, issue #225), so a
        # box repeating it would say the same thing twice.
        # engine first: it decides which model picker the row below means
        # (issue #274 step 5). The radios are the whole engine surface —
        # only registered engines can be picked, so an unknown engine can
        # never be chosen into existence.
        self._eng_btns: dict[str, QRadioButton] = {}
        self._eng_group = QButtonGroup(self)
        eng_row = QHBoxLayout()
        # each radio explains its own engine and the trade-off from that
        # side (issue #274 step 5); the row label carries the generic
        # "what an engine is" instead - registered explicitly below, so
        # the wire pass skips it rather than lending it the first radio's
        # tip (labels already in _tips are left alone)
        for name, text, tip_key in (
            ("whisper", self.tr("Whisper"), "engine_whisper"),
            ("granite", self.tr("Granite Speech"), "engine_granite"),
            ("parakeet", self.tr("Parakeet"), "engine_parakeet"),
        ):
            rb = QRadioButton(text)
            self._register(rb, gui_data.TIPS[tip_key])
            self._eng_group.addButton(rb)
            self._eng_btns[name] = rb
            eng_row.addWidget(rb)
        self._set_engine(str(load_config().get("engine", "whisper")))
        eng_label = QLabel(self.tr("Engine:"))
        self._register(eng_label, gui_data.TIPS["engine"], title=self.tr("Engine"))
        f.addRow(eng_label, eng_row)
        # (The reason row that used to live here is gone: what granite
        # handles itself, and the extra it needs, is the granite radio's
        # own hover tip now — issue #274 step 5.)

        # language: it decides which model family the slider means
        # (.en vs multilingual). Whisper-only: the torch-chain engines
        # detect the language themselves, so the row greys out under them.
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        self._register(self.lang_combo, gui_data.TIPS["language"])
        self.lang_combo.addItems(
            [
                "🌐 Auto-detect" if c == "auto" else f"{flag} {native} ({c})"
                for c, native, flag in gui_data.LANGUAGES
            ]
        )
        self.lang_combo.currentTextChanged.connect(self._model_lang_sync)
        self._fields["language"] = self.lang_combo
        self._whisper_only.append(self.lang_combo)
        f.addRow(self.tr("Language:"), self.lang_combo)

        # install row (issue #274 step 5, #288): shown under the
        # torch-chain engines — the torch/transformers/torchaudio chain
        # (one shared tools directory) is the dependency whisper never
        # needs. The button greys out "Tools installed ✓" once the extra
        # is present; while the pip child runs, the progress bar is
        # indeterminate — pip reports no percentages, and the bar must
        # not fake any. Hidden entirely under whisper (_update_install_btn).
        self.install_label = QLabel(self.tr("Tools:"))
        self.install_btn = QPushButton(self.tr("Install system tools"))
        # the help stream, not a native tooltip: hovering the button must
        # explain WHY the extra is required (walk feedback, issue #274
        # step 5) — and per issue #230 a registered widget's panel is its
        # only help surface, so no setToolTip here
        self._register(
            self.install_btn,
            gui_data.TIPS["install_tools"],
            title=self.tr("Install system tools"),
        )
        self.install_btn.clicked.connect(self._install_clicked)
        self.install_progress = QProgressBar()
        self.install_progress.setRange(0, 0)  # indeterminate: busy, no percentages
        self.install_progress.setTextVisible(False)
        self.install_progress.setVisible(False)
        self.install_status = QLabel("")
        self.install_status.setTextFormat(Qt.TextFormat.PlainText)
        self.install_status.setWordWrap(True)
        # the manual command must be copyable when an install fails
        self.install_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        # a FIXED height of three lines, shown only while an install runs
        # (or a failure asks it to stay): phase lines arrive one after
        # another, and a row that grows with each of them resizes the
        # window every time (walk feedback). No space is reserved when
        # idle — an idle window wastes nothing — the click opens the
        # area, the output flows into it, success closes it again.
        _fm = self.install_status.fontMetrics()
        self.install_status.setFixedHeight(3 * _fm.height() + 4)
        # and never drive WIDTH: a wheel filename is one unbreakable
        # token, and a label whose hint grows with it widens the row —
        # enough to trip a scroll area's horizontal scrollbar (walk
        # feedback), whose appearance reflows the viewport and flickers
        # the window. Ignored horizontally: the label takes the space
        # the row gives it and clips what overflows.
        self.install_status.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self._install_lines: list[str] = []
        iw = QHBoxLayout()
        iw.addWidget(self.install_btn)
        iw.addWidget(self.install_progress, 1)
        f.addRow(self.install_label, iw)
        f.addRow("", self.install_status)

        # model: a notched slider, smallest → largest
        self.model_slider = QSlider(Qt.Orientation.Horizontal)
        self.model_slider.setAccessibleName(self.tr("Model size"))
        self.model_slider.setRange(0, len(gui_data.MODEL_RANKS) - 1)
        self.model_slider.setPageStep(1)
        self.model_slider.setSingleStep(1)
        self.model_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.model_slider.setTracking(False)
        self.model_slider.valueChanged.connect(self._slider_moved)
        self.model_custom: str | None = None  # set: a model not on the slider
        # the slider shares its form row with the Download button, so the
        # label can't be found by walking the layout — name it explicitly
        self._register(
            self.model_slider, gui_data.TIPS["model_name"], title=self.tr("Model size")
        )
        self._fields["model_name"] = self.model_slider

        # granite: text, not a control (walk feedback, issue #274 step 5) -
        # the engine runs one supported size (the 470m CTC release; IBM's
        # other granite-speech models are different architectures the
        # adapter does not run), and a slider with a single notch controls
        # nothing. The engine module owns the list; a second supported
        # size would bring a control back. Hidden while whisper is
        # selected (the default): the engine switch swaps the row's field.
        self.granite_size_label = QLabel(", ".join(gui_data._granite_sizes()))
        self.granite_size_label.setTextFormat(Qt.TextFormat.PlainText)
        self.granite_size_label.setWordWrap(True)
        # hovering the size text explains what the engine runs and why
        # there is no control; the explicit title, like the picker's used
        # to carry: the label sits in the row's sub-layout, so the heading
        # can't resolve through a form row label
        self._register(
            self.granite_size_label,
            gui_data.TIPS["granite_model"],
            title=self.tr("Model size"),
        )
        self.granite_size_label.setVisible(False)
        self._fields["granite_model"] = self.granite_size_label

        # parakeet (#288): the same text-not-control stance — the engine
        # runs one supported size (the 0.6b-v3 TDT release; CC-BY-4.0
        # weights). Hidden unless parakeet is selected.
        self.parakeet_size_label = QLabel(", ".join(gui_data._parakeet_sizes()))
        self.parakeet_size_label.setTextFormat(Qt.TextFormat.PlainText)
        self.parakeet_size_label.setWordWrap(True)
        self._register(
            self.parakeet_size_label,
            gui_data.TIPS["parakeet_model"],
            title=self.tr("Model size"),
        )
        self.parakeet_size_label.setVisible(False)
        self._fields["parakeet_model"] = self.parakeet_size_label

        self.dl_btn = QPushButton(self.tr("Download"))
        self.dl_btn.setToolTip(
            self.tr(
                "Download the model at the current notch (stored in the Hugging "
                "Face cache). Download before starting strict offline dictation."
            )
        )
        self.dl_btn.clicked.connect(self._download_clicked)
        self.model_label = QLabel("")
        self.model_label.setTextFormat(Qt.TextFormat.PlainText)
        self.model_label.setWordWrap(True)
        mh = QHBoxLayout()
        mh.addWidget(self.model_slider, 1)
        mh.addWidget(self.granite_size_label, 1)
        mh.addWidget(self.parakeet_size_label, 1)
        mh.addWidget(self.dl_btn)
        f.addRow(self.tr("Model size:"), mh)
        f.addRow("", self.model_label)
        # the download's output area: the same lifecycle as the install
        # row's — fixed three lines, Ignored width, no idle waste. The
        # hub's file-count bar and the failure texts flow into it while a
        # download runs; success and cancel close it, failure keeps it.
        self.model_status = QLabel("")
        self.model_status.setTextFormat(Qt.TextFormat.PlainText)
        self.model_status.setWordWrap(True)
        # the failure texts must stay copyable, like the install area's
        self.model_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        _fm = self.model_status.fontMetrics()
        self.model_status.setFixedHeight(3 * _fm.height() + 4)
        self.model_status.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.model_status.setVisible(False)
        self._model_lines: list[str] = []
        f.addRow("", self.model_status)

        # device: radio buttons. A vendor option is enabled ONLY when the
        # installed CTranslate2 build can actually use that GPU — hardware
        # alone (lspci) is not enough, e.g. an AMD iGPU with a CUDA build.
        self._dev_btns: dict[str, QRadioButton] = {}
        self._dev_group = QButtonGroup(self)
        dev_cfg = str(load_config().get("device", "auto"))
        nv = gui_system._nvidia_gpu()
        amd = gui_system._amd_gpu()
        count = gui_system._gpu_count()
        cuda_ok = bool(nv) and (count is None or count > 0)
        rocm_ok = bool(amd) and (count is None or count > 0) and not nv
        if count == 0:
            cuda_tip = self.tr(
                "No usable GPU with the installed CTranslate2 "
                "build (it's a CPU-only wheel)."
            )
            rocm_tip = cuda_tip
        elif nv and amd:
            cuda_tip = gui_data.TIPS["device"]
            rocm_tip = self.tr(
                "A CUDA build is active on this machine - "
                "install CTranslate2's ROCm wheel to use the "
                "AMD GPU."
            )
        else:
            cuda_tip = gui_data.TIPS["device"]
            rocm_tip = gui_data.TIPS["device_rocm"]
        # The detected card name goes in the tooltip, not the button label:
        # "GPU — CUDA (NVIDIA GeForce RTX 5090)" as a label stretched the
        # whole settings window ~150 px wider per detected card.
        if nv:
            cuda_tip = cuda_tip + self.tr(" Detected: {g}.").format(g=nv)
        if amd:
            rocm_tip = rocm_tip + self.tr(" Detected: {g}.").format(g=amd)
        options: list[tuple[str, str, str, bool]] = [
            ("auto", self.tr("Auto"), gui_data.TIPS["device"], True),
            ("cuda", self.tr("GPU - CUDA (NVIDIA)"), cuda_tip, cuda_ok),
            ("rocm", self.tr("GPU - ROCm (AMD)"), rocm_tip, rocm_ok),
            ("cpu", self.tr("CPU"), gui_data.TIPS["device"], True),
        ]
        dev_row = QHBoxLayout()
        for key, label, tip, ok in options:
            rb = QRadioButton(label)
            rb.setEnabled(ok)
            self._register(
                rb, tip if ok else tip + " " + self.tr("Unavailable on this machine.")
            )
            self._dev_group.addButton(rb)
            self._dev_btns[key] = rb
            dev_row.addWidget(rb)
        target = (
            dev_cfg
            if dev_cfg in self._dev_btns and self._dev_btns[dev_cfg].isEnabled()
            else "auto"
        )
        self._dev_btns[target].setChecked(True)
        f.addRow(self.tr("Device:"), dev_row)
        # the device choice decides which torch wheels the install takes
        # and whether a CPU build counts as ready — the button state
        # follows every change (issue #274 step 5)
        for rb in self._dev_btns.values():
            rb.toggled.connect(lambda _checked: self._update_install_btn())

        # input device (#431): WHICH capture source dictation listens to —
        # a different choice from the compute Device row above. The
        # listing comes from pactl, a subprocess: it is enumerated off the
        # UI thread (the gui_status pattern) and never through the CLI.
        self.input_combo = QComboBox()
        self.input_combo.addItem("default")
        self._register(self.input_combo, gui_data.TIPS["input_device"])
        self._fields["input_device"] = self.input_combo
        f.addRow(self.tr("Input device:"), self.input_combo)
        self._load_input_devices()

        threads = spin_box("cpu_threads")
        self._fields["cpu_threads"] = threads
        self._register(threads, gui_data.TIPS["cpu_threads"])
        f.addRow(self.tr("CPU threads:"), threads)
        self._whisper_only.extend((self.lang_combo, self._fields["cpu_threads"]))

        # strict offline sits at the bottom of the page: it governs the whole
        # session (network guard + the cache requirement), not one row above
        offline = QCheckBox(self.tr("Strict offline dictation"))
        self._register(offline, gui_data.TIPS["strict_offline"])
        self._fields["strict_offline"] = offline
        f.addRow(offline)
        if "DICTATE_STRICT_OFFLINE" in os.environ:
            offline.setEnabled(False)
            override = QLabel(
                self.tr(
                    "Privacy is controlled by DICTATE_STRICT_OFFLINE for this process."
                )
            )
            override.setWordWrap(True)
            f.addRow(override)

        # The switch wiring comes last: _apply_engine_state also touches
        # fields built on the other pages, and reload() (run from __init__
        # after every builder) applies the initial state.
        for rb in self._eng_btns.values():
            rb.toggled.connect(lambda _checked: self._apply_engine_state())

        self._refresh_model_label()
        self._update_download_btn()

    # ---- corrections: one editor per list + one optional file ----------------
    def _default_file_for(self, key: str) -> str:
        """The natural home for a list file (next to the settings file) —
        offered in the field when the config has no entry yet, so there is
        always a visible, sensible path; saving with it creates the file."""
        name = {
            "hotwords_file": "hotwords.txt",
            "hallucination_tails_file": "hallucination-tails.txt",
            "cleanup_fillers_file": "cleanup-fillers.txt",
            "cleanup_rules_file": "cleanup-rules.txt",
            "replacements_file": "replacements.txt",
            "voice_commands_file": "voice-commands.txt",
        }.get(key, key + ".txt")
        return str(user_config_path().parent / name)

    def _file_row(self, key: str, browse_title: str, row_title: str) -> QHBoxLayout:
        """[path] [Browse…] [Open in editor] — where the list is kept.
        ``row_title`` names the row for the Help panel heading (the field
        sits in a sub-layout, so its form label can't be found by walking)."""
        cfg = str(load_config().get(key, "")).strip() or self._default_file_for(key)
        w = QLineEdit(cfg)
        w.setAccessibleName(row_title)
        self._register(w, gui_data.TIPS[key], title=row_title)
        self._fields[key] = w
        hf = QHBoxLayout()
        hf.addWidget(w, 1)
        browse = QPushButton(self.tr("Browse…"))
        browse.setAccessibleName(self.tr("Browse for {file}").format(file=row_title))
        browse.clicked.connect(lambda: self._browse_file(key, browse_title))
        editor = QPushButton(self.tr("Open in editor"))
        editor.setAccessibleName(
            self.tr("Open in editor — {file}").format(file=row_title)
        )
        editor.clicked.connect(lambda: self._open_file(w.text()))
        hf.addWidget(browse)
        hf.addWidget(editor)
        return hf

    def _effective_list(
        self, inline: str | list[str], file_key: str, *, full_lines: bool = False
    ) -> str:
        # Reload has already resolved the default location in the path field.
        try:
            target = Path(self._fields[file_key].text().strip()).expanduser()
            text = read_corrections(target, missing_ok=True)
        except (OSError, UnicodeError, RuntimeError):
            self._corrections_error = self.tr(
                "Could not read corrections. Check the file path, permissions and UTF-8 encoding, then click Revert."
            )
            text = ""
        return "\n".join(correction_entries(inline, text, full_lines=full_lines))

    def _corrections_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Corrections"))
        f = QFormLayout(g)

        # Cleanup model (#455, GUI #480): the optional session-end ML
        # rewrite, at the top of the tab - it is the feature-level toggle
        # the rows below refine. The row mirrors the Model & device
        # download row's structure (control + button, full-width name/state
        # line, fixed three-line output area) so both downloads read and
        # behave alike. Not an engine: its own download child
        # (cleanup_model.download_command) with the shared exit-code
        # contract. The pass is temporarily disabled (#491): FEATURE_ENABLED
        # gates the checkbox - the row surfaces the download while the pass
        # is off, and the toggle only becomes active once the model is
        # downloaded and verified and the feature is enabled. The download
        # never checks it, and the pass fails safe while the model is
        # missing.
        self.cleanup_model_cb = QCheckBox(
            self.tr("Rewrite the transcript once more at session end (cleanup model)")
        )
        self._register(self.cleanup_model_cb, gui_data.TIPS["cleanup_model"])
        self._fields["cleanup_model"] = self.cleanup_model_cb
        self.cleanup_dl_btn = QPushButton(self.tr("Download"))
        self.cleanup_dl_btn.clicked.connect(self._cleanup_download_clicked)
        crow = QHBoxLayout()
        crow.addWidget(self.cleanup_model_cb, 1)
        crow.addWidget(self.cleanup_dl_btn)
        f.addRow(crow)
        self.cleanup_model_status = QLabel("")
        self.cleanup_model_status.setTextFormat(Qt.TextFormat.PlainText)
        self.cleanup_model_status.setWordWrap(True)
        f.addRow("", self.cleanup_model_status)
        # the download's output area: the same lifecycle as the engine
        # download's - fixed three lines, Ignored width, no idle waste.
        # The child's piped output flows into it while a download runs;
        # success and cancel close it, failure keeps it.
        self.cleanup_output = QLabel("")
        self.cleanup_output.setTextFormat(Qt.TextFormat.PlainText)
        self.cleanup_output.setWordWrap(True)
        # the failure texts must stay copyable, like the engine area's
        self.cleanup_output.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        _fm = self.cleanup_output.fontMetrics()
        self.cleanup_output.setFixedHeight(3 * _fm.height() + 4)
        self.cleanup_output.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.cleanup_output.setVisible(False)
        self._cleanup_lines: list[str] = []
        f.addRow("", self.cleanup_output)

        self.hw_area = self._listarea(self.tr("One word or phrase per line…"))
        self._register(self.hw_area, gui_data.TIPS["hotwords"])
        f.addRow(self.tr("Hotwords\nwords it should hear right:"), self.hw_area)
        hw_row = self._file_row(
            "hotwords_file",
            self.tr("Choose a hotwords file"),
            row_title=self.tr("Hotwords file"),
        )
        f.addRow(self.tr("Hotwords file:"), hw_row)
        # Neither granite nor parakeet feeds hotwords into the decode (no
        # prompt API), so the whole row — editor and file pickers — greys
        # under them (issue #274 step 5, #288).
        self._whisper_only.append(self.hw_area)
        for i in range(hw_row.count()):
            row_widget = hw_row.itemAt(i).widget()
            if row_widget is not None:
                self._whisper_only.append(row_widget)

        self.tails_area = self._listarea(self.tr("One phrase per line…"))
        self._register(self.tails_area, gui_data.TIPS["hallucination_tails"])
        f.addRow(self.tr("Tails\nphrases to strip off the end:"), self.tails_area)
        f.addRow(
            self.tr("Tails file:"),
            self._file_row(
                "hallucination_tails_file",
                self.tr("Choose a tails file"),
                row_title=self.tr("Tails file"),
            ),
        )

        # Text cleanup (#454): an opt-in local rules pass. Engine-agnostic —
        # the rules act on committed text, so unlike the hotwords row nothing
        # here greys out under granite/parakeet.
        cleanup = QCheckBox(
            self.tr("Clean up dictation text (fillers and self-corrections)")
        )
        self._register(cleanup, gui_data.TIPS["cleanup_text"])
        self._fields["cleanup_text"] = cleanup
        f.addRow(cleanup)

        self.fillers_area = self._listarea(self.tr("One filler per line…"))
        self._register(self.fillers_area, gui_data.TIPS["cleanup_fillers"])
        f.addRow(self.tr("Fillers\nto drop when they stand alone:"), self.fillers_area)
        f.addRow(
            self.tr("Fillers file:"),
            self._file_row(
                "cleanup_fillers_file",
                self.tr("Choose a fillers file"),
                row_title=self.tr("Fillers file"),
            ),
        )

        self.rules_area = self._listarea(
            self.tr("drop-after: <phrase>  /  keep-after: <phrase>")
        )
        self._register(self.rules_area, gui_data.TIPS["cleanup_rules"])
        f.addRow(self.tr("Cleanup rules\nextra self-corrections:"), self.rules_area)
        f.addRow(
            self.tr("Rules file:"),
            self._file_row(
                "cleanup_rules_file",
                self.tr("Choose a cleanup rules file"),
                row_title=self.tr("Cleanup rules file"),
            ),
        )

        # Replacements (#457): the user's substitution table, applied after
        # the cleanup pass. Engine-agnostic like the rest of the corrections —
        # it acts on committed text, so nothing greys out under any engine.
        self.replacements_area = self._listarea(
            self.tr("from => to  (one substitution per line)")
        )
        self._register(self.replacements_area, gui_data.TIPS["replacements"])
        f.addRow(
            self.tr("Replacements\nalways written this way:"), self.replacements_area
        )
        f.addRow(
            self.tr("Replacements file:"),
            self._file_row(
                "replacements_file",
                self.tr("Choose a replacements file"),
                row_title=self.tr("Replacements file"),
            ),
        )

        # Voice commands (#430): whole-utterance editing commands, delivered
        # as keystrokes. Engine-agnostic like the rest of the corrections —
        # the match acts on committed text before injection, so nothing
        # greys out under any engine. On by default (the #430 design
        # decision is always-on matching); the file adds to or overrides the
        # built-in vocabulary.
        commands_cb = QCheckBox(
            self.tr("Match spoken editing commands (paste, undo that, select all…)")
        )
        self._register(commands_cb, gui_data.TIPS["voice_commands"])
        self._fields["voice_commands"] = commands_cb
        f.addRow(commands_cb)
        f.addRow(
            self.tr("Commands file:"),
            self._file_row(
                "voice_commands_file",
                self.tr("Choose a voice commands file"),
                row_title=self.tr("Voice commands file"),
            ),
        )
        return g

    @staticmethod
    def _corrections_body(target: Path, lines: list[str]) -> str:
        """Keep the existing header and refuse to overwrite an unreadable file."""
        header = []
        for line in read_corrections(target, missing_ok=True).splitlines():
            if line.strip() and not line.strip().startswith("#"):
                break
            header.append(line)
        return "".join(line + "\n" for line in header + lines)

    # ---- cleanup model download: the shared child contract (#455, #480) -----
    def _update_cleanup_btn(self) -> None:
        """The button's state, mirroring the engine download's. The
        tooltip stays honest about the feature's temporary disable. When
        the cache root cannot be resolved the button degrades to disabled
        (#530) — the status row explains why."""
        self.cleanup_dl_btn.setEnabled(True)
        if self._cleanup_download is not None and self._cleanup_download.running:
            self.cleanup_dl_btn.setText(self.tr("Cancel download"))
            return
        from . import cleanup_model

        try:
            cached = (
                cleanup_model.cleanup_model_dir() / cleanup_model.ENVELOPE_FILE
            ).is_file()
        except ImportError:
            # #530: locating the cache root needs the download chain's
            # library. A profile that ships without it cannot download
            # into the cache at all, so the button degrades honestly
            # instead of propagating the error.
            self.cleanup_dl_btn.setEnabled(False)
            return
        self.cleanup_dl_btn.setText(
            self.tr("Download / verify") if cached else self.tr("Download")
        )
        if cleanup_model.FEATURE_ENABLED:
            self.cleanup_dl_btn.setToolTip(
                self.tr(
                    "Download the cleanup model (stored in the model cache). "
                    "Download before enabling the session-end pass."
                )
            )
        else:
            self.cleanup_dl_btn.setToolTip(
                self.tr(
                    "Download the cleanup model (stored in the model cache). "
                    "The session-end pass is temporarily disabled; the "
                    "download is kept for a future release."
                )
            )

    def _refresh_cleanup_status(self) -> None:
        """The name/state line: the model's name plus what the cache
        holds - the engine label's pattern - and the checkbox's
        availability. FEATURE_ENABLED (#491) gates the row: while the
        feature is off the checkbox stays greyed out and the line
        carries the temporary-disable note; with it on, the enable
        toggle only becomes active once the model is downloaded and
        verified (the envelope is the download's own proof). While a
        download runs the line carries the in-flight message; the
        output area carries the rolling tail. When the cache root
        cannot be resolved the line degrades honestly to an unavailable
        state (#530) — a core window must not hard-depend on one
        feature's import chain at construction time."""
        if self._cleanup_download is not None and self._cleanup_download.running:
            self.cleanup_model_status.setText(
                self.tr("Downloading, converting and validating…")
            )
            return
        from . import cleanup_model

        base = cleanup_model.MODEL_LABEL + f"  ({cleanup_model.QUANTIZATION})"
        try:
            cached = (
                cleanup_model.cleanup_model_dir() / cleanup_model.ENVELOPE_FILE
            ).is_file()
        except ImportError:
            # #530: the cache root's import chain belongs to the download
            # path and stays strict there, but a profile that ships without
            # it (e.g. the copr qualification build) must still open the
            # window. Degrade: the row says the cache status is unknown,
            # the checkbox stays greyed out and the button disables.
            self.cleanup_model_cb.setEnabled(False)
            self.cleanup_model_status.setText(
                base
                + self.tr(
                    " - cache status unavailable (the model cache cannot be located)"
                )
            )
            self._update_cleanup_btn()
            return
        enabled = cleanup_model.FEATURE_ENABLED
        self.cleanup_model_cb.setEnabled(cached and enabled)
        state = (
            self.tr("cached locally ✓")
            if cached
            else self.tr("not downloaded (press Download)")
        )
        line = base + " - " + state
        if not enabled:
            line += self.tr(" - session-end pass temporarily disabled")
        self.cleanup_model_status.setText(line)
        self._update_cleanup_btn()

    def _update_cleanup_output(self) -> None:
        """The output area exists only while a download runs or failure
        text asks it to stay - no reserved space when idle."""
        running = self._cleanup_download is not None and self._cleanup_download.running
        self.cleanup_output.setVisible(running or bool(self.cleanup_output.text()))

    def _cleanup_download_clicked(self) -> None:
        if self._cleanup_download is not None and self._cleanup_download.running:
            self._cleanup_download.cancel()
            self.cleanup_dl_btn.setEnabled(False)
            return
        job = CleanupModelDownload(self)
        self._cleanup_download = job
        job.finished.connect(self._cleanup_download_finished)
        job.phase.connect(self._cleanup_download_phase)
        self.cleanup_output.setText("")
        self._cleanup_lines = []
        self.cleanup_model_status.setText(
            self.tr("Downloading, converting and validating…")
        )
        self.cleanup_dl_btn.setText(self.tr("Cancel download"))
        # the child re-reads config.toml from disk at import - it only
        # ever sees saved settings, never unsaved window state.
        job.start()
        self._update_cleanup_output()  # after start: running is set

    def _cleanup_download_phase(self, text: str) -> None:
        """The child's piped output as a rolling three-line tail — the
        engine download's lifecycle. A phase arriving after the child
        finished is stale."""
        if self._cleanup_download is None:
            return
        self._cleanup_lines.append(text)
        del self._cleanup_lines[:-3]
        self.cleanup_output.setText("\n".join(self._cleanup_lines))

    def _cleanup_download_finished(self, outcome: str, exit_code: int) -> None:
        job = self._cleanup_download
        self._cleanup_download = None
        self._log_download(outcome, exit_code)
        if job is not None:
            job.deleteLater()
        if outcome in ("ready", "prefetched"):
            self._cleanup_lines = []
            self.cleanup_output.setText("")
            self._refresh_cleanup_status()
            from . import cleanup_model

            if cleanup_model.FEATURE_ENABLED:
                self._say(
                    self.tr(
                        "Cleanup model downloaded and validated - the checkbox "
                        "above is now active; tick it and Save to enable the pass."
                    )
                )
            else:
                # the pass is temporarily disabled (#491): the download
                # succeeded, but there is no toggle to activate yet
                self._say(
                    self.tr(
                        "Cleanup model downloaded and validated - the "
                        "session-end pass is temporarily disabled, so there "
                        "is nothing to enable yet."
                    )
                )
        else:
            if outcome == "cancelled":
                # the line carries the cancellation message; the area
                # closes — there is nothing left to act on in its tail
                self._cleanup_lines = []
                self.cleanup_output.setText("")
            messages = {
                "cancelled": self.tr(
                    "Cleanup model download cancelled. Cached partial files were kept."
                ),
                "timed-out": self.tr(
                    "Cleanup model download timed out. Retry when ready."
                ),
                "disk-full": self.tr(
                    "Not enough disk space. Free space in the model cache and retry."
                ),
                "unavailable": self.tr(
                    "Model unavailable or access denied. Check the repository "
                    "and Hub authentication."
                ),
                "tools-failed": self.tr(
                    "The cleanup model's one-time conversion needs the torch "
                    "toolchain. Install it with Install system tools (Model & "
                    "device tab) or the [granite] extra, then download again."
                ),
                "validation-failed": self.tr(
                    "Cleanup model validation failed. Check memory and model "
                    "compatibility; retry the download."
                ),
                "launch-failed": self.tr(
                    "Could not start the cleanup model downloader."
                ),
            }
            self.cleanup_model_status.setText(
                messages.get(
                    outcome,
                    self.tr(
                        "Cleanup model download failed. Check connectivity, "
                        "free disk space and memory, then retry."
                    ),
                )
            )
            self._update_cleanup_btn()
        self._update_cleanup_output()

    def _browse_file(self, key: str, title: str) -> None:
        start = str(self._fields[key].text()).strip() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self.window(), title, start, self.tr("Text files (*.txt);;All files (*)")
        )
        if path:
            self._fields[key].setText(path)

    # ---- values <-> widgets ----------------------------------------------------
    def _value_for(self, key: str, widget: QWidget):
        if key == "granite_model":
            return self._granite_selected()
        if key == "parakeet_model":
            return self._parakeet_selected()
        if key == "history_retention":
            # The combo's display text is prose; the stored value is the
            # item's data ("off" | "7d" | "30d").
            return widget.currentData()
        if key == "input_device":
            # The picker's text IS the stored source name (#431) — items
            # are device names, so no data/text mapping is needed.
            return widget.currentText().strip() or "default"
        if isinstance(widget, QSlider):
            return self._selected_model()
        if key == "language":
            return self._selected_lang()
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QDoubleSpinBox):
            return round(widget.value(), 2)
        if isinstance(widget, QSpinBox):
            return widget.value()
        return widget.text().strip()

    def _set_widget(self, key: str, widget: QWidget, value) -> None:
        if key == "granite_model":
            name = str(value).strip()
            self._granite_repo = name if "/" in name else None
            widget.setText(self._granite_selected())
            return
        if key == "parakeet_model":
            name = str(value).strip()
            self._parakeet_repo = name if "/" in name else None
            widget.setText(self._parakeet_selected())
            return
        if key == "history_retention":
            index = widget.findData(str(value).strip())
            # An unknown saved value shows "keep everything" — the same
            # safe direction the purge itself takes.
            widget.setCurrentIndex(index if index >= 0 else 0)
            return
        if key == "input_device":
            name = str(value).strip() or "default"
            if widget.findText(name) < 0:
                # Keep an unlisted saved value visible — the session-start
                # validator warns about it and falls back, but silently
                # dropping it here would hide the problem (#431).
                widget.addItem(name)
            widget.setCurrentText(name)
            return
        if isinstance(widget, QSlider):
            rank = gui_data._rank_of(str(value))
            widget.setValue(
                rank if rank is not None else len(gui_data.MODEL_RANKS) // 2
            )
            # set AFTER setValue: the valueChanged handler clears model_custom,
            # so the custom note would be wiped immediately otherwise
            self.model_custom = None if rank is not None else str(value)
            self._refresh_model_label()
            return
        if key == "language":
            widget.setEditText(gui_data._lang_display(str(value)) or str(value))
            return
        if isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))
            return
        if isinstance(widget, QDoubleSpinBox):
            widget.setValue(float(value))
            return
        if isinstance(widget, QSpinBox):
            widget.setValue(int(value))
            return
        widget.setText(str(value))

    def _device_value(self) -> str:
        for key, btn in self._dev_btns.items():
            if btn.isChecked():
                return key
        return "auto"

    def _set_device(self, value: str) -> None:
        if value in self._dev_btns and self._dev_btns[value].isEnabled():
            self._dev_btns[value].setChecked(True)
        else:
            self._dev_btns["auto"].setChecked(True)

    # ---- input-device picker (#431) -------------------------------------------
    def _load_input_devices(self) -> None:
        """Fill the picker from the capture-source listing, off the UI
        thread: pactl is a subprocess and the settings window must never
        block on it. The same discovery feeds `tays devices`. The carrier
        lives on the window until the next enumeration — a closed window
        simply loses the connection, so a late listing never lands on a
        destroyed picker."""
        result = self._devices_result = _DevicesResult()
        result.ready.connect(self._input_devices_ready)

        def probe() -> None:
            try:
                sources = devices.list_sources()
            except Exception:
                sources = None
            result.ready.emit(sources)

        QThreadPool.globalInstance().start(probe)

    def _input_devices_ready(self, sources) -> None:
        """Rebuild the picker from a finished listing, keeping the current
        selection. An unlisted saved value stays visible so the user can
        fix it — the session-start validator warns about it and falls back,
        but dropping it here would be silent."""
        current = self.input_combo.currentText().strip() or "default"
        self.input_combo.clear()
        self.input_combo.addItem("default")
        for name in sources or []:
            name = str(name).strip()
            if name and name != "default" and self.input_combo.findText(name) < 0:
                self.input_combo.addItem(name)
        if current != "default" and self.input_combo.findText(current) < 0:
            self.input_combo.addItem(current)
        self.input_combo.setCurrentText(current)

    # ---- engine state (issue #274 step 5) ------------------------------------
    def _engine_value(self) -> str:
        for key, btn in self._eng_btns.items():
            if btn.isChecked():
                return key
        return "whisper"

    def _set_engine(self, value: str) -> None:
        """Select the engine radio; an unknown value falls back to whisper
        (the same fallback load_config() applies, so the radios can never
        show an engine the session wouldn't run)."""
        btn = self._eng_btns.get(str(value).strip().lower())
        (btn if btn is not None else self._eng_btns["whisper"]).setChecked(True)

    def _apply_engine_state(self) -> None:
        """Show/hide and grey according to the selected engine: the model
        row swaps picker, and whisper-only knobs disable. Idempotent — the
        radios and reload() both call it."""
        engine = self._engine_value()
        whisper = engine == "whisper"
        self.model_slider.setVisible(whisper)
        self.granite_size_label.setVisible(engine == "granite")
        self.parakeet_size_label.setVisible(engine == "parakeet")
        for w in self._whisper_only:
            w.setEnabled(whisper)
        # The commit-lag spin obeys the engine's floor: a session clamps a
        # short lag anyway, so the control must not offer what the engine
        # will not run (#288 walk — the spin showed 0.5 under whisper while
        # the session ran 2.5). Granite tolerates the shorter lag.
        lag = self._fields.get("commit_lag_s")
        if lag is not None:
            floor = COMMIT_LAG_FLOORS_S.get(engine, 2.5)
            lag.setMinimum(floor)
            if lag.value() < floor:
                lag.setValue(floor)
        self._refresh_model_label()
        self._update_download_btn()
        self._update_install_btn()

    def _selected_download(self) -> tuple[str, str]:
        """(engine, model name) for the Download button right now."""
        engine = self._engine_value()
        name = self._torch_engine_selected()
        if name is not None:
            return engine, name
        return engine, self._selected_model()

    def _model_cached(self, name: str) -> bool:
        """The engine-aware availability check behind the label and button."""
        engine = self._engine_value()
        if engine == "granite":
            return gui_system._granite_available(name)
        if engine == "parakeet":
            return gui_system._parakeet_available(name)
        return gui_system._model_available(name)

    def reload(self) -> None:
        """Refresh every widget from the current config (file + defaults)."""
        cfg = load_config()
        file_keys = (
            "hotwords_file",
            "hallucination_tails_file",
            "cleanup_fillers_file",
            "cleanup_rules_file",
            "replacements_file",
            "voice_commands_file",
        )
        for key, widget in self._fields.items():
            if key in cfg:
                value = cfg[key]
                if key in file_keys and not str(value).strip():
                    # keep the sensible default entry (next to the settings)
                    # rather than showing an empty path
                    value = self._default_file_for(key)
                self._set_widget(key, widget, value)
        self._set_device(str(cfg.get("device", "auto")))
        self._set_engine(str(cfg.get("engine", "whisper")))
        self._apply_engine_state()
        self._corrections_error = ""
        self.hw_area.setPlainText(
            self._effective_list(cfg["hotwords"], "hotwords_file")
        )
        self.tails_area.setPlainText(
            self._effective_list(cfg["hallucination_tails"], "hallucination_tails_file")
        )
        self.fillers_area.setPlainText(
            self._effective_list(cfg["cleanup_fillers"], "cleanup_fillers_file")
        )
        # These two parsers treat only a leading '#' as a comment, so their
        # editors show whole lines (#463) — otherwise a phrase containing '#'
        # is displayed truncated and a reopen-and-save round trip corrupts
        # the file. The hotwords/tails/fillers contract is unchanged: those
        # lists cut at the first '#' anywhere.
        self.rules_area.setPlainText(
            self._effective_list(
                cfg["cleanup_rules"], "cleanup_rules_file", full_lines=True
            )
        )
        self.replacements_area.setPlainText(
            self._effective_list(
                cfg["replacements"], "replacements_file", full_lines=True
            )
        )
        self._refresh_model_label()
        self._refresh_cleanup_status()
        self._load_dictation_key()
        # The history list is a live view of the store, not configuration:
        # rebuild it from the file on every reload (reload runs at init and
        # on Revert; the monitor also refreshes when the tab is opened).
        self._pages["history"].refresh()
        self._say(self._corrections_error or self.tr("Settings reloaded from config."))

    # ---- save / revert / open ---------------------------------------------------
    def save(self) -> None:
        path = user_config_path()

        if self._corrections_error:
            QMessageBox.critical(
                self.window(), self.tr("Save failed"), self._corrections_error
            )
            return

        try:
            files = []
            inline = {}
            # Rule and substitution lines carry free-form phrases — a comma
            # inside one is content, so those split on lines only.
            lists = (
                ("hotwords", "hotwords_file", self.hw_area, r"[,;]"),
                ("tails", "hallucination_tails_file", self.tails_area, r"[,;]"),
                ("fillers", "cleanup_fillers_file", self.fillers_area, r"[,;]"),
                ("rules", "cleanup_rules_file", self.rules_area, None),
                ("replacements", "replacements_file", self.replacements_area, None),
            )
            for name, key, area, splitter in lists:
                p = self._fields[key].text().strip()
                lines = [
                    e.strip()
                    for line in area.toPlainText().splitlines()
                    for e in (re.split(splitter, line) if splitter else [line])
                    if e.strip()
                ]
                if p:
                    target = Path(p).expanduser()
                    files.append((name, target, self._corrections_body(target, lines)))
                inline[name] = [] if p else lines

            if path.is_file():
                doc = tomlkit.parse(path.read_text(encoding="utf-8"))
            else:
                # No file yet: seed the full sample (all keys, with comments),
                # then apply the values below.
                doc = tomlkit.parse(cli._sample_config_text())
            for key, widget in self._fields.items():
                if key == "strict_offline" and "DICTATE_STRICT_OFFLINE" in os.environ:
                    continue
                doc[key] = self._value_for(key, widget)
            doc["device"] = self._device_value()
            doc["engine"] = self._engine_value()
            doc["hotwords"] = ",".join(inline["hotwords"])
            doc["hallucination_tails"] = inline["tails"]
            doc["cleanup_fillers"] = inline["fillers"]
            doc["cleanup_rules"] = inline["rules"]
            doc["replacements"] = inline["replacements"]
            files.append(("config", path, tomlkit.dumps(doc)))
            warnings = settings_store.save_settings(files, path.parent)
        except settings_store.SaveError as exc:
            if exc.recovery:
                message = self.tr(
                    "Could not restore all files. Check these before retrying:"
                )
                message += "\n" + "\n".join(exc.recovery)
            else:
                message = self.tr("No changes saved.")
            QMessageBox.critical(
                self.window(),
                self.tr("Save failed"),
                "\n".join([message, str(exc), *exc.warnings]),
            )
            return
        except Exception as exc:
            QMessageBox.critical(
                self.window(),
                self.tr("Save failed"),
                self.tr("Could not prepare settings.") + f"\n{exc}",
            )
            return
        if warnings:
            QMessageBox.warning(
                self.window(), self.tr("Settings saved"), "\n".join(warnings)
            )
        self._say(
            self.tr("Saved to {p} - applies to the next session.").format(p=str(path))
        )
        self._apply_tray_visible()
        self._apply_dictation_key()

    def _launch_tray(self) -> None:
        """Start the tray icon in the background. A no-op if one is already
        running (the tray.pid lock in cmd_tray refuses the second launch
        cleanly), so this is safe to call unconditionally."""
        subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", "tray", "--detach"],
            capture_output=True,
            timeout=30,
            env=privacy.python_environment(),
        )

    def _apply_tray_visible(self) -> None:
        """The tray icon is a UI surface, not an engine setting: apply the
        checkbox right away (start or stop the icon + the login autostart
        entry) instead of waiting for a next session. A failure here never
        undoes the config write — the saved value is the source of truth and
        the next save (or `tays tray`) retries the effect."""
        from . import autostart, lifecycle

        visible = bool(self._fields["tray_visible"].isChecked())
        try:
            if visible:
                autostart.enable(sys.executable)
                self._launch_tray()
            else:
                lifecycle.stop_tray()
                autostart.disable()
        except Exception as e:
            QMessageBox.warning(
                self.window(),
                self.tr("Tray icon"),
                self.tr(
                    "Saved to config, but the tray icon could not be "
                    "started/stopped: {e}"
                ).format(e=e),
            )
            return
        self._say(
            self.tr("Tray icon: {s} (applied now)").format(
                s="on" if visible else "off"
            ),
            4000,
        )

    # ---- dictation key (issue #241) -------------------------------------------
    def _monitor_settings(self) -> QSettings:
        """Per-user UI state in monitor.conf next to config.toml - the engine's
        config stays free of desktop-binding chrome, the same reasoning as the
        Monitor's help-panel state. An explicit path (not the org/app form) so
        the file resolves from the *current* XDG_CONFIG_HOME on every access."""
        path = user_config_path().parent / "monitor.conf"
        return QSettings(str(path), QSettings.Format.IniFormat)

    def _load_dictation_key(self) -> None:
        """Show the persisted combo in the recorder. Revert is reload, so this
        is also what Revert restores."""
        combo = self._monitor_settings().value("dictation/key", "", str)
        self._dictation_saved = combo
        seq = QKeySequence(combo) if combo else QKeySequence()
        if seq.count() > 1:
            self._dictation_edit.clear()
            self._say(
                self.tr(
                    "Record a single key combination to replace the unsupported sequence."
                ),
                8000,
            )
            return
        self._dictation_edit.setKeySequence(seq)

    @staticmethod
    def _combo_has_modifier(seq) -> bool:
        """True when the recorded sequence carries Ctrl/Shift/Alt/Super. The
        recorder accepts bare keys; a bare key as a global binding would fire
        while typing, so save() refuses it (issue #241)."""
        return any(
            item.keyboardModifiers() != Qt.KeyboardModifier.NoModifier for item in seq
        )

    @staticmethod
    def _plain(text: str) -> str:
        """The steps carry markdown-ish emphasis for the terminal; a dialog
        would show the markers literally, so drop them instead of shipping
        HTML."""
        return text.replace("**", "").replace("`", "")

    def _apply_dictation_key(self) -> None:
        """Persist the recorded combo and act on it when it changed. The
        binding itself is desktop chrome, not an engine setting (same family
        as the tray icon): XFCE/Sway/Hyprland get it applied right away;
        KDE/GNOME/generic get the guidance steps personalised with the
        combo. The desktop keeps its previous binding until the user removes
        it there - clearing the record never reaches into the desktop's own
        shortcut settings."""
        from . import keybind

        seq = self._dictation_edit.keySequence()
        if seq.count() > 1:
            self._say(self.tr("Record a single key combination, not a sequence."), 8000)
            return
        combo = seq.toString() if seq.count() else ""
        if combo and not self._combo_has_modifier(seq):
            self._say(
                self.tr(
                    "Dictation key: pick a combo with at least one "
                    "modifier (Ctrl, Shift, Alt or Super) - a bare "
                    "key would fire while typing."
                ),
                8000,
            )
            return
        de = keybind._detect_de()
        cmd = keybind._toggle_command()
        s = self._monitor_settings()
        applied = s.value("dictation/applied", "", str)
        target = f"{de}:{cmd}:{combo}"
        if combo == self._dictation_saved and (
            not combo or de not in keybind.APPLY_DES or applied == target
        ):
            return
        s.setValue("dictation/key", combo)
        s.sync()  # on disk before a window-close can race app-quit
        self._dictation_saved = combo
        if not combo:
            s.remove("dictation/applied")
            s.sync()
            self._say(
                self.tr(
                    "Dictation key cleared - the desktop keeps its "
                    "existing binding until you remove it there."
                ),
                8000,
            )
            return
        if de in keybind.APPLY_DES:
            s.remove("dictation/applied")
            s.sync()
            ok, msg = keybind.apply_binding(combo, de=de, cmd=cmd)
            if ok:
                s.setValue("dictation/applied", target)
                s.sync()
                self._say(msg, 8000)
            else:
                QMessageBox.warning(
                    self.window(),
                    self.tr("Dictation key"),
                    msg
                    + "\n\n"
                    + self._plain(keybind.steps_for(de=de, combo=combo, cmd=cmd)),
                )
            return
        box = QMessageBox(
            QMessageBox.Icon.Information,
            self.tr("Dictation key"),
            self._plain(keybind.steps_for(de=de, combo=combo, cmd=cmd)),
            QMessageBox.StandardButton.Ok,
            self.window(),
        )
        copy_btn = box.addButton(
            self.tr("Copy command"), QMessageBox.ButtonRole.ActionRole
        )
        box.exec()
        if box.clickedButton() is copy_btn:
            QApplication.clipboard().setText(cmd)
            self._say(self.tr("Dictation command copied."), 4000)

    def _open_config_file(self) -> None:
        self._open_file(str(user_config_path()))

    def _open_file(self, path: str) -> None:
        try:
            target = Path(path.strip()).expanduser()
            if target.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
                return
        except (OSError, RuntimeError):
            pass
        QMessageBox.information(
            self.window(), self.tr("Open"), self.tr("No such file.")
        )


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = SettingsWindow()
    # Size the window to its content — with the compact tabs a fixed size
    # leaves an empty band at the bottom.
    win.adjustSize()
    win.show()
    return app.exec()
