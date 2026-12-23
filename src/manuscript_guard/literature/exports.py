"""The files a database exports, read into rows: RIS, PubMed's format, and CSV.

A search a person ran is filed with what the database gave them (`literature/searches.py`). Here
each record becomes a row of nine columns, bibliographic facts alone, which are kept when the
export itself, with its abstracts, is not (DESIGN.md, "A review's flow diagram is counted from
its records").

**A column holds what the file says, or nothing.** Every database writes its own dialect of
RIS: Scopus gives the PMID in `C2`, Embase in `C5`, Cochrane in the words `PUBMED 21000001`, and
Ovid gives a source's own number in `ID`, where EndNote writes its count of a library and a
publisher's site a citation key. So a PMID or a number is taken only where the file says what it
is, or where its form does, and an empty cell is no error: two records are later called the same
by what their rows hold, and a wrong number would join works that are not.

**A record is never dropped in silence.** The count of the records read is held to the count the
source showed. So a RIS file whose last record has no end is refused as one cut short, a line of
a CSV with more cells than headings too, and what is in none of the formats is refused by name.
PubMed's format marks no end of a record, so a file of it cut inside its last one is not told.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import NamedTuple

from manuscript_guard.gates.identifiers import doi_of

RIS, PUBMED, CSV = "ris", "pubmed", "csv"


class Row(NamedTuple):
    """One record. `number` is the source's own for it, and `authors` has a semicolon between
    two. A column the file says nothing of is empty."""

    number: str
    doi: str
    pmid: str
    title: str
    authors: str
    year: str
    journal: str
    volume: str
    first_page: str


COLUMNS = Row._fields


class UnreadableExport(Exception):
    """Why a file is not read as an export, for the person who saved it."""


@dataclass(frozen=True)
class Export:
    format: str
    rows: tuple[Row, ...]


#: A tag of a RIS file at the start of its line: two spaces, a hyphen. One export puts a space
#: before a tag, and one two spaces after the hyphen.
_RIS_TAG = re.compile(r" ?([A-Z][A-Z0-9])  -(?:\s+(.*))?$")
#: A tag of PubMed's format, four wide; a line under it that opens with spaces goes on with it.
_PUBMED_TAG = re.compile(r"([A-Z]{2,4}) *- ?(.*)$")
_FIRST_OF_RIS = re.compile(r"(?m)^ ?TY  -")
_FIRST_OF_PUBMED = re.compile(r"(?m)^PMID- *\d")

_YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
_PMID = re.compile(r"[1-9]\d{0,7}")
#: Where a text says that a number is a PMID, or links to PubMed's page of it.
_SAID_PMID = re.compile(
    r"(?:\bPMID:?\s*|\bPUBMED\s+|\bMEDLINE:|pubmed\.ncbi\.nlm\.nih\.gov/|"
    r"ncbi\.nlm\.nih\.gov/pubmed/|\bpmid[:=])([1-9]\d{0,7})(?!\d)",
    re.IGNORECASE,
)
#: The tags that identify the record itself: a note or an abstract names other works too.
_OWN = ("AN", "ID", "C3", "UR", "L2", "LK")
_PAGES = re.compile(r"([\w.]+)\s*[-\N{EN DASH}]+\s*([\w.]+)")
#: An article's own number that ends in its year, "e00456-21", and is no range.
_NUMBER_AND_YEAR = re.compile(r"[Ee]\d{5}-\d\d")
_EID = re.compile(r"[?&]eid=(2-s2\.0-\d+)")
_EMBASE_NUMBER = re.compile(r"L\d+")
_EBSCO_NUMBER = re.compile(r"Accession Number: ([^;\s]+)")
#: PsycInfo's, which Ovid gives in `ID`: "2021-94000-001".
_PSYCINFO_NUMBER = re.compile(r"\d{4}-\d{5}-\d{3}")
_CONTROL = {code: None for code in (*range(9), *range(14, 32), *range(127, 160))}

#: The headings a CSV's columns are known by, lower case, the first there is being taken: the
#: nine columns' own names, then PubMed's, Scopus's, Web of Science's and the registers'. The
#: heading `number` is an issue's anywhere but among the nine (`_places`).
_HEADINGS = {
    "number": ("number", "eid", "ut (unique wos id)", "nct number", "trialid", "accession number"),
    "doi": ("doi",),
    "pmid": ("pmid", "pubmed id"),
    "title": ("title", "article title", "document title", "study title", "public title"),
    "authors": ("authors", "author", "author(s)"),
    "year": ("year", "publication year", "year of publication", "publication date"),
    "journal": ("journal", "source title", "journal/book", "publication title"),
    "volume": ("volume",),
    "first_page": ("first_page", "first page", "page start", "start page", "pages"),
}
_SEPARATORS = (",", ";", "\t")
#: A cell may hold every reference of a work, or the authors of one with fifteen thousand: more
#: than the 131,072 characters `csv` allows.
_LARGEST_CELL = 1 << 27

_READ = ("the formats read are RIS, PubMed's (`PubMed` under Save) and CSV with a heading "
         "`title`, saved as UTF-8")  # fmt: skip


@contextmanager
def long_cells() -> Iterator[None]:
    """`csv` reading cells of any length an export has, while this is open."""
    limit = csv.field_size_limit(_LARGEST_CELL)
    try:
        yield
    finally:
        csv.field_size_limit(limit)


def read_export(data: bytes, name: str) -> Export:
    """The records of an export, in its order, its format told by what it holds. `name` is the
    file's, for the sentence that refuses it."""
    text = _text(data, name)
    if not text.strip():
        raise UnreadableExport(f"{name} holds nothing")
    ris, pubmed = _FIRST_OF_RIS.search(text), _FIRST_OF_PUBMED.search(text)
    if pubmed and not (ris and ris.start() < pubmed.start()):
        return Export(PUBMED, tuple(map(_from_pubmed, _pubmed_records(text))))
    if ris:
        return Export(RIS, tuple(map(_from_ris, _ris_records(text, name))))
    with long_cells():
        return Export(CSV, tuple(_from_csv(text, name)))


def _text(data: bytes, name: str) -> str:
    wide = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        text = data.decode("utf-16" if wide else "utf-8-sig")
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:  # a workbook, or text in another encoding
        raise UnreadableExport(f"{name} is not UTF-8 text: {_READ}")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ------------------------------------------------------------------------------ tagged records

Tagged = dict[str, list[str]]


def _ris_records(text: str, name: str) -> Iterator[Tagged]:
    """Each record from its `TY` to its `ER`, or to the next `TY`. What stands between two, a
    number, the provider's name, is no record's."""
    record: Tagged | None = None
    last = ""
    for line in text.split("\n"):
        found = _RIS_TAG.match(line)
        if found is None:
            if record is not None and line.strip():
                record[last][-1] += f" {line.strip()}"
            continue
        last = found[1]
        if last == "TY" and record is not None:
            yield record
        if last == "TY":
            record = {}
        if record is None:
            continue
        if last == "ER":
            yield record
            record = None
        else:
            record.setdefault(last, []).append(found[2] or "")
    if record is not None:
        raise UnreadableExport(
            f"{name} ends inside its last record, which has no `ER  -` line: it was cut short. "
            "Export it again")  # fmt: skip


def _pubmed_records(text: str) -> Iterator[Tagged]:
    record: Tagged | None = None
    last = ""
    for line in text.split("\n"):
        found = None if line.startswith("      ") else _PUBMED_TAG.match(line)
        if found is None:
            if record is not None and line.strip():
                record[last][-1] += f" {line.strip()}"
            continue
        last = found[1]
        if last == "PMID":
            if record is not None:
                yield record
            record = {}
        if record is not None:
            record.setdefault(last, []).append(found[2])
    if record is not None:
        yield record


def _from_pubmed(record: Tagged) -> Row:
    pmid = _clean(record["PMID"][0])
    dois = (value.removesuffix("[doi]") for tag in ("LID", "AID") for value in record.get(tag, ())
            if value.rstrip().endswith("[doi]"))  # fmt: skip
    return Row(
        number=pmid, doi=_doi(dois), pmid=pmid, title=_first(record, "TI", "BTI"),
        authors=_all(record, "AU") or _all(record, "CN"), year=_year(_first(record, "DP")),
        journal=_first(record, "JT", "TA"), volume=_first(record, "VI"),
        first_page=_page(_first(record, "PG")),
    )  # fmt: skip


def _from_ris(record: Tagged) -> Row:
    pmid = _pmid(record)
    # EBSCO gives the DOI in `L3`, and some give it as the record's link alone.
    dois = (value for tag in ("DO", "L3", "UR", "L2", "LK") for value in record.get(tag, ()))
    return Row(
        number=_number(record, pmid), doi=_doi(dois), pmid=pmid,
        title=_first(record, "TI", "T1"), authors=_all(record, "AU", "A1"),
        year=_year(_first(record, "PY", "Y1", "DA")),
        journal=_first(record, "JF", "T2", "JO", "JA", "J2", "JI"), volume=_first(record, "VL"),
        # The number of an article that has no pages, as PubMed gives one in the pages' place.
        first_page=_page(_first(record, "SP", "C7")),
    )  # fmt: skip


def _number(record: Tagged, pmid: str) -> str:
    """The source's own number for the record, in the place each source writes it."""
    given = _first(record, "AN")
    if given:
        return given
    embase = _first(record, "U2")
    if _EMBASE_NUMBER.fullmatch(embase):
        return embase
    scopus = next((found[1] for link in record.get("UR", ()) if (found := _EID.search(link))), "")
    ebsco = next((found[1] for note in record.get("N1", ())
                  if (found := _EBSCO_NUMBER.match(note.strip()))), "")  # fmt: skip
    if scopus or ebsco:
        return scopus or ebsco
    named = _first(record, "ID")
    # Anything else there is a reference manager's count or a citation key, unless it is the PMID.
    return named if named == pmid or _PSYCINFO_NUMBER.fullmatch(named) else ""


def _pmid(record: Tagged) -> str:
    for tag in _OWN:
        for value in record.get(tag, ()):
            if found := _SAID_PMID.search(value):
                return found[1]
    bases = " ".join(record.get("DB", ())).casefold()
    if "scopus" in bases:
        places = ("C2",)
    elif "embase" in bases and record.get("U2"):
        places = ("C5",)
    elif "medline" in bases and "embase" not in bases or "pubmed" in bases:
        # In `ID` it is Ovid's; under another's name for the base, a library's own count.
        places = ("AN", "ID") if "ovid" in bases else ("AN",)
    else:
        return ""
    return next((said for tag in places if _PMID.fullmatch(said := _first(record, tag))), "")


# --------------------------------------------------------------------------------------- CSV


def _from_csv(text: str, name: str) -> Iterator[Row]:
    lines = text.lstrip("\n")
    head = [lines.split("\n", 1)[0]]
    try:
        # The separator under which the most headings are known: a comma, or what a computer
        # writes in its place where a comma is a decimal sign.
        separator = max(_SEPARATORS, key=lambda one: len(_places(
            next(csv.reader(head, delimiter=one), []))))  # fmt: skip
        reader = csv.reader(io.StringIO(lines), delimiter=separator)
        named = next(reader, [])
        places = _places(named)
        if "title" not in places:
            raise UnreadableExport(f"{name} is no export this reads, or has no heading for a "
                                   f"title: {_READ}")  # fmt: skip
        for cells in reader:
            if not any(one.strip() for one in cells):
                continue
            if len(cells) > len(named):  # a cell too many may be the empty last one of a line
                raise UnreadableExport(
                    f"{name}: line {reader.line_num} has {len(cells)} cells, and the headings "
                    f"name {len(named)}: a text with `{separator}` in it stands in quotation "
                    "marks")  # fmt: skip
            yield _from_cells(cells, places)
    except csv.Error as exc:
        raise UnreadableExport(f"{name} cannot be read as CSV: {exc}") from None


def _places(named: list[str]) -> dict[str, int]:
    """Which cell holds each column, by the headings. A column named `number` alone is an
    issue's, or a line's: two works that share one are not one work."""
    given = [_clean(one).casefold() for one in named]
    ours = set(COLUMNS) <= set(given)
    return {column: given.index(known[0]) for column, headings in _HEADINGS.items()
            if (known := [one for one in headings
                          if one in given and (one != "number" or ours)])}  # fmt: skip


def _from_cells(cells: list[str], places: dict[str, int]) -> Row:
    said = {column: _clean(cells[at]) if at < len(cells) else ""
            for column, at in places.items()}  # fmt: skip
    pmid = said.get("pmid", "")
    pmid = pmid if _PMID.fullmatch(pmid) else ""
    return Row(**{
        **dict.fromkeys(COLUMNS, ""), **said, "pmid": pmid,
        "number": said.get("number", "") or pmid, "doi": _doi([said.get("doi", "")]),
        "year": _year(said.get("year", "")), "first_page": _page(said.get("first_page", "")),
    })  # fmt: skip


# ------------------------------------------------------------------------------ one value


def _clean(value: str) -> str:
    """A value on one line, with no control character in it."""
    return " ".join(value.translate(_CONTROL).split())


def _first(record: Tagged, *tags: str) -> str:
    """The first of the tags that says something."""
    return next((said for tag in tags for value in record.get(tag, ()) if (said := _clean(value))),
                "")  # fmt: skip


def _all(record: Tagged, *tags: str) -> str:
    return "; ".join(said for tag in tags for value in record.get(tag, ())
                     if (said := _clean(value)))  # fmt: skip


def _doi(given: Iterable[str]) -> str:
    """The first text that is a DOI and nothing else, or a link to one, in lower case."""
    return next((doi for value in given if (doi := doi_of({"doi": _clean(value)}))), "")


def _year(said: str) -> str:
    found = _YEAR.search(said)
    return found[1] if found else ""


def _page(said: str) -> str:
    """The first page of what is said, "123" of "123-30; discussion 131-2", or an article's
    number whole. A hyphen makes a range where what follows it is a later page, written short or
    not: "2021-0045" is none."""
    said = re.split(r"[;,]", said)[0].strip()
    found = _PAGES.fullmatch(said)
    if found is None or _NUMBER_AND_YEAR.fullmatch(said):
        return said
    first, last = re.search(r"\d+$", found[1]), re.search(r"\d+", found[2])
    if bool(first) != bool(last):  # "P-12" is one page
        return said
    if first and last and len(last[0]) <= len(first[0]):
        whole = first[0][:len(first[0]) - len(last[0])] + last[0]
        if whole < first[0]:  # as many digits in each
            return said
    return found[1]


__all__ = ["COLUMNS", "CSV", "PUBMED", "RIS", "Export", "Row", "UnreadableExport", "long_cells",
           "read_export"]  # fmt: skip
