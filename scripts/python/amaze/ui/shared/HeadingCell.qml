// A list's heading, drawn as pluto's HeadingCellDelegate, which gives no way to its font.
import QtQuick
import houdini.ui

Item {
    id: root

    property string text: ""
    property bool isSortColumn: false
    property bool reversed: false
    property real cellPadding: 2

    implicitWidth: label.implicitWidth + cellPadding * 2
    implicitHeight: label.implicitHeight + cellPadding
    clip: true

    Rectangle {
        anchors.fill: parent
        color: root.isSortColumn ? Theme.primarySurface : Theme.bg
    }
    AmazeText {
        id: label
        text: root.text
        elide: Text.ElideRight
        leftPadding: root.cellPadding * 2
        topPadding: root.cellPadding
        rightPadding: root.cellPadding * 2
        bottomPadding: root.cellPadding
        font.bold: root.isSortColumn
        color: root.isSortColumn ? Theme.primarySurfaceFg : Theme.label
        height: parent.height
        horizontalAlignment: Text.AlignLeft
        verticalAlignment: Text.AlignVCenter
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
}
