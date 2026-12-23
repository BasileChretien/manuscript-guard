"""The topics a paper means to cover, and the words each is known by.

`literature/topics.yaml` is kept by the authors and their agent: each topic with the words that
name it in each language searched, where it came from, and how it ended. `gates/topics.py` holds
it to the paper and to the reviewers' findings (DESIGN.md, "A topic the paper means to cover
ends in it, or in a recorded decision"). Here are the list's reading, and the one reading of a
topic's words that the gate makes of a section and of a query.

**A word is found leniently**, since a word not found is a false alarm and the author wrote the
words down: in any case, with or without its accents, its hyphens read as spaces, across a line
break, through emphasis, and each word of it in either number and with any ending, so that
"antibiotic" finds "antibiotics", "nephro" finds "nephrotoxic", and "herbal remedy" finds "herbal
remedies". It is found only at the start of a word, one of four letters or fewer only whole,
its plural aside, and a letter only whole: "ICE" is not in "service", nor "ART" in "article", nor
"ACE inhibitor" in "acetylcholinesterase inhibitor", nor "hepatitis A" in "hepatitis as". In a
script written without spaces between words it is found anywhere.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.literature.sources import UNSPACED, normalise
from manuscript_guard.said import say
from manuscript_guard.text.plurals import other_number

TOPICS_FILE = "topics.yaml"
COVERED, NOTHING_FOUND, LEFT_OUT = "covered", "nothing_found", "left_out"
ENDINGS = (COVERED, NOTHING_FOUND, LEFT_OUT)

#: A word this short is found whole, its plural aside: longer, what follows it is an ending.
SHORT = 4
#: A last word of a longer term this short is whole too: "hepatitis A" is not in "hepatitis and
#: fever", nor "vitamin D" in "vitamin deficiency".
_LETTER_OR_NUMERAL = 2
#: The fewest letters before a truncation's mark that name a topic's word, "lith*".
_STEM = 3
#: What a query cuts a word short with: PubMed, Embase and Scopus `*`, Ovid `$`.
_CUT = re.compile(r"[*$]")
#: What a query's operands stand between: a text in quotation marks is within one; a parenthesis;
#: an operator that asks for two near each other, as Ovid, Embase, Cochrane, EBSCO, Scopus, Web of
#: Science and ProQuest write it; and a word or the end of a line that joins them any other way.
_JOINT = re.compile(
    r"""(?P<said>"[^"\n]*"|(?<![\w'])'[^'\n]*'(?!\w))|(?P<opens>\()|(?P<closes>\))|"""
    r"(?P<near>(?<![\w-])(?:adj\d*|(?:near|next)(?:/\d+)?|(?:pre|[nwp])/\d+|[nw]\d+)(?![\w-]))|"
    r"(?P<apart>\b(?:and|or|not)\b)|(?P<line>\n)",
    re.IGNORECASE,
)
#: Where a database looks for a word: "[tiab]", ".ti,ab.", ":ti,ab".
_FIELD = re.compile(r"\[[^\]\n]*\]|[.:][a-z]{2}(?:,[a-z]{2})*\b\.?", re.IGNORECASE)
#: A group that is the whole of an alternative, "(renal or nephr*)", and how deep one is read.
_GROUP = re.compile(r"(^|\(|\bor\b)\s*\(([^()]*)\)\s*(?=$|\)|\bor\b)", re.IGNORECASE)
_DEEP = 9
_QUOTES = "\"'.,;:\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"

#: The letters of the scripts written without spaces, for a class of a pattern.
_UNSPACED = "".join(f"{chr(low)}-{chr(high)}" for _size, blocks in UNSPACED
                    for low, high in blocks)  # fmt: skip
#: A letter or a digit of a script that puts spaces between its words.
_LETTER = rf"[^\W_{_UNSPACED}]"
_OF_UNSPACED = re.compile(rf"[{_UNSPACED}]")

#: Marks that change nothing of what a word says: Markdown's, and a hidden hyphen.
_MARKS = re.compile("[`_~^\\\\\N{SOFT HYPHEN}\N{ZERO WIDTH SPACE}\N{ZERO WIDTH NON-JOINER}]")
#: What stands between two words: the asterisk of emphasis too, and of an interaction.
_BETWEEN = re.compile(r"[\s/*-]+")
_ACCENTED = re.compile(r"[^\x00-\x7f]")
_SPELT_OUT = str.maketrans({"œ": "oe", "æ": "ae", "ø": "o", "ł": "l"})

#: What says nothing, folded to its words: given for a missing topic, it names none, and given
#: as the reason a topic is left out, it is none.
NOTHING = frozenset({
    "", "no", "none", "nothing", "null", "false", "n a", "na", "not applicable",
})  # fmt: skip
NO_REASON = NOTHING | frozenset({
    "noted", "noted not edited", "not edited", "no change", "noted no change", "no edit",
    "not changed", "ok", "done", "tbd", "todo", "to do", "see below", "see above", "left out",
    "not covered", "not included",
})  # fmt: skip


@dataclass(frozen=True)
class Topic:
    """One topic as the list has it. `ending` is which of `ENDINGS` it has, or None while it is
    open, and `said` what the list says under it."""

    id: str
    name: str
    terms: dict[str, tuple[str, ...]]
    origins: tuple[dict[str, str], ...]
    ending: str | None
    said: dict[str, Any]
    #: The searches meant to find it without naming it, by their ids in the search log.
    searches: tuple[str, ...] = ()

    @property
    def words(self) -> tuple[str, ...]:
        """Every word that names the topic, of every language, each once."""
        return tuple(dict.fromkeys(word for words in self.terms.values() for word in words))

    @property
    def where(self) -> tuple[str, ...]:
        """The sections a covered topic is said to be covered in."""
        given = self.said.get("where") or ()
        return (given,) if isinstance(given, str) else tuple(given)


@dataclass(frozen=True)
class Kept:
    """The list as it is kept: the languages searched, and the topics in the file's order."""

    languages: tuple[str, ...]
    topics: tuple[Topic, ...]


def topics_path(project: Project) -> Path:
    return project.path("literature") / TOPICS_FILE


def read_topics(project: Project) -> tuple[Kept | None, Report]:
    """The list, held to its schema, and what stopped it being read. No file is no list and no
    finding. Two topics of one id, or a topic that ends in two ways, is a list out of shape: what
    is said of the topic cannot then be told. A topic that names a search the paper does not list
    is said too, and the list is read all the same: one id mistyped hides nothing else."""
    path = topics_path(project)
    try:
        document = read_structured(path)
    except ContractError as exc:
        return None, Report((Finding(
            gate="G0", code="schema-violation", path=path,
            message=say("the list of topics cannot be read: {why}", why=str(exc)),
            hint="see the topics schema",
        ),))  # fmt: skip
    if document is None:
        return None, Report()
    report = validate(document, "topics", path)
    if not report.ok or not isinstance(document, dict):
        return None, report
    wrong = _said_twice(document["topics"], path)
    if wrong:
        return None, Report(tuple(wrong))
    report = report.with_findings(*_no_such_search(project, document["topics"], path))
    return Kept(tuple(document.get("languages") or ()),
                tuple(map(_topic, document["topics"]))), report  # fmt: skip


def _said_twice(given: list[dict[str, Any]], path: Path) -> list[Finding]:
    """The ids two topics have, and the topics with two endings."""
    ids = [topic["id"] for topic in given]
    twice = [
        Finding(
            gate="G0", code="schema-violation", path=path,
            message=say("topics: the id {id} is given to more than one topic", id=one),
            hint="give each topic an id of its own, or write what is new under the one there is",
        )
        for one in sorted({one for one in ids if ids.count(one) > 1})
    ]  # fmt: skip
    for topic in given:
        ends = [ending for ending in ENDINGS if ending in topic]
        if len(ends) > 1:
            twice.append(Finding(
                gate="G0", code="schema-violation", path=path,
                message=say("topics: {id} ends in more than one way: {endings}", id=topic["id"],
                            endings=ends),
                hint="keep the one that holds now; a topic covered in part is two topics",
            ))  # fmt: skip
    return twice


def _no_such_search(project: Project, given: list[dict[str, Any]], path: Path) -> list[Finding]:
    """The ids of searches the topics name that `literature/searches.yaml` does not have. Where
    that file is out of shape, which it has cannot be told, and its own findings say so."""
    from manuscript_guard.literature.searches import SEARCHES_FILE, read_searches

    named = {one: topic["id"] for topic in reversed(given) for one in reversed(_search_ids(topic))}
    if not named:
        return []
    searches, report = read_searches(project)
    if not report.ok:
        return []
    known = {one.id for one in searches or ()}
    return [
        Finding(
            gate="G0", code="schema-violation", path=path,
            message=say("topics: {id} names the search {search}, which literature/{list} does not "
                        "have", id=topic, search=one, list=SEARCHES_FILE),
            hint="write the search there, or give the topic the id of one that is there",
        )
        for one, topic in named.items() if one not in known
    ]  # fmt: skip


def _search_ids(raw: dict[str, Any]) -> list[str]:
    """Every search a topic names by its id: one meant to find it, or one that found nothing."""
    nothing = (raw.get(NOTHING_FOUND) or {}).get("searches") or ()
    return [*(raw.get("searches") or ()), *(one for one in nothing if isinstance(one, str))]


def _topic(raw: dict[str, Any]) -> Topic:
    ending = next((one for one in ENDINGS if one in raw), None)
    return Topic(
        id=raw["id"], name=" ".join(raw["name"].split()),
        terms={language: tuple(words) for language, words in raw["terms"].items()},
        origins=tuple(raw["from"]), ending=ending, said=dict(raw[ending]) if ending else {},
        searches=tuple(raw.get("searches") or ()),
    )  # fmt: skip


def says_nothing(text: object, words: frozenset[str] = NOTHING) -> bool:
    """Whether a text given where a topic or a reason belongs is neither: nothing, or one of the
    `words` that stand for nothing, "None.", "n/a", "Noted; not edited"."""
    if not isinstance(text, str):
        return True
    return " ".join(re.findall(r"[^\W_]+", text.casefold())) in words


# ------------------------------------------------------------------ a topic's words in a text


def folded(text: str) -> str:
    """`text` as a topic's words are looked for in it: its typography and case folded, accents
    off the letters that keep their sound without them (not a Japanese voicing mark), Markdown's
    marks gone, and each run of white space, hyphens, slashes and asterisks one space."""
    text = normalise(_MARKS.sub("", unicodedata.normalize("NFC", text))).casefold()
    text = _ACCENTED.sub(lambda found: _bare(found[0]), text.translate(_SPELT_OUT))
    return _BETWEEN.sub(" ", text).strip()


@lru_cache(maxsize=4096)
def _bare(letter: str) -> str:
    """A letter of Latin, Greek or Cyrillic without its accent; any other as it is."""
    plain = unicodedata.normalize("NFD", letter)
    if ord(plain[0]) < 0x0530:
        return "".join(one for one in plain if not unicodedata.combining(one))
    return letter


#: An abbreviation written in the plural, "PPIs": the capitals are the word. "AIDS" is not one.
_ABBREVIATIONS = re.compile(r"\b([A-Z][A-Z0-9]+)s\b")


def _words(term: str) -> list[str]:
    """A topic's term, folded, as its words: none for a term of marks alone."""
    return folded(_ABBREVIATIONS.sub(r"\1", term)).split()


def _either_number(word: str, grows: bool) -> str:
    """A pattern for `word` in either number: where it `grows`, with any ending too, and else
    with an "s". A word in a script without spaces is as it stands, and a letter alone whole."""
    said = re.escape(word)
    if _OF_UNSPACED.search(word):
        return said
    if len(word) == 1:
        # A letter: "hepatitis A" is not in "hepatitis as", nor "factor V" in "factor vs".
        return rf"{said}(?!{_LETTER})"
    others = "|".join(map(re.escape, other_number(word)))
    given = rf"{said}{_LETTER}*" if grows else rf"{said}s?(?!{_LETTER})"
    return rf"(?:{given}|(?:{others})(?!{_LETTER}))" if others else given


def _phrase(words: list[str], *, whole: bool) -> str:
    """A pattern for the words one beside the other, the first at the start of a word. The last of
    a `whole` term of more letters than `SHORT` takes any ending, as the one word of such a term
    does, unless it is a letter or a numeral."""
    if not words:
        return ""
    long = whole and len(" ".join(words)) > SHORT
    parts = [_either_number(word, len(word) > SHORT or (
                 long and index == len(words) - 1 and len(word) > _LETTER_OR_NUMERAL))
             for index, word in enumerate(words)]  # fmt: skip
    starts = "" if _OF_UNSPACED.match(words[0]) else rf"(?<!{_LETTER})"
    return starts + " ".join(parts)


@lru_cache(maxsize=4096)
def _pattern(word: str) -> re.Pattern[str]:
    """What finds the term `word` in a folded text. A term of marks alone names nothing."""
    return re.compile(_phrase(_words(word), whole=True) or r"(?!)")


def names(text: str, words: tuple[str, ...]) -> bool:
    """Whether a text, folded already, holds one of a topic's `words`."""
    return any(_pattern(word).search(text) for word in words)


def query_names(query: str, words: tuple[str, ...]) -> bool:
    """Whether a search's query names the topic: it holds one of its `words`, or cuts one short,
    "lith*" for lithium and "proton pump inhib*" for proton pump inhibitors, or asks for the
    words of one near each other, "kidney adj2 injur*" for kidney injury."""
    if _holds(query, words):
        return True
    several = [parts for word in words if len(parts := _words(word)) > 1]
    return bool(several) and any(
        _shared_out(parts, operands) for operands in _near(query) for parts in several)


def _holds(query: str, words: tuple[str, ...]) -> bool:
    """Whether the query has one of the words as it stands, or the start of one cut short."""
    pieces = _CUT.split(query)
    if names(folded(" ".join(pieces)), words):
        return True
    asked = [folded(piece) for piece in pieces[:-1]]
    return any(_cut_short(stem, word) for stem in asked for word in words)


def _near(query: str) -> Iterator[list[str]]:
    """The operands a query asks for near each other, a list for each run of them: "kidney or
    renal" and "injur*" of "(kidney or renal) adj2 injur*". A line of a strategy ends a run,
    unless a parenthesis is open."""
    levels: list[tuple[list[str], int]] = [([], 0)]  # the operands read, and where the next starts
    for found in _JOINT.finditer(query):
        kind, (read, start) = found.lastgroup, levels[-1]
        if kind == "opens":
            levels.append(([], found.end()))
        elif kind == "near":
            levels[-1] = ([*read, query[start:found.start()]], found.end())
        elif kind == "apart" or kind == "line" and len(levels) == 1:
            yield [*read, query[start:found.start()]]
            levels[-1] = ([], found.end())
        elif kind == "closes" and len(levels) > 1:  # what it holds is part of an operand outside
            levels.pop()
            yield [*read, query[start:found.start()]]
    for read, start in levels:
        yield [*read, query[start:]]


def _alternatives(operand: str) -> list[list[str]]:
    """What an operand may be, each as its words: "acute kidney" and "nephr*" of "(acute kidney
    or nephr*)". What NOT takes out is none, nor is one with a group beside other words."""
    text = _FIELD.sub(" ", operand).strip()
    for _group in range(_DEEP):
        text = _GROUP.sub(r"\1 \2 ", text).strip()
    said = [re.split(r"(?i)\bnot\b", one)[0] for one in re.split(r"(?i)\bor\b", text)]
    return [[bare for word in re.split(r"[\s/-]+", one) if (bare := word.strip(_QUOTES))]
            for one in said if not set(one) & set("()")]  # fmt: skip


def _shared_out(words: list[str], operands: list[str]) -> bool:
    """Whether a term's words, in their order, are shared out among two operands or more, those
    in one standing side by side there, and beside the operator: "heart failure adj3 kidney
    disease" asks for no heart disease."""
    if len(operands) < 2:
        return False
    may_be = [_alternatives(one) for one in operands]

    def beside(at: int, run: list[str]) -> bool:
        ends = [one[:len(run)] for one in may_be[at] if at > 0]
        ends += [one[-len(run):] for one in may_be[at] if at + 1 < len(operands)]
        return any(len(one) == len(run) and all(
            _holds(said, (word,)) for said, word in zip(one, run, strict=True)) for one in ends)

    # By how many of the words are found, the operands the last of them can stand in.
    reached: list[set[int]] = [{-1}, *(set() for _ in words)]
    for start in range(len(words)):
        for end in range(start + 1, len(words) + 1):
            if reached[start] and end - start < len(words):
                reached[end] |= {at for at in range(len(operands))
                                 if reached[start] - {at} and beside(at, words[start:end])}
    return bool(reached[-1])


def _cut_short(stem: str, term: str) -> bool:
    """Whether the text before a truncation's mark ends in the opening of `term`, in either
    number: "remed" and "herbal remedi" for "herbal remedy". Of its first word, three letters at
    least; of a later one, any, since those before it stand whole."""
    words = _words(term)
    for at, word in enumerate(words):
        least = _STEM if at == 0 else 1
        before = re.compile(
            rf"{_phrase(words[:at], whole=False)} $" if at else rf"(?<!{_LETTER})$")  # fmt: skip
        for form in (word, *other_number(word)):
            for size in range(len(form), least - 1, -1):
                if stem.endswith(form[:size]) and before.search(stem[: len(stem) - size]):
                    return True
    return False


__all__ = [
    "COVERED", "ENDINGS", "LEFT_OUT", "NOTHING", "NOTHING_FOUND", "NO_REASON", "SHORT",
    "TOPICS_FILE", "Kept", "Topic", "folded", "names", "query_names", "read_topics",
    "says_nothing", "topics_path",
]  # fmt: skip
