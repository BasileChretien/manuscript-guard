"""`checklist --item`: what the paper answers to one item of a reporting guideline, written in the
file its answers are kept in, and every other line of the file kept as it was typed.

An item is answered in one of two ways (G5): the words of the paper that address it, with the place
they stand in, or why it does not apply. Each is held to what G5 holds it to before it is written,
so that nothing is written that `check` would then say is not so. Whether the words do what the
item asks is not looked at: only a person can say it.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.answering.change import rewritten
from manuscript_guard.answering.finding import _no_remark_goes
from manuscript_guard.answering.points import (
    PointRefusedError,
    _after,
    _line_out,
    _read,
    _spliced,
    _value,
    _written,
)
from manuscript_guard.checklist_told import fingerprint_of
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.reporting import (
    NOT_RETRIEVED,
    UNREADABLE,
    Checklist,
    Item,
    Reading,
    completion_path,
    completion_text,
    not_a_reason,
    read_checklist,
)
from manuscript_guard.said import anded, in_turn, say

#: The keys of an answer, and those of the row that holds it, in the order they are written in.
KEYS = ("where", "quote", "not_applicable")
ROW = ("id", *KEYS, "note")
_FORM = "reporting_completion"


@dataclass(frozen=True)
class Answer:
    """What is answered to `item`: the words of the paper that address it (`quote`), and `where`
    they stand, which is looked for if it is not said; or why it does `not_applicable`. With none
    of these the answer it has is taken back."""

    item: str
    quote: str | None = None
    where: str | None = None
    not_applicable: str | None = None


@dataclass(frozen=True)
class Answered:
    """The file, whether it was changed, the item as it then stands, and the answer it had."""

    path: Path
    changed: bool
    item: Item
    instead: dict[str, str] | None


def answer(
    project: Project, name: str, said: Answer, reading: Reading, *, agreed: str | None = None
) -> Answered:
    """Write `said` as the paper's answer to an item of the guideline `name`. With `agreed`, the
    fingerprint `checklist --json` gave of the item, nothing is written where the item or its
    answer has changed since."""
    path = completion_path(project, name)
    digest = _digest(path)
    before = _one(read_checklist(project, name, reading), said.item)
    if agreed is not None and agreed != fingerprint_of(name, before):
        raise PointRefusedError(say(
            "nothing was written: item {item} of {name}, or the answer it had, has changed since "
            "it was shown; look at it again", item=said.item, name=name))  # fmt: skip
    held = _kept(before.answer)
    fields = _fields(said, before, reading, name)
    if digest is None:
        _made(path, _with(completion_text(project, name)[0], before, fields))
        changed = True
    else:
        changed = rewritten(path, project.root, lambda text: _with(text, before, fields),
                            schema=_FORM, digest=digest).changed  # fmt: skip
    after = _one(read_checklist(project, name, reading), said.item)
    return Answered(path, changed, after, held if changed and held else None)


def _digest(path: Path) -> str | None:
    """The SHA-256 of the file of answers, None where the paper has none yet."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def _made(path: Path, text: str) -> None:
    """The first file of answers, where nobody has made one meanwhile."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as out:
            out.write(text.encode("utf-8"))
    except FileExistsError:
        raise PointRefusedError(say(
            "nothing was written: {file} was made meanwhile; look at the item again",
            file=path.name)) from None  # fmt: skip


def _one(checklist: Checklist, item: str) -> Item:
    """The item as it stands; refused where the list or the answers cannot be read."""
    if checklist.state in (NOT_RETRIEVED, UNREADABLE):
        finding = checklist.findings[0]
        hint = f": {finding.hint}" if checklist.state == NOT_RETRIEVED and finding.hint else ""
        raise PointRefusedError(f"{finding.message}{hint}")
    for one in checklist.items:
        if one.published["id"] == item:
            return one
    raise PointRefusedError(say(
        "{name} has no item {item}; its items are {items}", name=checklist.name, item=item,
        items=[one.published["id"] for one in checklist.items]))  # fmt: skip


def _kept(entry: dict[str, Any] | None) -> dict[str, str]:
    """What the row holds of an answer."""
    said = {key: str((entry or {}).get(key) or "").strip() for key in KEYS}
    return {key: words for key, words in said.items() if words}


# ------------------------------------------------------------------------ what is answered


def _fields(said: Answer, before: Item, reading: Reading, name: str) -> dict[str, str]:
    """What the item's row then holds of `KEYS`; those that are not here go out of it."""
    if said.not_applicable is not None:
        reason = _folded(said.not_applicable)
        if not reason or not_a_reason(reason):
            raise PointRefusedError(say(
                "say why item {item} does not apply, in words a reviewer can read, such as 'no "
                "interventions were assigned'", item=said.item))  # fmt: skip
        return {"not_applicable": reason}
    if said.quote is not None:
        quote = _folded(said.quote)
        return {"where": _where(said, quote, reading), "quote": quote}
    if not _kept(before.answer):
        raise PointRefusedError(say(
            "item {item} of {name} has no answer to take back", item=said.item, name=name))
    return {"where": "", "quote": ""}


def _folded(words: str) -> str:
    return " ".join(words.split())


def _where(said: Answer, quote: str, reading: Reading) -> str:
    """The place the words stand in, as an answer names one: the one that is said, where they do
    stand there, or the one they are found in."""
    from manuscript_guard.gates.checklist_quotes import QUOTE_WORDS, names_title

    manuscript = reading.manuscript
    if manuscript.title_places and names_title(said.where or ""):
        raise PointRefusedError(say(
            "the manuscript sets \\title in {count} places TeX reads: {titled}. Keep the one the "
            "paper prints, and the item can be answered there",
            count=len(manuscript.title_places), titled=in_turn(manuscript.title_places)))
    placed = manuscript.judged(quote, said.where or "")
    if placed is None:
        raise PointRefusedError(say(
            "quote {fewest} words or more of the sentence that addresses item {item}: fewer are "
            "found in any paper", fewest=QUOTE_WORDS, item=said.item))  # fmt: skip
    if said.where is not None and said.where.strip():
        where = said.where.strip()
        if placed.under:
            return where
        raise PointRefusedError(say(
            "these words are not under {where}; they stand under {elsewhere}" if placed.elsewhere
            else "these words are not under {where}, nor anywhere in the paper as it is saved",
            where=repr(where), elsewhere=anded(placed.elsewhere)))  # fmt: skip
    found = manuscript.places(quote)
    if not found:
        raise PointRefusedError(say(
            "these words are not in the paper as it is saved: copy them as it has them, with "
            "`...` for words left out"))  # fmt: skip
    if "" in found:
        raise PointRefusedError(say(
            "these words stand before the first heading, which an answer cannot name: quote a "
            "sentence under a heading, or give the paper one"))  # fmt: skip
    if len(found) > 1:
        raise PointRefusedError(say(
            "these words stand under {places}: say which with `--where`",
            places=_quoted(found)))  # fmt: skip
    return found[0]


def _quoted(places: Iterable[str]) -> str:
    return anded([repr(place) for place in places])


# ------------------------------------------------------------------- where it is written


def _with(typed: str, item: Item, fields: dict[str, str]) -> str:
    """`typed`, a file of answers, with `fields` as the answer to `item` and its line ends as
    they were."""
    number = item.published["id"]
    ends = "\r\n" if "\r\n" in typed else "\n"
    given = typed
    if not typed.endswith("\n"):
        typed += ends
    before = _read(typed.replace("\r\n", "\n"))[1]
    rows = [at for at, row in enumerate(before["items"]) if row["id"] == number]
    if len(rows) > 1:
        raise PointRefusedError(say(
            "item {item} is answered twice in the file; take one out first", item=number))
    wanted = copy.deepcopy(before)
    if not rows:
        row = {"id": number, **fields, "note": item.published["topic"]}
        wanted["items"].append(row)
        text = typed.replace("\r\n", "\n")
        node = _value(yaml.compose(text, Loader=yaml.SafeLoader), "items")
        typed = _spliced(typed, _after(text, node, row), ends)
    else:
        (at,), held = rows, before["items"][rows[0]]
        if _kept(held) == _kept(fields):
            return given
        wanted["items"][at] = {
            **{key: value for key, value in held.items() if key not in KEYS}, **fields}  # fmt: skip
        typed = _row_with(typed, at, held, fields, ends)
    try:
        after = yaml.safe_load(typed)
    except yaml.YAMLError:
        after = None
    if after != wanted:
        raise PointRefusedError(say(
            "item {item} is laid out in a way this cannot answer without changing more; answer it "
            "in the file by hand", item=number))  # fmt: skip
    return typed


def _row_with(
    typed: str, at: int, held: dict[str, Any], fields: dict[str, str], ends: str
) -> str:
    """The row at place `at`, one key at a time, and the file read again before the next: each
    moves the others."""
    text = typed.replace("\r\n", "\n")
    node = _row(text, at)
    if node.flow_style:
        raise PointRefusedError(say(
            "item {item} is written between braces; write it one `key: value` to a line",
            item=held["id"]))  # fmt: skip
    _no_remark_goes(text, node, fields, KEYS)
    for key in KEYS:
        if key not in fields and key not in held:
            continue
        text = typed.replace("\r\n", "\n")
        node = _row(text, at)
        pairs = {name.value: (name, value) for name, value in node.value}
        splice = (_written(text, node, pairs, key, fields[key], ROW) if key in fields
                  else _line_out(text, node, key))  # fmt: skip
        typed = _spliced(typed, splice, ends)
    return typed


def _row(text: str, at: int) -> yaml.MappingNode:
    return _value(yaml.compose(text, Loader=yaml.SafeLoader), "items").value[at]


__all__ = ["Answer", "Answered", "PointRefusedError", "answer"]
