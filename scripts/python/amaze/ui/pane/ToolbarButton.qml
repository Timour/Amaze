// Houdini's ToolButton with Amaze's art, its tip and its dimming, and B01c's chip while on or open.
import QtQuick
import houdini.pluto
import houdini.ui
import "../shared"

ToolButton {
    id: button

    property var drawn: SharedState.toolbar    // `amazetheme.drawn_toolbar`: B01's buttons and art
    property string art: ""
    property string node: ""    // its name in B01, which gives the art's size and place
    property real artSize: button.drawn.icons[button.node] ?? 0
    property real artHeight: button.drawn.icon_heights[button.node] ?? artSize    // art that is not square
    property var artAt: button.drawn.icon_at[button.node]    // the art's place in the button, or centred
    property color artColor: "transparent"
    property real artTurn: 0    // degrees the art is turned in its place
    property string tip: ""
    property var plate: null    // a button over a picture, QML V01B's: {rest, hover}, each [fill, border]
    property string opens: ""    // the menu a press opens below it, by the name its owner gives it
    property QtObject menu: null    // the pane's menu once it has opened one; open below this button while `under` is it
    readonly property bool menuOpen: menu !== null && menu.visible && menu.under === button
    property bool on: checked || menuOpen    // B01c's on state: a toggle on, a menu or window open
    // a menu's window takes its button's release: a menu button stays held ▸r/qml-menu-press
    readonly property bool held: down && opens === ""

    signal menuAsked(string name)    // a press on a menu button: its owner opens the menu

    flat: true
    padding: 0    // the art sits where B01 draws it inside the button, not inside Houdini's padding
    implicitWidth: button.drawn.button
    implicitHeight: button.drawn.button
    opacity: enabled ? 1.0 : Theme.disabledAlpha
    layer.enabled: !enabled    // dimmed as one picture, or the chip would show through the art
    onPressed: if (button.opens !== "") button.menuAsked(button.opens)

    AmazeToolTip {
        text: button.tip
        hovered: button.hovered
        busy: button.menuOpen    // the menu opens below the button, where the tip does
    }

    background: Item {
        Rectangle {    // B01c's chip: a grey middle, the border and ring pluto's ButtonBackground gives checked
            objectName: "chip"
            readonly property color checked: Theme.checkedSurface
            anchors.fill: parent
            visible: button.on || button.held
            radius: 4
            color: Theme.surfaceHighest
            border.color: Qt.tint(checked, Qt.alpha(Theme.buttonFg, 0.5))    // ButtonBackground's default ink
            border.width: 1
            Rectangle {
                objectName: "ring"
                anchors.fill: parent
                anchors.margins: 1
                radius: 3
                color: "transparent"
                border.color: {    // ButtonBackground's ring: 0.1 further from the middle of lightness
                    const light = parent.checked.hslLightness
                    return Qt.hsla(parent.checked.hslHue, parent.checked.hslSaturation,
                                   Math.max(0, Math.min(1, light + (light < 0.5 ? -0.1 : 0.1))))
                }
                border.width: 1.5
            }
        }
        Rectangle {    // a plate's own look at rest
            anchors.fill: parent
            visible: button.plate !== null && !(button.hovered && button.enabled) && !button.on && !button.held
            radius: 4
            color: button.plate ? button.plate.rest[0] : "transparent"
            border.color: button.plate ? button.plate.rest[1] : "transparent"
            border.width: 1
        }
        Rectangle {    // the hover: a plate's own, else Houdini's tool button's (pluto parts.drawButtonPanel)
            anchors.fill: parent
            visible: button.hovered && button.enabled && !button.on && !button.held
            radius: 4
            color: button.plate ? button.plate.hover[0] : Qt.rgba(1, 1, 1, 0.1)    // white at 10%
            border.color: button.plate ? button.plate.hover[1] : Qt.rgba(1, 1, 1, 0.145)    // #4c4c4c at 1x
            border.width: 1
        }
    }
    contentItem: Item {
        AmazeIcon {
            file: button.art
            width: button.artSize
            height: button.artHeight
            x: button.artAt ? button.artAt.x : Math.floor((parent.width - width) / 2)
            y: button.artAt ? button.artAt.y : Math.floor((parent.height - height) / 2)
            rotation: button.artTurn
            color: button.artColor
        }
    }
}
