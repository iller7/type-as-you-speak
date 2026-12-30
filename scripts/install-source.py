"""Install a locked source snapshot without changing the working environment on failure."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import platform
import re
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
        if (root / "environments").is_symlink():
            raise ValueError("Source environments must use a local directory")
        current = root / "venv"
        if current.is_symlink():
            check_target(root, current.resolve())
        previous = root / "previous-venv"
        if previous.exists() and not previous.is_symlink():
            raise ValueError("Existing previous-venv must be an environment symlink")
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
    if not result.startswith("tays Dictation ") or (
        expected is not None and result != f"tays Dictation {expected}"
    ):
        raise ValueError("Installed application version does not match the source")
    subprocess.run(
        command + ["--help"],
        env=child_environment(),
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=30,
    )


def check_target(root, target):
    """Require a direct child of the managed environment directory."""
    if (
        target.parent != root / "environments"
        or target.name == ".."
        or target.is_symlink()
    ):
        raise ValueError("Invalid source environment target")


def recover_activation(root, *, rolling_back=False):
    """Reconcile a stopped switch under the install lock. Return whether rollback is done."""
    current = root / "venv"
    previous = root / "previous-venv"
    pending = root / ".previous-venv.pending"
    if not pending.is_symlink():
        if pending.exists():
            raise ValueError("Unexpected pending environment file")
        return False

    outgoing = pending.readlink()
    check_target(root, outgoing)
    if not current.is_symlink():
        if outgoing.name.startswith("legacy-"):
            if current.is_dir() and not outgoing.exists():
                # Stopped before moving the original directory.
                pending.unlink()
                return False
            if not current.exists() and outgoing.is_dir():
                # The directory moved but the new venv link was never published.
                if rolling_back:
                    validate(outgoing)
                os.replace(pending, current)
                return True
        raise ValueError("Cannot recover an ambiguous source installation")

    active = current.resolve()
    if not active.is_dir() or not outgoing.is_dir():
        raise ValueError("Cannot recover a missing source environment")
    if active == outgoing:
        # No activation occurred. The old rollback link is still correct.
        pending.unlink()
        return False

    # A rollback switched to the existing predecessor. Retrying it must not switch back.
    rolled_back = previous.is_symlink() and previous.resolve() == active
    if rolling_back and rolled_back:
        validate(active)
    os.replace(pending, previous)
    return rolled_back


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
    # Stage the outgoing target before any moves. Publishing venv is the commit point.
    pending = root / ".previous-venv.pending"
    staged = previous is not None and previous != candidate
    if staged:
        pending.symlink_to(previous)
    try:
        if legacy is not None:
            current.rename(legacy)
        replace_link(current, candidate)
        if staged:
            os.replace(pending, previous_link)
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
        if staged:
            pending.unlink(missing_ok=True)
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
    works after install.sh. Staged as a symlink to the checkout's page
    (issue #983), so the manual tracks a rolling checkout instead of
    freezing a copy that drifts on every pull. The curl bootstrap runs
    from an mktemp tree it deletes on exit, so TAYS_BOOTSTRAP=1 keeps the
    plain copy - a symlink there would dangle. A checkout moved after
    install leaves a dangling entry man-db skips. Deliberately outside
    install(): the environment is the function, the page is documentation
    - a staging failure warns and moves on instead of rolling back a
    working install."""
    source = Path(project) / "man" / "tays.1"
    if not source.is_file():
        return
    # The XDG spec ignores empty and relative values; mirror it here (the
    # package's xdg.xdg_base helper is unavailable to this standalone
    # script) so the man page never lands under the working directory.
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if not xdg.startswith("/"):
        xdg = str(Path.home() / ".local" / "share")
    target = Path(xdg) / "man" / "man1" / "tays.1"
    transient_source = os.environ.get("TAYS_BOOTSTRAP", "").strip() == "1"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # An earlier install may have staged a plain copy (pre-#983);
        # re-staging replaces it so the route's semantics always win.
        target.unlink(missing_ok=True)
        if transient_source:
            shutil.copyfile(source, target)
        else:
            os.symlink(source.resolve(), target)
    except OSError as e:
        print(
            f"Warning: could not install the manual page ({target}): {e}",
            file=sys.stderr,
        )


def install_completions(project):
    """Stage the opt-in shell completions with the source install too
    (issue #531): bash-completion reads
    ~/.local/share/bash-completion/completions by default, and the zsh
    script mirrors the system site-functions directory under the same XDG
    data home (zsh needs that directory on $fpath - the usage guide says
    how). Deliberately outside install(): the environment is the function,
    the completions are opt-in shell glue - a copy failure warns and moves
    on instead of rolling back a working install."""
    # The XDG spec ignores empty and relative values; mirror it here (the
    # package's xdg.xdg_base helper is unavailable to this standalone
    # script) so completions never land under the working directory.
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if not xdg.startswith("/"):
        xdg = str(Path.home() / ".local" / "share")
    staged = (
        (
            Path(project) / "completions" / "tays.bash",
            Path(xdg) / "bash-completion" / "completions" / "tays",
        ),
        (
            Path(project) / "completions" / "_tays",
            Path(xdg) / "zsh" / "site-functions" / "_tays",
        ),
    )
    for source, target in staged:
        if not source.is_file():
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        except OSError as e:
            print(
                f"Warning: could not install the shell completions ({target}): {e}",
                file=sys.stderr,
            )


def install(project, root, python, cuda=False):
    project, root = project.resolve(), root.resolve()
    with installation_lock(root):
        recover_activation(root)
        result = subprocess.check_output(
            ["uv", "--version"], text=True, timeout=30
        ).strip()
        # 'uv --version' -> "uv 0.9.0" (or "uv 0.14.0 (x86_64-...)")
        tokens = result.split()
        if len(tokens) < 2 or tokens[0] != "uv":
            raise ValueError(f"Could not determine uv version from: {result!r}")
        if _version_tuple(tokens[1]) < _version_tuple(MIN_UV_VERSION):
            raise ValueError(
                f"uv {tokens[1]} is too old for a source install — uv "
                f"{MIN_UV_VERSION} or later is required. Upgrade uv and retry."
            )
        project_meta = tomllib.loads((project / "pyproject.toml").read_text())[
            "project"
        ]
        expected = project_meta["version"]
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
            project_meta["name"],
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
            with (candidate / ".tays-source-v1").open("x") as marker:
                marker.write(candidate.name)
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


MOUNTINFO = Path("/proc/self/mountinfo") if sys.platform == "linux" else None


def mount_points():
    """Linux mountinfo field five includes bind mounts that is_mount() can miss."""
    if MOUNTINFO is None:  # Non-Linux test hosts. The installer CLI requires Linux.
        return set()
    mounts = set()
    with MOUNTINFO.open("rb") as table:
        for line in table:
            fields = line.split(b" ", 5)
            if len(fields) != 6 or not fields[4].startswith(b"/"):
                raise ValueError("Cannot verify mounted directories")
            path = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), fields[4])
            mounts.add(Path(os.fsdecode(path)))
    if not mounts:
        raise ValueError("Cannot verify mounted directories")
    return mounts


def prune(root, *, apply=False):
    """Keep both switch targets and every generation still held by a running command."""
    root = root.resolve(strict=True)
    if not shutil.rmtree.avoids_symlink_attacks:
        raise ValueError("Safe environment removal is unavailable on this system")
    with installation_lock(root):
        if os.path.lexists(root / ".previous-venv.pending"):
            raise ValueError("Finish the interrupted update or rollback before pruning")
        keep = set()
        for link in (root / "venv", root / "previous-venv"):
            if not link.is_symlink() or not link.is_dir():
                raise ValueError("Pruning requires active and rollback environments")
            target = link.readlink()
            check_target(root, target)
            keep.add(target)
        if len(keep) != 2:
            raise ValueError("Ambiguous active and rollback environments")

        mounts = mount_points()
        count = 0
        for candidate in sorted((root / "environments").glob("source-*")):
            if (
                candidate in keep
                or candidate.is_symlink()
                or not candidate.is_dir()
                or any(mount.is_relative_to(candidate) for mount in mounts)
            ):
                continue
            marker = candidate / ".tays-source-v1"
            if marker.is_symlink() or not marker.is_file():
                continue
            with marker.open("rb") as lock:
                if lock.read(256) != os.fsencode(candidate.name):
                    continue
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    print(f"Skipping {candidate.name} (in use)")
                    continue
                count += 1
                if apply:
                    shutil.rmtree(candidate)
                    print(f"Removed {candidate.name}")
                else:
                    print(f"Would remove {candidate.name}")
        if not count:
            print("No unused managed environments to remove.")
        elif not apply:
            print(
                "Preview only. Run ./install.sh --prune --apply to remove unused environments."
            )


def rollback(root):
    root = root.resolve()
    with installation_lock(root):
        if recover_activation(root, rolling_back=True):
            return
        previous = root / "previous-venv"
        if not previous.is_symlink() or not previous.is_dir():
            raise ValueError("No previous source environment is available")
        candidate = previous.resolve()
        check_target(root, candidate)
        validate(candidate)
        activate(root, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--project", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--install-root", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cuda", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    mode.add_argument("--prune", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply and not args.prune:
        parser.error("--apply requires --prune")
    if sys.platform != "linux":
        parser.error("Source installation requires Linux")
    try:
        if args.prune:
            prune(args.install_root, apply=args.apply)
        elif args.rollback:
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
                    "Source installation supports Python 3.11–3.14 (the locked ONNX Runtime has no Python 3.15 wheel yet). On Fedora 45, install the native RPM for Python 3.15."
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
            install_completions(args.project)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Source installation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
