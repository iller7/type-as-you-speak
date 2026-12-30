"""A subset run mixing tests/gui and tests/release must collect (issue #1003).

pytest's default prepend import mode gives every directory without an
`__init__.py` a say in `sys.path`, and tests/gui/conftest.py and
tests/release/conftest.py both claim the module name `conftest`: whichever
loads first wins the `sys.modules["conftest"]` slot, so GUI tests importing
their `wait_until` helper hit the wrong conftest — an ImportError blaming a
file with nothing to do with the failure. The GUI helpers live in a
uniquely-named module now (tests/gui/gui_support.py); this test pins that
the natural subset invocation collects cleanly in both argument orders —
which conftest pytest loads first must not decide whether collection works.

Collection-only on purpose: the failure is an import-time one, and a
collect-only run is deterministic — a full subset run here would re-execute
the GUI suite under the parent's load and inherit its timing flakes.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GUI_TEST = "tests/gui/test_gui_settings.py"
RELEASE_TEST = "tests/release/test_release.py"


def _collect(args):
    return subprocess.run(
        [sys.executable, "-m", "pytest", *args, "--collect-only", "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_gui_and_release_subsets_collect_in_either_order():
    """The subset the issue named, plus the reverse order."""
    for args in ((GUI_TEST, RELEASE_TEST), (RELEASE_TEST, GUI_TEST)):
        result = _collect(args)
        assert result.returncode == 0, f"{args}: {result.stdout + result.stderr}"
