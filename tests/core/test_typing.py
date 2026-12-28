"""Output injection (typing.py): clipboard-tool selection, whitespace / leading
space handling, the ydotool -> clipboard fallback, dry-run mode, and the notification helpers. No real keystrokes are injected (subprocess stubbed)."""

import os
import subprocess
from types import SimpleNamespace

from type_as_you_speak import runtime, session_log, typing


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


def test_clipboard_read_args_wayland(monkeypatch):
    # The read side mirrors the write side per desktop (#429 snapshot).
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.delenv("DISPLAY", raising=False)
    assert typing._clipboard_read_args() == ["wl-paste", "--no-newline"]


def test_clipboard_read_args_x11(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    assert typing._clipboard_read_args() == ["xclip", "-selection", "clipboard", "-o"]


def test_clipboard_read_args_picks_whichever_tool_is_installed(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setattr(
        typing.shutil,
        "which",
        lambda name: "/usr/bin/xclip" if name == "xclip" else None,
    )
    assert typing._clipboard_read_args() == ["xclip", "-selection", "clipboard", "-o"]
    monkeypatch.setattr(typing.shutil, "which", lambda name: None)
    assert typing._clipboard_read_args() == ["wl-paste", "--no-newline"]


# ---- the type pipeline -------------------------------------------------------


def test_dry_run_types_without_a_display(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    # Dry run reports "typed" — the pipeline ran end to end, nothing was
    # merely copied (#418 result contract).
    assert typing.make_type()("hello   world") == "typed"


def test_type_text_rejects_blank_and_paren_only(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.setattr(session_log, "log", lambda *a: None)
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
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.make_type()("hi") == "typed"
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
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    # Clipboard fallback succeeded: reported as "copied", never as "typed"
    # (#418) — the text sits on the clipboard, not in the focused window.
    assert typing.make_type()("hi") == "copied"


def test_type_text_is_false_when_every_injection_fails(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    def _run(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(typing.subprocess, "run", _run)
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.make_type()("hi") is False


# ---- replace-at-end helpers (#468) -------------------------------------------


def test_collapse_ws_preserves_leading_space():
    # The exact transform the keystroke path applies (and the typed-span
    # record goes through): runs collapse, trailing strips, a LEADING space
    # survives — commit() prepends one to separate chunks.
    assert typing.collapse_ws("  hello   world  ") == " hello world"
    assert typing.collapse_ws("plain") == "plain"


def test_type_exact_types_verbatim_without_collapse(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append((cmd, kw)) or SimpleNamespace(),
    )
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.type_exact("hi   there") is True
    cmd, kw = calls[0]
    assert cmd[:2] == ["ydotool", "type"]
    assert kw["input"] == b"hi   there"  # verbatim — no whitespace collapse
    assert "--escape=0" in cmd  # backslashes stay literal, never key escapes


def test_type_exact_empty_text_is_one_backspace(monkeypatch, tmp_path):
    # The empty final transcript deletes the selection the replace path
    # landed — one Backspace press+release, never a no-op.
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.type_exact("") is True
    assert calls == [["ydotool", "key", "14:1", "14:0"]]


def test_type_exact_never_falls_back_to_clipboard(monkeypatch, tmp_path):
    # After the replace path deleted the span, clipboard text is NOT in the
    # field: a failure is a failure (the caller notifies), never a clipboard
    # write — the clipboard route is catastrophic here.
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("DISPLAY", ":0")

    def _run(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(typing.subprocess, "run", _run)
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.type_exact("hi") is False


def test_type_exact_dry_run_injects_nothing(monkeypatch):
    # The replace path's dry run: the exact-type branch returns before
    # any subprocess call — and before the ydotool socket default is
    # set, so a dry run neither injects input nor needs a display, a
    # runtime dir or a socket (the guide: dry runs cannot inject).
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)

    def _run(cmd, **kw):
        raise AssertionError("dry run injected input")

    monkeypatch.setattr(typing.subprocess, "run", _run)
    logged: list = []
    monkeypatch.setattr(session_log, "log", logged.append)
    assert typing.type_exact("hello   there") is True
    # The log carries the character count only (the logging contract:
    # counts, never content) — and no socket/env side effect happened.
    assert logged == ["dry-run exact type: 13 chars"]
    assert "YDOTOOL_SOCKET" not in os.environ


def test_send_key_events_emits_modifier_key_release_order(monkeypatch, tmp_path):
    # Voice commands (#430): Ctrl+V goes out as ctrl press, v press+release,
    # ctrl release — the event order ydotool documents — with the shared
    # per-key delay.
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    monkeypatch.setattr(runtime, "TYPE_MS", 10)
    assert typing.send_key_events([(29, 47)]) is True
    assert calls == [
        [
            "ydotool",
            "key",
            "--key-delay",
            "10",
            "29:1",
            "47:1",
            "47:0",
            "29:0",
        ]
    ]


def test_send_key_events_sends_combos_in_order(monkeypatch, tmp_path):
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(
        typing.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.send_key_events([(29, 30), (29, 46)]) is True
    assert calls[0][4:] == [
        "29:1",
        "30:1",
        "30:0",
        "29:0",
        "29:1",
        "46:1",
        "46:0",
        "29:0",
    ]


def test_send_key_events_reports_injection_failure(monkeypatch, tmp_path):
    # No clipboard fallback exists for keystrokes: a failure is a failure
    # (the session keeps the audio and retries), never a clipboard write.
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    def _run(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(typing.subprocess, "run", _run)
    monkeypatch.setattr(session_log, "log", lambda *a: None)
    assert typing.send_key_events([(29, 47)]) is False


def test_send_key_events_empty_combo_list_is_false(monkeypatch):
    assert typing.send_key_events([]) is False


def test_send_key_events_dry_run_injects_nothing(monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)

    def _run(cmd, **kw):
        raise AssertionError("dry run injected input")

    monkeypatch.setattr(typing.subprocess, "run", _run)
    logged: list = []
    monkeypatch.setattr(session_log, "log", logged.append)
    assert typing.send_key_events([(29, 47)]) is True
    # Counts only — never the command's content (the logging contract).
    assert logged == ["dry-run key events: 1 combo(s), 4 events"]
    assert "YDOTOOL_SOCKET" not in os.environ


def test_notify_ready_announces_ready(monkeypatch):
    # #774: the ready announcement fires at preparation end (the go-ahead),
    # not on first speech — the first-speech Listening prompt is dropped.
    events: list = []
    monkeypatch.setattr(
        "type_as_you_speak.cli._notify", lambda summary, body: events.append(summary)
    )
    typing.notify_ready()
    assert events == ["Dictation ready"]


def test_notify_done_fires_and_swallows_errors(monkeypatch):
    # notify_done goes through the shared helper (#794), whose which guard
    # needs notify-send to be present — patched here so the test is
    # hermetic; the dry-run silence contract lives in test_dry_run.py.
    monkeypatch.setattr(
        "type_as_you_speak.system.shutil.which", lambda name: f"/usr/bin/{name}"
    )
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


def test_key_event_count_lives_with_the_injection_backend():
    # #807: the ydotool event arithmetic — each combo element presses and
    # releases, two events per element — was defined twice: once in the
    # injection backend and once in the session loop's voice-command log.
    # One owner, and the formula stays out of the session.
    from pathlib import Path

    import type_as_you_speak

    assert typing.key_event_count([(42,)]) == 2
    assert typing.key_event_count([(29, 47), (42,)]) == 6
    pkg = Path(type_as_you_speak.__file__).parent
    offenders = [
        p.name
        for p in sorted(pkg.glob("*.py"))
        if p.name != "typing.py" and "2 * len(combo)" in p.read_text(encoding="utf-8")
    ]
    assert not offenders, f"the event formula duplicated outside typing.py: {offenders}"
