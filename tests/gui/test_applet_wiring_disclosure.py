"""Static gates for the KDE applet's install-path and source-first wiring
disclosure (issue #469).

Like the polling gates in tests/gui/test_applet_status_polling.py, CI has no
headless Plasma job — the live session is where behaviour gets verified — so
these pin the cheap static contract: the applet reads the disclosure fields
the status JSON now carries (``install_path``, ``wired_checkout``,
``wiring_mismatch``) and shows them beside the version corner, so a wiring
pointing at another checkout is visible before a session misbehaves.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPLET_MAIN = (
    ROOT
    / "src"
    / "type_as_you_speak"
    / "data"
    / "applet"
    / "contents"
    / "ui"
    / "main.qml"
)


def _main_qml() -> str:
    return APPLET_MAIN.read_text(encoding="utf-8")


def test_applet_reads_the_disclosure_fields():
    text = _main_qml()
    for field in ("install_path", "wired_checkout", "wiring_mismatch"):
        assert re.search(rf'st\["{field}"\]', text), (
            f'the applet must read st["{field}"] from the status JSON'
        )


def test_applet_shows_the_wiring_beside_the_version():
    """The corner that shows the version (#416) also shows the install path
    when a source-first wiring is active, and turns negative when the wiring
    disagrees with the running install — the drift made visible."""
    text = _main_qml()
    assert re.search(r"source-first", text), "the applet must name the wired checkout"
    assert re.search(r"negativeTextColor", text), (
        "a wiring mismatch must be visually distinct, not silent"
    )
