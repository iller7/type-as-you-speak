"""Installer argument errors must stop before downloads or desktop changes."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "arguments",
    [
        ["--unknown"],
        ["--apply"],
        ["--prune", "--cpu"],
        ["--prune", "--rollback"],
        ["--prune", "--no-daemon"],
        ["--cpu", "--cuda"],
        ["--cuda", "--cpu"],
    ],
)
def test_bad_arguments_have_no_installation_side_effects(tmp_path, arguments):
    commands = tmp_path / "bin"
    commands.mkdir()
    uname = commands / "uname"
    uname.write_text("#!/bin/sh\necho Linux\n")
    uname.chmod(0o755)
    target = tmp_path / "installation"
    result = subprocess.run(
        ["bash", str(ROOT / "install.sh"), *arguments],
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(target),
            "PATH": f"{commands}:{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 2
    assert not target.exists()
    assert not (tmp_path / ".config").exists()


@pytest.mark.parametrize(
    ("profile", "architecture"), [("--cpu", "x86_64"), (None, "aarch64")]
)
def test_cpu_profiles_leave_daemon_and_gpu_untouched(tmp_path, profile, architecture):
    commands = tmp_path / "bin"
    commands.mkdir()
    for name in ("uname", "ffmpeg", "pactl", "ydotool", "wl-copy", "notify-send"):
        command = commands / name
        command.write_text("#!/bin/sh\necho Linux\n")
        command.chmod(0o755)
    (commands / "uname").write_text(
        f'#!/bin/sh\nif [ "$1" = -m ]; then echo {architecture}; else echo Linux; fi\n'
    )
    nvidia = commands / "nvidia-smi"
    nvidia.write_text(f"#!/bin/sh\ntouch '{tmp_path}/gpu-was-probed'\nexit 0\n")
    nvidia.chmod(0o755)
    systemctl = commands / "systemctl"
    systemctl.write_text(f"#!/bin/sh\ntouch '{tmp_path}/daemon-was-touched'\nexit 1\n")
    systemctl.chmod(0o755)
    python = commands / "python3.14"
    python.write_text("""#!/bin/sh
if [ "$1" = -c ]; then
  echo 3.14
elif [ "$1" = -I ]; then
  echo 'type-as-you-speak synthetic'
else
  mkdir -p "$TAYS_HOME/venv/bin"
  printf '%s\\n' "$@" > "$TAYS_HOME/profile-arguments"
  ln -s "$0" "$TAYS_HOME/venv/bin/python"
  printf '#!/bin/sh\\necho synthetic\\n' > "$TAYS_HOME/tays"
  chmod +x "$TAYS_HOME/tays"
fi
""")
    python.chmod(0o755)
    result = subprocess.run(
        [
            "bash",
            str(ROOT / "install.sh"),
            *([profile] if profile else []),
            "--no-daemon",
        ],
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": f"{commands}:{os.environ['PATH']}",
            "WAYLAND_DISPLAY": "synthetic",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "daemon-was-touched").exists()
    assert not (tmp_path / "gpu-was-probed").exists()
    assert "--cuda" not in (tmp_path / "installation/profile-arguments").read_text()
    config = tmp_path / ".config/type-as-you-speak/config.toml"
    assert config.is_file()
    assert config.stat().st_mode & 0o777 == 0o600


def test_installer_writes_the_desktop_menu_entry_and_icon(tmp_path):
    """The source route installs the app menu entry (issue #269): it opens
    the Monitor window through the absolute launcher path, and its icon is
    the canonical coral one under the bare theme name (the applet's state
    icons carry -idle/-active names, so they never collide)."""
    commands = _fake_installer_environment(tmp_path)
    result = subprocess.run(
        ["bash", str(ROOT / "install.sh"), "--no-daemon"],
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": f"{commands}:{os.environ['PATH']}",
            "WAYLAND_DISPLAY": "synthetic",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    tray = tmp_path / ".config/autostart/type-as-you-speak-tray.desktop"
    assert f'Exec="{tmp_path}/.local/bin/tays" tray --detach' in tray.read_text()
    assert "desktop menu entry" in result.stdout
    entry = tmp_path / ".local/share/applications/type-as-you-speak.desktop"
    text = entry.read_text()
    assert f"Exec={tmp_path}/.local/bin/tays monitor" in text
    assert "Icon=type-as-you-speak" in text
    icon = tmp_path / ".local/share/icons/hicolor/scalable/apps/type-as-you-speak.svg"
    assert (
        icon.read_bytes()
        == (ROOT / "src/type_as_you_speak/icons/type-as-you-speak.svg").read_bytes()
    )


def _fake_installer_environment(tmp_path):
    """The synthetic environment install.sh's harness tests share: stub OS
    tools plus a fake python3.14 that fakes the locked-environment build."""
    commands = tmp_path / "bin"
    commands.mkdir()
    for name in ("uname", "ffmpeg", "pactl", "ydotool", "wl-copy", "notify-send"):
        command = commands / name
        command.write_text("#!/bin/sh\necho Linux\n")
        command.chmod(0o755)
    python = commands / "python3.14"
    python.write_text("""#!/bin/sh
if [ "$1" = -c ]; then
  echo 3.14
elif [ "$1" = -I ]; then
  echo 'type-as-you-speak synthetic'
else
  mkdir -p "$TAYS_HOME/venv/bin"
  ln -s "$0" "$TAYS_HOME/venv/bin/python"
  printf '#!/bin/sh\\necho synthetic\\n' > "$TAYS_HOME/tays"
  chmod +x "$TAYS_HOME/tays"
fi
""")
    python.chmod(0o755)
    return commands


def test_piped_installer_bootstraps_the_latest_release(tmp_path):
    """`curl … | bash` with no repo tree beside the script (issue #270):
    resolve the latest release through GitHub's redirect, fetch its tarball
    from github.com, and run the installer from the extracted tree — the
    flags included."""
    commands = _fake_installer_environment(tmp_path)
    # A synthetic release tarball shaped like GitHub's (one top-level
    # directory), carrying the real installer plus the tree files it reads,
    # so the child run is the real installer from a real tree.
    tree = tmp_path / "type-as-you-speak-9.9.9"
    (tree / "scripts").mkdir(parents=True)
    (tree / "data").mkdir()
    (tree / "src/type_as_you_speak/icons").mkdir(parents=True)
    (tree / "config").mkdir()
    shutil.copy2(ROOT / "install.sh", tree / "install.sh")
    (tree / "scripts" / "install-source.py").write_text("# stub\n")
    shutil.copy2(
        ROOT / "data/type-as-you-speak.desktop",
        tree / "data/type-as-you-speak.desktop",
    )
    shutil.copy2(
        ROOT / "src/type_as_you_speak/icons/type-as-you-speak.svg",
        tree / "src/type_as_you_speak/icons/type-as-you-speak.svg",
    )
    (tree / "config" / "default.toml").write_text("model_name = 'small.en'\n")
    tarball = tmp_path / "release.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(tarball), "-C", str(tmp_path), tree.name],
        check=True,
        capture_output=True,
        timeout=15,
    )
    curl = commands / "curl"
    curl.write_text(f"""#!/bin/sh
echo "curl $*" >> "{tmp_path}/curl.log"
case "$*" in
  *releases/latest*)
    echo "https://github.com/iller7/type-as-you-speak/releases/tag/v9.9.9" ;;
  *archive/refs/tags*)
    cat "{tarball}" ;;
esac
""")
    curl.chmod(0o755)
    result = subprocess.run(
        ["bash", "-s", "--", "--no-daemon"],
        input=(ROOT / "install.sh").read_text(),
        cwd=str(tmp_path),  # nowhere near a repo tree — the bootstrap must fire
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": f"{commands}:{os.environ['PATH']}",
            "WAYLAND_DISPLAY": "synthetic",
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "bootstrapping the latest release" in result.stdout
    log = (tmp_path / "curl.log").read_text()
    assert "releases/latest" in log
    assert "archive/refs/tags/v9.9.9.tar.gz" in log, (
        "the resolved tag names the tarball"
    )
    assert "desktop menu entry" in result.stdout
    entry = tmp_path / ".local/share/applications/type-as-you-speak.desktop"
    assert entry.is_file(), "the run from the tarball completed the install"


def test_bootstrap_stops_when_the_latest_release_cannot_be_resolved(tmp_path):
    """A redirect that names no release tag must stop with a clear message —
    never install from a half-resolved state (issue #270)."""
    commands = _fake_installer_environment(tmp_path)
    curl = commands / "curl"
    curl.write_text("#!/bin/sh\necho 'https://github.com/iller7/type-as-you-speak'\n")
    curl.chmod(0o755)
    result = subprocess.run(
        ["bash", "-s"],
        input=(ROOT / "install.sh").read_text(),
        cwd=str(tmp_path),
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": f"{commands}:{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert "Could not resolve the latest release tag" in result.stdout
    assert not (tmp_path / "installation").exists()


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("legacy", "Could not verify ydotool type"),
        ("custom", "Configured YDOTOOL_SOCKET is unreachable"),
        ("ready", "daemon socket is reachable"),
        ("ydotool", "daemon socket is reachable"),
        ("ydotoold", "daemon socket is reachable"),
        ("inactive", "Could not verify the daemon socket"),
        ("offline", "Could not verify the daemon socket"),
        ("fallback", "daemon socket is reachable"),
    ],
)
def test_installer_checks_session_before_enabling_a_service(tmp_path, mode, expected):
    commands = _fake_installer_environment(tmp_path)
    python = commands / "python3.14"
    python.write_text(
        python.read_text().replace(
            'elif [ "$1" = -I ]; then',
            """elif [ "$3" = type_as_you_speak.input_tools ]; then
  if [ "$4" = client ]; then
    [ "$MODE" != legacy ]
  else
    if [ "$MODE" = fallback ] && [ -f "$HOME/started" ] && [ ! -f "$HOME/delay" ]; then
      touch "$HOME/delay"
      exit 1
    fi
    [ "$MODE" = ready ] || [ -f "$HOME/started" ]
  fi
elif [ "$1" = -I ]; then""",
        )
    )
    systemctl = commands / "systemctl"
    systemctl.write_text("""#!/bin/sh
echo "$@" >> "$HOME/services"
case "$*" in
  "--user show --property=LoadState --value "*)
    [ "$MODE" != offline ] || exit 1
    if [ "$5" = "$MODE.service" ] || [ "$MODE" = inactive ]; then
      echo loaded
    else
      echo not-found
    fi ;;
  "--user daemon-reload") exit 0 ;;
  "--user enable --now $MODE.service") touch "$HOME/started" ;;
  "--user enable --now ydotoold.service")
    if [ "$MODE" = fallback ]; then touch "$HOME/started"; fi ;;
  *) exit 1 ;;
esac
""")
    daemon = commands / "ydotoold"
    daemon.write_text("#!/bin/sh\nexit 1\n")
    daemon.chmod(0o755)
    systemctl.chmod(0o755)
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "TAYS_HOME": str(tmp_path / "installation"),
        "PATH": f"{commands}:{os.environ['PATH']}",
        "MODE": mode,
        "WAYLAND_DISPLAY": "synthetic",
    }
    env.pop("YDOTOOL_SOCKET", None)
    if mode == "custom":
        env["YDOTOOL_SOCKET"] = "synthetic"
    result = subprocess.run(
        ["bash", str(ROOT / "install.sh"), "--cpu"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert expected in result.stdout
    assert (tmp_path / "services").exists() == (
        mode not in {"legacy", "custom", "ready"}
    )
    unit = tmp_path / ".config/systemd/user/ydotoold.service"
    if mode == "fallback":
        assert f"ExecStart={daemon}" in unit.read_text()
        assert "WantedBy=graphical.target" in unit.read_text()
        assert (tmp_path / "delay").exists()
    else:
        assert not unit.exists()
