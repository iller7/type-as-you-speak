# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Qt-owned download children: no blocking reads or detached workers.
Their output is piped and drained non-blocking — the phase lines are the
honest progress signal (walk feedback, issue #274 step 5)."""

import glob
import importlib.util
import os
import re
import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from . import __version__, privacy, toolchain
from .model_cache import DOWNLOAD_ERRORS, PREFETCHED, TOOLS_FAILED, VALIDATED_MESSAGE

# The engine-aware download child (issue #274 step 5): the engine name and
# the model cross via argv — the child re-reads config.toml from disk at
# import, so it never sees unsaved window state. Exit codes are the shared
# contract (engines.download -> the per-engine twins).
_DOWNLOAD_CODE = (
    "import sys; from type_as_you_speak import engines; "
    "raise SystemExit(engines.download(sys.argv[1], sys.argv[2], "
    "force=sys.argv[3]=='1'))"
)
OUTCOMES = {
    0: "ready",
    PREFETCHED: "prefetched",
    TOOLS_FAILED: "tools-failed",
    1: "download-failed",
    2: "disk-full",
    3: "unavailable",
    4: "validation-failed",
}


def download_process_command(
    engine: str, model: str, force: bool = False
) -> tuple[list[str], dict]:
    privacy.configure_environment()
    return [
        sys.executable,
        "-c",
        _DOWNLOAD_CODE,
        engine,
        model,
        "1" if force else "0",
    ], privacy.python_environment()


def _drain(chunks: list[bytes], buf: str, parser):
    """Decode drained bytes, split on complete segments and parse each.
    Segments end on \\n OR \\r: the hub's bars overwrite one line with \\r,
    so a bar segment is a phase update, not noise. The incomplete tail
    stays buffered; the buffer is capped so a stream that never ends
    cannot grow without bound. Returns (phases, new buffer)."""
    text = buf
    for chunk in chunks:
        text += chunk.decode("utf-8", "replace")
    if len(text) > 65536:  # pathological: no terminator for KBs
        text = text[-4096:]
    segments = re.split(r"[\r\n]", text)
    buf = segments.pop()  # the incomplete tail stays buffered
    phases = []
    for segment in segments:
        phase = parser(segment)
        if phase:
            phases.append(phase)
    return phases, buf


# The hub's file-count bar is the only percentage verifiable in piped,
# non-TTY output (probe 2026-12-15, hub 2.4.0): "Fetching 14 files:
# 43%|…| 6/14 [00:12<00:16, …]" — one line overwritten with \r. It counts
# FILES, not bytes (the 946 MB model is one tick of 14), so the window
# keeps its bar indeterminate and shows these as text; hub 2.4.0's code
# carries a byte-level bar for the XET path, but the probe never saw it.
# Re-probed 2026-12-15 on a 2.4 GB download: the count bar ticks only on
# file COMPLETION (0/6, 1/6, then silence for minutes), which is why the
# download child also prints its own cache-growth heartbeat
# (model_cache.download_progress) — shown below.
_BAR_SEGMENT = re.compile(
    r"^(?P<desc>Fetching [0-9]+ files?):\s*(?P<pct>[0-9]{1,3})%.*?\|\s*(?P<i>[0-9]+)/(?P<n>[0-9]+)"
)
_HEARTBEAT = re.compile(
    r"^Downloaded [0-9.]+ (?:KB|MB|GB) — [0-9]{1,3}:[0-9]{2} elapsed$"
)
_DIAGNOSTIC = re.compile(
    r"Cause: [A-Za-z_][A-Za-z0-9_]*|Missing dependency: (?:torch|torchaudio|transformers) \(ImportError\)"
)


def download_phase(segment: str) -> str:
    """Show file counts, download heartbeats and application diagnostics
    without echoing arbitrary child output."""
    text = segment.strip()
    match = _BAR_SEGMENT.match(text)
    if match:
        return f"{match['desc']} — {match['i']}/{match['n']} ({match['pct']}%)"
    if _HEARTBEAT.match(text):
        return text
    if (
        text == VALIDATED_MESSAGE
        or text in DOWNLOAD_ERRORS.values()
        or _DIAGNOSTIC.fullmatch(text)
    ):
        return text
    return ""


class _SetupProcess(QObject):
    """Own one Settings child and its deadline. The first stop reason wins until the next launch."""

    finished = Signal(str, int)
    phase = Signal(str)
    read_stderr = False
    shutdown_reason = "shut-down"

    def __init__(self, parent=None, *, timeout_ms: int = 3600000):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read_output)
        if self.read_stderr:
            self.process.readyReadStandardError.connect(self._read_output)
        else:
            self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.started.connect(self._started)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(timeout_ms)
        self.timer.timeout.connect(self._timeout)
        self.running = False
        self._stop_reason = None
        self._stdout = self._stderr = ""

    def _launch(self, command, environment):
        qt_environment = QProcessEnvironment()
        for key, value in environment.items():
            qt_environment.insert(key, value)
        self.process.setProcessEnvironment(qt_environment)
        self._stdout = self._stderr = ""
        self._stop_reason = None
        self.running = True
        self.timer.start()
        self.process.start(command[0], command[1:])

    def _read_output(self):
        self._stdout = self._read_channel(
            self.process.readAllStandardOutput(), self._stdout
        )
        if self.read_stderr:
            self._stderr = self._read_channel(
                self.process.readAllStandardError(), self._stderr
            )

    def _read_channel(self, chunk, tail):
        phases, tail = _drain([bytes(chunk)], tail, self.parse_phase)
        for phase in phases:
            self.phase.emit(phase)
        return tail

    def _started(self):
        if self._stop_reason:
            self.process.kill()

    def _finish(self, outcome, code):
        if not self.running:
            return
        self.running = False
        self.timer.stop()
        self._stdout = self._stderr = ""
        self.finished.emit(self._stop_reason or outcome, code)

    def _finished(self, code, status):
        crashed = status == QProcess.ExitStatus.CrashExit
        self._finish("crashed" if crashed else self.outcome(code), code)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finish("launch-failed", -1)

    def _stop(self, reason):
        if self.running and not self._stop_reason:
            self._stop_reason = reason
            self.timer.stop()
            self.process.kill()

    def _timeout(self):
        self._stop("timed-out")

    def shutdown(self):
        self._stop(self.shutdown_reason)
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.waitForFinished(1000)


class ModelDownload(_SetupProcess):
    """The Hub reports progress on stderr. Parse each channel separately."""

    read_stderr = True
    shutdown_reason = "cancelled"
    parse_phase = staticmethod(download_phase)

    @staticmethod
    def outcome(code):
        return OUTCOMES.get(code, "download-failed")

    def start(self, engine: str, model: str, *, force: bool = False) -> None:
        if not self.running:
            self._launch(*download_process_command(engine, model, force))

    def cancel(self):
        self._stop("cancelled")


# The cleanup model's download child (#455, GUI #480): the same shared
# exit-code contract and the same private environment as the engine path,
# but the cleanup model is not an engine - the child calls
# cleanup_model.download_command directly (benchmark probe, then the
# hosted artifact or the local conversion, then verify - #481). The force
# flag crosses via argv; the child re-reads config.toml from disk at
# import, so it never sees unsaved window state.
_CLEANUP_DOWNLOAD_CODE = (
    "import sys; from type_as_you_speak import cleanup_model; "
    "raise SystemExit(cleanup_model.download_command(force=sys.argv[1]=='1'))"
)


def cleanup_download_process_command(force: bool = False) -> tuple[list[str], dict]:
    privacy.configure_environment()
    return [
        sys.executable,
        "-c",
        _CLEANUP_DOWNLOAD_CODE,
        "1" if force else "0",
    ], privacy.python_environment()


class CleanupModelDownload(_SetupProcess):
    """The Hub reports progress on stderr. Parse each channel separately."""

    read_stderr = True
    shutdown_reason = "cancelled"
    parse_phase = staticmethod(download_phase)

    @staticmethod
    def outcome(code):
        return OUTCOMES.get(code, "download-failed")

    def start(self, *, force: bool = False) -> None:
        if not self.running:
            self._launch(*cleanup_download_process_command(force))

    def cancel(self):
        self._stop("cancelled")


# Resolve the extra against the running release, including in an unseeded source venv.
# The venv path installs the [granite] extra: [parakeet] (#288) and
# [cohere] (#690) are the identical package set, so one spec serves all
# three torch-chain engines.
_GRANITE_SPEC = f"tays[granite]=={__version__}"

# Which wheels the install takes (measured 2026-12-15): the default PyPI
# torch wheel carries the CUDA chain (≈5.5 GB into the venv — nvidia libs
# 4.1 GB + triton 1.0 GB), while PyTorch's CPU index carries the same
# version ranges without any of it (≈1.3 GB, zero GPU packages — pip
# dry-run and real install verified; uv's --torch-backend auto does the
# same detection natively).
_CPU_INDEX_ARGS = ("--extra-index-url", "https://download.pytorch.org/whl/cpu")
_PCI_DEVICES = "/sys/bus/pci/devices"
_NVIDIA_VENDOR = "0x10de"


def _nvidia_card_absent() -> bool:
    """True when PCI enumeration ran and found no NVIDIA device. The scan
    is plain sysfs file reads — no lspci/nvidia-smi dependency, and
    driver-less (a machine whose driver is broken still enumerates, and
    the CUDA wheel is the right pick there too). Uncertain cases (no
    sysfs, read errors) read False: the GPU-capable command is the safe
    default — a missed GPU would strand the machine on CPU wheels until
    a reinstall, while a false GPU only costs disk."""
    if not os.path.isdir(_PCI_DEVICES):
        return False
    try:
        for path in glob.glob(os.path.join(_PCI_DEVICES, "*", "vendor")):
            with open(path, encoding="ascii") as handle:
                if handle.read().strip() == _NVIDIA_VENDOR:
                    return False
    except OSError:
        return False
    return True


def _takes_cpu_index(device: str) -> bool:
    """True when the install takes PyTorch's CPU index. The device
    choice decides where it can: 'cpu' always takes the CPU wheels,
    'cuda' always the GPU-capable ones — explicit intent wins. 'auto'
    and 'rocm' (the torch-chain engines have no ROCm torch path) fall
    back to PCI detection."""
    if device == "cpu":
        return True
    if device == "cuda":
        return False
    return _nvidia_card_absent()


class UvUnavailable(RuntimeError):
    """The route needs uv but it cannot be resolved (#994). The window
    turns this into a guided step with the exact install command — the
    button must never dead-end on a missing uv, and must never build a
    command the child cannot launch."""


def install_tools_command(
    device: str = "auto", *, force_torch: bool = False
) -> tuple[list[str], dict]:
    """Use a private target with distro Python and the app's own environment in a venv."""
    from .model_cache import native_tools_dir, resolve_uv

    privacy.configure_environment()
    target = native_tools_dir()
    use_uv = target is not None or importlib.util.find_spec("pip") is None
    if use_uv:
        # #994: resolve beyond PATH (a desktop launcher misses ~/.local/bin)
        # — and when uv is genuinely absent, say so instead of building a
        # command that fails at launch with a bare "uv" refusal.
        uv_path = resolve_uv()
        if uv_path is None:
            raise UvUnavailable
        command = [
            uv_path,
            "pip",
            "install",
            "--no-config",
            "--python",
            sys.executable,
            "--only-binary",
            ":all:",
        ]
    else:
        command = [sys.executable, "-m", "pip", "install"]
    if target is not None:
        # A fresh --target cannot resolve the installed app's extra. Tests check these against pyproject.
        command += [
            "--target",
            str(target),
            "transformers[torch]>=5.27,<6",
            "torch>=2.15,<3",
            "torchaudio>=2.11.1,<3",
        ]
        if force_torch:
            command += [
                "--reinstall-package",
                "torch",
                "--reinstall-package",
                "torchaudio",
            ]
        elif _takes_cpu_index(device):
            command += ["--torch-backend", "cpu"]
    elif force_torch:
        # A plain install would leave the already-satisfied CPU build in place.
        command += ["--reinstall-package", "torch"] if use_uv else ["--force-reinstall"]
        command.append("torch>=2.15,<3")
    else:
        command.append(_GRANITE_SPEC)
        if _takes_cpu_index(device):
            command += ["--torch-backend", "cpu"] if use_uv else list(_CPU_INDEX_ARGS)
    return command, privacy.python_environment()


# pip's phase lines (verified 2026-12-15 against piped, non-TTY stdout):
# stable plain lines naming the package and its size. There is no
# percentage in them — pip's % bar is TTY-rendered terminal control — so
# the window shows these as the status line and keeps the bar
# indeterminate rather than faking progress.
_PIP_PROGRESS = re.compile(
    r"Collecting [A-Za-z0-9_.-]+(?:\[[A-Za-z0-9_,.-]+\])?"
    r"|(?:Downloading|Using cached) [A-Za-z0-9_.+-]+\.(?:whl|tar\.gz|zip)(?: \([0-9.]+ [kMGT]?B\))?"
)


def phase_of_line(line: str) -> str:
    """The progress phase a pip stdout line names ("" when it names
    none). The install phase collapses to one phrase: its package list
    runs to hundreds of names."""
    text = line.strip()
    if text.startswith("Installing collected packages"):
        return "Installing collected packages…"
    if ".whl.metadata" in text:
        return ""  # cache bookkeeping, not a phase
    if _PIP_PROGRESS.fullmatch(text):
        return text
    return ""


class ToolInstall(_SetupProcess):
    """Show recognised installer stdout phases and discard stderr."""

    parse_phase = staticmethod(phase_of_line)

    def __init__(self, parent=None, *, timeout_ms: int = 3600000):
        super().__init__(parent, timeout_ms=timeout_ms)
        self.command: list[str] = []

    @staticmethod
    def outcome(code):
        return "installed" if code == 0 else "install-failed"

    def start(self, device: str = "auto", *, force_torch: bool = False) -> None:
        if not self.running:
            try:
                self.command, environment = install_tools_command(
                    device, force_torch=force_torch
                )
            except UvUnavailable:
                # #994: no dead-end — route the window to its guided step
                # (the exact install command), through the same finished
                # signal a real run uses.
                self.finished.emit("uv-missing", -1)
                return
            self._launch(self.command, environment)


class ToolchainProbe(_SetupProcess):
    """The #909 proof child: one verdict line on stdout, no phase lines —
    the window keeps the verdict and earns the install row's ✓ with it.
    Anything but a well-formed verdict line (crash, kill, timeout, launch
    failure) resolves to "no verdict", which the window reads as a proof
    that could not run — never as a pass."""

    def __init__(self, parent=None):
        super().__init__(parent, timeout_ms=toolchain.PROBE_TIMEOUT_S * 1000)

    @staticmethod
    def parse_phase(segment):
        text = segment.strip()
        return text if text.startswith(toolchain.PROBE_FLAG) else ""

    @staticmethod
    def outcome(code):
        return "proved" if code == 0 else "probe-failed"

    def start(self, device: str) -> None:
        if not self.running:
            self._launch(*toolchain.probe_command(device))
