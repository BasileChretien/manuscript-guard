"""Whether words quoted from the manuscript are only a part of a sentence, a title, a heading
or a cell of a table (G13).

A response that says the text "now reads" something quotes it. Three words of a new sentence
are in the paper and not in what the journal received, as the sentence is, and need not say
what it says: "adjusted for age" is a quote of "not adjusted for age". So a quote is refused
where another word of the same sentence stands right against it, before it or after it.

A quote refused stops a resubmission, and there are more ways to lay a text out than this
knows. So the rule asks what stands against the quote and not where every sentence ends: what
may part two sentences parts them, and a quote beside something this cannot place passes.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from manuscript_guard.text.masking import front_matter_end, mask
from manuscript_guard.text.once import read_once

NUL = "\x00"
#: What a quote is compared without: comments, and the marks of emphasis and code.
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
MARKS = "*`"
_WORD = re.compile(r"[^\W_]")

# ------------------------------------------------------------ what is typed and is no word

#: A citation with its page, "[@smith2020, p. 3]", or in the text, "@smith2020"; numbers in
#: brackets, "[1, 2]", or raised, "^1,2^" or in raised figures; a note's mark, "[^a]"; a tag
#: inside a sentence; and an attribute, "{#fig:one width=50%}".
_NO_WORDS = re.compile(
    r"\[[^\[\]]*(?<![\w`])@\w[^\[\]]*\]"
    r"|(?<![\w`@])@\w[\w:./#$%&+?~-]*"
    r"|\[\^[^\]\s]+\]|\[\d[\d,;\s\N{EN DASH}-]*\]"
    r"|\^\[?\d[\d,;\s\N{EN DASH}-]*\]?\^|<sup>[^<>]*</sup>"
    r"|[\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT ZERO}"
    r"\N{SUPERSCRIPT FOUR}-\N{SUPERSCRIPT NINE}]+"
    r"|(?<=[\])\s])\{[^{}\n]*\}"
    r"|</?[A-Za-z][^<>\n]*>"
)
#: What prints and the mask blanks: an address, but for a link's own, in its brackets.
_ADDRESS = re.compile(
    r"(?<!\]\()(?<!\]\(<)\b(?:https?://|www\.|doi:[ \t]*|10\.\d{4,}/)[^\s<>]+", re.IGNORECASE
)

# ------------------------------------------------------------------ what parts two sentences

_CLOSING = "[)\\]\"'*_`\N{RIGHT SINGLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]*"
#: A stop, and what closes with it: before a space, before what is no word, or against a
#: capital, "age.See", as a note is printed after its sentence. One of a script that puts no
#: space after it needs none.
_STOP = re.compile(
    rf"(?P<stop>[.!?]){_CLOSING}(?=[\s\x00\[(]|$)|(?<=[^\W\d_]{{2}})\.(?=[A-Z][^\W\d_])"
    "|[\N{IDEOGRAPHIC FULL STOP}\N{FULLWIDTH EXCLAMATION MARK}\N{FULLWIDTH QUESTION MARK}"
    "\N{HALFWIDTH IDEOGRAPHIC FULL STOP}\N{DEVANAGARI DANDA}\N{ARABIC QUESTION MARK}]"
)
#: How far before a stop the abbreviation it closes may begin.
_BACK = 24
#: An abbreviation's stop, which ends no sentence before what is no capital: "vs. 3", "et al.
#: (2019)", "5 mg i.v. or placebo", "S. aureus".
_ABBREVIATED = re.compile(
    r"(?<![^\W_])(?:(?:[^\W\d_]\.\s?)*[^\W\d_]|et\s+al|cf|vs|viz|figs?|refs?|eqs?|nos?|vols?|pp"
    r"|secs?|tabs?|suppl|approx|ca|resp|incl|excl|inc|ltd|corp|dept|spp?|subsp|var|min|max|hr|wk"
    r"|yr|mo|avg|temp|conc)\Z",
    re.IGNORECASE,
)
#: Those that a number or a letter with one follows, "Fig. S2", "Table. 3".
_LABEL = re.compile(
    r"(?<![^\W_])(?:figs?|refs?|eqs?|nos?|vols?|pp?|secs?|tabs?|suppl)\Z", re.IGNORECASE
)
_NUMBERED = re.compile(r"[\s\x00(\[]*[A-Z]{0,2}\d")
_NO_CAPITAL = re.compile(
    r"\W*(?![A-Z\N{LATIN CAPITAL LETTER A WITH GRAVE}-\N{LATIN CAPITAL LETTER THORN}])\w"
)
#: What starts in lower case and may be a sentence's first word all the same: "p53", "mRNA",
#: "p-Tau", "von Willebrand".
_NAMED = re.compile(r"[\s\x00(\[]*[a-z]+(?:[-\N{NON-BREAKING HYPHEN}]?[A-Z\d]|\s+[A-Z])")
#: Where a block ends or another starts, and what parts the cells of a table: a blank line; a
#: bar, or a gap of three spaces or more as a table typed with spaces has, and the line it is
#: on; the tags of a block; a heading's line and its number; a line drawn across, and one that
#: opens or closes a div; the mark of a list's item, of a definition and of a caption, or a
#: number typed before a title; and where a picture's words or a note's start.
_PARTED = re.compile(
    r"""\n[ \t]*\n|\n[ \t>]*\n
      |</?(?:td|th|tr|table|thead|tbody|caption|p|div|section|li|ul|ol|dl|dt|dd|h\d|br|hr|figure
          |figcaption|blockquote|abstract)\b[^<>]*>
      |^[ \t]*\#{1,6}[ \t](?:[ \t]*\d+(?:\.\d+)*\.?[ \t])?
      |(?<=\n)[ \t]*(?:={3,}|-{3,}|\+[-=+:]+)(?:[ \t]+-{2,})*[ \t]*$
      |^[ \t]*:{3,}.*$
      |^[ \t>]*(?:[-*+:\N{BULLET}]|\(?(?:\d{1,3}|[A-Za-z]|[ivx]{1,4})[.)]
          |\d+(?:\.\d+)+\.?(?=[ \t]+[A-Z]))[ \t]+
      |!\[|\^\[""",
    re.VERBOSE | re.MULTILINE | re.IGNORECASE,
)
_LINE = re.compile(r"[^\n]+")
_BAR = re.compile(r"(?<!\\)\||(?<=\S)[ \t]{3,}(?=\S)")
_HEADING = re.compile(r"(?m)^[ \t]*#{1,6}[ \t].*$")
#: A few words with a colon that open a paragraph, "Results: ", "Table: ", or in bold with
#: none, "**Results** The rate rose".
_RUN_IN = re.compile(
    r"^(?:[ \t]*[-+*:](?=[ \t]))?[ \t\x00*_]*(?:[^\W_][^\s:.]*[ \t]+){0,4}"
    r"[^\W_][^\s:.]*:[*_]*(?=\s)"
    r"|(?:\A|(?<=\n\n))\*\*[^*\n]{1,60}\*\*(?=\s+[A-Z])",
    re.MULTILINE,
)
#: Where a key of the front matter starts, and what the one above it holds ends.
_KEY = re.compile(r"(?m)^[ \t]*(?:-[ \t]+)?[\w-]+:(?=\s|$)")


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
    """The parts of a text: where each ends, in order, the next starting there; and the text
    with all that is no word of theirs blanked at the same offsets."""

    text: str
    ends: tuple[int, ...]
    words: str

    def worded(self, start: int, end: int) -> tuple[int, int]:
        """`text[start:end]` from its first word to its last, as it is where it has none: a
        row of a table quoted with its bars starts in no cell."""
        first = _WORD.search(self.words, start, end)
        if first is None:
            return start, end
        last = first.end()
        for found in _WORD.finditer(self.words, first.start(), end):
            last = found.end()
        return first.start(), last

    def around(self, start: int, end: int) -> tuple[int, int]:
        """The whole parts `text[start:end]` stands in."""
        first, last = bisect_right(self.ends, start), bisect_right(self.ends, end - 1)
        return self.ends[first - 1] if first else 0, (
            self.ends[last] if last < len(self.ends) else len(self.text))  # fmt: skip


def _ends_one(text: str, stop: re.Match) -> bool:
    """Whether a stop may end a sentence. An abbreviation's does before a capital, "by Smith et
    al. We", but not before a number it is the word for, "Fig. S2"; and before what is no
    capital it does only where a name starts so."""
    if stop["stop"] != ".":
        return True
    before, after = (max(0, stop.start() - _BACK), stop.start()), stop.end()
    if _LABEL.search(text, *before) and _NUMBERED.match(text, after):
        return False
    return not (_ABBREVIATED.search(text, *before) and _NO_CAPITAL.match(text, after)
                and not _NAMED.match(text, after))  # fmt: skip


def _cuts(text: str, words: str) -> Iterator[int]:
    """Where one sentence, block or cell may end and another start."""
    yield from (stop.end() for stop in _STOP.finditer(words) if _ends_one(words, stop))
    for found in _PARTED.finditer(text):
        yield from found.span()
    for pattern in (_HEADING, _RUN_IN):
        yield from (found.end() for found in pattern.finditer(text))
    for line in _LINE.finditer(text):
        bars = [at for bar in _BAR.finditer(text, *line.span()) for at in bar.span()]
        yield from (line.start(), *bars, line.end()) if bars else ()
    yield from (key.start() for key in _KEY.finditer(text, 0, front_matter_end(text)))


@read_once
def parts_of(text: str) -> Parts:
    # Inline code is a part of its sentence, and `mask` leaves it.
    chars = list(mask(text))
    front = front_matter_end(text)
    chars[:front] = text[:front]
    for found in _ADDRESS.finditer(text):
        chars[found.start() : found.end()] = found.group()
    for pattern in (COMMENT, _NO_WORDS):
        for found in pattern.finditer(text):
            # A stop typed after a key, "as in @smith2020.", is the sentence's.
            end = found.end() - (pattern is _NO_WORDS and found.group()[-1] in ".?"
                                 and found.group()[0] == "@")  # fmt: skip
            chars[found.start() : end] = NUL * (end - found.start())
            chars[end : found.end()] = text[end : found.end()]
    words = "".join(chars)
    ends = sorted({at for at in _cuts(text, words) if 0 < at < len(text)})
    return Parts(text, tuple(ends), words)


def left_out(text: str, found: Iterable[tuple[int, int]]) -> str | None:
    """What a quote is a part of, whole, as a quote of it is compared: its first sentence to its
    last, its heading or its cell. None where no other word of those stands against it at one
    of the places `found` gives, each its start and its end in `laid(text).text`."""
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
