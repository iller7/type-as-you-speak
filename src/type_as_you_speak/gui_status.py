# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Read local session state for Qt without waiting for hardware discovery,
and the shared session bar (StatusPanel) that both hosts compose.

The panel moved here from gui_settings (issue #545 split): it is the one
status bar the standalone settings window and the monitor window share,
so it belongs with the reader that feeds it. gui_settings re-exports it
and IDLE_STATUS to keep the old import surface working.
"""

from queue import SimpleQueue
from threading import Thread
from time import monotonic

from PySide6.QtCore import (
    QObject,
    QEvent,
    QPropertyAnimation,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)

from PySide6.QtGui import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QGraphicsOpacityEffect,
    QWidget,
)

from . import gui_card, gui_data, gui_wave, status
from .config import load_config


class _Result(QObject):
    """Outlive a closed view until the worker finishes. Qt disconnects deleted receivers."""

    ready = Signal(object)


class _SessionResult(QObject):
    """Carrier for one Start/Stop/Cancel subprocess (#582): the child runs
    on the QThreadPool and reports back here, so a slow `tays` never blocks
    the UI thread. Unparented like _Result (#1105): it outlives the closed
    view until the worker finishes, and Qt disconnects the deleted receiver,
    so a late result lands nowhere — a parented carrier is deleted with the
    window and its queued emit raises on the deleted source."""

    done = Signal(
        str, object
    )  # kind ("toggle"/"cancel"), CompletedProcess or Exception


def _read(result: _Result) -> None:
    # The full config load stays per tick (#807): the snapshot reports
    # the configured engine/model/device, which change whenever the
    # settings window saves — this surface's job is the live configured
    # state within one poll, and the parse is bounded (one small TOML
    # file). The rarely-changing flag is tray's history visibility,
    # which caches by the file's mtime at its own site.
    try:
        cfg = load_config()
        st, gpu = status._session_status(cfg)
        st["configured_device"] = cfg["device"]
        st["configured_offline"] = cfg["strict_offline"]
        snapshot = st, gpu
    except Exception:
        snapshot = None
    result.ready.emit(snapshot)


def _probe_hardware(kind: str, results: SimpleQueue) -> None:
    try:
        name = status._gpu_name() if kind == "gpu" else status._cpu_name()
    except Exception:
        name = None
    results.put(name)


class StatusReader(QObject):
    """One pending state read and one optional hardware probe per view."""

    updated = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._result = _Result()
        self._result.ready.connect(self._received)
        self._busy = self._again = False
        self._key = None
        self._probe = None
        self._results = SimpleQueue()
        self._label = None
        self._retry = 0.0

    def refresh(self, *, force: bool = False) -> None:
        if self._busy:
            self._again |= force
            return
        self._busy = True
        result = self._result
        QThreadPool.globalInstance().start(lambda: _read(result))

    @Slot(object)
    def _received(self, snapshot) -> None:
        self._busy = False
        if self._again:
            # A toggle finished after this request started. Only publish a fresh read.
            self._again = False
            self.refresh()
            return
        if snapshot is None:
            self.updated.emit(None)
            return
        st, gpu = snapshot
        kind = "gpu" if gpu else "cpu" if st["device"] in ("cpu", "auto") else None
        key = st["pid"], st["device"], kind
        if key != self._key:
            self._key = key
            self._results = SimpleQueue()
            self._label = None
            self._retry = 0.0
        probing = self._probe is not None and self._probe.is_alive()
        if not probing and not self._results.empty():
            self._label = self._results.get_nowait()
            self._retry = monotonic() + 60
        if kind and self._label:
            st[kind] = self._label
        elif kind and not probing and monotonic() >= self._retry:
            # Each session owns a different queue. Late results cannot label a new device.
            self._probe = Thread(
                target=_probe_hardware, args=(kind, self._results), daemon=True
            )
            self._probe.start()
        self.updated.emit(st)


# The idle state's words (issue #224): the shared bar opens on them on load
# and shows them again after a session ends, so one state never carries two
# names. The CLI's own stop line stays terminal copy.
IDLE_STATUS = "tays Dictation: stopped"


class StatusPanel(QWidget):
    """The shared session bar: the live status line plus the Start/Stop button
    and its Cancel twin (#458 — Cancel discards the session, Stop finalises
    it; Cancel is only enabled while a session runs).

    One implementation, reused by both the standalone settings window and the
    combined main window (where it sits above every tab, so the bar is identical
    on all of them and any future tab inherits it automatically). #682: the
    Monitor's bar keeps only the status line (and its Help toggle) — the two
    buttons are built here as always but the host moves them onto its global
    bottom row via :meth:`relocate_session_controls` (#991: reachable on
    every tab), so the panel stays the one
    implementation of the action (state driving, in-flight guard, feedback)
    wherever the buttons live. ``sessionFeedback`` carries a toggle's
    one-line result to the host window's status bar, because a plain QWidget
    has no status bar of its own.

    The owner declares the two things the panel calls — ``status_line(st)``
    for the bar's text and ``tays(kind)`` to run a session command (#803) —
    through public methods, not privates the panel would have to know the
    owner's class to reach."""

    sessionFeedback = Signal(str)
    # A toggle that was refused (no model, tools missing): the host window
    # can point at what to do first, not only say why (#288 first-load walk).
    startRefused = Signal()
    # #1025: the session buttons' help stream — (heading, tip), the shape
    # every help registry in the codebase speaks. The panel owns the
    # buttons (wherever the host relocates them, #991), so it owns their
    # tips; the host connects this to its help surface.
    help_tip = Signal(str, str)

    # #1049: the settled save state has a lifetime — it appears, holds its
    # few seconds, then fades out gradually; the pending/failed states stay
    # visible (they are the signals the bar exists to carry). Class
    # constants so tests tune them short. The fade follows the
    # _flash_button precedent: an effect animation, not a stylesheet
    # blink — theme-agnostic, and the #288-verified cleanup (the effect
    # dies with setGraphicsEffect(None), no deleteLater on it).
    SAVE_STATE_HOLD_MS = 3000
    SAVE_STATE_FADE_MS = 500

    def __init__(
        self,
        owner,
        parent: QWidget | None = None,
        *,
        session_controls: bool = True,
        cancel_button: bool = True,
    ) -> None:
        super().__init__(parent)
        self._owner = owner
        self._action_in_flight = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel()
        # #1035: the save state's slot — status information lives in the
        # status bar, so the settings window feeds this slot through
        # :meth:`adopt_save_state`. The panel stays generic: it does not
        # know the words, the host adopts a state source into it.
        self.state_label = QLabel("")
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
        # spaces/enters must never re-fire it. #1031: the Monitor builds
        # the panel with cancel_button=False — its unbusy row carries no
        # Cancel at all (discard stays on the pill's row and `tays
        # cancel`); the standalone settings bar keeps it.
        if cancel_button:
            self.cancel_btn = QPushButton(self.tr("Cancel"))
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.cancel_btn.clicked.connect(self._cancel_clicked)
        else:
            self.cancel_btn = None
        # #1025: the session buttons stream help like every control — the
        # panel keeps the registry, the host feeds the surface (the
        # Monitor relocates these onto its global bottom row, #991; the
        # standalone bar carries both, the Monitor's row none — #1031).
        self._help_tips: dict[QWidget, tuple[str, str]] = {}
        self._help_register(
            self.session_btn,
            gui_data.TIPS["session_toggle"],
            self.tr("Start / Stop"),
        )
        if self.cancel_btn is not None:
            self._help_register(
                self.cancel_btn,
                gui_data.TIPS["session_cancel"],
                self.tr("Cancel"),
            )
        # #1035: the save-state slot streams its explanation too — the
        # label's #1025 registration moved here with it.
        self._help_register(
            self.state_label,
            gui_data.TIPS["save_state"],
            self.tr("Save state"),
        )
        # #688: the glyphs ride as real button icons — Qt centres an icon
        # with its text as one unit, fixing the inline glyphs' baseline
        # offset — and the state's colour rides with them. A scheme flip
        # redraws them like the card's chrome does.
        gui_wave.scheme_changed.connect(self._apply_button_chrome)
        self._apply_button_chrome()
        lay.addWidget(self.status_label, 1)
        lay.addWidget(self.state_label)
        if session_controls:
            lay.addWidget(self.session_btn)
            if self.cancel_btn is not None:
                lay.addWidget(self.cancel_btn)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        # #1049: the settled state's hold — a single shot that starts the
        # fade when the hold expires; the running animation, if any, is
        # tracked for cancellation (a state change cancels it).
        self._save_settle_hold = QTimer(self)
        self._save_settle_hold.setSingleShot(True)
        self._save_settle_hold.timeout.connect(self._start_save_state_fade)
        self._save_fade_anim = None
        self._reader = StatusReader(self)
        self._reader.updated.connect(self._show_status)
        self._timer.timeout.connect(self._reader.refresh)
        self._reader.refresh()
        self._timer.start()

    def add_end_widget(self, w: QWidget) -> None:
        """Append a widget to the end of the bar. The monitor uses this for
        the Help toggle; the standalone settings window never calls it, so
        its bar stays status + Start/Stop."""
        self.layout().addWidget(w)

    def relocate_session_controls(self, layout, *, ahead=()) -> None:
        """#682: move Start/Cancel into a host layout and the shared bar
        keeps the status line (and Help). #991: the Monitor's host is its
        global bottom row — present on every tab, reversing #682's Live-row
        placement. #703: the placement itself (stretch, Cancel, Start/Stop
        at the row's right end) rides gui_card's one helper, the same call
        the pill's row makes, so the rows cannot drift. #993: ``ahead``
        passes through — widgets of the row's always-present zone that sit
        left of the session controls (the Monitor's Show Pill). #1031:
        ``cancel_btn`` may be None — the Monitor's unbusy row carries no
        Cancel and the helper simply places what exists. The buttons keep
        their state driving, in-flight guard and feedback here; only their
        home moves."""
        gui_card.place_session_controls_end(
            layout, self.cancel_btn, self.session_btn, ahead=ahead
        )

    def toggle(self) -> None:
        """Start/Stop on demand — a host surface that carries no button of
        its own (the Monitor's double-click affordance, #682) fires the
        same action the bar's button would."""
        self._session_clicked()

    def stop(self) -> None:
        self._timer.stop()

    def set_save_state(self, text: str, settled: bool = True) -> None:
        """#1035: the host feeds the save state into the bar's slot.
        #1049: settled-ness rides along — the settled words hold their
        few seconds and then fade out gradually; the pending/failed
        words stay visible (they are the signals the bar exists to
        carry). A state change cancels any running hold/fade and resets
        opacity before the new words land."""
        self._save_settle_hold.stop()
        if self._save_fade_anim is not None:
            self._save_fade_anim.stop()
            self._save_fade_anim.deleteLater()
            self._save_fade_anim = None
        # The previous fade's effect, if any, goes with the state change:
        # setGraphicsEffect(None) destroys it outright (the #288-verified
        # cleanup), so the new words land at full opacity. The effect
        # never touched the layout — the label keeps its space.
        if self.state_label.graphicsEffect() is not None:
            self.state_label.setGraphicsEffect(None)
        self.state_label.setText(text)
        if settled:
            self._save_settle_hold.start(self.SAVE_STATE_HOLD_MS)

    def _start_save_state_fade(self) -> None:
        """#1049: the hold expired — fade the settled words out gradually.
        The effect stays parented at opacity 0: removing it would bring
        the label back, and "disappears" means invisible while the label
        keeps its layout space. The next state change cleans up (the
        slot's setGraphicsEffect(None)); the animation object goes with
        the cancellation."""
        fx = QGraphicsOpacityEffect(self.state_label)
        self.state_label.setGraphicsEffect(fx)
        anim = QPropertyAnimation(fx, b"opacity", self.state_label)
        anim.setDuration(self.SAVE_STATE_FADE_MS)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.start()
        self._save_fade_anim = anim

    def adopt_save_state(self, source) -> None:
        """#1035: one implementation, both hosts — connect a state source
        (the settings window: ``save_state_changed`` + ``save_state_text``)
        to the slot, and sync the initial state: the source's construction
        emit predates this connection, so the sync is what puts the first
        words on the bar. #1049: the initial sync's settled-ness reads
        ``save_state_settled()`` — the first settled words fade too."""
        source.save_state_changed.connect(self.set_save_state)
        self.set_save_state(source.save_state_text(), source.save_state_settled())

    def _help_register(self, w: QWidget, tip: str, title: str) -> None:
        """#1025: one of the bar's buttons joins the context-help stream
        — hover OR focus, the same contract every settings field wears.
        The registry and the filter live here because the panel owns the
        buttons; the words reach the host through :attr:`help_tip`."""
        w.setAttribute(Qt.WA_Hover, True)
        w.installEventFilter(self)
        self._help_tips[w] = (title, tip)

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.Type.Enter:
            hit = self._help_tips.get(obj)
            if hit:
                self.help_tip.emit(hit[0], hit[1])
        return super().eventFilter(obj, ev)

    def _apply_button_chrome(self) -> None:
        """#688, DRY follow-up: the glyphs and colours ride gui_card's
        one table (style_action_button / session_kind) — the same calls
        the pill's row makes, so the two rows cannot drift. Start wears
        the scheme's accent with ▶, Stop the amber with ◼ — text and
        icon together, so the state reads at a glance; Cancel's ✕ rides
        the ink like its word. The unavailable state's plain Toggle
        promises no action, so it carries no glyph and its word rides
        the muted ink — but #992 gave it the register's chrome too: its
        disabled Cancel neighbour wears it, and one bare native button
        beside a registered one is the split #992 removes. The colour
        lives on the buttons themselves, so the standalone bar wears it
        too."""
        kind = gui_card.session_kind(
            self.session_btn.text(), self.tr("Stop"), self.tr("Start")
        )
        if kind is None:
            gui_card.style_unavailable_button(self.session_btn)
        else:
            gui_card.style_action_button(self.session_btn, kind)
        if self.cancel_btn is not None:
            gui_card.style_action_button(self.cancel_btn, "cancel")

    def _show_status(self, st: dict | None) -> None:
        # A session action still running on the pool keeps both buttons
        # down: a second click would race the child already in flight.
        self.session_btn.setEnabled(not self._action_in_flight)
        if self.cancel_btn is not None:
            self.cancel_btn.setEnabled(
                not self._action_in_flight and st is not None and st["running"]
            )
        if st is None:
            word = self.tr("Toggle")
            self.status_label.setText(self.tr("status: (unavailable)"))
        else:
            self.status_label.setText(self._owner.status_line(st))
            word = self.tr("Stop") if st["running"] else self.tr("Start")
        if self.session_btn.text() != word:
            # #688: the glyph and its colour follow the state switch.
            self.session_btn.setText(word)
            self._apply_button_chrome()
        if self._feedback is not None:
            line, self._feedback = self._feedback, None
            if st is not None and not st["running"]:
                self.sessionFeedback.emit(IDLE_STATUS)
            elif line:
                self.sessionFeedback.emit(line)

    def _session_clicked(self) -> None:
        self._run_session_action("toggle")

    def _cancel_clicked(self) -> None:
        # Cancel (#458): the CLI tells the session to discard pending audio
        # and held text — nothing is typed. Unlike the toggle's deferred
        # feedback, the result is announced right away: cancel never starts
        # a new session, so there is no stale-line race to wait out.
        self._run_session_action("cancel")

    def _run_session_action(self, kind: str) -> None:
        """Start/Stop/Cancel off the UI thread (#582): the child can wait
        several seconds, and the window must stay responsive while it
        does. Buttons go down for the flight; the result comes back
        through _SessionResult.done."""
        if self._action_in_flight:
            return
        self._action_in_flight = True
        self.session_btn.setEnabled(False)
        if self.cancel_btn is not None:
            self.cancel_btn.setEnabled(False)
        result = _SessionResult()
        result.done.connect(self._session_action_done)
        owner = self._owner

        def work() -> None:
            try:
                result.done.emit(kind, owner.tays(kind))
            except Exception as e:
                result.done.emit(kind, e)

        QThreadPool.globalInstance().start(work)

    @Slot(str, object)
    def _session_action_done(self, kind: str, payload) -> None:
        self._action_in_flight = False
        if isinstance(payload, Exception):
            QMessageBox.warning(
                self,
                self.tr("Session"),
                self.tr("{k} failed: {e!r}").format(k=kind, e=payload),
            )
            self._reader.refresh(force=True)
            return
        p = payload
        detail = (p.stdout or p.stderr).strip().splitlines()
        line = detail[-1] if detail else ""
        # The bar speaks the app's name, not the CLI's (#288 walk): a
        # toggle line arrives as "tays: ..." and the status bar re-labels
        # it "tays Dictation: ...".
        if line.startswith("tays: "):
            line = "tays Dictation: " + line[len("tays: ") :]
        if kind == "toggle":
            refused = p.returncode != 0
            # A refusal must remain visible. For successful toggles, wait
            # for a fresh snapshot before choosing the launch line or
            # idle message.
            self._feedback = None if refused else line
            if refused and line:
                self.sessionFeedback.emit(line)
                self.startRefused.emit()
        elif line:
            self.sessionFeedback.emit(line)
        self._reader.refresh(force=True)
