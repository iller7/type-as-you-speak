// SPDX-License-Identifier: AGPL-3.0-only
// type-as-you-speak — Plasma 6 panel applet.
//
// The applet is the small CONTROL on the panel — not the capture surface:
//   • Icon: grey while a session is stopped, red while it is live — the
//     canonical status pair from the package's icons folder, installed into
//     the hicolor icon theme by ./install.sh --applet, where Plasma looks
//     for them (the names match the canonical files: -idle / -active).
//   • LEFT-CLICK: a compact, live control — a real-time voice-level scope
//     (the thing that makes it feel alive) over a one-line status and the
//     Start/Stop, Monitor, and Settings buttons.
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

    // Live voice-level meter in the popup: the {ts, lvl} trace the scope draws,
    // plus a unique nonce per level read (the data source caches by source).
    property int levelNonce: 0
    property var samples: []
    property bool animating: false   // true while fresh level data is flowing
    readonly property string popupStatus: {
        if (root.running) {
            return (root.phase === "listening"
                    ? i18n("● Listening — %1", root.detail)
                    : i18n("● Preparing — %1", root.detail));
        }
        return (root.statusOk
                ? i18n("● Stopped — %1", root.detail)
                : i18n("● Stopped"));
    }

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
                         : src.indexOf("--settings") !== -1 ? i18n("Settings")
                         : i18n("Monitor");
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

    function runMonitor() {
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " monitor --detach");
    }

    function runSettings() {
        // The same window as Monitor, opened on the Settings tab.
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " monitor --settings --detach");
    }

    // ----- look ------------------------------------------------------------------
    Plasmoid.icon: root.running ? "type-as-you-speak-active" : "type-as-you-speak-idle"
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
            onTriggered: root.runSettings()
        }
    ]

    Component.onCompleted: {
        // No applet-specific configuration UI; drop the generic entry.
        Plasmoid.removeInternalAction("configure");
    }

    // ----- left-click: live meter + compact controls ----------------------------
    // A narrow column instead of a wide bare row: a LIVE voice-level scope on
    // top (the thing that makes it feel alive), a one-line status, and the three
    // controls. The scope draws the same waveform the Monitor window shows, just
    // small and in the panel. It samples the engine's level.json (~30x/s) at
    // 10 Hz while — and only while — the popup is visible, so a closed popup does
    // zero work. The data source runs through a shell (KProcess::setShellCommand),
    // so $HOME expands and the trailing #nonce is a comment that keeps each read
    // a fresh source (a repeated source is a no-op).
    fullRepresentation: Item {
        id: controlPopup
        implicitWidth: Kirigami.Units.gridUnit * 14   // 252 — narrower than the old 324 row
        implicitHeight: Kirigami.Units.gridUnit * 9   // 162

        // Live level meter. Reads the amplitude-only level.json the engine already
        // writes (no new command, no new process model). Lives inside the popup so
        // it exists only while the popup is open.
        Plasma5Support.DataSource {
            id: levelExec
            engine: "executable"
            connectedSources: []
            onNewData: function(source, data) {
                const out = String(data["stdout"] || "").trim();
                if (out.length === 0) { root.animating = false; return; }
                let d = null;
                try { d = JSON.parse(out); } catch (e) { return; }
                if (!d || typeof d["level"] !== "number" || typeof d["ts"] !== "number")
                    return;
                const now = Date.now() / 1000;
                if (now - d["ts"] > 1.0) { root.animating = false; return; }  // stale → freeze
                // Key each sample by the engine's own write time (a steady ~30 Hz
                // cadence) so the points are evenly spaced; the 60 fps frame timer
                // (not this read) is what glides the trace left.
                root.samples.push({ ts: d["ts"], lvl: d["level"] });
                while (root.samples.length > 0 && root.samples[0].ts < now - 6.5)
                    root.samples.shift();
                // Reassign (not just mutate) so the shared scope's `samples`
                // property re-notifies. That fires onSamplesChanged -> requestPaint
                // and re-evaluates the frame timer's `running:` binding. A bare
                // .push()/.shift() leaves the scope's samples object unchanged, so
                // its timer never starts and the popup scope stays blank — the
                // monitor window renders because it reassigns `samples` every push.
                root.samples = root.samples.slice();
                root.animating = true;
            }
        }

        // Read the level at a modest rate (20 Hz) while the popup is open. This is
        // just the DATA cadence — the display below runs at ~60 fps regardless, so
        // a low read rate still looks smooth (decoupling them is the whole point).
        // Reading also lets us notice the session ended (stale file) and freeze.
        Timer {
            id: levelTimer
            interval: 50
            repeat: true
            running: controlPopup.visible
            onTriggered: {
                root.levelNonce = (root.levelNonce + 1) % 1000000;
                const src = 'cat "$HOME/.local/state/type-as-you-speak/level.json" #lvl' + root.levelNonce;
                levelExec.disconnectSource(src);
                levelExec.connectSource(src);
            }
        }

        // The live scope (row 1) is the SHARED waveform.qml — the same file the
        // monitor window loads, so the popup and the window can't drift. It owns
        // its own ~60 fps render loop; this side only feeds it the {ts, lvl} ring
        // and a fresh flag (bound in the Loader's onLoaded below).

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            // 1 — the live scope: the SHARED waveform.qml, the very same file the
            //    monitor window loads, so the popup and the window render one
            //    identical scope (they cannot drift). A time-based ~6 s trace,
            //    smooth curve gliding at ~60 fps, bright peaks / dim troughs, no
            //    bright outline. It owns its own render loop; we size it to this
            //    row and feed it the {ts, lvl} data ring (bound in onLoaded).
            Loader {
                id: scopeLoader
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 3   // 54
                source: "waveform.qml"
                onLoaded: {
                    if (item) {
                        item.width     = Qt.binding(() => scopeLoader.width)
                        item.height    = Qt.binding(() => scopeLoader.height)
                        item.samples   = Qt.binding(() => root.samples)
                        item.animating = Qt.binding(() => root.animating)
                    }
                }
            }

            // 2 — one-line status (the state + model/detail live here, not the row)
            PlasmaComponents3.Label {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignHCenter
                elide: Text.ElideRight
                text: root.popupStatus
                opacity: root.running ? 1.0 : 0.8
            }

            // 3 — the three controls, equal width (balanced, no "massive Start")
            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents3.Button {
                    Layout.fillWidth: true
                    focusPolicy: Qt.NoFocus
                    text: root.running ? i18n("Stop") : i18n("Start")
                    onClicked: root.toggle()
                }
                PlasmaComponents3.Button {
                    Layout.fillWidth: true
                    focusPolicy: Qt.NoFocus
                    text: i18n("Monitor")
                    onClicked: root.runMonitor()
                }
                PlasmaComponents3.Button {
                    Layout.fillWidth: true
                    focusPolicy: Qt.NoFocus
                    text: i18n("Settings")
                    onClicked: root.runSettings()
                }
            }
        }
    }
}
