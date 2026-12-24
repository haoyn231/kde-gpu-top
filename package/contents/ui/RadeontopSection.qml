// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// The "radeontop" section of the popup: clock bars and graphics pipeline blocks.
// The pipeline Repeater has a constant model (block keys); only values are bound,
// so bars animate instead of being rebuilt on every sample.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: section

    property var stats: null            // gpu.radeontop, or null to hide the section
    property bool showPipeline: true
    property color textColor: Kirigami.Theme.textColor
    property color barColor: Kirigami.Theme.highlightColor

    readonly property bool present: stats !== null && stats !== undefined
    readonly property bool available: present && stats.available === true
    readonly property var blocks: available && stats.blocks ? stats.blocks : ({})
    readonly property bool hasSclk: available && (isNumber(stats.sclk_pct) || isNumber(stats.sclk_mhz))
    readonly property bool hasMclk: available && (isNumber(stats.mclk_pct) || isNumber(stats.mclk_mhz))

    // Order and names follow radeontop.
    readonly property var blockKeys: ["ee", "vgt", "ta", "sx", "sh", "spi", "sc", "pa", "db", "cb"]
    readonly property var blockNames: ({
        "ee": qsTr("Event Engine"),
        "vgt": qsTr("Vertex Grouper + Tesselator"),
        "ta": qsTr("Texture Addresser"),
        "sx": qsTr("Shader Export"),
        "sh": qsTr("Sequencer Instruction Cache"),
        "spi": qsTr("Shader Interpolator"),
        "sc": qsTr("Scan Converter"),
        "pa": qsTr("Primitive Assembly"),
        "db": qsTr("Depth Block"),
        "cb": qsTr("Color Block")
    })
    readonly property bool hasBlocks: blockKeys.some((key) => isNumber(blocks[key]))

    function isNumber(value) {
        return typeof value === "number" && isFinite(value);
    }

    function percentText(value) {
        return isNumber(value) ? Math.round(value) + "%" : "";
    }

    function mhzText(value) {
        return isNumber(value) ? Math.round(value) + " MHz" : "—";
    }

    visible: present
    spacing: Kirigami.Units.smallSpacing

    RowLayout {
        Layout.fillWidth: true
        spacing: Kirigami.Units.smallSpacing

        Text {
            text: "radeontop"
            color: section.textColor
            font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.66)
            font.bold: true
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.12)
        }
    }

    Text {
        Layout.fillWidth: true
        visible: section.present && !section.available
        text: section.present && section.stats.error ? String(section.stats.error).replace(/\s+/g, " ")
                                                     : qsTr("radeontop data is not available")
        textFormat: Text.PlainText
        color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.6)
        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.58)
        elide: Text.ElideRight
        maximumLineCount: 1
    }

    RowLayout {
        Layout.fillWidth: true
        visible: section.hasSclk || section.hasMclk
        spacing: Kirigami.Units.largeSpacing
        uniformCellSizes: true

        MeterBar {
            visible: section.hasSclk
            Layout.preferredWidth: 0
            title: qsTr("Shader clock")
            caption: section.hasSclk ? section.percentText(section.stats.sclk_pct) : ""
            value: section.hasSclk ? section.mhzText(section.stats.sclk_mhz) : ""
            fraction: section.hasSclk && section.isNumber(section.stats.sclk_pct) ? section.stats.sclk_pct / 100 : 0
            barColor: section.barColor
            textColor: section.textColor
        }

        MeterBar {
            visible: section.hasMclk
            Layout.preferredWidth: 0
            title: qsTr("Memory clock")
            caption: section.hasMclk ? section.percentText(section.stats.mclk_pct) : ""
            value: section.hasMclk ? section.mhzText(section.stats.mclk_mhz) : ""
            fraction: section.hasMclk && section.isNumber(section.stats.mclk_pct) ? section.stats.mclk_pct / 100 : 0
            barColor: section.barColor
            textColor: section.textColor
        }
    }

    GridLayout {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        visible: section.showPipeline && section.hasBlocks
        columns: 2
        uniformCellWidths: true
        columnSpacing: Kirigami.Units.largeSpacing
        rowSpacing: Kirigami.Units.smallSpacing

        Repeater {
            model: section.blockKeys

            delegate: PipelineCell {
                required property string modelData

                Layout.fillWidth: true
                Layout.preferredWidth: 0
                name: section.blockNames[modelData]
                value: section.isNumber(section.blocks[modelData]) ? section.blocks[modelData] : null
                textColor: section.textColor
                barColor: section.barColor
            }
        }
    }
}
