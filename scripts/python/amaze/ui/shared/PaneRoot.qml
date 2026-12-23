// The root of an Amaze pane: Houdini's background and scale, as Houdini's own QML roots have them.
import QtQuick
import QtQuick.Templates as T
import houdini.ui

Rectangle {
    id: root

    default property alias content: surface.data    // the pane's parts, laid out in design px

    anchors.fill: parent
    color: Theme.bg

    T.Control {    // hands its font down to every control in the pane
        anchors.fill: parent
        font.family: AmazeFont.interfaceFamily

        ScaledContent {
            id: surface
        }
    }
}
