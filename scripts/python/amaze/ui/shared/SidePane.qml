// A pane beside the grid in a SplitView, whose handle resizes it: its header band over its body.
import QtQuick
import QtQuick.Layouts
import houdini.ui

Rectangle {
    id: root

    property var drawn: ({})    // the pane's figures and colours: its band, colour and dimmed look
    property var header: ({})    // the engine's header: name, type, dimmed
    readonly property bool dimmed: root.header.dimmed    // nothing selected: the band is dimmed
    property alias band: band    // the header band: its icon, texts and figures
    property alias buttons: band.buttons    // the band's buttons
    default property alias content: body.data    // the body, filling the room under the band

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        HeaderBand {
            id: band
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            drawn: root.drawn.band
            color: Theme.surfaceLowest    // as Houdini's Node Info window draws its header band
            iconColor: root.dimmed ? root.drawn.dim_icon : root.drawn.color
            iconOpacity: root.dimmed ? root.drawn.dim_icon_opacity : 1
            textOpacity: root.dimmed ? root.drawn.dim_text_opacity : 1
            name: root.header.name
            type: root.header.type
        }
        Item {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
        }
    }
}
