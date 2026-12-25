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

from manuscript_guard import build_told, cli, running
from manuscript_guard.checking import ItemsError
from manuscript_guard.checking.bundle import same_page, standing_page, why_replaced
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


def _the_other_author_corresponds(root: Path) -> str:
    from manuscript_guard.approvals import name_of

    path = root / "authors.yaml"
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    people = record["authors"]
    now = next(person for person in people if not person.get("corresponding"))
    for person in people:
        person["corresponding"] = person is now
    path.write_text(yaml.safe_dump(record, allow_unicode=True), encoding="utf-8")
    return name_of(now)


def _payload(page: Path) -> dict:
    (line,) = [one for one in page.read_text(encoding="utf-8").splitlines()
               if one.startswith("const BUNDLE = ")]  # fmt: skip
    return json.loads(line.removeprefix("const BUNDLE = ").rstrip(";"))


def test_a_page_follows_the_project_for_what_the_author_did_not_give(project: Path) -> None:
    """Round 1 of #885: a page that kept both went on naming the corresponding author, and the
    title, of the day it was made."""
    write_pages(project)
    name = _the_other_author_corresponds(project)
    paper = project / "paper.yaml"
    record = yaml.safe_load(paper.read_text(encoding="utf-8"))
    record.update(title="Another title", short_title="Another title")
    paper.write_text(yaml.safe_dump(record, allow_unicode=True), encoding="utf-8")
    write_pages(project)
    for page in pages(project):
        assert _payload(page)["to"] == name
        assert "<title>Another title</title>" in page.read_text(encoding="utf-8")


def test_a_title_given_and_no_address_keeps_the_one_and_follows_for_the_other(
    project: Path,
) -> None:
    assert main(["checker", "build", str(project), "--all", "--title", "Round two"]) == 0
    name = _the_other_author_corresponds(project)
    write_pages(project)
    for page in pages(project):
        assert standing_page(page).title == "Round two" and standing_page(page).to is None
        assert _payload(page)["to"] == name


def test_an_edit_above_what_is_asked_writes_no_page_again(project: Path) -> None:
    """Round 1 of #885: the line a sentence is on is shown, and is no part of what it asks."""
    write_pages(project)
    recorded, before = rows(project), {p: p.read_bytes() for p in pages(project)}
    main_text = project / "manuscript" / "main.md"
    text = main_text.read_text(encoding="utf-8")
    head, body = text.split("\n---\n", 1) if text.startswith("---\n") else ("", text)
    main_text.write_text((head + "\n---\n" if head else "") + "\n<!-- a note -->\n\n" + body,
                         encoding="utf-8")  # fmt: skip
    write_pages(project)
    assert rows(project) == recorded
    assert {p: p.read_bytes() for p in pages(project)} == before


def _pictured(root: Path, picture: bytes, *, name: str = "page.png") -> None:
    from test_checking import write_items

    write_items(root)
    folder = root / "checks" / "evidence"
    (folder / "page.png").write_bytes(picture)
    if name != "page.png":
        (folder / "page.png").rename(folder / name)
        items = root / "checks" / "items.json"
        items.write_text(items.read_text(encoding="utf-8").replace("page.png", name),
                         encoding="utf-8")  # fmt: skip


def test_a_picture_that_changed_writes_its_page_again_and_one_moved_does_not(
    project: Path,
) -> None:
    from test_checking import PIXEL

    _pictured(project, PIXEL)
    write_pages(project)
    recorded = rows(project)
    _pictured(project, PIXEL, name="other.png")
    write_pages(project)
    assert rows(project) == recorded, "the same picture, under another name"
    _pictured(project, PIXEL + b"\0")
    write_pages(project)
    assert len(rows(project)) == 2 * len(recorded)


@pytest.mark.parametrize("change", ["the line marked", "the excerpt's own lines", "its words"])
def test_an_excerpt_of_a_source_that_changed_writes_its_page_again(
    project: Path, change: str
) -> None:
    """Round 2 of #885: every line number was set aside, a source's own among them, and a page
    went on marking the wrong row."""
    from test_checking import write_items

    path = write_items(project)
    record = json.loads(path.read_text(encoding="utf-8"))
    (block,) = [one for item in record["items"] for one in item.get("evidence") or ()
                if one["kind"] == "text"]  # fmt: skip
    block["lines"] = [[211, "another row (12.1%)"], *block["lines"]]
    path.write_text(json.dumps(record), encoding="utf-8")
    write_pages(project)
    recorded = rows(project)
    if change == "the line marked":
        block["line"] = 211
    elif change == "its words":
        block["lines"][0][1] = "another row (12.2%)"
    else:
        block["lines"] = [[n + 100, words] for n, words in block["lines"]]
    path.write_text(json.dumps(record), encoding="utf-8")
    write_pages(project)
    assert len(rows(project)) == 2 * len(recorded)


def test_a_page_of_an_earlier_release_follows_the_project(project: Path) -> None:
    """It does not say which of its title and its address the author gave."""
    assert main(["checker", "build", str(project), "--all", "--title", "Round two"]) == 0
    for page in pages(project):
        page.write_bytes(page.read_bytes().replace(b'"chosen": ["title"], ', b""))
        assert standing_page(page).title is None
    write_pages(project)
    assert all("<title>Round two</title>" not in page.read_text(encoding="utf-8")
               for page in pages(project))  # fmt: skip


def test_a_page_held_open_keeps_back_that_one_alone(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    import os

    write_pages(project)
    first, *others = pages(project)
    before = {page: page.read_bytes() for page in pages(project)}
    a_number_more(project)
    real = os.replace

    def held(source, target):
        if Path(target) == first:
            raise PermissionError("held open")
        return real(source, target)

    monkeypatch.setattr(os, "replace", held)
    write_pages(project)
    assert first.read_bytes() == before[first]
    assert all(page.read_bytes() != before[page] for page in others)
    assert "could not be written" in capsys.readouterr().err
    write_pages(project)
    said = capsys.readouterr().out
    assert "the other co-authors' checker pages are as they were" in said
    assert "Send each person" not in said


def test_a_picture_is_read_once_for_the_items_that_show_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_checking import write_items

    from manuscript_guard.checking import bundle

    path = write_items(project)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["items"].append({**record["items"][0], "id": "lit-2"})
    path.write_text(json.dumps(record), encoding="utf-8")
    read: list[Path] = []
    real = bundle._data_uri
    monkeypatch.setattr(bundle, "_data_uri", lambda one: (read.append(one), real(one))[1])
    assert main(["checker", "build", str(project), "--for", authors(project)[0]]) == 0
    assert len(read) == 1


@pytest.mark.parametrize("record", ["decisions.csv", "bundles.csv"])
def test_a_record_that_does_not_read_stops_neither_the_stage_nor_a_build(
    project: Path, capsys, record: str
) -> None:
    """Round 1 of #885: one a spreadsheet saved in the computer's own encoding."""
    write_pages(project)
    (project / "checks" / record).write_bytes(b"when,by,id\n2026-11-26,Andr\xe9,a\n")
    (project / "checks" / "a.csv").write_bytes(b"of the author's own, Andr\xe9\n")
    capsys.readouterr()
    assert _moved(project, "internal-review") == 0
    said = capsys.readouterr().err
    assert "no co-author's checker page is written" in said and record in said


def test_authors_of_another_shape_stop_nothing(
    project: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    (project / "authors.yaml").write_text(
        "schema: manuscript-guard/authors/1\nauthors: [Jane Doe]\n", encoding="utf-8")
    assert _moved(project, "internal-review") == 0
    assert "checker page" in capsys.readouterr().err
    monkeypatch.setenv("MANUSCRIPT_GUARD_DEBUG", "1")
    with pytest.raises(AttributeError):
        write_pages(project)


def test_a_page_registered_to_another_keeps_back_that_one_alone(project: Path, capsys) -> None:
    write_pages(project)
    first, *others = pages(project)
    register = project / "checks" / "bundles.csv"
    at = rows(project)
    for row in at:
        if row["file"].endswith(first.name):
            row["person"] = "Somebody Else"
    with register.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(at[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(at)
    before = {page: page.read_bytes() for page in pages(project)}
    a_number_more(project)
    write_pages(project)
    assert first.read_bytes() == before[first]
    assert all(page.read_bytes() != before[page] for page in others)
    said = capsys.readouterr().err
    assert "is the page built for Somebody Else" in said and "checker build --for" in said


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
    broken = pages(project)[0]
    broken.write_text(broken.read_text(encoding="utf-8").replace('"to": "A ', '"to": "\\q '),
                      encoding="utf-8")  # fmt: skip
    assert standing_page(broken) is None, "an escape JSON has none of"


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
    _edited(first, other, lambda data: data["images"].update(a="b"))
    assert not same_page(first, other)


def _edited(page: Path, other: Path, edit) -> None:
    """`other`, the page with its data edited, and nothing else of it."""
    text = page.read_text(encoding="utf-8")
    (line,) = [one for one in text.splitlines() if one.startswith("const BUNDLE = ")]
    data = _payload(page)
    edit(data)
    written = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    other.write_text(text.replace(line, f"const BUNDLE = {written};"), encoding="utf-8")


def test_a_page_built_before_a_sentence_recorded_its_path_asks_the_same(project: Path) -> None:
    """Round 1 of #1041: a sentence's `file` went into each page's data and was compared, so
    every page built before it was written again with a new token, as asked of other words.
    The path is left out as the line is; a sentence's own words are not."""
    write_pages(project)
    page, other = pages(project)[0], project / "checks" / "other.html"

    def sentences(data: dict) -> list[dict]:
        return [sentence for item in data["items"] for sentence in item.get("sentences") or ()]

    def before(data: dict) -> None:
        for sentence in sentences(data):
            sentence.pop("file", None)

    def reworded(data: dict) -> None:
        before(data)
        sentences(data)[0]["text"] += " More."

    assert any("file" in sentence for sentence in sentences(_payload(page)))
    _edited(page, other, before)
    assert not any("file" in sentence for sentence in sentences(_payload(other)))
    assert same_page(page, other) and same_page(other, page)
    assert why_replaced(other, page) == []
    _edited(page, other, reworded)
    assert not same_page(page, other)


def test_a_step_s_code_moved_down_its_script_is_no_change_and_code_that_changed_is(
    project: Path,
) -> None:
    write_pages(project)
    page, other = pages(project)[0], project / "checks" / "other.html"

    def code(data: dict) -> list:
        return [block for item in data["items"] if item["group"] == "methods"
                for block in item.get("evidence") or () if block.get("lines")]  # fmt: skip

    def moved(data: dict) -> None:
        for block in code(data):
            block["lines"] = [[n + 3, *rest] for n, *rest in block["lines"]]

    def changed(data: dict) -> None:
        code(data)[0]["lines"][0][1] += "  # another"

    assert code(_payload(page)), "the example points its Methods at steps of its code"
    _edited(page, other, lambda _data: None)
    assert same_page(page, other)
    _edited(page, other, moved)
    assert same_page(page, other)
    _edited(page, other, changed)
    assert not same_page(page, other)


@pytest.mark.parametrize("items", [["x"], [{"sentences": ["x"]}], "x", [{
    "group": "methods", "evidence": [{"kind": "code", "lines": [1]}]}]], ids=str)  # fmt: skip
def test_a_page_edited_by_hand_into_another_shape_is_written_again(
    project: Path, items: object
) -> None:
    """Round 3 of #885."""
    write_pages(project)
    page = pages(project)[0]
    _edited(page, page, lambda data: data.update(items=items))
    broken = page.read_bytes()
    write_pages(project)
    assert page.read_bytes() != broken and _payload(page)["items"] != items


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


@pytest.mark.parametrize(("ci", "written"), [
    ("true", False), ("1", False), ("woodpecker", False), ("false", True), ("", True)])
def test_none_is_written_in_ci(
    project: Path, monkeypatch: pytest.MonkeyPatch, ci: str, written: bool
) -> None:
    """The register of a page built there is not kept, so its answers would name no page."""
    monkeypatch.setenv("CI", ci)
    write_pages(project)
    assert bool(pages(project)) is bool(rows(project)) is written


@pytest.mark.parametrize(("stage", "done", "ok", "written"), [
    ("internal-review", 0, True, True), ("drafting", 0, True, False),
    ("internal-review", 1, True, False), ("internal-review", 0, False, False),
])
def test_a_build_of_the_latex_writes_them_where_it_is_made_from_a_checked_draft(
    project: Path, monkeypatch: pytest.MonkeyPatch, stage: str, done: int, ok: bool, written: bool
) -> None:
    from manuscript_guard.findings import FAIL, Finding, Report

    failing = Report((Finding(gate="G2", code="unresolved-binding", severity=FAIL,
                              message="x"),))  # fmt: skip
    real = running.run_all

    def run(*args, **kwargs):
        _report, loaded, chosen, deferred = real(*args, **kwargs)
        return Report() if ok else failing, loaded, chosen, deferred

    shutil.rmtree(project / "checks", ignore_errors=True)
    monkeypatch.setattr(running, "run_all", run)
    # One that ends badly says why, as the real one does.
    monkeypatch.setattr(cli, "_build_markdown_latex", lambda *_args: done and build_told.refused(
        done, build_told.LATEX, "the LaTeX is not built"))  # fmt: skip
    assert main(["build", str(project), "--latex", "--stage", stage]) == done
    assert bool(pages(project)) is written


@needs_pandoc
def test_an_annotated_copy_writes_none(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from manuscript_guard.findings import Report

    real = running.run_all
    monkeypatch.setattr(running, "run_all",
                        lambda *a, **k: (Report(), *real(*a, **k)[1:]))  # fmt: skip
    (project / "checks").mkdir(exist_ok=True)
    assert main(["build", str(project), "--offline", "--annotated"]) == 0
    assert pages(project) == []


@needs_pandoc
def test_a_document_that_is_not_to_be_sent_goes_without_its_pages(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.build import hidden_text
    from manuscript_guard.findings import Report

    real = running.run_all
    monkeypatch.setattr(running, "run_all",
                        lambda *a, **k: (Report(), *real(*a, **k)[1:]))  # fmt: skip
    monkeypatch.setattr(hidden_text, "hides", lambda _report: True)
    (project / "checks").mkdir(exist_ok=True)
    assert main(["build", str(project), "--offline"]) == 1
    assert pages(project) == []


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
    real = running.run_all

    def passing(*args, **kwargs):
        _report, loaded, stage, deferred = real(*args, **kwargs)
        return Report(), loaded, stage, deferred

    monkeypatch.setattr(running, "run_all", passing)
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
    assert main(["checker", "build", str(project), "--all", "--to", "Ada"]) == 0
    page = pages(project)[0]
    found = standing_page(page)
    assert (found.bundle, found.to) == (_payload(page)["bundle"], "Ada")
    assert _payload(page)["chosen"] == ["to"]
