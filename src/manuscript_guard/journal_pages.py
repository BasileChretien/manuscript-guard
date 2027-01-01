"""A journal's profile begun with no rule in it, and a further page of its instructions added.

`journal --template` copies a template whose examples are live rules: 250 words in the abstract, 40
references. Somebody who is shown their journal's rules one by one cannot begin with those. `begin`
writes the journal's name, the address of its page, the day and, where the page is given, its
digest: nothing the paper is held to.

A journal can have several pages of instructions. `add` stores a further one beside the first and
lists it under `pages:`. They are not joined into one text, which would lose which of them is to be
read again. The profile keeps every other byte, as `paper.yaml` does under `set`: one that cannot
be written so is refused, and nothing is stored.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from manuscript_guard import paper_edit
from manuscript_guard.ai_use_declared import _ends_in_a_comment, _last_line_end
from manuscript_guard.auditing.unpack import _DEVICES
from manuscript_guard.contracts._schema import ContractError, _plain, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.journal import TEMPLATE, profile_path
from manuscript_guard.gates.journal_quotes import (
    PAGES,
    Stored,
    _inside,
    page_digest,
    pages_of,
    read_page,
    store_page,
    stored_text,
)
from manuscript_guard.journal_form import SCHEMA
from manuscript_guard.paper_edit import written
from manuscript_guard.text_files import TextFiles

KEY = "pages"
#: A profile's name, which is a file's: letters, digits, and `.`, `_` or `-` after the first.
_SLUG = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9_-])?")
#: The address of a page: on the web, with no space in it.
_ADDRESS = re.compile(r"https?://[^\s/?#]+\S*", re.IGNORECASE)


class Refused(Exception):
    """Nothing was written, and the message says why."""


class AlreadyThere(Refused):
    """The journal has a profile, or the page is one of its pages already."""


@dataclass(frozen=True)
class Begun:
    """A profile `begin` wrote, and the page stored with it, where one was given."""

    path: Path
    page: Stored | None


@dataclass(frozen=True)
class Added:
    """A page `add` stored, and the profile that lists it."""

    profile: Path
    page: Path
    digest: str
    lines: int


def begin(project: Project, slug: str, name: str, address: str, saved: Path | None = None, *,
          replace: bool = False) -> Begun:  # fmt: skip
    """Write the profile of `slug` with the journal's name, the address of its page and today's
    date, and no rule; and store `saved`, the page, first, so that a page refused leaves no profile
    behind. Raises Refused, and what `store_page` raises."""
    if not _SLUG.fullmatch(slug) or slug.casefold() == TEMPLATE.casefold() or (
        slug.partition(".")[0].upper() in _DEVICES
    ):  # fmt: skip
        raise Refused(
            f"{slug!r} cannot name a profile, whose file has its name: letters without accents, "
            "digits, and hyphens between them, such as journal-of-examples"
        )
    name, address = _one_line(name, "the journal's name"), _address(address)
    path = project.root / "profiles" / "journals" / f"{slug}.yaml"
    if path.exists():
        raise AlreadyThere(f"{_shown(path, project)} is there already, and is not written over")
    kept = (project.root / PAGES / f"{slug}.txt").exists()
    page = store_page(project, saved, slug, replace=replace) if saved is not None else None
    lines = [
        f"schema: {SCHEMA}",
        f"name: {written(name)}",
        f"source_url: {written(address)}",
        f"retrieved_on: {date.today().isoformat()}",
        *([f"page_sha256: {written(page.digest)}"] if page else ()),
    ]
    text = "\n".join(lines) + "\n"
    wrong = validate(_plain(yaml.safe_load(text)), "journal", path)
    if not wrong.ok:  # pragma: no cover - what was typed is held above
        raise Refused("; ".join(str(finding.message) for finding in wrong.findings))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as out:
            out.write(text)
    except FileExistsError:
        raise AlreadyThere(
            f"{_shown(path, project)} is there already, and is not written over") from None
    except OSError as exc:
        if page is not None and not kept:
            with contextlib.suppress(OSError):
                page.path.unlink()
        raise Refused(f"{_shown(path, project)} could not be written: "
                      f"{exc.strerror or exc}") from None  # fmt: skip
    return Begun(path, page)


def add(project: Project, slug: str, saved: Path, address: str) -> Added:
    """Store `saved`, a further page of the journal's instructions, beside the first, and list it
    under `pages:` in the profile, with its address, today's date and its digest. Raises Refused
    where the profile is not there, is not valid or cannot be written with every other byte kept,
    where its first page is not stored, or where it has this page already; what `read_page` raises;
    and a ContractError where the profile cannot be written, or was changed meanwhile."""
    address = _address(address)
    path = profile_path(project, slug)
    if path is None or not _inside(path, project.root):
        raise Refused(f"there is no profile of {slug} in the project to add a page to: begin one "
                      "with --begin")  # fmt: skip
    files = TextFiles.at([path], project.root)  # before anything of it is read
    document = read_structured(path)
    wrong = validate(document, "journal", path)
    if not wrong.ok:
        raise Refused("; ".join(str(finding.message) for finding in wrong.findings))
    general = [page for page in pages_of(project, slug, document) if page.general]
    if stored_text(general[0]) is None:
        raise Refused("the first page of the journal's instructions is not stored: store it with "
                      "--store, and add the others to it")  # fmt: skip
    page_text = read_page(saved)
    digest = page_digest(page_text)
    for page in general:
        there = stored_text(page)
        if there is not None and page_digest(there) == digest:
            raise AlreadyThere(f"this page is stored already, at {_shown(page.path, project)}")
        if page.url == address:
            raise AlreadyThere(
                f"{_shown(page.path, project)} is stored as the page at {address} already. To put "
                "the page as it is now in its place: --store <file> --replace"
                + ("" if page.instructions else f" --page {_shown(page.path, project)}")
            )
    where = _free(project, slug, {page.path for page in pages_of(project, slug, document)})
    entry = {"page_file": where.relative_to(project.root).as_posix(), "source_url": address,
             "retrieved_on": date.today().isoformat(), "page_sha256": digest}  # fmt: skip
    try:
        mark, text = paper_edit.read(path)
        listed = with_entry(text, entry)
    except paper_edit.Refused as exc:
        # `paper_edit` is `set`'s, and says so.
        raise Refused(f"{_shown(path, project)} was not written: "
                      + str(exc).replace("`set`", "`journal`")) from None  # fmt: skip
    files.writable([path])
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        with where.open("x", encoding="utf-8", newline="\n") as out:
            out.write(page_text)
    except OSError as exc:
        raise Refused(f"{_shown(where, project)} could not be written: "
                      f"{exc.strerror or exc}") from None  # fmt: skip
    try:
        files.write({path: (mark + listed).encode("utf-8")})
    except ContractError:
        # A page the profile does not name is one that nothing is held to.
        with contextlib.suppress(OSError):
            where.unlink()
        raise
    return Added(path, where, digest, page_text.count("\n"))


def with_entry(text: str, entry: Mapping[str, str]) -> str:
    """`text`, a profile, with `entry` the last of `pages:` and nothing else changed: a block at
    the end of the file where it lists none yet, or a further item of the block it has. Raises
    `paper_edit.Refused` where that cannot be done: a list between brackets among them."""
    root, before = paper_edit._checked_text(text)
    end = paper_edit._line_break(text)
    held = before.get(KEY)
    if not held:
        lines = _item(entry, "  ")
        if held is None:
            body = text if not text or text.endswith(("\n", "\r")) else text + end
            apart = "" if not body or body.endswith(end * 2) or _ends_in_a_comment(body) else end
            made = body + apart + end.join([f"{KEY}:", *lines]) + end
        else:
            made = paper_edit._empty_list_filled(text, root, KEY, lines, end)
    else:
        found = next(pair for pair in root.value if pair[0].value == KEY)
        if found[1].flow_style:
            raise paper_edit.Refused(
                f"`{KEY}` is a list between brackets, which `journal` does not add to; write it "
                "with each page on lines of its own, or add this one by hand"
            )
        finish = _last_line_end(text, found)
        lines = _item(entry, " " * found[1].start_mark.column)
        made = text[:finish] + end + end.join(lines) + text[finish:]
    after = {**before, KEY: [*(held or ()), dict(entry)]}
    paper_edit._read_back(made, before, after, KEY, "journal")
    return made


def _item(entry: Mapping[str, str], indent: str) -> list[str]:
    """The entry as an item of a list, one line to a key."""
    said = [f"{name}: {value if name == 'retrieved_on' else written(value)}"
            for name, value in entry.items()]  # fmt: skip
    return [f"{indent}- {said[0]}", *(f"{indent}  {line}" for line in said[1:])]


def _free(project: Project, slug: str, named: set[Path]) -> Path:
    """The first file for a further page that is not there and that the profile does not name. A
    `+` stands before its number: `begin` gives no profile a name with one (`_SLUG`), so that no
    other journal's own page has this file."""
    number = 2
    while True:
        where = project.root / PAGES / f"{slug}+{number}.txt"
        if where not in named and not where.exists() and not where.is_symlink():
            return where
        number += 1


def _one_line(text: str, what: str) -> str:
    said = text.strip()
    if not said or not said.isprintable():
        raise Refused(f"{what} is one line of text, and {text!r} is not")
    return said


def _address(typed: str) -> str:
    said = _one_line(typed, "the page's address")
    if not _ADDRESS.fullmatch(said):
        raise Refused(f"{said!r} is not the address of a page: it begins with https:// or http://, "
                      "and has no space in it")  # fmt: skip
    return said


def _shown(path: Path, project: Project) -> str:
    """The path as said: from the project's root where it is in the project."""
    return path.relative_to(project.root).as_posix() if path.is_relative_to(project.root) else str(
        path)  # fmt: skip


__all__ = ["Added", "AlreadyThere", "Begun", "Refused", "add", "begin", "with_entry"]
