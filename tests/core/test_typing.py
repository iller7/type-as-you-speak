"""Output injection (typing.py): clipboard-tool selection, whitespace / leading
space handling, the ydotool -> clipboard fallback, dry-run mode, and the unmute
and notification helpers. No real keystrokes are injected (subprocess stubbed)."""

import subprocess
from types import SimpleNamespace

from type_as_you_speak import runtime, typing


# ---- clipboard tool selection ------------------------------------------------


def test_clipboard_args_wayland(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.delenv("DISPLAY", raising=False)
    assert typing._clipboard_args() == ["wl-copy"]


def test_clipboard_args_x11(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    assert typing._clipboard_args() == ["xclip", "-selection", "clipboard"]


def test_clipboard_args_picks_whichever_tool_is_installed(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setattr(
        typing.shutil,
        "which",
        lambda name: "/usr/bin/xclip" if name == "xclip" else None,
    )
    assert typing._clipboard_args() == ["xclip", "-selection", "clipboard"]
    monkeypatch.setattr(typing.shutil, "which", lambda name: None)
    assert typing._clipboard_args() == ["wl-copy"]


# ---- the type pipeline -------------------------------------------------------


def test_dry_run_types_without_a_display(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.setattr(runtime, "_log", lambda *a: None)
    assert typing.make_type()("hello   world") is True


def test_type_text_rejects_blank_and_paren_only(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.setattr(runtime, "_log", lambda *a: None)
    type_text = typing.make_type()
    assert type_text("") is False
    assert type_text("   ") is False
    assert type_text("(filler noise)") is False


def test_make_type_sets_the_ydotool_socket_when_live(monkeypatch, tmp_path):
    import os

    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    typing.make_type()
    assert os.environ["YDOTOOL_SOCKET"] == str(tmp_path / ".ydotool_socket")


def test_type_text_uses_ydotool_when_it_succeeds(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls: list = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    monkeypatch.setattr(runtime, "_log", lambda *a: None)
    assert typing.make_type()("hi") is True
    assert calls and calls[0][0] == "ydotool"


def test_type_text_falls_back_to_clipboard_when_ydotool_fails(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("DISPLAY", ":0")

    def _run(cmd, **kw):
        if cmd[0] == "ydotool":
            raise subprocess.CalledProcessError(1, cmd)
        return SimpleNamespace()

    monkeypatch.setattr(typing.subprocess, "run", _run)
    monkeypatch.setattr(runtime, "_log", lambda *a: None)
    assert typing.make_type()("hi") is True  # clipboard fallback succeeded


def test_type_text_is_false_when_every_injection_fails(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    def _run(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(typing.subprocess, "run", _run)
    monkeypatch.setattr(runtime, "_log", lambda *a: None)
    assert typing.make_type()("hi") is False


# ---- unmute + notifications --------------------------------------------------


def test_unmute_out_unmutes_the_default_sink(monkeypatch):
    calls: list = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    typing.unmute_out()
    assert calls and calls[0][0] == "pactl" and calls[0][-1] == "0"


def test_unmute_out_swallows_errors(monkeypatch):
    def _run(cmd, **kw):
        raise OSError("no pactl")

    monkeypatch.setattr(typing.subprocess, "run", _run)
    typing.unmute_out()  # must not raise


def test_notify_ready_announces_listening(monkeypatch):
    events: list = []
    monkeypatch.setattr(
        "type_as_you_speak.cli._notify", lambda summary, body: events.append(summary)
    )
    typing.notify_ready()
    assert events == ["Listening…"]


def test_notify_done_fires_and_swallows_errors(monkeypatch):
    calls: list = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    typing.notify_done()
    assert any(c[0] == "notify-send" for c in calls)

    def _run(cmd, **kw):
        raise OSError("no notify-send")

    monkeypatch.setattr(typing.subprocess, "run", _run)
    typing.notify_done()  # must not raise
