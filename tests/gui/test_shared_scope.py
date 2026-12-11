"""The live voice-level scope is ONE shared QML file (``waveform.qml``) used by
BOTH the panel applet popup and the monitor window, so the two scopes cannot
drift apart in look or behaviour.

Two physical copies ship to two different deploy targets (the KDE plasmoid and
the Python package), so they are kept byte-identical and this test enforces it.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPLET_SCOPE = ROOT / "applet" / "contents" / "ui" / "waveform.qml"
PACKAGE_SCOPE = ROOT / "src" / "type_as_you_speak" / "waveform.qml"


def test_both_scope_copies_exist():
    assert APPLET_SCOPE.is_file(), "applet scope QML is missing"
    assert PACKAGE_SCOPE.is_file(), "package scope QML is missing"


def test_applet_and_monitor_scope_are_byte_identical():
    assert APPLET_SCOPE.read_bytes() == PACKAGE_SCOPE.read_bytes(), (
        "the applet and the monitor must load the same scope file — update both "
        "copies together to keep the two renderers in lockstep"
    )


def test_the_scope_has_no_bright_edge_stroke():
    # The bright wave-edge outline ("the line on the edge") was removed: the
    # fill alone carries the trace. Guard against it creeping back into the
    # shared file. (The faint #2a3342 centre axis is deliberate and stays.)
    text = PACKAGE_SCOPE.read_text()
    assert "#bffbf5" not in text, "the bright wave-edge stroke is back"
