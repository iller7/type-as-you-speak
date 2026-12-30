# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The shared input-stack fixer (issue #548): detect, plan, apply — with
consent. The contract under test is the one every installation method relies
on: nothing runs without consent, every command is printed before it runs,
the udev rule stays narrowly scoped (SECURITY.md), sudo appears only on the
package/modprobe/udev steps, and declining leaves the system exactly as it
was. The probes are patched so the tests never touch the real machine."""

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import input_setup


def _state(**overrides):
    base = dict(
        pm="dnf",
        missing_packages=[],
        client_ok=True,
        uinput="ok",
        socket_ok=True,
        custom_socket=False,
        systemctl=True,
    )
    base.update(overrides)
    return input_setup.InputState(**base)


def _no_run(monkeypatch):
    """Make any subprocess call fail the test loudly."""

    def forbidden(*args, **kwargs):
        raise AssertionError(f"the fixer ran a command without consent: {args}")

    monkeypatch.setattr(input_setup.subprocess, "run", forbidden)


def _fake_which(monkeypatch, names):
    monkeypatch.setattr(
        input_setup.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in names else None,
    )


# ---- the rule itself: narrowly scoped, never world-write --------------------


def test_uinput_rule_is_the_narrowly_scoped_one():
    # SECURITY.md: prefer a narrowly scoped udev rule; never world-write
    # access to /dev/uinput, never input-group membership. The rule the
    # fixer writes (and the Fedora packages ship) is exactly this line.
    assert input_setup.UINPUT_RULE == 'KERNEL=="uinput", TAG+="uaccess"\n'
    assert "MODE" not in input_setup.UINPUT_RULE
    assert "0666" not in input_setup.UINPUT_RULE
    assert 'GROUP=="input"' not in input_setup.UINPUT_RULE


def test_uinput_state_uses_a_real_open(monkeypatch):
    # A real open() is the ground truth (it honours ACLs and uaccess tags);
    # the three outcomes map to the three device states.
    closed = []
    monkeypatch.setattr(input_setup.os, "close", lambda fd: closed.append(fd))

    def denied(path, flags):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(input_setup.os, "open", denied)
    assert input_setup.uinput_state() == "unwritable"

    monkeypatch.setattr(input_setup.os, "open", lambda path, flags: 123456)
    assert input_setup.uinput_state() == "ok"
    assert closed == [123456]

    def missing(path, flags):
        raise FileNotFoundError(2, "No such file")

    monkeypatch.setattr(input_setup.os, "open", missing)
    assert input_setup.uinput_state() == "missing"


# ---- detection: read-only facts, and what counts as a gap ------------------


def test_gaps_ignore_a_custom_socket_the_user_manages():
    # A user-configured YDOTOOL_SOCKET is never ours to fix.
    assert input_setup.gaps(_state(custom_socket=True, socket_ok=False)) == []
    state = _state(
        missing_packages=["ydotool"],
        client_ok=False,
        socket_ok=False,
    )
    gaps = input_setup.gaps(state)
    assert any("ydotool" in g for g in gaps)
    assert any("client" in g for g in gaps)
    assert any("socket" in g for g in gaps)
    assert input_setup.gaps(_state()) == []


def test_detect_probes_without_raising(monkeypatch):
    # Every probe degrades: no dnf/apt-get, no ydotool, no device node.
    _fake_which(monkeypatch, set())
    monkeypatch.setattr(input_setup, "uinput_state", lambda: "missing")
    monkeypatch.setattr(input_setup.input_tools, "client_supported", lambda: False)
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: False)
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    state = input_setup.detect()
    assert state.pm is None
    assert state.missing_packages == []  # no package manager: nothing mapped
    assert state.client_ok is False
    assert state.uinput == "missing"
    assert state.socket_ok is False


# ---- planning: order, sudo scope, guidance ---------------------------------


def test_plan_scope_and_order(monkeypatch, tmp_path):
    rule_path = tmp_path / "99-ydotool-uinput.rules"
    monkeypatch.setattr(input_setup, "UINPUT_RULE_PATH", str(rule_path))
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    state = _state(
        missing_packages=["ydotool", "pulseaudio-utils"],
        client_ok=False,
        uinput="unwritable",
        socket_ok=False,
    )
    steps = input_setup.plan(state)
    kinds = [s.what for s in steps]
    # Packages first (one package-manager call), then the udev rule and its
    # reload/trigger, then the daemon enable.
    assert kinds[0].startswith("install the missing packages")
    assert steps[0].argv == ["dnf", "install", "-y", "ydotool", "pulseaudio-utils"]
    assert steps[0].sudo is True
    rule_steps = [s for s in steps if s.argv and s.argv[0] == "tee"]
    assert len(rule_steps) == 1
    assert rule_steps[0].stdin == input_setup.UINPUT_RULE.encode()
    assert rule_steps[0].sudo is True
    udevadm = [s for s in steps if s.argv and s.argv[0] == "udevadm"]
    assert [s.argv[1] for s in udevadm] == ["control", "trigger"]
    assert all(s.sudo for s in udevadm)
    daemon = [s for s in steps if s.argv and s.argv[0] == "systemctl"]
    assert daemon[-1].argv == [
        "systemctl",
        "--user",
        "enable",
        "--now",
        "ydotool.service",
    ]
    assert daemon[-1].sudo is False  # user-level: never sudo
    # The guidance steps carry no command and can never run.
    for step in steps:
        if step.argv is None:
            assert step.write is None


def test_plan_loads_the_module_when_the_node_is_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(input_setup, "UINPUT_RULE_PATH", str(tmp_path / "r.rules"))
    monkeypatch.setattr(input_setup, "_unit_lookup", lambda: ("none", None))
    steps = input_setup.plan(_state(uinput="missing", socket_ok=False))
    modprobe = [s for s in steps if s.argv and s.argv[0] == "modprobe"]
    assert len(modprobe) == 1
    assert modprobe[0].argv == ["modprobe", "uinput"]
    assert modprobe[0].sudo is True
    # The rule is still written: the node appears after modprobe, but the
    # scoped rule must exist for the node to be usable without root.
    assert any(s.argv and s.argv[0] == "tee" for s in steps)


def test_plan_keeps_an_existing_rule(monkeypatch, tmp_path):
    rule_path = tmp_path / "99-ydotool-uinput.rules"
    rule_path.write_text("# someone else's rule\n")
    monkeypatch.setattr(input_setup, "UINPUT_RULE_PATH", str(rule_path))
    monkeypatch.setattr(input_setup, "_unit_lookup", lambda: ("none", None))
    steps = input_setup.plan(_state(uinput="unwritable", socket_ok=False))
    assert not any(s.argv and s.argv[0] == "tee" for s in steps)
    assert any("not overwritten" in s.what for s in steps)
    assert rule_path.read_text() == "# someone else's rule\n"


def test_plan_generates_the_fallback_unit_with_install_sh_guards(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(input_setup, "_unit_lookup", lambda: ("generate", None))
    _fake_which(monkeypatch, {"ydotoold"})
    steps = input_setup.plan(_state(socket_ok=False))
    writes = [s for s in steps if s.write is not None]
    assert len(writes) == 1
    unit = writes[0].write
    assert unit[0] == tmp_path / "systemd/user/ydotoold.service"
    text = unit[1]
    # Byte-identical to the fallback unit install.sh has always generated.
    assert "ExecStart=/usr/bin/ydotoold" in text
    assert "Restart=on-failure" in text
    assert "WantedBy=graphical.target" in text
    assert [s.argv[0] for s in steps if s.argv] == ["systemctl", "systemctl"]


def test_plan_refuses_a_symlink_unit_and_a_suspicious_daemon_path(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(input_setup, "_unit_lookup", lambda: ("generate", None))
    target = tmp_path / "systemd/user/ydotoold.service"
    target.parent.mkdir(parents=True)
    target.symlink_to(tmp_path / "elsewhere")
    _fake_which(monkeypatch, {"ydotoold"})
    steps = input_setup.plan(_state(socket_ok=False))
    assert steps[0].argv is None and "refusing" in steps[0].what

    # An ExecStart-injecting path (spaces) fails the same sanity check
    # install.sh applies before embedding a path in a unit file.
    target.unlink()
    monkeypatch.setattr(
        input_setup.shutil,
        "which",
        lambda name: "/bad path/ydotoold" if name == "ydotoold" else None,
    )
    steps = input_setup.plan(_state(socket_ok=False))
    assert steps[0].argv is None
    assert not target.exists()


def test_plan_with_no_systemctl_is_guidance_only():
    steps = input_setup.plan(_state(systemctl=False, socket_ok=False))
    assert all(s.argv is None for s in steps)


# ---- consent: the whole point ----------------------------------------------


def test_declining_changes_nothing(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup,
        "detect",
        lambda **kw: _state(
            missing_packages=["ydotool"],
            client_ok=False,
            socket_ok=False,
            systemctl=False,
        ),
    )
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert input_setup.ensure_input() == 1
    out = capsys.readouterr().out
    # Every command was printed before the question ...
    assert "sudo dnf install -y ydotool" in out
    # ... and declining leaves the remedy visible, the system untouched.
    assert "Left unchanged" in out
    assert "clipboard" in out


def test_the_default_answer_is_no(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup, "detect", lambda **kw: _state(socket_ok=False, systemctl=False)
    )
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    assert input_setup.ensure_input() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_noninteractive_run_prints_the_commands_and_stops(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup, "detect", lambda **kw: _state(socket_ok=False, systemctl=False)
    )
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert input_setup.ensure_input() == 1
    out = capsys.readouterr().out
    assert "Non-interactive run" in out
    assert "tays setup --fix-input" in out


def test_explicit_consent_applies_the_plan_with_printed_scope(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(input_setup, "UINPUT_RULE_PATH", str(tmp_path / "99.rules"))
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    _fake_which(monkeypatch, {"udevadm", "systemctl", "sudo", "tee", "dnf"})
    bad = _state(
        missing_packages=["ydotool"],
        client_ok=False,
        uinput="unwritable",
        socket_ok=False,
    )
    good = _state()
    monkeypatch.setattr(
        input_setup,
        "detect",
        lambda **kw: bad if kw.get("include_packages", True) else good,
    )
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: True)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs.get("input")))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(input_setup.subprocess, "run", fake_run)
    assert input_setup.ensure_input(assume_yes=True) == 0
    out = capsys.readouterr().out
    # Everything that ran was printed first, with its sudo scope.
    assert "$ sudo dnf install -y ydotool" in out
    assert input_setup.UINPUT_RULE_PATH in out
    # sudo only on the privileged steps; the user unit stays user-level.
    assert calls[0][0] == ["sudo", "dnf", "install", "-y", "ydotool"]
    assert calls[1][0] == ["sudo", "tee", input_setup.UINPUT_RULE_PATH]
    assert calls[1][1] == input_setup.UINPUT_RULE.encode()
    assert [c[0] for c in calls if c[0][0] == "sudo"] == [
        ["sudo", "dnf", "install", "-y", "ydotool"],
        ["sudo", "tee", input_setup.UINPUT_RULE_PATH],
        ["sudo", "udevadm", "control", "--reload-rules"],
        ["sudo", "udevadm", "trigger", input_setup.UINPUT_NODE],
    ]
    systemctl_calls = [c[0] for c in calls if c[0][0] == "systemctl"]
    assert systemctl_calls == [
        ["systemctl", "--user", "enable", "--now", "ydotool.service"]
    ]


def test_a_complete_stack_is_a_no_op(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(input_setup, "detect", lambda **kw: _state())
    assert input_setup.ensure_input() == 0
    assert "nothing to fix" in capsys.readouterr().out


def test_an_unreachable_custom_socket_is_reported_not_fixed(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup,
        "detect",
        lambda **kw: _state(custom_socket=True, socket_ok=False, systemctl=False),
    )
    assert input_setup.ensure_input(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "your own daemon" in out
    assert "SECURITY.md" in out


def test_a_failed_step_stops_the_plan(monkeypatch, capsys):
    _fake_which(monkeypatch, set())
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    monkeypatch.setattr(
        input_setup,
        "detect",
        lambda **kw: _state(
            missing_packages=["ydotool"], client_ok=False, socket_ok=False
        ),
    )
    calls = []

    def fail_first(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1, b"", b"dnf: package not found\n")

    monkeypatch.setattr(input_setup.subprocess, "run", fail_first)
    assert input_setup.ensure_input(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "the fix stopped here" in out
    # The plan stopped at the first failure: nothing after dnf ran.
    assert calls == [["sudo", "dnf", "install", "-y", "ydotool"]]


# ---- the fallback unit write is exclusive -----------------------------------


def test_unit_write_is_exclusive(tmp_path):
    target = tmp_path / "systemd/user/ydotoold.service"
    step = input_setup.Step(what="write", write=(target, "[Unit]\n"))
    assert input_setup._run_step(step) is True
    assert target.read_text() == "[Unit]\n"
    # Never overwrite an existing file, even one we just wrote.
    assert input_setup._run_step(step) is False
    assert target.read_text() == "[Unit]\n"


# ---- detection internals ----------------------------------------------------


def test_detect_pm_finds_dnf_then_apt_get(monkeypatch):
    _fake_which(monkeypatch, {"dnf"})
    assert input_setup._detect_pm() == "dnf"
    _fake_which(monkeypatch, {"apt-get"})
    assert input_setup._detect_pm() == "apt-get"
    _fake_which(monkeypatch, set())
    assert input_setup._detect_pm() is None


def test_session_clip_follows_the_desktop(monkeypatch):
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY"):
        monkeypatch.delenv(var, raising=False)
    assert input_setup._session_clip() == "wl-copy"  # the installer's no-GUI default
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert input_setup._session_clip() == "wl-copy"
    monkeypatch.delenv("WAYLAND_DISPLAY")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert input_setup._session_clip() == "xclip"
    monkeypatch.delenv("XDG_SESSION_TYPE")
    monkeypatch.setenv("DISPLAY", ":0")
    assert input_setup._session_clip() == "xclip"


def test_custom_socket_ignores_the_session_default(monkeypatch):
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    assert input_setup._custom_socket() is False
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    # The app's own default (typing.py sets it in-process) is NOT custom.
    monkeypatch.setenv("YDOTOOL_SOCKET", "/run/user/1000/.ydotool_socket")
    assert input_setup._custom_socket() is False
    monkeypatch.setenv("YDOTOOL_SOCKET", "/tmp/mine.sock")
    assert input_setup._custom_socket() is True
    # Without XDG_RUNTIME_DIR the default is derived from the uid.
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    monkeypatch.setenv("YDOTOOL_SOCKET", f"/run/user/{os.getuid()}/.ydotool_socket")
    assert input_setup._custom_socket() is False


def test_detect_maps_missing_exes_to_distro_packages(monkeypatch):
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY", "YDOTOOL_SOCKET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    _fake_which(monkeypatch, {"dnf", "ydotool", "systemctl"})
    monkeypatch.setattr(input_setup, "uinput_state", lambda: "ok")
    monkeypatch.setattr(input_setup.input_tools, "client_supported", lambda: True)
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: True)
    state = input_setup.detect()
    assert state.pm == "dnf"
    # ffmpeg/pactl/wl-clipboard missing (ydotool present); no display -> wl-copy.
    assert state.missing_packages == ["ffmpeg-free", "pulseaudio-utils", "wl-clipboard"]
    assert state.custom_socket is False


def test_unit_lookup_reads_systemctl_show(monkeypatch):
    # A loaded unit is enabled by name ...
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "loaded\n", ""),
    )
    assert input_setup._unit_lookup() == ("enable", "ydotoold.service")

    # ... the distro's second unit name works too ...
    def second_unit(argv, **kw):
        value = "not-found" if argv[-1] == "ydotoold.service" else "loaded"
        return subprocess.CompletedProcess(argv, 0, value + "\n", "")

    monkeypatch.setattr(input_setup.subprocess, "run", second_unit)
    assert input_setup._unit_lookup() == ("enable", "ydotool.service")

    # ... both absent -> the generate case ...
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "not-found\n", ""),
    )
    assert input_setup._unit_lookup() == ("generate", None)

    # ... an unclear answer is never guessed at ...
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "static\n", ""),
    )
    assert input_setup._unit_lookup() == ("none", None)

    # ... and neither is a hang or a missing systemctl.
    def timeout(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 5)

    monkeypatch.setattr(input_setup.subprocess, "run", timeout)
    assert input_setup._unit_lookup() == ("none", None)


# ---- planning corners -------------------------------------------------------


def test_plan_without_a_package_manager_is_guidance():
    steps = input_setup.plan(
        _state(pm=None, missing_packages=["ydotool"], socket_ok=True)
    )
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "no known package manager" in steps[0].what


def test_plan_without_udevadm_is_guidance(monkeypatch, tmp_path):
    monkeypatch.setattr(input_setup, "UINPUT_RULE_PATH", str(tmp_path / "r.rules"))
    _fake_which(monkeypatch, set())
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    steps = input_setup.plan(_state(uinput="unwritable", socket_ok=False))
    guidance = [s for s in steps if s.argv is None]
    assert any("udevadm" in s.what for s in guidance)
    # The rule itself is still planned (tee needs no udevadm).
    assert any(s.argv and s.argv[0] == "tee" for s in steps)


def test_plan_reuses_an_existing_unit_file(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(input_setup, "_unit_lookup", lambda: ("generate", None))
    _fake_which(monkeypatch, {"ydotoold"})
    target = tmp_path / "systemd/user/ydotoold.service"
    target.parent.mkdir(parents=True)
    target.write_text("[Unit]\n")
    steps = input_setup.plan(_state(socket_ok=False))
    assert not any(s.write is not None for s in steps)  # never overwritten
    assert [s.argv for s in steps if s.argv] == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "ydotoold.service"],
    ]


def test_command_preview_shapes(monkeypatch):
    monkeypatch.setattr(input_setup.os, "getuid", lambda: 1000)
    write = input_setup.Step(what="w", write=(Path("/tmp/x"), "content"))
    assert input_setup._command_preview(write) == "write /tmp/x (no command)"
    assert input_setup._command_preview(input_setup.Step(what="g")) == "(guidance only)"
    run = input_setup.Step(what="r", argv=["dnf", "install", "-y", "a b"], sudo=True)
    assert input_setup._command_preview(run) == "sudo dnf install -y 'a b'"


def test_running_as_root_adds_no_sudo(monkeypatch):
    monkeypatch.setattr(input_setup.os, "getuid", lambda: 0)
    seen = []

    def fake_run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(input_setup.subprocess, "run", fake_run)
    step = input_setup.Step(what="x", argv=["dnf", "install", "-y", "pkg"], sudo=True)
    assert input_setup._command_preview(step) == "dnf install -y pkg"
    assert input_setup._run_step(step) is True
    assert seen == [["dnf", "install", "-y", "pkg"]]


def test_run_step_survives_launch_errors_and_silent_failures(monkeypatch, capsys):
    def timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 600)

    monkeypatch.setattr(input_setup.subprocess, "run", timeout)
    assert input_setup._run_step(input_setup.Step(what="x", argv=["true"])) is False
    assert "could not run" in capsys.readouterr().out

    # A failure with nothing on stderr must not invent an error line.
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, b"", b""),
    )
    assert input_setup._run_step(input_setup.Step(what="x", argv=["true"])) is False


# ---- consent at the prompt ---------------------------------------------------


def test_an_eof_at_the_prompt_is_a_decline(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup, "detect", lambda **kw: _state(socket_ok=False, systemctl=False)
    )
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))

    def eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert input_setup.ensure_input() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_answering_yes_applies_the_printed_plan(monkeypatch, capsys):
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    states = iter([_state(socket_ok=False), _state(socket_ok=True)])
    monkeypatch.setattr(input_setup, "detect", lambda **kw: next(states))
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: True)
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(input_setup.subprocess, "run", fake_run)
    assert input_setup.ensure_input() == 0
    assert calls == [["systemctl", "--user", "enable", "--now", "ydotool.service"]]
    assert (
        "->   enable and start the existing ydotool.service" in capsys.readouterr().out
    )


def test_answering_yes_still_only_prints_guidance_steps(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(
        input_setup, "detect", lambda **kw: _state(socket_ok=False, systemctl=False)
    )
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: True)
    monkeypatch.setattr(input_setup.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt="": "yes")
    assert input_setup.ensure_input() == 1
    assert "[i]  no systemctl found" in capsys.readouterr().out


# ---- the last resort and the final report ------------------------------------


def test_after_the_plan_the_fixer_starts_ydotoold_when_the_socket_is_still_down(
    monkeypatch, capsys
):
    from type_as_you_speak import system

    states = iter([_state(socket_ok=False), _state(socket_ok=True)])
    monkeypatch.setattr(input_setup, "detect", lambda **kw: next(states))
    monkeypatch.setattr(
        input_setup, "_unit_lookup", lambda: ("enable", "ydotool.service")
    )
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, b"", b""),
    )
    ticks = {"n": 0}

    def reach():
        ticks["n"] += 1
        return ticks["n"] >= 3  # the pre-check fails, one wait fails, then up

    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", reach)
    monkeypatch.setattr(input_setup, "uinput_state", lambda: "ok")
    launched = []
    monkeypatch.setattr(system, "_ensure_ydotool_daemon", lambda: launched.append(True))
    monkeypatch.setattr(input_setup.time, "sleep", lambda s: None)
    assert input_setup.ensure_input(assume_yes=True) == 0
    assert launched == [True]


@pytest.mark.parametrize(
    "final_state, expected",
    [
        (_state(client_ok=False, socket_ok=False), "declined or failed"),
        (_state(custom_socket=True, socket_ok=False), "check your own daemon"),
        (_state(socket_ok=False, uinput="ok"), "/dev/uinput writable"),
        (_state(socket_ok=False, uinput="unwritable"), "clipboard fallback"),
    ],
)
def test_the_final_report_describes_what_is_left(
    monkeypatch, capsys, final_state, expected
):
    initial = _state(socket_ok=False, systemctl=False)  # guidance-only plan
    states = iter([initial, final_state])
    monkeypatch.setattr(input_setup, "detect", lambda **kw: next(states))
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: True)
    assert input_setup.ensure_input(assume_yes=True) == 1
    assert expected in capsys.readouterr().out


# ---- the seams the GUI fix path shares (#989) --------------------------------
#
# The settings window applies the same plan through the same code: one
# implementation of the facts (consent_items), of the applying (apply_steps)
# and of the last-resort daemon start (start_daemon_last_resort). The CLI
# keeps its consent prompt; the GUI keeps its approval dialog — the
# decision lives in the caller either way.


def test_consent_items_are_the_facts_both_surfaces_show():
    steps = [
        input_setup.Step(
            what="install the missing packages (ydotool)",
            argv=["dnf", "install", "-y", "ydotool"],
            sudo=True,
        ),
        input_setup.Step(
            what="enable and start the daemon unit",
            argv=["systemctl", "--user", "enable", "--now", "ydotoold.service"],
        ),
        input_setup.Step(what="ydotoold is missing — guidance only"),
    ]
    items = input_setup.consent_items(steps)
    assert items[0] == (
        "install the missing packages (ydotool)",
        "sudo dnf install -y ydotool",
    )
    assert items[1] == (
        "enable and start the daemon unit",
        "systemctl --user enable --now ydotoold.service",
    )
    # A guidance step carries no command — it is shown, never run.
    assert items[2] == ("ydotoold is missing — guidance only", None)


def test_apply_steps_emit_the_words_and_the_commands(monkeypatch):
    monkeypatch.setattr(
        input_setup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, b"", b""),
    )
    steps = [
        input_setup.Step(what="one", argv=["true"]),
        input_setup.Step(what="two", argv=["false"], sudo=True),
        input_setup.Step(what="guidance"),
    ]
    lines: list[str] = []
    assert input_setup.apply_steps(steps, emit=lines.append) is True
    joined = "\n".join(lines)
    assert "one" in joined and "two" in joined and "guidance" in joined
    # The exact command rides the sink — every command before it runs.
    assert "true" in joined
    assert "sudo false" in joined


def test_apply_steps_stop_at_the_first_failure(monkeypatch):
    calls: list[list[str]] = []

    def fail_second(argv, **kw):
        calls.append(list(argv))
        code = 1 if "second" in argv else 0
        return subprocess.CompletedProcess(argv, code, b"", b"boom\n")

    monkeypatch.setattr(input_setup.subprocess, "run", fail_second)
    steps = [
        input_setup.Step(what="first", argv=["first"]),
        input_setup.Step(what="second", argv=["second"]),
        input_setup.Step(what="never", argv=["never"]),
    ]
    lines: list[str] = []
    assert input_setup.apply_steps(steps, emit=lines.append) is False
    # The plan stopped: the third command never ran, and the failure is
    # visible in the sink (the CLI prints the same lines).
    assert calls == [["first"], ["second"]]
    assert "boom" in "\n".join(lines)


def test_last_resort_starts_the_daemon_when_permissions_are_in_place(monkeypatch):
    from type_as_you_speak import system

    reachable = iter([False, True])
    spawned: list[bool] = []
    monkeypatch.setattr(
        input_setup.input_tools, "daemon_reachable", lambda: next(reachable)
    )
    monkeypatch.setattr(input_setup, "uinput_state", lambda: "ok")
    monkeypatch.setattr(system, "_ensure_ydotool_daemon", lambda: spawned.append(True))
    input_setup.start_daemon_last_resort(_state(socket_ok=False))
    assert spawned == [True], "the detached daemon did not start"


def test_last_resort_respects_a_custom_socket_and_an_absent_node(monkeypatch):
    from type_as_you_speak import system

    spawned: list[bool] = []
    monkeypatch.setattr(input_setup.input_tools, "daemon_reachable", lambda: False)
    monkeypatch.setattr(system, "_ensure_ydotool_daemon", lambda: spawned.append(True))
    # A socket the user manages themselves is never ours to start.
    input_setup.start_daemon_last_resort(_state(socket_ok=False, custom_socket=True))
    # Nor is a node we cannot open — permissions come first.
    monkeypatch.setattr(input_setup, "uinput_state", lambda: "missing")
    input_setup.start_daemon_last_resort(_state(socket_ok=False))
    assert spawned == []


# ---- the module entry point install.sh delegates to --------------------------


def test_module_cli_parses_its_flags(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: seen.update(kw) or 0)
    assert input_setup.main(["--ensure", "--fix-input", "--no-packages"]) == 0
    assert seen == {"assume_yes": True, "include_packages": False}
    assert input_setup.main(["--ensure", "--yes"]) == 0
    assert seen == {"assume_yes": True, "include_packages": True}
    assert input_setup.main([]) == 0
    assert seen == {"assume_yes": False, "include_packages": True}
    assert input_setup.main(["--nope"]) == 2
    assert "usage:" in capsys.readouterr().err
