// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3

Kirigami.FormLayout {
    id: page

    property alias cfg_sampleInterval: intervalSpin.value
    property alias cfg_maxProcesses: processSpin.value
    property alias cfg_showIcon: iconCheck.checked
    property alias cfg_showLoad: loadCheck.checked
    property alias cfg_showVram: vramCheck.checked
    property alias cfg_showLabels: labelsCheck.checked
    property alias cfg_vramUnit: vramUnitBox.currentValue
    property alias cfg_sortKey: sortKeyBox.currentValue

    PlasmaComponents3.SpinBox {
        id: intervalSpin
        Kirigami.FormData.label: i18n("刷新间隔：")
        from: 1
        to: 10
        stepSize: 1
        editable: true
    }

    PlasmaComponents3.Label {
        Kirigami.FormData.isSection: false
        text: i18n("后端直接读取内核 sysfs 与 DRM fdinfo，零外部工具依赖；休眠中的独显不会被唤醒。")
        font: Kirigami.Theme.smallFont
        opacity: 0.65
        Layout.maximumWidth: Kirigami.Units.gridUnit * 22
        wrapMode: Text.WordWrap
    }

    Kirigami.Separator {
        Kirigami.FormData.isSection: true
        Kirigami.FormData.label: i18n("面板显示")
    }

    PlasmaComponents3.CheckBox {
        id: iconCheck
        text: i18n("显示 GPU 图标")
    }

    PlasmaComponents3.CheckBox {
        id: loadCheck
        text: i18n("显示负载百分比")
    }

    PlasmaComponents3.CheckBox {
        id: vramCheck
        text: i18n("显示显存 / 共享内存占用")
    }

    PlasmaComponents3.CheckBox {
        id: labelsCheck
        text: i18n("显示 GPU / VRAM 文字标签")
    }

    PlasmaComponents3.ComboBox {
        id: vramUnitBox
        Kirigami.FormData.label: i18n("显存显示为：")
        enabled: vramCheck.checked
        textRole: "text"
        valueRole: "value"
        model: [
            { text: i18n("百分比"), value: "percent" },
            { text: i18n("实际容量"), value: "absolute" }
        ]
    }

    PlasmaComponents3.Label {
        text: i18n("存在多张显卡时，点开面板弹窗即可在顶部切换查看任意显卡，面板显示会同步更新。")
        font: Kirigami.Theme.smallFont
        opacity: 0.65
        Layout.maximumWidth: Kirigami.Units.gridUnit * 22
        wrapMode: Text.WordWrap
    }

    Kirigami.Separator {
        Kirigami.FormData.isSection: true
        Kirigami.FormData.label: i18n("进程列表")
    }

    PlasmaComponents3.SpinBox {
        id: processSpin
        Kirigami.FormData.label: i18n("最多显示：")
        from: 3
        to: 40
        stepSize: 1
        editable: true
    }

    PlasmaComponents3.ComboBox {
        id: sortKeyBox
        Kirigami.FormData.label: i18n("默认排序：")
        textRole: "text"
        valueRole: "value"
        model: [
            { text: i18n("显存占用"), value: "vram" },
            { text: i18n("GPU 占用"), value: "gfx" },
            { text: i18n("进程名"), value: "name" }
        ]
    }
}
