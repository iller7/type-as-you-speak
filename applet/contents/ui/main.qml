// SPDX-License-Identifier: AGPL-3.0-only
// type-as-you-speak — Plasma 6 panel applet.
//
// The applet is the small CONTROL on the panel — not the capture surface:
//   • Icon: grey while a session is stopped, red while it is live (both icons
//     are installed into the hicolor icon theme, where Plasma looks for them).
//   • LEFT-CLICK: a compact control — status line, Start/Stop, a "Monitor"
//     button, and the Settings gear.
//   • RIGHT-CLICK: Start/Stop + Monitor + Settings (kept deliberately short).
//
// The live capture surface (transcript + waveform) is a SEPARATE passive window
// (tays monitor), not this popup. The engine types into whatever window is
// focused (your editor); the monitor mirrors it by reading the files the engine
// already writes, so it never needs — and never grabs — keyboard focus. The
// "Monitor" button opens/raises that window.
//
// This applet is a pure status + control: it polls `tays status --json` every
// two seconds (the engine will not re-run a source it has seen), and drives
// Start/Stop/Settings/Monitor as one-shot subprocess commands. It does not poll
// the live level — the monitor owns the waveform.
//
// Command resolution: the applet is installed under $HOME/.local/share/plasma/
// plasmoids/, so $HOME is derivable from this file's own URL (QML cannot read
// environment variables directly). File paths in commands use `$HOME`, which
// the shell expands regardless.

import QtQuick
import QtQuick.Layouts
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
    property bool busy: false            // a start/stop/settings/monitor command in flight
    property bool statusOk: false        // the last status poll produced JSON
    property string detail: ""          // e.g. "small.en on NVIDIA GeForce RTX 5090 (CUDA)"
    property string lastError: ""       // shown in the popup when an action fails
    property int nonce: 0
    property string version: ""         // from `tays status --json`

    // ----- command resolution ------------------------------------------------
    // The applet is installed under $HOME/.local/share/plasma/plasmoids/, so
    // $HOME is derivable from this file's own URL. Used only as the first
    // candidate; the fallback candidates use `$HOME`, which the shell expands
    // regardless.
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

            // One-shot actions (toggle / monitor / gui).
            const src = String(source);
            const exit = data["exit code"] === undefined ? -1 : parseInt(data["exit code"], 10);
            const what = src.indexOf(" toggle") !== -1 ? i18n("Start/Stop")
                         : src.indexOf(" monitor") !== -1 ? i18n("Monitor")
                         : i18n("Settings");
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

    // Every run gets a unique source string (a repeated source would be a no-op
    // — the engine caches by source).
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

    function runMonitor() {
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " monitor --detach");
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
            text: i18n("Monitor")
            icon.name: "system-monitor"
            onTriggered: root.runMonitor()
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

    // ----- left-click: the control ---------------------------------------------
    fullRepresentation: Item {
        id: controlPopup
        property real pad: Kirigami.Units.smallSpacing * 2
        // A snug, compact control — not a big box: the capture surface lives in
        // the separate monitor window. A fixed size is the reliable idiom here
        // (content-driven popup height stays frozen on this Qt build), and
        // Plasma also drives the popup from its remembered per-applet size in
        // the config, which is kept in sync with these values (see install).
        implicitWidth: Kirigami.Units.gridUnit * 20
        implicitHeight: Kirigami.Units.gridUnit * 9

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: controlPopup.pad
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

            // Model / device, from `tays status`.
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

            // Actions: Start/Stop, Monitor, Settings — plain click buttons.
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents3.Button {
                    text: root.running ? i18n("Stop") : i18n("Start")
                    focusPolicy: Qt.NoFocus
                    Layout.fillWidth: true
                    onClicked: root.toggle()
                }
                PlasmaComponents3.Button {
                    text: i18n("Monitor")
                    focusPolicy: Qt.NoFocus
                    onClicked: root.runMonitor()
                }
                PlasmaComponents3.ToolButton {
                    icon.name: "configure"
                    focusPolicy: Qt.NoFocus
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: root.runGui()
                }
            }

            // A failed action (shown only when there is one).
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
    }
}
