// The right pane beside the grid in a SplitView, whose handle resizes it: its header band over its body.
import QtQuick
import QtQuick.Layouts
import houdini.ui

Rectangle {
    id: root

    property string pane: ""    // which of the right pane's panes this is, its button checked in the switch
    property var drawn: ({})    // the pane's figures and colours: its band, colour and dimmed look
    property var header: ({})    // the engine's header: name, type, dimmed
    readonly property bool dimmed: root.header.dimmed    // nothing selected: the band is dimmed
    property alias band: band    // the header band: its switch, texts and figures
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
            panes: SharedState.sidePanes
            shows: root.pane
            switchable: SharedState.takesInfo || SharedState.takesComments
            iconColor: root.dimmed ? root.drawn.dim_icon : "transparent"
            iconOpacity: root.dimmed ? root.drawn.dim_icon_opacity : 1
            onSwitched: pane => SharedState.showInSidePane(pane)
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
