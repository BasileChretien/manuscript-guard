"""The audit's entries with no DOI and no PMID: sorted by their shape, and the articles and
books looked up in Crossref by their title (the author's decision of 2026-11-12, which
replaced his choice of 2026-11-11 to make no title search).

**Sorting** reads an entry's text, in this order, and the first rule that holds sorts it:

* a conference paper, where its marks say no legal text, by what stands right after its title
  (`_conference`; Basile, 2026-11-30, issue #890): "In" and proceedings, "In Proceedings of
  ...", or a meeting named as one, "In 2018 IEEE ... Conference on ...", "In International
  Workshop on ..."; or "[Conference paper]";
* a chapter of a book: "In:" after its title, or "In" and its editors, "(Eds.)";
* a journal article: a year then a volume, "2019;393:100-10", a volume and its issue before
  its pages, "12(3):45" or "12(3), 45-67", a volume and pages after a comma, ", 12, 45-67.",
  "vol. 12", or "in press";
* a legal or official text: one that opens with a legal act's word ("Arrêté", "Décret",
  "Loi", "Directive", "Regulation" and others), or that names an official journal or a
  register of law (`_LEGAL_NAMED`);
* a web page: one that says when it was accessed or cited, is marked "[Internet]", or says
  where it is available;
* a book: a place and a publisher before a year, "London: Example Press; 2019", an edition,
  an ISBN, a city in the United States, "Englewood Cliffs, NJ", a publisher named, or its
  editors;
* an article or a conference paper, by a name of initials and a year alone after its title,
  "ACL 2024." or "SIGIR 2009, 758-759.": a journal's initials and year, "BMJ 2019.", have the
  same shape;
* an article again, by a volume, pages and a year in brackets at its end, "Nature 423, 190-193
  (2003).", after people's names (`_by_its_end`; Basile, 2026-11-30), or by the Brazilian
  standard's, "Sensors, v. 23, n. 11, p. 5206, 2023." (`_in_abnt`; Basile, 2026-12-01);
* a web page again: one that gives a web address and nothing a journal or a publisher adds;
* an article again, by a volume, a colon and pages at its end, "Blood 99: 3838-3843.", or a comma
  and a first and a last page, "Psychological Science 15, 661-667.", after people's names, its year
  and its title (`_by_volume_and_pages`; Basile, 2026-12-01);
* anything else is not sorted, and is to be checked by hand.

The conference paper comes before all but a legal text, so that one that also gives a
publisher, a volume or its address is one still. The article comes before the web page, so
that an article that also gives its address is an article; the web page's own marks come
before the book's, so that a page "[Internet]. Geneva: Example Agency; 2020" is a page.

**What an article or a book is looked up by** is read from it (`cited`): its title, its
first author's family name and its year. The title is the part after the authors, which end
at the first full stop not inside a run of initials ("Ross K. L."), or, after "(2019)." in
an author-year entry, the part after the year; a title in quotes is the quoted part. The
year is the one in brackets after the authors, or else the first year after the title, an
access date and a web address left out. Some styles are read before that, by a closed form
(`_styled`; Basile, 2026-11-30): IEEE's, whose title stands in quotation marks between commas,
ACL's, ACM's and Chicago's, whose year stands before the title with no brackets, those that end
with a volume, pages and a year in brackets (`closing_year`), BMC's, whose authors end at a
colon (`volume_colon`), and the Brazilian standard's (`abnt`).

**A match is near-exact** (`near_exact`): the work's title, or its title and subtitle, the
same as the entry's once case, punctuation and accents are folded (`fold`), a word cut at a
line's end, "nephropa- thy", the word joined too (`_with_words_joined`); the work's first
author's family name the first word or words of the entry, folded the same way; and, where
the entry gives a year, one of the work's years that year. Crossref's search keeps no
notice, review or part of a work (`gates.searched._a_work`). Two works that match, with two
DOIs, are neither taken: the entry is then for a person to check.

**A conference paper, or what may be one, that Crossref does not have is asked of OpenAlex
too** (Basile, 2026-11-30), by its title's words alone, and held to the same title, first author
and year. A work OpenAlex has with a DOI is taken as one of Crossref's is; one it has with no
DOI is said to be found, with whether OpenAlex marks it retracted.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from manuscript_guard.auditing import (
    abnt,
    closing_year,
    journal_stops,
    volume_colon,
    volume_year,
)
from manuscript_guard.character_references import unescaped
from manuscript_guard.said import say

ARTICLE = "article"
BOOK = "book"
CHAPTER = "chapter"
CONFERENCE = "conference paper"
#: By its venue's initials and a year alone, which an article may print too.
VENUE = "article or conference paper"
WEB = "web page"
LEGAL = "legal text"
OTHER = "not sorted"
#: The kinds OpenAlex is asked for where Crossref has none.
CONFERENCES = frozenset({CONFERENCE, VENUE})
#: The kinds looked up by their title, and those no DOI is expected of.
SEARCHED = frozenset({ARTICLE, BOOK, CHAPTER, CONFERENCE, VENUE})
NO_DOI_EXPECTED = frozenset({WEB, LEGAL})
#: Each kind as the report names it.
NOUN = {ARTICLE: say("an article"), BOOK: say("a book"), CHAPTER: say("a chapter of a book"),
        CONFERENCE: say("a conference paper"), VENUE: say("an article or a conference paper"),
        WEB: "a web page", LEGAL: "a legal or official text"}  # fmt: skip

#: What a search came to, by what the report says of it.
FOUND = "found"
#: Found in OpenAlex, which gives it no DOI.
FOUND_WITH_NO_DOI = say("found by its title, with no DOI")
TO_CHECK = "to check by hand"
EXPECTED = say("no DOI expected")
PENDING = say("not yet looked up")
#: Why an entry is to be checked by hand, each as the summary says it (`reason`).
NOT_FOUND = say("none found by its title")
AMBIGUOUS = say("more than one work of its title found")
UNANSWERED = say("Crossref did not answer")
UNSEARCHED = say("its title too short to look up, or not read")
UNSORTED = say("type of work not read")
REASONS = (NOT_FOUND, AMBIGUOUS, UNANSWERED, UNSEARCHED, UNSORTED)
#: The code of the note on an entry to check by hand, by why.
CODES = {NOT_FOUND: "not-found-by-title", AMBIGUOUS: "found-twice-by-title",
         UNANSWERED: "title-search-unanswered", UNSEARCHED: "title-not-searchable",
         UNSORTED: "reference-not-sorted"}  # fmt: skip
#: Why an entry not sorted was not looked up, as `said` gives it before "check it by hand",
#: and as the one note on a paper's entries not sorted says it once (`auditing.unsorted`).
#: "Not sorted" read as a list in the wrong order (issue #890): the cause is said, the type.
UNSORTED_SAID = say("not looked up: the type of work could not be read from the entry (by its "
                    "shape neither an article, a book, a conference paper, a web page nor a legal "
                    "text)")  # fmt: skip
#: What OpenAlex came to, where a conference paper was to be asked of it: its answer read, or
#: its free daily allowance spent, or an earlier search refused, so that it was not asked; any
#: other words are why it did not answer.
ANSWERED = "answered"
SPENT = "spent"

_URL = re.compile(r"https?://\S+|\bwww\.\S+", re.IGNORECASE)
_YEAR = r"(?:1[5-9]\d{2}|20\d{2})"
#: A DOI's link, in brackets or not, with the comma and the space before it, and what
#: stands between it and the entry's end: the work's identifier, and no page's address (Basile,
#: 2026-12-02).
_DOI_LINK = re.compile(
    r"[\s,;:]*[\[(<]?https?://(?:dx\.)?doi\.org/\S*(?:\s*$)?", re.IGNORECASE
)

_CHAPTER = re.compile(
    r"\bIn:\s*\S|\bIn\s+[^()]{1,200}?\((?:Eds?|eds?)\.?\)|\bIn\s+[^()]{1,200}?,\s*(?:editors?|eds?\.)"
)
#: A page or an article's number after a year and a volume: "R99", "1203S", "e202215582".
_NUMBERED = r"[A-Za-z]{0,4}\d{1,9}[A-Za-z]?"
_ARTICLE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("it gives a year, then a volume", re.compile(
        rf"(?<!\d){_YEAR}[a-z]?(?:\s+[A-Z][a-z]{{2,8}}\.?(?:\s+\d{{1,2}})?"
        r"(?:\s*[-\u2013]\s*[A-Z]?[a-z]{0,8}\.?\s*\d{0,2})?)?\s*;\s*\(?\d")),
    ("it gives a volume and its issue before its pages", re.compile(
        r"(?<![\w/])\d{1,4}\s*\(\s*[\w./\u2013-]{1,15}\s*\)\s*[:,]\s*(?:pp?\.\s*)?[eE]?\d")),
    ("it gives a volume and pages", re.compile(
        r",\s*\d{1,4}\s*,\s*(?:pp?\.\s*)?[eE]?\d{1,6}(?:\s*[-\u2013]\s*\d{1,6})?\s*(?:\.|$)")),
    ("it gives a volume", re.compile(r"\bvol\.?\s*\d+", re.IGNORECASE)),
    ("it is in press", re.compile(r"\bin press\b", re.IGNORECASE)),
)  # fmt: skip
#: A year right before a volume and its pages, in two more forms (Basile, 2026-12-02): in
#: brackets before a colon's, "Front Oncol (2021) 11:644895", and before a comma's whose pages
#: hold letters or an article's long number, "BMJ 2017, 357, j1794". Nothing but a full stop
#: that opens no decimal, or the entry's end, follows the pages: "(2019) 2:1 randomisation"
#: opens a title, and "(2019) 11:30.5 hours" gives none. They are read after a law's, a
#: book's and a page's marks, so that "Official Journal of the European Union (2010) 276:33-79."
#: is a legal text still (round 1 of #938).
_BY_A_YEAR: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("it gives a year in brackets, then a volume and its pages", re.compile(
        rf"\({_YEAR}\)\s*\d{{1,4}}(?:\s*\([^()]{{1,15}}\)|\s+Suppl\.?(?:\s*\d{{1,2}})?)?\s*:\s*"
        rf"{_NUMBERED}(?:\s*[-\u2013]\s*{_NUMBERED})?(?=\s*(?:\.(?!\d)|$))")),
    ("it gives a year, then a volume and its pages", re.compile(
        rf"(?<![\w/]){_YEAR},\s*\d{{1,4}}(?:\s*\([^()]{{1,15}}\))?,\s*"
        rf"{_NUMBERED}(?:\s*[-\u2013]\s*{_NUMBERED})?(?=\s*(?:\.(?!\d)|$))")),
)  # fmt: skip
#: The conference paper's grammar is closed (Basile, 2026-11-30: "Rewrite it strict", after
#: three rounds on #899 in which each patch of a wider one opened a hole).
#: A meeting's word.
_MEETING = (r"(?:[Cc]onference|CONFERENCE|[Cc]onf\.|[Ss]ymposium|SYMPOSIUM|[Ss]ymp\.|[Ww]orkshop|"
            r"WORKSHOP|[Cc]ongress|CONGRESS|[Mm]eeting|MEETING)")  # fmt: skip
#: What follows a meeting's word where it ends the meeting's name: not "Conference Interpreting"
#: nor "Congress and the Presidency".
_MEETING_ENDS = (r"(?=\s*(?:[,;:(\u2013\u2014-]|\.(?!\w)|$)|\s+(?:on|of|for|in|\d|"
                 r"Proceedings\b))")  # fmt: skip
#: A word of a meeting's name before its own: capitalised, a number, or one of five.
_NAME = (r"(?:[A-Z][\w'\u2019/-]*\.?|\d{1,4}(?:st|nd|rd|th)?|and|&|international|annual|"
         r"national)\s+")  # fmt: skip
#: What a meeting is told from a book's words by, before its word: a year, its number, or
#: "Annual" or "International".
_A_MEETING_S = (r"(?:(?:19|20)\d{2}|\d{1,3}(?:st|nd|rd|th)(?!\s+[Cc]entury)|[Aa]nnual|ANNUAL|"
                r"[Ii]nternational|INTERNATIONAL|Int\.|Intl\.)\s+")  # fmt: skip
#: The words after "Proceedings of": no bracket, comma or colon, and no stop but an
#: abbreviation's.
_OF_WORDS = r"(?:[^().,:;]|\b(?:Int|Intl|Nat|Natl|Annu|Ann|Eur|Am|Conf|Symp)\.)"
#: A meeting's initials in brackets, "(EMBC)" or "(ICDEBA 2024)".
_ITS_INITIALS = r"\((?=[^()]*[A-Z][^()]*[A-Z])[A-Z][\w -]{2,15}\)"
#: Initials: three capitals or more and nothing else, "ACL" or "EMNLP-IJCNLP", or three among
#: small letters, "NeurIPS", or a venue of two that is known, "RecSys"; no name with a capital
#: inside, "McGill" or "Addison-Wesley" (round 1 of #899), and no degree's, "MBA".
_INITIALS = (r"(?!(?:MBA|MSC|BSC|PHD)\b)(?:[A-Z]{3,12}(?:-[A-Z]{2,12})?|"
             r"(?=[A-Z][a-z]*[A-Z][a-z]*[A-Z])[A-Z][A-Za-z]{2,14}|"
             r"(?:Rec|Euro|Sen|Mobi|Inter)Sys|Mobi(?:Com|Hoc)|UbiComp|InterSpeech)")  # fmt: skip
#: "In" and proceedings, up to whose they are.
_IN_PROCEEDINGS = (
    r"[Ii]n:?\s+(?:the\s+)?(?:(?:Companion|Adjunct|Extended|Joint|Conference|Workshop)\s+)*"
    r"(?:Proceedings|PROCEEDINGS|Procs?\.)\s+(?:(?:of|OF)\s+)?(?:(?:the|THE)\s+)?"
)
#: Why a conference paper known by its proceedings' initials alone is one.
_BY_INITIALS = 'it is "In" proceedings named by initials'
#: What says a conference paper, right after its title (`_conference`). "Proceedings of" needs a
#: meeting's word, or initials with a year, pages, "volume" or the entry's end after them; with
#: no "In" it is read nowhere: a title and a subtitle open with it too (round 4 of #899).
_CONFERENCE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('it is "In" proceedings', re.compile(
        # An abbreviated meeting's word has its field right after it, "Conf. Robot. Autom.".
        rf"{_IN_PROCEEDINGS}{_OF_WORDS}{{0,160}}?(?<![\w-])"
        rf"(?:{_MEETING}{_MEETING_ENDS}|Conf\.|Symp\.)")),
    (_BY_INITIALS, re.compile(
        rf"{_IN_PROCEEDINGS}(?:(?:19|20)\d{{2}}\s+|\d{{1,3}}(?:st|nd|rd|th)\s+)?"
        rf"(?:(?:IEEE|ACM)(?:/[A-Z]+)?\s+)?(?!(?:IEEE|ACM|USA|UK|US)\b){_INITIALS}"
        r"(?=\s*(?:,\s*)?(?:(?:19|20)\d{2}\b|['\u2019]\d{2}\b|\(?pp?\.|pages\b|volume\s)|"
        r"\s*\.?\s*$)")),
    ('it is "In" proceedings', re.compile(
        r"[Ii]n:?\s+Advances in Neural Information Processing Systems\b")),
    ('it is "In" a meeting', re.compile(
        rf"[Ii]n:?\s+(?:the\s+)?(?:{_NAME}){{0,6}}?{_A_MEETING_S}(?:{_NAME}){{0,8}}?"
        rf"(?:[A-Z]\w*-)?{_MEETING}(?:{_MEETING_ENDS}|[^().]{{0,120}}?\s{_ITS_INITIALS})")),
    ("it is marked as a conference paper", re.compile(r"\[conference paper\]", re.IGNORECASE)),
)  # fmt: skip
#: Initials and a year alone at an entry's end, "ACL 2024", "RecSys '22" or "SIGIR 2009,
#: 758-759"; `pages` the pages.
_INITIALS_AND_YEAR = re.compile(
    rf"(?:[Ii]n\s+)?{_INITIALS}\s*(?:{_YEAR}|['\u2019]\d{{2}})"
    r"(?P<pages>\s*[,:]\s*(?:pp?\.\s*|pages\s+)?[eE]?\d{1,6}(?:\s*[-\u2013]\s*\d{1,6})?)?"
    r"\s*\.?\s*$"
)
_LEGAL_OPENING = re.compile(
    r"^(arr[\u00eae]t[\u00e9e]|d[\u00e9e]cret|loi|ordonnance|circulaire|directive|"
    r"r[\u00e8e]glement|regulation|gesetz|verordnung|decreto|ley)(?![\w-])"
    # Not a person of that name, "Ley J." or "Loi, K.": a law's word is followed by none; nor
    # a name it begins, "Ley-Cooper A." (round 1 of #650).
    r"(?-i:(?!\s+(?:[A-Z]\.?-?){1,4}[,.\s]))(?!,)",
    re.IGNORECASE,
)
#: A publication or a register of law: a legal text wherever it is named, in its title too,
#: and whatever a book's marks say (round 2 of #650).
_LEGAL_PUBLISHED = re.compile(
    r"\b(journal officiel|JORF|official journal of the european (?:union|communities)|"
    r"federal register|bundesgesetzblatt|bolet[\u00edi]n oficial|gazzetta ufficiale|"
    r"l[\u00e9e]gifrance|eur-lex|legislation\.gov\.uk)(?!\w)",
    re.IGNORECASE,
)
#: A law's name: a legal text where it is named outside the title, or where the title ends
#: with it, "Data Protection Act 2018", and not where it is a title's words among others, "The
#: Data Protection Act 2018 explained" (round 2 of #650).
_LAW = (r"code de la sant[\u00e9e] publique|code de l'[\u00e9e]ducation|"
        r"public law \d+(?:[-\u2013]\d+)?|U\.S\.C\.|act(?: of)? (?:1[89]|20)\d{2}")
_LEGAL_NAMED = re.compile(rf"\b({_LAW})(?!\w)", re.IGNORECASE)
_LAW_AT_END = re.compile(rf"\b({_LAW})\W*$", re.IGNORECASE)
_WEB: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("it says when it was accessed", re.compile(
        r"\[cited\b|\b(?:date\s+)?(?:last\s+)?accessed\b|\bconsult[\u00e9e]e?\s+le\b|"
        r"\bretrieved\b", re.IGNORECASE)),
    ("it is marked as on the Internet", re.compile(
        r"\[(?:internet|online|en ligne|web ?page|homepage)\]", re.IGNORECASE)),
    ("it says where it is available", re.compile(
        r"\bavailable (?:from|at|online)\b|\bdisponible (?:sur|en ligne)\b", re.IGNORECASE)),
)  # fmt: skip
_STATES = (
    "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|"
    "NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
)
_BOOK: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("it gives a place and a publisher before its year", re.compile(
        rf"[A-Z][^.;:]{{1,60}}:\s*[^.;:]{{2,80}};\s*(?:c\s*)?{_YEAR}")),
    ("it gives an edition", re.compile(
        r"\b\d+(?:st|nd|rd|th|e)\s+(?:ed|edn|edition|\u00e9d)\b", re.IGNORECASE)),
    ("it gives an ISBN", re.compile(r"\bISBN\b")),
    ("it gives a place in the United States", re.compile(
        rf"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)*,\s(?:{_STATES})(?=\s*[.:;,]|\s*$)")),
    ("it names a publisher", re.compile(
        r"\b(?:Press|Publishers?|Publishing|Verlag|Prentice[- ]Hall|Wiley|Springer|Elsevier|"
        r"Routledge|SAGE|McGraw[- ]Hill|Pearson|Lippincott|Saunders|Mosby|Dunod|Masson|"
        r"Hachette|Guilford|Basic Books|Norton)\b")),
    ("it names its editors", re.compile(r"\((?:Eds?|eds?)\.?\)|\beditors?\b")),
)  # fmt: skip


@dataclass(frozen=True)
class Sorted:
    """What kind of work an entry is, by its shape, and what in it says so."""

    kind: str
    why: str = ""


def sort(text: str) -> Sorted:
    """The kind of the entry `text`, typed with no number before it (`_text`): a conference
    paper, or what its other marks say. A legal text is one whatever else it says, "In 116th
    Congress. Public Law 116-136.", and so is an article by a volume where a conference paper
    would be known by its proceedings' initials alone, "In Proceedings of the IMechE
    2009;223(4):1-9" (Basile, 2026-11-30, round 5 of #899)."""
    linked, text = text, _without_doi_links(volume_year.without_link(text))
    conference, otherwise = _conference(text), _by_its_marks(text)
    if otherwise.kind == ARTICLE and text != linked and not _an_early_mark(linked) and any(
            otherwise.why == why for why, _pattern in _ARTICLE):  # fmt: skip
        # An early mark that the link's leaving made: read as before, with the later marks.
        otherwise = _by_its_later_marks(text)
    if conference is None or otherwise.kind == LEGAL:
        return otherwise
    # By a volume, and not by a year right before one, which a meeting's initials end with too,
    # "In Proceedings of ACL 2019, 12, R14." (round 2 of #938).
    by_a_year = any(otherwise.why == why for why, _pattern in _BY_A_YEAR)
    if conference.why == _BY_INITIALS and otherwise.kind == ARTICLE and not by_a_year:
        return otherwise
    return conference


def _without_doi_links(text: str) -> str:
    """`text` with each DOI's link left out, "https://doi.org/10.1000/a": it says no more of the
    kind of work than a DOI typed "doi: 10.1000/a" does, so the entry is sorted by its other
    marks, and by none where it has none. The link goes with the comma before it, and one space
    stands where it stood inside the entry, so that a closed form reads the pages before it as
    the entry's end, or as what its year in brackets follows (round 1 of #940)."""
    bare = _DOI_LINK.sub(lambda found: "" if found.end() == len(text) else " ", text)
    return " ".join(bare.split())


def _by_its_marks(text: str) -> Sorted:
    """The kind of the entry `text` by its other marks than a conference paper's. The title
    a mark may stand in is read as it was before the two styles were (`_cited_by_parts`), so
    that by them an entry is sorted otherwise only by what stands right after its title."""
    if _CHAPTER.search(text):
        return Sorted(CHAPTER, 'it is "In" a book')
    for why, pattern in _ARTICLE:
        if pattern.search(text):
            return Sorted(ARTICLE, why)
    return _by_its_later_marks(text)


def _an_early_mark(text: str) -> bool:
    """Whether `text` gives one of an article's early marks (`_ARTICLE`), which are read before a
    law's, a book's and a page's. With its DOI's link in its place an entry gives the ones it
    gave before the link was left out, and no other counts: "Boston, MA, 2005, pp. 55-80,
    https://doi.org/10.1000/a." is a book by its place, and its year and pages, which end the
    entry once the link is out, are no volume and pages (Basile, 2026-12-03, round 3 of #940)."""
    return any(pattern.search(text) for _why, pattern in _ARTICLE)


def _by_its_later_marks(text: str) -> Sorted:
    """The kind of the entry `text` by what is read after a chapter's mark and an article's
    early ones (`_by_its_marks`)."""
    opening = _LEGAL_OPENING.match(text)
    if opening:
        return Sorted(LEGAL, f'it opens with "{opening.group(1)}"')
    # A publication of law named anywhere; a page's and a law's marks outside the title; a
    # title that is a law's name; then a book's marks, then a page's and a law's inside the
    # title: "How patients accessed care. London: Example Press; 2019." and "The Data
    # Protection Act 2018 explained. ..." are books (round 1 of #650), and "United Kingdom.
    # Data Protection Act 2018. London: The Stationery Office; 2018." and "Commission
    # notice. Official Journal of the European Union. Luxembourg: ..." are legal texts
    # (round 2).
    published = _LEGAL_PUBLISHED.search(text)
    if published:
        return Sorted(LEGAL, f'it names "{published.group(1)}"')
    outside = _outside_title(text)
    found = _legal_or_web(outside)
    if found is not None:
        return found
    said = _cited_by_parts(text)
    law = _ends_with_law(said.title) if said is not None else None
    # By a state or a body, not by a person: "Smith J. A guide to the Equality Act 2010. ..."
    # is a book (round 3 of #650).
    if law and not _by_a_person(text[:_authors_end(text)]):
        return Sorted(LEGAL, f'its title is a law\'s name, "{law}"')
    # A book's marks are read after the authors, whose initials "MA" or "PA" are no state.
    after = _URL.sub(" ", text[_authors_end(text):])
    for why, pattern in _BOOK:
        if pattern.search(after):
            return Sorted(BOOK, why)
    if any(_initials_and_year(after) for after in _after_titles(text)):
        return Sorted(VENUE, "it gives initials and a year alone after its title")
    found = _legal_or_web(text)
    if found is not None:
        return found
    for why, pattern in _BY_A_YEAR:
        if pattern.search(text):
            return Sorted(ARTICLE, why)
    if _by_its_end(text) is not None:
        return Sorted(ARTICLE, "it ends with a volume, its pages and its year")
    if _in_abnt(text) is not None:
        return Sorted(ARTICLE, "it ends with a volume, an issue or pages, and its year")
    if _by_a_year_after_its_volume(text) is not None:
        return Sorted(ARTICLE, "it ends with a volume, its year in brackets and its pages")
    if _URL.search(text):
        return Sorted(WEB, "it gives a web address and nothing a journal or a publisher adds")
    if _by_volume_and_pages(text):
        return Sorted(ARTICLE, "it ends with a volume, a colon and its pages")
    if _by_volume_and_a_comma(text):
        return Sorted(ARTICLE, "it ends with a volume, a comma and its pages")
    if _after_a_journal_s_stop(text) is not None:
        return Sorted(ARTICLE, "it ends with a year, a volume, a colon and its pages")
    # A journal abbreviated with stops, and a DOI typed after the pages (Basile, 2026-12-08).
    plain = journal_stops.without(text)
    if plain is not None and _by_volume_and_pages(plain):
        return Sorted(ARTICLE, "it ends with a volume, a colon and its pages")
    if plain is not None and _by_volume_and_a_comma(plain):
        return Sorted(ARTICLE, "it ends with a volume, a comma and its pages")
    return Sorted(OTHER)


def _conference(text: str) -> Sorted | None:
    """A conference paper by what stands right after its title, or None. Nothing in the title
    is read, so that an article or a book about a conference is none."""
    for after in _after_titles(text):
        for why, pattern in _CONFERENCE:
            if pattern.match(after):
                return Sorted(CONFERENCE, why)
    return None


def _initials_and_year(after: str) -> bool:
    """Whether initials and a year are all that stands after a title, an address left out; with
    an address, only where pages stand too: an agency's page, "WHO 2019. https://...", gives
    none (round 1 of #899)."""
    found = _INITIALS_AND_YEAR.match(_URL.sub(" ", after))
    return found is not None and bool(found["pages"] or not _URL.search(after))


def _after_titles(text: str) -> list[str]:
    """What stands after the title `cited` reads in `text`, the marks that close a title left
    out, and after the title with its subtitle where the title ends in "?" or "!"; none where no
    title is read, or where what is read is no title but a year, "Ross K. 2019a.", or brackets,
    "(Eds.). (2019)." (round 1 of #899)."""
    said = cited(text)
    if said is None:
        return []
    bare = re.sub(r"\([^)]*\)", " ", said.title)
    if not re.search(r"[^\W\d_]", bare) or re.fullmatch(rf"\W*{_YEAR}[a-z]?\W*", bare):
        return []
    styled, found = _styled(text), []
    start = _authors_end(text) if styled is None else styled.start
    for title in said.titles:
        at = text.find(title, start) if title else -1
        if at >= 0:
            found.append(text[at + len(title):].lstrip(" .,?!'\"\u2019\u201d*_"))
        if not title.endswith(("?", "!")):
            break
    return found


def _ends_with_law(title: str) -> str:
    """The law's name `title` ends with, "Act of 2010" or "Public Law 111-148", or ""."""
    found = _LAW_AT_END.search(title)
    return found.group(1) if found else ""


def _by_a_person(authors: str) -> bool:
    """Whether the authors open with a person's name and initials: "Smith J", "Smith, J." or
    "J. Smith"; not "US Congress", "U.S. Congress", "Congress, U.S." or "Parliament of the UK"."""
    authors = authors.strip()
    if re.match(_DOTTED_BODY, authors):
        return False
    first = re.split(r"[,;]|\s&\s|\sand\s", authors, maxsplit=1)[0].split()
    body = any(word.lower() in ("of", "the") for word in first[:-1])
    return bool(_GIVEN_FIRST.match(authors)
                or re.match(rf"[^,;]+,\s*(?!{_DOTTED_BODY})[A-Z]\.", authors)
                or (len(first) > 1 and not body and _INITIAL.fullmatch(first[-1].rstrip("."))))


_DOTTED_BODY = r"(?:U\.S|U\.K|E\.U|U\.N)\."


def _legal_or_web(text: str) -> Sorted | None:
    """A legal text by the official journal or the register `text` names, or a web page by
    its own marks, or None."""
    named = _LEGAL_NAMED.search(text)
    if named:
        return Sorted(LEGAL, f'it names "{named.group(1)}"')
    for why, pattern in _WEB:
        if pattern.search(text):
            return Sorted(WEB, why)
    return None


def _outside_title(text: str) -> str:
    """`text` with the title `_cited_by_parts` reads in it blanked, or all of it where none is
    read."""
    said = _cited_by_parts(text)
    if said is None:
        return text
    at = text.find(said.title, _authors_end(text))
    if at < 0:
        at = text.find(said.title)
    if at < 0:
        return text
    return text[:at] + " " + text[at + len(said.title):]


# ------------------------------------------------------------------ what it is cited by


@dataclass(frozen=True)
class Cited:
    """What an entry is looked up by: its title, its first author's family name and its
    year, and each longer title its title may be, read on past a full stop the title holds
    ("U.S. FDA"), up to three parts of the entry in all."""

    title: str
    family: str = ""
    year: int | None = None
    titles: tuple[str, ...] = ()
    #: The whole entry, folded (`fold`): what a search's answer is not compared with, since
    #: an entry may open with a given name (round 1 of #650), and what the property that
    #: says so breaks the rule back to.
    opening: str = field(default="", compare=False)
    #: Of `titles`, each that is a work's only in a journal whose name opens with the words
    #: given with it: the part of a title before a stop, where what follows the stop may be the
    #: first word of the journal's name (`_titles_to`).
    journals: tuple[tuple[str, str], ...] = ()


#: A full stop, a question mark or an exclamation mark that ends a part of the entry.
_STOP = re.compile(r"[.?!](?=\s|$)")
#: A run of dotted letters before a stop, "U.S" or "e.g", and words a stop follows that end
#: no part.
_DOTTED = re.compile(r"(?:^|[\s(])(?:[A-Za-z]\.)+[A-Za-z]$")
_SHORT = frozenset({"vs", "st", "dr", "no", "vol", "ed", "eds", "pp", "p"})
#: An initial, "K" or "K." or "KL", which a stop after it may sit inside a run of.
_INITIAL = re.compile(r"(?:[A-Z]\.?-?){1,4}")
#: A family name of two to four letters in capitals, as ABNT prints it, with its particle, before
#: a comma and a person's dotted initials (Basile, 2026-12-01, in every kind).
_SHORT_CAPITALS = re.compile(
    r"(?P<family>(?:D[AEIO]S?\s+|L[AE]\s+)?[A-Z](?:-?[A-Z]){1,3}),\s?"
    r"(?!(?:U\.\s?S|U\.\s?K|E\.\s?U|U\.\s?N)\.)[A-Z]\."
)
#: The mark after editors named as an entry's authors, "Moreau JPT, Tan T, eds." or "Smith J,
#: ed.", whose stop `_stops` passes over as a short word's: it ends the authors, before the
#: chapter's or the book's title (an author's paper, 2026-12-15: a chapter's "In: ..." part was
#: read as its title).
_EDITORS = re.compile(r",\s*eds?\.(?=\s)")
#: An entry that opens with a given name's initials, "K. L. Ross", "K.L. Ross" or "K. A. van
#: der Berg", as BibTeX's plain style, IEEE's and abbrv print it.
_GIVEN_FIRST = re.compile(
    r"(?:[A-Z]\.[\s-]*){1,4}(?:[a-z]{1,3}\s+){0,3}[A-ZÀ-ÖØ-Þ][a-z'’ß-ÿ]"
)
#: The year in brackets after an author-year entry's authors, "(2019)." or "(2019, March).".
_BRACKET_YEAR = re.compile(rf"\(({_YEAR})[a-z]?(?:,[^)]{{0,30}})?\)[.,]?\s+")
_PARTICLES = frozenset({"van", "von", "de", "der", "den", "da", "di", "du", "des", "le", "la",
                        "del", "dos", "ter", "ten", "et", "al", "al.", "and", "&",
                        "y"})  # fmt: skip
_QUOTES = {"'": "'", "\u2018": "\u2019", '"': '"', "\u201c": "\u201d"}
#: What an access date and a citation date say, which give no year of the work.
_ACCESS = re.compile(
    r"\[cited[^\]]*\]|\b(?:last\s+)?accessed\b[^.;\]]*|\bconsult[\u00e9e]e?\s+le\b[^.;\]]*|"
    r"\bretrieved\b[^.;\]]*",
    re.IGNORECASE,
)
_A_YEAR = re.compile(rf"(?<![\w/.-])({_YEAR})[a-z]?(?![\w/])")


def _stops(text: str) -> list[int]:
    """Where each part of `text` ends: at a stop that is neither inside a run of initials,
    "Ross K. L.", nor after a dotted abbreviation, "U.S.", nor after a short word that takes
    one, "vs."."""
    ends = []
    for stop in _STOP.finditer(text):
        at = stop.start()
        before = text[:at]
        word = before.split()[-1] if before.split() else ""
        after = text[stop.end():].lstrip()
        if text[at] == "." and (_abbreviated(before) or _takes_a_stop(word, before, after)):
            continue
        if text[at] == "." and _INITIAL.fullmatch(word) and re.match(r"[A-Z]\.", after):
            continue
        ends.append(stop.end())
    return ends


def _takes_a_stop(word: str, before: str, after: str) -> bool:
    """Whether `word`, the last of `before`, takes the stop after it, which then ends no part:
    a short word (`_short_word`), or initials that spell one, "P." of "Mary P. Jones", where
    the name before them is a given name's rather than a surname written first
    (`_surname_first`)."""
    return _short_word(word, after) or (
        word.casefold() in _SHORT and not _surname_first(before.split()[:-1], after))


#: A name's last word and what ends it: a stop, a comma or a semicolon, or "and" or "&" before
#: the next name, "Jones." or "Jones and Kim", where a title's first word runs on, "Kites and
#: winds".
_NAME_ENDS = re.compile(r"[A-Z][\w'’-]*(?:[.,;]|\s+(?:and|&)\s+[A-Z])")
#: Initials with no stops, "J", "JK" or "J-P", as a list that writes its surnames first prints
#: them, "Smith JK, Lee P."; a given name's are dotted, "O'Brien, Ann J., and Kim P. Smith".
_UNDOTTED = re.compile(r"[A-Z](?:-?[A-Z]){0,3}")


def _surname_first(names: list[str], after: str) -> bool:
    """Whether the name `names` end with, before initials that spell a short word and their
    stop, is a surname written first, so that the stop ends the authors: "Lee," of "Lee, P.";
    "Lee" after an author whose initials, undotted (`_UNDOTTED`), end before a comma, a
    semicolon or "and", "Smith J, Lee P." or "Smith J and van der Berg P."; and a name that
    opens the entry where `after` opens a title rather than ends the name, "Okafor P. Kite
    flying" beside "Mary P. Jones."
    A given name, "Mary" of "Smith, John, and Mary P. Jones", an initial, "K." of "K. P.
    Jones", and a word in capitals, "CABG VS.", are none (round 1 of #1107's review)."""
    if not names:
        return False
    name, rest = names[-1], names[:-1]
    if name.endswith((",", ";")):
        return True
    if _INITIAL.fullmatch(name):
        return False
    joined = False
    while rest and rest[-1].casefold() in _PARTICLES:
        joined = joined or rest[-1] in ("and", "&")
        rest = rest[:-1]
    if not rest:
        return _NAME_ENDS.match(after) is None
    last = rest[-1]
    return (last.endswith((",", ";")) or joined) and bool(_UNDOTTED.fullmatch(last.rstrip(",;")))


def _short_word(word: str, after: str) -> bool:
    """Whether `word`, before a stop and `after` it, is a short word that takes one (`_SHORT`),
    "vs", "Vol", "eds": not where it is all in capitals and a capital follows the stop. "P" of
    "Okafor P. Factors" is a person's initial, and so are "PP", "ST" and "ED", whose stop ends
    the authors (an author's paper, 2026-12-15: the journal was read as the title); "P.
    madidus" is read as before."""
    return word.casefold() in _SHORT and not (word.isupper() and after[:1].isupper())


def _abbreviated(before: str) -> bool:
    """Whether `before` ends in a dotted abbreviation, "U.S" or "e.g", rather than in a
    person's dotted initials after their name, "Ross K.L", whose stop ends the authors."""
    dotted = _DOTTED.search(before)
    if dotted is None:
        return False
    run = dotted.group(0).strip(" (")
    words = before[: dotted.start() + 1].split()
    named = bool(words) and words[-1][:1].isupper() and run.replace(".", "").isupper()
    return not named


def _parts(text: str) -> list[tuple[int, int]]:
    """The parts of `text`, between its stops, each as where it starts and ends."""
    parts, start = [], 0
    for end in [*_stops(text), len(text)]:
        piece = text[start:end]
        if piece.strip():
            lead = len(piece) - len(piece.lstrip())
            parts.append((start + lead, end))
        start = end
    return parts


def _authors_end(text: str) -> int:
    """Where an entry's authors end: after the year in brackets of an author-year entry
    whose authors are only names, or else at its first stop."""
    bracketed = _bracket_year(text)
    if bracketed is not None:
        return bracketed.end()
    return _authors_stop(text)[0] or 0


def _authors_stop(text: str) -> tuple[int | None, int | None]:
    """Where an entry with no year in brackets ends its authors: at its first stop, or, where
    it opens with an initial, as a BibTeX style prints a given name first ("K. L. Ross.
    Ghosts ..."), at the first stop after a word that is no initial; and after a last author
    who follows that stop, "& Ritchie, K." or "et al.", and the year in brackets after them
    (`closing_year.continued`), which is given too."""
    stops = _stops(text)
    if not stops:
        return None, None
    editors = _EDITORS.search(text, 0, stops[0])
    if editors is not None and _names(text[:editors.start()]):
        return _continued(text, editors.end())
    if _GIVEN_FIRST.match(text):
        for end in stops:
            words = text[:end].rstrip(".?! ").split()
            if words and not _INITIAL.fullmatch(words[-1].rstrip(".")):
                return _continued(text, end)
    return _continued(text, stops[0])


def _continued(text: str, stop: int) -> tuple[int, int | None]:
    """Where the authors that end at `stop` end (`closing_year.continued`), unless "In" proceedings
    or a meeting stands right after them, where no title does."""
    end, year = closing_year.continued(text, stop)
    return (stop, None) if _in_conference(text[end:].lstrip()) else (end, year)


def _bracket_year(text: str) -> re.Match[str] | None:
    """The year in brackets after an author-year entry's authors, where all before it are
    names: capitalised words, initials, particles and "&" (`_PARTICLES`)."""
    found = _BRACKET_YEAR.search(text, 0, 300)
    if found is None:
        return None
    words = re.findall(r"[^\s,;]+", text[: found.start()])
    named = all(w[0].isupper() or w.casefold() in _PARTICLES or w == "..." for w in words)
    return found if words and named else None


def _first_family(authors: str) -> str:
    """The first author's family name: the first author's words before their initials,
    "Ross KL" or "Ross, K. L.", or "" where the entry opens with none. Two to four capitals are
    initials, unless a comma and dotted initials stand after them, "TANG, B."
    (`_SHORT_CAPITALS`)."""
    first = re.split(r"[,;]|\s&\s|\sand\s", authors.strip(" ."), maxsplit=1)[0].strip()
    # "et al." is no part of a name (Basile, 2026-11-30).
    words = re.sub(r"(?<=\S)\s+et\s+al$", "", first).split()
    while len(words) > 1 and _INITIAL.fullmatch(words[-1]):
        words.pop()
    # A given name first is dotted, "K. L. Ross"; "US Congress" keeps its "US".
    while len(words) > 1 and re.fullmatch(r"(?:[A-Z]\.-?)+", words[0]):
        words.pop(0)
    family = " ".join(words).strip(" .")
    if family and not _INITIAL.fullmatch(family):
        return family
    short = _SHORT_CAPITALS.match(authors.strip())
    return short["family"] if short else ""


def _closing(text: str) -> int:
    """Where the quote that `text` opens with closes, or 0 where it opens with none: the
    first closing quote not inside a word, so that "'Children's falls'" closes after
    "falls"."""
    if text[:1] not in _QUOTES:
        return 0
    found = re.search(f"{re.escape(_QUOTES[text[0]])}(?![^\\W\\d_])", text[1:])
    return found.start() + 1 if found else 0


def _without_marks(title: str) -> str:
    """A title without its quotes and without a medium in brackets after it."""
    title = re.sub(r"\s*\[[^\]]*\]\s*$", "", title.strip().rstrip(" ,.")).strip()
    close = _closing(title)
    if close:
        return title[1:close].strip(" ,.")
    return title.rstrip(" ,.")


@dataclass(frozen=True)
class _Styled:
    """An entry read by the closed form of one of the styles of `_styled`: its first author's
    family name, each title its title may be, as `Cited.titles`, where the title starts, and
    its year."""

    family: str
    titles: tuple[str, ...]
    start: int
    year: int | None
    #: As `Cited.journals`.
    journals: tuple[tuple[str, str], ...] = ()


#: "In" a book's name, where a journal was to stand.
_IN_A_BOOK = re.compile(r"[Ii]n:?\s")
_IN_A_NAME = re.compile(r"[Ii]n:?\s+(?:the\s+)?[A-Z]")
#: A title's quotation marks in the two styles, the closing one by the opening one; a .bbl's
#: are TeX's.
_MARKS = {"\u201c": "\u201d", '"': '"', "``": "''"}
_OPENS = r"(?=[\u201c\"]|``)"
#: IEEE's authors, up to the comma before the title's opening mark, the entry's first mark.
_IEEE = re.compile(rf"(?P<authors>[^\u201c\u201d\"`()\[\]]{{2,600}}),\s*{_OPENS}")
#: The year after an entry's authors with no brackets, "Ross K. 2019. Ghosts ...".
_BARE_YEAR = re.compile(rf"\.(?P<space>\s*)(?P<year>{_YEAR})[a-z]?\.\s+(?=\S)")
#: What holds four digits and is no year of the work: pages, a volume, a number, an arXiv
#: address.
_NO_YEAR = re.compile(
    r"\b(?:pp?|vol|no)\b\.?\s*[\w.]+(?:\s*[-\u2013]+\s*\w+)?|\barXiv:\s*[\w./-]+", re.IGNORECASE
)
#: Where an entry in IEEE's style turns to its address and its access date.
_ADDRESS = re.compile(
    r"\[(?:online|cited)\b|\b(?:accessed|retrieved|available|consult[\u00e9e]e?)\b", re.IGNORECASE
)
#: What a person's name ends with that is no family name.
_SUFFIX = re.compile(r"\b(?:Jr|Sr)\b")
#: An initial that its stop tells from a short name, "K." or "C.-Y.", not "US".
_STOPPED = re.compile(r"(?:[A-Z]\.-?)+")
#: A state's initials, which a body's name ends with, "Diabetes UK".
_OF_A_STATE = frozenset({"UK", "GB", "US", "USA", "EU", "UN"})
#: A word of a name: a capital and a small letter after it, and no initials, "J-h" or "\u00c9".
_WORD = re.compile(r"(?=.*[a-z\u00df-\u00ff])[^\W\d_](?:[^\W\d_]|['\u2019.-](?=[^\W\d_]{2})){1,}")
#: A journal, its volume and pages, where the title was to stand: an entry with no title.
_VOLUME = r"\d{1,4}\s*(?:\([^)]*\)\s*)?[:;,]"
_JOURNAL_ALONE = re.compile(
    rf"\s{_VOLUME}\s*(?:pp?\b\.?\s*)?[A-Za-z]?\d+(?:\s*[-\u2013]\s*[A-Za-z]?\d+)?\W*$")
_VOLUME_NEXT = re.compile(rf"\W*{_VOLUME}")


def _names(authors: str) -> bool:
    """Whether `authors` is words of names only: capitalised, with no digit, bracket or mark,
    or particles (`_PARTICLES`)."""
    words = re.findall(r"[^\s,;]+", authors)
    return bool(words) and all(
        word.casefold() in _PARTICLES
        or (word[0].isupper() and not re.search(r"[\d():?!\[\]\u201c\u201d\"]", word))
        for word in words
    )


def _listed(authors: str) -> tuple[list[str], list[bool]]:
    """The names `authors` lists, "et al." taken out, an inverted name's two parts apart,
    "Friedman" and "Jerome"; and whether a comma alone, with no "and", follows each."""
    pieces = re.split(r"(,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+)", authors.strip())
    names = [" ".join(w for w in piece.split() if w.casefold() not in ("et", "al", "al."))
             for piece in pieces[::2]]  # fmt: skip
    return names, [between.strip() == "," for between in pieces[1::2]] + [False]


def _one_name(words: list[str], small: bool = False) -> bool:
    """Whether `words` is one family name: its particles and one word, "van der Berg"; with
    `small`, where a given name stands before it, its particles in small letters, as "Van" of
    "Kiet Van Nguyen" is a given name."""
    return (bool(words) and _word(words[-1])
            and all(word.casefold() in _PARTICLES and (word.islower() or not small)
                    for word in words[:-1]))  # fmt: skip


def _word(word: str) -> bool:
    """Whether `word` is a name's, and neither a particle nor initials."""
    return (_WORD.fullmatch(word) is not None and word.casefold() not in _PARTICLES
            and not _INITIAL.fullmatch(word))  # fmt: skip


def _in_full(words: list[str]) -> bool:
    """Whether `words` is a name written given name first, "Kim Lee", "Quoc V. Le" or "K. Lee":
    a family name and its initials, "Meyer K.", a given name alone, "Maria", or initials
    alone are none, and stand in a list whose first author is inverted or is followed
    by initials (round 5 of #918)."""
    return (len(words) > 1 and (_word(words[0]) or _STOPPED.fullmatch(words[0]) is not None)
            and _WORD.fullmatch(words[-1]) is not None
            and not _INITIAL.fullmatch(words[-1]))  # fmt: skip


def _after_initials(words: list[str], given: int) -> str:
    """The family name after `given` words of a given name and an initial or more, "K.", "C.-Y."
    or "Aidan N.", where it is one name (`_one_name`); or ""."""
    at = given
    while at < len(words) and _STOPPED.fullmatch(words[at]):
        at += 1
    found = at > given and all(map(_word, words[:given]))
    return " ".join(words[at:]) if found and _one_name(words[at:], small=given > 0) else ""


@dataclass(frozen=True)
class _First:
    """A first author read exactly: their family name, how many of the list's names give them,
    and whether they are plainly a person whose name holds no stop inside it."""

    family: str
    names: int
    plain: bool


def _first_before_year(authors: str, quoted: bool, conference: bool) -> _First | None:
    """The first author before a year with no brackets, by one of the forms that give a family
    name exactly, or None (rounds 2 to 4 of #918): "Savage JL", "Chiesi, F.", "Breiman, Leo" or
    "Radler, Barry T.", "K. W. Bowyer", "Wilkinson et al.", "Aidan N. Gomez", and, before "In"
    proceedings or a meeting (`conference`), "Ann Devlin". None is read of a suffix, of two
    family names, of a body, or of a name in full elsewhere. Before a title in
    no quotation marks an inverted given name is one word or has an initial: "Alcohol, Drug Use
    and Crime Trends" is a title (`quoted`)."""
    names, commas = _listed(authors)
    words = names[0].split()
    given = names[1].split() if len(names) > 1 else []
    if not words or _SUFFIX.search(authors) or re.match(_DOTTED_BODY, authors):
        return None
    tail = [word for word in words if not _INITIAL.fullmatch(word)]
    # "Savage JL" or "de Vries J. K.".
    if len(tail) < len(words) and words[: len(tail)] == tail and _one_name(tail):
        known = words[len(tail):] != [words[-1]] or words[-1] not in _OF_A_STATE
        return _First(" ".join(tail), 1, plain=True) if known else None
    inverted = commas[0] and bool(given)
    if inverted and _one_name(words) and (quoted or all(
            _INITIAL.fullmatch(word) or word.islower() for word in given[1:])):  # fmt: skip
        # "Chiesi, F.", "Breiman, Leo", "Radler, Barry T.", "Buuren, Stef van"; "Raileanu, Laura
        # Elena" too before a title in quotation marks.
        return _First(names[0], 2, plain=True)
    family = _after_initials(words, 0)
    if family:
        return _First(family, 1, plain=True)
    if len(names) == 1 and _with_others(authors) and _one_name(words, small=True):
        return _First(names[0], 1, plain=True)
    family = _after_initials(words, 1)
    if family:
        return _First(family, 1, plain=False)
    if (conference and _word(words[0]) and all(_in_full(name.split()) for name in names if name)
            and _one_name(words[1:], small=True)):  # fmt: skip
        return _First(" ".join(words[1:]), 1, plain=False)
    return None


def _with_others(authors: str) -> bool:
    return re.search(r"\bet\s+al\.?$", authors.strip()) is not None


def _people_after(names: list[str], commas: list[bool]) -> bool:
    """Whether each of `names`, the authors after the first, passes for a person: initials after
    a family name, two words or more, or a family name before its initials; no title's word,
    "Sex, Drugs and Crime"."""
    for at, words in enumerate(name.split() for name in names):
        if not words:
            # "et al." alone, the last.
            if at != len(names) - 1:
                return False
        elif all(map(_INITIAL.fullmatch, words)):
            if not at or not names[at - 1]:
                return False
        elif len(words) == 1:
            after = names[at + 1].split() if at + 1 < len(names) else []
            if not after or not commas[at] or not _INITIAL.fullmatch(after[0]):
                return False
    return True


def _in_marks(rest: str) -> tuple[str, int] | None:
    """The title in the quotation marks `rest` opens with, and where it starts; None unless
    they are the only ones of their kind in `rest`, and the title's stop or comma stands right
    inside the closing one or right after it."""
    opens = next((mark for mark in _MARKS if rest.startswith(mark)), "")
    if not opens:
        return None
    closes = _MARKS[opens]
    if rest.count(closes) != (2 if opens == closes else 1) or (
            opens != closes and rest.count(opens) != 1):  # fmt: skip
        return None
    start, at = len(opens), rest.index(closes, len(opens))
    inside, after = rest[start:at].rstrip(), rest[at + len(closes):].lstrip()
    if not inside.endswith((",", ".", "?", "!")) and not after.startswith((",", ".")):
        return None
    title = inside.strip(" ,.")
    return (title, start + inside.index(title)) if title else None


def _in_ieee(text: str) -> _Styled | None:
    """IEEE's style, "A. Smith, and B. Jones, "Title," in 2018 ..., IEEE, 2018.": people, each
    by their initials first, with no stop but an initial's, the first with one family name, a
    comma, and a title in quotation marks. The year is the entry's last (`_last_year`)."""
    found = _IEEE.match(text)
    if (found is None or not _names(found["authors"]) or _SUFFIX.search(found["authors"])
            or re.match(_DOTTED_BODY, text)):  # fmt: skip
        return None
    authors = found["authors"].rstrip(".")
    if _authors_stop(authors + ".")[0] not in (None, len(authors) + 1):
        return None
    names = _listed(authors)[0]
    family = _after_initials(names[0].split(), 0)
    # No title's words among the names, "B. Lee, Race, ...".
    if not family or not all(_GIVEN_FIRST.match(name) for name in names if name):
        return None
    marked = _in_marks(text[found.end():])
    if marked is None:
        return None
    title, at = marked
    start = found.end() + at
    return _Styled(family, (title,), start, _last_year(text[start + len(title):]))


def _last_year(after: str) -> int | None:
    """The last year of what stands after a title in IEEE's style, outside its pages, its
    volume and its number, before its address and its access date."""
    given = _ADDRESS.split(_URL.sub(" ", after), maxsplit=1)[0]
    years = _A_YEAR.findall(_NO_YEAR.sub(" ", given))
    return int(years[-1]) if years else None


def _in_conference(after: str) -> bool:
    """Whether what stands after a title is "In" proceedings or a meeting (`_CONFERENCE`)."""
    return any(pattern.match(after) for why, pattern in _CONFERENCE if '"In"' in why)


def _before_conference(rest: str, parts: list[tuple[int, int]]) -> bool:
    """Whether "In" proceedings or a meeting stands right after the title that opens `rest`, or
    after its subtitle where it ends in "?" or "!"."""
    for _start, end in parts[:3]:
        if _in_conference(rest[end:].lstrip()):
            return True
        if not rest[:end].endswith(("?", "!")):
            return False
    return False


def _with_bare_year(text: str) -> _Styled | None:
    """ACL's and ACM's style, "Ann Devlin and Kim Lee. 2019. Title. In ...", and Chicago's and
    CSE's author-date: names, a year with no brackets, and the title.

    The first author is read by a closed list of forms (`_first_before_year`). A title in
    quotation marks is one whatever names stand after the first. One with none is read after
    plain people whose only stop is the one before the year. Otherwise, as with a middle
    initial, "Aidan N. Gomez and Illia Polosukhin. 2017.", what stands before the year may be an
    author and a title in capitals, "Smith J. Rigor and Open Science. 2014.", or bodies, and it
    is read only before "In" proceedings or a meeting (Basile, 2026-11-30)."""
    found = _BARE_YEAR.search(text, 0, 600)
    if found is None or not _names(text[: found.start()]):
        return None
    authors, rest = text[: found.start()], text[found.end():]
    year = int(found["year"])
    if any(rest.startswith(mark) for mark in _MARKS):
        marked = _in_marks(rest)
        if marked is None:
            return None
        title, at = marked
        conference = _in_conference(rest[at + len(title):].lstrip(" .,?!'\"\u201d"))
        first = _first_before_year(authors, quoted=True, conference=conference)
        return first and _Styled(first.family, (title,), found.end() + at, year)
    # The proceedings themselves, or a title that opens as they do, are read as before.
    parts = _parts(rest)
    if not found["space"] or not parts or _in_conference(rest):
        return None
    # A title in single quotation marks is the quoted part, and no longer one.
    closes = _closing(rest)
    if closes and rest[closes - 1] not in ",.?!" and rest[closes + 1:closes + 2] not in (",", "."):
        # A word of the title in marks, "'Fog' in cities.".
        return None
    titles = (_without_marks(rest[: closes + 1]),) if closes else tuple(dict.fromkeys(
        _without_marks(rest[parts[0][0]:end]) for _start, end in parts[:3]))  # fmt: skip
    if not titles[0] or (not closes and (_JOURNAL_ALONE.search(titles[0])
                                         or _VOLUME_NEXT.match(rest[parts[0][1]:]))):  # fmt: skip
        return None
    conference = not closes and _before_conference(rest, parts)
    first = _first_before_year(authors, quoted=False, conference=conference)
    if first is None:
        return None
    names, commas = _listed(authors)
    one = _authors_stop(authors + ".")[0] in (None, len(authors) + 1)
    people = first.plain and one and _people_after(names[first.names:], commas[first.names:])
    # With a stop inside the authors, what follows the year may be a meeting's place, "Rigor.
    # 2014. Tokyo. In Proceedings ...", "Rio de Janeiro, Brazil" or "Salt Lake City, Utah, USA".
    title = titles[0].split()
    place = not one and not titles[0].endswith(("?", "!")) and (
        len(title) < 5 or ("," in titles[0] and not any(word[0].islower() for word in title)))
    if not people and (not conference or place):
        return None
    return _Styled(first.family, titles, found.end() + parts[0][0], year)


def _by_its_end(text: str) -> _Styled | None:
    """An article that ends with its volume, its pages and its year in brackets, its authors
    read by one of the three styles that give that end (`closing_year.read`), with a title
    and a journal apart before it, the journal not "In" a book's name; or None."""
    end = closing_year.read(text)
    if end is None:
        return None
    body = text[end.title:end.journal]
    parts = _parts(body)
    if len(parts) < 2 or _IN_A_NAME.match(body) or any(
            _IN_A_BOOK.match(body, start) for start, _end in parts[1:]):  # fmt: skip
        return None
    # A title in quotation marks is read by them (`_cited_by_parts`).
    if body.lstrip()[:1] in _QUOTES or body.lstrip().startswith(tuple(_MARKS)):
        return None
    titles = tuple(dict.fromkeys(
        _without_marks(body[parts[0][0]:stop]) for _start, stop in parts[:3]))  # fmt: skip
    if not closing_year.a_title(end, titles[0], body[parts[0][1]:].strip()):
        return None
    return _Styled(end.family, titles, end.title + parts[0][0], end.year)


def _after_a_colon(text: str) -> _Styled | None:
    """An article whose authors end at a colon and whose year stands before its volume, as BMC's
    journals print it, "Story M, French S: The role of schools. Future Child 2006,
    16:109-142.", with a title and a journal apart between them; or None. With its issue too,
    "22(1):15-23", by which it was sorted already (Basile, 2026-12-01)."""
    authors = volume_colon.people(text, colon=True)
    end = volume_colon.end(text, year=True)
    if authors is None or end is None:
        return None
    titles = _apart(text, authors.end, end)
    return titles and _Styled(authors.family, titles, authors.end, end.year)


def _after_a_journal_s_stop(text: str) -> _Styled | None:
    """An article as Cureus prints it, "Bennell KL, Hunter DJ: Platelet-rich plasma for the
    hip. Curr Rheumatol Rep. 2017, 19:24. 10.1007/s11926-017-0652-x": BMC's style with a stop
    after the journal and, often, a DOI after the pages (`volume_colon.as_before_a_stop`), read
    as BMC's is; or None (Basile, 2026-12-02)."""
    plain = volume_colon.as_before_a_stop(text)
    return _after_a_colon(plain) if plain is not None else None


def _by_a_year_after_its_volume(text: str) -> _Styled | None:
    """An article in Elsevier's numbered style, "D. Stanley, L.J. Mason, et al., Translocation of
    bacteria, Nat. Med. 22 (2016) 1277-1284.", its people, its title and its journal read by a
    closed grammar (`volume_year.read`); or None. Each title it may be is given, to each end
    the title may have, the likeliest first (`_titles_to`; Basile, 2026-12-02)."""
    read = volume_year.read(text)
    if read is None:
        return None
    bodies = [text[read.start:end] for end in read.ends]
    titles = [title for body in bodies for title in _titles_to(body)]
    titles = [title for title in dict.fromkeys(titles) if title]
    # A title is held to a journal only where no end of the title gives it whole.
    whole = {title for body in bodies for title in _titles_to(body, second=False)}
    journals = tuple((title, words) for body in bodies for title, words in _before_a_stop(body)
                     if title not in whole)  # fmt: skip
    if not titles:
        return None
    return _Styled(read.family, tuple(titles), read.start, read.year, journals)


def _titles_to(body: str, second: bool = True) -> list[str]:
    """Each title `body` may be, what stands between the people and one end of the title in
    Elsevier's style: a main title that ends in "?" or "!", as in every style; then `body`
    whole, as printed, since a stop inside it ends no title, "resistance of E. coli isolates"
    (round 2 of #941) or "... of things. Part II"; then, as a second title only, which a work
    found may bear and which is not the one written or searched, the part before a stop where
    that may be the title and what follows the first word of a journal with a comma in its
    name, "Bonds of things in leaves. Plant" before ", Cell & Environment" (Basile, 2026-12-03,
    round 4: "Whole title first"). A work is taken by that one only in a journal whose name
    opens with those words (`Cited.journals`, round 5): "Part I" of a series is not the work
    of an entry that ends "Part II". With `second` false, the titles before it alone."""
    parts = _parts(body)
    upto = [(part, _without_marks(body[parts[0][0]:part[1]])) for part in parts[:3]]
    return [
        *(title for part, title in upto if _main_titles(body, [part])),
        _without_marks(body),
        *(title for title, _words in _before_a_stop(body) if second),
    ]


def _before_a_stop(body: str) -> list[tuple[str, str]]:
    """Each part of `body` before a stop that may be the title (`_before_a_journal_s_words`),
    with the words after the stop, which then open the journal's name."""
    parts = _parts(body)
    return [(_without_marks(body[parts[0][0]:stop]), body[stop:].strip(" ."))
            for _start, stop in parts[:3] if _before_a_journal_s_words(body, stop)]


def _in_its_journal(said: Cited, title: str, work: dict[str, Any]) -> bool:
    """Whether `work` may be the entry's by `title`, one of its titles: any may, but one held
    to a journal (`Cited.journals`), which is the work's only where the work's journal opens
    with the words given, whole words, "Plant" of "Plant, Cell & Environment" and not of
    "Planta"."""
    held = [fold(words).split() for one, words in said.journals if one == title]
    if not held:
        return True
    container = work.get("container")
    named = fold(container if isinstance(container, str) else "").split()
    return any(words and named[:len(words)] == words for words in held)


#: A word of three small letters or more and the stop after it, which ends no initial, "S.",
#: and no short form of two letters, "sp." or "E."; one of three, "spp." or "ser.", it may be.
_A_WORD_AND_ITS_STOP = re.compile(
    r"(?<![^\W\d_])"
    r"[a-z\u00df-\u00f6\u00f8-\u00ff]{3,}\.$"
)


def _before_a_journal_s_words(body: str, stop: int) -> bool:
    """Whether the stop that ends `body[:stop]` may end a title there: a word of three small
    letters or more stands before it, and what follows to the end of `body` is a journal's
    words and nothing else (`volume_year.names_a_journal`). It may as well be a part of the
    title, "... of things. Part II" or "enterica ser. Typhimurium"."""
    rest = body[stop:].lstrip(" .")
    return (stop < len(body) and bool(rest) and volume_year.names_a_journal(rest)
            and _A_WORD_AND_ITS_STOP.search(body[:stop].rstrip(" .") + ".") is not None)


def _apart(
    text: str, start: int, end: volume_colon.End, capitals: bool = False
) -> tuple[str, ...] | None:
    """Each title the title from `start` may be, as `Cited.titles`, where one stop stands between
    it and a journal that ends at `end` (`volume_colon.ends_a_title`), after a main title that
    ends in "?" or "!" or not; with `capitals`, a title in capitals too; or None."""
    body = text[start:end.journal]
    parts = _parts(body)
    if len(parts) not in (2, 3) or "[" in body or _IN_A_NAME.match(body):
        return None
    title, journal = body[:parts[-2][1]], body[parts[-2][1]:].strip()
    if not _main_titles(body, parts[:-2]) or not volume_colon.ends_a_title(title):
        return None
    if not volume_colon.a_journal(end, journal, body[parts[0][1]:].strip()):
        return None
    titles = tuple(dict.fromkeys(
        _without_marks(body[parts[0][0]:stop]) for _start, stop in parts[:3]))  # fmt: skip
    read = volume_colon.a_title(titles[0])
    if capitals:
        read = (read or volume_colon.in_capitals(titles[0])) and not volume_colon.a_part(journal)
    return titles if read else None


def _main_titles(body: str, parts: list[tuple[int, int]]) -> bool:
    """Whether each of `parts` of `body` ends as a main title before a subtitle may, in "?" or
    "!"."""
    return all(body[stop - 1] in "?!" for _start, stop in parts)


def _by_volume_and_pages(text: str) -> bool:
    """Whether `text` ends with a volume, a colon and its pages, and opens with its authors, all
    read, its year and its title by one of three shapes (Basile, 2026-12-01): authors up to a
    colon (`_after_a_colon`), a year in brackets after them, or a year with no brackets
    (`_with_bare_year`). The title and the first author of the last two are read by what reads
    them of an entry sorted by another mark."""
    if _after_a_colon(text) is not None:
        return True
    end = volume_colon.end(text, year=False)
    if end is None:
        return False
    authors = volume_colon.people(text, colon=False)
    if authors is not None:
        return _read_after_a_bracket(text, authors, end)
    styled = _with_bare_year(text)
    if styled is None or volume_colon.a_body(
            text[: text.index(str(styled.year))], styled.family):  # fmt: skip
        return False
    if text[styled.start - 1: styled.start] not in ("'", "\u2018", "`", '"', "\u201c"):
        return _apart(text, styled.start, end) is not None
    title = styled.titles[0]
    journal = text[text.index(title, styled.start) + len(title): end.journal]
    journal = journal.lstrip(" .,?!'\"\u2019\u201d").strip()
    return volume_colon.a_journal(end, journal, journal)


def _by_volume_and_a_comma(text: str) -> bool:
    """Whether `text` ends with a volume, a comma, a first and a last page, "Psychological Science
    15, 661-667.", and opens with its authors, all read, its year in brackets and its title, one
    stop between that and the journal (Basile, 2026-12-01). Its title and its first author are
    read by what reads them of an entry sorted by another mark."""
    end = volume_colon.end(text, year=False, comma=True)
    authors = volume_colon.people_both_ways(text) if end is not None else None
    return authors is not None and _read_after_a_bracket(text, authors, end, capitals=True)


def _read_after_a_bracket(
    text: str, authors: volume_colon.People, end: volume_colon.End, capitals: bool = False
) -> bool:
    """Whether `authors`, up to a year in brackets, are those `_first_family` reads, with a title
    and a journal apart between them and `end`; a title in capitals too, with `capitals`."""
    bracketed = _bracket_year(text)
    return (bracketed is not None
            and _first_family(text[: bracketed.start()]) == authors.family
            and _apart(text, authors.end, end, capitals) is not None)  # fmt: skip


def _in_abnt(text: str) -> _Styled | None:
    """An article in ABNT's style, its people and its end read by a closed grammar
    (`abnt.read`), with a title and a journal apart between them; or None."""
    end = abnt.read(text)
    if end is None:
        return None
    body = text[end.title:end.journal]
    parts = _parts(body)
    # A title in quotation marks is read by them (`_cited_by_parts`).
    if len(parts) < 2 or body[:1] in _QUOTES or body.startswith(tuple(_MARKS)):
        return None
    titles = tuple(dict.fromkeys(
        _without_marks(body[parts[0][0]:stop]) for _start, stop in parts[:3]))  # fmt: skip
    if not abnt.a_title([body[start:stop] for start, stop in parts]):
        return None
    return _Styled(end.family, titles, end.title + parts[0][0], end.year)


def _styled(text: str) -> _Styled | None:
    """The entry `text` read by the closed form of IEEE's style, of those whose year stands
    before the title with no brackets, of those that end with their volume, pages and year, or
    of those whose authors a colon ends, with a stop after the journal or not, of ABNT's, or of
    Elsevier's numbered one, or None. Strict (Basile, 2026-11-30): what is in no such form is
    read as before (`_cited_by_parts`)."""
    return (_in_ieee(text) or _with_bare_year(text) or _by_its_end(text)
            or _after_a_colon(text) or _in_abnt(text) or _after_a_journal_s_stop(text)
            or _by_a_year_after_its_volume(text))  # fmt: skip


def cited(text: str) -> Cited | None:
    """What the entry `text` is looked up by, or None where it has no title to read."""
    styled = _styled(text)
    if styled is None:
        return _cited_by_parts(text)
    return Cited(styled.titles[0], styled.family, styled.year, styled.titles, fold(text),
                 styled.journals)  # fmt: skip


def _cited_by_parts(text: str) -> Cited | None:
    """`cited` by the parts between an entry's stops, where it is in no closed form."""
    bracketed = _bracket_year(text)
    if bracketed is not None:
        authors, start, year = text[: bracketed.start()], bracketed.end(), int(bracketed.group(1))
    else:
        end, year = _authors_stop(text)
        if end is None:
            return None
        authors, start = text[:end], end
    parts = [(max(s, start), e) for s, e in _parts(text) if e > start]
    parts = [(s + len(text[s:e]) - len(text[s:e].lstrip()), e) for s, e in parts
             if text[s:e].strip()]  # fmt: skip
    if not parts:
        return None
    rest = text[parts[0][0]:]
    close = _closing(rest)
    if close:
        title = rest[1:close].strip(" ,.")
        after = parts[0][0] + close + 1
    else:
        title = _without_marks(text[parts[0][0]:parts[0][1]])
        after = parts[0][1]
    if not title:
        return None
    titles = tuple(dict.fromkeys(
        [title] + [_without_marks(text[parts[0][0]:parts[j][1]])
                   for j in range(1, min(3, len(parts)))]
    ))  # fmt: skip
    if year is None:
        later = _ACCESS.sub(" ", _URL.sub(" ", text[after:]))
        found = _A_YEAR.search(later)
        year = int(found.group(1)) if found else None
    return Cited(title, _first_family(authors), year, titles, fold(text))


# ------------------------------------------------------------------------- the match


def fold(text: str) -> str:
    """`text` with its tags, case, accents and punctuation folded away, each run of what is
    not a letter or a digit one space: "Børte" and "borte" are one, and so are "Children's"
    and "Children’s", both "children s"."""
    from manuscript_guard.gates.authors import LETTERS
    from manuscript_guard.gates.lookups import _TAGS

    text = unescaped(_TAGS.sub(" ", text))
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    text = "".join(c for c in text.translate(LETTERS) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text))


#: Where a title's word may be cut at a line's end, "nephropa- thy", before a letter: a small one
#: where it is (`_with_words_joined`).
_CUT = re.compile(r"(?<=[^\W\d_])[-\u2010\u00ad]\s+(?=[^\W\d_])")


def _with_words_joined(title: str) -> re.Pattern[str] | None:
    """`title` folded, each place a word may be cut at a line's end the one word or two, whatever
    the others are: "Structure- immunogenicity of sen- sitive assays" is "structure
    immunogenicity of sensitive assays" too, and it is never only the words joined, since nothing
    in the text tells a cut from a compound (Basile, 2026-12-01). None where no word may be cut."""
    title = unicodedata.normalize("NFKC", title)
    parts, start = [], 0
    for cut in _CUT.finditer(title):
        if title[cut.end()].islower():
            parts.append(title[start:cut.start()])
            start = cut.end()
    if not parts:
        return None
    return re.compile(" ?".join(re.escape(fold(part)) for part in (*parts, title[start:])))


def near_exact(said: Cited, work: dict[str, Any], joined: bool = True) -> bool:
    """Whether Crossref's `work` is the entry read as `said`: the same title, the same first
    author's family name, and the same year where the entry gives one; with `joined` false, the
    title as printed alone, a word cut at a line's end not joined."""
    return (_same_title(said, work, joined) and _same_first_author(said, work)
            and _same_year(said, work))  # fmt: skip


def _taken(said: Cited, works: list[tuple[Any, dict[str, Any]]]) -> list[Any]:
    """Of `works`, each a value and the work it is kept for, those near-exact to `said`, but for
    one whose title is a reading of the entry's only with a word cut at a line's end joined where
    another's is that reading as printed: a word joined makes no second work of one main took,
    which would leave neither taken (round 1 of #933). One that is another reading joined, the
    whole title where the other is its first sentence, stays, and neither is taken (round 2)."""
    near = [(kept, work) for kept, work in works if near_exact(said, work)]
    printed = {at for _kept, work in near for at in _readings(said, work, False)}
    return [kept for kept, work in near
            if _readings(said, work, False) or not _readings(said, work, True) <= printed]


def _same_title(said: Cited, work: dict[str, Any], joined: bool = True) -> bool:
    """Whether one of the entry's readings is the work's title (`_readings`)."""
    return bool(_readings(said, work, joined))


def _readings(said: Cited, work: dict[str, Any], joined: bool = True) -> set[int]:
    """The work's title, or its title and subtitle, one of the entry's, folded, without the
    flag a registry puts before a retracted or withdrawn work's title, "RETRACTED:", as
    `gates.searched` takes it off (round 1 of #650): the works most worth finding. A word cut
    at a line's end is the word joined too (`_with_words_joined`)."""
    from manuscript_guard.gates.searched import _FLAG

    whole = ": ".join(t for t in (work.get("title"), work.get("subtitle")) if t)
    titles = {fold(_FLAG.sub("", t)) for t in (whole, work.get("title"),
                                               work.get("original_title")) if t}  # fmt: skip
    found = set()
    for at, title in enumerate(said.titles):
        spelt = _with_words_joined(title) if joined else None
        if (fold(title) and fold(title) in titles or spelt and any(
                spelt.fullmatch(one) for one in titles)) and _in_its_journal(said, title, work):
            found.add(at)
    return found


def _same_first_author(said: Cited, work: dict[str, Any]) -> bool:
    """The family name of the first person the work lists the first author's the entry is
    read to give (`cited`), folded: where the entry opens with a given name, "K. L. Ross.",
    its opening is no family name (round 1 of #650). A work that lists a group first, or no
    one, is none, and so is an entry whose first author was not read."""
    people = [p for p in work.get("authors") or [] if isinstance(p, dict)]
    family = fold(people[0].get("family", "")) if people else ""
    return bool(family) and family == fold(said.family)


def _same_year(said: Cited, work: dict[str, Any]) -> bool:
    """One of the work's years the entry's, where the entry gives one."""
    return said.year is None or said.year in set((work.get("years") or {}).values())


def matches(said: Cited, answer: dict[str, Any]) -> tuple[str, ...]:
    """The DOI of each work of Crossref's search `answer` that is the entry's, each once."""
    from manuscript_guard.gates import searched

    works = []
    for item in answer.get("candidates") or []:
        if not isinstance(item, dict) or not isinstance(item.get("doi"), str):
            continue
        if searched._a_work(searched._crossref(item), said.title):
            works.append((item["doi"], item))
    return tuple(dict.fromkeys(_taken(said, works)))


def _uninverted(author: Any) -> Any:
    """One of OpenAlex's authors as its record gives it, or, where its one name holds a comma,
    by the family name before it, "Han, Xu" or "van der Berg, Jan". After several capitalised
    words, "Xu Han, PhD" or "Garcia Lopez, Maria", what follows may be a degree, and is kept as
    no given name: the self-citation count then counts the author for nobody."""
    if not isinstance(author, dict) or "group" in author:
        return author
    whole = f"{author.get('given', '')} {author.get('family', '')}".strip()
    before, comma, after = (part.strip() for part in whole.partition(","))
    if not comma or not before:
        return author
    alone = sum(word[0].isupper() for word in before.split()) < 2
    return {**author, "family": before, "given": after if alone else ""}


def _by_the_name_read(said: Cited, authors: list[Any]) -> list[Any]:
    """`authors` for the match alone: the first by the family name read, where the whole name
    OpenAlex gives, given names first, ends with it, "Jan van der Berg", each folded."""
    first = authors[0] if authors and isinstance(authors[0], dict) else {}
    whole = fold(f"{first.get('given', '')} {first.get('family', '')}").split()
    family = fold(said.family).split()
    if family and whole[-len(family):] == family:
        return [{**first, "family": said.family}, *authors[1:]]
    return authors


def openalex_matches(said: Cited, answer: dict[str, Any]) -> list[dict[str, Any]]:
    """Each work of OpenAlex's search `answer` that is the entry's, its one year held as
    Crossref's years are. Its authors are OpenAlex's (`_uninverted`), not the entry's."""
    from manuscript_guard.gates import searched

    works = []
    for item in answer.get("candidates") or []:
        if not isinstance(item, dict):
            continue
        listed = item.get("authors")
        authors = [_uninverted(one) for one in listed] if isinstance(listed, list) else []
        work = {**item, "years": {"published": item.get("year")},
                "authors": _by_the_name_read(said, authors)}  # fmt: skip
        if searched._a_work(searched._openalex(item), said.title):
            works.append(({**item, "authors": authors}, work))
    return _taken(said, works)


# ------------------------------------------------------------------------ the search


@dataclass(frozen=True)
class Searched:
    """One entry with no DOI and no PMID: its kind, what it is looked up by, and what came
    of it; `path` is the census's."""

    path: Path
    entry: Any
    sorted: Sorted
    cited: Cited | None = None
    #: What was asked of Crossref, or would be; "" where nothing was to be.
    asked: str = ""
    #: "asked", "kept" (the cache), or "" where nothing was sent.
    came: str = ""
    #: The DOI of each near-exact work Crossref has, or, where it has none, OpenAlex.
    dois: tuple[str, ...] = ()
    #: Why an article or a book was not looked up, where it was not.
    unsearched: str = ""
    #: Why Crossref gave no answer, where it gave none.
    unanswered: str = ""
    #: What OpenAlex came to, for a conference paper Crossref answered it does not have:
    #: `ANSWERED`, `SPENT` or why it did not answer; "" where it was not to be asked.
    openalex: str = ""
    #: The near-exact works OpenAlex has with no DOI, where none it has gives one.
    undoied: tuple[dict[str, Any], ...] = ()

    @property
    def doi(self) -> str | None:
        return self.dois[0] if len(self.dois) == 1 else None

    @property
    def registry(self) -> str:
        """Who has the works that match."""
        return "OpenAlex" if self.openalex else "Crossref"


def _text(entry: Any, style: str) -> str:
    """An entry as it is sorted: its number, its marks of emphasis and its TeX off. A number
    printed alone before a capital, "12 Swerdlow SH", is its number too, as
    `references.census_of_printed` reads one."""
    from manuscript_guard.auditing.reader import excerpt
    from manuscript_guard.auditing.references import BY_PLACE, KEYED
    from manuscript_guard.lookup.unidentified import plain

    text = " ".join(entry.text.split())
    if entry.number is not None and style != BY_PLACE:
        text = re.sub(r"^(?:\\?[\[(]?\d{1,4}\\?[\].)]|\d{1,3}(?=\s+[^\W\d_a-z]))\s+", "", text,
                      count=1)  # fmt: skip
    if style == KEYED:
        # A tie is a space, and "--" a dash, as TeX prints them.
        text = plain(re.sub(r"\\newblock\b", " ", text)).replace("~", " ").replace("--", "-")
    return " ".join(excerpt(text).split())


def unasked(census: Any) -> list[Searched]:
    """Each entry of `census` with no DOI and no PMID, sorted and read, nothing asked. A list
    whose entries are not told apart has none: each of its "entries" is an identifier."""
    from manuscript_guard.auditing.references import UNTOLD, without_identifier
    from manuscript_guard.gates.searched import unsearchable

    if getattr(census, "note", "") or census.style == UNTOLD:
        # No list was read, or its "entries" are identifiers.
        return []
    found = []
    for entry in census.entries:
        if not without_identifier(entry):
            continue
        text = _text(entry, census.style)
        kind = sort(text)
        said = cited(text) if kind.kind in SEARCHED else None
        why = ""
        if kind.kind in SEARCHED:
            why = say("its title could not be read") if said is None else unsearchable(
                {"title": said.title})  # fmt: skip
        found.append(Searched(census.path, entry, kind, said, unsearched=why))
    return found


def _wanted(said: Cited) -> dict[str, Any]:
    joined, _cuts = _joined_title(said.title)
    return {"title": said.title, "family": said.family, "year": said.year,
            **({"joined": joined} if joined != said.title else {})}  # fmt: skip


def _joined_title(title: str) -> tuple[str, tuple[str, ...]]:
    """`title` with each word cut at a line's end before a small letter joined (`_CUT`),
    "nephropa- thy" as "nephropathy", and each such cut as printed; `title` and none where it
    holds none. Crossref is asked by the words of both readings, since nothing in the text tells
    a cut from a compound broken at its own hyphen (Basile, 2026-12-15)."""
    pieces, cuts, start = [], [], 0
    for cut in _CUT.finditer(title):
        if not title[cut.end()].islower():
            continue
        before = re.search(r"\S*$", title[:cut.start()]).group(0)
        after = re.match(r"\S*", title[cut.end():]).group(0)
        cuts.append(f"{before}{title[cut.start():cut.end()]}{after}")
        pieces.append(title[start:cut.start()])
        start = cut.end()
    return "".join([*pieces, title[start:]]), tuple(cuts)


def _kept_name(said: Cited) -> str:
    digest = hashlib.sha256(json.dumps(_wanted(said), sort_keys=True).encode()).hexdigest()
    return f"title_{digest[:24]}.json"


def asked_said(said: Cited, kind: str = ARTICLE) -> str:
    """What is asked of Crossref for an entry, and of OpenAlex for what is or may be a conference
    paper (`CONFERENCES`), as the report says it."""
    _joined, cuts = _joined_title(said.title)
    return say(
        'Crossref for the title "{title}" (searched as printed and with {cuts} joined, where a '
        "line's end may have cut a word){author}{year}{also}" if cuts else
        'Crossref for the title "{title}"{author}{year}{also}',
        title=said.title, cuts=[f'"{cut}"' for cut in cuts],
        author=say(", first author {family}", family=said.family) if said.family else "",
        year=f", {said.year}" if said.year else "",
        also=say(", and OpenAlex for the title where Crossref has none") if kind in CONFERENCES
        else "",
    )  # fmt: skip


def search(
    censuses: list[Any], ask: Any, where: Any, *, cache: Path | None, dry_run: bool,
    credentials: Any,
) -> list[Searched]:  # fmt: skip
    """Each entry with no DOI and no PMID, sorted, and each article and book looked up in
    Crossref by its title (`lookup.unidentified.crossref`), or with `dry_run` only what
    would be asked; and what is or may be a conference paper (`CONFERENCES`) that Crossref does
    not have, in OpenAlex (`lookup.unidentified.openalex`). A record is read from and written
    to `cache` only."""
    from manuscript_guard.auditing.references import _read_kept
    from manuscript_guard.lookup import unidentified
    from manuscript_guard.lookup.sources import UNRESOLVABLE

    found: list[Searched] = []
    for census in censuses:
        for one in unasked(census):
            said = one.cited
            if one.sorted.kind not in SEARCHED or said is None or one.unsearched:
                found.append(one)
                continue
            one = replace(one, asked=asked_said(said, one.sorted.kind))
            if dry_run:
                found.append(one)
                continue
            wanted = _wanted(said)
            kept = cache / _kept_name(said) if cache is not None else None
            record = _read_kept(kept, wanted) if kept is not None and kept.exists() else None
            came = "kept"
            if record is None:
                came = "asked"
                record = {"identifiers": wanted, "sources": {
                    "crossref_search": unidentified.crossref(_query(said), ask, where)}}
                _keep(record, kept, credentials)
            answer = record["sources"].get("crossref_search") or {}
            if answer.get("status") == UNRESOLVABLE:
                found.append(replace(one, came=came,
                                     unanswered=str(answer.get("why") or "")
                                     or say("no reason given")))
                continue
            one = replace(one, came=came, dois=matches(said, answer))
            if one.sorted.kind in CONFERENCES and not one.dois:
                one = _in_openalex(one, record, kept, ask, where, credentials)
            found.append(one)
    return found


def _query(said: Cited) -> Any:
    from manuscript_guard.gates.searched import search_words
    from manuscript_guard.literature.names import Authors, Name
    from manuscript_guard.lookup import unidentified

    joined, _cuts = _joined_title(said.title)
    return unidentified.Query(
        said.title, tuple(search_words(said.title)),
        Authors((Name(family=said.family),) if said.family else ()), said.year,
        readings=(joined,) if joined != said.title else (),
    )  # fmt: skip


def _keep(record: dict[str, Any], kept: Path | None, credentials: Any) -> None:
    """Write `record` to `kept`, without an answer that did not come."""
    from manuscript_guard.lookup import run
    from manuscript_guard.lookup.sources import UNRESOLVABLE

    run._never_kept(record, credentials)
    if kept is None or any(answer.get("status") == UNRESOLVABLE
                           for answer in record["sources"].values()):  # fmt: skip
        return
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(record, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def _in_openalex(one: Searched, record: dict[str, Any], kept: Path | None, ask: Any, where: Any,
                 credentials: Any) -> Searched:  # fmt: skip
    """`one`, a conference paper Crossref does not have, asked of OpenAlex by its title's words,
    or read from the record kept."""
    from manuscript_guard.lookup import unidentified
    from manuscript_guard.lookup.sources import UNRESOLVABLE

    answer = record["sources"].get("openalex_search")
    if not isinstance(answer, dict):
        if not where.allowance.lets(bool(where.credentials.openalex_key)):
            return replace(one, openalex=SPENT)
        answer = unidentified.openalex(_query(one.cited), ask, where)
        if answer is None:
            # Asked, and refused: the allowance it had not told of, or too many at once.
            return replace(one, came="asked", openalex="HTTP 429")
        one = replace(one, came="asked")
        _keep({**record, "sources": {**record["sources"], "openalex_search": answer}}, kept,
              credentials)  # fmt: skip
    if answer.get("status") == UNRESOLVABLE:
        return replace(one, openalex=str(answer.get("why") or "") or say("no reason given"))
    works = openalex_matches(one.cited, answer)
    dois = tuple(dict.fromkeys(work["doi"] for work in works if work.get("doi")))
    return replace(one, openalex=ANSWERED, dois=dois,
                   undoied=() if dois else tuple(works))  # fmt: skip


def _asked_before(one: Searched) -> str:
    """What was asked that gave the DOI asked about, as the report says it."""
    if one.openalex:
        return say("Crossref for its title, which had none, then OpenAlex for its title, which "
                   "gave doi:{doi}", doi=one.doi)  # fmt: skip
    return say("Crossref for its title, which gave doi:{doi}", doi=one.doi)


def look_up_all(
    censuses: list[Any],
    *,
    dry_run: bool = False,
    cache: Path | None = None,
    transport: Any = None,
    services: Any = None,
    credentials: Any = None,
    today: Any = None,
    pacer: Any = None,
) -> tuple[list[Any], list[Searched]]:
    """What `--lookup` asks: each entry with a DOI or a PMID (`references.look_up`), and each
    article or book with neither looked up in Crossref by its title (`search`), the DOI of a
    near-exact match then asked about as an entry's own, through one transport and one
    pace. Returns what was asked of the registries, in the lists' order, the entries found
    by their title among it; and each entry with no DOI and no PMID, sorted."""
    from datetime import date

    from manuscript_guard.auditing import references
    from manuscript_guard.lookup import run, unidentified
    from manuscript_guard.lookup.http import default_transport

    services = services or run.Services()
    credentials = credentials or run.Credentials.from_environment(None)
    pacer = pacer or run.Pacer()
    looked = references.look_up(censuses, dry_run=dry_run, cache=cache, transport=transport,
                                services=services, credentials=credentials, today=today,
                                pacer=pacer)  # fmt: skip
    ask = run._asker(transport or default_transport, pacer, credentials)
    allowance = unidentified.Allowance()
    # OpenAlex's answers say what is left of its free daily allowance.
    ask = unidentified.listening(ask, allowance,
                                 urlsplit(services.openalex_search).hostname or "")  # fmt: skip
    where = unidentified.Where(
        esearch=services.esearch, esummary=services.pubmed, crossref=services.crossref_search,
        openalex=services.openalex_search, credentials=credentials, allowance=allowance,
    )  # fmt: skip
    titles = search(censuses, ask, where, cache=cache, dry_run=dry_run, credentials=credentials)
    asking = references._Asking(ask, services, credentials, today or date.today(), cache,
                                dry_run)  # fmt: skip
    for one in titles:
        if one.doi:
            entry = replace(one.entry, dois=(one.doi,))
            looked.append(references._looked_up(
                one.path, entry, asking, by_title=True,
                asked=_asked_before(one)))  # fmt: skip
        elif len(one.undoied) == 1:
            looked.append(references.looked_up_by_title(one.path, one.entry, one.undoied[0],
                                                        one.asked, one.came))  # fmt: skip
    # In the lists' order: a LaTeX paper's entries stand in several files, whose lines are
    # not one count.
    order = {(census.path, entry.path, entry.line, entry.label): (at, place)
             for at, census in enumerate(censuses)
             for place, entry in enumerate(census.entries)}  # fmt: skip
    looked.sort(key=lambda one: order.get((one.path, one.entry.path, one.entry.line,
                                           one.entry.label), (len(censuses), 0)))  # fmt: skip
    return looked, titles


# ------------------------------------------------------------------------ what is said


def outcome(one: Searched, looked_up: bool) -> str:
    """What the entry comes to: found, to check by hand, no DOI expected, or not yet looked
    up (no `--lookup`, or a dry run)."""
    found = reason(one, looked_up)
    return TO_CHECK if found in REASONS else found


def reason(one: Searched, looked_up: bool) -> str:
    """`outcome`, with why an entry is to be checked by hand said as it is (`REASONS`): not
    sorted, its title not looked up, Crossref not answering, more than one work of its title,
    or none (round 1 of #650: all five were "no DOI or PMID found")."""
    kind = one.sorted.kind
    if kind in NO_DOI_EXPECTED:
        return EXPECTED
    if kind not in SEARCHED:
        return UNSORTED
    if one.unsearched:
        return UNSEARCHED
    if not looked_up or not one.came:
        return PENDING
    if one.unanswered:
        return UNANSWERED
    if one.doi:
        return FOUND
    if len(one.undoied) == 1:
        return FOUND_WITH_NO_DOI
    return AMBIGUOUS if one.dois or one.undoied else NOT_FOUND


def without_identifier(report: Any) -> list[Searched]:
    """Each entry with no DOI and no PMID of `report`'s lists: as `--lookup` left them, or,
    without it, sorted and read with nothing asked (`unasked`)."""
    if report.lookups is not None and getattr(report, "titles", None) is not None:
        return list(report.titles)
    return [one for census in report.references for one in unasked(census)]


def said(one: Searched, looked_up: bool, *, unreached: bool = False) -> str:
    """What the report says of one entry with no DOI and no PMID, plainly; `unreached` where
    --lookup was given and reached no registry, with nothing from the lookup cache
    (`lookup.http.Watch.offline`). What is said of an entry to check by hand (`REASONS`) is a
    finding's too, and is made with `say`; the rest stands in the printed list alone."""
    kind = one.sorted.kind
    noun = NOUN.get(kind, "")
    if kind in NO_DOI_EXPECTED:
        return f"no DOI expected: {noun} ({one.sorted.why})"
    if kind not in SEARCHED:
        return say("{why}: check it by hand", why=UNSORTED_SAID)
    if one.unsearched:
        return say("{kind} with no DOI given, not looked up by its title, as {why}: check it by "
                   "hand", kind=noun, why=one.unsearched)  # fmt: skip
    if not looked_up and unreached:
        return f"{noun}: not looked up by its title, no registry having been reached"
    if not looked_up:
        also = ", and in OpenAlex where Crossref has none," if kind in CONFERENCES else ""
        return (f"{noun}: looked up in Crossref{also} by its title only when the references are "
                "looked up (--lookup)")  # fmt: skip
    if not one.came:
        return f"{noun}: would ask {one.asked}"
    if one.unanswered:
        return say("{kind} with no DOI given; Crossref did not answer ({why}), so it was not "
                   "looked up by its title: check it by hand", kind=noun,
                   why=one.unanswered)  # fmt: skip
    if one.doi:
        return (f"{noun}, found by its title{' in OpenAlex' if one.openalex else ''}: DOI "
                f"{one.doi}, then looked up as the others")  # fmt: skip
    if len(one.undoied) == 1:
        return f"{noun}, found by its title in OpenAlex, which gives it no DOI"
    if one.dois:
        return say("{kind} with no DOI given; {registry} has {count} works of its title, first "
                   "author and year ({works}): check it by hand", kind=noun,
                   registry=one.registry, count=len(one.dois),
                   works=[f"doi:{doi}" for doi in one.dois])  # fmt: skip
    if one.undoied:
        return say("{kind} with no DOI given; OpenAlex has {count} works of its title, first "
                   "author and year, none with a DOI: check it by hand", kind=noun,
                   count=len(one.undoied))  # fmt: skip
    return say("{kind} with no DOI given, and none found by its title{where}: check it by hand",
               kind=noun, where=_where_none(one))  # fmt: skip


def _where_none(one: Searched) -> str:
    """Where a conference paper was not found, and what that is worth: no word against it
    (Basile, 2026-11-30)."""
    if one.sorted.kind not in CONFERENCES:
        return ""
    if one.openalex == ANSWERED:
        return say(" in Crossref or OpenAlex, which do not hold every conference's proceedings")
    if one.openalex == SPENT:
        return say(" in Crossref, which does not hold every conference's proceedings; OpenAlex was "
                   "not asked: its free daily allowance is spent, or it refused an earlier search "
                   "(HTTP 429)")  # fmt: skip
    return say(" in Crossref, which does not hold every conference's proceedings; OpenAlex did not "
               "answer ({why})" if one.openalex else
               " in Crossref, which does not hold every conference's proceedings",
               why=one.openalex)  # fmt: skip


__all__ = ["AMBIGUOUS", "ARTICLE", "BOOK", "CHAPTER", "CODES", "CONFERENCE", "EXPECTED", "FOUND",
           "FOUND_WITH_NO_DOI",
           "LEGAL", "NOT_FOUND", "NO_DOI_EXPECTED", "OTHER", "PENDING", "REASONS", "SEARCHED",
           "TO_CHECK", "UNANSWERED", "UNSEARCHED", "UNSORTED", "UNSORTED_SAID", "VENUE", "WEB",
           "Cited", "Searched", "Sorted", "cited", "fold", "look_up_all", "matches",
           "near_exact", "outcome", "reason", "said", "search", "sort", "unasked",
           "without_identifier"]  # fmt: skip
