"""A material's version store: `versions/` in its own folder, and its ledger. ▸r/version-store"""

from __future__ import annotations

import filecmp
import json
import os
import time

from amaze import messages
from amaze.core import asset_files, asset_record, debug, guard, library_db, library_files, material
from amaze.core import usd_files, users
from amaze.core.material import RECORD_SUFFIX
from amaze.helpers import hostos

_KINDS = tuple((suffix, suffix == library_files.NETWORK_SUFFIX)    # what a version archives; only .mat is required
               for suffix in library_files.VERSION_SUFFIXES)

SOURCE_KINDS = dict(zip(("mat", "json", "thumbnail", "cop"),    # `asset_files()` kind -> suffix
                        library_files.VERSION_SUFFIXES))    # the .json: `_archive_document`
TEXTURE_LIST = "textures"    # the row's list of the texture files its network reads
NETWORK_FIELDS = {"cop_net": dict, TEXTURE_LIST: list}    # the row's fields kept per version: their types
DATE = "%Y-%m-%d %H:%M"    # a ledger row's date
VERSIONS_TO_PICK = 2    # the fewest versions the Versions row opens on and the tile's mark shows from


def versions_dir(preferences, mat_id: str) -> str:
    """`<asset folder>/versions/`; contained like every id path."""
    return os.path.join(material.asset_dir(preferences, library_files.MATERIALS, mat_id),
                        library_files.VERSIONS)


def stored_ids(preferences) -> set:
    """The ids whose asset folder holds `versions/`."""
    return {owner for owner, folder in material.asset_ids_with_folders(
        preferences, library_files.MATERIALS).items()
        if os.path.isdir(os.path.join(folder, library_files.VERSIONS))}


def _ledger_path(preferences, mat_id: str) -> str:
    return os.path.join(versions_dir(preferences, mat_id), library_files.LEDGER)


def read_ledger(preferences, mat_id: str) -> dict:
    """The ledger, or an empty one; an unreadable one reads as empty and every change refuses."""
    return ledger_in(_ledger_path(preferences, mat_id), mat_id)


def ledger_in(path: str, mat_id: str = "") -> dict:
    """The ledger at `path`: empty when absent, empty and marked `unreadable` when it cannot be read."""
    return ledger_read(path, mat_id)[0]


def ledger_read(path: str, mat_id: str = "", in_use_raises: bool = False) -> tuple:
    """(`ledger_in`, the bytes it was read from or None); `in_use_raises`: OSError for one in use."""
    found, why = hostos.peer_read(path), "the version list does not read"
    if found.verdict == hostos.PEER_ABSENT:
        return {"active": 0, "highest": 0, "versions": []}, None
    if in_use_raises and found.verdict == hostos.PEER_IN_USE:
        raise found.exc    # an update waits for it, as for a record
    if (found.verdict == hostos.PEER_CHANGED and isinstance(found.document.get("versions"), list)
            and isinstance(found.document.get("highest"), int)):
        return found.document, found.raw
    debug.event("versions", "ledger not read - its versions are hidden until it reads",
                mat_id=str(mat_id), verdict=found.verdict, error=found.error or why)
    return {"active": 0, "highest": 0, "versions": [], "unreadable": why}, found.raw


def _ledger_bytes(ledger: dict) -> bytes:
    return json.dumps(ledger, indent=1).encode("utf-8")


def put_ledger(change, held, path: str, ledger: dict, raw) -> None:
    """The ledger at `path` into `change`; the commit refuses it if the file moved since `raw`."""
    change.put_file(held.relative(path), _ledger_bytes(ledger), was=raw)


class NewVersion(int):
    """A new version's number, 0 when it was not made; `why`: the reason it was not."""

    why = ""


def version_count(preferences, mat_id: str) -> int:
    """How many versions exist. The badge shows at > 1."""
    return len(read_ledger(preferences, mat_id).get("versions", []))


def list_versions(preferences, mat_id: str) -> list:
    """[{n, name, author, date}] oldest first, plus which is active."""
    return list(read_ledger(preferences, mat_id).get("versions", []))


def active_version(preferences, mat_id: str) -> int:
    """The number of the version the material's files hold; 0 when no version holds them."""
    row = _row_in_use(preferences, mat_id, read_ledger(preferences, mat_id))
    return int(row.get("n", 0)) if row else 0


def version_label(entry: dict) -> str:
    """What a version is called: its name, or `Version <n>` for one saved without a name."""
    return str(entry.get("name") or ("Version %d" % int(entry.get("n", 0))))


def active_version_name(preferences, mat_id: str) -> str:
    """The name of the version the material's files hold, empty for none; list mode shows it."""
    row = _row_in_use(preferences, mat_id, read_ledger(preferences, mat_id))
    return version_label(row) if row else ""


def _base_paths(preferences, mat_id: str) -> dict:
    """The material's own files by archive suffix."""
    owned = asset_files.asset_files_for(preferences, mat_id, library_files.MATERIALS)
    return {suffix: owned[kind] for kind, suffix in SOURCE_KINDS.items() if kind in owned}


def _archive_document(paths: dict) -> dict:
    """`document_of` the record of `paths`."""
    return document_of(asset_record.read(paths.get(RECORD_SUFFIX) or ""))


def document_of(found: dict) -> dict:
    """The builder and NETWORK_FIELDS of a record's sections; an empty `cop_net` is left out."""
    metadata = found[asset_record.METADATA]
    document = {"format": asset_record.FORMAT, asset_record.METADATA: {
        field: metadata[field] for field, kind in NETWORK_FIELDS.items()
        if isinstance(metadata.get(field), kind) and (metadata[field] or field == TEXTURE_LIST)}}
    builder = asset_record.builder_section(found[asset_record.BUILDER])
    return dict(document, **{asset_record.BUILDER: builder}) if builder else document


def _base_document(paths: dict, read=asset_record.read) -> dict:
    """What a new version's `<stem>.json` holds of the base `paths`: its texture list, even empty."""
    document = document_of(read(paths.get(RECORD_SUFFIX) or ""))
    document[asset_record.METADATA].setdefault(TEXTURE_LIST, NETWORK_FIELDS[TEXTURE_LIST]())
    return document


def file_stem(mat_id: str, number: int) -> str:
    """The name every file of version `number` has, without its suffix: `<id>_<n>`."""
    return "%s_%d" % (mat_id, int(number))


def _row_for(ledger: dict, number: int) -> dict | None:
    for row in ledger.get("versions", []):
        if int(row.get("n", 0)) == int(number):
            return row
    return None


def _archive_paths(preferences, mat_id: str, number: int) -> dict:
    """Version `number`'s file set by suffix, each named by `file_stem`."""
    folder = versions_dir(preferences, mat_id)
    stem = file_stem(mat_id, number)
    return {kind: os.path.join(folder, stem + kind) for kind, _required in _KINDS}


def archived(preferences, mat_id: str, number: int) -> tuple:
    """({suffix: file}, {field: value} for the row's NETWORK_FIELDS) of version `number`."""
    paths = _archive_paths(preferences, mat_id, number)
    kept = _archive_document(paths)[asset_record.METADATA]
    return paths, {field: kept.get(field, kind()) for field, kind in NETWORK_FIELDS.items()}


def _another_format(archive: dict) -> str:
    """Why a version's files are not used as they are: its record is not in this Amaze's format."""
    if not os.path.exists(archive[RECORD_SUFFIX]):    # every version this Amaze makes has one
        return messages.SAVED_BY_OLDER if os.path.exists(archive[library_files.NETWORK_SUFFIX]) else ""
    return asset_record.other_format(archive[RECORD_SUFFIX])


def takes_select(preferences, mat_id: str, number: int) -> bool:
    """Whether version `number` can be put on the material, the one in use kept; else it is told."""
    ledger = read_ledger(preferences, mat_id)
    for one in (number, int(ledger.get("active", 0) or 0)):
        why = _another_format(_archive_paths(preferences, mat_id, one))
        if why:
            return _not_selected(_row_for(ledger, number) or {"n": number}, why)
    return True


def _put_set(change, held, sources: dict, targets: dict, new: bool) -> None:
    """Each kind but the record put from `sources` at `targets`; one `sources` lacks is trashed."""
    for kind, required in _KINDS:
        source = sources.get(kind)
        if kind == RECORD_SUFFIX:
            continue    # each caller puts the record it needs
        if not (source and os.path.exists(source)):
            if required:
                raise guard.Refused("no %s to copy from %s" % (kind, source))
            if os.path.exists(targets[kind]):    # the targets match the sources: it goes too
                change.trash(held.relative(targets[kind]))
            continue
        with open(source, "rb") as handle:    # a new version's file is refused once one is there
            change.put_file(held.relative(targets[kind]), handle.read(),
                            None if new else guard.UNCHECKED)


def _author(preferences) -> str:
    """The writer's name, stored in a row at write time; empty when no user is known."""
    try:
        writer = users.current(preferences)
        return users.name_for(preferences, writer) if writer else ""
    except (AttributeError, OSError):
        return ""


def create_version(preferences, mat_id: str, name: str = "", source_paths: dict = None) -> NewVersion:
    """Archive the base, saved BEFORE the call, as a new active version."""
    library_db.flush(preferences)    # the base's record gets its row's pending changes first
    sources, made = source_paths or _base_paths(preferences, mat_id), []

    def fill(change, held):
        ledger, raw = ledger_read(_ledger_path(preferences, mat_id), mat_id)
        if ledger.get("unreadable"):
            raise guard.Refused(ledger["unreadable"])
        number = ledger["highest"] + 1
        while any(os.path.exists(path)    # a leftover file is never overwritten
                  for path in _archive_paths(preferences, mat_id, number).values()):
            debug.event("versions", "a version file is already on disk - taking "
                                    "the next number", mat_id=str(mat_id), n=number)
            number += 1
        ledger["versions"].append({"n": number, "name": name or version_label({"n": number}),
                                   "author": _author(preferences), "date": time.strftime(DATE)})
        ledger["active"] = ledger["highest"] = number
        targets = _archive_paths(preferences, mat_id, number)
        _put_set(change, held, sources, targets, new=True)
        change.put_file(held.relative(targets[RECORD_SUFFIX]),
                        asset_record.encode(_base_document(sources, asset_record.checked)), was=None)
        put_ledger(change, held, _ledger_path(preferences, mat_id), ledger, raw)
        made[:] = [number]
    why = library_db.commit(preferences, fill, "version files")
    if why:
        refused = NewVersion(0)
        refused.why = why
        return refused
    debug.event("versions", "version created", mat_id=str(mat_id), n=made[0])
    return NewVersion(made[0])


def _base_is_archived(preferences, mat_id: str, ledger: dict, base: dict = None) -> bool:
    """Whether the active archive holds the base, byte for byte, except the .png. ▸r/version-store"""
    row = _row_for(ledger, ledger.get("active", 0))
    if row is None:
        return False
    archive = _archive_paths(preferences, mat_id, row.get("n", 0))
    base = base or _base_paths(preferences, mat_id)
    return _base_document(base) == _archive_document(archive) and same_files(base, archive)


def same_files(base: dict, archive: dict) -> bool:
    """Whether two sets of files by suffix are the same bytes, the render and the record left out."""
    for kind, _required in _KINDS:
        if kind in (".png", RECORD_SUFFIX):    # the render is kept separately; the record is above
            continue    # the callers compare both
        base_path, archive_path = base.get(kind), archive.get(kind)
        in_base = bool(base_path) and os.path.exists(base_path)
        in_archive = bool(archive_path) and os.path.exists(archive_path)
        if in_base != in_archive:
            return False
        try:
            if in_base and not filecmp.cmp(base_path, archive_path,
                                           shallow=False):
                return False
        except OSError:
            return False
    return True


def base_holds(preferences, mat_id: str, number: int) -> bool:
    """Whether version `number` is the active one and the base is still it, not saved over since."""
    ledger = read_ledger(preferences, mat_id)
    return (int(ledger.get("active", 0) or 0) == int(number)
            and _base_is_archived(preferences, mat_id, ledger))


def picture_path(preferences, mat_id: str, number: int) -> str:
    """Version `number`'s picture: the material's own while it holds it; "" for one not listed."""
    if base_holds(preferences, mat_id, number):
        return _base_paths(preferences, mat_id)[".png"]    # `record_render` copies it to the archive
    if _row_for(read_ledger(preferences, mat_id), number) is None:
        return ""
    return _archive_paths(preferences, mat_id, number)[".png"]


def _row_in_use(preferences, mat_id: str, ledger: dict) -> dict | None:
    """The ledger row of the version the base holds; None when the base matches no active one."""
    if not ledger.get("versions") or not _base_is_archived(preferences, mat_id, ledger):
        return None
    return _row_for(ledger, ledger.get("active", 0))


def keep_base(preferences, mat_id: str, base_paths: dict = None, name: str = "") -> bool:
    """Archive the base as a version unless the active one holds it; False when it could not be."""
    ledger = read_ledger(preferences, mat_id)
    if ledger.get("unreadable"):
        return False
    base = base_paths or _base_paths(preferences, mat_id)
    if not os.path.isfile(base.get(library_files.NETWORK_SUFFIX) or "") or _base_is_archived(
            preferences, mat_id, ledger, base):
        return True    # no network on disk is nothing to lose; an archived one is kept already
    return bool(create_version(preferences, mat_id, name, base))


def switch_active(preferences, mat_id: str, number: int, base_paths: dict = None,
                  base_name: str = "", usd=None) -> bool:
    """Version `number`, and `usd` as `asset_usd.staged` gives it, over the base; that is kept first."""
    library_db.flush(preferences)    # every pending change is saved to the base's record before it is read
    ledger = read_ledger(preferences, mat_id)
    if ledger.get("unreadable"):
        return _not_selected({"n": number}, ledger["unreadable"])
    row = _row_for(ledger, number)
    if row is None:
        debug.event("versions", "switch not made - no such version",
                    mat_id=str(mat_id), n=number)
        return _not_selected({"n": number})
    base = base_paths or _base_paths(preferences, mat_id)
    if not keep_base(preferences, mat_id, base, base_name):
        debug.event("versions", "switch not made - the base holds "
                                "unarchived content and could not "
                                "be archived",
                    mat_id=str(mat_id), n=number)
        return _not_selected(row)
    held, mat_id = library_db.document(preferences, library_files.MATERIALS), str(mat_id)
    was = held.get("assets", mat_id)
    if not isinstance(was, dict):
        return _not_selected(row)
    kept = archived(preferences, mat_id, number)[1]
    lacked = usd_files.listed(preferences, library_files.MATERIALS, mat_id)
    staged, lacks = usd or ((), lacked)
    with library_db.library_for(preferences).holding():    # saved below with the files, at once
        edited = held.edit("assets", mat_id, **{
            field: value for field, value in kept.items()
            if (was.get(field) or NETWORK_FIELDS[field]()) != value})    # a row leaves an empty one out
        usd_files.note(preferences, library_files.MATERIALS, mat_id, lacks)
    saved = library_db.save(preferences, library_files.MATERIALS, also=lambda change: _restore(
        change, held, preferences, mat_id, int(number), base, staged), report=False)    # told below
    if not saved:
        usd_files.note(preferences, library_files.MATERIALS, mat_id, lacked)
        if edited:
            with library_db.library_for(preferences).holding():
                held.put("assets", mat_id, was)    # the row as it was, the files not switched
        debug.event("versions", "switch not made - nothing changed", mat_id=mat_id,
                    n=int(number), reason=saved.reason, detail=saved.detail)
        return _not_selected(row, library_db.why_not_saved(saved, library_files.MATERIALS))
    debug.event("versions", "active version switched",
                mat_id=mat_id, n=number)
    return True


def _not_selected(entry: dict, why: str = "") -> bool:
    """False, the status line saying the version could not be selected, and why when known."""
    label = version_label(entry)
    debug.status(messages.VERSION_NOT_SELECTED_BECAUSE % (label, why.rstrip(".")) if why
                 else messages.VERSION_NOT_SELECTED % label)
    return False


def _restore(change, held, preferences, mat_id: str, number: int, base: dict, staged) -> None:
    """`also` of a switch: the archive and `staged` over the base, the row's record, the list."""
    ledger, raw = ledger_read(_ledger_path(preferences, mat_id), mat_id)    # again on each try
    row = held.get("assets", mat_id)
    if ledger.get("unreadable") or _row_for(ledger, number) is None or not isinstance(row, dict):
        raise guard.Refused("version %d of %s is gone" % (number, mat_id))
    ledger["active"] = number
    archive = _archive_paths(preferences, mat_id, number)
    why = _another_format(archive)    # it may have arrived since `takes_select`
    if why:
        raise guard.Refused(why)
    _put_set(change, held.guard, archive, base, new=False)
    asset_record.add_staged(change, held.guard, staged)
    target = base.get(RECORD_SUFFIX) or asset_record.path_for(
        preferences, mat_id, library_files.MATERIALS)
    asset_record.put_sections(change, held.guard, target, dict(
        library_db.record_sections(held, row),
        **{asset_record.BUILDER: _archive_document(archive).get(asset_record.BUILDER, {})}))
    put_ledger(change, held.guard, _ledger_path(preferences, mat_id), ledger, raw)


def record_render(preferences, mat_id: str) -> bool:
    """Copy the base thumbnail into the active archive: a version is made before its render exists."""
    active, kind = 0, ".png"
    try:
        ledger = read_ledger(preferences, mat_id)
        if ledger.get("unreadable") or not ledger.get("versions"):
            return False
        active = int(ledger.get("active", 0) or 0)
        active_row = _row_for(ledger, active)
        if active_row is None:
            return False
        base = _base_paths(preferences, mat_id)
        if not _base_is_archived(preferences, mat_id, ledger, base):    # saved over with Versions off
            return False
        source = base.get(kind)
        if not source or not os.path.exists(source):
            return False
        target = _archive_paths(preferences, mat_id, active)[kind]
        if os.path.exists(target) and filecmp.cmp(source, target,
                                                  shallow=False):
            return True
        with open(source, "rb") as handle:
            data = handle.read()
        if library_db.commit(preferences, lambda change, held: change.put_file(
                held.relative(target), data), "active slot"):
            return False
    except (OSError, hostos.PathOutsideBase) as exc:    # best-effort: it follows a save, never raises
        debug.event("versions", "base not recorded to the active slot",
                    mat_id=str(mat_id), n=active, kind=kind, error=str(exc))
        return False
    debug.event("versions", "base recorded to the active slot",
                mat_id=str(mat_id), n=active, kind=kind)
    return True


def rename_version(preferences, mat_id: str, number: int, name: str) -> bool:
    """Rename one version in the ledger; a name is a label, so no file moves."""
    name = str(name or "").strip()
    if not name:
        return False

    def fill(change, held):
        ledger, raw = ledger_read(_ledger_path(preferences, mat_id), mat_id)
        row = _row_for(ledger, number)
        if row is None:    # an unreadable list has no row
            raise guard.Refused("version %s is not in the version list" % number)
        row["name"] = name
        put_ledger(change, held, _ledger_path(preferences, mat_id), ledger, raw)
    return not library_db.commit(preferences, fill, "rename version")


def delete_version(preferences, mat_id: str, number: int) -> bool:
    """Trash version `number`'s files and take out its row as one commit; never the one in use."""
    def fill(change, held):
        ledger, raw = ledger_read(_ledger_path(preferences, mat_id), mat_id)
        row = _row_for(ledger, number)
        if row is None or row is _row_in_use(preferences, mat_id, ledger):    # unreadable: no row
            raise guard.Refused("version %s is not one to delete" % number)
        ledger["versions"].remove(row)    # `highest` stays: a deleted number is never given out again
        for path in _archive_paths(preferences, mat_id, number).values():
            if os.path.exists(path):
                change.trash(held.relative(path))
        put_ledger(change, held, _ledger_path(preferences, mat_id), ledger, raw)
    if library_db.commit(preferences, fill, "delete version"):
        return False
    debug.event("versions", "version deleted", mat_id=str(mat_id), n=number)
    return True


def put_back(change, held, networks: list) -> int:
    """Each network `<id>_<n>.mat` its list lacks added to the list, with n and its file's date."""
    added, folders = 0, {}
    for path in networks:
        folders.setdefault(os.path.dirname(path), []).append(path)
    for folder, paths in sorted(folders.items()):
        owner = library_files.folder_id(os.path.basename(os.path.dirname(folder)))
        ledger, raw = ledger_read(os.path.join(folder, library_files.LEDGER), owner)
        if ledger.get("unreadable"):
            continue    # never written over
        rows = len(ledger["versions"])
        listed = {int(row.get("n", 0)) for row in ledger["versions"]}
        for path in sorted(paths):
            number = library_files.version_number(os.path.basename(path), owner,
                                                  (library_files.NETWORK_SUFFIX,))
            if number is None or number in listed or not os.path.isfile(path):
                continue    # listed meanwhile, or gone
            date = time.strftime(DATE, time.localtime(os.path.getmtime(path)))
            ledger["versions"].append({"n": number, "date": date})
            listed.add(number)
        if len(ledger["versions"]) > rows:
            added += len(ledger["versions"]) - rows
            ledger["versions"].sort(key=lambda row: int(row.get("n", 0)))    # oldest first
            ledger["highest"] = max(ledger["highest"], *listed)
            put_ledger(change, held, os.path.join(folder, library_files.LEDGER), ledger, raw)
    return added
