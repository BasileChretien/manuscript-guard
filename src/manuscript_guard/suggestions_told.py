"""The wordings a round of the panel asks for, for a program that shows each at its place in the
text: `review --suggestions --json`.

`review --suggestions` writes them in a Word document (`suggestions.py`), where an edit has to
stand in a paragraph that Word can bring back. A program that has the text needs less. It has to
know where the words are, and what would be in their place. So nothing is built here and nothing is
written, and a wording in a heading, a list or a table has its place too.

**A wording has a place, or none is given.** Its old words stand in the text once, front matter and
comments left out, and are read as `suggestions.found_in` reads them. It is words and nothing else.
They stand in prose, with no comment between them, and in nothing that Word shows without its
markup, such as maths or a link, by the rule for a Word document (`suggestions._in_the_way`); a
picture's caption is prose here, and an environment of TeX is not.
Put in, it changes or moves no number, binding, citation, code or address (`reworded`, `verbatim`);
nor does it make a list or a caption of its paragraph, or stand in a table whose columns are kept
by spaces, which longer words would break. What it does to how strongly a sentence claims, and a
term it writes otherwise, are told and hold nothing back, as in Word.

**Where the text reads so already**, the old words are gone and the new ones are there, once. Gone
from what it prints (`still_printed.py`): words with emphasis, a note or a value between them are
there still, and the new ones have another reason to be. Whether somebody took the wording or wrote
it themselves is not known here. Old words that stand inside the new ones are not a place for them:
put in once more, they would be there twice.

**A paragraph is compared before the whole text is.** A paper of 47,000 characters takes most of a
second to compare, and a round may ask for forty wordings. Where the paragraph alone shows nothing
but how strongly it claims, that is the answer. Anything else is read in the whole text, which says
how often a thing stood there (`tests/test_properties.py` holds the two to one answer).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.columns import Lines, columns
from manuscript_guard.columns import Place as Counted
from manuscript_guard.findings import FAIL, Finding, Report
from manuscript_guard.still_printed import Reading, readings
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
#: A picture's caption, which may hold a citation or a link's words.
_CAPTION = re.compile(r"!\[((?:[^\[\]]|\[[^\[\]]*\])*)\](?:\(|\[(?!\]))")
#: One end of an environment of TeX.
_ENVIRONMENT = re.compile(r"\\(begin|end)[ \t]*\{([^{}\n]*)\}")
#: More backticks than anybody opens code with. The pattern for a Word document reads a row of them
#: in a time that grows with its cube: twelve seconds for five hundred.
_ROW = re.compile(r"`{20,}")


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
        self._readings: dict[bool, tuple[Reading, ...]] = {}
        self._paragraphs: dict[Path, list[tuple[int, str]]] = {}

    @classmethod
    def of(cls, project: Project) -> Text:
        from manuscript_guard.roundtrip import _sources

        raws = {path: raw for path, _relative, raw in _sources(project)}
        return cls(raws, lambda: _filled_in(project, raws.values()))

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
        """Why the words at `place` cannot be written over, or nothing where they are prose. A
        picture's caption is prose, and is asked as a paragraph of its own."""
        raw, prose = self.raws[place.path], self._prose[place.path]
        if raw[place.start : place.end] != prose[place.start : place.end]:
            return "a comment stands between its words, which writing them would delete"
        if _in_an_environment(prose, place.start):
            return "its words are inside raw TeX, which an edit does not change"
        start = max((one.end() for one in _BLANK_LINE.finditer(prose, 0, place.start)), default=0)
        after = _BLANK_LINE.search(prose, place.end)
        end = after.start() if after else len(prose)
        for one in _CAPTION.finditer(prose, start, end):
            if one.start(1) <= place.start and place.end <= one.end(1):
                start, end = one.span(1)
        paragraph = _ROW.sub(lambda row: " " * len(row[0]), prose[start:end])
        return _in_the_way(paragraph, place.start - start, place.end - start)

    def prints(self, words: str, instead: str) -> str | None:
        """How the text may print `words` that are not in it as typed (`still_printed`), but for
        those within the words given `instead`: `NOT_THERE` where markup, a note or a citation
        stands between them, or they are typed with other signs; `A_VALUE` where a value does, or
        is one of them. None where they are gone."""
        for filled_in, how in ((False, NOT_THERE), (True, A_VALUE)):
            if any(one.prints(words, instead) for one in self._read(filled_in)):
                return how
        return None

    def _read(self, filled_in: bool) -> tuple[Reading, ...]:
        """The files of the text, each binding `filled_in` or as typed."""
        from manuscript_guard.text.placeholders import substitute

        if filled_in not in self._readings:
            proses = list(self._prose.values())
            if filled_in:
                values = dict(self._values())
                proses = [substitute(prose, values) for prose in proses]
            self._readings[filled_in] = readings("\n\n".join(proses))
        return self._readings[filled_in]


def _filled_in(project: Project, texts: Iterable[str]) -> dict[str, str]:
    """What each binding of `texts` prints, as a reader was sent it (`panel.prompt`)."""
    from manuscript_guard.build.assemble import render_table
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.pointers import caption_label, display_numbers
    from manuscript_guard.text.placeholders import parse

    namespace, results, *_reports = load_namespace(project)
    shown = {ref: value.display for ref, value in namespace.items()}
    numbers = display_numbers(project)
    for one in (one for text in texts for one in parse(text)[0]):
        if one.is_ref and (number := numbers.printed(one)) is not None:
            shown[one.ref] = number  # "Table 2"
        elif one.namespace == "table" and one.key in results.tables:
            table = results.tables[one.key]
            shown[one.ref] = render_table(table, caption_label(numbers, one.key, table.caption))
    return shown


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
    if not old:
        still = text.prints(edit.old, edit.new)
        if still is None and (there or len(new) == 1):
            return Wording(edit, READS_SO, tuple(new))
        if still == A_VALUE:
            return Wording(edit, NO_PLACE, why=(A_VALUE, (
                "its words are in the text only with a value, a table or a number that the build "
                "prints, which a wording does not change")))  # fmt: skip
        return Wording(edit, NO_PLACE, why=(NOT_THERE, (
            "its words are not in the text as it is typed: it has changed since, or has "
            "emphasis, a link, a citation or other signs among them")))  # fmt: skip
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


def _in_an_environment(text: str, at: int) -> bool:
    """Whether `at` is between the two ends of an environment of TeX. One that never ends is
    printed, and is not one."""
    opened: list[str] = []
    for found in _ENVIRONMENT.finditer(text, 0, at):
        if found[1] == "begin":
            opened.append(found[2])
        elif found[2] in opened:
            del opened[len(opened) - 1 - opened[::-1].index(found[2]) :]
    later = _ENVIRONMENT.finditer(text, at) if opened else ()
    return any(found[1] == "end" and found[2] in opened for found in later)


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
    """What refuses a wording: each failure, and a number or a sign that is moved, which warns,
    since it is there still. How strongly the sentence claims, and a name that is written otherwise
    ("2-sided" to "2-tailed"), are for the person to see."""
    from manuscript_guard.reworded import CLAIM_CODES

    seen = {*CLAIM_CODES, "verbatim-lost", "verbatim-new"}
    return [one for one in report.findings if one.severity == FAIL or one.code not in seen]


def _claims_alone(report: Report) -> bool:
    from manuscript_guard.reworded import CLAIM_CODES

    return all(one.code in CLAIM_CODES for one in report.findings)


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
