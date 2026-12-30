"""The Qt application identity (#955): every Qt surface sets the same
application name and desktop-file name before its first window exists, so
the desktop portal is offered a resolvable app ID instead of an empty
string. Before this, every tray launch logged
``qt.qpa.services: ... Could not register app ID: App info not found for
''`` — the app never set an identity anywhere.

The wiring pin per surface is the acceptance contract itself: the identity
is installed before the first window object is created. The three windowed
surfaces are driven with their window constructor raising a sentinel, so
the run stops exactly at the first window — everything before it (app
creation, identity) has already happened, and ``app.exec()`` is never
reached. The tray surface has a cheap full run: its headless path returns
before any window under the offscreen platform. Synthetic stubs only; no
user data, no logs involved."""

import pytest


def test_install_app_identity_sets_both_names():
    from type_as_you_speak import autostart, gui_wave

    calls = []

    class StubApp:
        def setApplicationName(self, name):
            calls.append(("name", name))

        def setDesktopFileName(self, name):
            calls.append(("desktop", name))

    gui_wave.install_app_identity(StubApp())
    # One identity, owned by the module that installs the desktop entry:
    # both names come from APP_ENTRY_ID, never a second copy.
    assert calls == [
        ("name", autostart.APP_ENTRY_ID),
        ("desktop", autostart.APP_ENTRY_ID),
    ]
    assert autostart.APP_ENTRY_ID == "type-as-you-speak"


def test_tray_main_installs_the_identity_before_any_window(monkeypatch):
    """Under the offscreen platform tray.main() returns 1 at its headless
    check, before any window exists — a full, cheap run of the entry
    point: app created, identity installed, headless notice printed."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import tray

    app = QApplication.instance() or QApplication([])
    assert tray.main() == 1
    assert app.applicationName() == "type-as-you-speak"
    assert app.desktopFileName() == "type-as-you-speak"


class _WindowBuilt(Exception):
    """The sentinel the windowed surfaces' constructor raises, so the
    test stops exactly at the first window object."""


def _raiser(*_args, **_kwargs):
    raise _WindowBuilt


@pytest.mark.parametrize(
    "module_name, window_attr",
    [
        ("monitor", "MonitorWindow"),
        ("pill", "PillWindow"),
        ("gui_settings", "SettingsWindow"),
    ],
)
def test_surface_installs_identity_before_its_first_window(
    monkeypatch, module_name, window_attr
):
    """The identity install runs before the window constructor — pinned
    by letting the constructor raise: the spy sees the app, the name is
    on it, and the sentinel proves no window was ever built."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    import importlib

    module = importlib.import_module(f"type_as_you_speak.{module_name}")
    gui_wave = importlib.import_module("type_as_you_speak.gui_wave")

    real_install = gui_wave.install_app_identity
    seen = []

    def spy(app):
        seen.append(app)
        real_install(app)

    monkeypatch.setattr(gui_wave, "install_app_identity", spy)
    monkeypatch.setattr(module, window_attr, _raiser)

    with pytest.raises(_WindowBuilt):
        module.main()

    assert len(seen) == 1
    assert seen[0].applicationName() == "type-as-you-speak"
    assert seen[0].desktopFileName() == "type-as-you-speak"
