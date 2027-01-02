"""What a model proposed of the journal's rules, and what of it is given to a person to confirm.

`journal --propose` (`panel/journal.py`) has a model read the journal's stored pages for one type of
article, and keeps its answer in `profiles/journals/readings/`. Nothing here asks a model anything,
and nothing of a reading is in the profile: a rule a model proposed holds the paper to nothing until
a person confirms it (`journal_confirm`), and `check` says nothing of it.

A model that copies a sentence can change it, take the limit of another type of article, or the name
of the abstract for a heading inside it. So each entry of an answer is held before it is given
(`hold`), to what a person's own word is held to, its words on a page, three at the least, with the
number in them, and to four things more: each heading it gives is in the words, "Abstract" is no
heading inside an abstract, the words of a statement name what it is about, and the words say any
other value (`journal_words`), a limit of 0 or 1 with them. One that fails is no
proposal. It is counted with its reason (`REASONS`), and the sentence the model may have meant is
not looked for: a rule matched by likeness would carry words that nobody wrote.

What the profile has of the same style or statement, and a proposal does not say, stays in it
(`over`): that the style numbers, where the model gave its name alone. The person is shown the two
together, and agrees to that.

They are held again each time they are read, to the pages as they are then. So a reading of pages
that have changed still proposes what they still say, and is said to be old; and a file that was
written by hand proposes nothing that the page does not say.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.journal_quotes import _on_page
from manuscript_guard.journal_blocks import block_of
from manuscript_guard.journal_confirm import (
    NO_FORMAT,
    NO_NUMBER,
    NOT_THERE,
    TOO_FEW,
    NotSaid,
    Pages,
    _one_line,
    held,
    style_over,
    value_of,
)
from manuscript_guard.journal_form import STATEMENTS, headings_of
from manuscript_guard.journal_rules import ASKED, REFERENCES, pages_digest, rule_digest
from manuscript_guard.journal_words import says
from manuscript_guard.journal_write import MANUAL

SCHEMA = "manuscript-guard/journal-reading/1"
READINGS = Path("profiles") / "journals" / "readings"

SHAPE, UNKNOWN, VALUE, HEADING = "shape", "unknown-rule", "value", "heading"
ABSTRACT, STATEMENT, NOT_SAID = "abstract", "statement", "not-said"
#: Why an entry of an answer is no proposal, and how a person is told.
REASONS: dict[str, str] = {
    SHAPE: "not in the form that was asked for",
    UNKNOWN: "names no rule of the list",
    VALUE: "gives a value that the rule does not take",
    TOO_FEW: "gives fewer than three words of the page",
    NOT_THERE: "gives words that are on no stored page",
    NO_NUMBER: "gives words that do not say its number",
    NO_FORMAT: "gives words that do not name its kind of file",
    HEADING: "gives a heading that is not in its words",
    ABSTRACT: 'gives "Abstract" as a heading inside the abstract',
    STATEMENT: "gives words that do not say what the statement is about",
    NOT_SAID: "gives words that do not say its value",
}

#: The rules a model is asked for. Of the boxes, the graphical abstract and the figures' files a
#: person's word alone is taken so far.
OF_A_MODEL = tuple(key for key in ASKED if block_of(key) is None)
#: The rules whose value is a heading of the paper, or the name of a checklist, which the page
#: writes: each has to be in the words.
_WRITTEN = ("structure.required_sections", "structure.abstract_headings",
            "structure.abstract_title", "reporting_guidelines")  # fmt: skip
#: What the words that ask for a statement speak of, in English as the statements are.
_ABOUT = {
    "funding": r"fund|grant|support|sponsor|financ",
    "competing-interests": r"interest|conflict",
    "ethics": r"ethic|review board|\birb\b|helsinki",
    "consent": r"consent",
    "data-availability": r"\bdata\b|dataset",
    "author-contributions": r"contribut|\bcredit\b|\broles?\b|did what",
    "trial-registration": r"regist",
    "use-of-ai": r"artificial intelligence|\bai\b|generative|language model|chatbot|\bllms?\b",
}
_STATEMENT = "required_statements."
#: The most characters of a rule in a model's own words, for `manual`.
LONGEST = 300


class NoProposal(Exception):
    """An entry that is given to nobody, for the reason `why` (`REASONS`)."""

    def __init__(self, why: str) -> None:
        super().__init__(REASONS[why])
        self.why = why


@dataclass(frozen=True)
class Held:
    """An entry of an answer that says what the page says."""

    #: A rule of `OF_A_MODEL`, or `manual` for one that no check reads.
    rule: str
    #: As the profile would have it; for `manual`, what the page asks, in the model's words.
    value: object
    quote: str
    #: What `--agreed` names it by. It is the digest the rule would have in the profile.
    digest: str
    #: Of a statement, whether it stands under its usual heading, since the entry gives it none.
    usual: bool = False


@dataclass(frozen=True)
class Reading:
    """One model's reading of the journal's pages, as it is kept."""

    path: Path
    #: Why it cannot be read, None where it can.
    why: str | None = None
    reader: str | None = None
    on: str | None = None
    article_type: str | None = None
    #: Whether the pages were changed since; None where that cannot be told, since one of them is
    #: not stored here and the profile does not say what it was.
    old: bool | None = None
    holds: tuple[Held, ...] = ()
    #: How many entries are no proposal, by reason, in the order of `REASONS`.
    refused: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class Proposal:
    """What one or more readings propose of a rule, in one value with the same words."""

    held: Held
    readings: tuple[Reading, ...]


# --------------------------------------------------------------------------- what is held


def typed(entry: object) -> tuple[str, list[str], str]:
    """The rule an entry names, its values as a person would type them, and its words. Raises
    NoProposal where it is not of that shape. A number or a yes is read as it would be typed, which
    is what a model means by either."""
    if not isinstance(entry, dict):
        raise NoProposal(SHAPE)
    rule, given, quote = entry.get("rule"), entry.get("values", []), entry.get("quote")
    given = given if isinstance(given, list) else [given]
    said = ["yes" if one is True else "no" if one is False else str(one) for one in given
            if isinstance(one, (str, int))]  # fmt: skip
    if not isinstance(rule, str) or not isinstance(quote, str) or len(said) != len(given):
        raise NoProposal(SHAPE)
    return rule, said, quote


def hold(entry: object, pages: Pages, path: Path) -> Held:
    """The entry as a proposal. Raises NoProposal for one that is none. `path` is the profile's."""
    rule, values, quote = typed(entry)
    if rule != MANUAL and rule not in OF_A_MODEL:
        raise NoProposal(UNKNOWN)
    try:
        said = _one_line(quote)
        value = _in_words(values) if rule == MANUAL else value_of(rule, _values(rule, values))
    except NotSaid:
        raise NoProposal(VALUE) from None
    try:
        if rule == MANUAL:
            held(pages, path, f"{MANUAL}: {value}", None, said)
        else:
            held(pages, path, rule, value, said)
    except NotSaid as exc:
        raise NoProposal(exc.why or VALUE) from None
    _of_its_own(rule, values, value, said)
    usual = rule.startswith(_STATEMENT) and not any(one.strip() for one in values)
    return Held(rule, value, said, rule_digest(rule, value, said), usual)


def over(one: Held, was: object) -> Held:
    """The proposal laid over what the profile has of the rule, `was`: what it does not say of the
    same thing stays. A statement that it gives no heading stays as it is, with the page's words."""
    value = one.value
    if one.rule == REFERENCES and isinstance(value, dict):
        value = _style_over(value, was, one.quote)
    elif one.rule.startswith(_STATEMENT) and isinstance(value, dict) and isinstance(was, Mapping):
        value = dict(was) if one.usual else {**was, **value}
    if value == one.value:
        return one
    return replace(one, value=value, digest=rule_digest(one.rule, value, one.quote))


def _style_over(said: dict[str, object], was: object, quote: str) -> dict[str, object]:
    """The proposal with what the profile has beside it of the same style. Of a profile that names
    no style, or where the quote says the other thing, nothing is laid beside it: the question then
    gives what the profile has as what it takes the place of."""
    had = was if isinstance(was, Mapping) else {}
    numbered = had.get("numbered")
    is_other = said.get("style_name") and not had.get("style_name")
    is_contrary = isinstance(numbered, bool) and says(
        REFERENCES, {"numbered": not numbered}, quote)  # fmt: skip
    return said if is_other or is_contrary else style_over(said, was)


def _in_words(values: Sequence[str]) -> str:
    one = _one_line(" ".join(values))
    if not one or len(one) > LONGEST:
        raise NoProposal(VALUE)
    return one


def _values(rule: str, values: list[str]) -> list[str]:
    """A statement's headings are one value, and one with none stands under its usual ones."""
    block, _dot, name = rule.partition(".")
    if block != "required_statements":
        return values
    given = [one for one in values if one.strip()]
    return [" or ".join(given) or STATEMENTS[name].heading]


def _of_its_own(rule: str, values: Sequence[str], value: object, said: str) -> None:
    """What a proposal is held to beside what a person's word is."""
    block, _dot, name = rule.partition(".")
    headings: Iterable[str] = ()
    if block == "required_statements":
        headings = [one for given in values for one in headings_of(given)]
    elif rule in _WRITTEN:
        headings = value if isinstance(value, list) else [str(value)]
    if any(not _on_page(said, one) for one in headings):
        raise NoProposal(HEADING)
    if rule == "structure.abstract_headings" and any(
        one.casefold() == "abstract" for one in headings
    ):
        raise NoProposal(ABSTRACT)
    if block == "required_statements" and not re.search(_ABOUT[name], said, re.IGNORECASE):
        raise NoProposal(STATEMENT)
    if not says(rule, value, said):
        raise NoProposal(NO_NUMBER if block == "limits" else NOT_SAID)


def sorted_out(entries: Iterable[object], pages: Pages, path: Path) -> tuple[
    list[Held], list[tuple[object, str]]
]:  # fmt: skip
    """The entries of an answer that are proposals, each once, and the others with their reasons."""
    holds: dict[tuple[str, str], Held] = {}
    refused = []
    for entry in entries:
        try:
            one = hold(entry, pages, path)
        except NoProposal as exc:
            refused.append((entry, exc.why))
        else:
            holds.setdefault((one.rule, one.digest), one)
    return list(holds.values()), refused


# ------------------------------------------------------------------------ what is on file


def folder(project: Project, slug: str) -> Path:
    return project.root / READINGS / slug


def readings(project: Project, slug: str, path: Path, pages: Pages) -> list[Reading]:
    """The readings kept of the journal's pages, the newest first, each held to the pages as they
    are now. `path` is the profile's."""
    where = folder(project, slug)
    if not where.is_dir():
        return []
    now = pages_digest(pages)
    found = [_reading(one, pages, path, now) for one in sorted(where.glob("*.yaml"))]
    return sorted(found, key=lambda one: (one.on or "", _of_the_day(one.path)), reverse=True)


def _of_the_day(kept: Path) -> int:
    """Which of a model's readings of one day it is, as `panel/journal_run` names them."""
    number = kept.stem.rpartition(".")[2]
    return int(number) if number.isascii() and number.isdigit() else 1


def _reading(kept: Path, pages: Pages, path: Path, now: str | None) -> Reading:
    try:
        document = read_structured(kept)
    except (ContractError, OSError) as exc:
        return Reading(kept, str(exc))
    wrong = validate(document, "journal-reading", kept)
    if not wrong.ok or not isinstance(document, dict):
        said = "; ".join(str(finding.message) for finding in wrong.findings)
        return Reading(kept, said or "it holds no reading")
    holds, gone = sorted_out(document["proposals"], pages, path)
    times = Counter([*(one["why"] for one in document["refused"]), *(why for _one, why in gone)])
    return Reading(
        kept, None, document["reader"], document["read_on"], document["article_type"],
        None if now is None else document["pages_sha256"] != now,
        tuple(holds), tuple((why, times[why]) for why in REASONS if times[why]))  # fmt: skip


def proposals(kept: Sequence[Reading], stated: Mapping[str, object]) -> dict[str, list[Proposal]]:
    """What the readings propose, by rule, each over what the profile has of it, `stated`. Two that
    then say the same are one proposal."""
    by: dict[tuple[str, str], list[Reading]] = {}
    first: dict[tuple[str, str], Held] = {}
    for reading in kept:
        for one in (over(each, stated.get(each.rule)) for each in reading.holds):
            by.setdefault((one.rule, one.digest), []).append(reading)
            first.setdefault((one.rule, one.digest), one)
    out: dict[str, list[Proposal]] = {}
    for key, one in first.items():
        out.setdefault(one.rule, []).append(Proposal(one, tuple(by[key])))
    return out


__all__ = ["OF_A_MODEL", "READINGS", "REASONS", "SCHEMA", "Held", "NoProposal", "Proposal",
           "Reading", "folder", "hold", "over", "proposals", "readings", "sorted_out",
           "typed"]  # fmt: skip
