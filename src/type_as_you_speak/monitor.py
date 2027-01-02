# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The main window (``tays monitor``): a shared bar above seven tabs.

Layout (one window, no duplication):

  ┌──────────────────────────────────────────────────────────────────┐
  │ [shared bar]  ● Listening — small.en on RTX 5090        [Help]   │ <- the
  ├──────────────────────────────────────────────────────────────────┤   shared
  │  Live History Model System Corrections Typing About   │  Help    │   status line
  │  ┌────────────────────────────────────────────────┐   │  panel   │   + Help toggle,
  │  │ (tab content)                                   │   │  (split  │   shared by
  │  │  Monitor  : wave + status + transcript;        │   │right,    │   every tab —
  │  │  the card hosts no action row (#993);          │   │drag)     │   any future
  │  │  Copy/Clear/Pin/Show Pill ride the             │   │          │   tab inherits
  │  │  global row below (#991/#993). Model /         │   │          │   it
  │  │  System / Corrections / Typing: one page.      │   │          │
  │  [Copy][Clear][Pin] Live · [Reset][Open config] settings         │
  │  [Show Pill] [Start/Stop] — right zone, every tab (#993/#1031)   │
  └──────────────────────────────────────────────────────────────────┘

#682: the shared bar keeps the status line and the Help toggle. #991: Start/Stop
and Cancel ride the global bottom row — present on every tab, reversing #682's
Live-row placement so the control is reachable wherever the user is. #993
settles the row's shape: the contextual group on the left (the Live tab's
Copy/Clear/Pin; the settings pages' save state, Reset and Open config) and the
always-present zone on the right — Show Pill, then Start/Stop (#686:
right-aligned, Start/Stop rightmost). #1031 unbusies the row: Cancel left
it — the panel is built without one, and discard stays reachable on the
pill's row and `tays cancel`. The Live card hosts no action row of its
own — #671 drift accepted, the window's UI language outranks card-pill
parity for the action row; the pill keeps its own row unchanged.

The Help panel spans exactly the band between the shared bar and the global
bottom row — it never overlaps either (issue #230).

One navigation level — no tabs within tabs (issue #222): the three settings
pages, the shared bar and the global bottom row are the SAME
``gui_settings.SettingsWindow`` (one embedded instance: its pages become the
top-level tabs, its Save row is a child of the global row, its ``_tays``/``_status_line``
drive the bar), and the About tab is the same ``AboutView`` the settings window
builds — so there is one implementation of the status line, the Start/Stop
(the shared bar's buttons, relocated to the global bottom row by #991), the
settings pages and the About content, not a copy per tab.

Passive — it is NOT the typing target. The engine types into whatever window is
focused; this window only MIRRORS the session by reading the files the engine
already writes:
  * ``transcript.json`` — the committed text (drives the transcript pane)
  * ``level.json``      — the live voice level, ~30×/sec while the Live tab is visible
The last transcript remains copyable for up to one hour or until the next session; **Clear** on the Live tab wipes the displayed transcript by hand (#673 — every surface reads the same state file, so the pill's preview clears with it). Readers expire the private file on access; stopping clears live level state.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

import time

from PySide6.QtCore import QEvent, QPropertyAnimation, QSettings, QUrl, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QStyleOption,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from . import (
    gui_card,
    gui_data,
    gui_settings,
    gui_wave,
    keybind,
    session_log,
    state_files,
)
from . import lifecycle, system
from .gui_help import AboutView, HelpPanel
from .gui_status import StatusReader
from .gui_wave import PHASE_LABELS
from .config import monitor_conf_path
from .monitor_state import SCOPE_MAX_AGE_S, WaveHistory, read_level
from .transcript_pane import TranscriptPane

# The one tab name→index map (#801): every consumer reads it — the
# window's own request handler in _poll_request and the CLI's
# second-launch path in cmd_monitor — so the order cannot drift the way
# the three copy-pasted maps did (a typo'd or stale name silently opened
# the Monitor tab). Mirrors the addTab order in MonitorWindow.__init__
# (pinned by test_tab_index_matches_the_built_tab_strip); the CLI's
# argparse --tab choices validate the same vocabulary at the boundary.
# The alias names keep working: "settings" opens the first settings page
# (Model & device), "advanced" the renamed Typing/Stability page.
TAB_INDEX = {
    "monitor": 0,
    "history": 1,
    "settings": 2,
    "model": 2,
    "system": 3,
    "corrections": 4,
    "typing_stability": 5,
    "advanced": 5,
    "about": 6,
}

# "Model && device" — the tab added third (see the addTab order in
# MonitorWindow.__init__); the first-run guidance switches to it.
_MODEL_TAB_INDEX = TAB_INDEX["model"]

# The canonical tab name per index, derived from TAB_INDEX (#1154): the
# Monitor publishes its active tab so the start path's pill guard can tell
# "the Live tab renders the surface" from "the window is merely open".
# Aliases (model/settings, advanced/typing_stability) share an index; the
# first declaration wins, and the guard only ever compares against Live.
_TAB_NAME: dict[int, str] = {}
for name, index in TAB_INDEX.items():
    _TAB_NAME.setdefault(index, name)
del name, index

# "History" — the tab added second, next to Live (see the addTab order in
# MonitorWindow.__init__); opening it refreshes the entry list from the
# store, so a session that ended since the last visit is reflected.
_HISTORY_TAB_INDEX = TAB_INDEX["history"]

# One flash on a blocked Start's fix button: two dips, one event.
_FLASH_DURATION_MS = 1200


def _on_wayland() -> bool:
    """True when Qt talks to the compositor natively (xdg-shell), where a
    client-side keep-above request does not exist: the compositor decides
    stacking, not the application (issue #267). Tests patch this to pin the
    behaviour of each platform."""
    return QGuiApplication.platformName() == "wayland"


def _on_kde() -> bool:
    """True on KDE Plasma (#1029): keep-above is the desktop's job there —
    the title-bar menu item and the persistent window rule — so the
    Monitor's pin button leaves the row and the settings checkbox carries
    the choice and the steps instead. Detection is keybind's, the same
    env-var seam the Wayland advice reads; tests pin it through the env
    vars, the way the guidance tests do."""
    return keybind._detect_de() == "kde"


def _pin_advice() -> str:
    """Desktop-specific keep-above guidance for Wayland sessions (issue
    #267): the compositor owns stacking there, so the answer lives with the
    desktop. Detection is keybind's — the standard env vars."""
    return (
        gui_data.PIN_WAYLAND_ADVICE.get(keybind._detect_de())
        or gui_data.PIN_WAYLAND_ADVICE_DEFAULT
    )


class MonitorWindow(QMainWindow):
    # The settings-family tabs: the settings action row (Save / Revert / Open
    # config file) — a child of the global bottom row — shows on these and
    # nowhere else; the row itself is global (#991/#993).
    _SETTINGS_TABS = (1, 2, 3, 4, 5)

    def __init__(self, initial_tab: int = 0) -> None:
        super().__init__()
        # The title names the product both ways (issue #224): "Dictation"
        # first, the full project name and the version in parentheses - the
        # same header the About tab shows on its first line.
        self.setWindowTitle(f"tays Dictation ({__version__})")
        icon = self._icon()
        if icon:
            self.setWindowIcon(icon)

        state_dir = system.ensure_state_dir()
        self._level_file = state_files.level_file()
        self._next_meter_request = 0.0
        self._transcript_file = state_files.transcript_file()
        self._req_file = state_dir / "window.request"
        self._tab_file = state_files.tab_file()
        self._last_req = None
        self._first_shown = False
        # Live scope (the shared QML file): its path + the ring of samples it draws.
        self._wave_qml_path = gui_wave.wave_qml_path()
        self._history = WaveHistory()

        # One embedded settings window, reused three ways (no duplication):
        #   * its four PAGES (Model & device / System /
        #     Corrections / Typing/Stability) are this window's top-level
        #     tabs — one navigation level, no tabs within tabs (issue #222);
        #   * its action row (Save / Revert / Open config + hint) sits below
        #     the strip, on the settings-family tabs;
        #   * it DRIVES the shared bar (its _tays/_status_line are what the
        #     Start/Stop and the live status line call), and owns the fields,
        #     tips and model download. It is never shown itself: a hidden
        #     child of this window, so its dialogs resolve to this window.
        self._settings = gui_settings.SettingsWindow(embedded=True)
        self._settings.setParent(self)

        # Shared bar (status line + Help toggle) above every tab — the same
        # implementation the standalone settings window uses. #682: the
        # bar keeps no session buttons; #991: Start/Cancel ride the global
        # bottom row (relocated below), reachable on every tab. #1031:
        # the row is unbusy — no Cancel button is built at all; discard
        # stays on the pill's row and `tays cancel`.
        self._status = gui_settings.StatusPanel(
            self._settings, self, session_controls=False, cancel_button=False
        )
        # #1035: the bar carries the embedded settings window's save state
        # (the initial sync matters — the embedded window's construction
        # emit predates this connection).
        self._status.adopt_save_state(self._settings)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.addWidget(self._status)
        self._status.sessionFeedback.connect(self.statusBar().showMessage)
        # A refused start guides too: the warning in the bar and the jump
        # to the Download button arrive together (#288 first-load walk).
        self._status.startRefused.connect(self._first_run_guidance)
        # The embedded settings window is never visible: its status-line
        # messages (saved/reloaded, download results) travel via `feedback`
        # to this window's status bar instead. Hover help goes elsewhere:
        # the Help panel below, fed by `help_tip`.
        self._settings.feedback.connect(self.statusBar().showMessage)
        # #990's journey advance: a validated success while the journey
        # is active flashes the GLOBAL Start in place — the completion
        # words themselves travel through the controller's status line.
        self._settings.model_validated.connect(self._model_validated_guidance)
        # #1028's conduct: the journey's guidance moved (a newly-chosen
        # blocked engine began it, or a tool install re-pointed the
        # callout) — re-push the step guide; the panel opens with it, the
        # #990 balance (a journey event earns the panel back).
        self._settings.journey_refocused.connect(self._show_step_guide)
        # Keep the status bar from sitting blank on load (issue #224): a quiet
        # placeholder stating the idle state. Real session feedback replaces it
        # while it lasts, and a finished session shows the same words again.
        self.statusBar().showMessage(gui_settings.IDLE_STATUS)

        # The middle row: the tab strip beside the Help panel (issue #230
        # rework) — the panel sits below the shared bar and above the action
        # row, exactly the band those two rows frame. A splitter, not a
        # dock: docks always span the full window edge, so they can never
        # be bounded that tightly.
        self._middle = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self._middle, 1)

        # The Live tab's views stream their help through this window's
        # own event filter (`_help_register`); the map must exist before
        # the first tab is built.
        self._help_targets: dict[QWidget, tuple[str, str]] = {}

        self.tabs = QTabWidget()
        # #677: the tab strip is scheme-styled (a stylesheet rule makes
        # Qt draw the tabs itself, so every surface the rule touches must
        # be given): the padding keeps descenders (the "g" in
        # "Typing/Stability") inside the tab in both schemes.
        self._apply_tab_style()
        self._middle.addWidget(self.tabs)
        self._live_tab = QWidget()
        self._build_monitor_tab(self._live_tab)
        self.tabs.addTab(self._live_tab, self.tr("Live"))
        # The settings-family pages are scroll-wrapped (issue #224): the
        # default height fits them at their natural size — no scrollbar shows —
        # and a user who shrinks the window scrolls a page instead of it being
        # cropped. Their heights no longer set the window's floor (see
        # ``_scrollable``). About joins the wrap: its command table is the
        # tallest content of the lot and must not prop the window up either.
        # #677: History sits next to Live; the settings family follows.
        self.tabs.addTab(
            self._scrollable(self._settings.page("history")), self.tr("History")
        )  # 1
        self.tabs.addTab(
            self._scrollable(self._settings.page("model")), self.tr("Model && device")
        )  # 2
        self.tabs.addTab(
            self._scrollable(self._settings.page("system")), self.tr("System")
        )  # 3
        self.tabs.addTab(
            self._scrollable(self._settings.page("corrections")), self.tr("Corrections")
        )  # 4
        self.tabs.addTab(
            self._scrollable(self._settings.page("typing_stability")),
            self.tr("Typing/Stability"),
        )  # 5
        self._about = AboutView(self, detail_box=False)
        self.tabs.addTab(self._scrollable(self._about), self.tr("About"))  # 6

        # The unified bottom row (#991, settling #993): always present on
        # every tab, one visual band framing the Help panel below the shared
        # bar. Left = the contextual group — the settings action row (Save /
        # Revert / Open config) on the settings-family tabs, Copy/Clear/Pin
        # on the Live tab; right = the always-present zone — Show Pill, then
        # the session controls. One implementation each: the settings
        # window's own action row and the Live tab's own buttons become
        # children of this row.
        self._settings_actions = self._settings.actions_widget
        self._global_actions = QWidget()
        global_row = QHBoxLayout(self._global_actions)
        global_row.setContentsMargins(0, 0, 0, 0)
        global_row.addWidget(self._settings_actions)
        # #993: the Live tab's contextual controls join the left (built in
        # _build_monitor_tab, which ran above); _tab_changed toggles them
        # with the tab. #1029: the list is the shared one — on KDE it
        # carries Copy/Clear only, the pin being the desktop's job there.
        for btn in self._live_context_btns:
            global_row.addWidget(btn)
        # #991 reverses #682's placement: Start/Cancel ride the global row's
        # right end (gui_card's one placement helper) so the control is
        # reachable wherever the user is — the first-run journey included.
        # #993: Show Pill joins the same always-present zone, just left of
        # the session controls — the pill is raisable from any tab. #1031:
        # Cancel left the row — the helper places Show Pill and Start/Stop
        # only (the panel carries no Cancel button).
        self._status.relocate_session_controls(global_row, ahead=(self.pill_btn,))
        root.addWidget(self._global_actions)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._tab_changed(self.tabs.currentIndex())
        self.tabs.setCurrentIndex(initial_tab)

        # ---- Help panel (issue #230, replacing the cropped status-bar line
        # of #223): the Help button sits at the end of the shared bar (right
        # of Start/Stop) and toggles the panel split in beside the tab
        # strip. The settings page streams its context help here (hover OR
        # keyboard focus), as do the Live tab's waveform and transcript;
        # the panel keeps updating while shut, so opening it always shows
        # what the cursor is on. Open/shut state and width persist per user
        # in QSettings — the engine's config.toml stays free of window
        # chrome.
        self._help_btn = QPushButton(self.tr("Help"))
        self._help_btn.setCheckable(True)
        # NoFocus for the same reason as Start/Stop (gui_settings.StatusPanel):
        # the button is checkable, so a focusable Help button is toggled
        # open and shut by the dictated space/enter the window mirrors - the
        # panel flashing with every word (issue #243). F1 below is the
        # keyboard path NoFocus takes away.
        self._help_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # #992: the Help toggle is an action control too — the register,
        # the one language (its checked on-state rides the register's
        # :checked rule like Pin's). #1025: it streams too — the tip
        # names what the panel is and the F1 path NoFocus takes away.
        # #1052: the mark joins the row's glyphs — the help question
        # from the one table, through the one call, re-worn by the flip
        # walk like every registered control.
        gui_card.style_action_button(self._help_btn, "help")
        self._help_register(
            self._help_btn, gui_data.TIPS["help_toggle"], self.tr("Help")
        )
        self._status.add_end_widget(self._help_btn)
        self._help = HelpPanel(self)
        self._middle.addWidget(self._help)
        self._help_open = False  # the panel's intent, single source
        self._help_pending_width = 0  # saved width, applied on first show
        self._help_btn.clicked.connect(self._help_toggled)
        self._help.closeRequested.connect(self._help_closed)
        # F1 toggles the panel (issue #243): F1 is never part of dictated
        # text - the engine types characters, never function keys - so the
        # shortcut cannot be re-triggered by the session it mirrors.
        self._help_f1 = QShortcut(QKeySequence(Qt.Key_F1), self)
        self._help_f1.activated.connect(self._help_f1_toggled)
        self._settings.help_tip.connect(self._help.show_tip)
        # #1029: the KDE keep-above checkbox is a choice — checking it
        # opens this Help panel with the desktop-side steps; the
        # settings window's reload guard keeps restores silent.
        self._settings.keep_above_changed.connect(self._on_keep_above_choice)
        # #1025: the shared bar's session buttons belong to the panel —
        # their tips stream through the same surface (the Monitor
        # relocates them onto the global bottom row, #991, so the
        # connection lives with the panel, not the row).
        self._status.help_tip.connect(self._help.show_tip)
        # The About tab's command reference joins the same stream: the panel
        # is this host's help surface (issue #230), and AboutView omits its
        # in-page box when the monitor hosts it (issue #285 walk).
        self._about.reference.connect(self._help.show_tip)
        self._restore_help_state()

        self.resize(620, 480)
        # #1023/#1037: the fixed floor — measured from the layout's own
        # minimums, set once, never following the current tab.
        self._apply_fixed_floor()

        # The Live page owns both fast timers. Window requests stay active on every tab.
        self._t_wave = QTimer(self)
        self._t_wave.setInterval(gui_wave.WAVE_ACTIVE_MS)
        self._t_wave.timeout.connect(self._tick_wave)
        # Medium: committed text -> the transcript pane (updated on change).
        self._t_text = QTimer(self)
        self._t_text.setInterval(400)
        self._t_text.timeout.connect(self._tick_text)
        self._live_tab.installEventFilter(self)
        # Slow: a "switch tab" request from a second launch (e.g. the applet).
        self._t_req = QTimer(self)
        self._t_req.setInterval(1000)
        self._t_req.timeout.connect(self._poll_request)
        self._t_req.timeout.connect(self._expire_hidden_transcript)
        # The card's status line reads the same local state file as the
        # pill's (#671) — refresh it on the existing 1 s request timer.
        self._t_req.timeout.connect(self._phase_reader.refresh)
        # #686: the pill button's label mirrors the pill's reality on the
        # same tick, however the pill got up or down.
        self._t_req.timeout.connect(self._update_pill_button)
        self._t_req.start()

    def _icon(self):
        # The old blanket swallow around gui_system._icon() was dead
        # defence — the icon lookup cannot realistically raise (a path
        # check plus a QIcon), and the except would hide a real
        # regression as a missing window icon (#807).
        from . import gui_system

        return gui_system._icon()

    @staticmethod
    def _scrollable(page: QWidget) -> QWidget:
        """Wrap one settings-family page for the tab strip (issue #224).

        ``QTabWidget`` sizes the window to the MAXIMUM of all pages' minimum
        heights, so the tall settings pages used to prop the whole window up —
        the 480 px default was silently rendered taller, and the height was
        driven by tabs the user could not even see. Wrapped in a scroll area a
        page no longer sets the floor: the default height still fits it at its
        natural size, and shrinking is the user's choice (the page then
        scrolls). ``widgetResizable`` lets the page fill the viewport exactly
        when there is room, so a wrapped tab looks identical to a plain one;
        the frameless border keeps that true.
        """
        area = QScrollArea()
        area.setWidget(page)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        # Floor the tab at the page's own minimum width (Qt computes it from the
        # page layout - the device radio row, the form labels) so the window can
        # never shrink below the content and raise a HORIZONTAL scrollbar
        # (issue #224: "no horizontal scroll"). Reserve the vertical scrollbar's
        # thickness on top of that: at the default short height the page is
        # taller than the viewport, so a vertical scrollbar shows and eats that
        # much width - without it the floor lands a few px short and the h-scroll
        # returns. The metric (not a literal) keeps it right under any style.
        # Vertical scrolling is unaffected - and still wanted when short.
        opt = QStyleOption()
        opt.initFrom(area)
        extent = area.style().pixelMetric(
            QStyle.PixelMetric.PM_ScrollBarExtent, opt, area
        )
        area.setMinimumWidth(page.minimumSizeHint().width() + extent)
        return area

    def _build_monitor_tab(self, w: QWidget) -> None:
        root = QVBoxLayout(w)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # #671: the docs illustration's card — the SAME shared widget the
        # floating pill renders from. Inside it the shared live scope (one
        # QML file, also used by the panel applet) leads and the transcript
        # follows (issue #224 — the scope used to be behind and the
        # transcript dominated); a QQuickWidget hosts the scope in this
        # Qt-Widgets window and the card's feeds stay exactly as they were.
        # #682: no faux top bar — the window's native decoration carries the
        # title. #993: the card hosts NO action row (``actions=False``) —
        # the drift the issue accepts: the window's UI language (one unified
        # bottom row) outranks card-pill parity for the action row, so the
        # card keeps wave/status/transcript and its controls ride the global
        # bottom row below; the pill keeps its own row unchanged.
        self.card = gui_card.DictationCard(w, actions=False)
        root.addWidget(self.card, 1)
        self.wave = self.card.wave
        self.wave.setMinimumHeight(72)
        self.wave.setSource(QUrl.fromLocalFile(self._wave_qml_path))
        self.wave._fit()
        self._help_register(self.wave, gui_data.TIPS["waveform"], self.tr("Waveform"))
        # #682: the display-only surfaces toggle dictation on a double
        # click — the same affordance the pill carries — and the help panel
        # notes it on both surfaces. The callback resolves the panel at
        # fire time, so the action stays the shared bar's one engine.
        self.card.set_double_click_toggle(lambda: self._status.toggle())
        self._help_register(
            self.card.status_row, gui_data.TIPS["status_line"], self.tr("Status line")
        )

        self.transcript = self.card.transcript
        self.transcript.setAccessibleName(self.tr("Transcript"))
        self.transcript.setPlaceholderText(
            "Start a session - the words you dictate appear here as they commit."
        )
        self._help_register(
            self.transcript, gui_data.TIPS["transcript"], self.tr("Transcript")
        )

        # The status line shows the phase like the pill (#671): the same
        # local state file the shared status reader already watches.
        self._phase_reader = StatusReader(self)
        self._phase_reader.updated.connect(self._show_phase)
        self._phase_reader.refresh()

        # #686/#688/#993: the contextual controls — Copy, Clear, the pill's
        # Show/Hide button and the Monitor-only Pin on top — are BUILT here
        # but placed on the window's global bottom row (in __init__, below
        # this call): the card hosts no action row anymore, the row's left
        # group is this tab's context. Every control carries its glyph as a
        # real button icon (#688): Qt centres an icon with its text as one
        # unit, fixing the inline glyphs' baseline offset. They carry
        # context help like every other view on this tab.
        # #677/#688: the card's purple diamond is the copy icon — the
        # scheme's accent colours it, now as a real button icon so the
        # glyph centres with its word. Like every help-registered view
        # it carries no native tooltip: the Help panel is its only
        # surface.
        self.copy_btn = QPushButton(self.tr("Copy"))
        self.copy_btn.setAccessibleName(self.tr("Copy"))
        self.copy_btn.clicked.connect(self._copy)
        self._help_register(self.copy_btn, gui_data.TIPS["copy"], self.tr("Copy"))
        # #673: Clear wipes the displayed committed transcript by hand —
        # disabled while there is nothing shown, styled like the rest of
        # the row's controls in both schemes. #1025: it streams like its
        # row siblings (Copy/Pill/Pin) — the native tooltip was the last
        # of #688's kind, and the scan test pins its absence.
        self.clear_btn = QPushButton(self.tr("Clear"))
        self.clear_btn.setAccessibleName(self.tr("Clear"))
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(self._clear_transcript)
        self._help_register(
            self.clear_btn, gui_data.TIPS["clear_transcript"], self.tr("Clear")
        )
        # #699: the polling loop and the clear write are shared with the
        # pill. The monitor's Copy stays always-on (its empty-state feedback
        # is the status bar), so only Clear rides the tick.
        self._transcript = TranscriptPane(
            self.transcript,
            [self.clear_btn],
            path_getter=lambda: self._transcript_file,
        )
        # #686/#688: the pill control — a ◎ (the maintainer's pick,
        # #714); the word carries the state and the 1 s tick keeps it
        # honest. Its glyph rides the ink like the other buttons' words
        # (#688), not the accent.
        # #993: Show Pill joins the global row's always-present right zone
        # (built here, placed in __init__) — the pill is the app's floating
        # companion surface, raisable from any tab, not a Live-tab control.
        self.pill_btn = QPushButton(self.tr("Show Pill"))
        self.pill_btn.clicked.connect(self._pill_clicked)
        self._help_register(
            self.pill_btn, gui_data.TIPS["pill_toggle"], self.tr("Pill")
        )
        self.pin_btn = QPushButton(self.tr("Pin on top"))
        # #1029: the Live row's contextual group is decided here, once —
        # on KDE the pin is the desktop's job (the title-bar menu item,
        # the persistent window rule) and the settings checkbox carries
        # the choice and the steps, so the button is built but never
        # placed, never help-registered and never wired. Both consumers
        # of the group read this one list: the placement loop in
        # __init__, and _tab_changed's visibility walk — an unplaced
        # button the walk re-shows would come back as a stray top-level
        # window.
        self._live_context_btns = [self.copy_btn, self.clear_btn]
        if not _on_kde():
            self._live_context_btns.append(self.pin_btn)
            if _on_wayland():
                # xdg-shell has no keep-above request: the flag would be
                # ignored, and changing window flags re-shows the window,
                # which the compositor then re-centres (issue #267). The
                # button stays live — so its help still works — but
                # explains the desktop-side alternative instead of
                # touching flags.
                self.pin_btn.clicked.connect(self._pin_unavailable)
                pin_tip = gui_data.TIPS["pin_wayland"] + " " + _pin_advice()
            else:
                self.pin_btn.setCheckable(True)
                self.pin_btn.toggled.connect(self._pin_toggled)
                pin_tip = gui_data.TIPS["pin"]
            self._help_register(self.pin_btn, pin_tip, self.tr("Pin on top"))
        # #686/#703/#991: the session controls moved out of the Live row —
        # they ride the global bottom row on every tab — reversing #682's
        # placement; the double-click affordance on display-only surfaces
        # stays. #993: with the card's row gone, the four buttons above ride
        # the global row too — Copy/Clear/Pin in its contextual left group,
        # Show Pill in the always-present right zone (placed in __init__).
        self._update_pill_button()
        # #992: the row styles itself at build — one call per button sets
        # glyph, role AND the register's chrome, and leaves the memory the
        # flip walk re-wears (gui_card.restyle_action_buttons, connected
        # below). The settings family, the pill and the shared bar style
        # their own buttons the same way: one implementation, every
        # surface, no native holdouts.
        for btn, kind in (
            (self.copy_btn, "copy"),
            (self.clear_btn, "clear"),
            (self.pill_btn, "pill"),
            (self.pin_btn, "pin"),
        ):
            gui_card.style_action_button(btn, kind)
        gui_wave.scheme_changed.connect(self._apply_scheme_chrome)
        self._apply_scheme_chrome()

    def _show_phase(self, st: dict | None) -> None:
        """The card's status line, the pill's words (#671)."""
        state = (st or {}).get("state", "stopped")
        self.card.set_status(PHASE_LABELS.get(state, "Idle"))
        # #990: the first Start press completes the step guide's Step 2
        # — the blocked-state row stands down and the guide runs on to
        # Step 3 (bind a shortcut), carried by the Help panel. Push only
        # on the real transition: every phase read would otherwise
        # re-push and steal the user's hover.
        if state in ("preparing", "listening"):
            active, step = self._settings.journey_state()
            if active and step == 2:
                self._settings.journey_note_started()
                self._show_step_guide()

    def _push_wave(self, ts: float, level: float) -> None:
        gui_wave.push_wave(self.wave, self._history, ts, level)

    def _freeze_wave(self) -> None:
        gui_wave.freeze_wave(self.wave, self._history)

    def _tick_wave(self) -> None:
        sample = read_level(self._level_file, max_age_s=SCOPE_MAX_AGE_S)
        if sample is None:
            self._freeze_wave()
            interval = gui_wave.WAVE_IDLE_MS
        else:
            now = time.monotonic()
            if now >= self._next_meter_request:
                system.request_meter(state_files.meter_file("monitor"))
                self._next_meter_request = now + gui_wave.METER_RENEWAL_S
            self._push_wave(*sample)
            interval = gui_wave.WAVE_ACTIVE_MS
        if self._t_wave.interval() != interval:
            self._t_wave.setInterval(interval)

    def _set_live_visible(self, visible: bool) -> None:
        if visible:
            self._tick_wave()
            self._tick_text()
            self._t_wave.start()
            self._t_text.start()
        else:
            self._t_wave.stop()
            self._t_text.stop()
            self._freeze_wave()
            self._transcript.reset()

    def _expire_hidden_transcript(self) -> None:
        """Check file age on the existing request timer. The locked reader still decides whether to expire it."""
        if self._t_text.isActive():
            return
        try:
            age = time.time() - self._transcript_file.stat().st_mtime
        except OSError:
            return
        if age >= state_files.TRANSCRIPT_MAX_AGE_S:
            state_files.read_transcript(self._transcript_file)

    def _tick_text(self) -> None:
        # #673: Clear is only pressable while there is something shown —
        # the shared pane owns that rule (#699).
        self._transcript.tick()

    def _tab_changed(self, index: int) -> None:
        """Two groups on the global bottom row follow the tab (#993): the
        settings action row (a child of the row) belongs to the settings
        pages — shown on the settings-family tabs only — and the Live tab's
        contextual controls (Copy/Clear, plus Pin off KDE — #1029) belong
        to Live. The row itself
        and its always-present zone (Show Pill, session controls) are
        present on every tab (#991)."""
        self._settings_actions.setVisible(index in self._SETTINGS_TABS)
        live = index == TAB_INDEX["monitor"]
        # #1029: the shared row list — on KDE it never carries the unplaced
        # pin, so the walk cannot show it as a stray top-level window.
        for btn in self._live_context_btns:
            btn.setVisible(live)
        if index == _HISTORY_TAB_INDEX:
            # The entry list is a live view of the store, not configuration:
            # rebuild it when the tab is opened.
            self._settings.page("history").refresh()
        self._publish_active_tab()

    def _publish_active_tab(self) -> None:
        """The active tab, published for the start path's pill guard
        (#1154): the auto-launched pill skips only while the Live tab
        actually renders the surface — a Monitor open on another tab must
        not swallow the pill the checked setting promised. Best effort
        like the request file: a state-file hiccup never breaks the strip."""
        try:
            self._tab_file.write_text(
                _TAB_NAME.get(self.tabs.currentIndex(), "monitor"),
                encoding="utf-8",
            )
        except OSError:
            pass

    # ---- context help for the Live tab's own views ----------------------------
    def _help_register(self, w: QWidget, tip: str, title: str) -> None:
        """Wire one Monitor-tab view into the same context-help stream the
        settings fields use — hover OR keyboard focus. (The settings fields
        go through the embedded settings window's ``help_tip``; these views
        belong to this window, so they are filtered here and feed the panel
        directly.) The Help panel is the help surface, so these views carry
        no native tooltip of their own."""
        w.setAttribute(Qt.WA_Hover, True)
        w.installEventFilter(self)
        self._help_targets[w] = (title, tip)

    def changeEvent(self, event) -> None:
        # The window's own minimise/restore drives the live timers too: the
        # live tab's Show/Hide alone does not re-fire on every platform's
        # minimise path, so the window state is the reliable seam (#1206).
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._set_live_visible(self.isVisible() and not self.isMinimized())

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() in (QEvent.Type.Show, QEvent.Type.Hide) and obj is self._live_tab:
            self._set_live_visible(
                ev.type() == QEvent.Type.Show and not self.isMinimized()
            )
        if ev.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            hit = self._help_targets.get(obj)
            if hit:
                self._help.show_tip(hit[0], hit[1])
        return super().eventFilter(obj, ev)

    # ---- Help panel state (issue #230) -----------------------------------------
    def _help_settings(self) -> QSettings:
        """Per-user UI state in monitor.conf (#807: the path has one owner
        in config) — deliberately not the engine's config.toml."""
        return QSettings(str(monitor_conf_path()), QSettings.Format.IniFormat)

    def _help_toggled(self, on: bool) -> None:
        self._set_help_open(on, save=True)

    def _help_closed(self) -> None:
        """The panel's own ✕ — the same as shutting it from the bar button."""
        self._set_help_open(False, save=True)
        # #990: the ✕ is the journey's dismissal affordance — ending it
        # stands the callout row down and returns the panel to its usual
        # hover behaviour. The bar button is a view toggle, not a
        # dismissal: the journey keeps its place for when it reopens.
        self._settings.journey_end()

    def _help_f1_toggled(self) -> None:
        """F1 toggles the panel — the keyboard path NoFocus takes away from
        the bar button (issue #243)."""
        self._set_help_open(not self._help_open, save=True)

    def _set_help_open(self, on: bool, save: bool = False) -> None:
        """One place decides the panel's state: the flag is the intent, the
        widget follows. Idempotent, so a double toggle settles without
        recursing."""
        if self._help_open == on:
            if self._help_btn.isChecked() != on:
                self._help_btn.setChecked(on)
            return
        self._help_open = on
        self._help.setVisible(on)
        if on:
            self._apply_help_width()
        if self._help_btn.isChecked() != on:
            self._help_btn.setChecked(on)
        if save:
            self._save_help_state()

    def _apply_help_width(self) -> None:
        """Give the panel its saved width in the split — once, when it is on
        screen, never again (the user's live drag wins after that). The
        space is taken from the live sizes (the splitter's handle is not
        widget space), so the split lands on the saved width instead of
        being re-normalised a pixel or two off it."""
        if not self._help_pending_width:
            return
        sizes = self._middle.sizes()
        avail = sum(sizes) or self._middle.width()
        width = min(self._help_pending_width, max(avail - 100, HelpPanel.MIN_WIDTH))
        if avail > width:
            self._middle.setSizes([avail - width, width])
        self._help_pending_width = 0

    def _save_help_state(self) -> None:
        s = self._help_settings()
        s.setValue("help/visible", self._help_open)
        if self._help_open:
            sizes = self._middle.sizes()
            if len(sizes) == 2 and sizes[1] > 0:
                s.setValue("help/width", sizes[1])
        s.sync()  # on disk before a window-close can race app-quit

    def _restore_help_state(self) -> None:
        s = self._help_settings()
        width = s.value("help/width", 0, int)
        if width >= HelpPanel.MIN_WIDTH:
            self._help_pending_width = width
        self._help_open = s.value("help/visible", False, bool)
        # the saved state decides, in both directions
        self._help.setVisible(self._help_open)
        self._help_btn.setChecked(self._help_open)

    def _apply_fixed_floor(self) -> None:
        """#1023/#1037: the window's fixed minimum width.

        The per-tab floors (#224's no-horizontal-scroll contract — each
        wrapped page's scroll area is floored at that page's own
        minimum) made the window's effective minimum follow the current
        tab: the jitter of the maintainer's pass. The floor is measured
        once from the layout's own minimums — the widest tab with the
        Help panel open, the screenshot's state — so it never follows a
        tab and no pixel is eyeballed: margins, tab bar, splitter handle
        and the panel's own minimum all enter through Qt's computation.
        Signals are blocked while measuring — the tab switches are
        measurement, not navigation, and must not fire ``_tab_changed``.
        The explicit hidden flag (not ``isVisible``, which reports the
        window's inherited state on a window that is not shown yet) is
        what gets restored: a panel restored open must not come out of
        the measurement explicitly hidden."""
        explicitly_hidden = self._help.isHidden()
        self._help.setVisible(True)
        self.tabs.blockSignals(True)
        current = self.tabs.currentIndex()
        floor = 0
        for i in range(self.tabs.count()):
            self.tabs.setCurrentIndex(i)
            floor = max(floor, self.minimumSizeHint().width())
        self.tabs.setCurrentIndex(current)
        self.tabs.blockSignals(False)
        self._help.setVisible(not explicitly_hidden)
        self.setMinimumWidth(floor)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # The first layout pass can reset the split, so the saved width is
        # applied once the window is on screen — and only then (a panel
        # restored shut applies its width when it is next opened).
        if self._help_open:
            self._apply_help_width()
        if not self._first_shown:
            self._first_shown = True
            # The window is still mapping when showEvent fires — a flash
            # during the first paint is invisible (the #288 walk saw
            # exactly that). Guide once it has landed; the tab switch
            # then reads as a deliberate move, not a flicker.
            self._guidance_timer = QTimer(self)
            self._guidance_timer.setSingleShot(True)
            self._guidance_timer.setInterval(450)
            self._guidance_timer.timeout.connect(self._first_run_guidance)
            self._guidance_timer.start()

    def _first_run_guidance(self) -> None:
        """The first open with nothing to dictate points at the one thing
        that must happen first — the button that fixes whatever blocks
        Start — instead of relying on a status-bar line nobody reads
        (#288 fresh-install walk: the cue was "very difficult to notice").
        Switches to the Model tab when it isn't already open, then flashes
        the target button. Also fires on a refused start, so the warning
        and the way to fix it arrive together. A ready engine means
        dictation can start: no guidance."""
        try:
            # The rule lives with its data on the settings window (#803) —
            # relayed through its public interface, not re-derived here.
            btn, what = self._settings.guidance_target()
        except Exception as e:
            print(f"monitor: first-run guidance check failed ({type(e).__name__})")
            return
        if btn is None:
            return
        print(f"monitor: first-run guidance — pointing at {what}")
        # #990: the guidance firing begins the first-run journey — the
        # callout row rises beside the pointed-at control, and the Help
        # panel opens with the step guide (idea 4: the first-run user is
        # given the panel). Idempotent: an active journey keeps its step
        # (a refused Start re-points, it does not restart the count).
        self._settings.journey_begin()
        self._show_step_guide()
        if self.tabs.currentIndex() != _MODEL_TAB_INDEX:
            self.tabs.setCurrentIndex(_MODEL_TAB_INDEX)
        self._flash_button(btn)

    def _show_step_guide(self) -> None:
        """The panel's first-run content (#990): the journey's current
        step, pushed through the panel's own stream, and the panel
        opened when the journey fires or advances — the acceptance
        criterion's balance: dismissal is respected (no re-pop on
        hover), but the journey beginning, advancing, or a refused
        Start earn the panel back. Hovering a field still wins
        afterwards (the latest-content-wins stream); the panel keeps
        updating while shut, so the guide is current whenever it opens.
        """
        guide = self._settings.journey_step_guide()
        if guide is None:
            return
        self._help.show_tip(guide[0], guide[1])
        self._set_help_open(True, save=True)

    def _model_validated_guidance(self) -> None:
        """The journey advance (issue #990): the download child reported
        a validated success — the GLOBAL Start (the unified bottom row,
        #991/#993) flashes IN PLACE, no tab switch, and the step guide
        runs on to Step 2 (press Start). The completion words travel
        through the controller's own status line (one implementation of
        the text — the bar and the callout row agree); this is the
        flash-and-guide half of the advance.
        """
        self._flash_button(self._status.session_btn)
        self._show_step_guide()

    def _flash_button(self, btn) -> None:
        """One flash on a button — two quick dips, one event, impossible
        to miss. An effect animation, not a stylesheet blink: a hand-picked
        highlight would fight the user's palette, and this stays
        theme-agnostic. Self-removing."""
        if btn is None:
            return
        if btn.graphicsEffect() is not None:
            return  # a flash is already playing — one at a time
        fx = QGraphicsOpacityEffect(btn)
        btn.setGraphicsEffect(fx)
        anim = QPropertyAnimation(fx, b"opacity", btn)
        anim.setDuration(_FLASH_DURATION_MS)
        anim.setKeyValueAt(0.0, 1.0)
        anim.setKeyValueAt(0.22, 0.15)
        anim.setKeyValueAt(0.48, 1.0)
        anim.setKeyValueAt(0.72, 0.15)
        anim.setKeyValueAt(1.0, 1.0)

        def done():
            # Removing the effect from the widget deletes it — verified
            # against PySide6 6.12: setGraphicsEffect(None) destroys the
            # effect outright, parented or not. So fx gets no deleteLater
            # (the #288 walk caught exactly that RuntimeError on a clean
            # completion), and the animation — which outlives its target
            # by exactly this line — goes with it.
            btn.setGraphicsEffect(None)
            anim.deleteLater()

        anim.finished.connect(done)
        anim.start()

    def _poll_request(self) -> None:
        """A second launch (e.g. the applet) writes the tab it wants; apply it
        and bring this window forward, then consume it."""
        try:
            if self._req_file.is_file():
                content = self._req_file.read_text().strip()
                if content and content != self._last_req:
                    self._last_req = content
                    tab = content.split(":", 1)[0]
                    if tab == "guide":
                        # A refused start from any surface (#288 walk —
                        # one logic, every surface): the tray, a keybind
                        # or the CLI wrote this request instead of
                        # running the toggle in-window. Apply the same
                        # rule — the button that fixes the blocker
                        # flashes — and raise, as every request does.
                        self._first_run_guidance()
                    elif tab in TAB_INDEX:
                        self.tabs.setCurrentIndex(TAB_INDEX[tab])
                    else:
                        # Refuse loudly (#801): the old .get(tab, 0)
                        # misrouted an unknown name to the Monitor tab,
                        # so a typo'd request "worked" on the wrong
                        # page. Log the refusal and leave the strip
                        # where it is; the request is still consumed.
                        system._log_line(
                            f"window.request: unknown tab {tab!r} - ignored"
                        )
                    self.raise_()
                    self.activateWindow()
                try:
                    self._req_file.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    # ---- actions -------------------------------------------------------------
    def _clear_transcript(self) -> None:
        """#673: wipe the displayed committed transcript. Every live
        surface reads the same state file, so writing the empty text
        clears this pane and the pill's preview together (#699: the write
        and the re-read are the shared pane's)."""
        self._transcript.clear()

    def _pill_clicked(self) -> None:
        """#686/#1046: Show opens the pill through the dictation start's
        own race-safe detached launch; Hide signals the pill process,
        which closes through its normal path — position saved, no
        confirmation, the button being the explicit choice. The button
        and the Desktop checkbox are one switch (#1046): the click
        mirrors the pill's reality into the setting, and the write
        settles at once so the child this click spawns never reads a
        stale false back."""
        if lifecycle.pill_up():
            lifecycle.stop_pill()
            self._settings.apply_pill_state(False)
        else:
            lifecycle.show_pill()
            self._settings.apply_pill_state(True)

    def _update_pill_button(self) -> None:
        """#686: the Live row's pill button mirrors the pill's reality —
        Show while it is down, Hide while one is up — however it got
        there: this button, ``tays pill``, a dictation start or a close
        from the pill itself. #688: the ◎ rides as a real button icon,
        so the word alone is the text — and the accessible name."""
        word = self.tr("Hide Pill") if lifecycle.pill_up() else self.tr("Show Pill")
        if self.pill_btn.text() != word:
            self.pill_btn.setText(word)
        self.pill_btn.setAccessibleName(word)

    def _apply_scheme_chrome(self) -> None:
        """#677: the Monitor's own chrome — the register every styled
        control wears and the tab strip — follows the scheme like the
        card does. The tab strip's stylesheet stops Qt's app-palette
        propagation at the QTabWidget, so the pane subtree would keep
        its build-time palette while the chrome around it flips (the
        light-chrome-over-dark-pane split of the #830 report):
        re-wearing the app palette there resumes propagation below it.
        The register walk covers the whole window — Live row, global
        row, settings family, shared bar — so one flip re-wears the one
        language everywhere."""
        self._restyle_action_buttons()
        self._apply_tab_style()
        self.tabs.setPalette(gui_wave.app_palette())

    def _restyle_action_buttons(self) -> None:
        """#677/#682/#688/#992: one walk over the whole window re-wears
        the register from the scheme's tokens — the Live row's glyphs
        and roles, the global row, the settings family's buttons and the
        shared bar included. The register itself lives in gui_card (the
        one table and the one chrome), so no surface bakes a
        glyph/colour pair inline and the rows cannot drift; the copy
        diamond keeps the scheme's accent, the row's other glyphs ride
        the ink like their words, and only Start/Stop carry a state
        colour (that rides with the shared bar's own buttons)."""
        gui_card.restyle_action_buttons(self)

    def _apply_tab_style(self) -> None:
        """#677: the tab strip in the scheme's tokens. #836: the style
        itself lives in the token table's module — gui_wave.style_tab_bar
        is the ONE implementation every host's strip calls (the
        standalone settings window's strip rides it too), so the strips
        cannot drift."""
        gui_wave.style_tab_bar(self.tabs.tabBar())

    def _copy(self) -> None:
        text = self.transcript.toPlainText()
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage(self.tr("Copied to clipboard"), 2000)
        else:
            self.statusBar().showMessage(self.tr("Nothing to copy yet"), 2000)

    def _pin_toggled(self, on: bool) -> None:
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    def _pin_unavailable(self) -> None:
        """Wayland (issue #267): the compositor, not the app, decides
        stacking — xdg-shell has no keep-above request — so there is no flag
        to set here. Point at the detected desktop's own control instead."""
        self.statusBar().showMessage(
            self.tr("Pinning is up to the desktop on Wayland. ") + _pin_advice(), 5000
        )

    def _on_keep_above_choice(self, checked: bool) -> None:
        """#1029: checking the KDE keep-above checkbox is the choice that
        opens the Help panel — the desktop-side steps (the title-bar menu
        item, the persistent window rule) stream like every other control
        (#688). Unchecking just persists off: no panel, no noise. The
        settings window's reload guard keeps restores off this path."""
        if checked:
            self._help.show_tip(
                self.tr("Keep the window above others"),
                gui_data.TIPS["keep_above"],
            )
            self._set_help_open(True)

    def closeEvent(self, event) -> None:
        self._save_help_state()  # persist the panel's last width
        for t in (self._t_wave, self._t_text, self._t_req):
            t.stop()
        self._status.stop()  # shared bar's status timer
        # Clean up the embedded settings window (any in-flight job) — we
        # own their lifetime here. The teardown owns the ordering: the
        # shutdown runs even if the timer stop raises (#803), and nothing
        # here swallows a failure past it.
        self._settings.teardown()
        super().closeEvent(event)


def main(initial_tab: int = 0) -> int:
    # #964: Qt's category messages ride the log family like the tray's.
    session_log.install_qt_message_handler()
    app = QApplication.instance() or QApplication(sys_argv())
    gui_wave.install_app_identity(app)
    # Fusion honours the Qt palette so native controls wear the scheme like
    # the custom-painted surfaces (#1208); the platform style can draw them
    # from the desktop's GTK theme instead.
    app.setStyle("Fusion")
    gui_wave.ensure_scheme_resolved()
    gui_wave.apply_app_palette()
    win = MonitorWindow(initial_tab)
    win.show()
    return app.exec()


def sys_argv() -> list[str]:
    import sys

    return sys.argv
