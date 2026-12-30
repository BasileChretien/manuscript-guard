"""`pack-stale`: the submission pack on disk is of an earlier version of the paper.

`check --stage submission` named the document in `build/` that was built from an earlier text,
and said nothing of the pack in `build/submission/`, which is what a journal receives. Seen on a
copy of the example while the page for the pack was designed, 2026-12-30.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.build import assemble_pack
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.gates.pack import check_pack

MAIN = Path("manuscript") / "main.md"


def _edit(path: Path, change) -> None:
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(held)
    path.write_text(yaml.safe_dump(held, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _pack(root: Path, **options):
    document = root / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")
    return assemble_pack(load_project(root)[0], document, **options)


def _said(root: Path) -> str | None:
    """What is said of the pack; None where nothing is."""
    found = check_pack(load_project(root)[0], "submission").findings
    assert len(found) <= 1 and all(one.code == "pack-stale" for one in found)
    return str(found[0].message) if found else None


def _word_changed(root: Path) -> None:
    text = (root / MAIN).read_text(encoding="utf-8")
    assert "reports" in text
    (root / MAIN).write_text(text.replace("reports", "records", 1), encoding="utf-8")


def _result_changed(root: Path) -> None:
    path = root / "results" / "01_disproportionality.json"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")


def _figure(root: Path) -> Path:
    return next(iter(sorted((root / "figures").glob("*.png"))))


TEXT = "the manuscript or its results"
FRONT = "the title page, the CRediT statement or the declarations"
CHANGES = {
    "a word": (_word_changed, TEXT),
    "a result": (_result_changed, TEXT),
    "the title": (lambda root: _edit(root / "paper.yaml", lambda held: held.update(
        title="Another title")), FRONT),
    "an affiliation": (lambda root: _edit(root / "authors.yaml", lambda held: held[
        "affiliations"][0].update(text="Another University, Example City")), FRONT),
    "a figure drawn again": (lambda root: _figure(root).write_bytes(b"\x89PNG other"),
                             "figures/forest.png"),
    "a figure more": (lambda root: shutil.copy(_figure(root), root / "figures" / "more.png"),
                      "figures/more.png"),
    "a figure less": (lambda root: _figure(root).unlink(), "figures/forest.png"),
    "a checklist's answer": (lambda root: [path.write_text(path.read_text("utf-8") + "\n# seen\n",
                                                           encoding="utf-8")
                                           for path in (root / "reporting").glob("*.yaml")],
                             "checklist-"),
    "the journal": (lambda root: _edit(root / "paper.yaml", lambda held: held.update(
        target_journal="another-journal")), "the target journal"),
}  # fmt: skip


@pytest.mark.parametrize("named", CHANGES)
def test_a_pack_is_said_to_be_of_an_earlier_version_and_what_changed(
    project: Path, named: str
) -> None:
    change, part = CHANGES[named]
    _pack(project)
    assert _said(project) is None
    change(project)
    said = _said(project)
    assert said is not None and part in said
    # And of nothing else: no part that did not change is named.
    others = {TEXT, FRONT, "the target journal"} - {part}
    assert not any(other in said for other in others), said
    # A pack made again is of the paper as it is.
    _pack(project)
    assert _said(project) is None


def test_every_part_that_changed_is_named_once(project: Path) -> None:
    _pack(project)
    for change in ("a word", "an affiliation", "a figure drawn again"):
        CHANGES[change][0](project)
    said = _said(project)
    assert said is not None
    assert [said.count(part) for part in (TEXT, FRONT, "figures/forest.png")] == [1, 1, 1]


def test_what_no_part_of_the_pack_prints_makes_it_no_older(project: Path) -> None:
    """A signing role in `authors.yaml`, the paper's stage, and a file of `figures/` the pack
    does not take."""
    _pack(project)
    _edit(project / "authors.yaml", lambda held: held.update(
        roles={"statistician": {"name": "Ada Example"}}))
    _edit(project / "paper.yaml", lambda held: held.update(stage="internal-review"))
    (project / "figures" / "notes.txt").write_text("how it was drawn\n", encoding="utf-8")
    assert _said(project) is None


def test_the_text_a_pack_is_of_is_the_one_it_was_begun_from(project: Path) -> None:
    """The build takes half a minute. A word changed while it runs may be in the document or
    not, so the pack is held to the text there was before."""
    from manuscript_guard.gates.pack import standing

    before = standing(load_project(project)[0])
    _word_changed(project)
    _pack(project, of=before)
    assert TEXT in (_said(project) or "")


def test_the_answers_to_the_reviewers_are_a_part_of_the_pack(project: Path) -> None:
    _pack(project)
    assert main(["respond", str(project), "--open"]) == 0
    note = project / "revision" / "round-1.yaml"
    point = {"id": "1.1", "comment": "State the dose.", "response": "We do.", "changed": []}
    _edit(note, lambda held: held.update(reviewers=[{"id": "reviewer-1", "points": [point]}]))
    # The first submission's pack holds no answers.
    assert "response-to-reviewers.md" in (_said(project) or "")
    _pack(project)
    assert _said(project) is None
    _edit(note, lambda held: held["reviewers"][0]["points"][0].update(response="Another answer."))
    assert "response-to-reviewers.md" in (_said(project) or "")


@pytest.mark.parametrize("held", ["a: [", "reviewers: [{points: [{}]}]\n", "reviewers: 3\n"])
def test_a_record_that_cannot_be_read_is_left_to_the_gate_that_reads_it(
    project: Path, held: str
) -> None:
    """`check` says what is wrong with the file. What is said of the rest of the pack stands."""
    _pack(project)
    (project / "revision").mkdir()
    (project / "revision" / "round-1.yaml").write_text(held, encoding="utf-8")
    for path in (project / "reporting").glob("*.yaml"):
        path.write_text("a: [\n", encoding="utf-8")
    assert _said(project) is None
    _figure(project).write_bytes(b"other")
    said = _said(project)
    assert said is not None and said.endswith("is figures/forest.png")


def test_a_pack_made_before_the_manifest_said_what_it_is_of(project: Path) -> None:
    """It has the digest of the manuscript's text alone, and is held to that: of a result
    changed since, nothing is said (Known gaps)."""
    manifest = _pack(project).manifest
    _edit(manifest, lambda held: (held.pop("document_sha256"), held.pop("front_sha256")))
    assert _said(project) is None
    _result_changed(project)
    _edit(project / "paper.yaml", lambda held: held.update(title="Another title"))
    assert _said(project) is None
    _word_changed(project)
    assert "the manuscript" in (_said(project) or "")


def test_the_pack_of_a_latex_paper_is_held_to_it(project: Path) -> None:
    """A `.tex` file is of the text as a Markdown one is, and so is one it takes in."""
    folder = project / "manuscript"
    for path in folder.rglob("*.md"):
        path.unlink()
    (folder / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n"
                                     "\\input{results}\n\\end{document}\n", encoding="utf-8")
    for changed in ("main.tex", "results.tex"):
        (folder / "results.tex").write_text("Some reports were fatal.\n", encoding="utf-8")
        _pack(project)
        assert _said(project) is None
        path = folder / changed
        path.write_text(path.read_text(encoding="utf-8") + "% later\n", encoding="utf-8")
        assert TEXT in (_said(project) or ""), changed


def _rule_added(root: Path) -> None:
    _edit(root / "profiles" / "journals" / "demo-journal.yaml", lambda held: held.setdefault(
        "manual", []).append("Send the figures as separate files."))  # fmt: skip


def _coauthor_answered(root: Path) -> None:
    from manuscript_guard.checking.store import decisions_path

    path = decisions_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("an answer\n", encoding="utf-8")


def _packed_file_edited(root: Path) -> None:
    (root / "build" / "submission" / "title-page.md").write_text("Edited.\n", encoding="utf-8")


@pytest.mark.parametrize("changed", [_rule_added, _coauthor_answered, _packed_file_edited])
def test_what_is_not_held_to_the_paper_as_it_is(project: Path, changed) -> None:
    """Known gaps: what the pack holds of the journal's profile and of the co-authors' answers,
    and a file edited in the pack's own folder."""
    _pack(project)
    changed(project)
    assert _said(project) is None


@pytest.mark.parametrize("held", ["", "- a list\n", "files: 3\n", "a: [\n", "files: [1, {}]\n"])
def test_a_manifest_that_says_nothing_is_no_error(project: Path, held: str) -> None:
    manifest = _pack(project).manifest
    manifest.write_text(held, encoding="utf-8")
    _word_changed(project)
    assert _said(project) is None
    manifest.unlink()
    assert _said(project) is None
    shutil.rmtree(manifest.parent)
    assert _said(project) is None


def test_it_warns_at_submission_and_stops_nothing(project: Path, capsys) -> None:
    """`submit` refuses while a check fails, so a failure here would refuse the pack that puts
    it right. Before submission it is a note, and so it is once a revision is opened: the pack
    is then the one the journal has, and the paper is to change."""
    def asked(stage: str) -> list[dict]:
        capsys.readouterr()
        main(["check", str(project), "--json", "--stage", stage])
        return [one for one in json.loads(capsys.readouterr().out)["findings"]
                if one["code"] == "pack-stale"]  # fmt: skip

    _pack(project)
    assert asked("submission") == []
    _word_changed(project)
    (one,) = asked("submission")
    assert one["severity"] == "warn" and one["gate"] == "G1"
    assert one["path"].replace("\\", "/").endswith("build/submission/MANIFEST.yaml")
    assert "manuscript-guard submit" in one["hint"]
    assert [one["severity"] for one in asked("internal-review")] == ["info"]
    assert main(["respond", str(project), "--open"]) == 0
    assert [one["severity"] for one in asked("submission")] == ["info"]
    _pack(project)
    assert asked("submission") == []
    _word_changed(project)
    assert [one["severity"] for one in asked("submission")] == ["warn"]


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_a_pack_just_made_by_submit_is_of_the_paper_as_it_is(project: Path, capsys) -> None:
    """The whole command: nothing it writes on its way makes its own pack an earlier one."""
    assert main(["submit", str(project), "--offline", "--skip-checks"]) == 0
    capsys.readouterr()
    held = yaml.safe_load((project / "build" / "submission" / "MANIFEST.yaml").read_text("utf-8"))
    assert len(held["document_sha256"]) == len(held["front_sha256"]) == 64
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")
