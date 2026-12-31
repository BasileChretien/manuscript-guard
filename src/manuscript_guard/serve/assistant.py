"""The app's assistant, as `serve` gives it: a conversation with a model about one paper.

    assistant/ask         what the person is asked before anything is sent, and its fingerprint
    assistant/ask-letter  the same for the journal's letter of one round
    assistant/begin       a conversation, with a provider something may go to
    assistant/turn        one turn of it: what the person says, their yes, and the key
    assistant/stop        ends the turn under way, which is then answered `stopped`
    assistant/end         ends the conversation, with its turn, and forgets it

What a turn does is told as it comes, by the notification `assistant/event`
(`assistant-event.schema.json`), and its answer says how it ended (`assistant-turn.schema.json`).

What it writes has requests of its own (`assistant_writes`): the changes a person takes.

**A conversation is held in memory**, here, until it is ended or `serve` ends: no word of it is
written, in the paper or elsewhere. That it took place is, in the paper, with the models that
answered (`ai_use_record`). **The key** is one the request gives, for the provider's own
address, and is let go with the turn. The environment's is not used, since nobody was asked. **The
yes** is worked out again for each turn, from what `paper.yaml` says then (`panel.assistant`).

A turn waits for a provider and for the paper's commands, so it runs in a thread, and `serve`
answers other requests meanwhile. Its tools run as jobs do, one command at a time in a paper
(`assistant_tools`): a turn itself holds nothing, and the person's own command goes between two.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams
from pygls.server import JsonRPCServer

from manuscript_guard import confidential
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.contracts.project import Project
from manuscript_guard.job_keys import Keys
from manuscript_guard.panel.assistant import as_data, streaming
from manuscript_guard.panel.assistant.agreement import agreement, letter_agreement
from manuscript_guard.panel.assistant.streaming import StreamTransport
from manuscript_guard.panel.assistant.turn import (
    STEPS,
    Conversation,
    Counted,
    Event,
    ToolAnswered,
    ToolAsked,
    Words,
    take_turn,
)
from manuscript_guard.panel.providers import ConfigError
from manuscript_guard.said import made_of
from manuscript_guard.serve import assistant_tools, assistant_writes, jobs, suggested
from manuscript_guard.serve.assistant_writes import Recorded, Writes, Written
from manuscript_guard.serve.declared import ACT, SENDS, Effect
from manuscript_guard.serve.threads import in_thread

ASK = "assistant/ask"
ASK_LETTER = "assistant/ask-letter"
BEGIN = "assistant/begin"
TURN = "assistant/turn"
STOP = "assistant/stop"
END = "assistant/end"
#: The last is a reviewer's wordings: what it offers is answered as a change of the assistant's.
REQUESTS = (ASK, ASK_LETTER, BEGIN, TURN, STOP, END, *assistant_writes.REQUESTS, suggested.OFFER)
#: The notification that says what a turn does.
EVENT = "assistant/event"
SCHEMAS = ("assistant-sending", "assistant-letter", "assistant-event", "assistant-turn",
           *assistant_writes.SCHEMAS, suggested.SCHEMA)  # fmt: skip

#: Sends one event of a turn to the front end. It is called on the server's loop.
Notify = Callable[[dict[str, Any]], None]


def described() -> dict[str, Any]:
    """The assistant's part of the capabilities document."""
    titles = assistant_tools.titles()
    sends = Effect(
        SENDS, "sends what the person says, and what the model reads of the paper through the "
        "assistant's tools, to the provider of the model they chose, once they have agreed to it "
        f"({ASK})", yes="agreed", keys=True)  # fmt: skip
    takes = Effect(
        ACT, "puts a change the model proposed in the paper's text, as the person took it, and "
        f"records it ({assistant_writes.ACCEPT}). Only that person can take it.")  # fmt: skip
    return {
        "requests": list(REQUESTS),
        "event": EVENT,
        "steps": STEPS,
        "tools": [{"name": tool.name, "title": titles[tool.name], "gives": sorted(tool.gives)}
                  for tool in assistant_tools.offered()],
        "effects": [sends.as_json(), takes.as_json()],
        "schemas": [f"{name}.schema.json" for name in SCHEMAS],
    }  # fmt: skip


# ------------------------------------------------------------------- reading a request


def _object(params: Any, request: str) -> Mapping[str, Any]:
    if not isinstance(params, dict):
        raise JsonRpcInvalidParams(f"{request} takes an object")
    return params


def _text(params: Mapping[str, Any], request: str, name: str) -> str:
    given = params.get(name)
    if not isinstance(given, str) or not given:
        raise JsonRpcInvalidParams(f"{request} takes `{name}`, a text")
    return given


def _text_or_none(params: Mapping[str, Any], name: str) -> str | None:
    given = params.get(name)
    if given is not None and not isinstance(given, str):
        raise JsonRpcInvalidParams(f"`{name}` is a text or null")
    return given


def _number(params: Any, name: str = "round") -> int:
    given = params.get(name)
    if isinstance(given, bool) or not isinstance(given, int):
        raise JsonRpcInvalidParams(f"`{name}` is the number of a round")
    return given


def _left_out(params: Mapping[str, Any]) -> tuple[str, ...]:
    given = params.get("leave_out")
    if given is None:
        return ()
    if not isinstance(given, list) or not all(isinstance(one, str) for one in given):
        raise JsonRpcInvalidParams("`leave_out` is a list of kinds")
    return tuple(given)


def _letters(params: Mapping[str, Any]) -> tuple[tuple[int, str | None], ...]:
    given = params.get("letters")
    if given is None:
        return ()
    if not isinstance(given, list) or not all(isinstance(one, dict) for one in given):
        raise JsonRpcInvalidParams("`letters` is a list, each {round, agreed}")
    return tuple((_number(one), _text_or_none(one, "agreed")) for one in given)


@dataclass(frozen=True)
class _Asked:
    """What a turn was given."""

    model: str
    leave_out: tuple[str, ...]
    #: None goes on where the last turn ended.
    said: str | None = field(repr=False)
    agreed: str | None
    letters: tuple[tuple[int, str | None], ...]
    keys: Keys

    @classmethod
    def of(cls, params: Mapping[str, Any]) -> _Asked:
        return cls(_text(params, TURN, "model"), _left_out(params), _text_or_none(params, "said"),
                   _text_or_none(params, "agreed"), _letters(params),
                   jobs.keys_of(params.get("keys")))  # fmt: skip


async def _away(work: Callable[[], Any], stop: Callable[[], None] | None = None) -> Any:
    """What `work` returns, done in a thread. What is wrong with the paper, or with what the
    request names in it, is said as what is wrong with the request."""
    try:
        return await in_thread(work, stop=stop)
    except (ContractError, ConfigError, ValueError) as why:
        raise JsonRpcInvalidParams(str(why)) from None


def _project(root: Path) -> Project:
    """The paper a request is about. Each request that could end in something being sent comes
    here, and none goes on where the folder is somebody else's paper, or could not be looked at
    for its mark."""
    theirs = confidential.marked(root)
    if theirs is not None:
        raise jobs.Refused(f"{theirs}. No assistant reads it, whatever model is named",
                           jobs.CONFIDENTIAL, {"why": "confidential",
                                               "folder": str(theirs.folder)})  # fmt: skip
    project, _report = load_project(root)
    return project


# ------------------------------------------------------------------- the conversations


@dataclass
class _Talk:
    """One conversation, and the turn under way in it. All of it is changed on the loop alone, but
    for the conversation, which is its turn's."""

    conversation: Conversation
    record: Recorded
    #: The request of the turn under way, how to stop it, and what is set once it has ended.
    asking: Any = None
    stops: Callable[[], None] | None = None
    ended: asyncio.Event = field(default_factory=asyncio.Event)

    def stop(self) -> None:
        if self.stops is not None:
            self.stops()


class Assistant:
    """The conversations of one `serve`. `writes` is how it is alone with a paper's text, and
    `transport` what reaches a provider: a test gives its own."""

    def __init__(self, writes: Writes, transport: StreamTransport | None = None) -> None:
        self._transport = transport
        self.written = Written(writes)
        self._talks: dict[str, _Talk] = {}

    async def ask(self, params: Any) -> dict[str, Any]:
        params = _object(params, ASK)
        model, leave_out = _text(params, ASK, "model"), _left_out(params)
        where = await jobs.found(jobs.folder_of(params.get("folder")))
        return await _away(lambda: json.loads(as_data.sending(
            agreement(_project(where.paper), model, leave_out=leave_out))))  # fmt: skip

    async def ask_letter(self, params: Any) -> dict[str, Any]:
        params = _object(params, ASK_LETTER)
        model, number = _text(params, ASK_LETTER, "model"), _number(params)
        where = await jobs.found(jobs.folder_of(params.get("folder")))
        return await _away(lambda: json.loads(as_data.letter(
            letter_agreement(_project(where.paper), model, number))))  # fmt: skip

    async def begin(self, params: Any) -> dict[str, Any]:
        params = _object(params, BEGIN)
        model = _text(params, BEGIN, "model")
        where = await jobs.found(jobs.folder_of(params.get("folder")))
        conversation = await _away(partial(_begun, where.paper, model))
        name = secrets.token_hex(16)
        self._talks[name] = _Talk(conversation, Recorded(conversation.root))
        return {"conversation": name}

    async def turn(self, params: Any, asking: Any, notify: Notify) -> dict[str, Any]:
        params = _object(params, TURN)
        name, talk = self._of(params, TURN)
        asked = _Asked.of(params)
        if talk.stops is not None:
            raise jobs.Refused("a turn is under way in this conversation", jobs.BUSY,
                               {"id": talk.asking, "conversation": name})  # fmt: skip
        stop, turn = threading.Event(), _Turn(asyncio.get_running_loop(), notify)
        root = talk.conversation.root
        runner = assistant_tools.Runner(root, turn.loop, asked.model, waits=turn.waits,
                                        begins=turn.begins, proposes=partial(
                                            self.written.propose, root, talk.record))  # fmt: skip

        def stops() -> None:
            stop.set()
            runner.stop()

        talk.asking, talk.stops = asking, stops
        talk.ended.clear()
        try:
            return await _away(partial(self._take, talk, asked, runner, turn, stop), stops)
        finally:
            talk.asking = talk.stops = None
            talk.ended.set()

    def _take(self, talk: _Talk, asked: _Asked, runner: assistant_tools.Runner, turn: _Turn,
              stop: threading.Event) -> dict[str, Any]:  # fmt: skip
        """The turn, on its thread."""
        conversation, record = talk.conversation, talk.record
        project = _project(conversation.root)
        now = agreement(project, asked.model, leave_out=asked.leave_out)
        letters = [(letter_agreement(project, asked.model, number), agreed)
                   for number, agreed in asked.letters]  # fmt: skip
        provider = now.model.provider
        key = asked.keys.at(provider.key_env, provider.base_url) if provider.key_env else None
        ended = take_turn(conversation, asked.said, now=now, agreed=asked.agreed, letters=letters,
                          run=runner, key=key, tell=turn.tell, stop=stop,
                          answered=partial(record.answers, now.model),
                          transport=record.before(self._transport or streaming.default_stream,
                                                  now.model))  # fmt: skip
        return {**asdict(ended), "waits": conversation.waits}

    def stop(self, params: Any) -> None:
        self._of(_object(params, STOP), STOP)[1].stop()

    async def end(self, params: Any) -> None:
        name, talk = self._of(_object(params, END), END)
        del self._talks[name]
        if talk.stops is not None:
            talk.stop()
            await talk.ended.wait()
        self.written.forget(talk.record)

    def _of(self, params: Mapping[str, Any], request: str) -> tuple[str, _Talk]:
        name = _text(params, request, "conversation")
        if name not in self._talks:
            raise JsonRpcInvalidParams("there is no conversation of that name: it was ended, or "
                                       "the engine was started again")  # fmt: skip
        return name, self._talks[name]


def _begun(paper: Path, model: str) -> Conversation:
    now = agreement(_project(paper), model)
    if now.stops:
        raise ValueError(" ".join(now.stops))
    return Conversation(now.root, now.model, assistant_tools.instructions(),
                        assistant_tools.offered())  # fmt: skip


class _Turn:
    """Tells the front end what a turn does. `tell` is called on the turn's thread, and `waits`
    and `begins`, which are of the tool it asked for last, on the loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, notify: Notify) -> None:
        self.loop = loop
        self._notify = notify
        self._call = ""

    def tell(self, event: Event) -> None:
        if isinstance(event, ToolAsked):
            self._call = event.id
        with contextlib.suppress(RuntimeError):  # `serve` has ended meanwhile
            self.loop.call_soon_threadsafe(self._notify, _as_data(event))

    def waits(self, command: str) -> None:
        self._notify({"event": "tool-waits", "call": self._call, "command": command})

    def begins(self) -> None:
        self._notify({"event": "tool-begins", "call": self._call})


def _as_data(event: Event) -> dict[str, Any]:
    match event:
        case Words(text):
            return {"event": "words", "text": text}
        case ToolAsked(call, name, given):
            return {"event": "tool-asked", "call": call, "tool": name,
                    "given": None if given is None else dict(given)}  # fmt: skip
        case ToolAnswered(call, name, answer):
            line, found = getattr(answer, "line", ""), getattr(answer, "found", ())
            proposal = getattr(answer, "proposal", None)
            return {"event": "tool-answered", "call": call, "tool": name, "failed": answer.failed,
                    "line": {"text": str(line), "said": made_of(line)} if line else None,
                    "text": answer.text, "found": list(found),
                    "proposal": None if proposal is None else proposal.as_data()}  # fmt: skip
        case Counted(sent, received):
            return {"event": "counted", "sent": sent, "received": received}


def answer(server: JsonRPCServer, writes: Writes, transport: StreamTransport | None = None
           ) -> None:  # fmt: skip
    """Has `server` answer the assistant's requests."""
    assistant = Assistant(writes, transport)

    @server.feature(ASK)
    async def _ask(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.ask(params)

    @server.feature(ASK_LETTER)
    async def _ask_letter(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.ask_letter(params)

    @server.feature(BEGIN)
    async def _begin(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.begin(params)

    @server.feature(TURN)
    async def _turn(ls: JsonRPCServer, params: Any) -> dict[str, Any]:
        asking = ls.protocol.msg_id
        name = params.get("conversation") if isinstance(params, dict) else None

        def notify(event: dict[str, Any]) -> None:
            ls.protocol.notify(EVENT, {"id": asking, "conversation": name, **event})

        return await assistant.turn(params, asking, notify)

    @server.feature(STOP)
    def _stop(_server: JsonRPCServer, params: Any) -> None:
        assistant.stop(params)

    @server.feature(END)
    async def _end(_server: JsonRPCServer, params: Any) -> None:
        await assistant.end(params)

    @server.feature(assistant_writes.ACCEPT)
    async def _accept(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.written.accept(params)

    @server.feature(assistant_writes.REFUSE)
    async def _refuse(_server: JsonRPCServer, params: Any) -> None:
        await assistant.written.refuse(params)

    @server.feature(suggested.OFFER)
    async def _suggestions(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.written.suggestions(params)

    @server.feature(assistant_writes.UNFINISHED)
    async def _unfinished(_server: JsonRPCServer, params: Any) -> dict[str, Any]:
        return await assistant.written.unfinished(params)

    @server.feature(assistant_writes.SETTLE)
    async def _settle(_server: JsonRPCServer, params: Any) -> None:
        await assistant.written.settle(params)


__all__ = ["EVENT", "REQUESTS", "SCHEMAS", "Assistant", "answer", "described"]
