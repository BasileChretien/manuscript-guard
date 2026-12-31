"""The wordings a round of the panel asks for, for a program that shows each at its place in the
text: `review --suggestions --json`.

`review --suggestions` writes them in a Word document (`suggestions.py`), where an edit has to
stand in a paragraph that Word can bring back. A program that has the text needs less. It has to
know where the words are, and what would be in their place. So nothing is built here and nothing is
written, and a wording in a heading, a list or a table has its place too.

**A wording has a place, or none is given.** Its old words stand in the text once, front matter and
comments left out, and are read as `suggestions.found_in` reads them. It is words and nothing else.
They stand in prose, with no comment between them, and in nothing that Word shows without its
markup, such as maths or a link, by the rule for a Word document (`suggestions._in_the_way`).
Put in, it changes or moves no number, binding, citation, code or address (`reworded`, `verbatim`);
nor does it make a list or a caption of its paragraph, or stand in a table whose columns are kept
by spaces, which longer words would break. What it does to how strongly a sentence claims is told
and holds nothing back, as in Word.

**Where the text reads so already**, the old words are gone and the new ones are there, once. Gone
from what it prints: words with emphasis, a note or a value between them are there still, and the
new ones have another reason to be.
Whether somebody took the wording or wrote it themselves is not known here. Old words that stand
inside the new ones are not a place for them: put in once more, they would be there twice.

**A paragraph is compared before the whole text is.** A paper of 47,000 characters takes most of a
second to compare, and a round may ask for forty wordings. Where the paragraph alone shows nothing
but how strongly it claims, that is the answer. Anything else is read in the whole text, which says
how often a thing stood there (`tests/test_properties.py` holds the two to one answer).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.columns import Lines, columns
from manuscript_guard.columns import Place as Counted
from manuscript_guard.findings import Finding, Report
from manuscript_guard.suggestions import (
    Edit,
    SuggestionsError,
    _in_the_way,
    _searchable,
    _stays_marked,
    edits_of,
    found_in,
    refused_words,
)
from manuscript_guard.text.once import texts_once

if TYPE_CHECKING:
    from manuscript_guard.contracts import Project

SCHEMA = "manuscript-guard/review-suggestions/1"
#: Whether a wording can be put in: its old words stand in the text, once; the text has the new
#: ones in their place already; or there is no place for it.
STANDS, READS_SO, NO_PLACE = "stands", "reads-so", "no-place"
STATES = (STANDS, READS_SO, NO_PLACE)
#: Why there is none: it is not words alone; its words are not in the text, or only once a value is
#: printed in it; they are there more than once; they are in a table that they would break; or it
#: changes more than words.
NOT_WORDS, NOT_THERE, A_VALUE, SEVERAL, A_TABLE, FACTS = (
    "not-words", "not-there", "a-value", "several", "a-table", "facts")  # fmt: skip
WHYS = (NOT_WORDS, NOT_THERE, A_VALUE, SEVERAL, A_TABLE, FACTS)
#: Why a record is left out, beside `suggestions.NOT_SEALED` and `ALTERED`: `check` does not count
#: it as a reading.
REFUSED = "refused"
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class Place:
    """Where words stand in a file of the text."""

    path: Path
    start: int
    end: int


@dataclass(frozen=True)
class Wording:
    """One of the words a reading asks for, and what the text has of it."""

    edit: Edit
    state: str
    places: tuple[Place, ...] = ()
    #: One of `WHYS`, and the sentence that says it.
    why: tuple[str, str] | None = None
    #: What putting it in does that a person is told of: warnings, each.
    report: Report = field(default_factory=Report)


class Text:
    """The files of the text, read once for every wording that is looked for in them, and what
    each of its bindings prints, which is asked for only where words are not in it as typed."""

    def __init__(
        self, raws: Mapping[Path, str], values: Callable[[], Mapping[str, str]] = dict
    ) -> None:
        self.raws = raws
        self._values = values
        self._prose = {path: _searchable(raw) for path, raw in raws.items()}
        self._printed: dict[bool, list[str]] = {}
        self._paragraphs: dict[Path, list[tuple[int, str]]] = {}

    @classmethod
    def of(cls, project: Project) -> Text:
        from manuscript_guard.contracts import load_namespace
        from manuscript_guard.roundtrip import _sources

        def values() -> dict[str, str]:
            return {ref: value.display for ref, value in load_namespace(project)[0].items()}

        return cls({path: raw for path, _relative, raw in _sources(project)}, values)

    def find(self, words: str) -> list[Place]:
        """Every place where the text reads `words`."""
        return [Place(path, *span) for path, prose in self._prose.items()
                for span in found_in(prose, words)]  # fmt: skip

    def paragraph(self, place: Place) -> tuple[int, str] | None:
        """Where the paragraph that holds `place` starts, and its text: one the build gives an
        identifier, so prose of its own and no heading, list, table or listing. None elsewhere."""
        from manuscript_guard.roundtrip import identified

        if place.path not in self._paragraphs:
            self._paragraphs[place.path] = [
                (start, text) for _name, text, start in identified(self.raws[place.path], "text")]
        return next((one for one in self._paragraphs[place.path]
                     if one[0] <= place.start and place.end <= one[0] + len(one[1])), None)

    def section(self, place: Place) -> str | None:
        """The heading `place` stands under, or None before the first."""
        from manuscript_guard.text.blocks import find_headings

        above = [one.title for one in find_headings(self.raws[place.path])
                 if one.start <= place.start]  # fmt: skip
        return above[-1] if above else None

    def in_columns(self, place: Place) -> bool:
        """Whether `place` is in a table whose columns are kept by spaces: any but a pipe table."""
        from manuscript_guard.text.blocks import _TABLE_RULE
        from manuscript_guard.text.tables import table_spans

        prose = self._prose[place.path]
        lines, at = prose.split("\n"), prose.count("\n", 0, place.start)
        return any(start <= at < end and not ("|" in lines[start + 1]
                                              and _TABLE_RULE.match(lines[start + 1]))
                   for start, end in table_spans(prose))  # fmt: skip

    def in_the_way(self, place: Place) -> str:
        """Why the words at `place` cannot be written over, or nothing where they are prose."""
        raw, prose = self.raws[place.path], self._prose[place.path]
        if raw[place.start : place.end] != prose[place.start : place.end]:
            return "a comment stands between its words, which writing them would delete"
        start = max((one.end() for one in _BLANK_LINE.finditer(prose, 0, place.start)), default=0)
        after = _BLANK_LINE.search(prose, place.end)
        return _in_the_way(prose[start : after.start() if after else len(prose)],
                           place.start - start, place.end - start)  # fmt: skip

    def prints(self, words: str) -> str | None:
        """How the text prints `words` that are not in it as typed: `NOT_THERE` where markup, a
        note or a citation stands between them, `A_VALUE` where a value does, or is one of them.
        None where it does not print them."""
        for filled_in, how in ((False, NOT_THERE), (True, A_VALUE)):
            if any(found_in(prose, words) for prose in self._shown(filled_in)):
                return how
        return None

    def _shown(self, filled_in: bool) -> list[str]:
        """The words of each file without what is not one, each binding `filled_in` or as typed."""
        from manuscript_guard.text.placeholders import substitute

        if filled_in not in self._printed:
            values = self._values() if filled_in else None
            self._printed[filled_in] = [
                "\n\n".join(map(_words_alone, _BLANK_LINE.split(
                    prose if values is None else substitute(prose, values))))
                for prose in self._prose.values()]  # fmt: skip
        return self._printed[filled_in]


def _words_alone(paragraph: str) -> str:
    """The words a paragraph prints, by the rule for a Word document (`roundtrip._shows`), less its
    citations, and the marks of emphasis."""
    from manuscript_guard.roundtrip import _SCAN, _shows, _tokens

    kept, at = [], 0
    for token in _tokens(paragraph):
        if not token.text.startswith("{{"):
            kept.append(paragraph[at : token.at])
            at = token.to
    shown = _SCAN.sub(_shows, "".join([*kept, paragraph[at:]]))
    # A citation on a line of its own would leave what reads as the end of the paragraph.
    return " ".join(re.sub(r"[*_]", "", shown).split())


def placed(text: Text, edit: Edit) -> Wording:
    """Where the text has the words `edit` changes, or why there is no place for it."""
    refused = refused_words(edit.old, edit.new)
    if refused:
        return Wording(edit, NO_PLACE, why=(NOT_WORDS, refused))
    new, there = text.find(edit.new), text.find(edit.old)
    old = [one for one in there if not any(_within(one, other) for other in new)]
    if len(old) > 1:
        return Wording(edit, NO_PLACE, tuple(old), (SEVERAL, (
            f"its words are in the text {len(old)} times, and nothing says which of them is "
            "meant")))  # fmt: skip
    if not old and there:
        return Wording(edit, READS_SO, tuple(new))
    if not old:
        still = text.prints(edit.old)
        if len(new) == 1 and still is None:
            return Wording(edit, READS_SO, tuple(new))
        if still == A_VALUE:
            return Wording(edit, NO_PLACE, why=(A_VALUE, (
                "its words are in the text only with a value or a table that the analysis prints, "
                "which a wording does not change")))  # fmt: skip
        return Wording(edit, NO_PLACE, why=(NOT_THERE, (
            "its words are not in the text as it is typed: it has changed since, or has "
            "emphasis, a link or a citation between them")))  # fmt: skip
    if text.in_columns(old[0]):
        return Wording(edit, NO_PLACE, tuple(old), (A_TABLE, (
            "its words are in a table whose columns are kept by spaces, and other words would "
            "break it")))  # fmt: skip
    held = text.in_the_way(old[0])
    if held:
        return Wording(edit, NO_PLACE, tuple(old), (FACTS, held))
    facts, report = _put_in(text, old[0], edit.new.strip())
    if facts:
        return Wording(edit, NO_PLACE, tuple(old), (FACTS, (
            f"it is more than a change of words: {facts}")))  # fmt: skip
    return Wording(edit, STANDS, tuple(old), report=report)


def _within(one: Place, other: Place) -> bool:
    return one.path == other.path and other.start <= one.start and one.end <= other.end


def _put_in(text: Text, place: Place, new: str) -> tuple[str, Report]:
    """What `new` changes at `place` besides words, or nothing; and what is told of it."""
    raw, held = text.raws[place.path], text.paragraph(place)
    if held is not None:
        start, was = held
        before = was[: place.start - start]
        now = before + new + was[place.end - start :]
        if not before.rpartition("\n")[2].strip() and not _stays_marked(raw, start, was, now):
            return "its paragraph would be read as a list, a heading or a caption", Report()
        # In a bracket, what it is may hang on a definition further on in the file.
        if before.count("[") <= before.count("]"):
            near = _compared(place.path, was, now)
            if _claims_alone(near):
                return "", _down(near, raw.count("\n", 0, start))
    report = _compared(place.path, raw, raw[: place.start] + new + raw[place.end :])
    return "; ".join(dict.fromkeys(one.message for one in _of_facts(report))), report


def _compared(path: Path, before: str, after: str) -> Report:
    from manuscript_guard.reworded import of_a_text
    from manuscript_guard.serve.verbatim import to_the_letter

    return of_a_text(path, before, after).with_findings(
        *to_the_letter(path, before, after, translated=False))  # fmt: skip


def _of_facts(report: Report) -> list[Finding]:
    """What is not only about how strongly a sentence claims: two numbers that change places warn,
    since every number is there still."""
    from manuscript_guard.reworded import CLAIM_CODES

    return [one for one in report.findings if one.code not in CLAIM_CODES]


def _claims_alone(report: Report) -> bool:
    return not _of_facts(report)


def _down(report: Report, lines: int) -> Report:
    """`report`, of a text that starts `lines` lines down its file."""
    return replace(report, findings=tuple(
        one if one.line is None else replace(one, line=one.line + lines)
        for one in report.findings))  # fmt: skip


# ------------------------------------------------------------------------------ as data


@dataclass(frozen=True)
class Told:
    """The wordings of a round, or of none, with the text they were looked for in."""

    number: int | None
    text: Text
    wordings: tuple[Wording, ...] = ()
    #: The records whose wordings are not among them, and why.
    left_out: tuple[tuple[Path, str], ...] = ()


def told(project: Project, number: int | None) -> Told:
    """What round `number` asks for, or the last where it is None. `SuggestionsError` where that
    round cannot be read: an empty list says that nobody asked for a wording."""
    from manuscript_guard.gates.review import panels

    rounds = dict(panels(project))
    if number is None:
        number = max(rounds, default=None)
    if number is None:
        return Told(None, Text({}))
    if number not in rounds:
        raise SuggestionsError(f"there is no round {number} of the panel")
    refused = _refused(project, number, rounds[number])
    text, found = Text.of(project), edits_of(project, number)
    with texts_once():
        wordings = tuple(placed(text, edit) for edit in found.edits)
    return Told(number, text, wordings,
                (*found.left_out, *((path, REFUSED) for path in refused)))  # fmt: skip


def as_data(project: Project, said: Told) -> dict[str, Any]:
    """What `review --suggestions --json` prints of it."""
    with texts_once():
        rows = [_as_data(project, said.text, one) for one in said.wordings]
    return {"schema": SCHEMA, "round": said.number, "suggestions": rows, "left_out": [
        {"file": named(project, path), "why": why} for path, why in said.left_out]}  # fmt: skip


def _refused(project: Project, number: int, panel: Path) -> list[Path]:
    """The records of the round's reviewers and readers that `check` does not count as readings."""
    from manuscript_guard.contracts._schema import read_structured, validate
    from manuscript_guard.gates.review import (
        filed_readings,
        files_beside,
        reading_slug,
        round_dir,
    )

    held = read_structured(panel)
    if not isinstance(held, dict) or not validate(held, "panel", panel).ok:
        raise SuggestionsError(
            f"{panel.name} is not a panel as this version reads one: `manuscript-guard check` says "
            "what is wrong with it")  # fmt: skip
    counted = {path for _reviewer, _reader, path, _held in filed_readings(project, number)}
    folder, theirs = round_dir(project, number), []
    for reviewer in held["reviewers"]:
        beside = files_beside(folder, reviewer["id"])
        theirs += [folder / f"{reviewer['id']}.yaml"]
        theirs += [path for reader in reviewer.get("readers") or ()
                   for path in beside.get(reading_slug(str(reader)), ())]  # fmt: skip
    return [path for path in dict.fromkeys(theirs) if path.exists() and path not in counted]


def as_json(said: dict[str, Any]) -> str:
    """In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)


def _as_data(project: Project, text: Text, one: Wording) -> dict[str, Any]:
    edit = one.edit
    at = one.places[0] if one.state == STANDS else None
    return {
        "file": named(project, edit.record),
        "reviewer": edit.reviewer,
        "reader": edit.reader,
        "author": edit.author,
        "id": edit.finding,
        "place": edit.place,
        "severity": edit.severity,
        "finding": edit.said,
        "answered": edit.answered,
        "edit": edit.index,
        "of": edit.of,
        "old": edit.old,
        "new": edit.new.strip(),
        "state": one.state,
        "places": [_place(project, text, place) for place in one.places],
        "passage": None if at is None else text.raws[at.path][at.start : at.end],
        "why": None if one.why is None else {"code": one.why[0], "says": one.why[1]},
        "findings": json.loads(one.report.to_json())["findings"],
    }


def _place(project: Project, text: Text, place: Place) -> dict[str, Any]:
    raw = text.raws[place.path]
    line = raw.count("\n", 0, place.start) + 1
    first, last = columns(Counted(line, (place.start, place.end)), Lines(raw))
    return {"file": named(project, place.path), "line": line, "col": first, "last_col": last,
            "section": text.section(place)}  # fmt: skip


def named(project: Project, path: Path) -> str:
    """A file by its path from the project's folder, or its whole path where `paper.yaml` keeps
    the text elsewhere, as `text/files` names it."""
    root = project.root
    return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()


__all__ = [
    "NO_PLACE", "READS_SO", "STANDS", "STATES", "WHYS", "Place", "Text", "Told", "Wording",
    "as_data", "as_json", "named", "placed", "told",
]  # fmt: skip
