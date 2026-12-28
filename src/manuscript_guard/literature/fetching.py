"""`sync-sources`, for a cited work Zotero holds no copy of: its open copy, else its PDF
through this computer's own access, else its abstract, and a list of what to ask the user for.

Basile, 2026-11-06, running the study paper through the toolkit with none of its 54 references
in Zotero: "The package should always fetch the open ones, and try to connect to the
paywalled ones through the user browser (who might be inside the university) in order to
download them if they are available. In the case that they are not download the abstract and
ask for the pdf to the user if he can give it to you". So, in this order, and only for a work
with no full text stored:

1. **An open copy.** OpenAlex is asked for the work by its DOI: `best_oa_location`, then each
   other open location, with its PDF link before its landing page; then PubMed Central, by the
   PMCID `references.bib` or OpenAlex gives (through Europe PMC's PDF service, which answers
   a plain client where PMC's own pages ask for a browser); then arXiv, by its identifier. A
   place OpenAlex gives as `http://`, as it gives Europe PMC's, is asked as `https://`, since
   nothing is fetched over plain http. A landing page is read for the one link a publisher's
   page gives a citation manager, `<meta name="citation_pdf_url">`, and that link is tried
   once. Nothing else on a page is followed, and nothing on it is run.
2. **The publisher's PDF through this computer's access.** `https://doi.org/<doi>` is asked
   from here, following the publisher's redirects over https, and its `citation_pdf_url` once.
   On a university's network, or through its proxy as the environment names it, that is the
   university's access, as it is for the user's browser; elsewhere the publisher answers with
   its paywall page, which is not kept. A CLI cannot drive the user's own browser, signed in
   through their library: the works left are listed with their DOI links, for the user, or an
   agent driving that browser, to save, and `sync-sources --inbox <folder>` files what was
   saved (`literature/inbox.py`).
3. **The PDF at the web address its entry gives** (`url`), or the one that page names by its
   `citation_pdf_url`, where neither of the above gave the work or it has no identifier, as a
   report on an agency's site has none. Where that address is gone (HTTP 404 or 410) or
   answers nothing, the Wayback Machine is asked for its latest copy of it, taken as it was
   captured (`id_`), without the archive's frame (Basile, 2026-12-11). A copy from either is
   refused where it is shorter than half the pages the entry gives, as a publisher's is. An
   address that is the work's DOI link is not asked twice. Where the work is a web page (an
   `@online` entry, or an `@misc` one with no DOI), the page itself is kept, as
   `<key>.html`, where its `<title>`, first headings or citation metadata give the work's
   title whole (`page_titles`); a journal's page for an article is never the article.
4. **Its abstract,** where no full text could be had: Crossref's, which the publisher
   deposited, then OpenAlex's, rebuilt from its index of the abstract's words. Written as
   `<key>.abstract.txt`, the name G7 and the checker page read an abstract by, and the work
   is still listed as one to ask the user for.

Every PDF is held to being the work before it is kept (`literature/matching.py`): it begins
with `%PDF-`, its first pages give the work's DOI or its title, and one from a publisher has
at least half the pages `references.bib` gives the work, since a first-page preview passes the
other two tests. A publisher's landing page, a preview, or another paper under the key would be
worse than no copy: G7 would hold quotes to it, and a co-author would read it as the work.

What leaves this computer: the DOI, PMCID or arXiv identifier asked about, the web address an
entry gives (to its own host, and to the Wayback Machine where it is gone), and a User-Agent
naming the toolkit. No e-mail address goes to any of these services, the contact address
`lookup` sends Crossref and NCBI included; OpenAlex's key goes where the environment sets one,
as `lookup` sends it.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urljoin, urlsplit

from manuscript_guard.character_references import unescaped
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.identifiers import BIB_FILE, doi_of
from manuscript_guard.literature import matching
from manuscript_guard.literature.bibfile import read_entries
from manuscript_guard.literature.copies import (
    FROM_ABSTRACT,
    FROM_OPEN,
    FROM_PUBLISHER,
    Candidate,
    digest,
)
from manuscript_guard.literature.sources import filed_name
from manuscript_guard.lookup import download
from manuscript_guard.lookup.http import NoAnswer, Request, Response, Transport

if TYPE_CHECKING:
    from manuscript_guard.zotero import Attachment

#: The most places a work's open copy is looked for at: OpenAlex lists a copy at every
#: repository that holds one, and the first few are the best it knows.
MOST_PLACES = 6
_PMCID = re.compile(r"PMC\d{1,9}", re.IGNORECASE)
_ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(.+)", re.IGNORECASE)
_ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?")
_META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"""([a-zA-Z_:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_TAG = re.compile(r"<[^>]+>")
_PAGES = re.compile(r"^\s*(\d{1,5})\s*[-–]{1,2}\s*(\d{1,5})\s*$")
#: A web address an entry's `url` gives: one link, and nothing else in the field.
_WEB_ADDRESS = re.compile(r"https?://[^\s{}]+", re.IGNORECASE)
#: How the Wayback Machine dates a capture.
_CAPTURED = re.compile(r"(\d{4})(\d{2})(\d{2})\d{6}")
#: What a web address that is gone answers: it is then asked of the Wayback Machine.
GONE = frozenset({404, 410})
#: The entry types of a web page (`www` and `electronic` are biblatex's other names for
#: `online`); `@misc` with no DOI is one too (`Work.web_page`).
WEB_PAGE_ENTRIES = frozenset({"online", "electronic", "www", "webpage"})
#: The hosts of a DOI's link: an entry's `url` there is the link its DOI gives, asked already.
_DOI_HOSTS = frozenset({"doi.org", "dx.doi.org", "www.doi.org"})
#: How much of an answer is read to tell a web page from something else.
_SNIFFED = 2048
#: The metadata that gives a page's title, as citation managers and link previews read it.
_TITLE_META = frozenset({"citation_title", "dc.title", "dcterms.title", "og:title",
                         "twitter:title"})  # fmt: skip
#: A page's `<title>`, read in its head alone (an inline drawing's `<title>` is no title
#: of the page), and its first headings, each read to its closing tag within
#: `_TITLE_SPAN` characters, `_TITLE_TRIES` openings at most: a scan that grows with the
#: page, not with its square (round 1 of #1053: a lazy `(.*?)</\1>` over a page of tags
#: opened and never closed did).
_OPENED = re.compile(r"<(title|h1|h2)\b[^<>]*>", re.IGNORECASE)
_CLOSED = {kind: re.compile(rf"</{kind}\s*>", re.IGNORECASE) for kind in ("title", "h1", "h2")}
#: Where the head ends, or where a script, a style or a comment opens, whose text is no tag:
#: a `<body>` written in a head's script ended the head there (round 2 of #1053).
_HEAD_END = re.compile(r"</head\s*>|<body\b|<!--|<(script|style)\b", re.IGNORECASE)
_RAW_END = {kind: re.compile(rf"</{kind}\b", re.IGNORECASE) for kind in ("script", "style")}
_TITLE_SPAN = 4096
_TITLE_TRIES = 24
_HEADINGS = 6
#: What sets a site's name apart in a `<title>`: a bar, or a dash between spaces.
_SITE_NAME = re.compile("\\s+[|\u2013\u2014-]\\s+|\\s*\\|\\s*")
#: A PDF first, a page to find its PDF link on second.
ACCEPT = "application/pdf,text/html;q=0.8,*/*;q=0.5"
#: What OpenAlex calls the versions of a copy, as the record keeps them.
VERSIONS = {"publishedVersion": "published", "acceptedVersion": "accepted",
            "submittedVersion": "submitted"}  # fmt: skip


@dataclass(frozen=True)
class Places:
    """Where each service is asked. The tests point every one at a host of their own."""

    openalex: str = "https://api.openalex.org/works/doi:"
    crossref: str = "https://api.crossref.org/works/"
    europepmc: str = "https://europepmc.org/backend/ptpmcrender.fcgi"
    arxiv: str = "https://arxiv.org/pdf/"
    resolver: str = "https://doi.org/"
    #: The Wayback Machine: whether it holds a copy of a web address, and the copy itself.
    wayback: str = "https://archive.org/wayback/available"
    archive: str = "https://web.archive.org/web/"


@dataclass(frozen=True)
class Work:
    """What `references.bib` says a cited work can be found by."""

    key: str
    doi: str | None = None
    pmcid: str | None = None
    arxiv: str | None = None
    title: str | None = None
    #: The pages its entry gives it, "101--109" being 9; None where it gives no range.
    pages: int | None = None
    #: The web address its entry gives (`url`), where it is one.
    url: str | None = None
    #: The entry's type, `article` or `online`, as `references.bib` writes it.
    entry: str | None = None

    @property
    def link(self) -> str | None:
        """Its DOI's link, else its web address, for the list of works still wanted."""
        return f"https://doi.org/{self.doi}" if self.doi else self.url

    @property
    def web_page(self) -> bool:
        """Whether the work is a web page, whose page at its web address may be kept: an
        `@online` entry, or an `@misc` one with no DOI (Basile, 2026-12-11). A journal's
        page for an article is never the article."""
        kind = (self.entry or "").lower()
        return kind in WEB_PAGE_ENTRIES or (kind == "misc" and not self.doi)


@dataclass(frozen=True)
class Place:
    """A URL a copy may be at, what it is said to be, and how it is described: `where` names
    the place in what is said, and `about` the copy kept, where the host alone would not."""

    url: str
    kind: str
    version: str | None = None
    where: str | None = None
    #: Where the copy kept was, as its description says it: "at its web address (host)".
    about: str | None = None
    #: The entry's web address or the Wayback Machine's copy of it: nobody vouches for it as
    #: an open copy's place, so a first-page preview is refused there, as at the publisher's;
    #: and the page there may be kept, where the work is a web page.
    address: bool = False


def works_of(project: Project, keys: list[str]) -> dict[str, Work]:
    """The works of `keys` that `references.bib` holds."""
    bib = project.path("literature") / BIB_FILE
    entries = read_entries(bib) if bib.is_file() else {}
    return {key: work_of(key, entries[key]) for key in keys if key in entries}


def work_of(key: str, fields: dict[str, str]) -> Work:
    kind = (fields.get("eprinttype") or fields.get("archiveprefix") or "").lower()
    eprint = fields.get("eprint", "").strip()
    pmcid = fields.get("pmcid", "").strip() or (eprint if kind == "pmc" else "")
    doi = doi_of(fields)
    arxiv = re.sub(r"(?i)^arxiv:", "", eprint) if kind == "arxiv" else ""
    if not arxiv and doi and (found := _ARXIV_DOI.fullmatch(doi)):
        arxiv = found.group(1)
    return Work(
        key=key,
        doi=doi,
        pmcid=pmcid.upper() if _PMCID.fullmatch(pmcid) else None,
        arxiv=arxiv if _ARXIV.fullmatch(arxiv) else None,
        title=fields.get("title") or None,
        pages=_page_range(fields.get("pages", "")),
        url=_web_address(fields.get("url", "")),
        entry=fields.get("type") or None,
    )


def _web_address(value: str) -> str | None:
    """The entry's web address, where its `url` is one link: `http://` asked as `https://`,
    since nothing is fetched over plain http."""
    value = value.strip()
    if not _WEB_ADDRESS.fullmatch(value):
        return None
    return "https://" + value[7:] if value[:7].lower() == "http://" else value


def _page_range(pages: str) -> int | None:
    found = _PAGES.match(pages)
    if not found:
        return None
    first, last = int(found.group(1)), int(found.group(2))
    return last - first + 1 if 0 < first <= last and last - first < 500 else None


#: What Zotero's CSL calls a part of a book, which can carry the book's DOI.
_PARTS_IN_ZOTERO = frozenset({"chapter", "entry", "entry-dictionary", "entry-encyclopedia"})
#: The files a second item gives for a work, why each other gave none, and the keys of the items
#: a file was taken from.
Second = tuple[list[Candidate], list[str], tuple[str, ...]]
Fetch = Callable[[str], "list[Attachment] | None"]


def second_items(project: Project) -> Callable[[str, Fetch], Second]:
    """For a cited work, the PDF of another item of Zotero's with the DOI `references.bib` gives
    it: what `copies.sync` asks for where the work's own item has no file.

    A DOI can be two works' (`gates/duplicates.py`): a part of a book carries the book's, and two
    entries of one DOI are two works cited. So none is sought where the cited work is a part of a
    book or another entry has the DOI, nor is an item one that is a part of a book or has an entry
    of its own. And the PDF has to show that it is the work, on its first pages or in its
    metadata, and no other cited work, as a PDF of the inbox does (`matching.judged`): two
    records' titles do not tell (rounds 1 to 4 of #900)."""
    from manuscript_guard.gates.duplicates import PARTS
    from manuscript_guard.literature.copies import candidates, wanted_keys
    from manuscript_guard.zotero import client

    bib = project.path("literature") / BIB_FILE
    entries = read_entries(bib) if bib.is_file() else {}
    works = {key: work_of(key, fields) for key, fields in entries.items()}
    dois = [work.doi for work in works.values()]
    wanted = {key: works[key] for key in wanted_keys(project) if key in works}
    answers = True

    def others(key: str) -> list[str]:
        nonlocal answers
        doi = wanted[key].doi if key in wanted else None
        if (not answers or doi is None or dois.count(doi) > 1
                or entries[key].get("type", "").lower() in PARTS):  # fmt: skip
            return []
        try:
            held = client.same_doi(doi)
        except client.ZoteroUnavailable:
            # It takes no such search, or does not answer one in time: not asked again for each
            # later work.
            answers = False
            return []
        return [one.citekey for one in held if one.citekey not in entries
                and str(one.csl.get("type") or "") not in _PARTS_IN_ZOTERO]  # fmt: skip

    def second(key: str, fetch: Fetch) -> Second:
        held, taken, why = [], [], []
        for other in others(key):
            pdfs = _pdfs_of(other, fetch)
            if pdfs is None:
                why.append(f"Zotero does not list the files of @{other}, another item with its DOI")
                continue
            kept = []
            for one in pdfs:
                refused = _refused(Path(one.path), key, wanted)
                if refused is None:
                    kept.append(one)
                else:
                    why.append(f"the PDF {Path(one.path).name} of @{other}, another item with its "
                               f"DOI, was not taken: {refused}")  # fmt: skip
            if not pdfs:
                why.append(f"@{other}, another item with its DOI, has no PDF on this computer")
            held += kept
            taken += [other] if kept else []
        chosen, more = candidates(key, held)
        of = ", ".join(f"@{one}" for one in taken)
        return chosen, why + [f"{of}: {one}" for one in more], tuple(taken) if chosen else ()

    return second


def _pdfs_of(key: str, fetch: Fetch) -> list[Attachment] | None:
    """The PDFs on this computer of an item, None where Zotero refuses to list them."""
    from manuscript_guard.zotero import client

    try:
        held = fetch(key) or []
    except client.ZoteroRefused:
        return None
    return [one for one in held if one.path is not None and Path(one.path).is_file()
            and Path(one.path).suffix.lower() == ".pdf"]  # fmt: skip


def _refused(path: Path, key: str, wanted: dict[str, Work]) -> str | None:
    """Why a PDF is not taken as the work, None where it shows that it is, and no other cited
    work, as the inbox's do."""
    try:
        if path.stat().st_size > download.MAX_BYTES:
            return f"it is over {download.MAX_BYTES >> 20} MB"
        raw = path.read_bytes()
    except OSError as exc:
        return f"it could not be read ({exc.strerror or exc})"
    if not raw.startswith(matching.PDF_HEADER):
        return "it is not a PDF (it does not begin with %PDF-)"
    text, work, later = matching.first_pages(path), wanted[key], matching.later_of(path)
    shown = matching.judged(raw, text, work.doi, work.title, later)
    if shown.by is None:
        return shown.why
    several = [other for other, one in wanted.items() if other != key and one.doi != work.doi
               and matching.judged(raw, text, one.doi, one.title, later).by]  # fmt: skip
    if several:
        return (f"it shows several cited works ({', '.join([key, *several])}), and which it is is "
                "not guessed")  # fmt: skip
    return matching.preview(path, work.pages)


def has_full_text(folder: Path, key: str) -> bool:
    """Whether a file of the work other than its abstract is stored."""
    from manuscript_guard.literature.sources import stored_files

    return any(".abstract." not in path.name for path in stored_files(folder, key))


@dataclass
class Fetcher:
    """Finds each work's copy on the web, staging what it downloads in a folder of its own
    until `sync` files it. Used as a context manager, which removes that folder."""

    works: dict[str, Work]
    transport: Transport = field(default_factory=download.session)
    places: Places = field(default_factory=Places)
    openalex_key: str | None = None
    pace: Callable[[str], None] = lambda host: None
    #: Why each work asked about has no full text, for the list of what to ask the user for.
    why: dict[str, list[str]] = field(default_factory=dict)
    #: Set when no request may leave the machine: nothing more is asked.
    offline: str | None = None
    _scratch: tempfile.TemporaryDirectory | None = None
    _records: dict[str, dict[str, Any] | None] = field(default_factory=dict)

    def __enter__(self) -> Fetcher:
        self._scratch = tempfile.TemporaryDirectory(prefix="manuscript-guard-fetch-")
        return self

    def __exit__(self, *exc: object) -> None:
        if self._scratch is not None:
            self._scratch.cleanup()
            self._scratch = None

    def __call__(self, key: str) -> tuple[list[Candidate], list[str]]:
        """The copy to file for the work, or its abstract, or nothing, and why it has no full
        text where it has none."""
        work = self.works.get(key)
        if work is None:
            said = [f"not in {BIB_FILE}, so there is nothing to look for it on the web by"]
            self.why[key] = said
            return [], said
        said: list[str] = []
        found = self._full_text(work, said)
        if found is not None:
            self.why.pop(key, None)
            return [found], []
        if self.offline:
            said = [f"not looked for on the web: {self.offline}"]
            self.why[key] = said
            return [], said
        abstract = self._abstract(work, said)
        self.why[key] = said
        return ([abstract] if abstract else []), said

    # ---------------------------------------------------------------- the full text

    def _full_text(self, work: Work, said: list[str]) -> Candidate | None:
        if self.offline:
            return None
        if not (work.doi or work.pmcid or work.arxiv or work.url):
            said.append("no DOI, PMCID, arXiv identifier or web address to look for a copy by")
            return None
        found = self._by_identifier(work, said) if (work.doi or work.pmcid or work.arxiv) \
            else None  # fmt: skip
        if found is not None or self.offline or not work.url:
            return found
        return self._at_address(work, work.url, said)

    def _by_identifier(self, work: Work, said: list[str]) -> Candidate | None:
        """Its open copy, at the places OpenAlex, its PMCID and its arXiv identifier give; else
        the PDF its DOI's link gives this computer."""
        record = self._openalex(work, said) if work.doi else None
        if self.offline:
            return None
        places, refused = self._open_places(work, record)
        said.extend(f"an open copy's place is {why}" for why in refused)
        if not places and not refused and not self.offline:
            said.append("no open copy known to OpenAlex" if record is not None
                        else "no open copy found")  # fmt: skip
        for place in places[:MOST_PLACES]:
            found = self._try(work, place, said)
            if found is not None or self.offline:
                return found
        if work.doi:
            # Quoted, so that a DOI holding `#` or `<` goes whole (round 1 of #565).
            link = self.places.resolver + quote(work.doi, safe="/;:()")
            return self._try(work, Place(link, FROM_PUBLISHER), said)
        return None

    def _open_places(self, work: Work, record: dict[str, Any] | None
                     ) -> tuple[list[Place], list[str]]:  # fmt: skip
        """Where an open copy may be, best first, each once; and why each place given that is
        not asked is not, which is said rather than dropped (review of #595)."""
        found: list[Place] = []
        oa = record.get("open_access") if isinstance(record, dict) else None
        best = record.get("best_oa_location") if isinstance(record, dict) else None
        locations = [best] if isinstance(best, dict) else []
        locations += [one for one in (record or {}).get("locations") or [] if isinstance(one, dict)]
        open_ones = [one for one in locations if one.get("is_oa") is True]
        for one in open_ones:
            found.append(_place(one.get("pdf_url"), one.get("version")))
        ids = record.get("ids") if isinstance(record, dict) else None
        pmcid = work.pmcid or _pmcid(ids.get("pmcid") if isinstance(ids, dict) else None)
        if pmcid:
            found.append(_place(f"{self.places.europepmc}?accid={pmcid}&blobtype=pdf", None))
        if work.arxiv:
            found.append(_place(self.places.arxiv + work.arxiv, "submittedVersion"))
        for one in open_ones:
            found.append(_place(one.get("landing_page_url"), one.get("version")))
        if isinstance(oa, dict) and oa.get("is_oa") is True:
            found.append(_place(oa.get("oa_url"), None))
        kept: dict[str, Place] = {}
        refused: dict[str, None] = {}  # each reason once, however many places it refused
        for place in found:
            if place is not None and download.allowed(place.url):
                kept.setdefault(place.url, place)
            elif place is not None:
                refused.setdefault(download.why_refused(place.url))
        return list(kept.values()), list(refused)

    def _at_address(self, work: Work, url: str, said: list[str]) -> Candidate | None:
        """The PDF at the web address the entry gives, or on the page there by its
        `citation_pdf_url`; where the address is gone (HTTP 404 or 410) or its host answers
        nothing (`download.Unreached`), the Wayback Machine's copy of it. Either is held to
        being the work as any copy is. An address refused, or one no URL parser reads, is
        never sent to the archive (round 1 of #1053: one whose name resolves to this network
        was)."""
        if not download.allowed(url):
            # Before anything reads its parts: `https://[x/a.pdf` raised out of the run.
            said.append(f"its web address is {download.why_refused(url)}")
            return None
        host = (urlsplit(url).hostname or "?").lower()
        if work.doi and host in _DOI_HOSTS:
            return None  # its DOI's link, asked already
        place = Place(url, FROM_OPEN, where=f"its web address ({host})",
                      about=f"at its web address ({host})", address=True)  # fmt: skip
        try:
            fetched = download.get(url, self._paced, accept=ACCEPT)
        except download.Offline as exc:
            self.offline = str(exc)
            return None
        except download.Unreached as exc:
            said.append(f"{_where(place)}: {exc}")
            return self._archived(work, url, said)
        except NoAnswer as exc:
            said.append(f"{_where(place)}: {exc}")
            return None
        except ValueError:
            said.append(f"{_where(place)}: a link given for it cannot be read as a URL")
            return None
        if fetched.status not in GONE:
            return self._read(work, place, fetched, said)
        said.append(f"{_where(place)} answered HTTP {fetched.status}")
        return self._archived(work, url, said)

    def _archived(self, work: Work, url: str, said: list[str]) -> Candidate | None:
        """The Wayback Machine's latest copy of a web address, asked for as it was captured
        (`id_`), without the archive's frame or its rewritten links."""
        name = "the Wayback Machine"
        data = self._api(f"{self.places.wayback}?url={quote(url, safe='')}", {}, said, name,
                         unknown="holds no copy of its web address")  # fmt: skip
        if data is None:
            return None
        snapshots = data.get("archived_snapshots") if isinstance(data, dict) else None
        if not isinstance(snapshots, dict):
            said.append(f"{name} answered in a shape it does not document")
            return None
        closest = snapshots.get("closest")
        stamp = closest.get("timestamp") if isinstance(closest, dict) else None
        day = _CAPTURED.fullmatch(stamp) if isinstance(stamp, str) else None
        if day is None or closest.get("available") is not True \
                or str(closest.get("status")) != "200":  # fmt: skip
            said.append(f"{name} holds no copy of its web address")
            return None
        captured = "-".join(day.groups())
        place = Place(f"{self.places.archive}{stamp}id_/{url}", FROM_OPEN, where=name,
                      about=f"in {name}'s copy of its web address, captured {captured}",
                      address=True)  # fmt: skip
        return self._try(work, place, said)

    def _try(self, work: Work, place: Place, said: list[str]) -> Candidate | None:
        """The PDF at a place, or on the page there by its `citation_pdf_url`, where it is the
        work's; None, with the reason said, where it is not."""
        fetched = self._get(place.url, said, _where(place))
        if fetched is None:
            return None
        return self._read(work, place, fetched, said)

    def _read(self, work: Work, place: Place, fetched: download.Fetched, said: list[str]
              ) -> Candidate | None:  # fmt: skip
        """The work's PDF in what a place answered, or on the page it gave; or, where the
        work is a web page and the place its web address, the page itself."""
        where = _where(place)
        if fetched.status != 200:
            said.append(f"{where} answered HTTP {fetched.status}")
            return None
        if fetched.body.startswith(matching.PDF_HEADER):
            return self._kept(work, place, fetched, said, where)
        named = self._named(fetched, said, where)
        found = self._kept(work, place, named, said, where) if named is not None else None
        if found is None and not self.offline and place.address and work.web_page:
            return self._page(work, place, fetched, said, where)
        return found

    def _named(self, page: download.Fetched, said: list[str], where: str
               ) -> download.Fetched | None:  # fmt: skip
        """The PDF a page names by its `citation_pdf_url`, or None with the reason said."""
        link = citation_pdf_url(page.body, page.url)
        if link is None:
            said.append(f"{where} gave a page, not the PDF, and the page names no PDF")
            return None
        fetched = self._get(link, said, where)
        if fetched is None:
            return None
        if fetched.status != 200 or not fetched.body.startswith(matching.PDF_HEADER):
            status = f"HTTP {fetched.status}" if fetched.status != 200 else "a page"
            said.append(f"{where} named a PDF on its page, and gave {status} for it")
            return None
        return fetched

    def _page(self, work: Work, place: Place, fetched: download.Fetched, said: list[str],
              where: str) -> Candidate | None:  # fmt: skip
        """The page itself, kept as `<key>.html` where it is a web page whose title, heading
        or citation metadata gives the work's title whole."""
        head = fetched.body[:_SNIFFED].decode("utf-8", errors="replace").lower()
        if "html" not in fetched.content_type.lower() and "<html" not in head:
            said.append(f"{where} gave neither a PDF nor a web page")
            return None
        wanted = matching.title_key(work.title)
        if wanted is None:
            said.append("its title is too short to show that a page is the work")
            return None
        if matching.title_at([page_titles(fetched.body)], wanted) is None:
            said.append(f"the page {where} gave does not show the work's title")
            return None
        staged = self._stage(work.key, ".html", fetched.body)
        sha, size = digest(staged)
        return Candidate(filed_name(work.key, ".html"), staged, place.kind, None, sha, size,
                         about=f"the page {place.about}, matched by its title", doi=work.doi,
                         url=place.url, matched="title")  # fmt: skip

    def _kept(self, work: Work, place: Place, fetched: download.Fetched, said: list[str],
              where: str) -> Candidate | None:  # fmt: skip
        staged = self._stage(work.key, ".pdf", fetched.body)
        shown = matching.shows(staged, work.doi, work.title)
        if shown.by is None:
            said.append(f"the PDF {where} gave is not shown to be the work: {shown.why}")
            return None
        if place.kind == FROM_PUBLISHER or place.address:
            short = matching.preview(staged, work.pages)
            if short:
                said.append(f"the PDF {where} gave {short}")
                return None
        sha, size = digest(staged)
        version = VERSIONS.get(place.version or "") if place.kind == FROM_OPEN else None
        if place.about:
            about = f"the PDF {place.about}, matched by its {shown.by}"
        elif place.kind == FROM_PUBLISHER:
            about = ("the publisher's PDF, through this computer's access, matched by its "
                     f"{shown.by}")
        else:
            about = (f"an open copy{f' ({version} version)' if version else ''}, from {where}, "
                     f"matched by its {shown.by}")  # fmt: skip
        # The URL asked, not the one the redirects ended at, which can carry a token.
        return Candidate(filed_name(work.key, ".pdf"), staged, place.kind, None, sha, size,
                         about=about, doi=work.doi, url=place.url, matched=shown.by,
                         version=version)  # fmt: skip

    # ---------------------------------------------------------------- the registries

    def _api(self, url: str, secret: dict[str, str], said: list[str], name: str, *,
             unknown: str = "does not know the DOI") -> Any:  # fmt: skip
        """One registry's JSON answer, or None with the reason said: `unknown` where it
        answers 404."""
        request = Request(url, secret=secret,
                          headers={"User-Agent": download.AGENT, "Accept": "application/json"})
        try:
            self.pace(urlsplit(url).hostname or "")
            response: Response = self.transport(request, download.TIMEOUT_SECONDS)
        except download.Offline as exc:
            self.offline = str(exc)
            return None
        except NoAnswer as exc:
            said.append(f"{name} did not answer ({exc})")
            return None
        except ValueError:
            said.append(f"{name}'s link cannot be read as a URL")
            return None
        if response.status == 404:
            said.append(f"{name} {unknown}")
            return None
        if response.status != 200:
            said.append(f"{name} answered HTTP {response.status}")
            return None
        try:
            return json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            said.append(f"{name} answered with something other than JSON")
            return None

    def _openalex(self, work: Work, said: list[str]) -> dict[str, Any] | None:
        """OpenAlex's record of the work, asked once: its open copies and its abstract."""
        if work.key in self._records:
            return self._records[work.key]
        assert work.doi
        data = self._api(self.places.openalex + quote(work.doi, safe="/"),
                         {"api_key": self.openalex_key or ""}, said, "OpenAlex")  # fmt: skip
        record = data if isinstance(data, dict) and isinstance(data.get("id"), str) else None
        if data is not None and record is None:
            said.append("OpenAlex answered in a shape it does not document")
        self._records[work.key] = record
        return record

    def _get(self, url: str, said: list[str], where: str) -> download.Fetched | None:
        """The answer at a link, or None with the reason said. Only reading the link and
        making its request is caught here: a `ValueError` raised over the whole search was
        said to be a link that cannot be read, a fault in staging or in matching among them,
        and the work's other places were skipped (round 2 of #565)."""
        try:
            return download.get(url, self._paced, accept=ACCEPT)
        except download.Offline as exc:
            self.offline = str(exc)
            return None
        except NoAnswer as exc:
            said.append(f"{where}: {exc}")
            return None
        except ValueError:
            # A link no URL parser reads, from a registry, a redirect or a page: the work's
            # next place is tried, then the next work (round 1 of #565: it stopped the run).
            said.append(f"{where}: a link given for it cannot be read as a URL")
            return None

    def _paced(self, request: Request, timeout: float) -> Response:
        self.pace(urlsplit(request.base).hostname or "")
        return self.transport(request, timeout)

    # ---------------------------------------------------------------- the abstract

    def _abstract(self, work: Work, said: list[str]) -> Candidate | None:
        """The work's abstract, Crossref's first, then OpenAlex's; None where neither has it."""
        if not work.doi:
            return None
        url = self.places.crossref + quote(work.doi, safe="/")
        data = self._api(url, {}, [], "Crossref")
        message = data.get("message") if isinstance(data, dict) else None
        text = jats_text(message.get("abstract")) if isinstance(message, dict) else None
        title = _title(message) if isinstance(message, dict) else None
        registry = "Crossref"
        if not text and not self.offline:
            url = self.places.openalex + quote(work.doi, safe="/")
            record = self._openalex(work, [])
            text = inverted_abstract(record.get("abstract_inverted_index")) if record else None
            title = title or (record or {}).get("title")
            registry = "OpenAlex"
        if not text:
            said.append("no abstract in Crossref or OpenAlex")
            return None
        heading = " ".join(str(title or work.title or "").split())
        body = (f"{heading}\n\n" if heading else "") + text + "\n"
        staged = self._stage(work.key, ".abstract.txt", body.encode("utf-8"))
        sha, size = digest(staged)
        return Candidate(filed_name(work.key, ".abstract.txt"), staged, FROM_ABSTRACT, None, sha,
                         size, about=f"its abstract only, as {registry} holds it",
                         doi=work.doi, url=url)  # fmt: skip

    def _stage(self, key: str, suffix: str, body: bytes) -> Path:
        if self._scratch is None:
            raise RuntimeError("a Fetcher stages its downloads only inside `with`")
        folder = Path(self._scratch.name)
        path = folder / filed_name(key, suffix)
        path.write_bytes(body)
        return path


def for_project(project: Project) -> Fetcher:
    """The fetcher `sync-sources` uses: each host asked at `lookup`'s pace, OpenAlex's key
    where the environment sets one, and never the contact address `lookup` sends Crossref."""
    from manuscript_guard.literature.copies import wanted_keys
    from manuscript_guard.lookup.run import Credentials, Pacer

    return Fetcher(
        works_of(project, wanted_keys(project)),
        transport=download.session(),
        openalex_key=Credentials.from_environment(project).openalex_key,
        pace=Pacer().wait,
    )


def _where(place: Place) -> str:
    """How a place is named in what is said of it."""
    if place.where:
        return place.where
    if place.kind == FROM_PUBLISHER:
        return "the publisher's site, asked from this computer"
    return urlsplit(place.url).hostname or "?"


def _place(url: object, version: object) -> Place | None:
    """An open copy's place, an `http://` one as `https://`: OpenAlex gives Europe PMC's and
    many repositories' so, and they were dropped (round 1 of #565). A host that does not
    answer over https is then a place that gave nothing, and the reason is said."""
    if not isinstance(url, str) or not url.strip():
        return None
    url = url.strip()
    if url[:7].lower() == "http://":
        url = "https://" + url[7:]
    return Place(url, FROM_OPEN, version if isinstance(version, str) else None)


def _pmcid(value: object) -> str | None:
    found = _PMCID.search(value) if isinstance(value, str) else None
    return found.group().upper() if found else None


def _title(message: dict[str, Any]) -> str | None:
    title = message.get("title")
    if isinstance(title, list):
        title = next((t for t in title if isinstance(t, str) and t.strip()), None)
    return title if isinstance(title, str) else None


def page_titles(body: bytes) -> str:
    """What a web page gives as its title, one to a line: its `<title>`, cut at the site's name
    it often carries ("Report | Agency"), its first headings, and the title its citation,
    Dublin Core or Open Graph metadata gives. The page's running text is not read: a title
    there is a mention, not the page's own."""
    page = body[: 2 << 20].decode("utf-8", errors="replace")
    found: list[str] = []
    for tag in _META.findall(page):
        attributes = {name.lower(): double or single
                      for name, double, single in _ATTRIBUTE.findall(tag)}  # fmt: skip
        named = (attributes.get("name") or attributes.get("property") or "").lower()
        if named in _TITLE_META and attributes.get("content"):
            found.append(attributes["content"])
    found.extend(_titles_and_headings(page))
    return "\n".join(" ".join(unescaped(one).split()) for one in found)


def _titles_and_headings(page: str) -> list[str]:
    """The `<title>` in the page's head, cut at the site's name, and its first `<h1>` and
    `<h2>` headings, each without its tags."""
    head_ends = _head_end(page)
    found: list[str] = []
    taken, tries, titled = 0, 0, False
    for opened in _OPENED.finditer(page):
        kind = opened.group(1).lower()
        if kind == "title" and (titled or opened.start() >= head_ends):
            continue
        tries += 1
        closed = _CLOSED[kind].search(page, opened.end(), opened.end() + _TITLE_SPAN)
        if closed is not None:
            text = _TAG.sub(" ", page[opened.end() : closed.start()])
            titled = titled or kind == "title"
            found.extend(_SITE_NAME.split(text) if kind == "title" else [text])
            taken += 1
        if taken >= _HEADINGS or tries >= _TITLE_TRIES:
            break
    return found


def _head_end(page: str) -> int:
    """Where the page's head ends: at `</head>` or `<body`, read past each script, style and
    comment, whose text may hold either; the page's end where none is found or one of those is
    never closed. Each is read once, so the scan grows with the page."""
    at = 0
    while (found := _HEAD_END.search(page, at)) is not None:
        if found.group(0) == "<!--":
            # From its own dashes, so that `<!-->` and `<!--->` close where they end, as a
            # browser closes them (round 1 of #1066).
            closed = page.find("-->", found.start() + 2)
            at = closed + 3 if closed >= 0 else len(page)
        elif found.group(1):
            closed_tag = _RAW_END[found.group(1).lower()].search(page, found.end())
            at = closed_tag.end() if closed_tag else len(page)
        else:
            return found.start()
    return len(page)


def citation_pdf_url(body: bytes, base: str) -> str | None:
    """The PDF a page names for citation managers, `<meta name="citation_pdf_url"
    content="...">`, made absolute; None where it names none. A link it names that is not
    asked is given too, so that `download.get` refuses it and says why, where the page was
    said to name no PDF (review of #595)."""
    page = body[: 2 << 20].decode("utf-8", errors="replace")
    for tag in _META.findall(page):
        attributes = {name.lower(): double or single
                      for name, double, single in _ATTRIBUTE.findall(tag)}  # fmt: skip
        if attributes.get("name", "").lower() == "citation_pdf_url" and attributes.get("content"):
            named = unescaped(attributes["content"].strip())
            try:
                return urljoin(base, named)
            except ValueError:
                return named  # as the page gives it, which `download.get` cannot read either
    return None


def jats_text(value: object) -> str | None:
    """Crossref's abstract, JATS XML, as plain text: its tags taken off, its heading too."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = " ".join(unescaped(_TAG.sub(" ", value)).split())
    text = re.sub(r"^(?:Abstract|Summary)\b[\s:.]*", "", text, flags=re.IGNORECASE)
    return text or None


def inverted_abstract(index: object) -> str | None:
    """OpenAlex's abstract, which it gives as each word with the positions it stands at."""
    if not isinstance(index, dict) or not index:
        return None
    placed: dict[int, str] = {}
    for word, positions in index.items():
        if isinstance(word, str) and isinstance(positions, list):
            for at in positions:
                if isinstance(at, int) and not isinstance(at, bool) and 0 <= at < 100_000:
                    placed[at] = word
    return " ".join(placed[at] for at in sorted(placed)) or None


@dataclass(frozen=True)
class Wanted:
    """A cited work whose full text is still to be had: from the user, or their browser."""

    key: str
    link: str | None
    title: str | None
    abstract: bool
    why: tuple[str, ...]
    in_bib: bool = True


def still_wanted(project: Project, keys: list[str], fetcher: Fetcher | None) -> list[Wanted]:
    """The works with no full text stored, in the order cited, each with its DOI link and why
    none was had. A copy the record lists that is on another computer counts as had."""
    from manuscript_guard.literature.copies import FOLDER, read_record

    folder = project.path("literature") / FOLDER
    try:
        recorded = read_record(project)
    except Exception:  # noqa: BLE001 - `sync` has read it already; a list is no place to fail
        recorded = {}
    elsewhere = {entry["key"] for name, entry in recorded.items() if ".abstract." not in name}
    works = fetcher.works if fetcher is not None else works_of(project, keys)
    wanted = []
    for key in keys:
        if has_full_text(folder, key) or key in elsewhere:
            continue
        work = works.get(key)
        abstract = (folder / filed_name(key, ".abstract.txt")).is_file()
        why = tuple(fetcher.why.get(key, ())) if fetcher is not None else ()
        title = " ".join((work.title or "").split()) if work else ""
        wanted.append(Wanted(key, work.link if work else None, title or None, abstract, why,
                             in_bib=work is not None))  # fmt: skip
    return wanted


def asked(wanted: list[Wanted], *, zotero: bool = True,
          excepted: dict[str, str] | None = None) -> list[str]:  # fmt: skip
    """What `sync-sources` prints for the works whose full text is still wanted; `zotero`
    where the copies were asked of Zotero, whose Connector is then a way to give them.
    `excepted` gives the reason of each work whose exception a person signed: it is looked for
    again at each run (Basile, 2026-12-11), and listed apart."""
    from manuscript_guard.literature.exceptions import FILE

    excepted = excepted or {}
    again = [one for one in wanted if one.key in excepted]
    wanted = [one for one in wanted if one.key not in excepted]
    tail = ([f"Looked for again, each with an exception in literature/{FILE}: "
             + ", ".join(f"@{one.key} ({excepted[one.key]})" for one in again)]
            if again else [])  # fmt: skip
    if not wanted:
        return tail
    many = len(wanted) != 1
    lines = [
        f"Full text still wanted for {len(wanted)} cited work{'s' if many else ''}. Open "
        f"{'each' if many else 'its'} link in your browser, signed in through your library "
        "where it gives you access, and save the PDF where the page offers it; then run "
        "`manuscript-guard sync-sources --inbox <the folder it was saved to>`, which files "
        "each PDF that shows a cited work's DOI or title."
        + (" Or save it into Zotero with the Zotero Connector, with its PDF, and run this again; "
           "where the Connector made a second item of a work Zotero held, its PDF is copied if it "
           "shows the work's DOI or title." if zotero else "")
    ]
    for one in wanted:
        where = one.link or (f'no DOI; find it by its title, "{one.title}"' if one.title
                             else "no DOI and no title to find it by" if one.in_bib
                             else f"not in {BIB_FILE}: add it, or find it by hand")  # fmt: skip
        # The reasons of a work with nothing stored are in the list of works with no copy
        # above; those of one with its abstract are said nowhere else.
        held = ("; ".join(("only its abstract is stored", *one.why)) if one.abstract
                else "nothing is stored")  # fmt: skip
        lines.append(f"  @{one.key}: {where} ({held})")
    lines.append(f"Where a work's document cannot be had at all, write why in literature/{FILE}, "
                 "with what stands in for it, and have the person who says so sign it: the "
                 "co-authors' checker pages are not written while a cited work has neither a "
                 "copy nor an exception.")  # fmt: skip
    return lines + tail


__all__ = [
    "MOST_PLACES",
    "Fetcher",
    "Place",
    "Places",
    "Wanted",
    "Work",
    "asked",
    "citation_pdf_url",
    "for_project",
    "has_full_text",
    "inverted_abstract",
    "jats_text",
    "page_titles",
    "still_wanted",
    "work_of",
    "works_of",
]
