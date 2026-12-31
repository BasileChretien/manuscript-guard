"""One request of a conversation, and its whole reply, told as it comes.

A model is never asked twice because an answer broke off: it may have been billed, and the person
saw a part of it. Only where a provider says that it is busy, before it answers, is it asked again,
as the panel does (`panel.client`).
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard import confidential
from manuscript_guard.panel import client
from manuscript_guard.panel.assistant.shape import (
    NotAsDocumented,
    ProviderSaid,
    Reply,
    Shape,
    Tool,
    too_deep,
)
from manuscript_guard.panel.assistant.streaming import Stopped, Stream, StreamTransport, events
from manuscript_guard.panel.assistant.without_key import WithoutKey
from manuscript_guard.panel.client import HttpRequest, HttpResponse, TransportError
from manuscript_guard.panel.providers import Model

NO_TOOLS = "no-tools"
#: What a provider says of a model that cannot use tools: it names them, and says so in one of these
#: ways (Ollama, OpenRouter, Mistral and DeepSeek each have their own; vLLM and llama.cpp name the
#: option they were started without).
_OF_TOOLS = re.compile(r"\btools?\b|\bfunction[ -]call", re.IGNORECASE)
_CANNOT = re.compile(
    r"not support|unsupported|(?:not|n't) (?:enabled|available|support)|no endpoints? found|"
    r"requires --",
    re.IGNORECASE,
)
#: A tool that a provider finds badly described is not a model that has none.
_A_SCHEMA = re.compile(r"schema|parameter|propert", re.IGNORECASE)


class Failed(Exception):
    """A request that gave no whole reply: `kind` says why in a word a caller can branch on, one of
    `auth`, `busy`, `network`, `no-tools`, `rejected`, `timeout` or `unreadable`. What a turn is
    given to call can raise one of its own, which ends it the same way: `serve` does, with
    `record`."""

    def __init__(self, kind: str, why: str) -> None:
        super().__init__(why)
        self.kind = kind


def _whole(stream: Stream) -> Iterator[str]:
    yield b"".join(stream.pieces).decode("utf-8", errors="replace")


def _event(data: str) -> dict[str, Any]:
    try:
        event = json.loads(data)
    except (ValueError, RecursionError):
        raise NotAsDocumented("a part of it is not JSON") from None
    if not isinstance(event, dict):
        raise NotAsDocumented("a part of it is no object")
    if too_deep(event):
        raise NotAsDocumented("a part of it is nested too deep")
    return event


def _who(event: dict[str, Any]) -> str:
    """The model that answers, as its provider names it: beside the words in the chat API, and in
    the message or the response an event tells of in the two others. Empty where it does not."""
    named = [event, event.get("message"), event.get("response")]
    return next((one["model"] for one in named
                 if isinstance(one, dict) and isinstance(one.get("model"), str)), "")  # fmt: skip


def says_no_tools(said: str) -> bool:
    return bool(_OF_TOOLS.search(said) and _CANNOT.search(said) and not _A_SCHEMA.search(said))


@dataclass(frozen=True)
class Asking:
    """What every request of a turn has in common. `of` are the folders the tools read, and nothing
    is sent once one is somebody else's paper. `told` is given the model's words as they come,
    and `answered`, once an answer and before any word of it, the model that gives it. Both are
    already without the key."""

    model: Model
    shape: Shape
    system: str
    tools: Sequence[Tool]
    told: Callable[[str], None]
    answered: Callable[[str], None]
    stop: threading.Event
    transport: StreamTransport
    timeout: float
    of: tuple[Path, ...]
    key: str | None = field(default=None, repr=False)

    def once(self, history: Sequence[dict[str, Any]]) -> Reply:
        """Raises `Failed`, and `Stopped` where the person stopped it."""
        body = self.shape.body(self.model, self.system, self.tools, history)
        reader, words = self.shape.reader(), WithoutKey(self.key)
        who, known = "", False
        try:
            # Closed whatever happens to what is told of it, and the connection with it.
            with closing(self._events(self._opened(body))) as events_:
                for event in events_:
                    who, said = who or _who(event), reader.take(event)
                    if said and not known:
                        known = True
                        self.answered(words.out_of(who))
                    self._tell(words.take(said))
            reply = reader.reply()
            if not known:
                self.answered(words.out_of(who))
            return reply
        except TransportError as failed:
            raise self._unreached(failed) from None
        except NotAsDocumented as why:
            raise Failed("unreadable", f"{self._name} answered, but not in the documented shape: "
                                       f"{self._fit(str(why))}") from None  # fmt: skip
        except ProviderSaid as said:
            kind = "busy" if said.busy else NO_TOOLS if says_no_tools(str(said)) else "rejected"
            raise Failed(kind, f"{self._name} stopped with an error: "
                               f"{self._fit(str(said))}") from None  # fmt: skip
        finally:
            self._tell(words.rest())

    @property
    def _name(self) -> str:
        return self.model.provider.name

    def _fit(self, said: str) -> str:
        return client.scrub(said, self.key)

    def _tell(self, words: str) -> None:
        if words:
            self.told(words)

    def _opened(self, body: dict[str, Any]) -> Stream:
        """The answer to a request, once it is one to read."""
        request = HttpRequest(
            self.model.provider.base_url + self.shape.path,
            client.headers_for(self.model.provider, self.key),
            json.dumps(body, ensure_ascii=False).encode("utf-8", errors="replace"),
        )
        for left in range(client.RETRIES, -1, -1):
            if self.stop.is_set():
                raise Stopped
            try:
                confidential.stop_if_marked(self.of)
            except confidential.Confidential as stopped:
                raise Failed("confidential", f"{stopped}, and {self._name} was not "
                             "asked") from None  # fmt: skip
            stream = self.transport(request, self.timeout, self.stop)
            if 200 <= stream.status < 300:
                return stream
            answer = HttpResponse(stream.status, stream.headers, b"".join(stream.pieces))
            stream.close()
            if answer.status not in client.BUSY:
                raise self._refused(answer)
            if left and self.stop.wait(client.asked_to_wait(answer)):
                raise Stopped
        raise Failed("busy", f"{self._name} was rate-limited or overloaded (HTTP {answer.status}) "
                             f"on {client.RETRIES + 1} attempts")  # fmt: skip

    def _events(self, stream: Stream) -> Iterator[dict[str, Any]]:
        """Each event of an answer, up to the one that says it is over."""
        kind = next((v for k, v in stream.headers.items() if k.lower() == "content-type"), "")
        try:
            # A server that does not stream answers with one document.
            for data in _whole(stream) if "application/json" in kind.lower() else events(
                    stream.pieces):  # fmt: skip
                if self.stop.is_set():
                    raise Stopped
                if data.strip() == "[DONE]":
                    return
                if data.strip():
                    yield _event(data)
        finally:
            stream.close()

    def _refused(self, answer: HttpResponse) -> Failed:
        said = client.words_of_error(answer)
        if answer.status in (401, 403):
            # Our words: a provider's own for a bad key can quote part of it.
            held = "the key it was given" if self.key else "a request with no key"
            return Failed("auth", f"{self._name} refused {held} (HTTP {answer.status}) for "
                                  f"{self.model.name}")  # fmt: skip
        refused = client.refuse_status(self.model, answer, self.key)
        if says_no_tools(said):
            return Failed(NO_TOOLS, f"{self._name} answered: {self._fit(said)}")
        return Failed(refused.kind, str(refused))

    def _unreached(self, failed: TransportError) -> Failed:
        where, why = f"{self._name} ({self.model.provider.host})", self._fit(str(failed))
        if failed.kind == "timeout":
            return Failed("timeout", f"{where}: {why}. Not asked again: the request may have run "
                                     "and been billed")  # fmt: skip
        return Failed("network", f"the connection to {where} failed: {why}")


__all__ = ["NO_TOOLS", "Asking", "Failed", "says_no_tools"]
