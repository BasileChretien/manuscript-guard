"""An answer read as it arrives, over a connection that can be cut from another thread.

`panel.client` reads a reply whole, which is right for a review that is filed or refused. In a
conversation the words are shown as they come, and the person can stop them. So the request is
made on a thread of its own, which hands on what it reads, and a stop shuts the connection under
it: a provider that is no longer listened to stops writing, and a model that this machine runs
frees it.

What `panel.client` is careful about holds here: no redirect is followed, a request to this
machine goes through no proxy, an error never quotes the request it was built from, and what is
read has a limit. The transport is an argument, so the tests answer from a list.
"""

from __future__ import annotations

import http.client
import queue
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field

from manuscript_guard.panel.client import (
    HttpRequest,
    TransportError,
    opener_for,
    transport_errors,
)

#: How often a stop is looked for while nothing arrives, in seconds.
LOOKED_FOR = 0.1
#: As much of one answer as is read. Every word comes in an event of its own, with what a model
#: thinks before it answers, so it is far more than a reply read whole may be.
MOST_BYTES = 64 * 1024 * 1024
_PIECE = 64 * 1024


class Stopped(Exception):
    """The person stopped it: nothing more is read, and the connection is shut."""


@dataclass(frozen=True)
class Stream:
    """An answer whose status has come and whose body is still to be read."""

    status: int
    headers: dict[str, str]
    #: The body, a piece at a time. Raises `TransportError` where it breaks off, and `Stopped`.
    pieces: Iterable[bytes] = field(repr=False)

    def close(self) -> None:
        """Read no more of it, and shut its connection."""
        close = getattr(self.pieces, "close", None)
        if close is not None:
            close()


StreamTransport = Callable[[HttpRequest, float, threading.Event], Stream]


class _Line:
    """The connection a request goes out on, for another thread to shut. One that opens after it
    was shut is shut before anything is sent on it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._opened: list[socket.socket] = []
        self._shut = False

    def opened(self, connection: socket.socket) -> None:
        with self._lock:
            self._opened.append(connection)
            if self._shut:
                _shut(connection)

    def shut(self) -> None:
        with self._lock:
            self._shut = True
            for connection in self._opened:
                _shut(connection)


def _shut(connection: socket.socket) -> None:
    # Closing would wait for the thread that is reading; this wakes it. The socket's own way, and
    # not that of `ssl`, which takes the encryption from under the thread that is reading.
    with suppress(OSError):
        socket.socket.shutdown(connection, socket.SHUT_RDWR)


def _handlers(line: _Line) -> tuple[urllib.request.BaseHandler, ...]:
    """urllib's own two ways to connect, each telling `line` of the connection it opened."""

    class Plain(http.client.HTTPConnection):
        def connect(self) -> None:
            super().connect()
            line.opened(self.sock)

    class Secure(http.client.HTTPSConnection):
        def connect(self) -> None:
            super().connect()
            line.opened(self.sock)

    class OpenPlain(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Plain, req)

    class OpenSecure(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Secure, req, context=self._context)

    return OpenPlain(), OpenSecure()


def _read(request: HttpRequest, timeout: float, line: _Line, out: queue.SimpleQueue) -> None:
    """Make the request and put what comes of it in `out`: the status and the headers, each piece
    of the body, then None at its end, or the error that ended it."""
    try:
        with transport_errors(timeout):
            outgoing = urllib.request.Request(
                request.url, data=request.body or None, headers=request.headers,
                method=request.method,
            )  # fmt: skip
            try:
                response = opener_for(request.url, *_handlers(line)).open(outgoing, timeout=timeout)
            except urllib.error.HTTPError as answered:
                # A status that is not 2xx is an answer. urllib hands it over as an error.
                response = answered
            with response:
                out.put((response.status, dict(response.headers.items())))
                size = 0
                while piece := response.read1(_PIECE):
                    size += len(piece)
                    if size > MOST_BYTES:
                        raise TransportError("network", f"the answer is over {MOST_BYTES} bytes")
                    out.put(piece)
                if getattr(response, "length", None):
                    raise TransportError("network", "the answer was cut off part way")
        out.put(None)
    except TransportError as failed:
        out.put(failed)
    except Exception as exc:  # noqa: BLE001 - whoever waits on `out` has to hear of it
        out.put(TransportError("network", f"the answer could not be read ({type(exc).__name__})"))


def default_stream(request: HttpRequest, timeout: float, stop: threading.Event) -> Stream:
    """Send one request with `urllib`, and give its answer as it arrives. `timeout` is for each
    wait: for the answer to begin, and then for each piece of it."""
    line, out = _Line(), queue.SimpleQueue()

    def next_one():
        while not stop.is_set():
            with suppress(queue.Empty):
                found = out.get(timeout=LOOKED_FOR)
                if isinstance(found, TransportError):
                    raise found
                return found
        raise Stopped

    def pieces() -> Iterator[bytes]:
        try:
            while (piece := next_one()) is not None:
                yield piece
        finally:
            line.shut()

    threading.Thread(target=_read, args=(request, timeout, line, out),
                     name="manuscript-guard-assistant", daemon=True).start()  # fmt: skip
    try:
        status, headers = next_one()
    except BaseException:
        line.shut()
        raise
    return Stream(status, headers, pieces())


def events(pieces: Iterable[bytes]) -> Iterator[str]:
    """The `data` of each event of a server's stream, as every provider here sends them: lines
    that begin with `data:`, one event ending at an empty line. The other fields say nothing the
    data does not, and a line that begins with a colon is only there to keep the connection
    open."""
    data: list[str] = []
    for line in _lines(pieces):
        if not line:
            if data:
                yield "\n".join(data)
            data = []
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
    # A server that closes without the last empty line has still said what it said.
    if data:
        yield "\n".join(data)


def _lines(pieces: Iterable[bytes]) -> Iterator[str]:
    held: list[bytes] = []
    for piece in pieces:
        first, *rest = piece.split(b"\n")
        held.append(first)
        for further in rest:
            yield _line(held)
            held = [further]
    if any(held):
        yield _line(held)


def _line(held: list[bytes]) -> str:
    return b"".join(held).removesuffix(b"\r").decode("utf-8", errors="replace")


__all__ = ["Stopped", "Stream", "StreamTransport", "default_stream", "events"]
