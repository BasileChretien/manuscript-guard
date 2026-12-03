"""An article whose entry ends with its volume, a colon and its pages, "Am J Physiol 284:
F1006-1013.", its year given before them (Basile, 2026-12-01). Three shapes give that end:

* the year in brackets after the authors, "Wang S, Hirschberg R (2003) BMP7 antagonizes ...",
  or APA's, "Ericsson, K.A., & Krampe, R.T. (1993). The role of ...";
* a colon after the authors and the year before the volume, as BMC's journals print it, "Story
  M, French S: The role of schools. Future Child 2006, 16:109-142.";
* a year with no brackets after the authors, read by `by_title._with_bare_year`.

A comma stands in the colon's place too, after the year in brackets and before a first and a last
page, "Klahr, D., & Nigam, M. (2004). The equivalence of ... Psychological Science 15, 661-667."
(`end`'s `comma`), where the people may be printed in both ways of one list, "Benjamini, Y., &
Hochberg Y.".

Cureus prints the second with a stop after the journal and a DOI after the pages, "Curr
Rheumatol Rep. 2017, 19:24. 10.1007/s11926-017-0652-x" (`as_before_a_stop`; Basile, 2026-12-02).

In the first two all the authors are people by their family name and initials, read to the last
by a closed grammar: a body, a group, a law and an entry with no author open with no such list.
What stands before the volume is a journal's name by no word that a book's part, a law, a verse,
a ratio or a time of day gives (`a_journal`), and the volume is no year; and the title and the
journal have one full stop between them, and no other (`ends_a_title`).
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
_BARE = rf"{_CAPITAL}(?:-?{_CAPITAL}){{0,2}}(?![\w'\u2019-])"
_PERSON = rf"{_FAMILY}\s{_BARE}"
_INVERTED = rf"{_FAMILY},\s(?:{_INITIALS}|{_BARE})"
_ET_AL = r"(?:,?\s+et\s+al\.?)?"


def _list(person: str) -> str:
    """People, each a `person`, the last after "&" or "and" or not, and "et al."."""
    first = person.replace(_FAMILY, f"(?P<family>{_FAMILY})", 1)
    return rf"{first}(?:,\s{person})*(?:,?\s(?:&|and)\s{person})?{_ET_AL}"


#: What ends the authors: the year in brackets, or a colon and a title that opens with a capital
#: or a digit, so that "Vitamin D: an overview" opens with none.
_BEFORE_YEAR = rf"\s\((?P<year>{_YEAR})[a-z]?\)[.,]?\s+(?=[^\W_])"
_BEFORE_TITLE = rf":\s(?={_CAPITAL}|\d)"
_BRACKETED: tuple[re.Pattern[str], ...] = (
    re.compile(_list(_PERSON) + _BEFORE_YEAR),
    re.compile(_list(_INVERTED) + _BEFORE_YEAR),
)
#: People printed in both ways in one list, the first inverted: "Anderson, J.R., Corbett A.T., &
#: Pelletier R.".
_EITHER_WAY = rf"{_FAMILY},?\s(?:{_INITIALS}|{_BARE}\.?)"
_BOTH_WAYS = re.compile(
    rf"(?P<family>{_FAMILY}),\s(?:{_INITIALS}|{_BARE})(?:,\s{_EITHER_WAY})*"
    rf"(?:,?\s(?:&|and)\s{_EITHER_WAY})?{_ET_AL}{_BEFORE_YEAR}"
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
    r"Title|Act|Level|Table|Figure|Category|Jr|Sr)\b"
)
#: A state's initials, which a body's name ends with, "Diabetes UK" or "Statistics NZ".
_OF_A_STATE = frozenset({"UK", "GB", "US", "USA", "EU", "UN", "NZ"})
#: Each person of a list, by whether a comma stands before their initials.
_EACH = tuple(re.compile(rf"(?P<family>{_FAMILY}){comma}\s(?P<initials>{_INITIALS}|{_BARE})")
              for comma in ("", ","))  # fmt: skip

_EITHER = re.compile(rf"(?P<family>{_FAMILY}),?\s(?P<initials>{_INITIALS}|{_BARE}\.?)")

#: The end: the journal's last word, a volume that is no year, its issue where it is given, a
#: colon and the pages or the article's number; and, after a colon's authors, the year before it.
_WORD = r"(?<![\w'\u2019-])(?P<word>[^\W\d_][^\W_]*(?:['\u2019-][^\W_]+)*)[.)]?"
_ISSUE = (r"(?:\s?\([\w./ \u2013-]{1,15}\)|\.\d{1,2}(?:[-\u2013]\d{1,2})?|\sSuppl\.?(?:\s\d{1,2})?|"
          r",\sno\.\s\d{1,3}(?:[-\u2013]\d{1,3})?)?")  # fmt: skip
#: One page that is a year is a standard's, "ISO 9001:2008".
_PAGES = (rf"(?P<volume>(?!{_YEAR}(?!\d))\d{{1,4}}){_ISSUE}\s?:\s?(?!{_YEAR}\.?\s*$){_PAGE}"
          rf"(?:\s?[-\u2010-\u2013]\s?{_PAGE})?\.?\s*$")  # fmt: skip
_END = re.compile(rf"{_WORD}(?P<at>\s+){_PAGES}")
#: A volume, a comma, a first and a last page, which are not two years, "World War 2, 1939-1945"
#: or "1939-45".
_RANGE = (rf"(?P<volume>(?!{_YEAR}(?!\d))\d{{1,4}}),\s?"
          rf"(?!{_YEAR}\s?[-\u2010-\u2013]\s?(?:{_YEAR}|\d\d)\.?\s*$)"
          rf"{_PAGE}\s?[-\u2010-\u2013]\s?{_PAGE}\.?\s*$")  # fmt: skip
_COMMA_END = re.compile(rf"{_WORD}(?P<at>\s+){_RANGE}")
_YEAR_AND_END = re.compile(rf"{_WORD}(?P<at>\s+)(?P<year>{_YEAR}),\s{_PAGES}")
#: A DOI typed with no link, which a line's end may have cut in two: what follows the space is
#: its rest, and no address nor another identifier, "https://example.org/a" or "PMID:12345678".
_DOI = r"10\.\d{4,9}/\s?\S+(?:\s(?!\S*(?::|www\.))\S+)?"
#: A journal's stop before its year, and what follows to the entry's end, where no other stop
#: stands but the last and a DOI's own: "Rep. 2017, 19:24. 10.1007/s11926-017-0652-x". The DOI
#: may be its link.
_STOPPED = re.compile(
    rf"(?<=[^\W_])\.(?P<end>\s+{_YEAR},\s[^.]*\.?)(?:\s+(?:(?i:https?://(?:dx\.)?doi\.org/))?{_DOI})?\s*$"
)
#: A space before a stop, which a PDF leaves where a title's last word ends its line or its face.
_SPACED_STOP = re.compile(r"(?<=[^\W_]) \.(?= )")
#: A word that the numbers after it make no volume and pages of: a part of a book, of a law or of
#: a report, a standard, a patent, a month, a ratio, a score or a time of day, and a book of
#: scripture.
_NO_JOURNAL = re.compile(
    r"(?:chapters?|chap|ch|parts?|sections?|volumes?|vols?|tables?|figures?|fig|pages?|pp?|nos?|"
    r"edition|edn|session|titles?|articles?|arts?|codes?|regulations?|rules?|acts?|paragraphs?|"
    r"clauses?|patents?|books?|band|bd|tomes?|tomos?|teil|annex(?:es)?|appendix|appendices|issue|"
    r"number|lecture|module|unit|level|item|step|day|week|version|standard|"
    r"iso|iec|bs|din|astm|ansi|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"mon(?:day)?|tues?(?:day)?|wed(?:nesday)?|thurs?(?:day)?|"
    r"fri(?:day)?|sat(?:urday)?|sun(?:day)?|"
    r"randomi[sz](?:ation|ed)|allocation|mixtures?|mix|ratios?|proportions?|"
    r"scales?|dilutions?|diluted|odds|scores?|won|lost|about|approximately|"
    # In small letters: "Proc Natl Acad Sci U S A" and "Phys Rev A" are journals.
    r"(?-i:at|by|of|in|to|or|and|the|an?|from|on|for|with|per|is|was|times)|"
    r"genesis|exodus|leviticus|deuteronomy|joshua|judges|ruth|samuel|kings|chronicles|"
    r"ezra|nehemiah|esther|job|psalms?|proverbs|ecclesiastes|isaiah|jeremiah|lamentations|"
    r"ezekiel|daniel|hosea|joel|amos|obadiah|jonah|micah|nahum|habakkuk|zephaniah|haggai|"
    r"zechariah|malachi|matthew|mark|luke|john|acts|romans|corinthians|galatians|ephesians|"
    r"philippians|colossians|thessalonians|timothy|titus|philemon|hebrews|james|peter|jude|"
    r"revelation|songs|solomon|sirach|esdras|ecclesiasticus|wisdom|tobit|judith|baruch|maccabees|"
    r"qur['\u2019]?an|koran|surah?)",
    re.IGNORECASE,
)
#: A word besides that a number and a comma make no volume of: a report, a paper, a war, ages.
_NO_JOURNAL_BEFORE_A_COMMA = re.compile(
    r"(?:report|paper|memo(?:randum)?|monograph|leaflet|circular|war|centur(?:y|ies)|"
    r"grades?|ages?|aged|years?|months?|class|study|experiment|case|phase|stage|type|group|room)",
    re.IGNORECASE,
)
#: A journal that is a series of papers or reports, or a special issue, by a word anywhere in it.
_WORKING_PAPERS = re.compile(
    r"\b(?:Working|Discussion|Occasional) Papers?\b|\bSpecial Issue\b|\bReport\b|"
    r"\bTechnical Reports\b",
    re.IGNORECASE,
)
#: A journal's word, anywhere in a title in capitals, and a part of a journal that stands alone,
#: "Series B", after the journal's name.
_OF_A_JOURNAL = re.compile(
    r"\b(?:Journal|Annals|Archives|Bulletin|Letters|Proceedings|Quarterly|Reviews?|Transactions|"
    r"Acta|Revista|Revue|Zeitschrift)\b"
)
_ITS_PART = re.compile(r"(?:Series|Part|Section|Supplement)(?![\w-])|[A-Z]$")
#: A small word that joins a title's in capitals.
_JOINS = re.compile(r"\s(?:of|in|to|on|and|the|for|from|with|by|an?)\s")
#: What stands where a journal would and is none: a book of parts by many, a meeting, a patent, a
#: thesis or a law's publication.
_NOT_IN_ONE = re.compile(
    r"\b(?:Handbook|Encyclop\w+|Textbook|Treatise|Dictionary|Conferences?|Conf|Symposi(?:um|a)|"
    r"Symp|Workshops?|Congress|Meetings?|Patents?|Thesis|Diss|Dissertations?|Official Journal|OJ|"
    r"CFR|USC)\b|"
    r"\bFed(?:eral)?\.?\s+Reg|\bOff\.?\s+J\b"
)
#: A book of scripture in short, which a journal's last word may be too, "Physiol Rev", where it
#: is all that stands before its chapter and its verses.
_SCRIPTURE = re.compile(
    r"(?:(?:[1-3]|I{1,3}|St\.?)\s)?(?:Gen|Exod?|Lev|Num|Deut|Josh|Judg|Sam|Kgs|"
    r"Chr(?:on)?|Neh|Pss?|Prov|Eccl|Isa|Jer|"
    r"Lam|Ezek|Dan|Hos|Mic|Nah|Hab|Zeph|Hag|Zech|Mal|Matt?|Mt|Mk|Lk|Jn|Rom|Cor|Gal|Eph|Phil|Col|"
    r"Thess|Tim|Heb|Jas|Pet|Rev|Sir|Macc|Tob|Wis|Bar|Esd)\.?"
)
#: "In" a book's name: where a journal would open, or after a title's first part, where "In
#: vitro" opens a subtitle, and after a stop that ends no part, "Lee B, ed. In Records".
_IN = re.compile(r"[Ii]n:?\s")
_IN_A_NAME = re.compile(rf"(?:^|[.,]\s+)[Ii]n(?::|\s+(?:the\s+)?{_CAPITAL})")
#: Two sides, where a journal would stand.
_SIDES = re.compile(r"\bvs?\b")


#: A name that ends a title, and how the words of a journal's abbreviation end.
_A_NAME = re.compile(rf"{_CAPITAL}[a-z\u00df-\u00f6\u00f8-\u00ff]{{4,}}")
_SHORT = re.compile(
    r"(?:[chiprst]ol|sci|chem|phys|med|surg|commun|environ|eng|engl|appl|mater|natl|proc|rev|clin|"
    r"exp|immun|genet|lett|assoc|techn|trans|annu|intern|struct|theor|nat|syst|educ|psych)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class People:
    """The first author's family name, and where the authors end, with the year in brackets
    after them or the colon."""

    family: str
    end: int


def people(text: str, colon: bool) -> People | None:
    """The authors `text` opens with, up to a colon, or else to a year in brackets, where all
    are people by their family name and initials; or None."""
    for style, each in zip(_COLON if colon else _BRACKETED, _EACH, strict=False):
        found = style.match(text)
        if found is not None and all(map(_a_person, each.finditer(found.group()))):
            return People(found["family"], found.end())
    return None


def people_both_ways(text: str) -> People | None:
    """`people` up to a year in brackets, or where one list prints them in both ways, with a
    comma before their initials and without (`_BOTH_WAYS`)."""
    found = people(text, colon=False)
    if found is not None:
        return found
    both = _BOTH_WAYS.match(text)
    if both is None or not all(map(_a_person, _EITHER.finditer(both.group()))):
        return None
    return People(both["family"], both.end())


def _a_person(one: re.Match[str]) -> bool:
    """Whether a family name and its initials are a person's, and no body's: "Diabetes UK",
    "World Health Organization WHO", "WHO EUR" or "Example Study Group A"; nor is one letter a
    word of a family name, as in "Smith J A", whose initials stand apart."""
    family, initials = one["family"], re.sub(r"[\W_]", "", one["initials"])
    words = [word for word in family.split() if word[0].isupper()]
    if _NO_PERSON.search(family) or initials in _OF_A_STATE:
        return False
    own = "".join(word[0] for word in words)
    return not (len(words) > 1 and own == initials) and not any(map(str.isupper, words))


def a_body(authors: str, family: str) -> bool:
    """Whether `authors`, read up to a year with no brackets, whose first has the family name
    `family`, are a body's by a word of that name, or hold a state's initials: "Statistics NZ.
    2003." """
    return _NO_PERSON.search(family) is not None or any(
        word.strip(".,") in _OF_A_STATE for word in authors.split())  # fmt: skip


@dataclass(frozen=True)
class End:
    """Where the journal ends, before its volume or its year, its last word, and the year that
    stands before the volume, where one is asked for."""

    journal: int
    word: str
    year: int | None = None


def end(text: str, year: bool, comma: bool = False) -> End | None:
    """The end of `text`, with a year before its volume or not (`year`), or with a comma for its
    colon and a first and a last page (`comma`); or None."""
    found = (_COMMA_END if comma else _YEAR_AND_END if year else _END).search(text)
    if found is None:
        return None
    if comma and (_NO_JOURNAL_BEFORE_A_COMMA.fullmatch(found["word"])
                  or _WORKING_PAPERS.search(_its_journal(text, found.end("word")))):  # fmt: skip
        return None
    return End(found.start("at"), found["word"], int(found["year"]) if year else None)


#: What may end a title before a journal, a mark before a space (`by_title._apart`).
_TITLE_END = re.compile(r"[.?!](?=\s)")


def _its_journal(text: str, end: int) -> str:
    """What stands before `end` after the last full stop, "?" or "!" before a space, as one ends a
    title (`_TITLE_END`): the journal's name, and no title's word, "What should trials report? Cell"
    (round 2 of #942), nor a part of the journal's, "Yahoo!Answers" (round 3)."""
    ends = [found.end() for found in _TITLE_END.finditer(text, 0, end)]
    return text[ends[-1] if ends else 0 : end]


def as_before_a_stop(text: str) -> str | None:
    """`text` as BMC's journals print it, where it is as Cureus prints it: without the stop
    that ends its journal before the year, "Curr Rheumatol Rep. 2017, 19:24.", without the DOI
    after its pages, and without a space before a stop; or None where no such stop stands
    there. What it then is, is read as the other (`by_title._after_a_colon`)."""
    found = _STOPPED.search(text)
    if found is None:
        return None
    return _SPACED_STOP.sub(".", text[:found.start()] + found["end"])


def a_journal(found: End, journal: str, after: str) -> bool:
    """Whether `journal`, what stands before `found`, is a journal's name: it holds no stop, comma
    nor semicolon, opens with no word in small letters but "npj", and neither its last word nor a
    word of `after`, all that stands after the title's first part, is of what is no journal. So a
    journal after a comma, "PCC 6803, DNA Res", is none (reviews of #923)."""
    opens = journal.split()[0] if journal else ""
    if not opens or re.search(r"[.,;]", journal) or (opens.islower() and opens != "npj"):
        return False
    return (re.match(r"[^\W_]", journal) is not None and not _NO_JOURNAL.fullmatch(found.word)
            and _NOT_IN_ONE.search(after) is None and _IN_A_NAME.search(after) is None
            and _IN.match(journal) is None and _SIDES.search(journal) is None
            and _SCRIPTURE.fullmatch(journal) is None)  # fmt: skip


def ends_a_title(title: str) -> bool:
    """Whether the stop that ends `title`, the only full stop between it and a journal, is the
    title's: it is no full stop, or follows a word that opens with a small letter or a digit, or a
    name of five letters or more that ends as no journal's abbreviation does, "in Canada. Health
    Place". With `a_journal`, neither an initial's stop, "E. coli", nor an abbreviation's, "sp. PCC
    6803", nor a journal's, "Acta orthop. Scand.", is taken for it (reviews of #923)."""
    word = title.split()[-1].strip("([{'\"\u2018\u201c.)]}") if title.split() else ""
    if title.endswith(("?", "!")) or word[:1].islower() or word[:1].isdigit():
        return True
    return _A_NAME.fullmatch(word) is not None and not _SHORT.search(word)


def in_capitals(title: str) -> bool:
    """Whether `title` is one printed in capitals, "Effects of Direct Instruction and Discovery
    Learning": five words or more, one of them small (`_JOINS`), and no journal's word."""
    return (len(title.split()) > 4 and _JOINS.search(title) is not None
            and _A_JOURNAL.match(title) is None and _OF_A_JOURNAL.search(title) is None)


def a_part(journal: str) -> bool:
    """Whether `journal` is a part of one alone, "Series B", so that what stands before its stop is
    the journal's name and no title."""
    return _ITS_PART.match(journal) is not None


def a_title(title: str) -> bool:
    """Whether `title`, the part after the authors, is one and no journal's abbreviation: it has a
    word in small letters after its last comma, and opens with no journal's word, there too."""
    last = title.rpartition(",")[2].strip()
    return (_A_JOURNAL.match(title) is None and _A_JOURNAL.match(last) is None
            and _OF_A_TITLE.search(last) is not None)  # fmt: skip


__all__ = ["End", "People", "a_body", "a_journal", "a_title", "as_before_a_stop", "end",
           "ends_a_title", "people", "in_capitals", "a_part", "people_both_ways"]
