"""The Files section's locations and every section's stars, in the library's databases."""

from __future__ import annotations

import uuid

from amaze import amazetheme
from amaze.core import debug, library_db, library_files
from amaze.helpers import hostos

FILES = library_files.FILES
LOCATIONS, PATHS, FAVORITES, COMMENTS, ICONS = (
    "locations", "paths", "favorites", "comments", "icons")
FAVOURITE_ICONS = amazetheme.favourite_icon_names()
HEART = "heart"    # the favourite icon a Favorite stored as `true` shows
LOC_PREFIX = "loc:"    # `loc:<id>[/<relative>]`: a location's own key, and every file key under it

FIELDS = ("registered", "color")  # the record's fields, each with its own branch in normalise()
NO_LONGER_KEPT = ("name",)    # a location shows its folder's name since 2.34; a stored one is dropped

KIND_IMAGE = "image"  # what a file is to the File section; written into packages, so fixed
KIND_GEO = "geometry"
KIND_HIP = "hip"
KIND_OTHER = "other"    # every file that is not an image, geometry or a scene
KIND_FOLDER = "folder"    # a folder in the folder shown: a row of the File grid alone, never in a package

_generation = 0    # increases on every location write; a token for painting
_id_map: tuple = ("", -1, {})    # (library, generation, {path identity: smallest id at it})


def normalise(value) -> dict:
    """A well-formed location record, or {} for a non-dict; unknown fields are kept."""
    if not isinstance(value, dict):
        return {}
    record = {k: v for k, v in value.items() if k not in FIELDS + NO_LONGER_KEPT}
    if value.get("registered"):
        record["registered"] = True
    color = value.get("color")
    if isinstance(color, str) and color.strip():
        record["color"] = color
    return record


def path_identity(path) -> str:
    """The form two location paths are compared in: trailing `/` removed, the root kept as `/`."""
    return str(path).rstrip("/") or "/"


def _boundary(prefix: str) -> str:
    """A folder prefix that cannot match a SIBLING: without it `/a/tex` matches `/a/textures`."""
    return prefix.rstrip("/") + "/"


def _files(preferences):
    return library_db.document(preferences, FILES)


def ready(preferences) -> bool:
    """Whether file keys can be read and written now: files.json is readable and a user is selected."""
    return readable(preferences) and _files(preferences).writable


def readable(preferences) -> bool:
    """`ready` for reading alone: also once a newer Amaze updated the library while it was open."""
    if not str(getattr(preferences, "library_user", "") or ""):
        return False
    held = _files(preferences)
    return (held.writable or held.guard.newer) and bool(held.user())


def generation() -> int:
    """A number that increases whenever any location record changes."""
    return _generation


def touch() -> None:
    """Bump the generation after location state was edited outside this module."""
    global _generation
    _generation += 1


def _mine(preferences, section: str) -> dict:
    held = _files(preferences)
    return dict(held.mine(section)) if held.user() else {}


def _id_table(preferences) -> dict:
    global _id_map
    key = library_db.key_of(preferences)
    if _id_map[0] == key and _id_map[1] == _generation:
        return _id_map[2]
    table = {}
    rows = _files(preferences).table(PATHS)
    for lid in sorted(rows):    # sorted, so the FIRST id at a path is the smallest
        path = str((rows[lid] or {}).get("path") or "")
        if path:
            table.setdefault(path_identity(path), lid)
    _id_map = (key, _generation, table)
    return table


def _read_latest(preferences) -> None:
    """Read in what other sessions saved to the shared table since it was last read."""
    global _generation
    if library_db.read_latest(preferences, FILES):
        _generation += 1


def _ids_at(held, path: str) -> list:
    """Every id whose stored path is the folder `path`: one, or two until they are folded."""
    wanted = path_identity(hostos.storage_path_key(str(path)))
    return [lid for lid, row in held.table(PATHS).items()
            if path_identity(str((row or {}).get("path") or "")) == wanted]


def held_by_another(preferences, path: str) -> bool:
    """Whether another user has a record of the location at `path`, as the library is saved now."""
    _read_latest(preferences)
    held = _files(preferences)
    keys = {LOC_PREFIX + lid for lid in _ids_at(held, path)}
    return any(keys & set(own or {}) for user, own in held.everyones(LOCATIONS).items()
               if user != held.user())


def location_id(preferences, path: str, mint: bool = False) -> str:
    """The id of the location at `path`, empty for none; `mint=True` creates one, shared by all users."""
    global _generation
    wanted = hostos.storage_path_key(str(path))
    best = _id_table(preferences).get(path_identity(wanted), "")
    if best or not mint:
        return best
    _read_latest(preferences)    # another session may have added this path since the read
    best = _id_table(preferences).get(path_identity(wanted), "")
    if best:
        return best
    lid = uuid.uuid4().hex
    if not _files(preferences).put(PATHS, lid, {"path": wanted}):
        return ""
    _generation += 1
    return lid


def location_path_for(preferences, locid: str) -> str:
    """The STORAGE-spelling path stored for a location id, empty for an unknown id."""
    return str((_files(preferences).get(PATHS, str(locid)) or {}).get("path") or "")


def _path_of_key(preferences, key: str) -> str:
    """The storage-spelling path a `loc:<id>[/<relative>]` key resolves to now; a plain path as is."""
    key = str(key)
    if not key.startswith(LOC_PREFIX):
        return key
    head, _, rel = key[len(LOC_PREFIX):].partition("/")
    base = location_path_for(preferences, head)
    if not base:
        return ""
    return base.rstrip("/") + ("/" + rel if rel else "") if rel else base


def _ident_under(owners: dict, stored: str) -> str:
    """The `loc:` key of a stored path under the innermost of `owners` ({path: id}), or empty."""
    base = innermost(owners, stored)
    if not base:
        return ""
    rel = stored[len(base.rstrip("/")) + 1:]
    return LOC_PREFIX + owners[base] + ("/" + rel if rel else "")


def innermost(bases, path: str) -> str:
    """The longest of `bases` that is `path` or a folder above it, as given; empty for none."""
    key = hostos.canonical_path_key(str(path)).rstrip("/")
    best, length = "", -1
    for base in bases:
        root = hostos.canonical_path_key(str(base)).rstrip("/")
        if (key == root or key.startswith(root + "/")) and len(root) > length:
            best, length = base, len(root)
    return best


def file_ident(preferences, full_path: str) -> str:
    """`loc:<id>/<relative>` under the innermost location, or empty; the form of every per-file key."""
    if not readable(preferences):
        return ""
    return _ident_under(_id_table(preferences), hostos.storage_path_key(str(full_path)))


def record(preferences, path: str) -> dict:
    """Everything this user keeps for a location, as one record; a field not set is absent."""
    lid = location_id(preferences, path)
    if not lid:
        return {}
    return dict(_mine(preferences, LOCATIONS).get(LOC_PREFIX + lid) or {})


def paths(preferences) -> list:
    """Every location this user has a record for, registered or not, as absolute paths."""
    out = []
    for key in _mine(preferences, LOCATIONS):
        path = _path_of_key(preferences, key)
        if path:
            out.append(hostos.expand_storage_path(path))
    return out


def _copy_order(preferences) -> list:
    """This machine's sidebar order in STORAGE spelling, each location once."""
    order, seen = [], set()
    for path in (getattr(preferences, "last_known_folders", ()) or ()):
        stored = hostos.storage_path_key(path)
        if stored and stored not in seen:
            seen.add(stored)
            order.append(stored)
    return order


def registered_paths(preferences) -> list:
    """THE SIDEBAR LIST: registered locations in this machine's order, then the rest."""
    return [hostos.expand_storage_path(p) for p in _registered_stored(preferences)]


def _registered_stored(preferences) -> list:
    if not readable(preferences):
        return []
    live = set()
    for key, rec in _mine(preferences, LOCATIONS).items():
        if isinstance(rec, dict) and rec.get("registered"):
            path = _path_of_key(preferences, key)
            if path:
                live.add(path)
    known = _copy_order(preferences)
    ordered = [path for path in known if path in live]
    ordered.extend(sorted(live.difference(ordered)))
    return ordered


def move_registered(preferences, path: str, row: int) -> bool:
    """Move a registered location to another sidebar row in memory; `commit_registered_order` saves."""
    current = registered_paths(preferences)
    keys = [hostos.storage_path_key(p) for p in current]
    wanted = hostos.storage_path_key(path)
    if wanted not in keys:
        return False
    at = keys.index(wanted)
    row = max(0, min(int(row), len(current) - 1))
    if at == row:
        return False
    current.insert(row, current.pop(at))
    stage = getattr(preferences, "stage_folder_order", None)
    if not callable(stage):
        return False
    stage([hostos.storage_path_key(p) for p in current])
    return True


def commit_registered_order(preferences) -> None:
    """Persist the order `move_registered` staged; call once per drag, on mouse release."""
    preferences.save()


def _keep_order(preferences, order=None) -> None:
    """Update this machine's sidebar order to the locations registered now; saved with the settings."""
    keep = getattr(preferences, "keep_last_known", None)
    if callable(keep):
        keep(None, order if order is not None else _registered_stored(preferences), None)


def set_record(preferences, path: str, value) -> bool:
    """Write one location's whole record for this user; an empty one removes it."""
    global _generation
    _generation += 1
    if not ready(preferences):
        return False
    path = hostos.storage_path_key(path)
    known = location_id(preferences, path)
    lid = known or location_id(preferences, path, mint=bool(value))
    if not lid:
        return not value
    held = _files(preferences)
    moves = {} if known else _keys_into_new_location(preferences, lid)
    with library_db.saving(preferences, FILES) as done:    # ONE change: the id, record and keys
        held.put_mine(LOCATIONS, LOC_PREFIX + lid, normalise(value) or None)
        for old, new in moves.items():
            _rekey(held, old, new)
    _generation += 1
    _keep_order(preferences)
    if moves:
        _move_captures(preferences, moves)
        debug.event("file", "a new location took over the keys of the files under it",
                    moved=len(moves), saved=bool(done.saved))
    return bool(done.saved)


def _keys_into_new_location(preferences, lid: str) -> dict:
    """A location is new: `{old: new}` of the keys under it, kept under an outer one or by path."""
    owners = _id_table(preferences)    # this one among them: a file is keyed under its innermost
    moves = {}
    for key in _file_keys(_files(preferences)):
        full = "" if key.startswith(LOC_PREFIX + lid) else _path_of_key(preferences, key)
        fresh = _ident_under(owners, path_identity(full)) if full else ""
        if fresh.startswith(LOC_PREFIX + lid + "/") and fresh != key:
            moves[key] = fresh
    return moves


def _move_captures(preferences, moves: dict) -> None:
    """Each re-keyed file's capture moved to its new key; skipped where Qt is not loaded."""
    try:
        from amaze.core import captures
    except ImportError:
        return
    try:
        captures.move_file_captures(preferences, moves)
    except OSError as exc:
        debug.event("file", "the captures did not follow their keys", keys=len(moves),
                    error=str(exc))


def register(preferences, path: str) -> bool:
    """Register a location, keeping whatever the record already holds."""
    current = record(preferences, path)
    current["registered"] = True
    return set_record(preferences, path, current)


def set_field(preferences, path: str, field: str, value) -> bool:
    """Set one field of one location, read-modify-write through the whole record."""
    if field not in FIELDS:
        raise ValueError("%r is not a location field" % (field,))
    current = record(preferences, path)
    if value is None or value == "" or value is False:
        current.pop(field, None)
    else:
        current[field] = value
    return set_record(preferences, path, current)


class AlreadyALocation(ValueError):
    """A folder that has an id already was to get a second one."""


def moved_path(path: str, moves: dict) -> str:
    """Where `path` is after `moves`, `{old: new}`: moved itself or in a moved folder; "" for neither."""
    above = path_identity(path)
    while above and above not in moves:
        above = above.rpartition("/")[0]
    return moves[above] + path[len(above):] if above else ""


def _relocated(held, moves: dict) -> dict:
    """`{id: its path}` of each location that `moves`, `{old: new}` as stored, takes to another path."""
    now = {lid: moved_path(str((row or {}).get("path") or ""), moves)
           for lid, row in held.table(PATHS).items()}
    return {lid: path for lid, path in now.items() if path}


def _put_paths(held, moves: dict) -> bool:
    """Each location of `moves`, `{id: path}`, at its path from now on; whether any was written."""
    return any([held.put(PATHS, lid, dict(held.get(PATHS, lid), path=path))
                for lid, path in moves.items()])


def relocate_record(preferences, old: str, new: str) -> bool:
    """Move ONE location and those inside it for every user; onto another id, AlreadyALocation."""
    global _generation
    old, new = hostos.storage_path_key(old), hostos.storage_path_key(new)
    if not old or not new or old == new or not ready(preferences):
        return False
    _read_latest(preferences)    # another session may have made `new` a location
    held, ids = _files(preferences), _id_table(preferences)
    to = {path_identity(old): path_identity(new)}
    moves = _relocated(held, to)
    if any(ids.get(path_identity(path), lid) != lid for lid, path in moves.items()):
        raise AlreadyALocation(new)
    order = _copy_order(preferences)
    with library_db.saving(preferences, FILES) as done:
        moved = _put_paths(held, moves)
    _generation += 1
    if moved and done.saved:
        _keep_order(preferences, _order_after(order, to))
    return moved and bool(done.saved)


def _order_after(order: list, moves: dict) -> list:
    """The sidebar `order` with each location that `moves` took elsewhere in its own place."""
    return [moved_path(path, moves) or path for path in order
            if path_identity(path) not in moves.values()]


def _stars(preferences, database: str) -> dict:
    held = library_db.document(preferences, database)
    return held.mine(FAVORITES) if held.user() else {}


def _file_star_key(preferences, key: str) -> str:
    key = str(key)
    if key.startswith(LOC_PREFIX):
        return key
    return file_ident(preferences, key) or hostos.storage_path_key(key)


def _star(preferences, key, database: str):
    """This user's stored favourite entry of an asset id, or of a file's key or path; None for none."""
    stars = _stars(preferences, database)
    if not stars:
        return None
    return stars.get(str(key) if database != FILES else _file_star_key(preferences, key))


def is_favourite(preferences, key, database: str = FILES) -> bool:
    """Is this asset id, or this file's key or path, starred by this user? Cheap per repaint."""
    return bool(_star(preferences, key, database))


def favourite_icon(preferences, key, database: str = FILES) -> str:
    """This user's favourite icon of a key: "" when off, the heart for `true` or a name not known."""
    stored = _star(preferences, key, database)
    if not stored:
        return ""
    return stored if stored in FAVOURITE_ICONS else HEART


def favourite_paths(preferences) -> list:
    """This user's starred files as paths."""
    out = []
    for key in sorted(_stars(preferences, FILES)):
        path = _path_of_key(preferences, key)
        if path:
            out.append(hostos.expand_storage_path(path))
    return out


def set_favourites(preferences, wanted: dict, database: str = FILES) -> bool:
    """Every `{key: False, True or an icon's name}` as ONE change of this user's stars."""
    if not library_db.accepts(preferences, database):
        return False
    held = library_db.document(preferences, database)
    with library_db.saving(preferences, database) as done:
        for key, on in wanted.items():
            star_key = str(key) if database != FILES else _file_star_key(preferences, key)
            named = isinstance(on, str) and on != HEART    # the heart has one stored form, `true`
            held.put_mine(FAVORITES, star_key, on if named else True if on else None)
    return bool(done.saved)


def _everyones_favorite_keys(held) -> list:
    """Every key any user has a favorite under, each once."""
    found = []
    for own in held.everyones(FAVORITES).values():
        found.extend(key for key in (own or {}) if key not in found)
    return found


def _file_keys(held) -> list:
    """Every key a file's data is under: comments, icons and every user's favorites."""
    return list(held.table(COMMENTS)) + list(held.table(ICONS)) + _everyones_favorite_keys(held)


def _rekey(held, old: str, new: str, star: str = "") -> None:
    """Join a file's comment and icon into `new`, and its favorites into `star` when given."""
    for section in (COMMENTS, ICONS):
        entry, there = held.get(section, old), held.get(section, new)
        if entry is None:
            continue
        if section == COMMENTS and isinstance(there, dict) and isinstance(
                there.get("items"), list) and isinstance(entry.get("items"), list):
            entry = dict(there, items=there["items"] + entry["items"])
        held.put(section, new, entry)
        held.drop(section, old)
    held.rekey_everyones(FAVORITES, old, star or new)


def fold_duplicate_ids(preferences) -> int:
    """Two ids for one folder become the smaller: every key under the other moves to it; how many."""
    global _generation
    if not ready(preferences):
        return 0
    held = _files(preferences)
    by_path = {}
    for lid in sorted(held.table(PATHS)):
        path = str((held.table(PATHS)[lid] or {}).get("path") or "")
        if path:
            by_path.setdefault(path_identity(path), []).append(lid)
    pairs = [(LOC_PREFIX + loser, LOC_PREFIX + lids[0], loser)
             for lids in by_path.values() for loser in lids[1:]]
    if not pairs:
        return 0
    keys = _file_keys(held) + [key for own in held.everyones(LOCATIONS).values() for key in (own or {})]
    moves = {key: new + key[len(old):] for old, new, _loser in pairs for key in keys
             if key == old or key.startswith(old + "/")}
    with library_db.saving(preferences, FILES) as done:
        for old, new in moves.items():
            _rekey(held, old, new)
            held.rekey_everyones(LOCATIONS, old, new)
        for _old, _new, loser in pairs:
            held.drop(PATHS, loser)
    _generation += 1
    if done.saved:
        _move_captures(preferences, moves)
    debug.event("file", "two ids of one folder made one", folders=len(pairs), keys=len(moves),
                saved=bool(done.saved))
    return len(pairs) if done.saved else 0


def files_moved(preferences, moves: dict) -> bool:
    """Files and folders moved on disk, `{old: new}` paths: what is stored for all in them follows."""
    global _generation
    if not moves or not ready(preferences):
        return not moves
    _read_latest(preferences)
    held, ids = _files(preferences), _id_table(preferences)
    moves = {path_identity(hostos.storage_path_key(old)): path_identity(hostos.storage_path_key(new))
             for old, new in moves.items()}
    taken = _relocated(held, moves)    # the locations in a moved folder, for every user
    owners = {path_identity(taken.get(lid, path)): lid for path, lid in ids.items()}
    keys = {}
    for key in set(_file_keys(held)):
        place = moved_path(hostos.storage_path_key(_path_of_key(preferences, key)), moves)
        owned = _ident_under(owners, place) if place else ""
        if place and owned != key:    # in no location, a favorite's key is spelled `~/`, the others whole
            keys[key] = (owned or hostos.expand_storage_path(place), owned or place)
    if not taken and not keys:
        return True
    order = _copy_order(preferences)
    with library_db.saving(preferences, FILES) as done:
        _put_paths(held, taken)
        for old, (new, star) in keys.items():
            _rekey(held, old, new, star)
    _generation += 1
    if taken and done.saved:
        _keep_order(preferences, _order_after(order, moves))
        fold_duplicate_ids(preferences)    # a location whose folder was gone had the new name already
    return bool(done.saved)


def location_in(preferences, folder: str) -> str:
    """A location of any user at or inside `folder`, as an absolute path; or ""."""
    held = {path_identity(hostos.storage_path_key(folder)): "/"}
    return next((hostos.expand_storage_path(path) for path in sorted(_id_table(preferences))
                 if moved_path(path, held)), "")


def _under(key: str, lid: str, prefix: str) -> bool:
    """Whether a file key is the location `lid` or inside it, by id or by path."""
    key = str(key)
    own = LOC_PREFIX + lid
    if lid and (key == own or key.startswith(own + "/")):
        return True
    bare = path_identity(prefix)
    return not key.startswith(LOC_PREFIX) and (key == bare or key.startswith(bare + "/"))


def remove(preferences, path: str) -> bool:
    """Remove this user's location; the last user's removal takes its files' data with it, in ONE save."""
    global _generation
    if not ready(preferences):
        return False
    shared, held = held_by_another(preferences, path), _files(preferences)
    lids = _ids_at(held, path)
    moves = {} if shared else _keys_still_covered(preferences, path, lids)
    with library_db.saving(preferences, FILES) as done:
        for lid in lids:
            held.put_mine(LOCATIONS, LOC_PREFIX + lid, None)
        if not shared:
            for old, new in moves.items():
                _rekey(held, old, new)
            _drop_under(held, hostos.storage_path_key(str(path)), lids)
    _generation += 1
    _keep_order(preferences)
    if moves:
        if done.saved:
            _move_captures(preferences, moves)
        debug.event("file", "a removed location's keys moved to the one still covering them",
                    moved=len(moves), saved=bool(done.saved))
    return bool(done.saved)


def _drop_under(held, prefix: str, lids: list) -> None:
    """Drop every comment, icon and favorite under a location no user has, then its path rows."""
    for lid in lids or [""]:
        for section in (COMMENTS, ICONS):
            for key in [k for k in held.table(section) if _under(k, lid, prefix)]:
                held.drop(section, key)
        for key in [k for k in _everyones_favorite_keys(held) if _under(k, lid, prefix)]:
            held.take_everyones(FAVORITES, key)
        held.drop(PATHS, lid)


def _keys_still_covered(preferences, path: str, leaving: list) -> dict:
    """`{old: new}` of the keys under the location at `path` that a REMAINING location covers."""
    gone = path_identity(hostos.storage_path_key(str(path)))
    owners = {base: lid for base, lid in _id_table(preferences).items() if base != gone}
    moves = {}
    for key in _file_keys(_files(preferences)):
        if key.startswith(LOC_PREFIX):
            head, _, rel = key[len(LOC_PREFIX):].partition("/")
            full = gone + "/" + rel if head in leaving and rel else ""
        else:
            full = key if key == gone or key.startswith(gone + "/") else ""
        fresh = _ident_under(owners, full) if full else ""
        if fresh:
            moves[key] = fresh
    return moves


def forget() -> None:
    """Drop what is cached of the locations; call on a library switch."""
    global _id_map
    _id_map = ("", -1, {})
    touch()
