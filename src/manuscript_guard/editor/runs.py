"""A project's check runs: `check --json` as a child process, one at a time.

The child runs with the server's own interpreter and the project's root as its folder, so a
gate that crashes or runs long cannot take the server down, and each run starts with nothing
kept from the last: Zotero's library and whether Zotero answered, and the pdftotext chosen,
are kept per process. A save during a run queues one more run, and several saves queue one;
nothing is killed, except a run that has not ended after `LIMIT` seconds.

A run goes in the project's `Spare` where one is warm: a child started before the run, which
has imported the tool and waits to be told to check (spare.py). Each spare runs one check, so
each run is still a process of its own; it only did its imports before it was needed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.editor import spare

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


def spare_command(python: str, root: Path) -> list[str]:
    return [python, "-m", "manuscript_guard.editor.spare", str(root)]


def _environment() -> dict[str, str]:
    # `-m` puts the folder it runs in first on the module path, and a `yaml.py` at the
    # project's root would then be imported for PyYAML. Python 3.11 and later leave the
    # folder out with this set (Known gaps: 3.10 does not).
    return {**os.environ, "PYTHONSAFEPATH": "1"}


def _flags() -> int:
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


#: How long a spare whose standard error ended before `spare.READY` is given to end by itself.
ENDING = 5

#: The line a spare writes on standard error once it has imported the tool.
READY = spare.READY.encode()


class Spare:
    """A project's next run, started early: a child that imports the tool, says
    `spare.READY` on standard error, and waits for `spare.WORD` (spare.py)."""

    def __init__(self, child: asyncio.subprocess.Process) -> None:
        self.child = child
        #: What it wrote before `spare.READY`, a warning on import for instance: what a new
        #: process would have written first.
        self.before = b""
        self.ready: asyncio.Future[bool] = asyncio.ensure_future(self._until_ready())

    async def _until_ready(self) -> bool:
        """Whether it said `spare.READY`, rather than ending its standard error first."""
        while True:
            line = await self.child.stderr.readline()
            if not line:
                return False
            if line.strip() == READY:
                return True
            self.before += line

    def _said_ready(self) -> bool | None:
        """Whether it said `spare.READY`; None while it has not, and has not ended."""
        if not self.ready.done():
            return None
        return not self.ready.cancelled() and not self.ready.exception() and self.ready.result()

    @property
    def warm(self) -> bool:
        return self.child.returncode is None and self._said_ready() is True

    @property
    def gone(self) -> bool:
        """Whether it ended, or will run nothing: its standard error ended before
        `spare.READY`."""
        return self.child.returncode is not None or self._said_ready() is False


async def start_spare(root: Path, *, python: str = sys.executable) -> Spare | None:
    """A spare for the project at `root`; None where the interpreter could not be started,
    which the next run, in a process of its own, says. It waits in the folder the package is
    installed in (`site-packages`, or `src` in an editable install), not the project's."""
    try:
        child = await asyncio.create_subprocess_exec(
            *spare_command(python, root),
            cwd=Path(spare.__file__).parents[2],
            env=_environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_flags(),
        )
    except OSError:
        return None
    return Spare(child)


def take(waiting: Spare | None) -> tuple[Spare | None, Spare | None]:
    """The spare a run goes in, and the one kept for the next run. A warm spare is used up; one
    still importing is kept and the run starts its own process, so that no run waits for a
    spare's imports; one that ended is neither (`ended` says why)."""
    if waiting is None or waiting.gone:
        return None, None
    if waiting.warm:
        return waiting, None
    return None, waiting


async def ended(gone: Spare) -> str:
    """What a spare that ended before its run said last, for the log. One whose standard
    error ended before `spare.READY` is ending: it is given `ENDING` seconds to, and then
    stopped."""
    try:
        await asyncio.wait_for(gone.child.wait(), ENDING)
    except asyncio.TimeoutError:
        gone.child.kill()
    with contextlib.suppress(ValueError, asyncio.CancelledError):  # a line past the limit
        await gone.ready
    _printed, rest = await gone.child.communicate()
    said = (gone.before + rest).decode("utf-8", errors="replace").strip().splitlines()
    last = said[-1].strip() if said else "nothing"
    return f"a spare check process ended before its run (code {gone.child.returncode}): {last}"


async def end(spare: Spare) -> None:
    """A spare let go, as the server shuts down: stopped, and its pipes read to their end, so
    that asyncio leaves none of them open."""
    if spare.child.returncode is None:
        spare.child.kill()
    spare.ready.cancel()
    with contextlib.suppress(ValueError, asyncio.CancelledError):
        await spare.ready
    await spare.child.communicate()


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


async def run_check(
    root: Path, *, python: str = sys.executable, limit: float = LIMIT, warm: Spare | None = None
) -> Outcome:
    """One check of the project at `root`, as `check --json` reports it: in the spare `warm`
    where it is given, and otherwise in a new process. The limit runs from the word."""
    if warm is not None:
        child, word = warm.child, spare.WORD
    else:
        child = await asyncio.create_subprocess_exec(
            *command(python, root),
            cwd=root,
            env=_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_flags(),
        )
        word = None
    try:
        printed, complained = await asyncio.wait_for(child.communicate(word), limit)
    except asyncio.TimeoutError:
        took = f"{limit / 60:g} minutes" if limit >= 60 else f"{limit:g} seconds"
        return Outcome(None, f"the check of {root} was stopped: it had not ended after {took}")
    finally:
        # Stopped after its limit, or the server is shutting down: no check outlives it.
        if child.returncode is None:
            child.kill()
            await child.wait()
    # A spare that ran no check hands the run to a new process: one whose tool was installed
    # again, and one ended from outside as it waited, which wrote nothing after `READY`.
    if (
        warm is not None
        and not printed.strip()
        and (child.returncode == spare.STALE or not complained.strip())
    ):
        anew = await run_check(root, python=python, limit=limit)
        said = (warm.before + complained).decode("utf-8", errors="replace")
        return Outcome(anew.report, anew.said, said + anew.log)
    if warm is not None:
        complained = warm.before + complained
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

    def forget(self) -> None:
        """The run that waits for the one under way not started."""
        self._again = False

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
