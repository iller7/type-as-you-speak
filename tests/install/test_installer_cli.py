"""Installer argument errors must stop before downloads or desktop changes."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")


@pytest.fixture(autouse=True)
def isolated_desktop(monkeypatch):
    # All subprocesses use a disposable HOME, including on machines with custom XDG settings.
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "TAYS_BOOTSTRAP"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REAL_PYTHON", sys.executable)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--unknown"],
        ["--apply"],
        ["--rollback", "--cpu"],
        ["--rollback", "--applet"],
        ["--rollback", "--gnome-extension"],
        ["--rollback", "--install-deps"],
        ["--prune", "--cpu"],
        ["--prune", "--rollback"],
        ["--prune", "--no-daemon"],
        ["--prune", "--install-deps"],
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
elif [ "$3" = type_as_you_speak.autostart ]; then
  exec "$REAL_PYTHON" "$@"
elif [ "$3" = type_as_you_speak.addons ]; then
  exec "$REAL_PYTHON" "$@"
elif [ "$1" = -I ]; then
  echo 'tays synthetic'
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
    assert f'Exec="{tmp_path}/.local/bin/tays" monitor' in text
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
if [ "$1" = "-" ]; then
  # Heredoc programs (install.sh's source-first wiring takeover): run the
  # real interpreter with the program on stdin.
  exec "$REAL_PYTHON" "$@"
elif [ "$1" = -c ]; then
  echo 3.14
elif [ "$3" = type_as_you_speak.autostart ]; then
  exec "$REAL_PYTHON" "$@"
elif [ "$3" = type_as_you_speak.addons ]; then
  exec "$REAL_PYTHON" "$@"
elif [ "$1" = -I ]; then
  echo 'tays synthetic'
else
  mkdir -p "$TAYS_HOME/venv/bin"
  ln -s "$0" "$TAYS_HOME/venv/bin/python"
  printf '#!/bin/sh\\necho synthetic\\n' > "$TAYS_HOME/tays"
  chmod +x "$TAYS_HOME/tays"
fi
""")
    python.chmod(0o755)
    return commands


def _dep_offer_environment(tmp_path, missing=("ffmpeg", "pactl")):
    """The fake installer environment with some required tools absent and the
    package managers stubbed: every manager/sudo call is logged, and a
    successful manager run creates the missing tools (issue #17 consent offer)."""
    commands = _fake_installer_environment(tmp_path)
    for name in missing:
        (commands / name).unlink()
    uv = commands / "uv"
    uv.write_text("#!/bin/sh\necho uv 0.9.0\n")
    uv.chmod(0o755)
    log = tmp_path / "pm-calls.log"
    provide = "".join(
        f"printf '#!/bin/sh\\necho Linux\\n' > '{commands}/{name}'\n"
        f"chmod +x '{commands}/{name}'\n"
        for name in missing
    )
    sudo = commands / "sudo"
    sudo.write_text(f'#!/bin/sh\necho "sudo: $*" >> "{log}"\nexec "$@"\n')
    sudo.chmod(0o755)
    for name in ("dnf", "apt-get"):
        manager = commands / name
        manager.write_text(f'#!/bin/sh\necho "{name}: $*" >> "{log}"\n{provide}')
        manager.chmod(0o755)
    return commands, log


def _installer_env(tmp_path, commands):
    # Only the stubs plus the few core tools install.sh needs — a host
    # ffmpeg/pactl must not leak into the synthetic environment. cat and
    # sh join for the #1006 uv stubs: the standalone installer's pipeline
    # runs its right half through sh, and the curl stand-in emits the
    # installer script through a quoted heredoc.
    core = tmp_path / "core"
    core.mkdir()
    for name in (
        "id",
        "awk",
        "readlink",
        "mkdir",
        "ln",
        "install",
        "chmod",
        "dirname",
        "rm",
        "cat",
        "sh",
    ):
        (core / name).symlink_to(shutil.which(name))
    return {
        **os.environ,
        "HOME": str(tmp_path),
        "TAYS_HOME": str(tmp_path / "installation"),
        "PATH": f"{commands}:{core}",
        "WAYLAND_DISPLAY": "synthetic",
    }


def test_missing_packages_print_the_exact_command_without_installing(tmp_path):
    """A non-interactive run never installs: it reports the exact distro
    command instead (issue #17 consent decision, 2026-12-21)."""
    commands, log = _dep_offer_environment(tmp_path)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ffmpeg missing" in result.stdout
    assert "dnf install -y ffmpeg-free pulseaudio-utils" in result.stdout
    assert not log.exists()


def test_install_deps_flag_runs_the_package_manager(tmp_path):
    """--install-deps is explicit consent for unattended runs: the installer
    drives the distro manager, then re-checks what the system offers."""
    commands, log = _dep_offer_environment(tmp_path)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon", "--install-deps"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text()
    assert "dnf: install -y ffmpeg-free pulseaudio-utils" in calls
    if os.geteuid() != 0:
        assert "sudo: dnf install -y ffmpeg-free pulseaudio-utils" in calls
    assert "ffmpeg is now available" in result.stdout
    assert "pactl is now available" in result.stdout


def test_uv_present_is_reported_with_its_version(tmp_path):
    """#997: the prerequisite list shows uv and its version — a visible ok
    line like every other tool — instead of passing silently."""
    commands, _log = _dep_offer_environment(tmp_path)  # plants a uv 0.9.0 stub
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "uv 0.9.0" in result.stdout


def test_missing_uv_is_offered_not_a_docs_dead_end(tmp_path):
    """#997: uv is a system tool the installer provides. With uv absent the
    installer offers the exact install command (consent), not a 'see the
    docs' dead-end; a non-interactive run only prints the command."""
    commands, log = _dep_offer_environment(tmp_path)
    (commands / "uv").unlink()  # uv absent
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    combined = result.stdout + result.stderr
    assert not log.exists()  # non-interactive: prints, installs nothing
    assert "dnf install -y uv" in combined
    assert (
        "see the source install docs (docs/install-source.md) for setup" not in combined
    )


def test_old_uv_reports_an_upgrade_not_a_silent_pass(tmp_path):
    """#997: the 0.9 floor is enforced. An old uv gets a clear 'too old'
    message + upgrade command, not a silent pass that fails obscurely later."""
    commands, log = _dep_offer_environment(tmp_path)
    uv = commands / "uv"
    uv.write_text("#!/bin/sh\necho uv 0.8.1\n")
    uv.chmod(0o755)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    combined = result.stdout + result.stderr
    assert "too old" in combined
    assert not log.exists()  # non-interactive: prints, installs nothing


def test_install_deps_flag_installs_missing_uv(tmp_path):
    """#997: --install-deps consents for uv too — the installer drives the
    distro manager, then re-checks before building (the package-offer
    contract, issue #17, applied to uv)."""
    commands, log = _dep_offer_environment(tmp_path, missing=())
    (commands / "uv").unlink()
    provide = (
        f"printf '#!/bin/sh\\necho uv 0.10.0\\n' > '{commands}/uv'\n"
        f"chmod +x '{commands}/uv'\n"
    )
    for name in ("dnf", "apt-get"):
        manager = commands / name
        manager.write_text(f'#!/bin/sh\necho "{name}: $*" >> "{log}"\n{provide}')
        manager.chmod(0o755)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon", "--install-deps"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text()
    assert "dnf: install -y uv" in calls
    if os.geteuid() != 0:
        assert "sudo: dnf install -y uv" in calls
    assert "uv missing" in result.stdout  # the report line that triggered it


@pytest.mark.parametrize(
    ("answer", "installs"),
    [(b"y\n", True), (b"\n", False)],
)
def test_terminal_prompt_asks_before_installing_uv(tmp_path, answer, installs):
    """#997: on a terminal the uv offer asks y/N and defaults to no. Yes
    installs uv and the build proceeds; the default declines — and because
    uv is a hard build requirement the installer then stops with the exact
    command instead of dead-ending on a docs pointer."""
    commands, log = _dep_offer_environment(tmp_path, missing=())
    (commands / "uv").unlink()
    provide = (
        f"printf '#!/bin/sh\\necho uv 0.10.0\\n' > '{commands}/uv'\n"
        f"chmod +x '{commands}/uv'\n"
    )
    for name in ("dnf", "apt-get"):
        manager = commands / name
        manager.write_text(f'#!/bin/sh\necho "{name}: $*" >> "{log}"\n{provide}')
        manager.chmod(0o755)
    output, code = _run_on_pty(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        _installer_env(tmp_path, commands),
        answer,
    )
    assert "Install uv 0.9 or later now?" in output
    assert "dnf install -y uv" in output
    calls = log.read_text() if log.exists() else ""
    if installs:
        assert code == 0, output
        assert "dnf: install -y uv" in calls
    else:
        assert code == 1, output
        assert "Skipped — install uv later with:" in output
        assert "dnf install -y uv" in output
        assert "still required" in output
        assert calls == ""


# ---- the apt-based uv offer (issue #1006) --------------------------------------


def _apt_uv_environment(tmp_path, archives_uv=False, with_pipx=True):
    """The apt-based installer environment: apt-get and apt-cache stubbed,
    no dnf stub — PM detection lands on apt-get — and uv absent from the
    prerequisite list. `archives_uv` flips the empirical archive check:
    exit 0 means the archive packages uv, 100 means it does not (the real
    apt-cache contract, verified on Ubuntu 26.10). `with_pipx` controls
    the fallback route; the pipx stub lands uv in ~/.local/bin like the
    real one. Every manager call is logged."""
    commands = _fake_installer_environment(tmp_path)
    log = tmp_path / "pm-calls.log"
    provide = (
        f"printf '#!/bin/sh\\necho uv 0.10.0\\n' > '{commands}/uv'\n"
        f"chmod +x '{commands}/uv'\n"
    )
    apt_get = commands / "apt-get"
    apt_get.write_text(f'#!/bin/sh\necho "apt-get: $*" >> "{log}"\n{provide}')
    apt_get.chmod(0o755)
    apt_cache = commands / "apt-cache"
    apt_cache.write_text(
        f'#!/bin/sh\necho "apt-cache: $*" >> "{log}"\n'
        f"exit {0 if archives_uv else 100}\n"
    )
    apt_cache.chmod(0o755)
    sudo = commands / "sudo"
    sudo.write_text(f'#!/bin/sh\necho "sudo: $*" >> "{log}"\nexec "$@"\n')
    sudo.chmod(0o755)
    if with_pipx:
        pipx = commands / "pipx"
        pipx.write_text(
            f'#!/bin/sh\necho "pipx: $*" >> "{log}"\n'
            'mkdir -p "$HOME/.local/bin"\n'
            "printf '#!/bin/sh\\necho uv 0.10.0\\n' > \"$HOME/.local/bin/uv\"\n"
            'chmod +x "$HOME/.local/bin/uv"\n'
        )
        pipx.chmod(0o755)
    else:
        # No pipx: the standalone route's stand-in. The stub never touches
        # the network — it emits the installer script the pipeline's sh
        # runs, landing uv in ~/.local/bin like the real one does.
        curl = commands / "curl"
        curl.write_text(
            f'#!/bin/sh\necho "curl: $*" >> "{log}"\n'
            "cat <<'INSTALLER'\n"
            "#!/bin/sh\n"
            'mkdir -p "$HOME/.local/bin"\n'
            "echo '#!/bin/sh' > \"$HOME/.local/bin/uv\"\n"
            "echo 'echo uv 0.10.0' >> \"$HOME/.local/bin/uv\"\n"
            'chmod +x "$HOME/.local/bin/uv"\n'
            "INSTALLER\n"
        )
        curl.chmod(0o755)
    return commands, log


def test_apt_without_uv_in_archives_offers_pipx_not_the_archive(tmp_path):
    """#1006: Ubuntu's LTS archives do not package uv, so on an apt system
    the offer must not be `apt-get install -y uv` — it offers the route
    that works, pipx where it exists. --install-deps consents: pipx runs,
    uv lands in ~/.local/bin, and the re-check passes — the PATH refresh
    makes the new uv visible — so the locked build proceeds."""
    commands, log = _apt_uv_environment(tmp_path)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon", "--install-deps"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Installing uv with --install-deps: pipx install uv" in result.stdout
    calls = log.read_text()
    assert "apt-cache: show uv" in calls  # the empirical check decided
    assert "pipx: install uv" in calls
    assert "apt-get: install -y uv" not in calls
    assert (tmp_path / ".local/bin/uv").is_file()


def test_apt_with_uv_in_archives_keeps_the_package_manager(tmp_path):
    """#1006's graceful degradation, pinned: when the archive does package
    uv (Ubuntu 26.10 does), the empirical check passes and the native
    package-manager command stays the offer — the fallback never runs."""
    commands, log = _apt_uv_environment(tmp_path, archives_uv=True)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon", "--install-deps"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text()
    assert "apt-get: install -y uv" in calls
    if os.geteuid() != 0:
        assert "sudo: apt-get install -y uv" in calls
    assert "pipx: install uv" not in calls


def test_apt_without_uv_or_pipx_offers_the_official_installer(tmp_path):
    """#1006: with no pipx either, the offer is uv's official standalone
    installer — the exact command its own docs publish. The stub stands in
    for the download (no network in tests): the pipeline's sh runs the
    emitted installer, uv lands in ~/.local/bin, the PATH refresh makes it
    visible to the re-check, and the locked build proceeds."""
    commands, log = _apt_uv_environment(tmp_path, with_pipx=False)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon", "--install-deps"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    offered = "Installing uv with --install-deps: curl -LsSf https://astral.sh/uv/install.sh | sh"
    assert offered in result.stdout
    calls = log.read_text()
    assert "curl: -LsSf https://astral.sh/uv/install.sh" in calls
    assert "apt-get: install -y uv" not in calls
    assert (tmp_path / ".local/bin/uv").is_file()


@pytest.mark.parametrize(("answer", "installs"), [(b"y\n", True), (b"\n", False)])
def test_apt_fallback_terminal_consent(tmp_path, answer, installs):
    """#1006 under #997's consent pattern on the fallback route: on a
    terminal the offer asks y/N and defaults to no. Yes installs through
    pipx and the build proceeds; the default stops with the exact command
    visible — the archive command is never offered."""
    commands, log = _apt_uv_environment(tmp_path)
    output, code = _run_on_pty(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        _installer_env(tmp_path, commands),
        answer,
    )
    assert "Install uv 0.9 or later now?" in output
    assert "  pipx install uv" in output
    assert "apt-get install -y uv" not in output
    calls = log.read_text() if log.exists() else ""
    if installs:
        assert code == 0, output
        assert "pipx: install uv" in calls
    else:
        assert code == 1, output
        assert "Skipped — install uv later with: pipx install uv" in output
        assert "still required" in output
        assert "pipx: install uv" not in calls


def test_apt_fallback_non_interactive_prints_the_command(tmp_path):
    """#1006 under #997: a non-interactive run never installs unprompted —
    it prints the exact fallback command (no pipx hint: that IS the offer)
    and stops with the hard requirement, uv still missing."""
    commands, log = _apt_uv_environment(tmp_path)
    result = subprocess.run(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        env=_installer_env(tmp_path, commands),
        capture_output=True,
        text=True,
        input="",
        timeout=15,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Install uv with: pipx install uv" in result.stdout
    assert "still required" in result.stdout
    calls = log.read_text() if log.exists() else ""
    assert "pipx: install uv" not in calls
    assert "apt-get: install -y uv" not in calls


def _run_on_pty(argv, env, feed):
    """Run argv attached to a pseudo-terminal and feed it `feed` once, so the
    installer's y/N prompt reads the answer. Returns (output, exit code)."""
    import pty

    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(argv[0], argv, env)
        os._exit(127)  # only reached when exec failed
    try:
        os.write(fd, feed)
    except OSError:
        pass
    chunks = []
    while True:
        try:
            data = os.read(fd, 65536)
        except OSError:
            break
        if not data:
            break
        chunks.append(data)
    _, status = os.waitpid(pid, 0)
    return b"".join(chunks).decode("utf-8", "replace"), os.waitstatus_to_exitcode(
        status
    )


@pytest.mark.parametrize(
    ("answer", "installs"),
    [(b"y\n", True), (b"n\n", False), (b"\n", False)],
)
def test_terminal_prompt_asks_before_installing(tmp_path, answer, installs):
    """On a terminal the offer asks y/N and defaults to no: declining keeps
    the install running and only prints the command (issue #17)."""
    commands, log = _dep_offer_environment(tmp_path)
    output, code = _run_on_pty(
        [BASH, str(ROOT / "install.sh"), "--no-daemon"],
        _installer_env(tmp_path, commands),
        answer,
    )
    assert code == 0, output
    assert "Install the missing system packages now?" in output
    assert "dnf install -y ffmpeg-free pulseaudio-utils" in output
    calls = log.read_text() if log.exists() else ""
    if installs:
        assert "dnf: install -y ffmpeg-free pulseaudio-utils" in calls
    else:
        assert calls == ""


@pytest.mark.parametrize("complete", [True, False])
def test_piped_installer_bootstraps_the_latest_release(tmp_path, complete):
    """`curl … | bash` with no repo tree beside the script (issue #270):
    resolve the latest release through GitHub's redirect, fetch its tarball
    from github.com, and run the installer from the extracted tree — the
    flags included."""
    commands = _fake_installer_environment(tmp_path)
    # A piped installer must ignore even a checkout-shaped working directory.
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/install-source.py").write_text("# unrelated local helper")
    # A synthetic release tarball shaped like GitHub's (one top-level
    # directory), carrying the real installer plus the tree files it reads,
    # so the child run is the real installer from a real tree.
    tree = tmp_path / "type-as-you-speak-9.9.9"
    (tree / "scripts").mkdir(parents=True)
    (tree / "data").mkdir()
    (tree / "src/type_as_you_speak/icons").mkdir(parents=True)
    (tree / "config").mkdir()
    if complete:
        shutil.copy2(ROOT / "install.sh", tree / "install.sh")
        (tree / "scripts" / "install-source.py").write_text("# stub\n")
    else:
        (tree / "install.sh").write_text('touch "$HOME/ran-incomplete-installer"\n')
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
        cwd=str(tmp_path),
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
    if not complete:
        assert result.returncode != 0
        assert "missing installer files" in result.stdout
        assert not (tmp_path / "ran-incomplete-installer").exists()
        return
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


@pytest.mark.parametrize(
    "location",
    [
        "https://github.com/iller7/type-as-you-speak",
        "https://example.invalid/releases/tag/v1.2.3",
        "https://github.com/iller7/type-as-you-speak/releases/tag/v1.2.3?bad",
    ],
)
def test_bootstrap_stops_when_the_latest_release_cannot_be_resolved(tmp_path, location):
    """A redirect that names no release tag must stop with a clear message —
    never install from a half-resolved state (issue #270)."""
    commands = _fake_installer_environment(tmp_path)
    curl = commands / "curl"
    curl.write_text(f"#!/bin/sh\necho '{location}'\n")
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
        ("fix-ok", ""),
        ("fix-fail", "Input stack incomplete"),
        ("no-daemon", ""),
    ],
)
def test_installer_delegates_the_input_fix_with_consent(tmp_path, mode, expected):
    """The installer no longer drives the daemon itself (#548): when the
    client is compatible and the socket is down (and no custom socket is
    configured), it delegates the rest of the input stack to the shared
    consent-gated fixer, skipping the package step it already offered. A
    failed fixer run must still leave the installer green with a pointer at
    `tays setup`; --no-daemon must skip the delegation entirely."""
    commands = _fake_installer_environment(tmp_path)
    python = commands / "python3.14"
    python.write_text(
        python.read_text().replace(
            'elif [ "$1" = -I ]; then',
            """elif [ "$3" = type_as_you_speak.input_tools ]; then
  if [ "$4" = client ]; then
    [ "$MODE" != legacy ]
  else
    [ "$MODE" = ready ]
  fi
elif [ "$3" = type_as_you_speak.input_setup ]; then
  touch "$HOME/fixer-ran"
  printf '%s\\n' "$@" >> "$HOME/fixer-arguments"
  [ "$MODE" != fix-fail ]
elif [ "$1" = -I ]; then""",
        )
    )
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
    arguments = ["--cpu"]
    if mode == "no-daemon":
        arguments.append("--no-daemon")
    result = subprocess.run(
        ["bash", str(ROOT / "install.sh"), *arguments],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    if expected:
        assert expected in result.stdout
    else:
        assert "Input stack incomplete" not in result.stdout
    if mode in ("legacy", "custom", "ready", "no-daemon"):
        assert not (tmp_path / "fixer-ran").exists()
    else:
        assert (tmp_path / "fixer-ran").exists()
        # The packages were already offered by the installer itself, so the
        # delegated fixer must skip that step in the same run.
        assert "--no-packages" in (tmp_path / "fixer-arguments").read_text()


def _install(tmp_path, commands, *args, **environment):
    return subprocess.run(
        ["bash", str(ROOT / "install.sh"), "--cpu", "--no-daemon", *args],
        cwd=tmp_path,
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": f"{commands}:{os.environ['PATH']}",
            "WAYLAND_DISPLAY": "synthetic",
            **environment,
        },
        capture_output=True,
        text=True,
        timeout=15,
    )


@pytest.mark.parametrize("kind", ["file", "directory", "other-link", "dangling"])
def test_source_install_preserves_unrelated_launchers(tmp_path, kind):
    commands = _fake_installer_environment(tmp_path)
    link = tmp_path / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    if kind == "file":
        link.write_text("another program")
    elif kind == "directory":
        link.mkdir()
    else:
        target = tmp_path / "other"
        if kind == "other-link":
            target.write_text("another program")
        link.symlink_to(target)
    result = _install(tmp_path, commands)
    assert result.returncode != 0
    assert "already exists" in result.stdout
    assert not (tmp_path / "installation").exists()
    if kind == "file":
        assert link.read_text() == "another program"
    elif kind == "directory":
        assert not list(link.iterdir())
    else:
        assert link.readlink() == target


@pytest.mark.parametrize("target", ["tays", "venv/bin/tays"])
def test_upgrade_reuses_own_launcher_and_respects_xdg_and_opt_out(tmp_path, target):
    commands = _fake_installer_environment(tmp_path)
    home = tmp_path / "home & 50% | test"
    link = home / ".local/bin/tays"
    link.parent.mkdir(parents=True)
    link.symlink_to(home / "installation" / target)
    config = tmp_path / "custom config"
    data = tmp_path / "custom data"
    settings = config / "type-as-you-speak/config.toml"
    settings.parent.mkdir(parents=True)
    settings.write_text("tray_visible = false\n")
    tray = config / "autostart/type-as-you-speak-tray.desktop"
    tray.parent.mkdir()
    tray.write_text("[Desktop Entry]\nExec=old-tray\n")
    result = _install(
        home, commands, XDG_CONFIG_HOME=str(config), XDG_DATA_HOME=str(data)
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert link.readlink() == home / "installation/tays"
    assert "Hidden=true" in tray.read_text()
    assert settings.read_text() == "tray_visible = false\n"
    assert not (home / ".config/type-as-you-speak/config.toml").exists()
    menu = data / "applications/type-as-you-speak.desktop"
    escaped = str(link).replace("%", "%%")
    assert f'Exec="{escaped}" monitor' in menu.read_text()
    assert f'Exec="{escaped}" tray --detach' in tray.read_text()
    assert (data / "icons/hicolor/scalable/apps/type-as-you-speak.svg").is_file()
    assert not (data / "icons/hicolor/scalable/index.theme").exists()


@pytest.mark.parametrize("value", ["", "relative"])
def test_invalid_xdg_values_fall_back_to_home(tmp_path, value):
    commands = _fake_installer_environment(tmp_path)
    result = _install(tmp_path, commands, XDG_CONFIG_HOME=value, XDG_DATA_HOME=value)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / ".config/autostart/type-as-you-speak-tray.desktop").is_file()
    assert (tmp_path / ".local/share/applications/type-as-you-speak.desktop").is_file()
    assert not (tmp_path / value / "applications").exists()


def test_clean_applet_install_and_desktop_writes_respect_xdg(tmp_path):
    commands = _fake_installer_environment(tmp_path)
    data = tmp_path / "xdg data"
    config = tmp_path / "xdg config"
    sentinel = tmp_path / "keep"
    sentinel.write_text("preserve me")
    entries = [
        data / "applications/type-as-you-speak.desktop",
        data / "icons/hicolor/scalable/apps/type-as-you-speak.svg",
        config / "autostart/type-as-you-speak-tray.desktop",
    ]
    for entry in entries:
        entry.parent.mkdir(parents=True)
        entry.symlink_to(sentinel)
    result = _install(
        tmp_path,
        commands,
        "--applet",
        XDG_CONFIG_HOME=str(config),
        XDG_DATA_HOME=str(data),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert sentinel.read_text() == "preserve me"
    assert all(path.is_file() and not path.is_symlink() for path in entries)
    assert (data / "plasma/plasmoids/org.iller7.tays/metadata.json").is_file()
    assert (data / "icons/hicolor/scalable/apps/type-as-you-speak-idle.svg").is_file()
    assert not (data / "icons/hicolor/index.theme").exists()


def test_applet_conflict_stops_before_upgrading(tmp_path):
    commands = _fake_installer_environment(tmp_path)
    existing = tmp_path / ".local/share/plasma/plasmoids/org.iller7.tays"
    existing.mkdir(parents=True)
    sentinel = existing / "keep"
    sentinel.write_text("unrelated")
    result = _install(tmp_path, commands, "--applet")
    assert result.returncode != 0
    assert "Unexpected existing applet path" in result.stdout
    assert sentinel.read_text() == "unrelated"
    assert not (tmp_path / "installation").exists()


def _gnome_extension_commands(tmp_path):
    """The shared fake environment plus a gnome-extensions stub that records
    its argv, so the enable call (and a failing enable) can be asserted."""
    commands = _fake_installer_environment(tmp_path)
    recorder = commands / "gnome-extensions"
    recorder.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$*" >> "$GNOME_EXTENSIONS_LOG"\n'
        'if [ -n "$GNOME_EXTENSIONS_STDERR" ]; then '
        'printf "%s\\n" "$GNOME_EXTENSIONS_STDERR" >&2; fi\n'
        'exit "${GNOME_EXTENSIONS_STATUS:-0}"\n'
    )
    recorder.chmod(0o755)
    return commands


def _hermetic_installer_environment(tmp_path):
    """A PATH of nothing but the installer's own requirements — for proving
    graceful skips when a desktop tool is missing. The dev hosts have a real
    gnome-extensions, so a PATH that keeps the host entries cannot test its
    absence; only a commands-only PATH can."""
    commands = _fake_installer_environment(tmp_path)
    uv = commands / "uv"
    uv.write_text("#!/bin/sh\nexit 0\n")
    uv.chmod(0o755)
    # The installer's shell and its fakes lean on these coreutils; the fake
    # python3.14 chmods the venv stub it creates.
    for name in (
        "awk",
        "id",
        "ls",
        "mkdir",
        "ln",
        "install",
        "cp",
        "rm",
        "readlink",
        "chmod",
        "dirname",
    ):
        host = shutil.which(name)
        assert host is not None, f"{name} must exist to build a hermetic PATH"
        (commands / name).symlink_to(host)
    return commands


def _install_hermetic(tmp_path, commands, *args, **environment):
    """_install with a commands-only PATH (bash itself resolved absolutely,
    since the child's PATH no longer contains the host's)."""
    return subprocess.run(
        [shutil.which("bash"), str(ROOT / "install.sh"), "--cpu", "--no-daemon", *args],
        cwd=tmp_path,
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "PATH": str(commands),
            "WAYLAND_DISPLAY": "synthetic",
            **environment,
        },
        capture_output=True,
        text=True,
        timeout=15,
    )


GNOME_EXT_DST = ".local/share/gnome-shell/extensions/tays@iller7-github"


def test_gnome_extension_installs_and_enables(tmp_path):
    commands = _gnome_extension_commands(tmp_path)
    log = tmp_path / "gnome-extensions.log"
    result = _install(
        tmp_path,
        commands,
        "--gnome-extension",
        GNOME_EXTENSIONS_LOG=str(log),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    ext = tmp_path / GNOME_EXT_DST
    assert (ext / "metadata.json").is_file()
    assert (ext / "extension.js").is_file()
    assert (ext / "stylesheet.css").is_file()
    assert (ext / "icons/type-as-you-speak-idle.svg").is_file()
    assert (ext / "icons/type-as-you-speak-active.svg").is_file()
    assert log.read_text().splitlines() == ["enable tays@iller7-github"]
    assert "enabled tays@iller7-github" in result.stdout


def test_gnome_extension_reinstall_replaces_the_directory(tmp_path):
    commands = _gnome_extension_commands(tmp_path)
    log = tmp_path / "gnome-extensions.log"
    environment = {"GNOME_EXTENSIONS_LOG": str(log)}
    first = _install(tmp_path, commands, "--gnome-extension", **environment)
    assert first.returncode == 0, first.stdout + first.stderr
    # A leftover from an older layout must not survive the reinstall.
    ext = tmp_path / GNOME_EXT_DST
    stale = ext / "stale-leftover"
    stale.write_text("remove me")
    second = _install(tmp_path, commands, "--gnome-extension", **environment)
    assert second.returncode == 0, second.stdout + second.stderr
    assert not stale.exists()
    assert (ext / "metadata.json").is_file()
    assert len(list(ext.rglob("extension.js"))) == 1
    assert log.read_text().splitlines() == [
        "enable tays@iller7-github",
        "enable tays@iller7-github",
    ]


def test_gnome_extension_enable_failure_warns_but_install_succeeds(tmp_path):
    commands = _gnome_extension_commands(tmp_path)
    log = tmp_path / "gnome-extensions.log"
    result = _install(
        tmp_path,
        commands,
        "--gnome-extension",
        GNOME_EXTENSIONS_LOG=str(log),
        GNOME_EXTENSIONS_STATUS="1",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "extension installed but not enabled" in result.stdout
    assert "gnome-extensions enable tays@iller7-github" in result.stdout
    assert (tmp_path / GNOME_EXT_DST / "metadata.json").is_file()


def test_gnome_extension_enable_failure_that_needs_a_relogin_says_so(tmp_path):
    """#1152: the shell scans extension directories only at login, so a
    directory placed mid-session is unknown to the running shell and the
    enable fails with "does not exist". The note must say the extension
    takes effect at the next login — not hand a command that cannot
    succeed in this session."""
    commands = _gnome_extension_commands(tmp_path)
    log = tmp_path / "gnome-extensions.log"
    result = _install(
        tmp_path,
        commands,
        "--gnome-extension",
        GNOME_EXTENSIONS_LOG=str(log),
        GNOME_EXTENSIONS_STATUS="1",
        GNOME_EXTENSIONS_STDERR="Extension tays@iller7-github does not exist",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "takes effect at your next login" in result.stdout
    assert "gnome-extensions enable tays@iller7-github" in result.stdout
    assert (tmp_path / GNOME_EXT_DST / "metadata.json").is_file()


def test_gnome_extension_without_gnome_extensions_copies_but_does_not_enable(
    tmp_path,
):
    """Forced on a host without the shell tooling: the files land (the
    user asked for them) but the enable is skipped with the exact command
    printed, exit 0."""
    commands = _hermetic_installer_environment(tmp_path)
    result = _install_hermetic(tmp_path, commands, "--gnome-extension")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "gnome-extensions not found" in result.stdout
    assert "gnome-extensions enable tays@iller7-github" in result.stdout
    assert (tmp_path / GNOME_EXT_DST / "metadata.json").is_file()


def test_gnome_extension_conflict_stops_before_upgrading(tmp_path):
    commands = _fake_installer_environment(tmp_path)
    existing = tmp_path / GNOME_EXT_DST
    existing.mkdir(parents=True)
    sentinel = existing / "keep"
    sentinel.write_text("unrelated")
    result = _install(tmp_path, commands, "--gnome-extension")
    assert result.returncode != 0
    assert "Unexpected existing GNOME extension path" in result.stdout
    assert sentinel.read_text() == "unrelated"
    assert not (tmp_path / "installation").exists()


# ---- source-first wiring takeover (issue #469) -------------------------------------


def _wired_snapshot_layout(tmp_path):
    """A managed snapshot install (the layout install.sh produces) at
    TAYS_HOME, plus a fake source checkout ready to be wired over it."""
    installation = tmp_path / "installation"
    env_dir = installation / "environments" / "source-fake"
    env_dir.mkdir(parents=True)
    launcher = installation / "tays"
    launcher.write_text("#!/bin/sh\nexit 0\n")
    launcher.chmod(0o755)
    (installation / "venv").symlink_to(env_dir)
    checkout = tmp_path / "checkout"
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / "pyproject.toml").write_text('[project]\nname = "tays"\n')
    python = checkout / ".venv" / "bin" / "python"
    python.write_text("#!/bin/sh\necho 'tays Dictation 0.0.0-test'\n")
    python.chmod(0o755)
    tays = checkout / ".venv" / "bin" / "tays"
    tays.write_text("#!/bin/sh\nexit 0\n")
    tays.chmod(0o755)
    return checkout


def _wire_source_checkout(tmp_path, checkout):
    """Run the real wiring code (this checkout's editable install) against
    the synthetic environment — the same process shape ``tays use-checkout``
    takes, without the installer's fake python."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from type_as_you_speak import wiring; "
            "wiring.use_checkout(sys.argv[1])",
            str(checkout),
        ],
        env={
            "HOME": str(tmp_path),
            "TAYS_HOME": str(tmp_path / "installation"),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": os.environ.get("PATH", ""),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_install_takes_over_source_first_wiring_with_disclosure(tmp_path):
    """A plain ./install.sh over an active wiring takes over explicitly
    (issue #469): it prints exactly what it is replacing, restores the
    snapshot's venv link, drops the wiring state, and completes the normal
    install — never a silent takeover, never a refusal."""
    checkout = _wired_snapshot_layout(tmp_path)
    _wire_source_checkout(tmp_path, checkout)
    commands = _hermetic_installer_environment(tmp_path)
    result = _install_hermetic(
        tmp_path, commands, XDG_STATE_HOME=str(tmp_path / "state")
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"replacing source-first wiring at {checkout}" in result.stdout
    # The venv link is back on the snapshot environment; the wiring state
    # is gone; the normal flow re-linked the snapshot launcher on PATH.
    venv = tmp_path / "installation" / "venv"
    assert venv.is_symlink()
    assert (
        Path(os.readlink(venv))
        == tmp_path / "installation" / "environments" / "source-fake"
    )
    assert not (tmp_path / "state" / "type-as-you-speak" / "wiring.json").exists()
    link = tmp_path / ".local" / "bin" / "tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == tmp_path / "installation" / "tays"


def test_prune_and_rollback_refuse_while_wiring_is_active(tmp_path):
    """--prune/--rollback cannot run over a re-pointed venv (the installer
    lock rejects it): refuse with the way out instead of failing deeper,
    and leave the wiring untouched."""
    checkout = _wired_snapshot_layout(tmp_path)
    _wire_source_checkout(tmp_path, checkout)
    commands = _hermetic_installer_environment(tmp_path)
    for flag in ("--prune", "--rollback"):
        result = subprocess.run(
            [shutil.which("bash"), str(ROOT / "install.sh"), flag],
            cwd=tmp_path,
            env={
                **os.environ,
                "HOME": str(tmp_path),
                "TAYS_HOME": str(tmp_path / "installation"),
                "PATH": str(commands),
                "XDG_STATE_HOME": str(tmp_path / "state"),
                "WAYLAND_DISPLAY": "synthetic",
            },
            capture_output=True,
            text=True,
            input="",
            timeout=15,
        )
        assert result.returncode != 0, f"{flag} must refuse, not run"
        assert f"source-first wiring is active at {checkout}" in result.stdout
        assert "use-snapshot" in result.stdout
    # No side effects: the wiring and the re-pointed venv are untouched.
    venv = tmp_path / "installation" / "venv"
    assert Path(os.readlink(venv)) == checkout / ".venv"
    assert (tmp_path / "state" / "type-as-you-speak" / "wiring.json").is_file()


def test_closing_advice_matches_the_default_ducking():
    """#875: the installer's closing advice said `tays start` "mutes
    output", but the default ducks (duck_volume_pct = 5; a hard mute only
    when it is 0). The one message every source-installer user reads after
    installing must match the default behaviour."""
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "ducks output" in text
    assert "mutes output" not in text
