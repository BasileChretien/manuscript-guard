"""Whether words quoted from the manuscript are a whole part of it: one sentence or more, a
title, a heading, or a cell of a table (G13).

A response that says the text "now reads" something quotes it. Three words of a new sentence
are in the paper and not in what the journal received, as the sentence is, and need not say
what it says: "adjusted for age" is a quote of "not adjusted for age". So a quote is held to
the whole of what it is taken from. What is no word of a sentence may be left out: the marks
of a heading, a list and a table, a citation, a note's mark, an attribute, a tag.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass

from manuscript_guard.claims import readable, sentence_pieces
from manuscript_guard.text.masking import mask
from manuscript_guard.text.once import read_once

NUL = "\x00"
#: What a quote is compared without: comments, and the marks of emphasis and code.
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
MARKS = "*`"
_WORD = re.compile(r"[^\W_]")
#: What is typed in a sentence and is none of its words, where the mask leaves some of it: a
#: citation with its page, "[@smith2020, p. 3]", one typed as raised digits, "^1,2^", and a tag.
_NO_WORDS = re.compile(
    r"\[[^\[\]]*(?<![\w`])@\w[^\[\]]*\]"
    r"|\^\[?\d[\d,;\s\N{EN DASH}-]*\]?\^"
    r"|</?[A-Za-z][^<>\n]*>"
)
#: An abbreviation's stop, "Fig. 2", "et al. (2019)", which ends no sentence before what is no
#: capital: `sentence_pieces` cuts there, for the readers that take a cut too many.
_ABBREVIATED = re.compile(
    r"(?<![^\W_])(?:et\s+al|e\.\s?g|i\.\s?e|cf|vs|viz|figs?|refs?|eqs?|nos?|vol|pp?|secs?|tabs?"
    r"|approx|ca|suppl)\.\Z",
    re.IGNORECASE,
)
#: What ends a sentence that `sentence_pieces` does not cut: a stop with a citation or a
#: note's mark typed after it, "rose.^1,2^ Later", "rose.[@smith2020] Later"; one before a
#: name that starts in lower case, "rose. p53 was"; and one the mask takes for the end of an
#: address, "at https://example.org/x. We".
_CLOSING = r"[.!?][)\]\"'*_\N{RIGHT SINGLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]*"
_MARKED = (
    r"(?:\[\^[^\]\s]+\]|\[[^\[\]]*@\w[^\[\]]*\]|\[\d[\d,;\s\N{EN DASH}-]*\]"
    r"|\^\[?\d[\d,;\s\N{EN DASH}-]*\]?\^|<sup>[^<>]*</sup>)"
)
_SENTENCE_END = re.compile(
    rf"{_CLOSING}(?:{_MARKED}+\s+(?![\sa-z])|\s+(?=[a-z]+[A-Z\d]))"
)
_ADDRESS_END = re.compile(
    r"\b(?i:https?://|doi:[ \t]*|10\.\d{4,}/)[^\s<>]*?[.!?][)\]]*\s+(?![\sa-z])"
)
#: A list's marker, at the start of its item.
_MARKER = re.compile(r"[ \t\n\x00>]*(?:\d+|[A-Za-z])[.)][ \t]+")
#: What prints and the mask blanks: an address, but for a link's own, in its brackets.
_ADDRESS = re.compile(
    r"(?<!\]\()(?<!\]\(<)\b(?:https?://|doi:[ \t]*|10\.\d{4,}/)[^\s<>]+", re.IGNORECASE
)
#: A table's row, and what parts its cells.
_ROW = re.compile(r"(?m)^[ \t>]*\|.*$")
_CELL = re.compile(r"(?<!\\)\|")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class Laid:
    """A text as a quote of it is compared, and where each of its characters stands in the
    text as written."""

    text: str
    places: tuple[int, ...]


@read_once
def laid(text: str) -> Laid:
    """`text` with no comments, no `*` or backtick, and every run of space, line ends
    included, one space."""
    kept: list[str] = []
    places: list[int] = []
    at = 0
    for comment in (*COMMENT.finditer(text), None):
        until = len(text) if comment is None else comment.start()
        for place in range(at, until):
            char = text[place]
            if char in MARKS:
                continue
            if not char.isspace():
                kept.append(char)
                places.append(place)
            elif kept and kept[-1] != " ":
                kept.append(" ")
                places.append(place)
        if comment is not None:
            at = comment.end()
            if kept and kept[-1] != " ":
                kept.append(" ")
                places.append(comment.start())
    if kept and kept[-1] == " ":
        kept.pop()
        places.pop()
    return Laid("".join(kept), tuple(places))


@dataclass(frozen=True)
class Parts:
    """The parts of a text: where each starts and ends in it, in order, and the text with all
    that is no word of theirs blanked at the same offsets."""

    text: str
    starts: tuple[int, ...]
    ends: tuple[int, ...]
    words: str

    def worded(self, start: int, end: int) -> tuple[int, int]:
        """`text[start:end]` from its first word to its last, as it is where it has none: a
        row of a table quoted with its bars starts in no cell."""
        words = [found.start() for found in _WORD.finditer(self.words, start, end)]
        return (words[0], words[-1] + 1) if words else (start, end)

    def around(self, start: int, end: int) -> tuple[int, int]:
        """The whole parts `text[start:end]` stands in."""
        return self._part(start)[0], self._part(end - 1)[1]

    def _part(self, at: int) -> tuple[int, int]:
        index = bisect_right(self.starts, at) - 1
        if index >= 0 and at < self.ends[index]:
            return self.starts[index], self.ends[index]
        # A listing or a formula, which has no sentence: its paragraph.
        before = [found.end() for found in _BLANK_LINE.finditer(self.text, 0, at + 1)]
        after = _BLANK_LINE.search(self.text, at)
        return before[-1] if before else 0, after.start() if after else len(self.text)


def _ends(text: str, read: str) -> list[int]:
    """Where a sentence ends beside those `sentence_pieces` finds. What the mask blanks for
    another reason, a comment or a listing, holds none."""
    ends = [found.end() for found in _SENTENCE_END.finditer(text) if read[found.start()] != NUL]
    ends += [found.end() for found in _ADDRESS_END.finditer(text)]
    return [at for at in ends if at < len(text) and read[at] != NUL]


@read_once
def parts_of(text: str) -> Parts:
    read = readable(text)
    cells = [bar.end() for row in _ROW.finditer(read)
             for bar in _CELL.finditer(read, row.start(), row.end())]  # fmt: skip
    starts: list[int] = []
    ends: list[int] = []
    cuts = [*cells, *_ends(text, read)]
    for start, first, end in sentence_pieces(text, read, cuts=cuts):
        # "(see Fig. 2)": the stop of an abbreviation, before what is no capital, ends nothing.
        if (starts and ends[-1] == start and not read[first].isupper()
                and _ABBREVIATED.search(read[max(0, start - 16) : start].rstrip())):  # fmt: skip
            ends[-1] = end
            continue
        starts.append(start)
        ends.append(end)
    # Inline code is a part of its sentence, and `mask` leaves it.
    chars = list(mask(text))
    for address in _ADDRESS.finditer(text):
        chars[address.start() : address.end()] = address.group()
    for start, end in (
        *(comment.span() for comment in COMMENT.finditer(text)),
        *(found.span() for found in _NO_WORDS.finditer(text)),
        *(marker.span() for start in starts if (marker := _MARKER.match(read, start))),
    ):
        chars[start:end] = NUL * (end - start)
    return Parts(text, tuple(starts), tuple(ends), "".join(chars))


def left_out(text: str, found: Iterable[tuple[int, int]]) -> str | None:
    """What a quote is a part of, whole, as a quote of it is compared: its first sentence to its
    last, its heading or its cell. None where it stands whole at one of the places `found`
    gives, each its start and its end in `laid(text).text`."""
    placed, parts, whole = laid(text), parts_of(text), None
    for start, end in found:
        first, last = parts.worded(placed.places[start], placed.places[end - 1] + 1)
        opened, closed = parts.around(first, last)
        if not (_WORD.search(parts.words, opened, first)
                or _WORD.search(parts.words, last, closed)):  # fmt: skip
            return None
        if whole is None:
            whole = _shown(parts, opened, first, last, closed)
    return whole


def _shown(parts: Parts, opened: int, first: int, last: int, closed: int) -> str:
    """The part between `opened` and `closed` that the quote at `first` to `last` stands in,
    from its first word to its last and the marks typed against them."""

    def against(at: int) -> bool:
        return not (parts.text[at].isspace() or parts.words[at] in (NUL, "|"))

    before = _WORD.search(parts.words, opened, first)
    start = first if before is None else before.start()
    while start > opened and against(start - 1):
        start -= 1
    end = max((found.end() for found in _WORD.finditer(parts.words, last, closed)), default=last)
    while end < closed and against(end):
        end += 1
    return laid(parts.text[start:end]).text
