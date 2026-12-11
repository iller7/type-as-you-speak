// SPDX-License-Identifier: AGPL-3.0-only
// type-as-you-speak — Plasma 6 panel applet.
//
// The icon is always present: grey while the dictation session is stopped,
// red while it is live. Both icons are installed into the icon theme
// (hicolor) — that is where Plasma looks for applet icons.
//
// LEFT-CLICK: the dictation box — a text box + a visualizer in one popup.
//   • The text box GRABS and KEEPS keyboard focus for the whole session.
//     The engine types into the focused window (ydotool synthetic keys), so
//     while the box is focused the words land directly in it — you watch them
//     populate. No transport, no mirroring: the box IS the transcript.
//   • The visualizer (5-bar meter) tracks YOUR VOICE in real time: it is
//     driven by the engine's live audio level (published every audio chunk),
//     not by the lagging text commits. While a session runs it reads that
//     small level file at a bounded rate (~10 reads/s of a ~30-byte file);
//     when stopped, nothing is read.
//   • The box starts small and grows with your text (scrolls after the cap),
//     so it is never a wall.
//   • Start/Stop, Copy, Clear and the Settings gear are plain click actions:
//     they are set to Qt.NoFocus so they can NEVER steal focus from the box
//     (a focused button is exactly what let a stray Space/Enter kill the
//     session before).
//   • It is a place to dictate into when you are not already sitting in a
//     document. If you ARE in a document and focus is on it, the engine types
//     there instead — the box is just a convenient target.
//
// RIGHT-CLICK: Start/Stop + Settings (kept deliberately short).
//
// State is polled from `tays status --json` every two seconds, so the icon
// mirrors a session started from anywhere (CLI, GUI, or here).
//
// Commands run through Plasma's "executable" data source, which runs each
// source through a shell (KProcess::setShellCommand). The engine does not
// re-run a source string it has already connected, so every run gets a
// UNIQUE source: a trailing shell comment (` #123`) is ignored by the shell
// but makes the source unique — `tays toggle #42` still runs `tays toggle`.
// File reads use `$HOME` (expanded by that shell) so they do not depend on
// parsing this file's own URL — that was the bug that left the old meter dead.
//
// Settings open via `tays gui --detach`: the CLI launches the window in its
// own session and returns at once, so this applet is never held "busy" for
// the lifetime of the window. A 20-second watchdog clears `busy` anyway —
// the buttons must never die.

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    // ----- state -------------------------------------------------------------
    property bool running: false
    property string phase: "stopped"
    property bool busy: false            // a start/stop/settings command is in flight
    property bool statusOk: false        // the last status poll produced JSON
    property string detail: ""          // e.g. "small.en on NVIDIA GeForce RTX 5090 (CUDA)"
    property string lastError: ""       // shown in the popup when an action fails
    property int nonce: 0
    property string version: ""         // from `tays status --json`

    // Emitted whenever the rolling level history changes. The waveform Canvas
    // lives inside fullRepresentation (a separate QML scope from these root
    // functions), so an id there is not reachable from handleLevel/handleStatus
    // directly. A root signal + a Connections inside the popup (where the
    // Canvas IS in scope) is the clean way to request a repaint across that
    // boundary.
    signal repaint()

    // Live voice level (0–1), from the engine's level file. Pulled up fast on
    // a loud sample, eased down between — classic VU ballistics.
    // Rolling history of recent input levels (0–1), oldest → newest. The
    // waveform visualizer draws the last ~60 of these (the engine now publishes
    // a level ~30×/sec, so this is ~2 s of live speech). Pushed in handleLevel.
    property var levelHistory: []

    property bool justCopied: false     // transient "Copied" confirmation
    property real _lastTypedLogMs: 0.0  // throttles the "text landed" canary to ~1/s

    // ----- command resolution ------------------------------------------------
    // The applet is installed under $HOME/.local/share/plasma/plasmoids/, so
    // $HOME is derivable from this file's own URL (QML itself cannot read
    // environment variables). Used only as the first candidate; the fallback
    // candidates use `$HOME`, which the shell expands regardless.
    function homePath() {
        const parts = Qt.resolvedUrl.toString().replace("file://", "").split("/");
        const i = parts.indexOf(".local");
        if (i > 1) {
            return "/" + parts.slice(0, i).join("/");
        }
        return "";
    }

    property int cmdIndex: 0

    function candidateCommands() {
        const list = [];
        const home = root.homePath();
        if (home.length > 0) {
            list.push(home + "/.local/share/type-as-you-speak/venv/bin/python -m type_as_you_speak");
            list.push(home + "/.local/bin/tays");
        }
        list.push("$HOME/.local/bin/tays");
        list.push("tays");
        return list;
    }

    function baseCommand() {
        const list = candidateCommands();
        return list[root.cmdIndex % list.length];
    }

    // ----- command runner ------------------------------------------------------
    Plasma5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []

        onNewData: function(source, data) {
            // Pull the JSON line out of the payload (keys: "stdout",
            // "stderr", "exit code", "exit status").
            let json = "";
            for (const k in data) {
                if (String(k) === "exit code" || String(k) === "exit status") continue;
                const lines = String(data[k]).split("\n");
                for (let i = 0; i < lines.length && json.length === 0; i++) {
                    const v = lines[i].trim();
                    if (v.length === 0 || v.charAt(0) !== "{") continue;
                    try { JSON.parse(v); json = v; } catch (e) { /* not JSON */ }
                }
            }

            if (String(source).indexOf(" status --json") !== -1) {
                root.handleStatus(json);
                return;
            }

            if (String(source).indexOf("level.json") !== -1) {
                root.handleLevel(json);
                return;
            }

            // One-shot actions (toggle / gui).
            const exit = data["exit code"] === undefined ? -1 : parseInt(data["exit code"], 10);
            const what = String(source).indexOf(" toggle") !== -1
                ? i18n("Start/Stop") : i18n("Settings");
            if (exit === 0) {
                root.lastError = "";
                console.log("type-as-you-speak applet: " + what + " ok");
            } else {
                let msg = "";
                try {
                    const err = String(data["stderr"] || "").trim();
                    if (err.length > 0) {
                        msg = " — " + err.split("\n").pop().slice(0, 120);
                    }
                } catch (e) {}
                root.lastError = i18n("%1 failed (exit code %2).", what, exit) + msg;
                console.warn("type-as-you-speak applet: " + what + " exit=" + exit +
                             " out=" + String(data["stdout"] || "").slice(0, 200));
            }
            root.busy = false;
        }
    }

    // Every run gets a unique source string (see the header comment).
    function runOnce(cmd) {
        root.nonce = (root.nonce + 1) % 1000000;
        const src = cmd + " #" + root.nonce;
        exec.disconnectSource(src);
        exec.connectSource(src);
    }

    // Poll the session state every two seconds so the icon mirrors a session
    // started from anywhere (CLI, GUI, or here). Each poll is a fresh run —
    // the engine will not re-run a source it has seen before.
    Timer {
        id: pollTimer
        interval: 2000
        running: true
        repeat: true
        onTriggered: {
            if (!root.busy) {
                runOnce(root.baseCommand() + " status --json");
            }
        }
    }

    // Live voice meter: while a session runs, read the engine's level file at
    // ~30 Hz (the engine now publishes a level every ~30 ms from its audio
    // drainer, so this keeps up). A ~30-byte file read per tick; nothing is
    // read when stopped. `$HOME` is expanded by the shell, so this does not
    // depend on parsing this file's own URL.
    Timer {
        id: meterTimer
        interval: 33
        running: root.running
        repeat: true
        onTriggered: {
            runOnce("cat $HOME/.local/state/type-as-you-speak/level.json");
        }
    }

    // If a command never reports back, don't leave the applet stuck — the
    // buttons must stay usable.
    Timer {
        id: busyWatchdog
        interval: 20000
        running: root.busy
        onTriggered: {
            root.busy = false;
            console.warn("type-as-you-speak applet: command timed out — clearing busy");
        }
    }

    function handleStatus(json) {
        let st = null;
        if (json.length > 0) {
            try { st = JSON.parse(json); } catch (e) { st = null; }
        }
        if (st !== null) {
            const was = root.running;
            root.statusOk = true;
            root.version = (st["version"] || "").toString();
            root.running = !!st["running"];
            root.phase = root.running
                ? (st["state"] === "listening" ? "listening" : "preparing")
                : "stopped";
            root.detail = root.describe(st);
            if (was !== root.running) {
                console.log("type-as-you-speak applet: " +
                            (root.running ? "RUNNING" : "stopped") + " — " + root.detail);
                if (root.running) {
                    // New session: clear any stale samples so the waveform starts clean.
                    root.levelHistory = [];
                    repaint();
                }
            }
        } else {
            if (root.statusOk) {
                console.warn("type-as-you-speak applet: status poll failed — trying next candidate");
            }
            root.statusOk = false;
            root.detail = "";
            root.cmdIndex = (root.cmdIndex + 1) % candidateCommands().length;
        }
    }

    // Level sample from the engine's level file: a 0–1 amplitude + timestamp.
    // The engine publishes a fresh one ~30×/sec while a session runs. We push
    // each fresh sample into the rolling history (capped) and repaint the
    // waveform. A sample older than 0.5 s is treated as absent (0) — e.g. the
    // instant you stop, so the tail scrolls out and the meter calms.
    function handleLevel(json) {
        let lvl = 0.0;
        if (json.length > 0) {
            try {
                const o = JSON.parse(json);
                if (o && typeof o.level === "number"
                        && (Date.now() / 1000.0 - o.ts) <= 0.5) {
                    lvl = o.level;
                }
            } catch (e) { lvl = 0.0; }  /* missing file / not JSON */
        }
        root.levelHistory.push(lvl);
        while (root.levelHistory.length > 60) {
            root.levelHistory.shift();
        }
        repaint();
    }

    function describe(st) {
        const model = st["model"] || "?";
        const dev = String(st["device"] || "?");
        let where;
        if (dev === "cuda" || dev === "rocm") {
            where = (st["gpu"] ? st["gpu"] + " " : "") + "(" + dev.toUpperCase() + ")";
        } else if (dev === "cpu") {
            where = (st["cpu"] ? st["cpu"] + " (CPU)" : i18n("CPU"));
        } else {
            where = dev + (st["cpu"] ? " — " + st["cpu"] : "");
        }
        if (st["running"]) {
            return i18n("%1 on %2", model, where);
        }
        return i18n("%1 · %2", model, where);
    }

    // ----- actions -------------------------------------------------------------
    function toggle() {
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " toggle");
    }

    function runGui() {
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " gui --detach");
    }

    // ----- look ------------------------------------------------------------------
    Plasmoid.icon: root.running ? "type-as-you-speak-active" : "type-as-you-speak"
    Plasmoid.status: root.running
        ? PlasmaCore.Types.ActiveStatus
        : PlasmaCore.Types.PassiveStatus

    toolTipMainText: i18n("type-as-you-speak")
    toolTipSubText: {
        if (root.running) {
            return root.phase === "listening"
                ? i18n("Listening — %1", root.detail)
                : i18n("Preparing — %1", root.detail);
        }
        return root.statusOk
            ? i18n("Stopped — %1", root.detail)
            : i18n("Stopped (status unavailable)");
    }

    // ----- right-click menu (kept deliberately short) -------------------------
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: root.running ? i18n("Stop dictation") : i18n("Start dictation")
            icon.name: root.running ? "media-playback-stop" : "media-record"
            onTriggered: root.toggle()
        },
        PlasmaCore.Action {
            text: i18n("Settings…")
            icon.name: "configure"
            onTriggered: root.runGui()
        }
    ]

    Component.onCompleted: {
        // No applet-specific configuration UI; drop the generic entry.
        Plasmoid.removeInternalAction("configure");
    }

    // ----- left-click: the dictation box --------------------------------------
    fullRepresentation: Item {
        id: dictationPopup
        property real pad: Kirigami.Units.smallSpacing * 2
        implicitWidth: Kirigami.Units.gridUnit * 24
        // Fixed, modest height: the box below fills this and scrolls, giving a
        // ~4-line box (deliberately not a wall). Verified on this Qt that
        // ColumnLayout.implicitHeight does NOT re-evaluate as a child's
        // Layout.preferredHeight changes, so a content-driven popup height
        // stays frozen — a fixed size is the reliable idiom (the same pattern
        // 0.5.3 used, which rendered cleanly). NOTE: Plasma also drives this
        // applet's popup from its remembered per-applet size in the plasma
        // config, so that value is kept in sync with this one (see the install
        // step) — changing only the QML is not enough.
        implicitHeight: Kirigami.Units.gridUnit * 15

        // The box is the focus target the whole time it is open. Grab it when
        // the popup appears; put it back if something else took it, so the
        // engine's keystrokes always land in the box (never on a button).
        onVisibleChanged: {
            if (visible) {
                dictationBox.forceActiveFocus();
                console.warn("tays applet: dictation box opened — focus handed to the box");
            } else {
                // Don't carry a stale waveform into the next open.
                root.levelHistory = [];
            }
        }
        onActiveFocusChanged: {
            if (activeFocus && dictationBox && !dictationBox.activeFocus) {
                dictationBox.forceActiveFocus();
            }
        }

        ColumnLayout {
            id: contentCol
            anchors.fill: parent
            anchors.margins: dictationPopup.pad
            spacing: Kirigami.Units.smallSpacing

            // Status row: state dot + label.
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                Rectangle {
                    implicitWidth: Kirigami.Units.gridUnit / 2
                    implicitHeight: Kirigami.Units.gridUnit / 2
                    radius: width / 2
                    color: root.running ? "#E2574C" : "#8A8A9C"
                }
                PlasmaComponents3.Label {
                    text: root.running
                        ? (root.phase === "listening" ? i18n("Listening") : i18n("Preparing"))
                        : i18n("Stopped")
                    font.bold: true
                    Layout.fillWidth: true
                }
            }

            // Live voice waveform: draws the rolling level history (oldest left
            // → newest right) as mirrored bars, like a classic audio visualiser.
            // The engine publishes a level ~30×/sec, so it scrolls in real time
            // and visibly tracks your speech. Idle (flat) when no session runs.
            Canvas {
                id: wave
                Layout.fillWidth: true
                implicitHeight: Kirigami.Units.gridUnit * 2.5
                antialiasing: true
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    var w = width, h = height;
                    ctx.clearRect(0, 0, w, h);
                    var hist = root.levelHistory;
                    var n = hist.length;
                    var center = h / 2;
                    var active = root.running;
                    // Baseline (the "resting" line) — always drawn for context.
                    ctx.strokeStyle = "#45454F";
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    ctx.moveTo(0, center + 0.5);
                    ctx.lineTo(w, center + 0.5);
                    ctx.stroke();
                    if (n < 2) {
                        return;
                    }
                    var barW = w / n;
                    ctx.fillStyle = active ? "#57A66F" : "#8A8A9C";
                    for (var i = 0; i < n; i++) {
                        var amp = Math.max(1, hist[i] * center);  // 0 → 1 px min
                        var x = i * barW;
                        ctx.fillRect(x, center - amp, Math.max(1, barW - 1), amp * 2);
                    }
                }
            }

            // Repaint the waveform across the fullRepresentation scope boundary.
            // handleLevel/handleStatus live on root and cannot reference this
            // Canvas's id directly; they emit root's repaint() signal, and this
            // (inside the popup, where `wave` is in scope) does the repaint.
            Connections {
                id: waveRepaint
                target: root
                property real _lastLog: 0
                function onRepaint() {
                    // Canary (throttled): hard evidence the applet is receiving
                    // + painting levels end-to-end. Removed once verified live.
                    var h = root.levelHistory;
                    var m = 0;
                    for (var i = 0; i < h.length; i++) {
                        if (h[i] > m) m = h[i];
                    }
                    var now = Date.now();
                    if (now - waveRepaint._lastLog > 2000) {
                        waveRepaint._lastLog = now;
                        console.warn("tays applet: waveform repaint — " +
                                    h.length + " samples, max=" + m.toFixed(3));
                    }
                    wave.requestPaint();
                }
            }

            PlasmaComponents3.Label {
                text: root.statusOk && root.detail.length > 0
                    ? root.detail
                    : (root.statusOk
                        ? i18n("checking status…")
                        : i18n("No status yet — try 'tays status' in a terminal."))
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                opacity: 0.85
            }

            // THE DICTATION BOX. Editable, focused, and the direct target of the
            // engine's keystrokes. Built on a Flickable (this build's ScrollView
            // exposes no contentY/interactive — it does not scroll, which is why
            // overflow was invisible before). The TextArea grows to its full
            // length; the Flickable is the fixed-height viewport, and the Plasma
            // scrollbar + mouse wheel/drag reach the rest. Auto-scrolls to the
            // newest text as the engine appends.
            Item {
                id: boxWrap
                Layout.fillWidth: true
                Layout.fillHeight: true
                Flickable {
                    id: boxFlick
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentWidth: width
                    contentHeight: dictationBox.implicitHeight
                    TextArea {
                        id: dictationBox
                        width: boxFlick.width
                        text: ""
                        focus: true
                        activeFocusOnPress: true
                        selectByMouse: true
                        wrapMode: Text.WordWrap
                        placeholderText: i18n("Press Start, then speak — your words appear here…")
                        padding: Kirigami.Units.smallSpacing
                        onTextChanged: {
                            // Canary for journal triage: this only fires if the
                            // engine's keystrokes are actually landing in the box.
                            const now = Date.now();
                            if (now - root._lastTypedLogMs > 1000) {
                                root._lastTypedLogMs = now;
                                console.warn("tays applet: box received typed text (" +
                                            text.length + " chars)");
                            }
                            // Keep the newest text in view (dictation appends at
                            // the end). Flickable clamps contentY to the max.
                            boxFlick.contentY = boxFlick.contentHeight;
                        }
                    }
                }
                // Scrollbar indicator for the box. This build's
                // PlasmaComponents3.ScrollBar has no `flickable` property
                // (verified: "Cannot assign to non-existent property flickable"),
                // so we drive its size/position directly from the Flickable.
                // It is a passive indicator (interactive: false): the actual
                // scrolling is the Flickable's mouse wheel / drag. Hides
                // automatically when the text fits.
                PlasmaComponents3.ScrollBar {
                    id: boxScrollBar
                    orientation: Qt.Vertical
                    interactive: false
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    size: boxFlick.contentHeight > boxFlick.height
                          ? boxFlick.height / boxFlick.contentHeight
                          : 1.0
                    position: boxFlick.contentHeight > boxFlick.height
                             ? boxFlick.contentY / (boxFlick.contentHeight - boxFlick.height)
                             : 0.0
                }
            }

            // Actions: all plain click buttons, none of them can steal focus.
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents3.Button {
                    text: root.running ? i18n("Stop") : i18n("Start")
                    focusPolicy: Qt.NoFocus      // must never steal focus from the box
                    Layout.fillWidth: true
                    onClicked: root.toggle()
                }
                PlasmaComponents3.Button {
                    text: root.justCopied ? i18n("Copied") : i18n("Copy")
                    focusPolicy: Qt.NoFocus
                    enabled: dictationBox.text.length > 0
                    onClicked: {
                        // Use the field's own clipboard path (select-all + copy)
                        // — more reliable than Qt.copy() in a Plasma applet.
                        dictationBox.selectAll();
                        dictationBox.copy();
                        root.justCopied = true;
                        copyReset.restart();
                    }
                }
                PlasmaComponents3.Button {
                    text: i18n("Clear")
                    focusPolicy: Qt.NoFocus
                    enabled: dictationBox.text.length > 0
                    onClicked: dictationBox.text = ""
                }
                PlasmaComponents3.ToolButton {
                    icon.name: "configure"
                    focusPolicy: Qt.NoFocus
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: root.runGui()
                }
            }

            PlasmaComponents3.Label {
                visible: root.lastError.length > 0
                text: root.lastError
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: "#B04A42"
            }

            // Bottom row: repo link (left) + app version (right).
            RowLayout {
                Layout.fillWidth: true
                // Kirigami.LinkButton (not PlasmaComponents3.LinkButton): the
                // Plasma 6 PC3 compat module does not export LinkButton on all
                // distros, so the applet would fail to compile ("is not a type").
                Kirigami.LinkButton {
                    text: "github.com/iller7/type-as-you-speak"
                    Layout.alignment: Qt.AlignLeft
                    focusPolicy: Qt.NoFocus
                    onClicked: Qt.openUrlExternally("https://github.com/iller7/type-as-you-speak")
                }
                Item {
                    Layout.fillWidth: true    // spacer pushes the version to the right
                }
                PlasmaComponents3.Label {
                    visible: root.version.length > 0
                    text: "v" + root.version
                    opacity: 0.6
                }
            }
        }

        // Transient "Copied" confirmation (resets the Copy button's label).
        Timer {
            id: copyReset
            interval: 1500
            repeat: false
            triggeredOnStart: false
            onTriggered: root.justCopied = false
        }
    }
}
