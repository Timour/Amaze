# Amaze architecture & terminology

This is the **shared vocabulary** for the project. When a term here is
written in **Bold Caps** it is a *named part* — say "update the **Material
Engine**" or "the **Colors Section** is broken" and we both know exactly
what is meant. Rename a term in this file and the new name is the one to
use from then on.

Read this before a big change. Keep it current when the architecture
changes (this is the *what exists now* map; a private development log,
kept outside this repo, is the *what we did and why* log).

---

## 1. The one-paragraph picture

Amaze is a single Houdini **Python Panel**: one pane tab, built in QML,
with a **Toolbar**, a **Section Tab Strip**, a **Sidebar**, and a **Grid**.
Names, code, versions and tile icons are edited in separate **Dialog
windows** (see §6).

The same QML views show every kind of asset; switching tabs points them
at different data. Behind the pane are ten standalone **Engines**
(thumbnails, image conversion, keyed stores, Karma materials, generated
materials, debug, OS integration, previews, the grid, fonts) that the rest
of the code calls through small, stable APIs.
Each tab is a **Section** object, a plug-in that defines what the pane
shows and what its rows do. Data is read and written through **Models**
backed by a **Library** folder on disk.

---

## 2. The shell — what you see

| Term | What it is | In code |
|---|---|---|
| **Panel** | The Amaze pane tab. `QmlPanel` is the tab Houdini creates; it holds one QML view, `PaneView`, which loads `ui/pane/Pane.qml`. `PaneView` is `QmlPanel`'s focus proxy: the keyboard Houdini gives the tab goes to the view. `PaneState` is the QML side's state: it is fed by the pane engine (`pane/pane.py`) and answers the engine's asks (`pane/asks.py`). The engine holds the data and builds no view. | `qml/pane.py` → `QmlPanel`, `PaneView`, `PaneState` |
| **Toolbar** | The top strip, in frame B01's order: Categories, the Renderer and View menus, Online, Info, Comments, Favourites, the list/grid strip, the size slider, the Search box, and Preferences at the right end. The buttons are Houdini's own controls with Amaze's art. The View menu holds Generate Material, the imports and the package exports; each export is greyed unless the shown context has what it writes. A button that toggles state is a button, not a menu row. | `ui/pane/Toolbar.qml`, `ui/pane/ToolbarButton.qml`; the menus in `pane/toolbar_menus.py` |
| **Section Tab Strip** | The Material, Color, Node, Code and File tabs: Houdini's own QML TabBar and TabButton, each tab with its section icon (`ui/shared/AmazeIcon.qml`) where frame S01 draws it. The strip's rows come from `ui_helpers.section_tab_rows`. While work runs, the **work label** at its right end says what is done (frame QML S03) and the progress line shows how far it is. Both show one kind of work, the first one going on in `WORK_KINDS` of the pane engine: an online import, a background thumbnail render, the File section's pictures, the loading of the Online section, the USD files of the pane's own library after an update, the same files at any other time, the online previews. A `WorkKind` holds the text and what stops it. The engine sends the kind and its count together (`work_shown`). For a kind that can be stopped (the first four) the **stop button** (`btn_stop`) stands in Refresh's place and calls `cancel_work`, as Esc does in the pane when nothing open takes the key (`PaneView._route`); for the others Refresh stays. Neither covers a tab. | `ui/pane/SectionTabs.qml`, `ui/pane/Pane.qml` |
| **Sidebar** | The left list: categories (asset sections and Color) or folders (File). Houdini's TreeView over the engine's rows, for every section; in File each location unfolds to its subfolders. Rows keep the STORED order, with "All" fixed at row 0 (and, in File, `$HIP` at row 1), and the order is the user's: a row dragged between rows (`SidebarReorder`) is dropped through the model's `RowMoves` mixin, which answers `canDropMimeData` and writes the order once in `dropMimeData`. A model that cannot be reordered (Online) gives no drag flag. Whether a dragged tile may drop on a row is the context's: `Section.takes_category_drops` and `accepts_category_drop`, asked through `Sidebar.drop_target`; `DropRows` in `qml/pane.py` lights that row. | `ui/shared/SidebarTree.qml`, `pane/sidebar.py`, `core/sidebar_model.py` |
| **Grid** | The main area. GRID mode is Qt's GridView of tiles, sized 64-512 by the slider. LIST mode is a table (`RowsTable`) over the same rows, one size, its columns in `core/grid_columns.py` ▸ `COLUMNS`. `HeadingCell`, drawn as Houdini's heading cell, draws a heading. A click on a heading sorts the list, and a drag on the border between two headings sets the width of the column left of it. The click and the border grips are `RowsTable`'s own and sit over the heading cells. Qt's own resize and click handling are off in the heading row. Both views share the section's own selection model. A selection is read in ROWS: every caller reduces it to one index per row at column 0 through `grid_columns.selected_rows`, and the current index the same way (`live_current_index`). Every grid model reads the column order, and sorts its rows, through the **Grid Engine** (§4i). With nothing to show, `ui/pane/EmptyState.qml` shows the engine's words and button (`pane/empty_state.py`). | `ui/shared/TileGrid.qml`, `ui/shared/RowsTable.qml` |
| **Tile** | One item in the Grid: picture, name, subtitle, the category strip, its buttons and its marks, as frames T01 and QML T20-T26 draw them. Its picture is painted by the shown model and served by `TilePictures`. While its picture renders or waits to, a ring (`ui/shared/BusyRing.qml`, frame QML T50) is in the picture's place: it turns on the tile rendering now and pulses on a waiting one. `core/renders.py` holds which tiles those are, told by the husk queue, the geometry pass and the Node section's Render Image; the grid engine's `RenderingRole` answers it per row, and one clock in `PaneState` (`busyStep`) moves every ring. | `ui/shared/Tile.qml`; `drawn_tile`, `TilePictures` in `qml/pane.py` |
| **Tile Badges** | The buttons on a tile's picture (`TILE_BUTTONS`: favourite, and Run on a Python snippet) and the marks on its second line: the open scene, a running snippet, a comment, the versions, with a material's renderer icon. Each section lists the buttons it shows in `tile_badges`; a button is made only under the pointer or while it is on. Each grid model lists the marks its rows can show in `TILE_MARKS`, and the grid engine's `tile_marks` answers a row's marks as one key, which `placed_marks` places once for the grid. The art is in `ui/tile/`. A click goes to `Assets.click_badge`, which runs the section's handler on the selection when the tile is in it. A button whose `TILE_BUTTONS` row has `icons` (the favourite) offers the 16 favourite icons of frame QML T28: a right-click on it in the grid opens them over that tile's picture (`Tile.qml`, held by `TileGrid`'s `iconsTile`), a click on one picks it through `click_badge` with the icon as payload, and a click beside the icons, a press elsewhere or Escape closes them. A Favorite with another icon than the heart shows that icon in the button's black corner, centred as frame QML T29 draws it, from the grid engine's `FavouriteIconRole`. Online offers none. | `core/grid_engine.py` → `MarkRule`, `tile_marks`, `favourite_icon`; `qml/pane.py` → `badge_rows`, `placed_marks`; `amazetheme.drawn_favourite_icons`; `pane/assets.py` |
| **Image View** | One image file's picture in the Grid's area, in place of the grid or the list, in the File section. The strip's image button, left of Refresh, shows it while the one selected row is an image file Amaze reads a picture of (`Section.image_path`, by the file's ending), and shows the grid again; another section, a row that is no longer listed and a library switch close it too. The file is read once at its own size on a worker thread (`image_preview.Reader`) and the picture is let go when the view closes; nothing is read while it is closed. The picture is held as its file stores it: a file's rotation flag (`image_preview.turn_of`, `imageTurn`) mirrors and rotates it as it is drawn, so no pixel is turned. The picture opens whole and centred. The wheel zooms around the pointer and a right drag about the press, never smaller than whole: zoomed out that far, or in an area grown past it, the picture is whole and centred again. A left or middle drag pans, and at 100% and above each picture pixel is a square. The hotkey Maximize Image (`G`) does what the image button does, and so does a double-click on the picture with the left button. With Double-Click Maximizes Images on, a double-click on an image file's tile shows it too. Home Image (`H`) shows the whole picture again; Left and Right choose the image file before and after it, other files skipped. | `ui/pane/ImageView.qml`; `pane/image_view.py`; `toggleImageView` and `run_key` in `qml/pane.py`; `double_click` in `pane/pane.py` |
| **Filter Box** | The search field in the Toolbar. It shows the context's `search_hint`; Esc empties it. | `ui/pane/Toolbar.qml`; `Pane.type_search` |

---

## 3. Sections — the node-types of the panel

A **Section** is one tab. It is a small object that defines what the
pane shows for its kind of asset and what its rows do. The **Pane
Engine** (`pane/pane.py`, held by the Panel as `pane`) holds the
data and the models and builds no view; `PaneState` follows the engine's
signals and feeds the QML; a Section only defines *what to do with the
data*, and touches no view. What the engine needs a window
for (a name, a colour, the drop menu, Versions, Save, Code, Settings,
Preferences) it asks its host through `pane.ui` (`pane/asks.py`), and
each answer comes back through a callback, so a host that does not
block can answer later.

**Files:** one per section in `sections/` (`material.py`, `node.py`,
`code.py`, `color.py`, `file.py`, `online.py`), the shared base in
`sections/base.py`. **Registry:** `SECTION_CLASSES` in
`sections/__init__.py`, built in
the order of `core/section_list.py`, the only `((key, label), ...)` list,
which needs neither the panel nor Houdini to read. Adding a section = a
new file with its class, its line in the registry and in the list; a class takes its
label from the list, and everything that lists the sections reads the
list - the tab strip, the UI toggles, and the pref that persists
them. `Pane.ALL_SECTIONS` is the same tuple, not a second list to keep
in step.

Read a KEY as an identifier, never as a name: keys are stored in
saved preferences and in every asset record, and the removed
`texture`/`geometry`/`hip` must never be stripped.

The five sections, grouped by **Archetype** (they share machinery):

| Section (term) | Archetype | Key | Stores |
|---|---|---|---|
| **Material Section** | Asset | `material` | Karma/Redshift/Octane materials |
| **Color Section** | Gradient | `gradient` | curated + user colour palettes |
| **Node Section** | Asset | `cop` | saved node setups from any context (SOP, COP, LOP, DOP, TOP, CHOP, object level) |
| **Code Section** | Asset | `code` | VEX/Python snippets |
| **File Section** | Folder | `file` | EVERY file in registered folders, each row a KIND: image / geometry / hip / other (the 2026-07-31 merge of the Images, Geometry and HIP sections) |

Plus one *view mode*, not a section:

- **Online Browser** — a separate context with a Section's interface:
  `online.OnlineContext`, returned by `pane.active_section()` like any
  section, so no code path has to check whether the pane is online. It is
  NOT in `SECTION_CLASSES` and never appears in `enabled_sections`,
  because it is not a section. Entering and leaving go through
  `pane.show_context`, the same function a section switch uses.

### The three Archetypes

- **Asset Archetype** (`AssetSection`) — a **Library Model** over a JSON
  file + a **Categories Model** in the Sidebar, filtered by the **Filter
  Proxy**. Material, Node, Code.
- **Folder Archetype** (`FolderSection`) — a **Folders Model** (pointers
  to real directories) + a **Files Model** listing what's inside. One
  shipped subclass since the merge: the File section
  (`core/file_library.py` — `FileFolders` + `FileFiles`). Each row
  carries a KIND and keeps its pre-merge section's behaviour: images
  convert in the background (`('tex', path, size)` engine keys),
  geometry renders in the blocking ESC-interruptable pass
  (`('geo', path, cache_dir)`), scene rows show their CAPTURE from the
  library's `captures` folder (`core/captures.py`), and unknown files show their OS
  icon. A folder inside the folder shown is a row of the kind `folder`
  (`locations.KIND_FOLDER`, never written into a package): its tile is the folder
  drawing, it keeps a heart and comments by its own key as a file does, and it takes
  no custom icon, capture or render. Per-location recursion and the remove-time cache
  cleanup are implemented in `FileFolders`. A location shows its folder's name. A subfolder row browses its own path
  (`BrowseRole`) by the rules of the location it is in
  (`FolderTreeModel.top_of`, the innermost when locations nest), and has
  no `PathRole`, so every location action skips it. The `$HIP` row is
  one more top row of the same model, fixed at row 1 before the
  registered locations (`FolderTreeModel.set_scene_folder`, no record on
  disk): the scene's folder, `$HIP` as Houdini gives it, for an unsaved
  scene too (`actions/files.scene_folder`), browsed and counted by those same rules,
  re-pointed in place by one `hou.hipFile` callback per model set, however
  many panels show it (`actions/files.watch_scene`, on AfterSave, AfterLoad and
  AfterClear, kept and removed with the set in `core/model_registry.py`), which
  then tells each panel's Files Model through the set's `scene_changed`,
  and remembered in `last_file_folder` by the token `$HIP`.
  The Folders Model is the library's, shared by every panel on it; the
  Files Model is each panel's own, as the folder it lists is: its list,
  sort order and system icons belong to that panel. What the library
  stores per file (a heart, an icon, a comment, a capture) is shared, so a
  change made in one panel reaches every panel's Files Model through one
  relay, `captures.signals.tiles_changed` (keys and roles), which each
  list answers by repainting its rows of those keys (`FileFiles.stored_changed`).

- **Gradient Archetype** (`GradientSection`) — the palette library.
  Color. Fully read-write: gradients are added (including from a
  dropped ramp node), renamed, recategorised and deleted, and so are
  their categories.


### The Section API (what every Section implements) {#o/section-api}

| Method | Called when | 
|---|---|
| `activate()` | its tab is selected — one implementation: `pane.bind` shows its Models on the host's sidebar and grid views, then its **Sidebar** row is selected; what differs is a hook a section overrides (`before_sidebar_shown`, `after_views_bound`, `restore_sidebar_selection`) |
| `stack()` | returns the **Asset Stack** — `base.AssetStack`, read by NAME — or None |
| `filter_text(text)` | the **Filter Box** changes |
| `filter_favorites(on)` | the **Favourites Star** toggles |
| `filter_entries()` | the **Filter Menu** is rebuilt — `((label, value), …)`, everything-entry first |
| `apply_filter(value)` | an entry is picked, or the section is entered — narrow the grid to it |
| `select_category(index)` | a **Sidebar** row is clicked |
| `comment_subject(index)` | the **Comments** pane re-points — a `base.CommentSubject` for that row, or None |
| `toggle_favourite(indexes)` | Favorite, on the **Grid** selection |
| `update_preview(indexes)` | Update Render — offered only where `offers_preview_update` is True, i.e. where a preview is RENDERED rather than derived from the row's own content |
| `delete_rows(indexes)` | Delete, highest row first — offered only where `deletes_rows` is True (File has no Delete: its rows are files on disk) |
| `delete_prompt(count, name)` | what deleting costs: `messages.DELETE_ONE` or `DELETE_MANY`, filled with the section's `delete_words` (a `base.DeleteWords`) |
| `sidebar_key(index)` | what a **Sidebar** row is keyed by, read from the row's `category.SIDEBAR_KEY_ROLE` — a category's id, the folder a File row shows, an online category, `""` on All; File reads a registered location through `location_key(index)` |
| `sidebar_colour(name)` / `set_sidebar_colour(name, colour)` | read and write that row's colour — one implementation, which asks the section's sidebar list (`color_of`, `set_color`); each list keeps it in its own store (a category's in the section's database, a File location's in its location record), and `repaint_grid_colours()` repaints the tiles after a change |
| `takes_file_drops` + `accepts_file_drop` / `drop_folder` / `move_files_to` / `can_undo_move` / `menu_undo_move` | a **Grid** tile released on a **Sidebar** folder or on a folder tile moves the selected files and folders there on disk (File only; `core/file_moves.py`), and Undo Move puts the last move back. A subfolder dragged in the sidebar moves the same way, and Rename is a move of one file or folder to a new name. `drop_folder` reads the folder off a sidebar row or a folder tile, telling them apart by their model; `tile_folder` reads it off a grid row |
| `menu_copy` / `menu_paste` / `can_paste` | File's **Grid** and **Sidebar** menus, files and folders alike: Copy puts the selection, or the sidebar row's folder, on the system clipboard (`pane/files.copy_files`); Paste copies what the clipboard holds into the folder clicked, or into the one shown, on the same worker (`file_moves.copy`), asking once about names in use; what is in that folder already is copied beside itself under a free name (`file_library.beside_itself`) |
| `double_click(index)` | a **Tile** is double-clicked (the *primary action*) — calls `pane.loading.click_on_row` (below); File's folder tile goes into its folder instead, as a click on its sidebar row. With Double-Click Maximizes Images on (`prefs.double_click_maximizes`), the pane's `double_click` sends an image file to the image view instead, by `image_view.toggle()` as `G` does |
| `GRID_MENU` / `SIDEBAR_MENU` | right-click on the **Grid** or the **Sidebar** — `pane/menus.py` turns the table into rows and `ui/shared/AmazeMenu.qml` shows them. `tile_menu(indexes, current)` picks a tile's table and rows: `GRID_MENU` on the selection, files and folders alike. `offers_picture` leaves Capture Image and Settings out on File's folders |
| `can_save(nodes)` / `save_categories()` / `takes_language` | `pane.saving.save_from_node` (through `_save_targets`) calls every section to learn whether it can save these scene nodes, and what its Category row offers; `takes_language` lights the Language row (Code only). One right-click entry and the panel drop both go through `pane.saving.save_from_node` |

The engine's shared handlers dispatch to `pane.active_section().<method>()`
instead of branching on the section key.

Plus one piece of DATA, alongside `key` and `label`: **`search_hint`** —
what the **Filter Box** shows while this section is active. It is set on the
ARCHETYPE, because the archetype decides what a search matches (Asset
sections take `:tag`, the File section has only a file name, Color also
matches the colour names inside a palette). `PaneState` reads it from the
shown context as `searchHint`; the **Online Browser** supplies its own. Wording in the UI text register.

**A VALUE CARRIES ITS OWN NAME.** Several values passed together are
a named tuple, never a bare tuple read by position:

| named tuple | fields | what to watch |
|---|---|---|
| `base.AssetStack` | `model proxy selection categories` | the four models an Asset section works through; read by NAME |
| `base.CommentSubject` | `key name type` | `key` is the notes key (`notes.note_key`); `type` is the row's renderer label, or its file format in File |
| `base.FilterEntry` | `id label value icon` | `id` is what the remembered choice saves, so a label can change; `icon` is a `base.Glyph` or a `ui/` icon name |

**The two DECLARATIONS a section author writes.** Both are data — names
of methods, never callables — and every field has a default, so a field
can be left undeclared.

`base.DropRule`, the drag and click actions a row offers:

| field | used for | the method takes |
|---|---|---|
| `on_node` | DRAG, cursor over a node | `(index, node)` |
| `on_space` | DRAG, cursor over empty network space | `(index, network, position)` |
| `resolve` | DRAG, finds its own target | `(index)` |
| `click_on_node` | CLICK, the SELECTION | `(index, node)` |
| `click_resolve` | CLICK, finds its own target | `(index)` |
| `holder_node_type` | `(index, dest)` | the node type the `on_space` method CREATES in `dest`, `""` for none; `base.holder_node_type` reads it for the drag preview and for the creating method alike |
| `context` | — | the `childTypeCategory` a network must have to accept this drop; empty for any network |

`base.MenuEntry`, one row of a menu table:

| field | what it declares |
|---|---|
| `label` | the row's text, from the UI text register; an empty one is a divider, and leading, doubled and trailing ones are dropped, so a table with conditional rows never places them by hand |
| `handler` | NAME of a method on the section, called as `handler(indexes, current, payload)` |
| `needs` | what makes the row LIVE — `any` (the default), `one`, `always`, or the name of a fact — and it greys, never hides |
| `shown` | the fact deciding whether the row EXISTS at all |
| `children` | a method returning `((label, payload, icon, live[, checked]), ...)`; the icon is a hex colour, drawn as Houdini's Phosphor square in that colour (`AmazeMenu.rowSymbol`), a `base.Glyph("palette")` for a Phosphor glyph, a `ui/` icon name, or empty. A renderer's icon is named once, in `core/renderers.py` |
| `count_suffix` | appends ` (N)` on a multi-selection |
| `checkable` | the fact giving the CURRENT state, making it a tick-box whose handler receives the state the user chose |
| `glyph` | the row's Phosphor glyph by its name in Houdini's `PhosphorGlyphs` (`upload_simple`): the menu sets it as the row's `symbol` |

**The Grid Menu** is the same idea for right-click. Every
context declares `GRID_MENU` — a tuple of `MenuEntry` rows, one per
entry — and `pane/menus.py` ▸ `Menu` is the ONLY code that turns one into
menu rows. A row holds its label (from the UI text register), the NAME of
the Section method that performs it, the fact deciding whether it EXISTS
(`shown`), what it needs to be LIVE (`needs`), and optionally the method
building a submenu's children. Names, not callables. The last rows
are `GRID_MENU_TAIL` — Render Image (shown where `menu_offers_preview`
says the selection renders), Capture Image, Settings, a divider,
Favorite, Delete — shared by every context and gated on facts it already
declares, so adding a section adds no copy of them. A picked row runs through
`Menu.run` by its key.

`pane.loading.click_on_row` is the one function a double-click AND the menu entry
labelled with the same verb both call — one
order of precedence, read from the section's own `DROP` / `DROP_BY_KIND`
declaration (2026-08-09).

**One READER for that declaration**, `base.drop_rule(section,
pane, index)`, beside the declarations themselves (2026-08-10). A
section declares one `DROP` unless its rows are different THINGS — the
File section — and then `DROP_BY_KIND`, with the row's `KindRole`
choosing the rule. That lookup was written twice, once in the drag code and
again inline in the click code, which is how a drag and a click end up
doing different things to the same tile: the exact bug `click_on_row` was built
to end, reintroduced one level down. The drag code keeps only its
key-to-class lookup, because a drag provides a section key and
a click provides the section.

**One RESOLVER for the handlers a rule names**, `base.drop_handler(
section, name)` (2026-08-13, ROADMAP line 24): every named handler — the
release bodies, the click handlers, the creation rules, the holder node
type — is a method of the declaring Section, and both drag and click
look it up there; a declaration naming a handler its section does not
define raises an error. `pane/drop_placement.py` keeps the shared release plumbing the handlers call
(`drop_placement.context_under_cursor`,
`drop_placement.release_position_in`, `drop_placement.create_holder_node`,
`drop_placement.scene_path`, `drop_placement.node_under_cursor`) — shared because it
has no per-type behaviour.

**THE SELECTION IS A HINT, NOT A VETO.** One visible selected node is
tried first; a node that cannot accept the drop FALLS THROUGH to
the creation step. Anything other than exactly one visible selected node
skips straight to that step.

**WHICH MODELS A LIBRARY SWITCH REPOINTS is derived, not listed.**
Each section declares `library_model_attrs` — the pane attributes
holding data read from `prefs.dir` — and `pane.library.models()`
collects them for `switch_all_models()`, the ONE function. It was three
hand-written lists carrying seven models where there are eight, and
the missing one was the Colors sidebar, so a library switch left it
showing the previous library's categories with the new library's
counts (every row zero). A ninth model is included once declared;
SW-23's test in `test_open_and_switch` checks every section after a switch.

**EVERY WAY ONTO A LIBRARY IS ONE SEQUENCE**, `pane.library.open_library()`:
the newer-library check, `actions/library.py`'s `prepare`, the models
built (`setup`) or switched (`switch_all_models`), `$AMAZELIB`, the
version update, then the shipped starters. Opening the pane, Reload
Library, Apply on Preferences ▸ Library and closing Preferences on another
library all call it; its requirements are [open and switch](../requirements/open-and-switch.md). What each caller does itself: Reload Library saves
first, opening the pane and closing Preferences apply the log and cache
settings, and Apply asks `takes_library` before it writes anything.

**A LIBRARY AND ITS USER ARE PICKED TOGETHER** (Preferences ▸ Library,
P01). The Library list is settings.json's `libraries`; picking one shows
its users from its own `DataBase.json` ▸ `users` and preselects by name, then the
only user. Nothing switches until Apply, which opens the library with
the picked user and restores both when it fails to open. A user named
for a library not yet made is created after the library opens. At start,
once the pane has drawn, `ensure_library_user` asks to open Preferences
when the library has no user picked on this computer. While another
Houdini on this computer has Amaze open (`updater.open_elsewhere`), Apply
switches to no other library or user and the line under the rows says why
(SW-45). Every pane follows a library switch and none a user's, so Apply
switches to no other user of the open library while a second pane shows it
(`SharedModels.panes`, SW-46).

**The Sidebar Menu** is the same table, same builder:
`Section.SIDEBAR_MENU`, turned into rows by the same `Menu` that
turns `GRID_MENU`. Material, Node and Code share ONE table object -
not three equal copies - and File has its own entries for a location
(Label instead of Rename, Locate, and two per-location toggles). Moving
the three sidebar menus to tables needed exactly two additions to the builder: a
`checkable` field, and a per-CHILD enabled state so a submenu row greys
rather than vanishes.

**The Filter Menu** (the eye button) works the same way and
is the fuller form of the same idea: the pane holds ONE menu and ONE
button for every tab, the Section defines what it offers (`filter_entries`,
plus `FILTER_CHOICES` and `filter_tooltip` as data) and what an entry
MEANS (`apply_filter`). The pane passes the label to the Section and
the value back **without ever looking inside the value** — which is what
lets five tabs filter on five unrelated things through one control:
renderer (Material), palette size (Color), node context (Node), language
(Code), file kind (File). The three asset sections share one implementation,
because all three keep their kind in the same `RendererRole` field. The
choice is remembered per section in `settings.json` ▸ `section_filters`,
by LABEL; a remembered entry no longer on offer falls back to All.

---

## 4. The Engines — standalone, API-driven

An **Engine** is a FUNCTION of the system, not a piece of code: one
named responsibility the rest of the code calls through a small
stable API. An engine may span several scripts (the Drag & Drop Engine
is in core/dragengine.py, pane/drag_session.py and the sections' release
handlers) — the file listings below say where each one is TODAY,
which is an implementation detail, not the engine's identity. There are
ten mapped here, plus the Drag & Drop Engine (its own
section below).

### 4a. The **Thumbnail Engine**

Makes a file's picture in the background and tells every model when a
picture changed. It keeps no picture in memory: a tile's picture is a
file or a painted image that the QML view loads itself. Keyed by asset
identity, never by row, so a reload or reorder can't show a picture on
the wrong tile.

- **File:** `core/thumbnails.py` · **Singleton:** `thumbnails.engine`
- **API:** `request_convert(key, path, size, dest)` · `picture_made(key)` ·
  `discard(key)` · `generation(key)` · `is_pending(key)` · `is_missing(key)`
- **Where a picture comes from:** **FILE** (materials/cop — a PNG the
  view reads), **CONVERT** (one call to the **Conversion Engine** per
  image, off the UI thread), **RENDER** (geometry — Houdini flipbook),
  **PAINT** (colors/code — drawn when the view asks).
- **A replaced picture:** `discard(key)` counts one more replacement. The
  count is part of the picture's url, so the view loads it again.
- **Storage rule (no exceptions):** a LIBRARY-OWNED asset's thumbnail is part
  of the library — `<id>.png` in the asset's own folder, copied with it to other
  machines (Material, Node; an online import's preview becomes its
  library thumbnail). A thumbnail for content the library only POINTS
  AT (the File section's folders) is a regenerable local artifact — it
  goes in the OS-Integration Engine's per-OS cache, never synced. A
  CAPTURE, any tile's, is hand-framed and cannot be regenerated, so it
  is stored in the library too: as the asset's `<id>.png`, or a File row's
  `files/<40 hex>.png` (`core/captures.py`).
  Color/Code paint their pictures in RAM; a capture is the one picture
  they store.

### 4b. The **Conversion Engine** {#o/conversion}

Turns one thing into another form of it, whatever it is: every conversion is a route here
and is called here. The engine holds what every conversion shares; its parts,
`conversion/pictures/`, `conversion/materials/` and `conversion/stored/` (saved data), hold
what only one kind does.

- **File:** `conversion/__init__.py` · **Entry point:**
  `convert(Request(kind, items, to, options), tell=None, stopped=None) -> Result(outcomes, stopped)`.
  An `Item` is `(source, form, name, notes)`, an `Outcome` `(made, why, unfinished)`.
- **One item inside a caller's own work**: `convert_one(kind, item, to, options, stopped)`
  returns what was made, or raises `Refused` with the reason, `Stopped`, or the item's own
  error unchanged. `convert` runs each of its items through it.
- **The route table** `ROUTES`: kind, the forms it converts from and to, the module that
  does it, whether that module needs Houdini and whether it needs a renderer's plugin. The
  module is named as text and imported on first use, so a caller without Houdini can call
  the engine. `targets(kind)`, `has_route(kind, form, to)` and `why_not(kind, form, to)`
  answer the menus.

| kind | from | to | module | called by |
|---|---|---|---|---|
| picture | a file | a tile | `pictures/file_to_tile.py` | the convert workers of `core/thumbnails.py`, one picture a call |
| picture | a file | each format of `pictures.FORMATS` | `pictures/picture_format.py` | Convert Image, one call a file from File Moves' job |
| picture | a render's EXR | the tile's PNG | `pictures/render_to_tile.py` | `render/husk_job.py`, as each frame is written |
| material | each renderer | each other renderer | `materials/engine.py` | Convert to on tiles and on nodes, an online import |
| material file | `.usda` | `.mtlx` | `materials/usd_to_mtlx.py` | the SimReady download |
| material file | `.mtlx` | MaterialX nodes | `materials/mtlx_to_nodes.py` | an online import, MaterialX Import |
| library | each older format | this Amaze's format | `stored/library.py` | `library_settings.bring_to_format`, at open |
| asset | its saved nodes | its `<id>.usd` | `stored/asset_usd.py` | `actions/usd_files.py`, once the library is open |

- **One loop**: an item is refused with its reason before any work on it, made, or failed;
  a failure never stops the others. An outcome with `unfinished` set broke, and is no
  verdict on the item.
- **Progress** is `tell(done, total, name)`, the call `helpers.batch_operation` gives.
- **One stop signal**: `stopped()` is asked between items and by a part while it works, and
  `conversion.Stopped` raised from inside means the same, as does Houdini's Esc, an
  ordinary exception. File Moves stops on the same `Stopped`. What was made is kept.
- **A part's module** has `convert_one(item, stopped, to, **options)`, which returns what
  it made or None, or raises, and `why_not(form, to)` when its route needs a plugin.
- **What is no conversion** and is needed outside is exposed by the two packages: the
  picture formats, `ConversionReport`, `Converted`. One module is imported directly, listed in
  `CONVERSION_DIRECT` of `tools/check-code.py`: `materials/renderer_api.py`, which says
  whether a renderer's plugin is loaded and makes its classic container ready for /stage.

#### The saved-data part

Brings what a library holds to the format this Amaze writes.

- **`conversion/stored/__init__.py`** has the stores (`STORES`: the library version, the
  databases, the records) and the ordered steps (`STEPS`: a store, the formats it is brought
  from and to, the function that does it). The numbers themselves are in
  `core/library_policy.py`, because an older Amaze reads them from that file of a release.
  A new format is a new number there and a new step here.
- **Files outside a library** (`FILES` in the same module) are on one computer: `settings.json`
  and a thumbnail cache's `manifest.json`. Each has its number there and its steps in the same
  `STEPS`. The one module that reads such a file brings it with `brought` before any other
  code sees it: `prefs/settings_store.py` (the next save writes it) and
  `core/texture_library.py` (it writes it once).
  A thumbnail list from a newer Amaze is not written over. A `settings.json` from a newer
  Amaze is read and saved, and keeps its number and the keys this Amaze does not know.
- **`standing(formats)`** gives the steps a library still needs, from its three stamped
  numbers alone.
- **A library from before 2.0 is refused.** The steps start at `FORMAT_2_0_0`, the three numbers
  Amaze 2.0.0 wrote. `stored.before_2_0` compares a document with them: `DataBase.json` by its
  library version, a database or a record by its own format. `Guard.before_2_0` asks it for the
  library: of `DataBase.json`, or of the other databases when that one is missing or damaged. The
  open, a switch, Check Library, `bring_to_format` and every commit go by that answer, show
  `messages.LIBRARY_BEFORE_2_0` and write nothing, a change left half applied included.
- **`stored/library.py`** is the one walk: each record (a version's too) and database is read
  once, brought through every step it needs, and written only when its bytes change. It fills one
  change, which
  `library_settings.bring_to_format` commits with the stamp in it, so files and stamp are
  all old or all new. A library with no step standing only gets its new stamp. A `tell` given
  to `bring_to_format` reaches that commit (see the guard): `pane/library.py` gives it the
  step of `helpers.batch_operation`, so the pop-up shows `Updating the library` and its count.
- **Convert, then load**: the open (`pane/library.py`) runs it before any model reads a
  record. A library that cannot be converted stays closed and says why
  (`messages.LIBRARY_NOT_UPDATED`), so the code that loads knows one form. No shared setting
  is written to an older library before that (`library_settings.takes_writes`).
- **Reading never converts.** Each database and record carries its format number. One
  from an older Amaze (a late sync, a copy put back by hand) is refused as read (`guard.OLDER`;
  `asset_record.other_format`), and so is one from a newer Amaze: nothing of it is shown and
  nothing is written over it. `DataBase.json` alone is read in an older format, as it says the
  library's version; it is converted where the stamp is put.
- **The databases converted are the guard's** (`guard.DATABASES`): the walk goes over that list,
  so one added there is converted with the others. All have the one database format, also one no
  step takes, because an older Amaze refuses to write a database by that number.
- **What Amaze brings in is converted first**, through the same steps. `convert_one` takes
  `only`, some databases and asset folders: Check Library converts with it what the check
  showed from an older Amaze (`check_library.convert`), and what a restore, a rebuild, Recover
  or a version put back needs. **`brought(store, document, section)`** applies the steps that
  need one document alone; the walk, `Guard.restore` and Package Import call it. A package's
  row says no format, so `brought_row` rewrites it each time. An older `DataBase.json` restored
  makes the next open convert the library.
- **One module per older form**, and no other code knows it: **`stored/ramp_counts.py`** a builder
  whose ramps have no point count, **`stored/expression_keys.py`** an expression with its language
  beside it, **`stored/old_rows.py`** what earlier Amazes left in an asset's row (MaterialX and
  MtlX, a node without a context, a palette without a ramp), **`stored/version_textures.py`** a version without a texture list,
  **`stored/old_settings.py`** a `settings.json` without a number and the shared settings
  nothing reads in a library's `DataBase.json`, **`stored/saves_record.py`** the record of
  saves among a database's icons or marks, **`stored/failure_tags.py`** a failed picture marked with
  its converter: a converter that reads more files is a new step there, which drops the
  failures of the one before, so those files are tried again. An expression saved without
  its language stays as it is: only Houdini knows the language, so `render/nodes.py` sets it.

#### The picture part

Amaze reads pictures with two engines only: **OpenImageIO** reads every picture,
the tile and the image view's alike, and **iconvert** is used only when the user
picks Render Image on a file whose format OpenImageIO has no reader for. Qt only draws.

- **File:** `conversion/pictures/file_to_tile.py`: `convert_image(path, size, cancelled,
  hfs, render) -> (image or None, unfinished)`; its PNG is kept in the
  thumbnail cache of `core/texture_library.py`, the only module that reads
  or writes a cache's `manifest.json`.
- **The reader is `core/image_preview.py`** (`read(path, width, cancelled, height,
  largest_mb)`): the smallest MIP level big enough, only the colour and alpha
  channels, made small with the box filter, turned upright by the photo's
  rotation flag (`reorient`), scene values through the display view of the
  OCIO setup Houdini runs with. Its pixel read lets other threads run, so
  Houdini's UI thread is not stopped while a folder converts.
- **Which files OpenImageIO reads** is its own list, read while Houdini runs
  (`image_preview.endings()`), less Houdini's `.pic`, whose name the
  Softimage format shares. In 22.0.508 that leaves out `.rat .dng .gif .kdk
  .rlb .tif3 .tif16 .pic.gz .vst .pic`: such a file shows its generic file
  icon, and the File section asks no conversion for it.
- **iconvert runs only on Render Image**: the tile menu's request carries
  `render=True` through `ThumbnailEngine.request_convert` to the worker, and
  only then does `convert_image` hand a format OpenImageIO has no reader for
  to iconvert, which writes a scratch PNG that OpenImageIO reads. The picture
  is cached like any other and stays until the file changes.
- **The thumbnail engine keeps** the cache and its manifest, the workers and their
  Parallel Conversions count, and cancel. iconvert runs through
  `core/houdini_tools.py` (`run`), which starts a Houdini tool, stops it at
  its caller's time limit (iconvert 30 s) or on cancel, and kills it;
  `file_info`'s iinfo and ginfo run through it too. A tool that will not die
  is set aside in `_ABANDONED`, never waited for.
- **Above a 1 GB decoded ceiling** (width × height × channels × bytes, as
  OpenImageIO holds it) a tile picture is declined before any pixel is read;
  the image view has no ceiling. A JPG is decoded whole before it is made
  small, as OpenImageIO has no scaled decode.
- **Unfinished is not a verdict**: a cancel, or an iconvert that timed out or
  did not start, leaves the file to be tried again; a file OpenImageIO could
  not read is remembered as failed until it changes or Render Image.

### 4c. The **Database Engine**: guard, documents, library_db {#o/keyed-store}

Library format 3.13 (library version 12, database format 8, record format 4,
`Current Library Format: 3.13`) keeps six databases at the library root, each a
JSON document of named sections, every section a table keyed by id or key:

| File | Sections |
|---|---|
| `DataBase.json` | `policy`, `settings` (shared settings), `users`, `manifest`, `marks` |
| `materials.json`, `nodes.json`, `code.json`, `colors.json` | `assets`, `categories`, `comments`, `icons`, `favorites` (per user) |
| the same four | `no_usd`: why an asset has no `<id>.usd`; only materials and LOP setups get one |
| `files.json` | `locations` (per user), `paths`, `comments`, `icons`, `favorites` (per user) |
| all six | `saves`, the record of each computer's last saves |

Beside them: `backup/` (every backup, named by database, date and time;
the newest 3 and one a day for 30 days; an unreadable copy once per
content) and `trash/` (one folder per day, each file under the path it
had, removed after 30 days). `.amaze-journal` is there only while a
change of several files is being applied.

- **`core/guard.py`** is the only module that reads and writes a library's files: a read
  returns a `Ticket`, a write must pass it back, and a change of several
  files is applied through a journal. A file another program finishes, a render, a
  viewport capture or a download, is written to a scratch and taken in by the guard
  (`Guard.put_whole`, `guard.put_rendered`, or a staged file in the asset's own save).
  A file written from what was read of it, an asset's `<id>.json`
  (`asset_record.put_sections`) or a version list, is put with those bytes
  (`Change.put_file`'s `was`); the commit checks them under its lock as it checks
  a ticket, and raises `Moved` when the file changed, and the writer reads it
  again and makes its change again (`guard.retried`, which `Document.save` uses too).
  `Change.commit(tell)` tells each file as `tell(done, total, name)`, once before it is
  written and once before it is put in place; a `tell` that raises, on an Esc too, stops nothing.
  Under its lock, before anything is written, `commit` reads `DataBase.json` and compares the
  library's three numbers (`stored.stamped`, `stored.written_by_newer`, which the open uses too):
  while any is above this Amaze's, the whole change is refused (`guard.Newer`). The refusal
  makes every open `Document` of the library read-only (`Guard.newer`) and goes to
  `library_db.alert_newer`: once per library and session, the pane showing it makes the offer
  the open makes (`pane/library.py`'s `offer_update`), in one window that says it is read-only;
  with no pane it is an alert. Each read after that looks at the numbers again, so a library
  put back in this Amaze's format takes changes again. A `DataBase.json` missing, damaged
  or in use has no numbers to compare and passes, for Check Library's repair.
  A change waiting in a `Document` when its library turns out newer is dropped, and the data
  is the file's again (`Document._read_only`); the models then load it as they load another
  session's save (`library_db.on_saved`, `apply_refresh`). A write that failed for another
  reason keeps its change in memory, and the next save writes it. Locations and file keys are
  still read there (`locations.readable`), and the shared settings, which `Prefs` holds as its
  own attributes, are read from the library again (`_drop_refused_settings`).
  Every reread, after a refusal or of another session's save, notes the entries that differ
  from memory (`Document.take_reread`, section → keys). Tiles read icons, hearts and comments
  live from the Document, so `model_registry.apply_merged` tells exactly the rows of those
  keys: `GridEngine.stored_reread`, and the captures relay for the panes' File grids.
  Its requirements and their tests: `docs/requirements/library-storage.md`.
- **`core/documents.py`** holds each database as keyed sections and
  merges two users' changes per entry and per field. An asset one session deleted and
  another edited is kept, whichever saved first, with its comments, icon and favorites
  (`_keep_whole`). Where the delete was saved first, `Document.kept` names the asset, and the
  save that writes its row moves its folder back out of the trash in the same change
  (`library_db._records`, `Change.bring_back`) and tells the user. Each save also writes
  its id into the database's record of saves, its section `saves` (`guard.saves_in`
  reads it): computer (`hostos.computer_id`, a random id) → `{at, saves}`, the ids of its
  last 10 saves, for at most 50 computers. Two computers that save in the same moment
  replace each other's file, as the lock is per computer. The one whose last save is
  not in the record merges against the file as it was before that save, so its changes
  go back in; with its save recorded, what is missing was removed. A save found in a
  restore's undo copy was removed too (`Guard.restored_over`). The record is
  no section of `Kind.sections`: `Document` never merges it by entry or shows it, and writes what
  the file on disk held plus its own save.
- **`core/library_db.py`** keeps one `Library` per open library and
  keeps a pending save until the panel's timer writes it.
- **No code knows format 3's files**: a format 3 file left in a library is an
  unknown file to Check Library, and Package Import refuses a package older than
  format 5, the first one Amaze 2.0.6 wrote.
- **A category is an id, its name one field**: a section's `categories` holds
  id → `{name, order, color}`, and each row's `categories` lists ids, so a
  rename writes one name. An asset's `<id>.json` keeps its categories' names
  beside the ids (`category_names`), for a rebuild from records.
  **`core/category_list.py`** holds the name rules every writer shares: one
  category per name in a section, capitals aside, found or added by name. The
  sidebar's list (`Categories.check_add_category`) is the one way the panel adds
  a category, so a save, an import and the shipped presets make one only when the
  section has none of that name; Check Library, which works without a panel,
  adds Uncategorized, Recovered and a record's category with `category_list.place`.
  A package carries each category by its name.

- **A location is an id, its path one property**: `files.json` ▸
  `paths` holds id → path, and every per-file key is
  `loc:<id>/<relative>`, so Locate Folder is one field edit. A file
  inside two nested locations belongs to the innermost
  (`locations.file_ident`).
- **A file's comments, icon and favorites go the same way for every user**:
  a move, a location that changes a file's key, a delete, or a location
  its last user removes moves or drops them for everyone
  (`Document.rekey_everyones`, `take_everyones`). While another user has the
  location (`locations.held_by_another`), `locations.remove` takes only the
  removing user's own record.
- **Check Library never removes a location's file data**: a folder absent from
  this machine is no longer registered in this user's `locations`
  (`check_library.set_aside`); its name, its colour and its per-file keys stay
  in `files.json`.
- **`core/library_settings.py`** holds the shared settings and the
  overwrite switch in `DataBase.json` ▸ `settings`;
  **`core/library_policy.py`** the library's version stamp.

### 4d. The **Material Engine**

The single function every Karma and Redshift material is built through. The engine
handles the container, the wiring, activation and verification; each input is an
**Adapter** that only produces a shader network.

- **File:** `render/nodes.py` · **Entry point:**
  `build_material(parent, name, make, produce)`, returning `Converted`;
  `make` is `make_karma_builder` or `redshift_writer.make_redshift_builder`
- **Adapter API:** `produce(builder) -> (shader, displacement)`
- **Adapters:**
  - **MaterialX Translator** (`conversion/materials/mtlx_to_nodes.py`) — a `.mtlx`, downloaded or local,
    → clean VOP nodes, via Houdini's MaterialX Python API.
  - **USD Reader** (`conversion/materials/usd_to_mtlx.py`) — a SimReady USD material's
    composed OpenPBR graph → the flat `.mtlx` the translator builds; the
    SimReady source reads its release zips by ranged requests
    (`matx_sources.open_remote_zip`, split archives included).
  - **Redshift reader** (`conversion/materials/redshift_reader.py`) — a Redshift
    material → equivalent Karma nodes.
  - **Redshift writer** (`conversion/materials/redshift_writer.py`) — the reverse:
    any Karma container → a Redshift builder (`make_redshift_builder`
    creates the container and its USD terminal), the online sources imported
    as Redshift through `matx_import`'s `renderer` switch.
  - **Values Adapter** (`matx_import._values_to_standard_surface`) —
    PhysicallyBased measured values → a preset shader.
- **The Builder** — the container the engine makes:
  `make_karma_builder()` → a MaterialX Material Builder subnet matching
  **KARMA_REF** (see §8). Wired via `wire_builder_output()`; verified by
  `surface_terminal_wired()`.
- **The material part of the Conversion Engine** (`conversion/materials/`) — every
  conversion between renderers, converted through MaterialX as the middle step.
  `engine.py` provides: `convert_one` (the Conversion Engine's call), `why_not(source,
  target)` (which plugin is not loaded) and
  `convert(container, source, target, parent, name)` returning
  `Converted(builder, shader, wired, report)`. Each renderer is one API with the same
  calls, declared in `renderer_api.py` - `available()`, `build(parent, name, produce)`,
  `to_materialx(container, builder, report)`, `from_materialx(container,
  parent, name, report)`, and for Copy To /stage and the preview stage
  `for_solaris(container)` and `classic_into(parent, classic)`: `materialx.py` (the middle step,
  built by the Material Engine above), `redshift.py` (the Redshift reader
  and writer), and `octane.py` (MaterialX copied into Octane's own
  builder, which renders MaterialX; the classic container rebuilt for
  Solaris) reading through `octane_reader.py` (Octane's nodes → MaterialX).
  Every reader and writer walks a network through `walker.py`: each source node is
  built once per output and role, and each wire is set from the output it comes from.
  Before any writer runs, a copy of the MaterialX step is made and its measured metals
  rebuilt once (`MaterialXAPI.for_writers`, which calls `materialx.metals`); the copy is
  removed afterwards.
  A new renderer is a new module here and one entry in `core/renderers.py`,
  which names the module, its node types and the order every menu lists it. Its one caller
  is the Conversion Engine; `NodeHandler.load_items_file` asks `renderer_api.ready_for_solaris`
  on the way into a LOP library. `ConversionReport` is in `report.py`.

### 4e. The **Generator Engine**

Materials from MEASURED DATA. A generation is a **spec** — a plain dict of
named float/colour values — turned into a material through the
Material Engine's entry point. The spec is the interface a parametric UI or
rule system would set.

- **File:** `render/generator.py` · **Entry point:**
  `generate_random_material(parent, rng)` → `(builder, spec)`
- **Corpora** (shipped tables, no network, written by
  `tests/harvest_online.py`):
  - `res/physicallybased_materials.json` — 86 CC0 **reference**
    constants (real copper, water's 1.333 IOR, skin scattering radii).
    Its metals are idealised: roughness 0, a spectral identity.
  - `res/rgl_materials.json` — 62 CC0 **measured** materials (real
    surface roughness for brushed aluminium, felt, silk, paper).
  - `res/material_specs.json` — 287 **authored** materials, used only
    for the rates at which artists add clearcoat/sheen/emission.
- **Generation is per CLASS** (`fact_kind`): metals keep their
  spectrum (colour shifted, or blended toward another measured metal)
  and take their finish from the measured set; transmissive materials
  copy their IOR exactly; scattering materials keep their measured
  mean free path (cm → scene metres); only opaque dielectrics get a
  free hue, because pigment is arbitrary.
- **Provenance** — every generated material's node comment names the
  measurement it came from and what was varied.

### 4f. The **Debug Engine** {#o/debug-engine}

Structured session logging, JSON Lines. **Two tiers:**

- **Crash recorder — always on, only a real crash.** An *uncaught*
  exception (via the hook `install()` sets at panel construction) is
  written *even with Debug Mode off* — carrying the environment header
  (Houdini version, renderer plugins loaded).
- **The settings snapshot — also always on.** The pane calls it as it
  opens, so a session with Debug Mode off holds the session's start line
  and the settings, and nothing more until a crash. `prefs_snapshot()` writes
  with Debug Mode OFF, deliberately: it is the recovery file the
  unreadable-settings dialog names for the user, and the session that
  needs it is exactly the one nobody had Debug Mode on for. Making it depend
  on Debug Mode would silently break that dialog, which is why it is named here.
- **Verbose tier — Debug Mode gated** (Preferences → Debug): `event()` /
  `note()` / handled `exception()`. Debug Off means off. Development
  sessions run with it on.

- **File:** `core/debug.py` · **Log:** `amaze_debug.jsonl` in the
  OS-Integration Engine's per-OS log dir
- **API:** `install()` · `configure(on)` · `exception(where)` ·
  `event(cat, msg)` · `ledger(cat, msg)` (an `event` the repeat limit
  never limits, one record per call: every database save) · `note(...)` ·
  `timed(cat, msg)` · `alert(msg)` · `refuse(reason)` · `set_ui(ui)` ·
  snapshots: `node_snapshot()` · `material_snapshot()`
- **The log imports neither `hou` nor Qt.** An alert's dialog, a
  refusal's status line and the session header's Houdini facts go
  through what `set_ui` was given: `utils/rc_calls.HoudiniUI`,
  passed in by `rc_calls.start()`, the first call of the pane, of every
  shelf tool and of the node menu's Amaze ▸ Save to Library and Convert to entries.
  Until then alerts and refusals print.
- **`$AMAZE_LOG_DIR` moves the whole log dir, read ONCE at import** so a
  process can be isolated before any module has logged anything. The
  test runner sets it: the crash tier writes with Debug Mode off, so a
  suite that raises on purpose would otherwise fill the user's own log
  with genuine-looking crash records.
- **One repeating failure is written a limited number of times.** Identity is the
  event kind plus the exception type plus its deepest frame, so one
  frequent failure never suppresses a different failure. The first
  `REPEAT_VERBATIM` are written in full, then one marker at each power of
  ten and every `REPEAT_MARKER_EVERY` after that; a key quiet for
  `REPEAT_DECAY_SECONDS` counts as a new occurrence rather than a
  continuing repeat. An atexit flush writes each key's exact total, so a
  session that ended mid-repeat still records the full count.
- **A new file starts from zero — three functions reset the state.**
  `configure()` with a changed path, `redirect()` and `clear_log()` all
  reset the session id, the record counter, the rotation latch and the
  repeat counts, because `n` is a record's place in ITS OWN file and the
  counters are per-file too. The single exception is the alert history:
  a dialog the user dismissed stays dismissed through a move or a Debug
  Mode toggle, and only Clear Log forgets it.
- **The off-marker is written BEFORE logging is switched off.** `configure()`
  records *debug mode turned off* while `_enabled` is still true,
  because `event()` drops records the moment it goes false — and a
  verbose session log that simply stops looks like a crash. The ordering
  is required and has no test; reordering those two lines loses the
  marker silently.
- **Two of the snapshots are CONSOLE TOOLS, not wired** (2026-08-05):
  `image_stats` and `texture_snapshot` are called from the thumbnail
  path and are defined beside it in `preview/usd_scene.py`, `node_snapshot` and
  `material_snapshot` by hand from the
  Python shell during a diagnosis — they were written for the
  material/builder questions that keep coming back ("is it actually a
  Karma builder", "is the shader wired", "is the material wrong or
  only its thumbnail"). Noted here because a search for uncalled names
  finds them every time and reports them as unused.

### 4g. The **OS-Integration Engine**

Every platform branch is HERE - nothing else in the codebase may
test `sys.platform` or hardcode an OS path convention.

- **File:** `helpers/hostos.py`
- **API:** `cache_root()` / `log_root()` (per-OS conventional dirs -
  macOS `~/Library`, Windows `%LOCALAPPDATA%/Amaze`, Linux XDG) ·
  `open_path(p)` (the file's own program, else `reveal_path(p)`: the
  file selected in the system file browser) ·
  `is_hidden(entry)` (a listed entry with a leading dot, or Windows'
  hidden attribute from the listing; every File-section listing uses it) ·
  `bundled_binary(hfs, name)` (.exe-aware `$HFS/bin` lookup) ·
  `is_macos()/is_windows()/is_linux()`
- **Filename rules are here too**, because case-insensitivity is a
  platform fact: `matched_extension(name, extensions)` (the entry a
  filename ends with, LONGEST first so `x.bgeo.sc` is not `.bgeo`; one
  function for geometry, scenes and images).
- **`rename_exclusive(source, dest)`** — a rename that checks for an existing
  name in the same call, False when it exists: `renamex_np(RENAME_EXCL)` on
  macOS, `renameat2(RENAME_NOREPLACE)` on Linux, `os.rename` on Windows.
  It raises `NoExclusiveRename` where the drive has none, as a Mac's
  exFAT, FAT32 and network shares do; `file_moves.place` then tries a
  hard link, then creates the name as an empty file before renaming
  over it (▸r/no-replace-rename).
- **`disk_state(path)`** — `(mtime_ns, size)`, or None when the file is
  not there: the cheap stat the content stale-write guard keeps per
  asset (`AssetLibrary._content_stat`). The stores compare content
  fingerprints instead, through `file_fingerprint` and `peer_read`.
- **`same_bytes(one, other)`** — whether two files hold the same bytes,
  both read at the call. Every comparison of two whole files uses it.
- **`why_failed(exc, path)` → `(cause, sentence)`** — the ONE place an
  `OSError` becomes something a user can act on: unreachable /
  read-only / full / held, from the errno. Like every reason, it has no
  closing full stop: the message it goes into sets it. `database.save()` handled
  this inline and gave the same cause every time — *the file is
  held by another program* — which measured on macOS cannot happen at
  all, so a dropped synced folder was reported as a program holding the
  library. **An errno it has not measured gets NO cause**; a general
  message is correct when the cause has not been verified.
  Which errno means what is a platform fact, which is why it is
  here (2026-08-10).

### 4h. The **Preview Engine**

The scene a material thumbnail is rendered IN — ball, floor, lights,
camera, output — built per renderer, used once, destroyed. WHEN a
thumbnail is made and where the file goes are decided by the **Thumbnail
Engine** and the thumbnail runner (`render/thumbs.py`), its callers.

- **Package:** `preview/` · **Imported only as:** `amaze.preview`
- **API:** `ocio_from_viewer()` · `safe_set(node, parm, value)` ·
  `build_usd_scaffold(prefs, renderer)` · `write_batch(scaffold, items, out_dir)`
- **One scene.** Karma, Octane and Redshift render the SAME USD stage
  (`preview/usd_scene.py`): the shaderball USD with its own USD lights, a
  MaterialX floor, and per renderer only the render settings LOP, the USD
  Render ROP's delegate, the floor texture's format and a light scale
  differ, so the three tiles are lit alike by construction. Every renderer
  writes an ACEScg EXR that one conversion turns into the PNG through the
  viewer's OCIO display and view. A classic `octane_vopnet` is rebuilt into
  Octane's Solaris builder and a classic `redshift_vopnet` into the Redshift
  USD builder for the render, which LOPs can read. The `/obj` Redshift scene
  of 1.0 to 1.29 is gone: a render inside Houdini could not be ended, and
  twice froze a session until a force quit (▸r/redshift-thumbnail-stall).
- **One stage and ONE husk per batch, in the background.** `write_batch`
  writes the batch's stage once, every material its own prim, with the
  USD Render ROP's Run Command off; `render/husk_job.py` then runs ONE
  husk over it, frame N rendering material N — a pre-frame script binds
  it to the ball, since a binding cannot be animated — and a post-frame
  script names each frame's EXR, which `exr_to_png(exr, png, ocio, id)` in
  `conversion/pictures/render_to_tile.py` turns into the tile's PNG as it is
  written. husk starts without the Houdini plugins of renderers
  it does not use; Octane restarts its delegate per frame or keeps the
  first material. Most of a thumbnail was husk starting, once per
  material (▸r/husk-startup). Like the `/obj` scene, it
  writes where the caller says: `png_path` is the caller's, per material.
- **The background job** (`husk_job.jobs`): one husk at a time, the rest
  queued; `progressed` updates the panel's thin bar, the stop button calls
  `jobs.cancel()` (husk is stopped, finished PNGs stay), and
  `thumbnailWritten(asset_id)` repaints that one tile. With no event loop
  (hython, the suite) `render_batch` runs the same husk to the end.
- **The scene's lifetime is the CALLER'S:** `thumbs.py` builds inside
  `hou.undos.disabler()` and destroys in a `finally`.

`tools/check-code.py` checks that other code imports `amaze.preview`, never its submodules.

### 4i. The **Grid Engine** {#o/grid-engine}

What every grid model shows, and in what order, once: Materials, Nodes,
Code, Colors, File and Online all run on it. A model writes
`row_data(row, role)`, what one row returns, and names the lists it keeps
one entry per row (`GRID_ROWS`). The engine implements `data()`: column 0 is
the row's value, and a later column is the row's value for that
column's role, read from `row_data` directly - never a second `data()`
through a sibling index.

The engine also SORTS, the way Qt describes a model that sorts itself
(Model/View Programming ▸ Sorting): a header click is passed to the model
through `GridProxyModel.sort`, and the model moves its rows with one key
per row and one Python sort, as a single layout change that updates
every persistent index. That change carries Qt's hint that the same rows
are in another order (`ROWS_MOVED`), and the proxy passes the hint on, so
a grid or list keeps its scroll position; without it QML starts the grid
again at the top. A model may put its rows in groups that stay
first in either order (`sort_groups`): File's folders before its files.
The proxies never sort: they show the model's order, and a filter change
shows rows again in it. New rows are sorted in at once by
`AssetLibrary._append_record`, which returns the row the record is at
now; rows another session added are sorted in at once too; a change to
a value the order uses, a rename say, re-sorts on the next event-loop turn;
a new thumbnail changes nothing the order uses and costs nothing. Two
panels on one library share each asset tab's order, because they share its
model (§5, the one model set); the File tab's order is each panel's, as its
Files Model is. It is in `core/grid_engine.py`.

The engine also writes each row's heart and tile icon, once for every model:
`toggle_favs`, `tile_icon`, `set_tile_icons` and `rerender_tile_icons` store them in
the model's `DB_FILENAME` under `tile_key(row)`, the asset id or a File row's file key.
A model only says how its tiles repaint after an icon is written (`_tile_icons_saved`),
and an asset model gates the write with `takes_edits`.

### 4j. The **Font Engine**

The one definition of the typefaces Amaze's texts ask for. Nothing else names
one, and no text is left to Qt's default font.

- **File:** `helpers/fonts.py`
- **Families:** `INTERFACE_FAMILY` for the pane, every window and the drag name
  tag; `CODE_FAMILY` for code, in the code field and on the painted Code tile.
  The interface family is the one Houdini's own QML parts write inside
  themselves: Preferences is built from them, and they follow no definition.
- **API:** `hand_to(engine)` gives a view's QML `AmazeFont`, with
  `interfaceFamily` and `codeFamily`. Every view calls it in `setupEngine`,
  before its QML loads.
- **In the QML:** the pane, the dialog windows and Preferences share one top part,
  `ui/shared/ViewRoot.qml`: an `Item` that holds a control with that family, which
  Qt hands to the controls inside. The control is never the top part itself: with
  accessibility on, Qt crashes on macOS as it deletes a window that has one there.
  A pop-up takes no font from the item it is in, so each names it. Houdini's Text and
  Button name a family of their own, so Amaze writes `AmazeText` and
  `AmazeButton`; the table's headings are `HeadingCell` for the same reason.
- **Sizes** stay on Houdini's `Typography`.
- `tools/check-code.py` refuses a typeface named anywhere else, and Houdini's
  Text or Button outside those two files.

---

## 5. Models & storage

| Term | What it is | In code |
|---|---|---|
| **Library** | The on-disk folder holding every section's data: the six databases (§4c) + each section's folder (`materials/`, `nodes/`, `code/`, `colors/`), one folder per asset in it + `files/`, `backup/`, `trash/` + `import/` (Package Import's plain files). Path in `settings.json`. | — |
| **Library Model** | The Qt model over a **Library**'s JSON. The shared base class is `AssetLibrary` (records, categories, tags, tile icons, saves, deletes, the connector's guards — nothing renderer-specific); the four section models subclass it over their own JSON. `MaterialLibrary` adds what a MATERIAL is: its USD and shader-type labels, and the repaint when a render finishes; saving, updating, converting, loading and rendering one are `actions/materials.py`'s. Colors uses the same base class with its palette payload (`colors`/`ramp`) stored on the record. | `core/library.py` → `AssetLibrary`, `MaterialLibrary`; `cop_library.py`; `code_library.py`; `gradient_library.py` |
| **Material** | One asset record (id, name, categories, tags, renderer, date, …). **NOT a favourite and NOT a tile icon**: those are the database's `favorites` (per user) and `icons` sections. **One category per asset** — multi-category was removed 2026-07-27; tags are the many-to-many axis. | `core/material.py` |
| **Tile Icon** | A chosen Feather symbol on a colour, for assets with nothing to render; the section's database ▸ `icons` is the only store, keyed by asset id (a file key in `files.json`). Composed in memory for every section (`tile_icons.compose_for`); no file is written. | `core/tile_icons.py` |
| **Comment** | A page of text + to-dos per asset (the Comments pane, below the grid). Stored in the section's database ▸ `comments`, keyed by asset id or file key; a comment item belongs to its author. WHICH asset the pane shows is decided by the context — `Section.comment_subject(index)`, one of the four area hooks — because only the context can map an index through its proxy and read its roles; `pane/comments.py` finds the selected current index and asks it. `takes_comments` is the separate, selection-free half that the toolbar button reads. EVERY section takes notes, Color included - a gradient carries a full-uuid4 identity in `id` (from creation, or from the schema-8 migration that creates one for any row loaded without it — a construction-time backfill did this until 2026-08-20; the field was `uid` before 2026-08-09 and the VALUE never changed, so existing keys still resolve), keyed `gradient:<value>`. | `core/notes.py`, `pane/comments.py`, `pane/comment_document.py`, `ui/pane/CommentsPane.qml` |
| **Category Colour** | A colour on a category, painted under every tile in it and down its sidebar row. Stored with the category's name under its id in the same JSON, so the grid reads it from the connector's shared data dict. | `core/category.py` → `Categories.set_color` |
| **Sidebar Model** | What every Sidebar list is: All on row 0, the top rows, and the rows under a row, each row keyed by its parent row and its key. It answers the key role, `index_of(key)` and the reorder calls; the Categories Model, the Folders Model and the online source list are built on it. | `core/sidebar_model.py` → `SidebarModel` |
| **Categories Model** | The Sidebar list for an Asset section, a Sidebar Model with top rows only. It counts the rows of its section's asset model, the rows the Grid shows, and the library's model set pairs the two (`count_rows_of`). The counts follow that model's row signals, and its data changes to the category or renderer roles; nothing else asks for a count to be read again. | `core/category.py` → `Categories` |
| **Sidebar Proxy** | Presents the STORED category order (no sort — the manual order, 2026-08-14) and hides empty categories while Hide Empty Categories is on (`set_hide_empty`); Qt filters a row again when its count changes, and a hidden row whose category the Grid shows puts the sidebar on All (`Sidebar.rows_hidden`). It is each panel's own, so it holds the kind its panel's Filter menu picked (`set_kind`) and answers the count role with the shared Categories Model's count for that kind (`Categories.count`, cached per kind): one panel's kind leaves another's counts as they are. All four category sidebars go through it, Color included. | `category.CategoriesSidebarProxy` |
| **Filter Proxy** | The Grid's search/renderer/favourite/tag filter (Asset sections). | `core/multifilterproxy_model.py` |
| **Asset Stack** | The four models an Asset section works through — Library Model, Filter Proxy, selection model, Categories Model — as `base.AssetStack`, whose fields are `model` / `proxy` / `selection` / `categories`. A bare 4-tuple until 2026-08-03: it was unpacked in nine places and read by NUMBER in three more (`st[0]`, `st[3]`), which is where a reorder would have gone unnoticed. | `section.stack()` |
| **Folders Model / Files Model** | The Folder-archetype pair (registered dirs / files inside): the Folders Model is in the library's model set, the Files Model is built per panel, parented to it (§3, Folder Archetype). Folders share ONE base — `core/folders.py` `FolderTreeModel` (counts, add/remove/relocate, the scene row, and each folder's subfolders, read with its count on the same worker once its row shows), a Sidebar Model whose keys are folder paths; each section only names its prefs surface + extension predicate. | `core/folders.py`, `texture_library.py`, `geo_library.py`, `scene_captures.py` |
| **Online world** | A PARALLEL world, not a view mode over Materials. The toolbar's Online button enters it and turns green — the colour is the only indication — and the tab strip becomes the SOURCES in source order (PolyHaven, SimReady, PhysicallyBased, RGL, then Amaze) from `matx_sources.all_sources()`, and the first is shown. `GPUOpenSource` is kept in the code and is not in `SOURCES`, so it is not offered. A source with no materials in the list held, such as one that could not be reached at the last listing, has no tab until it lists again (`MatxOnlineLibrary.shown_sources()`); while the list is empty, every tab stays. The Amaze source browses the store on Amaze's own server (`matx_sources.STORE_URL`) per TILE: the store's `index.json` lists every file, folders under `packages/` are categories, every entry in every `.amazepkg` is one record read by ranged requests (a plain-file entry becomes a bare tile), and importing fetches only the chosen tiles' members. No File tab, and `enabled_sections` does not apply, because these are not sections. ONE strip, two lists: entering or leaving emits `tabs_changed`, and the strip is rebuilt from `online_tabs` or the sections. A tab click picks a source. Leaving returns you to the section you left from. `is_online()` is only the mode: this world implements `search_hint`, `filter_text`, `filter_favorites`, `select_category`, `double_click` and an empty `SIDEBAR_MENU` like any section, so the code asks the CONTEXT, not the mode, for section questions. Favourites and Comments are disabled here: an online record has no favourite state, and a comment is written against a library asset. | `pane/pane.py` `enter_online` / `leave_online`, `core/matx_sources.py` |
| **Filtering & sorting** | THREE proxies, one base: `core/grid_proxy.py`'s `GridProxyModel`, inherited by `MultiFilterProxyModel` (the asset sections and Online), `TextureFilterProxyModel` (File) and `GradientFilterProxyModel` (Color). They differ in what they FILTER ON; the base decides WHAT IS SHOWN, and the ORDER is the model's (the Grid Engine, §4i). The base is Amaze's own `QAbstractProxyModel`, not Qt's `QSortFilterProxyModel`, which drops the hint a sort carries, so a QML grid scrolled to the top. It holds the source row of each row shown, ascending; a filter pass removes and inserts rows in runs, never as a reset, and a sort keeps exactly the rows shown. A row whose DATA changed is tested again: role-aware (`watched_roles`) and coalesced onto one pass per event-loop turn. | `core/grid_proxy.py`, `core/multifilterproxy_model.py` |
| **Scrolling** | Every view takes the wheel as Houdini's Context Options list takes it: the event's pixels, else its step, at once. The distance is the system's own. | `ui/shared/WheelScroll.qml` |
| **Clicks** | Every click in the QML is `Click`, a tap handler that takes the press, as Houdini's own parts do. Qt 6.8.3 sends a hover event with a wrong screen position while a press is only listened to, and a small pointer move then reads as a long one. `tools/check-code.py` refuses a tap handler outside `Click`. The tests run with control hover on, as on a desktop. | `ui/shared/Click.qml` |
| **Tips** | Every tip in the QML is `AmazeToolTip`, drawn as Houdini draws its tooltips. It opens below its item, or beside it where the pane has no room below, and never over it. It waits Preferences' Tooltip Delay before a first tip, and less for a tip that follows another. Where it goes and when it shows are settings at the top of its file. `tools/check-code.py` refuses Qt's own tooltip anywhere else. | `ui/shared/AmazeToolTip.qml` |
| **Comments and Info pane** | Comments and Info in one pane below the grid, at one saved height. Dragged lower than three rows, it snaps to its header bar during the drag: Info's icon, the full name and the type. Dragged up, it opens on the one it showed before. The toolbar's button at its right end, the sidebar's art with its strip at the bottom, opens and closes it on the pane it showed last; the switch at the left of its header, Houdini's button strip as the toolbar's list and grid, chooses Comments or Info. `I` and `C` open it on Info or Comments, or close it when it shows that one. The user settings `show_side_pane`, `side_pane` and `side_pane_snapped` keep it. A pane reads only while it is the one shown. | `ui/shared/SidePane.qml`, `ui/shared/HeaderBand.qml`, `ui/shared/IconStrip.qml`, `showSidePane`, `showInSidePane` and `snapSidePane` in `qml/pane.py` |
| **Info** | A read-only table of facts about the selection (the Info pane, below the grid). WHAT it shows is the context's: `Section.info_subject(index)` for one row and `info_subject_for(indexes)` for several return a `file_info.Subject` - the header, the rows known at once, and at most one `Request` for rows that need a file read (a picture's facts from its header through `OpenImageIO`, or from Houdini's `iinfo` when OpenImageIO has no reader for the file, a geometry file's from `ginfo`, a USD stage's from `pxr`, the number of a material's textures and the largest, the size of a material's or node's folder or of several items). The request names the folders and the worker reads them, so making it reads none. `file_info.Reader` runs that read on a worker thread and the pane puts its rows between the others; the table is a page that scrolls, with all its rows. An image file's picture is the Image View's, not the pane's. A file is read only while the pane's rows are shown: hiding the pane, or snapping it to its header bar, stops the read. `takes_info` is the selection-free half the toolbar button reads. | `core/file_info.py`, `pane/info.py`, `ui/pane/InfoPane.qml` |
| **Splitter panes** | Two of Houdini's SplitViews: sidebar \| the rest, and in the rest the grid over the Comments and Info pane, with exactly ONE flexible pane, the grid. The sidebar keeps the width last dragged to (`sidebar_width`), never wider than frame G01. The Info and Comments panes are each a `SidePane` (a header band over its body), shown one at a time in the same place, so they share one height (`side_pane_height`), never under the header bar and `amazetheme.SIDE_PANE_LEAST_ROWS` rows. A pointer handler over the divider follows its drag and says when to snap: a split keeps its divider's press from every handler below it. | `ui/pane/Pane.qml`, `ui/shared/SidePane.qml` |
| **Prefs** | Settings, one shared instance injected into every model. `settings.json` is stored where the OS keeps preferences (`~/Library/Preferences/Amaze` on macOS, `%APPDATA%/Amaze` on Windows, `$XDG_CONFIG_HOME/Amaze` on Linux) — never in the install — and holds its `format` number, bootstrap, this machine's view state and last-known copies; the SHARED settings are the library's own, in `DataBase.json` ▸ `settings` (`core/library_settings.py`), read at load and written on save. Split in two 2026-08-09: `prefs.py` defines what a setting IS (64 property pairs plus the location, favourite and section-filter accessors), and `prefs/persistence.py` reads and writes it on disk — save, load, the field-wise merge between two panes of one session, and the portable path encoding. `_Persistence` is mixed into `Prefs`, so every call site still calls `prefs.save()` and the document's shape is untouched. | `prefs/prefs.py` → `Prefs`, from `settings.json` |
| **Database** | One of the six JSON documents of keyed sections, read and written through the guard (§4c). | `core/guard.py`, `core/documents.py`, `core/library_db.py` |

### The stamp every library carries

`DataBase.json` ▸ `policy` ▸ `library` ▸ `version` (`library_policy`)
decides what this build may do: a library with a newer version is not opened,
and the update is offered; one updated while open here takes no more changes (§4c). A library made with an Amaze older than 2.0,
its version below 6, is not opened (the saved-data part, above). The guard puts the current
numbers into every new `DataBase.json` with its first write
(`Guard.with_formats`), whether `prefs.create_library` or a new user made it.

---

## 6. Dialogs — a convention, not an Engine

A **Dialog** is a form (save, edit, preferences). Dialogs are *not* an
Engine — they have no runtime pipeline — but they share one base, so the
house style is built once. What a dialog asks and what its answer writes
is the engine's (`pane/asks.py` and the module that asks); the window only
shows it.

| Dialog | Section | In code |
|---|---|---|
| **Preferences** | — (app-wide) | `dialogs/prefs_window.py` — Houdini's own kind of QML Preferences window: Houdini's prefs state on Amaze's Prefs, its `houdini.prefs` rows, Apply / Accept / Cancel; its pages are `ui/prefs/*.qml` (Library, Render, UI, Add-On, About), their rows in Houdini's `Group`s. A library and its user are picked there and opened on Apply; buttons act at once |
| **Manage Libraries** | — (app-wide) | `ui/prefs/ManageLibrariesDialog.qml`, opened from Preferences ▸ Library; its rows are `prefs_window.LibraryRows` — D15: the Library list, the most recently opened first; Remove from List takes libraries off it and leaves their folders alone |
| **About** | — | a page of Preferences (`ui/prefs/AboutPage.qml`), with its Developer group — there is no separate About dialog |
| **Code window** | the Amaze pane | `dialogs/code_window.py` on **DialogWindow** — New File and Edit: Name, Category, Language, Tags over Houdini's own code field (`ui/shared/CodeField.qml`: its monospace text and its VEX and Python colours, line numbers drawn as Houdini's), then Apply and Cancel. Each Apply saves and keeps the window open; a snippet with no code is refused in Houdini's message box. The window grows with its code field |
| **Save window** | the Amaze pane | `dialogs/save_window.py` on **DialogWindow** — D09's rows in Houdini's controls: Section, Name, Category (the picked section's (key, name) list), Language (for a section that stores one), Tags; OK hands on a SaveAnswer. Its drop-down lists are `ui/shared/MenuBox.qml`, Houdini's ComboBox with its menu sized by its rows |
| **Versions window** | the Amaze pane | `dialogs/versions_window.py` on **DialogWindow** — a material's versions newest first in the shared `RowsTable` (name, then the day it was saved), the active one picked; Select makes the picked one active. Opened by the tile's versions badge |
| **Name window** | the Amaze pane | `dialogs/name_window.py` on **DialogWindow** — the one name field (`ui/shared/NameForm.qml`), OK and Cancel; asked by Add, Rename, New Folder and Save Scene. Not modal: Houdini stays usable while it is open |
| **Settings window** | the Amaze pane | `dialogs/customize_window.py` on **DialogWindow** — the second view of `pane/customize.py`, in Houdini's controls at the places `amazetheme.drawn_customize` reads off the design record: Name, Category, Tags, Import As (shown where the section offers it for these tiles, `offers_import_as`: materials and LOP setups; Reference is refused with the reason for an asset without its `<id>.usd`, `Library.why_no_usd`; the record's `import_as`, stored only as `reference`, is read through `Material.import_as`), the preview, the Image menu, Light Icons, the colour chip and presets (Houdini's ColorChip), Houdini's SearchField over the icons (a GridView of Houdini's tool buttons, made only while on screen), then Apply and Accept. Apply commits and keeps the window, Accept closes it and then commits, Esc and the window's close commit nothing. The colour chip opens the host's `ask_colour` |

The pane's dialogs are separate windows on one engine, **DialogWindow**
(`qml/dialog_window.py`), made as Houdini makes its own (`qmlviews.BaseQmlView`,
as its Create Asset window): not modal, one open per kind (asked again, the open
one is cancelled and replaced), as tall as its content, closed with the pane that
asked and when that pane's library switches (`library_switching`, the switch made
there or in another pane on the same library). OK hands the answer to the asker
once the window is gone; Cancel, Esc, the window's own close, the pane's close and
a library switch all hand on None. Each kind's QML is a
`ui/shared/DialogRoot.qml`: its rows, then OK and Cancel in Houdini's order.

---

## Drag & Drop Engine (core/dragengine.py + pane/drag_session.py + core/lop_assign.py)

**`core/lop_assign.py`** is the USD half of a LOP material assign: what
is already bound under a prim, rebinding it, naming an assign after the
geometry it applies to, and removing a material nothing references any
more. No Qt, no pane — it
reports reasons rather than showing dialogs, so it is testable
headlessly (`tests/test_drop_into_scene.py`). A material dropped on a prim
and the right-click Swap Material both go through it
(`DropPlacement._assign_dropped`).

One SELF-MANAGED gesture for every section: a viewport never sees Qt's drag
loop, because Houdini repaints its viewports only from its own main loop and a
nested one stops every repaint for the whole drag (▸r/viewport-foreign-drag,
▸r/native-drag-paint). The pane's view runs press-move-release on the
live event loop; the engine handles everything about position and timing: the
drag image's target check and the rect-tracked pane (`ghost_tick` /
`pane_under_cursor_tracked` — target checks at the picking rate, the pane kept
by its screen rect and checked again slowly, the outline following every move;
a full per-move lookup kept the event loop fully busy at the mouse's event rate,
2026-08-23), the viewer picks and highlights, and Houdini's stock LOP drop script
(`stock_lop()`).
**Over a scene viewer** a row whose drop rule names an `on_viewer` handler gets, at
the picking rate, Houdini's own highlight of what it would drop on: in an object
viewer the drop glow, asked for with drag events sent to the viewport's window
(`ViewportGlow`, ▸r/viewport-drop-glow); in a Solaris viewer the prim under the
cursor through `SceneViewer.setSceneGraphHighlight`, set again on every pick
because the viewer drops it. Both go at every end of the drag. At the release the
handler gets the viewer. A material on an object is imported into `/mat` and set as
its material, one undo step, with no menu, as Houdini's object-level drop does. On a
prim the rows open at once, at the release point, in the pane's own menu engine
(`Asks.ask_drop_choice`, shown as an `AmazeMenu`, not waited on): `lop_assign.drop_choices`, Set as Material on the prim and on each
parent, worded as Houdini's `dropGetChoices` words them. Only the row picked imports
the material, into the Material Library LOP Houdini's `getMaterialLibraryLop` picks,
and assigns it with Houdini's `assignMat`, one undo step; a dismissed menu imports
nothing (an import first took 0.4 s before the menu, ▸r/solaris-drop-timing). Over
empty space the release is a miss.
**The switch to Qt's native drag** is one mechanism in `DragSession`, declared per
row by the drop rule's `native_drag` handler: given the pane under the cursor, it
answers None (Amaze's drag goes on), False (the work before it failed: the drag
ends with the red X), or the mime data and drop action of Houdini's own drag
there. The session then ends and runs one `QDrag` with the name tag as its
picture; Houdini's pane does the rest. Only a File row over a Parameters pane
uses it, handing over its path as text (copy).
One drag is a `drag_session.DragSession`, one per view: `begin`
(the pressed row; the drop handlers read the selection), `move` per pointer move, and one end,
`release` or `cancel`. Its `_end` is reached by the release, Esc (the view grabs the keyboard
for the length of the drag), another mouse button, a hidden view, an error while following
the pointer and the switch to a native drag; it is the only caller of `dragengine.end()`. The
session has no widget: the name tag and the red X are `ui_helpers.DragMarks`, handed to it by
the view. The grid and list start it from `ui/shared/DragOut.qml`, a DragHandler, and the pane's view,
which keeps the mouse while a button is down, hands it the moves and the release. A grid or
list holds its flicking while a tile or row is pressed, or at a UI scale under 1 the flick
takes a downward drag. Over the sidebar, `Sidebar.drop_target` says which row a tile may drop
on; the tree lights that row as it lights its selected rows. Over the grid, a folder tile takes
the selected files and folders in the same way, lit as the selected tiles are (`qml/pane.py`
`DropRows`). A subfolder's row in the File sidebar starts the same session, so it is moved as its
tile is; a location's row starts the sidebar's own reorder drag.
Over the sidebar, the grid and the list, the pane draws an outline the size of a small tile
centred on the pointer, above all three, and two stacked tiles when several are dragged (`Pane.qml`
`showDragOutline`, `ui/drag_outline.svg` and `drag_outline_multi.svg`).
A row drags only where its section has a drop rule for it. A folder's rule is empty: it goes to
another folder and nowhere in Houdini's panes.
The name tag is hidden while another application is in front.
Sections' release handlers call the import code. What a release does is one engine call,
`DropPlacement.release(section_key, key, pane_tab, pane_kind)` in `pane/drop_placement.py`: the
tile's drop rule, its handler and the wire splice as one undo step; the drag session calls it.
A node dragged the other way, from a network editor onto the pane, is read by `pane/node_drop.py`
(the node paths a drag carries) and saved as Houdini's right-click Save to Amaze saves it, after the
drop has returned; the pane's view calls it.
Rules: an item is placed where it is dropped; nothing is created before release; a material
dropped on a prim is imported only by the row picked in its menu, and a dismissed menu imports nothing; SOP and LOP
contexts never reference each other; a release where nothing takes the row is a miss (red X).

## Storage format

An asset is two files in its own folder, `<section>/<name>__<id>/`:
`<id>.mat`, a Houdini-native node archive (via `saveItemsToFile`), and
`<id>.json`, its `metadata`, its `builder` and its categories' names (library format 3.5).
Recoverable with vanilla Houdini without the plugin, but not portable
outside Houdini (not `.mtlx`/`.usda`).

### A material's `<id>.usd`

Since format 3.5 a material's folder also holds `<id>.usd`, a product of the `.mat`: one
writer, `render/material_usd.staged`, places the material in a Material Library LOP the way a
thumbnail batch does (`preview/usd_scene.write_material`, sharing `_placed` and
`_stage_material`) and writes it with a USD ROP. The material is the root prim, named after
the material (`nodes.usd_name`), and the layer's default prim, so a reference needs no prim
path. Textures are written relative to the file (`./textures/...`, the ROP's Use Relative
Paths); a texture that is a COP node is baked by the ROP into `<id>.usd.textures/`.

The ROP writes into a scratch folder at the library root, `.amaze_scratch*/<asset folder
name>/`, at the asset folder's depth, so a relative path to anything outside the folder comes
out as it will be read; the material's own `$AMAZEASSET/` paths are read in that scratch
folder. Each file is then staged beside its target and goes in with the save's other files as
one change; files an older write left that this one did not make are staged to the trash.
A write that fails leaves the material saved without a `.usd`, and the reason is recorded
(below). Files, row and entry are one change in every save: a new asset through
`library.add_all`, a save over, a version switch and the writing after an update through
`usd_files.save_asset`. The picture is rendered once that change is saved
(`NodeHandler.committed`). It is written at a first save and a save over (`NodeHandler._save_copy`, from the
staged copy before its COP references are rewritten, so the scene's COP nodes are baked) and
at a version switch (`library.switch_version`, loaded from the version's own files through
`NodeHandler.files` and `own_dir`). A version keeps no `.usd`; packages do not carry it, since
an imported asset gets a new id and its file is written here.

### An asset without its `<id>.usd`

Every material and LOP setup has its file, or an entry in the `no_usd` section of its database
(`core/usd_files.py`): `{why, needs, again}`. No entry means the file is there.

| Entry | Meaning | Tried |
|---|---|---|
| all empty | not written yet | at the next open |
| `needs` a node type | this computer lacks the type, such as a renderer's plug-in | where the type is there |
| `again` | the disk or an unsynced file stopped it, not the nodes | at the next open |
| `why` alone | the nodes themselves give no file | never, until the asset is saved again or another version is used |

- **What records it**: the update to database format 8 (`conversion/stored/no_usd.py`, one look
  at the disk), a rebuild or recovery in Check Library, Import Package, a save, a version
  switch. Deleting the asset, also in Check Library, deletes the entry in the same change.
- **The nodes or the disk**: the USD ROP raises the same error for both, so the nodes are asked
  (`usd_scene._own_failure`): the LOP's own errors, and each COP the stage reads, cooked again.
  They fail: `why` alone. They are sound: the disk, `again`. A missing node type whose name
  cannot be read from Houdini's warning is `again` too.
- **A reason is a sentence of `messages.py`**: every computer reads it, so it holds no text of
  Houdini's and no path. Code that knows the cause raises `usd_files.NotWritten`; any other
  `hou.Error` is kept as `USD_NO_FILE_MADE`. An `OSError` becomes a reason only in
  `usd_files.stopped_by`, through `hostos.why_failed`. Houdini's own text goes to the debug log
  with the asset's id (`usd not written`), in Debug Mode as every record there.
- **Which node**: `usd_scene._broken` asks each node for its errors and takes the first one that
  neither reads nor holds another with an error. A VOP's cook evaluates no expression, so each
  expression of a VOP is evaluated first, which leaves its error on the node.
- **What writes the files**: `actions/usd_files.write_waiting`, called when a library has
  opened and after Import Package. It is one `Work` of `background.library_works`, owned by the
  library, without a thread: each asset is converted by the Conversion Engine in its own turn of
  Houdini's loop, so the pane stays usable, and its file and entry are saved before the next. When
  the database takes nothing, the writing for that library ends until its next open.
- **What stops it**: `Library.writing_stopped`, the one place, around every opening and Check
  Library's fixes. It ends the writing of the open library only, and starts it again for the
  library that is open after the block, another one or the same. The strip cannot stop it; a
  closed Houdini leaves the entries, and the next open goes on from them.
- **What the strip says**: a pane shows the work of its own library (`Works.work_of`), named by
  what started it, an update or anything else.
- **Nothing else writes on demand**: Reference and a LOP setup's Render Image say why there is
  no file.

### A LOP setup's `<id>.usd`

Since format 3.6 a Node asset saved from a LOP network keeps `<id>.usd` too.
`render/asset_usd.py` is the part both kinds share: the scratch folder, the staging and the
older files. `render/material_usd.py` and `render/setup_usd.py` say what is written. A
setup's file is the stage of the node shown among the saved items, written by
`preview/usd_scene.write_stage`: a USD ROP with Save Style Flatten All Layers, so geometry
from a SOP Create is inside the one file and a reference to another file stays a reference.
When nodes outside the saved items feed them, the stage is taken from a scratch copy of the
items. The file holds the frame of the save. Set to Reference in Settings, the setup comes
into a LOP network as the LOP that Import USD As names (`actions/materials.file_lop`), and
anywhere else as nodes. Its tile picture after a save is `thumbs.create_thumb_lop`: the File
section's picture of a USD file. Node assets keep no versions, so only a save writes the file.

### Render Image on a USD file

Render Image on a USD file in File, and on a LOP setup in Node, goes through husk like a
material's picture. `preview/usd_scene.write_file_batch` writes the stage: the file as a
Sublayer, a camera at `/amaze_render/camera` framed on the file's bounds in the geometry
picture's three-quarter view (`thumbnail_scene.framed`, `view_rotation`), a dome light when the
file holds no light, and Karma's settings as a material batch has them. Its batch has no
`ball`, so the husk job passes no pre-frame script. `thumbs.render_usd_file` submits the job to
`husk_job.jobs`. A LOP setup's picture goes into its asset folder through the guard; a File
picture goes into the user's cache through the batch's own `put`, over the picture the cache
holds (`actions/files.render_usd_files`). The pictures made unasked stay the viewport ones.

The folder is found by its id, through one listing per section folder in `core/material.py`.
Every asset folder Amaze makes, renames or removes is put in that listing as it happens: a
first save's `claim_asset_dir` and `release_asset_dir`, `material.make_folders` for any
other file's folders, and each change Guard applies (`guard.after_steps`). A section
folder's modified time only tells of another program's change, because two changes in one
clock tick leave it as it was; a database read from another session drops the listings.

**Format 3 wrote two more**, `.interface` (Python from `asCode()`) and
`.builder.json`, and kept the metadata in `.stamp.json`. Nothing reads them:
such files left in a library are unknown files to Check Library, and a
package old enough to hold them is refused.

Executing `.interface` is what the builder data replaced. `asCode()` output is
Python whose only documented contract is that it RUNS, so importing a
material used to run whatever was in a file chosen by an id read
verbatim out of the database. The sidecar records the one thing only the
executed file held - the container's own parameter
interface and values - in a form that is parsed. Measured on a real
548-asset library: with sidecars present, every importable asset
reproduces byte-identically without executing a line.

### Where version files live

    materials/<name>__<id>/versions/versions.json
    materials/<name>__<id>/versions/<id>_<n>.mat
    materials/<name>__<id>/versions/<id>_<n>.json    (the builder, the cop_net and the texture list)
    materials/<name>__<id>/versions/<id>_<n>.png
    materials/<name>__<id>/versions/<id>_<n>_cop.mat    (when the material had a companion)

Only materials keep versions, in `versions/` inside the material's own
folder, so a rename or a delete moves them with it. Every file of a
version is named `<id>_<n>` (`versions.file_stem`): the id the folder is
named by and an increasing number. `core/library_files.py` names a
version file as one with that stem and a version suffix. A version's
`.json` holds the builder and two fields of the row (`versions.NETWORK_FIELDS`):
its `cop_net`, the name the `.mat` gives its companion, and its `textures`, the
files its network reads, listed even when there are none. It never holds the
rest of the metadata, so a name or tag edit never makes two versions differ and
a version found on disk is whole without its list. Selecting a version puts its
companion and both fields on the material, row and files in one save; a version
without a companion moves the material's own to the trash. A version
saved before versions kept `textures` gets it from the conversion to format 3.9:
every file in the material's folder that is not one of Amaze's own
(`library_files.came_with_asset`), so also a downloaded source outside
`textures/`. Check Library reads every asset folder, `versions/` included: a version its `versions.json` does not
list (from another computer, its list replaced by a sync) is put back in the
list by Fix Safe and Fix All, with its number and its file's date and no name;
a version file that cannot be one (no network, or a record that does not
read) is reported as an orphan. Snippets and node setups keep no versions.

A version's `author` in `versions.json` is the name of the artist's
**Library User** (the `library_user` preference) when it was written,
never a machine or account name read from the system. What prevents two
writers using one filename is skipping any number already on disk before
writing (`versions.create_version`); every write of `versions.json` passes
the bytes it was read from, so a list another session changed in between
is read again and the change made again (`guard.retried`).

### The library's policy — `DataBase.json` ▸ `policy`

`allow_overwrite`, default **true**, is **Enable Asset Versions** in
Preferences ▸ Library. When true, `update_asset_content`
(`actions/materials.py`) keeps the material as it was as a version
(`versions.keep_base`) before it replaces the files, and the new state
becomes the active version; the save's question offers Save Version. When
false, the save replaces the files and keeps no version; the question
offers Overwrite. The value is stored in the library, so two machines
using one library have the same value. A policy that cannot be read
allows no save-over at all (`library_settings.policy_readable`, LS-20),
checked in the function every caller calls. `library` holds the
library's version (12, shown with the database and record formats as `3.13`).

### Housekeeping semantics (settled 2026-07-31)

Behaviour the reliability work changed, stated here because these are
contracts other code and the docs rely on:

- **Check Library never deletes.** Missing-file rows are reported and
  kept. Every move is into the library's `trash/<date>/` through one
  guarded change; a day expires after 30 days (`guard.TRASH_DAYS`), and
  every check and every open removes expired days (`guard.expire_trash`). Its
  check of the databases is `guard.health()`; every fix goes
  through `core/guard.py`: restore a backup, move to the trash, add orphaned
  files back, rebuild a lost database from each asset's `<id>.json`.
- **One survey, one flow.** `check_library.survey` reads the library once
  (`library_files.walk`, one `os.scandir` per folder), and every report line,
  count and fix reads that one dict. Preferences ▸ Library's Check row
  (`prefs_window`) shows `check_library.summary` as one light and opens
  `check_dialog.show`. The shelf tool runs `check_dialog.run`, which only
  reports while this Houdini holds the library (`check_library.held_here`).
  The report offers Fix All, Fix Safe or Cancel, and Fix All first names
  what it will move to the trash. A fix acts only on what the check showed,
  and nothing is trashed while a part could not be checked
  (`holding_back`). Of a library from before 2.0
  the report says only why it is not opened, and every fix refuses it.
- **Fix Safe loses nothing and trashes nothing**: it recovers unlisted asset
  folders from their own records, puts versions their list does not name back
  in it (`check_library.relist`), puts rows with no category in
  Uncategorized, and sets aside locations that are not there with their
  favorites. It removes no favorite: a file missing here may be on another
  computer that uses the library. `fix_all` removes only the favorites its
  `keys` name (`check_library.drop_favorites`). **Fix All** also mends the databases that cannot be read,
  removes the named rows whose files are gone, and trashes Amaze's own
  leftovers (scratch past an hour, `check_library.SCRATCH_MIN_AGE`, and a sync
  copy whose bytes equal the original's) and the named unknown files and
  orphan version files. A sync copy that differs, or whose original is absent, is
  listed and kept.
- **Stars are per user IN THE LIBRARY**: each section's database holds
  `favorites` {user: {id: true or an icon's name}}, `files.json` the File stars; a user writes
  only their own (`locations.set_favourites`). `true` is the heart; any other of the 16
  favourite icons (frame QML T28) is stored by its name, and a name Amaze does not know reads
  as the heart (`locations.favourite_icon`).
- **Backups**: a new one at most every 30 minutes, from the bytes the
  save already read, never of content that does not parse; the newest 3
  and one a day for 30 days are kept.
- **Shared entries merge per field**: different fields from two users
  are both kept; the same field keeps this session's value and the alert
  names the other user.

### What a library directory may contain

**`core/library_files.py` is the only module that defines it**: every name below, with
the exact patterns, is stated there once, and `library_files.classify`
returns what kind any path is. The table is the reading guide, not a second
copy. Anything else is one of three kinds, and the classifier returns
which: **scratch** (a write by Amaze that stopped partway: `.writing`,
`.capturing`, `.tmp`, `.lock` and the other suffixes in `SCRATCH_TAILS`,
or an `.amaze_scratch*` name), **duplicate** (a known name with
` <n>` before its last suffix, a sync service's second copy) or
**unknown**, which is what a format 3 leftover (`mat/`, `img/`,
`captures/`, `policy.json`, `.pre-adopt`) now is. OS noise (`.DS_Store`,
`Thumbs.db`, `._*` and the rest of `OS_NOISE`) is left alone and not
reported. Check Library reports all three; `tools/library-audit.py` loads
the same module by path and reports them too (`--strict` exits non-zero,
so a script can fail on it).

| entry | what it is |
|---|---|
| `DataBase.json` | the library's own database: `policy` (`library` version, `allow_overwrite`), `settings` (the shared settings, one `{value}` per key), `users` (a `uuid4` UID per person with a `name`; names unique; nobody made silently), `manifest` (the databases this library has, so a missing one is detected), `marks` (the starters offered here once) |
| `materials.json` `nodes.json` `code.json` `colors.json` | each section's database: `assets` {id: row}, `categories` {name: {order, color}}, `comments` {id: {items}}, every item with its `id` and `author`, `icons` {id: face}, `favorites` {user: {id: true or a favourite icon's name}}. Named once in `library_files` (`LISTS`, `LABELS`, `NOUNS`) and declared in `guard.DATABASES` |
| `files.json` | the Files section: `locations` {user: {`loc:<id>`: record}}, `paths` {id: {path}}, the one place a location's path is stored, and `comments`, `icons`, `favorites` keyed `loc:<id>/<relative>` |
| `backup/` | every backup: `<database>.<date>_<time>.bak`, the newest 3 and one a day for 30 days; `.before-restore.bak`, the undo copy a restore keeps; `.unreadable-<hash>`, one copy of a database that could not be read |
| `trash/<date>/…` | what a delete (an asset's whole folder) or Check Library moved, under its library path, removed after 30 days |
| `.amaze-journal` | there only while a change of several files is applied; finished at the next open |
| `materials/` `nodes/` `code/` `colors/` | **each section's own folder**, named once in `library_files.SECTION_FOLDERS` beside the section's database. It holds asset folders only; a loose file in it is unknown |
| `<section>/<name>__<id>/` | **the asset's own folder**, holding every file it owns. `<name>` is its name made safe and cut to 40 characters (`material.folder_name`); the folder is found by the id after the last `__` (`library_files.folder_id`). Renaming the asset renames the folder in the same save (`library_db._records`), and deleting it moves the folder to the trash. A material and a node setup have one from their first save; a snippet and a color only once their first file arrives, a captured picture or a comment picture. Every path into it is built from (section database, id) by `material.payload_path` |
| `…/<id>.mat` | the asset's nodes |
| `…/<id>.json` | everything else about the asset, through `core/asset_record.py` alone: `metadata` (the row as its database holds it - what a lost database is rebuilt from, an unlisted asset added back by, and the rows a put-back brings up to date) and `builder` (the container's type, its interface as a dialog script, and its changed values, a ramp's point count always among them - read, never executed). Two writers share it, the save and the background metadata writer, so each replaces only its own section, under one lock |
| `…/<id>_cop.mat` | a material's companion COP network. The network loaded from it names, as user data, the asset and the SHA-256 of this file, and an import uses it again only while both match (`restore_cop_companion`) |
| `…/<id>_links.mat` | a node setup's linked nodes: the materials and COP networks its nodes point to outside themselves, and theirs. Each is in a network that names, as user data, the network it was saved from and the type of that network and of each network above it, so a load makes one that is missing. The network the setup's own nodes were saved from is `from` in the row's `cop_net`. The files they read are in `textures/`, as a material's are. A load puts each back in its network and sets the paths that name a node whose path changed (`render/nodes.py` `_staged_links`, `_restore_links`, `copy_paired`; `render/node_paths.py`). Written only when the setup has linked nodes; since library version 10 |
| `…/<id>.png` | **the asset's only picture**: a render or a capture, each replacing the other in place (`tile_icons.thumbnail_path`). The Icon menu's Image face shows it; Generic and Custom are composed for display and write no file. Code and Colors rows paint their own preview and have a picture file only once one is captured |
| `…/textures/` | a material's own copy of every file its network references, written in its `.mat` as `$AMAZEASSET/textures/<file>`; a different file of a taken name is numbered (`texstore.copy_into_library`, at save). At load each `$AMAZEASSET/` path is written into the scene once, in the Write Paths As style (`texstore.resolve_parms`). Check Library does not enter it |
| `…/versions/` | a material's version store (*Where version files live*): each version's `.mat`, its `.json` holding the builder, the `cop_net` and the texture list ALONE (so a metadata edit never makes two versions differ), its `.png`, its `_cop.mat` when it has a companion, and the version list `versions.json`. The BASE files are always the active version's - losing this folder loses the history, never the material |
| `…/comments/` | the pictures pasted into the asset's comments, `<32 hex>.<ext>`, each named in its item's `src` as `$AMAZEASSET/comments/<file>` (`notes.copy_image_into_library`). The comment text stays in the section's database |
| any other file in it | the asset's own, of any name: a downloaded source. An online import downloads into a temporary folder; the save copies each file the network reads into `textures/` and every other file, such as the `.mtlx` or the USD, here at the top, in the same change as the row (`add_asset`'s `sources`). An Import to Scene keeps its download in `$HIP/tex` instead (`matx_import.SceneFolder`), since the scene reads it there |
| `files/<40 hex>.png` | a File row's scene capture, by the SHA-1 of its key |
| `files/comments/<32 hex>.<ext>` | the pictures pasted into the Files section's comments |
| `import/…` | the plain files Package Import writes, added as a File location; their names are the user's, and neither Check Library nor the audit tool reports them |

**`backup/` is not clutter.** It is how a damaged database is restored;
a cleanup that removes it removes the recovery.

**Nothing temporary belongs here.** A surviving `.writing`,
`.capturing`, `.lock` or `.tmp` is always Amaze's and always means a save
stopped partway — reported separately from a merely unknown file, because
an unknown file might be the user's and a leftover scratch never is.
Fix All moves a scratch file to the trash once it is an hour old
(`check_library.SCRATCH_MIN_AGE`), so a live write in another session is
left alone; an unknown file moves only once Fix All has named it.

## 7. The Renderer terms

- **Renderer** — a material's render-engine label: `Karma`, `Redshift`,
  `Octane`, `COP`. Sets the Tile subtitle and the Renderer filter.
  `Mantra` was one until 2026-08-14, when it was dropped: SideFX is
  retiring the renderer, and 1.0 had not shipped, so nothing needed
  to be kept. A `materialbuilder` or `principledshader::2.0` now matches
  no renderer and is rejected at save rather than labelled. Online imports are plain Karma materials (their origin is recorded
  in the About/License credit, not the renderer tag).
- **Karma** — the one stored label of a MaterialX material. The labels
  MaterialX and MtlX of earlier libraries become it in the library's
  conversion (`conversion/stored/old_rows.py`). One predicate:
  `renderers.is_karma()`.
- **The renderer table** — `core/renderers.py` holds every renderer once:
  the key libraries store, the name every menu shows, its icon, its
  converter module, its Preferences ▸ General switch (and the key that
  switch is stored under), its Render tab samples row, and its plugin's
  node types: the classic container, the USD-builder a classic one is
  rebuilt as, and the user-data mark on its own builder, which save, load
  and import read from the table. A switch turned
  off hides that renderer from the Filter, Convert to and both Import
  menus and from the Render tab (`renderers.offered`); renaming one changes its
  `label`; the `key` never changes, because it is stored on disk.
- **USD-builder** — a material that can be used in a LOP/Solaris context
  (`rs_usd_material_builder`, `octane_solaris_material_builder`, and all
  Karma-family). MAT-only otherwise. Its tile shows `USD Redshift` or
  `USD Octane`.
- **Octane's own builder** — what Octane 2026.6's Create Material makes:
  a plain `subnet` carrying the user data `octane_material_builder = "1"`,
  which is how Amaze recognises it (`nodes.is_marked_builder`). It works
  in both /mat and LOPs like a Karma builder and saves WHOLE like one, so
  the marker is restored on import; its tile shows `Octane`, no `USD`.

---

## 8. Reference fixtures & conventions

- **KARMA_REF** — the hand-built reference material, the canonical
  structure every generated Karma material must match: a MaterialX
  Material Builder (`render_context = mtlx`) with `surface_output` /
  `displacement_output` subnetconnectors. The **Material Engine** builds
  to this shape. (A second, textured KARMA_REF is planned.)
- **`__activate__` toggle** — the per-input on/off switch that
  `editmaterial` adds and that drops a deactivated input from the USD
  export (the black-material bug). `activate_shader_inputs()` turns them
  all on; the **MaterialX Translator** avoids them entirely.
- **The 2× rule** — on a 2× (HiDPI/Retina) display, widget geometry
  renders at ~2× the code pixel value; QSS `border-width` renders 1:1.
  Pixel values are specified as *end* (rendered) pixels; code halves
  them.

---

## 9. Where things live (quick map)

```
pane/pane.py              THE PANE ENGINE (`pane`): no view. Prefs, the
                          models, the sections and the shown one, tabs and
                          online, search, favourites, Filter choice, progress
pane/asks.py              what the engine asks of its host window (`pane.ui`):
                          names, colours, the drop menu, Versions, Save, Code,
                          Settings, Preferences; answers come by callback
pane/library.py           every way onto a library (`pane.library`): open,
                          switch, reload, update, users
pane/sidebar.py           the sidebar's rows and selection (`pane.sidebar`)
pane/assets.py            favourite, delete, render, convert, Versions,
                          Settings, export (`pane.assets`)
pane/customize.py         SETTINGS WINDOW ENGINE - one Settings window's choices:
                          the face, icon and colours, Import As, the icon
                          search, and what Apply and Accept hand on
pane/loading.py           a click on a row and Import into the scene
                          (`pane.loading`)
pane/saving.py            scene nodes saved through D09, versions, snippets,
                          galleries (`pane.saving`)
pane/files.py             File's locations, paths, clipboard, file browser
                          (`pane.files`)
pane/online_import.py     The online import: catalogue records into the
                          library or the scene (`pane.online_import`)
pane/package_import.py    The package import: .amazepkg files and store
                          tiles into the library (`pane.package_import`)
pane/drop_placement.py    Where a drop or a click creates nodes: the network,
                          the position, the holder node (`pane.drop_placement`)
pane/node_drop.py         A node dragged onto the pane: its paths, then its save
pane/drag_session.py      One view's drag of tiles into Houdini: begin, each
                          move's feedback, the release or the end
pane/tile_capture.py      Capture: the Scene View onto one tile, or the
                          open scene onto its File tile (`pane.tile_capture`)
pane/empty_state.py       EMPTY STATE ENGINE - which empty state the shown
                          grid has, its words, and when it may change
                          (`pane.empty_state`)
pane/connections.py       signal connections moved from one model to the next
                          when a view's rows are replaced
pane/comments.py          the Comments pane's subject, its saves, its add menu
pane/comment_document.py  a comment's document: text, to-do and picture blocks
pane/info.py              what the Info pane shows; it reads only while open
pane/image_view.py        the image file shown in the grid's area, its one read
                          and the image file before and after it
pane/menus.py             a MenuEntry table turned into menu rows
pane/toolbar_menus.py     the toolbar's View and Filter menus
qml/pane.py               The Amaze pane, the engine's host: QmlPanel (the
                          pane tab), PaneView (its QML view, ui/pane/*.qml)
                          and PaneState, what the QML shows and asks
qml/dialog_window.py      DIALOG WINDOW: the pane's dialog windows, not
                          modal, one per kind, each answering its asker once
qml/rows_model.py         ROWS MODEL: a QML table's rows, one dict each - the
                          Versions list and Manage Libraries
qml/pictures.py           STATE PICTURES: a QML image provider whose pictures
                          its state gives on the main thread - the tiles, the
                          Image View's picture, Settings's preview
qml/hotkeys.py            The pane's keys as Houdini hotkeys (context
                          `h.pane.amaze`, editable in Edit > Hotkeys): installs
                          them, makes the context active for the pane, and
                          resolves a key press to an Amaze action
sections/__init__.py      The Section registry: SECTION_CLASSES in tab order,
                          SECTION_INDEX, save_guess, build_sections
sections/base.py          Section and AssetSection, the declarations
                          (MenuEntry, DropRule, FilterEntry...), the shared
                          GRID_MENU_TAIL, drop_rule and drop_handler
sections/{material,node,code,color,file}.py  one Section each: its GRID_MENU and
                          SIDEBAR_MENU tables, DROP rules and every handler they
                          name, filters and empty texts; file.py holds
                          FolderSection, File's archetype
sections/online.py        The Online context, a Section's interface, no tab
ui/pane/*.qml             the pane's QML: Pane, Toolbar, SectionTabs,
                          InfoPane, CommentsPane, EmptyState, ImageView
ui/shared/*.qml           the parts every view shares: TileGrid, Tile,
                          RowsTable, HeadingCell, SidebarTree, AmazeMenu,
                          SidePane, ViewRoot, DialogRoot, AmazeText,
                          AmazeButton and the rest
core/thumbnails.py        THUMBNAIL ENGINE (conversions, picture changes)
core/renders.py           which tiles' pictures render now and which wait: who renders tells
                          it, every grid model repaints the tiles whose state changed
conversion/__init__.py                  CONVERSION ENGINE: entry point, route table, loop, progress, stop
conversion/pictures/file_to_tile.py     a file -> tile QImage: OpenImageIO, iconvert on Render Image
conversion/pictures/render_to_tile.py   a render's EXR -> the tile's PNG, through the viewer's OCIO
conversion/pictures/picture_format.py   Convert Image: a picture file in another format, by hoiiotool
conversion/stored/__init__.py           saved data: the stores, their formats, the steps between them
conversion/stored/library.py            a whole library to this format: one walk over its files
conversion/stored/old_rows.py           what earlier Amazes left in an asset's row: rewrites the row
conversion/stored/expression_keys.py    an expression with its language beside it: makes it a key
conversion/stored/old_settings.py       a settings.json without a number: drops what nothing reads
conversion/stored/saves_record.py       the record of saves among icons or marks: its own section
conversion/stored/failure_tags.py       failed pictures marked with their converter: unmarks them
conversion/stored/no_usd.py             assets without their `<id>.usd`: records each
conversion/stored/asset_usd.py          an asset's saved nodes -> its `<id>.usd`
core/guard.py             DATABASE ENGINE: the only module that reads and writes a library's files
core/documents.py         each database as keyed sections, the merge
core/library_db.py        one Library per open library, the save timer
core/category_list.py     the category name rules: one per name, capitals aside; adding one by name
render/nodes.py           MATERIAL ENGINE (build_material) + save/import
render/cop_nodes.py       the Node section's contexts and containers: which context
                          a network holds, which container to create, and
                          where saved nodes load inside a wrapper HDA
render/node_paths.py      node paths written in parameters: found, and set to where
                          their nodes are now; used for a material's COP network
                          and for a node setup's linked nodes
core/debug.py             DEBUG ENGINE
core/workers.py           how every thread of Amaze starts (while one runs,
                          Python's cleanup runs in Houdini's main loop only,
                          as it deletes the Qt objects nobody holds), how
                          every engine stops its QThreads (one shared
                          timeout, then terminate, then kept until exit), and
                          the engine that keeps a read's thread; base layer
core/grid_engine.py       GRID ENGINE (every grid model's cells and row order)
core/library.py           Library Model (Materials) + base for Cop/Code;
                          no cleanup of its own - Check Library is
                          core/check_library.py's
core/model_registry.py    the ONE source-model set per library (`SharedModels`);
                          panes are views. A switch re-points the set in
                          place, or joins the set another pane has open on
                          the new library, and every pane on it follows
                          (`moved`); the set keeps its one scene callback
core/material.py          Material record
core/renderers.py         the renderer table: names, icons, switches, samples, converters,
                          and RENDERABLE_CONTEXTS, the node contexts whose tile can hold a render
core/category.py          Categories Model + Sidebar Proxy
core/sidebar_model.py     SidebarModel: what every sidebar list is (All, top rows, rows under a row)
core/multifilterproxy_model.py   Filter Proxy
conversion/materials/mtlx_to_nodes.py     Adapter: a .mtlx -> clean VOP
conversion/materials/usd_to_mtlx.py       Adapter: a USD OpenPBR material -> that .mtlx
conversion/materials/redshift_reader.py   Adapter: Redshift -> Karma
conversion/materials/redshift_writer.py   Engine + adapter: Karma -> Redshift
conversion/materials/engine.py            a material -> another renderer's: every pair via MaterialX
conversion/materials/materialx.py         its MaterialX API, the middle step of every pair
conversion/materials/redshift.py          its Redshift API, over the two converters above
conversion/materials/octane.py            its Octane API: the MaterialX copy, classic -> Solaris
conversion/materials/octane_reader.py     Adapter: Octane -> MaterialX
conversion/materials/walker.py            the one node walker every reader and writer uses
conversion/materials/renderer_api.py      what each renderer's API answers: plugin, builder, /stage
conversion/materials/report.py            ConversionReport: what a conversion skipped
core/matx_sources.py      Online source adapters (GPUOpen/PolyHaven/...)
core/background.py        The background work engine (`works`): one Work at a time,
                          its items fetched on a thread, each then taken in a
                          turn of Houdini's own loop; progress, stop. An
                          online import is one Work; `library_works`, a
                          queue of its own, writes a library's USD files, and
                          `checks` asks the store for updates and add-ons
core/downloads.py         The download engine: an import's files fetched several at
                          a time on threads, the next materials' files ahead
core/matx_import.py       Online import: a record fetched (any thread), then saved or
                          built in the scene (main thread) + Values Adapter
core/stoppable.py         A request another thread can stop at once: made inside
                          a `Stop`, its lookup and connection run on a thread
                          of their own and its reads wait for the site or the
                          stop. The listing, the online pictures, an import's
                          lookups and each download are made inside one
core/matx_library.py      Online Browser model, and `engine`, which holds every
                          thread that lists a source or fetches a picture: one
                          per Houdini, so a closing pane only ends its requests
core/{gradient,cop,code}_library.py   the other sections' models
core/file_library.py      File Section models (rows by kind, folder cache cleanup);
                          the kinds themselves are core/locations.py's
core/users.py             WHO uses this library - a uuid4 UID per
                          person with a name beside it. Everything a
                          user owns is keyed by the UID, so a rename
                          changes the name and moves nothing
core/notes.py             comments: each database's `comments` section
core/packages.py          the .amazepkg container (library packages are
                          format 5, add-on packages format 6, each kind
                          refused as newer by its own number): export
                          collectors, guarded writer, a reader that
                          rejects a malformed package
core/addons.py            add-on packages (format 6, a Houdini package;
                          6 holds `license`, the Houdini licence its nodes
                          were built under, where 4 held `author`):
                          the one writer, the reader, the Add-On tab's
                          rows, the store's newest versions, the installer
                          into $AMAZE/addons/<folder> with the package file
                          Amaze.json's package_path reads, the manifest
                          written last, the on/off switch (off/ is not
                          loaded)
actions/addons.py         the add-on check and install the Add-On tab
                          runs: which store versions are newer, then
                          fetching and installing them, each result
                          shown in one sentence; nothing is fetched or
                          written while another Houdini has Amaze open
                          (AO-25)
actions/check.py          Check Library in the panel: `save_before_check`
                          saves every model and the settings before the
                          check acts, `reload_after_check` re-reads the
                          settings and every model after each action
                          (the Reload path without its save)
actions/code.py           the Code section's Houdini actions: a Python
                          snippet run as one undo step with a shelf
                          click's kwargs, and a snippet set onto a
                          node's code parm
actions/files.py          the File section's Houdini side: the geometry
                          render pass, the scene callback, and what a
                          panel's Files Model is given when the panel
                          builds it - $HFS, the open scene and the OS icons
actions/nodes.py          the Node section's Houdini actions: saving a
                          network or a selection as an asset, loading it
                          back, and re-rendering its tile
actions/materials.py      the Material section's Houdini actions: saving a
                          material, updating one in place, converting it
                          to another renderer, loading it and
                          re-rendering its tile in one batch
actions/usd_files.py      the `<id>.usd` of each asset recorded without one,
                          written while the library is open
core/usd_files.py         the record of which assets have no `<id>.usd`, and why
actions/library.py        the steps of opening a library that need no
                          panel: rejecting one a newer Amaze updated,
                          preparing its folder, updating it to this
                          Amaze's version, adding the shipped starters
core/texstore.py          a material's textures: its own copies in its
                          folder as `$AMAZEASSET/...`, the FileReference scan,
                          the save-time copy and the path written at load
core/library_settings.py  the SHARED settings: DataBase.json ▸ settings
core/library_policy.py    the library's version stamp in DataBase.json
core/file_info.py         what the Info pane shows: the Subject a section
                          returns, the system's facts for a file, a picture's
                          header through OpenImageIO, the reads of Houdini's
                          iinfo and ginfo and of a USD stage, and the Reader
                          that runs one read on a worker
core/image_preview.py     THE picture reader: OpenImageIO reads an image file
                          into a picture no larger than asked, a tile's or at
                          its own size for the image view, upright, the OCIO
                          display view on float files
core/{texture,geo}_library.py   per-kind models: image cache/proxy, geometry handling
render/thumbs.py          Thumbnail SCENE building (shaderball, flipbook)
render/husk_job.py        ONE background husk per thumbnail batch:
                          its command, progress, stop, each PNG
prefs/prefs.py            Prefs - what a setting IS (the property pairs)
prefs/settings_store.py   settings.json on this computer: read, brought
                          to this format, merge, write
prefs/persistence.py      how it is STORED - save/load/merge,
                          mixed into Prefs, plus the portable paths
core/folders.py           FolderTreeModel (shared Folder-archetype base over SidebarModel, locations and subfolders)
core/file_moves.py        moves files between folders on a worker, never over an existing
                          name; a file's star, comment, icon and capture move with it.
                          To another drive it copies, then deletes the original if no
                          save changed it since.
                          Copies files too (Paste); a copy replaces a name only when told to.
                          `part-files.json` in `log_root()` names each part file while it is
                          written; the next start removes those a crashed Houdini left
core/scene_captures.py    Scene View screenshots as tile thumbnails + open-scene state
core/scene_files.py       which file names are Houdini scenes (.hip,
                          .hiplc, .hipnc)
core/material_files.py    what a saved material's files contain, read as
                          text: its builder type and its shader type
core/captures.py          the capture store: <library>/captures, any tile
core/check_library.py     CHECK LIBRARY's engine: one `survey` from one
                          folder scan, `report_lines`, `summary` (the
                          light), and every fix (`fix_safe`, `fix_all`,
                          `recover`, `restore`, `rebuild`, `trash`);
                          no `hou`, no Qt, no dialog
dialogs/check_dialog.py   Check Library's one flow: the report, Fix All,
                          Fix Safe or Cancel, the confirm of what goes to
                          the trash, and what the fixes did (`show`; `run`
                          for the shelf; `repair_failed` for a database
                          that cannot be read); never imports the pane
core/updater.py           is a newer Amaze released, and can this one
                          update to it - checked only on request, never at
                          launch (shelf tool + the About tab button). An
                          update and an add-on install write only the files
                          that differ and delete those the new version
                          lacks (`guard.put_in_place`); nothing is made
                          beside the install, which may be in iCloud. No
                          install holds the test suite (`NOT_INSTALLED`):
                          the updater and `tools/sync-install.sh` leave
                          `tests/` out, and `.gitattributes` keeps it out of
                          the release archive. Each Houdini locks a name of
                          its own in the settings folder's `locks` when it
                          loads Amaze (`hold_session_lock`); an update, an
                          add-on install and a switch to another library or
                          user are refused while another Houdini holds one
                          (`open_elsewhere`)
core/asset_files.py       the files one asset owns, by kind - the one
                          module that names them, used by both the library
                          model and the version store
core/asset_record.py      the only module that reads and writes `<id>.json`: its
                          `metadata` and `builder`, a section at a time
core/versions.py          the version store of materials - the
                          base is always the ACTIVE version's, each
                          version also has an archived copy, and
                          versions.json is the version list
core/library_files.py     the naming convention, defined only here: every
                          name a library file may have, and what
                          anything else is - scratch, a duplicate,
                          unknown - plus `walk`, one scandir per folder
core/gallery_import.py    Houdini .gal gallery entries -> library assets
core/matx_icon.py         the PhysicallyBased icon, for value-only
                          online sources that ship no texture to render
core/bsdf_reader.py       reads the `tensor_file` container the measured
                          EPFL RGL BSDFs ship in
preview/                  THE PREVIEW ENGINE (below) - the scene a
                          material thumbnail is rendered in. Callers
                          use `amaze.preview`, never its submodules
preview/thumbnail_scene.py   what every path shares: safe_set and the
                          viewer's OCIO
preview/usd_scene.py      every renderer's one USD stage: written once
                          per batch, a material prim each
helpers/hostos.py         OS-INTEGRATION ENGINE (all platform branches)
helpers/wording.py        `and_list`, a sentence's list of names, and
                          `sanitize_usd_path`, a name USD accepts; every
                          layer shares one
helpers/hostver.py        Houdini's version, read here and nowhere else
helpers/fonts.py          FONT ENGINE (the families, handed to each view's QML)
helpers/ui_helpers.py     the drag tag and miss mark, SVG and file icons,
                          the logo, the section tab rows, the colour picker
helpers/theme.py          Houdini's UI scale, screen ratio, readable colours
helpers/vex_syntax.py     VEX colours for the Code tile preview
utils/rc_calls.py         the entry points Houdini itself calls: the
                          OPmenu's Amaze submenu (Save to Library, Show
                          in Library, Load Library Version, Convert to
                          Redshift, Convert to Karma), and the shelf's
                          Capture, Updates and Reload, one call each -
                          finds the open pane by its pane-tab label;
                          `start()` gives the log its `HoudiniUI`
branding.py               the app's DISPLAY name, once
amazetheme.py             THE DESIGN, in one document: every colour,
                          size, placement and word the designs set and
                          Houdini's theme does not. Edit a Figma
                          change here and nowhere else
messages.py               EVERY message Amaze shows in a dialog, in one
                          document - `displayMessage` and `debug.alert`
                          alike. Keyed by NAME, never a line number, so
                          the Figma register stays correct when lines move
                          ▸p/messages-in-three-places
dialogs/code_window.py    the Code window on DialogWindow: each Apply saves
dialogs/name_window.py    the Name window: one name, on DialogWindow, the
                          name handed on stripped
dialogs/save_window.py    the Save window on DialogWindow: OK hands on a
                          SaveAnswer, the categories follow the section
dialogs/versions_window.py the Versions window on DialogWindow: Select hands
                          on the version picked
dialogs/customize_window.py Settings on DialogWindow: what its QML shows of
                          the Settings engine, and the slots its controls call
dialogs/prefs_window.py   Preferences as Houdini's own QML window: its
                          prefs state reads and writes Amaze's Prefs;
                          the pages are ui/prefs/*.qml; the Library and
                          User rows (library_name, user_rows) are here
dialogs/update_dialog.py  what an update asks and shows - Continue or
                          Cancel when it updates the library, then how
                          the install went; the About tab, the shelf's
                          Updates tool and the panel share it

tests/test_support.py     fixture_qml_pane() - the ONLY way a test builds a
                          pane: own settings, library, caches, network
                          blocked, own registered file location;
                          fixture_pane() builds the engine alone
tests/assets/library/     the fixture library (a copy per test)
tests/assets/files/       the fixture File-section location, GENERATED by
                          make_file_fixtures.py - one tiny file per KIND
tools/check-code.py       refuses a test module that builds its own pane,
                          so no test reads the machine's own files
```

**A test never touches the machine's own data.** Never construct the
pane directly — use `test_support.fixture_qml_pane(testcase)`, or
`test_support.fixture_pane(testcase)` for the engine alone. Both assert
every path they would touch is inside the temp dir before they return.

---

## 10. How to use this doc

- To point at something: use the **Bold Caps** term, as in: the **File
  Section** filter is wrong; add an event to the **Debug Engine**; the
  **Redshift reader** writes a wrong value.
- To rename something: change the term here. The new name is canonical
  from then on (renaming code identifiers is a separate, explicit
  step).
- To add a concept: add a row/section here so it has a name before it
  is built.
- To reword the app's copy: edit the UI text register — every
  user-facing string, grouped by where it appears.
