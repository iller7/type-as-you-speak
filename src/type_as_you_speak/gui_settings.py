# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window (``tays gui``) and its entry point.

One implementation of every settings page, two hosts that compose it (issue
#222 — no window shows tabs within tabs): the standalone window tabs the
pages itself (Model & device / System / Corrections /
Typing/Stability / About), while the combined monitor window lifts the SAME
page widgets to its own top-level tabs and places the shared action row
below its strip. An embedded ``SettingsWindow``
is therefore a hidden logic owner (fields, tips, auto-save, downloads) —
never shown itself — and its status-line messages travel to the host through
the ``feedback`` signal.

The window reads the data tables (gui_data) and the system probing
(gui_system) through their owning modules, so a test that patches
``gui.gui_data.<name>`` / ``gui.gui_system.<name>`` reaches every caller.
The shared modules it calls into directly (privacy, setup, config) are patch
targets by identity, as before.

Issue #545 split the module without changing behaviour: the lifecycle
machinery lives in gui_lifecycle, the two hand-built pages are widgets in
gui_settings_pages, and the shared status bar lives in gui_status
(re-exported here for monitor and tests). Issue #701 turned the lifecycle
mixin into a controller the window HOLDS: it captures the widget
references it drives at construction, and the window routes its historical
lifecycle names to it (the HOST_FACING delegates installed below the class
body). Every patch target — QMessageBox, load_config, ModelDownload,
ToolInstall, the job click handlers — stays in this module.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import (
    QEvent,
    QFileSystemWatcher,
    QObject,
    QSettings,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QDesktopServices, QKeySequence, Qt
from PySide6.QtWidgets import (
    QApplication,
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
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QRadioButton,
    QSpinBox,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import tomlkit

from . import __version__
from . import config
from . import engines as _engines
from . import privacy, settings_store
from . import setup
from .gui_pages import HistoryPage, SystemPage, TypingPage
from .gui_lifecycle import SettingsLifecycleController
from .gui_settings_pages import CorrectionsPage, ModelPage

# StatusPanel + IDLE_STATUS are re-exported from here: monitor.py and the
# tests read them off gui_settings (issue #545 kept the import surface).
from .gui_status import IDLE_STATUS as IDLE_STATUS, StatusPanel
from .gui_help import AboutView, HelpPanel as HelpPanel
from .config import (
    correction_entries,
    load_config,
    monitor_conf_path,
    read_corrections,
    user_config_path,
    user_set_keys,
)
from . import gui_card, gui_data, gui_system, gui_wave
from .gui_download import ModelDownload, ToolInstall


class _CorrectionSpec(NamedTuple):
    """One corrections surface, declared once (#872 — the #798 pattern):
    reload, save and ``_default_file_for`` read every surface's plumbing
    from this table instead of hand-listing the keys. A key wired into one
    surface only — or a seventh corrections key missing here — fails the
    drift guard in tests/gui/test_corrections_registry.py."""

    key: str  # the config file key ("hotwords_file")
    name: str  # the save transaction's file name ("hotwords")
    inline: str | None  # the inline config key ("hotwords"); None: file-only
    inline_join: str | None  # inline serialization: "," for hotwords, lists otherwise
    default_file: str  # the natural home name next to the config file
    area: str | None  # the editor area attribute; None: no editor
    splitter: str | None  # save: the line splitter (None: whole lines)
    full_lines: bool  # reload: the leading-'#' comment contract (#463)
    loader: str  # the runtime loader that reads the file


_CORRECTIONS = (
    _CorrectionSpec(
        key="hotwords_file",
        name="hotwords",
        inline="hotwords",
        inline_join=",",
        default_file="hotwords.txt",
        area="hw_area",
        splitter=r"[,;]",
        full_lines=False,
        loader="load_hotwords",
    ),
    _CorrectionSpec(
        key="hallucination_tails_file",
        name="tails",
        inline="hallucination_tails",
        inline_join=None,
        default_file="hallucination-tails.txt",
        area="tails_area",
        splitter=r"[,;]",
        full_lines=False,
        loader="load_tail_lines",
    ),
    _CorrectionSpec(
        key="cleanup_fillers_file",
        name="fillers",
        inline="cleanup_fillers",
        inline_join=None,
        default_file="cleanup-fillers.txt",
        area="fillers_area",
        splitter=r"[,;]",
        full_lines=False,
        loader="_load_corrections",
    ),
    _CorrectionSpec(
        key="cleanup_rules_file",
        name="rules",
        inline="cleanup_rules",
        inline_join=None,
        default_file="cleanup-rules.txt",
        area="rules_area",
        splitter=None,
        full_lines=True,
        loader="load_cleanup_rules",
    ),
    _CorrectionSpec(
        key="replacements_file",
        name="replacements",
        inline="replacements",
        inline_join=None,
        default_file="replacements.txt",
        area="replacements_area",
        splitter=None,
        full_lines=True,
        loader="load_replacements",
    ),
    # The commands row has no editor and no inline list: user commands live
    # in the file only (#430/#719). The save contract still covers creating
    # the file — see save()'s area-is-None branch.
    _CorrectionSpec(
        key="voice_commands_file",
        name="voice-commands",
        inline=None,
        inline_join=None,
        default_file="voice-commands.txt",
        area=None,
        splitter=None,
        full_lines=True,
        loader="load_voice_commands",
    ),
)


class _LaunchTrayResult(QObject):
    """Carrier for the off-thread tray launch (#582). Parenting to the
    window means a late failure lands nowhere once it is gone."""

    failed = Signal(str)


def _heading_of(label_text: str) -> str:
    """The Help-panel heading a form label reads as: its first line, colon
    stripped - the words the field itself resolves for its heading."""
    lines = label_text.strip().splitlines()
    return lines[0].rstrip(":").strip() if lines else ""


def _scroll_into_view(widget: QWidget) -> None:
    """Scroll the widget's ancestor scroll area so the widget is on
    screen (#1198): a callout that rises beside its control is guidance
    the user must see, wherever they had scrolled to. A widget outside
    any scroll area needs no scroll."""
    host = widget.parentWidget()
    while host is not None and not isinstance(host, QScrollArea):
        host = host.parentWidget()
    if host is not None:
        host.ensureWidgetVisible(widget, 0, 8)


class SettingsWindow(QMainWindow):
    """The settings logic owner: builds every page once, owns the fields,
    tips, auto-save (#1026) and the model download. Standalone (``tays gui``) it
    shows itself — status panel + tab strip + action row. Embedded (a tab of
    the monitor window) it is a hidden child the host composes through
    :meth:`page` / :attr:`actions_widget`, and its status-line messages go
    out through :attr:`feedback` instead of a status bar of its own."""

    # #1026: the auto-save debounce — an edit settles this long before the
    # validated write fires. Short enough to feel immediate, long enough
    # to coalesce a burst of keystrokes into one write.
    _AUTOSAVE_DEBOUNCE_MS = 800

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

    # #1029: the KDE keep-above checkbox is a choice, not a restore — a
    # real check travels to the host (the Monitor opens its Help panel
    # with the desktop-side steps); programmatic restores stay silent.
    keep_above_changed = Signal(bool)

    # #1035: the save state is status information — the shared bar carries
    # it, the window owns it. The bar feeds from this signal plus an
    # initial sync (``StatusPanel.adopt_save_state``), so one implementation
    # serves both hosts. #1049: settled-ness rides the signal — the bar
    # fades the settled words after their hold, and it does not know the
    # words, so the door carries an explicit settled flag.
    save_state_changed = Signal(str, bool)

    # The first-run journey's advance (#990): the download child reported a
    # validated success while the journey was active — the monitor flashes
    # the global Start in place and says the same words as the step guide.
    model_validated = Signal()

    # The journey's guidance content moved while the user watches (#1028):
    # a newly-chosen blocked engine began it, or a successful tool install
    # re-pointed the callout — the monitor re-pushes the step guide (the
    # panel is the monitor's surface; the window never reaches into it).
    journey_refocused = Signal()

    def __init__(self, embedded: bool = False) -> None:
        super().__init__()
        self._embedded = embedded
        self.setWindowTitle(
            self.tr("tays Dictation ({v}) - settings").format(v=__version__)
        )
        icon = gui_system._icon()
        if icon:
            self.setWindowIcon(icon)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # ---- shared session bar (status line + Start/Stop) ------------------
        # #1035: the window owns the save state's words; the bar carries
        # them. Set before the panel exists so the initial sync has words.
        # #1049: the initial state is the settled one — the bar's first
        # sync fades it after its hold like every settled state.
        self._save_state = self.tr("All changes saved")
        self._save_state_settled = True
        # The one StatusPanel implementation, shared with the combined window.
        # When this window is embedded as a tab, the parent already shows that
        # bar above every tab, so we don't build a second one here (no duplicate
        # status bar, no duplicate Start/Stop).
        self._status = None if embedded else StatusPanel(self, central)
        if self._status is not None:
            self._status.sessionFeedback.connect(self.statusBar().showMessage)
            self._status.adopt_save_state(self)
            root.addWidget(self._status)

        # ---- pages (built once; the hosts compose them) ------------------------
        # key -> widget; populated by the builders below.
        self._fields: dict[str, QWidget] = {}
        # (config key, widget) pairs the engine switch greys according to
        # config.ENGINE_SCOPE (#752): one applicability registry drives the
        # grey-out rule, so a control the selected engine cannot honour is
        # never left enabled as a false affordance. A key absent from the
        # registry applies to every engine. The whisper-only set is #274
        # step 5 / #288's greyed controls, codified.
        self._scope_widgets: list[tuple[str, QWidget]] = []
        # widget -> context-help text (Help panel on hover/focus)
        self._tips: dict[QWidget, str] = {}
        # widget -> explicit heading for the panel (when the form label or
        # the widget's own text can't name the field)
        self._titles: dict[QWidget, str] = {}

        # The language combo is a VIEW of the active engine's language:
        # each engine keeps its own value here (whisper's is config
        # `language`, cohere's `cohere_language`), so switching engines
        # never carries one engine's choice into another, and save writes
        # both keys back. reload() refreshes both from the config.
        self._lang_values = {"whisper": "en", "cohere": "auto"}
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
        model_page = ModelPage(self)

        system_page = SystemPage(self)
        self._dictation_edit = system_page.dictation_edit
        self._register(self._dictation_edit, gui_data.TIPS["dictation_key"])

        corrections = CorrectionsPage(self)

        typing_page = TypingPage(self)
        history_page = HistoryPage(self)
        self._register(history_page.filter_edit, gui_data.TIPS["history_filter"])
        # #683: each history row streams its own help — the entry's full
        # text and stamp on hover — through the window's one help stream,
        # so the Help panel reads row hover like every other field.
        history_page.entry_help.connect(self.help_tip)
        for page in (system_page, typing_page, history_page):
            for key, widget in page.fields.items():
                self._fields[key] = widget
                self._register(widget, gui_data.TIPS[key])
        # #970: the bug-report button is an action, not a settings field, so
        # it is not in page.fields — it is registered here like the other
        # non-field surfaces (the dictation key, the history filter). The
        # Help panel is the help surface, so hovering or tabbing to it
        # streams its TIPS entry instead of the button carrying a native
        # tooltip; its heading is the button's own label.
        self._register(
            system_page.bug_report_button,
            gui_data.TIPS["bug_report"],
            title=system_page.bug_report_button.text(),
        )
        # #989: the input-fix button is an action like the bug report —
        # registered here, not in page.fields; the Help panel is the help
        # surface (#970), so the button carries no native tooltip.
        self._register(
            system_page.input_fix_btn,
            gui_data.TIPS["input_fix"],
            title=system_page.input_fix_btn.text(),
        )
        # #830: picking an appearance is a preview, not a commitment — the
        # choice applies the moment it is selected (auto-save persists it),
        # so the list never feels dead.
        self._fields["appearance"].currentIndexChanged.connect(
            lambda _index: self._apply_appearance()
        )
        # #1029: the keep-above checkbox is a choice when the user flips
        # it — the slot stays silent under the reload guard, so only a
        # real click reaches the host (the Monitor opens its Help panel).
        self._fields["keep_above"].toggled.connect(self._on_keep_above_toggled)
        # #1046: the pill's checkbox is the pill's switch — checking
        # opens the pill, clearing closes it. The slot stays silent
        # under the same reload guard, so only a real flip acts.
        self._fields["pill_mode"].toggled.connect(self._on_pill_choice)
        self._scope_widgets.extend(typing_page.scope_widgets)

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

        # #1072: the broken-file state — the episode flag for the
        # backup-before-overwrite (one backup per broken episode, reset
        # when the file parses cleanly again), and the callout labels:
        # one row per broken setting, created on demand beside the
        # affected control, plus the landing page's top row for what the
        # salvage cannot attribute. Both ride the page into whichever
        # host composes it. This state precedes the lifecycle section
        # below on purpose: the engine selection applied there fires the
        # radios' toggled wiring, and the language row's membership check
        # (#1080) raises or stands down its late-feed problem mid-pass —
        # the renderer must find every store it reads already there.
        self._broken_file_backed_up = False
        self._problem_callouts: dict[str, QLabel] = {}
        # The settings whose callout the previous refresh already showed
        # (#1198): a callout that rises for the first time is scrolled
        # into view, one that merely persists stays put.
        self._problem_seen: set[str] = set()
        self._problem_top_callouts: dict[QWidget, QLabel] = {}
        # #1080: the one setting-validation layer every control shares. The
        # GUI-side problems (a loaded value the widget cannot represent — a
        # spinner outside its own range, a combo holding a value outside its
        # option set) ride the SAME feed and the SAME per-setting callout as
        # the config layer's, keyed on widget type — no setting grows its own
        # handler. `_unrepresentable` remembers the loaded values the widget
        # clamped / fell back from, so a save never writes the clamped display
        # back over the user's value (the #874 floating-cadence precedent); a
        # real user edit of such a control lifts the key's skip.
        self._widget_problems: list[dict] = []
        self._unrepresentable: dict[str, object] = {}
        self._unrep_edit_wired: set[int] = set()
        # #1080: the late feeds — problems a source OUTSIDE the validation
        # pass discovered (the input-device listing landing off-thread,
        # the language row's per-engine rebuild). One channel into the one
        # callout renderer; reload's validation pass resets its own feeds
        # and never these — the raisers re-raise or stand them down from
        # their own source, so a repaired file or a picked source leaves
        # no stale row behind.
        self._runtime_problems: dict[str, dict] = {}
        # The callout's treatment bakes the scheme's tokens, so the flip
        # re-derives the rows through the one refresh — a bound method,
        # per the #922 contract. Connected for both hosts: the pages
        # travel with the monitor.
        gui_wave.scheme_changed.connect(self._refresh_problem_callouts)

        # ---- lifecycle controller (#701: composition, not inheritance) ----
        # Built once every page exists: it captures each widget reference
        # it drives, so a widget renamed away in a builder fails HERE —
        # loudly, at window construction — instead of silently breaking a
        # lifecycle method at some later tick.
        self._lifecycle = SettingsLifecycleController(self)
        # The pages build widgets only; the lifecycle state they used to
        # establish during construction applies here, once the controller
        # exists: the engine selection (the radios' toggled wiring then
        # applies the engine state — idempotent, and reload() applies it
        # again), the input-device enumeration, and the model row's first
        # paint.
        self._set_engine(str(load_config().get("engine", "whisper")))
        self._load_input_devices()
        self._refresh_model_label()
        self._update_download_btn()

        # ---- actions (one row, shared by every settings page) ------------------
        # Parented like the pages: the host places this widget once (standalone
        # layout or monitor action row); a parentless actions widget would
        # outlive the window and crash the shutdown walk (Qt 6.12).
        self._actions_widget = QWidget(self)
        av = QVBoxLayout(self._actions_widget)
        av.setContentsMargins(0, 0, 0, 0)
        av.setSpacing(4)
        actions = QHBoxLayout()
        # #1026: the row unbusies — auto-save replaces Save (a field edit
        # settles, validates and writes on its own), and Revert's job
        # (restoring the disk state) belongs to the config-file watcher
        # and Reset now. #1035: the state label left the row — status
        # information lives in the status bar (the window owns the words,
        # the bar carries them), so the row is actions only.
        self.reset_btn = QPushButton(self.tr("Reset to defaults…"))
        self.reset_btn.clicked.connect(self.reset_to_defaults)
        self.open_btn = QPushButton(self.tr("Open config file"))
        self.open_btn.clicked.connect(self._open_config_file)
        # #992: the settings family wears the designed register — the one
        # styling language (gui_card), not native buttons sitting beside
        # the themed Live row. The words stay the text and the accessible
        # names; the flip walk re-wears them (standalone: below, the
        # window owns its connection; embedded: the host walks the whole
        # window).
        for b in (self.reset_btn, self.open_btn):
            gui_card.style_plain_button(b)
        actions.addStretch(1)
        actions.addWidget(self.reset_btn)
        actions.addWidget(self.open_btn)
        av.addLayout(actions)
        # #1025: the row streams like every control — the buttons explain
        # what they do (the Reset tip answers the old "Reset vs Revert"
        # question in the words of the row that exists now: Revert left
        # with auto-save, #1026). The save state's own help entry moved
        # with the label to the shared bar (#1035).
        self._register(
            self.reset_btn,
            gui_data.TIPS["reset_defaults"],
            title=self.tr("Reset to defaults…"),
        )
        self._register(
            self.open_btn,
            gui_data.TIPS["open_config_file"],
            title=self.tr("Open config file"),
        )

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
            # #836: the standalone strip wears the SAME tokens as the
            # Monitor's — one implementation (gui_wave.style_tab_bar) —
            # and the scheme bridge restyles it live. The connection is
            # made only here: the embedded window never shows a strip of
            # its own, its host owns that.
            gui_wave.scheme_changed.connect(self._apply_tab_chrome)
            self._apply_tab_chrome()
            # #992: the register flip too — the standalone window walks
            # its own subtree; the embedded window's host walks the whole
            # window instead, so the connection lives only here, like the
            # tab strip's above.
            gui_wave.scheme_changed.connect(self._restyle_action_buttons)
        # Embedded: the host lifts page() widgets into its own tab strip and
        # places actions_widget where it wants; this window shows nothing
        # itself (stays a hidden child of the host).

        # #1026: auto-save machinery first — reload() below settles the
        # initial state against it.
        self._last_written_content: str | None = None
        # #1160: the config content the window last loaded — the directory
        # watch fires for every file in the directory (monitor.conf lives
        # beside config.toml), so a change reloads only when config.toml
        # itself differs from this.
        self._seen_config_content: str | None = None
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.timeout.connect(self._autosave)
        self._config_watcher = QFileSystemWatcher(self)
        self._config_watcher.fileChanged.connect(self._config_file_changed)
        # #1160: the file may not exist yet (a fresh install's first run),
        # and addPath on an absent path is a no-op — watch its directory
        # too, so the file's creation is detected and the watch moves onto
        # it. directoryChanged carries that event.
        self._config_watcher.directoryChanged.connect(self._config_dir_changed)
        self._watch_config_path()
        # #1029: the restore guard's state — set while reload's widget pass
        # runs, so a programmatic keep-above or pill set stays silent (the
        # checkboxes' connections above are live by now; the first
        # programmatic set is the reload below).
        self._applying_config = False
        self.reload()
        # The pages exist now, so each field's form-row label can join the
        # hover stream (issue #244) - see _wire_row_labels.
        self._wire_row_labels()
        # Every config widget's change signal feeds one debounce; the
        # snapshot comparison at fire time is the single source of truth,
        # so churn that lands no real change (an engine switch populating
        # combos, an external reload) writes nothing. The walk runs after
        # reload() — the load itself must not flash the state label — and
        # here, before the host lifts the pages into its tab strip, while
        # they are still children of this window. The History page's
        # filter box is the one text field that is not configuration: it
        # is skipped, or every filter keystroke would flash the label.
        history = self._pages["history"]
        for widget in self.findChildren(QWidget):
            if isinstance(widget, (QLineEdit, QPlainTextEdit)):
                if isinstance(widget, QLineEdit) and history.isAncestorOf(widget):
                    continue  # the filter searches the store, not the config
                widget.textChanged.connect(self._note_activity)
            elif isinstance(widget, (QCheckBox, QRadioButton)):
                widget.toggled.connect(self._note_activity)
            elif isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._note_activity)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                widget.valueChanged.connect(self._note_activity)
        # The dictation-key recorder is its own widget family (and its
        # record lives in monitor.conf, not config.toml), but a recorded
        # change must still settle — the snapshot carries the combo, so
        # the save path runs and the record lands (#1026).
        self._dictation_edit.keySequenceChanged.connect(self._note_activity)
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
        """The Reset / Open-config row with its save-state label — ONE
        widget, placed once per host: every settings page writes through
        the same auto-save, so the row shows on whichever settings-family
        tab is active."""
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

    # ---- model picker: notched slider + availability + download ----------------
    def _download_clicked(self) -> None:
        # The job class is resolved from THIS module at call time — tests
        # patch gui_settings.ModelDownload (#545 kept that patch surface);
        # the orchestration itself is lifecycle and lives in the
        # controller (#701).
        self._lifecycle._download_clicked(ModelDownload)

    def _install_clicked(self) -> None:
        """One-click installation of the engine tools: the job class stays
        patchable under gui_settings.ToolInstall (as ModelDownload above);
        the orchestration lives in the controller (#701)."""
        self._lifecycle._install_clicked(ToolInstall)

    def closeEvent(self, event) -> None:
        self.teardown()
        super().closeEvent(event)

    def teardown(self) -> None:
        """Own the window's teardown (#803): stop the status timer and
        shut the job lifetime down. The shutdown runs even if the timer
        stop raises — the monitor's old closeEvent swallowed everything
        around both, so a raising stop could skip the shutdown. Hosts
        (the monitor closing over the embedded window) call this instead
        of reaching for the privates."""
        try:
            self._timer.stop()
        finally:
            self.shutdown_downloads()

    def shutdown_downloads(self) -> None:
        """Stop any in-flight download/install child cleanly. The window's
        own closeEvent calls this, and so does the monitor when it closes
        over an embedded window (it owns the embedded window's job
        lifetime)."""
        self._lifecycle.shutdown_downloads()

    def guidance_target(self):
        """The button that fixes whatever blocks Start, or None when the
        engine is ready (#288 rule, exposed publicly — #803: the rule
        lives on the controller with its data; the monitor relays it
        instead of re-deriving it from privates)."""
        return self._lifecycle.guidance_target()

    # The first-run journey's public interface (#990) — the same #803
    # relay shape: the journey state and the callout row live on the
    # controller (the guidance rule's data owner), the monitor conducts
    # through these names.
    def journey_begin(self) -> None:
        """The guidance firing (a blocked open or a refused Start)
        begins the journey; the callout row rises with it."""
        self._lifecycle.journey_begin()

    def journey_state(self) -> tuple[bool, int]:
        """(active, step) — the journey's current state."""
        return self._lifecycle.journey_state()

    def journey_note_started(self) -> None:
        """The first Start press completes the step guide's Step 2."""
        self._lifecycle.journey_note_started()

    def journey_end(self) -> None:
        """The ✕ dismissal ends the journey; a later refusal begins it
        again."""
        self._lifecycle.journey_end()

    def refresh_callouts(self) -> None:
        """Re-derive the callout row (language, slot, visibility) from
        the journey state, the engine choice and the guidance rule —
        also the scheme flip's re-style path (the row's treatment is
        token-driven)."""
        self._lifecycle.refresh_callouts()

    def journey_step_guide(self) -> tuple[str, str] | None:
        """The Help panel's first-run content: the journey's current
        step as (title, body), or None when the journey is not active
        (#990 — the panel's step guide is the journey's carrier)."""
        return self._lifecycle.journey_step_guide()

    def status_line(self, st: dict) -> str:
        """The shared bar's declared host interface (#803): the status
        line the StatusPanel shows for a session state. Routes to the
        controller's ``_status_line`` at call time, like every host-
        facing name — patchable on the window."""
        return self._status_line(st)

    def tays(self, *args: str):
        """The shared bar's declared host interface (#803): run one
        ``tays`` command for the panel's session buttons. Routes to the
        controller's ``_tays`` at call time — patchable on the window."""
        return self._tays(*args)

    def _log_download(self, outcome: str, exit_code: int) -> None:
        """The download log write — the implementation lives on the
        controller (its download lifecycles call it there). This adapter
        keeps the window's historical surface, including the unbound
        ``SettingsWindow._log_download(None, ...)`` call shape the FIFO
        regression test uses: the write needs no instance state (#701)."""
        SettingsLifecycleController._log_download(outcome, exit_code)

    # ---- corrections: one editor per list + one optional file ----------------
    def _default_file_for(self, key: str) -> str:
        """The natural home for a list file (next to the settings file) —
        offered in the field when the config has no entry yet, so there is
        always a visible, sensible path; saving with it creates the file."""
        for spec in _CORRECTIONS:
            if spec.key == key:
                return str(user_config_path().parent / spec.default_file)
        return str(user_config_path().parent / (key + ".txt"))

    def _effective_list(
        self, inline: str | list[str], file_key: str, *, full_lines: bool = False
    ) -> str:
        # Reload has already resolved the default location in the path field.
        try:
            target = Path(self._fields[file_key].text().strip()).expanduser()
            text = read_corrections(target, missing_ok=True)
        except (OSError, UnicodeError, RuntimeError):
            self._corrections_error = self.tr(
                "Could not read corrections. Check the file path, permissions and UTF-8 encoding — the next change saves once it reads."
            )
            text = ""
        return "\n".join(correction_entries(inline, text, full_lines=full_lines))

    @staticmethod
    def _corrections_body(target: Path, lines: list[str], sample: str = "") -> str:
        """Keep the existing header and refuse to overwrite an unreadable file.
        #868: a missing file the editor has nothing to write is created
        pre-populated with the bundled worked sample — a created file never
        starts empty and teaches the format. A save carrying the editor's
        lines writes those lines as before: the user's content is never
        padded with the sample's starter entries."""
        if not target.exists() and not lines and sample:
            return sample
        header = []
        for line in read_corrections(target, missing_ok=True).splitlines():
            if line.strip() and not line.strip().startswith("#"):
                break
            header.append(line)
        return "".join(line + "\n" for line in header + lines)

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
        if key == "cohere_model":
            return self._cohere_selected()
        if key == "history_retention":
            # The combo's display text is prose; the stored value is the
            # item's data ("off" | "7d" | "30d").
            return widget.currentData()
        if key == "appearance":
            # The combo's display text is prose; the stored value is the
            # item's data ("system" | "light" | "dark") (#830).
            return widget.currentData()
        if key == "input_device":
            # The picker's text IS the stored source name (#431) — items
            # are device names, so no data/text mapping is needed.
            return widget.currentText().strip() or "default"
        if isinstance(widget, QSlider):
            return self._selected_model()
        if key == "language":
            # The combo is the active engine's view; `language` is
            # whisper's knob and keeps whisper's value even while another
            # engine is showing (save writes cohere's separately).
            return self._lang_values["whisper"]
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
            self._granite_repo = name if gui_data._model_picker_is_repo(name) else None
            widget.setText(self._granite_selected())
            return
        if key == "parakeet_model":
            name = str(value).strip()
            self._parakeet_repo = name if gui_data._model_picker_is_repo(name) else None
            widget.setText(self._parakeet_selected())
            return
        if key == "cohere_model":
            name = str(value).strip()
            notch = gui_data._model_picker_notch(key, name)
            widget.setValue(notch if notch >= 0 else 0)
            # set AFTER setValue: the valueChanged handler clears
            # _cohere_repo, so a custom id would be wiped immediately
            # otherwise (the whisper slider's ordering lesson, #690)
            self._cohere_repo = name if gui_data._model_picker_is_repo(name) else None
            return
        if key == "history_retention":
            index = widget.findData(str(value).strip())
            # An unknown saved value shows "keep everything" — the same
            # safe direction the purge itself takes.
            widget.setCurrentIndex(index if index >= 0 else 0)
            return
        if key == "appearance":
            index = widget.findData(str(value).strip().lower())
            # An unknown saved value shows "System Default" (index 0),
            # the same safe default the palette resolution takes (#830).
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
            self._lifecycle.model_custom = None if rank is not None else str(value)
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

    def reload(self) -> None:
        """Refresh every widget from the current config (file + defaults)."""
        cfg = load_config()
        # #1160: record what the file held — the watcher's directory events
        # compare against this, so only a real config.toml change reloads.
        try:
            self._seen_config_content = user_config_path().read_text(encoding="utf-8")
        except OSError:
            self._seen_config_content = None
        file_keys = frozenset(spec.key for spec in _CORRECTIONS)
        # #1029: the widget pass restores stored state — it is no choice.
        # The keep-above and pill checkboxes' programmatic sets stay
        # silent; only a real user flip acts (#1028's lesson). The rest of
        # reload touches no choice-shaped surface, so the guard covers
        # just this loop.
        self._applying_config = True
        try:
            for key, widget in self._fields.items():
                if key in cfg:
                    value = cfg[key]
                    if key in file_keys and not str(value).strip():
                        # keep the sensible default entry (next to the settings)
                        # rather than showing an empty path
                        value = self._default_file_for(key)
                    self._set_widget(key, widget, value)
        finally:
            self._applying_config = False
        # The language values are refreshed after the widget pass, not
        # before: _set_widget for `language` writes the whisper display
        # into the combo, and the combo's sync handler would otherwise
        # store it under whichever engine is active until the rebuild
        # below swaps the view.
        self._lang_values["whisper"] = str(cfg.get("language"))
        self._lang_values["cohere"] = str(cfg.get("cohere_language"))
        self._set_device(str(cfg.get("device")))
        self._set_engine(str(cfg.get("engine")))
        self._apply_engine_state()
        self._corrections_error = ""
        # The rules and replacements parsers treat only a leading '#' as a
        # comment, so their editors show whole lines (#463 — the registry's
        # full_lines flag) — otherwise a phrase containing '#' is displayed
        # truncated and a reopen-and-save round trip corrupts the file. The
        # hotwords/tails/fillers contract is unchanged: those lists cut at
        # the first '#' anywhere.
        for spec in _CORRECTIONS:
            if spec.area is None:
                continue
            getattr(self, spec.area).setPlainText(
                self._effective_list(
                    cfg[spec.inline], spec.key, full_lines=spec.full_lines
                )
            )
        self._refresh_model_label()
        self._refresh_cleanup_status()
        self._load_dictation_key()
        # The history list is a live view of the store, not configuration:
        # rebuild it from the file on every reload (reload runs at init, on
        # an external config change (#1026) and after Reset; the monitor
        # also refreshes when the tab is opened).
        self._pages["history"].refresh()
        # #1026: the widgets now mirror the file — the snapshot is the
        # state the debounce compares against, the label says so, and any
        # signal the reload itself fired is settled (it lands no change).
        self._saved_snapshot = self._config_snapshot()
        # #1160: the watch follows the file — re-run it so a file that
        # appeared, was recreated or was deleted since the last settle is
        # watched again (the directory watch covers the absent case).
        self._watch_config_path()
        # #1061: the tray baseline is the state the file just loaded — the
        # running tray mirrors the config, so the first save after opening
        # (or after an external reload) does not re-apply and re-announce a
        # tray nobody moved.
        self._tray_applied_visible = bool(self._fields["tray_visible"].isChecked())
        self._autosave_timer.stop()
        self._set_save_state(self.tr("All changes saved"), True)
        # #1080: the shared validation pass runs over the values the widget
        # pass just loaded — a spinner clamped or a combo fallen-back-from
        # rises beside its control. It feeds the one callout below.
        self._validate_loaded_values(cfg)
        # #1072: the callout mirrors whatever the file just loaded — a
        # broken file's problems rise here, a fixed file stands them down.
        self._refresh_problem_callouts()
        self._say(self._corrections_error or self.tr("Settings reloaded from config."))

    def _on_keep_above_toggled(self, checked: bool) -> None:
        """#1029: the checkbox is a choice only when the user flips it —
        a reload's programmatic set runs under the guard and stays
        silent. A real check travels to the host: the Monitor opens its
        Help panel with the desktop-side steps. Unchecking just persists
        off — no panel, no noise."""
        if self._applying_config:
            return
        self.keep_above_changed.emit(checked)

    def _on_pill_choice(self, checked: bool) -> None:
        """#1046: the checkbox is the pill's switch — checking opens the
        pill right away, clearing closes it. A programmatic set (a
        reload's restore, the Monitor's button mirroring the pill) runs
        under the guard and stays silent: the restore is no choice
        (#1028's lesson, #1029's guard)."""
        if self._applying_config:
            return
        from . import lifecycle  # deferred: the CLI-side control plane

        if checked:
            lifecycle.show_pill()
        else:
            lifecycle.stop_pill()

    def apply_pill_state(self, up: bool) -> None:
        """#1046: the Monitor's Show/Hide Pill button mirrors the pill's
        reality into the setting — the checkbox follows the pill. The
        write settles at once rather than on the debounce: the child the
        button spawns reads the setting itself (and records it open), so
        a stale false still on disk would come back as a conflict
        question (#1026's pending-edit path)."""
        self._applying_config = True
        try:
            self._fields["pill_mode"].setChecked(up)
        finally:
            self._applying_config = False
        self._autosave()

    # ---- save / auto-save / open ------------------------------------------------
    def save(self, quiet: bool = False) -> None:
        """Write the form to disk. ``quiet`` skips the status-line message
        — the auto-save path lets the state label carry it instead
        (#1026); an explicit call still says where it wrote."""
        path = user_config_path()

        if self._corrections_error:
            # #1026: the auto-save path validates before it writes
            # (_check_corrections_readable), so this gate is the explicit
            # save's modal — a quiet caller routes the reason to the line.
            self._report_save_failure(self._corrections_error, quiet)
            return

        try:
            files = []
            inline = {}
            # Rule and substitution lines carry free-form phrases — a comma
            # inside one is content, so those split on lines only (the
            # registry's splitter field carries that contract).
            for spec in _CORRECTIONS:
                p = self._fields[spec.key].text().strip()
                if spec.area is None:
                    # The commands row has no editor, but the save contract
                    # covers it like the list files (#719): saving with the
                    # path the field shows creates the file, so a session
                    # never reads a configured-but-absent one. The file is
                    # the source of truth for its own content, so only a
                    # missing one is created — inside the same transaction,
                    # where a failed save rolls it back like any other file.
                    # An existing file is left untouched (reading it back
                    # would risk newline translation, and it needs no
                    # rewrite). #868: with no editor to fill it, the created
                    # file is the worked sample itself — never empty.
                    if p:
                        target = Path(p).expanduser()
                        if not target.exists():
                            files.append(
                                (
                                    spec.name,
                                    target,
                                    setup.bundled_correction_sample(spec.key),
                                )
                            )
                    continue
                area = getattr(self, spec.area)
                lines = [
                    e.strip()
                    for line in area.toPlainText().splitlines()
                    for e in (
                        re.split(spec.splitter, line) if spec.splitter else [line]
                    )
                    if e.strip()
                ]
                if p:
                    target = Path(p).expanduser()
                    sample = setup.bundled_correction_sample(spec.key)
                    files.append(
                        (
                            spec.name,
                            target,
                            self._corrections_body(target, lines, sample),
                        )
                    )
                if spec.inline is not None:
                    inline[spec.inline] = [] if p else lines

            if path.is_file():
                try:
                    doc = tomlkit.parse(path.read_text(encoding="utf-8"))
                except tomlkit.exceptions.TOMLKitError:
                    # #1072: the file cannot be parsed whole — no popup,
                    # no dead end: back it up once per episode (the .bak-
                    # pattern the Reset uses), then take the fresh-file
                    # path below — seed the sample and write the widgets
                    # over it. The callout names what the file could not
                    # supply; the backup keeps the original reversible by
                    # hand. #896's never-overwrite failsafe is superseded
                    # by back-up-then-write, the maintainer's call.
                    if not self._broken_file_backed_up:
                        config.backup_user_config()
                        self._broken_file_backed_up = True
                    doc = tomlkit.parse(setup.bundled_sample_text())
            else:
                # No file yet: seed the full sample — the bundled commented
                # file when present, exactly like the reset button and
                # `tays setup` (#807: one seeding owner, one file shape) —
                # then apply the values below.
                doc = tomlkit.parse(setup.bundled_sample_text())
            # #874: the cadence spin floats with the engine default while the
            # user has not set the key (#752), and user_set_keys' contract is
            # that a default is never a choice — so a save must not flatten
            # the floating default into the file. A fresh file's seeded sample
            # carries the key too (the bundled sample ships it uncommented);
            # the skip drops it there as well, so a product-created file never
            # invents a choice either. An explicit key or a user-edited value
            # saves as before.
            user_keys = user_set_keys()
            default_cadence = float(
                load_config(self._engine_value())["transcribe_every_s"]
            )
            floating_cadence = False
            for key, widget in self._fields.items():
                if key == "strict_offline" and "DICTATE_STRICT_OFFLINE" in os.environ:
                    continue
                if (
                    key == "transcribe_every_s"
                    and "transcribe_every_s" not in user_keys
                    and widget.value() == default_cadence
                ):
                    floating_cadence = True
                    continue
                if key in self._unrepresentable:
                    # #1080: the widget could not represent the loaded value
                    # (it clamped the spinner or fell the combo back). Writing
                    # that display value would clobber the user's value in
                    # silence — the callout is the signal, and the file keeps
                    # the user's value. A real user edit lifts the key from the
                    # set (#1080's edit hook), and that choice saves as one.
                    continue
                doc[key] = self._value_for(key, widget)
            if floating_cadence and not path.is_file() and "transcribe_every_s" in doc:
                del doc["transcribe_every_s"]
            doc["device"] = self._device_value()
            doc["engine"] = self._engine_value()
            doc["cohere_language"] = self._lang_values["cohere"]
            for spec in _CORRECTIONS:
                if spec.inline is None:
                    continue
                value = inline[spec.inline]
                doc[spec.inline] = (
                    spec.inline_join.join(value) if spec.inline_join else value
                )
            config_text = tomlkit.dumps(doc)
            files.append(("config", path, config_text))
            warnings = settings_store.save_settings(files, path.parent)
        except settings_store.SaveError as exc:
            if exc.recovery:
                message = self.tr(
                    "Could not restore all files. Check these before retrying:"
                )
                message += "\n" + "\n".join(exc.recovery)
            else:
                message = self.tr("No changes saved.")
            self._report_save_failure(
                "\n".join([message, str(exc), *exc.warnings]), quiet
            )
            return
        except Exception as exc:
            self._report_save_failure(
                self.tr("Could not prepare settings.") + f"\n{exc}", quiet
            )
            return
        # #1026: the write landed — the watcher's content guard learns
        # what the window last wrote (its own echo is not an external
        # change), the snapshot becomes the state the label compares
        # against, and a file this save created starts being watched.
        self._last_written_content = config_text
        # #1160: the file now holds what this save wrote — the seen
        # content follows, so the watcher's echo and any directory event
        # from the write compare against the current state.
        self._seen_config_content = config_text
        # #1072: the file on disk is what this save wrote — it parses,
        # the broken episode closed (the next one backs up again), and
        # the callout stands down.
        self._broken_file_backed_up = False
        self._refresh_problem_callouts()
        self._saved_snapshot = self._config_snapshot()
        self._watch_config_path()
        if warnings:
            # #1026: the auto-save path never modals — even the rare
            # close-error warnings ride the status line there.
            if quiet:
                self._say("\n".join(warnings))
            else:
                QMessageBox.warning(
                    self.window(), self.tr("Settings saved"), "\n".join(warnings)
                )
        # No blanket "applies to the next session": the tray and the
        # appearance apply immediately (each names its own effect below), and
        # a single latency claim across every setting contradicted them (#925).
        if not quiet:
            self._say(self.tr("Saved to {p}.").format(p=str(path)))
        self._apply_tray_visible()
        self._apply_dictation_key()
        self._apply_appearance()

    def _report_save_failure(self, text: str, quiet: bool) -> None:
        """#1026: a failed write is reported where the user can see it —
        an explicit save still modals, while the auto-save path lets the
        state label ("Unsaved changes") and the status line carry it: no
        modal per settle while the problem persists."""
        if quiet:
            self._say(text)
        else:
            QMessageBox.critical(self.window(), self.tr("Save failed"), text)

    # ---- auto-save (#1026) ------------------------------------------------------
    def _config_snapshot(self) -> dict:
        """The canonical saved state: every value the write path takes
        from the widgets, in one comparable dict. The debounce compares
        against the last saved snapshot, so programmatic churn that lands
        no real change writes nothing. Keep it in step with save(): a
        value save() takes from a widget belongs here too."""
        snap = {
            key: self._value_for(key, widget) for key, widget in self._fields.items()
        }
        for spec in _CORRECTIONS:
            if spec.area is not None:
                snap["__area__" + spec.key] = getattr(self, spec.area).toPlainText()
        snap["__engine__"] = self._engine_value()
        snap["__device__"] = self._device_value()
        snap["__cohere_language__"] = self._lang_values["cohere"]
        # The dictation-key recorder persists through the save path to
        # monitor.conf, not to config.toml — but a recorded change still
        # needs a settle to run that path (#1026).
        snap["__dictation_key__"] = self._dictation_edit.keySequence().toString()
        return snap

    def save_state_text(self) -> str:
        """#1035: the window's save state — the shared bar carries the
        same words through ``save_state_changed``."""
        return self._save_state

    def save_state_settled(self) -> bool:
        """#1049: whether the current state is the settled one — the
        bar's initial sync reads it here (the construction emit predates
        the connection)."""
        return self._save_state_settled

    def _set_save_state(self, text: str, settled: bool) -> None:
        """One door for the state: the words update and the bar follows
        (#1035 — the five former label writes all come through here).
        #1049: the settled flag is explicit at every call site — the bar
        never compares words (two states could share a translation)."""
        self._save_state = text
        self._save_state_settled = settled
        self.save_state_changed.emit(text, settled)

    def _note_activity(self, *_args) -> None:
        """A config widget moved: the state says so, and the debounce
        settles the write (#1026; the words ride the shared bar, #1035)."""
        self._set_save_state(self.tr("Unsaved changes"), False)
        self._autosave_timer.start(self._AUTOSAVE_DEBOUNCE_MS)

    def _autosave(self) -> None:
        """The debounce fired. The snapshot comparison is the single
        source of truth: churn that lands no real change writes nothing
        and the state comes home. Validation runs fresh before the write
        (never latched): a corrections file that cannot be read gates the
        write — the state says Not saved and the reason rides the status
        line, and the auto-save path never modals (an explicit save()
        still does). Fixing the path clears the gate on the next settle.
        The words ride the shared bar (#1035).
        """
        if self._config_snapshot() == self._saved_snapshot:
            self._set_save_state(self.tr("All changes saved"), True)
            return
        if not self._check_corrections_readable():
            self._set_save_state(self.tr("Not saved"), False)
            self._say(self._corrections_error)
            return
        self.save(quiet=True)
        # save() updates the snapshot when the write lands; a modal
        # failure path leaves it behind, and the state says the truth.
        if self._config_snapshot() == self._saved_snapshot:
            self._set_save_state(self.tr("All changes saved"), True)
        else:
            self._set_save_state(self.tr("Unsaved changes"), False)

    def _check_corrections_readable(self) -> bool:
        """#1026: the auto-save path validates before it writes — every
        corrections file the fields point at must read. The check is
        fresh on every settle and clears the shared error on success
        (self-healing: fixing the path un-gates the next change, with no
        Revert button to press). A failure sets the shared
        _corrections_error, so an explicit save() still modals on it."""
        self._corrections_error = ""
        for spec in _CORRECTIONS:
            p = self._fields[spec.key].text().strip()
            if not p:
                continue
            try:
                read_corrections(Path(p).expanduser(), missing_ok=True)
            except (OSError, UnicodeError, RuntimeError):
                self._corrections_error = self.tr(
                    "Could not read corrections. Check the file path, permissions and UTF-8 encoding — the next change saves once it reads."
                )
                return False
        return True

    def _watch_config_path(self) -> None:
        """Watch the config file — the external-change seam (#1026).
        addPath on an absent path is a no-op, so while the file does not
        exist yet (a fresh install's first run, a scrubbed box) watch the
        nearest existing ancestor directory instead: the moment the file
        appears, #1160 moves the watch onto it. One watch at a time — the
        file when it is there, an ancestor directory when it is not — so
        a save's backup file never echoes back as a directory change.
        save() and reload() re-run this, so the watch follows the file
        through creation, deletion and recreation."""
        path = user_config_path()
        watcher = self._config_watcher
        watched = set(watcher.files()) | set(watcher.directories())
        if path.is_file():
            if str(path) not in watched:
                watcher.addPath(str(path))
        else:
            ancestor = path.parent
            while not ancestor.is_dir() and ancestor != ancestor.parent:
                ancestor = ancestor.parent
            if str(ancestor) not in watched:
                watcher.addPath(str(ancestor))

    def _config_dir_changed(self, directory: str, *_args) -> None:
        """The watched directory moved (#1160): the file appeared (a
        fresh install's first hand edit), was recreated, or was deleted.
        With the file present the watch moves onto it and the directory
        watch steps aside; either way the change is the external edit it
        is, so it reloads."""
        path = user_config_path()
        if path.is_file():
            self._config_watcher.removePath(directory)
        self._watch_config_path()
        self._config_file_changed()

    def _config_file_changed(self, *_args) -> None:
        """The config file moved under the window (#1026). The window's
        own write echoing back is not an external change — the content
        guard says so — nor is a write by the app's own family on
        another instance (#1069: the record settings_store keeps; a
        restart overlap's settle is the app's own). An external edit
        reloads when nothing real is pending; with one pending it is a
        genuine conflict, and the window asks which side wins."""
        path = user_config_path()
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            content = None  # deleted or unreadable: an external event
        if content == self._seen_config_content:
            # #1160: config.toml is what the window already loaded — the
            # event was another file in the directory (monitor.conf) or a
            # no-op, not a change to the config.
            return
        if content is not None and content == self._last_written_content:
            return
        if (
            content is not None
            and settings_store.config_digest(content)
            == settings_store.remembered_config_digest()
        ):
            return  # #1069: the app's own family wrote this — not external
        # Pending means the widgets differ from the last saved state —
        # whether a debounce is running or the last write was gated
        # (the label says Not saved). Either way an external edit is a
        # genuine conflict, and only the user can say which side wins.
        if self._config_snapshot() != self._saved_snapshot:
            self._ask_config_conflict()
            return
        self._autosave_timer.stop()
        self.reload()

    def _ask_config_conflict(self) -> None:
        """#1026: an external edit landed while one of ours is pending —
        both are the user's intent, and only they can say which wins.
        "Reload from disk" discards the pending edit; keeping it flushes
        the write. A closed dialog (no answer) keeps the user's changes,
        matching the default button."""
        answer = QMessageBox.question(
            self.window(),
            self.tr("Config changed on disk"),
            self.tr(
                "The configuration file changed outside the window while "
                "you had unsaved changes. Keep your changes (they overwrite "
                "the file), or reload from disk (your changes are discarded)?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        self._autosave_timer.stop()
        if answer == QMessageBox.StandardButton.No:
            self.reload()
            return
        self.save(quiet=True)
        if self._config_snapshot() == self._saved_snapshot:
            self._set_save_state(self.tr("All changes saved"), True)
        else:
            self._set_save_state(self.tr("Unsaved changes"), False)

    # ---- the one setting-validation layer (#1080) ----------------------------

    def _validate_loaded_values(self, cfg: dict) -> None:
        """One validation pass over the loaded config: for every field, ask
        what the loaded value means to the widget that represents it. The
        dispatch is on the widget TYPE — a spinner checks its own range, a
        closed-set combo checks its own option set — so the layer is a library
        each family shares and no setting grows its own handler (the drift
        the maintainer ruled out). The problems ride the same feed and the
        same callout as the config layer's (#1072). A key whose value the
        widget clamped / fell back from is remembered in ``_unrepresentable``
        so the save path leaves the user's value in the file instead of
        writing the display back over it."""
        self._widget_problems = []
        self._unrepresentable = {}
        for key, widget in self._fields.items():
            # Every _fields key is a config key (the page registers each
            # one's help tip by it), so the loaded config always carries it.
            problem = self._widget_value_problem(key, widget, cfg[key])
            if problem is None:
                continue
            self._widget_problems.append(problem)
            self._unrepresentable[key] = cfg[key]
            self._wire_unrepresentable_edit(key, widget)

    def _widget_value_problem(self, key: str, widget: QWidget, value) -> dict | None:
        """What the loaded value means to this widget — the one shared layer
        per widget family: a spinner checks its own range, a closed-set combo
        its own option set, and a model picker the bare-name vocabulary the
        product itself publishes (#1088 — cohere's two weights, granite's and
        parakeet's one; the owner/repo escape stays open, and the callout
        names both). Whisper's model_name is NOT in that family: any
        faster-whisper Hub name is legitimate, so the Download/Verify path
        surfaces one that does not exist instead. Every raiser returns
        through gui_data._value_problem, so the dict shape cannot drift."""
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            return self._spin_range_problem(key, value)
        if isinstance(widget, QComboBox) and not widget.isEditable():
            return self._combo_membership_problem(key, widget, value)
        if gui_data._model_picker_sizes(key) is not None:
            return self._model_picker_problem(key, value)
        return None

    def _model_picker_problem(self, key: str, value) -> dict | None:
        """The picker's bare-name set is the product's own — one home,
        gui_data._model_picker_notch — and a full owner/repo Hub id is the
        open escape every member documents (#1088), so it is never called
        out. The membership test is the picker branches' own, so a value
        the load path WOULD honour is never called out."""
        text = str(value).strip()
        if not text:
            return None
        if gui_data._model_picker_is_repo(text) or (
            gui_data._model_picker_notch(key, text) >= 0
        ):
            return None
        return gui_data._value_problem(
            key,
            text,
            "unknown-value",
            self.tr("the valid values are {v} (or a full owner/repo Hub id)").format(
                v=", ".join(gui_data._model_picker_sizes(key) or [])
            ),
        )

    def _spin_range_problem(self, key: str, value) -> dict | None:
        """The spinner's range is the valid set, and its one home is
        gui_data._SPIN_INT/_SPIN_FLOAT (the table spin_box builds from) —
        the same source the issue names. A value outside it is clamped by Qt
        in silence today; the callout names the range and the config's value
        instead. The widget's OWN bounds are not read: the commit-lag spin
        obeys its engine's floor (#288), which moves the minimum on purpose,
        and a floating default sitting below that floor is the session's
        clamp to surface — not this layer's. The table lookup cannot miss:
        spin_box builds every spinner from these two tables (a key in
        neither fails there first), so membership is guaranteed by
        construction."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None  # not a number — a type error is the config layer's
        bounds = gui_data._SPIN_INT.get(key) or gui_data._SPIN_FLOAT.get(key)
        low, high = bounds[0], bounds[1]
        if low <= number <= high:
            return None
        return gui_data._value_problem(
            key,
            str(value),
            "out-of-range",
            self.tr("the valid range is {lo} to {hi}").format(
                lo=self._spin_bound(low), hi=self._spin_bound(high)
            ),
        )

    @staticmethod
    def _spin_bound(bound) -> str:
        """A range bound as it reads in the callout — a whole number plain,
        a float spinner's decimal bound kept."""
        return str(int(bound)) if float(bound).is_integer() else str(bound)

    def _combo_membership_problem(
        self, key: str, widget: QComboBox, value
    ) -> dict | None:
        """The combo's own option set is the valid set. The display text is
        prose; the stored value is the item's data (the appearance /
        history pattern), falling back to the item text for a text-only
        combo. An unknown value falls back to the first entry in silence
        today; the callout names the option set and the config's value.
        Matching is case-insensitive, so a value the load path WOULD honour
        (the appearance row lower-cases) is never called out."""
        text = str(value).strip()
        if not text:
            return None
        lowered = text.lower()
        for i in range(widget.count()):
            data = widget.itemData(i)
            option = widget.itemText(i) if data is None else data
            if str(option).strip().lower() == lowered:
                return None
        return gui_data._value_problem(
            key,
            text,
            "unknown-value",
            self.tr("the valid values are {v}").format(v=self._combo_options(widget)),
        )

    @staticmethod
    def _combo_options(widget: QComboBox) -> str:
        """The combo's option set as the callout lists it — the stored
        values (item data, else the item text), the same one home the
        membership check reads, so the listed set and the checked set cannot
        drift."""
        options = []
        for i in range(widget.count()):
            data = widget.itemData(i)
            options.append(str(widget.itemText(i) if data is None else data))
        return ", ".join(options)

    def _wire_unrepresentable_edit(self, key: str, widget: QWidget) -> None:
        """A real edit of a control holding an un-honourable value is the
        user choosing one the widget CAN represent — the save-path skip
        lifts. The connection is made once per widget; a reload's own
        programmatic set stays silent under the #1029 guard."""
        if id(widget) in self._unrep_edit_wired:
            return
        self._unrep_edit_wired.add(id(widget))
        if isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
            widget.valueChanged.connect(lambda *_a, k=key: self._on_unrep_edited(k))
        elif isinstance(widget, QComboBox):
            widget.currentTextChanged.connect(
                lambda *_a, k=key: self._on_unrep_edited(k)
            )

    def _on_unrep_edited(self, key: str) -> None:
        """The user moved a control the config could not supply: their
        choice stands and the save writes it (the skip lifts), and the row
        re-derives from the choice — a resolved defect stands its callout
        down instead of outliving the edit that fixed it (#1083 QA walk #4:
        "when i switched to something from the dropdown the callout
        doesn't disappear"). The re-derivation is the validation layer's
        own check against the widget's new value, so every family stands
        down exactly when its value is representable again. A reload's
        programmatic set runs under the guard and is not a choice (#1029's
        lesson)."""
        if self._applying_config:
            return
        self._unrepresentable.pop(key, None)
        widget = self._fields.get(key)
        if widget is None:
            return
        self._widget_problems = [p for p in self._widget_problems if p["key"] != key]
        problem = self._widget_value_problem(key, widget, self._value_for(key, widget))
        if problem is not None:
            self._widget_problems.append(problem)
        self._refresh_problem_callouts()

    def _set_runtime_problem(self, key: str, problem: dict | None) -> None:
        """A problem a LATE feed discovered — the device listing landing
        off-thread (#431's unlisted source), the language row's per-engine
        rebuild falling back from a code outside the matrix — after the
        validation pass ran. One channel into the one callout renderer:
        the raiser names what is valid and where, the renderer stays the
        single home of the row, and ``None`` stands it down. The problems
        live in their own slot: a reload resets the validation feeds and
        the raisers re-derive from their own source, so the row can never
        outlive the defect that raised it."""
        if problem is None:
            self._runtime_problems.pop(key, None)
        else:
            self._runtime_problems[key] = problem
        self._refresh_problem_callouts()

    # ---- the broken file's callout (#1072) ----------------------------------

    def _refresh_problem_callouts(self) -> None:
        """The one per-setting callout — one row per setting the app could
        not honour, rising beside the affected control (the journey
        callout's treatment, #990's label mechanism), naming what the
        config specifies, what is valid and where. Three feeds merge into
        it: the config layer's (#1072 — a file that could not be parsed
        whole, an unknown engine/device), the GUI validation layer's
        (#1080 — a value the widget clamped or fell back from) and the
        late feeds' (#1080 — a source the validation pass cannot see yet:
        the device listing, the language row's per-engine matrix). Lines
        no feed can attribute to a setting rise at the landing page's top. The pages
        travel with the monitor, so both hosts wear it; the fragment stays
        on the user's screen — config_warnings keeps its redaction contract
        for everything that leaves the machine."""
        problems = (
            config.config_problems()
            + self._widget_problems
            + list(self._runtime_problems.values())
        )
        live: set[str] = set()
        top_lines: list[str] = []
        risen: list[QLabel] = []
        for problem in problems:
            key = problem["key"]
            if key is None:
                top_lines.append(self._problem_line(problem))
                continue
            live.add(key)
            label = self._setting_problem_callout(key)
            if label is None:
                # Nothing holds the control: the line rides the landing
                # page's top row — it must be somewhere visible.
                top_lines.append(self._problem_line(problem))
                continue
            label.setText(self._problem_line(problem))
            gui_card.style_callout_label(label)
            if key not in self._problem_seen:
                risen.append(label)
            label.setVisible(True)
        # A setting whose problem went away (the file was repaired)
        # stands its row down.
        for key, label in self._problem_callouts.items():
            if key not in live:
                label.setVisible(False)
        top = self._problem_top_callouts.get(self._pages["model"])
        had_top = top is not None and top.isVisible()
        self._refresh_top_problem_callout(top_lines)
        # #1198: a callout that rises for the first time is scrolled into
        # view — the view follows the guidance instead of leaving it off
        # screen at whatever the user scrolled to. One scroll per refresh,
        # to the first risen row; the top row rides when it is new too.
        top = self._problem_top_callouts.get(self._pages["model"])
        if risen:
            # The row's geometry settles with the event loop, so the
            # scroll waits for it rather than racing the layout.
            QTimer.singleShot(0, lambda w=risen[0]: _scroll_into_view(w))
        elif top_lines and top is not None and top.isVisible() and not had_top:
            QTimer.singleShot(0, lambda w=top: _scroll_into_view(w))
        self._problem_seen = live

    def _setting_problem_callout(self, key: str) -> QLabel | None:
        """The setting's own callout row, created at the affected
        control's place the first time the setting breaks: the row rises
        directly below the field's row — for the radio groups, below the
        group's own column. Per-setting guidance, not one row per page
        (the maintainer's shape, #1072). Returns None when nothing holds
        the control; the caller falls back to the top row."""
        label = self._problem_callouts.get(key)
        if label is not None:
            return label
        anchor = self._problem_anchor(key)
        if anchor is None:
            return None
        parent = anchor.parentWidget()
        layout = parent.layout() if parent is not None else None
        if layout is None:
            return None
        slot = self._find_slot(anchor, layout)
        if slot is None:
            return None
        holder, index = slot
        label = self._new_callout_label()
        if isinstance(holder, QFormLayout):
            # The form's rows: insertRow takes the widget (a bare
            # insertWidget is a QBoxLayout-only API).
            holder.insertRow(index, label)
        else:
            holder.insertWidget(index, label)
        self._problem_callouts[key] = label
        return label

    def _problem_anchor(self, key: str) -> QWidget | None:
        """The widget the setting's callout rises beside: the field
        itself, or — for the two radio groups, which are not _fields
        entries — the group's last radio, so the row rises below the
        group."""
        if key == "engine" and self._eng_btns:
            return list(self._eng_btns.values())[-1]
        if key == "device" and self._dev_btns:
            return list(self._dev_btns.values())[-1]
        return self._fields.get(key)

    def _find_slot(self, widget: QWidget, layout) -> tuple[object, int] | None:
        """(layout, index) — where a callout rises below the widget's
        row: the layout holding the widget (following sublayouts, like
        the engine radios' column), and the insertion index just after
        its row. A widget nested inside a container column rises below
        the WHOLE row, as a row of the outer layout — the callout reads
        as guidance beside the group, not inside one of its rows."""
        deepest = self._find_item(widget, layout)
        if deepest is None:
            return None
        holder, idx = deepest
        if holder is layout:
            # A direct item of the starting layout.
            if isinstance(layout, QFormLayout):
                pos = layout.getItemPosition(idx)
                if pos is None:
                    return None
                return layout, pos[0] + 1
            return layout, idx + 1
        # Nested: climb to the outermost container that is a direct item
        # of the starting layout, and rise after that row.
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item is None:
                continue
            sub = item.layout()
            if sub is not None and self._holds_layout(sub, holder):
                if isinstance(layout, QFormLayout):
                    pos = layout.getItemPosition(i)
                    if pos is None:
                        return None
                    return layout, pos[0] + 1
                return layout, i + 1
        return None

    def _find_item(self, widget: QWidget, layout) -> tuple[object, int] | None:
        """(holder layout, item index) — the deepest layout holding the
        widget directly, following sublayouts."""
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item is None:
                continue
            sub = item.layout()
            if sub is not None:
                found = self._find_item(widget, sub)
                if found is not None:
                    return found
                continue
            if item.widget() is widget:
                return layout, i
        return None

    def _holds_layout(self, layout, holder) -> bool:
        """Is the layout the holder itself, or nested inside it?"""
        if layout is holder:
            return True
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item is None:
                continue
            sub = item.layout()
            if sub is holder or (sub is not None and self._holds_layout(sub, holder)):
                return True
        return False

    def _refresh_top_problem_callout(self, lines: list[str]) -> None:
        """The landing page's top row for what the salvage cannot
        attribute to a setting — plus the save path's guidance, which the
        per-setting rows (one line each) leave to the docs."""
        page = self._pages["model"]
        label = self._problem_top_callouts.get(page)
        if not lines:
            if label is not None:
                label.setVisible(False)
            return
        if label is None:
            label = self._new_callout_label()
            layout = page.layout()
            if isinstance(layout, QFormLayout):
                layout.insertRow(0, label)
            else:
                layout.insertWidget(0, label)
            self._problem_top_callouts[page] = label
        text = self.tr(
            "Some settings in config.toml could not be read — they keep their defaults:"
        )
        text += "\n" + "\n".join(lines)
        text += "\n" + self.tr(
            "Repair the file by hand, or make any change — saving backs "
            "it up first and writes over it."
        )
        label.setText(text)
        gui_card.style_callout_label(label)
        label.setVisible(True)

    def _new_callout_label(self) -> QLabel:
        """A callout row in the journey's language (#990): the treatment
        bakes the scheme's tokens, so every pass re-derives it."""
        label = QLabel("")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _problem_line(self, problem: dict) -> str:
        """One callout line: the setting, what the config specifies, what
        is valid and where — the maintainer's shape for #1072: "the valid
        values are x and y, your config specifies z". The enum keys'
        valid sets are the app's own (the registry's engines, the Device
        row's options); the rest ride the type wording the config module
        already carries."""
        key = problem["key"]
        if key is None:
            return self.tr("Line {n} could not be read and was skipped.").format(
                n=problem["line"]
            )
        valid = problem.get("valid")
        if valid is not None:
            # #1080: the validation layer names the valid set itself — the
            # spinner's own range, the combo's own option set — so the wording
            # comes from the one home that owns it, not a per-setting branch.
            expect = valid
        elif key == "engine":
            expect = self.tr("valid values are {v}").format(
                v=", ".join(_engines.names())
            )
        elif key == "device":
            # The Device row's own radios carry the option set (#1058's
            # marks ride the same dict) — the callout reads it rather
            # than keeping a second copy of the list.
            expect = self.tr("valid values are {v}").format(v=", ".join(self._dev_btns))
        else:
            expect = self.tr("expected {e}").format(
                e=problem.get("expected") or self.tr("a valid value")
            )
        fragment = problem["fragment"]
        specifies = (
            self.tr("your config specifies {f}").format(f=repr(fragment))
            if fragment
            else self.tr("your config leaves it empty")
        )
        line = problem.get("line")
        if line is None:
            # The value did not come from a readable file line (env / a
            # default) — there is no "where" to name.
            return self.tr("{key}: {expect} — {specifies}.").format(
                key=key, expect=expect, specifies=specifies
            )
        return self.tr("{key}: {expect} — {specifies} (line {n}).").format(
            key=key, expect=expect, specifies=specifies, n=line
        )

    def _launch_tray(self) -> None:
        """Start the tray icon in the background. A no-op if one is already
        running (the tray.pid lock in cmd_tray refuses the second launch
        cleanly), so this is safe to call unconditionally. Dispatched to
        the QThreadPool (#582): the child can take seconds, and saving
        must not freeze the window waiting for it. A failure surfaces as
        a warning when the worker reports back."""
        result = _LaunchTrayResult(self)
        result.failed.connect(self._launch_tray_failed)

        def work() -> None:
            try:
                subprocess.run(
                    [sys.executable, "-m", "type_as_you_speak", "tray", "--detach"],
                    capture_output=True,
                    timeout=30,
                    env=privacy.python_environment(),
                )
            except Exception as e:
                result.failed.emit(str(e))

        QThreadPool.globalInstance().start(work)

    def _launch_tray_failed(self, error: str) -> None:
        QMessageBox.warning(
            self.window(),
            self.tr("Tray icon"),
            self.tr(
                "Saved to config, but the tray icon could not be started: {e}"
            ).format(e=error),
        )

    def _apply_tray_visible(self) -> None:
        """The tray icon is a UI surface, not an engine setting: apply the
        checkbox right away (start or stop the icon + the login autostart
        entry) instead of waiting for a next session. A failure here never
        undoes the config write — the saved value is the source of truth and
        the next save (or `tays tray`) retries the effect. The tray is
        applied only when it actually moves (#1061): the save path calls
        this on every settle, and without a change guard every unrelated
        save re-applied the tray and announced it."""
        from . import autostart, lifecycle

        visible = bool(self._fields["tray_visible"].isChecked())
        # #1061: applied and announced only on a real move — the baseline
        # is the last applied state (initialised at reload to the loaded
        # value), the same shape as the dictation key's _dictation_saved
        # guard. An unchanged save stays silent and side-effect-free: no
        # autostart write, no tray subprocess, no "Tray icon" line.
        if visible == self._tray_applied_visible:
            return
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
        # The apply landed: the baseline is the state now on the tray, so
        # the next unchanged save stays silent. A failed apply returns with
        # the baseline behind, so the next save retries the effect.
        self._tray_applied_visible = visible
        # Name the visible effect, not just the state (#925): a maintainer
        # watching the tray for the icon missed a bare "on"/"off" line, so the
        # two-save walk could not tell what each save did to the icon.
        message = self.tr("Tray icon: {s} — {e} (applied now)").format(
            s="on" if visible else "off",
            e="shown in the system tray" if visible else "hidden from the system tray",
        )
        notice = autostart.provenance_notice(sys.executable)
        if notice:
            message += " — " + notice
        self._say(message, 4000)

    def _apply_tab_chrome(self, _scheme=None) -> None:
        """#836: the standalone window's tab strip — the same token style
        as the Monitor's (gui_wave.style_tab_bar, the one implementation),
        re-applied on every scheme change through the bridge. The
        stylesheet at the tab bar stops Qt's app-palette propagation at
        the QTabWidget (the #677/#830 finding), so the re-wear also puts
        the app palette on the strip's widget, resuming propagation into
        the pane subtree — the Monitor's own treatment
        (monitor._apply_scheme_chrome), for this host's strip."""
        if getattr(self, "tabs", None) is None:
            return  # embedded: the host owns the strip, not this window
        gui_wave.style_tab_bar(self.tabs.tabBar())
        self.tabs.setPalette(gui_wave.app_palette())

    def _restyle_action_buttons(self) -> None:
        """#992: the standalone window's register flip — the action row
        and every page button re-wear the designed register from the new
        palette (gui_card.restyle_action_buttons, the one walk). The
        connection lives in the standalone branch only: an embedded
        window shows nothing of its own, its host walks the whole window
        (monitor._restyle_action_buttons)."""
        gui_card.restyle_action_buttons(self)

    def _apply_appearance(self) -> None:
        """#830: apply the picked appearance right away — update this
        process's palette cache and ask the platform to match it. Wired to
        the combo's selection (the preview applies right away; auto-save
        persists it) and to the save path. Surfaces restyle as they next read
        the palette or open; a platform without app-level scheme support
        ignores the request, and the choice still applies on open. Never
        blocks the save: the config write is the source of truth."""
        gui_wave.set_appearance(str(self._fields["appearance"].currentData()))
        gui_wave.apply_platform_scheme()

    # ---- dictation key (issue #241) -------------------------------------------
    def _monitor_settings(self) -> QSettings:
        """Per-user UI state in monitor.conf next to config.toml (#807:
        the path has one owner in config) - the engine's config stays free
        of desktop-binding chrome, the same reasoning as the Monitor's
        help-panel state."""
        return QSettings(str(monitor_conf_path()), QSettings.Format.IniFormat)

    def _load_dictation_key(self) -> None:
        """Show the persisted combo in the recorder. Reload is the refresh,
        so this is also what a reload restores."""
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
            s.remove("dictation/instructed")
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
                s.remove("dictation/instructed")
                s.sync()
                self._say(msg, 8000)
            else:
                # The apply failed: the steps below are the manual route,
                # so the product now owns an instructed command too (#566).
                s.setValue("dictation/instructed", cmd)
                s.sync()
                QMessageBox.warning(
                    self.window(),
                    self.tr("Dictation key"),
                    msg
                    + "\n\n"
                    + self._plain(keybind.steps_for(de=de, combo=combo, cmd=cmd)),
                )
            return
        # No app-writable store on this desktop: the steps below are the
        # only route — record the command the product instructed (#566).
        s.setValue("dictation/instructed", cmd)
        s.sync()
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

    def reset_to_defaults(self) -> None:
        """Restore the first-install sample config, backing up the current
        one first. Destructive, so it asks — and says where the backup went."""
        answer = QMessageBox.question(
            self.window(),
            self.tr("Reset to defaults"),
            self.tr(
                "Replace your configuration with the first-install defaults? "
                "Your current settings are backed up first."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        from . import setup

        sample = setup.bundled_sample_text()
        backup = config.reset_to_defaults(sample)
        # #1072: the file is the parseable sample again — a fresh episode
        # if it ever breaks once more.
        self._broken_file_backed_up = False
        self.reload()
        self._say(
            self.tr("Defaults restored. Previous settings backed up to {p}.").format(
                p=str(backup)
            )
            if backup
            else self.tr("Defaults restored.")
        )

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


def _lifecycle_delegate(name: str):
    """A class-level delegate on the window routing one historical
    lifecycle name to the controller at call time (#701). Class-level,
    not instance: page builders connect signals during construction —
    before the controller exists — and a connection resolves the name
    then; the call itself lands after construction, when the controller
    is there. Instance patches (the tests') shadow the delegate exactly
    as they shadowed the mixin's methods."""

    def call(self, *args, **kwargs):
        return getattr(self._lifecycle, name)(*args, **kwargs)

    call.__name__ = name
    call.__qualname__ = f"SettingsWindow.{name}"
    return call


def _lifecycle_state(name: str):
    """A property forwarding one in-flight-job attribute to and from the
    controller: the monitor and the tests reach the jobs under the
    window's historical names (_download/_install/_cleanup_download);
    the controller owns them (#701). monkeypatch-compatible: reading
    goes through the getter, restoring writes back through the setter."""

    def get(self):
        return getattr(self._lifecycle, name)

    def set(self, value):
        setattr(self._lifecycle, name, value)

    return property(get, set)


for _name in SettingsLifecycleController.HOST_FACING:
    setattr(SettingsWindow, _name, _lifecycle_delegate(_name))
# The in-flight jobs and the repo bookkeeping keep their historical
# names on the window — the window's own load path, the monitor and
# the tests reach them under these names; the controller owns the
# values (#701).
for _name in (
    "_download",
    "_install",
    "_cleanup_download",
    "_granite_repo",
    "_parakeet_repo",
    "_cohere_repo",
):
    setattr(SettingsWindow, _name, _lifecycle_state(_name))
del _name


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    gui_wave.install_app_identity(app)
    # The platform style can draw native controls from the desktop's GTK
    # theme, ignoring the dark Qt palette (the white combo in a dark
    # window, #1208). Fusion honours the Qt palette, so every native
    # control wears the scheme like the custom-painted surfaces.
    app.setStyle("Fusion")
    gui_wave.ensure_scheme_resolved()
    gui_wave.apply_app_palette()
    win = SettingsWindow()
    # Size the window to its content — with the compact tabs a fixed size
    # leaves an empty band at the bottom.
    win.adjustSize()
    win.show()
    return app.exec()
