# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The settings window's two hand-built pages (issue #545 split of gui_settings).

ModelPage and CorrectionsPage carry builder bodies moved verbatim out of
gui_settings. They follow the gui_pages pattern (one page widget per tab)
with one deliberate deviation: these pages take the window as ``owner``,
because their builders register widgets for context help (``_register``)
and wire the window's lifecycle methods to their signals — the
connections resolve through the window, which routes them to the
lifecycle controller (#701). Since #701 the builders only BUILD widgets:
the lifecycle state they used to establish during construction (the
engine selection, the input-device enumeration, the model row's first
paint) applies from SettingsWindow.__init__ once the controller exists.

The owner contract has two halves, both structural:

* **Mirror** — every attribute a builder assigns (``self._eng_btns = ...``,
  ``self.lang_combo = ...``) is also set on the window, so reload/save,
  the lifecycle controller and the monitor keep finding the same widgets
  under the window's names. The registries (``_fields``,
  ``_scope_widgets``) are the window's objects, shared not copied.
* **Delegate** — attribute reads the page does not define (``self._register``,
  ``self._download_clicked``, ...) resolve to the owner's bound methods, so
  signal connections hold the window exactly as they did before the split.

Nothing reads a page's copies after construction: the window is the single
source of truth for widget state; the mirrors are name bindings to the same
objects, not duplicates.
"""

import os
import weakref

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import (
    cleanup_model,
    gpus,
    gui_card,
    gui_data,
    gui_system,
    gui_spacing,
    gui_vendors,
    gui_wave,
    status,
)
from .config import DEVICE_VALUES, load_config
from .gui_pages import spin_box


class _MutedLabel(QLabel):
    """A secondary line in the style's hint grey: the WindowText role is
    re-copied from the palette's PlaceholderText role on every scheme
    change, so the label follows the palette instead of snapshotting it at
    build — a snapshot leaves the old scheme's ink on the new scheme's face
    (the illegible text of the #830 report). The copy reads the app palette
    (the one source of the roles, gui_wave) rather than the inherited
    value: a hidden or parentless label, and the emission order against
    other restylers, would otherwise hand it a stale inheritance."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._follow_hint_grey()
        gui_wave.scheme_changed.connect(self._on_scheme_changed)

    def _on_scheme_changed(self, _scheme: object) -> None:
        """Bound-method follow (#922): a lambda closure would hold every
        hint label alive for the app's lifetime."""
        self._follow_hint_grey()

    def _follow_hint_grey(self) -> None:
        """Read the token table (the one source of the roles, gui_wave),
        not the app palette: the app palette is re-worn by the bridge's own
        restiler, and copying it here races that emission — a label that
        re-wears first takes the old scheme's grey onto the new scheme's
        face (#1208). The token table is correct the moment the scheme
        moves, whatever the emission order."""
        pal = self.palette()
        pal.setColor(
            QPalette.ColorRole.WindowText,
            QColor(gui_wave.current_palette()["muted"]),
        )
        self.setPalette(pal)


def _muted_label(text: str) -> QLabel:
    """A secondary line in the style's hint grey: readable in both
    schemes without a stylesheet to re-apply on a scheme change (the
    PlaceholderText palette role follows the style), and not merely
    disabled — it is chrome that stays valid, not a control you lost."""
    return _MutedLabel(text)


def _layout_widgets(layout) -> list[QWidget]:
    """Every widget in a layout tree, descending into nested sub-layouts.
    The file row's buttons sit one level below the path field (#1077), so a
    scope walk has to follow them through the sub-layout instead of stopping
    at the top-level items."""
    out: list[QWidget] = []
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            out.append(widget)
        sub = item.layout()
        if sub is not None:
            out.extend(_layout_widgets(sub))
    return out


class _OwnerPage(QWidget):
    """A page that builds itself against a window owner (see module docstring).

    Pages start parented to the owner by default: every page of the window
    must be parented from construction (Qt 6.12 tears down parentless pages
    at interpreter shutdown and crashes on the deletion walk).
    """

    # Attributes set here are page plumbing, never mirrored to the owner.
    _MIRROR_EXCLUDE = frozenset({"_owner", "_fields", "_scope_widgets"})

    def __init__(self, owner, parent: QWidget | None = None) -> None:
        super().__init__(owner if parent is None else parent)
        self._owner = owner
        self._fields = owner._fields
        self._scope_widgets = owner._scope_widgets

    def __setattr__(self, name: str, value) -> None:
        super().__setattr__(name, value)
        owner = self.__dict__.get("_owner")
        if owner is not None and name not in _OwnerPage._MIRROR_EXCLUDE:
            setattr(owner, name, value)

    def __getattr__(self, name: str):
        owner = self.__dict__.get("_owner")
        if owner is not None:
            try:
                return getattr(owner, name)
            except AttributeError:
                pass
        raise AttributeError(
            f"{type(self).__name__!r} object has no attribute {name!r}"
        )


class _SchemeWatcher(QObject):
    """#922: the tracked receiver for a page's bridge connection. The
    page classes mirror and delegate every attribute onto their owner,
    and PySide's receiver tracking for a bound page method confuses that
    mirroring — the owner's next signal-to-signal connect then fails. A
    plain child QObject carries the connection instead: no mirroring to
    confuse, the page held only weakly, and the watcher dies with its
    page parent so the connection cannot outlive it."""

    def __init__(self, page: QWidget) -> None:
        super().__init__(page)
        self._page = weakref.ref(page)

    def on_scheme_changed(self, _scheme: object) -> None:
        page = self._page()
        if page is not None:
            page._on_scheme_page()


class ModelPage(_OwnerPage):
    """The Model & device page: engine radios, model picker, download row,
    model-language sync, install row and the input-device picker."""

    def __init__(self, owner, parent: QWidget | None = None) -> None:
        super().__init__(owner, parent)
        mf = QFormLayout(self)
        gui_spacing.space_margins(mf)
        gui_spacing.space_form(mf)
        self._model_rows(mf)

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
        # (radio, engine) per row: the vendor logo rides the radio's icon
        # (#750), regenerated when the colour scheme changes. The device
        # row's marked options join the same list shape (#1058); it fills
        # in the device section below, after the engines' first bake.
        self._eng_logos: list[tuple[QRadioButton, str]] = []
        self._dev_logos: list[tuple[QRadioButton, str]] = []
        # One row per engine: the names differ enough in length that a
        # single horizontal row left ragged gaps between the radios, and
        # each engine's trade-off was hidden in its hover tip. Every row
        # now carries the radio plus a short muted line, so the whole
        # choice reads at a glance. The radios are the whole engine
        # surface - only registered engines can be picked, so an unknown
        # engine can never be chosen into existence.
        eng_col = QVBoxLayout()
        # The order is a rule, not an accident (maintainer, 2026-12-27,
        # #692): the default engine leads the list; a promoted engine
        # sits right behind it. Cohere is second while whisper is the
        # default — if #692's decision makes Cohere the default, it
        # leads and whisper drops to second, and the setup/packaging
        # default references move with it.
        for name, text, blurb, tip_key in (
            (
                "whisper",
                self.tr("Whisper"),
                self.tr("default · no extra deps · CPU-friendly"),
                "engine_whisper",
            ),
            (
                "cohere",
                self.tr("Cohere Transcribe"),
                self.tr("quiet on silence · 14 languages"),
                "engine_cohere",
            ),
            (
                "granite",
                self.tr("Granite Speech"),
                self.tr("accuracy · 7 languages"),
                "engine_granite",
            ),
            (
                "parakeet",
                self.tr("Parakeet"),
                self.tr("accuracy · 25 languages"),
                "engine_parakeet",
            ),
        ):
            rb = QRadioButton(text)
            self._register(rb, gui_data.TIPS[tip_key])
            self._eng_group.addButton(rb)
            self._eng_btns[name] = rb
            self._eng_logos.append((rb, name))
            line = QHBoxLayout()
            line.addWidget(rb)
            # The blurb is part of its engine's field, not a separate
            # surface (#824): registered with the same tip and the engine's
            # name as the heading, so hovering the row's biggest text target
            # never leaves the Help panel on the previous field.
            blurb_lbl = _muted_label(blurb)
            self._register(blurb_lbl, gui_data.TIPS[tip_key], title=text)
            line.addWidget(blurb_lbl)
            line.addStretch(1)
            eng_col.addLayout(line)
        # (The engine selection from the config applies after construction,
        # once the window's lifecycle controller exists — #701; reload()
        # re-applies it from the config regardless.)
        self._set_vendor_logos()
        self._scheme_watcher = _SchemeWatcher(self)
        gui_wave.scheme_changed.connect(self._scheme_watcher.on_scheme_changed)
        eng_label = QLabel(self.tr("Engine:"))
        self._register(eng_label, gui_data.TIPS["engine"], title=self.tr("Engine"))
        f.addRow(eng_label, eng_col)
        # (The reason row that used to live here is gone: what granite
        # handles itself, and the extra it needs, is the granite radio's
        # own hover tip now — issue #274 step 5.)

        # language: the row is the ACTIVE engine's matrix, not a whisper-
        # only knob (user walk, 2026-12-27): whisper decides the model
        # family with it (.en vs multilingual) and gets every code; cohere
        # takes the code its API accepts; granite/parakeet accept no hint
        # at all and show only auto-detect. The lifecycle rebuild swaps
        # the items on engine switch; the value lives per engine in the
        # window's _lang_values, so one engine's choice never leaks into
        # another (auto-detect stays the torch engines' default).
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        self._register(self.lang_combo, gui_data.TIPS["language"])
        self.lang_combo.addItems(
            [
                gui_data.lang_item(c, native, flag)
                for c, native, flag in gui_data.LANGUAGES
            ]
        )
        # the lambda drops the signal's text: _model_lang_sync reads the
        # current selection from the combo itself, and the window's
        # lifecycle delegates are variadic — PySide6 cannot adapt an
        # argument count through them, so the connection must not hand
        # the signal's argument to a zero-argument method (same wiring
        # shape as the toggled lambdas below; #701).
        self.lang_combo.currentTextChanged.connect(
            lambda _text: self._model_lang_sync()
        )
        self._fields["language"] = self.lang_combo
        # Scope declaration (#752): the language row is whisper's matrix
        # plus Cohere's API set — the registry (config.ENGINE_SCOPE) holds
        # the exact engines; the lifecycle rebuild swaps the items.
        self._scope_widgets.append(("language", self.lang_combo))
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
        # #992: the designed register — the one styling language — on the
        # model row's raised controls.
        gui_card.style_plain_button(self.install_btn)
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
        # (The install tail's state lives on the lifecycle controller,
        # which owns it — #701.)
        iw = QHBoxLayout()
        iw.addWidget(self.install_btn)
        iw.addWidget(self.install_progress, 1)
        f.addRow(self.install_label, iw)
        f.addRow("", self.install_status)
        # #990's consistency directive: the Install system tools button
        # carries the same callout row as Download — the slot beside
        # that control, the same treatment, the tooling-harness language
        # when the guidance points here.
        self.callout_install = QLabel("")
        self.callout_install.setTextFormat(Qt.TextFormat.PlainText)
        self.callout_install.setWordWrap(True)
        self.callout_install.setVisible(False)
        gui_card.style_callout_label(self.callout_install)
        self._register(
            self.callout_install,
            gui_data.TIPS["first_run_guidance"],
            title=self.tr("First-run guidance"),
        )
        f.addRow("", self.callout_install)

        # model: a notched slider, smallest → largest
        self.model_slider = QSlider(Qt.Orientation.Horizontal)
        self.model_slider.setAccessibleName(self.tr("Model size"))
        self.model_slider.setRange(0, len(gui_data.MODEL_RANKS) - 1)
        self.model_slider.setPageStep(1)
        self.model_slider.setSingleStep(1)
        # No tick marks: unlabelled ticks carry no information (the handle
        # snaps per notch and the line under the row names the current
        # one), they only added visual noise (user walk, 2026-12-27).
        self.model_slider.setTracking(False)
        self.model_slider.valueChanged.connect(self._slider_moved)
        # (The custom-model note lives on the lifecycle controller,
        # which owns it — #701.)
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

        # cohere (#690): the slider treatment, unlike granite/parakeet's
        # text — the engine ships two official weights users choose between
        # (the 450M nano and the 2B Transcribe 2), so the notches control
        # something. They follow the engine module's COHERE_MODELS order,
        # smallest → largest. Hidden unless cohere is selected.
        self.cohere_slider = QSlider(Qt.Orientation.Horizontal)
        self.cohere_slider.setAccessibleName(self.tr("Model size"))
        self.cohere_slider.setRange(0, max(len(gui_data._cohere_sizes()) - 1, 0))
        self.cohere_slider.setPageStep(1)
        self.cohere_slider.setSingleStep(1)
        self.cohere_slider.setTracking(False)
        self.cohere_slider.valueChanged.connect(self._cohere_slider_moved)
        self._register(
            self.cohere_slider,
            gui_data.TIPS["cohere_model"],
            title=self.tr("Model size"),
        )
        self.cohere_slider.setVisible(False)
        self._fields["cohere_model"] = self.cohere_slider

        self.dl_btn = QPushButton(self.tr("Download"))
        gui_card.style_plain_button(self.dl_btn)
        # #1025: the help stream, not a native tooltip — the button's old
        # tooltip words moved to the panel (#688: a registered control's
        # panel is its only help surface), and the scan test pins both
        # halves.
        self._register(
            self.dl_btn,
            gui_data.TIPS["model_download"],
            title=self.tr("Download"),
        )
        self.dl_btn.clicked.connect(self._download_clicked)
        # #990's two-step stepper: the plan is visible from the start —
        # Download enabled and Verify greyed until the files complete;
        # after that Download greys out with the done tick (the "Tools
        # installed ✓" precedent) and Verify is the standing re-check
        # (and the post-tools check in the file-check-only case). Both
        # buttons run the one job — it decides download vs verify from
        # the cache — so the automatic validation pipeline is unchanged.
        self.verify_btn = QPushButton(self.tr("Verify"))
        gui_card.style_plain_button(self.verify_btn)
        self.verify_btn.setEnabled(False)
        # #1025: the standing re-check streams too — both buttons run
        # the one job, the cache deciding download vs verify.
        self._register(
            self.verify_btn,
            gui_data.TIPS["model_verify"],
            title=self.tr("Verify"),
        )
        self.verify_btn.clicked.connect(self._download_clicked)
        self.model_label = QLabel("")
        self.model_label.setTextFormat(Qt.TextFormat.PlainText)
        self.model_label.setWordWrap(True)
        mh = QHBoxLayout()
        mh.addWidget(self.model_slider, 1)
        mh.addWidget(self.granite_size_label, 1)
        mh.addWidget(self.parakeet_size_label, 1)
        mh.addWidget(self.cohere_slider, 1)
        mh.addWidget(self.dl_btn)
        mh.addWidget(self.verify_btn)
        f.addRow(self.tr("Model size:"), mh)
        # #990's first-run callout: the highlighted row beside the
        # pointed-at control — one mechanism, one treatment (the token
        # callout styling), the language following the engine choice
        # and the journey state. Hidden until the journey begins; the
        # lifecycle controller owns the content (it owns the guidance
        # rule), the page only hosts the slot.
        self.callout_download = QLabel("")
        self.callout_download.setTextFormat(Qt.TextFormat.PlainText)
        self.callout_download.setWordWrap(True)
        self.callout_download.setVisible(False)
        gui_card.style_callout_label(self.callout_download)
        self._register(
            self.callout_download,
            gui_data.TIPS["first_run_guidance"],
            title=self.tr("First-run guidance"),
        )
        f.addRow("", self.callout_download)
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
        # (The download tail's state lives on the lifecycle controller,
        # which owns it — #701.)
        f.addRow("", self.model_status)

        # device: radio buttons. A vendor option is enabled ONLY when the
        # installed CTranslate2 build can actually use that GPU — hardware
        # alone (lspci) is not enough, e.g. an AMD iGPU with a CUDA build.
        self._dev_btns: dict[str, QRadioButton] = {}
        self._dev_group = QButtonGroup(self)
        dev_cfg = str(load_config().get("device", "auto"))
        # Card detection has one owner (#784, gpus.py): a failed probe is
        # never absence — the radio stays unusable (nothing confirmed) but
        # its tip says detection failed and why, not "unavailable".
        nv_probe = gpus.probe_nvidia()
        amd_probe = gpus.probe_amd()
        nv = nv_probe.name if nv_probe.found else None
        amd = amd_probe.name if amd_probe.found else None
        count = gui_system._gpu_count()
        cuda_ok = nv_probe.found and (count is None or count > 0)
        rocm_ok = (
            amd_probe.found and (count is None or count > 0) and not nv_probe.found
        )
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
        # A probe that failed: the tip names the failure instead of
        # claiming the machine lacks the GPU.
        failed_probe = {
            "cuda": nv_probe.reason
            if nv_probe.state is gpus.ProbeState.UNKNOWN
            else None,
            "rocm": amd_probe.reason
            if amd_probe.state is gpus.ProbeState.UNKNOWN
            else None,
        }
        # #1068: the CPU option names the detected processor — the model
        # name as the system reports it (the status surface's lookup, the
        # same words the status line and tray carry), degrading to the
        # plain word when detection fails. The Auto label states the
        # fallback order the Help entry describes.
        cpu_name = status._cpu_name()
        cpu_vendor = status._cpu_vendor()
        # The row's membership and order are config.DEVICE_VALUES' — the
        # one home for the vocabulary (#1080). This dict carries each
        # option's prose and availability; a vocabulary entry without one
        # fails loudly at build time instead of the row silently drifting.
        device_display: dict[str, tuple[str, str, bool]] = {
            "auto": (self.tr("Auto (GPU first -> CPU)"), gui_data.TIPS["device"], True),
            "cuda": (self.tr("GPU - CUDA (NVIDIA)"), cuda_tip, cuda_ok),
            "rocm": (self.tr("GPU - ROCm (AMD)"), rocm_tip, rocm_ok),
            "cpu": (cpu_name or self.tr("CPU"), gui_data.TIPS["device"], True),
        }
        options: list[tuple[str, str, str, bool]] = [
            (key, *device_display[key]) for key in DEVICE_VALUES
        ]
        dev_row = QVBoxLayout()
        for key, label, tip, ok in options:
            rb = QRadioButton(label)
            rb.setEnabled(ok)
            if ok:
                note = tip
            elif failed_probe.get(key):
                note = (
                    tip
                    + " "
                    + self.tr(
                        "GPU detection failed ({why}) — presence could not be "
                        "confirmed."
                    ).format(why=failed_probe[key])
                )
            else:
                note = tip + " " + self.tr("Unavailable on this machine.")
            self._register(rb, note)
            self._dev_group.addButton(rb)
            self._dev_btns[key] = rb
            if key in gui_vendors.DEVICE_MARKS:
                # The device options' marks (#1058, #1066, #1068, #1073):
                # the Device row reads like the Engine row — the GPU
                # options wear their vendors' silhouettes, auto a processor
                # chip with a sparkle die. The CPU option's mark is
                # vendor-aware: the detected
                # vendor's entry from the CPU list, else the generic
                # chip. A disabled radio still wears its mark — the mark
                # identifies the option, the disabled state is the
                # radio's own dimming and its tip.
                mark = gui_vendors.cpu_mark_name(cpu_vendor) if key == "cpu" else key
                self._dev_logos.append((rb, mark))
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
        # The device radios are built after the engine logos' first bake
        # (#1058): one more pass wears the GPU vendors' marks, and the
        # scheme watcher's hook (#922) re-bakes both rows together.
        self._set_vendor_logos()

        # input device (#431): WHICH capture source dictation listens to —
        # a different choice from the compute Device row above. The
        # listing comes from pactl, a subprocess: it is enumerated off the
        # UI thread (the gui_status pattern) and never through the CLI.
        self.input_combo = QComboBox()
        self.input_combo.addItem("default")
        self._register(self.input_combo, gui_data.TIPS["input_device"])
        self._fields["input_device"] = self.input_combo
        f.addRow(self.tr("Input device:"), self.input_combo)
        # (The first enumeration runs from SettingsWindow.__init__, after
        # the lifecycle controller exists — #701.)

        threads = spin_box("cpu_threads")
        self._fields["cpu_threads"] = threads
        self._register(threads, gui_data.TIPS["cpu_threads"])
        f.addRow(self.tr("CPU threads:"), threads)
        # cpu_threads stays whisper-only (CTranslate2's knob); declared in
        # the window's scope registry (#752) so the engine switch greys it
        # from config.ENGINE_SCOPE — the language row is no longer listed
        # here, it is the active engine's matrix (see _apply_engine_state).
        self._scope_widgets.append(("cpu_threads", threads))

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
        # after every builder) applies the initial state. The radios carry
        # their own hook (#1028): the applicability pass AND the journey's
        # user-choice note — a config reload runs the pass alone, and a
        # reload is not a blocking event the user chose (#990).
        # The slot goes through a lambda, never as the page's bound method
        # directly: connecting an _OwnerPage-local bound method as a slot
        # corrupts the window's later signal connections during
        # construction (observed and reproduced — the history row's help
        # stream fails to connect; lambdas and the owner's delegates are
        # immune, which is the pattern every other wiring here follows).
        for rb in self._eng_btns.values():
            rb.toggled.connect(lambda _checked: self._engine_radio())

    def _engine_radio(self, _checked: bool = False) -> None:
        """The engine radios' toggled hook (#1028): apply the engine's
        state, then let the controller note the choice — an engine switch
        that leaves the user blocked begins the journey when none is
        active. Both halves route through the owner relay; the rule lives
        on the controller, the rule's data owner (#803)."""
        self._apply_engine_state()
        self.journey_note_user_choice()

    def _on_scheme_page(self) -> None:
        """The watcher's hook (#922): re-bake the vendor logos with the
        palette's ink on a scheme change."""
        self._set_vendor_logos()

    def _set_vendor_logos(self) -> None:
        """Each engine radio's vendor logo beside its name (#750) and the
        Device row's GPU options the matching vendor marks (#1058): the
        mark rides the radio's icon at its own aspect — the wide IBM
        wordmark is width-capped so the row stays even — re-rendered
        whenever the colour scheme changes."""
        for rb, name in (*self._eng_logos, *self._dev_logos):
            pixmap = gui_vendors.logo_pixmap(name, gui_vendors.LOGO_HEIGHT)
            if pixmap is None:
                continue  # a missing mark leaves the radio icon-less
            rb.setIcon(QIcon(pixmap))
            rb.setIconSize(pixmap.size())


class CorrectionsPage(_OwnerPage):
    """The Corrections page: hotwords, hallucination tails, the cleanup
    toggle and their file rows / editable areas."""

    def __init__(self, owner, parent: QWidget | None = None) -> None:
        super().__init__(owner, parent)
        cl = QVBoxLayout(self)
        gui_spacing.space_margins(cl)
        gui_spacing.space_groups(cl)
        cl.addWidget(self._corrections_group())
        cl.addStretch(1)

    def _corrections_group(self) -> QGroupBox:
        g = QGroupBox(self.tr("Corrections"))
        f = QFormLayout(g)
        gui_spacing.space_group(g)

        # Cleanup model (#455, GUI #480): the optional session-end ML
        # rewrite, at the top of the tab - it is the feature-level toggle
        # the rows below refine. The row mirrors the Model & device
        # download row's structure (control + button, full-width name/state
        # line, fixed three-line output area) so both downloads read and
        # behave alike. Not an engine: its own download child
        # (cleanup_model.download_command) with the shared exit-code
        # contract. The pass is descoped (#490, 2026-12-28): while
        # FEATURE_ENABLED is off the lifecycle refresh hides the whole
        # row; with the flag back on the toggle only becomes active once
        # the model is downloaded and verified. The download never checks
        # it, and the pass fails safe while the model is missing.
        self.cleanup_model_cb = QCheckBox(
            self.tr("Rewrite the transcript once more at session end (cleanup model)"),
            self,
        )
        self._register(self.cleanup_model_cb, gui_data.TIPS["cleanup_model"])
        self._fields["cleanup_model"] = self.cleanup_model_cb
        self.cleanup_dl_btn = QPushButton(self.tr("Download"), self)
        gui_card.style_plain_button(self.cleanup_dl_btn)
        # #1025: the help stream, not a native tooltip — the state-driven
        # tooltips the lifecycle used to set (#688 parity) become one
        # registered tip; the button's own words carry the state.
        self._register(
            self.cleanup_dl_btn,
            gui_data.TIPS["cleanup_download"],
            title=self.tr("Cleanup model"),
        )
        # the lambda drops the clicked flag for the same reason as the
        # language combo's wiring above (#701).
        self.cleanup_dl_btn.clicked.connect(
            lambda _checked: self._cleanup_download_clicked()
        )
        crow = QHBoxLayout()
        crow.addWidget(self.cleanup_model_cb, 1)
        crow.addWidget(self.cleanup_dl_btn)
        self.cleanup_model_status = QLabel("", self)
        self.cleanup_model_status.setTextFormat(Qt.TextFormat.PlainText)
        self.cleanup_model_status.setWordWrap(True)
        # the download's output area: the same lifecycle as the engine
        # download's - fixed three lines, Ignored width, no idle waste.
        # The child's piped output flows into it while a download runs;
        # success and cancel close it, failure keeps it.
        self.cleanup_output = QLabel("", self)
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
        # (The cleanup tail's state lives on the lifecycle controller,
        # which owns it — #701.)
        # #1056 review pass: while the pass is off (#490) the rows never
        # join the form — hidden rows leave their spacing behind (Qt skips
        # hidden widgets for size, not for spacing), and the first visible
        # row rode ~20 px of phantom gap under the header (the maintainer's
        # crop of "Corrections"). FEATURE_ENABLED is a build-time constant,
        # so the build-time skip is the whole decision (#1029's precedent);
        # a build that re-enables the pass adds the rows back exactly as
        # before. The widgets are parented at construction either way —
        # parentless widgets crash the Qt 6.12 shutdown walk.
        if cleanup_model.FEATURE_ENABLED:
            f.addRow(crow)
            f.addRow("", self.cleanup_model_status)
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
        # under them: declared in the window's scope registry (#752, issue
        # #274 step 5, #288), greyed from config.ENGINE_SCOPE.
        self._scope_widgets.append(("hotwords", self.hw_area))
        # The row's field and its two buttons — #1077 nests the buttons a
        # level down — all grey under granite/parakeet, so walk the tree.
        for row_widget in _layout_widgets(hw_row):
            self._scope_widgets.append(("hotwords_file", row_widget))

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

        # Worked examples, not just grammar (#826): the placeholder names
        # real phrases so the format is visible before the first keystroke;
        # the help tip carries the full before→after.
        self.rules_area = self._listarea(
            self.tr("e.g. drop-after: the bold  /  keep-after: I mean")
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
        # A concrete substitution instead of the bare "from => to" (#826);
        # the tip carries the full before→after.
        self.replacements_area = self._listarea(
            self.tr("e.g. teh => the  (one substitution per line)")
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

    def _file_row(self, key: str, browse_title: str, row_title: str) -> QVBoxLayout:
        """The path field on its own line, Browse / Open in editor below it
        — where the list is kept. The buttons move under the field (#1077):
        side by side they squeezed the path — the one part of the row that
        carries information — down to an unreadable fragment. ``row_title``
        names the row for the Help panel heading (the field sits in a
        sub-layout, so its form label can't be found by walking)."""
        cfg = str(load_config().get(key, "")).strip() or self._default_file_for(key)
        w = QLineEdit(cfg)
        w.setAccessibleName(row_title)
        self._register(w, gui_data.TIPS[key], title=row_title)
        self._fields[key] = w
        vf = QVBoxLayout()
        vf.addWidget(w)
        browse = QPushButton(self.tr("Browse…"))
        browse_name = self.tr("Browse for {file}").format(file=row_title)
        browse.setAccessibleName(browse_name)
        browse.clicked.connect(lambda: self._browse_file(key, browse_title))
        editor = QPushButton(self.tr("Open in editor"))
        editor_name = self.tr("Open in editor — {file}").format(file=row_title)
        editor.setAccessibleName(editor_name)
        editor.clicked.connect(lambda: self._open_file(w.text()))
        # #1025: both row buttons stream like the path field — the tip
        # names the row's file, the heading its identity.
        self._register(
            browse,
            self.tr(
                "Choose the file that keeps the {file} list with a file "
                "picker. The path field shows the current file — the list "
                "is read from it, and saving writes it back."
            ).format(file=row_title),
            title=browse_name,
        )
        self._register(
            editor,
            self.tr(
                "Open the {file} in your editor — the list lives in that "
                "file, and the window reads it when it (re)loads."
            ).format(file=row_title),
            title=editor_name,
        )
        # #992: the row's raised controls wear the designed register —
        # the one styling language.
        gui_card.style_plain_button(browse)
        gui_card.style_plain_button(editor)
        btns = QHBoxLayout()
        btns.addWidget(browse)
        btns.addWidget(editor)
        btns.addStretch(1)
        vf.addLayout(btns)
        return vf

    # ---- widget builders ------------------------------------------------------
    def _listarea(self, placeholder: str) -> QPlainTextEdit:
        w = QPlainTextEdit()
        w.setTabChangesFocus(True)
        w.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        w.setPlaceholderText(placeholder)
        w.setFixedHeight(120)
        return w
