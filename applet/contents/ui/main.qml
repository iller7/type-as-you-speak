// SPDX-License-Identifier: AGPL-3.0-only
// type-as-you-speak — Plasma 6 panel applet.
//
// The applet is the small CONTROL on the panel — not the capture surface:
//   • Icon: grey while a session is stopped, red while it is live (both icons
//     are installed into the hicolor icon theme, where Plasma looks for them).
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

        // The display runs at ~60 fps (a tiny canvas repaint), independent of how
        // often we read the level. Each frame re-positions the whole trace against
        // the clock and re-interpolates the newest edge — that is what makes it
        // glide at 60 Hz instead of teleporting between reads. It only runs while
        // fresh data is flowing, so a stopped session freezes the last trace.
        Timer {
            id: frameTimer
            interval: 16
            repeat: true
            running: controlPopup.visible && root.animating
            onTriggered: scope.requestPaint()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            // 1 — the live scope: time-based x-axis (~6 s, newest at right), a
            //    smooth curve that glides at ~60 fps. Peaks (top) are bright;
            //    troughs (bottom) are a dim cool blue so the peaks pop.
            Canvas {
                id: scope
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 3
                onPaint: {
                    const ctx = scope.getContext("2d");
                    ctx.reset();
                    const w = scope.width, h = scope.height, mid = h / 2;
                    ctx.fillStyle = "#10141c";
                    ctx.fillRect(0, 0, w, h);
                    ctx.strokeStyle = "#2a3342";
                    ctx.lineWidth = 1;
                    ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(w, mid); ctx.stroke();
                    const S = root.samples;
                    if (S && S.length >= 2) {
                        const now = Date.now() / 1000;
                        const pxPerSec = w / 6.0;
                        const floor = 0.30, span = 0.70;
                        const disp = (l) => Math.max(0, Math.min(1, (l - floor) / span));
                        const H = mid - 2;
                        // points, left→right: [x, topY, botY]
                        const pts = [];
                        for (let i = 0; i < S.length; i++) {
                            const x = w - (now - S[i].ts) * pxPerSec;
                            if (x < -2) continue;
                            const cx = x < 0 ? 0 : x;
                            const yoff = disp(S[i].lvl) * H;
                            pts.push([cx, mid - yoff, mid + yoff]);
                        }
                        // Interpolate the newest edge out to "now": a linear
                        // extrapolation of the last two samples, clamped. This is
                        // the trick that lets a low read rate still read as 60 fps —
                        // the right edge glides to the present instead of stepping
                        // sample-to-sample.
                        if (pts.length >= 2) {
                            const a = S[S.length - 2], b = S[S.length - 1];
                            const dt = Math.max(0.001, b.ts - a.ts);
                            let cur = b.lvl + (b.lvl - a.lvl) * ((now - b.ts) / dt);
                            cur = Math.max(0, Math.min(1, cur));
                            const cy = disp(cur) * H;
                            pts.push([w, mid - cy, mid + cy]);
                        }
                        if (pts.length < 2) return;
                        const n = pts.length;
                        const top = [], bot = [];
                        for (let i = 0; i < n; i++) {
                            top.push([pts[i][0], pts[i][1]]);
                            bot.push([pts[i][0], pts[i][2]]);
                        }
                        // Smooth a polyline through its midpoints (quadratic Bézier
                        // with each real sample as a control point) — a continuous
                        // waveform, not a faceted line.
                        const smooth = (p) => {
                            for (let i = 1; i < n - 1; i++) {
                                const mx = (p[i][0] + p[i + 1][0]) / 2;
                                const my = (p[i][1] + p[i + 1][1]) / 2;
                                ctx.quadraticCurveTo(p[i][0], p[i][1], mx, my);
                            }
                            ctx.lineTo(p[n - 1][0], p[n - 1][1]);
                        };
                        // Asymmetric fill: the peaks (top) stay bright so they pop,
                        // while the troughs (bottom) recede to a dim cool blue.
                        // (The bright top-edge stroke below reinforces the peaks.)
                        const grad = ctx.createLinearGradient(0, 0, 0, h);
                        grad.addColorStop(0.0, "#7ff5ea");   // peaks — bright teal
                        grad.addColorStop(0.5, "#1c4e6b");   // centre
                        grad.addColorStop(1.0, "#0f2839");   // troughs — dim cool blue
                        // Filled band: smooth top (left→right) + mirrored bottom (right→left).
                        ctx.beginPath();
                        ctx.moveTo(top[0][0], top[0][1]);
                        smooth(top);
                        ctx.lineTo(bot[n - 1][0], bot[n - 1][1]);
                        for (let i = n - 2; i > 0; i--) {
                            const mx = (bot[i][0] + bot[i - 1][0]) / 2;
                            const my = (bot[i][1] + bot[i - 1][1]) / 2;
                            ctx.quadraticCurveTo(bot[i][0], bot[i][1], mx, my);
                        }
                        ctx.lineTo(bot[0][0], bot[0][1]);
                        ctx.closePath();
                        ctx.fillStyle = grad; ctx.fill();
                        // Bright smooth top edge.
                        ctx.beginPath();
                        ctx.moveTo(top[0][0], top[0][1]);
                        smooth(top);
                        ctx.strokeStyle = "#bffbf5"; ctx.lineWidth = 1.5; ctx.stroke();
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
