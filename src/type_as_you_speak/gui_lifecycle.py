# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window's lifecycle machinery (issue #545 split of gui_settings).

SettingsWindow composes this mixin so the window keeps ONE class while the
module stays readable: the model accessors, the download/install/cleanup
lifecycles, the status-line builders, the input-device picker and the
value/widget mapping all live here, bodies unchanged. The two click handlers
that instantiate a job class (``_download_clicked`` / ``_install_clicked``)
stay in gui_settings so the ``gui_settings.ModelDownload`` /
``gui_settings.ToolInstall`` patch identities keep working.

The methods read window-owned attributes (``_eng_btns``, ``model_status``,
``_fields``, ...) — the page builders in gui_settings_pages mirror every
attribute they assign onto the window, and the registries are shared objects,
so a method here always sees the same widgets the page built.
"""

import importlib
import os
import shlex
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QThreadPool, QObject, Signal

from . import devices, gui_data, gui_system, privacy, system
from .config import COMMIT_LAG_FLOORS_S
from .gui_download import OUTCOMES, CleanupModelDownload


class _DevicesResult(QObject):
    """Carrier for the off-thread capture-source listing (#431). Outlives a
    closed window until the worker finishes — Qt disconnects deleted
    receivers, so a late listing can never touch a destroyed picker."""

    ready = Signal(object)


class SettingsLifecycle:
    """Lifecycle, picker and value-mapping methods for SettingsWindow.

    A plain mixin composed into the window class (no Qt base of its own):
    every method runs with ``self`` = the window, exactly as before the
    split. Attributes it reads are assigned by ``__init__`` or by the page
    builders (mirrored onto the window); see the module docstring.
    """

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

    def _cohere_slider_moved(self, _value: int) -> None:
        """A cohere notch was picked: it is one of the standard weights
        again (the _slider_moved twin, #690)."""
        self._cohere_repo = None
        self._refresh_model_label()
        self._update_download_btn()

    def _refresh_model_label(self) -> None:
        """The line under the model picker: the model for the current
        selection (engine-aware, issue #274 step 5) plus its download
        state."""
        if self._download is not None and self._download.running:
            self.model_label.setText(self.tr("Downloading and validating model…"))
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

                if self._cohere_repo is not None:
                    # The same custom-value note the whisper slider carries:
                    # an off-slider repo id stays visible, not silently
                    # shown as the first notch (#690).
                    self.model_label.setText(
                        self.tr(
                            "Currently set to '{m}' (not on this slider - moving the slider "
                            "switches to the standard models)."
                        ).format(m=self._cohere_repo)
                    )
                    return
                base = cohere_asr.model_label({"cohere_model": name})
                size = gui_data._cohere_size(name)
                cached = gui_system._cohere_available(name)
            self.model_label.setText(self._model_summary(base, size, cached))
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
        self.model_label.setText(
            self._model_summary(
                name, gui_data._model_size(name), gui_system._model_available(name)
            )
        )

    def _model_summary(self, name: str, size: str, cached: bool) -> str:
        """The line under the model picker, compact: name · size · state.
        The Download button right above already says what pressing it
        does, so the state stops spelling it out (user walk, 2026-12-27)."""
        parts = [name]
        if size:
            parts.append(size)
        parts.append(
            self.tr("cached locally ✓") if cached else self.tr("not downloaded")
        )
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

    def _model_lang_sync(self) -> None:
        """The combo changed: store the value under the ACTIVE engine (the
        row is a per-engine view — whisper's is config `language`, cohere's
        `cohere_language`), then, for whisper only, say which model family
        the current notch now stands for."""
        lang = self._selected_lang()
        engine = self._engine_value()
        self._lang_values[engine] = lang
        if engine != "whisper":
            # Under a torch-chain engine nothing else moves: the model
            # family and the download target do not depend on the language
            # (granite/parakeet detect; cohere's picker is size-only).
            return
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
        torch-chain engines (granite, parakeet, cohere — one shared tools
        directory) the button greys out "Tools installed ✓" when the extra
        is present AND its wheels fit the Device choice, runs the pip child
        on click, and shows the indeterminate bar while it runs. A CPU-only
        torch under GPU-CUDA re-activates it (the switch case). A failure
        keeps its exact manual command on screen until the next run."""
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
        else:
            self.install_btn.setEnabled(False)
            self.install_btn.setText(self.tr("Tools installed ✓"))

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
        self.cohere_slider.setVisible(engine == "cohere")
        # The language row is the active engine's matrix: live for whisper
        # (every code — it also picks the model family) and cohere (the
        # codes its API accepts); reduced to the single auto-detect row
        # and disabled for granite/parakeet, whose APIs take no hint.
        self.lang_combo.setEnabled(engine in ("whisper", "cohere"))
        self._rebuild_lang_combo(engine)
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
        if engine == "cohere":
            return gui_system._cohere_available(name)
        return gui_system._model_available(name)
