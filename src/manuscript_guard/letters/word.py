"""A letter in a Word document, a line to each of its paragraphs, with the numbers Word prints.

A list Word numbers holds no number in its text: "1." is drawn from the numbering of the
document, and a letter read without it has lost what its reviewers' points are called. Each
paragraph's number is counted here as Word counts it, and written before its words.

Read as Word shows the document with its tracked changes accepted: a deletion is not read, an
insertion is. A line break is a line. A row of a table is one too, its cells with a bar between
them; a table of one column is a frame, and each of its paragraphs is a line. A text box is read
after the paragraph it hangs on.

What the letter holds and this does not read is said (`Word.doubts`), never passed over.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from manuscript_guard.docxtext import _UNSEEN, _text, runs_on
from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part
from manuscript_guard.text.word_numbering import Numbering, W, _val
from manuscript_guard.wordfonts import Fonts

BODY = "word/document.xml"
_BESIDE = ("footnotes", "endnotes", "comments", "header", "footer")
_MATHS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"
_PICTURES = ("}blip", "}imagedata")
#: A break inside a paragraph, set in its text so that the reader of a run keeps it.
_BREAK = "\N{LINE SEPARATOR}"
#: Set after the words of a paragraph that runs on, whose last space is then one between words.
_JOINED = "\N{WORD JOINER}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_BULLET = "\N{BULLET}"


@dataclass(frozen=True)
class Word:
    text: str
    doubts: tuple[str, ...]


def read(path: Path) -> Word:
    """The letter at `path`. Raises `UnsafeDocument` where it is no Word document, or not one
    that is read safely."""
    with open_archive(path) as archive:
        names = set(archive.namelist())
        if BODY not in names:
            raise UnsafeDocument(f"{path.name}: no {BODY}, so it is no Word document")
        root = read_part(archive, BODY, what=f"{path.name}:{BODY}")
        letter = _Letter(Fonts.of(archive, path.name), Numbering.of(archive, names, path.name))
        beside = any(_says(read_part(archive, name, what=f"{path.name}:{name}"))
                     for name in sorted(names)
                     if name.startswith(tuple(f"word/{one}" for one in _BESIDE))
                     and name.endswith(".xml"))  # fmt: skip
    _prepare(root, letter)
    body = root.find(W + "body")
    letter.walk(root if body is None else body)
    if letter.open:
        letter.lines.append(letter.open.rstrip())
    if beside:
        letter.doubts["not-read"] = None
    text = "".join(line + "\n" for line in letter.lines)
    return Word(text, tuple(letter.doubts))


def _says(root: ET.Element) -> bool:
    """Whether a part beside the letter's text has words: a page's number alone is none."""
    said = "".join(node.text or "" for node in root.iter(W + "t"))
    return any(char.isalpha() for char in said)


def _prepare(root: ET.Element, letter: _Letter) -> None:
    """Set the breaks inside paragraphs, and an equation's characters, as text."""
    for node in root.iter(W + "p"):
        if runs_on(node):
            ET.SubElement(ET.SubElement(node, W + "r"), W + "t").text = _JOINED
    for node in root.iter():
        if node.tag in (W + "br", W + "cr"):
            node.tag, node.text = W + "t", _BREAK
            node.attrib.clear()
        elif node.tag == _MATHS:
            node.tag = W + "t"
            letter.doubts["equation"] = None
        elif node.tag.endswith(_PICTURES):
            letter.doubts["picture"] = None


@dataclass
class _Letter:
    fonts: Fonts
    numbering: Numbering
    lines: list[str] = field(default_factory=list)
    #: What could not be read for sure, by its code, in the order it was met.
    doubts: dict[str, None] = field(default_factory=dict)
    #: The words of a paragraph whose mark was deleted, which the next one goes on.
    open: str | None = None
    counts: _Counts = field(init=False)

    def __post_init__(self) -> None:
        self.counts = _Counts(self.numbering, self.doubts)

    def walk(self, node: ET.Element) -> None:
        for child in node:
            if child.tag == W + "p":
                self.paragraph(child)
            elif child.tag == W + "tbl":
                self.table(child)
            elif child.tag not in _UNSEEN and child.tag != W + "sectPr":
                self.walk(child)

    def paragraph(self, node: ET.Element) -> None:
        first, *more = _text(node, self.fonts).removesuffix(_JOINED).split(_BREAK)
        going, worded = runs_on(node), any(map(str.strip, (self.open or "", first, *more)))
        if self.open is not None:
            first = self.open + first
        elif worded:
            first = self.counts.number(node) + first.lstrip()
        elif not going:
            self.counts.number(node)  # an empty item takes one; one deleted whole does not
        said = [first, *(part.lstrip() for part in more)]
        self.open = None
        if going:
            last = said.pop()
            self.open = last if worded else None
        self.lines += map(str.rstrip, said)
        for box in _boxes(node):
            self.walk(box)

    def table(self, node: ET.Element) -> None:
        rows = [[cell for cell in _under(row, W + "tc")] for row in _under(node, W + "tr")
                if row.find(f"{W}trPr/{W}del") is None]  # fmt: skip
        if all(len(row) == 1 for row in rows):
            for row in rows:
                self.walk(row[0])
            return
        self.doubts["table"] = None
        outside, self.lines = self.lines, []
        for row in rows:
            cells = []
            for cell in row:
                self.lines = []
                self.walk(cell)
                cells.append("\n".join(self.lines).strip("\n"))
            outside += " | ".join(cells).split("\n")
        self.lines = outside


def _under(node: ET.Element, tag: str) -> Iterator[ET.Element]:
    """The rows of a table, or the cells of a row, through the content controls around them."""
    for child in node:
        if child.tag == tag:
            yield child
        elif child.tag not in _UNSEEN and child.tag not in (W + "tbl", W + "p"):
            yield from _under(child, tag)


def _boxes(node: ET.Element) -> Iterator[ET.Element]:
    """The text boxes under a paragraph, once each: a drawing keeps an older copy of its box."""
    for child in node:
        if child.tag == W + "txbxContent":
            yield child
        elif child.tag not in (_FALLBACK, W + "del", W + "moveFrom"):
            yield from _boxes(child)


# --------------------------------------------------------------------------- the lists' numbers


class _Counts:
    """The numbers of a document's lists, counted paragraph by paragraph as Word counts them:
    one count to each abstract numbering, a level started again by one above it, and by the
    first paragraph of a numbering that restarts it."""

    def __init__(self, numbering: Numbering, doubts: dict[str, None]) -> None:
        self.numbering, self.doubts = numbering, doubts
        self.at: dict[str, dict[int, int]] = {}
        self.begun: set[tuple[str, str]] = set()

    def number(self, paragraph: ET.Element) -> str:
        """What Word prints before a paragraph: "2. ", "  a) ", a bullet, or nothing."""
        level = self.numbering.level_of(paragraph)
        if level is None:
            return ""
        num = self._num(paragraph)
        abstract, _levels, starts = self.numbering.nums.get(num, ("", {}, {}))
        chosen = self._level(num, level)
        if chosen is None:
            self.doubts["list-unread"] = None
            return ""
        counts = self.at.setdefault(abstract, {})
        restart = starts.get(str(level))
        if restart is not None and (num, str(level)) not in self.begun:
            self.begun.add((num, str(level)))
            counts[level] = _int(restart, 1)
        elif level in counts:
            counts[level] += 1
        else:
            counts[level] = self._start(num, level)
        for deeper in [one for one in counts if one > level]:
            del counts[deeper]
        said = self._printed(num, level, chosen, counts)
        return "  " * level + said + " " if said else ""

    def _num(self, paragraph: ET.Element) -> str:
        props = paragraph.find(W + "pPr")
        num = _val(props.find(W + "numPr") if props is not None else None, "numId")
        style = _val(props, "pStyle")
        if num is None and style:
            num = self.numbering._style_numbering(style)[0]
        return num or ""

    def _level(self, num: str, level: int) -> ET.Element | None:
        abstract, levels, _starts = self.numbering.nums.get(num, ("", {}, {}))
        at = str(level)
        return levels.get(at, (self.numbering.abstracts.get(abstract) or {}).get(at))

    def _start(self, num: str, level: int) -> int:
        return _int(_val(self._level(num, level), "start"), 0)

    def _printed(self, num: str, level: int, chosen: ET.Element, counts: dict[int, int]) -> str:
        if (_val(chosen, "numFmt") or "decimal") == "bullet":
            return _BULLET
        said = _val(chosen, "lvlText") or ""
        for at in range(level, -1, -1):
            place = f"%{at + 1}"
            if place in said:
                form = _val(self._level(num, at), "numFmt") or "decimal"
                count = counts.get(at, self._start(num, at))
                said = said.replace(place, self._written(count, form))
        return " ".join(said.split())

    def _written(self, count: int, form: str) -> str:
        if form in ("lowerLetter", "upperLetter") and count > 0:
            # Word goes on from "z" to "aa", "bb".
            letter = chr(ord("a") + (count - 1) % 26) * ((count - 1) // 26 + 1)
            return letter.upper() if form == "upperLetter" else letter
        if form in ("lowerRoman", "upperRoman") and 0 < count < 4000:
            return _roman(count).upper() if form == "upperRoman" else _roman(count)
        if form == "none":
            return ""
        if form == "decimalZero":
            return f"{count:02}"
        if form != "decimal":
            # A form this does not write, such as Japanese numerals: the count is right.
            self.doubts["list-form"] = None
        return str(count)


def _int(said: str | None, other: int) -> int:
    return int(said) if said and said.isascii() and said.isdigit() and len(said) < 6 else other


def _roman(count: int) -> str:
    out = ""
    for value, said in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                        (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"),
                        (1, "i")):  # fmt: skip
        out += said * (count // value)
        count %= value
    return out
