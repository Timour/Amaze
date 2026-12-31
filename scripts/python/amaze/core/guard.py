"""Guard: all access to a library's files - read with a Ticket, change as one unit, give verdicts."""

from __future__ import annotations

import contextlib
import datetime
import errno
import hashlib
import itertools
import json
import os
import stat
import threading
import uuid

from amaze import branding, messages
from amaze.conversion import stored
from amaze.core import debug, library_files
from amaze.helpers import hostos

FINE, FRESH, CORRUPT, MISSING = "fine", "fresh", "corrupt", "missing"
NEWER, OLDER = "newer", "older"    # in the format of another Amaze: refused, an older one until converted
BEFORE_2_0 = "before 2.0"    # from an Amaze older than 2.0: refused for good
HELD = "held"    # there, but it cannot be opened now: another program has it, or no permission
SHARED, PER_USER = "shared", "per-user"
BY, AT = "_by", "_at"    # on every shared entry: who changed it last, and when

MASTER = "DataBase.json"
MANIFEST = "manifest"    # in MASTER: the databases this library has, so a missing one is detected
BACKUP_DIR, TRASH_DIR = "backup", "trash"
JOURNAL = ".amaze-journal"    # present only while a change of several files is being applied
STEPS = ("swap", "move", "remove")    # the journal steps `_apply` carries out
SCRATCH = ".writing"
BACKUP_TAIL = ".bak"
UNDO_TAIL = ".before-restore.bak"
UNREADABLE_MARK = ".unreadable-"
STAMP = "%Y-%m-%d_%H%M%S"
RECENT_BACKUPS = 3
DAILY_BACKUP_DAYS = 30
BACKUP_SPACING_S = 30 * 60    # a save sooner than this after the newest backup makes no new one
TRASH_DAYS = 30
SHRUNK_FLOOR = 4    # a database this small or smaller in its backup is never called shrunk
COMMIT_TRIES = 3    # reads of a file that keeps moving before a change gives up
SAVES = "saves"    # in every database: the record of each computer's last saves, `saves_in`
SAVES_KEPT = 10    # the ids of its last saves recorded for one computer
COMPUTERS_KEPT = 50    # the computers in the record: the one that saved longest ago goes first
UNCHECKED = object()    # `Change.put_file` without the bytes its content was made from


class Kind:
    """One database a library holds: its sections and the one counted."""

    def __init__(self, sections: dict, counted: str = "") -> None:
        self.sections = dict(sections)
        self.counted = counted

    def rows(self, document) -> int:
        """How many entries the counted section holds; a per-user one sums every user's table."""
        held = (document or {}).get(self.counted) or {}
        if self.sections.get(self.counted) != PER_USER:
            return len(held)
        return sum(len(table) for table in held.values() if isinstance(table, dict))


NO_USD = "no_usd"    # why a material or a LOP setup has no `<id>.usd`, `core/usd_files`; no entry: it has one
_ASSETS = {"assets": SHARED, "categories": SHARED, "comments": SHARED, "icons": SHARED,
           "favorites": PER_USER, NO_USD: SHARED}
BELONGING = ("comments", "icons", NO_USD)    # the shared entries under an asset's id beside its row

DATABASES = {
    MASTER: Kind({"policy": SHARED, "settings": SHARED, "users": SHARED, MANIFEST: SHARED,
                  "marks": SHARED}),
    "materials.json": Kind(_ASSETS, "assets"),
    "nodes.json": Kind(_ASSETS, "assets"),
    "code.json": Kind(_ASSETS, "assets"),
    "colors.json": Kind(_ASSETS, "assets"),
    "files.json": Kind({"locations": PER_USER, "paths": SHARED, "comments": SHARED,
                        "icons": SHARED, "favorites": PER_USER}, "locations"),
}


_after_steps: list = []
_when_newer: list = []
_newer: set = set()    # canonical folders of the libraries last seen updated by a newer Amaze
_backup_counts: dict = {}    # a database's path -> ((its newest backup, its disk state), its rows)


def after_steps(listener) -> None:
    """Have `listener(library_dir, steps)` told after each change's steps are on disk."""
    if listener not in _after_steps:
        _after_steps.append(listener)


def when_newer(listener) -> None:
    """Have `listener(library_dir)` told at each change refused as a newer Amaze updated the library."""
    if listener not in _when_newer:
        _when_newer.append(listener)


class Refused(Exception):
    """A read or a change Guard does not allow; its message is the reason."""


class Newer(Refused):
    """A newer Amaze updated the library: this one writes nothing into it."""


class Moved(Refused):
    """The file differs from what the ticket read: read it again, merge, and try once more."""


def retried(attempt, again=None, tries: int = COMMIT_TRIES):
    """`attempt()` commits a change; after a Moved, `again()` reads anew and it runs once more."""
    for left in reversed(range(tries)):
        try:
            return attempt()
        except Moved:
            if (again is not None and again() is False) or not left:
                raise


def _reporter(tell, total: int):
    """`told(name)` calls `tell(done, total, name)`; one that raises, on an Esc too, stops nothing."""
    done, failed = itertools.count(), []

    def told(name: str) -> None:
        try:
            tell(next(done), total, name)
        except Exception as exc:                         # noqa: BLE001 - the change goes on
            if not failed:
                debug.event("guard", "a write's report failed", error=str(exc))
            failed.append(name)
    return told


class Disk:
    """The filesystem as Guard uses it; a test substitutes one that stops at a chosen step."""

    def read(self, path: str) -> bytes:
        with open(path, "rb") as handle:
            return handle.read()

    def exists(self, path: str) -> bool:
        return os.path.lexists(path)

    def names(self, folder: str) -> list:
        try:
            return sorted(os.listdir(folder))
        except OSError:
            return []

    def write(self, path: str, data: bytes) -> None:
        """`data` as the whole of a new file at `path`, flushed; the folder is made if needed."""
        hostos.check_sandbox(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())

    def flush(self, path: str) -> None:
        """A file written by another program, flushed as `write` flushes its own."""
        hostos.flush_file(path)

    def swap(self, scratch: str, target: str) -> None:
        """`scratch`, flushed already, becomes `target` in one rename, keeping that file's mode."""
        hostos.check_sandbox(target)
        os.makedirs(os.path.dirname(target), exist_ok=True)    # a file added by `take` may go into a new folder
        hostos.rename_over(scratch, target)

    def move(self, source: str, target: str) -> None:
        hostos.check_sandbox(target)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        hostos.replace_file(source, target)    # past a file held a moment ▸r/held-file-blocks-folder-rename

    def remove(self, path: str) -> None:
        hostos.check_sandbox(path)
        hostos.remove_file(path)

    def remove_folder(self, path: str) -> None:
        hostos.check_sandbox(path)
        hostos.remove_folder(path)


def _tree(root: str, names=None) -> tuple:
    """(files, folders) in `root`, only inside its items `names` when given; a link is a file."""
    files, folders = set(), set()
    for name in os.listdir(root) if names is None else names:
        path = os.path.join(root, name)
        if os.path.isdir(path) and not os.path.islink(path):
            inner = _tree(path)
            files.update(os.path.join(name, one) for one in inner[0])
            folders.update([name], (os.path.join(name, one) for one in inner[1]))
        elif os.path.lexists(path):
            files.add(name)
    return files, folders


def put_in_place(staged: str, target: str, last: str, names=None, disk: Disk = None) -> list:
    """Make `target` hold `staged`, file `last` last; the old files that stay ▸p/updater-shape"""
    disk = disk or Disk()
    files, folders = _tree(staged, names)
    old_files, old_folders = _tree(target, names) if os.path.isdir(target) else (set(), set())
    stay = []
    for name in sorted(old_files - files):    # first: a name that changed only its case is one file
        path = os.path.join(target, name)
        try:
            disk.remove(path)
        except OSError as exc:    # an old file that stays fails nothing
            debug.event("guard", "an old file was not deleted", file=path, error=str(exc))
            stay.append(path)
    for name in sorted(old_folders - folders, reverse=True):    # the deepest first
        with contextlib.suppress(OSError):    # one that holds a file that stays
            disk.remove_folder(os.path.join(target, name))
    for name in sorted(files, key=lambda name: (name == last, name)):
        path, data = os.path.join(target, name), disk.read(os.path.join(staged, name))
        if name in old_files:
            if disk.read(path) == data:
                continue
            os.chmod(path, os.stat(path).st_mode | stat.S_IWUSR)    # Windows replaces no read-only file
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with hostos.scratch_beside(path) as scratch:
            disk.write(scratch, data)
    return stay


class Ticket:
    """The record of one read: a database's name and exactly the bytes it held, None when absent."""

    __slots__ = ("name", "raw")

    def __init__(self, name: str, raw) -> None:
        self.name = name
        self.raw = raw


class Reading:
    """What a read found: the verdict, the document if it parsed, a ticket if it may be written."""

    def __init__(self, name: str, verdict: str, document=None, ticket=None, why: str = "",
                 shrunk=None) -> None:
        self.name = name
        self.verdict = verdict
        self.document = document
        self.ticket = ticket
        self.why = why
        self.shrunk = shrunk    # (its count, its newest backup's count) when under half, else None

    @property
    def writable(self) -> bool:
        return self.ticket is not None


def encode(document: dict) -> bytes:
    """A document as the bytes of its file, stamped with the format: the same bytes on every OS."""
    stamped = dict(document, format=max(stored.format_of(document), branding.LIBRARY_FORMAT))
    return (json.dumps(stamped, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _parse(raw: bytes, kind: Kind) -> tuple:
    """(document, empty text) for a database of this kind, else (None, why it is not one)."""
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(document, dict):
        return None, "the file holds %s, not a database" % type(document).__name__
    for section in kind.sections:
        if section in document and not isinstance(document[section], dict):
            return None, "its %s section is %s, not a table" % (
                section, type(document[section]).__name__)
    return document, ""


def _before_2_0(name: str, document: dict) -> bool:
    """Whether an Amaze older than 2.0 wrote it: MASTER by its stamp, any other by its format."""
    return stored.before_2_0(stored.VERSION if name == MASTER else stored.DATABASE, document)


def saves_in(document: dict) -> dict:
    """{computer: {"at", "saves": [id]}}: the last saves of each computer a database contains."""
    found = document.get(SAVES)
    return {computer: one for computer, one in found.items()
            if isinstance(one, dict) and isinstance(one.get("saves"), list)
            } if isinstance(found, dict) else {}


def _is_older(document: dict, name: str) -> bool:
    """Whether a database is read only once converted; MASTER, which says the versions, always is."""
    return name != MASTER and stored.format_of(document) < branding.LIBRARY_FORMAT


def holds_database(library_dir: str) -> bool:
    """Whether any database of a library is in `library_dir`, readable or not."""
    return any(os.path.isfile(os.path.join(library_dir, name)) for name in DATABASES)


class Guard:
    """One library's files: every read, write, removal and verdict on them goes through here."""

    def __init__(self, library_dir: str, disk: Disk = None, now=None) -> None:
        self.dir = str(library_dir)
        self.disk = disk or Disk()
        self._now = now or datetime.datetime.now
        self._lock = threading.RLock()
        self._was_here = False    # a database was read: an empty folder now is a drive not mounted
        self._quietly(self.recover)    # a change still waiting on a file reads as HELD, never raises here

    def stamp(self) -> str:
        """Now, in the text format of every date that Guard and documents.py write."""
        return self._now().strftime(STAMP)

    def with_formats(self, master: dict, user: str = "", formats=tuple(stored.STORES.values())) -> dict:
        """MASTER's document, its policy saying the library has these three numbers."""
        entry = dict(zip(stored.STORES, formats), **{BY: user, AT: self.stamp()})
        return dict(master, **{stored.POLICY: dict(master.get(stored.POLICY) or {}, **{
            stored.VERSION_ENTRY: entry})})

    def path(self, *parts: str) -> str:
        """A path inside the library; `hostos.PathOutsideBase` for one outside it."""
        return hostos.contained_join(self.dir, *parts)

    def _relative(self, relative: str) -> str:
        return self.path(*library_files.split(str(relative)))

    def unreachable(self) -> str:
        """Why the library cannot be used: its folder, or every database read here, is gone; else ""."""
        if os.path.isdir(self.dir) and (holds_database(self.dir) or not self._was_here):
            return ""
        return hostos.why_not_there(self.dir)

    def inside(self, path: str) -> str:
        """`path` relative to the library, `/` separated; empty for one outside it."""
        try:
            relative = os.path.relpath(os.path.abspath(str(path)), os.path.abspath(self.dir))
        except ValueError:    # another drive on Windows
            return ""
        relative = relative.replace("\\", "/")
        if relative == "." or relative == ".." or relative.startswith("../"):
            return ""
        return relative

    def relative(self, path: str) -> str:
        """`path` relative to the library, as `inside`; Refused for one outside it."""
        relative = self.inside(path)
        if not relative:
            raise Refused("%s is outside the library" % path)
        return relative

    def recover(self) -> bool:
        """Finish a change a crash left half applied; True when there was one."""
        journal = self.path(JOURNAL)
        if not self.disk.exists(journal):
            return False
        with self._lock, hostos.file_lock(journal) as held:
            if not held:
                return False    # another session on this machine is applying it now
            return self._finish_journal()

    def _waiting(self) -> bool:
        """Whether a recorded change is still not fully applied, after one more attempt."""
        journal = self.path(JOURNAL)
        if not self.disk.exists(journal):
            return False
        self._quietly(self.recover)
        return self.disk.exists(journal)

    def _finish_journal(self) -> bool:
        """`recover`'s work, for a caller that already holds the machine lock."""
        journal = self.path(JOURNAL)
        if not self.disk.exists(journal) or self.before_2_0():
            return False
        try:
            raw = self.disk.read(journal)    # OSError: in use now, so it stays for a later run
        except FileNotFoundError:    # another run finished it
            return False
        try:
            steps = json.loads(raw.decode("utf-8"))["steps"]
            runs = self._runnable(steps)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            debug.event("guard", "journal unreadable - set aside", error=str(exc))
            self._quietly(self.disk.move, journal, journal + UNREADABLE_MARK + "journal")
            return False
        if not runs:
            debug.event("guard", "journal holds a step this Amaze does not know - left in place")
            return False
        self._apply(steps)
        self._drop_journal()
        debug.event("guard", "a change left half applied was finished", steps=len(steps))
        return True

    def _drop_journal(self) -> None:
        """Remove the journal of steps all applied; one already gone was finished by another run."""
        try:
            self.disk.remove(self.path(JOURNAL))
        except FileNotFoundError:
            pass    # another computer applied the same steps and removed it first

    def _runnable(self, steps) -> bool:
        """Whether `_apply` knows every step; ValueError for steps that are no steps at all."""
        if not isinstance(steps, list):
            raise ValueError("the journal's steps are %s, not a list" % type(steps).__name__)
        known = True
        for step in steps:
            if not isinstance(step, dict) or not isinstance(step.get("op"), str):
                raise ValueError("a journal step is not a step")
            names = ("to",) if step["op"] == "remove" else ("from", "to")
            for name in names:
                if not isinstance(step.get(name), str) or not step[name]:
                    raise ValueError("a journal step names no file")
                self._relative(step[name])    # `hostos.PathOutsideBase`, a ValueError, for one outside
            known = known and step["op"] in STEPS
        return known

    def _apply(self, steps: list, told=None) -> None:
        """Carry out journal steps; each is skipped when a run before this one already did it."""
        try:
            for step in steps:
                if told:
                    told(step["to"])
                source = self._relative(step["from"]) if "from" in step else ""
                target = self._relative(step["to"])
                try:
                    if step["op"] == "swap" and self.disk.exists(source):
                        self.disk.swap(source, target)
                    elif step["op"] == "move" and self.disk.exists(source) and not self.disk.exists(
                            target):    # a trash target is new in its change: one that exists was moved already
                        self.disk.move(source, target)
                    elif step["op"] == "remove" and self.disk.exists(target):
                        self.disk.remove(target)
                except FileNotFoundError:
                    continue    # removed between the check and the step: another run did it
        finally:    # told even when a step failed: the ones before it are on disk
            for listener in list(_after_steps):
                try:
                    listener(self.dir, steps)
                except Exception as exc:                     # noqa: BLE001 - the change stands
                    debug.event("guard", "a listener failed after a change", error=str(exc))

    def _quietly(self, act, *args) -> bool:
        try:
            act(*args)
            return True
        except OSError as exc:
            debug.event("guard", "housekeeping step failed", step=act.__name__, error=str(exc))
            return False

    def bytes_of(self, name: str):
        """A database's bytes as they are now, None when it is not there; OSError when it is in use."""
        path = self.path(name)
        return self.disk.read(path) if self.disk.exists(path) else None

    @property
    def newer(self) -> bool:
        """Whether a newer Amaze updated the library, as its numbers were last read here."""
        return bool(_newer) and hostos.canonical_path_key(self.dir) in _newer

    def _document(self, name: str):
        """A database as it is on disk, whatever its format; None when it is gone, damaged or in use."""
        try:
            return _parse(self.disk.read(self.path(name)), DATABASES[name])[0]
        except OSError:
            return None

    def before_2_0(self, master=UNCHECKED) -> bool:
        """Whether an Amaze older than 2.0 made the library, by MASTER, else by any other database."""
        master = self._document(MASTER) if master is UNCHECKED else master
        if master is not None:
            return _before_2_0(MASTER, master)
        others = {name: self._document(name) for name in DATABASES if name != MASTER}
        return any(one is not None and _before_2_0(name, one) for name, one in others.items())

    def stamped_newer(self, master) -> bool:
        """`newer` from MASTER's document, kept for every Guard on the folder; None says no."""
        found = stored.written_by_newer(stored.stamped(master))
        if found:
            _newer.add(hostos.canonical_path_key(self.dir))
        elif self.newer:
            _newer.discard(hostos.canonical_path_key(self.dir))
        return found

    def _still_newer(self) -> bool:
        """`newer`, its numbers read again when it says so; as it was while MASTER is in use."""
        try:
            return self.newer and self.stamped_newer(
                _parse(self.bytes_of(MASTER) or b"", DATABASES[MASTER])[0])
        except OSError:
            return True

    def read(self, name: str, older: bool = False) -> Reading:
        """One database as it is now, a ticket if FINE or FRESH; `older`: the conversion's own read."""
        kind = DATABASES.get(name)
        if kind is None:
            raise Refused("%s is no database of a library" % name)
        away = self.unreachable()
        if away:    # a drive or share gone: never read as a new, empty library
            return Reading(name, HELD, why=away)
        if self._waiting():
            return Reading(name, HELD, why="a change is waiting on a file that is in use")
        path = self.path(name)
        if not self.disk.exists(path):
            if self.known(name):
                return Reading(name, MISSING, why="it was here before and is gone")
            return Reading(name, FRESH, {}, Ticket(name, None))
        try:
            raw = self.disk.read(path)
        except OSError as exc:
            return Reading(name, HELD, why=hostos.why_not_read(exc, path))
        self._was_here = True
        document, why = _parse(raw, kind)
        if document is None:
            self._keep_unreadable(name, raw)
            return Reading(name, CORRUPT, why=why)
        if self._still_newer():
            return Reading(name, NEWER, document, why=messages.LIBRARY_SAVED_BY_NEWER)
        if stored.format_of(document) > branding.LIBRARY_FORMAT:
            return Reading(name, NEWER, document, why=messages.SAVED_BY_NEWER)
        if _before_2_0(name, document):
            return Reading(name, BEFORE_2_0, document if name == MASTER else None,    # it names the version, the users
                           why=messages.LIBRARY_BEFORE_2_0)
        if not older and _is_older(document, name):
            return Reading(name, OLDER, why=messages.SAVED_BY_OLDER)
        return Reading(name, FINE, document, Ticket(name, raw),
                       shrunk=self._shrunk(name, kind, document))

    def read_file(self, relative: str) -> bytes:
        """The bytes of any other file in the library; OSError when it cannot be read."""
        return self.disk.read(self._relative(relative))

    def health(self) -> list:
        """A `Reading` for every database a library can hold, in the order they are declared."""
        return [self.read(name) for name in DATABASES]

    def known(self, name: str) -> bool:
        """Whether this library has or had a database: the one place that decides an absent one existed."""
        if self.disk.exists(self.path(name)):
            return True
        if name == MASTER:    # another database reads; a same-named older file alone does not count
            if any(self._document(other) is not None for other in DATABASES if other != MASTER):
                return True
        else:
            master = self._document(MASTER)
            if master is not None:    # its manifest names every database made
                return name in (master.get(MANIFEST) or {})
        return bool(self.backups(name)) or (    # no manifest to ask: what the database left
            name in library_files.ASSET_SECTIONS and bool(library_files.asset_folders(
                self.path(library_files.SECTION_FOLDERS[name]))))

    def _keep_unreadable(self, name: str, raw: bytes) -> None:
        """One copy of an unreadable database in `backup/`, once per content; never of an empty one."""
        if not raw or self.before_2_0():    # nothing is written into a library from before 2.0
            return
        target = self.path(BACKUP_DIR, name + UNREADABLE_MARK + hashlib.sha256(raw).hexdigest()[:8])
        if self.disk.exists(target):
            return    # put in place by a rename, so a copy under its own name is whole
        scratch = "%s.%s%s" % (target, uuid.uuid4().hex[:8], SCRATCH)
        if not (self._quietly(self.disk.write, scratch, raw)
                and self._quietly(self.disk.swap, scratch, target)) and self.disk.exists(scratch):
            self._quietly(self.disk.remove, scratch)

    def backups(self, name: str) -> list:
        """(file name, when) of each backup of one database, newest first."""
        found = []
        for entry in self.disk.names(self.path(BACKUP_DIR)):
            if not entry.startswith(name + ".") or not entry.endswith(BACKUP_TAIL):
                continue
            stamp = entry[len(name) + 1:].split(".")[0]
            try:
                found.append((entry, datetime.datetime.strptime(stamp, STAMP)))
            except ValueError:
                continue
        return sorted(found, key=lambda one: one[1], reverse=True)

    def plain_backups(self, name: str) -> list:
        """The backups of one database, newest first, without the undo copies a restore leaves."""
        return [one for one in self.backups(name) if not one[0].endswith(UNDO_TAIL)]

    def _shrunk(self, name: str, kind: Kind, document: dict):
        """(holds, backup holds) when a database holds under half of its newest backup."""
        newest = self.plain_backups(name)
        if not kind.counted or not newest:
            return None
        path = self.path(BACKUP_DIR, newest[0][0])
        seen = (path, hostos.disk_state(path))    # the same backup file, unchanged: counted once
        counted, there = _backup_counts.get(self.path(name), (None, 0))
        if counted != seen:
            try:
                backed, _why = _parse(self.disk.read(path), kind)
            except OSError:
                return None
            there = kind.rows(backed)
            _backup_counts[self.path(name)] = (seen, there)
        here = kind.rows(document)
        return (here, there) if there > SHRUNK_FLOOR and here * 2 < there else None

    def _backup_steps(self, name: str, raw: bytes, tail: str = BACKUP_TAIL, spaced=True,
                      written=None) -> list:
        """Write the old bytes of a database as a new backup's scratch; its swap step, or none."""
        now = self._now()
        newest = self.plain_backups(name)
        if spaced and newest:
            if 0 <= (now - newest[0][1]).total_seconds() < BACKUP_SPACING_S:    # a backup dated in the future means a clock change, not a recent backup
                return []
            try:
                if self.disk.read(self.path(BACKUP_DIR, newest[0][0])) == raw:
                    return []    # the newest backup already holds exactly this
            except OSError:
                pass
        target = "%s/%s.%s%s" % (BACKUP_DIR, name, now.strftime(STAMP), tail)
        scratch = "%s.%s%s" % (target, uuid.uuid4().hex[:8], SCRATCH)
        if written is not None:
            written.append(scratch)    # before the write: a write that fails halfway leaves a file
        self.disk.write(self._relative(scratch), raw)
        return [{"op": "swap", "from": scratch, "to": target}]

    def _prune_backups(self, name: str) -> None:
        """Keep the newest few backups and one a day for DAILY_BACKUP_DAYS; remove the rest."""
        now = self._now()
        keep, days = set(), set()
        for index, (entry, when) in enumerate(self.plain_backups(name)):
            age = (now.date() - when.date()).days
            if index < RECENT_BACKUPS or (age < DAILY_BACKUP_DAYS and when.date() not in days):
                keep.add(entry)
            days.add(when.date())
        for entry, when in self.backups(name):
            old_undo = entry.endswith(UNDO_TAIL) and (now - when).days >= DAILY_BACKUP_DAYS
            if (not entry.endswith(UNDO_TAIL) and entry not in keep) or old_undo:
                self._quietly(self.disk.remove, self.path(BACKUP_DIR, entry))

    def change(self, user: str = "", setup: bool = False) -> "Change":
        """A change to the library's files, applied whole by its `commit()` or not at all."""
        return Change(self, user, setup)

    def put_whole(self, target: str, written: str = "", data=None, user: str = "") -> None:
        """One file as its own change: `written`, a finished file, or `data`; OSError when refused."""
        try:
            relative = self.relative(target)
            change = Change(self, user)
            if data is None:
                change.take(relative, written)
            else:
                change.put_file(relative, data)
            change.commit()
        except Refused as exc:
            raise OSError(str(exc)) from exc

    def restore(self, name: str, backup: str, user: str = "") -> None:
        """One backup, in this Amaze's format, as its database; the current file an undo copy."""
        kind = DATABASES.get(name)
        if kind is None or not any(backup == entry for entry, _when in self.backups(name)):
            raise Refused("%s is no backup of %s" % (backup, name))
        data = self.disk.read(self.path(BACKUP_DIR, backup))
        document = _parse(data, kind)[0]
        if document is None:
            raise Refused("that backup cannot be read")
        if stored.format_of(document) > branding.LIBRARY_FORMAT:
            raise Refused(messages.SAVED_BY_NEWER)
        if _before_2_0(name, document):
            raise Refused(messages.LIBRARY_BEFORE_2_0)
        if _is_older(document, name):
            data = encode(stored.brought(stored.DATABASE, document, self.dir, name))
        change = Change(self, user, setup=name == MASTER)    # its users list: needed to pick a user
        change._forced[name] = data
        change.commit()

    def restored_over(self, name: str, save_id: str) -> bool:
        """Whether a restore replaced a file holding this save: its undo copy records the id."""
        kind = DATABASES[name]
        for entry, _when in self.backups(name):
            if not entry.endswith(UNDO_TAIL):
                continue
            try:
                document, _why = _parse(self.disk.read(self.path(BACKUP_DIR, entry)), kind)
            except OSError:
                continue
            if any(save_id in one["saves"] for one in saves_in(document or {}).values()):
                return True
        return False

    def trash_held(self) -> dict:
        """{path, files, bytes, days}: each day is (day, the day it is removed, files, bytes)."""
        root = self.path(TRASH_DIR)
        found = {"path": root, "files": 0, "bytes": 0, "days": []}
        for day in self.disk.names(root):
            count = total = 0
            for here, _dirs, names in os.walk(os.path.join(root, day)):
                for name in names:
                    try:
                        total += os.path.getsize(os.path.join(here, name))
                        count += 1
                    except OSError:
                        pass
            try:
                goes = (datetime.date.fromisoformat(day)
                        + datetime.timedelta(days=TRASH_DAYS + 1)).isoformat()
            except ValueError:
                goes = ""
            found["days"].append((day, goes, count, total))
            found["files"] += count
            found["bytes"] += total
        return found

    def in_trash(self, relative: str) -> str:
        """The newest trashed copy of the file at `relative`, inside the library; "" for none."""
        clean = library_files.join(library_files.split(str(relative)))
        for day in sorted(self.disk.names(self.path(TRASH_DIR)), reverse=True):
            found = "%s/%s/%s" % (TRASH_DIR, day, clean)
            if self.disk.exists(self._relative(found)):
                return found
        return ""

    def asset_in_trash(self, section_folder: str, owner: str) -> str:
        """The newest trashed folder of asset `owner`, inside the library; "" for none."""
        found = []
        for day in self.disk.names(self.path(TRASH_DIR)):
            base = "%s/%s/%s" % (TRASH_DIR, day, section_folder)
            for name in self.disk.names(self._relative(base)):
                folder = self._relative("%s/%s" % (base, name))
                if library_files.trashed_id(name) == owner and os.path.isdir(folder):
                    found.append((library_files.holds_asset(folder, owner), day, len(name), name))
        if not found:
            return ""
        _whole, day, _length, name = max(found)    # the longest name has the highest number added
        return "%s/%s/%s/%s" % (TRASH_DIR, day, section_folder, name)

    def expire_trash(self) -> int:
        """Remove the trash's day folders older than TRASH_DAYS; how many were removed."""
        cutoff = (self._now() - datetime.timedelta(days=TRASH_DAYS)).strftime("%Y-%m-%d")
        gone = 0
        for day in self.disk.names(self.path(TRASH_DIR)):
            if len(day) == 10 and day < cutoff:
                gone += self._quietly(self.disk.remove_folder, self.path(TRASH_DIR, day))
        return gone


class Change:
    """Files to write, remove and trash as ONE unit: all of it is applied, or none of it is."""

    def __init__(self, guard: Guard, user: str, setup: bool = False) -> None:
        self.guard = guard
        self.user = str(user or "")
        self.setup = setup    # a new library's first database, or its users list restored: no user yet
        self._documents = {}    # name -> (ticket, bytes)
        self._forced = {}    # name -> bytes, written whatever is there: a restore, a rebuild
        self._replacing = set()    # forced names whose old bytes are a plain backup, not an undo copy
        self._kept = set()    # names backed up however recent their newest backup
        self._files = {}    # relative path -> bytes
        self._read_as = {}    # relative path -> the bytes it was read as, None for no file
        self._taken = {}    # relative path -> a file already written whole, moved into place
        self._removals = []
        self._trashed = []
        self._moved = []    # (relative, to): files or folders renamed after this change's writes
        self.journaled = False    # its journal is written: its files are the library's to keep
        self.waiting = ""    # after `commit`: why the recorded change is not yet all in place

    def put(self, ticket: Ticket, document: dict) -> None:
        """A database's new content; it needs the ticket of the read this content is based on."""
        if not isinstance(ticket, Ticket) or ticket.name not in DATABASES:
            raise Refused("a database is written with the ticket of its read")
        self._documents[ticket.name] = (ticket, encode(document))

    def keep_old(self, name: str) -> None:
        """Back up a database's old bytes in this change, however recent its newest backup is."""
        self._kept.add(name)

    def replace(self, name: str, document: dict) -> None:
        """Check Library's write: a database whatever is there, its old bytes backed up."""
        if name not in DATABASES:
            raise Refused("%s is no database of a library" % name)
        self._forced[name] = encode(document)
        self._replacing.add(name)

    def put_file(self, relative: str, data: bytes, was=UNCHECKED) -> None:
        """Any other file, written whole; `was`: the bytes `data` was made from, None: no file."""
        if library_files.is_database(relative):
            raise Refused("a database is written with `put`")
        self._files[str(relative)] = bytes(data)
        self._read_as.pop(str(relative), None)    # the last put of a path is the one written
        if was is not UNCHECKED:
            self._read_as[str(relative)] = was

    def take(self, relative: str, written: str) -> None:
        """A file already written whole at `written` (Houdini's own save) put at `relative`."""
        if library_files.is_database(relative):
            raise Refused("a database is written with `put`")
        self._taken[str(relative)] = str(written)

    def remove(self, relative: str) -> None:
        self._removals.append(str(relative))

    def trash(self, relative: str) -> None:
        """Move a file into today's folder of the library's trash."""
        self._trashed.append(str(relative))

    def move(self, relative: str, to: str) -> None:
        """Rename a file or a folder inside the library, after every write of this change."""
        self._moved.append((str(relative), str(to)))

    def bring_back(self, trashed: str, to: str) -> None:
        """Move every file of a trashed folder into folder `to`; one already there is kept."""
        for here, _folders, names in os.walk(self.guard._relative(trashed)):
            for name in names:
                relative = self.guard.relative(os.path.join(here, name))
                self.move(relative, to + relative[len(trashed):])

    def commit(self, tell=None) -> dict:
        """Apply it, `tell` told as it goes; {name: Ticket} per database. `Moved`: read and redo."""
        guard, disk = self.guard, self.guard.disk
        if not (self.user or self.setup):    # one gate for every write: no user, no change at all
            raise Refused("no user is selected for this library, so nothing was written")
        away = guard.unreachable()
        if away:    # writing would make a new library folder where the old one was
            raise FileNotFoundError(errno.ENOENT, away, os.path.join(guard.dir, ""))
        with guard._lock, hostos.file_lock(guard.path(JOURNAL)) as locked:
            if not locked:    # another session here is mid-change: nothing is written at the same time
                raise OSError(messages.LIBRARY_BUSY_HERE)
            guard._finish_journal()
            if disk.exists(guard.path(JOURNAL)):
                raise OSError("a change recorded in the library is still waiting to be applied")
            master = self._unless_refused()
            steps, tickets, written = [], {}, []
            try:
                self._files_as_read()
                self._taken_as_written()
                writes = self._changed_databases(master)
                for name, (old, data) in writes.items():
                    if old and name in self._replacing and _parse(old, DATABASES[name])[0] is None:
                        old = None    # a replaced file that could not be parsed is not backed up
                    if old:
                        undo = name in self._forced and name not in self._replacing
                        tail = UNDO_TAIL if undo else BACKUP_TAIL
                        spaced = name not in self._forced and name not in self._kept
                        steps += guard._backup_steps(name, old, tail, spaced, written)
                    tickets[name] = Ticket(name, data)
                steps += [{"op": "move", "from": relative, "to": self._trash_target(relative)}
                          for relative in self._trashed]    # first: so a file written to the same path is kept
                told = _reporter(tell, len(steps) + 2 * (len(writes) + len(self._files)) + len(
                    self._taken) + len(self._removals) + len(self._moved)) if tell else None
                for relative, data in list(writes.items()) + list(self._files.items()):
                    payload = data[1] if isinstance(data, tuple) else data
                    scratch = "%s.%s%s" % (relative, uuid.uuid4().hex[:8], SCRATCH)
                    written.append(scratch)
                    if told:    # each of these files is told twice: here, and as it is put in place
                        told(relative)
                    disk.write(guard._relative(scratch), payload)
                    steps.append({"op": "swap", "from": scratch, "to": relative})
                for relative, source in self._taken.items():
                    inside = guard.inside(source)
                    if not inside:    # written outside the library: copied in, then swapped
                        inside = "%s.%s%s" % (relative, uuid.uuid4().hex[:8], SCRATCH)
                        written.append(inside)
                        disk.write(guard._relative(inside), disk.read(source))
                    else:
                        disk.flush(guard._relative(inside))    # before the journal, which counts on it whole
                    steps.append({"op": "swap", "from": inside, "to": relative})
                steps += [{"op": "remove", "to": relative} for relative in self._removals]
                steps += [{"op": "move", "from": relative, "to": to} for relative, to in self._moved]
                written = [step["from"] for step in steps if step["op"] == "swap"]
                if len(steps) == 1:
                    guard._apply(steps, told)    # one rename is atomic by itself
                elif steps:
                    journal, scratch = guard.path(JOURNAL), "%s.%s%s" % (
                        JOURNAL, uuid.uuid4().hex[:8], SCRATCH)
                    written.append(scratch)    # before the write, like every other scratch
                    disk.write(guard._relative(scratch),
                               json.dumps({"steps": steps}).encode("utf-8"))
                    disk.swap(guard._relative(scratch), journal)
                    written = []    # the journal names the scratch files: its recovery swaps them
                    self.journaled = True
                    try:
                        guard._apply(steps, told)
                        guard._drop_journal()
                    except OSError as exc:    # the journal is written, so the change stands: the next read finishes it
                        debug.event("guard", "a change waits on a file", error=str(exc))
                        self.waiting = str(exc)
            except OSError:
                for scratch in written:
                    if disk.exists(guard._relative(scratch)):
                        guard._quietly(disk.remove, guard._relative(scratch))
                raise
            for name in tickets:
                guard._prune_backups(name)
            return tickets

    def _unless_refused(self) -> dict:
        """{MASTER: its bytes now}, none while in use; Refused in a library this Amaze does not write."""
        guard = self.guard
        try:
            read = {MASTER: guard.bytes_of(MASTER)}
            master = _parse(read[MASTER] or b"", DATABASES[MASTER])[0]
            newer = guard.stamped_newer(master)
        except OSError:    # in use: a change of MASTER itself fails on it below
            read, master, newer = {}, None, guard.newer
        if not newer:
            if guard.before_2_0(master):
                raise Refused(messages.LIBRARY_BEFORE_2_0)
            return read
        debug.event("guard", "change refused - a newer Amaze updated the library", dir=guard.dir)
        for listener in list(_when_newer):
            try:
                listener(guard.dir)
            except Exception as exc:                         # noqa: BLE001 - refused all the same
                debug.event("guard", "a listener failed after a refusal", error=str(exc))
        raise Newer(messages.LIBRARY_SAVED_BY_NEWER)

    def _files_as_read(self) -> None:
        """Moved, before any write, when a file holds other bytes than `put_file` was told."""
        disk = self.guard.disk
        for relative, was in self._read_as.items():
            path = self.guard._relative(relative)
            if (disk.read(path) if disk.exists(path) else None) != was:
                raise Moved("%s changed since it was read" % relative)

    def _taken_as_written(self) -> None:
        """Moved, before any write, when a taken file is no longer where it was written."""
        for relative, source in self._taken.items():
            if not self.guard.disk.exists(source):    # its folder renamed meanwhile: `_apply` would skip it
                raise Moved("the file written for %s is no longer where it was written" % relative)

    def _changed_databases(self, read: dict) -> dict:
        """{name: (old bytes or None, new bytes)} of each that really changes; `read`: bytes at hand."""
        guard = self.guard
        writes, listed = {}, []
        for name, (ticket, data) in self._documents.items():
            current = read[name] if name in read else guard.bytes_of(name)
            if current != ticket.raw:
                raise Moved("%s changed since it was read" % name)
            if data != current:
                writes[name] = (current, data)
                if current is None and name != MASTER:
                    listed.append(name)
        for name, data in self._forced.items():
            writes[name] = (read[name] if name in read else guard.bytes_of(name), data)
            listed += [name] if name != MASTER else [    # a new manifest forgets no database
                other for other in DATABASES if other != MASTER and guard.known(other)]
        if listed:
            self._list_in_manifest(listed, writes)
        if MASTER in writes and writes[MASTER][0] is None and MASTER not in self._forced:    # a new library
            document = json.loads(writes[MASTER][1].decode("utf-8"))
            writes[MASTER] = (None, encode(guard.with_formats(document, self.user)))
        return writes

    def _list_in_manifest(self, listed: list, writes: dict) -> None:
        """Name each database of `listed` in the DataBase.json manifest, in this same change."""
        guard = self.guard
        if MASTER in writes:
            old, data = writes[MASTER]
            document = json.loads(data.decode("utf-8"))
        else:
            reading = guard.read(MASTER)
            if not reading.writable:
                raise Refused("the library's %s is %s, so no database can be added to it"
                              % (MASTER, reading.verdict))
            old, document = reading.ticket.raw, dict(reading.document)
        manifest = dict(document.get(MANIFEST) or {})
        fresh = [name for name in listed if name not in manifest]
        if not fresh:
            return
        for name in fresh:
            manifest[name] = {"created": guard._now().strftime(STAMP), "by": self.user}
        writes[MASTER] = (old, encode(dict(document, **{MANIFEST: manifest})))

    def _trash_target(self, relative: str) -> str:
        """Where a trashed file is moved: today's folder, its path kept, a number added if taken."""
        guard = self.guard
        day = guard._now().strftime("%Y-%m-%d")
        clean = library_files.join(library_files.split(relative))
        target, bump = "%s/%s/%s" % (TRASH_DIR, day, clean), 1
        while guard.disk.exists(guard._relative(target)):
            bump += 1
            stem, ext = os.path.splitext(clean)
            target = "%s/%s/%s %d%s" % (TRASH_DIR, day, stem, bump, ext)
        return target


def put_rendered(target: str, write, user: str = "") -> bool:
    """A new picture put whole at `target` in its library; `write(scratch)` makes it."""
    scratch = ""
    try:
        now = library_files.where_now(target)    # its asset renamed meanwhile: there; deleted: nowhere
        if not now:
            raise FileNotFoundError(errno.ENOENT, "its asset has no folder", target)
        target = now
        scratch = hostos.render_scratch(target)
        if write(scratch) is False or not os.path.isfile(scratch) or not os.path.getsize(scratch):
            return False
        Guard(library_files.library_of_file(target)).put_whole(target, written=scratch, user=user)
        return True
    except OSError as exc:
        debug.event("guard", "a new picture was not put in place", target=target, error=str(exc))
        return False
    finally:
        hostos.discard_scratch(scratch)
