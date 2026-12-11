"""A title stored in Title Case with its words locked in braces (athlete-leakage-study A7).

Zotero keeps titles in sentence case, and Better BibTeX, writing the `.bib`, locks in braces
each capital it finds after a title's first word, taking it for a name's or an acronym's. A
title stored in Title Case comes out with every word locked, `More than a {{Feeling}}:
{{Accuracy}} and {{Application}} of {{Sentiment Analysis}}`, and a style that sets titles in
sentence case, as APA and AMA do, prints it as it stands, in Title Case among titles in
sentence case. pandoc lowers the capitals of an English title that braces do not lock, so
the same title unlocked prints as the style asks; and a style in Title Case prints either
alike. The warning is given whatever the style (Basile, 2026-12-11): the stored form is
wrong either way, and shows as soon as the paper goes to a journal whose style is in
sentence case.
"""

from __future__ import annotations

import re

#: The words a title in Title Case leaves in small letters: articles, conjunctions and short
#: prepositions. Either way they say nothing of the title's case.
SMALL = frozenset((
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "at", "by", "in",
    "of", "off", "on", "per", "to", "up", "via", "vs", "with", "from", "into", "onto", "than",
    "upon", "over",
))  # fmt: skip
#: How many ordinary words after the first, every one locked, make a locked title: three, so
#: that a title in sentence case naming two places or people, `{Paris} and {London}`, is not
#: one.
LEAST = 3
#: The languages pandoc sets in sentence case, as a BibLaTeX `langid` names them; a title in
#: another language is printed as it is written, and its capitals are its own.
ENGLISH = frozenset((
    "english", "american", "british", "canadian", "australian", "newzealand", "usenglish",
    "ukenglish",
))  # fmt: skip

#: A word: letters, with an apostrophe inside ("Parkinson's"). A hyphen or a digit ends it.
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
#: A TeX command, whose group of braces is its argument and locks nothing (`\emph{...}`).
_COMMAND = re.compile(r"\\[A-Za-z]+\s*$")
#: What ends a title's sentence or opens its subtitle: the word after it may begin with a
#: capital in sentence case.
_STOPS = ":?!.\u2014"


def is_english(langid: str) -> bool:
    """Whether pandoc reads a title of this `langid` as English: none given, an English name,
    or a language tag `en` or `en-…`."""
    name = langid.strip().lower()
    return not name or name in ENGLISH or name == "en" or name.startswith("en-")


def _words(title: str) -> list[tuple[str, bool, bool]]:
    """Each word of a title as written in a `.bib` field, braces kept: the word, whether a
    group of braces that is no command's argument holds it, and whether it begins the title
    or follows a stop (`_STOPS`)."""
    locks: list[bool] = []
    depth = 0
    starts = True
    found: list[tuple[str, bool, bool]] = []
    at = 0
    while at < len(title):
        char = title[at]
        if char == "\\" and at + 1 < len(title) and not title[at + 1].isalpha():
            at += 2
            continue
        if char == "{":
            locks.append(not _COMMAND.search(title[:at]))
            depth += locks[-1]
        elif char == "}" and locks:
            depth -= locks.pop()
        elif char in _STOPS:
            starts = True
        elif char == "\\":
            command = re.match(r"\\[A-Za-z]+", title[at:])
            at += command.end() if command else 1
            continue
        word = _WORD.match(title, at) if char.isalpha() else None
        if word is not None:
            found.append((word.group(), depth > 0, starts))
            starts = False
            at = word.end()
            continue
        at += 1
    return found


def locked_words(title: str, langid: str = "") -> tuple[str, ...]:
    """The ordinary words of a title in Title Case that braces lock, where it is one: the
    words that begin with a capital and go on in small letters ("Feeling"), after its first
    and after a stop, every one of them locked, `LEAST` or more, and no word but the small
    ones (`SMALL`) in small letters outside braces. Empty for any other title, and for one
    whose `langid` is not English.

    A word in other capitals, "WavLM", "ATP", and one locked in small letters, "opensmile",
    is a name or an acronym, locked as it should be, and counts neither way; so do the first
    word and the word after a colon, which sentence case may begin with a capital."""
    if not is_english(langid):
        return ()
    locked: list[str] = []
    for word, inside, starts in _words(title):
        if starts or word.lower() in SMALL:
            continue
        ordinary = word[0].isupper() and word[1:].islower()
        if ordinary and not inside:
            return ()
        if word.islower() and not inside:
            return ()
        if ordinary:
            locked.append(word)
    return tuple(locked) if len(locked) >= LEAST else ()


__all__ = ["ENGLISH", "LEAST", "SMALL", "is_english", "locked_words"]
