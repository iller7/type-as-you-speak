import os
import subprocess
import sys

import pytest

from type_as_you_speak import engine


@pytest.fixture
def input_commands(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "test-display")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(engine.subprocess, "run", run)
    return calls


def test_input_preserves_unicode_spacing_and_shell_characters_via_stdin(
    input_commands,
):
    type_text = engine.make_type()
    assert type_text("  café   $HOME; `echo unsafe`\n")
    args, options = input_commands[0]
    assert options["input"] == " café $HOME; `echo unsafe`".encode()
    assert "--file=-" in args
    assert "--escape=0" in args
    assert all("café" not in arg for arg in args)
    assert args[args.index("--key-delay") + 1] == str(engine.TYPE_MS)
    assert args[args.index("--key-hold") + 1] == str(engine.TYPE_MS)
    assert options.get("shell", False) is False
    assert options["timeout"] == 30


@pytest.mark.parametrize("text", ["", " \n\t ", "(background noise)"])
def test_empty_or_annotation_only_text_never_starts_an_input_command(
    input_commands, text
):
    type_text = engine.make_type()
    assert type_text(text) is False
    assert input_commands == []


def test_injection_failure_preserves_text_in_clipboard_fallback(
    input_commands, monkeypatch
):
    def run(args, **kwargs):
        input_commands.append((args, kwargs))
        if args[0] == "ydotool":
            raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(engine.subprocess, "run", run)
    type_text = engine.make_type()
    assert type_text(" café")
    args, options = input_commands[-1]
    assert args == ["wl-copy"]
    assert options["input"] == " café".encode()


def test_input_and_clipboard_failure_return_failure_without_transcript_logs(
    monkeypatch, input_commands, capsys
):
    secret = "synthetic private phrase"

    def fail(args, **kwargs):
        raise subprocess.CalledProcessError(1, args, stderr=secret)

    monkeypatch.setattr(engine.subprocess, "run", fail)
    type_text = engine.make_type()
    assert type_text(secret) is False
    assert secret not in capsys.readouterr().err


def test_dry_run_never_starts_input_or_clipboard_commands(input_commands, monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    type_text = engine.make_type()
    assert type_text("Synthetic words.")
    assert input_commands == []


@pytest.mark.parametrize(
    "wayland,x11,expected",
    [
        ("wayland-0", ":1", ["wl-copy"]),
        (None, ":1", ["xclip", "-selection", "clipboard"]),
    ],
)
def test_clipboard_selection_uses_display_protocol_not_desktop_name(
    monkeypatch, wayland, x11, expected
):
    for name, value in [("WAYLAND_DISPLAY", wayland), ("DISPLAY", x11)]:
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Sway")
    assert engine._clipboard_args() == expected


@pytest.mark.parametrize("failure", [FileNotFoundError, subprocess.TimeoutExpired])
def test_missing_or_timed_out_helper_uses_stdin_clipboard(
    monkeypatch, input_commands, failure
):
    def run(args, **kwargs):
        input_commands.append((args, kwargs))
        if args[0] == "ydotool":
            if failure is subprocess.TimeoutExpired:
                raise failure(args, 30)
            raise failure("synthetic missing helper")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(engine.subprocess, "run", run)
    assert engine.make_type()("PUBLIC_CANARY")
    # ydotool fails -> snapshot read -> clipboard copy (#429): the fallback
    # reads the previous clipboard before the first overwrite.
    assert len(input_commands) == 3
    assert [args[0] for args, _ in input_commands] == [
        "ydotool",
        "wl-paste",
        "wl-copy",
    ]
    assert input_commands[-1][0] == ["wl-copy"]
    assert input_commands[-1][1]["input"] == b"PUBLIC_CANARY"
    assert all("PUBLIC_CANARY" not in arg for args, _ in input_commands for arg in args)


def test_interrupted_typing_does_not_retry_on_clipboard(monkeypatch, input_commands):
    def interrupt(args, **kwargs):
        input_commands.append((args, kwargs))
        raise KeyboardInterrupt

    monkeypatch.setattr(engine.subprocess, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        engine.make_type()("PUBLIC_CANARY")
    assert len(input_commands) == 1


@pytest.mark.parametrize("unsupported_stdin", [False, True])
def test_real_child_gets_canary_only_on_stdin(
    tmp_path, monkeypatch, capfd, unsupported_stdin
):
    # Replace desktop executables, keeping real subprocess pipes and inheritance.
    canary = r" PUBLIC_CANARY \n $HOME; `echo unsafe` café"
    report = tmp_path / "result"
    helper = f"""#!{sys.executable}
import os
from pathlib import Path
import sys
canary = {canary!r}
assert all("PUBLIC_CANARY" not in arg for arg in sys.argv)
assert all("PUBLIC_CANARY" not in value for value in os.environ.values())
assert sys.stdin.buffer.read() == canary.encode()
print(canary)
print(canary, file=sys.stderr)
if Path(sys.argv[0]).name == 'ydotool' and {unsupported_stdin!r}:
    sys.exit(2)
Path({str(report)!r}).write_text(Path(sys.argv[0]).name)
"""
    for name in ("ydotool", "wl-copy"):
        executable = tmp_path / name
        executable.write_text(helper)
        executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("WAYLAND_DISPLAY", "test-display")
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    assert engine.make_type()(canary)
    assert report.read_text() == ("wl-copy" if unsupported_stdin else "ydotool")
    captured = capfd.readouterr()
    assert "PUBLIC_CANARY" not in captured.out + captured.err
