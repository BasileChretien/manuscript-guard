"""The JSON-RPC server `manuscript-guard serve` runs: Content-Length frames over standard input
and output, as the Language Server Protocol's base protocol has them, with no network port.

It is pygls's JSON-RPC server (`pygls.server.JsonRPCServer`, the base of its language server),
with what pygls gives only to a language server written here. pygls's bare protocol needs
every message to carry `params`, and answers nothing to a request without them, which JSON-RPC
2.0 allows; and it turns `params` into named tuples, which make a name such as
`install-skills` into `_1`. So this protocol reads each request and notification itself, with
`params` as plain JSON and optional, and leaves to pygls only `$/cancelRequest`, whose `id` it
reads. What a request gives as `keys` is wrapped as it is read, so that neither pygls, which
logs the `params` of a message it refuses, nor a traceback can print it (`job_keys.Withheld`).
`shutdown` and `exit` end the process as a language server's do: `exit` after
`shutdown` ends it with 0, and without one with 1. pygls swallows the code `sys.exit` is given,
so the server keeps it (`ended_with`), and the command returns it. The end of standard input
ends the process with 0.

`run` runs a command as a job (`jobs`): an async handler, so that pygls cancels it on
`$/cancelRequest` and other requests are answered while it runs, and while its folder is looked
for, as `line`'s is. `exit` and the end of standard input stop every job still running, as a
cancel does, before the process ends.

`text/files`, `text/read`, `text/reworded` and `text/save` give a front end the paper's text
(`texts`). A save waits for the job running in its folder where that job writes the text, and one
save is done at a time in a folder: two against one digest are never both written.
`letter/divide` divides a journal's letter that a person pasted (`letters`), and takes no folder;
`letter/enter` puts its points in the open round, one save or entry at a time in a folder, and
`reading/finish` files a person's reading of the paper, and `figure/finish` one of a figure
(`readings`), in the same turn.

`assistant/...` is a conversation with a model about a paper (`assistant`).
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections import defaultdict
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path
from typing import Any

import attrs
from pygls.exceptions import JsonRpcInvalidParams
from pygls.protocol import JsonRPCProtocol, default_converter
from pygls.server import JsonRPCServer

from manuscript_guard.job_keys import Withheld

#: The requests the server answers.
CAPABILITIES = "capabilities"
PARITY = "parity"
LINE = "line"
RUN = "run"
SHUTDOWN = "shutdown"
EXIT = "exit"
CANCEL = "$/cancelRequest"


@attrs.define
class Request:
    """A request, with its `params` as the client sent them, or None."""

    id: Any
    method: str
    jsonrpc: str
    params: Any = None


@attrs.define
class Notification:
    """A notification, with its `params` as the client sent them, or None."""

    method: str
    jsonrpc: str
    params: Any = None


class Protocol(JsonRPCProtocol):
    """pygls's JSON-RPC protocol, reading the client's requests and notifications as sent."""

    def structure_message(self, data: dict[str, Any]) -> Any:
        params = data.get("params")
        if data.get("jsonrpc") != self.VERSION:
            # pygls writes one of these whole in its log, a person's text with it.
            data = {key: value for key, value in data.items() if key != "params"}
        if "method" in data and isinstance(params, dict) and "keys" in params:
            data = {**data, "params": {**params, "keys": Withheld(params["keys"])}}
        if "jsonrpc" in data and "method" in data and data["method"] != CANCEL:
            return self._converter.structure(data, Request if "id" in data else Notification)
        return super().structure_message(data)


class Server(JsonRPCServer):
    """The server, and whether the client has asked it to shut down."""

    def __init__(self) -> None:
        super().__init__(Protocol, default_converter)
        self.shut_down = False
        #: What the process ends with: 1 for an `exit` with no `shutdown` before it.
        self.ended_with = 0
        #: The job running in each paper, by the `jobs.folder_key` of the paper's own folder: its
        #: request's id, its command and the folder it was given.
        self.busy: dict[str, dict[str, Any]] = {}
        #: For each job that writes a paper's text, what is set once it has ended, by that key.
        self.writing: defaultdict[str, set[asyncio.Event]] = defaultdict(set)
        #: Held by the save being done in a paper, by the same key as `writing`.
        self.saving: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @contextlib.asynccontextmanager
    async def writes(self, paper: Path) -> AsyncIterator[None]:
        """Alone with the text of `paper`: after the save being done, and each job that writes
        it."""
        from manuscript_guard.serve.jobs import folder_key

        key = folder_key(paper)
        async with self.saving[key]:
            while self.writing[key]:
                await next(iter(self.writing[key])).wait()
            yield


def build() -> Server:
    """The server, with a handler for each request it answers."""
    from manuscript_guard import hold
    from manuscript_guard.serve import (
        assistant,
        capabilities,
        jobs,
        letters,
        parity,
        readings,
        texts,
    )
    from manuscript_guard.serve.threads import in_thread

    server = Server()

    def _busy(running: dict[str, Any]) -> jobs.Refused:
        return jobs.Refused(f"a job runs in {running['folder']} already: {running['command']}",
                            jobs.BUSY, running)  # fmt: skip

    @server.feature(CAPABILITIES)
    def _capabilities(_server: Server, _params: Any) -> dict[str, Any]:
        return capabilities.document()

    @server.feature(PARITY)
    def _parity(_server: Server, params: Any) -> dict[str, Any]:
        app_map = params.get("map") if isinstance(params, dict) else None
        try:
            return parity.compare(capabilities.document(), app_map)
        except parity.MapRefused as refused:
            raise JsonRpcInvalidParams(f"the map is refused: {refused}") from None

    @server.feature(LINE)
    async def _line(_server: Server, params: Any) -> dict[str, Any]:
        return {"line": (await jobs.placed(jobs.asked(params, LINE))).line}

    @server.feature(RUN)
    async def _run(ls: Server, params: Any) -> dict[str, Any]:
        asking = ls.protocol.msg_id
        job = await jobs.placed(jobs.asked(params))
        # Nothing is awaited from here until the paper is taken.
        key = jobs.folder_key(job.paper)
        running = ls.busy.get(key)
        if running is not None:
            raise _busy(running)
        ls.busy[key] = {"id": asking, "command": job.command, "folder": str(job.folder)}
        writing, ended = ls.writing[key], asyncio.Event()

        def say(method: str, said: dict[str, Any]) -> None:
            ls.protocol.notify(method, {"id": asking, **said})

        waited: list[hold.Holder] = []

        def waiting(holder: hold.Holder) -> None:
            waited.append(holder)
            say(jobs.WAITING, {"command": holder.command})

        try:
            async with hold.of(key, job.command, hold.PERSON, waiting=waiting):
                if job.writes_text:
                    writing.add(ended)
                if waited:
                    say(jobs.BEGUN, {})
                return await jobs.run(job, say)
        except hold.Held as held:
            # Another program's job: this one has no request of its own to name it by.
            raise _busy({"id": None, "command": held.holder.command,
                         "folder": str(job.paper)}) from None  # fmt: skip
        finally:
            ls.busy.pop(key, None)
            writing.discard(ended)
            ended.set()

    @server.feature(texts.FILES)
    async def _files(_server: Server, params: Any) -> dict[str, Any]:
        asked, _paper = await texts.placed(texts.asked(params, texts.FILES))
        return await texts.away(texts.files, asked)

    @server.feature(texts.READ)
    async def _read(_server: Server, params: Any) -> dict[str, Any]:
        asked, _paper = await texts.placed(texts.asked(params, texts.READ))
        return await texts.away(texts.read, asked)

    @server.feature(texts.REWORDED)
    async def _reworded(_server: Server, params: Any) -> dict[str, Any]:
        asked, _paper = await texts.placed(texts.asked(params, texts.REWORDED))
        return await texts.away(texts.reworded, asked)

    @server.feature(texts.SAVE)
    async def _save(ls: Server, params: Any) -> dict[str, Any]:
        asked, paper = await texts.placed(texts.asked(params, texts.SAVE))
        async with ls.writes(paper):
            return await texts.away(texts.save, asked)

    @server.feature(letters.DIVIDE)
    async def _divide(_server: Server, params: Any) -> dict[str, Any]:
        return await texts.away(letters.divide, letters.asked(params))

    @server.feature(letters.ENTER)
    async def _enter(ls: Server, params: Any) -> dict[str, Any]:
        entered, paper = await texts.placed(letters.entering(params))
        async with ls.saving[jobs.folder_key(paper)]:
            # It writes, so a cancel waits for its end.
            return await in_thread(partial(letters.enter, entered), to_its_end=True)

    async def _finished(ls: Server, asked: readings.Asked) -> dict[str, Any]:
        reading, paper = await texts.placed(asked)
        if reading.look:
            return await in_thread(partial(readings.finish, reading))
        async with ls.saving[jobs.folder_key(paper)]:
            return await in_thread(partial(readings.finish, reading), to_its_end=True)

    @server.feature(readings.FINISH)
    async def _finish(ls: Server, params: Any) -> dict[str, Any]:
        return await _finished(ls, readings.asked(params))

    @server.feature(readings.FIGURE)
    async def _finish_figure(ls: Server, params: Any) -> dict[str, Any]:
        return await _finished(ls, readings.asked(params, readings.FIGURE))

    assistant.answer(server, server.writes)

    @server.feature(SHUTDOWN)
    def _shutdown(ls: Server, _params: Any) -> None:
        ls.shut_down = True

    @server.feature(EXIT)
    def _exit(ls: Server, _params: Any) -> None:
        ls.ended_with = 0 if ls.shut_down else 1
        sys.exit(ls.ended_with)

    return server
