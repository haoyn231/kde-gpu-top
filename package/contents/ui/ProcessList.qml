// SPDX-FileCopyrightText: 2026 haoyn231
// SPDX-License-Identifier: MIT
//
// Per-process usage list.
//
// Refresh strategy follows DankMaterialShell's ProcessesView: the model is only
// updated while the list is at the very top; once the user scrolls down it
// freezes, so re-sorting does not interrupt reading. Returning to the top (or
// clicking the "Paused" badge) resumes live updates.

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: section

    property var snap: null
    property int maxProcs: 12
    property string preferredSort: "vram"
    property bool active: true          // no model updates while the popup is closed

    property string sortKey: preferredSort
    property bool sortDesc: true
    property bool paused: false
    property int expandedPid: -1

    readonly property bool ready: snap !== null && snap !== undefined && snap.vram !== undefined
    readonly property bool sharedOnly: ready && snap.vram.shared_only === true
    // VRAM and GTT get their own columns when the GPU has both.
    readonly property bool splitMemory: ready && !sharedOnly && snap.vram.gtt_total > 0
    readonly property int processCount: ready ? (snap.proc_count || 0) : 0
    readonly property color textColor: Kirigami.Theme.textColor
    readonly property color accentColor: Kirigami.Theme.highlightColor
    // Column widths, shared with the rows. Narrower with two memory columns so
    // that the name stays readable at the minimum popup width.
    readonly property real pidWidth: Math.round(Kirigami.Units.gridUnit * (splitMemory ? 2.6 : 2.9))
    readonly property real gfxWidth: Math.round(Kirigami.Units.gridUnit * (splitMemory ? 2.2 : 2.4))
    readonly property real vramWidth: Math.round(Kirigami.Units.gridUnit * (splitMemory ? 3.0 : 4.2))
    readonly property real gttWidth: Math.round(Kirigami.Units.gridUnit * 3.0)

    property string lastSignature: ""

    implicitHeight: Kirigami.Units.gridUnit * 11
    implicitWidth: Kirigami.Units.gridUnit * 18

    onPreferredSortChanged: {
        sortKey = preferredSort;
        sortDesc = true;
        resume();
    }
    onSnapChanged: refresh()
    onActiveChanged: {
        if (active) {
            // Each time the popup opens, go back to the column picked on the panel.
            sortKey = preferredSort;
            sortDesc = true;
            resume();
        }
    }

    function resume() {
        if (list.contentY > 0) {
            list.positionViewAtBeginning();
        }
        paused = false;
        lastSignature = "";
        refresh();
    }

    function setSort(key) {
        if (sortKey === key) {
            sortDesc = !sortDesc;
        } else {
            sortKey = key;
            sortDesc = true;
        }
        resume();
    }

    // Sorted processes as the model should look.
    function wantedRows() {
        // Do not read the `ready` binding here: it is still stale while the change
        // notification runs, so recompute from snap.
        const usable = snap !== null && snap !== undefined && snap.vram !== undefined;
        if (!usable || !snap.procs || snap.procs.length === 0) {
            return [];
        }
        const rows = snap.procs.slice(0);
        const key = sortKey;
        const desc = sortDesc;
        // On shared-only GPUs the backend already reports GTT in `vram`.
        const shared = snap.vram.shared_only === true;
        const memory = (row) => row.vram + (shared ? 0 : (row.gtt || 0));
        rows.sort(function (left, right) {
            let diff = 0;
            if (key === "gfx") {
                diff = left.gfx - right.gfx;
            } else if (key === "name") {
                const a = String(left.name).toLowerCase();
                const b = String(right.name).toLowerCase();
                diff = a < b ? -1 : (a > b ? 1 : 0);
            } else {
                diff = memory(left) - memory(right);      // "vram" means all GPU memory
            }
            if (diff === 0) {
                diff = left.pid - right.pid;
            }
            return desc ? -diff : diff;
        });

        const limited = rows.slice(0, Math.max(1, maxProcs));
        const out = [];
        for (let i = 0; i < limited.length; ++i) {
            const item = limited[i];
            out.push({
                pid: item.pid,
                name: item.name,
                cmd: item.cmd,
                ppid: item.ppid,
                vram: item.vram,
                gtt: item.gtt,
                gfx: item.gfx,
                media: item.media
            });
        }
        return out;
    }

    // Reconcile the model incrementally instead of clear() + append(), which
    // would destroy every delegate and flicker. Rows are moved, added, removed
    // and patched in place.
    function refresh() {
        if (!active || paused) {
            return;
        }
        const wanted = wantedRows();

        let signature = "";
        for (let i = 0; i < wanted.length; ++i) {
            const row = wanted[i];
            signature += row.pid + ":" + row.name + ":" + row.gfx + ":" + row.vram
                       + ":" + row.gtt + ":" + row.media + ";";
        }
        if (signature === lastSignature) {
            return;                        // nothing changed
        }
        lastSignature = signature;

        // 1) Align row order with the pid sequence: move known rows, insert new ones.
        for (let i = 0; i < wanted.length; ++i) {
            if (i >= procModel.count) {
                procModel.append(wanted[i]);
                continue;
            }
            if (procModel.get(i).pid === wanted[i].pid) {
                continue;
            }
            let existing = -1;
            for (let j = i + 1; j < procModel.count; ++j) {
                if (procModel.get(j).pid === wanted[i].pid) {
                    existing = j;
                    break;
                }
            }
            if (existing >= 0) {
                procModel.move(existing, i, 1);
            } else {
                procModel.insert(i, wanted[i]);
            }
        }

        // 2) Drop the surplus tail.
        if (procModel.count > wanted.length) {
            procModel.remove(wanted.length, procModel.count - wanted.length);
        }

        // 3) Update only the fields that changed.
        for (let i = 0; i < wanted.length; ++i) {
            const current = procModel.get(i);
            const target = wanted[i];
            for (const key in target) {
                if (current[key] !== target[key]) {
                    procModel.setProperty(i, key, target[key]);
                }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Kirigami.Units.smallSpacing

        // ---------- Title bar ----------
        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            Text {
                text: qsTr("Processes")
                color: section.textColor
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.66)
                font.bold: true
            }

            Text {
                text: section.processCount
                visible: section.ready
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.45)
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.6)
            }

            Rectangle {
                visible: section.paused
                implicitWidth: pausedLabel.implicitWidth + Kirigami.Units.smallSpacing * 2
                implicitHeight: Kirigami.Units.gridUnit * 1.35
                radius: height / 2
                color: Qt.rgba(section.accentColor.r, section.accentColor.g, section.accentColor.b, 0.18)

                Text {
                    id: pausedLabel
                    anchors.centerIn: parent
                    text: qsTr("Paused \u00b7 back to top")
                    color: section.accentColor
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.55)
                }

                TapHandler { onTapped: section.resume() }
            }

            Item { Layout.fillWidth: true }

            SortChip {
                text: qsTr("Memory")
                active: section.sortKey === "vram"
                descending: section.sortDesc
                onClicked: section.setSort("vram")
            }

            SortChip {
                text: qsTr("GPU")
                active: section.sortKey === "gfx"
                descending: section.sortDesc
                onClicked: section.setSort("gfx")
            }
        }

        // ---------- Column headers ----------
        // Same geometry as the delegate (width - 10 for the scroll hint, small
        // side margins) so headers and values line up.
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: headerRow.implicitHeight
            visible: section.ready

            RowLayout {
                id: headerRow
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.leftMargin: Kirigami.Units.smallSpacing
                width: Math.max(0, list.width - 10 - Kirigami.Units.smallSpacing * 2)
                spacing: Kirigami.Units.smallSpacing

            Text {
                Layout.fillWidth: true
                text: qsTr("Name")
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.36)
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
            }
            Text {
                Layout.preferredWidth: section.pidWidth
                horizontalAlignment: Text.AlignRight
                text: "PID"
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.36)
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
            }
            Text {
                Layout.preferredWidth: section.gfxWidth
                horizontalAlignment: Text.AlignRight
                text: "GPU"
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.36)
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
            }
                Text {
                    Layout.preferredWidth: section.vramWidth
                    horizontalAlignment: Text.AlignRight
                    text: section.sharedOnly ? qsTr("Memory") : qsTr("VRAM")
                    color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.36)
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
                }
                Text {
                    Layout.preferredWidth: section.gttWidth
                    visible: section.splitMemory
                    horizontalAlignment: Text.AlignRight
                    text: "GTT"
                    color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.36)
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.54)
                }
            }
        }

        // ---------- List ----------
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            ListView {
                id: list
                anchors.fill: parent
                clip: true
                model: procModel
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 400
                bottomMargin: Kirigami.Units.smallSpacing
                onContentYChanged: {
                    if (contentY > 1 && !section.paused) {
                        section.paused = true;
                    } else if (contentY <= 1 && section.paused) {
                        section.paused = false;
                        section.lastSignature = "";
                        section.refresh();
                    }
                }

                // Short animation for rows moved by re-sorting.
                move: Transition {
                    NumberAnimation {
                        properties: "y"
                        duration: Kirigami.Units.shortDuration
                        easing.type: Easing.OutCubic
                    }
                }

                displaced: Transition {
                    NumberAnimation {
                        properties: "y"
                        duration: Kirigami.Units.shortDuration
                        easing.type: Easing.OutCubic
                    }
                }

                delegate: ProcessRow {
                    width: list.width - 10
                    name: model.name
                    pid: model.pid
                    cmd: model.cmd
                    ppid: model.ppid
                    vram: model.vram
                    gtt: model.gtt
                    gfx: model.gfx
                    media: model.media
                    sharedOnly: section.sharedOnly
                    splitMemory: section.splitMemory
                    pidWidth: section.pidWidth
                    gfxWidth: section.gfxWidth
                    vramWidth: section.vramWidth
                    gttWidth: section.gttWidth
                    expanded: section.expandedPid === model.pid
                    onToggled: section.expandedPid = (section.expandedPid === model.pid ? -1 : model.pid)
                }
            }

            // Very thin scroll position hint; takes no focus or wheel events.
            Rectangle {
                id: scrollHint
                visible: list.contentHeight > list.height + 1
                width: 3
                radius: 1.5
                height: Math.max(24, list.height * list.height / Math.max(1, list.contentHeight))
                x: parent.width - width - 1
                y: list.contentY / Math.max(1, list.contentHeight - list.height) * (list.height - height)
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.25)
            }

            Text {
                anchors.centerIn: parent
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                visible: section.ready && procModel.count === 0
                text: qsTr("No processes are using the GPU")
                color: Qt.rgba(section.textColor.r, section.textColor.g, section.textColor.b, 0.45)
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
            }
        }
    }

    ListModel { id: procModel }
}
