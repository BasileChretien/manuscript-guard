"""A work cited by its DOI or PMID: `lookup` asks the registries for it and writes its entry
into the block of `references.bib` kept for written entries; G7 says where there is none, or
where the block is not what the records write; `sync-bib` keeps the block (DESIGN.md, "A work
cited by its identifier is looked up, and its entry written from the answer").

The registries are a table of answers (`test_lookup.Table`): no test opens a connection.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import before_the_example_cited_a_doi
from test_lookup import (
    DOI,
    EXAMPLE,
    PMID,
    SERVICES,
    TODAY,
    Table,
    _registries,
)

from manuscript_guard.cli import main
from manuscript_guard.contracts.project import load_project
from manuscript_guard.gates.citations import check_citations, sync_bib
from manuscript_guard.gates.lookups import TITLE_HELD, title_held, title_words
from manuscript_guard.literature import written
from manuscript_guard.literature.bibfile import read_entries
from manuscript_guard.literature.lookups import read_record
from manuscript_guard.lookup import run as lookup
from manuscript_guard.lookup.http import Response

DOI_KEY = f"doi:{DOI}"
PMID_KEY = f"pmid:{PMID}"
PANDOC = shutil.which("pandoc")


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    """The example, citing a work by its DOI and another by its PMID besides its own keys. The
    work it cites by its DOI itself is taken out, with its entry, so that the block holds only
    what these tests write."""
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".git"))
    before_the_example_cited_a_doi(root)
    main = root / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    text = text.replace("This analysis asks whether",
                        f"Others agree [@{DOI_KEY}; @{PMID_KEY}].\n\nThis analysis asks whether")
    main.write_text(text, encoding="utf-8")
    return root


def _project(root: Path):
    return load_project(root)[0]


def _run(root: Path, table: Table, *, again: bool = False) -> list[str]:
    project = _project(root)
    said: list[str] = []
    lookup.run(project, lookup.plan(project, again=again), transport=table, services=SERVICES,
               credentials=lookup.Credentials(), pacer=lookup.Pacer(sleep=lambda s: None),
               today=TODAY, said=said.append)  # fmt: skip
    return said


def _bib(root: Path) -> str:
    return (root / "literature" / "references.bib").read_text(encoding="utf-8")


def _findings(root: Path):
    """G7 with Zotero closed, as `test_corruption._g7` reads it: a test opens no connection."""
    from unittest import mock

    from manuscript_guard.contracts import load_namespace

    project = _project(root)
    _namespace, _results, literature, _ = load_namespace(project)
    with mock.patch("manuscript_guard.gates.citations.available", return_value=False):
        return check_citations(project, literature).findings


def _codes(root: Path) -> list[str]:
    return [f.code for f in _findings(root)]


# ---------------------------------------------------------------------- what lookup writes


def test_a_doi_key_and_a_pmid_key_are_looked_up_and_their_entries_written(paper: Path) -> None:
    original = _bib(paper)
    said = _run(paper, _registries())
    project = _project(paper)
    record = read_record(project, DOI_KEY)
    assert record["identifiers"] == {"doi": DOI}
    assert record["entry_sha256"] == written.identifier_digest("doi", DOI)
    # A PMID key: PubMed, and Crossref and OpenAlex for the DOI PubMed gives the work.
    record = read_record(project, PMID_KEY)
    assert record["identifiers"] == {"pmid": PMID}
    assert set(record["sources"]) == {"pubmed", "crossref", "openalex"}
    bib = _bib(paper)
    assert bib.count(written.BEGIN) == bib.count(written.END) == 1
    assert written.written_keys(project) == {DOI_KEY, PMID_KEY}
    inside = written.current(project)
    assert f"@article{{{DOI_KEY},\n" in inside and f"@article{{{PMID_KEY},\n" in inside
    assert "  journaltitle = {Journal of Examples},\n  date = {2021-03}" in inside
    assert "  pages = {101--109},\n" in inside
    assert f"  eprint = {{{PMID}}},\n  eprinttype = {{pubmed}},\n" in inside
    assert any("wrote the entries of 2 key(s)" in line for line in said)
    # The example's own entries are kept as they were, byte for byte.
    assert bib.startswith(original.rstrip("\n"))


def test_a_lookup_with_every_record_current_asks_nobody_and_writes_the_block(
    paper: Path,
) -> None:
    _run(paper, _registries())
    bib = paper / "literature" / "references.bib"
    first = bib.read_text(encoding="utf-8")
    bib.write_text(first.replace("Journal of Examples}", "Journal of Something Else}"),
                   encoding="utf-8")  # fmt: skip
    table = _registries()
    _run(paper, table)
    assert table.sent == []
    assert bib.read_text(encoding="utf-8") == first


def test_an_entry_of_the_author_s_under_the_key_is_kept_and_none_written(paper: Path) -> None:
    bib = paper / "literature" / "references.bib"
    own = f"@article{{{DOI_KEY},\n  title = {{My own title}},\n  doi = {{{DOI}}},\n}}\n"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + own, encoding="utf-8")
    _run(paper, _registries())
    project = _project(paper)
    assert written.written_keys(project) == {PMID_KEY}
    assert own in _bib(paper)
    # Its record is bound to the entry, as any entry's is.
    assert read_record(project, DOI_KEY)["identifiers"] == {"doi": DOI}


def test_a_doi_only_doi_org_knows_is_looked_up_and_no_entry_written(paper: Path) -> None:
    absent = Response(404, {}, b"Resource not found.")
    said = _run(paper, _registries(crossref=absent))
    assert DOI_KEY not in written.written_keys(_project(paper))
    assert any(line.startswith(f"@{DOI_KEY}: no entry written: only doi.org knows")
               for line in said)  # fmt: skip
    codes = _codes(paper)
    assert "identifier-key-unwritten" in codes
    assert "citation-unresolved" not in codes


# ------------------------------------------------------------------------- the title


@pytest.mark.parametrize(("given", "wanted"), [
    # Sentence case: each word with a capital after the first is locked, as Better BibTeX
    # locks a Zotero title's, so pandoc keeps it (Basile, 2026-12-16).
    ("COVID-19 in the United Kingdom: a study of <i>Escherichia coli</i>",
     "COVID-19 in the {United} {Kingdom}: a study of \\textit{{Escherichia} coli}"),
    # Title Case: written as given, unlocked; locked, it would be G7's own warning.
    ("Effects of Long-Term Lockdown Measures on Mental Health",
     "Effects of Long-Term Lockdown Measures on Mental Health"),
    # A title's first word is a sentence's, and pandoc keeps its capital; one further on
    # it lowers unless locked (pandoc 3.9.0.2).
    ("Water H<sub>2</sub>O &amp; 5% salt: {braces} and_more",
     "Water {H}\\textsubscript{2}{O} \\& 5\\% salt: \\{braces\\} and\\_more"),
])  # fmt: skip
def test_a_registry_s_title_is_written_for_pandoc_to_print(given: str, wanted: str) -> None:
    assert written.title(given) == wanted


@pytest.mark.skipif(PANDOC is None, reason="pandoc is not installed")
def test_pandoc_prints_a_written_title_s_names_as_the_registry_gives_them(tmp_path: Path) -> None:
    title = "A study of mortality in the United Kingdom and in Japan"
    entry = f"@article{{k,\n  title = {{{written.title(title)}}},\n}}\n"
    (tmp_path / "r.bib").write_text(entry, encoding="utf-8")
    shown = subprocess.run([PANDOC, "-f", "biblatex", "-t", "csljson", str(tmp_path / "r.bib")],
                           capture_output=True, text=True, check=True, timeout=60)  # fmt: skip
    assert json.loads(shown.stdout)[0]["title"] == title


@pytest.mark.skipif(PANDOC is None, reason="pandoc is not installed")
def test_pandoc_prints_a_written_tilde_and_circumflex_as_the_characters(tmp_path: Path) -> None:
    title = "About ~5 per x^2 and y~z: A & b, 5% {c}"
    entry = f"@article{{k,\n  title = {{{written.title(title)}}},\n}}\n"
    (tmp_path / "r.bib").write_text(entry, encoding="utf-8")
    shown = subprocess.run([PANDOC, "-f", "biblatex", "-t", "csljson", str(tmp_path / "r.bib")],
                           capture_output=True, text=True, check=True, timeout=60)  # fmt: skip
    assert json.loads(shown.stdout)[0]["title"] == title


def _read_back(tmp_path: Path, value: str) -> str:
    bib = tmp_path / "r.bib"
    bib.write_text(f"@article{{k,\n  title = {{{value}}},\n}}\n", encoding="utf-8")
    return read_entries(bib)["k"]["title"]


def test_a_tilde_between_letters_or_a_backslash_is_a_word_the_registry_lacks(
    tmp_path: Path,
) -> None:
    """Known gaps, "A tilde between two letters or a backslash in a registry's title is read
    otherwise by G7": read with its braces gone, `y\\~{}z` is the one word "yz", and
    `\\textbackslash{}` the word "backslash", which in a written title of five words puts it
    below `TITLE_HELD`; a tilde before a word or a number reads as the registry's."""
    for given, extra in (("Dose of y~z in rats", ["yz"]), ("The a \\ b ratio", ["backslash"])):
        cited = title_words(_read_back(tmp_path, written.title(given)))
        assert [word for word in cited if word not in title_words(given)] == extra, cited
        assert len(cited) == 5
        assert title_held(_read_back(tmp_path, written.title(given)), given) < TITLE_HELD
    held = "About ~5 per ~z dose in rats"
    assert title_held(_read_back(tmp_path, written.title(held)), held) == 1.0


# -------------------------------------------------------------------------- what G7 says


def test_a_doi_key_never_looked_up_is_said_so_in_place_of_unresolved(paper: Path) -> None:
    codes = _codes(paper)
    assert codes.count("identifier-key-not-looked-up") == 2
    assert "citation-unresolved" not in codes


def test_a_written_entry_is_checked_as_any_entry_with_its_identifier(paper: Path) -> None:
    _run(paper, _registries())
    codes = _codes(paper)
    assert not {"identifier-key-not-looked-up", "identifier-key-unwritten",
                "identifier-entries-stale", "citation-unresolved", "lookup-entry-changed",
                "lookup-missing", "reference-title-locked"} & set(codes)  # fmt: skip


def test_a_written_entry_edited_by_hand_is_stale(paper: Path) -> None:
    _run(paper, _registries())
    bib = paper / "literature" / "references.bib"
    bib.write_text(_bib(paper).replace("Journal of Examples}", "Journal of Elsewhere}", 1),
                   encoding="utf-8")  # fmt: skip
    findings = [f for f in _findings(paper) if f.code == "identifier-entries-stale"]
    assert len(findings) == 1
    assert f"not as its record writes it: @{DOI_KEY}" in findings[0].message


def test_a_written_entry_no_longer_cited_is_stale_and_not_an_uncited_entry(paper: Path) -> None:
    _run(paper, _registries())
    main = paper / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8").replace(f"; @{PMID_KEY}", ""),
                    encoding="utf-8")  # fmt: skip
    findings = _findings(paper)
    stale = [f for f in findings if f.code == "identifier-entries-stale"]
    assert len(stale) == 1 and f"no longer cited: @{PMID_KEY}" in stale[0].message
    assert not any(PMID_KEY in f.message for f in findings if f.code.startswith("reference-unc"))


def test_two_opening_lines_are_a_broken_block(paper: Path) -> None:
    _run(paper, _registries())
    bib = paper / "literature" / "references.bib"
    bib.write_text(_bib(paper) + written.BEGIN + "\n", encoding="utf-8")
    assert "identifier-entries-stale" in _codes(paper)
    # Refused before anyone is asked: the entries would be read as the author's.
    table = _registries()
    with pytest.raises(written.Broken):
        _run(paper, table)
    assert table.sent == []
    assert main(["lookup", str(paper)]) == 2


def test_no_reference_source_is_not_said_for_identifier_keys_alone(tmp_path: Path,
                                                                   monkeypatch) -> None:
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".git"))
    (root / "literature" / "references.bib").unlink()
    main = root / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    for key in ("fictionalHepaticCohort2021", "fictionalClassSignal2019"):
        text = text.replace(f"@{key}", f"@{DOI_KEY}")
    main.write_text(text, encoding="utf-8")
    codes = _codes(root)
    assert "no-reference-source" not in codes and "pinning-unchecked" not in codes
    assert "identifier-key-not-looked-up" in codes


# ------------------------------------------------------------------------------ sync-bib


def test_sync_bib_keeps_the_block_and_the_author_s_identifier_entries(paper: Path,
                                                                      monkeypatch) -> None:
    _run(paper, _registries())
    bib = paper / "literature" / "references.bib"
    own = "@article{pmid:1,\n  title = {Mine},\n}\n"
    bib.write_text(_bib(paper) + "\n" + own, encoding="utf-8")
    block = written.current(_project(paper))
    asked: list[list[str]] = []

    def export(keys):
        asked.append(list(keys))
        return "".join(f"@article{{{key},\n  title = {{Z}},\n}}\n\n" for key in keys)

    monkeypatch.setattr("manuscript_guard.zotero.export", export)
    monkeypatch.setattr("manuscript_guard.gates.citations.lookup",
                        lambda keys: __import__("manuscript_guard.zotero").zotero.Lookup())
    sync_bib(_project(paper))
    assert asked == [["fictionalClassSignal2019", "fictionalHepaticCohort2021"]]
    text = _bib(paper)
    assert own in text
    assert written.current(_project(paper)) == block


def test_sync_bib_with_identifier_keys_alone_asks_zotero_nothing(paper: Path,
                                                                 monkeypatch) -> None:
    main = paper / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    for key in ("fictionalHepaticCohort2021", "fictionalClassSignal2019"):
        text = text.replace(f"@{key}", f"@{DOI_KEY}")
    main.write_text(text, encoding="utf-8")
    before = _bib(paper)

    def export(keys):
        raise AssertionError("Zotero was asked")

    monkeypatch.setattr("manuscript_guard.zotero.export", export)
    assert sync_bib(_project(paper))[1] == 0
    assert _bib(paper) == before


def test_sync_bib_asks_zotero_nothing_of_a_key_pandoc_cannot_read(paper: Path,
                                                                    monkeypatch) -> None:
    """Round 1 of #1156: a SICI DOI's key, which G7 refuses, is still no Zotero item's, so
    `sync-bib` does not ask Zotero for it: Better BibTeX refuses an export naming a key no item
    has, and `sync-bib` wrote nothing at all."""
    sici = "doi:10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E"
    main = paper / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8").replace("@fictionalHepaticCohort2021",
                                                    f"@{{{sici}}}")  # fmt: skip
    main.write_text(text, encoding="utf-8")
    asked: list[list[str]] = []

    def export(keys):
        asked.append(list(keys))
        return "".join(f"@article{{{key},\n  title = {{Z}},\n}}\n\n" for key in keys)

    monkeypatch.setattr("manuscript_guard.zotero.export", export)
    monkeypatch.setattr("manuscript_guard.gates.citations.lookup",
                        lambda keys: __import__("manuscript_guard.zotero").zotero.Lookup())
    sync_bib(_project(paper))
    assert asked == [["fictionalClassSignal2019"]]


def test_sync_bib_asks_zotero_for_a_key_lookup_writes_no_entry_for(paper: Path,
                                                                     monkeypatch) -> None:
    """Round 1 of #1115: a malformed identifier as the key is not one `lookup` writes an
    entry for, so `sync-bib` asks Zotero for it as for any key, and keeps no entry of the
    author's under it beside Zotero's."""
    main = paper / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8").replace(
        "@fictionalHepaticCohort2021", "@arxiv:17060.3762").replace(
        "@fictionalClassSignal2019", "@doi:10.1038")
    main.write_text(text, encoding="utf-8")
    bib = paper / "literature" / "references.bib"
    bib.write_text("@article{arxiv:17060.3762,\n  title = {Mine},\n}\n", encoding="utf-8")
    asked: list[list[str]] = []

    def export(keys):
        asked.append(list(keys))
        return "".join(f"@article{{{key},\n  title = {{Z}},\n}}\n\n" for key in keys)

    monkeypatch.setattr("manuscript_guard.zotero.export", export)
    monkeypatch.setattr("manuscript_guard.gates.citations.lookup",
                        lambda keys: __import__("manuscript_guard.zotero").zotero.Lookup())
    sync_bib(_project(paper))
    assert asked == [["arxiv:17060.3762", "doi:10.1038"]]
    assert _bib(paper).count("@article{arxiv:17060.3762,") == 1
    assert "Mine" not in _bib(paper)


def test_crossref_s_types_are_written_as_biblatex_s(paper: Path) -> None:
    for kind, wanted in (("book-chapter", "@incollection"), ("posted-content", "@online"),
                         ("peer-review", "@misc")):  # fmt: skip
        record = {"identifiers": {"doi": DOI}, "sources": {"crossref": {
            "status": "found", "doi": DOI, "type": kind, "title": "A title",
            "container": "A book", "years": {"issued": 2021}}}}  # fmt: skip
        assert written.entry(DOI_KEY, record).startswith(f"{wanted}{{{DOI_KEY},\n")
