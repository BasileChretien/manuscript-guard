"""A paper's folder is worked in by one command at a time, whichever program started it.

`serve` runs the commands of the desktop app and `mcp` the tools of an agent, each in its own
process, and neither knew of the other: a check of each ran in one folder at once, and two
commands in one project can write the same files. A command now holds the paper while it runs, and
the hold is the operating system's: a lock on a file, which it frees however the program that
took it ends.

**The person goes first.** `PERSON` is a command the person started, and `AGENT` a tool an agent
called. A tool waits for its place, and takes it only where no command of the person's is waiting
for one. There are two locks a paper: a command takes `next` first, and with it the paper; a
person's keeps `next` for as long as it waits, and a tool has it for a moment alone. A person's
command waits for a tool and for nothing else. Where another of the person's own runs or waits, in
another window, it is refused at once with that one's name (`Held`), as `serve` refuses a second
one itself (Basile, 2026-12-19).

**Where the locks are.** In the person's own folder, one pair of files a paper, and not in the
paper: a folder kept by a cloud drive or by git would carry them to other computers, and a command
that writes nothing there would write. On Windows not under AppData either, though the engine's
other files are: an application installed as a package, as Claude Desktop is, is given a copy of
AppData of its own, and the two would lock two files. Nor, on Linux, under `XDG_STATE_HOME`, which
one in a sandbox is given of its own.

**Two smaller things are kept there.** `alone` does one short piece of work at a time in a paper,
such as writing a change with its record: it is no command, and neither waits for one nor holds one
up. `computer` tells this computer from another that has the same folder, by a number made once.

What it cannot do: a command typed at the terminal takes no hold, another computer or another
account that works in the same folder is not seen, and where the system gives no lock at all, or
names no home folder to keep one in, the command runs, as it did before there was one.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

#: The folder of the locks, where the environment names one.
FOLDER = "MANUSCRIPT_GUARD_HOLDS"
#: Who started a command.
PERSON, AGENT = "person", "agent"
#: Seconds between two looks at a lock another program has.
LOOK = 0.1
#: Where in the file the lock lies on Windows, which lets no one read what is locked: past all
#: that is written there of the holder.
_PAST = 1 << 16


@dataclass(frozen=True)
class Holder:
    """What is known of the command that has the paper: its name, and who started it. Both are
    empty for the moment between a command's taking the paper and its saying so."""

    command: str = ""
    by: str = ""


class Held(Exception):
    """The paper is not this command's to have: `holder` has it."""

    def __init__(self, holder: Holder) -> None:
        super().__init__(holder.command)
        self.holder = holder


def folder(environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    if environ.get(FOLDER):
        return Path(environ[FOLDER])
    if os.name == "nt":
        return Path.home() / ".manuscript-guard" / "holds"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "manuscript-guard" / "holds"
    return Path.home() / ".local" / "state" / "manuscript-guard" / "holds"


def _kept() -> Path | None:
    """The folder of the locks, there to be written in; None where there is none: the home folder
    cannot be written in, or none is known, as under a container's user with no entry."""
    try:
        where = folder()
        where.mkdir(parents=True, exist_ok=True)
    except (OSError, RuntimeError, KeyError):
        return None
    return where


def _lock(where: Path, paper: str, what: str) -> _Lock:
    name = hashlib.sha256(paper.encode("utf-8", "surrogatepass")).hexdigest()[:32]
    return _Lock(where / f"{name}.{what}")


def _locks(paper: str) -> tuple[_Lock, _Lock] | None:
    """The two locks of `paper`, or None where there is nowhere to keep them."""
    where = _kept()
    return where and (_lock(where, paper, "hold"), _lock(where, paper, "next"))


@contextlib.contextmanager
def alone(paper: str, what: str, limit: float = 30) -> Iterator[None]:
    """Does what is inside while no other program does the same `what` in `paper`. `Held` where
    another still does after `limit` seconds. Where the system gives no lock, it is done without."""
    where = _kept()
    lock = _lock(where, paper, what) if where else None
    until = time.monotonic() + limit
    while lock is not None:
        try:
            if lock.take(Holder(what, PERSON)):
                break
        except OSError:
            lock = None
            break
        if time.monotonic() >= until:
            raise Held(lock.holder())
        time.sleep(LOOK)
    try:
        yield
    finally:
        if lock is not None:
            lock.free()


def computer() -> str:
    """This computer, by a digest, for what a shared folder can carry to another: of a number made
    once and kept beside the locks, since a computer's name is often its owner's, two can have one,
    and it can change with the network. Of the name where the number cannot be kept."""
    import secrets
    import socket

    where = _kept()
    said = ""
    if where is not None:
        file = where / "computer"
        with contextlib.suppress(OSError, ValueError, Held):
            if not file.is_file():
                # Alone, since two programs that began together would each keep a number of its own.
                with alone("", "computer"):
                    if not file.is_file():
                        made = where / f"computer.{secrets.token_hex(4)}"
                        made.write_text(secrets.token_hex(16), encoding="ascii")
                        os.replace(made, file)
            said = file.read_text(encoding="ascii").strip()
    # `platform.node` says the same, and on Windows asks a service that can take a minute.
    return hashlib.sha256((said or socket.gethostname()).encode("utf-8")).hexdigest()[:32]


class _Lock:
    """One file and the system's lock on it. `take` answers at once."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file: int | None = None

    def take(self, holder: Holder) -> bool:
        """Whether the lock is this one's now, with `holder` written in the file. `OSError` where
        the system gives none."""
        file = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if not _locked(file):
                os.close(file)
                return False
        except BaseException:
            os.close(file)
            raise
        self._file = file
        self._write(json.dumps({"command": holder.command, "by": holder.by}))
        return True

    def free(self) -> None:
        if self._file is not None:
            self._write("")
            # The system frees the lock with the file's last handle, and a program the command
            # started has none: Python gives its own to no other.
            os.close(self._file)
            self._file = None

    def _write(self, text: str) -> None:
        """Say who has the paper. That nothing could be written, on a full disk, frees no lock."""
        assert self._file is not None
        with contextlib.suppress(OSError):
            os.ftruncate(self._file, 0)
            os.lseek(self._file, 0, os.SEEK_SET)
            os.write(self._file, text.encode("utf-8"))

    def holder(self) -> Holder:
        """Who has the lock, as far as the file says."""
        try:
            said = json.loads(self.path.read_text(encoding="utf-8"))
            return Holder(str(said["command"]), str(said["by"]))
        except (OSError, ValueError, KeyError, TypeError):
            return Holder()


def _locked(file: int) -> bool:
    """Whether the lock on `file` could be taken now; `OSError` where there is no lock to have."""
    if sys.platform == "win32":
        os.lseek(file, _PAST, os.SEEK_SET)
        try:
            msvcrt.locking(file, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextlib.asynccontextmanager
async def of(paper: str, command: str, by: str, *,
             waiting: Callable[[Holder], None] = lambda holder: None,
             limit: float | None = None) -> AsyncIterator[None]:  # fmt: skip
    """Hold `paper`, a folder as every command would name it, while `command` runs. `waiting` is
    told whom it waits for, once for each. `Held` where it is not to wait, or has for `limit`
    seconds. A cancel ends the wait."""
    until = None if limit is None else time.monotonic() + limit
    if (locks := _locks(paper)) is None:
        yield
        return
    hold, turn = locks
    # Where the system gives no lock, the command runs as it did before there was one.
    with contextlib.suppress(OSError):
        take = _person if by == PERSON else _agent
        await take(Holder(command, by), hold, turn, _once(waiting), until)
    try:
        yield
    finally:
        hold.free()


def _once(waiting: Callable[[Holder], None]) -> Callable[[Holder], None]:
    told: list[Holder] = []

    def say(holder: Holder) -> None:
        if holder.command and holder not in told[-1:]:
            told.append(holder)
            waiting(holder)

    return say


async def _person(me: Holder, hold: _Lock, turn: _Lock, waiting: Callable[[Holder], None],
                  until: float | None) -> None:  # fmt: skip
    """Take the paper, or wait for the tool that has it, before every other tool."""
    while not turn.take(me):
        # Another command of the person's waits already. A tool has `next` for a moment alone, and
        # says nothing of itself there.
        if (has := turn.holder()).by == PERSON:
            raise Held(has)
        await _wait(has, waiting, until)
    try:
        while not hold.take(me):
            if (has := hold.holder()).by == PERSON:
                raise Held(has)
            await _wait(has, waiting, until)
    finally:
        turn.free()


async def _agent(me: Holder, hold: _Lock, turn: _Lock, waiting: Callable[[Holder], None],
                 until: float | None) -> None:  # fmt: skip
    """Take the paper once nobody has it and no command of the person's waits for it."""
    while True:
        if turn.take(Holder()):
            try:
                if hold.take(me):
                    return
            finally:
                turn.free()
            has = hold.holder()
        else:
            has = turn.holder()
        await _wait(has, waiting, until)


async def _wait(has: Holder, waiting: Callable[[Holder], None], until: float | None) -> None:
    waiting(has)
    if until is not None and time.monotonic() >= until:
        raise Held(has)
    await asyncio.sleep(LOOK)


__all__ = ["AGENT", "FOLDER", "PERSON", "Held", "Holder", "folder", "of"]
