"""The page of a cited work a co-author reads, as a picture with the passage marked (#806).

A co-author asked whether a source says what a sentence says had the quoted words and no source:
the paper was to be found elsewhere, so the check was not done in the one file. Where the cited
work's PDF is under `literature/sources/`, the page the passage stands on travels with the item
now, drawn by poppler's `pdftoppm`, the passage's words outlined from where `pdftotext
-bbox-layout` sets them (Basile, 2026-11-26).

Where no page is known for an item (no passage recorded, or its words not in the text the PDF
gives, as a scan's), the PDF's first page is shown and the item says why. Where no page can be
drawn (no poppler, or its `pdftotext` another program's), the PDF itself travels, opened at the
page the passage is found on where one is, and the item says so. A work's page or PDF is carried
once, however many items show it. Where they would make the file too large to send, the pages
are drawn smaller, and those that still do not fit are left out, the first pages first, each
item saying so (Basile, 2026-11-30). Nothing here is required: a project with no poppler and no
PDF has the pages it had.

None of it is in an item's digest. What a co-author is asked is the item's words, and a picture
drawn larger, on another computer or not at all asks them the same (`items.digest_of`).
"""

from __future__ import annotations

import base64
import hashlib
import re
import subprocess
import tempfile
import unicodedata
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from manuscript_guard.other_computers import other_computer

#: What a page is drawn at: a journal's smallest type is read at the first, where a page of text
#: comes to some 200 kB; the second is for a file the first would make too large to send.
RESOLUTIONS = (110, 90)
QUALITY = 70
#: How long one page may take to draw, and how many are drawn at once.
SECONDS = 60
AT_ONCE = 4
#: Fewer letters than this stand in too many places to say where a passage is.
SHORTEST = 12


@dataclass(frozen=True)
class Drawn:
    """A page drawn: the picture, and the passage's words as boxes, in hundredths of its width
    and height (left, top, width, height)."""

    number: int
    picture: bytes
    boxes: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True)
class Shown:
    """What an item shows of one quoted work: pages drawn, or the PDF with why none is. `of` is
    what it is known by, whatever drew it; `first` says the page is the PDF's first, since the
    passage's is not known, and `why` then says why; `detail` says it further to the author, and
    is not in the page."""

    key: str
    path: Path
    of: str = ""
    pages: tuple[Drawn, ...] = ()
    pdf: bytes | None = None
    at: int | None = None
    why: str = ""
    detail: str = ""
    first: bool = False

    @property
    def files(self) -> tuple[tuple[str, bytes], ...]:
        """What it needs carried, each with its media type."""
        if self.pages:
            return tuple(("image/jpeg", one.picture) for one in self.pages)
        return (("application/pdf", self.pdf),) if self.pdf is not None else ()


#: A decimal point, The Lancet's raised one among them: 2.6 is not 26.
_POINT = re.compile(r"(?<=\d)[.\N{MIDDLE DOT}](?=\d)")
#: What stands for one while the rest is taken out.
_KEPT = chr(0)


def letters(text: str) -> str:
    """The letters and digits of a text, folded, and the points of its numbers: what a passage and
    a page's words share whatever the hyphens, the ligatures, the quotation marks and the ends of
    lines."""
    folded = unicodedata.normalize("NFKC", text.replace(_KEPT, "")).casefold()
    marked = _POINT.sub(_KEPT, folded)
    return "".join("." if ch == _KEPT else ch for ch in marked if ch.isalnum() or ch == _KEPT)


#: The signs of a comparison, by the way they point: less, then more.
_POINTS = {sign: way for way, signs in (
    (-1, "<\N{LESS-THAN OR EQUAL TO}\N{LESS-THAN OVER EQUAL TO}\N{LESS-THAN OR SLANTED EQUAL TO}"),
    (1, ">\N{GREATER-THAN OR EQUAL TO}\N{GREATER-THAN OVER EQUAL TO}"
        "\N{GREATER-THAN OR SLANTED EQUAL TO}"),
) for sign in signs}  # fmt: skip


def comparisons(text: str) -> dict[int, set[int]]:
    """The ways the signs of comparison in a text point, by how many of its letters stand before
    them; a full-width sign is the sign."""
    found: dict[int, set[int]] = {}
    for at, ch in enumerate(text):
        way = _POINTS.get(unicodedata.normalize("NFKC", ch))
        if way is not None:
            found.setdefault(len(letters(text[:at])), set()).add(way)
    return found


def renderer() -> str | None:
    """Poppler's `pdftoppm`: the one beside the `pdftotext` asked for each word's place
    (`pdf_program.beside`), else the one on PATH; None where there is neither."""
    from manuscript_guard import pdf_program

    return pdf_program.beside("pdftoppm")


def word_reader(drawer: str) -> str | None:
    """The `pdftotext` that gives each word's place: the one asked for it
    (`pdf_program.places_program`) where it is beside `drawer`, is the only one found or is
    poppler's, it having run where another may not; else, the one chosen being Xpdf's, the
    one beside `drawer`, poppler's own; else the one chosen."""
    from manuscript_guard import pdf_program

    chosen = pdf_program.places_program()
    folder = Path(drawer).parent
    # One taken untried is the only pdftotext found, on PATH or named: none other is beside
    # `drawer` to be had, so it is not asked whose it is.
    if chosen is not None and (Path(chosen).parent == folder or not pdf_program.placing().tried
                               or pdf_program.family(chosen) == "poppler"):
        return chosen
    return pdf_program.in_folder("pdftotext", folder) or chosen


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
    #: The letters of the page's own text: those before and after are its running head's and
    #: foot's and its number's, which the PDF's other pages repeat.
    body_start: int = 0
    body_end: int = 0
    #: Where in the letters each sign of a comparison stands, and the ways those there point: the
    #: page's own text's, and those of its running head and foot.
    points: dict[int, set[int]] = field(default_factory=dict)
    repeated: dict[int, set[int]] = field(default_factory=dict)

    def add(self, word: str, line: int, box: tuple[float, float, float, float],
            own: bool = True) -> None:  # fmt: skip
        """A word of the page, by its letters; `own` unless it is of what its pages repeat."""
        said = letters(word)
        there = self.points if own else self.repeated
        for at, ways in comparisons(word).items():
            there.setdefault(len(self.text) + at, set()).update(ways)
        if not said:
            return
        self.owner += [len(self.words)] * len(said)
        self.words.append((line, box))
        self.text += said

    def denies(self, asked: dict[int, set[int]], at: int, over: bool = False) -> bool:
        """Whether the signs of the page, where a piece standing at `at` has one, point the other
        way: p > 0.05 for p < 0.05. Not those of its running head or foot for a piece that runs
        `over` the page's end, past them."""
        for offset, ways in asked.items():
            printed = self.points.get(at + offset, set())
            if not over:
                printed = printed | self.repeated.get(at + offset, set())
            if printed and printed.isdisjoint(ways):
                return True
        return False

    def joined(self, at: int) -> bool:
        """Whether the letters either side of a place are one word's letters, or one number's,
        in a script that spaces its words."""
        from manuscript_guard.literature.sources import _letters_to_a_word

        if not 0 < at < len(self.text) or self.owner[at - 1] != self.owner[at]:
            return False
        before, after = self.text[at - 1], self.text[at]
        if _letters_to_a_word(before) or _letters_to_a_word(after):
            return False
        return before.isalpha() == after.isalpha()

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
    from manuscript_guard.auditing.pdf_layout import _running, parse

    parsed = parse(markup)
    repeated = _running(parsed)[0]
    pages = []
    for read in parsed:
        page = _Page(read.number, read.width, read.height)
        begun = False
        for number, line in enumerate(line for block in read.blocks for line in block.lines):
            own = id(line) not in repeated
            if own and not begun:
                page.body_start, begun = len(page.text), True
            for word in line.words:
                page.add(word.text, number, (word.x0, word.y0, word.x1, word.y1), own)
            if own:
                page.body_end = len(page.text)
        pages.append(page)
    return pages


def _pages_of_text(text: str) -> list[_Page]:
    """The pages a PDF's plain text gives, parted by a form feed: the words and no places."""
    pages = []
    for number, said in enumerate(text.split("\f"), 1):
        page = _Page(number, 0.0, 0.0)
        for word in said.split():
            page.add(word, 0, (0.0, 0.0, 0.0, 0.0))
        page.body_end = len(page.text)
        pages.append(page)
    return pages


@dataclass(frozen=True)
class _Piece:
    """A run of a passage's words: its letters, and the comparisons among them."""

    letters: str
    asked: dict[int, set[int]]


def _find(page: _Page, piece: _Piece, start: int = 0) -> int:
    """Where a piece stands on the page, from `start` on, or -1: not from the middle of a word
    or a number, so that 14 is not found in 114, nor where a comparison points the other way. A
    reference's number set after a word is no part of it ("patients.12")."""
    wanted = piece.letters
    at = page.text.find(wanted, start)
    while at >= 0:
        if not (page.joined(at) or page.joined(at + len(wanted)) or page.denies(piece.asked, at)):
            return at
        at = page.text.find(wanted, at + 1)
    return -1


def _pieces(passage: str) -> list[_Piece]:
    """Each piece of a passage long enough to say where it stands: the author's
    "[...]" parts it, and "[sic]" is no word of it."""
    from manuscript_guard.gates.quotations import _ELIDED, _SIC

    pieces = (_Piece(letters(piece), comparisons(piece))
              for piece in _ELIDED.split(_SIC.sub(" ", passage)))  # fmt: skip
    return [piece for piece in pieces if len(piece.letters) >= SHORTEST]


def stands(pages: list[_Page], passage: str) -> list[tuple[_Page, int, int]]:
    """Where a passage's letters stand: each place as a page with the first and last of them;
    none where a piece of it is not found after the one before, as G7 reads a passage with words
    left out. A piece too short to place is not looked for."""
    found: list[tuple[_Page, int, int]] = []
    index, start = 0, 0
    for piece in _pieces(passage):
        places = _one_piece(pages, piece, index, start)
        if not places:
            return []
        found += places
        last, _first, start = places[-1]
        index = pages.index(last)
    return found


def _one_piece(pages: list[_Page], piece: _Piece, index: int, start: int
               ) -> list[tuple[_Page, int, int]]:  # fmt: skip
    """Where one piece first stands, from a place on: one place, or two where it runs on over a
    page's end."""
    for at, page in enumerate(pages[index:], index):
        first = _find(page, piece, start if at == index else 0)
        if first >= 0:
            return [(page, first, first + len(piece.letters))]
        over = _over_the_end(page, pages[at + 1], piece) if at + 1 < len(pages) else []
        if over and over[0][1] >= (start if at == index else 0):
            return over
    return []


def _over_the_end(page: _Page, after: _Page, piece: _Piece) -> list[tuple[_Page, int, int]]:
    """Where a piece stands over a page's end: its first letters end the page's text and the rest
    starts the next page's, nothing between the two but what the PDF's pages repeat, a running
    head or foot and a page's number. Nothing else is passed over: pieced together round a block
    of the page, a source that says otherwise was shown with the passage outlined (rounds 1 and 2
    of #898)."""
    wanted = piece.letters
    joined = page.text[: page.body_end] + after.text[after.body_start :]
    first = joined.find(wanted, max(0, page.body_end - len(wanted) + 1))
    size = page.body_end - first
    end = after.body_start + len(wanted) - size
    if first < 0 or not 0 < size < len(wanted) or page.joined(first) or after.joined(end):
        return []
    before = after.body_start - size
    if page.denies(piece.asked, first, over=True) or after.denies(piece.asked, before, over=True):
        return []
    return [(page, first, page.body_end), (after, after.body_start, end)]


# --------------------------------------------------------------------------- what is drawn


def _drawn(program: str, path: Path, number: int, resolution: int) -> bytes | None:
    """The page as a JPEG, or None where the program gives none in time."""
    with tempfile.TemporaryDirectory(prefix="manuscript-guard-page-") as folder:
        out = Path(folder) / "page"
        try:
            done = subprocess.run(
                [program, "-f", str(number), "-l", str(number), "-singlefile",
                 "-r", str(resolution), "-jpeg", "-jpegopt", f"quality={QUALITY}",
                 str(path), str(out)],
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


class SourcePages:
    """What each item of a round shows of the works it quotes, drawn once for all its pages."""

    def __init__(self, project, say: Callable[[str], None] | None = None) -> None:
        self._say = say
        literature = project.path("literature")
        # A `sources` that is a link, to a shared folder say, is the project's own all the same;
        # not one to a folder that holds the project, whose other files are not its sources.
        linked = (literature / "sources").resolve()
        holds = Path(project.root).resolve().is_relative_to(linked)
        self._folders = (literature.resolve(), *(() if holds else (linked,)))
        self._root = Path(project.root)
        self._program = renderer()
        self._read: dict[Path, list[_Page] | str] = {}
        self._texts: dict[Path, list[_Page]] = {}
        self._layouts: dict[Path, list[_Page]] = {}
        self._pictures: dict[tuple[Path, int, int], bytes | None] = {}
        self._digests: dict[Path, str] = {}
        #: What each page written carries of the works, in the order they were written.
        self.carried: list[Carried] = []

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
        asked = sorted((at, *sorted(ways)) for at, ways in comparisons(passage).items())
        said += f" {asked}" if asked else ""
        return hashlib.sha256(said.encode("utf-8")).hexdigest()[:16] if held else ""

    def file(self, named: str) -> Path | None:
        """A file an item names, under `literature/`, and there; nothing outside it is sent, nor
        looked for on another computer."""
        if other_computer(named, self._root):
            return None
        path = (self._root / named).resolve()
        inside = any(path.is_relative_to(folder) for folder in self._folders)
        return path if inside and path.suffix.lower() == ".pdf" and path.is_file() else None

    def quoted(self, sources: Iterable[dict]) -> list[Quoted]:
        """Each work and passage an item's `sources` name that is here, once."""
        found: dict[str, Quoted] = {}
        for source in sources:
            path = self.file(str(source.get("file") or ""))
            passage = str(source.get("passage") or "")
            of = self.identity(path, passage) if path is not None else ""
            if of:
                found.setdefault(of, Quoted(str(source.get("key") or ""), path, passage, of))
        return list(found.values())

    @property
    def draws(self) -> bool:
        """Whether a program that draws a page is here."""
        return self._program is not None

    def _placed(self, path: Path) -> list[_Page] | str:
        """The PDF's pages with each word's place, or why there are none."""
        from manuscript_guard.auditing.pdf_layout import NotRebuilt, markup

        if path not in self._read:
            if self._program is None:
                self._read[path] = "poppler's pdftoppm, which draws a page, is not installed"
            else:
                try:
                    read = _pages(markup(path, word_reader(self._program))[0])
                    self._read[path] = read or "poppler reads no page of it"
                except NotRebuilt as why:
                    self._read[path] = str(why)
        return self._read[path]

    def _places(self, one: Quoted) -> list[tuple[_Page, int, int]] | str:
        """Where the passage stands; the page it stands on in the text laid out, with no place
        on it, where only that holds it together (`_laid_out`); or the PDF's first page where
        neither is known. Why, where no page can be drawn."""
        placed = self._placed(one.path)
        if isinstance(placed, str):
            return placed
        found = stands(placed, one.passage)
        if found:
            return found
        number = self._laid_out(one.path, one.passage)
        return [(next((page for page in placed if page.number == number), placed[0]), 0, 0)]

    def _laid_out(self, path: Path, passage: str) -> int | None:
        """The page a passage stands on in the PDF's text laid out, which G7 finds a quote in,
        where the words' places and the reading order do not hold it together: a table's row read
        across, or the lines of two columns side by side. `checker build` said of a quote `check`
        had found that its words were not found together (HTA B10). None where poppler reads no
        text, or the text does not hold it either."""
        from manuscript_guard.literature.sources import _pdftotext

        if path not in self._layouts:
            try:
                text = _pdftotext(path, layout=True)
            except OSError:
                text = None
            self._layouts[path] = _pages_of_text(text) if text else []
        found = stands(self._layouts[path], passage)
        return found[0][0].number if found else None

    def draw(self, quoted: Iterable[Quoted], resolution: int) -> None:
        """Every page these need, a few at once."""
        wanted: dict[tuple[Path, int, int], None] = {}
        for one in quoted:
            places = self._places(one)
            if not isinstance(places, str):
                wanted.update({(one.path, page.number, resolution): None for page, *_ in places})
        todo = [one for one in wanted if one not in self._pictures]
        if todo and self._say is not None:
            self._say(f"drawing {len(todo)} page(s) of the cited works, a second or so each")
        with ThreadPoolExecutor(AT_ONCE) as several:
            drawn = list(several.map(lambda one: _drawn(self._program, *one), todo))
        self._pictures.update(zip(todo, drawn, strict=True))

    def shown(self, one: Quoted, resolution: int) -> Shown:
        """What to show of a work for a passage of it, once `draw` has drawn it."""
        bare = Shown(one.key, one.path, one.of)
        places = self._places(one)
        if isinstance(places, str):
            return self._whole(bare, one.passage, "no page of it could be drawn where this was "
                               "built", places)  # fmt: skip
        pages = []
        for page, start, end in places:
            picture = self._pictures.get((one.path, page.number, resolution))
            if picture is None:
                return self._whole(bare, one.passage,
                                   "its page could not be drawn where this was built")  # fmt: skip
            outlined = end > start and _as_laid_out(picture, page)
            pages.append(Drawn(page.number, picture, page.boxes(start, end) if outlined else ()))
        if places[0][2] > places[0][1]:
            return replace(bare, pages=_merged(pages))
        if self._laid_out(one.path, one.passage) == places[0][0].number:
            return replace(bare, pages=tuple(pages), why=LAID_OUT)
        return replace(bare, pages=tuple(pages), first=True, why=_no_page(one.passage))

    def _whole(self, shown: Shown, passage: str, why: str, detail: str = "") -> Shown:
        """The PDF itself, opened at the page the passage is on where its text gives that.
        `detail` is for the author: it can name a program by its place on this computer."""
        try:
            data = shown.path.read_bytes()
        except OSError:
            return replace(shown, why="the file could not be read where this was built")
        at = self._page_of_text(shown.path, passage)
        if at is None:
            why += f"; {_no_page(passage)}"
        return replace(shown, pdf=data, at=at, why=why, detail=detail)

    def _page_of_text(self, path: Path, passage: str) -> int | None:
        """The page a passage is found on by the text alone, for the PDF to open at."""
        from manuscript_guard.literature.sources import UnreadableSource, read_in_reading_order

        if path not in self._texts:
            try:
                self._texts[path] = _pages_of_text(read_in_reading_order(path))
            except (OSError, UnreadableSource):
                self._texts[path] = []
        found = stands(self._texts[path], passage)
        return found[0][0].number if found else self._laid_out(path, passage)


@dataclass(frozen=True)
class Quoted:
    """A passage an item names of a work whose PDF is here, "" where it has none of it."""

    key: str
    path: Path
    passage: str
    of: str


#: Why a passage's page is shown with nothing outlined on it.
LAID_OUT = ("its words stand together only as the page is laid out, as a table's row is read "
            "across, so it is not outlined")  # fmt: skip


def _no_page(passage: str) -> str:
    """Why the page a passage is on is not known."""
    if not passage.strip():
        return "no passage of it is recorded for this sentence"
    if not _pieces(passage):
        return "the words quoted are too few to look for in it"
    return "the words quoted were not found together in the text it gives"


def _merged(pages: Iterable[Drawn]) -> tuple[Drawn, ...]:
    """A page once, with both parts of a passage that runs on within it."""
    by_number: dict[int, Drawn] = {}
    for one in pages:
        held = by_number.get(one.number)
        boxes = (held.boxes if held else ()) + one.boxes
        by_number[one.number] = Drawn(one.number, one.picture, boxes)
    return tuple(by_number.values())


# --------------------------------------------------------------------- as the page reads it


def _name(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _uri(kind: str, data: bytes) -> str:
    return f"data:{kind};base64," + base64.b64encode(data).decode("ascii")


@dataclass
class Carried:
    """What one page carries: each picture and PDF once, up to `room` bytes, and what is said of
    it where the pages are built."""

    room: int
    files: dict[str, str] = field(default_factory=dict)
    pictures: int = 0
    pdfs: int = 0
    #: How many items show each work without its page, which did not fit.
    left_out: dict[str, int] = field(default_factory=dict)
    #: The files of which an item shows the first page, or the PDF whole, by why.
    reasons: dict[str, set[str]] = field(default_factory=dict)

    def take(self, shown: Shown) -> None:
        """Carry the files it needs: all of them or, where they do not fit, none."""
        needed = {_name(data): (kind, _uri(kind, data)) for kind, data in shown.files
                  if _name(data) not in self.files}  # fmt: skip
        size = sum(len(uri) for _kind, uri in needed.values())
        if size > self.room:
            return
        self.room -= size
        for name, (kind, uri) in needed.items():
            self.files[name] = uri
            self.pdfs += kind == "application/pdf"
            self.pictures += kind != "application/pdf"

    def holds(self, shown: Shown) -> bool:
        return all(_name(data) in self.files for _kind, data in shown.files)


def carry(named: list[list[dict]], pages: SourcePages, room: int) -> tuple[Carried, list[list]]:
    """What a page carries of the works its items name, one list of `sources` for each item, and
    the evidence of each. The pages a passage is on are carried before first pages, and either
    in the order of the items."""
    quoted = [pages.quoted(sources) for sources in named]
    flat = [one for of_item in quoted for one in of_item]
    for resolution in RESOLUTIONS:
        if pages.draws:
            pages.draw(flat, resolution)
        shown = [_one_first_page([pages.shown(one, resolution) for one in of_item])
                 for of_item in quoted]  # fmt: skip
        every = [one for of_item in shown for one in of_item]
        held = Carried(room)
        for first in (False, True):
            for one in every:
                if one.first is first:
                    held.take(one)
        if not pages.draws or all(held.holds(one) for one in every):
            break
    evidence = []
    for of_item in shown:
        evidence.append([block for one in of_item for block in _blocks_of(one, held)])
        missing = {one.key or one.path.name for one in of_item if not held.holds(one)}
        for key in missing:
            held.left_out[key] = held.left_out.get(key, 0) + 1
    return held, evidence


def _one_first_page(of_item: list[Shown]) -> list[Shown]:
    """A work's first page once in an item, and not where the item shows another page of it: the
    passage whose page is not known then has only its reason."""
    seen = {one.path for one in of_item if one.pages and not one.first}
    kept = []
    for one in of_item:
        if one.first and one.path in seen:
            one = replace(one, pages=(), first=False)
        elif one.first:
            seen.add(one.path)
        kept.append(one)
    return kept


def named_only(sources: Iterable[dict], pages: SourcePages) -> list[dict]:
    """As `carry`'s evidence of an item, drawing nothing: which works and passages would be
    shown."""
    return [{"kind": "page", "of": one.of} for one in pages.quoted(sources)]


def _blocks_of(shown: Shown, held: Carried) -> list[dict]:
    named = f"@{shown.key}, {shown.path.name}" if shown.key else shown.path.name
    if shown.why:
        said = f"{shown.why} ({shown.detail})" if shown.detail else shown.why
        held.reasons.setdefault(said, set()).add(shown.path.name)
    if not shown.files:
        return [{"kind": "none", "of": shown.of, "caption": named, "note": _sentence(shown.why)}]
    if not held.holds(shown):
        what = "PDF" if shown.pdf is not None else "page"
        return [{"kind": "none", "of": shown.of, "caption": named,
                 "note": f"The {what} is not in this file, which would have been too large to "
                 "send. Read the work itself, or ask the author for it."}]  # fmt: skip
    if shown.pdf is not None:
        return [{"kind": "pdf", "of": shown.of, "pdf": _name(shown.pdf), "page": shown.at,
                 "caption": named, "note": _sentence(shown.why)}]  # fmt: skip
    drawn = []
    for one in shown.pages:
        note = "the passage is outlined" if one.boxes else "the passage is on this page"
        if shown.first:
            note = f"the first page, since {shown.why}"
        elif shown.why:
            note = f"{note}; {shown.why}"
        drawn.append({"kind": "page", "of": shown.of, "img": _name(one.picture),
                      "boxes": [list(box) for box in one.boxes],
                      "caption": f"{named}, page {one.number} of the PDF",
                      "note": note})  # fmt: skip
    return drawn


def _sentence(why: str) -> str:
    return f"{why[:1].upper()}{why[1:]}." if why else ""


__all__ = ["RESOLUTIONS", "Carried", "Drawn", "Quoted", "Shown", "SourcePages", "carry",
           "letters", "named_only", "renderer", "stands", "word_reader"]  # fmt: skip
