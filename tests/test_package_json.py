"""`package --json`: what a package holds, what it leaves out and why, for a program that shows it.

It says what `package` prints and decides nothing: `tests/held_json.py` holds every package the
suite plans or writes, asked for `--json` or not, to the schema and to its own sentences. Here is
what a program does with it: it offers the person the inputs that are theirs to share, writes
their answer with `set`, and shows the file to deposit.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from held_json import validator
from test_package import declare_input, edit_fragment, paper, ready, set_paper, with_package

from manuscript_guard.cli import main

TERMS = "data/event_terms.txt"
REPORTS = "data/reports.csv"


def _said(capsys, project: Path, *options: str) -> tuple[int, dict]:
    capsys.readouterr()
    status = main(["package", str(project), "--json", *options])
    return status, json.loads(capsys.readouterr().out)


def _input(said: dict, path: str) -> dict:
    (found,) = [one for one in said["inputs"] if one["path"] == path]
    return found


def _codes(said: dict) -> set[str]:
    return {one["code"] for one in said["findings"] if one["severity"] == "fail"}


def test_a_page_asks_what_may_be_shared_writes_the_answer_and_gives_the_file(
    project: Path, capsys
) -> None:
    """The whole of what the app's page does, from a paper.yaml that says nothing of it."""
    ready(project)
    document = paper(project)
    document.pop("package")
    set_paper(project, document)

    status, said = _said(capsys, project, "--dry-run")
    assert status == 1 and not said["ok"] and said["error"] is None and not said["written"]
    assert (said["licence"], said["request"], said["doi"]) == ([], None, None)
    assert _codes(said) == {"package-licence-undeclared", "package-request-missing"}
    # Theirs to share or not, and the one alone: the others are made up, or the plan's.
    assert [one["path"] for one in said["inputs"] if one["shareable"]] == [TERMS]
    asked = _input(said, TERMS)
    assert (asked["code"], asked["included"], asked["shared"]) == ("not-shared", False, False)
    assert {"path": TERMS, "why": asked["why"]} in said["withheld"]
    assert not Path(said["folder"]).exists()

    where = ("--path", str(project))
    assert main(["set", "package.licence", "mit", "cc-by-4.0", *where]) == 0
    assert main(["set", "package.request", "Write to the registry.", *where]) == 0
    status, said = _said(capsys, project, "--dry-run")
    assert status == 0 and said["ok"], said["findings"]
    assert said["licence"] == ["MIT", "CC-BY-4.0"] and said["request"] == "Write to the registry."

    assert main(["set", "package.share", TERMS, *where]) == 0
    assert main(["set", "package.doi", "https://doi.org/10.5281/zenodo.1234567", *where]) == 0
    status, said = _said(capsys, project)
    assert status == 0 and said["ok"] and said["written"] and said["checked"]
    asked = _input(said, TERMS)
    assert (asked["code"], asked["included"], asked["shared"]) == ("shared", True, True)
    assert said["doi"] == "10.5281/zenodo.1234567"
    folder, archive = Path(said["folder"]), Path(said["archive"])
    assert archive.is_file() and archive.name == f"{said['name']}.zip"
    held = {path.relative_to(folder).as_posix(): path.stat().st_size
            for path in folder.rglob("*") if path.is_file()}  # fmt: skip
    assert {one["path"]: one["bytes"] for one in said["files"]} == {
        path: size for path, size in held.items() if path not in ("MANIFEST.yaml", "SHA256SUMS")}


def test_without_json_what_is_printed_is_what_it_was(project: Path, capsys) -> None:
    ready(project)
    assert main(["package", str(project), "--dry-run"]) == 0
    printed = capsys.readouterr().out
    assert main(["package", str(project), "--dry-run", "--json"]) == 0
    both = capsys.readouterr()
    assert both.err == printed and both.out.startswith("{") and both.out.isascii()


def test_an_input_is_the_person_s_to_share_only_where_a_list_lets_it_go(
    project: Path, capsys
) -> None:
    ready(project)
    # Not made up any more: withheld until it is listed. The other is restricted, and stays.
    declare_input(project, "data/control_simulated.csv", synthetic=False)
    declare_input(project, REPORTS, restricted=True, synthetic=False)
    with_package(project, request="Apply to the registry.", share=[TERMS])
    (project / TERMS).unlink()
    _status, said = _said(capsys, project, "--dry-run")
    found = {one["path"]: (one["code"], one["shareable"], one["shared"], one["included"])
             for one in said["inputs"]}  # fmt: skip
    assert found == {
        "data/control_simulated.csv": ("not-shared", True, False, False),
        REPORTS: ("restricted", False, False, False),
        TERMS: ("missing", True, True, False),
        "design/data_dictionary.yaml": ("design", False, False, True),
    }


@pytest.mark.parametrize("share", [[], [TERMS]], ids=["not listed", "listed"])
def test_another_name_of_a_restricted_file_is_not_the_person_s_to_share(
    project: Path, share: list[str], capsys
) -> None:
    ready(project)
    os.link(project / TERMS, project / "data" / "terms_kept.txt")

    def declare(document: dict) -> None:
        document["provenance"]["inputs"].append(
            {"path": "data/terms_kept.txt", "sha256": "0" * 64, "bytes": 50, "restricted": True})

    edit_fragment(project, declare)
    with_package(project, request="Apply to the custodian.", share=share)
    _status, said = _said(capsys, project, "--dry-run", "--skip-checks")
    asked = _input(said, TERMS)
    assert (asked["code"], asked["included"], asked["shareable"]) == ("same-file", False, False)
    assert asked["shared"] is bool(share)


def test_two_names_of_one_file_are_each_the_person_s_to_share(project: Path, capsys) -> None:
    """Neither restricted: one alone listed stays with the other, and both listed go."""
    ready(project)
    os.link(project / TERMS, project / "data" / "terms_again.txt")

    def declare(document: dict) -> None:
        (held,) = [one for one in document["provenance"]["inputs"] if one["path"] == TERMS]
        document["provenance"]["inputs"].append({**held, "path": "data/terms_again.txt"})

    edit_fragment(project, declare)
    both = [TERMS, "data/terms_again.txt"]
    with_package(project, request="Apply to the registry.", share=[TERMS])
    _status, said = _said(capsys, project, "--dry-run", "--skip-checks")
    assert [_input(said, path)["code"] for path in both] == ["same-file", "not-shared"]
    assert all(_input(said, path)["shareable"] for path in both)
    with_package(project, share=both)
    _status, said = _said(capsys, project, "--dry-run", "--skip-checks")
    assert all(_input(said, path)["included"] for path in both)


def test_every_reason_an_input_goes_or_stays_is_one_the_schema_lists(
    project: Path, capsys
) -> None:
    """A code the plan gives and the schema lacks would be told to no front end."""
    import inspect
    import re

    from manuscript_guard.deposit import plan

    listed = set(validator("packaging").schema["$defs"]["input"]["properties"]["code"]["enum"])
    source = inspect.getsource(plan._inputs) + inspect.getsource(plan._held_to_the_withheld)
    given = {word for word in re.findall(r'"([a-z-]+)"', source) if word in listed}
    assert given == listed
    from manuscript_guard import package_told

    codes = validator("packaging").schema["$defs"]["error"]["properties"]["code"]["enum"]
    assert set(codes) == set(package_told.ERRORS)


@pytest.mark.parametrize("dry", [(), ("--dry-run",)], ids=["written", "listed"])
def test_results_the_analysis_no_longer_writes_stop_it_and_the_way_round_is_said(
    project: Path, capsys, dry: tuple[str, ...]
) -> None:
    ready(project)
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    status, said = _said(capsys, project, *dry)
    assert status == 1 and not said["ok"] and said["checked"] is False and not said["written"]
    assert "script-newer" in _codes(said)
    assert said["files"], "what it would hold is known all the same"
    if dry:
        assert said["error"] is None
        return
    assert said["error"]["code"] == "checks-failing"
    (way,) = said["error"]["instead"]
    assert way["values"] == {"skip_checks": True}
    status, said = _said(capsys, project, "--skip-checks")
    assert status == 0 and said["written"] and said["checked"] is False


def test_a_way_round_that_would_be_refused_is_not_offered(project: Path, capsys) -> None:
    """Results out of date, and no licence file either: `--skip-checks` gets no package."""
    ready(project)
    (project / "LICENSE").unlink()
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    status, said = _said(capsys, project)
    assert status == 1 and said["error"]["code"] == "checks-failing"
    assert said["error"]["instead"] == [] and "package-licence-missing" in _codes(said)
    assert main(["package", str(project)]) == 1
    assert "--skip-checks" not in capsys.readouterr().out
    assert main(["package", str(project), "--skip-checks"]) == 1


def test_a_package_refused_for_its_own_reasons_says_so(project: Path, capsys) -> None:
    ready(project)
    (project / "LICENSE").unlink()
    status, said = _said(capsys, project)
    assert status == 1 and said["error"]["code"] == "refused" and not said["written"]
    assert "package-licence-missing" in _codes(said)
    assert not Path(said["archive"]).exists()


def test_no_results_no_pandoc_and_no_project_are_each_said(
    project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard.deposit import prose

    ready(project)
    monkeypatch.setattr(prose, "pandoc_version", lambda: None)
    status, said = _said(capsys, project, "--dry-run", "--companion")
    assert (status, said["error"]["code"]) == (2, "pandoc-missing")
    assert said["name"] is None and said["files"] == [] and said["licence"] == ["MIT"]
    for path in (project / "results").iterdir():
        path.unlink()
    status, said = _said(capsys, project, "--dry-run")
    assert (status, said["error"]["code"]) == (2, "no-results")
    (tmp_path / "nothing").mkdir()
    status, said = _said(capsys, tmp_path / "nothing", "--dry-run")
    assert (status, said["error"]["code"]) == (2, "project")
    assert said["stage"] is None and said["checked"] is None


@pytest.mark.parametrize(
    ("broken", "kind"),
    [("results/broken.json", "a results file"), ("literature/ledger.yaml", "the literature")],
)
def test_a_file_that_cannot_be_read_is_named(
    project: Path, broken: str, kind: str, capsys
) -> None:
    ready(project)
    (project / broken).write_text("<<<<<<< HEAD\nentries: [\n", encoding="utf-8")
    status, said = _said(capsys, project, "--dry-run")
    assert (status, said["error"]["code"]) == (2, "project")
    assert Path(broken).name in said["error"]["says"]
    described = validator("packaging").schema["$defs"]["error"]["properties"]["code"]
    assert kind in described["description"]


@pytest.mark.parametrize("mark", [">", ">-", "|", "|-", ">+"])
def test_a_request_told_is_one_that_set_takes_back(project: Path, mark: str, capsys) -> None:
    """The page fills its box with it, and sends back what the person left there."""
    ready(project)
    file = project / "paper.yaml"
    set_paper(project, {**paper(project), "package": {"licence": "MIT"}})
    licence = "package:\n  licence: MIT\n"
    before, after = file.read_text(encoding="utf-8").split(licence)
    request = f"  request: {mark}\n    Apply to the registry.\n"
    file.write_text(before + licence + request + after, encoding="utf-8")
    _status, said = _said(capsys, project, "--dry-run")
    assert said["request"] == "Apply to the registry."
    assert main(["set", "package.request", said["request"], "--path", str(project)]) == 0
    _status, said = _said(capsys, project, "--dry-run")
    assert said["request"] == "Apply to the registry."


def test_a_run_that_fails_as_it_writes_leaves_no_earlier_package(
    project: Path, monkeypatch, capsys
) -> None:
    """As docs/serve.md and the schema say of `written`: a run removes it before it writes."""
    from manuscript_guard.deposit import write

    _status, said = _said(capsys, ready(project))
    assert said["written"] and Path(said["archive"]).is_file()

    def full(*_args: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(write, "_zip", full)
    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    status, said = _said(capsys, project)
    assert (status, said["error"]["code"], said["written"]) == (2, "not-written", False)
    assert not Path(said["archive"]).exists() and not Path(said["folder"]).exists()


def test_what_a_failed_run_leaves_is_not_told_as_written(
    project: Path, monkeypatch, capsys
) -> None:
    """A file held open stops the clean-up too, and a part of this run's own package stays."""
    from manuscript_guard.deposit import write

    ready(project)
    remove = write.shutil.rmtree

    def held_open(path: object, ignore_errors: bool = False, **how: object) -> None:
        if not ignore_errors:
            remove(path, **how)

    def full(*_args: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(write, "_zip", full)
    monkeypatch.setattr(write.shutil, "rmtree", held_open)
    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    status, said = _said(capsys, project)
    assert (status, said["written"]) == (2, False) and Path(said["folder"]).is_dir()
    told = validator("packaging").schema["properties"]["written"]["description"]
    assert "a part of this run's own" in told


def test_an_error_of_the_engine_s_own_is_still_answered(
    project: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import deposit

    def broken(*_args, **_kwargs):
        raise ZeroDivisionError("a fault")

    monkeypatch.setattr(deposit, "plan_package", broken)
    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    status, said = _said(capsys, ready(project), "--dry-run")
    assert status == 2 and said["error"]["code"] == "unexpected"
    assert said["error"]["says"] == "ZeroDivisionError: a fault"


@pytest.mark.parametrize("blank", [" ", "\u200b", "..."])
def test_a_request_that_says_nothing_is_none(project: Path, blank: str, capsys) -> None:
    ready(project)
    with_package(project, share=[], request=blank)
    status, said = _said(capsys, project, "--dry-run")
    assert said["request"] is None and "package-request-missing" in _codes(said)
    assert status == 1 and not said["ok"]


def test_a_setting_of_another_type_is_told_as_nothing_and_found(project: Path, capsys) -> None:
    ready(project)
    with_package(project, licence={"name": "MIT"}, request=["no"], doi=12)
    _status, said = _said(capsys, project, "--dry-run")
    assert (said["licence"], said["request"], said["doi"]) == ([], None, None)
    assert _codes(said)


def test_what_goes_at_the_project_s_root_is_told(project: Path, capsys) -> None:
    ready(project)
    _status, said = _said(capsys, project, "--dry-run", "--root-citation")
    assert len(said["root_citation"]) == 2 and not (project / "CITATION.cff").exists()
    _status, said = _said(capsys, project, "--root-citation")
    assert (project / "CITATION.cff").is_file() and len(said["root_citation"]) == 2
