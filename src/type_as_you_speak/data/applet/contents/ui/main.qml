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
//     Start/Stop, Monitor, and Settings buttons; a failed action reports
//     why, and the app version sits in the corner (#416).
//   • RIGHT-CLICK: Start/Stop + Monitor + Settings (kept deliberately short).
//
// The live capture surface (transcript + waveform) is a SEPARATE passive window
// (tays monitor), not this popup. The engine types into whatever window is
// focused (your editor); the monitor mirrors it by reading the files the engine
// already writes, so it never needs — and never grabs — keyboard focus. The
// "Monitor" button opens/raises that window.
//
// The status poll (adaptive interval, #440) also requests the local amplitude feed while the popup is open.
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
    // Install-path and source-first wiring disclosure (issue #469): the
    // status JSON carries install_path, wired_checkout and wiring_mismatch;
    // the version corner shows them so drift between a wiring and the
    // running install is visible before a session misbehaves.
    property string installPath: ""
    property string wiredCheckout: ""
    property bool wiringMismatch: false

    // Adaptive status polling (#440): fast while a session runs — the icon,
    // detail line and popup meter need to stay live — backed off while
    // stopped, because most wall-clock time is idle. An action the applet
    // issued itself refreshes immediately (onNewData), so the back-off only
    // bounds updates that happen elsewhere (e.g. a session stopped from
    // another terminal). `tays status --json` stays the one contract.
    readonly property int statusIntervalFastMs: 2000
    readonly property int statusIntervalSlowMs: 15000
    readonly property int statusInterval: root.running
        ? root.statusIntervalFastMs : root.statusIntervalSlowMs

    property string meterUrl: ""
    property var samples: []
    property bool animating: false   // true while fresh level data is flowing
    readonly property string popupStatus: {
        if (root.running) {
            if (root.phase === "listening")
                return i18n("● Listening — %1", root.detail);
            if (root.phase === "ready")
                return i18n("● Ready — %1", root.detail);
            if (root.phase === "processing")
                return i18n("● Processing — %1", root.detail);
            return i18n("● Preparing — %1", root.detail);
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
        // Stable-first, mirroring the Python launcher contract (#469):
        // the ~/.local/bin/tays link wins, then the managed snapshot's
        // interpreter-adjacent python, then PATH. The "$HOME/…" literal
        // is only the fallback when homePath() cannot resolve the home
        // directory — with a resolved home it was a duplicate of the
        // stable link above.
        if (home.length > 0) {
            list.push(home + "/.local/bin/tays");
            list.push(home + "/.local/share/type-as-you-speak/venv/bin/python -m type_as_you_speak");
        } else {
            list.push("$HOME/.local/bin/tays");
        }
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
            exec.disconnectSource(source);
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

            // One-shot actions (toggle / cancel / monitor / gui).
            const src = String(source);
            const exit = data["exit code"] === undefined ? -1 : parseInt(data["exit code"], 10);
            const what = src.indexOf(" toggle") !== -1 ? i18n("Start/Stop")
                         : src.indexOf(" cancel") !== -1 ? i18n("Cancel")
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
            // The action just changed the state: refresh at once so the
            // back-off interval cannot delay the applet's own feedback (#440).
            root.pollStatus();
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

    function pollStatus() {
        if (root.busy) return;
        const request = root.expanded ? "env TAYS_PLASMA_METER=1 " : "";
        runOnce(request + root.baseCommand() + " status --json");
    }

    onExpandedChanged: {
        if (expanded) {
            pollStatus();
        } else {
            meterUrl = "";
            samples = [];
            animating = false;
        }
    }

    // The interval binding follows the running state (#440); a running
    // timer whose interval changes restarts its countdown, so the next
    // tick already uses the new cadence.
    Timer {
        interval: root.statusInterval
        running: true
        repeat: true
        onTriggered: root.pollStatus()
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
            root.installPath = (st["install_path"] || "").toString();
            root.wiredCheckout = (st["wired_checkout"] || "").toString();
            root.wiringMismatch = !!st["wiring_mismatch"];
            root.running = !!st["running"];
            root.meterUrl = root.expanded && root.running ? String(st["meter_url"] || "") : "";
            if (!root.running) root.samples = [];
            // Pass the status contract's state through (#797): the display
            // below handles every vocabulary phase explicitly — collapsing
            // here is how "processing" used to render as "Preparing".
            root.phase = root.running ? (st["state"] || "preparing") : "stopped";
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
            root.meterUrl = "";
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

    function cancel() {
        // Cancel (#458): discard the session — pending audio and held text
        // are thrown away, nothing is typed (Stop finalises what was said).
        if (root.busy) return;
        root.busy = true;
        runOnce(root.baseCommand() + " cancel");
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

    toolTipMainText: i18n("tays Dictation")
    toolTipSubText: {
        if (root.running) {
            if (root.phase === "listening")
                return i18n("Listening — %1", root.detail);
            if (root.phase === "ready")
                return i18n("Ready — %1", root.detail);
            if (root.phase === "processing")
                return i18n("Processing — %1", root.detail);
            return i18n("Preparing — %1", root.detail);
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
            // Cancel (#458) only while a session runs — beside Stop, whose
            // words it must not be confused with.
            visible: root.running
            text: i18n("Cancel dictation")
            icon.name: "process-stop"
            onTriggered: root.cancel()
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
        // Prime the status immediately: the back-off interval must not
        // delay the first state after the applet loads (#440) — e.g. a
        // plasmashell restart during a live session.
        root.pollStatus();
    }

    // ----- left-click: live meter + compact controls ----------------------------
    fullRepresentation: Item {
        id: controlPopup
        implicitWidth: Kirigami.Units.gridUnit * 14   // 252 — narrower than the old 324 row
        implicitHeight: Kirigami.Units.gridUnit * 10  // 180 — a row of room for the failure line and the version corner (#416)

        LevelReader {
            active: root.expanded && controlPopup.visible && root.running
            source: root.meterUrl
            onStale: root.animating = false
            onSample: function(ts, level) {
                root.samples.push({ ts: ts, lvl: level });
                while (root.samples.length > 0 && root.samples[0].ts < ts - 6.5)
                    root.samples.shift();
                // Reassignment tells the shared scope to repaint.
                root.samples = root.samples.slice();
                root.animating = true;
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

            // 3 — the failure line (#416): the docs promise the popup "says
            // why" when an action fails, and the GNOME extension already
            // shows its error text. Visible only while there is an error;
            // capped at two lines so a long stderr tail cannot overflow the
            // fixed-size popup.
            PlasmaComponents3.Label {
                Layout.fillWidth: true
                visible: root.lastError.length > 0
                text: root.lastError
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: Kirigami.Theme.negativeTextColor
            }

            // 4 — filler: the popup has a fixed height and a ColumnLayout
            // spreads surplus space between its rows; this absorbs it so the
            // controls and the version stay pinned to the bottom.
            Item {
                Layout.fillHeight: true
            }

            // 5 — the controls, equal width (balanced, no "massive Start"):
            // three while stopped, four while a session runs — Cancel (#458)
            // sits beside Stop and leaves when the session ends.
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
                    visible: root.running
                    text: i18n("Cancel")
                    onClicked: root.cancel()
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

            // 6 — the app version in the corner (#416 — the docs' "in the
            // corner"): shown only once the status poll has reported one.
            // Issue #469: a source-first wiring is disclosed beside it —
            // the wired checkout, in negative colour when the wiring
            // disagrees with the running install.
            RowLayout {
                Layout.fillWidth: true
                visible: root.version.length > 0 || root.wiredCheckout.length > 0
                Item {
                    Layout.fillWidth: true
                }
                PlasmaComponents3.Label {
                    visible: root.wiredCheckout.length > 0
                    text: root.wiringMismatch
                          ? i18n("source-first: %1 — install is %2",
                                 root.wiredCheckout, root.installPath)
                          : i18n("source-first: %1", root.wiredCheckout)
                    color: root.wiringMismatch ? negativeTextColor : Kirigami.Theme.textColor
                    opacity: 0.7
                }
                PlasmaComponents3.Label {
                    text: "v" + root.version
                    opacity: 0.7
                }
            }
        }
    }
}
