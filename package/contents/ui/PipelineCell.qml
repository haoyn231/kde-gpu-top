// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// One radeontop pipeline block: name and percentage above a thin bar.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3

ColumnLayout {
    id: cell

    property string name
    property var value: null            // 0..100, or null when radeontop has no figure
    property color textColor: Kirigami.Theme.textColor
    property color barColor: Kirigami.Theme.highlightColor

    readonly property bool hasValue: typeof value === "number" && isFinite(value)
    readonly property int percent: hasValue ? Math.round(Math.max(0, Math.min(100, value))) : 0
    readonly property bool idle: percent === 0

    visible: hasValue
    spacing: 2
    opacity: idle ? 0.55 : 1

    Accessible.role: Accessible.StaticText
    Accessible.name: qsTr("%1: %2%").arg(name).arg(percent)

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        Text {
            id: nameLabel
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            text: cell.name
            color: cell.textColor
            font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
            elide: Text.ElideRight
        }

        Text {
            text: cell.percent + "%"
            color: cell.textColor
            font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
            font.bold: !cell.idle
            font.features: ({ "tnum": 1 })
        }
    }

    Item {
        Layout.fillWidth: true
        Layout.preferredHeight: 3

        Rectangle {
            anchors.fill: parent
            radius: height / 2
            color: Qt.rgba(cell.textColor.r, cell.textColor.g, cell.textColor.b, 0.14)
        }

        Rectangle {
            height: parent.height
            radius: height / 2
            width: parent.width * cell.percent / 100
            color: cell.barColor

            Behavior on width {
                NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic }
            }
        }
    }

    HoverHandler { id: hover }

    PlasmaComponents3.ToolTip {
        text: cell.name
        visible: hover.hovered && nameLabel.truncated
    }
}
