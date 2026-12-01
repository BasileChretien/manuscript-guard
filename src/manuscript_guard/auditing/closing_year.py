"""An article whose entry ends with its volume, its pages and its year in brackets, "Proc. Natl
Acad. Sci. USA 104, 3089-3094 (2007).", read by a closed grammar of the people it opens with
(Basile, 2026-11-30). None is taken for one unless all its authors are read: a law, a body's
report and an entry with no author open with no such list.

Three styles give that end:

* Nature's, "Evans, E. & Ritchie, K. Dynamic strength of ...", "Marshall, B. T. et al. Direct ...";
* the Lecture Notes', "Ali, A., Rui, Y.: Review on ...";
* Science's, "J. Kelly, K. Adeli, Peer review in ...".

And an entry of any kind whose last author follows a stop, "Evans, E. & Ritchie, K." or
"Marshall, B. T. et al.", has that author read with the others (`continued`): its first stop
ends no list of names, and no title opens so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_YEAR = r"(?:1[5-9]\d{2}|20\d{2})"
#: A letter a name or an initial opens with: any but the small ones of Latin-1.
_CAPITAL = r"[^\W\d_a-z\u00df-\u00f6\u00f8-\u00ff]"
#: A person's initials, "E." or "B. T." or "J.-P." or "T.D.".
_INITIALS = rf"{_CAPITAL}\.(?:[\s-]?{_CAPITAL}\.){{0,4}}"
#: A word of a family name, and a family name: particles, "van der", then one to three words,
#: "Ben David", "Salama-Alber", "d\u2019Angelo".
_NAME = rf"(?:[dl]['\u2019])?{_CAPITAL}(?:[^\W\d_]|['\u2019-](?=[^\W\d_]))*"
_PARTICLES = (r"(?:(?:van|von|der|den|de|da|di|du|dos|del|della|la|le|ter|ten|el|al|bin|af|av|zu)"
              r"\s+){0,3}")  # fmt: skip
_FAMILY = rf"{_PARTICLES}{_NAME}(?:\s+{_NAME}){{0,2}}"
_FAMILY_FIRST = rf"{_FAMILY},\s?{_INITIALS}"
_GIVEN_FIRST = rf"{_INITIALS}\s?{_FAMILY}"
#: What no title opens with right after an initial: "coli growth" follows what was taken for one,
#: "E. coli", and "L., Jr." or "S. aureus" is not told from one.
_NO_TITLE = rf"(?:[a-z]{{2,}}\s|{_CAPITAL}\.)"
_STYLES: tuple[re.Pattern[str], ...] = (
    # The Lecture Notes': a colon after the last author.
    re.compile(rf"(?P<family>{_FAMILY}),\s?{_INITIALS}(?:,\s+{_FAMILY_FIRST})*"
               r"(?:,?\s+et\s+al\.)?:\s+"),
    # Nature's.
    re.compile(rf"(?P<family>{_FAMILY}),\s?{_INITIALS}(?:,\s+{_FAMILY_FIRST})*"
               rf"(?:,?\s+et\s+al\.\s+(?=[^\W_])|(?:,?\s+(?:&|and)\s+{_FAMILY_FIRST})?\s+"
               rf"(?=[^\W_])(?!(?:and|et)\s|{_NO_TITLE}))"),
    # Science's: a comma after the last author, then a title that opens with a capital. The first
    # author's family name is one word: "J. Robert Smith" is read by no form.
    re.compile(rf"{_INITIALS}\s?(?P<family>{_PARTICLES}{_NAME})(?:,\s+{_GIVEN_FIRST})*"
               rf"(?:,?\s+(?:&|and)\s+{_GIVEN_FIRST})?(?:,?\s+et\s+al\.)?,\s+"
               rf"(?={_CAPITAL}(?![\w-]{{0,3}}\.)|\d)"),
)  # fmt: skip
#: The rest of a list of names, where a title was to stand: "Example Group, and L. Roe."
_MORE_NAMES = re.compile(rf"[^.?!]*(?:,|\band|&)\s+{_GIVEN_FIRST}\.\s")
#: A body's initials, which no person's are: "U.S. Congress".
_BODY = re.compile(r"(?:U\.\s?S|U\.\s?K|E\.\s?U|U\.\s?N)\.")
_PAGE = r"[A-Za-z]{0,4}\d{1,9}(?:\.?[A-Za-z]\d{0,3})?"
#: The end, and the word before it: a volume, its issue where it is given, its pages or its
#: article's number, and its year in brackets, which a stop may come before.
_END = re.compile(
    rf"(?P<word>[^\W\d_][^\W\d_'\u2019-]*)[.)]?\s+(?P<volume>\d{{1,4}})"
    rf"\s?(?:\([\w./\u2013-]{{1,12}}\))?,\s(?P<page>{_PAGE})"
    rf"(?P<last>\s?[-\u2010-\u2013]\s?{_PAGE})?\.?\s\((?P<year>{_YEAR})\)\.?\s*$"
)
#: A word that a number after it is no volume of: a part of a book or a report, or a month.
_NO_JOURNAL = re.compile(
    r"(?:chapters?|chap|parts?|sections?|volumes?|vols?|tables?|figures?|fig|pages?|pp?|nos?|"
    r"edition|edn|session|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class End:
    """The first author's family name, where the title starts, after the authors, where the
    journal ends, before the volume, and the year."""

    family: str
    title: int
    journal: int
    year: int


def read(text: str) -> End | None:
    """The end of `text`, where it gives one of the three styles, or None."""
    end = _END.search(text)
    if end is None or _NO_JOURNAL.fullmatch(end["word"]) or _a_date(end) or _BODY.match(text):
        return None
    for style in _STYLES:
        authors = style.match(text)
        if authors is not None and authors.end() < end.start("word"):
            return End(authors["family"], authors.end(), end.start("volume"), int(end["year"]))
    return None


def more_names(after: str) -> bool:
    """Whether `after`, what stands after the authors read, opens with the rest of their list,
    "Example Group, and L. Roe." """
    return _MORE_NAMES.match(after) is not None


def _a_date(end: re.Match[str]) -> bool:
    """Whether the numbers of `end` are years: "1914, 1918 (1920)" or "12, 2019 (2019)"."""
    return (
        not end["last"]
        and re.fullmatch(_YEAR, end["page"]) is not None
        and (end["page"] == end["year"] or re.fullmatch(_YEAR, end["volume"]) is not None)
    )


_CONTINUED = re.compile(
    rf"\s*(?:(?:&|and)\s+{_FAMILY_FIRST}(?:,?\s+et\s+al\.|(?!\s+{_NO_TITLE}))|et\s+al\.)"
    r"(?=[\s,]|$)"
    # The year of an author-year entry, or an article's to come.
    rf"(?:\s*\((?:(?P<year>{_YEAR})[a-z]?(?:,[^)]{{0,30}})?|in press)\)[.,]?(?=\s))?"
)


def continued(text: str, end: int) -> tuple[int, int | None]:
    """Where the authors that end at `end`, a stop, end with the last of them after it, "& Ritchie,
    K." or "et al.", and the year in brackets after them, "(2011)"; `end` itself, and no year, where
    what follows is neither."""
    found = _CONTINUED.match(text, end)
    if found is None:
        return end, None
    return found.end(), int(found["year"]) if found["year"] else None


__all__ = ["End", "continued", "more_names", "read"]
