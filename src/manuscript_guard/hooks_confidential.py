"""The hooks at somebody else's paper: what an agent does with it that is no command of ours.

`cat`, `pdftotext`, a script and an edit pass no code of this package but its hooks. Each is refused
where the folder it is sent from, or a path it names, is in a folder marked as somebody else's
paper (`confidential`). Refused and not asked: that the paper is not theirs is what the person said
with the mark.

What the hook may not look at, the command it guards may not read either. So a folder that cannot
be looked at for its mark is let through here, and here alone: the guard fires on every shell
command of everybody, and most of them have no such paper.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from manuscript_guard import confidential, hooks_base, hooks_vault, hooks_words

#: How long the shell guard waits for the disk. Past it the command goes: a drive that is not
#: there is no reason to stop everybody's work, and the command waits for the same drive. Long
#: enough for one that was asleep, and for a computer so busy that a look of 20 ms takes seconds.
LIMIT = 15.0
#: A change of folder and the folder it names, quoted or not: later paths are read from there.
_ENTERS = re.compile(
    r"(?:^|[;&|({\n])\s*(?:cd|pushd|chdir|set-location|sl|push-location)\s+(?:/d\s+)?"
    r"(?:-(?:literal)?path\s+)?(?:\"([^\"\n]+)\"|'([^'\n]+)'|((?:\\ |[^\s;&|)}\"'])+))",
    re.IGNORECASE,
)
#: A word as a shell takes it, and the signs at which the shared reader ends one, since it reads
#: options and lists too: `smith,2027/v1.md`, `--directory=round=1`.
_WHOLE = re.compile(r"(?:\\ |[^\s;&|()<>`\"'])+")
_SIGNS = re.compile(r"[,={}]")
#: What a shell takes off before a sign or a space.
_ESCAPE = re.compile(r"\\([ ,={}])")
_WHY = (
    "A journal sends a paper in confidence, and what is read or written here goes to your model's "
    "provider: {what} is refused. Do not look for another way to read the paper. The person checks "
    "it themself, at a terminal of their own, with `manuscript-guard audit`, `compare` or `screen`."
)


def guards(command: str, payload: dict) -> str | None:
    """Why a shell command is refused: it is sent from a marked folder, or names a path in one."""
    found: list[confidential.Marked | None] = []

    def look() -> None:
        try:
            found.append(_named(command, Path(os.path.abspath(payload.get("cwd") or Path.cwd()))))
        except confidential.Confidential as stopped:  # the watch was there first
            found.append(None if stopped.found.why else stopped.found)
        except Exception as error:  # noqa: BLE001 - a hook must never break the session
            hooks_base._recorded(error, "guard-submission: somebody else's paper")

    worker = threading.Thread(target=look, name="manuscript-guard-confidential", daemon=True)
    worker.start()
    worker.join(LIMIT)
    if worker.is_alive():
        hooks_base._LEFT_RUNNING.append(worker)
    return _said(found[0], "the command") if found and found[0] is not None else None


def _said(found: confidential.Marked, what: str) -> str:
    return f"{found}. {_WHY.format(what=what)}"


def _named(command: str, cwd: Path) -> confidential.Marked | None:
    """The marked folder a command works in, or names a path of. Each path is read from the folder
    the command is sent from and from each that it changes to."""
    looked: dict[str, confidential.Marked | None] = {}

    def surely(path: str) -> confidential.Marked | None:
        found = confidential.near(path, looked)
        return found if found is not None and not found.why else None

    if (found := surely(os.fspath(cwd))) is not None:
        return found
    text = hooks_vault._HERE_VARIABLE.sub(".", hooks_vault._HOME_VARIABLE.sub("~", command))
    pieces = dict.fromkeys(
        piece for word in hooks_words._words(text) for sub in hooks_vault._sub_words(word)
        for piece in hooks_vault._pieces(sub)
    )  # fmt: skip
    pieces.update(dict.fromkeys(_with_signs(text)))
    for folder in dict.fromkeys([cwd, *_entered(text, cwd)]):
        if (found := surely(os.fspath(folder))) is not None:
            return found
        for path in _paths(pieces, folder):
            if (found := surely(path)) is not None:
                return found
    return None


def _with_signs(text: str) -> Iterator[str]:
    """Each word that holds a sign, whole, from after its first `=` and from after an `@` there:
    `round=1/v1.md`, `--file=round=1/v1.md`, `-F file=@round=1/v1.md`."""
    for word in filter(_SIGNS.search, _WHOLE.findall(text)):
        for start in (word, word.partition("=")[2]):
            for one in (start, start.partition("@")[2]):
                if one:
                    yield _ESCAPE.sub(r"\1", one)


def _entered(text: str, cwd: Path) -> Iterator[Path]:
    """Each folder the command changes to, from the one it is sent from and from the one before."""
    before = cwd
    for names in _ENTERS.findall(text):
        name = _ESCAPE.sub(r"\1", next(filter(None, names)))
        for start in dict.fromkeys((cwd, before)):
            if (path := hooks_vault._vault_path(name, start)) is not None and not _of_a_host(path):
                yield (before := Path(os.path.abspath(path)))


def _paths(pieces: dict[str, None], folder: Path) -> Iterator[str]:
    """Where each piece of a command leads from `folder`. A bare word leads somewhere only where
    `folder` holds an entry of that name, so the folder is listed once for all of them."""
    try:
        held = {hooks_vault._bare(name) for name in os.listdir(folder)}
    except OSError:
        held = set()
    for piece in pieces:
        leads = hooks_vault._MAY_LEAVE.search(piece)
        if os.name == "nt":
            leads = leads or hooks_vault._DRIVE.match(piece)
        if not leads and hooks_vault._bare(piece) not in held:
            continue
        path = hooks_vault._vault_path(piece, folder)
        if path is not None and not _of_a_host(path):
            yield path


def _of_a_host(path: str) -> bool:
    """A path of another computer, as an address without its `https:` reads: to look at one is to
    wait for that computer. `cwd` may be one, and is looked at."""
    return os.name == "nt" and path.replace("\\", "/").startswith("//")


def edited(file: Path) -> str | None:
    """Why a file is not written: it is in a marked folder. Where that cannot be told it is an
    error, which the hook lets through and a strict reader takes for a no (`guard.asked`)."""
    found = confidential.marked(file)
    if found is None:
        return None
    if found.why:
        from manuscript_guard.contracts import ContractError

        raise ContractError(str(found))
    return _said(found, "the edit")


def session_line(payload: dict) -> str | None:
    """What a session that starts in a marked folder is told first."""
    found = confidential.marked(payload.get("cwd") or Path.cwd())
    if found is None or found.why:
        return None
    return (
        f"manuscript-guard: {found}. A journal sends a paper in confidence, and what this session "
        "reads goes to your model's provider. Open, list, search and edit nothing in this folder, "
        "with any tool, and do not ask for its text. The person checks it themself, at a terminal "
        "of their own, with `manuscript-guard audit`, `compare` or `screen`. For other work, a "
        "session starts in another folder."
    )


def within(read: Callable[[], str | None]) -> str | None:
    """What `read` says, or why it stopped where it came to a file of a marked folder: what a hook
    says goes to the model."""
    try:
        with confidential.for_a_model():
            return read()
    except confidential.Confidential as stopped:
        return f"manuscript-guard: {stopped}."
