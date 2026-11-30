"""The page of a cited work a co-author reads, as a picture with the passage marked (#806).

A co-author asked whether a source says what a sentence says had the quoted words and no source:
the paper was to be found elsewhere, so the check was not done in the one file. Where the cited
work's PDF is under `literature/sources/`, the page the passage stands on travels with the item
now, drawn by poppler's `pdftoppm`, the passage's words outlined from where `pdftotext
-bbox-layout` sets them (Basile, 2026-11-26).

Where no page can be drawn (no poppler, its `pdftotext` another program's, or a passage whose
words the PDF does not give as text), the PDF itself travels, opened at the page the passage is
found on where one is, and the item says why. A work's page or PDF is carried once, however many
items show it. Nothing here is required: a project with no poppler and no PDF has the pages it
had.

None of it is in an item's digest. What a co-author is asked is the item's words, and a picture
drawn larger, on another computer or not at all asks them the same (`items.digest_of`).
"""

from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.literature.sources import normalise

#: A journal's smallest type is read at this, and a page of text comes to some 200 kB.
DPI, QUALITY = 110, 80
#: How long one page may take to draw.
SECONDS = 60
#: Fewer characters than this stand in too many places to say where a passage is.
SHORTEST = 12
#: The part of a passage that runs on from one block of a page to another is at least this.
PART = 16
#: Less room than this holds no page of text, as a page carries one.
A_PAGE = 288 * 1024

Box = tuple[float, float, float, float]

_DASHES = frozenset("-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{FIGURE DASH}\N{EN DASH}"
                    "\N{EM DASH}\N{HORIZONTAL BAR}\N{MINUS SIGN}")  # fmt: skip


@dataclass(frozen=True)
class _Text:
    """A text as a passage is looked for: its characters without the spaces and the dashes, where
    in them a dash stands between two, and whether one opens or ends the text."""

    characters: str
    dashed: frozenset[int] = frozenset()
    leads: bool = False
    trails: bool = False

    def agrees(self, at: int, dashed: bool) -> bool:
        """Whether a dash, or none, stands before this character as in the other text. Before a
        letter it is not asked: a line's end breaks a word after a dash of its own or of the
        typesetter's, and which is not told apart. Before any other it is a sign or a range's:
        "10-15" is not "1015". Before the first, one this text opens with has to be there, and
        what stands there in the other is outside what was quoted."""
        if self.characters[at].isalpha():
            return True
        return dashed or not self.leads if not at else (at in self.dashed) == dashed


def _text(words: Iterable[str]) -> tuple[_Text, list[int]]:
    """The words' text, and for each character of it the number of its word."""
    kept: list[str] = []
    owner: list[int] = []
    dashed: set[int] = set()
    for number, word in enumerate(words):
        for ch in unicodedata.normalize("NFKC", normalise(word)).casefold():
            if ch in _DASHES:
                dashed.add(len(kept))
            elif not ch.isspace() and unicodedata.category(ch) != "Cf":
                kept.append(ch)
                owner.append(number)
    inside = frozenset(at for at in dashed if 0 < at < len(kept))
    return _Text("".join(kept), inside, 0 in dashed and bool(kept),
                 len(kept) in dashed and bool(kept)), owner  # fmt: skip


def folded(text: str) -> str:
    """A text's characters as a passage is looked for, without its spaces and its dashes. A
    decimal point and a comparison stay: "1.4" is not "14", nor "p<0.05" "p>0.05" (round 1 of
    #895)."""
    return _text([text])[0].characters


def _found_in(text: _Text, wanted: _Text) -> int:
    """Where `wanted` stands in `text`, dash for dash where one tells; -1 where it does not."""
    at = text.characters.find(wanted.characters)
    while at >= 0:
        if all(wanted.agrees(index, at + index in text.dashed or not at + index and text.leads)
               for index in range(len(wanted.characters))):  # fmt: skip
            return at
        at = text.characters.find(wanted.characters, at + 1)
    return -1


def renderer() -> str | None:
    """Poppler's `pdftoppm`: the one beside the `pdftotext` MANUSCRIPT_GUARD_POPPLER names, else
    the one on PATH; None where there is neither."""
    from manuscript_guard.auditing.pdf_layout import POPPLER

    named = os.environ.get(POPPLER, "").strip()
    if named:
        beside = shutil.which("pdftoppm", path=str(Path(named).parent))
        if beside is not None:
            return beside
    return shutil.which("pdftoppm")


def word_reader(drawer: str) -> str | None:
    """The `pdftotext` that gives each word's place: the one named, else the one beside the
    `pdftoppm` found, since the one on PATH may be another program's (Git for Windows has
    Xpdf's), else the one on PATH."""
    from manuscript_guard.auditing.pdf_layout import POPPLER, program

    if os.environ.get(POPPLER, "").strip():
        return program()
    return shutil.which("pdftotext", path=str(Path(drawer).parent)) or program()


# ----------------------------------------------------------------- where the passage stands



@dataclass
class _Page:
    number: int
    width: float
    height: float
    #: The page's words in reading order as a passage is looked for in them, and for each
    #: character the word it is of.
    text: _Text = field(default_factory=lambda: _Text(""))
    owner: list[int] = field(default_factory=list)
    words: list[tuple[int, Box]] = field(default_factory=list)
    #: Where each block of the page starts and ends in the text, and whether a dash of its own
    #: opens or ends it.
    starts: dict[int, bool] = field(default_factory=dict)
    ends: dict[int, bool] = field(default_factory=dict)

    def boxes(self, start: int, end: int) -> tuple[Box, ...]:
        """The words of these characters, a dash set apart among them, one box a line, in
        hundredths of the page."""
        lines: dict[int, list[Box]] = {}
        for at in range(self.owner[start], self.owner[end - 1] + 1):
            line, box = self.words[at]
            lines.setdefault(line, []).append(box)
        found = []
        for boxes in lines.values():
            left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
            right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
            found.append((
                round(100 * left / self.width, 2), round(100 * top / self.height, 2),
                round(100 * (right - left) / self.width, 2),
                round(100 * (bottom - top) / self.height, 2),
            ))  # fmt: skip
        return tuple(found)


def _pages(markup: str) -> list[_Page]:
    from manuscript_guard.auditing.pdf_layout import parse

    pages = []
    for read in parse(markup):
        page = _Page(read.number, read.width, read.height)
        characters, dashed, line_number, trailed = "", set(), 0, False
        for block in read.blocks:
            words: list[str] = []
            first = len(page.words)
            for line in block.lines:
                line_number += 1
                for word in line.words:
                    words.append(word.text)
                    page.words.append((line_number, (word.x0, word.y0, word.x1, word.y1)))
            # A block's own dashes: one that ends it says nothing of the block under it, nor one
            # that opens it of the block over it (round 5 of #895).
            text, owner = _text(words)
            if not text.characters:
                continue
            at = len(characters)
            page.starts[at] = text.leads
            dashed |= {at + one for one in text.dashed}
            if at and (trailed or text.leads):
                dashed.add(at)
            characters += text.characters
            page.owner += [first + one for one in owner]
            page.ends[len(characters)] = trailed = text.trails
        page.text = _Text(characters, frozenset(dashed), page.starts.get(0, False))
        pages.append(page)
    return pages


def _opened(page: _Page, wanted: _Text) -> Iterator[tuple[int, int]]:
    """Each end of a block of the page that a start of `wanted` runs up to: where that start
    begins, and how much of `wanted` it is, the longest first."""
    for end in page.ends:
        for size in range(min(end, len(wanted.characters) - PART), PART - 1, -1):
            at = end - size
            if (page.text.characters.startswith(wanted.characters[:size], at)
                    and all(wanted.agrees(index, at + index in page.text.dashed
                                          or page.starts.get(at + index, False))
                            for index in range(size))):  # fmt: skip
                yield at, size
                break


def _goes_on(page: _Page, end: int, other: _Page, start: int, wanted: _Text, size: int) -> bool:
    """Whether the rest of `wanted`, from `size`, stands at a block's start of `other`, its first
    part having ended at a block's end of `page`. A dash between the two is one that ends the one
    block or opens the other, of their own words."""
    text = other.text
    return text.characters.startswith(wanted.characters[size:], start) and wanted.agrees(
        size, page.ends[end] or other.starts[start]
    ) and all(wanted.agrees(size + index, start + index in text.dashed)
              for index in range(1, len(wanted.characters) - size))  # fmt: skip


def stands(pages: list[_Page], passage: str) -> list[tuple[_Page, int, int]]:
    """Where a passage stands: a page with the first and last of its characters, or two places
    where it runs on from a block's end to another block's start, past a column's end, a figure
    or a page's; none where it is not found. Two parts with no such end between them are two
    sentences of the page, and no passage of it (round 1 of #895)."""
    wanted = _text([passage])[0]
    whole = len(wanted.characters)
    if whole < SHORTEST:
        return []
    for page in pages:
        at = _found_in(page.text, wanted)
        if at >= 0:
            return [(page, at, at + whole)]
    for index, page in enumerate(pages):
        for at, size in _opened(page, wanted):
            for other in pages[index : index + 2]:
                for start in other.starts:
                    if other is page and start < at + size:
                        continue
                    if _goes_on(page, at + size, other, start, wanted, size):
                        return [(page, at, at + size), (other, start, start + whole - size)]
    return []


# --------------------------------------------------------------------------- what is drawn


@dataclass(frozen=True)
class Shown:
    """Where a passage of a work is: the PDF, and each page of it the passage stands on with its
    outline; or the PDF alone, at a page where one is known, with why for the co-author."""

    path: Path
    pages: tuple[tuple[_Page, tuple[Box, ...]], ...] = ()
    at: int | None = None
    why: str = ""


def _drawn(program: str, path: Path, number: int) -> bytes | None:
    """The page as a JPEG, or None where the program gives none."""
    with tempfile.TemporaryDirectory(prefix="manuscript-guard-page-") as folder:
        out = Path(folder) / "page"
        try:
            done = subprocess.run(
                [program, "-f", str(number), "-l", str(number), "-singlefile", "-r", str(DPI),
                 "-jpeg", "-jpegopt", f"quality={QUALITY}", str(path), str(out)],
                capture_output=True, timeout=SECONDS, check=False)  # fmt: skip
            written = out.with_suffix(".jpg")
            if done.returncode != 0 or not written.is_file():
                return None
            return written.read_bytes() or None
        except (OSError, subprocess.SubprocessError):
            return None


def _size(jpeg: bytes) -> tuple[int, int] | None:
    """A JPEG's width and height, from its frame header; None where it has none."""
    at = 2
    while at + 9 < len(jpeg) and jpeg[at] == 0xFF:
        marker, length = jpeg[at + 1], int.from_bytes(jpeg[at + 2 : at + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(jpeg[at + 5 : at + 7], "big")
            return int.from_bytes(jpeg[at + 7 : at + 9], "big"), height
        at += 2 + length
    return None


def _as_laid_out(picture: bytes, page: _Page) -> bool:
    """Whether the picture is the page its words were placed on: a page turned on its side is
    drawn as it is read, and its words' places are another page's."""
    size = _size(picture)
    if size is None or not page.width or not page.height:
        return False
    return abs(size[0] / size[1] - page.width / page.height) < 0.02


def _page_of_text(path: Path, passage: str) -> int | None:
    """The page a passage is found on by the text alone, for the PDF to open at."""
    from manuscript_guard.literature.sources import UnreadableSource, read_in_reading_order

    wanted = _text([passage])[0]
    if len(wanted.characters) < SHORTEST:
        return None
    try:
        pages = read_in_reading_order(path).split("\f")
    except (OSError, UnreadableSource):
        return None
    for number, text in enumerate(pages, 1):
        if _found_in(_text([text])[0], wanted) >= 0:
            return number
    return None


#: What an item says where no page of a work is shown; `SourcePages.not_drawn` has why, for the
#: author, with what is of this computer.
NOT_DRAWN = "no page of it could be drawn where this was built"
TOO_SHORT = "the passage is too short to say where in the PDF it is"
NOT_FOUND = ("the passage was not found in the text of this PDF in one piece or in two: it may run "
             "over a table, a note's mark or the end of a page")  # fmt: skip
NOT_PLACED = "the passage is on this page of the PDF, and could not be outlined"
ON_A_PAGE_NOT_DRAWN = "the page the passage is on could not be drawn where this was built"


class SourcePages:
    """What each item of a round shows of the works it quotes, drawn once for all its pages."""

    def __init__(self, project) -> None:
        self._folder = Path(os.path.abspath(project.path("literature")))
        self._root = Path(os.path.abspath(project.root))
        self._program = renderer()
        self._read: dict[Path, list[_Page] | str] = {}
        self._pictures: dict[tuple[Path, int], bytes | None] = {}
        self._shown: dict[tuple[tuple[Path, ...], str], Shown] = {}
        self._digests: dict[Path, str] = {}
        #: What each page written carries of the works, in the order they were written.
        self.carried: list[Carried] = []
        #: Why a page was not drawn, for each work that travels as its PDF.
        self.not_drawn: dict[str, set[str]] = {}

    def digest(self, path: Path) -> str:
        """The SHA-256 of a PDF, and an empty string for one that cannot be read."""
        if path not in self._digests:
            try:
                self._digests[path] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                self._digests[path] = ""
        return self._digests[path]

    def identity(self, paths: Iterable[Path], passage: str) -> str:
        """What a page shows of a work, whatever drew it: the files' bytes and the passage. Two
        builds on two computers show the same where this is the same."""
        said = " ".join([*(self.digest(path) for path in paths), " ".join(passage.split())])
        return hashlib.sha256(said.encode("utf-8")).hexdigest()[:16]

    def files(self, named: Iterable[str]) -> tuple[Path, ...]:
        """The PDFs an item names that are here, under the project's literature folder as it is
        written: nothing named outside it is sent."""
        found = []
        for name in named:
            path = Path(os.path.abspath(self._root / name))
            if (path.is_relative_to(self._folder) and path.suffix.lower() == ".pdf"
                    and path.is_file() and self.digest(path)):  # fmt: skip
                found.append(path)
        return tuple(dict.fromkeys(found))

    def _placed(self, path: Path) -> list[_Page] | str:
        """The PDF's pages with each word's place, or why there are none."""
        from manuscript_guard.auditing.pdf_layout import NotRebuilt, markup

        if path not in self._read:
            if self._program is None:
                self._read[path] = "poppler's pdftoppm, which draws a page, is not installed"
            else:
                try:
                    self._read[path] = _pages(markup(path, word_reader(self._program))[0])
                except NotRebuilt as why:
                    self._read[path] = str(why)
        return self._read[path]

    def picture(self, path: Path, number: int, *, draw: bool = True) -> bytes | None:
        """The page drawn, once; without `draw`, only where it was drawn already."""
        at = (path, number)
        if at not in self._pictures:
            if not draw:
                return None
            self._pictures[at] = _drawn(self._program, path, number) if self._program else None
        return self._pictures[at]

    def shown(self, paths: tuple[Path, ...], passage: str) -> Shown:
        """Where a passage of a work is, in the first of its PDFs that holds it."""
        at = (paths, passage)
        if at not in self._shown:
            self._shown[at] = self._show(paths, passage)
        return self._shown[at]

    def _show(self, paths: tuple[Path, ...], passage: str) -> Shown:
        if len(folded(passage)) < SHORTEST:
            return self._whole(paths[0], TOO_SHORT)
        whole: Shown | None = None
        for path in paths:
            placed = self._placed(path)
            if isinstance(placed, str):
                found = Shown(path, at=_page_of_text(path, passage), why=NOT_DRAWN)
                self.not_drawn.setdefault(f"{NOT_DRAWN}: {placed}", set()).add(path.name)
            else:
                stood = stands(placed, passage)
                if stood:
                    return Shown(path, pages=_merged(stood))
                number = _page_of_text(path, passage)
                found = Shown(path, at=number, why=NOT_PLACED if number else NOT_FOUND)
            # The first that has the passage in its text, else the work's first.
            if whole is None or (whole.at is None and found.at is not None):
                whole = found
        if whole.why != NOT_DRAWN:
            self.not_drawn.setdefault(whole.why, set()).add(whole.path.name)
        return whole

    def _whole(self, path: Path, why: str) -> Shown:
        self.not_drawn.setdefault(why, set()).add(path.name)
        return Shown(path, why=why)


def _merged(stood: list[tuple[_Page, int, int]]) -> tuple[tuple[_Page, tuple[Box, ...]], ...]:
    """Each page once, with both parts of a passage that runs on within it."""
    pages: dict[int, tuple[_Page, tuple[Box, ...]]] = {}
    for page, start, end in stood:
        held = pages.get(page.number, (page, ()))[1]
        pages[page.number] = (page, held + page.boxes(start, end))
    return tuple(pages.values())


# --------------------------------------------------------------------- as the page reads it


def _uri(kind: str, data: bytes) -> str:
    return f"data:{kind};base64," + base64.b64encode(data).decode("ascii")


@dataclass
class Carried:
    """What one page carries: each picture and PDF once, up to `room` bytes, and how many of
    each; what did not fit is said where it would have stood."""

    room: int
    files: dict[str, str] = field(default_factory=dict)
    pictures: int = 0
    pdfs: int = 0
    left_out: int = 0

    def holds(self, picture: bytes) -> bool:
        return hashlib.sha256(picture).hexdigest()[:12] in self.files

    def add_pictures(self, pictures: list[bytes]) -> list[str] | None:
        """The names the pictures are carried under: all of them, or none where one does not
        fit, since a passage's second page without its first says nothing."""
        named = {hashlib.sha256(one).hexdigest()[:12]: one for one in pictures}
        new = {name: _uri("image/jpeg", one) for name, one in named.items()
               if name not in self.files}  # fmt: skip
        if sum(len(uri) for uri in new.values()) > self.room:
            return None
        self.room -= sum(len(uri) for uri in new.values())
        self.files |= new
        self.pictures += len(new)
        return [hashlib.sha256(one).hexdigest()[:12] for one in pictures]

    def add_pdf(self, path: Path, digest: str) -> str | None:
        """The name the PDF is carried under, or None where it does not fit or cannot be read."""
        name = digest[:12]
        if name in self.files:
            return name
        try:
            if 4 * path.stat().st_size // 3 > self.room:
                return None
            uri = _uri("application/pdf", path.read_bytes())
        except OSError:
            return None
        if len(uri) > self.room:
            return None
        self.room -= len(uri)
        self.files[name] = uri
        self.pdfs += 1
        return name


def _quoted(
    sources: Iterable[dict], pages: SourcePages
) -> Iterator[tuple[str, tuple[Path, ...], str, str]]:
    """Each work and passage an item's `sources` name that is here, once: its key, its files, the
    passage, and what a page of it is known by."""
    seen: set[str] = set()
    for source in sources:
        paths = pages.files(str(one) for one in source.get("files") or ())
        passage = str(source.get("passage") or "")
        of = pages.identity(paths, passage) if paths else ""
        if of and of not in seen:
            seen.add(of)
            yield str(source.get("key") or ""), paths, passage, of


def blocks(sources: Iterable[dict], pages: SourcePages, carried: Carried) -> list[dict]:
    """The evidence an item's `sources` come to, in the order it names them."""
    return [block for key, paths, passage, of in _quoted(sources, pages)
            for block in _blocks_of(key, pages.shown(paths, passage), of, pages, carried)
            ]  # fmt: skip


def named_only(sources: Iterable[dict], pages: SourcePages) -> list[dict]:
    """As `blocks`, drawing nothing: which works and passages would be shown."""
    return [{"kind": "page", "of": of} for _key, _paths, _passage, of in _quoted(sources, pages)]


def _blocks_of(key: str, shown: Shown, of: str, pages: SourcePages,
               carried: Carried) -> list[dict]:  # fmt: skip
    named = f"@{key}, {shown.path.name}" if key else shown.path.name
    why = shown.why
    if shown.pages:
        # Nothing is drawn that cannot be carried: a large round has many pages, and a page a
        # second each to draw.
        # A page each where it is to be drawn, what it takes where it was and is not carried.
        known = [pages.picture(shown.path, page.number, draw=False) for page, _ in shown.pages]
        takes = sum(A_PAGE if one is None else 0 if carried.holds(one) else 4 * len(one) // 3
                    for one in known)  # fmt: skip
        room = carried.room >= takes
        drawn = [pages.picture(shown.path, page.number, draw=room) for page, _ in shown.pages]
        if None not in drawn:
            names = carried.add_pictures(drawn)
            if names is not None:
                return [_page_block(named, of, name, picture, page, boxes) for name, picture,
                        (page, boxes) in zip(names, drawn, shown.pages, strict=True)]  # fmt: skip
        if None not in drawn or not room:
            carried.left_out += 1
            return [_left_out(named, of, "page", shown.pages[0][0].number)]
        why = ON_A_PAGE_NOT_DRAWN
        pages.not_drawn.setdefault(why, set()).add(shown.path.name)
    at = shown.pages[0][0].number if shown.pages else shown.at
    name = carried.add_pdf(shown.path, pages.digest(shown.path))
    if name is None:
        carried.left_out += 1
        return [_left_out(named, of, "PDF", at)]
    return [{"kind": "pdf", "of": of, "pdf": name, "page": at, "caption": named, "note": why}]


def _page_block(named: str, of: str, name: str, picture: bytes, page: _Page,
                boxes: tuple[Box, ...]) -> dict:  # fmt: skip
    outlined = boxes if _as_laid_out(picture, page) else ()
    return {"kind": "page", "of": of, "img": name, "boxes": [list(box) for box in outlined],
            "caption": f"{named}, page {page.number} of the PDF",
            "note": "the passage is outlined" if outlined else "the passage is on this page",
            }  # fmt: skip


def _left_out(named: str, of: str, what: str, page: int | None) -> dict:
    where = f" (page {page})" if page else ""
    return {"kind": "none", "of": of, "caption": named,
            "note": f"The {what}{where} is not in this file, which would have been too large to "
            "send. Read the work itself, or ask the author for it."}  # fmt: skip


__all__ = ["DPI", "Carried", "Shown", "SourcePages", "blocks", "folded", "named_only",
           "renderer", "stands", "word_reader"]  # fmt: skip
