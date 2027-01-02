"""A model that runs on this computer, asked once, and nothing sent anywhere else meanwhile.

For the text of a paper that somebody else wrote and a journal sent (`confidential_read.py`), which
goes to no provider. Four things each keep it here, and each is tested with the others taken away:

1. The model is given by its name, and the address is the built-in Ollama's (`ollama.address`).
2. Ollama's own list has to say that the model runs here (`chosen`). What it does not say, or says
   in a way that cannot be read, is not taken for safe.
3. The request asks for the name with `:local` at its end. Ollama answers "not found" where that
   model is one it passes on, whatever the list said a moment before.
4. `nowhere_else` stops every connection that this process makes to another address.

What Ollama, or a program that stands at its address, does with the text is not seen from here.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import re
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from manuscript_guard import __version__
from manuscript_guard.contracts import ContractError
from manuscript_guard.panel import ollama
from manuscript_guard.panel.client import (
    HttpRequest,
    HttpResponse,
    TransportError,
    default_transport,
    scrub,
    words_of_error,
)
from manuscript_guard.panel.providers import LOOPBACK, PASSED_ON

#: The first Ollama that is asked. `truncate` and `shift` came shortly before it: an older one
#: passes over both without a word, cuts a long text and answers to what is left.
SINCE = (0, 13, 0)
_VERSION = re.compile(r"(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?![\d.])")

#: How long a model's answer may be, in tokens: some three times what is asked for, since a model
#: may reason although it is asked not to. Without an end, one can fill all it holds that way.
ANSWER = 8192
#: The first guess at how many tokens a text is: one for this many of its bytes, so that a
#: script of three bytes a character has one each. And what is added for the model's own marks.
_BYTES, _MARKS = 3, 512

#: What Ollama says of a text that is too long for the size it was asked to hold.
_OF_LENGTH = re.compile(r"length|context|long|exceed", re.IGNORECASE)

#: Why a model of the list cannot be used.
PASSED, NO_TEXT, UNSURE = "passed-on", "no-text", "not-said"
#: Why a reading that was begun gave nothing.
NOT_HERE, WENT_ON, TOO_LONG, CUT, CUT_SHORT, TIMEOUT, FAILED = (
    "not-here", "went-on", "too-long", "cut", "cut-short", "timeout", "failed",
)  # fmt: skip


class Failed(Exception):
    """The model was asked, and gave nothing that can be used. The message says why."""

    def __init__(self, why: str, said: str) -> None:
        super().__init__(said)
        self.why = why


@dataclass(frozen=True)
class Listed:
    """A model that Ollama lists. `why` is None where it runs here and writes text."""

    name: str
    digest: str | None
    why: str | None = None
    said: str | None = None


@dataclass(frozen=True)
class Models:
    """What the Ollama of this computer says of itself, each model by its whole name, or why none
    of them can be used (`silent`)."""

    version: str | None = None
    by_name: Mapping[str, Listed] = field(default_factory=dict)
    silent: str | None = None

    @property
    def listed(self) -> list[Listed]:
        """Its models, those that can be used first."""
        return sorted(self.by_name.values(), key=lambda one: (one.why is not None, one.name))


@dataclass(frozen=True)
class Chosen:
    """A model that runs here: its name as Ollama writes it, the digest of its files, how many
    tokens it holds at most, and the version of Ollama."""

    name: str
    digest: str
    holds: int
    version: str


# ------------------------------------------------------------------------------ what is there


def models() -> Models:
    """The models of this computer's Ollama. It is told nothing of a paper."""
    found = ollama.rows()
    if isinstance(found, str):
        return Models(silent=found)
    version = _version()
    if version is None or version[0] < SINCE:
        needed = ".".join(map(str, SINCE))
        what = f"this is Ollama {version[1]}" if version else "Ollama does not say its version"
        return Models(version[1] if version else None, silent=f"{what}, and {needed} or later is "
                      "needed: an older one cuts a long paper without saying so")  # fmt: skip
    return Models(version[1], {full: _listed(row) for full, row in found.items()})


def _version() -> tuple[tuple[int, ...], str] | None:
    said = ollama.asked("/api/version")
    written = said.get("version") if isinstance(said, dict) else None
    found = _VERSION.match(written) if isinstance(written, str) else None
    return (tuple(map(int, found.groups())), found[0]) if found else None


def _listed(row: ollama.Row) -> Listed:
    host = row.place.passed_to
    if host or row.name.lower().endswith(PASSED_ON):
        return Listed(row.name, row.digest, PASSED,
                      f"Ollama passes it on to {host or 'its own servers'}")  # fmt: skip
    if row.place.unknown or not row.digest:
        return Listed(row.name, row.digest, UNSURE, row.place.unknown or ollama.UNREADABLE)
    if row.writes is False:
        return Listed(row.name, row.digest, NO_TEXT, "it writes no text")
    return Listed(row.name, row.digest)


def chosen(name: str, said: Models) -> Chosen:
    """The model `name`, where Ollama said that it runs here (`models`). An error for any other."""
    if said.silent or said.version is None:
        raise ContractError(f"{said.silent}. Nothing was read")
    if name.lower().endswith(PASSED_ON):
        raise ContractError(f"{name} is named as Ollama names what it passes on to its own "
                            "servers. Nothing was read")  # fmt: skip
    one = ollama.row_of(name, said.by_name)
    if one is None:
        raise ContractError(f"{name} is no model that the Ollama of this computer lists. "
                            f"{_those(said)} Nothing was read")  # fmt: skip
    if one.why or one.digest is None:
        raise ContractError(f"{name} is not used: {one.said}. {_those(said)} Nothing was read")
    return Chosen(one.name, one.digest, _holds(one.name), said.version)


def _those(said: Models) -> str:
    here = [one.name for one in said.listed if one.why is None]
    return f"Those that run here: {', '.join(here)}." if here else "None of its models runs here."


def _holds(name: str) -> int:
    said = ollama.asked("/api/show", {"model": name})
    if isinstance(said, str):
        raise ContractError(f"{said} when it was asked how much {name} holds. Nothing was read")
    about = said.get("model_info")
    about = about if isinstance(about, dict) else {}
    size = about.get(f"{about.get('general.architecture')}.context_length")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ContractError(f"Ollama does not say how much {name} holds, so a paper it cut could "
                            "not be told from one it read. Nothing was read")  # fmt: skip
    return size


# --------------------------------------------------------------------------------- the question


def ask(model: Chosen, system: str, text: str, *, schema: Mapping[str, Any], words: int,
        minutes: float) -> str:  # fmt: skip
    """What `model` writes on `text`, read whole. `words` is how many words there are in it, which
    are never more than its tokens, and `minutes` how long it may take, however often it is asked.
    Raises `Failed`."""
    size, left = min(model.holds, _guess(system + text) + ANSWER), minutes * 60
    while True:
        if left <= 0:
            raise _too_slow(minutes)
        began = time.monotonic()
        response = _sent(_request(model, system, text, schema, size), minutes, left)
        left -= time.monotonic() - began
        full = _no_room(response)
        if size >= model.holds or not (full or response.status == 400):
            break
        size = min(model.holds, size * 2)  # it held the text and an answer apart: now both
    if response.status != 200:
        raise _refused(model, response)
    if full:
        raise Failed(TOO_LONG, f"the text leaves too little of the {model.holds} tokens that "
                     f"{model.name} holds for its answer. Name a model that holds more, or the "
                     "paper's file alone with --file")  # fmt: skip
    return _written(model, response, words)


def _guess(text: str) -> int:
    return len(text.encode("utf-8")) // _BYTES + _MARKS


def _request(model: Chosen, system: str, text: str, schema: Mapping[str, Any],
             size: int) -> HttpRequest:  # fmt: skip
    body = {
        "model": f"{model.name}:local",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
        "stream": False,
        "think": False,
        "truncate": False,
        "shift": False,
        "format": schema,
        "options": {"num_ctx": size, "num_predict": ANSWER},
    }
    return HttpRequest(
        f"{ollama.address()}/api/chat",
        {"User-Agent": f"manuscript-guard/{__version__}", "Content-Type": "application/json"},
        json.dumps(body).encode("utf-8"),
    )


def _sent(request: HttpRequest, minutes: float, left: float) -> HttpResponse:
    """The answer, where it comes in the seconds that are `left` of the `minutes`. It is waited for
    beside this thread, so that Ctrl-C is heard at once: on Windows a thread that waits for a
    connection hears nothing until something comes."""
    answers: list[HttpResponse] = []
    wrong: list[BaseException] = []

    def send() -> None:
        try:
            answers.append(default_transport(request, left))
        except BaseException as error:  # noqa: BLE001 - raised again below, on the caller's thread
            wrong.append(error)

    worker = threading.Thread(target=send, name="manuscript-guard-reads-here", daemon=True)
    worker.start()
    while worker.is_alive():
        worker.join(0.2)
    if not wrong:
        return answers[0]
    if not isinstance(wrong[0], TransportError):
        raise wrong[0]
    if wrong[0].kind == "timeout":
        raise _too_slow(minutes)
    raise Failed(FAILED, f"Ollama did not answer: {scrub(str(wrong[0]), None)}")


def _too_slow(minutes: float) -> Failed:
    return Failed(TIMEOUT, f"the model did not answer in {minutes:g} minutes. Give it longer with "
                  "--minutes, or name a smaller model")  # fmt: skip


def _refused(model: Chosen, response: HttpResponse) -> Failed:
    said = scrub(words_of_error(response), None)
    if response.status == 404:
        return Failed(NOT_HERE, f"Ollama says that {model.name} is no model that runs here: {said}")
    if response.status == 400 and _OF_LENGTH.search(said):
        return Failed(TOO_LONG, f"Ollama did not take the text, with all that {model.name} holds, "
                      f"{model.holds} tokens: {said}. No part of it was read in place of the "
                      "whole. Name a model that holds more, or the paper's file alone with "
                      "--file")  # fmt: skip
    return Failed(FAILED, f"Ollama answered {response.status}: {said}")


def _no_room(response: HttpResponse) -> bool:
    """Whether the window ended the answer before it was as long as one may be: the text had left it
    too little. Not where Ollama says that it passed the text on: that is not sent again."""
    said = _said(response) if response.status == 200 else {}
    wrote = _count(said, "eval_count")
    return (said.get("done_reason") == "length" and wrote is not None and wrote < ANSWER
            and not _passed_on(said))  # fmt: skip


def _said(response: HttpResponse) -> dict:
    try:
        said = json.loads(response.body)
    except (ValueError, RecursionError):
        said = None
    return said if isinstance(said, dict) else {}


def _passed_on(said: dict) -> bool:
    return bool(said.get("remote_host") or said.get("remote_model"))


def _written(model: Chosen, response: HttpResponse, words: int) -> str:
    said = _said(response)
    message = said.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str):
        raise Failed(FAILED, "what came back is not an answer of Ollama's")
    if _passed_on(said):
        host = scrub(str(said.get("remote_host") or "another computer"), None)
        raise Failed(WENT_ON, f"Ollama says that it passed the text on, to {host}, though it had "
                     f"said that {model.name} runs here. The answer was not kept, and the text was "
                     "sent")  # fmt: skip
    read = _count(said, "prompt_eval_count")
    if read is not None and read + (_count(said, "prompt_eval_cached_count") or 0) < words:
        raise Failed(CUT, f"the model read {read} tokens of a text of {words} words, so it did not "
                     "read all of it")  # fmt: skip
    if said.get("done_reason") == "length":
        raise Failed(CUT_SHORT, f"the model wrote {ANSWER} tokens and had not finished, as one "
                     "that reasons at length does. Name another model")  # fmt: skip
    return text


def _count(said: dict, name: str) -> int | None:
    count = said.get(name)
    return count if isinstance(count, int) and not isinstance(count, bool) else None


# ------------------------------------------------------------------- where a connection may go


class Elsewhere(BaseException):
    """Something in this process went to connect to another address. Not an `Exception`: what
    connects takes one of those for a network that does not answer, and goes on."""

    def __init__(self, at: str) -> None:
        super().__init__(f"this process went to connect to another address ({at}) while the paper "
                         "was read. It was stopped before anything was sent there")  # fmt: skip


#: What Python says before a socket is connected or sends a packet, and before the address of a
#: name is asked, which is a question to another computer: where in its arguments the address is.
_GOES = {"socket.connect": 1, "socket.sendto": 1, "socket.sendmsg": 1}
_LOOKS_UP = {"socket.getaddrinfo": 0, "socket.gethostbyname": 0, "socket.gethostbyaddr": 0}

_lock = threading.Lock()
_watching = 0
_hooked = False
_port: int | None = None
_stopped: list[Elsewhere] = []


@contextlib.contextmanager
def nowhere_else() -> Iterator[None]:
    """While it runs, nothing in this process connects to another address than the Ollama of this
    computer, on any thread. Where something went to, `Elsewhere` is raised there, and again at the
    end where it was caught on the way."""
    global _watching, _hooked, _port
    with _lock:
        if not _hooked:
            sys.addaudithook(_watch)  # it cannot be taken away again, and does nothing between
            _hooked = True
        if not _watching:
            _stopped.clear()
        _port = urlsplit(ollama.address()).port
        _watching += 1
    try:
        yield
    finally:
        with _lock:
            _watching -= 1
        if _stopped:
            raise _stopped[0]


def _watch(event: str, args: tuple[Any, ...]) -> None:
    if not _watching:
        return
    if event in _GOES:
        at = args[_GOES[event]]
        allowed = at is None or _is_ollama_s(at)  # None: a packet of a socket that is connected
    elif event in _LOOKS_UP:
        at = args[_LOOKS_UP[event]]
        allowed = at is None or _is_here(at)
    else:
        return
    if not allowed:
        stopped = Elsewhere(scrub(str(at[:2] if isinstance(at, tuple) else at), None))
        _stopped.append(stopped)
        raise stopped


def _is_ollama_s(at: object) -> bool:
    return isinstance(at, tuple) and len(at) >= 2 and at[1] == _port and _is_loopback(at[0])


def _is_here(host: object) -> bool:
    name = host.decode("ascii", "replace") if isinstance(host, bytes) else host
    return name in LOOPBACK or _is_loopback(name)


def _is_loopback(host: object) -> bool:
    """Whether a host is an address of this computer itself, as numbers: what `localhost` leads to
    is for the system to say, and it has been led elsewhere."""
    try:
        return ipaddress.ip_address(host).is_loopback if isinstance(host, str) else False
    except ValueError:
        return False


__all__ = ["ANSWER", "Chosen", "Elsewhere", "Failed", "Listed", "Models", "ask", "chosen", "models",
           "nowhere_else"]  # fmt: skip
