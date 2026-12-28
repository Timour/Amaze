# Qt model contracts: requirements

What the grid and sidebar models must do so that Houdini does not crash. The engine is `core/grid_engine.py`,
`core/category.py`, `core/sidebar_model.py` and the row changes in `core/library.py`. They write nothing.
The levels and the rules for tests are in the [README](README.md).

## Severe

- QM-10 Severe: No action inserts, removes or moves a row inside a layout change: not a save that brings in another session's rows, an add, a delete, a convert, an import, a drop on a category, or a category rename, removal or sort.
- QM-11 Severe: A change that replaces every row (a switch, a reload, a sort) is one model reset, closed even when the change fails.
- QM-12 Severe: No view uses an index from a model that has since been reset or replaced.
- QM-13 Severe: A closed panel leaves nothing connected to the shared models or to their set, and nothing it scheduled runs after it is gone.
- QM-14 Severe: A sort never moves a row's data to another row, even when the grid's row lists are out of step.
- QM-15 Severe: The Amaze QML pane is built on Houdini's main thread, and closing it deletes the pane, its view, its state and its engine.
- QM-37 Severe: While a thread of Amaze runs, Python's cleanup runs only in Houdini's main loop, so a Qt object that nobody holds, such as a closed Houdini window, is never deleted on a thread of Amaze, which makes Qt end Houdini.
- QM-38 Wrong output: Once the last thread of Amaze has ended, Python runs its cleanup by itself again. A cleanup something else turned off stays off, and a session without a UI is left as it is.
- QM-16 Wrong output: Qt's tree acts once on a click on a sidebar row: no view of the QML pane scrolls by dragging. A click on a section tab switches the section, also when Houdini gives the pane the keyboard between the press and the release: keyboard focus given to the pane's frame goes to its QML view.
- QM-17 Wrong output: With Show Tooltips off in Preferences, the pane and its windows show no tip; in Preferences, a row's tip shows only while Control is held. Tooltip Delay in Preferences sets how long the pointer rests before the first tip shows in the pane and its windows: 500 to 5000 milliseconds in steps of 500, 2500 by default.
- QM-18 Wrong output: A menu row draws its ui/ icon at the icon file's own size, centred in the row's 16 px icon slot, in the colour of the row's text: at rest, under the pointer and greyed.
- QM-19 Severe: A pane menu takes each row only once the row is complete. A press on a menu button opens its menu, and a second press on that button closes it.
- QM-20 Wrong output: A submenu with no room on the right opens to the left of its menu and overlaps it by the menu's own overlap, 3 px, at every UI scale. A menu at the pointer opens one pixel right of and below the point it was asked at, so that point is outside the menu, also when the menu is moved up or left to fit the screen. A press outside an open menu at the pointer, with the right or the left button, closes the menu and goes no further: the pane under it gets no press and opens no menu. A press on a menu's row while its submenu is open still picks that row. While a menu is open, the second press of a double-click outside it is ignored and the menu stays open. With no menu open, the second press of a right double-click opens the menu as a single press does. On Windows, a pointer move that reaches a menu's window with a screen position that is not the pointer's is dropped there, so an open submenu stays open while the pointer moves along its row.
- QM-21 Wrong output: A right-click on a tile's heart in the grid opens the favourite icons over its picture as the frame QML T28 draws them. Anywhere else on the tile, and in Online, it opens the tile's menu.
- QM-22 Wrong output: A click on a favourite icon gives it to the tile, or to every selected tile, and closes the icons. A press anywhere else or Escape closes them too.
- QM-23 Wrong output: A click in the list counts also when the pointer moves a few pixels while the button is down. On a row it selects the row and starts no drag. On a heading it sorts the list by that column. A press on a heading is a click when the button is released on that same heading. The keyboard stays with the rows. A drag on the border between two headings changes the width of the column shown left of that border, on every drag and from either side of the border.
- QM-24 Wrong output: A tip never covers the item it is about. It opens below the item, or beside it when the pane has no room below.
- QM-25 Severe: The pane's progress bar is Amaze's own, drawn as the frame QML S03b draws it and filled by the share of the work done. No QML of Amaze uses a Houdini control that loads Qt's Basic style plugin, which Houdini 22.0.541 on Linux cannot load.
- QM-42 Wrong output: Every kind of work that uses the bar has one text of at most 30 characters, shown in the tab strip while that kind is the one the bar shows. The stop button shows exactly for the kinds that can be stopped, in the place of the Refresh button: online imports, thumbnail renders, the File section's pictures and the loading of the Online section. The File section's image button is hidden while the stop button shows. For the other kinds the strip shows the text alone, and both buttons stay. With no button showing, the text ends 8 px from the strip's right edge. Neither covers a tab. The strip is drawn as the frames QML S03, QML S03C and QML S05 draw it.
- QM-43 Wrong output: The strip shows the writing of USD files only in a pane on the library they are written in. The run that follows an update of the library names the update; every other run, such as after Import Package or at a later open, names the USD files.
- QM-26 Wrong output: The section tab shown checked is the section the pane shows: a click the pane does not follow, as with no library open, leaves the checked tab where it was.
- QM-27 Wrong output: An arrow key moves from the selected tile or row where it is now, also after a search, a filter or a sort moved it to another row.
- QM-28 Wrong output: A toolbar menu button shows no tip while its menu is open below it: a press that opens the menu closes the button's tip, and the tip shows again once the menu has closed and the pointer still rests on the button.
- QM-29 Wrong output: After a drag on the toolbar's tile-size slider an arrow key still moves through the tiles: the slider keeps no keyboard focus, so the key does not change the tile size.
- QM-30 Wrong output: A change to Show Tooltips or Tooltip Delay applied in Preferences reaches a window of the pane that is already open: its tips stop, or wait the new delay, without closing it.
- QM-31 Wrong output: A name that holds a tag, such as `<b>Wood</b>`, is shown as typed on its tile and in its list row: no part of it is read as markup.
- QM-32 Wrong output: After a click on a section tab an arrow key still moves through the tiles: the tab takes no keyboard focus, so the key does not move the tab highlight.
- QM-33 Wrong output: Every text of the pane, in each section as a grid and as a list, of its right pane, menus, tips and drop-downs, and of the Name, Format, Versions, Save, Code and Customize windows asks for the interface family or the code family of the font definition, `helpers/fonts.py`.
- QM-34 Wrong output: Every text on every page of Preferences asks for the font definition's interface family: Amaze's own texts there, and Houdini's Preferences parts, which write theirs inside themselves.
- QM-35 Wrong output: The font definition's interface and code families are the ones Houdini's `Typography` names, and on Linux Houdini ships both.
- QM-36 Wrong output: A snippet's painted tile is drawn in the font definition's code family, and the name tag of a drag in its interface family.
- QM-39 Wrong output: The grid and the list keep their scroll position when their rows are sorted again: by a click on a heading, or after a new row, a rename or a folder read again. The tiles show the new order, and the selected one stays selected.
- QM-40 Severe: The favourite icons open over a tile close when the rows are sorted again, so a pick never reaches another asset.
- QM-41 Severe: However a section's rows change, the grid shows exactly the rows its filter lets through, in the model's order, and an index held through a sort stays on its asset.
