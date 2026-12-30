"""The folder of somebody else's paper: how one is made, and what is in it.

`confidential` finds the mark and stops what is for a model. Here the mark is written, and the
versions it lists are read. Nothing else rests on that list: a folder whose list cannot be read is
marked all the same.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator, Sequence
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


@dataclass(frozen=True)
class Started:
    """What `start` made, and what it left: the files it copied, still where they were, and the
    git repository the folder is in, where it is in one."""

    kept: Kept
    copied_from: list[Path]
    repository: Path | None


# ------------------------------------------------------------------------------------ start


def start(folder: Path, papers: Sequence[Path], today: date) -> Started:
    """Make `folder`, mark it, and copy `papers` in as its first version. Everything that could
    stop it is looked at before anything is written, and the mark is written before the paper."""
    folder = Path(os.path.abspath(folder))
    papers = [Path(os.path.abspath(paper)) for paper in papers]
    _can_be_taken(papers)
    _can_be_made(folder)
    files = [f"version-1/{paper.name}" for paper in papers]
    versions = [{"files": files}]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / MARK).open("xb") as mark:
            mark.write((_SAYS + _written(today, versions)).encode())
        _tell_claude_code(folder)
        (folder / "version-1").mkdir()
        for paper, file in zip(papers, files, strict=True):
            shutil.copyfile(paper, folder / file)
    except OSError as error:
        why = error.strerror or type(error).__name__
        raise ContractError(f"the paper could not be copied into {folder}: {why}. What is there "
                            "is marked; delete the folder and start again") from None  # fmt: skip
    kept = Kept(folder, today.isoformat(), versions)
    return Started(kept, papers, _above(folder, ".git"))


def _can_be_taken(papers: Sequence[Path]) -> None:
    if not papers:
        raise ContractError("name the paper: a file, or several with its supplements")
    for paper in papers:
        if not paper.is_file():
            what = "a folder: name the files in it" if paper.is_dir() else "not there"
            raise ContractError(f"{paper} is {what}. Nothing was made")
    names = [paper.name.casefold() for paper in papers]
    twice = next((paper for paper in papers if names.count(paper.name.casefold()) > 1), None)
    if twice is not None:
        raise ContractError(f"two of the files are named {twice.name}, and they would be one in "
                            "the folder. Nothing was made")  # fmt: skip


def _can_be_made(folder: Path) -> None:
    """Refuses a folder that `delete` could not take away whole, or that would not be apart."""
    found = marked(folder)
    if found is not None and not found.why:
        raise ContractError(f"{found}, and each such paper has a folder of its own. Nothing was "
                            "made")  # fmt: skip
    project = _above(folder, "paper.yaml")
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


def _above(folder: Path, name: str) -> Path | None:
    """The folder that holds `name`, from `folder` upwards, by its path and by where that leads."""
    real = Path(os.path.realpath(folder))
    return next((one for start in (folder, real) for one in (start, *start.parents)
                 if os.path.lexists(one / name)), None)  # fmt: skip


def _written(today: date, versions: list[dict[str, Any]]) -> str:
    import yaml

    return yaml.safe_dump({"since": today, "versions": versions}, sort_keys=False,
                          allow_unicode=True, width=1000)  # fmt: skip


def _tell_claude_code(folder: Path) -> None:
    """The rule by which Claude Code's own file tools stay out, in a session that starts here. A
    hook on them would start Python at each read, for everybody."""
    from manuscript_guard.vault import agent_rules

    settings, _missing = agent_rules.merged(folder / SETTINGS, list(RULES))
    agent_rules.write(folder / SETTINGS, settings)


def rules_elsewhere(folder: Path) -> list[str]:
    """The same for a session that starts elsewhere, to go in a person's own settings; empty where
    the folder's path cannot be written as a rule."""
    from manuscript_guard.vault import agent_rules

    try:
        return agent_rules.rules(folder)
    except agent_rules.Unspellable:
        return []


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
    return Kept(folder, since, versions, why, gone=[one for one in listed if one not in there],
                other=sorted(there - set(listed) - {MARK, str(SETTINGS)}))  # fmt: skip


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


def _inside(file: str) -> bool:
    path = PurePosixPath(file)
    return not (path.is_absolute() or ".." in path.parts or "\\" in file or ":" in file)


def _there(folder: Path) -> Iterator[str]:
    """Every file in the folder, as the list writes it. A link is one, and is not followed."""
    for where, folders, files in os.walk(folder):
        links = [one for one in folders if os.path.islink(os.path.join(where, one))]
        for name in (*files, *links):
            yield Path(where, name).relative_to(folder).as_posix()
