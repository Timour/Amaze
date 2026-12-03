// An Amaze SVG icon drawn by Qt from its file in ui/; `color` fills its art where Amaze recolours it.
import QtQuick
import QtQuick.Controls.impl

Item {    // its user sets its size; an Item, so the art's pixels never feed back into a layout
    id: root

    property string file: ""    // the art's file name in ui/
    property alias color: art.color
    readonly property alias sourceSize: art.sourceSize
    readonly property real uiScale: SharedState?.uiScale || 1.0    // its window's scale, as Houdini's Menu reads it

    IconImage {
        id: art
        anchors.fill: parent
        source: root.file ? Qt.resolvedUrl("../" + root.file) : ""
        // drawn at its size on screen: Qt draws an SVG at this size times the screen's ratio
        sourceSize: Qt.size(root.width * root.uiScale, root.height * root.uiScale)
    }
}
