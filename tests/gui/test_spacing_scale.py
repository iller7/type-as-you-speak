"""#1056: the settings surfaces wear one spacing scale.

The form surfaces rode Qt's style defaults for row, group and page
spacing — the defaults differ per platform, and on this machine they
read cramped (maintainer, 2026-12-31 QA pass: "should we add more
padding between items, trying to make the ui look more modern"). The
scale lives in one place (``gui_spacing``) and every settings page
wears it: explicit values, never a platform default. The register's
chrome keeps its own values (status bar #1035, action row #992, the
card's inner rhythm), and History's rows keep #683's padding — those
surfaces were never the complaint.

This file pins the wearing: the page roots, the group boxes and the
forms carry the scale's numbers, so a new page cannot ship riding
defaults (the scan the help coverage has, for spacing).
"""

import pytest


@pytest.fixture
def settings(idle_status, monkeypatch, tmp_path, destroy_window):
    """The standalone settings window, offscreen and hermetic — the same
    construction contract tests/gui/test_save_state_bar.py uses."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import gpus, gui

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *a: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *a: None)
    window = gui.SettingsWindow()
    yield window
    window._autosave_timer.stop()
    destroy_window(window)


def _sides(margins) -> tuple[int, int, int, int]:
    return (margins.left(), margins.top(), margins.right(), margins.bottom())


def test_every_settings_page_wears_the_scale(settings):
    """Page roots carry the page margin and the group spacing; every
    group box carries the inset and its rows the row spacing. The
    Model & device page is its own form (no group box — the tab label
    carries the name, #225), so its root form wears the margin and the
    row spacing. The root's top margin is the between-section step
    (#1056 review, maintainer): the tab strip's pane is ~1px, so the
    strip-to-first-section gap reads like the between-section gap
    instead of the page margin stacked on it."""
    from PySide6.QtWidgets import QGroupBox

    from type_as_you_speak import gui_spacing as sp
    from type_as_you_speak.gui_pages import (
        HistoryPage,
        SystemPage,
        TypingPage,
    )
    from type_as_you_speak.gui_settings_pages import (
        CorrectionsPage,
        ModelPage,
    )

    root_margins = (sp.SPACE_PAGE, sp.SPACE_GROUP, sp.SPACE_PAGE, sp.SPACE_PAGE)
    for cls in (SystemPage, TypingPage, HistoryPage, CorrectionsPage):
        page = settings.findChild(cls)
        assert page is not None, f"{cls.__name__} is missing from the window"
        root = page.layout()
        assert root is not None
        assert _sides(root.contentsMargins()) == root_margins, (
            f"{cls.__name__}'s page margin rides the platform default — "
            "the top is the between-section step (#1056 review)"
        )
        assert root.spacing() == sp.SPACE_GROUP, (
            f"{cls.__name__}'s groups ride the platform default spacing"
        )
        for box in page.findChildren(QGroupBox):
            bm = box.contentsMargins()
            assert (bm.left(), bm.right(), bm.bottom()) == (
                sp.SPACE_GROUP_INSET,
            ) * 3, f"{box.title()!r}'s inset rides the platform default"
            assert bm.top() == sp.SPACE_GROUP_TOP, (
                f"{box.title()!r}'s header rides tight against the first "
                "item — the top margin must clear the title"
            )
            inner = box.layout()
            assert inner is not None, f"{box.title()!r} has no layout"
            assert inner.spacing() == sp.SPACE_ROW, (
                f"{box.title()!r}'s rows ride the platform default spacing"
            )

    model = settings.findChild(ModelPage)
    assert model is not None
    mf = model.layout()
    assert mf is not None
    assert _sides(mf.contentsMargins()) == root_margins, (
        "the Model page's margin rides the platform default"
    )
    assert mf.spacing() == sp.SPACE_ROW, (
        "the Model page's rows ride the platform default spacing"
    )


def test_about_and_help_surfaces_wear_the_scale(settings):
    """#1056 review (maintainer): the About page has no section of its
    own, so it wears the page-root margins — its content starts where
    the other tabs' first section starts, and its sides align with the
    group boxes. The Help panel's padding rides the scale INSIDE the
    panel (the maintainer's correction: inside, not outside) — the
    text's distance from the body's edge, the panel's own margins
    untouched."""
    from type_as_you_speak import gui_spacing as sp
    from type_as_you_speak.gui_help import HelpPanel

    about = settings.tabs.widget(5)  # the About tab
    assert about is not None
    am = about.layout().contentsMargins()
    assert _sides(am) == (
        sp.SPACE_PAGE,
        sp.SPACE_GROUP,
        sp.SPACE_PAGE,
        sp.SPACE_PAGE,
    ), "the About page's padding rides the platform default, not the scale"
    panel = HelpPanel()
    assert panel._body.document().documentMargin() == sp.SPACE_ROW, (
        "the Help panel's inside padding does not ride the scale"
    )


def test_the_tab_strip_to_first_section_gap_matches_the_section_gap(settings):
    """#1056 review (maintainer): the space between the tab strip and a
    page's first section reads like the space between sections.
    Rendered geometry, both ends of the rule — History's two group
    boxes. The +1 in each measured gap is the inclusive bottom-edge
    artefact (bottomLeft's y is the last pixel row), equal on both
    sides of the comparison."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QGroupBox

    settings.show()
    settings.tabs.setCurrentIndex(4)  # History
    QTest.qWait(120)
    page = settings._pages["history"]
    groups = page.findChildren(QGroupBox)
    assert len(groups) >= 2, "History's sections are missing"
    first, second = groups[0], groups[1]
    bar = settings.tabs.tabBar()
    bar_bottom = bar.mapTo(settings, bar.rect().bottomLeft()).y()
    strip_gap = first.mapTo(settings, first.rect().topLeft()).y() - bar_bottom
    section_gap = (
        second.mapTo(settings, second.rect().topLeft()).y()
        - first.mapTo(settings, first.rect().bottomLeft()).y()
    )
    assert strip_gap == section_gap, (
        f"the strip→section gap ({strip_gap}) does not read like the "
        f"section gap ({section_gap}) — #1056 review"
    )


def test_the_about_page_rides_the_scale_and_the_table_end_clears_the_license(
    settings,
):
    """#1056 review (maintainer): the About page's row rhythm rides the
    scale — the platform default read cramped, the same complaint the
    form surfaces carried — and the command table's end leaves the
    group step before the License line: the table's frame is a block
    edge, not another row of text, and the plain row gap read tight
    against it."""
    from PySide6.QtWidgets import QLabel, QSpacerItem

    from type_as_you_speak import gui_spacing as sp

    about = settings.tabs.widget(5)  # the About tab
    layout = about.layout()
    assert layout.spacing() == sp.SPACE_ROW, (
        "the About page's row rhythm rides the platform default, not the scale"
    )
    license_item = None
    for i in range(layout.count()):
        w = layout.itemAt(i).widget()
        # The command table is not a QLabel — filter the text rows like
        # the #951 scan does.
        if isinstance(w, QLabel) and w.text() == "License: AGPL-3.0-only":
            license_item = i
            break
    assert license_item is not None, "the License row is missing"
    before = layout.itemAt(license_item - 1)
    assert isinstance(before, QSpacerItem), (
        "the table→License gap rides the plain row spacing, not the group step"
    )
    assert before.sizeHint().height() == sp.SPACE_GROUP - sp.SPACE_ROW, (
        "the table→License gap does not total the group step"
    )


def test_the_corrections_page_skips_the_off_pass(settings):
    """#1056 review pass (maintainer, with the crop): while the cleanup
    pass is off (#490) its rows never join the form — hidden rows leave
    their spacing behind (Qt skips hidden widgets for size, not for
    spacing), and the first visible row rode a phantom gap under the
    header. FEATURE_ENABLED is a build-time constant, so the skip is
    build-time too (#1029's precedent)."""
    from PySide6.QtWidgets import QGroupBox

    from type_as_you_speak import cleanup_model
    from type_as_you_speak.gui_settings_pages import CorrectionsPage

    if cleanup_model.FEATURE_ENABLED:
        pytest.skip("the pass is on in this build; the rows join the form")
    page = settings.findChild(CorrectionsPage)
    assert page is not None
    box = page.findChild(QGroupBox)
    assert box is not None
    form = box.layout()
    assert form is not None
    first = form.itemAt(0)
    assert first is not None and first.widget() is not None
    assert first.widget().text().startswith("Hotwords"), (
        f"the cleanup rows still ride the form while the pass is off: "
        f"first row is {first.widget().text()!r}"
    )


def test_the_device_radios_stack_like_the_engines(settings):
    """#1056 review pass (maintainer): the device choices read on
    separate lines like the engines, not one crowded row — the four
    radios never share a y, whatever the scale says. The radios come
    structurally from the page (#1068 renamed the labels, and the CPU
    one now carries the machine's own processor name, so label
    matching would be machine-dependent)."""
    from PySide6.QtTest import QTest

    settings.show()
    QTest.qWait(120)
    radios = list(settings._pages["model"]._dev_btns.values())
    assert len(radios) == 4, "the device radios are missing"
    ys = [r.mapTo(settings, r.rect().topLeft()).y() for r in radios]
    assert len(set(ys)) == 4, (
        f"the device radios share rows ({sorted(ys)}) — they stack like "
        "the engines, #1056 review"
    )
