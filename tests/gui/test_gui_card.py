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
    "amber": "--amber",
}


# The cloud's data-visualisation hues (#836): gui_wave carries them as the
# palette's one data family and the docs CSS carries the matching --cloud-*
# variables. The guard's mapping widens consciously here — the #836 design
# decision: the hues are data, not chrome, but they live in one table and
# cannot drift from the docs either. Not excluded, not left as drift.
_CLOUD_DOCS_VAR = {
    "violet": "--cloud-violet",
    "blue": "--cloud-blue",
    "teal": "--cloud-teal",
    "green": "--cloud-green",
    "orange": "--cloud-orange",
    "red": "--cloud-red",
    "fuchsia": "--cloud-fuchsia",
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


def test_cloud_hues_are_pinned_to_the_docs_css():
    # The history map's cloud hues (#836's consciously widened mapping):
    # the docs CSS carries the matching --cloud-* variables, both schemes.
    from type_as_you_speak import gui_wave

    text = DOCS_CSS.read_text(encoding="utf-8")
    for name, hues in (
        ("light", gui_wave.CLOUD_HUES_LIGHT),
        ("dark", gui_wave.CLOUD_HUES_DARK),
    ):
        for hue, value in hues.items():
            assert f"{_CLOUD_DOCS_VAR[hue]}: {value}" in text, (
                f"{name} cloud hue '{hue}' ({value}) no longer matches the docs CSS"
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


def test_action_rows_share_one_chrome_table(monkeypatch):
    """DRY follow-up to #689: the glyphs and colour roles live in gui_card's
    ONE table, and every surface that renders a card action row builds it
    from there — no surface may bake a glyph/colour pair inline again (the
    pill's row lagged the Live row's re-iconing that way, and the walk
    caught the disconnect)."""
    import inspect

    import pytest
    from PySide6.QtWidgets import QApplication, QPushButton

    try:
        from type_as_you_speak import gui_card, gui_status, gui_wave, monitor, pill
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)

    # The table covers every kind, and styling one button sets glyph,
    # colour role AND the register's chrome in a single call (#992).
    t = gui_wave.current_palette()
    for kind, (_glyph, role) in gui_card.ACTION_GLYPHS.items():
        btn = QPushButton()
        gui_card.style_action_button(btn, kind)
        assert not btn.icon().isNull(), kind
        sheet = btn.styleSheet()
        assert t[role] in sheet, kind
        assert t["panel"] in sheet and t["stroke"] in sheet, kind
        assert "border-radius: 8px" in sheet and "padding: 6px 14px" in sheet, kind

    # Every surface's chrome goes through the table: the pill's row and
    # the status panel call it directly; the Monitor delegates to gui_card's
    # one flip walk — no surface bakes a glyph/colour pair inline.
    for meth in (
        pill.PillWindow._apply_row_chrome,
        gui_status.StatusPanel._apply_button_chrome,
        gui_card.restyle_action_buttons,
    ):
        src = inspect.getsource(meth)
        assert "style_action_button" in src
        assert 'glyph_icon("' not in src
    assert "restyle_action_buttons" in inspect.getsource(
        monitor.MonitorWindow._restyle_action_buttons
    )


def test_the_register_walk_rewears_and_unstyle_clears(monkeypatch):
    """#992: a styled button remembers its kind, so ONE walk
    (restyle_action_buttons) re-wears the register on every scheme flip;
    unstyle_action_button clears glyph, stylesheet AND the memory — the
    unavailable Toggle's stance (#688): it promises no action, so it
    wears nothing, and a later walk leaves it be."""
    import pytest

    try:
        from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

        from type_as_you_speak import gui_card, gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: False)

    host = QWidget()
    lay = QHBoxLayout(host)
    role_btn = QPushButton()
    plain_btn = QPushButton()
    lay.addWidget(role_btn)
    lay.addWidget(plain_btn)
    gui_card.style_action_button(role_btn, "copy")
    gui_card.style_plain_button(plain_btn)

    # A flip to dark re-wears both from the new palette.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_card.restyle_action_buttons(host)
    dark = gui_wave.current_palette()
    assert dark["panel"] in role_btn.styleSheet()
    assert dark["ink"] in plain_btn.styleSheet()

    # Unstyle clears everything — including the memory the walk reads.
    gui_card.unstyle_action_button(role_btn)
    assert role_btn.styleSheet() == ""
    assert role_btn.icon().isNull()
    assert role_btn.property(gui_card.ACTION_KIND_PROPERTY) is None
    gui_card.restyle_action_buttons(host)
    assert role_btn.styleSheet() == "", "the walk re-wore an unstyled button"

    # The unavailable stance (#688's quiet word, #992's chrome): no
    # glyph, the muted word, the register's surface — and the walk
    # re-wears it like any other kind.
    toggled = QPushButton()
    lay.addWidget(toggled)
    gui_card.style_unavailable_button(toggled)
    assert toggled.icon().isNull()
    assert dark["muted"] in toggled.styleSheet()
    assert dark["panel"] in toggled.styleSheet()
    gui_card.restyle_action_buttons(host)
    assert dark["panel"] in toggled.styleSheet(), "the walk dropped the Toggle"


def test_session_kind_maps_the_word_or_says_nothing():
    import pytest

    try:
        from type_as_you_speak import gui_card
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    assert gui_card.session_kind("Stop", "Stop", "Start") == "stop"
    assert gui_card.session_kind("Start", "Stop", "Start") == "start"
    assert gui_card.session_kind("Toggle", "Stop", "Start") is None


def test_session_controls_place_at_the_row_end(monkeypatch):
    """#703: the placement of the session controls lives in gui_card's
    one helper — stretch, Cancel, Start/Stop — and both card surfaces
    place them through it (the Live row via relocate_session_controls,
    the pill's row directly), so the two rows cannot drift the way the
    pill's row did before the walk of 2026-12-27."""
    import inspect

    import pytest
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton

    try:
        from type_as_you_speak import gui_card, gui_status, pill
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])

    # The helper's own contract: a stretch, then Cancel, then Start/Stop.
    row = QHBoxLayout()
    lead = QPushButton("Lead")
    cancel = QPushButton("Cancel")
    session = QPushButton("Start")
    row.addWidget(lead)
    gui_card.place_session_controls_end(row, cancel, session)
    assert [row.itemAt(i).widget() for i in range(row.count())] == [
        lead,
        None,
        cancel,
        session,
    ]

    # #1031: the Monitor's row carries no Cancel — the helper accepts a
    # missing one (the pill's row keeps passing its own, so discard stays
    # one click away there).
    row_no_cancel = QHBoxLayout()
    lead2 = QPushButton("Lead")
    session2 = QPushButton("Start")
    row_no_cancel.addWidget(lead2)
    gui_card.place_session_controls_end(row_no_cancel, None, session2)
    assert [row_no_cancel.itemAt(i).widget() for i in range(row_no_cancel.count())] == [
        lead2,
        None,
        session2,
    ]

    # Both surfaces place through it — the Live row via the panel's
    # relocate, the pill's row directly in its build.
    src_status = inspect.getsource(gui_status.StatusPanel.relocate_session_controls)
    assert "place_session_controls_end" in src_status
    src_pill = inspect.getsource(pill.PillWindow.__init__)
    assert "place_session_controls_end" in src_pill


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
    assert "a413ec" in card.dot.styleSheet()  # light accent dot

    # A scheme flip restyles the chrome live and repaints.
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    card._scheme_changed(Qt.ColorScheme.Dark)
    assert "cdcdf4" in card.status.styleSheet()  # dark ink on the status line
    assert "dea6f7" in card.dot.styleSheet()  # dark accent dot
    card.deleteLater()


def test_glyph_icon_centres_its_ink(monkeypatch):
    """#688: the inline glyphs rode the baseline, not the text's centre;
    the helper draws the glyph centred in its own pixmap, so Qt centres
    icon and text as one unit. The ink's bounding box sits at the
    pixmap's centre."""
    import pytest

    try:
        from PySide6.QtWidgets import QApplication

        from type_as_you_speak import gui_card
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    pix = gui_card.glyph_icon("▶", "#ffffff", 16).pixmap(16, 16)
    img = pix.toImage()
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            if (img.pixel(x, y) >> 24) & 0xFF > 32:
                xs.append(x)
                ys.append(y)
    assert xs and ys, "the glyph drew no ink"
    cx = (min(xs) + max(xs)) / 2.0
    cy = (min(ys) + max(ys)) / 2.0
    assert abs(cx - (img.width() - 1) / 2.0) <= 1.0
    assert abs(cy - (img.height() - 1) / 2.0) <= 1.0


def test_glyph_icon_fallback_keeps_the_requested_colour(monkeypatch):
    """The fallback path (a machine whose fonts lack the glyph — the CI
    runners have no emoji font) must carry the requested colour: the
    scheme flip has to redraw the fallback like every other glyph
    (#716's CI walk). An unassigned private-use codepoint stands in for
    "no font has this"."""
    import pytest

    try:
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication

        from type_as_you_speak import gui_card
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])

    img = gui_card.glyph_icon("\U000f0000", "#ff0000", 16).pixmap(16, 16).toImage()
    # Premultiplied alpha would scale the channels by alpha; sample the
    # raw colour instead.
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    red = [
        (img.pixel(x, y) >> 24 & 0xFF) > 32
        and (img.pixel(x, y) >> 16) & 0xFF > 200
        and (img.pixel(x, y) >> 8 & 0xFF) < 80
        and (img.pixel(x, y) & 0xFF) < 80
        for y in range(img.height())
        for x in range(img.width())
    ]
    assert any(red), "the fallback drew no ink in the requested colour"


def test_action_row_leaves_room_above_the_buttons(monkeypatch):
    """#686: the buttons no longer sit hard against the transcript
    box's bottom edge — the shared card's action row carries top
    breathing room, and both surfaces that render it get it."""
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
    margins = card.actions.contentsMargins()
    assert margins.top() >= 8, "the action row needs room above the buttons"
    card.deleteLater()


def test_card_has_no_faux_top_bar_or_drag_machinery(monkeypatch):
    """#682: the faux top bar is gone — the window title lives in the
    desktop's native decoration — and with it the client-side drag
    (#676), which a Wayland compositor ignores anyway. The card is the
    shared parts and nothing else."""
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
    assert not hasattr(card, "top_bar"), "the faux top bar is gone (#682)"
    assert not hasattr(card, "title"), "the window title lives in the decoration"
    assert not hasattr(gui_card, "Grip"), "the drag grip went with the top bar"
    assert not hasattr(gui_card, "WindowDragger"), "client-side drag is gone (#682)"
    # The card is the shared parts: wave band, status line, transcript, row.
    assert card.wave is not None
    assert card.status_row is not None
    assert card.transcript is not None
    assert card.actions is not None
    card.deleteLater()


def test_card_can_host_no_action_row(monkeypatch):
    """#993: the Monitor's card hosts no action row — its controls ride the
    window's global bottom row instead (the #671 drift the issue accepts:
    the pill keeps its own row, the card keeps wave/status/transcript).
    ``actions=False`` builds the card without the row; the default keeps
    it, so the pill's surface is unchanged."""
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

    card = gui_card.DictationCard(actions=False)
    assert card.actions is None
    assert card._actions_row is None
    # The shared parts remain — the card is chrome minus the row.
    assert card.wave is not None
    assert card.status_row is not None
    assert card.transcript is not None
    lay = card.layout()
    laid = [lay.itemAt(i).widget() for i in range(lay.count())]
    assert laid == [card.wave, card.status_row, card.box]
    card.deleteLater()

    default = gui_card.DictationCard()
    assert default.actions is not None
    default.deleteLater()


def test_double_click_on_display_surfaces_toggles(monkeypatch):
    """#682: one double-click affordance for both hosts — the wave band
    and the status line toggle; a single click is inert; the transcript
    keeps mouse selection (it carries no filter)."""
    import pytest

    try:
        from PySide6.QtCore import QEvent, QPoint, Qt
        from PySide6.QtGui import QMouseEvent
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
    calls: list = []
    card.set_double_click_toggle(lambda: calls.append(1))

    def send(surface, etype):
        centre = surface.mapToGlobal(QPoint(5, 5))
        QApplication.sendEvent(
            surface,
            QMouseEvent(
                etype,
                QPoint(5, 5),
                centre,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

    send(card.wave, QEvent.Type.MouseButtonDblClick)
    send(card.status_row, QEvent.Type.MouseButtonDblClick)
    assert calls == [1, 1], "a double click toggles on both display surfaces"
    send(card.wave, QEvent.Type.MouseButtonPress)
    send(card.transcript, QEvent.Type.MouseButtonDblClick)
    assert calls == [1, 1], "a single click is inert; the transcript is not a surface"
    card.deleteLater()
