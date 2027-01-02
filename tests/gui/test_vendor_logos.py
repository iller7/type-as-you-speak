"""#750: the vendor identity layer — every engine carries its vendor's logo,
byline and model-weights licence line, rendered scheme-aware from the bundled
SVG marks. The marks are decorative: the words carry the facts, so the
licence lines live in one metadata table (gui_vendors) instead of buried in
hover prose, and the Help panel's engine tips lead with them."""

import pytest
from PySide6.QtGui import QColor

from type_as_you_speak import gui_data, gui_vendors, gui_wave


@pytest.fixture(autouse=True)
def _silent_portal(monkeypatch):
    """#1194: the portal probe is a machine fact — these marks test the
    scheme seam, not the desktop's own report."""
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)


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


def test_two_dark_themes_mark_distinctly(qapp):
    """#1082: the mark follows the palette (#1058) — so two themes of the
    same darkness mark distinctly: Dracula's ink is #f8f8f2, the dark
    palette's #cdcdf4, and a cache keyed on the binary darkness flag
    served one theme's mark under the other's (found by #1080's theme
    write-back test: a Dracula bake answered a Dark re-bake). The key
    carries the fact that determines the render — the resolved ink."""

    def first_painted_rgb(name):
        img = gui_vendors.logo_pixmap(name, 18).toImage()
        for y in range(img.height()):
            for x in range(img.width()):
                colour = img.pixelColor(x, y)
                if colour.alpha() > 32:
                    return colour.getRgb()[:3]
        return None

    gui_wave.set_appearance("dracula")
    try:
        dracula_px = first_painted_rgb("cuda")
        dracula_ink = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
        gui_wave.set_appearance("dark")
        dark_px = first_painted_rgb("cuda")
        dark_ink = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    finally:
        gui_wave.set_appearance(None)  # leave no cache behind for other tests
    assert dracula_px is not None and dark_px is not None
    assert _close(dracula_px, dracula_ink, 3)
    assert _close(dark_px, dark_ink, 3)


def test_rich_rasters_ship_at_device_resolution(qapp):
    """#947: QTextDocument resamples <img> rasters with point sampling —
    proven with a synthetic 3:1 pattern that comes back as binary
    alternation, never greyed — so a supersampled raster grains every thin
    edge that misses its grid, while a raster equal to the slot's
    device-pixel geometry blits pixel-identical (verified offscreen, bare
    and inside a valign="middle" row). The rich-text marks therefore ship
    at device resolution — logical x round(dpr), 1:1 at the offscreen dpr
    — and the HTML's width/height still carry the logical geometry. The
    #750-era supersample ("headroom to soften into") is what #947 removes:
    it guaranteed a mismatch, so every badge was point-sampled."""
    ibm = gui_vendors.mark_pixmap("granite", 18)
    assert (ibm.width(), ibm.height()) == (40, 15)
    sq = gui_vendors.mark_pixmap("whisper", 18)
    assert (sq.width(), sq.height()) == (18, 18)
    # Same scheme and size: cached, not re-rendered.
    assert gui_vendors.mark_pixmap("granite", 18) is ibm


def test_help_panel_img_carries_the_logical_geometry(qapp):
    """The device-resolution resource must not leak into the layout: the
    HTML's width/height stay at the logical size, exactly as the radios
    show it (#947 keeps the slot logical; the blit is 1:1)."""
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


def test_device_marks_cover_every_option(qapp):
    """#1058/#1066/#1073: the Device row's options all wear marks — cuda the
    NVIDIA silhouette, rocm the AMD one, and the two vendor-less options
    the generic originals: a processor chip for cpu, a processor chip with
    a sparkle die for auto (#1073 replaced the wand so the row reads
    processor-family). Every mark is a square single-colour silhouette
    rendered like the engines' square marks; the generic pair takes the
    scheme's ink like the vendor silhouettes do."""
    assert gui_vendors.DEVICE_MARKS == {
        "auto": "device-auto.svg",
        "cuda": "vendor-nvidia.svg",
        "rocm": "vendor-amd.svg",
        "cpu": "device-cpu.svg",
    }
    for device, svg in gui_vendors.DEVICE_MARKS.items():
        assert (gui_vendors.ICONS_DIR / svg).is_file(), device
        pixmap = gui_vendors.logo_pixmap(device, gui_vendors.LOGO_HEIGHT)
        assert pixmap is not None, device
        assert (pixmap.width(), pixmap.height()) == (
            gui_vendors.LOGO_HEIGHT,
            gui_vendors.LOGO_HEIGHT,
        ), device
    # The generic pair are ink marks: their painted pixels are the
    # palette's ink, the vendor silhouettes' contract.
    expected = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    for device in ("auto", "cpu"):
        img = gui_vendors.logo_pixmap(device, gui_vendors.LOGO_HEIGHT).toImage()
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 30, f"{device}: the mark rendered nothing"
        assert all(_close(c, expected, 3) for c in painted), (
            f"{device}: mark colours outside the palette ink"
        )


def test_auto_and_cpu_marks_are_distinguishable(qapp):
    """#1073: Auto and CPU share the processor-chip family (same body and
    pins), but the row must stay legible at a glance — the sparkle die vs
    the plain square die. The two rendered marks are therefore not the
    same pixels; a future edit that converges them fails here."""
    auto = gui_vendors.logo_pixmap("auto", gui_vendors.LOGO_HEIGHT).toImage()
    cpu = gui_vendors.logo_pixmap("cpu", gui_vendors.LOGO_HEIGHT).toImage()
    assert auto.size() == cpu.size()
    differing = sum(
        1
        for y in range(auto.height())
        for x in range(auto.width())
        if auto.pixelColor(x, y) != cpu.pixelColor(x, y)
    )
    assert differing > 0, (
        "Auto and CPU marks are identical — the row loses its at-a-glance distinction"
    )


def test_cpu_marks_list_the_vendor_icons(qapp):
    """#1068: the CPU option's icon list — the detected vendor's mark
    when the vendor is known (the same simple-icons sources as the GPU
    options'), the generic processor chip when it isn't. The list lives
    in gui_vendors so the radio's build stays a lookup, and the vendor
    marks ink like every other mark: painted pixels are the palette's
    ink."""
    assert gui_vendors.CPU_MARKS == {
        "amd": "vendor-amd.svg",
        "intel": "vendor-intel.svg",
    }
    assert gui_vendors.cpu_mark_name("amd") == "amd"
    assert gui_vendors.cpu_mark_name("intel") == "intel"
    assert gui_vendors.cpu_mark_name(None) == "cpu"
    assert gui_vendors.cpu_mark_name("riscv") == "cpu"
    expected = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    for name in ("amd", "intel"):
        assert (gui_vendors.ICONS_DIR / gui_vendors.CPU_MARKS[name]).is_file(), name
        pixmap = gui_vendors.logo_pixmap(name, gui_vendors.LOGO_HEIGHT)
        assert pixmap is not None, name
        img = pixmap.toImage()
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 30, f"{name}: the mark rendered nothing"
        assert all(_close(c, expected, 3) for c in painted), (
            f"{name}: mark colours outside the palette ink"
        )


def test_device_radios_carry_their_vendor_logo(history_env):
    """#1058/#1066/#1068: every device radio wears its mark exactly as
    the engine radios do — the icon rides at the mark's own size. A
    disabled radio (no detected card) still wears its mark: the mark
    identifies the option, the disabled state is the radio's own dimming
    and its tip. The CPU radio wears the detected vendor's mark from the
    CPU list (#1068) — the fixture stubs the detection, so the pin reads
    the same on an Intel and an AMD runner."""
    window = history_env
    page = window._pages["model"]
    for device in ("auto", "cuda", "rocm"):
        rb = page._dev_btns[device]
        assert not rb.icon().isNull(), device
        pixmap = gui_vendors.logo_pixmap(device, gui_vendors.LOGO_HEIGHT)
        assert rb.iconSize() == pixmap.size(), device
    rb = page._dev_btns["cpu"]
    assert not rb.icon().isNull()
    pixmap = gui_vendors.logo_pixmap("amd", gui_vendors.LOGO_HEIGHT)
    assert rb.iconSize() == pixmap.size()
    # The pixels are the vendor's mark, not the generic chip's.
    generic = gui_vendors.logo_pixmap("cpu", gui_vendors.LOGO_HEIGHT)
    assert rb.icon().pixmap(rb.iconSize()) != generic


def test_the_device_row_names_what_it_does(history_env):
    """#1068: the Auto label states the fallback order; the CPU label is
    the processor's own name as the system reports it — the fixture
    stubs the detection (CI runners differ in vendor), and a failed
    detection degrades to the plain CPU word (pinned at the lookup)."""
    window = history_env
    page = window._pages["model"]
    assert page._dev_btns["auto"].text() == "Auto (GPU first -> CPU)"
    assert page._dev_btns["cpu"].text() == "Test CPU 9000"


def test_device_logos_re_wear_on_a_scheme_flip(history_env):
    """#1058: the scheme change re-bakes the device marks with the new
    scheme's ink — the engines' contract (#922) extended to the Device row:
    the mark tracks the palette, it is not baked once."""
    window = history_env
    page = window._pages["model"]
    rb = page._dev_btns["cuda"]

    def first_painted_rgb():
        img = rb.icon().pixmap(rb.iconSize()).toImage()
        for y in range(img.height()):
            for x in range(img.width()):
                colour = img.pixelColor(x, y)
                if colour.alpha() > 32:
                    return colour.getRgb()[:3]
        return None

    # Pin the starting scheme first: the light→dark walk below is the
    # guaranteed-visible transition (the offscreen default scheme is the
    # platform's, not a constant).
    gui_wave.set_appearance("light")
    before = first_painted_rgb()
    gui_wave.set_appearance("dark")
    try:
        # The bridge's signal already re-baked through the watcher; the
        # explicit call is the same hook, idempotent.
        page._on_scheme_page()
        after = first_painted_rgb()
        dark_ink = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    finally:
        gui_wave.set_appearance(None)  # leave no cache behind for other tests
    assert before is not None and after is not None
    assert after != before
    assert _close(after, dark_ink, 3)


def test_a_missing_mark_degrades_instead_of_crashing(qapp, monkeypatch, tmp_path):
    """A broken install (mark file gone) must not brick the surfaces that
    host it: the logo helper returns None, the radio stays icon-less and
    the Help panel falls back to the tip's plain words."""
    from type_as_you_speak.gui_help import HelpPanel

    monkeypatch.setattr(gui_vendors, "ICONS_DIR", tmp_path)
    assert gui_vendors.logo_pixmap("whisper", 18) is None
    assert gui_vendors.mark_pixmap("whisper", 18) is None
    assert gui_vendors.mark_pixmap("github", gui_vendors.LINK_HEIGHT) is None
    panel = HelpPanel()
    panel.show_tip("Whisper", gui_data.TIPS["engine_whisper"])
    assert "<img" not in panel._body.toHtml()
    assert "default engine" in panel._body.toHtml()


def test_an_unknown_mark_name_degrades_instead_of_crashing(qapp):
    """The mark tables are read by name (#1082's cache walks them): an
    unknown name is not an error but a degradation — every helper returns
    None and the hosting surface stays word-only, the same contract as the
    missing-file path above."""
    assert gui_vendors.logo_pixmap("no-such-mark", 18) is None
    assert gui_vendors.mark_pixmap("no-such-mark", 18) is None
    assert gui_vendors.link_badge_geometry("no-such-mark", 12) is None


# --- The About page's link badges (#910) ----------------------------------


def test_every_link_mark_exists_and_renders(qapp):
    for name in gui_vendors.LINK_MARKS:
        assert (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).is_file(), name
        pixmap = gui_vendors.mark_pixmap(name, gui_vendors.LINK_HEIGHT)
        assert pixmap is not None, name
        # Device resolution (#947): the raster equals the consuming slot's
        # device-pixel geometry — logical x round(dpr), 1:1 at the
        # offscreen dpr — so every surface blits it pixel-identical
        # instead of resampling it into speckle. The slot carries the
        # mark's own proportions (#945), the Ko-fi symbol among them.
        scale = gui_vendors.device_scale()
        geom = gui_vendors.link_badge_geometry(name, gui_vendors.LINK_HEIGHT)
        assert (pixmap.width(), pixmap.height()) == (
            geom[0] * scale,
            geom[1] * scale,
        ), name


def test_link_badges_render_in_the_scheme_ink(qapp):
    """The scheme-aware marks (github, issues) take the palette's ink like
    the single-colour vendor marks, so they read on both schemes (#930)."""
    expected = QColor(gui_wave.current_palette()["ink"]).getRgb()[:3]
    for name in ("github", "issues"):
        img = gui_vendors.mark_pixmap(name, gui_vendors.LINK_HEIGHT).toImage()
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


# The donation pair carries the brands' own art (#945): the Sponsors
# heart solid in the muted pink that clears the product's control-colour
# contract (>= 3:1 against both PALETTE_LIGHT and PALETTE_DARK faces —
# #933's register; the shape was the defect, the hue contract stands),
# and the Ko-fi symbol exactly as Ko-fi's brand-asset kit publishes it:
# white cup, #FF5A16 heart, outline in the scheme's ink.
_LINK_BRAND_ART = {"sponsor": "#C4639D", "kofi": "#FF5A16"}


def test_the_donation_marks_carry_their_brand_art(qapp):
    """#945: Ko-fi and Sponsor carry the brands' own marks instead of
    monochrome hue smears; github and issues keep the ink. Each mark's
    brand hue lives in the file and paints; the Sponsors heart is solid
    and scheme-invariant (no ink token), while the Ko-fi symbol's outline
    rides the ink token so its cup and heart never shift with the scheme."""
    for name, hue in _LINK_BRAND_ART.items():
        text = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).read_text(
            encoding="utf-8"
        )
        assert hue.upper() in text.upper(), name
        img = gui_vendors.mark_pixmap(name, gui_vendors.LINK_HEIGHT).toImage()
        painted = [
            img.pixelColor(x, y).getRgb()[:3]
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 32
        ]
        assert len(painted) >= 50, f"{name}: the badge rendered nothing"
        # Tol 6, not the ink test's 3: a hue's antialiased fringe shifts a
        # few counts through the PNG round-trip (measured worst 4), and
        # the hue — not the fringe — is the claim.
        assert any(_close(c, QColor(hue).getRgb()[:3], 6) for c in painted), (
            f"{name}: the brand hue {hue} does not paint"
        )
    # The Sponsors heart is scheme-invariant; the Ko-fi symbol's outline
    # follows the scheme.
    sponsor = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS["sponsor"]).read_text(
        encoding="utf-8"
    )
    assert gui_vendors.INK_TOKEN not in sponsor
    kofi = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS["kofi"]).read_text(
        encoding="utf-8"
    )
    assert gui_vendors.INK_TOKEN in kofi
    # The scheme-aware pair is the complement: the ink token, no brand hue.
    for name in ("github", "issues"):
        text = (gui_vendors.ICONS_DIR / gui_vendors.LINK_MARKS[name]).read_text(
            encoding="utf-8"
        )
        assert gui_vendors.INK_TOKEN in text, name


def test_the_sponsors_heart_does_not_follow_the_scheme(qapp, monkeypatch):
    """The muted pink is scheme-invariant: the ink swap is a no-op for
    the heart, so both schemes render the identical badge (the cache still
    keys the scheme, exactly as the vendor marks')."""
    light = gui_vendors.mark_pixmap("sponsor", gui_vendors.LINK_HEIGHT).toImage()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    monkeypatch.setattr(gui_wave, "current_palette", lambda: {"ink": "#f5f5f5"})
    dark = gui_vendors.mark_pixmap("sponsor", gui_vendors.LINK_HEIGHT).toImage()
    assert dark == light


def test_the_kofi_outline_follows_the_scheme(qapp, monkeypatch):
    """#945: the Ko-fi symbol's outline rides the ink token — the light
    face gets the kit's dark outline, the dark face its white variant —
    so the two schemes render different badges (the cache keys the
    scheme, exactly as the vendor marks')."""
    light = gui_vendors.mark_pixmap("kofi", gui_vendors.LINK_HEIGHT).toImage()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    monkeypatch.setattr(gui_wave, "current_palette", lambda: {"ink": "#f5f5f5"})
    dark = gui_vendors.mark_pixmap("kofi", gui_vendors.LINK_HEIGHT).toImage()
    assert dark != light


def test_link_badges_follow_the_scheme(qapp, monkeypatch):
    # The cache keys the scheme (as the vendor marks do) and the ink comes
    # from the active palette, so a scheme change re-renders a new badge.
    light = gui_vendors.mark_pixmap("github", gui_vendors.LINK_HEIGHT).toImage()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    monkeypatch.setattr(gui_wave, "current_palette", lambda: {"ink": "#f5f5f5"})
    dark = gui_vendors.mark_pixmap("github", gui_vendors.LINK_HEIGHT).toImage()
    assert dark != light
