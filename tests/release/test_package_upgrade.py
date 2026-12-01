"""Native package lifecycle boundaries preserve existing private user files."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/check-package-upgrade.py"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="Linux package lifecycle")

FAKE_MANAGER = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
name=Path(sys.argv[0]).name; args=sys.argv[1:]
state_file=Path(os.environ['TAYS_PACKAGE_STATE'])
state=json.loads(state_file.read_text())
if name in ('dpkg-deb','rpm') and any(a.endswith(('.deb','.rpm')) for a in args):
    path=next(Path(a) for a in args if a.endswith(('.deb','.rpm')))
    package=json.loads(path.read_text())
    if name=='rpm': print(package['name']+'\\n'+package['version'])
    else: print(package['name'] if args[-1]=='Package' else package['version'])
    sys.exit(0)
if name=='dpkg-query':
    if state['version'] is None: sys.exit(1)
    print('install ok installed\\n'+state['version']); sys.exit(0)
if name=='rpm':
    if state['version'] is None: sys.exit(1)
    print(state['version']); sys.exit(0)
if name=='tays':
    if state['version'] is None: sys.exit(1)
    print('type-as-you-speak '+state['version']); sys.exit(0)
if name not in ('apt-get','dpkg','dnf'): sys.exit(86)
if 'update' in args: sys.exit(0)
if 'remove' in args:
    state['version']=None
    Path(sys.argv[0]).with_name('tays').unlink()
else:
    path=next((Path(a) for a in args if a.endswith(('.deb','.rpm'))),None)
    if path is None: sys.exit(86)
    try: package=json.loads(path.read_text())
    except (ValueError,UnicodeError):
        sys.exit(0 if os.environ.get('TAYS_FAULT')=='accept-corrupt' else 1)
    if state['version']=='0.6.0' and package['version']=='0.5.7' and os.environ.get('TAYS_FAULT')=='downgrade': sys.exit(1)
    state['version']=package['version']
    state['versions'].append(package['version'])
    if len(state['versions'])==2 and os.environ.get('TAYS_FAULT')=='config':
        config=Path(os.environ['HOME'])/'.config/type-as-you-speak/config.toml'
        config.write_text('changed by package transaction')
state_file.write_text(json.dumps(state))
"""


def checker():
    assert SCRIPT.is_file(), "Package upgrade harness is not implemented"
    spec = importlib.util.spec_from_file_location("package_upgrade", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("kind", ["deb", "rpm"])
@pytest.mark.parametrize("fault", ["", "config", "downgrade", "accept-corrupt"])
def test_lifecycle_preserves_user_data_and_checks_failed_transactions(
    tmp_path, monkeypatch, kind, fault
):
    binaries = tmp_path / "bin"
    binaries.mkdir()
    for name in ("dpkg-deb", "dpkg-query", "dpkg", "rpm", "dnf", "apt-get", "tays"):
        path = binaries / name
        path.write_text(FAKE_MANAGER)
        path.chmod(0o755)
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"version": None, "versions": []}))
    monkeypatch.setenv("PATH", f"{binaries}:/usr/bin:/bin")
    monkeypatch.setenv("TAYS_PACKAGE_STATE", str(state))
    monkeypatch.setenv("TAYS_FAULT", fault)
    previous = tmp_path / f"previous.{kind}"
    candidate = tmp_path / f"candidate.{kind}"
    for path, version in ((previous, "0.5.7"), (candidate, "0.6.0")):
        path.write_text(json.dumps({"name": "type-as-you-speak", "version": version}))
    home = tmp_path / "home"
    home.mkdir()
    if fault:
        with pytest.raises((ValueError, subprocess.CalledProcessError)):
            checker().exercise(kind, previous, candidate, home)
    else:
        checker().exercise(kind, previous, candidate, home)
        result = json.loads(state.read_text())
        assert result == {
            "version": None,
            "versions": ["0.5.7", "0.6.0", "0.5.7", "0.6.0"],
        }
        assert (home / ".config/type-as-you-speak/config.toml").is_file()


def test_snapshot_rejects_changed_permissions_or_missing_files(tmp_path):
    path = tmp_path / "private-config.toml"
    path.write_text("public test fixture")
    path.chmod(0o600)
    module = checker()
    snapshot = module.snapshot(tmp_path)
    path.chmod(0o644)
    with pytest.raises(ValueError, match="User data"):
        module.assert_preserved(tmp_path, snapshot)
    path.unlink()
    with pytest.raises(ValueError, match="User data"):
        module.assert_preserved(tmp_path, snapshot)


def test_cli_refuses_host_package_changes():
    result = subprocess.run(
        [os.sys.executable, str(SCRIPT), "deb", "/missing-old.deb", "/missing-new.deb"],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "dedicated package-upgrade container" in result.stderr
