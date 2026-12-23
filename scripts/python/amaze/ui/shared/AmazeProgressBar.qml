// Amaze's progress bar, frame QML S03b: a track, and a fill as wide as the share of the work done.
import QtQuick
import houdini.ui

Rectangle {
    id: root

    property real done: 0
    property real total: 0
    property var drawn: ({})    // `amazetheme.drawn_progress`

    height: drawn.height
    radius: height / 2
    color: Theme.field
    Rectangle {
        objectName: "progressFill"
        y: root.drawn.inset
        width: root.total > 0 ? root.width * Math.min(root.done / root.total, 1) : 0
        height: root.height - 2 * y
        radius: height / 2
        color: Theme.highlight
    }
}
