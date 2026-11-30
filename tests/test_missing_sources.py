"""A cited work with no copy is listed with its link, before the co-authors' pages go out (#806).

The package drives no browser: the list, with each work's DOI link, is what an agent or the
author saves from, through the Zotero Connector, and `sync-sources` copies what Zotero then holds
(tests/test_sync_sources.py).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_guide import settled

from manuscript_guard import guide
from manuscript_guard.checking.items import digest_of, items_from
from manuscript_guard.checking.produce import produce, unstored_lines, works_not_stored
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.guide import decide

COHORT, SIGNAL = "fictionalHepaticCohort2021", "fictionalClassSignal2019"
LINK = "https://doi.org/10.1234/cohort.1"


@pytest.fixture
def missing(project: Path) -> Path:
    """The example with the cohort's copy gone, and its DOI in the bibliography."""
    folder = project / "literature"
    (folder / "sources" / f"{COHORT}.txt").unlink()
    bib = folder / "references.bib"
    entry = f"@article{{{COHORT},"
    bib.write_text(bib.read_text(encoding="utf-8").replace(
        entry, f"{entry}\n  doi     = {{https://doi.org/10.1234/Cohort.1}},"), encoding="utf-8")
    return project


def entries(root: Path, key: str) -> list[dict]:
    document, _unread = produce(load_project(root)[0])
    return [entry for item in document["items"] for entry in item.get("unstored") or ()
            if entry["key"] == key]  # fmt: skip


def test_an_item_gives_the_link_of_a_work_with_no_copy(missing: Path) -> None:
    found = entries(missing, COHORT)
    assert found and {entry["link"] for entry in found} == {LINK}
    (missing / "literature" / "sources" / f"{SIGNAL}.txt").unlink()
    assert all("link" not in entry for entry in entries(missing, SIGNAL)), "it has no DOI"


def test_the_link_is_no_part_of_what_an_item_asks(missing: Path) -> None:
    document, _unread = produce(load_project(missing)[0])
    item = next(one for one in document["items"] if one.get("unstored"))
    assert digest_of(item) == digest_of({k: v for k, v in item.items() if k != "unstored"})


def test_checker_build_lists_each_work_with_its_link_and_the_connector(
    missing: Path, capsys
) -> None:
    assert main(["checker", "build", str(missing), "--all"]) == 0
    out = capsys.readouterr().out
    assert f"@{COHORT}" in out and f"nothing stored; {LINK}; save its PDF as" in out
    assert "your Zotero Connector" in out
    page = next((missing / "checks").glob("check-*.html")).read_text(encoding="utf-8")
    assert LINK in page


def test_a_list_with_no_link_is_as_it_was(project: Path) -> None:
    (project / "literature" / "sources" / f"{SIGNAL}.txt").unlink()
    document, _unread = produce(load_project(project)[0])
    (line,) = [one for one in unstored_lines(items_from(document, project / "x.json"))
               if f"@{SIGNAL}" in one and "Cited statements" in one]  # fmt: skip
    assert "(nothing stored; save its PDF as literature/sources/" in line


def test_the_works_not_stored_are_those_with_no_full_text_anywhere(missing: Path) -> None:
    project = load_project(missing)[0]
    assert works_not_stored(project) == (COHORT, SIGNAL), "the second's entry reads an abstract"
    (missing / "literature" / "sources" / f"{COHORT}.txt").write_text("words", encoding="utf-8")
    assert works_not_stored(project) == (SIGNAL,)


def test_next_says_to_store_them_before_a_page_goes_out(tmp_path: Path) -> None:
    state = settled(tmp_path, stage="internal-review", unstored=(COHORT, SIGNAL))
    ids = [action.id for action in decide(state)]
    assert ids.index("optional:sources") + 1 == ids.index("optional:checker")
    action = decide(state)[ids.index("optional:sources")]
    assert action.skill == "literature-verify" and action.argv[0] == "sync-sources"
    assert "2 cited works with no full text here" in action.title
    assert f"@{COHORT}, @{SIGNAL}" in action.title
    many = settled(tmp_path, stage="internal-review", unstored=tuple("abcdefg"))
    title = next(a.title for a in decide(many) if a.id == "optional:sources")
    assert title.endswith("@a, @b, @c, @d, @e and 2 more")
    for other in (settled(tmp_path, stage="internal-review"),
                  settled(tmp_path, stage="drafting", unstored=(COHORT,)),
                  settled(tmp_path, stage="submission", format="latex", unstored=(COHORT,))):
        assert "optional:sources" not in {action.id for action in decide(other)}


def test_next_reads_them_from_internal_review_on(missing: Path, capsys) -> None:
    assert guide.inspect(missing, stage="internal-review").unstored == (COHORT, SIGNAL)
    assert guide.inspect(missing, stage="drafting").unstored == ()
    assert main(["next", str(missing), "--json", "--stage", "internal-review"]) == 0
    assert json.loads(capsys.readouterr().out)["notes"] == []
