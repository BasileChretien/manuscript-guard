"""The questions only the authors can answer, and which are open (#803).

On a real study (the bisphosphonates paper, 25 and 26 November 2026) an agent drafted the whole
manuscript without asking who the authors were in which order, their roles, their funding and
interests, or the ethics approval, wrote placeholders, and `check` passed at drafting. Nothing in
the tool made the questions come first.

`data/author_questions.yaml` holds each in its exact words. A question has no file of its own to
answer it in, which could disagree with the one that uses the answer: it is open while that field
of `authors.yaml` is absent, empty or a placeholder (Basile, 2026-11-26). Two are answered in the
manuscript, the Data availability statement and an ethics statement that says no approval was
needed, and G4 says those missing already (`gates/statements.py`, `declaration-missing`).

`check` says each that is open in authors.yaml, and each of the two the manuscript has only a
heading of (`gates/author_questions.py`), `next` puts them first, and the session start lists
them. An agent asks them with its question tool, and never fills one from a guess or from the
authors' other papers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from manuscript_guard.shipped import shipped_yaml

AUTHORS, CORRESPONDING, CONTRIBUTIONS = "authors", "corresponding", "contributions"
FUNDING, INTERESTS, ETHICS, DATA = "funding", "interests", "ethics", "data"
#: The questions `authors.yaml` alone answers; an ethics approval it marks as to come is one too.
RECORDED = (AUTHORS, CORRESPONDING, CONTRIBUTIONS, FUNDING, INTERESTS)
#: Those the manuscript answers, by the kind of statement G4 calls each.
STATED = {ETHICS: "ethics", DATA: "data"}

#: What G4 calls a question open in authors.yaml, and a statement the manuscript lacks.
OPEN_CODE, MISSING_CODE = "author-question-open", "declaration-missing"

_DONE = r"(?:confirmed|checked|completed|written|filled|added|decided|determined|announced)"
_DO = r"(?:confirm|check|complete|write|fill(?: in)?|add|decide|determine|provide|supply)"
_WHOM = r"(?: (?:with|by|from) (?:the )?(?:co-?)?authors?)?"
#: A text that is only a mark of a gap, strictly: the words that open no answer, with whatever is
#: said after them ("To be confirmed by the CPP", "Placeholder: affiliation", "TBD by the
#: authors", "To do: ask"), and the others as the whole of it ("pending", "to be provided by the
#: authors"). What says more first, or says it otherwise, is an answer: guesses at the rest took
#: real answers for marks, one after another (rounds 1 to 4 of #902).
_ONLY = re.compile(
    rf"[\W_]*(?:(?:to be {_DONE}|place ?holder|tbc|tbd|tba|fixme|xxx+)(?![^\W_]).*"
    rf"|(?:to {_DO}|to be (?:given|provided|supplied)){_WHOM}[\W_]*|(?:to ?do|pending)[\W_]*"
    r"|to ?do[ \t]*:.*)",
    re.IGNORECASE | re.DOTALL,
)
#: A mark in capitals inside a field, which is short: "CPP: TBD", "Fees from Acme (TO CONFIRM)",
#: "IRB 2026-XXX". Not in a paragraph, where it may be of something else.
_MARKED = re.compile(
    r"\b(?:PLACE ?HOLDER|TBC|TBD|TBA|TODO|FIXME|XXX+|TO CONFIRM|TO COMPLETE|"
    r"TO BE (?:CONFIRMED|COMPLETED))(?![^\W_])"
)
#: What says nothing: no letter and no digit, or a comment, a bracket or a slot alone. A link in
#: angle brackets says where.
_NOTHING = re.compile(
    r"\s*(?:[\W_]*|<!--.*-->|<(?!https?:|ftps?:|mailto:|doi:)[^<>]*>|\[[^\[\]]*\])\s*",
    re.DOTALL | re.IGNORECASE)  # fmt: skip
#: What parts two paragraphs.
_BLANK = re.compile(r"\n[ \t]*\n")
#: A name the marks read as one, which people have.
_NAMES = frozenset({"Todo", "Tba", "Pending"})
#: The local part of an address that marks a gap, in capitals as a mark is written.
_NO_ADDRESS = re.compile(r"(?:TBC|TBD|TBA|TODO|XXX+|PLACEHOLDER)@|you@institution\.example")
#: The affiliation `init` writes for the author to replace.
_SCAFFOLDED = "Department, Institution, City, Country"


@dataclass(frozen=True)
class Question:
    id: str
    name: str
    ask: str
    why: str
    answered_in: str


@dataclass(frozen=True)
class Open:
    """A question still open, and whom it is open for: the authors whose field is not filled,
    none where it is the paper's."""

    question: Question
    of: tuple[str, ...] = ()


@lru_cache(maxsize=1)
def table() -> dict[str, Question]:
    """The questions, by id, in the order they are asked."""
    source = resources.files("manuscript_guard").joinpath("data", "author_questions.yaml")
    held = shipped_yaml(source)["questions"]
    return {one["id"]: Question(**{key: " ".join(str(value).split())
                                   for key, value in one.items()}) for one in held}  # fmt: skip


def only_a_mark(text: str) -> bool:
    """Whether a text says only that its answer is to come, or nothing, each paragraph of it:
    what stands under a heading or after a label is read so (`gates.statements.unanswered`)."""
    return _NOTHING.fullmatch(text) is not None or all(
        _NOTHING.fullmatch(one) or _ONLY.fullmatch(one) for one in _BLANK.split(text))


def filled(value: object) -> bool:
    """Whether a field holds an answer: text that is no placeholder, or a list of such."""
    if isinstance(value, str):
        return not (_ONLY.fullmatch(value) or only_a_mark(value) or _MARKED.search(value))
    if isinstance(value, list):
        return bool(value) and all(filled(one) for one in value)
    return False


def _name_given(value: object) -> bool:
    return filled(value) or isinstance(value, str) and value.strip() in _NAMES


def _address_given(value: object) -> bool:
    return (isinstance(value, str) and "@" in value and _NOTHING.fullmatch(value) is None
            and _NO_ADDRESS.search(value) is None)  # fmt: skip


def _people(authors: object) -> list[dict]:
    listed = authors.get("authors") if isinstance(authors, dict) else None
    return [one for one in listed if isinstance(one, dict)] if isinstance(listed, list) else []


def _named(person: dict) -> str:
    return " ".join(str(person.get(key) or "").strip() for key in ("given", "family")).strip()


def _affiliations(authors: object) -> list[str]:
    listed = authors.get("affiliations") if isinstance(authors, dict) else None
    texts = [str(one.get("text") or "") for one in listed if isinstance(one, dict)] \
        if isinstance(listed, list) else []  # fmt: skip
    return texts


def _authors_known(authors: object, people: list[dict]) -> bool:
    """Whether the byline is there: every author named and affiliated, with affiliations that
    are the authors' and not the one `init` writes."""
    texts = _affiliations(authors)
    return bool(people) and all(
        _name_given(person.get("family")) and _name_given(person.get("given"))
        and person.get("affiliations") for person in people
    ) and bool(texts) and all(filled(text) and text != _SCAFFOLDED for text in texts)


def _lacking(people: Iterable[dict], field: str) -> tuple[str, ...]:
    return tuple(_named(person) for person in people if not filled(person.get(field)))


def _approval(authors: object) -> object:
    roles = authors.get("roles") if isinstance(authors, dict) else None
    lead = roles.get("ethics_lead") if isinstance(roles, dict) else None
    return lead.get("approval") if isinstance(lead, dict) else None


def ethics_recorded(authors: object) -> bool:
    """Whether `roles: ethics_lead` gives the approval's reference."""
    return filled(_approval(authors))


def open_in_record(authors: object) -> list[Open]:
    """The questions `authors.yaml` leaves open, `authors` being what it holds. Those asked of
    each author wait for the byline."""
    asked, people = table(), _people(authors)
    if not _authors_known(authors, people):
        return [Open(asked[AUTHORS])]
    found = []
    if not any(person.get("corresponding") is True and _address_given(person.get("email"))
               for person in people):  # fmt: skip
        found.append(Open(asked[CORRESPONDING]))
    for id_, field in ((CONTRIBUTIONS, "credit"), (FUNDING, "funding"),
                       (INTERESTS, "competing_interests")):  # fmt: skip
        of = _lacking(people, field)
        if of:
            found.append(Open(asked[id_], of))
    if _approval(authors) is not None and not ethics_recorded(authors):
        found.append(Open(asked[ETHICS]))  # a reference marked to come, whatever the text says
    return found


def open_in(findings: Iterable, authors: object) -> list[tuple[Question, object]]:
    """The questions still open by what the gates found, each with its finding, in the order they
    are asked: those authors.yaml leaves open, and the ethics and data statements the manuscript
    lacks. An ethics approval on record is an answer, and only the statement is to be written."""
    stated = {kind: id_ for id_, kind in STATED.items()}
    by_id: dict[str, object] = {}
    for finding in findings:
        if finding.code == OPEN_CODE:
            by_id[finding.subject or ""] = finding
        elif (finding.code == MISSING_CODE and finding.subject in stated
              and not (finding.subject == ETHICS and ethics_recorded(authors))):
            by_id[stated[finding.subject]] = finding
    return [(question, by_id[id_]) for id_, question in table().items() if id_ in by_id]


__all__ = ["DATA", "ETHICS", "MISSING_CODE", "OPEN_CODE", "RECORDED", "STATED", "Open", "Question",
           "ethics_recorded", "filled", "open_in", "open_in_record", "table"]  # fmt: skip
