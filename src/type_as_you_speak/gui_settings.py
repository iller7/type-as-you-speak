# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window (``tays gui``) and its entry point.

The window reads the data tables (gui_data) and the system probing
(gui_system) through their owning modules, so a test that patches
``gui.gui_data.<name>`` / ``gui.gui_system.<name>`` reaches every caller.
The shared modules it calls into directly (privacy, cli, config) are patch
targets by identity, as before.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, Qt
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QPlainTextEdit, QRadioButton,
    QSpinBox, QSlider, QTabWidget, QVBoxLayout, QWidget,
)

import tomlkit

from . import __version__
from . import cli
from . import privacy
from .config import load_config, user_config_path
from . import gui_data, gui_system
from .gui_download import ModelDownload, OUTCOMES


class StatusPanel(QWidget):
    """The shared session bar: the live status line plus the Start/Stop button.

    One implementation, reused by both the standalone settings window and the
    combined main window (where it sits above every tab, so the bar is identical
    on all of them and any future tab inherits it automatically). ``sessionFeedback``
    carries a toggle's one-line result to the host window's status bar, because a
    plain QWidget has no status bar of its own."""

    sessionFeedback = Signal(str)

    def __init__(self, owner, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._owner = owner
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel()
        self.session_btn = QPushButton()
        # The live dictation types synthetic keystrokes into whatever window is
        # focused. If this Start/Stop button holds keyboard focus, every
        # transcribed space/enter re-activates it and fires `tays toggle` in a
        # loop (audible duck/un-duck). The panel applet already guards its buttons
        # with NoFocus for exactly this; do the same so the monitor can't be
        # toggled by the dictation that is itself being mirrored.
        self.session_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.session_btn.clicked.connect(self._session_clicked)
        lay.addWidget(self.status_label, 1)
        lay.addWidget(self.session_btn)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_status)
        self._update_status()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()


    def _update_status(self) -> None:
        try:
            p = self._owner._tays("status", "--json")
            st = json.loads(p.stdout)
        except Exception:
            self.status_label.setText(self.tr("status: (unavailable)"))
            return
        self.status_label.setText(self._owner._status_line(st))
        self.session_btn.setText(self.tr("Stop") if st.get("running") else self.tr("Start"))

    def _session_clicked(self) -> None:
        try:
            p = self._owner._tays("toggle")
            detail = (p.stdout or p.stderr).strip().splitlines()
            if detail:
                self.sessionFeedback.emit(detail[-1])
        except Exception as e:
            QMessageBox.warning(self, self.tr("Session"),
                                self.tr("toggle failed: {e!r}").format(e=e))
        self._update_status()


class AboutView(QWidget):
    """The About content (name, version, license, links) as a standalone widget,
    so the standalone settings window (where it is a sub-tab) and the combined
    main window (where it is a top-level tab) show the exact same thing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        name = QLabel(self.tr("type-as-you-speak"))
        name.setStyleSheet("font-weight: bold; font-size: 14pt;")
        v.addWidget(name)
        ver = QLabel("v" + __version__)
        ver.setObjectName("about-version")
        v.addWidget(ver)
        desc = QLabel(self.tr(
            "Local, privacy-first dictation: your voice types into "
            "whatever is focused, entirely on this machine."))
        desc.setWordWrap(True)
        v.addWidget(desc)
        v.addWidget(QLabel(self.tr("License: AGPL-3.0-only")))
        v.addStretch(1)

        def _link(text: str, url: str) -> QLabel:
            label = QLabel(f'<a href="{url}">{text}</a>')
            label.setOpenExternalLinks(True)
            return label

        v.addWidget(_link(self.tr("GitHub repository"),
                          "https://github.com/iller7/type-as-you-speak"))
        v.addWidget(_link(self.tr("Issue tracker"),
                          "https://github.com/iller7/type-as-you-speak/issues"))
        v.addWidget(_link(self.tr("Sponsor (donate)"),
                          "https://github.com/sponsors/iller7"))


class SettingsWindow(QMainWindow):
    def __init__(self, embedded: bool = False) -> None:
        super().__init__()
        self._embedded = embedded
        self.setWindowTitle(self.tr("type-as-you-speak {v} — settings").format(v=__version__))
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

        # ---- settings (three tabs) ------------------------------------------
        # key -> widget; populated by the builders below.
        self._fields: dict[str, QWidget] = {}
        # widget -> context-help text (status bar on hover)
        self._tips: dict[QWidget, str] = {}
        # (widget, base-tip) pairs for options the Qwen engine doesn't use —
        # greyed out (and explained) when engine = "qwen" is selected.
        self._whisper_only: list[tuple[QWidget, str]] = []

        self._download: ModelDownload | None = None
        self._repair_model: str | None = None
        self._dl_name = ""

        general = QWidget()
        gl = QVBoxLayout(general)
        gl.addWidget(self._model_group())
        gl.addWidget(self._audio_group())
        gl.addWidget(self._desktop_group())
        gl.addStretch(1)

        corrections = QWidget()
        cl = QVBoxLayout(corrections)
        cl.addWidget(self._corrections_group())
        cl.addStretch(1)

        advanced = QWidget()
        al = QVBoxLayout(advanced)
        al.addWidget(self._timing_group())
        al.addWidget(self._decode_group())
        al.addStretch(1)

        tabs = QTabWidget()
        self.tabs = tabs
        tabs.addTab(general, self.tr("General"))
        tabs.addTab(corrections, self.tr("Corrections"))
        tabs.addTab(advanced, self.tr("Advanced"))
        # About is a sub-tab only in the standalone window. In the combined
        # window (embedded) it is promoted to a top-level tab by the parent, so
        # it is not shown twice here.
        if not embedded:
            tabs.addTab(AboutView(self), self.tr("About"))
        root.addWidget(tabs, 1)

        # ---- actions ----------------------------------------------------------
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
        root.addLayout(actions)

        hint = QLabel(self.tr(
            "Changes take effect for the next session — stop and start the "
            "session to apply them.  Hover any field for an explanation."))
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.reload()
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

    # ---- context help (status bar) + tooltips --------------------------------
    def _register(self, w: QWidget, tip: str) -> None:
        """Wire a widget for context-sensitive help: status-bar line on hover
        (robust across desktops) plus the native tooltip."""
        w.setAttribute(Qt.WA_Hover, True)
        w.installEventFilter(self)
        if tip:
            self._tips[w] = tip
            w.setToolTip(tip)

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.Type.Enter:
            tip = self._tips.get(obj)
            if tip:
                self.statusBar().showMessage(tip)
        return super().eventFilter(obj, ev)

    # ---- widget builders ------------------------------------------------------
    def _line(self, key: str) -> QLineEdit:
        w = QLineEdit(str(load_config().get(key, "")))
        self._register(w, gui_data.TIPS.get(key, ""))
        self._fields[key] = w
        return w

    def _spin(self, key: str) -> QSpinBox:
        lo, hi, step = gui_data._SPIN_INT[key]
        w = QSpinBox()
        w.setRange(lo, hi)
        w.setSingleStep(step)
        w.setValue(int(load_config().get(key, lo)))
        self._register(w, gui_data.TIPS.get(key, ""))
        self._fields[key] = w
        return w

    def _dspin(self, key: str) -> QDoubleSpinBox:
        lo, hi, step = gui_data._SPIN_FLOAT[key]
        w = QDoubleSpinBox()
        w.setRange(lo, hi)
        w.setSingleStep(step)
        w.setDecimals(2)
        w.setValue(float(load_config().get(key, lo)))
        self._register(w, gui_data.TIPS.get(key, ""))
        self._fields[key] = w
        return w

    def _listarea(self, placeholder: str) -> QPlainTextEdit:
        w = QPlainTextEdit()
        w.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        w.setPlaceholderText(placeholder)
        w.setFixedHeight(120)
        return w

    # ---- engine selection -------------------------------------------------------
    def _engine(self) -> str:
        for key, btn in self._engine_btns.items():
            if btn.isChecked():
                return key
        return "whisper"

    def _engine_clicked(self) -> None:
        """A user clicked an engine radio: repoint the model slider at that
        engine's models and (un)grey the engine-exclusive options."""
        self._apply_engine(self._engine())

    def _apply_engine(self, engine: str) -> None:
        self.model_custom = None
        if engine == "qwen":
            self.model_slider.setRange(0, len(gui_data.QWEN_RANKS) - 1)
            name = str(load_config().get("qwen_model", "0.6b"))
            rank, fallback = gui_data._qwen_rank_of(name), 0
        else:
            self.model_slider.setRange(0, len(gui_data.MODEL_RANKS) - 1)
            name = str(load_config().get("model_name", "small.en"))
            rank, fallback = gui_data._rank_of(name), len(gui_data.MODEL_RANKS) // 2
        self.model_slider.setValue(rank if rank is not None else fallback)
        # Set AFTER setValue: the valueChanged handler clears model_custom,
        # so a custom (off-slider) model name would be wiped otherwise.
        self.model_custom = name if rank is None else None
        self._set_whisper_only(engine == "whisper")
        self._refresh_model_label()
        self._update_download_btn()

    def _set_whisper_only(self, enabled: bool) -> None:
        """Grey out the options the Qwen engine doesn't understand (their
        saved values are kept — they simply don't apply while Qwen runs)."""
        suffix = ("" if enabled else " " + self.tr(
            "Whisper engine only — not used while Qwen3-ASR is selected."))
        for widget, base_tip in self._whisper_only:
            widget.setEnabled(enabled)
            tip = base_tip + suffix
            self._tips[widget] = tip
            widget.setToolTip(tip)

    def _model_ready(self, name: str) -> bool:
        """Is this model fully cached — checked per the selected engine."""
        if self._engine() == "qwen":
            return gui_system._qwen_available(name)
        return gui_system._model_available(name)

    # ---- model picker: notched slider + availability + download ----------------
    def _slider_moved(self, _value: int) -> None:
        """A notch was picked: it is one of the standard models again."""
        self.model_custom = None
        self._refresh_model_label()
        self._update_download_btn()

    def _selected_model(self) -> str:
        if self.model_custom is not None:
            return self.model_custom
        if self._engine() == "qwen":
            return gui_data._qwen_at(self.model_slider.value())
        return gui_data._model_name_at(self.model_slider.value(), self._selected_lang())

    def _selected_lang(self) -> str:
        return gui_data._lang_code(self.lang_combo.currentText())

    def _refresh_model_label(self) -> None:
        """The line under the slider: the model name for the current notch
        (language-aware) plus its download state."""
        if self._download is not None and self._download.running:
            self.model_label.setText(self.tr("Downloading and validating model…"))
            return
        if self.model_custom is not None:
            self.model_label.setText(self.tr(
                "Currently set to '{m}' (not on this slider — moving the slider "
                "switches to the standard models).").format(m=self.model_custom))
            return
        if self._engine() == "qwen":
            name = gui_data._qwen_at(self.model_slider.value())
            size = gui_data._qwen_size(name)
            base = self.tr("Qwen3-ASR {n}").format(n=name) + (f"  ({size})" if size else "")
        else:
            name = gui_data._model_name_at(self.model_slider.value(), self._selected_lang())
            size = gui_data._model_size(name)
            base = name + (f"  ({size})" if size else "")
        if self._model_ready(name):
            self.model_label.setText(base + " — " + self.tr("cached locally ✓"))
        else:
            self.model_label.setText(
                base + " — " + self.tr("not downloaded (press Download)"))
        if self._engine() == "qwen" and not gui_system._qwen_extra_installed():
            self.model_label.setText(
                self.model_label.text() + "  " + self.tr(
                    "Note: the [qwen] extra is not installed in this "
                    "environment — engine=qwen needs it (`pip install "
                    "type-as-you-speak[qwen]`). Download pre-fetches the "
                    "weights either way."))

    def _model_lang_sync(self) -> None:
        """Language changed: the current notch now stands for its
        multilingual twin (same size class, right language) — just say so
        and refresh the label/button. Qwen has no .en twins — the same
        `language` setting is mapped to a Qwen language name (or
        auto-detect) at transcribe time, so there is nothing to sync."""
        if self._engine() != "whisper":
            self._refresh_model_label()
            self._update_download_btn()
            return
        lang = self._selected_lang()
        en, ml = gui_data.MODEL_RANKS[self.model_slider.value()]
        if lang not in ("auto", "en", "") and en != ml:
            self.model_custom = None
            native = next((n for c, n, _f in gui_data.LANGUAGES if c == lang), lang)
            state = self.tr("downloaded") if gui_system._model_available(ml) \
                else self.tr("not downloaded yet — press Download")
            self.statusBar().showMessage(self.tr(
                "{e} is English-only — using {m} for {n} ({state}).").format(
                e=en, m=ml, n=native, state=state))
        self._refresh_model_label()
        self._update_download_btn()

    def _update_download_btn(self) -> None:
        name = self._selected_model()
        self.dl_btn.setEnabled(True)
        if self._download is not None and self._download.running:
            self.dl_btn.setText(self.tr("Cancel download"))
        elif self._repair_model == name and not Path(name).is_dir():
            self.dl_btn.setText(self.tr("Repair download"))
        elif self._model_ready(name):
            self.dl_btn.setText(self.tr("Download / verify"))
        else:
            self.dl_btn.setText(self.tr("Download"))

    def _download_clicked(self) -> None:
        if self._download is not None and self._download.running:
            self._download.cancel()
            self.dl_btn.setEnabled(False)
            return
        name = self._selected_model()
        if not name:
            return
        force = self._repair_model == name and not Path(name).is_dir()
        self._dl_name = name
        job = ModelDownload(self, engine=self._engine())
        self._download = job
        job.finished.connect(self._download_finished)
        self.model_label.setText(self.tr("Downloading and validating model…"))
        self.dl_btn.setText(self.tr("Cancel download"))
        job.start(name, force=force)

    def _download_finished(self, outcome: str, exit_code: int) -> None:
        job = self._download
        self._download = None
        self._log_download(outcome, exit_code)
        if job is not None:
            job.deleteLater()
        if outcome == "ready":
            self._repair_model = None
            self._refresh_model_label()
            self.statusBar().showMessage(
                self.tr("Model downloaded and validated for offline use.")
            )
        else:
            if outcome == "validation-failed":
                self._repair_model = self._dl_name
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
        self._update_download_btn()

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
        super().closeEvent(event)

    # ---- session control -----------------------------------------------------
    # These are plain methods on the window (not the panel) so callers and tests
    # can patch ``SettingsWindow._tays``; the shared StatusPanel drives itself
    # through the window's instances of them.
    def _tays(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", *args],
            capture_output=True, text=True, timeout=30,
            env=privacy.python_environment())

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
            caption = (self.tr("● Listening — {m} on {d} (pid {p})")
                       if st.get("state") == "listening"
                       else self.tr("● Preparing — {m} on {d} (pid {p}"))
            line = caption.format(m=model, d=on, p=st.get("pid"))
            # The running session keeps the device it STARTED with; a config
            # change applies to the next session. Say so, or the bar and the
            # radio buttons look out of sync.
            if st.get("strict_offline") is True and st.get("network_guard") is True:
                line += " — " + self.tr("strict offline active")
            elif st.get("strict_offline") is False:
                line += " — " + self.tr("strict offline disabled")
            else:
                line += " — " + self.tr("privacy status unknown — restart dictation")
            if load_config()["strict_offline"] != st.get("strict_offline"):
                line += " — " + self.tr("privacy setting changed; stop and restart to apply")
            cfg_dev = str(load_config().get("device", "auto"))
            if cfg_dev != dev:
                line += "  " + self.tr("(configured: {c} — applies to the next session)").format(c=cfg_dev)
            return line
        cpu = st.get("cpu")
        extra = f" — {cpu}" if cpu and dev in ("cpu", "auto") else ""
        return self.tr("● Stopped — {m} (device: {d}{x})").format(m=model, d=dev, x=extra)

    def _model_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Model & device"))
        f = QFormLayout(g)

        # engine first: it decides what the model slider means (Whisper notches
        # vs Qwen3-ASR sizes) and which options apply
        self._engine_btns: dict[str, QRadioButton] = {}
        self._engine_group = QButtonGroup(self)
        eng_row = QHBoxLayout()
        for key, label, tip in (
            ("whisper", self.tr("Whisper (default)"), gui_data.TIPS["engine_whisper"]),
            ("qwen", self.tr("Qwen3-ASR"), gui_data.TIPS["engine_qwen"]),
        ):
            rb = QRadioButton(label)
            self._register(rb, tip)
            self._engine_group.addButton(rb)
            self._engine_btns[key] = rb
            rb.clicked.connect(self._engine_clicked)
            eng_row.addWidget(rb)
        eng_row.addStretch(1)
        f.addRow(self.tr("Engine:"), eng_row)
        eng_cfg = str(load_config().get("engine", "whisper"))
        self._engine_btns[eng_cfg if eng_cfg in self._engine_btns else "whisper"
                          ].setChecked(True)

        # language: it decides which model family the slider means
        # (.en vs multilingual on Whisper; the same setting maps to a
        # language name on Qwen — auto-detect when it can't be mapped)
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        self._register(self.lang_combo, gui_data.TIPS["language"])
        self.lang_combo.addItems(
            ["🌐 Auto-detect" if c == "auto" else f"{flag} {native} ({c})"
             for c, native, flag in gui_data.LANGUAGES])
        self.lang_combo.currentTextChanged.connect(
            lambda _t: (self._update_download_btn(), self._model_lang_sync()))
        self._fields["language"] = self.lang_combo
        f.addRow(self.tr("Language:"), self.lang_combo)

        offline = QCheckBox(self.tr("Strict offline dictation"))
        offline.setToolTip(self.tr(
            "Block direct Internet access during dictation and require downloaded models. "
            "Model downloads remain available here and during setup. No cloud dictation "
            "service currently exists. Save, then stop/restart dictation to apply."))
        self._fields["strict_offline"] = offline
        f.addRow(offline)
        if "DICTATE_STRICT_OFFLINE" in os.environ:
            offline.setEnabled(False)
            override = QLabel(self.tr("Privacy is controlled by DICTATE_STRICT_OFFLINE for this process."))
            override.setWordWrap(True)
            f.addRow(override)

        # model: a notched slider, smallest → largest
        self.model_slider = QSlider(Qt.Orientation.Horizontal)
        self.model_slider.setRange(0, len(gui_data.MODEL_RANKS) - 1)
        self.model_slider.setPageStep(1)
        self.model_slider.setSingleStep(1)
        self.model_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.model_slider.setTracking(False)
        self.model_slider.valueChanged.connect(self._slider_moved)
        self.model_custom: str | None = None   # set: a model not on the slider
        self._register(self.model_slider, gui_data.TIPS["model_name"])
        self._fields["model_name"] = self.model_slider

        self.dl_btn = QPushButton(self.tr("Download"))
        self.dl_btn.setToolTip(self.tr(
            "Download the model at the current notch (stored in the Hugging "
            "Face cache). Download before starting strict offline dictation."))
        self.dl_btn.clicked.connect(self._download_clicked)
        self.model_label = QLabel("")
        self.model_label.setWordWrap(True)
        mh = QHBoxLayout()
        mh.addWidget(self.model_slider, 1)
        mh.addWidget(self.dl_btn)
        f.addRow(self.tr("Model size:"), mh)
        f.addRow("", self.model_label)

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
            cuda_tip = self.tr("No usable GPU with the installed CTranslate2 "
                               "build (it's a CPU-only wheel).")
            rocm_tip = cuda_tip
        elif nv and amd:
            cuda_tip = gui_data.TIPS["device"]
            rocm_tip = self.tr("A CUDA build is active on this machine — "
                               "install CTranslate2's ROCm wheel to use the "
                               "AMD GPU.")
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
            ("cuda", self.tr("GPU — CUDA (NVIDIA)"), cuda_tip, cuda_ok),
            ("rocm", self.tr("GPU — ROCm (AMD)"), rocm_tip, rocm_ok),
            ("cpu", self.tr("CPU"), gui_data.TIPS["device"], True),
        ]
        dev_row = QHBoxLayout()
        for key, label, tip, ok in options:
            rb = QRadioButton(label)
            rb.setEnabled(ok)
            self._register(rb, tip if ok else tip + " "
                           + self.tr("Unavailable on this machine."))
            self._dev_group.addButton(rb)
            self._dev_btns[key] = rb
            dev_row.addWidget(rb)
        target = (dev_cfg if dev_cfg in self._dev_btns
                  and self._dev_btns[dev_cfg].isEnabled() else "auto")
        self._dev_btns[target].setChecked(True)
        f.addRow(self.tr("Device:"), dev_row)
        # ROCm is a Whisper (CTranslate2) option; the Qwen engine runs on
        # CUDA or CPU (device = auto|cpu).
        self._whisper_only.append(
            (self._dev_btns["rocm"], gui_data.TIPS["device_rocm"]))

        cpu_spin = self._spin("cpu_threads")
        f.addRow(self.tr("CPU threads:"), cpu_spin)
        self._whisper_only.append((cpu_spin, gui_data.TIPS["cpu_threads"]))

        self._refresh_model_label()
        self._update_download_btn()
        return g

    def _timing_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Typing & pacing"))
        f = QFormLayout(g)
        f.addRow(self.tr("Type speed (ms/key):"), self._spin("type_ms"))
        f.addRow(self.tr("Commit lag (s):"), self._dspin("commit_lag_s"))
        f.addRow(self.tr("Transcribe every (s):"), self._dspin("transcribe_every_s"))
        f.addRow(self.tr("Stop after silence (s — 0 = off):"),
                 self._dspin("silence_timeout_s"))
        return g

    def _audio_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Background audio while dictating"))
        f = QFormLayout(g)
        f.addRow(self.tr("Reduce background volume to (% — 0 = mute):"),
                 self._spin("duck_volume_pct"))
        f.addRow(self.tr("Fade time (ms):"), self._spin("duck_ramp_ms"))
        return g

    def _desktop_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Desktop"))
        f = QFormLayout(g)
        w = QCheckBox(self.tr("Show the system tray icon (and at login)"))
        w.setChecked(bool(load_config().get("tray_visible", True)))
        self._register(w, gui_data.TIPS["tray_visible"])
        self._fields["tray_visible"] = w
        f.addRow(w)
        return g

    def _decode_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Decode stability"))
        f = QFormLayout(g)
        ngram = self._spin("no_repeat_ngram_size")
        f.addRow(self.tr("No-repeat N-gram size (0 = off):"), ngram)
        self._whisper_only.append((ngram, gui_data.TIPS["no_repeat_ngram_size"]))
        w = QCheckBox(self.tr("Condition on previous text"))
        w.setChecked(bool(load_config().get("condition_on_previous_text", False)))
        self._register(w, gui_data.TIPS["condition_on_previous_text"])
        self._fields["condition_on_previous_text"] = w
        self._whisper_only.append((w, gui_data.TIPS["condition_on_previous_text"]))
        f.addRow(w)
        return g

    # ---- corrections: one editor per list + one optional file ----------------
    def _default_file_for(self, key: str) -> str:
        """The natural home for a list file (next to the settings file) —
        offered in the field when the config has no entry yet, so there is
        always a visible, sensible path; saving with it creates the file."""
        name = {"hotwords_file": "hotwords.txt",
                "hallucination_tails_file": "hallucination-tails.txt"}.get(
            key, key + ".txt")
        return str(user_config_path().parent / name)

    def _file_row(self, key: str, browse_title: str) -> QHBoxLayout:
        """[path] [Browse…] [Open in editor] — where the list is kept."""
        cfg = str(load_config().get(key, "")).strip() or self._default_file_for(key)
        w = QLineEdit(cfg)
        self._register(w, gui_data.TIPS[key])
        self._fields[key] = w
        hf = QHBoxLayout()
        hf.addWidget(w, 1)
        browse = QPushButton(self.tr("Browse…"))
        browse.clicked.connect(lambda: self._browse_file(key, browse_title))
        editor = QPushButton(self.tr("Open in editor"))
        editor.clicked.connect(lambda: self._open_file(w.text()))
        hf.addWidget(browse)
        hf.addWidget(editor)
        return hf

    def _effective_list(self, list_key: str, file_key: str) -> list[str]:
        """The list that's actually in effect: the inline settings value plus
        the file, deduped (first occurrence wins) — the same combination the
        engine uses, so the editor shows exactly what's active."""
        cfg = load_config()
        inline = cfg.get(list_key, "")
        if isinstance(inline, str):
            entries = [e.strip() for e in re.split(r"[,;]", inline) if e.strip()]
        else:
            entries = [str(e).strip() for e in inline if str(e).strip()]
        p = str(cfg.get(file_key, "")).strip()
        if not p:
            # No entry in the config yet: if the natural home file exists,
            # that's clearly the intended list — show it (Save wires it up).
            cand = self._default_file_for(file_key)
            if Path(cand).expanduser().is_file():
                p = cand
        if p:
            try:
                text = Path(p).expanduser().read_text(encoding="utf-8")
                for line in text.splitlines():
                    e = line.split("#", 1)[0].strip()
                    if e:
                        entries.append(e)
            except OSError:
                pass  # missing file: inline value only
        seen, out = set(), []
        for e in entries:
            k = e.casefold()
            if k not in seen:
                seen.add(k)
                out.append(e)
        return out

    def _corrections_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Corrections"))
        f = QFormLayout(g)

        self.hw_area = self._listarea(self.tr("One word or phrase per line…"))
        self._register(self.hw_area, gui_data.TIPS["hotwords"])
        f.addRow(self.tr("Hotwords\nwords it should hear right:"), self.hw_area)
        self._whisper_only.append((self.hw_area, gui_data.TIPS["hotwords"]))
        hw_row = self._file_row("hotwords_file",
                                self.tr("Choose a hotwords file"))
        f.addRow(self.tr("Hotwords file:"), hw_row)
        # The hotwords row's inner widgets are greyed with the editor (the
        # Qwen engine has no hotwords — it uses the sentence context).
        for w in hw_row.findChildren(QWidget):
            if isinstance(w, (QLineEdit, QPushButton)):
                self._whisper_only.append((w, gui_data.TIPS["hotwords_file"]))

        self.tails_area = self._listarea(self.tr("One phrase per line…"))
        self._register(self.tails_area, gui_data.TIPS["hallucination_tails"])
        f.addRow(self.tr("Tails\nphrases to strip off the end:"), self.tails_area)
        f.addRow(self.tr("Tails file:"), self._file_row("hallucination_tails_file",
                                    self.tr("Choose a tails file")))
        return g

    def _load_areas(self) -> None:
        self.hw_area.setPlainText(
            "\n".join(self._effective_list("hotwords", "hotwords_file")))
        self.tails_area.setPlainText(
            "\n".join(self._effective_list("hallucination_tails",
                                           "hallucination_tails_file")))

    def _browse_file(self, key: str, title: str) -> None:
        start = str(self._fields[key].text()).strip() or str(Path.home())
        p = QFileDialog.getOpenFileName(self, title, start,
                                        self.tr("Text files (*.txt);;All files (*)"))
        if p:
            self._fields[key].setText(p[0])

    # ---- values <-> widgets ----------------------------------------------------
    def _value_for(self, key: str, widget: QWidget):
        if isinstance(widget, QSlider):
            return self._selected_model()
        if isinstance(widget, QComboBox):
            text = widget.currentText().strip()
            if key == "language":
                return gui_data._lang_code(text)
            return text
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QPlainTextEdit):
            return [line.strip() for line in widget.toPlainText().splitlines() if line.strip()]
        if isinstance(widget, QDoubleSpinBox):
            return round(widget.value(), 2)
        if isinstance(widget, QSpinBox):
            return widget.value()
        return widget.text().strip()

    def _set_widget(self, key: str, widget: QWidget, value) -> None:
        if isinstance(widget, QSlider):
            if self._engine() == "qwen":
                rank, fallback = gui_data._qwen_rank_of(str(value)), 0
            else:
                rank = gui_data._rank_of(str(value))
                fallback = len(gui_data.MODEL_RANKS) // 2
            widget.setValue(rank if rank is not None else fallback)
            # set AFTER setValue: the valueChanged handler clears model_custom,
            # so the custom note would be wiped immediately otherwise
            self.model_custom = None if rank is not None else str(value)
            self._refresh_model_label()
            return
        if isinstance(widget, QComboBox):
            if key == "model_name":
                widget.setEditText(str(value))
                return
            if key == "language":
                disp = gui_data._lang_display(str(value))
                widget.setEditText(disp or str(value))
                return
            widget.setEditText(str(value))
            return
        if isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))
            return
        if isinstance(widget, QPlainTextEdit):
            widget.setPlainText("\n".join(value) if isinstance(value, list)
                                else str(value))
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

    def reload(self) -> None:
        """Refresh every widget from the current config (file + defaults)."""
        cfg = load_config()
        engine = str(cfg.get("engine", "whisper"))
        if engine in self._engine_btns:
            self._engine_btns[engine].setChecked(True)
        file_keys = ("hotwords_file", "hallucination_tails_file")
        for key, widget in self._fields.items():
            if key == "model_name":
                continue  # _apply_engine below owns the slider + model_custom
            if key in cfg:
                value = cfg[key]
                if key in file_keys and not str(value).strip():
                    # keep the sensible default entry (next to the settings)
                    # rather than showing an empty path
                    value = self._default_file_for(key)
                self._set_widget(key, widget, value)
        self._set_device(str(cfg.get("device", "auto")))
        self._load_areas()
        self._apply_engine(engine)   # slider + model_custom + greyed options
        self.statusBar().showMessage(self.tr("Settings reloaded from config."))

    # ---- save / revert / open ---------------------------------------------------
    def save(self) -> None:
        path = user_config_path()

        # Resolve the correction lists first: the editor's content goes to the
        # file when a path is set (and the inline copy is cleared, so the list
        # lives in exactly one place), otherwise it stays in the settings.
        lists = []
        for file_key, area in (("hotwords_file", self.hw_area),
                               ("hallucination_tails_file", self.tails_area)):
            p = str(self._fields[file_key].text()).strip()
            lines = [e.strip() for line in area.toPlainText().splitlines()
                     for e in re.split(r"[,;]", line) if e.strip()]
            lists.append((Path(p).expanduser() if p else None, lines))
        (hw_target, hw_lines), (tl_target, tl_lines) = lists

        # Write the list files first, before the config points at them: if a
        # file cannot be written, the save is aborted and the config is left
        # untouched, so it never references a file that does not exist and the
        # inline copy is not cleared out from under the user.
        try:
            for target, lines in ((hw_target, hw_lines), (tl_target, tl_lines)):
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                body = "\n".join(lines) + ("\n" if lines else "")
                if target.is_file():
                    # Keep the file's header comments (what the file is for,
                    # how to read it) — a GUI Save must not strip them.
                    try:
                        header = []
                        for line in target.read_text(encoding="utf-8").splitlines():
                            if line.strip().startswith("#") or not line.strip():
                                header.append(line)
                            else:
                                break
                        if header:
                            body = "\n".join(header) + "\n" + body
                    except OSError:
                        pass
                target.write_text(body, encoding="utf-8")
        except Exception as e:
            QMessageBox.critical(self, self.tr("Save failed"),
                                 self.tr("Could not write the corrections file: "
                                         "{e}").format(e=e))
            return

        try:
            if path.is_file():
                doc = tomlkit.parse(path.read_text(encoding="utf-8"))
            else:
                # No file yet: seed the full sample (all keys, with comments),
                # then apply the values below.
                doc = tomlkit.parse(cli._sample_config_text())
            engine = self._engine()
            for key, widget in self._fields.items():
                if key == "strict_offline" and "DICTATE_STRICT_OFFLINE" in os.environ:
                    continue
                if key == "model_name" and engine == "qwen":
                    # The slider is on the Qwen notches — don't let a Qwen
                    # size overwrite the saved Whisper model.
                    continue
                doc[key] = self._value_for(key, widget)
            doc["engine"] = engine
            if engine == "qwen":
                doc["qwen_model"] = self._selected_model()
                if "model_name" not in doc:
                    doc["model_name"] = load_config()["model_name"]
            elif "qwen_model" not in doc:
                doc["qwen_model"] = str(load_config().get("qwen_model", "0.6b"))
            doc["device"] = self._device_value()
            doc["hotwords"] = "" if hw_target else ",".join(hw_lines)
            doc["hallucination_tails"] = [] if tl_target else list(tl_lines)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(tomlkit.dumps(doc), encoding="utf-8")
        except Exception as e:
            QMessageBox.critical(self, self.tr("Save failed"),
                                 self.tr("Could not write {p}:").format(p=path) + f"\n{e}")
            return
        self.statusBar().showMessage(
            self.tr("Saved to {p} — applies to the next session.").format(p=str(path)))
        self._apply_tray_visible()

    def _launch_tray(self) -> None:
        """Start the tray icon in the background. A no-op if one is already
        running (the tray.pid lock in cmd_tray refuses the second launch
        cleanly), so this is safe to call unconditionally."""
        subprocess.run(
            [sys.executable, "-m", "type_as_you_speak", "tray", "--detach"],
            capture_output=True, timeout=30,
            env=privacy.python_environment())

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
                self, self.tr("Tray icon"),
                self.tr("Saved to config, but the tray icon could not be "
                        "started/stopped: {e}").format(e=e))
            return
        self.statusBar().showMessage(
            self.tr("Tray icon: {s} (applied now)").format(
                s="on" if visible else "off"), 4000)

    def _open_config_file(self) -> None:
        self._open_file(str(user_config_path()))

    def _open_file(self, path: str) -> None:
        if not path or not Path(path).is_file():
            QMessageBox.information(self, self.tr("Open"), self.tr("No such file."))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).expanduser())))


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = SettingsWindow()
    # Size the window to its content — with the compact tabs a fixed size
    # leaves an empty band at the bottom.
    win.adjustSize()
    win.show()
    return app.exec()
