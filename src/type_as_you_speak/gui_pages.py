# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Settings forms. The host owns configuration, contextual help and shortcut registration."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QKeySequenceEdit,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import gui_data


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
        audio = QGroupBox(self.tr("Background audio while dictating"))
        form = QFormLayout(audio)
        form.addRow(
            self.tr("Reduce background volume to (% - 0 = mute):"),
            self.fields["duck_volume_pct"],
        )
        form.addRow(self.tr("Fade time (ms):"), self.fields["duck_ramp_ms"])

        desktop = QGroupBox(self.tr("Desktop"))
        form = QFormLayout(desktop)
        form.addRow(self.fields["tray_visible"])
        # The shortcut lives in monitor.conf, separate from the engine configuration.
        self.dictation_edit = QKeySequenceEdit()
        self.dictation_edit.setMaximumSequenceLength(1)
        self.dictation_edit.setClearButtonEnabled(True)
        for button in self.dictation_edit.findChildren(QToolButton):
            button.setToolTip(self.tr("Clear the recorded combo"))
        form.addRow(self.tr("Dictation key:"), self.dictation_edit)

        layout = QVBoxLayout(self)
        layout.addWidget(audio)
        layout.addWidget(desktop)
        layout.addStretch(1)


class TypingPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        timing = QGroupBox(self.tr("Typing && pacing"))
        form = QFormLayout(timing)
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
        delivery = QGroupBox(self.tr("Delivery"))
        form = QFormLayout(delivery)
        replace = QCheckBox(
            self.tr("Replace the typed text with the final version when dictation ends")
        )
        form.addRow(replace)
        self.fields["replace_at_end"] = replace

        decode = QGroupBox(self.tr("Decode stability"))
        form = QFormLayout(decode)
        ngram = spin_box("no_repeat_ngram_size")
        context = QCheckBox(self.tr("Condition on previous text"))
        form.addRow(self.tr("No-repeat N-gram size (0 = off):"), ngram)
        form.addRow(context)
        self.fields.update(
            no_repeat_ngram_size=ngram, condition_on_previous_text=context
        )
        self.whisper_only = (ngram, context)

        layout = QVBoxLayout(self)
        layout.addWidget(timing)
        layout.addWidget(delivery)
        layout.addWidget(decode)
        layout.addStretch(1)
