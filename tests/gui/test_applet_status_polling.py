"""Static gates for the KDE Plasma applet's adaptive status polling (#440).

Like the GNOME extension gates (tests/gnome/test_extension_assets.py), CI
deliberately has no headless Plasma job — the live session is where
behaviour gets verified — so these pin the cheap static contract: the poll
timer follows an adaptive interval (fast while a session runs, backed off
while stopped), the applet refreshes immediately after an action it issued
itself, and loading does not wait for the first (possibly backed-off) tick.
The ``tays status --json`` contract itself is unchanged: the applet keeps
consuming the same snapshot, only the poll cadence adapts.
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


def test_applet_status_polling_is_adaptive():
    """Fast (2 s) while a session runs, backed off (15 s) while stopped:
    the poll timer's interval must follow ``root.running``, so the idle
    majority of wall-clock time no longer spawns a status process every
    two seconds."""
    text = _main_qml()
    assert re.search(r"interval:\s*root\.statusInterval", text), (
        "the poll timer must take its interval from the adaptive property"
    )
    assert re.search(r"readonly property int statusIntervalFastMs:\s*2000", text)
    assert re.search(r"readonly property int statusIntervalSlowMs:\s*15000", text)
    assert re.search(
        r"readonly property int statusInterval:\s*"
        r"root\.running\s*\?\s*root\.statusIntervalFastMs\s*:\s*"
        r"root\.statusIntervalSlowMs",
        text,
    ), "the poll interval must follow the running state"


def test_applet_refreshes_status_immediately_after_an_action():
    """The back-off interval must not delay the feedback of an action the
    applet itself issued (#440): the one-shot action path (toggle/cancel/
    monitor/settings) refreshes the status right after clearing ``busy``,
    so the panel's own Start/Stop is reflected at once, not up to the
    back-off later."""
    text = _main_qml()
    pattern = re.compile(
        r"root\.busy = false;\s*\n"  # the action path clears busy ...
        r"(?:\s*//[^\n]*\n)*"  # (comments allowed in between)
        r"\s*root\.pollStatus\(\);",  # ... then refreshes immediately
    )
    assert pattern.search(text), (
        "the applet must refresh the status immediately after its own action"
    )


def test_applet_primes_status_on_load():
    """The back-off interval must not delay the first state after the
    applet loads (#440): Component.onCompleted polls once immediately,
    instead of waiting for the first (possibly backed-off) timer tick —
    e.g. after a plasmashell restart during a live session."""
    text = _main_qml()
    pattern = re.compile(
        r"Component\.onCompleted:\s*\{.*?root\.pollStatus\(\);",
        re.DOTALL,
    )
    assert pattern.search(text), "the applet must prime the status immediately on load"


def test_applet_resolves_the_launcher_stable_first():
    """#577: the panel must launch the same install the dictation key and
    autostart entry name — stable ~/.local/bin/tays first, then the
    managed snapshot's interpreter-adjacent python, then PATH. The old
    list carried the stable link twice (resolved home + $HOME literal)."""
    text = _main_qml()
    body = text[
        text.index("function candidateCommands()") : text.index(
            "function baseCommand()"
        )
    ]
    stable = body.index('home + "/.local/bin/tays"')
    snapshot = body.index(".local/share/type-as-you-speak/venv/bin/python")
    path = body.index('list.push("tays")')
    assert stable < snapshot < path, "stable link, snapshot python, PATH"
    pushes = [ln for ln in body.splitlines() if "list.push" in ln]
    assert sum("/.local/bin/tays" in ln for ln in pushes) == 2, (
        "one resolved-home entry and one $HOME fallback, never a duplicate"
    )
    assert sum('"$HOME/.local/bin/tays"' in ln for ln in pushes) == 1
