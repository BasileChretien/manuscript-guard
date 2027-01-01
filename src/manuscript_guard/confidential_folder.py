"""The folder of somebody else's paper: how one is made, what is added to it, and what is in it.

`confidential` finds the mark and stops what is for a model. Here the mark is written, and the
versions it lists are read. Nothing else rests on that list: a folder whose list cannot be read is
marked all the same.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

from manuscript_guard.confidential import MARK, marked
from manuscript_guard.contracts import ContractError

SCHEMA = "manuscript-guard/confidential/1"
#: Where Claude Code reads a folder's own settings. In them `/**` is the folder a session starts
#: in, with all that is below it (its permissions page, read 2026-12-30).
SETTINGS = PurePosixPath(".claude/settings.json")
RULES = ("Read(/**)", "Edit(/**)")

_SAYS = f"""\
# Somebody else wrote the paper in this folder, and it was sent in confidence.
# While this file is here, manuscript-guard gives nothing of the folder to a review panel, to the
# app's assistant or to an agent that it recognises. That the file is here is what counts, and not
# what it holds. The list below says which files are the paper, so that they need not be named each
# time.
# `manuscript-guard confidential show` prints it.
schema: {SCHEMA}
"""
#: Where what a model on this computer said of the paper is kept (`confidential_model.py`).
READINGS = "readings"
_READING = re.compile(rf"{READINGS}/([1-9]\d{{0,8}})\.json")


@dataclass(frozen=True)
class Kept:
    """A marked folder. `versions` is None where the mark holds no list that can be read, and
    `why` then says so. `gone` are the files it lists that are not there, and `other` those that
    are there and in no list."""

    folder: Path
    since: str | None
    versions: list[dict[str, Any]] | None
    why: str | None = None
    gone: list[str] = field(default_factory=list)
    other: list[str] = field(default_factory=list)
    #: What a model on this computer said of the paper, a file for each reading.
    readings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Started:
    """What `start` made, and what it left: the files it copied, still where they were, and the
    git repository the folder is in, where it is in one."""

    kept: Kept
    copied_from: list[Path]
    repository: Path | None


@dataclass(frozen=True)
class Added:
    """What `add` put in the list: the version its files are of, or that the letter or the comments
    go with, and the files it copied, still where they were."""

    kept: Kept
    version: int
    copied_from: list[Path]


# ------------------------------------------------------------------------------------ start


def start(folder: Path, papers: Sequence[Path], today: date) -> Started:
    """Make `folder`, mark it, and copy `papers` in as its first version. Everything that could
    stop it is looked at before anything is written, and the mark is written before the paper."""
    folder = Path(os.path.abspath(folder))
    papers = [Path(os.path.abspath(paper)) for paper in papers]
    _can_be_taken(papers)
    _can_be_made(folder)
    files = [_listable(f"version-1/{paper.name}") for paper in papers]
    versions = [{"files": files}]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / MARK).open("xb") as mark:
            mark.write((_SAYS + _written(today, versions)).encode())
        tell_claude_code(folder)
        (folder / "version-1").mkdir()
        for paper, file in zip(papers, files, strict=True):
            shutil.copyfile(paper, folder / file)
    except OSError as error:
        why = error.strerror or type(error).__name__
        raise ContractError(f"the paper could not be copied into {folder}: {why}. What is there "
                            "is marked; delete the folder and start again") from None  # fmt: skip
    kept = Kept(folder, today.isoformat(), versions)
    return Started(kept, papers, above(folder, ".git"))


def _can_be_taken(papers: Sequence[Path]) -> None:
    if not papers:
        raise ContractError("name the paper: a file, or several with its supplements")
    _are_files(papers)
    for paper in papers:
        _can_be_copied(paper)


def _can_be_copied(file: Path) -> None:
    """A file is known by its name alone, so one of these would mark the folder it is copied to,
    or make a project of it, and `delete` takes away no folder that holds either."""
    if file.name.casefold() in (MARK, "paper.yaml"):
        raise ContractError(f"{file} is not copied in: {file.name} is the name of a file that says "
                            "what the folder it is in holds. Give it another name. Nothing was "
                            "changed")  # fmt: skip


def _are_files(papers: Sequence[Path]) -> None:
    for paper in papers:
        if not paper.is_file():
            what = "a folder: name the files in it" if paper.is_dir() else "not there"
            raise ContractError(f"{paper} is {what}. Nothing was changed")
    names = [paper.name.casefold() for paper in papers]
    twice = next((paper for paper in papers if names.count(paper.name.casefold()) > 1), None)
    if twice is not None:
        raise ContractError(f"two of the files are named {twice.name}, and they would be one in "
                            "the folder. Nothing was changed")  # fmt: skip


def _can_be_made(folder: Path) -> None:
    """Refuses a folder that `delete` could not take away whole, or that would not be apart."""
    found = marked(folder)
    if found is not None and not found.why:
        raise ContractError(f"{found}, and each such paper has a folder of its own. Nothing was "
                            "made")  # fmt: skip
    project = above(folder, "paper.yaml")
    if project is not None:
        raise ContractError(f"{folder} is inside the project {project}, and what works on a "
                            "project works on all of its folder. Keep the paper elsewhere. "
                            "Nothing was made")  # fmt: skip
    if folder.exists() and not folder.is_dir():
        raise ContractError(f"{folder} is a file. Nothing was made")
    if folder.is_dir() and any(folder.iterdir()):
        raise ContractError(f"{folder} is not empty. Name a new folder: it holds this paper and "
                            "nothing else, so that it can be deleted whole. Nothing was "
                            "made")  # fmt: skip


def above(folder: Path, name: str) -> Path | None:
    """The folder that holds `name`, from `folder` upwards, by its path and by where that leads."""
    real = Path(os.path.realpath(folder))
    return next((one for start in (folder, real) for one in (start, *start.parents)
                 if os.path.lexists(one / name)), None)  # fmt: skip


def _written(since: date | str, versions: list[dict[str, Any]]) -> str:
    import yaml

    return yaml.safe_dump({"since": since, "versions": versions}, sort_keys=False,
                          allow_unicode=True, width=1000)  # fmt: skip


def tell_claude_code(folder: Path) -> None:
    """The rule by which Claude Code's own file tools stay out, in a session that starts here. A
    hook on them would start Python at each read, for everybody."""
    from manuscript_guard.vault import agent_rules

    settings, missing = agent_rules.merged(folder / SETTINGS, list(RULES))
    if missing:
        agent_rules.write(folder / SETTINGS, settings)


def rules_elsewhere(folder: Path) -> list[str]:
    """The same for a session that starts elsewhere, to go in a person's own settings; empty where
    the folder's path cannot be written as a rule."""
    from manuscript_guard.vault import agent_rules

    try:
        return agent_rules.rules(folder)
    except agent_rules.Unspellable:
        return []


# ------------------------------------------------------------------------------------- add


def add(path: Path, files: Sequence[Path], letter: Path | None,
        comments: Path | None) -> Added:  # fmt: skip
    """Add to the list of the marked folder that `path` is, or is in: `files` as its next version,
    the authors' `letter` to the newest version once they are, and the person's `comments` to the
    newest before them. A file that is in the folder is listed where it stands, and another is
    copied in. Nothing there is written over, and what fails on the way is taken back."""
    kept = show(path)
    if kept.versions is None:
        raise ContractError(f"{kept.folder}: {kept.why}. Nothing was added")
    if not files and letter is None and comments is None:
        raise ContractError("there is nothing to add: name the next version's files with "
                            "--version, or a --letter or --comments")  # fmt: skip
    listing = _Listing(kept.folder, kept.versions)
    if comments is not None:
        listing.goes_with("comments", comments)
    if files:
        listing.versions.append({"files": []})
        listing.versions[-1]["files"] = [listing.place(file) for file in files]
    if letter is not None:
        listing.goes_with("letter", letter)
    of = len(listing.versions)
    listing.keep(kept.since)
    return Added(show(kept.folder), of, [source for source, _file in listing.copies])


class _Listing:
    """The list as it is to be, and what is to be copied for it. Nothing is written before
    `keep`."""

    def __init__(self, folder: Path, versions: list[dict[str, Any]]) -> None:
        self.folder = folder
        self.before = versions
        self.versions = [dict(version) for version in versions]
        self.copies: list[tuple[Path, str]] = []

    def goes_with(self, what: str, file: Path) -> None:
        """`file` is the newest version's letter or comments."""
        if what in self.versions[-1]:
            raise ContractError(f"version {len(self.versions)} has {_ONE[what]} already, "
                                f"{self.versions[-1][what]}. Nothing was added")  # fmt: skip
        self.versions[-1][what] = self.place(file)

    def place(self, file: Path) -> str:
        """Where a file of the newest version is, from the folder, and that it can go there."""
        file = Path(os.path.abspath(file))
        _are_files([file])
        here = _in_it(self.folder, file)
        at = _listable(here or f"version-{len(self.versions)}/{file.name}")
        folded = at.casefold()
        if folded == MARK or folded == str(SETTINGS).casefold():
            raise ContractError(f"{file} is the mark, or a setting that goes with it. Nothing was "
                                "added")  # fmt: skip
        if folded in {to.casefold() for _source, to in self.copies}:
            raise ContractError(f"two of the files are named {file.name}, and they would be one in "
                                "the folder. Nothing was added")  # fmt: skip
        if here and folded in {one.casefold() for version in self.versions
                               for one in _files(version)}:  # fmt: skip
            raise ContractError(f"{at} is in the list already. Nothing was added")
        if not here:
            if os.path.lexists(self.folder / at):
                raise ContractError(f"{at} is there already, and add writes over nothing. Nothing "
                                    "was added")  # fmt: skip
            _can_be_copied(file)
            self.copies.append((file, at))
        return at

    def keep(self, since: str | None) -> None:
        """Copy what is to be copied, then put the list in the place of the one before. The mark is
        there all the while, and what another put there meanwhile is neither written over nor taken
        back."""
        made: list[Path] = []
        new = self.folder / f"{MARK}.new"
        try:
            for source, at in self.copies:
                to = self.folder / at
                if not to.parent.is_dir():
                    to.parent.mkdir()
                    made.append(to.parent)
                with to.open("xb"):
                    made.append(to)
                shutil.copyfile(source, to)
            with new.open("xb") as listing:
                made.append(new)
                listing.write((_SAYS + _written(_day(since), self.versions)).encode())
            if _read(self.folder / MARK)[:2] != (since, self.before):
                raise ContractError(f"the list of {self.folder} was changed meanwhile, by another "
                                    "add or by hand. Nothing was added: run it again")  # fmt: skip
            os.replace(new, self.folder / MARK)
        except BaseException as error:
            for path in reversed(made):
                with contextlib.suppress(OSError):
                    path.rmdir() if path.is_dir() else path.unlink(missing_ok=True)
            if not isinstance(error, OSError):
                raise
            if isinstance(error, FileExistsError):
                raise ContractError(f"{error.filename} is there already: another add put it there, "
                                    "or one that was stopped left it. Nothing was "
                                    "added") from None  # fmt: skip
            why = error.strerror or type(error).__name__
            raise ContractError(f"{self.folder} could not be written in: {why}. Nothing was "
                                "added") from None  # fmt: skip


_ONE = {"letter": "a letter", "comments": "comments"}


def _in_it(folder: Path, file: Path) -> str | None:
    """`file` as the folder itself names it, or None where it is not in there. It may be given in
    other capitals, where the system takes them for the same, and either through a link."""
    top, at = os.path.realpath(folder), Path(os.path.realpath(file.parent), file.name)
    there = [(Path(top, one), one) for one in _there(folder)]
    same = [one for path, one in there if path == at] or [
        one for path, one in there if _folded(path) == _folded(at) and os.path.samefile(path, at)
    ]
    return same[0] if same else None


def _folded(path: Path) -> str:
    return unicodedata.normalize("NFC", str(path)).casefold()


def _day(since: str | None) -> date | str:
    try:
        return date.fromisoformat(since or "")
    except ValueError:
        return since or ""


# ------------------------------------------------------------------------------------- show


def show(path: Path) -> Kept:
    """What is in the marked folder that `path` is, or is in."""
    found = marked(path)
    if found is None or found.why:
        raise ContractError(str(found) if found is not None else
                            f"{path} is in no folder marked as somebody else's paper: there is no "
                            f"{MARK} in it or above it")  # fmt: skip
    folder = found.folder
    since, versions, why = _read(folder / MARK)
    listed = [file for version in versions or [] for file in _files(version)]
    there = set(_there(folder))
    readings = readings_in(there - set(listed))
    return Kept(folder, since, versions, why, gone=[one for one in listed if one not in there],
                other=sorted(there - {*listed, *readings, MARK, str(SETTINGS)}),
                readings=readings)  # fmt: skip


def readings_in(files: Iterable[str]) -> list[str]:
    """Those of `files`, by their paths from the folder, that `confidential read` made."""
    found = [one for one in files if _READING.fullmatch(one)]
    return sorted(found, key=lambda one: int(_READING.fullmatch(one)[1]))


def _read(mark: Path) -> tuple[str | None, list[dict[str, Any]] | None, str | None]:
    """Since when, the versions, and why there are none to be read."""
    from manuscript_guard.contracts._schema import read_structured, validate

    try:
        held = read_structured(mark)
    except (ContractError, OSError) as error:
        return None, None, f"its list cannot be read ({error})"
    if not isinstance(held, dict) or held.get("schema") != SCHEMA:
        return None, None, f"its list is not one this version reads ({SCHEMA})"
    wrong = validate(held, "confidential-paper", mark).findings
    if wrong:
        return None, None, f"its list is not as it was written: {wrong[0].message}"
    outside = next((one for version in held["versions"] for one in _files(version)
                    if not _inside(one)), None)  # fmt: skip
    if outside is not None:
        return None, None, "its list names a file outside the folder"
    return str(held["since"]), held["versions"], None


def _files(version: dict[str, Any]) -> list[str]:
    """The files of a version: the paper's, then the letter and the comments that go with it."""
    return [*version["files"], *(version[one] for one in ("letter", "comments") if one in version)]


def _listable(at: str) -> str:
    if _inside(at):
        return at
    raise ContractError(f"{at} has a colon or a backslash in it, which the folder's list cannot "
                        "hold: name a copy without it. Nothing was changed")  # fmt: skip


def _inside(file: str) -> bool:
    path = PurePosixPath(file)
    return not (path.is_absolute() or ".." in path.parts or "\\" in file or ":" in file)


def _there(folder: Path) -> Iterator[str]:
    """Every file in the folder, as the list writes it. A link is one, and is not followed."""
    for where, folders, files in os.walk(folder):
        links = [one for one in folders if os.path.islink(os.path.join(where, one))]
        for name in (*files, *links):
            yield Path(where, name).relative_to(folder).as_posix()
