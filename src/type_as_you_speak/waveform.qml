// SPDX-License-Identifier: AGPL-3.0-only
//
// The shared live voice-level scope. One implementation, used by BOTH the
// panel applet popup and the monitor window — so they cannot drift apart.
//
// It is fed a ring of {ts, lvl} samples (ts in seconds, lvl 0..1) plus an
// `animating` flag, and paints a smooth time-based trace (~6 s, newest at
// right) that glides at ~60 fps. The 60 fps is DISPLAY-only: it re-positions
// the whole trace against the clock every frame and interpolates the newest
// edge out to "now", so a low sample rate still looks fluid. Peaks (top) are
// bright; troughs (bottom) recede to a dim cool blue. There is deliberately no
// bright outline — the fill alone carries the trace.

import QtQuick

Item {
    id: root
    // The host sizes this item (the monitor sets width/height on the root object;
    // the applet binds them from its Loader). The Canvas below then fills it.

    // ring of samples: [{ts: <seconds>, lvl: <0..1>}]
    property var samples: []
    // true while fresh data is flowing (drives the frame timer; false freezes
    // the last trace in place rather than letting it scroll away)
    property bool animating: false

    // Paint immediately when a new sample lands (covers the "just went stale —
    // show the final frozen trace" case where the frame timer is not running).
    onSamplesChanged: scope.requestPaint()

    readonly property real waveSeconds: 6.0     // how much history is shown
    readonly property real floor: 0.30          // contrast stretch (quiet near 0)
    readonly property real span: 0.70

    // ~60 fps repaint, independent of the (much lower) sample cadence.
    Timer {
        id: frame
        interval: 16
        repeat: true
        running: root.animating && root.samples.length >= 2
        onTriggered: scope.requestPaint()
    }

    Canvas {
        id: scope
        anchors.fill: parent
        // Repaint when the host resizes us (the applet sizes us after load; the
        // monitor fits us on show) — otherwise the first paint happens at 0×0 and
        // the face/axis never appear until a sample lands.
        onWidthChanged: scope.requestPaint()
        onHeightChanged: scope.requestPaint()
        onPaint: {
            const ctx = scope.getContext("2d");
            ctx.reset();
            const w = scope.width, h = scope.height, mid = h / 2;

            // face + faint centre axis
            ctx.fillStyle = "#10141c";
            ctx.fillRect(0, 0, w, h);
            ctx.strokeStyle = "#2a3342";
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(w, mid); ctx.stroke();

            const S = root.samples;
            if (S && S.length >= 2) {
                const now = Date.now() / 1000;
                const pxPerSec = w / root.waveSeconds;
                const disp = (l) => Math.max(0, Math.min(1, (l - root.floor) / root.span));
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

                // Interpolate the newest edge out to "now" (linear extrapolation
                // of the last two samples, clamped) so the right edge glides to
                // the present instead of stepping sample-to-sample.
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

                // Smooth a polyline through its midpoints (quadratic Bézier with
                // each real sample as a control point) — a continuous waveform,
                // not a faceted line.
                const smooth = (p) => {
                    for (let i = 1; i < n - 1; i++) {
                        const mx = (p[i][0] + p[i + 1][0]) / 2;
                        const my = (p[i][1] + p[i + 1][1]) / 2;
                        ctx.quadraticCurveTo(p[i][0], p[i][1], mx, my);
                    }
                    ctx.lineTo(p[n - 1][0], p[n - 1][1]);
                };

                // Asymmetric fill: peaks (top) stay bright so they pop, troughs
                // (bottom) recede to a dim cool blue.
                const grad = ctx.createLinearGradient(0, 0, 0, h);
                grad.addColorStop(0.0, "#7ff5ea");
                grad.addColorStop(0.5, "#1c4e6b");
                grad.addColorStop(1.0, "#0f2839");

                // Filled band: smooth top (left→right) + mirrored bottom (right→left).
                // (No bright outline — the fill alone carries the trace.)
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
                ctx.fillStyle = grad;
                ctx.fill();
            }
        }
    }
}
