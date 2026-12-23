import pytest


@pytest.fixture
def idle_status(monkeypatch, tmp_path):
    """Keep window tests deterministic and prevent real hardware probes."""
    # The History page (#409) reads its store from the data directory:
    # keep every window test off the developer's real ~/.local/share.
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    from type_as_you_speak.gui_status import StatusReader
    from type_as_you_speak.gui_settings import SettingsWindow

    def refresh(self, *, force=False):
        self.updated.emit({"running": False})

    monkeypatch.setattr(StatusReader, "refresh", refresh)
    monkeypatch.setattr(
        SettingsWindow, "_tays", lambda *args: pytest.fail("unexpected CLI call")
    )
    # The input-device picker (#431) enumerates capture sources through
    # pactl, in-process — never via the CLI above. A synthetic listing
    # keeps the picker deterministic and off the real audio server.
    from type_as_you_speak import devices

    monkeypatch.setattr(devices, "list_sources", lambda: ["SyntheticMic", "WebcamMic"])
