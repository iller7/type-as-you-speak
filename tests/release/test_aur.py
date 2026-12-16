"""Exercise the same recipe renderer used by Arch CI and release maintainers."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tomllib

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
ARCHIVE = f"type_as_you_speak-{VERSION}.tar.gz"


def render(directory, entries):
    (directory / ARCHIVE).write_bytes(b"source")
    (directory / "SHA256SUMS").write_text("\n".join(entries))
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/render-aur.py"), str(directory)],
        text=True,
        capture_output=True,
    )


def test_recipe_uses_only_the_current_source(tmp_path):
    digest = hashlib.sha256(b"source").hexdigest()
    result = render(tmp_path, [f"{'0' * 64}  install.sh", f"{digest}  {ARCHIVE}"])
    assert result.returncode == 0, result.stderr
    assert f"sha256sums=('{digest}')" in result.stdout
    assert "python-pyside6" not in result.stdout
    assert "  pyside6" in result.stdout
    assert "@SOURCE_SHA256@" not in result.stdout


@pytest.mark.parametrize("case", ["stale", "mismatch", "duplicate", "mixed", "missing"])
def test_recipe_rejects_unverified_sources(tmp_path, case):
    digest = hashlib.sha256(b"source").hexdigest()
    entry = f"{digest}  {ARCHIVE}"
    entries = {
        "stale": [f"{digest}  type_as_you_speak-0.6.0.tar.gz"],
        "mismatch": [f"{'0' * 64}  {ARCHIVE}"],
        "duplicate": [entry, entry],
        "mixed": [entry, f"{'0' * 64} *{ARCHIVE}"],
        "missing": [],
    }
    result = render(tmp_path, entries[case])
    assert result.returncode != 0
    assert "checksum" in result.stderr
    assert not result.stdout
