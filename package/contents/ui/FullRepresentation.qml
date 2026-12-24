// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// Popup: GPU switcher (multi-GPU) and header, then a scrollable overview (VRAM /
// GTT bars, radeontop section, load history, sensor tiles) above the process list.
// All colours come from Kirigami.Theme, so light/dark switches apply instantly.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.extras as PlasmaExtras

PlasmaExtras.Representation {
    id: page

    signal selectGpu(string gpuId)

    property var snap: null            // top-level schema v2 snapshot (error state, interval)
    property var gpus: []              // all discovered GPUs
    property var activeGpu: null       // selected GPU object
    property int maxProcs: 12
    property string preferredSort: "vram"
    property bool active: true
    property bool showPipeline: true

    readonly property bool ready: activeGpu !== null
    readonly property bool suspended: ready && activeGpu.power_state === "suspended"
    readonly property color textColor: Kirigami.Theme.textColor
    readonly property color accentColor: Kirigami.Theme.highlightColor
    readonly property color dimColor: Qt.rgba(textColor.r, textColor.g, textColor.b, 0.6)
    readonly property color faintColor: Qt.rgba(textColor.r, textColor.g, textColor.b, 0.4)
    readonly property color hairline: Qt.rgba(textColor.r, textColor.g, textColor.b, 0.12)

    readonly property var load: ready ? activeGpu.load : ({ gfx: 0, mem: 0, media: 0 })
    readonly property var vram: ready ? activeGpu.vram : ({ used: 0, total: 0, gtt_used: 0, gtt_total: 0, shared_only: false })
    readonly property var temp: ready ? activeGpu.temp : ({ edge: null, junction: null, mem: null })
    readonly property var power: ready ? activeGpu.power : ({ avg: null, gfx: null })
    readonly property var fan: ready ? activeGpu.fan : ({ rpm: null, max: null })
    readonly property var clk: ready ? activeGpu.clk : ({ sclk: null, mclk: null, fclk: null, max: null })
    readonly property var history: ready && activeGpu.hist ? activeGpu.hist.gfx : []
    readonly property int historySeconds: Math.round(page.history.length * (snap && snap.interval ? snap.interval : 1))

    readonly property real vramFraction: vram.total > 0 ? vram.used / vram.total : 0
    readonly property color loadColor: load.gfx >= 90 ? Kirigami.Theme.negativeTextColor
                                     : (load.gfx >= 70 ? Kirigami.Theme.neutralTextColor : accentColor)
    readonly property color vramColor: memoryColor(vramFraction)
    readonly property bool hasGtt: !vram.shared_only && vram.gtt_total > 0
    readonly property real gttFraction: hasGtt ? vram.gtt_used / vram.gtt_total : 0
    readonly property var radeontop: ready && !suspended && activeGpu.radeontop ? activeGpu.radeontop : null
    readonly property color tempColor: temp.edge === null || temp.edge === undefined ? dimColor
                                     : (temp.edge >= 85 ? Kirigami.Theme.negativeTextColor
                                        : (temp.edge >= 70 ? Kirigami.Theme.neutralTextColor : textColor))

    // Stat tiles follow the sensors the card actually has, to avoid a wall of "—".
    // Clocks are left out when the radeontop section already shows them as bars.
    readonly property var sensorTiles: {
        if (!ready || suspended) {
            return [];
        }
        const items = [];
        const has = (v) => v !== null && v !== undefined && !isNaN(v);
        const sclkBar = radeontopSection.hasSclk;
        const mclkBar = radeontopSection.hasMclk;

        if (has(power.avg)) {
            items.push({ title: qsTr("Power"), value: fixed(power.avg, power.avg < 10 ? 1 : 0), unit: "W" });
        }
        if (has(temp.junction)) {
            items.push({ title: qsTr("Junction"), value: fixed(temp.junction, 0), unit: "°C" });
        }
        if (has(temp.mem)) {
            items.push({ title: qsTr("Memory temp"), value: fixed(temp.mem, 0), unit: "°C" });
        }
        if (has(fan.rpm)) {
            items.push({ title: qsTr("Fan"), value: fixed(fan.rpm, 0), unit: "RPM" });
        }
        if (has(clk.sclk) && !sclkBar) {
            items.push({ title: qsTr("Shader clock"), value: fixed(clk.sclk, 0), unit: "MHz" });
        }
        if (has(clk.mclk) && !mclkBar) {
            items.push({ title: qsTr("Memory clock"), value: fixed(clk.mclk, 0), unit: "MHz" });
        }
        if (has(activeGpu.volt)) {
            items.push({ title: qsTr("Voltage"), value: fixed(activeGpu.volt, 0), unit: "mV" });
        }

        // Pad cards with few sensors so they still get a tidy row.
        if (items.length < 4 && has(clk.max) && !sclkBar) {
            items.push({ title: qsTr("Max clock"), value: fixed(clk.max, 0), unit: "MHz" });
        }
        if (items.length < 4) {
            items.push({ title: qsTr("Media engine"), value: fixed(load.media, 0), unit: "%" });
        }
        if (items.length < 4 && vram.shared_only) {
            items.push({ title: qsTr("Shared used"), value: fixed(vram.used, 0), unit: "MiB" });
        }
        return items;
    }

    function memoryColor(fraction) {
        return fraction >= 0.9 ? Kirigami.Theme.negativeTextColor
             : (fraction >= 0.75 ? Kirigami.Theme.neutralTextColor : accentColor);
    }

    function fixed(value, digits) {
        if (value === null || value === undefined || isNaN(value)) {
            return "—";
        }
        return digits > 0 ? Number(value).toFixed(digits) : String(Math.round(value));
    }

    function gib(mib) {
        return (mib / 1024).toFixed(1) + " G";
    }

    function metaLine() {
        if (!ready) {
            if (snap === null) {
                return qsTr("Starting the collector…");
            }
            return snap.error ? qsTr("Collector unavailable") : qsTr("Reading GPU data…");
        }
        if (suspended) {
            return [activeGpu.chip, activeGpu.type, qsTr("Suspended (not woken for sampling)")].filter(Boolean).join("  \u00b7  ");
        }
        const parts = [];
        if (activeGpu.chip) {
            parts.push(activeGpu.chip);
        }
        if (activeGpu.type) {
            parts.push(activeGpu.type);
        }
        if (activeGpu.pcie) {
            parts.push(activeGpu.pcie);
        }
        return parts.join("  \u00b7  ");
    }

    Layout.minimumWidth: Kirigami.Units.gridUnit * 21
    Layout.preferredWidth: Kirigami.Units.gridUnit * 25
    Layout.maximumWidth: Kirigami.Units.gridUnit * 34
    Layout.minimumHeight: Kirigami.Units.gridUnit * 22
    Layout.preferredHeight: Kirigami.Units.gridUnit * 38

    contentItem: Item {
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Math.round(Kirigami.Units.gridUnit * 0.85)
            spacing: Kirigami.Units.largeSpacing

            // ---------------- GPU switcher (two or more GPUs) ----------------
            RowLayout {
                Layout.fillWidth: true
                visible: page.gpus.length > 1
                spacing: Kirigami.Units.smallSpacing

                Repeater {
                    model: page.gpus

                    delegate: Rectangle {
                        id: pill

                        required property var modelData
                        readonly property bool selected: page.activeGpu !== null && modelData.id === page.activeGpu.id
                        readonly property bool cardSuspended: modelData.power_state === "suspended"

                        Layout.fillWidth: true
                        implicitHeight: Math.round(Kirigami.Units.gridUnit * 1.75)
                        radius: Kirigami.Units.smallSpacing
                        color: selected
                               ? Qt.rgba(page.accentColor.r, page.accentColor.g, page.accentColor.b, 0.18)
                               : (pillHover.hovered
                                  ? Qt.rgba(page.textColor.r, page.textColor.g, page.textColor.b, 0.08)
                                  : Qt.rgba(page.textColor.r, page.textColor.g, page.textColor.b, 0.04))
                        border.width: 1
                        border.color: selected
                                      ? Qt.rgba(page.accentColor.r, page.accentColor.g, page.accentColor.b, 0.5)
                                      : Qt.rgba(page.textColor.r, page.textColor.g, page.textColor.b, 0.1)

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
                            anchors.rightMargin: Kirigami.Units.smallSpacing * 1.5
                            spacing: Kirigami.Units.smallSpacing

                            Text {
                                Layout.fillWidth: true
                                text: pill.modelData.short_name || pill.modelData.name
                                color: pill.selected ? page.accentColor : page.textColor
                                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.6)
                                font.bold: pill.selected
                                elide: Text.ElideRight
                            }

                            Text {
                                text: pill.cardSuspended ? qsTr("Asleep") : Math.round(pill.modelData.load.gfx) + "%"
                                color: pill.selected ? page.accentColor : page.dimColor
                                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.56)
                                font.features: ({ "tnum": 1 })
                            }
                        }

                        HoverHandler {
                            id: pillHover
                            cursorShape: Qt.PointingHandCursor
                        }

                        TapHandler {
                            onTapped: page.selectGpu(pill.modelData.id)
                        }
                    }
                }
            }

            // ---------------- Header: load ring, model, temperature / sleep badge ----------------
            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(Kirigami.Units.gridUnit * 0.7)

                Item {
                    Layout.preferredWidth: Math.round(Kirigami.Units.gridUnit * 2.6)
                    Layout.preferredHeight: Layout.preferredWidth

                    RingGauge {
                        anchors.fill: parent
                        value: page.suspended ? 0 : page.load.gfx
                        color: page.suspended ? page.dimColor : page.loadColor
                        opacity: page.ready && !page.suspended ? 1 : 0.35
                    }

                    Text {
                        anchors.centerIn: parent
                        text: !page.ready ? "—" : (page.suspended ? "Zzz" : Math.round(page.load.gfx) + "%")
                        color: page.suspended ? page.dimColor : page.textColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                        font.bold: true
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Text {
                        Layout.fillWidth: true
                        text: page.ready ? page.activeGpu.name : qsTr("GPU monitor")
                        color: page.textColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.84)
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: page.metaLine()
                        color: page.dimColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.58)
                        elide: Text.ElideRight
                    }
                }

                Rectangle {
                    visible: page.ready && (page.suspended || (page.temp.edge !== null && page.temp.edge !== undefined))
                    implicitWidth: badgeLabel.implicitWidth + Kirigami.Units.smallSpacing * 3
                    implicitHeight: Kirigami.Units.gridUnit * 1.6
                    radius: height / 2
                    readonly property color badgeColor: page.suspended ? page.dimColor : page.tempColor
                    color: Qt.rgba(badgeColor.r, badgeColor.g, badgeColor.b, 0.14)
                    border.width: 1
                    border.color: Qt.rgba(badgeColor.r, badgeColor.g, badgeColor.b, 0.3)

                    Text {
                        id: badgeLabel
                        anchors.centerIn: parent
                        text: page.suspended ? qsTr("Asleep") : page.fixed(page.temp.edge, 0) + " °C"
                        color: parent.badgeColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                        font.bold: true
                    }
                }
            }

            // ---------------- Overview ----------------
            // Takes its natural height when there is room; otherwise it shrinks and
            // scrolls so the process list below stays usable.
            Item {
                id: overviewFrame
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                Layout.preferredHeight: overviewColumn.implicitHeight
                Layout.maximumHeight: overviewColumn.implicitHeight
                visible: page.ready && !page.suspended

                Flickable {
                    id: overview
                    anchors.fill: parent
                    clip: true
                    contentWidth: width
                    contentHeight: overviewColumn.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds

                    ColumnLayout {
                        id: overviewColumn
                        width: overview.width
                        spacing: Kirigami.Units.largeSpacing

                        // ---------------- VRAM / shared memory and GTT ----------------
                        MeterBar {
                            visible: page.vram.total > 0
                            title: page.vram.shared_only ? qsTr("Shared memory") : qsTr("VRAM")
                            value: page.gib(page.vram.used) + " / " + page.gib(page.vram.total)
                            caption: Math.round(page.vramFraction * 100) + "%"
                            fraction: page.vramFraction
                            barColor: page.vramColor
                            textColor: page.textColor
                        }

                        MeterBar {
                            visible: page.hasGtt
                            title: "GTT"
                            value: page.gib(page.vram.gtt_used) + " / " + page.gib(page.vram.gtt_total)
                            caption: Math.round(page.gttFraction * 100) + "%"
                            fraction: page.gttFraction
                            barColor: page.memoryColor(page.gttFraction)
                            textColor: page.textColor
                        }

                        // ---------------- radeontop ----------------
                        RadeontopSection {
                            id: radeontopSection
                            Layout.fillWidth: true
                            stats: page.radeontop
                            showPipeline: page.showPipeline
                            textColor: page.textColor
                            barColor: page.accentColor
                        }

                        // ---------------- Load history ----------------
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            visible: page.history.length > 1

                            RowLayout {
                                Layout.fillWidth: true

                                Text {
                                    text: qsTr("GPU load")
                                    color: page.faintColor
                                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
                                }

                                Item { Layout.fillWidth: true }

                                Text {
                                    text: qsTr("Last %1 s").arg(page.historySeconds)
                                    color: page.faintColor
                                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
                                }
                            }

                            Sparkline {
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.round(Kirigami.Units.gridUnit * 1.7)
                                values: page.history
                                lineColor: page.loadColor
                            }
                        }

                        // ---------------- Sensor tiles ----------------
                        GridLayout {
                            Layout.fillWidth: true
                            visible: page.sensorTiles.length > 0
                            columns: Math.min(4, Math.max(2, page.sensorTiles.length))
                            columnSpacing: Kirigami.Units.smallSpacing
                            rowSpacing: Kirigami.Units.smallSpacing
                            uniformCellWidths: true

                            // Model is the tile count, so values update in place.
                            Repeater {
                                model: page.sensorTiles.length

                                delegate: StatTile {
                                    required property int index
                                    readonly property var tileData: page.sensorTiles[index] || ({ title: "", value: "", unit: "" })
                                    title: tileData.title
                                    value: tileData.value
                                    unit: tileData.unit
                                    textColor: page.textColor
                                }
                            }
                        }
                    }
                }

                // Scroll position hint, drawn in the right margin.
                Rectangle {
                    visible: overview.contentHeight > overview.height + 1
                    width: 3
                    radius: 1.5
                    x: parent.width + Kirigami.Units.smallSpacing
                    height: Math.max(Math.min(24, parent.height),
                                     parent.height * parent.height / Math.max(1, overview.contentHeight))
                    y: overview.contentY / Math.max(1, overview.contentHeight - overview.height) * (parent.height - height)
                    color: Qt.rgba(page.textColor.r, page.textColor.g, page.textColor.b, 0.3)
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                visible: page.ready && !page.suspended
                color: page.hairline
            }

            // ---------------- Processes ----------------
            ProcessList {
                Layout.fillWidth: true
                Layout.fillHeight: true
                // Preferred equals minimum so the overview gets space first.
                Layout.minimumHeight: Kirigami.Units.gridUnit * 8
                Layout.preferredHeight: Kirigami.Units.gridUnit * 8
                visible: page.ready && !page.suspended
                snap: page.activeGpu
                maxProcs: page.maxProcs
                preferredSort: page.preferredSort
                active: page.active
            }

            // ---------------- Suspended notice ----------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page.ready && page.suspended
                spacing: Kirigami.Units.smallSpacing

                Item { Layout.fillHeight: true }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("This GPU is in deep power-saving sleep (D3)")
                    color: page.textColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.72)
                    font.bold: true
                    wrapMode: Text.WordWrap
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("Hardware sensors are not read, to avoid waking it. Readings resume when a program uses the GPU.")
                    color: page.dimColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.58)
                    wrapMode: Text.WordWrap
                }

                Item { Layout.fillHeight: true }
            }

            // ---------------- Error / waiting state ----------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !page.ready
                spacing: Kirigami.Units.smallSpacing

                Item { Layout.fillHeight: true }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: page.snap === null ? qsTr("Starting the collector…") : (page.snap.error || qsTr("Unknown error"))
                    color: page.textColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.75)
                    font.bold: true
                    wrapMode: Text.WordWrap
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    visible: page.snap !== null && !!page.snap.hint
                    text: page.snap !== null ? (page.snap.hint || "") : ""
                    color: page.dimColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.6)
                    wrapMode: Text.WordWrap
                }

                Item { Layout.fillHeight: true }
            }
        }
    }
}
