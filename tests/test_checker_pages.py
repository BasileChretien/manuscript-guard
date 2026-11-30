"""The co-authors' checker pages written with the paper, not by a separate command (#804).

The pages existed only where somebody ran `checker build`, and nothing said so: a draft could go
round the co-authors without them, or with pages older than it (the bisphosphonates paper,
2026-11-26). `build` writes them from internal review on, or once the project has a `checks/`
folder, and `set stage internal-review` writes them at once; each only where it would ask
something else than the page that is there, since a page built again has another token and
another row in a register that is committed and never rewritten.
"""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard import cli
from manuscript_guard.checking import ItemsError
from manuscript_guard.checking.bundle import same_page, standing_page
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not here")


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


def pages(root: Path) -> list[Path]:
    return sorted((root / "checks").glob("check-*.html"))


def rows(root: Path) -> list[dict]:
    path = root / "checks" / "bundles.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def authors(root: Path) -> list[str]:
    from manuscript_guard.approvals import authors_of, name_of

    return [name_of(author) for author in authors_of(load_project(root)[0])]


def write_pages(root: Path) -> None:
    cli._round_pages(load_project(root)[0])


def a_number_more(root: Path) -> None:
    """Something else to ask: a cited sentence the pages did not hold."""
    main_text = root / "manuscript" / "main.md"
    text = main_text.read_text(encoding="utf-8")
    cited = next(word for word in text.split() if word.startswith("[@")).rstrip(".,;")
    main_text.write_text(text + f"\nA further claim rests on earlier work {cited}.\n",
                         encoding="utf-8")  # fmt: skip


# ------------------------------------------------------------------------------ which pages


def test_the_round_s_pages_are_one_for_each_author(project: Path, capsys) -> None:
    assert pages(project) == []
    write_pages(project)
    assert len(pages(project)) == len(authors(project)) > 1
    assert sorted(row["person"] for row in rows(project)) == sorted(authors(project))
    said = capsys.readouterr().out
    assert all(f"wrote {page}" in said for page in pages(project))


def test_a_page_that_asks_what_it_asked_is_not_written_again(project: Path, capsys) -> None:
    """A new token and a new row for every build would fill the register with pages never sent."""
    write_pages(project)
    before = {page: page.read_bytes() for page in pages(project)}
    recorded = rows(project)
    capsys.readouterr()
    write_pages(project)
    assert {page: page.read_bytes() for page in pages(project)} == before
    assert rows(project) == recorded
    assert f"are as they were ({len(before)} in " in capsys.readouterr().out
    assert not list((project / "checks").glob("*.part"))


def test_a_page_is_written_again_where_it_would_ask_something_else(project: Path) -> None:
    write_pages(project)
    before = {page: page.read_bytes() for page in pages(project)}
    recorded = rows(project)
    a_number_more(project)
    write_pages(project)
    assert set(pages(project)) == set(before)
    assert all(page.read_bytes() != before[page] for page in before)
    assert rows(project)[: len(recorded)] == recorded
    assert len(rows(project)) == 2 * len(recorded)


def test_a_page_that_was_deleted_is_written_again(project: Path, capsys) -> None:
    write_pages(project)
    gone, *others = pages(project)
    kept = {page: page.read_bytes() for page in others}
    gone.unlink()
    capsys.readouterr()
    write_pages(project)
    assert gone.is_file()
    assert {page: page.read_bytes() for page in others} == kept
    assert f"{len(others)} other page" in capsys.readouterr().out


def test_a_page_the_register_does_not_hold_is_written_again(project: Path) -> None:
    """Answers to a page with no row would be recorded as claimed."""
    write_pages(project)
    (project / "checks" / "bundles.csv").unlink()
    before = {page: page.read_bytes() for page in pages(project)}
    write_pages(project)
    assert all(page.read_bytes() != before[page] for page in before)
    assert len(rows(project)) == len(before)


def test_the_answers_already_filed_are_kept(project: Path) -> None:
    write_pages(project)
    decisions = project / "checks" / "decisions.csv"
    decisions.write_text("when,by\n2026-11-26,Someone\n", encoding="utf-8")
    a_number_more(project)
    write_pages(project)
    assert decisions.read_text(encoding="utf-8") == "when,by\n2026-11-26,Someone\n"


def test_the_title_and_the_address_the_author_gave_a_page_are_kept(project: Path) -> None:
    """`checker build --title … --to …` made it; the page written with the paper is the same."""
    assert main(["checker", "build", str(project), "--all", "--title", "Round <two>",
                 "--to", 'A "B" <a@example.org>']) == 0  # fmt: skip
    recorded = rows(project)
    write_pages(project)
    assert rows(project) == recorded, "the same page, so not written again"
    a_number_more(project)
    write_pages(project)
    assert len(rows(project)) == 2 * len(recorded)
    for page in pages(project):
        found = standing_page(page)
        assert (found.title, found.to) == ("Round <two>", 'A "B" <a@example.org>')


def test_a_page_of_evidence_that_changed_is_written_again(project: Path) -> None:
    """What the page shows beside an item is no part of the item's digest: a picture of the
    cited page, or the note that no copy is stored."""
    write_pages(project)
    first = pages(project)[0]
    other = first.with_name("other.html")
    text = first.read_text(encoding="utf-8")
    other.write_text(text, encoding="utf-8")
    assert same_page(first, other)
    other.write_text(text.replace('"bundle": "', '"bundle": "x'), encoding="utf-8")
    assert same_page(first, other), "its own identifier is not what it asks"
    assert '"images": {' in text
    other.write_text(text.replace('"images": {', '"images": {"a": "b", ', 1), encoding="utf-8")
    assert not same_page(first, other)


@pytest.mark.parametrize("written", [None, b"", b"not a page", b"\xff\xfe\x00"])
def test_a_file_that_is_no_page_is_as_none(tmp_path: Path, written) -> None:
    path = tmp_path / "check-a.html"
    if written is not None:
        path.write_bytes(written)
    assert standing_page(path) is None


# ---------------------------------------------------------------------------- when, and not


@pytest.mark.parametrize(("stage", "checks", "begun"), [
    ("design", False, False), ("analysis", False, False), ("drafting", False, False),
    ("internal-review", False, True), ("submission", False, True),
    ("design", True, True), ("drafting", True, True),
])
def test_the_round_begins_at_internal_review_or_with_a_checks_folder(
    project: Path, stage: str, checks: bool, begun: bool
) -> None:
    shutil.rmtree(project / "checks", ignore_errors=True)
    if checks:
        (project / "checks").mkdir()
    assert cli._round_begun(load_project(project)[0], stage) is begun


def test_none_is_written_in_ci(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The register of a page built there is not kept, so its answers would name no page."""
    monkeypatch.setenv("CI", "true")
    write_pages(project)
    assert pages(project) == [] and rows(project) == []


def test_none_is_written_for_a_latex_manuscript(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "manuscript_format", lambda _folder: cli.LATEX)
    write_pages(project)
    assert pages(project) == []


def test_nothing_to_check_is_said_and_stops_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    def nothing(*_args, **_kwargs):
        raise ItemsError("there is nothing to check yet")

    monkeypatch.setattr(cli, "_checking_items", nothing)
    write_pages(project)
    assert "no co-author's checker page is written: there is nothing" in capsys.readouterr().err
    assert pages(project) == []


def test_no_authors_is_said_and_stops_nothing(project: Path, capsys) -> None:
    path = project / "authors.yaml"
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["authors"] = []
    path.write_text(yaml.safe_dump(record), encoding="utf-8")
    write_pages(project)
    assert "lists none" in capsys.readouterr().err
    assert pages(project) == []


def _moved(root: Path, stage: str) -> int:
    return main(["set", "stage", stage, "--path", str(root)])


def test_moving_to_internal_review_writes_the_pages(project: Path, capsys) -> None:
    assert _moved(project, "internal-review") == 0
    assert len(pages(project)) == len(authors(project))
    assert "stage is now internal-review" in capsys.readouterr().out


def test_moving_to_submission_writes_the_pages_the_paper_has_none_of(project: Path) -> None:
    assert _moved(project, "submission") == 0
    assert len(pages(project)) == len(authors(project))


@pytest.mark.parametrize("stage", ["design", "analysis"])
def test_moving_to_an_earlier_stage_writes_none(project: Path, stage: str) -> None:
    assert _moved(project, stage) == 0
    assert pages(project) == []


def test_a_stage_that_does_not_move_writes_none(project: Path) -> None:
    assert _moved(project, "internal-review") == 0
    shutil.rmtree(project / "checks")
    assert _moved(project, "internal-review") == 0
    assert pages(project) == []


def test_another_setting_writes_none(project: Path) -> None:
    assert main(["set", "english_variant", "en-US", "--path", str(project)]) == 0
    assert pages(project) == []


def test_a_page_held_open_leaves_the_stage_moved(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    from manuscript_guard.checking import register

    def held(*_args, **_kwargs):
        raise PermissionError("held open")

    monkeypatch.setattr(register, "append_row", held)
    assert _moved(project, "internal-review") == 0
    assert "could not be written" in capsys.readouterr().err
    assert yaml.safe_load((project / "paper.yaml").read_text(encoding="utf-8"))["stage"] == \
        "internal-review"  # fmt: skip


# ----------------------------------------------------------------------------------- build


@needs_pandoc
def test_a_build_at_internal_review_writes_the_pages_and_one_at_drafting_none(
    project: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build at drafting makes no page nobody asked for."""
    from manuscript_guard.findings import Report

    shutil.rmtree(project / "checks", ignore_errors=True)
    real = cli._run_gates

    def passing(*args, **kwargs):
        _report, loaded, stage, deferred = real(*args, **kwargs)
        return Report(), loaded, stage, deferred

    monkeypatch.setattr(cli, "_run_gates", passing)
    assert main(["build", str(project), "--offline"]) == 0
    assert pages(project) == []
    assert main(["build", str(project), "--offline", "--stage", "internal-review"]) == 0
    assert len(pages(project)) == len(authors(project))
    said = capsys.readouterr().out
    assert said.index("built ") < said.index("wrote ")


@needs_pandoc
def test_an_unchecked_build_writes_none(project: Path, capsys) -> None:
    """Its items may ask about a number the next check fails on."""
    (project / "checks").mkdir(exist_ok=True)
    main_text = project / "manuscript" / "main.md"
    main_text.write_text(main_text.read_text(encoding="utf-8") + "\nAnd 4242 more.\n",
                         encoding="utf-8")  # fmt: skip
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    assert "UNCHECKED" in capsys.readouterr().out
    assert pages(project) == []


def test_the_page_s_data_still_reads_as_json(project: Path) -> None:
    """What `standing_page` and `same_page` take from a page is in its one line of data."""
    write_pages(project)
    text = pages(project)[0].read_text(encoding="utf-8")
    (line,) = [one for one in text.splitlines() if one.startswith("const BUNDLE = ")]
    data = json.loads(line.removeprefix("const BUNDLE = ").rstrip(";"))
    found = standing_page(pages(project)[0])
    assert (found.bundle, found.to) == (data["bundle"], data["to"])
