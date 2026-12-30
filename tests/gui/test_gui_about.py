import pytest


@pytest.fixture
def window(idle_status, monkeypatch, tmp_path, destroy_window):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("DICTATE_STRICT_OFFLINE", raising=False)
    from PySide6.QtWidgets import QApplication

    from type_as_you_speak import gui

    from type_as_you_speak import gpus

    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        gpus, "probe_nvidia", lambda: gpus.GpuProbe(gpus.ProbeState.NONE)
    )
    monkeypatch.setattr(gpus, "probe_amd", lambda: gpus.GpuProbe(gpus.ProbeState.NONE))
    monkeypatch.setattr(gui.gui_system, "_gpu_count", lambda: 0)
    monkeypatch.setattr(gui.gui_system, "_model_available", lambda name: False)
    win = gui.SettingsWindow()
    yield win
    win._timer.stop()
    destroy_window(win)
    assert application is not None


def test_about_tab_lists_version_license_and_links(window):
    from PySide6.QtWidgets import QLabel, QTabWidget

    from type_as_you_speak import __version__

    tabs = window.findChildren(QTabWidget)
    assert len(tabs) == 1
    tw = tabs[0]
    assert tw.count() == 6
    assert tw.tabText(tw.count() - 1) == "About"

    texts = [lbl.text() for lbl in tw.widget(tw.count() - 1).findChildren(QLabel)]
    joined = "\n".join(texts)
    assert __version__ in joined
    assert "AGPL-3.0-only" in joined
    assert "github.com/iller7/type-as-you-speak" in joined
    assert "github.com/iller7/type-as-you-speak/issues" in joined
    # The donate link points at the maintainer's GitHub Sponsors profile,
    # the primary donation channel (issue #831). The profile went live
    # 2026-12-28, so github.com/sponsors/iller7 is no longer a dead end.
    assert "github.com/sponsors/iller7" in joined


def test_about_names_the_product_and_documents_the_cli(window):
    """Issue #224: the About tab's header is the window title's string -
    "Dictation" with the full project name and the version in parentheses,
    on one line - and the tab documents the `tays` command-line surface as a
    table, one row per command, so it reads as complete rather than sparse."""
    from PySide6.QtWidgets import QLabel, QTabWidget, QTableWidget

    from type_as_you_speak import __version__

    tabs = window.findChildren(QTabWidget)
    tw = tabs[0]
    page = tw.widget(tw.count() - 1)
    texts = [lbl.text() for lbl in page.findChildren(QLabel)]
    joined = "\n".join(texts)
    header = f"tays Dictation ({__version__})"
    assert header in joined, "the header is the window title's string"
    assert f"v{__version__}" not in joined, (
        "the version lives in the header, not on a line of its own"
    )
    assert "Command line" in joined

    tables = page.findChildren(QTableWidget)
    assert len(tables) == 1, "the CLI surface is exactly one table"
    table = tables[0]
    commands = {table.item(row, 0).text() for row in range(table.rowCount())}
    assert commands == {
        "tays start",
        "tays stop",
        "tays cancel",
        "tays toggle",
        "tays status",
        "tays logs",
        "tays setup",
        "tays download",
        "tays models",
        "tays use-checkout",
        "tays use-snapshot",
        "tays devices",
        "tays doctor",
        "tays debug",
        "tays bug-report",
        "tays gui",
        "tays monitor",
        "tays pill",
        "tays tray",
        "tays keybind",
        "tays uninstall",
    }, "every tays command has exactly one table row"
