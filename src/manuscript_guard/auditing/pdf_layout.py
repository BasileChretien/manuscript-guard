"""A PDF's lines rebuilt into paragraphs from where each word is set, for G6 and G14.

`auditing.pdf` reads a PDF's text a line of the PDF to a line, with no paragraph: a section
is one block from heading to heading, a legend's or a table's words are the text's, and a
sentence broken by a column, a page or a float meets nothing of itself again. Here the same
lines are read from where poppler's `pdftotext -bbox-layout` sets each word on its page, and
put back together by position (the design of 2026-11-26 and the author's answers to it):

- a word's format characters (a zero-width non-joiner after "1. Introduction") are dropped;
- the lines on one baseline a word's gap or two apart are made one, where they are lines of
  blocks of one line or of one block: a justified "Keywords:" line, a table's row;
- a line drawn again over itself is read once (`OVERLAID`);
- what a page repeats is taken out: the lines in the top or the bottom `BAND` of a page
  whose words, digits read alike, stand there on `RUNNING_SHARE` of the pages, and the
  same words standing first or last on another page; a number
  alone there, the page's; and a column of numbers alone beside the text, the margin's line
  numbers, each kept as the printed number of the line on its baseline;
- the publisher's sidebar beside a first page's text, its blocks set small and narrow, found
  by where they stand and how they are set (`_sidebar`; Basile's go-ahead of 2026-12-14);
  and on every page, each block that opens on a publisher's label, "Copyright:", "How to
  cite this article:", "Received: 3 May 2024", and a revised version's amendments as F1000
  sets them over its text, under "Amendments from Version 1" (`_by_label`; Basile,
  2026-12-15, "Place and label", "Take it out", "Add both labels"), are taken out, each
  block's lines kept apart (`Layout.taken`) and its blocks counted in the report;
- the blocks of a page are read in bands cut by the blocks that cross its middle, and in
  each band the left column top to bottom, then the right: poppler's own flow order put a
  right column before the left on a real paper;
- a block whose first line opens on a display's label, "Figure 2.", "Fig. 2", "Table 1:",
  is a legend; the display's own text is the narrow short blocks after it (cells, labels),
  the blocks after it set at its size (a superscript's height left out), those in a row
  with its cells, and, before a figure's legend, the narrow short blocks just above it (the
  figure's own words). Each display is read as a display, as in a Word paper; a figure's
  own words stay with its legend (the author, 2026-11-26, answers 2 and 3);
- a table's cells set as a grid, three rows or more of two cells or more one under the
  other on the same left edges, are its table's, read one after the other where the first
  is read: under a legend, they are its display; with none, a display of their own, which
  goes on where a grid opens the next page; and the text beside a legend read before the
  cells under it is read before the legend. Each cell is a paragraph of its own, so that no
  long form, "Mass Index (BMI)", and no sign, "P <.001", runs from one cell into the next
  (the tables fix, the author's go-ahead of 2026-12-14);
- a paragraph ends where a line ends short of its block's right edge on a stop, and at a
  block's end, unless the block ends without one: then the next body block goes on with the
  paragraph across the column, the page and any display between, which is read after it;
- a small number raised above a word's line after the word, "shown 2-4", is a citation set
  as a superscript, which G6 reads as one (answer 6).

Each line that is kept stays a line, placed by its page and its line counted down the page
in reading order, left column first, with the number the PDF prints beside it where it
prints one (answer 5). Only poppler's pdftotext gives the place of each word: Xpdf's has no
`-bbox-layout` (`reporting.rows.knows_no_bbox`), and where it is the one found the audit
reads the PDF's lines as before and says why (answer 1). The program is the one asked for
each word's place (`pdf_program.places_program`): the one `MANUSCRIPT_GUARD_POPPLER` names,
else the first poppler on PATH, else the first pdftotext there, each where it runs
(docs/install.md). Every other reader of a PDF's text keeps `auditing.pdf`'s reading, by the
first pdftotext on PATH that runs (answer 4).

The markup is read by pattern, as `proof.reading` reads markup, never by an XML parser.
"""

from __future__ import annotations

import collections
import hashlib
import html
import math
import re
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard import pdf_program
from manuscript_guard.findings import cut
from manuscript_guard.said import say

#: The variable that names a pdftotext, asked before PATH for each word's place
#: (`pdf_program`).
POPPLER = pdf_program.POPPLER

#: Two words poppler sets apart are one where the gap between them is under this share of
#: the line's words' height: a word kerned in two, "T" and "U1_effect", touching. A thin
#: space, a tenth of the height or so, "N = 168", "18 years", is a space.
JOINED = 0.03
#: Two words set at two sizes, their heights more than `SAME_SIZE` of the larger apart, are
#: one where the gap between them is under this share of the line's height: a heading set
#: in small capitals, "R" and "EFERENCES" half a point on (tex-cs-lg-B2). A paragraph left
#: open at the text's size goes on into no block whose words are set smaller than the
#: text's lines by more than `SAME_SIZE` (`_Flow.body`): a journal's editorial history set
#: smaller at the next page's head is no part of the list of abbreviations that ended the
#: page (pdf-pubh-C3). Words, not lines: a line's height is its tallest glyph's, a
#: checkbox's or a superscript's.
CAPITALS = 0.1
SAME_SIZE = 0.1
#: The top and the bottom share of a page a running head or foot stands in.
BAND = 0.075
#: A line in a page's band is a running one where its words, digits read alike, stand in
#: the same band on this share of the pages, and on two at least.
RUNNING_SHARE = 0.3
#: How near, in points, a line drawn again over another stands to it: read once.
OVERLAID = 6.0
OVERLAID_ACROSS = 20.0
#: How far a block must reach past the middle of the page, in points, to cross it.
CROSSING = 15.0
#: A block is narrow below this share of the text's usual block width, and short where
#: each of its lines has fewer characters than `SHORT_LINE` and it has `FRAGMENT_LINES`
#: lines at most: a table's cell, a figure's label.
NARROW = 0.45
SHORT_LINE = 45
FRAGMENT_LINES = 6
#: A block is set small where its lines' mean height is below this share of the body's.
SMALL = 0.82
#: A block is set at a legend's size where its height is within this of the legend's, in
#: points, and the legend is smaller than the body by `SMALLER` at least.
LEGEND_SIZE = 0.35
SMALLER = 0.3
#: A line ends short of its block where it ends this share of the block's width before its
#: right edge, and `SHORT_END` points at least.
SHORT_SHARE = 0.12
SHORT_END = 18.0
#: Lines on one baseline are made one where they stand within `BASELINE` points of it, are
#: set within `SAME_HEIGHT` of one height, and the gap between them is under this many of
#: their height.
BASELINE = 2.0
SAME_HEIGHT = 2.5
GAP = 3.0
#: A block that opens on a display's label goes on with the sentence left open on the line
#: above it where it stands no further below that line than this many times the space the
#: paragraph's lines stand one below the other (`_Flow.continues`).
PITCH = 1.25
#: A narrow short block stands right under a display, and is its own, where its top is
#: within this many of the body's line heights below the display's lowest block.
UNDER = 3.0
#: A page is set in two columns where a block of this many lines stands on each side of
#: its middle.
COLUMN_LINES = 3
#: A superscript is set below this share of its line's height, its foot this share of the
#: height above the line's foot.
RAISED_HEIGHT = 0.8
RAISED_FOOT = 0.15
#: How far, in points, a margin's number may stand outside the text's edge and still be
#: beside it; how far before its line's first word a column's own number stands, at most;
#: and how many margin numbers a page shows at least for them to be read as its lines'.
MARGIN = 2.0
GUTTER = 30.0
MARGIN_RUN = 3
#: The fewest words a line of the text has, numbers at its ends aside, for its words to
#: set the text's edges.
WORDY = 3
#: A block of the first page set small is the publisher's sidebar no wider than this share
#: of the text's usual block width (`_sidebar`): an Abstract set small in a column is wider.
SIDEBAR = 0.8
#: A block beside nothing joins the sidebar where it stands within this many of the text's
#: line heights above or below a block of it (`_sidebar`).
SIDEBAR_REACH = 3.0
#: A date as a publisher's dates set one, its year in it, of two figures or four: a day and
#: a month's name, whole or cut short, "3 May 2024", "Jan. 12, 2024", "10 Mar 17", or a date
#: in numbers, the same mark between its parts (`_IN_NUMBERS`), "2024-05-03", "03/05/2024",
#: "03-10-22" (a hyphen proper or a non-breaking one among them); not a count, "2 doses",
#: "120 (35%)", nor a dose, "1.5-2.25 mg/kg", "0.5-10 IU/kg", "1.8-20 Gy".
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
          r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?")
_FULL_YEAR = r"(?:1[89]|20)\d\d"
_YEAR = rf"(?:{_FULL_YEAR}|\d\d)\b"
_PART = "[-/.\u2010\u2011]"
_IN_NUMBERS = (rf"{_FULL_YEAR}(?P<iso>{_PART})\d{{1,2}}(?P=iso)\d{{1,2}}\b"
               rf"|\d{{1,2}}(?P<parts>{_PART})\d{{1,2}}(?P=parts){_YEAR}")
_DATE = (rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\s*,?\s*{_YEAR}"
         rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s*{_YEAR}|{_IN_NUMBERS})")
#: What follows a publisher's date: the line's end; a mark that parts it from the next date or
#: label, "; accepted", " / Accepted", " | ", " • ", " · ", " – Accepted:", " © The
#: Author(s)" (`_PARTS`); the next label, "Accepted:", "Peer-review started", "Revised 3
#: June"; or a comma or a stop and then the line's end, a capital or a dates label, ",
#: accepted"; not a sentence of the text going on, "Published 12 May 2020, the guidance".
_PARTS = "[;/|\u2022\u00b7\u2013\u2014\u00a9]"
_AFTER = (rf"(?=\s*$|\s*{_PARTS}|\s+(?-i:[A-Z])"
          r"|\s*[,.]\s*(?:$|(?-i:[A-Z])|(?:received|revised|accepted|published|available)\b))")
_DATED = _DATE + _AFTER
#: A dates label alone on its line with its colon, its date on the next.
_DATE_NEXT = r"\s*:\s*$"
#: What a block of the publisher's matter opens on, on any page (`_by_label`; Basile,
#: 2026-12-15, "Place and label"): a licence or a copyright, "©", "Copyright:", "Copyright ©
#: 2024", "Open Access This article is licensed", "This is an open access article"; how to
#: cite the paper, "How to cite this article", "Cite this article as", "Citation:"; its
#: editors and reviewers, "Academic Editor(s):", "Edited by:", "Reviewed by:"; and its
#: dates, "Received: 3 May 2024", "Accepted 3 May 2024", "Published online: 3 May 2024",
#: each with a date and its year after it (`_DATED`), a colon between or not, or with a colon
#: and nothing after it, its date on the next line (`_DATE_NEXT`). Each opens on
#: a capital (`_by_label`), and a label whose words a sentence of the text may open on,
#: "Copyright law", "Citation counts", "Reviewed by two of us", "Published reports", has a
#: colon or a date after it.
PUBLISHER_LABEL = re.compile(
    r"(?:©"
    r"|copyright\s*(?::|©|\(c\)|\d{4}\b)"
    r"|open\s+access\s+this\s+(?:article|work|book|chapter)\s+is\b"
    r"|this\s+(?:is\s+an\s+open[\s-]access\s+article"
    r"|(?:article|work)\s+is\s+(?:an\s+open[\s-]access\s+article|licensed|distributed)\b)"
    r"|(?:how\s+to\s+cite|cite)\s+this\s+(?:article|paper)\b"
    r"|citation\s*:"
    r"|academic\s+editor(?:s|\(s\))?\s*:|(?:edited|reviewed)\s+by\s*:"
    rf"|(?:received|accepted|published)(?:\s+online)?"
    rf"(?:{_DATE_NEXT}|(?:\s*:\s*|\s+(?:on\s+)?){_DATED})"
    r")",
    re.IGNORECASE,
)
#: The label of the amendments F1000 sets over a revised version's text, "REVISED Amendments
#: from Version 1", the whole of its block's first line, in F1000's capitals (`_by_label`;
#: Basile, 2026-12-15, "Add both labels"): it and the blocks under it set smaller than the
#: text are the publisher's matter. A sentence that opens on its words, "Amendments from
#: Version 1 to Version 2 added a visit", is the text's, and so is one broken after them,
#: its next line in lower case (`_amendments`).
AMENDMENTS = re.compile(r"(?:REVISED\s+)?Amendments\s+from\s+Version\s+\d+$")
#: A table's grid (`_grids`): rows one under the other, each within `GRID_REACH` of the
#: text's line heights under the row above, `GRID_ROWS` of them or more of two cells or
#: more side by side on one top (within `BASELINE`), set small or narrow and short, and
#: narrower than `GRID_WIDE` of the text's usual line, as a reference list's entry beside
#: its number or beside the next column's entry is not; two of such a row's cells' left
#: edges, or a row of one cell's, within `ALIGN` points of a left edge of the rows above
#: (`_grid_row`).
GRID_ROWS = 3
GRID_REACH = 4.0
GRID_WIDE = 0.8
ALIGN = 3.0

#: A display's label at the start of a legend's first line: with a stop, a colon or a bar
#: after it, a dash before a capital, "Figure 1—Title", "Figure 1 – Title", or alone
#: (`TIGHT`); or with a title after it that opens on a word of a capital
#: and another letter, a bracket or panels' letters before it or not, "Fig. 2 Three
#: classes", "Fig. 3 (a) Schematic" (`TITLED`), where a paragraph of the text goes on in
#: lower case, "Figure 2 (A) shows", "Table 1 (n = 300) gives", "Figure 1 A and B show"
#: (`_labelled`).
_LABEL = (r"^(?:Supplementary\s+|Suppl\.?\s+|Extended\s+Data\s+)?"
          r"(?:Figure|Fig\.?|FIGURE|FIG\.?|Table|TABLE|Scheme|Box|Chart)\s*S?\d+[A-Za-z]?")
_DASHED = r"\s*\N{EM DASH}\s*(?=[A-Z])|\s+[\N{EN DASH}-]\s*(?=[A-Z])"
LABEL = re.compile(_LABEL + rf"(?:\s*[.:|]|{_DASHED}|\s+[A-Z(]|\s*$)")
TIGHT = re.compile(_LABEL + rf"(?:\s*[.:|]|{_DASHED}|\s*$)")
TITLED = re.compile(_LABEL + r"(?:\s*\([^)]{0,40}\))?"
                    r"(?:\s+[A-Z](?:\s*(?:,|and|&|-|\N{EN DASH})\s*[A-Z])*(?=\s))?"
                    r"\s+[A-Z][A-Za-z0-9]")
#: A label that is a figure's, whose own words above it are its.
FIGURE = re.compile(r"^(?:Supplementary\s+)?(?:Figure|Fig|FIGURE|FIG|Scheme|Chart)\b")
#: A number alone, as a margin numbers a line.
LONE_NUMBER = re.compile(r"^\(?\d{1,5}\)?$")
#: A page's number alone: "12", "Page 12", "12 of 20".
PAGE_NUMBER = re.compile(r"^(?:page\s+)?\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?$", re.IGNORECASE)
#: A line that ends a sentence: on a stop, a bracket or a quotation mark after it, or a
#: superscript citation after the stop.
STOP = re.compile(r"[.!?:;][)\]\"'\N{RIGHT SINGLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]*$"
                  r"|(?<=[A-Za-z)\]])[.!?]\s*\d{1,3}(?:[,\N{EN DASH}-]\d{1,3})*$")
#: A superscript citation's words: numbers, commas and dashes.
CITATION = re.compile(r"^\d{1,3}(?:[,\N{EN DASH}\N{EM DASH}-]\d{1,3})*,?$")
#: What a superscript citation follows: a word of three letters or more, or a stop.
CITED = re.compile(r"[A-Za-z]{3}[)\].,;:]?$|[.,;:)]$")

_PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)
#: A box's corners, which poppler gives below zero for text set off the page.
_BOX = r'xMin="(-?[\d.]+)" yMin="(-?[\d.]+)" xMax="(-?[\d.]+)" yMax="(-?[\d.]+)"'
_BLOCK = re.compile(rf"<block {_BOX}>(.*?)</block>", re.S)
_LINE = re.compile(rf"<line {_BOX}>(.*?)</line>", re.S)
_WORD = re.compile(rf"<word {_BOX}>(.*?)</word>", re.S)


class NotRebuilt(Exception):
    """A PDF whose paragraphs are not rebuilt here, and why, said as a sentence's end."""


@dataclass
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    #: Whether it is a citation set as a superscript (`_raised`).
    raised: bool = False


@dataclass
class Line:
    x0: float
    y0: float
    x1: float
    y1: float
    words: list[Word]
    #: The number the PDF prints beside it, in its margin.
    number: int | None = None
    #: Its line counted down its page in reading order, from 1.
    line: int = 0

    @property
    def text(self) -> str:
        """Its words, a space between two of them but where poppler set them apart with no
        gap between (`JOINED`): a kerned "T" and "U1_effect" are "TU1_effect", as its text
        reading prints them."""
        return "".join(self._spaced(word.text for word in self.words))

    @property
    def cited(self) -> str:
        """Its words with each superscript citation bracketed after the word before it."""
        said = [f"[{word.text.rstrip(',')}]" if word.raised and at else word.text
                for at, word in enumerate(self.words)]  # fmt: skip
        out = list(self._spaced(said))
        for at, word in enumerate(self.words):
            if word.raised and at:
                out[at] = out[at].lstrip()
        return "".join(out)

    @property
    def turned(self) -> bool:
        """Whether it is set turned a quarter, as a figure's y-axis label is: each two of
        its words in a row one above the other, apart up the page and overlapping across
        it by more than half the narrower's width. A level line's two words in a row stand
        on one baseline, so never one above the other."""
        return len(self.words) > 1 and all(
            (before.y1 <= word.y0 or word.y1 <= before.y0)
            and min(before.x1, word.x1) - max(before.x0, word.x0)
            > 0.5 * min(before.x1 - before.x0, word.x1 - word.x0)
            for before, word in zip(self.words, self.words[1:], strict=False))  # fmt: skip

    def _spaced(self, texts):
        """Each of `texts`, the words' in order, with the space before it that stands
        before its word: the gap between two words and their size measured along the line
        and across it, so up the page and across it in a turned line (`turned`)."""
        turned = self.turned
        sizes = [_across(word, turned) for word in self.words]
        middle = sorted(sizes)[len(sizes) // 2]
        least, capitals = JOINED * middle, CAPITALS * middle
        for at, text in enumerate(texts):
            word = self.words[at]
            gap = _along(self.words[at - 1], word, turned) if at else 0.0
            close = at and not word.raised and (gap < least or (
                gap < capitals and not _sized_alike(sizes[at], sizes[at - 1])))
            yield text if not at or close else " " + text

    @property
    def height(self) -> float:
        return self.y1 - self.y0


def _across(word: Word, turned: bool) -> float:
    """A word's size: its height, or its width in a turned line (`Line.turned`)."""
    return word.x1 - word.x0 if turned else word.y1 - word.y0


def _along(before: Word, word: Word, turned: bool) -> float:
    """How far `word` stands from the word before it along their line, below nothing where
    the two overlap: across the page, or up or down it in a turned line."""
    if turned:
        return max(word.y0 - before.y1, before.y0 - word.y1)
    return word.x0 - before.x1


def _sized_alike(one: float, other: float) -> bool:
    """Whether two heights are one size's, within `SAME_SIZE` of the larger."""
    return abs(one - other) <= SAME_SIZE * max(one, other)


@dataclass
class Block:
    x0: float
    y0: float
    x1: float
    y1: float
    lines: list[Line]

    @property
    def height(self) -> float:
        return sum(line.height for line in self.lines) / len(self.lines)


@dataclass
class Page:
    number: int
    width: float
    height: float
    blocks: list[Block] = field(default_factory=list)


@dataclass(frozen=True)
class Row:
    """A line kept, in the order G6 and G14 read them: its page, its line counted down that
    page in reading order, the number the PDF prints beside it, its words, its words with
    superscript citations bracketed, its paragraph's number, and the display it is of, an
    index into `Layout.displays`, or None in the text."""

    page: int
    line: int
    printed: int | None
    text: str
    cited: str
    paragraph: int
    display: int | None = None


@dataclass(frozen=True)
class Layout:
    """A PDF's lines as rebuilt: `rows` in reading order; `displays` the kind of each,
    "figure" or "table"; `furniture` what was taken out, once each; `running` each running
    head and foot taken out, `(page, "head" or "foot", text)`; the number of pages;
    `taken`, each block taken out as the publisher's matter, its lines; and `labelled`, how
    many of those were taken by the label they open on (`_by_label`), the rest being the
    first page's sidebar (`_sidebar`)."""

    rows: tuple[Row, ...]
    displays: tuple[str, ...]
    furniture: tuple[str, ...]
    running: tuple[tuple[int, str, str], ...]
    pages: int
    taken: tuple[str, ...] = ()
    labelled: int = 0


# ------------------------------------------------------------------ the program


def program() -> str | None:
    """The pdftotext asked for each word's place (`pdf_program.places_program`): the one
    `POPPLER` names, else the first poppler on PATH, else the first pdftotext there, each
    where it runs; None where none is there or none reads a PDF."""
    return pdf_program.places_program()


#: What pdftotext wrote of a PDF with each word's place and which it is, or why it wrote
#: nothing, by the file, its contents and the program. An audit asked it of each PDF twice,
#: for where the lines of a reference list are set and for the paragraphs rebuilt, and each
#: asking ran pdftotext over the whole paper again. Kept for the process, as `auditing.pdf`
#: keeps a PDF's text; `forget` drops it. Only an answer is kept: a pdftotext that did not
#: answer in time or did not start is run again at the next asking, as `pdf_program` asks
#: again one that did not start.
_MARKED: dict[tuple, tuple[str, str] | str] = {}
#: How many PDFs' markup is kept: `compare` reads two versions.
_KEPT = 8


def forget() -> None:
    """Drop the markup kept, so that the next asking runs pdftotext again."""
    _MARKED.clear()


def markup(path: Path, found: str | None = None) -> tuple[str, str]:
    """What pdftotext writes of `path` with each word's place, and which pdftotext it is: the
    one given, else `program`'s. Raises `NotRebuilt` where it cannot: none found, Xpdf's, or
    one that failed. Asked again of the file unchanged, with the program unchanged on disk,
    it answers as it did without running the program again (`_MARKED`)."""
    found = found or program()
    if found is None:
        raise NotRebuilt(say("no pdftotext is installed"))
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        key = (str(path.resolve()), digest, found, pdf_program.stamp(found))
    except OSError:
        return _markup(path, found)
    if key not in _MARKED:
        while len(_MARKED) >= _KEPT:
            del _MARKED[next(iter(_MARKED))]
        try:
            _MARKED[key] = _markup(path, found)
        except _NotAnswered:
            raise
        except NotRebuilt as exc:
            _MARKED[key] = exc.args[0]
    kept = _MARKED[key]
    if isinstance(kept, str):
        raise NotRebuilt(kept)
    return kept


class _NotAnswered(NotRebuilt):
    """A pdftotext that did not answer in time, or did not start: no answer to keep."""


def _markup(path: Path, found: str) -> tuple[str, str]:
    """`markup`, running `found`."""
    from manuscript_guard.proof.reading import PDFTOTEXT_SECONDS, _pdftotext_name
    from manuscript_guard.reporting.rows import knows_no_bbox

    name = _pdftotext_name(found)
    try:
        done = subprocess.run([found, "-bbox-layout", "-enc", "UTF-8", str(path), "-"],
                              capture_output=True, timeout=PDFTOTEXT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise _NotAnswered(say("{reader} did not answer within {seconds} seconds", reader=name,
                               seconds=PDFTOTEXT_SECONDS)) from None  # fmt: skip
    except OSError as exc:
        raise _NotAnswered(say("{program} could not be run ({error})", program=found,
                               error=exc.strerror or str(exc))) from None  # fmt: skip
    said = done.stderr.decode("utf-8", errors="replace")
    if done.returncode != 0 and knows_no_bbox(said):
        raise NotRebuilt(say("{reader} gives no word's place (-bbox-layout), which only poppler's "
                             "pdftotext gives; install poppler, which is then used wherever it is "
                             "on PATH, or name one in {variable} (docs/install.md)", reader=name,
                             variable=POPPLER))  # fmt: skip
    if done.returncode != 0:
        brief = cut(" ".join(said.split()), 200)
        raise NotRebuilt(say("{reader} failed on it (exit {code}: {error})" if brief else
                             "{reader} failed on it (exit {code})", reader=name,
                             code=done.returncode, error=brief))  # fmt: skip
    return done.stdout.decode("utf-8", errors="replace"), name


def parse(text: str) -> list[Page]:
    """The pages poppler's markup holds, each word unescaped and without format characters;
    an empty word, line or block left out."""
    pages = []
    for number, (width, height, body) in enumerate(_PAGE.findall(text), 1):
        page = Page(number, float(width), float(height))
        for *box, inner in _BLOCK.findall(body):
            lines = []
            for *edges, words in _LINE.findall(inner):
                kept = [Word(*map(float, at), _unformatted(html.unescape(said)))
                        for *at, said in _WORD.findall(words)]  # fmt: skip
                kept = [word for word in kept if word.text]
                if kept:
                    lines.append(Line(*map(float, edges), kept))
            if lines:
                page.blocks.append(Block(*map(float, box), lines))
        pages.append(page)
    return pages


def _unformatted(text: str) -> str:
    return "".join(char for char in text if unicodedata.category(char) != "Cf")


# ------------------------------------------------------------------ what pages repeat


def _shape(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.casefold().split()))


def _side(line: Line, page: Page) -> str:
    middle = (line.y0 + line.y1) / 2
    return ("head" if middle < BAND * page.height else
            "foot" if middle > (1 - BAND) * page.height else "")  # fmt: skip


def _running(pages: list[Page]) -> tuple[set[int], list[tuple[int, str, str]], list[str]]:
    """The ids of the running heads and feet and the pages' numbers, each running line
    `(page, side, text)`, and what was taken out, said."""
    gone: set[int] = set()
    numbers = False
    on: dict[tuple[str, str], set[int]] = collections.defaultdict(set)
    where: dict[tuple[str, str], list[tuple[int, Line]]] = collections.defaultdict(list)
    for page in pages:
        for block in page.blocks:
            for line in block.lines:
                side = _side(line, page)
                if not side:
                    continue
                if PAGE_NUMBER.match(line.text.strip()):
                    gone.add(id(line))
                    numbers = True
                    continue
                on[(side, _shape(line.text))].add(page.number)
                where[(side, _shape(line.text))].append((page.number, line))
    least = max(2, math.ceil(RUNNING_SHARE * len(pages)))
    running = []
    for key, seen in on.items():
        if len(seen) >= least:
            for number, line in where[key]:
                gone.add(id(line))
                running.append((number, key[0], line.text))
    running += _at_the_edges(pages, {shape for _side_, shape in (
        key for key, seen in on.items() if len(seen) >= least)}, gone)  # fmt: skip
    said = ["page numbers"] if numbers else []
    said += list(dict.fromkeys(text for _page, _side_, text in running))
    return gone, sorted(running), said


def _at_the_edges(pages: list[Page], shapes: set[str],
                  gone: set[int]) -> list[tuple[int, str, str]]:  # fmt: skip
    """Each line of a running head's or foot's words (`shapes`, digits read alike) that
    stands first or last on another page, outside the band: a short page's foot, or a head
    set on the other side of the page. Taken out with them (`gone`); each `(page, side,
    text)`."""
    out = []
    for page in pages:
        lines = sorted((line for block in page.blocks for line in block.lines
                        if id(line) not in gone), key=lambda line: line.y0)  # fmt: skip
        for side, line in (("head", lines[0]), ("foot", lines[-1])) if lines else ():
            if _shape(line.text) in shapes and id(line) not in gone:
                gone.add(id(line))
                out.append((page.number, side, line.text))
    return out


def _margin(page: Page) -> set[int]:
    """The ids of the page's margin numbers, each given to the line on its baseline as the
    number the PDF prints beside it: the numbers alone on their lines that stand outside the
    text's left or right edge, or just before a line of the text on their baseline (a
    column's own numbers, in the gutter, where `MARGIN_RUN` of those at least stand so on
    the page); and a number before a line's first word outside the text's left edge, which
    is taken off it."""
    lines = [line for block in page.blocks for line in block.lines]
    body = [line for line in lines if len(_words(line)) >= WORDY]
    if not body:
        return set()
    # The text's edges, read from its lines' words and not from poppler's blocks: a
    # double-spaced manuscript sets each line in a block of its own, a margin's number
    # sometimes in the same block and the same line as its line's words.
    left = min(_words(line)[0].x0 for line in body)
    right = max(_words(line)[-1].x1 for line in body)
    found: list[tuple[Line, Line | None, bool]] = []
    worded = [line for line in lines if _words(line)]
    for line in lines:
        if LONE_NUMBER.match(line.text):
            outside = line.x1 <= left + MARGIN or line.x0 >= right - MARGIN
            numbers = _beside(line, worded, outside)
            if outside or numbers is not None:
                found.append((line, numbers, outside))
    gone: set[int] = set()
    inside = sum(not outside for _number, _line, outside in found)
    for number, line, outside in found:
        if outside or inside >= MARGIN_RUN:
            gone.add(id(number))
            if line is not None:
                line.number = int(number.text.strip("()"))
    for line in body:
        first, last = line.words[0], line.words[-1]
        apart = line.height  # an em: a margin's number stands so far from the line's words
        if (LONE_NUMBER.match(first.text) and first.x1 < left - 1
                and line.words[1].x0 - first.x1 >= apart):  # fmt: skip
            line.number = int(first.text.strip("()"))
            line.words = line.words[1:]
        elif (LONE_NUMBER.match(last.text) and last.x0 > right + 1
              and last.x0 - line.words[-2].x1 >= apart):  # fmt: skip
            line.number = int(last.text.strip("()"))
            line.words = line.words[:-1]
    return gone


def _words(line: Line) -> list[Word]:
    """A line's words less a number alone at either end, which a margin may number it by."""
    words = line.words
    while words and LONE_NUMBER.match(words[0].text):
        words = words[1:]
    while words and LONE_NUMBER.match(words[-1].text):
        words = words[:-1]
    return words


def _beside(number: Line, body: list[Line], outside: bool) -> Line | None:
    """The line of the text a margin's `number` numbers: on its baseline, the first that
    opens within `GUTTER` points after it; else, where it stands outside the text's edges,
    the nearest after it or before it. None where there is none."""
    middle = (number.y0 + number.y1) / 2
    level = [line for line in body if line.y0 <= middle <= line.y1]
    after = [line for line in level if 0 <= line.x0 - number.x1 <= (
        math.inf if outside else GUTTER)]  # fmt: skip
    if after:
        return min(after, key=lambda line: line.x0)
    before = [line for line in level if line.x1 <= number.x0 + MARGIN]
    if outside and before:
        return max(before, key=lambda line: line.x1)
    return None


def _overlaid(page: Page) -> set[int]:
    """The ids of the lines that repeat an earlier line of the page, word for word, drawn
    over it."""
    seen: dict[str, list[Line]] = collections.defaultdict(list)
    gone = set()
    for block in page.blocks:
        for line in block.lines:
            same = seen[" ".join(line.text.split())]
            if any(abs(other.y0 - line.y0) < max(line.height, OVERLAID)
                   and abs(other.x0 - line.x0) < OVERLAID_ACROSS for other in same):
                gone.add(id(line))
            else:
                same.append(line)
    return gone


def _on_its_side(block: Block, side: str, edge: float) -> bool:
    return block.x1 <= edge if side == "left" else block.x0 >= edge


def _clear(block: Block, texts: list[Block], side: str, edge: float) -> bool:
    """Whether no paragraph of the text (`texts`) stands above `block` over any of its width
    and wholly on its side of the text's edge."""
    return not any(one.y1 <= block.y0 and one.x0 < block.x1 and one.x1 > block.x0
                   and _on_its_side(one, side, edge) for one in texts)  # fmt: skip


def _sidebar(blocks: list[Block], height: float, width: float, page: int) -> list[Block]:
    """The blocks of a first page that are the publisher's sidebar, as MDPI, Frontiers,
    Cureus and Wiley set one beside the title and the Abstract, with the dates, the editors,
    the licence and how to cite the paper; none on a later page. Each is set small (`SMALL`,
    `_size`) and no wider than `SIDEBAR` of the text's usual block width (`width`), and no
    paragraph of the text (two lines or more, set within `SAME_SIZE` of the text's size,
    `height`) stands above it over its width on its side of the text's edge (`_clear`): a
    note at a column's foot under the column's own text is not one, and a title or an
    Abstract set across the page does not count. A block is one where every block that
    shares any of its height and is not set small stands wholly on one side of it, one at
    least, the near edge of those the text's; and one that stands wholly on that side of
    that edge, within `SIDEBAR_REACH` of the text's line heights above or below a block of
    the sidebar, a line of it beside nothing, joins it. A display's block is none
    (`_displays`): a short table or a figure at the top of a column, set small, is read where
    it stands."""
    if page != 1:
        return []
    smallest = SMALL * height
    texts = [one for one in blocks
             if len(one.lines) >= 2 and abs(_size(one) - height) <= SAME_SIZE * height]
    shown = _displays(blocks, height, width, texts)
    narrow = [one for one in blocks
              if _size(one) < smallest and one.x1 - one.x0 <= SIDEBAR * width
              and id(one) not in shown]
    found: dict[int, tuple[Block, str, float]] = {}
    for block in narrow:
        beside = [one for one in blocks if one is not block and _size(one) >= smallest
                  and one.y0 < block.y1 and block.y0 < one.y1]  # fmt: skip
        if beside and all(one.x0 >= block.x1 for one in beside):
            side, edge = "left", min(one.x0 for one in beside)
        elif beside and all(one.x1 <= block.x0 for one in beside):
            side, edge = "right", max(one.x1 for one in beside)
        else:
            continue
        if _clear(block, texts, side, edge):
            found[id(block)] = (block, side, edge)
    grown = bool(found)
    while grown:
        grown = False
        for block in narrow:
            if id(block) in found:
                continue
            for one, side, edge in list(found.values()):
                near = max(block.y0 - one.y1, one.y0 - block.y1) <= SIDEBAR_REACH * height
                if near and _on_its_side(block, side, edge) and _clear(block, texts, side, edge):
                    found[id(block)] = (block, side, edge)
                    grown = True
                    break
    return [block for block in blocks if id(block) in found]


def _displays(blocks: list[Block], height: float, width: float,
              texts: list[Block]) -> set[int]:  # fmt: skip
    """The ids of a page's blocks that are a display's: each legend (`_labelled`); the
    blocks under one, as a table's cells stand under its legend (`_under`); the blocks over
    a figure's legend (`_figure_legend`), as the words drawn in a figure stand over it
    (`_drawn`), none with a paragraph of the text (`texts`) between it and its legend; and
    a table's cells set as a grid (`_grids`), with a legend or none, as a column of cells
    past its legend's right edge stands beside no part of it."""
    legends = [one for one in blocks if _labelled(one, height)]
    shown = {id(one) for one in legends}
    shown |= {id(one) for grid in _grids(blocks, height, width) for one in grid}
    for legend in legends:
        shown |= _under(legend, blocks, height, texts)
        if _figure_legend(legend, height):
            shown |= _drawn(legend, blocks, height, texts)
    return shown


def _under(legend: Block, blocks: list[Block], height: float, texts: list[Block]) -> set[int]:
    """The ids of the blocks under `legend` over any of its width, each within
    `SIDEBAR_REACH` of the text's line heights (`height`) under the legend or under a block
    found already, with no paragraph of the text (`texts`) between it and the legend."""
    reach = SIDEBAR_REACH * height
    found = [legend]
    for block in sorted(blocks, key=lambda one: one.y0):
        if (block is not legend and _shares_width(block, legend)
                and block.y0 >= legend.y1 - BASELINE
                and not _stands_between(legend.y1, block.y0, block, texts)
                and any(_shares_width(one, block) and one.y1 - BASELINE <= block.y0
                        <= one.y1 + reach for one in reversed(found))):  # fmt: skip
            found.append(block)
    return {id(one) for one in found[1:]}


def _drawn(legend: Block, blocks: list[Block], height: float, texts: list[Block]) -> set[int]:
    """The ids of the blocks that are the words drawn in the figure whose legend is
    `legend`: the blocks over it over any of its width, however far over it, with nothing
    between them and the legend that stops them (`_figure_stops`): a paragraph of the text,
    or a block above which the figure does not reach (`_figure_tops`), as a sidebar's foot
    under the title and the Abstract stands where the columns have not yet begun, so that
    a sidebar over a figure in its strip stays the sidebar. A word of the figure beside a
    blank of the other column is the figure's, and another display set over the figure
    stops nothing."""
    paragraphs = {id(one) for one in texts}
    over = [one for one in blocks
            if one is not legend and id(one) not in paragraphs and _shares_width(one, legend)
            and one.y1 <= legend.y0 + BASELINE]  # fmt: skip
    tops = _figure_tops(legend, over, blocks, height)
    ended = {id(one) for one in tops}
    stops = _figure_stops(texts, tops)
    return {id(one) for one in over
            if id(one) not in ended and not _stands_between(one.y1, legend.y0, one, stops)}


def _figure_stops(texts: list[Block], tops: list[Block]) -> list[Block]:
    """What the words drawn in a figure stand under (`_drawn`): a paragraph of the text
    (`texts`), and a block over the figure's legend above which it does not reach (`tops`)."""
    return [*texts, *tops]


def _figure_tops(legend: Block, over: list[Block], blocks: list[Block],
                 height: float) -> list[Block]:
    """The blocks over a figure's legend (`over`) above which the figure does not reach:
    each has no block not set small beside it (`_beside_text`), and the text of the other
    column does not run on past it (`_runs_on`), as a sidebar's foot stands where the
    columns have not yet begun. A block beside a blank of the other column, with that
    column's text above the blank and under it, is inside the figure, however far down the
    blank runs."""
    larger = [one for one in blocks if _size(one) >= SMALL * height]
    alone = [one for one in over if not _beside_text(one, larger)]
    if not alone:
        return []
    middle = (min(one.x0 for one in blocks) + max(one.x1 for one in blocks)) / 2
    across = [one for one in larger if _crosses(one, middle)]
    column = [one for one in larger if not _shares_width(one, legend)]
    lowest = [(one, max((other.y0 for other in column if _shares_width(other, one)),
                        default=one.y0))
              for one in column]  # fmt: skip
    return [block for block in alone if not _runs_on(block, lowest, across)]


def _runs_on(block: Block, lowest: list[tuple[Block, float]], across: list[Block]) -> bool:
    """Whether the text of the column beside a figure runs on past `block`: a block of it
    whose top is higher than `block`'s, under the lowest block set across the page over
    `block` (`_cut`), shares any of its width with one whose top is under `block`'s foot
    (`lowest`, each of the column's blocks with the lowest top of those that share any of
    its width)."""
    cut = _cut(block, across)
    return any(cut - BASELINE <= one.y0 < block.y0 and low >= block.y1 - BASELINE
               for one, low in lowest)  # fmt: skip


def _cut(block: Block, across: list[Block]) -> float:
    """The foot of the lowest of the blocks set across the page's middle (`across`) that
    stands over `block`: a title or an Abstract set across, or beside a sidebar from its edge
    to the page's. The text above it is not the column beside `block`, as a label of the
    article's kind over the title is not."""
    return max((one.y1 for one in across if one.y1 <= block.y0 + BASELINE), default=-math.inf)


def _crosses(block: Block, middle: float) -> bool:
    """Whether `block` reaches past the page's `middle` by `CROSSING` on each side, as
    `ordered` reads a block set across."""
    return block.x0 < middle - CROSSING and block.x1 > middle + CROSSING


def _beside_text(block: Block, larger: list[Block]) -> bool:
    """Whether a block not set small (`larger`, `SMALL` of the text's size) shares any of
    `block`'s height: a figure in a column has the other column beside it."""
    return any(one is not block and one.y0 < block.y1 and block.y0 < one.y1 for one in larger)


def _shares_width(one: Block, other: Block) -> bool:
    return one.x0 < other.x1 and other.x0 < one.x1


def _stands_between(top: float, bottom: float, block: Block, ones: list[Block]) -> bool:
    """Whether one of `ones` stands between `top` and `bottom` over any of `block`'s
    width."""
    return any(one.y0 >= top - BASELINE and one.y1 <= bottom + BASELINE
               and _shares_width(one, block) for one in ones)  # fmt: skip


def _by_label(blocks: list[Block], height: float) -> list[Block]:
    """The blocks of a page that open on a publisher's label (`PUBLISHER_LABEL`), a capital
    or "©" first, on any page: a licence, how to cite the paper, its editors, its dates; and
    a revised version's amendments (`AMENDMENTS`, their label the whole of the block's first
    line), with the blocks under them that are set smaller than the text (`SMALLER`,
    `_size`), each within `SIDEBAR_REACH` of the text's line heights under the one above, up
    to the first set at the text's size."""
    found: list[Block] = []
    for block in blocks:
        first = " ".join(block.lines[0].text.split())
        if _amendments(block):
            found += [block, *_amended(block, blocks, height)]
        elif (first[:1].isupper() or first.startswith("©")) and PUBLISHER_LABEL.match(first):
            found.append(block)
    return list({id(block): block for block in found}.values())


def _amendments(block: Block) -> bool:
    """Whether `block` opens on F1000's label of a revised version's amendments
    (`AMENDMENTS`), its first line, and its next line, if it has one, goes on in no lower
    case: "Amendments from Version 1" then "to Version 2 added a visit" is a sentence."""
    first = " ".join(block.lines[0].text.split())
    after = block.lines[1].text.lstrip()[:1] if len(block.lines) > 1 else ""
    return bool(AMENDMENTS.match(first)) and not after.islower()


def _amended(label: Block, blocks: list[Block], height: float) -> list[Block]:
    """The blocks of a version's amendments under their label `label` (`_by_label`)."""
    under = sorted((one for one in blocks
                    if one is not label and one.y0 >= label.y1 - BASELINE
                    and one.x0 < label.x1 and one.x1 > label.x0),
                   key=lambda one: one.y0)  # fmt: skip
    found: list[Block] = []
    foot = label.y1
    for one in under:
        if one.y0 - foot > SIDEBAR_REACH * height or _size(one) > height - SMALLER:
            break
        found.append(one)
        foot = max(foot, one.y1)
    return found


def _raised(line: Line) -> None:
    """Each word of the line that is a citation set as a superscript marked: numbers, commas
    and dashes (`CITATION`) set smaller than the line's words and raised above its foot,
    after a word of three letters or more or a stop (`CITED`). A raised number after a unit,
    "m 2", follows no such word. A turned line's words have no height to compare, the height
    of each being its length (`Line.turned`), so none of them is raised."""
    if len(line.words) < 2 or line.turned:
        return
    heights = sorted(word.y1 - word.y0 for word in line.words)
    body = heights[len(heights) // 2]
    foot = max(word.y1 for word in line.words if word.y1 - word.y0 >= 0.9 * body)
    for before, word in zip(line.words, line.words[1:], strict=False):
        if (CITATION.match(word.text) and word.y1 - word.y0 < RAISED_HEIGHT * body
                and word.y1 < foot - RAISED_FOOT * body and not before.raised
                and CITED.search(before.text)):  # fmt: skip
            word.raised = True


# ------------------------------------------------------------------ reading order


def _one_baseline(blocks: list[Block]) -> list[Block]:
    """The blocks with each line made one with the lines on its baseline just right of it,
    where those are lines of blocks of one line or of its own block. Never two lines of
    blocks of several lines, which two columns' lines are."""
    owner = {id(line): block for block in blocks for line in block.lines}
    middle = _columns_middle(blocks)
    lines = sorted((line for block in blocks for line in block.lines),
                   key=lambda line: (round(line.y1), line.x0))  # fmt: skip
    gone: set[int] = set()
    for at, line in enumerate(lines):
        if id(line) in gone:
            continue
        for other in lines[at + 1:]:
            if round(other.y1) - round(line.y1) > BASELINE + 1:
                break  # the lines are in order of their foot: none further on is on it
            if id(other) in gone or abs(other.y1 - line.y1) >= BASELINE:
                continue
            block = owner[id(other)]
            if not (len(block.lines) == 1 or block is owner[id(line)]):
                continue
            if middle is not None and line.x1 <= middle <= other.x0:
                continue  # the page's middle parts two columns' lines
            if (abs(other.height - line.height) < SAME_HEIGHT
                    and 0 <= other.x0 - line.x1 < GAP * line.height):  # fmt: skip
                line.words = [*line.words, *other.words]
                line.x1 = other.x1
                owner[id(line)].x1 = max(owner[id(line)].x1, other.x1)
                if line.number is None:
                    line.number = other.number
                gone.add(id(other))
    kept = []
    for block in blocks:
        block.lines = [line for line in block.lines if id(line) not in gone]
        if block.lines:
            kept.append(block)
    return kept


def _columns_middle(blocks: list[Block]) -> float | None:
    """The middle of a page set in two columns, or None for a page that is not: a block of
    `COLUMN_LINES` lines or more stands wholly on each side of the middle of the text."""
    if not blocks:
        return None
    middle = (min(block.x0 for block in blocks) + max(block.x1 for block in blocks)) / 2
    tall = [block for block in blocks if len(block.lines) >= COLUMN_LINES]
    if any(block.x1 < middle for block in tall) and any(block.x0 > middle for block in tall):
        return middle
    return None


def ordered(blocks: list[Block]) -> list[Block]:
    """A page's blocks in reading order by where they stand: bands cut by the blocks that
    cross the page's middle, and in each band the left column top to bottom, then the
    right; a block that crosses the middle after those above it."""
    if not blocks:
        return []
    middle = (min(block.x0 for block in blocks) + max(block.x1 for block in blocks)) / 2

    def column(block: Block) -> int:
        return 0 if (block.x0 + block.x1) / 2 < middle else 1

    crossing = sorted((block for block in blocks
                       if block.x0 < middle - CROSSING and block.x1 > middle + CROSSING),
                      key=lambda block: block.y0)  # fmt: skip
    rest = [block for block in blocks if all(block is not other for other in crossing)]
    out: list[Block] = []
    done: set[int] = set()
    for span in crossing:
        above = sorted((block for block in rest
                        if id(block) not in done and block.y0 < span.y0 - 1),
                       key=lambda block: (column(block), block.y0, block.x0))  # fmt: skip
        beside = [block for block in rest if id(block) not in done
                  and all(block is not one for one in above) and block.y0 < span.y1]
        for block in [*above, *sorted([*beside, span], key=lambda b: (b.x0, b.y0))]:
            out.append(block)
            done.add(id(block))
    out += sorted((block for block in rest if id(block) not in done),
                  key=lambda block: (column(block), block.y0, block.x0))  # fmt: skip
    return out


# ------------------------------------------------------------------ paragraphs


def _body_height(pages: list[Page]) -> float:
    counts: collections.Counter[float] = collections.Counter()
    for page in pages:
        for block in page.blocks:
            for line in block.lines:
                counts[round(line.height * 2) / 2] += len(line.words)
    return counts.most_common(1)[0][0] if counts else 10.0


def _usual_width(pages: list[Page]) -> float:
    """The width the text's blocks are set to most often, of the blocks of four lines or
    more; where there are none, as a double-spaced manuscript sets each line in a block of
    its own, of its lines of `WORDY` words or more."""
    widths = collections.Counter(round(block.x1 - block.x0, -1) for page in pages
                                 for block in page.blocks if len(block.lines) >= 4)  # fmt: skip
    if not widths:
        widths = collections.Counter(round(line.x1 - line.x0, -1) for page in pages
                                     for block in page.blocks for line in block.lines
                                     if len(line.words) >= WORDY)  # fmt: skip
    return widths.most_common(1)[0][0] if widths else 250.0


def _labelled(block: Block, height: float) -> bool:
    """Whether a block opens on a display's label: one with a stop, a colon or a bar after
    it, or alone (`TIGHT`); one whose title opens on a capital (`TITLED`); or one with a
    capital or a bracket after it where the block is set smaller than the text's lines
    (`height`), as a legend is and a paragraph of the text that opens "Figure 2 (A) shows"
    is not."""
    first = block.lines[0].text
    return bool(TIGHT.match(first) or TITLED.match(first)
                or (LABEL.match(first) and block.height < height - SMALLER))


def _kind(block: Block, height: float, width: float) -> str:
    """"legend", "fragment" (narrow and short), "small" or "body"."""
    if _labelled(block, height):
        return "legend"
    if (block.x1 - block.x0 < NARROW * width and len(block.lines) <= FRAGMENT_LINES
            and all(len(line.text) < SHORT_LINE for line in block.lines)):  # fmt: skip
        return "fragment"
    return "small" if block.height < SMALL * height else "body"


def _size(block: Block) -> float:
    """The size a block is set at: its words' middle height, a superscript's left out."""
    heights = sorted(word.y1 - word.y0 for line in block.lines for word in line.words
                     if not word.raised) or [block.height]  # fmt: skip
    return heights[len(heights) // 2]


def goes_on(block: Block) -> bool:
    """Whether a body block after one that ended mid-sentence goes on with its paragraph:
    whatever it opens with, "the Marlin surrogate oil" then "(MSO) and CEWAF" on a real
    paper, unless its first line is a heading (`auditing.pdf.heading_title`)."""
    from manuscript_guard.auditing.pdf import heading_title

    return heading_title(block.lines[0].text) is None


def _grids(blocks: list[Block], height: float, width: float,
           apart: set[int] | None = None) -> list[list[Block]]:  # fmt: skip
    """The tables a page sets as a grid of cells, each its blocks: its rows (`GRID_ROWS`),
    and the blocks set small or narrow and short that stand inside the rows' bounds, a
    label that spans a row ("Body mass index") or two cells pdftotext reads as one line; each
    row goes on with the rows over it it is aligned with, so that two tables set side by side
    in two columns are two grids. A table with no legend, as a protocol's trial registration
    data, or one whose legend the reading does not reach, is read as a table by its cells. A
    legend set between two rows ends the grid, as the next table's legend stands between two
    tables stacked; and so does a line that holds a section's name alone
    (`_names_a_section`), which is no cell, as a reference list's heading set under a table
    of datasets at its first column's left edge (pdf-biol-C2 of the real-paper corpus). On a
    page set in two columns, a block of a row on a side of the page's middle on which no
    block of the other rows stands is no cell of it (`_in_its_columns`): the `id` of each
    is added to `apart`."""
    legends = [block for block in blocks
               if _labelled(block, height) or _names_a_section(block)]  # fmt: skip
    cells = [block for block in blocks
             if _kind(block, height, width) in ("fragment", "small")
             and block.x1 - block.x0 <= GRID_WIDE * width
             and not _names_a_section(block)]  # fmt: skip
    rows: list[list[Block]] = []
    for block in sorted(cells, key=lambda one: (one.y0, one.x0)):
        row = next((row for row in rows if _one_row(row[0], block)
                    and not any(one.x0 < block.x1 and block.x0 < one.x1 for one in row)),
                   None)  # fmt: skip
        if row is None:
            rows.append([block])
        else:
            row.append(block)
    middle = _columns_middle(blocks)
    found = []
    for run in _runs(rows, height, legends):
        kept = _in_its_columns(run, middle)
        if sum(len(one) > 1 for one in kept) >= GRID_ROWS:
            found.append(kept)
            if apart is not None:
                apart.update(id(one) for row in run for one in row
                             if all(one is not cell for cells in kept for cell in cells))
    small = [block for block in blocks if _kind(block, height, width) in ("fragment", "small")
             and not _names_a_section(block)]  # fmt: skip
    grids = []
    for run in found:
        taken = [one for row in run for one in row]
        left, right = min(one.x0 for one in taken), max(one.x1 for one in taken)
        top, foot = run[0][0].y0, max(one.y1 for one in run[-1])
        inside = [one for one in small if left <= one.x0 and one.x1 <= right
                  and top <= one.y0 and one.y1 <= foot]  # fmt: skip
        grids.append(list({id(one): one for one in [*taken, *inside]}.values()))
    return grids


def _column_side(left: float, right: float, middle: float) -> int:
    """Which side of a two-column page's `middle` what runs from `left` to `right` stands
    wholly on, -1 the left and 1 the right, or 0 where it stands across it."""
    return -1 if right <= middle else 1 if left >= middle else 0


def _in_its_columns(run: list[list[Block]], middle: float | None) -> list[list[Block]]:
    """A grid's rows `run`, on a page set in two columns parted at `middle`, each without the
    blocks of words (`_worded`) that stand wholly on a side of it on which no block of the
    other rows stands: the other column's, as a note set small at that column's foot,
    level with a row of a table in this one (round 1 of #1122), or a heading level with a
    row of a table in the other column (pmc-PMC11332986 of the reading measure, whose
    table was cut in two at it). A number or a figure's tick stays. On a page of one
    column, `run` as it is."""
    if middle is None:
        return run
    kept = []
    for at, row in enumerate(run):
        sides = {_column_side(one.x0, one.x1, middle) for below, other in enumerate(run)
                 if below != at for one in other} | {0}  # fmt: skip
        kept.append([one for one in row
                     if _column_side(one.x0, one.x1, middle) in sides or not _worded(one)])
    return [row for row in kept if row]


def _worded(block: Block) -> bool:
    """Whether `block` holds two words or more with a letter in each, as a line of the text
    does, and a number or a figure's tick, "-0.5" or "Re", does not."""
    return sum(any(letter.isalpha() for letter in word)
               for line in block.lines for word in line.text.split()) >= 2  # fmt: skip


def _runs(rows: list[list[Block]], height: float,
          legends: list[Block]) -> list[list[list[Block]]]:  # fmt: skip
    """`rows` in runs, from the top: each row goes on with the run over it it continues
    (`_grid_row`), the nearest, where no legend stands between them; a row of two cells or
    more that continues none opens a run. A table in the other column, its rows at the same
    heights, cuts none."""
    runs: list[list[list[Block]]] = []
    for row in sorted(rows, key=lambda one: one[0].y0):
        going = [run for run in runs
                 if _grid_row(run, row, height) and not _legend_between(run, row, legends)]
        if going:
            max(going, key=lambda run: max(one.y1 for one in run[-1])).append(row)
        elif len(row) > 1:
            runs.append([row])
    return runs


def _legend_between(run: list[list[Block]], row: list[Block], legends: list[Block]) -> bool:
    """Whether a legend, or a heading, stands between a grid's rows `run` and `row` under
    them, over some of their width."""
    foot = max(one.y1 for one in run[-1])
    top = min(one.y0 for one in row)
    left = min(one.x0 for one in (*run[-1], *row))
    right = max(one.x1 for one in (*run[-1], *row))
    return any(foot - BASELINE <= one.y0 and one.y1 <= top + BASELINE
               and one.x0 < right and left < one.x1 for one in legends)  # fmt: skip


def _one_row(one: Block, other: Block) -> bool:
    """Whether two blocks stand in one row of a table: their tops within `BASELINE` of each
    other, as a cell of two lines beside one of one, or their feet, as a cell whose note's
    mark is raised above its words."""
    return abs(one.y0 - other.y0) <= BASELINE or abs(one.y1 - other.y1) <= BASELINE


def _grid_row(run: list[list[Block]], row: list[Block], height: float) -> bool:
    """Whether `row` goes on with a grid's rows `run`: within `GRID_REACH` of the text's line
    heights under the last, and two of its cells' left edges, or its one cell's, as a label
    over the rows of a group, on a left edge of the rows above (`ALIGN`)."""
    lefts = [one.x0 for above in run for one in above]
    aligned = sum(any(abs(one.x0 - left) <= ALIGN for left in lefts) for one in row)
    return (row[0].y0 - max(one.y1 for one in run[-1]) <= GRID_REACH * height
            and aligned >= min(2, len(row)))  # fmt: skip


def _gathered(read: list[Block], grids: list[list[Block]]) -> list[Block]:
    """`read` with each grid's blocks read one after the other, where its first is read: a
    table set across both columns read whole, not its left half before the text under it."""
    of = {id(block): at for at, grid in enumerate(grids) for block in grid}
    out: list[Block] = []
    met: set[int] = set()
    for block in read:
        at = of.get(id(block))
        if at is None:
            out.append(block)
        elif at not in met:
            met.add(at)
            out += [one for one in read if of.get(id(one)) == at]
    return out


def _figure_legend(block: Block, height: float) -> bool:
    return _labelled(block, height) and bool(FIGURE.match(block.lines[0].text))


def _ends(block: Block, edge: float | None = None) -> list[bool]:
    """For each line of a block, whether a paragraph ends after it: a line that ends short of
    the block's right edge on a stop, or the block's last line. A block of one line, as a
    double-spaced manuscript sets each, is held to `edge`, the right edge of the lines set
    beside it on the page (`_edge`), and ends its paragraph only where it ends short of it on
    a stop."""
    if len(block.lines) == 1 and edge is not None:
        return [_short(block.lines[0], block.x0, edge)]
    last = len(block.lines) - 1
    return [at == last or _short(line, block.x0, block.x1)
            for at, line in enumerate(block.lines)]  # fmt: skip


def _short(line: Line, left: float, right: float) -> bool:
    """Whether `line` ends short of `right` on a stop, the measure running from `left`."""
    return (line.x1 < right - max(SHORT_SHARE * (right - left), SHORT_END)
            and bool(STOP.search(line.text.strip())))  # fmt: skip


def _edge(block: Block, blocks: list[Block]) -> float | None:
    """For a block of one line, the right edge of the lines of the page set at its height
    and beside it, over the same measure (more than half of either's width shared); None
    for a block of several lines, whose own edge is its right one."""
    if len(block.lines) != 1:
        return None
    line = block.lines[0]
    edges = [other.x1 for one in blocks for other in one.lines
             if abs(other.height - line.height) < SAME_HEIGHT
             and min(other.x1, line.x1) - max(other.x0, line.x0)
             > 0.5 * min(other.x1 - other.x0, line.x1 - line.x0)]  # fmt: skip
    return max([block.x1, *edges])


@dataclass
class _Flow:
    """The rows as they are read, and what is open while they are."""

    height: float
    width: float
    rows: list[tuple[Line, int, int, int | None]] = field(default_factory=list)
    displays: list[str] = field(default_factory=list)
    #: The displays met while a paragraph is open across a break: read after it.
    pending: list[tuple[Line, int, int, int | None]] = field(default_factory=list)
    paragraph: int = 0
    #: The paragraph a body block ended in mid-sentence, open across the break, and the
    #: height of its last line.
    open: int | None = None
    open_height: float = 0.0
    #: The size the open paragraph's block is set at (`_size`).
    open_size: float = 0.0
    #: The display being read, its legend's height, and the page, the top of its first
    #: block, the foot of its lowest block so far and the left and right of its blocks.
    display: int | None = None
    display_height: float = 0.0
    display_page: int = 0
    display_top: float = 0.0
    display_foot: float = 0.0
    display_left: float = 0.0
    display_right: float = 0.0
    #: The display's blocks after its legend, on its page: its cells, whose rows it reaches.
    display_cells: list[Block] = field(default_factory=list)
    #: The display's first cell on its page, in its head row (`in_the_other_column`).
    display_head: Block | None = None
    #: Whether a block of the text beside the display was read after its rows
    #: (`beside_display`): a block of the display read after it takes them with it.
    display_apart: bool = False
    #: The left and right of each block of the text read beside the display
    #: (`beside_display`), on its page, that reaches below the display's top: not the text
    #: over a table set across the page, read before the cells of its other half.
    display_text: list[tuple[float, float]] = field(default_factory=list)
    #: The middle of the page being read where it is set in two columns, else None
    #: (`_columns_middle`), its blocks, and the `id` of each block of it a grid's row left
    #: out as the other column's (`_in_its_columns`).
    middle: float | None = None
    blocks: list[Block] = field(default_factory=list)
    apart: set[int] = field(default_factory=set)
    #: The tables' grids (`_grids`) met so far, `(page, its index)`.
    grids: set[tuple[int, int]] = field(default_factory=set)
    #: Whether the display being read has a legend: a table found by its grid has none
    #: until one is set under it (`under_its_table`), which ends its table (`display_shut`):
    #: a grid read after it is another table's.
    display_legend: bool = False
    display_shut: bool = False
    #: Narrow short blocks since the last paragraph, `(page, line)`: a figure's own words,
    #: if a legend follows.
    held: list[tuple[int, Line]] = field(default_factory=list)
    #: The text's last line read, `(page, line)`, and how far below the line before it on
    #: its page and in its column it stands, 0 where it is the first.
    last: tuple[int, Line] | None = None
    pitch: float = 0.0

    def sink(self) -> list:
        return self.pending if self.open is not None else self.rows

    def flush_held(self) -> None:
        for page, line in self.held:
            self.paragraph += 1
            self.rows.append((line, page, self.paragraph, None))
            self.spaced(page, line)
        self.held = []

    def legend(self, page: int, block: Block, table_below: float | None = None) -> None:
        """A legend: it opens a display, or joins the table being read where it is set
        under it (`under_its_table`), unless the next block read opens a table of its own
        whose top (`table_below`) stands nearer under the legend than that table's foot
        stands over it: the legend over the next table, of two stacked."""
        self.paragraph += 1
        kind = "figure" if FIGURE.match(block.lines[0].text) else "table"
        if self.under_its_table(page, block) and (
            table_below is None or table_below - block.y1 > block.y0 - self.display_foot
        ):
            self.displays[self.display] = kind
            self.display_shut = True
        else:
            self.display_shut = False
            self.display = len(self.displays)
            self.displays.append(kind)
            self.display_page, self.display_top, self.display_foot = page, block.y0, block.y1
            self.display_left, self.display_right = block.x0, block.x1
        self.display_legend = True
        self.display_height = block.height
        self.display_foot = max(self.display_foot, block.y1)
        self.display_left = min(self.display_left, block.x0)
        self.display_right = max(self.display_right, block.x1)
        self.display_cells, self.display_head = [], None
        self.display_text = []
        self.display_apart = False
        sink = self.sink()
        sink += [(line, page, self.paragraph, self.display) for line in block.lines]
        sink += [(line, at, self.paragraph, self.display) for at, line in self.held]
        self.held = []

    def under_its_table(self, page: int, block: Block) -> bool:
        """Whether a legend is set right under the table being read, which has none, as a
        journal may set a table's legend under its cells: a table found by its grid, read
        last, on the legend's page, and the legend under it (`under_display`)."""
        sink = self.sink()
        return (self.display is not None and not self.display_legend
                and self.displays[self.display] == "table" and page == self.display_page
                and bool(sink) and sink[-1][3] == self.display
                and block.y0 >= self.display_foot - BASELINE
                and self.under_display(page, block))  # fmt: skip

    def remnant(self, page: int, block: Block) -> bool:
        """Whether a narrow short block is the rest of the paragraph left open: set at the
        height of that paragraph's last line, and not at a display's size under or beside
        it. A double-spaced manuscript sets a paragraph's short last line as a block of its
        own; a two-column paper may set one at a column's top."""
        if self.open is None or abs(block.height - self.open_height) >= LEGEND_SIZE:
            return False
        return not (self.under_display(page, block)
                    and abs(block.height - self.display_height) < LEGEND_SIZE)  # fmt: skip

    def continues(self, page: int, block: Block) -> bool:
        """Whether a block that opens on a display's label is a line of the sentence left
        open, as a double-spaced manuscript sets each line in a block of its own and a line
        may open "Table 1. Patients with": on the open paragraph's page, at its last line's
        size and its left, and below that line by no more than `PITCH` times the space its
        lines stand one below the other. A legend is set apart: on another page or column,
        at another size, or further down."""
        if self.open is None or self.last is None or self.pitch <= 0:
            return False
        at, line = self.last
        first = block.lines[0]
        return (at == page and abs(block.height - self.open_height) < LEGEND_SIZE
                and abs(first.x0 - line.x0) <= 2 * line.height
                and 0 < first.y0 - line.y0 <= PITCH * self.pitch)  # fmt: skip

    def under_display(self, page: int, block: Block) -> bool:
        """Whether `block` stands right under the display being read, or beside it: its top
        within `UNDER` of the body's lines below the display's lowest block, on its page,
        and its words over some of the display's width. A figure's own words stand under its
        drawing, further down; the next column's, to its side."""
        return (self.display is not None and page == self.display_page
                and block.y0 <= self.display_foot + UNDER * self.height
                and block.x0 < self.display_right and block.x1 > self.display_left)  # fmt: skip

    def in_a_row(self, page: int, block: Block) -> bool:
        """Whether `block` stands in a row of the display being read: on its page, in one row
        with one of the display's blocks after its legend (`_one_row`), as a table's cell
        stands beside the cells of its row, past the legend's right edge where the table is
        set wider than its legend; and not the other column's, a grid's row having left it
        out (`apart`), or standing in the column the display does not (`in_the_other_column`)."""
        return (self.display is not None and page == self.display_page
                and id(block) not in self.apart and not self.in_the_other_column(block)
                and any(_one_row(block, cell) for cell in self.display_cells))  # fmt: skip

    def in_the_other_column(self, block: Block) -> bool:
        """Whether `block` stands wholly in one column of a page set in two (`middle`) and the
        display being read, its legend and its cells read so far, wholly in the other: under
        a block of the text read beside the display (`display_text`), or where the display
        stands in its column alone, no block of the page standing elsewhere from the
        display's top to the foot of its first cell (`display_head`), its head row. A note
        set small at that column's foot, or a heading, level with a row of a table in this
        one, is the text's (rounds 1 and 2 of #1122: it was read in the table, and the short
        forms a note defined with it); a table set across the page under a legend in one
        column has cells in the other by its head row, and those are its."""
        if self.middle is None or self.display_head is None:
            return False
        side = _column_side(self.display_left, self.display_right, self.middle)
        if side == 0 or _column_side(block.x0, block.x1, self.middle) != -side:
            return False
        top, foot = self.display_top - BASELINE, self.display_head.y1 + BASELINE
        return (any(left < block.x1 and block.x0 < right for left, right in self.display_text)
                or all(_column_side(one.x0, one.x1, self.middle) == side
                       for one in self.blocks if top <= one.y0 <= foot))  # fmt: skip

    def beside_display(self, page: int, block: Block) -> bool:
        """Whether `block` stands beside the display being read, on its page and over none
        of its width: the next column's text, which a page whose bands are cut under a
        legend reads before the cells set under it."""
        return (self.display is not None and page == self.display_page
                and (block.x0 >= self.display_right or block.x1 <= self.display_left))  # fmt: skip

    def of_display(self, kind: str, block: Block, page: int = 0) -> bool:
        """Whether `block` is the display's being read: narrow and short, set small, or set
        at a legend's size where it is smaller than the body's (its words', a superscript's
        left out, `_size`, as a table's header cell with a note's mark), and standing right
        under the display or beside it (`under_display`), so that a display reaches no
        further down its page than its own blocks do, one under the other, or in one of its
        rows (`in_a_row`). A table found by its grid alone, with no legend, is its cells and
        what stands in their rows: what stands under it is the text's, as a reference list's
        heading and entries set small under a table of datasets (pdf-biol-C2 of the
        real-paper corpus, whose list was read in the table)."""
        if self.display is None or not ((self.display_legend and self.under_display(page, block))
                                        or self.in_a_row(page, block)):  # fmt: skip
            return False
        apart = min(abs(block.height - self.display_height),
                    abs(_size(block) - self.display_height))  # fmt: skip
        sized = apart < LEGEND_SIZE and self.display_height < self.height - SMALLER
        return kind in ("fragment", "small") or sized

    def body(self, page: int, block: Block, kind: str, edge: float | None = None) -> None:
        """A block of the text: its lines, a paragraph ending after each line `_ends` says
        does; on the paragraph left open by the block before, where it goes on with it
        (`goes_on`); and the displays met while that paragraph was open, after the first
        paragraph that ends. `edge` is a block of one line's measure (`_edge`)."""
        self.flush_held()
        if self.beside_display(page, block):
            self.display_apart = True
            if block.y1 > self.display_top:
                self.display_text.append((block.x0, block.x1))
        else:
            self.display = None
        joined = (self.open is not None and kind == "body" and goes_on(block)
                  and not self.smaller(block))  # fmt: skip
        if joined:
            current = self.open
        else:
            self.rows += self.pending
            self.pending = []
            self.paragraph += 1
            current = self.paragraph
        last = current
        ends = _ends(block, edge)
        ended = ends[-1] if edge is not None else STOP.search(block.lines[-1].text.strip())
        for at, (line, end) in enumerate(zip(block.lines, ends, strict=True)):
            self.rows.append((line, page, current, None))
            self.spaced(page, line)
            last = current
            if end:
                self.paragraph += 1
                current = self.paragraph
                if at < len(block.lines) - 1 or ended:
                    # The displays met while the paragraph went on, read after it.
                    self.rows += self.pending
                    self.pending = []
        self.open = last if kind == "body" and not ended else None
        self.open_height = block.lines[-1].height
        self.open_size = _size(block)
        if self.open is None:
            self.rows += self.pending
            self.pending = []

    def together(self) -> None:
        """The display's rows read so far taken out and read from here, where the text
        beside it was read after them (`display_apart`): a legend whose cells, set under it,
        a page whose bands are cut under the legend reads after the next column's text."""
        if not self.display_apart:
            return
        shown = self.display
        moved = [row for row in [*self.rows, *self.pending] if row[3] == shown]
        self.rows = [row for row in self.rows if row[3] != shown]
        self.pending = [row for row in self.pending if row[3] != shown]
        self.sink().extend(moved)
        self.display_apart = False

    def smaller(self, block: Block) -> bool:
        """Whether `block` is set smaller than the text, where the paragraph left open is
        set at the text's size: its words more than `SAME_SIZE` below the text's lines."""
        least = (1 - SAME_SIZE) * self.height
        return self.open_size >= least > _size(block)

    def spaced(self, page: int, line: Line) -> None:
        """`line` the text's last read, and the space it stands below the one before it, on
        the same page and in the same column (`continues`)."""
        if self.last is not None:
            at, before = self.last
            same = (at == page and abs(line.x0 - before.x0) <= 2 * line.height
                    and line.y0 > before.y0)  # fmt: skip
            self.pitch = line.y0 - before.y0 if same else 0.0
        self.last = (page, line)

    def gridded(self, page: int, block: Block, grid: tuple[int, list[Block]]) -> None:
        """A cell of a table's grid (`_grids`), `grid` its index on the page and its cells,
        whose blocks are read one after the other (`_gathered`). The grid met first is read
        in the display being read, where a cell of it stands under that display or in one of
        its rows, the table of a legend, or where the grid goes on with its table onto the
        page (`goes_on`); else in a display of its own, a table with no legend, as it is
        after a table whose legend is set under it (`display_shut`). Its other cells follow
        in that display."""
        at, cells = grid
        if (page, at) not in self.grids:
            self.grids.add((page, at))
            if self.display_shut or not (
                any(self.under_display(page, one) or self.in_a_row(page, one) for one in cells)
                or self.goes_on(page)
            ):
                self.unlabelled(page, block)
            elif page != self.display_page:
                # Gone on onto this page: what stands under it here is under it.
                self.display_page, self.display_top, self.display_foot = page, block.y0, block.y1
                self.display_left, self.display_right = block.x0, block.x1
                self.display_head, self.display_text = None, []
        self.cell(page, block)

    def goes_on(self, page: int) -> bool:
        """Whether a grid that opens `page` goes on with the table being read: one read on
        the page before, the last read, nothing of the text read after it."""
        sink = self.sink()
        return (self.display is not None and self.displays[self.display] == "table"
                and page == self.display_page + 1 and bool(sink)
                and sink[-1][3] == self.display)  # fmt: skip

    def unlabelled(self, page: int, block: Block) -> None:
        """A display opened on `block`, the first cell of a table with no legend."""
        self.flush_held()
        self.display = len(self.displays)
        self.displays.append("table")
        self.display_height = _size(block)
        self.display_page, self.display_top, self.display_foot = page, block.y0, block.y1
        self.display_left, self.display_right = block.x0, block.x1
        self.display_cells, self.display_head = [], None
        self.display_text = []
        self.display_apart = False
        self.display_legend = False
        self.display_shut = False

    def cell(self, page: int, block: Block) -> None:
        """`block` read in the display being read, a paragraph of its own: a table's cell,
        which a short form's long form, "Mass Index (BMI)", or a sign, "P <.001", does not
        run across."""
        self.together()
        self.paragraph += 1
        self.sink().extend((line, page, self.paragraph, self.display) for line in block.lines)
        self.display_cells.append(block)
        self.display_head = self.display_head or block
        self.display_foot = max(self.display_foot, block.y1)
        self.display_left = min(self.display_left, block.x0)
        self.display_right = max(self.display_right, block.x1)

    def read(self, page: int, block: Block, figure_next: bool = False,
             edge: float | None = None, grid: tuple[int, list[Block]] | None = None,
             table_below: float | None = None) -> None:  # fmt: skip
        """`block` read where it stands: a legend opens a display, or joins the table it is
        set under (`legend`, `table_below`: the top of the table not read yet that the next
        block that is not a fragment opens, if it does); a block of the display being read
        goes to it; a narrow short one is held, for the legend of a figure it may stand
        above (`figure_next`: the next block that is not one is a figure's legend); a cell of
        a table's grid goes to its table (`grid`, `gridded`); a line that holds a section's
        name alone is the text's, and ends the display it stands under (`_names_a_section`);
        any other is the text's."""
        kind = _kind(block, self.height, self.width)
        if kind == "legend" and self.continues(page, block):
            kind = "body"
        if kind == "legend":
            self.legend(page, block, table_below)
        elif grid is not None:
            self.gridded(page, block, grid)
        elif kind == "fragment" and figure_next and not self.under_display(page, block):
            self.held += [(page, line) for line in block.lines]
        elif kind == "fragment" and self.remnant(page, block):
            self.body(page, block, "body", edge)
        elif self.of_display(kind, block, page) and _names_a_section(block):
            # A heading is the text's, and the display ends at it: a table gone on onto a
            # page whose reference list opens under it.
            self.body(page, block, kind, edge)
        elif self.of_display(kind, block, page):
            self.cell(page, block)
        elif kind == "fragment":
            self.held += [(page, line) for line in block.lines]
        else:
            self.body(page, block, kind, edge)


def _names_a_section(block: Block) -> bool:
    """Whether `block` is one line that holds a section's name alone, "References",
    "2. Methods": a PDF's heading (`auditing.pdf.heading_title`)."""
    from manuscript_guard.auditing.pdf import heading_title

    return len(block.lines) == 1 and heading_title(block.lines[0].text) is not None


def _table_below(after: Block | None, grids: dict[int, tuple[int, list[Block]]],
                 page: int, met: set[tuple[int, int]]) -> float | None:  # fmt: skip
    """The top of the table `after`, the next block read, opens, a cell of a grid not read
    yet; None where it opens none."""
    if after is None or id(after) not in grids:
        return None
    at, grid = grids[id(after)]
    return None if (page, at) in met else min(one.y0 for one in grid)


def rebuilt(text: str) -> Layout:
    """The PDF poppler's markup `text` gives, its lines rebuilt (see the module's
    docstring)."""
    pages = parse(text)
    for page in pages:
        for block in page.blocks:
            for line in block.lines:
                _raised(line)
    gone, running, furniture = _running(pages)
    numbered = False
    for page in pages:
        margin = _margin(page)
        numbered = numbered or bool(margin)
        gone |= margin | _overlaid(page)
    if numbered:
        furniture.append("the margin's line numbers")
    flow = _Flow(_body_height(pages), _usual_width(pages))
    taken: list[str] = []
    labelled = 0
    for page in pages:
        blocks = []
        for block in page.blocks:
            block.lines = [line for line in block.lines if id(line) not in gone]
            if block.lines:
                blocks.append(block)
        side = _sidebar(blocks, flow.height, flow.width, page.number)
        if side:
            furniture.append("the publisher's sidebar beside the first page's text")
            blocks = [block for block in blocks if all(block is not one for one in side)]
        marked = _by_label(blocks, flow.height)
        if marked:
            furniture.append("the publisher's matter its labels open")
            labelled += len(marked)
            blocks = [block for block in blocks if all(block is not one for one in marked)]
        taken += ["\n".join(" ".join(line.text.split()) for line in block.lines)
                  for block in [*side, *marked]]  # fmt: skip
        counted = 0
        read = ordered(_one_baseline(blocks))
        flow.middle, flow.blocks, flow.apart = _columns_middle(read), read, set()
        found = _grids(read, flow.height, flow.width, flow.apart)
        read = _gathered(read, found)
        kinds = [_kind(block, flow.height, flow.width) for block in read]
        grids = {id(block): (at, grid) for at, grid in enumerate(found) for block in grid}
        for at, block in enumerate(read):
            for line in block.lines:
                counted += 1
                line.line = counted
            after = next((one for one, kind in zip(read[at + 1:], kinds[at + 1:], strict=True)
                          if kind != "fragment"), None)  # fmt: skip
            flow.read(page.number, block,
                      after is not None and _figure_legend(after, flow.height),
                      _edge(block, read), grids.get(id(block)),
                      _table_below(read[at + 1] if at + 1 < len(read) else None, grids,
                                   page.number, flow.grids))  # fmt: skip
    flow.flush_held()
    flow.rows += flow.pending
    rows = tuple(Row(page, line.line, line.number, " ".join(line.text.split()),
                     " ".join(line.cited.split()), paragraph, display)
                 for line, page, paragraph, display in flow.rows)  # fmt: skip
    return Layout(rows, tuple(flow.displays), tuple(dict.fromkeys(furniture)),
                  tuple(running), len(pages), tuple(taken), labelled)


def read_layout(path: Path) -> tuple[Layout, str]:
    """`path`'s lines rebuilt, and which pdftotext read it. Raises `NotRebuilt`."""
    text, name = markup(path)
    layout = rebuilt(text)
    if not layout.rows:
        raise NotRebuilt(say("{reader} read no word's place in it", reader=name))
    return layout, name


__all__ = ["POPPLER", "Layout", "NotRebuilt", "Row", "markup", "ordered", "parse",
           "program", "read_layout", "rebuilt"]
