# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Read local session state for Qt without waiting for hardware discovery."""

from queue import SimpleQueue
from threading import Thread
from time import monotonic

from PySide6.QtCore import QObject, QThreadPool, Signal, Slot

from . import status
from .config import load_config


class _Result(QObject):
    """Outlive a closed view until the worker finishes. Qt disconnects deleted receivers."""

    ready = Signal(object)


def _read(result: _Result) -> None:
    try:
        cfg = load_config()
        st, gpu = status._session_status(cfg)
        st["configured_device"] = cfg["device"]
        st["configured_offline"] = cfg["strict_offline"]
        snapshot = st, gpu
    except Exception:
        snapshot = None
    result.ready.emit(snapshot)


def _probe_hardware(kind: str, results: SimpleQueue) -> None:
    try:
        name = status._gpu_name() if kind == "gpu" else status._cpu_name()
    except Exception:
        name = None
    results.put(name)


class StatusReader(QObject):
    """One pending state read and one optional hardware probe per view."""

    updated = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._result = _Result()
        self._result.ready.connect(self._received)
        self._busy = self._again = False
        self._key = None
        self._probe = None
        self._results = SimpleQueue()
        self._label = None
        self._retry = 0.0

    def refresh(self, *, force: bool = False) -> None:
        if self._busy:
            self._again |= force
            return
        self._busy = True
        result = self._result
        QThreadPool.globalInstance().start(lambda: _read(result))

    @Slot(object)
    def _received(self, snapshot) -> None:
        self._busy = False
        if self._again:
            # A toggle finished after this request started. Only publish a fresh read.
            self._again = False
            self.refresh()
            return
        if snapshot is None:
            self.updated.emit(None)
            return
        st, gpu = snapshot
        kind = "gpu" if gpu else "cpu" if st["device"] in ("cpu", "auto") else None
        key = st["pid"], st["device"], kind
        if key != self._key:
            self._key = key
            self._results = SimpleQueue()
            self._label = None
            self._retry = 0.0
        probing = self._probe is not None and self._probe.is_alive()
        if not probing and not self._results.empty():
            self._label = self._results.get_nowait()
            self._retry = monotonic() + 60
        if kind and self._label:
            st[kind] = self._label
        elif kind and not probing and monotonic() >= self._retry:
            # Each session owns a different queue. Late results cannot label a new device.
            self._probe = Thread(
                target=_probe_hardware, args=(kind, self._results), daemon=True
            )
            self._probe.start()
        self.updated.emit(st)
