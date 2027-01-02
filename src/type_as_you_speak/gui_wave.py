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
import re
import subprocess
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QColor, QPainter, QPalette, QPixmap
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QApplication, QWidget

from .autostart import APP_ENTRY_ID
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

# The appearance themes (#830): the identity pair above plus a curated
# starter set. A theme is just another token table — the same nine keys — so
# every surface that reads the table reads a theme without knowing. Every
# entry's upstream is licence-verified per theme before it enters the table
# (#940): a collection's blanket licence is not a substitute for a theme's
# own grant, and an entry whose upstream carries no verifiable permissive
# grant does not ship. The derived roles follow one documented rule set:
# muted is the mix toward ink (raised until it clears 4.5:1), panel the 10%
# inner step, stroke the 40% border step, tint the 20% accent wash. Contrast
# contract pinned by tests: ink/muted >= 4.5:1 and accent/danger/amber >=
# 3:1 against the face, panel/stroke visibly separate. #841 grew the light
# side; a light face needs two inverse steps of the same rules — the
# panel/stroke mixes are raised until the separation contract holds (the
# luminance floor compresses the fixed steps on a light face), and a control
# colour that misses 3:1 keeps its hue mixed toward black. The dark set's
# bright control colours pass natively. The Solarized pair (#938) adapts the
# official Solarized colour table (MIT licence, copyright (c) 2011 Ethan
# Schoonover, https://ethanschoonover.com/solarized; see NOTICE).
THEMES = {
    "light": PALETTE_LIGHT,
    "dark": PALETTE_DARK,
    "dracula": {  # Dracula — dracula/dracula-theme, MIT
        "face": "#1e1f28",
        "panel": "#34353c",
        "stroke": "#757679",
        "ink": "#f8f8f2",
        "muted": "#a1a1a1",
        "accent": "#bd92f8",
        "tint": "#3e3652",
        "danger": "#ff5555",
        "amber": "#f0fa8b",
    },
    "one-dark": {  # One Dark — value-for-value from atom/one-dark-syntax's
        # published palette (MIT): face = @syntax-bg hsl(220,13%,18%), ink =
        # @mono-1, accent = hue-2, danger = hue-5, amber = hue-6-2; the
        # theme's bright foreground leaves no room for a muted step below
        # 4.5:1
        "face": "#282c34",
        "panel": "#353942",
        "stroke": "#5c626c",
        "ink": "#abb2bf",
        "muted": "#9197a3",
        "accent": "#61afef",
        "tint": "#334659",
        "danger": "#e06c75",
        "amber": "#e5c07b",
    },
    "gruvbox-dark": {  # Gruvbox Dark — the dark palette published in
        # morhetz/gruvbox (MIT/X11, the README's own statement)
        "face": "#282828",
        "panel": "#3c3a36",
        "stroke": "#76705f",
        "ink": "#ebdbb2",
        "muted": "#9d937b",
        "accent": "#83a598",
        "tint": "#3a413e",
        "danger": "#fb4934",
        "amber": "#fabd2d",
    },
    "snazzy": {  # Snazzy — Connor Holyday's published snazzy theme
        # (MIT © Connor Holyday, connorholyday/vim-snazzy)
        "face": "#282a36",
        "panel": "#3c3e48",
        "stroke": "#78797e",
        "ink": "#eff0eb",
        "muted": "#9fa1a3",
        "accent": "#57c7ff",
        "tint": "#31495e",
        "danger": "#ff5c57",
        "amber": "#f3f99d",
    },
    "ayu-mirage": {  # Ayu Mirage — the ayu project's published palette
        # (dempfi/ayu, MIT)
        "face": "#212733",
        "panel": "#333942",
        "stroke": "#6b6d71",
        "ink": "#d9d7ce",
        "muted": "#8f9190",
        "accent": "#73d0ff",
        "tint": "#31495c",
        "danger": "#ed8274",
        "amber": "#ffd580",
    },
    "nord": {  # Nord — nordtheme/nord, MIT (the colour repo's own licence
        # file; the CC BY-NC-SA brand assets are a different repo and are
        # not used — the chip carries no logo): the aurora palette — nord0
        # face, nord4 ink, nord8 accent, nord11 danger, nord13 amber
        "face": "#2e3440",
        "panel": "#3f4551",
        "stroke": "#727884",
        "ink": "#d8dee9",
        "muted": "#9ca2ae",
        "accent": "#88c0d0",
        "tint": "#40505d",
        "danger": "#bf616a",
        "amber": "#ebcb8b",
    },
    "catppuccin-mocha": {  # Catppuccin Mocha — catppuccin/palette, MIT (the
        # flavour's own published palette): base face, text ink, blue
        # accent, red danger, yellow amber
        "face": "#1e1e2e",
        "panel": "#303042",
        "stroke": "#64687d",
        "ink": "#cdd6f4",
        "muted": "#878ca5",
        "accent": "#89b4fa",
        "tint": "#333c57",
        "danger": "#f38ba8",
        "amber": "#f9e2af",
    },
    "night-owl": {  # Night Owl — sdras/night-owl-vscode-theme, MIT (its
        # published theme JSON): editor background face, foreground ink,
        # ansiBlue accent, ansiRed danger, ansiYellow amber
        "face": "#011627",
        "panel": "#162a3b",
        "stroke": "#566675",
        "ink": "#d6deeb",
        "muted": "#818e9d",
        "accent": "#82aaff",
        "tint": "#1b3452",
        "danger": "#ef5350",
        "amber": "#c5e478",
    },
    "tokyo-night": {  # Tokyo Night — folke/tokyonight.nvim, Apache-2.0 (the
        # repo's own licence file): the night palette is the storm table's
        # colours under the night background — fg ink, blue accent, red
        # danger, yellow amber
        "face": "#1a1b26",
        "panel": "#2b2c3b",
        "stroke": "#5c6179",
        "ink": "#c0caf5",
        "muted": "#7e84a2",
        "accent": "#7aa2f7",
        "tint": "#2d3650",
        "danger": "#f7768e",
        "amber": "#e0af68",
    },
    "ayu-light": {  # Ayu Light — Ayu Mirage's light sibling in the ayu
        # project's published palettes (dempfi/ayu, MIT); the blue and the
        # gold darkened to clear 3:1 (#841)
        "face": "#fafafa",
        "panel": "#e2e4e6",
        "stroke": "#babfc4",
        "ink": "#5b6673",
        "muted": "#636d7a",
        "accent": "#3a95c3",
        "tint": "#d4e6ef",
        "danger": "#ff3333",
        "amber": "#c17813",
    },
    "solarized-dark": {  # Solarized Dark — the official base03 face with
        # base0 body text; on this face no mix toward ink clears 4.5:1 below
        # ink itself, so muted equals ink (#938)
        "face": "#002b36",
        "panel": "#143b44",
        "stroke": "#34555c",
        "ink": "#839496",
        "muted": "#839496",
        "accent": "#268bd2",
        "tint": "#083e55",
        "danger": "#dc322f",
        "amber": "#b58900",
    },
    "solarized-light": {  # Solarized Light — the official base3 face; the
        # ink is base01 rather than the light-mode body base00 because
        # base00 measures 4.13:1 on base3 and the contract requires
        # >= 4.5:1; the yellow darkened to clear 3:1 (#938)
        "face": "#fdf6e3",
        "panel": "#e4e2d2",
        "stroke": "#bbc0b7",
        "ink": "#586e75",
        "muted": "#60757a",
        "accent": "#268bd2",
        "tint": "#d2e1e0",
        "danger": "#dc322f",
        "amber": "#ac8200",
    },
    "catppuccin-latte": {  # Catppuccin Latte — catppuccin/palette, MIT: the
        # light flavour — base face, text ink, blue accent, red danger; the
        # yellow darkened to clear 3:1
        "face": "#eff1f5",
        "panel": "#d7d9e0",
        "stroke": "#aeb0bd",
        "ink": "#4c4f69",
        "muted": "#64677e",
        "accent": "#1e66f5",
        "tint": "#c5d5f5",
        "danger": "#d20f39",
        "amber": "#be7919",
    },
    "one-light": {  # One Light — atom/one-light-syntax, MIT: re-derived
        # value-for-value from its published palette (the removed entry's
        # values traced to a headerless conf copy) — @syntax-bg face,
        # @mono-1 ink, hue-2 accent, hue-5 danger, hue-6-2 amber
        "face": "#fafafa",
        "panel": "#ddddde",
        "stroke": "#acadb0",
        "ink": "#383a42",
        "muted": "#686a70",
        "accent": "#4078f2",
        "tint": "#d5e0f8",
        "danger": "#e45649",
        "amber": "#c18401",
    },
    "gruvbox-light": {  # Gruvbox Light — morhetz/gruvbox, MIT: the light
        # palette published in colors/gruvbox.vim, the same source as the
        # dark entry above — light0 face, dark1 ink, neutral_blue accent,
        # neutral_red danger; neutral_yellow darkened to clear 3:1
        "face": "#fbf1c7",
        "panel": "#ded5b1",
        "stroke": "#afa78d",
        "ink": "#3c3836",
        "muted": "#6c665a",
        "accent": "#458588",
        "tint": "#d7dbba",
        "danger": "#cc241d",
        "amber": "#ac7a1a",
    },
}

# The combo's prose names — proper nouns except the identity pair.
THEME_NAMES = {
    "light": "Light",
    "dark": "Dark",
    "dracula": "Dracula",
    "one-dark": "One Dark",
    "gruvbox-dark": "Gruvbox Dark",
    "snazzy": "Snazzy",
    "ayu-mirage": "Ayu Mirage",
    "nord": "Nord",
    "catppuccin-mocha": "Catppuccin Mocha",
    "night-owl": "Night Owl",
    "tokyo-night": "Tokyo Night",
    "ayu-light": "Ayu Light",
    "solarized-dark": "Solarized Dark",
    "solarized-light": "Solarized Light",
    "catppuccin-latte": "Catppuccin Latte",
    "one-light": "One Light",
    "gruvbox-light": "Gruvbox Light",
}

# The dropdown's colour chip (#938): one band each for the theme's ink,
# face and accent — three squares wide, square bands so the combo's icon
# slot scales the chip uniformly. An entry reads as its colours before its
# prose name is read, the way the model rows read as their vendors' marks.
# Flat fills only: no resampling, no grain at any size.
SWATCH_BANDS = 3
SWATCH_HEIGHT = 16


def _swatch_bands(tokens: dict[str, str], height: int) -> QPixmap:
    """One band each for ink, face and accent — the combo chip family's
    single implementation, so every entry reads as its colours the same
    way."""
    pixmap = QPixmap(SWATCH_BANDS * height, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    for band, key in enumerate(("ink", "face", "accent")):
        painter.fillRect(band * height, 0, height, height, QColor(tokens[key]))
    painter.end()
    return pixmap


def theme_swatch(slug: str, height: int = SWATCH_HEIGHT) -> QPixmap | None:
    """The appearance combo's chip for one theme: its palette's ink, face
    and accent bands. None for an unknown slug — the table's
    degrades-to-nothing pattern, so a row never drops over its chip."""
    tokens = THEMES.get(slug)
    if tokens is None:
        return None
    return _swatch_bands(tokens, height)


def system_swatch(height: int = SWATCH_HEIGHT) -> QPixmap:
    """The System Default entry's chip (#1074): the same ink/face/
    accent bands as every theme row, built from the palette the entry
    resolves to — the identity palette the desktop's current scheme
    selects. The entry has no theme of its own, so it reads as the
    colours it actually applies, the way the theme rows read as theirs."""
    return _swatch_bands(current_palette(), height)


# The history map's data-visualisation hues (#736, joined to the token
# table by #836): saturated hues that hold contrast on the docs' light and
# dark faces. The chrome stays on the tokens above — a theme is nine keys
# of chrome, and the cloud is not chrome: it is the one DATA family of the
# table, keyed by hue name in rank order (the most frequent topic always
# opens on the first hue) and chosen per scheme, not per theme. The docs
# CSS carries the matching --cloud-* variables and the drift guard pins
# both families (#836's design decision: the guard's mapping widens
# consciously — not excluded, not left as drift). gui_history_map reads
# them from here and nowhere else.
CLOUD_HUES_LIGHT = {
    "violet": "#7c3aed",
    "blue": "#2563eb",
    "teal": "#0d9488",
    "green": "#16a34a",
    "orange": "#ea580c",
    "red": "#dc2626",
    "fuchsia": "#c026d3",
}
CLOUD_HUES_DARK = {
    "violet": "#c4b5fd",
    "blue": "#93c5fd",
    "teal": "#5eead4",
    "green": "#86efac",
    "orange": "#fdba74",
    "red": "#fca5a5",
    "fuchsia": "#f0abfc",
}


# The scheme bridge (#836): the ONE restyle trigger every surface connects
# to. It forwards the platform's colour-scheme changes and emits when the
# appearance override changes (#830), so an open surface restyles live even
# where the platform does not emit for an app-level request (the Wayland
# case). The payload is the effective scheme — the override wins — because
# every surface handler re-reads current_palette() anyway.
class _SchemeBridge(QObject):
    scheme_changed = Signal(object)


_bridge = _SchemeBridge()
scheme_changed = _bridge.scheme_changed


def _effective_scheme() -> Qt.ColorScheme:
    return Qt.ColorScheme.Dark if scheme_is_dark() else Qt.ColorScheme.Light


# The desktop's own colour-scheme report, for desktops where Qt's
# styleHints never carries it (#1194): the xdg-desktop-portal Settings
# interface reads org.freedesktop.appearance color-scheme — 1 dark,
# 2 light; 0, a missing interface or a failing probe says nothing.
# Cached per process once an answer lands — a palette lookup must never
# pay for a dbus call — and re-probed when the platform signal fires,
# because on a desktop Qt does not track that signal carries no movement
# either. A failed read is not cached (#1204): a window opened while the
# portal was still starting probes again on the next lookup, and the
# first answer that lands emits through the bridge so the baked surfaces
# restyle without a manual flip.
_portal_probed = False
_portal_value: bool | None = None
# A silent startup schedules its own re-probe: nothing else re-reads the
# portal after a silent bake, so the failure itself queues the next
# attempt until the first answer lands (#1204). Bounded, so a desktop
# with no portal at all does not loop forever.
_portal_retry = 0
_PORTAL_RETRY_MS = 700
_PORTAL_RETRY_MAX = 8


def _portal_scheme() -> bool | None:
    global _portal_probed, _portal_value, _portal_retry
    if not _portal_probed:
        value = _read_portal_scheme()
        if value is None:
            # The portal was not answering yet — a session window opened
            # while xdg-desktop-portal was still starting reads no answer
            # and bakes light while the palette lands dark later (#1204).
            # A failed read is not a fact, so it is not cached; and because
            # nothing else re-reads the portal after a silent bake, the
            # failure queues the next attempt so the first answer that
            # arrives emits through the bridge and restyles the window.
            if _portal_retry < _PORTAL_RETRY_MAX:
                _portal_retry += 1
                QTimer.singleShot(_PORTAL_RETRY_MS, _portal_scheme)
            return None
        _portal_probed = True
        _portal_value = value
        # The desktop's own report arrived after a silent startup: that is
        # a movement the surfaces must see, so the one bridge path emits
        # and every baked surface restyles without user action.
        _bridge.scheme_changed.emit(_effective_scheme())
    return _portal_value


def _read_portal_scheme() -> bool | None:
    """One read of the desktop's colour scheme. The portal is the source;
    where it is not answering yet — a session window opened while
    xdg-desktop-portal was still starting — the desktop's own gsettings
    answers at once, so the first bake is the scheme's truth instead of a
    light guess that lands dark after the surfaces have already painted
    (#1204/#1208). Every failure path degrades to None instead of raising:
    detection is read-only and safe anywhere."""
    value = _read_portal_value()
    if value is None:
        value = _read_gsettings_scheme()
    return value


def _read_portal_value() -> bool | None:
    """One read of the portal's colour-scheme value."""
    try:
        result = subprocess.run(
            [
                "busctl",
                "--user",
                "call",
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.Settings",
                "Read",
                "ss",
                "org.freedesktop.appearance",
                "color-scheme",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result is None or result.returncode != 0:
        return None
    match = re.search(r"\bu\s+(\d+)\b", result.stdout.decode(errors="replace"))
    if not match:
        return None
    value = int(match.group(1))
    if value == 1:
        return True
    if value == 2:
        return False
    return None


def _read_gsettings_scheme() -> bool | None:
    """The desktop's own colour-scheme setting, read straight from
    gsettings. "prefer-dark"/"prefer-light" are the explicit choices;
    "default" (follow the system) and any read failure degrade to None so
    the bounded retry still runs."""
    try:
        result = subprocess.run(
            [
                "gsettings",
                "get",
                "org.gnome.desktop.interface",
                "color-scheme",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result is None or result.returncode != 0:
        return None
    text = result.stdout.decode(errors="replace")
    if "dark" in text:
        return True
    if "light" in text:
        return False
    return None


def _forward_platform_scheme(_scheme) -> None:
    # The platform moved: the desktop's own scheme report may have moved
    # with it, so the portal probe re-runs on the next lookup (#1194).
    global _portal_probed, _portal_retry, _platform_at_force
    _portal_probed = False
    _portal_retry = 0
    if _platform_at_force is not None:
        # A force is active and the platform moved under it: refresh the
        # remembered reading through the portal, so the lift returns to the
        # platform's new truth rather than the reading from before the move
        # (#1195). A silent portal leaves the remembered reading standing.
        portal = _portal_scheme()
        if portal is not None:
            _platform_at_force = portal
    _bridge.scheme_changed.emit(_effective_scheme())


# Wire the platform path once, at import: styleHints() is a process-global
# object and works before any QApplication exists (verified), so surfaces
# imported in any order share the one connection.
QGuiApplication.styleHints().colorSchemeChanged.connect(_forward_platform_scheme)


# Appearance (#830): "system" follows the desktop colour scheme; any other
# value names a theme in THEMES and forces that palette regardless of the
# desktop. Cached per process — the settings save path calls set_appearance()
# so a change applies at once without re-reading config on every lookup.
_appearance_cache: str | None = None
_APPEARANCES = ("system",) + tuple(THEMES)


def _read_appearance() -> str:
    """The appearance value the config holds right now, cache untouched."""
    try:
        from . import config

        raw = str(config.load_config().get("appearance", "system")).lower()
    except Exception:
        raw = "system"
    return raw.strip() if raw.strip() in _APPEARANCES else "system"


def _appearance() -> str:
    """The active appearance choice, read from config once per process."""
    global _appearance_cache
    if _appearance_cache is None:
        _appearance_cache = _read_appearance()
    return _appearance_cache


def set_appearance(value: str | None) -> None:
    """Set this process's appearance ("system"/"light"/"dark"); None clears
    the cache so the next lookup re-reads config. The settings save path
    calls it so an appearance change applies without waiting for a restart:
    when the effective scheme changes, the bridge emits and every connected
    surface restyles at once."""
    global _appearance_cache
    before = _effective_scheme()
    before_table = _active_tokens()
    new = value.strip().lower() if value else None
    if new is not None and new not in _APPEARANCES:
        new = "system"  # the same safe direction the config read takes
    _appearance_cache = new
    after = _effective_scheme()
    after_table = _active_tokens()
    # The probe above re-reads config when the cache was cleared (None), so
    # put the intended value back: clearing means the NEXT lookup re-reads,
    # not that this call caches config's answer.
    _appearance_cache = new
    # Emit when anything visible changed: the resolved table swapped (a
    # theme-to-theme switch inside one scheme darkness or lightness — the
    # curated sets each hold same-scheme members, so a scheme comparison
    # alone would swallow them) or the effective scheme itself moved.
    if after_table is not before_table or after != before:
        _bridge.scheme_changed.emit(after)


def refresh_appearance() -> bool:
    """Re-read the config's appearance and apply it if it moved (#1155): a
    surface living in its own process (the pill) cannot hear the settings
    save's emit, so its poll re-checks the config's mtime and calls this —
    set_appearance's own guard decides what emits, and the connected
    surfaces restyle through the one bridge path. Returns whether the
    appearance moved, so the caller can re-apply the app palette only when
    something visible changed."""
    new = _read_appearance()
    if new != _appearance():
        set_appearance(new)
        return True
    return False


# The platform's resolved darkness, remembered across a forced scheme: on
# some platforms the read-back after unsetColorScheme sticks — styleHints
# still carries the forced scheme — so the lift cannot re-evaluate through
# it and the window keeps the forced palette while another surface re-reads
# the platform and moves (#1195). The lift returns to this reading instead.
# It is captured at the first force and kept across lifts (a stuck read-back
# would poison a later capture); the platform signal refreshes it through
# the portal when the desktop moves under a force.
_platform_at_force: bool | None = None
# The override currently applied, and the scheme the last force carried:
# together they tell a stuck read-back apart from a true platform scheme —
# after the lift, styleHints reporting the last forced scheme with no
# override active is the stick, not the desktop.
_forced_scheme: Qt.ColorScheme | None = None
_last_forced_scheme: Qt.ColorScheme | None = None


def apply_platform_scheme() -> None:
    """Best effort: ask the platform to match the appearance override so
    native dialogs/title bars follow and any surface still listening to the
    platform signal restyles. A platform without app-level scheme support
    ignores this; the app's own surfaces read scheme_is_dark() and are
    correct regardless."""
    global _platform_at_force, _forced_scheme, _last_forced_scheme
    hints = QGuiApplication.styleHints()
    appearance = _appearance()
    before = _effective_scheme()
    if appearance == "dark":
        if _platform_at_force is None:
            _platform_at_force = _platform_dark()
        hints.setColorScheme(Qt.ColorScheme.Dark)
        _forced_scheme = Qt.ColorScheme.Dark
        _last_forced_scheme = Qt.ColorScheme.Dark
    elif appearance == "light":
        if _platform_at_force is None:
            _platform_at_force = _platform_dark()
        hints.setColorScheme(Qt.ColorScheme.Light)
        _forced_scheme = Qt.ColorScheme.Light
        _last_forced_scheme = Qt.ColorScheme.Light
    else:
        # The lift. unsetColorScheme does not raise the platform
        # colorSchemeChanged, so the bridge never fires for it (#1148), and
        # the read-back may stick, so re-evaluating through styleHints sees
        # no movement (#1195). The lift returns to the remembered platform
        # reading and emits when the effective scheme moved; with nothing
        # remembered — no force in this process — it re-evaluates as before.
        platform = _platform_at_force
        hints.unsetColorScheme()
        _forced_scheme = None
        after = (
            _effective_scheme()
            if platform is None
            else (Qt.ColorScheme.Dark if platform else Qt.ColorScheme.Light)
        )
        if after != before:
            _bridge.scheme_changed.emit(after)
        return
    # set_appearance could not emit either, because it runs while styleHints
    # still carries the forced scheme, so both of its sides read the old
    # value. Re-evaluate once the override is applied and emit when the
    # effective scheme moved: returning to "system" re-styles at once
    # instead of at the next restart.
    after = _effective_scheme()
    if after != before:
        _bridge.scheme_changed.emit(after)


def _platform_dark() -> bool:
    scheme = QGuiApplication.styleHints().colorScheme()
    if (
        _forced_scheme is None
        and _last_forced_scheme is not None
        and scheme == _last_forced_scheme
    ):
        # The read-back sticks: styleHints still carries the last forced
        # scheme with no override active, so it is not the desktop's
        # reading (#1195). The remembered platform reading is the truth.
        return bool(_platform_at_force)
    if scheme == Qt.ColorScheme.Dark:
        return True
    # Qt's styleHints does not carry the desktop's scheme on every desktop
    # (#1194): where it reports light or unknown, the desktop's own report
    # through the portal decides, and a silent portal leaves it light.
    return bool(_portal_scheme())


def _face_is_dark(tokens: dict[str, str]) -> bool:
    """A palette reads dark when its face (the window background) is dark —
    the same reading the docs site starts from before a dark preference
    arrives."""
    return QColor(tokens["face"]).lightness() < 128


def _active_tokens() -> dict[str, str]:
    """The token table for the active appearance: "system" follows the
    desktop colour scheme through scheme_is_dark() — the one seam surfaces
    and tests flip — and any other value names a theme in the table."""
    appearance = _appearance()
    if appearance == "system":
        return PALETTE_DARK if scheme_is_dark() else PALETTE_LIGHT
    return THEMES.get(appearance, PALETTE_LIGHT)


def scheme_is_dark() -> bool:
    """True when the active palette is dark. The appearance choice (#830)
    wins: a theme reads its own scheme from its face token, so a dark theme
    stays dark whatever the desktop is. "system" follows the desktop colour
    scheme, where an unknown scheme reads as light — the docs' light theme."""
    appearance = _appearance()
    if appearance == "system":
        return _platform_dark()
    return _face_is_dark(THEMES.get(appearance, PALETTE_LIGHT))


def current_palette() -> dict[str, str]:
    """The palette for the active appearance — the identity table or the
    chosen theme, resolved through one seam."""
    return _active_tokens()


def cloud_hues() -> dict[str, str]:
    """The history map's data-visualisation hues for the active scheme
    (#836): the light or dark family, keyed by hue name in rank order.
    The map is the family's only reader — the hues live in the token
    table so no surface carries raw hex of its own."""
    return CLOUD_HUES_DARK if scheme_is_dark() else CLOUD_HUES_LIGHT


def app_palette() -> QPalette:
    """The identity palette for the active scheme (#836): the token table
    in QPalette clothing, so native widgets — the Monitor's tabs, the
    settings pages, dialogs — wear the same colours as the custom-painted
    surfaces that read the table directly. One source, two renderers.

    The mapping: window → face, sunken surfaces (inputs) → panel, text →
    ink, secondary text → muted, frames → stroke, selection and links →
    the accent (the theme's own colour; #1056 review pass 3 confirmed the
    mapping and fixed the live re-render instead).
    HighlightedText takes the readable on-accent colour per scheme: white
    on the light accent (~5.4:1) and the dark face on the dark scheme's
    light accent (~8.9:1) — both above WCAG AA's 4.5:1."""
    t = current_palette()
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(t["face"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(t["ink"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(t["ink"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(t["muted"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(t["face"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(t["ink"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(t["accent"]))
    pal.setColor(
        QPalette.ColorRole.HighlightedText,
        QColor(t["face"]) if scheme_is_dark() else QColor(Qt.GlobalColor.white),
    )
    pal.setColor(QPalette.ColorRole.Link, QColor(t["accent"]))
    # #1056 review pass 3: the links wear the theme's own colour — the
    # accent — unconditionally. The review's "always pink / always blue"
    # reports were the live-flip defect, not this mapping: a rich-text
    # label kept its laid-out document, so the anchor never re-rendered
    # when the theme moved (fixed in gui_help's scheme handler). Both
    # link roles come from one token, so no anchor falls back to a
    # platform colour in either scheme (#1059).
    pal.setColor(QPalette.ColorRole.LinkVisited, QColor(t["accent"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(t["ink"]))
    for role in (
        QPalette.ColorRole.Light,
        QPalette.ColorRole.Midlight,
        QPalette.ColorRole.Mid,
        QPalette.ColorRole.Dark,
    ):
        pal.setColor(role, QColor(t["stroke"]))
    return pal


def install_app_identity(app) -> None:
    """Wear the product's desktop identity app-wide (#955). Every entry
    point calls it right after the QApplication exists and before its
    first window, so the desktop portal is offered a resolvable app ID —
    the installed application entry's name — instead of an empty string,
    which is what made every tray launch log
    ``qt.qpa.services: ... App info not found for ''``. Both names come
    from autostart, the module that owns and installs the desktop entry;
    never a second copy of the identity."""
    app.setApplicationName(APP_ENTRY_ID)
    app.setDesktopFileName(APP_ENTRY_ID)


def ensure_scheme_resolved(timeout_s: float = 2.0) -> None:
    """Resolve the desktop's colour scheme before the first bake, so the
    window's initial paint is the scheme's truth rather than a silent
    light guess that every surface then has to re-wear away (#1208). The
    portal answers within a second of the session; the wait is bounded, so
    a desktop with no portal proceeds after the timeout and stays light.
    Called by the window entry points before the first apply_app_palette."""
    deadline = time.monotonic() + timeout_s
    while _portal_scheme() is None and time.monotonic() < deadline:
        time.sleep(0.05)


def apply_app_palette() -> None:
    """Wear the identity palette app-wide (#836). Every entry point calls
    it after the QApplication exists, and the bridge calls it on every
    scheme change; it is a no-op before the application object exists."""
    app = QApplication.instance()
    if app is not None:
        app.setPalette(app_palette())


def rewear_windows() -> None:
    """Put the app palette back on every widget of every top-level window.
    The platform theme hands each native control a palette of its own at
    creation, and ``app.setPalette`` does not reach a widget that already
    carries one — the combo kept the desktop's light face inside the dark
    window (#1208). One walk of the windows on startup and on every scheme
    change so no surface wears a palette the scheme did not choose; the
    surfaces that own a deliberate palette (the help body's viewport, the
    hint grey) re-wear through their own hooks right after."""
    app = QApplication.instance()
    if app is None:
        return
    pal = app_palette()
    default = QPalette()
    for win in app.topLevelWidgets():
        for widget in win.findChildren(QWidget):
            # Only the widgets the platform theme handed a palette of their
            # own need putting back; the rest inherit the app palette and
            # would only cost a redundant repaint if touched.
            if widget.palette() != default:
                widget.setPalette(pal)
        if win.palette() != default:
            win.setPalette(pal)


# The bridge's palette path: every scheme change re-wears the palette.
# A module-level function, not a lambda, so no connection line carries a
# closure (#922).


def _apply_palette_on_scheme(_scheme: object) -> None:
    apply_app_palette()
    rewear_windows()


_bridge.scheme_changed.connect(_apply_palette_on_scheme)


def style_message_box(box) -> None:
    """#1158: the confirmation dialogs wear the scheme's tokens directly —
    surface, body ink and buttons from one palette — because the platform
    style renders parts of a QMessageBox outside the app palette's reach
    (the mixed-ink dialog under a dark theme: dark surface, dark body
    text, light buttons). ONE implementation for every confirmation box,
    the same token source the card and the app palette read: the box's
    surface is the face, the body ink is the ink, and the buttons wear
    the panel-and-stroke register the card's controls use."""
    t = current_palette()
    box.setStyleSheet(
        f"QMessageBox {{ background: {t['face']}; }}"
        f"QMessageBox QLabel {{ color: {t['ink']}; background: transparent; }}"
        f"QMessageBox QPushButton {{ background: {t['panel']}; color: {t['ink']}; }}"
        f"QMessageBox QPushButton:hover {{ border-color: {t['accent']}; }}"
    )


def style_tab_bar(tab_bar) -> None:
    """#677/#836: the tab strip in the scheme's tokens — unselected tabs
    quiet (muted on panel), the selected one raised (ink on face,
    blending into the pane), hover in the accent. ONE implementation
    every host's strip calls — the Monitor's and the standalone settings
    window's — so the two strips cannot drift (#836: no per-widget
    stylesheet drift). The padding is what keeps descenders (the "g" in
    "Typing/Stability") un-cropped whatever the platform style does.

    The stylesheet rule makes Qt draw the tabs itself, which stops the
    app-palette propagation at the QTabWidget: hosts that style a strip
    must re-wear the app palette on the QTabWidget on every scheme
    change (gui_wave's bridge does the app-wide half; the host resumes
    propagation below the bar — see monitor._apply_scheme_chrome and
    gui_settings._apply_tab_chrome)."""
    t = current_palette()
    tab_bar.setStyleSheet(
        f"QTabBar::tab {{ background: {t['panel']}; color: {t['muted']};"
        f" border: 1px solid {t['stroke']}; padding: 7px 14px; }}"
        f"QTabBar::tab:selected {{ background: {t['face']};"
        f" color: {t['ink']}; border-bottom-color: {t['face']}; }}"
        f"QTabBar::tab:hover:!selected {{ color: {t['accent']}; }}"
    )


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

    def showEvent(self, event) -> None:
        # #1024: re-showing the surface (the Monitor's Live tab round-trip,
        # the pill's Show/Hide) re-fits the QML root and requests a fresh
        # paint — a frozen field must not surface a stale render from a
        # surface the compositor invalidated while hidden. One
        # implementation for every host of the shared scope.
        super().showEvent(event)
        self._fit()
        root = self.rootObject()
        if root is not None:
            count = root.property("repaintRequest")
            if count is not None:
                root.setProperty("repaintRequest", int(count) + 1)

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
