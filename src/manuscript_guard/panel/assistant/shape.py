"""What the three APIs a provider can speak have in common: a tool, a call of one, and a reply.

A model that uses tools is asked in one of three shapes: the chat API OpenAI defined, which most
providers and Ollama speak (`chat`), OpenAI's own newer one, which its current models need for tools
(`responses`), and Anthropic's (`messages`). Each module writes a request in its shape and reads the
answer as it streams, and the conversation above them sees one kind of reply.

What came from a provider goes back to it as it came, with the reasoning it signed: several refuse
the next request otherwise. So a conversation is kept in the shape of its provider.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from manuscript_guard.panel.assistant.agreement import KINDS, LETTER
from manuscript_guard.panel.providers import Model

#: What every provider takes as a tool's name: OpenAI's 64 characters, and Moonshot's first one.
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
#: What goes back in the place of a name that is none of these, which a model can make up.
UNKNOWN = "unknown_tool"
#: How deep a value is read that goes back. No tool's schema comes near it.
DEEPEST = 64

#: How a reply ended.
ANSWERED, TOOLS, CUT_SHORT, DECLINED = "answered", "tools", "cut-short", "declined"


@dataclass(frozen=True)
class Tool:
    """A tool as the model is told of it. `gives` are the kinds of things its answer can hold, by
    their names in `agreement.KINDS`, and the journal's letter: it is run only where the person
    said yes to each, but for those it `can_leave_out`. It is told what they said yes to, and
    leaves the rest of these out of its answer."""

    name: str
    description: str
    #: A JSON Schema of what it is given: an object.
    schema: Mapping[str, Any]
    gives: Collection[str] = frozenset()
    can_leave_out: Collection[str] = frozenset()

    def __post_init__(self) -> None:
        if not NAME.fullmatch(self.name):
            raise ValueError(f"{self.name!r} is no tool's name for every provider")
        if self.schema.get("type") != "object":
            raise ValueError(f"the schema of {self.name} is not an object's")
        unknown = set(self.gives) - {*KINDS, LETTER}
        if unknown:
            raise ValueError(f"{self.name} gives what nobody is asked about: {sorted(unknown)}")
        if set(self.can_leave_out) - set(self.gives):
            raise ValueError(f"{self.name} leaves out what it does not give")


@dataclass(frozen=True)
class Answer:
    """What a tool answers: the text the model is given, whether it is that it failed, and a short
    line for the person."""

    text: str
    failed: bool = False
    shown: str = ""


@dataclass(frozen=True)
class Call:
    """A tool the model asks for. `given` is None where what it wrote is no JSON object."""

    id: str
    name: str
    given: dict[str, Any] | None


@dataclass(frozen=True)
class Reply:
    """One finished answer of a provider."""

    #: One of the four above, or None where it stopped for a reason that is none of them.
    end: str | None
    #: The provider's own word for it.
    said: str
    calls: tuple[Call, ...]
    #: What goes back to the provider of it, as it came.
    back: tuple[dict[str, Any], ...] = field(repr=False)
    #: Tokens, as the provider counts them, and None where it does not.
    sent: int | None = None
    received: int | None = None


class ProviderSaid(Exception):
    """The provider ended its answer with an error, in its own words. `busy` where it says that it
    is overloaded."""

    def __init__(self, said: str, *, busy: bool = False) -> None:
        super().__init__(said)
        self.busy = busy


class NotAsDocumented(Exception):
    """What came is not what the provider documents, and why."""


class Reader(Protocol):
    """Reads one answer, an event at a time."""

    def take(self, event: dict[str, Any]) -> str:
        """What the event says to the person, which is often nothing."""

    def reply(self) -> Reply:
        """The whole of it, once it ended. Raises `NotAsDocumented` where it did not end."""


class Shape(Protocol):
    """How a provider is asked. `history` is what `person`, `answers`, `closing` and `Reply.back`
    gave, in order."""

    path: str

    def body(self, model: Model, system: str, tools: Sequence[Tool],
             history: Sequence[dict[str, Any]]) -> dict[str, Any]: ...  # fmt: skip

    def reader(self) -> Reader: ...

    def person(self, text: str) -> dict[str, Any]: ...

    def answers(self, answered: Sequence[tuple[Call, Answer]]) -> list[dict[str, Any]]: ...

    def closing(self, text: str) -> dict[str, Any]: ...


def named(name: str) -> str:
    """The name of a tool that was asked for, as it goes back. One that no provider takes would
    have every later request refused."""
    return name if NAME.fullmatch(name) else UNKNOWN


def given(written: str) -> dict[str, Any] | None:
    """What a model gives a tool, from the JSON it wrote: nothing at all is an empty object. None
    also for what Python reads and a provider would not take back: NaN, a number too large, half a
    character."""
    if not written.strip():
        return {}
    try:
        read = json.loads(written)
        json.dumps(read, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        return None
    return read if isinstance(read, dict) and not too_deep(read) else None


def too_deep(value: object) -> bool:
    """Whether `value` holds others more than `DEEPEST` deep, looked at without going down it."""
    level = [value]
    for _ in range(DEEPEST):
        level = [inner for one in level if isinstance(one, dict | list)
                 for inner in (one.values() if isinstance(one, dict) else one)]  # fmt: skip
        if not level:
            return False
    return True


def count(usage: object, *names: str) -> int | None:
    """The sum of these counts of a provider's `usage`, and None where it has none of them."""
    found = [usage.get(name) for name in names] if isinstance(usage, dict) else []
    counts = [n for n in found if isinstance(n, int) and not isinstance(n, bool) and n >= 0]
    return sum(counts) if counts else None


def text(value: object) -> str:
    return value if isinstance(value, str) else ""


def error_said(error: object) -> str:
    """The words of an error, wherever a provider puts them."""
    if isinstance(error, dict):
        found = [error.get(name) for name in ("message", "detail", "code", "type")]
        return next((one for one in found if isinstance(one, str) and one.strip()), "an error")
    return error if isinstance(error, str) and error.strip() else "an error"


__all__ = [
    "ANSWERED",
    "CUT_SHORT",
    "DECLINED",
    "NAME",
    "TOOLS",
    "Answer",
    "Call",
    "NotAsDocumented",
    "ProviderSaid",
    "Reader",
    "Reply",
    "Shape",
    "Tool",
    "count",
    "error_said",
    "given",
    "named",
    "text",
    "too_deep",
]
