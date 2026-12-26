# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The shared live voice-level scope and its feed contract (issue #651).

One implementation, two hosts — the Monitor window and the floating pill —
so they cannot drift apart: the same ``waveform.qml``, fed the same
``{samples, animating}`` ring of engine levels. The QML itself is
display-only (~60 fps glide); this module owns the Qt host widget, the QML
path, the tick cadences and the push/freeze contract both hosts call.

Requires the optional ``gui`` extra (PySide6); the core stays lean.
"""

from __future__ import annotations

import os
import time

from PySide6.QtQuickWidgets import QQuickWidget

from .monitor_state import WaveHistory

# Tick cadences: fast while levels flow, slow once the trace is frozen.
# The Monitor and the pill share both (issue #651).
WAVE_ACTIVE_MS = 33
WAVE_IDLE_MS = 250

# How often a viewer renews its meter lease (seconds). The engine allows one
# missed renewal (see runtime.LevelPublisher), so a viewer that closes stops
# publishing levels on its own.
METER_RENEWAL_S = 2.0


def wave_qml_path() -> str:
    """The shared ``waveform.qml`` shipped inside the package."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "waveform.qml")


class ScopeView(QQuickWidget):
    """Hosts the shared ``waveform.qml`` and keeps its root item filling the
    widget. The scope's root Item is the top-level QML object (no QML parent to
    anchor to), so it does not size itself — we match it to the widget both when
    the QML finishes loading and on every subsequent resize.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # The root object only exists once the QML has loaded; fit as soon as it
        # does (a resize can fire before the load completes, in which case the
        # root was still None and the first fit is skipped).
        self.statusChanged.connect(lambda *_: self._fit())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        root = self.rootObject()
        if root is not None:
            root.setProperty("width", self.width())
            root.setProperty("height", self.height())


def push_wave(view: ScopeView, history: WaveHistory, ts: float, level: float) -> None:
    """Feed one sample to the scope — Monitor and pill alike.

    ``history`` is the shared :class:`~type_as_you_speak.monitor_state.WaveHistory`
    (clamps the level, trims the 6 s window). The ``animating`` flag follows
    the sample's age: older than one second means the session is over — hold
    the trace instead of gliding it.
    """
    root = view.rootObject()
    now = time.time()
    if root is None or not history.push(ts, level, now):
        return
    ring = [{"ts": t, "lvl": lvl} for t, lvl in history.samples]
    root.setProperty("samples", ring)
    root.setProperty("animating", now - ts < 1.0)


def freeze_wave(view: ScopeView, history: WaveHistory) -> None:
    """Hold the trace when the level goes stale: repaint once, then stop."""
    if history.freeze():
        root = view.rootObject()
        if root is not None:
            root.setProperty("animating", False)
