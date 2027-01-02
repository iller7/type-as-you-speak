from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer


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


@pytest.fixture(autouse=True)
def _clean_appearance_seam():
    """The appearance seam holds per-process state — the remembered
    platform reading and the active override (#1195). A test that forces a
    scheme and never lifts it must not leak into the next one: every gui
    test starts from a clean seam. The cached appearance and the portal
    probe are the machine's own facts, read once per process, and are not
    reset — a test that stubs the config read relies on the cache already
    holding its answer."""
    from type_as_you_speak import gui_wave

    gui_wave._platform_at_force = None
    gui_wave._forced_scheme = None
    gui_wave._last_forced_scheme = None
    gui_wave._portal_retry = 0
    yield


@pytest.fixture(autouse=True)
def _fake_toolchain_probe(monkeypatch):
    """#909: the install row's ✓ is earned by a proof child process, and
    the GUI suite never spawns the real one — a torch import inside a test
    is machine-dependent and slow. The controller's probe class is a fake
    that records the launch; with no scripted verdict the proof stays
    pending, and a scripted ``(category, fields)`` verdict is delivered
    synchronously on start — the real child prints one line, then exits.
    Tests request this fixture by name to script or inspect it."""
    import json

    from type_as_you_speak import gui_lifecycle, toolchain

    control = SimpleNamespace(started=[], verdict=None, instances=[])

    class _Signal:
        def __init__(self):
            self._slots = []

        def connect(self, fn):
            self._slots.append(fn)

        def emit(self, *args):
            for fn in list(self._slots):
                fn(*args)

    class FakeProbe:
        running = False

        def __init__(self, parent=None):
            self.finished = _Signal()
            self.phase = _Signal()
            control.instances.append(self)

        def start(self, device):
            control.started.append(device)
            self.running = True
            if control.verdict is not None:
                category, fields = control.verdict
                verdict = {
                    "category": category,
                    "missing": [],
                    "cpu_build": None,
                    "cuda_visible": None,
                    "cuda_executable": None,
                }
                verdict.update(fields)
                self.phase.emit(f"{toolchain.PROBE_FLAG} {json.dumps(verdict)}")
                self.finished.emit("proved", 0)
                self.running = False

        def deleteLater(self):
            pass

        def shutdown(self):
            self.running = False

    monkeypatch.setattr(gui_lifecycle, "ToolchainProbe", FakeProbe)
    return control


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

    from type_as_you_speak import gpus, gui, status

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    # #1068: the CPU option names the detected processor and wears its
    # vendor's mark — stubbed so the pins read the same on an Intel and
    # an AMD runner.
    monkeypatch.setattr(status, "_cpu_name", lambda: "Test CPU 9000")
    monkeypatch.setattr(status, "_cpu_vendor", lambda: "amd")
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_granite_available", lambda name: False)
    monkeypatch.setattr(gui.gui_system, "_parakeet_available", lambda name: False)
    # The first-run signal's world matches the cache stubs above: nothing
    # cached, so the journey's step-one language is the teaching one
    # (#1083 QA walk) — pins that need the other half override it.
    monkeypatch.setattr(gui.gui_system, "_any_model_cached", lambda: False)
    monkeypatch.setattr(gui.QMessageBox, "critical", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(gui.QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(gui.SettingsWindow, "_launch_tray", lambda self: None)

    window = gui.SettingsWindow()
    window._timer.stop()
    yield window
    destroy_window(window)
