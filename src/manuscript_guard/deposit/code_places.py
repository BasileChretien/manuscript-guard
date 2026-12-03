"""A path as a script's code writes it, and the project's files it may lead to.

`Place` is a path the reading could work out without running anything: `"lib/helpers.R"`,
`Path(__file__).parent.parent / "lib"`, `here::here("R", "fit.R")`. A path it could not work
out is no `Place` at all, and is said as unread. `Tree` looks the project's files up as they
are named on the disk, and nowhere else: a path that leads out of the project is said to, and
the file there is not asked for.
"""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

FILE, FOLDER = "file", "folder"


@dataclass(frozen=True)
class Place:
    """A path a script's code gives: from the project's root where `anchored`, otherwise as
    written, relative to where the script runs or absolute."""

    path: str
    anchored: bool = False


@dataclass(frozen=True)
class Load:
    """Code a script loads by a path: where, or None where the code computes it; the line;
    what the script does with it; whether it can do without it; and what the path names: a
    `file`, the R files of a folder (`flat`, or `deep` with those below it), a `box` module
    or an R `package`'s source folder."""

    place: Place | None
    line: int | None
    verb: str
    optional: bool = False
    kind: str = "file"


def joined(first: Place, *rest: Place) -> Place:
    """The paths joined, as both languages join them: a later absolute one starts again."""
    out = first
    for part in rest:
        if part.anchored or absolute(part.path):
            out = part
        else:
            out = Place(posixpath.join(slashed(out.path), slashed(part.path)), out.anchored)
    return out


def above(place: Place) -> Place:
    """The folder a path is in."""
    return Place(posixpath.normpath(posixpath.join(slashed(place.path) or ".", "..")),
                 place.anchored)  # fmt: skip


def slashed(text: str) -> str:
    return text.replace("\\", "/")


def absolute(text: str) -> bool:
    """Whether a path is absolute on any system: from a root, a drive or a home folder."""
    plain = slashed(text)
    return plain.startswith(("/", "~")) or bool(PureWindowsPath(plain).drive)


def outside(path: str) -> bool:
    return path == ".." or path.startswith("../")


class Tree:
    """The project's files, looked up by name: each as the disk spells it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._listed: dict[str, dict[str, str]] = {}

    def names(self, folder: str) -> dict[str, str]:
        """What a folder of the project holds, each name with whether it is a file or a
        folder: nothing for one that is not there or cannot be read."""
        if folder not in self._listed:
            held: dict[str, str] = {}
            try:
                with os.scandir(self.root / folder if folder else self.root) as entries:
                    for entry in entries:
                        held[entry.name] = FOLDER if entry.is_dir() else FILE
            except OSError:
                held = {}
            self._listed[folder] = held
        return self._listed[folder]

    def _found(self, path: str, kind: str) -> str | None:
        at = ""
        parts = [part for part in path.split("/") if part not in ("", ".")]
        for number, part in enumerate(parts):
            wanted = kind if number == len(parts) - 1 else FOLDER
            held = self.names(at)
            if held.get(part) != wanted:
                part = self._other_case(at, part, wanted)  # noqa: PLW2901
                if part is None:
                    return None
            at = f"{at}/{part}" if at else part
        return at if parts or kind == FOLDER else None

    def _other_case(self, folder: str, name: str, kind: str) -> str | None:
        """The name as the disk spells it, where the system ignores case and the script does
        not write it so."""
        for held, what in self.names(folder).items():
            if what == kind and held.casefold() == name.casefold():
                return held if (self.root / folder / name).exists() else None
        return None

    def file(self, path: str) -> str | None:
        """The file at `path`, from the project's root, spelt as the disk spells it."""
        return None if outside(path) else self._found(path, FILE)

    def folder(self, path: str) -> str | None:
        return None if outside(path) else self._found(path, FOLDER)

    def r_files(self, folder: str, *, deep: bool = False) -> list[str]:
        """The R files of a folder, and with `deep` of the folders below it."""
        found = []
        for name, what in sorted(self.names(folder).items()):
            at = f"{folder}/{name}" if folder else name
            if what == FILE and name.lower().endswith(".r"):
                found.append(at)
            elif what == FOLDER and deep and not name.startswith("."):
                found += self.r_files(at, deep=True)
        return found

    def own(self, text: str) -> str | None:
        """An absolute path that leads into the project, from its root; None where it leads
        elsewhere. Read from its words: nothing outside the project is looked at."""
        if slashed(text).startswith("~"):
            return None
        given = os.path.normcase(os.path.normpath(text))
        root = os.path.normcase(os.path.normpath(self.root))
        if given == root:
            return ""
        if not given.startswith(root + os.sep):
            return None
        return slashed(os.path.normpath(text)[len(os.path.normpath(self.root)) + 1 :])

    def candidates(self, place: Place, bases: tuple[str, ...]) -> list[str]:
        """Where a path may lead, from the project's root, in the order it is looked for; one
        that leads out of the project begins with `..`. Empty for an absolute path that
        leads elsewhere."""
        text = slashed(place.path)
        if place.anchored:
            return [posixpath.normpath(text.lstrip("/") or ".")]
        if absolute(text):
            own = self.own(place.path)
            return [] if own is None else [posixpath.normpath(own or ".")]
        out: list[str] = []
        for base in bases:
            at = posixpath.normpath(posixpath.join(base, text) or ".")
            if at not in out:
                out.append(at)
        return out


__all__ = ["FILE", "FOLDER", "Load", "Place", "Tree", "above", "absolute", "joined", "outside",
           "slashed"]  # fmt: skip
