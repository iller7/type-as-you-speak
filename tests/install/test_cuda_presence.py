"""Presence detection behind `make setup`'s runtime preservation (#855).

The script decides whether the dev sync must ask for the `cuda` extra so a
re-sync does not strip the locked cu12 family an earlier consent-gated fix
installed. Contracts pinned here (the issue's acceptance criteria):
complete family -> the extra is emitted; absent OR partially installed ->
it is not (the fixer re-runs, never a half-proven runtime); stdlib-only
execution outside uv; the family facts read from the #785 owner with no
hardcoded literals; and the Makefile wiring that calls the script.
"""

import importlib.util
from pathlib import Path
import re
import subprocess
import sys

from type_as_you_speak.cuda import CUBLAS_SONAME, CUDA_PACKAGES

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check-cuda-presence.py"


def checker():
    spec = importlib.util.spec_from_file_location("cuda_presence", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_venv(tmp_path, packages):
    """A venv layout whose site-packages carries dist-info for `packages`."""
    venv = tmp_path / ".venv"
    site = venv / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    for package in packages:
        (site / f"{package.replace('-', '_')}-9.9.dist-info").mkdir()
    return venv


def test_complete_family_emits_cuda_extra(tmp_path):
    module = checker()
    venv = fake_venv(tmp_path, CUDA_PACKAGES)
    assert module.presence_flag(venv) == "--extra cuda"


def test_absent_family_emits_nothing(tmp_path):
    module = checker()
    venv = fake_venv(tmp_path, ())
    assert module.presence_flag(venv) == ""


def test_partial_family_emits_nothing(tmp_path):
    # Half an installed family is never preserved: the sync stays light and
    # the consent-gated fixer re-runs to re-prove the whole family (#855).
    module = checker()
    venv = fake_venv(tmp_path, CUDA_PACKAGES[:-1])
    assert module.presence_flag(venv) == ""


def test_missing_venv_emits_nothing(tmp_path):
    module = checker()
    assert module.presence_flag(tmp_path / "no-venv-here") == ""


def test_venv_without_site_packages_emits_nothing(tmp_path):
    module = checker()
    venv = tmp_path / ".venv"
    venv.mkdir()
    assert module.presence_flag(venv) == ""


def test_runs_under_isolated_stdlib_only_python(tmp_path):
    # The script runs outside uv — a `uv run` invocation would trigger the
    # strip before the flags apply. -S drops site-packages entirely, so only
    # stdlib is importable and the script must still decide.
    complete = fake_venv(tmp_path / "complete", CUDA_PACKAGES)
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--venv", str(complete)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "--extra cuda"


def test_never_fails_the_build(tmp_path):
    # Detection trouble must not break `make setup`: an unreadable venv
    # prints nothing and exits 0 — today's behaviour is the fallback.
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--venv", str(tmp_path / "missing")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_script_carries_no_family_literals():
    # The #785 owner's facts are the only source of the family: no wheel
    # names and no sonames hardcoded in the script (#855 acceptance).
    source = SCRIPT.read_text(encoding="utf-8")
    for literal in (*CUDA_PACKAGES, CUBLAS_SONAME):
        assert literal not in source


def test_makefile_wires_detection_into_setup():
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")
    assert "check-cuda-presence.py" in makefile
    definition = re.search(
        r"^CUDA_EXTRA\s*=\s*\$\(shell.*check-cuda-presence\.py.*\)$",
        makefile,
        re.M,
    )
    assert definition, "CUDA_EXTRA must shell out to the detection script"
    setup_recipe = re.search(r"^setup:\n((?:\t.*\n?)+)", makefile, re.M)
    assert setup_recipe, "the setup target must remain a recipe"
    assert "$(CUDA_EXTRA)" in setup_recipe.group(1)
