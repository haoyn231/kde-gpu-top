// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// 离屏渲染工具：不启动 plasmashell，直接把真实的弹窗 QML 渲染成 PNG。
//
// 路径固定为 /tmp，由 tools/render-preview.sh 准备：
//   /tmp/gpu-preview.json        多卡 Schema v2 快照数据
//   /tmp/gpu-preview-mode.txt    内容为 error 时渲染错误态
//   /tmp/gpu-preview-index.txt   要选中的 GPU 索引（默认 0）
//   /tmp/preview-full.png        输出

import QtQuick
import QtQuick.Window
import org.kde.kirigami as Kirigami
import "../package/contents/ui"

Window {
    id: win

    readonly property string sourcePath: "/tmp/gpu-preview.json"
    readonly property string outputPath: "/tmp/preview-full.png"

    property var snapshot: null
    property var gpus: []
    property int selectedIndex: 0
    property bool errorMode: false

    readonly property var activeGpu: (gpus.length > 0 && selectedIndex >= 0 && selectedIndex < gpus.length)
                                     ? gpus[selectedIndex] : null

    width: Kirigami.Units.gridUnit * 25
    height: Kirigami.Units.gridUnit * 31
    visible: true
    color: Kirigami.Theme.backgroundColor

    function readText(path) {
        try {
            const xhr = new XMLHttpRequest();
            xhr.open("GET", "file://" + path, false);
            xhr.send(null);
            return xhr.responseText || "";
        } catch (error) {
            return "";
        }
    }

    function load() {
        errorMode = readText("/tmp/gpu-preview-mode.txt").trim() === "error";
        if (errorMode) {
            snapshot = {
                schema: 2,
                ok: false,
                ts: Date.now() / 1000,
                error: "未检测到受支持的 GPU",
                hint: "确认 amdgpu / i915 / xe 内核驱动已加载：ls /sys/class/drm",
                gpus: []
            };
            gpus = [];
            return;
        }
        const idxRaw = readText("/tmp/gpu-preview-index.txt").trim();
        selectedIndex = idxRaw !== "" ? (parseInt(idxRaw, 10) || 0) : 0;

        const text = readText(sourcePath);
        try {
            snapshot = JSON.parse(text);
            gpus = (snapshot && snapshot.ok && snapshot.gpus) ? snapshot.gpus : [];
            if (selectedIndex >= gpus.length) {
                selectedIndex = 0;
            }
            if (activeGpu) {
                console.log("预览数据：", activeGpu.name, "负载", activeGpu.load.gfx,
                            "进程", activeGpu.procs.length,
                            "历史", activeGpu.hist ? activeGpu.hist.gfx.length : 0);
            }
        } catch (error) {
            console.warn("读取快照失败：", error, text.slice(0, 120));
            snapshot = { schema: 2, ok: false, ts: Date.now() / 1000, error: "快照读取失败", hint: sourcePath, gpus: [] };
            gpus = [];
        }
    }

    Rectangle {
        anchors.fill: parent
        color: Kirigami.Theme.backgroundColor
    }

    FullRepresentation {
        anchors.fill: parent
        snap: win.snapshot
        gpus: win.gpus
        activeGpu: win.activeGpu
        maxProcs: 12
        preferredSort: "vram"
        active: true
    }

    Component.onCompleted: load()

    Timer {
        interval: 900
        running: true
        repeat: false
        onTriggered: {
            win.contentItem.grabToImage(function (result) {
                console.log("已保存：", win.outputPath, result.saveToFile(win.outputPath));
                Qt.quit();
            }, Qt.size(win.width, win.height));
        }
    }
}
