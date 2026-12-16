"""What DataCite says of an arXiv preprint, and what arXiv's API, Open Library and Citoid say
of an arXiv identifier or an ISBN, read as a lookup record keeps it; and how `lookup` asks
them for a key that is a work's arXiv identifier or ISBN (DESIGN.md, "A work cited by its
identifier is looked up, and its entry written from the answer").

The answers are trimmed from live ones of 2026-12-15 and 2026-12-16. The real transport is
run against a server on a loopback port; nothing here opens a connection off this machine.
"""

from __future__ import annotations

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import validate
from manuscript_guard.contracts.project import load_project
from manuscript_guard.literature.lookups import SCHEMA, read_record
from manuscript_guard.lookup import catalogues, sources
from manuscript_guard.lookup import run as lookup
from manuscript_guard.lookup.http import NoAnswer, Request, Response, default_transport
from manuscript_guard.software import URL

CONTACT = "author@example.org"

#: DataCite's record of 10.48550/arXiv.1207.7214, trimmed.
DATACITE = {"data": {"id": "10.48550/arxiv.1207.7214", "attributes": {
    "doi": "10.48550/arxiv.1207.7214",
    "creators": [{"name": "The ATLAS Collaboration", "nameType": "Organizational",
                  "affiliation": [], "nameIdentifiers": []}],
    "titles": [{"title": "Observation of a new particle in the search for the Standard Model "
                         "Higgs boson with the ATLAS detector at the LHC"}],
    "publisher": "arXiv", "container": {}, "publicationYear": 2012, "version": "2",
    "types": {"resourceTypeGeneral": "Text", "resourceType": "Article"},
    "dates": [{"date": "2012-07-31T11:59:59Z", "dateType": "Submitted", "dateInformation": "v1"},
              {"date": "2012-08-27T18:31:01Z", "dateType": "Updated", "dateInformation": "v1"},
              {"date": "2012-08-31T19:29:54Z", "dateType": "Submitted", "dateInformation": "v2"}],
    "relatedIdentifiers": [{"relationType": "IsVersionOf", "relatedIdentifierType": "DOI",
                            "relatedIdentifier": "10.1016/j.physletb.2012.08.020"}],
}}}  # fmt: skip

_FEED = ('<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom" '
         'xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" '
         'xmlns:arxiv="http://arxiv.org/schemas/atom">\n'
         "<opensearch:totalResults>{total}</opensearch:totalResults>\n{entries}</feed>\n")
_ENTRY = ("<entry><id>http://arxiv.org/abs/{id}</id>\n"
          "<updated>2017-06-12T17:57:34Z</updated><published>2017-06-12T17:57:34Z</published>\n"
          "<title>Attention Is All\n  You Need</title>\n"
          "<author><name>Ashish Vaswani</name></author><author><name>Aidan N. Gomez</name>"
          "</author>{doi}</entry>\n")  # fmt: skip


def feed(*ids: str, total: str | None = None, doi: str = "") -> bytes:
    """arXiv's answer to `id_list`, as it answered for 1706.03762v1 and 2912.99999."""
    shown = f"<arxiv:doi>{doi}</arxiv:doi>" if doi else ""
    entries = "".join(_ENTRY.format(id=i, doi=shown) for i in ids)
    return _FEED.format(total=str(len(ids)) if total is None else total,
                        entries=entries).encode()  # fmt: skip


#: Open Library's record of ISBN 9780262033848, trimmed.
LIBRARY = {"ISBN:9780262033848": {
    "title": "Introduction to Algorithms", "publish_date": "2009", "number_of_pages": 1292,
    "authors": [{"url": "http://openlibrary.org/authors/OL1004780A", "name": "Thomas H. Cormen"},
                {"url": "http://openlibrary.org/authors/OL3328609A",
                 "name": "Charles E. Leiserson"}],
    "publishers": [{"name": "The MIT Press"}], "publish_places": [{"name": "Cambridge, MA, USA"}],
}}  # fmt: skip
#: Citoid's record of ISBN 9780262033848, trimmed: it lists Cormen as the editor.
CITOID = [{"itemType": "book", "title": "Introduction to algorithms", "edition": "3rd ed",
           "place": "Cambridge, Mass", "publisher": "MIT Press", "date": "2009",
           "ISBN": ["978-0-262-03384-8"], "editor": [["Thomas H.", "Cormen"]],
           "libraryCatalog": "Library of Congress ISBN"}]  # fmt: skip
NOT_HELD = {"error": "Unable to retrieve data from ISBN 9791299999991"}


def _json(status: int, data: object) -> Response:
    return Response(status, {}, json.dumps(data).encode())


def _ask(*answers: Response):
    """A transport that gives these answers in turn, and keeps what it was sent."""
    queue, sent = list(answers), []

    def ask(request: Request) -> Response:
        sent.append(request)
        return queue.pop(0)

    ask.sent = sent
    return ask


# ------------------------------------------------------------------- what each one answers


def test_datacite_keeps_what_an_entry_of_a_preprint_is_written_from() -> None:
    found = sources.datacite("10.48550/arxiv.1207.7214", _ask(_json(200, DATACITE)), "u/")
    assert found["authors"] == [{"group": "The ATLAS Collaboration"}]
    assert (found["publisher"], found["version"], found["year"]) == ("arXiv", "2", 2012)
    assert found["submitted"] == {"v1": "2012-07-31", "v2": "2012-08-31"}
    assert found["version_of"] == ["10.1016/j.physletb.2012.08.020"]
    assert found["doi"] == "10.48550/arxiv.1207.7214" and "container" not in found


def test_datacite_reads_each_form_of_a_creator_and_of_its_publisher() -> None:
    attributes = {**DATACITE["data"]["attributes"], "publisher": {"name": "Zenodo"},
                  "container": {"title": "A series"}, "dates": "none", "relatedIdentifiers":
                  [{"relationType": "IsVersionOf", "relatedIdentifierType": "URL",
                    "relatedIdentifier": "https://x.org"}],
                  "creators": [{"familyName": "Doe", "givenName": "Jane", "name": "Doe, Jane"},
                               {"name": "Roe, Ann", "nameType": "Personal"}, {"name": "Smith"},
                               "not a creator"]}  # fmt: skip
    found = sources.datacite("10.5281/zenodo.2", _ask(_json(200, {"data": {
        "attributes": attributes}})), "u/")  # fmt: skip
    assert found["authors"] == [{"family": "Doe", "given": "Jane"},
                                {"family": "Roe", "given": "Ann"}, {"family": "Smith"}]
    assert (found["publisher"], found["container"]) == ("Zenodo", "A series")
    assert "submitted" not in found and "version_of" not in found


def test_arxiv_says_found_absent_or_why_it_cannot_say() -> None:
    found = catalogues.arxiv("1706.03762v1", _ask(Response(200, {}, feed("1706.03762v1"))), "u")
    assert found == {"status": "found", "id": "1706.03762v1", "title": "Attention Is All You Need",
                     "authors": [{"family": "Vaswani", "given": "Ashish"},
                                 {"family": "Gomez", "given": "Aidan N."}],
                     "published": "2017-06-12", "updated": "2017-06-12"}  # fmt: skip
    assert catalogues.arxiv("2912.99999", _ask(Response(200, {}, feed())), "u") == {
        "status": "absent"}
    refused = catalogues.arxiv("1706.03763", _ask(Response(200, {}, feed("1706.03762v1"))), "u")
    assert refused["status"] == "refused" and "1706.03762v1" in refused["why"]
    published = catalogues.arxiv("1706.03762", _ask(Response(200, {}, feed(
        "1706.03762v7", doi="10.5555/Journal.1"))), "u")  # fmt: skip
    assert published["published_as"] == "10.5555/journal.1"
    error = feed().replace(b"</feed>", b"<entry><id>http://arxiv.org/api/errors#bad</id>"
                           b"<title>Error</title></entry></feed>").replace(b">0<", b">1<")
    for body in (error, b"<feed>", b"<!DOCTYPE x [<!ENTITY a 'b'>]><feed/>",
                 feed("1706.03762v1", "1706.03762v2"), b"<other/>"):
        assert catalogues.arxiv("1706.03762", _ask(Response(200, {}, body)), "u")["status"] == \
            "unresolvable", body
    assert catalogues.arxiv("1706.03762", _ask(_json(429, {})), "u")["status"] == "unresolvable"


def test_open_library_says_found_absent_or_why_it_cannot_say() -> None:
    found = catalogues.open_library("9780262033848", _ask(_json(200, LIBRARY)), "u")
    assert found == {"status": "found", "title": "Introduction to Algorithms",
                     "authors": [{"family": "Cormen", "given": "Thomas H."},
                                 {"family": "Leiserson", "given": "Charles E."}],
                     "publisher": "The MIT Press", "place": "Cambridge, MA, USA",
                     "year": 2009}  # fmt: skip
    assert catalogues.open_library("9791299999991", _ask(_json(200, {})), "u") == {
        "status": "absent"}
    later = {"ISBN:9780262033848": {**LIBRARY["ISBN:9780262033848"], "publish_date": "March 2009"}}
    assert catalogues.open_library("9780262033848", _ask(_json(200, later)), "u")["year"] == 2009
    for data in ([], {"ISBN:9780262033849": {"title": "x"}}, {"ISBN:9780262033848": {}}):
        found = catalogues.open_library("9780262033848", _ask(_json(200, data)), "u")
        assert found["status"] == "unresolvable", data


def test_citoid_says_found_absent_or_why_it_cannot_say() -> None:
    found = catalogues.citoid("9780262033848", _ask(_json(200, CITOID)), "u/")
    assert found == {"status": "found", "type": "book", "title": "Introduction to algorithms",
                     "editors": [{"family": "Cormen", "given": "Thomas H."}],
                     "publisher": "MIT Press", "place": "Cambridge, Mass", "edition": "3rd ed",
                     "year": 2009, "catalogue": "Library of Congress ISBN"}  # fmt: skip
    assert catalogues.citoid("9791299999991", _ask(_json(404, NOT_HELD)), "u/") == {
        "status": "absent"}
    assert catalogues.citoid("9791299999991", _ask(_json(404, {})), "u/") == {
        "status": "unresolvable", "why": "HTTP 404"}
    assert catalogues.citoid("9780262033848", _ask(_json(200, [])), "u/")["status"] == \
        "unresolvable"


def test_the_three_are_sent_the_tool_and_the_project_s_address_and_nothing_else() -> None:
    ask = _ask(Response(200, {}, feed()), _json(200, {}), _json(404, NOT_HELD))
    catalogues.arxiv("1706.03762v1", ask, "https://arxiv.test/api/query")
    catalogues.open_library("9780262033848", ask, "https://ol.test/api/books")
    catalogues.citoid("9780262033848", ask, "https://citoid.test/citation/")
    assert [r.url for r in ask.sent] == [
        "https://arxiv.test/api/query?id_list=1706.03762v1",
        "https://ol.test/api/books?bibkeys=ISBN%3A9780262033848&format=json&jscmd=data",
        "https://citoid.test/citation/9780262033848"]  # fmt: skip
    for request in ask.sent:
        assert request.headers["User-Agent"].endswith(f"({URL})") and not request.secret


def _junk_answers() -> list[tuple[str, str, dict]]:
    """Answers each client may meet whose values a record cannot hold as given: a year below
    1000 in a catalogue's free text, an empty identifier, a DOI as a list (round 1 of #1128)."""
    years = ("0950", "0000", "1/1/0001", "c. 0099")
    library = [("open_library", f"publish_date {y!r}", {"ISBN:9780262033848": {
        **LIBRARY["ISBN:9780262033848"], "publish_date": y}}) for y in years]  # fmt: skip
    citoid = [("citoid", f"date {y!r}", [{**CITOID[0], "date": y}]) for y in years]
    attributes = DATACITE["data"]["attributes"]
    datacite = [("datacite", what, {"data": {"attributes": {**attributes, **changed}}})
                for what, changed in (
                    ("an empty IsVersionOf", {"relatedIdentifiers": [
                        {"relationType": "IsVersionOf", "relatedIdentifierType": "DOI",
                         "relatedIdentifier": value} for value in ("", " ")]}),
                    ("a DOI as a list", {"doi": ["10.48550/arxiv.1207.7214"]}),
                    ("a DOI of spaces", {"doi": " "}))]  # fmt: skip
    return library + citoid + datacite


@pytest.mark.parametrize(("source", "what", "data"), _junk_answers(),
                         ids=[f"{s}: {w}" for s, w, _ in _junk_answers()])  # fmt: skip
def test_what_an_answer_holds_is_kept_only_as_a_record_may_hold_it(
    source: str, what: str, data: object
) -> None:
    """A record the schema refuses is never written, and `lookup` stops at it: so each
    client keeps of an answer only what a record may hold, and drops the rest."""
    ask = _ask(_json(200, data))
    found = {"open_library": lambda: catalogues.open_library("9780262033848", ask, "u"),
             "citoid": lambda: catalogues.citoid("9780262033848", ask, "u/"),
             "datacite": lambda: sources.datacite("10.48550/arxiv.1207.7214", ask, "u/"),
             }[source]()  # fmt: skip
    assert found["status"] == "found", found
    identifiers = {"arxiv": "1207.7214"} if source == "datacite" else {"isbn": "9780262033848"}
    record = {"schema": SCHEMA, "citekey": "k", "looked_up_on": "2026-12-16",
              "entry_sha256": "0" * 64, "answers_sha256": "0" * 64,
              "identifiers": identifiers, "sources": {source: found}}  # fmt: skip
    report = validate(record, "lookup", Path("k.yaml"))
    assert report.ok, [f.message for f in report.failures]


# ------------------------------------------------------------------- how `lookup` asks them


SERVICES = lookup.Services(datacite="https://r.test/datacite/", arxiv="https://r.test/arxiv/q",
                           open_library="https://r.test/ol/books",
                           citoid="https://r.test/citoid/")  # fmt: skip


def _planned(key: str) -> lookup.Planned:
    kind, _, identifier = key.partition(":")
    return lookup.Planned(key, written=True, digest="d" * 64, **{kind: identifier})


def _looked_up(planned: lookup.Planned, *answers: Response) -> tuple[dict, list[str]]:
    ask = _ask(*answers)
    record = lookup.look_up(planned, ask, SERVICES, lookup.Credentials(), date(2026, 12, 16))
    return record, [urlsplit(r.url).path + ("?" + urlsplit(r.url).query if urlsplit(r.url).query
                                            else "") for r in ask.sent]  # fmt: skip


def test_an_arxiv_key_is_asked_of_datacite_and_of_arxiv_only_where_datacite_lacks_it() -> None:
    planned = _planned("arxiv:1706.03762v1")
    record, asked = _looked_up(planned, _json(200, DATACITE))
    assert asked == ["/datacite/10.48550/arxiv.1706.03762"]
    assert record["identifiers"] == {"arxiv": "1706.03762v1"} and record["schema"] == SCHEMA
    record, asked = _looked_up(planned, _json(404, {}), Response(200, {}, feed("1706.03762v1")))
    assert asked == ["/datacite/10.48550/arxiv.1706.03762", "/arxiv/q?id_list=1706.03762v1"]
    assert record["sources"]["arxiv"]["status"] == "found"
    # No answer from DataCite is not its word that it lacks the identifier.
    record, asked = _looked_up(planned, _json(503, {}))
    assert asked == ["/datacite/10.48550/arxiv.1706.03762"] and "arxiv" not in record["sources"]


def test_an_isbn_key_is_asked_of_both_catalogues_and_of_no_registry() -> None:
    record, asked = _looked_up(_planned("isbn:9780262033848"), _json(200, LIBRARY),
                               _json(200, CITOID))  # fmt: skip
    assert asked == ["/ol/books?bibkeys=ISBN%3A9780262033848&format=json&jscmd=data",
                     "/citoid/9780262033848"]  # fmt: skip
    assert set(record["sources"]) == {"open_library", "citoid"}
    assert record["identifiers"] == {"isbn": "9780262033848"}


def test_arxiv_is_asked_once_every_three_seconds() -> None:
    slept: list[float] = []
    clock = iter([0.0, 1.0, 4.0])
    pacer = lookup.Pacer(clock=lambda: next(clock), sleep=slept.append)
    pacer.wait("export.arxiv.org")
    pacer.wait("export.arxiv.org")
    assert slept == [2.0]


def _cite(project: Path, text: str) -> None:
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + f"\n{text}\n", encoding="utf-8")


def test_a_dry_run_says_whom_an_arxiv_or_isbn_key_would_be_asked_of(
    project: Path, capsys, monkeypatch
) -> None:
    def refused(request: Request, timeout: float) -> Response:
        raise AssertionError("a request was sent")

    monkeypatch.setattr(lookup, "default_transport", refused)
    _cite(project, "As read [@arxiv:1706.03762v1; @isbn:0-262-03384-4].")
    assert main(["lookup", str(project), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert ("@arxiv:1706.03762v1: would ask DataCite about arXiv 1706.03762v1, and arXiv where "
            "DataCite does not know it (no record)") in out  # fmt: skip
    assert ("@isbn:0-262-03384-4: would ask Open Library and Citoid about ISBN 9780262033848 "
            "(no record)") in out  # fmt: skip
    assert "for its title" not in out.split("@arxiv:")[1], out


# ------------------------------------------------------------- the real transport, on loopback


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.agents.append((self.path, self.headers.get("User-Agent", "")))
        status, payload = self.server.respond(self.path)
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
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
    httpd.agents = []
    answers = {"datacite": (404, b"{}"), "arxiv": (200, feed("1706.03762v1")),
               "ol": (200, json.dumps(LIBRARY).encode()),
               "citoid": (200, json.dumps(CITOID).encode())}  # fmt: skip
    httpd.respond = lambda path: answers.get(path.strip("/").split("/")[0], (404, b"{}"))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    httpd.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        default_transport(Request(httpd.url + "/probe"), 5)
    except NoAnswer as exc:  # pragma: no cover - depends on the machine
        httpd.shutdown()
        pytest.skip(f"loopback connections are not allowed here: {exc}")
    httpd.agents.clear()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_the_real_transport_looks_up_an_arxiv_and_an_isbn_key_and_writes_their_entries(
    project: Path, server
) -> None:
    """An ISBN-10 is looked up as the ISBN-13 it equals, and its entry is written under the
    key as typed. The three are sent the project's address and never the contact address,
    which goes to Crossref and NCBI alone."""
    keys = ("arxiv:1706.03762v1", "isbn:0-262-03384-4")
    _cite(project, "As read [@arxiv:1706.03762v1; @isbn:0-262-03384-4].")
    project_ = load_project(project)[0]
    services = lookup.Services(datacite=f"{server.url}/datacite/",
                               arxiv=f"{server.url}/arxiv/query",
                               open_library=f"{server.url}/ol/books",
                               citoid=f"{server.url}/citoid/")  # fmt: skip
    planned = [one for one in lookup.plan(project_) if one.citekey in keys]
    assert [one.citekey for one in planned] == list(keys)
    lookup.run(project_, planned, services=services,
               credentials=lookup.Credentials(contact=CONTACT),
               pacer=lookup.Pacer(sleep=lambda s: None), said=lambda line: None)  # fmt: skip
    assert read_record(project_, keys[1])["identifiers"] == {"isbn": "9780262033848"}
    for key in keys:
        assert read_record(project_, key)["schema"] == SCHEMA
    bib = (project / "literature" / "references.bib").read_text(encoding="utf-8")
    assert "@online{arxiv:1706.03762v1," in bib and "eprinttype = {arxiv}" in bib
    assert "@book{isbn:0-262-03384-4," in bib and "isbn = {9780262033848}" in bib
    assert {urlsplit(path).path.split("/")[1] for path, _ in server.agents} == {
        "datacite", "arxiv", "ol", "citoid"}
    for path, agent in server.agents:
        assert CONTACT not in agent
        assert agent.endswith(f"({URL})") is not path.startswith("/datacite/"), (path, agent)
    asked = [parse_qs(urlsplit(path).query) for path, _ in server.agents]
    assert {"id_list": ["1706.03762v1"]} in asked
    for path in (project / "literature" / "lookups").glob("*.yaml"):
        assert "127.0.0.1" not in path.read_text(encoding="utf-8")
        yaml.safe_load(path.read_text(encoding="utf-8"))
