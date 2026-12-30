"""Support helpers shared by the GUI tests.

`wait_until` lives here rather than in conftest.py because the conftest
module name is not unique across the test tree: pytest's default prepend
import mode lets tests/gui/conftest.py and tests/release/conftest.py both
claim `sys.modules["conftest"]`, and a test importing `wait_until` from
whichever conftest loaded second hit the wrong one — an ImportError that
blamed an unrelated file (issue #1003). A uniquely-named module has no
such collision; the conftest keeps the fixtures pytest injects by path.
"""

import time

from PySide6.QtWidgets import QApplication


def wait_until(predicate, timeout=5.0):
    """Pump the event loop until predicate() holds. Session actions now
    run on the QThreadPool (#582), so tests wait for their completion
    instead of assuming the click already did the work."""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the action to finish")
        QApplication.processEvents()
        time.sleep(0.005)
