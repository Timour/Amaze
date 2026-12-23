// Houdini's menu on Qt's Menu: its window, its drawing and the area that takes clicks are one size ▸r/menu-scale2-live
import QtQuick
import QtQuick.Templates as T
import houdini.pluto
import houdini.ui

T.Menu {
    id: root

    readonly property real uiScale: SharedState?.uiScale || 1.0    // as Houdini's Menu reads it
    readonly property real rowsWidth: {    // the widest row, in window px
        let w = 0
        for (let i = 0; i < root.count; ++i)
            w = Math.max(root.itemAt(i).implicitWidth, w)
        return w
    }
    // in window px: 200 x 20 design px is Houdini's least menu, with 1 px of frame round the rows; Qt's own
    // close policy, Escape or a press outside ▸r/qt-menu-guidance
    implicitWidth: Math.max(200 * uiScale, rowsWidth) + leftPadding + rightPadding
    implicitHeight: Math.max(20 * uiScale, list.contentHeight) + topPadding + bottomPadding
    padding: 1
    margins: 0
    overlap: 3
    popupType: T.Popup.Window    // its own window, as Houdini's (Platforms.comboBoxType)
    font.family: AmazeFont.interfaceFamily    // a pop-up takes no font from the item it is in

    delegate: MenuRow {}

    // the list itself, as Qt's styles have it: Qt's press, drag and release onto a row looks for it here.
    // At scale 1: Qt places a submenu against its row in the row's own units ▸r/menu-own-frame
    contentItem: ListView {
        id: list
        implicitHeight: contentHeight
        model: root.contentModel
        currentIndex: root.currentIndex
        interactive: contentHeight > height    // as Houdini's Menu: a menu cut to its window scrolls its rows
        clip: true
        ScrollIndicator.vertical: ScrollIndicator {}
    }

    background: MenuSurface {
        uiScale: root.uiScale
    }

    onAboutToHide: {    // its open submenus close with it: Qt closes only its current row's (fault 10)
        for (let i = 0; i < root.count; ++i) {
            const sub = root.itemAt(i).subMenu
            if (sub && sub.visible)
                sub.close()
        }
    }

    onCountChanged: {    // a row as wide as the list
        for (let i = 0; i < root.contentModel.count; ++i)
            root.contentModel.get(i).width = Qt.binding(() => list.width)
    }
}
