// The band over Comments and Info: their switch, a name in bold and a type, then the buttons it is given.
import QtQuick
import QtQuick.Layouts
import houdini.pluto
import houdini.ui

Rectangle {
    id: root

    property var drawn: ({})    // the frame's figures: header, pad, segment, segment_gap, icon, gap, right_pad
    property var panes: []    // the switch's buttons in order: each pane's name, art, colour and tip
    property string shows: ""    // the pane shown, its button checked
    property bool switchable: true    // false greys the switch out: a world with neither pane, online
    property color iconColor: "transparent"    // fills every button's art; transparent keeps each pane's own
    property real iconOpacity: 1
    property string name: ""
    property string type: ""
    property real textOpacity: 1
    default property alias buttons: row.data    // the band's buttons, right of the type

    signal switched(string pane)    // a press on another pane's button

    function ink(pane) {    // the colour that fills a pane's art
        return root.iconColor.a > 0 ? root.iconColor : pane?.color ?? "transparent"
    }

    implicitHeight: root.drawn.header

    RowLayout {    // one row; every item is centred in the drawn height
        id: row
        anchors.fill: parent
        anchors.leftMargin: root.drawn.pad
        anchors.rightMargin: root.drawn.right_pad
        spacing: root.drawn.gap

        Item {    // QML N07C: with one pane to show, its icon alone, where its button would be
            visible: root.panes.length === 1
            implicitWidth: root.drawn.segment
            implicitHeight: root.drawn.segment

            AmazeIcon {
                anchors.centerIn: parent
                width: root.drawn.icon
                height: width
                file: root.panes[0]?.icon ?? ""
                color: root.ink(root.panes[0])
                opacity: root.iconOpacity
            }
        }
        IconStrip {    // Comments, then Info: N01's and N02J's switch
            objectName: "sidePaneSwitch"
            visible: root.panes.length > 1
            enabled: root.switchable
            implicitHeight: root.drawn.segment
            model: root.panes.map(pane => ({ icon: pane.icon }))
            colors: root.panes.map(root.ink)
            iconOpacity: root.iconOpacity
            tips: root.panes.map(pane => pane.tip)
            currentIndex: root.panes.findIndex(pane => pane.name === root.shows)
            iconSize: root.drawn.icon
            minButtonWidth: root.drawn.segment
            spacing: root.drawn.segment_gap
            onTapped: index => root.switched(root.panes[index].name)
        }
        Label {    // as wide as the name; in a narrower band the name is cut in the middle and tipped whole
            Layout.fillWidth: true
            Layout.maximumWidth: Math.ceil(implicitWidth)
            text: root.name
            textFormat: Text.PlainText    // a name on disk, not markup
            elide: Text.ElideMiddle
            font.bold: true
            color: Theme.fg
            opacity: root.textOpacity

            AmazeToolTip {
                text: root.name
                hovered: parent.truncated && over.hovered
            }
            HoverHandler {
                id: over
            }
        }
        Label {
            Layout.fillWidth: true    // takes the free space
            Layout.minimumWidth: Math.ceil(implicitWidth)    // never cut: the name gives way
            text: root.type
            textFormat: Text.PlainText
            color: Theme.secondarySurfaceFg
            opacity: root.textOpacity
        }
    }
}
