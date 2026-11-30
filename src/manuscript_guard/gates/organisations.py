"""A short form cited as an author, as G14 reads its bracket (Basile, 2026-11-29, small fixes,
"Organisation citations").

An author-year citation of an organisation stands where a definition would, a bracket that
opens on the short form and gives a year after it: "(AERA, 2024)" after a sentence whose words
hold the letters of AERA and name nothing, "and/or data files whenever feasible". Such a
bracket is read as any other is, and defines what it did, with two differences: where its
words do not name the form and the same text defines the form otherwise, it is reported as no
second meaning; and an organisation's name given in citations alone, "the International
Standards Organization (ISO, 2019)", is not unused, nor is a surname, "(McLeod, 2024)".
"""

from __future__ import annotations

import re

#: A citation's year: four digits, with a letter where an author has two works in it; "n.d.",
#: with one or not; "in press".
_YEAR = r"(?:(?:1[89]|20)\d\d[a-z]?|n\.[ ]?d\.(?:-[a-z])?|in press)"
#: A year after the short form that opens a bracket, ending the citation or a part of it:
#: "AERA, 2024)", "AERA, 2014; Smith, 2010)", "ISO, 2019, p. 5)"; past a plural's "s" and what
#: closes emphasis or a quotation.
_YEAR_AFTER = re.compile(rf"s?[*_\"'’”]*,\s*{_YEAR}(?=\s*[)\],;:])", re.IGNORECASE)
#: What may stand between a bracket and the short form that opens it.
_OPENS = "*_\"'‘“ \t\n"
#: The words an organisation's name holds in small letters, in the languages papers name one
#: in.
_SMALL_WORDS = frozenset({
    "a", "an", "and", "at", "by", "da", "das", "de", "del", "der", "des", "di", "do", "dos",
    "du", "e", "el", "en", "et", "for", "für", "in", "la", "las", "le", "les", "los", "of",
    "on", "the", "to", "und", "van", "von", "with", "y",
})  # fmt: skip
#: A surname two of whose letters are capitals, as a short form's may be: "McLeod". No other
#: particle: "LeNet" and "MacBook" are no surnames (round 2 of #878).
_SURNAME = re.compile(r"Mc[A-Z][a-z]{2,}")


def cited(prose: str, offset: int, short: str) -> bool:
    """Whether the short form at `offset` opens a bracket that gives a citation's year after
    it: "(AERA, 2024)". Not "in AERA, 2024", in no bracket, nor "(as in AERA, 2024)"."""
    before = offset - 1
    while before >= 0 and prose[before] in _OPENS:
        before -= 1
    return (before >= 0 and prose[before] in "(["
            and _YEAR_AFTER.match(prose, offset + len(short)) is not None)  # fmt: skip


def names(short: str, long: str) -> bool:
    """Whether `long` is the name `short` is cited by: each of the short form's letters and
    digits opens a word of it, in order, "International Standards Organization" for ISO; or
    it is a proper name (`a_proper_name`), "United Nations Children's Fund" for UNICEF."""
    words = re.findall(r"[^\W_]+", long)
    at = 0
    for letter in (each.lower() for each in short if each.isalnum()):
        while at < len(words) and words[at][0].lower() != letter:
            at += 1
        if at == len(words):
            return a_proper_name(long)
        at += 1
    return True


def a_proper_name(long: str) -> bool:
    """Whether each word of `long` opens on a capital, but the small ones a name holds."""
    words = [word.strip("\"'*_.,;:()[]‘’“”") for word in long.split()]
    said = [word for word in words if word and word.lower() not in _SMALL_WORDS]
    return bool(said) and all(not word[0].islower() for word in said)


def names_an_author(short: str, long: str) -> bool:
    """Whether a citation's bracket gives an author, which nothing later is expected to use: an
    organisation by its proper name, or a surname whose letters the words before happen to
    hold. Not "the neuropsychiatric inventory (NPI, 1994)", an instrument and its year."""
    return a_proper_name(long) or _SURNAME.fullmatch(short) is not None
