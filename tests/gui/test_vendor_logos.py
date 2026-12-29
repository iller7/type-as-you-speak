"""#750: the vendor identity layer — every engine carries its vendor's logo,
byline and model-weights licence line, rendered scheme-aware from the bundled
SVG marks. The marks are decorative: the words carry the facts, so the
licence lines live in one metadata table (gui_vendors) instead of buried in
hover prose, and the Help panel's engine tips lead with them."""

import base64

import pytest
from PySide6.QtGui import QColor, QImage

from type_as_you_speak import gui_data, gui_vendors, gui_wave

# The engines this product ships — the metadata table must cover exactly
# these, no more and no fewer.
_ENGINES = {"whisper", "cohere", "granite", "parakeet"}


@pytest.fixture
def qapp(monkeypatch):
    """A bare offscreen QApplication — the rendering tests need no window."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    yield


def _opaque_colors(img, limit=200):
    """The distinct RGB colours of the image's opaque pixels (sampled)."""
    seen = set()
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            if c.alpha() > 200:
                seen.add((c.red(), c.green(), c.blue()))
                if len(seen) >= limit:
                    return seen
    return seen


def _close(a, b, tol=10):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_every_engine_has_a_vendor_with_licence_and_logo():
    assert set(gui_vendors.VENDORS) == _ENGINES
    for engine, vendor in gui_vendors.VENDORS.items():
        assert vendor.engine == engine
        assert vendor.name, engine
        assert vendor.licence.startswith("Model weights:"), engine
        assert (gui_vendors.ICONS_DIR / vendor.svg).is_file(), engine


def test_licence_lines_are_the_verified_ones():
    # Verified against the model cards / licence files on 2026-12-28 (#750).
    assert "CC-BY-4.0" in gui_vendors.VENDORS["parakeet"].licence
    assert "Apache 2.0" in gui_vendors.VENDORS["granite"].licence
    assert "Apache 2.0" in gui_vendors.VENDORS["cohere"].licence
    assert "MIT" in gui_vendors.VENDORS["whisper"].licence


def test_tips_carry_no_embedded_licence_sentences():
    """The licence moved out of the hover prose into the vendor table: one
    implementation, so the radio row and the Help panel cannot drift."""
    for engine in _ENGINES:
        assert "Model weights" not in gui_data.TIPS[f"engine_{engine}"]


def test_for_tip_maps_each_engine_tip(qapp):
    for engine in _ENGINES:
        vendor = gui_vendors.for_tip(gui_data.TIPS[f"engine_{engine}"])
        assert vendor is not None and vendor.engine == engine
    assert gui_vendors.for_tip("some other field's tip") is None


def test_ink_marks_render_in_the_scheme_ink(qapp):
    """The single-colour marks (OpenAI, NVIDIA) take the palette's ink, so
    they read on both schemes. The marks are fine line art at this size, so
    the check is the hue of every painted pixel, not exact coverage."""
    expected = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    for engine in ("whisper", "parakeet"):
        img = gui_vendors.logo_pixmap(engine, 18).toImage()
        # Alpha > 32 skips the invisible fringe, where premultiplied-alpha
        # rounding leaves the hue as noise.
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 50, f"{engine}: the mark rendered nothing"
        assert all(_close(c, expected, 3) for c in painted), (
            f"{engine}: mark colours outside the palette ink"
        )


def test_brand_marks_keep_their_source_colours(qapp):
    cohere = _opaque_colors(gui_vendors.logo_pixmap("cohere", 18).toImage())
    assert any(_close(c, QColor("#355146").getRgb()[:3]) for c in cohere)
    assert any(_close(c, QColor("#d18ee2").getRgb()[:3]) for c in cohere)
    ibm = _opaque_colors(gui_vendors.logo_pixmap("granite", 18).toImage())
    assert any(_close(c, QColor("#1f70c1").getRgb()[:3]) for c in ibm)


def test_logo_pixmap_scales_by_the_viewbox_and_caches(qapp):
    sq = gui_vendors.logo_pixmap("whisper", 18)
    assert (sq.width(), sq.height()) == (18, 18)
    # IBM's mark is the wide 8-bar wordmark: the cap lands it a little
    # wider than the square marks but a shade shorter, aspect kept (#750,
    # maintainer's screenshot review).
    ibm = gui_vendors.logo_pixmap("granite", 18)
    assert (ibm.width(), ibm.height()) == (40, 15)
    # Same scheme and size: one cached pixmap, not a re-render.
    assert gui_vendors.logo_pixmap("whisper", 18) is sq


def test_ink_mark_follows_the_scheme(qapp, monkeypatch):
    light = gui_vendors.logo_pixmap("whisper", 18)
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    dark = gui_vendors.logo_pixmap("whisper", 18)
    assert dark is not light
    assert gui_vendors.logo_pixmap("whisper", 18) is dark


def test_rich_raster_supersamples_the_mark_for_the_panel(qapp):
    """QTextDocument draws inline images at fractional positions and
    resamples them, so a 1:1 raster comes out soft-jagged in the Help
    panel's HTML (#750, maintainer's review). The rich-text path therefore
    gets the mark at RICH_SCALE times the logical size — the HTML's
    width/height still carry the logical geometry, and the radios keep the
    crisp 1:1 raster."""
    ibm = gui_vendors.logo_rich_pixmap("granite", 18)
    assert (ibm.width(), ibm.height()) == (
        40 * gui_vendors.RICH_SCALE,
        15 * gui_vendors.RICH_SCALE,
    )
    sq = gui_vendors.logo_rich_pixmap("whisper", 18)
    assert (sq.width(), sq.height()) == (
        18 * gui_vendors.RICH_SCALE,
        18 * gui_vendors.RICH_SCALE,
    )
    # Same scheme and size: cached, not re-rendered.
    assert gui_vendors.logo_rich_pixmap("granite", 18) is ibm


def test_help_panel_img_carries_the_logical_geometry(qapp):
    """The supersampled resource must not leak into the layout: the HTML's
    width/height stay at the logical size, exactly as the radios show it."""
    from type_as_you_speak.gui_help import HelpPanel

    panel = HelpPanel()
    panel.show_tip("Granite", gui_data.TIPS["engine_granite"])
    html = panel._body.toHtml()
    assert 'width="40"' in html and 'height="15"' in html


def test_help_panel_leads_engine_tips_with_vendor_and_licence(qapp):
    from type_as_you_speak.gui_help import HelpPanel

    panel = HelpPanel()
    panel.show_tip("Whisper", gui_data.TIPS["engine_whisper"])
    html = panel._body.toHtml()
    assert 'src="vendor-whisper"' in html
    assert "by OpenAI" in html
    assert "Model weights: MIT." in html
    # The tip's own words still follow.
    assert "default engine" in html
    # A non-engine tip stays plain: no logo, no vendor block.
    panel.show_tip("Language", gui_data.TIPS["language"])
    assert "<img" not in panel._body.toHtml()


def test_help_panel_renders_the_logo_pixels(qapp):
    """End-to-end: the resource key resolves and the mark actually paints
    where the ``<img>`` sits — a broken key would leave that region blank.
    The tip's words follow to the right of the box, so they cannot mask a
    blank mark."""
    from type_as_you_speak.gui_help import HelpPanel

    panel = HelpPanel()
    panel.resize(320, 160)
    panel.show_tip("Whisper", gui_data.TIPS["engine_whisper"])
    img = panel._body.grab().toImage()
    # The mark sits at the start of the first paragraph (frame border plus
    # the document margin); scan its box for any non-background pixel.
    painted = sum(
        1
        for y in range(3, 26)
        for x in range(3, 26)
        if img.pixelColor(x, y).getRgb()[:3] != (255, 255, 255)
    )
    assert painted >= 30, (
        f"the vendor mark did not paint in the Help panel ({painted} px)"
    )


def test_model_radios_carry_their_vendor_logo(history_env):
    window = history_env
    page = window._pages["model"]
    for engine in _ENGINES:
        rb = page._eng_btns[engine]
        assert not rb.icon().isNull(), engine
        pixmap = gui_vendors.logo_pixmap(engine, gui_vendors.LOGO_HEIGHT)
        assert rb.iconSize() == pixmap.size(), engine


def test_a_missing_mark_degrades_instead_of_crashing(qapp, monkeypatch, tmp_path):
    """A broken install (mark file gone) must not brick the surfaces that
    host it: the logo helper returns None, the radio stays icon-less and
    the Help panel falls back to the tip's plain words."""
    from type_as_you_speak.gui_help import HelpPanel

    monkeypatch.setattr(gui_vendors, "ICONS_DIR", tmp_path)
    assert gui_vendors.logo_pixmap("whisper", 18) is None
    assert gui_vendors.logo_rich_pixmap("whisper", 18) is None
    assert gui_vendors.link_badge_uri("github", gui_vendors.LINK_HEIGHT) is None
    panel = HelpPanel()
    panel.show_tip("Whisper", gui_data.TIPS["engine_whisper"])
    assert "<img" not in panel._body.toHtml()
    assert "default engine" in panel._body.toHtml()


# --- The About page's link badges (#910) ----------------------------------


def test_every_link_mark_exists_and_renders(qapp):
    for name in gui_vendors.LINK_MARKS:
        assert (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).is_file(), name
        uri = gui_vendors.link_badge_uri(name, gui_vendors.LINK_HEIGHT)
        assert uri is not None and uri.startswith("data:image/png;base64,"), name
        img = QImage.fromData(base64.b64decode(uri.split(",", 1)[1]))
        # Supersampled for rich text (the RICH_SCALE path), square marks.
        assert (img.width(), img.height()) == (
            gui_vendors.LINK_HEIGHT * gui_vendors.RICH_SCALE,
            gui_vendors.LINK_HEIGHT * gui_vendors.RICH_SCALE,
        ), name


def test_link_badges_render_in_the_scheme_ink(qapp):
    """The scheme-aware marks (github, issues) take the palette's ink like
    the single-colour vendor marks, so they read on both schemes (#930)."""
    expected = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    for name in ("github", "issues"):
        uri = gui_vendors.link_badge_uri(name, gui_vendors.LINK_HEIGHT)
        img = QImage.fromData(base64.b64decode(uri.split(",", 1)[1]))
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 50, f"{name}: the badge rendered nothing"
        assert all(_close(c, expected, 3) for c in painted), (
            f"{name}: badge colours outside the palette ink"
        )


# The donation pair's muted brand hues (#933): the hue angle is the brand's
# own, verified from its published CSS rather than memory (#930) — Ko-fi red
# in ko-fi.com's homepage stylesheet, Sponsors pink in GitHub's production
# asset bundle — desaturated to S=0.45 and lightness walked down until the
# tone clears the product's control-colour contract (>= 3:1 against both
# PALETTE_LIGHT and PALETTE_DARK faces). The vivid brand saturation (100% /
# 79%) read as an alarm on the desktop walk.
_LINK_BRAND_HUES = {"kofi": "#C66A69", "sponsor": "#C4639D"}


def test_the_donation_marks_bake_their_brand_hues(qapp):
    """#930/#933: Ko-fi and Sponsor carry their muted brand hues instead of
    the scheme ink; github and issues keep the ink. The hue lives in the
    file, so the render-time swap never touches it."""
    for name, hue in _LINK_BRAND_HUES.items():
        text = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).read_text(
            encoding="utf-8"
        )
        assert hue.upper() in text.upper(), name
        assert gui_vendors.INK_TOKEN not in text, name
        uri = gui_vendors.link_badge_uri(name, gui_vendors.LINK_HEIGHT)
        img = QImage.fromData(base64.b64decode(uri.split(",", 1)[1]))
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 50, f"{name}: the badge rendered nothing"
        # Tol 6, not the ink test's 3: a bright hue's antialiased fringe
        # shifts a few counts through the PNG round-trip (measured worst
        # 4), and the hue — not the fringe — is the claim.
        assert all(_close(c, QColor(hue).getRgb()[:3], 6) for c in painted), (
            f"{name}: badge colours outside the brand hue"
        )
    # The scheme-aware pair is the complement: the ink token, no brand hue.
    for name in ("github", "issues"):
        text = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).read_text(
            encoding="utf-8"
        )
        assert gui_vendors.INK_TOKEN in text, name


def test_the_brand_hues_do_not_follow_the_scheme(qapp, monkeypatch):
    """The fixed hues are scheme-invariant: the ink swap is a no-op for
    them, so both schemes render the identical badge (the cache still keys
    the scheme, exactly as the vendor marks')."""
    light = gui_vendors.link_badge_uri("kofi", gui_vendors.LINK_HEIGHT)
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    monkeypatch.setattr(gui_wave, "current_palette", lambda: {"ink": "#f5f5f5"})
    dark = gui_vendors.link_badge_uri("kofi", gui_vendors.LINK_HEIGHT)
    assert dark is not None and dark == light


def test_link_badges_follow_the_scheme(qapp, monkeypatch):
    # The cache keys the scheme (as the vendor marks do) and the ink comes
    # from the active palette, so a scheme change re-renders a new badge.
    light = gui_vendors.link_badge_uri("github", gui_vendors.LINK_HEIGHT)
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    monkeypatch.setattr(gui_wave, "current_palette", lambda: {"ink": "#f5f5f5"})
    dark = gui_vendors.link_badge_uri("github", gui_vendors.LINK_HEIGHT)
    assert dark is not None and dark != light
