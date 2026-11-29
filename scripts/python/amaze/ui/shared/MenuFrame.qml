// Houdini's menu on Qt's Menu, scaled once: its window, its drawing and the area that takes clicks are one size ▸r/menu-scale2-live
import QtQuick
import QtQuick.Templates as T
import houdini.pluto
import houdini.ui

T.Menu {
    id: root

    readonly property real uiScale: SharedState?.uiScale || 1.0    // as Houdini's Menu reads it
    readonly property real rowsWidth: {    // the widest row in design px, as Houdini's Menu measures it
        let w = 0
        for (let i = 0; i < root.count; ++i)
            w = Math.max(root.itemAt(i).implicitWidth, w)
        return w
    }
    property bool closesOnRelease: true    // a release off the menu closes it: a held right-click let go

    // in window px: 200 x 20 is Houdini's least menu; 1 px of frame round the rows, so the corner Qt
    // opens at the pointer is frame and a click's own release there picks no row
    implicitWidth: Math.max(200, rowsWidth) * uiScale + leftPadding + rightPadding
    implicitHeight: Math.max(20, list.contentHeight) * uiScale + topPadding + bottomPadding
    padding: 1
    margins: 0
    overlap: 3
    popupType: T.Popup.Window    // its own window, as Houdini's (Platforms.comboBoxType)
    closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutside
                 | (closesOnRelease ? T.Popup.CloseOnReleaseOutside : 0)

    delegate: MenuItem {}

    // the list itself, as Qt's styles have it: Qt's press, drag and release onto a row looks for it here
    contentItem: ListView {
        id: list
        transformOrigin: Item.TopLeft
        scale: root.uiScale    // Qt sizes it to the window; its rows are laid out in design px
        implicitHeight: contentHeight
        model: root.contentModel
        currentIndex: root.currentIndex
        interactive: false    // as tall as its rows
    }

    background: MenuSurface {
        uiScale: root.uiScale
    }

    onCountChanged: {    // as Houdini's Menu: a row as wide as the list in design px, so Qt leaves its width
        for (let i = 0; i < root.contentModel.count; ++i)
            root.contentModel.get(i).width = Qt.binding(() => list.width / root.uiScale)
    }
}
