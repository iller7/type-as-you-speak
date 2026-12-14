"""Installer argument errors must stop before downloads or desktop changes."""

import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "arguments", [["--unknown"], ["--cpu", "--cuda"], ["--cuda", "--cpu"]]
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
    the Monitor window through the absolute launcher path, and its icon
    resolves through the user's hicolor theme under its own name (the panel
    applet uses the bare app name for its state icons)."""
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
    assert "desktop menu entry" in result.stdout
    entry = tmp_path / ".local/share/applications/type-as-you-speak.desktop"
    text = entry.read_text()
    assert f"Exec={tmp_path}/.local/bin/tays monitor" in text
    assert "Icon=type-as-you-speak-app" in text
    icon = (
        tmp_path / ".local/share/icons/hicolor/scalable/apps/type-as-you-speak-app.svg"
    )
    assert icon.read_bytes() == (ROOT / "data/icons/type-as-you-speak.svg").read_bytes()
