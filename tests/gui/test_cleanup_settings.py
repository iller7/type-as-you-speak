"""The cleanup-model row in the settings window (#480): download status,
progress and the enable toggle. The download child carries the same
contract as `tays download --cleanup` (cleanup_model.download_command,
the shared exit codes); the toggle is a plain config key the download
never flips.

The pass is temporarily disabled (cleanup_model.FEATURE_ENABLED is
False, #491): the row surfaces the download, but the toggle stays
greyed out. The tests pin the shipped gated state and the revisit
path (the flag flipped back on) with a monkeypatched flag."""

import pytest


@pytest.fixture
def application(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


@pytest.fixture
def settings(idle_status, application, monkeypatch, tmp_path, destroy_window):
    """A real SettingsWindow under temporary config/state trees.

    The same guardrails as the save suite: record dialogs instead of
    running a modal loop, record tray launches instead of spawning a real
    tray, keep the hardware probes deterministic.
    """
    from type_as_you_speak import gui

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("DICTATE_CLEANUP_MODEL", raising=False)
    for name in ("_nvidia_gpu", "_amd_gpu"):
        monkeypatch.setattr(gui.gui_system, name, lambda: None)
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    # Keep the cleanup row off the machine's real model cache: the row's
    # state must come from this test session's temporary directory, never
    # from whatever a real download left in the user's cache (and a
    # full-suite import order can freeze huggingface_hub's cache constant
    # before the fixture's HF_HOME applies).
    from type_as_you_speak import cleanup_model

    monkeypatch.setattr(
        cleanup_model, "cleanup_model_dir", lambda: tmp_path / "cleanup-model"
    )
    dialogs = []
    record = lambda *args: dialogs.append(args)  # noqa: E731
    monkeypatch.setattr(gui.QMessageBox, "critical", record)
    monkeypatch.setattr(gui.QMessageBox, "warning", record)
    monkeypatch.setattr(gui.QMessageBox, "information", record)
    launched = []
    monkeypatch.setattr(
        gui.SettingsWindow, "_launch_tray", lambda self: launched.append(1)
    )  # noqa: E731
    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)


def run_cleanup_download(window, cancel=False, timeout_ms=8000):
    """Press the row's button and pump the event loop until the child
    ends. Returns the (outcome, exit_code) the window saw."""
    from PySide6.QtCore import QEventLoop, QTimer

    window._cleanup_download_clicked()
    job = window._cleanup_download
    assert job is not None
    results = []
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)

    def finished(outcome, code):
        results.append((outcome, code))
        loop.quit()

    job.finished.connect(finished)
    deadline.start(timeout_ms)
    if cancel:
        QTimer.singleShot(50, job.cancel)
    if not results:
        loop.exec()
        deadline.stop()
        job.shutdown()  # still running: the window must be able to stop it
    assert len(results) == 1
    assert not job.running
    return results[0]


# ---- the enable toggle: a plain config key, saved like every other --------


def test_cleanup_toggle_round_trips_through_save_and_reload(settings, tmp_path):
    from type_as_you_speak import config

    settings._fields["cleanup_model"].setChecked(True)
    settings.save()
    assert config.load_config()["cleanup_model"] is True
    settings._fields["cleanup_model"].setChecked(False)
    settings.reload()
    assert settings._fields["cleanup_model"].isChecked() is True


def test_cleanup_toggle_has_a_help_tip(settings):
    from type_as_you_speak import gui_data

    assert "cleanup_model" in gui_data.TIPS
    checkbox = settings._fields["cleanup_model"]
    assert settings._tips.get(checkbox) == gui_data.TIPS["cleanup_model"]


# ---- the status line and button: the cache decides ------------------------


def test_cleanup_status_reflects_the_download_state(settings, tmp_path):
    from type_as_you_speak import cleanup_model

    directory = tmp_path / "cleanup-model"

    # nothing on disk yet: the status names the model and carries the
    # temporary-disable note; the checkbox stays greyed out
    settings.reload()
    assert "not downloaded" in settings.cleanup_model_status.text()
    assert cleanup_model.MODEL_LABEL in settings.cleanup_model_status.text()
    assert "temporarily disabled" in settings.cleanup_model_status.text()
    assert settings.cleanup_dl_btn.text() == settings.tr("Download")
    assert not settings._fields["cleanup_model"].isEnabled()
    assert settings.cleanup_output.isHidden()

    # a converted model with its envelope is ready: the download button
    # offers the re-verify, but the checkbox stays greyed while the
    # feature is disabled - the cache never enables it on its own
    directory.mkdir(parents=True)
    (directory / cleanup_model.ENVELOPE_FILE).write_text("{}", encoding="utf-8")
    settings.reload()
    assert "cached" in settings.cleanup_model_status.text()
    assert "temporarily disabled" in settings.cleanup_model_status.text()
    assert settings.cleanup_dl_btn.text() == settings.tr("Download / verify")
    checkbox = settings._fields["cleanup_model"]
    assert not checkbox.isEnabled()
    assert not checkbox.isChecked()


def test_cached_model_activates_the_toggle_when_the_feature_is_enabled(
    settings, tmp_path, monkeypatch
):
    # The revisit path (#491): with FEATURE_ENABLED flipped back on, the
    # row's original contract holds - the checkbox is only active once
    # the model is downloaded and verified, and never checked by the
    # cache state itself.
    from type_as_you_speak import cleanup_model

    monkeypatch.setattr(cleanup_model, "FEATURE_ENABLED", True)
    directory = tmp_path / "cleanup-model"

    settings.reload()
    assert not settings._fields["cleanup_model"].isEnabled()
    assert "temporarily disabled" not in settings.cleanup_model_status.text()

    directory.mkdir(parents=True)
    (directory / cleanup_model.ENVELOPE_FILE).write_text("{}", encoding="utf-8")
    settings.reload()
    assert "cached" in settings.cleanup_model_status.text()
    checkbox = settings._fields["cleanup_model"]
    assert checkbox.isEnabled()
    assert not checkbox.isChecked()


# ---- the download child: the shared contract ------------------------------


def test_cleanup_download_command_builds_the_shared_contract():
    from type_as_you_speak import gui_download

    command, env = gui_download.cleanup_download_process_command()
    assert command[1] == "-c"
    assert "cleanup_model" in command[2]
    assert command[-1] == "0"  # the force flag crosses via argv
    assert env["HF_HUB_DISABLE_TELEMETRY"] == "1"

    command, _env = gui_download.cleanup_download_process_command(force=True)
    assert command[-1] == "1"


@pytest.mark.parametrize(
    "code,outcome",
    [
        (0, "ready"),
        (1, "download-failed"),
        (2, "disk-full"),
        (3, "unavailable"),
        (4, "validation-failed"),
        (6, "tools-failed"),
        (99, "download-failed"),
    ],
)
def test_cleanup_download_exit_codes_use_the_shared_contract(
    settings, monkeypatch, code, outcome
):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(
        gui_download, "_CLEANUP_DOWNLOAD_CODE", f"raise SystemExit({code})"
    )
    assert run_cleanup_download(settings) == (outcome, code)


def test_download_does_not_flip_the_enable_toggle(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_CLEANUP_DOWNLOAD_CODE", "raise SystemExit(0)")
    checkbox = settings._fields["cleanup_model"]
    assert not checkbox.isChecked()
    run_cleanup_download(settings)
    assert not checkbox.isChecked()
    # and while the pass is disabled the window says so - it never
    # promises a checkbox to tick
    assert "temporarily disabled" in settings.statusBar().currentMessage()


def test_successful_download_stays_gated_while_the_feature_is_disabled(
    settings, monkeypatch, tmp_path
):
    from type_as_you_speak import gui_download

    # A successful download leaves the model on disk (the child's proof);
    # while the feature is disabled the checkbox stays greyed - enabling
    # is the user's tick, never the download's, and never the cache's.
    directory = tmp_path / "cleanup-model"
    monkeypatch.setattr(
        gui_download,
        "_CLEANUP_DOWNLOAD_CODE",
        "from pathlib import Path; "
        f"d = Path({str(directory)!r}); "
        "d.mkdir(parents=True, exist_ok=True); "
        "(d / 'prompt-envelope.json').write_text('{}', encoding='utf-8'); "
        "raise SystemExit(0)",
    )
    checkbox = settings._fields["cleanup_model"]
    assert not checkbox.isEnabled()
    run_cleanup_download(settings)
    assert not checkbox.isEnabled()
    assert not checkbox.isChecked()
    assert "cached" in settings.cleanup_model_status.text()
    assert settings.cleanup_output.isHidden()


def test_successful_download_activates_the_toggle_when_the_feature_is_enabled(
    settings, monkeypatch, tmp_path
):
    from type_as_you_speak import cleanup_model, gui_download

    # The revisit path (#491) with the flag flipped back on: a successful
    # download leaves the model on disk and the checkbox becomes active
    # but stays unchecked - enabling is the user's tick, never the
    # download's.
    monkeypatch.setattr(cleanup_model, "FEATURE_ENABLED", True)
    directory = tmp_path / "cleanup-model"
    monkeypatch.setattr(
        gui_download,
        "_CLEANUP_DOWNLOAD_CODE",
        "from pathlib import Path; "
        f"d = Path({str(directory)!r}); "
        "d.mkdir(parents=True, exist_ok=True); "
        "(d / 'prompt-envelope.json').write_text('{}', encoding='utf-8'); "
        "raise SystemExit(0)",
    )
    checkbox = settings._fields["cleanup_model"]
    assert not checkbox.isEnabled()
    run_cleanup_download(settings)
    assert checkbox.isEnabled()
    assert not checkbox.isChecked()
    assert "cached" in settings.cleanup_model_status.text()
    assert settings.cleanup_output.isHidden()
    # and the window says how to enable it
    assert "checkbox" in settings.statusBar().currentMessage()


def test_ready_outcome_shows_the_cached_state(settings, monkeypatch, tmp_path):
    from type_as_you_speak import cleanup_model, gui_download

    directory = tmp_path / "cleanup-model"
    directory.mkdir(parents=True)
    (directory / cleanup_model.ENVELOPE_FILE).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(gui_download, "_CLEANUP_DOWNLOAD_CODE", "raise SystemExit(0)")
    run_cleanup_download(settings)
    assert "cached" in settings.cleanup_model_status.text()


def test_tools_failure_points_at_the_toolchain(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_CLEANUP_DOWNLOAD_CODE", "raise SystemExit(6)")
    run_cleanup_download(settings)
    text = settings.cleanup_model_status.text()
    assert "torch toolchain" in text
    assert "Install system tools" in text
    assert "[granite]" in text


# ---- the child lifecycle: private environment, cancel, close --------------


def test_cleanup_child_output_and_private_environment_never_escape(
    settings, monkeypatch, capsys
):
    from type_as_you_speak import gui_download

    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "0")
    monkeypatch.setattr(
        gui_download,
        "_CLEANUP_DOWNLOAD_CODE",
        "import os,sys; assert os.environ['HF_HUB_DISABLE_TELEMETRY']=='1'; "
        "print('PRIVATE_STDOUT'); print('PRIVATE_STDERR',file=sys.stderr)",
    )
    assert run_cleanup_download(settings) == ("ready", 0)
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err


def test_cancel_stops_the_cleanup_download(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(
        gui_download, "_CLEANUP_DOWNLOAD_CODE", "import time; time.sleep(30)"
    )
    outcome, _code = run_cleanup_download(settings, cancel=True)
    assert outcome == "cancelled"
    # the line carries the cancellation message, the area closes and the
    # button resets - the engine download's cancel lifecycle
    assert "cancelled" in settings.cleanup_model_status.text()
    assert settings.cleanup_dl_btn.text() == settings.tr("Download")
    assert settings.cleanup_dl_btn.isEnabled()
    assert settings.cleanup_output.isHidden()


def test_window_close_stops_the_cleanup_download(settings, monkeypatch):
    from type_as_you_speak import gui_download
    from PySide6.QtCore import QProcess

    monkeypatch.setattr(
        gui_download, "_CLEANUP_DOWNLOAD_CODE", "import time; time.sleep(30)"
    )
    settings._cleanup_download_clicked()
    job = settings._cleanup_download
    assert job is not None
    settings.close()
    assert job.process.state() == QProcess.ProcessState.NotRunning


# ---- construction when the download chain is absent (#530) ------------------


def test_window_constructs_when_the_cache_chain_is_unavailable(
    idle_status, application, monkeypatch, tmp_path, destroy_window
):
    """#530: the cache root's import chain genuinely belongs to the
    download path and stays strict there, but a profile that ships without
    it (the copr qualification build) must still open the window — the
    monitor constructs SettingsWindow eagerly, so a propagated ImportError
    would crash `tays gui`/`tays monitor` at startup. The row degrades
    honestly instead: cache status unavailable, download disabled,
    checkbox greyed out. Built without the settings fixture's
    cleanup_model_dir stub: this test must exercise the real import chain."""
    import sys

    from type_as_you_speak import cleanup_model, gui, gui_settings

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("DICTATE_CLEANUP_MODEL", raising=False)
    # Block the download chain's library the way the copr buildroot ships
    # without it: the import itself must fail, not just the cache constant.
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)
    for name in ("_nvidia_gpu", "_amd_gpu"):
        monkeypatch.setattr(gui.gui_system, name, lambda: None)
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    monkeypatch.setattr(gui_settings.SettingsWindow, "_launch_tray", lambda self: None)

    window = gui_settings.SettingsWindow()
    try:
        text = window.cleanup_model_status.text()
        assert "cache status unavailable" in text
        assert cleanup_model.MODEL_LABEL in text
        assert not window.cleanup_dl_btn.isEnabled()
        assert not window._fields["cleanup_model"].isEnabled()
    finally:
        window._timer.stop()
        destroy_window(window)
