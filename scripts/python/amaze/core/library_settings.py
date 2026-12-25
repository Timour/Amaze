"""`DataBase.json`'s own sections: the library's policy, its shared settings and its starter marks."""

from __future__ import annotations

import types

from amaze import conversion
from amaze.conversion import stored
from amaze.core import debug, documents, guard, library_db, library_files, library_policy

POLICY, SETTINGS, MARKS = "policy", "settings", "marks"
VERSION_ENTRY = "library"    # in `policy`: {"version": n}, the library's own version
OVERWRITE_ENTRY = "allow_overwrite"    # in `policy`: {"value": bool}; Preferences > Versions, on or off
DEFAULTS = {OVERWRITE_ENTRY: True}

_SCALARS = (str, int, float)    # what a shared setting may hold; bool passes as int


def _master(preferences):
    return library_db.document(preferences, library_files.MASTER)


def _folder(library_dir: str):
    return types.SimpleNamespace(dir=str(library_dir or ""), library_user="")


THIS_AMAZE = tuple(stored.STORES.values())    # the three numbers this Amaze writes
STAMPED = tuple(stored.STORES)    # their fields in the policy's `library` entry
FILES_NOT_READ = THIS_AMAZE[:1] + library_policy.FORMAT_3_0[1:]    # what they hold is not known: the next open converts


def version_label(version, database: int = 0, record: int = 0) -> str:
    """The format shown to the user, from a library version or the three numbers together."""
    if isinstance(version, (tuple, list)):
        version, database, record = version
    return library_policy.format_label(version, database, record)


def library_formats(library_dir: str) -> tuple:
    """(library version, database format, record format) the library's policy records; zeros for none."""
    if not library_dir:
        return 0, 0, 0
    reading = guard.Guard(str(library_dir)).read(library_files.MASTER)
    return _formats(((reading.document or {}).get(POLICY) or {}).get(VERSION_ENTRY))


def _formats(entry) -> tuple:
    """`library_formats` from the policy's `library` entry."""
    found = [entry.get(field) if isinstance(entry, dict) else None for field in STAMPED]
    found = [one if isinstance(one, int) and not isinstance(one, bool) and one > 0 else 0
             for one in found]
    if not found[0]:
        return 0, 0, 0
    return tuple(one or base for one, base in zip(found, library_policy.FORMAT_3_0))


def written_by_newer(found) -> bool:
    """Whether any of a library's three format numbers is above the one this Amaze writes."""
    return any(one > ours for one, ours in zip(found, THIS_AMAZE))


def opened_as_is(found) -> bool:
    """Whether this Amaze opens a library of these formats as it is: 3.0 or later, none above its own."""
    return not 0 < found[0] < library_policy.FORMAT_3_0[0] and not written_by_newer(found)


def needs_conversion(library_dir: str) -> bool:
    """Whether a step the library needs waits for the user's yes: a 2.0 one, not opened until then."""
    return any(step.asked for step in stored.standing(library_formats(library_dir)))


def library_version(library_dir: str) -> int:
    """The version in the policy of the library in `library_dir`; 0 for a folder that holds none."""
    return library_formats(library_dir)[0]


def stamp(held, user: str = "", formats=THIS_AMAZE) -> dict:
    """The policy's `library` entry that says a library has these three numbers."""
    return dict(zip(STAMPED, formats), **{documents.BY: user, documents.AT: held.stamp()})


def older_than_this_amaze(library_dir: str) -> bool:
    """Whether the library has a format below this Amaze's, so its files are converted first."""
    return any(one < ours for one, ours in zip(library_formats(library_dir), THIS_AMAZE))


def bring_to_format(preferences, agreed: bool = False, tell=None) -> str:
    """The library in this Amaze's format in one change, its write told; "", or why it is not yet."""
    found = library_formats(preferences.dir)
    if not opened_as_is(found) and not (agreed and found[0] == library_policy.LAYOUT_2_0):
        raise guard.Refused("a library of format %s is not converted unasked" % version_label(found))

    def fill(change, held) -> None:
        was = library_formats(held.dir)
        steps = stored.standing(was)
        if steps:
            count = conversion.convert_one(conversion.LIBRARY, conversion.Item(
                change, version_label(was), held.dir), stored.CURRENT, {})
            debug.event("library", "files to this format", dir=held.dir, records=count)
        reading = library_db.readable(held, library_files.MASTER)
        document = reading.document
        for step in steps:
            if step.takes == stored.MASTER:
                document = stored.function(step)(document)
        policy = dict(document.get(POLICY) or {}, **{VERSION_ENTRY: stamp(held, change.user)})
        change.put(reading.ticket, dict(document, **{POLICY: policy}))
    why = library_db.commit(preferences, fill, "this Amaze's format", tell)
    if why:
        return why
    library_db.refresh(preferences)    # a database read before this holds what was written
    return library_db.guard_of(preferences).read(library_files.MASTER).why    # it may wait on a held file


def policy_readable(preferences) -> bool:
    """Whether the library's policy can be read; nothing is saved over an asset without it."""
    return _master(preferences).verdict in (guard.FINE, guard.FRESH)


def allow_overwrite(library_dir_or_preferences) -> bool:
    """Whether saving over a material keeps a version (Enable Asset Versions); False if unreadable."""
    preferences = library_dir_or_preferences
    if isinstance(preferences, str):
        if not preferences:
            return DEFAULTS[OVERWRITE_ENTRY]
        reading = guard.Guard(preferences).read(library_files.MASTER)
        if reading.verdict not in (guard.FINE, guard.FRESH):
            return False
        entry = ((reading.document or {}).get(POLICY) or {}).get(OVERWRITE_ENTRY)
    else:
        if not policy_readable(preferences):
            return False
        entry = _master(preferences).get(POLICY, OVERWRITE_ENTRY)
    value = entry.get("value") if isinstance(entry, dict) else None
    return value if isinstance(value, bool) else DEFAULTS[OVERWRITE_ENTRY]


def set_allow_overwrite(preferences, allowed: bool) -> bool:
    """Save the overwrite setting in the library's policy; True when it was saved."""
    held = _master(preferences)
    if not held.writable or not held.user():
        return False
    held.put(POLICY, OVERWRITE_ENTRY, {"value": bool(allowed)})
    return bool(library_db.save(preferences, library_files.MASTER))


def set_values(preferences, mapping: dict) -> bool:
    """Write many shared settings as one change; TypeError for a value that is not a scalar."""
    held = _master(preferences)
    for key, value in (mapping or {}).items():
        if not isinstance(value, _SCALARS):
            raise TypeError("a shared setting is a scalar, not %s" % type(value).__name__)
    if not held.writable or not held.user():
        return False
    with library_db.saving(preferences, library_files.MASTER) as done:
        for key, value in (mapping or {}).items():
            held.put(SETTINGS, str(key), {"value": value})
    return bool(done.saved)


def takes_writes(preferences) -> bool:
    """Can a shared setting be saved now? When False, keep the local copy and retry later."""
    held = _master(preferences)
    if held.verdict != guard.FINE:
        return False    # no `DataBase.json` yet: creating a library writes the first one
    if _formats(held.get(POLICY, VERSION_ENTRY)) != THIS_AMAZE:
        return False    # an older library is first written by its conversion, a newer one never
    return library_db.accepts(preferences, library_files.MASTER)


def all_values(preferences) -> dict:
    """Every shared setting, `{key: value}`."""
    return {key: entry["value"] for key, entry in _master(preferences).table(SETTINGS).items()
            if isinstance(entry, dict) and "value" in entry}


def clear(preferences, keys) -> bool:
    """Reset the named settings by removing them."""
    held = _master(preferences)
    with library_db.saving(preferences, library_files.MASTER) as done:
        for key in keys:
            held.drop(SETTINGS, str(key))
    return bool(done.saved)


def marked(preferences, mark: str) -> bool:
    """Whether the library records `mark`, set once a starter was offered in this library."""
    return bool(_master(preferences).get(MARKS, mark))


def mark(preferences, mark: str, **facts) -> bool:
    """Record `mark` in the library, saved now; True once it is there."""
    held = _master(preferences)
    if held.get(MARKS, mark):
        return True
    if not held.put(MARKS, mark, dict(facts, offered=True)):
        return False    # the database refused the change: nothing recorded, so return False
    return bool(library_db.save(preferences, library_files.MASTER))
