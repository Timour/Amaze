"""The grid engine: what every grid model's cells show, and their order. ▸p/grid-engine"""

from __future__ import annotations

import collections
import functools
import os

from PySide6 import QtCore, QtGui

from amaze.core import debug, grid_columns, locations, renders, thumbnails, tile_icons

DISPLAY = QtCore.Qt.ItemDataRole.DisplayRole
DECORATION = QtCore.Qt.ItemDataRole.DecorationRole
PAINTED = "amazetile"    #: image://amazetile/<model>/<tile key, hex>/<stamp>: painted when a view shows it
NAME = grid_columns.KEYS.index("name")
ASCENDING = QtCore.Qt.SortOrder.AscendingOrder
DESCENDING = QtCore.Qt.SortOrder.DescendingOrder

LAYOUT_CHANGE = ("QList<QPersistentModelIndex>", "QAbstractItemModel::LayoutChangeHint")    #: a layout signal's arguments
ROWS_MOVED = QtCore.QAbstractItemModel.LayoutChangeHint.VerticalSortHint    #: the same rows in another order
_signals = QtCore.QAbstractItemModel.staticMetaObject    # asked for the type once: Qt registers it, PySide needs that
_signals.method(_signals.indexOfSignal("layoutChanged(%s,%s)" % LAYOUT_CHANGE)).parameterMetaType(0)


def role_name(attr: str) -> str:
    """The name a view reads a role by: `TileSubtitleRole` is `tileSubtitle`."""
    return attr[0].lower() + attr[1:-len("Role")]


class Picture(collections.namedtuple("Picture", "files paint stamp art", defaults=((), None, None, ""))):
    """What a tile shows: the first of `files` (path, key, crop) that reads, `paint()`, or `art`."""

    __slots__ = ()


MARK_OFF = ":off"    #: ends an unlit kind mark's name in a `tile_marks` key


class MarkRule(collections.namedtuple("MarkRule", "name role kind_role kind least", defaults=("", "", 1))):
    """A tile mark: from `least` of `role`, or on every `kind` row and lit by `role`."""

    __slots__ = ()


def custom_picture(preferences, spec) -> Picture:
    """A tile's custom icon: composed when shown, for every section."""
    return Picture(paint=functools.partial(tile_icons.compose_for, preferences, spec, False),
                   stamp=tile_icons.custom_stamp(preferences, spec))


def picture_file(path: str, key) -> str:
    """A picture file's url; its query counts the engine's replacements of `key`, so a rewrite reloads."""
    url = QtCore.QUrl.fromLocalFile(path)
    url.setQuery(str(thumbnails.engine.generation(key)))
    return url.toString()


def sort_key(value) -> tuple:
    """A cell as the sort compares it: text case-folded, numbers as numbers, empty last."""
    if value is None:
        return (2, 0, "")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (0, value, "")
    return (1, 0, str(value).casefold())


class GridEngine:
    """Mixed in FIRST over `QAbstractTableModel` by every grid model. ▸p/grid-engine"""

    COLUMN_ROLES: dict = {}    #: {column key: role attribute name or Qt role int} ▸p/list-columns

    COLOUR_COLUMNS = {"category": "CategoryColorRole"}    #: {column key: its text colour role}

    TICK_COLUMNS = ("favorite", "open", "comments")    #: painted as a tick by `RowsTable.qml`

    GRID_ROWS: tuple = ()    #: names of the lists kept one entry per row; a sort moves them all

    TILE_FIELDS: tuple = ()    #: the record fields the tile dialog edits here, from name, tags and category

    DB_FILENAME = ""    #: the database backing this model: its rows' hearts and tile icons, by tile key

    TILE_MARKS: tuple = ()    #: the marks a row can show on its tile's second line, right to left

    TileSubtitleRole = QtCore.Qt.ItemDataRole.UserRole + 14    #: the tile's second line; 269 is Category
    PictureRole = QtCore.Qt.ItemDataRole.UserRole + 15    #: `picture_for_view`
    TileMarksRole = QtCore.Qt.ItemDataRole.UserRole + 18    #: `tile_marks`
    FavouriteIconRole = QtCore.Qt.ItemDataRole.UserRole + 16    #: `favourite_icon`, repainted with FavoriteRole
    RenderingRole = QtCore.Qt.ItemDataRole.UserRole + 19    #: if its picture renders or waits: `renders.py`

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sort_column = NAME
        self._sort_order = ASCENDING
        self._resort_due = False
        self._tile_rows: dict = {}    # tile key -> row as last read; `row_of_key` checks it on every ask
        for signal in (self.rowsInserted, self.rowsMoved, self.modelReset):
            signal.connect(self._schedule_resort)
        self.dataChanged.connect(self._rows_changed)
        renders.tiles.changed.connect(self._renders_changed)

    def columnCount(self, parent=QtCore.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(grid_columns.COLUMNS)    # a table row has no children

    def headerData(self, section, orientation, role=None):
        if role is None:
            role = DISPLAY
        if not (orientation == QtCore.Qt.Orientation.Horizontal
                and 0 <= section < len(grid_columns.LABELS)):
            return None
        if role == DISPLAY:
            return grid_columns.LABELS[section]
        return None

    def roleNames(self) -> dict:
        """Qt's role names, a column's text colour, one per `<Name>Role`; the decoded picture has none."""
        names = {role: name for role, name in super().roleNames().items() if role != DECORATION}
        names[int(QtCore.Qt.ItemDataRole.ForegroundRole)] = QtCore.QByteArray(b"foreground")
        for attr in dir(type(self)):
            if attr.endswith("Role") and len(attr) > len("Role"):
                names[int(getattr(type(self), attr))] = QtCore.QByteArray(role_name(attr).encode())
        return names

    def tile_picture(self, row: int, face: str = "") -> Picture:
        """The one decision of what `row`'s tile shows on `face`, by default its own; views only read it."""
        return Picture()

    def row_of_key(self, key: str) -> int:
        """The row whose tile key is `key` now, -1 for none; the rows are read again once any moved."""
        if not key:
            return -1
        row = self._tile_rows.get(key, -1)
        if self.tile_key(row) != key:
            self._tile_rows = {self.tile_key(at): at for at in range(self.rowCount())}
            row = self._tile_rows.get(key, -1)
        return row

    def paint_tile(self, named: str):
        """The picture `tile_picture` paints for the tile a painted url names; None for none or no row."""
        row = self.row_of_key(bytes.fromhex(named).decode("utf-8"))
        picture = self.tile_picture(row) if row >= 0 else None
        return picture.paint() if picture is not None and picture.paint is not None else None

    def shown_picture(self, row: int, face: str = ""):
        """The image `tile_picture` shows on `face`, read or painted now and kept nowhere; None for none."""
        picture = self.tile_picture(row, face)
        for path, _key, _crop in picture.files:
            image = QtGui.QImage(path) if path and os.path.isfile(path) else None
            if image is not None and not image.isNull():
                return image
        if picture.paint is not None:
            return picture.paint()
        return tile_icons.generic_image(picture.art) if picture.art else None

    def picture_for_view(self, row: int) -> dict:
        """`tile_picture` as a url a view loads itself, a file read in the background or a painted one."""
        picture = self.tile_picture(row)
        for path, key, crop in picture.files:
            if path and os.path.isfile(path):
                return {"url": picture_file(path, key), "art": "", "crop": bool(crop)}
        if picture.paint is not None:
            named = self.tile_key(row).encode("utf-8").hex()    # by its key: a row number moves
            url = "image://%s/%x/%s/%x" % (PAINTED, id(self), named, hash(picture.stamp) & 0xffffffff)
            return {"url": url, "art": "", "crop": False}
        return {"url": "", "art": picture.art, "crop": False}

    def tile_marks(self, row: int) -> str:
        """The marks `row` shows on its tile's second line, right to left: "comment,versions"."""
        shown = []
        for rule in self.TILE_MARKS:
            value = self.row_data(row, getattr(self, rule.role))
            if rule.kind_role:
                if self.row_data(row, getattr(self, rule.kind_role)) == rule.kind:
                    shown.append(rule.name if value else rule.name + MARK_OFF)
            elif value and value >= rule.least:
                shown.append(rule.name)
        return ",".join(shown)

    def _column_role(self, key):
        """The role this model reads for a column, or None."""
        named = self.COLUMN_ROLES.get(key)
        if named is None:
            return None
        if isinstance(named, int):
            return named
        return getattr(self, named, None)

    def last_column(self) -> int:
        """The rightmost column, for a `dataChanged` range. ▸p/list-columns"""
        return max(self.columnCount() - 1, 0)

    def row_changed(self, row: int, roles=None) -> None:
        """Repaint one row, ACROSS EVERY COLUMN."""
        if 0 <= row < self.rowCount():
            self._repaint_rows(row, row, roles)

    def render_key(self, row: int) -> str:
        """What a render of `row`'s picture is told by in `renders.tiles`."""
        return self.tile_key(row)

    def rows_rendered(self, keys) -> list:
        """The rows whose `render_key` is in `keys`."""
        return [row for row in range(self.rowCount()) if self.render_key(row) in keys]

    def _renders_changed(self, keys) -> None:
        for row in self.rows_rendered(keys):
            self.row_changed(row, [self.RenderingRole])

    def stored_changed(self, rows, roles) -> None:
        """What the library stores for `rows` changed, shown in `roles`: every view repaints them."""
        for row in rows:
            self.row_changed(row, roles)

    def takes_edits(self) -> bool:
        """Whether a heart or a tile icon can be written now; AssetLibrary asks its database."""
        return True

    def _keyed(self, rows) -> list:
        """(row, tile key) for each row in `rows` that has one; the key a heart and an icon are kept by."""
        return [(row, key) for row, key in ((row, self.tile_key(row)) for row in rows) if key]

    def toggle_favs(self, rows) -> None:
        """Flip the heart on every row in `rows`: any favourite icon goes off, an off row takes the heart."""
        self._write_favourites(rows, lambda key, wanted: not (
            wanted[key] if key in wanted else locations.is_favourite(self.preferences, key, self.DB_FILENAME)))

    def set_favourite_icons(self, rows, name: str) -> None:
        """Give every row in `rows` the favourite icon `name`."""
        self._write_favourites(rows, lambda _key, _wanted: name)

    def _write_favourites(self, rows, value) -> None:
        """`value(key, wanted so far)` for each row's tile key in ONE store write of `DB_FILENAME`."""
        keyed = self._keyed(rows)
        if not keyed or not self.takes_edits():
            return
        wanted = {}
        for _row, key in keyed:
            wanted[key] = value(key, wanted)
        locations.set_favourites(self.preferences, wanted, self.DB_FILENAME)
        self.stored_changed([row for row, _key in keyed], [self.FavoriteRole])

    def favourite_icon(self, row: int) -> str:
        """The favourite icon `row` shows, "" when it is no Favorite; stored by its tile key."""
        key = self.tile_key(row) if self.DB_FILENAME else ""
        return locations.favourite_icon(self.preferences, key, self.DB_FILENAME) if key else ""

    def tile_icon(self, row: int) -> dict:
        """This row's chosen icon, {} when it shows its picture; stored by its tile key."""
        key = self.tile_key(row)
        return tile_icons.override_for(self.preferences, key, self.DB_FILENAME) if key else {}

    def set_tile_icons(self, rows, spec) -> int:
        """Give every row in `rows` the icon `spec` in ONE store write; how many were not written."""
        keyed = self._keyed(rows)
        if not keyed or not self.takes_edits():
            return len(rows)
        held = tile_icons.set_overrides(  # the database holds the only copy, so a clear deletes the icon
            self.preferences, {key: tile_icons.choice_for(self, row, spec) for row, key in keyed},
            self.DB_FILENAME)
        self._tile_icons_saved([row for row, _key in keyed])
        return len(rows) - sum(1 for _row, key in keyed if held[key])

    def _tile_icons_saved(self, rows) -> None:
        """After the icon store write: these tiles repaint; an icon is composed in memory, no file."""
        self.stored_changed(rows, [DECORATION])

    def commit_tile_icons(self, rows=None) -> None:
        """Nothing to commit: `set_tile_icons` wrote the icon store, and no record field changed."""

    def rerender_tile_icons(self) -> int:
        """Repaint every row with a custom icon, for when the look changed rather than the choice."""
        return tile_icons.repaint_custom(self)    # composed in memory: a repaint is the whole update

    def user_changed(self) -> None:
        """Another user is current: every row's star read again, across every column."""
        role = getattr(self, "FavoriteRole", None)
        if role is not None and self.rowCount():
            self._repaint_rows(0, self.rowCount() - 1, [role])

    @classmethod
    def reread_roles(cls, reread: dict) -> dict:
        """{roles: the tile keys shown in them} for what a reread changed, {section: keys}."""
        by_key, found = {}, {}
        for section, role in ((locations.ICONS, DECORATION), (locations.FAVORITES, cls.FavoriteRole),
                              (locations.COMMENTS, cls.NotesRole)):
            for key in reread.get(section, ()):
                by_key[key] = by_key.get(key, ()) + (role,)
        for key, roles in by_key.items():
            found.setdefault(roles, set()).add(key)
        return found

    def stored_reread(self, reread: dict) -> None:
        """Repaint the rows whose icon, heart or comment a reread changed, and no other."""
        for roles, keys in self.reread_roles(reread).items():
            self.stored_changed([row for row in range(self.rowCount()) if self.tile_key(row) in keys], roles)

    def _repaint_rows(self, first: int, last: int, roles) -> None:
        top = self.index(first, 0)
        bottom = self.index(last, self.last_column())
        if roles is not None and DECORATION in roles:
            roles = list(roles) + [self.PictureRole]    # the same picture, for a view that loads it itself
        if roles is not None and any(getattr(self, name) in roles for rule in self.TILE_MARKS
                                     for name in (rule.role, rule.kind_role) if name):
            roles = list(roles) + [self.TileMarksRole]    # the marks those roles decide
        if roles is not None and getattr(self, "FavoriteRole", None) in roles:
            roles = list(roles) + [self.FavouriteIconRole]
        if roles is not None and DISPLAY not in roles and any(
                self._column_role(key) in roles for key in grid_columns.KEYS[NAME + 1:]):
            roles = list(roles) + [DISPLAY]    # a later column's text is that role, for a view of cells
        if roles is None:
            self.dataChanged.emit(top, bottom)
        else:
            self.dataChanged.emit(top, bottom, roles)

    def data(self, index, role=DISPLAY):
        """The only data(): column 0 returns `row_data`, a later column `cell_data`."""
        row = index.row()
        if not 0 <= row < self.rowCount():    # row -1: invalid; an old index can be past the end
            return None
        column = index.column()
        if column <= 0:
            if role == self.PictureRole:
                return self.picture_for_view(row)
            if role == self.FavouriteIconRole:
                return self.favourite_icon(row)
            if role == self.RenderingRole:
                return renders.tiles.state(self.render_key(row))
            return self.tile_marks(row) if role == self.TileMarksRole else self.row_data(row, role)
        return self.cell_data(row, column, role)

    def row_data(self, row: int, role):
        """What `row` holds for `role`; the only method a grid model writes. `row` is in range."""
        return None

    def cell_data(self, row: int, column: int, role):
        """A later column: text, text colour and the row's tooltip, all read from `row_data`."""
        if not 0 < column < len(grid_columns.KEYS):
            return None
        key = grid_columns.KEYS[column]
        if role == QtCore.Qt.ItemDataRole.ForegroundRole:
            named = self.COLOUR_COLUMNS.get(key)
            ink = getattr(self, named, None) if named else None
            value = self.row_data(row, ink) if ink is not None else None
            colour = QtGui.QColor(str(value)) if value else None
            return colour if colour is not None and colour.isValid() else None
        if role == QtCore.Qt.ItemDataRole.ToolTipRole:
            return self.row_data(row, role)    # list mode hides column 0, so every cell returns the row's tooltip
        if role != DISPLAY:
            return None    # decoration and the rest come from column 0 only ▸p/list-columns
        mapped = self._column_role(key)
        if mapped is None:
            return None    # this model has no such column - not an error
        value = self.row_data(row, mapped)
        if isinstance(value, (list, tuple)):
            return ", ".join(str(item) for item in value)
        return value

    def sort_column(self) -> int:
        """The column the rows are sorted by - Name, never the hidden column 0."""
        return self._sort_column

    def sort_order(self):
        return self._sort_order

    def sort(self, column: int, order=ASCENDING) -> None:
        """Sort the rows themselves; the header reaches here through the grid proxy."""
        self._sort_column = NAME if column <= 0 else column    # column 0 shows the name
        self._sort_order = order
        self.resort()

    def _sort_role(self):
        return self._column_role(grid_columns.KEYS[self._sort_column])

    def sort_groups(self):
        """A group per row, the lower group first in either order; None: all rows are one group."""
        return None

    def _sorted_rows(self, rows=None) -> list:
        """The rows, or `rows` alone, as row numbers in sort order: one key each, stable both ways."""
        rows = range(self.rowCount()) if rows is None else rows
        keys = {row: sort_key(self.cell_data(row, self._sort_column, DISPLAY)) for row in rows}
        order = sorted(rows, key=keys.__getitem__, reverse=self._sort_order == DESCENDING)
        groups = self.sort_groups()
        if groups:
            order.sort(key=groups.__getitem__)    # stable: each group keeps the order picked
        return order

    def _in_step(self) -> bool:
        """Every row list holds one entry per row; a list of another length would mix up rows."""
        count = self.rowCount()
        for name in self.GRID_ROWS:
            held = len(getattr(self, name))
            if held != count:
                debug.event("grid", "rows not sorted - a row list is out "
                            "of step", model=type(self).__name__,
                            rows=count, list=name, held=held)
                return False
        return True

    def _take_order(self, order: list) -> None:
        for name in self.GRID_ROWS:
            rows = getattr(self, name)
            rows[:] = [rows[old] for old in order]    # in place, so other holders see it

    def relist(self, keyed: str, rows: dict) -> None:
        """The `GRID_ROWS` lists become `rows`: the rows whose `keyed` entry stays keep their selection."""
        held, wanted = getattr(self, keyed), {key: at for at, key in enumerate(rows[keyed])}
        if not any(key in wanted for key in held):    # every row replaced: one reset, closed if the sort fails
            self.beginResetModel()
            try:
                for name in self.GRID_ROWS:
                    getattr(self, name)[:] = rows[name]
                self.order_rows()
            finally:
                self.endResetModel()
            return
        last = len(held)
        while last > 0:    # the rows that are gone, each run of them in one removal, from the end
            last -= 1
            if held[last] in wanted:
                continue
            first = last
            while first > 0 and held[first - 1] not in wanted:
                first -= 1
            self.beginRemoveRows(QtCore.QModelIndex(), first, last)
            for name in self.GRID_ROWS:
                del getattr(self, name)[first:last + 1]
            self.endRemoveRows()
            last = first
        changed = []
        for row, key in enumerate(held):    # the rows that stay take their new values
            now = [rows[name][wanted[key]] for name in self.GRID_ROWS]
            if now != [getattr(self, name)[row] for name in self.GRID_ROWS]:
                changed.append(row)
                for name, value in zip(self.GRID_ROWS, now):
                    getattr(self, name)[row] = value
        stay = set(held)
        added = [at for at, key in enumerate(rows[keyed]) if key not in stay]
        if added:    # the new rows in one insert at the end, sorted among themselves
            start = len(held)
            self.beginInsertRows(QtCore.QModelIndex(), start, start + len(added) - 1)
            try:
                for name in self.GRID_ROWS:
                    getattr(self, name).extend(rows[name][at] for at in added)
                self._take_order(list(range(start)) + self._sorted_rows(range(start, start + len(added))))
            finally:
                self.endInsertRows()
        self.rows_reordered()
        for row in changed:
            self.row_changed(row)
        self.resort()    # the new rows to their places: Qt moves each selection's rows with them

    def order_rows(self) -> dict | None:
        """Sort with NO signal, for a model building its rows; {old row: new row} or None."""
        moved = None
        if self._in_step():
            order = self._sorted_rows()
            if order != list(range(len(order))):
                self._take_order(order)
                moved = {old: new for new, old in enumerate(order)}
        self.rows_reordered()
        return moved

    def resort(self) -> dict | None:
        """Sort NOW in one layout change, persistent indexes moved; {old: new row} or None."""
        self._resort_due = False
        if not self._in_step():
            return None
        order = self._sorted_rows()
        if order == list(range(len(order))):
            return None
        moved = {old: new for new, old in enumerate(order)}
        self.layoutAboutToBeChanged[LAYOUT_CHANGE].emit([], ROWS_MOVED)    # never around an insert ▸r/node-graph
        held = self.persistentIndexList()
        self._take_order(order)
        self.rows_reordered()
        self.changePersistentIndexList(
            held, [self.index(moved.get(index.row(), index.row()),
                              index.column()) for index in held])
        self.layoutChanged[LAYOUT_CHANGE].emit([], ROWS_MOVED)    # a QML view keeps its place ▸r/sort-hint-through-proxy
        return moved

    def rows_reordered(self) -> None:
        """Rebuild what this model indexes BY ROW after the `GRID_ROWS` lists are reordered."""

    def _schedule_resort(self, *_args) -> None:
        """Sort on the next turn, ONCE however many rows came. No timer of its own. ▸r/grid-sort-cost"""
        if self._resort_due:
            return
        self._resort_due = True
        QtCore.QTimer.singleShot(0, self._resort_if_due)    # keeps the model alive until it runs

    def _resort_if_due(self) -> None:
        if self._resort_due:
            self.resort()

    def _rows_changed(self, _top, _bottom, roles=()) -> None:
        if not roles or self._sort_role() in roles:    # a thumbnail update changes no sort column
            self._schedule_resort()
