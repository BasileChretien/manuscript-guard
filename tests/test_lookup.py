"""`lookup`: each cited DOI and PMID asked of the registries once, and the answer kept.

No test opens a connection to a registry. Most answer from a table; the real transport is run
against a server on a loopback port that stands in for all five. The answers are written
here in the shapes the services document, with fictional works.
"""

from __future__ import annotations

import ast
import contextlib
import json
import shutil
import socket
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import yaml
from conftest import before_the_example_cited_a_doi

from manuscript_guard.cli import main
from manuscript_guard.contracts.project import load_project
from manuscript_guard.literature.lookups import (
    SCHEMA,
    entry_digest,
    file_name,
    read_record,
    record_path,
)
from manuscript_guard.lookup import run as lookup
from manuscript_guard.lookup import sources
from manuscript_guard.lookup.http import (
    NETWORK_OFF,
    NOT_ASKED,
    NoAnswer,
    NotReached,
    OfflineError,
    Request,
    Response,
    Watch,
    default_transport,
    watched,
)

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "example"
TODAY = date(2026, 10, 15)
CONTACT = "author@example.org"
NCBI = "ncbi-key-0123456789abcdefSECRET"
OPENALEX = "openalex-key-0123456789SECRET"

DOI = "10.5555/fictional.2021.001"
PMID = "31000001"


def _json(status: int, data: object, headers: dict | None = None) -> Response:
    return Response(status, headers or {}, json.dumps(data).encode())


def _esearch(*ids: str) -> Response:
    return _json(200, {"header": {"type": "esearch"}, "esearchresult": {
        "count": str(len(ids)), "retmax": str(len(ids)), "retstart": "0", "idlist": list(ids)}})


def _crossref_work(doi: str = DOI, **extra) -> dict:
    return {
        "status": "ok",
        "message-type": "work",
        "message": {
            "DOI": doi,
            "type": "journal-article",
            "title": ["Hepatic injury in a fictional cohort"],
            "container-title": ["Journal of Examples"],
            "issued": {"date-parts": [[2021, 3]]},
            "published-print": {"date-parts": [[2021, 4, 1]]},
            "published-online": {"date-parts": [[2021, 3, 2]]},
            "volume": "12",
            "page": "101-109",
            **extra,
        },
    }


_OPENALEX = {"id": "https://openalex.org/W1", "is_retracted": False, "title": "Hepatic injury",
             "type": "article", "publication_year": 2021}  # fmt: skip
_DATACITE = {"data": {"attributes": {"titles": [{"title": "A fictional dataset"}],
             "types": {"resourceTypeGeneral": "Dataset"}, "publicationYear": 2020}}}  # fmt: skip
_PUBMED = {
    "header": {"type": "esummary"},
    "result": {
        "uids": [PMID],
        PMID: {
            "uid": PMID,
            "title": "Hepatic injury in a fictional cohort.",
            "sortpubdate": "2021/04/01 00:00",
            "pubtype": ["Journal Article"],
            "articleids": [{"idtype": "pubmed", "value": PMID}, {"idtype": "doi", "value": DOI}],
            "volume": "12",
            "pages": "101-9",
        },
    },
}


class Table:
    """A transport that answers from a function of the path, and keeps what it was sent."""

    def __init__(self, answer) -> None:
        self.answer = answer
        self.sent: list[Request] = []

    def __call__(self, request: Request, timeout: float) -> Response:
        self.sent.append(request)
        return self.answer(urlsplit(request.base).path, request)


def _registries(crossref=None, openalex=None, datacite=None, doi_org=None, pubmed=None,
                esearch=None):
    """Answers by service; each default is the work found, and PubMed finds no PMID for a
    DOI it is asked about."""
    defaults = {
        "crossref": crossref or _json(200, _crossref_work()),
        "openalex": openalex or _json(200, _OPENALEX),
        "datacite": datacite or _json(404, {"errors": [{"status": "404"}]}),
        "doi_org": doi_org or _json(200, {"responseCode": 1, "handle": DOI, "values": []}),
        "pubmed": pubmed or _json(200, _PUBMED),
        "esearch": esearch or _esearch(),
    }

    def answer(path: str, request: Request) -> Response:
        name = path.strip("/").split("/")[0]
        return defaults[name]

    return Table(answer)


SERVICES = lookup.Services(
    crossref="https://registry.test/crossref/",
    openalex="https://registry.test/openalex/doi:",
    datacite="https://registry.test/datacite/",
    doi_org="https://registry.test/doi_org/",
    pubmed="https://registry.test/pubmed/esummary.fcgi",
    esearch="https://registry.test/esearch/esearch.fcgi",
    crossref_search="https://registry.test/crossref_search",
    openalex_search="https://registry.test/openalex_search",
)


def _ask(table: Table):
    return lambda request: table(request, 1.0)


# ------------------------------------------------------------------- what each one answers


def test_a_value_the_record_cannot_hold_is_not_kept() -> None:
    """Round 1 of #253: an empty publication type, a notice of no kind, a year of five
    digits. Kept, they made `lookup` stop on a record its schema refuses."""
    pubmed = {**_PUBMED["result"][PMID], "pubtype": ["", "Journal Article", " "]}
    answer = _json(200, {"header": {}, "result": {"uids": [PMID], PMID: pubmed}})
    found = sources.pubmed(PMID, _ask(_registries(pubmed=answer)), SERVICES.pubmed, None, None)
    assert found["pubtypes"] == ["Journal Article"]
    notices = [{"type": " ", "DOI": "10.5/a"},
               {"type": "retraction", "updated": {"date-parts": [[20231]]}}]  # fmt: skip
    work = _crossref_work(**{"updated-by": notices})
    ask = _ask(_registries(crossref=_json(200, work)))
    found = sources.crossref(DOI, ask, SERVICES.crossref, None)
    assert found["updated_by"] == [{"type": "retraction"}]


def test_a_work_crossref_knows_is_read_with_its_years_and_pages() -> None:
    found = sources.crossref(DOI, _ask(_registries()), SERVICES.crossref, None)
    assert found["status"] == sources.FOUND
    assert found["title"] == "Hepatic injury in a fictional cohort"
    assert found["years"] == {"print": 2021, "online": 2021, "issued": 2021}
    assert (found["volume"], found["page"]) == ("12", "101-109")


def test_a_retraction_is_read_from_updated_by_whoever_files_it() -> None:
    """Crossmark writes `expression_of_concern`, the Retraction Watch data
    `expression-of-concern`: the record has one kind for both."""
    notices = [
        {"DOI": "10.5555/NOTICE.1", "type": "retraction", "source": "retraction-watch",
         "updated": {"date-parts": [[2023, 2, 6]]}, "record-id": 1},
        {"DOI": "10.5555/notice.2", "type": "expression-of-concern", "source": "publisher",
         "updated": {"date-parts": [[2022, 5]]}},
    ]  # fmt: skip
    table = _registries(crossref=_json(200, _crossref_work(**{"updated-by": notices})))
    found = sources.crossref(DOI, _ask(table), SERVICES.crossref, None)
    assert found["updated_by"] == [
        {"type": "retraction", "doi": "10.5555/notice.1", "date": "2023-02-06",
         "source": "retraction-watch"},
        {"type": "expression_of_concern", "doi": "10.5555/notice.2", "date": "2022-05",
         "source": "publisher"},
    ]  # fmt: skip


def test_a_notice_is_read_from_update_to_and_a_preprint_from_its_relation() -> None:
    notice = _crossref_work(
        **{"update-to": [{"DOI": DOI, "type": "retraction", "updated": {"date-parts": [[2023]]}}]}
    )
    ask = _ask(_registries(crossref=_json(200, notice)))
    found = sources.crossref(DOI, ask, SERVICES.crossref, None)
    assert found["update_to"] == [{"type": "retraction", "doi": DOI, "date": "2023"}]
    preprint = _crossref_work(
        type="posted-content",
        subtype="preprint",
        posted={"date-parts": [[2020, 9, 1]]},
        relation={"is-preprint-of": [{"id-type": "doi", "id": "10.5555/Published"}]},
    )
    ask = _ask(_registries(crossref=_json(200, preprint)))
    found = sources.crossref(DOI, ask, SERVICES.crossref, None)
    assert (found["type"], found["subtype"]) == ("posted-content", "preprint")
    assert found["preprint_of"] == ["10.5555/published"]
    assert found["years"]["posted"] == 2020


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (Response(404, {}, b"Resource not found."), sources.ABSENT),
        (Response(429, {}, b""), sources.UNRESOLVABLE),
        (Response(500, {}, b""), sources.UNRESOLVABLE),
        (Response(301, {"Location": "https://elsewhere.test/"}, b""), sources.UNRESOLVABLE),
        # A 200 is not a work: an error in the body, another kind of message, no JSON.
        (_json(200, {"status": "failed", "message": "boom"}), sources.UNRESOLVABLE),
        (_json(200, {"status": "ok", "message-type": "work-list", "message": {}}),
         sources.UNRESOLVABLE),
        (Response(200, {}, b"<html>busy</html>"), sources.UNRESOLVABLE),
    ],
)  # fmt: skip
def test_only_crossref_s_documented_answers_are_found_or_absent(answer, status) -> None:
    found = sources.crossref(DOI, _ask(_registries(crossref=answer)), SERVICES.crossref, None)
    assert found["status"] == status
    if status == sources.UNRESOLVABLE:
        assert found["why"] and "registry.test" not in found["why"]


def test_a_transport_that_gets_no_answer_is_unresolvable() -> None:
    def broken(request: Request, timeout: float) -> Response:
        raise NoAnswer("no answer within 30 s")

    found = sources.crossref(DOI, lambda r: broken(r, 1.0), SERVICES.crossref, None)
    assert found == {"status": sources.UNRESOLVABLE, "why": "no answer within 30 s"}


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_json(200, {**_OPENALEX, "is_retracted": True}), sources.FOUND),
        (Response(404, {}, b""), sources.ABSENT),
        (_json(200, {"id": "https://openalex.org/W1"}), sources.UNRESOLVABLE),
        (_json(200, {"error": "Invalid query", "message": "x"}), sources.UNRESOLVABLE),
        (Response(429, {}, b""), sources.UNRESOLVABLE),
    ],
)
def test_openalex_says_retracted_only_in_its_own_shape(answer, status) -> None:
    found = sources.openalex(DOI, _ask(_registries(openalex=answer)), SERVICES.openalex, None)
    assert found["status"] == status
    if status == sources.FOUND:
        assert found["is_retracted"] is True


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_json(200, _DATACITE), sources.FOUND),
        (_json(404, {"errors": [{"status": "404"}]}), sources.ABSENT),
        (_json(200, {"data": []}), sources.UNRESOLVABLE),
    ],
)
def test_datacite_answers_for_a_dataset(answer, status) -> None:
    found = sources.datacite(DOI, _ask(_registries(datacite=answer)), SERVICES.datacite)
    assert found["status"] == status
    if status == sources.FOUND:
        assert (found["title"], found["type"], found["year"]) == (
            "A fictional dataset", "Dataset", 2020
        )  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_json(200, {"responseCode": 1, "handle": DOI, "values": []}), sources.FOUND),
        (_json(200, {"responseCode": 200, "handle": DOI}), sources.FOUND),
        (_json(404, {"responseCode": 100, "handle": DOI}), sources.ABSENT),
        # A 404 that is not the handle server's "not found" is not proof of anything.
        (Response(404, {}, b"<html>not here</html>"), sources.UNRESOLVABLE),
        (_json(500, {"responseCode": 2, "handle": DOI}), sources.UNRESOLVABLE),
        (_json(200, {"responseCode": 2, "handle": DOI}), sources.UNRESOLVABLE),
    ],
)
def test_doi_org_says_registered_or_not_only_by_its_response_code(answer, status) -> None:
    found = sources.doi_org(DOI, _ask(_registries(doi_org=answer)), SERVICES.doi_org)
    assert found["status"] == status


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_json(200, _PUBMED), sources.FOUND),
        (_json(200, {"header": {}, "result": {"uids": [PMID], PMID: {
            "uid": PMID, "error": "cannot get document summary"}}}), sources.ABSENT),
        # E-utilities answers an error with a 200.
        (_json(200, {"error": "API key invalid", "api-key": "x"}), sources.UNRESOLVABLE),
        (_json(200, {"header": {}, "result": {"uids": []}}), sources.UNRESOLVABLE),
        (Response(429, {}, b""), sources.UNRESOLVABLE),
    ],
)  # fmt: skip
def test_pubmed_is_found_or_absent_only_in_its_own_shape(answer, status) -> None:
    found = sources.pubmed(PMID, _ask(_registries(pubmed=answer)), SERVICES.pubmed, None, None)
    assert found["status"] == status
    if status == sources.FOUND:
        assert (found["doi"], found["year"], found["pubtypes"]) == (DOI, 2021, ["Journal Article"])


def _linked(*references) -> Response:
    item = {**_PUBMED["result"][PMID], "references": list(references)}
    return _json(200, {"header": {}, "result": {"uids": [PMID], PMID: item}})


def test_pubmed_s_links_to_later_works_are_kept() -> None:
    """ESummary's `references`, in the shape read live on 2026-11-04 (a PMID as a number):
    the five links from the work to a later one are kept, in PubMed's order; a link from a
    comment or a notice back to the work it is about is not."""
    references = [
        {"refsource": "J Ex. 2023;1:1. doi: 10.5555/u.", "reftype": "Update in",
         "pmid": 36000001, "note": ""},
        {"refsource": "J Ex. 2022;1:2.", "reftype": "Erratum in", "pmid": "36000002"},
        {"refsource": "J Ex. 2022;1:3.", "reftype": "Comment in", "pmid": 36000003},
        {"refsource": "J Ex. 2022;1:4.", "reftype": "Expression of concern in"},
        {"refsource": "J Ex. 2024;1:5.", "reftype": "retraction in", "pmid": 36000005},
        {"refsource": "J Ex. 2019;1:6.", "reftype": "Comment on", "pmid": 30000006},
        {"refsource": "J Ex. 2019;1:7.", "reftype": "Erratum for", "pmid": 30000007},
        {"reftype": "Update in", "pmid": 12345678901},
        "not a link",
    ]  # fmt: skip
    found = sources.pubmed(PMID, _ask(_registries(pubmed=_linked(*references))),
                           SERVICES.pubmed, None, None)  # fmt: skip
    assert found["links"] == [
        {"type": "Update in", "pmid": "36000001", "reference": "J Ex. 2023;1:1. doi: 10.5555/u."},
        {"type": "Erratum in", "pmid": "36000002", "reference": "J Ex. 2022;1:2."},
        {"type": "Comment in", "pmid": "36000003", "reference": "J Ex. 2022;1:3."},
        {"type": "Expression of concern in", "reference": "J Ex. 2022;1:4."},
        {"type": "Retraction in", "pmid": "36000005", "reference": "J Ex. 2024;1:5."},
        # A PMID of ten digits or more is none the record can hold; the link stays.
        {"type": "Update in"},
    ]  # fmt: skip


def test_search_and_lookup_read_pubmed_s_links_with_one_parser() -> None:
    """`search` reads its retraction, its concern and its later versions through
    `sources.links`, so the two cannot drift apart."""
    import inspect

    from manuscript_guard.lookup import search

    body = inspect.getsource(search._pubmed_hit)
    assert "sources.links(item)" in body and "reftype" not in body


def test_crossref_s_dates_are_kept_as_far_as_it_gives_them() -> None:
    """Basile's design of 2026-11-04: dates are compared later at the finest precision
    both sides have, so a month or a day that is not one ends the date."""
    work = _crossref_work(posted={"date-parts": [[2020, 13, 1]]},
                          issued={"date-parts": [[2021]]})  # fmt: skip
    found = sources.crossref(DOI, _ask(_registries(crossref=_json(200, work))),
                             SERVICES.crossref, None)  # fmt: skip
    assert found["dates"] == {"print": "2021-04-01", "online": "2021-03-02", "issued": "2021",
                              "posted": "2020"}  # fmt: skip
    assert found["years"] == {"print": 2021, "online": 2021, "issued": 2021, "posted": 2020}


def _by_doi(esearch: Response, pubmed: Response | None = None):
    table = _registries(esearch=esearch, pubmed=pubmed)
    found = lookup.pubmed_by_doi(DOI, _ask(table), SERVICES, lookup.Credentials())
    return found, table


def test_pubmed_s_pmid_for_a_doi_is_kept_where_it_gives_one_that_holds_the_doi() -> None:
    found, table = _by_doi(_esearch(PMID))
    assert found["status"] == sources.FOUND and found["pmid"] == PMID and found["count"] == 1
    assert found["pubtypes"] == ["Journal Article"] and found["doi"] == DOI
    term = table.sent[0].params["term"]
    assert term == f'"{DOI}"[doi]', "one exact search, in PubMed's DOI field"


def _summary_with(**fields) -> Response:
    item = {**_PUBMED["result"][PMID], **fields}
    return _json(200, {"header": {}, "result": {"uids": [PMID], PMID: item}})


@pytest.mark.parametrize(
    ("esearch", "pubmed", "status", "why"),
    [
        (_esearch(), None, sources.ABSENT, None),
        # Several PMIDs for one DOI: keeping one would be a guess.
        (_esearch(PMID, "31000002"), None, sources.REFUSED, "PubMed gives 2 PMIDs"),
        # One PMID whose record holds another DOI, or none.
        (_esearch(PMID), _summary_with(articleids=[{"idtype": "doi", "value": "10.5/x"}]),
         sources.REFUSED, "whose record holds the DOI 10.5/x"),
        (_esearch(PMID), _summary_with(articleids=[]), sources.REFUSED,
         "whose record holds no DOI"),
        (_esearch(PMID), _json(200, {"header": {}, "result": {"uids": [PMID], PMID: {
            "uid": PMID, "error": "cannot get document summary"}}}),
         sources.REFUSED, "which its summary does not hold"),
        (Response(429, {}, b""), None, sources.UNRESOLVABLE, "throttled"),
        (_json(200, {"esearchresult": {"ERROR": "Empty Term"}}), None, sources.UNRESOLVABLE,
         "error"),
    ],
)  # fmt: skip
def test_pubmed_s_pmid_for_a_doi_is_refused_rather_than_guessed(
    esearch, pubmed, status, why
) -> None:
    found, _table = _by_doi(esearch, pubmed)
    assert found["status"] == status
    assert "pmid" not in found and "pubtypes" not in found
    if why:
        assert why in found["why"]


def test_a_doi_s_pmid_is_kept_in_a_block_of_its_own(project: Path) -> None:
    _run(project, _registries(esearch=_esearch(PMID), pubmed=_linked(
        {"refsource": "J Ex. 2022;1:2.", "reftype": "Erratum in", "pmid": 36000002})))
    # The example's second reference has a DOI and no PMID; PubMed's record of the PMID
    # it gives holds that DOI.
    record = read_record(_loaded(project), "fictionalClassSignal2019")
    by_doi = record["sources"]["pubmed_by_doi"]
    assert by_doi["status"] == sources.REFUSED, "the table's record holds the other DOI"
    hepatic = read_record(_loaded(project), "fictionalHepaticCohort2021")
    assert "pubmed_by_doi" not in hepatic["sources"], "an entry with a PMID is not asked"
    other = "10.5555/fictional.2019.002"
    erratum = {"refsource": "J Ex. 2022;1:2.", "reftype": "Erratum in", "pmid": 36000002}
    summary = _summary_with(articleids=[{"idtype": "doi", "value": other}],
                            references=[erratum])  # fmt: skip
    _run(project, _registries(esearch=_esearch(PMID), pubmed=summary), again=True)
    record = read_record(_loaded(project), "fictionalClassSignal2019")
    by_doi = record["sources"]["pubmed_by_doi"]
    assert by_doi["pmid"] == PMID and by_doi["links"][0]["type"] == "Erratum in"
    assert record["identifiers"] == {"doi": other}


def test_a_doi_with_a_quotation_mark_is_not_searched_for() -> None:
    table = _registries()
    found = lookup.pubmed_by_doi('10.5555/a"b', _ask(table), SERVICES, lookup.Credentials())
    assert found["status"] == sources.REFUSED and table.sent == []


# ------------------------------------------------------------------------- the project


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The example, its first reference given a DOI and a PMID, its second a DOI, and its
    work cited by its DOI taken out with its record."""
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".git"))
    before_the_example_cited_a_doi(root)
    _identify(root, "fictionalHepaticCohort2021", doi=f"https://doi.org/{DOI.upper()}", pmid=PMID)
    _identify(root, "fictionalClassSignal2019", doi="10.5555/fictional.2019.002")
    return root


def _identify(root: Path, key: str, **fields: str) -> None:
    bib = root / "literature" / "references.bib"
    text = bib.read_text(encoding="utf-8")
    opening = f"@article{{{key},\n"
    added = "".join(f"  {name} = {{{value}}},\n" for name, value in fields.items())
    assert text.count(opening) == 1
    bib.write_text(text.replace(opening, opening + added), encoding="utf-8")


def _loaded(root: Path):
    return load_project(root)[0]


def _run(root: Path, table: Table, *, again: bool = False, credentials=None) -> list:
    project = _loaded(root)
    return lookup.run(
        project,
        lookup.plan(project, again=again),
        transport=table,
        services=SERVICES,
        credentials=credentials or lookup.Credentials(),
        pacer=lookup.Pacer(sleep=lambda s: None),
        today=TODAY,
        said=lambda line: None,
    )


def test_each_cited_reference_is_looked_up_and_its_record_written(project: Path) -> None:
    written = _run(project, _registries())
    assert [one.citekey for one, _r, _p in written] == [
        "fictionalHepaticCohort2021", "fictionalClassSignal2019"
    ]  # fmt: skip
    record = read_record(_loaded(project), "fictionalHepaticCohort2021")
    assert record["identifiers"] == {"doi": DOI, "pmid": PMID}
    assert record["looked_up_on"] == "2026-10-15"
    assert set(record["sources"]) == {"crossref", "openalex", "pubmed"}
    assert record["sources"]["pubmed"]["doi"] == DOI
    # A DOI with no PMID: PubMed is asked for the DOI's.
    record = read_record(_loaded(project), "fictionalClassSignal2019")
    assert set(record["sources"]) == {"crossref", "openalex", "pubmed_by_doi"}
    assert record["sources"]["pubmed_by_doi"] == {"status": sources.ABSENT, "count": 0}


def test_datacite_is_asked_only_where_crossref_does_not_know_the_doi(project: Path) -> None:
    """A dataset's DOI: Crossref answers 404, DataCite knows it, doi.org is not asked."""
    table = _registries(crossref=Response(404, {}, b"Resource not found."),
                        datacite=_json(200, _DATACITE))  # fmt: skip
    _run(project, table)
    record = read_record(_loaded(project), "fictionalClassSignal2019")
    assert record["sources"]["crossref"]["status"] == sources.ABSENT
    assert record["sources"]["datacite"]["status"] == sources.FOUND
    assert "doi_org" not in record["sources"]
    asked = [urlsplit(r.base).path.split("/")[1] for r in table.sent]
    assert "doi_org" not in asked


def test_doi_org_is_asked_where_neither_crossref_nor_datacite_knows_it(project: Path) -> None:
    table = _registries(crossref=Response(404, {}, b""))
    _run(project, table)
    record = read_record(_loaded(project), "fictionalClassSignal2019")
    assert record["sources"]["datacite"]["status"] == sources.ABSENT
    assert record["sources"]["doi_org"]["status"] == sources.FOUND


def test_a_record_that_answers_for_its_entry_is_not_looked_up_again(project: Path) -> None:
    _run(project, _registries())
    table = _registries()
    assert _run(project, table) == [] and table.sent == []
    assert {p.skipped for p in lookup.plan(_loaded(project))} == {"up to date"}
    assert len(_run(project, table, again=True)) == 2


def test_an_entry_changed_since_its_lookup_is_looked_up_again(project: Path) -> None:
    _run(project, _registries())
    _identify(project, "fictionalClassSignal2019", number="3")
    planned = {p.citekey: p for p in lookup.plan(_loaded(project))}
    assert planned["fictionalClassSignal2019"].again == "the entry changed since it was looked up"
    assert planned["fictionalHepaticCohort2021"].skipped == "up to date"


def test_an_answer_that_did_not_come_is_asked_for_again(project: Path) -> None:
    _run(project, _registries(openalex=Response(429, {}, b"")))
    planned = lookup.plan(_loaded(project))
    assert {p.again for p in planned} == {"an answer did not come last time"}


def test_a_short_retry_after_is_obeyed_once(project: Path) -> None:
    answers = [Response(429, {"Retry-After": "2"}, b""), _json(200, _crossref_work())]
    waited: list[float] = []

    def answer(path: str, request: Request) -> Response:
        if path.startswith("/crossref/") and answers:
            return answers.pop(0)
        return _registries().answer(path, request)

    project_ = _loaded(project)
    lookup.run(
        project_,
        lookup.plan(project_)[:1],
        transport=Table(answer),
        services=SERVICES,
        pacer=lookup.Pacer(sleep=waited.append),
        today=TODAY,
        said=lambda line: None,
    )
    record = read_record(project_, "fictionalHepaticCohort2021")
    assert record["sources"]["crossref"]["status"] == sources.FOUND
    assert 2.0 in waited


def test_what_is_not_looked_up_says_why(project: Path) -> None:
    """The example says in paper.yaml that its two references are in no registry."""
    bib = project / "literature" / "references.bib"
    text = bib.read_text(encoding="utf-8")
    bib.write_text(
        text.replace(f"https://doi.org/{DOI.upper()}", "1016/no-prefix").replace(
            f"  pmid = {{{PMID}}},\n", ""
        ).replace("  doi = {10.5555/fictional.2019.002},\n", ""),
        encoding="utf-8",
    )
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\nSee [@nowhere2020].\n", "utf-8")
    planned = {p.citekey: p.skipped for p in lookup.plan(_loaded(project))}
    assert planned == {
        "fictionalHepaticCohort2021": "its identifier is malformed (G7 says how)",
        "fictionalClassSignal2019": "it has no DOI and no PMID, and paper.yaml says no registry "
        "has it: invented for this worked example; no registry has it",
        "nowhere2020": "not in references.bib",
    }


def test_a_citekey_is_a_file_name_on_every_system() -> None:
    assert file_name("smith:2020/a") == "smith%3a2020%2fa.yaml"
    assert file_name("Smith_2020-b.x") == "Smith_2020-b.x.yaml"


def test_two_citekeys_one_file_where_case_is_not_told_apart(project: Path) -> None:
    bib = project / "literature" / "references.bib"
    bib.write_text(
        bib.read_text(encoding="utf-8")
        + "\n@article{FICTIONALCLASSSIGNAL2019,\n  doi = {10.5555/other},\n  title = {T},\n}\n",
        encoding="utf-8",
    )
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(
        main_md.read_text(encoding="utf-8") + "\nSee [@FICTIONALCLASSSIGNAL2019].\n", "utf-8"
    )
    planned = {p.citekey: p.skipped for p in lookup.plan(_loaded(project))}
    assert "share a file with @fictionalClassSignal2019" in planned["FICTIONALCLASSSIGNAL2019"]


def test_a_record_is_held_to_its_entry_by_digest(project: Path) -> None:
    _run(project, _registries())
    project_ = _loaded(project)
    record = read_record(project_, "fictionalClassSignal2019")
    from manuscript_guard.literature.bibfile import read_entries

    fields = read_entries(project / "literature" / "references.bib")["fictionalClassSignal2019"]
    assert record["entry_sha256"] == entry_digest(fields)
    assert entry_digest(dict(reversed(fields.items()))) == entry_digest(fields)


# ----------------------------------------------------------------------- what is not kept


def test_no_key_and_no_contact_address_is_kept(project: Path) -> None:
    """They travel in the query string, where the registries ask for them, and nowhere is
    a request's URL written down."""
    table = _registries()
    credentials = lookup.Credentials(contact=CONTACT, ncbi_key=NCBI, openalex_key=OPENALEX)
    _run(project, table, credentials=credentials)
    sent = " ".join(unquote(r.url) for r in table.sent)
    assert CONTACT in sent and NCBI in sent and OPENALEX in sent
    assert not any(s in r.shown for r in table.sent for s in (CONTACT, NCBI, OPENALEX))
    for path in (project / "literature" / "lookups").glob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        for secret in (CONTACT, NCBI, OPENALEX, "registry.test", "mailto", "api_key"):
            assert secret not in text, (path.name, secret)


def test_a_record_that_would_hold_a_key_is_refused(project: Path, monkeypatch) -> None:
    def leaky(*args, **kwargs):
        return {"status": sources.UNRESOLVABLE, "why": f"refused {NCBI}"}

    monkeypatch.setattr(sources, "pubmed", leaky)
    with pytest.raises(RuntimeError, match="key or the contact"):
        _run(project, _registries(), credentials=lookup.Credentials(ncbi_key=NCBI))
    assert not record_path(_loaded(project), "fictionalHepaticCohort2021").exists()


def test_the_contact_address_can_come_from_paper_yaml(project: Path, monkeypatch) -> None:
    monkeypatch.delenv(lookup.CONTACT, raising=False)
    paper = project / "paper.yaml"
    paper.write_text(
        paper.read_text(encoding="utf-8") + f"\nlookup:\n  contact: {CONTACT}\n", "utf-8"
    )
    assert lookup.Credentials.from_environment(_loaded(project)).contact == CONTACT
    monkeypatch.setenv(lookup.CONTACT, "other@example.org")
    assert lookup.Credentials.from_environment(_loaded(project)).contact == "other@example.org"


def test_no_gate_imports_the_lookup() -> None:
    """The gates read the records; they never ask a registry."""
    for path in sorted((REPO / "src" / "manuscript_guard" / "gates").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("manuscript_guard.lookup"), path
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
                assert not any(n.startswith("manuscript_guard.lookup") for n in names), path


# -------------------------------------------------------------------- no network at all
# Codex runs a command with the network off unless its agent is given network access for the
# turn. Its agent ran `audit --lookup` so, with the author's yes to what would be sent, and
# took the report's "did not answer", once for each registry and each reference, as the
# registries' answer (2026-12-16).


class _Offline:
    """A computer with no network: every request reaches no host, and each is counted."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def __call__(self, request: Request, timeout: float) -> Response:
        host = urlsplit(request.base).hostname or ""
        self.sent.append(host)
        raise NotReached(f"no connection to {host}", host)


def _to(host: str) -> Request:
    return Request(f"https://{host}/works/x")


def test_a_run_that_reaches_no_host_stops_at_its_third_request_to_two(monkeypatch) -> None:
    """Known gaps, "A lookup takes a start that reaches no registry for a computer with no
    network"."""
    monkeypatch.delenv(NETWORK_OFF, raising=False)
    send = watched(_Offline())
    for host in ("api.crossref.org", "api.openalex.org"):
        with pytest.raises(NotReached):
            send(_to(host), 1.0)
    with pytest.raises(OfflineError) as stopped:
        send(_to("api.datacite.org"), 1.0)
    assert str(stopped.value) == (
        "no connection to api.crossref.org, api.openalex.org or api.datacite.org, and nothing "
        "was answered. This computer reached none of them: run the command again once it does"
    )


def test_a_registry_down_or_a_run_once_answered_is_never_stopped(monkeypatch) -> None:
    """One host, however often, is a registry that is down, said where it is asked; and a
    run that has had an answer, or reached a host whose answer was cut off, reaches the
    network, so a host it cannot reach later is said where it is asked, as before. Known gaps,
    "A lookup takes a start that reaches no registry for a computer with no network"."""
    monkeypatch.delenv(NETWORK_OFF, raising=False)
    send = watched(_Offline())
    for _ in range(5):
        with pytest.raises(NotReached):
            send(_to("api.crossref.org"), 1.0)
    for first in (Response(200, {}, b"{}"), NoAnswer("the answer was cut off part way")):
        replies, offline = [first], _Offline()

        def answered_first(request: Request, timeout: float, replies=replies, offline=offline):
            if not replies:
                return offline(request, timeout)
            reply = replies.pop()
            if isinstance(reply, NoAnswer):
                raise reply
            return reply

        send = watched(answered_first)
        with contextlib.suppress(NoAnswer):
            send(_to("api.crossref.org"), 1.0)
        for host in ("api.openalex.org", "api.datacite.org", "doi.org", "eutils.ncbi.nlm.nih.gov"):
            with pytest.raises(NotReached):
                send(_to(host), 1.0)


def test_under_codex_with_the_network_off_the_first_host_unreached_says_to_ask(monkeypatch):
    """Known gaps, "A lookup takes a start that reaches no registry for a computer with no
    network": the variable is read as Codex's program has it, never seen set in a session."""
    monkeypatch.setenv(NETWORK_OFF, "1")
    with pytest.raises(OfflineError) as stopped:
        watched(_Offline())(_to("api.crossref.org"), 1.0)
    assert str(stopped.value) == (
        "no connection to api.crossref.org, and nothing was answered. Codex runs this command "
        "with its network off (CODEX_SANDBOX_NETWORK_DISABLED=1): give it network access for "
        "this turn and run the command again, or run it in a terminal of your own"
    )
    # The variable alone stops nothing: a run whose request is answered goes on.
    answered = watched(lambda request, timeout: Response(200, {}, b"{}"))
    assert answered(_to("api.crossref.org"), 1.0).status == 200


def test_the_real_transport_names_the_host_it_did_not_reach() -> None:
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    with pytest.raises(NotReached) as raised:
        default_transport(Request(f"http://127.0.0.1:{port}/works"), 2.0)
    assert raised.value.host == "127.0.0.1"
    assert str(raised.value) in {"no connection to 127.0.0.1", "no answer within 2 s"}


def test_a_host_that_takes_the_connection_and_never_answers_counts_as_unreached(
    monkeypatch,
) -> None:
    """Known gaps, "A lookup takes a start that reaches no registry for a computer with no
    network": a host that was reached and did not answer in time is `NotReached`, as one that
    could not be connected to, and so counts toward the stop (round 1 of #1110), whose message
    says there was no connection to it (round 1 of #1129)."""
    monkeypatch.delenv(NETWORK_OFF, raising=False)
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen(1)
        port = listening.getsockname()[1]
        with pytest.raises(NotReached) as raised:
            default_transport(Request(f"http://127.0.0.1:{port}/works"), 0.5)
    assert str(raised.value) == "no answer within 0.5 s"
    assert raised.value.host == "127.0.0.1"

    def timed_out(request: Request, timeout: float) -> Response:
        host = urlsplit(request.base).hostname or ""
        raise NotReached(f"no answer within {timeout:g} s", host)

    send = watched(timed_out)
    for host in ("api.crossref.org", "api.openalex.org"):
        with pytest.raises(NotReached):
            send(_to(host), 30.0)
    with pytest.raises(OfflineError) as stopped:
        send(_to("api.datacite.org"), 30.0)
    assert str(stopped.value).startswith(
        "no connection to api.crossref.org, api.openalex.org or api.datacite.org, and nothing "
        "was answered")  # fmt: skip
    assert "no answer within" not in str(stopped.value)


def test_once_the_start_reached_no_host_a_host_that_would_answer_is_not_asked(monkeypatch):
    """Known gaps, "A lookup takes a start that reaches no registry for a computer with no
    network": a network that lets some registries through is taken for one that lets none
    through, once the start reached none (round 2 of #1110)."""
    monkeypatch.delenv(NETWORK_OFF, raising=False)
    sent: list[str] = []

    def blocked(request: Request, timeout: float) -> Response:  # noqa: ARG001
        host = urlsplit(request.base).hostname or ""
        sent.append(host)
        if host == "eutils.ncbi.nlm.nih.gov":
            return Response(200, {}, b"{}")
        raise NotReached(f"no connection to {host}", host)

    watch = Watch(blocked, stop=False)
    for host in ("api.crossref.org", "api.openalex.org", "api.datacite.org"):
        with pytest.raises(NotReached):
            watch(_to(host), 1.0)
    with pytest.raises(NotReached) as unsent:
        watch(_to("eutils.ncbi.nlm.nih.gov"), 1.0)
    assert str(unsent.value) == NOT_ASKED
    assert sent == ["api.crossref.org", "api.openalex.org", "api.datacite.org"]


@pytest.mark.parametrize("codex", [False, True])
def test_lookup_with_no_network_stops_says_why_once_and_writes_nothing(
    project, capsys, monkeypatch, codex: bool
) -> None:
    """Known gaps, "A lookup takes a start that reaches no registry for a computer with no
    network"."""
    if codex:
        monkeypatch.setenv(NETWORK_OFF, "1")
    else:
        monkeypatch.delenv(NETWORK_OFF, raising=False)
    offline = _Offline()
    monkeypatch.setattr(lookup, "default_transport", offline)
    pacer = lookup.Pacer
    monkeypatch.setattr(lookup, "Pacer", lambda: pacer(sleep=lambda seconds: None))
    assert main(["lookup", str(project)]) == 2
    said = capsys.readouterr()
    assert said.err.count("no connection to") == 1, said.err
    assert "unresolvable" not in said.out
    if codex:
        assert offline.sent == ["api.crossref.org"]
        assert "give it network access for this turn and run the command again" in said.err
    else:
        assert offline.sent == ["api.crossref.org", "api.openalex.org", "api.datacite.org"]
        assert "This computer reached none of them" in said.err
    kept = project / "literature" / "lookups"
    assert not kept.exists() or not any(kept.iterdir())


# ---------------------------------------------------------------------------- the command


def test_the_example_has_nothing_to_look_up_and_sends_nothing(tmp_path, capsys, monkeypatch):
    """Its two invented works are in no registry, and the record of the one it cites by its
    DOI is committed and answers for its entry (A1): it is left as it is."""
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".git"))
    lookups = root / "literature" / "lookups"
    kept = {path.name: path.read_bytes() for path in lookups.iterdir()}
    assert len(kept) == 1
    monkeypatch.setattr(lookup, "default_transport", _refused)
    assert main(["lookup", str(root)]) == 0
    out = capsys.readouterr().out
    said = "@fictionalHepaticCohort2021: not looked up: it has no DOI and no PMID, and paper.yaml"
    assert said in out
    assert {path.name: path.read_bytes() for path in lookups.iterdir()} == kept


def _refused(request: Request, timeout: float) -> Response:
    raise AssertionError("a request was sent")


def test_a_dry_run_says_what_it_would_look_up_and_sends_nothing(project, capsys, monkeypatch):
    monkeypatch.setattr(lookup, "default_transport", _refused)
    assert main(["lookup", str(project), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"@fictionalHepaticCohort2021: would look up DOI {DOI}, PMID {PMID} (no record)" in out
    assert ("@fictionalClassSignal2019: would look up DOI 10.5555/fictional.2019.002, and ask "
            "PubMed for the DOI's PMID (no record)") in out  # fmt: skip
    assert "1 DOI(s) with no PMID would each add one or two requests to PubMed (1 to 2)" in out
    assert "nothing was sent" in out
    assert not (project / "literature" / "lookups").exists()


def _by_host(path_answers: dict[str, Response]) -> Table:
    """A transport that answers each registry at its real address, by host and path."""

    def answer(path: str, request: Request) -> Response:
        parts = urlsplit(request.base)
        for prefix, response in path_answers.items():
            if f"{parts.hostname}{parts.path}".startswith(prefix):
                return response
        raise AssertionError(f"not a registry the lookup asks: {request.base}")

    return Table(answer)


def _latex_paper(tmp_path: Path, between: str = "") -> Path:
    """`init --latex` with a paper in it: one key cited in a file `main.tex` inputs (by its
    PMID), `between` on a line of its own, then one in `main.tex` (by its DOI)."""
    root = tmp_path / "tex"
    assert main(["init", str(root), "--latex", "--title", "A paper"]) == 0
    folder = root / "manuscript"
    (folder / "sections").mkdir()
    (folder / "sections" / "intro.tex").write_text(
        "Earlier work \\citep{byPmid2019}.\n", encoding="utf-8"
    )
    entry = folder / "main.tex"
    entry.write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\n"
        f"\\input{{sections/intro}}\n{between}\nAs \\citet{{byDoi2021}} found.\n"
        "\\bibliography{references}\n\\end{document}\n",
        encoding="utf-8",
    )
    (root / "literature" / "references.bib").write_text(
        f"@article{{byDoi2021,\n  title = {{Hepatic injury}},\n  doi = {{{DOI}}},\n"
        "  year = {2021},\n}\n"
        f"@article{{byPmid2019,\n  title = {{Earlier work}},\n  pmid = {{{PMID}}},\n"
        "  year = {2019},\n}\n",
        encoding="utf-8",
    )
    return root


def test_a_latex_project_s_citations_are_looked_up(tmp_path, capsys, monkeypatch) -> None:
    """A paper's `.tex` brought into `init --latex`'s manuscript/, its `.bib` the library
    (docs/latex.md, "Starting"): `lookup` refused it, saying its `.tex` files were "not read",
    while G7 sent the author to it (a rebuild of arXiv 2409.10841). Each key cited, in the
    entry file and in a file it inputs, is looked up by its DOI or its PMID."""
    root = _latex_paper(tmp_path)
    table = _by_host({
        "api.crossref.org/works/": _json(200, _crossref_work()),
        "api.openalex.org/works/": _json(200, _OPENALEX),
        "eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary": _json(200, _PUBMED),
        "eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch": _esearch(),
    })  # fmt: skip
    monkeypatch.setattr(lookup, "default_transport", table)
    pacer = lookup.Pacer
    monkeypatch.setattr(lookup, "Pacer", lambda: pacer(sleep=lambda seconds: None))
    capsys.readouterr()
    assert main(["lookup", str(root)]) == 0, capsys.readouterr().err
    out = capsys.readouterr().out
    assert "2 looked up, 0 up to date" in out
    sent = [unquote(r.url) for r in table.sent]
    assert any(url.startswith(f"https://api.crossref.org/works/{DOI}") for url in sent), sent
    assert any("esummary" in url and PMID in url for url in sent), sent
    project = _loaded(root)
    assert read_record(project, "byDoi2021")["identifiers"] == {"doi": DOI}
    assert read_record(project, "byPmid2019")["identifiers"] == {"pmid": PMID}


def test_a_latex_paper_read_only_up_to_a_refusal_is_not_looked_up(tmp_path, capsys,
                                                                   monkeypatch) -> None:
    """A citation command the reader does not know between the two cites: the keys after it
    are not read, so "1 looked up" would be said of a paper that cites two. It refuses, as
    `sync-bib` does, and sends nothing (round 1 of #626)."""
    root = _latex_paper(tmp_path, between="As \\mycitep{other2018} said.")
    monkeypatch.setattr(lookup, "default_transport", _refused)
    capsys.readouterr()
    assert main(["lookup", str(root)]) == 2
    said = capsys.readouterr()
    assert "manuscript/main.tex:5 is refused" in said.err, said
    assert "\\mycitep" in said.err and "the citations after it are not read" in said.err
    assert "looked up" not in said.out
    assert not (root / "literature" / "lookups").exists()


def test_a_latex_paper_with_a_block_skipped_says_its_citations_are_not_read(
    tmp_path, capsys, monkeypatch
) -> None:
    """Round 1 of #674: past a block the reader skips the file is read on, and only the
    citations in the block are not read; the refusal said those after it were not."""
    root = _latex_paper(tmp_path, between="\\ifx\\a\\b As \\cite{other2018} said.\\fi")
    monkeypatch.setattr(lookup, "default_transport", _refused)
    capsys.readouterr()
    assert main(["lookup", str(root)]) == 2
    said = capsys.readouterr()
    assert "manuscript/main.tex:5 is skipped" in said.err, said
    assert "the citations in it are not read" in said.err, said
    assert "after it" not in said.err, said


# ------------------------------------------------------- a reference with no identifier

#: The example's first reference, as the registries would hold it: answers in the shapes
#: probed on 2026-10-20 (DESIGN.md, "A reference is looked up once, and the answer is kept").
_TITLE = "Hepatic injury in a fictional national cohort, 2010-2019"
_ESUMMARY = {
    "header": {"type": "esummary"},
    "result": {
        "uids": [PMID],
        PMID: {
            "uid": PMID,
            "title": _TITLE + ".",
            "sortpubdate": "2021/04/01 00:00",
            "pubtype": ["Journal Article"],
            "articleids": [{"idtype": "pubmed", "value": PMID}, {"idtype": "doi", "value": DOI}],
            "authors": [{"name": "Fictional A", "authtype": "Author", "clusterid": ""},
                        {"name": "Fictional B", "authtype": "Author", "clusterid": ""},
                        {"name": "Fictional Study Group", "authtype": "CollectiveName"}],
        },
    },
}  # fmt: skip


def _work_list(*items: dict) -> Response:
    return _json(200, {"status": "ok", "message-type": "work-list", "message": {
        "total-results": 5000000, "items": list(items), "items-per-page": 10, "query": {}}})


_CROSSREF_ITEM = {
    "DOI": DOI.upper(),
    "type": "journal-article",
    "title": [_TITLE],
    "issued": {"date-parts": [[2021, 3]]},
    "author": [{"given": "Anne", "family": "Fictional", "sequence": "first"},
               {"given": "Bernard", "family": "Fictional", "sequence": "additional"},
               {"name": "The Fictional Study Group", "sequence": "additional"}],
}  # fmt: skip
_OPENALEX_RESULT = {
    "id": "https://openalex.org/W1", "doi": f"https://doi.org/{DOI}", "title": _TITLE,
    "publication_year": 2021, "type": "article", "is_retracted": False,
    "ids": {"pmid": f"https://pubmed.ncbi.nlm.nih.gov/{PMID}"},
    "authorships": [{"author": {"display_name": "Anne Fictional"}}],
}  # fmt: skip


def _searches(esearch=None, esummary=None, crossref=None, openalex=None, headers=None):
    """Answers to the searches by service; each default finds the cited work."""
    found = {
        "esearch": esearch or (lambda request: _esearch(PMID)),
        "pubmed": esummary or (lambda request: _json(200, _ESUMMARY)),
        "crossref_search": crossref or (lambda request: _work_list(_CROSSREF_ITEM)),
        "openalex_search": openalex or (lambda request: _json(
            200, {"meta": {"count": 1}, "results": [_OPENALEX_RESULT]}, headers)),
    }

    def answer(path: str, request: Request) -> Response:
        return found[path.strip("/").split("/")[0]](request)

    return Table(answer)


@pytest.fixture
def searched(tmp_path: Path) -> Path:
    """The example, its two references without the paper.yaml that says no registry has
    them: each is searched for by its title. Its work cited by its DOI is taken out."""
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".git"))
    before_the_example_cited_a_doi(root)
    paper = root / "paper.yaml"
    text = paper.read_text(encoding="utf-8")
    paper.write_text(text[: text.index("lookup:\n")] + text[text.index("\n# Abbreviations"):],
                     encoding="utf-8")  # fmt: skip
    return root


def test_a_reference_with_no_identifier_is_searched_by_its_title(searched: Path) -> None:
    table = _searches()
    written = _run(searched, table)
    assert len(written) == 2
    record = read_record(_loaded(searched), "fictionalHepaticCohort2021")
    assert record["schema"] == SCHEMA and record["identifiers"] == {}
    assert set(record["sources"]) == {"pubmed_search", "crossref_search", "openalex_search"}
    pubmed = record["sources"]["pubmed_search"]
    assert pubmed["asked"] == ["hepatic[ti] AND injury[ti] AND fictional[ti] AND national[ti] "
                               "AND cohort[ti] AND 2010[ti] AND 2019[ti]"]  # fmt: skip
    assert pubmed["candidates"][0]["pmid"] == PMID
    assert pubmed["candidates"][0]["authors"] == [
        {"family": "Fictional", "given": "A"}, {"family": "Fictional", "given": "B"},
        {"group": "Fictional Study Group"}]  # fmt: skip
    crossref = record["sources"]["crossref_search"]["candidates"][0]
    assert crossref["doi"] == DOI and crossref["authors"][2] == {
        "group": "The Fictional Study Group"}  # fmt: skip
    alex = record["sources"]["openalex_search"]["candidates"][0]
    assert alex["pmid"] == PMID and alex["authors"] == [{"family": "Fictional", "given": "Anne"}]
    # A quoted title is "No items found" in PubMed, whatever it holds (2026-10-20).
    assert not any('"' in v for r in table.sent for v in r.params.values())


def test_a_reference_the_supplement_alone_cites_is_searched_for(searched: Path) -> None:
    """Basile's rule of 2026-10-21: the supplement is held to the main text's rules."""
    key = "fictionalHepaticCohort2021"
    main = searched / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8").replace(
        f"[@{key}]", "[@fictionalClassSignal2019]"), encoding="utf-8")  # fmt: skip
    supplement = searched / "manuscript" / "supplementary" / "S1_code_lists.md"
    supplement.write_text(supplement.read_text(encoding="utf-8")
                          + f"\nThe codes follow an earlier cohort [@{key}].\n",
                          encoding="utf-8")  # fmt: skip
    assert lookup.cited_keys(_loaded(searched)) == ["fictionalClassSignal2019", key]
    _run(searched, _searches())
    record = read_record(_loaded(searched), key)
    assert record["sources"]["pubmed_search"]["candidates"][0]["pmid"] == PMID


def test_pubmed_is_asked_by_the_first_author_only_where_the_title_found_no_work(
    searched: Path,
) -> None:
    """A title cited with one word wrong finds nothing in PubMed's title field, since an
    unknown word empties the whole search: the first author and the years find it."""
    terms: list[str] = []

    def esearch(request: Request) -> Response:
        terms.append(request.params["term"])
        return _esearch(PMID) if "[1au]" in request.params["term"] else _esearch()

    _run(searched, _searches(esearch=esearch))
    record = read_record(_loaded(searched), "fictionalHepaticCohort2021")
    asked = record["sources"]["pubmed_search"]["asked"]
    assert len(asked) == 2 and asked[1].startswith("fictional[1au] AND 2020:2022[dp] AND (")
    assert "hepatic[ti] OR injury[ti]" in asked[1]
    assert record["sources"]["pubmed_search"]["candidates"][0]["pmid"] == PMID
    terms.clear()
    _run(searched, _searches(esearch=lambda r: (terms.append(r.params["term"]), _esearch(PMID))[1]),
         again=True)  # fmt: skip
    first = [term for term in terms if "hepatic" in term]
    assert first and not any("[1au]" in term for term in first), "the title found it"


def test_a_word_pubmed_does_not_index_is_never_searched_for() -> None:
    """PubMed indexes no stopword, and one ANDed into a title search empties it: "nor" in
    "(NOR-SWITCH)" lost the Lancet's trial in the measurement of 2026-10-21. A family name
    with a letter NFKD keeps whole is folded as TeX writes it."""
    from manuscript_guard.gates.searched import search_words
    from manuscript_guard.literature.names import Authors, Name
    from manuscript_guard.lookup import unidentified

    title = ("Switching from originator infliximab to biosimilar CT-P13 compared with "
             "maintained treatment (NOR-SWITCH): as found in a 52-week trial")  # fmt: skip
    first = Authors((Name(family="J\N{LATIN SMALL LETTER O WITH STROKE}rgensen"),))
    q = unidentified.Query(title, tuple(search_words(title)), first, 2017)
    terms = unidentified.pubmed_terms(q)
    assert "nor[ti]" not in terms[0] and "found[ti]" not in terms[0], terms[0]
    assert terms[1].startswith("jorgensen[1au] AND 2016:2018[dp]"), terms[1]
    # Crossref ranks by the whole title, and gets all of it.
    assert "trial" in unidentified.crossref_text(q)


def test_an_accent_on_a_dotless_i_is_one_letter_of_a_cited_title() -> None:
    """Better BibTeX writes \N{LATIN SMALL LETTER I WITH ACUTE} as `{\\'\\i}`, and the .bib
    reader takes the braces away: `pol\\'\\itica` was read as the `\\it` of italics and
    "ica", so the title G7 compared with the registry's, searched the registries for and
    held to another entry's was "polica"."""
    from manuscript_guard.gates.duplicates import title_of
    from manuscript_guard.gates.lookups import title_held, title_words
    from manuscript_guard.gates.searched import search_words

    acute, circumflex = ("\N{LATIN SMALL LETTER I WITH ACUTE}",
                         "\N{LATIN SMALL LETTER I WITH CIRCUMFLEX}")  # fmt: skip
    tex = "Una cr\\'\\itica pol\\'\\itica of hepatic injury and its ma\\^\\itrise"
    printed = f"Una cr{acute}tica pol{acute}tica of hepatic injury and its ma{circumflex}trise"
    assert title_words(tex) == title_words(printed)
    assert "politica" in title_words(tex)
    assert title_held(tex, printed) == 1.0
    assert search_words(tex) == search_words(printed)
    assert title_of({"title": tex}) == title_of({"title": printed})


def test_crossref_s_search_keeps_to_the_cited_years(searched: Path) -> None:
    """Fabricated copies of a famous paper, posted years later, rank first once the authors
    are in the query (five under 10.65215 for "Attention is all you need", 2026-10-20)."""
    table = _searches()
    _run(searched, table)
    sent = [r for r in table.sent if r.base.endswith("crossref_search")]
    assert sent[0].params["filter"] == "from-pub-date:2020,until-pub-date:2022"
    assert sent[0].params["query.bibliographic"].endswith("Fictional 2021")


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (_work_list(_CROSSREF_ITEM), sources.FOUND),
        (_work_list(), sources.ABSENT),
        (_json(200, {"status": "failed", "message-type": "validation-failure", "message": []}),
         sources.UNRESOLVABLE),
        (_json(200, {"status": "ok", "message-type": "work", "message": {"DOI": DOI}}),
         sources.UNRESOLVABLE),
        (_work_list({"title": ["no DOI"]}), sources.UNRESOLVABLE),
        (Response(429, {}, b""), sources.UNRESOLVABLE),
    ],
)  # fmt: skip
def test_crossref_s_search_is_found_or_absent_only_in_its_own_shape(
    searched: Path, answer: Response, status: str
) -> None:
    _run(searched, _searches(crossref=lambda request: answer))
    record = read_record(_loaded(searched), "fictionalHepaticCohort2021")
    assert record["sources"]["crossref_search"]["status"] == status


def test_a_work_too_unlike_the_cited_one_is_not_kept(searched: Path) -> None:
    other = {**_CROSSREF_ITEM, "DOI": "10.5555/other", "title": ["Renal outcomes of statins"]}
    _run(searched, _searches(crossref=lambda request: _work_list(other, _CROSSREF_ITEM)))
    record = read_record(_loaded(searched), "fictionalHepaticCohort2021")
    kept = record["sources"]["crossref_search"]["candidates"]
    assert [c["doi"] for c in kept] == [DOI]


def test_openalex_is_searched_only_while_its_allowance_lasts(searched: Path) -> None:
    """A search costs a thousandth of a dollar, and the free allowance is ten cents a day
    for everyone behind one address: with three searches' worth left, no more is asked."""
    nearly = {"X-RateLimit-Remaining-USD": "0.002", "X-RateLimit-Cost-USD": "0.001"}
    _run(searched, _searches(headers=nearly))
    keys = ("fictionalHepaticCohort2021", "fictionalClassSignal2019")
    first, second = (read_record(_loaded(searched), k) for k in keys)
    assert "openalex_search" in first["sources"] and "openalex_search" not in second["sources"]
    _run(searched, _searches(headers=nearly), again=True,
         credentials=lookup.Credentials(openalex_key=OPENALEX))  # fmt: skip
    second = read_record(_loaded(searched), "fictionalClassSignal2019")
    assert "openalex_search" in second["sources"], "with a key, the allowance is its own"


def test_an_allowance_openalex_says_is_spent_is_no_answer_missing(searched: Path) -> None:
    """A 429 once the allowance is spent: the search was not made, and the reference is
    judged by PubMed and Crossref, not left waiting for an answer that will not come."""
    asked: list[str] = []

    def spent(request: Request) -> Response:
        asked.append(request.params.get("search", ""))
        return Response(429, {"X-RateLimit-Remaining-USD": "0"}, b"{}")

    _run(searched, _searches(openalex=spent))
    for key in ("fictionalHepaticCohort2021", "fictionalClassSignal2019"):
        assert "openalex_search" not in read_record(_loaded(searched), key)["sources"]
    assert len(asked) == 1, "and it is not asked again in that run"
    assert {p.skipped for p in lookup.plan(_loaded(searched))} == {"up to date"}


def test_crossref_s_searches_are_paced_from_their_own_pool() -> None:
    """A search is answered from Crossref's list pool at one a second, and a DOI from the
    single-record pool at five: one does not hold the other up."""
    clock = [0.0]
    waited: list[float] = []
    pacer = lookup.Pacer(clock=lambda: clock[0], sleep=waited.append)
    ask = lookup._asker(lambda request, timeout: _json(200, {}), pacer, lookup.Credentials())
    ask(Request("https://api.crossref.org/works", params={"query.bibliographic": "x"}))
    ask(Request("https://api.crossref.org/works/10.5555/x"))
    ask(Request("https://api.crossref.org/works", params={"query.bibliographic": "y"}))
    assert waited == [1.0]


@pytest.mark.parametrize(
    ("version", "why"),
    [
        ("manuscript-guard/lookup/1", "it was looked up before the authors were kept"),
        ("manuscript-guard/lookup/2", "it was looked up before PubMed's links were kept"),
    ],
)
def test_a_record_of_an_older_version_is_looked_up_again_with_its_reason(
    project: Path, version: str, why: str
) -> None:
    _run(project, _registries())
    path = record_path(_loaded(project), "fictionalClassSignal2019")
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["schema"] = version
    path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    planned = {p.citekey: p for p in lookup.plan(_loaded(project))}
    assert planned["fictionalClassSignal2019"].again == why
    assert planned["fictionalHepaticCohort2021"].skipped == "up to date"


def test_crossref_and_pubmed_keep_each_work_s_authors() -> None:
    people = [{"given": "Anne", "family": "Fictional"},
              {"name": "The RECOVERY Collaborative Group"},
              {"given": "RECOVERY", "family": "Collaborative Group"},
              {"given": "Only"}]  # fmt: skip
    found = sources.crossref(DOI, _ask(_registries(crossref=_json(200, _crossref_work(
        author=people)))), SERVICES.crossref, None)  # fmt: skip
    assert found["authors"] == [
        {"family": "Fictional", "given": "Anne"},
        {"group": "The RECOVERY Collaborative Group"},
        {"group": "RECOVERY Collaborative Group"},
        {"family": "Only"},
    ]  # fmt: skip
    pubmed = sources.pubmed(PMID, _ask(_registries(pubmed=_json(200, _ESUMMARY))),
                            SERVICES.pubmed, None, None)  # fmt: skip
    assert pubmed["authors"][0] == {"family": "Fictional", "given": "A"}
    assert pubmed["authors"][2] == {"group": "Fictional Study Group"}


def test_a_dry_run_says_a_reference_with_no_identifier_would_be_searched(
    searched, capsys, monkeypatch
):
    monkeypatch.setattr(lookup, "default_transport", _refused)
    assert main(["lookup", str(searched), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert ("@fictionalHepaticCohort2021: would search PubMed, Crossref and OpenAlex for its "
            "title (no record)") in out  # fmt: skip


# ------------------------------------------------------------- the real transport, on loopback


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.seen.append(self.path)
        self.server.agents.append((self.path, self.headers.get("User-Agent", "")))
        status, payload = self.server.respond(self.path)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        if status in (301, 302):
            self.send_header("Location", "http://127.0.0.1:9/elsewhere")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def server():
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    except OSError as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"cannot listen on a loopback port: {exc}")
    httpd.seen = []
    httpd.agents = []
    answers = {
        "crossref": (200, _crossref_work()),
        "openalex": (200, {**_OPENALEX, "is_retracted": True}),
        "datacite": (404, {"errors": []}),
        "doi_org": (200, {"responseCode": 1}),
        "pubmed": (200, _PUBMED),
        "esearch": (200, {"esearchresult": {"count": "0", "idlist": []}}),
    }

    def respond(path: str) -> tuple[int, bytes]:
        status, data = answers.get(path.strip("/").split("/")[0], (404, {}))
        return status, json.dumps(data).encode()

    httpd.respond = respond
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    httpd.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        default_transport(Request(httpd.url + "/probe"), 5)
    except NoAnswer as exc:  # pragma: no cover - depends on the machine
        httpd.shutdown()
        pytest.skip(f"loopback connections are not allowed here: {exc}")
    httpd.seen.clear()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_the_real_transport_looks_up_and_keeps_no_key(project: Path, server) -> None:
    services = lookup.Services(
        crossref=f"{server.url}/crossref/",
        openalex=f"{server.url}/openalex/doi:",
        datacite=f"{server.url}/datacite/",
        doi_org=f"{server.url}/doi_org/",
        pubmed=f"{server.url}/pubmed/esummary.fcgi",
        esearch=f"{server.url}/esearch/esearch.fcgi",
    )
    project_ = _loaded(project)
    lookup.run(
        project_,
        lookup.plan(project_),
        services=services,
        credentials=lookup.Credentials(contact=CONTACT, ncbi_key=NCBI, openalex_key=OPENALEX),
        pacer=lookup.Pacer(sleep=lambda s: None),
        today=TODAY,
        said=lambda line: None,
    )
    record = read_record(project_, "fictionalHepaticCohort2021")
    assert record["sources"]["openalex"]["is_retracted"] is True
    assert record["sources"]["pubmed"]["status"] == sources.FOUND
    queries = [parse_qs(urlsplit(path).query) for path in server.seen]
    assert any(q.get("api_key") == [NCBI] and q.get("email") == [CONTACT] for q in queries)
    assert any(q.get("api_key") == [OPENALEX] for q in queries)
    assert any(q.get("mailto") == [CONTACT] for q in queries)
    # Round 1 of #253: the contact address is in the User-Agent of Crossref's requests only.
    for path, agent in server.agents:
        assert (CONTACT in agent) is path.startswith("/crossref/"), (path, agent)
    for path in (project / "literature" / "lookups").glob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        assert not any(s in text for s in (CONTACT, NCBI, OPENALEX, "127.0.0.1"))
        assert yaml.safe_load(text)["schema"] == SCHEMA


def test_the_real_transport_follows_no_redirect(server) -> None:
    server.respond = lambda path: (302, b"")
    answer = default_transport(Request(server.url + "/crossref/x", secret={"api_key": NCBI}), 5)
    assert answer.status == 302
    assert server.seen == ["/crossref/x?api_key=" + NCBI]


def test_the_real_transport_sends_nothing_unencrypted_off_this_machine() -> None:
    with pytest.raises(NoAnswer, match="refused"):
        default_transport(Request("http://registry.test/works/x"), 5)
