"""`sync-bib`, which writes `literature/references.bib` from the keys the manuscript cites.

A mutation run on `gates/citations.py` after #1115 rewrote `sync_bib` (December 2026)
changed these lines and every test that calls it still passed: the message where nothing is
cited; the old file read where there is none, or read strictly; Zotero asked to export no
key; Zotero's entries dropped; the blank line between Zotero's entries, the toolkit's and the
author's own doubled or spelt otherwise, or something put before the first of them; the folders
above the literature folder left unmade; and, on Windows, the file's encoding and line ends.
Each test here fails on such a change."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from conftest import EXAMPLE, IGNORE, before_the_example_cited_a_doi

from manuscript_guard import software, zotero
from manuscript_guard.contracts.project import load_project
from manuscript_guard.gates import citations
from manuscript_guard.gates.citations import sync_bib
from manuscript_guard.zotero import Lookup, ZoteroUnavailable

DOI_KEY = "doi:10.5555/fictional.1"
#: An entry the author wrote by hand under a DOI key, which `sync-bib` keeps as it stands.
OWN = f"@article{{{DOI_KEY},\n  title = {{Mine}},\n}}\n"
#: Zotero's export of the one plain key cited, with a letter outside ASCII.
EXPORTED = "@article{fictionalHepaticCohort2021,\n  author = {Müller, Anna},\n}\n"


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    """The example as it stood before `lookup` wrote an entry into its references.bib (A1)."""
    root = tmp_path / "paper"
    shutil.copytree(EXAMPLE, root, ignore=IGNORE)
    return before_the_example_cited_a_doi(root)


def _cites(root: Path, text: str) -> None:
    """The manuscript is one paragraph, `text`, and has no supplement."""
    shutil.rmtree(root / "manuscript" / "supplementary")
    (root / "manuscript" / "main.md").write_text(f"# Methods\n\n{text}\n", encoding="utf-8")


def _bib(root: Path) -> Path:
    return root / "literature" / "references.bib"


def _zotero(monkeypatch: pytest.MonkeyPatch, exported: str) -> dict[str, list]:
    """Zotero holding no entry of the toolkit's and exporting `exported`: what it is asked."""
    asked: dict[str, list] = {"lookup": [], "export": []}

    def lookup(keys):
        asked["lookup"].append(tuple(keys))
        return Lookup()

    def export(keys):
        asked["export"].append(list(keys))
        return exported

    monkeypatch.setattr(citations, "lookup", lookup)
    monkeypatch.setattr(zotero, "export", export)
    return asked


def _sync(root: Path) -> tuple[Path, int]:
    return sync_bib(load_project(root)[0])


def test_the_toolkits_entry_is_written_alone_where_nothing_else_is_cited(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, "Checked with [@manuscript-guard].")
    asked = _zotero(monkeypatch, EXPORTED)
    path, count = _sync(paper)
    assert (count, path.read_text(encoding="utf-8")) == (1, software.bibtex())
    assert asked == {"lookup": [("manuscript-guard",)], "export": []}


def test_zoteros_entries_the_toolkits_and_the_authors_own_are_a_blank_line_apart(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, f"As found [@fictionalHepaticCohort2021; @{DOI_KEY}], with [@manuscript-guard].")
    _bib(paper).write_bytes(OWN.encode("utf-8"))
    asked = _zotero(monkeypatch, EXPORTED)
    path, count = _sync(paper)
    # Read as bytes: UTF-8 and line feeds on every system, as Zotero's export is written.
    written = EXPORTED + "\n" + software.bibtex() + "\n" + OWN
    assert (count, path.read_bytes()) == (3, written.encode("utf-8"))
    assert asked == {"lookup": [("manuscript-guard",)], "export": [["fictionalHepaticCohort2021"]]}


def test_the_authors_own_entries_are_written_alone_where_zotero_exports_nothing(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, f"As found [@fictionalHepaticCohort2021; @{DOI_KEY}].")
    _bib(paper).write_bytes(OWN.encode("utf-8"))
    asked = _zotero(monkeypatch, "")
    path, count = _sync(paper)
    assert (count, path.read_text(encoding="utf-8")) == (2, OWN)
    # The toolkit is not cited, so Zotero is not asked for its entry.
    assert asked == {"lookup": [], "export": [["fictionalHepaticCohort2021"]]}


def test_the_file_and_the_folders_above_it_are_made_where_there_are_none(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, "As found [@fictionalHepaticCohort2021].")
    with (paper / "paper.yaml").open("a", encoding="utf-8") as settings:
        settings.write("\npaths:\n  literature: sources/literature\n")
    _zotero(monkeypatch, EXPORTED)
    path, count = _sync(paper)
    assert path.parts[-3:] == ("sources", "literature", "references.bib")
    assert (count, path.read_text(encoding="utf-8")) == (1, EXPORTED)


def test_an_entry_in_bytes_that_are_not_utf8_is_kept_as_far_as_it_reads(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, f"As found [@fictionalHepaticCohort2021; @{DOI_KEY}].")
    _bib(paper).write_bytes(OWN.replace("Mine", "Müller").encode("latin-1"))
    _zotero(monkeypatch, EXPORTED)
    path, _count = _sync(paper)
    kept = OWN.replace("Mine", "M" + chr(0xFFFD) + "ller")
    assert path.read_text(encoding="utf-8") == EXPORTED + "\n" + kept


def test_a_manuscript_that_cites_nothing_is_refused_with_the_reason(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cites(paper, "No work is cited here.")
    before = _bib(paper).read_bytes()
    asked = _zotero(monkeypatch, EXPORTED)
    with pytest.raises(ZoteroUnavailable) as refused:
        _sync(paper)
    assert str(refused.value) == "the manuscript cites nothing, so there is no bibliography"
    assert asked == {"lookup": [], "export": []}
    assert _bib(paper).read_bytes() == before
