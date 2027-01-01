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
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.confidential import MARK, marked
from manuscript_guard.confidential_folder import SETTINGS, above, tell_claude_code
from manuscript_guard.contracts import ContractError
from manuscript_guard.paths import file_identity

FILE, LINK, FOLDER = "file", "link", "folder"
#: The rule for Claude Code, and its folder.
_RULE = (str(SETTINGS), str(SETTINGS.parent))

#: What a folder that is deleted whole never holds, by the name it goes by.
_NEVER = {"paper.yaml": "a project", ".git": "a git repository", MARK: "another marked folder"}
#: What Windows sets in the tag of whatever stands for a file or a folder that is elsewhere: a
#: junction, a link, and not a file that a cloud drive has yet to fetch.
_ELSEWHERE = 0x2000_0000
_CAME = "it came after the list was shown"
#: What Windows is asked for: to open a name that is there for deletion, whoever else has it open,
#: and not what a link leads to; then to delete it at once (0x1, 0x2), a read-only one too (0x10).
_TO_DELETE, _SHARED, _THERE, _NOT_FOLLOWED = 0x1_0000, 0x7, 3, 0x20_0000
_DISPOSITION, _READ_ONLY_TOO = 21, 0x1 | 0x2 | 0x10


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
    try:
        _is_one(folder)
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
    for at in _bare_repositories(entries):
        raise ContractError(f"{folder} holds a git repository, {at}: move that out first. "
                            "Nothing was deleted")  # fmt: skip
    return Look(folder, entries, above(folder, ".git"))


def _bare_repositories(entries: Iterable[Entry]) -> Iterator[str]:
    """Each git repository with no working copy, by what git takes for one: `HEAD` beside `objects`
    and `refs`. The one that is the folder itself is named by its `HEAD`."""
    there = {entry.path for entry in entries}
    for path in sorted(there):
        at, _, name = path.rpartition("/")
        beside = {f"{at}/{one}".lstrip("/") for one in ("objects", "refs")}
        if name == "HEAD" and beside <= there:
            yield at or name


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
    if folder.parent == folder or _holds_the_home(folder):
        raise ContractError(f"{folder} holds more than a paper. Nothing was deleted")


def _holds_the_home(folder: Path) -> bool:
    """By which folder it is, too: a link above it, capitals and a short name give one another
    path."""
    home, this = Path(os.path.expanduser("~")), file_identity(folder)
    real = Path(os.path.realpath(home))
    return any(folder == one or (this is not None and this == file_identity(one))
               for one in dict.fromkeys((home, *home.parents, real, *real.parents)))  # fmt: skip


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
        if entry.turn and (left := left or _came_since(seen.folder)):
            break
        if any(one.path.startswith(f"{entry.path}/") for one in left):
            continue  # its folder: what is left in it is named
        left += _gone(seen.folder / entry.path, entry)
    left = left or _itself_gone(seen.folder)
    if left and left[0].path != ".":
        left = _marked_again(seen.folder, left)
    return seen, left


def _itself_gone(folder: Path) -> list[Left]:
    """Delete the folder, empty by now: what came in it since the mark went, or the folder alone,
    where it stays."""
    left = _gone(folder, Entry(".", FOLDER))
    return left and ([Left(path, _CAME) for path in _there(folder)] or left)


def _marked_again(folder: Path, left: list[Left]) -> list[Left]:
    """Put back the mark and the rule for Claude Code, where either went before something that
    stays was seen, and say what is left."""
    try:
        if not os.path.lexists(folder / MARK):
            (folder / MARK).touch()
    except FileNotFoundError:  # the folder went after all, with what came in it
        return [one for one in left if one.why != _CAME]
    except OSError as error:
        why = error.strerror or type(error).__name__
        return [*left, Left(MARK, f"it could not be put back: {why}")]
    places = [folder / one for one in _RULE]
    with contextlib.suppress(OSError, ValueError):  # settings that came unreadable stay so
        if not any(os.path.lexists(at) and _is_elsewhere(os.lstat(at)) for at in places):
            tell_claude_code(folder)
    return left


def _go_out_of(folder: Path) -> None:
    """Windows deletes no folder that a program is in, and `serve` starts this one in it."""
    with contextlib.suppress(OSError):  # the folder the command is in is gone
        if Path(os.path.realpath(os.getcwd())).is_relative_to(os.path.realpath(folder)):
            os.chdir(folder.parent)


def _came_since(folder: Path) -> list[Left]:
    """What is there beside what goes last, when all the rest that was shown is gone."""
    return [Left(path, _CAME) for path in _there(folder) if not Entry(path, FILE).turn]


def _there(folder: Path) -> list[str]:
    return sorted(Path(at, name).relative_to(folder).as_posix()
                  for at, folders, files in os.walk(folder)
                  for name in folders + files)  # fmt: skip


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
    except PermissionError:  # Windows keeps what is read-only
        if os.name != "nt" or entry.kind == LINK or os.lstat(path).st_mode & stat.S_IWRITE:
            raise
        if entry.kind == FILE and _unlinked_as_it_is(path):
            return
        if os.lstat(path).st_nlink > 1:
            raise  # to write to it here is to change it where its other name is
        os.chmod(path, stat.S_IWRITE)
        remove(path)


def _unlinked_as_it_is(path: Path) -> bool:
    """Delete a read-only file of Windows and leave the attribute alone, which is the file's under
    each name it has. False where the disk cannot, an older one, or another program has it open."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.HANDLE]  # fmt: skip
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                                  wintypes.DWORD]  # fmt: skip
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    file = kernel.CreateFileW(str(path), _TO_DELETE, _SHARED, None, _THERE, _NOT_FOLLOWED, None)
    if file == wintypes.HANDLE(-1).value:
        return False
    try:
        how = wintypes.DWORD(_READ_ONLY_TOO)
        return bool(kernel.SetFileInformationByHandle(file, _DISPOSITION, ctypes.byref(how),
                                                      ctypes.sizeof(how)))  # fmt: skip
    finally:
        kernel.CloseHandle(file)
