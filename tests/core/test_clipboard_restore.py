"""Clipboard fallback save/restore (#429): the fallback snapshots the
user's clipboard before the first overwrite, hands it to a detached
restore helper at session end, and the helper puts it back only while
the clipboard still holds the dictation text. Every clipboard tool is
stubbed — nothing here touches a real desktop, and the only clipboard
content in this file is synthetic."""

import io
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import _cliprestore, session_log, typing


PREVIOUS = b"previous clipboard \xe2\x80\x94 synthetic probe"
DICTATED = "café — synthetic probe"


@pytest.fixture(autouse=True)
def _reset_fallback_state():
    """The fallback state is module-level (the session-end handoff is
    driven from session.py while the snapshot is taken inside
    make_type()); keep every test hermetic about it."""
    yield
    typing._clip_saved = None
    typing._clip_snapshot_done = False
    typing._clip_last = None


@pytest.fixture
def wayland_env(monkeypatch, tmp_path):
    """The fallback environment the input tests use: Wayland display,
    no dry run, ydotool socket pointed at a dead path."""
    monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "test-display")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("YDOTOOL_SOCKET", str(tmp_path / "ydotool.sock"))


@pytest.fixture
def wayland(wayland_env, monkeypatch):
    """ydotool absent (every call fails), clipboard tools stubbed and
    recorded. The wl-paste stub answers with PREVIOUS — a readable
    clipboard to snapshot."""
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        if args[0] == "ydotool":
            raise subprocess.CalledProcessError(1, args)
        if args[0] == "wl-paste":
            return subprocess.CompletedProcess(args, 0, stdout=PREVIOUS)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(typing.subprocess, "run", run)
    return calls


def _tools(calls):
    return [args[0] for args, _ in calls]


def _payload(snapshot=PREVIOUS, last=DICTATED.encode()):
    """The length-prefixed stdin protocol of the restore helper."""
    return (
        struct.pack(">Q", len(snapshot))
        + snapshot
        + struct.pack(">Q", len(last))
        + last
    )


# ---- save side: snapshot before the first overwrite -------------------------


def test_first_fallback_snapshots_the_clipboard_before_overwriting(wayland):
    type_text = typing.make_type()
    assert type_text("Hello there") == "copied"
    # ydotool fails -> snapshot read -> overwrite: the snapshot must be
    # taken BEFORE the copy, and kept for the session-end handoff.
    assert _tools(wayland) == ["ydotool", "wl-paste", "wl-copy"]
    assert typing._clip_saved == PREVIOUS
    assert typing._clip_last == "Hello there"


def test_later_chunks_do_not_snapshot_again(wayland):
    type_text = typing.make_type()
    type_text("Hello there")
    type_text("More words")
    # The snapshot is a once-per-session event; later overwrites must
    # not re-read (and must not capture the dictation text itself).
    assert _tools(wayland) == [
        "ydotool",
        "wl-paste",
        "wl-copy",
        "ydotool",
        "wl-copy",
    ]


def test_unreadable_clipboard_never_blocks_the_copy(wayland_env, monkeypatch):
    def run(args, **kwargs):
        if args[0] in ("wl-paste", "ydotool"):
            raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(typing.subprocess, "run", run)
    type_text = typing.make_type()
    # A snapshot that cannot be read is no reason to withhold delivery:
    # the copy still happens (the old behaviour), the handoff stays quiet.
    assert type_text("Hello there") == "copied"
    assert typing._clip_saved is None


def test_restore_disabled_never_reads_the_clipboard(wayland, monkeypatch):
    monkeypatch.setattr(typing.runtime, "CLIPBOARD_RESTORE_S", 0.0)
    type_text = typing.make_type()
    assert type_text("Hello there") == "copied"
    # No restore scheduled -> no reason to read (and expose) the clipboard.
    assert "wl-paste" not in _tools(wayland)
    assert typing._clip_saved is None


def test_dry_run_never_touches_the_clipboard(wayland, monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    type_text = typing.make_type()
    assert type_text("Hello there") == "typed"
    assert wayland == []


# ---- handoff: the detached restore helper ------------------------------------


def test_schedule_restore_hands_off_over_a_stdin_pipe(wayland, monkeypatch):
    spawned = []

    class _Stdin:
        def __init__(self):
            self.data = b""

        def write(self, blob):
            self.data += blob

        def close(self):
            pass

    def popen(args, **kwargs):
        child = SimpleNamespace(stdin=_Stdin())
        spawned.append((args, kwargs, child))
        return child

    monkeypatch.setattr(typing.subprocess, "Popen", popen)
    type_text = typing.make_type()
    type_text(DICTATED)
    typing.schedule_clipboard_restore()

    assert len(spawned) == 1
    args, kwargs, child = spawned[0]
    # The same detached-child pattern as `tays toggle`: its own session,
    # so the restore outlives the session process without the session
    # lingering on its lock.
    assert args == [
        sys.executable,
        "-m",
        "type_as_you_speak._cliprestore",
        str(typing.runtime.CLIPBOARD_RESTORE_S),
    ]
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] == subprocess.PIPE
    # The snapshot and the dictation text travel on the pipe — never in
    # argv, the environment or a file (privacy contract: clipboard
    # content never touches arguments or logs).
    assert child.stdin.data == _payload()
    # The handoff consumes the session state: a second call is a no-op.
    assert typing._clip_saved is None
    assert typing._clip_last is None
    typing.schedule_clipboard_restore()
    assert len(spawned) == 1


def test_schedule_restore_without_a_fallback_is_a_no_op(wayland, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("restore helper launched without a fallback")

    monkeypatch.setattr(typing.subprocess, "Popen", explode)
    typing.make_type()  # fresh session state, nothing copied
    typing.schedule_clipboard_restore()


def test_restore_helper_launch_failure_logs_the_cause_identifier(wayland, monkeypatch):
    type_text = typing.make_type()
    type_text(DICTATED)  # the fallback delivered: state for the handoff
    logged: list = []
    monkeypatch.setattr(session_log, "log", logged.append)

    def explode(args, **kwargs):
        raise OSError("synthetic launch detail — must never reach the log")

    monkeypatch.setattr(typing.subprocess, "Popen", explode)
    # A launch failure never fails the session: it is logged with the
    # cause identifier (#957: the type plus the frame positions, never
    # the message), and the handoff state is consumed anyway — best-effort
    # and idempotent, never retried.
    typing.schedule_clipboard_restore()
    assert len(logged) == 1
    assert logged[0].startswith("clipboard restore helper launch failed: OSError @")
    assert "synthetic launch detail" not in logged[0]
    assert typing._clip_saved is None
    assert typing._clip_last is None
    typing.schedule_clipboard_restore()  # nothing left to hand off
    assert len(logged) == 1


def test_restore_helper_handoff_failure_logs_the_cause_identifier(wayland, monkeypatch):
    type_text = typing.make_type()
    type_text(DICTATED)
    logged: list = []
    monkeypatch.setattr(session_log, "log", logged.append)

    class _BrokenStdin:
        def write(self, blob):
            raise OSError("synthetic pipe detail — must never reach the log")

        def close(self):
            raise AssertionError("close must not run after a failed write")

    child = SimpleNamespace(stdin=_BrokenStdin())
    monkeypatch.setattr(typing.subprocess, "Popen", lambda args, **kw: child)
    # The child launched but the stdin handoff broke: logged with the
    # cause identifier (#957: the type plus the frame positions, never
    # the message), the session continues, and the consumed state is not
    # retried.
    typing.schedule_clipboard_restore()
    assert len(logged) == 1
    assert logged[0].startswith("clipboard restore helper handoff failed: OSError @")
    assert "synthetic pipe detail" not in logged[0]
    assert typing._clip_saved is None
    assert typing._clip_last is None


# ---- the done notification ---------------------------------------------------


@pytest.fixture
def notify_send_present(monkeypatch):
    """The shared notify helper skips when notify-send is not installed
    (#794 — notify_done routes through it now) — these tests pin the
    body logic, not the machine's packages."""
    monkeypatch.setattr(
        "type_as_you_speak.system.shutil.which", lambda name: f"/usr/bin/{name}"
    )


def _done_body(calls):
    notes = [args for args, _ in calls if args[0] == "notify-send"]
    assert notes, "no done notification fired"
    return notes[-1][-1]


def test_done_notification_says_the_text_is_on_the_clipboard(
    wayland, notify_send_present
):
    type_text = typing.make_type()
    type_text("Hello there")
    typing.notify_done()
    body = _done_body(wayland)
    # The fallback delivers on the clipboard, not in the focused window:
    # the done signal must say so (#429), and warn that it reverts.
    assert "clipboard" in body
    assert typing.runtime.CLIPBOARD_RESTORE_S > 0
    assert "previous clipboard" in body


def test_done_notification_without_a_fallback_is_unchanged(
    wayland, notify_send_present
):
    typing.make_type()
    typing.notify_done()
    assert _done_body(wayland) == "Dictation finished."


def test_done_notification_omits_the_restore_note_when_restore_is_disabled(
    wayland, notify_send_present, monkeypatch
):
    monkeypatch.setattr(typing.runtime, "CLIPBOARD_RESTORE_S", 0.0)
    type_text = typing.make_type()
    type_text("Hello there")  # the fallback delivered, restore not scheduled
    typing.notify_done()
    body = _done_body(wayland)
    # The clipboard warning stands; the restore promise does not —
    # nothing was scheduled, so no previous clipboard comes back.
    assert body == "The text is on the clipboard — paste it where you need it."


# ---- restore side: the detached helper ---------------------------------------


@pytest.fixture
def helper_tools(monkeypatch):
    """Stub the helper's clipboard calls: reads answer with CURRENT,
    writes are recorded."""
    monkeypatch.setenv("WAYLAND_DISPLAY", "test-display")
    monkeypatch.delenv("DISPLAY", raising=False)
    state = SimpleNamespace(current=DICTATED.encode(), calls=[])

    def run(args, **kwargs):
        state.calls.append((args, kwargs))
        if args[0] == "wl-paste":
            if state.current is None:
                raise subprocess.CalledProcessError(1, args)
            return subprocess.CompletedProcess(args, 0, stdout=state.current)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(_cliprestore.subprocess, "run", run)
    return state


def test_read_payload_round_trips_and_rejects_truncation():
    snapshot, last = _cliprestore.read_payload(io.BytesIO(_payload()))
    assert (snapshot, last) == (PREVIOUS, DICTATED.encode())
    with pytest.raises(ValueError):
        _cliprestore.read_payload(io.BytesIO(_payload()[:-2]))


def test_restore_puts_the_snapshot_back_when_the_guard_matches(helper_tools):
    assert _cliprestore.restore(PREVIOUS, DICTATED.encode()) is True
    args, kwargs = helper_tools.calls[-1]
    assert args[0] == "wl-copy"
    assert kwargs["input"] == PREVIOUS


def test_restore_leaves_a_changed_clipboard_alone(helper_tools):
    helper_tools.current = b"something the user copied since"
    assert _cliprestore.restore(PREVIOUS, DICTATED.encode()) is False
    # Only the guard read happened — the clipboard was not touched.
    assert [args[0] for args, _ in helper_tools.calls] == ["wl-paste"]


def test_restore_with_an_unreadable_clipboard_touches_nothing(helper_tools):
    helper_tools.current = None
    assert _cliprestore.restore(PREVIOUS, DICTATED.encode()) is False
    assert [args[0] for args, _ in helper_tools.calls] == ["wl-paste"]


def test_main_waits_the_delay_then_restores(helper_tools, monkeypatch):
    slept = []
    monkeypatch.setattr(_cliprestore.time, "sleep", slept.append)
    assert _cliprestore.main(["30.0"], io.BytesIO(_payload())) == 0
    assert slept == [30.0]
    # The guard matched (the clipboard still holds the dictation text),
    # so the previous clipboard went back.
    assert helper_tools.calls[-1][0][0] == "wl-copy"


def test_main_with_a_bad_delay_never_touches_the_clipboard(monkeypatch):
    def explode(args, **kwargs):
        raise AssertionError("clipboard contacted on a malformed launch")

    monkeypatch.setattr(_cliprestore.subprocess, "run", explode)
    assert _cliprestore.main([], io.BytesIO(_payload())) == 0
    assert _cliprestore.main(["not-a-number"], io.BytesIO(_payload())) == 0


def test_main_with_a_truncated_payload_never_touches_the_clipboard(monkeypatch):
    def explode(args, **kwargs):
        raise AssertionError("clipboard contacted on a truncated payload")

    monkeypatch.setattr(_cliprestore.subprocess, "run", explode)
    assert _cliprestore.main(["30.0"], io.BytesIO(_payload()[:-2])) == 0


# ---- copy-on-end (#920): the opt-in end-of-session copy ----------------------


def test_copy_for_end_places_the_final_text_on_the_clipboard(wayland):
    assert typing.copy_for_end(DICTATED) is True
    # One write, the desktop's own clipboard tool — and no snapshot read:
    # the user asked for the text to stay, so no #429 restore rides this.
    assert _tools(wayland) == ["wl-copy"]
    assert wayland[0][1].get("input") == DICTATED.encode()


def test_copy_for_end_never_puts_the_text_in_arguments(wayland):
    typing.copy_for_end(DICTATED)
    args, kwargs = wayland[0]
    assert DICTATED not in " ".join(args)  # stdin only — the argv contract
    assert kwargs.get("input") == DICTATED.encode()


def test_copy_for_end_empty_text_is_a_no_op(wayland):
    assert typing.copy_for_end("   ") is False
    assert wayland == []


def test_copy_for_end_dry_run_never_touches_the_clipboard(wayland, monkeypatch):
    monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    assert typing.copy_for_end(DICTATED) is False
    assert wayland == []


def test_copy_for_end_failure_logs_the_type_only(wayland, monkeypatch):
    def explode(args, **kwargs):
        raise OSError("no clipboard tool")

    monkeypatch.setattr(typing.subprocess, "run", explode)
    lines = []
    monkeypatch.setattr(session_log, "log", lines.append)
    assert typing.copy_for_end(DICTATED) is False
    assert any("copy-on-end" in m for m in lines)
    assert not any(DICTATED in m for m in lines)  # counts/categories only


def test_copy_for_end_success_logs_counts_only(wayland, monkeypatch):
    lines = []
    monkeypatch.setattr(session_log, "log", lines.append)
    typing.copy_for_end(DICTATED)
    assert any("copy-on-end" in m for m in lines)
    assert not any(DICTATED in m for m in lines)  # the text never rides a log
