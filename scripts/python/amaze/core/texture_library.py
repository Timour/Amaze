"""What counts as an image, the shared thumbnail disk cache, and the File grid's filter proxy."""

import hashlib
import os
import shutil
import weakref

from PySide6 import QtCore

from amaze import messages
from amaze.conversion import stored
from amaze.core import debug, grid_proxy, locations
from amaze.helpers import hostos

IMAGE_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".exr",
    ".tif",
    ".tiff",
    ".tga",
    ".bmp",
    ".hdr",
    ".rat",  # Houdini's own texture format
    ".dng",  # camera raw
    ".pic",  # Houdini's own picture format
    ".psd",  # Photoshop
    ".gif",
    ".tx",  # tiled textures
    ".psb",  # large Photoshop documents
    ".sgi",
    ".rgb",
    ".cin",
    ".kdk",
    ".rla",
    ".rlb",
    ".tif3",
    ".tif16",
    ".pic.gz",
    ".vst",
    ".dds",
    ".pgm",
)


def matched_extension(name: str) -> str:
    """The IMAGE_EXTENSIONS entry the filename ends with, or ''."""
    return hostos.matched_extension(name, IMAGE_EXTENSIONS)


_LIVE = globals().get("_LIVE", weakref.WeakSet())    # every ThumbnailCache alive in this process


def live_caches(cache_dir: str) -> list:
    """Every ThumbnailCache this process holds over `cache_dir`."""
    wanted = hostos.comparable_path(cache_dir)
    return [cache for cache in list(_LIVE)
            if hostos.comparable_path(cache.cache_dir) == wanted]


THUMBNAIL_CACHES = ("texture_thumbnails_", "geo_thumbnails_")    # the File grid's cache folders
MANIFEST = "manifest.json"    # a cache's list: source path -> entry, and its `format`
FORMAT = stored.FILES[stored.THUMBNAILS]    # a converter that reads more files is a new one


def save_live_caches() -> None:
    """Every live cache writes the pictures it recorded and has not saved, as at Houdini's quit."""
    for cache in list(_LIVE):
        cache.save()


class _CacheSignals(QtCore.QObject):
    """Signals kept across reloads, as the thumbnail engine's: the File models connect here."""

    cleared = QtCore.Signal()    # every thumbnail folder was deleted: a model lists its folder again


signals = globals().get("signals")
if signals is None or not hasattr(signals, "cleared"):
    signals = _CacheSignals()


def clear_caches() -> None:
    """Delete every texture and geometry thumbnail folder: each live cache is empty, each model told."""
    root = hostos.cache_root()
    try:
        for name in os.listdir(root):
            if name.startswith(THUMBNAIL_CACHES):
                shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    except OSError:
        pass
    for cache in list(_LIVE):
        cache.emptied()
    signals.cleared.emit()


def _cache_dir_for(size: int, prefix: str = "texture_thumbnails") -> str:
    # a machine-local cache, one directory per prefix and render size
    return os.path.join(hostos.cache_root(), f"{prefix}_{size}")


def picture_path(cache_dir: str, key: str) -> str:
    """Where a cache keeps the picture of the file `key`; a name that is not UTF-8 has one too."""
    name = hashlib.sha1(key.encode("utf-8", "surrogateescape")).hexdigest() + ".png"
    return os.path.join(cache_dir, name)


def _read_manifest(path: str, fingerprint=None) -> tuple:
    """(the read, its document the entries in this form, whether the file's is older)."""
    answer = hostos.peer_read(path, fingerprint)    # ▸r/peer-read
    if answer.verdict != hostos.PEER_CHANGED:
        return answer, False
    written = stored.format_of(answer.document)
    if written > FORMAT:
        return answer._replace(verdict=hostos.PEER_UNREADABLE, document=None,
                               error=messages.SAVED_BY_NEWER), False
    entries = {key: entry for key, entry in stored.brought(stored.THUMBNAILS, answer.document, None).items()
               if isinstance(entry, dict)}    # not `format`
    return answer._replace(document=entries), written < FORMAT


def _write_manifest(path: str, entries: dict) -> tuple:
    """Write a cache's entries with their format; the fingerprint of the file written."""
    return hostos.write_json_atomic(path, dict(entries, format=FORMAT), indent=None)


def change_caches(change) -> int:
    """`change(cache_dir, entries)` -> (count, after) on each cache; `after(cache)` per open cache."""
    root, count = hostos.cache_root(), 0
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return 0
    for name in (name for name in names if name.startswith(THUMBNAIL_CACHES)):
        cache_dir = os.path.join(root, name)
        live = live_caches(cache_dir)
        for cache in live:
            cache.save()    # an open cache writes its unsaved entries to the file first
        manifest_path = os.path.join(cache_dir, MANIFEST)
        answer, _older = _read_manifest(manifest_path)
        if answer.verdict == hostos.PEER_ABSENT:
            continue    # no picture is cached there yet
        if answer.verdict != hostos.PEER_CHANGED:
            debug.event("file", "thumbnail manifest unreadable, left as it is", dir=name,
                        error=answer.error)
            continue
        changed, after = change(cache_dir, answer.document)
        count += changed
        if after is None:
            continue
        try:
            _write_manifest(manifest_path, answer.document)
        except OSError as exc:
            debug.event("file", "thumbnail manifest not written", dir=name, error=str(exc))
            continue
        for cache in live:    # an open grid's cache would otherwise write the old entries back
            after(cache)
    return count


class ThumbnailCache:
    """Thumbnails by canonical source path, kept 1:1 with the folder; the manifest is main-thread only."""

    def __init__(self, size: int, prefix: str = "texture_thumbnails") -> None:
        self.size = size
        self.cache_dir = _cache_dir_for(size, prefix)
        self.manifest_path = os.path.join(self.cache_dir, MANIFEST)
        os.makedirs(self.cache_dir, exist_ok=True)
        self._manifest: dict = self._load_manifest()
        self._session_failures: dict = {}    # path -> (mtime, size): failures never written to the manifest
        self.save()    # an older manifest, in this form from now on; a current one is not written
        _LIVE.add(self)

    def forget(self, paths) -> None:
        """Drop entries a cleanup deleted, reading the disk manifest first so no save writes them back."""
        self._merge_entries_from_disk()
        for path in paths:
            self._manifest.pop(self._key(path), None)

    def moved(self, moves: dict) -> None:
        """Entries a move renamed on disk: old and new keys dropped, then the move's own read from disk."""
        for old, new in moves.items():
            self._manifest.pop(self._key(old), None)
            self._manifest.pop(self._key(new), None)    # a stale entry here would be kept over the moved one
        self._merge_entries_from_disk()

    def _load_manifest(self) -> dict:
        """The manifest's entries, or {}; one that is there but not read blocks saves."""
        answer, self._dirty = _read_manifest(self.manifest_path)    # an older one is to be written
        self._disk_state = answer.fingerprint    # of the bytes parsed, never a second read
        self._unreadable = False
        if answer.verdict in (hostos.PEER_UNREADABLE, hostos.PEER_IN_USE):
            self._block_saves(answer.error)
        return answer.document or {}

    def _block_saves(self, why: str) -> None:
        """Nothing is written over the manifest this session, and the log says why."""
        self._unreadable = True
        debug.note(
            "could not read the texture thumbnail manifest (%s). "
            "Caching is disabled this session so the file is not "
            "overwritten; the existing thumbnails are untouched."
            % why, path=self.manifest_path)

    def take_in(self) -> None:
        """Take in the pictures another pane or Houdini recorded since our read; one read of the manifest."""
        self._merge_entries_from_disk()

    def _merge_entries_from_disk(self) -> None:
        """Merge in entries another writer added since our read; only adds, and a key in both keeps ours."""
        answer, _older = _read_manifest(self.manifest_path, self._disk_state)
        self._disk_state = answer.fingerprint    # the read just made, never a second one
        if answer.verdict == hostos.PEER_UNREADABLE and not self._unreadable:
            self._block_saves(answer.error)    # damaged, or a newer Amaze's, since our read
        if answer.verdict != hostos.PEER_CHANGED:
            return
        merged = 0
        for key, value in answer.document.items():
            if key not in self._manifest:
                self._manifest[key] = value
                merged += 1
        if merged:
            debug.event("textures", "merged thumbnail entries another "
                        "writer added", path=self.manifest_path,
                        merged=merged)

    def save(self) -> None:
        if not self._dirty or self._unreadable or not self.ensure_dir():
            return
        try:
            self._merge_entries_from_disk()  # sessions share this path; write_json_atomic never leaves a partial file
            if self._unreadable:
                return    # never over a manifest that could not be read
            self._disk_state = _write_manifest(self.manifest_path, self._manifest)    # what we wrote, never a re-read
            self._dirty = False
        except Exception as exc:                         # noqa: BLE001
            debug.note("failed to save the texture thumbnail manifest: %s"
                       % exc, path=self.manifest_path)

    @staticmethod
    def _key(full_path: str) -> str:
        """The manifest key for a source file; every lookup goes through this."""
        return hostos.canonical_path_key(full_path)

    def _cache_path(self, full_path: str) -> str:
        return picture_path(self.cache_dir, full_path)

    def png_path(self, full_path: str) -> str:
        """Where `full_path`'s thumbnail PNG is in this cache - what a convert worker writes."""
        return self._cache_path(self._key(full_path))

    @staticmethod
    def seen(full_path: str):
        """The source's stat, taken before its picture is made, for the record; None: no file."""
        try:
            return os.stat(full_path)
        except OSError:
            return None

    def record_png(self, full_path: str, png: str, seen) -> bool:
        """Record a worker PNG for the file `seen` was; False if `png` is not its file here."""
        full_path = self._key(full_path)
        if seen is None or hostos.comparable_path(png) != hostos.comparable_path(self._cache_path(full_path)):
            return False
        self._manifest[full_path] = {"mtime": seen.st_mtime, "size": seen.st_size}
        self._dirty = True
        return True

    def valid_path(self, full_path: str, stat=None) -> str | None:
        """The cached PNG's path while its entry matches the source's mtime and size, else None."""
        full_path = self._key(full_path)
        entry = self._manifest.get(full_path)
        if not entry:
            return None
        try:
            st = (stat or os.stat)(full_path)    # a caller passes its own stat to reuse one it already made
        except OSError:
            return None
        if entry.get("mtime") != st.st_mtime or entry.get("size") != st.st_size:
            return None
        cache_path = self._cache_path(full_path)
        if not os.path.exists(cache_path):
            return None
        return cache_path

    def ensure_dir(self) -> bool:
        """Recreate the cache directory if it is missing; False when it cannot be made."""
        if os.path.isdir(self.cache_dir):
            return True
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            return True
        except OSError as exc:
            debug.note(  # what the user NOTICES is the slowness, so the sentence says that; the path goes in the data
                "could not create the folder Amaze keeps image "
                "thumbnails in (%s), so thumbnails are made again "
                "every time you open the folder. Your images are "
                "untouched." % exc, path=self.cache_dir)
            return False

    def remember_failure(self, full_path: str, seen, lasting: bool = True) -> bool:
        """Record that the file `seen` was gave no thumbnail; False, nothing recorded, over its picture."""
        full_path = self._key(full_path)
        if seen is None or self.valid_path(full_path, stat=lambda _path: seen) is not None:
            return False
        if not lasting:
            self._session_failures[full_path] = (seen.st_mtime, seen.st_size)
            return True
        self._manifest[full_path] = {"mtime": seen.st_mtime,
                                     "size": seen.st_size,
                                     "failed": True}
        self._dirty = True
        return True

    def known_failure(self, full_path: str, stat=None) -> bool:
        """True when this exact file already gave no thumbnail, in the manifest or this session."""
        key = self._key(full_path)
        entry = self._manifest.get(key)
        lasting = bool(entry and entry.get("failed"))
        session = self._session_failures.get(key)
        if not lasting and session is None:
            return False
        try:
            st = (stat or os.stat)(full_path)
        except OSError:
            return False
        if lasting and (entry.get("mtime"), entry.get("size")) == (st.st_mtime, st.st_size):
            return True
        return session == (st.st_mtime, st.st_size)

    def reconcile_many(self, by_folder: dict, stat=None) -> None:
        """Reconcile several directories in one pass over the manifest, with one flush."""
        wanted = {}  # by canonical folder, as the manifest's keys are
        for folder, names in by_folder.items():
            key = hostos.canonical_path_key(folder)
            wanted[key] = {hostos.canonical_path_key(
                os.path.join(folder, name)) for name in names}

        stale = []
        for full_path, entry in self._manifest.items():
            current_full = wanted.get(os.path.dirname(full_path))
            if current_full is None:
                continue          # not a directory we were asked about
            if full_path not in current_full:
                stale.append(full_path)
                continue
            try:
                st = (stat or os.stat)(full_path)
            except OSError:
                stale.append(full_path)
                continue
            if entry.get("mtime") != st.st_mtime or entry.get("size") != st.st_size:
                stale.append(full_path)

        if not stale:
            return
        for full_path in stale:
            cache_path = self._cache_path(full_path)
            if os.path.exists(cache_path):
                try:
                    os.remove(cache_path)
                except OSError:
                    pass
            del self._manifest[full_path]
        self._dirty = True
        self.save()

    def forget_failure(self, full_path: str) -> None:
        """Forget that this file gave no thumbnail, so it is tried again; a picture stays. save() after."""
        full_path = self._key(full_path)
        self._session_failures.pop(full_path, None)
        if self._manifest.get(full_path, {}).get("failed"):
            del self._manifest[full_path]
            self._dirty = True

    def emptied(self) -> None:
        """The cache's folder was deleted: it holds what a new cache over no folder holds."""
        self._manifest = self._load_manifest()    # none on disk: empty, and readable again
        self._session_failures = {}


class TextureFilterProxyModel(grid_proxy.GridProxyModel):
    """File's filters: name text, favourites, kind - its own role numbers, not the assets'."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._name_filter = ""
        self._favorites_only = False
        self._kind_filter = ""

    def set_name_filter(self, text: str) -> None:
        if (text or "") == self._name_filter:
            return
        self._name_filter = text or ""
        self.refilter()

    def set_favorites_only(self, enabled: bool) -> None:
        if enabled == self._favorites_only:
            return
        self._favorites_only = enabled
        self.refilter()

    def watched_roles(self):
        """Exactly what filterAcceptsRow reads: the display name, favourite and kind."""
        watched = {QtCore.Qt.ItemDataRole.DisplayRole}
        model = self.sourceModel()
        for name in ("FavoriteRole", "KindRole"):
            role = getattr(model, name, None)
            if role is not None:
                watched.add(role)
        return watched

    def set_kind_filter(self, kind) -> None:
        """Show only the folders and the rows of one locations.KIND_* value, or every row for None."""
        if (kind or "") == self._kind_filter:
            return
        self._kind_filter = kind or ""
        self.refilter()

    def filterAcceptsRow(
        self,
        source_row: int,
        source_parent: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        index = model.index(source_row, 0, source_parent)
        if self._name_filter:
            name = index.data(QtCore.Qt.ItemDataRole.DisplayRole) or ""
            if self._name_filter.lower() not in name.lower():
                return False
        if self._kind_filter:
            kind_role = getattr(model, "KindRole", None)  # no role, no match
            if kind_role is None:
                return False
            if index.data(kind_role) not in (self._kind_filter, locations.KIND_FOLDER):    # a folder, to go into
                return False
        return not self._favorites_only or bool(index.data(model.FavoriteRole))    # last: a store read
