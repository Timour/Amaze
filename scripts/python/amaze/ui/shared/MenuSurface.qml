// Houdini's menu surface, as its Menu and ComboBox draw it: laid out in design px, scaled once to fill its parent.
import QtQuick
import houdini.ui

Item {
    id: root

    property real uiScale: 1.0

    Rectangle {
        width: root.width / root.uiScale
        height: root.height / root.uiScale
        scale: root.uiScale
        transformOrigin: Item.TopLeft
        radius: 4
        color: Theme.menuSurface
        border.color: Theme.divider

        Rectangle {
            anchors.fill: parent
            anchors.margins: 1
            radius: 3
            color: "transparent"
            border.color: Qt.alpha(Theme.dimFg, 0.5)
        }
    }
}
