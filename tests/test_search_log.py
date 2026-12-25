"""The search log: `literature/searches.yaml`, `record search`, and what `check` says of a run.

The paper is the invented review of `tests/test_topics.py`. What each finding catches through
the whole `check` is also in `tests/test_corruption.py`.
"""

from __future__ import annotations

import copy
import csv
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_topics import PAPER, Results, keep, kept, write

from manuscript_guard import cli
from manuscript_guard.contracts import load_project
from manuscript_guard.gates.searches import check_searches
from manuscript_guard.gates.topics import check_topics
from manuscript_guard.literature.exports import COLUMNS
from manuscript_guard.literature.topics import query_names

ADA = "Ada Example"
#: What makes the paper a review, and what leaves it one of any other kind.
REVIEW, OTHER = "reporting_guideline: [SANRA]\n", ""
RUN, ROWS = "literature/searches/embase-1.yaml", "literature/searches/embase-1.csv"


def searches() -> dict[str, Any]:
    return copy.deepcopy({
        "schema": "manuscript-guard/searches/1",
        "searches": [
            {"id": "embase", "source": "Embase", "platform": "Elsevier", "kind": "database",
             "strategy": "'lithium'/exp AND 'kidney injury'/exp",
             "limits": {"languages": ["en", "fr"], "why": "the team reads these two"},
             "written_by": ADA, "checked_by": "Ben Example"},
            {"id": "kidney_harm", "source": "PubMed", "kind": "database",
             "strategy": '"drug-induced" AND "kidney injury"[tiab]'},
        ],
    })  # fmt: skip


def log(root: Path, document: object) -> Path:
    return write(root, "literature/searches.yaml",
                 yaml.safe_dump(document, sort_keys=False, allow_unicode=True))  # fmt: skip


def ris(*titles: str, tag: str = "L20") -> str:
    return "".join(
        f"TY  - JOUR\nDB  - Embase\nU2  - {tag}{at:05d}\nT1  - {title}\nA1  - Example, Zoé\n"
        f"PY  - 2024\nAB  - An abstract the publisher owns.\nER  - \n"
        for at, title in enumerate(titles, 1))  # fmt: skip


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write(tmp_path, "paper.yaml", "schema: manuscript-guard/paper/1\n"
                                  "title: Medicines and kidney injury\n")  # fmt: skip
    write(tmp_path, "manuscript/main.md", PAPER)
    log(tmp_path, searches())
    write(tmp_path, "downloads/savedrecs.ris", ris("Lithium and the kidney", "Lithium, again"))
    return tmp_path


def record(root: Path, *more: str, search: str = "embase", records: int = 2,
           on: str = "2026-11-02", by: str = ADA,
           files: tuple[str, ...] = ("downloads/savedrecs.ris",)) -> int:  # fmt: skip
    given = [part for one in files for part in ("--file", str(root / one))]
    return cli.main(["record", "search", str(root), "--search", search, "--records", str(records),
                     "--on", on, "--as", by, *given, *more])  # fmt: skip


def read(root: Path, name: str = RUN) -> dict[str, Any]:
    return yaml.safe_load((root / name).read_text(encoding="utf-8"))


def found(root: Path, stage: str = "drafting") -> list:
    project, _ = load_project(root)
    return list(check_searches(project, stage).findings)


def codes(root: Path, stage: str = "drafting") -> list[tuple[str, str]]:
    return [(one.code, one.severity) for one in found(root, stage)]


def held(root: Path) -> dict[str, bytes]:
    """Every file under `literature/`, to tell that nothing was written."""
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted((root / "literature").rglob("*")) if path.is_file()}  # fmt: skip


# ------------------------------------------------------------------- a run is recorded


def test_a_run_is_recorded_with_its_rows_and_what_it_was(root: Path, capsys) -> None:
    assert record(root) == 0
    said = capsys.readouterr().out
    assert "recorded in literature/searches/embase-1.yaml" in said and "2 records" in said
    run = read(root)
    (file,) = run.pop("files")
    assert {name: said for name, said in run.items() if not name.endswith("_sha256")} == {
        "schema": "manuscript-guard/search-run/1", "search": "embase", "number": 1,
        "asked_by": "hand", "source": "Embase", "platform": "Elsevier", "kind": "database",
        "strategy": "'lithium'/exp AND 'kidney injury'/exp",
        "limits": {"languages": ["en", "fr"], "why": "the team reads these two"},
        "written_by": ADA, "checked_by": "Ben Example",
        "searched_on": "2026-11-02", "run_by": ADA, "records": 2, "records_read": 2,
    }  # fmt: skip
    assert (file["name"], file["format"], file["records"]) == ("embase-1.ris", "ris", 2)
    with (root / ROWS).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == list(COLUMNS)
    assert rows[1][:5] == ["L2000001", "", "", "Lithium and the kidney", "Example, Zoé"]
    assert codes(root, "submission") == []


def test_a_strategy_of_several_lines_is_written_as_it_was_run(root: Path) -> None:
    """A strategy of thirty lines is read by a librarian, in the record as in the list."""
    document = searches()
    strategy = "1. exp Lithium/\n2. kidney injury.ti,ab.\n3. 1 and 2\n"
    document["searches"][0]["strategy"] = strategy
    log(root, document)
    assert record(root) == 0
    assert read(root)["strategy"] == strategy
    assert "strategy: |\n  1. exp Lithium/\n  2. kidney" in (root / RUN).read_text("utf-8")


def test_the_export_is_kept_as_it_came_and_out_of_git(root: Path) -> None:
    """It holds abstracts, which are the publishers' text; the rows hold none."""
    assert record(root) == 0
    exports = root / "literature/searches/exports"
    kept_as = (exports / "embase-1.ris").read_bytes()
    assert kept_as == (root / "downloads/savedrecs.ris").read_bytes()
    assert "*\n!.gitignore\n" in (exports / ".gitignore").read_text(encoding="utf-8")
    assert "abstract" not in (root / ROWS).read_text(encoding="utf-8")
    assert "abstract" not in (root / RUN).read_text(encoding="utf-8")


def test_a_search_run_again_is_its_next_run(root: Path) -> None:
    assert record(root) == 0
    first = held(root)
    write(root, "downloads/later.ris", ris("Lithium in 2026"))
    assert record(root, records=1, on="2026-12-01", files=("downloads/later.ris",)) == 0
    after = held(root)
    assert {name: after[name] for name in first} == first
    assert read(root, "literature/searches/embase-2.yaml")["number"] == 2
    assert codes(root) == []


def test_the_same_run_is_not_recorded_twice(root: Path, capsys) -> None:
    assert record(root) == 0
    before = held(root)
    assert record(root) == 2
    assert "is recorded already, as embase-1" in capsys.readouterr().err
    assert held(root) == before


def test_a_run_of_several_files_is_one_run(root: Path) -> None:
    """A database that gives 500 records at a time gives a search in several files."""
    write(root, "downloads/next.txt", "PMID- 31000001\nTI  - Lithium, once more\nDP  - 2020\n")
    assert record(root, records=3,
                  files=("downloads/savedrecs.ris", "downloads/next.txt")) == 0  # fmt: skip
    assert [one["name"] for one in read(root)["files"]] == ["embase-1-1.ris", "embase-1-2.nbib"]
    assert codes(root, "submission") == []


def test_a_search_that_found_nothing_needs_no_file(root: Path) -> None:
    assert record(root, records=0, files=()) == 0
    assert read(root)["records"] == 0 and read(root)["files"] == []
    assert codes(root, "submission") == []


def test_a_run_whose_run_before_was_taken_away_takes_a_number_never_used(root: Path) -> None:
    assert record(root) == 0
    write(root, "downloads/later.ris", ris("Lithium in 2026"))
    assert record(root, records=1, files=("downloads/later.ris",)) == 0
    for name in (RUN, ROWS):
        (root / name).unlink()
    write(root, "downloads/last.ris", ris("Lithium, last"))
    assert record(root, records=1, files=("downloads/last.ris",)) == 0
    assert (root / "literature/searches/embase-3.yaml").is_file()


def test_a_work_of_fifteen_thousand_authors_is_read_again_as_it_was_filed(root: Path) -> None:
    """More than a cell of a CSV may hold by Python's default: such papers exist."""
    crowd = "".join(f"A1  - Collaborator, Number {at}\n" for at in range(15_000))
    text = ris("A trial of everybody").replace("A1  - Example, Zoé\n", crowd)
    write(root, "downloads/crowd.ris", text)
    assert record(root, records=1, files=("downloads/crowd.ris",)) == 0
    assert codes(root, "submission") == []


# --------------------------------------------------------------- what is not recorded


@pytest.mark.parametrize(("given", "said"), [
    ({"search": "scopus"}, "literature/searches.yaml has no search `scopus`; it has embase, "
                           "kidney_harm"),
    ({"records": 3}, "Embase showed 3 records, and 2 were read"),
    ({"records": 1}, "Embase showed 1 record, and 2 were read"),
    ({"on": "yesterday"}, "--on is the day it ran, as YYYY-MM-DD"),
    ({"on": "2026-02-30"}, "--on is the day it ran, as YYYY-MM-DD"),
    ({"on": (date.today() + timedelta(days=2)).isoformat()}, "is after today"),
    ({"by": "Claude"}, "cannot file a search by hand"),
    ({"by": "  "}, "--as names the person who ran the search"),
    ({"files": ("downloads/gone.ris",)}, "gone.ris"),
    ({"files": ("downloads/savedrecs.ris",) * 2, "records": 4}, "is given twice"),
    ({"files": ("manuscript/main.md",)}, "is no export this reads"),
])  # fmt: skip
def test_what_check_would_fail_is_not_recorded(root: Path, capsys, given: dict, said: str) -> None:
    before = held(root)
    assert record(root, **given) == 2
    err = capsys.readouterr().err
    assert "nothing was recorded" in err and said in err
    assert held(root) == before


def test_a_count_below_nought_is_refused_by_the_parser(root: Path, capsys) -> None:
    """Before the search is looked at: `--records` says its least (`cli.Whole`)."""
    before = held(root)
    with pytest.raises(SystemExit) as stopped:
        record(root, records=-1)
    assert stopped.value.code == 2
    assert "--records: '-1' is not a whole number of 0 or more" in capsys.readouterr().err
    assert held(root) == before


def test_a_person_named_as_a_model_is_files_a_search(root: Path, capsys) -> None:
    """Claude is a given name too (`signatures.py`). It was refused, and told to give initials."""
    assert record(root, by="Claude Opus") == 2
    assert "cannot file a search by hand" in capsys.readouterr().err
    assert record(root, by="Claude Bernard") == 0
    assert read(root)["run_by"] == "Claude Bernard"


@pytest.mark.parametrize("why", ["noted", "n/a", " "])
def test_a_count_that_differs_needs_a_reason_that_says_something(root: Path, capsys, why) -> None:
    assert record(root, "--why", why, records=3) == 2
    assert "gives no reason" in capsys.readouterr().err
    assert record(root, "--why", "Embase leaves out duplicates as it exports", records=3) == 0
    assert read(root)["why"] == "Embase leaves out duplicates as it exports"
    assert codes(root, "submission") == []


def test_a_paper_that_keeps_no_searches_is_told_where_to_write_one(root: Path, capsys) -> None:
    (root / "literature/searches.yaml").unlink()
    assert record(root) == 2
    assert "literature/searches.yaml" in capsys.readouterr().err


def test_a_list_of_searches_out_of_shape_records_nothing(root: Path, capsys) -> None:
    log(root, {"schema": "manuscript-guard/searches/1", "searches": [{"id": "embase"}]})
    assert record(root) == 2
    assert "strategy" in capsys.readouterr().err


def test_each_kind_of_record_has_arguments_of_its_own(root: Path, capsys) -> None:
    line = ["record", "search", str(root), "--citekey", "a2020", "--locator", "p. 1"]
    assert cli.main(line) == 2
    said = capsys.readouterr().err
    for needed in ("--search", "--records", "--on", "--as"):
        assert f"{needed} is needed" in said
    assert "--citekey is not part of a search" in said and "--locator is not part" in said
    assert cli.main(["record", "value", str(root), "--key", "a.b", "--value", "1", "--quote", "x",
                     "--records", "0"]) == 2  # fmt: skip
    said = capsys.readouterr().err
    assert "--citekey is needed" in said and "--records is not part of a value" in said


def test_a_disk_that_fills_leaves_no_half_of_a_run(root: Path, monkeypatch) -> None:
    from manuscript_guard.literature import searches as module

    def full(*_given: object) -> None:
        raise OSError(28, "No space left on device")

    before = held(root)
    monkeypatch.setattr(module, "_write_new", full)
    with pytest.raises(OSError, match="No space left"):
        record(root)
    left = {name: data for name, data in held(root).items() if not name.endswith(".gitignore")}
    assert left == before


# --------------------------------------------------------------------- what check says


def _edit(root: Path, name: str, old: str, new: str) -> None:
    text = (root / name).read_text(encoding="utf-8")
    assert old in text
    (root / name).write_bytes(text.replace(old, new, 1).encode("utf-8"))


@pytest.mark.parametrize(("name", "old", "new"), [
    (RUN, "records: 2", "records: 3"),
    (RUN, "searched_on: '2026-11-02'", "searched_on: '2026-12-20'"),
    (RUN, "kidney injury", "liver injury"),
    (ROWS, "Lithium, again", "Contrast media, again"),
    (ROWS, "2024", "2023"),
    (ROWS, "number,doi", "doi,number"),
])  # fmt: skip
def test_a_run_or_its_rows_changed_since_is_said(root: Path, name: str, old: str, new: str) -> None:
    assert record(root) == 0
    _edit(root, name, old, new)
    (one,) = found(root)
    assert (one.code, one.severity) == ("search-record-edited", "fail")
    assert Path(name).name in one.message


def test_a_row_taken_out_or_its_file_gone_is_said(root: Path) -> None:
    assert record(root) == 0
    text = (root / ROWS).read_text(encoding="utf-8")
    write(root, ROWS, "".join(text.splitlines(keepends=True)[:-1]))
    assert codes(root) == [("search-record-edited", "fail")]
    (root / ROWS).unlink()
    assert codes(root) == [("search-record-edited", "fail")]


def test_rows_whose_run_was_taken_away_are_said(root: Path) -> None:
    assert record(root) == 0
    (root / RUN).unlink()
    (one,) = found(root)
    assert one.code == "search-record-edited" and "embase-1.csv" in one.message


def test_a_run_whose_record_says_it_is_something_else_is_said_by_its_rows(root: Path) -> None:
    assert record(root) == 0
    for text in ("", "schema: another/1\n"):
        write(root, RUN, text)
        (one,) = found(root)
        assert one.code == "search-record-edited" and "embase-1.csv" in one.message


@pytest.mark.parametrize("listed", [True, False])
@pytest.mark.parametrize("name", ["pubmed-export", "embase-1", "notes"])
def test_a_file_of_the_author_s_own_in_the_folder_is_no_run(
    root: Path, name: str, listed: bool
) -> None:
    """A paper may have kept its exports there before the tool had a use for the folder."""
    if not listed:
        (root / "literature/searches.yaml").unlink()
    write(root, f"literature/searches/{name}.csv", "PMID,Title\n31000001,A work\n")
    write(root, f"literature/searches/{name}.yaml", "asked: lithium\n")
    assert codes(root, "submission") == []
    if listed:
        assert record(root) == 0 and codes(root, "submission") == []
        assert (root / f"literature/searches/{name}.csv").read_text("utf-8").startswith("PMID")


def test_a_run_copied_under_another_number_is_said(root: Path) -> None:
    """A copy keeps its seal, and would count its records twice."""
    assert record(root) == 0
    for name in (RUN, ROWS):
        write(root, name.replace("-1", "-2"), (root / name).read_text(encoding="utf-8"))
    (one,) = found(root)
    assert one.code == "search-record-edited" and "embase-2.yaml" in one.message


def test_a_clone_reads_the_run_as_it_was(root: Path) -> None:
    """Git may write the rows with other line endings, and leaves the exports out."""
    import shutil

    assert record(root) == 0
    shutil.rmtree(root / "literature/searches/exports")
    for name in (RUN, ROWS):
        data = (root / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (root / name).write_bytes(data)
    assert codes(root, "submission") == []


def _file_by_hand(root: Path, **changed: object) -> None:
    """The run as somebody who seals it again would leave it."""
    from manuscript_guard.currency.records import sealed_digest

    run = {**read(root), **changed}
    run["run_sha256"] = sealed_digest(run, "run_sha256")
    write(root, RUN, yaml.safe_dump(run, sort_keys=False, allow_unicode=True))


@pytest.mark.parametrize(("stage", "severity"), [
    ("design", "info"), ("drafting", "warn"), ("submission", "fail")])  # fmt: skip
def test_a_count_nobody_explains_is_said(root: Path, stage: str, severity: str) -> None:
    assert record(root) == 0
    _file_by_hand(root, records=500)
    (one,) = found(root, stage)
    assert (one.code, one.severity) == ("search-count-mismatch", severity)
    assert "500" in one.message and "2" in one.message
    _file_by_hand(root, records=1)
    assert "showed 1 record for the search embase-1, its files hold 2" in found(root)[0].message
    # A reason that gives none, or a model's, explains nothing.
    for said in ({"why": "noted"}, {"why": "Embase drops duplicates", "run_by": "Claude"}):
        _file_by_hand(root, records=500, **said)
        assert codes(root, stage) == [("search-count-mismatch", severity)]
    _file_by_hand(root, records=500, why="Embase drops duplicates", run_by=ADA)
    assert codes(root, stage) == []


def test_the_counts_say_how_many_searches_ran(root: Path) -> None:
    project, _ = load_project(root)
    assert record(root) == 0
    counts = check_searches(project, "drafting").counts
    assert (counts["searches"], counts["search_runs"], counts["search_records"]) == (2, 1, 2)


def test_a_paper_that_keeps_no_searches_is_told_nothing(root: Path) -> None:
    (root / "literature/searches.yaml").unlink()
    project, _ = load_project(root)
    report = check_searches(project, "submission")
    assert not report.findings and not report.counts


@pytest.mark.parametrize("change", [
    lambda one: one.pop("strategy"), lambda one: one.pop("kind"), lambda one: one.pop("source"),
    lambda one: one.update(id="Embase"), lambda one: one.update(id="em-base"),
    lambda one: one.update(id="2026"), lambda one: one.update(kind="library"),
    lambda one: one.update(asked_by="tool"), lambda one: one.update(strategy="  "),
    lambda one: one.update(limits={}), lambda one: one.update(note="x"),
    lambda one: one.update(id="kidney_harm"),
])  # fmt: skip
def test_a_list_out_of_shape_is_said(root: Path, change) -> None:
    document = searches()
    change(document["searches"][0])
    log(root, document)
    assert {code for code, _severity in codes(root)} == {"schema-violation"}


def test_a_search_with_a_run_is_not_taken_off_the_list(root: Path) -> None:
    """What it brought would go with it, and nobody would be told."""
    assert record(root) == 0
    document = searches()
    document["searches"] = document["searches"][1:]
    log(root, document)
    (one,) = found(root)
    assert one.code == "schema-violation" and "embase-1.yaml" in one.message
    (root / "literature/searches.yaml").unlink()
    (one,) = found(root)
    assert one.code == "schema-violation"


# ------------------------------------------------------------- topics name their searches


def topics(root: Path, stage: str = "drafting") -> list:
    project, _ = load_project(root)
    return list(check_topics(project, {}, Results(), stage).findings)


def _herbal(document: dict[str, Any]) -> dict[str, Any]:
    return document["topics"][1]


def _named(document: dict[str, Any], *ids: str) -> dict[str, Any]:
    """The list with a search the tool can read for each topic that needs one."""
    for topic in document["topics"][:2]:
        topic["searches"] = list(ids)
    return document


def _is(root: Path, kind: str) -> None:
    write(root, "paper.yaml", (root / "paper.yaml").read_text(encoding="utf-8") + kind)


@pytest.mark.parametrize(("kind", "stage", "severity"), [
    (REVIEW, "design", "info"), (REVIEW, "drafting", "warn"), (REVIEW, "submission", "fail"),
    (OTHER, "design", "info"), (OTHER, "drafting", "warn"), (OTHER, "submission", "warn"),
])  # fmt: skip
def test_a_topic_no_strategy_names_is_said(
    root: Path, kind: str, stage: str, severity: str
) -> None:
    """The searches are for lithium, which is left out, and for injury by any drug: neither names
    a proton pump inhibitor. Herbal remedies ended on a query of their own, which names them
    whatever else the paper searches for (round 3 of #1226). A paper that is no review may cover
    a topic from what its authors know, and is never stopped for it."""
    _is(root, kind)
    keep(root, kept())
    (one,) = topics(root, stage)
    assert (one.code, one.severity) == ("topic-not-searched", severity)
    assert "Proton pump inhibitors" in one.message
    # Before drafting the topics no search names are one note, as the open ones are.
    assert one.subject == (None if stage == "design" else "ppi")
    # Named by a strategy, or meant to be found by one that does not name it.
    document = searches()
    document["searches"][1]["strategy"] += " OR omeprazole"
    log(root, document)
    assert topics(root, stage) == []
    log(root, searches())
    listed = kept()
    listed["topics"][0]["searches"] = ["kidney_harm"]
    keep(root, listed)
    assert topics(root, stage) == []


def test_a_paper_with_no_searches_file_is_asked_nothing_new(root: Path) -> None:
    (root / "literature/searches.yaml").unlink()
    keep(root, kept())
    assert topics(root, "submission") == []


def test_the_strategy_a_search_ran_with_is_the_one_that_counts(root: Path) -> None:
    """One edited since found nothing by its new words, until it is run again."""
    keep(root, kept())
    assert record(root) == 0
    document = searches()
    document["searches"][0]["strategy"] += " OR omeprazole"
    log(root, document)
    (one,) = topics(root)
    assert one.code == "topic-not-searched" and "embase" in one.hint
    assert record(root, on="2026-12-01") == 0
    assert topics(root) == []


def test_the_same_files_given_in_another_order_are_the_same_run(root: Path, capsys) -> None:
    """Filed twice, each of its records would count twice."""
    write(root, "downloads/more.ris", ris("Lithium, a third", tag="L30"))
    both = ("downloads/savedrecs.ris", "downloads/more.ris")
    assert record(root, records=3, files=both) == 0
    before = held(root)
    assert record(root, records=3, files=both[::-1]) == 2
    assert "recorded already, as embase-1" in capsys.readouterr().err
    assert held(root) == before


def _asked_for(root: Path, strategy: str) -> list[str]:
    """The topics no search names, of a review whose one search has this strategy and whose one
    topic is kidney injury."""
    _is(root, REVIEW)
    log(root, {**searches(), "searches": [{**searches()["searches"][0], "strategy": strategy}]})
    listed = kept()
    listed["topics"] = [{**listed["topics"][0], "name": "Kidney injury",
                         "terms": {"en": ["kidney injury"], "fr": ["kidney injury"]}}]  # fmt: skip
    keep(root, listed)
    return [one.subject for one in topics(root, "submission") if one.code == "topic-not-searched"]


@pytest.mark.parametrize("strategy", [
    "1. exp lithium/\n2. (kidney adj2 injur*).ti,ab.\n3. 1 and 2\n",
    "1. exp lithium/\n2. kidney adj2 injur*.ti,ab.\n3. 1 and 2\n",
    "('kidney' NEAR/3 injur*):ti,ab", "TI ( injur* N3 kidney* )", "kidney W/2 injury",
])  # fmt: skip
def test_a_strategy_names_a_topic_by_words_it_asks_for_near_each_other(
    root: Path, strategy: str
) -> None:
    """The first is the example of the page on searches: a review that wrote it was stopped."""
    assert _asked_for(root, strategy) == []


def test_a_topic_whose_words_a_strategy_asks_for_apart_names_the_search(root: Path) -> None:
    """The rows of the table on the page, and the way out it gives for one of them."""
    page = (Path(__file__).parents[1] / "docs/searches.md").read_text(encoding="utf-8")
    table = page.split('| Not read as "kidney injury" |')[1].split("\n\n")[0]
    rows = re.findall(r"^\| `([^`]+)` \|", table, re.MULTILINE)
    assert len(rows) == 7
    for strategy in rows:
        assert _asked_for(root, strategy) == ["ppi"], strategy
    assert query_names("acute kidney adj2 injur*", ("acute kidney injury",))
    assert _asked_for(root, '"injury kidney"[Title/Abstract:~2]') == ["ppi"]
    assert _asked_for(root, "1. kidney.ti.\n2. injur*.ti.\n3. 1 adj2 2\n") == ["ppi"]


@pytest.mark.parametrize("kind", [REVIEW, OTHER])
@pytest.mark.parametrize("given", ["a query", "a search"])
def test_nothing_found_by_words_that_miss_the_topic_fails_in_any_paper(
    root: Path, kind: str, given: str
) -> None:
    """Such a paper says that it searched, and what it asked does not name the topic: what its
    authors know excuses nothing here, with a search log or without one."""
    _is(root, kind)
    listed = _named(kept(), "kidney_harm")
    _herbal(listed).pop("searches")
    asked: Any = {"source": "PubMed", "query": "remedies AND kidney", "searched_on": "2026-11-02",
                  "records": 0}  # fmt: skip
    if given == "a search":
        assert record(root) == 0
        asked = "embase"
    _herbal(listed)["nothing_found"] = {"searches": [asked]}
    keep(root, listed)
    assert [(one.code, one.severity, one.subject) for one in topics(root, "submission")] == [
        ("topic-not-searched", "fail", "herbal")]  # fmt: skip
    if given == "a query":
        (root / "literature/searches.yaml").unlink()
        for topic in listed["topics"][:1]:
            topic.pop("searches")
        keep(root, listed)
        assert [(one.code, one.severity, one.subject) for one in topics(root, "submission")] == [
            ("topic-not-searched", "fail", "herbal")]  # fmt: skip


@pytest.mark.parametrize("ran", [False, True])
def test_nothing_found_names_a_search_by_its_id(root: Path, ran: bool) -> None:
    listed = _named(kept(), "kidney_harm")
    _herbal(listed).pop("searches")
    _herbal(listed)["nothing_found"] = {"searches": ["embase"]}
    keep(root, listed)
    document = searches()
    document["searches"][0]["strategy"] = "herbal AND kidney"
    log(root, document)
    if ran:
        assert record(root) == 0
        assert topics(root, "submission") == []
        return
    # A search nobody ran found nothing on any topic.
    (one,) = topics(root, "submission")
    assert (one.code, one.severity, one.subject) == ("topic-not-searched", "fail", "herbal")
    assert "no run" in one.message


def test_a_run_whose_rows_changed_is_said_once_and_still_ran(root: Path) -> None:
    listed = _named(kept(), "kidney_harm")
    _herbal(listed)["nothing_found"] = {"searches": ["embase"]}
    _herbal(listed)["searches"] = ["embase"]
    keep(root, listed)
    assert record(root) == 0
    _edit(root, ROWS, "2024", "2023")
    assert codes(root) == [("search-record-edited", "fail")]
    assert topics(root) == []


def test_nothing_found_by_a_search_that_does_not_name_the_topic(root: Path) -> None:
    listed = _named(kept(), "kidney_harm")
    _herbal(listed).pop("searches")
    _herbal(listed)["nothing_found"] = {"searches": ["embase"]}
    keep(root, listed)
    assert record(root) == 0
    (one,) = topics(root)
    assert (one.code, one.subject) == ("topic-not-searched", "herbal")
    # Said to be one that finds it all the same, as a search for every cause does.
    _herbal(listed)["searches"] = ["embase"]
    keep(root, listed)
    assert topics(root) == []


def test_a_query_written_out_and_an_id_stand_side_by_side(root: Path) -> None:
    listed = _named(kept(), "kidney_harm")
    _herbal(listed)["nothing_found"]["searches"].append("embase")
    keep(root, listed)
    assert topics(root, "submission") == []


@pytest.mark.parametrize("place", ["searches", "nothing_found"])
@pytest.mark.parametrize("kept_file", [True, False])
def test_an_id_the_searches_do_not_have_is_said_and_hides_nothing(
    root: Path, place: str, kept_file: bool
) -> None:
    listed = kept()
    if place == "searches":
        _herbal(listed)["searches"] = ["scopus"]
    else:
        _herbal(listed)["nothing_found"] = {"searches": ["scopus"]}
    # What the list says of its other topics is said beside it: here, of one that has not ended.
    del listed["topics"][0]["covered"]
    keep(root, listed)
    if not kept_file:
        (root / "literature/searches.yaml").unlink()
    said = topics(root)
    (one,) = [each for each in said if each.code == "schema-violation"]
    assert (one.gate, one.severity) == ("G0", "fail") and "scopus" in one.message
    assert [(each.code, each.subject) for each in said if each is not one] == [
        ("topic-open", "ppi"), *([("topic-not-searched", "ppi")] if kept_file else [])]


def test_searches_out_of_shape_are_said_once_and_the_topics_are_still_read(root: Path) -> None:
    """Which searches there are cannot be told, so no topic is held to them."""
    log(root, {"schema": "manuscript-guard/searches/1", "searches": [{"id": "embase"}]})
    listed = kept()
    listed["topics"][0]["searches"] = ["scopus"]
    keep(root, listed)
    assert topics(root) == []
    assert {code for code, _severity in codes(root)} == {"schema-violation"}


# ------------------------------------------------------------------------ known limits


def test_a_search_on_the_list_that_never_ran_is_not_said(root: Path) -> None:
    """Pinned: the list may hold what is planned, and a run filed elsewhere is not seen."""
    assert codes(root, "submission") == []


def test_a_record_sealed_again_passes(root: Path) -> None:
    """Pinned: a digest catches a careless edit, not somebody who means one."""
    assert record(root) == 0
    _file_by_hand(root, strategy="'contrast medium'/exp", searched_on="2020-01-01")
    assert codes(root, "submission") == []


def test_a_model_that_wrote_a_strategy_is_not_asked_to_be_disclosed(root: Path) -> None:
    """Pinned: G4 reads the models of the review and of the paper's settings, not the searches'."""
    from manuscript_guard.running import gate_run

    def said() -> list[tuple[str, str]]:
        return [(one.code, one.message) for one in gate_run(root, stage="submission")[0].findings]

    before = said()
    document = searches()
    document["searches"][0].update(written_by="Claude", checked_by="Claude")
    log(root, document)
    assert said() == before


def test_a_topic_a_strategy_excludes_counts_as_searched_for(root: Path) -> None:
    keep(root, kept())
    document = searches()
    document["searches"][1]["strategy"] += " NOT omeprazole"
    log(root, document)
    assert topics(root, "submission") == []


def test_a_run_taken_away_with_its_rows_is_not_said(root: Path) -> None:
    assert record(root) == 0
    for name in (RUN, ROWS):
        (root / name).unlink()
    assert codes(root, "submission") == []
