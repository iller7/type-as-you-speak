"""gui.py is a thin facade over the focused gui_* submodules (#807). Its
re-export hub is back-compat surface, and back-compat surface with no
consumer is dead weight: the stdlib/Qt block (~40 names) had exactly one
in-repo consumer — the gui tests patch QMessageBox through the facade —
so the block is trimmed to that one named name."""

import ast
from pathlib import Path

import type_as_you_speak.gui as gui_mod

SRC_GUI = Path(gui_mod.__file__)

# The block #807 trimmed: stdlib, pathlib and Qt names the hub re-exported
# with no in-repo consumer (#786 cleaned the dead shims next door).
_DEAD_BLOCK = {
    "QEvent",
    "QTimer",
    "QUrl",
    "QDesktopServices",
    "QIcon",
    "Qt",
    "QApplication",
    "QButtonGroup",
    "QCheckBox",
    "QComboBox",
    "QDoubleSpinBox",
    "QFileDialog",
    "QFormLayout",
    "QGroupBox",
    "QHBoxLayout",
    "QLabel",
    "QLineEdit",
    "QMainWindow",
    "QPushButton",
    "QPlainTextEdit",
    "QRadioButton",
    "QSpinBox",
    "QSlider",
    "QTabWidget",
    "QVBoxLayout",
    "QWidget",
    "tomlkit",
    "json",
    "os",
    "re",
    "subprocess",
    "sys",
    "threading",
    "Path",
}


def _hub() -> set:
    tree = ast.parse(SRC_GUI.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "__all__" for t in node.targets
        ):
            return {elt.value for elt in node.value.elts}
    raise AssertionError("gui.py declares no __all__")


def test_the_hub_carries_the_named_consumer_and_no_dead_block():
    hub = _hub()
    # The one named consumer: the gui tests patch this class through the
    # facade (tests/gui/conftest.py, test_cleanup_settings.py,
    # test_gui_save.py) — the class object the production code uses.
    assert "QMessageBox" in hub
    returned = sorted(_DEAD_BLOCK & hub)
    assert not returned, f"the dead re-export block returned: {returned}"
