"""Deleting the folder of somebody else's paper: what would go, and that no more than that goes.

`look` lists all that is in the folder, what the person put there too. `delete` looks again, and
deletes nothing where what is there is not what was shown. What could not be deleted is kept from
an agent as before: the rule for Claude Code goes when nothing else is left, and then the mark.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.confidential import MARK, marked
from manuscript_guard.confidential_folder import SETTINGS, above
from manuscript_guard.contracts import ContractError

FILE, LINK, FOLDER = "file", "link", "folder"
#: The rule for Claude Code, and its folder.
_RULE = (str(SETTINGS), str(SETTINGS.parent))

#: What a folder that is deleted whole never holds, by the name it goes by.
_NEVER = {"paper.yaml": "a project", ".git": "a git repository", MARK: "another marked folder"}
#: What Windows sets in the tag of whatever stands for a file or a folder that is elsewhere: a
#: junction, a link, and not a file that a cloud drive has yet to fetch.
_ELSEWHERE = 0x2000_0000


@dataclass(frozen=True)
class Entry:
    """Something in the folder, by its path from there. A link is one, and what it leads to is
    not in the folder."""

    path: str
    kind: str
    size: int = 0
    changed: int = 0

    @property
    def turn(self) -> int:
        """When it goes: 1, the rule for Claude Code and its folder, once all else is gone; 2, the
        mark."""
        path = self.path.casefold()
        return 2 if path.split("/", 1)[0] == MARK else int(path in _RULE)


@dataclass(frozen=True)
class Look:
    """What is in a marked folder, each folder after all that is in it, and the mark last. And the
    git repository the folder is in, where it is in one."""

    folder: Path
    entries: tuple[Entry, ...]
    repository: Path | None

    @property
    def files(self) -> list[Entry]:
        return sorted((one for one in self.entries if one.kind != FOLDER), key=lambda one: one.path)

    @property
    def fingerprint(self) -> str:
        """16 hexadecimal digits for the folder and all that is in it: a file that came, went or
        was written since gives others."""
        held = [[one.path, one.kind, one.size, one.changed] for one in self.entries]
        said = json.dumps([os.path.normcase(os.path.realpath(self.folder)), held])
        return hashlib.sha256(said.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Left:
    """What could not be deleted, from the folder, and why. "." is the folder itself, empty."""

    path: str
    why: str


def look(folder: Path) -> Look:
    """What would go with `folder`. An error where it is not one to be deleted whole."""
    folder = Path(os.path.abspath(folder))
    _is_one(folder)
    try:
        entries = tuple(sorted(_in(folder), key=lambda one: one.turn))
    except OSError as error:
        why = error.strerror or type(error).__name__
        raise ContractError(f"what is in {error.filename or folder} could not be looked at: {why}. "
                            "Nothing was deleted") from None  # fmt: skip
    for entry in entries:
        name = entry.path.rsplit("/", 1)[-1].casefold()
        if name in _NEVER and entry.path.casefold() != MARK:
            raise ContractError(f"{folder} holds {_NEVER[name]}, {entry.path}: move that out "
                                "first. Nothing was deleted")  # fmt: skip
    return Look(folder, entries, above(folder, ".git"))


def _is_one(folder: Path) -> None:
    if not os.path.lexists(folder / MARK):
        found = marked(folder)
        if found is None or found.why:
            raise ContractError(f"{folder} is not marked as somebody else's paper: there is no "
                                f"{MARK} in it. Nothing was deleted")  # fmt: skip
        raise ContractError(f"{folder} is in {found.folder}, which is the marked folder, and is "
                            "deleted whole: name that one. Nothing was deleted")  # fmt: skip
    if _is_elsewhere(os.lstat(folder)):
        raise ContractError(f"{folder} is a link to {os.path.realpath(folder)}: name that one. "
                            "Nothing was deleted")  # fmt: skip
    home = Path(os.path.expanduser("~"))
    if folder.parent == folder or folder in (home, *home.parents):
        raise ContractError(f"{folder} holds more than a paper. Nothing was deleted")


def _in(folder: Path, under: str = "") -> Iterator[Entry]:
    with os.scandir(folder / under) as found:
        names = sorted(one.name for one in found)
    for name in names:
        what = os.lstat(folder / under / name)
        if _is_elsewhere(what):
            yield Entry(under + name, LINK, 0, what.st_mtime_ns)
        elif stat.S_ISDIR(what.st_mode):
            yield from _in(folder, f"{under}{name}/")
            yield Entry(under + name, FOLDER)
        else:
            yield Entry(under + name, FILE, what.st_size, what.st_mtime_ns)


def _is_elsewhere(what: os.stat_result) -> bool:
    return stat.S_ISLNK(what.st_mode) or bool(getattr(what, "st_reparse_tag", 0) & _ELSEWHERE)


def delete(folder: Path, agreed: str) -> tuple[Look, list[Left]]:
    """Delete the folder that was shown as `agreed`, a fingerprint, and what is left of it."""
    seen = look(folder)
    if seen.fingerprint != agreed:
        raise ContractError(f"what is in {seen.folder} is not what was shown: something came, went "
                            "or was changed since. Nothing was deleted: look at it "
                            "again")  # fmt: skip
    _go_out_of(seen.folder)
    left: list[Left] = []
    for entry in seen.entries:
        if entry.turn and (left := left or _came_since(seen)):
            break
        if any(one.path.startswith(f"{entry.path}/") for one in left):
            continue  # its folder: what is left in it is named
        left += _gone(seen.folder / entry.path, entry)
    return seen, left or _gone(seen.folder, Entry(".", FOLDER))


def _go_out_of(folder: Path) -> None:
    """Windows deletes no folder that a program is in, and `serve` starts this one in it."""
    if Path(os.path.realpath(os.getcwd())).is_relative_to(os.path.realpath(folder)):
        os.chdir(folder.parent)


def _came_since(seen: Look) -> list[Left]:
    """What is there beside what goes last, when all the rest that was shown is gone."""
    there = sorted(Path(at, name).relative_to(seen.folder).as_posix()
                   for at, folders, files in os.walk(seen.folder)
                   for name in folders + files)  # fmt: skip
    return [Left(path, "it came after the list was shown") for path in there
            if not Entry(path, FILE).turn]  # fmt: skip


def _gone(path: Path, entry: Entry) -> list[Left]:
    try:
        with contextlib.suppress(FileNotFoundError):
            _remove(path, entry)
    except OSError as error:
        return [Left(entry.path, error.strerror or type(error).__name__)]
    return []


def _remove(path: Path, entry: Entry) -> None:
    remove = os.rmdir if entry.kind == FOLDER else os.unlink
    try:
        remove(path)
    except PermissionError:
        if os.name != "nt" or entry.kind == LINK:
            raise
        os.chmod(path, stat.S_IWRITE)  # Windows keeps a file that is read-only
        remove(path)
