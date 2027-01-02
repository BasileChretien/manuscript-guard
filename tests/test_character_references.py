"""A character reference of any length, wherever a text from outside is read.

`html.unescape` asks Python for the number of `&#8722;`, and Python refuses one of more than 4,300
digits with a bare ValueError: a web page, a registry's title, a publisher's proof or somebody's
paper that holds one stopped the command that read it (the review of #1310, and #1328, which put
`screen` right). Every reader of such a text goes through `character_references`.
"""

from __future__ import annotations

import ast
import html
import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

import manuscript_guard
from manuscript_guard import roundtrip
from manuscript_guard.auditing import by_title
from manuscript_guard.character_references import shortened, unescaped
from manuscript_guard.cli import main
from manuscript_guard.communicate import own_doi
from manuscript_guard.gates import journal_quotes
from manuscript_guard.literature import fetching, sources, stated, written
from manuscript_guard.lookup import eupas, search
from manuscript_guard.proof import reading

SOURCE = Path(manuscript_guard.__file__).parent
EXAMPLE = Path(__file__).parents[1] / "example"
#: A reference Python does not read the number of, and a short one of the same character: no
#: character, past the last one; and an "I", behind zeros a browser reads past.
ALIKE = {f"&#{'9' * 5000};": "&#99999999;", f"&#{'0' * 5000}73;": "&#73;"}


def _paged(tmp_path: Path, read: Callable[[Path], str]) -> Callable[[str], str]:
    """`read` of a web page that holds the text in its words and in an attribute."""
    def said(text: str) -> str:
        page = tmp_path / "page.html"
        page.write_text(f"<html><body><p title='{text}'>Seen: {text}</p></body></html>",
                        encoding="utf-8")  # fmt: skip
        return read(page)

    return said


#: Each reader of a text from outside, given a folder to write in: the text to what it reads.
READERS: dict[str, Callable[[Path], Callable[[str], object]]] = {
    "a cited work's title, folded": lambda _: by_title.fold,
    "Crossref's title for the paper's DOI": lambda _: own_doi.fold_title,
    "a web page's title": lambda _: lambda text: fetching.page_titles(
        f'<meta name="citation_title" content="{text}">'.encode()),
    "the PDF a web page names": lambda _: lambda text: fetching.citation_pdf_url(
        f'<meta name="citation_pdf_url" content="/{text}.pdf">'.encode(), "https://x.test/"),
    "Crossref's abstract": lambda _: fetching.jats_text,
    "a stored page, in reading order": lambda at: _paged(at, sources.read_in_reading_order),
    "a stored page, for a quotation": lambda at: _paged(at, sources.read_source),
    "a quotation with a number": lambda _: lambda text: [
        stated.states_number(f"{text} was 14 mg", [number], cells=False) for number in ("14", "9")],
    "a registry's field, for references.bib": lambda _: written._text,
    "a registry's title, for references.bib": lambda _: lambda text: written._segments(
        f"{text} <i>{text}</i> {text}"),
    "a title found by search": lambda _: search._clean,
    "an abstract found by search": lambda _: search._abstract,
    "a page of the catalogue of studies": lambda _: lambda text: eupas._tree(
        f"<p title='{text}'>{text}</p>".encode()).text(),
    "a journal's page": lambda at: _paged(at, journal_quotes.page_text),
    "a publisher's proof": lambda _: reading._untagged,
    "a paragraph, as Word shows it": lambda _: lambda text: "".join(roundtrip._read(text).shows),
}  # fmt: skip


@pytest.mark.parametrize("reference", ALIKE, ids=["past the last", "behind zeros"])
@pytest.mark.parametrize("reader", READERS)
def test_a_long_reference_is_read_as_a_short_one_of_its_character(
    reader: str, reference: str, tmp_path: Path
) -> None:
    read = READERS[reader](tmp_path)
    assert read(f"A {reference}n b") == read(f"A {ALIKE[reference]}n b")


@pytest.mark.parametrize("written_as", [
    "&amp;&lt;&#8722;&#x2212;&nbsp;&#0;&#13;&#128;&notit;&#xD800;", "&#;&#x;&# 12;&12;& #12;",
    "&#" + "1" * 99 + ";", "&#" + "1" * 100, "&#x" + "0" * 5000 + "49;",
    "&amp;#" + "9" * 5000 + ";",
])  # fmt: skip
def test_any_other_text_is_read_as_it_was(written_as: str) -> None:
    assert unescaped(f"a{written_as}b") == html.unescape(f"a{written_as}b")


def test_a_text_of_many_long_references_is_read_in_linear_time(assert_linear) -> None:
    # The third is fifty at a time: a runner read two million alone too quickly to be timed.
    for unit in ("&#" + "9" * 120, "&#" + "9" * 99 + " ", "&#" * 50, "&#" + "0" * 200 + ";"):
        assert_linear(lambda n, unit=unit: unit * n, shortened, 500, f"by {unit[:6]!r}")
    assert_linear(lambda n: "&#" + "9" * n, unescaped, 50_000, "one reference")


# ----------------------------------------------------------------- through the commands

LONG = next(iter(ALIKE))


def test_a_paper_that_holds_one_is_audited_and_compared(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(
        f"# A trial\n\n## Results\n\nWe saw 14 of 20 patients (70%) [1].\n\n## References\n\n"
        f"1. Smith A, Jones B. {LONG} A trial of care at home. J Test. 2020;1(2):3-9.\n",
        encoding="utf-8")  # fmt: skip
    again = Path(shutil.copy(paper, tmp_path / "again.md"))
    assert main(["audit", str(paper)]) in (0, 1)
    assert main(["compare", str(paper), str(again)]) in (0, 1)
    assert "integer string conversion" not in capsys.readouterr().err


def test_a_stored_page_that_holds_one_is_checked(tmp_path: Path, capsys) -> None:
    """The whole of G7 "could not run", so nothing the literature gave was checked."""
    root = Path(shutil.copytree(EXAMPLE, tmp_path / "paper"))
    ledger = root / "literature" / "ledger.yaml"
    entry = yaml.safe_load(ledger.read_text(encoding="utf-8"))["entries"][0]
    (root / "literature" / "sources" / "page.html").write_text(
        f"<html><body><p>{LONG} {entry['quote']}</p></body></html>", encoding="utf-8")
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(
        entry["source_file"], "sources/page.html", 1), encoding="utf-8")  # fmt: skip
    main(["check", str(root), "--json"])
    said = json.loads(capsys.readouterr().out)["findings"]
    assert {"gate-errored", "quote-not-in-source"}.isdisjoint(one["code"] for one in said)


# --------------------------------------------------------------- no other way to read one

#: Who may ask Python itself, and why its text holds no long reference from outside.
PYTHONS_OWN = {
    "auditing/pdf_layout.py": "poppler's markup, which writes a page's `&` as `&amp;`",
    "reporting/rows.py": "poppler's markup, which writes a page's `&` as `&amp;`",
    "checking/bundle.py": "a page this tool wrote, its title escaped",
    "tracked.py": "a list this tool wrote, escaped; and a ValueError there is said",
}


def test_a_text_from_outside_is_read_by_one_way_alone() -> None:
    """`html.unescape`, and an `HTMLParser` fed a text that was not `shortened`, stop at a long
    reference. A new reader goes through `character_references`; one whose text cannot hold
    a long reference from outside is added to `PYTHONS_OWN` with why."""
    asking = set()
    for path in SOURCE.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "unescape" not in text and ".feed(" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            called = ast.unparse(node.func) if isinstance(node, ast.Call) else ""
            taken = isinstance(node, ast.ImportFrom) and node.module == "html" and any(
                name.name == "unescape" for name in node.names)  # fmt: skip
            fed = called.endswith(".feed") and "shortened(" not in ast.unparse(node.args[0])
            if called == "html.unescape" or taken or fed:
                asking.add(path.relative_to(SOURCE).as_posix())
    assert asking == {*PYTHONS_OWN, "character_references.py"}
