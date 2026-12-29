// The Amaze pane: toolbar, section tabs, progress line, the sidebar and the grid's area.
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import houdini.pluto
import houdini.ui
import "../shared"

PaneRoot {
    id: root

    // every menu of the pane, below `under` or at screen point `at`; `rows` gives its rows once a menu still
    // open has closed, so the engine holds one menu at a time. The menu, null when none opened
    function openMenu(rows, under, at) {
        const shown = under ? buttonMenu : menu
        return (under ? buttonMenu.showUnder(rows, under) : menu.showAt(rows, at)) ? shown : null
    }
    function onSidebar(x, y) {    // (x, y) in the pane's widget as a point in the sidebar, null off it
        if (!sidebarArea.visible)
            return null
        const side = root.mapToItem(sidebar, x, y)
        return side.x >= 0 && side.y >= 0 && side.x <= sidebar.width && side.y <= sidebar.height ? side : null
    }
    function sidebarIndexAt(x, y) {    // the sidebar row at (x, y) in the pane's widget, invalid off it
        const side = root.onSidebar(x, y)
        return side ? sidebar.indexAt(side.x, side.y) : sidebar.index(-1, 0)
    }
    function sidebarGapAt(x, y) {    // the sidebar's gap at (x, y) in the pane's widget, null off it
        const side = root.onSidebar(x, y)
        return side ? sidebar.gapAt(side.x, side.y) : null
    }
    function showSidebarGap(row) {    // the gap a dragged sidebar row would go into; -1 for none
        sidebar.gapRow = row
    }
    function showSidebarDrop(index) {    // the row a dragged tile would drop on; an invalid index for none
        sidebar.dropRow = index.valid ? sidebar.rowAtIndex(index) : -1
    }
    function onTiles(x, y) {    // the grid or list shown, when (x, y) in the pane's widget is on its rows; else null
        const shown = grid.active ? grid : list
        const view = shown.item
        if (!view || !shown.visible)
            return null
        const at = root.mapToItem(view, x, y)
        return at.x >= 0 && at.y >= view.rowsTop && at.x <= view.width && at.y <= view.height ? view : null
    }
    function onSidebarOrTiles(x, y) {    // whether (x, y) in the pane's widget is on the sidebar or the tiles
        return root.onSidebar(x, y) !== null || root.onTiles(x, y) !== null
    }
    function tileRowAt(x, y) {    // the tile or list row at (x, y) in the pane's widget, -1 off them
        const view = root.onTiles(x, y)
        const at = view ? root.mapToItem(view, x, y) : null
        return view ? view.rowAt(at.x, at.y) : -1
    }
    function showTileDrop(row) {    // the tile or list row a dragged tile would drop on; -1 for none
        const view = (grid.active ? grid : list).item
        if (view)
            view.dropRow = row
    }
    function showDragOutline(x, y, many) {    // the outline centred on (x, y) in the pane's widget, as drawn
        const shown = root.onSidebarOrTiles(x, y)
        dragOutline.many = many
        if (shown) {
            const at = root.mapToItem(dragOutline.parent, x, y)
            dragOutline.x = at.x - dragOutline.width / 2
            dragOutline.y = at.y - dragOutline.height / 2
        }
        dragOutline.visible = shown
    }
    function menuAt(x, y) {    // Qt's context menu request at (x, y), from the pane's widget: the row under it
        const side = root.onSidebar(x, y)
        if (side) {
            sidebar.forceActiveFocus(Qt.MouseFocusReason)
            const index = sidebar.indexAt(side.x, side.y)
            root.openMenu(() => SharedState.sidebarMenu(index), null, root.mapToGlobal(x, y))
            return
        }
        const view = root.onTiles(x, y)
        if (!view)
            return    // outside the grid's area
        view.forceActiveFocus(Qt.MouseFocusReason)
        const at = root.mapToItem(view, x, y)
        if (view === grid.item && (view.onIcons(at.x, at.y) || view.openIconsAt(at.x, at.y)))
            return
        const row = root.tileRowAt(x, y)
        root.openMenu(() => SharedState.tileMenu(row), null, root.mapToGlobal(x, y))
    }
    function pressedAt(x, y) {    // every press in the pane, from its widget, before the QML has it
        if (grid.item)
            grid.item.closeIconsOff(root.mapToItem(grid.item, x, y))
    }
    Connections {    // a menu the engine opens itself, at a screen point; one that cannot open is closed at once
        target: SharedState
        function onMenuOffered(at) {
            if (!root.openMenu(() => SharedState.offeredMenu(), null, at))
                SharedState.menuClosed()
        }
    }
    AmazeMenu {    // a menu at a point, in its own window
        id: menu
        onPicked: key => SharedState.pickMenu(key)
        onFinished: SharedState.menuClosed()
    }
    AmazeMenu {    // a button's menu, in the pane: a window menu closes at its button's press ▸engines/menu.md
        id: buttonMenu
        popupType: T.Popup.Item
        closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent    // the button's press is its own
        onPicked: key => SharedState.pickMenu(key)
        onFinished: SharedState.menuClosed()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Toolbar {
            Layout.fillWidth: true
            onMenuAsked: (rows, under) => under.menu = root.openMenu(rows, under)
        }

        Item {    // the strip: the tabs on its bottom row at S01's left edge; its work label and buttons at the right
            id: strip
            // where a button or the work text may start: nothing is drawn over a tab
            readonly property real tabsEnd: tabs.x + tabs.implicitWidth + SharedState.strip.tab_gap

            Layout.fillWidth: true
            Layout.preferredHeight: SharedState.strip.height

            SectionTabs {
                id: tabs
                x: SharedState.strip.left
                anchors.bottom: parent.bottom
                width: Math.min(implicitWidth, parent.width - x)
                tabs: SharedState.tabs
                currentIndex: SharedState.currentTab
                onTabChosen: index => SharedState.chooseTab(index)
            }
            Rectangle {    // the strip's bottom row, drawn over the tab bar
                anchors.bottom: parent.bottom
                width: parent.width
                height: SharedState.strip.line
                color: Theme.surfaceLowest
            }
            ToolbarButton {    // S04's Refresh, in a section that offers one; never over a tab
                id: refresh
                drawn: SharedState.strip.refresh
                node: drawn.node
                art: drawn.art
                tip: SharedState.tips.refresh
                anchors.right: parent.right
                anchors.rightMargin: drawn.right
                y: drawn.top
                visible: SharedState.refreshOffered && !SharedState.workStops && x >= strip.tabsEnd
                onClicked: SharedState.refreshSection()
            }
            ToolbarButton {    // S03, S05: the strip's one button while the work shown can be stopped
                id: stop
                objectName: "btn_stop"
                drawn: SharedState.strip.stop
                node: drawn.node
                art: drawn.art
                tip: SharedState.tips.stop
                anchors.right: parent.right
                anchors.rightMargin: drawn.right
                y: drawn.top
                visible: SharedState.workStops && x >= strip.tabsEnd
                onClicked: SharedState.cancelWork()
            }
            ToolbarButton {    // S04's image button left of Refresh; S04B's checked chip and art while maximized
                id: maximize
                drawn: SharedState.strip.image
                node: drawn.node
                art: SharedState.imageViewOpen ? drawn.art_on : drawn.art
                tip: SharedState.imageViewOpen ? SharedState.tips.minimizeImage : SharedState.tips.maximizeImage
                checked: SharedState.imageViewOpen
                enabled: SharedState.imageViewReady || SharedState.imageViewOpen
                anchors.right: parent.right
                anchors.rightMargin: drawn.right
                y: drawn.top
                visible: SharedState.imageViewOffered && !SharedState.workStops && x >= strip.tabsEnd
                onClicked: SharedState.toggleImageView()
            }
            AmazeText {    // S03's work label: what the bar's work is, left of the strip's buttons
                objectName: "work"
                readonly property var drawn: SharedState.strip.work
                // the leftmost button shown; with none the text ends where QML S03C draws it
                readonly property Item beside: maximize.visible ? maximize : stop.visible ? stop
                                               : refresh.visible ? refresh : null
                anchors.right: beside ? beside.left : parent.right
                anchors.rightMargin: beside ? drawn.gap : drawn.alone
                y: drawn.top
                height: drawn.height
                verticalAlignment: Text.AlignVCenter
                color: drawn.color
                font.pixelSize: drawn.size
                text: SharedState.workText
                visible: SharedState.progressShown && x >= strip.tabsEnd
            }
        }

        SplitView {    // Houdini's split: the sidebar at its kept width, then the grid over its pane
            id: content
            splitColor: Theme.bg    // inside a pane, as Houdini's style draws it; paneDivider is between panes
            Layout.fillWidth: true
            Layout.fillHeight: true
            onResizingChanged: {
                if (!resizing)
                    SharedState.keepSidebarWidth(sidebarArea.width)
            }

            Rectangle {    // the list's own ground below its rows, as Houdini's lists have
                id: sidebarArea
                visible: SharedState.sidebarShown
                color: Theme.viewSurface
                SplitView.preferredWidth: SharedState.sidebarWidth
                SplitView.maximumWidth: SharedState.sidebar.width    // never wider than G01
                // Qt 6.8.3's tree leaves its own moves unaccepted (Qt fixed it later): they end here
                Keys.onPressed: event => event.accepted = sidebar.steps.includes(event.key)

                SidebarTree {
                    id: sidebar
                    anchors.fill: parent
                    model: SharedState.sidebarModel
                    selectionModel: SharedState.sidebarSelection
                    counts: SharedState.sidebarCounts
                    drawn: SharedState.sidebar
                    onStepped: SharedState.stepSidebar()
                    onRowDragged: index => SharedState.dragSidebarRow(index)

                    Connections {
                        target: SharedState
                        function onSidebarOpened(index) {
                            sidebar.open(index)
                        }
                        function onSidebarRowShown(index) {
                            sidebar.show(index)
                        }
                    }
                }
            }
            SplitView {    // the grid's area over Comments or Info, right of the sidebar
                id: stack
                orientation: Qt.Vertical
                splitColor: Theme.bg
                SplitView.fillWidth: true
                onResizingChanged: {
                    if (!resizing)
                        SharedState.keepSidePane(side.height)
                }

                Item {    // the grid's area: the grid, the list of the same rows, or one maximized image over them
                    id: gridArea
                    SplitView.fillHeight: true
                    SplitView.minimumHeight: SharedState.sidePaneLeast    // in a low window the pane under it gives way

                    Connections {    // a hotkey's move, and a pick that starts at the top, go to the one shown
                        target: SharedState
                        function onKeyStepped(name, extend) {
                            (grid.active ? grid : list).item?.step(name, extend)
                        }
                        function onGridToTop() {
                            (grid.active ? grid : list).item?.toTop()
                        }
                        function onTileRevealed() {
                            (grid.active ? grid : list).item?.reveal()
                        }
                        function onImageHomed() {
                            image.item?.home()
                        }
                        function onImageViewOpenChanged() {    // minimized: the image last shown is in view
                            if (!SharedState.imageViewOpen)
                                (grid.active ? grid : list).item?.reveal()
                        }
                    }
                    Loader {    // made only in grid mode, so a hidden grid holds no picture
                        id: grid
                        anchors.fill: parent
                        active: SharedState.viewMode !== "list"
                        visible: SharedState.emptyHeadline === "" && !SharedState.imageViewOpen    // an empty category is an empty grid
                        sourceComponent: TileGrid {
                            model: SharedState.gridModel
                            selectionModel: SharedState.gridSelection
                            tileSize: SharedState.tileSize
                            drawn: SharedState.tile
                            badges: SharedState.badges
                            onTileClicked: (row, modifiers) => SharedState.clickTile(row, modifiers)
                            onTileDoubleClicked: row => SharedState.doubleClickTile(row)
                            onTileKeyed: (row, modifiers) => SharedState.keyTile(row, modifiers)
                            onBadgeClicked: (row, name) => SharedState.clickBadge(row, name)
                            onIconsOpened: row => SharedState.badgeIconsOpened(row)
                            onIconPicked: (row, name, icon) => SharedState.pickBadgeIcon(row, name, icon)
                            onTileDragged: (row, modifiers) => SharedState.dragTile(row, modifiers)
                        }
                    }
                    Loader {
                        id: list
                        anchors.fill: parent
                        active: SharedState.viewMode === "list"
                        visible: SharedState.emptyHeadline === "" && !SharedState.imageViewOpen    // an empty category is an empty list
                        sourceComponent: RowsTable {
                            model: SharedState.gridModel    // first: a selection set before it is cleared by Qt
                            selectionModel: SharedState.gridSelection
                            columns: SharedState.listColumns
                            drawn: SharedState.table
                            sortColumn: SharedState.sortColumn
                            descending: SharedState.sortDescending
                            ink: colour => SharedState.listInk(colour)
                            onRowClicked: (row, modifiers) => SharedState.clickTile(row, modifiers)
                            onRowDoubleClicked: row => SharedState.doubleClickTile(row)
                            onRowKeyed: (row, modifiers) => SharedState.keyTile(row, modifiers)
                            onHeadingClicked: column => SharedState.sortList(column)
                            onRowDragged: (row, modifiers) => SharedState.dragTile(row, modifiers)
                        }
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        width: Math.min(drawn.width, parent.width - 2 * drawn.side)    // E06's block, less in a narrow pane
                    }
                    Loader {    // made only while an image is maximized, so a closed view holds no picture
                        id: image
                        anchors.fill: parent
                        active: SharedState.imageViewOpen
                        sourceComponent: ImageView {
                            source: SharedState.imagePicture
                            turn: SharedState.imageTurn
                            histogram: SharedState.imageHistogram
                            histogramShown: SharedState.histogramShown
                            ground: SharedState.tile.back    // the grid's own ground
                            Component.onCompleted: forceActiveFocus()    // Amaze's hotkeys act on the image
                        }
                    }
                }
                Item {    // Comments or Info at the kept height, or snapped to the header bar, which shows Info
                    id: side
                    readonly property real bar: SharedState.info.header

                    visible: SharedState.sidePaneShown
                    SplitView.preferredHeight: SharedState.sidePaneSnapped ? bar : SharedState.sidePaneHeight
                    SplitView.minimumHeight: SharedState.sidePaneSnapped ? bar : SharedState.sidePaneLeast
                    SplitView.maximumHeight: SharedState.sidePaneSnapped ? bar : Infinity

                    InfoPane {
                        anchors.fill: parent
                        visible: SharedState.infoShown
                    }
                    CommentsPane {
                        anchors.fill: parent
                        visible: SharedState.commentsShown
                        onMenuAsked: (rows, under) => under.menu = root.openMenu(rows, under)
                    }
                }
            }
        }
    }
    Item {    // over the divider under the grid: a split keeps its divider's press from every handler below it
        visible: side.visible
        x: content.x + stack.x
        y: content.y + gridArea.height
        width: stack.width
        height: side.y - gridArea.height

        PointHandler {    // it only follows the drag, which stays the split's
            acceptedButtons: Qt.LeftButton
            onPointChanged: {
                if (stack.resizing)
                    SharedState.snapSidePane(
                        stack.height - stack.mapFromItem(null, point.scenePosition).y < SharedState.sidePaneLeast)
            }
        }
    }

    AmazeProgressBar {    // over the top edge of the sidebar and grid, so showing it moves nothing
        objectName: "progressBar"
        y: content.y
        width: parent.width
        drawn: SharedState.progressBar
        visible: SharedState.progressShown
        done: SharedState.progressDone
        total: SharedState.progressTotal
    }
    AmazeIcon {    // QML T27 at the pointer while a drag is over the sidebar or the tiles; T27B for several
        id: dragOutline
        objectName: "dragOutline"
        property bool many: false
        visible: false
        width: SharedState.tile.drag.width
        height: SharedState.tile.drag.height
        file: many ? SharedState.tile.drag.many : SharedState.tile.drag.art
    }
}
