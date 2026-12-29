"""A journal's letter divided into the points its reviewers make, by reviewer and number.

**No line is lost.** A letter becomes pieces, in its order: each is a point, or something left
out of the points, a greeting, a heading, a signature, with why. Joined again, the pieces are
the letter, character for character (`tests/test_properties.py` holds it over generated ones).

**Nothing is guessed in silence.** The letter is cut where a line names a reviewer or a part of
their remarks (`headings`), where a number goes on the count (`numbering`), and at each
paragraph where nobody wrote a number. A cut that could have gone another way carries a doubt,
by its code, with what it means in `DOUBTS`. No model reads the letter.

An id is what an answer is filed under, so it is one a person can find in the letter: `2.3` is
the third point of Reviewer 2, `E1` the editor's first, `2.minor.1` the first of the second
reviewer's minor comments where the major ones have a first too.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from manuscript_guard.letters import numbering
from manuscript_guard.letters.headings import (
    PART,
    REMARKS,
    WHO,
    Heading,
    blank,
    heading_of,
    is_closing,
    is_greeting,
    is_page,
    is_rule,
    lower,
)
from manuscript_guard.letters.labels import FIGURES, Label, by_reviewer, is_bullet, labels_of
from manuscript_guard.letters.words import PLACE

POINT, LEFT_OUT = "point", "left-out"
OPENING, HEADING, CLOSING, RULE, FORM = "opening", "heading", "closing", "rule", "form"

#: The one part whose name is itself a remark: "Typos".
_TYPOS = "typos"

#: Why a piece is no point.
WHY = {
    OPENING: "what the letter says before the first remark",
    HEADING: "a heading",
    CLOSING: "the end of the letter, or of its first part",
    RULE: "a line drawn between two parts",
    FORM: "a question of the journal's form",
}

#: What could be otherwise, by its code. Said of a point, of a heading, or of the letter.
DOUBTS = {
    "no-number": "The reviewer wrote no number here, so each paragraph was made a point.",
    "before-numbers": "These words stand before the first number of the reviewer's list. They may "
                      "be a point, or an introduction to answer in a line.",
    "after-rule": "This stands under a line drawn across the letter, with no number. It may be "
                  "the journal's own text and not the reviewer's.",
    "after-last": "Another paragraph follows the last number of a list. It was kept in the last "
                  "point, and may be a remark of its own.",
    "number-start": "The list starts at this number and not at 1.",
    "number-skipped": "The number before this one is missing from the letter.",
    "number-again": "The numbers start again here, with no heading that says why.",
    "number-inside": "A line in this point starts with a number that does not follow the last "
                     "one. It was taken as part of the text.",
    "number-in-line": "The next number of the list stands inside a line of this point, after a "
                      "whole sentence, so it may hold more than one remark.",
    "mid-sentence": "The line above breaks off in the middle of a sentence, so this may be no "
                    "beginning.",
    "list-inside": "This point holds a list. It was kept whole, and each item may ask for an "
                   "answer of its own.",
    "name-inside": "A line in this point starts with the name of a reviewer or an editor. It was "
                   "taken as part of the text.",
    "page-line": "A line in this point looks like a page's number.",
    "title-guessed": "This line was taken as the title of the numbers below it.",
    "part-or-point": "This is some words that name a part of the remarks, with a number that could "
                     "be the part's or a point's.",
    "form-guessed": "This stands over the names of reviewers who answer it one after the other, so "
                    "it was taken as a question of the journal's form.",
    "editor-guessed": "These numbers stand before the first reviewer, or after the letter's end. "
                      "They were taken as the editor's.",
    "after-closing": "This stands after the end of the letter.",
    "empty": "No words follow this number.",
    "no-reviewer": "The letter names no reviewer, so every point was given to one.",
    "reviewer-missing": "A reviewer's number is missing between two others.",
    "reviewer-again": "A reviewer is named in more than one place, and their points were put "
                      "together.",
    "no-point": "No remark was found in the letter.",
    "table": "The letter holds a table. Each of its rows was read as a line, its cells one after "
             "the other.",
    "not-read": "The document also holds footnotes, endnotes, comments, or words in a header or a "
                "footer, which are not read here. Look at them in the document.",
    "picture": "The document holds a picture, which is not read here. Look at it in the document.",
    "equation": "The document holds an equation. It was read as plain characters, so check it "
                "against the document.",
    "list-unread": "The document numbers a list in a way that is not read, so its numbers are "
                   "missing here.",
    "list-form": "The document numbers a list in signs that are written here as plain figures.",
    "cut": "The file is too long, and only its first part was read.",
}  # fmt: skip


@dataclass(frozen=True)
class Doubt:
    code: str
    says: str

    @classmethod
    def of(cls, code: str) -> Doubt:
        return cls(code, DOUBTS[code])


@dataclass(frozen=True)
class Piece:
    """A stretch of the letter, from line `first` to line `last`, counted from 1. A point says
    whose it is; `named` is that name as the letter writes it, and None where it writes none."""

    kind: str
    text: str
    first: int
    last: int
    why: str = ""
    reviewer: str = ""
    named: str | None = None
    section: str | None = None
    id: str = ""
    number: str | None = None
    label: str = ""
    comment: str = ""
    doubts: tuple[Doubt, ...] = ()


@dataclass(frozen=True)
class Reviewer:
    id: str
    named: str | None
    points: int


@dataclass(frozen=True)
class Division:
    pieces: tuple[Piece, ...]
    reviewers: tuple[Reviewer, ...]
    doubts: tuple[Doubt, ...]


def divide(text: str, *, by_line: bool = False, doubts: Sequence[Doubt] = ()) -> Division:
    """`text` divided into points. `by_line` says that each of its lines is a whole paragraph,
    as a Word document's is, and `doubts` is what the reader of the file could not be sure of."""
    parts = _parts(_lines(text), by_line)
    if not any(part.who for part in parts):
        parts = _of_one(parts, by_line)
    drafts = _joined(_drafts(parts, by_line))
    _numbered(drafts)
    pieces = tuple(draft.piece() for draft in drafts)
    points = [piece for piece in pieces if piece.kind == POINT]
    found = {}
    for piece in points:
        found.setdefault(piece.reviewer, piece.named)
    reviewers = tuple(
        Reviewer(who, named, sum(piece.reviewer == who for piece in points))
        for who, named in found.items()
    )
    return Division(pieces, reviewers, (*doubts, *map(Doubt.of, _of_letter(parts, points))))


# ------------------------------------------------------------------ whose remarks, and where


@dataclass(frozen=True)
class _Line:
    """A line of the letter, or what is left of one after the heading it starts with."""

    text: str
    number: int
    doubt: str = ""
    #: How many headings were taken from its start.
    taken: int = 0


@dataclass(frozen=True)
class _Who:
    id: str
    prefix: str
    named: str | None
    guessed: bool = False


@dataclass(frozen=True)
class _Part:
    """Lines one after another that are of one kind and of one reviewer."""

    kind: str  # "text", or why it is left out
    lines: tuple[_Line, ...]
    who: _Who | None = None
    section: str | None = None
    slug: str = ""
    after_rule: bool = False
    #: A heading stands over it that says remarks follow, whoever makes them.
    remarks: bool = False
    #: The letter's end came before it.
    ended: bool = False
    #: A heading that names a reviewer, one already named above or not.
    names: bool = False
    again: bool = False
    doubt: str = ""


_TEXT = "text"
#: The most headings read on one line. A letter has two, "Reviewer 1: Major comments: The dose",
#: and each takes a copy of the rest of the line.
_HEADINGS = 9
_EDITOR = _Who("editor", "E", None, guessed=True)
_ONE = _Who("reviewer-1", "1", None)
#: A number that stands inside a line, after the end of a sentence and before a word.
_IN_LINE = re.compile(r"[.!?:;…。][\"'”’»)\]]*\s*(?<=[\s。])\(?([0-9]{1,3}(?:\.[0-9]{1,3}){0,3})"
                      r"(?=[.):]\s*\w)")  # fmt: skip
#: A word cut short, whose stop ends no sentence: "Fig. 2."
_SHORTENED = re.compile(r"\b(?:figs?|tabs?|nos?|n|nr|refs?|eqs?|secs?|pp?|vols?|chs?|abb|cf|vs)\.$",
                        re.IGNORECASE)  # fmt: skip
_NAME = re.compile(
    r"\W*(?:reviewer|referee|relecteur|gutachter|revisore?|рецензент)s?\s*#?\s*[0-9]",
    re.IGNORECASE,
)


def _lines(text: str) -> list[_Line]:
    lines = text.split("\n")
    kept = [line + "\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
    return [_Line(line, at) for at, line in enumerate(kept, 1)]


class _Parts:
    """The parts of a letter, as its lines are read one by one."""

    def __init__(self, by_line: bool) -> None:
        self.by_line = by_line
        self.done: list[_Part] = []
        self.held: list[_Line] = []
        self.now = _Part(_TEXT, ())
        self.last_who: _Who | None = None
        self.whos: dict[str, _Who] = {}
        self.above: str | None = None  # the line of words before, None at the start of a part
        self.count: tuple[Label, ...] = ()  # the number that a line of this part had last
        self.counted: dict[str, tuple[int, ...]] = {}  # of the numbers that say whose, "R1.3"
        self.headed: tuple[Label, ...] = ()  # the number of this reviewer's last numbered part
        self.blank = True

    def flush(self) -> None:
        if self.held:
            self.done.append(replace(self.now, lines=tuple(self.held)))
            self.held = []

    def turn(self, **to: object) -> None:
        """Start another part, that differs from the one before in what is given."""
        self.flush()
        self.count = ()
        if to.get("who", self.now.who) != self.now.who:
            self.headed = ()
        self.now = replace(self.now, **{"after_rule": False, "doubt": "", **to})  # type: ignore[arg-type]

    def add(self, line: _Line) -> None:
        self.held.append(line)
        if blank(line.text):
            self.blank = True
        elif not is_page(line.text):
            self.above, self.blank = line.text, False
            self.count = labels_of(line.text) or self.count

    def aside(self, kind: str, line: _Line, doubt: str = "", **more: bool) -> None:
        """A line that is no remark: a heading, or a rule."""
        self.flush()
        self.done.append(replace(self.now, kind=kind, lines=(line,), doubt=doubt, **more))
        self.above, self.blank = None, True

    def wraps(self) -> bool:
        """Whether the line before runs on into this one."""
        return (not self.by_line and not self.blank and self.above is not None
                and not numbering.ends(self.above))  # fmt: skip

    def goes_on(self) -> bool:
        return self.wraps() and numbering.goes_on(self.above or "")

    def runs_into(self, text: str) -> bool:
        """Whether the line before runs on into `text`: it breaks off at a word that wants the
        next, or ends no sentence where `text` starts with a small letter."""
        return self.goes_on() or (self.wraps() and lower(text))

    def closes(self, text: str) -> bool:
        """Whether the letter ends at `text`, and not a sentence: "the model that fits the data",
        then "best." A closing of some words with its comma is one: "kind regards,"."""
        signed = text.rstrip().endswith((",", "，", "、")) and len(text.split()) > 1
        return is_closing(text) and not (self.goes_on() if signed else self.runs_into(text))

    def names(self, label: Label, text: str) -> bool:
        """Whether the number "R1.3" at the start of `text` says whose a point is, and is none
        of a sentence, "fitted using", then "R4.2.1 and later". Where the line before runs on,
        it is one in a letter that has others, and the next of its reviewer's."""
        if not self.runs_into(text[label.end :]):
            return True
        last = self.counted.get(label.reviewer, (0,))
        return bool(self.counted) and not self.goes_on() and numbering.follows(last, label.value)

    def next_part(self, own: Sequence[Label]) -> bool:
        """Whether `own` is the number after this reviewer's last numbered part: "2." after
        "1. Major comments", whatever the points between them are numbered."""
        return _next_to(self.headed, own)

    def person(self, who: _Who) -> _Who:
        """`who`, or the reviewer already met with that number: "R1.3" under "Referee 1"."""
        return self.whos.setdefault(who.id, who)


def _parts(lines: list[_Line], by_line: bool) -> list[_Part]:
    parts = _Parts(by_line)
    waiting = list(reversed(lines))
    while waiting:
        line = waiting.pop()
        rest = _placed(parts, line, waiting)
        if rest is not None:
            waiting.append(rest)
    parts.flush()
    return _forms(parts.done)


def _forms(parts: list[_Part]) -> list[_Part]:
    """The parts, those that are a question of the journal's form set aside: what stands under a
    rule and over the name of a reviewer already named, and, in such a letter, what stands over
    the first name."""
    over = [at for at, (part, below) in enumerate(zip(parts, parts[1:], strict=False))
            if part.kind == _TEXT and below.names]  # fmt: skip
    asked = [at for at in over if parts[at].after_rule and parts[at + 1].again]
    if not asked:
        return parts
    asked += [at for at in over if parts[at].who is None and parts[at].remarks]
    return [replace(part, kind=FORM, doubt="form-guessed") if at in asked else part
            for at, part in enumerate(parts)]  # fmt: skip


def _placed(parts: _Parts, line: _Line, waiting: list[_Line]) -> _Line | None:
    """Put `line` where it belongs, and give back what follows a heading on it. `waiting` is the
    letter below, its next line last."""
    text = line.text
    if blank(text):
        parts.add(line)
        return None
    if is_rule(text):
        if not parts.held and parts.done and parts.done[-1].kind == HEADING:
            # Drawn under a heading, it is the heading's.
            parts.done[-1] = replace(parts.done[-1], lines=(*parts.done[-1].lines, line))
            return None
        parts.aside(RULE, line)
        parts.turn(after_rule=True)
        return None
    if _by_label(parts, line):
        return None
    if line.taken == _HEADINGS:
        parts.add(replace(line, doubt="name-inside"))
        return None
    heading = heading_of(text, starts=parts.blank or by_whole_line(parts))
    item, doubt = _item(parts, heading, text, waiting) if heading else (False, "")
    if item:
        parts.add(replace(line, doubt=doubt))
        return None
    refused = heading is not None and _is_text(parts, heading, text) and not (
        heading.bare and parts.blank and _remarks_below(waiting)
    )  # fmt: skip
    if heading and not refused:
        return _headed(parts, heading, line, doubt)
    if parts.closes(text):
        parts.turn(kind=CLOSING, who=None, section=None, slug="", remarks=False, ended=True)
        parts.add(line)
        return None
    named = refused and heading is not None and heading.kind == WHO
    if named or (len(text) <= 60 and not numbering.ends(text) and _NAME.match(text)):
        line = replace(line, doubt="name-inside")
    parts.add(line)
    return None


def by_whole_line(parts: _Parts) -> bool:
    """Whether a paragraph may start at this line though no blank one is above it."""
    return parts.by_line or parts.above is None or numbering.ends(parts.above)


def _remarks_below(waiting: list[_Line]) -> bool:
    """Whether the next line says that remarks follow: "Comments to the Author"."""
    heading = heading_of(waiting[-1].text) if waiting else None
    return heading is not None and heading.kind == REMARKS


def _item(parts: _Parts, heading: Heading, text: str, waiting: list[_Line]) -> tuple[bool, str]:
    """Whether a part's name that has a number, "3. Typos", is a point and no heading, and the
    doubt there is of it. It is a point where nothing of its own stands below it, or where it
    stands in a count, "2." above it or "4." below; and a heading where the points below start at
    1 again, or its number follows the last part's, "1. Major comments". But a line drawn under
    "2. Typos" ends the count it goes on with, and a "1." below that line is of another list; under
    "2. Minor comments" the remarks it speaks of follow, with a line or none."""
    own = labels_of(text) if heading.kind == PART and not heading.inline else ()
    if not own:
        return False, ""
    either = "part-or-point" if parts.next_part(own) else ""
    below, ruled = _below(waiting)
    counted = _next_to(parts.count, own)
    if below is None or is_rule(below) or is_closing(below):
        return True, either
    under, numbers = heading_of(below), labels_of(below)
    if under and under.kind == WHO:
        return True, either
    if any(label.value == (*one.value, 1) for label in numbers for one in own):
        return False, ""
    if any(set(label.value) == {1} for label in numbers):
        return ruled and counted and not either and heading.id == _TYPOS, ""
    if either:
        # "3." right below is the next of a list, unless the points above count up to it.
        listed = under is None and _next_to(own, numbers) and not _next_to(parts.count, numbers)
        return False, either if counted or listed else ""
    return counted or (under is None and _next_to(own, numbers)), ""


def _below(waiting: list[_Line]) -> tuple[str | None, bool]:
    """The next line of words, or the one after the rule drawn right under this line, and whether
    there is such a rule."""
    lines = (line.text for line in reversed(waiting) if not blank(line.text))
    first = next(lines, None)
    ruled = bool(waiting) and first == waiting[-1].text and is_rule(first)
    return (next(lines, None) if ruled else first), ruled


def _next_to(labels: Sequence[Label], others: Sequence[Label]) -> bool:
    """Whether one of `others` is the number after one of `labels`, written the same."""
    return any(one.style == other.style and other.value == (*one.value[:-1], one.value[-1] + 1)
               for one in labels for other in others)  # fmt: skip


def _is_text(parts: _Parts, heading: Heading, text: str) -> bool:
    """Whether what reads as a heading is a line of a sentence, or of a signature."""
    if parts.now.kind == CLOSING:
        signed = parts.held and is_closing(parts.above or "") and not parts.blank
        if heading.bare or (signed and not heading.inline):
            return True
    if heading.bare and not parts.blank and parts.above is not None and (
        not numbering.ends(parts.above)
    ):  # fmt: skip
        return True  # "Ada Fictional", then "Associate Editor"
    if heading.inline:
        return parts.wraps() and lower(text)
    return parts.goes_on() or (parts.wraps() and (heading.stopped or lower(text)))


def _headed(parts: _Parts, heading: Heading, line: _Line, doubt: str) -> _Line | None:
    doubt = "mid-sentence" if parts.goes_on() else doubt
    more = {"names": heading.kind == WHO, "again": heading.id in parts.whos}
    if heading.kind == WHO:
        who = parts.person(_Who(heading.id, heading.prefix, heading.named))
        parts.turn(kind=_TEXT, who=who, section=None, slug="", remarks=True, ended=False)
        parts.last_who = who
    elif heading.kind == PART:
        parts.turn(kind=_TEXT, who=parts.now.who or parts.last_who, section=heading.named,
                   slug=heading.id, remarks=True, ended=False)  # fmt: skip
        parts.headed = labels_of(line.text) or parts.headed
    else:
        parts.turn(kind=_TEXT, section=None, slug="", remarks=True, ended=False)
    if not heading.inline:
        parts.aside(HEADING, line, doubt, **more)
        return None
    parts.aside(HEADING, replace(line, text=line.text[: heading.end]), doubt, **more)
    return replace(line, text=line.text[heading.end :], taken=line.taken + 1)


def _by_label(parts: _Parts, line: _Line) -> bool:
    """Put `line` where it starts with a number that names its reviewer, "R1.3", in that one's
    remarks, and say whether it does."""
    label = by_reviewer(line.text)
    if label is None or not parts.names(label, line.text):
        return False
    unsure = parts.wraps()
    parts.counted[label.reviewer] = label.value
    turned = _turned(parts, label)
    parts.add(replace(line, doubt="mid-sentence") if turned and unsure else line)
    return True


def _turned(parts: _Parts, label: Label) -> bool:
    """Turn to the reviewer that `label` names, and say whether it is another."""
    now = parts.now.who
    if now and now.prefix == label.reviewer and parts.now.kind == _TEXT:
        return False
    met = next((who for who in parts.whos.values() if who.prefix == label.reviewer), None)
    kind = "referee" if label.referee else "reviewer"
    who = met or parts.person(_Who(f"{kind}-{label.reviewer}", label.reviewer, label.named))
    parts.turn(kind=_TEXT, who=who, section=None, slug="", remarks=True, ended=False)
    parts.last_who = who
    return True


def _of_one(parts: list[_Part], by_line: bool) -> list[_Part]:
    """The parts of a letter that names no reviewer, given to one from the first heading over
    remarks, or the first number, on. Where it has neither, all but its greeting is remarks."""
    texts = [at for at, part in enumerate(parts) if part.kind == _TEXT]
    counted = {at for at in texts if _read(parts[at], by_line).starts}
    first = next((at for at in texts if parts[at].remarks or at in counted), None)
    if first is None:
        out = []
        for at, part in enumerate(parts):
            if at not in texts:
                out.append(part)
                continue
            greeting = next((n for n, line in enumerate(part.lines) if not blank(line.text)), None)
            if at == texts[0] and greeting is not None and is_greeting(part.lines[greeting].text):
                out.append(replace(part, lines=part.lines[: greeting + 1]))
                part = replace(part, lines=part.lines[greeting + 1 :])
            if not all(blank(line.text) for line in part.lines):
                out.append(replace(part, who=_ONE))
            elif part.lines:
                out.append(part)
        return out
    return [replace(part, who=_ONE) if at >= first and (part.kind == _TEXT or at in counted)
            else part for at, part in enumerate(parts)]  # fmt: skip


# -------------------------------------------------------------------------- the points of a part


@dataclass
class _Draft:
    """A piece while its id is still to be given."""

    kind: str
    lines: tuple[_Line, ...]
    why: str = ""
    who: _Who | None = None
    section: str | None = None
    slug: str = ""
    label: Label | None = None
    doubts: list[str] = field(default_factory=list)
    id: str = ""

    def text(self) -> str:
        return "".join(line.text for line in self.lines)

    def comment(self) -> str:
        """The remark, without its number and the marks around it."""
        text = self.text()
        said = text.lstrip()
        if self.label:
            said = said[self.label.end - (len(self.lines[0].text) - len(said_of(self.lines[0]))) :]
        return said.strip()

    def piece(self) -> Piece:
        full = [line.number for line in self.lines if not blank(line.text)]
        first, last = (full[0], full[-1]) if full else (self.lines[0].number, self.lines[-1].number)
        said = {"text": self.text(), "first": first, "last": last,
                "doubts": tuple(Doubt.of(code) for code in dict.fromkeys(self.doubts))}  # fmt: skip
        if self.kind == LEFT_OUT or self.who is None:
            return Piece(LEFT_OUT, why=self.why, **said)  # type: ignore[arg-type]
        label = self.lines[0].text[: self.label.end] if self.label else ""
        return Piece(POINT, reviewer=self.who.id, named=self.who.named, section=self.section,
                     id=self.id, number=self.label.shown if self.label else None, label=label,
                     comment=self.comment(), **said)  # type: ignore[arg-type] # fmt: skip


def said_of(line: _Line) -> str:
    return line.text.lstrip()


def _own(who: _Who | None) -> int | None:
    return int(who.prefix) if who and who.prefix.isdigit() else None


def _read(part: _Part, by_line: bool, *before: tuple[int, ...]) -> numbering.Numbers:
    return numbering.read([line.text for line in part.lines], by_line=by_line, before=before,
                          own=_own(part.who), strict=part.who is None)  # fmt: skip


def _drafts(parts: list[_Part], by_line: bool) -> list[_Draft]:
    out: list[_Draft] = []
    last: tuple[int, ...] = ()  # where the count stood last, and where each reviewer's own did
    lasts: dict[str, tuple[int, ...]] = {}
    for part in parts:
        if part.kind in (HEADING, RULE, FORM):
            out.append(_Draft(LEFT_OUT, part.lines, why=part.kind,
                              doubts=[part.doubt] if part.doubt else []))  # fmt: skip
            continue
        who = part.who.id if part.who else ""
        own = lasts.get(who, ())
        numbers = _read(part, by_line, *filter(None, (own, last)))
        if numbers.starts:
            goes_on = bool(own) and numbering.follows(own, numbers.starts[0].label.value)
            part = replace(part, after_rule=part.after_rule and not goes_on)
            lasts[who] = last = numbers.starts[-1].label.value
        out += _of_part(part, numbers, by_line)
    return out


def _of_part(part: _Part, numbers: numbering.Numbers, by_line: bool) -> list[_Draft]:
    lines, starts = part.lines, {start.at: start for start in numbers.starts}
    cuts = sorted({*starts, *numbers.titles, len(lines)})
    who, more = part.who, []
    if who is None:
        who = _EDITOR
        more = ["editor-guessed", *(["after-closing"] if part.ended else [])]
    elif part.ended:
        more = ["after-closing"]
    out = _unnumbered(part, lines[: cuts[0]], numbers, by_line)
    section, slug = part.section, part.slug
    ruled = part.after_rule and all(blank(line.text) for line in lines[: cuts[0]])
    for at, end in zip(cuts, cuts[1:], strict=False):
        if at in numbers.titles:
            section = lines[at].text.strip().strip("*_#=~ ").rstrip(":： ")
            slug = _slug(section)
            out.append(_Draft(LEFT_OUT, lines[at:end], why=HEADING, doubts=["title-guessed"]))
            continue
        start = starts[at]
        draft = _Draft(POINT, lines[at:end], who=who, section=section, slug=slug,
                       label=start.label)  # fmt: skip
        if start.label.part:
            draft.section, draft.slug = start.label.part_named, start.label.part
        rule = ["after-rule"] if ruled and start is numbers.starts[0] else []
        draft.doubts = [*more, *start.doubts, *rule, *_inside(lines, numbers, at, end)]
        if start is numbers.starts[-1] and _runs_past(draft, by_line):
            draft.doubts.append("after-last")
        if _counts_on(draft):
            draft.doubts.append("number-in-line")
        if not any(char.isalnum() for char in draft.comment()):
            draft.doubts.append("empty")
        out.append(draft)
    return out


def _slug(title: str) -> str:
    """What the id of a point under `title` says: its letters and digits, as far as they are
    in a plain alphabet."""
    plain = unicodedata.normalize("NFKD", title.casefold()).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[a-z0-9]+", plain))[:24].strip("-")


def _inside(lines: Sequence[_Line], numbers: numbering.Numbers, at: int, end: int) -> list[str]:
    """What the lines from `at` to `end` leave in doubt."""
    found = []
    for n in range(at, end):
        text = lines[n].text
        if n in numbers.inside:
            found.append(numbers.inside[n])
        if lines[n].doubt:
            found.append(lines[n].doubt)
        said = text.strip()
        alone = said.isdigit() and len(said) <= 3 and (
            n == 0 or n + 1 == len(lines) or blank(lines[n - 1].text) or blank(lines[n + 1].text)
        )  # fmt: skip
        if alone or is_page(text):
            found.append("page-line")
    return found


def _runs_past(draft: _Draft, by_line: bool) -> bool:
    """Whether another paragraph stands in the point after its first: no page's number, no item
    of a list, and no end of a sentence begun above."""
    said = draft.comment().split("\n")
    for at, line in enumerate(said[1:], 1):
        if (by_line or not said[at - 1].strip()) and line.strip() and not (
            lower(line) or is_page(line) or is_bullet(line) or numbering.labels_of(line)
            or line.strip().isdigit()
        ):  # fmt: skip
            return True
    return False


def _counts_on(draft: _Draft) -> bool:
    """Whether the next number of the count stands inside a line of the point, as where a form
    has run a list together: "State the dose. 2. State the aim." """
    if draft.label is None or draft.label.kind != FIGURES:
        return False
    *above, last = draft.label.value
    following = ".".join(map(str, (*above, last + 1)))
    return any(
        found.group(1) == following
        and not _SHORTENED.search(line[max(0, found.start() - 6) : found.start() + 1])
        for line in draft.comment().split("\n")
        for found in _IN_LINE.finditer(line)
    )


def _unnumbered(part: _Part, lines: tuple[_Line, ...], numbers: numbering.Numbers,
                by_line: bool) -> list[_Draft]:  # fmt: skip
    """The words of a part before its first number, or all of them where it has none."""
    if not lines:
        return []
    if part.who is None or (part.who is _ONE and numbers.starts and not part.remarks
                            and not part.after_rule):  # fmt: skip
        return [_Draft(LEFT_OUT, lines, why=CLOSING if part.kind == CLOSING else OPENING)]
    whole = _Draft(POINT, lines, who=part.who, section=part.section, slug=part.slug)
    if numbers.starts:
        whole.doubts = ["after-rule" if part.after_rule else "before-numbers",
                        *_inside(lines, numbers, 0, len(lines))]  # fmt: skip
        return [whole]
    out = []
    for at, end in _paragraphs([line.text for line in lines], by_line):
        why = "after-rule" if part.after_rule and not out else "no-number"
        out.append(replace(whole, lines=lines[at:end],
                           doubts=[why, *_inside(lines, numbers, at, end)]))  # fmt: skip
    return out


def _paragraphs(lines: list[str], by_line: bool) -> list[tuple[int, int]]:
    """Where each paragraph of `lines` starts and ends, the blank lines under it included. An
    item of a bulleted list is one. Where no line is blank and each ends a sentence, each line
    is one, as in a text copied from a page or from Word."""
    full = [at for at, line in enumerate(lines) if not blank(line)]
    if not full:
        return [(0, len(lines))]
    whole = by_line or (len(full) > 1 and full[-1] - full[0] + 1 == len(full)
                        and all(numbering.ends(lines[at]) for at in full))  # fmt: skip
    starts = [0]
    for last, at in zip(full, full[1:], strict=False):
        line = lines[at]
        if line.strip().isdigit() or is_page(line) or not any(map(str.isalnum, line)):
            continue
        apart = whole or at > last + 1
        listed = is_bullet(line) or (PLACE.match(line) and numbering.ends(lines[last]))
        if listed or (apart and not (lower(line) and not numbering.ends(lines[last]))):
            starts.append(at)
    return list(zip(starts, [*starts[1:], len(lines)], strict=True))


# ---------------------------------------------------------------------------------- the ids


def _joined(drafts: list[_Draft]) -> list[_Draft]:
    """The drafts, the blank lines a piece would start with put with the one before it, where
    there is one, and what is left out for one reason put together."""
    out: list[_Draft] = []
    leading: tuple[_Line, ...] = ()
    for draft in drafts:
        full = next((at for at, line in enumerate(draft.lines) if not blank(line.text)), None)
        if out:
            out[-1].lines += draft.lines[:full]
            draft.lines = draft.lines[full:] if full is not None else ()
        elif full is None:
            leading += draft.lines
        if full is None:
            continue
        if out and draft.why in (OPENING, CLOSING) and out[-1].why == draft.why:
            out[-1].lines += draft.lines
        else:
            out.append(draft)
    if leading and out and out[0].label is None:
        out[0].lines = leading + out[0].lines
    elif leading:
        out.insert(0, _Draft(LEFT_OUT, leading, why=OPENING))
    return out


def _numbered(drafts: list[_Draft]) -> None:
    """Give each point its id, no two of one reviewer the same."""
    points: dict[str, list[_Draft]] = {}
    for draft in drafts:
        if draft.kind == POINT and draft.who:
            points.setdefault(draft.who.id, []).append(draft)
    for own in points.values():
        taken: dict[str, int] = {}
        for draft, said in zip(own, _said(own), strict=True):
            draft.id = said
            while draft.id in taken:
                taken[said] += 1
                draft.id = f"{said}-{taken[said]}"
            taken[draft.id] = 1


def _said(own: list[_Draft]) -> list[str]:
    """The id of each of one reviewer's points, before two the same are told apart."""
    numbers: dict[str, set[str]] = {}
    for draft in own:
        if draft.label:
            numbers.setdefault(draft.label.shown, set()).add(draft.slug)
    by_part = any(len(slugs) > 1 for slugs in numbers.values())
    assert own[0].who is not None
    prefix = own[0].who.prefix
    whole = bool(numbers) and all(said.startswith(f"{prefix}.") for said in numbers)
    out = []
    count = 0
    for draft in own:
        if draft.label is None:
            count += 1
            if numbers:
                out.append(f"{prefix}.{draft.slug}" if draft.slug else _put(prefix, "0"))
            else:
                out.append(_put(prefix, str(count)))
        elif by_part and draft.slug:
            out.append(f"{prefix}.{draft.slug}.{draft.label.shown}")
        else:
            out.append(draft.label.shown if whole else _put(prefix, draft.label.shown))
    return out


def _put(prefix: str, number: str) -> str:
    """ "2.3" for the third of Reviewer 2, and "E3" for the editor's."""
    return prefix + ("." if prefix[-1:].isdigit() or not number[0].isdigit() else "") + number


def _of_letter(parts: list[_Part], points: list[Piece]) -> list[str]:
    """What is not sure of the letter as a whole."""
    if not points:
        return ["no-point"]
    out = ["no-reviewer"] if any(part.who is _ONE for part in parts) else []
    order = [part.who for part in parts if part.who and part.kind == _TEXT
             and not all(blank(line.text) for line in part.lines)]  # fmt: skip
    turns = [who.id for at, who in enumerate(order) if not at or order[at - 1] is not who]
    met = {int(who.prefix) for who in order if who.prefix.isdigit()}
    if met and len(met) < max(met) - min(met) + 1:
        out.append("reviewer-missing")
    if len(set(turns)) < len(turns):
        out.append("reviewer-again")
    return out
