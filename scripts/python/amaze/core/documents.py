"""Documents: each database as keyed sections, changed by a user, merged and saved via guard.py."""

from __future__ import annotations

import collections
import contextlib
import copy
import itertools
import uuid

from amaze.core import debug, guard
from amaze.helpers import hostos

STAMPS = BY, AT = guard.BY, guard.AT    # on every shared entry
SAVE_DELAY_MS = 300    # how long a caller's timer waits after the last change before it saves

SAVED, UNCHANGED, NO_USER, MOVED, DENIED = "", "unchanged", "no-user", "moved", "denied"
UNFINISHED = "unfinished"    # recorded in the journal; the next read or save puts the files in place

_GONE = object()
_changes = globals().get("_changes") or itertools.count(1)    # numbers every document's changes

Collision = collections.namedtuple("Collision", "document section key field by theirs")    # theirs: the value not kept


class Saved:
    """A save's outcome: whether the file holds the change, and the reason when it does not."""

    __slots__ = ("ok", "reason", "detail", "merged", "raised", "kept")

    def __init__(self, ok: bool, reason: str = SAVED, detail: str = "",
                 merged: bool = False, raised=None, kept=()) -> None:
        self.ok, self.reason, self.detail = ok, reason, detail
        self.kept = kept    # the assets another session deleted that this save put back
        self.raised = raised    # the disk's OSError: `detail` names its path on this computer
        self.merged = merged    # another session's changes were read into memory on the way

    def __bool__(self) -> bool:
        return self.ok


def _bare(value):
    """An entry without its stamps, so two are compared by content."""
    if isinstance(value, dict):
        return {key: one for key, one in value.items() if key not in STAMPS}
    return value


def _same(one, other) -> bool:
    return (one is _GONE and other is _GONE) or (
        one is not _GONE and other is not _GONE and _bare(one) == _bare(other))


def _copy(value):
    """A deep copy; the `_GONE` marker is returned as is, not copied."""
    return value if value is _GONE else copy.deepcopy(value)


def _identified(value) -> bool:
    """Whether a value is a list of items that each carry an `id`: merged item by item."""
    return isinstance(value, list) and all(
        isinstance(item, dict) and "id" in item for item in value)


def _differing(one: dict, other: dict) -> set:
    """The keys whose entries differ in content between two tables, stamps aside."""
    return {key for key in set(one) | set(other)
            if one.get(key, _GONE) is not other.get(key, _GONE)
            and not _same(one.get(key, _GONE), other.get(key, _GONE))}


def _writes(key, value) -> bool:
    """Whether an entry can be written to its file; a file name that is not UTF-8 cannot."""
    try:
        guard.encode({str(key): value})
    except ValueError as exc:    # held in memory, it would fail every later save of its database
        debug.event("documents", "entry refused - it cannot be written", error=str(exc))
        return False
    return True


def _merge_items(ours: list, theirs: list, base, collide) -> list:
    """Two lists of identified items against their base; a field both changed keeps ours, reported."""
    by_id = [{str(item["id"]): item for item in side}
             for side in (ours, theirs, base if _identified(base) else [])]
    merged = merge_table(by_id[0], by_id[1], by_id[2], collide)
    return list(merged.values())


def _merge_fields(ours: dict, theirs: dict, base, key, collide) -> dict:
    """One entry field by field; a field both sides changed keeps ours and is reported."""
    base = base if isinstance(base, dict) else {}
    out, took, kept = {}, False, False
    for field in list(ours) + [name for name in theirs if name not in ours]:
        if field in STAMPS:
            continue
        mine, other, was = (side.get(field, _GONE) for side in (ours, theirs, base))
        if _same(other, was):
            value, kept = mine, kept or not _same(mine, was)
        elif _same(mine, was):
            value, took = _copy(other), True
        elif _same(mine, other):
            value = mine
        elif _identified(mine) and _identified(other):    # an item's collision is this field's
            within = collide and (lambda *lost: collide(key, field, theirs.get(BY, ""), lost[-1]))
            value, took, kept = _merge_items(mine, other, was, within), True, True
        else:
            value, kept = mine, True
            if collide is not None:
                collide(key, field, theirs.get(BY, ""), other)
        if value is not _GONE:
            out[field] = value
    source = theirs if took and not kept else ours
    out.update({stamp: source[stamp] for stamp in STAMPS if stamp in source})
    return out


def _merge_entry(ours, theirs, base, key, collide):
    """One entry three ways; `_GONE` marks absent, and an edit is kept over a removal."""
    if _same(theirs, base):
        return ours
    if _same(ours, base):
        return _copy(theirs)
    if _same(ours, theirs) or theirs is _GONE:
        return ours
    if ours is _GONE:
        return _copy(theirs)
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return _merge_fields(ours, theirs, base, key, collide)
    if collide is not None:
        collide(key, "", "", theirs)
    return ours


def merge_table(ours: dict, theirs: dict, base: dict, collide) -> dict:
    """One keyed table three ways, ours in its own order and their additions after."""
    out = {}
    for key in list(ours) + [name for name in theirs if name not in ours]:
        value = _merge_entry(ours.get(key, _GONE), theirs.get(key, _GONE),
                             base.get(key, _GONE), key, collide)
        if value is not _GONE:
            out[key] = value
    return out


def _keep_whole(merged: dict, base: dict, ours: dict, theirs: dict) -> set:
    """An asset one side removed and the other edited keeps what belongs to it; ids they removed."""
    kept = set()
    for key in base["assets"].keys() & merged["assets"].keys():
        if key in ours["assets"] and key in theirs["assets"]:
            continue
        editor = ours if key in ours["assets"] else theirs
        for section in guard.BELONGING:
            if key in editor[section]:
                merged[section].setdefault(key, _copy(editor[section][key]))
        for user, own in editor["favorites"].items():
            if isinstance(own, dict) and key in own:
                merged["favorites"].setdefault(user, {}).setdefault(key, _copy(own[key]))
        if editor is ours:
            kept.add(key)
    return kept


class Document:
    """One database, held in memory as its sections; every change is stamped with a user."""

    def __init__(self, guard_: guard.Guard, name: str, user, defer=None) -> None:
        self.guard = guard_
        self.name = name
        self.kind = guard.DATABASES[name]
        self._user = user
        self._defer = defer    # `defer(save)`: the caller's timer, so many quick changes make one save
        self.collisions = []
        self._last_change = {}    # section -> the number of its last change in memory
        self.reread = {}    # section -> the keys rereads changed, until `take_reread`
        self._data = None
        self.load()

    def user(self) -> str:
        """Who is making changes now; empty when no user is selected."""
        return str((self._user() if callable(self._user) else self._user) or "")

    def load(self) -> None:
        """Read the file as it is now, dropping anything not yet saved."""
        self._use_reading(self.guard.read(self.name))

    def _use_reading(self, reading: guard.Reading) -> None:
        self.verdict, self.why, self.shrunk = reading.verdict, reading.why, reading.shrunk
        self._ticket = reading.ticket
        was, (self._data, self._extra) = self._data, self._split(reading.document or {})
        if was is not None:
            self._note_reread(was)
        self._base = self._snapshot()
        self._dirty = False
        self.kept = set()    # the assets others deleted and this session edited: the next save puts them back
        self._before = None    # inside `one_change`: (data, kept, collisions) without that change
        self._own_save = ""    # the id of this document's last save, "" for none
        self._bases = {}    # save id of this computer -> the data of the file while it was the last
        self._contains(guard.saves_in(reading.document or {}))
        self._count(self.kind.sections)

    def _save_ids(self, saves: dict) -> list:
        """This computer's saves in a record, oldest first; "" is the file before its first."""
        own = saves.get(hostos.computer_id()) or {}
        return ([""] + [str(one) for one in own.get("saves", ())])[-guard.SAVES_KEPT:]

    def _contains(self, saves: dict) -> None:
        """`_base` is the file's data now, and `saves` its record of each computer's last saves."""
        self._saves, ids = saves, self._save_ids(saves)
        self._bases = {one: base for one, base in self._bases.items() if one in ids}
        self._bases[ids[-1]] = self._base
        if self._own_save not in ids:    # put back, or older than the saves recorded
            self._own_save = ""

    def _replaced_at(self, saves: dict):
        """The data our lost changes were made from, when the file's record proves a lost save."""
        ids, order = self._save_ids(saves), list(self._bases)
        if not self._own_save or self._own_save in ids:
            return None
        known = {one for held in self._saves.values() for one in held["saves"]}
        if not any(held["saves"] and held["saves"][-1] not in known for held in saves.values()):
            return None    # no save we have not read: an older file was put in place
        shared = next((one for one in reversed(ids) if one in self._bases), None)
        if shared is None or order.index(shared) > order.index(self._own_save):
            return None    # ours is older than the saves recorded
        if self.guard.restored_over(self.name, self._own_save):
            return None
        return self._bases[shared]

    def _record_with(self, save_id: str) -> dict:
        """The record with this save of this computer added, cut to what is kept of it."""
        ids = [one for one in self._save_ids(self._saves) if one][1 - guard.SAVES_KEPT:]
        saves = dict(self._saves, **{hostos.computer_id(): {
            "at": self.guard.stamp(), "saves": ids + [save_id]}})
        newest = sorted(saves, key=lambda one: str(saves[one].get("at")))[-guard.COMPUTERS_KEPT:]
        return {computer: saves[computer] for computer in newest}

    def _split(self, document: dict) -> tuple:
        """(the declared sections, every key not known here) of a file just parsed: as they are."""
        sections = {name: document.get(name) or {} for name in self.kind.sections}
        extra = {key: value for key, value in document.items()
                 if key not in self.kind.sections and key not in ("format", guard.SAVES)}
        return sections, extra

    def _snapshot(self) -> dict:
        """The data now: its tables copied, its entries shared, as an edit replaces an entry."""
        return {section: ({user: dict(own) if isinstance(own, dict) else own
                           for user, own in self._data[section].items()}
                          if how == guard.PER_USER else dict(self._data[section]))
                for section, how in self.kind.sections.items()}

    def _whole(self, saves: dict) -> dict:
        """The file's content: the sections, the keys not known here, and the record of saves."""
        return dict(self._extra, **self._data, **({guard.SAVES: saves} if saves else {}))

    @property
    def writable(self) -> bool:
        return self._ticket is not None and not self.guard.newer

    @property
    def dirty(self) -> bool:
        return self._dirty

    def _may_change(self, section: str, how: str) -> str:
        """The user making a change to a section of this kind, or empty when it is not allowed."""
        if self.kind.sections.get(section) != how:
            raise KeyError("%s has no %s section %r" % (self.name, how, section))
        return self.user() if self.writable else ""

    def _touch(self, section: str) -> None:
        self._dirty = True
        self._count((section,))
        if self._defer is not None:
            self._defer(self.save)

    def _count(self, sections) -> None:
        self._last_change.update(dict.fromkeys(sections, next(_changes)))

    def last_change(self, section: str) -> int:
        """The number of a section's last change in memory: an edit, a read or a merge; unique."""
        return self._last_change[section]

    def table(self, section: str) -> dict:
        """A shared section as held in memory: read it, never change it in place."""
        return self._data[section]

    def get(self, section: str, key: str, default=None):
        return self._data[section].get(key, default)

    def put(self, section: str, key: str, entry: dict) -> bool:
        """Store one shared entry as this user's change; False when not allowed or nothing changed."""
        user = self._may_change(section, guard.SHARED)
        if not isinstance(entry, dict):
            raise TypeError("a shared entry is a table, not %s" % type(entry).__name__)
        if (not user or _same(self._data[section].get(key, _GONE), entry)
                or not _writes(key, entry)):
            return False
        stamped = copy.deepcopy(_bare(entry))
        stamped[BY], stamped[AT] = user, self.guard.stamp()
        self._data[section][str(key)] = stamped
        self._touch(section)
        return True

    def edit(self, section: str, key: str, **fields) -> bool:
        """Change some fields of one shared entry, making the entry if it is new."""
        return self.put(section, key, dict(self._data[section].get(key) or {}, **fields))

    def drop(self, section: str, key: str) -> bool:
        if not self._may_change(section, guard.SHARED) or key not in self._data[section]:
            return False
        del self._data[section][key]
        self._touch(section)
        return True

    def mine(self, section: str) -> dict:
        """This user's own table in a per-user section; empty when no user is selected."""
        self._may_change(section, guard.PER_USER)
        return self._data[section].get(self.user(), {})

    def everyones(self, section: str) -> dict:
        """{user: table} of a per-user section."""
        return self._data[section]

    def put_mine(self, section: str, key: str, value) -> bool:
        """Store one of this user's own entries; `None` removes it."""
        user = self._may_change(section, guard.PER_USER)
        own = self._data[section].get(user, {})
        if not user or own.get(key, None) == value or not (value is None or _writes(key, value)):
            return False
        if value is None:
            del self._data[section][user][key]
            if not self._data[section][user]:
                del self._data[section][user]
        else:
            self._data[section].setdefault(user, {})[str(key)] = copy.deepcopy(value)
        self._touch(section)
        return True

    def drop_user(self, section: str, user: str) -> bool:
        """Remove one user's whole table from a per-user section; False when not allowed or none."""
        if not self._may_change(section, guard.PER_USER) or user not in self._data[section]:
            return False
        del self._data[section][user]
        self._touch(section)
        return True

    def rekey_everyones(self, section: str, old: str, new: str) -> int:
        """Move the entry at `old` to `new` in every user's table of a per-user section; how many."""
        if old == new:
            return 0
        return self.put_everyones(section, new, self.take_everyones(section, old))

    def take_everyones(self, section: str, key: str) -> dict:
        """Remove `key` from every user's table of a per-user section; {user: what it was}."""
        if not self._may_change(section, guard.PER_USER):
            return {}
        taken = {}
        for user, own in list(self._data[section].items()):
            if isinstance(own, dict) and key in own:
                taken[user] = own.pop(key)
                if not own:
                    del self._data[section][user]
        if taken:
            self._touch(section)
        return taken

    def put_everyones(self, section: str, key: str, by_user: dict) -> int:
        """Each user's entry in `by_user` put at `key`, one already there keeping its fields; how many."""
        if (not by_user or not self._may_change(section, guard.PER_USER)
                or not _writes(key, by_user)):
            return 0
        for user, was in by_user.items():
            own = self._data[section].setdefault(user, {})
            there = own.get(str(key))
            if isinstance(was, dict) and isinstance(there, dict):
                was = dict(was, **there)
            own[str(key)] = there if there is not None and not isinstance(was, dict) else was
        self._touch(section)
        return len(by_user)

    def was(self, section: str, key: str, default=None):
        """A shared entry as the file held it when last read: what the next save replaces."""
        return (self._base.get(section) or {}).get(key, default)

    def changed(self, section: str) -> list:
        """The keys of a section that differ from the file as last read: what the next save writes."""
        return sorted(_differing(self._data[section], self._base.get(section) or {}))

    def _note_reread(self, was: dict) -> None:
        """Keep which entries this user sees differ from `was`, the data before a reread."""
        for section, how in self.kind.sections.items():
            one, other = was[section], self._data[section]
            if how == guard.PER_USER:
                one, other = (table.get(self.user()) or {} for table in (one, other))
            keys = _differing(one, other)
            if keys:
                self.reread.setdefault(section, set()).update(keys)

    def take_reread(self) -> dict:
        """{section: the keys} rereads changed in memory since the last call; once."""
        found, self.reread = self.reread, {}
        return found

    def take_collisions(self, wanted=None) -> list:
        """Each field two users changed at once where ours was kept, or those `wanted` picks; once."""
        found = [one for one in self.collisions if wanted is None or wanted(one)]
        self.collisions = [one for one in self.collisions if not (wanted is None or wanted(one))]
        return found

    def _merge(self, theirs_document: dict) -> None:
        """Merge the file on disk into memory; the disk copy becomes the base of the next merge."""
        theirs, extra = self._split(theirs_document)
        saves = guard.saves_in(theirs_document)
        lost = self._replaced_at(saves)    # our changes since are ours again, not removed by others
        base, was = lost or self._base, self._data
        self._data, self.kept, self.collisions = self._merged(
            (self._data, self.kept, self.collisions), theirs, base)
        if self._before is not None:    # it stays what memory holds without the change being saved
            self._before = self._merged(self._before, theirs, base)
        self._base, self._extra = theirs, extra    # never edited here: the disk's
        self._note_reread(was)
        self._contains(saves)
        self._count(self.kind.sections)
        if lost is not None:
            self._dirty = True
            debug.event("documents", "a save another computer replaced is put back", file=self.name)

    def _merged(self, held: tuple, theirs: dict, base: dict) -> tuple:
        """`held`, (data, assets to put back, collisions), with `theirs` merged in; all new."""
        (data, kept, collisions), merged = held, {}
        collisions = list(collisions)
        for section, how in self.kind.sections.items():
            ours, was = data[section], base[section]

            def collide(key, field, by, theirs, section=section):
                collisions.append(Collision(self.name, section, key, field, by, theirs))
            if how == guard.PER_USER:    # each user's table three ways: one this session did not change takes theirs
                table = {}
                for uid in list(ours) + [one for one in theirs[section] if one not in ours]:
                    own = merge_table(ours.get(uid) or {}, theirs[section].get(uid) or {},
                                       was.get(uid) or {}, None)
                    if own:
                        table[uid] = own
            else:
                table = merge_table(ours, theirs[section], was, collide)
            merged[section] = table
        if "assets" in merged:
            kept = {key for key in kept | _keep_whole(merged, base, data, theirs)
                    if key in merged["assets"] and key not in theirs["assets"]}
        return merged, kept, collisions

    @contextlib.contextmanager
    def one_change(self):
        """A change and its save made inside: a save that fails takes back this change and no other."""
        self._before = self._snapshot(), self.kept, self.collisions
        try:
            yield
        except BaseException:
            self.take_back()
            raise
        finally:
            self._before = None

    def take_back(self) -> None:
        """Inside `one_change`: the data as it is without the change, other sessions' saves merged in."""
        if self._before is None:
            return
        was, (self._data, self.kept, self.collisions) = self._data, self._before
        self._before, self._dirty = None, self._data != self._base
        self._note_reread(was)
        self._count(self.kind.sections)

    def _read_only(self, reading: guard.Reading) -> bool:
        """Take no change: a newer Amaze's file replaces memory, else memory stays; whether it moved."""
        was = (self.verdict, self._data)
        if reading.verdict == guard.NEWER:    # this Amaze never saves what waits: it is dropped
            self._use_reading(reading)
            self.collisions = []
        else:    # the data in memory is kept while the file cannot be read
            self.verdict, self.why, self._ticket = reading.verdict, reading.why, None
        return was != (self.verdict, self._data)

    def refresh(self) -> bool:
        """Read in what another session saved; True when the data in memory changed."""
        reading = self.guard.read(self.name)
        if (self._ticket is not None and reading.ticket is not None
                and reading.ticket.raw == self._ticket.raw):
            return False
        if not reading.writable:
            return self._read_only(reading)
        reopened = self._ticket is None and not self._dirty
        if reopened and not self._own_save:
            self._use_reading(reading)
            return True
        before, waiting = self._data, self._dirty    # `_merge` builds new tables: these stay
        self._merge(reading.document)
        self._ticket = reading.ticket
        self.verdict, self.why, self.shrunk = reading.verdict, reading.why, reading.shrunk
        if self._dirty and not waiting and self._defer is not None:
            self._defer(self.save)
        return reopened or self._data != before

    def save(self, also=None) -> Saved:
        """Write what changed, merging in what another session saved; `also(change)` adds files."""
        if not self._dirty and also is None:
            return Saved(True, UNCHANGED)
        if self._ticket is None:
            return Saved(False, self.verdict, self.why)
        user = self.user()
        if not user:
            return Saved(False, NO_USER)
        merged, save_id, saves = False, uuid.uuid4().hex[:8], self._saves

        def attempt():
            nonlocal saves
            change = self.guard.change(user)
            changes = self._dirty and self._data != self._base    # an edit undone writes nothing
            saves = self._record_with(save_id) if changes else self._saves
            if self._dirty:
                change.put(self._ticket, self._whole(saves))
            if also is not None:
                also(change)    # a file it refuses refuses the whole save; it reads its files anew
            return change, change.commit()

        def again() -> bool:
            nonlocal merged
            reading = self.guard.read(self.name)
            if not reading.writable:
                merged = self._read_only(reading) or merged
                debug.event("documents", "save stopped - the file can no longer be read",
                            file=self.name, verdict=reading.verdict)
                return False
            self._merge(reading.document)
            self._ticket, merged = reading.ticket, True
            return True
        try:
            change, tickets = guard.retried(attempt, again)
        except guard.Moved:
            if not self.writable:
                return Saved(False, self.verdict, self.why, merged)
            return Saved(False, MOVED, merged=merged)
        except OSError as exc:    # the sentence the user can act on; the log keeps the raw error
            debug.event("documents", "save failed", file=self.name, error=str(exc))
            told = hostos.why_failed(exc, exc.filename or "")[1] if exc.errno else str(exc)
            return Saved(False, DENIED, told, merged, raised=exc)
        except guard.Newer as exc:    # read-only until the numbers are ours, showing what the file holds
            merged = self.refresh() or merged
            return Saved(False, guard.NEWER, str(exc), merged)
        except (guard.Refused, ValueError) as exc:
            return Saved(False, DENIED, str(exc), merged)
        self._ticket = tickets.get(self.name, self._ticket)
        self._base = self._snapshot()
        if saves is not self._saves:
            self._own_save = save_id
        self._contains(saves)
        self._dirty = False
        self.verdict = guard.FINE
        kept, self.kept = sorted(key for key in self.kept if key in self.table("assets")), set()
        return Saved(True, UNFINISHED if change.waiting else SAVED, change.waiting, merged, kept=kept)


class Library:
    """One library's documents: one per database, one user, one way to delay a save."""

    def __init__(self, library_dir: str, user, defer=None, disk=None, now=None) -> None:
        self.guard = guard.Guard(library_dir, disk=disk, now=now)
        self._user = user
        self._defer = defer
        self._held = 0
        self._open = {}

    def document(self, name: str) -> Document:
        """The one `Document` of a database in this library, read on first use."""
        if name not in self._open:
            self._open[name] = Document(self.guard, name, self._user, self._deferred)
        return self._open[name]

    def opened(self) -> dict:
        """{name: Document} of every database read so far."""
        return dict(self._open)

    def _deferred(self, save) -> None:
        if self._defer is not None and not self._held:
            self._defer(save)

    @contextlib.contextmanager
    def holding(self):
        """Changes made inside wait for the caller's own `save`, e.g. one with an asset's files."""
        self._held += 1
        try:
            yield self
        finally:
            self._held -= 1

    def refresh(self) -> list:
        """Read in what other sessions saved; the names of the documents that changed."""
        return [name for name, document in self.opened().items() if document.refresh()]
