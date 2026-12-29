"""Whether a sentence is new against the file the journal received, a Word document or a LaTeX
one, whose text is the printed paper's and not the manuscript's source (G13).

A round opened from the project as it was sent keeps the same source, and a quote is new where
that source does not hold it. A file holds what the paper printed: a citation as a number or a
name, a value in its place, a formula Word keeps out of its text. So the two are compared word
by word, and there are three answers.

- `OLD`: the file reads the same words, numbers and signs.
- `NEW`: every sentence of the file lacks a word or a number that the quote has, or has one that
  the quote lacks, at a place where nothing stands whose print is not known.
- `UNSURE`: all that differs may be print. A citation's number moves when a work is added before
  it, a table's when one is, and a sign or a space is read differently from one format to
  another. A person who can see both says whether the sentence is new, and that is signed.

What is not told for sure is `UNSURE` in both directions: to call an old sentence new would let
a false claim through to a journal, and to call a new one old would refuse a true one.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from heapq import nlargest
from itertools import pairwise
from typing import NamedTuple

from manuscript_guard.gates.whole import stops
from manuscript_guard.text.latex.printed import POINTER
from manuscript_guard.text.once import read_once

OLD, NEW, UNSURE = "old", "new", "unsure"
#: Why a sentence is `UNSURE`: a citation, a formula or a number that counts tables alone
#: differs; or signs and spaces alone; or each sentence was there, and not side by side.
PRINTED, SIGNS, APART = "printed", "signs", "apart"

# ------------------------------------------------------------------------- a text in tokens

#: The kinds of token: a word, a number, what is printed in a way the source does not say, a
#: letter by itself or of the Greek alphabet, and a sign.
_WORD, _NUMBER, _PRINTED, _LETTER, _SIGN = "word", "number", "printed", "letter", "sign"
#: Those that make a sentence another where they differ.
_WORDED = (_WORD, _NUMBER)
#: What parts two sentences of the file that are read together.
_END = "end"
#: What a source holds for something that prints otherwise: a citation, in brackets or in the
#: text, or typed by its number, in square brackets or raised; a formula; a note, and a note's
#: mark; a cross-reference; and a command of LaTeX left in the text.
_UNKNOWN = re.compile(
    r"\[[^\[\]]*(?<![\w`])@\w[^\[\]]*\]"
    r"|(?<![\w`@])-?@\w(?:[\w:./#$%&+?~-]*\w)?"
    r"|\$\$.+?\$\$|\$(?=\S)[^$\n]+?(?<=\S)\$(?!\d)"
    r"|\^\[[^\[\]]*\]|\[\^[^\]\s]+\]"
    r"|\[\d[\d,;\s\N{EN DASH}-]*\]|\^\d[\d,;\s\N{EN DASH}-]*\^"
    r"|[\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT ZERO}"
    r"\N{SUPERSCRIPT FOUR}-\N{SUPERSCRIPT NINE}]+"
    rf"|{POINTER}|\\[A-Za-z]+\*?",
    re.DOTALL,
)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
#: What is typed and does not print: a tag, an attribute, and a mark of emphasis.
_UNPRINTED = re.compile(
    r"</?[A-Za-z][^<>\n]*>|(?<=[\])\s])\{[^{}\n]*\}|(?<!\w)_|_(?!\w)"
)
#: The character that stands for the first of what `_UNKNOWN` finds, the next for the second.
_FIRST = 0x100000
_MARK = "[\U00100000-\U0010fffd]"
#: A token; not a mark of emphasis, of code or of a raised letter, nor a backslash before a
#: sign, which a source types and a star of significance prints.
_TOKEN = re.compile(rf"{_MARK}|-+|[^\W\d_]+|\d+(?:[.,]\d+)*|[^\s*`~^\\]")
#: Characters that take no room: a soft hyphen, and those that join or part letters unseen.
_UNSEEN = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
_ALIKE = str.maketrans({
    "\N{LEFT SINGLE QUOTATION MARK}": "'", "\N{RIGHT SINGLE QUOTATION MARK}": "'",
    "\N{LEFT DOUBLE QUOTATION MARK}": '"', "\N{RIGHT DOUBLE QUOTATION MARK}": '"',
    "\N{HYPHEN}": "-", "\N{NON-BREAKING HYPHEN}": "-", "\N{MINUS SIGN}": "-",
    "\N{FIGURE DASH}": "-", "\N{EN DASH}": "-", "\N{EM DASH}": "-",
})  # fmt: skip
#: A word before a number that counts the paper's own displays or parts, which moves when one
#: is added: the number says nothing of whether the sentence is new.
_COUNTED = frozenset((
    "table", "tables", "figure", "figures", "fig", "figs", "section", "sections", "sec", "secs",
    "equation", "equations", "eq", "eqs", "appendix", "appendices", "box", "boxes",
    "supplementary", "supplement", "panel", "panels", "chapter", "chapters", "reference",
    "references", "ref", "refs",
))  # fmt: skip
#: What parts two such numbers: "Tables 2 and 3".
_BETWEEN = frozenset(("and", "or", "to"))
#: A year, which a citation by name prints.
_YEAR = re.compile(r"(?:1[89]|20)\d\d")
#: How many of the file's sentences are looked at for each of the quote's, those that share the
#: most words with it, and how many in a row are read as one, where a stop inside a sentence was
#: taken for its end.
_LOOKED_AT, _TOGETHER = 6, 3
#: The most words a citation by name prints for each year in it.
_NAMED = 8


#: What a sentence holds one of: a letter or a figure.
_READ = re.compile(r"[^\W_]")


class Token(NamedTuple):
    kind: str
    #: The token as it is compared; what prints otherwise, as its source has it.
    text: str


@dataclass(frozen=True)
class Newness:
    """What the file the journal received says of a quote: `OLD`, `NEW` or `UNSURE`; and, where
    it is unsure, why and the words of the file that come nearest."""

    answer: str
    why: str | None = None
    nearest: str | None = None


class _Text(NamedTuple):
    """A text with one character for each thing in it that prints otherwise, and those things."""

    text: str
    printed: tuple[str, ...] = ()


def _as_source(text: str) -> _Text:
    """`text`, a source, with what it holds that prints otherwise set apart, and without what
    does not print."""
    held: list[str] = []

    def mark(found: re.Match[str]) -> str:
        held.append(" ".join(found.group().split()))
        return f" {chr(_FIRST + min(len(held) - 1, 0xFFFD))} "

    text = _UNKNOWN.sub(mark, _COMMENT.sub("", text))
    return _Text(_UNPRINTED.sub("", text), tuple(held))


def _tokens(text: str, printed: tuple[str, ...] = ()) -> tuple[Token, ...]:
    """The words, the numbers and the signs of `text`, in order, as they are compared."""
    text = unicodedata.normalize("NFKC", text.translate(_UNSEEN)).translate(_ALIKE).casefold()
    found = []
    for one in _TOKEN.findall(text):
        if ord(one[0]) >= _FIRST:
            found.append(Token(_PRINTED, printed[ord(one) - _FIRST]))
        elif one[0].isdigit():
            found.append(Token(_NUMBER, re.sub(r",(?=\d{3}(?!\d))", "", one)))
        elif one[0].isalpha():
            greek = unicodedata.name(one[0], "").startswith("GREEK")
            found.append(Token(_LETTER if len(one) == 1 or greek else _WORD, one))
        else:
            found.append(Token(_SIGN, one[0]))
    return tuple(found)


def _lone(text: str) -> list[str]:
    """The sentences of `text`, those of each line apart, as they are read. What stands after a
    stop with no word or number of its own, a citation, is of the sentence it closes."""
    found: list[str] = []
    for line in text.split("\n"):
        opens = len(found)
        for start, end in pairwise([0, *stops(line), len(line)]):
            one = line[start:end].strip()
            if _READ.search(one) or len(found) == opens:
                found.append(one)
            elif one:
                found[-1] += f" {one}"
    return [one for one in found if one]


def _worded(tokens: tuple[Token, ...]) -> tuple[Token, ...]:
    return tuple(one for one in tokens if one.kind != _SIGN)


def _bare(tokens: tuple[Token, ...]) -> tuple[Token, ...]:
    """The tokens without the signs they open or close on, a quote's stop among them."""
    held = [at for at, one in enumerate(tokens) if one.kind != _SIGN]
    return tokens[held[0] : held[-1] + 1] if held else ()


# ---------------------------------------------------------------------- the file's sentences


class _Piece(NamedTuple):
    """One sentence of the file, or a few in a row, an `_END` between them: as it reads, and its
    words."""

    shown: str
    worded: tuple[Token, ...]
    counted: Counter


class _Sent(NamedTuple):
    tokens: tuple[Token, ...]
    pieces: tuple[_Piece, ...]


@read_once
def _sent(text: str, source: bool) -> _Sent:
    """The file's text as it is compared, and its sentences, each and with those after it, the
    shortest first."""
    read = _as_source(text) if source else _Text(text)
    lone, pieces = _lone(read.text), []
    words = [_worded(_tokens(one, read.printed)) for one in lone]
    for at in range(len(lone)):
        worded: tuple[Token, ...] = ()
        for until in range(at + 1, min(at + _TOGETHER, len(lone)) + 1):
            worded += ((Token(_END, ""),) if worded else ()) + words[until - 1]
            if words[until - 1]:
                shown = _shown(" ".join(lone[at:until]), read.printed)
                pieces.append(_Piece(shown, worded, Counter(worded)))
    pieces.sort(key=lambda piece: len(piece.worded))
    return _Sent(_tokens(read.text, read.printed), tuple(pieces))


def _shown(text: str, printed: tuple[str, ...]) -> str:
    """A sentence of the file as a person reads it, each mark the thing it stands for."""
    text = re.sub(_MARK, lambda found: printed[ord(found.group()) - _FIRST], text)
    return " ".join(text.replace(POINTER, "\N{HORIZONTAL ELLIPSIS}").split())


def _holds(tokens: tuple[Token, ...], wanted: tuple[Token, ...]) -> bool:
    """Whether `wanted` stands in `tokens`, one after the other."""
    many = len(wanted)
    return any(tokens[at : at + many] == wanted
               for at, one in enumerate(tokens) if one == wanted[0])  # fmt: skip


# ------------------------------------------------------------------------------ the question


def newness(quote: str, sent: str, *, source: bool = False) -> Newness:
    """Whether `quote`, words of the manuscript as its source writes them with its values filled
    in, is new against `sent`, the text of the file the journal received: `source` where that is
    a source too, a LaTeX file's, and not what a Word document prints."""
    held, mine = _sent(sent, source), _as_source(quote)
    whole = _bare(_tokens(*mine))
    if not whole:
        return Newness(NEW)
    # A quote is one sentence or more, however its lines are wrapped.
    parts = (_bare(_tokens(one, mine.printed)) for one in _lone(" ".join(mine.text.split())))
    found = [_of_one(part, held) for part in parts if part]
    if any(one.answer == NEW for one in found):
        return Newness(NEW)
    unsure = next((one for one in found if one.answer == UNSURE), None)
    if unsure is not None:
        return unsure
    if _holds(held.tokens, whole):
        return Newness(OLD)
    return Newness(UNSURE, APART, " ... ".join(one.nearest or "" for one in found))


def _of_one(quote: tuple[Token, ...], sent: _Sent) -> Newness:
    """The same of one sentence."""
    worded = _worded(quote)
    if _holds(sent.tokens, quote):
        shown = next((piece.shown for piece in sent.pieces
                      if worded and _holds(piece.worded, worded)), None)  # fmt: skip
        return Newness(OLD, nearest=shown)
    counted = Counter(one for one in worded if one.kind != _PRINTED)
    alike = [(len(piece.worded), why, piece.shown) for piece in _nearest(counted, sent.pieces)
             if (why := _but_for_print(worded, piece.worded)) is not None]  # fmt: skip
    if not alike:
        return Newness(NEW)
    _length, why, shown = min(alike)
    return Newness(UNSURE, why, shown)


def _nearest(counted: Counter, pieces: tuple[_Piece, ...]) -> list[_Piece]:
    """The file's sentences that share the most with the quote, the shortest of them first."""
    scored = (((counted & piece.counted).total(), -len(piece.worded), -at)
              for at, piece in enumerate(pieces))  # fmt: skip
    best = nlargest(_LOOKED_AT, (score for score in scored if score[0]))
    return [pieces[-at] for _shared, _length, at in best] or list(pieces[:1])


def _but_for_print(quote: tuple[Token, ...], sent: tuple[Token, ...]) -> str | None:
    """Why the two may be one sentence, printed otherwise, or None where a word or a number
    makes them two. What `sent` has before the quote's first word and after its last is
    another sentence's, read with it."""
    matched = SequenceMatcher(None, quote, sent, autojunk=False).get_matching_blocks()
    held = [one for one in matched if one.size]
    if not held:
        # Nothing but what is printed otherwise: a cell that holds a citation alone.
        return PRINTED if all(one.kind == _PRINTED for one in quote) else None
    first, last = held[0], held[-1]
    # Before the quote's first word and after its last, as many words of the file as the quote
    # has there.
    edges = [(0, first.a, max(0, first.b - first.a), first.b)]
    edges += [(one.a + one.size, after.a, one.b + one.size, after.b)
              for one, after in pairwise(held)]  # fmt: skip
    ends, stop = last.a + last.size, last.b + last.size
    edges.append((ends, len(quote), stop, min(len(sent), stop + len(quote) - ends)))
    reasons = {_alike(quote, low, high, sent[start:until])
               for low, high, start, until in edges if low != high or start != until}  # fmt: skip
    return None if None in reasons else PRINTED if PRINTED in reasons else SIGNS


def _alike(
    quote: tuple[Token, ...], begins: int, ends: int, other: tuple[Token, ...]
) -> str | None:
    """Why `quote[begins:ends]` and what the file has in its place may be one thing, printed
    otherwise; None where they are two."""
    mine = quote[begins:ends]
    printed = any(one.kind == _PRINTED for one in quote[max(0, begins - 1) : ends + 1])
    if _joined(mine) == _joined(other):
        return PRINTED if printed else SIGNS  # "data set" and "dataset", "1 234" and "1234"
    counting = _counts(quote[:begins])
    own = [one for one in _uncounted(mine, counting) if one.kind in _WORDED]
    if own:
        # A citation's raised number is read with the number before it: "12.3" and "12.34".
        glued = printed and len(own) == 1 and own[0].kind == _NUMBER and any(
            one.kind == _NUMBER and one.text.startswith(own[0].text) for one in other)  # fmt: skip
        return PRINTED if glued else None
    if any(_reads_on(run) for run in _runs(other)[1:]):
        return None
    theirs = [one for one in _uncounted(other, counting) if one.kind in _WORDED]
    # A citation taken out: numbers alone, or names and a year.
    years = sum(_YEAR.fullmatch(one.text) is not None for one in theirs)
    cited = len(theirs) <= _NAMED * years or all(
        one.kind == _NUMBER and "." not in one.text for one in theirs)  # fmt: skip
    return PRINTED if printed or cited else None


def _runs(tokens: tuple[Token, ...]) -> list[list[Token]]:
    """The tokens of each sentence apart."""
    found: list[list[Token]] = [[]]
    for one in tokens:
        if one.kind == _END:
            found.append([])
        else:
            found[-1].append(one)
    return found


def _reads_on(run: list[Token]) -> bool:
    """Whether what stands after a stop is another sentence's, and not the rest of a citation,
    whose stop, "Smith et al. 2020", was taken for a sentence's: words, and no number."""
    kinds = {one.kind for one in run}
    return _WORD in kinds and _NUMBER not in kinds


def _joined(tokens: tuple[Token, ...]) -> str:
    return "".join(one.text for one in tokens if one.kind != _PRINTED)


def _counts(before: tuple[Token, ...]) -> bool:
    """Whether a number after these tokens counts a display or a part: "Figure S", "Tables 2
    and"."""
    for one in reversed(before):
        if one.kind not in (_NUMBER, _LETTER) and one.text not in _BETWEEN:
            return one.text in _COUNTED
    return False


def _uncounted(tokens: tuple[Token, ...], counting: bool) -> Iterator[Token]:
    """The tokens but each number that counts a display or a part, "Table 2", with the letter
    beside it: "Figure S1", "Table 2A". `counting` where what stands before them ends on one."""
    for one in tokens:
        if counting and one.kind in (_NUMBER, _LETTER):
            continue
        counting = one.text in _COUNTED or counting and one.text in _BETWEEN
        yield one
