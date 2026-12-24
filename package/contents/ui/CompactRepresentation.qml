// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// Compact panel view: icon + GPU load + VRAM / shared memory + GTT.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: compact

    // Tells the outside which column to sort the process list by when a metric is clicked.
    signal activated(string sortKey)

    property var gpu: null                  // selected GPU object from the snapshot
    property string memoryUnit: "percent"   // "percent" or "absolute"
    property bool showIcon: true
    property bool showLoad: true
    property bool showVram: true
    property bool showGtt: true
    property bool showLabels: true
    property bool vertical: false

    readonly property bool ready: gpu !== null && gpu !== undefined
    readonly property bool suspended: ready && gpu.power_state === "suspended"
    readonly property var vram: ready && gpu.vram ? gpu.vram : null
    readonly property bool sharedOnly: vram !== null && vram.shared_only === true
    readonly property bool hasGtt: vram !== null && !sharedOnly && vram.gtt_total > 0
    readonly property real gfxLoad: ready && gpu.load ? (gpu.load.gfx || 0) : 0
    readonly property real vramPercent: vram !== null && vram.total > 0 ? (vram.used || 0) / vram.total * 100 : 0
    readonly property real gttPercent: hasGtt ? (vram.gtt_used || 0) / vram.gtt_total * 100 : 0
    readonly property string vramText: !ready || vram === null ? "—" : memoryText(vram.used, vramPercent)
    readonly property string gttText: hasGtt ? memoryText(vram.gtt_used, gttPercent) : "—"

    readonly property bool gttVisible: showGtt && hasGtt && !suspended
    readonly property bool vramVisible: showVram && !suspended
    // Never collapse to an empty, unclickable widget.
    readonly property bool primaryVisible: showIcon || showLoad || (!vramVisible && !gttVisible)
    readonly property int groups: (primaryVisible ? 1 : 0) + (vramVisible ? 1 : 0) + (gttVisible ? 1 : 0)

    readonly property color textColor: Kirigami.Theme.textColor
    readonly property color dimColor: Qt.rgba(textColor.r, textColor.g, textColor.b, 0.6)
    readonly property color loadColor: suspended || !ready ? dimColor
                                     : (gfxLoad >= 90 ? Kirigami.Theme.negativeTextColor
                                        : (gfxLoad >= 70 ? Kirigami.Theme.neutralTextColor : textColor))
    readonly property int iconSize: Kirigami.Units.iconSizes.small

    function memoryText(usedMib, percent) {
        return memoryUnit === "absolute" ? ((usedMib || 0) / 1024).toFixed(1) + " G"
                                         : Math.round(percent) + "%";
    }

    function memoryColor(percent) {
        if (suspended || !ready) {
            return dimColor;
        }
        return percent >= 90 ? Kirigami.Theme.negativeTextColor
             : (percent >= 75 ? Kirigami.Theme.neutralTextColor : textColor);
    }

    implicitWidth: metrics.implicitWidth + Kirigami.Units.smallSpacing * 2
    implicitHeight: vertical
        ? metrics.implicitHeight + Kirigami.Units.smallSpacing
        : Math.max(iconSize, metrics.implicitHeight) + Math.round(Kirigami.Units.smallSpacing * 0.6)

    // The panel layout reads these attached properties; without them it falls back
    // to an icon-sized slot. A vertical panel dictates the width, so only the
    // height is fixed there.
    Layout.fillWidth: vertical
    Layout.preferredWidth: vertical ? -1 : implicitWidth
    Layout.minimumWidth: vertical ? 0 : implicitWidth
    Layout.maximumWidth: vertical ? Number.POSITIVE_INFINITY : implicitWidth
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight
    Layout.maximumHeight: implicitHeight

    Accessible.name: {
        if (!ready) {
            return qsTr("GPU monitor");
        }
        if (suspended) {
            return qsTr("GPU suspended");
        }
        const parts = [qsTr("GPU %1%").arg(Math.round(gfxLoad)),
                       (sharedOnly ? qsTr("shared memory %1") : qsTr("VRAM %1")).arg(vramText)];
        if (hasGtt) {
            parts.push(qsTr("GTT %1").arg(gttText));
        }
        return parts.join(", ");
    }
    Accessible.role: Accessible.Button

    GridLayout {
        id: metrics
        anchors.centerIn: parent
        width: compact.vertical ? compact.width : implicitWidth
        columns: compact.vertical ? 1 : Math.max(1, compact.groups)
        columnSpacing: Math.round(Kirigami.Units.smallSpacing * 1.5)
        rowSpacing: Kirigami.Units.smallSpacing

        // Icon and GPU number form one group: a click anywhere opens sorted by GPU.
        Metric {
            visible: compact.primaryVisible
            iconSource: compact.showIcon || !compact.showLoad ? "computer-symbolic" : ""
            label: compact.showLoad ? "GPU" : ""
            valueText: !compact.showLoad ? ""
                     : (!compact.ready ? "—" : (compact.suspended ? "Zzz" : Math.round(compact.gfxLoad) + "%"))
            valueColor: compact.loadColor
            sortKey: "gfx"
        }

        Metric {
            visible: compact.vramVisible
            label: compact.sharedOnly ? "MEM" : "VRAM"
            valueText: compact.vramText
            valueColor: compact.memoryColor(compact.vramPercent)
            sortKey: "vram"
        }

        Metric {
            visible: compact.gttVisible
            label: "GTT"
            valueText: compact.gttText
            valueColor: compact.memoryColor(compact.gttPercent)
            sortKey: "vram"
        }
    }

    // One metric: a row in horizontal panels, a centred stack in vertical ones.
    component Metric: GridLayout {
        id: metric

        property string iconSource: ""
        property string label: ""
        property string valueText
        property color valueColor: compact.textColor
        property string sortKey: "gfx"

        columns: compact.vertical ? 1 : 3
        columnSpacing: Math.round(Kirigami.Units.smallSpacing * 0.9)
        rowSpacing: 0
        Layout.alignment: Qt.AlignCenter
        Layout.fillWidth: compact.vertical
        // On a narrow vertical panel the texts shrink to fit instead of clipping.
        Layout.minimumWidth: compact.vertical ? 0 : -1
        Layout.maximumWidth: compact.vertical ? compact.width : Number.POSITIVE_INFINITY

        Kirigami.Icon {
            visible: metric.iconSource !== ""
            source: metric.iconSource
            implicitWidth: compact.iconSize
            implicitHeight: compact.iconSize
            Layout.preferredWidth: implicitWidth
            Layout.preferredHeight: implicitHeight
            Layout.alignment: Qt.AlignCenter
            opacity: compact.ready ? 1 : 0.5
        }

        Text {
            // Without a label a vertical stack of bare percentages is ambiguous,
            // but that is the user's explicit choice.
            visible: compact.showLabels && metric.label !== ""
            text: metric.label
            font: Kirigami.Theme.smallFont
            color: compact.dimColor
            horizontalAlignment: Text.AlignHCenter
            fontSizeMode: compact.vertical ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: 7
            minimumPointSize: 5
            Layout.fillWidth: compact.vertical
            Layout.minimumWidth: compact.vertical ? 0 : -1
            Layout.maximumWidth: compact.vertical ? compact.width : Number.POSITIVE_INFINITY
            Layout.alignment: Qt.AlignCenter
        }

        Text {
            visible: metric.valueText !== ""
            text: metric.valueText
            color: metric.valueColor
            font.family: Kirigami.Theme.defaultFont.family
            font.pointSize: Kirigami.Theme.defaultFont.pointSize
            font.features: ({ "tnum": 1 })
            horizontalAlignment: Text.AlignHCenter
            fontSizeMode: compact.vertical ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: 7
            minimumPointSize: 5
            Layout.fillWidth: compact.vertical
            Layout.minimumWidth: compact.vertical ? 0 : -1
            Layout.maximumWidth: compact.vertical ? compact.width : Number.POSITIVE_INFINITY
            Layout.alignment: Qt.AlignCenter
        }

        HoverHandler {
            cursorShape: Qt.PointingHandCursor
        }

        // TapHandler rather than MouseArea: clicks work, drags still reach the panel.
        TapHandler {
            acceptedButtons: Qt.LeftButton
            onTapped: compact.activated(metric.sortKey)
        }
    }
}
