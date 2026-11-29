"""Models for the File section: a folder list and a files model whose rows behave by file kind."""

from __future__ import annotations

import functools
import os
import stat

from PySide6 import QtCore, QtGui

from amaze import messages
from amaze.core import captures, debug, file_info, file_moves, folders, geo_library, scene_files
from amaze.core import grid_engine
from amaze.core import locations
from amaze.core import texture_library, thumbnails, tile_icons
from amaze.helpers import hostos


def kind_for(name: str) -> str:
    """Which per-type behaviour a filename gets, by each section's own extensions; runs per file."""
    if hostos.has_extension(name, scene_files.HIP_EXTENSIONS):
        return locations.KIND_HIP
    if hostos.has_extension(name, texture_library.IMAGE_EXTENSIONS):
        return locations.KIND_IMAGE
    if hostos.has_extension(name, geo_library.GEO_EXTENSIONS):
        return locations.KIND_GEO
    return locations.KIND_OTHER


def new_name_refusal(name: str) -> str:
    """Why `name` cannot name a new folder or scene in one folder, or "": a slash divides folders."""
    return messages.NEW_NAME_HAS_A_SLASH % name if "/" in name or os.sep in name else ""


def make_folder(folder: str, name: str) -> str:
    """A new folder `name` inside `folder`: "", or why nothing was made."""
    refusal = new_name_refusal(name)
    if refusal:
        return refusal
    path = os.path.join(folder, name)
    try:
        os.mkdir(path)    # never over anything, even a name taken a moment ago
    except FileExistsError:
        return messages.NEW_FOLDER_TAKEN % (name, folder)
    except OSError as exc:
        return messages.NEW_FOLDER_FAILED % (name, exc)
    debug.event("file", "folder made", path=path)
    return ""


def _stat_once(known: dict):
    """An `os.stat` that reads the disk once per path, cached in `known`; a missing file raises."""
    def stat_of(path):
        if path not in known:
            try:
                known[path] = os.stat(path)
            except OSError:
                known[path] = None
        if known[path] is None:
            raise FileNotFoundError(path)
        return known[path]
    return stat_of


GEO_FAILURE_TAG = "png-scratch"  # untagged failures came from a scratch Qt could not read; retried once
IMAGE_FAILURE_TAG = "refused"  # untagged failures include converters that only timed out; retried once
RAT_EXTENSION = ".rat"  # Houdini's own texture format: a generic face unless Render RAT Files is on


def _is_rat(name: str) -> bool:
    return name.lower().endswith(RAT_EXTENSION)


def sweep_folder_cache(preferences, folder: str, remaining) -> int:
    """Delete a removed location's cached thumbnails not covered by another folder; returns the count."""
    prefix = hostos.canonical_path_key(folder).rstrip("/") + "/"
    keep_prefixes = [
        hostos.canonical_path_key(r).rstrip("/") + "/"
        for r in remaining if r
    ]
    removed = 0
    root = hostos.cache_root()
    try:
        cache_dirs = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return 0
    import json as json_mod
    for name in cache_dirs:
        if not name.startswith(("texture_thumbnails_", "geo_thumbnails_")):
            continue
        cache_dir = os.path.join(root, name)
        manifest_path = os.path.join(cache_dir, "manifest.json")
        on_disk = os.path.isfile(manifest_path)
        manifest = {}
        try:
            if on_disk:
                with open(manifest_path, encoding="utf-8") as handle:
                    manifest = json_mod.load(handle)
            if not isinstance(manifest, dict):
                raise ValueError("not a manifest")
        except (OSError, ValueError) as exc:
            debug.event("file", "sweep skipped an unreadable manifest",
                        dir=name, error=str(exc))
            continue
        live = texture_library.live_caches(cache_dir)    # an open grid's cache would otherwise write them back
        held = set(manifest)
        for cache in live:
            held.update(cache.paths())
        to_remove = sorted(
            path for path in held
            if path.startswith(prefix)
            and not any(path.startswith(k) for k in keep_prefixes)
        )
        if not to_remove:
            continue
        for path in to_remove:
            png = os.path.join(
                cache_dir,
                texture_library.ThumbnailCache._cache_filename(path))    # the cache's own naming
            try:
                if os.path.exists(png):
                    os.remove(png)
                removed += 1
            except OSError as exc:
                debug.event("file", "sweep could not remove", path=png,
                            error=str(exc))
            manifest.pop(path, None)
        try:
            if on_disk:
                hostos.write_json_atomic(manifest_path, manifest)
        except OSError as exc:
            debug.event("file", "sweep could not rewrite the manifest",
                        dir=name, error=str(exc))
        for cache in live:
            cache.forget(to_remove)
    if removed:
        debug.event("file", "removed folder's cache swept",
                    folder=folder, thumbnails=removed)
    return removed


def move_thumbnails(preferences, pairs) -> int:
    """Move the cached pictures of moved files: in every cache, each picture and manifest entry."""
    key = texture_library.ThumbnailCache._key
    moves = {key(old): key(new) for old, new in pairs if key(old) != key(new)}
    root = hostos.cache_root()
    try:
        names = sorted(os.listdir(root), key=str.lower) if moves else []
    except OSError:
        return 0
    import json as json_mod
    moved_count = 0
    for name in names:
        if not name.startswith(("texture_thumbnails_", "geo_thumbnails_")):
            continue
        cache_dir = os.path.join(root, name)
        live = texture_library.live_caches(cache_dir)
        for cache in live:
            cache.save()    # an open cache writes its unsaved entries to the file first
        manifest_path = os.path.join(cache_dir, "manifest.json")
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json_mod.load(handle)
        except (OSError, ValueError):
            continue    # none yet, or one the cache itself cannot read
        if not isinstance(manifest, dict):
            continue

        def picture(path, cache_dir=cache_dir):
            return os.path.join(cache_dir, texture_library.ThumbnailCache._cache_filename(path))

        changed = False
        for old, new in moves.items():
            entry = manifest.pop(old, None)
            if entry is None:
                continue
            changed = True
            if not entry.get("failed"):    # a failure is an entry with no picture
                try:
                    os.replace(picture(old), picture(new))
                except OSError:
                    continue    # no picture to move: the entry is dropped, and the file is rendered again
            manifest[new] = entry
            moved_count += 1
        if not changed:
            continue
        try:
            hostos.write_json_atomic(manifest_path, manifest, indent=None)
        except OSError as exc:
            debug.event("file", "moved pictures' manifest not written", dir=name, error=str(exc))
            continue
        for cache in live:
            cache.moved(moves)
            for path in [*moves, *moves.values()]:    # the grid's decoded copies, old and new paths
                thumbnails.engine.discard(
                    ("geo", path, cache.cache_dir) if name.startswith("geo_")
                    else ("tex", path, cache.size))
    return moved_count


file_moves.move_hooks["thumbnails"] = move_thumbnails    # a file move also moves its cached pictures


class FileFolders(folders.FolderTreeModel):
    """The File section's sidebar: each location and subfolder counts every file in its own folder."""

    folders_attr = "file_folders"
    favorites_attr = "file_favorites"
    last_folder_attr = "last_file_folder"
    add_folder_method = "add_file_folder"
    remove_folder_method = "remove_file_folder"
    relocate_folder_method = "relocate_file_folder"
    move_folder_method = "move_file_folder"
    color_folder_method = "set_file_folder_color"

    @staticmethod
    def matches(filename: str) -> bool:
        """Every file but a hidden one, as the grid lists them."""
        return not filename.startswith(".")

    def display_name(self, path: str) -> str:
        """The name the location was given, else its folder's name."""
        record = self._record(path)
        if record.get("name"):
            return record["name"]
        return os.path.basename(path.rstrip("/\\")) or path

    def remove_folder(self, row: int) -> bool:
        path = self.registered_at(row)
        if not path:
            return False    # All and the scene row are not locations
        if not super().remove_folder(row):
            return False    # a failed removal keeps the location, so every key under it stays
        if not locations.rekey_to_covering_location(self.preferences, path):
            return True    # a failed move removes no keys, so no file a remaining location lists loses its key
        locations.retire_prefix(self.preferences, path)    # what is still keyed under it, then its path row
        sweep_folder_cache(    # its cached thumbnails, except those a remaining location covers; captures stay
            self.preferences, path, list(self._folders()))
        return True

    def _on_folder_relocated(self, old_path: str, new_path: str) -> None:
        """Nothing to update: every file key uses a location id, which a relocate does not change."""


class FileFiles(grid_engine.GridEngine,
               QtCore.QAbstractTableModel):
    """All files in the selected folder, or every registered folder in All mode, each handled by kind."""

    COLUMN_ROLES = {
        "name": QtCore.Qt.ItemDataRole.DisplayRole,
        "type": "FormatRole",
        "favorite": "FavoriteRole",
        "open": "OpenSceneRole",
        "comments": "NotesRole",
    }
    GRID_ROWS = ("_files", "_kinds", "_row_specs")

    FormatRole = QtCore.Qt.ItemDataRole.UserRole + 1
    PathRole = QtCore.Qt.ItemDataRole.UserRole + 2
    FavoriteRole = QtCore.Qt.ItemDataRole.UserRole + 3
    FolderRole = QtCore.Qt.ItemDataRole.UserRole + 4
    OpenSceneRole = QtCore.Qt.ItemDataRole.UserRole + 5  # True for the scene Houdini currently has open (hip rows only)
    KindRole = QtCore.Qt.ItemDataRole.UserRole + 6  # KIND_* string for the row - the per-type dispatch key for menus, double-click and drag
    CropRole = QtCore.Qt.ItemDataRole.UserRole + 7  # crop this row's image to fill the tile
    NotesRole = QtCore.Qt.ItemDataRole.UserRole + 10  # the library family's numbering: +8 category colour, +10 notes
    CategoryColorRole = QtCore.Qt.ItemDataRole.UserRole + 8  # the owning location's colour band; same number as MaterialLibrary's

    progress_changed = QtCore.Signal(int, int)  # (done, total) of the current image batch or geometry pass; drives the bar above the grid

    def __init__(self, preferences, parent=None) -> None:
        super().__init__(parent)    # its pane's own list, deleted with the pane ▸p/one-model-set
        self.preferences = preferences
        self._folder = ""
        self._all_folders_mode = False
        self._files: list = []          # (folder, filename) pairs
        self._kinds: list = []          # KIND_* per row, same order
        self._file_key_cache: dict = {}  # full path -> its store key, filled per row per load, so paint skips the lookup
        self._file_key_generation = -1   # the locations generation the key cache was built against
        self._row_specs: list = []      # per-row (key, source, payload); source: file, convert, render, capture, os-icon
        self._key_rows: dict = {}
        self._image_cache = None
        self._image_cache_key = None
        self._geo_cache = None
        self._geo_cache_key = None
        self._pending_writes: dict = {}
        self._unreadable_folders: set = set()  # registered folders that could not be read this scan, for the empty state
        self._progress_keys: set = set()
        self._progress_done = 0
        self._progress_total = 0
        self.hfs = os.environ.get("HFS", "")    # Houdini's install, for the converter; the panel sets $HFS
        self.open_scene = lambda: ""    # the scene Houdini has open; the panel sets the live function
        self.render_geo = None    # the geometry render pass; the panel sets it, a model without it renders none
        self.os_icon = None    # the system's file icons; the panel sets them, a model without them draws none
        self._colour_cache: dict = {}  # folder -> owning location's colour band; paint path; cleared on rescan and by colours_changed()
        thumbnails.signals.ready.connect(self._on_thumb_key_ready)  # the relay, not the engine a reload replaces
        thumbnails.signals.convert_attempted.connect(
            self._on_convert_attempted)
        thumbnails.signals.converted.connect(self._on_converted)
        captures.signals.tiles_changed.connect(self._on_tiles_changed)    # from any panel or the shelf

    def _get_image_cache(self):
        """The texture pipeline's cache, rebuilt when the cache generation or the size changes."""
        key = (self.preferences.rendersize, hostos.cache_generation())
        if self._image_cache is None or self._image_cache_key != key:
            self._image_cache = texture_library.ThumbnailCache(
                key[0], failure_tag=IMAGE_FAILURE_TAG)
            self._image_cache_key = key
        return self._image_cache

    def geo_cache(self):
        """Geo's size+shading+background-keyed cache, same prefix."""
        size = self.preferences.rendersize
        mode = self.preferences.geometry_shading_mode
        bg = getattr(self.preferences, "geometry_bg", "black")
        key = (size, mode, bg, hostos.cache_generation())
        if self._geo_cache is None or self._geo_cache_key != key:
            self._geo_cache = texture_library.ThumbnailCache(
                size, prefix="geo_thumbnails_%s_%s" % (mode, bg),
                failure_tag=GEO_FAILURE_TAG)
            self._geo_cache_key = key
        return self._geo_cache

    def rowCount(self, parent=None) -> int:
        return len(self._files)

    def rows_reordered(self) -> None:
        self._key_rows = {}    # engine key -> its rows, read off each row's spec
        for row, spec in enumerate(self._row_specs):
            if spec[0] is not None:
                self._key_rows.setdefault(spec[0], []).append(row)

    def open_scene_changed(self) -> None:
        """Houdini opened, saved or cleared a scene: every row's open-scene mark is read again."""
        if self.rowCount():
            self._repaint_rows(0, self.rowCount() - 1, [self.OpenSceneRole])

    def set_folder(self, path: str) -> None:
        self._all_folders_mode = False
        self._folder = path
        self._load([path] if path else [])

    def set_all_folders(self) -> None:
        self._all_folders_mode = True
        self._folder = ""
        self._load(list(self.preferences.file_folders))

    def browsing(self) -> str:
        """The location this model lists, "" for every location (All)."""
        return "" if self._all_folders_mode else self._folder

    def refresh_current_folder(self) -> None:
        """Re-runs the current selection - cheap when nothing changed, every item is still a cache hit."""
        if self._all_folders_mode:
            self.set_all_folders()
        elif self._folder:
            self.set_folder(self._folder)

    def _scan(self, folder: str) -> list:
        """(folder, name, stat) per visible file directly in `folder`, by name."""
        results = []
        if not folder or not os.path.isdir(folder):
            if folder:  # an unreachable folder is recorded, so the empty state can say it is offline
                self._unreadable_folders.add(folder)
                debug.event("file", "a registered folder could not be "
                            "read", folder=folder, reason="not there")
            return results
        self._unreadable_folders.discard(folder)
        try:
            with os.scandir(folder) as listing:
                entries = sorted(listing, key=lambda entry: entry.name.lower())
        except OSError as exc:  # present but unreadable: recorded like an unreachable folder
            self._unreadable_folders.add(folder)
            debug.event("file", "a registered folder could not be "
                        "read", folder=folder, error=str(exc))
            return []
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                st = entry.stat()    # from the listing on Windows, where os.stat opens the file; follows a link as os.stat does
            except (OSError, ValueError):
                continue
            if stat.S_ISREG(st.st_mode):    # `os.path.isfile`, keeping the stat it made
                results.append((folder, entry.name, st))
        return results

    def _load(self, folder_list: list) -> None:
        """One scan: images convert in the background, geometry renders blocking, other kinds cost nothing."""
        self.cancel_conversions("folder switch")
        image_cache = self._get_image_cache()
        geo_cache = self.geo_cache()

        self.beginResetModel()
        self._files = []
        self._file_key_cache = {}
        self._kinds = []
        self._row_specs = []
        self._key_rows = {}
        self._pending_writes = {}
        self._progress_keys = set()
        self._colour_cache = {}
        geo_misses = []

        entries = []
        known: dict = {}    # canonical path -> the one stat this load makes of it
        for folder in folder_list:
            for dirpath, name, st in self._scan(folder):
                full = hostos.canonical_path_key(os.path.join(dirpath, name))
                known[full] = st
                entries.append((dirpath, name, kind_for(name), full))
        stat_of = _stat_once(known)

        image_dirs: dict = {}  # ONE reconcile pass per manifest for every directory at once
        geo_dirs: dict = {}
        for dirpath, name, kind, _full in entries:
            if kind == locations.KIND_IMAGE:
                image_dirs.setdefault(dirpath, []).append(name)
            elif kind == locations.KIND_GEO:
                geo_dirs.setdefault(dirpath, []).append(name)
        if image_dirs:
            image_cache.reconcile_many(image_dirs, stat=stat_of)
        if geo_dirs:
            geo_cache.reconcile_many(geo_dirs, stat=stat_of)

        convert_queued = False
        for dirpath, name, kind, full in entries:
            row = len(self._files)
            self._files.append((dirpath, name))
            self._kinds.append(kind)
            if kind == locations.KIND_IMAGE and not self._renders(name):
                self._row_specs.append((None, "face", full))    # a .rat file while Render RAT Files is off
            elif kind == locations.KIND_IMAGE:
                key = ("tex", full, image_cache.size)  # no staleness in the key: a requester must discard first or put the mtime in the key
                self._key_rows.setdefault(key, []).append(row)
                cached_png = image_cache.valid_path(full, stat=stat_of)
                if cached_png is not None:
                    self._row_specs.append((key, "file", cached_png))
                elif image_cache.known_failure(full, stat=stat_of):
                    self._row_specs.append((key, "missing", full))  # already failed every converter; Rerender Thumbnail retries
                else:
                    self._row_specs.append((key, "convert", full))
                    if not convert_queued:
                        self._configure_engine_convert()  # options pushed once per batch, lazily
                        convert_queued = True
                    thumbnails.engine.discard(key)
                    thumbnails.engine.request_convert(
                        key, full, image_cache.size, image_cache.png_path(full))
                    self._pending_writes[key] = full
                    self._progress_keys.add(key)
            elif kind == locations.KIND_GEO:
                key = ("geo", full, geo_cache.cache_dir)  # same discard-first contract as the tex key above
                self._key_rows.setdefault(key, []).append(row)
                cached_png = geo_cache.valid_path(full, stat=stat_of)
                if cached_png is not None:
                    self._row_specs.append((key, "file", cached_png))
                elif geo_cache.known_failure(full, stat=stat_of):
                    self._row_specs.append((key, "missing", full))    # rendered nothing in its current state
                else:
                    self._row_specs.append((key, "render", full))
                    geo_misses.append((row, full))
            elif kind == locations.KIND_HIP:
                self._row_specs.append((None, "none", full))    # no render: its picture is a capture
            else:
                self._row_specs.append(
                    (None, "os-icon", os.path.join(dirpath, name)))
        moved = self.order_rows()    # in the grid's order before any view sees them
        if moved:
            geo_misses = [(moved[row], full) for row, full in geo_misses]
        self.endResetModel()

        self._progress_done = 0
        self._progress_total = len(self._progress_keys)  # distinct keys, not rows: duplicates share one conversion
        self.progress_changed.emit(
            self._progress_done, self._progress_total)

        if geo_misses and self.render_geo is not None:
            self.render_geo(geo_misses)

    def _configure_engine_convert(self) -> None:
        thumbnails.engine.configure_convert(
            self.hfs,
            self.preferences.texture_parallel_conversions,
        )

    def mark_missing(self, key, full: str) -> None:
        """Every row of `key` whose render made no image shown as missing, found by key, not row."""
        for row in list(self._key_rows.get(key) or ()):
            if 0 <= row < len(self._row_specs) and self._row_specs[row][0] == key:
                self._row_specs[row] = (key, "missing", full)
                self.row_changed(row, [QtCore.Qt.ItemDataRole.DecorationRole])

    def converting(self) -> bool:
        """Whether the image batch is still converting, so it still uses the progress bar."""
        return bool(self._progress_keys)

    def _on_thumb_key_ready(self, key) -> None:
        """The engine loaded a key: repaint every row with that key."""
        rows = self._key_rows.get(key) or ()
        if not rows:
            return
        for row in rows:
            index = self.index(row, 0)
            self.row_changed(index.row(), [QtCore.Qt.ItemDataRole.DecorationRole])

    def _on_converted(self, key, png) -> None:
        """A conversion's PNG was written: add it to this model's manifest, on the GUI thread, if ours."""
        full_path = self._pending_writes.pop(key, None)
        if full_path is None or self._image_cache is None:
            return
        if not self._image_cache.record_png(full_path, png):    # another cache's PNG, or the file was removed
            debug.event("file", "converted image not cached", png=png, path=full_path)

    def _on_convert_attempted(self, key) -> None:
        """Advance the bar for every attempted item; flush the manifest once the batch completes."""
        if key not in self._progress_keys:
            return
        self._progress_keys.discard(key)
        failed_path = self._pending_writes.pop(key, None)  # no image is a failure, remembered so the next visit skips it
        if (failed_path is not None and self._image_cache is not None
                and thumbnails.engine.peek(key) is None):
            self._image_cache.remember_failure(    # a converter that did not finish: this session only
                failed_path, lasting=not thumbnails.engine.unfinished(key))
        self._progress_done += 1
        self.progress_changed.emit(
            self._progress_done, self._progress_total)
        if self._progress_done >= self._progress_total:
            self._flush_image_cache("batch complete")

    def cancel_conversions(self, why: str = "cancelled") -> None:
        """Abandon the running image batch: flush the manifest, cancel, then set the bar to complete."""
        self._flush_image_cache(why)
        thumbnails.engine.cancel_pending_converts()
        self._progress_keys = set()
        self._progress_done = self._progress_total
        self.progress_changed.emit(
            self._progress_done, self._progress_total)

    def _flush_image_cache(self, why: str) -> None:
        if self._image_cache is None:
            return
        try:
            self._image_cache.save()
        except Exception as exc:                         # noqa: BLE001
            debug.note("could not flush the image thumbnail cache "
                       "(%s)" % exc, why=why)

    def _folder_colour(self, folder: str) -> str:
        """The owning location's colour band for a row in `folder`, by longest prefix; cached per folder."""
        generation = locations.generation()
        cached = self._colour_cache.get(folder)
        if cached is not None and cached[0] == generation:
            return cached[1]
        colour = str(locations.record(    # the row's own directory first: a location itself
            self.preferences, folder).get("color", ""))
        if not colour:
            owner = locations.innermost(locations.paths(self.preferences), folder)
            if owner:
                colour = str(locations.record(self.preferences, owner).get("color", ""))
        self._colour_cache[folder] = (generation, colour)
        return colour

    def colours_changed(self) -> None:
        """A location's colour changed: drop the paint-path cache; the caller emits the repaint."""
        self._colour_cache = {}

    def clear_cache(self) -> None:
        """Wipe the image and geometry thumbnail caches on disk and in memory; hip captures stay."""
        self._get_image_cache().clear()
        self._geo_cache = None  # the object too: clear() deletes the geo prefix on disk
        self._geo_cache_key = None
        thumbnails.engine.clear()

    def capture_path(self, row: int) -> str:
        """Where this row's capture is stored in the library; `""` for a row that does not exist."""
        key = self.file_key(row) if 0 <= row < len(self._files) else ""
        return captures.file_path(self.preferences, key) if key else ""

    def has_capture(self, row: int) -> bool:
        return captures.exists(self.capture_path(row))

    def capture_image(self, row: int):
        """The row's capture, read now for the Customize preview; None where there is none."""
        path = self.capture_path(row)
        image = QtGui.QImage(path) if captures.exists(path) else QtGui.QImage()
        return None if image.isNull() else image

    def _on_tiles_changed(self, keys, roles) -> None:
        """Files keyed `keys` changed in the library, in any pane: repaint this list's rows of them."""
        if QtCore.Qt.ItemDataRole.DecorationRole in roles:    # a capture's old picture is not shown again
            for key in keys:
                thumbnails.engine.discard(("capture", captures.file_path(self.preferences, key)))
        wanted = set(keys)
        for row in range(len(self._files)):
            if self.file_key(row) in wanted:
                self.row_changed(row, roles)

    def stored_changed(self, rows, roles) -> None:
        """What the library stores for `rows` changed: every pane's list of these files repaints."""
        captures.signal_tiles_changed([self.file_key(row) for row in rows], roles)

    def row_for_path(self, path: str) -> int:
        wanted = hostos.canonical_path_key(path or "")
        for row in range(len(self._files)):
            if self._full_path(row) == wanted:
                return row
        return -1

    def _full_path(self, row: int):
        if 0 <= row < len(self._files):
            folder, name = self._files[row]
            return hostos.canonical_path_key(os.path.join(folder, name))
        return None

    def kind(self, row: int) -> str:
        if 0 <= row < len(self._kinds):
            return self._kinds[row]
        return ""

    def toggle_favorite(self, row: int) -> None:
        self.toggle_favorites([row])

    def toggle_favorites(self, rows) -> None:
        """Flip the star on every row in `rows` in ONE store write, each keyed by its one file identity."""
        wanted = {}
        flipped = []
        for row in rows:
            key = self.file_key(row)
            if not key:
                continue
            current = wanted[key] if key in wanted else \
                locations.is_favourite(self.preferences, key)
            wanted[key] = not current
            flipped.append(row)
        if not wanted:
            return
        locations.set_favourites(self.preferences, wanted)
        self.stored_changed(flipped, [self.FavoriteRole])

    def rerender_thumbnails(self, rows: list) -> None:
        """Force-regenerate thumbnails: images re-convert, geometry re-renders; hip and other rows skip."""
        image_cache = self._get_image_cache()
        geo_cache = self.geo_cache()
        geo_misses = []
        queued = set()
        for row in rows:
            full = self._full_path(row)
            if not full or not 0 <= row < len(self._kinds):
                continue
            kind = self._kinds[row]
            if not self.renders_thumbnail(row):
                continue
            if kind == locations.KIND_IMAGE:
                if not queued:
                    self._configure_engine_convert()
                image_cache.invalidate(full, flush=False)  # one manifest write after the loop, not one per row
                key = ("tex", full, image_cache.size)
                thumbnails.engine.discard(key)
                self._row_specs[row] = (key, "convert", full)
                thumbnails.engine.request_convert(
                    key, full, image_cache.size, image_cache.png_path(full))
                self._pending_writes[key] = full
                self._progress_keys.add(key)
                queued.add(key)
            elif kind == locations.KIND_GEO:
                geo_cache.invalidate(full, flush=False)
                key = ("geo", full, geo_cache.cache_dir)
                thumbnails.engine.discard(key)
                self._row_specs[row] = (key, "render", full)
                geo_misses.append((row, full))
            else:
                continue
            key_rows = self._key_rows.setdefault(key, [])  # caches re-key on live preferences, so the key built here is registered too
            if row not in key_rows:
                key_rows.append(row)
            index = self.index(row, 0)
            self.row_changed(index.row(), [QtCore.Qt.ItemDataRole.DecorationRole])
        image_cache.save()  # ONE flush for the whole selection, both caches; save() is a no-op when nothing was dirtied
        geo_cache.save()
        if queued:  # distinct keys, not rows, so the bar completes and the flush runs
            self._progress_done = 0
            self._progress_total = len(self._progress_keys)
            self.progress_changed.emit(
                self._progress_done, self._progress_total)
        if geo_misses and self.render_geo is not None:
            self.render_geo(geo_misses)

    def file_key(self, row: int) -> str:  # `loc:<id>/<relative>` for a file a location owns, else its canonical path
        if not 0 <= row < len(self._files):
            return ""
        folder, name = self._files[row]
        full = hostos.canonical_path_key(os.path.join(folder, name))
        if locations.generation() != self._file_key_generation:
            self._file_key_generation = locations.generation()
            self._file_key_cache = {}
        cached = self._file_key_cache.get(full)
        if cached is None:
            cached = locations.file_ident(self.preferences, full) or full
            self._file_key_cache[full] = cached
        return cached

    def tile_icon(self, row: int) -> dict:
        key = self.file_key(row)
        return tile_icons.override_for(self.preferences, key, locations.FILES) if key else {}

    def tile_key(self, row: int) -> str:
        """A file row is keyed by its path, the key its icon is stored under."""
        return self.file_key(row)

    def info_header(self, row: int) -> tuple:
        """(name, type) heading a row in the info pane: its Name row without the stat, and its format."""
        return (file_info.name_text(self._full_path(row) or ""),
                str(self.row_data(row, self.FormatRole) or ""))

    def info_rows(self, row: int) -> tuple:
        """(before, after, request) the info pane shows for one file, from one `os.stat`."""
        path = self._full_path(row) or ""
        before, after = file_info.file_rows(path)
        return before, after, file_info.request_for_file(path)

    def info_paths(self, row: int) -> list:
        """The one file a row is, for the read that adds up a selection's sizes."""
        path = self._full_path(row)
        return [path] if path else []

    def set_tile_icon(self, index, spec, save: bool = True) -> bool:
        row = index.row() if hasattr(index, "row") else int(index)
        return self.set_tile_icons([row], spec) == 0

    def set_tile_icons(self, rows, spec) -> int:
        """Give every row in `rows` the icon `spec` in ONE store write; returns how many were not written."""
        keyed = {}
        for row in rows:
            key = self.file_key(row)
            if key:
                keyed[row] = (key, tile_icons.choice_for(self, row, spec))
        if not keyed:
            return len(rows)
        held = tile_icons.set_overrides(  # what was really written - a read-only library must not accept icons
            self.preferences, dict(keyed.values()), locations.FILES)
        self.stored_changed(list(keyed), [QtCore.Qt.ItemDataRole.DecorationRole])
        return len(rows) - sum(1 for key, _spec in keyed.values() if held[key])

    def commit_tile_icons(self, rows=None) -> None:
        """Signature parity with the asset models; already persisted."""

    def rerender_tile_icons(self) -> int:
        """Repaint every file with a custom icon; icons are composed in memory, so nothing is written."""
        return tile_icons.repaint_custom(self)

    def _kind(self, row: int) -> str:
        return self._kinds[row] if 0 <= row < len(self._kinds) else ""

    def tile_face_art(self, row: int) -> str:
        """A scene's generic face is T08's Houdini icon, a `.rat` file's the rat, any other the file."""
        if self._kind(row) == locations.KIND_HIP:
            return "icon_hip"
        return "face_rat" if _is_rat(self._files[row][1]) else "face_file"

    def _renders(self, name: str) -> bool:
        """Whether an image file named `name` gets a thumbnail: every one but a `.rat` switched off."""
        return self.preferences.render_rat_files or not _is_rat(name)

    def renders_thumbnail(self, row: int) -> bool:
        """Whether Render Image has anything to do for `row`: an image or geometry that renders."""
        kind = self._kind(row)
        if kind == locations.KIND_IMAGE:
            return self._renders(self._files[row][1])
        return kind == locations.KIND_GEO

    def can_preview(self, row: int) -> bool:
        """Every file has an image: its capture, else a render, the image, or its type's icon."""
        return True

    def default_face(self, row: int) -> str:
        """Image for every file: a scene's capture, any other file's picture or system icon."""
        return "image"

    def preview_image(self, row: int):
        """The row's picture on its image face as far as it has loaded, for the Customize preview."""
        return self.shown_picture(row, "image")[0] if 0 <= row < len(self._row_specs) else None

    def tile_picture(self, row: int, face: str = "") -> grid_engine.Picture:
        """Its custom or generic file icon; else its capture over its image, render or system icon."""
        spec = self.tile_icon(row)
        face = face or tile_icons.face_of(spec, self.default_face(row), self.can_preview(row))
        if face == "custom":
            return grid_engine.custom_picture(self.preferences, spec)
        if face != "image":
            return grid_engine.Picture(art=self.tile_face_art(row))
        capture = self.capture_path(row)
        rows = self._key_rows.setdefault(("capture", capture), [])    # repainted once its capture is read
        if row not in rows:
            rows.append(row)
        files = ((capture, ("capture", capture), True),) if capture else ()    # a capture fills the tile
        shown = functools.partial(grid_engine.Picture, blank_while_loading=False)    # shown while it loads
        if row >= len(self._row_specs):    # a row listed before its kind is read
            return shown(files)
        key, source, payload = self._row_specs[row]
        if source == "file":
            return shown(files + ((payload, key, False),))
        if source == "convert" and thumbnails.engine.is_missing(key):    # no converter read it
            return shown(files, art=self.tile_face_art(row))
        if source in ("convert", "render"):    # made in the background: nothing until its file is
            cache = self._image_cache if source == "convert" else self.geo_cache()
            made = None if cache is None or thumbnails.engine.is_pending(key) else cache.valid_path(payload)
            return shown(files + (((made, key, False),) if made else ()))
        if source == "os-icon" and self.preferences.system_file_icons:    # one per type, as Qt gives it
            side = int(getattr(self.preferences, "rendersize", 512) or 512)
            paint = functools.partial(self.os_icon, payload, side) if self.os_icon is not None else None
            return shown(files, paint=paint, stamp=("os-icon", os.path.splitext(payload)[1].lower(), side))
        return shown(files, art="face_file" if source == "os-icon" else self.tile_face_art(row))

    def row_data(self, row, role):
        folder, name = self._files[row]
        kind = self._kinds[row]
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return name
        if role in (self.FormatRole, self.TileSubtitleRole):
            if kind == locations.KIND_GEO:
                return geo_library.matched_extension(
                    name).lstrip(".").upper()
            if kind == locations.KIND_HIP:
                return scene_files.matched_extension(  # capitalized, not upper-cased - a scene extension is a word
                    name).lstrip(".").capitalize()
            if kind == locations.KIND_IMAGE:
                return texture_library.matched_extension(  # its own recogniser; the splitext fallback below is for KIND_OTHER
                    name).lstrip(".").upper()
            return os.path.splitext(name)[1].lstrip(".").upper()
        if role in (self.PathRole, QtCore.Qt.ItemDataRole.ToolTipRole):
            return hostos.canonical_path_key(os.path.join(folder, name))
        if role == self.FavoriteRole:
            return locations.is_favourite(  # a membership test by the file's one identity, not file_favorites' whole list
                self.preferences, self.file_key(row))
        if role == self.FolderRole:
            return os.path.basename(folder.rstrip("/\\")) or folder
        if role == self.CategoryColorRole:
            return self._folder_colour(folder)
        if role == self.KindRole:
            return kind
        if role == self.CropRole:
            return self.shown_picture(row)[1]
        if role == self.NotesRole:
            from amaze.core import notes
            return notes.has_note(
                self.preferences,
                notes.note_key("file", self.file_key(row)))
        if role == self.OpenSceneRole:
            if kind != locations.KIND_HIP:
                return False
            return self._full_path(row) == self.open_scene()
        return None
