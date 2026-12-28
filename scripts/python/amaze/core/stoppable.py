"""Stoppable requests: an https request made inside a `Stop` ends at once when it is told to."""

import http.client
import selectors
import socket
import ssl
import threading
import urllib.request

from amaze.core import workers

_asking = threading.local()    # `stop`: the Stop this thread's requests are made inside


class Stopped(BaseException):
    """Raised in work that was stopped; an `except Exception` lets it through."""


class Stop:
    """`with stop:` around a thread's requests; `now()` from any other thread ends them."""

    def __init__(self) -> None:
        self.asked = False
        self._changed = threading.Condition()
        self._told = self._tell = None    # a socket pair: `wait` watches one end, `now` closes the other

    def __enter__(self) -> "Stop":
        self._told, self._tell = socket.socketpair()
        _asking.stop = self
        return self

    def __exit__(self, *_raised) -> None:
        _asking.stop = None
        self._told.close()
        self._tell.close()

    def now(self) -> None:
        """What waits inside raises `Stopped`, and so does every request made inside from here on."""
        with self._changed:
            self.asked = True
            self._changed.notify_all()
        if self._tell is not None:
            self._tell.close()

    def check(self) -> None:
        if self.asked:
            raise Stopped()

    def wait(self, sock, event: int, seconds) -> None:
        """Until `sock` is ready for `event`; TimeoutError after `seconds`."""
        with selectors.DefaultSelector() as watched:
            watched.register(self._told, selectors.EVENT_READ)
            watched.register(sock, event)
            self.check()    # told before the pair was made: nothing would wake the wait
            ready = watched.select(seconds)
        self.check()
        if not ready:
            raise TimeoutError("timed out")

    def run(self, call, undo) -> None:
        """`call()` on a thread of its own; a stop leaves it there, and `undo()` follows its end."""
        ended = []

        def work() -> None:
            error = None
            try:
                call()
            except BaseException as exc:    # noqa: BLE001 - raised again by the thread that waits
                error = exc
            with self._changed:
                ended.append(error)
                self._changed.notify_all()
            if self.asked:
                undo()
        self.check()
        workers.start(threading.Thread(target=work, name="amaze connection", daemon=True))
        with self._changed:
            self._changed.wait_for(lambda: ended or self.asked)
        self.check()
        if ended[0] is not None:
            raise ended[0]


class _Socket(ssl.SSLSocket):
    """A TLS socket whose waits watch a Stop too; without one it is Python's own."""

    stop = None

    def follow(self, stop: Stop) -> None:
        """From here on nothing blocks in the socket: each wait is `stop`'s, with the same time limit."""
        self.stop, self.seconds = stop, self.gettimeout()
        self.settimeout(0)

    def recv_into(self, buffer, nbytes=None, flags=0) -> int:
        return self._once_ready(super().recv_into, buffer, nbytes, flags)

    def send(self, data, flags=0) -> int:
        return self._once_ready(super().send, data, flags)

    def _once_ready(self, call, *args) -> int:
        while True:
            if self.stop is not None:
                self.stop.check()
            try:
                return call(*args)
            except ssl.SSLWantReadError:
                event = selectors.EVENT_READ
            except ssl.SSLWantWriteError:
                event = selectors.EVENT_WRITE
            self.stop.wait(self, event, self.seconds)


class _Connection(http.client.HTTPSConnection):
    """An https connection that follows the Stop its thread asks inside, if there is one."""

    def connect(self) -> None:
        """The name lookup cannot be interrupted, so all of it runs where a stop can leave it."""
        stop = getattr(_asking, "stop", None)
        if stop is None:
            super().connect()
            return
        stop.run(super().connect, self.close)
        self.sock.follow(stop)


class HTTPSHandler(urllib.request.HTTPSHandler):
    """urllib's https over connections that can be stopped."""

    def __init__(self, context) -> None:
        super().__init__(context=context)
        context.sslsocket_class = _Socket
        self.context = context

    def https_open(self, req):
        return self.do_open(_Connection, req, context=self.context)
