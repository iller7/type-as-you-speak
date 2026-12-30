"""Source updates must not mutate the working installation before validation."""

import importlib.util
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _min_uv_version() -> str:
    """The minimum uv the installer accepts, read from the installer itself so
    this skip can't drift from it."""
    m = re.search(
        r'MIN_UV_VERSION\s*=\s*"([^"]+)"',
        (ROOT / "scripts" / "install-source.py").read_text(),
    )
    return m.group(1) if m else "0"


def _version_tuple(text):
    """Parse a dotted version like '0.14.0' into a comparable (major, minor, patch)."""
    parts = []
    for piece in str(text).split(".")[:3]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _local_uv_version() -> str | None:
    """The uv on this machine, or None if absent/unreadable."""
    try:
        return subprocess.check_output(
            ["uv", "--version"], text=True, timeout=30
        ).split()[1]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def installer():
    spec = importlib.util.spec_from_file_location(
        "source_install", ROOT / "scripts/install-source.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def source(tmp_path, monkeypatch):
    project = tmp_path / "checkout"
    package = project / "src/type_as_you_speak"
    package.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[project]\nname = "tays"\nversion = "1.0.0"\n'
    )
    (project / "uv.lock").write_text("synthetic lock\n")
    (package / "__init__.py").write_text('VERSION = "1.0.0"\n')
    (package / "__main__.py").write_text(
        'from . import VERSION\nimport os,sys\nprint(os.environ.get("LD_LIBRARY_PATH","") if "--library-path" in sys.argv else "tays Dictation " + VERSION)\n'
    )
    uv = tmp_path / "uv"
    uv.write_text(
        f"#!{sys.executable}\n"
        """import json, os, pathlib, shutil, subprocess, sys, venv
args = sys.argv[1:]
if args == ['--version']:
    print('uv 0.14.0')
    sys.exit(0)
with open(os.environ['TAYS_INSTALL_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args[0] == 'sync':
    target = pathlib.Path(os.environ['UV_PROJECT_ENVIRONMENT'])
    venv.EnvBuilder(with_pip=False).create(target)
    python = target / 'bin/python'
    purelib = pathlib.Path(subprocess.check_output(
        [str(python), '-Ic', 'import sysconfig; print(sysconfig.get_path("purelib"))'],
        text=True).strip())
    project = pathlib.Path(args[args.index('--project') + 1])
    shutil.copytree(project / 'src/type_as_you_speak', purelib / 'type_as_you_speak')
    if 'cuda' in args:
        for name in ('cublas', 'cudnn', 'cuda_runtime', 'cuda_nvrtc'):
            (purelib / 'nvidia' / name / 'lib').mkdir(parents=True)
    if os.environ.get('TAYS_INSTALL_FAULT') == 'smoke':
        (purelib / 'type_as_you_speak/__main__.py').write_text('raise RuntimeError("synthetic")')
if os.environ.get('TAYS_INSTALL_FAULT') == args[0]:
    sys.exit(1)
"""
    )
    uv.chmod(0o755)
    monkeypatch.setenv("TAYS_INSTALL_LOG", str(tmp_path / "commands.jsonl"))
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return project, tmp_path / "installation"


def version(environment):
    return subprocess.check_output(
        [str(environment / "bin/tays-launcher"), "--version"], text=True
    ).strip()


def test_installed_code_is_independent_and_upgrade_keeps_previous(source):
    project, root = source
    tools = installer()
    first = tools.install(project, root, sys.executable)
    assert version(root / "venv") == "tays Dictation 1.0.0"
    (project / "src/type_as_you_speak/__init__.py").write_text('VERSION = "1.0.1"\n')
    (project / "pyproject.toml").write_text(
        '[project]\nname = "tays"\nversion = "1.0.1"\n'
    )
    assert version(root / "venv") == "tays Dictation 1.0.0"
    second = tools.install(project, root, sys.executable)
    assert version(root / "venv") == "tays Dictation 1.0.1"
    assert first != second
    assert (root / "previous-venv").resolve() == first
    assert version(first) == "tays Dictation 1.0.0"


@pytest.mark.parametrize("fault", ["sync", "pip", "smoke"])
def test_failed_update_preserves_working_environment_and_config(
    source, monkeypatch, fault
):
    project, root = source
    tools = installer()
    first = tools.install(project, root, sys.executable)
    config = root.parent / "config.toml"
    config.write_text("strict_offline = true\n")
    config.chmod(0o600)
    before = config.stat()
    monkeypatch.setenv("TAYS_INSTALL_FAULT", fault)
    with pytest.raises((subprocess.CalledProcessError, ValueError)):
        tools.install(project, root, sys.executable)
    assert (root / "venv").resolve() == first
    assert version(root / "venv") == "tays Dictation 1.0.0"
    assert list((root / "environments").iterdir()) == [first]
    assert config.read_text() == "strict_offline = true\n"
    assert config.stat().st_mode == before.st_mode
    assert config.stat().st_uid == before.st_uid


def test_legacy_environment_is_retained_and_rollback_needs_no_download(
    source, monkeypatch
):
    project, root = source
    tools = installer()
    original = tools.install(project, root, sys.executable)
    (root / "venv").unlink()
    original.rename(root / "venv")
    (root / "venv/bin/tays-launcher").unlink()
    candidate = tools.install(project, root, sys.executable)
    previous = (root / "previous-venv").resolve()
    assert previous.is_dir() and previous != candidate
    monkeypatch.setenv("PATH", "/nonexistent")
    tools.rollback(root)
    assert (root / "venv").resolve() == previous
    assert (root / "previous-venv").resolve() == candidate
    assert (
        subprocess.check_output([str(root / "tays"), "--version"], text=True).strip()
        == "tays Dictation 1.0.0"
    )


def test_failure_before_legacy_activation_leaves_directory_untouched(
    source, monkeypatch
):
    project, root = source
    root.mkdir()
    legacy = root / "venv"
    legacy.mkdir()
    (legacy / "preserve").write_text("old installation")
    monkeypatch.setenv("TAYS_INSTALL_FAULT", "sync")
    with pytest.raises(subprocess.CalledProcessError):
        installer().install(project, root, sys.executable)
    assert not legacy.is_symlink()
    assert (legacy / "preserve").read_text() == "old installation"


def test_no_previous_environment_rejects_rollback(source):
    _, root = source
    with pytest.raises(ValueError, match="previous"):
        installer().rollback(root)


def _fake_uv(source, reported):
    """Rewrite the fake uv the fixture put on PATH so `uv --version` prints `reported`."""
    project, _ = source
    uv = project.parent / "uv"
    uv.write_text(uv.read_text().replace("uv 0.14.0", f"uv {reported}"))
    uv.chmod(0o755)


def test_uv_at_the_floor_is_accepted(source):
    """A uv exactly at the minimum floor passes — the floor is inclusive."""
    project, root = source
    _fake_uv(source, _min_uv_version())
    assert installer().install(project, root, sys.executable)


def test_uv_below_the_floor_is_rejected(source):
    """A uv older than the floor is rejected before any install side effects."""
    project, root = source
    _fake_uv(source, "0.8.99")
    with pytest.raises(ValueError, match="too old"):
        installer().install(project, root, sys.executable)


@pytest.mark.skipif(
    sys.platform != "linux"
    or sys.version_info >= (3, 15)
    or not shutil.which("uv")
    or _version_tuple(_local_uv_version() or "0") < _version_tuple(_min_uv_version()),
    reason=(
        "Real source profile needs Linux, PyPI-compatible Python 3.11-3.14, and "
        "a uv at or above the installer's floor (the exact version is not "
        "required; only an ancient uv is rejected)"
    ),
)
def test_real_locked_app_installs_outside_checkout(tmp_path):
    environment = installer().install(ROOT, tmp_path / "real", sys.executable)
    assert version(environment).startswith("tays Dictation ")
    imported = subprocess.check_output(
        [
            str(environment / "bin/python"),
            "-Ic",
            "import type_as_you_speak; print(type_as_you_speak.__file__)",
        ],
        text=True,
    ).strip()
    assert Path(imported).is_relative_to(environment)

    # The desktop entries must survive generation changes through the stable launcher.
    home = tmp_path / "source user"
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path / "real/tays")
    desktop_env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
    }
    subprocess.run(
        [str(environment / "bin/python"), "-I", "-m", "type_as_you_speak.autostart"],
        env=desktop_env,
        cwd=home,
        timeout=45,
        check=True,
    )
    entry = home / ".local/share/applications/type-as-you-speak.desktop"
    assert f'Exec="{link}" monitor' in entry.read_text()
    assert (
        subprocess.check_output(
            [str(link), "--version"],
            env=desktop_env,
            cwd=home,
            text=True,
            timeout=15,
        ).strip()
        == version(environment).strip()
    )
    licence = Path("packaging/third-party-notices/silero-vad/LICENSE.txt")
    site = Path(imported).parent.parent
    installed = next(site.glob(f"tays-*.dist-info/licenses/{licence}"))
    assert installed.read_bytes() == (ROOT / licence).read_bytes()
    broken = tmp_path / "changed-checkout"
    broken.mkdir()
    for name in (
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "NOTICE",
        "COMMERCIAL.md",
    ):
        shutil.copy2(ROOT / name, broken / name)
    notices = Path("packaging/third-party-notices")
    shutil.copytree(ROOT / notices, broken / notices)
    shutil.copytree(
        ROOT / "src",
        broken / "src",
        ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"),
    )
    package = broken / "src/type_as_you_speak/__init__.py"
    content = package.read_text()
    package.write_text(content + '\nSOURCE_INSTALL_SNAPSHOT = "before"\n')
    previous = installer().install(broken, tmp_path / "real", sys.executable)
    package.write_text(content + '\nSOURCE_INSTALL_SNAPSHOT = "after"\n')
    current = installer().install(broken, tmp_path / "real", sys.executable)

    def snapshot(path):
        return subprocess.check_output(
            [
                str(path / "bin/python"),
                "-Ic",
                "from type_as_you_speak import SOURCE_INSTALL_SNAPSHOT; print(SOURCE_INSTALL_SNAPSHOT)",
            ],
            text=True,
        ).strip()

    assert snapshot(previous) == "before"
    assert snapshot(current) == "after"
    # Use the three existing real snapshots to exercise the public cleanup route offline.
    for options in ([], ["--apply"]):
        result = subprocess.run(
            ["bash", str(ROOT / "install.sh"), "--prune", *options],
            env={
                **os.environ,
                "HOME": str(tmp_path),
                "TAYS_HOME": str(tmp_path / "real"),
            },
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert environment.name in result.stdout
        assert environment.exists() == (not options)
    assert snapshot(previous) == "before"
    assert snapshot(current) == "after"
    environment = current
    project = broken / "pyproject.toml"
    current_version = tomllib.loads(project.read_text())["project"]["version"]
    project.write_text(
        project.read_text().replace(
            f'version = "{current_version}"', f'version = "{current_version}.post1"'
        )
    )
    lock_before = (broken / "uv.lock").read_bytes()
    with pytest.raises(subprocess.CalledProcessError):
        installer().install(broken, tmp_path / "real", sys.executable)
    assert (tmp_path / "real/venv").resolve() == environment
    assert (broken / "uv.lock").read_bytes() == lock_before
    assert version(environment).startswith("tays Dictation ")


def test_interrupted_legacy_promotion_restores_original_directory(source, monkeypatch):
    _, root = source
    legacy = root / "venv"
    legacy.mkdir(parents=True)
    (legacy / "preserve").write_text("working legacy environment")
    candidate = root / "environments/source-fixture"
    candidate.mkdir(parents=True)
    rename = Path.rename

    def interrupt_after_move(path, target):
        result = rename(path, target)
        if path == legacy:
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(Path, "rename", interrupt_after_move)
    with pytest.raises(KeyboardInterrupt):
        installer().activate(root, candidate)
    assert (legacy / "preserve").read_text() == "working legacy environment"


def test_cuda_launcher_supplies_locked_library_paths_before_python(source, monkeypatch):
    project, root = source
    monkeypatch.setenv("LD_LIBRARY_PATH", "/synthetic-existing-libraries")
    environment = installer().install(project, root, sys.executable, cuda=True)
    paths = (
        subprocess.check_output([str(root / "tays"), "--library-path"], text=True)
        .strip()
        .split(":")
    )
    assert paths[-1] == "/synthetic-existing-libraries"
    assert {Path(path).parent.name for path in paths[:-1]} == {
        "cublas",
        "cudnn",
        "cuda_runtime",
        "cuda_nvrtc",
    }
    assert all(Path(path).is_relative_to(environment) for path in paths[:-1])


def test_interrupt_after_active_swap_restores_previous_state(source, monkeypatch):
    project, root = source
    tools = installer()
    first = tools.install(project, root, sys.executable)
    publish = tools.replace_link

    def interrupt_after_publish(path, target):
        publish(path, target)
        if path == root / "venv" and target != first:
            raise KeyboardInterrupt

    monkeypatch.setattr(tools, "replace_link", interrupt_after_publish)
    with pytest.raises(KeyboardInterrupt):
        tools.install(project, root, sys.executable)
    assert (root / "venv").resolve() == first
    assert version(root / "venv") == "tays Dictation 1.0.0"
    assert not (root / "previous-venv").exists()
    assert list((root / "environments").iterdir()) == [first]


def test_symlinked_root_never_deletes_active_environment_on_error(source, monkeypatch):
    project, root = source
    root.mkdir()
    alias = root.parent / "storage-alias"
    alias.symlink_to(root, target_is_directory=True)
    tools = installer()
    first = tools.install(project, alias, sys.executable)
    publish = tools.replace_link

    def fail_after_publish(path, target):
        publish(path, target)
        if path.name == "venv" and Path(target).resolve() != first.resolve():
            raise OSError("synthetic error after active swap")

    monkeypatch.setattr(tools, "replace_link", fail_after_publish)
    with pytest.raises(OSError):
        tools.install(project, alias, sys.executable)
    assert (root / "venv").resolve() == first.resolve()
    assert version(root / "venv") == "tays Dictation 1.0.0"


def test_interruption_after_completed_commit_reports_valid_active_install(
    source, monkeypatch
):
    project, root = source
    tools = installer()
    first = tools.install(project, root, sys.executable)
    activate = tools.activate

    def interrupt_after_commit(directory, candidate):
        activate(directory, candidate)
        raise KeyboardInterrupt

    monkeypatch.setattr(tools, "activate", interrupt_after_commit)
    committed = tools.install(project, root, sys.executable)
    assert (root / "venv").resolve() == committed
    assert version(committed) == "tays Dictation 1.0.0"
    assert (root / "previous-venv").resolve() == first


def test_man_page_installs_beside_the_environment(source, monkeypatch, tmp_path):
    """The source install ships the manual page too (issue #248): man-db's
    default search path picks up ~/.local/share/man. From a checkout the
    staged entry is a symlink to the page (issue #983), so the manual
    tracks the checkout. A checkout without the page is a silent no-op -
    nothing is created."""
    project, _ = source
    tools = installer()
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    (project / "man").mkdir()
    (project / "man" / "tays.1").write_text(".TH TAYS 1\n")
    tools.install_man_page(project)
    staged = data / "man" / "man1" / "tays.1"
    assert staged.is_file()
    assert staged.is_symlink()
    assert staged.resolve() == (project / "man" / "tays.1").resolve()
    # no page in the checkout: nothing happens
    shutil.rmtree(data)
    (project / "man" / "tays.1").unlink()
    tools.install_man_page(project)
    assert not (data / "man").exists()


def test_man_page_stays_a_copy_under_the_transient_bootstrap(
    source, monkeypatch, tmp_path
):
    """The curl bootstrap installs from an mktemp tree it deletes on exit
    (issue #983): TAYS_BOOTSTRAP=1 marks that run, and the staged page
    must be a plain copy - a symlink there would dangle the moment the
    installer exits."""
    project, _ = source
    tools = installer()
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("TAYS_BOOTSTRAP", "1")
    (project / "man").mkdir()
    (project / "man" / "tays.1").write_text(".TH TAYS 1\n")
    tools.install_man_page(project)
    staged = data / "man" / "man1" / "tays.1"
    assert not staged.is_symlink()
    assert staged.read_text() == ".TH TAYS 1\n"
    # the bootstrap tree can go away: the copy stands on its own
    shutil.rmtree(project)
    assert staged.read_text() == ".TH TAYS 1\n"


def test_man_page_re_staging_replaces_a_stale_copy(source, monkeypatch, tmp_path):
    """A checkout that staged a plain copy before #983 gets the tracking
    symlink on the next install: re-staging replaces whatever sits at the
    target."""
    project, _ = source
    tools = installer()
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    (project / "man").mkdir()
    (project / "man" / "tays.1").write_text(".TH TAYS 1\n")
    staged = data / "man" / "man1" / "tays.1"
    staged.parent.mkdir(parents=True)
    staged.write_text("stale copy\n")
    tools.install_man_page(project)
    assert staged.is_symlink()
    assert staged.read_text() == ".TH TAYS 1\n"


def test_shell_completions_install_beside_the_environment(
    source, monkeypatch, tmp_path
):
    """The source install stages the opt-in completions too (issue #531):
    bash-completion reads ~/.local/share/bash-completion/completions by
    default, and the zsh script mirrors the system site-functions directory
    under the same XDG data home. A checkout without the scripts is a silent
    no-op - nothing is created."""
    project, _ = source
    tools = installer()
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    (project / "completions").mkdir()
    (project / "completions" / "tays.bash").write_text("# bash table\n")
    (project / "completions" / "_tays").write_text("#compdef tays\n")
    tools.install_completions(project)
    assert (
        data / "bash-completion" / "completions" / "tays"
    ).read_text() == "# bash table\n"
    assert (data / "zsh" / "site-functions" / "_tays").read_text() == "#compdef tays\n"
    # no scripts in the checkout: nothing happens
    shutil.rmtree(data)
    (project / "completions" / "tays.bash").unlink()
    (project / "completions" / "_tays").unlink()
    tools.install_completions(project)
    assert not data.exists()


def test_validation_children_do_not_inherit_github_credentials(source, monkeypatch):
    project, root = source
    monkeypatch.setenv("GH_TOKEN", "synthetic-token-not-a-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-token-not-a-secret")
    main = project / "src/type_as_you_speak/__main__.py"
    main.write_text(
        'import os\nassert "GH_TOKEN" not in os.environ and "GITHUB_TOKEN" not in os.environ\n'
        + main.read_text()
    )
    installer().install(project, root, sys.executable)
    assert (root / "venv").is_dir()


def stop_during_switch(root, candidate, timing):
    """Stop an isolated installer without running any exception or exit handlers."""
    child = """
import os, runpy, sys
from pathlib import Path

tools = runpy.run_path(sys.argv[1])
root, candidate = map(Path, sys.argv[2:4])
replace = os.replace

def stop_at_active_link(src, dst):
    if dst == root / "venv":
        if sys.argv[4] == "after":
            replace(src, dst)
        os._exit(77)
    return replace(src, dst)

rename = os.rename

def stop_after_legacy_move(src, dst):
    rename(src, dst)
    if src == root / "venv" and sys.argv[4] == "legacy":
        os._exit(77)

os.rename = stop_after_legacy_move
os.replace = stop_at_active_link
with tools["installation_lock"](root):
    tools["activate"](root, candidate)
"""
    process = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            child,
            ROOT / "scripts/install-source.py",
            root,
            candidate,
            timing,
        ],
        timeout=10,
    )
    assert process.returncode == 77


@pytest.mark.parametrize("timing", ["before", "after"])
def test_hard_stop_keeps_the_correct_rollback_generation(source, timing, monkeypatch):
    project, root = source
    tools = installer()
    older = tools.install(project, root, sys.executable)
    active = tools.install(project, root, sys.executable)
    candidate = root / "environments/source-next"
    candidate.mkdir()
    stop_during_switch(root, candidate, timing)
    expected = active if timing == "before" else candidate
    assert (root / "venv").resolve() == expected
    monkeypatch.setenv("PATH", "/nonexistent")
    tools.rollback(root)
    assert (root / "venv").resolve() == (older if timing == "before" else active)
    assert (root / "previous-venv").resolve() == expected
    assert version(root / "venv") == "tays Dictation 1.0.0"


def test_hard_stop_during_legacy_migration_recovers_offline(source, monkeypatch):
    project, root = source
    tools = installer()
    original = tools.install(project, root, sys.executable)
    (root / "venv").unlink()
    original.rename(root / "venv")
    (root / "venv/bin/tays-launcher").unlink()
    candidate = root / "environments/source-next"
    candidate.mkdir()
    stop_during_switch(root, candidate, "legacy")
    monkeypatch.setenv("PATH", "/nonexistent")
    tools.rollback(root)
    assert subprocess.check_output([root / "tays", "--version"], text=True).strip() == (
        "tays Dictation 1.0.0"
    )


def test_hard_stop_after_rollback_swap_does_not_reverse_it_on_retry(
    source, monkeypatch
):
    project, root = source
    tools = installer()
    first = tools.install(project, root, sys.executable)
    second = tools.install(project, root, sys.executable)
    stop_during_switch(root, first, "after")

    def transient_error(environment):
        raise OSError("temporary validation failure")

    with monkeypatch.context() as patch:
        patch.setattr(tools, "validate", transient_error)
        with pytest.raises(OSError, match="temporary validation"):
            tools.rollback(root)
        assert (root / ".previous-venv.pending").resolve() == second

    tools.rollback(root)
    assert (root / "venv").resolve() == first
    assert (root / "previous-venv").resolve() == second

    assert not (root / ".previous-venv.pending").is_symlink()


@pytest.mark.parametrize(
    "kind", ["directory", "outside", "parent", "redirect", "missing"]
)
def test_unexpected_recovery_state_leaves_links_intact(tmp_path, kind):
    root = tmp_path / "install"
    environments = root / "environments"
    environments.mkdir(parents=True)
    active = environments / "source-active"
    active.mkdir()
    (root / "venv").symlink_to(active)
    pending = root / ".previous-venv.pending"
    if kind == "directory":
        pending.mkdir()
    elif kind == "outside":
        pending.symlink_to(tmp_path)
    elif kind == "parent":
        pending.symlink_to(environments / "..")
    elif kind == "redirect":
        (environments / "source-redirection").symlink_to(tmp_path)
        pending.symlink_to(environments / "source-redirection")
    else:
        pending.symlink_to(environments / "source-missing")
    with pytest.raises(ValueError):
        installer().rollback(root)
    assert pending.is_symlink() or pending.is_dir()
    assert (root / "venv").resolve() == active
    assert not (root / "previous-venv").is_symlink()


def test_update_recovers_before_any_dependency_work(source, monkeypatch):
    project, root = source
    tools = installer()
    original = tools.install(project, root, sys.executable)
    active = root / "environments/source-next"
    active.mkdir()
    stop_during_switch(root, active, "after")
    monkeypatch.setenv("PATH", "/nonexistent")
    with pytest.raises(FileNotFoundError):
        tools.install(project, root, sys.executable)
    assert (root / "venv").resolve() == active
    assert (root / "previous-venv").resolve() == original
    assert not (root / ".previous-venv.pending").is_symlink()


@pytest.mark.parametrize("name", ["venv", "environments", "previous-venv"])
def test_external_environment_links_are_rejected_before_validation(tmp_path, name):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "installation"
    root.mkdir()
    link = root / name
    link.symlink_to(outside)
    with pytest.raises(ValueError, match="local directory|environment target"):
        installer().rollback(root)
    assert link.readlink() == outside
    assert not list(outside.iterdir())


def test_prune_preserves_sessions_and_rollback(source, monkeypatch, capsys):
    from type_as_you_speak import cli

    tools = installer()
    project, root = source
    old, previous, active = [
        tools.install(project, root, sys.executable) for _ in range(3)
    ]
    outside = root / "models"
    outside.mkdir()
    (old / "models").symlink_to(outside)
    alias = root.parent / "alias"
    alias.symlink_to(root)
    tools.prune(alias)
    assert f"Would remove {old.name}" in capsys.readouterr().out
    assert old.is_dir()

    def while_running(_args):
        tools.prune(alias, apply=True)
        assert old.is_dir()
        assert "in use" in capsys.readouterr().out
        return 0

    with monkeypatch.context() as patch:
        patch.setattr(sys, "prefix", str(old))
        patch.setattr(cli, "cmd_monitor", while_running)
        assert cli.main(["monitor"]) == 0
    tools.prune(alias, apply=True)
    assert not old.exists()
    assert outside.is_dir()
    assert (root / "venv").resolve() == active
    assert (root / "previous-venv").resolve() == previous
    tools.rollback(root)
    assert (root / "venv").resolve() == previous
    assert version(previous) == "tays Dictation 1.0.0"


@pytest.fixture
def generations(tmp_path):
    root = tmp_path / "source install"
    for name in ("active", "previous", "retired"):
        directory = root / "environments" / f"source-{name}"
        directory.mkdir(parents=True)
        (directory / ".tays-source-v1").write_text(directory.name)
    (root / "venv").symlink_to(root / "environments/source-active")
    (root / "previous-venv").symlink_to(root / "environments/source-previous")
    return root, root / "environments/source-retired"


@pytest.mark.parametrize(
    "kind", ["legacy", "unmarked", "mismatch", "linked", "marker-link"]
)
def test_prune_ignores_unmanaged_directories(generations, kind):
    root, old = generations
    marker = old / ".tays-source-v1"
    if kind == "legacy":
        old = old.rename(old.with_name("legacy-old"))
        (old / marker.name).write_text(old.name)
    elif kind == "unmarked":
        marker.unlink()
    elif kind == "mismatch":
        marker.write_text("source-other")
    elif kind == "linked":
        old.symlink_to(old.rename(root / "elsewhere"))
    else:
        marker.symlink_to(marker.rename(root / "elsewhere"))
    installer().prune(root, apply=True)
    assert old.is_dir()


@pytest.mark.parametrize(
    "kind", ["pending", "missing", "external", "dangling", "indirect"]
)
def test_prune_rejects_ambiguous_activation(generations, kind):
    root, old = generations
    previous = root / "previous-venv"
    if kind == "pending":
        (root / ".previous-venv.pending").symlink_to(old)
    else:
        previous.unlink()
        if kind == "external":
            previous.symlink_to(root.parent)
        elif kind == "dangling":
            previous.symlink_to(old.parent / "missing")
        elif kind == "indirect":
            previous.symlink_to(root / "venv")
    with pytest.raises(ValueError):
        installer().prune(root, apply=True)
    assert old.is_dir()
    assert (root / ".previous-venv.pending").is_symlink() == (kind == "pending")


@pytest.mark.parametrize("nested", [False, True])
def test_prune_skips_bind_mounts(generations, nested):
    root, old = generations
    tools = installer()
    tools.MOUNTINFO = root / "mountinfo"
    target = old / "lib" if nested else old
    escaped = str(target).replace(" ", r"\040")
    tools.MOUNTINFO.write_text(f"36 35 98:0 /data {escaped} rw - ext4 /dev/root rw\n")
    tools.prune(root, apply=True)
    assert old.is_dir()


def test_missing_mount_table_prevents_pruning(generations):
    root, old = generations
    tools = installer()
    tools.MOUNTINFO = root / "missing"
    with pytest.raises(FileNotFoundError):
        tools.prune(root, apply=True)
    assert old.is_dir()


def test_child_cannot_start_during_or_after_pruning(generations, monkeypatch, capsys):
    import fcntl
    from type_as_you_speak import cli

    root, old = generations
    (root / ".install.lock").touch()
    monkeypatch.setattr(sys, "prefix", str(old))
    monkeypatch.setattr(
        cli, "cmd_monitor", lambda _: pytest.fail("ran from retired environment")
    )
    marker = old / ".tays-source-v1"
    with marker.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert cli.main(["monitor"]) == 1
    marker.unlink()
    assert cli.main(["monitor"]) == 1
    assert capsys.readouterr().err.count("Cannot lock") == 2
