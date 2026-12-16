// A table's heading, drawn as Houdini's HeadingCellDelegate; its tap leaves the press to Qt's resize.
import QtQuick
import houdini.pluto
import houdini.ui

Item {
    id: root

    property string text: ""
    property bool isSortColumn: false    // the list is sorted by this column
    property bool reversed: false
    property real cellPadding: 2    // above and below the text; twice this at its sides
    signal tapped()

    implicitWidth: label.implicitWidth + root.cellPadding * 2
    implicitHeight: label.implicitHeight + root.cellPadding
    clip: true

    Rectangle {
        anchors.fill: parent
        color: root.isSortColumn ? Theme.primarySurface : Theme.bg
    }
    Text {
        id: label
        height: parent.height
        leftPadding: root.cellPadding * 2
        rightPadding: root.cellPadding * 2
        topPadding: root.cellPadding
        bottomPadding: root.cellPadding
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        font.bold: root.isSortColumn
        color: root.isSortColumn ? Theme.primarySurfaceFg : Theme.label
        text: root.text
    }
    PhosphorIcon {
        visible: root.isSortColumn
        anchors.verticalCenter: parent.verticalCenter
        anchors.right: parent.right
        anchors.rightMargin: 4
        width: 12
        height: parent.height
        pixelSize: 12
        symbol: root.reversed ? PhosphorGlyphs.caret_up : PhosphorGlyphs.caret_down
        variant: "bold"
    }
    TapHandler {    // Qt's default policy takes no press for itself, as the geometry sheet's heading
        onTapped: root.tapped()
    }
}
