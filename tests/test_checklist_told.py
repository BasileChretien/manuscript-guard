"""`checklist --json`: the items of a reporting guideline, what the paper answers to each, and what
that comes to.

A program shows a person each item and its answer from this document alone, so it is held to the
gate: it says no more and no less than `check` says of the checklist, at the paper's stage, and
each finding is given with the item it is about.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.gates import check_reporting
from manuscript_guard.paths import SHIPPED_RECIPES
from manuscript_guard.policy import apply_stage

ANSWERS = Path("reporting") / "DEMO-OBS.yaml"
LIST = Path("profiles") / "reporting" / "DEMO-OBS.yaml"
STAGES = ("drafting", "internal-review", "submission")


def edited(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), "utf-8")


def answer(root: Path, at: int, **fields: str | None) -> None:
    """`fields` written in the answer at place `at`, counted from 0; one that is None goes."""

    def change(document: dict[str, Any]) -> None:
        entry = document["items"][at]
        entry.update(fields)
        for key in [key for key, value in fields.items() if value is None]:
            del entry[key]

    edited(root / ANSWERS, change)


def names(root: Path, *guidelines: str) -> None:
    edited(root / "paper.yaml", lambda d: d.update(reporting_guideline=list(guidelines)))


def files_of(root: Path) -> dict[str, str]:
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}  # fmt: skip


def told(capsys: pytest.CaptureFixture[str], root: Path, *more: str) -> dict[str, Any]:
    """What `checklist --json` prints, which `held_json.hold` holds to its schema; nothing is
    written."""
    before = files_of(root)
    capsys.readouterr()
    assert main(["checklist", "--json", "--path", str(root), *more]) == 0
    said = capsys.readouterr().out
    assert files_of(root) == before
    return json.loads(said)


def only(said: dict[str, Any]) -> dict[str, Any]:
    (one,) = said["checklists"]
    return one


def said_of_all(said: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every finding of the document, those of the items among them."""
    groups = [said["findings"]]
    for one in said["checklists"]:
        groups += [one["findings"], *(item["findings"] for item in one["items"])]
    return sorted((one["severity"], one["code"], one["message"]) for group in groups
                  for one in group)  # fmt: skip


def said_by_check(root: Path, stage: str) -> list[tuple[str, str, str]]:
    """What `check` says of the reporting checklists at the stage."""
    project, _ = load_project(root)
    report, _ = apply_stage(check_reporting(project, stage=stage), stage)
    return sorted((one.severity, one.code, str(one.message)) for one in report.findings)


#: What is done to the example's answer 4 (at place 3), and what the item then is.
_ELSEWHERE = "Reporting of hepatic injury was disproportionate for example-drug"
STATES: dict[str, tuple[dict[str, str | None], str]] = {
    "as it is": ({}, "answered"),
    "a reason": ({"where": "", "not_applicable": "no interval is given"}, "excluded"),
    "a reason beside a place that is none": (
        {"where": "Appendix Q", "not_applicable": "no interval is given"}, "excluded"),
    "neither": ({"where": ""}, "unanswered"),
    "neither, with its quote left": ({"where": None}, "unanswered"),
    "a tick": ({"where": "", "not_applicable": "N/A"}, "no-reason"),
    "a tick beside a place": ({"not_applicable": "none"}, "no-reason"),
    "a place and no quote": ({"quote": None}, "unquoted"),
    "a place and two words": ({"quote": "Confidence intervals"}, "unquoted"),
    "words of another section": ({"quote": _ELSEWHERE}, "misplaced"),
    "words of no section": ({"quote": "Intervals were taken from a table of ours"}, "misplaced"),
    "a place that is none": ({"where": "Appendix Q"}, "misplaced"),
}  # fmt: skip


@pytest.mark.parametrize("case", STATES)
def test_each_answer_comes_to_what_check_says_of_it(project: Path, capsys, case: str) -> None:
    fields, state = STATES[case]
    answer(project, 3, **fields)
    for stage in STAGES:
        edited(project / "paper.yaml", lambda d, stage=stage: d.update(stage=stage))
        said = told(capsys, project)
        assert said["stage"] == stage
        assert said_of_all(said) == said_by_check(project, stage)
        items = only(said)["items"]
        assert [one["state"] for one in items] == [
            state if at == 3 else "answered" for at in range(len(items))]  # fmt: skip
        quiet = case in ("as it is", "a reason")
        assert [at for at, one in enumerate(items) if one["findings"]] == ([] if quiet else [3])


def test_an_item_is_given_in_the_guideline_s_own_words(project: Path, capsys) -> None:
    published = yaml.safe_load((project / LIST).read_text(encoding="utf-8"))
    kept = yaml.safe_load((project / ANSWERS).read_text(encoding="utf-8"))
    one = only(told(capsys, project))
    assert (one["name"], one["state"], one["file"]) == ("DEMO-OBS", "complete", ANSWERS.as_posix())
    assert (one["licence"], one["source_url"]) == (published["licence"], published["source_url"])
    for item, asked, answered in zip(one["items"], published["items"], kept["items"], strict=True):
        assert {key: item[key] for key in ("id", "section", "topic", "text")} == asked
        assert (item["where"], item["quote"]) == (answered["where"], answered["quote"].strip())
        assert item["not_applicable"] is None


def test_a_scale_is_given_with_its_options(project: Path, capsys) -> None:
    def scale(document: dict[str, Any]) -> None:
        document["kind"] = "scale"
        document["items"][0].update(clarification="(e.g., its aims)", options=[
            {"score": "0", "statement": "Not stated"}, {"score": "1", "statement": "Stated"}])

    edited(project / LIST, scale)
    one = only(told(capsys, project))
    assert one["kind"] == "scale"
    assert one["items"][0]["clarification"] == "(e.g., its aims)"
    assert [option["statement"] for option in one["items"][0]["options"]] == [
        "Not stated", "Stated"]  # fmt: skip
    assert one["items"][1]["options"] == []


def an_item_less(root: Path) -> None:
    edited(root / ANSWERS, lambda d: d["items"].pop(3))


def an_item_too_many(root: Path) -> None:
    edited(root / ANSWERS, lambda d: d["items"].append({"id": "99", "where": "Methods"}))


def no_answers_yet(root: Path) -> None:
    (root / ANSWERS).unlink()


def answers_of_another_form(root: Path) -> None:
    edited(root / ANSWERS, lambda d: d["items"][3].update(where=4))


def a_list_of_another_form(root: Path) -> None:
    edited(root / LIST, lambda d: d.pop("source_url"))


def no_list(root: Path) -> None:
    (root / LIST).unlink()


@pytest.mark.parametrize(("make", "state", "items"), [
    (an_item_less, "open", 10), (an_item_too_many, "complete", 10),
    (no_answers_yet, "not-started", 10), (answers_of_another_form, "unreadable", 0),
    (a_list_of_another_form, "unreadable", 0), (no_list, "not-retrieved", 0),
])  # fmt: skip
def test_a_checklist_comes_to_what_check_says_of_it(
    project: Path, capsys, make: Callable[[Path], None], state: str, items: int
) -> None:
    make(project)
    said = told(capsys, project)
    one = only(said)
    assert (one["state"], len(one["items"])) == (state, items)
    assert (one["file"] is None) == (state == "not-retrieved")
    assert said_of_all(said) == said_by_check(project, said["stage"])
    if state == "not-started":
        assert {item["state"] for item in one["items"]} == {"unanswered"}


@pytest.mark.parametrize(("make", "complete", "read"), [
    (an_item_less, 0, {"reporting_files": 1}), (an_item_too_many, 1, {"reporting_files": 1}),
    (no_answers_yet, 0, {"reporting_files": 1}),
    (a_list_of_another_form, 0, {"reporting_files": 1}),
    (answers_of_another_form, 0, {"reporting_files": 1, "reporting_completion_files": 1}),
    (no_list, 0, {}),
])  # fmt: skip
def test_g5_counts_the_files_it_read(
    project: Path, make: Callable[[Path], None], complete: int, read: dict[str, int]
) -> None:
    """`check --json` gives them among its counts, as every gate that reads a file by its schema."""
    make(project)
    assert check_reporting(load_project(project)[0]).counts == {
        "checklists": 1, "checklists_complete": complete, **read}  # fmt: skip


@pytest.mark.parametrize("file", [ANSWERS, LIST])
def test_a_file_that_is_no_yaml_is_said_of_its_guideline_alone(
    project: Path, capsys, file: Path
) -> None:
    """`check` says it in the place of every checklist's findings; a page has the others to show."""
    for folder in ("reporting", "profiles/reporting"):
        path = project / folder / "DEMO-OBS.yaml"
        (project / folder / "OTHER.yaml").write_bytes(path.read_bytes())
    names(project, "DEMO-OBS", "OTHER")
    (project / file).write_text("items: [\n", encoding="utf-8")
    broken, other = told(capsys, project)["checklists"]
    assert (broken["name"], broken["state"], broken["items"]) == ("DEMO-OBS", "unreadable", [])
    assert "the DEMO-OBS checklist cannot be read" in broken["findings"][0]["message"]
    assert (other["name"], other["state"], len(other["items"])) == ("OTHER", "complete", 10)


def test_which_guidelines_the_paper_names_is_judged_too(project: Path, capsys) -> None:
    """The text says one was followed that paper.yaml does not name, and none is asked for."""
    names(project)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        "# Methods\n", "# Methods\n\nThis study is reported according to STROBE.\n", 1), "utf-8")
    said = told(capsys, project)
    assert said["checklists"] == []
    assert any("STROBE" in one["message"] for one in said["findings"])
    assert said_of_all(said) == said_by_check(project, said["stage"])


def test_a_list_that_can_be_fetched_is_told_from_one_that_cannot(project: Path, capsys) -> None:
    names(project, "STROBE", "NOT-A-GUIDELINE", "//elsewhere/share/STROBE", "TRIPOD-development")
    said = told(capsys, project)
    assert [(one["name"], one["state"], one["can_fetch"]) for one in said["checklists"]] == [
        ("STROBE", "not-retrieved", True), ("NOT-A-GUIDELINE", "not-retrieved", False),
        ("//elsewhere/share/STROBE", "not-retrieved", False),
        ("TRIPOD-development", "not-retrieved", True)]  # fmt: skip
    assert said["checklists"][3]["superseded_by"] == "TRIPOD+AI"
    assert said["checklists"][0]["superseded_by"] is None


#: What a guideline's recipe says of where its list comes from, and under which licence.
_FROM = ("source_url", "licence", "download_url")


def test_a_list_that_is_not_here_says_where_fetch_would_take_it_from(
    project: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page asks before it fetches, and says whom: for each recipe shipped, the address that
    `fetch` does ask, with the source and the licence that `fetch` prints."""
    from manuscript_guard.reporting import fetch

    asked: list[str] = []

    def none(url: str, *_args: object, **_more: object) -> None:
        asked.append(url)
        raise fetch.FetchError("not in a test")

    monkeypatch.setattr(fetch, "fetch_document", none)
    guidelines = sorted(path.name.split(".recipe")[0] for path in SHIPPED_RECIPES.glob("*.yaml"))
    assert len(guidelines) > 10
    names(project, *guidelines)
    for one in told(capsys, project)["checklists"]:
        assert one["state"] == "not-retrieved"
        # It was fetched on no day yet: the recipe's day is its author's.
        assert one["retrieved_on"] is None
        main(["fetch", one["name"], "--root", str(project)])
        said = capsys.readouterr().out
        assert one["download_url"] == asked.pop()
        assert one["source_url"] in said
        assert one["licence"] in said
    assert asked == []


def own_recipe(root: Path, name: str, text: str) -> None:
    path = root / "profiles" / "reporting" / "recipes" / f"{name}.recipe.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_what_no_recipe_says_of_a_list_is_not_said(project: Path, capsys) -> None:
    """One with no address, one of the project's own in the place of a shipped one, one that cannot
    be read, one that is no recipe, and none."""
    page = "  source_url: https://example.invalid/page\n  licence: as it says\n"
    own_recipe(project, "NO-ADDRESS", "meta:\n" + page)
    own_recipe(project, "STROBE", f"meta:\n{page}  download_url: https://example.invalid/own\n")
    own_recipe(project, "BROKEN", "meta: [\n")
    own_recipe(project, "A-LIST", "- meta\n")
    names(project, "NO-ADDRESS", "STROBE", "BROKEN", "A-LIST", "NOT-A-GUIDELINE")
    source = ("https://example.invalid/page", "as it says")
    nothing = (None, None, None)
    assert [tuple(one[key] for key in _FROM) for one in told(capsys, project)["checklists"]] == [
        (*source, None), (*source, "https://example.invalid/own"), nothing, nothing, nothing,
    ]  # fmt: skip


def test_a_list_that_is_here_says_its_own_source_and_no_address(project: Path, capsys) -> None:
    """Nothing is to be fetched, and its recipe can be another by now."""
    own_recipe(project, "DEMO-OBS", "meta:\n  licence: another\n  download_url: https://x.invalid\n")
    published = yaml.safe_load((project / LIST).read_text(encoding="utf-8"))
    one = only(told(capsys, project))
    assert tuple(one[key] for key in _FROM) == (
        published["source_url"], published["licence"], None)  # fmt: skip


def test_one_guideline_is_asked_for_by_name(project: Path, capsys) -> None:
    names(project)
    said = told(capsys, project, "DEMO-OBS")
    assert (only(said)["state"], said["findings"]) == ("complete", [])


def test_what_was_shown_of_an_item_has_a_fingerprint_of_its_own(project: Path, capsys) -> None:
    def prints() -> list[str]:
        return [one["fingerprint"] for one in only(told(capsys, project))["items"]]

    shown = prints()
    assert len(set(shown)) == len(shown)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\nOne sentence more.\n", "utf-8")
    assert prints() == shown, "the paper's text is not what an answer is written over"
    answer(project, 3, note="as agreed with the statistician")
    after = prints()
    assert [at for at in range(len(shown)) if after[at] != shown[at]] == [3]
    edited(project / LIST, lambda d: d["items"][5].update(text="Say it another way."))
    assert [at for at in range(len(shown)) if prints()[at] != after[at]] == [5]
