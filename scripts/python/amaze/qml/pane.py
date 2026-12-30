"""The Amaze pane: its pane-tab widget, its QML view, and the state hosting the engine."""

from PySide6 import QtCore, QtGui, QtQml, QtWidgets
import shiboken6

import amaze
from amaze import amazetheme, tooltips
from amaze.core import debug, grid_columns, grid_engine, locations, renders
from amaze.dialogs import (code_window, customize_window, format_window, name_window, save_window,
                           versions_window)
from amaze.helpers import fonts, hostos, theme, ui_helpers
from amaze.pane import (asks, comment_document, drag_session, image_view,menus, node_drop, pane as pane_mod,
                        sidebar as pane_sidebar)
from amaze.pane import connections as pane_connections
from amaze.prefs import persistence as prefs_persistence
from amaze.qml import hotkeys, pictures, rows_model
from amaze.utils import rc_calls
from hutil.qt.common import qmlviews    # Houdini's own QML panels' base ▸r/houdini-qml-tabs

PANE_QML = amaze.package_file("ui", "pane", "Pane.qml")
IMAGE_PICTURE = "amazeimage"    #: image://amazeimage/<n>: the image view's picture, n counting each one
SIZE_SAVE_MS = 500    # the slider's pause before its tile size is saved
SIDEBAR_ROW_CHANGES = ("modelReset", "layoutChanged", "rowsRemoved")    # each can move the highlight off
TILE_BUTTONS = (    # the tile's buttons on its picture, by `tile_badges` ID; art in ui/tile/, "" for none
    {"name": "favourite", "role": "FavoriteRole", "equals": "", "handler": "menu_favourite",
     "art": "tile/favourite", "hover": "tile/favourite_hover", "press": "tile/favourite_on",
     "on": "tile/favourite_on",    # pressed is drawn as on
     "icons": {"role": "FavouriteIconRole", "art": "tile/favourite_icon_", "corner": "tile/favourite_corner"}},
    {"name": "execute", "role": "RendererRole", "equals": "Python", "handler": "menu_run",
     "art": "tile/run", "hover": "tile/run_hover", "press": "tile/run_press", "on": "", "icons": None},
)
TILE_MARKS = (    # how each mark of a model's `TILE_MARKS` is drawn on the tile's second line
    {"name": "open", "frames": ("QML T08", "QML T08b"), "layer": "CheckCircle", "alone": None,
     "art": "tile/open", "off": "tile/open_off"},    # grey while not open
    {"name": "running", "frames": ("QML T05", "QML T05B"), "layer": "CheckCircle", "alone": None,
     "art": "tile/running", "off": "tile/running_off"},    # green while it runs
    {"name": "comment", "frames": ("QML T23",), "layer": "message-circle",
     "alone": ("QML T24", "renderer_materialx.svg"), "art": "tile/comment", "off": ""},
    {"name": "versions", "frames": ("QML T23",), "layer": "Stack",
     "alone": ("QML T24", "renderer_materialx.svg"), "art": "tile/versions", "off": ""},
)    # alone: its right edge with nothing right of it
RUN_WAIT_LIMIT_MS = 250    # a hidden pane draws nothing: Run's snippet starts anyway after this
RENDERER_MARKS = {    # a material's renderer icon on that line, by the art its model names
    "renderer_materialx": ("QML T24", "renderer_materialx.svg", "tile/materialx"),
    "renderer_redshift": ("QML T25", "icon", "tile/redshift"),
    "renderer_octane": ("QML T26", "renderer icon", "tile/octane"),
}


class TilePictures(pictures.StatePictures):
    """`image://amazetile/...`: a tile's painted picture, painted by the shown grid's model."""

    def picture(self, key: str):
        token, named = key.split("/")[:2]
        proxy = self._state.gridModel
        model = proxy.sourceModel() if proxy is not None else None
        return model.paint_tile(named) if model is not None and "%x" % id(model) == token else None


class InfoRows(rows_model.RowsModel):
    """The info pane's rows: each fact's label, then its value."""

    COLUMNS = ("label", "value")


def badge_rows(section) -> list:
    """The section's buttons on the tile's picture: the role each reads, its arts, its place."""
    places = amazetheme.drawn_qml_buttons()
    rows = []
    for button in TILE_BUTTONS:
        if button["name"] not in section.tile_badges:
            continue
        clicks = bool(section.tile_badge_clicks)    # where False, a state shown, no hover and no click
        icons = button["icons"] and _badge_icons(button["icons"], clicks)
        rows.append(dict(places[button["name"]], name=button["name"],
                         role=grid_engine.role_name(button["role"]), equals=button["equals"],
                         art=button["art"] if clicks else "", hover=button["hover"] if clicks else "",
                         press=button["press"] if clicks else "", on=button["on"], button=clicks, icons=icons))
    return rows


def _badge_icons(icons: dict, offered: bool) -> dict:
    """A button's favourite icons as `Tile` draws them: QML T28's figures, their sizes, art and role."""
    drawn = amazetheme.drawn_favourite_icons()
    sizes = {icon["name"]: icon for row in drawn["rows"] for icon in row["icons"]}
    return dict(drawn, sizes=sizes, role=grid_engine.role_name(icons["role"]), art=icons["art"],
                corner=icons["corner"], own=locations.HEART, offered=offered)


def mark_rows() -> dict:
    """Each `tile_marks` mark by its name: its art, its drawn box, `state` if its colour is one."""
    rows = {name: dict(amazetheme.drawn_line_mark((frame,), layer), file=art)
            for name, (frame, layer, art) in RENDERER_MARKS.items()}
    for mark in TILE_MARKS:
        drawn = amazetheme.drawn_line_mark(mark["frames"], mark["layer"])
        alone = amazetheme.drawn_line_mark(mark["alone"][:1], mark["alone"][1]) if mark["alone"] else drawn
        for name, art in ((mark["name"], mark["art"]), (mark["name"] + grid_engine.MARK_OFF, mark["off"])):
            if art:
                rows[name] = dict(drawn, inset=alone["inset"], file=art, state=mark["off"] != "")
    return rows


def placed_marks(key: str) -> list:
    """A `tile_marks` key's marks right to left, each `right` px inside the picture's right edge."""
    rows, placed, right = mark_rows(), [], 0
    gap = amazetheme.drawn_mark_gap("QML T23", "message-circle", "renderer_materialx.svg")
    for name in key.split(",") if key else ():
        right += (gap if placed else rows[name]["inset"]) + rows[name]["width"]
        placed.append(dict(rows[name], right=right))    # by the edge, so a size step only moves the icons
    return placed


def list_columns(section) -> list:
    """Per column for `RowsTable`: L01's starting width, 0 where its list hides it, and if a tick."""
    shown, widths = section.shown_list_columns(), amazetheme.drawn_list()["widths"]
    return [{"width": widths[key] if key in shown else 0, "tick": key in grid_engine.GridEngine.TICK_COLUMNS}
            for key in grid_columns.KEYS]


def network_background() -> str:
    """The network editor's background as Houdini's theme sets it; headless, the measured one."""
    import hou
    ui = getattr(hou, "ui", None)    # hython has no interface, so no theme colours
    if ui is None:
        return amazetheme.GRID_BACK
    return QtGui.QColor.fromRgbF(*ui.colorFromName("GraphBackground").rgb()).name()


def drawn_strip_buttons(frame_key: str = "QML S04") -> dict:
    """For a frame's `ToolbarButton`s, by node: its figures, the art at its file's own box."""
    rows = {}
    for node, drawn in amazetheme.drawn_strip_buttons(frame_key).items():
        box, at = ui_helpers.art_box(drawn["art"]), drawn["icon_at"][node]
        rows[node] = dict(drawn, icons={node: box.width()}, icon_heights={node: box.height()},
                          icon_at={node: {"x": at["x"] + box.x(), "y": at["y"] + box.y()}})
    return rows


def drawn_tile() -> dict:
    """For `Tile` and the drag outline: the figures of T01, QML T20, QML T23, QML T27 and QML T50."""
    return dict(amazetheme.drawn_tile(), strip=amazetheme.drawn_category_strip("QML T20"),
                back=network_background(), least=amazetheme.BADGE_LEAST,
                drag=amazetheme.drawn_drag_outline(), ring=amazetheme.drawn_busy_ring())


def drawn_side_pane(drawn: dict, right_pad: str, **colours) -> dict:
    """For `SidePane`: a side pane's figures and colours, its band's ending `right_pad` in."""
    band = {key: drawn[key] for key in ("header", "pad", "segment", "segment_gap", "icon", "gap")}
    return dict(drawn, band=dict(band, right_pad=drawn[right_pad]), dim_icon=amazetheme.COMMENT_DIM_ICON_COLOR,
                dim_icon_opacity=amazetheme.COMMENT_DIM_ICON_OPACITY, dim_text_opacity=amazetheme.COMMENT_DIM_TEXT_OPACITY, **colours)


class PaneState(qmlviews.SharedState, asks.Asks):
    """The QML side of the pane's host: what the QML shows, fed by the engine, and the asks it answers."""

    toolbar: dict = {}    # frame B01's figures, which place the toolbar's parts
    strip: dict = {}    # frame S01's height and left edge, and frame S04's Refresh button
    refreshOffered: bool = False    # the shown section can read what it shows again: the strip's button
    tips: dict = {}
    words: dict = {}
    tabs: list = []    # `ui_helpers.section_tab_rows` for the engine's tabs
    currentTab: int = 0
    online: bool = False
    onlinePossible: bool = False
    onlineColor: str = amazetheme.ONLINE_ICON_COLOR
    viewMode: str = "grid"
    favouritesOnly: bool = False
    takesFavourites: bool = True
    takesComments: bool = True    # the shown section has comments, and so its toolbar button
    takesInfo: bool = True
    filterOffered: bool = False    # the Filter button has a menu here
    filterTip: str = ""    # what the Filter button narrows by, per section; online, the kind
    tileSizes: list = list(amazetheme.TILE_SIZES)
    tileSize: int = amazetheme.TILE_SIZES[1]
    tileStepped: bool = False
    searchHint: str = ""
    progressShown: bool = False
    workText: str = ""    # what the bar's work is: the strip's work label
    workStops: bool = False    # that work can be stopped: the strip shows btn_stop
    progressDone: int = 0
    progressTotal: int = 0
    progressBar: dict = amazetheme.drawn_progress()    # frame QML S03b's figures
    empty: dict = {}    # `amazetheme.drawn_empty_state`: QML E06's block, gap and side margin
    emptyHeadline: str = ""
    emptySentence: str = ""
    emptyButton: str = ""
    sidebar: dict = {}    # frame G01's figures: the sidebar's width and its colour bar
    sidebarModel: QtCore.QAbstractItemModel = None    # the shown section's sidebar rows
    sidebarSelection: QtCore.QObject = None    # this pane's one selection of them, which the engine moves
    sidebarCounts: bool = True
    tipsShown: bool = True    # Preferences' Show Tooltips: every tip in the pane and its windows reads it
    tipDelay: int = 0    # Preferences' Tooltip Delay in ms, the wait before a first tip; set with `tipsShown`
    sidebarShown: bool = True
    prefsOpen: bool = False    # the Preferences button shows its on state while the window is open
    sidebarWidth: float = 0.0    # in the pane's design px
    gridModel: QtCore.QAbstractItemModel = None    # the shown section's tiles: its sorted, filtered proxy
    gridSelection: QtCore.QObject = None    # the section's own selection of them, the engine's
    tile: dict = {}    # `drawn_tile`
    busyStep: int = 0    # the one clock of every `BusyRing`, counted only while a tile renders or waits
    badges: list = []    # `badge_rows` of the shown section
    table: dict = {}    # frame L01's figures: the header's height, the text's inset, the tick's box
    listColumns: list = []    # `list_columns` of the shown section
    sortColumn: int = -1    # the column the shown rows are sorted by, the model's own sort
    sortDescending: bool = False
    info: dict = {}    # frame N02J's figures and the info pane's colours
    sidePaneHeight: float = 0.0    # the pane below the grid: its height while not snapped, in design px
    sidePaneLeast: float = 0.0    # dragged lower than this it snaps to its header bar
    sidePaneSnapped: bool = False    # only its header bar is shown, on Info
    sidePaneShown: bool = False    # it is open, showing Comments or Info
    sidePanes: list = []    # its switch, in order: each pane's name, art, colour and tip
    infoShown: bool = False    # it is open on Info
    infoHeader: dict = {"name": "", "type": "", "dimmed": True}    # the info engine's `header`
    infoRows: QtCore.QObject = None    # an `InfoRows`
    imageViewOffered: bool = False    # the shown section has image files: the strip's image button
    imageViewReady: bool = False    # one image file is selected: the button can maximize it
    imageViewOpen: bool = False    # an image file's picture covers the grid
    imagePicture: str = ""    # that picture as an `IMAGE_PICTURE` url, "" while the file is read
    imageTurn: int = 1    # its file's rotation flag, 1 to 8: the view draws the stored picture turned
    histogram: dict = {}    # QML V01B's bands and label, V01's and V01B's buttons, V01's zoom chip
    histogramShown: bool = False    # the histogram is in the picture's place: each picture read is counted
    imageHistogram: dict = {}    # the shown file's histogram as `image_view.heights`, {} while none
    comments: dict = {}    # frame N01's figures and the Comments pane's colours
    commentsShown: bool = False    # the pane below the grid is open on Comments
    commentsHeader: dict = {"name": "", "type": "", "dimmed": True}    # the selected current row, never several
    commentGlyphs: list = []    # each to-do's glyph and click zone, in its document's px

    infoAnother = QtCore.Signal()    # another selection is shown: the info page starts at the top
    imageHomed = QtCore.Signal()    # the Home Image hotkey: the image view shows its whole picture
    gridToTop = QtCore.Signal()    # the engine's: the grid or the list shows its first row
    tileRevealed = QtCore.Signal()    # the engine's: the grid or the list shows its current row

    searchCleared = QtCore.Signal()    # the empty state's Clear Search: the QML empties its field
    keyStepped = QtCore.Signal(str, bool)    # a move by Houdini's hotkey: its name, and if Shift extends
    sidebarOpened = QtCore.Signal(QtCore.QModelIndex)    # the tree opens this folder and those above it
    sidebarRowShown = QtCore.Signal(QtCore.QModelIndex)    # the tree scrolls this row into view
    menuOffered = QtCore.Signal(QtCore.QPoint)    # the engine has a menu at a screen point: `offeredMenu`
    commentCursorMoved = QtCore.Signal(int)    # the Comments add menu's pick moved the text cursor here
    library_switching = QtCore.Signal()    # the engine's: every window this pane opened closes

    pane = None    # the engine, built by `start`
    drag = None    # the view's `drag_session`, which a press on a tile or row past the drag distance begins
    reorder = None    # the view's `SidebarReorder`, which a press on a sidebar row past it begins
    after_paint = None    # the view's `AfterPaint`, which `after_drawn` waits on
    closing_press = None    # the `ClosingPress` of the menu at the pointer, which the view notes its presses to
    os_file_icon = staticmethod(ui_helpers.os_file_icon)    # held by the shared File model

    def after_drawn(self, then) -> None:
        """`then()` once the pane's change is in Houdini's window ▸r/qml-on-screen-before-a-block."""
        if self.after_paint is None:    # no view yet: nothing is on screen to wait for
            then()
            return
        self.after_paint.wait(then)

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._tab_keys = []
        self._empty_handler = ""
        self._sidebar_selection = QtCore.QItemSelectionModel(None, self)    # Qt's tree points it at each list
        self._sidebar_selection.currentChanged.connect(self._sidebar_row_moved)
        self._rows_reselected = None    # the sidebar rows whose resets, sorts and removals reselect the grid's row
        self._sidebar_selection.modelChanged.connect(self._follow_sidebar_rows)    # after the selection's slots
        self.sidebarSelection = self._sidebar_selection
        self._prefs_window = None
        self._size_save = QtCore.QTimer(self)
        self._size_save.setSingleShot(True)
        self._size_save.setInterval(SIZE_SAVE_MS)
        self._size_save.timeout.connect(self._save_prefs)
        self._key_pause = QtCore.QTimer(self)    # the arrow keys' pause
        self._key_pause.setSingleShot(True)
        self._key_pause.setInterval(pane_sidebar.KEY_PAUSE_MS)
        self._key_pause.timeout.connect(self._show_key_choice)
        self._key_start = QtCore.QPersistentModelIndex()    # the current row when the keys began
        self._app_moves_row = False    # the app is moving the sidebar's current row: no choice
        self._reveal = ""    # a File folder highlighted once the walks have given it a row
        self._rows_followed = None
        self._grid_anchor = QtCore.QPersistentModelIndex()    # where a Shift click's span starts
        self._menu = None    # the open menu's engine, which runs its picked row
        self._after_menu = None    # what the open menu puts back once it has closed, picked or not
        self._offer = None    # the engine's menu waiting for the QML to open it: (choice, then)
        self.closing_press = ClosingPress(self)
        self.tile = drawn_tile()
        self._busy_clock = QtCore.QTimer(self)
        self._busy_clock.setInterval(round(1000 / self.tile["ring"]["rate"]))
        self._busy_clock.timeout.connect(self._step_busy_rings)
        renders.tiles.changed.connect(self._run_busy_clock)
        self._run_busy_clock()    # a render may be going on as the pane opens
        self.table = amazetheme.drawn_list()
        tabs = amazetheme.drawn_tabs()
        self.toolbar = dict(amazetheme.drawn_toolbar(), end_gap=amazetheme.TOOLBAR_SEARCH_END_GAP,
                            side_pane_turn=amazetheme.SIDE_PANE_ART_TURN)
        buttons = drawn_strip_buttons()
        self.strip = {"height": tabs["height"], "left": tabs["left"], "tab_gap": amazetheme.STRIP_TAB_GAP,
                      "line": amazetheme.STRIP_LINE_WEIGHT, "refresh": buttons["btn_refresh"],
                      "image": dict(buttons["btn_image_view"], art_on=amazetheme.drawn_strip_buttons(
                          "QML S04B")["btn_image_view"]["art"]),    # S04B's art while an image is maximized
                      "stop": drawn_strip_buttons("QML S03")["btn_stop"],
                      "work": amazetheme.drawn_work_label()}
        self.empty = amazetheme.drawn_empty_state()
        self.histogram = dict(amazetheme.drawn_histogram(), open=drawn_strip_buttons("QML V01")["btn_histogram"],
                              close=drawn_strip_buttons("QML V01B")["btn_histogram_close"],
                              zoom=amazetheme.drawn_zoom_chip())
        self.tips = {"online": tooltips.PANEL_ONLINE, "favourites": tooltips.PANEL_FAVORITES,
                     "viewMode": tooltips.PANEL_VIEW_MODE, "viewMenu": tooltips.PANEL_VIEW_MENU,
                     "prefs": tooltips.PANEL_PREFERENCES, "refresh": tooltips.PANEL_REFRESH,
                     "stop": tooltips.PANEL_STOP,
                     "maximizeImage": tooltips.PANEL_IMAGE_MAXIMIZE,
                     "minimizeImage": tooltips.PANEL_IMAGE_MINIMIZE,
                     "showHistogram": tooltips.PANEL_HISTOGRAM_SHOW, "hideHistogram": tooltips.PANEL_HISTOGRAM_HIDE,
                     "tileSize": tooltips.PANEL_TILE_SIZE, "tileSizeList": tooltips.PANEL_TILE_SIZE_LIST,
                     "search": tooltips.PANEL_SEARCH, "sidebar": tooltips.PANEL_CATEGORIES,
                     "sidePane": tooltips.PANEL_SIDE_PANE, "addToComment": tooltips.NOTES_ADD_TODO}
        self.words = {"search": "Search", "writeComment": amazetheme.COMMENT_PLACEHOLDER}
        self.sidebar = amazetheme.drawn_sidebar()
        self.info = drawn_side_pane(amazetheme.drawn_info(), "pad", color=amazetheme.INFO_ICON_COLOR)
        panes = {"comments": ("icon_comments.svg", amazetheme.COMMENT_ICON_COLOR, tooltips.PANEL_COMMENTS),
                 "info": ("icon_info.svg", amazetheme.INFO_ICON_COLOR, tooltips.PANEL_INFO)}
        self._side_panes = [dict(zip(("name", "icon", "color", "tip"), (name,) + panes[name]))
                            for name in prefs_persistence.SIDE_PANES]
        self.sidePaneLeast = self.info["header"] + amazetheme.SIDE_PANE_LEAST_ROWS * self.info["row"]
        self.comments = drawn_side_pane(
            amazetheme.drawn_comments(), "chip_pad", color=amazetheme.COMMENT_ICON_COLOR,
            open=amazetheme.COMMENT_OPEN_COLOR, done=amazetheme.COMMENT_DONE_COLOR,
            dim_add=amazetheme.COMMENT_DIM_ADD_COLOR)
        self.infoRows = InfoRows(self)
        self._on_screen = False    # the view is shown: only then are the side panes open
        self._comment_editor = None    # (the QML editor's QQuickTextDocument, its CommentDocument)

    def start(self) -> None:
        """Build this pane's engine, follow it, and open the library; Qt deletes the engine with this."""
        pane = self.pane = pane_mod.Pane(self, self)
        pane.tabs_changed.connect(self._show_tabs)
        pane.context_bound.connect(self._use_sidebar_rows)
        pane.context_bound.connect(self._show_grid)
        pane.grid_reordered.connect(self._show_sort)    # sorted here, or in another pane on the same model
        pane.grid_to_top.connect(self.gridToTop)
        pane.asset_shown.connect(self._follow_shown_asset)
        pane.context_shown.connect(self._show_context)
        pane.online_changed.connect(self._show_online)
        pane.sidebar_highlight.connect(self._highlight_sidebar_row)
        pane.sidebar_reveal.connect(self._reveal_folder)
        pane.library_shown.connect(self._show_settings)
        pane.library_switched.connect(self._show_settings)
        pane.library_switching.connect(self.library_switching)
        pane.library_updated.connect(self._refresh_open_prefs)
        pane.work_shown.connect(self._show_work)
        pane.empty_changed.connect(self._show_empty)
        pane.filter_changed.connect(self._show_filter)
        pane.info.changed.connect(self._show_info)
        pane.info.another.connect(self.infoAnother)
        pane.image_view.changed.connect(self._show_image_view)
        pane.image_view.picture_changed.connect(self._show_image_picture)
        pane.image_view.histogram_changed.connect(self._show_histogram)
        pane.comments.changed.connect(self._show_comments)
        pane.comments.cursor_moved.connect(self.commentCursorMoved)
        self._use_comment_document()
        self._show_tabs()
        self._show_settings()
        self._show_info()
        self._show_comments()
        pane.library.start()

    def _step_busy_rings(self) -> None:
        self.busyStep += 1

    def _run_busy_clock(self, _changed=None) -> None:
        """The clock of the rings runs while any tile renders or waits."""
        if not renders.tiles.going():
            self._busy_clock.stop()
        elif not self._busy_clock.isActive():
            self._busy_clock.start()

    def _show_tabs(self) -> None:
        segments = self.pane.tabs()
        self._tab_keys = [key for key, _label in segments]
        self.tabs = ui_helpers.section_tab_rows(segments)
        self.currentTab = self._tab_keys.index(self.pane.current_tab())

    def _use_sidebar_rows(self, section) -> None:
        """The section's sidebar rows on the tree, and the one selection of them to the engine."""
        listed = getattr(self.pane, section.sidebar_attr, None) if section.sidebar_attr else None
        if listed is None:
            return
        self._key_pause.stop()    # the keys' row was the other section's
        self._sidebar_selection.clear()    # the old rows unmarked while the tree still shows them
        self.sidebarModel = listed    # Qt's tree points the selection at these rows as it takes them
        self.pane.sidebar.use_selection(self._sidebar_selection)
        self._reveal = ""
        if self._rows_followed is not listed:    # a reveal waits for rows the walks insert
            pane_connections.move((("rowsInserted", self._reveal_step),), self._rows_followed, listed)
            self._rows_followed = listed

    def _show_grid(self, section) -> None:
        """The section's tiles, its own selection of them and its badges, bound to the grid."""
        proxy = getattr(self.pane, section.proxy_attr, None) if section.proxy_attr else None
        self._grid_anchor = QtCore.QPersistentModelIndex()
        self.badges = badge_rows(section)
        self.listColumns = list_columns(section)
        self._show_rows("grid", proxy, section.grid_selection_model() if proxy is not None else None)
        self._show_sort()

    def _show_sort(self) -> None:
        """The heading the shown rows are sorted by and its direction, read off the model's own sort."""
        model = self.gridModel.sourceModel() if self.gridModel is not None else None
        sorted_here = isinstance(model, grid_engine.GridEngine)
        self.sortColumn = model.sort_column() if sorted_here else -1
        self.sortDescending = sorted_here and model.sort_order() == grid_engine.DESCENDING

    @QtCore.Slot(str, result="QVariantList")
    def placedMarks(self, key: str) -> list:
        """`placed_marks` for the grid, which asks once for each key it meets."""
        return placed_marks(key)

    def _show_rows(self, view: str, rows, selection) -> None:
        """A view's rows, then its selection: Qt's view points any selection it holds at its rows."""
        setattr(self, view + "Selection", None)
        setattr(self, view + "Model", rows)
        setattr(self, view + "Selection", selection)

    def _highlight_sidebar_row(self, index) -> None:
        """The app's move: the row is current, selected and in view, and nothing is chosen."""
        if self._sidebar_selection is not None and index.model() is self._sidebar_selection.model():
            flag = QtCore.QItemSelectionModel.SelectionFlag
            self._app_moves_row = True
            try:
                self._sidebar_selection.setCurrentIndex(index, flag.ClearAndSelect | flag.Rows)
            finally:
                self._app_moves_row = False
            self.sidebarRowShown.emit(index)    # Qt's tree scrolls for its own key moves only

    def _reveal_folder(self, path: str) -> None:
        """Open the folders down to `path` as the walks give them rows, then highlight it; File only."""
        self._reveal = path
        self._reveal_step()

    def _reveal_step(self, *_rows) -> None:
        model, path = self.pane.sidebar.model, self._reveal
        if not path or model is None or not hasattr(model, "key_above"):
            return
        found = model.index_of(path)
        if found.isValid():
            self._reveal = ""
            index = found.parent()
        else:    # the deepest folder above it that has a row: opening it reads the next one
            key = model.key_above(path.rstrip("/"))
            while key and not model.index_of(key).isValid():
                key = model.key_above(key)
            index = model.index_of(key) if key else QtCore.QModelIndex()
        if index.isValid():
            self.sidebarOpened.emit(index)
        if found.isValid():    # after its folders open: only then is it a row the tree can scroll to
            self.pane.sidebar.highlight(found)    # the app's move: the folder is browsed already

    def _show_context(self, context) -> None:
        """The shown context's tab and what its toolbar offers."""
        self.currentTab = self._tab_keys.index(self.pane.current_tab())
        self.takesFavourites = bool(getattr(context, "takes_favourites", True))
        self.takesComments = bool(getattr(context, "takes_comments", True))
        self.takesInfo = bool(getattr(context, "takes_info", True))
        self.refreshOffered = bool(getattr(context, "offers_refresh", False))
        self.imageViewOffered = bool(getattr(context, "offers_image_view", False))
        self.searchHint = getattr(context, "search_hint", "")
        self._show_filter()

    def _show_filter(self) -> None:
        """Whether the Filter button opens a menu here, and its tip: the section's, or online the kind's."""
        toolbar = self.pane.toolbar_menus
        self.filterOffered = toolbar.filter_offered()
        context = self.pane.active_section()
        self.filterTip = (tooltips.PANEL_KIND_FILTER if toolbar.kinds_shown()
                          else getattr(context, "filter_tooltip", ""))

    def _show_online(self) -> None:
        self.online = self.pane.is_online()
        self.onlinePossible = getattr(self.pane, "matx_online_model", None) is not None

    def _show_settings(self) -> None:
        prefs = self.pane.prefs
        self.viewMode = prefs.view_mode
        self.tileStepped = bool(prefs.step_size)
        self.tileSize = self.pane.tile_size("grid")    # the list shows no pictures: no list size
        self.sidebarShown = bool(prefs.show_categories)
        self.sidebarCounts = bool(prefs.sidebar_counts)
        self.tipsShown = bool(prefs.show_tooltips)
        self.tipDelay = prefs.tooltip_delay
        drawn = self.sidebar["width"]    # the last dragged width, never wider than drawn
        self.sidebarWidth = min(prefs.sidebar_width / self.uiScale, drawn) if prefs.sidebar_width else drawn
        self.sidePaneHeight = (prefs.side_pane_height / self.uiScale if prefs.side_pane_height
                               else self.comments["height"])    # the drawn height at the start
        self._show_side_pane_state()

    def _show_side_pane_state(self) -> None:
        """The saved state of the pane below the grid: open, snapped, its pane; only a shown one reads."""
        prefs = self.pane.prefs
        self.sidePaneShown = bool(prefs.show_side_pane)
        self.sidePaneSnapped = bool(prefs.side_pane_snapped)
        shows = "info" if self.sidePaneSnapped else prefs.side_pane    # the bar alone is Info's
        self.sidePanes = [row for row in self._side_panes if not self.sidePaneSnapped or row["name"] == shows]
        self.infoShown = self.sidePaneShown and shows == "info"
        self.commentsShown = self.sidePaneShown and shows == "comments"
        self._open_side_panes()

    def _show_info(self) -> None:
        """The info engine's header and rows."""
        info = self.pane.info
        self.infoHeader = info.header()
        rows = [{"label": str(label), "value": str(value)} for label, value in info.rows()]
        if rows != self.infoRows.rows:
            self.infoRows.fill(rows)

    def _show_image_picture(self) -> None:
        self.imageTurn = self.pane.image_view.turn()    # first: the picture is fitted in its turned shape
        self.imagePicture = pictures.url(IMAGE_PICTURE, self.pane.image_view.picture())

    def _show_image_view(self) -> None:
        """Whether the strip's image button can maximize an image, and whether one is maximized."""
        view = self.pane.image_view
        self.imageViewReady, self.imageViewOpen = view.offered(), view.is_open()

    def _open_side_panes(self) -> None:
        """A side pane follows the selection only while it is shown and the view is on screen."""
        self.pane.info.set_open(self.infoShown and self._on_screen, header_only=self.sidePaneSnapped)
        self.pane.comments.set_open(self.commentsShown and self._on_screen)

    def set_on_screen(self, shown: bool) -> None:
        self._on_screen = bool(shown)
        self._open_side_panes()

    def _show_comments(self) -> None:
        """The Comments engine's header."""
        self.commentsHeader = self.pane.comments.header()

    def _show_glyphs(self, *_args) -> None:
        """Each to-do's glyph where its block is laid out now; the QML redraws only on a change."""
        glyphs = [{"block": glyph["block"], "done": glyph["done"], "x": glyph["x"], "y": glyph["y"],
                   "side": glyph["side"], "top": glyph["zone"].top(), "right": glyph["zone"].right(),
                   "height": glyph["zone"].height()}
                  for glyph in self._comment_editor[1].glyphs()] if self._comment_editor else []
        if glyphs != self.commentGlyphs:
            self.commentGlyphs = glyphs

    @QtCore.Slot(QtCore.QObject)
    def useCommentEditor(self, edit) -> None:
        """The Comments pane's TextArea: its document is the engine's to load, edit and save."""
        text = edit.property("textDocument")    # kept: its document goes with it
        document = comment_document.CommentDocument(text.textDocument(), room=lambda: edit.width())
        self._comment_editor = (text, document)
        document.states_changed.connect(self._show_glyphs)
        document.document.documentLayout().update.connect(self._show_glyphs)
        self._use_comment_document()

    def _use_comment_document(self) -> None:
        """The engine takes the editor's document once both exist: the QML is made before the engine."""
        if self.pane is not None and self._comment_editor:
            self.pane.comments.use_document(self._comment_editor[1])

    @QtCore.Slot(int, int, int, result=int)
    def commentKey(self, key: int, position: int, anchor: int) -> int:
        """A key in the comment: the engine's new cursor position, -1 when the key is the editor's."""
        if not self._comment_editor:
            return -1
        return self._comment_editor[1].key(key, position, anchor)

    @QtCore.Slot(int, int, result=int)
    def pasteIntoComment(self, position: int, anchor: int) -> int:
        """The clipboard's text, plain, over the selection; the new cursor position."""
        if not self._comment_editor:
            return -1
        data = QtGui.QGuiApplication.clipboard().mimeData()
        return self._comment_editor[1].insert_text(position, anchor, data.text() if data is not None else "")

    @QtCore.Slot(int)
    def toggleComment(self, block: int) -> None:
        if self._comment_editor:
            self._comment_editor[1].toggle(block)

    @QtCore.Slot(int, result="QVariantList")
    def commentMenu(self, position: int) -> list:
        """The Comments add menu's rows, adding at text cursor `position`; `pickMenu` runs the one picked."""
        self._menu = self.pane.comments.add_menu(position, host=self)
        return self._menu.rows[0].get("rows", [])

    def _show_work(self, kind, done: int, total: int) -> None:
        """The engine's `work_shown`: the bar, its work label and btn_stop, from the kind it shows."""
        self.progressDone, self.progressTotal = done, total
        self.workText = kind.text if kind is not None else ""
        self.workStops = kind is not None and kind.stop is not None
        self.progressShown = kind is not None

    def _show_empty(self) -> None:
        """The engine's empty state, its button only where this host has the handler it names."""
        blank, detail = self.pane.empty_state.verdict()
        headline, sentence, label, handler = (
            self.pane.empty_state.words(blank, detail) if blank else ("", "", "", ""))
        self._empty_handler = handler if callable(getattr(self, handler or "", None)) else ""
        self.emptyHeadline, self.emptySentence = headline, sentence
        self.emptyButton = label if self._empty_handler else ""

    @QtCore.Slot(int)
    def chooseTab(self, index: int) -> None:
        if 0 <= index < len(self._tab_keys) and self._tab_keys[index] != self.pane.current_tab():
            self.pane.choose_tab(self._tab_keys[index])

    def _follow_sidebar_rows(self, rows) -> None:
        """Follow the sidebar's rows now shown, in place of the rows followed before."""
        pane_connections.move([(name, self._reselect_sidebar_row) for name in SIDEBAR_ROW_CHANGES],
                              self._rows_reselected, rows)
        self._rows_reselected = rows

    def _reselect_sidebar_row(self, *_change) -> None:
        """The rows were reset, sorted or cut, maybe by another pane: the grid's row is highlighted."""
        self.pane.sidebar.reselect()

    def _sidebar_row_moved(self, current, _previous) -> None:
        """Qt's tree moved the current row for the user's click: the grid shows it at once."""
        if self._app_moves_row or not current.isValid() or self._key_pause.isActive():
            return    # the app's move chooses nothing; a key's row is shown once the keys pause
        self._reveal = ""    # the user's row, not the one the app was opening the folders to
        self.pane.sidebar.show_row(current)

    @QtCore.Slot()
    def stepSidebar(self) -> None:
        """An arrow key in the sidebar: the row Qt's keys stop on is shown once they pause, if it moved."""
        if not self._key_pause.isActive():
            current = self.pane.sidebar.current()
            self._key_start = QtCore.QPersistentModelIndex(current if current is not None
                                                           else QtCore.QModelIndex())
        self._key_pause.start()

    def _show_key_choice(self) -> None:
        current = self.pane.sidebar.current()
        if current is not None and current != QtCore.QModelIndex(self._key_start):
            self._reveal = ""
            self.pane.sidebar.show_row(current)

    @QtCore.Slot(int, int)
    def clickTile(self, row: int, modifiers: int) -> None:
        """The user's click on tile or row `row`, -1 for none, as Qt's views take it; Ctrl/Cmd, Shift."""
        self._choose(row, modifiers)
        self.pane.info.refresh()    # a click on the selected tile shows its facts as they are now

    @QtCore.Slot(int, int)
    def keyTile(self, row: int, modifiers: int) -> None:
        """The user's move by key landing on `row`, as Qt's views take it; Shift or no modifier."""
        self._choose(row, modifiers)

    def run_key(self, name: str, extend: bool) -> None:
        """An Amaze hotkey: select all and a side pane here; a move goes to the shown grid or list."""
        if name in (pane for pane, _label, _key in hotkeys.PANES):
            self._key_side_pane(name)
        elif name == hotkeys.HOME_IMAGE:
            self.imageHomed.emit()    # heard only by an open image view
        elif name == hotkeys.MAXIMIZE_IMAGE:
            self.toggleImageView()
        elif self.imageViewOpen:    # the grid is covered: Left and Right choose another image file
            step = 0 if extend else hotkeys.IMAGE_STEPS.get(name, 0)
            row = self.pane.image_view.row_after(step) if step else -1
            if row >= 0:
                self.keyTile(row, 0)
        elif name == hotkeys.SELECT_ALL:
            self.selectAllTiles()
        else:
            self.keyStepped.emit(name, extend)

    def _key_side_pane(self, pane: str) -> None:
        """I or C: that pane opened below the grid, or closed when it shows; nothing where it is off."""
        takes = self.takesInfo if pane == "info" else self.takesComments
        if takes:
            shown = self.infoShown if pane == "info" else self.commentsShown
            self._show_side_pane(not shown, pane)

    def selectAllTiles(self) -> None:
        """Ctrl/Cmd+A: every row of the shown section, as Qt's views select all."""
        rows = self.gridModel.rowCount() if self.gridModel is not None else 0
        if self.gridSelection is not None and rows:
            flag = QtCore.QItemSelectionModel.SelectionFlag
            self.gridSelection.select(QtCore.QItemSelection(self.gridModel.index(0, 0), self.gridModel.index(rows - 1, 0)),
                                      flag.Select | flag.Rows)

    def _choose(self, row: int, modifiers: int) -> None:
        """Qt's extended selection: Shift spans from the anchor; Ctrl/Cmd toggles."""
        selection = self.gridSelection
        if selection is None or self.gridModel is None:
            return
        flag = QtCore.QItemSelectionModel.SelectionFlag
        keys = QtCore.Qt.KeyboardModifier(modifiers)
        span, toggle = keys & QtCore.Qt.KeyboardModifier.ShiftModifier, keys & QtCore.Qt.KeyboardModifier.ControlModifier
        index = self.gridModel.index(row, 0) if row >= 0 else QtCore.QModelIndex()
        if not index.isValid():
            if not (span or toggle):
                selection.clearSelection()
            return
        if span:    # current first, as Qt's views do, so the selection's change finds it current
            anchor = QtCore.QModelIndex(self._grid_anchor)
            selection.setCurrentIndex(index, flag.NoUpdate)
            selection.select(QtCore.QItemSelection(anchor if anchor.isValid() else index, index),
                             flag.SelectCurrent | flag.Rows)
            return
        selection.setCurrentIndex(index, (flag.Toggle if toggle else flag.ClearAndSelect) | flag.Rows)
        self._grid_anchor = QtCore.QPersistentModelIndex(index)

    @QtCore.Slot(int)
    def doubleClickTile(self, row: int) -> None:
        """The user's double-click on tile or row `row`: the pane engine runs it."""
        if self.gridModel is not None and row >= 0:
            self.pane.double_click(self.gridModel.index(row, 0))

    @QtCore.Slot(int, int)
    @debug.guarded("PaneState.dragTile")
    def dragTile(self, row: int, modifiers: int) -> None:
        """A press on tile or row `row` moved past the drag distance: the drag out of the pane begins."""
        key = self.pane.current_section
        index = self.gridModel.index(row, 0) if self.gridModel is not None and row >= 0 else QtCore.QModelIndex()
        if (self.drag is None or self.drag.running or not index.isValid()
                or not drag_session.drags(self.pane, key, index)):
            return
        if self.gridSelection is not None and not self.gridSelection.isSelected(index):
            self._choose(row, modifiers)    # as Qt's views select an unselected row at its press
        carried = [each for each in self.pane.active_section().grid_selection()
                   if drag_session.drags(self.pane, key, each)]    # a selected location's tile stays
        folders = [folder for folder in map(self.pane.active_section().folder_on_disk, carried) if folder]
        self.drag.begin(self.pane, key, index, index.data(QtCore.Qt.ItemDataRole.DisplayRole) or "",
                        drop_rows=DropRows(self.drag.source, many=len(carried) > 1, folders=folders))

    @QtCore.Slot(QtCore.QModelIndex)
    def dragSidebarRow(self, index: QtCore.QModelIndex) -> None:
        """A sidebar row dragged: a subfolder to another folder on disk, any other row between rows."""
        if self.reorder is None or self.drag is None or self.drag.running or not index.isValid():
            return
        folder = self.pane.active_section().folder_on_disk(index)
        if not folder:
            self.reorder.begin(index)
            return
        self.drag.begin(self.pane, self.pane.current_section, index,
                        index.data(QtCore.Qt.ItemDataRole.DisplayRole) or "",
                        drop_rows=DropRows(self.drag.source, folders=[folder]), paths=[folder])

    @QtCore.Slot(int, result="QVariantList")
    def tileMenu(self, row: int) -> list:
        """The rows of the right-click menu on tile or row `row`; as in Qt's views, it selects it first."""
        context = self.pane.active_section()
        if context is None or not context.GRID_MENU or self.gridModel is None or self.gridSelection is None:
            return []
        index = self.gridModel.index(row, 0) if row >= 0 else QtCore.QModelIndex()
        if not index.isValid() or not self.gridSelection.isSelected(index):
            self._choose(row, 0)
        indexes = context.grid_selection()
        current = index if index.isValid() and index in indexes else (indexes[0] if indexes else None)
        entries, indexes, current = context.tile_menu(indexes, current)
        self._menu = menus.Menu(context, entries, indexes, current, host=self)
        return self._menu.rows

    @QtCore.Slot(QtCore.QModelIndex, result="QVariantList")
    def sidebarMenu(self, index: QtCore.QModelIndex) -> list:
        """The sidebar's right-click menu on row `index`; the row shown comes back once it closes."""
        context = self.pane.active_section()
        entries = getattr(context, "SIDEBAR_MENU", ()) if context is not None else ()
        if not entries or self._sidebar_selection is None:
            return []
        if index.isValid() and not self._sidebar_selection.isSelected(index):
            self.pane.sidebar.highlight(index)    # as Qt's list moves its highlight on a right press
        indexes = context.sidebar_selection()
        current = index if index.isValid() and index in indexes else (indexes[0] if indexes else None)
        self._menu = menus.Menu(context, entries, indexes, current, host=self)
        self._after_menu = context.reselect_sidebar_row    # the section's own put-back
        return self._menu.rows

    @QtCore.Slot()
    @debug.guarded("PaneState.menuClosed")
    def menuClosed(self) -> None:
        """The open menu closed, after its pick if any: what it moved is put back."""
        debug.ledger("menu", "closed")
        after, self._after_menu = self._after_menu, None
        self._menu = None
        if after is not None:
            after()

    @QtCore.Slot(str, result="QVariantList")
    def toolbarMenu(self, name: str) -> list:
        """The rows of a toolbar button's menu, "view" or "filter"; `pickMenu` runs the one picked."""
        self._menu = self.pane.toolbar_menus.menu(name, host=self)
        return self._menu.rows[0].get("rows", [])

    @QtCore.Slot(QtCore.QObject, QtCore.QObject)
    def menuShown(self, window, menu) -> None:
        """A window of `menu`, its own or a submenu's, is on screen: a press outside the menu ends there."""
        self.closing_press.watch(window, menu)

    @QtCore.Slot(float, float, float, float)
    def menuOpened(self, x: float, y: float, width: float, height: float) -> None:
        """A menu is on screen: the screen point it was asked for and its size, in the debug log."""
        debug.ledger("menu", "opened", x=round(x), y=round(y), width=round(width), height=round(height))

    @QtCore.Slot(str)
    def pickMenu(self, key: str) -> None:
        """The picked row of the open menu: the engine runs it on the rows still there."""
        debug.ledger("menu", "picked", key=key)
        menu, self._menu = self._menu, None
        if menu is not None:
            menu.run(key)

    def ask_drop_choice(self, labels: list, then, at) -> None:
        """A menu at `at`, not waited on: once it closes, `then` gets the place picked, or None."""
        self._offer = (menus.Choice(labels), then)
        self.menuOffered.emit(at)

    @QtCore.Slot(result="QVariantList")
    def offeredMenu(self) -> list:
        """The rows of the menu `menuOffered` announced, once any open menu has closed; [] for none."""
        if self._offer is None:
            return []
        (choice, then), self._offer = self._offer, None
        self._menu, self._after_menu = choice.menu(host=self), lambda: then(choice.place)
        return self._menu.rows[0].get("rows", [])

    def ask_name(self, title: str, default: str, then) -> None:
        """The Name window, not modal: `then` gets the name, "" for a cleared field, None for Cancel."""
        name_window.ask(self, title, default, then)

    def ask_format(self, title: str, choices, current: str, then) -> None:
        """The Format window, not modal: `then` gets the key picked, None for Cancel."""
        format_window.ask(self, title, choices, current, then)

    def open_versions(self, name: str, listed: list, active: int, then) -> None:
        """The Versions window, not modal: `then` gets the version picked on Select or Delete."""
        versions_window.ask(self, name, listed, active, then)

    def open_save(self, question, then) -> None:
        """The Save window, not modal: `then` gets a SaveAnswer on OK, None for Cancel."""
        save_window.ask(self, question, then)

    def open_code(self, question, apply) -> None:
        """The code window, not modal: each Apply hands `apply` a CodeAnswer; a close hands on nothing."""
        code_window.ask(self, question, apply)

    def open_customize(self, question, apply) -> None:
        """Customize, not modal: Apply and Accept hand `apply` a CustomizeAnswer; a close, nothing."""
        customize_window.ask(self, question, apply)

    def ask_colour(self, start: str, then) -> None:
        """Houdini's colour picker, through `pick_color`: `then` gets "#rrggbb", None for Cancel."""
        chosen = ui_helpers.pick_color(start)
        then(chosen.name() if chosen is not None else None)

    @QtCore.Slot(int)
    def sortList(self, column: int) -> None:
        """A heading's click: the proxy's own sort, by Qt's header rule; the same heading reverses it."""
        model = self.gridModel.sourceModel() if self.gridModel is not None else None
        if not isinstance(model, grid_engine.GridEngine):
            return
        again = column == model.sort_column() and model.sort_order() == grid_engine.ASCENDING
        self.gridModel.sort(column, grid_engine.DESCENDING if again else grid_engine.ASCENDING)
        self._show_sort()

    @QtCore.Slot(QtGui.QColor, result=QtGui.QColor)
    def listInk(self, colour) -> QtGui.QColor:
        """A cell's own colour, Category's, made readable on Houdini's list ground as the widget list's."""
        ground = QtGui.QColor(self.theme.viewSurface)    # the palette base of Houdini's widget lists
        return theme.readable_on(QtGui.QColor(colour), ground)

    @QtCore.Slot(int, str)
    def clickBadge(self, row: int, name: str, icon: str = "") -> None:
        """The user's click on a tile's badge, or `icon` picked from it: its handler, by the engine's rule."""
        handler = next((button["handler"] for button in TILE_BUTTONS if button["name"] == name), "")
        if handler and self.gridModel is not None:
            self.pane.assets.click_badge(handler, self.gridModel.index(row, 0), icon or None)

    @QtCore.Slot(int, str, str)
    def pickBadgeIcon(self, row: int, name: str, icon: str) -> None:
        """The favourite icon `icon` picked over tile `row`'s button `name`."""
        debug.ledger("menu", "favourite icon picked", row=row, icon=icon)
        self.clickBadge(row, name, icon)

    @QtCore.Slot(int)
    def badgeIconsOpened(self, row: int) -> None:
        """The favourite icons opened over tile `row`."""
        debug.ledger("menu", "favourite icons opened", row=row)

    @QtCore.Slot(bool)
    def showSidebar(self, on: bool) -> None:
        """The toolbar's sidebar button: shown or hidden, and remembered."""
        self.pane.prefs.show_categories = bool(on)
        self.pane.prefs.save()
        self.sidebarShown = bool(on)

    @QtCore.Slot(float)
    def keepSidebarWidth(self, width: float) -> None:
        """A drag of the split ended: the width is kept in scaled px."""
        if width <= 0:
            return    # a sidebar dragged shut keeps the width it had
        self.pane.prefs.sidebar_width = int(round(width * self.uiScale))
        self.pane.prefs.save()
        self.sidebarWidth = width

    @QtCore.Slot(bool)
    def showSidePane(self, on: bool) -> None:
        """The toolbar's button: the pane below the grid opened as it was last, or closed."""
        self._show_side_pane(on)

    @QtCore.Slot(str)
    def showInSidePane(self, pane: str) -> None:
        """The switch in the header band: the pane opened on `pane`, comments or info, and remembered."""
        self._show_side_pane(True, pane)

    def _show_side_pane(self, on: bool, pane: str = "") -> None:
        """Open or close the pane below the grid, on `pane` when one is named, and remember it."""
        prefs = self.pane.prefs
        if on and pane == "comments":    # the header bar alone cannot show them
            prefs.side_pane_snapped = False
        self.pane.show_side_pane(on, "" if prefs.side_pane_snapped else pane)    # snapped: the pane before it stays
        self._show_side_pane_state()

    @QtCore.Slot(bool)
    def snapSidePane(self, on: bool) -> None:
        """During a drag of the divider: the pane snapped to its header bar, or open again as before."""
        if on != self.sidePaneSnapped:
            self.pane.prefs.side_pane_snapped = on
            self._show_side_pane_state()

    @QtCore.Slot(float)
    def keepSidePane(self, height: float) -> None:
        """A drag of the divider ended: the height in scaled px, unless it snapped, and which it did."""
        if not self.sidePaneSnapped:
            height = max(height, self.sidePaneLeast)
            self.pane.prefs.side_pane_height = int(round(height * self.uiScale))
            self.sidePaneHeight = height
        self.pane.prefs.save()

    @QtCore.Slot(bool)
    def setOnline(self, on: bool) -> None:
        if on:
            self.pane.enter_online()
        else:
            self.pane.leave_online()

    @QtCore.Slot(str)
    def setViewMode(self, mode: str) -> None:
        self.pane.set_view_mode(mode)
        self._show_settings()

    @QtCore.Slot(bool)
    def showFavouritesOnly(self, on: bool) -> None:
        self.pane.show_favourites_only(on)
        self.favouritesOnly = self.pane.favourites_only

    @QtCore.Slot(int)
    def setTileSize(self, size: int) -> None:
        """The slider moved: the grid's tile size, saved once the slider rests."""
        self.pane.prefs.thumbsize = int(size)
        self.tileSize = self.pane.tile_size("grid")
        self._size_save.start()

    def save_size(self) -> None:
        """Save now a tile size the slider set and the pause has not saved yet."""
        if self._size_save.isActive():
            self._size_save.stop()
            self._save_prefs()

    def _save_prefs(self) -> None:
        self.pane.prefs.save()

    @QtCore.Slot(str)
    def typeSearch(self, text: str) -> None:
        self.pane.type_search(text)

    @QtCore.Slot()
    def showPrefs(self) -> None:
        self.show_prefs()

    @QtCore.Slot()
    def cancelWork(self) -> None:
        self.pane.cancel_work()

    @QtCore.Slot()
    def refreshSection(self) -> None:
        """The strip's Refresh button: the shown section reads what it shows again."""
        section = self.pane.active_section()
        debug.event("section", "refresh pressed", section=section.key)
        section.refresh_shown()

    @QtCore.Slot()
    def toggleImageView(self) -> None:
        """The strip's image button and G: the selected image file over the grid, or the grid again."""
        debug.event("section", "image view toggled", maximized=self.imageViewOpen)
        self.pane.image_view.toggle()

    @QtCore.Slot()
    def toggleHistogram(self) -> None:
        """The image view's histogram button and its close button: the histogram or the picture shown."""
        view = self.pane.image_view
        view.count(not view.counting())
        self.histogramShown = view.counting()    # the engine's flag, as `imageViewOpen` reads `is_open()`
        debug.event("section", "histogram toggled", shown=self.histogramShown)

    def _show_histogram(self) -> None:
        self.imageHistogram = image_view.heights(self.pane.image_view.histogram())

    @QtCore.Slot()
    def pressEmptyButton(self) -> None:
        if self._empty_handler:
            getattr(self, self._empty_handler)()

    def clear_filter_box(self) -> None:
        """The empty state's Clear Search: the QML's field is emptied, which filters."""
        self.searchCleared.emit()

    def _follow_shown_asset(self) -> None:
        """The engine cleared every filter for one tile: the field and the heart follow, the tile in view."""
        self.clear_filter_box()
        self.favouritesOnly = self.pane.favourites_only
        self.tileRevealed.emit()

    def clear_favourites_filter(self) -> None:
        """The empty state's Show All."""
        self.showFavouritesOnly(False)

    def locate_unreadable_folder(self) -> None:
        """The empty state's Locate: the folder it names is re-pointed."""
        self.pane.files.locate_unreadable(self.pane.empty_state.unreadable_folder())

    def show_prefs(self, page: str = "") -> None:
        """Preferences, one window per pane; a second open raises it."""
        from amaze.dialogs import prefs_window
        self.save_size()
        window = self._prefs_window
        try:
            open_now = window is not None and window.isVisible()
        except RuntimeError:    # closed: the window deleted itself, as Houdini's does
            open_now = False
        if not open_now:
            window = self._prefs_window = prefs_window.AmazePrefsWindow(self.pane.prefs, pane=self.pane)
            window.sharedState().applied.connect(self._apply_preferences)    # Apply, and Accept: once
            window.closed.connect(self._prefs_closed)
            self.destroyed.connect(window.close)    # the window must not outlive the pane it applies to
        window.show()
        self.prefsOpen = True
        window.raise_()
        window.requestActivate()
        if page:
            window.setPageName(page)

    def _prefs_closed(self) -> None:
        if shiboken6.isValid(self):    # the pane closed first
            self.prefsOpen = False

    def _apply_preferences(self) -> None:
        if not shiboken6.isValid(self) or not self._prefs_window.sharedState().applied_settings():
            return    # the pane closed first, or Apply had nothing to apply
        self.pane.apply_preferences()
        self._show_settings()

    def _refresh_open_prefs(self) -> None:
        """An open Preferences window shows the library's new version."""
        try:
            if self._prefs_window is not None:
                self._prefs_window.sharedState().refresh_library_version()
        except RuntimeError:    # closed and deleted
            self._prefs_window = None


class ClosingPress(QtCore.QObject):
    """A menu's windows: a press outside closes it; a false move is dropped. ▸engines/menu.md"""

    FALSE_MOVE_PX = 2    # a true move's two positions agree; Qt's false one is off by a row's corner

    def __init__(self, state) -> None:
        super().__init__(state)
        self._menu = None    # the menu whose windows are watched, its submenus' among them
        self._last = None    # the last press noted, the pane's or a menu window's: (ms, screen point, button)
        self.drops_false_moves = hostos.is_windows()    # where it shows ▸r/hover-global-overwrites-move

    def note(self, event) -> bool:
        """Note a press. True when Qt's own double-click time and distance make it a double-click's second."""
        last, self._last = self._last, (event.timestamp(), event.globalPosition().toPoint(), event.button())
        if last is None or last[2] != event.button():
            return False
        hints, apart = QtGui.QGuiApplication.styleHints(), self._last[1] - last[1]
        return (self._last[0] - last[0] < hints.mouseDoubleClickInterval()
                and max(abs(apart.x()), abs(apart.y())) <= hints.mouseDoubleClickDistance())

    def watch(self, window, menu) -> None:
        """`window` shows `menu` or one of its submenus. A menu drawn in the pane has no window of its own."""
        if window.type() == QtCore.Qt.WindowType.Popup:
            self._menu = menu
            window.installEventFilter(self)

    def false_move(self, window, event) -> bool:
        """Whether Qt gave this move another event's screen position, as 6.8.3 can."""
        apart = window.mapFromGlobal(event.globalPosition()) - event.position()
        return max(abs(apart.x()), abs(apart.y())) > self.FALSE_MOVE_PX

    @debug.guarded("ClosingPress.eventFilter")
    def eventFilter(self, window, event) -> bool:
        if event.type() == QtCore.QEvent.Type.MouseMove:    # the menu has it already, through its submenu's window
            return self.drops_false_moves and self.false_move(window, event)
        if event.type() != QtCore.QEvent.Type.MouseButtonPress:
            return False
        at = event.globalPosition().toPoint()
        while window is not None and window.type() == QtCore.Qt.WindowType.Popup:
            if window.geometry().contains(at):
                return False    # on the menu, or on the menu it is a submenu of: Qt's own press
            window = window.transientParent()
        if self.note(event):    # a menu has nothing to double-click: the menu stays open
            debug.ledger("menu", "double-click ignored", button=event.button().name)
        else:
            debug.ledger("menu", "press kept", button=event.button().name)
            QtCore.QMetaObject.invokeMethod(self._menu, "close")
        event.accept()
        return True


class AfterPaint(QtCore.QObject):
    """Runs what waits once a newer frame is on screen. ▸r/qml-on-screen-before-a-block"""

    def __init__(self, view) -> None:
        super().__init__(view)    # the view is reached as the Qt parent: no Python cycle through the state
        self._waiting = []
        self._rendered = False    # a frame was drawn since the wait began
        self._limit = QtCore.QTimer(self)
        self._limit.setSingleShot(True)
        self._limit.setInterval(RUN_WAIT_LIMIT_MS)
        self._limit.timeout.connect(self._release)
        view.installEventFilter(self)

    def wait(self, then) -> None:
        """`then()` after the next frame drawn and painted, or after the limit."""
        if not self._waiting:
            self._rendered = False
            self.parent().quickWindow().afterRendering.connect(self._on_rendered)
            self._limit.start()
        self._waiting.append(then)

    def _on_rendered(self) -> None:
        self._rendered = True

    def eventFilter(self, watched, event) -> bool:
        if self._waiting and self._rendered and event.type() == QtCore.QEvent.Type.Paint:
            self._rendered = False
            QtCore.QTimer.singleShot(0, self._release)
        return False

    def _release(self) -> None:
        if not self._waiting:
            return
        self._limit.stop()
        self.parent().quickWindow().afterRendering.disconnect(self._on_rendered)
        waiting, self._waiting = self._waiting, []
        for then in waiting:
            then()


class PaneView(qmlviews.BaseQmlWidget):
    """The pane's QML, made as Houdini makes its own QML panels."""

    SOURCE_URL = QtCore.QUrl.fromLocalFile(PANE_QML).toString()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        hotkeys.watch(self)    # Amaze's hotkey context is active for this pane
        # no context menu request, none passed up to Houdini: every right press and release comes here
        self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.PreventContextMenu)
        self.drag = self.sharedState().drag = drag_session.DragSession(self, ui_helpers.DragMarks())
        self.reorder = self.sharedState().reorder = SidebarReorder(self)
        self.sharedState().after_paint = AfterPaint(self)
        self._drag_held = False    # a drag's left button is still down: another button goes nowhere
        self._right_down = False    # the pane took a right press: its release opens the menu
        self._node_drag = False    # Qt's drag over the pane carries scene nodes: the pane saves them

    def _context_menu(self, at) -> None:
        """The pane's menu for whatever is under `at`, as the QML finds it."""
        debug.ledger("menu", "right-click", x=at.x(), y=at.y())
        QtCore.QMetaObject.invokeMethod(self.rootObject(), "menuAt", QtCore.Qt.ConnectionType.DirectConnection,
                                        QtCore.Q_ARG("QVariant", at.x()), QtCore.Q_ARG("QVariant", at.y()))

    def _makeSharedState(self) -> PaneState:
        return PaneState()

    def setupEngine(self) -> None:
        state = self.sharedState()
        fonts.hand_to(self.engine())
        self.engine().addImageProvider(grid_engine.PAINTED, TilePictures(state))
        self.engine().addImageProvider(IMAGE_PICTURE,
                                       pictures.StatePictures(state, lambda: state.pane.image_view.picture()))

    def event(self, event) -> bool:
        """Qt's shortcut override: the pane claims the keys it acts on, or Houdini's hotkey takes them."""
        if event.type() == QtCore.QEvent.Type.ShortcutOverride:
            return self._route(event, lambda: super(PaneView, self).event(event), act=False)
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        if self._gesture() is not None and event.key() == QtCore.Qt.Key.Key_Escape:    # it ends any drag
            self._gesture().cancel()
            event.accept()
            return
        if self.drag.running and event.key() == QtCore.Qt.Key.Key_Alt:    # held over a Parameters pane
            self.drag.move()
            event.accept()
            return
        self._route(event, lambda: super(PaneView, self).keyPressEvent(event), act=True)

    def _route(self, event, to_qt_quick, act: bool) -> bool:
        """In the grid or list Amaze's hotkeys first, elsewhere the focused item; what is left to Houdini."""
        focused = self.quickWindow().activeFocusItem()
        first = focused is None or _takes_hotkeys_first(focused)    # Qt's ScrollView scrolls on arrows
        if first and self._amaze_key(event, act):
            return True
        if focused is not None:    # with none, Qt Quick would still mark the key taken
            to_qt_quick()
            if event.isAccepted():
                return True
        if not first and self._amaze_key(event, act):
            return True
        if event.key() == QtCore.Qt.Key.Key_Escape and self.sharedState().workStops:    # as the stop button
            if act:
                self.sharedState().cancelWork()
            event.accept()
            return True
        event.ignore()
        return False

    def _amaze_key(self, event, act: bool) -> bool:
        """Whether the key resolves to an Amaze action in Houdini's hotkeys; at the press, it runs."""
        found = hotkeys.action(event)
        if found is None:
            return False
        if act:
            self.sharedState().run_key(*found)
        event.accept()
        return True

    def _gesture(self):
        """The drag the view runs, of tiles or of a sidebar row, or None; each has one end."""
        return next((gesture for gesture in (self.drag, self.reorder) if gesture.running), None)

    def _drag_takes(self, event) -> bool:
        """Whether a press belongs to the drag: any while it runs, another button while its left is down."""
        return (self._gesture() is not None
                or (self._drag_held and event.button() != QtCore.Qt.MouseButton.LeftButton))

    def _press(self, event) -> bool:
        """Note a press, a double-click's second too, and tell the QML. False when the drag takes it."""
        if self._drag_takes(event):
            event.accept()
            return False
        self._drag_held = False    # a left press: no drag's button is down any more
        self._right_down = event.button() == QtCore.Qt.MouseButton.RightButton and self._on_sidebar_or_tiles(event)
        self.sharedState().closing_press.note(event)
        at = event.position().toPoint()
        QtCore.QMetaObject.invokeMethod(self.rootObject(), "pressedAt", QtCore.Qt.ConnectionType.DirectConnection,
                                        QtCore.Q_ARG("QVariant", at.x()), QtCore.Q_ARG("QVariant", at.y()))
        return True

    def _on_sidebar_or_tiles(self, event) -> bool:
        """Whether a press is where a menu opens: not the image view, a heading or the toolbar."""
        at = event.position()
        return bool(QtCore.QMetaObject.invokeMethod(
            self.rootObject(), "onSidebarOrTiles", QtCore.Qt.ConnectionType.DirectConnection,
            QtCore.Q_RETURN_ARG("QVariant"), QtCore.Q_ARG("QVariant", at.x()), QtCore.Q_ARG("QVariant", at.y())))

    def mousePressEvent(self, event) -> None:
        if self._press(event):    # in the QML a press during a drag would start a second drag
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._press(event):    # Qt gives a widget a double-click's second press as this event alone
            super().mouseDoubleClickEvent(event)

    @debug.guarded("PaneView.mouseMoveEvent")
    def mouseMoveEvent(self, event) -> None:
        """A running drag takes the move alone: in the QML too, Qt sent it on to the pane under it."""
        gesture = self._gesture()
        if gesture is not None:    # measured: the network editor repainted between outline draws
            self._drag_held = True
            gesture.move()
            event.accept()
            return
        super().mouseMoveEvent(event)

    @debug.guarded("PaneView.mouseReleaseEvent")
    def mouseReleaseEvent(self, event) -> None:
        """The left release drops a running drag; the right one opens the menu, as Houdini's open."""
        gesture = self._gesture()
        if self._drag_held and event.button() != QtCore.Qt.MouseButton.LeftButton:
            self._right_down = False
            if gesture is not None:
                gesture.cancel(miss=True)
            event.accept()
            return
        if not event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self._drag_held = False
        super().mouseReleaseEvent(event)    # the QML's press ends first: the drop may open a menu
        if gesture is not None:
            gesture.release()
        if event.button() == QtCore.Qt.MouseButton.RightButton and self._right_down:
            self._right_down = False    # none noted: the press closed a menu, or was off the sidebar and tiles
            self._context_menu(event.position().toPoint())

    def dragEnterEvent(self, event) -> None:
        """Nodes dragged in from a network editor are the pane's to save; any other drag goes to Qt."""
        self._node_drag = event.source() is not self and bool(node_drop.node_paths(event.mimeData()))
        if self._node_drag:
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if self._node_drag:    # the QML has no drop area: passed on, the move would refuse the drop
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        if self._node_drag:
            self._node_drag = False
            return
        super().dragLeaveEvent(event)

    @debug.guarded("PaneView.dropEvent")
    def dropEvent(self, event) -> None:
        """Dropped nodes are saved as Save to Amaze saves them, once the drop has returned."""
        if not self._node_drag:
            super().dropEvent(event)
            return
        self._node_drag = False
        if node_drop.save(self.sharedState().pane, event.mimeData()):
            event.acceptProposedAction()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.sharedState().set_on_screen(True)

    def hideEvent(self, event) -> None:
        self.drag.cancel()    # a pane hidden mid-drag gets no release
        self.reorder.cancel()
        self._drag_held = False
        self.sharedState().set_on_screen(False)    # a hidden pane reads nothing
        super().hideEvent(event)


class DropRows:
    """Where a dragged tile is: the row or folder tile it drops on, lit, and the outline at the cursor."""

    def __init__(self, view, many: bool = False, folders=()) -> None:
        self.view = view
        self.many = many    # several tiles dragged: the outline is QML T27B's, else T27's
        self._dragged = {hostos.canonical_path_key(folder): "/" for folder in folders}
        self._lit = QtCore.QPersistentModelIndex()
        self._lit_tile = -1

    def _at(self):
        """The cursor in the pane's widget."""
        return self.view.mapFromGlobal(QtGui.QCursor.pos())

    def _under(self, at) -> tuple:
        """(sidebar row, tile row) at `at`: an invalid index off the sidebar, -1 off the tiles."""
        side = self._ask("sidebarIndexAt", at.x(), at.y())
        return side, (-1 if side.isValid() else int(self._ask("tileRowAt", at.x(), at.y())))

    def _ask(self, function: str, *values):
        return QtCore.QMetaObject.invokeMethod(
            self.view.rootObject(), function, QtCore.Qt.ConnectionType.DirectConnection,
            QtCore.Q_RETURN_ARG("QVariant"), *(QtCore.Q_ARG("QVariant", value) for value in values))

    def _tile_folder(self, row: int):
        """The folder files dropped on grid row `row` move into; None for a file and off the tiles."""
        state = self.view.sharedState()
        context = state.pane.active_section()
        if row < 0 or context is None or not context.takes_file_drops or state.gridModel is None:
            return None
        return context.tile_folder(state.gridModel.index(row, 0)) or None

    def _takes(self, side, row: int) -> tuple:
        """(category, folder) a drop there goes to; (None, None) also in a folder that is dragged."""
        category, folder = (self.view.sharedState().pane.sidebar.drop_target(side) if side.isValid()
                            else (None, self._tile_folder(row)))
        inside = folder and locations.moved_path(hostos.canonical_path_key(folder), self._dragged)
        return (None, None) if inside else (category, folder)

    def target(self) -> tuple:
        return self._takes(*self._under(self._at()))

    def hover(self) -> None:
        """The row a drop takes lit, and the outline at the cursor over the sidebar or the tiles."""
        at = self._at()
        side, row = self._under(at)
        takes = self._takes(side, row) != (None, None)
        self._light(side if takes else QtCore.QModelIndex(), row if takes else -1)
        self._ask("showDragOutline", at.x(), at.y(), self.many)

    def clear(self) -> None:
        self._light(QtCore.QModelIndex(), -1)
        self._ask("showDragOutline", -1, -1, self.many)    # off the tiles: hidden

    def _light(self, index, row: int) -> None:
        """The tree draws `index`'s row and the grid tile `row` as selected; none: invalid, -1."""
        call = QtCore.QMetaObject.invokeMethod
        if QtCore.QPersistentModelIndex(index) != self._lit:
            self._lit = QtCore.QPersistentModelIndex(index)
            call(self.view.rootObject(), "showSidebarDrop", QtCore.Qt.ConnectionType.DirectConnection,
                 QtCore.Q_ARG("QVariant", index))
        if row != self._lit_tile:
            self._lit_tile = row
            call(self.view.rootObject(), "showTileDrop", QtCore.Qt.ConnectionType.DirectConnection,
                 QtCore.Q_ARG("QVariant", row))


class SidebarReorder:
    """A sidebar row dragged between rows: its list's own drop moves it there, as Qt's view drops it."""

    def __init__(self, view) -> None:
        self.view = view
        self.running = False
        self._model = None
        self._data = None    # the list's own drag data for the row, made once at the start as Qt's drag does
        self._gap = None    # (row, parent) of the gap under the pointer, while the list takes the row there
        self._shown = -1

    def begin(self, index) -> None:
        """Drag sidebar row `index`, where its list lets that row move; All and a fixed list never do."""
        model = index.model()
        if self.running or model is None or not model.flags(index) & QtCore.Qt.ItemFlag.ItemIsDragEnabled:
            return
        self._model, self._data, self.running = model, model.mimeData([index]), True

    def move(self) -> None:
        """The gap under the pointer is lined where the list would take the row, as Qt asks it."""
        found = self._gap_under()
        takes = found is not None and self._model.canDropMimeData(
            self._data, QtCore.Qt.DropAction.MoveAction, found[1], 0, found[2])
        self._gap = found[1:] if takes else None
        self._line(found[0] if takes else -1)

    def release(self) -> None:
        """The left release: the list's own drop moves the row and saves, or puts it back if refused."""
        gap, model, data = self._gap, self._model, self._data
        self.cancel()
        if gap is not None:
            model.dropMimeData(data, QtCore.Qt.DropAction.MoveAction, gap[0], 0, gap[1])

    def cancel(self, miss: bool = False) -> None:
        if self.running:
            self.running, self._gap = False, None
            self._line(-1)

    def _gap_under(self):
        """(tree row, list row, parent) of the gap under the pointer; None off the top rows' gaps."""
        at = self.view.mapFromGlobal(QtGui.QCursor.pos())
        found = QtCore.QMetaObject.invokeMethod(
            self.view.rootObject(), "sidebarGapAt", QtCore.Qt.ConnectionType.DirectConnection,
            QtCore.Q_RETURN_ARG("QVariant"), QtCore.Q_ARG("QVariant", at.x()), QtCore.Q_ARG("QVariant", at.y()))
        found = found.toVariant() if isinstance(found, QtQml.QJSValue) else found    # a JS array, as Qt converts it
        if not found:
            return None
        row, below = found
        if not below.isValid():    # after the last row
            return row, self._model.rowCount(), QtCore.QModelIndex()
        return None if below.parent().isValid() else (row, below.row(), QtCore.QModelIndex())

    def _line(self, row: int) -> None:
        """The tree draws its insert line above tree row `row`, none for -1."""
        if row != self._shown:
            self._shown = row
            QtCore.QMetaObject.invokeMethod(self.view.rootObject(), "showSidebarGap",
                                            QtCore.Qt.ConnectionType.DirectConnection, QtCore.Q_ARG("QVariant", row))


def _takes_hotkeys_first(item) -> bool:
    """Whether `item` is in a view that declares `hotkeysFirst`: the grid and the list."""
    while item is not None:
        if item.property("hotkeysFirst"):
            return True
        item = item.parentItem()
    return False


class QmlPanel(QtWidgets.QFrame):
    """The Amaze pane tab: one QML view filling it, as Houdini's Node Info pane is built."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        rc_calls.start()    # before the log writes anything, so its header knows the Houdini
        debug.install()
        self._shown = False
        self.view = PaneView(parent=self)
        self.setFocusProxy(self.view)    # the keyboard Houdini gives this frame is the view's
        self.state = self.view.sharedState()
        self.state.setParent(self.view)    # deleted by Qt with the view, on the main thread
        self.view.resize(self.size())
        self.setAutoFillBackground(True)
        self.setPalette(self.view.palette())
        self.state.start()
        self.pane = self.state.pane

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.view.resize(self.size())

    def mousePressEvent(self, event) -> None:
        """A press in the pane is Amaze's: passed on, Houdini moves the keyboard to its main window."""
        event.accept()

    def panelActivated(self) -> None:
        """Called by the .pypanel when the tab comes to the front."""
        self.state.visible = True

    def panelDeactivated(self) -> None:
        self.state.visible = False

    def interfaceDestroyed(self) -> None:
        """Houdini is about to destroy the pane: it stops asking the view for hotkey contexts."""
        hotkeys.unwatch(self.view)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown:    # after the first paint: a modal blocks a half-built paint
            self._shown = True
            QtCore.QTimer.singleShot(0, self.pane.library.ensure_library_user)

    def event(self, event) -> bool:
        """At the close, a tile size the slider set is saved; the children get no event of their own."""
        if event.type() == QtCore.QEvent.Type.DeferredDelete:
            self.state.save_size()
            self.pane.comments.flush()    # what was typed, before the editor goes
        return super().event(event)
