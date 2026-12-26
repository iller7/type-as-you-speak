// SPDX-License-Identifier: AGPL-3.0-only
import QtQuick
import QtCore as Core

Timer {
    id: reader
    property string source: ""
    property bool active: false
    property double lastTimestamp: 0
    property Core.Settings snapshot: Core.Settings {
        location: reader.running ? reader.source : ""
    }
    signal sample(double ts, double level)
    signal stale()

    interval: 50
    repeat: true
    running: active && source.startsWith("file:///")
    onRunningChanged: {
        lastTimestamp = 0;
        if (!running) stale();
    }
    onTriggered: read()

    function read() {
        if (!running) return;
        snapshot.sync();
        const ts = Number(snapshot.value("ts", NaN));
        const raw = String(snapshot.value("level", "")).trim();
        const level = raw === "" ? NaN : Number(raw);
        const age = Date.now() / 1000 - ts;
        if (!Number.isFinite(ts) || !Number.isFinite(level) || level < 0 || level > 1 ||
            age < -0.001 || age >= 1) {
            lastTimestamp = 0;
            stale();
            return;
        }
        if (ts <= lastTimestamp) return;
        lastTimestamp = ts;
        sample(ts, level);
    }
}
