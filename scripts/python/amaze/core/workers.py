"""How Amaze's threads start and stop, and the engines that keep them. ▸r/model-contracts"""

import atexit
import functools
import gc
import threading
import time

from amaze.core import debug

WAIT_MS = 3000    # ONE timeout shared by all threads: a blocked socket must not delay quitting
TERMINATE_MS = 500    # the timeout after terminate(), also shared by all threads

_unstoppable: list = []    # kept until exit
_loop = None    # Houdini's main loop, as `set_loop` was given it
_running: list = []    # what `start` started, until it has ended
_turn = None    # what the loop calls while a thread runs, None with none running


def set_loop(loop) -> None:
    """`loop.add(call)`: Houdini calls it every turn, False with no UI; `loop.remove(call)` ends it."""
    global _loop
    _loop = loop


def gone(thread) -> bool:
    """A thread whose C++ side is deleted: it can never emit again."""
    try:
        thread.isFinished()
        return False
    except RuntimeError:
        return True


def finished(thread) -> bool:
    """isFinished(), a deleted C++ side counting as finished."""
    try:
        return thread.isFinished()
    except RuntimeError:
        return True


def start(thread) -> None:
    """Start any thread of Amaze; until it ends Python's cleanup runs in the main loop. ▸r/qml-gc-abort"""
    global _turn
    if _turn is None and _loop is not None and gc.isenabled() and _loop.add(_clean_up):
        _turn = _clean_up
        gc.disable()    # from here no thread runs the cleanup by itself
    thread.start()
    if _turn is not None:
        _running.append(thread)    # after its start: a thread that starts another still runs here


def _clean_up() -> None:
    """One turn of the main loop: the cleanup that is due; given back once no thread runs."""
    global _turn
    for thread in [t for t in _running if _ended(t)]:
        _running.remove(thread)
    counts, limits = gc.get_count(), gc.get_threshold()
    due = [age for age, limit in enumerate(limits) if limit and counts[age] > limit]
    if due:
        gc.collect(due[-1])
    if not _running and _turn is not None:
        _loop.remove(_turn)
        _turn = None
        gc.enable()


def _ended(thread) -> bool:
    """Whether a QThread or a Python thread has run its last line."""
    return not thread.is_alive() if isinstance(thread, threading.Thread) else finished(thread)


def stop(threads, label: str, cancel: bool = True) -> None:
    """Ask every thread to stop, then wait for all at once; one that won't end goes in `_unstoppable`."""
    threads = list(threads)
    for thread in threads:
        try:
            if cancel:
                thread.cancel()    # the worker's own stop flag, `_canceled`, read between its items
            thread.requestInterruption()
        except RuntimeError:
            pass    # C++ side deleted: nothing left to stop
    running = _running_after(threads, WAIT_MS)
    for thread in running:
        try:
            if thread.isRunning():    # one that ended since its wait gets no terminate()
                thread.terminate()
        except RuntimeError:
            pass
    unstopped = _running_after(running, TERMINATE_MS)
    if unstopped:    # a QThread freed while it runs aborts the process ▸r/model-contracts
        _unstoppable.extend(unstopped)
        debug.event(label, "threads would not stop - parked", count=len(unstopped))


def _running_after(threads, window_ms: int) -> list:
    """The threads still running once `window_ms` has passed, one deadline shared by all."""
    deadline = time.monotonic() + window_ms / 1000.0
    running = []
    for thread in threads:
        left = max(0, int((deadline - time.monotonic()) * 1000))
        try:
            if thread.isRunning() and not thread.wait(left):
                running.append(thread)
        except RuntimeError:
            pass    # already gone
    return running


def install(make, app):
    """`make()` with its quit hooks: the process's one engine of its kind."""
    engine = make()
    if app is not None:
        app.aboutToQuit.connect(engine.shutdown)    # quitting Houdini mid-run
    atexit.register(engine.shutdown)    # headless, aboutToQuit never fires ▸r/model-contracts
    return engine


class ReadEngine:
    """Keeps every running read's thread until it ends; stops them on quit. ▸r/model-contracts"""

    def __init__(self, label: str) -> None:
        self.label = label    # what the log calls its threads
        self._threads = []    # a running QThread must keep a reference until it ends ▸r/model-contracts
        self.stops = 0    # how often shutdown stopped every read: a Reader starts no ask kept before it

    def start(self, worker, ended=None):
        """Start `worker` and keep it until its `finished` arrives here, then `ended(worker)`; the worker."""
        worker.finished.connect(    # bound here, never sender(): ordering is per sender ▸r/model-contracts
            functools.partial(self._finished, worker, ended))
        self._threads.append(worker)
        start(worker)
        return worker

    def _finished(self, worker, ended) -> None:
        self._threads = [t for t in self._threads if t is not worker and not gone(t)]
        if ended is not None:
            ended(worker)

    def shutdown(self) -> None:
        """Stop every read, THEN wait for each; safe twice and with nothing running."""
        stop(self._threads, self.label)
        self._threads = []
        self.stops += 1
