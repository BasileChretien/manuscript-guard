"""The answer key of one paper, from its publisher's XML (JATS), for `tools/reading.py`.

PubMed Central keeps an article's XML beside its PDF. Its reference list, its section titles,
the labels of its tables and figures and its citations are tagged there, so what a reader of
the PDF should find is known with no judge and no model (docs/corpus.md, "What is read of a
PDF"). The XML is somebody else's file: it is parsed with no entity declared, expanded or
fetched, and a file that declares one, or holds an internal subset, is refused.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from xml.etree import ElementTree as ET
from xml.parsers import expat

#: An article's XML is at most this long; PubMed Central's are mostly under half a megabyte.
MAX_XML = 40 * 1024 * 1024
#: The elements inside an article that are another text's: a decision letter, a response.
_APART = frozenset({"sub-article", "response"})
#: What a title is marked with that a page prints otherwise: a formula's source.
_FORMULA = frozenset({"tex-math", "mml:math", "inline-formula", "disp-formula", "alternatives"})
_CITATIONS = ("element-citation", "mixed-citation", "citation", "nlm-citation")
_TITLED = ("sec", "ack", "ref-list", "app", "glossary", "notes", "fn-group")
_DASHES = "\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{FIGURE DASH}\N{EN DASH}\N{EM DASH}\N{MINUS SIGN}"
_DOI = re.compile(r"10\.\d{4,9}/\S+")
#: What a DOI typed into an entry's own words runs on into: ".PMID:2593", ";PMCID:PMC4".
_DOI_TAIL = re.compile(r"[.;,]?(?:pmid|pmcid|epub)\b.*$", re.IGNORECASE)
#: A section's number in front of its title, which MDPI keeps in the XML's title.
SECTION_NUMBER = re.compile(r"\s*(?:\d{1,2}(?:\.\d{1,2})*\.?|[IVX]{1,5}\.|[A-Z]\.)\s+")
_NUMBER = re.compile(r"\d{1,4}")
_LABEL = re.compile(r"\s*(?P<kind>table|figure|fig)\b\.?\s*(?P<number>\d{1,3})(?P<rest>.*)",
                    re.IGNORECASE | re.DOTALL)  # fmt: skip
#: What stands between two citations that are the ends of a range, "3-6".
_RANGE = re.compile(rf"\s*[-{_DASHES}]\s*")
#: A citation's text where it is numbers, "3", "[3, 5]" or "3-5"; a letter's is a name's.
_NUMBERS = re.compile(rf"[\s\[\](),;\d{_DASHES}-]+")
_NAME = re.compile(r"[^\W\d_]{2}")
#: A year alone, the linked part of "Smith et al., 2005".
_YEAR = re.compile(r"\(?(?:19|20)\d\d[a-z]?\)?")


class UnreadableKey(ValueError):
    """The XML is not read as a key. The message says why."""


@dataclass(frozen=True)
class Reference:
    """One entry of the list as the XML gives it. `place` counts from 1 down the list;
    `number` is its label's number, or None where its label is none."""

    place: int
    number: int | None = None
    kind: str = ""
    surname: str = ""
    title: str = ""
    source: str = ""
    year: str = ""
    volume: str = ""
    first_page: str = ""
    doi: str = ""
    pmid: str = ""
    #: The entry as the XML words it, where it words one: a `mixed-citation` keeps the stops
    #: between its parts, and a Springer one often tags no part at all.
    said: str = ""
    #: Whether its title holds a formula, which a page prints in its own way.
    formula: bool = False
    #: How many works the entry cites: "(a) ... (b) ..." is two.
    works: int = 1


@dataclass(frozen=True)
class Heading:
    """A section's title; `depth` is 1 for a section of the article itself."""

    title: str
    depth: int


@dataclass(frozen=True)
class Key:
    """What the XML says the paper holds."""

    journal: str = ""
    publisher: str = ""
    kind: str = ""
    language: str = ""
    year: str = ""
    references: tuple[Reference, ...] = ()
    headings: tuple[Heading, ...] = ()
    #: Each numbered table and figure, ("table", 1).
    displays: tuple[tuple[str, int], ...] = ()
    #: The places of the entries the text cites, and how its citations are set: "bracketed",
    #: "raised", "in parentheses", "by name" or "".
    cited: frozenset[int] = frozenset()
    cites: str = ""


def parse(data: bytes) -> ET.Element:
    """`data` as a tree, its names with their prefixes as typed. Nothing it names is fetched;
    an entity declared, or one named that XML itself does not define, is refused, and so is
    an internal subset, which alone can declare one."""
    if len(data) > MAX_XML:
        raise UnreadableKey(f"its XML is over {MAX_XML // 1024 // 1024} MB")
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.buffer_text = True

    def refuse(*_said: object) -> int:
        raise UnreadableKey("its XML declares or names an entity")

    def doctype(_name: str, _system: str | None, _public: str | None, internal: int) -> None:
        if internal:
            raise UnreadableKey("its XML's document type holds an internal subset")

    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.SkippedEntityHandler = refuse
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(data, True)
        return builder.close()
    except expat.ExpatError as exc:
        raise UnreadableKey(f"its XML is malformed: {exc}") from None
    except (ValueError, LookupError) as exc:
        if isinstance(exc, UnreadableKey):
            raise
        raise UnreadableKey(f"its XML's encoding is not read: {exc}") from None


def text_of(element: ET.Element | None) -> str:
    """The words of an element, its spaces made one; a formula's source left out."""
    if element is None:
        return ""
    return " ".join("".join(_words(element)).split())


def _words(element: ET.Element) -> Iterator[str]:
    if element.tag in _FORMULA:
        return
    yield element.text or ""
    for child in element:
        yield from _words(child)
        yield child.tail or ""


def _own(element: ET.Element) -> Iterator[ET.Element]:
    """An article's elements in their order, a sub-article's and a response's left out."""
    for child in element:
        if child.tag not in _APART:
            yield child
            yield from _own(child)


def _first(element: ET.Element, *tags: str) -> ET.Element | None:
    """The first element of the first of `tags` that stands in `element` with words in it."""
    for tag in tags:
        for found in element.iter(tag):
            if text_of(found):
                return found
    return None


def key_of(data: bytes) -> Key:
    """The key of an article's XML. Raises `UnreadableKey` where it is none."""
    root = parse(data)
    article = root if root.tag == "article" else root.find(".//article")
    if article is None:
        raise UnreadableKey("its XML holds no article")
    own = list(_own(article))
    refs = [one for one in own if one.tag == "ref"]
    references = tuple(_reference(one, at) for at, one in enumerate(refs, 1))
    cited, cites = _citations(article, _places(refs))
    years = [text_of(one.find("year")) for one in own if one.tag == "pub-date"]
    return Key(
        journal=text_of(_named(own, "journal-title")),
        publisher=text_of(_named(own, "publisher-name")),
        kind=article.get("article-type", ""), language=article.get("xml:lang", ""),
        year=min((year for year in years if year), default=""), references=references,
        headings=tuple(_headings(article)), displays=_displays(own),
        cited=frozenset(cited), cites=cites,
    )  # fmt: skip


def _named(own: list[ET.Element], tag: str) -> ET.Element | None:
    return next((one for one in own if one.tag == tag), None)


def _places(refs: list[ET.Element]) -> dict[str, int]:
    """The place of the entry each id names: its own, or that of a citation in it, which
    Wiley's cross-references name."""
    found: dict[str, int] = {}
    for at, ref in enumerate(refs, 1):
        for one in ref.iter():
            if one.get("id"):
                found.setdefault(one.get("id", ""), at)
    return found


def _reference(ref: ET.Element, place: int) -> Reference:
    works = [one for one in ref if one.tag in _CITATIONS]
    for both in ref.findall("citation-alternatives"):
        works += both.findall("element-citation") or both.findall("mixed-citation")
    numbered = _NUMBER.search(text_of(ref.find("label")))
    number = int(numbered.group(0)) if numbered else None
    if not works:
        return Reference(place, number, "note", works=0)
    work = works[0]
    title = _first(work, "article-title", "chapter-title", "part-title", "data-title")
    doi, pmid = _identifiers(work)
    return Reference(
        place, number, kind=work.get("publication-type", ""),
        surname=text_of(_first(work, "surname", "collab", "string-name")),
        title=text_of(title), source=text_of(_first(work, "source")),
        year=_year(work), volume=text_of(_first(work, "volume")),
        first_page=text_of(_first(work, "fpage", "elocation-id")) or _page_range(work),
        doi=doi, pmid=pmid, works=len(works),
        said=text_of(work) if work.tag == "mixed-citation" else "",
        formula=title is not None and any(one.tag in _FORMULA for one in title.iter()),
    )  # fmt: skip


def _year(work: ET.Element) -> str:
    found = re.search(r"\d{4}", text_of(_first(work, "year")))
    return found.group(0) if found else ""


def _page_range(work: ET.Element) -> str:
    """The first page where the XML gives its pages as one, "550-8"."""
    return re.split(rf"\s*[-{_DASHES}]", text_of(_first(work, "page-range")))[0]


def _identifiers(work: ET.Element) -> tuple[str, str]:
    doi = pmid = ""
    for one in work.iter("pub-id"):
        kind, said = (one.get("pub-id-type") or "").lower(), text_of(one)
        if kind == "doi" and not doi:
            doi = _doi(said)
        elif kind == "pmid" and not pmid and said.isdigit():
            pmid = said
    for one in work.iter("ext-link"):
        doi = doi or _doi(one.get("xlink:href") or "") or _doi(text_of(one))
    return doi, pmid


def _doi(said: str) -> str:
    found = _DOI.search(said)
    return _DOI_TAIL.sub("", found.group(0)).rstrip(".,;").lower() if found else ""


def _headings(article: ET.Element) -> Iterator[Heading]:
    """The titles of the article's sections: the Abstract's, the body's and the back's."""
    for abstract in (one for one in _own(article) if one.tag == "abstract"):
        if abstract.get("abstract-type"):
            continue  # a graphical abstract, highlights, a plain-language summary
        yield Heading(text_of(abstract.find("title")) or "Abstract", 1)
        for sec in abstract.iter("sec"):
            if text_of(sec.find("title")):
                yield Heading(text_of(sec.find("title")), 2)
        break
    for part in ("body", "back"):
        under = article.find(part)
        if under is not None:
            yield from _sections(under, 1)


def _sections(element: ET.Element, depth: int) -> Iterator[Heading]:
    for child in element:
        if child.tag in _APART or child.tag in ("fig", "table-wrap", "boxed-text"):
            continue
        title = SECTION_NUMBER.sub("", text_of(child.find("title")), count=1)
        if child.tag in _TITLED and title:
            yield Heading(title, depth)
            yield from _sections(child, depth + 1)
        else:
            yield from _sections(child, depth)


def _displays(own: list[ET.Element]) -> tuple[tuple[str, int], ...]:
    """Each table and figure with a number of its own in the article, "Table 2", "Fig. 3";
    "Table S1" and "Figure A2" are the supplement's and an appendix's, and are not."""
    found: dict[tuple[str, int], None] = {}
    for one in own:
        if one.tag not in ("table-wrap", "fig"):
            continue
        said = _LABEL.match(text_of(one.find("label")))
        if said and not re.match(r"\w", said["rest"]):
            kind = "table" if said["kind"].lower() == "table" else "figure"
            found.setdefault((kind, int(said["number"])))
    return tuple(found)


def _citations(article: ET.Element, places: dict[str, int]) -> tuple[set[int], str]:
    """The places of the entries the text cites, a range's inner ones with them, and how its
    citations are set. A cross-reference is a citation where what it names is an entry,
    whatever its type says: Wiley's says "ref". A table's and a legend's count, which MDPI
    keeps after the body; a reference list's own are none."""
    cited: set[int] = set()
    ways: dict[str, int] = {}
    last: int | None = None
    for element, raised, before in _walk(article, False):
        if element.tag != "xref":
            continue
        named = [places[one] for one in (element.get("rid") or "").split() if one in places]
        if not named:
            last = None
            continue
        if last is not None and _RANGE.fullmatch(before) and named[0] > last:
            cited.update(range(last, named[0]))
        cited.update(named)
        last = named[-1]
        way = _way(text_of(element), raised or element.find(".//sup") is not None, before)
        if way:
            ways[way] = ways.get(way, 0) + 1
    return cited, max(ways, key=lambda one: ways[one]) if ways else ""


def _walk(element: ET.Element, raised: bool) -> Iterator[tuple[ET.Element, bool, str]]:
    """Each element under `element`, whether it is raised, and the text just before it."""
    said = element.text or ""
    for child in element:
        if child.tag not in _APART and child.tag != "ref-list":
            yield child, raised, said
            if child.tag != "xref":
                yield from _walk(child, raised or child.tag == "sup")
        said = child.tail or ""


def _way(said: str, raised: bool, before: str) -> str:
    """How one citation is set, "" where its own text and what stands before it do not say."""
    if _YEAR.fullmatch(said):
        return "by name"
    if not _NUMBERS.fullmatch(said):
        return "by name" if _NAME.search(said) else ""
    if raised:
        return "raised"
    opened = said.lstrip()[:1] + before.rstrip()[-1:]
    return "bracketed" if "[" in opened else "in parentheses" if "(" in opened else ""


# --- what is compared -------------------------------------------------------------------

#: Letters a page sets otherwise than their decomposition gives, folded alike.
_LIKE = str.maketrans({
    "\N{LATIN SMALL LETTER O WITH STROKE}": "o", "\N{LATIN SMALL LETTER AE}": "ae",
    "\N{LATIN SMALL LIGATURE OE}": "oe", "\N{LATIN SMALL LETTER L WITH STROKE}": "l",
    "\N{LATIN SMALL LETTER DOTLESS I}": "i", "\N{LATIN SMALL LETTER D WITH STROKE}": "d",
})  # fmt: skip


def folded(said: str) -> str:
    """`said` in lower case, its accents taken off and its ligatures opened."""
    return unicodedata.normalize("NFKD", said).casefold().translate(_LIKE)


#: What is no letter and no digit, as `str.isalnum` tells them: an accent left alone is none.
_NOT_ALNUM = re.compile(r"[\W_]+")


def squeezed(said: str) -> str:
    """`said` as its letters and digits alone, folded: a title wrapped over two lines, its
    word broken at a hyphen, and the same title on one line are one."""
    return _NOT_ALNUM.sub("", folded(said))


def tokens(said: str) -> list[str]:
    """The runs of letters and digits of `said`, folded."""
    return re.findall(r"[^\W_]+", folded(said))
