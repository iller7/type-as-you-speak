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

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuickWidgets import QQuickWidget

from .monitor_state import WaveHistory

# Phase words — one owner for every surface that shows phase (#671: moved
# here from pill.py so the Monitor's status line reads the same words
# without importing the pill; #797: the tray reads the compact family
# instead of keeping its own dict). The keys are the state machine's phase
# vocabulary (state_files.PHASES); drift-guard tests pin both families to
# it. ``label`` — the full status-line words (Monitor, pill). ``short`` —
# the compact tooltip words the tray shows; the JS/QML desktop mirrors
# carry their own translations of the same compact words (separate
# runtimes, guarded key sets).
PHASE_LABELS = {
    "stopped": "Idle",
    "preparing": "Preparing…",
    "ready": "Ready — speak now",
    "listening": "Listening",
    "processing": "Processing…",
}
PHASE_SHORT = {
    "preparing": "Preparing",
    "ready": "Ready",
    "listening": "Listening",
    "processing": "Processing",
}

# The documentation illustration's palette (#671): the light and dark
# values the docs site uses for its dictation figure
# (docs/assets/site.css). One table for every surface that mirrors
# the docs look — the card chrome and the scope's bar band — so the pill,
# the Monitor and the docs cannot drift apart. A drift-guard test pins
# each value to the docs CSS. The dark values are also waveform.qml's
# built-in defaults: a host that cannot override them (the applet) keeps
# the identity look.
PALETTE_LIGHT = {
    "face": "#e6e7ef",  # --surface
    "panel": "#eff0f5",  # --panel
    "stroke": "#cccdda",  # --stroke
    "ink": "#504c69",  # --ink
    "muted": "#5f5c77",  # --muted
    "accent": "#a413ec",  # --accent
    "tint": "#ede8f5",  # --tint
    "danger": "#d23c56",  # --danger (destructive controls, e.g. the history ✕)
    # --amber: the Stop control — the purple accent's complement (#714)
    "amber": "#9a6a00",
}
PALETTE_DARK = {
    "face": "#1b1825",
    "panel": "#13111b",
    "stroke": "#343144",
    "ink": "#cdcdf4",
    "muted": "#babade",
    "accent": "#dea6f7",
    "tint": "#2f263a",
    "danger": "#f0697f",
    "amber": "#f2b632",  # --amber
}


# Appearance (#830): "system" follows the desktop colour scheme, "light" /
# "dark" force the app's palette regardless of the desktop. Cached per
# process — the settings save path calls set_appearance() so a change
# applies at once without re-reading config on every palette lookup.
_appearance_cache: str | None = None
_APPEARANCES = ("system", "light", "dark")


def _appearance() -> str:
    """The active appearance choice, read from config once per process."""
    global _appearance_cache
    if _appearance_cache is None:
        try:
            from . import config

            raw = str(config.load_config().get("appearance", "system")).lower()
        except Exception:
            raw = "system"
        _appearance_cache = raw.strip() if raw.strip() in _APPEARANCES else "system"
    return _appearance_cache


def set_appearance(value: str | None) -> None:
    """Set this process's appearance ("system"/"light"/"dark"); None clears
    the cache so the next lookup re-reads config. The settings save path
    calls it so an appearance change applies without waiting for a restart:
    surfaces read the new palette as they restyle or next open."""
    global _appearance_cache
    _appearance_cache = value.strip().lower() if value else None


def apply_platform_scheme() -> None:
    """Best effort: ask the platform to match the appearance override so
    native dialogs/title bars follow and any surface still listening to the
    platform signal restyles. A platform without app-level scheme support
    ignores this; the app's own surfaces read scheme_is_dark() and are
    correct regardless."""
    hints = QGuiApplication.styleHints()
    appearance = _appearance()
    if appearance == "dark":
        hints.setColorScheme(Qt.ColorScheme.Dark)
    elif appearance == "light":
        hints.setColorScheme(Qt.ColorScheme.Light)
    else:
        hints.unsetColorScheme()


def scheme_is_dark() -> bool:
    """True when the active palette is dark. The appearance override (#830)
    wins: "dark"/"light" force it. "system" follows the desktop colour
    scheme, where an unknown scheme reads as light — the docs' light theme —
    the same way the site starts from its light palette before a dark
    preference arrives."""
    appearance = _appearance()
    if appearance == "dark":
        return True
    if appearance == "light":
        return False
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def current_palette() -> dict[str, str]:
    """The illustration palette for the active colour scheme."""
    return PALETTE_DARK if scheme_is_dark() else PALETTE_LIGHT


# Tick cadences: fast while levels flow, slow once the trace is frozen.
# The Monitor and the pill share both (issue #651).
WAVE_ACTIVE_MS = 33
WAVE_IDLE_MS = 250

# How often a viewer renews its meter lease (seconds). The engine allows one
# missed renewal (see state_files.LevelPublisher), so a viewer that closes stops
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
