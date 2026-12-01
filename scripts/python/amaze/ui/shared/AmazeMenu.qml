// The one menu: Houdini's look scaled once, declared once per pane, its rows from the menu engine at each open.
import QtQuick
import houdini.pluto
import houdini.ui

MenuFrame {
    id: root

    delegate: entry    // a submenu's row is one of ours too

    property Item under: null    // the button the menu is open below, null for a menu at the pointer
    property point asked: Qt.point(0, 0)    // the screen point the menu was asked for, for the debug log
    property string chosen: ""    // the picked row's key, handed on once the menu has closed
    signal picked(string key)
    signal finished()    // every close, after `picked`, a row picked or not

    // `rows`: a list, or a function giving it once an open menu has closed ▸engines/menu.md
    function showAt(rows, at) {    // one pixel right of and below screen point `at`; false with no rows
        return root.present(rows, null, at, () => {
            const corner = root.parent.mapFromGlobal(at.x + 1, at.y + 1)    // `at` stays outside the menu
            root.popup(corner.x, corner.y)
        })
    }

    // below `item`, made its parent; `item`'s press on its open menu closes it, as Houdini's GearMenu.
    // False when it closed or there are no rows
    function showUnder(rows, item) {
        if (root.visible && root.under === item) {
            root.close()
            return false
        }
        return root.present(rows, item, item.mapToGlobal(0, item.height), () => root.popup(item, 0, item.height))
    }

    function present(rows, item, at, open) {
        root.close()    // at once, with no exit transition: its pick and `finished` come first
        const list = typeof rows === "function" ? rows() : rows
        if (list.length === 0)
            return false
        root.under = item
        root.asked = at
        root.empty(root)
        root.add(root, list)
        open()
        return true
    }

    function empty(menu) {    // Qt's removeItem and removeMenu destroy what they remove
        while (menu.count > 0) {
            const item = menu.itemAt(0)
            if (item.subMenu)
                menu.removeMenu(item.subMenu)
            else
                menu.removeItem(item)
        }
    }

    function rowSymbol(row) {    // the row's Phosphor glyph; a colour with none is Houdini's square in it
        if (row.glyph)
            return PhosphorGlyphs[row.glyph]
        return row.chip ? PhosphorGlyphs.square : ""
    }

    // rows as `pane.menus.Menu` gives them, a submenu's in `rows`. Each row is made whole, then added:
    // Qt 6.8.3 takes an item made inside the list before it is complete and reads its text padding unset
    function add(menu, rows) {
        for (const row of rows) {
            if (row.separator) {
                menu.addItem(divider.createObject(menu))
            } else if (row.rows !== undefined) {
                const sub = submenu.createObject(menu, { title: row.text })
                root.add(sub, row.rows)
                menu.addMenu(sub)
                const opener = menu.itemAt(menu.count - 1)    // the row Qt made for it from `delegate`
                opener.enabled = row.enabled
                opener.symbol = root.rowSymbol(row)
            } else {
                // `checked` alone draws the mark: Houdini's MenuItem cannot set checkable in a window menu
                const item = entry.createObject(menu, { key: row.key, text: row.text, enabled: row.enabled,
                                                        checked: row.checked === true,
                                                        symbol: root.rowSymbol(row), art: row.art || null })
                if (row.chip)
                    item.symbolColor = row.chip
                menu.addItem(item)
            }
        }
        menu.contentItem.forceLayout()    // the rows' heights now: Qt places the menu at its full height
    }

    onOpened: {
        SharedState.menuShown(root.contentItem.Window.window, root)    // a press outside the menu ends at its window
        SharedState.menuOpened(root.asked.x, root.asked.y, root.width, root.height)    // the debug log
    }

    onClosed: {    // the row runs after the menu is gone, so a window it opens is not under a closing menu
        const key = root.chosen
        root.chosen = ""
        root.under = null
        if (key !== "")
            root.picked(key)
        root.finished()
    }

    Component {
        id: entry
        MenuRow {
            property string key: ""    // a submenu's opener has none
            onTriggered: root.chosen = key
        }
    }
    Component {
        id: divider
        MenuSeparator {    // Houdini's, its box in window px
            padding: 2 * root.uiScale
            verticalPadding: 6 * root.uiScale
            contentItem: Item {
                implicitWidth: 188 * root.uiScale
                implicitHeight: root.uiScale

                Rectangle {    // its line, in design px
                    width: parent.width / root.uiScale
                    height: 1
                    scale: root.uiScale
                    transformOrigin: Item.TopLeft
                    color: Qt.alpha(Theme.fg, 0.2)
                }
            }
        }
    }
    Component {
        id: submenu
        MenuFrame {
            id: branch

            delegate: entry
            onOpened: SharedState.menuShown(branch.contentItem.Window.window, root)    // its window, as the menu's own
        }
    }
}
