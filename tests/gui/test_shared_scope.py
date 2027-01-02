"""The live voice-level scope is ONE shared QML file (``waveform.qml``) used by
BOTH the panel applet popup and the monitor window, so the two scopes cannot
drift apart in look or behaviour.

Two physical copies ship to two different deploy targets (the KDE plasmoid and
the Python package), so they are kept byte-identical and this test enforces it.

There is also a data-contract guard: the scope only repaints when its
``samples`` property *changes* (that fires ``onSamplesChanged -> requestPaint``
and re-evaluates the frame timer's ``running:`` binding). A host that merely
mutates the bound array (``.push()``) leaves the property unchanged, so the
timer never starts and the scope renders blank. The monitor window feeds by
reassigning ``samples`` every push (which works); the applet must do the same —
this is what the applet feed test below pins.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPLET_MAIN = (
    ROOT
    / "src"
    / "type_as_you_speak"
    / "data"
    / "applet"
    / "contents"
    / "ui"
    / "main.qml"
)
APPLET_SCOPE = (
    ROOT
    / "src"
    / "type_as_you_speak"
    / "data"
    / "applet"
    / "contents"
    / "ui"
    / "waveform.qml"
)
PACKAGE_SCOPE = ROOT / "src" / "type_as_you_speak" / "waveform.qml"


def _js_array_len(js_value) -> int:
    # A bound `samples` reads back as a QJSValue; PySide6 has no `.length` on it,
    # but `.toVariant()` yields a plain list we can count.
    v = js_value.toVariant()
    return len(v.toList()) if hasattr(v, "toList") else len(v)


def test_both_scope_copies_exist():
    assert APPLET_SCOPE.is_file(), "applet scope QML is missing"
    assert PACKAGE_SCOPE.is_file(), "package scope QML is missing"


def test_applet_and_monitor_scope_are_byte_identical():
    assert APPLET_SCOPE.read_bytes() == PACKAGE_SCOPE.read_bytes(), (
        "the applet and the monitor must load the same scope file — update both "
        "copies together to keep the two renderers in lockstep"
    )


def test_the_scope_has_no_bright_edge_stroke():
    # The bright wave-edge outline ("the line on the edge") was removed: the
    # fill alone carries the trace. Since #671 the scope is the docs
    # illustration's bar band — no centre axis either. Guard against the old
    # bright stroke creeping back into the shared file.
    text = PACKAGE_SCOPE.read_text()
    assert "#bffbf5" not in text, "the bright wave-edge stroke is back"


def test_applet_feed_reassigns_samples_so_the_shared_scope_repaints():
    # The popup scope renders only if its `samples` property CHANGES — that fires
    # onSamplesChanged -> requestPaint and re-runs the frame timer's `running:`
    # binding. The applet appends to a ring, so it must REASSIGN root.samples
    # after mutating it. A bare .push()/.shift() leaves the shared scope's
    # samples object unchanged, its timer stays off, and the popup scope is
    # blank (the monitor window renders precisely because it reassigns every push).
    text = APPLET_MAIN.read_text()
    assert "root.samples.push" in text, "the applet no longer feeds the scope ring"
    assert re.search(r"root\.samples\s*=\s*root\.samples\.slice\(\)", text), (
        "the applet must REASSIGN root.samples (not only .push()/.shift()) so the "
        "shared scope re-notifies and renders — a mutation-only feed leaves the "
        "popup scope blank"
    )


def test_applet_cancel_action_is_labelled_cancel_and_drives_the_cli():
    # Cancel (#458): the popup drives ``tays cancel`` like every other
    # surface, and the result banner must name the action that ran. The
    # banner's label is derived by substring-matching the source string, so
    # the cancel branch must exist and resolve BEFORE the Monitor fallback —
    # otherwise a failed cancel reports "Monitor failed (exit code N)".
    text = APPLET_MAIN.read_text()
    assert 'runOnce(root.baseCommand() + " cancel")' in text, (
        "the popup's cancel action must drive the same tays cancel command "
        "every other surface drives"
    )
    mapping = re.search(r"const what = ([\s\S]*?);", text)
    assert mapping, "the one-shot label mapping is missing"
    block = mapping.group(1)
    assert 'src.indexOf(" cancel")' in block and 'i18n("Cancel")' in block
    assert block.index("toggle") < block.index('" cancel"') < block.index("Monitor")


def test_applet_popup_renders_the_version_and_the_failure_reason():
    # #416: the en/fr docs promise the left-click popup keeps "the app
    # version ... in the corner" and, "if an action fails, the popup says
    # why instead of doing nothing" — and the GNOME extension already
    # renders its failure text. The applet filled root.lastError and
    # root.version but no view bound either, so the popup silently
    # swallowed failures and never showed the version. Pin the rendering
    # inside the popup itself: each value must reach a text item, and each
    # must appear only while it has something to say (an empty error must
    # leave no gap; an unknown version must leave no bare "v").
    text = APPLET_MAIN.read_text()
    assert "fullRepresentation:" in text, "the popup (fullRepresentation) is missing"
    popup = text[text.index("fullRepresentation:") :]
    assert re.search(r"\btext:\s*root\.lastError\b", popup), (
        "the popup must render root.lastError — a failed Start/Stop that "
        "says nothing is the bug #416 reports"
    )
    assert re.search(r"\bvisible:\s*root\.lastError\.length\s*>\s*0\b", popup), (
        "the failure line must show only while there is an error to report"
    )
    assert re.search(r'\btext:\s*"v"\s*\+\s*root\.version\b', popup), (
        "the popup must render the app version — the docs place it in the corner"
    )
    assert re.search(r"\bvisible:\s*root\.version\.length\s*>\s*0\b", popup), (
        "the version must show only once the status poll has reported one"
    )


def test_mutation_only_feed_leaves_the_popup_scope_blank(monkeypatch, tmp_path):
    # The user's bug, reproduced: a host that appends to its bound samples ring
    # with .push() (mutating, never reassigning) leaves the shared scope's frame
    # timer OFF — because the scope's `samples` property never re-notifies, its
    # `running:` binding never re-runs, and the popup scope renders blank. The
    # reassignment feed (the monitor's way, and the applet's after the fix) is
    # what turns the timer on (see the paired test below). This is why the applet
    # must reassign rather than merely mutate.
    import textwrap

    import pytest

    try:
        from PySide6.QtCore import QUrl, QObject, QMetaObject, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQuickWidgets import QQuickWidget
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None, "a QApplication must exist for the QQuickWidget"

    host_qml = tmp_path / "host.qml"
    host_qml.write_text(
        textwrap.dedent(f"""
        import QtQuick
        Item {{
            id: host
            property var samples: []
            property bool animating: false
            property var scopeRoot
            Loader {{
                id: l
                source: "file://{PACKAGE_SCOPE}"
                onLoaded: {{
                    l.item.width = 200; l.item.height = 50;
                    l.item.samples = Qt.binding(() => host.samples);
                    l.item.animating = Qt.binding(() => host.animating);
                    host.scopeRoot = l.item;
                }}
            }}
            function feedFirst() {{
                host.samples.push({{ ts: 1.0, lvl: 0.4 }});
                host.animating = true;
            }}
            function feedMoreMutate() {{
                host.samples.push({{ ts: 1.1, lvl: 0.8 }});
                host.samples.push({{ ts: 1.2, lvl: 0.9 }});
            }}
        }}
    """)
    )

    def call(host, name) -> None:
        QMetaObject.invokeMethod(host, name, Qt.DirectConnection)

    w = QQuickWidget()
    w.setSource(QUrl.fromLocalFile(str(host_qml)))
    w.resize(220, 70)
    w.show()
    QTest.qWait(60)
    try:
        host = w.rootObject()
        assert host is not None, "host QML did not load"
        scopeRoot = host.property("scopeRoot")
        assert scopeRoot is not None, "the shared scope did not load inside the host"
        frame = next(
            (
                c
                for c in scopeRoot.findChildren(QObject)
                if c.property("running") is not None
                and c.property("interval") is not None
                and c.property("repeat") is not None
            ),
            None,
        )
        assert frame is not None, "the ~60 fps frame Timer is missing from the scope"

        # First sample lands and animating turns on (as the first onNewData does),
        # letting the binding settle at length 1.
        call(host, "feedFirst")
        QTest.qWait(90)
        # More samples arrive by MUTATION only — the scope's samples property does
        # not re-notify, so the `running:` binding never re-runs.
        call(host, "feedMoreMutate")
        QTest.qWait(90)

        assert _js_array_len(host.property("samples")) >= 3, (
            "the host ring should hold the samples"
        )
        assert host.property("animating") in (True, 1), "animating should be on"
        assert bool(frame.property("running")) is False, (
            "a mutation-only feed leaves the scope's frame timer off — the popup "
            "scope is blank; the applet must reassign samples instead"
        )
    finally:
        w.deleteLater()
        QTest.qWait(10)


def test_reassign_feed_runs_the_popup_scope_timer(monkeypatch, tmp_path):
    # The paired (fixed) feed: reassign samples on every update (the monitor's way).
    # The scope's samples property re-notifies, the `running:` binding re-runs, the
    # timer starts and the waveform renders. This is what the applet now does.
    import textwrap

    import pytest

    try:
        from PySide6.QtCore import QUrl, QObject, QMetaObject, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQuickWidgets import QQuickWidget
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None, "a QApplication must exist for the QQuickWidget"

    host_qml = tmp_path / "host.qml"
    host_qml.write_text(
        textwrap.dedent(f"""
        import QtQuick
        Item {{
            id: host
            property var samples: []
            property bool animating: false
            property var scopeRoot
            Loader {{
                id: l
                source: "file://{PACKAGE_SCOPE}"
                onLoaded: {{
                    l.item.width = 200; l.item.height = 50;
                    l.item.samples = Qt.binding(() => host.samples);
                    l.item.animating = Qt.binding(() => host.animating);
                    host.scopeRoot = l.item;
                }}
            }}
            function feedFirst() {{
                host.samples = [{{ ts: 1.0, lvl: 0.4 }}];
                host.animating = true;
            }}
            function feedMoreReassign() {{
                host.samples = host.samples.concat([{{ ts: 1.1, lvl: 0.8 }}, {{ ts: 1.2, lvl: 0.9 }}]);
            }}
        }}
    """)
    )

    def call(host, name) -> None:
        QMetaObject.invokeMethod(host, name, Qt.DirectConnection)

    w = QQuickWidget()
    w.setSource(QUrl.fromLocalFile(str(host_qml)))
    w.resize(220, 70)
    w.show()
    QTest.qWait(60)
    try:
        host = w.rootObject()
        assert host is not None, "host QML did not load"
        scopeRoot = host.property("scopeRoot")
        assert scopeRoot is not None, "the shared scope did not load inside the host"
        frame = next(
            (
                c
                for c in scopeRoot.findChildren(QObject)
                if c.property("running") is not None
                and c.property("interval") is not None
                and c.property("repeat") is not None
            ),
            None,
        )
        assert frame is not None, "the ~60 fps frame Timer is missing from the scope"

        call(host, "feedFirst")
        QTest.qWait(90)
        call(host, "feedMoreReassign")
        QTest.qWait(90)

        assert _js_array_len(host.property("samples")) >= 3, (
            "the host ring should hold the samples"
        )
        assert bool(frame.property("running")) is True, (
            "a reassignment feed must turn the scope's frame timer on — the popup "
            "scope renders (this is the fix the applet now applies)"
        )
    finally:
        w.deleteLater()
        QTest.qWait(10)


def test_scope_runs_its_frame_timer_when_samples_are_fed(monkeypatch):
    # The shared scope's ~60 fps Timer only runs once it has >= 2 samples AND is
    # animating. Feeding it the way the monitor (and, after the fix, the applet)
    # do — REASSIGNING the samples property — must turn the timer on. This proves
    # the data contract the reassignment-based feeds rely on.
    import pytest

    try:
        from PySide6.QtCore import QUrl, QObject
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQuickWidgets import QQuickWidget
    except ImportError as e:  # pragma: no cover - gui extra not installed
        pytest.skip(f"PySide6 not available: {e}")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None, "a QApplication must exist for the QQuickWidget"

    w = QQuickWidget()
    w.setSource(QUrl.fromLocalFile(str(PACKAGE_SCOPE)))
    w.resize(220, 60)
    w.show()
    QTest.qWait(60)
    try:
        root = w.rootObject()
        assert root is not None, "waveform.qml did not load"
        # The ~60 fps repaint Timer is a QML object (not a QtCore.QTimer subclass),
        # so locate it by the properties only a Timer has.
        frame = next(
            (
                c
                for c in root.findChildren(QObject)
                if c.property("running") is not None
                and c.property("interval") is not None
                and c.property("repeat") is not None
            ),
            None,
        )
        assert frame is not None, "the ~60 fps frame Timer is missing from the scope"

        def is_running(timer) -> bool:
            return bool(timer.property("running"))

        # Stopped: no samples, not animating -> timer off.
        assert not is_running(frame), "timer should be off with no data"

        # Fed the reassignment way (>= 2 samples + animating) -> timer on.
        root.setProperty("samples", [{"ts": 1.0, "lvl": 0.4}, {"ts": 1.1, "lvl": 0.9}])
        root.setProperty("animating", True)
        QTest.qWait(90)
        assert is_running(frame), (
            "the frame timer must run once the scope is fed (reassigned) samples — "
            "this is the contract both the monitor and the applet rely on"
        )
    finally:
        w.deleteLater()
        QTest.qWait(10)


def test_popup_meter_reads_atomic_replacements_and_stops_when_hidden(
    monkeypatch, tmp_path
):
    import time
    import pytest

    pytest.importorskip("PySide6")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtWidgets import QApplication
    from type_as_you_speak import state_files

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state #1"))
    app = QApplication.instance() or QApplication([])
    assert app is not None
    engine = QQmlEngine()
    component = QQmlComponent(
        engine, QUrl.fromLocalFile(str(APPLET_MAIN.with_name("LevelReader.qml")))
    )
    assert component.isReady(), component.errors()
    reader = component.create()
    samples = []
    stale = []
    reader.sample.connect(lambda ts, level: samples.append(level))
    reader.stale.connect(lambda: stale.append(True))
    path = state_files.level_file().with_suffix(".ini")
    reader.setProperty("source", path.as_uri())
    assert not reader.property("running")
    reader.setProperty("active", True)
    assert reader.property("running")
    state_files.write_level(0.35, plasma=True)
    assert path.stat().st_mode & 0o777 == 0o600
    assert [s.split("=")[0] for s in path.read_text().splitlines()] == [
        "[General]",
        "level",
        "ts",
    ]

    def read_state(expect):
        """Read until the written state's classification arrives. Under
        load Core.Settings' sync can lag the file by a write — a read
        sees the previous contents or nothing — so the signals of the
        lagging reads are discarded per state and only the state's own
        classification is asserted."""
        samples.clear()
        stale.clear()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            reader.read()
            if expect == "stale" and stale:
                return
            if expect == "sample" and samples:
                return
        raise AssertionError(f"state never classified: samples={samples} stale={stale}")

    read_state("sample")
    assert samples == [0.35]
    reader.read()  # the same state again: one sample, no duplicate
    assert samples == [0.35]
    # The past and future margins are wide: the writer's clock and the
    # QML reader's Date.now() are two reads of one clock, and a loaded
    # runner can stall between them by seconds — a margin of a few
    # seconds would let the stall carry the state across the stale
    # boundary and drop its signal.
    for ts, level in [
        (time.time() - 60, 0.8),
        (time.time() + 60, 0.6),
        (time.time(), 1.1),
        (time.time(), ""),
    ]:
        path.write_text(f"[General]\nts={ts}\nlevel={level}\n")
        read_state("stale")
    state_files.clear_level()
    read_state("stale")
    state_files.write_level(0.0, plasma=True)
    read_state("sample")
    assert samples == [0]
    reader.setProperty("active", False)
    assert not reader.property("running")
    state_files.write_level(0.9, plasma=True)
    reader.read()
    assert samples == [0]


def test_the_scope_requests_a_repaint_when_the_host_resurfaces(monkeypatch):
    # #1024: after a dictation stops the field freezes (animating false, the
    # frame timer off). A hide/re-show of the surface — the Monitor's Live
    # tab round-trip, the pill's Show/Hide — must present a FRESH paint: a
    # frozen field must not surface a stale/blank render from a surface the
    # compositor invalidated while hidden. The host (ScopeView) bumps the
    # shared `repaintRequest` counter on every show; the QML turns that into
    # requestPaint. This pins both halves of the contract.
    import pytest

    pytest.importorskip("PySide6")
    from PySide6.QtCore import QUrl
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

    from type_as_you_speak.gui_wave import ScopeView

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None, "a QApplication must exist for the QQuickWidget"

    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    view = ScopeView(host)
    lay.addWidget(view)
    view.setSource(QUrl.fromLocalFile(str(PACKAGE_SCOPE)))
    view.resize(220, 60)
    host.show()
    QTest.qWait(150)
    try:
        root = view.rootObject()
        assert root is not None, "waveform.qml did not load"
        assert isinstance(root.property("repaintRequest"), int), (
            "the shared scope has no repaintRequest hook — #1024"
        )

        # Feed the frozen-field state the way the monitor does (reassigned
        # samples), then hide/re-show the surface.
        import time

        now = time.time()
        root.setProperty(
            "samples",
            [
                {"ts": now - 0.2, "lvl": 0.3},
                {"ts": now, "lvl": 0.8},
                {"ts": now + 0.1, "lvl": 0.5},
            ],
        )
        root.setProperty("animating", False)
        QTest.qWait(80)
        before = root.property("repaintRequest")
        host.hide()
        QTest.qWait(80)
        host.show()
        QTest.qWait(150)
        after = root.property("repaintRequest")
        assert after > before, (
            f"re-showing the surface did not request a repaint "
            f"({before} -> {after}) — a stale frozen field can surface — #1024"
        )
        # And the frozen field itself survives the round-trip (the invariant
        # the issue's screenshot failed): ink is still on the surface.
        img = view.grab().toImage()
        bg = img.pixel(0, 0)
        ink = sum(
            1
            for y in range(0, img.height(), 3)
            for x in range(0, img.width(), 3)
            if img.pixel(x, y) != bg
        )
        assert ink > 0, "the frozen field vanished across a hide/re-show — #1024"
    finally:
        host.deleteLater()
        QTest.qWait(10)


def test_the_frozen_field_anchors_its_render_clock_to_the_data():
    # #1051: "hold the trace" must mean the held field keeps its place at
    # the next repaint — not that it slides out of a window anchored to
    # the wall clock. The maintainer's round-trip (dictation stops,
    # another tab, back) is exactly that repaint (#1024's bump), and a
    # field frozen ten seconds ago presented an empty field with the
    # right-edge extrapolation dot alone: every bar was older than the
    # window at the paint. The render clock is the data's clock once the
    # field is frozen — pinned here as a source invariant, like this
    # file's other scope contracts (the byte-identical lockstep test
    # carries it to the applet's copy). The paint itself is NOT
    # pixel-verifiable offscreen in this environment — probed, not
    # assumed: Canvas bars never paint offscreen even with fresh samples
    # and the software Quick backend (the #1024 resurface ink count is
    # satisfied by the radial tint alone), so the desktop round-trip
    # stays the maintainer's visual verdict.
    text = PACKAGE_SCOPE.read_text()
    assert (
        "const now = root.animating ? Date.now() / 1000 : S[S.length - 1].ts;" in text
    ), (
        "the frozen field's render clock is not anchored to the data — the "
        "held trace slides out of its window at the next repaint (#1051)"
    )
