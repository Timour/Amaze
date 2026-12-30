"""The background work engine: items fetched on a thread, each taken into Houdini in its own step."""

from __future__ import annotations

import collections
import functools
import threading
import time

import hou
from PySide6 import QtCore

from amaze.core import debug, downloads, workers
from amaze.core.stoppable import Stop, Stopped
from amaze.helpers import helpers

UNITS = 100    # what one item counts for in `progressed`, so the bar moves within an item


class Work:
    """One piece of background work; `owner`: the pane that asked for it, or the library it is for."""

    def __init__(self, title: str, items, outside, inside, finished, *, parallel: int,
                 name=str, discard=None, owner=None) -> None:
        self.title, self.items, self.owner = title, list(items), owner
        self.outside = outside    # outside(item, progress) on the thread: a value, or it raises; None: no thread
        self.inside = inside    # inside(item, outcome) on the main thread; outcome: value or exception
        self.finished = finished    # finished(stopped) on the main thread, once
        self.parallel = max(1, int(parallel))    # connections, and how far `outside` may be ahead
        self.name = name    # name(item): the item in the status line; None: the title alone
        self.discard = discard or (lambda outcomes: None)    # removes what `inside` never took; any thread
        self.ready = collections.deque()    # the outcomes `inside` has not taken, in order
        self.fetched = self.taken = 0    # items `outside` and `inside` are done with
        if outside is None:    # all of it is Houdini's: nothing to wait for
            self.ready.extend([None] * len(self.items))
        self.fraction = 0.0    # of the item `outside` is at
        self.stopped = False
        self.requests = Stop()    # ends the request `outside` waits for
        self.shown, self.named = 0, -1    # the progress sent last, the item named last

    def progress(self) -> tuple:
        """(done, total), as `progressed` sends them."""
        return self.shown, len(self.items) * UNITS


class Works(QtCore.QObject):
    """A queue of background work, one at a time; the session has `works`, `library_works`, `checks`."""

    activeChanged = QtCore.Signal(bool)    # the first work was submitted, or the last one ended
    progressed = QtCore.Signal(int, int)    # the running work's share done, never decreasing
    _worker_moved = QtCore.Signal()    # sent by the worker; Qt runs its slot on the main thread

    def __init__(self) -> None:
        super().__init__()
        self._changed = threading.Condition()    # the lock of a Work's counts and the two flags
        self._told = False    # a `_worker_moved` is on its way: no second one is sent
        self._ended = False    # the worker thread has closed its downloads and is ending
        self._waiting = []
        self._running = None    # the work whose items are taken
        self._cancelled = []    # stopped works whose `finished` has not run yet
        self._inside = None    # the work whose `inside` is on the stack
        self._thread = None    # the worker, until it was seen to end: a cancelled one's too
        self._scheduled = False    # a `_step` is on its way
        self._fetches = False    # a worker was started, so downloads may be this queue's
        self._worker_moved.connect(self._follow)

    def busy(self) -> bool:
        return self._running is not None or bool(self._waiting)

    def items_of(self, owner) -> set:
        """The items of every work of `owner` that runs or waits."""
        return {item for work in self._works_of(owner) for item in work.items}

    def work_of(self, owner) -> Work | None:
        """The work of `owner` that runs, or its first that waits; None for none."""
        return next(iter(self._works_of(owner)), None)

    def _works_of(self, owner) -> list:
        """The works that run or wait, in order, all or those of `owner`."""
        return [work for work in [self._running] + self._waiting
                if work is not None and owner in (None, work.owner)]

    def submit(self, work: Work) -> None:
        """Run `work` after any before it."""
        was_busy = self.busy()
        self._waiting.append(work)
        if was_busy:
            self._tell_progress()    # `work_of` has one more to give
        else:
            self.activeChanged.emit(True)
        self._next()

    def cancel(self, owner=None, now: bool = False) -> None:
        """Stop every work, or those of `owner`; with `now` each has ended when this returns."""
        going = self._stop(owner)
        self._cancelled += going
        if now:
            self._finish_cancelled()
        elif self._cancelled:
            self._schedule()
        if going:
            self._next()
            if self.busy():
                self._tell_progress()    # `work_of` has fewer to give
            else:
                self.activeChanged.emit(False)

    def shutdown(self) -> None:
        """At Houdini's exit: every work stopped and its files removed; nothing more runs in Houdini."""
        self._stop()
        self._cancelled.clear()
        if not self._fetches:
            return    # it has no download to wait for: the queue that has waits
        deadline = time.monotonic() + workers.WAIT_MS / 1000.0
        if self._thread is not None:
            self._thread.join(workers.WAIT_MS / 1000.0)
        downloads.wait_for_transfers(max(0.0, deadline - time.monotonic()))

    def _stop(self, owner=None) -> list:
        """The works stopped, out of the queue, the files `inside` never took removed."""
        going = self._works_of(owner)
        if self._running in going:
            self._running = None
        self._waiting = [work for work in self._waiting if work not in going]
        left = []
        with self._changed:
            for work in going:
                work.stopped = True
                left.append(list(work.ready))
                work.ready.clear()
            self._changed.notify_all()
        for work in going:
            work.requests.now()
        if going:
            downloads.wake()    # the worker may be waiting for a transfer
        for work, outcomes in zip(going, left):
            work.discard(outcomes)
            debug.event("background", "work stopped", title=work.title, items=len(work.items),
                        taken=work.taken)
        return going

    def _next(self) -> None:
        """Start the first waiting work once none runs and the last worker has ended."""
        if self._running is not None or self._thread is not None or not self._waiting:
            return
        work = self._running = self._waiting.pop(0)
        debug.event("background", "work started", title=work.title, items=len(work.items))
        if work.outside is not None:
            self._thread = threading.Thread(
                target=self._work, args=(work,), name="amaze background work", daemon=True)
            self._fetches = True
            workers.start(self._thread)
        self._tell_progress()
        self._schedule()    # names the first item

    def _work(self, work: Work) -> None:
        """The worker thread, no hou and no Qt but the signal: each item through `outside`, one pool."""
        try:
            with work.requests, downloads.pool(work.parallel):
                for number, item in enumerate(work.items):
                    if not self._may_fetch(work, number):
                        break
                    try:
                        outcome = work.outside(item, functools.partial(self._progress, work))
                    except Exception as exc:              # noqa: BLE001 - it is the item's outcome
                        outcome = exc
                    self._hand_over(work, outcome)
        except Stopped:
            pass
        except Exception as exc:                          # noqa: BLE001 - no folder for the downloads
            for _item in work.items[work.fetched:]:
                self._hand_over(work, exc)
        finally:
            with self._changed:
                self._ended = True
            self._tell()

    def _may_fetch(self, work: Work, number: int) -> bool:
        """On the worker: wait until `number` is at most `parallel` items ahead; False once stopped."""
        with self._changed:
            while not work.stopped and number > work.taken + work.parallel:
                self._changed.wait()
            return not work.stopped

    def _progress(self, work: Work, fraction: float) -> None:
        """On the worker, the `progress` given to `outside`: the fraction of its item, 0 to 1."""
        with self._changed:
            if work.stopped:
                raise Stopped()
            work.fraction = min(max(fraction, 0.0), 1.0)
        self._tell()

    def _hand_over(self, work: Work, outcome) -> None:
        """On the worker: the outcome of an item for `inside`; removed here when the work was stopped."""
        with self._changed:
            stopped = work.stopped
            if not stopped:
                work.ready.append(outcome)
                work.fetched, work.fraction = work.fetched + 1, 0.0
        if stopped:
            work.discard([outcome])
        else:
            self._tell()

    def _tell(self) -> None:
        """From the worker: `_follow` runs on the main thread, once for all that changed before it does."""
        with self._changed:
            if self._told:
                return
            self._told = True
        self._worker_moved.emit()

    @QtCore.Slot()
    def _follow(self) -> None:
        """The worker moved: the bar, the next step, the next work. No Houdini work: a Qt event."""
        with self._changed:
            self._told, ended = False, self._ended
            self._ended = False
        self._tell_progress()
        if self._running is not None and self._running.ready:
            self._schedule()
        if ended:
            self._thread.join()    # it sent this as its last act
            self._thread = None
            self._next()

    def _tell_progress(self) -> None:
        work = self._running
        if work is None:
            return
        with self._changed:    # an item fetched and not taken yet counts whole, the ones past it not
            done = (work.taken if work.outside is None
                    else min(work.taken + 1, work.fetched + work.fraction))
        work.shown = max(work.shown, int(done * UNITS))
        self.progressed.emit(*work.progress())

    def _schedule(self) -> None:
        """One `_step`, from Houdini's own loop with none of Amaze's code below it."""
        if not self._scheduled:
            self._scheduled = True
            helpers.run_at_top_of_loop(self._step, "background work", houdini_loop=True)

    def _step(self) -> None:
        """One turn of Houdini's loop: what was cancelled ends, then one item is taken."""
        self._scheduled = False
        self._finish_cancelled()
        work = self._running
        if work is None:
            return
        self._name_item(work)
        if work.ready:
            self._take(work)
        if work.stopped:    # by an Esc or the stop button while its item was taken
            return
        if work.taken < len(work.items):
            self._name_item(work)
            if work.ready:
                self._schedule()
            return
        self._running = None
        debug.event("background", "work finished", title=work.title, items=len(work.items))
        self._next()
        if not self.busy():
            self.activeChanged.emit(False)
        self._finish(work, False)

    def _take(self, work: Work) -> None:
        """The next outcome through `inside`; an Esc in Houdini meanwhile stops every work."""
        with self._changed:
            outcome = work.ready.popleft()
        self._inside = work
        try:
            work.inside(work.items[work.taken], outcome)
        except hou.OperationInterrupted:
            self.cancel()
            return
        except Exception as exc:                          # noqa: BLE001 - the other items go on
            debug.exception("background work", exc, title=work.title)
        finally:
            self._inside = None
        with self._changed:
            work.taken += 1
            self._changed.notify_all()
        self._tell_progress()

    @staticmethod
    def _name_item(work: Work) -> None:
        """The item in work in the status line, once: `Importing online materials 3/15  Oak`."""
        if work.named != work.taken and work.taken < len(work.items):    # none left, or none at all: no name
            work.named = work.taken
            debug.status(work.title if work.name is None else "%s %d/%d  %s" % (
                work.title, work.taken + 1, len(work.items), work.name(work.items[work.taken])))

    def _finish_cancelled(self) -> None:
        """`finished(True)` of each cancelled work, but one whose `inside` is still on the stack."""
        ending = [work for work in self._cancelled if work is not self._inside]
        self._cancelled = [work for work in self._cancelled if work is self._inside]
        for work in ending:
            self._finish(work, True)
        if self._cancelled:
            self._schedule()

    @staticmethod
    def _finish(work: Work, stopped: bool) -> None:
        if work.named >= 0:
            debug.status("")    # clears the item named last, before what `finished` says
        try:
            work.finished(stopped)
        except Exception as exc:                          # noqa: BLE001 - the queue goes on
            debug.exception("background work", exc, title=work.title, stopped=stopped)


works = workers.install(Works, QtCore.QCoreApplication.instance())
library_works = workers.install(    # apart: an import never waits for a library's own files
    Works, QtCore.QCoreApplication.instance())
checks = workers.install(Works, QtCore.QCoreApplication.instance())    # apart: an answer never waits for an import


def ask(title: str, question, answered, *, owner, ended=lambda: None) -> None:
    """`question()` on a thread, then `answered(its value)`, last `ended()`; one at a time per `owner`."""
    if checks.work_of(owner) is not None:
        return

    def inside(_item, outcome) -> None:
        if isinstance(outcome, Exception):
            raise outcome    # `_take` records it
        answered(outcome)
    checks.submit(Work(title, [question], lambda _item, _progress: question(), inside,
                       lambda _stopped: ended(), parallel=1, name=None, owner=owner))
