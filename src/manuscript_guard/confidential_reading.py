"""What `audit` and `compare` read of a folder marked as somebody else's paper.

Given the folder, `audit` reads the newest version its list names, and `compare` the last two, with
the authors' letter and the person's comments between them. What is given by hand goes before what
is listed, and where the list does not say, nothing is guessed. What they write outside the folder
is said to have no mark.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.confidential import MARK, Marked, marked, near
from manuscript_guard.contracts import ContractError

#: The kinds of file `compare` reads a letter and comments from (`comparing.letters`).
_LETTERS = frozenset({".docx", ".md", ".markdown", ".txt"})


@dataclass(frozen=True)
class Version:
    """A version of the list, its files being there."""

    folder: Path
    number: int
    files: tuple[Path, ...]
    letter: Path | None
    comments: Path | None

    def named(self, path: Path) -> str:
        return path.relative_to(self.folder).as_posix()


def find_files(args: argparse.Namespace, command: str) -> None:
    """A marked folder in the `args` of `audit` or `compare` replaced by the files its list names,
    each said. An error where the list does not say them all."""
    for line in _audits(args) if command == "audit" else _compares(args):
        print(f"manuscript-guard {command}: {line}", file=sys.stderr)


@contextlib.contextmanager
def said_of_what_is_written(args: argparse.Namespace, command: str) -> Iterator[None]:
    """Says, once `audit` or `compare` has read a paper of a marked folder, which of the files it
    wrote are outside of it."""
    given = [path for value in vars(args).values()
             for path in (value if isinstance(value, list) else [value])
             if isinstance(path, Path)]  # fmt: skip
    there = {path for path in given if path.exists()}
    yield
    outside = [path for path in dict.fromkeys(given)
               if path not in there and path.exists() and marked(path) is None]  # fmt: skip
    if not outside or not any(map(_holds_theirs, there)):
        return
    for path in outside:
        print(f"manuscript-guard {command}: {path} is outside the marked folder, so it has no "
              "mark: no agent is kept from it, and it stays when the folder is deleted",
              file=sys.stderr)  # fmt: skip


def _holds_theirs(path: Path) -> bool:
    """Whether what was read of `path` may be of a marked folder: it is in one, or one is below it,
    since a folder is read with all that is in it."""
    if marked(path) is not None:
        return True
    looked: dict[str, Marked | None] = {}
    below = (near(str(one), looked) for one in (path.rglob("*") if path.is_dir() else ()))
    return any(found is not None and not found.why for found in below)


def _is_marked(path: Path) -> bool:
    """Whether `path` is the marked folder itself: what stands below it is given by hand."""
    return path.is_dir() and os.path.lexists(path / MARK)


# ---------------------------------------------------------------------------------- `audit`


def _audits(args: argparse.Namespace) -> list[str]:
    papers, said = [], []
    for path in args.paper:
        if not _is_marked(path):
            papers.append(path)
            continue
        newest = versions_in(path)[-1]
        read = [file for file in newest.files if is_a_paper(file)]
        left = [file for file in newest.files if file not in read and not is_an_input(file)]
        left += [file for file in (newest.letter, newest.comments) if file is not None]
        if not read:
            raise ContractError(f"version {newest.number} in {path} has no file that audit reads "
                                "(.docx, .md, .txt, .tex or .pdf)")  # fmt: skip
        said += [f"version {newest.number} of the list in {path}: {_names(newest, read)}",
                 *_not_read(newest, left)]  # fmt: skip
        papers += read
    args.paper = papers
    return said


def is_a_paper(file: Path) -> bool:
    from manuscript_guard.audit import PAPER_SUFFIXES

    return file.suffix.lower() in PAPER_SUFFIXES and not is_an_input(file)


def is_an_input(file: Path) -> bool:
    """A `.tex` that starts no document: it is read where another inputs it."""
    from manuscript_guard.auditing.latex import is_entry

    return file.suffix.lower() == ".tex" and not is_entry(file)


# --------------------------------------------------------------------------------- `compare`


def _compares(args: argparse.Namespace) -> list[str]:
    if args.new is not None:
        return []
    if not _is_marked(args.old):
        raise ContractError("name the version before and the revised one, or the folder of a "
                            "paper a journal sent (`manuscript-guard confidential`), which lists "
                            "both")  # fmt: skip
    folder, versions = args.old, versions_in(args.old)
    if len(versions) < 2:
        raise ContractError(f"{folder} holds one version, and there is none to compare it with: "
                            "add the next with `manuscript-guard confidential add`")  # fmt: skip
    old, new = versions[-2:]
    args.old, args.new = old.files[0], new.files[0]
    said = [f"version {one.number} of the list in {folder}: {one.named(one.files[0])}"
            for one in (old, new)]  # fmt: skip
    for one in (old, new):
        beside = one.letter if one is old else one.comments
        said += _not_read(one, [*one.files[1:], *([beside] if beside is not None else [])])
    for name, one, listed in (("response", new, new.letter), ("comments", old, old.comments)):
        if getattr(args, name) is not None or listed is None:
            continue
        if listed.suffix.lower() in _LETTERS:
            setattr(args, name, listed)
            said.append(f"  with {one.named(listed)}")
        else:
            said += _not_read(one, [listed])
    return said


# ---------------------------------------------------------------------------------- the list


def versions_in(folder: Path) -> list[Version]:
    """The versions in the list of a marked folder, the newest last. An error where the list cannot
    be read, or where a file of the last two is gone: a report on the rest would be taken for a
    report on the whole."""
    from manuscript_guard.confidential_folder import show

    kept = show(folder)
    if kept.versions is None:
        raise ContractError(f"{folder} is marked as somebody else's paper, but {kept.why}: name "
                            "the paper's files yourself")  # fmt: skip
    found = [Version(folder, number, tuple(folder / file for file in version["files"]),
                     *(folder / version[one] if one in version else None
                       for one in ("letter", "comments")))
             for number, version in enumerate(kept.versions, start=1)]  # fmt: skip
    gone = [one.named(file) for one in found[-2:] for file in one.files if not file.is_file()]
    if gone:
        raise ContractError(f"{folder}: its list names {', '.join(gone)}, which is not there. Put "
                            "it back, or name the paper's files yourself")  # fmt: skip
    return found


def _names(version: Version, files: list[Path]) -> str:
    return ", ".join(map(version.named, files))


def _not_read(version: Version, files: list[Path] | tuple[Path, ...]) -> list[str]:
    return [f"  not read here: {_names(version, list(files))}"] if files else []
