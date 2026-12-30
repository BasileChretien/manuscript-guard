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
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import pairwise

from manuscript_guard.text.masking import NOTE_LABEL, front_matter_end, mask
from manuscript_guard.text.once import read_once
from manuscript_guard.text.placeholders import INLINE_NAMESPACES, parse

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
    rf"|\[\^{NOTE_LABEL}\]"
    r"|\[\d[\d,;\s\N{EN DASH}-]*\]"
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

#: What is typed for a space: the mark of a line that ends where it is typed, "**Background**\",
#: and a space that is not to break.
_TYPED_SPACE = re.compile(r"\\(?=[ \n])|&nbsp;")
#: The mark of a block quote, which stands at the start of a line alone.
_QUOTED = re.compile(r"(?m)^[ \t]{0,3}>(?:[ \t]{0,3}>)*")

# ------------------------------------------------------------------ what parts two sentences

_CLOSING = "[)\\]\"'*_`\N{RIGHT SINGLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]*"
#: A stop, and what closes with it: before a space, before what is no word, or against a
#: capital, "age.See", as a note is printed after its sentence. One of a script that puts no
#: space after it needs none.
_STOP = re.compile(
    rf"(?P<stop>[.!?]){_CLOSING}(?=[\s\x00\[(\\^]|$)"
    r"|(?:(?<=[^\W\d_]{2})|(?<=[\d%)\]]))\.(?=[A-Z](?:[^\W\d_]|\s))"
    "|[\N{IDEOGRAPHIC FULL STOP}\N{FULLWIDTH FULL STOP}"
    "\N{FULLWIDTH EXCLAMATION MARK}\N{FULLWIDTH QUESTION MARK}"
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
#: A few words, as a label is: "Results", "Design, setting and participants".
_FEW = (
    r"(?:[^\W_][^\s:.\N{EM DASH}\N{IDEOGRAPHIC FULL STOP}]{0,40}[ \t]+){0,4}"
    r"[^\W_][^\s:.\N{EM DASH}\N{IDEOGRAPHIC FULL STOP}]{0,40}"
)
#: A few words with a colon that open a paragraph, "Results: ", "Table: ".
_RUN_IN = re.compile(rf"^(?:[ \t]*[-+*:](?=[ \t]))?[ \t\x00*_]*{_FEW}:[*_]*(?=\s)", re.MULTILINE)
#: A label where a sentence may start, with what is no word blanked, the tags of HTML too: a few
#: words with a colon or a dash, "Results: 12 women fell"; a few in bold, in italics, in a tag or
#: in a span, with neither, "**Results** The rate rose"; and as a script that puts no space after
#: a label writes one.
_LABELS = tuple(re.compile(pattern) for pattern in (
    rf"[*_\x00\"'(\[]*{_FEW}[*_\x00)\]]*(?:"
    r"[ \t\N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}]?:[*_\x00)\]]*(?=\s)"
    r"|[ \t]*\N{EM DASH}|[ \t]+(?:\N{EN DASH}|-{2,3})(?=\s)|---)",
    r"(?:[*_]{1,3}|\x00+)(?=\S)[^*_\n\x00]{1,60}(?:[*_]{1,3}|\x00+)(?=\s)",
    r"\[[^\[\]\n\x00]{1,60}\]\x00+(?=\s)",
    r"[*_\x00]*[^\W\d_]{1,12}[*_\x00]*\N{FULLWIDTH COLON}[*_\x00]*",
    r"[*_\x00]*[\N{LEFT BLACK LENTICULAR BRACKET}\N{LEFT TORTOISE SHELL BRACKET}"
    r"\N{FULLWIDTH LEFT SQUARE BRACKET}\N{FULLWIDTH LESS-THAN SIGN}][^\W_]{1,20}"
    r"[\N{RIGHT BLACK LENTICULAR BRACKET}\N{RIGHT TORTOISE SHELL BRACKET}"
    r"\N{FULLWIDTH RIGHT SQUARE BRACKET}\N{FULLWIDTH GREATER-THAN SIGN}][*_\x00]*",
))  # fmt: skip
#: What stands before one: a space, and a citation before it, but not a tag against its word.
_GAP = re.compile(r"(?:[\s\x00]*\s)?")
_BLANKED = re.compile(r"\x00*")
#: The marks and the tags a sentence opens on, and the mark of a block quote on a line between.
_OPENING = re.compile(
    r"(?:\n[ \t]{0,3}>|[\s\"'*_(\[\N{LEFT DOUBLE QUOTATION MARK}\N{LEFT SINGLE QUOTATION MARK}"
    r"\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}\N{INVERTED QUESTION MARK}]"
    rf"|<[A-Za-z][^<>\n]*>|{_TYPED_SPACE.pattern})*"
)
#: A note written in its place, whole: what follows it is no word of it.
_NOTE = re.compile(r"\^\[(?:[^\[\]]|\[[^\[\]]*\])*\]")
#: Where a key of the front matter starts, and what the one above it holds ends; and what opens
#: the text of one and is no part of it: a quotation mark, or the sign of a text over more lines.
_KEY = re.compile(r"(?m)^[ \t]*(?:-[ \t]+)?[\w-]+:(?=\s|$)")
_KEY_OPENS = re.compile(r"(?<=[:-])\s+(?:[\"']|[>|][-+0-9]*(?:[ \t]+#[^\n]*)?(?=[ \t]*\n))")
#: The remark YAML allows behind a value, up to its mark.
_REMARK = re.compile(
    r"(?m)^[ \t]*(?:-[ \t]+)?[\w-]+:[ \t]+(?:\"[^\"\n]*\"[ \t]+|'[^'\n]*'[ \t]+"
    r"|[^\s\"'|>#](?:[^\n#]|(?<=\S)#)*(?<=[ \t]))#"
)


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


def _opens(text: str, at: int) -> bool:
    """Whether a sentence may start at `at`, past its marks: on a capital, a letter of a script
    that has none, a figure, a formula or a citation."""
    first = _OPENING.match(text, at).end()
    char = text[first : first + 1]
    return char.isalnum() and not char.islower() or char in ("$", "@", "\\")


def _labelled(text: str, words: str, starts: Iterable[int]) -> Iterator[re.Match]:
    """Each label that stands at one of `starts`, in order, or after another label."""
    reached = blanked = -1
    for start in starts:
        # Many can stand in one comment, which is all blank here and is read once.
        if start < blanked:
            continue
        blanked = _BLANKED.match(words, start).end()
        at: int | None = start
        while at is not None and at > reached:
            reached = _GAP.match(words, at).end()
            labels = [label for pattern in _LABELS if (label := pattern.match(words, reached))
                      and _opens(text, label.end())]  # fmt: skip
            yield from labels
            at = min((label.end() for label in labels), default=None)


def _cuts(text: str, words: str) -> Iterator[int]:
    """Where one sentence, block or cell may end and another start."""
    found = {0, *_blocks_and_stops(text, words)}
    yield from found
    yield from (label.end() for label in _labelled(text, words, sorted(found)))


def _blocks_and_stops(text: str, words: str) -> Iterator[int]:
    """The same but for a label, which stands where one of these ends."""
    yield from (stop.end() for stop in _STOP.finditer(words) if _ends_one(words, stop))
    yield from (found.end() for found in _RUN_IN.finditer(text))
    yield from _blocks(text)


def _blocks(text: str) -> Iterator[int]:
    """Where a block or a cell ends or another starts."""
    for pattern in (_PARTED, _NOTE):
        for found in pattern.finditer(text):
            yield from found.span()
    yield from (found.end() for found in _HEADING.finditer(text))
    for line in _LINE.finditer(text):
        bars = [at for bar in _BAR.finditer(text, *line.span()) for at in bar.span()]
        yield from (line.start(), *bars, line.end()) if bars else ()
    front = front_matter_end(text)
    for key in _KEY.finditer(text, 0, front):
        yield from key.span()
    yield from (remark.end() - 1 for remark in _REMARK.finditer(text, 0, front))


@read_once
def parts_of(text: str) -> Parts:
    # Inline code is a part of its sentence, and `mask` leaves it.
    chars = list(mask(text))
    front = front_matter_end(text)
    chars[:front] = text[:front]
    for found in _ADDRESS.finditer(text):
        chars[found.start() : found.end()] = found.group()
    for pattern, until in ((_TYPED_SPACE, len(text)), (_QUOTED, len(text)), (_KEY_OPENS, front)):
        for found in pattern.finditer(text, 0, until):
            chars[found.start() : found.end()] = " " * len(found.group())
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
            whole = _shown(parts, parts.text, opened, first, last, closed)
    return whole


def _shown(
    parts: Parts, spaced: str, opened: int, first: int, last: int, closed: int
) -> str:
    """The part between `opened` and `closed` that the quote at `first` to `last` stands in,
    from its first word to its last and the marks typed against them, up to a space of
    `spaced`: the text as written, or its words, where what is typed for a space is one."""

    def against(at: int) -> bool:
        return not (spaced[at].isspace() or parts.words[at] in (NUL, "|"))

    before = _WORD.search(parts.words, opened, first)
    start = first if before is None else before.start()
    # The 18 of "^18^F-FDG" is no word by itself, and is a part of that one.
    figure = _LEADS_TO.search(parts.text, opened, start)
    start = start if figure is None else figure.start()
    while start > opened and against(start - 1):
        start -= 1
    end = max((found.end() for found in _WORD.finditer(parts.words, last, closed)), default=last)
    while end < closed and against(end):
        end += 1
    return laid(parts.text[start:end]).text


def wholes(text: str, start: int, end: int) -> list[tuple[int, str]]:
    """The whole parts `text[start:end]` stands in, each as a quote of it is compared, with
    where its first word stands in `text`: the sentences of one paragraph together, and a
    heading, a list's item and a cell each by itself.

    What is written for an author to send is cut only where a sentence does end. `left_out`
    cuts wherever one may, "read by J." before "Smith" too, so as to refuse no honest quote."""
    from manuscript_guard.text.latex.printed import POINTER

    values = [(one.start, one.end) for one in parse(text)[0] if one.namespace in INLINE_NAMESPACES]
    known = _filled(text, [*values, *(one.span() for one in re.finditer(POINTER, text))])
    parts = replace(parts_of(_filled(known, _in_print(known))), text=text)
    first, last = parts.worded(start, end)
    # A note in the midst of a sentence parts nothing of it but its own words.
    asides = [note.span() for note in _NOTE.finditer(text) if _in_a_sentence(text, note.start())
              and not (note.start() <= first and last <= note.end())]  # fmt: skip
    blocks = _outside(asides, _blocks(text))
    sentences = _sentences(known, parts.words, blocks)
    ends = [0, *_outside(asides, sentences), *blocks, len(text)]
    ends = sorted(set(ends))
    opened, closed = ends[bisect_right(ends, first) - 1], ends[bisect_left(ends, last)]
    edges = [opened, *(at for at in blocks if opened < at < closed), closed]
    # A listing or a formula holds no word, and is taken with its paragraph.
    held = [(begins, until) for begins, until in pairwise(edges)
            if _WORD.search(parts.words, begins, until)] or [(opened, closed)]  # fmt: skip
    front, found = front_matter_end(text), []
    for begins, until in held:
        low, high = parts.worded(begins, until)
        found.append((low, _said(parts, begins, low, high, until, until <= front)))
    return found


#: What prints with the words beside it, and which `parts_of` blanks: a raised number typed
#: against a word, "kg/m^2^" or "^18^F", and not one after a stop, which is a citation of the
#: sentence before; a lowered one; a link's address, after the words that hold it; an address in
#: angle brackets; and a work named in the text, "@smith2020 found", and not one in brackets.
#: A picture's words and a note's stand in brackets too, and may name one. Raised figures, and
#: the sign before them, are taken whole, since two after a stop are a citation of the sentence
#: before as one is.
_FIGURES = (
    "[\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT ZERO}"
    "\N{SUPERSCRIPT FOUR}-\N{SUPERSCRIPT MINUS}]"
)
_RAISED = (
    r"(?:\^\[?\d[\d,;\s\N{EN DASH}-]*\]?\^|<sup>[^<>]*</sup>"
    rf"|(?<!{_FIGURES}){_FIGURES}+(?!{_FIGURES}))"
)
#: One typed before a word.
_LEADS = rf"(?<![.,;:!?)\]}}]){_RAISED}"
_LEADS_TO = re.compile(rf"{_LEADS}\Z")
_IN_PRINT = re.compile(
    r"(?P<cited>(?<![!^])\[[^\[\]]*(?<![\w`])@\w[^\[\]]*\])"
    rf"|(?<=[^\W_]){_RAISED}|{_LEADS}(?=[^\W_])|<sub>[^<>]*</sub>"
    r"|(?<!!)\[[^\[\]\n]*\](?P<address>\([^()\n]*\))|<(?:https?://|mailto:|[^<>\s@/]+@)[^<>\s]+>"
    r"|(?<![\w`@])@\w(?:[\w:./#$%&+?~-]*[\w/])?"
)


def _in_print(text: str) -> Iterator[tuple[int, int]]:
    """Where what `_IN_PRINT` names stands in `text`, outside its comments."""
    said = COMMENT.sub(lambda found: NUL * len(found.group()), text)
    for found in _IN_PRINT.finditer(said):
        if not found["cited"]:
            yield found.span("address" if found["address"] else 0)


def _filled(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """`text` with a figure for each character of `spans`: a word of its sentence like another."""
    chars = list(text)
    for start, end in spans:
        chars[start:end] = "0" * (end - start)
    return "".join(chars)


#: The titles, the names of places and the months a capital or a figure follows, "Dr. Smith",
#: "St. Mary's", "Dec. 2021". They are no abbreviation for `left_out`: "They had MS. 12 women".
_BEFORE_A_NAME = re.compile(
    r"(?<![^\W_])(?:Drs?|Profs?|Pr|Mrs?|Ms|Mx|Mme|Mlle|Hr|Fr|Rev|Hon|Gen|Col|Capt|Lt|Sgt|Gov|Sen"
    r"|Jr|Sr|Ste?|Sta|Mt|Ft|Univ|Assoc|Bros|Co|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\Z"
)
#: A plain word in small letters, which seldom opens a sentence: "(age, etc.) were adjusted for",
#: "the std. error". "p53", "mRNA" and "p-Tau" may, and so may one with a mark on it, "*p* was".
_GOES_ON = re.compile(
    r"[\s\x00(\[]*[a-z\N{LATIN SMALL LETTER SHARP S}-\N{LATIN SMALL LETTER Y WITH DIAERESIS}]+"
    r"(?!\w|[-\N{NON-BREAKING HYPHEN}][A-Z\d])"
)
#: What is typed before a caption or a value and does not print with it.
_CAPTION = re.compile(r"(?im)^[ \t]*table:(?=\s)")


_BOLD = re.compile(r"(?:\*\*|__|<(?:b|strong)>).*?[^\W\d_]")


def stops(words: str) -> Iterator[int]:
    """Where a stop that no abbreviation has, nor a title before a name, ends a sentence of
    `words`."""
    for stop in _STOP.finditer(words):
        before = (max(0, stop.start() - _BACK), stop.start())
        if stop["stop"] != "." or not (
            _ABBREVIATED.search(words, *before) or _BEFORE_A_NAME.search(words, *before)
        ):
            yield stop.end()


def _sentences(text: str, words: str, blocks: Iterable[int]) -> Iterator[int]:
    """Where a sentence certainly ends: at a stop that no abbreviation has and no small letter
    follows, and after a label set in bold, a caption's "Table:" or a key of the front matter. A
    few words in italics may be a name, "*Escherichia coli* K12"."""
    ends = [end for end in stops(words) if not _GOES_ON.match(words, end)]
    yield from ends
    yield from (label.end() for label in _labelled(text, words, sorted({0, *blocks, *ends}))
                if _BOLD.match(text, *label.span()))  # fmt: skip
    yield from (found.end() for found in _CAPTION.finditer(text))
    yield from (key.end() for key in _KEY.finditer(text, 0, front_matter_end(text)))


def _in_a_sentence(text: str, at: int) -> bool:
    """Whether the note that opens at `at` stands in the midst of its sentence, "the rate^[Of
    the cohort.] rose"."""
    return at > 0 and text[at - 1] not in ".!?\"')]\n "


def _outside(spans: list[tuple[int, int]], cuts: Iterable[int]) -> list[int]:
    """The cuts that stand in none of `spans`, nor at the edge of one, in order."""
    starts = [start for start, _end in spans]
    return [at for at in sorted(set(cuts))
            if not (before := bisect_right(starts, at)) or spans[before - 1][1] < at]


#: What is typed behind a word and does not print with it: a note's mark, a note, an attribute, a
#: comment, a picture, the marks that close a heading. All else up to there is kept, a citation,
#: a raised figure, an address: "as in [1]." says nothing without it. An attribute is what pandoc
#: takes for one, an id, a class, a key, "-" or "=html", parted by spaces, and may stand against a
#: word; the braces of a formula, "CD4$^{+}$", or of a set, "{-1, 0, 1}", are none.
_ONE_ATTRIBUTE = (
    r"(?:#[^\s{}]+|\.[^\W\d][^\s{}]*|-|=\w+"
    r"|[\w:-]+=(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s{}\"']*))"
)
_NOT_PRINTED = re.compile(
    rf"\[\^{NOTE_LABEL}\]|\^\["
    rf"|(?<=[\])\s`])\{{[ \t]*{_ONE_ATTRIBUTE}(?:[ \t]+{_ONE_ATTRIBUTE})*[ \t]*\}}"
    r"|(?<![{^_\\])\{[ \t]*(?:[#.][^\W\d][^{}\n]*\}|-[ \t]*\}[ \t]*$)"
    r"|\{\{method\.|<!--|!\[|(?<=[ \t])#+[ \t]*$",
    re.MULTILINE,
)
_BRACKET = re.compile(r"\\.|[!^]?\[|\]|\n[ \t]*\n")
#: What stands against the bracket that closes a link's or a span's words. A note's mark and a
#: work named do not.
_AFTER_WORDS = re.compile(r"[({]|\[(?![\^@])")


@read_once
def _closers(text: str) -> dict[int, int]:
    """The brackets that close a note, a picture's words, a link's or a span's, each with where
    its words begin. The one that closes an interval, "(18, 65]", is none of them."""
    opened: list[re.Match[str]] = []
    closers = {}
    for one in _BRACKET.finditer(text):
        if one[0][0] == "\\":
            continue
        if one[0].isspace():
            opened = []
        elif one[0] != "]":
            opened.append(one)
        elif opened:
            start = opened.pop()
            if start[0] != "[" or _AFTER_WORDS.match(text, one.end()):
                closers[one.start()] = start.end()
    return closers


_CLOSES = re.compile(r"</(\w+)>")
#: A tag that opens against the first word.
_OPENED = re.compile(r"<(\w+)[^<>\n]*>[*_]*\Z")


def _said(parts: Parts, begins: int, first: int, last: int, until: int, front: bool) -> str:
    """A part from its first word to its end, "Cases (%)" and not "Cases", with all that
    prints there, and not what does not: `_NOT_PRINTED`, a tag closed that was opened before
    it, the bracket that closes a note or a picture's words, and in the front matter the
    quotation marks YAML has round a value. A tag closed inside it is quoted with its start."""
    text, end, closers = parts.text, last, _closers(parts.text)
    while end < until and parts.words[end] != "|" and not _NOT_PRINTED.match(text, end):
        closed = _CLOSES.match(text, end)
        if closed and f"<{closed[1]}" not in text[first:end] or closers.get(end, end) <= begins:
            break
        end += 1
    end = last + len(text[last:end].rstrip())
    tag = _OPENED.search(text, begins, first)
    start = tag.start() if tag and f"</{tag[1]}>" in text[first:end] else first
    said = _shown(parts, parts.words, begins, start, end, end)
    if front and said[-1:] == _opened_by(text, first) and _VALUE_ENDS.match(text, end):
        return said[:-1]
    return said


_VALUE_ENDS = re.compile(r"[ \t]*(?:#[^\n]*)?$", re.MULTILINE)


def _opened_by(text: str, at: int) -> str | None:
    """The quotation mark that opens the value of the front matter `at` stands in, or None."""
    opened = max(_KEY_OPENS.finditer(text, 0, at), key=re.Match.end, default=None)
    if opened is None or _KEY.search(text, opened.end(), at):
        return None
    return text[opened.end() - 1]
