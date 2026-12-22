# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""In-tree AT-SPI D-Bus client for replace-at-end (#468).

At the end of a session the dictated span is verified against the focused
field and — only when the read-back matches — replaced in place with the
final processed transcript by **select-and-type**: the span is selected
over AT-SPI and the session's keystroke path types over the selection, so
the first keystroke replaces the whole selection. The replace is atomic
and positional — no character counting, no whole-field rewrite. Pure
AT-SPI over the accessibility D-Bus bus (AF_UNIX only, so the
strict-offline seccomp guard allows it): no X11-only tools, Wayland and
X11 alike.

Why in-tree: no usable AT-SPI binding exists in the locked environment
(`pyatspi` is not on PyPI; a system-python + PyGObject helper would be a
per-distro dependency — #469 requires every installation method to work).
`dbus-next` is a single pure-Python package with no transitive deps.

Mechanism choice and wire facts, verified live against at-spi2-core on
KDE Wayland (2026-12-22), never from memory:

- Session bus `org.a11y.Bus` `/org/a11y/bus` `GetAddress()` returns the
  a11y bus address (`unix:path=…`).
- The desktop root is `org.a11y.atspi.Registry` at
  `/org/a11y/atspi/accessible/root`; `Accessible.GetChildren` returns
  `(bus_name, object_path)` pairs. Some apps expose partial trees and
  `/null` child refs — errored nodes are skipped and the walk is budgeted.
- `Accessible.GetState()` returns `au`: two uint32s forming a 64-bit state
  bitmask (`low | high << 32`, per at-spi2-core `atspi-stateset.c`).
  `STATE_FOCUSED` is bit 12.
- All text offsets, counts and lengths on the wire are UTF-16 code units
  (verified: an astral-only field counts 2). This module converts between
  Python code points and wire units at every boundary.
- `Text`: `GetText(i,i)→s`, `GetCharacterCount()→u`, `GetCaretOffset()→i`,
  `SetCaretOffset(i)→b`, `GetNSelections()→i`, `GetSelection(i)→(i,i)`,
  `SetSelection(i,i,i)→b`. `SetSelection` lands the exact span (verified:
  `GetNSelections`=1, `GetSelection(0)`=`[start, end]`); `SetCaretOffset`
  collapses the selection and lands exactly; typing over a selection
  replaces the whole selection on the first keystroke, and one Backspace
  deletes it.
- `dbus-next` calls with a non-empty body need an explicit D-Bus
  signature (`GetSelection` ⇒ `"i"`, `SetSelection` ⇒ `"iii"`,
  `GetText` ⇒ `"ii"`); omitting it marshals an empty signature
  (`SignatureBodyMismatchError`) — an earlier probe crash was exactly
  this, a probe bug, not a mechanism failure.
- Rejected alternatives, with evidence: pure AT-SPI edit ops are
  unreliable (`DeleteText(0, 5)` was honoured while `DeleteText(6, 4)`
  was a no-op and `DeleteText(17, 18)` removed a single unit — all
  returning `True`, no failure signal to react to), and
  `SetTextContents` rewrites the whole field (flattening what the bridge
  exposes), which conflicts with the dictated-span-only scope (D1).
  Typing the final before deleting the span was rejected on position: it
  lands at the field end, wrong whenever post-span text exists.

The public entry point never raises and never logs content: it returns
`"replaced"` or a short reason code for the caller to log (counts only —
the logging contract of the session). Keystroke injection belongs to the
caller (an injected `send_keys` callable): this module owns verification,
selection and the caret — it never types the field's content itself.
"""

import asyncio
from collections.abc import Callable

# ---- wire constants (the AT-SPI D-Bus protocol is frozen) -------------------
STATE_FOCUSED = 12  # bit INDEX of the focused flag; the wire carries 1 << 12
DESKTOP_DEST = "org.a11y.atspi.Registry"
DESKTOP_PATH = "/org/a11y/atspi/accessible/root"
A11Y_BUS_NAME = "org.a11y.Bus"
A11Y_BUS_PATH = "/org/a11y/bus"

WALK_BUDGET = 900  # BFS node cap for the focused-object walk
SCAN_LIMIT = 100_000  # UTF-16 units: cap for reading a whole field for verification
# Budget for each D-Bus phase (walk/read/select, post-verify). Typing the
# transcript is length-dependent and runs OUTSIDE the budget — the
# injected sender carries its own timeout — so a legitimately long
# replace is never cut short mid-keystroke.
PHASE_TIMEOUT_S = 5.0

_TEXT = "org.a11y.atspi.Text"
_ACCESSIBLE = "org.a11y.atspi.Accessible"


def utf16_len(s: str) -> int:
    """Number of UTF-16 code units the wire counts for `s`."""
    return len(s.encode("utf-16-le")) // 2


def _unwrap(v):
    """dbus-next wraps some scalar replies in a Variant — take the value."""
    return v.value if hasattr(v, "value") else v


def _decode_states(raw) -> int:
    """The official wire decode (atspi-stateset.c): states[0] | states[1]<<32."""
    if not raw:
        return 0
    lo = raw[0] if len(raw) > 0 else 0
    hi = raw[1] if len(raw) > 1 else 0
    return int(lo) | (int(hi) << 32)


async def _call(bus, dest, path, iface, member, *body, signature=""):
    from dbus_next.message import Message, MessageType

    reply = await bus.call(
        Message(
            path=path,
            interface=iface,
            member=member,
            destination=dest,
            body=list(body),
            signature=signature,
        )
    )
    if reply.message_type == MessageType.ERROR:
        # A D-Bus ERROR reply arrives as an ordinary reply whose body is the
        # error name — e.g. a half-initialised accessible that reports itself
        # focused but then answers "No such object path". Raise so every
        # caller's existing guard (skip the node, abort the phase) handles it
        # instead of mistaking the error string for field data.
        raise RuntimeError(f"{member}: {reply.body[0] if reply.body else 'error'}")
    return reply


async def _focused(bus):
    """Budgeted BFS for every focused accessible. Errored nodes are skipped:
    some apps expose partial trees, and the walk must never die on them."""
    budget = WALK_BUDGET
    queue = [(DESKTOP_DEST, DESKTOP_PATH)]
    found = []
    while queue and budget > 0:
        dest, path = queue.pop(0)
        budget -= 1
        try:
            reply = await _call(bus, dest, path, _ACCESSIBLE, "GetState")
            mask = _decode_states(_unwrap(reply.body[0]) if reply.body else None)
            if mask >> STATE_FOCUSED & 1:
                found.append((dest, path))
        except Exception:
            pass  # unreadable state — children may still be walkable
        try:
            kids = await _call(bus, dest, path, _ACCESSIBLE, "GetChildren")
        except Exception:
            continue
        for k in kids.body[0] if kids.body else []:
            kd, kp = _unwrap(k[0]), _unwrap(k[1])
            if "/null" in str(kp):
                continue
            queue.append((kd, kp))
    return found


async def _char_count(bus, dest, path):
    reply = await _call(bus, dest, path, _TEXT, "GetCharacterCount")
    return _unwrap(reply.body[0])


async def _get_text(bus, dest, path, offset, count):
    reply = await _call(
        bus, dest, path, _TEXT, "GetText", offset, count, signature="ii"
    )
    return reply.body[0]


def _span_start(field, expected):
    """Code-point index of the dictated span in `field`, or None when absent
    or ambiguous. A tail match wins — the most recent input is the last
    occurrence, and replacing it leaves any identical earlier text (the
    user's own) untouched (D1). Otherwise the span must appear exactly once;
    an ambiguous position is never guessed (D2)."""
    if field.endswith(expected):
        return len(field) - len(expected)
    first = field.find(expected)
    if first < 0 or field.find(expected, first + 1) >= 0:
        return None
    return first


async def _select_and_verify(bus, dest, path, start, end):
    """Select the span and PROVE it landed before any keystroke (the probe
    guard: on any doubt the caller aborts and the field stays untouched).
    SetSelection answers True/False; GetNSelections/GetSelection confirm
    the exact range on the wire."""
    try:
        reply = await _call(
            bus, dest, path, _TEXT, "SetSelection", 0, start, end, signature="iii"
        )
        if not _unwrap(reply.body[0]):
            return False
        reply = await _call(bus, dest, path, _TEXT, "GetNSelections")
        if _unwrap(reply.body[0]) != 1:
            return False
        reply = await _call(bus, dest, path, _TEXT, "GetSelection", 0, signature="i")
        return [_unwrap(x) for x in reply.body] == [start, end]
    except Exception:
        return False


async def _collapse_caret(bus, dest, path, offset):
    """Best-effort caret set — collapses a selection and lands exactly
    (verified). Used to deselect after a failed type; never raises."""
    try:
        reply = await _call(
            bus, dest, path, _TEXT, "SetCaretOffset", offset, signature="i"
        )
        return bool(_unwrap(reply.body[0]))
    except Exception:
        return False


async def _prepare(bus, expected, final):
    """Everything before the keystrokes: find the focused field, read it,
    identify the dictated span (D1/D2) and select it (probe first — on any
    doubt nothing is touched). Returns ``(dest, path, collapse_offset,
    want)`` — the caret offset to collapse to on failure and the exact
    expected post-state — or a reason-code string."""
    try:
        candidates = await _focused(bus)
    except Exception:
        return "no-focused"
    if not candidates:
        return "no-focused"
    readable = []
    oversized = False
    for dest, path in candidates:
        try:
            n = await _char_count(bus, dest, path)
        except Exception:
            continue  # not a text field, or unreadable
        if n > SCAN_LIMIT:
            oversized = True
            continue  # too large to read safely
        try:
            field = await _get_text(bus, dest, path, 0, n)
        except Exception:
            continue
        readable.append((dest, path, field))
    if not readable:
        return "field-too-large" if oversized else "no-field"
    # The field received exactly our keystrokes, so any target-app alteration
    # (autocorrect, smart punctuation, dropped chars) is a mismatch: strict
    # comparison is the safe direction (D2/D4). The first candidate with an
    # unambiguous span decides the outcome — never act on two fields.
    for dest, path, field in readable:
        start = _span_start(field, expected)
        if start is None:
            continue
        start16 = utf16_len(field[:start])
        end16 = start16 + utf16_len(expected)
        if not await _select_and_verify(bus, dest, path, start16, end16):
            return "select-failed"  # aborted before touching the field
        want = field[:start] + final + field[start + len(expected) :]
        return (dest, path, start16, want)
    return "verify-failed"


async def _replace_at_end(expected, final, send_keys, bus):
    """The full select-and-type flow over an established a11y bus
    connection. Never raises; returns ``"replaced"`` or a reason code."""
    # Phase A — walk, read, verify, select: budgeted D-Bus work.
    try:
        prep = await asyncio.wait_for(_prepare(bus, expected, final), PHASE_TIMEOUT_S)
    except asyncio.TimeoutError:
        return "timeout"
    if isinstance(prep, str):
        return prep
    dest, path, collapse_offset, want = prep
    # Phase B — the keystrokes over the selection. Typing the whole
    # transcript is legitimately longer than any D-Bus call, so it runs
    # outside the phase budget (the sender carries its own timeout); the
    # app holds the selection across the gap.
    try:
        ok = bool(send_keys(final))
    except Exception:
        ok = False  # a broken keystroke path counts as a complete failure
    if not ok:
        # Complete (or partial) injection failure: collapse the caret to
        # deselect, then report — never retry, never touch the field more.
        try:
            await asyncio.wait_for(
                _collapse_caret(bus, dest, path, collapse_offset), PHASE_TIMEOUT_S
            )
        except Exception:
            pass
        return "type-failed"
    # Phase C — prove the replace landed byte-exact.
    try:
        n = await asyncio.wait_for(_char_count(bus, dest, path), PHASE_TIMEOUT_S)
        back = await asyncio.wait_for(_get_text(bus, dest, path, 0, n), PHASE_TIMEOUT_S)
    except Exception:
        back = None
    return "replaced" if back == want else "post-verify-failed"


async def _run(expected, final, send_keys):
    try:
        from dbus_next.aio import MessageBus
        from dbus_next.constants import BusType
    except ImportError:
        return "no-client"
    try:
        session = await MessageBus(bus_type=BusType.SESSION).connect()
    except Exception:
        return "no-bus"
    try:
        reply = await _call(
            session, A11Y_BUS_NAME, A11Y_BUS_PATH, "org.a11y.Bus", "GetAddress"
        )
        addr = _unwrap(reply.body[0])
    except Exception:
        return "no-bus"
    finally:
        session.disconnect()
    try:
        bus = await MessageBus(bus_address=addr).connect()
    except Exception:
        return "no-bus"
    try:
        return await _replace_at_end(expected, final, send_keys, bus)
    except Exception:
        return "error"
    finally:
        try:
            bus.disconnect()
        except Exception:
            pass


def replace_span(expected: str, final: str, send_keys: Callable[[str], bool]) -> str:
    """Verify the dictated span `expected` in the focused field and replace
    it with `final` (the session's processed transcript) by select-and-type:
    the span is selected over AT-SPI and `send_keys(final)` types over the
    selection — the first keystroke replaces the whole selection.

    `send_keys` is the caller's exact keystroke path
    (``typing.type_exact``): it types `final` verbatim and returns True on
    success. An empty `final` deletes the span (the sender's documented
    empty-text gesture). The replace path must never fall back to the
    clipboard — text would land on the clipboard, not the field, which
    after a span deletion is catastrophic.

    Synchronous facade over the D-Bus client (the session is synchronous;
    do not call from inside a running event loop). Never raises: returns
    ``"replaced"`` or a short reason code — ``no-span``, ``no-client``,
    ``no-bus``, ``no-focused``, ``no-field``, ``field-too-large``,
    ``verify-failed``, ``select-failed``, ``type-failed``,
    ``post-verify-failed``, ``timeout``, ``error`` — for the caller to log
    and, on anything but ``"replaced"``, to deliver the D4 notification.
    Reason codes never carry field content.
    """
    if not expected:
        return "no-span"
    try:
        import dbus_next  # noqa: F401 — fail safe if the dep is broken
    except ImportError:
        return "no-client"
    try:
        return asyncio.run(_run(expected, final, send_keys))
    except Exception:
        return "error"
