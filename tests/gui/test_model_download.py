import os
import subprocess

import pytest


@pytest.fixture
def application(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


def run_download(job, model="tiny.en", cancel=False, engine="whisper"):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    results = []

    def finished(outcome, code):
        results.append((outcome, code))
        loop.quit()

    job.finished.connect(finished)
    deadline.start(5000)
    job.start(engine, model)
    if cancel:
        QTimer.singleShot(50, job.cancel)
    if not results:
        loop.exec()
    deadline.stop()
    job.shutdown()
    assert len(results) == 1
    assert not job.running
    return results[0]


def test_child_output_and_private_environment_never_escape(
    application, monkeypatch, capsys
):
    from type_as_you_speak import gui_download

    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "0")
    monkeypatch.setattr(
        gui_download,
        "_DOWNLOAD_CODE",
        "import os,sys; assert os.environ['HF_HUB_DISABLE_TELEMETRY']=='1'; print('PRIVATE_STDOUT'); print('PRIVATE_STDERR',file=sys.stderr)",
    )
    job = gui_download.ModelDownload()
    assert run_download(job) == ("ready", 0)
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err


@pytest.mark.parametrize("action", ["cancel", "timeout", "close"])
def test_stalled_child_is_killed_without_waiting_for_stdout_eof(
    application, monkeypatch, action
):
    from type_as_you_speak import gui_download
    from PySide6.QtCore import QProcess, QTimer

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "import time; time.sleep(30)")
    job = gui_download.ModelDownload(timeout_ms=50 if action == "timeout" else 30000)
    if action == "close":
        QTimer.singleShot(50, job.shutdown)
    outcome, _ = run_download(job, cancel=action == "cancel")
    assert outcome == ("timed-out" if action == "timeout" else "cancelled")
    assert job.process.state() == QProcess.ProcessState.NotRunning


def test_failed_process_launch_finishes_once(application, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download.sys, "executable", "/missing/python-for-test")
    outcome, code = run_download(gui_download.ModelDownload())
    assert outcome == "launch-failed"
    assert code != 0


@pytest.mark.parametrize(
    "code,outcome",
    [
        (1, "download-failed"),
        (2, "disk-full"),
        (3, "unavailable"),
        (4, "validation-failed"),
        (99, "download-failed"),
    ],
)
def test_child_error_codes_are_bounded_statuses(
    application, monkeypatch, code, outcome
):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", f"raise SystemExit({code})")
    assert run_download(gui_download.ModelDownload()) == (outcome, code)


@pytest.fixture
def settings(application, monkeypatch, tmp_path, destroy_window):
    import json
    from type_as_you_speak import gui

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for name in ("_nvidia_gpu", "_amd_gpu"):
        monkeypatch.setattr(gui.gui_system, name, lambda: None)
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(
        gui.SettingsWindow,
        "_tays",
        lambda *args: subprocess.CompletedProcess(
            [], 0, json.dumps({"running": False})
        ),
    )

    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)


def test_window_close_stops_its_download(settings, monkeypatch):
    from type_as_you_speak import gui_download
    from PySide6.QtCore import QProcess

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "import time; time.sleep(30)")
    settings._download_clicked()
    job = settings._download
    settings.close()
    assert not job.running
    assert job.process.state() == QProcess.ProcessState.NotRunning


@pytest.mark.parametrize("code", [4, "PRIVATE_CODE", None])
def test_download_log_is_private_metadata_only(settings, code):
    from type_as_you_speak import cli

    settings._log_download("PRIVATE_STATUS", code)
    log = cli._state_dir() / "model-download.log"
    text = log.read_text(encoding="utf-8")
    assert "PRIVATE" not in text
    assert f"exit={4 if code == 4 else -1}" in text
    assert log.stat().st_mode & 0o777 == 0o600


def test_download_log_refuses_symlinks(settings, tmp_path):
    from type_as_you_speak import cli

    target = tmp_path / "unrelated"
    target.write_text("preserve", encoding="utf-8")
    (cli._state_dir() / "model-download.log").symlink_to(target)
    settings._log_download("ready", 0)
    assert target.read_text(encoding="utf-8") == "preserve"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO regression")
def test_download_log_fifo_cannot_block_the_gui(settings):
    import sys
    from type_as_you_speak import cli

    os.mkfifo(cli._state_dir() / "model-download.log")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from type_as_you_speak.gui_settings import SettingsWindow; SettingsWindow._log_download(None, 'ready', 0)",
        ],
        env=dict(os.environ),
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0


def test_cached_model_remains_verifiable(settings, monkeypatch):
    from type_as_you_speak import gui

    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: True)
    settings._update_download_btn()
    assert settings.dl_btn.isEnabled()
    assert "verify" in settings.dl_btn.text()


def test_validation_failure_offers_explicit_repair(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "raise SystemExit(4)")
    settings._download_clicked()
    assert run_download(settings._download)[0] == "validation-failed"
    assert "validation failed" in settings.model_label.text()
    assert "Repair" in settings.dl_btn.text()
    calls = []
    original = gui_download.ModelDownload.start

    def start(job, engine, name, **kwargs):
        calls.append((engine, name, kwargs))
        original(job, engine, name, **kwargs)

    monkeypatch.setattr(gui_download.ModelDownload, "start", start)
    settings._download_clicked()
    assert calls == [("whisper", settings._selected_model(), {"force": True})]
    assert run_download(settings._download)[0] == "validation-failed"


def test_download_child_dispatches_through_the_engine_registry(
    application, monkeypatch
):
    """The engine name crosses into the download child via argv and rides
    the registry seam (issue #274 step 5): the stub answers with an exit
    code that names the engine it saw."""
    from type_as_you_speak import gui_download

    command, _env = gui_download.download_process_command("granite", "470m", force=True)
    assert command[-3:] == ["granite", "470m", "1"]

    monkeypatch.setattr(
        gui_download,
        "_DOWNLOAD_CODE",
        "import sys; sys.exit(7 if sys.argv[1] == 'granite' else 3)",
    )
    job = gui_download.ModelDownload()
    assert run_download(job, engine="granite", model="470m") == ("download-failed", 7)
    job2 = gui_download.ModelDownload()
    assert run_download(job2) == ("unavailable", 3)


def test_phase_of_line_picks_pips_phase_lines():
    """pip's non-TTY stdout is stable plain lines (verified 2026-12-15
    against a piped install): Collecting / Downloading / Using cached
    carry the package and its size; the install phase collapses to one
    phrase (its package list runs to hundreds of names); metadata and
    satisfied lines are noise."""
    from type_as_you_speak.gui_download import phase_of_line

    assert phase_of_line("Collecting torch") == "Collecting torch"
    assert (
        phase_of_line("  Downloading torch-2.15.0-py3-none-any.whl (88.8 MB)")
        == "Downloading torch-2.15.0-py3-none-any.whl (88.8 MB)"
    )
    assert (
        phase_of_line("  Using cached shellingham-1.5.4-py2.py3-none-any.whl (9.8 kB)")
        == "Using cached shellingham-1.5.4-py2.py3-none-any.whl (9.8 kB)"
    )
    assert (
        phase_of_line("Installing collected packages: torch, transformers")
        == "Installing collected packages…"
    )
    assert (
        phase_of_line("  Using cached torch-2.15.0-py3-none-any.whl.metadata (63 kB)")
        == ""
    )
    assert phase_of_line("Requirement already satisfied: numpy in /x") == ""
    assert phase_of_line("") == ""
