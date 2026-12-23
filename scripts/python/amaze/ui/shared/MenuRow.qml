// The one menu row: Houdini's MenuItem with its box in window px, drawn at the UI scale inside it.
import QtQuick
import houdini.pluto
import houdini.ui

MenuItem {
    id: row

    property real uiScale: SharedState?.uiScale || 1.0    // 1 for a row inside a list that is scaled itself
    property var art: null    // a ui/ file drawn at its own box: {file, width, height}, from menus.row_art

    font.family: AmazeFont.interfaceFamily    // over the family Houdini's MenuItem names itself
    leftPadding: 4 * uiScale    // Houdini's paddings, in window px
    rightPadding: 4 * uiScale
    topPadding: 2 * uiScale
    bottomPadding: 2 * uiScale
    // Houdini's row is 0 high until its menu shows ▸r/qml-menu-placed-before-layout
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             contentItem.implicitHeight + topPadding + bottomPadding,
                             implicitIndicatorHeight * uiScale + topPadding + bottomPadding)
    symbolColor: enabled ? textColor : Theme.dimFg

    Binding {    // the check mark, from the row's left edge
        target: row.indicator
        property: "scale"
        value: row.uiScale
    }
    Binding {
        target: row.indicator
        property: "transformOrigin"
        value: Item.Left
    }
    Binding {    // a submenu's arrow, from the row's right edge
        target: row.arrow
        property: "scale"
        value: row.uiScale
    }
    Binding {
        target: row.arrow
        property: "transformOrigin"
        value: Item.Right
    }

    contentItem: Item {    // Qt sizes it in window px
        implicitWidth: label.implicitWidth * row.uiScale
        implicitHeight: label.implicitHeight * row.uiScale

        Item {    // laid out as pluto's SymbolLabel, in design px; text and art take one colour
            id: label

            readonly property real slot: 16    // SymbolLabel's symbolSize: a submenu's row has a 0 x 0 icon
            readonly property bool hasImage: row.symbol !== "" || !!row.art
            readonly property real textX: row.textPadding + (hasImage ? slot + row.spacing : 0)
            implicitWidth: textX + words.implicitWidth + (row.subMenu && row.arrow ? row.arrow.width + row.spacing : 0)
            implicitHeight: Math.max(hasImage ? slot : 0, words.implicitHeight)
            width: parent.width / row.uiScale
            height: parent.height / row.uiScale
            scale: row.uiScale
            transformOrigin: Item.TopLeft

            PhosphorIcon {    // a greyed row's glyph keeps the text's colour under the pointer
                visible: row.symbol !== ""
                x: row.textPadding
                anchors.verticalCenter: parent.verticalCenter
                pixelSize: parent.slot
                symbol: row.symbol
                color: row.enabled && (row.down || row.hovered) ? Theme.highlightFg : row.symbolColor
            }
            AmazeIcon {    // C13: centred in the slot a glyph takes, on a whole pixel
                objectName: "art"
                visible: !!row.art && row.symbol === ""
                file: row.art ? row.art.file : ""
                width: row.art ? row.art.width : 0
                height: row.art ? row.art.height : 0
                x: row.textPadding + Math.floor((parent.slot - width) / 2)
                anchors.verticalCenter: parent.verticalCenter
                color: row.effectiveTextColor
            }
            AmazeText {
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

    background: Item {    // Houdini's row highlight
        implicitWidth: 140 * row.uiScale
        implicitHeight: 25 * row.uiScale

        Rectangle {
            width: parent.width / row.uiScale
            height: parent.height / row.uiScale
            scale: row.uiScale
            transformOrigin: Item.TopLeft
            radius: 4
            color: row.effectiveBackgroundColor
            border.color: Theme.highlightSurfaceFg
            border.width: row.down || row.hovered ? 1 : 0
        }
    }
}
