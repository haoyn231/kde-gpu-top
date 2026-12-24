// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// Radeontop GPU Monitor (org.hao.gputop.radeontop): main entry point.
//
// Data path:
//   daemon (gpu-topd.py) --sysfs/hwmon/fdinfo and radeontop--> atomically written snapshot.json (schema v2)
//   QML --executable data engine--> `cat snapshot.json` --> panel (selected GPU) / popup (all GPUs)

import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as P5Support

PlasmoidItem {
    id: root

    Plasmoid.backgroundHints: PlasmaCore.Types.DefaultBackground
    Plasmoid.title: i18n("Radeontop GPU Monitor")

    preferredRepresentation: compactRepresentation

    // ---------------------------------------------------------------- Backend channel
    readonly property string scriptPath: {
        const url = String(Qt.resolvedUrl("../scripts/gpu-topd.py"));
        return url.replace(/^file:\/\//, "");
    }
    readonly property int sampleInterval: Math.max(1, Number(plasmoid.configuration.sampleInterval) || 1)
    readonly property string ensureCommand: "python3 " + root.quote(root.scriptPath)
        + " --ensure"
        + " --interval " + root.sampleInterval
        + " --guard"
    // Read a bit faster than sampling; repeated snapshots are dropped by timestamp.
    readonly property int pollInterval: Math.max(400, Math.round(root.sampleInterval * 500))

    // Initial process-list sort column, set by clicking a panel metric.
    property string requestedSort: ""

    property string snapshotPath: ""
    property var snapshot: null
    property bool stalled: false

    readonly property var gpus: (snapshot !== null && snapshot.ok === true && snapshot.gpus)
                                ? snapshot.gpus : []
    readonly property string selectedGpuId: String(plasmoid.configuration.selectedGpuId || "")
    readonly property var activeGpu: {
        if (gpus.length === 0) {
            return null;
        }
        if (selectedGpuId !== "") {
            for (let i = 0; i < gpus.length; ++i) {
                if (gpus[i].id === selectedGpuId) {
                    return gpus[i];
                }
            }
        }
        return gpus[0];
    }

    readonly property bool ready: activeGpu !== null

    function selectGpu(gpuId) {
        if (!gpuId) {
            return;
        }
        plasmoid.configuration.selectedGpuId = String(gpuId);
    }

    function quote(value) {
        return "'" + String(value).replace(/'/g, "'\\''") + "'";
    }

    function consume(payload) {
        if (!payload) {
            return;
        }
        let parsed = null;
        try {
            parsed = JSON.parse(payload);
        } catch (error) {
            return;
        }
        if (parsed === null || typeof parsed !== "object") {
            return;
        }
        if (root.snapshot !== null && parsed.ts === root.snapshot.ts) {
            return;
        }
        root.snapshot = parsed;
        root.stalled = false;
    }

    function kickLauncher() {
        launcher.connectedSources = [];
        relaunch.restart();
    }

    // Starts the collector (idempotent) and doubles as a 15 s keep-alive. Its
    // stdout is the snapshot path; the reader only starts once that is known.
    P5Support.DataSource {
        id: launcher
        engine: "executable"
        interval: 15000
        connectedSources: [root.ensureCommand]
        onNewData: (source, data) => {
            if (data["exit code"] !== 0) {
                console.warn("gpu-topd ensure failed:", data.stderr);
                return;
            }
            const lines = String(data.stdout).trim().split("\n");
            const path = lines[lines.length - 1];
            if (path && path.charAt(0) === "/" && path !== root.snapshotPath) {
                root.snapshotPath = path;
            }
        }
    }

    P5Support.DataSource {
        id: reader
        engine: "executable"
        interval: root.pollInterval
        connectedSources: root.snapshotPath !== "" ? ["cat " + root.quote(root.snapshotPath)] : []
        onNewData: (source, data) => {
            if (data["exit code"] !== 0) {
                root.stalled = true;
                return;
            }
            root.consume(data.stdout);
        }
    }

    Timer {
        id: relaunch
        interval: 60
        repeat: false
        onTriggered: launcher.connectedSources = [root.ensureCommand]
    }

    Timer {
        interval: 2000
        repeat: true
        running: true
        onTriggered: {
            if (root.snapshotPath === "") {
                return;
            }
            const age = root.snapshot !== null ? Date.now() / 1000 - root.snapshot.ts : 999;
            root.stalled = age > Math.max(6, root.sampleInterval * 3);
            if (root.stalled) {
                root.kickLauncher();
            }
        }
    }

    Timer {
        interval: 4000
        repeat: false
        running: true
        onTriggered: {
            if (root.snapshotPath === "") {
                root.kickLauncher();
            }
        }
    }

    Timer {
        interval: 12000
        repeat: false
        running: true
        onTriggered: {
            if (root.snapshot === null) {
                root.snapshot = {
                    schema: 2,
                    ok: false,
                    ts: Date.now() / 1000,
                    gpus: [],
                    error: i18n("The collector is not responding"),
                    hint: i18n("To troubleshoot, run: python3 %1 --status", root.scriptPath)
                };
            }
        }
    }

    // ---------------------------------------------------------------- Tooltip
    toolTipMainText: root.ready ? root.activeGpu.name : i18n("Radeontop GPU Monitor")
    toolTipSubText: {
        if (!root.ready) {
            return root.snapshot !== null && root.snapshot.error
                   ? root.snapshot.error : i18n("Reading GPU data…");
        }
        const g = root.activeGpu;
        const lines = [];
        if (g.power_state === "suspended") {
            lines.push(i18n("Suspended (not woken for sampling)"));
        } else {
            const has = (v) => v !== null && v !== undefined && !isNaN(v);
            const gib = (mib) => ((mib || 0) / 1024).toFixed(1);
            const gpu = i18n("Load %1%", Math.round(g.load.gfx));
            const memLabel = g.vram.shared_only ? i18n("Shared memory") : i18n("VRAM");
            const mem = g.vram.total > 0
                        ? memLabel + " " + gib(g.vram.used) + " / " + gib(g.vram.total) + " GiB"
                        : memLabel + " " + gib(g.vram.used) + " GiB";
            lines.push(gpu + "   \u00b7   " + mem);
            if (!g.vram.shared_only && g.vram.gtt_total > 0) {
                lines.push(i18n("GTT %1 / %2 GiB", gib(g.vram.gtt_used), gib(g.vram.gtt_total)));
            }

            const extra = [];
            if (has(g.temp.edge)) {
                extra.push(Math.round(g.temp.edge) + " °C");
            }
            if (has(g.power.avg)) {
                extra.push(Number(g.power.avg).toFixed(g.power.avg < 10 ? 1 : 0) + " W");
            }
            if (extra.length > 0) {
                lines.push(extra.join("   \u00b7   "));
            }

            // Prefer radeontop's clocks, fall back to the kernel sensors.
            const rt = g.radeontop && g.radeontop.available ? g.radeontop : null;
            const sclk = rt !== null && has(rt.sclk_mhz) ? rt.sclk_mhz : g.clk.sclk;
            const mclk = rt !== null && has(rt.mclk_mhz) ? rt.mclk_mhz : g.clk.mclk;
            const clocks = [];
            if (has(sclk)) {
                clocks.push(i18n("Shader %1 MHz", Math.round(sclk)));
            }
            if (has(mclk)) {
                clocks.push(i18n("Memory %1 MHz", Math.round(mclk)));
            }
            if (clocks.length > 0) {
                lines.push(clocks.join("   \u00b7   "));
            }
        }

        // With several GPUs, add a one-line summary of the others.
        if (root.gpus.length > 1) {
            for (let i = 0; i < root.gpus.length; ++i) {
                const other = root.gpus[i];
                if (other.id === g.id) {
                    continue;
                }
                const status = other.power_state === "suspended"
                               ? i18n("asleep")
                               : Math.round(other.load.gfx) + "% \u00b7 " + (other.vram.used / 1024).toFixed(1) + " G";
                lines.push(other.short_name + ": " + status);
            }
        }
        return lines.join("\n");
    }

    // ---------------------------------------------------------------- Representations
    compactRepresentation: CompactRepresentation {
        gpu: root.activeGpu
        memoryUnit: plasmoid.configuration.vramUnit
        showIcon: plasmoid.configuration.showIcon
        showLoad: plasmoid.configuration.showLoad
        showVram: plasmoid.configuration.showVram
        showGtt: plasmoid.configuration.showGtt
        showLabels: plasmoid.configuration.showLabels
        vertical: plasmoid.formFactor === PlasmaCore.Types.Vertical

        onActivated: (sortKey) => {
            if (root.expanded) {
                root.expanded = false;
                return;
            }
            root.requestedSort = sortKey;
            root.expanded = true;
        }
    }

    fullRepresentation: FullRepresentation {
        snap: root.snapshot
        gpus: root.gpus
        activeGpu: root.activeGpu
        maxProcs: plasmoid.configuration.maxProcesses
        showPipeline: plasmoid.configuration.showPipeline
        preferredSort: root.requestedSort !== "" ? root.requestedSort : plasmoid.configuration.sortKey
        active: root.expanded
        onSelectGpu: (gpuId) => root.selectGpu(gpuId)
    }
}
