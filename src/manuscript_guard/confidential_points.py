"""What a model on this computer said of somebody else's paper, held to the paper's own words.

Nothing it says is taken on its word. A point stands where the words it quotes stand in the paper,
and the section is the one they are in. One whose words are not there is set apart with the reason,
and so is whatever says what should become of the paper: that is the reviewer's to say, and the
editor's. A point that is not set apart may be wrong all the same.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from manuscript_guard.anchoring import QUOTE_WORDS, Read, read_of, stands, words
from manuscript_guard.contracts._schema import load_schema

NOT_THERE, TOO_SHORT, VERDICT = "not-in-paper", "too-short", "verdict"
MAJOR = "major"


@dataclass(frozen=True)
class Section:
    """A section of a text: its title as printed, "" before the first heading, and its words."""

    title: str
    body: str


@dataclass(frozen=True)
class Text:
    """A file of the paper as it is read, and its sections."""

    whole: str
    sections: tuple[Section, ...]


@dataclass(frozen=True)
class Point:
    """What the model has against the paper, and the words it is about. `file` is the number of the
    text they stand in, and `section` its section, None where that is before the first heading or
    in no section's text; `apart` is why the point is set apart, or None."""

    severity: str
    quote: str
    said: str
    file: int | None = None
    section: str | None = None
    apart: str | None = None


@dataclass(frozen=True)
class Held:
    summary: str
    summary_apart: str | None
    #: In the order of the paper, the major ones first within a section.
    points: tuple[Point, ...]
    apart: tuple[Point, ...]


def held(answer: Mapping[str, Any], texts: Sequence[Text]) -> Held:
    """A model's answer (`parsed`), each point where its words stand, or set apart."""
    whole = [read_of([text.whole]) for text in texts]
    sections = [[read_of([f"# {one.title}\n\n{one.body}"]) for one in text.sections]
                for text in texts]  # fmt: skip
    placed: list[tuple[int, int, Point]] = []
    apart: list[Point] = []
    for one in answer["points"]:
        severity, quote, said = one["severity"], one["quote"], one["point"]
        file = _first(quote, whole)
        why = _why_apart(quote, said, file is not None)
        if file is None or why:
            apart.append(Point(severity, quote, said, apart=why))
            continue
        at = _first(quote, sections[file])
        title = "" if at is None else texts[file].sections[at].title
        placed.append((file, len(sections[file]) if at is None else at,
                       Point(severity, quote, said, file, title or None)))  # fmt: skip
    placed.sort(key=lambda one: (one[0], one[1], one[2].severity != MAJOR))
    summary = answer["summary"]
    return Held(summary, VERDICT if says_a_verdict(summary) else None,
                tuple(point for _file, _at, point in placed), tuple(apart))  # fmt: skip


def _first(quote: str, reads: Sequence[Read]) -> int | None:
    return next((number for number, read in enumerate(reads) if stands(quote, read)), None)


def _why_apart(quote: str, said: str, there: bool) -> str | None:
    if not there:
        return TOO_SHORT if words(quote) < QUOTE_WORDS else NOT_THERE
    return VERDICT if says_a_verdict(said) else None


# ------------------------------------------------------------------------- the model's own answer


@cache
def asked_for() -> dict[str, Any]:
    """The schema that Ollama is given, and that the answer is held to. Not to be changed."""
    schema = load_schema("confidential-reply")
    return {key: value for key, value in schema.items() if not key.startswith("$")}


def parsed(text: str) -> dict[str, Any]:
    """The answer as an object of that shape. `ReplyRefused` for any other: nothing is mended."""
    from manuscript_guard.panel.reply import fitting, one_object

    return fitting(one_object(text), asked_for())


# --------------------------------------------------------------------------------------- a verdict

_PAPER = r"(?:paper|manuscript|article|submission)"
_WORK = rf"(?:{_PAPER}|study|work|report|it)"
_ENDS = (r"(?:(?:rejection|acceptance)(?!\s+(?:of|rates?|by|among|in|criteri))"
         rf"|(?:rejection|acceptance)\s+of\s+(?:the|this|your)\s+{_PAPER}"
         r"|(?:major|minor|substantial|extensive)\s+revisions?(?!\s+of)"
         r"|publication(?!\s+(?:bias|dates?|years?|types?|status|of\s+(?!(?:the|this)\s+paper)))"
         r"|to\s+(?:reject|accept|publish|decline))")  # fmt: skip
_MUST_BE = (r"(?:should|must|can(?:not)?|could|may|ought\s+to|deserves\s+to|needs?\s+to|has\s+to)"
            r"\s+(?:not\s+|never\s+)?be\s+(?:\w+ly\s+)?")  # fmt: skip
#: What a review says in the words of a verdict, and is none: when a thing is to be done, what
#: becomes of a hypothesis, that the code or the data are to be published, and what is granted.
_NONE = re.compile("|".join((
    r"\b(?:before|until|after|prior\s+to|upon)\s+(?:(?:its|the|final|full)\s+){0,2}"
    r"(?:publication|acceptance)\b",
    r"\bnull\b(?:[^.;]|\.(?=\d)){0,80}?\b(?:it|they)\s+(?:can(?:not)?(?:\s+not)?|(?:could|may)"
    r"(?:\s+not)?|(?:should|must)\s+not)\s+be\s+rejected\b",
    r"\bto\s+(?:reject|accept|publish)\s+(?:(?:an?|all|any|both|the|this|that|these|their|its|of"
    r"|full|raw|analysis|study)\s+){0,3}"
    r"(?:null|hypothes[ie]s|codes?|data(?:sets?)?|protocols?|plans?|scripts?)\b",
    r"\b(?:codes?|data(?:sets?)?|protocols?|plans?|scripts?)\s+(?:\w+\s+){0,2}?(?:of|from|in|behind"
    rf"|for|with)\s+(?:the|this|that|their|your)\s+{_WORK}\s+{_MUST_BE}published\b",
    rf"\bit\s+{_MUST_BE}accepted\s+that\b",
)), re.IGNORECASE)  # fmt: skip
#: How a verdict is said, in English. Whole phrases: a paper is about what is accepted, rejected
#: and published as often as a review is.
_VERDICTS = re.compile("|".join((
    rf"\b(?:recommend|suggest|advis|propos|support|favou?r|endors)\w*\b[^.;]{{0,40}}?\b{_ENDS}",
    rf"\b{_WORK}(?:,[^,.;]{{1,60}},)?\s+{_MUST_BE}(?:rejected|accepted|published|declined)\b",
    r"\b(?:un)?(?:suitable|acceptable|ready|fit|appropriate)\s+for\s+"
    r"(?:publication|acceptance|publishing|(?:this|the)\s+journal)\b",
    r"\b(?:un)?publishable\b",
    r"\b(?:major|minor|substantial|extensive)\s+revisions?\s+(?:is|are|would|will|before)\b",
    rf"\b(?:accept|reject|decline|publish)(?:ing)?\s+(?:the|this|your)\s+{_PAPER}\b",
    r"\b(?:merits?|deserves?|warrants?|justif(?:y|ies))\s+(?:publication|rejection|acceptance)\b",
)), re.IGNORECASE)  # fmt: skip


def says_a_verdict(text: str) -> bool:
    """Whether a text says what should become of the paper, in one of the ways above."""
    left = _NONE.sub(lambda found: "_" * len(found[0]), " ".join(text.split()))
    return _VERDICTS.search(left) is not None
