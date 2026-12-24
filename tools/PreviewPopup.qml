// SPDX-License-Identifier: MIT
//
// Offscreen harness for FullRepresentation; driven by render_preview.py.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import "../package/contents/ui"

Rectangle {
    id: harness

    property string snapshotJson: ""
    property int gpuIndex: 0
    property bool showPipeline: true
    property bool minimumSize: false

    readonly property var snapshot: snapshotJson !== "" ? JSON.parse(snapshotJson) : null
    readonly property var gpus: snapshot !== null && snapshot.ok === true && snapshot.gpus ? snapshot.gpus : []

    width: minimumSize ? popup.Layout.minimumWidth : popup.Layout.preferredWidth
    height: minimumSize ? popup.Layout.minimumHeight : popup.Layout.preferredHeight
    color: Kirigami.Theme.backgroundColor

    FullRepresentation {
        id: popup
        anchors.fill: parent
        snap: harness.snapshot
        gpus: harness.gpus
        activeGpu: harness.gpus.length > harness.gpuIndex ? harness.gpus[harness.gpuIndex] : null
        maxProcs: 12
        preferredSort: "vram"
        active: true
        showPipeline: harness.showPipeline
    }
}
