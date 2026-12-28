"""Exercise native package transactions only inside a disposable test container."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

PACKAGE = "type-as-you-speak"
# Cold distro mirrors can take more than five minutes to supply native dependencies.
TRANSACTION_TIMEOUT = 900


def snapshot(home: Path) -> dict:
    return {
        path.relative_to(home): (
            hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file() and not path.is_symlink()
            else None,
            stat.S_IMODE(path.stat().st_mode),
            path.stat().st_uid,
            path.stat().st_gid,
        )
        for path in (home, *home.rglob("*"))
    }


def assert_preserved(home: Path, expected: dict) -> None:
    actual = snapshot(home)
    for name, metadata in expected.items():
        if (home / name).is_symlink() or actual.get(name) != metadata:
            raise ValueError(f"User data changed or disappeared: {name}")


def package_version(kind: str, path: Path) -> str:
    if kind == "deb":
        name, version = [
            subprocess.check_output(
                ["dpkg-deb", "--field", str(path), field], text=True, timeout=15
            ).strip()
            for field in ("Package", "Version")
        ]
    else:
        name, version = (
            subprocess.check_output(
                [
                    "rpm",
                    "--query",
                    "--package",
                    "--queryformat",
                    "%{NAME}\n%{VERSION}",
                    str(path),
                ],
                text=True,
                timeout=15,
            )
            .strip()
            .splitlines()
        )
    if name != PACKAGE or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Unexpected native package name or stable version")
    return version


def installed_version(kind: str) -> str | None:
    command = (
        ["dpkg-query", "--show", "--showformat=${Status}\n${Version}", PACKAGE]
        if kind == "deb"
        else ["rpm", "--query", "--queryformat", "%{VERSION}", PACKAGE]
    )
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    if result.returncode:
        return None
    values = result.stdout.strip().splitlines()
    if kind == "deb":
        return (
            values[1]
            if len(values) == 2 and values[0] == "install ok installed"
            else None
        )
    return result.stdout.strip()


def exercise(kind: str, previous: Path, candidate: Path, home: Path) -> None:
    for path in (previous, candidate):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected regular previous and candidate package files")
    old_version, new_version = (
        package_version(kind, path) for path in (previous, candidate)
    )
    if tuple(map(int, old_version.split("."))) >= tuple(
        map(int, new_version.split("."))
    ):
        raise ValueError("Previous package must be strictly older than the candidate")
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {"GH_TOKEN", "GITHUB_TOKEN", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}
    }
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_CACHE_HOME=str(home / ".cache"),
        XDG_DATA_HOME=str(home / ".local/share"),
        PYTHONDONTWRITEBYTECODE="1",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
    )

    def install(path, downgrade=False):
        command = (
            [
                "apt-get",
                "install",
                "-y",
                "--no-install-recommends",
                *(["--allow-downgrades"] if downgrade else []),
                str(path),
            ]
            if kind == "deb"
            else ["dnf", "downgrade" if downgrade else "install", "-y", str(path)]
        )
        subprocess.run(command, env=env, check=True, timeout=TRANSACTION_TIMEOUT)

    def assert_running(version):
        if installed_version(kind) != version:
            raise ValueError(
                "Installed package version differs from the expected transaction"
            )
        reported = subprocess.check_output(
            ["tays", "--version"], env=env, text=True, timeout=15
        ).strip()
        # Compare the version token, not the whole line: the product's
        # display name changes across releases (#749), and an upgrade check
        # spans that boundary — the previous package reports the old name
        # for the same version.
        if reported.split()[-1] != version:
            raise ValueError("Installed CLI version differs from the package database")
        subprocess.run(
            ["tays", "--help"],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=15,
        )

    print(f"Native lifecycle: {old_version} -> {new_version}", flush=True)
    install(previous)
    assert_running(old_version)
    fixtures = {
        ".config/type-as-you-speak/config.toml": b'strict_offline = true\nmodel_name = "tiny.en"\n',
        ".local/share/type-as-you-speak/keep.txt": b"public user-data fixture\n",
        ".cache/huggingface/hub/upgrade-fixture/keep.txt": b"public cache fixture; no model weights\n",
    }
    for name, content in fixtures.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o600)
    for path in (home, *home.rglob("*")):
        if path.is_dir():
            path.chmod(0o700)
        if os.geteuid() == 0:
            os.chown(path, 1000, 1000)
    expected = snapshot(home)
    install(candidate)
    assert_running(new_version)
    assert_preserved(home, expected)

    # Reject a damaged archive before unpacking; this is not a power-loss simulation.
    with tempfile.TemporaryDirectory(prefix="tays-invalid-package-") as temporary:
        damaged = Path(temporary) / f"damaged.{kind}"
        damaged.write_bytes(b"intentionally invalid package fixture\n")
        command = (
            ["dpkg", "--install", str(damaged)]
            if kind == "deb"
            else ["dnf", "install", "-y", str(damaged)]
        )
        if subprocess.run(command, env=env, timeout=60).returncode == 0:
            raise ValueError("Damaged package was unexpectedly accepted")
    assert_running(new_version)
    assert_preserved(home, expected)
    install(previous, downgrade=True)
    assert_running(old_version)
    assert_preserved(home, expected)
    install(candidate)
    assert_running(new_version)
    assert_preserved(home, expected)
    subprocess.run(
        ["apt-get" if kind == "deb" else "dnf", "remove", "-y", PACKAGE],
        env=env,
        check=True,
        timeout=120,
    )
    if installed_version(kind) is not None or shutil.which("tays") is not None:
        raise ValueError("Uninstall left the package or launcher installed")
    assert_preserved(home, expected)
    print(
        "Native lifecycle passed: upgrade, rejected archive, downgrade, recovery and uninstall; user files preserved",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("deb", "rpm"))
    parser.add_argument("previous", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    if (
        sys.platform != "linux"
        or os.geteuid() != 0
        or not Path("/run/tays-upgrade-test-container").is_file()
    ):
        parser.error("Run only in the dedicated package-upgrade container")
    try:
        with tempfile.TemporaryDirectory(
            prefix="tays-upgrade-home-", dir="/home"
        ) as temporary:
            exercise(
                args.kind,
                args.previous.resolve(),
                args.candidate.resolve(),
                Path(temporary),
            )
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Native lifecycle failed: {error}", file=sys.stderr)
        raise SystemExit(1)
