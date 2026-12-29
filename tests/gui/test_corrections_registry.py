"""The corrections registry drift guard (#872 — the #798 pattern).

gui_settings declares every corrections surface once (``_CORRECTIONS``);
reload, save and ``_default_file_for`` read their plumbing from that table
instead of hand-listing the keys. These checks pin the table against every
other surface that knows the same keys — the config defaults, the runtime
loaders, setup's sample table, debug's label map — and keep hand-written
corrections keys out of gui_settings' code. A key wired into one surface
only, or a seventh corrections key missing from the table, fails here
instead of in a user's settings window.
"""

import ast
from pathlib import Path

from type_as_you_speak import config, debug, gui_settings, runtime, setup

ROOT = Path(__file__).resolve().parents[2]


def _registry():
    return gui_settings._CORRECTIONS


def test_registry_covers_every_corrections_file_key():
    """The table and the config defaults are one family: every corrections
    ``*_file`` key in DEFAULTS is declared, and nothing phantom is."""
    expected = {key for key in config.DEFAULTS if key.endswith("_file")}
    assert {spec.key for spec in _registry()} == expected, (
        "a corrections key is wired into one surface only — declare it in "
        "gui_settings._CORRECTIONS (the #719 shape)"
    )


def test_every_registry_loader_exists():
    """Each surface names the runtime loader that reads its file; the name
    must resolve — a renamed loader fails here, not at session start."""
    for spec in _registry():
        assert callable(getattr(runtime, spec.loader, None)), (
            f"{spec.key}: runtime has no loader {spec.loader!r}"
        )


def test_setup_sample_table_matches_the_registry():
    """#868's sample table and the GUI registry are one family."""
    assert set(setup._CORRECTION_SAMPLES) == {spec.key for spec in _registry()}


def test_setup_default_names_match_the_registry():
    """#868 round 2: setup seeds each file's natural home next to the
    config — the same path the GUI offers in the file row. A rename on
    either side must fail here, not split the two surfaces."""
    assert setup._CORRECTION_DEFAULT_NAMES == {
        spec.key: spec.default_file for spec in _registry()
    }


def test_debug_label_map_matches_the_registry():
    """#861's config-vs-log cross-reference covers exactly the registry."""
    assert set(debug._LOADER_LABELS) == {spec.key for spec in _registry()}


def test_no_hand_written_correction_keys_outside_the_registry():
    """#798 pattern: the keys are the registry's knowledge. A corrections
    key hand-written in gui_settings code is a surface the table does not
    know — comments and docstrings may name the keys; only code is scanned."""
    source = (ROOT / "src" / "type_as_you_speak" / "gui_settings.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        )
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    }
    registry_nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "_CORRECTIONS"
            for target in node.targets
        )
    ]
    assert len(registry_nodes) == 1, "gui_settings must declare _CORRECTIONS once"
    inside = {id(node) for node in ast.walk(registry_nodes[0])}
    keys = {spec.key for spec in _registry()}
    offenders = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value in keys
            and id(node) not in docstrings
            and id(node) not in inside
        ):
            offenders.append(f"gui_settings.py:{node.lineno}: {node.value!r}")
    assert not offenders, (
        "corrections keys belong to _CORRECTIONS — reload/save/"
        f"_default_file_for read the table: {offenders}"
    )
