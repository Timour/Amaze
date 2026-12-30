"""Each open library's databases, one `documents.Library` per folder; saves wait for a timer."""

from __future__ import annotations

import contextlib
import os
import types

from amaze import messages
from amaze.core import debug, documents, guard, library_files
from amaze.helpers import hostos

_libraries: dict = globals().get("_libraries", {})    # library key -> documents.Library
_preferences: dict = globals().get("_preferences", {})    # library key -> the Prefs last passed in
_schedulers: list = globals().get("_schedulers", [])    # the panels' save timers, newest last
_offers: list = globals().get("_offers", [])    # the panels' offers of Update Amaze, newest last
_alerted: dict = globals().get("_alerted", {})    # (library key, database or none) -> the verdict last alerted
_listeners: dict = globals().get("_listeners", {})    # called after each save: the models
_in_use: set = globals().get("_in_use", set())    # library keys in use by a panel's models
_users: dict = globals().get("_users", {})    # library key -> the user last making changes there

TROUBLE = (guard.CORRUPT, guard.MISSING, guard.NEWER, guard.OLDER, guard.BEFORE_2_0)


def key_of(preferences) -> str:
    """The key a library is stored under in this module: its folder, canonical."""
    return folder_key(getattr(preferences, "dir", ""))


def folder_key(folder: str) -> str:
    """`key_of` for the library in `folder`."""
    return hostos.canonical_path_key(str(folder or ""))


def _user_of(key: str) -> str:
    """The user making changes at `key`, one of its own; `""` for none or no folder named."""
    from amaze.core import users
    preferences, found = _preferences.get(key), _libraries.get(key)
    if key_of(preferences) != key:    # the Prefs names another library now: the user it had here
        return _users.get(key, "")
    if found is None or not str(getattr(preferences, "dir", "") or ""):
        return ""    # a folder gone away is the guard's to refuse: the user stays picked
    named = str(getattr(preferences, "library_user", "") or "")
    own = users.holds(found.document(library_files.MASTER), named)
    _users[key] = named if own else ""    # a user of another library, or a deleted one, counts as none
    return _users[key]


def user(preferences) -> str:
    """Who writes to this library now: the user its Prefs names, when it is one of its own."""
    library_for(preferences)
    return _user_of(key_of(preferences))


def library_for(preferences) -> documents.Library:
    """This library's one `documents.Library`, created on the first call."""
    key = key_of(preferences)
    _preferences[key] = preferences
    found = _libraries.get(key)
    if found is None:
        found = documents.Library(str(getattr(preferences, "dir", "") or ""),
                                  lambda: _user_of(key), defer=_deferred)
        _libraries[key] = found
    return found


def document(preferences, name: str) -> documents.Document:
    """One database of this library; `alert_database_problem` alerts once about its problems."""
    found = library_for(preferences).document(name)
    alert_database_problem(key_of(preferences), found)
    return found


def guard_of(preferences) -> guard.Guard:
    """The guard of this library's folder."""
    return library_for(preferences).guard


def why_refused(preferences, name: str) -> str:
    """The sentence for why database `name` takes no change now; "": writable, and its user is set."""
    found = document(preferences, name)
    _read_again(key_of(preferences), found)
    if found.writable and found.user():
        return ""
    return (messages.CHANGE_REFUSED_FOLDER_AWAY if found.guard.unreachable()
            else messages.LIBRARY_FORMAT_AHEAD_READ_ONLY if found.verdict == guard.NEWER or found.guard.newer
            else messages.NO_USER_PICKED if not found.user()
            else messages.CHANGE_REFUSED_READ_ONLY % library_files.section_label(name))


def accepts(preferences, name: str, tell: bool = False) -> bool:
    """Whether a change to database `name` can be kept now; `tell` says why not."""
    reason = why_refused(preferences, name)
    if reason and tell:    # an edit the user made: the status line says why it was not made
        debug.refuse(reason)
    return not reason


def refuse(preferences, reason: str) -> None:
    """Tell why an action failed: `reason`, or that a newer Amaze updated the library when it did."""
    debug.refuse(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY if guard_of(preferences).newer else reason)


def takes_change(model, tell: bool = False) -> bool:
    """The one write gate: rows of the library Prefs names, which `accepts`; `tell` says why not."""
    preferences, name = model.preferences, model.DB_FILENAME
    if getattr(model, "read_from", None) not in (None, key_of(preferences)):
        debug.event("library", "change refused - the rows are from another library",
                    store=name, dir=str(getattr(preferences, "dir", "") or ""))
        return False    # the folder changed and the models have not switched yet
    return accepts(preferences, name, tell)


def _read_again(key: str, held: documents.Document) -> None:
    """Read a database that takes no change, or whose folder went away, once more."""
    if held.writable and not held.guard.unreachable():
        return
    try:
        moved = held.refresh()
    except OSError as exc:
        debug.event("database", "refresh failed", library=key, error=str(exc))
        return
    alert_database_problem(key, held)
    if moved:
        _call_listeners(key, held.name)


def read_latest(preferences, name: str) -> bool:
    """Read in what other sessions saved to database `name`, the models told; whether it changed."""
    moved = document(preferences, name).refresh()
    if moved:
        _call_listeners(key_of(preferences), name)
    return moved


def _call_listeners(key: str, name: str) -> None:
    """Call each `on_saved` listener: the models load what a save or a read merged in."""
    for listener in list(_listeners.values()):
        try:
            listener(key, name)
        except Exception as exc:                             # noqa: BLE001
            debug.event("database", "a listener after a save failed", error=str(exc))


def set_scheduler(schedule) -> None:
    """A panel's save timer: `schedule()` starts it, and it calls `flush()` when it fires."""
    if schedule not in _schedulers:
        _schedulers.append(schedule)


def drop_scheduler(schedule=None) -> None:
    """Forget a panel's timer; with none named, every timer, so each change saves at once."""
    if schedule is None:
        _schedulers.clear()
    elif schedule in _schedulers:
        _schedulers.remove(schedule)


def on_saved(listener) -> None:
    """`listener(key, database)` after every save: the models load what the save merged in."""
    _listeners[listener.__module__ + "." + listener.__qualname__] = listener    # a reload replaces it


def _deferred(save) -> None:
    """A change waits for a panel's timer; with no panel (tests, tools) it saves at once."""
    if _schedulers:
        _schedulers[-1]()
        return
    held = getattr(save, "__self__", None)
    if held is None:
        report_save(save())
        return
    for key, found in list(_libraries.items()):
        if any(one is held for one in found.opened().values()):
            _save_one(key, held)
            return
    report_save(save())


def changed(preferences, name: str) -> None:
    """A changed database is due: the panel's timer saves it, or at once with no panel."""
    held = document(preferences, name)
    if held.dirty:
        _deferred(held.save)


def _records(key: str, held: documents.Document, moved: list):
    """`also` for a section database: each changed row's `<id>.json`, and its folder's name."""
    if held.name not in library_files.SECTION_FOLDERS:
        return None

    def also(change):
        from amaze.core import material
        for asset_id in _recorded(held):
            row = held.get("assets", asset_id)
            if row is None or not material.is_safe_asset_id(asset_id):
                continue    # the delete itself removes a deleted row's files
            own = files = material.folder_in(held.guard.dir, held.name, asset_id)
            named = material.folder_name(row.get("name"), asset_id)
            if asset_id in held.kept and not library_files.holds_asset(own, asset_id):
                trashed = held.guard.asset_in_trash(library_files.SECTION_FOLDERS[held.name], asset_id)
                if trashed:    # deleted by another session: its folder comes back with its row
                    if not os.path.isdir(own):
                        own = os.path.join(os.path.dirname(own), named)
                    files = held.guard.path(*library_files.split(trashed))    # its record is written there, then moved
                    change.bring_back(trashed, held.guard.inside(own))
                    moved.append(asset_id)
            if not os.path.isdir(files):
                continue    # a snippet or color with no file yet has no folder
            if held.name in library_files.ASSET_SECTIONS and not _record(change, held, files, asset_id, row):
                continue
            if os.path.basename(own).lower() != named.lower():    # renamed: its folder follows the record; case alone is no move on every disk
                change.move(held.guard.inside(own), held.guard.inside(
                    os.path.join(os.path.dirname(own), named)))
                moved.append(asset_id)
    return also


def _recorded(held: documents.Document) -> list:
    """The rows whose records the next save writes: changed, or in a renamed category."""
    renamed = {key for key in held.changed("categories")
               if (held.get("categories", key) or {}).get("name")
               != (held.was("categories", key) or {}).get("name")}
    return sorted(set(held.changed("assets")) | {
        asset_id for asset_id, row in held.table("assets").items()
        if renamed and isinstance(row, dict) and renamed & set(row.get("categories") or ())})


def record_sections(held: documents.Document, row: dict) -> dict:
    """The sections of an asset's record its row gives: its metadata and its categories' names."""
    return row_sections(held.table("categories"), row)


def row_sections(table: dict, row: dict) -> dict:
    """`record_sections` for a database's categories `table` as read, without a Document."""
    from amaze.core import asset_record, material
    metadata = {field: value for field, value in row.items() if field not in documents.STAMPS}
    names = {key: str(table[key].get("name") or "")
             for key in material.category_names(metadata.get("categories"))
             if isinstance(table.get(key), dict)}
    return {asset_record.METADATA: metadata, asset_record.NAMES: names}


def _record(change, held, own: str, asset_id: str, row: dict) -> bool:
    """The row's sections into its `<id>.json`; False with no files of its own, or unreadable."""
    from amaze.core import asset_record
    path = os.path.join(own, asset_id + library_files.RECORD_SUFFIX)
    if not library_files.holds_asset(own, asset_id):
        return False    # no files of its own: nothing to rebuild a lost database from
    if asset_record.unreadable(path):
        return False
    asset_record.put_sections(change, held.guard, path, record_sections(held, row))
    return True


def _save_one(key: str, held: documents.Document, also=None, report=True) -> documents.Saved:
    """Save one database, its records and the caller's files; `report` False: the caller tells."""
    from amaze.core import notes
    moved, waiting = [], held.dirty    # the asset folders this save renames; a change to save
    _read_again(key, held)
    if waiting and not held.dirty:    # a newer Amaze's library: the change is dropped, never saved
        return documents.Saved(False, held.verdict, held.why)
    steps = [step for step in (notes.pictures_follow(held) if held.dirty else None,
                               _records(key, held, moved) if held.dirty else None,
                               also) if step is not None]    # last: a record written whole wins

    def every(change):
        for step in steps:
            step(change)
    saved = held.save(also=every if steps else None)
    if not saved:
        held.take_back()    # before the models load what the save merged in
    report_save(saved, held.name, report)
    alert_put_back(held, saved.kept)
    alert_database_problem(key, held)
    if saved.merged or held.reread or (saved and moved):    # entries the models lack, or folders their tiles name
        _call_listeners(key, held.name)
        held.take_reread()    # with no model open, nobody took them
    return saved


def flush(preferences=None) -> dict:
    """Save every change waiting, in this library or all; {database: Saved} of each that had one."""
    done = {}
    for key, found in list(_libraries.items()):
        if preferences is not None and key != key_of(preferences):
            continue
        for name, held in found.opened().items():
            if held.dirty:
                done[name] = _save_one(key, held)
            alert_database_problem(key, held)
            alert_collisions(key, held)
    return done


def save(preferences, name: str, also=None, report=True) -> documents.Saved:
    """Save one database now, `also(change)` adding its files; `report` False: no failure alert."""
    return _save_one(key_of(preferences), document(preferences, name), also, report)


def readable(held, name: str, older: bool = False) -> guard.Reading:
    """Database `name` as `guard.read` gives it; Refused, with the user's sentence, unless it reads."""
    reading = held.read(name, older)
    if not reading.writable:
        raise guard.Refused(messages.DATABASE_NOT_READ % library_files.section_label(name)
                            if reading.verdict == guard.CORRUPT else reading.why)
    return reading


def commit(preferences, fill, why: str, tell=None) -> str:
    """`fill(change, guard)` committed whole, again if a file moves: "", or why nothing changed."""
    held = guard_of(preferences)

    def attempt():
        change = held.change(user(preferences))
        fill(change, held)
        change.commit(tell)
    try:
        guard.retried(attempt)
    except (OSError, guard.Refused) as exc:    # Moved too, once the files kept moving
        debug.event("library", "not written - nothing changed", why=why, error=str(exc))
        return (hostos.why_failed(exc, exc.filename or "")[1] if getattr(exc, "errno", None)
                else str(exc))
    return ""


@contextlib.contextmanager
def saving(preferences, name: str):
    """The library held while the block edits, then `name` saved unless it raised; `.saved`."""
    done = types.SimpleNamespace(saved=None)
    with library_for(preferences).holding():
        yield done
    done.saved = save(preferences, name)


def report_save(saved, name: str = "", failure=True) -> None:
    """Report a save: a failed disk write alerts unless `failure` is False; collisions always."""
    for key, found in list(_libraries.items()):
        for held in found.opened().values():
            alert_collisions(key, held)
    if saved or not failure or saved.reason in (documents.NO_USER,) + TROUBLE:
        return
    debug.event("database", "save failed", file=name, reason=saved.reason,
                detail=saved.detail)
    debug.alert(messages.LIBRARY_WRITE_FAILED % why_not_saved(saved, name),
                key="database-write-failed-%s" % saved.reason)


def why_not_saved(saved, name: str) -> str:
    """The sentence for a failed save of database `name`: what the user can act on."""
    if saved.reason == documents.MOVED:
        return messages.SAVE_KEPT_MOVING % library_files.section_label(name)
    if saved.reason == guard.NEWER:
        return messages.LIBRARY_FORMAT_AHEAD_READ_ONLY
    return saved.detail or (messages.NO_USER_PICKED if saved.reason == documents.NO_USER
                            else saved.reason)


def is_rename(collision) -> bool:
    """Whether two users named one category: its sidebar model takes it, and the pane asks."""
    return (collision.section, collision.field) == ("categories", "name")


def alert_collisions(key: str, held: documents.Document) -> None:
    """Each field two users changed at once, alerted once, naming the other user."""
    for collision in held.take_collisions(lambda one: not is_rename(one)):
        entry = held.get(collision.section, collision.key) \
            if held.kind.sections.get(collision.section) == guard.SHARED else None
        named = str((entry or {}).get("name") or collision.key)
        who = display_name(key, collision.by)
        text = (messages.EDIT_CONFLICT_KEPT_YOURS_BY % (who, named) if who
                else messages.EDIT_CONFLICT_KEPT_YOURS % named)
        debug.event("database", "field collision - this session's value kept",
                    file=collision.document, key=collision.key, field=collision.field,
                    by=collision.by)
        debug.alert(text, key="edit-conflict-%s-%s-%s" % (collision.document, collision.key,
                                                          collision.field))


def alert_put_back(held: documents.Document, kept) -> None:
    """Each asset another session deleted and this one edited, alerted once it is back."""
    for asset_id in kept:
        debug.event("database", "edit kept over a delete", file=held.name, key=asset_id)
        debug.alert(messages.EDIT_KEPT_OVER_DELETE % (held.get("assets", asset_id).get("name") or asset_id),
                    key="edit-kept-over-delete-%s-%s" % (held.name, asset_id))


def display_name(key: str, uid: str) -> str:
    """The name a user goes by in this library, "" when it is not known."""
    found = _libraries.get(key)
    if not uid or found is None:
        return ""
    record = found.document(library_files.MASTER).get("users", str(uid)) or {}
    return str(record.get("name") or "")


def set_offer(offer) -> None:
    """A panel's Update Amaze: `offer(folder)` is True once it says and offers it for that library."""
    if offer not in _offers:
        _offers.append(offer)


def drop_offer(offer) -> None:
    if offer in _offers:
        _offers.remove(offer)


def alert_newer(folder: str) -> None:
    """Once per library and session: it is read-only now, by the panel showing it or as an alert."""
    where = (folder_key(folder), "")
    if where in _alerted:
        return
    _alerted[where] = guard.NEWER
    if not any(offer(where[0]) for offer in reversed(_offers)):
        debug.alert(messages.LIBRARY_FORMAT_AHEAD_READ_ONLY, key="library-newer-%s" % where[0])


guard.when_newer(alert_newer)


def alert_database_problem(key: str, held: documents.Document) -> None:
    """Alert a database's problem once per file per session; cleared when it reads again."""
    where = (key, held.name)
    verdict = held.verdict
    if verdict == guard.HELD:
        _alerted.pop(where, None)
        debug.event("database", "database not opened - access refused", file=held.name,
                    why=held.why)
        return    # access, not damage: read-only until it opens; a save attempt alerts with `why`
    if verdict not in TROUBLE:
        _alerted.pop(where, None)
    elif _alerted.get(where) != verdict:
        _alerted[where] = verdict
        label = library_files.section_label(held.name)
        debug.event("database", "database refused - read-only", file=held.name,
                    verdict=verdict, why=held.why)
        text = ""
        if verdict == guard.NEWER:
            alert_newer(key)    # of the library, not of each database
        elif verdict == guard.BEFORE_2_0:
            if held.name != library_files.MASTER:    # MASTER's is the library's own: the open says it
                text = messages.DATABASE_REFUSED % (label, held.why)
        elif verdict == guard.OLDER:
            text = messages.DATABASE_OLDER_READ_ONLY % label
        elif verdict == guard.MISSING:
            text = messages.DATABASE_MISSING_READ_ONLY % label
        else:
            text = messages.DATABASE_CORRUPT_READ_ONLY % label
        if text:
            debug.alert(text, key="database-%s-%s-%s" % (verdict, key, held.name))
    shrunk = where + ("shrunk",)
    if not held.shrunk:
        _alerted.pop(shrunk, None)
    elif _alerted.get(shrunk) != held.shrunk:
        _alerted[shrunk] = held.shrunk
        holds, backed = held.shrunk
        debug.alert(messages.DATABASE_SHRUNK % (
            library_files.section_label(held.name), holds,
            library_files.section_noun(held.name, holds), backed,
            library_files.section_noun(held.name, backed)), key="shrunk-%s-%s" % where)


def refresh(preferences=None) -> dict:
    """Load other sessions' saves; {library key: [databases that changed]}."""
    moved = {}
    for key, found in list(_libraries.items()):
        if preferences is not None and key != key_of(preferences):
            continue
        try:
            moved[key] = found.refresh()
        except OSError as exc:
            debug.event("database", "refresh failed", library=key, error=str(exc))
            continue
        for held in found.opened().values():
            alert_database_problem(key, held)
            alert_collisions(key, held)
    if any(moved.values()):    # another session saved: its asset folders may be new ▸r/ntfs-folder-mtime
        from amaze.core import material
        material.forget_folders()
    return moved


def preferences_of(key: str):
    """The Prefs last passed in for the library at `key`, or None."""
    return _preferences.get(key)


def use(preferences) -> None:
    """A panel's models now use this library: it stays in `_in_use` until `release`."""
    _in_use.add(key_of(preferences))


def unuse(key: str) -> None:
    """No panel's models use the library at `key` any more; its databases stay until `release`."""
    _in_use.discard(key)


def held_libraries() -> list:
    """The keys of every library whose databases models in this session use."""
    return [key for key in _libraries if key in _in_use]


def release(preferences=None) -> None:
    """Drop the cached databases: on a switch to another library folder, or in a test."""
    from amaze.core import material
    material.forget_folders()
    if preferences is None:
        _libraries.clear()
        _alerted.clear()
        _in_use.clear()
        _users.clear()
        return
    _users.pop(key_of(preferences), None)
    _libraries.pop(key_of(preferences), None)
    _in_use.discard(key_of(preferences))
