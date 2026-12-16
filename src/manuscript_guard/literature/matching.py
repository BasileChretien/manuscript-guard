"""Whether a PDF is the cited work: its DOI or its title where a work's own are printed.

A file kept under a citation key is what G7 holds every quote of that work to, and what a
co-author is shown as the work. A publisher's landing page saved as the PDF, a preview of the
first page, a supplement, a correction notice, or another paper filed under the key would then
pass for the source, and a quote checked against it would prove nothing. So a PDF fetched from
the web, or found in a folder of downloads, is kept only where it shows it is the work, and
where the evidence is not exact it is refused rather than guessed at (round 1 of #565):

* **its DOI** is on its first two pages, or in its metadata (XMP's `prism:doi`, the Info
  dictionary's `/doi`, `dc:identifier`); or
* **its title,** as `references.bib` gives it, makes up whole lines near the top of one of its
  first two pages, compared on letters and digits only, so that the line breaks, hyphens,
  capitals and accents of a typeset title do not matter. A title running on in a sentence is
  not a title: a paper whose abstract uses a cited review's title as a phrase was filed as the
  review. A title shorter than twenty letters and digits ("Editorial") is no evidence. A line
  `pdftotext -layout` sets two pieces of text on, two or more spaces apart, is read as a piece
  under a piece, each going on in a piece under it on the next line: arXiv's identifier and a
  publisher's notice, printed in the margin, set beside a title's first line, and a page's
  second column beside each of its lines, hid it (athlete-leakage-study A6, Basile, 2026-12-11).

And it is refused, whatever it shows, where

* **its metadata names another DOI,** or its first page prints one: it is another work, which
  names this one, or several. A first page that prints others only above the line where the
  work's title begins, the end of the article before it in the issue, is the work's where the
  work's own DOI is printed further on in the PDF, which is then read to its end (A6);
* **its head says it is about the work rather than the work:** a supplement ("Supplementary
  Appendix", "Supplement to:", "Supporting Information"), a correction ("Correction to:",
  "Erratum", "Corrigendum", "Retraction"), a reply or a comment ("In reply", "Reply to",
  "Response to", "Comment on"), unless the cited work's own title says so; a journal's
  label "Supplement Article", over an article of a supplement issue, is the work's. The head
  is the lines above the title, the title's own and the three under them (round 1 of #1067),
  and under the end of the article before it, the lines under that article's DOI;
* **it is a preview:** fewer than half the pages `references.bib` gives the work (`preview`).

Only the first two pages are read. A paper's reference list, which names other works' DOIs
and titles, comes at its end; a cover page a repository adds before the article names the
article too.
"""

from __future__ import annotations

import functools
import re
import subprocess
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

#: How many pages are read for the evidence.
PAGES = 2
#: The fewest letters and digits a title is held as evidence with.
SHORTEST_TITLE = 20
#: How far down a page its title is looked for, in lines: below that is the running text.
TITLE_LINES = 40
#: How many lines a typeset title is set over, at most.
TITLE_SPAN = 6
#: Where a head saying what kind of document it is stands when no title is found: the top.
HEAD_LINES = 12
#: How many lines under a found title's own lines are read for what the document is about
#: the work: a supplement's "Supporting Information" set under its title (round 1 of #1067).
UNDER_TITLE = 3
PDF_HEADER = b"%PDF-"
#: A piece of a laid-out line: text whose words are one space apart.
_PIECE = re.compile(r"[^ \t]+(?: [^ \t]+)*")

#: A DOI where the XMP packet says which work a PDF is, mostly written uncompressed: an
#: element's text or an attribute's value, which ends at `<` or a quote. Its brackets are
#: kept: a Lancet DOI holds "(20)" (round 1 of #565: it was cut at the first one).
_XMP_DOI = re.compile(
    rb"(?i)(?:prism:doi|pdfx:doi|crossmark:doi|dc:identifier)"
    rb"[\s>\"'=]{0,8}(?:<rdf:li>)?\s*(?:doi:|https?://(?:dx\.)?doi\.org/)?"
    rb"(10\.\d{4,9}/[^\s<>\"']+)"
)
#: Where the Info dictionary gives a DOI: its `/doi` key, then a literal string, read by
#: `_literal` to the bracket that closes it (round 2 of #565: Nature, BMC and Elsevier write
#: `/doi(...)/Author(...)` with nothing between, and the DOI ran on into the next key).
_INFO_DOI = re.compile(rb"(?i)/doi\s*\(")
_A_DOI = re.compile(r"(?i)^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)$")
#: A DOI printed on a page.
_PAGE_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>\]\[]+")
_LATEX = re.compile(r"\\[A-Za-z]+\s*")
#: An apostrophe, straight or as pdftotext prints a typeset one (review of #595: "Author’s
#: reply" was filed as the work).
_APOSTROPHE = "['" + chr(0x2019) + "]"
#: The heads of a document about a work rather than the work, each with what it is called;
#: their words as far apart as `pdftotext -layout` sets them. "Supplement Article" is the
#: label Clin Infect Dis and J Infect Dis set over each article of a supplement issue, the
#: article itself, which was refused as a supplement (round 2 of #565).
_KINDS = (
    (re.compile(r"(?i)^\W*(?:supplement(?:ary|al)\b|supplement\b(?!\s+articles?\b)"
                r"|supporting\s+information\b)"), "a supplement"),
    (re.compile(r"(?i)^\W*(?:correction\b|erratum\b|corrigendum\b|retraction\b"
                r"|expression\s+of\s+concern\b)"), "a correction or a retraction"),
    (re.compile(r"(?i)^\W*(?:in\s+reply\b|reply\b|response\s+to\b"
                rf"|author{_APOSTROPHE}?s{_APOSTROPHE}?\s+reply\b|comment\s+on\b)"),
     "a reply or a comment"),
)  # fmt: skip


@dataclass(frozen=True)
class Shown:
    """How a PDF showed it is the work, or why it did not."""

    by: str | None
    why: str = ""
    #: Refused, though it showed the work's DOI or title: a document about the work, or one
    #: that names others too. The inbox says so of the work, where it says nothing of a PDF
    #: that showed no cited work.
    near: bool = False


def key_of(text: str) -> str:
    """Letters and digits only, accents taken off, in lower case."""
    folded = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in folded.lower() if ch.isascii() and ch.isalnum())


def title_key(title: str | None) -> str | None:
    """A BibTeX title as letters and digits, its commands and braces taken off; None where it
    is too short to be evidence."""
    if not title:
        return None
    key = key_of(_LATEX.sub("", title).replace("{", "").replace("}", ""))
    return key if len(key) >= SHORTEST_TITLE else None


def begins_as_pdf(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(len(PDF_HEADER)) == PDF_HEADER


def first_pages(path: Path, pages: int = PAGES) -> str | None:
    """The text of a PDF's first pages, each ended by a form feed, or None where nothing on
    this computer can read it.

    `pdftotext` first, with its encoding stated (`literature/sources._pdftotext` says why),
    then pypdf; neither is a dependency. Laid out as the page is: in reading order pdftotext
    runs the lines of a block into one, the journal's name, the title and the authors, and a
    title is known by the lines it makes up (`title_at`)."""
    return _pages_text(path, 1, pages)


def later_pages(path: Path) -> str | None:
    """The text of a PDF's pages after the first `PAGES`, read as `first_pages` reads them;
    None where there are none or nothing reads them."""
    return _pages_text(path, PAGES + 1, None)


def later_of(path: Path) -> Callable[[], str | None]:
    """`later_pages(path)`, read the first time it is asked for and not again."""
    return functools.cache(lambda: later_pages(path))


def _pages_text(path: Path, first: int, last: int | None) -> str | None:
    """The text of pages `first` to `last` (to the end where None), each ended by a form feed:
    `pdftotext` first, then pypdf."""
    from manuscript_guard import pdf_program

    program = pdf_program.program()
    if program:
        upto = ["-l", str(last)] if last is not None else []
        try:
            finished = subprocess.run(
                [program, "-layout", "-f", str(first), *upto, "-enc", "UTF-8",
                 str(path), "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=60, check=False,
            )  # fmt: skip
            if finished.returncode == 0 and (finished.stdout or "").strip():
                return finished.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        import pypdf
    except ImportError:
        return None
    try:
        reader = pypdf.PdfReader(str(path))
        pages = reader.pages[first - 1:last]
        text = "".join((page.extract_text() or "") + "\f" for page in pages)
        # A PDF of no pages has no first pages, "", and no later ones, None (round 1 of #1067).
        return text if text or first == 1 else None
    except Exception:  # noqa: BLE001 - pypdf raises a wide variety; the file is then unread
        return None


def page_count(path: Path) -> int | None:
    """How many pages a PDF has, or None where it cannot be told."""
    try:
        import pypdf
    except ImportError:
        return None
    try:
        return len(pypdf.PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001
        return None


def preview(path: Path, expected: int | None) -> str | None:
    """Why a PDF is a preview of a work of `expected` pages, or None: fewer than half of them.
    A first-page preview shows the DOI and the title, and passes every other test."""
    if not expected:
        return None
    counted = page_count(path)
    if counted is None or counted * 2 >= expected:
        return None
    return (f"has {counted} page{'' if counted == 1 else 's'} where references.bib gives the "
            f"work {expected}: a preview, most likely")  # fmt: skip


def _whole(doi: str) -> str:
    """A DOI as read, less a closing stop and a closing bracket it does not open."""
    doi = doi.replace("\\(", "(").replace("\\)", ")").rstrip(".,;:")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1].rstrip(".,;:")
    return doi.lower()


def _literal(raw: bytes, start: int) -> bytes | None:
    """A PDF literal string from just after its opening bracket: to the bracket that balances
    it, a bracket escaped with a backslash being a character of the string; None where it is
    not closed within a DOI's length."""
    depth, out, at = 1, bytearray(), start
    while at < len(raw) and at - start < 512:
        byte = raw[at]
        if byte == 0x5C and at + 1 < len(raw):  # a backslash escapes the next byte
            out.append(raw[at + 1])
            at += 2
            continue
        if byte == 0x28:
            depth += 1
        elif byte == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out)
        out.append(byte)
        at += 1
    return None


def metadata_dois(raw: bytes) -> set[str]:
    """The DOIs a PDF's metadata names, in lower case and without a closing stop."""
    found = {_whole(one.group(1).decode("latin-1")) for one in _XMP_DOI.finditer(raw)}
    for one in _INFO_DOI.finditer(raw):
        value = _literal(raw, one.end())
        doi = _A_DOI.match(value.decode("latin-1").strip()) if value is not None else None
        if doi:
            found.add(_whole(doi.group(1)))
    return found


def doi_in(text: str, doi: str) -> bool:
    """Whether a DOI is in a page's text, line breaks inside it allowed, and not as the start
    of a longer one: 10.1/abc.1 is not in 10.1/abc.12, nor in 10.1/abc.1.s001, PLoS's name
    for a supplement (round 1 of #565). Where it ends at a line break or a space, what follows
    is another line's: a page listing two DOIs, one under the other, gives both."""
    kept = [(at, ch) for at, ch in enumerate(text.lower()) if not ch.isspace()]
    flat = "".join(ch for _, ch in kept)
    for found in re.finditer(re.escape(doi.lower()), flat):
        end = found.end()
        if end == len(flat) or kept[end][0] != kept[end - 1][0] + 1:
            return True
        after = flat[end]
        if after.isalnum():
            continue
        joined = end + 1 < len(flat) and kept[end + 1][0] == kept[end][0] + 1
        if after in "./_-;:()" and joined and flat[end + 1].isalnum():
            continue
        return True
    return False


def _lines(page: str) -> list[str]:
    return [line for line in page.splitlines() if key_of(line)][:TITLE_LINES]


def _is_title(joined: str, wanted: str) -> bool:
    """Whether letters and digits are the title's, with at most a footnote's two digits after."""
    rest = joined[len(wanted):]
    return joined.startswith(wanted) and (not rest or (rest.isdigit() and len(rest) <= 2))


#: How many pages' lines and pieces are kept: one PDF's, while each work's title is asked
#: about it (`fetching`, `inbox`), and the next one's.
_KEPT_PAGES = 64


@functools.lru_cache(maxsize=_KEPT_PAGES)
def _keyed(page: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A page's first lines (`_lines`) and their letters and digits, read once for every title
    asked about the page."""
    lines = tuple(_lines(page))
    return lines, tuple(key_of(line) for line in lines)


@functools.lru_cache(maxsize=_KEPT_PAGES)
def _pieces_of(lines: tuple[str, ...]) -> tuple[tuple[tuple[int, int, str], ...], ...]:
    """Each line's pieces (`_PIECE`) as (start, end, letters and digits), read once for every
    title asked about the page."""
    return tuple(tuple((found.start(), found.end(), key_of(found.group()))
                       for found in _PIECE.finditer(line) if key_of(found.group()))
                 for line in lines)  # fmt: skip


def title_at(pages: list[str], wanted: str) -> tuple[int, int] | None:
    """Where the title makes up whole lines near the top of a page, or whole pieces of them,
    as (page, line): the letters and digits of the lines, or of a piece and the pieces under
    it (`_in_pieces`), are the title's, with at most a footnote's two digits after."""
    for number, page in enumerate(pages):
        lines, keys = _keyed(page)
        for first in range(len(keys)):
            joined = ""
            for last in range(first, min(first + TITLE_SPAN, len(keys))):
                joined += keys[last]
                if _is_title(joined, wanted):
                    return number, first
                if len(joined) >= len(wanted):
                    break
        found = _in_pieces(list(lines), wanted)
        if found is not None:
            return number, found
    return None


def _in_pieces(lines: list[str], wanted: str) -> int | None:
    """The line where the title begins as a piece of a laid-out line (`_PIECE`) that goes on in
    a piece under it on each next line, its columns overlapping those of the piece above; None
    where it does not. A line of two columns holds a piece of each, and where two pieces are
    under one, each is tried: a margin's stamp beside a short line of the title is under the
    longer line above it too (athlete-leakage-study A6)."""
    rows = _pieces_of(tuple(lines))
    for first, row in enumerate(rows):
        stop = min(first + TITLE_SPAN, len(rows))
        for start, end, key in row:
            if _goes_on(rows, (first, stop), (start, end), key, wanted):
                return first
    return None


def _goes_on(
    rows: Sequence[Sequence[tuple[int, int, str]]],
    at: tuple[int, int],
    columns: tuple[int, int],
    joined: str,
    wanted: str,
) -> bool:
    """Whether `joined`, which ends in the piece at `columns` of row `at[0]`, is the title, or
    begins it and goes on to it in the pieces under it, down to the row before `at[1]`."""
    if _is_title(joined, wanted):
        return True
    row, stop = at
    if len(joined) >= len(wanted) or not wanted.startswith(joined) or row + 1 >= stop:
        return False
    start, end = columns
    return any(_goes_on(rows, (row + 1, stop), (left, right), joined + key, wanted)
               for left, right, key in rows[row + 1] if left < end and start < right)  # fmt: skip


def _kind(pages: list[str], at: tuple[int, int] | None, title: str,
          after: int = 0) -> str | None:  # fmt: skip
    """What a document is about the work, by its head: the lines above its title, the title's
    own lines and the `UNDER_TITLE` lines under them (a supplement's "Supporting Information"
    under its title, round 1 of #1067), from line `after` on (under the end of the article
    before it, A6); or its top lines where no title was found; None for the work itself. A
    kind its own title names, a cited reply titled "In reply: ...", is the work's."""
    page, line = at if at is not None else (0, HEAD_LINES)
    if page >= len(pages):
        return None
    lines = [one for one in pages[page].splitlines() if key_of(one)]  # past TITLE_LINES too
    wanted = title_key(title) or key_of(title)
    end = line + 1 if at is None else _past_title(lines, line, wanted) + UNDER_TITLE
    head = lines[after:end]
    own = " ".join(title.lower().split())
    for pattern, called in _KINDS:
        for one in head:
            found = pattern.match(one)
            if found and " ".join(found.group().strip(" \t:.-").lower().split()) not in own:
                return called
    return None


def _past_title(lines: list[str], line: int, wanted: str) -> int:
    """The line under the title that begins on `line`: the first after it, within
    `TITLE_SPAN`, none of whose pieces (`_PIECE`) is a part of the title."""
    end = line + 1
    while end < min(len(lines), line + TITLE_SPAN) and any(
            key and key in wanted
            for key in (key_of(found.group()) for found in _PIECE.finditer(lines[end]))):
        end += 1
    return end


def _under_others(page: str, dois: list[str]) -> int:
    """The line under the last that prints one of `dois` on the page, where the work begins
    under the end of the article before it (A6): that article's "Supplementary Materials" is
    not the work's head (round 1 of #1067)."""
    lines = [line for line in page.splitlines() if key_of(line)]
    printed = [at for at, line in enumerate(lines) if set(dois) & _on_the_page(line)]
    return printed[-1] + 1 if printed else 0


def _further_on(pages: list[str], later: Callable[[], str | None] | None, doi: str) -> bool:
    """Whether the work's DOI is printed after the first page: on the second, or on a page
    after them, read only now (A6)."""
    return _printed("\n".join(pages[1:]), doi) or (later is not None and _printed(later(), doi))


def _on_the_page(page: str) -> set[str]:
    return {_whole(found) for found in _PAGE_DOI.findall(page)}


def shows(path: Path, doi: str | None, title: str | None, text: str | None = None) -> Shown:
    """Whether the PDF at `path` shows it is the work of `doi` and `title`. `text` is its
    first pages' text where the caller read it already."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return Shown(None, f"it could not be read ({exc.strerror or exc})")
    if not raw.startswith(PDF_HEADER):
        return Shown(None, "it is not a PDF (it does not begin with %PDF-)")
    if text is None:
        text = first_pages(path)
    return judged(raw, text, doi, title, later=later_of(path))


def _own(printed: str, doi: str | None) -> bool:
    """Whether a DOI read on a page is the work's: the same (not its start, as a reference cut
    at a line break gives: round 3), or it with a word `-layout` set against it (round 2 of #565:
    `10.1177/25152459221106366deffner` was taken for another). `<doi>.s001`, a supplement's,
    is not."""
    if not doi:
        return False
    if printed == doi:
        return True
    return printed.startswith(doi) and printed[len(doi)].isalpha()


def _above(page: str, dois: list[str], at: tuple[int, int] | None) -> bool:
    """Whether each of `dois` is printed on the first page only above the line where the
    work's title begins there."""
    if at is None or at[0] != 0:
        return False
    lines = [line for line in page.splitlines() if key_of(line)]
    found = [_on_the_page(line) for line in lines]
    return all(
        any(one in printed for printed in found[:at[1]])
        and not any(one in printed for printed in found[at[1]:])
        for one in dois
    )


def _printed(text: str | None, doi: str) -> bool:
    return bool(text) and (doi_in(text, doi) or any(_own(one, doi) for one in _on_the_page(text)))


def judged(raw: bytes, text: str | None, doi: str | None, title: str | None,
           later: Callable[[], str | None] | None = None) -> Shown:  # fmt: skip
    """`shows`, on bytes and text already read. `later` gives the text of the pages after
    them, asked for only where the first page prints another DOI above the work's title.

    Another DOI refuses only a PDF that the work's own DOI is not in: one that has it names
    others beside it, a dataset, a comment, a page shared with other articles (round 2 of
    #565: refused, 27 of 52 real PDFs were). The metadata is the PDF's word for which work it
    is, so a PDF whose metadata names another DOI and not the work's is refused even where
    the work's DOI is in its text: that is another paper citing it."""
    meta = metadata_dois(raw)
    doi = doi.lower() if doi else None
    if text is None and not meta:
        return Shown(None, "nothing on this computer reads a PDF's text (install poppler's "
                           "pdftotext, or pypdf), and its metadata names no DOI")  # fmt: skip
    pages = (text or "").split("\f")[:PAGES]
    printed = _on_the_page("\n".join(pages))
    in_text = bool(doi) and (doi_in("\n".join(pages), doi)
                             or any(_own(one, doi) for one in printed))  # fmt: skip
    wanted = title_key(title)
    at = title_at(pages, wanted) if wanted else None
    near = in_text or at is not None or bool(doi and doi in meta)
    others = sorted(meta - {doi})
    if others and not (doi and doi in meta):
        return Shown(None, f"its metadata names another DOI ({', '.join(others)}), so it is "
                           "taken for another work", near)  # fmt: skip
    by_doi = bool(doi) and (doi in meta or in_text)
    begins = 0  # the line the work's head is read from
    first = pages[0] if pages else ""  # the work's DOI on page 2 may be a reference's
    on_first = _on_the_page(first)
    if not (doi and (doi in meta or doi_in(first, doi) or any(_own(o, doi) for o in on_first))):
        page_one = sorted(one for one in on_first
                          if not (_own(one, doi) or (doi and doi.startswith(one))))  # fmt: skip
        # The end of the article before it in the issue, above the work's own title, which
        # prints the work's DOI further on (athlete-leakage-study A6).
        after_another = page_one and doi and _above(first, page_one, at) and _further_on(
            pages, later, doi)
        if page_one and not after_another:
            return Shown(None, f"its first page gives another DOI ({', '.join(page_one)}) and "
                               "not the work's, so it is another work, or one about several",
                         near)  # fmt: skip
        if after_another:
            begins = _under_others(first, page_one)
    if by_doi or at is not None:
        kind = _kind(pages, at, title or "", begins)
        if kind:
            return Shown(None, f"its head says it is {kind}, not the work itself", near)
        return Shown("doi" if by_doi else "title")
    if doi and wanted:
        return Shown(None, "its first pages give neither the work's DOI nor its title as a "
                           "title")  # fmt: skip
    if doi:
        return Shown(None, "its first pages do not give the work's DOI, and its title is "
                           "too short to know it by")  # fmt: skip
    if wanted:
        return Shown(None, "its first pages do not give the work's title as a title")
    return Shown(None, "the work has no DOI, and its title is too short to know it by")


__all__ = [
    "PAGES",
    "SHORTEST_TITLE",
    "Shown",
    "begins_as_pdf",
    "doi_in",
    "first_pages",
    "judged",
    "key_of",
    "later_of",
    "later_pages",
    "metadata_dois",
    "page_count",
    "preview",
    "shows",
    "title_at",
    "title_key",
]
