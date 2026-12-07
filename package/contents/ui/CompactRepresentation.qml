// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// 面板上的紧凑显示：图标 + GPU 负载 + 显存/共享内存占用。

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: compact

    // 点具体指标时告诉外面"按哪一列打开进程列表"
    signal activated(string sortKey)

    property real gfxLoad: 0
    property real vramPercent: 0
    property string vramText: ""
    property bool ready: false
    property bool suspended: false
    property bool sharedOnly: false
    property bool showIcon: true
    property bool showLoad: true
    property bool showVram: true
    property bool showLabels: true
    property bool vertical: false

    readonly property color textColor: Kirigami.Theme.textColor
    readonly property color dimColor: Qt.rgba(textColor.r, textColor.g, textColor.b, 0.5)
    readonly property color loadColor: suspended ? dimColor
                                     : (gfxLoad >= 90 ? Kirigami.Theme.negativeTextColor
                                        : (gfxLoad >= 70 ? Kirigami.Theme.neutralTextColor : textColor))
    readonly property color vramColor: suspended ? dimColor
                                     : (vramPercent >= 90 ? Kirigami.Theme.negativeTextColor
                                        : (vramPercent >= 75 ? Kirigami.Theme.neutralTextColor : textColor))
    readonly property int iconSize: Kirigami.Units.iconSizes.small

    implicitWidth: metrics.implicitWidth + Kirigami.Units.smallSpacing * 2
    implicitHeight: vertical
        ? metrics.implicitHeight + Kirigami.Units.smallSpacing
        : Math.max(iconSize, metrics.implicitHeight) + Math.round(Kirigami.Units.smallSpacing * 0.6)

    // 面板布局用的就是这几个附加属性，缺了就会退回图标大小的槽位
    Layout.preferredWidth: implicitWidth
    Layout.minimumWidth: implicitWidth
    Layout.maximumWidth: implicitWidth
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight
    Layout.maximumHeight: implicitHeight

    Accessible.name: ready
        ? (suspended
            ? qsTr("GPU 休眠中")
            : qsTr("GPU %1%，%2 %3").arg(Math.round(gfxLoad)).arg(sharedOnly ? qsTr("共享内存") : qsTr("显存")).arg(vramText))
        : qsTr("GPU 监视器")
    Accessible.role: Accessible.Button

    GridLayout {
        id: metrics
        anchors.centerIn: parent
        columns: compact.vertical ? 1 : Math.max(1, compact.groups)
        columnSpacing: Math.round(Kirigami.Units.smallSpacing * 1.2)
        rowSpacing: Math.round(Kirigami.Units.smallSpacing * 0.4)

        // 图标和 GPU 数字算一组：点哪儿都能按 GPU 排序打开
        Metric {
            visible: compact.showIcon || compact.showLoad
            iconSource: compact.showIcon ? "computer-symbolic" : ""
            label: compact.showLoad ? "GPU" : ""
            valueText: !compact.ready ? "—" : (compact.suspended ? "Zzz" : Math.round(compact.gfxLoad) + "%")
            valueColor: compact.ready ? compact.loadColor : compact.dimColor
            sortKey: "gfx"
        }

        Metric {
            visible: compact.showVram && !compact.suspended
            label: compact.sharedOnly ? "MEM" : "VRAM"
            valueText: compact.ready ? compact.vramText : "—"
            valueColor: compact.ready ? compact.vramColor : compact.dimColor
            sortKey: "vram"
        }
    }

    readonly property int groups: {
        let count = 0;
        if (showIcon || showLoad) {
            ++count;
        }
        if (showVram && !suspended) {
            ++count;
        }
        return count;
    }

    component Metric: RowLayout {
        id: metric

        property string iconSource: ""
        property string label: ""
        property string valueText
        property color valueColor: compact.textColor
        property string sortKey: "gfx"

        spacing: Math.round(Kirigami.Units.smallSpacing * 0.9)
        Layout.alignment: Qt.AlignVCenter

        Kirigami.Icon {
            visible: metric.iconSource !== ""
            source: metric.iconSource
            implicitWidth: compact.iconSize
            implicitHeight: compact.iconSize
            Layout.preferredWidth: implicitWidth
            Layout.preferredHeight: implicitHeight
            Layout.alignment: Qt.AlignVCenter
            opacity: compact.ready ? 1 : 0.5
        }

        Text {
            visible: compact.showLabels && metric.label !== ""
            text: metric.label
            font: Kirigami.Theme.smallFont
            color: compact.dimColor
            Layout.alignment: Qt.AlignVCenter
        }

        Text {
            text: metric.valueText
            color: metric.valueColor
            font.features: ({ "tnum": 1 })
            Layout.alignment: Qt.AlignVCenter
        }

        HoverHandler {
            cursorShape: Qt.PointingHandCursor
        }

        // TapHandler 而不是 MouseArea：点击可以生效，拖动仍然交给面板
        TapHandler {
            acceptedButtons: Qt.LeftButton
            onTapped: compact.activated(metric.sortKey)
        }
    }
}
