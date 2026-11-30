"""Move and copy files between folders; only a copy told to replaces a file. ▸r/cross-volume-move"""

import collections
import errno
import os
import shutil
import time

from PySide6 import QtCore

from amaze import messages
from amaze.core import captures, debug, locations, workers
from amaze.helpers import hostos

Result = collections.namedtuple("Result", "moved skipped failed")    # pairs, pairs, (source, why)
PART = ".amaze-part"    # suffix of a cross-drive copy until it is complete and renamed to its name
CHUNK = 4 << 20    # bytes per read: one stop check and one progress tick between reads
HELD_WAITS = (0.05, 0.15, 0.35)    # seconds between tries at a file Windows says is in use
move_hooks = globals().get("move_hooks", {})    # name -> fn(preferences, pairs), set by higher-level modules


class Stopped(Exception):
    """Raised when the move is stopped: the file being copied stays at its source."""


def targets(paths, folder: str, scene: str = "") -> tuple:
    """(pairs, kept): (source, destination) per file not in `folder`; `kept`, the open `scene`."""
    kept = [path for path in paths if path and scene and same_file(path, scene)]
    return [(path, os.path.join(folder, os.path.basename(path))) for path in paths
            if path and path not in kept and not same_file(os.path.dirname(path), folder)], kept


def back(pairs) -> list:
    """What an undo moves: each file from where it went to where it was."""
    return [(dest, source) for source, dest in pairs]


def same_drive(path: str, folder: str) -> bool:
    """Whether a rename can move `path` into `folder`. ▸r/cross-volume-move"""
    try:
        return os.stat(path).st_dev == os.stat(folder).st_dev
    except OSError:
        return False


def _patiently(call, *args):
    """`call(*args)`, retried while Windows says the file is in use, then a last try that raises."""
    for wait in HELD_WAITS if hostos.is_windows() else ():
        try:
            return call(*args)
        except PermissionError:    # a thumbnail read or a sync scanner has it open for a moment
            time.sleep(wait)
    return call(*args)


def place(source: str, dest: str) -> bool:
    """Move a file within one drive; False, and nothing changed, when `dest` exists."""
    try:
        return _patiently(hostos.rename_exclusive, source, dest)    # one call ▸r/no-replace-rename
    except hostos.NoExclusiveRename:
        pass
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
    """Create an empty file at `dest` first, then rename over it; False when `dest` exists."""
    try:
        claim = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)    # fails if `dest` exists
    except FileExistsError:
        return False
    try:
        mine = os.fstat(claim)
    finally:
        os.close(claim)
    try:
        os.rename(source, dest)    # replaces only the empty file created above
    except OSError as exc:
        _unclaim(dest, mine)
        if isinstance(exc, FileExistsError):    # a share removed the empty file and another file got the name
            return False
        raise
    return True


def _unclaim(dest: str, mine) -> None:
    """Remove the empty file `_claimed` created, but only while it is still that same empty file."""
    try:
        now = os.lstat(dest)
    except OSError:
        return
    if (now.st_dev, now.st_ino, now.st_size) == (mine.st_dev, mine.st_ino, 0):
        _remove(dest)


def write_copy(source: str, dest: str, tick=None, stopped=lambda: False, replace=False) -> bool:
    """Copy `source` to a part file, rename it to `dest`; False if `dest` exists and not `replace`."""
    if os.path.lexists(dest) and not replace:
        return False
    part = hostos.unique_scratch(    # a new name per copy: a part file left by an interrupted copy is no conflict
        os.path.join(os.path.dirname(dest), "." + os.path.basename(dest)), PART, create=False)
    made = False
    try:
        with open(source, "rb") as reader, open(part, "xb") as writer:
            made = True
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
        try:
            shutil.copystat(source, part)
        except OSError as exc:    # the content is complete; missing dates and flags do not stop the move
            debug.event("move", "dates not copied", file=source, error=str(exc))
        if replace:
            _patiently(os.replace, part, dest)
        elif not place(part, dest):
            return False
        made = False
    finally:
        if made:
            _remove(part)
    return True


def copy_across(source: str, dest: str, tick=None, stopped=lambda: False) -> bool:
    """Copy `source` to `dest` with `write_copy`, then delete `source`; False if `dest` exists."""
    if os.path.lexists(dest):
        return False
    _patiently(hostos.check_deletable, source)    # open elsewhere on Windows: the copy would leave two files
    if not write_copy(source, dest, tick, stopped):
        return False
    try:
        hostos.remove_file(source)    # a read-only source is removed too, as on POSIX
    except OSError as exc:
        raise OSError(exc.errno, messages.MOVE_KEPT_BOTH % (exc.strerror or exc)) from exc
    return True


def _remove(path: str) -> None:
    try:
        hostos.remove_file(path)
    except OSError as exc:    # the hidden part file stays; the next copy to that name uses a new one
        debug.event("move", "a part could not be removed", file=path, error=str(exc))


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


def move(pairs, tick=None, stopped=lambda: False) -> Result:
    """Move each (source, destination) in turn: renamed within one drive, copied across two."""
    return _each(pairs, _move_one, tick, stopped)


def copy(pairs, tick=None, stopped=lambda: False, replace=False, sized=None) -> Result:
    """Copy each pair in turn, a folder whole; `sized(bytes)` is called before the first byte."""
    files, skipped, failed = unfold(pairs, stopped)
    if sized is not None:
        sized(sum(_size(source) for source, _dest in files))

    def one(source, dest, tick, stopped):
        if same_file(source, dest):    # onto itself, `replace` or not
            return False
        return write_copy(source, dest, tick, stopped, replace)
    done = _each(files, one, tick, stopped)
    return Result(done.moved, skipped + done.skipped, failed + done.failed)


def unfold(pairs, stopped=lambda: False) -> tuple:
    """(file pairs, skipped, failed): a pair per file in each folder, the folders made first."""
    files, skipped, failed = [], [], []
    for source, dest in pairs:
        if not os.path.isdir(source):
            files.append((source, dest))
        elif same_file(source, dest):
            skipped.append((source, dest))
        elif inside(dest, source):
            failed.append((source, messages.PASTE_INTO_ITSELF))
        else:
            _walk(source, dest, files, failed, stopped)
    return files, skipped, failed


def _walk(source: str, dest: str, files: list, failed: list, stopped) -> None:
    """Make every folder under `source` at `dest`, empty ones too, and add a pair per file."""
    def unreadable(exc) -> None:
        failed.append((exc.filename or source, exc.strerror or str(exc)))
    for root, folders, names in os.walk(source, onerror=unreadable):
        if stopped():
            return
        place = os.path.normpath(os.path.join(dest, os.path.relpath(root, source)))
        try:
            os.makedirs(place, exist_ok=True)    # a folder of that name is merged into
        except OSError as exc:    # a file of that name is there: nothing below it is placed
            failed.append((root, exc.strerror or str(exc)))
            folders[:] = []
            continue
        files.extend((os.path.join(root, name), os.path.join(place, name)) for name in names)


def inside(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or below it, links followed; never across two drives."""
    path, folder = (os.path.normcase(os.path.realpath(each)) for each in (path, folder))
    try:
        return os.path.commonpath((path, folder)) == folder
    except ValueError:    # two drives on Windows have no common path
        return False


def same_file(one: str, other: str) -> bool:
    """Whether both paths are one file or folder on disk; spelled alike when either is missing."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return (hostos.canonical_path_key(one).rstrip("/")
                == hostos.canonical_path_key(other).rstrip("/"))


def _each(pairs, one, tick, stopped) -> Result:
    """`one(source, dest, tick, stopped)` per pair: done, skipped for a name in use, or failed."""
    moved, skipped, failed = [], [], []
    for source, dest in pairs:
        if stopped():
            break
        try:
            was_moved = one(source, dest, tick, stopped)
        except Stopped:
            break
        except OSError as exc:
            failed.append((source, exc.strerror or str(exc)))
            continue
        (moved if was_moved else skipped).append((source, dest))
    return Result(moved, skipped, failed)


def rekey_moved_files(preferences, pairs) -> None:
    """Re-key what Amaze stores for each moved file: star, comment, icon, capture, thumbnails."""
    keys = {}
    for old, new in pairs:
        before = captures.file_key(preferences, old)
        after = captures.file_key(preferences, new)
        if before and after and before != after:
            keys[before] = after
    if keys:
        locations.files_moved(preferences, keys)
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
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


class _MoveWorker(QtCore.QThread):
    """Moves or copies one batch off the GUI thread; stopped, it leaves no file half written."""

    ticked = QtCore.Signal(object, object)    # (bytes copied, bytes to copy)
    move_finished = QtCore.Signal(object)    # the Result

    def __init__(self, pairs, copying=False, replace=False) -> None:
        super().__init__()
        self.pairs = list(pairs)
        self.copying, self.replace = copying, replace
        self._canceled = False
        self.result = None    # the Result once run ends: a quit re-keys from it, not from the signal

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
            if self.copying:
                result = copy(self.pairs, tick, self._stopped, self.replace, sized)
            else:
                sized(sum(_size(source) for source, dest in self.pairs
                          if not same_drive(source, os.path.dirname(dest))))
                result = move(self.pairs, tick, self._stopped)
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
        self._job = None    # (preferences, ticked, on_finished, copying) of the running move or copy

    def busy(self) -> bool:
        return self._worker is not None

    def start(self, pairs, preferences, ticked, on_finished, copying=False, replace=False) -> bool:
        """Move or copy `pairs` on a worker: `ticked(done, total)`, `on_finished(result)`; False if busy."""
        if self._worker is not None:
            return False
        worker = _MoveWorker(pairs, copying, replace)
        worker.ticked.connect(self._ticked)    # BOUND slots, so each call runs on this object's thread
        worker.move_finished.connect(self._on_move_finished)
        worker.finished.connect(self._finished)
        self._worker, self._job = worker, (preferences, ticked, on_finished, copying)
        worker.start()
        return True

    def _ticked(self, done, total) -> None:
        if self._job is not None:
            self._job[1](done, total)

    def _on_move_finished(self, _result) -> None:
        self._settle(report=True)

    def _settle(self, report: bool) -> None:
        """Re-key the ended move's files once, then call its `on_finished` when `report`."""
        worker, job = self._worker, self._job
        if worker is None or job is None or worker.result is None:
            return    # still running, or already settled
        self._job = None    # settled: a move_finished still in the queue finds nothing to do
        preferences, _ticked, on_finished, copying = job
        if not copying:    # a copy is a new file: what Amaze stores stays with the original
            rekey_moved_files(preferences, worker.result.moved)    # on the GUI thread, where the stores are written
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


mover = workers.install(__name__, _MoveEngine, QtCore.QCoreApplication.instance(),
                        keep=lambda old: old.busy())    # a reload keeps the engine while it runs a move
