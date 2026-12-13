"""Install a locked source snapshot without changing the working environment on failure."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import uuid

# Minimum supported uv. This is a low, honest floor — NOT an exact pin: users
# and developers should be free to use their own toolchain. The floor is chosen
# for a concrete reason, not arbitrarily: the installer's `uv sync` command uses
# --no-managed-python (added in uv 0.6.8) along with --no-default-groups and
# --reinstall-package (added in the 0.5.x line), and 0.9.0 (Oct 2025) comfortably
# predates all of them. Anything older than that may lack those flags, so 0.9.0
# is the lowest floor we can honestly stand behind; anything 0.9.0 or newer
# works. CI and the QA goldens separately pin a specific current uv for
# reproducibility.
MIN_UV_VERSION = "0.9.0"


def _version_tuple(text):
    """Parse a dotted version like '0.13.9' into a comparable (major, minor, patch)."""
    parts = []
    for piece in str(text).split(".")[:3]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def child_environment():
    return {
        key: value
        for key, value in os.environ.items()
        if key
        not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "GH_TOKEN", "GITHUB_TOKEN"}
    }


@contextmanager
def installation_lock(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def replace_link(path, target):
    temporary = path.with_name(f".link-{uuid.uuid4().hex}")
    try:
        temporary.symlink_to(target)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def validate(environment, expected=None):
    command = [str(environment / "bin/python"), "-I", "-m", "type_as_you_speak"]
    result = subprocess.check_output(
        command + ["--version"], env=child_environment(), text=True, timeout=30
    ).strip()
    if not result.startswith("type-as-you-speak ") or (
        expected is not None and result != f"type-as-you-speak {expected}"
    ):
        raise ValueError("Installed application version does not match the source")
    subprocess.run(
        command + ["--help"],
        env=child_environment(),
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=30,
    )


def activate(root, candidate):
    current, previous_link = root / "venv", root / "previous-venv"
    current_link = current.readlink() if current.is_symlink() else None
    previous_link_target = (
        previous_link.readlink() if previous_link.is_symlink() else None
    )
    is_legacy = current.exists() and not current.is_symlink()
    if is_legacy and not current.is_dir():
        raise ValueError("Existing venv must be a directory or environment symlink")
    legacy = root / "environments" / f"legacy-{uuid.uuid4().hex}" if is_legacy else None
    previous = current.resolve() if current_link is not None else legacy
    try:
        if legacy is not None:
            current.rename(legacy)
        # Record recovery before the commit point, so a committed environment has a predecessor.
        if previous is not None and previous != candidate:
            replace_link(previous_link, previous)
        replace_link(current, candidate)
    except BaseException:
        if legacy is not None and legacy.exists():
            if current.is_symlink():
                current.unlink()
            legacy.rename(current)
        elif current_link is not None:
            if not current.is_symlink() or current.readlink() != current_link:
                replace_link(current, current_link)
        elif not is_legacy and current.is_symlink():
            current.unlink()
        if previous_link_target is not None:
            if (
                not previous_link.is_symlink()
                or previous_link.readlink() != previous_link_target
            ):
                replace_link(previous_link, previous_link_target)
        elif previous_link.is_symlink():
            previous_link.unlink()
        raise


def write_launchers(root, environment, cuda, child_env):
    python = environment / "bin/python"
    prefix = "#!/bin/sh\n"
    if cuda:
        purelib = Path(
            subprocess.check_output(
                [
                    str(python),
                    "-Ic",
                    'import sysconfig; print(sysconfig.get_path("purelib"))',
                ],
                env=child_env,
                text=True,
                timeout=30,
            ).strip()
        )
        libraries = [
            purelib / "nvidia" / name / "lib"
            for name in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc")
        ]
        if not all(path.is_dir() for path in libraries):
            raise ValueError("Locked CUDA runtime libraries are missing")
        prefix += (
            "export LD_LIBRARY_PATH="
            + shlex.quote(":".join(map(str, libraries)))
            + '"${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
        )
    launcher = environment / "bin/tays-launcher"
    launcher.write_text(
        prefix + f'exec {shlex.quote(str(python))} -I -m type_as_you_speak "$@"\n'
    )
    launcher.chmod(0o755)
    # This stable launcher also supports the original editable venv when rolling back.
    text = (
        "#!/bin/sh\n"
        + f"environment={shlex.quote(str(root / 'venv'))}\n"
        + """if [ -x "$environment/bin/tays-launcher" ]; then
  exec "$environment/bin/tays-launcher" "$@"
fi
exec "$environment/bin/python" -I -m type_as_you_speak "$@"
"""
    )
    temporary = root / f".launcher-{uuid.uuid4().hex}"
    try:
        temporary.write_text(text)
        temporary.chmod(0o755)
        os.replace(temporary, root / "tays")
    finally:
        temporary.unlink(missing_ok=True)


def install_man_page(project):
    """Ship the manual page with the source install too (issue #248):
    ~/.local/share/man is on man-db's default search path, so `man tays`
    works after install.sh. Deliberately outside install(): the environment
    is the function, the page is documentation - a copy failure warns and
    moves on instead of rolling back a working install."""
    source = Path(project) / "man" / "tays.1"
    if not source.is_file():
        return
    xdg = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    target = Path(xdg) / "man" / "man1" / "tays.1"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    except OSError as e:
        print(
            f"Warning: could not install the manual page ({target}): {e}",
            file=sys.stderr,
        )


def install(project, root, python, cuda=False):
    project, root = project.resolve(), root.resolve()
    with installation_lock(root):
        if (root / "previous-venv").exists() and not (
            root / "previous-venv"
        ).is_symlink():
            raise ValueError("Existing previous-venv must be an environment symlink")
        result = subprocess.check_output(
            ["uv", "--version"], text=True, timeout=30
        ).strip()
        # 'uv --version' -> "uv 0.9.0" (or "uv 0.13.15 (x86_64-...)")
        tokens = result.split()
        if len(tokens) < 2 or tokens[0] != "uv":
            raise ValueError(f"Could not determine uv version from: {result!r}")
        if _version_tuple(tokens[1]) < _version_tuple(MIN_UV_VERSION):
            raise ValueError(
                f"uv {tokens[1]} is too old for a source install — uv "
                f"{MIN_UV_VERSION} or later is required. Upgrade uv and retry."
            )
        expected = tomllib.loads((project / "pyproject.toml").read_text())["project"][
            "version"
        ]
        environments = root / "environments"
        environments.mkdir(exist_ok=True, mode=0o700)
        candidate = Path(tempfile.mkdtemp(prefix="source-", dir=environments))
        child_env = child_environment()
        child_env.update(
            UV_PROJECT_ENVIRONMENT=str(candidate), UV_PYTHON_DOWNLOADS="never"
        )
        command = [
            "uv",
            "sync",
            "--locked",
            "--no-default-groups",
            "--no-editable",
            "--reinstall-package",
            "type-as-you-speak",
            "--extra",
            "gui",
            "--python",
            str(python),
            "--no-managed-python",
            "--no-python-downloads",
            "--project",
            str(project),
        ]
        if cuda:
            command += ["--extra", "cuda"]
        try:
            subprocess.run(command, env=child_env, check=True, timeout=900)
            subprocess.run(
                ["uv", "pip", "check", "--python", str(candidate / "bin/python")],
                env=child_env,
                check=True,
                timeout=60,
            )
            validate(candidate, expected)
            write_launchers(root, candidate, cuda, child_env)
            activate(root, candidate)
        except BaseException:
            if (root / "venv").is_symlink() and (root / "venv").resolve() == candidate:
                print(
                    "Validated environment activation completed; keeping the active environment",
                    file=sys.stderr,
                )
                return candidate
            shutil.rmtree(candidate)
            raise
        return candidate


def rollback(root):
    root = root.resolve()
    with installation_lock(root):
        previous = root / "previous-venv"
        if not previous.is_symlink() or not previous.is_dir():
            raise ValueError("No previous source environment is available")
        candidate = previous.resolve()
        validate(candidate)
        activate(root, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--install-root", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--cuda", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Source installation requires Linux")
    try:
        if args.rollback:
            rollback(args.install_root)
        else:
            version = json.loads(
                subprocess.check_output(
                    [
                        args.python,
                        "-Ic",
                        "import json,sys; print(json.dumps(list(sys.version_info[:2])))",
                    ],
                    text=True,
                    timeout=30,
                )
            )
            if not (3, 11) <= tuple(version) < (3, 15):
                raise ValueError(
                    "Source installation requires Python 3.11–3.14; use the native Fedora 45 RPM for Python 3.15"
                )
            if args.cuda and platform.machine() != "x86_64":
                raise ValueError(
                    "The locked CUDA source profile currently requires Linux x86-64; use --cpu on other architectures"
                )
            environment = install(
                args.project, args.install_root, args.python, args.cuda
            )
            print(f"Validated source environment: {environment}")
            install_man_page(args.project)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Source installation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
