# Tests for the in-tree AT-SPI client (#468): a fake bus scripts the field
# state and records the wire sequence — no D-Bus, no display, no mic.
# The mechanism is select-and-type: the client selects the dictated span,
# the injected sender types over the selection, the client reads back.
import asyncio
import functools
import sys
from types import SimpleNamespace

from dbus_next.message import MessageType

from type_as_you_speak import atspi
from type_as_you_speak.atspi import (
    _decode_states,
    _replace_at_end,
    replace_span,
    utf16_len,
)

FOCUSED_BIT = 1 << atspi.STATE_FOCUSED


def _reply(body):
    """A wire-faithful successful reply: dbus_next delivers method returns
    with ``message_type == METHOD_RETURN``; the client must ignore the rest."""
    return SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=body)


def _sync(coro_fn):
    """The suite carries no async pytest plugin: each test drives its own
    event loop, exactly like the synchronous ``replace_span`` facade does
    in production."""

    @functools.wraps(coro_fn)
    def wrapper(*args, **kwargs):
        return asyncio.run(coro_fn(*args, **kwargs))

    return wrapper


class FakeBus:
    """Emulates the AT-SPI wire for scripted apps. Each app is one node:
    focused bit + optional text field. Text offsets are UTF-16 units, like
    the real wire; GetText/SetSelection work in UTF-16 units. GetState
    replies match the wire shape: one `au` argument, i.e. body
    ``[[low, high]]``.

    App dict options beyond dest/focused/text/children:
      state_error   — GetState raises (partial-tree apps)
      no_text       — the node has no readable Text interface
      refuse_select — SetSelection answers False (write refused)
      move_select   — SetSelection answers True but the app moves the
                      selection elsewhere (never lands our span)
      refuse_caret  — SetCaretOffset raises
      dead          — the node reports itself but its Text calls answer a
                      D-Bus ERROR (a stale accessible, as a QTextEdit's
                      second focused child does live)"""

    def __init__(self, roots):
        # Flatten the tree: every node reachable from the given roots is on
        # the bus (the real walk reaches apps through the desktop root).
        self.nodes = {}
        queue = list(roots)
        while queue:
            n = queue.pop(0)
            if n["path"] not in self.nodes:
                self.nodes[n["path"]] = n
                queue.extend(n.get("children", []))
        self.log = []  # (path, member, body) in wire order

    def _node(self, path):
        node = self.nodes.get(path)
        if node is None:
            raise RuntimeError(f"no such object: {path}")
        return node

    async def call(self, message):
        node = self._node(message.path)
        member = message.member
        body = list(message.body)
        self.log.append((message.path, member, body))
        if member == "GetState":
            if node.get("state_error"):
                raise RuntimeError("state unreadable")
            lo = FOCUSED_BIT if node.get("focused") else 0
            return _reply([[lo, 0]])
        if member == "GetChildren":
            if node.get("state_error") and node.get("children_error"):
                raise RuntimeError("children unreadable")
            return _reply([[(c["dest"], c["path"]) for c in node.get("children", [])]])
        if node.get("dead"):
            # A stale accessible: it answers the walk but every Text call is
            # a D-Bus ERROR (arrives as a normal reply carrying the name).
            return SimpleNamespace(
                message_type=MessageType.ERROR, body=["No such object path"]
            )
        if node.get("no_text") or node.get("text") is None:
            raise RuntimeError("no Text interface")
        text = node["text"]
        raw = text.encode("utf-16-le")
        if member == "GetCharacterCount":
            return _reply([len(raw) // 2])
        if member == "GetText":
            offset, count = body
            return _reply([raw[offset * 2 : (offset + count) * 2].decode("utf-16-le")])
        if member == "SetSelection":
            _, start, end = body
            if node.get("refuse_select"):
                return _reply([False])
            node["selection"] = (0, 0) if node.get("move_select") else (start, end)
            return _reply([True])
        if member == "GetNSelections":
            return _reply([1 if node.get("selection") else 0])
        if member == "GetSelection":
            start, end = node.get("selection") or (0, 0)
            return _reply([start, end])
        if member == "SetCaretOffset":
            if node.get("refuse_caret"):
                raise RuntimeError("caret refused")
            node["selection"] = None  # a caret collapses any selection
            node["caret"] = body[0]
            return _reply([True])
        raise RuntimeError(f"unexpected call: {member}")


def _node(
    text="",
    focused=True,
    children=(),
    dest="org.test.app1",
    path="/org/app/field",
    **flags,
):
    node = {
        "dest": dest,
        "path": path,
        "focused": focused,
        "text": text,
        "children": list(children),
        "selection": None,
    }
    node.update(flags)
    return node


def _root(*children):
    return {
        "dest": atspi.DESKTOP_DEST,
        "path": atspi.DESKTOP_PATH,
        "focused": False,
        "text": None,
        "children": list(children),
    }


def _sender(node, ok=True, stored=None):
    """The injected keystroke path, faithfully: typing over the selection
    replaces the whole selection on the first keystroke (empty text = one
    Backspace deleting it). `stored` types something the app did not ask
    for (autocorrect et al) — the post-verify must catch it."""

    def send(text):
        if not ok:
            return False
        sel = node.get("selection")
        if sel is None:
            return False  # nothing selected — the replace path never landed
        raw = node["text"].encode("utf-16-le")
        start, end = sel
        payload = (stored if stored is not None else text).encode("utf-16-le")
        node["text"] = (raw[: start * 2] + payload + raw[end * 2 :]).decode("utf-16-le")
        node["selection"] = None
        return True

    return send


async def _run(node, expected, final, **sender_kw):
    bus = FakeBus([_root(node)])
    return await _replace_at_end(expected, final, _sender(node, **sender_kw), bus)


# ---- the happy path ---------------------------------------------------------


@_sync
async def test_replace_in_place_preserves_post_span_text():
    node = _node(text="ALPHA beta gamma DELTA")
    outcome = await _run(node, "beta gamma", "GAMMA EPSILON")
    assert outcome == "replaced"
    assert node["text"] == "ALPHA GAMMA EPSILON DELTA"


@_sync
async def test_replace_selects_before_typing():
    # The wire sequence must prove the selection landed before any keystroke
    # could reach the field: SetSelection -> GetNSelections -> GetSelection.
    node = _node(text="ALPHA beta gamma DELTA")
    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "GAMMA EPSILON", _sender(node), bus)
    assert outcome == "replaced"
    seq = [m for _, m, _ in bus.log]
    # The probe guard immediately follows the selection: the exact range is
    # confirmed on the wire before any keystroke could reach the field.
    i = seq.index("SetSelection")
    assert seq[i : i + 3] == ["SetSelection", "GetNSelections", "GetSelection"]
    set_sel = next(b for _, m, b in bus.log if m == "SetSelection")
    assert set_sel == [0, 6, 16]  # "ALPHA " prefix (6) + span length (10)


@_sync
async def test_tail_anchor_replaces_the_last_occurrence():
    # The span occurs twice; the last one is ours (typed last) — the earlier
    # identical text is the user's and stays untouched (D1).
    node = _node(text="note beta gamma end beta gamma")
    outcome = await _run(node, "beta gamma", "FINAL")
    assert outcome == "replaced"
    assert node["text"] == "note beta gamma end FINAL"


@_sync
async def test_ambiguous_span_leaves_the_field_alone():
    # Two occurrences, none at the tail: the position is a guess — never act.
    node = _node(text="beta gamma middle beta gamma tail")
    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "FINAL", _sender(node), bus)
    assert outcome == "verify-failed"
    assert node["text"] == "beta gamma middle beta gamma tail"
    assert not any(m == "SetSelection" for _, m, _ in bus.log)


@_sync
async def test_span_absent_leaves_the_field_alone():
    node = _node(text="nothing of ours here")
    outcome = await _run(node, "beta gamma", "FINAL")
    assert outcome == "verify-failed"
    assert node["text"] == "nothing of ours here"


@_sync
async def test_empty_final_deletes_only_the_span():
    # One Backspace over the selection: the span goes, the rest stays.
    node = _node(text="ALPHA beta gamma DELTA")
    outcome = await _run(node, "beta gamma", "")
    assert outcome == "replaced"
    assert node["text"] == "ALPHA  DELTA"


# ---- fail-safe paths (D4): the field is never touched on doubt --------------


@_sync
async def test_no_focused_node():
    node = _node(text="hello", focused=False)
    outcome = await _run(node, "hello", "FINAL")
    assert outcome == "no-focused"
    assert node["text"] == "hello"


@_sync
async def test_unreadable_field():
    node = _node(text=None)  # no Text interface
    outcome = await _run(node, "hello", "FINAL")
    assert outcome == "no-field"


@_sync
async def test_error_reply_node_is_skipped_not_fatal():
    # Live regression (#468): a QTextEdit exposes a second focused child
    # whose Text calls answer a D-Bus ERROR ("No such object path"). The
    # ERROR must be skipped like any other unreadable node — the real
    # sibling still gets its span replaced.
    dead = _node(text=None, path="/org/app/dead", dest="org.test.dead", dead=True)
    live = _node(text="ALPHA beta gamma DELTA", path="/org/app/field")
    bus = FakeBus([_root(dead, live)])
    outcome = await _replace_at_end("beta gamma", "FINAL", _sender(live), bus)
    assert outcome == "replaced"
    assert live["text"] == "ALPHA FINAL DELTA"


@_sync
async def test_only_error_reply_nodes_reads_as_no_field():
    # The ERROR string must never masquerade as field content: a sole dead
    # node is "no-field", not a crash and not a span search through the
    # error text.
    dead = _node(text=None, dead=True)
    outcome = await _run(dead, "hello", "FINAL")
    assert outcome == "no-field"


@_sync
async def test_field_too_large_is_not_read(monkeypatch):
    monkeypatch.setattr(atspi, "SCAN_LIMIT", 5)
    node = _node(text="far too long to read")
    outcome = await _run(node, "long", "FINAL")
    assert outcome == "field-too-large"
    assert node["text"] == "far too long to read"


@_sync
async def test_select_refused_aborts_before_typing():
    node = _node(text="ALPHA beta gamma DELTA", refuse_select=True)
    typed = []

    def send(text):
        typed.append(text)
        return True

    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "FINAL", send, bus)
    assert outcome == "select-failed"
    assert typed == []  # no keystroke was ever sent
    assert node["text"] == "ALPHA beta gamma DELTA"


@_sync
async def test_select_moved_by_the_app_aborts():
    # SetSelection answered True but the app put the selection elsewhere:
    # typing would land in the wrong place — abort on the read-back probe.
    node = _node(text="ALPHA beta gamma DELTA", move_select=True)
    outcome = await _run(node, "beta gamma", "FINAL")
    assert outcome == "select-failed"
    assert node["text"] == "ALPHA beta gamma DELTA"


@_sync
async def test_type_failure_collapses_the_caret():
    node = _node(text="ALPHA beta gamma DELTA")
    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "FINAL", lambda t: False, bus)
    assert outcome == "type-failed"
    assert node["text"] == "ALPHA beta gamma DELTA"  # nothing typed
    caret = [b for _, m, b in bus.log if m == "SetCaretOffset"]
    assert caret == [[6]]  # collapsed to the span start — deselected


@_sync
async def test_caret_failure_is_swallowed():
    node = _node(text="ALPHA beta gamma DELTA", refuse_caret=True)
    outcome = await _run(node, "beta gamma", "FINAL", ok=False)
    assert outcome == "type-failed"  # never raises, even when recovery fails


@_sync
async def test_broken_sender_counts_as_failure():
    node = _node(text="ALPHA beta gamma DELTA")

    def send(text):
        raise RuntimeError("ydotool exploded")

    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "FINAL", send, bus)
    assert outcome == "type-failed"
    assert node["text"] == "ALPHA beta gamma DELTA"


@_sync
async def test_app_altered_the_text_fails_post_verify():
    # The keystrokes went in, but the field does not hold what we expected
    # (autocorrect, smart punctuation): report, never retry, never touch more.
    node = _node(text="ALPHA beta gamma DELTA")
    outcome = await _run(node, "beta gamma", "FINAL", stored="FINAL!")
    assert outcome == "post-verify-failed"
    assert node["text"] == "ALPHA FINAL! DELTA"


@_sync
async def test_first_of_two_focused_fields_wins():
    # Pathological (two focused readable fields): act on the first candidate
    # with an unambiguous span; the second field is never touched.
    first = _node(text="ALPHA beta gamma DELTA", path="/org/app/one")
    second = _node(
        text="ALPHA beta gamma DELTA", path="/org/app/two", dest="org.test.app2"
    )
    bus = FakeBus([_root(first, second)])
    outcome = await _replace_at_end("beta gamma", "FINAL", _sender(first), bus)
    assert outcome == "replaced"
    assert first["text"] == "ALPHA FINAL DELTA"
    assert second["text"] == "ALPHA beta gamma DELTA"


# ---- budgets, wire shapes, public guards ------------------------------------


@_sync
async def test_phase_timeout(monkeypatch):
    monkeypatch.setattr(atspi, "PHASE_TIMEOUT_S", 0.0)

    async def slow_prepare(*args):
        await asyncio.Event().wait()  # never completes

    monkeypatch.setattr(atspi, "_prepare", slow_prepare)
    bus = FakeBus([_root(_node(text="x"))])
    assert await _replace_at_end("x", "y", lambda t: True, bus) == "timeout"


@_sync
async def test_walk_survives_errored_nodes():
    # Partial-tree apps: a node whose state is unreadable but whose children
    # are walkable — the focused leaf must still be found.
    leaf = _node(text="hello", path="/org/app/deep/leaf")
    middle = _node(text=None, path="/org/app/deep", children=[leaf], state_error=True)
    bus = FakeBus([_root(middle)])
    outcome = await _replace_at_end("hello", "FINAL", _sender(leaf), bus)
    assert outcome == "replaced"
    assert leaf["text"] == "FINAL"


def test_state_decode():
    assert _decode_states([FOCUSED_BIT, 0]) >> atspi.STATE_FOCUSED & 1
    assert _decode_states([0, 1]) == 1 << 32
    assert _decode_states([]) == 0
    assert _decode_states(None) == 0


def test_utf16_len_counts_surrogates():
    assert utf16_len("a😀b") == 4  # 1 + 2 (surrogate pair) + 1


@_sync
async def test_utf16_wire_offsets():
    # An astral character before the span: the wire offsets must be UTF-16
    # units (emoji = 2), not Python code points (emoji = 1).
    node = _node(text="🚀 beta gamma end")
    bus = FakeBus([_root(node)])
    outcome = await _replace_at_end("beta gamma", "FINAL", _sender(node), bus)
    assert outcome == "replaced"
    assert node["text"] == "🚀 FINAL end"
    set_sel = next(b for _, m, b in bus.log if m == "SetSelection")
    assert set_sel == [0, utf16_len("🚀 "), utf16_len("🚀 beta gamma")]
    assert set_sel[1] == 3 != 2  # wire units, not code points


def test_public_guard_empty_expected():
    assert replace_span("", "final", lambda t: True) == "no-span"


def test_public_guard_missing_client(monkeypatch):
    monkeypatch.setitem(sys.modules, "dbus_next", None)
    assert replace_span("span", "final", lambda t: True) == "no-client"


def test_public_guard_run_failure(monkeypatch):
    async def boom(*args):
        raise RuntimeError("bus died")

    monkeypatch.setattr(atspi, "_run", boom)
    assert replace_span("span", "final", lambda t: True) == "error"


# ---- the public facade drives the real bus flow (only connections mocked) ---


class _StubSession:
    """Stands in for the session-bus connection during the a11y-bus lookup."""

    def __init__(self, address="unix:path=/fake/a11y-bus", fail=False):
        self.address = address
        self.fail = fail
        self.disconnected = False

    async def call(self, msg):
        if self.fail:
            raise RuntimeError("GetAddress refused")
        return _reply([self.address])

    def disconnect(self):
        self.disconnected = True


def _stub_message_bus(monkeypatch, *, session=None, a11y=None):
    """Patch dbus_next.aio.MessageBus so _run's two-stage connection returns
    `session` (the a11y-bus lookup) then `a11y` (the field bus). Pass an
    Exception instance for either to fail that connection."""

    class _StubMessageBus:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def connect(self):
            if "bus_address" in self.kwargs:
                if isinstance(a11y, Exception):
                    raise a11y
                return a11y
            if isinstance(session, Exception):
                raise session
            return session

    import dbus_next.aio

    monkeypatch.setattr(dbus_next.aio, "MessageBus", _StubMessageBus)


def test_facade_replaces_through_the_real_bus_flow(monkeypatch):
    # The synchronous facade drives the real _run: session bus -> GetAddress
    # -> a11y bus -> select-and-type. Only the two connections are mocked.
    node = _node(text="ALPHA beta gamma DELTA")
    session = _StubSession()
    _stub_message_bus(monkeypatch, session=session, a11y=FakeBus([_root(node)]))
    assert replace_span("beta gamma", "FINAL", _sender(node)) == "replaced"
    assert node["text"] == "ALPHA FINAL DELTA"
    assert session.disconnected  # the lookup bus is released


def test_facade_no_session_bus(monkeypatch):
    _stub_message_bus(monkeypatch, session=RuntimeError("no session bus"))
    assert replace_span("span", "final", lambda t: True) == "no-bus"


def test_facade_no_a11y_address(monkeypatch):
    _stub_message_bus(monkeypatch, session=_StubSession(fail=True))
    assert replace_span("span", "final", lambda t: True) == "no-bus"


def test_facade_no_a11y_bus(monkeypatch):
    _stub_message_bus(
        monkeypatch, session=_StubSession(), a11y=RuntimeError("a11y refused")
    )
    assert replace_span("span", "final", lambda t: True) == "no-bus"


def test_facade_flow_error_is_reported(monkeypatch):
    async def boom(*args):
        raise RuntimeError("flow died")

    monkeypatch.setattr(atspi, "_replace_at_end", boom)
    _stub_message_bus(monkeypatch, session=_StubSession(), a11y=FakeBus([]))
    assert replace_span("span", "final", lambda t: True) == "error"
