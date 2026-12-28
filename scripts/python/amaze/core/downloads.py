"""The download engine: files fetched together on threads, ahead of the import that takes them."""

from __future__ import annotations

import collections
import contextlib
import errno
import functools
import itertools
import os
import shutil
import tempfile
import threading
import time

from amaze.core import debug, matx_sources, workers
from amaze.core.stoppable import Stop
from amaze.helpers import hostos
from amaze.prefs.prefs import DOWNLOADS_RANGE


WORKER_NAME = "amaze download"    # the thread name of every transfer, of the open pool or a closed one


class _Stopped(Exception):
    """Raised inside a transfer whose file is no longer wanted."""


class _File:
    """One URL's download, and the path the pool holds it at."""

    def __init__(self, url: str, held: str) -> None:
        self.url, self.held = url, held
        self.read = self.total = 0
        self.done = self.dropped = False
        self.error = None
        self.request = Stop()    # ends its transfer, also one that hangs

    def fraction(self) -> float:
        if self.done:
            return 1.0
        return min(self.read / self.total, 1.0) if self.total else 0.0


class _Pool:
    """Up to `parallel` transfers at once, into a holding folder of its own."""

    def __init__(self, parallel: int) -> None:
        self.parallel = max(1, int(parallel))
        self.changed = threading.Condition()    # the lock of everything below
        self.files = {}    # by URL: each file queued, in flight, held or failed
        self.queue = collections.deque()    # those not started, the next one first
        self.names = itertools.count()    # a held file's name, never one from the network
        self.steps = 0    # increases on each chunk and each end; what `_wait` waits for
        self.workers = self.fetched = self.bytes = self.taken = 0
        self.closed = False
        self.opened = time.monotonic()
        self.ceiling = matx_sources.download_ceiling()
        self.folder = tempfile.mkdtemp(prefix="amaze_download_")

    def want(self, urls, first=False) -> list:
        """The file of each URL, queued when new; `first` puts those not started before the others."""
        with self.changed:
            wanted = []
            for url in dict.fromkeys(urls):
                if url not in self.files:
                    self.files[url] = _File(url, os.path.join(self.folder, str(next(self.names))))
                    self.queue.append(self.files[url])
                wanted.append(self.files[url])
            if first:
                for file in reversed([file for file in wanted if file in self.queue]):
                    self.queue.remove(file)
                    self.queue.appendleft(file)
            for _new in range(min(self.parallel - self.workers, len(self.queue))):
                workers.start(threading.Thread(target=self._work, name=WORKER_NAME, daemon=True))
                self.workers += 1
            return wanted

    def fetch(self, files, progress=None) -> None:
        """Each (url, path) of `files` put at its path, once every one of them is here."""
        paths = {}
        for url, path in files:
            paths.setdefault(url, []).append(path)
        mine = self.want(paths, first=True)
        try:
            self._wait(mine, progress)
            for file in mine:
                _place(file.held, paths[file.url])
            with self.changed:
                self.taken += len(mine)
        finally:
            self._drop(mine)
        if progress is not None:
            progress(1.0)

    def close(self) -> None:
        """Start no further file and remove the holding folder; waits for no transfer."""
        with self.changed:
            self.closed = True
            self.queue.clear()
            for file in self.files.values():
                file.request.now()
            idle = not self.workers    # else the last worker removes the folder
            facts = {"files": self.fetched, "bytes": self.bytes, "parallel": self.parallel,
                     "seconds": round(time.monotonic() - self.opened, 2),
                     "unused": self.fetched - self.taken}
        if idle:
            shutil.rmtree(self.folder, ignore_errors=True)
        debug.event("online", "downloads", **facts)

    def wake(self) -> None:
        """A `fetch` waiting for a transfer calls its `progress` now, which may raise to stop it."""
        with self.changed:
            self.steps += 1
            self.changed.notify_all()

    def _wait(self, mine, progress) -> None:
        """Return once all of `mine` are held; raises the error of one that failed."""
        seen = -1
        while True:
            with self.changed:
                while self.steps == seen:
                    self.changed.wait()
                seen = self.steps
                for file in mine:
                    if file.error is not None:
                        raise file.error
                if all(file.done for file in mine):
                    return
                fraction = sum(file.fraction() for file in mine) / len(mine)
            if progress is not None:
                progress(fraction)    # without the lock: it may take its time, or raise to stop

    def _drop(self, files) -> None:
        """Forget `files`: one queued never starts, one in flight stops, one held is removed."""
        with self.changed:
            for file in files:
                file.dropped = True
                file.request.now()
                self.files.pop(file.url, None)
                if file in self.queue:
                    self.queue.remove(file)
            held = [file.held for file in files if file.done]
        for path in held:
            hostos.discard_scratch(path)

    def _work(self) -> None:
        """One worker: the queue's next file until none is left; the last after a close cleans up."""
        while True:
            with self.changed:
                if not self.queue:
                    self.workers -= 1
                    last = self.closed and not self.workers
                    break
                file = self.queue.popleft()
            read, error = 0, None
            try:
                with file.request:
                    read = matx_sources.stream_into(
                        file.url, file.held, functools.partial(self._received, file), self.ceiling)
            except BaseException as exc:    # noqa: BLE001 - raised by the fetch that wants the file
                error = exc
            with self.changed:
                file.error, file.done = error, error is None
                if file.done:
                    self.fetched += 1
                    self.bytes += read
                unwanted = file.dropped or error is not None
                self.steps += 1
                self.changed.notify_all()
            if unwanted:
                hostos.discard_scratch(file.held)
        if last:
            shutil.rmtree(self.folder, ignore_errors=True)

    def _received(self, file, read: int, total: int) -> None:
        """A chunk of `file` arrived; stops the transfer when nobody wants it any more."""
        with self.changed:
            if self.closed or file.dropped:
                raise _Stopped()
            file.read, file.total = read, total
            self.steps += 1
            self.changed.notify_all()


def _place(held: str, paths) -> None:
    """Move a held file to the first of `paths` and copy it to any other."""
    for path in paths:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    for path in paths[1:]:
        _copy(held, path)
    try:
        hostos.replace_with_scratch(held, paths[0])
    except OSError as exc:
        if exc.errno != errno.EXDEV:    # EXDEV: `$HIP` is on another drive than the temp folder
            raise
        _copy(held, paths[0])


def _copy(held: str, path: str) -> None:
    """Copy a held file to `path` through a scratch beside it."""
    with hostos.scratch_beside(path) as scratch:
        shutil.copyfile(held, scratch)


_open = None    # the one open pool; only `pool` sets it


@contextlib.contextmanager
def pool(parallel: int):
    """Keep one pool of `parallel` connections open; inside another `pool`, that one is used."""
    global _open
    if _open is not None:
        yield
        return
    _open = _Pool(parallel)
    try:
        yield
    finally:
        closing, _open = _open, None
        closing.close()


def ahead(urls) -> None:
    """Fetch these URLs now, in order, for a later `fetch`; without an open pool, nothing."""
    if _open is not None:
        _open.want(urls)


def wake() -> None:
    """From any thread: a `fetch` waiting in the open pool calls its `progress` at once."""
    waiting = _open    # read once: the thread that opened it may close it meanwhile
    if waiting is not None:
        waiting.wake()


def wait_for_transfers(seconds: float) -> None:
    """Up to `seconds` for the transfers still running to end, the last removing its folder: at exit."""
    deadline = time.monotonic() + seconds
    for thread in threading.enumerate():
        if thread.name == WORKER_NAME:
            thread.join(max(0.0, deadline - time.monotonic()))


def fetch(files, progress=None) -> None:
    """Every (url, path) of `files` downloaded to its path; progress(0..1) on this thread."""
    files = list(files)
    with pool(min(len(files), DOWNLOADS_RANGE[1])):
        _open.fetch(files, progress)
