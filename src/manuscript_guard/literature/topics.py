"""The topics a paper means to cover, and the words each is known by.

`literature/topics.yaml` is kept by the authors and their agent: each topic with the words that
name it in each language searched, where it came from, and how it ended. `gates/topics.py` holds
it to the paper and to the reviewers' findings (DESIGN.md, "A topic the paper means to cover
ends in it, or in a recorded decision"). Here are the list's reading, and the one reading of a
topic's words that the gate makes of a section and of a query.

**A word is found leniently**, since a word not found is a false alarm and the author wrote the
words down: in any case, with or without its accents, its hyphens read as spaces, across a line
break, through emphasis, and with any ending, so that "antibiotic" finds "antibiotics" and
"nephro" finds "nephrotoxic". It is found only at the start of a word, and a word of four
letters or fewer only whole, an "s" aside: "ICE" is not in "service", nor "ART" in "article". In
a script written without spaces between words it is found anywhere.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.literature.sources import UNSPACED, normalise
from manuscript_guard.said import say

TOPICS_FILE = "topics.yaml"
COVERED, NOTHING_FOUND, LEFT_OUT = "covered", "nothing_found", "left_out"
ENDINGS = (COVERED, NOTHING_FOUND, LEFT_OUT)

#: A word this short is found whole, an "s" aside: longer, what follows it is an ending.
SHORT = 4
#: The fewest letters before a truncation's mark that name a topic's word, "lith*".
_STEM = 3
#: What a query cuts a word short with: PubMed, Embase and Scopus `*`, Ovid `$`.
_CUT = re.compile(r"[*$]")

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
    is said of the topic cannot then be told."""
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


def _topic(raw: dict[str, Any]) -> Topic:
    ending = next((one for one in ENDINGS if one in raw), None)
    return Topic(
        id=raw["id"], name=" ".join(raw["name"].split()),
        terms={language: tuple(words) for language, words in raw["terms"].items()},
        origins=tuple(raw["from"]), ending=ending, said=dict(raw[ending]) if ending else {},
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


@lru_cache(maxsize=4096)
def _pattern(word: str) -> re.Pattern[str]:
    """What finds `word` in a folded text: at the start of a word, with any ending; whole, an
    "s" aside, where it is short; anywhere where it opens in a script without spaces."""
    said = folded(word)
    pattern = re.escape(said)
    if not said:
        return re.compile(r"(?!)")  # a word of marks alone names nothing
    if not _OF_UNSPACED.match(said[0]):
        pattern = rf"(?<!{_LETTER}){pattern}"
    if len(said) <= SHORT and not _OF_UNSPACED.search(said):
        pattern += rf"s?(?!{_LETTER})"
    return re.compile(pattern)


def names(text: str, words: tuple[str, ...]) -> bool:
    """Whether a text, folded already, holds one of a topic's `words`."""
    return any(_pattern(word).search(text) for word in words)


def query_names(query: str, words: tuple[str, ...]) -> bool:
    """Whether a search's query names the topic: it holds one of its `words`, or cuts one short,
    "lith*" for lithium and "proton pump inhib*" for proton pump inhibitors."""
    pieces = _CUT.split(query)
    if names(folded(" ".join(pieces)), words):
        return True
    asked = [folded(piece) for piece in pieces[:-1]]
    return any(_cut_short(stem, folded(word)) for stem in asked for word in words)


def _cut_short(stem: str, word: str) -> bool:
    """Whether the text before a truncation's mark ends in the opening of `word`."""
    for size in range(min(len(word), len(stem)), _STEM - 1, -1):
        if stem.endswith(word[:size]):
            before = stem[: len(stem) - size]
            return not (before and re.search(rf"{_LETTER}$", before))
    return False


__all__ = [
    "COVERED", "ENDINGS", "LEFT_OUT", "NOTHING", "NOTHING_FOUND", "NO_REASON", "SHORT",
    "TOPICS_FILE", "Kept", "Topic", "folded", "names", "query_names", "read_topics",
    "says_nothing", "topics_path",
]  # fmt: skip
