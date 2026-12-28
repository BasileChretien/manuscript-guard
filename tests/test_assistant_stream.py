"""The real transport of the app's assistant (E7), against a server on a loopback port.

The turn itself is `test_assistant_turn.py`'s, over a list. What only a connection can show is
here: words that arrive before the answer is over, a stop that shuts the connection under a
provider that is still writing, or has not begun to, and what is left on the disk, in the log and in
the printed output after a turn.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_model import KEY, SPEAKS, Says, as_sent  # noqa: E402
from test_assistant_turn import METHODS, SYSTEM, TOOLS, may_send  # noqa: E402

from manuscript_guard.panel.assistant import streaming, turn  # noqa: E402
from manuscript_guard.panel.assistant.shape import Answer  # noqa: E402
from manuscript_guard.panel.client import HttpRequest, TransportError  # noqa: E402

#: Longer than anything here takes on a busy machine. Nothing waits for it to pass.
SOON = 60.0


class Provider:
    """A server whose answer is a function of the handler and the number of the request."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, str], bytes]] = []
        self.answers: Callable[[BaseHTTPRequestHandler, int], None] = lambda _h, _n: None
        #: Set once a write failed or a read ended: the client is gone.
        self.left = threading.Event()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:  # noqa: N802 - http.server's name
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                provider.asked.append((self.path, dict(self.headers.items()), body))
                self.close_connection = True
                try:
                    provider.answers(self, len(provider.asked))
                except OSError:
                    provider.left.set()

            #: What a redirect that is followed becomes.
            do_GET = do_POST  # noqa: N815 - http.server's name

            def log_message(self, *_args: Any) -> None: ...

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()


@pytest.fixture
def provider() -> Iterator[Provider]:
    try:
        made = Provider()
    except OSError as refused:
        pytest.skip(f"no server can be opened here: {refused}")
    yield made
    made.server.shutdown()
    made.server.server_close()


def begins(handler: BaseHTTPRequestHandler, status: int = 200, **headers: str) -> None:
    handler.send_response(status)
    for name, value in {"Content-Type": "text/event-stream", "Connection": "close",
                        **headers}.items():  # fmt: skip
        handler.send_header(name, value)
    handler.end_headers()


def writes(handler: BaseHTTPRequestHandler, says: Says, number: int, speaks: str = "chat") -> None:
    begins(handler)
    for piece in as_sent(SPEAKS[speaks](says, number)):
        handler.wfile.write(piece)
        handler.wfile.flush()


def until_the_client_leaves(handler: BaseHTTPRequestHandler) -> None:
    """Writes as a model does that nobody listens to any more, until it is told."""
    ends = time.monotonic() + SOON
    while time.monotonic() < ends:
        handler.wfile.write(b'data: {"choices": [{"delta": {"content": "on "}}]}\n\n')
        handler.wfile.flush()
        time.sleep(0.02)


def talks(provider: Provider, **more: Any) -> tuple[turn.Conversation, Callable[..., turn.Ended]]:
    paper = {"review": {"providers": {"lab": {"base_url": provider.address, "key_env": "LAB_KEY"}}}}
    now = may_send("lab", paper=paper)
    conversation = turn.Conversation(now.root, now.model.provider, SYSTEM, TOOLS)

    def say(said: str | None = "What is wrong?", **given: Any) -> turn.Ended:
        return turn.take_turn(conversation, said, **{
            "now": now, "agreed": now.fingerprint, "key": KEY, "timeout": SOON,
            "run": lambda name, _given, _stop: Answer(f"{name} read"), **more, **given})

    return conversation, say


# --------------------------------------------------------------------------- over a connection


def test_the_words_are_told_before_the_answer_is_over(provider: Provider) -> None:
    heard = threading.Event()

    def answers(handler: BaseHTTPRequestHandler, _number: int) -> None:
        begins(handler)
        handler.wfile.write(b'data: {"choices": [{"delta": {"content": "First. "}}]}\n\n')
        handler.wfile.flush()
        # Not a word more until the first one was heard: a client that waits for the end would
        # never get there.
        assert heard.wait(SOON)
        handler.wfile.write(b'data: {"choices": [{"delta": {"content": "Second."}, '
                            b'"finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')  # fmt: skip

    provider.answers = answers
    told: list[Any] = []

    def tell(event: Any) -> None:
        told.append(event)
        heard.set()

    _conversation, say = talks(provider, tell=tell)
    assert say().how == "answered"
    assert [event.text for event in told if isinstance(event, turn.Words)] == ["First. ", "Second."]


def test_a_stop_shuts_the_connection_under_a_provider_that_writes(provider: Provider) -> None:
    stop = threading.Event()

    def answers(handler: BaseHTTPRequestHandler, number: int) -> None:
        if number > 1:
            return writes(handler, Says(["Yes?"]), number)
        begins(handler)
        return until_the_client_leaves(handler)

    provider.answers = answers
    _conversation, say = talks(provider, stop=stop, tell=lambda _event: stop.set())
    began = time.monotonic()
    assert say().how == "stopped" and time.monotonic() - began < SOON / 2
    assert provider.left.wait(SOON / 2), "the provider was left writing"
    assert say("Something else.", stop=threading.Event()).how == "answered"


def test_a_listener_that_fails_leaves_no_connection_open(provider: Provider) -> None:
    def answers(handler: BaseHTTPRequestHandler, number: int) -> None:
        if number > 1:
            return writes(handler, Says(["Yes."]), number)
        begins(handler)
        return until_the_client_leaves(handler)

    provider.answers = answers

    def tell(_event: Any) -> None:
        raise BrokenPipeError("the window was closed")

    _conversation, say = talks(provider)
    # The error is still held here, with every frame it went through.
    with pytest.raises(BrokenPipeError) as caught:
        say(tell=tell)
    assert provider.left.wait(SOON / 2), "the provider was left writing"
    assert caught.value and say(None).how == "answered"


def test_a_stop_before_the_answer_begins(provider: Provider) -> None:
    """A model that thinks for minutes has sent nothing yet, and is stopped all the same."""
    stop = threading.Event()

    def answers(handler: BaseHTTPRequestHandler, _number: int) -> None:
        stop.set()
        handler.connection.settimeout(SOON)
        # Reading gives nothing once the client has shut its end.
        if handler.connection.recv(1) == b"":
            provider.left.set()

    provider.answers = answers
    _conversation, say = talks(provider, stop=stop)
    began = time.monotonic()
    assert say().how == "stopped" and time.monotonic() - began < SOON / 2
    assert provider.left.wait(SOON / 2), "the connection was left open"


def test_the_key_is_in_no_file_no_log_and_no_output(
    provider: Provider, tmp_path: Path, monkeypatch, caplog, capfd
) -> None:
    for name in ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.chdir(tmp_path)
    caplog.set_level(logging.DEBUG)

    def answers(handler: BaseHTTPRequestHandler, number: int) -> None:
        if number == 1:
            writes(handler, Says([f"Your key is {KEY}. "], [METHODS]), number)
        elif number == 2:
            begins(handler, 401, **{"Content-Type": "application/json"})
            handler.wfile.write(json.dumps({"error": {"message": f"Bad key {KEY}"}}).encode())

    provider.answers = answers
    told: list[Any] = []
    conversation, say = talks(provider, tell=told.append)
    ended = say()
    assert ended.kind == "auth" and len(provider.asked) == 2
    assert all(headers["Authorization"] == f"Bearer {KEY}" for _path, headers, _b in provider.asked)
    printed = capfd.readouterr()
    said = [repr(ended), repr(told), repr(conversation), repr(conversation.history), caplog.text,
            printed.out, printed.err, *(body.decode() for _path, _headers, body in provider.asked)]
    said += [path.read_text("utf-8", "replace") for path in tmp_path.rglob("*") if path.is_file()]
    left = "\n".join(said)
    assert not [at for at in range(len(KEY) - 11) if KEY[at : at + 12] in left]


# -------------------------------------------------------------------------------- the transport


def asks(provider: Provider, stop: threading.Event | None = None, timeout: float = SOON
         ) -> streaming.Stream:  # fmt: skip
    request = HttpRequest(f"{provider.address}/chat/completions", {"X-Key": KEY}, b"{}")
    return streaming.default_stream(request, timeout, stop or threading.Event())


@pytest.mark.parametrize("status", [302, 307])
def test_a_redirect_is_an_answer_and_is_not_followed(provider: Provider, status: int) -> None:
    """urllib follows a 302 with all its headers, the key among them."""
    provider.answers = lambda handler, _n: begins(handler, status, Location=provider.address + "/2")
    found = asks(provider)
    assert found.status == status and list(found.pieces) == [] and len(provider.asked) == 1
    provider.asked.clear()
    ended = talks(provider)[1]()
    assert ended.kind == "rejected" and "redirect" in ended.why and len(provider.asked) == 1


def test_a_request_to_this_machine_goes_through_no_proxy(provider: Provider, monkeypatch) -> None:
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    provider.answers = lambda handler, number: writes(handler, Says(["Yes."]), number)
    assert asks(provider).status == 200


@pytest.mark.parametrize("chunked", [False, True])
def test_an_answer_cut_off_part_way_is_not_the_whole_of_one(
    provider: Provider, chunked: bool
) -> None:
    def answers(handler: BaseHTTPRequestHandler, _number: int) -> None:
        begins(handler, **({"Transfer-Encoding": "chunked"} if chunked
                           else {"Content-Length": "500"}))  # fmt: skip
        handler.wfile.write(b"10\r\ndata: one" if chunked else b"data: one\n\n")

    provider.answers = answers
    with pytest.raises(TransportError) as caught:
        list(asks(provider).pieces)
    assert caught.value.kind == "network"


def test_a_provider_that_goes_quiet_times_out(provider: Provider) -> None:
    done = threading.Event()

    def answers(handler: BaseHTTPRequestHandler, _number: int) -> None:
        begins(handler)
        handler.wfile.write(b"data: one\n\n")
        handler.wfile.flush()
        done.wait(SOON)

    provider.answers = answers
    pieces = iter(asks(provider, timeout=3.0).pieces)
    assert next(pieces) == b"data: one\n\n"
    with pytest.raises(TransportError) as caught:
        next(pieces)
    done.set()
    assert caught.value.kind == "timeout"


def test_nobody_at_the_address_is_said(provider: Provider) -> None:
    conversation, say = talks(provider)
    provider.server.shutdown()
    provider.server.server_close()
    ended = say(timeout=5.0)
    assert ended.how == "failed" and ended.kind in ("network", "timeout")
    assert conversation.waits


def test_an_answer_has_a_limit(provider: Provider, monkeypatch) -> None:
    monkeypatch.setattr(streaming, "MOST_BYTES", 1000)
    provider.answers = lambda handler, number: writes(handler, Says(["word "] * 100), number)
    with pytest.raises(TransportError, match="over 1000 bytes"):
        list(asks(provider).pieces)


def test_an_answer_no_longer_read_is_shut(provider: Provider) -> None:
    def answers(handler: BaseHTTPRequestHandler, _number: int) -> None:
        begins(handler)
        until_the_client_leaves(handler)

    provider.answers = answers
    found = asks(provider)
    next(iter(found.pieces))
    found.close()
    assert provider.left.wait(SOON / 2)


# ------------------------------------------------------------------------ the events of a stream


SENT = (": OPENROUTER PROCESSING\n\n"
        "event: one\ndata: {\"a\": \"é\"}\n\n\r\ndata: two\r\ndata:lines\r\n\r\n"
        "id: 3\nretry: 10\n\ndata: [DONE]")  # fmt: skip


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, 11, 1000])
def test_the_events_are_the_same_however_the_bytes_arrive(size: int) -> None:
    sent = SENT.encode()
    pieces = [sent[at : at + size] for at in range(0, len(sent), size)]
    assert list(streaming.events(pieces)) == ['{"a": "é"}', "two\nlines", "[DONE]"]


def test_bytes_that_are_no_text_do_not_break_the_reading() -> None:
    assert list(streaming.events([b"data: \xff\xfe\n\n", b"\n\n"])) == ["\ufffd\ufffd"]
