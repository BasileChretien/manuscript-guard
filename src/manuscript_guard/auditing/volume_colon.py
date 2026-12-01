"""An article whose entry ends with its volume, a colon and its pages, "Am J Physiol 284:
F1006-1013.", its year given before them (Basile, 2026-12-01). Three shapes give that end:

* the year in brackets after the authors, "Wang S, Hirschberg R (2003) BMP7 antagonizes ...",
  or APA's, "Ericsson, K.A., & Krampe, R.T. (1993). The role of ...";
* a colon after the authors and the year before the volume, as BMC's journals print it, "Story
  M, French S: The role of schools. Future Child 2006, 16:109-142.";
* a year with no brackets after the authors, read by `by_title._with_bare_year`.

In the first two all the authors are people by their family name and initials, read to the last
by a closed grammar: a body, a group, a law and an entry with no author open with no such list.
What stands before the volume is a journal's name by no word that a book's part, a law, a verse,
a ratio or a time of day gives (`a_journal`), and the volume is no year.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_guard.auditing.closing_year import (
    _A_JOURNAL,
    _CAPITAL,
    _FAMILY,
    _INITIALS,
    _OF_A_TITLE,
    _PAGE,
    _YEAR,
)

#: A person's initials with no stops, "S" or "AJ" or "J-P"; not four, as a body's are.
_BARE = rf"{_CAPITAL}(?:-?{_CAPITAL}){{0,2}}(?![\w-])"
_PERSON = rf"{_FAMILY}\s{_BARE}"
_INVERTED = rf"{_FAMILY},\s(?:{_INITIALS}|{_BARE})"
_ET_AL = r"(?:,?\s+et\s+al\.?)?"


def _list(person: str) -> str:
    """People, each a `person`, the last after "&" or "and" or not, and "et al."."""
    first = person.replace(_FAMILY, f"(?P<family>{_FAMILY})", 1)
    return rf"{first}(?:,\s{person})*(?:,?\s(?:&|and)\s{person})?{_ET_AL}"


#: What ends the authors: the year in brackets, or a colon and a title that opens with a capital
#: or a digit, so that "Vitamin D: an overview" opens with none.
_BEFORE_YEAR = rf"\s\((?P<year>{_YEAR})[a-z]?\)[.,:]?\s+(?=[^\W_])"
_BEFORE_TITLE = rf":\s(?={_CAPITAL}|\d)"
_BRACKETED: tuple[re.Pattern[str], ...] = (
    re.compile(_list(_PERSON) + _BEFORE_YEAR),
    re.compile(_list(_INVERTED) + _BEFORE_YEAR),
)
_COLON: tuple[re.Pattern[str], ...] = (re.compile(_list(_PERSON) + _BEFORE_TITLE),)
#: A word of a family name that says a body's, or a title's before one letter, "Vitamin D".
_NO_PERSON = re.compile(
    r"\b(?:Group|Committee|Consortium|Team|Network|Study|Society|Agency|Collaboration|Institutes?|"
    r"University|Department|Ministry|Council|Association|Cent(?:er|re)s?|Office|Board|Union|"
    r"Commission|Trust|Unit|Project|Trial|Program(?:me)?|Organi[sz]ation|Foundation|Service|"
    r"Authority|Federation|Academy|College|Hospital|Vitamin|Hepatitis|Influenza|Protein|Type|"
    r"Part|Volume|Phase|Grade|Class|Stage|Appendix|Chapter|Section|Factor|Coenzyme|Cytochrome|"
    r"Immunoglobulin|Complement|Interleukin|Cyclosporin|Botulinum|Streptococcus|Article|"
    r"Title|Act|Level|Table|Figure|Category)\b"
)
#: A state's initials, which a body's name ends with, "Diabetes UK".
_OF_A_STATE = frozenset({"UK", "GB", "US", "USA", "EU", "UN"})
_EACH = re.compile(rf"(?P<family>{_FAMILY}),?\s(?P<initials>{_INITIALS}|{_BARE})")

#: The end: the journal's last word, a volume that is no year, its issue where it is given, a
#: colon and the pages or the article's number; and, after a colon's authors, the year before it.
_WORD = r"(?<![\w'’-])(?P<word>[^\W\d_][^\W_]*(?:['’-][^\W_]+)*)[.)]?"
_ISSUE = (r"(?:\s?\([\w./ –-]{1,15}\)|\.\d{1,2}(?:[-–]\d{1,2})?|\sSuppl\.?(?:\s\d{1,2})?|"
          r",\sno\.\s\d{1,3}(?:[-–]\d{1,3})?)?")  # fmt: skip
_PAGES = (rf"(?P<volume>(?!{_YEAR}(?!\d))\d{{1,4}}){_ISSUE}\s?:\s?{_PAGE}"
          rf"(?:\s?[-‐-–]\s?{_PAGE})?\.?\s*$")  # fmt: skip
_END = re.compile(rf"{_WORD}(?P<at>\s+){_PAGES}")
_YEAR_AND_END = re.compile(rf"{_WORD}(?P<at>\s+)(?P<year>{_YEAR}),\s{_PAGES}")
#: A word that the numbers after it make no volume and pages of: a part of a book, of a law or of
#: a report, a patent, a month, a ratio, a score or a time of day, and a book of scripture.
_NO_JOURNAL = re.compile(
    r"(?:chapters?|chap|ch|parts?|sections?|volumes?|vols?|tables?|figures?|fig|pages?|pp?|nos?|"
    r"edition|edn|session|titles?|articles?|arts?|codes?|regulations?|rules?|acts?|paragraphs?|"
    r"clauses?|stat|patents?|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"mon(?:day)?|tues?(?:day)?|wed(?:nesday)?|thurs?(?:day)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|"
    r"ratios?|proportions?|scales?|dilutions?|diluted|odds|scores?|won|lost|about|approximately|"
    # In small letters: "Proc Natl Acad Sci U S A" and "Phys Rev A" are journals.
    r"(?-i:at|by|of|in|to|or|and|the|an?|from|on|for|with|per|is|was|times)|"
    r"genesis|exodus|leviticus|numbers|deuteronomy|joshua|judges|ruth|samuel|kings|chronicles|"
    r"ezra|nehemiah|esther|job|psalms?|proverbs|ecclesiastes|isaiah|jeremiah|lamentations|"
    r"ezekiel|daniel|hosea|joel|amos|obadiah|jonah|micah|nahum|habakkuk|zephaniah|haggai|"
    r"zechariah|malachi|matthew|mark|luke|john|acts|romans|corinthians|galatians|ephesians|"
    r"philippians|colossians|thessalonians|timothy|titus|philemon|hebrews|james|peter|jude|"
    r"revelation|qur['’]?an|koran|surah?)",
    re.IGNORECASE,
)
#: What stands where a journal would and is none: a book of parts by many, a meeting, a patent, a
#: thesis, or two sides.
_NOT_IN_ONE = re.compile(
    r"\b(?:Handbook|Encyclop\w+|Textbook|Treatise|Dictionary|Conferences?|Conf|Symposi(?:um|a)|"
    r"Symp|Workshops?|Congress|Meetings?|Patents?|Thesis|Dissertation)\b|\bvs?\b"
)
_IN = re.compile(r"(?:^|[.,?!]\s+)[Ii]n:?\s")


@dataclass(frozen=True)
class People:
    """The first author's family name, and where the authors end, with the year in brackets
    after them or the colon."""

    family: str
    end: int


def people(text: str, colon: bool) -> People | None:
    """The authors `text` opens with, up to a colon, or else to a year in brackets, where all
    are people by their family name and initials; or None."""
    for style in _COLON if colon else _BRACKETED:
        found = style.match(text)
        if found is not None and all(map(_a_person, _EACH.finditer(found.group()))):
            return People(found["family"], found.end())
    return None


def _a_person(one: re.Match[str]) -> bool:
    """Whether a family name and its initials are a person's, and no body's: "Diabetes UK",
    "World Health Organization WHO", "WHO EUR" or "Example Study Group A"."""
    family, initials = one["family"], re.sub(r"[\W_]", "", one["initials"])
    words = [word for word in family.split() if word[0].isupper()]
    if _NO_PERSON.search(family) or initials in _OF_A_STATE:
        return False
    own = "".join(word[0] for word in words)
    return not (len(words) > 1 and own == initials) and not any(
        len(word) > 1 and word.isupper() for word in words)  # fmt: skip


@dataclass(frozen=True)
class End:
    """Where the journal ends, before its volume or its year, its last word, and the year that
    stands before the volume, where one is asked for."""

    journal: int
    word: str
    year: int | None = None


def end(text: str, year: bool) -> End | None:
    """The end of `text`, with a year before its volume or not (`year`), or None."""
    found = (_YEAR_AND_END if year else _END).search(text)
    if found is None:
        return None
    return End(found.start("at"), found["word"], int(found["year"]) if year else None)


def a_journal(found: End, journal: str) -> bool:
    """Whether `journal`, what stands between a title and `found`, is a journal's name by its
    last word and by no word of what is none."""
    return (not _NO_JOURNAL.fullmatch(found.word) and _NOT_IN_ONE.search(journal) is None
            and _IN.search(journal) is None
            and re.match(r"[^\W_]", journal) is not None)  # fmt: skip


def a_title(title: str) -> bool:
    """Whether `title`, the part after the authors, is one and no journal's abbreviation: it has a
    word in small letters after its last comma, and opens with no journal's word."""
    return (_A_JOURNAL.match(title) is None
            and _OF_A_TITLE.search(title.rpartition(",")[2]) is not None)  # fmt: skip


__all__ = ["End", "People", "a_journal", "a_title", "end", "people"]
