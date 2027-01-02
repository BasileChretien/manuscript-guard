"""`approve` and `sign` as data, and the person's yes held to what they were shown.

A program that is not a terminal asks an author, shows them the paper or the finding, and writes
their word by these commands. So each test holds one of three things: the document says where each
approval and sign-off stands, as `submit` and `check` say it; nothing is written where what was
shown has changed since, nor in the name of someone who may not give it; and asking for the data
writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_corruption import (
    _CONFIRMING,
    _DESIGN_MAJOR,
    _OVERRIDDEN,
    _UNIT_WARNING,
    _design_recorded,
    _model_card_has,
    _roles,
    _written_doi_key,
    main_md,
)

from manuscript_guard import signing
from manuscript_guard.approvals import check_approvals
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema

ADA, BLAISE = "0000-0002-1825-0097", "0000-0001-5109-3700"
_MANUAL = "G4/journal-manual/demo-journal"
_OVERRIDE = "G12/design-override/1/methodologist/d1"
_SENDING = "G11/custodian/send-to/openai"


def files_of(root: Path) -> dict[str, str]:
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}  # fmt: skip


def told(capsys: pytest.CaptureFixture[str], command: str, root: Path, *more: str) -> dict:
    """What `<command> --json` prints. `held_json.hold` holds it to its schema."""
    capsys.readouterr()
    assert main([command, str(root), "--json", *more]) == 0
    return json.loads(capsys.readouterr().out)


def refused(capsys: pytest.CaptureFixture[str], root: Path, *line: str) -> str:
    """Why the line is refused, with nothing written."""
    before = files_of(root)
    capsys.readouterr()
    assert main([line[0], str(root), *line[1:]]) == 2
    said = capsys.readouterr()
    assert files_of(root) == before, "nothing is written"
    assert said.out == ""
    return said.err


def edited(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def document_of(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), "utf-8")


# ------------------------------------------------------------------------------ approve


def states(said: dict) -> dict[str, str]:
    return {author["name"]: author["state"] for author in said["authors"]}


def a_sentence_more(root: Path) -> None:
    path = main_md(root)
    path.write_text(path.read_text(encoding="utf-8") + "\nOne sentence more.\n", "utf-8")


def another_result(root: Path) -> None:
    from manuscript_guard.digests import write_digest

    fragment = next((root / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    key = next(iter(document["values"]))
    document["values"][key]["display"] = "987.6"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)


def another_title_page(root: Path) -> None:
    edited(root / "authors.yaml", "family: Example", "family: Exemplar")


CHANGES = {"text": a_sentence_more, "results": another_result, "title page": another_title_page}


def test_approve_json_says_where_each_author_s_approval_stands(project: Path, capsys) -> None:
    said = told(capsys, "approve", project)
    assert said["schema"] == "manuscript-guard/approve/1"
    assert states(said) == {"Ada Example": "none", "Blaise Sample": "none"}
    assert [author["as"] for author in said["authors"]] == [ADA, BLAISE]
    assert said["authors"][0]["approved_on"] is None

    assert main(["approve", str(project), "--as", "Example", "--note", "as read"]) == 0
    after = told(capsys, "approve", project)
    assert states(after) == {"Ada Example": "approved", "Blaise Sample": "none"}
    ada = after["authors"][0]
    record = yaml.safe_load((project / ada["file"]).read_text(encoding="utf-8"))
    assert (ada["note"], ada["approved_on"]) == ("as read", str(record["approved_on"]))
    assert ada["findings"] == []
    assert after["fingerprint"] == said["fingerprint"], "an approval changes nothing of the paper"


@pytest.mark.parametrize("change", CHANGES)
def test_an_approval_of_an_earlier_version_is_said_as_submit_says_it(
    project: Path, capsys, change: str
) -> None:
    assert main(["approve", str(project), "--as", BLAISE]) == 0
    before = told(capsys, "approve", project)
    CHANGES[change](project)
    said = told(capsys, "approve", project)
    assert list(states(said).values()) == ["none", "earlier"]
    assert said["fingerprint"] != before["fingerprint"]
    (stale,) = said["authors"][1]["findings"]
    assert stale["code"] == "approval-stale"
    assert ("title page" in stale["message"]) == (change == "title page")
    # The same words, in the same order, as `submit` prints them.
    every = [one["message"] for author in said["authors"] for one in author["findings"]]
    assert every == [str(f.message) for f in check_approvals(load_project(project)[0]).findings]


@pytest.mark.parametrize("change", CHANGES)
def test_an_approval_agreed_to_is_written_only_for_the_version_shown(
    project: Path, capsys, change: str
) -> None:
    """The author read one version and said yes, and the paper was saved meanwhile: their
    approval would be of a text they never saw."""
    shown = told(capsys, "approve", project)["fingerprint"]
    CHANGES[change](project)
    why = refused(capsys, project, "approve", "--as", BLAISE, "--agreed", shown)
    assert "has changed since it was shown" in why and "nothing was approved" in why

    now = told(capsys, "approve", project)["fingerprint"]
    assert main(["approve", str(project), "--as", BLAISE, "--agreed", now]) == 0
    assert list(states(told(capsys, "approve", project)).values()) == ["none", "approved"]


def test_an_approval_refused_leaves_the_earlier_one_as_it_was(project: Path, capsys) -> None:
    assert main(["approve", str(project), "--as", ADA, "--note", "the first draft"]) == 0
    a_sentence_more(project)
    refused(capsys, project, "approve", "--as", ADA, "--agreed", "0" * 64)
    assert told(capsys, "approve", project)["authors"][0]["note"] == "the first draft"


def test_what_was_shown_gives_no_one_else_s_name(project: Path, capsys) -> None:
    shown = told(capsys, "approve", project)["fingerprint"]
    why = refused(capsys, project, "approve", "--as", "Nobody", "--agreed", shown)
    assert "'Nobody' is not an author in authors.yaml" in why


def test_a_paper_saved_while_the_approval_is_written_is_approved_as_it_was_shown(
    project: Path, capsys, monkeypatch
) -> None:
    """The digests compared are those written: worked out twice, a save between the two gave
    an approval of the later text."""
    from manuscript_guard.gates import review

    shown = told(capsys, "approve", project)["fingerprint"]
    real, asked = review.document_digest, []

    def digest(paper):
        asked.append(paper)
        given = real(paper)
        a_sentence_more(project)
        return given

    monkeypatch.setattr(review, "document_digest", digest)
    assert main(["approve", str(project), "--as", ADA, "--agreed", shown]) == 0
    assert len(asked) == 1
    monkeypatch.undo()
    assert states(told(capsys, "approve", project))["Ada Example"] == "earlier"


def test_what_is_printed_in_the_authors_names_is_given_to_be_shown(project: Path, capsys) -> None:
    """An approval is of the title page, the CRediT statement and the declarations too, and a
    document built before the title changed is otherwise of this version."""
    from manuscript_guard.build.submission import credit_statement, declarations, printed_front

    another_title_page(project)
    front = told(capsys, "approve", project)["front"]
    paper = load_project(project)[0]
    assert [(one["part"], one["text"]) for one in front] == [
        ("title_page", printed_front(paper)), ("credit", credit_statement(paper)),
        ("declarations", declarations(paper))]  # fmt: skip
    assert "Ada Exemplar" in front[0]["text"]


def test_an_author_nothing_tells_from_another_has_no_name_to_approve_as(
    project: Path, capsys
) -> None:
    """Two authors of one name: the one with an ORCID iD is told apart by it, and the one with
    nothing else is not, so a front end offers no button that would be refused."""
    def alike(document: dict) -> None:
        for author in document["authors"]:
            author.update(given="Wei", family="Zhang")
            author.pop("email", None)
        document["authors"][1].pop("orcid", None)

    document_of(project / "authors.yaml", alike)
    said = told(capsys, "approve", project)
    assert [author["as"] for author in said["authors"]] == [ADA, None]


SHARED = "Statistics@example.org"


def one_address(root: Path, *names: str) -> None:
    """Authors of these names, who give their laboratory's address and no ORCID iD."""
    def shared(document: dict) -> None:
        there = document["authors"]
        document["authors"] = [
            {**there[index % len(there)], "given": name.split(maxsplit=1)[0],
             "family": name.split(maxsplit=1)[-1], "email": SHARED}
            for index, name in enumerate(names)]  # fmt: skip
        for author in document["authors"]:
            author.pop("orcid", None)

    document_of(root / "authors.yaml", shared)


def test_two_authors_of_one_address_each_keep_their_approval(project: Path, capsys) -> None:
    """They had one file: the second approval took the first one's place, and the paper then had
    the approval of one of them (2027-01-01)."""
    one_address(project, "Ada Example", "Blaise Sample")
    assert [one["as"] for one in told(capsys, "approve", project)["authors"]] == [
        "Ada Example", "Blaise Sample"]  # fmt: skip
    for name in ("Ada Example", "Blaise Sample"):
        assert main(["approve", str(project), "--as", name, "--note", f"{name} agrees"]) == 0
    said = told(capsys, "approve", project)
    assert states(said) == {"Ada Example": "approved", "Blaise Sample": "approved"}
    assert [one["file"] for one in said["authors"]] == [
        "approvals/statistics@example.org-ada-example.yaml",
        "approvals/statistics@example.org-blaise-sample.yaml"]  # fmt: skip
    assert [one["note"] for one in said["authors"]] == ["Ada Example agrees",
                                                        "Blaise Sample agrees"]  # fmt: skip
    assert not check_approvals(load_project(project)[0]).findings


def test_an_approval_from_while_the_address_was_shared_still_stands(
    project: Path, capsys
) -> None:
    """One of them gives an address of his own, and nothing that is printed has changed: each has
    theirs, in the file it was given in."""
    one_address(project, "Ada Example", "Blaise Sample")
    for name in ("Ada Example", "Blaise Sample"):
        assert main(["approve", str(project), "--as", name]) == 0
    document_of(project / "authors.yaml",
                lambda held: held["authors"][1].update(email="blaise@example.org"))  # fmt: skip
    assert set(states(told(capsys, "approve", project)).values()) == {"approved"}
    # Renewed where they are, so that no author has two. So too once he gives an ORCID iD.
    there = sorted((project / "approvals").iterdir())
    document_of(project / "authors.yaml",
                lambda held: held["authors"][1].update(orcid=BLAISE))  # fmt: skip
    for name in ("Ada Example", "Blaise Sample"):
        assert main(["approve", str(project), "--as", name]) == 0
    assert sorted((project / "approvals").iterdir()) == there


def test_an_address_that_goes_to_another_author_leaves_the_approval_of_who_had_it(
    project: Path, capsys
) -> None:
    """Blaise approves by the laboratory's address, which is then Ada's alone. Hers took the place
    of his (round 2 of #1394)."""
    one_address(project, "Blaise Sample")
    assert main(["approve", str(project), "--as", "Blaise Sample"]) == 0
    one_address(project, "Ada Example", "Blaise Sample")
    document_of(project / "authors.yaml",
                lambda held: held["authors"][1].update(email="blaise@example.org"))  # fmt: skip
    assert states(told(capsys, "approve", project)) == {"Ada Example": "none",
                                                        "Blaise Sample": "earlier"}  # fmt: skip
    for name in ("Blaise Sample", "Ada Example"):
        assert main(["approve", str(project), "--as", name]) == 0
    said = told(capsys, "approve", project)
    assert set(states(said).values()) == {"approved"}
    assert len({one["file"] for one in said["authors"]}) == 2


def test_an_approval_of_a_namesake_is_not_looked_for_elsewhere(project: Path, capsys) -> None:
    """Of two authors of one name, each with an address, only the file says whose it is."""
    def alike(document: dict) -> None:
        for author, address in zip(document["authors"], ("a@x.org", "b@x.org"), strict=False):
            author.update(given="Wei", family="Zhang", email=address)
            author.pop("orcid", None)

    document_of(project / "authors.yaml", alike)
    assert main(["approve", str(project), "--as", "b@x.org"]) == 0
    assert [one["state"] for one in told(capsys, "approve", project)["authors"]] == [
        "none", "approved"]  # fmt: skip


def test_two_of_one_name_and_one_address_are_told_apart_by_their_ids(
    project: Path, capsys
) -> None:
    """The address was taken for the first one's, whoever gave it. Where one has no iD, what there
    is to do is said."""
    def alike(document: dict) -> None:
        for author, orcid in zip(document["authors"], (ADA, "0000-0001-5109-3700"), strict=False):
            author.update(given="Wei", family="Zhang", email=SHARED, orcid=orcid)

    document_of(project / "authors.yaml", alike)
    assert "is given for 2 authors" in refused(capsys, project, "approve", "--as", SHARED)
    assert not list((project / "approvals").glob("*"))
    document_of(project / "authors.yaml", lambda held: held["authors"][0].pop("orcid"))
    assert "in authors.yaml first" in refused(capsys, project, "approve", "--as", SHARED)


@pytest.mark.parametrize("held", ["author: [unclosed\n", "", "note: whose is this\n"])
def test_a_file_of_a_shared_address_that_cannot_be_read_is_said_and_left(
    project: Path, capsys, held: str
) -> None:
    """Whose it was, nobody can tell: neither is told that there is none, and neither writes over
    what the other may mend. `submit` goes on, as it does where there is none."""
    one_address(project, "Ada Example", "Blaise Sample")
    (project / "approvals").mkdir(exist_ok=True)
    damaged = project / "approvals" / "statistics@example.org.yaml"
    damaged.write_text(held, encoding="utf-8")
    said = told(capsys, "approve", project)
    assert set(states(said).values()) == {"unread"}
    assert {one["file"] for one in said["authors"]} == {"approvals/statistics@example.org.yaml"}
    found = check_approvals(load_project(project)[0]).findings
    assert [(one.code, one.severity) for one in found] == [("approval-missing", "warn")] * 2
    assert all(damaged.name in one.message for one in found)
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    assert states(told(capsys, "approve", project)) == {"Ada Example": "approved",
                                                        "Blaise Sample": "unread"}  # fmt: skip
    assert damaged.read_text(encoding="utf-8") == held
    assert main(["approve", str(project), "--as", "Blaise Sample"]) == 0
    assert set(states(told(capsys, "approve", project)).values()) == {"approved"}
    assert damaged.read_text(encoding="utf-8") == held


def test_a_damaged_file_from_while_the_address_was_shared_is_said(project: Path, capsys) -> None:
    one_address(project, "Ada Example", "Blaise Sample")
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    (kept,) = (project / "approvals").iterdir()
    kept.write_text("author: [unclosed\n", encoding="utf-8")
    document_of(project / "authors.yaml",
                lambda held: held["authors"][1].update(email="blaise@example.org"))  # fmt: skip
    assert states(told(capsys, "approve", project)) == {"Ada Example": "unread",
                                                        "Blaise Sample": "none"}  # fmt: skip


def test_an_address_two_authors_give_names_neither(project: Path, capsys) -> None:
    """It was taken for the first author's, whoever gave it. So was an ORCID iD given twice."""
    one_address(project, "Ada Example", "Blaise Sample")
    said = refused(capsys, project, "approve", "--as", SHARED.lower())
    assert "is given for 2 authors; give the full name" in said

    def one_id(document: dict) -> None:
        for author in document["authors"]:
            author["orcid"] = ADA

    document_of(project / "authors.yaml", one_id)
    assert "is given for 2 authors" in refused(capsys, project, "approve", "--as", ADA)
    # One author listed twice is one person, and the address is theirs.
    one_address(project, "Ada Example", "Ada Example")
    assert main(["approve", str(project), "--as", SHARED]) == 0


def test_an_approval_from_before_the_address_was_shared_still_stands(
    project: Path, capsys
) -> None:
    """It is in the file the address alone names, and is read there and renewed there: a second
    file would leave two approvals of one author."""
    one_address(project, "Ada Example")
    assert main(["approve", str(project), "--as", "Ada Example"]) == 0
    alone = "approvals/statistics@example.org.yaml"
    assert told(capsys, "approve", project)["authors"][0]["file"] == alone
    one_address(project, "Ada Example", "Blaise Sample")

    def files() -> list[str]:
        return [one["file"] for one in told(capsys, "approve", project)["authors"]]

    assert files() == [alone, "approvals/statistics@example.org-blaise-sample.yaml"]
    # The title page has another author now, so it is of an earlier version, and not missing.
    assert states(told(capsys, "approve", project)) == {"Ada Example": "earlier",
                                                        "Blaise Sample": "none"}  # fmt: skip
    for name in ("Blaise Sample", "Ada Example"):
        assert main(["approve", str(project), "--as", name]) == 0
    assert files() == [alone, "approvals/statistics@example.org-blaise-sample.yaml"]
    assert not check_approvals(load_project(project)[0]).findings


def test_names_a_file_cannot_tell_apart_are_kept_apart_all_the_same(
    project: Path, capsys
) -> None:
    one_address(project, "Li Wei", "Li-Wei Li Wei", "Li Wei-Li Wei")
    names = [one["name"] for one in told(capsys, "approve", project)["authors"]]
    assert names == ["Li Wei", "Li-Wei Li Wei", "Li Wei-Li Wei"]
    for name in names:
        assert main(["approve", str(project), "--as", name]) == 0
    said = told(capsys, "approve", project)
    assert set(states(said).values()) == {"approved"}
    files = [one["file"] for one in said["authors"]]
    assert len(set(files)) == 3 and files[0].endswith("-li-wei.yaml")
    assert all(re.search(r"-li-wei-li-wei-[0-9a-f]{8}\.yaml$", one) for one in files[1:])


def test_a_file_that_is_another_author_s_or_cannot_be_read_is_said(project: Path, capsys) -> None:
    for name in ("Example", "Sample"):
        assert main(["approve", str(project), "--as", name]) == 0
    ada, blaise = (project / "approvals" / f"{one}.yaml" for one in (ADA, BLAISE))
    ada.write_bytes(blaise.read_bytes())
    said = told(capsys, "approve", project)
    assert states(said) == {"Ada Example": "another", "Blaise Sample": "approved"}
    assert said["authors"][0]["approved_on"] is None

    # One that breaks the schema, and one that is no YAML: the other author's stands.
    for held in ("schema: manuscript-guard/approval/1\n", "author: [unclosed\n"):
        ada.write_text(held, encoding="utf-8")
        said = told(capsys, "approve", project)
        assert states(said) == {"Ada Example": "unread", "Blaise Sample": "approved"}
        assert {one["code"] for one in said["authors"][0]["findings"]} == {"schema-violation"}
    (unread,) = said["authors"][0]["findings"]
    assert unread["message"].startswith("the approval of Ada Example cannot be read: ")


def saved_by_another_program(document: Path) -> None:
    """Every member written anew and all alike, as Word writes them."""
    with zipfile.ZipFile(document) as archive:
        held = {name: archive.read(name) for name in archive.namelist()}
    with zipfile.ZipFile(document, "w") as archive:
        for name, data in held.items():
            member = zipfile.ZipInfo(name)
            member.create_system = 0
            archive.writestr(member, data)


def test_a_document_says_which_version_it_was_built_from(project: Path, capsys) -> None:
    """The fingerprint is of the sources. What an author reads is most often a document, and one
    built before the last change is not what they would approve."""
    from test_audit import make_docx, para

    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.roundtrip import stamp_into

    build = project / "build"
    shutil.rmtree(build, ignore_errors=True)
    assert told(capsys, "approve", project)["documents"] == []
    build.mkdir()
    built = make_docx(build / "manuscript.docx", para("The paper."))
    stamp_into(built, document_digest(load_project(project)[0]))
    saved_by_another_program(built)
    make_docx(build / "supplementary.docx", para("Somebody's own."))
    (build / "manuscript.pdf").write_bytes(b"%PDF-1.7\n")

    def versions() -> dict[str, str]:
        said = told(capsys, "approve", project)["documents"]
        return {one["file"]: one["version"] for one in said}

    assert versions() == {"build/manuscript.docx": "edited", "build/supplementary.docx": "unknown",
                          "build/manuscript.pdf": "unknown"}  # fmt: skip
    a_sentence_more(project)
    assert versions()["build/manuscript.docx"] == "earlier"


def test_a_document_no_build_makes_is_not_one_to_read_before_approving(
    project: Path, capsys
) -> None:
    """A supplement taken out of the paper leaves its document, of an `earlier` version for good,
    and a program that asks the author to read the newest waited for one that never came."""
    from test_audit import make_docx, para

    build = project / "build"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir()
    for name in ("manuscript.docx", "supplementary.docx"):
        make_docx(build / name, para("The paper."))

    def listed() -> list[str]:
        return [one["file"] for one in told(capsys, "approve", project)["documents"]]

    assert listed() == ["build/manuscript.docx", "build/supplementary.docx"]
    shutil.rmtree(project / "manuscript" / "supplementary")
    assert listed() == ["build/manuscript.docx"]
    # A file of another kind in the folder is no supplement: no build makes one from it.
    (project / "manuscript" / "supplementary").mkdir()
    (project / "manuscript" / "supplementary" / "notes.txt").write_text("mine", "utf-8")
    assert listed() == ["build/manuscript.docx"]


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_document_just_built_is_of_the_version_that_would_be_approved(
    project: Path, capsys
) -> None:
    assert main(["build", str(project), "--offline"]) == 0
    documents = told(capsys, "approve", project)["documents"]
    assert {one["file"]: one["version"] for one in documents} == {
        "build/manuscript.docx": "current", "build/supplementary.docx": "current"}  # fmt: skip


# --------------------------------------------------------------------------------- sign


def a_model_s_warning(root: Path) -> str:
    _model_card_has(root, unit={"column": "patient", "units": 3}, covariance="nonrobust")
    return _UNIT_WARNING


def an_overridden_objection(root: Path) -> str:
    _design_recorded(root, _DESIGN_MAJOR + _OVERRIDDEN)
    assert main(["review", str(root), "--design", "--seal", "methodologist"]) == 0
    return _OVERRIDE


def a_key_to_confirm(root: Path) -> str:
    _written_doi_key(root)
    return _CONFIRMING


def rules_no_gate_checks(root: Path) -> str:
    return _MANUAL


def a_provider_to_agree_to(root: Path) -> str:
    def restricted(paper: dict) -> None:
        paper["custodian"] = {"restricts_sending": True}
        paper["review"] = {**paper.get("review", {}), "models": ["openai/model-a"]}

    document_of(root / "paper.yaml", restricted)
    _roles(root, "roles:\n  statistician: Sample\n  data_custodian:\n    name: Cora Keeper\n")
    return _SENDING


#: Each kind of finding a list holds, by what makes one: who may sign it, by name.
KINDS = {
    a_model_s_warning: ("statistician", ["Blaise Sample"]),
    an_overridden_objection: ("statistician", ["Blaise Sample"]),
    a_key_to_confirm: ("author", ["Ada Example", "Blaise Sample"]),
    rules_no_gate_checks: ("corresponding_author", ["Ada Example"]),
    a_provider_to_agree_to: ("data_custodian", ["Cora Keeper"]),
}


def one_of(said: dict, finding: str) -> dict:
    (found,) = [one for one in said["sign_offs"] if one["id"] == finding]
    return found


@pytest.mark.parametrize("make", KINDS)
def test_sign_json_says_what_can_be_signed_and_who_may_sign_it(
    project: Path, capsys, make: Callable[[Path], str]
) -> None:
    finding, (role, who) = make(project), KINDS[make]
    said = told(capsys, "sign", project)
    assert said["schema"] == "manuscript-guard/sign/1"
    one = one_of(said, finding)
    assert (one["role"], [person["name"] for person in one["who"]]) == (role, who)
    assert (one["state"], one["signed"], one["nobody"]) == ("none", None, None)
    assert one["findings"] and one["findings"][0]["severity"] != "info"
    # Asked for alone, it is the same.
    assert told(capsys, "sign", project, "--finding", finding)["sign_offs"] == [one]

    # What `as` gives, `sign` takes; the state then says so, and the finding names them.
    person = one["who"][-1]
    assert main(["sign", str(project), "--as", person["as"], "--finding", finding,
                 "--agreed", one["fingerprint"], "--note", "as I see it"]) == 0  # fmt: skip
    after = one_of(told(capsys, "sign", project), finding)
    assert after["state"] == "signed"
    assert (after["signed"]["person"], after["signed"]["note"]) == (person["name"], "as I see it")
    assert {found["severity"] for found in after["findings"]} == {"info"}
    assert (project / after["file"]).is_file()
    assert after["fingerprint"] != one["fingerprint"]


def test_a_sentence_said_to_be_new_is_listed_for_any_author(project: Path, capsys,
                                                            tmp_path: Path) -> None:  # fmt: skip
    from test_sent_file import (
        CITED,
        FRESH,
        OLD_SENTENCE,
        PRINTED,
        _claims,
        _opened,
        _quotes,
        _word,
        _write,
    )

    _write(project, OLD_SENTENCE, CITED, FRESH)
    assert _opened(project, _word(tmp_path, OLD_SENTENCE, PRINTED)) == 0
    _claims(project, *_quotes(CITED))
    (one,) = [one for one in told(capsys, "sign", project)["sign_offs"]
              if one["id"].startswith("G13/")]  # fmt: skip
    assert (one["role"], one["state"], len(one["who"])) == ("author", "none", 2)


@pytest.mark.parametrize("make", KINDS)
def test_a_sign_off_agreed_to_is_written_only_for_what_was_shown(
    project: Path, capsys, make: Callable[[Path], str]
) -> None:
    finding = make(project)
    shown = one_of(told(capsys, "sign", project), finding)
    as_ = shown["who"][0]["as"]
    why = refused(capsys, project, "sign", "--as", as_, "--finding", finding, "--agreed", "0" * 64)
    assert "nothing was signed" in why and "has changed since it was shown" in why
    why = refused(capsys, project, "sign", "--as", "Nobody", "--finding", finding,
                  "--agreed", shown["fingerprint"])  # fmt: skip
    assert "Nobody" in why


def test_a_model_refitted_after_it_was_shown_is_not_signed(project: Path, capsys) -> None:
    finding = a_model_s_warning(project)
    shown = one_of(told(capsys, "sign", project), finding)
    _model_card_has(project, unit={"column": "patient", "units": 4})
    refused(capsys, project, "sign", "--as", BLAISE, "--finding", finding,
            "--agreed", shown["fingerprint"])  # fmt: skip


def test_a_sign_off_made_before_the_model_changed_is_an_earlier_one(project: Path, capsys) -> None:
    finding = a_model_s_warning(project)
    assert main(["sign", str(project), "--as", BLAISE, "--finding", finding]) == 0
    _model_card_has(project, unit={"column": "patient", "units": 4})
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["state"], one["signed"]["person"]) == ("earlier", "Blaise Sample")
    assert "changed since" in one["findings"][0]["hint"]


def test_nobody_signs_over_a_sign_off_they_were_not_shown(project: Path, capsys) -> None:
    """Two authors look at one finding. The first signs it, and the second's yes was to a
    finding nobody had signed: their word would take the first's away unseen."""
    finding = a_key_to_confirm(project)
    shown = one_of(told(capsys, "sign", project), finding)["fingerprint"]
    assert main(["sign", str(project), "--as", ADA, "--finding", finding, "--note", "I did"]) == 0
    refused(capsys, project, "sign", "--as", BLAISE, "--finding", finding, "--agreed", shown)
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["signed"]["person"], one["signed"]["note"]) == ("Ada Example", "I did")
    # Shown it, they may, as `sign` lets them.
    assert main(["sign", str(project), "--as", BLAISE, "--finding", finding,
                 "--agreed", one["fingerprint"]]) == 0  # fmt: skip


def test_nobody_signs_over_a_sign_off_renewed_since_they_were_shown_it(
    project: Path, capsys
) -> None:
    """Ada's sign-off was of what the finding said before, and Blaise was shown that. She signs
    again the same day, and with no note the two read alike: his yes would take hers away."""
    finding = a_key_to_confirm(project)
    assert main(["sign", str(project), "--as", ADA, "--finding", finding]) == 0
    file = project / one_of(told(capsys, "sign", project), finding)["file"]
    document_of(file, lambda record: record.update(signed_sha256="ab" * 32))
    shown = one_of(told(capsys, "sign", project), finding)
    assert shown["state"] == "earlier"

    assert main(["sign", str(project), "--as", ADA, "--finding", finding]) == 0
    now = one_of(told(capsys, "sign", project), finding)
    assert (now["state"], now["signed"]) == ("signed", shown["signed"])
    refused(capsys, project, "sign", "--as", BLAISE, "--finding", finding,
            "--agreed", shown["fingerprint"])  # fmt: skip
    assert one_of(told(capsys, "sign", project), finding) == now
    assert main(["sign", str(project), "--as", BLAISE, "--finding", finding,
                 "--agreed", now["fingerprint"]]) == 0  # fmt: skip


def test_all_that_a_sign_off_on_file_holds_is_in_what_stands_for_it(project: Path, capsys) -> None:
    finding = a_key_to_confirm(project)
    assert main(["sign", str(project), "--as", ADA, "--finding", finding, "--note", "I did"]) == 0
    one = one_of(told(capsys, "sign", project), finding)
    file = project / one["file"]
    as_signed = file.read_bytes()
    others = {"person": "Blaise Sample", "signed_on": "2020-01-31", "signed_sha256": "ab" * 32,
              "orcid": "0000-0001-5109-3700", "finding": "G7/another", "role": "statistician",
              "note": "I did not", "said": ["another message"]}  # fmt: skip
    assert set(others) == set(load_schema("sign-off")["properties"]) - {"schema"}
    seen = {one["fingerprint"]}
    for field, other in others.items():
        document_of(file, lambda record, new=(field, other): record.update([new]))
        after = one_of(told(capsys, "sign", project), finding)
        assert after["state"] != "unread", field
        assert after["fingerprint"] not in seen, field
        seen.add(after["fingerprint"])
        file.write_bytes(as_signed)
    assert one_of(told(capsys, "sign", project), finding) == one


@pytest.mark.parametrize(("roles", "why"), [
    ("", "names no statistician under `roles:`"),
    ("roles:\n  statistician: Nobody\n", "'Nobody' is not an author"),
])  # fmt: skip
def test_a_role_nobody_holds_is_said_with_why(project: Path, capsys, roles: str, why: str) -> None:
    finding = a_model_s_warning(project)
    _roles(project, roles)
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["state"], one["who"]) == ("nobody", [])
    assert why in one["nobody"]
    assert why in refused(capsys, project, "sign", "--as", BLAISE, "--finding", finding)


def test_a_sign_off_by_another_or_one_that_cannot_be_read_is_said(project: Path, capsys) -> None:
    finding = a_model_s_warning(project)
    assert main(["sign", str(project), "--as", BLAISE, "--finding", finding]) == 0
    before = one_of(told(capsys, "sign", project), finding)
    _roles(project, "roles:\n  statistician: Example\n")
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["state"], one["signed"]["person"]) == ("another", "Blaise Sample")
    # The same sign-off on file, and it is said to be another thing.
    assert one["signed"] == before["signed"] and one["fingerprint"] != before["fingerprint"]
    assert [person["name"] for person in one["who"]] == ["Ada Example"]
    (project / one["file"]).write_text("said: [unclosed\n", encoding="utf-8")
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["state"], one["signed"]) == ("unread", None)
    assert "schema-violation" in {found["code"] for found in one["findings"]}


def test_a_key_something_else_confirms_asks_for_no_signature(project: Path, capsys) -> None:
    """The example's own key is confirmed by a passage of its work: `check` asks nothing of it,
    so the list does not either, and it can be signed all the same where it is named."""
    from test_corruption import _EXAMPLE_DOI_KEY

    ids = [one["id"] for one in told(capsys, "sign", project)["sign_offs"]]
    assert ids == [_MANUAL]
    named = f"G7/identifier/{_EXAMPLE_DOI_KEY}"
    assert one_of(told(capsys, "sign", project, "--finding", named), named)["state"] == "none"


def test_a_journal_s_rules_are_given_with_the_page_s_own_words(project: Path, capsys) -> None:
    """The message names the rules, and the corresponding author checks the paper against what
    the page says of each."""
    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    manual = yaml.safe_load(profile.read_text(encoding="utf-8"))["manual"]
    assert manual
    one = one_of(told(capsys, "sign", project), _MANUAL)
    assert one["quotes"] == [{"of": rule["rule"], "quote": rule["quote"]} for rule in manual]


def test_what_a_list_leaves_out_is_named_and_said_when_asked_for(project: Path, capsys) -> None:
    from test_deposit import minimum
    from test_package import _custodian, _small_cell, edit_fragment, ready

    ready(project)
    _custodian(project)
    minimum(project, minimum_cell_count=5)
    edit_fragment(project, _small_cell)
    finding = "PACKAGE/custodian/small-counts"
    said = told(capsys, "sign", project)
    assert finding not in {one["id"] for one in said["sign_offs"]}
    assert any(finding.startswith(kind["starts"]) for kind in said["named_only"])
    one = one_of(told(capsys, "sign", project, "--finding", finding), finding)
    assert one["state"] == "none"
    assert main(["sign", str(project), "--as", one["who"][0]["as"], "--finding", finding,
                 "--agreed", one["fingerprint"]]) == 0  # fmt: skip
    assert one_of(told(capsys, "sign", project, "--finding", finding), finding)["state"] == "signed"


def test_every_kind_worked_out_only_when_named_is_said_to_be_left_out() -> None:
    """`standing_for` works some kinds out only where one is asked for: each is in the list all
    the same (`asked`), or a reader of the list is told that it is not."""
    source = Path(signing.__file__).read_text(encoding="utf-8")
    only_named = set(re.findall(r'finding\.startswith\("([^"]+)"\)', source))
    assert only_named - {"G7/identifier/", "G13/"} == {kind.starts for kind in signing.NAMED}


def test_a_finding_that_does_not_stand_is_refused_as_data_too(project: Path, capsys) -> None:
    why = refused(capsys, project, "sign", "--json", "--finding", "G15/nothing/here")
    assert f"stands to be signed off (those that do: {_MANUAL})" in why


# --------------------------------------------------------------------------------- both


def an_author_half_written(root: Path) -> str:
    edited(root / "authors.yaml", "family: Example", "family: 12")
    return "authors.yaml"


def a_setting_no_schema_has(root: Path) -> str:
    edited(root / "paper.yaml", "\n", "\nno_such_setting: 1\n")
    return "paper.yaml"


def results_no_emitter_writes(root: Path) -> str:
    fragment = next((root / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    fragment.write_text(json.dumps({**document, "no_such_field": 1}), encoding="utf-8")
    return fragment.name


@pytest.mark.parametrize(("wrong", "lines"), [
    (an_author_half_written, [("approve", "--as", BLAISE)]),
    (a_setting_no_schema_has, [("approve", "--as", BLAISE), ("approve", "--json"),
                               ("sign", "--as", ADA, "--finding", _MANUAL), ("sign", "--json")]),
    (results_no_emitter_writes, [("sign", "--as", ADA, "--finding", _MANUAL),
                                 ("sign", "--json")]),
])  # fmt: skip
def test_what_reading_the_paper_found_is_said_to_who_approves_or_signs(
    project: Path, capsys, wrong: Callable[[Path], str], lines: list[tuple[str, ...]]
) -> None:
    """It was dropped, and a person put their name to a paper that was not read whole with nothing
    said. It stops nothing, and the data stays alone on standard output."""
    for command, *more in lines:
        main([command, str(project), *more])
        assert "was found wrong" not in capsys.readouterr().err, "nothing is, yet"
    file = wrong(project)
    for command, *more in lines:
        assert main([command, str(project), *more]) == 0
        said = capsys.readouterr()
        assert "was found wrong" in said.err and file in said.err, said.err
        assert file not in said.out
        if more == ["--json"]:
            assert json.loads(said.out)["schema"] == f"manuscript-guard/{command}/1"


def test_the_data_is_asked_for_and_nothing_is_written(project: Path, capsys) -> None:
    a_key_to_confirm(project)
    before = files_of(project)
    for line in (("approve",), ("sign",), ("sign", "--finding", _MANUAL)):
        told(capsys, line[0], project, *line[1:])
    assert files_of(project) == before


@pytest.mark.parametrize("more", [("--as", ADA), ("--note", "yes"), ("--agreed", "0" * 64)])
@pytest.mark.parametrize("command", ["approve", "sign"])
def test_data_and_an_act_are_not_asked_for_together(
    project: Path, capsys, command: str, more: tuple[str, str]
) -> None:
    """A line that reads as an approval and writes none would be taken for one."""
    assert "writes nothing" in refused(capsys, project, command, "--json", *more)


@pytest.mark.parametrize("line", [
    ("approve",), ("approve", "--note", "yes"), ("sign",), ("sign", "--as", ADA),
    ("sign", "--finding", _MANUAL),
])  # fmt: skip
def test_an_act_wants_its_person_and_a_signature_its_finding(
    project: Path, capsys, line: tuple[str, ...]
) -> None:
    why = refused(capsys, project, *line)
    assert "--as" in why and f"{line[0]} --json" in why


def test_a_paper_that_lists_no_author_says_so(project: Path, capsys) -> None:
    finding = a_key_to_confirm(project)
    document_of(project / "authors.yaml", lambda document: document.update(authors=[]))
    assert told(capsys, "approve", project)["authors"] == []
    one = one_of(told(capsys, "sign", project), finding)
    assert (one["who"], one["nobody"]) == ([], "authors.yaml lists no author")
