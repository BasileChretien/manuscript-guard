"""A co-author approves the paper on their own checker page, and `checker import` records it
(DESIGN.md, "A co-author approves the paper on their page").

An approval is of a version: the paper, and what `submit` prints in the authors' names. The page
shows both, its button puts in the answers file when it was pressed and which version the page
showed, and the import holds that to what the register has for the page. So a file cannot approve
another version than its page showed, and one from no page made here approves nothing (Basile,
2027-01-01: "Refuse the approval"). What is unanswered or said to be wrong stops no approval
("Yes, after being told"). The page's own script is run by `web/test/checker.mjs`, in CI's `web`
job. That each `checker import` says the same in its JSON as it prints is in tests/held_json.py.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import IGNORE
from test_checker_json import bring, files_of, look, told
from test_checking import _page, _register, _rows, _send
from test_page_notes import saved
from test_reading_view import write_pages

from manuscript_guard import cli
from manuscript_guard.approvals import Version, check_approvals, version_of
from manuscript_guard.checking.answers import ANSWERS_SCHEMA, READ, TOKENED
from manuscript_guard.checking.register import FIELDS, Row, append_row, read_register
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project

pytestmark = pytest.mark.paper_view

ADA, BLAISE = "ada-example", "blaise-sample"
KEPT = {ADA: "0000-0002-1825-0097.yaml", BLAISE: "0000-0001-5109-3700.yaml"}
AT = "2027-01-01T10:05:00+09:00"


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


@pytest.fixture(scope="module")
def sent_out(built_example: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The example with a page built for each of its authors, once for every test here."""
    root = tmp_path_factory.mktemp("sent-out") / "paper"
    shutil.copytree(built_example, root, ignore=IGNORE)
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("CI", raising=False)
        assert main(["checker", "build", str(root), "--all"]) == 0
    return root


@pytest.fixture
def project(sent_out: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(sent_out, tmp_path / "paper"))


def page_of(project: Path, who: str = ADA) -> dict[str, Any]:
    return _page(project / "checks" / f"check-{who}.html")


def approving(page: dict[str, Any], at: str = AT, **changed: Any) -> dict[str, Any]:
    """The answers file of `page`, its button pressed at `at`, as `answersFile()` writes it."""
    given = {"at": at, "of": page["approves"]["of"]}
    return saved(page, [], schema=ANSWERS_SCHEMA, approves=given, **changed)


def record(project: Path, who: str = ADA) -> dict[str, Any] | None:
    path = project / "approvals" / KEPT[who]
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None


def said_of(project: Path) -> list[tuple[str, str]]:
    """What `submit` says of each author's approval: its code, and whose."""
    return [(finding.code, " ".join(finding.message.split()[:2]))
            for finding in check_approvals(load_project(project)[0]).findings]  # fmt: skip


def edit(project: Path, old: str = "is a common reason", new: str = "is a frequent reason") -> None:
    """An edit of the text, and of nothing else: not of how its lines end."""
    path = project / "manuscript" / "main.md"
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert old in text
    path.write_bytes(text.replace(old, new).encode("utf-8"))


def brought(project: Path, capsys: pytest.CaptureFixture[str], *documents: dict[str, Any],
            status: int = 0) -> list[dict[str, Any]]:  # fmt: skip
    """What became of the approval in each file: a look, which writes
    nothing, then the import it was a look at, the two telling the same."""
    files = [_send(project, f"back-{n}.json", one) for n, one in enumerate(documents)]
    before = files_of(project)
    seen = look(capsys, project, *files, status=status)
    assert files_of(project) == before, "a look wrote something"
    done = bring(capsys, project, seen["fingerprint"], *files, status=status)
    assert [one["approval"] for one in done["files"]] == [
        one["approval"] for one in seen["files"]], (seen, done)  # fmt: skip
    return [one["approval"] for one in done["files"]]


# ---------------------------------------------------------------- what the page carries


def test_the_page_of_an_author_carries_the_version_and_what_goes_in_their_name(
    project: Path,
) -> None:
    version = version_of(load_project(project)[0])
    for who in (ADA, BLAISE):
        shown = page_of(project, who)["approves"]
        assert shown["of"] == version.digests
        front = {one["part"]: one["html"] for one in shown["front"]}
        assert list(front) == ["title_page", "credit", "declarations"]
        assert "ada.example@invalid.example" in front["title_page"]
        assert "<strong>Conceptualization:</strong> A.E.<br" in front["credit"]
        assert "None declared." in front["declarations"]
    assert [row["approves"] for row in _register(project)] == [version.fingerprint] * 2


def test_what_is_printed_in_their_names_comes_in_as_safely_as_the_paper(project: Path) -> None:
    """An affiliation is the author's own text, and the page puts the parts in as they are."""
    path = project / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "Springfield", "<img src=x onerror=alert(1)><script>alert(2)</script>Springfield"),
        encoding="utf-8")  # fmt: skip
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    front = page_of(project)["approves"]["front"][0]["html"]
    assert "Springfield" in front
    assert "<img" not in front and "<script" not in front


def test_a_part_there_is_nothing_of_yet_is_carried_empty(project: Path) -> None:
    path = project / "authors.yaml"
    authors = yaml.safe_load(path.read_text(encoding="utf-8"))
    for author in authors["authors"]:
        author.pop("credit", None)
    path.write_text(yaml.safe_dump(authors, sort_keys=False, allow_unicode=True), encoding="utf-8")
    printed = dict(version_of(load_project(project)[0]).printed)
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    front = {one["part"]: one["html"] for one in page_of(project)["approves"]["front"]}
    assert bool(front["credit"]) == bool(printed["credit"].strip()), (printed, front)


def test_somebody_who_is_no_author_is_not_asked_to_approve(project: Path) -> None:
    assert main(["checker", "build", str(project), "--for", "Cy Stranger"]) == 0
    page = page_of(project, "cy-stranger")
    assert page["paper"]["html"] and "approves" not in page
    assert _register(project)[-1]["approves"] == ""


@pytest.mark.parametrize("what", ["ledger", "blank line", "no paper"])
def test_a_page_an_approval_can_be_given_on_is_written_again_for_a_run_of_the_same_values(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:  # fmt: skip
    """An approval is of the results byte for byte. A page the paper's build kept past a re-run
    would send back, for ever, an approval of an earlier version. One that asks for none, as where
    pandoc is not installed, is kept as before (round 1 of #1176)."""
    with_paper = what != "no paper"
    if not with_paper:
        monkeypatch.setattr(cli, "_paper_for_pages", lambda project, items=(): (None, []))
    write_pages(project)
    token = page_of(project)["token"]
    assert ("approves" in page_of(project)) == with_paper
    if what == "blank line":  # In the text itself, which reads the same (round 1).
        edit(project, "\n\n# Methods", "\n\n\n# Methods")
    else:
        ledger = project / "literature" / "ledger.yaml"
        ledger.write_text(ledger.read_text(encoding="utf-8") + "# read again\n", encoding="utf-8")
    capsys.readouterr()
    write_pages(project)
    printed = " ".join(capsys.readouterr().out.split())
    assert (page_of(project)["token"] != token) == with_paper
    why = ("it shows the same, but a file it is made from has changed since, and an approval given "
           "on it would have been of the earlier version")  # fmt: skip
    assert (why in printed) == with_paper, printed


def test_a_page_written_again_for_the_title_page_says_so(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_pages(project)
    path = project / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Springfield", "Shelbyville"),
                    encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    write_pages(project)
    printed = " ".join(capsys.readouterr().out.split())
    assert ("what is printed in the authors' names, shown under the paper, changed" in printed
            ), printed  # fmt: skip
    assert "a file it is made from has changed" not in printed


# ------------------------------------------------------------------ what an import does


def test_an_approval_of_the_paper_as_it_is_is_recorded_with_the_page_it_came_by(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = page_of(project)
    assert said_of(project) == [("approval-missing", "Ada Example"),
                                ("approval-missing", "Blaise Sample")]  # fmt: skip
    (one,) = brought(project, capsys, approving(page))
    assert one == {"at": AT, "became": "approves", "why": None,
                   "file": f"approvals/{KEPT[ADA]}"}  # fmt: skip
    version = version_of(load_project(project)[0])
    came_by = {"page": page["bundle"], "answered_at": AT, "file_sha256": hashlib.sha256(
        (project / "back-0.json").read_bytes()).hexdigest()}  # fmt: skip
    assert record(project) == {
        "schema": "manuscript-guard/approval/1", "author": "Ada Example",
        "approved_on": "2027-01-01", **version.digests,
        "orcid": "0000-0002-1825-0097", "came_by": came_by,
    }  # fmt: skip
    assert said_of(project) == [("approval-missing", "Blaise Sample")]
    capsys.readouterr()
    assert main(["approve", str(project), "--json"]) == 0
    ada, blaise = json.loads(capsys.readouterr().out)["authors"]
    assert (ada["state"], ada["came_by"]) == ("approved", came_by)
    assert (blaise["state"], blaise["came_by"]) == ("none", None)


def test_an_approval_of_a_paper_that_has_changed_since_is_recorded_as_of_an_earlier_one(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = page_of(project)
    edit(project)
    (one,) = brought(project, capsys, approving(page), status=1)
    assert (one["became"], one["why"]) == ("earlier", None)
    kept = record(project)
    assert kept and kept["document_sha256"] == page["approves"]["of"]["document_sha256"]
    assert said_of(project)[0] == ("approval-stale", "Ada Example")


def test_an_approval_with_another_title_page_since_is_of_an_earlier_one_too(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The paper reads the same; an affiliation, printed in their names, does not."""
    page = page_of(project)
    path = project / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Springfield", "Shelbyville"),
                    encoding="utf-8")  # fmt: skip
    (one,) = brought(project, capsys, approving(page), status=1)
    assert one["became"] == "earlier"
    assert said_of(project)[0] == ("approval-stale", "Ada Example")


def test_open_answers_stop_no_approval(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Basile, 2027-01-01: "Yes, after being told". The page says how many; the file approves."""
    page = page_of(project)
    document = approving(page)
    item = page["items"][0]
    document["answers"] = [{"id": item["id"], "digest": item["digest"], "title": item["title"],
                            "status": "wrong", "note": "the source says 12", "at": AT}]  # fmt: skip
    (one,) = brought(project, capsys, document)
    assert one["became"] == "approves"
    assert said_of(project) == [("approval-missing", "Blaise Sample")]
    assert "the source says 12" in (project / "checks" / "decisions.csv").read_text("utf-8")


def test_the_same_approval_again_and_an_older_one_change_nothing(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = approving(page_of(project), at="2027-01-01T09:00:00+09:00")
    brought(project, capsys, approving(page_of(project)))
    kept = (project / "approvals" / KEPT[ADA]).read_bytes()
    # Theirs again, by another file of the same page.
    (again,) = brought(project, capsys, old)
    assert (again["became"], again["why"]) == (
        "already", "theirs of 2027-01-01 is of this version")  # fmt: skip
    assert (project / "approvals" / KEPT[ADA]).read_bytes() == kept
    # They approve the paper as it is now, then a file of the page before it comes in, given
    # after by its clock: theirs stands for being of the paper as it is, not for being later.
    edit(project)
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    kept = (project / "approvals" / KEPT[ADA]).read_bytes()
    (late,) = brought(project, capsys, approving(page_of(project), at="2099-01-01T09:00:00+09:00"))
    on = record(project)["approved_on"]
    assert (late["became"], late["why"]) == (
        "stands", f"theirs of {on} is of the paper as it is")  # fmt: skip
    assert (project / "approvals" / KEPT[ADA]).read_bytes() == kept


def test_of_two_earlier_versions_the_one_approved_last_is_kept(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """By the hour, where both came by a page: two on one day are told apart."""
    first = page_of(project)
    edit(project)
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    second = page_of(project)
    edit(project, "is a frequent reason", "is a usual reason")
    early, late = "2027-01-01T09:00:00+09:00", "2027-01-01T01:30:00+01:00"
    both = brought(project, capsys, approving(second, at=late), approving(first, at=early),
                      status=1)  # fmt: skip
    assert [one["became"] for one in both] == ["earlier", "stands"]
    assert both[1]["why"] == "theirs of 2027-01-01 was given later"
    kept = record(project)
    assert kept and kept["document_sha256"] == second["approves"]["of"]["document_sha256"]
    (project / "approvals" / KEPT[ADA]).unlink()
    both = brought(project, capsys, approving(first, at=early), approving(second, at=late),
                      status=1)  # fmt: skip
    assert [one["became"] for one in both] == ["earlier", "earlier"]
    now = record(project)
    assert now and now["came_by"]["answered_at"] == late
    assert now["document_sha256"] == kept["document_sha256"]


def test_one_of_the_paper_as_it_is_takes_the_place_of_a_later_one_of_another_version(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An edit approved, then undone: the approval of what the paper is again is what counts."""
    first = page_of(project)
    edit(project)
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    edit(project, "is a frequent reason", "is a common reason")
    assert said_of(project)[0] == ("approval-stale", "Ada Example")
    (one,) = brought(project, capsys, approving(first, at="2026-12-01T09:00:00+09:00"))
    assert one["became"] == "approves" and record(project)["approved_on"] == "2026-12-01"
    assert said_of(project) == [("approval-missing", "Blaise Sample")]


def test_one_typed_on_the_same_day_stands(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`approve` keeps the day alone, so an approval of another earlier version that came by a page
    the same day is not known to be the later. The one on record stands, and it is not said to be
    the later one."""
    page = page_of(project)
    edit(project)
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    day = record(project)["approved_on"]
    edit(project, "is a frequent reason", "is a usual reason")
    (one,) = brought(project, capsys, approving(page, at=f"{day}T23:59:00+09:00"))
    assert (one["became"], one["why"]) == (
        "stands", "theirs was given the same day, at an hour that is not on record")  # fmt: skip


@pytest.mark.parametrize("earlier", [False, True])
def test_two_authors_of_one_address_each_have_their_approval_from_one_import(
    project: Path, capsys: pytest.CaptureFixture[str], earlier: bool
) -> None:
    """With no ORCID iD and one e-mail address between them, they had one file, and the second
    approval was said to be not recorded (#1393). Each has a file of their own (#1394), and neither
    takes the other's place."""
    path = project / "authors.yaml"
    listed = yaml.safe_load(path.read_text(encoding="utf-8"))
    for author in listed["authors"]:
        author.pop("orcid", None)
        author["email"] = "office@invalid.example"
    path.write_text(yaml.safe_dump(listed, sort_keys=False, allow_unicode=True), encoding="utf-8")
    assert main(["checker", "build", str(project), "--all"]) == 0
    ada = page_of(project)
    if earlier:
        edit(project)
        assert main(["checker", "build", str(project), "--for", "Blaise Sample"]) == 0
    both = brought(project, capsys, approving(ada),
                   approving(page_of(project, BLAISE), at="2027-01-01T11:00:00+09:00"))  # fmt: skip
    assert [one["became"] for one in both] == ["earlier" if earlier else "approves", "approves"]
    kept = {path.name: yaml.safe_load(path.read_text(encoding="utf-8"))["author"]
            for path in (project / "approvals").iterdir()}  # fmt: skip
    assert kept == {"office@invalid.example-ada-example.yaml": "Ada Example",
                    "office@invalid.example-blaise-sample.yaml": "Blaise Sample"}  # fmt: skip


def test_a_file_from_no_page_made_here_approves_nothing(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Basile, 2027-01-01: "Refuse the approval". The answers are recorded as claimed, as before."""
    page = page_of(project)
    document = approving(page, bundle="made-elsewhere")
    item = page["items"][0]
    document["answers"] = [{"id": item["id"], "digest": item["digest"], "title": item["title"],
                            "status": "ok", "note": "", "at": AT}]  # fmt: skip
    (one,) = brought(project, capsys, document)
    assert one["became"] == "not-recorded" and one["file"] is None
    assert "send them a page made here" in one["why"] and "`approve --as`" in one["why"]
    assert record(project) is None
    (row,) = _rows(project)
    assert ",Ada Example," in row and row.endswith(",made-elsewhere"), row


def test_a_name_that_is_no_author_s_now_approves_nothing(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = page_of(project, BLAISE)
    path = project / "authors.yaml"
    authors = yaml.safe_load(path.read_text(encoding="utf-8"))
    authors["authors"] = authors["authors"][:1]
    path.write_text(yaml.safe_dump(authors, sort_keys=False, allow_unicode=True), encoding="utf-8")
    (one,) = brought(project, capsys, approving(page), status=1)
    assert (one["became"], one["why"]) == (
        "not-recorded", "Blaise Sample is no author in authors.yaml now")  # fmt: skip
    assert not (project / "approvals").exists()


@pytest.mark.parametrize("held", ["not: an approval\n", "a: [\n", None])
def test_a_file_that_holds_something_else_is_never_written_over(
    project: Path, capsys: pytest.CaptureFixture[str], held: str | None
) -> None:
    path = project / "approvals" / KEPT[ADA]
    path.parent.mkdir()
    if held is None:  # Of somebody else, by the name in it.
        held = yaml.safe_dump({
            "schema": "manuscript-guard/approval/1", "author": "Somebody Else",
            "approved_on": "2026-12-01", "document_sha256": "0" * 64})  # fmt: skip
    path.write_text(held, encoding="utf-8")
    (one,) = brought(project, capsys, approving(page_of(project)), status=1)
    assert one["became"] == "not-recorded" and f"approvals/{KEPT[ADA]}" in one["why"]
    assert path.read_text(encoding="utf-8") == held


def test_an_approval_of_another_author_in_their_file_is_left_and_theirs_goes_beside_it(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An iD or an address that was another author's before names the file of their approval."""
    path = project / "approvals" / KEPT[ADA]
    path.parent.mkdir()
    held = yaml.safe_dump({
        "schema": "manuscript-guard/approval/1", "author": "Blaise Sample",
        "approved_on": "2026-12-01", "document_sha256": "0" * 64,
        "orcid": "0000-0001-5109-3700"})  # fmt: skip
    path.write_text(held, encoding="utf-8")
    (one,) = brought(project, capsys, approving(page_of(project)))
    assert one["became"] == "approves"
    assert path.read_text(encoding="utf-8") == held
    beside = path.with_name(f"{path.stem}-ada-example.yaml")
    assert yaml.safe_load(beside.read_text(encoding="utf-8"))["author"] == "Ada Example"


def test_an_approval_that_could_not_be_written_is_said_and_not_taken_as_held(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.checking import approving as module

    refused = iter([True, False])
    write = module.write_record

    def once(path: Path, document: dict) -> None:
        if next(refused):
            raise PermissionError(13, "held by another program")
        write(path, document)

    monkeypatch.setattr(module, "write_record", once)
    page = page_of(project)
    files = [_send(project, f"back-{n}.json", approving(page, at=at))
             for n, at in enumerate([AT, "2027-01-01T11:00:00+09:00"])]  # fmt: skip
    seen = look(capsys, project, *files)
    assert [one["approval"]["became"] for one in seen["files"]] == ["approves", "already"]
    done = bring(capsys, project, seen["fingerprint"], *files)
    first, second = (one["approval"] for one in done["files"])
    assert first["became"] == "not-recorded" and "held by another program" in first["why"]
    assert second["became"] == "approves"
    assert record(project)["came_by"]["answered_at"] == "2027-01-01T11:00:00+09:00"


# -------------------------------------------------------- what is held to the page, and to a shape


def refused(project: Path, capsys: pytest.CaptureFixture[str], document: dict[str, Any]) -> str:
    """Why nothing of a file is recorded."""
    before = files_of(project) | {"back.json": None}
    said = look(capsys, project, _send(project, "back.json", document), status=2)
    assert files_of(project) | {"back.json": None} == before
    return said["refused"]["says"]


def test_a_file_edited_to_approve_another_version_is_refused_whole(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = page_of(project)
    edit(project)
    now = version_of(load_project(project)[0])
    document = approving(page)
    document["approves"] |= {"of": now.digests}
    assert "is of another version than that page showed" in refused(project, capsys, document)


@pytest.mark.parametrize("change", [
    lambda of: {"document_sha256": of["document_sha256"]},
    lambda of: {"text_sha256": of["document_sha256"], "front_sha256": of["front_sha256"]},
    lambda of: {**of, "figures_sha256": "0" * 64},
])  # fmt: skip
def test_a_file_edited_to_say_less_or_more_of_what_was_approved_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str], change: Any
) -> None:
    """A digest left out of an approval is one it is not held to, as in those of before the title
    page was."""
    document = approving(page_of(project))
    document["approves"]["of"] = change(document["approves"]["of"])
    assert "is of another version than that page showed" in refused(project, capsys, document)


def test_what_approve_holds_a_version_to_goes_through_the_page_whole(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One more digest is one more in `Version.digests`, and in no form of the page or the file. A
    page built before it is judged by those it showed, as an approval of before one is."""
    before = page_of(project)
    two = Version.digests.fget
    monkeypatch.setattr(Version, "digests", property(
        lambda self: {**two(self), "figures_sha256": "1" * 64}))  # fmt: skip
    (one,) = brought(project, capsys, approving(before))
    assert one["became"] == "approves"
    (project / "approvals" / KEPT[ADA]).unlink()
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    page = page_of(project)
    assert page["approves"]["of"]["figures_sha256"] == "1" * 64
    (one,) = brought(project, capsys, approving(page))
    assert one["became"] == "approves" and record(project)["figures_sha256"] == "1" * 64


def test_a_page_that_asked_for_no_approval_gives_none(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = approving(page_of(project))["approves"]
    assert main(["checker", "build", str(project), "--for", "Cy Stranger"]) == 0
    document = saved(page_of(project, "cy-stranger"), [], schema=ANSWERS_SCHEMA, approves=given)
    assert "which that page did not ask for" in refused(project, capsys, document)


@pytest.mark.parametrize("changed", [
    {"at": "yesterday"}, {"at": "2027-02-30T10:00:00+09:00"}, {"at": None}, {"at": ""},
    {"of": {"document_sha256": "abc"}}, {"of": {"front_sha256": None}}, {"of": {}}, {"of": None},
    {"of": ["0" * 64]}, ["yes"], "yes", True,
    {"schema": "manuscript-guard/checking-answers/3"},
])  # fmt: skip
def test_an_approval_of_another_shape_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str], changed: Any
) -> None:
    document = approving(page_of(project))
    if not isinstance(changed, dict):
        document["approves"] = changed
    elif "schema" in changed:
        document |= changed
    else:
        document["approves"] |= changed
    why = "not as the page writes one" if isinstance(changed, dict) else "the page writes dict"
    assert why in refused(project, capsys, document)


def test_a_page_that_was_not_approved_says_nothing_of_it(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sent = _send(project, "back.json", saved(page_of(project), [], schema=ANSWERS_SCHEMA,
                                             approves=None))  # fmt: skip
    said = told(capsys, "import", str(project), "--answers", str(sent))
    assert said["files"][0]["approval"] is None
    assert not (project / "approvals").exists()


def test_the_page_writes_the_schema_the_import_knows() -> None:
    from manuscript_guard.checking import bundle

    page = (Path(bundle.__file__).with_name("checker.html")).read_text(encoding="utf-8")
    assert f'schema: "{ANSWERS_SCHEMA}"' in page
    assert ANSWERS_SCHEMA in READ and ANSWERS_SCHEMA in TOKENED


# --------------------------------------------------------------------------- the register


@pytest.mark.parametrize(("mark", "ending", "quote"), [
    ("", "\n", ""), ("", "\r\n", ""), ("\ufeff", "\r\n", ""), ("", "\n", '"')])  # fmt: skip
def test_a_register_begun_before_the_column_is_given_it_and_its_rows_are_left(
    tmp_path: Path, mark: str, ending: str, quote: str
) -> None:
    """As the toolkit wrote it, and as a spreadsheet saved it."""
    path = tmp_path / "checks" / "bundles.csv"
    path.parent.mkdir()
    before = '2026-12-01,"Ada, Example",,b1,t1,s1,3,a.html'
    named = ",".join(f"{quote}{field}{quote}" for field in FIELDS[:-1])
    old = mark + ending.join([named, before, ""])
    path.write_bytes(old.encode())
    row = Row("2027-01-01", "Blaise Sample", "", "b2", "t2", "s2", "4", "b.html", "f" * 64)
    append_row(tmp_path, row)
    held = path.read_bytes().decode()
    assert held.split(ending, 1)[0] == f"{mark}{named},approves"
    assert old.split(ending, 1)[1] in held
    rows = read_register(tmp_path)
    first = rows["b1"]
    assert (first.person, first.file, first.approves) == ("Ada, Example", "a.html", "")
    assert (rows["b2"].file, rows["b2"].approves) == (row.file, row.approves)
    append_row(tmp_path, Row("2027-01-02", "C", "", "b3", "t3", "s3", "4", "c.html"))
    with path.open(encoding="utf-8", newline="") as handle:
        assert csv.DictReader(handle).fieldnames == [mark + FIELDS[0], *FIELDS[1:]]
    assert not list(path.parent.glob("*.part"))


def test_the_answers_of_a_page_built_before_the_column_are_still_read(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its page asked for no approval, and its answers are held to its row as before."""
    page = page_of(project)
    path = project / "checks" / "bundles.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS[:-1], lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    sent = _send(project, "back.json", saved(page, []))
    (one,) = told(capsys, "import", str(project), "--answers", str(sent))["files"]
    assert one["page"] is not None and one["approval"] is None
