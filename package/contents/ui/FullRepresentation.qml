// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// 弹窗内容：多卡切换条（多卡时）→ GPU 概要 → 显存/共享内存条 → 负载趋势 → 自适应传感器 → 进程占用。
// 所有颜色都来自 Kirigami.Theme，明暗主题切换即时生效。

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.extras as PlasmaExtras

PlasmaExtras.Representation {
    id: page

    signal selectGpu(string gpuId)

    property var snap: null            // 顶层 Schema v2 快照（用于错误态与 interval）
    property var gpus: []              // 所有发现的 GPU 数组
    property var activeGpu: null       // 当前选中的 GPU 对象
    property int maxProcs: 12
    property string preferredSort: "vram"
    property bool active: true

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
    readonly property color vramColor: vramFraction >= 0.9 ? Kirigami.Theme.negativeTextColor
                                     : (vramFraction >= 0.75 ? Kirigami.Theme.neutralTextColor : accentColor)
    readonly property color tempColor: temp.edge === null || temp.edge === undefined ? dimColor
                                     : (temp.edge >= 85 ? Kirigami.Theme.negativeTextColor
                                        : (temp.edge >= 70 ? Kirigami.Theme.neutralTextColor : textColor))

    // 根据当前显卡实际拥有的传感器动态生成 StatTile，避免核显出现满屏 "—"
    readonly property var sensorTiles: {
        if (!ready || suspended) {
            return [];
        }
        const items = [];
        const has = (v) => v !== null && v !== undefined && !isNaN(v);

        if (has(power.avg)) {
            items.push({ title: qsTr("功耗"), value: fixed(power.avg, power.avg < 10 ? 1 : 0), unit: "W" });
        }
        if (has(temp.junction)) {
            items.push({ title: qsTr("结温"), value: fixed(temp.junction, 0), unit: "°C" });
        }
        if (has(temp.mem)) {
            items.push({ title: qsTr("显存温度"), value: fixed(temp.mem, 0), unit: "°C" });
        }
        if (has(fan.rpm)) {
            items.push({ title: qsTr("风扇"), value: fixed(fan.rpm, 0), unit: "RPM" });
        }
        if (has(clk.sclk)) {
            items.push({ title: qsTr("核心频率"), value: fixed(clk.sclk, 0), unit: "MHz" });
        }
        if (has(clk.mclk)) {
            items.push({ title: qsTr("显存频率"), value: fixed(clk.mclk, 0), unit: "MHz" });
        }
        if (has(activeGpu.volt)) {
            items.push({ title: qsTr("电压"), value: fixed(activeGpu.volt, 0), unit: "mV" });
        }
        if (!vram.shared_only && vram.gtt_total > 0) {
            items.push({ title: "GTT", value: fixed(vram.gtt_used, 0), unit: "MiB" });
        }

        // 核显等传感器较少的显卡补充上限频率与媒体负载，凑齐干净的 4 格单行
        if (items.length < 4 && has(clk.max)) {
            items.push({ title: qsTr("最高频率"), value: fixed(clk.max, 0), unit: "MHz" });
        }
        if (items.length < 4) {
            items.push({ title: qsTr("媒体引擎"), value: fixed(load.media, 0), unit: "%" });
        }
        if (items.length < 4 && vram.shared_only) {
            items.push({ title: qsTr("共享已用"), value: fixed(vram.used, 0), unit: "MiB" });
        }
        return items;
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
                return qsTr("正在启动采集进程…");
            }
            return snap.error ? qsTr("采集不可用") : qsTr("正在读取 GPU 数据…");
        }
        if (suspended) {
            return [activeGpu.chip, activeGpu.type, qsTr("省电休眠（零唤醒保护）")].filter(Boolean).join("  ·  ");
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
        return parts.join("  ·  ");
    }

    Layout.minimumWidth: Kirigami.Units.gridUnit * 21
    Layout.preferredWidth: Kirigami.Units.gridUnit * 25
    Layout.maximumWidth: Kirigami.Units.gridUnit * 34
    Layout.minimumHeight: Kirigami.Units.gridUnit * 22
    Layout.preferredHeight: Kirigami.Units.gridUnit * 31

    contentItem: Item {
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Math.round(Kirigami.Units.gridUnit * 0.85)
            spacing: Kirigami.Units.largeSpacing

            // ---------------- 多卡切换条（检测到 2 张及以上 GPU 时显示） ----------------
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
                                text: pill.cardSuspended ? qsTr("休眠") : Math.round(pill.modelData.load.gfx) + "%"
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

            // ---------------- 头部：负载环 + 型号 + 温度/休眠徽标 ----------------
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
                        text: page.ready ? page.activeGpu.name : qsTr("GPU 监视器")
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
                        text: page.suspended ? qsTr("休眠") : page.fixed(page.temp.edge, 0) + " °C"
                        color: parent.badgeColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                        font.bold: true
                    }
                }
            }

            // ---------------- 显存 / 共享内存条 ----------------
            MeterBar {
                visible: page.ready && !page.suspended && page.vram.total > 0
                title: page.vram.shared_only ? qsTr("共享内存") : qsTr("显存")
                value: page.gib(page.vram.used) + " / " + page.gib(page.vram.total)
                caption: Math.round(page.vramFraction * 100) + "%"
                fraction: page.vramFraction
                barColor: page.vramColor
                textColor: page.textColor
            }

            // ---------------- 负载趋势 ----------------
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                visible: page.ready && !page.suspended && page.history.length > 1

                RowLayout {
                    Layout.fillWidth: true

                    Text {
                        text: qsTr("GPU 负载")
                        color: page.faintColor
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: qsTr("最近 %1 秒").arg(page.historySeconds)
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

            // ---------------- 自适应传感器小块 ----------------
            GridLayout {
                Layout.fillWidth: true
                visible: page.sensorTiles.length > 0
                columns: Math.min(4, Math.max(2, page.sensorTiles.length))
                columnSpacing: Kirigami.Units.smallSpacing
                rowSpacing: Kirigami.Units.smallSpacing

                Repeater {
                    model: page.sensorTiles

                    delegate: StatTile {
                        required property var modelData
                        title: modelData.title
                        value: modelData.value
                        unit: modelData.unit
                        textColor: page.textColor
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                visible: page.ready && !page.suspended
                color: page.hairline
            }

            // ---------------- 进程 ----------------
            ProcessList {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page.ready && !page.suspended
                snap: page.activeGpu
                maxProcs: page.maxProcs
                preferredSort: page.preferredSort
                active: page.active
            }

            // ---------------- 休眠状态提示 ----------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page.ready && page.suspended
                spacing: Kirigami.Units.smallSpacing

                Item { Layout.fillHeight: true }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("当前显卡处于深度省电休眠（D3）")
                    color: page.textColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.72)
                    font.bold: true
                    wrapMode: Text.WordWrap
                }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("为避免增加功耗，监视器已跳过硬件传感器读取；有程序使用该显卡时会自动恢复显示。")
                    color: page.dimColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.58)
                    wrapMode: Text.WordWrap
                }

                Item { Layout.fillHeight: true }
            }

            // ---------------- 错误 / 等待状态 ----------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !page.ready
                spacing: Kirigami.Units.smallSpacing

                Item { Layout.fillHeight: true }

                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: page.snap === null ? qsTr("正在启动采集进程…") : (page.snap.error || qsTr("未知错误"))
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
