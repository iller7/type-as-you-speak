// SPDX-License-Identifier: AGPL-3.0-only
//
// The shared live voice-level scope. One implementation, used by the panel
// applet popup, the monitor window and the floating pill — so they cannot
// drift apart.
//
// Look (#671): the documentation illustration's voice-bar band (the
// .voice-signal figure on the docs landing page) — rounded vertical bars
// over a radial tint, no centre axis. The bars are the live level ring
// bucketed into fixed-length time slices spaced at the docs' bar+gap
// rhythm, newest at the right. Every bar glides continuously with the
// clock (positions are never quantised to slots — the smoothness the old
// trace had), the newest edge extrapolates the last two samples out to
// "now" at ~60 fps, and the field freezes when the data goes stale,
// exactly like the trace this replaced.
//
// Data contract (pinned by tests/gui/test_shared_scope.py): fed a ring of
// {ts, lvl} samples (ts in seconds, lvl 0..1) plus an `animating` flag.
// The ~60 fps frame Timer runs while animating with >= 2 samples; a host
// that mutates the bound array without reassigning leaves the timer off.
// A host that hides and re-shows the surface bumps `repaintRequest`
// (ScopeView does this on every show) so a frozen field is never presented
// from a surface the compositor invalidated while hidden (#1024). A frozen
// field keeps its place: once `animating` is off the render clock is the
// last sample's own time, so the held field survives the next repaint
// instead of sliding out of its window (#1051).
//
// Colours are properties so hosts can follow the system colour scheme from
// the shared Python token table (gui_wave.PALETTE_*); the defaults are the
// docs' dark values, which is also what a host that cannot override
// them (the applet) renders.

import QtQuick

Item {
    id: root
    // The host sizes this item (the monitor sets width/height on the root object;
    // the applet binds them from its Loader). The Canvas below then fills it.

    // ring of samples: [{ts: <seconds>, lvl: <0..1>}]
    property var samples: []
    // true while fresh data is flowing (drives the frame timer; false freezes
    // the last field in place rather than letting it scroll away)
    property bool animating: false
    // the documentation illustration's palette (gui_wave.PALETTE_DARK)
    property color faceColor: "#1b1825"
    property color accentColor: "#dea6f7"
    property color tintColor: "#2f263a"
    // #1024: hosts bump this counter to request an explicit repaint — a
    // hide/re-show of the surface (the Monitor's Live tab round-trip, the
    // pill's Show/Hide) must present a fresh paint even when the field is
    // frozen (no samples landing, frame timer off): the compositor can
    // surface a stale/blank render from a surface it invalidated while
    // hidden. ScopeView bumps it on every show.
    property int repaintRequest: 0

    // Paint immediately when a new sample lands (covers the "just went stale —
    // show the final frozen field" case where the frame timer is not running).
    onSamplesChanged: scope.requestPaint()
    onFaceColorChanged: scope.requestPaint()
    onAccentColorChanged: scope.requestPaint()
    onTintColorChanged: scope.requestPaint()
    onRepaintRequestChanged: scope.requestPaint()

    readonly property real waveSeconds: 6.0     // how much history is shown
    readonly property real floor: 0.30          // contrast stretch (quiet near 0)
    readonly property real span: 0.70
    readonly property real barWidth: 5          // docs: .voice-signal span width
    readonly property real barGap: 5            // docs: the gap between spans
    readonly property real barPad: 26           // docs: horizontal padding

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
        // the bars never appear until a sample lands.
        onWidthChanged: scope.requestPaint()
        onHeightChanged: scope.requestPaint()
        onPaint: {
            const ctx = scope.getContext("2d");
            ctx.reset();
            const w = scope.width, h = scope.height, mid = h / 2;

            // face, then the docs' radial tint behind the bars
            ctx.fillStyle = root.faceColor;
            ctx.fillRect(0, 0, w, h);
            const tint = ctx.createRadialGradient(
                w / 2, h / 2, 0, w / 2, h / 2, Math.max(w, h) * 0.6);
            tint.addColorStop(0, root.tintColor);
            tint.addColorStop(1, "rgba(0,0,0,0)");
            ctx.fillStyle = tint;
            ctx.fillRect(0, 0, w, h);

            const S = root.samples;
            if (!S || S.length < 1) return;
            // #1051: the render clock is the data's clock once the field
            // is frozen — "hold the trace" must mean the held field keeps
            // its place at the next repaint (the tab round-trip's repaint
            // included), not that it slides out of a window anchored to the
            // wall clock. While data flows the field glides with the clock
            // as before; frozen, it stands at the last sample's own time,
            // so the bars — and the extrapolation dot, which sits at that
            // same slice — stay put.
            const now = root.animating ? Date.now() / 1000 : S[S.length - 1].ts;
            const pad = root.barPad;
            const area = Math.max(10, w - pad * 2);
            const slot = root.barWidth + root.barGap;
            const pxPerSec = area / root.waveSeconds;
            // One bar per time slice, slices spaced exactly one slot apart on
            // screen (the docs' bar+gap rhythm) whatever the width.
            const slice = slot / pxPerSec;
            const H = mid - 3;

            // The newest edge extrapolated to "now" (linear extrapolation of
            // the last two samples, clamped) so the field glides to the
            // present instead of stepping sample-to-sample.
            let cur = null;
            if (S.length >= 2) {
                const a = S[S.length - 2], b = S[S.length - 1];
                const dt = Math.max(0.001, b.ts - a.ts);
                cur = Math.max(0, Math.min(1, b.lvl + (b.lvl - a.lvl) * ((now - b.ts) / dt)));
            } else if (S.length === 1) {
                cur = Math.max(0, Math.min(1, S[0].lvl));
            }

            const disp = (l) => Math.max(0, Math.min(1, (l - root.floor) / root.span));

            // Bucket samples into absolute time slices; the loudest sample
            // wins. Bar x is derived from the slice's START time WITHOUT
            // quantising the position: every bar glides continuously with
            // the clock (the old smooth trace did exactly this), so the
            // field never steps slot-to-slot.
            const buckets = {};
            const add = (ts, lvl) => {
                if (ts < now - root.waveSeconds || ts > now) return;
                const k = Math.floor(ts / slice);
                if (!(k in buckets) || lvl > buckets[k].lvl) {
                    buckets[k] = { k: k, lvl: lvl, ts: ts };
                }
            };
            for (let i = 0; i < S.length; i++) add(S[i].ts, S[i].lvl);
            if (cur !== null) {
                const kNow = Math.floor(now / slice);
                if (!(kNow in buckets) || cur > buckets[kNow].lvl) {
                    buckets[kNow] = { k: kNow, lvl: cur, ts: now };
                }
            }

            // The docs' opacity texture (the .voice-signal nth-child pattern:
            // later rules win, as in CSS), keyed by the bar's absolute slice
            // so the pattern flows with the bars instead of shimmering.
            const opacity = (k) => {
                const n1 = k + 1;
                let o = 0.65;
                if (n1 % 3 === 0) o = 1;
                if (n1 % 4 === 0) o = 0.8;
                if (n1 % 5 === 0) o = 1;
                if (n1 % 7 === 0) o = 0.5;
                return o;
            };

            const hex = root.accentColor.toString();
            const n = parseInt(hex.slice(1), 16);
            const ar = (n >> 16) & 255, ag = (n >> 8) & 255, ab = n & 255;

            const paintBar = (x, y, bw, bh, r) => {
                ctx.beginPath();
                ctx.moveTo(x + r, y);
                ctx.arcTo(x + bw, y, x + bw, y + bh, r);
                ctx.arcTo(x + bw, y + bh, x, y + bh, r);
                ctx.arcTo(x, y + bh, x, y, r);
                ctx.arcTo(x, y, x + bw, y, r);
                ctx.closePath();
                ctx.fill();
            };

            for (const key in buckets) {
                const b = buckets[key];
                // Continuous glide: the slice's position is its start time's
                // age against the clock, not a quantised slot index.
                const age = now - b.k * slice;
                if (age > root.waveSeconds) continue;
                const x = Math.min(pad + area - age * pxPerSec - root.barWidth, pad + area - root.barWidth);
                if (x + root.barWidth < pad - slot) continue;
                // a quiet stub so the band never goes invisible, like the
                // docs' shortest span
                const yoff = Math.max(disp(b.lvl), 0.06) * H;
                ctx.fillStyle = "rgba(" + ar + "," + ag + "," + ab + "," + opacity(b.k) + ")";
                paintBar(x, mid - yoff, root.barWidth, yoff * 2, root.barWidth / 2);
            }
        }
    }
}