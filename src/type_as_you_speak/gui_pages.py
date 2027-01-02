# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Settings forms. The host owns configuration, contextual help and shortcut registration."""

import html
import re
import time
from datetime import date, datetime, timedelta

from PySide6.QtCore import QEvent, QObject, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import (
    bug_report,
    gui_card,
    gui_data,
    gui_history_map,
    gui_spacing,
    gui_wave,
    history,
    input_setup,
    keybind,
    setup,
)
from .config import load_config

# The fixer's status lines carry the terminal's colour when the process has
# one (launched from a terminal); the log is the window's surface, not a
# terminal, so the sink strips the escapes (#989).
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def input_fix_dialog_text(steps: list) -> str:
    """The approval dialog's text (#989): the intro, every planned step with
    its exact command, and the sudo note. The facts come from
    :func:`input_setup.consent_items` — the same source the CLI prints
    before it asks — so what is approved and what is shown cannot drift.
    Plain text by design: the commands must be readable, not decorative."""
    lines = ["The guided fix runs these steps, in order:", ""]
    for what, preview in input_setup.consent_items(steps):
        if preview is None:
            lines.append(f"· {what}")
        else:
            lines.append(f"→ {what}")
            lines.append(f"    {preview}")
        lines.append("")
    lines.append("Nothing is applied without your approval.")
    if any(step.sudo for step in steps):
        lines.append("(Steps marked sudo may ask for your password.)")
    return "\n".join(lines)


def spin_box(key: str) -> QSpinBox | QDoubleSpinBox:
    if key in gui_data._SPIN_INT:
        field = QSpinBox()
        lo, hi, step = gui_data._SPIN_INT[key]
    else:
        field = QDoubleSpinBox()
        field.setDecimals(2)
        lo, hi, step = gui_data._SPIN_FLOAT[key]
    field.setRange(lo, hi)
    field.setSingleStep(step)
    return field


class _BugReportResult(QObject):
    """Carrier for the off-thread bug-report submission (#970): the worker
    emits the result dict, and it lands back on the GUI thread through this
    signal. Parenting to the page means a late result lands nowhere once the
    page is gone — the same contract as the tray launch."""

    done = Signal(object)


class _InputResult(QObject):
    """Carrier for the off-thread input check and fix (#989): status lines
    stream as they happen and one final payload lands back on the GUI
    thread — a widget is never touched from the worker thread (the
    python-desktop contract). Parenting to the page means a late result
    lands nowhere once the page is gone — the same contract as the bug
    report."""

    line = Signal(str)
    done = Signal(object)


class SystemPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.fields = {
            "duck_volume_pct": spin_box("duck_volume_pct"),
            "duck_ramp_ms": spin_box("duck_ramp_ms"),
            "tray_visible": QCheckBox(
                self.tr("Show the system tray icon (and at login)")
            ),
        }
        # #851: the maintainer's order — Desktop on top, Background audio
        # below it.
        desktop = QGroupBox(self.tr("Desktop"))
        form = QFormLayout(desktop)
        gui_spacing.space_group(desktop)
        form.addRow(self.fields["tray_visible"])
        self.fields["resident_engine"] = QCheckBox(
            self.tr("Keep the engine warm between sessions")
        )
        form.addRow(self.fields["resident_engine"])
        self.fields["pill_mode"] = QCheckBox(
            self.tr("Show the floating dictation pill")
        )
        form.addRow(self.fields["pill_mode"])
        # #925/#1046: the checkbox is the pill's switch — checked means
        # the pill is up, clearing hides it (the ✕ close's "just this
        # time" is the one deliberate exception: checked while snoozed).
        # The label itself is a #660 contract (the pill's close prompt
        # points at the exact string to walk users back here), so the
        # contract is made visible with a hint line under the checkbox —
        # not a reword, and not a hover-only tip.
        pill_hint = QLabel(
            self.tr(
                "Checked means the pill is up — a dictation opens it "
                "again; clearing hides it."
            )
        )
        pill_hint.setObjectName("pill_hint")
        self.pill_hint = pill_hint
        self._style_pill_hint()
        gui_wave.scheme_changed.connect(self._style_pill_hint)
        form.addRow(pill_hint)
        # #1029: KDE-only. On KDE the Monitor's "Pin on top" button is
        # gone from the row — the desktop does the pinning itself (the
        # title-bar menu item, the persistent window rule), and this
        # checkbox carries the choice: checking it streams the steps
        # into the Help panel (TIPS["keep_above"]). Every other desktop
        # keeps the button, so the field stays hidden there. The desktop
        # does not change mid-session, so build-time visibility is the
        # whole decision.
        self.fields["keep_above"] = QCheckBox(self.tr("Keep the window above others"))
        form.addRow(self.fields["keep_above"])
        if keybind._detect_de() != "kde":
            self.fields["keep_above"].hide()
        # Appearance (#830): the app's own light/dark choice, independent of
        # the desktop. The combo's text is prose; the stored value is the
        # item's data ("system" | theme slug), like history_retention.
        self.fields["appearance"] = QComboBox()
        # #1147: the default entry is "System Default" — the walkthrough
        # rename that supersedes #1017's "Dictation Default", because the
        # entry follows the desktop's light/dark setting and the new name
        # states what it does. The data stays "system" (the entry follows
        # the desktop's scheme — no behaviour change). #1074: it wears the
        # theme rows' colour chip too — the same ink/face/accent bands,
        # built from the palette the entry resolves to (the identity
        # palette the desktop's scheme selects), so the combo reads as
        # one swatch family instead of half marked.
        self.fields["appearance"].addItem(
            QIcon(gui_wave.system_swatch()),
            self.tr("System Default"),
            "system",
        )
        # #851: the identity pair holds rows 2-3 (Light, Dark); every other
        # theme in the table follows, alphabetical by its prose name. The
        # table's own declaration order is not a display contract. #938:
        # each theme row carries its colour chip beside the prose; a
        # missing chip degrades to no icon (the tray's pattern), the row
        # never drops.
        ordered = ("light", "dark") + tuple(
            sorted(
                (s for s in gui_wave.THEMES if s not in ("light", "dark")),
                key=gui_wave.THEME_NAMES.__getitem__,
            )
        )
        for _slug in ordered:
            _chip = gui_wave.theme_swatch(_slug)
            self.fields["appearance"].addItem(
                QIcon(_chip) if _chip is not None else QIcon(),
                self.tr(gui_wave.THEME_NAMES[_slug]),
                _slug,
            )
        form.addRow(self.tr("Appearance:"), self.fields["appearance"])
        # The shortcut lives in monitor.conf, separate from the engine configuration.
        self.dictation_edit = QKeySequenceEdit()
        self.dictation_edit.setMaximumSequenceLength(1)
        self.dictation_edit.setClearButtonEnabled(True)
        for button in self.dictation_edit.findChildren(QToolButton):
            button.setToolTip(self.tr("Clear the recorded combo"))
        form.addRow(self.tr("Dictation key:"), self.dictation_edit)

        audio = QGroupBox(self.tr("Background audio while dictating"))
        form = QFormLayout(audio)
        gui_spacing.space_group(audio)
        form.addRow(
            self.tr("Reduce background volume to (% - 0 = mute):"),
            self.fields["duck_volume_pct"],
        )
        form.addRow(self.tr("Fade time (ms):"), self.fields["duck_ramp_ms"])

        # #989: the typing-input report and the guided fix — the GUI end of
        # the parity the CLI has carried since #548: `tays setup` reports
        # the same requirements and offers the same consent-gated fix. One
        # implementation behind both (setup.runtime_checks for the report,
        # input_setup's detect/gaps/plan/apply_steps for the fix), so the
        # two surfaces cannot drift. The report names the misses; the fix
        # button offers the plan — every command shown before it runs.
        input_group = QGroupBox(self.tr("Typing input"))
        iform = QFormLayout(input_group)
        gui_spacing.space_group(input_group)
        self.input_status = QLabel("")
        self.input_status.setWordWrap(True)
        self.input_status.setObjectName("input_status")
        # Rich text: the miss lines ride the danger token, their hints the
        # muted one — the palette table, not raw colour, so both schemes
        # fall out of the tokens.
        self.input_status.setTextFormat(Qt.TextFormat.RichText)
        iform.addRow(self.input_status)
        self.input_fix_btn = QPushButton(self.tr("Fix input stack…"))
        # #992: the settings family wears the designed register — the
        # button is not a native holdout beside the themed tabs.
        gui_card.style_plain_button(self.input_fix_btn)
        self.input_fix_btn.hide()  # appears only when a check finds gaps
        iform.addRow(self.input_fix_btn)
        self.input_fix_log = QLabel("")
        self.input_fix_log.setWordWrap(True)
        self.input_fix_log.setObjectName("input_fix_log")
        self.input_fix_log.setStyleSheet(
            f"color: {gui_wave.current_palette()['muted']};"
        )
        self.input_fix_log.hide()  # appears once a fix has run
        iform.addRow(self.input_fix_log)
        self.input_fix_btn.clicked.connect(self._fix_input_clicked)
        self._input_checked = False
        self._input_busy = False
        # The last report, so a scheme flip can re-render it (#922: the
        # bound-method follow below, never a lambda closure).
        self._input_payload = None

        # #965: the diagnostics master switch — the log family's on/off.
        # Its own group: it governs the whole process, not one surface.
        diagnostics = QGroupBox(self.tr("Diagnostics"))
        dform = QFormLayout(diagnostics)
        gui_spacing.space_group(diagnostics)
        self.fields["diagnostics"] = QCheckBox(self.tr("Write diagnostic logs"))
        dform.addRow(self.fields["diagnostics"])
        # #970: the one-click bug report lives with the diagnostics story — it
        # packages the same log family the switch above governs. The button is
        # an action, not a settings field, so it is not in self.fields; its
        # explanation is a TIPS entry registered by SettingsWindow (the Help
        # panel is the help surface), so the button carries no native tooltip.
        self.bug_report_button = QPushButton(self.tr("Submit bug report"))
        # #992: the designed register — the one styling language — so the
        # button is not a native holdout beside the themed tabs.
        gui_card.style_plain_button(self.bug_report_button)
        dform.addRow(self.bug_report_button)
        self.bug_report_status = QLabel("")
        self.bug_report_status.setWordWrap(True)
        self.bug_report_status.setObjectName("bug_report_status")
        self.bug_report_status.setStyleSheet(
            f"color: {gui_wave.current_palette()['muted']};"
        )
        self.bug_report_status.hide()  # appears only once there is a result
        dform.addRow(self.bug_report_status)
        self.bug_report_button.clicked.connect(self._submit_bug_report)
        # #1036: the web route's finish steps rise as a callout — the
        # paste is the one thing the reporter must do by hand, and plain
        # paragraph text lost it in the page. The flag drives the
        # scheme-flip re-derivation below (the treatment bakes tokens).
        self._bug_report_callout = False
        gui_wave.scheme_changed.connect(self._bug_report_scheme_flip)

        layout = QVBoxLayout(self)
        gui_spacing.space_margins(layout)
        gui_spacing.space_groups(layout)
        layout.addWidget(desktop)
        layout.addWidget(audio)
        layout.addWidget(input_group)
        layout.addWidget(diagnostics)
        layout.addStretch(1)

        # Bound-method follow (#922): a lambda closure would hold the page
        # alive for the app's lifetime. The report re-renders with the new
        # scheme's tokens; the log's grey follows too.
        gui_wave.scheme_changed.connect(self._input_scheme_flip)

    def showEvent(self, event: QShowEvent) -> None:
        """#989: the first show of the tab runs the requirements report —
        the app reports what is missing, the GUI end of the parity (the CLI
        reports it in `tays setup`). Once per window: the fix path re-checks
        itself after it runs."""
        super().showEvent(event)
        if not self._input_checked:
            self._check_input()

    # ---- the typing-input report and guided fix (#989) ---------------------
    def _check_input(self) -> None:
        """The requirements report: the same rows `tays setup` prints, read
        off the UI thread (the probes shell out — the client check spawns
        ydotool). The report names the misses and their hints; the full
        list with its ticks is the CLI's audit surface."""
        if self._input_busy:
            return
        self._input_busy = True
        self._input_checked = True
        self.input_status.show()
        self.input_status.setText(self.tr("Checking typing input…"))
        result = _InputResult(self)
        result.done.connect(self._input_check_done)

        def work() -> None:
            try:
                checks = setup.runtime_checks()
                state = input_setup.detect()
            except Exception as e:  # a worker failure must surface, not vanish
                result.done.emit({"error": str(e)})
                return
            result.done.emit({"checks": checks, "gaps": input_setup.gaps(state)})

        QThreadPool.globalInstance().start(work)

    def _input_check_done(self, payload: dict) -> None:
        self._input_busy = False
        if "error" in payload:
            self.input_fix_btn.hide()
            self.input_status.setText(
                self.tr("Could not check the requirements: {detail}").format(
                    detail=payload["error"]
                )
            )
            return
        self._render_input_report(payload["checks"], payload["gaps"])

    def _render_input_report(self, checks: list, gaps: list) -> None:
        """The report, token-driven: one line per miss with its hint, or the
        completion line. The gaps gate the fix button — the fixer's own
        decision (:func:`input_setup.gaps`, custom sockets and all), never
        re-derived here (#803's rule)."""
        t = gui_wave.current_palette()
        self._input_payload = (checks, gaps)
        misses = [(name, hint) for name, ok, hint in checks if not ok]
        if not misses and gaps:
            # Defensive: the fixer's language when no report row missed.
            misses = [(gap, "") for gap in gaps]
        if not misses:
            self.input_status.setText(
                f'<span style="color: {t["ink"]}">✓ '
                + html.escape(self.tr("Typing input and requirements are complete."))
                + "</span>"
            )
            self.input_fix_btn.hide()
            return
        rows = []
        for name, hint in misses:
            rows.append(
                f'<span style="color: {t["danger"]}">✗ {html.escape(name)}</span>'
            )
            if hint:
                rows.append(
                    f'<span style="color: {t["muted"]}">'
                    f"&nbsp;&nbsp;&nbsp;&nbsp;{html.escape(hint)}</span>"
                )
        self.input_status.setText("<br>".join(rows))
        self.input_fix_btn.setVisible(bool(gaps))

    def _input_scheme_flip(self, _scheme: object) -> None:
        """The flip follow (#922): re-render the report from the new
        scheme's tokens — the stored payload, not a re-probe."""
        self.input_fix_log.setStyleSheet(
            f"color: {gui_wave.current_palette()['muted']};"
        )
        if self._input_payload is not None:
            checks, gaps = self._input_payload
            self._render_input_report(checks, gaps)

    def _fix_input_clicked(self) -> None:
        """The guided fix's first step: plan it off the UI thread (plan()
        reads the unit manager), then show the approval dialog — every
        command before anything runs. The decision is the user's; the
        applying is input_setup.apply_steps', the one implementation the
        CLI's consent path also goes through."""
        self.input_fix_btn.setEnabled(False)
        self.input_fix_log.show()
        self.input_fix_log.setText(self.tr("Planning the fix…"))
        result = _InputResult(self)
        result.done.connect(self._input_plan_done)

        def work() -> None:
            try:
                state = input_setup.detect()
                steps = input_setup.plan(state)
            except Exception as e:  # a worker failure must surface, not vanish
                result.done.emit({"error": str(e)})
                return
            result.done.emit({"steps": steps, "state": state})

        QThreadPool.globalInstance().start(work)

    def _input_plan_done(self, payload: dict) -> None:
        self.input_fix_btn.setEnabled(True)
        if "error" in payload:
            self.input_fix_log.setText(
                self.tr("Could not plan the fix: {detail}").format(
                    detail=payload["error"]
                )
            )
            return
        steps = payload["steps"]
        if not steps:
            # The stack changed since the check — refresh the report.
            self._check_input()
            return
        if not self._ask_input_fix(steps):
            # The CLI's decline wording, so both surfaces tell the same
            # story: nothing changed, the fallback carries dictation, the
            # commands above remain the manual remedy.
            self.input_fix_log.setText(
                self.tr(
                    "Left unchanged — nothing was installed or modified. "
                    "Dictation falls back to the clipboard; the commands "
                    "above are the manual remedy."
                )
            )
            return
        self._apply_input_fix(steps, payload["state"])

    def _ask_input_fix(self, steps: list) -> bool:
        """The approval dialog (#989): every planned step with its exact
        command before anything runs — the CLI's printed consent in the
        window's own language. Cancel is the safe half: declining leaves
        the system exactly as it was."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            self.tr("Fix the typing input stack"),
            input_fix_dialog_text(steps),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            self,
        )
        box.setButtonText(QMessageBox.StandardButton.Ok, self.tr("Fix input stack"))
        gui_wave.style_message_box(box)
        return box.exec() == QMessageBox.StandardButton.Ok

    def _apply_input_fix(self, steps: list, state: input_setup.InputState) -> None:
        """Apply the approved steps, start the daemon as the last resort,
        and let the report re-read itself — all off the UI thread. Status
        lines stream to the log as they happen; the CLI prints the same
        lines through the same :func:`input_setup.apply_steps`."""
        self.input_fix_btn.setEnabled(False)
        self.input_fix_log.setText(self.tr("Applying the fix:"))
        result = _InputResult(self)
        result.line.connect(self._input_line)
        result.done.connect(self._input_apply_done)

        def work() -> None:
            lines: list[str] = []

            def emit(line: str) -> None:
                clean = _ANSI_RE.sub("", line)
                lines.append(clean)
                result.line.emit(clean)

            try:
                ok = input_setup.apply_steps(steps, emit=emit)
                input_setup.start_daemon_last_resort(state)
                checks = setup.runtime_checks()
                gaps = input_setup.gaps(input_setup.detect())
            except Exception as e:  # a worker failure must surface, not vanish
                result.done.emit({"ok": False, "lines": lines, "error": str(e)})
                return
            result.done.emit({"ok": ok, "lines": lines, "checks": checks, "gaps": gaps})

        QThreadPool.globalInstance().start(work)

    def _input_line(self, line: str) -> None:
        current = self.input_fix_log.text()
        self.input_fix_log.setText(f"{current}\n{line}" if current else line)

    def _input_apply_done(self, payload: dict) -> None:
        self.input_fix_btn.setEnabled(True)
        if "error" in payload:
            self._input_line(
                self.tr("The fix hit an error: {detail}").format(
                    detail=payload["error"]
                )
            )
            return
        self._render_input_report(payload["checks"], payload["gaps"])

    def _submit_bug_report(self) -> None:
        """File a bug report from the GUI (#970): save the diagnostic bundle,
        copy it to the clipboard, and open the repo's bug form prefilled with
        the title and environment. The reporter then describes the problem in
        the form and pastes the diagnostics (already on the clipboard) into
        its diagnostics field before submitting. The work blocks on subprocess
        / clipboard / browser, so it runs on the QThreadPool and the result
        lands back through a signal: a widget is never touched from the worker
        thread (the python-desktop contract)."""
        self.bug_report_button.setEnabled(False)
        self.bug_report_status.show()
        self.bug_report_status.setText(self.tr("Packaging your diagnostics…"))
        result = _BugReportResult(self)
        result.done.connect(self._bug_report_done)

        def work() -> None:
            try:
                res = bug_report.submit_bundle()
            except Exception as e:  # a worker failure must surface, not vanish
                res = {
                    "route": "error",
                    "url": None,
                    "path": None,
                    "clipboard": False,
                    "browser_opened": False,
                    "detail": str(e),
                }
            result.done.emit(res)

        QThreadPool.globalInstance().start(work)

    def _bug_report_done(self, res: dict) -> None:
        """Render the submission result on the GUI thread — the worker only
        emits; it never touches a widget. The next-steps copy comes from
        :func:`bug_report.next_steps`, the same source the CLI prints, so the
        two surfaces cannot drift. #1036: the web route's finish steps wear
        the callout treatment — the paste step is the one thing the reporter
        must do by hand, and it cannot be lost in the page."""
        self.bug_report_button.setEnabled(True)
        if res["route"] == "web":
            if res["browser_opened"]:
                self.bug_report_status.setText(
                    self.tr(
                        "The bug report form is open, with your environment prefilled."
                    )
                    + "\n\n"
                    + bug_report.next_steps(res)
                )
                self._style_bug_report_status(callout=True)
            else:
                self.bug_report_status.setText(
                    self.tr(
                        "No browser opened — your diagnostics are saved at "
                        "{path}. Open this repository's bug report form on "
                        "GitHub manually to finish."
                    ).format(path=res["path"])
                )
                self._style_bug_report_status(callout=False)
        else:
            self.bug_report_status.setText(
                self.tr("Could not submit the bug report: {detail}").format(
                    detail=res["detail"]
                )
            )
            self._style_bug_report_status(callout=False)

    def _style_bug_report_status(self, *, callout: bool) -> None:
        """#1036: one door for the result's treatment — the callout is
        #990's one mechanism (tint, accent border, radius, padding), the
        other branches keep the muted register. The flag is the flip
        handler's memory: a plain result after a callout clears it."""
        self._bug_report_callout = callout
        if callout:
            gui_card.style_callout_label(self.bug_report_status)
            self._fit_bug_report_callout()
        else:
            self.bug_report_status.setStyleSheet(
                f"color: {gui_wave.current_palette()['muted']};"
            )

    def _fit_bug_report_callout(self) -> None:
        """The callout is a word-wrap QLabel, and its sizeHint is the
        wrapped text height WITHOUT the stylesheet's padding and border.
        When the page overflows the scroll viewport the layout hands the
        label exactly that sizeHint, so the multi-line finish steps clip
        at top and bottom — the bug report's callout was the first one
        tall enough to show it. Floor the label at the wrapped content
        height plus the callout frame so it can never clip."""
        lbl = self.bug_report_status
        if not lbl.text():
            return
        # The sizeHint is Qt's own wrap of the text at the label's width;
        # it omits only the stylesheet's padding and border, so floor the
        # label at the sizeHint plus the callout frame. No visibility
        # guard: sizeHint is valid while hidden, and a resize re-fits at
        # the real width — skipping the hidden moment would leave the
        # floor unset whenever the last resize landed before the label
        # was shown.
        lbl.setMinimumHeight(lbl.sizeHint().height() + gui_card.CALLOUT_FRAME_V)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # The callout's wrap depends on its width; a resize re-flows it.
        self._fit_bug_report_callout()

    def _style_pill_hint(self, _scheme: object = None) -> None:
        """#1208: the hint bakes the muted colour at construction; a scheme
        flip re-wears it through the one read so it never sits dark-on-dark
        on the dark face. A bound method, not a lambda (#922)."""
        self.pill_hint.setStyleSheet(f"color: {gui_wave.current_palette()['muted']};")

    def _bug_report_scheme_flip(self, _scheme) -> None:
        """#1036: the callout's treatment bakes the scheme's tokens — a
        flip re-derives it while the finish steps are up (the lifecycle's
        callout pass, #990's precedent). #1208: the plain muted register
        re-derives too, so a non-callout result never keeps its baked
        light colour on the dark face."""
        self._style_bug_report_status(callout=self._bug_report_callout)


class TypingPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        timing = QGroupBox(self.tr("Typing && pacing"))
        form = QFormLayout(timing)
        gui_spacing.space_group(timing)
        self.fields = {}
        for key, label in (
            ("type_ms", self.tr("Type speed (ms/key):")),
            ("commit_lag_s", self.tr("Commit lag (s):")),
            ("transcribe_every_s", self.tr("Transcribe every (s):")),
            ("silence_timeout_s", self.tr("Stop after silence (s - 0 = off):")),
        ):
            self.fields[key] = spin_box(key)
            form.addRow(label, self.fields[key])

        # Delivery (#468): the end-of-session behaviour. Wording describes
        # what happens, never a "review" surface — there is none (#471).
        # #1030: the group is named for the moment the user experiences
        # it, not the plumbing — moment, not mechanism.
        delivery = QGroupBox(self.tr("When dictation ends"))
        form = QFormLayout(delivery)
        gui_spacing.space_group(delivery)
        replace = QCheckBox(
            self.tr("Replace the typed text with the final version when dictation ends")
        )
        form.addRow(replace)
        self.fields["replace_at_end"] = replace
        # Copy-on-end (#920, #1030): the end-of-session clipboard copy,
        # on by default — the group is named for the moment (#1030).
        copy_end = QCheckBox(
            self.tr("Copy the final text to the clipboard when dictation ends")
        )
        form.addRow(copy_end)
        self.fields["copy_on_end"] = copy_end

        decode = QGroupBox(self.tr("Decode stability"))
        form = QFormLayout(decode)
        gui_spacing.space_group(decode)
        ngram = spin_box("no_repeat_ngram_size")
        context = QCheckBox(self.tr("Condition on previous text"))
        form.addRow(self.tr("No-repeat N-gram size (0 = off):"), ngram)
        form.addRow(context)
        self.fields.update(
            no_repeat_ngram_size=ngram, condition_on_previous_text=context
        )
        # Scope declarations for the window's grey-out registry (#752):
        # these two decode-stability knobs are whisper-only (faster-whisper
        # decode options), declared here so config.ENGINE_SCOPE stays the
        # single source of which engine honours which control.
        self.scope_widgets = (
            ("no_repeat_ngram_size", ngram),
            ("condition_on_previous_text", context),
        )

        layout = QVBoxLayout(self)
        gui_spacing.space_margins(layout)
        gui_spacing.space_groups(layout)
        layout.addWidget(timing)
        layout.addWidget(delivery)
        layout.addWidget(decode)
        layout.addStretch(1)


class _EntryLabel(QLabel):
    """A history row's text clamped to at most ``MAX_LINES`` wrapped lines,
    the overflow ellipsised away (#683). The full entry lives on in
    :meth:`full_text` — the row's hover help shows it — so the clamp hides
    nothing the Help panel cannot reach. The clamp follows the label's
    width: a resize re-elides (coalesced per burst, #702), so a widened
    window shows more text instead of a stale ellipsis."""

    MAX_LINES = 2

    def __init__(self, text: str = "", parent=None):
        self._full = text
        self._clamped_width = -1
        super().__init__(parent)
        self.setWordWrap(True)
        # #702: one zero-interval single-shot timer coalesces the resize
        # burst into a single clamp at the settled width — see
        # resizeEvent for the storm it replaces.
        self._clamp_timer = QTimer(self)
        self._clamp_timer.setSingleShot(True)
        self._clamp_timer.timeout.connect(self._apply)
        self._apply()

    def full_text(self) -> str:
        """The entry exactly as it was set — never the clamped copy."""
        return self._full

    def setText(self, text: str) -> None:
        self._full = text
        # New text at any width needs the clamp again, even at a width
        # already applied for the previous text.
        self._clamped_width = -1
        self._apply()

    def _apply(self) -> None:
        width = self.width()
        # Before the first layout the width is meaningless; show the full
        # text until a real width arrives via resizeEvent.
        if width <= 1:
            super().setText(self._full)
            return
        # #702: a height-only change (the clamp settling, a sibling row's
        # height shifting) re-fires resizeEvent at the width already
        # applied — the text is correct for it, so skip the re-measure.
        if width == self._clamped_width:
            return
        self._clamped_width = width
        super().setText(self._clamp(self._full, width))

    def _clamp(self, text: str, width: int) -> str:
        """Greedily wrap ``text`` into at most MAX_LINES lines at ``width``;
        the final line is ellipsised when the entry overflows."""
        metrics = self.fontMetrics()
        lines: list[str] = []
        line = ""
        for word in text.split():
            candidate = word if not line else f"{line} {word}"
            if (
                metrics.horizontalAdvance(candidate) <= width
                or len(lines) + 1 == self.MAX_LINES
            ):
                line = candidate
            else:
                if line:
                    lines.append(line)
                line = word
        if metrics.horizontalAdvance(line) > width:
            line = metrics.elidedText(line, Qt.TextElideMode.ElideRight, width)
        lines.append(line)
        return "\n".join(lines)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # #702: coalesce the burst. Clamping synchronously here made every
        # resize change the label's sizeHint, which relayouts, which
        # resizes — one 100-row rebuild measured 7324 resize events and
        # 475k font-metric calls (3.8s). A zero-interval single-shot
        # timer lets the burst settle and clamps once at the settled
        # width; _apply's width guard skips height-only resizes.
        self._clamp_timer.start()


class HistoryPage(QWidget):
    """The transcript history (#409): the toggle, the retention
    choice and the entry list with its delete controls. The two fields are
    configuration and go through Save like every other page; the entry list
    is a live view of the local store, so its buttons act immediately.
    Entries are text only — never audio, never which app received them."""

    #: Entries per page (#742): a very large store stays navigable a page
    #: at a time; the store itself is uncapped and the search box searches
    #: all of it, pages aside.
    PAGE_SIZE = 50

    #: (heading, help text) per hovered row (#683): the entry's full text
    #: and its stamp. The host wires this into its help stream, so the row
    #: hover reads in the Help panel like every other field.
    entry_help = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fields = {
            "transcript_history": QCheckBox(
                self.tr("Keep a history of dictated text on this computer")
            ),
            "history_retention": QComboBox(),
        }
        retention = self.fields["history_retention"]
        retention.addItem(self.tr("Keep everything"), "off")
        retention.addItem(self.tr("For 7 days"), "7d")
        retention.addItem(self.tr("For 30 days"), "30d")

        controls = QGroupBox(self.tr("History"))
        form = QFormLayout(controls)
        gui_spacing.space_group(controls)
        form.addRow(self.fields["transcript_history"])
        form.addRow(self.tr("Automatically delete entries older than:"), retention)

        self.entries_box = QGroupBox(self.tr("Saved entries"))
        ev = QVBoxLayout(self.entries_box)
        gui_spacing.space_group(self.entries_box)
        # The store is the user's plain-text file as much as the app's:
        # the page says where it lives.
        self.location_label = QLabel("")
        self.location_label.setWordWrap(True)
        ev.addWidget(self.location_label)
        self.count_label = QLabel("")
        self.count_label.setWordWrap(True)
        ev.addWidget(self.count_label)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(self.tr("Filter entries…"))
        self.filter_edit.textChanged.connect(self.refresh)
        ev.addWidget(self.filter_edit)
        # #742: the paging controls — ‹ / › step through the pages of the
        # (newest-first) list; the search box above searches the whole
        # store, pages aside.
        self.page_row = QHBoxLayout()
        self.page_row.addStretch(1)
        self.prev_page_btn = QToolButton()
        self.prev_page_btn.setText("‹")
        self.prev_page_btn.setAccessibleName(self.tr("Previous page"))
        self.prev_page_btn.setToolTip(self.tr("Previous page"))
        self.prev_page_btn.clicked.connect(self._prev_page)
        self.page_row.addWidget(self.prev_page_btn)
        self.page_label = QLabel("")
        self.page_row.addWidget(self.page_label)
        self.next_page_btn = QToolButton()
        self.next_page_btn.setText("›")
        self.next_page_btn.setAccessibleName(self.tr("Next page"))
        self.next_page_btn.setToolTip(self.tr("Next page"))
        self.next_page_btn.clicked.connect(self._next_page)
        self.page_row.addWidget(self.next_page_btn)
        ev.addLayout(self.page_row)
        self._list_area = QVBoxLayout()
        ev.addLayout(self._list_area)
        self.empty_label = QLabel("")
        self.empty_label.setWordWrap(True)
        ev.addWidget(self.empty_label)
        all_row = QHBoxLayout()
        all_row.addStretch(1)
        # #678: the map's own window, opened from here — a read-only
        # projection of the same store, never a second one.
        self.map_button = QToolButton()
        self.map_button.setText(self.tr("Map…"))
        self.map_button.setToolTip(
            self.tr("Show the topics you talk about most, as a map (read-only)")
        )
        self.map_button.clicked.connect(self._open_map)
        all_row.addWidget(self.map_button)
        self.delete_all_btn = QToolButton()
        self.delete_all_btn.setText(self.tr("Delete all entries"))
        self.delete_all_btn.clicked.connect(self._delete_all)
        all_row.addWidget(self.delete_all_btn)
        # #992: the page's two raised text controls wear the designed
        # register (QToolButtons included — the register's selector
        # follows the widget family). The per-row ◇/✕ glyph controls and
        # the pager ‹ › stay the flat inline form #683/#702 designed —
        # they are row glyphs, not raised actions.
        gui_card.style_plain_button(self.map_button)
        gui_card.style_plain_button(self.delete_all_btn)
        ev.addLayout(all_row)

        layout = QVBoxLayout(self)
        gui_spacing.space_margins(layout)
        gui_spacing.space_groups(layout)
        layout.addWidget(controls)
        layout.addWidget(self.entries_box)
        layout.addStretch(1)

        # The map window (#678), built on first open and kept for the
        # page's lifetime — one window, never stacked.
        self.map_window = None
        # Rebuilt on every refresh(): the listed rows, their date and
        # content labels, their buttons, the separator lines between them
        # (#683) and each row's hover help.
        self._page = 0  # the page currently shown (#742)
        self._last_query: str | None = None  # a new search restarts paging
        self._listed: list[str] = []
        self.date_labels: list[QLabel] = []
        self.row_labels: list[_EntryLabel] = []
        self.copy_buttons: list[QToolButton] = []
        self.delete_buttons: list[QToolButton] = []
        self._separators: list[QFrame] = []
        self._row_tips: dict[QLabel, str] = {}
        # The icon controls and the rules between rows are scheme-styled
        # like every other surface; a scheme flip while the page is up
        # restyles them live.
        gui_wave.scheme_changed.connect(self._on_scheme_changed)

    def _on_scheme_changed(self, _scheme: object) -> None:
        """The bridge carries the new scheme: restyle the rows' controls
        live. A bound method, not a lambda — the closure would hold the
        page alive for the app's lifetime (#922)."""
        self._style_rows()

    def showEvent(self, event) -> None:
        # The tab is a live view of the store: re-read when it becomes
        # visible (a dictation may have landed while another tab was up).
        # No timer — showing the tab is the event, like every other
        # surface that reads the engine's state files.
        super().showEvent(event)
        self.refresh()

    # ---- the list (a live view of the store, not configuration) -------------

    def _date_word(self, ts: float) -> str:
        """#702: the date column's word for an entry's stamp — Today or
        Yesterday for the current and previous day, with the clock time
        beside the day word, the ISO date otherwise. Calendar-day
        arithmetic, so the words hold across the day boundary whatever
        the clock does."""
        dt = datetime.fromtimestamp(ts)
        today = date.today()
        if dt.date() == today:
            return self.tr("Today") + " " + dt.strftime("%H:%M")
        if dt.date() == today - timedelta(days=1):
            return self.tr("Yesterday") + " " + dt.strftime("%H:%M")
        return dt.date().isoformat()

    def refresh(self) -> None:
        """Rebuild the list from the store. Purge-on-access applies the
        SAVED retention (the config file — not the unsaved combo), so what
        the user sees is what the policy keeps."""
        self.location_label.setText(
            self.tr("Stored in: {p}").format(p=str(history.store_path()))
        )
        retention = str(load_config().get("history_retention", "off"))
        entries = history.entries(retention)
        while self._list_area.count():
            item = self._list_area.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._listed = []
        self.date_labels = []
        self.row_labels = []
        self.copy_buttons = []
        self.delete_buttons = []
        self._separators = []
        self._row_tips = {}
        query = self.filter_edit.text().strip().casefold()
        # (store index, entry): delete works on the store's own numbering,
        # however the filter sliced the view. #683/#734: sorted newest
        # first explicitly — the store is the user's plain-text file, so
        # the view must not lean on the file's own (append) order.
        numbered = sorted(
            enumerate(entries), key=lambda pair: pair[1]["ts"], reverse=True
        )
        if query:
            numbered = [
                pair for pair in numbered if query in pair[1]["text"].casefold()
            ]
        # #742: page the (newest-first, filtered) view a page at a time;
        # a new search restarts at the first page, and a delete clamps the
        # page back into range.
        matches = len(numbered)
        pages = (matches + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        if query != self._last_query:
            self._page = 0
            self._last_query = query
        self._page = max(0, min(self._page, pages - 1))
        start = self._page * self.PAGE_SIZE
        shown = numbered[start : start + self.PAGE_SIZE]
        # The controls appear only once there is more than one page — a
        # single-page list does not need a ‹ 1 of 1 ›.
        multi = pages > 1
        self.prev_page_btn.setVisible(multi)
        self.prev_page_btn.setEnabled(self._page > 0)
        self.next_page_btn.setVisible(multi)
        self.next_page_btn.setEnabled(self._page < pages - 1)
        self.page_label.setText(
            self.tr("Page {page} of {pages}").format(page=self._page + 1, pages=pages)
            if multi
            else ""
        )
        self.page_label.setVisible(multi)
        # #702: the date column's width — the wider of the two day words
        # and an ISO date, measured once per rebuild so the columns line
        # up without a font-metric call per row.
        fm = self.fontMetrics()
        date_width = (
            max(
                fm.horizontalAdvance(self.tr("Yesterday") + " 00:00"),
                fm.horizontalAdvance(self.tr("Today") + " 00:00"),
                fm.horizontalAdvance("0000-00-00"),
            )
            + 8
        )
        for position, (index, entry) in enumerate(shown):
            if position:
                # A hairline rule between rows (#683) — the scheme's
                # stroke token, restyled on a scheme flip like the icons.
                sep = QFrame(self.entries_box)
                sep.setFixedHeight(1)
                self._list_area.addWidget(sep)
                self._separators.append(sep)
            row = QWidget(self.entries_box)
            rv = QHBoxLayout(row)
            # A little padding around each row (#683): the rule alone left
            # the text touching the line above and below.
            rv.setContentsMargins(4, 4, 4, 4)
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(entry["ts"]))
            # #702/#734: three columns — #1060's review pass put the day's
            # word first (the maintainer reads the date as the leading
            # column), then the contents, then the two icon controls. The
            # stamp (date and time) stays whole on the hover help below,
            # so the column loses no information.
            date_label = QLabel(self._date_word(entry["ts"]))
            date_label.setFixedWidth(date_width)
            date_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            rv.addWidget(date_label)
            label = _EntryLabel(entry["text"])
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            # #683: hovering the row streams that entry's full text and
            # stamp to the Help panel — the clamp hides nothing.
            label.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            label.installEventFilter(self)
            rv.addWidget(label, 1)
            # #677: icon controls — the copy diamond and the delete ✕ —
            # carrying the words the text buttons showed as accessible
            # names and tooltips; the scheme styles them (below).
            copy_button = QToolButton(row)
            copy_button.setText("◇")
            copy_button.setAccessibleName(self.tr("Copy"))
            copy_button.setToolTip(self.tr("Copy"))
            copy_button.clicked.connect(
                lambda _=False, text=entry["text"]: self._copy(text)
            )
            rv.addWidget(copy_button)
            button = QToolButton(row)
            button.setText("✕")
            button.setAccessibleName(self.tr("Delete"))
            button.setToolTip(self.tr("Delete"))
            button.clicked.connect(lambda _=False, i=index: self._delete_at(i))
            rv.addWidget(button)
            self._list_area.addWidget(row)
            self._listed.append(entry["text"])
            self.date_labels.append(date_label)
            self.row_labels.append(label)
            self.copy_buttons.append(copy_button)
            self.delete_buttons.append(button)
            self._row_tips[label] = f"{stamp} — {entry['text']}"
        total = len(entries)
        # Nothing to delete, nothing to press: the bulk control follows
        # the store, not the filter (it always acts on every entry).
        self.delete_all_btn.setEnabled(total > 0)
        self._style_rows()
        if total == 0:
            self.empty_label.setText(
                self.tr(
                    "No entries yet — dictations appear here once the "
                    "history is on and you dictate."
                )
            )
            self.empty_label.setVisible(True)
            self.count_label.setText("")
        else:
            self.empty_label.setVisible(False)
            # #742: the count names the page too once there is more than
            # one, so the list never silently hides entries.
            page_note = (
                self.tr(" Page {page} of {pages}.").format(
                    page=self._page + 1, pages=pages
                )
                if pages > 1
                else ""
            )
            if query:
                self.count_label.setText(
                    self.tr("{shown} of {total} saved match the filter.").format(
                        shown=matches, total=total
                    )
                    + page_note
                )
            else:
                self.count_label.setText(
                    self.tr("{total} saved, newest first.").format(total=total)
                    + page_note
                )
        # #678: an open map window is the same live view as the list —
        # the page's refresh keeps it honest too.
        if self.map_window is not None and self.map_window.isVisible():
            self.map_window.refresh()

    def entry_texts(self) -> list[str]:
        """The texts of the entries currently listed, newest first."""
        return list(self._listed)

    def _style_rows(self) -> None:
        """#677: the row icons follow the scheme — copy is the accent
        diamond, delete the danger ✕. #683: the rules between rows take
        the scheme's stroke token, so a flip restyles them too. #702: the
        date column rides the muted token — the day is secondary to the
        entry's words."""
        t = gui_wave.current_palette()
        for button in self.copy_buttons:
            button.setStyleSheet(f"color: {t['accent']}; font-size: 11pt;")
        for button in self.delete_buttons:
            button.setStyleSheet(f"color: {t['danger']}; font-size: 11pt;")
        for sep in self._separators:
            sep.setStyleSheet(f"background-color: {t['stroke']};")
        for date_label in self.date_labels:
            date_label.setStyleSheet(f"color: {t['muted']};")

    def eventFilter(self, obj, ev) -> bool:
        """#683: hovering a row streams that entry's full text and stamp
        to the Help panel. The row labels are the page's own widgets, so
        the page answers their hover; the host wires ``entry_help`` into
        its help stream like every other field."""
        if ev.type() == QEvent.Type.Enter:
            tip = self._row_tips.get(obj)
            if tip:
                self.entry_help.emit(self.tr("History entry"), tip)
        return super().eventFilter(obj, ev)

    def _copy(self, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)

    def _prev_page(self) -> None:
        self._page -= 1
        self.refresh()

    def _next_page(self) -> None:
        self._page += 1
        self.refresh()

    def _delete_at(self, index: int) -> None:
        try:
            history.delete_at(index)
        except OSError:
            pass  # the refresh shows the truth either way
        self.refresh()

    def _delete_all(self) -> None:
        try:
            history.delete_all()
        except OSError as exc:
            self.count_label.setText(self.tr("Could not delete: {e}").format(e=exc))
            return
        self.refresh()

    def _open_map(self) -> None:
        """#678: the map's own window, built on first open. Showing it is
        the event — the window's showEvent reads the store; a click while
        it is already up refreshes it and raises it."""
        win = self.map_window
        if win is None:
            win = self.map_window = gui_history_map.HistoryMapWindow(self)
        elif win.isVisible():
            win.refresh()
        win.show()
        win.raise_()
