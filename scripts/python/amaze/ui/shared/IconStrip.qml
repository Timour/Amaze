// Houdini's strip of icon buttons, the shown one checked: the toolbar's list and grid, the right pane's switch.
import QtQuick
import houdini.pluto
import houdini.ui

ButtonStrip {
    id: strip

    property var colors: []    // each icon's colour; none keeps the art's own
    property real iconOpacity: 1
    property var tips: []    // each button's tip

    passive: true    // checked from the shown state, never by the press itself
    horizontalPadding: (minButtonWidth - iconSize) / 2
    contentDelegate: Item {
        AmazeIcon {
            anchors.centerIn: parent
            file: iconName    // handed on by the strip's Loader, as its own delegate reads it
            width: strip.iconSize
            height: width
            color: strip.colors[index] ?? "transparent"
            opacity: strip.iconOpacity
        }
        HoverHandler {
            id: hover
        }
        ToolTip.text: strip.tips[index] ?? ""
        ToolTip.visible: SharedState.tipsShown && hover.hovered && ToolTip.text !== ""
        ToolTip.delay: Config.toolTipDelay
    }
}
