"""Where a file an analysis declares it read is read, and the path it is recorded under.

The Python emitter's rules. R's `mg_input_full`, `mg_input_clash` and `mg_input_path` mirror
them and must stay identical to them (F07 of the Known-gaps triage; Basile, 2026-12-14):

- A relative path is read from the project root, wherever the analysis runs. Where the folder
  it runs in holds another file under that name, or the only one, the script's own reading of
  the path opens that one, and the emitter refuses rather than record the root's.
- `~` alone or before a separator is the home folder, as the language names it: R's
  `path.expand`, Python's `expanduser`. `~raw` is a name like any other.
- The names up to the last ".." are resolved as the system resolves them: on Linux and
  macOS, `a/link/..` is the folder above the link's target, and Windows collapses ".." as
  text before it follows a link. The names after it are kept, so that a file that is itself
  a link, as a git-annex input is, is recorded under its own name.
- Inside the project, each name is recorded as its folder lists it: on a system that ignores
  case, one file spelt in two cases is one input, under the name a clone gives it.
"""

from __future__ import annotations

import os
from pathlib import Path


def expand_home(path: str | os.PathLike) -> Path:
    """`path` with a leading `~` alone or before a separator as the home folder."""
    text = os.fspath(path)
    separators = ("/", "\\") if os.name == "nt" else ("/",)
    if text == "~" or (text[:1] == "~" and text[1:2] in separators):
        return Path(os.path.expanduser(text))
    return Path(text)


def read_at(path: str | os.PathLike, root: Path) -> Path:
    """Where an input is read: as written where it is absolute, otherwise from `root`."""
    given = expand_home(path)
    return given if given.is_absolute() else root / given


def clash(path: str | os.PathLike, root: Path) -> str | None:
    """Why a relative input cannot be recorded from `root`: the folder the analysis runs in
    holds another file under that name, or the only one; None where it holds none, or the
    same file, through a link or as the root itself."""
    given = expand_home(path)
    if given.is_absolute():
        return None
    try:
        here = Path.cwd() / given
    except OSError:  # the folder the analysis runs in is gone: nothing there to open
        return None
    there = root / given
    if not here.exists() or (there.exists() and os.path.samefile(here, there)):
        return None
    named = given.as_posix()
    if there.exists():
        at_root, held = f"{there}", "another file of that name"
    else:
        at_root, held = f"where there is no {named}", "one"
    return (f"{named}: the emitter reads a relative path from the project root, {at_root}, "
            f"and the folder the analysis runs in holds {held}, {here}, which the script's "
            "own reading of the path opens. Run the analysis from the project root, or give "
            "the path in full")


def from_root(path: Path, root: Path) -> str:
    """`path` from `root`, with "." and ".." collapsed as text, or whole where it is on
    another drive."""
    full = os.path.normpath(path)
    try:
        return os.path.relpath(full, root).replace("\\", "/")
    except ValueError:  # on another drive than the project
        return Path(full).as_posix()


def outside(recorded: str) -> bool:
    """Whether a recorded path is outside the project: above it, or on another drive."""
    return recorded == ".." or recorded.startswith(("../", "/")) or recorded[1:2] == ":"


def as_the_system_reads(written: Path) -> Path:
    """`written` with the names up to its last ".." resolved as Linux and macOS resolve them,
    links and all, and the rest kept; as written on Windows, which collapses ".." as text."""
    parts = written.parts
    if os.name == "nt" or ".." not in parts:
        return written
    last = len(parts) - 1 - parts[::-1].index("..")
    return Path(os.path.realpath(Path(*parts[: last + 1])), *parts[last + 1 :])


def in_disk_case(recorded: str, root: Path) -> str:
    """`recorded`, a path inside `root`, with each name as its folder lists it. A name the
    folder lists as written is kept; one it lists once in other capitals takes the folder's
    spelling; from the first it lists in neither way, the rest is kept as written. Nothing
    changes where the path as written names no file, as on a system that tells case apart."""
    if recorded in ("", ".") or not os.path.lexists(root / recorded):
        return recorded
    names = recorded.split("/")
    folder = root
    for at, name in enumerate(names):
        try:
            listed = os.listdir(folder)
        except OSError:
            return recorded
        if name not in listed:
            others = [entry for entry in listed if entry.lower() == name.lower()]
            if len(others) != 1:
                return recorded
            names[at] = others[0]
        folder = folder / names[at]
    return "/".join(names)


def recorded_path(path: str | os.PathLike, root: Path) -> str:
    """The path an input is recorded under: from the project root, with "." and ".."
    collapsed as the system reads them (`as_the_system_reads`), so that one file spelt two
    ways is one input (the review of 76880fc3, #392), in the case its folders list it
    (`in_disk_case`). No link after the last ".." is followed: a git-annex input is a link
    into .git/annex, and its own path is the one that names it. Where the path as written
    leaves the project, as one written through a link to it does (a home folder that is a
    link, on a cluster), the folder it is in is resolved, as the root is, and the name kept
    (round 1 of #409). R's `mg_input_path` is the same."""
    written = as_the_system_reads(read_at(path, root))
    recorded = from_root(written, root)
    if outside(recorded):
        inside = from_root(Path(os.path.realpath(written.parent)) / written.name, root)
        if outside(inside):
            return recorded
        recorded = inside
    return in_disk_case(recorded, root)


__all__ = ["as_the_system_reads", "clash", "expand_home", "from_root", "in_disk_case",
           "outside", "read_at", "recorded_path"]
