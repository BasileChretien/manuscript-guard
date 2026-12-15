"""`sync-sources` on the web: each cited work Zotero has no copy of, its open copy, else its PDF
through this computer's access, else its abstract; and `--inbox`, the PDFs the user saved.

No test opens a connection to a service. The registries and the publishers answer from a table
keyed by URL, in the shapes OpenAlex and Crossref document, with fictional works; the real
transport is run against a server on a loopback port. The PDFs are written here
(`tests/proof_pdf.py`), so that what is read as their first pages is known.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from manuscript_guard import pdf_program
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.literature import copies, fetching, inbox, matching
from manuscript_guard.lookup import download
from manuscript_guard.lookup.http import NoAnswer, Request, Response
from manuscript_guard.zotero import client, reset_cache

sys.path.insert(0, str(Path(__file__).parent))
from proof_pdf import Piece, pdf  # noqa: E402

pytest.importorskip("pypdf", reason="the first pages of a PDF are read with pypdf here")

DOI = "10.5555/fictional.2021.001"
OTHER = "10.5555/fictional.2019.002"
TITLE = "Hepatic injury in a fictional national cohort"
CONTACT = "author@example.org"
TODAY = date(2026, 11, 6)
PLACES = fetching.Places(
    openalex="https://api.test/openalex/doi:",
    crossref="https://api.test/crossref/",
    europepmc="https://pmc.test/render",
    arxiv="https://arxiv.test/pdf/",
    resolver="https://doi.test/",
    wayback="https://wayback.test/available",
    archive="https://archive.test/web/",
)


@pytest.fixture(autouse=True)
def _fresh_client():
    reset_cache()
    yield
    reset_cache()


def article(*lines: str, pages: int = 1) -> bytes:
    """A PDF whose first page sets `lines`, one under another, and `pages - 1` pages after."""
    first = [Piece(56, 780 - 12 * at, text) for at, text in enumerate(lines)]
    rest = [[Piece(56, 780, f"Page {n}: the results, at length.")] for n in range(2, pages + 1)]
    return pdf([first, *rest])


THE_WORK = article("Journal of Examples 12 (2021) 101-109", "Hepatic injury in a fictional",
                   "national cohort", f"https://doi.org/{DOI}")  # fmt: skip
#: The work with its title and no DOI, as a copy at PubMed Central or arXiv may be.
TITLE_ONLY = article("Journal of Examples 12 (2021) 101-109", "Hepatic injury in a fictional",
                     "national cohort", "A. Fictional and B. Fictional")  # fmt: skip
ANOTHER = article("Imaginary Drug Safety Reports 7 (2019) 45-52",
                  "A disproportionality signal for a fictional drug class",
                  f"https://doi.org/{OTHER}")  # fmt: skip


def answer(status: int = 200, body: bytes | str | dict = b"", **headers: str) -> Response:
    if isinstance(body, dict):
        body = json.dumps(body)
    if isinstance(body, str):
        body = body.encode("utf-8")
    return Response(status, {k.replace("_", "-"): v for k, v in headers.items()}, body)


def pdf_answer(body: bytes) -> Response:
    return answer(200, body, Content_Type="application/pdf")


def page(body: str) -> Response:
    return answer(200, f"<html><head>{body}</head><body>Sign in</body></html>",
                  Content_Type="text/html; charset=utf-8")  # fmt: skip


class Table:
    """A transport that answers from a table of URLs, and keeps what it was sent. A URL it does
    not know is a 404, so that a test says every place a work is looked for."""

    def __init__(self, answers: dict[str, Response]) -> None:
        self.answers = answers
        self.sent: list[Request] = []

    def __call__(self, request: Request, timeout: float) -> Response:
        self.sent.append(request)
        return self.answers.get(request.base, answer(404, b"not here"))

    @property
    def asked(self) -> list[str]:
        return [request.base for request in self.sent]


def openalex(*, pdf_url: str | None = None, landing: str | None = None,
             version: str = "publishedVersion", pmcid: str | None = None,
             abstract: dict | None = None, is_oa: bool = True) -> Response:  # fmt: skip
    location = {"is_oa": is_oa, "pdf_url": pdf_url, "landing_page_url": landing,
                "version": version}  # fmt: skip
    record = {
        "id": "https://openalex.org/W1",
        "doi": f"https://doi.org/{DOI}",
        "title": TITLE,
        "open_access": {"is_oa": is_oa, "oa_url": (pdf_url or landing) if is_oa else None},
        "best_oa_location": location if is_oa else None,
        "locations": [location],
        "ids": {"pmcid": f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}"} if pmcid else {},
        "abstract_inverted_index": abstract,
    }
    return answer(200, record)


def crossref(abstract: str | None) -> Response:
    message = {"DOI": DOI, "title": [TITLE], **({"abstract": abstract} if abstract else {})}
    return answer(200, {"status": "ok", "message-type": "work", "message": message})


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    assert main(["init", str(root)]) == 0
    for one in (root / "manuscript").rglob("*.md"):
        one.unlink()
    return root


def cite(root: Path, **entries: dict[str, str]) -> None:
    """Cite each key, and write `references.bib` with its fields: an `@article`, or the type
    its field `@` names."""
    sentences = "\n\n".join(f"This was reported before [@{key}]." for key in entries)
    (root / "manuscript" / "main.md").write_text(f"# Introduction\n\n{sentences}\n", "utf-8")
    written = []
    for key, fields in entries.items():
        body = "".join(f"  {name} = {{{value}}},\n" for name, value in fields.items()
                       if name != "@")  # fmt: skip
        kind = fields.get("@", "article")
        written.append(f"@{kind}{{{key},\n{body}  year = {{2021}},\n}}\n")
    (root / "literature" / "references.bib").write_text("\n".join(written), "utf-8")


def empty_zotero(method: str, params, timeout: int = 20):
    """Better BibTeX for a library whose item has no attachment, as `test_sync_sources` has
    it: null for `item.attachments`."""
    return [{"id": 1, "name": "Mine"}] if method == "user.groups" else None


def sources(root: Path) -> Path:
    return root / "literature" / "sources"


def record(root: Path) -> dict:
    return yaml.safe_load((root / "literature" / copies.RECORD).read_text("utf-8"))["files"]


def sync(root: Path, table: Table, *, dry_run: bool = False):
    """`sync-sources` with Zotero holding nothing, and the web answering from `table`."""
    project = load_project(root)[0]
    works = fetching.works_of(project, copies.wanted_keys(project))
    with fetching.Fetcher(works, transport=table, places=PLACES) as web:
        outcomes = copies.sync(project, dry_run=dry_run, today=TODAY, fetch=lambda key: None,
                               web=web)  # fmt: skip
        wanted = fetching.still_wanted(project, copies.wanted_keys(project), web)
    return outcomes, wanted


# --------------------------------------------------------------- is the PDF the work?


def test_a_pdf_that_gives_the_doi_on_its_first_page_is_the_work() -> None:
    text = "Journal of Examples\nhttps://doi.org/10.5555/\nfictional.2021.001\nReceived 2020"
    assert matching.judged(b"%PDF-1.4", text, DOI, None).by == "doi"


def test_a_title_broken_across_lines_and_hyphens_is_found() -> None:
    text = "HEPATIC IN-\nJURY in a fictional\nnational  cohort\nA. Fictional"
    assert matching.judged(b"%PDF-1.4", text, None, "Hepatic injury in a fictional "
                           "{N}ational cohort").by == "title"  # fmt: skip


def test_a_doi_is_not_found_as_the_start_of_a_longer_one() -> None:
    text = f"doi: {DOI}2 and nothing else"
    assert matching.judged(b"%PDF-1.4", text, DOI, None).by is None


def test_a_doi_at_the_end_of_a_line_is_found_whatever_the_next_line_begins_with() -> None:
    assert matching.doi_in(f"See {DOI}\n{OTHER}", DOI)
    assert matching.doi_in("https://doi.org/10.5555/\nfictional.2021.001\n2021", DOI)


def test_another_paper_is_not_the_work(tmp_path: Path) -> None:
    path = tmp_path / "x.pdf"
    path.write_bytes(ANOTHER)
    shown = matching.shows(path, DOI, TITLE)
    assert shown.by is None and f"another DOI ({OTHER})" in shown.why


def test_metadata_that_names_another_doi_is_not_outweighed_by_the_doi_in_the_text() -> None:
    raw = b"%PDF-1.7\n<x:xmpmeta><prism:doi>10.5555/a.review</prism:doi></x:xmpmeta>"
    shown = matching.judged(raw, f"As reported ({DOI})", DOI, TITLE)
    assert shown.by is None and "10.5555/a.review" in shown.why
    raw_ours = raw.replace(b"10.5555/a.review", DOI.encode())
    assert matching.judged(raw_ours, "", DOI, TITLE).by == "doi"


def test_a_short_title_is_no_evidence() -> None:
    assert matching.title_key("Editorial") is None
    assert matching.judged(b"%PDF-1.4", "Editorial", None, "Editorial").by is None


def test_a_page_saved_under_a_pdf_name_is_not_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "x.pdf"
    path.write_bytes(b"<html>Sign in</html>")
    assert "not a PDF" in matching.shows(path, DOI, TITLE).why


# --------------------------------------------------------------- the download itself


def test_redirects_are_followed_over_https_and_refused_to_http() -> None:
    table = Table({
        "https://doi.test/a": answer(302, Location="https://publisher.test/a"),
        "https://publisher.test/a": answer(301, Location="/a.pdf"),
        "https://publisher.test/a.pdf": pdf_answer(THE_WORK),
        "https://doi.test/b": answer(302, Location="http://publisher.test/b.pdf"),
    })  # fmt: skip
    got = download.get("https://doi.test/a", table)
    assert got.url == "https://publisher.test/a.pdf" and got.body == THE_WORK
    with pytest.raises(NoAnswer, match="not https"):
        download.get("https://doi.test/b", table)
    assert "http://publisher.test/b.pdf" not in table.asked


def test_a_redirect_loop_is_cut_off() -> None:
    table = Table({"https://loop.test/": answer(302, Location="https://loop.test/")})
    with pytest.raises(NoAnswer, match="more than"):
        download.get("https://loop.test/", table)
    assert len(table.sent) == download.MAX_HOPS + 1


def test_the_real_transport_sends_nothing_while_the_suite_forbids_it() -> None:
    with pytest.raises(download.Offline):
        download.default_transport(Request("https://example.org/"), 1.0)


def test_the_real_transport_caps_the_size_and_names_no_one(monkeypatch) -> None:
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - the name http.server calls
            seen.append(dict(self.headers))
            body = b"%PDF-1.4\n" + b"x" * 4096
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.delenv(download.NO_NETWORK, raising=False)
    monkeypatch.setattr(download, "MAX_BYTES", 1024)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/a.pdf"
        with pytest.raises(NoAnswer, match="over the"):
            download.get(url, download.session(local=True), local=True)
        monkeypatch.setattr(download, "MAX_BYTES", 1 << 20)
        assert download.get(url, download.session(local=True),
                            local=True).body.startswith(b"%PDF-")
    finally:
        server.shutdown()
    agent = {k.lower(): v for k, v in seen[0].items()}["user-agent"]
    assert agent == download.AGENT and "@" not in agent and "mailto" not in agent


# --------------------------------------------------------------- an open copy


def test_an_open_copy_is_downloaded_filed_and_recorded(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    (outcome,), wanted = sync(paper, table)

    assert outcome.status == copies.COPIED and "downloaded" in outcome.said
    assert "an open copy (published version), from repository.test" in outcome.said
    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == THE_WORK
    entry = record(paper)["hepatic2021.pdf"]
    assert {k: entry[k] for k in ("key", "from", "url", "doi", "matched", "version")} == {
        "key": "hepatic2021", "from": "open", "url": "https://repository.test/hepatic.pdf",
        "doi": DOI, "matched": "doi", "version": "published"}  # fmt: skip
    assert wanted == []
    assert not any(PLACES.resolver in url for url in table.asked), "no publisher asked"


def test_a_landing_page_is_followed_to_the_pdf_it_names_once(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    meta = '<meta content="/files/hepatic.pdf" name="citation_pdf_url">'
    table = Table({
        PLACES.openalex + DOI: openalex(landing="https://repository.test/record/1"),
        "https://repository.test/record/1": page(meta),
        "https://repository.test/files/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert record(paper)["hepatic2021.pdf"]["url"] == "https://repository.test/record/1"


def test_a_pubmed_central_copy_is_taken_by_the_pmcid(paper: Path) -> None:
    """The copy prints the work's DOI, as a PMC copy does (round 2 of #565: a copy was given
    with no DOI on it, which hid the copy's own DOI being refused)."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "pmcid": "PMC1234567"})
    url = f"{PLACES.europepmc}?accid=PMC1234567&blobtype=pdf"
    table = Table({url: pdf_answer(THE_WORK), PLACES.crossref + DOI: crossref(None)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED and "from pmc.test" in outcome.said
    assert record(paper)["hepatic2021.pdf"]["matched"] == "doi"


def test_a_copy_with_no_doi_is_taken_by_its_title(paper: Path) -> None:
    cite(paper, nodoi2020={"title": TITLE, "pmcid": "PMC1234567"})
    url = f"{PLACES.europepmc}?accid=PMC1234567&blobtype=pdf"
    table = Table({url: pdf_answer(TITLE_ONLY)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert record(paper)["nodoi2020.pdf"]["matched"] == "title"
    assert "doi" not in record(paper)["nodoi2020.pdf"]


@pytest.mark.parametrize(("printed", "kept"), [("A. Fictional and B. Fictional", True),
                                               ("doi: 10.1101/2020.01.01.123", False)])
def test_a_version_openalex_did_not_label_is_kept_by_its_title(
    paper: Path, printed: str, kept: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through"): a reprint with other page numbers, which
    OpenAlex calls the published version, is kept by its title while it prints no DOI of its
    own, and recorded as the published version; one that prints its own DOI is refused."""
    # The work's pages are 101 to 109, and the reprint's nine pages are printed as 1-9.
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "pages": "101--109"})
    reprint = article("Reprinted in Examples Reprinted 3 (2023) 1-9",
                      "Hepatic injury in a fictional", "national cohort", printed, pages=9)
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/reprint.pdf"),
        "https://repository.test/reprint.pdf": pdf_answer(reprint),
        PLACES.crossref + DOI: crossref(None),
    })  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert (outcome.status == copies.COPIED) is kept, outcome.said
    if kept:
        entry = record(paper)["hepatic2021.pdf"]
        assert (entry["matched"], entry["version"]) == ("title", "published")
    else:
        assert not (sources(paper) / "hepatic2021.pdf").exists()


def test_an_arxiv_copy_is_taken_by_its_identifier(paper: Path) -> None:
    cite(paper, preprint2021={"title": TITLE, "eprint": "2101.01234", "archiveprefix": "arXiv"})
    table = Table({PLACES.arxiv + "2101.01234": pdf_answer(TITLE_ONLY)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED and "submitted version" in outcome.said
    assert record(paper)["preprint2021.pdf"]["version"] == "submitted"


def test_an_open_copy_that_is_another_paper_is_not_kept(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/wrong.pdf"),
        "https://repository.test/wrong.pdf": pdf_answer(ANOTHER),
        PLACES.crossref + DOI: crossref(None),
    })  # fmt: skip
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert "not shown to be the work" in outcome.said
    assert not (sources(paper) / "hepatic2021.pdf").exists()
    assert [one.key for one in wanted] == ["hepatic2021"]


# --------------------------------------------------------------- the publisher, from here


def test_the_publishers_pdf_is_kept_where_this_computer_has_access(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "pages": "101--109"})
    table = Table({
        PLACES.openalex + DOI: openalex(is_oa=False),
        PLACES.resolver + DOI: answer(302, Location="https://publisher.test/article/1"),
        "https://publisher.test/article/1": page(
            '<meta name="citation_pdf_url" content="https://publisher.test/article/1.pdf">'),
        "https://publisher.test/article/1.pdf": pdf_answer(article(TITLE, DOI, pages=9)),
    })  # fmt: skip
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.COPIED and "through this computer's access" in outcome.said
    entry = record(paper)["hepatic2021.pdf"]
    assert entry["from"] == "publisher" and entry["url"] == PLACES.resolver + DOI
    assert wanted == []


@pytest.mark.parametrize(
    "publisher",
    [page("<title>Purchase this article</title>"),
     # A bot check (Known gaps, "What `sync-sources` fetches from the web is held to the
     # work's DOI or title"): the challenge page this computer is answered with, not kept.
     answer(403, "<html><head><title>Just a moment...</title></head><body>Checking your "
            "browser before accessing publisher.test</body></html>",
            Content_Type="text/html; charset=utf-8")],
    ids=["paywall", "bot-check"],
)  # fmt: skip
def test_a_paywall_page_is_not_kept_and_the_abstract_is_written(
    paper: Path, publisher: Response
) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    abstract = ("<jats:title>Abstract</jats:title><jats:p>Liver injury was rare &amp; "
                "mostly mild.</jats:p>")  # fmt: skip
    table = Table({
        PLACES.openalex + DOI: openalex(is_oa=False),
        PLACES.resolver + DOI: answer(302, Location="https://publisher.test/article/1"),
        "https://publisher.test/article/1": publisher,
        PLACES.crossref + DOI: crossref(abstract),
    })  # fmt: skip
    (outcome,), wanted = sync(paper, table)

    assert not (sources(paper) / "hepatic2021.pdf").exists()
    written = (sources(paper) / "hepatic2021.abstract.txt").read_text("utf-8")
    assert written == f"{TITLE}\n\nLiver injury was rare & mostly mild.\n"
    assert outcome.status == copies.COPIED and "abstract only, as Crossref" in outcome.said
    entry = record(paper)["hepatic2021.abstract.txt"]
    assert entry["from"] == "abstract" and entry["url"] == PLACES.crossref + DOI
    (one,) = wanted
    assert one.abstract and one.link == f"https://doi.org/{DOI}"
    if publisher.status == 200:
        assert any("gave a page, not the PDF" in why for why in one.why)
    lines = fetching.asked(wanted)
    assert "--inbox" in lines[0] and f"@hepatic2021: https://doi.org/{DOI}" in lines[1]


def test_a_first_page_preview_is_not_kept(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "pages": "101--109"})
    table = Table({
        PLACES.openalex + DOI: openalex(is_oa=False),
        PLACES.resolver + DOI: pdf_answer(THE_WORK),
    })  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.NO_COPY and "a preview, most likely" in outcome.said


@pytest.mark.parametrize("pages", ["e0245", None], ids=["article-number", "no-pages"])
def test_a_first_page_preview_of_a_work_with_no_page_range_is_kept(
    paper: Path, pages: str | None
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through", its point "The preview test needs a page
    range"): with an article number for its pages, or none, a work's one-page preview is
    kept as its copy, where a range of nine pages refuses it
    (`test_a_first_page_preview_is_not_kept`)."""
    fields = {"title": TITLE, "doi": DOI, **({"pages": pages} if pages else {})}
    cite(paper, hepatic2021=fields)
    table = Table({
        PLACES.openalex + DOI: openalex(is_oa=False),
        PLACES.resolver + DOI: pdf_answer(THE_WORK),
    })  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED, outcome.said
    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == THE_WORK


def test_openalex_s_abstract_stands_in_where_crossref_has_none(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    index = {"Liver": [0], "injury": [1], "was": [2], "rare.": [3]}
    table = Table({
        PLACES.openalex + DOI: openalex(is_oa=False, abstract=index),
        PLACES.crossref + DOI: crossref(None),
    })  # fmt: skip
    sync(paper, table)
    text = (sources(paper) / "hepatic2021.abstract.txt").read_text("utf-8")
    assert text.endswith("Liver injury was rare.\n")
    assert table.asked.count(PLACES.openalex + DOI) == 1, "OpenAlex is asked once a work"


# --------------------------------------------------------------- what is never done


def test_a_work_with_a_copy_is_not_looked_for_again(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    sync(paper, table)
    again = Table({})
    (outcome,), _ = sync(paper, again)
    assert again.sent == [] and outcome.status == copies.STORED


def test_an_authors_abstract_is_never_written_over(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    sources(paper).mkdir(parents=True, exist_ok=True)
    mine = sources(paper) / "hepatic2021.abstract.txt"
    mine.write_text("The abstract as I copied it.", "utf-8")
    table = Table({PLACES.crossref + DOI: crossref("<jats:p>Another text.</jats:p>")})
    outcomes, _ = sync(paper, table)
    assert mine.read_text("utf-8") == "The abstract as I copied it."
    assert any(one.status == copies.KEPT for one in outcomes)
    assert record(paper)["hepatic2021.abstract.txt"]["from"] == copies.FROM_AUTHOR


def test_with_no_network_allowed_nothing_more_is_asked(paper: Path) -> None:
    cite(paper, one2021={"title": TITLE, "doi": DOI}, two2019={"title": TITLE, "doi": OTHER})

    class Refusing(Table):
        def __call__(self, request, timeout):
            self.sent.append(request)
            raise download.Offline("no request may leave")

    table = Refusing({})
    outcomes, wanted = sync(paper, table)
    assert len(table.sent) == 1
    assert all("not looked for on the web: no request may leave" in o.said for o in outcomes)
    assert [one.key for one in wanted] == ["one2021", "two2019"]


def test_a_work_known_by_its_pmid_alone_is_not_asked_for(paper: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through"): PubMed's abstract is not asked for. The
    work is left wanted, with why."""
    cite(paper, page2020={"title": TITLE, "pmid": "31000001"})
    table = Table({})
    (outcome,), wanted = sync(paper, table)
    assert table.asked == []
    assert outcome.status == copies.NO_COPY
    assert [(one.key, one.why) for one in wanted] == [
        ("page2020", ("no DOI, PMCID, arXiv identifier or web address to look for a copy by",))]


def test_a_dry_run_asks_the_web_nothing(paper: Path, monkeypatch, capsys) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({})
    monkeypatch.setattr(download, "session", lambda: table)
    monkeypatch.setattr(client, "rpc", empty_zotero)
    assert main(["sync-sources", str(paper), "--dry-run"]) == 0
    assert "Nothing was looked for on the web (--dry-run)" in capsys.readouterr().out
    assert main(["sync-sources", str(paper), "--no-fetch"]) == 0
    assert table.sent == []


def test_zotero_not_running_stops_the_run_before_the_web_is_asked(
    paper: Path, monkeypatch, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through"): Zotero not running stops the run, and
    nothing is asked of the web, where an open copy was there to fetch."""
    from manuscript_guard.zotero import ZoteroUnavailable

    def down(method: str, params, timeout: int = 20):
        raise ZoteroUnavailable("could not reach Better BibTeX. Is Zotero running?")

    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        "https://api.openalex.org/works/doi:" + DOI:
            openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    monkeypatch.setattr(download, "session", lambda: table)
    monkeypatch.setattr(client, "rpc", down)
    assert main(["sync-sources", str(paper)]) == 2
    assert "Is Zotero running?" in capsys.readouterr().err
    assert table.sent == []
    assert not (sources(paper) / "hepatic2021.pdf").exists()


def test_sync_sources_fetches_by_default_and_sends_no_address(paper, monkeypatch, capsys):
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    monkeypatch.setenv("MANUSCRIPT_GUARD_CONTACT", CONTACT)
    table = Table({
        "https://api.openalex.org/works/doi:" + DOI:
            openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    monkeypatch.setattr(download, "session", lambda: table)
    monkeypatch.setattr(client, "rpc", empty_zotero)
    assert main(["sync-sources", str(paper)]) == 0
    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == THE_WORK
    assert "downloaded literature/sources/hepatic2021.pdf" in capsys.readouterr().out
    for sent in table.sent:
        assert CONTACT not in sent.url and CONTACT not in repr(dict(sent.headers))


# --------------------------------------------------------------- the inbox


def inbox_sync(root: Path, folder: Path):
    project = load_project(root)[0]
    offered = inbox.offer(project, folder)
    return copies.sync(project, today=TODAY, offered=offered), offered


def test_a_saved_pdf_is_filed_under_the_work_it_shows(paper: Path, tmp_path: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI}, signal2019={"title": "x", "doi": OTHER})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "1-s2.0-S0000000000000001-main.pdf").write_bytes(THE_WORK)
    (downloads / "unrelated.pdf").write_bytes(article("Minutes of a meeting about nothing"))
    (downloads / "login.pdf").write_bytes(b"<html>Sign in</html>")
    (downloads / "older").mkdir()
    (downloads / "older" / "signal.pdf").write_bytes(ANOTHER)
    outcomes, offered = inbox_sync(paper, downloads)

    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == THE_WORK
    entry = record(paper)["hepatic2021.pdf"]
    assert (entry["from"], entry["matched"], entry["doi"]) == ("inbox", "doi", DOI)
    assert not (sources(paper) / "signal2019.pdf").exists(), "a subfolder is not read"
    lines = copies.report(outcomes, offered=offered)
    assert any("1 PDF in the folder shows no cited work" in line for line in lines)
    assert any("login.pdf does not begin with %PDF-" in line for line in lines)


def test_a_saved_pdf_that_shows_two_cited_works_is_filed_for_neither(paper, tmp_path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI}, signal2019={"title": "x", "doi": OTHER})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "review.pdf").write_bytes(article("A review", DOI, OTHER))
    outcomes, _ = inbox_sync(paper, downloads)
    assert not list(sources(paper).glob("*.pdf"))
    assert all("another DOI" in one.said or "several cited works" in one.said
               for one in outcomes), outcomes


@pytest.mark.parametrize(
    "pages",
    [
        [[Piece(56, 780, "Imaginary Letters 3 (2022) 1-2"),
          Piece(56, 768, "A letter on something else entirely")],
         [Piece(56, 780, f"[1] Fictional C. A signal. https://doi.org/{OTHER}")]],
        [[Piece(56, 780, "Imaginary Letters 3 (2022) 1-2"),
          Piece(56, 768, f"As Fictional reported (https://doi.org/{OTHER}), we wrote.")]],
    ],
    ids=["second-page-only", "first-page-no-metadata"],
)  # fmt: skip
def test_a_paper_that_names_a_cited_work_s_doi_alone_is_filed_as_that_work(
    paper: Path, tmp_path: Path, pages: list
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through"): another paper, which names a cited
    work's DOI on its second page only, or on its first with no DOI in its metadata, and no
    other DOI, is filed by `--inbox` as that work."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI}, signal2019={"title": "x", "doi": OTHER})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "letter.pdf").write_bytes(pdf(pages))
    inbox_sync(paper, downloads)
    assert (sources(paper) / "signal2019.pdf").read_bytes() == pdf(pages)
    entry = record(paper)["signal2019.pdf"]
    assert (entry["from"], entry["matched"]) == ("inbox", "doi")
    assert not (sources(paper) / "hepatic2021.pdf").exists()


def test_the_inbox_flag_needs_a_folder(paper: Path, capsys) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    assert main(["sync-sources", str(paper), "--inbox", str(paper / "nowhere"), "--no-fetch"]) == 2
    assert "is not a folder" in capsys.readouterr().err


# --------------------------------------------------------------- what reads the copies


def test_a_fetched_copy_is_read_as_the_works_by_g7_and_the_checker_page(paper: Path) -> None:
    from manuscript_guard.checking.produce import _reference_items
    from manuscript_guard.contracts.literature import load_literature
    from manuscript_guard.literature.sources import stored_files

    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({PLACES.openalex + DOI: openalex(is_oa=False),
                   PLACES.crossref + DOI: crossref("<jats:p>Liver injury was rare.</jats:p>")})
    sync(paper, table)
    folder = sources(paper)
    assert [p.name for p in stored_files(folder, "hepatic2021")] == ["hepatic2021.abstract.txt"]
    project = load_project(paper)[0]
    literature, _ = load_literature(project.path("literature"))
    items = _reference_items(project, literature)
    (item,) = [one for one in items if "hepatic2021" in one["title"]]
    rows = dict(item["evidence"][0]["rows"])
    assert rows["Stored copy"] == "hepatic2021.abstract.txt"



# --------------------------------------------------------------- round 1 of #565


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:23119/better-bibtex/json-rpc", "http://127.0.0.1:9/x",
    "https://127.0.0.1/x.pdf", "https://localhost/x.pdf", "https://[::1]/x.pdf",
    "https://192.168.1.1/x.pdf", "https://10.0.0.5/x.pdf", "https://169.254.169.254/latest",
    "https://[fe80::1]/x.pdf", "http://publisher.test/x.pdf", "https://[x/a.pdf",
])  # fmt: skip
def test_no_link_to_this_machine_or_its_network_is_asked(url: str) -> None:
    """Round 1 of #565: plain http to this machine, which is how the tests answer, and https
    to any address were allowed, so a publisher's redirect could reach Zotero's port or a
    router. The tests' exception is a flag now, and no address of this machine or its network
    is asked for."""
    assert not download.allowed(url)


def test_this_machine_is_asked_only_where_a_test_says_so() -> None:
    assert download.allowed("http://127.0.0.1:8000/a.pdf", local=True)
    assert not download.allowed("http://127.0.0.1:8000/a.pdf")


def test_a_redirect_to_this_machine_is_not_followed() -> None:
    table = Table({"https://doi.test/b": answer(302, Location="http://127.0.0.1:9/x"),
                   "https://doi.test/c": answer(302, Location="https://10.1.2.3/x")})
    for url in ("https://doi.test/b", "https://doi.test/c"):
        with pytest.raises(NoAnswer):
            download.get(url, table)
    assert table.asked == ["https://doi.test/b", "https://doi.test/c"]


def test_a_name_that_resolves_to_this_network_is_not_asked(monkeypatch) -> None:
    """The name is resolved before each request, every hop, and a private, loopback or
    link-local address refused: `allowed` sees only the name."""
    import socket

    monkeypatch.delenv(download.NO_NETWORK, raising=False)
    asked: list[str] = []

    def resolve(host, *args, **kwargs):
        asked.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", 443))]

    def no_connection(*args, **kwargs):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", no_connection)
    with pytest.raises(NoAnswer, match="this computer's own network"):
        download.default_transport(Request("https://intranet.example/x.pdf"), 1.0)
    assert asked == ["intranet.example"]


@pytest.mark.parametrize("bad", ["pdf_url", "location", "meta"])
def test_a_malformed_link_lists_the_work_as_wanted_and_the_run_goes_on(paper, bad) -> None:
    """Round 1 of #565: `https://[x/a.pdf` raised ValueError out of `urlsplit` and stopped the
    run, and the works after it were not tried."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI}, other2019={"title": TITLE, "doi": OTHER})
    broken = "https://[x/a.pdf"
    answers = {PLACES.crossref + DOI: crossref(None)}
    if bad == "pdf_url":
        answers[PLACES.openalex + DOI] = openalex(pdf_url=broken)
    elif bad == "location":
        answers[PLACES.openalex + DOI] = openalex(pdf_url="https://repository.test/a.pdf")
        answers["https://repository.test/a.pdf"] = answer(302, Location=broken)
    else:
        answers[PLACES.openalex + DOI] = openalex(landing="https://repository.test/r")
        answers["https://repository.test/r"] = page(f'<meta name="citation_pdf_url" '
                                                    f'content="{broken}">')
    table = Table(answers)
    outcomes, wanted = sync(paper, table)
    assert [one.key for one in wanted] == ["hepatic2021", "other2019"]
    assert any(PLACES.openalex + OTHER == url for url in table.asked), "the next work is tried"


def test_a_title_in_the_running_text_is_not_the_title() -> None:
    """Round 1 of #565: a title anywhere on the first two pages was evidence, so a paper whose
    abstract used the cited review's title as a phrase was filed as the review."""
    text = ("Journal of Other Things\nA cohort of adults\nBackground: we studied hepatic "
            "injury in a fictional national cohort of adults, and found little.\n")
    assert matching.judged(b"%PDF-1.4", text, None, TITLE).by is None


def test_a_title_set_beside_a_running_head_is_found_and_an_unlisted_head_is_not_known(
    paper: Path,
) -> None:
    """A title on one line with a running head beside it, two or more spaces apart, is found
    as it is on lines of its own (athlete-leakage-study A6; it was a known gap). A head other
    than those listed, "Online Appendix", or "Data Supplement" further down, is not known
    (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held to the work's
    DOI or title, not read through"), so the document is taken for the work where
    "Supplementary Appendix" refuses it."""
    beside = "Hepatic injury in a fictional national cohort        J Examples 12:101\nA. Fictional"
    assert matching.judged(b"%PDF-1.4", beside, None, TITLE).by == "title"
    alone = "J Examples 12:101\nHepatic injury in a fictional national cohort\nA. Fictional"
    assert matching.judged(b"%PDF-1.4", alone, None, TITLE).by == "title"
    # Fetched, such a copy is kept, where pdftotext sets the two apart.
    cite(paper, nodoi2020={"title": TITLE, "pmcid": "PMC1234567"})
    url = f"{PLACES.europepmc}?accid=PMC1234567&blobtype=pdf"
    headed = pdf([[Piece(56, 780, "Hepatic injury in a fictional national cohort"),
                   Piece(420, 780, "J Examples 12:101"), Piece(56, 768, "A. Fictional")]])
    staged = paper / "headed.pdf"
    staged.write_bytes(headed)
    read = matching.first_pages(staged) or ""
    assert any("cohort" in line and "J Examples" in line for line in read.splitlines()), read
    staged.unlink()
    (outcome,), wanted = sync(paper, Table({url: pdf_answer(headed)}))
    if any("cohort  " in line and "J Examples" in line for line in read.splitlines()):
        # pdftotext sets the two pieces apart, as the page does.
        assert outcome.status == copies.COPIED and (sources(paper) / "nodoi2020.pdf").exists()
        assert wanted == []
    else:
        # pypdf runs them together, a space apart, and the title is not found.
        assert outcome.status == copies.NO_COPY
        assert [one.key for one in wanted] == ["nodoi2020"]
    title = "Hepatic injury in a fictional\nnational cohort\n"
    for document in (f"Online Appendix\n{title}doi: {DOI}",
                     f"{title}Data Supplement\ndoi: {DOI}"):  # fmt: skip
        assert matching.judged(b"%PDF-1.4", document, DOI, TITLE).by == "doi", document
    listed = matching.judged(b"%PDF-1.4", f"Supplementary Appendix\n{title}doi: {DOI}", DOI,
                             TITLE)  # fmt: skip
    assert listed.by is None and "a supplement" in listed.why


# ----------------------------------------------- athlete-leakage-study A6: the inbox's misses

#: The title as arXiv's PDF sets it under `pdftotext -layout`: its identifier, printed up the
#: left margin, on the title's first line, and the rest of the title under the title.
ARXIV_STAMPED = (
    "arXiv:2105.01234v2 [stat.ME] 3 May 2021  HEPATIC INJURY IN A FICTIONAL NATIONAL\n"
    + " " * 60 + "COHORT\n\n" + " " * 44 + "A. Fictional, B. Fictional\n"
)
#: The title as an APA journal's PDF sets it: the publisher's notice up the left margin, the
#: title on its first line, far to the right.
APA_STAMPED = (
    " " * 90 + "Journal of Examples\n"
    + "This document is copyrighted by the Society of Examples." + " " * 30
    + "Hepatic Injury in a Fictional National Cohort\n"
    + "   This article is intended solely for the personal use of the user.\n"
    + " " * 100 + "A. Fictional\n"
)
#: The title in the left column, the right one running beside each of its lines.
COLUMNED = (
    "Hepatic injury in a                         the cohort was followed for ten years and\n"
    "fictional national                          each event was reviewed by two readers who\n"
    "cohort                                      did not know the exposure. Of the events\n"
    "A. Fictional, B. Fictional                  that were reviewed, most were confirmed.\n"
)


@pytest.mark.parametrize("text", [ARXIV_STAMPED, APA_STAMPED, COLUMNED],
                         ids=["arxiv stamp", "publisher's notice", "second column"])
def test_a_title_with_a_stamp_or_a_column_beside_it_is_found(text: str) -> None:
    """athlete-leakage-study A6: the inbox missed Rekesh 2023, Liu 2021 and Wang 2024 (arXiv's
    stamp), Gross 1993 (APA's notice) and, once its first page was read past, Aviezer 2012 (a
    second column): each line held the title and something else, so no line was the title."""
    assert matching.judged(b"%PDF-1.4", text, None, TITLE).by == "title"
    assert matching.judged(b"%PDF-1.4", text, DOI, TITLE).by == "title"


def test_a_title_in_a_column_s_sentence_is_not_a_title() -> None:
    text = ("Methods and data                     We reviewed hepatic injury in a fictional\n"
            "were taken from the register         national cohort with each reader.\n")
    assert matching.judged(b"%PDF-1.4", text, None, TITLE).by is None


def test_a_title_set_off_by_two_spaces_in_a_sentence_is_read_as_a_title() -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through"): a justified line that sets the title off
    by two spaces on each side is read as three pieces, and the middle one as the title."""
    text = "We reviewed  hepatic injury in a fictional national cohort  with each reader.\n"
    assert matching.judged(b"%PDF-1.4", text, None, TITLE).by == "title"


#: The first page of a Science report: the end of the article before it in the issue, with
#: that article's DOI, then the report's title and its authors.
AFTER_ANOTHER = (
    "12. E. Example et al., Immunity 27, 670 (2007).        Received 3 September 2012\n"
    "13. F. Example et al., Immunity 31, 309 (2009).        10.5555/other.2020.9\n"
    "\n"
    "Hepatic injury in a fictional                          was followed for ten years\n"
    "national cohort                                        and each event reviewed.\n"
    "A. Fictional,1* B. Fictional2\n"
)


def test_a_report_under_the_end_of_the_article_before_it_is_the_work_where_its_doi_comes_later(
) -> None:
    """athlete-leakage-study A6: Aviezer 2012 was refused because its first page gives the DOI
    of the article before it, printed above its title; its own DOI is on its last page. Another
    DOI under the title, or no DOI of the work's further on, refuses it still (Basile,
    2026-12-11)."""
    later = "Supplementary Materials\nwww.example.org\n" + f"doi: {DOI}\n"
    shown = matching.judged(b"%PDF-1.4", AFTER_ANOTHER, DOI, TITLE, lambda: later)
    assert shown.by == "title", shown
    for not_later in (None, lambda: "Supplementary Materials\n", lambda: None):
        refused = matching.judged(b"%PDF-1.4", AFTER_ANOTHER, DOI, TITLE, not_later)
        assert refused.by is None and "10.5555/other.2020.9" in refused.why
    under = AFTER_ANOTHER + "https://doi.org/10.5555/third.2021.4\n"
    assert matching.judged(b"%PDF-1.4", under, DOI, TITLE, lambda: later).by is None
    asked: list[str] = []
    printed = f"Journal of Examples\nHepatic injury in a fictional\nnational cohort\ndoi: {DOI}\n"
    assert matching.judged(b"%PDF-1.4", printed, DOI, TITLE,
                           lambda: asked.append("later") or later).by == "doi"  # fmt: skip
    assert asked == [], "the later pages are read only where another DOI is above the title"


#: A supplement whose running head sets its title beside a page number, over its head
#: (round 1 of #1067).
SUPPLEMENT_UNDER = (
    "Hepatic injury in a fictional national cohort          Page 1 of 14\n"
    "Supporting Information\n"
    "A. Fictional and B. Fictional\n"
    "Table S1. Baseline\n"
)


def test_a_supplement_whose_head_is_under_its_title_is_not_the_work() -> None:
    """Round 1 of #1067: the head is read under a found title as well as above it, whether
    the title is beside a running head or alone on its lines, with no DOI or the work's DOI
    below; a work whose title names the head word is the work."""
    alone = SUPPLEMENT_UNDER.replace("          Page 1 of 14", "")
    erratum = alone.replace("Supporting Information\n", "A. Fictional and B. Fictional\nErratum\n")
    for text in (SUPPLEMENT_UNDER, alone, erratum):
        for doi, given in ((None, ""), (DOI, f"https://doi.org/{DOI}\n")):
            shown = matching.judged(b"%PDF-1.4", text + given, doi, TITLE)
            assert shown.by is None and "its head says it is" in shown.why, (text, shown)
    named = "Supporting information for a fictional national cohort"
    text = f"{named}\nA. Fictional and B. Fictional\nSupporting Information\n"
    assert matching.judged(b"%PDF-1.4", text, None, named).by == "title"


def test_the_end_of_the_article_before_a_report_is_not_its_head() -> None:
    """Round 1 of #1067: the article before a report ends with its supplement's address above
    its DOI; that is not the report's head. The work's DOI on the second page keeps it too."""
    tail = AFTER_ANOTHER.replace(
        "13. F. Example", "Supplementary Materials        www.example.org/suppl\n13. F. Example")
    later = f"doi: {DOI}\n"
    assert matching.judged(b"%PDF-1.4", tail, DOI, TITLE, lambda: later).by == "title"
    second = tail + f"\fThe results, at length. doi: {DOI}\n"
    assert matching.judged(b"%PDF-1.4", second, DOI, TITLE, lambda: None).by == "doi"


def test_a_pdf_of_no_pages_has_empty_first_pages_and_no_later_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #1067: pypdf reading a PDF of no pages gives "", as before A6, so that
    `judged` does not say nothing reads a PDF's text; its later pages are None."""
    import pypdf

    class Empty:
        pages: list = []

        def __init__(self, path: str) -> None:
            pass

    monkeypatch.setattr(pdf_program, "program", lambda: None)
    monkeypatch.setattr(pypdf, "PdfReader", Empty)
    path = tmp_path / "empty.pdf"
    path.write_bytes(b"%PDF-1.4\n")
    assert matching.first_pages(path) == ""
    assert matching.later_pages(path) is None
    assert "nothing on this computer" not in matching.shows(path, DOI, TITLE).why


def test_a_saved_report_under_another_article_is_filed_by_its_title(paper, tmp_path) -> None:
    """Saved in the inbox, the PDF is read to its end, and filed under the work."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    first = ["13. F. Example et al., Immunity 31, 309 (2009).", "10.5555/other.2020.9",
             "Hepatic injury in a fictional", "national cohort", "A. Fictional and B. Fictional"]
    saved = pdf([[Piece(56, 780 - 14 * at, line) for at, line in enumerate(first)],
                 [Piece(56, 780, "The results, at length.")],
                 [Piece(56, 780, "Supplementary Materials"), Piece(56, 766, f"doi: {DOI}")]])
    (downloads / "science.pdf").write_bytes(saved)
    inbox_sync(paper, downloads)
    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == saved
    assert "doi" in (matching.later_pages(sources(paper) / "hepatic2021.pdf") or "")


def test_a_title_is_no_evidence_where_the_metadata_names_another_doi() -> None:
    raw = b"%PDF-1.7\n<prism:doi>10.5555/someone.else</prism:doi>"
    text = "Hepatic injury in a fictional\nnational cohort\nA. Fictional"
    shown = matching.judged(raw, text, DOI, TITLE)
    assert shown.by is None and "10.5555/someone.else" in shown.why


def test_a_title_is_no_evidence_where_the_first_page_gives_another_doi() -> None:
    text = "Hepatic injury in a fictional\nnational cohort\nhttps://doi.org/10.5555/someone.else"
    assert matching.judged(b"%PDF-1.4", text, DOI, TITLE).by is None
    assert matching.judged(b"%PDF-1.4", text, None, TITLE).by is None


def test_a_lancet_doi_in_the_metadata_is_read_whole() -> None:
    doi = "10.1016/s0140-6736(20)30183-5"
    raw = b"%PDF-1.7\n<prism:doi>10.1016/S0140-6736(20)30183-5</prism:doi>"
    assert matching.metadata_dois(raw) == {doi}
    assert matching.judged(raw, "", doi, None).by == "doi"


def test_a_supplements_doi_is_not_the_works() -> None:
    """PLoS names a supplement `<doi>.s001`: that is another DOI, not the work's."""
    assert not matching.doi_in(f"https://doi.org/{DOI}.s001", DOI)
    assert matching.doi_in(f"doi: {DOI}.\nReceived 2020", DOI)


@pytest.mark.parametrize("head", [
    "Supplementary Appendix", "Supplement to: Fictional A. Hepatic injury.",
    "Supporting Information", "Correction to: Hepatic injury in a fictional national cohort",
    "Erratum", "In reply", "Reply to the letter by Smith",
])  # fmt: skip
def test_a_document_about_the_work_is_not_filed_as_the_work(paper, tmp_path, head) -> None:
    """Round 1 of #565: a supplement, a correction or a reply shows the work's DOI and title,
    and was filed as its full text. Import refuses rather than guesses."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "appendix.pdf").write_bytes(article(head, "Hepatic injury in a fictional",
                                                     "national cohort", f"doi: {DOI}"))
    outcomes, _ = inbox_sync(paper, downloads)
    assert not (sources(paper) / "hepatic2021.pdf").exists()
    assert any("not the work itself" in one.said for one in outcomes), outcomes


def test_a_work_whose_own_title_says_reply_is_still_filed(paper, tmp_path) -> None:
    title = "In reply: hepatic injury in a fictional national cohort"
    cite(paper, reply2021={"title": title, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "r.pdf").write_bytes(article("In reply: hepatic injury in a fictional",
                                              "national cohort", f"doi: {DOI}"))
    inbox_sync(paper, downloads)
    assert (sources(paper) / "reply2021.pdf").exists()


def test_a_preview_saved_in_the_inbox_is_not_filed(paper, tmp_path) -> None:
    """Round 1 of #565: the half-the-pages rule held only for the publisher's fetch."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "pages": "101--109"})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "preview.pdf").write_bytes(THE_WORK)
    outcomes, _ = inbox_sync(paper, downloads)
    assert not (sources(paper) / "hepatic2021.pdf").exists()
    assert any("a preview, most likely" in one.said for one in outcomes)
    (downloads / "preview.pdf").write_bytes(article(TITLE, f"doi: {DOI}", pages=9))
    inbox_sync(paper, downloads)
    assert (sources(paper) / "hepatic2021.pdf").exists()



# --------------------------------------------------------------- round 2 of #565


@pytest.mark.parametrize(("raw", "doi"), [
    (rb"<</doi(10.1038/s41598-018-33980-0)/Author(Adrien Fictional)/Title(x)>>",
     "10.1038/s41598-018-33980-0"),
    (rb"<</doi(10.1186/s12888-019-2190-5)/CrossMarkDomains[1](springer.com)>>",
     "10.1186/s12888-019-2190-5"),
    (rb"<</doi(10.1016/j.bbr.2020.112345)/robots(noindex)>>", "10.1016/j.bbr.2020.112345"),
    (rb"<</doi(10.1016/S0140-6736\(20\)30183-5)/Title(x)>>", "10.1016/s0140-6736(20)30183-5"),
    (rb"<</doi(10.1016/S0140-6736(20)30183-5)/Title(x)>>", "10.1016/s0140-6736(20)30183-5"),
    (rb"<</doi (doi:10.1000/abc.1) /Subject(x)>>", "10.1000/abc.1"),
    (b"<prism:doi>10.1016/S0140-6736(20)30183-5</prism:doi>", "10.1016/s0140-6736(20)30183-5"),
])  # fmt: skip
def test_an_info_dictionarys_doi_is_read_to_the_bracket_that_closes_it(raw, doi) -> None:
    """Round 2 of #565: Nature, BMC and Elsevier write the Info dictionary with no space
    between its keys, `/doi(...)/Author(...)`, and the DOI ran on into the next key, so the
    work's own PDF was refused as naming another DOI."""
    assert matching.metadata_dois(b"%PDF-1.7\n" + raw) == {doi}
    assert matching.judged(b"%PDF-1.7\n" + raw, "", doi, None).by == "doi"


@pytest.mark.parametrize("beside", [
    "Data Availability: https://doi.org/10.5061/dryad.abc123",
    "See Online/Comment https://doi.org/10.1016/S0140-6736(20)30183-5",
    "This article is a reply to doi:10.5555/another.2020.9",
])  # fmt: skip
def test_another_doi_printed_beside_the_works_own_does_not_refuse_it(beside: str) -> None:
    """Round 2 of #565: any other DOI on page 1 refused the PDF, though the work's own DOI
    was there too. Another DOI refuses a title match only."""
    text = f"Journal of Examples\nhttps://doi.org/{DOI}\nA study\n{beside}\n"
    assert matching.judged(b"%PDF-1.4", text, DOI, TITLE).by == "doi"


def test_the_works_doi_with_a_word_glued_on_is_still_the_works() -> None:
    """`-layout` set the next word against the DOI, `10.1177/25152459221106366deffner`, and
    the work's own DOI was read as another."""
    doi = "10.1177/25152459221106366"
    text = f"Advances in Examples\nhttps://doi.org/{doi}deffner et al.\nA study\n"
    assert matching.judged(b"%PDF-1.4", text, doi, None).by == "doi"


def test_what_round_3_left_of_reading_a_pdf_s_doi_is_as_known_gaps_says() -> None:
    """A known gap (DESIGN.md, Known gaps, "What `sync-sources` fetches from the web is held
    to the work's DOI or title, not read through", its point "Round 3 left"): `_literal`
    takes an octal escape for its digits, `\\050` for "050" and not "("; every `/doi(` of
    the whole file is read as the metadata's, so one deep in a page's content refuses the
    work; and a letter glued to the work's DOI makes the DOI printed the work's, whatever
    the word, though it may be another DOI."""
    escape = bytes([92])  # a backslash: `\050` and `\051` are PDF's octal for the brackets
    octal = (b"%PDF-1.7\n<</doi(10.1016/S0140-6736" + escape + b"05020" + escape
             + b"05130183-5)>>")  # fmt: skip
    assert matching.metadata_dois(octal) == {"10.1016/s0140-67360502005130183-5"}
    deep = b"%PDF-1.7\n" + b"x" * 200_000 + b"\n<</doi(10.5555/someone.else)>>"
    shown = matching.judged(deep, f"Hepatic injury\nhttps://doi.org/{DOI}", DOI, TITLE)
    assert shown.by is None and "10.5555/someone.else" in shown.why
    another = f"Journal of Examples\nhttps://doi.org/{DOI}b\nA study\n"
    assert matching.judged(b"%PDF-1.4", another, DOI, None).by == "doi"


def test_a_preprint_printing_its_own_doi_is_not_taken_by_the_title() -> None:
    """A bioRxiv copy of the cited article prints the preprint's DOI and the article's
    title: the title is not evidence beside another DOI, and it is refused."""
    text = ("bioRxiv preprint\nHepatic injury in a fictional\nnational cohort\n"
            "doi: 10.1101/2020.01.01.123")
    shown = matching.judged(b"%PDF-1.4", text, DOI, TITLE)
    assert shown.by is None and "10.1101/2020.01.01.123" in shown.why


@pytest.mark.parametrize("cited", ["10.5555/fictional.\n2018.777", "10.5555/fictional.2020.123"])
def test_a_doi_in_another_papers_references_is_not_the_works(cited: str) -> None:
    """Round 3 of #565: a reference's DOI cut at a line break, or the work's on page 2."""
    text = ("Imaginary Drug Safety Reports\nhttps://doi.org/10.5555/fictional.2019.002\n"
            f"A signal\n\fReferences\n[3] Smith. https://doi.org/{cited}\n")
    assert matching.judged(b"%PDF-1.4\n", text, "10.5555/fictional.2020.123", None).by is None


# --------------------------------------------------------------- what rounds 1 and 2 left


def test_an_http_open_location_is_asked_over_https(paper: Path) -> None:
    """OpenAlex gives Europe PMC's copies, and many repositories', as `http://`; they were
    dropped, and the work said to have no open copy OpenAlex knows of."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="http://europepmc.test/articles/PMC1/pdf"),
        "https://europepmc.test/articles/PMC1/pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.COPIED and wanted == []
    assert record(paper)["hepatic2021.pdf"]["url"] == "https://europepmc.test/articles/PMC1/pdf"
    assert not any(url.startswith("http:") for url in table.asked)


def test_an_http_open_location_that_fails_is_not_said_to_be_no_open_copy(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({PLACES.openalex + DOI: openalex(pdf_url="http://europepmc.test/x.pdf"),
                   PLACES.crossref + DOI: crossref(None)})  # fmt: skip
    _, (one,) = sync(paper, table)
    assert not any("no open copy" in why for why in one.why), one.why
    assert "europepmc.test answered HTTP 404" in one.why


@pytest.mark.parametrize(("name", "asked"), [
    ("hepatic2021.pdf", False), ("hepatic2021.html", False), ("hepatic2021.abstract.txt", True),
])  # fmt: skip
def test_a_full_text_the_author_saved_and_is_not_here_is_not_asked_of_the_web(
    paper: Path, name: str, asked: bool
) -> None:
    """On a fresh clone the author's own copy is recorded and absent: it was fetched in full
    and then refused, or filed beside theirs under another suffix. Their abstract alone is no
    full text, and the web is still asked for one."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    project = load_project(paper)[0]
    copies.write_record(project, {name: {"key": "hepatic2021", "sha256": "0" * 64, "bytes": 9,
                                         "from": "author", "copied": "2026-11-05"}})  # fmt: skip
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip
    outcomes, wanted = sync(paper, table)
    assert bool(table.sent) is asked
    assert (sources(paper) / "hepatic2021.pdf").exists() is asked
    assert any(f"{name} was saved there by hand" in one.said for one in outcomes), outcomes
    if not asked:
        assert wanted == []


def test_two_saved_pdfs_of_one_work_that_differ_are_both_left(paper, tmp_path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "a.pdf").write_bytes(THE_WORK)
    (downloads / "b.pdf").write_bytes(article("Hepatic injury in a fictional", "national cohort",
                                              f"https://doi.org/{DOI}", "Accepted manuscript"))
    outcomes, _ = inbox_sync(paper, downloads)
    assert not (sources(paper) / "hepatic2021.pdf").exists()
    assert any("2 PDFs of the folder show it (a.pdf, b.pdf) and differ" in one.said
               for one in outcomes), outcomes  # fmt: skip
    (downloads / "b.pdf").write_bytes(THE_WORK)
    inbox_sync(paper, downloads)
    assert (sources(paper) / "hepatic2021.pdf").read_bytes() == THE_WORK, "the same, twice"


def test_a_saved_pdf_is_left_in_the_folder_and_filed_once(paper, tmp_path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    saved = downloads / "jex.12345.pdf"
    saved.write_bytes(THE_WORK)
    (first,), _ = inbox_sync(paper, downloads)
    assert first.status == copies.COPIED
    assert saved.read_bytes() == THE_WORK and sorted(downloads.iterdir()) == [saved]
    (again,), _ = inbox_sync(paper, downloads)
    assert again.status == copies.UNCHANGED
    assert record(paper)["hepatic2021.pdf"]["from"] == "inbox"


def test_a_saved_file_over_the_size_kept_is_not_read(paper, tmp_path, monkeypatch) -> None:
    """The work's own PDF, under a cap set below its size so that the suite writes no 64 MB."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "big.pdf").write_bytes(THE_WORK)
    monkeypatch.setattr(inbox, "MAX_BYTES", len(THE_WORK) - 1)
    outcomes, offered = inbox_sync(paper, downloads)
    assert not (sources(paper) / "hepatic2021.pdf").exists()
    assert any("big.pdf is over" in line and "was not read" in line
               for line in copies.report(outcomes, offered=offered))  # fmt: skip


def test_the_inbox_without_the_web_ends_with_each_works_doi_link(
    paper, tmp_path, monkeypatch, capsys
) -> None:
    """The command the literature-verify skill gives ended with Zotero's advice, and the links
    its last step tells the user of were not printed."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI},
         signal2019={"title": "A disproportionality signal for a fictional drug class",
                     "doi": OTHER})  # fmt: skip
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "x.pdf").write_bytes(THE_WORK)
    table = Table({})
    monkeypatch.setattr(download, "session", lambda: table)
    assert main(["sync-sources", str(paper), "--inbox", str(downloads), "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert table.sent == []
    assert f"@signal2019: https://doi.org/{OTHER} (nothing is stored)" in out, out
    assert "Full text still wanted for 1 cited work" in out
    assert "Zotero" not in out and f"@hepatic2021: https://doi.org/{DOI}" not in out


def test_a_work_with_an_exception_is_looked_for_again_and_listed_apart(
    paper, tmp_path, monkeypatch, capsys
) -> None:
    """Basile, 2026-12-11: a work whose document the author says cannot be had is looked for at
    each run, in case it can be had now, and listed apart from those still to be gathered. One
    whose exception nobody signed is still to be gathered."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI},
         signal2019={"title": "A disproportionality signal for a fictional drug class",
                     "doi": OTHER})  # fmt: skip
    (paper / "literature" / "exceptions.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/exceptions/1",
        "works": [{"key": "signal2019", "reason": "paywalled", "note": "No library has it.",
                   "instead": "nothing", "by": "Ada Example", "signed_on": "2026-12-11"}],
    }), encoding="utf-8")  # fmt: skip
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    monkeypatch.setattr(download, "session", lambda: Table({}))
    assert main(["sync-sources", str(paper), "--inbox", str(downloads), "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert "Full text still wanted for 1 cited work" in out, out
    assert f"@hepatic2021: https://doi.org/{DOI}" in out
    assert ("Looked for again, each with an exception in literature/exceptions.yaml: "
            "@signal2019 (paywalled)") in out
    assert "write why in literature/exceptions.yaml" in out

    text = (paper / "literature" / "exceptions.yaml").read_text(encoding="utf-8")
    (paper / "literature" / "exceptions.yaml").write_text(
        text.replace("by: Ada Example", "by: ''"), encoding="utf-8")
    assert main(["sync-sources", str(paper), "--inbox", str(downloads), "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert "Full text still wanted for 2 cited works" in out and "Looked for again" not in out


def test_a_fault_in_reading_a_pdf_is_not_said_to_be_a_link_that_cannot_be_read(
    paper: Path, monkeypatch
) -> None:
    """`ValueError` was caught over the whole search, so a fault in staging or in matching
    was said to be a link that cannot be read, and the work's other places were skipped."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({
        PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/hepatic.pdf"),
        "https://repository.test/hepatic.pdf": pdf_answer(THE_WORK),
    })  # fmt: skip

    def fault(*args, **kwargs):
        raise ValueError("a fault in the matching")

    monkeypatch.setattr(matching, "shows", fault)
    with pytest.raises(ValueError, match="a fault in the matching"):
        sync(paper, table)


@pytest.mark.parametrize("given", ["open copy", "page"])
def test_a_link_given_and_refused_is_said_to_be_refused(paper: Path, given: str) -> None:
    """A link the guard refuses, a space in its path here, was dropped without a word: the
    work was said to have no open copy OpenAlex knew of, or a page to name no PDF."""
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    answers = {PLACES.crossref + DOI: crossref(None)}
    if given == "open copy":
        answers[PLACES.openalex + DOI] = openalex(pdf_url="https://repo.test/My Thesis.pdf")
    else:
        answers[PLACES.openalex + DOI] = openalex(landing="https://repo.test/record/1")
        answers["https://repo.test/record/1"] = page(
            '<meta name="citation_pdf_url" content="/a b.pdf">')
    _, (one,) = sync(paper, Table(answers))
    assert any("cannot be read as a URL" in why for why in one.why), one.why
    assert not any("no open copy" in why or "names no PDF" in why for why in one.why), one.why


def test_two_places_refused_for_one_reason_are_said_once(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI})
    table = Table({PLACES.openalex + DOI: openalex(pdf_url="https://10.0.0.5/a.pdf",
                                                   landing="https://10.0.0.5/record"),
                   PLACES.crossref + DOI: crossref(None)})  # fmt: skip
    _, (one,) = sync(paper, table)
    assert len([why for why in one.why if why.startswith("an open copy's place")]) == 1, one.why


def test_a_link_a_transport_cannot_make_lists_the_work_and_the_run_goes_on(paper: Path) -> None:
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI}, other2019={"title": TITLE, "doi": OTHER})

    class Unmade(Table):
        def __call__(self, request, timeout):
            if "repository.test" in request.base:
                self.sent.append(request)
                raise ValueError("no request can be made of that link")
            return super().__call__(request, timeout)

    table = Unmade({PLACES.openalex + DOI: openalex(pdf_url="https://repository.test/a.pdf"),
                    PLACES.crossref + DOI: crossref(None)})  # fmt: skip
    _, wanted = sync(paper, table)
    assert [one.key for one in wanted] == ["hepatic2021", "other2019"]
    assert any("cannot be read as a URL" in why for why in wanted[0].why), wanted[0].why
    assert PLACES.resolver + DOI in table.asked, "the work's other places are still tried"
    assert PLACES.openalex + OTHER in table.asked, "the next work is tried"


# --------------------------------------------------------------- the network guard


def _resolver(monkeypatch, *answers: tuple[str, ...], proxy: str | None = None):
    """`getaddrinfo` giving each answer in turn, and a name it has no answer left for not
    resolving; `create_connection` recording where it was asked to connect and connecting
    nowhere; and the proxy the environment names, or none."""
    import socket
    import urllib.request

    monkeypatch.delenv(download.NO_NETWORK, raising=False)
    monkeypatch.setattr(urllib.request, "getproxies",
                        lambda: {"https": proxy} if proxy else {})  # fmt: skip
    left = list(answers)
    resolved: list[str] = []
    connected: list[str] = []

    def resolve(host, port, *args, **kwargs):
        resolved.append(host)
        if not left:
            raise socket.gaierror(socket.EAI_NONAME, "no such name")
        return [(socket.AF_INET6 if ":" in one else socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 (one, port)) for one in left.pop(0)]  # fmt: skip

    def connect(address, *args, **kwargs):
        connected.append(address[0])
        raise ConnectionRefusedError("nothing is connected to in a test")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", connect)
    return resolved, connected


@pytest.mark.parametrize("public", ["93.184.216.34", "2606:4700::1111"])
def test_the_connection_is_made_to_the_address_that_was_checked(monkeypatch, public) -> None:
    """A resolver that answers the check with a public address and the connection with this
    computer's (DNS rebinding) reached this computer: `urllib` resolved the name again."""
    resolved, connected = _resolver(monkeypatch, (public,), ("127.0.0.1",), ("10.0.0.1",))
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == [public]
    assert resolved == ["journal.example"]


def test_a_name_with_one_address_of_this_network_among_others_is_not_asked(monkeypatch) -> None:
    _resolved, connected = _resolver(monkeypatch, ("93.184.216.34", "10.0.0.7"))
    with pytest.raises(NoAnswer, match="this computer's own network"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == []


@pytest.mark.parametrize("address", ["::ffff:127.0.0.1", "0.0.0.0", "100.64.0.9", "fec0::1"])
def test_a_name_that_resolves_to_this_network_in_any_form_is_refused(monkeypatch, address) -> None:
    _resolved, connected = _resolver(monkeypatch, (address,))
    with pytest.raises(NoAnswer, match="this computer's own network"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == []


def test_a_name_is_left_to_the_proxy_the_environment_names(monkeypatch) -> None:
    """The proxy makes the connection and resolves the name on its own network (Known gaps):
    a name that does not resolve here is not checked, and one that does is checked here and
    not pinned. With no proxy, a name that does not resolve is the answer."""
    _resolved, connected = _resolver(monkeypatch, proxy="http://proxy.test:3128")
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == ["proxy.test"]
    _resolved, connected = _resolver(monkeypatch, ("93.184.216.34",), proxy="http://proxy.test:3128")
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == ["proxy.test"]
    _resolver(monkeypatch, ("10.0.0.7",), proxy="http://proxy.test:3128")
    with pytest.raises(NoAnswer, match="this computer's own network"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    _resolved, connected = _resolver(monkeypatch)
    with pytest.raises(NoAnswer, match="the name does not resolve"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == []


@pytest.mark.parametrize("url", [
    "https://%31%32%37.0.0.1:23119/x.pdf", "https://journal%2eexample/x.pdf",
    "https://127.0.0.1@journal.example/x.pdf", "https://journal.example\\@127.0.0.1/x.pdf",
    "https://[2002:7f00:1::]/x.pdf", "https://[2002:808:808::]/x.pdf", "https://127.0.0.1./x.pdf",
    " https://%31%32%37.0.0.1:23119/x.pdf", "https:/\t/%31%32%37.0.0.1/x.pdf",
    "\x01https://%31%32%37.0.0.1/x.pdf", "https://journal.example/a b.pdf",
])  # fmt: skip
def test_a_host_urllib_reads_otherwise_than_the_check_is_refused(url: str) -> None:
    """`urllib` decodes a percent escape in the host, which the check read as a name, and
    connects to 127.0.0.1 through a proxy that `no_proxy` leaves it out of; a user's name
    before `@`, or a backslash, makes the two read another host. A 6to4 address carries an
    IPv4 one, and some Pythons count the block as global. A space or a control character
    anywhere is refused too: `urlsplit` drops some where `urllib` keeps them, and
    `http.client` refuses them all."""
    assert not download.allowed(url)


def test_a_percent_escaped_address_is_not_asked_through_a_proxy(monkeypatch) -> None:
    _resolved, connected = _resolver(monkeypatch, proxy="http://proxy.test:3128")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with pytest.raises(NoAnswer, match="cannot be read as a URL"):
        download.default_transport(Request("https://%31%32%37.0.0.1:23119/x.pdf"), 1.0)
    assert connected == []


def test_a_proxy_urllib_leaves_out_where_the_check_did_not_is_still_pinned(monkeypatch) -> None:
    """`no_proxy` with a port leaves `journal.example:8443` out for `urllib`, which asks with
    the port, and not for a check that asks without it: the connection went straight to the
    name, resolved again, with nothing pinned."""
    import urllib.request

    _resolved, connected = _resolver(monkeypatch, ("93.184.216.34",), ("127.0.0.1",),
                                     proxy="http://proxy.test:3128")  # fmt: skip
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: host.endswith(":8443"))
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example:8443/a.pdf"), 1.0)
    assert connected == ["93.184.216.34"]


def test_a_connection_urllib_makes_without_the_proxy_is_pinned_whatever_was_decided(
    monkeypatch,
) -> None:
    """Where the check takes the link to go through the proxy and `urllib` leaves the proxy
    out, the connection is still made to the addresses checked, or, with none, to nothing."""
    import urllib.request

    _resolved, connected = _resolver(monkeypatch, ("93.184.216.34",), ("127.0.0.1",),
                                     proxy="http://proxy.test:3128")  # fmt: skip
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(download, "_proxied", lambda netloc: True)
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == ["93.184.216.34"]
    _resolved, connected = _resolver(monkeypatch, proxy="http://proxy.test:3128")
    with pytest.raises(NoAnswer, match="no connection to journal.example"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)
    assert connected == [], "a name not resolved here is connected to by no address"


def test_an_address_of_nat64_is_refused_whatever_it_holds() -> None:
    """DNS64 answers an IPv4-only host with 64:ff9b::<its address>, a block Python counts as
    reserved; the address inside it is not judged instead (Known gaps), so a network with
    IPv6 only has every such host refused."""
    assert not download.allowed("https://[64:ff9b::808:808]/x.pdf"), "8.8.8.8 inside"
    assert not download.allowed("https://[64:ff9b::c0a8:101]/x.pdf"), "192.168.1.1 inside"


def test_a_fake_ip_answer_is_refused_and_says_why(monkeypatch) -> None:
    """A proxy tool in fake-IP mode answers every name from 198.18.0.0/15, which is no
    address of the internet: every fetch is refused, and the refusal says what to change."""
    _resolver(monkeypatch, ("198.18.0.42",))
    with pytest.raises(NoAnswer, match="fake-IP"):
        download.default_transport(Request("https://journal.example/a.pdf"), 1.0)


@pytest.mark.parametrize("url", [
    "https://[::ffff:127.0.0.1]/x.pdf", "https://[::ffff:10.0.0.1]/x.pdf", "https://0.0.0.0/x.pdf",
    "https://[::]/x.pdf", "https://2130706433/x.pdf", "https://0x7f000001/x.pdf",
    "https://0177.0.0.1/x.pdf", "https://127.1/x.pdf", "https://10.1/x.pdf",
    "https://100.64.0.1/x.pdf", "https://100.127.255.254/x.pdf", "https://[fec0::1]/x.pdf",
    "https://224.0.0.251/x.pdf", "https://[ff02::1]/x.pdf", "https://198.18.0.1/x.pdf",
])  # fmt: skip
def test_no_address_of_this_network_is_asked_however_it_is_written(url: str) -> None:
    """A decimal, hexadecimal, octal or short IPv4 host is read by the resolver as the address
    it spells, so it is judged as that address; carrier-grade NAT (Tailscale's) and IPv6's
    site-local addresses are this computer's network too."""
    assert not download.allowed(url)


@pytest.mark.parametrize("url", [
    "https://93.184.216.34/x.pdf", "https://[2606:4700::1111]/x.pdf", "https://134744072/x.pdf",
    "https://journal.example/x.pdf", "https://deadbeef.example/x.pdf",
])  # fmt: skip
def test_an_address_of_the_internet_is_asked_however_it_is_written(url: str) -> None:
    assert download.allowed(url)


# --------------------------------------------------------------- the entry's web address

REPORT = "https://agency.test/report.pdf"
#: The Wayback Machine's copy of `REPORT`, as it was captured.
ARCHIVED = f"{PLACES.archive}20190302101500id_/{REPORT}"


def wayback(url: str, stamp: str | None = "20190302101500", status: str = "200") -> Response:
    """The Wayback Machine's answer to whether it holds a copy of `url`."""
    closest = {"available": True, "url": f"http://web.archive.org/web/{stamp}/{url}",
               "timestamp": stamp, "status": status}  # fmt: skip
    return answer(200, {"url": url, "archived_snapshots": {"closest": closest} if stamp else {}})


def asked_of_wayback(url: str) -> str:
    return f"{PLACES.wayback}?url={quote(url, safe='')}"


def test_the_pdf_at_an_entrys_web_address_is_kept_where_it_has_no_identifier(paper) -> None:
    """Basile, 2026-12-11: a work with no DOI, a report on an agency's site, is fetched by the
    web address its entry gives, and held to its title as any copy is."""
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({REPORT: pdf_answer(TITLE_ONLY)})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert "the PDF at its web address (agency.test), matched by its title" in outcome.said
    entry = record(paper)["report2020.pdf"]
    assert (entry["from"], entry["url"], entry["matched"]) == ("open", REPORT, "title")
    assert wanted == []
    assert table.asked == [REPORT], "an address that answers is not asked of the Wayback Machine"


def test_an_entrys_http_web_address_is_asked_over_https(paper) -> None:
    cite(paper, report2020={"title": TITLE, "url": "http://agency.test/report.pdf"})
    table = Table({REPORT: pdf_answer(TITLE_ONLY)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED and table.asked == [REPORT]


def test_the_page_at_an_entrys_web_address_is_followed_to_the_pdf_it_names(paper) -> None:
    landing = "https://agency.test/report"
    cite(paper, report2020={"title": TITLE, "url": landing})
    table = Table({landing: page('<meta name="citation_pdf_url" content="/report.pdf">'),
                   REPORT: pdf_answer(TITLE_ONLY)})  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert record(paper)["report2020.pdf"]["url"] == landing


def test_a_pdf_at_an_entrys_web_address_that_is_another_paper_is_not_kept(paper) -> None:
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({REPORT: pdf_answer(ANOTHER)})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert "the PDF its web address (agency.test) gave is not shown to be the work" \
        in wanted[0].why[0]  # fmt: skip
    assert table.asked == [REPORT]


def test_a_preview_at_an_entrys_web_address_is_not_kept(paper) -> None:
    """Nobody vouches for an entry's web address as an open copy's place, so a first-page
    preview is refused there, as at the publisher's."""
    cite(paper, report2020={"title": TITLE, "url": REPORT, "pages": "101--109"})
    table = Table({REPORT: pdf_answer(TITLE_ONLY)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.NO_COPY and "a preview, most likely" in outcome.said


@pytest.mark.parametrize("gone", [404, 410])
def test_a_gone_web_address_is_taken_from_the_wayback_machine(paper, gone: int) -> None:
    """Basile, 2026-12-11: the Wayback Machine's copy of a dead web address, taken as it was
    captured, and held to the work as any copy is."""
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({REPORT: answer(gone), asked_of_wayback(REPORT): wayback(REPORT),
                   ARCHIVED: pdf_answer(TITLE_ONLY)})  # fmt: skip
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert ("the Wayback Machine's copy of its web address, captured 2019-03-02, matched by its "
            "title") in outcome.said  # fmt: skip
    entry = record(paper)["report2020.pdf"]
    assert (entry["from"], entry["url"], entry["matched"]) == ("open", ARCHIVED, "title")
    assert table.asked == [REPORT, asked_of_wayback(REPORT), ARCHIVED]
    assert wanted == []


def test_a_web_address_that_answers_nothing_is_taken_from_the_wayback_machine(paper) -> None:
    class Silent(Table):
        def __call__(self, request: Request, timeout: float) -> Response:
            if request.base == REPORT:
                self.sent.append(request)
                raise download.Unreached("no connection to agency.test")
            return super().__call__(request, timeout)

    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Silent({asked_of_wayback(REPORT): wayback(REPORT), ARCHIVED: pdf_answer(TITLE_ONLY)})
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert table.asked == [REPORT, asked_of_wayback(REPORT), ARCHIVED]
    assert record(paper)["report2020.pdf"]["url"] == ARCHIVED


@pytest.mark.parametrize(("held", "said"), [
    (wayback(REPORT, stamp=None), "the Wayback Machine holds no copy of its web address"),
    (wayback(REPORT, status="404"), "the Wayback Machine holds no copy of its web address"),
    (wayback(REPORT, stamp="2019"), "the Wayback Machine holds no copy of its web address"),
    (answer(200, {"url": REPORT}), "the Wayback Machine answered in a shape it does not document"),
    (answer(503), "the Wayback Machine answered HTTP 503"),
], ids=["none", "of-an-error", "undated", "unknown-shape", "unavailable"])  # fmt: skip
def test_a_gone_web_address_with_no_archived_copy_is_left_wanted(paper, held, said) -> None:
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({asked_of_wayback(REPORT): held})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert [(one.key, one.link, one.why) for one in wanted] == [
        ("report2020", REPORT, ("its web address (agency.test) answered HTTP 404", said))]
    assert table.asked == [REPORT, asked_of_wayback(REPORT)]


def test_an_archived_copy_that_is_another_paper_is_not_kept(paper) -> None:
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({asked_of_wayback(REPORT): wayback(REPORT), ARCHIVED: pdf_answer(ANOTHER)})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert "the PDF the Wayback Machine gave is not shown to be the work" in wanted[0].why[-1]


def test_a_web_address_that_answers_with_a_page_is_not_asked_of_the_wayback_machine(
    paper,
) -> None:
    """A known gap: the page at an `@article`'s web address is a journal's page for it, not
    the article, and is not kept though it shows the title; and an address that answers with
    a page, the site's home page where the report was taken away among them, is not gone, so
    the Wayback Machine is not asked."""
    url = "https://agency.test/report.html"
    cite(paper, page2020={"title": TITLE, "url": url})
    table = Table({url: page("<title>Hepatic injury in a fictional national cohort</title>")})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert table.asked == [url]
    assert [(one.link, one.why) for one in wanted] == [(url, (
        "its web address (agency.test) gave a page, not the PDF, and the page names no PDF",))]


@pytest.mark.parametrize("route", ["resolves", "redirects"])
def test_a_web_address_refused_is_not_asked_of_the_wayback_machine(
    paper, monkeypatch, route: str
) -> None:
    """Round 1 of #1053: a name that resolves to this computer's network was refused, and the
    refusal taken for a gone address, so the Wayback Machine was asked for what it held of an
    intranet's page. A refusal says nothing of whether the address answers. `resolves` goes
    through the real transport, its name resolved to a private address; `redirects` is an
    address that sends the request to one."""
    import socket

    monkeypatch.delenv(download.NO_NETWORK, raising=False)
    intranet = "https://intranet.example/report.pdf"

    def resolve(host, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", 443))]

    def no_connection(*args, **kwargs):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", no_connection)

    class Resolved(Table):
        def __call__(self, request: Request, timeout: float) -> Response:
            if request.base == intranet:
                self.sent.append(request)
                return download.default_transport(request, timeout)
            return super().__call__(request, timeout)

    url = intranet if route == "resolves" else REPORT
    cite(paper, report2020={"title": TITLE, "url": url})
    table = Resolved({REPORT: answer(302, Location="https://192.168.1.1/report.pdf"),
                      asked_of_wayback(url): wayback(url), ARCHIVED: pdf_answer(TITLE_ONLY)})
    (outcome,), wanted = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert not any(PLACES.wayback in one or PLACES.archive in one for one in table.asked)
    (reason,) = wanted[0].why
    host = "intranet.example" if route == "resolves" else "agency.test"
    assert reason.startswith(f"its web address ({host}): refused to"), reason
    assert "this computer's own network" in reason


@pytest.mark.parametrize("status", [403, 500])
def test_a_web_address_that_turns_this_computer_away_is_not_asked_of_the_wayback_machine(
    paper, status: int
) -> None:
    """An answer other than 404 or 410 says the address is there: a site that turns scripts
    away, or is broken for a while, is not gone, and its works are left to the browser."""
    cite(paper, report2020={"title": TITLE, "url": REPORT})
    table = Table({REPORT: answer(status, "Forbidden"), asked_of_wayback(REPORT): wayback(REPORT),
                   ARCHIVED: pdf_answer(TITLE_ONLY)})  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.NO_COPY
    assert table.asked == [REPORT]


def test_a_web_address_no_url_parser_reads_is_said_and_the_run_goes_on(paper) -> None:
    """Round 1 of #1053: `url = {https://[x/report.pdf}` raised `Invalid IPv6 URL` out of
    `sync-sources`, before the next work was looked for."""
    cite(paper, report2020={"title": TITLE, "url": "https://[x/report.pdf"},
         page2020={"@": "online", "title": TITLE, "url": "https://agency.test/report"})
    table = Table({"https://agency.test/report": page(f"<title>{TITLE}</title>")})
    outcomes, wanted = sync(paper, table)
    assert {one.key: one.status for one in outcomes} == {
        "report2020": copies.NO_COPY, "page2020": copies.COPIED}
    assert [(one.key, one.why) for one in wanted] == [
        ("report2020", ("its web address is a link that cannot be read as a URL",))]
    assert table.asked == ["https://agency.test/report"]


def test_an_entrys_web_address_on_this_network_is_not_asked(paper) -> None:
    cite(paper, report2020={"title": TITLE, "url": "https://192.168.1.1/report.pdf"})
    table = Table({})
    (outcome,), wanted = sync(paper, table)
    assert table.asked == [], "neither the address nor the Wayback Machine is asked"
    assert wanted[0].why == ("its web address is a link to 192.168.1.1, an address of this "
                             "computer's own network, which no link is followed to",)  # fmt: skip


def test_an_entrys_web_address_is_asked_after_its_doi_and_its_doi_link_not_twice(paper) -> None:
    journal = "https://journal.test/hepatic.pdf"
    cite(paper, hepatic2021={"title": TITLE, "doi": DOI, "url": journal},
         other2019={"title": "A disproportionality signal for a fictional drug class",
                    "doi": OTHER, "url": f"https://doi.org/{OTHER}"})  # fmt: skip
    table = Table({PLACES.openalex + DOI: openalex(is_oa=False), journal: pdf_answer(THE_WORK)})
    outcomes, _ = sync(paper, table)
    assert {one.key: one.status for one in outcomes} == {
        "hepatic2021": copies.COPIED, "other2019": copies.NO_COPY}
    assert table.asked.index(PLACES.resolver + DOI) < table.asked.index(journal)
    assert f"https://doi.org/{OTHER}" not in table.asked
    assert not any(PLACES.wayback in url for url in table.asked)


# --------------------------------------------------------------- a cited web page

#: An agency's report published as a web page, its title given as the site gives titles.
REPORT_PAGE = (f"<!DOCTYPE html><html><head><title>{TITLE} | Fictional Agency</title></head>"
               "<body><nav>Home</nav><h1>Fictional Agency</h1><p>Published 2021.</p>"
               "</body></html>")  # fmt: skip


@pytest.mark.parametrize("kind", ["online", "misc"])
def test_a_web_page_cited_as_one_is_kept_where_it_shows_its_title(paper, kind: str) -> None:
    """Basile, 2026-12-11: the page at the web address of a work that is a web page (an
    `@online` entry, or an `@misc` one with no DOI) is kept as the work, held to its title."""
    url = "https://agency.test/report"
    cite(paper, page2020={"@": kind, "title": TITLE, "url": url})
    table = Table({url: page(f"<title>{TITLE} | Fictional Agency</title>")})
    (outcome,), wanted = sync(paper, table)
    # Copied under its own name, so `sync-sources` screens it as it screens any page it
    # stores (`tests/test_screen.py::test_a_stored_page_is_screened_as_sync_sources_stores_it`).
    assert (outcome.status, outcome.name) == (copies.COPIED, "page2020.html")
    assert "the page at its web address (agency.test), matched by its title" in outcome.said
    entry = record(paper)["page2020.html"]
    assert (entry["from"], entry["url"], entry["matched"]) == ("open", url, "title")
    assert wanted == []


def test_a_web_page_kept_is_read_by_g7(paper) -> None:
    url = "https://agency.test/report"
    cite(paper, page2020={"@": "online", "title": TITLE, "url": url})
    sync(paper, Table({url: answer(200, REPORT_PAGE, Content_Type="text/html")}))
    project = load_project(paper)[0]
    assert fetching.has_full_text(project.path("literature") / copies.FOLDER, "page2020")
    from manuscript_guard.literature.sources import read_source

    assert "Published 2021." in read_source(sources(paper) / "page2020.html")


def test_a_gone_web_page_is_kept_from_the_wayback_machine(paper) -> None:
    url = "https://agency.test/report"
    archived = f"{PLACES.archive}20190302101500id_/{url}"
    cite(paper, page2020={"@": "misc", "title": TITLE, "url": url})
    table = Table({asked_of_wayback(url): wayback(url),
                   archived: answer(200, REPORT_PAGE, Content_Type="text/html")})  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED
    assert ("the page in the Wayback Machine's copy of its web address, captured 2019-03-02, "
            "matched by its title") in outcome.said  # fmt: skip
    assert record(paper)["page2020.html"]["url"] == archived


def test_a_web_page_that_names_its_pdf_gives_the_pdf(paper) -> None:
    url = "https://agency.test/report"
    cite(paper, page2020={"@": "online", "title": TITLE, "url": url})
    table = Table({url: page(f'<title>{TITLE}</title><meta name="citation_pdf_url" '
                             'content="/report.pdf">'),
                   REPORT: pdf_answer(TITLE_ONLY)})  # fmt: skip
    (outcome,), _ = sync(paper, table)
    assert outcome.status == copies.COPIED and "page2020.pdf" in record(paper)


@pytest.mark.parametrize(("answered", "said"), [
    (page("<title>Fictional Agency</title>"),
     "the page its web address (agency.test) gave does not show the work's title"),
    (answer(200, f"<html><body><p>See {TITLE} for more.</p></body></html>",
            Content_Type="text/html"),
     "the page its web address (agency.test) gave does not show the work's title"),
    (answer(200, f'{{"title": "{TITLE}"}}', Content_Type="application/json"),
     "its web address (agency.test) gave neither a PDF nor a web page"),
], ids=["another-title", "title-in-running-text", "not-a-page"])  # fmt: skip
def test_a_web_page_that_does_not_show_the_works_title_is_not_kept(paper, answered, said) -> None:
    """A known gap: a page is held to the title its `<title>`, headings or metadata give, so
    a page that gives the work's title only in its running text is left wanted."""
    url = "https://agency.test/report"
    cite(paper, page2020={"@": "online", "title": TITLE, "url": url})
    (outcome,), wanted = sync(paper, Table({url: answered}))
    assert outcome.status == copies.NO_COPY
    assert wanted[0].why[-1] == said
    assert not (sources(paper) / "page2020.html").exists()


def test_a_pages_title_is_read_in_its_head_and_not_from_a_drawing_in_its_body() -> None:
    """Round 1 of #1053: an inline drawing's `<title>` names the drawing, not the page."""
    drawn = (f"<html><head><title>Fictional Agency</title></head><body><svg><title>{TITLE}"
             "</title></svg><h1>Annual figures</h1></body></html>")
    assert fetching.page_titles(drawn.encode()).splitlines() == ["Fictional Agency",
                                                                 "Annual figures"]
    # With no head written, a `<title>` before the body is still the page's.
    bare = f"<title>{TITLE} | Fictional Agency</title><p>{TITLE} was published.</p>"
    assert fetching.page_titles(bare.encode()).splitlines() == [TITLE, "Fictional Agency"]


@pytest.mark.parametrize("hides", [
    "<script>var s = '<body>';</script>",
    "<!-- <body> -->",
    "<style>/* </head> */</style>",
    "<SCRIPT type=module>document.write('</head><body>')</SCRIPT >",
])  # fmt: skip
def test_a_body_written_in_a_heads_script_or_comment_does_not_end_the_head(hides: str) -> None:
    """Round 2 of #1053: a `<body>` in a head's script ended the head there, and the `<title>`
    after it was not read, where main read it."""
    page = (f"<html><head>{hides}<title>{TITLE} | Fictional Agency</title></head><body>"
            "<svg><title>A drawing</title></svg></body></html>")  # fmt: skip
    assert fetching.page_titles(page.encode()).splitlines() == [TITLE, "Fictional Agency"]


@pytest.mark.parametrize("empty", ["<!-->", "<!--->", "<!---->"])
def test_an_empty_comment_in_a_head_closes_where_it_ends(empty: str) -> None:
    """Round 1 of #1066: `<!-->` was read to the next `-->`, none here, so the head ran to the
    page's end, and a head with no `<title>` took a drawing's in its body as the page's."""
    page = (f"<html><head>{empty}<meta charset=utf-8></head><body><svg><title>A drawing"
            "</title></svg><h1>Annual figures</h1></body></html>")  # fmt: skip
    assert fetching.page_titles(page.encode()).splitlines() == ["Annual figures"]


def test_a_page_of_headings_never_closed_does_not_stall_the_title_reader() -> None:
    """Round 1 of #1053: a lazy `(.*?)</h1>` read from each of a page's opened headings to
    its end, a scan as long as the square of a page of headings never closed: 16.9 s for
    this one. The budget and why it is not a ratio: `tests/data/timing_budgets.yaml`."""
    import time

    hostile = (("<h2>" + "x" * 40) * 1_000 + "<h1>" * 10_000).encode()
    started = time.perf_counter()
    assert fetching.page_titles(hostile) == ""
    assert time.perf_counter() - started < 0.5


def test_a_web_page_with_a_short_title_is_not_kept(paper) -> None:
    url = "https://agency.test/report"
    cite(paper, page2020={"@": "online", "title": "Annual report", "url": url})
    (outcome,), wanted = sync(paper, Table({url: page("<title>Annual report</title>")}))
    assert outcome.status == copies.NO_COPY
    assert wanted[0].why[-1] == "its title is too short to show that a page is the work"


def test_the_page_of_an_article_or_of_a_work_with_a_doi_is_never_kept(paper) -> None:
    """A journal's page for an article shows its title, and is not the article."""
    url = "https://journal.test/hepatic"
    cite(paper, hepatic2021={"@": "misc", "title": TITLE, "doi": DOI, "url": url},
         page2020={"title": "A disproportionality signal for a fictional drug class",
                   "url": "https://journal.test/signal"})  # fmt: skip
    table = Table({PLACES.openalex + DOI: openalex(is_oa=False),
                   url: page(f"<title>{TITLE}</title>"),
                   "https://journal.test/signal": page(
                       "<title>A disproportionality signal for a fictional drug class</title>")})
    outcomes, _ = sync(paper, table)
    assert {one.status for one in outcomes} == {copies.NO_COPY}
    assert not list(sources(paper).glob("*.html"))
