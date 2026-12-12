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
from collections import Counter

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
#: What joins the pieces of a compound: the hyphen, "Long-term", Unicode's hyphen and
#: non-breaking hyphen, and the en dash, "Dose\u2013response" (TeX's `--` ends in a hyphen).
_JOINERS = ("-", "\u2010", "\u2011", "\u2013")
#: What stands before a joiner that joins the piece after it to what comes before: anything
#: but a space, a letter, "Long-term", or a digit, "COVID-19-related", "5-year" (round 3 of
#: #1059). After a space, `Pre- and post-test`, the dash joins nothing to the word after it.
_ATTACHED = re.compile(r"\S")
#: How far back from a word, braces and all, its joiner is looked for.
_LOOK_BACK = 16
#: A TeX command, whose group of braces is its argument and locks nothing (`\emph{...}`).
_COMMAND = re.compile(r"\\[A-Za-z]+\s*$")
#: What ends a title's sentence or opens its subtitle: the word after it may begin with a
#: capital in sentence case. The em dash alone of the dashes: an en dash or TeX's `--` and
#: `---` leave the word after it to the rule (Known gaps).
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
    return [(word, inside, starts) for word, inside, starts, *_rest in _grouped_words(title)]


def _phrase_sizes(title: str) -> list[int]:
    """For each word of `_words`, how many words the outermost group of braces that holds it
    holds, a title braced whole included; 0 for a word no group holds."""
    groups = [found[3] for found in _grouped_words(title)]
    sizes = Counter(group for group in groups if group)
    return [sizes[group] if group else 0 for group in groups]


def _joined(title: str) -> list[bool]:
    """For each word of `_words`, whether a joiner (`_JOINERS`) stands straight before it,
    braces aside, with something other than a space before that (`_ATTACHED`): "term" in
    "Long-term" and in `{{Long}}-term` (round 2 of #1059), "related" in "COVID-19-related" and
    "year" in "5-year" (round 3), a piece of a compound."""
    return [found[4] for found in _grouped_words(title)]


def _grouped_words(title: str) -> list[tuple[str, bool, bool, int, bool]]:
    """`_words`, each with the number of the outermost group of braces that holds it, counted
    from 1, or 0, and whether it is a compound's piece after a joiner (`_joined`)."""
    locks: list[bool] = []
    depth = 0
    group = 0
    starts = True
    found: list[tuple[str, bool, bool, int, bool]] = []
    at = 0
    while at < len(title):
        char = title[at]
        if char == "\\" and at + 1 < len(title) and not title[at + 1].isalpha():
            at += 2
            continue
        if char == "{":
            locks.append(not _COMMAND.search(title[:at]))
            group += locks[-1] and not depth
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
            before = re.sub(r"[{}]", "", title[max(0, at - _LOOK_BACK) : at])
            joined = (len(before) > 1 and before.endswith(_JOINERS)
                      and bool(_ATTACHED.match(before[-2])))  # fmt: skip
            found.append((word.group(), depth > 0, starts, group if depth else 0, joined))
            starts = False
            at = word.end()
            continue
        at += 1
    return found


def locked_words(title: str, langid: str = "") -> tuple[str, ...]:
    """The ordinary words of a title in Title Case that braces lock, where it is one: the
    words that begin with a capital and go on in small letters ("Feeling"), after its first
    and after a stop, every one of them locked, `LEAST` or more, and no word but the small
    ones (`SMALL`) in small letters outside braces or inside a group of braces that holds
    other words. Empty for any other title, and for one whose `langid` is not English.

    A word in other capitals, "WavLM", "ATP", and one locked on its own in small letters,
    "opensmile", is a name or an acronym, locked as it should be, and counts neither way; so
    do the first word and the word after a colon, which sentence case may begin with a
    capital. A word in small letters in a group of several, as in a title braced whole,
    `{Effects of the World Health Organization guidelines on mortality}`, is the title's own
    and says it is in sentence case, as it does outside braces (round 1 of #1059). A piece in
    small letters that a hyphen joins to the word before, "term" in "Long-term", is part of
    that word and counts neither way (round 2), whatever stands before the hyphen, a digit
    too, "COVID-19-related", and after an en dash, "Dose\u2013response" (round 3)."""
    if not is_english(langid):
        return ()
    locked: list[str] = []
    read = zip(_words(title), _phrase_sizes(title), _joined(title), strict=True)
    for (word, inside, starts), size, joined in read:
        if starts or word.lower() in SMALL or (joined and word.islower()):
            continue
        ordinary = word[0].isupper() and word[1:].islower()
        if ordinary and not inside:
            return ()
        if word.islower() and (not inside or size > 1):
            return ()
        if ordinary:
            locked.append(word)
    return tuple(locked) if len(locked) >= LEAST else ()


__all__ = ["ENGLISH", "LEAST", "SMALL", "is_english", "locked_words"]
