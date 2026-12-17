"""`manuscript-guard lookup`: each cited reference's DOI and PMID asked of the registries
once, and what they said written down.

Which registries, and in what order:

* Crossref for a DOI, for the work's title, type, years, pages, and the notices that update
  it: retractions, corrections, expressions of concern, from the publisher and from the
  Retraction Watch data Crossref carries.
* OpenAlex for the same DOI, for its `is_retracted`.
* DataCite where Crossref does not know the DOI: datasets are registered there, not there.
* doi.org's handle API where neither knows it, for the other agencies (JaLC for Japanese
  papers, mEDRA, KISTI): whether the DOI is registered at all, and nothing more.
* PubMed's ESummary for a PMID, separately from the DOI, with the DOI PubMed holds for it,
  its publication types and its links to later works (an update, an erratum, a comment, an
  expression of concern, a retraction).
* For a DOI with no PMID, PubMed's ESearch for that DOI in its `[doi]` field: where it gives
  exactly one PMID and that PMID's record holds the DOI, its ESummary is kept apart
  (`pubmed_by_doi`), for the publication types and the links only, never to say whether
  the entry names the work. Where it gives none, or several, none is kept.
* For a reference with neither, a search by its title: PubMed, Crossref, and OpenAlex while
  its allowance lasts (`lookup/unidentified`).
* A key that is a work's DOI or PMID, `@doi:10.1038/nature12373`, `@pmid:31978945`, is asked
  for whether or not `references.bib` holds an entry under it, and its entry is written
  from the answer into the block of the file kept for written entries
  (`literature/written`). Its record is bound to the identifier, not to an entry. For a
  PMID key, the DOI PubMed gives the work is asked of Crossref and OpenAlex too, for the
  notices that update it.

Nothing here decides anything about the reference. G7 reads the record, offline.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.identifier_keys import looked_up, normal
from manuscript_guard.gates.identifiers import doi_of, pmid_of
from manuscript_guard.gates.searched import unsearchable
from manuscript_guard.literature import written as written_entries
from manuscript_guard.literature.bibfile import read_entries
from manuscript_guard.literature.lookups import (
    SCHEMA,
    answers_digest,
    entry_digest,
    identifier_digest,
    read_record,
    record_path,
    write_record,
)
from manuscript_guard.lookup import catalogues, sources
from manuscript_guard.lookup.http import (
    TIMEOUT_SECONDS,
    Request,
    Response,
    Transport,
    default_transport,
    user_agent,
    watched,
)

BIB_FILE = "references.bib"
#: Read from the environment only, so that no key is ever written into the project.
NCBI_KEY = "NCBI_API_KEY"
OPENALEX_KEY = "OPENALEX_API_KEY"
#: The contact address Crossref's polite pool and NCBI ask for, where paper.yaml has none.
CONTACT = "MANUSCRIPT_GUARD_CONTACT"
#: The longest wait a 429's `Retry-After` is obeyed for, once, before the answer is kept as
#: unresolvable.
MAX_WAIT_SECONDS = 30.0
#: The name Crossref's searches are paced under.
CROSSREF_LIST = "api.crossref.org/works"
#: Where paper.yaml says why a real work cited without an identifier is in no registry.
NOT_INDEXED = "not_indexed"


@dataclass(frozen=True)
class Services:
    """Where each registry is asked. The tests point every one at a loopback server."""

    crossref: str = "https://api.crossref.org/works/"
    openalex: str = "https://api.openalex.org/works/doi:"
    datacite: str = "https://api.datacite.org/dois/"
    doi_org: str = "https://doi.org/api/handles/"
    pubmed: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
    esearch: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    crossref_search: str = "https://api.crossref.org/works"
    openalex_search: str = "https://api.openalex.org/works"
    arxiv: str = "https://export.arxiv.org/api/query"
    open_library: str = "https://openlibrary.org/api/books"
    citoid: str = "https://en.wikipedia.org/api/rest_v1/data/citation/mediawiki/"


#: The services only a key `@arxiv:` or `@isbn:` asks. An audit plans a reference by its DOI or
#: PMID (`auditing/references`) and asks none of them, so the audit page's policy names none.
KEYS_ONLY = frozenset({"arxiv", "open_library", "citoid"})


@dataclass(frozen=True)
class Credentials:
    """What travels with a request and is never kept: the contact address and the keys."""

    contact: str | None = None
    ncbi_key: str | None = None
    openalex_key: str | None = None

    @classmethod
    def from_environment(cls, project: Project | None) -> Credentials:
        """From the environment, and from `lookup.contact` in `paper.yaml` where there is a
        project: `search` runs outside one too."""
        settings = (project.setting("lookup") if project is not None else None) or {}
        contact = os.environ.get(CONTACT, "").strip() or settings.get("contact")
        return cls(
            contact=contact or None,
            ncbi_key=os.environ.get(NCBI_KEY, "").strip() or None,
            openalex_key=os.environ.get(OPENALEX_KEY, "").strip() or None,
        )

    @property
    def secrets(self) -> tuple[str, ...]:
        """The values a record must not hold. One shorter than eight characters is no key
        a registry issues, and looked for it would be found in a page number."""
        values = (self.contact, self.ncbi_key, self.openalex_key)
        return tuple(s for s in values if s and len(s) >= 8)


@dataclass
class Pacer:
    """At most one request to a host in each `interval` seconds: NCBI allows three a second
    without a key, the others more, and none is asked faster than five. Crossref answers a
    search from another pool than a DOI, its list pool, at one a second
    (`x-rate-limit-limit: 1`, `x-api-pool: public-array`, 2026-10-20): a search is paced
    under its own name. arXiv asks a client of its API for one request every three
    seconds."""

    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    intervals: dict[str, float] = field(
        default_factory=lambda: {"eutils.ncbi.nlm.nih.gov": 0.34, CROSSREF_LIST: 1.0,
                                 "export.arxiv.org": 3.0}  # fmt: skip
    )
    default: float = 0.2
    _last: dict[str, float] = field(default_factory=dict)

    def wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            pause = self.intervals.get(host, self.default) - (self.clock() - last)
            if pause > 0:
                self.sleep(pause)
        self._last[host] = self.clock()


@dataclass(frozen=True)
class Planned:
    """One cited reference and what is to be done with it."""

    citekey: str
    doi: str | None = None
    pmid: str | None = None
    digest: str = ""
    #: Why it is not looked up, where it is not.
    skipped: str = ""
    #: Why it is looked up again, where it has a record.
    again: str = ""
    #: What it is searched by, where it has no identifier (`lookup/unidentified.Query`).
    query: Any = None
    #: A key that is the work's identifier, whose entry `lookup` writes (`literature/written`).
    written: bool = False
    arxiv: str | None = None
    isbn: str | None = None

    @property
    def identifiers(self) -> dict[str, str]:
        """What the record is looked up by, by kind."""
        kinds = (("doi", self.doi), ("pmid", self.pmid), ("arxiv", self.arxiv),
                 ("isbn", self.isbn))  # fmt: skip
        return {kind: value for kind, value in kinds if value}


def cited_keys(project: Project, *, whole: bool = False) -> list[str]:
    """Every citekey the manuscript cites, in order of first use, in its format. With
    `whole`, a LaTeX manuscript with a part its reader refuses raises `CitationsUnknown`
    (`text/reader.citation_uses`)."""
    from manuscript_guard.text.reader import citation_uses

    seen: dict[str, None] = {}
    for use in citation_uses(project, whole=whole):
        seen.setdefault(use.citekey, None)
    return list(seen)


#: Why a record of an older version is looked up again: what the versions after it keep.
OLDER = {
    "manuscript-guard/lookup/1": "it was looked up before the authors were kept",
    "manuscript-guard/lookup/2": "it was looked up before PubMed's links were kept",
    "manuscript-guard/lookup/3": "it was looked up before DataCite's creators and relations "
    "were kept",
}


def _stale(record: dict[str, Any] | None, planned: Planned) -> str:
    """Why a record no longer answers for the entry, or "" where it does."""
    if record is None:
        return "no record"
    if record["schema"] != SCHEMA:
        return OLDER.get(record["schema"], "it was written by another version of the tool")
    if record["entry_sha256"] != planned.digest:
        return "the entry changed since it was looked up"
    if record["identifiers"] != planned.identifiers:
        return "its identifiers changed"
    if any(s.get("status") == sources.UNRESOLVABLE for s in record["sources"].values()):
        return "an answer did not come last time"
    datacite = record["sources"].get("datacite") or {}
    if planned.arxiv and datacite.get("status") == sources.FOUND \
            and written_entries.unknown_version(planned.arxiv, datacite):  # fmt: skip
        return "DataCite did not know the version the key names"
    return ""


def plan(project: Project, *, again: bool = False, whole: bool = False) -> list[Planned]:
    """What `lookup` would do with each cited reference; `whole` as `cited_keys` takes it.
    Raises `literature.written.Broken` where the lines that hold the written entries in
    `references.bib` are not one pair."""
    from manuscript_guard.lookup import unidentified

    bib = project.path("literature") / BIB_FILE
    there = bib.is_file()
    entries = read_entries(bib) if there else {}
    raw = read_entries(bib, braces=True) if there else {}
    # A broken block is refused before anyone is asked: its entries would be read as the
    # author's, and their records bound to them.
    ours = written_entries.written_keys(project, strict=True)
    excused = (project.setting("lookup") or {}).get(NOT_INDEXED) or {}
    planned: list[Planned] = []
    files: dict[str, str] = {}
    for citekey in cited_keys(project, whole=whole):
        fields = entries.get(citekey)
        if held := _unreadable(citekey):
            # No entry can be written under it, and pandoc reads none of the author's.
            planned.append(Planned(citekey, skipped=f"pandoc cannot read a key holding "
                                   f"{held} in references.bib; cite it under a key of your own"))
            continue
        if fields is None and looked_up(citekey) is None:
            planned.append(Planned(citekey, skipped="not in references.bib"))
            continue
        clash = files.setdefault(record_path(project, citekey).name.casefold(), citekey)
        if clash != citekey:
            planned.append(
                Planned(
                    citekey,
                    skipped=f"its record would share a file with @{clash} on a system that "
                    "does not tell upper from lower case; rename one",
                )
            )
            continue
        if fields is None or citekey in ours:
            planned.append(_identified(project, citekey, again))
            continue
        doi, pmid = doi_of(fields), pmid_of(fields)
        query = None
        if not doi and not pmid:
            why_not = _unsearched(fields, excused.get(citekey))
            if why_not:
                planned.append(Planned(citekey, skipped=why_not))
                continue
            query = unidentified.query(fields, raw.get(citekey, {}))
        one = Planned(citekey, doi=doi, pmid=pmid, digest=entry_digest(fields), query=query)
        why = "looked up again, as asked" if again else _stale(read_record(project, citekey), one)
        planned.append(
            Planned(citekey, doi, pmid, one.digest, skipped="" if why else "up to date", again=why,
                    query=query)  # fmt: skip
        )
    return planned


def _identified(project: Project, citekey: str, again: bool) -> Planned:
    """The plan for a key that is a work's identifier, whose entry is written from its
    record: bound to the identifier, asked for again as any record is (`_stale`)."""
    key = looked_up(citekey)
    assert key is not None  # `plan` sends no other key here
    identifier = normal(key)
    one = Planned(citekey, digest=identifier_digest(key.kind, identifier), written=True,
                  **{key.kind: identifier})  # fmt: skip
    why = "looked up again, as asked" if again else _stale(read_record(project, citekey), one)
    return replace(one, skipped="" if why else "up to date", again=why)


def _unsearched(fields: dict[str, str], excuse: str | None) -> str:
    """Why an entry with no DOI and no PMID is not searched for, or "" where it is."""
    if fields.get("doi") or fields.get("pmid"):
        return "its identifier is malformed (G7 says how)"
    if excuse:
        return f"it has no DOI and no PMID, and paper.yaml says no registry has it: {excuse}"
    why = unsearchable(fields)
    return f"it has no DOI and no PMID, and {why}" if why else ""


def _asker(transport: Transport, pacer: Pacer, credentials: Credentials) -> sources.Ask:
    """A transport that waits its turn per host, sends the User-Agent, and obeys one 429's
    `Retry-After` when it is short; and that stops the run, before anything is answered,
    where it reaches no host (`http.watched`)."""
    transport = watched(transport)

    def ask(request: Request) -> Response:
        host = urlsplit(request.base).hostname or ""
        # Crossref's searches have a pool, and a pace, of their own.
        pool = CROSSREF_LIST if request.base.rstrip("/").endswith(CROSSREF_LIST) else host
        # The contact address is in the User-Agent only where a source puts it there.
        headers = {"User-Agent": user_agent(None), "Accept": "application/json",
                   **request.headers}  # fmt: skip
        sent = Request(request.base, request.params, request.secret, headers)
        pacer.wait(pool)
        response = transport(sent, TIMEOUT_SECONDS)
        if response.status == 429:
            wait = response.headers.get("Retry-After", "")
            if wait.isdigit() and int(wait) <= MAX_WAIT_SECONDS:
                pacer.sleep(float(wait))
                pacer.wait(pool)
                response = transport(sent, TIMEOUT_SECONDS)
        return response

    return ask


def look_up(
    planned: Planned,
    ask: sources.Ask,
    services: Services,
    credentials: Credentials,
    today: date,
    allowance: Any = None,
    *,
    by_doi: bool = True,
) -> dict[str, Any]:
    """The record for one reference: each registry asked in turn, or, for one with no
    identifier, each searched for its title. `by_doi` asks PubMed for the PMID of a DOI
    with none; `audit` leaves it out, and asks what it always asked."""
    from manuscript_guard.lookup import unidentified

    found: dict[str, Any] = {}
    if planned.doi:
        doi = planned.doi
        found["crossref"] = sources.crossref(doi, ask, services.crossref, credentials.contact)
        found["openalex"] = sources.openalex(
            doi, ask, services.openalex, credentials.openalex_key
        )
        if found["crossref"]["status"] != sources.FOUND:
            found["datacite"] = sources.datacite(doi, ask, services.datacite)
            if found["datacite"]["status"] != sources.FOUND:
                found["doi_org"] = sources.doi_org(doi, ask, services.doi_org)
    if planned.pmid:
        found["pubmed"] = sources.pubmed(
            planned.pmid, ask, services.pubmed, credentials.contact, credentials.ncbi_key
        )
        given = found["pubmed"].get("doi") if found["pubmed"]["status"] == sources.FOUND else None
        if planned.written and not planned.doi and given:
            # The entry is written from PubMed's answer and carries this DOI: the notices
            # that update the work are Crossref's and OpenAlex's.
            found["crossref"] = sources.crossref(given, ask, services.crossref,
                                                 credentials.contact)  # fmt: skip
            found["openalex"] = sources.openalex(given, ask, services.openalex,
                                                 credentials.openalex_key)  # fmt: skip
    elif planned.doi and by_doi:
        found["pubmed_by_doi"] = pubmed_by_doi(planned.doi, ask, services, credentials)
    if planned.arxiv:
        found.update(_arxiv(planned.arxiv, ask, services))
    if planned.isbn:
        found["open_library"] = catalogues.open_library(planned.isbn, ask, services.open_library)
        found["citoid"] = catalogues.citoid(planned.isbn, ask, services.citoid)
    if planned.query is not None:
        where = unidentified.Where(
            esearch=services.esearch, esummary=services.pubmed,
            crossref=services.crossref_search, openalex=services.openalex_search,
            credentials=credentials, allowance=allowance or unidentified.Allowance(),
        )  # fmt: skip
        found = unidentified.look_up(planned.query, ask, where)
    record = {
        "schema": SCHEMA,
        "citekey": planned.citekey,
        "looked_up_on": today.isoformat(),
        "entry_sha256": planned.digest,
        "identifiers": planned.identifiers,
        "sources": found,
    }
    return {**record, "answers_sha256": answers_digest(record)}


def _arxiv(identifier: str, ask: sources.Ask, services: Services) -> dict[str, Any]:
    """DataCite's record of the DOI arXiv registers for the preprint, without the version;
    and arXiv's own answer where DataCite does not know it yet."""
    doi = f"10.48550/arxiv.{catalogues.without_version(identifier)}"
    found = {"datacite": sources.datacite(doi, ask, services.datacite)}
    if found["datacite"]["status"] == sources.ABSENT:
        found["arxiv"] = catalogues.arxiv(identifier, ask, services.arxiv)
    return found


def pubmed_by_doi(
    doi: str, ask: sources.Ask, services: Services, credentials: Credentials
) -> dict[str, Any]:
    """The PMID PubMed gives a DOI, with its ESummary, or why none is kept. One exact
    ESearch, `"<doi>"[doi]`, then the ESummary of what it found. Kept only where it gives
    exactly one PMID and that PMID's record holds the DOI asked: no PMID is `absent`;
    several, or one whose record holds another DOI or none, is `refused`, since keeping one
    of them would be a guess."""
    from manuscript_guard.lookup import search

    if '"' in doi:
        return {"status": sources.REFUSED,
                "why": "the DOI holds a quotation mark, which an exact search cannot hold"}
    request = search._eutils(services.esearch, {"term": f'"{doi}"[doi]', "retmax": "2"},
                             credentials)  # fmt: skip
    read = search.esearch(request, ask)
    if isinstance(read, search.Answer):
        return sources.unresolvable(read.why or sources.SHAPE)
    ids, count, dropped = read
    if dropped:
        return {"status": sources.REFUSED, "count": count,
                "why": "PubMed did not search for the whole DOI"}  # fmt: skip
    if not ids:
        return {"status": sources.ABSENT, "count": count}
    if count != 1 or len(ids) != 1:
        return {"status": sources.REFUSED, "count": count,
                "why": f"PubMed gives {count} PMIDs for the DOI, and none is kept"}
    pmid = ids[0]
    said = sources.pubmed(pmid, ask, services.pubmed, credentials.contact,
                          credentials.ncbi_key)  # fmt: skip
    if said["status"] == sources.UNRESOLVABLE:
        return said
    if said["status"] != sources.FOUND or len(pmid) > 9:
        return {"status": sources.REFUSED, "count": count,
                "why": f"PubMed's search gives PMID {pmid}, which its summary does not hold"}
    if said.get("doi") != doi:
        held = f"the DOI {said['doi']}" if said.get("doi") else "no DOI"
        return {"status": sources.REFUSED, "count": count,
                "why": f"PubMed's search gives PMID {pmid}, whose record holds {held}"}
    return {"status": sources.FOUND, "pmid": pmid, "count": count,
            **{k: v for k, v in said.items() if k != "status"}}  # fmt: skip


def run(
    project: Project,
    planned: list[Planned],
    *,
    transport: Transport | None = None,
    services: Services | None = None,
    credentials: Credentials | None = None,
    pacer: Pacer | None = None,
    today: date | None = None,
    said: Callable[[str], None] = print,
) -> list[tuple[Planned, dict[str, Any], Path]]:
    """Look up each planned reference that is due, write its record, and say what came."""
    from manuscript_guard.lookup import unidentified

    services = services or Services()
    credentials = credentials or Credentials()
    allowance = unidentified.Allowance()
    ask = unidentified.listening(
        _asker(transport or default_transport, pacer or Pacer(), credentials),
        allowance, urlsplit(services.openalex_search).hostname or "",
    )  # fmt: skip
    written = []
    for one in planned:
        if one.skipped:
            continue
        record = look_up(one, ask, services, credentials, today or date.today(), allowance)
        _never_kept(record, credentials)
        path = write_record(project, record)
        said(f"@{one.citekey}: " + summary(record))
        written.append((one, record, path))
    write_entries(project, planned, said)
    return written


def write_entries(project: Project, planned: list[Planned], said: Callable[[str], None]) -> None:
    """Write the block of `references.bib` the records of the planned identifier keys write,
    where the file holds another, and say what could not be written. Raises
    `literature.written.Broken` where the file's block is broken, and writes nothing."""
    keys = [one.citekey for one in planned if one.written]
    if not keys and not written_entries.written_keys(project):
        return
    if written_entries.refresh(project, [one.citekey for one in planned]):
        said(f"wrote the entries of {len(keys)} key(s) cited by their identifier into "
             "literature/references.bib")  # fmt: skip
    for citekey in keys:
        record = written_entries.record_of(project, citekey)
        entry = written_entries.entry(citekey, record) if record is not None else None
        if isinstance(entry, written_entries.Unwritten):
            said(f"@{citekey}: no entry written: {entry.why}")


def _never_kept(record: dict[str, Any], credentials: Credentials) -> None:
    """A key or the contact address in a record is refused before it is written. Nothing
    puts one there; this holds that true of whatever is added later."""
    text = repr(record)
    if any(secret in text for secret in credentials.secrets):
        raise RuntimeError("a lookup record would have held a key or the contact address")


def summary(record: dict[str, Any]) -> str:
    """One line: what each registry answered."""
    names = {
        "crossref": "Crossref",
        "openalex": "OpenAlex",
        "datacite": "DataCite",
        "doi_org": "doi.org",
        "pubmed": "PubMed",
        "pubmed_by_doi": "PubMed by the DOI",
        "pubmed_search": "PubMed",
        "crossref_search": "Crossref",
        "openalex_search": "OpenAlex",
        "arxiv": "arXiv",
        "open_library": "Open Library",
        "citoid": "Citoid",
    }
    parts = []
    for name, answer in record["sources"].items():
        said = answer["status"]
        if said == sources.UNRESOLVABLE:
            said += f" ({answer['why']})"
        elif name.endswith("_search"):
            alike = len(answer.get("candidates", []))
            said = f"{alike} work(s) of a like title" if said == sources.FOUND else "none"
        elif name == "openalex" and answer.get("is_retracted"):
            said += ", retracted"
        elif name == "pubmed_by_doi":
            said = {sources.FOUND: f"PMID {answer.get('pmid')}", sources.ABSENT: "no PMID",
                    sources.REFUSED: f"none kept ({answer.get('why')})"}[said]  # fmt: skip
        parts.append(f"{names[name]} {said}")
    searched = "searched by its title: " if not record["identifiers"] else ""
    return searched + "; ".join(parts)


def _unreadable(citekey: str) -> str:
    """The characters of a well-formed identifier key pandoc cannot read in a `.bib` key, each
    in quotation marks; "" for any other key (`identifier_keys.unreadable`)."""
    from manuscript_guard.gates.identifier_keys import identifier_key, malformed, unreadable

    key = identifier_key(citekey)
    if key is None or malformed(key) is not None:
        return ""
    return " and ".join(f'"{each}"' for each in unreadable(key))


__all__ = [
    "CONTACT",
    "NOT_INDEXED",
    "NCBI_KEY",
    "OPENALEX_KEY",
    "Credentials",
    "Pacer",
    "Planned",
    "Services",
    "cited_keys",
    "look_up",
    "plan",
    "pubmed_by_doi",
    "run",
    "summary",
    "write_entries",
]
