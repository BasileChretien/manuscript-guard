"""An article whose entry ends with its volume, its year in brackets and its pages, "Nat. Med. 22
(2016) 1277-1284.", as Elsevier's numbered style prints it (Basile, 2026-12-02): "D. Stanley,
L.J. Mason, et al., Translocation and dissemination of commensal bacteria, Nat. Med. 22 (2016)
1277-1284." A DOI may follow the pages, after a comma, as a link or not.

The people are read to the last by a closed grammar, given names' initials first, and a comma
alone ends them. The journal is the words after the title's last comma, or after a "?" that ends
the title: each opens with a capital, but a few that join them. So the title ends there, and where
the words before that comma are such words too, "in a wild-caught frog, Chad, Emerg. Infect.
Dis." or "..., Plant, Cell & Environment", the title may end before them: both are given.

None is read where what follows the people may be a group or a name in full: a title whose first
part, up to a comma before its colon, has no word in small letters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_guard.auditing.closing_year import (
    _A_JOURNAL,
    _BODY,
    _CAPITAL,
    _GIVEN_FIRST,
    _INITIALS,
    _NAME,
    _OF_A_TITLE,
    _PAGE,
    _PARTICLES,
    _YEAR,
)
from manuscript_guard.auditing.volume_colon import _DOI, _IN, _IN_A_NAME, _NO_JOURNAL, _NOT_IN_ONE

#: The people, as Science's style gives them (`closing_year._STYLES`): the first author's family
#: name is one word, and a title that opens with a capital or a digit follows the last comma.
_PEOPLE = re.compile(
    rf"{_INITIALS}\s?(?P<family>{_PARTICLES}{_NAME})(?:,\s+{_GIVEN_FIRST})*"
    rf"(?:,?\s+(?:&|and)\s+{_GIVEN_FIRST})?(?:,?\s+et\s+al\.)?,\s+"
    rf"(?={_CAPITAL}(?![\w-]{{0,3}}\.)|\d)"
)
#: A DOI after the pages, as a link or not, which a line's end may have cut.
_LINK = rf"(?:(?i:https?://\s?(?:dx\.)?doi\.\s?org/)\s?)?{_DOI}"
#: The end, and the journal's last word before it: a volume, its issue where it is given, the
#: year in brackets, the pages or the article's number, and a DOI where one follows.
_END = re.compile(
    rf"(?<![\w'\u2019-])(?P<word>[^\W\d_][^\W_]*(?:['\u2019-][^\W_]+)*)\.?\)?(?P<at>\s+)"
    rf"(?P<volume>\d{{1,4}})(?:\s?\([\w./\u2013-]{{1,12}}\))?\s?\((?P<year>{_YEAR})\)\s?"
    rf"(?P<pages>{_PAGE}(?:\s?[-\u2010-\u2013]\s?{_PAGE})?)"
    rf"(?P<link>[,.]\s*{_LINK})?\.?\s*$"
)
#: A word of a journal's name: one that opens with a capital, "Med." or "PLoS", or with one
#: small letter before one, "eLife", or "npj"; and the words that join them.
_WORD = (rf"(?:{_CAPITAL}[^\W\d_]*(?:['\u2019-][^\W\d_]+)*\.?|[a-z]{_CAPITAL}[^\W\d_]+|npj)")
_JOINS = r"(?:(?:of|the|and|&|in|for|de|la|des|du|der|und|f\u00fcr|et|y|e|di|del)\s)*"
#: A journal's name: such words, and a place or a series in brackets after them, "Medicine
#: (Baltim.)".
_JOURNAL = re.compile(rf"{_WORD}(?:\s{_JOINS}{_WORD})*(?:\s\({_WORD}(?:\s{_WORD})*\))?")
#: An abbreviation's stop, in what stands before a title's last comma, and a question's end.
_ABBREVIATED = re.compile(r"[.]")
_ASKED = "? "


@dataclass(frozen=True)
class Read:
    """The first author's family name, where the title starts, where it may end, the likeliest
    first, and the year."""

    family: str
    start: int
    ends: tuple[int, ...]
    year: int


def read(text: str) -> Read | None:
    """The entry `text` read in this style, or None."""
    end, people = _END.search(text), _PEOPLE.match(text)
    if end is None or people is None or _BODY.match(text) or _NO_JOURNAL.fullmatch(end["word"]):
        return None
    start = people.end()
    body = text[start:end.start("at")]
    if start >= end.start("word") or _IN_A_NAME.search(body):
        return None
    ends = _title_ends(body)
    if not ends or not _a_title(body[:ends[0]]):
        return None
    return Read(people["family"], start, tuple(start + at for at in ends), int(end["year"]))


def _title_ends(body: str) -> tuple[int, ...]:
    """Where the title of `body`, a title and a journal, may end: at its last comma, before a
    journal's name, and at the comma before that where what stands between them is such a name
    too, with no stop of an abbreviation, which a journal with a comma in its name has, "Biochim.
    Biophys. Acta, Mol. Cell Res."; or else at a "?" before a journal's name. None where neither
    gives a journal."""
    title, comma, journal = body.rpartition(", ")
    if comma and _a_journal(journal):
        before, comma, last = title.rpartition(", ")
        if not comma or _JOURNAL.fullmatch(last.strip()) is None:
            return (len(title),)
        return () if _ABBREVIATED.search(last) else (len(title), len(before))
    title, mark, journal = body.rpartition(_ASKED)
    return (len(title) + 1,) if mark and _a_journal(journal) else ()


def _a_journal(journal: str) -> bool:
    """Whether `journal` is a journal's name by its words, and neither a book of parts by many,
    a meeting nor a thesis (`volume_colon._NOT_IN_ONE`), nor "In" a book's."""
    journal = journal.strip()
    return (_JOURNAL.fullmatch(journal) is not None and _NOT_IN_ONE.search(journal) is None
            and _IN.match(journal) is None)  # fmt: skip


def names_a_journal(words: str) -> bool:
    """Whether `words` are a journal's by their shape alone (`_JOURNAL`), as the first word of a
    name with a comma is, "Plant" of "Plant, Cell & Environment"."""
    return _JOURNAL.fullmatch(words.strip()) is not None


def _a_title(title: str) -> bool:
    """Whether `title`, what stands after the people, is a title: it has a word in small letters
    (`closing_year._OF_A_TITLE`), opens with no journal's word, and its first part, up to a comma
    before its colon, has such a word too, as a group's name and a person's in full have none,
    "Example Study Group, Peer review in ..."."""
    if _A_JOURNAL.match(title) or _OF_A_TITLE.search(title) is None:
        return False
    first, comma, _rest = title.partition(":")[0].partition(",")
    return not comma or _OF_A_TITLE.search(first) is not None


def without_link(text: str) -> str:
    """`text` without the DOI that follows its pages, where it ends as this style does."""
    end = _END.search(text)
    return text[:end.end("pages")] if end is not None and end["link"] else text


__all__ = ["Read", "names_a_journal", "read", "without_link"]
