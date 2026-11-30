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

#: A journal's smallest type is read at this, and a page of text comes to some 200 kB.
DPI, QUALITY = 110, 80
#: How long one page may take to draw.
SECONDS = 60
#: Fewer letters than this stand in too many places to say where a passage is.
SHORTEST = 12
#: The part of a passage that runs on from one column, page or block to another is at least this.
PART = 16


@dataclass(frozen=True)
class Drawn:
    """A page drawn: the picture, and the passage's words as boxes, in hundredths of its width
    and height (left, top, width, height)."""

    number: int
    picture: bytes
    boxes: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True)
class Shown:
    """What an item shows of one quoted work: pages drawn, or the PDF with why none is."""

    key: str
    path: Path
    pages: tuple[Drawn, ...] = ()
    pdf: bytes | None = None
    at: int | None = None
    why: str = ""


def letters(text: str) -> str:
    """The letters and digits of a text, folded: what a passage and a page's words share whatever
    the hyphens, the ligatures, the quotation marks and the ends of lines."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in folded if ch.isalnum())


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
    #: The page's letters in reading order, and for each the word it is of.
    text: str = ""
    owner: list[int] = field(default_factory=list)
    words: list[tuple[int, tuple[float, float, float, float]]] = field(default_factory=list)

    def boxes(self, start: int, end: int) -> tuple[tuple[float, float, float, float], ...]:
        """The words of these letters, one box a line, in hundredths of the page."""
        lines: dict[int, list[tuple[float, float, float, float]]] = {}
        for at in sorted(set(self.owner[start:end])):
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
        pieces: list[str] = []
        line_number = 0
        for block in read.blocks:
            for line in block.lines:
                line_number += 1
                for word in line.words:
                    said = letters(word.text)
                    if not said:
                        continue
                    page.owner += [len(page.words)] * len(said)
                    page.words.append((line_number, (word.x0, word.y0, word.x1, word.y1)))
                    pieces.append(said)
        page.text = "".join(pieces)
        pages.append(page)
    return pages


def _longest_start(text: str, wanted: str) -> tuple[int, int]:
    """The longest start of `wanted` that stands in `text`: where, and how many letters."""
    low, high, where = 0, len(wanted), -1
    while low < high:
        middle = (low + high + 1) // 2
        found = text.find(wanted[:middle])
        if found >= 0:
            low, where = middle, found
        else:
            high = middle - 1
    return where, low


def stands(pages: list[_Page], passage: str) -> list[tuple[_Page, int, int]]:
    """Where a passage's letters stand: a page with the first and last of them, or two places
    where it runs on past a column's end, a figure or a page's; none where it is not found."""
    wanted = letters(passage)
    if len(wanted) < SHORTEST:
        return []
    for page in pages:
        at = page.text.find(wanted)
        if at >= 0:
            return [(page, at, at + len(wanted))]
    for index, page in enumerate(pages):
        at, size = _longest_start(page.text, wanted)
        rest = wanted[size:]
        if size < PART or len(rest) < PART:
            continue
        for other in pages[index : index + 2]:
            then = other.text.find(rest, at + size if other is page else 0)
            if then >= 0:
                return [(page, at, at + size), (other, then, then + len(rest))]
    return []


# --------------------------------------------------------------------------- what is drawn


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

    wanted = letters(passage)
    if len(wanted) < SHORTEST:
        return None
    try:
        pages = read_in_reading_order(path).split("\f")
    except (OSError, UnreadableSource):
        return None
    for number, text in enumerate(pages, 1):
        if wanted in letters(text):
            return number
    return None


class SourcePages:
    """What each item of a round shows of the works it quotes, drawn once for all its pages."""

    def __init__(self, project) -> None:
        self._folder = project.path("literature").resolve()
        self._root = Path(project.root)
        self._program = renderer()
        self._read: dict[Path, list[_Page] | str] = {}
        self._pictures: dict[tuple[Path, int], bytes | None] = {}
        self._shown: dict[tuple[Path, str], Shown] = {}
        self._digests: dict[Path, str] = {}
        #: What each page written carries of the works, in the order they were written.
        self.carried: list[Carried] = []
        #: Why a page was not drawn, for each work that travels as its PDF.
        self.not_drawn: dict[str, set[str]] = {}

    def identity(self, path: Path, passage: str) -> str:
        """What a page shows of a work, whatever drew it: the file's bytes and the passage. Two
        builds on two computers show the same where this is the same. Empty for a file that
        cannot be read."""
        if path not in self._digests:
            try:
                self._digests[path] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                self._digests[path] = ""
        held = self._digests[path]
        said = f"{held} {letters(passage)}"
        return hashlib.sha256(said.encode("utf-8")).hexdigest()[:16] if held else ""

    def file(self, named: str) -> Path | None:
        """A file an item names, under `literature/`, and there; nothing outside it is sent."""
        path = (self._root / named).resolve()
        inside = path.is_relative_to(self._folder)
        return path if inside and path.suffix.lower() == ".pdf" and path.is_file() else None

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

    def _picture(self, path: Path, number: int) -> bytes | None:
        at = (path, number)
        if at not in self._pictures:
            self._pictures[at] = _drawn(self._program, path, number) if self._program else None
        return self._pictures[at]

    def shown(self, key: str, path: Path, passage: str) -> Shown:
        """What to show of the work at `path` for a passage of it."""
        at = (path, letters(passage))
        if at not in self._shown:
            self._shown[at] = self._show(key, path, passage)
        return self._shown[at]

    def _show(self, key: str, path: Path, passage: str) -> Shown:
        placed = self._placed(path)
        if isinstance(placed, str):
            why = f"no page of it could be drawn where this was built: {placed}"
        else:
            found = stands(placed, passage)
            pages = [drawn for drawn in (self._page(path, *one) for one in found) if drawn]
            if pages and len(pages) == len(found):
                return Shown(key, path, pages=_merged(pages))
            why = "the page the passage is on could not be drawn where this was built"
            if not found:
                why = "the passage was not found in the text of this PDF"
        self.not_drawn.setdefault(why, set()).add(path.name)
        try:
            data = path.read_bytes()
        except OSError:
            return Shown(key, path, why=f"{path.name} could not be read where this was built")
        return Shown(key, path, pdf=data, at=_page_of_text(path, passage), why=why)

    def _page(self, path: Path, page: _Page, start: int, end: int) -> Drawn | None:
        picture = self._picture(path, page.number)
        if picture is None:
            return None
        boxes = page.boxes(start, end) if _as_laid_out(picture, page) else ()
        return Drawn(page.number, picture, boxes)


def _merged(pages: Iterable[Drawn]) -> tuple[Drawn, ...]:
    """A page once, with both parts of a passage that runs on within it."""
    by_number: dict[int, Drawn] = {}
    for one in pages:
        held = by_number.get(one.number)
        boxes = (held.boxes if held else ()) + one.boxes
        by_number[one.number] = Drawn(one.number, one.picture, boxes)
    return tuple(by_number.values())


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

    def add(self, kind: str, data: bytes) -> str | None:
        name = hashlib.sha256(data).hexdigest()[:12]
        if name not in self.files:
            uri = _uri(kind, data)
            if len(uri) > self.room:
                return None
            self.room -= len(uri)
            self.files[name] = uri
            if kind == "application/pdf":
                self.pdfs += 1
            else:
                self.pictures += 1
        return name


def _quoted(sources: Iterable[dict], pages: SourcePages) -> Iterator[tuple[str, Path, str, str]]:
    """Each work and passage an item's `sources` name that is here, once: its key, its file, the
    passage, and what a page of it is known by."""
    seen: set[str] = set()
    for source in sources:
        path, passage = pages.file(str(source.get("file") or "")), str(source.get("passage") or "")
        of = pages.identity(path, passage) if path is not None else ""
        if of and of not in seen:
            seen.add(of)
            yield str(source.get("key") or ""), path, passage, of


def blocks(sources: Iterable[dict], pages: SourcePages, carried: Carried) -> list[dict]:
    """The evidence an item's `sources` come to, in the order it names them."""
    return [block for key, path, passage, of in _quoted(sources, pages)
            for block in _blocks_of(pages.shown(key, path, passage), of, carried)]  # fmt: skip


def named_only(sources: Iterable[dict], pages: SourcePages) -> list[dict]:
    """As `blocks`, drawing nothing: which works and passages would be shown."""
    return [{"kind": "page", "of": of} for _key, _path, _passage, of in _quoted(sources, pages)]


def _blocks_of(shown: Shown, of: str, carried: Carried) -> list[dict]:
    named = f"@{shown.key}, {shown.path.name}" if shown.key else shown.path.name
    if shown.pages:
        drawn = []
        for one in shown.pages:
            name = carried.add("image/jpeg", one.picture)
            if name is None:
                carried.left_out += 1
                return [_left_out(named, of, "page", one.number)]
            drawn.append({
                "kind": "page", "of": of, "img": name, "boxes": [list(box) for box in one.boxes],
                "caption": f"{named}, page {one.number} of the PDF",
                "note": "the passage is outlined" if one.boxes else "the passage is on this page",
            })  # fmt: skip
        return drawn
    if shown.pdf is None:
        return [{"kind": "none", "of": of, "caption": named, "note": shown.why}]
    name = carried.add("application/pdf", shown.pdf)
    if name is None:
        carried.left_out += 1
        return [_left_out(named, of, "PDF", shown.at)]
    return [{"kind": "pdf", "of": of, "pdf": name, "page": shown.at, "caption": named,
             "note": shown.why}]  # fmt: skip


def _left_out(named: str, of: str, what: str, page: int | None) -> dict:
    where = f" (page {page})" if page else ""
    return {"kind": "none", "of": of, "caption": named,
            "note": f"The {what}{where} is not in this file, which would have been too large to "
            "send. Read the work itself, or ask the author for it."}  # fmt: skip


__all__ = ["DPI", "Carried", "Drawn", "Shown", "SourcePages", "blocks", "letters", "named_only",
           "renderer", "stands", "word_reader"]  # fmt: skip
