# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Qt-owned download child: no raw output, blocking reads or detached workers."""

import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from . import privacy

_DOWNLOAD_CODE = (
    "import sys; from type_as_you_speak.model_cache import download_command; "
    "raise SystemExit(download_command(sys.argv[1], force=sys.argv[2]=='1'))"
)
_QWEN_DOWNLOAD_CODE = (
    "import sys; from type_as_you_speak.qwen_asr import download_qwen; "
    "raise SystemExit(download_qwen(sys.argv[1], force=sys.argv[2]=='1'))"
)
OUTCOMES = {
    0: "ready",
    1: "download-failed",
    2: "disk-full",
    3: "unavailable",
    4: "validation-failed",
}


def download_process_command(
        model: str, force: bool = False, engine: str = "whisper") -> tuple[list[str], dict]:
    """The child command for a model download — engine-aware: whisper goes
    through model_cache, qwen through qwen_asr (both end in the same
    exit-code contract, so OUTCOMES below works for both)."""
    privacy.configure_environment()
    code = _QWEN_DOWNLOAD_CODE if engine == "qwen" else _DOWNLOAD_CODE
    return [
        sys.executable,
        "-c",
        code,
        model,
        "1" if force else "0",
    ], privacy.python_environment()


class ModelDownload(QObject):
    finished = Signal(str, int)

    def __init__(self, parent=None, *, engine: str = "whisper",
                 timeout_ms: int = 3600000):
        super().__init__(parent)
        self.engine = engine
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

    def start(self, model: str, *, force: bool = False) -> None:
        if self.running:
            return
        command, environment = download_process_command(model, force, self.engine)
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
