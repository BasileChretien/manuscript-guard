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
a ratio or a time of day gives (`a_journal`), and the volume is no year; and the title ends at a
stop that no abbreviation's, initial's nor journal's can be (`ends_a_title`).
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

#: The end: the journal's last word, a volume that is no year, its issue where it is given, a
#: colon and the pages or the article's number; and, after a colon's authors, the year before it.
_WORD = r"(?<![\w'\u2019-])(?P<word>[^\W\d_][^\W_]*(?:['\u2019-][^\W_]+)*)[.)]?"
_ISSUE = (r"(?:\s?\([\w./ \u2013-]{1,15}\)|\.\d{1,2}(?:[-\u2013]\d{1,2})?|\sSuppl\.?(?:\s\d{1,2})?|"
          r",\sno\.\s\d{1,3}(?:[-\u2013]\d{1,3})?)?")  # fmt: skip
#: One page that is a year is a standard's, "ISO 9001:2008".
_PAGES = (rf"(?P<volume>(?!{_YEAR}(?!\d))\d{{1,4}}){_ISSUE}\s?:\s?(?!{_YEAR}\.?\s*$){_PAGE}"
          rf"(?:\s?[-\u2010-\u2013]\s?{_PAGE})?\.?\s*$")  # fmt: skip
_END = re.compile(rf"{_WORD}(?P<at>\s+){_PAGES}")
_YEAR_AND_END = re.compile(rf"{_WORD}(?P<at>\s+)(?P<year>{_YEAR}),\s{_PAGES}")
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
    r"revelation|songs|sirach|ecclesiasticus|wisdom|tobit|judith|baruch|maccabees|"
    r"qur['\u2019]?an|koran|surah?)",
    re.IGNORECASE,
)
#: What stands where a journal would and is none: a book of parts by many, a meeting, a patent, a
#: thesis, or two sides.
_NOT_IN_ONE = re.compile(
    r"\b(?:Handbook|Encyclop\w+|Textbook|Treatise|Dictionary|Conferences?|Conf|Symposi(?:um|a)|"
    r"Symp|Workshops?|Congress|Meetings?|Patents?|Thesis|Diss|Dissertations?|Official Journal|OJ|"
    r"CFR|USC)\b|"
    r"\bvs?\b|\bFed(?:eral)?\.?\s+Reg|\bOff\.?\s+J\b"
)
#: A book of scripture in short, which a journal's last word may be too, "Physiol Rev", where it
#: is all that stands before its chapter and its verses.
_SCRIPTURE = re.compile(
    r"(?:(?:[1-3]|I{1,3}|St\.?)\s)?(?:Gen|Exod?|Lev|Num|Deut|Josh|Judg|Sam|Kgs|"
    r"Chr(?:on)?|Neh|Pss?|Prov|Eccl|Isa|Jer|"
    r"Lam|Ezek|Dan|Hos|Mic|Nah|Hab|Zeph|Hag|Zech|Mal|Matt?|Mt|Mk|Lk|Jn|Rom|Cor|Gal|Eph|Phil|Col|"
    r"Thess|Tim|Heb|Jas|Pet|Rev)\.?"
)
_IN = re.compile(r"(?:^|[.,?!]\s+)[Ii]n:?\s")


#: A name that ends a title, and how the words of a journal's abbreviation end.
_A_NAME = re.compile(rf"{_CAPITAL}[a-z\u00df-\u00f6\u00f8-\u00ff]{{4,}}")
_SHORT = re.compile(
    r"(?:[chiprst]ol|sci|chem|phys|med|surg|commun|environ|eng|engl|appl|mater|natl|proc|rev|clin|"
    r"exp|immun|genet|lett|assoc|techn|trans|annu|intern|struct|theor|nat|syst|educ|psych)$",
    re.IGNORECASE,
)

#: A word in small letters whose stop is an abbreviation's: a species', "sp. PCC 6803" and "cv.
#: Nipponbare", or a journal's, "Acta physiol. Scand."; nor does a title end in two letters.
_ABBREVIATED = re.compile(
    r"[a-z]{1,2}|spp|ssp|subsp|subg|var|nov|gen|str|fig|figs|eds?|approx|resp|incl|etc|viz|sect|"
    r"\w*iol|ecol|gyn[ae]*col|oncol|pharmacol|\w*pathol|h[ae]*matol|dermatol|rheumatol|"
    r"\w*neurol|urol|"
    r"immunol|endocrinol|psychol|ophthalmol|toxicol|parasitol|virol|technol|anthropol|entomol|"
    r"geol|mineral|philol|theol|zool|\w*chem|\w*phys|med|sci|natl|nat|clin|exp|exper|appl|math|"
    r"mech|anat|anorg|allg|org|surg|chir|mol|agric|bot|hist|philos|theor|psychiat|psychiatr|soc|"
    r"rev|"
    r"proc|trans|belg|scand|neerl|vet|acad|univ|int|internat|engng|engin|metall|opt|electr"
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
    `family`, are a body by the words and the state's initials `_a_person` refuses: "Statistics
    NZ. 2003." """
    words = authors.split()
    return (_NO_PERSON.search(family) is not None
            or bool(words) and words[-1].strip(".") in _OF_A_STATE)  # fmt: skip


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


def a_journal(found: End, journal: str, last: str) -> bool:
    """Whether `journal`, what stands between a title and `found`, is a journal's name by its
    last word and by no word of what is none; `last` is what stands after its last stop that ends
    a title, all of it where none does."""
    return (not _NO_JOURNAL.fullmatch(found.word) and _NOT_IN_ONE.search(journal) is None
            and _IN.search(journal) is None and _SCRIPTURE.fullmatch(last) is None
            and re.match(r"[^\W_]", journal) is not None)  # fmt: skip


def ends_a_title(title: str, after: str) -> bool:
    """Whether the stop that ends `title`, before `after`, ends one, and is no initial's, "The life
    of John A. Smith", nor a journal's, "Bonds of things in cells J. Neurosci.": what is after it
    opens with no small letter, and it is no full stop, or follows a digit, or a word that opens
    with a small letter and is no abbreviation (`_ABBREVIATED`), or, before a journal with no
    stops, a name of five letters or more that ends as no journal's abbreviation does, "in
    Canada. Health Place" (rounds 1 and 2 of #923)."""
    word = title.split()[-1].strip("([{'\"\u2018\u201c.)]}") if title.split() else ""
    if after[:1].islower():
        return False
    if title.endswith(("?", "!")) or word[:1].isdigit():
        return True
    if word[:1].islower():
        return _ABBREVIATED.fullmatch(word) is None and not title.endswith("..")
    return "." not in after and _A_NAME.fullmatch(word) is not None and not _SHORT.search(word)


def joined(last: str) -> bool:
    """Whether `last`, what stands after the last stop that ends a title, holds a title's words
    and, after a comma, a journal: "A review of things in hospital, J Clin Microbiol"."""
    before, comma, _journal = last.rpartition(",")
    return bool(comma) and _OF_A_TITLE.search(before) is not None


def a_title(title: str) -> bool:
    """Whether `title`, the part after the authors, is one and no journal's abbreviation: it has a
    word in small letters after its last comma, and opens with no journal's word."""
    return (_A_JOURNAL.match(title) is None
            and _OF_A_TITLE.search(title.rpartition(",")[2]) is not None)  # fmt: skip


__all__ = ["End", "People", "a_body", "a_journal", "a_title", "end", "ends_a_title", "joined",
           "people"]  # fmt: skip
