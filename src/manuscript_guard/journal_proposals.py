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
other value (`journal_words`, `journal_block_words`), a limit of 0 or 1 with them. One that fails is
no proposal. It is counted with its reason (`REASONS`), and the sentence the model may have meant is
not looked for: a rule matched by likeness would carry words that nobody wrote.

A box has one sentence of the page and many values, and a model that reads the sentence right may
add a value the sentence does not give. So each is held for itself: those that the words say are
one proposal, and each other is counted (`_by_fields`).

What the profile has of the same style, statement or box, and a proposal does not say, stays in it
(`over`): that the style numbers, where the model gave its name alone. The person is shown the two
together, and agrees to that. A number of a box is held to the box's one sentence, so one that the
new words do not say cannot stay: it is named to the person (`Held.left_out`), whose yes takes it
out.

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
from manuscript_guard.gates.journal_quotes import _on_page, says_number, standing
from manuscript_guard.journal_block_words import says as block_says
from manuscript_guard.journal_blocks import block_of, by_fields, of_the_page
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
from manuscript_guard.journal_rules import ASKED, REFERENCES, digest_of_those, rule_digest
from manuscript_guard.journal_words import says
from manuscript_guard.journal_write import MANUAL
from manuscript_guard.literature.sources import normalise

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

    #: A rule of `ASKED`, or `manual` for one that no check reads.
    rule: str
    #: As the profile would have it; for `manual`, what the page asks, in the model's words.
    value: object
    quote: str
    #: What `--agreed` names it by. It is the digest the rule would have in the profile.
    digest: str
    #: Of a statement, whether it stands under its usual heading, since the entry gives it none.
    usual: bool = False
    #: The values of the entry, as a person would type them.
    typed: tuple[str, ...] = ()
    #: The numbers of the profile's own box that these words do not say, each as it is typed: a yes
    #: takes them out.
    left_out: tuple[str, ...] = ()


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
    if rule != MANUAL and rule not in ASKED:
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
    if block_of(rule) is None:
        _of_its_own(rule, values, value, said)
    elif not any(block_says(rule, value, said, before) for before in _before(pages, rule, said)):
        raise NoProposal(NOT_SAID)
    elif by_fields(rule) and any(_field(one) == "heading" for one in values):
        raise NoProposal(VALUE)  # the box is looked for under its usual one, until a person says
    usual = rule.startswith(_STATEMENT) and not any(one.strip() for one in values)
    return Held(rule, value, said, rule_digest(rule, value, said), usual, tuple(values))


def _before(pages: Pages, rule: str, said: str) -> Iterable[str]:
    """What each page has before each place the words stand on it, for the rule's own pages, with
    its lines, by which a heading is known."""
    words = normalise(said).lower()
    for page, text in pages:
        if text is not None and page.holds(rule):
            folded = normalise(text)
            lines = "\n".join(one for one in map(normalise, text.splitlines()) if one)
            if lines.replace("\n", " ") != folded:  # no heading is known then
                lines = folded
            for at in standing(folded.lower(), words):
                yield lines[:at]


def over(one: Held, was: object) -> Held:
    """The proposal laid over what the profile has of the rule, `was`: what it does not say of the
    same thing stays. A statement that it gives no heading stays as it is, with the page's words. Of
    a box, a number that these words do not say is left out, and named."""
    value = one.value
    left: tuple[str, ...] = ()
    if one.rule == REFERENCES and isinstance(value, dict):
        value = _style_over(value, was, one.quote)
    elif one.rule.startswith(_STATEMENT) and isinstance(value, dict) and isinstance(was, Mapping):
        value = dict(was) if one.usual else {**was, **value}
    elif by_fields(one.rule) and isinstance(value, dict) and isinstance(was, Mapping):
        value, left = _over_the_box(one, value, was)
    if value == one.value and not left:
        return one
    return replace(one, value=value, digest=rule_digest(one.rule, value, one.quote), left_out=left)


def _over_the_box(
    one: Held, value: Mapping[str, object], was: Mapping[str, object]
) -> tuple[dict[str, object], tuple[str, ...]]:
    """The values of the box, each of the profile's that is not given again among them, and those
    numbers of the profile's that the words do not say."""
    had = of_the_page(one.rule, was)
    stays: dict[str, object] = {}
    left = []
    for name, number in (had.items() if isinstance(had, Mapping) else ()):
        if name in value and name not in ("id", "heading"):
            continue
        if (isinstance(number, (int, float)) and not isinstance(number, bool)
                and not says_number(one.rule, one.quote, number)):  # fmt: skip
            left.append(f"{name}={number}")
        else:
            stays[name] = number
    return {**value, **stays}, tuple(left)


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
    refused: list[tuple[object, str]] = []
    for entry in entries:
        try:
            one: Held | None = hold(entry, pages, path)
        except NoProposal as exc:
            one, gone = _by_fields(entry, exc.why, pages, path)
            refused += gone
        if one is not None:
            holds.setdefault((one.rule, one.digest), one)
    return list(holds.values()), refused


def _field(typed: str) -> str:
    return typed.partition("=")[0].strip()


def _by_fields(entry: object, why: str, pages: Pages, path: Path) -> tuple[
    Held | None, list[tuple[object, str]]
]:  # fmt: skip
    """What is left of an entry that is no proposal as a whole, for the reason `why`: where it is of
    a box, or of the resolution of each kind of figure, the values that its words say."""
    whole: list[tuple[object, str]] = [(entry, why)]
    if why in (SHAPE, UNKNOWN, TOO_FEW, NOT_THERE):
        return None, whole
    rule, values, quote = typed(entry)
    names = list(dict.fromkeys(map(_field, values)))
    if not by_fields(rule) or len(names) < 2:
        return None, whole
    said: list[str] = []
    gone: list[tuple[object, str]] = []
    for name in names:
        part = {"rule": rule, "values": [one for one in values if _field(one) == name],
                "quote": quote}  # fmt: skip
        try:
            said += hold(part, pages, path).typed
        except NoProposal as exc:
            gone.append((part, exc.why))
    if not said:
        return None, whole
    try:
        return hold({"rule": rule, "values": said, "quote": quote}, pages, path), gone
    except NoProposal as exc:  # each is said, and not the two together: a least above its most
        return None, [(entry, exc.why)]


# ------------------------------------------------------------------------ what is on file


def folder(project: Project, slug: str) -> Path:
    return project.root / READINGS / slug


def readings(project: Project, slug: str, path: Path, pages: Pages) -> list[Reading]:
    """The readings kept of the journal's pages, the newest first, each held to the pages as they
    are now. `path` is the profile's."""
    where = folder(project, slug)
    if not where.is_dir():
        return []
    now = digest_of_those(those_sent(pages))
    found = [_reading(one, pages, path, now) for one in sorted(where.glob("*.yaml"))]
    return sorted(found, key=lambda one: (one.on or "", _of_the_day(one.path)), reverse=True)


def those_sent(pages: Pages) -> Pages:
    """The pages a model is asked about: each that holds a rule of `ASKED`. The page of the
    journal's sharing policy, where that is one of its own, holds none."""
    return [(page, text) for page, text in pages if any(map(page.holds, ASKED))]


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


__all__ = ["READINGS", "REASONS", "SCHEMA", "Held", "NoProposal", "Proposal",
           "Reading", "folder", "hold", "over", "proposals", "readings", "sorted_out",
           "those_sent", "typed"]  # fmt: skip
