// The grid of tiles: Qt's GridView in Houdini's ScrollView, over a section's rows and selection.
import QtQuick
import houdini.pluto
import houdini.ui

ScrollArea {
    id: root

    property alias model: view.model
    property var selectionModel: null    // the section's own, which Qt's selection rules move
    property real tileSize: 128    // the slider's size: the picture is this plus T01's width extra, less its pad
    property var drawn: ({})    // `drawn_tile`
    property var badges: []    // `badge_rows`
    property var placed: ({})    // {a row's `tileMarks`: those marks placed}, asked for as each is first met
    property int dropRow: -1    // the tile a dragged tile would drop on, lit as the selected tiles are
    property Item iconsTile: null    // the tile item whose favourite icons are open; a sort closes them
    property string iconsBadge: ""    // the button they were opened from
    readonly property bool hotkeysFirst: true    // Amaze's hotkeys before this ScrollView's own arrow scrolling
    readonly property real rowsTop: 0    // the tiles begin at the top, as the list's rows below its headings
    signal tileClicked(int row, int modifiers)    // the user's click; row -1 is the grid's empty space
    signal tileDoubleClicked(int row)
    signal tileKeyed(int row, int modifiers)    // the user's move by an Amaze hotkey landed on `row`
    signal badgeClicked(int row, string name)
    signal tileDragged(int row, int modifiers)    // a press on tile `row` moved past the drag distance
    signal iconsOpened(int row)
    signal iconPicked(int row, string name, string icon)

    function rowAt(x, y) {    // the tile at (x, y) in the grid, -1 for its empty space
        const at = root.mapToItem(view.contentItem, x, y)
        return view.indexAt(at.x, at.y)
    }
    function onIcons(x, y) {    // (x, y) in the grid is on the open favourite icons
        return root.iconsTile !== null && root.iconsTile.onIcons(root.mapToItem(root.iconsTile, x, y))
    }
    function openIconsAt(x, y) {    // the favourite icons of the tile button at (x, y) that offers them
        const tile = view.itemAtIndex(root.rowAt(x, y))
        const badge = tile ? tile.iconsBadgeAt(root.mapToItem(tile, x, y)) : ""
        if (badge === "")
            return false
        root.iconsBadge = badge
        root.iconsTile = tile
        root.iconsOpened(tile.index)
        return true
    }
    function closeIconsOff(at) {    // a press at `at` in the grid: off the open icons, it closes them
        if (root.iconsTile !== null && !root.onIcons(at.x, at.y))
            root.iconsTile = null
    }

    Keys.onEscapePressed: event => {
        event.accepted = root.iconsTile !== null    // otherwise the key goes on as before
        root.iconsTile = null
    }
    function step(name, extend) {    // an Amaze hotkey's move, by Qt's own grid moves and a page of tiles
        keys.step(name, extend, view.count, Math.max(1, Math.floor(view.height / view.cellHeight))
                  * Math.max(1, Math.floor(view.width / view.cellWidth)), view.moved)
    }
    function toTop() {    // the first row in view
        view.positionViewAtBeginning()
    }
    function reveal() {    // the current tile in view and the keys here, as after a move by key
        const row = keys.current()
        if (row >= 0)
            view.positionViewAtIndex(row, GridView.Contain)
        view.forceActiveFocus()
    }
    function placedMarks(key) {    // the marks of a row's `tileMarks`, placed by `SharedState.placedMarks`
        if (!(key in root.placed))
            root.placed[key] = SharedState.placedMarks(key)
        return root.placed[key]
    }

    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    background: Rectangle {
        color: root.drawn.back
    }

    GridView {
        id: view

        property int selectionChanges: 0    // counted, sorts too, so every tile reads its selected state again
        // each line in whole px, as QFontMetrics measures a line
        readonly property int nameHeight: Math.round(nameFont.ascent) + Math.round(nameFont.descent)
        readonly property int subtitleHeight: Math.round(subtitleFont.ascent) + Math.round(subtitleFont.descent)

        clip: true
        interactive: false    // no drag scrolling, as Houdini's Context Options list
        cacheBuffer: 0    // tiles, and their pictures, only while on screen
        keyNavigationEnabled: false    // keys are Amaze's hotkeys, landing through `step`
        cellWidth: root.tileSize + root.drawn.width_extra
        cellHeight: root.drawn.pad + cellWidth - 2 * root.drawn.pad + root.drawn.img_text_gap
                    + nameHeight + root.drawn.line_gap + subtitleHeight + root.drawn.bottom_pad

        function moved(name, from) {    // Qt's own grid move from tile `from`, -1 for one it does not take
            view.currentIndex = from
            switch (name) {
            case "left": view.moveCurrentIndexLeft(); break
            case "right": view.moveCurrentIndexRight(); break
            case "up": view.moveCurrentIndexUp(); break
            case "down": view.moveCurrentIndexDown(); break
            default: return -1
            }
            return view.currentIndex
        }

        RowKeys {
            id: keys
            selectionModel: root.selectionModel
            onChose: (row, modifiers) => {
                root.tileKeyed(row, modifiers)
                view.positionViewAtIndex(row, GridView.Contain)
            }
        }
        WheelScroll {    // always: Qt's own wheel is off with its drag scrolling
            view: view
        }

        Connections {
            target: root.selectionModel
            function onSelectionChanged() {
                view.selectionChanges++
            }
        }
        Connections {    // the rows sorted: Qt keeps each tile item in its place and gives it another row
            target: view.model
            function onLayoutChanged() {
                view.selectionChanges++    // the selected rows are at other places
                root.iconsTile = null
            }
        }
        FontMetrics {    // the two lines as `Tile`'s AmazeText draws them, the name bold
            id: nameFont
            font.family: AmazeFont.interfaceFamily
            font.pixelSize: Typography.medium
            font.bold: true
        }
        FontMetrics {
            id: subtitleFont
            font.family: AmazeFont.interfaceFamily
            font.pixelSize: Typography.medium
        }
        Item {    // the grid's empty space under and beside the tiles: a click there clears, as in Qt's views
            parent: view.contentItem    // among the tiles, so the grid's flick takes its clicks as theirs
            z: -1
            width: view.width
            height: Math.max(view.height, view.contentHeight)
            Click {
                onTapped: view.clickedOn(-1, point.modifiers)
            }
        }

        // a tap handler gives no focus (Qt gives it only to an item taking the press itself): so here
        function clickedOn(row, modifiers) {
            view.forceActiveFocus(Qt.MouseFocusReason)
            root.tileClicked(row, modifiers)
        }

        delegate: Tile {
            id: tile
            width: view.cellWidth
            height: view.cellHeight
            drawn: root.drawn
            badges: root.badges
            lineMarks: root.placedMarks(tile.model.tileMarks || "")
            nameHeight: view.nameHeight
            subtitleHeight: view.subtitleHeight
            selected: index === root.dropRow || view.selectionChanges >= 0 && root.selectionModel !== null
                      && root.selectionModel.isSelected(view.model.index(index, 0))
            onClicked: modifiers => view.clickedOn(index, modifiers)
            onDoubleClicked: root.tileDoubleClicked(index)
            onDragged: modifiers => root.tileDragged(index, modifiers)
            onBadgeClicked: name => {
                view.forceActiveFocus(Qt.MouseFocusReason)
                root.badgeClicked(index, name)
            }
            iconsOpen: root.iconsTile === tile ? root.iconsBadge : ""
            onIconPicked: icon => root.iconPicked(index, root.iconsBadge, icon)
            onIconsClosed: root.iconsTile = null
        }
    }
}
