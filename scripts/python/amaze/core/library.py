"""The base asset model of every library section, plus `MaterialLibrary`."""

import json
import os
from typing import Any
from PySide6 import QtCore

from amaze.core import asset_files
from amaze.core import asset_record
from amaze.core import captures
from amaze.core import debug
from amaze.core import documents
from amaze.core import file_info
from amaze.core import grid_engine
from amaze.core import library_db
from amaze.core import library_files
from amaze.core import locations
from amaze.core import material, renderers, thumbnails, tile_icons
from amaze.core import material_files
from amaze.core import texstore
from amaze.core import usd_files
from amaze.core import versions
from amaze.helpers import hostos
from amaze import messages
from amaze.prefs import prefs

ROWS, CATEGORIES = "assets", "categories"    # a section database's rows, and its categories
BELONGING = ("comments", "icons", usd_files.NO_USD)    # the shared entries under an asset's id beside its row


def stored(row: dict) -> dict:
    """A database entry without who changed it and when: the row as the model reads it."""
    return {field: value for field, value in row.items() if field not in documents.STAMPS}


def row_of(key: str, row: dict) -> dict:
    """The database row under `key` as `Material.from_dict` takes it: with its id."""
    return dict(stored(row), id=row.get("id", key))


def as_stored(record: dict) -> dict:
    """`record` as it reads back from json, so a comparison with the database is exact."""
    return json.loads(json.dumps(record, sort_keys=True))


def filled(rows) -> tuple:
    """The (label, value) rows whose value is not empty, as a tuple: the info pane shows no empty row."""
    return tuple((label, value) for label, value in rows if value)


def file_count(count: int) -> str:
    """`1 file` or `5 files`."""
    return "1 file" if count == 1 else "%d files" % count


class AssetLibrary(grid_engine.GridEngine,
                   QtCore.QAbstractTableModel):
    """The base asset model of every library section; no renderer-specific code is here."""

    COLUMN_ROLES = {
        "name": QtCore.Qt.ItemDataRole.DisplayRole,
        "type": "RendererLabelRole",
        "category": "CategoryLabelRole",
        "favorite": "FavoriteRole",
        "version": "ActiveVersionRole",
        "comments": "NotesRole",
        "tags": "TagRole",
        "license": "LicenceRole",
        "date": "DateRole",
        "id": "IdRole",    # list-mode columns ▸p/d03-retired
    }
    GRID_ROWS = ("_assets", "_mat_paths")
    TILE_FIELDS = ("name", "tags", "category")
    KEEPS_VERSIONS = False    # only Materials keep versions ▸r/version-store
    pictureReplaced = QtCore.Signal(str, int)    # the id a capture gave a picture, the version it holds
    versionReplaced = QtCore.Signal(str, int)    # the id a switch gave another version, the one before
    TILE_MARKS = (grid_engine.MarkRule("comment", "NotesRole"),)
    TILE_FACE = ""      # the section's generic face, `ui/<TILE_FACE>.svg` from its T frame ▸r/tile-faces
    NOTES_SECTION = "" # this model's notes-store key prefix; every subclass names its own

    IdRole = QtCore.Qt.ItemDataRole.UserRole  # 256. Roles are class attributes, never set in __init__, where they shadow a subclass's
    CategoryRole = QtCore.Qt.ItemDataRole.UserRole + 1  # 257 - MultiFilterProxyModel filters on 257-260 by these names
    FavoriteRole = QtCore.Qt.ItemDataRole.UserRole + 2  # 258
    RendererRole = QtCore.Qt.ItemDataRole.UserRole + 3  # 259
    TagRole = QtCore.Qt.ItemDataRole.UserRole + 4  # 260
    DateRole = QtCore.Qt.ItemDataRole.UserRole + 5  # 261
    RendererLabelRole = QtCore.Qt.ItemDataRole.UserRole + 6  # 262
    LicenceRole = QtCore.Qt.ItemDataRole.UserRole + 7  # 263
    CategoryColorRole = QtCore.Qt.ItemDataRole.UserRole + 8  # 264: this asset's category colour, "" for none, from the dict the Categories model writes
    VersionsRole = QtCore.Qt.ItemDataRole.UserRole + 9  # 265 - how many versions; the delegate draws the chevrons badge at > 1
    NotesRole = QtCore.Qt.ItemDataRole.UserRole + 10  # 266: whether this asset carries a note, read live from the notes store
    ActiveVersionRole = QtCore.Qt.ItemDataRole.UserRole + 11  # 267: the name of the version in use, "" when none is

    CategoryLabelRole = QtCore.Qt.ItemDataRole.UserRole + 13  # 269: the Category column, its name

    def __init__(self, preferences: prefs.Prefs) -> None:
        super().__init__()
        self.preferences = preferences  # required, and shared with the panel ▸p/delete-both-duplicates
        self._removed_ids = set()    # ids this model removed, dropped from the database at its save
        self.renders_connected = False    # set by actions/materials.connect, once per model
        self._assets = self._read_rows()
        self._categories_seen = self._categories_held()
        self._remember_content_state()

        captures.signals.tiles_changed.connect(self._on_tiles_changed)    # from any panel or the shelf
        self.rebuild_thumbs()
        self.order_rows()    # in the grid's order before any view has the rows

    def thumbnail_written(self, asset_id: str) -> None:
        """A background render's PNG was written: repaint that one tile, wherever its row is now."""
        row = self.find_asset_row_by_id(asset_id)
        if row >= 0:
            self.repaint_tile(row)

    def _doc(self) -> documents.Document:
        """This model's database, from `library_db`."""
        return library_db.document(self.preferences, self.DB_FILENAME)

    def _read_rows(self) -> list:
        """One record per row in the database; an unreadable row is skipped."""
        held = self._doc()
        self.read_from = library_db.key_of(self.preferences)    # the library these rows came from
        self._matched(held)
        found = (self._record_of(key, row) for key, row in held.table(ROWS).items())
        return [record for record in found if record is not None]

    def _matched(self, held) -> None:
        """The records match the rows `held` has now: their change number and each row's entry."""
        self._rows_seen = held.last_change(ROWS)
        self._rows_held = dict(held.table(ROWS))    # an edit or a merge puts a new entry for a row

    def _record_of(self, key: str, row):
        """One database row as its record, or None, logged, when it is not a readable row."""
        if not isinstance(row, dict):
            return None
        try:
            return self._asset_from_row(row_of(key, row))
        except Exception as exc:                        # noqa: BLE001
            debug.event("database", "row not readable", file=self.DB_FILENAME,
                        asset_id=str(key), error=str(exc))
            return None

    def _categories_held(self) -> dict:
        """{category key: (its name, its colour)} as the database holds them now."""
        return {key: (str(entry.get("name") or ""), str(entry.get("color") or ""))
                for key, entry in self._doc().table(CATEGORIES).items() if isinstance(entry, dict)}

    @staticmethod
    def _asset_from_row(row: dict):
        """One stored row as one record; every load path uses this."""
        return material.Material.from_dict(row)

    def _tile_image_path(self, row: int) -> str:
        """The file a row's tile loads: its one picture, render or capture; "" if unsafe."""
        return tile_icons.tile_read_path(
            self.preferences, str(self._assets[row].mat_id), self.DB_FILENAME)

    def capture_path(self, row: int) -> str:
        """Where a capture of this row is written: its one picture; "" for no row or an unsafe id."""
        if not 0 <= row < len(self._assets):
            return ""
        asset = self._assets[row]
        mat_id = str(asset.mat_id)
        if not material.is_safe_asset_id(mat_id):
            return ""
        return tile_icons.thumbnail_path(self.preferences, mat_id, self.DB_FILENAME, asset.name)

    def _on_tiles_changed(self, keys, roles) -> None:
        """A capture was saved for one of `keys`: its tile repainted as for any new base picture."""
        if QtCore.Qt.ItemDataRole.DecorationRole not in roles:
            return    # a file's heart or comment; this model's own changes repaint its rows directly
        wanted = set(keys)
        for row in range(self.rowCount()):
            if self.tile_key(row) in wanted:
                self.pictureReplaced.emit(    # a render still running is older
                    self.tile_key(row), self.version_list(self.tile_key(row))[1])
                self.repaint_tile(row)

    def switch_model_data(self):
        """Point this model at the library Preferences names, its rows read afresh."""
        self.beginResetModel()  # required: without it proxies and selection keep stale rows ▸r/model-contracts
        try:
            self._removed_ids = set()
            self._assets = self._read_rows()
            self._categories_seen = self._categories_held()
            self._remember_content_state()  # a reload is a fresh read of the library, content included
            self._drop_content_label_caches()
            self.rebuild_thumbs()
            self.order_rows()
        finally:  # a raising load must not leave the model stuck mid-reset
            self.endResetModel()

    def rebuild_thumbs(self):
        """Every row's picture path, worked out again; nothing is read here."""
        self._folders_stamp = self._current_folders_stamp()
        self._mat_paths = [self._tile_image_path(row) for row in range(self.rowCount())]

    def _current_folders_stamp(self) -> int:
        return material.folders_stamp(self.preferences, self.DB_FILENAME)

    def _picture_paths_current(self) -> None:
        """Each row whose folder was renamed gets its picture path again; never on a paint."""
        stamp = self._current_folders_stamp()
        if stamp == getattr(self, "_folders_stamp", None):
            return
        self._folders_stamp = stamp
        for row in range(len(self._assets)):
            if row >= len(self._mat_paths) or self._tile_image_path(row) != self._mat_paths[row]:
                self.repaint_tile(row, base_changed=False)

    def repaint_tile(self, row: int, base_changed: bool = True):
        """Refresh one row's picture path and repaint it, never a whole-model rebuild."""
        if not 0 <= row < self.rowCount():
            return
        entry = self._tile_image_path(row)
        if row < len(self._mat_paths):
            self._mat_paths[row] = entry
        elif row == len(self._mat_paths):
            self._mat_paths.append(entry)    # add_asset appends the row first, so the list grows by one here
        else:
            self.rebuild_thumbs()    # the list no longer matches the rows - rebuild it
        if base_changed and self.KEEPS_VERSIONS:    # a new base picture also goes to the ACTIVE version
            versions.record_render(self.preferences, self._assets[row].mat_id)
        thumbnails.engine.discard(self._thumb_key(row))
        self.row_changed(
            row, [QtCore.Qt.ItemDataRole.DecorationRole])

    def category_color(self, row: int) -> str:
        """The colour set on this asset's category, "" for none."""
        return self._category_field(row, "color")

    def category_name(self, row: int) -> str:
        """The name of this asset's category as stored, "" for none."""
        return self._category_field(row, "name")

    def named_categories(self, asset) -> list:
        """The names of an asset's categories, as a package carries them; an unlisted one is not."""
        return [name for name in (self._category_entry(key).get("name") for key in asset.categories)
                if name]

    def _category_field(self, row: int, field: str) -> str:
        cats = self._assets[row].categories if 0 <= row < len(self._assets) else None
        return str(self._category_entry(cats[0]).get(field) or "") if cats else ""

    def _category_entry(self, key) -> dict:
        entry = self._doc().get(CATEGORIES, str(key))
        return entry if isinstance(entry, dict) else {}

    def _thumb_key(self, row: int, spec=None):
        """The key one row's picture is replaced under; every input to the picture belongs in it."""
        library_key = hostos.canonical_path_key(str(self.preferences.dir or ""))
        if spec is None:
            spec = self.tile_icon(row)
        if not tile_icons.is_custom(spec):
            return (library_key, self.DB_FILENAME, self._assets[row].mat_id,
                    "", "", "", 0)
        return (library_key, self.DB_FILENAME, self._assets[row].mat_id,
                spec["name"], spec["bg"], spec["ink"],
                tile_icons.stroke_for(self.preferences))

    def tile_face_art(self, row: int) -> str:
        """This row's generic face art, "" where it has none."""
        return self.TILE_FACE

    def can_preview(self, row: int) -> bool:
        """Whether this row can have a picture of its own."""
        return True

    def default_face(self, row: int) -> str:
        """Image where the row can have a picture, Generic where it cannot."""
        return "image" if self.can_preview(row) else "generic"

    def tile_name(self, row: int) -> str:
        """The asset's display name - what the Customize dialog's Name field shows."""
        if not 0 <= row < len(self._assets):
            return ""
        return str(self._assets[row].name or "")

    def takes_edits(self) -> bool:
        """Whether this library takes a change now; when not, the user is told why."""
        return library_db.takes_change(self, tell=True)

    def _changeable(self, row: int):
        """The record at `row` when its database takes a change now, else None: nothing changes."""
        if 0 <= row < len(self._assets) and library_db.accepts(self.preferences, self.DB_FILENAME):
            return self._assets[row]
        return None

    def edit_tiles(self, keys, name: str = "", tags=None, category: str = "", import_as: str = "") -> bool:
        """Customize on the tiles keyed `keys`, in one save; False, the user told, when refused."""
        if not self.takes_edits():
            return False
        keys = {str(key) for key in keys}
        rows = [row for row, asset in enumerate(self._assets) if str(asset.mat_id) in keys]
        single = len(keys) == 1    # as Settings was opened: a tile gone since leaves it on several
        edited = set()
        if name and single and rows and "name" in self.TILE_FIELDS:
            edited.update(rows if self.set_tile_name(rows[0], name, save=False) else ())
        if tags is not None and "tags" in self.TILE_FIELDS:
            tag = self.set_tile_tags if single else self.add_tile_tags    # several: added
            edited.update(row for row in rows if tag(row, tags, save=False))
        if category and "category" in self.TILE_FIELDS:
            edited.update(row for row in rows if self.set_tile_category(row, category, save=False))
        if import_as:
            edited.update(row for row in rows
                          if self.set_tile_import_as(row, import_as, save=False))
        if edited:
            self.commit_tile_edits({self.tile_key(row) for row in edited})
        return True

    def set_tile_name(self, row: int, name: str, save: bool = True) -> bool:
        """Rename one asset, then save; a blank or same name, or a refused change, does nothing."""
        name = (name or "").strip()
        asset = self._changeable(row) if name else None
        if asset is None or name == asset.name:
            return False
        asset.name = name
        self._edited(asset, save)
        return True

    def add_tile_tags(self, row: int, line: str, save: bool = True) -> bool:
        """Add a comma-separated line of tags to this asset's own, dropping repeats."""
        asset = self._changeable(row)
        merged = material.tag_list(list(asset.tags) + material.tag_list(line)) if asset else None
        if asset is None or merged == asset.tags:
            return False
        asset.tags = merged
        self._edited(asset, save)
        return True

    def tile_category(self, row: int) -> str:
        """The key of this asset's category, as the Customize dialog's Category list holds it."""
        if not 0 <= row < len(self._assets):
            return ""
        cats = self._assets[row].categories or []
        return str(cats[0]) if cats else ""

    def set_tile_category(self, row: int, key: str, save: bool = True) -> bool:
        """Move one asset to the category keyed `key`, then save; blank or refused: no change."""
        key = (key or "").strip()
        asset = self._changeable(row) if key else None
        if asset is None or asset.categories == [key]:
            return False
        asset.categories = [key]
        self._edited(asset, save)
        return True

    def tile_import_as(self, row: int) -> str:
        """This asset's Import As, as the Customize dialog's Import As menu holds it."""
        if not 0 <= row < len(self._assets):
            return ""
        return self._assets[row].import_as

    def why_no_usd(self, row: int) -> str:
        """Why the asset at `row` has no USD file for a Reference to point at; "" when it has."""
        return usd_files.why_none(self.preferences, self.DB_FILENAME, self._assets[row].mat_id)

    def set_tile_import_as(self, row: int, value: str, save: bool = True) -> bool:
        """Set Import As; REFERENCE only for an asset whose USD file is there."""
        asset = self._changeable(row)
        if asset is None or value == asset.import_as or (
                value == material.REFERENCE and self.why_no_usd(row)):
            return False
        asset.import_as = value
        self._edited(asset, save)
        return True

    def tile_tags(self, row: int) -> str:
        """This asset's tags as one comma-separated line, as the Customize dialog's Tags field shows."""
        if not 0 <= row < len(self._assets):
            return ""
        return ", ".join(self._assets[row].tags or [])

    def set_tile_tags(self, row: int, line: str, save: bool = True) -> bool:
        """Replace one asset's tags from a comma-separated line; an empty line clears them."""
        asset = self._changeable(row)
        if asset is None or material.tag_list(line) == asset.tags:
            return False
        asset.tags = line
        self._edited(asset, save)
        return True

    def _edited(self, asset, save: bool) -> None:
        """Save and repaint one edited record now, or with `save` False leave it to `commit_tile_edits`."""
        if save:
            self._saved_rows_changed([asset])

    def commit_tile_edits(self, keys) -> bool:
        """ONE save for the records the `save=False` setters changed, named by key, then their repaint."""
        wanted = {str(key) for key in keys}
        return self._saved_rows_changed(
            [asset for asset in self._assets if str(asset.mat_id) in wanted])

    def _saved_rows_changed(self, assets, roles=None) -> bool:
        """Save these records, then repaint each at its row AFTER the save, which can move rows."""
        stored = self.save(assets)
        rows = {str(asset.mat_id): row for row, asset in enumerate(self._assets)}
        for asset in assets:
            self.row_changed(rows.get(str(asset.mat_id), -1), roles)
        return stored

    def tile_key(self, row: int) -> str:
        """The key for this row's tile icons: the asset id, "" for no row. Store this, never a row number."""
        if not 0 <= row < len(self._assets):
            return ""
        return str(self._assets[row].mat_id)

    def _tile_icons_saved(self, rows) -> None:
        """After the icon store write: each row's picture paths are refreshed and its tile repainted."""
        for row in rows:
            self.repaint_tile(row, base_changed=False)

    def tile_picture(self, row: int, face: str = "") -> grid_engine.Picture:
        """Its custom or generic file icon; else its render or capture, then what it paints of itself."""
        spec = self.tile_icon(row)
        face = face or tile_icons.face_of(spec, self.default_face(row), self.can_preview(row))
        if face == "custom":
            return grid_engine.custom_picture(self.preferences, spec)
        if face == "generic":
            return grid_engine.Picture(art=self.tile_face_art(row))
        files = ((self._mat_paths[row], self._thumb_key(row, spec), True),)    # a capture fills the tile
        painted = self.painted_preview(row)
        if painted is not None:
            return grid_engine.Picture(files, paint=painted[1], stamp=painted[0])
        return grid_engine.Picture(files, art=self.tile_face_art(row))

    def painted_preview(self, row: int):
        """(stamp, paint) of the preview a row with no picture file paints of itself; None for none."""
        return None

    def rowCount(
        self, parent: QtCore.QModelIndex | QtCore.QPersistentModelIndex | None = None
    ) -> int:
        return len(self._assets)

    def _unlist_row(self, row: int) -> bool:
        """Take one row out of the model, marked for removal at the next save; maps NOT rebuilt."""
        if not 0 <= row < len(self._assets):
            return False
        self._removed_ids.add(str(self._assets[row].mat_id))    # RECORD THE DELETE: a row only removed from the model stays saved
        self._take_row(row)
        return True

    def _take_row(self, row: int) -> None:
        """Remove `row` with its row signals; the caller checks the row and rebuilds the maps."""
        self.beginRemoveRows(QtCore.QModelIndex(), row, row)
        try:
            del self._assets[row]    # by INDEX: by value drops the first EQUAL one
        finally:
            self.endRemoveRows()

    def _put_rows(self, at: int, records: list) -> None:
        """Insert `records` before row `at` with their row signals; the caller rebuilds the maps."""
        self.beginInsertRows(QtCore.QModelIndex(), at, at + len(records) - 1)
        try:
            self._assets[at:at] = records
        finally:
            self.endInsertRows()

    def renderer_label(self, asset) -> str:
        return str(asset.renderer or "").strip()  # the list's Type column: the kind field as it stands; MaterialLibrary overrides it

    def tile_subtitle(self, asset) -> str:
        return self.renderer_label(asset)    # the tile's second line; MaterialLibrary shortens it

    def _drop_content_label_caches(self, mat_id=None) -> None:
        """Evict per-id labels a subclass derives from asset content. The base derives none."""

    def row_data(self, row: int, role: int) -> Any:
        asset = self._assets[row]
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return asset.name

        if role == self.RendererLabelRole:
            return self.renderer_label(asset)

        if role == self.TileSubtitleRole:
            return self.tile_subtitle(asset)

        if role == self.CategoryRole:
            return asset.categories
        if role == self.CategoryColorRole:
            return self.category_color(row)
        if role == self.CategoryLabelRole:
            return self.category_name(row)

        if role == self.TagRole:
            return asset.tags

        if role == self.LicenceRole:
            return str(asset.license or "")

        if role == self.FavoriteRole:
            return locations.is_favourite(  # the USER'S star, in the database, never the record
                self.preferences, asset.mat_id, self.DB_FILENAME)

        if role == self.VersionsRole:
            mat_id = str(asset.mat_id)
            cached = self._version_count_cache.get(mat_id) if self.KEEPS_VERSIONS else 0
            if cached is None:
                cached = versions.version_count(self.preferences, mat_id)
                self._version_count_cache[mat_id] = cached
            return cached

        if role == self.ActiveVersionRole:
            mat_id = str(asset.mat_id)
            cached = self._active_version_cache.get(mat_id) if self.KEEPS_VERSIONS else ""
            if cached is None:
                cached = versions.active_version_name(self.preferences, mat_id)
                self._active_version_cache[mat_id] = cached
            return cached

        if role == self.RendererRole:
            return str(asset.renderer)

        if role == self.DateRole:
            return str(asset.date)

        if role == self.IdRole:
            return str(asset.mat_id)

        if role == self.NotesRole:
            from amaze.core import notes
            return notes.has_note(
                self.preferences,
                notes.note_key(self.NOTES_SECTION, asset.mat_id))
        return None

    def _stage_rows(self, held, assets=None) -> None:
        """Put the records, every one or `assets`, as this user's change, drop the removed rows."""
        matched = held.last_change(ROWS) == self._rows_seen
        for asset in self._assets if assets is None else assets:
            held.put(ROWS, str(asset.mat_id), as_stored(asset.get_as_dict()))
        for key in self._removed_ids:
            held.drop(ROWS, key)
        self._removed_ids = set()
        if matched:    # the rows took this model's own records, so they still match them
            self._matched(held)

    def save(self, assets=None) -> bool:
        """Stage the records, or `assets`, for the timer to save; False when it takes no change."""
        if not library_db.takes_change(self):
            return False
        held = self._doc()
        with library_db.library_for(self.preferences).holding():
            self._stage_rows(held, assets)
        library_db.changed(self.preferences, self.DB_FILENAME)
        return True

    def apply_refresh(self) -> bool:
        """Load the database's changes that this model lacks; True when the model changed."""
        self._picture_paths_current()    # a rename here or in another session moved a folder
        held = self._doc()
        added, fields, gone = [], [], []
        if held.last_change(ROWS) != self._rows_seen:    # changed since they matched the records
            table = held.table(ROWS)
            have = {str(asset.mat_id): asset for asset in self._assets}
            gone = [{"id": key} for key in have if not isinstance(table.get(key), dict)]
            for key, row in table.items():
                if self._rows_held.get(key) is row or not isinstance(row, dict):
                    continue    # the same entry as when the records last matched
                if key not in have:
                    if key not in self._removed_ids:
                        added.append(row_of(key, row))
                    continue
                theirs = self._record_of(key, row)    # read as a record, so `[""]` is no tags
                if theirs is not None:
                    mine = as_stored(have[key].get_as_dict())
                    fields.extend((key, field, value)
                                  for field, value in as_stored(theirs.get_as_dict()).items()
                                  if mine.get(field) != value)
            self._insert_added_rows(added)
            self._apply_field_changes(fields)
            self._drop_rows(gone)
            self._matched(held)
        repainted = self.repaint_categories()
        return bool(added or fields or gone or repainted)

    def repaint_categories(self) -> bool:
        """Repaint what the categories' names and colours changed since last seen; whether any did."""
        held, seen = self._categories_held(), self._categories_seen
        self._categories_seen = held
        recoloured = {key: one[1] for key, one in held.items()} != {
            key: one[1] for key, one in seen.items()}
        renamed = {key: one[0] for key, one in held.items()} != {
            key: one[0] for key, one in seen.items()}
        if recoloured and self.rowCount():    # that role only: a colour never resizes a column
            self.dataChanged.emit(
                self.index(0, 0), self.index(self.rowCount() - 1, 0),
                [self.CategoryColorRole])
        if renamed and self.rowCount():
            self._repaint_rows(0, self.rowCount() - 1, [self.CategoryLabelRole])
        return recoloured or renamed

    def _apply_field_changes(self, fields: list) -> None:
        """Apply other sessions' `(id, field, value)` changes to the records in place; notify views."""
        if not isinstance(fields, list) or not fields:  # a list, by contract, like `_insert_added_rows`
            return
        wanted: dict = {}
        for asset_id, field, value in fields:
            wanted.setdefault(str(asset_id), {})[field] = value
        for row, asset in enumerate(self._assets):
            changes = wanted.get(str(asset.mat_id))
            if not changes:
                continue
            try:
                fresh = self._asset_from_row(
                    dict(asset.get_as_dict(), **changes))
            except Exception as exc:                        # noqa: BLE001
                debug.event("database", "changed field not readable",
                            file=self.DB_FILENAME, error=str(exc),
                            asset_id=str(asset.mat_id))
                continue
            asset.__dict__.update(fresh.__dict__)
            self._drop_row_caches(asset.mat_id)    # its files may have changed with it: Type, versions
            self.row_changed(row)    # the whole row: a loaded field can affect any column

    def _append_record(self, record) -> int:
        """Add a new record, sorted into place at once; returns its row AFTER the sort."""
        row = len(self._assets)
        self._put_rows(row, [record])
        self.repaint_tile(row)
        moved = self.resort()    # now, so no caller keeps a row number that is about to change
        return moved.get(row, row) if moved else row

    def _remove_unsaved_record(self, record) -> None:
        """Remove a new record whose save failed from the model and the database, by identity."""
        row = next((i for i, held in enumerate(self._assets)
                    if held is record), -1)
        if row >= 0:
            self._take_row(row)
            self.rebuild_thumbs()
        self._content_state.pop(str(record.mat_id), None)
        with library_db.library_for(self.preferences).holding():
            self._doc().drop(ROWS, str(record.mat_id))
            self._doc().drop(usd_files.NO_USD, str(record.mat_id))

    def save_new(self, record, save) -> bool:
        """`save(staging, folder)` writes a new asset's files, kept with its row as one change."""
        folder = material.claim_asset_dir(self.preferences, self.DB_FILENAME, record.mat_id,
                                          record.name)
        staging = []
        try:
            saved = save(staging, folder)
        except BaseException:    # a failure or a cancel leaves no file and no folder
            asset_record.discard(staging)
            material.release_asset_dir(self.preferences, self.DB_FILENAME, record.mat_id)
            raise
        if saved and not self.add_saved(record, staging):
            debug.event("save", "asset not saved - its database took neither row nor files",
                        name=record.name, mat_id=record.mat_id)
            library_db.refuse(self.preferences, messages.ASSET_NOT_SAVED_DATABASE_REFUSED % record.name)
            saved = False
        if not saved:
            asset_record.discard(staging)
            material.release_asset_dir(self.preferences, self.DB_FILENAME, record.mat_id)
        return bool(saved)

    def add_saved(self, record, staged=()) -> bool:
        """Save a new record and the files its save staged as ONE change; False: neither was saved."""
        return self.add_all([record], staged)

    def add_all(self, records: list, staged=()) -> bool:
        """Save new records, with the files the last one staged, as ONE change; False: none was."""
        if not library_db.takes_change(self):
            asset_record.discard(staged)
            for record in records:    # the save that staged them noted an entry
                self._remove_unsaved_record(record)
            return False
        self._insert_records(records)
        last = records[-1]
        row = as_stored(last.get_as_dict())
        guard = library_db.guard_of(self.preferences)
        with library_db.library_for(self.preferences).holding():
            self._stage_rows(self._doc(), records)
        sections = library_db.record_sections(self._doc(), row)
        saved = library_db.save(self.preferences, self.DB_FILENAME, also=lambda change: (
            asset_record.add_staged(change, guard, staged, sections)))
        if not saved:
            asset_record.discard(staged)
            for record in records:
                self._remove_unsaved_record(record)
            return False
        self.rebase_content(last.mat_id)    # its files are on disk now
        return True

    def add_shipped(self, mark: str, records: list, pages: dict, category_model) -> int:
        """Records shipped with Amaze, added once per library, only when it takes them; how many."""
        from amaze.core import library_settings, notes
        if not records or library_settings.marked(self.preferences, mark) or \
                not library_db.takes_change(self):
            return 0
        for record in records:    # each in the category of its name, made before the rows
            record.categories = [category_model.check_add_category(name)
                                 for name in record.categories]
        if not self.add_all(records):
            return 0
        if pages:
            notes.set_notes(self.preferences, pages)    # after the rows: a comment needs its row
        if not library_settings.mark(self.preferences, mark, added=len(records)):
            debug.event("library", "shipped records not marked", store=self.DB_FILENAME)
        return len(records)

    def _insert_added_rows(self, rows: list) -> None:
        """Insert rows another session added, with the row signals; an unparseable row is skipped."""
        if not isinstance(rows, list):  # a list, by contract
            return
        parsed = []
        for row in rows:
            try:
                parsed.append(self._asset_from_row(row))
            except Exception as exc:                        # noqa: BLE001
                debug.event("database", "added row not readable",
                            file=self.DB_FILENAME, error=str(exc),
                            asset_id=str(row.get("id", "")))
        self._insert_records(parsed)

    def _insert_records(self, records: list) -> None:
        """Append records in one block with its row signals, then rebuild the maps, sort once."""
        if not records:
            return
        self._put_rows(len(self._assets), records)
        for record in records:    # each new row's .mat as it is now: a later change is seen
            self.rebase_content(record.mat_id)
        self.rebuild_thumbs()
        self.resort()    # now: the save that added them may still hold its own rows

    def _drop_rows(self, rows: list) -> None:
        """Remove rows another session deleted, with the row signals; nothing on disk is touched."""
        if not isinstance(rows, list):  # a list, by contract
            return
        ids = {str(row.get("id", "")) for row in rows
               if isinstance(row, dict)}
        ids.discard("")
        if not ids:
            return
        removed = False
        for index in range(len(self._assets) - 1, -1, -1):  # one pass, highest row first so indices stay valid
            if str(self._assets[index].mat_id) not in ids:
                continue
            self._take_row(index)
            removed = True
        if removed:
            self.rebuild_thumbs()

    @property
    def assets(self) -> list:
        """This model's records, in row order - the live list, not a copy."""
        return self._assets

    def asset_files(self, mat_id: str) -> dict:
        """`asset_files_for` this library; a new per-asset file is added THERE and nowhere else."""
        return asset_files.asset_files_for(self.preferences, mat_id, self.DB_FILENAME)

    def info_header(self, row: int) -> tuple:
        """(name, type) heading a row in the info pane: what the comments pane shows for it."""
        return (str(self.row_data(row, QtCore.Qt.ItemDataRole.DisplayRole) or ""),
                str(self.row_data(row, self.RendererLabelRole) or ""))

    def info_rows(self, row: int) -> tuple:
        """(before, after, request) the info pane shows for one row; a row with no value is left out."""
        asset = self._assets[row]
        facts, request = self._info_facts(row, asset)
        size = (file_info.size_rows(self.folder_files(asset))    # a material's or node's whole folder
                if self.DB_FILENAME in library_files.ASSET_SECTIONS else [])
        before = [("Name", str(self.row_data(row, QtCore.Qt.ItemDataRole.DisplayRole) or "")),
                  ("Date", str(asset.date or "").split(" ")[0])] + size + facts    # stored with its time
        after = (("Version", self._info_version(row)),
                 ("License", str(asset.license or "").strip()),
                 ("ID", str(asset.mat_id)))
        return filled(before), filled(after), request

    def _info_facts(self, row: int, asset) -> tuple:
        """([rows after Date and Size], the read that adds rows or None); each section its own."""
        return [], None

    def _info_version(self, row: int) -> str:
        """The Version column's text without its leading word; "" when it only repeats the name."""
        role = self._column_role("version")
        text = str(self.row_data(row, role) or "").strip() if role else ""
        if text.startswith("Version "):    # `versions` names an unnamed version "Version 2"
            text = text[len("Version "):]
        name = str(self.row_data(row, QtCore.Qt.ItemDataRole.DisplayRole) or "")
        return "" if text == name else text    # a Code version is named after its snippet

    def texture_paths(self, asset) -> list:
        """The texture files the record lists, as absolute paths; nothing is opened."""
        tokens = asset._extra.get("textures")
        own = self.asset_directories(asset.mat_id).get("folder", "")
        return [texstore.resolve(str(token), self.preferences, own)
                for token in (tokens if isinstance(tokens, list) else ()) if token]

    def folder_files(self, asset) -> list:
        """Every file in the asset's folder: versions, textures and comment pictures included."""
        folder = self.asset_directories(asset.mat_id).get("folder", "")
        return [os.path.join(here, name)
                for here, _folders, names in os.walk(folder) for name in names] if folder else []

    def info_paths(self, row: int) -> list:
        """Every file one row owns, for the read that adds up their sizes."""
        return self.folder_files(self._assets[row])

    def asset_directories(self, mat_id: str) -> dict:
        """{kind: absolute path} of every directory of asset `mat_id`: its own folder."""
        mat_id = str(mat_id)
        if not material.is_safe_asset_id(mat_id):
            return {}
        try:
            return {"folder": material.asset_dir(self.preferences, self.DB_FILENAME, mat_id)}
        except hostos.PathOutsideBase as exc:  # no valid directory path; must not raise out of a delete
            debug.event("library", "version store path refused",
                        mat_id=mat_id, error=str(exc))
            return {}

    def remove_rows(self, rows) -> int:
        """Delete these rows and move their files to the library's trash as ONE change; how many."""
        going = [(row, self._assets[row])
                 for row in sorted({int(r) for r in rows})
                 if 0 <= row < len(self._assets)]
        if not going:
            return 0
        if not library_db.takes_change(self):
            self._report_refused_delete(going[-1][1])
            return 0
        trash, taken = self._unlist_for_delete(going)
        if not library_db.save(self.preferences, self.DB_FILENAME, also=trash):
            self._restore_unsaved_removals(going, taken)    # nothing on disk changed: the change is all or nothing
            self._report_refused_delete(going[-1][1])
            return 0
        return len(going) - self.relist_kept(taken)

    def _unlist_for_delete(self, going) -> tuple:
        """Take `(row, record)` pairs out and stage their delete, unsaved: (the save's `also`, taken)."""
        guard = library_db.guard_of(self.preferences)
        owned = [(str(asset.mat_id), guard.inside(path)) for _row, asset in going
                 for path in self._owned_paths(asset.mat_id) if os.path.lexists(path)]
        for row, _asset in reversed(going):    # highest first, so every row number stays valid
            self._unlist_row(row)
        self.rebuild_thumbs()
        with library_db.library_for(self.preferences).holding():
            self._stage_rows(self._doc())
            taken = self._unlist_what_belongs(going)    # its comments' pictures are in its folder

        def trash(change):
            listed = self._doc().table(ROWS)    # at each try: a merge keeps an asset edited elsewhere
            for key, relative in owned:
                if relative and key not in listed:
                    change.trash(relative)
        return trash, taken

    def _owned_paths(self, mat_id) -> list:
        """What a delete trashes: the asset's whole folder."""
        return list(self.asset_directories(mat_id).values())

    def _report_refused_delete(self, asset) -> None:
        """Tell the user, at every try, a delete did not happen: the list could not be written."""
        debug.event("library", "delete refused - the library list "
                    "could not be written", name=asset.name,
                    mat_id=str(asset.mat_id))
        library_db.refuse(self.preferences, debug.Damage(self._delete_refused_text(asset)))

    def _delete_refused_text(self, asset) -> str:
        """The sentence for a delete the database refused; a section overrides it with its own."""
        return messages.ASSET_NOT_DELETED_LIST_NOT_UPDATED % asset.name

    def _unlist_what_belongs(self, going) -> dict:
        """Drop each deleted asset's entries beside its row, every user's favorite too; {id: they}."""
        held, taken = self._doc(), {}
        for _row, asset in going:
            key = str(asset.mat_id)
            taken[key] = ({section: held.get(section, key) for section in BELONGING},
                          held.take_everyones("favorites", key))
            for section in BELONGING:
                held.drop(section, key)
        return taken

    def _relist_what_belongs(self, taken) -> None:
        """Put back what `_unlist_what_belongs` took, unsaved."""
        held = self._doc()
        with library_db.library_for(self.preferences).holding():
            for key, (entries, stars) in taken.items():
                for section, entry in entries.items():
                    if entry is not None:
                        held.put(section, key, entry)
                held.put_everyones("favorites", key, stars)

    def relist_kept(self, taken) -> int:
        """After a saved delete: what belongs to each asset the merge kept listed goes back; how many."""
        listed = self._doc().table(ROWS)    # another session edited it since, and an edit is kept
        kept = {key: was for key, was in taken.items() if key in listed}
        if kept:
            self._relist_what_belongs(kept)
            library_db.changed(self.preferences, self.DB_FILENAME)
        return len(kept)

    def _restore_unsaved_removals(self, going, taken=None) -> None:
        """Put back `(row, record)` pairs whose delete failed to save, in the model and the database."""
        self._relist_what_belongs(taken or {})
        for row, asset in going:    # ascending, so each returns to its old row
            if self.find_asset_row_by_id(asset.mat_id) < 0:    # else the refused save read it again
                self._put_rows(min(max(row, 0), len(self._assets)), [asset])
        self.rebuild_thumbs()
        self.resort()
        with library_db.library_for(self.preferences).holding():
            self._stage_rows(self._doc())    # else the next save performs the failed delete

    def remove_category(self, key: str) -> None:
        """Take the category keyed `key` off every asset in the library. Does not save."""
        self._change_assets_in(key, lambda asset: asset.remove_category(key))

    def rename_category(self, old: str, new: str) -> None:
        """Move every asset in the category keyed `old` into the one keyed `new`. Does not save."""
        self._change_assets_in(old, lambda asset: asset.rename_category(old, new))

    def _change_assets_in(self, key: str, change) -> None:
        """`change(asset)` on each asset in the category keyed `key`, then one repaint over their rows."""
        rows = [row for row, asset in enumerate(self._assets) if key in asset.categories]
        for row in rows:
            change(self._assets[row])
        if rows:    # after the last one: a view reads the rows, and may filter again, as it is told
            self._repaint_rows(rows[0], rows[-1], [self.CategoryRole, self.CategoryLabelRole,
                                                   self.CategoryColorRole])

    def find_asset_row_by_id(self, mat_id: str) -> int:
        """Row of the asset with the given id, or -1."""
        for row, asset in enumerate(self._assets):
            if str(asset.mat_id) == str(mat_id):
                return row
        return -1

    def _version_row(self, mat_id: str) -> int:
        """The row `mat_id` has now, or -1 when it is gone or this section keeps no versions."""
        return self.find_asset_row_by_id(mat_id) if self.KEEPS_VERSIONS else -1

    def version_list(self, mat_id: str) -> tuple:
        """([{n, name, author, date}] oldest first, the active number) of the asset `mat_id`."""
        if self._version_row(mat_id) < 0:
            return [], 0
        return (versions.list_versions(self.preferences, mat_id),
                versions.active_version(self.preferences, mat_id))

    def switch_version(self, mat_id: str, number: int, usd_for) -> bool:
        """Put version `number` on `mat_id`, with what `usd_for(prefs, mat, n)` gives: `asset_usd.staged`."""
        row = self._version_row(mat_id)
        if row < 0:
            return False
        if versions.base_holds(self.preferences, mat_id, number):
            return True    # the material holds this version already: nothing to put on it
        if not versions.takes_select(self.preferences, mat_id, number):
            return False
        usd = usd_for(self.preferences, self._assets[row], number)
        library_db.flush(self.preferences)    # the material's files as the switch will find them
        versions.keep_base(self.preferences, mat_id)    # so they have a number; the switch checks it
        before = versions.active_version(self.preferences, mat_id)
        if not versions.switch_active(self.preferences, mat_id, number, usd=usd):
            asset_record.discard(usd[0])
            return False
        self.versionReplaced.emit(str(mat_id), before)    # a render still running is of that one
        self.apply_refresh()    # the row's fields a version keeps, saved with its files
        self.rebase_content(mat_id)
        self.content_updated(self.find_asset_row_by_id(mat_id),    # the save may have moved the row
                             base_changed=False)    # the archive's own picture, no fresh render
        return True

    def delete_version(self, mat_id: str, number: int, usd_for) -> bool:
        """Delete `mat_id`'s version `number`; the one in use is first replaced by the newest left."""
        listed, active = self.version_list(mat_id)
        left = [int(entry.get("n", 0)) for entry in reversed(listed)
                if int(entry.get("n", 0)) != number]
        if not left or (number == active and not self.switch_version(mat_id, left[0], usd_for)):
            return False
        if not versions.delete_version(self.preferences, mat_id, number):
            return False
        self.versions_changed(mat_id)
        return True

    def rename_version(self, mat_id: str, number: int, name: str) -> bool:
        """Rename one version of `mat_id`, clear the cache and repaint the view."""
        if self._version_row(mat_id) < 0 or not versions.rename_version(
                self.preferences, mat_id, number, name):
            return False
        self.versions_changed(mat_id)
        return True

    def versions_changed(self, mat_id: str) -> None:
        """Drop the row's two ledger caches and repaint both version columns, wherever the row is now."""
        self._drop_version_caches(mat_id)
        self.row_changed(self.find_asset_row_by_id(mat_id),
                         [self.VersionsRole, self.ActiveVersionRole])

    def _drop_version_caches(self, mat_id) -> None:
        """Forget the row's version count and active version name; the next paint reads the ledger."""
        self._version_count_cache.pop(str(mat_id), None)
        self._active_version_cache.pop(str(mat_id), None)

    def _drop_row_caches(self, mat_id) -> None:
        """Forget everything cached of one row's files: its labels and its two version caches."""
        self._drop_content_label_caches(mat_id)
        self._drop_version_caches(mat_id)

    def _content_stat(self, mat_id: str):
        """(mtime_ns, size) of an asset's .mat, or None when absent; builds that one path only."""
        if not material.is_safe_asset_id(str(mat_id)):
            return None
        try:
            return hostos.disk_state(material.payload_path(
                self.preferences, mat_id, library_files.NETWORK_SUFFIX, self.DB_FILENAME))
        except (hostos.PathOutsideBase, TypeError, KeyError):    # Code and Colors own no `.mat`
            return None

    def content_changed_on_disk(self, mat_id) -> bool:
        """Whether `mat_id`'s .mat changed on disk since this session last read or wrote it."""
        known = self._content_state.get(str(mat_id))
        current = self._content_stat(mat_id)
        return known is not None and current is not None and current != known

    def rebase_content(self, mat_id) -> None:
        """`mat_id`'s .mat as it is on disk now: the state `content_changed_on_disk` compares with."""
        self._content_state[str(mat_id)] = self._content_stat(mat_id)

    def content_updated(self, row: int, base_changed: bool = True) -> None:
        """Row `row`'s files were rewritten: what is read from them is read again, its tile repainted."""
        self._drop_content_label_caches(self._assets[row].mat_id)
        self.repaint_tile(row, base_changed)
        self.versions_changed(self._assets[row].mat_id)    # the version in use is read from the files

    def _remember_content_state(self) -> None:
        """Record each .mat's state for the stale-write check; clear the two per-id version caches."""
        self._content_state = {
            str(asset.mat_id): self._content_stat(asset.mat_id)
            for asset in self._assets
        }
        self._version_count_cache = {}  # per id, so a paint pass never opens the ledger; invalidated per write
        self._active_version_cache = {}
        have = versions.stored_ids(self.preferences) if self.KEEPS_VERSIONS else set()    # seeds both
        for asset in self._assets:
            if str(asset.mat_id) not in have:
                self._version_count_cache[str(asset.mat_id)] = 0
                self._active_version_cache[str(asset.mat_id)] = ""


class MaterialLibrary(AssetLibrary):
    """The Material tab's model: records, their renderer labels, and the repaint after a render."""

    NOTES_SECTION = "material"
    TILE_FACE = "face_material"    # T06
    KEEPS_VERSIONS = True

    DB_FILENAME = library_files.MATERIALS

    def __init__(self, preferences) -> None:
        super().__init__(preferences)
        self._usd_cache = {}  # both derived by reading the saved files, so cached per material id
        self._shader_type_cache = {}

    def _drop_content_label_caches(self, mat_id=None) -> None:
        if not hasattr(self, "_usd_cache"):  # the base constructor reloads before this subclass's __init__ makes the caches
            return
        if mat_id is None:
            self._usd_cache = {}
            self._shader_type_cache = {}
        else:
            self._usd_cache.pop(mat_id, None)
            self._shader_type_cache.pop(mat_id, None)

    def is_usd_material(self, asset) -> bool:
        """True if the material is a USD-builder type, from its saved builder type, cached per id."""
        mid = asset.mat_id
        if mid in self._usd_cache:
            return self._usd_cache[mid]
        try:
            node_type = material_files.get_saved_node_type(self.preferences, asset, self.DB_FILENAME)
            result = node_type in material_files.LOP_CAPABLE_NODE_TYPES
        except Exception:
            result = False
        self._usd_cache[mid] = result
        return result

    def shader_type_label(self, asset) -> str:
        """Shader-type suffix (PBR, Standard Surface...) cached per id; '' for a renderer with no table."""
        if not material_files.shader_type_table(asset.renderer):
            return ""
        mid = asset.mat_id
        if mid in self._shader_type_cache:
            return self._shader_type_cache[mid]
        try:
            result = material_files.get_shader_type_label(self.preferences, asset)
        except Exception:
            result = ""
        self._shader_type_cache[mid] = result
        return result

    def tile_subtitle(self, asset) -> str:
        """The renderer's name alone, `Redshift`: the tile's second line shares its line with the icon."""
        return renderers.label(str(asset.renderer or "").strip())

    TILE_MARKS = AssetLibrary.TILE_MARKS + (
        grid_engine.MarkRule("versions", "VersionsRole", least=versions.VERSIONS_TO_PICK),)

    def tile_marks(self, row: int) -> str:
        """The renderer's icon, the right-most, then the row's marks."""
        icon = renderers.tile_icon(self._assets[row].renderer)
        return ",".join(part for part in (icon, super().tile_marks(row)) if part)

    def _info_facts(self, row: int, asset) -> tuple:
        """Renderer and Textures, and the read that finds the largest texture."""
        textures = [path for path in self.texture_paths(asset) if os.path.isfile(path)]
        facts = [("Renderer", self.tile_subtitle(asset)),
                 ("Textures", file_count(len(textures)) if textures else "")]
        return facts, file_info.request_for_textures(textures)

    def renderer_label(self, asset) -> str:
        """'USD ' for a USD-builder type, ':<shader>' where a table names it: `USD Redshift:PBR`."""
        renderer = renderers.label(str(asset.renderer or "").strip())
        if not renderer:
            return ""
        label = ("USD " + renderer) if self.is_usd_material(asset) else renderer
        shader_type = self.shader_type_label(asset)
        if shader_type:
            label += ":" + shader_type
        return label
