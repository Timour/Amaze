// The one menu row: Houdini's MenuItem with its height while its menu is closed too.
import QtQuick
import houdini.pluto
import houdini.ui

MenuItem {
    id: row
    // Houdini's row is 0 high until its menu shows ▸r/qml-menu-placed-before-layout
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             contentItem.implicitHeight + topPadding + bottomPadding,
                             implicitIndicatorHeight + topPadding + bottomPadding)
    symbolColor: enabled ? textColor : Theme.dimFg

    property var art: null    // a ui/ file drawn at its own box: {file, width, height, gap}, from menus.row_art

    contentItem: Item {    // laid out as pluto's SymbolLabel; text and art take one colour
        readonly property real slot: 16    // SymbolLabel's symbolSize: a submenu's row has a 0 x 0 icon
        readonly property bool hasImage: row.symbol !== "" || !!row.art
        readonly property real textX: row.textPadding + (hasImage ? slot + row.spacing : 0)
        implicitWidth: textX + words.implicitWidth + (row.subMenu && row.arrow ? row.arrow.width + row.spacing : 0)
        implicitHeight: Math.max(hasImage ? slot : 0, words.implicitHeight)

        PhosphorIcon {    // a greyed row's glyph keeps the text's colour under the pointer
            visible: row.symbol !== ""
            x: row.textPadding
            anchors.verticalCenter: parent.verticalCenter
            pixelSize: parent.slot
            symbol: row.symbol
            color: row.enabled && (row.down || row.hovered) ? Theme.highlightFg : row.symbolColor
        }
        AmazeIcon {    // C01b: right edge `gap` before the text
            objectName: "art"
            visible: !!row.art && row.symbol === ""
            file: row.art ? row.art.file : ""
            width: row.art ? row.art.width : 0
            height: row.art ? row.art.height : 0
            x: parent.textX - (row.art ? row.art.gap : 0) - width
            anchors.verticalCenter: parent.verticalCenter
            color: row.effectiveTextColor
        }
        Text {
            id: words
            objectName: "words"
            x: parent.textX
            anchors.verticalCenter: parent.verticalCenter
            text: row.text
            font: row.font
            color: row.effectiveTextColor
        }
    }
}
