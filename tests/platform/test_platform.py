import os
import shutil
import socket as _socket
import sys
import subprocess
import tempfile
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, keybind

# These exercise POSIX-only APIs (os.getuid, AF_UNIX sockets) that don't exist
# on Windows. They keep running on macOS; rework them when Windows support lands.
POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32",
    reason="POSIX-only APIs (os.getuid, AF_UNIX) — port when Windows support lands",
)


@pytest.fixture
def no_daemon(monkeypatch):
    """_prepare_env must not spawn a real ydotoold in tests."""
    monkeypatch.setattr(cli.system, "_ensure_ydotool_daemon", lambda: None)


@pytest.fixture
def short_runtime_dir():
    """A short tmp dir — macOS caps AF_UNIX paths at 104 bytes and the
    default pytest tmp path already exceeds that."""
    base = "/tmp" if os.path.isdir("/tmp") else None
    d = tempfile.mkdtemp(prefix="tays-socks", dir=base)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _bind_wayland_socket(runtime_dir: str, name: str = "wayland-0") -> None:
    listener = _socket.socket(_socket.AF_UNIX)
    listener.bind(os.path.join(runtime_dir, name))
    listener.close()


# ---- _detect_wayland_display ---------------------------------------------------


@POSIX_ONLY
def test_detect_wayland_display_finds_live_socket(short_runtime_dir):
    _bind_wayland_socket(short_runtime_dir)
    with open(os.path.join(short_runtime_dir, "wayland-1"), "w") as f:
        f.write("a regular file, not a socket")
    assert cli._detect_wayland_display(short_runtime_dir) == "wayland-0"


def test_detect_wayland_display_none_when_absent(tmp_path):
    assert cli._detect_wayland_display(str(tmp_path)) is None
    assert cli._detect_wayland_display("/nonexistent/runtime/dir") is None


@POSIX_ONLY
def test_detect_wayland_display_skips_entries_that_are_not_sockets(
    short_runtime_dir,
):
    # A stale wayland-* entry that is not a live socket must not be
    # reported: the scan continues to the next entry instead.
    with open(os.path.join(short_runtime_dir, "wayland-0"), "w") as f:
        f.write("a regular file, not a socket")
    _bind_wayland_socket(short_runtime_dir, "wayland-1")
    assert cli._detect_wayland_display(short_runtime_dir) == "wayland-1"


# ---- _prepare_env (stripped-launcher hardening) --------------------------------


@POSIX_ONLY
def test_prepare_env_detects_wayland_when_unset(
    no_daemon, monkeypatch, short_runtime_dir
):
    _bind_wayland_socket(short_runtime_dir)
    monkeypatch.setenv("XDG_RUNTIME_DIR", short_runtime_dir)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    cli._prepare_env()
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-0"


@POSIX_ONLY
def test_prepare_env_keeps_existing_wayland_display(no_daemon, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-9")
    cli._prepare_env()
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-9"


@POSIX_ONLY
def test_prepare_env_does_not_guess_a_wayland_display(no_daemon, monkeypatch, tmp_path):
    # No live socket in the runtime dir (X11 session, no compositor): the
    # display stays unset — only a socket that is actually there is
    # reported. The ydotool socket default is still filled in.
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    cli._prepare_env()
    assert "WAYLAND_DISPLAY" not in os.environ
    assert os.environ["YDOTOOL_SOCKET"] == f"{runtime}/.ydotool_socket"


@POSIX_ONLY
def test_prepare_env_adds_missing_standard_dirs(no_daemon, monkeypatch):
    monkeypatch.setenv("PATH", "/opt/project/bin")
    cli._prepare_env()
    parts = os.environ["PATH"].split(os.pathsep)
    assert "/opt/project/bin" in parts  # existing entries preserved
    assert "/usr/bin" in parts and "/usr/sbin" in parts


@POSIX_ONLY
def test_prepare_env_recovers_absent_path(no_daemon, monkeypatch):
    monkeypatch.delenv("PATH", raising=False)
    cli._prepare_env()
    assert "/usr/bin" in os.environ["PATH"].split(os.pathsep)


# ---- _toggle_command (keybind text) ---------------------------------------------
# The bound command must be a launcher that exists, or the key press fails
# silently (issue #489). Resolution order: TAYS override, PATH, the
# install.sh default, the running environment's own launcher; the install
# default is the last resort and comes with a warning (cmd_keybind).


def _make_launcher(path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)


def _no_launchers(monkeypatch, tmp_path):
    """Simulate a machine with no launcher anywhere: nothing on PATH, an
    empty HOME and a running interpreter without a tays script."""
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "py" / "python"))


def test_toggle_command_uses_tays_override(monkeypatch):
    monkeypatch.setenv("TAYS", "/opt/custom/tays")
    assert cli._toggle_command() == "/opt/custom/tays toggle"


def test_toggle_command_prefers_path_lookup(monkeypatch, tmp_path):
    # PATH is the fallback after the stable link and the interpreter-adjacent
    # launcher (#573): isolate HOME and fake the interpreter so neither wins.
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "py" / "python"))
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/local/bin/tays")
    assert cli._toggle_command() == "/usr/local/bin/tays toggle"


@POSIX_ONLY
def test_toggle_command_prefers_stable_launcher_over_path(monkeypatch, tmp_path):
    # #573: the dictation key and the autostart entry must launch the same
    # install — the stable link wins over a (possibly stale) PATH entry.
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "py" / "python"))
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/local/bin/tays")
    default = tmp_path / ".local" / "bin" / "tays"
    _make_launcher(default)
    assert cli._toggle_command() == f"{default} toggle"


@POSIX_ONLY
def test_toggle_command_falls_back_to_install_default_when_nothing_exists(
    monkeypatch, tmp_path
):
    _no_launchers(monkeypatch, tmp_path)
    assert cli._toggle_command() == f"{tmp_path}/.local/bin/tays toggle"


@POSIX_ONLY
def test_toggle_command_prefers_existing_install_default(monkeypatch, tmp_path):
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    default = tmp_path / ".local" / "bin" / "tays"
    _make_launcher(default)
    assert cli._toggle_command() == f"{default} toggle"


@POSIX_ONLY
def test_toggle_command_resolves_running_env_launcher_when_default_absent(
    monkeypatch, tmp_path
):
    # The contributor route (issue #489): no launcher on PATH or in
    # ~/.local/bin, but the environment running tays has one.
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    venv_tays = tmp_path / "venv" / "bin" / "tays"
    _make_launcher(venv_tays)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "venv" / "bin" / "python"))
    assert cli._toggle_command() == f"{venv_tays} toggle"


@POSIX_ONLY
def test_toggle_command_skips_non_executable_default(monkeypatch, tmp_path):
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    default = tmp_path / ".local" / "bin" / "tays"
    default.parent.mkdir(parents=True)
    default.write_text("#!/bin/sh\n")  # present but not executable
    venv_tays = tmp_path / "venv" / "bin" / "tays"
    _make_launcher(venv_tays)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "venv" / "bin" / "python"))
    assert cli._toggle_command() == f"{venv_tays} toggle"


def test_toggle_command_never_returns_retired_wrappers(monkeypatch, tmp_path):
    # Isolate HOME and the running-environment launcher so the resolution
    # order is exercised, not the developer's real ~/.local/bin/tays or
    # .venv/bin/tays (#583: this passed by environment luck before).
    wrapper = tmp_path / "dictate.sh"
    wrapper.write_text("#!/bin/sh\n")
    wrapper.chmod(0o755)
    _no_launchers(monkeypatch, tmp_path)
    result = cli._toggle_command()
    assert result == f"{tmp_path}/.local/bin/tays toggle"
    assert "dictate.sh" not in result
    assert "tays-toggle.sh" not in result


# ---- _detect_de (keybind targeting) -------------------------------------------


@pytest.mark.parametrize(
    "env,expected",
    [
        ({"XDG_CURRENT_DESKTOP": "KDE"}, "kde"),
        ({"XDG_CURRENT_DESKTOP": "GNOME"}, "gnome"),
        ({"DESKTOP_SESSION": "sway"}, "sway"),
        ({"XDG_CURRENT_DESKTOP": "XFCE"}, "xfce"),
        ({"XDG_CURRENT_DESKTOP": "hyprland"}, "hyprland"),
        ({"XDG_CURRENT_DESKTOP": "GNOME-Classic"}, "gnome"),  # dash survives
        ({"XDG_CURRENT_DESKTOP": "some-other"}, "generic"),
        ({}, "generic"),
    ],
)
def test_detect_de_from_environment(monkeypatch, env, expected):
    monkeypatch.delenv("XDG_CURRENT_DESKTOP", raising=False)
    monkeypatch.delenv("DESKTOP_SESSION", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert cli._detect_de() == expected


# ---- cmd_keybind (the copy-paste steps) ---------------------------------------


def test_cmd_keybind_prints_steps_for_the_targeted_de(monkeypatch, capsys):
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="sway"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "/bin/tays toggle" in out
    assert "SWAY" in out
    assert "bindsym" in out  # sway-specific step


def test_cmd_keybind_falls_back_to_generic_for_unknown_de(monkeypatch, capsys):
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="bogus"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "GENERIC" in out


def test_cmd_keybind_detects_the_de_when_unspecified(monkeypatch, capsys):
    monkeypatch.setenv("TAYS", "/bin/tays")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    rc = cli.cmd_keybind(SimpleNamespace(de=None))
    out = capsys.readouterr().out
    assert rc == 0
    assert "KDE" in out


@POSIX_ONLY
def test_cmd_keybind_warns_when_no_launcher_exists(monkeypatch, capsys, tmp_path):
    # Issue #489: the contributor route can print a launcher path that does
    # not exist yet; the steps must say so plainly instead of leaving a
    # dead absolute path with no warning.
    _no_launchers(monkeypatch, tmp_path)
    rc = cli.cmd_keybind(SimpleNamespace(de="kde"))
    out = capsys.readouterr().out
    assert rc == 0
    assert f"{tmp_path}/.local/bin/tays toggle" in out
    assert "Warning" in out
    assert "./install.sh" in out
    assert "### KDE ###" in out  # the steps still print


@POSIX_ONLY
def test_cmd_keybind_warns_not_when_a_launcher_exists(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("TAYS", raising=False)
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    _make_launcher(tmp_path / ".local" / "bin" / "tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="generic"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "Warning" not in out


# ---- push-to-talk pair (issue #432) ------------------------------------------------
# Hold-to-talk as an alternative to the toggle: a start/stop command pair,
# bindable where the desktop's shortcut mechanism delivers key *release*
# events (Sway, Hyprland). The run-command desktops fire on press only, so
# the pair cannot be expressed there and the toggle stays the mode.


def test_cmd_keybind_push_to_talk_prints_the_start_stop_pair_for_sway(
    monkeypatch, capsys
):
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="sway", push_to_talk=True))
    out = capsys.readouterr().out
    assert rc == 0
    assert "bindsym Ctrl+m exec /bin/tays start" in out  # the press leg
    assert "bindsym --release Ctrl+m exec /bin/tays stop" in out  # the release
    assert "swaymsg reload" in out
    assert "another key is pressed during the hold" in out  # the caveat


def test_cmd_keybind_push_to_talk_prints_the_pair_for_hyprland(
    monkeypatch, capsys, tmp_path
):
    # No Hyprland config on this machine: the hyprlang form is printed.
    monkeypatch.setenv("TAYS", "/bin/tays")
    monkeypatch.setenv("HOME", str(tmp_path))
    rc = cli.cmd_keybind(SimpleNamespace(de="hyprland", push_to_talk=True))
    out = capsys.readouterr().out
    assert rc == 0
    assert "bind = CTRL, M, exec, /bin/tays start" in out
    assert "bindr = CTRL, M, exec, /bin/tays stop" in out  # Hyprland's release bind
    assert "hyprctl reload" in out


def test_cmd_keybind_push_to_talk_prints_the_lua_pair_on_hyprland_057(
    monkeypatch, capsys, tmp_path
):
    # 0.57+ configures binds in Lua; the release leg carries the documented
    # `release` flag (Hyprland wiki: hl.bind(keys, dispatcher, {flags})).
    hypr = tmp_path / ".config" / "hypr"
    hypr.mkdir(parents=True)
    (hypr / "hyprland.lua").write_text("")
    monkeypatch.setenv("TAYS", "/bin/tays")
    monkeypatch.setenv("HOME", str(tmp_path))
    rc = cli.cmd_keybind(SimpleNamespace(de="hyprland", push_to_talk=True))
    out = capsys.readouterr().out
    assert rc == 0
    # Pin the whole well-formed lines: the flag table is a third argument,
    # comma included (a missing comma once rendered invalid Lua).
    assert 'hl.bind("CTRL + M", hl.dsp.exec_cmd("/bin/tays start"))' in out
    assert (
        'hl.bind("CTRL + M", hl.dsp.exec_cmd("/bin/tays stop"), { release = true })'
        in out
    )


@pytest.mark.parametrize("de", ["kde", "gnome", "xfce", "generic"])
def test_cmd_keybind_push_to_talk_run_command_desktops_keep_the_toggle(
    monkeypatch, capsys, de
):
    # The verified platform input (issue #432): the run-command shortcut
    # fires on key press with no release event delivered, so a press/release
    # pair cannot be expressed - the output must say so and fall back to
    # the toggle steps.
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de=de, push_to_talk=True))
    out = capsys.readouterr().out
    assert rc == 0
    assert "no release event" in out
    assert "/bin/tays toggle" in out  # the toggle steps still print


def test_cmd_keybind_push_to_talk_generic_notes_the_x11_key_grab(monkeypatch, capsys):
    # On X11 an app-side key grab could express hold-to-talk; the app does
    # not grab keys itself, so the output must say exactly that.
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="generic", push_to_talk=True))
    out = capsys.readouterr().out
    assert rc == 0
    assert "X11" in out
    assert "key grab" in out


def test_cmd_keybind_without_the_flag_stays_the_toggle(monkeypatch, capsys):
    # Toggle remains the default interaction (issue #432): callers without
    # the attribute - the GUI surfaces and plain `tays keybind` - see the
    # unchanged toggle output.
    monkeypatch.setenv("TAYS", "/bin/tays")
    rc = cli.cmd_keybind(SimpleNamespace(de="kde"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "/bin/tays toggle" in out
    assert "--release" not in out


# ---- KDE Plasma generation detection (#885) -------------------------------------
# Plasma 6 moved global shortcuts out of the Keyboard page into a standalone
# "Shortcuts" entry with a different add-flow, so the printed steps must match
# the user's actual desktop. The probe is best-effort: when the version cannot
# be probed, the steps lead with the current-generation flow and name the
# legacy page, so a stranger lands on the right one either way.


@pytest.mark.parametrize(
    "stdout,expected",
    [
        ("systemsettings 6.7.5\n", 6),
        ("systemsettings 5.27.11\n", 5),
        ("", None),
        ("garbage output", None),
        ("systemsettings", None),
    ],
)
def test_plasma_version_parses_the_probe(monkeypatch, stdout, expected):
    monkeypatch.setattr(
        keybind,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 0, stdout, ""),
    )
    assert keybind._plasma_version() == expected


def test_plasma_version_none_when_the_probe_cannot_run(monkeypatch):
    def boom(argv):
        raise FileNotFoundError(argv[0])

    monkeypatch.setattr(keybind, "_run", boom)
    assert keybind._plasma_version() is None

    def timeout(argv):
        raise subprocess.TimeoutExpired(argv, 5)

    monkeypatch.setattr(keybind, "_run", timeout)
    assert keybind._plasma_version() is None

    monkeypatch.setattr(
        keybind,
        "_run",
        lambda argv: subprocess.CompletedProcess(argv, 1, "", "no settings app"),
    )
    assert keybind._plasma_version() is None


def test_kde_steps_for_plasma6_use_the_shortcuts_entry(monkeypatch):
    monkeypatch.setattr(keybind, "_plasma_version", lambda: 6)
    text = keybind.steps_for(de="kde", cmd="/bin/tays toggle")
    assert "**Shortcuts**" in text
    assert "Add new command or script" in text
    assert "/bin/tays toggle" in text
    assert "Global/Window Shortcut" not in text  # the Plasma 5 flow, not this one


def test_kde_steps_for_plasma5_keep_the_keyboard_page(monkeypatch):
    monkeypatch.setattr(keybind, "_plasma_version", lambda: 5)
    text = keybind.steps_for(de="kde", cmd="/bin/tays toggle")
    assert "Global Shortcuts" in text
    assert "Global/Window Shortcut" in text


def test_kde_steps_with_an_unprobeable_version_cover_both(monkeypatch):
    monkeypatch.setattr(keybind, "_plasma_version", lambda: None)
    text = keybind.steps_for(de="kde", cmd="/bin/tays toggle")
    assert "**Shortcuts**" in text  # the current-generation steps lead
    assert "Plasma 5" in text  # ...naming the legacy page for the fallback


def test_cmd_keybind_kde_prints_the_matching_generation(monkeypatch, capsys):
    monkeypatch.setenv("TAYS", "/bin/tays")
    monkeypatch.setattr(keybind, "_plasma_version", lambda: 6)
    assert cli.cmd_keybind(SimpleNamespace(de="kde")) == 0
    out = capsys.readouterr().out
    assert "Add new command or script" in out


# ---- combo conversion (issue #241) -----------------------------------------------
# The GUI recorder stores Qt's portable notation; each desktop names the same
# combo in its own keyspec dialect. These pin the mappings.


@pytest.mark.parametrize(
    "combo,expected",
    [
        ("Ctrl+M", "<Primary>m"),
        ("Ctrl+Shift+M", "<Primary><Shift>m"),
        ("Meta+M", "<Super>m"),
        ("Alt+Space", "<Alt>space"),
        ("Shift+F1", "<Shift>F1"),
        ("Ctrl+Alt+Del", "<Primary><Alt>Delete"),
    ],
)
def test_combo_to_xfce_keyspec(combo, expected):
    assert keybind.combo_to_xfce(combo) == expected


@pytest.mark.parametrize(
    "combo,expected",
    [
        ("Ctrl+M", "Ctrl+m"),
        ("Ctrl+Shift+M", "Ctrl+Shift+m"),
        ("Meta+M", "Mod4+m"),
        ("Alt+Space", "Alt+space"),
        ("Shift+F1", "Shift+F1"),
        ("Ctrl+Alt+Del", "Ctrl+Alt+Delete"),
    ],
)
def test_combo_to_sway_keyspec(combo, expected):
    assert keybind.combo_to_sway(combo) == expected


@pytest.mark.parametrize(
    "combo,hyprlang,lua",
    [
        ("Ctrl+M", "CTRL, M", "CTRL + M"),
        ("Ctrl+Shift+M", "CTRL SHIFT, M", "CTRL + SHIFT + M"),
        ("Meta+M", "SUPER, M", "SUPER + M"),
        ("Alt+Space", "ALT, space", "ALT + space"),
        ("Shift+F1", "SHIFT, F1", "SHIFT + F1"),
    ],
)
def test_combo_to_hyprland_keys(combo, hyprlang, lua):
    assert keybind.combo_to_hyprland(combo, lua=False) == hyprlang
    assert keybind.combo_to_hyprland(combo, lua=True) == lua


# ---- applying the binding (issue #241) --------------------------------------------


def _fake_run(monkeypatch, returncode=0, stderr=""):
    """Record the commands apply would run, without running them."""
    calls = []

    def run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, returncode, "", stderr)

    monkeypatch.setattr(keybind.subprocess, "run", run)
    return calls


def test_apply_xfce_writes_the_custom_shortcut(monkeypatch):
    calls = _fake_run(monkeypatch)
    ok, msg = keybind.apply_binding("Ctrl+M", de="xfce", cmd="/bin/tays toggle")
    assert ok and "XFCE" in msg
    assert calls == [
        [
            "xfconf-query",
            "-c",
            "xfce4-keyboard-shortcuts",
            "-p",
            "/commands/custom/<Primary>m",
            "-s",
            "/bin/tays toggle",
            "--create",
            "--type",
            "string",
        ]
    ]


def test_apply_xfce_reports_tool_failure(monkeypatch):
    _fake_run(monkeypatch, returncode=1, stderr="no such channel")
    ok, msg = keybind.apply_binding("Ctrl+M", de="xfce", cmd="/bin/tays toggle")
    assert not ok and "no such channel" in msg


def test_apply_sway_replaces_its_marker_block(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = tmp_path / ".config" / "sway" / "config"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("set $mod Mod4\nbindsym $mod+Return exec foot\n")
    calls = _fake_run(monkeypatch)
    ok, _ = keybind.apply_binding("Ctrl+Shift+M", de="sway", cmd="/bin/tays toggle")
    assert ok
    text = cfg.read_text()
    assert "bindsym Ctrl+Shift+m exec /bin/tays toggle" in text
    assert "set $mod Mod4" in text  # user content untouched
    assert text.count("tays dictation key") == 2  # begin + end markers
    assert calls == [["swaymsg", "reload"]]
    # a second apply replaces the block instead of duplicating it
    ok2, _ = keybind.apply_binding("Ctrl+J", de="sway", cmd="/bin/tays toggle")
    assert ok2
    text2 = cfg.read_text()
    assert "Ctrl+Shift+m" not in text2
    assert text2.count("bindsym Ctrl+j exec") == 1
    assert text2.count("tays dictation key") == 2
    assert "set $mod Mod4" in text2


def test_apply_sway_without_config_does_not_create_one(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    calls = _fake_run(monkeypatch)
    ok, msg = keybind.apply_binding("Ctrl+M", de="sway", cmd="/bin/tays toggle")
    assert not ok and "won't create" in msg
    assert calls == []
    assert not (tmp_path / ".config" / "sway" / "config").exists()


def test_apply_hyprland_prefers_lua_and_reloads(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = tmp_path / ".config" / "hypr" / "hyprland.lua"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("-- user config\n")
    calls = _fake_run(monkeypatch)
    ok, _ = keybind.apply_binding("Meta+Shift+M", de="hyprland", cmd="/bin/tays toggle")
    assert ok
    text = cfg.read_text()
    assert 'hl.bind("SUPER + SHIFT + M", hl.dsp.exec_cmd("/bin/tays toggle"))' in text
    assert "-- user config" in text
    assert calls == [["hyprctl", "reload"]]


def test_apply_hyprland_falls_back_to_hyprlang(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = tmp_path / ".config" / "hypr" / "hyprland.conf"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("exec-once = waybar\n")
    _fake_run(monkeypatch)
    ok, _ = keybind.apply_binding("Ctrl+M", de="hyprland", cmd="/bin/tays toggle")
    assert ok
    text = cfg.read_text()
    assert "bind = CTRL, M, exec, /bin/tays toggle" in text
    assert "exec-once = waybar" in text


def test_apply_rejects_de_without_a_writable_store():
    ok, msg = keybind.apply_binding("Ctrl+M", de="kde", cmd="/bin/tays toggle")
    assert not ok and "steps" in msg


def test_steps_for_personalises_the_combo():
    text = keybind.steps_for(de="kde", combo="Ctrl+M", cmd="/bin/tays toggle")
    assert "**Ctrl+M**" in text and "/bin/tays toggle" in text
    plain = keybind.steps_for(de="gnome", cmd="/bin/tays toggle")
    assert "your key/combo" in plain  # no combo recorded: guidance text


# ---- platform gate ---------------------------------------------------------------


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_linux_commands_fail_clearly_on_other_platforms(monkeypatch, capsys, platform):
    monkeypatch.setattr(
        cli.system,
        "_prepare_env",
        lambda: pytest.fail("Unsupported platforms must not prepare a Linux session"),
    )
    monkeypatch.setattr(sys, "platform", platform)
    assert cli.main(["start"]) == 2
    assert "Linux" in capsys.readouterr().err


@POSIX_ONLY
@pytest.mark.parametrize(
    "order,expected",
    [
        (("private", "system"), "private"),
        (("system", "private"), "system"),
        (("system",), "system"),
        (("user", "system"), "user"),
    ],
)
def test_path_restoration_preserves_the_executable_that_runs(
    tmp_path, monkeypatch, no_daemon, order, expected
):
    home = tmp_path / "home"
    directories = {
        "private": tmp_path / "private" / "bin",
        "user": home / ".local" / "bin",
        "system": tmp_path / "system" / "bin",
    }
    for label, directory in directories.items():
        directory.mkdir(parents=True)
        for tool in ("ydotool", "ydotoold"):
            executable = directory / tool
            executable.write_text(f"#!{sys.executable}\nprint({label!r})\n")
            executable.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    original = [str(directories[label]) for label in order]
    monkeypatch.setenv("PATH", os.pathsep.join(original))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    restored = None
    for _ in range(2):
        cli._prepare_env()
        parts = os.environ["PATH"].split(os.pathsep)
        if restored is not None:
            assert os.environ["PATH"] == restored
        restored = os.environ["PATH"]
        for tool in ("ydotool", "ydotoold"):
            assert shutil.which(tool) == str(directories[expected] / tool)
            result = subprocess.run([tool], check=True, capture_output=True, text=True)
            assert result.stdout.strip() == expected
        assert parts[: len(original)] == original


@POSIX_ONLY
@pytest.mark.parametrize("initial", [None, ""])
def test_path_restoration_recovers_missing_environment_with_source_tools(
    tmp_path, monkeypatch, no_daemon, initial
):
    home = tmp_path / "home"
    directory = home / ".local" / "bin"
    directory.mkdir(parents=True)
    executable = directory / "ydotool"
    executable.write_text(f"#!{sys.executable}\nprint('source-helper')\n")
    executable.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    if initial is None:
        monkeypatch.delenv("PATH", raising=False)
    else:
        monkeypatch.setenv("PATH", initial)
    cli._prepare_env()
    restored = os.environ["PATH"]
    assert "/usr/bin" in restored.split(os.pathsep)
    assert shutil.which("ydotool") == str(executable)
    result = subprocess.run(["ydotool"], check=True, capture_output=True, text=True)
    assert result.stdout.strip() == "source-helper"
    cli._prepare_env()
    assert os.environ["PATH"] == restored


@pytest.mark.parametrize(
    "convert",
    [
        keybind.combo_to_sway,
        keybind.combo_to_xfce,
        lambda combo: keybind.combo_to_hyprland(combo, lua=False),
    ],
)
def test_shortcut_translators_reject_multiple_strokes(convert):
    with pytest.raises(ValueError, match="single"):
        convert("Ctrl+M, Alt+N")
