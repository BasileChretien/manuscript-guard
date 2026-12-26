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

`text/files`, `text/read` and `text/save` give a front end the paper's text (`texts`). A save
waits for the job running in its folder where that job writes the text, and one save is done at
a time in a folder: two against one digest are never both written.
"""

from __future__ import annotations

import asyncio
import sys
from collections import defaultdict
from dataclasses import replace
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
        #: The job running in each folder, by `jobs.folder_key`: its request's id, its command
        #: and its folder.
        self.busy: dict[str, dict[str, Any]] = {}
        #: Set when the job that writes the text of a folder has ended, by the same key.
        self.writing: dict[str, asyncio.Event] = {}
        #: Held by the save being done in a folder, by the same key.
        self.saving: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def build() -> Server:
    """The server, with a handler for each request it answers."""
    from manuscript_guard.serve import capabilities, jobs, parity, texts

    server = Server()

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
        # Nothing is awaited from here until the folder is taken.
        key = jobs.folder_key(job.folder)
        running = ls.busy.get(key)
        if running is not None:
            raise jobs.Refused(f"a job runs in {job.folder} already: {running['command']}",
                               jobs.BUSY, running)  # fmt: skip
        ls.busy[key] = {"id": asking, "command": job.command, "folder": str(job.folder)}
        if job.writes_text:
            ls.writing[key] = asyncio.Event()

        def say(method: str, said: dict[str, Any]) -> None:
            ls.protocol.notify(method, {"id": asking, **said})

        try:
            return await jobs.run(job, say)
        finally:
            ls.busy.pop(key, None)
            if job.writes_text:
                ls.writing.pop(key).set()

    @server.feature(texts.FILES)
    async def _files(_server: Server, params: Any) -> dict[str, Any]:
        asked = texts.asked(params, texts.FILES)
        return await texts.away(texts.files, replace(asked, folder=await jobs.found(asked.folder)))

    @server.feature(texts.READ)
    async def _read(_server: Server, params: Any) -> dict[str, Any]:
        asked = texts.asked(params, texts.READ)
        return await texts.away(texts.read, replace(asked, folder=await jobs.found(asked.folder)))

    @server.feature(texts.SAVE)
    async def _save(ls: Server, params: Any) -> dict[str, Any]:
        asked = texts.asked(params, texts.SAVE)
        asked = replace(asked, folder=await jobs.found(asked.folder))
        key = jobs.folder_key(asked.folder)
        async with ls.saving[key]:
            while (job := ls.writing.get(key)) is not None:
                await job.wait()
            return await texts.away(texts.save, asked)

    @server.feature(SHUTDOWN)
    def _shutdown(ls: Server, _params: Any) -> None:
        ls.shut_down = True

    @server.feature(EXIT)
    def _exit(ls: Server, _params: Any) -> None:
        ls.ended_with = 0 if ls.shut_down else 1
        sys.exit(ls.ended_with)

    return server
