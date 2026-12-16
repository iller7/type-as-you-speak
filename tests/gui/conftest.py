import pytest


@pytest.fixture
def idle_status(monkeypatch):
    """Keep window tests deterministic and prevent real hardware probes."""
    from type_as_you_speak.gui_status import StatusReader
    from type_as_you_speak.gui_settings import SettingsWindow

    def refresh(self, *, force=False):
        self.updated.emit({"running": False})

    monkeypatch.setattr(StatusReader, "refresh", refresh)
    monkeypatch.setattr(
        SettingsWindow, "_tays", lambda *args: pytest.fail("unexpected CLI call")
    )
