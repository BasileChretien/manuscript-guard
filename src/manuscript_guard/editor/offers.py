"""What the server offers as the author types: the results after `{{`, the works after `@`.

The list is the engine's (`usable.py`), and this module says where one is wanted: in Markdown
after `{{`, and after an `@` a citation can start with, which an e-mail address's is not; in
LaTeX in the braces of `\\mg` and of a citation command. What is typed there is searched for in
a result's name and in what it prints, and in a work's key, authors, year and title.

Nothing here imports the protocol's types: an `Offer` is what the server turns into one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from manuscript_guard.editor.positions import units
from manuscript_guard.zotero.citations import _NOT_GLUED, cited_as

RESULTS, WORKS = "results", "works"
#: What opens a list, typed: the editor asks at each.
TRIGGERS = ("{", "@")

_BINDING = re.compile(r"\{\{(?P<typed>[^{}\n]*)$")
_CITED = re.compile(rf"(?<![\w`\\]){_NOT_GLUED}@(?P<typed>[^\s@\[\]();,]*)$")
_MG = re.compile(r"\\mg\s*(?:\[[^\]\n]*\]\s*)?\{(?P<typed>[^{}\n]*)$")
_CITE = re.compile(r"\\[A-Za-z]*[cC]ite[A-Za-z]*\*?\s*(?:\[[^\]\n]*\]\s*){0,2}"
                   r"\{(?:[^{}\n]*,)?\s*(?P<typed>[^{},\n]*)$")  # fmt: skip
#: The rest of a name the cursor stands in, and the braces after it that are its own: one in
#: LaTeX, where the next is that of what stands around it, `\textbf{\mg{results.a}}`. A stop
#: with no more of a name after it is the sentence's: `\footnote{They were \mg{results.a}.}`.
_REST = re.compile(r"[a-z0-9_.]*\s*\}{0,2}")
_REST_IN_MG = re.compile(r"(?:\.*[a-z0-9_][a-z0-9_.]*)?\s*\}?")
#: The rest of a key the cursor stands in, as pandoc reads one: a mark is in it only where a
#: letter or a digit follows, or in `://`, so the full stop of a sentence is not.
_REST_OF_KEY = re.compile(r"(?:\w|[:.#$%&+?<>~/-](?=\w)|[:/](?=/))*")
#: The rest of one of a LaTeX citation, which may hold any mark but these, up to its last letter
#: or digit: a mark after that is the sentence's.
_REST_IN_CITE = re.compile(r"(?:[^\s{},]*\w)?")


@dataclass(frozen=True)
class Place:
    """Where a list is wanted: which one, and the columns of its line, from 0 in characters,
    that a choice takes the place of. `closing` is what a choice ends with."""

    wanted: str
    start: int
    end: int
    closing: str = ""


@dataclass(frozen=True)
class Offer:
    """One choice: its name, what it prints, what the editor searches and what it writes."""

    label: str
    shown: str
    about: str
    searched: str
    text: str


def place(line: str, at: int, *, latex: bool) -> Place | None:
    """The list wanted at the column `at` of `line`, or None."""
    before, after = line[:at], line[at:]
    binding = (_MG if latex else _BINDING).search(before)
    if binding is not None:
        rest = (_REST_IN_MG if latex else _REST).match(after)
        end = at + (rest.end() if rest is not None and rest.group().endswith("}") else 0)
        return Place(RESULTS, binding.start("typed"), end, "}" if latex else "}}")
    citation = (_CITE if latex else _CITED).search(before)
    if citation is None:
        return None
    typed, start = citation["typed"], citation.start("typed")
    if latex and _is_closed(line, after):
        rest = _REST_IN_CITE.match(after) if typed else None
        return Place(WORKS, start, at + (rest.end() if rest is not None else 0))
    return Place(WORKS, start, at + _rest_of_key(typed, after))


def _is_closed(line: str, after: str) -> bool:
    """Whether the LaTeX citation the cursor stands in is closed in `after`: only keys, with
    commas between them, stand before the next brace, and that brace is not one the line needs
    for what is around the citation, `\\footnote{See \\citet{ev.}`."""
    inside, brace, _rest = after.partition("}")
    return (bool(brace) and "{" not in inside and line.count("}") >= line.count("{")
            and all(len(key.split()) < 2 for key in inside.split(",")))  # fmt: skip


def _rest_of_key(typed: str, after: str) -> int:
    """How much of `after`, the text after the cursor, is of the key `typed` starts."""
    if not typed:
        return 0
    if typed.startswith("{") and (closed := _brace_closed(typed, after)) is not None:
        return closed
    rest = _REST_OF_KEY.match(after)
    return rest.end() if rest is not None else 0


def _brace_closed(typed: str, after: str) -> int | None:
    """Where in `after` the brace that opens the key `typed`, `@{doi:10.1016/S0(20)3}`, is
    closed, or None where nothing closes it."""
    depth = typed.count("{") - typed.count("}")
    for index, character in enumerate(after):
        if depth == 0:
            return index
        if character.isspace():
            return None
        depth += (character == "{") - (character == "}")
    return len(after) if depth == 0 else None


def offers(listed: dict[str, list[dict[str, Any]]], where: Place, *, latex: bool) -> list[Offer]:
    """The choices for that place, in the list's order."""
    if where.wanted == RESULTS:
        return [Offer(one["name"], one["shown"] or "", _about(one),
                      _searched(one["name"], one["shown"], one["title"]),
                      one["name"] + where.closing)
                for one in listed[RESULTS]]  # fmt: skip
    out = []
    for one in listed[WORKS]:
        key = one["name"] if latex else cited_as(one["name"])[1:]
        out.append(Offer(one["name"], one["shown"], _about(one),
                         _searched(key, one["shown"], one["title"]), key))  # fmt: skip
    return out


def _searched(*parts: str | None) -> str:
    return " ".join(part for part in parts if part)


def _about(one: dict[str, Any]) -> str:
    """What a card says of one: what it is, then the file it comes from and the script."""
    lines = [one["title"]] if one["title"] else []
    bounds = one.get("bounds")
    if bounds:
        interval = f"the {bounds['level']} interval" if bounds["level"] else "the interval"
        lines.append(f"The {bounds['end']} end of {interval} of {bounds['of']}")
    if one.get("unit"):
        lines.append(f"Unit: {one['unit']}")
    if one.get("work"):
        lines.append(f"Source: {one['work']}")
    made = f", written by {one['script']}" if one.get("script") else ""
    if one["file"]:
        lines.append(f"From {one['file']}{made}")
    return "\n".join(lines)


def characters(line: str, at: int, encoding: str) -> int:
    """The column the editor counts as `at`, in characters: `positions.units` the other way."""
    counted = 0
    for index, character in enumerate(line):
        if counted >= at:
            return index
        counted += units(character, encoding)
    return len(line)
