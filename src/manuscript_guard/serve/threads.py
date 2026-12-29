"""Work done in a thread, so that a slow disk or a slow provider holds up no other request.

The thread is no executor's: Python waits for those before it ends, and nothing can stop one that
looks for a folder of a computer that is off.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Callable
from typing import Any


async def in_thread(work: Callable[[], Any], *, to_its_end: bool = False,
                    stop: Callable[[], None] | None = None) -> Any:  # fmt: skip
    """What `work` returns or raises. A cancel ends the wait and leaves the thread. With
    `to_its_end` the wait goes on through a cancel, and what comes is the answer all the same.
    With `stop` a cancel calls it, waits for the thread to end, and is then a cancel."""
    loop = asyncio.get_running_loop()
    done: asyncio.Future[Any] = loop.create_future()

    def end(result: Any) -> None:
        if not done.done():
            done.set_result(result)

    def run() -> None:
        try:
            result: Any = work()
        except Exception as error:  # said to the request, which would otherwise wait for ever
            result = error
        with contextlib.suppress(RuntimeError):  # `serve` has ended meanwhile
            loop.call_soon_threadsafe(end, result)

    threading.Thread(target=run, daemon=True).start()
    cancelled: asyncio.CancelledError | None = None
    while True:
        try:
            result = await asyncio.shield(done)
            break
        except asyncio.CancelledError as asked:
            if stop is not None:
                cancelled = asked
                stop()
            elif not to_its_end:
                raise
    if cancelled is not None:
        raise cancelled
    if isinstance(result, Exception):
        raise result
    return result
