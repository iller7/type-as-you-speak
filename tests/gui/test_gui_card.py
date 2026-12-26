"""The shared dictation card (#671): the docs illustration's language as ONE
widget used by BOTH the floating pill and the Monitor's Live tab, so the two
live surfaces cannot drift apart — the same philosophy as the shared
waveform.qml.

The palette lives in one Python table (gui_wave.PALETTE_*) and must stay
pinned to the documentation's CSS values; the QML's built-in colour defaults
must stay equal to the dark table so a host that cannot override (the panel
applet) renders the identity look.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS_CSS = ROOT / "docs" / "assets" / "site.css"
PACKAGE_SCOPE = ROOT / "src" / "type_as_you_speak" / "waveform.qml"

# The card/table names -> the docs CSS custom-property names they mirror.
_DOCS_VAR = {
    "face": "--surface",
    "panel": "--panel",
    "stroke": "--stroke",
    "ink": "--ink",
    "muted": "--muted",
    "accent": "--accent",
    "tint": "--tint",
    "danger": "--danger",
}


def test_palette_values_are_pinned_to_the_docs_css():
    # Every token the card paints must be the docs' value, both schemes —
    # the illustration is the product's identity, the app mirrors it.
    from type_as_you_speak import gui_wave

    text = DOCS_CSS.read_text(encoding="utf-8")
    for name, palette in (
        ("light", gui_wave.PALETTE_LIGHT),
        ("dark", gui_wave.PALETTE_DARK),
    ):
        for key, value in palette.items():
            assert f"{_DOCS_VAR[key]}: {value}" in text, (
                f"{name} palette '{key}' ({value}) no longer matches the docs CSS"
            )


def test_qml_colour_defaults_match_the_dark_palette():
    # The applet cannot override the scope's colours; its look must be the
    # identity (dark) palette.
    from type_as_you_speak import gui_wave

    text = PACKAGE_SCOPE.read_text(encoding="utf-8")
    for prop, key in (
        ("faceColor", "face"),
        ("accentColor", "accent"),
        ("tintColor", "tint"),
    ):
        match = re.search(rf"property color {prop}: \"(#[0-9a-f]{{6}})\"", text)
        assert match, f"waveform.qml no longer declares a default for {prop}"
        assert match.group(1) == gui_wave.PALETTE_DARK[key], (
            f"{prop} default drifted from PALETTE_DARK[{key!r}]"
        )


def test_both_live_surfaces_render_from_one_card():
    # The pill and the Monitor must share the ONE card implementation.
    import inspect

    from type_as_you_speak import monitor, pill

    src_pill = inspect.getsource(pill.PillWindow.__init__)
    src_monitor = inspect.getsource(monitor.MonitorWindow._build_monitor_tab)
    assert "gui_card.DictationCard(" in src_pill
    assert "gui_card.DictationCard(" in src_monitor


def test_card_status_and_scheme_restyle(monkeypatch):
    import pytest

    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        from type_as_you_speak import gui_card, gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    card = gui_card.DictationCard()
    card.show()
    card.set_status("Listening")
    assert card.status.text() == "Listening"
    assert "5f5c77" in card.title.styleSheet()  # light muted on the title

    # A scheme flip restyles the chrome live and repaints.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    card._scheme_changed(Qt.ColorScheme.Dark)
    assert "babade" in card.title.styleSheet()  # dark muted on the title
    assert "cdcdf4" in card.status.styleSheet()  # dark ink on the status line
    assert "dea6f7" in card.dot.styleSheet()  # dark accent dot
    card.deleteLater()


def test_top_bar_fakes_no_decorations(monkeypatch):
    """#677: the illustration's window dots stand for the DE's real
    decorations — our surfaces do not fake them, and the decorative
    diamond glyph slot is gone. The title stays centred between two
    stretches."""
    import pytest

    try:
        from PySide6.QtWidgets import QApplication

        from type_as_you_speak import gui_card, gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)
    card = gui_card.DictationCard()
    card.show()
    assert not hasattr(card, "dots"), "the faux window dots are gone (#677)"
    assert not hasattr(card, "glyph"), "the decorative glyph slot is gone (#677)"
    bar = card.top_bar.layout()
    assert bar.count() == 3, "the top bar is stretch, title, stretch"
    assert bar.itemAt(1).widget() is card.title
    assert bar.itemAt(0).widget() is None, "the title is flanked by stretches"
    assert bar.itemAt(2).widget() is None, "the title is flanked by stretches"
    card.deleteLater()
