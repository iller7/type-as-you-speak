import time

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication


def wait_until(predicate, timeout=5.0):
    """Pump the event loop until predicate() holds. Session actions now
    run on the QThreadPool (#582), so tests wait for their completion
    instead of assuming the click already did the work."""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the action to finish")
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture(autouse=True)
def _no_unguarded_modals(monkeypatch):
    """An unstubbed modal fails the test immediately instead of hanging it
    (#889): every QMessageBox path opens a nested event loop that nobody
    can close in the offscreen suite — save()'s catch-all turned a
    one-second failure into an unbounded, reportless timeout. Tests that
    deliberately drive a dialog stub the method before the dialog fires;
    their stub replaces this guard (autouse fixtures instantiate first)."""
    from PySide6.QtWidgets import QMessageBox

    for _name in ("critical", "warning", "information", "question"):

        def blocked(*args, _name=_name, **kwargs):
            title = args[1] if len(args) > 1 else kwargs.get("title", "")
            text = args[2] if len(args) > 2 else kwargs.get("text", "")
            raise AssertionError(
                f"unstubbed QMessageBox.{_name} in a headless GUI test "
                f"(#889): an unguarded modal blocks the offscreen suite "
                f"forever — stub the dialog or avoid the path.\n"
                f"title: {title!r}\ntext: {text!r}"
            )

        monkeypatch.setattr(QMessageBox, _name, blocked)


@pytest.fixture
def idle_status(monkeypatch, tmp_path):
    """Keep window tests deterministic and prevent real hardware probes."""
    # The History page (#409) reads its store from the data directory:
    # keep every window test off the developer's real ~/.local/share.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    from type_as_you_speak.gui_status import StatusReader
    from type_as_you_speak.gui_settings import SettingsWindow

    def refresh(self, *, force=False):
        # Emit on the event loop after construction, not synchronously
        # (#888): the real refresh hands off to a QThreadPool task and the
        # updated signal reaches the panel through a queued connection —
        # the owner window's lifecycle controller exists by then. A
        # synchronous emit here fired during StatusPanel.__init__, before
        # the controller existed, and PySide6 printed an AttributeError
        # traceback per window: the captured-stderr noise that dragged an
        # unrelated traceback into every failing GUI test. The context
        # object ties the timer to the reader — teardown deletes the
        # window directly (shiboken), and a pending timer dies with it,
        # so no stale emit can outlive the panel.
        QTimer.singleShot(0, self, lambda: self.updated.emit({"running": False}))

    monkeypatch.setattr(StatusReader, "refresh", refresh)
    monkeypatch.setattr(
        SettingsWindow, "_tays", lambda *args: pytest.fail("unexpected CLI call")
    )
    # The input-device picker (#431) enumerates capture sources through
    # pactl, in-process — never via the CLI above. A synthetic listing
    # keeps the picker deterministic and off the real audio server.
    from type_as_you_speak import devices

    monkeypatch.setattr(devices, "list_sources", lambda: ["SyntheticMic", "WebcamMic"])


@pytest.fixture
def history_env(idle_status, monkeypatch, tmp_path, destroy_window):
    """An offscreen QApplication plus the patches a real SettingsWindow
    needs at construction (no GPU probes, no modal dialogs, no tray
    process — the same contract as tests/gui/test_gui_save.py), with the
    data directory isolated so the History page never touches the real
    ~/.local/share. Shared by the history list and the history map
    (#678) — one fixture, one isolation contract."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    monkeypatch.delenv("DICTATE_TRANSCRIPT_HISTORY", raising=False)
    monkeypatch.delenv("DICTATE_HISTORY_RETENTION", raising=False)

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
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(gui.SettingsWindow, "_launch_tray", lambda self: None)

    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)
