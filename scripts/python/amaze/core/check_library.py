"""Check Library: a library surveyed, the report it reads as, and its fixes. ▸docs/requirements"""

import filecmp
import os
import time

from amaze import branding, conversion, messages
from amaze.conversion import stored
from amaze.core import asset_record, category_list, debug, documents, guard, library_db
from amaze.core import library_files, library_settings, locations, material, notes, renderers, usd_files
from amaze.helpers import hostos, wording

SCRATCH_MIN_AGE = 60 * 60    # a younger scratch may be another session's live write
UNCATEGORIZED, RECOVERED = "Uncategorized", "Recovered"
LISTS, ASSET_SECTIONS = library_files.LISTS, library_files.ASSET_SECTIONS
TROUBLE = ("unreadable", "missing", "newer", "older", "before 2.0", "held")
MENDS = ("unreadable", "missing")    # the database states Fix All mends; a newer or held one waits
FOUND, UNCHECKED, CLEAN = "found", "unchecked", "clean"    # the light: red, yellow, green
REPAIR, FIX, CHECK = "repair", "fix", "check"    # the button: Fix All, the light fixes, a check
_STATES = {guard.FINE: "ok", guard.FRESH: "absent", guard.CORRUPT: "unreadable",
           guard.MISSING: "missing", guard.NEWER: "newer", guard.OLDER: "older",
           guard.BEFORE_2_0: "before 2.0", guard.HELD: "held"}


class Refused(guard.Refused):
    """A fix that may not run now; the message says why."""


def held_here(library_dir: str) -> bool:
    """Whether this Houdini has the library open in a panel: a fix then runs only from there."""
    return library_db.folder_key(library_dir) in library_db.held_libraries()



def survey(library_dir: str, preferences=None, walked=None) -> dict:
    """What the library holds and what is wrong with it; reading it changes nothing."""
    library_dir = str(library_dir)
    held = guard.Guard(library_dir)
    before_2_0 = held.before_2_0()
    if before_2_0:    # nothing in it is looked at
        preferences, walked = None, ({}, [], [], set())
    databases = [] if before_2_0 else _databases(held)
    rows = {entry["name"]: entry["rows"] for entry in databases if entry["name"] in LISTS}
    listed = {entry["name"]: entry["listed"] for entry in databases if entry["name"] in LISTS}
    ids = set().union(*(set(found) for found in rows.values()))
    listing, out_of_place, unreadable, older = walked or _walk(library_dir)    # or a fix's own walk
    spent = _spent_folders(library_dir, listing, ids)
    orphans, unlisted_versions = _versions_unlisted(library_dir, listing)
    findings = {"directory": library_dir, "before_2_0": before_2_0,
                "databases": databases, "unreadable_folders": unreadable,
                "missing_files": {}, "no_network": set(), "no_record": {}, "no_category": {},
                "folders": {}, "unlisted": [], "orphans": orphans,
                "unlisted_versions": unlisted_versions, "older": sorted(older)}
    for section in LISTS:
        if section in _in_state(databases, "older"):
            continue    # its rows are known once it is converted
        unlisted = _unlisted_folders(listing, section, ids, spent)
        if section in ASSET_SECTIONS:
            _assets(findings, section, rows.get(section, {}), listed.get(section, set()), listing,
                    unlisted)
        else:
            _inline_folders(findings, section, unlisted)
    shown = set().union(*(entry["pictures"] for entry in databases))
    findings.update(_out_of_place(library_dir, out_of_place, spent, _with_folders(shown)))
    findings.update(_files_section(preferences))
    findings["holding_back"] = _holding_back(findings)
    return findings


def _databases(held) -> list:
    """Each database as read now: its state, rows, categories, comments' pictures and backups."""
    return [_database(held, reading) for reading in held.health()]


def _database(held, reading) -> dict:
    kind = guard.DATABASES[reading.name]
    document = reading.document if isinstance(reading.document, dict) else None
    count = kind.rows(document) if document is not None and kind.counted else None
    state = _STATES.get(reading.verdict, "unreadable")
    if state == "ok" and reading.name in LISTS and not count:
        state = "empty"
    return {"name": reading.name, "state": state, "count": count, "why": reading.why,
            "backups": held.backups(reading.name), "shrunk": reading.shrunk,
            "rows": dict((document or {}).get("assets") or {}) if reading.name in LISTS else {},
            "listed": set((document or {}).get("categories") or {}),
            "pictures": notes.pictures_shown(held, reading.name, document or {})}


def _with_folders(paths: set) -> set:
    """Library paths, and every folder they are in."""
    parts = [library_files.split(path) for path in paths]
    return {library_files.join(one[:depth]) for one in parts for depth in range(1, len(one) + 1)}


def _walk(library_dir: str) -> tuple:
    """({folder: {name: (kind, detail)}}, entries out of place, folders not listed, `_older`)."""
    listing, out, unreadable = {}, [], []
    for relative, kind, detail, info in library_files.walk(library_dir):
        if kind == library_files.UNREADABLE:
            unreadable.append(relative)
            continue
        parts = library_files.split(relative)
        listing.setdefault(library_files.join(parts[:-1]), {})[parts[-1]] = (kind, detail)
        if kind in library_files.OUT_OF_PLACE:
            out.append((relative, kind, detail, info))
    return listing, out, unreadable, _older(library_dir, listing)


def _older(library_dir: str, listing: dict) -> set:
    """Each asset folder with a record or a version that an older Amaze wrote."""
    found, network = set(), library_files.NETWORK_SUFFIX
    sections = [library_files.SECTION_FOLDERS[section] for section in ASSET_SECTIONS]
    for folder, names in listing.items():
        parts = library_files.split(folder)
        own = library_files.join(parts[:2])
        if parts[:1] and parts[0] in sections and own not in found and any(
                kind == library_files.VERSION and name.endswith(network)    # a version with no record
                and name[:-len(network)] + library_files.RECORD_SUFFIX not in names
                or kind in (library_files.RECORD, library_files.VERSION)
                and name.endswith(library_files.RECORD_SUFFIX)
                and asset_record.other_format(os.path.join(library_dir, *parts, name))
                == messages.SAVED_BY_OLDER for name, (kind, _detail) in names.items()):
            found.add(own)
    return found


def _forget(walked: tuple, folders: list) -> None:
    """Folders a fix trashed taken out of its walk, with all under them, as a new walk would."""
    listing, out, _unreadable, older = walked    # none unread: a fix then trashes nothing
    older.difference_update(folders)

    def under(relative: str) -> bool:
        return any(relative == folder or relative.startswith(folder + "/") for folder in folders)
    for folder in folders:
        parts = library_files.split(folder)
        (listing.get(library_files.join(parts[:-1])) or {}).pop(parts[-1], None)
    for folder in [one for one in listing if under(one)]:
        del listing[folder]
    out[:] = [one for one in out if not under(one[0])]


def _spent_folders(library_dir: str, listing: dict, ids: set) -> dict:
    """{folder: its newest change} of each unlisted asset folder holding no asset file."""
    found = {}
    for section in LISTS:
        top = library_files.SECTION_FOLDERS[section]
        for asset_id, name in _asset_folders(listing, section):
            when = None if asset_id in ids else _scratch_only(os.path.join(library_dir, top, name))
            if when is not None:
                found[top + "/" + name] = when
    return found


def _scratch_only(folder: str):
    """The newest change in a folder of only scratch, or nothing; None once it holds a file."""
    def stop(error):
        raise error
    newest = 0.0
    try:
        for here, _folders, names in os.walk(folder, onerror=stop):
            newest = max(newest, os.stat(here).st_mtime)
            for name in names:
                if library_files.is_os_noise(name):
                    continue
                if not library_files.is_scratch(name):
                    return None
                newest = max(newest, os.stat(os.path.join(here, name)).st_mtime)
    except OSError:    # a part that cannot be read may hold the asset
        return None
    return newest


def _asset_folders(listing: dict, section: str) -> list:
    """(id, folder name) of every asset folder of a section, by id: two folders may carry one id."""
    top = library_files.SECTION_FOLDERS[section]
    return sorted((library_files.folder_id(name), name) for name, (kind, _detail)
                  in (listing.get(top) or {}).items()
                  if kind == library_files.FOLDER and library_files.folder_id(name))


def _unlisted_folders(listing: dict, section: str, ids: set, spent: dict) -> list:
    """(id, folder) of each asset folder of a section no database lists and that holds a file."""
    top = library_files.SECTION_FOLDERS[section]
    return [(asset_id, top + "/" + name) for asset_id, name in _asset_folders(listing, section)
            if asset_id not in ids and top + "/" + name not in spent]


def _assets(findings: dict, section: str, rows: dict, listed: set, listing: dict,
            unlisted: list) -> None:
    """A section's rows without files or a listed category, and its folders no database lists."""
    top = library_files.SECTION_FOLDERS[section]
    folders = findings["folders"][section] = {}    # row id -> its folders, one with its network first
    for asset_id, name in _asset_folders(listing, section):
        folders.setdefault(asset_id, []).append(top + "/" + name)
    missing, loose, no_record = [], [], []
    for asset_id, row in sorted(rows.items()):
        row = row if isinstance(row, dict) else {}
        named = (asset_id, str(row.get("name") or asset_id))
        if not listed & set(material.category_names(row.get("categories"))):
            loose.append(named)
        if not library_files.is_safe_id(asset_id):
            continue
        file, own = asset_id + library_files.NETWORK_SUFFIX, folders.get(asset_id, [])
        own.sort(key=lambda folder: file not in listing.get(folder, {}))
        here = listing.get(own[0], {}) if own else {}
        network = file in here
        record = asset_id + library_files.RECORD_SUFFIX in here
        if network and not record:    # the row holds the record: Fix writes it again
            no_record.append(named)
        elif not network:
            missing.append(named)
            if record:
                findings["no_network"].add((section, asset_id))
    findings["missing_files"][section] = missing
    findings["no_record"][section] = no_record
    findings["no_category"][section] = loose
    for asset_id, folder in unlisted:
        record = asset_record.read(_record_path(findings["directory"], folder, asset_id))
        findings["unlisted"].append({"section": section, "id": asset_id, "folder": folder,
                                     "older": folder in findings["older"],    # it reads once converted
                                     "record": record[asset_record.METADATA] or None,
                                     "names": record[asset_record.NAMES]})


def _record_path(library_dir: str, folder: str, asset_id: str) -> str:
    """The path of an asset's record in `folder`, a folder as the survey lists it."""
    return os.path.join(library_dir, *library_files.split(folder),
                        asset_id + library_files.RECORD_SUFFIX)


def _row_record(fresh: dict, section: str, asset_id: str) -> str:
    """A row's record in the folder the survey found its files in; "" for a row with no folder."""
    folders = fresh["folders"][section].get(asset_id)
    return _record_path(fresh["directory"], folders[0], asset_id) if folders else ""


def _inline_folders(findings: dict, section: str, unlisted: list) -> None:
    """Code's and Colors' folders no database lists; with no record, none can be recovered."""
    for asset_id, folder in unlisted:
        findings["unlisted"].append({"section": section, "id": asset_id, "folder": folder,
                                     "older": False, "record": None, "names": {}})


def _versions_unlisted(library_dir: str, listing: dict) -> tuple:
    """Unlisted version files: (those of no readable version, each readable version's `.mat`)."""
    from amaze.core import versions
    orphans, unlisted = [], []
    for folder, names in listing.items():
        parts = library_files.split(folder)
        if len(parts) != 3:
            continue
        if not (library_files.owns_assets(parts[0]) and parts[2] == library_files.VERSIONS):
            continue
        owner = library_files.folder_id(parts[1])
        numbers = _ledger_numbers(os.path.join(library_dir, *parts))
        if not owner or numbers is None:
            continue
        files = {}    # each unlisted number -> its files
        for name, (kind, _detail) in sorted(names.items()):
            number = library_files.version_number(name, owner, library_files.VERSION_SUFFIXES)
            if kind == library_files.VERSION and number not in numbers:
                files.setdefault(number, []).append(name)
        for number, found in sorted(files.items()):
            network = versions.file_stem(owner, number) + library_files.NETWORK_SUFFIX
            if network in found and _readable_version(os.path.join(library_dir, *parts), network):
                unlisted.append("%s/%s" % (folder, network))
            else:
                orphans += ["%s/%s" % (folder, name) for name in found]
    return orphans, unlisted


def _readable_version(folder: str, network: str) -> bool:
    """Whether a version can be put back: its network holds bytes and its record, if any, reads."""
    record = network[:-len(library_files.NETWORK_SUFFIX)] + library_files.RECORD_SUFFIX
    try:
        return (os.path.getsize(os.path.join(folder, network)) > 0 and asset_record.unreadable(
            os.path.join(folder, record)) in ("", messages.SAVED_BY_OLDER))    # `relist` converts it
    except OSError:
        return False


def _ledger_numbers(folder: str):
    """The version numbers a ledger lists; empty without one, None when unread."""
    from amaze.core import versions
    ledger = versions.ledger_in(os.path.join(folder, library_files.LEDGER))
    try:
        return None if ledger.get("unreadable") else {int(row.get("n", 0)) for row in ledger["versions"]}
    except (TypeError, ValueError, AttributeError):    # a row that is no table
        return None


def _out_of_place(library_dir: str, out: list, spent: dict, in_use: set) -> dict:
    """Leftovers to trash, conflict copies kept, and what has no name Amaze writes and no use."""
    now, found = time.time(), {"leftovers": [], "conflicts": [], "unknown": []}
    found["leftover_folders"] = sorted(folder for folder, when in spent.items()
                                       if now - when >= SCRATCH_MIN_AGE)
    for relative, kind, detail, info in out:
        if relative in in_use:
            continue
        if library_files.join(library_files.split(relative)[:2]) in spent:
            continue    # its folder goes whole, once its newest change is an hour old
        when = info.st_mtime if info is not None else now
        if kind == library_files.SCRATCH:
            if now - when >= SCRATCH_MIN_AGE:
                found["leftovers"].append(relative)
        elif kind == library_files.DUPLICATE:
            why = _copy_kept(library_dir, relative, detail)
            if why:
                found["conflicts"].append((relative, why))
            else:
                found["leftovers"].append(relative)
        else:
            found["unknown"].append(relative)
    return found


def _copy_kept(library_dir: str, copy: str, original: str) -> str:
    """Why a sync service's copy stays: `alone` or `differs`; "" when it is a leftover."""
    first = os.path.join(library_dir, *library_files.split(original))
    if not os.path.isfile(first):
        return "alone"
    if library_files.classify(original)[0] in library_files.COPIES:
        return ""
    try:
        same = filecmp.cmp(first, os.path.join(library_dir, *library_files.split(copy)),
                           shallow=False)
    except OSError:
        same = False
    return "" if same else "differs"


def _gone(path: str, there=os.path.exists) -> bool:
    """`path` is not there though its drive is connected: only then may a fix give it up."""
    return not there(path) and not hostos.volume_unreachable(path)


def _files_section(preferences) -> dict:
    """Locations whose folder is gone or on a drive not connected, and favorites of gone files."""
    found = {"files_checked": False, "locations_gone": [], "locations_unreachable": [],
             "favorites_gone": []}
    if preferences is None or not locations.ready(preferences):
        return found
    found["files_checked"] = True
    for path in locations.registered_paths(preferences):
        if not os.path.isdir(path):
            found["locations_unreachable" if hostos.volume_unreachable(path)
                  else "locations_gone"].append(path)
    found["favorites_gone"] = [path for path in locations.favourite_paths(preferences)
                               if _gone(path) and os.path.isdir(os.path.dirname(path))]
    return found


def _holding_back(findings: dict) -> str:
    """Why nothing may be trashed: a folder or a database could not be read, or holds nothing."""
    if findings["before_2_0"]:
        return messages.LIBRARY_BEFORE_2_0
    if findings["unreadable_folders"]:
        return messages.CHECK_FOLDER_UNREAD % findings["unreadable_folders"][0]
    for entry in findings["databases"]:
        label = library_files.section_label(entry["name"])
        if entry["name"] in LISTS and entry["state"] in TROUBLE:
            return _state_line(entry["state"], label)
        if entry["state"] == "empty" and any(one["section"] == entry["name"]
                                             for one in findings["unlisted"]):
            return messages.CHECK_DATABASE_EMPTY_KEEPS % label
    return ""



def _state_line(state: str, label: str) -> str:
    """The sentence for a database that cannot be used, by its state, one of TROUBLE."""
    if state == "older":
        return messages.CHECK_DATABASE_OLDER % label
    if state == "before 2.0":
        return messages.DATABASE_REFUSED % (label, messages.LIBRARY_BEFORE_2_0)
    if state == "missing":
        return messages.CHECK_DATABASE_MISSING % label
    if state == "newer":
        return messages.CHECK_DATABASE_NEWER % label
    if state == "held":
        return messages.CHECK_DATABASE_IN_USE % label
    return messages.CHECK_DATABASE_CORRUPT % label


def report_lines(findings: dict) -> list:
    """What the check found, one sentence each, the weightiest first; [] when nothing."""
    if findings["before_2_0"]:
        return [messages.NOTHING_CHANGED_REASON % messages.LIBRARY_BEFORE_2_0]
    lines = []
    for entry in findings["databases"]:
        label = library_files.section_label(entry["name"])
        if entry["state"] in TROUBLE:
            backups = len(entry["backups"])
            lines.append(_state_line(entry["state"], label) + " " + (
                messages.CHECK_BACKUPS % wording.count(backups, "backup")
                if backups else messages.CHECK_NO_BACKUP))
        elif entry["shrunk"]:
            holds, backup_holds = entry["shrunk"]
            lines.append(messages.CHECK_DATABASE_SHRUNK % (label, holds, backup_holds))
    for path in findings["unreadable_folders"]:
        lines.append(messages.CHECK_FOLDER_UNREAD % path)
    if findings["older"]:
        lines.append(messages.CHECK_ASSETS_OLDER % wording.count(len(findings["older"]), "asset"))
    for section, rows in findings["missing_files"].items():
        network = [one for one in rows if (section, one[0]) in findings["no_network"]]
        plain = [one for one in rows if one not in network]
        no_record, label = findings["no_record"][section], library_files.section_label(section)
        if plain:
            lines.append(messages.CHECK_ROWS_WITHOUT_FILES % (_names(plain), label, _has(plain)))
        if network:
            lines.append(messages.CHECK_ROWS_WITHOUT_NETWORK % (_names(network), label,
                                                                _has(network)))
        if no_record:
            lines.append(messages.CHECK_ROWS_WITHOUT_RECORD % (_names(no_record), label,
                                                               _has(no_record)))
    unlisted = findings["unlisted"]
    if unlisted:
        saved = sum(1 for one in unlisted if one["record"] or one["older"])
        lines.append(messages.CHECK_UNLISTED_FOLDERS % (
            wording.count(len(unlisted), "asset folder"), saved))
    if findings["unlisted_versions"]:
        lines.append(messages.CHECK_UNLISTED_VERSIONS % wording.count(
            len(findings["unlisted_versions"]), "version"))
    if findings["orphans"]:
        lines.append(messages.CHECK_ORPHANS % wording.count(len(findings["orphans"]), "file"))
    if findings["leftovers"] or findings["leftover_folders"]:
        lines.append(messages.CHECK_LEFTOVERS_FOUND % files_and_folders(
            len(findings["leftovers"]), len(findings["leftover_folders"])))
    if findings["conflicts"]:
        lines.append(messages.CHECK_CONFLICTS_KEPT % wording.count(
            len(findings["conflicts"]), "copy", "copies"))
    if findings["unknown"]:
        lines.append(messages.CHECK_UNKNOWN_FOUND % wording.and_list(findings["unknown"]))
    for section, rows in findings["no_category"].items():
        if rows:
            lines.append(messages.CHECK_NO_CATEGORY % wording.count(
                len(rows), library_files.section_noun(section, 1)))
    if findings["locations_gone"]:
        lines.append(messages.CHECK_LOCATIONS_GONE % wording.and_list(findings["locations_gone"]))
    if findings["locations_unreachable"]:
        lines.append(messages.CHECK_DRIVE_NOT_CONNECTED)
    if findings["favorites_gone"]:
        lines.append(messages.CHECK_FAVORITES_GONE % wording.count(
            len(findings["favorites_gone"]), "favorite"))
    return lines


def _names(rows: list) -> str:
    """The names of (id, name) rows as one list in words."""
    return wording.and_list([name for _id, name in rows])


def _has(rows: list) -> str:
    """`has` for one row, `have` for more."""
    return "has" if len(rows) == 1 else "have"


def files_and_folders(files: int, folders: int) -> str:
    """`3 files`, `1 folder` or `2 files and 1 folder`: what a line counts."""
    return wording.and_list([wording.count(number, noun) for number, noun
                             in ((files, "file"), (folders, "folder")) if number])


def trash_line(library_dir: str) -> str:
    """What the library's trash holds, and when its oldest day is deleted; counted only here."""
    held = guard.Guard(str(library_dir)).trash_held()
    if not held["files"]:
        return messages.CHECK_TRASH_EMPTY
    return messages.CHECK_TRASH_HOLDS % (wording.count(held["files"], "file"),
                                         wording.byte_size(held["bytes"]),
                                         min(day[1] for day in held["days"] if day[1]))


def summary(findings: dict) -> dict:
    """For Preferences: the light's state, the button's job, the line shown, every line."""
    lists_ok = not any(entry["state"] == "held" for entry in findings["databases"])
    refs = len(findings["locations_gone"]) + len(findings["favorites_gone"])
    parts = (    # (what Repair can fix, whether that part could be checked)
        (sum(1 for entry in findings["databases"] if entry["state"] in MENDS + ("older",)), True),
        (len(findings["older"]) + sum(len(rows) for rows in findings["missing_files"].values())
         + sum(len(rows) for rows in findings["no_record"].values()) + len(findings["unlisted"])
         + len(findings["orphans"]) + len(findings["unlisted_versions"])
         + len(findings["leftovers"]) + len(findings["leftover_folders"])
         + len(findings["unknown"]), lists_ok and not findings["unreadable_folders"]),
        (refs, lists_ok and findings["files_checked"]
         and not (findings["locations_unreachable"] and not refs)))
    lines = report_lines(findings)
    if any(work and checked for work, checked in parts):
        state, button = FOUND, REPAIR
    elif _light_work(findings):
        state, button = UNCHECKED, FIX
    else:    # nothing found, or only what no fix puts right: a part unchecked, a copy kept
        state, button = (UNCHECKED if lines or not all(ok for _work, ok in parts) else CLEAN), CHECK
    return {"state": state, "button": button,
            "info": lines[0] if lines else messages.CHECK_NOTHING_TO_REPAIR, "lines": lines}


def _light_work(findings: dict) -> int:
    """How many findings the light fixes put right: rows with no category."""
    return sum(len(rows) for rows in findings["no_category"].values())


def confirmable(findings: dict) -> list:
    """(key, label) of each thing Fix All removes only once named: rows, files, favorites."""
    named = [(("row", section, asset_id), "%s (%s)" % (name, library_files.section_label(section)))
             for section, rows in findings["missing_files"].items() for asset_id, name in rows]
    kept = recoverable(findings)
    named += [(("path", one["folder"]), one["folder"]) for one in findings["unlisted"]
              if one not in kept]
    named += [(("path", path), path) for path in findings["unknown"] + findings["orphans"]]
    named += [(("favorite", path), messages.CHECK_FAVORITE_LABEL % path)
              for path in findings["favorites_gone"]]
    return named


def fix_all_question(keys: list) -> str:
    """What Fix All asks before it removes what `keys` name: a favorite among them is explained."""
    favorite = any(key[0] == "favorite" for key in keys)
    return messages.CONFIRM_FIX_ALL_TRASH + (" " + messages.CONFIRM_FIX_ALL_FAVORITE if favorite else "")


def recoverable(findings: dict) -> list:
    """The unlisted folders Recover lists: each Materials and Nodes one, its record read or not."""
    return [one for one in findings["unlisted"] if one["section"] in ASSET_SECTIONS]


def _guard(library_dir: str):
    """The guard a fix writes through; refused on a library from before 2.0."""
    held = guard.Guard(library_dir)
    if held.before_2_0():
        raise Refused(messages.LIBRARY_BEFORE_2_0)
    return held


def _section_reading(held, section: str):
    reading = held.read(section)
    if reading.verdict not in (guard.FINE, guard.FRESH):
        raise Refused(_state_line(_STATES.get(reading.verdict, ""), library_files.section_label(section)))
    return reading


def _with_rows(reading, rows: dict, wanted: dict) -> dict:
    """The document with `rows` as its assets, each `wanted` row in its category or one named so."""
    document = dict(reading.document or {})
    table, rows = dict(document.get("categories") or {}), dict(rows)
    for asset_id, named in wanted.items():
        keys = [_category_key(table, key, name) for key, name in named]
        rows[asset_id] = dict(rows[asset_id], categories=[key for key in keys if key])
    return dict(document, assets=rows, categories=table)


def _category_key(table: dict, key: str, name: str) -> str:
    """A record's category: its own id, made again, or Recovered when another has its name."""
    placed = category_list.place(table, name, key)
    if placed or not (key and name):
        return placed or key    # a record that names no category keeps its id, which Fix files
    return category_list.place(table, RECOVERED)


def _row_of(section: str, asset_id: str, record, names: dict) -> tuple:
    """(a row from an asset's record, or a placeholder in Recovered; its (key, name) categories)."""
    if isinstance(record, dict) and record:
        row = {key: value for key, value in record.items() if key not in documents.STAMPS}
        return dict(row, id=asset_id), [(key, names.get(key, ""))
                                        for key in material.category_names(row.get("categories"))]
    row = {"id": asset_id, "name": "%s %s" % (RECOVERED, asset_id)}
    if section == library_files.NODES:
        row["renderer"] = renderers.UNKNOWN_CONTEXT
    return row, [("", RECOVERED)]


def _records_of(library_dir: str, section: str) -> dict:
    """{id: (its record or None, its categories' names)} of every folder holding an asset file."""
    base = material.section_folder(library_dir, section)
    found = {}
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        owner = library_files.folder_id(name)
        if (owner and os.path.isdir(os.path.join(base, name))
                and _scratch_only(os.path.join(base, name)) is None):
            record = asset_record.read(os.path.join(
                base, name, owner + library_files.RECORD_SUFFIX))
            found[owner] = (record[asset_record.METADATA] or None, record[asset_record.NAMES])
    return found


def _to_this_format(change, names) -> None:
    """These databases and asset folders, named as the survey does, converted in `change`."""
    if names:
        conversion.convert_one(conversion.LIBRARY, conversion.Item(
            change, stored.FORMS[0], change.guard.dir), stored.CURRENT, {"only": set(names)})


def _converted(held, names, user: str, walked=None) -> None:
    """`_to_this_format` as a change of its own, and taken out of the older ones of `walked`."""
    def attempt():    # a file that moved under it is read again
        change = held.change(user)
        _to_this_format(change, names)
        change.commit()
    if names:
        guard.retried(attempt)
    if walked is not None:
        walked[3].difference_update(names)


def convert(library_dir: str, shown: dict, user: str = "", walked=None) -> tuple:
    """What the check showed from an older Amaze and still is, converted: (databases, assets)."""
    held = _guard(library_dir)
    databases = [name for name in _in_state(_databases(held), "older")
                 if name in _in_state(shown["databases"], "older")]
    older = (walked or _walk(library_dir))[3]
    folders = [folder for folder in shown["older"] if folder in older]
    _converted(held, databases + folders, user, walked)
    return len(databases), len(folders)


def _older_of(library_dir: str, section: str) -> list:
    """The asset folders of a section with a file from an older Amaze."""
    top = library_files.SECTION_FOLDERS[section] + "/"
    return [folder for folder in _walk(library_dir)[3] if folder.startswith(top)]


def recover(library_dir: str, user: str = "", walked=None):
    """Each unlisted asset folder listed in its section's database from its record; `_counted`."""
    held, added = _guard(library_dir), 0
    for section in ASSET_SECTIONS:    # surveyed per section: the next one reads the rows this adds
        fresh = survey(library_dir, walked=walked)
        if section in _missing(fresh["databases"]):
            continue    # a missing database is written only by Fix All's mend, when asked
        older = [one["folder"] for one in recoverable(fresh) if one["section"] == section and one["older"]]
        if older:
            _converted(held, older, user, walked)
            fresh = survey(library_dir, walked=walked)    # their records read now
        found = [one for one in recoverable(fresh) if one["section"] == section]
        if not found:
            continue
        reading = _section_reading(held, section)
        rows, wanted = dict((reading.document or {}).get("assets") or {}), {}
        for one in found:
            if one["id"] not in rows:
                rows[one["id"]], wanted[one["id"]] = _row_of(
                    section, one["id"], one["record"], one["names"])
                added += 1
        change = held.change(user)
        change.put(reading.ticket, usd_files.marked(
            _with_rows(reading, rows, wanted), section, held.dir, wanted))
        change.commit()
        yield added


def restore(library_dir: str, name: str, backup: str, user: str = "") -> int:
    """A backup as its database, then its assets brought up to date from their records."""
    held = _guard(library_dir)
    try:
        held.restore(name, backup, user)
    except guard.Refused as exc:
        raise Refused(str(exc)) from exc
    if name not in ASSET_SECTIONS:
        return 0    # an older `DataBase.json` names older formats: the next open converts the library
    _converted(held, _older_of(library_dir, name), user)
    reading = _section_reading(held, name)
    rows, wanted = dict((reading.document or {}).get("assets") or {}), {}
    for asset_id, (record, names) in _records_of(library_dir, name).items():
        newer, named = _row_of(name, asset_id, record, names)
        if record and rows.get(asset_id, {}) != newer:    # saved or changed after the backup
            rows[asset_id], wanted[asset_id] = dict(rows.get(asset_id) or {}, **newer), named
    if wanted:
        change = held.change(user)
        change.put(reading.ticket, usd_files.marked(
            _with_rows(reading, rows, wanted), name, held.dir, wanted))
        change.commit()
    return len(wanted)


def rebuild(library_dir: str, name: str, user: str = "") -> int:
    """A Material or Node database that cannot be read, written anew from its records; how many."""
    held = _guard(library_dir)
    if name not in ASSET_SECTIONS or held.read(name).verdict not in (guard.CORRUPT, guard.MISSING):
        raise Refused(messages.CHECK_REBUILD_REFUSED % library_files.section_label(name))
    _converted(held, _older_of(library_dir, name), user)
    made = {asset_id: _row_of(name, asset_id, record, names)
            for asset_id, (record, names) in _records_of(library_dir, name).items()}
    rows = {asset_id: row for asset_id, (row, _named) in made.items()}
    change = held.change(user)
    change.replace(name, usd_files.marked(_with_rows(guard.Reading(name, guard.FRESH, {}), rows, {
        asset_id: named for asset_id, (_row, named) in made.items()}), name, held.dir))
    change.commit()
    return len(rows)


def start_empty(library_dir: str, name: str, user: str = "") -> None:
    """A database that cannot be read and has no backup, written new and empty."""
    held = _guard(library_dir)
    if held.read(name).verdict not in (guard.CORRUPT, guard.MISSING):
        raise Refused(messages.CHECK_REBUILD_REFUSED % library_files.section_label(name))
    document = {}
    if name == library_files.MASTER:    # the guard names its databases
        document = held.with_formats({}, user, library_settings.FILES_NOT_READ)
    change = held.change(user)
    change.replace(name, document)
    change.commit()


def remove_rows(library_dir: str, keys: list, user: str = "", walked=None):
    """The named rows whose files are still missing, removed, their folders trashed; `_counted`."""
    fresh = survey(library_dir, walked=walked)
    if fresh["holding_back"]:
        raise Refused(fresh["holding_back"])
    held, removed = _guard(library_dir), 0
    for section in ASSET_SECTIONS:
        wanted = {key[2] for key in keys if key[:2] == ("row", section)}
        going = [asset_id for asset_id, _name in fresh["missing_files"].get(section, ())
                 if asset_id in wanted]
        if not going:
            continue
        reading = _section_reading(held, section)
        document = reading.document or {}
        left = {part: {key: one for key, one in (document.get(part) or {}).items() if key not in going}
                for part in ("assets", guard.NO_USD) if part in document}
        change = held.change(user)
        change.put(reading.ticket, dict(document, **left))
        trashed = [folder for asset_id in going
                   for folder in fresh["folders"][section].get(asset_id, ())]
        for relative in trashed:    # every folder of the id, as the survey listed them
            change.trash(relative)
        change.commit()
        removed += len(going)
        if walked is not None:
            _forget(walked, trashed)
        yield removed


def trash(library_dir: str, shown: dict, keys: list, user: str = "", walked=None) -> tuple:
    """Leftovers, and the named files the check showed and are still so; (files, folders) moved."""
    fresh = survey(library_dir, walked=walked)
    if fresh["holding_back"]:
        raise Refused(fresh["holding_back"])
    named = {key[1] for key in keys if key[0] == "path"}
    still = {key[1] for key, _label in confirmable(fresh) if key[0] == "path"}
    left = shown["leftovers"] + shown["leftover_folders"]
    going = [path for path in fresh["leftovers"] + fresh["leftover_folders"] if path in left]
    going += sorted(named & still & {key[1] for key, _label in confirmable(shown)
                                     if key[0] == "path"})
    if not going:
        return 0, 0
    folders = sum(1 for path in going
                  if os.path.isdir(os.path.join(library_dir, *library_files.split(path))))
    held = _guard(library_dir)
    change = held.change(user)
    for relative in going:
        change.trash(relative)
    change.commit()
    return len(going) - folders, folders


def uncategorized(library_dir: str, user: str = "", walked=None):
    """Every row with no listed category put in Uncategorized, row and record; `_counted`."""
    held, done = _guard(library_dir), 0
    fresh = survey(library_dir, walked=walked)
    for section in ASSET_SECTIONS:
        loose = [asset_id for asset_id, _name in fresh["no_category"].get(section, ())]
        if not loose:
            continue
        reading = _section_reading(held, section)
        document = _with_rows(reading, (reading.document or {}).get("assets") or {}, {
            asset_id: [("", UNCATEGORIZED)] for asset_id in loose})
        change = held.change(user)
        for asset_id in loose:
            keys = document["assets"][asset_id]["categories"]
            record = _row_record(fresh, section, asset_id)
            if os.path.isfile(record) and not asset_record.unreadable(record):
                metadata = dict(asset_record.read(record)[asset_record.METADATA] or {},
                                categories=keys)
                names = {key: document["categories"][key]["name"] for key in keys}
                asset_record.put_sections(change, held, record, {
                    asset_record.METADATA: metadata, asset_record.NAMES: names})
        change.put(reading.ticket, document)
        change.commit()
        done += len(loose)
        yield done


def rewrite_records(library_dir: str, user: str = "", walked=None):
    """Each row whose network is there and record is not, its record written; `_counted`."""
    held, done = _guard(library_dir), 0
    fresh = survey(library_dir, walked=walked)
    for section in ASSET_SECTIONS:
        if not fresh["no_record"].get(section):
            continue
        document = _section_reading(held, section).document or {}
        rows = document.get("assets") or {}
        lacking = [asset_id for asset_id, _name in fresh["no_record"][section]
                   if isinstance(rows.get(asset_id), dict)]
        if not lacking:
            continue
        change = held.change(user)
        for asset_id in lacking:
            asset_record.put_sections(change, held, _row_record(fresh, section, asset_id),
                                      library_db.row_sections(
                document.get("categories") or {}, rows[asset_id]))
        change.commit()    # a record that appeared since is refused: put_sections read it absent
        done += len(lacking)
        yield done


def set_aside(preferences, shown: dict) -> int:
    """Each location still gone, out of this user's sidebar; its id, name and colour are kept."""
    going = [path for path in shown["locations_gone"] if _gone(path, os.path.isdir)]
    for path in going:
        locations.set_field(preferences, path, "registered", False)    # its name and colour stay
    return len(going)


def drop_favorites(preferences, shown: dict, keys: list) -> int:
    """This user's named favorites of files still gone, removed; no other section's favorite."""
    going = [path for path in shown["favorites_gone"] if ("favorite", path) in keys and _gone(path)]
    if going and not locations.set_favourites(preferences, {path: False for path in going}):
        raise Refused(messages.CHECK_FAVORITES_NOT_SAVED)
    return len(going)


def fix_light(library_dir: str, user: str = "", walked=None) -> dict:
    """The light fixes alone, Preferences' Fix: each row with no category put in Uncategorized."""
    return dict(_counted("uncategorized", uncategorized(library_dir, user, walked)))


def relist(library_dir: str, shown: dict, user: str = "") -> int:
    """Each version the check showed outside its list put back, unless listed since; how many."""
    from amaze.core import versions
    if not shown["unlisted_versions"]:
        return 0
    held = _guard(library_dir)
    networks = [os.path.join(library_dir, *library_files.split(one))
                for one in shown["unlisted_versions"]]
    folders = {library_files.join(library_files.split(one)[:2]) for one in shown["unlisted_versions"]}

    def attempt():    # a list that moved under it is read again
        change = held.change(user)
        _to_this_format(change, folders)    # a version is listed in this Amaze's format
        added = versions.put_back(change, held, networks)
        change.commit()
        return added
    return guard.retried(attempt)


def fix_safe(library_dir: str, preferences, shown: dict, user: str = "") -> dict:
    """What loses nothing: convert, recover, relist, the light fixes, set aside; favorites stay."""
    return _run(_safe_fixes(library_dir, preferences, shown, user, _walk(library_dir)))


def _safe_fixes(library_dir: str, preferences, shown: dict, user: str, walked: tuple):
    """Fix Safe's fixes in turn as (key, what it did), over one walk of the library."""
    yield "left", _missing(_databases(guard.Guard(library_dir)))
    yield "converted", convert(library_dir, shown, user, walked)    # first: the others read them
    yield from _counted("recovered", recover(library_dir, user, walked))
    yield "relisted", relist(library_dir, shown, user)
    yield from _counted("records", rewrite_records(library_dir, user, walked))
    yield from _counted("uncategorized", uncategorized(library_dir, user, walked))
    if _names_library(preferences, library_dir):
        yield "folders", set_aside(preferences, shown)


def _names_library(preferences, library_dir: str) -> bool:
    """Whether the settings name this library: the Files section they reach is then its own."""
    return preferences is not None and library_db.key_of(preferences) \
        == library_db.folder_key(library_dir)


def _counted(key: str, counts):
    """(key, how many so far) as a fix yields its count after each section it wrote; 0 before."""
    yield key, 0
    yield from ((key, count) for count in counts)


def _run(fixes) -> dict:
    """What each fix `fixes` yields did, by its key; a refusal ends the rest, kept as `refused`."""
    done = {}
    try:
        for key, did in fixes:
            done[key] = did
    except (guard.Refused, OSError) as exc:    # what was done stays done; `refused` says why
        done["refused"] = str(exc)
    return done


def _missing(databases: list) -> list:
    """The databases found missing: left as they are by every fix but Fix All's mend."""
    return _in_state(databases, "missing")


def _in_state(databases: list, state: str) -> list:
    return [entry["name"] for entry in databases if entry["state"] == state]


def _mends(held) -> list:
    """(database, state, how, backup and its date or None) for each Fix All mends."""
    found = []
    for entry in _databases(held):
        name = entry["name"]
        if entry["state"] not in MENDS:
            continue
        backup = restorable(held, name)
        how = "restored" if backup else "rebuilt" if name in ASSET_SECTIONS else "emptied"
        found.append((name, entry["state"], how, backup))
    return found


def mend_lines(library_dir: str) -> list:
    """What Fix All writes for each missing database, one line each: ask before `write_missing`."""
    lines = []
    for name, state, how, backup in _mends(guard.Guard(library_dir)):
        label = library_files.section_label(name)
        if state == "missing":
            lines.append(messages.MEND_FROM_BACKUP % (label, backup[1].strftime("%Y-%m-%d %H:%M"))
                         if how == "restored" else messages.MEND_REBUILT % label
                         if how == "rebuilt" else messages.MEND_EMPTY % label)
    return lines


def _all_fixes(library_dir: str, preferences, shown: dict, keys: list, user: str,
               write_missing: bool):
    """Fix All's fixes in turn as (key, what it did), the mend first."""
    mended = {}
    yield "mended", mended    # filled as it goes: a refused mend keeps the ones before it
    _mend(library_dir, user, write_missing, mended)
    walked = _walk(library_dir)    # after the mend, once: remove_rows takes out what it trashes
    yield from _safe_fixes(library_dir, preferences, shown, user, walked)
    if _names_library(preferences, library_dir):
        yield "favorites", drop_favorites(preferences, shown, keys)
    yield from _counted("removed", remove_rows(library_dir, keys, user, walked))
    yield "trashed", trash(library_dir, shown, keys, user, walked)


def _mend(library_dir: str, user: str, write_missing: bool, done: dict) -> None:
    """Each unreadable database, and each missing one when asked, into `done` as it is mended."""
    held = _guard(library_dir)
    for name, state, how, backup in _mends(held):
        if state == "missing" and not write_missing:
            continue    # a file late from a sync service: written only once the user said so
        if how == "restored":
            restore(library_dir, name, backup[0], user)
        elif how == "rebuilt":
            rebuild(library_dir, name, user)
        else:
            start_empty(library_dir, name, user)
        done[name] = how


def restorable(held, name: str):
    """(file name, date) of a database's newest plain backup that reads; None when none does."""
    return next((one for one in held.plain_backups(name) if _reads(held, name, one[0])), None)


def _reads(held, name: str, backup: str) -> bool:
    try:
        document = guard._parse(held.read_file(guard.BACKUP_DIR + "/" + backup),
                                guard.DATABASES[name])[0]
    except OSError:
        return False
    store = stored.VERSION if name == library_files.MASTER else stored.DATABASE
    return (document is not None and not stored.before_2_0(store, document)
            and stored.format_of(document) <= branding.LIBRARY_FORMAT)


def fix_all(library_dir: str, preferences, shown: dict, keys: list, user: str = "",
            write_missing: bool = False) -> dict:
    """Mend, run the safe fixes, remove the named rows, trash what was shown; see `mend_lines`."""
    done = _run(_all_fixes(library_dir, preferences, shown, keys, user, write_missing))
    debug.event("check", "fix all", **{key: value for key, value in done.items()
                                        if key != "mended"}, mended=sorted(done["mended"]))
    return done
