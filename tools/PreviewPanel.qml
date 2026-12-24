// SPDX-License-Identifier: MIT
//
// Offscreen harness for CompactRepresentation inside a mock panel; driven by
// render_preview.py.

import QtQuick
import org.kde.kirigami as Kirigami
import "../package/contents/ui"

Rectangle {
    id: harness

    property string snapshotJson: ""
    property int gpuIndex: 0
    property bool vertical: false
    property int thickness: 44
    property string memoryUnit: "percent"

    readonly property var snapshot: snapshotJson !== "" ? JSON.parse(snapshotJson) : null
    readonly property var gpus: snapshot !== null && snapshot.ok === true && snapshot.gpus ? snapshot.gpus : []

    width: vertical ? thickness : compact.implicitWidth + 16
    height: vertical ? compact.implicitHeight + 16 : thickness
    color: Kirigami.Theme.backgroundColor

    CompactRepresentation {
        id: compact
        anchors.centerIn: parent
        width: harness.vertical ? harness.thickness : implicitWidth
        height: implicitHeight
        gpu: harness.gpus.length > harness.gpuIndex ? harness.gpus[harness.gpuIndex] : null
        memoryUnit: harness.memoryUnit
        vertical: harness.vertical
    }
}
