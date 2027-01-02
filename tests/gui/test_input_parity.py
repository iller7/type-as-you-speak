"""The GUI end of first-run input parity (#989): the System tab reports the
requirements and offers the guided typing-input fix — the same report and the
same consent-gated fix `tays setup` has carried since #548. A desktop-only
user completes install → first dictation without typing a CLI command: open
the app, the app reports what is missing, the guided fix runs from the GUI
with approval.

The pins here are what only this surface decides: the report renders on the
first show and names the misses with their hints, the fix button offers the
plan with every command visible before anything runs, approving applies
exactly the approved steps off the UI thread, declining leaves the system
untouched, a failed step stops the plan with the remedy visible, and the
button streams its TIPS entry like every other action (#970). The probes and
the fixer itself are stubbed throughout — no ydotool probe, no /dev/uinput
open, no package manager is ever touched. The seams themselves are pinned in
the core tests (tests/core/test_input_setup.py, tests/core/test_setup.py).
"""

from gui_support import wait_until


def _isolated_page(monkeypatch, tmp_path):
    """An offscreen QApplication with an isolated config, and a bare
    SystemPage — the same guardrails as the bug-report suite."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    QApplication.instance() or QApplication([])
    from type_as_you_speak import gui_pages

    return gui_pages.SystemPage()


def _ok_state():
    from type_as_you_speak import input_setup

    return input_setup.InputState(
        pm="dnf",
        missing_packages=[],
        client_ok=True,
        uinput="ok",
        socket_ok=True,
        custom_socket=False,
        systemctl=True,
    )


_COMPLETE = [
    ("Strict offline protection (libseccomp)", True, ""),
    ("GUI session (Wayland or X11)", True, ""),
    ("ffmpeg", True, ""),
    ("PulseAudio (pactl)", True, ""),
    ("ydotool client", True, ""),
    ("ydotool daemon socket", True, ""),
    ("wl-copy (clipboard fallback)", True, ""),
    ("notify-send (desktop notifications)", True, ""),
]

_MISSES = [
    _COMPLETE[0],
    _COMPLETE[1],
    ("ffmpeg", False, "apt install ffmpeg / dnf install ffmpeg"),
    _COMPLETE[3],
    ("ydotool client", False, "install a compatible ydotool client and daemon"),
    ("ydotool daemon socket", False, "check YDOTOOL_SOCKET and /dev/uinput"),
    _COMPLETE[6],
    _COMPLETE[7],
]


def _stub_probes(monkeypatch, checks=None, gaps=(), steps=None):
    """Stub the report and the fixer's probes. ``checks``/``gaps``/``steps``
    are read live so a test can flip them between the check and the fix."""
    from type_as_you_speak import input_setup, setup

    holder = {"checks": checks if checks is not None else _COMPLETE}
    monkeypatch.setattr(setup, "runtime_checks", lambda: list(holder["checks"]))
    monkeypatch.setattr(input_setup, "detect", lambda **kw: _ok_state())
    monkeypatch.setattr(input_setup, "gaps", lambda state: list(gaps))
    monkeypatch.setattr(input_setup, "plan", lambda state, **kw: list(steps or []))
    return holder


# ------------------------------------------------------------- the surface


def test_the_system_page_carries_the_input_report_and_the_fix_button(
    monkeypatch, tmp_path
):
    page = _isolated_page(monkeypatch, tmp_path)
    button = getattr(page, "input_fix_btn", None)
    assert button is not None, "the System page must carry a fix-input button"
    assert button.text() == "Fix input stack…"
    # The Help panel is the help surface (#970): no native tooltip — the
    # button streams its TIPS entry instead.
    assert button.toolTip() == ""
    # #992: the settings family wears the designed register — the button is
    # not a native holdout beside the themed tabs.
    sheet = button.styleSheet()
    assert "border-radius: 8px" in sheet
    assert ":hover" in sheet and ":disabled" in sheet
    # Hidden until a check finds gaps to fix.
    assert not button.isVisible()


def test_first_show_reports_a_complete_stack(monkeypatch, tmp_path):
    _stub_probes(monkeypatch)
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: "complete" in page.input_status.text())
    assert not page.input_fix_btn.isVisible(), "a complete stack offers no fix"


def test_the_report_names_the_misses_and_their_hints(monkeypatch, tmp_path):
    _stub_probes(
        monkeypatch,
        checks=_MISSES,
        gaps=["missing packages: ffmpeg", "ydotool client missing or incompatible"],
    )
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: page.input_fix_btn.isVisible())
    text = page.input_status.text()
    # The report names what is missing — and the remedy for each.
    assert "ffmpeg" in text
    assert "apt install ffmpeg / dnf install ffmpeg" in text
    assert "ydotool client" in text
    # The satisfied rows stay out of the way: the tab names the misses.
    assert "Strict offline" not in text


# ------------------------------------------------- the consent contract


def test_the_dialog_text_carries_every_command_before_it_runs():
    """#989's contract, verbatim from the CLI: every command is shown before
    it runs. The dialog renders input_setup.consent_items — the same facts
    the CLI prints — so what is approved and what is shown cannot drift."""
    from type_as_you_speak import gui_pages, input_setup

    steps = [
        input_setup.Step(
            what="install the missing packages (ydotool)",
            argv=["dnf", "install", "-y", "ydotool"],
            sudo=True,
        ),
        input_setup.Step(
            what="enable and start the daemon unit",
            argv=["systemctl", "--user", "enable", "--now", "ydotoold.service"],
        ),
        input_setup.Step(what="ydotoold is missing — guidance only"),
    ]
    text = gui_pages.input_fix_dialog_text(steps)
    assert "install the missing packages (ydotool)" in text
    assert "sudo dnf install -y ydotool" in text
    assert "systemctl --user enable --now ydotoold.service" in text
    assert "ydotoold is missing — guidance only" in text
    # The approval sentence and the sudo note ride along.
    assert "approval" in text
    assert "sudo" in text


# ------------------------------------------------------- the fix flow


def test_approving_runs_the_approved_steps_off_thread(monkeypatch, tmp_path):
    from type_as_you_speak import input_setup

    planned = [
        input_setup.Step(
            what="enable and start the daemon unit",
            argv=["systemctl", "--user", "enable", "--now", "ydotoold.service"],
        )
    ]
    holder = _stub_probes(monkeypatch, checks=_MISSES, gaps=["socket"], steps=planned)
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: page.input_fix_btn.isVisible())

    applied: list = []
    started: list = []

    def fake_apply(steps, emit):
        applied.extend(steps)
        emit("  [$] enable and start the daemon unit")
        emit("  $ systemctl --user enable --now ydotoold.service")
        return True

    monkeypatch.setattr(input_setup, "apply_steps", fake_apply)
    monkeypatch.setattr(
        input_setup, "start_daemon_last_resort", lambda state: started.append(state)
    )
    # The approval dialog is stubbed at its seam: the test drives the
    # decision, the offscreen suite never opens a modal (#889).
    monkeypatch.setattr(page, "_ask_input_fix", lambda steps: True)

    page.input_fix_btn.click()
    # The fix runs on the QThreadPool; the report re-renders when it lands.
    # After the fix the stack is complete: the button stands down.
    holder["checks"] = _COMPLETE
    monkeypatch.setattr(input_setup, "gaps", lambda state: [])
    wait_until(lambda: not page.input_fix_btn.isVisible())
    assert applied == planned, "exactly the approved steps must run"
    assert started, "the last-resort daemon start must run after the plan"
    assert "systemctl" in page.input_fix_log.text()


def test_declining_leaves_the_system_untouched(monkeypatch, tmp_path):
    from type_as_you_speak import input_setup

    planned = [
        input_setup.Step(what="install", argv=["dnf", "install", "-y", "ydotool"])
    ]
    _stub_probes(monkeypatch, checks=_MISSES, gaps=["packages"], steps=planned)
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: page.input_fix_btn.isVisible())

    def forbidden(steps, emit):
        raise AssertionError("the fix ran without approval")

    monkeypatch.setattr(input_setup, "apply_steps", forbidden)
    monkeypatch.setattr(page, "_ask_input_fix", lambda steps: False)

    page.input_fix_btn.click()
    wait_until(lambda: "Left unchanged" in page.input_fix_log.text())
    # The decline message names the fallback and the manual path — the
    # CLI's wording, so both surfaces tell the same story.
    assert "clipboard" in page.input_fix_log.text()
    assert "manual remedy" in page.input_fix_log.text()


def test_a_failed_step_stops_the_plan_and_keeps_the_remedy_visible(
    monkeypatch, tmp_path
):
    from type_as_you_speak import input_setup

    planned = [
        input_setup.Step(what="install", argv=["dnf", "install", "-y", "ydotool"]),
        input_setup.Step(what="never", argv=["udevadm", "trigger"]),
    ]
    _stub_probes(monkeypatch, checks=_MISSES, gaps=["packages"], steps=planned)
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: page.input_fix_btn.isVisible())

    ran: list = []

    def fail_first(steps, emit):
        for step in steps:
            ran.append(step.what)
            if step.what == "install":
                emit("  !! exited with 1")
                emit("    sudo: a password is required")
                return False
        return True

    monkeypatch.setattr(input_setup, "apply_steps", fail_first)
    monkeypatch.setattr(page, "_ask_input_fix", lambda steps: True)

    page.input_fix_btn.click()
    # The failure lands: the log keeps the remedy, the plan stopped.
    wait_until(lambda: "a password is required" in page.input_fix_log.text())
    assert ran == ["install"], "the plan must stop at the first failure"
    # Gaps remain, so the button stays live for the manual path or a retry.
    assert page.input_fix_btn.isVisible()


def test_the_report_follows_a_scheme_flip(monkeypatch, tmp_path):
    """#990's contract extended to the report (#989): the token-driven
    colours re-render from the new scheme's table on a flip — the stored
    payload, not a re-probe."""
    _stub_probes(monkeypatch, checks=_MISSES, gaps=["packages"])
    from type_as_you_speak import gui_wave

    # A silent portal: the scheme seam reads the platform alone (#1194),
    # set before the page builds so it bakes the light palette.
    monkeypatch.setattr(gui_wave, "_portal_scheme", lambda: None)
    page = _isolated_page(monkeypatch, tmp_path)
    page.show()
    wait_until(lambda: page.input_fix_btn.isVisible())

    from PySide6.QtWidgets import QApplication

    light_text = page.input_status.text()
    monkeypatch.setattr(gui_wave, "scheme_is_dark", lambda: True)
    gui_wave.scheme_changed.emit(None)
    QApplication.processEvents()
    dark_text = page.input_status.text()
    assert gui_wave.current_palette()["danger"] in dark_text
    assert light_text != dark_text


# ------------------------------------------------------------- help surface


def test_input_fix_button_carries_no_native_tooltip(monkeypatch, tmp_path):
    page = _isolated_page(monkeypatch, tmp_path)
    assert page.input_fix_btn.toolTip() == ""


def test_input_fix_button_streams_its_help_on_hover(history_env):
    # history_env builds a real SettingsWindow with the construction stubs.
    # The fix button is an action, not a settings field — registered
    # individually, like the bug-report button (#970): hovering streams its
    # TIPS entry to the Help panel under the button's own name.
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui_data

    win = history_env
    button = win._pages["system"].input_fix_btn
    assert win._tips.get(button) == gui_data.TIPS["input_fix"]
    assert win._titles.get(button) == "Fix input stack…"
    assert button.toolTip() == ""
    seen = []
    win.help_tip.connect(lambda title, tip: seen.append((title, tip)))
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    assert seen == [("Fix input stack…", gui_data.TIPS["input_fix"])]
