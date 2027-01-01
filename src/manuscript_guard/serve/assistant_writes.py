"""What the app's assistant writes, as `serve` gives it: the record of a conversation, and the
changes a person takes.

    assistant/accept      a change it proposed goes in the text, as the person took it
    assistant/refuse      it does not
    assistant/unfinished  what a change left that was being written when the engine stopped
    assistant/settle      the person's word on one of these: it is in the text, or it is not

**Nothing is sent that no record says was** (`Recorded`). The record is begun at the one place a
request goes out by, so no turn can come before it, and one that is refused leaves none. Where it
cannot be begun, or is gone, nothing goes.

**A proposal is held in memory** (`proposals`), by its name, until it is answered or its
conversation ends. No tool answers one: these requests are the window's, for the person's hand.

**A change is written as a save is**, one at a time in a paper and after any command that writes
its text, and to its end whatever becomes of the request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from functools import partial
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard import ai_use_record
from manuscript_guard.ai_use_record import PURPOSES, AssistantRecordError
from manuscript_guard.panel.assistant.asking import Failed
from manuscript_guard.panel.assistant.streaming import StreamTransport
from manuscript_guard.panel.providers import Model
from manuscript_guard.serve import jobs, suggested
from manuscript_guard.serve.proposals import Proposal, Proposals
from manuscript_guard.serve.threads import in_thread

ACCEPT = "assistant/accept"
REFUSE = "assistant/refuse"
UNFINISHED = "assistant/unfinished"
SETTLE = "assistant/settle"
REQUESTS = (ACCEPT, REFUSE, UNFINISHED, SETTLE)
SCHEMAS = ("assistant-proposal", "assistant-accepted", "assistant-unfinished")

#: How a turn failed whose conversation cannot be recorded.
RECORD = "record"

#: Alone with the text of the paper in a folder, as a save is (`server.Server.writes`).
Writes = Callable[[Path], AbstractAsyncContextManager[None]]


class Recorded:
    """The record of one conversation, kept on its turns' threads, of which there is one at a
    time."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._named: set[str] = set()
        #: The record's file, and None until something was about to be sent.
        self.path: Path | None = None
        #: The model that answered last, as its provider named it, and None where it did not.
        self.answered: str | None = None

    def before(self, send: StreamTransport, model: Model) -> StreamTransport:
        """`send`, which now sends nothing before the record is there."""

        def sends(*asked: Any) -> Any:
            what = "Nothing" if self.path is None else "Nothing more"
            try:
                if self.path is None:
                    self.path = ai_use_record.begin(
                        self._root, provider=model.provider.name, model=model.name)  # fmt: skip
                else:
                    ai_use_record.still(self.path)
            except AssistantRecordError as why:
                raise Failed(RECORD, f"{what} was sent: {why}. Start another conversation once "
                                     "that is put right.") from None  # fmt: skip
            return send(*asked)

        return sends

    def answers(self, model: Model, named: str) -> None:
        """An answer comes, from the model its provider names so."""
        self.answered = named.strip() or None
        name = self.answered or model.name
        if name in self._named or self.path is None:
            return
        try:
            ai_use_record.answered(self.path, name)
        except AssistantRecordError as why:
            raise Failed(RECORD, f"The answer was not read: {why}") from None
        self._named.add(name)


def _string(params: Mapping[str, Any], request: str, name: str) -> str:
    given = params.get(name)
    if not isinstance(given, str):
        raise JsonRpcInvalidParams(f"{request} takes `{name}`, a text")
    return given


async def _done(work: Callable[[], Any]) -> Any:
    """`work`, done in a thread to its end, whatever becomes of the request and of `serve`."""
    return await in_thread(work, to_its_end=True)


def _object(params: Any, request: str) -> Mapping[str, Any]:
    if not isinstance(params, dict):
        raise JsonRpcInvalidParams(f"{request} takes an object")
    return params


class Written:
    """The changes proposed in this `serve`, and the person's answers to them."""

    def __init__(self, writes: Writes) -> None:
        self._writes = writes
        self._proposals = Proposals()
        self._turned_down: suggested.TurnedDown = {}

    def propose(self, root: Path, record: Recorded, given: Mapping[str, Any]) -> Proposal:
        """What a model gave the tool, on its turn's thread. `changes.NotMade` where it may not."""
        assert record.path is not None, "an answer was read, so a request went out"
        return self._proposals.propose(root, given, record=record.path, answered=record.answered)

    def forget(self, record: Recorded) -> None:
        if record.path is not None:
            self._proposals.forget(record.path)

    async def accept(self, params: Any) -> dict[str, Any]:
        params = _object(params, ACCEPT)
        name, text, digest = (_string(params, ACCEPT, one)
                              for one in ("proposal", "text", "digest"))  # fmt: skip
        words, purpose = params.get("words"), params.get("purpose")
        if words is not None and not isinstance(words, str):
            raise JsonRpcInvalidParams("`words` is a text, or null for the change as it is")
        if purpose is not None and purpose not in PURPOSES:
            raise JsonRpcInvalidParams(f"`purpose` is null or one of {', '.join(PURPOSES)}")
        work = partial(self._proposals.accept, name, text=text, digest=digest, words=words,
                       purpose=purpose)  # fmt: skip
        held = self._proposals.held.get(name)
        if held is None:
            return work()  # which says what became of it
        async with self._writes(held.folder):
            return await _done(work)

    async def refuse(self, params: Any) -> None:
        params = _object(params, REFUSE)
        name, why, by = _string(params, REFUSE, "proposal"), params.get("why"), params.get("by")
        if not all(one is None or isinstance(one, str) for one in (why, by)):
            raise JsonRpcInvalidParams(f"{REFUSE} takes `why` and `by`, each a text or null")
        work = partial(self._proposals.refuse, name, why=why, by=by)
        held = self._proposals.held.get(name)
        if not isinstance(held, suggested.Suggested):
            return await _done(work)
        async with self._writes(held.folder):  # its reason goes in the reading's record
            await _done(work)

    async def suggestions(self, params: Any) -> dict[str, Any]:
        """The wordings a round of the panel asks for, each that can be put in held for the
        person's answer, in place of those held before."""
        params = _object(params, suggested.OFFER)
        number = params.get("round")
        if number is not None and (not isinstance(number, int) or isinstance(number, bool)):
            raise JsonRpcInvalidParams("`round` is a number, or null for the last round")
        paper = (await jobs.found(jobs.folder_of(params.get("folder")))).paper
        said, found = await in_thread(
            partial(suggested.offered, paper, number, self._turned_down))  # fmt: skip
        self._proposals.offer(paper, suggested.Suggested, found)
        return said

    async def unfinished(self, params: Any) -> dict[str, Any]:
        params = _object(params, UNFINISHED)
        paper = (await jobs.found(jobs.folder_of(params.get("folder")))).paper
        async with self._writes(paper):
            return await _done(partial(self._proposals.unfinished, paper))

    async def settle(self, params: Any) -> None:
        params = _object(params, SETTLE)
        change, is_in = _string(params, SETTLE, "change"), params.get("is_in")
        if not isinstance(is_in, bool):
            raise JsonRpcInvalidParams("`is_in` is true where the change is in the text, or false")
        paper = (await jobs.found(jobs.folder_of(params.get("folder")))).paper
        async with self._writes(paper):
            await _done(partial(self._proposals.settle, paper, change, is_in=is_in))


__all__ = ["RECORD", "REQUESTS", "SCHEMAS", "Recorded", "Writes", "Written"]
