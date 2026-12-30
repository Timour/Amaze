"""Captures: a Scene View screenshot stored in the library as a tile's thumbnail. ▸r/tile-captures"""

import hashlib
import os

from PySide6 import QtCore

from amaze.core import debug, library_files
from amaze.helpers import hostos

FOLDER = library_files.FILES_FOLDER    # <library>/files: a File row's capture, named by its key's hash


def folder(preferences) -> str:
    """`<library>/files`."""
    return os.path.join(str(preferences.dir), FOLDER)


def file_key(preferences, path: str) -> str:
    """A File row's key: its location ident, else its canonical path - the key its icon is under."""
    from amaze.core import locations
    full = hostos.canonical_path_key(str(path))
    return locations.file_ident(preferences, full) or full


def file_path(preferences, key: str) -> str:
    """`<library>/files/<sha1 of the key>.png` for a File row's key."""
    digest = hashlib.sha1(str(key).encode("utf-8", "surrogateescape")).hexdigest()    # any file name
    return os.path.join(folder(preferences), digest + ".png")


def exists(path: str) -> bool:
    """A non-empty file at `path`: a zero-byte file does not count as a capture."""
    try:
        return bool(path) and os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def any_stored(preferences) -> bool:
    """Whether the library holds a file's capture at all, from one look into its folder."""
    try:
        with os.scandir(folder(preferences)) as held:
            return any(True for _entry in held)
    except OSError:
        return False


def move_file_captures(preferences, keys: dict) -> list:
    """Each moved file's capture to its new key, `{old: new}`, in ONE change; the keys moved."""
    from amaze.core import guard, library_db
    held, moved = library_db.guard_of(preferences), []
    change = held.change(library_db.user(preferences))
    stored = set(os.listdir(folder(preferences))) if any_stored(preferences) else ()
    for old_key, new_key in keys.items():    # a moved folder's files: most have no capture
        old, new = file_path(preferences, old_key), file_path(preferences, new_key)
        if os.path.basename(old) not in stored or not exists(old):
            continue
        if os.path.lexists(new):    # a capture already at the new key is trashed
            change.trash(held.inside(new))
        change.move(held.inside(old), held.inside(new))    # a rename: a failed change leaves it
        moved.append(new_key)
    if not moved:
        return []
    try:
        change.commit()
    except (OSError, guard.Refused) as exc:
        debug.event("capture", "moved files' captures stay under their old keys",
                    files=len(moved), error=str(exc))
        return []
    signal_tiles_changed(moved, [QtCore.Qt.ItemDataRole.DecorationRole])
    return moved


class _Signals(QtCore.QObject):
    """Tile keys whose capture, heart, icon or comment changed, so every open model repaints them."""

    tiles_changed = QtCore.Signal(object, object)    # (keys, the roles that show the change)


signals = _Signals()


def signal_tiles_changed(keys, roles) -> None:
    """Tell every live model that the tiles keyed `keys` changed in the library, shown in `roles`."""
    keys = [str(key) for key in keys]
    try:
        signals.tiles_changed.emit(keys, list(roles))
    except Exception as exc:                                  # noqa: BLE001
        debug.event("capture", "could not signal changed tiles", keys=keys, error=str(exc))


def signal_capture_saved(key: str) -> None:
    """Tell every live model that the tile keyed `key` has a new capture: its picture changed."""
    signal_tiles_changed([key], [QtCore.Qt.ItemDataRole.DecorationRole])


