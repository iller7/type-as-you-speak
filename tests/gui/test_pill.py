"""The floating dictation pill (#452): phase, level, last committed line,
off-UI-thread actions, edge snap and position persistence."""

import subprocess
import threading

import pytest
from PySide6.QtWidgets import QApplication

from conftest import wait_until


@pytest.fixture
def pill(idle_status, monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    QApplication.instance() or QApplication([])
    from type_as_you_speak import pill as pill_module

    win = pill_module.PillWindow()
    win.show()
    yield win
    win.close()
    destroy_window(win)


def test_pill_starts_idle_and_disabled(pill):
    assert pill.grip.text() == "● Idle"
    assert not pill.stop_btn.isEnabled()
    assert not pill.cancel_btn.isEnabled()
    assert pill.level.value() == 0


def test_pill_shows_processing_phase_and_level(pill):
    pill._show_status({"running": True, "state": "processing", "level": 0.42})
    assert pill.grip.text() == "● Processing…"
    assert pill.level.value() == 42
    assert pill.stop_btn.isEnabled()
    assert pill.cancel_btn.isEnabled()
    assert pill.stop_btn.text() == "Stop"
    pill._show_status({"running": True, "state": "listening", "level": None})
    assert pill.grip.text() == "● Listening"


def test_pill_shows_the_ready_phase_before_speech(pill):
    # #649: model loaded and waiting — the pill says so before the user
    # talks, so "Preparing…" is never the last word on a slow first load.
    pill._show_status({"running": True, "state": "ready", "level": None})
    assert pill.grip.text() == "● Ready — speak now"
    assert pill.stop_btn.isEnabled()


def test_pill_action_runs_off_the_ui_thread(pill, monkeypatch):
    pill._show_status({"running": True, "state": "listening", "level": None})
    idents = []

    def fake_run(*args, **kwargs):
        idents.append(threading.get_ident())
        return subprocess.CompletedProcess(args, 0, "stopped\n")

    monkeypatch.setattr("type_as_you_speak.pill.subprocess.run", fake_run)
    pill.stop_btn.click()
    wait_until(lambda: not pill._action_in_flight)
    assert idents and idents[0] != threading.get_ident()


def test_pill_snaps_to_the_nearest_edge_and_persists(pill, monkeypatch, tmp_path):
    screen = QApplication.primaryScreen()
    area = screen.availableGeometry()
    pill.move(area.left() + 8, area.top() + 8)
    pill._snap_and_save()
    assert pill.pos().y() == area.top()
    assert pill.pos().x() == area.left() + 8
    from PySide6.QtCore import QSettings

    from type_as_you_speak.config import user_config_path

    s = QSettings(
        str(user_config_path().parent / "monitor.conf"), QSettings.Format.IniFormat
    )
    assert s.value("pill/edge") == "top"
    assert s.value("pill/offset", type=int) == 8


def test_pill_shows_the_last_committed_line(pill, monkeypatch, tmp_path):
    from type_as_you_speak import cli

    monkeypatch.setattr(cli, "_state_dir", lambda: tmp_path)
    (tmp_path / "transcript.json").write_text(
        '{"text": "first line\\nsecond line"}', encoding="utf-8"
    )
    pill._tick_text()
    assert pill.last_line.text() == "second line"
