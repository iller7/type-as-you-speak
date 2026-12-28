"""The phase vocabulary has one owner and guarded mirrors (#797).

The state machine publishes its phases through the state protocol
(``state_files`` owns the contract); every surface that shows a phase
reads the owner's words or is pinned to the owner's key set. The JS/QML
desktop mirrors are separate runtimes — half-unavoidable — so they get
the palette-style drift guard (the QML colour defaults have one in
test_gui_card.py)."""

import ast
import re
from pathlib import Path

from type_as_you_speak import state_files

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src" / "type_as_you_speak"
EXTENSION_JS = SRC / "data/gnome-extension/extension.js"
APPLET_QML = SRC / "data/applet/contents/ui/main.qml"


def test_phase_labels_cover_the_owner_vocabulary():
    # The Monitor/pill words: one entry per vocabulary state, no more.
    from type_as_you_speak import gui_wave

    assert set(gui_wave.PHASE_LABELS) == set(state_files.PHASES)


def test_tray_short_words_cover_the_running_phases():
    # The tray reads the owner's compact family — not its own dict. The
    # running branch never shows "stopped" (the stopped line is separate).
    from type_as_you_speak import gui_wave

    assert set(gui_wave.PHASE_SHORT) == set(state_files.PHASES_RUNNING)


def test_js_and_qml_handle_every_running_phase():
    # Every running phase is explicitly compared, or is the documented
    # fallback ("preparing"). A new phase that no mirror handles fails
    # here — not as a silent "Preparing" on the desktop.
    fallback = "preparing"
    for path in (EXTENSION_JS, APPLET_QML):
        text = path.read_text(encoding="utf-8")
        compared = set(re.findall(r"""phase\s*===?\s*['"]([a-z_]+)['"]""", text))
        assert compared | {fallback} == set(state_files.PHASES_RUNNING), (
            f"{path.name}: phase handling drifted from the vocabulary"
        )


def test_state_machine_writes_only_vocabulary_states():
    # The owner's completeness from the other side: every literal the
    # state machine assigns to RUNTIME["state"] is a vocabulary member.
    # A new phase must enter the vocabulary — and every guarded mirror —
    # starting here.
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                holder = getattr(target, "value", None)
                key = getattr(target, "slice", None)
                if not (
                    isinstance(target, ast.Subscript)
                    and isinstance(key, ast.Constant)
                    and key.value == "state"
                    and isinstance(holder, ast.Attribute)
                    and holder.attr == "RUNTIME"
                ):
                    continue
                literals = {
                    n.value
                    for n in ast.walk(node.value)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                }
                if literals - set(state_files.PHASES):
                    offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, (
        "state machine writes non-vocabulary states — add them to "
        f"state_files.PHASES and every guarded surface: {offenders}"
    )
