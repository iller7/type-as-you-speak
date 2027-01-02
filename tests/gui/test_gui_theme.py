"""The identity theme's app-wide reach (#836): one token table, two
renderers. Native widgets read a QPalette derived from the table
(`gui_wave.app_palette()`); the custom-painted surfaces keep reading the
table directly. The scheme bridge (`gui_wave.scheme_changed`) is the one
restyle trigger every surface connects to — it forwards the platform's
`colorSchemeChanged` and emits on an appearance override (#830), so an
open window restyles live even where the platform will not emit for an
app-level request (the Wayland case).
"""

import pytest


def _isolated_app(monkeypatch, tmp_path):
    """An offscreen QApplication with an empty XDG config dir — the
    appearance cache reads config.toml, and a developer's real choice
    must not leak into these tests."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    assert app is not None
    return app


def _qcolor(value):
    from PySide6.QtGui import QColor

    return QColor(value)


def _luminance(color):
    """WCAG relative luminance of a QColor — the contrast contract's one
    implementation, shared by the selection, the themes and the link pins."""

    def channel(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = color.red(), color.green(), color.blue()
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_app_palette_maps_the_tokens_to_roles(monkeypatch, tmp_path):
    """The palette IS the token table in QPalette clothing, both schemes:
    Window→face, Base→panel, text→ink, secondary→muted, Highlight→accent,
    frames→stroke. A role that stops matching the table is drift."""
    try:
        from PySide6.QtGui import QPalette
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    for scheme in ("light", "dark"):
        gui_wave.set_appearance(scheme)
        try:
            t = gui_wave.current_palette()
            pal = gui_wave.app_palette()
            assert pal.color(QPalette.ColorRole.Window) == _qcolor(t["face"])
            assert pal.color(QPalette.ColorRole.Base) == _qcolor(t["panel"])
            assert pal.color(QPalette.ColorRole.Text) == _qcolor(t["ink"])
            assert pal.color(QPalette.ColorRole.WindowText) == _qcolor(t["ink"])
            assert pal.color(QPalette.ColorRole.ButtonText) == _qcolor(t["ink"])
            assert pal.color(QPalette.ColorRole.PlaceholderText) == _qcolor(t["muted"])
            assert pal.color(QPalette.ColorRole.Highlight) == _qcolor(t["accent"])
            # #1056 review pass 3: the links wear the theme's own colour —
            # the accent — unconditionally; the review's "always pink /
            # always blue" reports were the live-flip defect (the rich-text
            # document kept its old resolved ink), pinned in test_about_view.
            assert pal.color(QPalette.ColorRole.Link) == _qcolor(t["accent"])
            assert pal.color(QPalette.ColorRole.LinkVisited) == _qcolor(t["accent"])
            assert pal.color(QPalette.ColorRole.Mid) == _qcolor(t["stroke"])
        finally:
            gui_wave.set_appearance(None)


def test_highlighted_text_contrasts_with_the_accent(monkeypatch, tmp_path):
    """Selection text on the accent must stay readable in both schemes
    (WCAG AA, 4.5:1) — the palette picks white on the light accent and the
    dark face on the light dark-accent."""
    try:
        from PySide6.QtGui import QPalette
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    for scheme in ("light", "dark"):
        gui_wave.set_appearance(scheme)
        try:
            pal = gui_wave.app_palette()
            ratio = _contrast(
                pal.color(QPalette.ColorRole.HighlightedText),
                pal.color(QPalette.ColorRole.Highlight),
            )
            assert ratio >= 4.5, f"{scheme}: selection contrast {ratio:.2f} < 4.5"
        finally:
            gui_wave.set_appearance(None)


def test_apply_app_palette_sets_the_application_palette(monkeypatch, tmp_path):
    try:
        from PySide6.QtGui import QPalette
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    app = _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    gui_wave.set_appearance("dark")
    try:
        gui_wave.apply_app_palette()
        assert (
            app.palette().color(QPalette.ColorRole.Window)
            == gui_wave.app_palette().color(QPalette.ColorRole.Window)
            == _qcolor(gui_wave.PALETTE_DARK["face"])
        )
    finally:
        gui_wave.set_appearance(None)


def test_bridge_emits_when_the_appearance_changes(monkeypatch, tmp_path):
    """The override path of the bridge: set_appearance() emits with the
    effective scheme, and stays quiet when nothing changed (the save path
    calls it on every save)."""
    try:
        from PySide6.QtCore import Qt
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)  # start from a known cache state
    try:
        gui_wave.set_appearance("dark")
        assert seen == [Qt.ColorScheme.Dark]
        gui_wave.set_appearance("dark")  # unchanged — quiet
        assert seen == [Qt.ColorScheme.Dark]
        gui_wave.set_appearance("light")
        assert seen == [Qt.ColorScheme.Dark, Qt.ColorScheme.Light]
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


def test_bridge_forwards_the_platform_scheme(monkeypatch, tmp_path):
    """The platform path: a desktop scheme change forwards through the
    bridge with the effective scheme (the override wins if one is set)."""
    try:
        from PySide6.QtCore import Qt
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)
    # A silent portal: the platform reading stands alone (#1194).
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    try:
        gui_wave._forward_platform_scheme(Qt.ColorScheme.Unknown)
        assert seen == [Qt.ColorScheme.Light]  # unknown reads as light
        gui_wave.set_appearance("dark")
        seen.clear()
        gui_wave._forward_platform_scheme(Qt.ColorScheme.Light)
        assert seen == [Qt.ColorScheme.Dark]  # the override wins
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


def test_system_follows_the_portal_when_qt_reports_light(monkeypatch, tmp_path):
    """#1194: on a desktop whose colour scheme Qt's styleHints never
    carries, System Default follows the desktop's own report through the
    portal — the desktop is dark while Qt says light, and the app must
    wear dark, not light."""
    from PySide6.QtCore import Qt

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: True)
    gui_wave.set_appearance(None)
    try:
        QGuiApplication = gui_wave.QGuiApplication
        QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
        assert gui_wave.scheme_is_dark() is True
        assert gui_wave.current_palette() is gui_wave.PALETTE_DARK
    finally:
        QGuiApplication.styleHints().unsetColorScheme()
        gui_wave.set_appearance(None)


def test_system_stays_light_when_the_portal_is_silent(monkeypatch, tmp_path):
    """A desktop without a portal scheme report leaves the platform
    reading alone: light stays light."""
    from PySide6.QtCore import Qt

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    gui_wave.set_appearance(None)
    try:
        QGuiApplication = gui_wave.QGuiApplication
        QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
        assert gui_wave.scheme_is_dark() is False
    finally:
        QGuiApplication.styleHints().unsetColorScheme()
        gui_wave.set_appearance(None)


def test_the_portal_probe_is_cached_and_reprobed_on_the_platform_signal(
    monkeypatch, tmp_path
):
    """The probe is a dbus call: one per process, re-run when the platform
    signal fires, because a palette lookup must never pay for it."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    from types import SimpleNamespace

    calls = []

    def fake(argv, **kwargs):
        calls.append(list(argv))
        return SimpleNamespace(returncode=0, stdout=b"v v u 1\n", stderr=b"")

    monkeypatch.setattr(gui_wave.subprocess, "run", fake)
    monkeypatch.setattr(gui_wave, "_portal_probed", False)
    monkeypatch.setattr(gui_wave, "_portal_value", None)
    assert gui_wave._portal_scheme() is True
    assert gui_wave._portal_scheme() is True
    assert len(calls) == 1  # cached
    gui_wave._forward_platform_scheme(None)
    assert gui_wave._portal_scheme() is True
    assert len(calls) == 2  # the platform signal re-probed


def test_a_failed_portal_read_is_not_cached_and_the_first_answer_emits(
    monkeypatch, tmp_path
):
    """#1204: a window opened while xdg-desktop-portal was still starting
    reads no answer — a failed read is not a fact, so it is not cached:
    the next lookup probes again, and the first answer that lands emits
    through the one bridge path, so every baked surface restyles without
    a manual flip."""
    from PySide6.QtCore import Qt

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    from types import SimpleNamespace

    calls = []

    def fake(argv, **kwargs):
        calls.append(list(argv))
        if len(calls) == 1:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"portal starting")
        return SimpleNamespace(returncode=0, stdout=b"v v u 1\n", stderr=b"")

    monkeypatch.setattr(gui_wave.subprocess, "run", fake)
    monkeypatch.setattr(gui_wave, "_read_gsettings_scheme", lambda: None)
    monkeypatch.setattr(gui_wave, "_portal_probed", False)
    monkeypatch.setattr(gui_wave, "_portal_value", None)
    QGuiApplication = gui_wave.QGuiApplication
    QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    try:
        assert gui_wave._portal_scheme() is None  # the portal was not answering
        assert seen == []  # silence is not a movement
        assert gui_wave._portal_scheme() is True  # the next lookup probes again
        assert len(calls) == 2
        assert seen == [Qt.ColorScheme.Dark]  # the first answer restyles
        assert gui_wave._portal_scheme() is True
        assert len(calls) == 2  # the answer is cached now
    finally:
        gui_wave.scheme_changed.disconnect(record)
        QGuiApplication.styleHints().unsetColorScheme()


def test_a_silent_startup_schedules_a_reprobe_that_emits_the_first_answer(
    monkeypatch, tmp_path
):
    """#1204: at boot nothing re-reads the portal after a silent bake, so
    the failure itself queues the next attempt — the scheduled re-probe
    lands the first answer and emits it through the bridge, restyling the
    window without a manual flip or a platform signal."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    from types import SimpleNamespace

    calls = []

    def fake(argv, **kwargs):
        calls.append(list(argv))
        if len(calls) == 1:
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b"v v u 1\n", stderr=b"")

    monkeypatch.setattr(gui_wave.subprocess, "run", fake)
    monkeypatch.setattr(gui_wave, "_read_gsettings_scheme", lambda: None)
    monkeypatch.setattr(gui_wave, "_portal_probed", False)
    monkeypatch.setattr(gui_wave, "_portal_value", None)
    monkeypatch.setattr(gui_wave, "_portal_retry", 0)
    monkeypatch.setattr(gui_wave, "_PORTAL_RETRY_MS", 0)
    QGuiApplication = gui_wave.QGuiApplication
    QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light)
    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    try:
        assert gui_wave._portal_scheme() is None  # the portal was not answering
        assert seen == []
        app = QApplication.instance()
        for _ in range(10):
            app.processEvents()  # the scheduled re-probe fires and lands
        assert len(calls) == 2  # the re-probe ran without a manual lookup
        assert seen == [Qt.ColorScheme.Dark]
    finally:
        gui_wave.scheme_changed.disconnect(record)
        QGuiApplication.styleHints().unsetColorScheme()


def test_a_silent_portal_falls_back_to_gsettings_for_the_first_bake(
    monkeypatch, tmp_path
):
    """#1204/#1208: where the portal is not answering yet, the desktop's own
    gsettings answers at once, so the first bake is the scheme's truth instead
    of a light guess that lands dark after the surfaces have already painted."""
    from types import SimpleNamespace

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_read_portal_value", lambda: None)
    monkeypatch.setattr(
        gui_wave.subprocess,
        "run",
        lambda argv, **kw: SimpleNamespace(
            returncode=0, stdout=b"'prefer-dark'\n", stderr=b""
        ),
    )
    assert gui_wave._read_portal_scheme() is True


def test_refresh_appearance_applies_a_config_move(monkeypatch, tmp_path):
    """#1155: a surface in its own process cannot hear the settings save's
    emit — refresh_appearance re-reads the config and applies a move
    through set_appearance's guard, so the bridge carries it like any
    change; an unchanged config stays quiet."""
    from PySide6.QtCore import Qt

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)

    cfg = tmp_path / "type-as-you-speak"
    cfg.mkdir()
    config_file = cfg / "config.toml"
    config_file.write_text('appearance = "light"\n', encoding="utf-8")

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)
    try:
        gui_wave.refresh_appearance()  # warms on "light" — nothing moved
        assert seen == []
        config_file.write_text('appearance = "dark"\n', encoding="utf-8")
        assert gui_wave.refresh_appearance() is True
        assert seen == [Qt.ColorScheme.Dark]
        assert gui_wave.refresh_appearance() is False  # unchanged — quiet
        assert seen == [Qt.ColorScheme.Dark]
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


def test_returning_to_system_restyles_at_once(monkeypatch, tmp_path):
    """#1148: the save path calls set_appearance() then
    apply_platform_scheme(). The first runs while styleHints still carries
    the forced scheme — both of its sides read the old value, so nothing
    emits — and unsetColorScheme does not raise the platform signal. The
    lift must therefore re-evaluate and emit itself: back to "system" on a
    light desktop re-styles immediately, not at the next restart."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)

    class FakeHints:
        """The platform side offscreen cannot show: a forced scheme that
        survives until unset, and no colorSchemeChanged for the unset."""

        def __init__(self):
            self._forced = None

        def colorScheme(self):
            return self._forced if self._forced is not None else Qt.ColorScheme.Unknown

        def setColorScheme(self, scheme):
            self._forced = scheme

        def unsetColorScheme(self):
            self._forced = None

    hints = FakeHints()
    monkeypatch.setattr(QGuiApplication, "styleHints", staticmethod(lambda: hints))

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dark")
        gui_wave.apply_platform_scheme()  # the override lands on the fake
        assert hints.colorScheme() == Qt.ColorScheme.Dark
        seen.clear()
        # The save path, exactly as gui_settings calls it.
        gui_wave.set_appearance("system")
        gui_wave.apply_platform_scheme()
        assert hints.colorScheme() == Qt.ColorScheme.Unknown  # the lift
        assert seen == [Qt.ColorScheme.Light]  # re-styled at once
        assert gui_wave.current_palette() is gui_wave.PALETTE_LIGHT
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


def test_returning_to_system_restyles_when_the_readback_sticks(monkeypatch, tmp_path):
    """#1195: on a desktop whose read-back sticks, unsetColorScheme leaves
    styleHints carrying the forced scheme, so re-evaluating through it sees
    no movement and the window keeps the dark palette while the pill — its
    own process, never forced — re-reads the platform and goes light. The
    lift returns to the platform reading remembered at the force instead:
    both surfaces wear the same scheme in one emit."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)

    class StickingHints:
        """The platform side that sticks: the forced scheme survives the
        unset, exactly as the read-back does on the affected desktop."""

        def __init__(self):
            self._forced = None

        def colorScheme(self):
            return self._forced if self._forced is not None else Qt.ColorScheme.Unknown

        def setColorScheme(self, scheme):
            self._forced = scheme

        def unsetColorScheme(self):
            pass  # the read-back sticks (#1195)

    hints = StickingHints()
    monkeypatch.setattr(QGuiApplication, "styleHints", staticmethod(lambda: hints))

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dark")
        gui_wave.apply_platform_scheme()  # the force lands, the reading remembered
        assert hints.colorScheme() == Qt.ColorScheme.Dark
        seen.clear()
        # The save path, exactly as gui_settings calls it.
        gui_wave.set_appearance("system")
        gui_wave.apply_platform_scheme()
        assert seen == [Qt.ColorScheme.Light]  # one emit, back to the platform
        assert gui_wave.current_palette() is gui_wave.PALETTE_LIGHT
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


def test_the_remembered_platform_reading_follows_a_move_under_a_force(
    monkeypatch, tmp_path
):
    """#1195: the desktop moves while a force is active — the platform
    signal refreshes the remembered reading through the portal, so the lift
    returns to the platform's new truth. Dark forced, the portal turns the
    desktop dark: the lift sees no movement and stays quiet, because the
    window already wears dark."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: False)

    class StickingHints:
        def __init__(self):
            self._forced = None

        def colorScheme(self):
            return self._forced if self._forced is not None else Qt.ColorScheme.Unknown

        def setColorScheme(self, scheme):
            self._forced = scheme

        def unsetColorScheme(self):
            pass

    hints = StickingHints()
    monkeypatch.setattr(QGuiApplication, "styleHints", staticmethod(lambda: hints))

    seen = []

    def record(scheme):
        seen.append(scheme)

    gui_wave.scheme_changed.connect(record)
    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dark")
        gui_wave.apply_platform_scheme()
        seen.clear()
        # The desktop turns dark under the force: the signal refreshes the
        # remembered reading through the portal.
        monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: True)
        gui_wave._forward_platform_scheme(Qt.ColorScheme.Dark)
        assert gui_wave._platform_at_force is True
        seen.clear()
        gui_wave.set_appearance("system")
        gui_wave.apply_platform_scheme()
        assert seen == []  # dark already worn, dark now the platform: quiet
        assert gui_wave.current_palette() is gui_wave.PALETTE_DARK
    finally:
        gui_wave.scheme_changed.disconnect(record)
        gui_wave.set_appearance(None)


# ---- curated themes (#830) ---------------------------------------------------


def test_every_theme_carries_the_nine_token_keys():
    """A theme is just another token table: the same nine keys the identity
    palettes carry, so every surface that reads the table reads a theme."""
    try:
        from type_as_you_speak import gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    for slug, tokens in gui_wave.THEMES.items():
        assert set(tokens) == set(gui_wave.PALETTE_LIGHT), (
            f"theme {slug!r} drifts from the nine-token contract"
        )
        assert gui_wave.THEME_NAMES.get(slug), f"theme {slug!r} has no prose name"


def test_every_theme_meets_the_contrast_contract():
    """The curation contract: body text (ink, muted) >= 4.5:1 against the
    face, control colours (accent, danger, amber) >= 3:1, and the panel /
    stroke steps visibly separate from the face (>= 1.2:1)."""
    try:
        from type_as_you_speak import gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    # The identity pair is pinned to the docs CSS and its subtlety is the
    # design; the contract governs the curated themes.
    for slug, t in {
        k: v for k, v in gui_wave.THEMES.items() if k not in ("light", "dark")
    }.items():
        assert _contrast(_qcolor(t["ink"]), _qcolor(t["face"])) >= 4.5, f"{slug}: ink"
        assert _contrast(_qcolor(t["muted"]), _qcolor(t["face"])) >= 4.5, (
            f"{slug}: muted"
        )
        for role in ("accent", "danger", "amber"):
            assert _contrast(_qcolor(t[role]), _qcolor(t["face"])) >= 3.0, (
                f"{slug}: {role}"
            )
        for role in ("panel", "stroke"):
            assert _contrast(_qcolor(t[role]), _qcolor(t["face"])) >= 1.2, (
                f"{slug}: {role} separation"
            )


def test_every_theme_swatch_shows_its_own_colours(monkeypatch, tmp_path):
    """#938: the dropdown's chip for a theme is the theme's own palette —
    one band each for ink, face and accent — so an entry reads as its
    colours before its prose name is read. One implementation for every
    theme; an unknown slug degrades to nothing, the table's own pattern."""
    _isolated_app(monkeypatch, tmp_path)
    from PySide6.QtGui import QColor

    from type_as_you_speak import gui_wave

    for slug, tokens in gui_wave.THEMES.items():
        pixmap = gui_wave.theme_swatch(slug)
        assert pixmap is not None, slug
        img = pixmap.toImage()
        for key in ("ink", "face", "accent"):
            rgb = QColor(tokens[key]).getRgb()[:3]
            assert any(
                img.pixelColor(x, y).getRgb()[:3] == rgb
                for x in range(img.width())
                for y in range(img.height())
            ), f"{slug}: the {key} band is missing from the swatch"
    assert gui_wave.theme_swatch("no-such-theme") is None


def test_the_system_swatch_shows_the_resolved_palette(monkeypatch, tmp_path):
    """#1074: the System Default entry has no theme of its own, so its
    chip is built from the palette the entry resolves to — the identity
    palette the desktop's current scheme selects. The same ink/face/
    accent bands as every theme row, so the combo reads as one swatch
    family instead of half marked."""
    _isolated_app(monkeypatch, tmp_path)
    from PySide6.QtGui import QColor

    from type_as_you_speak import gui_wave

    tokens = gui_wave.current_palette()
    img = gui_wave.system_swatch().toImage()
    for key in ("ink", "face", "accent"):
        rgb = QColor(tokens[key]).getRgb()[:3]
        assert any(
            img.pixelColor(x, y).getRgb()[:3] == rgb
            for x in range(img.width())
            for y in range(img.height())
        ), f"the {key} band is missing from the system swatch"


def test_the_appearance_combo_orders_identity_then_alphabetical(monkeypatch, tmp_path):
    """The combo's data values are the config's appearance vocabulary (#851):
    "system" first, the identity pair Light/Dark in rows 2-3, then every
    remaining theme alphabetical by its prose name."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_pages, gui_wave

    page = gui_pages.SystemPage()
    combo = page.fields["appearance"]
    assert combo.itemData(0) == "system"
    assert [combo.itemData(i) for i in (1, 2)] == ["light", "dark"]
    rest = [combo.itemData(i) for i in range(3, combo.count())]
    assert set(rest) == set(gui_wave.THEMES) - {"light", "dark"}
    names = [combo.itemText(i).strip() for i in range(3, combo.count())]
    assert names == sorted(names), f"themes not alphabetical: {names}"
    for i in range(combo.count()):
        assert combo.itemText(i).strip(), f"row {i} has no prose"


def test_the_default_entry_is_named_system_default(monkeypatch, tmp_path):
    """#1147: the default entry is "System Default" — the walkthrough
    rename that supersedes #1017's "Dictation Default", because the entry
    follows the desktop's light/dark setting and the new name states what
    it does. The data stays "system" and the entry still follows the
    desktop's scheme — no behaviour change."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_pages

    page = gui_pages.SystemPage()
    combo = page.fields["appearance"]
    assert combo.itemText(0).strip() == "System Default"
    assert combo.itemData(0) == "system", "the rename changes prose, not the vocabulary"


def test_a_theme_drives_the_palette_and_reads_its_own_scheme(monkeypatch, tmp_path):
    """Picking a theme colours every surface (current_palette) and the
    scheme reading follows the theme's own face — a dark theme reads dark
    whatever the desktop is, a light-palette slug reads light."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dracula")
        assert gui_wave.current_palette() == gui_wave.THEMES["dracula"]
        assert gui_wave.scheme_is_dark() is True
        gui_wave.set_appearance("light")
        assert gui_wave.current_palette() == gui_wave.PALETTE_LIGHT
        assert gui_wave.scheme_is_dark() is False
    finally:
        gui_wave.set_appearance(None)


def test_an_unknown_appearance_falls_back_to_the_system(monkeypatch, tmp_path):
    """The same safe direction as #830's combo: an unrecognised saved value
    reads as "system" rather than stranding the surfaces."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)

    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("not-a-theme")
        assert gui_wave._appearance() == "system"
        assert gui_wave.current_palette() == gui_wave.PALETTE_LIGHT
    finally:
        gui_wave.set_appearance(None)


def test_a_theme_to_theme_switch_still_restyles(monkeypatch, tmp_path):
    """Two themes of the same scheme darkness differ only in their token
    table, so comparing the effective scheme alone would make every
    same-scheme switch a no-op — the maintainer's report that none of the
    curated list made a single difference. The bridge must emit whenever
    the resolved token table changes, not only when the platform scheme
    flips. Both directions are curated reality: the dark set switches
    among its members, and the light set (#841) does the same."""
    try:
        from type_as_you_speak import gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    _isolated_app(monkeypatch, tmp_path)
    fires = []
    gui_wave.scheme_changed.connect(lambda _scheme: fires.append(_scheme))
    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dracula")
        fires.clear()  # count the switch, not the walk into the theme
        gui_wave.set_appearance("one-dark")
        assert len(fires) == 1, "a dark-theme switch must re-style"
        assert gui_wave.current_palette() == gui_wave.THEMES["one-dark"]

        gui_wave.set_appearance("light")
        fires.clear()
        gui_wave.set_appearance("ayu-light")
        assert len(fires) == 1, "a light-theme switch must re-style"
        assert gui_wave.current_palette() == gui_wave.THEMES["ayu-light"]
    finally:
        gui_wave.set_appearance(None)


def test_a_curated_light_theme_reads_light_whatever_the_desktop(monkeypatch, tmp_path):
    """The light side of the curated set (#841): each light slug colours
    every surface and reads as a light scheme regardless of the desktop —
    the scheme reading follows the theme's own face, as for the dark set."""
    try:
        from type_as_you_speak import gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    _isolated_app(monkeypatch, tmp_path)
    gui_wave.set_appearance(None)
    try:
        for slug in ("ayu-light",):
            gui_wave.set_appearance(slug)
            assert gui_wave.current_palette() == gui_wave.THEMES[slug]
            assert gui_wave.scheme_is_dark() is False, slug
    finally:
        gui_wave.set_appearance(None)


def test_the_permissive_breadth_set_joins_the_table(monkeypatch, tmp_path):
    """#942: the picker's breadth is restored by seven themes, each
    licence-verified per theme on a permissive grant — Nord, Catppuccin
    Mocha and Latte, Night Owl, One Light (re-derived from the verified
    Atom source), Gruvbox Light and Tokyo Night (Apache-2.0, admitted
    under the widened bar). Each carries its prose name, colours every
    surface, and reads its own scheme: the dark set reads dark and the
    light set reads light whatever the desktop — the scheme reading
    follows the theme's own face, as for the earlier curated sets."""
    try:
        from type_as_you_speak import gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    expected = {
        "nord": ("Nord", True),
        "catppuccin-mocha": ("Catppuccin Mocha", True),
        "catppuccin-latte": ("Catppuccin Latte", False),
        "night-owl": ("Night Owl", True),
        "one-light": ("One Light", False),
        "gruvbox-light": ("Gruvbox Light", False),
        "tokyo-night": ("Tokyo Night", True),
    }
    _isolated_app(monkeypatch, tmp_path)
    gui_wave.set_appearance(None)
    try:
        for slug, (name, dark) in expected.items():
            assert slug in gui_wave.THEMES, f"{slug} missing from the table"
            assert gui_wave.THEME_NAMES.get(slug) == name, slug
            gui_wave.set_appearance(slug)
            assert gui_wave.current_palette() == gui_wave.THEMES[slug], slug
            assert gui_wave.scheme_is_dark() is dark, slug
    finally:
        gui_wave.set_appearance(None)


def test_a_muted_label_follows_the_palette_across_a_flip(monkeypatch, tmp_path):
    """The hint-grey label copies the PlaceholderText role into WindowText;
    the copy must follow the palette, not snapshot it at build — a snapshot
    leaves the old scheme's ink on the new scheme's face (the illegible
    text of the #830 report)."""
    try:
        from PySide6.QtGui import QPalette
        from type_as_you_speak import gui_settings_pages, gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    _isolated_app(monkeypatch, tmp_path)
    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("dracula")
        label = gui_settings_pages._muted_label("hint")
        gui_wave.set_appearance("gruvbox-dark")
        got = label.palette().color(QPalette.ColorRole.WindowText)
        assert got == _qcolor(gui_wave.THEMES["gruvbox-dark"]["muted"])
    finally:
        gui_wave.set_appearance(None)


def test_no_raw_hex_outside_the_token_table():
    """#836 acceptance: the token table is the ONE source of colour — no
    Python GUI module carries a raw hex colour literal outside gui_wave.
    The two deliberate exceptions are assets with their own pinned
    contracts, not panels: the scope QML's built-in defaults (pinned to
    the dark table by test_gui_card) and the vendor marks' brand colours
    (gui_vendors documents them). This guard covers the app's Python."""
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "src" / "type_as_you_speak"
    hex_literal = re.compile(r"[\"']#[0-9a-fA-F]{3,8}[\"']")
    offenders = []
    for path in sorted(src.glob("*.py")):
        if path.name == "gui_wave.py":  # the table itself owns the values
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if hex_literal.search(line):
                offenders.append(f"{path.name}:{lineno}")
    joined = ", ".join(offenders)
    assert not offenders, f"raw hex outside the token table (gui_wave): {joined}"


def test_every_window_entry_point_wears_the_palette():
    """#836: every window entry point wears the app palette once the
    QApplication exists — the Monitor, the pill, the tray and the
    standalone settings window's programmatic path. A window built
    without it wears the desktop's bare palette instead of the tokens
    (the #836 split)."""
    import inspect

    from type_as_you_speak import gui_settings, monitor, pill, tray

    for module in (monitor, pill, tray, gui_settings):
        source = inspect.getsource(module.main)
        assert "apply_app_palette" in source, (
            f"{module.__name__}.main does not wear the app palette"
        )


def test_cloud_hues_follow_the_scheme(monkeypatch, tmp_path):
    """#836: the history map's data-visualisation hues live in the token
    table (gui_wave) as its one data family, keyed by hue name in rank
    order, and follow the active scheme — the map reads them from here
    and nowhere else."""
    _isolated_app(monkeypatch, tmp_path)
    from type_as_you_speak import gui_wave

    gui_wave.set_appearance(None)
    try:
        gui_wave.set_appearance("light")
        assert gui_wave.cloud_hues() == gui_wave.CLOUD_HUES_LIGHT
        gui_wave.set_appearance("dark")
        assert gui_wave.cloud_hues() == gui_wave.CLOUD_HUES_DARK
        # The same hue names in the same order in both families, so a
        # topic's hue never jumps between schemes.
        assert list(gui_wave.CLOUD_HUES_LIGHT) == list(gui_wave.CLOUD_HUES_DARK)
    finally:
        gui_wave.set_appearance(None)


def test_an_open_card_restyles_through_the_bridge(monkeypatch, tmp_path):
    """End to end: the card connects to the bridge, not the platform
    signal — an appearance override restyles an already-open card even
    where the platform emits nothing (the Wayland case, #830/#836)."""
    try:
        from type_as_you_speak import gui_card, gui_wave
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    app = _isolated_app(monkeypatch, tmp_path)
    assert app is not None
    gui_wave.set_appearance(None)  # the offscreen platform reads as light
    card = gui_card.DictationCard()
    card.show()
    try:
        assert "a413ec" in card.dot.styleSheet()  # light accent
        gui_wave.set_appearance("dark")
        assert "dea6f7" in card.dot.styleSheet()  # dark accent, live
        assert "cdcdf4" in card.status.styleSheet()  # dark ink, live
    finally:
        gui_wave.set_appearance(None)
        card.deleteLater()
