// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kcmutils as KCM
import org.kde.kirigami as Kirigami

KCM.SimpleKCM {
    id: page

    property alias cfg_sampleInterval: intervalSpin.value
    property alias cfg_maxProcesses: processSpin.value
    property alias cfg_showIcon: iconCheck.checked
    property alias cfg_showLoad: loadCheck.checked
    property alias cfg_showVram: vramCheck.checked
    property alias cfg_showGtt: gttCheck.checked
    property alias cfg_showPipeline: pipelineCheck.checked
    property alias cfg_showLabels: labelsCheck.checked
    // Plain properties: a ComboBox's currentValue cannot be set from outside.
    property string cfg_vramUnit
    property string cfg_sortKey

    // plasmashell passes the stored values as initial properties, before the
    // ComboBoxes complete; these also cover an assignment made afterwards.
    onCfg_vramUnitChanged: vramUnitBox.currentIndex = vramUnitBox.indexOfValue(cfg_vramUnit)
    onCfg_sortKeyChanged: sortKeyBox.currentIndex = sortKeyBox.indexOfValue(cfg_sortKey)

    Kirigami.FormLayout {
        QQC2.SpinBox {
            id: intervalSpin
            Kirigami.FormData.label: i18n("Update interval (s):")
            from: 1
            to: 10
            stepSize: 1
            editable: true
        }

        QQC2.Label {
            Kirigami.FormData.isSection: false
            text: i18n("On AMD GPUs, pipeline usage and clocks come from radeontop. Without it, load, memory and sensors are still read from the kernel (sysfs and DRM fdinfo).")
            font: Kirigami.Theme.smallFont
            opacity: 0.65
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            wrapMode: Text.WordWrap
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
            Kirigami.FormData.label: i18n("Panel")
        }

        QQC2.CheckBox {
            id: iconCheck
            text: i18n("Show GPU icon")
        }

        QQC2.CheckBox {
            id: loadCheck
            text: i18n("Show GPU load")
        }

        QQC2.CheckBox {
            id: vramCheck
            text: i18n("Show VRAM / shared memory usage")
        }

        QQC2.CheckBox {
            id: gttCheck
            text: i18n("Show GTT usage")
        }

        QQC2.CheckBox {
            id: labelsCheck
            text: i18n("Show GPU / VRAM / GTT text labels")
        }

        QQC2.ComboBox {
            id: vramUnitBox
            Kirigami.FormData.label: i18n("Show memory as:")
            enabled: vramCheck.checked || gttCheck.checked
            textRole: "text"
            valueRole: "value"
            model: [
                { text: i18n("Percentage"), value: "percent" },
                { text: i18n("Used size"), value: "absolute" }
            ]
            onActivated: page.cfg_vramUnit = currentValue
            Component.onCompleted: currentIndex = indexOfValue(page.cfg_vramUnit)
        }

        QQC2.Label {
            text: i18n("With several GPUs, pick one at the top of the popup; the panel follows.")
            font: Kirigami.Theme.smallFont
            opacity: 0.65
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            wrapMode: Text.WordWrap
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
            Kirigami.FormData.label: i18n("Popup")
        }

        QQC2.CheckBox {
            id: pipelineCheck
            text: i18n("Show radeontop pipeline blocks")
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
            Kirigami.FormData.label: i18n("Process list")
        }

        QQC2.SpinBox {
            id: processSpin
            Kirigami.FormData.label: i18n("Maximum rows:")
            from: 3
            to: 40
            stepSize: 1
            editable: true
        }

        QQC2.ComboBox {
            id: sortKeyBox
            Kirigami.FormData.label: i18n("Sort by:")
            textRole: "text"
            valueRole: "value"
            model: [
                { text: i18n("Memory usage"), value: "vram" },
                { text: i18n("GPU usage"), value: "gfx" },
                { text: i18n("Process name"), value: "name" }
            ]
            onActivated: page.cfg_sortKey = currentValue
            Component.onCompleted: currentIndex = indexOfValue(page.cfg_sortKey)
        }
    }
}
