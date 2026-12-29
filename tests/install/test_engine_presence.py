"""Presence detection behind `make setup`'s engine-chain preservation (#859).

The script decides whether the dev sync must ask for an engine extra so a
re-sync does not strip the torch chain an earlier product-path install
(the GUI's Install system tools button, or an explicit extra sync) added.
Contracts pinned here (the issue's acceptance criteria): an engine extra
whose package set the venv carries completely -> that extra is emitted;
absent OR partially installed -> it is not (the product's install path
re-runs, never a half chain); stdlib-only execution outside uv; the chain
facts read from pyproject.toml — the extras owner — with no hardcoded
package literals; and the Makefile wiring that calls the script.
"""

import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import tomllib

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check-engine-presence.py"


def checker():
    spec = importlib.util.spec_from_file_location("engine_presence", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _chain_names(extra):
    """The extra's package names from pyproject.toml — the test reads the
    owner exactly like the script does; no literals here either."""
    with (REPO / "pyproject.toml").open("rb") as fh:
        data = tomllib.load(fh)
    specs = data["project"]["optional-dependencies"][extra]
    return tuple(
        match.group(0)
        for spec in specs
        if (match := re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", spec))
    )


def fake_venv(tmp_path, packages):
    """A venv layout whose site-packages carries dist-info for `packages`."""
    venv = tmp_path / ".venv"
    site = venv / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    for package in packages:
        (site / f"{package.replace('-', '_')}-9.9.dist-info").mkdir()
    return venv


def test_complete_chain_emits_its_extra(tmp_path):
    # The three engine extras resolve to the identical locked set today
    # (pyproject's own comments), so the canonical first extra is the one
    # emitted for a complete chain.
    module = checker()
    venv = fake_venv(tmp_path, _chain_names("granite"))
    assert module.presence_flag(venv) == "--extra granite"


def test_absent_chain_emits_nothing(tmp_path):
    module = checker()
    venv = fake_venv(tmp_path, ())
    assert module.presence_flag(venv) == ""


def test_partial_chain_emits_nothing(tmp_path):
    # Half an installed chain is never preserved: the sync stays light and
    # the product's install path re-runs to reinstall the whole chain (#859).
    module = checker()
    venv = fake_venv(tmp_path, _chain_names("granite")[:-1])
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
    complete = fake_venv(tmp_path / "complete", _chain_names("granite"))
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--venv", str(complete)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "--extra granite"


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


def test_script_carries_no_chain_literals():
    # pyproject.toml is the only source of the chain's package names: no
    # package literal hardcoded in the script (#859 acceptance, mirroring
    # #855's no-literals contract).
    source = SCRIPT.read_text(encoding="utf-8")
    names = set(_chain_names("granite"))
    names.update(_chain_names("parakeet"))
    names.update(_chain_names("cohere"))
    for name in names:
        assert name not in source


def test_makefile_wires_detection_into_setup():
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")
    assert "check-engine-presence.py" in makefile
    definition = re.search(
        r"^ENGINE_EXTRA\s*=\s*\$\(shell.*check-engine-presence\.py.*\)$",
        makefile,
        re.M,
    )
    assert definition, "ENGINE_EXTRA must shell out to the detection script"
    setup_recipe = re.search(r"^setup:\n((?:\t.*\n?)+)", makefile, re.M)
    assert setup_recipe, "the setup target must remain a recipe"
    assert "$(ENGINE_EXTRA)" in setup_recipe.group(1)
