"""A project's check runs: `check --json` as a child process, one at a time.

The child runs with the server's own interpreter and the project's root as its folder, so a
gate that crashes or runs long cannot take the server down, and each run starts with nothing
kept from the last: Zotero's library and whether Zotero answered, and the pdftotext chosen,
are kept per process. A save during a run queues one more run, and several saves queue one;
nothing is killed, except a run that has not ended after `LIMIT` seconds.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

#: How long a check run may take before it is stopped: no program the tool starts may run
#: without a limit.
LIMIT = 600


@dataclass(frozen=True)
class Outcome:
    """How a check run ended: its report, where it printed one, and otherwise what it said."""

    report: dict | None
    #: The first line the run wrote to standard error, or why it was stopped.
    said: str = ""
    #: All it wrote to standard error, for the server's log.
    log: str = ""
    #: The text of each open document as the run read it, by its file's key.
    read: dict[str, str] = field(default_factory=dict)


def command(python: str, root: Path) -> list[str]:
    return [python, "-m", "manuscript_guard", "check", "--json", str(root)]


def read_report(printed: bytes) -> dict | None:
    """The report `check --json` printed, or None where what it printed is not one."""
    try:
        report = json.loads(printed.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    if not isinstance(report, dict) or not isinstance(report.get("findings"), list):
        return None
    return report


def summary(report: dict) -> str:
    """What `check` prints last: how many findings fail and how many warn, at which stage."""
    found = [f for f in report.get("findings") or [] if isinstance(f, dict)]
    failing = sum(1 for f in found if f.get("severity") == "fail" and not f.get("question"))
    warning = sum(1 for f in found if f.get("severity") == "warn" and not f.get("question"))
    said = f"{failing} failing, {warning} warning{'' if warning == 1 else 's'}"
    stage = report.get("stage")
    return f"{said}, at stage {stage}" if stage else said


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


async def run_check(root: Path, *, python: str = sys.executable, limit: float = LIMIT) -> Outcome:
    """One check of the project at `root`, as `check --json` reports it."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    child = await asyncio.create_subprocess_exec(
        *command(python, root),
        cwd=root,
        # `-m` puts the folder it runs in first on the module path, and a `yaml.py` at the
        # project's root would then be imported for PyYAML. Python 3.11 and later leave the
        # folder out with this set (Known gaps: 3.10 does not).
        env={**os.environ, "PYTHONSAFEPATH": "1"},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )
    try:
        printed, complained = await asyncio.wait_for(child.communicate(), limit)
    except asyncio.TimeoutError:
        took = f"{limit / 60:g} minutes" if limit >= 60 else f"{limit:g} seconds"
        return Outcome(None, f"the check of {root} was stopped: it had not ended after {took}")
    finally:
        # Stopped after its limit, or the server is shutting down: no check outlives it.
        if child.returncode is None:
            child.kill()
            await child.wait()
    log = complained.decode("utf-8", errors="replace")
    report = read_report(printed)
    said = first_line(log) or (
        "" if report is not None else f"`check` exited {child.returncode} without its report"
    )
    return Outcome(report, said, log)


class Runs:
    """One project's runs: `ask` starts one, or queues one while another is running.

    `start` makes a run and `done` is told how each ended, in order."""

    def __init__(
        self, start: Callable[[], Awaitable[Outcome]], done: Callable[[Outcome], Awaitable[None]]
    ) -> None:
        self._start = start
        self._done = done
        self._running: asyncio.Task | None = None
        self._again = False

    @property
    def running(self) -> bool:
        return self._running is not None and not self._running.done()

    def ask(self) -> None:
        if self.running:
            self._again = True
            return
        self._running = asyncio.ensure_future(self._loop())

    async def _loop(self) -> None:
        while True:
            self._again = False
            try:
                outcome = await self._start()
            except OSError as exc:  # the interpreter could not be started
                outcome = Outcome(None, f"the check could not start: {exc}", repr(exc))
            await self._done(outcome)
            if not self._again:
                return
