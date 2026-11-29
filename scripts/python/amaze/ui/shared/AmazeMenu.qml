// The one menu: Houdini's look scaled once, declared once per pane, its rows from the menu engine at each open.
import QtQuick
import houdini.pluto
import houdini.ui

MenuFrame {
    id: root

    delegate: entry    // a submenu's row is one of ours too

    property Item under: null    // the button the menu is open below, null for a menu at a point
    property string chosen: ""    // the picked row's key, handed on once the menu has closed
    signal picked(string key)
    signal finished()    // every close, after `picked`, a row picked or not

    // `rows` is a list, or a function giving it: called once a menu still open has closed and handed on
    function showAt(rows, at) {    // at screen point `at`; false when there are no rows
        return root.present(rows, null, () => root.place(at, at.y))
    }

    function showUnder(rows, item) {    // below `item`, left edges lined up; false when there are no rows
        return root.present(rows, item, () => root.place(item.mapToGlobal(0, item.height), item.mapToGlobal(0, 0).y - 1))
    }

    function present(rows, item, open) {
        root.close()    // at once, with no exit transition: its pick and `finished` come first
        const list = typeof rows === "function" ? rows() : rows
        if (list.length === 0)
            return false
        root.under = item
        root.closesOnRelease = item === null    // a button's own release is off the menu below it
        root.empty(root)
        root.add(root, list)
        open()
        return true
    }

    // below and right of `at`; where it does not fit, above `top` or left of `at`, as Qt's widget menus
    // open: Qt slides a menu that does not fit under the pointer, where the click's release picks a row
    function place(at, top) {
        const area = SharedState.screenArea(at)
        const x = at.x + root.implicitWidth <= area.x + area.width ? at.x : at.x - root.implicitWidth + 1
        const y = at.y + root.implicitHeight <= area.y + area.height ? at.y : top - root.implicitHeight + 1
        root.popup(root.parent.mapFromGlobal(x, y))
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

    function add(menu, rows) {    // rows as `pane.menus.Menu` gives them, a submenu's in `rows`
        for (const row of rows) {
            if (row.separator) {
                divider.createObject(menu.contentItem)    // Qt makes a row of each item its list is given
            } else if (row.rows !== undefined) {
                const sub = submenu.createObject(menu, { title: row.text })
                root.add(sub, row.rows)
                menu.addMenu(sub)
                const opener = menu.itemAt(menu.count - 1)    // the row Qt made for it from `delegate`
                opener.enabled = row.enabled
                opener.symbol = root.rowSymbol(row)
            } else {
                // `checked` alone draws the mark: Houdini's MenuItem cannot set checkable in a window menu
                const item = entry.createObject(menu.contentItem, { key: row.key, text: row.text, enabled: row.enabled,
                                                                    checked: row.checked === true,
                                                                    symbol: root.rowSymbol(row), art: row.art || null })
                if (row.chip)
                    item.symbolColor = row.chip
            }
        }
        menu.contentItem.forceLayout()    // the rows' heights now: Qt places the menu at its full height
    }

    onOpened: SharedState.menuOpened(root.x, root.y, root.width, root.height)    // the debug log's record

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
        MenuSeparator {}
    }
    Component {
        id: submenu
        MenuFrame {
            delegate: entry
        }
    }
}
