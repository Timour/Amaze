"""Move and copy files between folders; only a copy told to replaces a file. ▸r/cross-volume-move"""

import collections
import contextlib
import errno
import os
import shutil
import stat
import threading
import types

from PySide6 import QtCore

from amaze import messages
from amaze.conversion import Stopped    # one stop signal: Convert Image's conversions run in this loop
from amaze.core import captures, debug, locations, workers
from amaze.helpers import hostos

Result = collections.namedtuple("Result", "moved skipped failed")    # pairs, pairs, (source, why)
PART = ".amaze-part"    # suffix of a cross-drive copy until it is complete and renamed to its name
CHUNK = 4 << 20    # bytes per read: one stop check and one progress tick between reads
move_hooks = {}    # name -> fn(preferences, pairs), set by higher-level modules
_session = ""    # the session name `start_session` was given


def leave_scene(paths, scene: str = "") -> tuple:
    """(going, kept): the `paths` that may move; the open `scene` and a folder it is in may not."""
    kept = [path for path in paths if path and scene and holds(path, scene)]
    return [path for path in paths if path and path not in kept], kept


def holds(path: str, other: str) -> bool:
    """Whether `other` is `path`, or in the folder `path`, however either is spelled."""
    if same_file(path, other):
        return True
    at, above = other, os.path.dirname(os.path.normpath(other))
    while os.path.isdir(path) and above != at:
        if same_file(path, above):
            return True
        at, above = above, os.path.dirname(above)
    return False


def targets(paths, folder: str, scene: str = "") -> tuple:
    """(pairs, kept): (source, destination) per path not in `folder`; `kept`, as `leave_scene`'s."""
    going, kept = leave_scene(paths, scene)
    return [(path, os.path.join(folder, os.path.basename(path))) for path in going
            if not same_file(os.path.dirname(path), folder) and not holds(path, folder)], kept


def back(pairs, scene: str = "") -> tuple:
    """(pairs, kept): each known move of `pairs` reversed; `kept`, the open `scene`'s own move."""
    going, held = leave_scene([dest for _source, dest in pairs], scene)
    return ([(dest, source) for source, dest in pairs if dest in going],
            [pair for pair in pairs if pair[1] in held])


def to_trash(paths: list) -> dict:
    """Each of `paths` sent to the system's trash: its place there ("" when not told) or an OSError."""
    if hostos.is_macos():    # macOS refuses Qt's call for a file iCloud Drive holds ▸r/qfile-move-to-trash
        return {path: _finder_worded(place) for path, place in hostos.finder_trash(paths).items()}
    return {path: _qt_trash(path) for path in paths}


def _qt_trash(path: str):
    """`path` sent to the system's trash by Qt: its place there, or the OSError that kept it."""
    held = QtCore.QFile(path)
    if not held.moveToTrash():    # also where Linux cannot make a .Trash folder on the file's drive
        return OSError(errno.EIO, held.errorString())
    return held.fileName()


def _finder_worded(place):
    """The Finder's answer, with the refusal to let Houdini control it worded for the artist."""
    if isinstance(place, OSError) and place.errno == hostos.FINDER_NOT_ALLOWED:
        return OSError(errno.EPERM, messages.TRASH_NOT_ALLOWED)
    return place


def same_drive(path: str, folder: str) -> bool:
    """Whether a rename can move `path` into `folder`. ▸r/cross-volume-move"""
    try:
        return os.stat(path).st_dev == os.stat(folder).st_dev
    except OSError:
        return False


def _patiently(call, *args):
    """`call(*args)`, retried while Windows says the file is in use, then a last try that raises."""
    return hostos.while_held(call, *args, retry=hostos.is_windows())


def place(source: str, dest: str) -> bool:
    """Move a file or folder within one drive; False, and nothing changed, when `dest` exists."""
    try:
        return _patiently(hostos.rename_exclusive, source, dest)    # one call ▸r/no-replace-rename
    except hostos.NoExclusiveRename:
        pass
    if _is_folder(source):    # a folder takes no hard link
        return _claimed(source, dest)
    try:
        os.link(source, dest)    # a hard link also fails when `dest` exists
    except FileExistsError:
        return False
    except OSError:    # neither is supported: exFAT, FAT32, a network share on a Mac ▸r/no-replace-rename
        return _claimed(source, dest)
    try:
        os.unlink(source)
    except OSError:
        os.unlink(dest)    # remove the link: the file is left only at its source
        raise
    return True


def _claimed(source: str, dest: str) -> bool:
    """Make an empty file or folder at `dest`, then rename over it; False when `dest` exists."""
    folder = _is_folder(source)
    if folder and same_file(source, dest):    # `wood` to `Wood`, one folder where case makes no difference
        os.rename(source, dest)
        return True
    try:
        mine = _claim(dest, folder)
    except FileExistsError:
        return False
    try:
        os.rename(source, dest)    # replaces only the empty one made above
    except OSError as exc:
        _unclaim(dest, mine)
        if isinstance(exc, FileExistsError):    # a share removed the empty file and another file got the name
            return False
        raise
    return True


def _is_folder(path: str) -> bool:
    """A folder itself, not a link to one, which moves as a file does."""
    return os.path.isdir(path) and not os.path.islink(path)


def _claim(dest: str, folder: bool):
    """The stat of an empty file or folder made at `dest`; FileExistsError when the name is taken."""
    if folder:
        os.mkdir(dest)
        return os.lstat(dest)
    claim = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        return os.fstat(claim)
    finally:
        os.close(claim)


def _unclaim(dest: str, mine) -> None:
    """Remove what `_claim` made, but only while it is still that one, and empty."""
    with contextlib.suppress(OSError):
        now = os.lstat(dest)
        if (now.st_dev, now.st_ino) != (mine.st_dev, mine.st_ino):
            return
        if stat.S_ISDIR(now.st_mode):
            os.rmdir(dest)    # fails on a folder that holds something
        elif not now.st_size:
            hostos.discard_scratch(dest)


def parts_record() -> str:
    """This computer's record of the part files being written: {path: its Houdini's session name}."""
    return os.path.join(hostos.log_root(), "part-files.json")


def _change_record(change) -> None:
    """Read the record of part files, `change` it and write it in one step; never raises OSError."""
    path = parts_record()
    try:
        with hostos.file_lock(path) as held:    # another Houdini writes the same record
            before = hostos.peer_read(path)
            if not held or before.verdict == hostos.PEER_IN_USE:
                raise OSError(errno.EBUSY, "the record is in use")
            parts = dict(before.document or {})
            change(parts)
            if parts != before.document:
                hostos.write_json_atomic(path, parts)
    except OSError as exc:    # the copy goes on: only a crash during it would leave its part file
        debug.event("move", "the record of part files was not written", error=str(exc))


def _record_part(part: str) -> None:
    """Record `part` before it is made; without a session name no start could tell it is unused."""
    if _session:
        _change_record(lambda parts: parts.update({part: _session}))


def _forget_parts(paths: list) -> None:
    """Take `paths` out of the record."""
    if paths:
        _change_record(lambda parts: [parts.pop(path, None) for path in paths])


def start_session(name: str, held_elsewhere) -> None:
    """Record this Houdini's copies as `name`'s; remove the part files of Houdinis that have ended."""
    global _session
    _session = name
    recorded = hostos.peer_read(parts_record()).document or {}    # read now: none is this Houdini's yet
    left = [path for path, owner in recorded.items() if not held_elsewhere(str(owner))]
    if left:    # on a thread: a network share that does not answer must not hold up the start
        workers.start(threading.Thread(target=_remove_parts, args=(left,), daemon=True))


def _remove_parts(left: list) -> None:
    """Delete each path of `left` named as a part file; one that cannot go now stays recorded."""
    done = []
    for path in left:
        if hostos.volume_unreachable(path):
            continue
        if _is_part(path) and not _discard_part(path):
            continue
        done.append(path)
    _forget_parts(done)


def _discard_part(path: str) -> bool:
    """Delete a part file, or the part folder of a folder's copy; whether it is gone. Never raises."""
    if _is_folder(path):
        with contextlib.suppress(OSError):
            hostos.remove_folder(path)
    else:
        hostos.discard_scratch(path)
    return not os.path.lexists(path)


def _is_part(path: str) -> bool:
    """Whether `path` has the name `write_copy` gives a part file: hidden, and ending in PART."""
    return os.path.isabs(path) and os.path.basename(path).startswith(".") and path.endswith(PART)


@contextlib.contextmanager
def _part_for(dest: str):
    """A new hidden name beside `dest`, on record while it is written; what is left of it is deleted."""
    part = hostos.unique_scratch(    # a new name per copy: a part left by an interrupted copy is no conflict
        os.path.join(os.path.dirname(dest), "." + os.path.basename(dest)), PART, create=False)
    _record_part(part)
    try:
        yield part
    finally:
        if _discard_part(part):    # one that could not be deleted stays recorded for the next start
            _forget_parts([part])


def write_copy(source: str, dest: str, tick=None, stopped=lambda: False, replace=False,
               check=lambda: None) -> bool:
    """Copy `source` to a part file, `check()`, rename it `dest`; False if that exists unreplaced."""
    if os.path.lexists(dest) and not replace:
        return False
    with _part_for(dest) as part:
        with open(source, "rb") as reader, open(part, "xb") as writer:
            while True:
                if stopped():
                    raise Stopped()
                block = reader.read(CHUNK)
                if not block:
                    break
                writer.write(block)
                if tick is not None:
                    tick(len(block))
            writer.flush()
            os.fsync(writer.fileno())
        check()
        if not _put(part, dest, replace):
            return False
    try:
        shutil.copystat(source, dest)    # last: a flag that locks the file would stop its own rename
    except OSError as exc:    # the content is complete; missing dates and flags do not stop the move
        debug.event("move", "dates not copied", file=source, error=str(exc))
    return True


def _put(part: str, dest: str, replace: bool) -> bool:
    """A whole part file renamed to `dest`; False, the part kept, if `dest` exists unreplaced."""
    if replace:
        _patiently(os.replace, part, dest)
        return True
    return place(part, dest)


def write_made(source: str, dest: str, write, stopped=lambda: False, replace=False) -> bool:
    """`write(source, part, stopped)` makes a part file named `dest` after; False if `dest` exists."""
    if os.path.lexists(dest) and not replace:
        return False
    part = hostos.render_scratch(    # hidden, its ending last: the writer picks the format by it
        os.path.join(os.path.dirname(dest), "." + os.path.basename(dest)), PART.lstrip("."))
    try:
        write(source, part, stopped)
        return _put(part, dest, replace)
    finally:
        hostos.discard_scratch(part)    # gone once renamed; a failed or stopped write leaves none


def copy_across(source: str, dest: str, tick=None, stopped=lambda: False) -> bool:
    """Copy a file, or a folder whole, to `dest`, then delete `source`; False if `dest` exists."""
    if os.path.lexists(dest):
        return False
    folder = _is_folder(source)
    files = [os.path.join(source, name) for name in files_in(source, stopped)] if folder else [source]
    for path in files:    # open elsewhere on Windows: the copy would leave two files
        _patiently(hostos.check_deletable, path)
    before = {path: hostos.disk_state(path) for path in files}    # read before the first byte is copied

    def check(*paths) -> None:
        """OSError for the first of `paths` saved since: the copy lacks that save."""
        for path in paths:
            if hostos.disk_state(path) != before[path]:
                raise OSError(errno.EBUSY, _named(path, messages.COPY_CHANGED) if folder
                              else messages.COPY_CHANGED)
    copied = (_copy_whole if folder else write_copy)(source, dest, tick, stopped, check=lambda: check(*files))
    if not copied:
        return False
    try:
        for path in files:
            check(path)    # again: deleting a folder's files takes a while
            hostos.remove_file(path)    # a read-only source is removed too, as on POSIX
        for root, _folders, _files in os.walk(source, topdown=False) if folder else ():
            os.rmdir(root)    # fails on a folder with a file written since: that one stays
    except OSError as exc:
        raise OSError(exc.errno, messages.MOVE_KEPT_BOTH % (exc.strerror or exc)) from exc
    return True


def _named(path: str, why: str) -> str:
    """The reason `why` a folder stays, after the name of the file in it that is the cause."""
    return "%s: %s" % (os.path.basename(path), why)


def _copy_whole(source: str, dest: str, tick, stopped, check) -> bool:
    """`copy` a folder to a part folder, `check()`, name it `dest`; one file not copied stops it."""
    with _part_for(dest) as part:
        done = copy([(source, part)], tick, stopped)
        if stopped():
            raise Stopped()
        failed = done.failed + [(path, messages.COPY_SAME_NAME) for path, _dest in done.skipped]
        if failed:
            raise OSError(errno.EIO, _named(*failed[0]))
        check()
        return place(part, dest)


def _move_one(source: str, dest: str, tick, stopped) -> bool:
    """Renamed within one drive, copied and deleted across two; False when `dest` exists."""
    if not same_drive(source, os.path.dirname(dest)):
        return copy_across(source, dest, tick, stopped)
    try:
        return place(source, dest)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    return copy_across(source, dest, tick, stopped)    # one st_dev, two mounts ▸r/cross-volume-move


def move(pairs, tick=None, stopped=lambda: False, moved=None) -> Result:
    """Move each pair in turn; `moved`, a list given, gets each pair the moment it has moved."""
    return _each(pairs, _move_one, tick, stopped, moved)


def restore(pairs, tick=None, stopped=lambda: False, moved=None) -> Result:
    """Each pair's file from its place in the system's trash back to where it was: `back`'s pairs."""
    def one(held, dest, tick, stopped):
        done = _move_one(held, dest, tick, stopped)
        if done:
            hostos.forget_trashed(held, dest)    # ▸r/qfile-move-to-trash
        return done
    return _each(pairs, one, tick, stopped, moved)


def copy(pairs, tick=None, stopped=lambda: False, replace=False, sized=None) -> Result:
    """Copy each pair in turn, a folder whole; `sized(bytes)` is called before the first byte."""
    files, skipped, failed = unfold(pairs, stopped)
    if sized is not None:
        sized(sum(_size(source) for source, _dest in files))

    def one(source, dest, tick, stopped):
        if same_file(source, dest):    # onto itself, `replace` or not
            return False
        return write_copy(source, dest, tick, stopped, replace)
    done = _each(files, _sparing(files, one), tick, stopped)
    return Result(done.moved, skipped + done.skipped, failed + done.failed)


def make(pairs, write, tick=None, stopped=lambda: False, replace=False, sized=None) -> Result:
    """Each pair's destination made from its source by `write_made`; one tick a pair."""
    def one(source, dest):
        return write_made(source, dest, write, stopped, replace)
    return _each_counted(pairs, _sparing(pairs, one), tick, stopped, sized)


def _sparing(pairs, one):
    """`one(source, dest, ...)`, but False for a `dest` the job wrote or reads for another pair."""
    kept = {hostos.comparable_path(source) for source, _dest in pairs}    # `replace` or not

    def spared(source, dest, *rest):
        name = hostos.comparable_path(dest)
        if name in kept and name != hostos.comparable_path(source):
            return False
        done = one(source, dest, *rest)
        if done:
            kept.add(name)
        return done
    return spared


def trash(pairs, tick=None, sized=None, moved=None) -> Result:
    """Each pair's file, `(file, "")`, to the system's trash in one call; moved, it gets its place."""
    places = to_trash([source for source, _dest in pairs])
    return _each_counted(pairs, lambda source, _dest: _reached(places[source]),
                         tick, lambda: False, sized, moved)    # all sent already: a stop would lose them


def _reached(place):
    """A trashed file's place, True when the system did not say it; raises the OSError that kept it."""
    if isinstance(place, OSError):
        raise place
    return place or True


def _each_counted(pairs, do, tick, stopped, sized, moved=None) -> Result:
    """`_each` counted in pairs, not bytes: `do(source, dest)` per pair, then one tick."""
    if sized is not None:
        sized(len(pairs))

    def one(source, dest, tick, stopped):
        done = do(source, dest)
        if tick is not None:
            tick(1)
        return done
    return _each(pairs, one, tick, stopped, moved)


def unfold(pairs, stopped=lambda: False) -> tuple:
    """(file pairs, skipped, failed): a pair per file in each folder, the folders made first."""
    files, skipped, failed = [], [], []
    for source, dest in pairs:
        if not os.path.isdir(source):
            files.append((source, dest))
        elif same_file(source, dest):
            skipped.append((source, dest))
        else:
            _walk(source, dest, files, failed, stopped)
    return files, skipped, failed


def _walk(source: str, dest: str, files: list, failed: list, stopped) -> None:
    """Read all of `source`, then make its folders at `dest`: a paste into itself copies once."""
    def unreadable(exc) -> None:
        failed.append((exc.filename or source, exc.strerror or str(exc)))
    read = []
    for root, folders, names in os.walk(source, onerror=unreadable):    # it walks into no link
        if stopped():
            return
        failed.extend((os.path.join(root, name), messages.COPY_LINKED_FOLDER) for name in folders
                      if os.path.islink(os.path.join(root, name)))
        read.append((root, os.path.normpath(os.path.join(dest, os.path.relpath(root, source))), names))
    blocked = []    # a folder that could not be made: nothing below it is placed
    for root, place, names in read:
        if any(place.startswith(gone + os.sep) for gone in blocked):
            continue
        try:
            os.makedirs(place, exist_ok=True)    # a folder of that name is merged into
        except OSError as exc:    # a file of that name is there
            failed.append((root, exc.strerror or str(exc)))
            blocked.append(place)
            continue
        files.extend((os.path.join(root, name), os.path.join(place, name)) for name in names)


def same_file(one: str, other: str) -> bool:
    """Whether both paths are one file or folder on disk; spelled alike when either is missing."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return (hostos.canonical_path_key(one).rstrip("/")
                == hostos.canonical_path_key(other).rstrip("/"))


def _each(pairs, one, tick, stopped, moved=None) -> Result:
    """`one(source, dest, tick, stopped)` per pair: done (or the path it reached), skipped, failed."""
    moved, skipped, failed = [] if moved is None else moved, [], []
    for source, dest in pairs:
        if stopped():
            break
        try:
            reached = one(source, dest, tick, stopped)
        except Stopped:
            break
        except OSError as exc:
            failed.append((source, exc.strerror or str(exc)))
            continue
        if reached:
            moved.append((source, reached if isinstance(reached, str) else dest))
        else:
            skipped.append((source, dest))
    return Result(moved, skipped, failed)


def rekey_moved_files(preferences, pairs, inside=None) -> None:
    """What Amaze stores for each moved file, and all `inside` a moved folder, follows it."""
    files = dict(pairs)
    for old, new in pairs:
        files.update((os.path.join(old, name), os.path.join(new, name))
                     for name in (inside or {}).get(old, ()))
    before = {old: captures.file_key(preferences, old) for old in files}
    locations.files_moved(preferences, dict(pairs))    # a location in a moved folder moves too
    after = {before[old]: captures.file_key(preferences, new) for old, new in files.items()}
    keys = {old: new for old, new in after.items() if old and new and old != new}
    try:
        captures.move_file_captures(preferences, keys)
    except OSError as exc:
        debug.event("move", "the captures did not follow their files",
                    files=len(keys), error=str(exc))
    for name, hook in list(move_hooks.items()):
        try:
            hook(preferences, pairs)
        except Exception as exc:                          # noqa: BLE001 - one failing hook does not stop the rest
            debug.event("move", "a move hook failed", hook=name, error=str(exc))


def _size(path: str) -> int:
    """The bytes a copy of `path` reads, a folder's files together."""
    if _is_folder(path):
        return sum(_size(os.path.join(path, name)) for name in files_in(path))
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def files_in(folder: str, stopped=lambda: False) -> list:
    """Every file in `folder` and the folders in it, relative to it."""
    found = []
    for root, _folders, names in os.walk(folder):
        if stopped():
            break
        found.extend(os.path.relpath(os.path.join(root, name), folder) for name in names)
    return found


class _MoveWorker(QtCore.QThread):
    """Moves or copies one batch off the GUI thread; stopped, it leaves no file half written."""

    ticked = QtCore.Signal(object, object)    # (bytes copied, bytes to copy)
    move_finished = QtCore.Signal(object)    # the Result

    def __init__(self, pairs, copying=False, replace=False, write=None, trashing=False,
                 restoring=False, listing=False) -> None:
        super().__init__()
        self.pairs = list(pairs)
        self.copying, self.replace, self.write, self.trashing = copying, replace, write, trashing
        self.restoring, self.listing = restoring, listing    # `listing`: fill `inside` first
        self._canceled = False
        self.result = None    # the Result once run ends
        self.moved = []    # each pair as it moves: a quit re-keys from it, also when run never ends
        self.inside = {}    # a folder to move -> its files, listed before it moves for the same reason

    def cancel(self) -> None:
        self._canceled = True

    def _stopped(self) -> bool:
        return self._canceled or self.isInterruptionRequested()

    def run(self) -> None:
        total, done = [0], [0]

        def sized(count) -> None:
            total[0] = count

        def tick(count) -> None:
            done[0] += count
            self.ticked.emit(done[0], total[0])

        try:
            if self.write is not None:
                result = make(self.pairs, self.write, tick, self._stopped, self.replace, sized)
            elif self.copying:
                result = copy(self.pairs, tick, self._stopped, self.replace, sized)
            elif self.trashing:
                result = trash(self.pairs, tick, sized, self.moved)
            else:
                sized(sum(_size(source) for source, dest in self.pairs
                          if not same_drive(source, os.path.dirname(dest))))
                if self.listing:
                    self.inside = {source: files_in(source, self._stopped)
                                   for source, _dest in self.pairs if _is_folder(source)}
                result = (restore if self.restoring else move)(self.pairs, tick, self._stopped, self.moved)
        except Exception as exc:                          # noqa: BLE001 - logged; `move_finished` is still emitted
            debug.event("move", "move failed", error=str(exc))
            result = Result([], [], [(source, str(exc)) for source, _dest in self.pairs])
        self.result = result
        self.move_finished.emit(result)


class _MoveEngine(QtCore.QObject):
    """The process's one running move, stopped on quit. ▸r/model-contracts"""

    def __init__(self) -> None:
        super().__init__()
        self._worker = None    # a running QThread must keep a reference until it ends ▸r/model-contracts
        self._job = None    # (the library and user it began in, ticked, on_finished, keys_stay)

    def busy(self) -> bool:
        return self._worker is not None

    def start(self, pairs, preferences, ticked, on_finished, copying=False, replace=False,
              write=None, trashing=False, restoring=False) -> bool:
        """Move, copy, trash, restore or, given `write`, make `pairs` on a worker; False if busy."""
        if self._worker is not None:
            return False
        worker = _MoveWorker(pairs, copying, replace, write, trashing, restoring,    # captures are found
                             not restoring and captures.any_stored(preferences))    # by file name alone
        worker.ticked.connect(self._ticked)    # BOUND slots, so each call runs on this object's thread
        worker.move_finished.connect(self._on_move_finished)
        worker.finished.connect(self._finished)
        began_in = types.SimpleNamespace(    # a switch then names another library and its user
            dir=preferences.dir, library_user=preferences.library_user)
        self._worker, self._job = worker, (began_in, ticked, on_finished,
                                           copying or write is not None or trashing or restoring)
        workers.start(worker)
        return True

    def _ticked(self, done, total) -> None:
        if self._job is not None:
            self._job[1](done, total)

    def _on_move_finished(self, _result) -> None:
        self._settle(report=True)

    def _settle(self, report: bool) -> None:
        """Re-key the ended move's files once, then call its `on_finished` when `report`."""
        worker, job = self._worker, self._job
        if worker is None or job is None or (report and worker.result is None):
            return    # still running, or already settled; a quit settles a running worker too
        self._job = None    # settled: a move_finished still in the queue finds nothing to do
        preferences, _ticked, on_finished, keys_stay = job
        if not keys_stay:    # copied, made, trashed or restored: what Amaze stores stays at the source's path
            rekey_moved_files(preferences, list(worker.moved), worker.inside)    # on the GUI thread
        if not report:
            return
        try:
            on_finished(worker.result)
        except RuntimeError:    # the calling panel was deleted; the files and their keys have moved
            pass

    def _finished(self) -> None:
        worker = self._worker
        if worker is not None and worker.isFinished():
            self._worker, self._job = None, None

    def shutdown(self) -> None:
        """Stop the move, THEN wait, then re-key what it moved; safe twice and with nothing running."""
        if self._worker is not None:
            workers.stop([self._worker], "move")    # one that will not stop is kept in `_unstoppable`
            self._settle(report=False)    # a quit never delivers the queued move_finished
        self._worker, self._job = None, None


mover = workers.install(_MoveEngine, QtCore.QCoreApplication.instance())
