import threading
import time

import pytest
from PySide6.QtWidgets import QApplication

from type_as_you_speak import gui_status, status


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def until(app, condition):
    end = time.monotonic() + 3
    while not condition():
        assert time.monotonic() < end
        app.processEvents()
        time.sleep(0.002)


def test_gpu_timeout_does_not_delay_stop_or_leak_a_label(app, monkeypatch):
    session = {"pid": 42}
    started, release = threading.Event(), threading.Event()
    probes, seen = [], []

    def gpu():
        probes.append(threading.get_ident())
        started.set()
        assert release.wait(5)
        return "Old GPU"

    monkeypatch.setattr(
        status.system, "_is_running", lambda: (bool(session["pid"]), session["pid"])
    )
    monkeypatch.setattr(
        status, "_read_live_state", lambda pid: {"device": "cuda", "state": "listening"}
    )
    monkeypatch.setattr(status, "_gpu_name", gpu)
    monkeypatch.setattr(status, "_cpu_name", lambda: "New CPU")
    reader = gui_status.StatusReader()
    reader.updated.connect(seen.append)
    try:
        reader.refresh()
        until(app, lambda: seen and started.is_set())
        assert seen[-1]["state"] == "listening" and "gpu" not in seen[-1]
        reader.refresh()
        until(app, lambda: len(seen) == 2)
        assert len(probes) == 1 and probes[0] != threading.get_ident()
        session["pid"] = None
        reader.refresh()
        until(app, lambda: len(seen) == 3)
        assert seen[-1]["state"] == "stopped"
    finally:
        release.set()
    until(app, lambda: reader._probe is None or not reader._probe.is_alive())
    for n in range(4, 7):
        reader.refresh()
        until(app, lambda: len(seen) == n)
        assert "gpu" not in seen[-1]
        until(app, lambda: reader._probe is None or not reader._probe.is_alive())
    assert seen[-1]["cpu"] == "New CPU"


def test_coalesce_reads_and_discard_pre_toggle_state(app, monkeypatch):
    started, release = threading.Event(), threading.Event()
    calls, seen = [], []

    def running():
        calls.append(threading.get_ident())
        if len(calls) == 1:
            started.set()
            assert release.wait(5)
            return False, None
        return True, 123

    monkeypatch.setattr(status.system, "_is_running", running)
    monkeypatch.setattr(status, "_cpu_name", lambda: None)
    reader = gui_status.StatusReader()
    reader.updated.connect(seen.append)
    try:
        reader.refresh()
        until(app, started.is_set)
        for _ in range(20):
            reader.refresh()
        reader.refresh(force=True)
        assert len(calls) == 1 and calls[0] != threading.get_ident()
    finally:
        release.set()
    until(app, lambda: seen)
    assert len(calls) == 2 and [s["pid"] for s in seen] == [123]


@pytest.mark.parametrize("label", [None, "Synthetic GPU"])
def test_idle_and_running_hardware_cache(app, monkeypatch, label):
    pid, device = None, "cuda"
    calls, seen = [], []
    monkeypatch.setattr(status.system, "_is_running", lambda: (bool(pid), pid))
    monkeypatch.setattr(status, "_read_live_state", lambda _: {"device": device})
    monkeypatch.setattr(status, "_gpu_name", lambda: calls.append("gpu") or label)
    monkeypatch.setattr(
        status, "_cpu_name", lambda: calls.append("cpu") or "Synthetic CPU"
    )
    reader = gui_status.StatusReader()
    reader.updated.connect(seen.append)

    def poll():
        seen.clear()
        reader.refresh()
        until(
            app,
            lambda: seen and (reader._probe is None or not reader._probe.is_alive()),
        )
        return seen[0]

    for _ in range(5):
        st = poll()
    assert st["cpu"] == "Synthetic CPU" and calls == ["cpu"]
    pid = 42
    for _ in range(5):
        st = poll()
    assert st.get("gpu") == label and "cpu" not in st
    assert calls == ["cpu", "gpu"]
    pid = 43
    assert "gpu" not in poll()
    device = "cpu"
    assert "gpu" not in poll()
    assert poll()["cpu"] == "Synthetic CPU"
    assert calls == ["cpu", "gpu", "gpu", "cpu"]


def test_failure_is_recoverable(app, monkeypatch):
    seen = []

    def broken():
        raise OSError("synthetic")

    reader = gui_status.StatusReader()
    reader.updated.connect(seen.append)
    monkeypatch.setattr(status.system, "_is_running", broken)
    reader.refresh()
    until(app, lambda: seen)
    assert seen == [None]
    monkeypatch.setattr(status.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(status, "_cpu_name", lambda: "Synthetic CPU")
    reader.refresh()
    until(app, lambda: len(seen) == 2)
    assert seen[-1]["state"] == "stopped"


def test_close_during_read_discards_result(app, monkeypatch, destroy_window):
    from PySide6.QtCore import QThreadPool

    started, release = threading.Event(), threading.Event()

    def running():
        started.set()
        assert release.wait(5)
        return False, None

    seen = []
    monkeypatch.setattr(status.system, "_is_running", running)
    reader = gui_status.StatusReader()
    reader.updated.connect(seen.append)
    try:
        reader.refresh()
        until(app, started.is_set)
        destroy_window(reader)
    finally:
        release.set()
    assert QThreadPool.globalInstance().waitForDone(3000)
    app.processEvents()
    assert not seen


def test_close_during_session_action_leaks_no_worker_exception(
    app, monkeypatch, destroy_window, capfd
):
    # #1105: the session-action carrier must outlive the closed window.
    # Parented, it is deleted with it and the queued result then emits on
    # a deleted source — the uncaught pool-task exception in the logs.
    from PySide6.QtCore import QThreadPool

    started, release = threading.Event(), threading.Event()

    class Owner:
        def tays(self, kind):
            started.set()
            assert release.wait(5)
            return None

    panel = gui_status.StatusPanel(Owner())
    panel._timer.stop()
    try:
        panel._run_session_action("toggle")
        until(app, started.is_set)
        destroy_window(panel)
    finally:
        release.set()
    assert QThreadPool.globalInstance().waitForDone(3000)
    app.processEvents()
    assert "Signal source has been deleted" not in capfd.readouterr().err
