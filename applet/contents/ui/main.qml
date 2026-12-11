// SPDX-License-Identifier: AGPL-3.0-only
// type-as-you-speak — Plasma 6 panel applet.
//
// The icon is always present: grey while the dictation session is stopped,
// red while it is live. Both icons are installed into the icon theme
// (hicolor) — that is where Plasma looks for applet icons.
//
// Left-click: a live level meter (voice activity), the status (model + where
// it is running), a transcript of exactly what the engine committed (live
// while it runs, editable + a Copy button once it stops), a compact Start/Stop
// + a Settings gear, the app version, and — when an action fails — the reason.
// Right-click: Start/Stop + Settings.
//
// State is polled from `tays status --json` every two seconds, so the icon
// mirrors a session started from anywhere (CLI, GUI, or here).
//
// Commands run through Plasma's "executable" data source, which runs each
// source through a shell (KProcess::setShellCommand). The engine does not
// re-run a source string it has already connected, so every run gets a
// UNIQUE source: a trailing shell comment (` #123`) is ignored by the shell
// but makes the source unique — `tays toggle #42` still runs `tays toggle`.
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
    property string detail: ""          // e.g. "medium.en on NVIDIA GeForce RTX 5090 (CUDA)"
    property string lastError: ""       // shown in the popup when an action fails
    property int nonce: 0
    property real meterLevel: 0.0       // smoothed 0–1 input level (VU meter)
    property string version: ""         // from `tays status --json`
    // NOTE: we deliberately do NOT track whether the popup is open. That
    // state (PlasmoidItem.expanded / the fullRepresentation item's `visible`)
    // proved unreliable to read here, and gating the meter/transcript polling
    // on it left the popup dead (empty box, frozen meter). Instead, while a
    // session runs we poll unconditionally (~1 ms `cat` at 10 Hz), and the
    // popup has a constant size so it never resizes.
    property string transcriptText: ""  // committed text, mirrored from transcript.json
    property bool justCopied: false     // transient "Copied" confirmation
    property real _lastDiagMs: 0.0      // throttles diagnostic console logging to ~1/s

    // ----- command resolution ------------------------------------------------
    // The applet is installed under $HOME/.local/share/plasma/plasmoids/, so
    // $HOME is derivable from this file's own URL (QML itself cannot read
    // environment variables).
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

            if (String(source).indexOf("transcript.json") !== -1) {
                root.handleTranscript(json);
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

    // Poll the session state (each poll is a fresh run — the engine will not
    // re-run a source it has seen before).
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

    // Level meter + transcript: poll the small JSON files at ~10 Hz while a
    // session is running — popup open or closed (a `cat` of a few hundred
    // bytes is ~1 ms; keeping the popup populated on re-open is the point).
    // When stopped, nothing is polled. Amplitude only, never audio content.
    Timer {
        id: meterTimer
        interval: 100
        running: root.running
        repeat: true
        onTriggered: {
            const home = root.homePath();
            // Throttled tick proof for journal triage ("tays applet: DIAG tick"):
            // if these appear while a session runs, the timer fires and the
            // cats were issued — any dead box then points at the data source.
            const nowMs = Date.now();
            if (nowMs - root._lastDiagMs > 2000) {
                root._lastDiagMs = nowMs;
                console.warn("tays applet: DIAG tick — issuing level+transcript cat (home=" + home + ")");
            }
            if (home.length > 0) {
                runOnce("cat " + home + "/.local/state/type-as-you-speak/level.json");
                runOnce("cat " + home + "/.local/state/type-as-you-speak/transcript.json");
            }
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
                if (root.running && !was) {
                    // New session: drop any previous transcript so the box
                    // doesn't linger. The TextArea is bound to
                    // root.transcriptText, so this clears it when it is shown,
                    // and the onVisibleChanged re-sync covers a previously
                    // broken binding. We deliberately do NOT reference the
                    // `transcriptArea` id here: it only exists while the popup
                    // (fullRepresentation) is instantiated, and a bare reference
                    // throws "ReferenceError: transcriptArea is not defined"
                    // (seen repeatedly in the plasmashell journal).
                    root.transcriptText = "";
                }
                console.log("type-as-you-speak applet: " +
                            (root.running ? "RUNNING" : "stopped") + " — " + root.detail);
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

    // Level sample from `cat level.json`: a 0–1 amplitude + timestamp. A
    // missing file, empty output, or a sample older than 0.7 s decays to zero.
    function handleLevel(json) {
        let lvl = null;
        if (json.length > 0) {
            try {
                const o = JSON.parse(json);
                if (o && typeof o.level === "number"
                        && (Date.now() / 1000.0 - o.ts) <= 0.7) {
                    lvl = o.level;
                }
            } catch (e) { /* not JSON (e.g. "No such file") — treat as absent */ }
        }
        if (lvl === null) {
            // Slow decay toward zero (classic VU ballistics).
            root.meterLevel = root.meterLevel * 0.8;
            if (root.meterLevel < 0.01) root.meterLevel = 0.0;
        } else {
            // Fast attack: jump to the new level, but never drop below the
            // previous reading's decayed value.
            root.meterLevel = Math.max(lvl, root.meterLevel * 0.8);
        }
    }

    // Transcript sample from `cat transcript.json`: the full committed text +
    // timestamp. A missing file, non-JSON output, or empty text leaves the
    // last known transcript untouched — we keep it in memory so it stays
    // editable + copyable after the session ends (the file itself is cleared
    // on teardown, so the applet must hold it).
    function handleTranscript(json) {
        // Diagnostics (throttled to ~1/s while the box is being polled): pin
        // down whether the empty box is a read-side problem (cat / data source
        // returning nothing) or a display problem (data arriving but not shown).
        const nowMs = Date.now();
        const allowLog = (nowMs - root._lastDiagMs) > 1000;
        if (allowLog) root._lastDiagMs = nowMs;

        if (json.length === 0) {
            if (allowLog)
                console.warn("tays applet: DIAG transcript.json — cat returned nothing (file absent or cat failed)");
            return;
        }
        try {
            const o = JSON.parse(json);
            if (o && typeof o.text === "string" && o.text.length > 0) {
                if (o.text !== root.transcriptText) {
                    root.transcriptText = o.text;
                    console.log("tays applet: DIAG transcript updated (" + o.text.length + " chars)");
                }
            } else if (allowLog) {
                console.warn("tays applet: DIAG transcript.json had no .text: " + json.slice(0, 60));
            }
        } catch (e) {
            if (allowLog)
                console.warn("tays applet: DIAG transcript.json parse failed: " + json.slice(0, 60));
        }
    }

    // Show the transcript box while a session runs (live) or once there is
    // text to review/copy; otherwise keep the compact no-transcript layout.
    function transcriptVisible() {
        return root.transcriptText.length > 0 || root.running;
    }

    function describe(st) {
        const model = st["model"] || "?";
        const dev = String(st["device"] || "?");
        let where;
        if (dev === "cuda" || dev === "rocm") {
            where = (st["gpu"] ? st["gpu"] + " " : "") + "(" + dev.toUpperCase() + ")";
        } else if (dev === "cpu") {
            where = st["cpu"] ? st["cpu"] + " (CPU)" : i18n("CPU");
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

    // ----- left-click popup (compact) -------------------------------------------
    fullRepresentation: Item {
        implicitWidth: Kirigami.Units.gridUnit * 24
        // Constant size: the popup must never grow/shrink between states
        // (it used to jump from 9 to 16 grid units on Start, which read as
        // "the button got humongous"). 19 grid units fits the fullest state
        // (transcript + Copy row); emptier states just have breathing room.
        implicitHeight: Kirigami.Units.gridUnit * 19
        onVisibleChanged: {
            if (visible && transcriptArea) {
                // Re-open: re-sync the box to the current transcript (a prior
                // edit may have broken its binding).
                transcriptArea.text = root.transcriptText;
                Qt.reactivateBindings(transcriptArea);
            }
            if (!visible) {
                root.meterLevel = 0.0;   // don't carry a stale reading into the next open
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.smallSpacing * 2
            spacing: Kirigami.Units.smallSpacing

            // Status row: state dot + label + a 5-bar level meter.
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                Rectangle {
                    width: Kirigami.Units.gridUnit / 2
                    height: Kirigami.Units.gridUnit / 2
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
                RowLayout {
                    spacing: Math.max(2, Kirigami.Units.smallSpacing / 2)
                    Repeater {
                        model: 5
                        delegate: Rectangle {
                            width: Kirigami.Units.gridUnit / 4
                            height: Kirigami.Units.gridUnit * 0.9
                            radius: width / 4
                            color: index < Math.round(root.meterLevel * 5)
                                ? (root.running ? "#57A66F" : "#8A8A9C")
                                : "#45454F"
                        }
                    }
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

            // Why dictation can feel like "nothing happens": the app types
            // into the FOCUSED window (ydotool synthetic keys). While this
            // popup is open, the popup has the focus — and the transcript box
            // is read-only while a session runs, so those keystrokes are
            // swallowed. Say the correct flow out loud, once, while running.
            PlasmaComponents3.Label {
                visible: root.running
                text: i18n("Words are typed into the focused window — close this popup, then speak into your document. The box below mirrors what the engine commits.")
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                opacity: 0.75
            }

            // Transcript: live while a session runs (read-only), editable once
            // it ends. Bounded height + internal scroll (bounded+scroll choice).
            ScrollView {
                id: transcriptScroll
                visible: root.transcriptVisible()
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 6
                TextArea {
                    id: transcriptArea
                    text: root.transcriptText
                    readOnly: root.running
                    wrapMode: Text.WordWrap
                    selectByMouse: true
                    activeFocusOnPress: !root.running
                    onTextChanged: if (!root.running) root.transcriptText = text
                }
                ScrollBar.vertical: ScrollBar {}
            }

            // Copy: explicit, only after the session (no auto-copy).
            RowLayout {
                visible: !root.running && root.transcriptText.length > 0
                Layout.fillWidth: true
                PlasmaComponents3.Button {
                    text: root.justCopied ? i18n("Copied") : i18n("Copy")
                    implicitHeight: Kirigami.Units.gridUnit * 3
                    onClicked: {
                        Qt.copy(root.transcriptText);
                        root.justCopied = true;
                        copyReset.restart();
                    }
                }
                Item { Layout.fillWidth: true }
            }

            // One primary Start/Stop + a small Settings affordance beside it.
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents3.Button {
                    text: root.running ? i18n("Stop") : i18n("Start")
                    Layout.fillWidth: true
                    implicitHeight: Kirigami.Units.gridUnit * 3.5
                    onClicked: root.toggle()
                }
                PlasmaComponents3.ToolButton {
                    icon.name: "configure"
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
                font.pixelSize: (Math.floor(Kirigami.Units.fontPixelSize) - 1) | 0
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
                    onClicked: Qt.openUrlExternally("https://github.com/iller7/type-as-you-speak")
                }
                Item {
                    Layout.fillWidth: true    // spacer pushes the version to the right
                }
                PlasmaComponents3.Label {
                    visible: root.version.length > 0
                    text: "v" + root.version
                    opacity: 0.6
                    font.pixelSize: (Math.floor(Kirigami.Units.fontPixelSize) - 1) | 0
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
