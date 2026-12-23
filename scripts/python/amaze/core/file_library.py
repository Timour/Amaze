"""Models for the File section: a folder list and a files model whose rows behave by file kind."""

from __future__ import annotations

import functools
import json
import os
import stat

from PySide6 import QtCore

from amaze import messages
from amaze.core import captures, debug, file_info, file_moves, folders, geo_library, scene_files
from amaze.core import grid_engine, image_preview, library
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


ENDING_OF = {    # each kind's own recogniser, longest ending first; any other file's is its last suffix
    locations.KIND_GEO: geo_library.matched_extension,
    locations.KIND_HIP: scene_files.matched_extension,
    locations.KIND_IMAGE: texture_library.matched_extension,
}


def name_and_format(name: str, kind: str = "") -> tuple:
    """(name without its ending, format text) by `kind_for`'s endings: ("x", "PIC.GZ"), ("a", "Hip")."""
    kind = kind or kind_for(name)
    if kind == locations.KIND_FOLDER:
        return name, FOLDER_TYPE
    ending = ENDING_OF.get(kind, lambda each: os.path.splitext(each)[1])(name)
    text = ending.lstrip(".")    # a scene ending is a word: capitalized, not upper-cased
    return name[:len(name) - len(ending)], text.capitalize() if kind == locations.KIND_HIP else text.upper()


def new_name_refusal(name: str) -> str:
    """Why `name` cannot name a new folder or scene in one folder on this system, or ""."""
    if hostos.is_windows() and any(mark in name for mark in hostos.WINDOWS_FORBIDS):
        return messages.NEW_NAME_NOT_FOR_WINDOWS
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
IMAGE_FAILURE_TAG = "openimageio"  # a failure stored before OpenImageIO read alone is retried once
FACE_ART = {    # an ending's own generic file icon; any other file takes the plain file's
    ".rat": "face_rat", ".tex": "face_tex", ".vdb": "face_vdb", ".pdb": "face_pdb",
    ".bgeo.sc": "face_sc", ".bgeo.gz": "face_sc",
    ".off": "face_mesh", ".poly": "face_mesh", ".bpoly": "face_mesh",
    **dict.fromkeys((".psb", ".sgi", ".rgb", ".cin", ".kdk", ".rla", ".rlb", ".tif3", ".tif16",
                     ".pic.gz", ".vst", ".dds", ".pgm"), "face_image"),
}
FOLDER_FACE = "face_folder"    # a folder tile's one picture
FOLDER_TYPE = "Folder"    # a folder tile's second line, and its Type in the list


def _cached_picture(cache_dir: str, path: str) -> str:
    """Where a thumbnail cache keeps the picture of the file at `path`: the cache's own naming."""
    return os.path.join(cache_dir, texture_library.ThumbnailCache._cache_filename(path))


def _change_thumbnail_caches(change) -> int:
    """`change(cache_dir, manifest)` -> (count, after) on each cache; `after(cache)` per open cache."""
    root, count = hostos.cache_root(), 0
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return 0
    for name in (name for name in names if name.startswith(texture_library.THUMBNAIL_CACHES)):
        cache_dir = os.path.join(root, name)
        live = texture_library.live_caches(cache_dir)
        for cache in live:
            cache.save()    # an open cache writes its unsaved entries to the file first
        manifest_path = os.path.join(cache_dir, "manifest.json")
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
            if not isinstance(manifest, dict):
                raise ValueError("not a manifest")
        except FileNotFoundError:
            continue    # no picture is cached there yet
        except (OSError, ValueError) as exc:
            debug.event("file", "thumbnail manifest unreadable, left as it is", dir=name,
                        error=str(exc))
            continue
        changed, after = change(cache_dir, manifest)
        count += changed
        if after is None:
            continue
        try:
            hostos.write_json_atomic(manifest_path, manifest, indent=None)
        except OSError as exc:
            debug.event("file", "thumbnail manifest not written", dir=name, error=str(exc))
            continue
        for cache in live:    # an open grid's cache would otherwise write the old entries back
            after(cache)
    return count


def sweep_folder_cache(folder: str, remaining) -> int:
    """Delete a removed location's cached thumbnails not covered by another folder; returns the count."""
    prefix = hostos.canonical_path_key(folder).rstrip("/") + "/"
    keep = [hostos.canonical_path_key(r).rstrip("/") + "/" for r in remaining if r]

    def sweep(cache_dir, manifest):
        going = sorted(path for path in manifest
                       if path.startswith(prefix) and not any(path.startswith(k) for k in keep))
        for path in going:
            del manifest[path]
            try:
                hostos.remove_file(_cached_picture(cache_dir, path))
            except FileNotFoundError:
                pass
            except OSError as exc:
                debug.event("file", "sweep could not remove", path=path, error=str(exc))
        return len(going), (lambda cache: cache.forget(going)) if going else None

    removed = _change_thumbnail_caches(sweep)
    if removed:
        debug.event("file", "removed folder's cache swept", folder=folder, thumbnails=removed)
    return removed


def move_thumbnails(preferences, pairs) -> int:
    """Move the cached pictures of moved files: in every cache, each picture and manifest entry."""
    key = texture_library.ThumbnailCache._key
    moves = {key(old): key(new) for old, new in pairs if key(old) != key(new)}

    def move(cache_dir, manifest):
        found = [(old, new, manifest.pop(old)) for old, new in moves.items() if old in manifest]
        moved = 0
        for old, new, entry in found:
            if not entry.get("failed"):    # a failure is an entry with no picture
                try:
                    os.replace(_cached_picture(cache_dir, old), _cached_picture(cache_dir, new))
                except OSError:
                    continue    # no picture to move: the entry is dropped, and the file is rendered again
            manifest[new] = entry
            moved += 1
        geo = os.path.basename(cache_dir).startswith(texture_library.THUMBNAIL_CACHES[1])

        def after(cache):
            cache.moved(moves)
            for path in [*moves, *moves.values()]:    # the grid's decoded copies, old and new paths
                thumbnails.engine.discard(("geo", path, cache.cache_dir) if geo
                                          else ("tex", path, cache.size))
        return moved, after if found else None

    return _change_thumbnail_caches(move) if moves else 0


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
        """Every file: `folders.scan_folder` leaves out a hidden one, as `list_folder` does."""
        return True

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
        sweep_folder_cache(path, list(self._folders()))    # its thumbnails, but a remaining location's; captures stay
        return True

    def _on_folder_relocated(self, old_path: str, new_path: str) -> None:
        """Nothing to update: every file key uses a location id, which a relocate does not change."""


def list_folder(folder: str, stopped=lambda: False):
    """([(folder, name, stat)] of its visible files and folders, why unread or ""); None if stopped."""
    if not os.path.isdir(folder):
        return [], "not there"
    try:
        with os.scandir(folder) as listing:
            entries = sorted(listing, key=lambda entry: entry.name.lower())
    except OSError as exc:    # present but unreadable
        return [], str(exc)
    found = []
    for entry in entries:
        if stopped():
            return None
        if hostos.is_hidden(entry):
            continue
        try:
            st = entry.stat()    # from the listing on Windows, where os.stat opens the file; follows a link as os.stat does
        except (OSError, ValueError):
            continue
        if stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode):    # a file, or a folder the sidebar shows too
            found.append((folder, entry.name, st))
    return found, ""


class FileFiles(grid_engine.GridEngine,
               QtCore.QAbstractTableModel):
    """All files in the selected folder, each handled by kind."""

    COLUMN_ROLES = {
        "name": QtCore.Qt.ItemDataRole.DisplayRole,
        "type": "FormatRole",
        "favorite": "FavoriteRole",
        "open": "OpenSceneRole",
        "comments": "NotesRole",
    }
    GRID_ROWS = ("_files", "_kinds", "_row_specs")
    DB_FILENAME = locations.FILES    # hearts and tile icons, keyed by `file_key`

    FormatRole = QtCore.Qt.ItemDataRole.UserRole + 1
    PathRole = QtCore.Qt.ItemDataRole.UserRole + 2
    FavoriteRole = QtCore.Qt.ItemDataRole.UserRole + 3
    FolderRole = QtCore.Qt.ItemDataRole.UserRole + 4
    OpenSceneRole = QtCore.Qt.ItemDataRole.UserRole + 5  # True for the scene Houdini currently has open (hip rows only)
    KindRole = QtCore.Qt.ItemDataRole.UserRole + 6  # KIND_* string for the row - the per-type dispatch key for menus, double-click and drag
    NotesRole = library.AssetLibrary.NotesRole    # the library sections' numbers, which the grid reads
    CategoryColorRole = library.AssetLibrary.CategoryColorRole    # the owning location's colour band
    TILE_MARKS = (grid_engine.MarkRule("open", "OpenSceneRole", "KindRole", locations.KIND_HIP),    # each scene
                  grid_engine.MarkRule("comment", "NotesRole"))

    progress_changed = QtCore.Signal(int, int)  # (done, total) of the current image batch or geometry pass; drives the bar above the grid

    def __init__(self, preferences, parent=None) -> None:
        super().__init__(parent)    # its pane's own list, deleted with the pane ▸p/one-model-set
        self.preferences = preferences
        self._folder = ""
        self._asked = 0    # the number of the last listing asked for: an older one's answer is dropped
        self._reading = False    # the folder shown is being listed
        self._listing = None    # the worker of the last listing asked for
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
        self.geo_waiting = None    # the files a running geometry pass still renders; None while none runs
        self.render_usd = None    # Render Image on USD files, by husk: `(paths) -> the text to show`
        self.os_icon = None    # the system's file icons; the panel sets them, a model without them draws none
        self._colour_cache: dict = {}  # folder -> owning location's colour band; paint path; cleared on rescan and by colours_changed()
        thumbnails.signals.ready.connect(self._on_thumb_key_ready)  # the relay, not the engine a reload replaces
        thumbnails.signals.convert_attempted.connect(
            self._on_convert_attempted)
        thumbnails.signals.converted.connect(self._on_converted)
        texture_library.signals.cleared.connect(self.refresh_current_folder)    # its rows name deleted pictures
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
                size, prefix="%s%s_%s" % (texture_library.THUMBNAIL_CACHES[1], mode, bg),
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
        """Houdini opened, saved or cleared a scene: each scene row's mark and generic icon are read again."""
        for row, kind in enumerate(self._kinds):
            if kind == locations.KIND_HIP:
                self.row_changed(row, [self.OpenSceneRole, QtCore.Qt.ItemDataRole.DecorationRole])

    def set_folder(self, path: str) -> None:
        """Show `path`: another folder's tiles go at once, its own come when a worker has listed it."""
        if path != self._folder:
            self._folder = path
            self._show([])
        self._list()

    def browsing(self) -> str:
        """The folder this model lists, "" before one is chosen."""
        return self._folder

    def reading(self) -> bool:
        """Whether the folder shown is still being listed."""
        return self._reading

    def refresh_current_folder(self) -> None:
        """Lists the folder shown again; its tiles stay until the new list is here."""
        if self._folder:
            self._list()

    def _list(self) -> None:
        """A worker lists the folder shown; only the answer to the last listing asked for is taken."""
        self._asked += 1
        self._reading = bool(self._folder)
        if self._listing is not None:
            self._listing.cancel()    # its answer would be dropped: it stops instead of reading on
            self._listing = None
        if self._folder:
            self._listing = folders.reads.start((self._folder, self._asked, list_folder), self._on_listed)

    def _on_listed(self, folder: str, asked: int, result) -> None:
        if asked != self._asked:
            return    # another folder, or this one again, was asked for since
        self._reading = False
        found, why = result
        if why:    # recorded, so the empty state can say the folder is offline
            self._unreadable_folders.add(folder)
            debug.event("file", "a registered folder could not be read", folder=folder, reason=why)
        else:
            self._unreadable_folders.discard(folder)
        self._show(found)

    def _show(self, found: list) -> None:
        """The rows of the files found: images convert in the background, geometry renders blocking."""
        self.cancel_conversions("folder switch")
        files, kinds, specs, converts, geo_misses = self._rows_of(found)    # the model is untouched if it raises
        self._file_key_cache = {}
        self._pending_writes = {key: (full, seen) for key, full, _size, _png, seen in converts}
        self._progress_keys = set(self._pending_writes)
        self._colour_cache = {}
        if converts:
            self._configure_engine_convert()  # options pushed once per batch
        for key, full, size, png, _seen in converts:    # pending before a view reads a tile
            thumbnails.engine.discard(key)
            thumbnails.engine.request_convert(key, full, size, png, self)
        self.relist("_files", {"_files": files, "_kinds": kinds, "_row_specs": specs})    # sets _key_rows
        listed = {file: row for row, file in enumerate(self._files)}
        geo_misses = [(listed[files[row]], full) for row, full in geo_misses]

        self._progress_done = 0
        self._progress_total = len(self._progress_keys)  # distinct keys, not rows: duplicates share one conversion
        self.progress_changed.emit(
            self._progress_done, self._progress_total)

        if self.render_geo is not None and (geo_misses or self.geo_waiting is not None):
            self.render_geo(geo_misses)    # none found, too, for a pass that is running

    def _rows_of(self, found: list) -> tuple:
        """(files, kinds, specs, converts, geo misses) for the files found; changes no model state."""
        image_cache = self._get_image_cache()
        geo_cache = self.geo_cache()
        files, kinds, specs, converts, geo_misses = [], [], [], [], []

        entries = []
        known: dict = {}    # canonical path -> the one stat the listing made of it
        for dirpath, name, st in found:
            full = hostos.canonical_path_key(os.path.join(dirpath, name))
            known[full] = st
            kind = locations.KIND_FOLDER if stat.S_ISDIR(st.st_mode) else kind_for(name)
            entries.append((dirpath, name, kind, full))
        stat_of = _stat_once(known)

        image_dirs: dict = {}  # ONE reconcile pass per manifest for every directory at once
        geo_dirs: dict = {}
        for dirpath, name, kind, _full in entries:
            if kind == locations.KIND_IMAGE:
                image_dirs.setdefault(dirpath, []).append(name)
            elif kind == locations.KIND_GEO:
                geo_dirs.setdefault(dirpath, []).append(name)
        for cache, dirs in ((image_cache, image_dirs), (geo_cache, geo_dirs)):
            if dirs:
                cache.take_in()    # what another pane pictured is not made again
                cache.reconcile_many(dirs, stat=stat_of)

        for dirpath, name, kind, full in entries:
            row = len(files)
            files.append((dirpath, name))
            kinds.append(kind)
            if kind == locations.KIND_IMAGE:
                key = ("tex", full, image_cache.size)  # no staleness in the key: a requester must discard first or put the mtime in the key
                cached_png = image_cache.valid_path(full, stat=stat_of)
                if cached_png is not None:
                    specs.append((key, "file", cached_png))
                elif not image_preview.can_read(name):
                    specs.append((None, "face", full))    # no OpenImageIO reader: only Render Image makes it
                elif image_cache.known_failure(full, stat=stat_of):
                    specs.append((key, "missing", full))  # already failed every converter; Rerender Thumbnail retries
                else:
                    specs.append((key, "convert", full))
                    converts.append((key, full, image_cache.size, image_cache.png_path(full), stat_of(full)))
            elif kind == locations.KIND_GEO:
                key = ("geo", full, geo_cache.cache_dir)  # same discard-first contract as the tex key above
                cached_png = geo_cache.valid_path(full, stat=stat_of)
                if cached_png is not None:
                    specs.append((key, "file", cached_png))
                elif geo_cache.known_failure(full, stat=stat_of):
                    specs.append((key, "missing", full))    # rendered nothing in its current state
                else:
                    specs.append((key, "render", full))
                    geo_misses.append((row, full))
            elif kind == locations.KIND_HIP:
                specs.append((None, "none", full))    # no render: its picture is a capture
            elif kind == locations.KIND_FOLDER:
                specs.append((None, "face", full))
            else:
                specs.append((None, "os-icon", os.path.join(dirpath, name)))
        return files, kinds, specs, converts, geo_misses

    def _configure_engine_convert(self) -> None:
        thumbnails.engine.configure_convert(
            self.hfs,
            self.preferences.texture_parallel_conversions,
        )

    def mark_missing(self, key, full: str) -> None:
        """Every row of `key` whose render made no image shown as missing, found by key, not row."""
        for row in self._respec(key, "missing", full):
            self.row_changed(row, [QtCore.Qt.ItemDataRole.DecorationRole])

    def picture_made(self, key, png: str) -> None:
        """`key`'s picture is `png` in its cache: its rows read that file alone, never their source again."""
        self._respec(key, "file", png)

    def _respec(self, key, source: str, payload: str) -> list:
        """Every row of `key` given the spec (key, source, payload), found by key; the rows changed."""
        rows = [row for row in self._key_rows.get(key) or ()
                if 0 <= row < len(self._row_specs) and self._row_specs[row][0] == key]
        for row in rows:
            self._row_specs[row] = (key, source, payload)
        return rows

    def converting(self) -> bool:
        """Whether the image batch is still converting, so it still uses the progress bar."""
        return bool(self._progress_keys)

    def _on_thumb_key_ready(self, key) -> None:
        """The engine made a key's picture, or could not: repaint every row with that key."""
        rows = self._key_rows.get(key) or ()
        if not rows:
            return
        for row in rows:
            index = self.index(row, 0)
            self.row_changed(index.row(), [QtCore.Qt.ItemDataRole.DecorationRole])

    def _on_converted(self, key, png) -> None:
        """A conversion's PNG was written: add it to this model's manifest, on the GUI thread, if ours."""
        full_path, seen = self._pending_writes.pop(key, (None, None))
        if full_path is None or self._image_cache is None:
            return
        if not self._image_cache.record_png(full_path, png, seen):    # another cache's PNG, or no file was seen
            debug.event("file", "converted image not cached", png=png, path=full_path)
            return
        self.picture_made(key, png)    # the engine's `ready`, which comes next, repaints its rows

    def _on_convert_attempted(self, key) -> None:
        """Advance the bar for every attempted item; flush the manifest once the batch completes."""
        if key not in self._progress_keys:
            return
        self._progress_keys.discard(key)
        failed_path, seen = self._pending_writes.pop(key, (None, None))    # no image: remembered for the next visit
        if (failed_path is not None and self._image_cache is not None
                and thumbnails.engine.is_missing(key)):
            self._image_cache.remember_failure(    # a converter that did not finish: this session only
                failed_path, seen, lasting=not thumbnails.engine.unfinished(key))
        self._progress_done += 1
        self.progress_changed.emit(
            self._progress_done, self._progress_total)
        if self._progress_done >= self._progress_total:
            self._flush_image_cache("batch complete")

    def cancel_conversions(self, why: str = "cancelled") -> None:
        """Abandon this list's image batch: flush the manifest, cancel, then set the bar to complete."""
        self.stop_conversions(why)
        for key in self._progress_keys:
            self._on_thumb_key_ready(key)    # a stopped tile shows its file face
        self._progress_keys = set()
        self._progress_done = self._progress_total
        self.progress_changed.emit(
            self._progress_done, self._progress_total)

    def stop_conversions(self, why: str) -> None:
        """The pictures made so far saved and this list's conversions withdrawn; nothing is repainted."""
        self._flush_image_cache(why)
        thumbnails.engine.cancel_pending_converts(self)    # another pane's conversions go on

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

    def capture_path(self, row: int) -> str:
        """Where this row's capture is stored in the library; `""` for a row that does not exist."""
        key = self.file_key(row) if 0 <= row < len(self._files) else ""
        return captures.file_path(self.preferences, key) if key else ""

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

    def _full_path(self, row: int):
        if 0 <= row < len(self._files):
            folder, name = self._files[row]
            return hostos.canonical_path_key(os.path.join(folder, name))
        return None

    def kind(self, row: int) -> str:
        if 0 <= row < len(self._kinds):
            return self._kinds[row]
        return ""

    def rerender_thumbnails(self, rows: list) -> str:
        """Render Image: images re-convert, geometry re-renders, USD by husk; the text to show."""
        image_cache = self._get_image_cache()
        geo_cache = self.geo_cache()
        geo_misses = []
        usd_asks = []
        queued = set()    # every kind keeps its picture until the new one is in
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
                image_cache.forget_failure(full)    # its picture stays until the new one is written over it
                key = ("tex", full, image_cache.size)
                thumbnails.engine.discard(key)
                self._row_specs[row] = (key, "convert", full)
                thumbnails.engine.request_convert(    # the user's ask: iconvert may make it
                    key, full, image_cache.size, image_cache.png_path(full), self, render=True)
                self._pending_writes[key] = (full, image_cache.seen(full))
                self._progress_keys.add(key)
                queued.add(key)
            elif kind == locations.KIND_GEO and self.render_usd is not None and geo_library.is_usd(full):
                usd_asks.append(full)
                continue
            elif kind == locations.KIND_GEO:
                geo_cache.forget_failure(full)    # its picture stays, and shows, until the render's is in
                key = ("geo", full, geo_cache.cache_dir)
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
        return self.render_usd(usd_asks) if usd_asks else ""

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

    def tile_key(self, row: int) -> str:
        """A file row is keyed by its path, the key its icon is stored under."""
        return self.file_key(row)

    def info_header(self, row: int) -> tuple:
        """(name, type) heading a row in the info pane: its Name row without the stat, and its format."""
        if not 0 <= row < len(self._files):
            return "", ""
        return name_and_format(self._files[row][1], self._kinds[row])

    def info_rows(self, row: int) -> tuple:
        """(before, after, request) the info pane shows for one file or folder, from one `os.stat`."""
        path = self._full_path(row) or ""
        if self._is_folder(row):
            return (*file_info.folder_rows(path), None)
        before, after = file_info.file_rows(path, *self.info_header(row))
        return before, after, file_info.request_for_file(path)

    def info_paths(self, row: int) -> list:
        """The one file a row is, for the read that adds up a selection's sizes; none for a folder."""
        path = self._full_path(row)
        return [path] if path and not self._is_folder(row) else []

    def _is_folder(self, row: int) -> bool:
        return self._kind(row) == locations.KIND_FOLDER

    def sort_groups(self) -> list:
        """Folders before files, whatever the order picked."""
        return [kind != locations.KIND_FOLDER for kind in self._kinds]

    def _kind(self, row: int) -> str:
        return self._kinds[row] if 0 <= row < len(self._kinds) else ""

    def tile_face_art(self, row: int) -> str:
        """The generic icon: a folder's, a scene's Houdini icon, an ending's own drawing, else the file."""
        if self._is_folder(row):
            return FOLDER_FACE
        if self._kind(row) == locations.KIND_HIP:    # the scene open in Houdini has the light spiral
            return "icon_hip_open" if self._full_path(row) == self.open_scene() else "icon_hip"
        return FACE_ART.get(hostos.matched_extension(self._files[row][1], FACE_ART), "face_file")

    def renders_thumbnail(self, row: int) -> bool:
        """Whether Render Image has anything to do for `row`: an image, or geometry that is no cache."""
        kind = self._kind(row)
        return kind == locations.KIND_IMAGE or (
            kind == locations.KIND_GEO and not geo_library.is_cache(self._files[row][1]))

    def can_preview(self, row: int) -> bool:
        """Every file has an image: its capture, else a render, the image, or its type's icon."""
        return True

    def default_face(self, row: int) -> str:
        """Image for every file: a scene's capture, any other file's picture or system icon."""
        return "image"

    def tile_picture(self, row: int, face: str = "") -> grid_engine.Picture:
        """Its custom or generic file icon; else its capture over its image, render or system icon."""
        if self._is_folder(row):    # a folder takes no custom icon and no capture
            return grid_engine.Picture(art=FOLDER_FACE)
        spec = self.tile_icon(row)
        face = face or tile_icons.face_of(spec, self.default_face(row), self.can_preview(row))
        if face == "custom":
            return grid_engine.custom_picture(self.preferences, spec)
        if face != "image":
            return grid_engine.Picture(art=self.tile_face_art(row))
        capture = self.capture_path(row)
        files = ((capture, ("capture", capture), True),) if capture else ()    # a capture fills the tile
        if row >= len(self._row_specs):    # a row listed before its kind is read
            return grid_engine.Picture(files)
        key, source, payload = self._row_specs[row]
        if source == "file":
            return grid_engine.Picture(files + ((payload, key, False),))
        if source in ("convert", "render"):    # made in the background
            cache = self._image_cache if source == "convert" else self.geo_cache()
            pending = thumbnails.engine.is_pending(key)
            made = None if cache is None or pending else cache.valid_path(payload)
            if made:
                return grid_engine.Picture(files + ((made, key, False),))
            if pending:    # a conversion under way: nothing until its file is
                return grid_engine.Picture(files)
            return grid_engine.Picture(files, art=self.tile_face_art(row))    # nothing is being made
        art = self.tile_face_art(row)    # an ending's own icon is shown in place of the system's
        if source == "os-icon" and art == "face_file" and self.preferences.system_file_icons:
            side = int(getattr(self.preferences, "rendersize", 512) or 512)    # one per type, as Qt gives it
            paint = functools.partial(self.os_icon, payload, side) if self.os_icon is not None else None
            stamp = ("os-icon", os.path.splitext(payload)[1].lower(), side)
            return grid_engine.Picture(files, paint=paint, stamp=stamp)
        return grid_engine.Picture(files, art=art)

    def row_data(self, row, role):
        folder, name = self._files[row]
        kind = self._kinds[row]
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return name
        if role in (self.FormatRole, self.TileSubtitleRole):
            return name_and_format(name, kind)[1]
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
