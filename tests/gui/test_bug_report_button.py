"""The bug-report button in the System page's Diagnostics group (#970): a
"Submit bug report" action that runs the submission off the Qt UI thread and
renders the result in a status line. The submission saves the diagnostic
bundle, copies it to the clipboard and opens the repo's prefilled bug form;
the reporter adds their description and the bundle there and submits.

The pins here are what only this surface decides: the button exists on the
System page, the submission runs on the QThreadPool (not the UI thread), the
result lands back through a signal and is rendered for each outcome, the
button re-enables afterwards, and — per the repo's help philosophy — the
button carries its explanation in the Help panel (a TIPS entry, registered
like every other surface) and NOT a native tooltip, which the project
abolished so the panel stays the only help surface. The routes themselves are
pinned in the core bug-report tests; here ``submit_bundle`` is stubbed, so no
clipboard / browser is ever touched.
"""

from gui_support import wait_until


def _isolated_page(monkeypatch, tmp_path):
    """An offscreen QApplication with an isolated config, and a bare
    SystemPage — the same guardrails as the theme suite."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    QApplication.instance() or QApplication([])
    from type_as_you_speak import gui_pages

    return gui_pages.SystemPage()


def test_the_system_page_carries_the_bug_report_button(monkeypatch, tmp_path):
    page = _isolated_page(monkeypatch, tmp_path)
    button = getattr(page, "bug_report_button", None)
    assert button is not None, "the System page must carry a bug-report button"
    assert button.text() == "Submit bug report"
    # The status line starts empty — it appears only once there is a result.
    assert page.bug_report_status.text() == ""


def test_submit_runs_off_thread_and_renders_the_web_result(monkeypatch, tmp_path):
    from type_as_you_speak import bug_report

    page = _isolated_page(monkeypatch, tmp_path)
    calls = []

    def fake_submit(**kwargs):
        calls.append(kwargs)
        return {
            "route": "web",
            "url": "https://github.com/iller7/type-as-you-speak/issues/new",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": True,
            "detail": "",
        }

    monkeypatch.setattr(bug_report, "submit_bundle", fake_submit)
    page.bug_report_button.click()
    # The work runs on the QThreadPool; the result lands back via the signal.
    wait_until(lambda: "Submit new issue" in page.bug_report_status.text())
    assert calls, "the submission must run"
    # The status tells the reporter what to do next in plain steps, and that
    # the diagnostics are on the clipboard to paste.
    assert "clipboard" in page.bug_report_status.text()
    assert page.bug_report_button.isEnabled()  # re-enabled after the result


def test_web_result_without_clipboard_still_names_the_saved_file(monkeypatch, tmp_path):
    from type_as_you_speak import bug_report

    page = _isolated_page(monkeypatch, tmp_path)
    monkeypatch.setattr(
        bug_report,
        "submit_bundle",
        lambda **kwargs: {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": False,
            "browser_opened": True,
            "detail": "",
        },
    )
    page.bug_report_button.click()
    wait_until(lambda: "Sanitised diagnostics" in page.bug_report_status.text())
    # No clipboard hint, but the saved file is named as the paste source and
    # the form-opened framing is still there.
    assert "clipboard" not in page.bug_report_status.text()
    assert str(tmp_path / "b.txt") in page.bug_report_status.text()
    assert page.bug_report_button.isEnabled()


def test_no_browser_names_the_saved_path(monkeypatch, tmp_path):
    from type_as_you_speak import bug_report

    page = _isolated_page(monkeypatch, tmp_path)
    monkeypatch.setattr(
        bug_report,
        "submit_bundle",
        lambda **kwargs: {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": False,
            "detail": "",
        },
    )
    page.bug_report_button.click()
    wait_until(lambda: "No browser opened" in page.bug_report_status.text())
    assert str(tmp_path / "b.txt") in page.bug_report_status.text()
    assert page.bug_report_button.isEnabled()


def test_worker_exception_surfaces_as_an_error_result(monkeypatch, tmp_path):
    from type_as_you_speak import bug_report

    page = _isolated_page(monkeypatch, tmp_path)

    def boom(**kwargs):
        raise RuntimeError("worker exploded")

    monkeypatch.setattr(bug_report, "submit_bundle", boom)
    page.bug_report_button.click()
    wait_until(lambda: "exploded" in page.bug_report_status.text())
    assert page.bug_report_button.isEnabled()


# ------------------------------------------------------------- the callout (#1036)


def test_the_web_result_rises_as_a_callout(monkeypatch, tmp_path):
    """#1036: the finish steps — whose crux is the paste — rose out of the
    page as plain paragraph text ("it's lost in all the ui"); the
    maintainer's pass put them in the callout treatment (#990's one
    mechanism): tint, accent border, the row that can't be missed."""
    from type_as_you_speak import bug_report, gui_wave

    page = _isolated_page(monkeypatch, tmp_path)
    monkeypatch.setattr(
        bug_report,
        "submit_bundle",
        lambda **kwargs: {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": True,
            "detail": "",
        },
    )
    page.bug_report_button.click()
    wait_until(lambda: "Submit new issue" in page.bug_report_status.text())
    accent = gui_wave.current_palette()["accent"]
    assert accent in page.bug_report_status.styleSheet(), (
        "the finish steps are not a callout — #1036"
    )


def test_the_other_branches_stay_plain(monkeypatch, tmp_path):
    """The callout treatment is the web route's finish steps; the
    no-browser and error branches keep the muted register — and a plain
    result after a callout clears it (the flag resets, not latches)."""
    from type_as_you_speak import bug_report, gui_wave

    page = _isolated_page(monkeypatch, tmp_path)
    accent = gui_wave.current_palette()["accent"]

    def stub(**kwargs):
        return {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": True,
            "detail": "",
        }

    # First a callout result, so the reset is the one under test.
    monkeypatch.setattr(bug_report, "submit_bundle", stub)
    page.bug_report_button.click()
    wait_until(lambda: "Submit new issue" in page.bug_report_status.text())
    assert accent in page.bug_report_status.styleSheet()

    plain_results = (
        ({"browser_opened": False}, "No browser opened"),
        ({"route": "error", "detail": "boom"}, "Could not submit"),
    )
    for overrides, needle in plain_results:
        result = stub()
        result.update(overrides)
        monkeypatch.setattr(bug_report, "submit_bundle", lambda _r=result, **kw: _r)
        page.bug_report_button.click()
        wait_until(lambda n=needle: n in page.bug_report_status.text())
        assert accent not in page.bug_report_status.styleSheet(), (
            f"the {needle!r} branch kept the callout — #1036"
        )


def test_the_callout_re_derives_on_a_scheme_flip(monkeypatch, tmp_path):
    """The callout's treatment bakes the scheme's tokens (#990's
    precedent, the lifecycle's callout pass): a flip re-derives it while
    the finish steps are up — stale hex is not the register."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import bug_report, gui_wave

    # A silent portal: the scheme seam reads the platform alone (#1194).
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    page = _isolated_page(monkeypatch, tmp_path)
    monkeypatch.setattr(
        bug_report,
        "submit_bundle",
        lambda **kwargs: {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": True,
            "detail": "",
        },
    )
    page.bug_report_button.click()
    wait_until(lambda: "Submit new issue" in page.bug_report_status.text())
    light_style = page.bug_report_status.styleSheet()
    assert gui_wave.current_palette()["accent"] in light_style
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    QApplication.processEvents()
    dark_style = page.bug_report_status.styleSheet()
    assert gui_wave.current_palette()["accent"] in dark_style
    assert dark_style != light_style, "the callout kept the stale scheme's tokens"


def test_a_plain_muted_result_and_the_pill_hint_rewear_on_a_flip(monkeypatch, tmp_path):
    """#1208: the plain (non-callout) bug-report register and the pill hint
    bake the muted colour at construction; a flip re-derives both through
    the one read so neither sits dark-on-dark on the dark face."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_wave

    # A silent portal: the scheme seam reads the platform alone (#1194).
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    page = _isolated_page(monkeypatch, tmp_path)
    page._style_bug_report_status(callout=False)  # the plain muted register
    light_status = page.bug_report_status.styleSheet()
    light_hint = page.pill_hint.styleSheet()
    assert gui_wave.current_palette()["muted"] in light_status
    assert gui_wave.current_palette()["muted"] in light_hint
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    QApplication.processEvents()
    dark_status = page.bug_report_status.styleSheet()
    dark_hint = page.pill_hint.styleSheet()
    assert gui_wave.current_palette()["muted"] in dark_status
    assert gui_wave.current_palette()["muted"] in dark_hint
    assert dark_status != light_status, "the plain register kept the stale muted"
    assert dark_hint != light_hint, "the pill hint kept the stale muted"


def test_the_callout_is_floored_at_its_wrapped_content(monkeypatch, tmp_path):
    """The callout is a word-wrap QLabel and its sizeHint omits the
    stylesheet's padding and border, so when the page overflows the scroll
    viewport the layout handed it exactly that and the multi-line finish
    steps clipped at top and bottom. The label is now floored at the
    wrapped content height plus the frame, so it can never be given less
    than its text needs."""
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import bug_report, gui_card

    page = _isolated_page(monkeypatch, tmp_path)
    page.resize(900, 700)
    page.show()
    monkeypatch.setattr(
        bug_report,
        "submit_bundle",
        lambda **kwargs: {
            "route": "web",
            "url": "https://github.com/x",
            "path": tmp_path / "b.txt",
            "clipboard": True,
            "browser_opened": True,
            "detail": "",
        },
    )
    page.bug_report_button.click()
    wait_until(lambda: "Submit new issue" in page.bug_report_status.text())
    QApplication.processEvents()
    lbl = page.bug_report_status
    # The floor sits at or above the bare sizeHint and carries the callout
    # frame, so the label can never be handed less than its wrapped text.
    assert lbl.minimumHeight() >= lbl.sizeHint().height()
    assert lbl.minimumHeight() >= gui_card.CALLOUT_FRAME_V


# ------------------------------------------------------------- help surface


def test_bug_report_button_carries_no_native_tooltip(monkeypatch, tmp_path):
    # The Help panel is the help surface (#230): the per-field native tooltip
    # is gone so hovering never shows a second copy of the same words. The
    # bug-report button is no exception — its explanation lives in TIPS.
    page = _isolated_page(monkeypatch, tmp_path)
    assert page.bug_report_button.toolTip() == ""


def test_bug_report_button_streams_its_help_on_hover(history_env):
    # history_env builds a real SettingsWindow with the construction stubs.
    # The button is an action, not a settings field, so it is not in
    # page.fields — SettingsWindow registers it individually, like the
    # dictation key and the history filter. The whole point of the registration
    # is that hovering or tabbing to the button streams its TIPS entry to the
    # Help panel (the Monitor renders help_tip there) under the button's own
    # name — so the help section updates for this button like every other.
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    win = history_env
    button = win._pages["system"].bug_report_button
    # Registered: it carries the shared TIPS text under its own heading ...
    assert win._tips.get(button) == gui_data.TIPS["bug_report"]
    assert win._titles.get(button) == "Submit bug report"
    # ... and the panel is its only surface: no duplicate native tooltip.
    assert button.toolTip() == ""
    # An Enter (hover) on the button fires the help stream with exactly that.
    seen = []
    win.help_tip.connect(lambda title, tip: seen.append((title, tip)))
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    assert seen == [("Submit bug report", gui_data.TIPS["bug_report"])]
