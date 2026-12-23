// The one drop-down menu: Qt's ComboBox drawn as Houdini's, its list scrolling beside a bar.
import QtQuick
import QtQuick.Templates as T
import houdini.pluto
import houdini.ui

T.ComboBox {
    id: root

    property string enabledRole: ""    // the role that greys a row where it is false; "" for no such role
    readonly property color textColor: !root.enabled ? Theme.dimFg : root.down ? Theme.pressedFg
                                       : root.hovered ? Theme.buttonFg : Theme.fg
    readonly property Item menuRow: MenuRow {    // never drawn: a row's height
        uiScale: 1.0
        text: " "
    }

    signal entered()    // Return or Enter while the list is closed, as Houdini's text field names it

    function returned(event) {    // Qt's ComboBox takes the key and drops it while its list is closed
        if (list.visible)
            event.accepted = false    // Qt picks the highlighted row
        else
            root.entered()
    }

    Keys.onReturnPressed: event => root.returned(event)
    Keys.onEnterPressed: event => root.returned(event)
    implicitWidth: implicitBackgroundWidth
    implicitHeight: implicitBackgroundHeight
    leftPadding: 4 + indicator.width
    rightPadding: 4
    font.pixelSize: Typography.medium

    delegate: MenuRow {    // a click on a greyed row picks nothing
        required property var model
        required property int index

        uiScale: 1.0    // the list below is scaled as a whole
        width: ListView.view.width
        text: model[root.textRole]
        enabled: root.enabledRole === "" || !!model[root.enabledRole]
        font.weight: root.currentIndex === index ? Font.DemiBold : Font.Normal
        highlighted: root.highlightedIndex === index
        hoverEnabled: root.hoverEnabled
    }

    indicator: Item {
        implicitWidth: 18
        height: root.height

        Rectangle {
            anchors.fill: parent
            visible: root.enabled && !root.hovered && !root.down
            color: Theme.button
            topLeftRadius: 4
            bottomLeftRadius: 4
            opacity: 0.99    // as Houdini's: Qt 6.8 draws single corner radii wrong at 1
        }
        PhosphorIcon {
            anchors.fill: parent
            color: Qt.alpha(root.textColor, root.enabled ? 1.0 : 0.3)
            symbol: PhosphorGlyphs.caret_up_down
            pixelSize: 12
        }
    }

    contentItem: T.TextField {    // the picked row's text; Amaze's drop-downs take no typing
        color: root.textColor
        text: root.displayText
        enabled: false
        readOnly: true
        verticalAlignment: Text.AlignVCenter
    }

    background: Rectangle {
        implicitWidth: 60
        implicitHeight: 22
        radius: 4
        color: root.down ? Theme.pressed : !root.enabled ? Qt.alpha(Theme.button, 0.15)
               : root.hovered ? Theme.button : Theme.fieldButton
    }

    // the list in its own window, scaled once as the menus are: its window, its drawing and the area
    // that takes clicks are one size ▸r/menu-scale2-live
    popup: T.Popup {
        id: list

        readonly property real uiScale: SharedState?.uiScale || 1.0    // as Houdini's Popup reads it
        readonly property real row: root.menuRow.implicitHeight * list.uiScale

        y: root.height
        popupType: Platforms.comboBoxType
        font.family: AmazeFont.interfaceFamily    // a pop-up takes no font from the item it is in
        implicitWidth: root.width * list.uiScale
        // no taller than its screen's usable height ▸r/qml-combobox-menu-and-the-screen
        implicitHeight: Math.min(root.count, Math.floor((root.Window.window?.screenRoom ?? 0) / list.row)) * list.row
        margins: 0
        padding: 0

        contentItem: Item {
            Item {    // the rows and their bar in design px, drawn at the UI scale
                width: list.width / list.uiScale
                height: list.height / list.uiScale
                scale: list.uiScale
                transformOrigin: Item.TopLeft

                ListView {
                    id: rows

                    width: parent.width - (bar.visible ? bar.width : 0)    // rows end at the bar
                    height: parent.height
                    clip: true
                    interactive: false    // no drag scrolling, as Houdini's lists
                    model: list.visible ? root.delegateModel : null    // rows exist while the list is open
                    currentIndex: root.highlightedIndex
                    highlightMoveDuration: 0
                    ScrollBar.vertical: ScrollBar {
                        id: bar

                        parent: rows.parent    // beside the rows
                        x: rows.width
                        height: rows.height
                        visible: size < 1.0    // as `ScrollArea` shows its bars, for a bar with no ScrollView
                    }
                    WheelScroll {
                        view: rows
                    }
                }
            }
        }
        background: MenuSurface {    // as Houdini's ComboBox draws its list
            uiScale: list.uiScale
        }
    }

    Timer {    // as Houdini's ComboBox: the press on the menu that closed its list does not open it again
        id: closing

        interval: 25
        onTriggered: guard.enabled = false
    }
    MouseArea {
        id: guard

        anchors.fill: parent
        enabled: false
        onPressed: event => event.accepted = true
    }
    Connections {
        target: root.popup

        function onVisibleChanged() {
            if (!root.popup.visible) {
                guard.enabled = true
                closing.restart()
            }
        }
    }
}
