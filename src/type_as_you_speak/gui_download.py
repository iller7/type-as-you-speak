# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Qt-owned download child: no raw output, blocking reads or detached workers."""

import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from . import privacy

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
    1: "download-failed",
    2: "disk-full",
    3: "unavailable",
    4: "validation-failed",
}


def download_process_command(engine: str, model: str,
                             force: bool = False) -> tuple[list[str], dict]:
    privacy.configure_environment()
    return [
        sys.executable,
        "-c",
        _DOWNLOAD_CODE,
        engine,
        model,
        "1" if force else "0",
    ], privacy.python_environment()


class ModelDownload(QObject):
    finished = Signal(str, int)

    def __init__(self, parent=None, *, timeout_ms: int = 3600000):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setStandardOutputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.process.started.connect(self._started)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(timeout_ms)
        self.timer.timeout.connect(self._timeout)
        self.running = False
        self._stop_reason = None

    def start(self, engine: str, model: str, *, force: bool = False) -> None:
        if self.running:
            return
        command, environment = download_process_command(engine, model, force)
        qt_environment = QProcessEnvironment()
        for key, value in environment.items():
            qt_environment.insert(key, value)
        self.process.setProcessEnvironment(qt_environment)
        self.running = True
        self._stop_reason = None
        self.timer.start()
        self.process.start(command[0], command[1:])

    def _started(self):
        if self._stop_reason:
            self.process.kill()

    def _finish(self, outcome, code):
        if not self.running:
            return
        self.running = False
        self.timer.stop()
        self.finished.emit(outcome, code)

    def _finished(self, code, status):
        outcome = self._stop_reason or (
            "crashed"
            if status == QProcess.ExitStatus.CrashExit
            else OUTCOMES.get(code, "download-failed")
        )
        self._finish(outcome, code)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(self._stop_reason or "launch-failed", -1)

    def cancel(self):
        if self.running:
            self._stop_reason = "cancelled"
            self.process.kill()

    def _timeout(self):
        if self.running:
            self._stop_reason = "timed-out"
            self.process.kill()

    def shutdown(self):
        self.cancel()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.waitForFinished(1000)


# The one-click install of the [granite] extra (issue #274 step 5): pip
# into the interpreter running the window — never sudo, never
# --break-system-packages. A machine whose pip refuses it (externally
# managed) surfaces the failure, and the window shows this exact command
# for the user to run where it is allowed. Verified 2026-12-15: pip
# installs the extra's dependencies even when the base package is already
# satisfied, so the one-liner works from a GUI that is itself running
# from an install of the package.
_GRANITE_SPEC = "type-as-you-speak[granite]"


def install_tools_command() -> tuple[list[str], dict]:
    privacy.configure_environment()
    return [sys.executable, "-m", "pip", "install", _GRANITE_SPEC], \
        privacy.python_environment()


class ToolInstall(QObject):
    """The pip child behind the settings window's Install-tools button:
    the Qt-owned pattern of ModelDownload — no raw output, no blocking
    reads, no detached worker. No cancel in v1: the button greys out
    while the child runs, and shutdown() (window close) kills it."""
    finished = Signal(str, int)

    def __init__(self, parent=None, *, timeout_ms: int = 3600000):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setStandardOutputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(timeout_ms)
        self.timer.timeout.connect(self._timeout)
        self.running = False
        self._stop_reason = None

    def start(self) -> None:
        if self.running:
            return
        command, environment = install_tools_command()
        qt_environment = QProcessEnvironment()
        for key, value in environment.items():
            qt_environment.insert(key, value)
        self.process.setProcessEnvironment(qt_environment)
        self.running = True
        self._stop_reason = None
        self.timer.start()
        self.process.start(command[0], command[1:])

    def _finish(self, outcome, code):
        if not self.running:
            return
        self.running = False
        self.timer.stop()
        self.finished.emit(outcome, code)

    def _finished(self, code, status):
        outcome = self._stop_reason or (
            "crashed"
            if status == QProcess.ExitStatus.CrashExit
            else "installed" if code == 0 else "install-failed"
        )
        self._finish(outcome, code)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(self._stop_reason or "launch-failed", -1)

    def _timeout(self):
        self._stop_reason = "timed-out"
        self.process.kill()

    def shutdown(self):
        self._stop_reason = self._stop_reason or "shut-down"
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)
