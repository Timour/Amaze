"""The thumbnail engine: converts pictures in the background and tells when a picture changed."""

import collections
import functools
import os
import threading

from PySide6 import QtCore

from amaze.core import debug, material, workers
from amaze.helpers import hostos

CACHE_PNG_QUALITY = 80    # the zlib level only - PNG is lossless, so the image is the same at any level


def _encoded(image, dest: str, source: str):
    """`image` as a PNG in a scratch beside `dest`: (scratch, dest), or None, logged, if it fails."""
    try:
        material.make_folders(dest)
        scratch = hostos.unique_scratch(dest)
    except (OSError, hostos.WriteOutsideSandbox) as exc:
        why = str(exc)
    else:
        if image.save(scratch, "PNG", CACHE_PNG_QUALITY):    # returns False, does not raise ▸r/model-contracts
            return scratch, dest
        hostos.discard_scratch(scratch)
        why = "the PNG did not save"
    debug.note("the thumbnail for %s could not be saved (%s), so it is made again on every visit. "
               "The image itself is untouched." % (os.path.basename(source), why), path=dest)
    return None


class _ConvertLoader(QtCore.QThread):
    """The CONVERT worker: converts and encodes each cache PNG off the UI thread, never the manifest."""

    made = QtCore.Signal(object, int, object)    # (key, token, its PNG as (scratch, dest), None if not saved)
    attempted = QtCore.Signal(object, int)    # after EVERY item, or the progress bar stops before 100%
    failed = QtCore.Signal(object, int)
    unfinished = QtCore.Signal(object, int)    # no image, and no converter gave a verdict on the file

    def __init__(self, queue, lock, hfs) -> None:
        super().__init__()
        self._queue = queue  # the engine's deque of (key, full_path, size, dest, render, token)
        self._lock = lock    # the engine's lock on that queue
        self._hfs = hfs
        self._canceled = False    # the one stop flag, read by `_prune_threads` and the run loop
        self._item = None    # the item taken from the queue and not yet answered
        self._dropped = None    # the taken item no requester wants any more: stopped, never answered

    def requests(self):
        """(key, token) of the item this loader took and has not answered - none while it has none."""
        item = self._item
        return [(item[0], item[-1])] if item else []

    def cancel(self, keys=None) -> None:
        """Stop the whole loader, or with `keys` only its item, when that is one of those keys."""
        item = self._item
        if keys is None:
            self._canceled = True
        elif item and item[0] in keys:
            self._dropped = item

    def _cancelled(self) -> bool:
        """True once canceled, interrupted or its item dropped; polled by the read and by iconvert."""
        dropped = self._dropped is not None and self._dropped is self._item
        return self._canceled or dropped or self.isInterruptionRequested()

    def run(self) -> None:
        """One Conversion Engine call per item taken from the queue, off the UI thread, until canceled."""
        from amaze.conversion.pictures import file_to_tile
        while not self._canceled:
            with self._lock:    # taking and noting the item is one step for `cancel_pending_converts`
                self._item = item = self._queue.popleft() if self._queue else None
            if item is None:
                return
            key, full_path, size, dest, render, token = item
            try:
                image, unfinished = file_to_tile.convert_image(
                    full_path, size, cancelled=self._cancelled, hfs=self._hfs, render=render)
            except Exception as exc:                          # noqa: BLE001 - a last-resort catch only
                debug.event(
                    "texture", "thumbnail failed", file=full_path, error=str(exc)
                )
                image, unfinished = None, True    # an error in the engine is no verdict on the file
            if self._canceled:
                return
            if self._dropped is item:
                continue
            if image is not None:
                self.made.emit(key, token, _encoded(image, dest, full_path))
            else:
                if unfinished:
                    self.unfinished.emit(key, token)    # before `failed` and `attempted`, which read it
                self.failed.emit(key, token)
            self.attempted.emit(key, token)



class ThumbnailEngine(QtCore.QObject):
    converted = QtCore.Signal(object, str)    # (key, png): a conversion's PNG is saved at the requested path
    ready = QtCore.Signal(object)    # a key's picture was made, or could not be: repaint it
    convert_attempted = QtCore.Signal(object)    # a convert item was attempted, success or failure - drives the texture progress bar

    def __init__(self) -> None:
        super().__init__()
        self._states = {}  # key -> `pending` while it converts, `missing` once its conversion failed
        self._generations = {}  # key -> times discarded; a result is used only under the current count
        self._convert_queue = collections.deque()  # (key, full_path, size, dest, render, token), taken by loaders
        self._queue_lock = threading.Lock()    # held to take an item, and to cancel queued and taken ones
        self._convert_scheduled = False
        self._convert_hfs = ""    # convert options, set by the texture model per batch
        self._convert_parallel = 4
        self._unfinished = set()    # keys whose last conversion gave no image and no verdict
        self._owners = {}    # key -> the models that asked for its conversion and have not cancelled
        self._threads = []    # threads stay referenced until finished ▸r/model-contracts

    def unfinished(self, key) -> bool:
        """Whether `key`'s last conversion was cancelled, timed out or did not start."""
        return key in self._unfinished

    def _on_unfinished(self, key, token) -> None:
        if self._current(key, token):
            self._unfinished.add(key)

    def generation(self, key) -> int:
        """How often `key`'s picture was discarded, so replaced; 0 for a key never discarded."""
        return self._generations.get(key, 0)

    def is_pending(self, key) -> bool:
        return self._states.get(key) == "pending"

    def is_missing(self, key) -> bool:
        """Whether `key`'s last conversion gave no picture."""
        return self._states.get(key) == "missing"

    def _current(self, key, token) -> bool:
        """Whether a result requested with `token` still matches the key's pending request."""
        return self._states.get(key) == "pending" and self._generations.get(key, 0) == token

    def picture_made(self, key) -> None:
        """A picture for `key` was made outside the engine: every model showing it repaints."""
        self.ready.emit(key)

    def discard(self, key) -> None:
        """Forget a key's state; its picture counts as replaced, so a view loads it again."""
        self._states.pop(key, None)
        self._unfinished.discard(key)
        self._generations[key] = self._generations.get(key, 0) + 1    # a conversion already running is now stale

    def configure_convert(self, hfs, parallel) -> None:
        self._convert_hfs = hfs
        self._convert_parallel = max(1, min(8, int(parallel)))

    def request_convert(self, key, full_path, size, dest, owner=None, render=False) -> None:
        """Queue a picture to be made at `dest`; `render` is the user's Render Image ▸o/conversion"""
        self._owners.setdefault(key, set()).add(owner)    # who may cancel it, as one of many
        if self._states.get(key) == "pending":
            return
        self._states[key] = "pending"
        self._convert_queue.append(
            (key, full_path, size, dest, render, self._generations.get(key, 0)))
        if not self._convert_scheduled:
            self._convert_scheduled = True
            QtCore.QTimer.singleShot(0, self._dispatch_converts)

    def cancel_pending_converts(self, owner) -> None:
        """Abandon `owner`'s unfinished conversions that no other owner still asks for; unrequested."""
        def dropped(key, token) -> bool:
            if not self._current(key, token):
                return True    # stale: a newer request or a result replaced it
            owners = self._owners.get(key, set())
            owners.discard(owner)
            if owners:
                return False
            self._owners.pop(key, None)
            self._states.pop(key, None)    # unrequested, never missing
            return True

        with self._queue_lock:    # no loader takes an item between the queue's pass and the loaders'
            kept = [item for item in self._convert_queue if not dropped(item[0], item[-1])]
            self._convert_queue.clear()
            self._convert_queue.extend(kept)
            for thread in self._threads:
                if isinstance(thread, _ConvertLoader) and not thread.isFinished():
                    thread.cancel([key for key, token in thread.requests() if dropped(key, token)])

    def _dispatch_converts(self) -> None:
        """Start a loader per waiting item, up to the Parallel Conversions count running at once."""
        self._convert_scheduled = False
        live = sum(    # the cap counts loaders already running, which take from the queue too
            1 for t in self._threads
            if isinstance(t, _ConvertLoader) and not workers.finished(t)
        )
        for _slot in range(min(self._convert_parallel - live, len(self._convert_queue))):
            loader = _ConvertLoader(self._convert_queue, self._queue_lock, self._convert_hfs)
            loader.made.connect(self._on_made)
            loader.unfinished.connect(self._on_unfinished)
            loader.failed.connect(self._on_failed)
            loader.attempted.connect(self._on_convert_attempted)
            loader.finished.connect(    # the finished loader is passed explicitly
                functools.partial(self._prune_threads, loader))
            self._threads.append(loader)
            workers.start(loader)

    def _on_convert_attempted(self, key, token) -> None:
        if self._generations.get(key, 0) == token:    # an attempt for an older request is ignored
            self.convert_attempted.emit(key)

    def _on_failed(self, key, token) -> None:
        """A key its loader could not convert: missing, until `discard()`."""
        if not self._current(key, token):
            return
        self._states[key] = "missing"
        self._owners.pop(key, None)
        self.ready.emit(key)

    def _on_made(self, key, token, written) -> None:
        """A conversion's picture: its PNG is put in place while the request it answers still stands."""
        if not self._current(key, token):    # discarded while converting, or requested again since: stale
            if written:
                hostos.discard_scratch(written[0])    # so a stale PNG never replaces a fresh one
            return
        del self._states[key]
        self._owners.pop(key, None)
        if written:
            self._file_png(key, *written)
        self.ready.emit(key)

    def _file_png(self, key, scratch, dest) -> None:
        """Promote a current conversion's scratch PNG to `dest` and emit `converted`; a failure is logged."""
        try:
            hostos.replace_with_scratch(scratch, dest)
        except (OSError, hostos.WriteOutsideSandbox) as exc:
            hostos.discard_scratch(scratch)
            debug.event("thumbnails", "converted png not written", path=dest, error=str(exc))
            return
        self.converted.emit(key, dest)

    def shutdown(self) -> None:
        """Stop every worker and wait for it; safe twice and when idle ▸r/model-contracts"""
        workers.stop(self._threads, "thumbnails")
        self._threads = []
        self._states = {}
        self._generations = {}
        self._unfinished.clear()
        self._owners = {}
        self._convert_queue.clear()
        self._convert_scheduled = False

    def _prune_threads(self, finisher) -> None:
        """A loader ended: waiting work starts in its slot, and an item it never answered is unrequested."""
        self._threads = [t for t in self._threads    # another finished loader stays until its own signal
                         if t is not finisher and not workers.gone(t)]
        self._dispatch_converts()    # the only start of work that waited for a slot; nothing polls
        try:
            thread_requests = finisher.requests()
        except RuntimeError:
            return            # a deleted object cannot report its requests
        if getattr(finisher, "_canceled", False):
            return    # cancelled work is unrequested, not missing

        def _forget(requests=tuple(thread_requests)):
            for key, token in requests:
                if self._current(key, token):    # never a newer request's key, still converting elsewhere
                    self._states.pop(key, None)    # neither made nor failed: unrequested
                    self._owners.pop(key, None)
                    try:
                        self.ready.emit(key)
                    except RuntimeError:
                        return   # the engine's C++ object was deleted by a reload between turns; nothing to repaint
        QtCore.QTimer.singleShot(0, _forget)    # a turn later: its own queued results are handled first ▸p/prune-ran-before-deliveries


_previous_engine = globals().get("engine")    # its signals are disconnected below; install() stops it

class _EngineSignals(QtCore.QObject):
    """Signals kept across reloads: models connect here; a method would keep old code ▸r/module-reload"""

    ready = QtCore.Signal(object)
    convert_attempted = QtCore.Signal(object)
    converted = QtCore.Signal(object, str)


signals = globals().get("signals")
if signals is None or not hasattr(signals, "converted"):
    signals = _EngineSignals()    # rebuilt when absent or missing a signal

if _previous_engine is not None:
    for _sig, _relay in (("ready", signals.ready),
                         ("convert_attempted", signals.convert_attempted),
                         ("converted", signals.converted)):
        try:
            getattr(_previous_engine, _sig).disconnect(_relay)
        except (AttributeError, RuntimeError, TypeError):    # an older engine may lack the signal
            pass

engine = workers.install(__name__, ThumbnailEngine, QtCore.QCoreApplication.instance())
engine.ready.connect(signals.ready)
engine.convert_attempted.connect(signals.convert_attempted)
engine.converted.connect(signals.converted)
