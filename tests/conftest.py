import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--recognition-model",
        default=None,
        help="Verified local model directory for explicit recognition tests",
    )

    parser.addoption(
        "--recognition-installed-path",
        default=None,
        help="Require recognition to import the installed app from this directory",
    )

    parser.addoption(
        "--recognition-device",
        choices=("cpu", "cuda"),
        default="cpu",
        help="Explicit backend for opt-in recognition; cuda requires real GPU hardware",
    )


@pytest.fixture
def destroy_window():
    """Return a teardown helper that deterministically destroys a Qt window.

    A test-created window that survives its test is collected by the cyclic
    GC — signal connections to bound methods form parent/child cycles — and
    when that collection lands in interpreter finalization, shiboken deletes
    a still-owned QObject "directly" ("QObject: shared QObject was deleted
    directly ... may crash") and the process dies with SIGSEGV at exit.
    The helper closes the window first (timers, downloads), then deletes the
    C++ object while the QApplication is still alive, keeping every Qt
    object inside the test session that made it. Never raises: teardown
    must not mask the test result."""

    def destroy(win) -> None:
        close = getattr(win, "close", None)  # QObjects (e.g. TrayIcon) have none
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001 - teardown must not mask the result
                pass
        try:
            from shiboken6 import delete

            delete(win)
        except Exception:  # noqa: BLE001 - teardown must not mask the result
            pass

    return destroy
