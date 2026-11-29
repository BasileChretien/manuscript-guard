"""An organisation cited as an author, as G14 reads its short form (Basile, 2026-11-29, small
fixes, "Organisation citations").

An author-year citation of an organisation stands where a definition would: "(AERA, 2024)"
after a sentence, whose words need not spell AERA. It defines its short form only where the
words before it are the organisation's name, "the International Standards Organization (ISO,
2019)", and a form that only such citations define or use is neither unused nor undefined.
"""

from __future__ import annotations

import re

#: A citation's year: four digits, with a letter where an author has two works in it; "n.d.",
#: with one or not; "in press".
_YEAR = r"(?:(?:1[89]|20)\d\d[a-z]?|n\.[ ]?d\.(?:-[a-z])?|in press)"
#: What may stand between a short form and the year after it: a plural's "s", emphasis and
#: quotation marks.
_BETWEEN = "s?[*_\"'\N{RIGHT DOUBLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}\\s]*"
#: A year after a short form inside its bracket, ending the citation or a part of it: "(AERA,
#: 2024)", "(AERA, 2014; Smith, 2010)", "(ISO, 2019, p. 5)".
_INSIDE = re.compile(rf"{_BETWEEN},\s*{_YEAR}(?=\s*(?:[)\],;:]|\Z))", re.IGNORECASE)
#: The words an organisation's name holds in small letters, in the languages papers name one
#: in.
_SMALL_WORDS = frozenset({
    "a", "an", "and", "at", "by", "da", "das", "de", "del", "der", "des", "di", "do", "dos",
    "du", "e", "el", "en", "et", "for", "für", "in", "la", "las", "le", "les", "los", "of",
    "on", "the", "to", "und", "van", "von", "with", "y",
})  # fmt: skip
_WORD = re.compile(r"[^\W_]+")


#: How far back the bracket of a citation is looked for, in characters.
_REACH = 300


def cited(prose: str, end: int) -> bool:
    """Whether the short form ending at `end` is an organisation's in a citation: in a bracket,
    with a year after it, "(AERA, 2024)", "(Smith, 2010; AERA, 2024)". Not "in ICU, 2019,
    we", in no bracket."""
    if _INSIDE.match(prose, end) is None:
        return False
    before = prose[max(0, end - _REACH) : end]
    return (max(before.rfind("("), before.rfind("["))
            > max(before.rfind(")"), before.rfind("]")))  # fmt: skip


def names(short: str, long: str) -> bool:
    """Whether `long` is the name `short` is cited by: each of the short form's letters and
    digits opens a word of it, in order, "International Standards Organization" for ISO; or
    it is a proper name, each of its words on a capital but the small ones, "United Nations
    Children's Fund" for UNICEF. Not "and/or data files whenever feasible", which holds the
    letters of AERA as any sentence may."""
    words = _WORD.findall(long)
    return _opens_its_words(short, words) or _a_proper_name(long)


def _opens_its_words(short: str, words: list[str]) -> bool:
    at = 0
    for letter in (each.lower() for each in short if each.isalnum()):
        while at < len(words) and words[at][0].lower() != letter:
            at += 1
        if at == len(words):
            return False
        at += 1
    return True


def _a_proper_name(long: str) -> bool:
    words = [word.strip("\"'*_.,;:()[]") for word in long.split()]
    said = [word for word in words if word and word.lower() not in _SMALL_WORDS]
    return bool(said) and all(not word[0].islower() for word in said)
