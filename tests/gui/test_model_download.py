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


def run_download(job, model="tiny.en", cancel=False, engine="whisper", phases=None):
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
    if phases is not None:
        job.phase.connect(phases.append)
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
def settings(idle_status, application, monkeypatch, tmp_path, destroy_window):
    from type_as_you_speak import gui

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    from type_as_you_speak import gpus

    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)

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
    # #990's stepper: the files are complete, so the download step reads
    # as done — Download greys out with the done tick (the "Tools
    # installed ✓" precedent) — and Verify is the enabled standing
    # re-check.
    assert not settings.dl_btn.isEnabled()
    assert settings.dl_btn.text() == "Downloaded ✓"
    assert settings.verify_btn.isEnabled()


def test_the_stepper_shows_both_steps_from_the_start(settings):
    """#990: the two-step plan is visible from the start — Download
    enabled, Verify greyed (the maintainer's question "does that mean
    the Verify existed before this step and was greyed out?" answered
    in the UI: yes, and the grey reads as the plan, not a defect)."""
    settings._update_download_btn()
    assert settings.dl_btn.text() == "Download"
    assert settings.dl_btn.isEnabled()
    assert settings.verify_btn.text() == "Verify"
    assert not settings.verify_btn.isEnabled()


def test_the_stepper_greys_verify_while_a_download_runs(settings, monkeypatch):
    """#990: during the download the Download button carries the cancel
    path and Verify stays greyed — progress reads in the status area,
    the stepper does not offer a second action mid-flight."""
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "import time; time.sleep(30)")
    settings.dl_btn.click()
    job = settings._download
    assert job is not None
    assert job.process.waitForStarted(5000)
    assert settings.dl_btn.text() == "Cancel download"
    assert settings.dl_btn.isEnabled()
    assert not settings.verify_btn.isEnabled()
    settings.dl_btn.click()  # cancel
    if job.running:
        assert job.process.waitForFinished(5000)
    assert settings.dl_btn.text() == "Download"
    assert settings.dl_btn.isEnabled()
    assert not settings.verify_btn.isEnabled()


def test_the_stepper_verify_is_the_standing_recheck(settings, monkeypatch):
    """#990: Verify runs the same job as the Download button ever did
    (the job decides download vs verify from the cache) — the standing
    re-check, and the post-tools check in the file-check-only case."""
    from type_as_you_speak import gui, gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "raise SystemExit(0)")
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: True)
    settings._update_download_btn()
    assert settings.verify_btn.isEnabled()
    settings.verify_btn.click()
    assert run_download(settings._download) == ("ready", 0)
    # The completed state reads as done: the grey tick + the enabled
    # re-check.
    assert not settings.dl_btn.isEnabled()
    assert settings.dl_btn.text() == "Downloaded ✓"
    assert settings.verify_btn.isEnabled()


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


def test_download_child_lines_reach_the_phase_signal(application, monkeypatch):
    """The hub's piped lines — a \\r-overwritten file-count bar on stderr
    and the success line on stdout — surface as phase lines (the window's
    output area feeds on them). They stay in the pipe: the window's own
    streams never see them (the never-escape contract above)."""
    from type_as_you_speak import gui_download

    monkeypatch.setattr(
        gui_download,
        "_DOWNLOAD_CODE",
        "import sys;"
        "sys.stderr.write('Fetching 2 files:  50%|     | 1/2 "
        "[00:00<?, ?it/s]\\r');"
        "sys.stdout.write('Model downloaded and validated "
        "for offline use.\\n')",
    )
    phases = []
    job = gui_download.ModelDownload()
    assert run_download(job, phases=phases) == ("ready", 0)
    # both streams drain; the order between them is not guaranteed
    assert len(phases) == 2
    assert "Fetching 2 files — 1/2 (50%)" in phases
    assert "Model downloaded and validated for offline use." in phases


def test_download_phase_normalises_hub_bars_and_passes_text_through():
    """Only known messages and numeric file counts reach the progress label."""
    from type_as_you_speak.gui_download import download_phase

    assert (
        download_phase("Fetching 14 files:   0%|          | 0/14 [00:00<?, ?it/s]")
        == "Fetching 14 files — 0/14 (0%)"
    )
    assert (
        download_phase(
            "Fetching 14 files: 100%|██████████| 14/14 [00:00<00:00, 9165.02it/s]"
        )
        == "Fetching 14 files — 14/14 (100%)"
    )
    assert download_phase("PRIVATE: 50%|    | 1/2") == ""
    assert download_phase("WARNING: PRIVATE") == ""
    assert download_phase("Missing dependency: torchaudio (ImportError)")
    assert download_phase("   ") == ""
    assert download_phase("") == ""


def test_drain_splits_r_overwritten_bars_and_buffers_the_tail():
    """The shared drain: \\r-terminated bar segments are separate phase
    updates, an incomplete tail stays buffered until its terminator
    lands, and a stream that never terminates cannot grow the buffer
    without bound."""
    from type_as_you_speak.gui_download import _drain, download_phase

    bar = (
        "Fetching 2 files:  50%|     | 1/2 [00:00<?, ?it/s]\r"
        "Fetching 2 files: 100%|██████████| 2/2 "
        "[00:00<00:00, 9000.0it/s]\n"
    ).encode()
    phases, buf = _drain([bar], "", download_phase)
    assert phases == [
        "Fetching 2 files — 1/2 (50%)",
        "Fetching 2 files — 2/2 (100%)",
    ]
    assert buf == ""
    # an incomplete segment stays buffered until its terminator lands
    phases, buf = _drain([b"Fetching 2 files:  50%|  | 1/2 [00:0"], "", download_phase)
    assert phases == []
    phases, buf = _drain([b"0<?, ?it/s]\r"], buf, download_phase)
    assert phases == ["Fetching 2 files — 1/2 (50%)"]
    assert buf == ""
    # the cap: a stream with no terminator is kept to the last 4 KB
    phases, buf = _drain([b"x" * 70000], "", download_phase)
    assert len(buf) == 4096


# ---- the install command (issue #274 step 5): the device choice maps to
# the wheels, PCI sysfs detection picks for Auto/ROCm, and a later switch
# to GPU force-reinstalls torch. Hermetic: the devices root is a fake
# tree, never the machine's real one.


def _fake_pci(tmp_path, *vendors):
    """A stand-in /sys/bus/pci/devices: one directory per device, each
    holding its vendor id."""
    root = tmp_path / "pci"
    for i, vendor in enumerate(vendors):
        dev = root / f"{i:04x}:{i:04x}.0"
        dev.mkdir(parents=True)
        (dev / "vendor").write_text(vendor + "\n", encoding="ascii")
    return root


def test_install_command_takes_the_cpu_index_without_an_nvidia_card(
    monkeypatch, tmp_path
):
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(
        toolchain, "_PCI_DEVICES", str(_fake_pci(tmp_path, "0x1002", "0x8086"))
    )
    command, _ = gui_download.install_tools_command()
    assert command[-2:] == ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]


def test_install_command_keeps_the_gpu_default_with_an_nvidia_card(
    monkeypatch, tmp_path
):
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(
        toolchain, "_PCI_DEVICES", str(_fake_pci(tmp_path, "0x1002", "0x10de"))
    )
    command, _ = gui_download.install_tools_command()
    assert "--extra-index-url" not in command


def test_install_command_keeps_the_gpu_default_without_sysfs(monkeypatch):
    """No sysfs at all (non-Linux): the default wheel is the right pick."""
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(toolchain, "_PCI_DEVICES", "/nonexistent/pci")
    command, _ = gui_download.install_tools_command()
    assert "--extra-index-url" not in command


def test_install_command_keeps_the_gpu_default_when_enumeration_fails(
    monkeypatch, tmp_path
):
    """Uncertain detection keeps the GPU-capable command: a vendor path
    that cannot be read (here: a directory) must never strand a GPU
    machine on CPU wheels."""
    from type_as_you_speak import gui_download, toolchain

    root = tmp_path / "pci" / "0000:01:00.0"
    root.mkdir(parents=True)
    (root / "vendor").mkdir()  # open() on a directory raises OSError
    monkeypatch.setattr(toolchain, "_PCI_DEVICES", str(tmp_path / "pci"))
    command, _ = gui_download.install_tools_command()
    assert "--extra-index-url" not in command


def test_install_command_cpu_device_takes_the_cpu_index(monkeypatch, tmp_path):
    """Device=cpu is explicit intent: the CPU wheels win even with an
    NVIDIA card present."""
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(toolchain, "_PCI_DEVICES", str(_fake_pci(tmp_path, "0x10de")))
    command, _ = gui_download.install_tools_command("cpu")
    assert command[-2:] == ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]


def test_install_command_cuda_device_keeps_the_gpu_index(monkeypatch, tmp_path):
    """Device=cuda is explicit intent: the GPU-capable wheels win even
    with no NVIDIA card visible."""
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(toolchain, "_PCI_DEVICES", str(_fake_pci(tmp_path, "0x1002")))
    command, _ = gui_download.install_tools_command("cuda")
    assert "--extra-index-url" not in command


def test_install_command_rocm_device_falls_back_to_detection(monkeypatch, tmp_path):
    """Granite has no ROCm torch path: a ROCm choice falls back to PCI
    detection — no NVIDIA card means the CPU chain."""
    from type_as_you_speak import gui_download, toolchain

    monkeypatch.setattr(toolchain, "_PCI_DEVICES", str(_fake_pci(tmp_path, "0x1002")))
    command, _ = gui_download.install_tools_command("rocm")
    assert command[-2:] == ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]


def test_install_command_force_torch_switches_from_the_default_index():
    """The later-switch case: the extra is present but torch is the CPU
    build while the Device choice demands a GPU — reinstall torch from
    the default index (a plain install would leave +cpu in place: it
    already satisfies the spec). The range mirrors the extra in
    pyproject.toml."""
    from type_as_you_speak import gui_download, toolchain

    command, _ = gui_download.install_tools_command("cuda", force_torch=True)
    assert command[-2:] == ["--force-reinstall", "torch>=2.15,<3"]
    assert toolchain._GRANITE_SPEC not in command


def test_install_tools_command_resolves_uv_beyond_path(monkeypatch, tmp_path):
    """#994: a desktop launcher's PATH misses ~/.local/bin — a uv the
    machine has (pipx, the Astral installer) must still run, or the button
    dead-ends on a machine that has uv."""
    from type_as_you_speak import gui_download, model_cache

    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: tmp_path)
    uv_bin = tmp_path / "home" / ".local" / "bin"
    uv_bin.mkdir(parents=True)
    uv = uv_bin / "uv"
    uv.write_text("#!/bin/sh\necho uv 0.10.0\n")
    uv.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", "")
    command, _ = gui_download.install_tools_command()
    assert command[0] == str(uv)


def test_install_tools_command_without_uv_raises_the_guided_error(
    monkeypatch, tmp_path
):
    """#994: with uv unresolvable the route must not build a command that
    dead-ends at launch — it raises the dedicated error the window turns
    into a guided step with the exact install command."""
    from type_as_you_speak import gui_download, model_cache

    monkeypatch.setattr(model_cache, "native_tools_dir", lambda: tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))  # no uv under the fake home
    monkeypatch.setenv("PATH", "")
    with pytest.raises(gui_download.UvUnavailable):
        gui_download.install_tools_command()


def test_prefetch_tells_users_how_to_validate(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "raise SystemExit(5)")
    messages = []
    monkeypatch.setattr(settings, "_say", messages.append)
    settings._eng_btns["granite"].setChecked(True)
    settings._download_clicked()
    assert run_download(settings._download) == ("prefetched", 5)
    assert "Install system tools" in messages[-1]
    # #990's stepper: the message names the Verify button, not the old
    # "Download / verify" relabelling.
    assert "then Verify to check the model" in messages[-1]
    assert "validated" not in messages[-1]
    # The files are complete: the download step reads as done and Verify
    # is the enabled post-tools check. The stub child never wrote the
    # weights, so the files-complete state is simulated through the very
    # predicate production reads (weights in the cache).
    from type_as_you_speak import gui

    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: True)
    settings._update_download_btn()
    assert not settings.dl_btn.isEnabled()
    assert settings.dl_btn.text() == "Downloaded ✓"
    assert settings.verify_btn.isEnabled()


def test_progress_is_plain_text_and_filters_unknown_output(settings, monkeypatch):
    from PySide6.QtCore import Qt
    from type_as_you_speak import gui_download

    for label in (settings.model_status, settings.install_status):
        assert label.textFormat() == Qt.TextFormat.PlainText
    for line in (
        "Collecting https://PRIVATE",
        "Downloading /PRIVATE",
        "Using cached <b>PRIVATE</b>",
    ):
        assert gui_download.phase_of_line(line) == ""
    monkeypatch.setattr(
        gui_download,
        "_DOWNLOAD_CODE",
        "import sys,time; print('PRIVATE', end='', flush=True); time.sleep(0.1); "
        "print('Fetching 2 files: 50%|   | 1/2', file=sys.stderr, flush=True); "
        "print('TAIL')",
    )
    phases = []
    assert run_download(gui_download.ModelDownload(), phases=phases) == ("ready", 0)
    assert phases == ["Fetching 2 files — 1/2 (50%)"]


def test_broken_runtime_retry_does_not_refetch_weights(settings, monkeypatch):
    from type_as_you_speak import gui_download

    settings._eng_btns["granite"].setChecked(True)
    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "raise SystemExit(6)")
    settings._download_clicked()
    assert run_download(settings._download) == ("tools-failed", 6)
    assert "tools" in settings.model_label.text().lower()
    assert "Repair" not in settings.dl_btn.text()
    monkeypatch.setattr(
        gui_download, "_DOWNLOAD_CODE", "import sys; assert sys.argv[3] == '0'"
    )
    settings._download_clicked()
    assert run_download(settings._download) == ("ready", 0)


@pytest.mark.parametrize(
    "device,force", [("cpu", False), ("cuda", False), ("cuda", True)]
)
def test_install_in_unseeded_source_environment(monkeypatch, device, force):
    from importlib import util
    from type_as_you_speak import __version__, gui_download, model_cache

    monkeypatch.setattr(util, "find_spec", lambda name: None)
    # #994: pin the resolver — the test checks the command shape, not the
    # machine's uv.
    monkeypatch.setattr(model_cache, "resolve_uv", lambda: "/usr/bin/uv")
    monkeypatch.setattr(gui_download.sys, "prefix", "/test/venv")
    monkeypatch.setattr(gui_download.sys, "executable", "/test/venv/bin/python")
    command, env = gui_download.install_tools_command(device, force_torch=force)
    assert command[:3] == ["/usr/bin/uv", "pip", "install"]
    assert command[command.index("--python") + 1] == "/test/venv/bin/python"
    assert "--system" not in command
    assert ("--torch-backend" in command) == (device == "cpu")
    if device == "cpu":
        assert command[command.index("--torch-backend") + 1] == "cpu"
    if force:
        assert "--reinstall-package" in command
        assert "torch" in command
    else:
        assert f"tays[granite]=={__version__}" in command
    assert env["HF_HUB_DISABLE_TELEMETRY"] == "1"


@pytest.mark.parametrize("has_pip", [False, True])
@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_native_granite_install_is_private_and_matches_the_extra(
    monkeypatch, tmp_path, has_pip, device
):
    import sys
    import tomllib
    from pathlib import Path
    from importlib import util
    from type_as_you_speak import gui_download, model_cache, toolchain

    root = tmp_path / "user data"
    monkeypatch.setenv("XDG_DATA_HOME", str(root))
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setattr(util, "find_spec", lambda name: object() if has_pip else None)
    # #994: pin the resolver — the test checks the command shape, not the
    # machine's uv.
    monkeypatch.setattr(model_cache, "resolve_uv", lambda: "/usr/bin/uv")
    command, env = gui_download.install_tools_command(device)
    assert command[:3] == ["/usr/bin/uv", "pip", "install"]
    assert command[command.index("--python") + 1] == sys.executable
    target = Path(command[command.index("--target") + 1])
    assert target == root / "type-as-you-speak" / "tools" / sys.implementation.cache_tag
    assert not root.exists()
    assert "--system" not in command and "--break-system-packages" not in command
    assert "--only-binary" in command
    assert toolchain._GRANITE_SPEC not in command
    project = Path(__file__).parents[2] / "pyproject.toml"
    extra = tomllib.loads(project.read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]["granite"]
    assert all(spec in command for spec in extra)
    assert ("--torch-backend" in command) == (device == "cpu")
    assert env["HF_HUB_DISABLE_TELEMETRY"] == "1"


def test_switching_native_tools_reinstalls_both_torch_wheels(monkeypatch, tmp_path):
    import sys
    from type_as_you_speak import gui_download

    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    command, _ = gui_download.install_tools_command("cuda", force_torch=True)
    assert "--target" in command and "--torch-backend" not in command
    assert {
        command[i + 1] for i, arg in enumerate(command) if arg == "--reinstall-package"
    } == {"torch", "torchaudio"}


def test_cancel_after_changing_model_restores_download_controls(settings, monkeypatch):
    from type_as_you_speak import gui_download

    monkeypatch.setattr(gui_download, "_DOWNLOAD_CODE", "import time; time.sleep(30)")
    settings.dl_btn.click()
    job = settings._download
    assert job.process.waitForStarted(5000)
    settings.model_slider.setValue(0)
    assert "Downloading" in settings.model_label.text()
    assert settings.dl_btn.text() == "Cancel download"
    settings.dl_btn.click()
    if job.running:
        assert job.process.waitForFinished(5000)
    assert settings._download is None
    assert "cancelled" in settings.model_label.text()
    assert settings.dl_btn.isEnabled()
    assert settings.dl_btn.text() == "Download"
    assert settings.model_status.isHidden()


def test_download_log_preserves_hard_linked_files(settings, tmp_path):
    from type_as_you_speak import cli

    target = tmp_path / "original"
    target.write_bytes(b"unchanged")
    (cli._state_dir() / "model-download.log").hardlink_to(target)
    settings._log_download("ready", 0)
    assert target.read_bytes() == b"unchanged"


def test_oversize_download_log_restarts_with_only_the_new_event(settings, monkeypatch):
    from type_as_you_speak import cli

    log = cli._state_dir() / "model-download.log"
    monkeypatch.setattr(cli.system, "MAX_LOG_BYTES", 4)
    log.write_bytes(b"stale\n")
    settings._log_download("ready", 0)
    text = log.read_text(encoding="utf-8")
    assert len(text.splitlines()) == 1
    assert text.endswith("outcome=ready exit=0\n")


def test_install_retry_never_combines_output_from_two_children(
    application, monkeypatch
):
    import sys

    from PySide6.QtCore import QProcess
    from type_as_you_speak import gui_download

    job = gui_download.ToolInstall()
    phases = []
    outcomes = []
    job.phase.connect(phases.append)
    job.finished.connect(lambda outcome, code: outcomes.append((outcome, code)))
    scripts = iter(
        [
            "print('Collecting ', end=''); raise SystemExit(1)",
            "import sys; print('private'); print('Collecting torch'); print('Collecting secret', file=sys.stderr)",
        ]
    )
    monkeypatch.setattr(
        gui_download,
        "install_tools_command",
        lambda *a, **kw: ([sys.executable, "-c", next(scripts)], dict(os.environ)),
    )
    for _ in range(2):
        job.start()
        assert job.process.waitForFinished(5000)
        assert job.process.state() == QProcess.ProcessState.NotRunning
        assert not job.timer.isActive()
    assert outcomes == [("install-failed", 1), ("installed", 0)]
    assert phases == ["Collecting torch"]


@pytest.mark.parametrize("stop", ["timed-out", "shut-down", "launch-failed"])
def test_tool_install_stops_once(application, monkeypatch, stop):
    import sys

    from PySide6.QtCore import QEventLoop, QProcess, QTimer
    from type_as_you_speak import gui_download

    binary = "/missing/installer" if stop == "launch-failed" else sys.executable
    monkeypatch.setattr(
        gui_download,
        "install_tools_command",
        lambda *a, **kw: (
            [binary, "-c", "import time; time.sleep(30)"],
            dict(os.environ),
        ),
    )
    job = gui_download.ToolInstall(timeout_ms=50 if stop == "timed-out" else 30000)
    results = []
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    job.finished.connect(lambda outcome, code: results.append(outcome))
    job.finished.connect(loop.quit)
    deadline.start(5000)
    job.start()
    if stop == "shut-down":
        job.shutdown()
    if not results:
        loop.exec()
    deadline.stop()
    job.shutdown()
    assert results == [stop]
    assert job.process.state() == QProcess.ProcessState.NotRunning
    assert not job.running and not job.timer.isActive()


def test_toolchain_probe_passes_only_the_verdict_line():
    """#909: the proof child prints exactly one sentinel line — torch's
    import chatter never becomes a phase, and the window's verdict parser
    only ever sees the sentinel."""
    import json

    from type_as_you_speak import toolchain
    from type_as_you_speak.gui_download import ToolchainProbe

    line = f"{toolchain.PROBE_FLAG} {json.dumps({'category': toolchain.CAT_OK})}"
    assert ToolchainProbe.parse_phase(line) == line
    assert ToolchainProbe.parse_phase(f"  {line}  ") == line
    assert ToolchainProbe.parse_phase("some torch chatter") == ""
    assert ToolchainProbe.parse_phase("") == ""


def test_toolchain_probe_outcomes_are_proved_or_not():
    # A non-zero exit is never a pass: the window reads "no verdict" and
    # keeps the ✓ unearned (#909).
    from type_as_you_speak.gui_download import ToolchainProbe

    assert ToolchainProbe.outcome(0) == "proved"
    assert ToolchainProbe.outcome(1) == "probe-failed"
    assert ToolchainProbe.outcome(-1) == "probe-failed"


def test_toolchain_probe_launches_the_proof_child_once(application, monkeypatch):
    """#909: the probe job is a setup child — one launch carrying the
    proof command and its private environment, and a second start while
    running is ignored (the window's refresh loop calls start freely)."""
    from type_as_you_speak import toolchain
    from type_as_you_speak.gui_download import ToolchainProbe

    launched = []

    def fake_launch(job, command, environment):
        launched.append((command, environment))
        job.running = True

    monkeypatch.setattr(ToolchainProbe, "_launch", fake_launch)
    job = ToolchainProbe()
    job.start("cuda")
    assert launched[0][0] == toolchain.probe_command("cuda")[0]
    # A second start while running is ignored — no double proof.
    job.start("cuda")
    assert len(launched) == 1
