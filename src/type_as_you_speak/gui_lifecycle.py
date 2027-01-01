# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window's lifecycle controller (issue #701: composition,
replacing the #545 mixin).

The window HOLDS a :class:`SettingsLifecycleController` instead of
inheriting one. The controller captures every widget reference it drives
at construction — a widget renamed away in a page builder fails the
window build loudly instead of silently breaking a lifecycle method at
some later tick — owns the download/install state it drives, and reaches
back into the window only through the small host interface: ``_say``
(status-line messages, resolved at call time so tests can patch it on
the window) and the shared registries (``_fields``, ``_lang_values``,
``_scope_widgets``), which stay the window's objects.

The window keeps its historical surface: every name in ``HOST_FACING``
is installed on ``SettingsWindow`` as a class-level delegate routing to
the controller at call time (gui_settings installs them after the class
body), so the signal connections built during page construction, the
shared StatusPanel (through the window's public ``status_line`` /
``tays`` host methods, which route here — #803) and the tests' direct
calls all keep working unchanged.
"""

import importlib
import os
import shlex
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QThreadPool, QObject, Signal

from . import (
    devices,
    gui_card,
    gui_data,
    gui_system,
    gui_wave,
    privacy,
    session_log,
    system,
    toolchain,
)
from .config import (
    DEFAULTS,
    ENGINE_SCOPE,
    commit_lag_floor_for,
    load_config,
    user_set_keys,
)
from .gui_download import OUTCOMES, CleanupModelDownload, ToolchainProbe


class _DevicesResult(QObject):
    ready = Signal(object)


class SettingsLifecycleController(QObject):
    """Everything the settings window's lifecycle does that is not page
    construction: the model accessors, the download/install/cleanup
    lifecycles, the status-line builders, the input-device picker and the
    value/widget mapping.

    Construction takes the window (the host) and nothing else: every
    widget reference is captured here, every piece of state is owned
    here, and the host is reached only for ``_say`` and the shared
    registries. A widget the controller needs but the host does not have
    raises AttributeError right here — at window construction — rather
    than as a mystery at the first click that needed it.
    """

    # The window's historical lifecycle surface: gui_settings installs
    # each name as a class-level delegate onto SettingsWindow, routing
    # to this controller at call time. The tuple is the contract — the
    # guard test in tests/gui asserts every name stays callable on a
    # constructed window.
    HOST_FACING = (
        "_selected_model",
        "_selected_lang",
        "_granite_selected",
        "_parakeet_selected",
        "_cohere_selected",
        "_torch_engine_selected",
        "_slider_moved",
        "_cohere_slider_moved",
        "_refresh_model_label",
        "_model_summary",
        "_rebuild_lang_combo",
        "_model_lang_sync",
        "_update_download_btn",
        "_download_phase",
        "_update_model_status",
        "_download_finished",
        "_tools_missing",
        "_gpu_tools_gap",
        "_update_install_btn",
        "_probe_phase",
        "_probe_finished",
        "_install_phase",
        "_install_finished",
        "_tays",
        "_status_line",
        "_update_cleanup_btn",
        "_refresh_cleanup_status",
        "_update_cleanup_output",
        "_cleanup_download_clicked",
        "_cleanup_download_phase",
        "_cleanup_download_finished",
        "_device_value",
        "_set_device",
        "_load_input_devices",
        "_input_devices_ready",
        "_engine_value",
        "_set_engine",
        "_apply_engine_state",
        "journey_note_user_choice",
        "_selected_download",
        "_model_cached",
    )

    def __init__(self, host) -> None:
        super().__init__(host)
        self._host = host
        # Every widget the lifecycle drives, captured once at
        # construction. The pages build each widget exactly once and
        # never reassign it (the Mirror contract in gui_settings_pages),
        # so the captured references stay valid for the window's life.
        self.model_slider = host.model_slider
        self.lang_combo = host.lang_combo
        self.model_label = host.model_label
        self.model_status = host.model_status
        self.dl_btn = host.dl_btn
        self.verify_btn = host.verify_btn
        self.install_label = host.install_label
        self.install_btn = host.install_btn
        self.install_progress = host.install_progress
        self.install_status = host.install_status
        self.cleanup_dl_btn = host.cleanup_dl_btn
        self.cleanup_model_cb = host.cleanup_model_cb
        self.cleanup_model_status = host.cleanup_model_status
        self.cleanup_output = host.cleanup_output
        self.cohere_slider = host.cohere_slider
        self.granite_size_label = host.granite_size_label
        self.parakeet_size_label = host.parakeet_size_label
        self.input_combo = host.input_combo
        self._eng_btns = host._eng_btns
        self._dev_btns = host._dev_btns
        # The window's registries, shared not copied: the window's
        # reload/save and the monitor keep finding the same widgets
        # under the window's names.
        self._fields = host._fields
        self._lang_values = host._lang_values
        self._scope_widgets = host._scope_widgets
        # Own state: the in-flight jobs (the window forwards its
        # historical job names _download/_install/_cleanup_download to
        # these via properties), the repair/target bookkeeping, the
        # custom-model note, the rolling output tails and the device
        # carrier.
        self.model_custom: str | None = None
        self._download = None
        self._install = None
        self._cleanup_download = None
        self._probe = None
        # #909's toolchain proof: the verdict for the Device in _proof_key,
        # and the gap text already shown — a stale verdict (another Device)
        # or a pip failure's manual command is never overwritten by the
        # wrong one.
        self._proof = None
        self._proof_key: str | None = None
        self._proof_text = ""
        self._repair_model: tuple[str, str] | None = None
        self._download_target: tuple[str, str] | None = None
        # #1083 QA walk: a run over an already-cached model (Verify's
        # standing re-check, no repair) downloads nothing — its success
        # reports "verified", never "downloaded". Set at the click,
        # consumed at the finish.
        self._verify_only = False
        self._granite_repo: str | None = None
        self._parakeet_repo: str | None = None
        self._cohere_repo: str | None = None
        self._model_lines: list[str] = []
        self._install_lines: list[str] = []
        self._cleanup_lines: list[str] = []
        self._devices_result = None
        # The last finished listing's source names — the input row's
        # value-vs-listing check judges against these (#1080); None until
        # a listing lands (its probe failing judges nothing).
        self._input_sources: list[str] | None = None
        # #990's first-run journey: the callout slots (the page hosts
        # them, the controller drives them — it owns the guidance rule's
        # data) and the journey state itself: active from the first
        # guidance fire until the ✕ dismissal, the step counting what
        # the user has done (1 get the model, 2 press Start, 3 bind a
        # shortcut). No new persistence — this is the window's session.
        self.callout_download = host.callout_download
        self.callout_install = host.callout_install
        self._journey_active = False
        self._journey_step = 0
        # #1083 QA walk: which advance earned Step 2 — a download or a
        # verify-only re-check — so the row's re-derivations (a scheme
        # flip, a notch move at Step 2) wear the right completion wording.
        self._journey_advance_verified = False
        # #1083 QA walk #2: the completion claim is scoped to the model it
        # was earned on — (engine, name) of the selection that validated at
        # Step 2. The row (and the status line's echo) never claim a model
        # the user did not validate: an engine switch or a re-blocked pick
        # stands the claim down instead of carrying it. None until earned.
        self._journey_validated_model = None
        # The journey's own status-line message (#1083 QA walk #2: the bar
        # must follow the choices too). Empty when the journey has no claim
        # to echo; a reconcile that retires the claim clears the line with it.
        self._journey_status_msg = ""
        # The model-family note the language combo last raised (#1076 family,
        # #1083 QA walk #2). Tracked so a language change that no longer
        # needs the note stands it down instead of leaving it stale.
        self._lang_twin_note = ""
        # #1028: the flag distinguishes a programmatic engine set
        # (_set_engine — the first construction and every reload) from a
        # user's radio choice; the journey's begin listens to the choice
        # only, never to the set.
        self._applying_engine = False
        # The callout's treatment bakes the scheme's tokens (#990): a
        # flip re-derives it through the row's one refresh. A bound
        # method, not a lambda — the #922 contract (the closure would
        # outlive the window and the bridge would hold it forever).
        gui_wave.scheme_changed.connect(self._callout_scheme_flip)
        # The picker's own edits re-run the listing check (#1080): a real
        # pick of a source stands the row down, a typed unlisted name
        # raises it. Bound method, per the same #922 contract.
        self.input_combo.currentTextChanged.connect(self._note_input_device_listing)

    def _callout_scheme_flip(self, _scheme: object) -> None:
        """The scheme flip's callout pass: re-derive the row (tokens,
        language, visibility) — the same one refresh every transition
        uses — and re-derive the error ink's token (#1083 QA walk: the
        labels that remember an error state wear the new scheme's danger).
        Bound method, per the #922 contract."""
        self.refresh_callouts()
        for label in (self.model_label, self.model_status, self.install_status):
            if label.property(gui_card.ERROR_INK_PROPERTY):
                gui_card.style_error_label(label, True)
        # The off-slider note's callout treatment bakes the scheme's
        # tokens too (#1079): the flip re-derives it while the note shows.
        if self._custom_model_name() is not None:
            gui_card.style_callout_label(self.model_label)

    # ---- model accessors: what the current selection means -------------------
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

    def _cohere_selected(self) -> str:
        """The cohere twin of _granite_selected (#690) — but the picker is
        a slider, so the notch's position names the weight; a saved full
        repo id overrides it, the granite/parakeet stance."""
        if self._cohere_repo:
            return self._cohere_repo
        names = list(gui_data._cohere_sizes())
        if not names:
            return ""
        return names[min(self.cohere_slider.value(), len(names) - 1)]

    def _torch_engine_selected(self) -> str | None:
        """The selected model name under a torch-chain engine (granite,
        parakeet, #288, or cohere, #690), else None — whisper picks from
        the slider."""
        engine = self._engine_value()
        if engine == "granite":
            return self._granite_selected()
        if engine == "parakeet":
            return self._parakeet_selected()
        if engine == "cohere":
            return self._cohere_selected()
        return None

    def _slider_moved(self, _value: int) -> None:
        """A notch was picked: it is one of the standard models again."""
        self.model_custom = None
        self._refresh_model_label()
        self._update_download_btn()
        self._note_user_choice()

    def _cohere_slider_moved(self, _value: int) -> None:
        """A cohere notch was picked: it is one of the standard weights
        again (the _slider_moved twin, #690)."""
        self._cohere_repo = None
        self._refresh_model_label()
        self._update_download_btn()
        self._note_user_choice()

    def _note_user_choice(self) -> None:
        """A model notch moved under the user's hand — the model row is a
        choice surface exactly like the engine radios (#1080's walk found
        the journey row frozen on the stale choice: the slider's own hook
        used to refresh the label and the button but never the callout
        row). The row follows the selection through the one refresh, and
        a blocked pick begins the journey when none is active. A reload's
        programmatic set is no choice (#1029's guard — the restore pass
        raises it, and the slider's valueChanged fires under it)."""
        if self._host._applying_config:
            return
        self.refresh_callouts()
        self.journey_note_user_choice()

    def _inflight_model_text(self) -> str:
        """The model label's in-flight text — ONE implementation for the
        click and the running refresh: a verify-only run verifies, a
        download run downloads-and-validates. The text claims no download
        that is not happening (#1083 QA walk, the #1085 ruling — the
        flash a Verify click produces is the user's first information)."""
        if self._verify_only:
            return self.tr("Verifying model files…")
        return self.tr("Downloading and validating model…")

    def _refresh_model_label(self) -> None:
        """The line under the model picker: the model for the current
        selection (engine-aware, issue #274 step 5) plus its download
        state."""
        # The refresh overwrites the label's text — a failure's error ink
        # (#1083 QA walk) goes with it.
        gui_card.style_error_label(self.model_label, False)
        if self._download is not None and self._download.running:
            self.model_label.setText(self._inflight_model_text())
            return
        custom = self._custom_model_name()
        if custom is not None:
            self._set_off_slider_note(custom)
            return
        engine = self._engine_value()
        if engine in ("granite", "parakeet", "cohere"):
            name = self._torch_engine_selected()
            if engine == "granite":
                from . import granite_asr

                base = granite_asr.model_label({"granite_model": name})
                size = gui_data._granite_size(name)
                cached = gui_system._granite_available(name)
            elif engine == "parakeet":
                from . import parakeet_asr

                base = parakeet_asr.model_label({"parakeet_model": name})
                size = gui_data._parakeet_size(name)
                cached = gui_system._parakeet_available(name)
            else:
                from . import cohere_asr

                base = cohere_asr.model_label({"cohere_model": name})
                size = gui_data._cohere_size(name)
                cached = gui_system._cohere_available(name)
            sibling = None if cached else self._cached_sibling(name)
            self.model_label.setText(self._model_summary(base, size, cached, sibling))
            return
        name = gui_data._model_name_at(self.model_slider.value(), self._selected_lang())
        self.model_label.setText(
            self._model_summary(
                name, gui_data._model_size(name), gui_system._model_available(name)
            )
        )

    def _custom_model_name(self) -> str | None:
        """The off-slider custom model value in force (#690), if any: a
        Cohere repo id or the whisper slider's custom notch. One
        declaration the label refresh and the scheme flip ride (#1079),
        so the note and its treatment cannot disagree."""
        if self._engine_value() == "cohere" and self._cohere_repo is not None:
            return self._cohere_repo
        if self.model_custom is not None:
            return self.model_custom
        return None

    def _set_off_slider_note(self, name: str) -> None:
        """The row's guidance for an off-slider custom value (#690):
        informational, never alarm — custom names are legitimate — but it
        wears the callout family's treatment, so the row's guidance is
        consistent with the other callout rows (#1079), and it names what
        Download does with the name, so a typo's consequence is visible
        before the failed download (#1079)."""
        gui_card.style_callout_label(self.model_label)
        self.model_label.setText(
            self.tr(
                "Currently set to '{m}' (not on this slider - moving the slider "
                "switches to the standard models). Download uses this name "
                "as-is."
            ).format(m=name)
        )

    def _model_summary(
        self, name: str, size: str, cached: bool, sibling: str | None = None
    ) -> str:
        """The line under the model picker, compact: name · size · state.
        The Download button right above already says what pressing it
        does, so the state stops spelling it out (user walk, 2026-12-27).
        When the selected size is not cached but another size of the same
        engine is, the state names it so a size change cannot read as a
        lost model (#1164)."""
        parts = [name]
        if size:
            parts.append(size)
        state = self.tr("cached locally ✓") if cached else self.tr("not downloaded")
        if not cached and sibling:
            state += " — " + self.tr("{sibling} is cached").format(sibling=sibling)
        parts.append(state)
        return " · ".join(parts)

    def _rebuild_lang_combo(self, engine: str) -> None:
        """Swap the language row's items to the engine's matrix and select
        that engine's stored value. Signals stay blocked: a rebuild is a
        view swap, not a user edit, and _model_lang_sync must not read it
        as one (that would store the whisper display under the active
        engine before the view changes)."""
        if engine == "whisper":
            entries = gui_data.lang_entries()
        elif engine == "cohere":
            from . import cohere_asr

            entries = gui_data.lang_entries(cohere_asr.COHERE_LANGUAGES)
        else:
            # granite/parakeet accept no language hint (verified against
            # transformers' processors): auto-detect is the whole matrix.
            entries = gui_data.lang_entries(frozenset())
        combo = self.lang_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(
            [gui_data.lang_item(c, native, flag) for c, native, flag in entries]
        )
        codes = [c for c, _native, _flag in entries]
        want = self._lang_values.get(engine, "auto")
        combo.setCurrentIndex(codes.index(want) if want in codes else 0)
        combo.blockSignals(False)
        self._note_lang_membership()

    def _note_lang_membership(self) -> None:
        """The language row's value-vs-matrix check — the row is the
        ACTIVE engine's view and the combo's items are that engine's
        matrix, so a stored value outside them is the combo family's
        unknown-value problem (#1080): the rebuild's silent fallback to
        auto-detect is exactly what the callout surfaces, and the per-engine
        storage keeps one engine's value from being judged by another's
        matrix. One implementation for the rebuild (a load, an engine
        switch) and the user's own edit; the raiser is the late-feed
        channel, the renderer stays the window's single home."""
        engine = self._engine_value()
        want = self._lang_values.get(engine, "auto")
        combo = self.lang_combo
        codes = [gui_data._lang_code(combo.itemText(i)) for i in range(combo.count())]
        if want in codes:
            self._host._set_runtime_problem("language", None)
            return
        # The value's home config key: whisper's is `language`, cohere's
        # `cohere_language` — the callout names the row and the line the
        # value was read from.
        owner_key = "cohere_language" if engine == "cohere" else "language"
        self._host._set_runtime_problem(
            "language",
            gui_data._value_problem(
                "language",
                want,
                "unknown-value",
                self.tr("the valid values are {v}").format(v=", ".join(codes)),
                line_key=owner_key,
            ),
        )

    def _model_lang_sync(self) -> None:
        """The combo changed: store the value under the ACTIVE engine when
        it owns the row (the row is a per-engine view — whisper's is config
        `language`, cohere's `cohere_language`), then, for whisper only, say
        which model family the current notch now stands for. The language
        combo is a selection surface (#1083 QA walk #2, #1076 family): the
        journey re-derives through the same hook the engine radios and the
        slider use, so a pick whose twin is not cached raises the callout
        beside the control instead of dropping the guidance to the status
        bar alone."""
        lang = self._selected_lang()
        engine = self._engine_value()
        # #1161: only the engines that own the row store the combo's text.
        # The widget pass writes the config's `language` into the combo
        # under whichever engine is active; under the torch-chain engines
        # that value is not their knob (the registry says so), so storing
        # it would judge an inert value against their auto-only matrix and
        # raise a callout the disabled combo cannot fix. The registry
        # decides the store and the grey-out alike, so a problem only ever
        # rises on a live control.
        if engine in ENGINE_SCOPE["language"]:
            self._lang_values[engine] = lang
        # The user's own pick re-runs the membership check (#1080): a code
        # in the matrix stands the row down, a typed name outside it
        # raises it. A reload's widget pass is no choice — its set runs
        # under the restore guard, and the rebuild re-checks after the
        # view swap anyway.
        if not self._host._applying_config:
            self._note_lang_membership()
            # The journey follows the language pick like every other
            # selection surface: a blocked pick begins it, an active one
            # re-derives (#1028's rule, #1083 QA walk #2).
            self.journey_note_user_choice()
        self._refresh_lang_twin_note()
        if engine != "whisper":
            # Under a torch-chain engine nothing else moves: the model
            # family and the download target do not depend on the language
            # (granite/parakeet detect; cohere's picker is size-only).
            return
        self._refresh_model_label()
        self._update_download_btn()

    def _refresh_lang_twin_note(self) -> None:
        """The model-family note for the ACTIVE engine's current language
        (#1076 family, #1083 QA walk #2, #1160). Whisper's language codes
        pick the model family, so a non-English pick whose twin is
        English-only earns the note; English, auto-detect and every other
        engine stand it down. It is re-derived on the language change AND
        the engine change alike, so it never outlives the selection that
        earned it — the stale line the #1160 walk hit survived an engine
        switch while the config named a different engine."""
        twin_note = ""
        if self._engine_value() == "whisper":
            lang = self._selected_lang()
            en, ml = gui_data.MODEL_RANKS[self.model_slider.value()]
            if (
                self.model_custom is None
                and lang not in ("auto", "en", "")
                and en != ml
            ):
                native = next((n for c, n, _f in gui_data.LANGUAGES if c == lang), lang)
                state = (
                    self.tr("downloaded")
                    if gui_system._model_available(ml)
                    else self.tr("not downloaded yet - press Download")
                )
                twin_note = self.tr(
                    "{e} is English-only - using {m} for {n} ({state})."
                ).format(e=en, m=ml, n=native, state=state)
        # The note is re-derived on every selection that earns it (#1076
        # family, #1083 QA walk #2): it rises for a non-English pick and
        # stands down with the language or the engine, never outliving the
        # choice that earned it.
        if twin_note:
            self._host._say(twin_note)
            self._lang_twin_note = twin_note
        elif self._lang_twin_note:
            self._host._say("")
            self._lang_twin_note = ""

    # ---- model download: the button, the rolling tail, the outcome ------------
    def _update_download_btn(self) -> None:
        """#990: the two-step stepper. Before the files complete the plan
        is visible: Download enabled, Verify greyed. During the run the
        Download button carries the cancel path and Verify stays greyed
        (progress reads in the status area). After the files complete
        Download greys out with the done tick — the "Tools installed ✓"
        precedent — and Verify is the enabled standing re-check (and
        the post-tools check in the file-check-only case). Both buttons
        run the one job; the job decides download vs verify from the
        cache, so the automatic validation pipeline is unchanged."""
        engine, name = self._selected_download()
        self.dl_btn.setEnabled(True)
        if self._download is not None and self._download.running:
            self.dl_btn.setText(self.tr("Cancel download"))
            self.verify_btn.setEnabled(False)
        elif self._repair_model == (engine, name) and not Path(name).is_dir():
            self.dl_btn.setText(self.tr("Repair download"))
            self.verify_btn.setEnabled(False)
        elif self._model_cached(name):
            self.dl_btn.setText(self.tr("Downloaded ✓"))
            self.dl_btn.setEnabled(False)
            self.verify_btn.setEnabled(True)
        else:
            self.dl_btn.setText(self.tr("Download"))
            self.verify_btn.setEnabled(False)

    def _download_clicked(self, job_class) -> None:
        """Start or cancel the model download. The job CLASS is injected
        by the window (gui_settings.ModelDownload): tests patch that name
        under gui_settings (#545 kept the patch surface there), while the
        orchestration itself is lifecycle and lives here (#701)."""
        if self._download is not None and self._download.running:
            self._download.cancel()
            self.dl_btn.setEnabled(False)
            return
        engine, name = self._selected_download()
        if not name:
            return
        force = self._repair_model == (engine, name) and not Path(name).is_dir()
        # #1083 QA walk: a run over an already-cached model (Verify's
        # standing re-check) downloads nothing — the success must report
        # "verified", never "downloaded". The cache before the child
        # starts is the only honest discriminator: the exit codes carry
        # no mode (#481's contract is unchanged).
        self._verify_only = self._model_cached(name) and not force
        self._download_target = (engine, name)
        job = job_class(self._host)
        self._download = job
        job.finished.connect(self._download_finished)
        job.phase.connect(self._download_phase)
        self.model_status.setText("")
        self._model_lines = []
        # A run starts clean: the previous failure's ink goes with the
        # text it described — a re-run's in-flight text wears no error
        # ink (#1083 QA walk, self-review).
        gui_card.style_error_label(self.model_label, False)
        gui_card.style_error_label(self.model_status, False)
        # The in-flight text claims no download that is not happening —
        # a verify-only run verifies (#1083 QA walk, the #1085 ruling).
        self.model_label.setText(self._inflight_model_text())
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
            gui_card.style_error_label(self.model_status, False)
            verify_only = self._verify_only
            self._verify_only = False
            if verify_only and outcome == "ready":
                # The standing re-check's own report (#1083 QA walk —
                # Verify left the user with a flash and nothing legible):
                # the label beside the button and the status line say
                # verified, for a run that downloaded nothing.
                feedback = self.tr("Verified — model files complete and valid.")
                self._host._say(feedback)
                gui_card.style_error_label(self.model_label, False)
                self.model_label.setText(feedback)
            else:
                self._refresh_model_label()
                self._host._say(
                    self.tr(
                        "Model files downloaded. Select Install system tools, then Verify to check the model."
                    )
                    if outcome == "prefetched"
                    else self.tr("Model downloaded and validated for offline use.")
                )
            if outcome == "ready":
                self._journey_model_validated(verified=verify_only)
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
            # #1083 QA walk's ruling: errors wear the theme's error ink,
            # never the callout treatment — the callout row says an action
            # is needed (#990), this says something went wrong. A
            # cancellation is benign and wears no ink.
            gui_card.style_error_label(self.model_label, outcome != "cancelled")
            gui_card.style_error_label(self.model_status, outcome != "cancelled")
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
        torch-chain engines (granite, parakeet, cohere — one shared tools
        directory) the button greys out "Tools installed ✓" only once the
        toolchain proof passes (#909) — presence earns the attempt, the
        child's verdict earns the ✓. Until then the row shows "Checking
        tools…" while the proof child runs, and a proven gap keeps the
        button live and names itself in the output area. A CPU-only torch
        under GPU-CUDA re-activates it (the switch case). A failure keeps
        its exact manual command on screen until the next run."""
        tools = self._engine_value() in ("granite", "parakeet", "cohere")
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
        elif gap_text := self._proof_gap_text():
            self.install_btn.setEnabled(True)
            self.install_btn.setText(self.tr("Install system tools"))
            # The proven gap names itself — but never over a pip failure's
            # manual command (that stays until the next run) and never
            # twice (the text is idempotent across refreshes).
            if not self.install_status.text() or (
                self.install_status.text() == self._proof_text
            ):
                self.install_status.setText(gap_text)
                self._proof_text = gap_text
        elif self._current_proof() is None:
            # Pending: the proof child runs (or the next refresh spawns
            # it) — an unearned ✓ is the lie this state exists to prevent.
            # A verdict cached for another Device does not count: the row
            # asks about THIS device's toolchain.
            self.install_btn.setEnabled(False)
            self.install_btn.setText(self.tr("Checking tools…"))
        else:
            self.install_btn.setEnabled(False)
            self.install_btn.setText(self.tr("Tools installed ✓"))
        self._maybe_probe_tools()

    def _current_proof(self) -> dict | None:
        """The verdict in hand for the current Device, or None: a verdict
        cached for another Device says nothing about this one's toolchain
        (#909 — the proof's mode depends on the device)."""
        if self._proof is not None and self._proof_key == self._device_value():
            return self._proof
        return None

    def _maybe_probe_tools(self) -> None:
        """Spawn the toolchain proof child when the row is visible, the
        tools are present (absence is already named by the presence
        branch — a child would only repeat it) and no verdict for the
        current Device is in hand. Idempotent: a running child or a cached
        verdict returns at once, so every button refresh can call it."""
        if self._engine_value() not in ("granite", "parakeet", "cohere"):
            return
        if self._install is not None and self._install.running:
            return  # the proof re-runs when the install finishes
        if self._tools_missing():
            return
        if self._probe is not None and self._probe.running:
            return
        if self._current_proof() is not None:
            return  # a verdict for this device is already in hand
        device = self._device_value()
        self._proof = None
        self._proof_key = device
        job = ToolchainProbe(self._host)
        self._probe = job
        job.finished.connect(self._probe_finished)
        job.phase.connect(self._probe_phase)
        job.start(device)

    def _probe_phase(self, text: str) -> None:
        """The child's verdict line — the only phase a proof emits."""
        verdict = toolchain.parse_verdict(text)
        if verdict is not None:
            self._proof = verdict

    def _probe_finished(self, outcome: str, exit_code: int) -> None:
        job = self._probe
        self._probe = None
        if job is not None:
            job.deleteLater()
        if self._proof is None:
            # No verdict line arrived — crash, kill, timeout, launch
            # failure: a proof that could not run proves nothing (#909),
            # and the row says so instead of claiming ✓. The verdict stays
            # cached for this Device (no spawn loop on a persistent
            # failure); a Device change or a new install retries it.
            self._proof = {"category": toolchain.CAT_PROBE_FAILED}
        self._update_install_btn()

    def _proof_gap_text(self) -> str:
        """The proven gap's name for the install row (#909: the row names
        the exact gap), or "" when the proof is pending, healthy or absent
        — a verdict for another Device says nothing about this one."""
        verdict = self._current_proof()
        if not verdict:
            return ""
        category = verdict.get("category")
        if category == toolchain.CAT_OK:
            return ""
        if category == toolchain.CAT_PROBE_FAILED:
            return self.tr(
                "The toolchain proof could not run — the ✓ stays unearned; "
                "check `tays doctor`."
            )
        if category == toolchain.CAT_MISSING:
            names = ", ".join(verdict.get("missing") or []) or "?"
            return self.tr(
                "The torch chain does not import ({names}) — a broken "
                "install; Install system tools repairs it."
            ).format(names=names)
        if category == toolchain.CAT_BROKEN:
            return self.tr(
                "The installed torch chain does not import — a broken "
                "install; Install system tools repairs it."
            )
        if category == toolchain.CAT_CPU_BUILD:
            return self.tr(
                "torch is the CPU-only build while the Device choice "
                "demands a GPU — the session would run on CPU; Install "
                "system tools brings the GPU wheels."
            )
        if category == toolchain.CAT_CUDA_HIDDEN:
            return self.tr(
                "CUDA is not visible to the installed torch — check the "
                "NVIDIA driver; the CUDA runtime ships inside the engine's "
                "wheels, and a system CUDA install does not provide it."
            )
        if category == toolchain.CAT_CUDA_FAILED:
            return self.tr(
                "CUDA is visible but a test computation failed — a driver "
                "or wheel mismatch; Install system tools brings the "
                "matching wheels."
            )
        return ""

    def _install_clicked(self, job_class) -> None:
        """One-click installation of the engine tools: the child runs
        under the privacy environment like the model download does; the
        button greys out while it runs (no cancel in v1). The job CLASS
        is injected by the window (gui_settings.ToolInstall) — the same
        patch-surface reason as _download_clicked (#545, #701)."""
        if self._install is not None and self._install.running:
            return
        self.install_status.setText("")
        # A retry starts clean: the previous failure's ink goes with the
        # text it described — the pip tail of a running retry wears no
        # error ink (#1083 QA walk, self-review).
        gui_card.style_error_label(self.install_status, False)
        self._proof_text = ""
        self._install_lines = []
        job = job_class(self._host)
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
        # A finished install needs its own proof (#909) — whatever verdict
        # the previous installation earned says nothing about this one.
        self._proof = None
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
                # #1083 QA walk's ruling: an error state wears the
                # theme's error ink — still-missing included, until the
                # proof passes.
                gui_card.style_error_label(self.install_status, True)
            else:
                self.install_status.setText("")
                gui_card.style_error_label(self.install_status, False)
                # The line names the ACTUAL next step (#1156): Verify has
                # nothing to check while the model is not on this machine —
                # the guidance rule's own target decides the wording.
                btn, _what = self.guidance_target()
                if btn is self.dl_btn:
                    self._host._say(
                        self.tr("Tools installed. Download the model, then Verify it.")
                    )
                else:
                    self._host._say(
                        self.tr("Tools installed. Select Verify to check the model.")
                    )
                # #1028: the journey's language must not go stale — the
                # guidance rule now points at Download (the tools are
                # there), so the callout re-points in the non-whisper
                # language and the step guide re-pushes. The journey
                # itself does not advance: the model is not there yet.
                self.refresh_callouts()
                if self._journey_active:
                    self._host.journey_refocused.emit()
        elif outcome == "uv-missing":
            # #994: no dead-end on a missing uv — a guided step with the
            # exact install command, not a refusal. No apt command: the
            # Ubuntu archives do not package uv (verified noble + resolute,
            # 2026-12-30) — pipx and the official installer are the routes
            # that work there; dnf/pacman package it.
            gui_card.style_error_label(self.install_status, True)
            self.install_status.setText(
                self.tr(
                    "uv is missing — Install system tools installs the engine "
                    "chain through uv. Install uv with pipx install uv, or "
                    "the official installer: curl -LsSf "
                    "https://astral.sh/uv/install.sh | sh (Fedora: sudo dnf "
                    "install uv; Arch: sudo pacman -S uv), then retry Install "
                    "system tools."
                )
            )
            self._host._say(
                self.tr(
                    "Install system tools needs uv - the status area shows "
                    "how to install it."
                )
            )
        elif (
            outcome == "launch-failed"
            and command[:1]
            and os.path.basename(command[0]) == "uv"
        ):
            # uv resolved but could not start (#994) — same guidance family,
            # for the rare broken-install case.
            gui_card.style_error_label(self.install_status, True)
            self.install_status.setText(
                self.tr(
                    "uv could not be started — install a working uv again "
                    "(pipx install uv, or the official installer: curl "
                    "-LsSf https://astral.sh/uv/install.sh | sh), then retry "
                    "Install system tools."
                )
            )
        else:
            quoted = " ".join(shlex.quote(part) for part in command)
            gui_card.style_error_label(self.install_status, True)
            self.install_status.setText(
                self.tr("Install failed ({o}, exit {c}). Run it manually: {q}").format(
                    o=outcome, c=exit_code, q=quoted
                )
            )
            self._host._say(
                self.tr(
                    "Install system tools failed - the manual command is shown on the "
                    "Model & device page."
                )
            )
        self._update_install_btn()

    @staticmethod
    def _log_download(outcome: str, exit_code: int) -> None:
        """Stateless by design — a plain function of the outcome and exit
        code, which is why the FIFO regression test may call it unbound
        (``SettingsWindow._log_download(None, ...)`` routes through the
        window's adapter; #701 keeps that call shape working)."""
        if not session_log.is_enabled():
            return  # the diagnostics master switch mutes the family (#965)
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
            path = system.ensure_state_dir() / "model-download.log"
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
                if info.st_size > system.MAX_LOG_BYTES:
                    os.ftruncate(stream.fileno(), 0)
                stamp = datetime.datetime.now().isoformat(timespec="seconds")
                stream.write(f"{stamp} outcome={outcome} exit={exit_code}\n")
        except OSError:
            pass

    # ---- job lifetime ----------------------------------------------------------
    def shutdown_downloads(self) -> None:
        """Stop every in-flight child cleanly. The window's closeEvent
        calls this, and so does the monitor when it closes over an
        embedded window (it owns the embedded window's job lifetime)."""
        for job in (
            self._download,
            self._install,
            self._cleanup_download,
            self._probe,
        ):
            if job is not None:
                job.shutdown()

    # ---- session control -----------------------------------------------------
    # Reachable on the window through its lifecycle delegates (plain class
    # attributes, NOT instance attrs) so callers and tests can patch
    # ``SettingsWindow._tays``; the shared StatusPanel drives itself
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
            caption = {
                "listening": self.tr("● Listening - {m} on {d}"),
                "ready": self.tr("● Ready - {m} on {d}"),
            }.get(st.get("state"), self.tr("● Preparing - {m} on {d}"))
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

    # ---- cleanup model download: the shared child contract (#455, #480) -----
    def _update_cleanup_btn(self) -> None:
        """The button's state, mirroring the engine download's: its words
        carry the state (Download / Download / verify / Cancel download).
        #1025: the state-driven native tooltips left with #688's parity —
        the button streams one registered tip (gui_data's
        ``cleanup_download``), the scan test pinning both halves. When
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

    def _refresh_cleanup_status(self) -> None:
        """The name/state line: the model's name plus what the cache
        holds - the engine label's pattern - and the row's visibility.
        FEATURE_ENABLED gates the row (#490 descope decision,
        2026-12-28): while the feature is off the whole row hides - a
        descoped feature carries no Settings surface; with it on, the
        enable toggle only becomes active once the model is downloaded
        and verified (the envelope is the download's own proof). While
        a download runs the line carries the in-flight message; the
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
        # #490 descope decision (2026-12-28): while the pass is off the
        # whole row hides; the revisit path (the flag back on) restores
        # the row exactly as before.
        self.cleanup_model_cb.setVisible(enabled)
        self.cleanup_dl_btn.setVisible(enabled)
        self.cleanup_model_status.setVisible(enabled)
        self.cleanup_model_cb.setEnabled(cached and enabled)
        state = (
            self.tr("cached locally ✓")
            if cached
            else self.tr("not downloaded (press Download)")
        )
        line = base + " - " + state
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
        job = CleanupModelDownload(self._host)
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
                self._host._say(
                    self.tr(
                        "Cleanup model downloaded and validated - the checkbox "
                        "above is now active; tick it and Save to enable the pass."
                    )
                )
            else:
                # the pass is temporarily disabled (#491): the download
                # succeeded, but there is no toggle to activate yet
                self._host._say(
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

    # ---- device choice --------------------------------------------------------
    def _device_value(self) -> str:
        for key, btn in self._dev_btns.items():
            if btn.isChecked():
                return key
        return DEFAULTS["device"]

    def _set_device(self, value: str) -> None:
        if value in self._dev_btns and self._dev_btns[value].isEnabled():
            self._dev_btns[value].setChecked(True)
        else:
            self._dev_btns[DEFAULTS["device"]].setChecked(True)

    # ---- input-device picker (#431) -------------------------------------------
    def _load_input_devices(self) -> None:
        """Fill the picker from the capture-source listing, off the UI
        thread: pactl is a subprocess and the settings window must never
        block on it. The same discovery feeds `tays devices`. The carrier
        lives on the controller until the next enumeration — a closed
        window simply loses the connection, so a late listing never lands
        on a destroyed picker."""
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
        but dropping it here would be silent. The listing is also when the
        row's value-vs-listing check can first judge (#1080): the callout
        is the user-facing signal the log warning alone never was."""
        current = self.input_combo.currentText().strip() or "default"
        self.input_combo.clear()
        self.input_combo.addItem("default")
        names: list[str] = []
        for name in sources or []:
            name = str(name).strip()
            if name and name != "default" and self.input_combo.findText(name) < 0:
                self.input_combo.addItem(name)
                names.append(name)
        if current != "default" and self.input_combo.findText(current) < 0:
            self.input_combo.addItem(current)
        self.input_combo.setCurrentText(current)
        # The probe failing (None) judges nothing — the row stands down
        # until a listing actually lands.
        self._input_sources = names if sources is not None else None
        self._note_input_device_listing()

    def _note_input_device_listing(self, _text: object = None) -> None:
        """The input row's value-vs-listing check — one implementation
        for the listing's arrival and the user's own pick (#1080): a
        saved name that is no capture source falls back to default at
        session start (#431), and the callout names the real sources and
        the fallback beside the picker. Connected to the picker's own
        change signal, so picking a source stands the row down without
        a reload; the optional argument absorbs the signal's text."""
        sources = self._input_sources
        if sources is None:
            self._host._set_runtime_problem("input_device", None)
            return
        current = self.input_combo.currentText().strip() or "default"
        if current == "default" or current in sources:
            self._host._set_runtime_problem("input_device", None)
            return
        self._host._set_runtime_problem(
            "input_device",
            gui_data._value_problem(
                "input_device",
                current,
                "unknown-value",
                self.tr("the capture sources are {v}").format(
                    v=", ".join(["default", *sources])
                ),
            ),
        )

    # ---- engine state (issue #274 step 5) ------------------------------------
    def _engine_value(self) -> str:
        for key, btn in self._eng_btns.items():
            if btn.isChecked():
                return key
        return "whisper"

    def _set_engine(self, value: str) -> None:
        """Select the engine radio; an unknown value falls back to whisper
        (the same fallback load_config() applies, so the radios can never
        show an engine the session wouldn't run). The set is programmatic:
        #1028's flag tells the radios' hook this is not a user choice, so
        the journey does not begin on a reload or the first construction —
        the applicability pass still runs through toggled, as before."""
        btn = self._eng_btns.get(str(value).strip().lower())
        self._applying_engine = True
        try:
            (btn if btn is not None else self._eng_btns["whisper"]).setChecked(True)
        finally:
            self._applying_engine = False

    def _apply_engine_state(self) -> None:
        """Show/hide and grey according to the selected engine: the model
        row swaps picker, and controls the engine cannot honour disable —
        one applicability registry (config.ENGINE_SCOPE, #752) drives the
        grey-out rule, so no enabled control is a false affordance.
        Idempotent — the radios and reload() both call it. #990: the
        engine choice moves the callout row too (the language and the
        slot follow the target), so the applicability pass refreshes it."""
        engine = self._engine_value()
        whisper = engine == "whisper"
        self.model_slider.setVisible(whisper)
        self.granite_size_label.setVisible(engine == "granite")
        self.parakeet_size_label.setVisible(engine == "parakeet")
        self.cohere_slider.setVisible(engine == "cohere")
        # The language row is the active engine's matrix: whisper's codes
        # (they also pick the model family) or Cohere's API set; the
        # torch engines accept no hint and show only auto-detect. The
        # registry decides whether the combo is live at all.
        self._rebuild_lang_combo(engine)
        # #1160: the model-family note belongs to the ACTIVE engine's
        # language — re-derive it (or stand it down under a torch-chain
        # engine) so an engine switch never leaves the old note in the
        # status bar.
        self._refresh_lang_twin_note()
        for key, w in self._scope_widgets:
            allowed = ENGINE_SCOPE.get(key)
            w.setEnabled(allowed is None or engine in allowed)
        # The cadence spin follows the engine's default bundle (#752) while
        # the user has not set the key: cohere's provisional bundle spaces
        # its costlier rounds further apart. An explicit user key is the
        # user's choice and never moves with the engine (user_set_keys
        # reads the raw file, so an unsaved spin edit does not count).
        # Save honours the same rule (#874): a floating default is never
        # written as a choice.
        cadence = self._fields.get("transcribe_every_s")
        if cadence is not None and "transcribe_every_s" not in user_set_keys():
            cadence.setValue(float(load_config(engine)["transcribe_every_s"]))
        # The commit-lag spin obeys the engine's floor: a session clamps a
        # short lag anyway, so the control must not offer what the engine
        # will not run (#288 walk — the spin showed 0.5 under whisper while
        # the session ran 2.5). Granite tolerates the shorter lag.
        lag = self._fields.get("commit_lag_s")
        if lag is not None:
            floor = commit_lag_floor_for(engine)
            lag.setMinimum(floor)
            if lag.value() < floor:
                lag.setValue(floor)
        self._refresh_model_label()
        self._update_download_btn()
        self._update_install_btn()
        # #990: the engine choice moves the callout row — the language
        # and the slot follow the target the guidance rule picks.
        self.refresh_callouts()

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
        if engine == "cohere":
            return gui_system._cohere_available(name)
        return gui_system._model_available(name)

    def _cached_sibling(self, name: str) -> str | None:
        """A cached size of the selected engine other than the selected one
        (#1164): when the user changes size, the cached model must not
        disappear from view — the callout and the summary name it. Only the
        torch-chain engines have size families; whisper has none."""
        engine = self._engine_value()
        if engine == "granite":
            siblings = list(gui_data._granite_sizes())
        elif engine == "parakeet":
            siblings = list(gui_data._parakeet_sizes())
        elif engine == "cohere":
            siblings = list(gui_data._cohere_sizes())
        else:
            return None
        for sibling in siblings:
            if sibling != name and self._model_cached(sibling):
                return sibling
        return None

    def guidance_target(self):
        """The button that fixes whatever blocks Start, or None when the
        engine is ready. One rule for every engine (#288 walk — every
        combination should not need testing by hand): under a torch-chain
        engine, missing tools (or a CPU build under an explicit GPU) come
        first — the documented order, Install system tools then Verify,
        and the refusal text names the same button; otherwise a
        model that is not cached points at Download. The rule lives here
        because its data does (#803): the window exposes it as the
        public ``guidance_target()``, and the monitor relays it instead
        of re-deriving it from privates. #990: the first-run journey's
        layers — the callout row and the Help panel's step guide — are
        further consumers of this one rule, never re-derivations."""
        engine = self._engine_value()
        if engine in ("granite", "parakeet", "cohere") and (
            self._tools_missing() or self._gpu_tools_gap() or self._proof_gap_text()
        ):
            return self.install_btn, "the Install system tools button"
        _engine, name = self._selected_download()
        if not name or not self._model_cached(name):
            return self.dl_btn, "the Download button"
        return None, ""

    # ---- the first-run journey (#990) ---------------------------------------
    def journey_begin(self) -> None:
        """The monitor's guidance firing (a blocked open or a refused
        Start) begins the journey — idempotent: an active journey keeps
        its step (the guidance re-points at the target, it does not
        restart the count). The callout row rises with it."""
        if not self._journey_active:
            self._journey_active = True
            self._journey_step = 1
            self._journey_advance_verified = False
            # A fresh journey earns no completion claim yet (#1083 QA walk #2).
            self._journey_validated_model = None
            self._journey_status_msg = ""
        self.refresh_callouts()

    def journey_state(self) -> tuple[bool, int]:
        """(active, step) — the read the window relays to the monitor,
        the journey's conductor."""
        return (self._journey_active, self._journey_step)

    def journey_note_started(self) -> None:
        """The first Start press completes Step 2: the blocked-state
        guidance (flash + callout) stands down — refresh_callouts hides
        the row — and the step guide runs on to Step 3 (bind a
        shortcut), carried by the Help panel."""
        if self._journey_active and self._journey_step == 2:
            self._journey_step = 3
            self.refresh_callouts()

    def journey_end(self) -> None:
        """The ✕ dismissal is respected: the journey ends, the callout
        stands down, the Help panel returns to its usual hover
        behaviour. A later refused Start begins the journey again
        (#990: dismissal never re-pops on its own)."""
        self._journey_active = False
        self._journey_step = 0
        self._journey_advance_verified = False
        self._journey_validated_model = None
        self._journey_status_msg = ""
        self.refresh_callouts()

    def journey_note_user_choice(self) -> None:
        """#1028: the user's own choice hook — an engine radio, a model
        slider notch or a language pick that leaves them blocked begins the
        journey when no journey is active. The ready previous engine used to
        mask the newly-blocked one: the maintainer picked Cohere and got no
        guide at all; #1080's walk found the same stale row frozen on the
        model slider; #1083 QA walk #2 added the language combo to the same
        family. The conduct (the Help panel's step guide) is the monitor's
        half, reached through the host signal — the #803 relay shape, never
        the monitor's privates. The rule lives HERE and not in the
        applicability pass: a config reload runs that pass too, and a reload
        is not a blocking event the user chose (#990's dismissal stays
        respected across reloads) — the programmatic set raises #1028's flag
        (and the restore guard for the sliders), so the hook stays silent
        for it.

        An ACTIVE journey does not keep a step the new selection
        contradicts (#1083 QA walk #2): it re-derives through
        _journey_reconcile, so a re-blocked pick steps back down to Step 1
        and an engine switch retires a completion claim earned on another
        model. The switch re-points the row either way (refresh_callouts,
        the choice's own hook)."""
        if self._applying_engine:
            return
        if not self._journey_active:
            btn, _what = self.guidance_target()
            if btn is None:
                return
            self.journey_begin()
            self._host.journey_refocused.emit()
            return
        self._journey_reconcile()

    def _journey_reconcile(self) -> None:
        """#1083 QA walk #2: re-derive the journey's step, the callout row
        and the status line's echo from the CURRENT selection after a user
        choice moved it (an engine radio, a model notch, a language pick).
        The journey never carries a claim the selection contradicts:

        - a blocked selection is Step 1 again — the completion claim (row
          and status line) is retired with it and the step guide re-points;
        - a ready selection that is NOT the model the completion was earned
          on stands the row down — the new model is ready, so there is no
          blocker to point at and no earned claim to show;
        - a ready selection that IS the earned model keeps the completion;
        - a ready selection at Step 1 with no claim yet advances to Step 2
          and earns the panel back (#1084): the user's own choice resolved
          the blocker without a download, so the goal is met. The row stays
          stood down and the completion language stays earned by a
          download or a verify run; the guide's Step 2 text carries it.

        This is the #1028 install-outcome re-point's rule applied to every
        selection surface: the guidance rule (guidance_target) decides, the
        row and the bar follow, and the Help panel is re-pushed only when the
        step actually moved (a no-op choice must not steal the user's hover).

        Step 3 is not terminal against a new choice (#1156): the journey
        reached it on the first engine, and a switch to a blocked engine
        steps back down to Step 1 like any re-blocked pick — the row rises
        beside the new target and the guide re-points. A ready selection at
        Step 3 keeps the guide where it is, quietly.
        """
        if not self._journey_active:
            return
        btn, _what = self.guidance_target()
        step_changed = False
        if btn is not None:
            # Blocked: Step 1 again; the earned completion claim is gone.
            if self._journey_step != 1:
                self._journey_step = 1
                step_changed = True
            self._journey_advance_verified = False
            self._journey_validated_model = None
        elif self._journey_step == 1:
            # #1084: the user's own choice resolved the blocker — the
            # selection is ready without a download — so the goal is met
            # and the step advances to Step 2, earning the panel back
            # through the refocus below. The row stays #1083's: no
            # target, no row — the completion language (row and status
            # echo) stays earned by a download or a verify run, and the
            # guide's Step 2 text carries the pick path's words.
            self._journey_step = 2
            step_changed = True
        elif self._journey_step >= 3:
            # Ready at Step 3: the guide stays where it is, quietly —
            # a no-op choice must not retire the bar's echo either.
            return
        self._retire_stale_completion(btn)
        self.refresh_callouts()
        if step_changed:
            self._host.journey_refocused.emit()

    def _retire_stale_completion(self, btn) -> None:
        """The status line's echo of the completion claim (#1083 QA walk
        #2: "the msg is still there" after the choice moved on). The echo
        lives only as long as the claim it echoes: once the selection moves
        off the earned model — or blocks it — the line is cleared with the
        claim, so the bar follows the choices the way the row does."""
        if not self._journey_status_msg:
            return
        if not self._journey_claim_stands(btn):
            self._host._say("")
            self._journey_status_msg = ""

    def _journey_claim_stands(self, btn) -> bool:
        """The earned completion claim is still this selection's (#1083 QA
        walk #2): Step 2, nothing blocking, and the selection is still the
        model the claim was earned on. ONE predicate for every surface that
        asks — the row's completion branch and the status line's retirement
        agree by construction, never by copied clauses."""
        return (
            self._journey_step == 2
            and btn is None
            and self._journey_validated_model == self._selected_download()
        )

    def _journey_completion_text(self, *, verified: bool = False) -> str:
        """The journey's completion language — one implementation, both
        the callout row and the status line read it (#990: "Download
        done! Press Start …", the maintainer's polished wording). A
        verify-only advance wears the verified variant (#1083 QA walk:
        "Download done!" for a run that downloaded nothing is the same
        stale-language defect #1084 owns, answered here for Verify). The
        pick-advance (#1084) earns no completion claim at all: the row
        stays stood down, and the guide's Step 2 text carries its words."""
        if verified:
            return self.tr(
                "Model verified — press Start to dictate — or set up "
                "your key binding to dictate from anywhere."
            )
        return self.tr(
            "Download done! Press Start to dictate — or set up "
            "your key binding to dictate from anywhere."
        )

    def _journey_model_validated(self, *, verified: bool = False) -> None:
        """The download child reported a validated success (#990's
        advance): while the journey is at Step 1, the step guide
        advances to Step 2 (press Start), the callout flips to the
        completion language, and the host's public signal lets the
        monitor flash the GLOBAL Start in place — no tab switch. The
        automatic validation pipeline is untouched: this only reads the
        outcome the pipeline already reported. ``verified`` marks a
        verify-only advance so the completion wording stays honest
        (#1083 QA walk)."""
        if not (self._journey_active and self._journey_step == 1):
            return
        self._journey_step = 2
        self._journey_advance_verified = verified
        # The claim is scoped to the selection that earned it (#1083 QA walk
        # #2): the row and the status line wear it only while the choice
        # stays on this model.
        self._journey_validated_model = self._selected_download()
        self.refresh_callouts()
        # The same words on the status line — the bar and the callout
        # row agree through the one implementation of the text.
        self._journey_status_msg = self._journey_completion_text(verified=verified)
        self._host._say(self._journey_status_msg)
        self._host.model_validated.emit()

    def refresh_callouts(self) -> None:
        """The callout row's one refresh, re-derived from the CURRENT
        selection every time (#1083 QA walk #2 — the row follows the
        choices): hidden when the journey is not active or the user is past
        the blocked states; the completion language ONLY while the selection
        is still the model the claim was earned on and stays ready; beside
        whichever control guidance_target() points at otherwise, with the
        language the journey state and the engine choice call for. The row
        is a second consumer of the guidance rule (#803) — never a
        re-derivation of it. The treatment lives in gui_card (one
        implementation, tokens, both schemes)."""
        if not self._journey_active or self._journey_step >= 3:
            # Step 3 (bind a shortcut) is the Help panel's step guide's
            # job; the blocked-state row stands down with it.
            self.callout_download.setVisible(False)
            self.callout_install.setVisible(False)
            return
        btn, _what = self.guidance_target()
        if self._journey_claim_stands(btn):
            # The earned model, still ready: the completion language, beside
            # the model row where the journey happened — the global Start's
            # flash is the monitor's half (model_validated). The
            # re-derivations (a scheme flip, a notch move) wear the advance's
            # own mode (#1083 QA walk).
            gui_card.style_callout_label(self.callout_download)
            self.callout_download.setText(
                self._journey_completion_text(verified=self._journey_advance_verified)
            )
            self.callout_download.setVisible(True)
            self.callout_install.setVisible(False)
            return
        if btn is None:
            # Ready but no completion claim to make: Step 1 whose model got
            # cached, or Step 2 on a model other than the earned one (an
            # engine switch, a notch move, a language pick) — the row stands
            # down and the step guide carries the next move. No stale claim
            # survives the choice that retired it (#1083 QA walk #2).
            self.callout_download.setVisible(False)
            self.callout_install.setVisible(False)
            return
        # Blocked: the step-1 language, beside the pointed-at control. The
        # words are the step guide's own (_journey_step_one_text): one
        # wording, both surfaces.
        text = self._journey_step_one_text()
        if btn is self.install_btn:
            gui_card.style_callout_label(self.callout_install)
            self.callout_install.setText(text)
            self.callout_install.setVisible(True)
            self.callout_download.setVisible(False)
        elif btn is self.dl_btn:
            gui_card.style_callout_label(self.callout_download)
            self.callout_download.setText(text)
            self.callout_download.setVisible(True)
            self.callout_install.setVisible(False)
        else:
            self.callout_download.setVisible(False)
            self.callout_install.setVisible(False)

    def _journey_step_one_text(self) -> str:
        """Step 1's language — ONE implementation for the callout row
        and the Help panel's step guide (#990: the guide mirrors the
        row, the two surfaces never disagree). The target the guidance
        rule picks and the engine choice decide it: the harness step for
        a tooling engine blocked on its tools; for a model download the
        machine's cache decides the register (#1083 QA walk — the
        teaching language catered to first-run users even for an
        existing one): an existing user (any model cached) reads the
        plain, actionable line — the model named, the action named —
        and a first-run user reads #990's teaching language, the pitch
        clause the selected model's own note (gui_data._model_note)."""
        btn, _what = self.guidance_target()
        engine = self._engine_value()
        if btn is self.install_btn:
            return self.tr(
                "{engine} needs its system tools before the model can "
                "run. Choose Install system tools first, then Download."
            ).format(engine=engine.capitalize())
        name = self._selected_download()[1]
        if gui_system._any_model_cached():
            text = self.tr(
                "{model} is not on this machine yet — choose Download to "
                "fetch it; it stays on this machine."
            ).format(model=name)
            sibling = self._cached_sibling(name)
            if sibling:
                # #1164: a size change must not read as a lost model — name
                # the engine's other cached size so the user sees it.
                text += " " + self.tr("{sibling} is cached on this machine.").format(
                    sibling=sibling
                )
            return text
        if engine == "whisper":
            note = gui_data._model_note(name)
            pitch = f"{name} — {note}" if note else name
            return self.tr(
                "Whisper is chosen by default ({pitch}; it needs nothing "
                "extra). Choose Download to fetch it; it stays on this "
                "machine. You may pick another engine instead."
            ).format(pitch=pitch)
        return self.tr(
            "{engine} is chosen — choose Download to fetch your first "
            "model; it stays on this machine."
        ).format(engine=engine.capitalize())

    def _journey_key_text(self) -> str:
        """Step 3's body: the System tab's Dictation key box records the
        combo; the tail follows the desktop — XFCE, Sway and Hyprland
        get the binding applied right away (keybind.APPLY_DES), elsewhere
        the app shows its steps (the #267 fragment pattern, detection is
        keybind's). No over-promising in-app capture: the 2026-12-29 KDE
        finding is that the desktop's own settings work there."""
        from . import keybind

        de = keybind._detect_de()
        if de in keybind.APPLY_DES:
            advice = gui_data.JOURNEY_KEY_ADVICE_APPLIED
        else:
            advice = (
                gui_data.JOURNEY_KEY_ADVICE.get(de)
                or gui_data.JOURNEY_KEY_ADVICE_DEFAULT
            )
        return self.tr(
            "To dictate from any app, set your dictation key: the System "
            "tab's Dictation key box records the combo. {advice}"
        ).format(advice=advice)

    def journey_step_guide(self) -> tuple[str, str] | None:
        """The Help panel's first-run content (issue #990, ideas 4+7):
        the journey's current step as (title, body) — "Step X of 3",
        the guide advancing with the user — or None when the journey is
        not active. Step 1 shares its language with the callout row
        (one implementation). The panel pushes this at each transition
        the monitor conducts; hovering a field still wins (the
        latest-content-wins stream), and the ✕ ends the journey with
        the guide."""
        if not self._journey_active:
            return None
        if self._journey_step == 1:
            return (
                self.tr("Step 1 of 3 — Get your model"),
                self._journey_step_one_text(),
            )
        if self._journey_step == 2:
            return (
                self.tr("Step 2 of 3 — Press Start"),
                self.tr(
                    "Your model is ready. Press Start and speak — your "
                    "words appear as you talk."
                ),
            )
        return (
            self.tr("Step 3 of 3 — Bind a shortcut"),
            self._journey_key_text(),
        )
