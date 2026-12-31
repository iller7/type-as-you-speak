import shutil
import subprocess
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def hermetic_config_and_state(monkeypatch, tmp_path):
    """Every test starts from an empty config/state/data world.

    The machine's real config.toml must never leak into a test that runs
    the real session loop: a maintainer who saves a non-default engine
    (walk feedback, 2026-12-15 — engine = "granite" in the live config)
    would otherwise break a dozen otherwise-hermetic tests on their own
    machine, and the session loops were also writing live state into the
    real state dir. DICTATE_* env overrides leak the same way. Tests that
    need a config write it themselves under these tmp dirs; tests that
    need an override set it with their own monkeypatch, which runs after
    this fixture.

    XDG_DATA_HOME is isolated for the same reason (#641): the history
    store lives there, and un-isolated session tests wrote synthetic
    entries into the developer's real history. notify-send is guarded at
    the subprocess layer (#641): tests that run the real session loop
    must never pop notifications on the developer's desktop. The
    clipboard tools are guarded for the same reason, extended by #1030:
    copy_on_end defaults ON, so every session-loop test now reaches
    copy_for_end — synthetic fixture text must never ride the
    developer's real clipboard.
    Tests that patch subprocess.run or shutil.which themselves still
    exercise system._notify — their patches run after this fixture."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _real_run = subprocess.run

    _GUARDED_TOOLS = ("notify-send", "wl-copy", "xclip")

    def _guarded_run(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and cmd and cmd[0] in _GUARDED_TOOLS:
            # Only guard the REAL tool: a test that replaced the
            # executable with a fake (tmp_path on PATH) exercises the
            # real subprocess pipes on purpose — the canary contract
            # (#1030) — and must reach it.
            resolved = shutil.which(cmd[0])
            if resolved is None or str(tmp_path) not in resolved:
                return SimpleNamespace(returncode=0)
        return _real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _guarded_run)
    from type_as_you_speak import config, engine, runtime, system

    # #909's once-per-session CPU-fallback flag is module state — every
    # test starts from "nothing notified yet", like the rest of the world.
    monkeypatch.setattr(system, "_CPU_FALLBACK_NOTIFIED", False)
    for name in config._ENV_MAP:
        monkeypatch.delenv(name, raising=False)
    # The colour policy (#551) reads NO_COLOR/FORCE_COLOR from the shell;
    # keep them out so the plain-mode output contracts are tested as plain
    # regardless of the developer's environment. Tests that exercise the
    # colour path set their own values via monkeypatch.
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    # runtime snapshots its config-derived constants at IMPORT time
    # (CFG, ENGINE, CHUNK_S, …), and engine.py additionally from-imports
    # every one of them — so env swaps cannot reach a loaded module.
    # Reload runtime against the empty world, then re-sync every name
    # engine copied, so the whole session stack sees defaults. Tests
    # that set their own values via monkeypatch run after this fixture
    # and still win.
    import importlib

    importlib.reload(runtime)
    for name in vars(runtime):
        if name in vars(engine):
            monkeypatch.setattr(engine, name, getattr(runtime, name))


def pytest_addoption(parser):
    parser.addoption(
        "--cpu-probe",
        choices=("granite", "parakeet", "cohere"),
        help="Optional engine to exercise in the manual CPU suite",
    )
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
