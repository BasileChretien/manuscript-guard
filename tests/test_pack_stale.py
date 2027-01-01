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


def _results(root: Path, change) -> None:
    path = root / "results" / "01_disproportionality.json"
    held = json.loads(path.read_text(encoding="utf-8"))
    change(held)
    path.write_text(json.dumps(held, indent=2), encoding="utf-8")


def _result_changed(root: Path) -> None:
    _results(root, lambda held: held["values"]["cohort.n_reports"].update(display="9 999"))


def _literature(root: Path, name: str, key: str) -> None:
    """A value taken from a paper, corrected."""
    def corrected(held: dict) -> None:
        (entry,) = [one for one in held["entries"] if one["key"] == key]
        entry.update(value=7, display="7")

    _edit(root / "literature" / name, corrected)


def _reference_changed(root: Path, key: str = "fictionalClassSignal2019") -> None:
    path = root / "literature" / "references.bib"
    text = path.read_text(encoding="utf-8")
    entry = text.index(key)
    at = text.index("title", entry)
    path.write_text(text[:at] + "note = {Reprinted},\n  " + text[at:], encoding="utf-8")


def _alt_changed(root: Path) -> None:
    _edit(root / "figures" / "forest.guard.yaml", lambda held: held.update(alt="Another text."))


def _figure(root: Path) -> Path:
    return next(iter(sorted((root / "figures").glob("*.png"))))


TEXT = "the manuscript's text"
VALUES = "the values it prints"
REFERENCES = "the works it cites, as references.bib has them"
ALT = "the figures' alternative texts"
FRONT = "the title page, the CRediT statement or the declarations"
CHANGES = {
    "a word": (_word_changed, TEXT),
    "a result": (_result_changed, VALUES),
    "a cell of a table": (lambda root: _results(root, lambda held: held["tables"]["baseline"][
        "rows"][0].__setitem__(-1, "9 999")), VALUES),
    "a value from a paper": (lambda root: _literature(
        root, "ledger.yaml", "background.class_ror"), VALUES),
    "a value a person attests": (lambda root: _literature(
        root, "attested.yaml", "agency.withdrawn_estimate"), VALUES),
    "a reference": (_reference_changed, REFERENCES),
    "an alternative text": (_alt_changed, ALT),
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
    others = {TEXT, VALUES, REFERENCES, ALT, FRONT, "the target journal"} - {part}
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


def _run_again(root: Path) -> None:
    """The same script on the same data, a day later: every value is what it was."""
    _results(root, lambda held: held["provenance"].update(generated_at="2026-12-30T10:00:00+00:00"))


def _unprinted_result(root: Path) -> None:
    _results(root, lambda held: held["values"].update({"later.n": {"value": 3, "display": "3"}}))


def _unprinted_value(root: Path) -> None:
    """`record value` files one for a sentence not yet written."""
    def filed(held: dict) -> None:
        held["entries"].append({**held["entries"][0], "key": "background.later"})

    _edit(root / "literature" / "ledger.yaml", filed)


def _uncited_work(root: Path) -> None:
    path = root / "literature" / "references.bib"
    path.write_text(path.read_text(encoding="utf-8") + "\n@article{later2020,\n  title = {Later},\n"
                    "  year = {2020}\n}\n", encoding="utf-8")


@pytest.mark.parametrize("changed", [_run_again, _unprinted_result, _unprinted_value,
                                     _uncited_work])
def test_what_the_paper_does_not_print_makes_the_pack_no_older(project: Path, changed) -> None:
    """The files that hold the values were compared byte for byte, and running an analysis again
    on the same data said that the paper had changed (round 1 of #1357)."""
    _pack(project)
    changed(project)
    assert _said(project) is None


@pytest.mark.parametrize("where", ["manuscript/media/image1.png", "figures/photo.jpg",
                                   "manuscript/media/drawn.svg", "manuscript/media/old.gif"])
def test_a_picture_the_pack_holds_inside_the_paper_alone_is_a_part_of_it(
    project: Path, where: str
) -> None:
    """`init --from` puts a Word file's pictures in `manuscript/media/`. Only those of `figures/`
    in a format a journal takes are packed as files of their own (round 1 of #1357)."""
    picture = project / where
    picture.parent.mkdir(exist_ok=True)
    picture.write_bytes(b"as it was")
    with (project / MAIN).open("a", encoding="utf-8") as text:
        text.write(f"\n![]({where})\n")
    _pack(project)
    assert _said(project) is None
    picture.write_bytes(b"drawn again")
    said = _said(project)
    assert said is not None and said.endswith(f"is {where}")
    picture.unlink()
    assert where in (_said(project) or "")


def test_a_bound_figure_only_the_paper_holds_is_a_part_of_it(project: Path) -> None:
    """A figure an analysis saves as a JPEG alone is in the document, and is no file of the
    pack's."""
    for path in (project / "figures").glob("forest.*"):
        if path.suffix in {".png", ".svg"}:
            path.unlink()
    (project / "figures" / "forest.jpg").write_bytes(b"as it was")
    _pack(project)
    assert _said(project) is None
    (project / "figures" / "forest.jpg").write_bytes(b"drawn again")
    assert (_said(project) or "").endswith("is figures/forest.jpg")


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
    from manuscript_guard.gates.pack import standing

    since = {*standing(load_project(project)[0])} - {"manuscript_sha256"}
    _edit(manifest, lambda held: [held.pop(name) for name in since])
    assert _said(project) is None
    _result_changed(project)
    _edit(project / "paper.yaml", lambda held: held.update(title="Another title"))
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")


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


def _in_latex(root: Path, before: str, inside: str) -> Path:
    """The manuscript's folder, with a LaTeX paper in the place of the example's."""
    folder = root / "manuscript"
    for path in folder.rglob("*.md"):
        path.unlink()
    (folder / "main.tex").write_text(f"\\documentclass{{article}}\n{before}\n\\begin{{document}}\n"
                                     f"{inside}\n\\end{{document}}\n", encoding="utf-8")
    return folder


@pytest.mark.parametrize("named", ["macros.sty", "journal.cls", "style.bst", "drawn.tikz",
                                   "styles/macros.STY"])
def test_what_a_latex_paper_is_set_with_is_of_its_text(project: Path, named: str) -> None:
    """A definition changed in the author's own package is printed, and the pack holds the file;
    the digest of the text took the `.tex` files alone (round 2 of #1357)."""
    own = _in_latex(project, "\\usepackage{macros}", "Some reports of \\drug.") / named
    own.parent.mkdir(exist_ok=True)
    own.write_text("\\newcommand{\\drug}{example-drug}\n", encoding="utf-8")
    _pack(project)
    assert _said(project) is None
    own.write_text("\\newcommand{\\drug}{another-drug}\n", encoding="utf-8")
    assert (_said(project) or "").endswith(f"is {TEXT}")
    _pack(project)
    own.unlink()
    assert (_said(project) or "").endswith(f"is {TEXT}")


def test_a_latex_file_beside_a_markdown_paper_is_no_part_of_it(project: Path) -> None:
    own = project / "manuscript" / "macros.sty"
    own.write_text("% a trial\n", encoding="utf-8")
    _pack(project)
    own.write_text("% another\n", encoding="utf-8")
    assert _said(project) is None


def test_a_file_a_latex_paper_draws_from_is_not_held(project: Path) -> None:
    """Known gaps: data `pgfplots` reads is known by no ending."""
    data = _in_latex(project, "\\usepackage{pgfplots}",
                     "\\tikz\\begin{axis}\\addplot table {data.csv};\\end{axis}") / "data.csv"
    data.write_text("x y\n1 2\n", encoding="utf-8")
    _pack(project)
    data.write_text("x y\n1 3\n", encoding="utf-8")
    assert _said(project) is None


def test_a_file_moved_to_the_supplement_is_of_another_document(project: Path) -> None:
    """The digest took each file's name and not its place: the pack had the tables in the paper,
    and nothing was said (round 2 of #1357)."""
    folder = project / "manuscript"
    shutil.rmtree(folder / "supplementary", ignore_errors=True)
    (folder / "tables.md").write_text("# Tables\n\nWords of a table.\n", encoding="utf-8")
    _pack(project)
    assert _said(project) is None
    (folder / "supplementary").mkdir()
    (folder / "tables.md").rename(folder / "supplementary" / "tables.md")
    assert (_said(project) or "").endswith(f"is {TEXT}")


def test_a_sentence_taken_out_is_not_said_to_be_a_changed_result(project: Path) -> None:
    """The author looked for a result that had changed, and none had (round 2 of #1357)."""
    _pack(project)
    text = (project / MAIN).read_text(encoding="utf-8")
    at = text.index("{{results.ror_adjusted.point}}")
    start, end = text.rfind("\n\n", 0, at), text.find("\n\n", at)
    (project / MAIN).write_text(text[:start] + text[end:], encoding="utf-8")
    said = _said(project)
    assert said is not None and TEXT in said and VALUES in said
    assert "result" not in said


def _entries_in_another_order(root: Path) -> None:
    path = root / "literature" / "references.bib"
    entries = ["@" + entry.strip() + "\n" for entry in path.read_text("utf-8").split("\n@")[1:]]
    assert len(entries) > 1
    path.write_text("\n".join(reversed(entries)), encoding="utf-8")


def _other_line_ends(root: Path) -> None:
    held = (root / MAIN).read_bytes()
    assert b"\r\n" not in held
    (root / MAIN).write_bytes(held.replace(b"\n", b"\r\n"))


@pytest.mark.parametrize("changed, part", [(_entries_in_another_order, REFERENCES),
                                           (_other_line_ends, TEXT)])
def test_the_text_and_the_entries_are_held_as_they_are_written(
    project: Path, changed, part: str
) -> None:
    """Known gaps: neither change shows in a document."""
    _pack(project)
    changed(project)
    assert part in (_said(project) or "")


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


def _guideline_corrected(root: Path) -> None:
    path = root / "profiles" / "reporting" / "DEMO-OBS.yaml"
    _edit(path, lambda held: held["items"][0].update(text="Another wording of the item."))


def _links_to_the_code(root: Path) -> None:
    _edit(root / "paper.yaml", lambda held: held.update(code_links=True))


@pytest.mark.parametrize("changed", [_rule_added, _guideline_corrected, _coauthor_answered,
                                     _links_to_the_code, _packed_file_edited])
def test_what_is_not_held_to_the_paper_as_it_is(project: Path, changed) -> None:
    """Known gaps: what the pack holds of the journal's and the guideline's profiles and of the
    co-authors' answers, how its documents print, and a file edited in the pack's own folder."""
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
    assert len(held["values_sha256"]) == len(held["front_sha256"]) == 64
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")


def _word_file(path: Path, stamp: str | None) -> Path:
    from test_audit_places import word_document

    from manuscript_guard.roundtrip import stamp_into

    word_document(path, [("Some reports were fatal.", False)])
    if stamp is not None:
        stamp_into(path, stamp)
    return path


def _given(root: Path, document: Path) -> None:
    """The pack `submit --document` makes of a document a co-author sent back."""
    from manuscript_guard.gates.pack import standing

    project = load_project(root)[0]
    assemble_pack(project, document, of=standing(project, given=document))


def test_a_document_given_that_was_built_from_an_earlier_text_is_said(
    project: Path, tmp_path: Path
) -> None:
    """The manifest gave the text there is as what the pack is of, whatever the document's own
    record said (round 1 of #1357)."""
    from manuscript_guard.gates.review import document_digest

    stamp = document_digest(load_project(project)[0])
    edited = _word_file(tmp_path / "edited.docx", stamp)
    _given(project, edited)
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")
    # Packed again, the same document is still of the text before.
    _given(project, edited)
    said = _said(project)
    assert said is not None and said.endswith("is what edited.docx was built from")
    (found,) = check_pack(load_project(project)[0], "submission").findings
    assert "manuscript-guard import" in found.hint
    # What is packed beside the document is held as ever.
    _edit(project / "paper.yaml", lambda held: held.update(title="Another title"))
    assert FRONT in (_said(project) or "")


def test_a_document_given_that_does_not_say_what_it_was_built_from(
    project: Path, tmp_path: Path
) -> None:
    """Known gaps: it is taken to be of the text there is when it is packed."""
    _given(project, _word_file(tmp_path / "typed.docx", None))
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")


def test_a_document_given_from_before_the_analysis_ran_again(
    project: Path, tmp_path: Path
) -> None:
    """Known gaps: its stamp takes the results byte for byte, so it is said to be of other
    sources though it prints what they say."""
    from manuscript_guard.gates.review import document_digest

    edited = _word_file(tmp_path / "edited.docx", document_digest(load_project(project)[0]))
    _run_again(project)
    _given(project, edited)
    assert "edited.docx" in (_said(project) or "")


def test_a_document_given_from_before_an_attested_value_changed_is_said(
    project: Path, tmp_path: Path
) -> None:
    """The stamp of a build held nothing of `attested.yaml`, and the document was taken to be of
    the values there are."""
    from manuscript_guard.gates.review import document_digest

    edited = _word_file(tmp_path / "edited.docx", document_digest(load_project(project)[0]))
    _literature(project, "attested.yaml", "agency.withdrawn_estimate")
    _given(project, edited)
    assert "edited.docx" in (_said(project) or "")


def _from_before_the_attested_values(root: Path, document: Path) -> Path:
    """A document as a version before #1389 stamped it, in a paper with an attested value."""
    from manuscript_guard.gates.review import document_digest

    now = load_project(root)[0]
    before = document_digest(now, attested=False)
    assert before != document_digest(now)
    return _word_file(document, before)


def test_a_document_given_from_before_the_stamp_held_the_attested_values_is_not_earlier(
    project: Path, tmp_path: Path
) -> None:
    """`submit --document` said the pack was of an earlier version, and again each time it was
    made, where nothing had changed (round 2 of #1389)."""
    edited = _from_before_the_attested_values(project, tmp_path / "edited.docx")
    _given(project, edited)
    assert _said(project) is None
    _word_changed(project)
    assert TEXT in (_said(project) or "")
    # Packed again after the change, it is of an earlier text, whatever its stamp leaves out.
    _given(project, edited)
    assert (_said(project) or "").endswith("is what edited.docx was built from")


def test_a_pack_of_such_a_document_is_of_the_text_put_back(
    project: Path, tmp_path: Path
) -> None:
    """The manifest has the document's own stamp, and is held to the paper as the document is."""
    edited = _from_before_the_attested_values(project, tmp_path / "edited.docx")
    text = project / MAIN
    as_it_was = text.read_bytes()
    _word_changed(project)
    _given(project, edited)
    assert "edited.docx" in (_said(project) or "")
    text.write_bytes(as_it_was)
    assert _said(project) is None


def test_a_document_given_from_before_what_its_stamp_leaves_out(
    project: Path, tmp_path: Path
) -> None:
    """Known gaps: the stamp of a build has no digest of a picture, so the document is taken to
    be of those there are."""
    from manuscript_guard.gates.review import document_digest

    picture = project / "manuscript" / "media" / "image1.png"
    picture.parent.mkdir(exist_ok=True)
    picture.write_bytes(b"as it was")
    with (project / MAIN).open("a", encoding="utf-8") as text:
        text.write("\n![](manuscript/media/image1.png)\n")
    edited = _word_file(tmp_path / "edited.docx", document_digest(load_project(project)[0]))
    picture.write_bytes(b"drawn again")
    _given(project, edited)
    assert _said(project) is None


def test_a_figure_s_pdf_made_again_is_another_file(project: Path) -> None:
    """Known gaps: the date a PDF is given as it is drawn is enough."""
    drawn = project / "figures" / "forest.pdf"
    drawn.write_bytes(b"%PDF-1.4\n/CreationDate (D:20261229)\n")
    _pack(project)
    drawn.write_bytes(b"%PDF-1.4\n/CreationDate (D:20261230)\n")
    assert "figures/forest.pdf" in (_said(project) or "")


def test_the_command_that_makes_the_pack_again_is_the_one_that_made_it(project: Path) -> None:
    """A plain `submit` would put a Word pack in the place of one made with `--latex`."""
    source = project / "build" / "latex.tex"
    source.parent.mkdir(exist_ok=True)
    source.write_text("\\documentclass{article}\n", encoding="utf-8")

    def asked() -> str:
        _word_changed(project)
        (found,) = check_pack(load_project(project)[0], "submission").findings
        return found.hint

    _pack(project)
    assert "`manuscript-guard submit`" in asked()
    text = (project / MAIN).read_text(encoding="utf-8").replace("records", "reports", 1)
    (project / MAIN).write_text(text, encoding="utf-8")
    _pack(project, extra=[(source, "latex/main.tex")])
    assert "`manuscript-guard submit --latex`" in asked()


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_submit_with_a_document_of_an_earlier_build(project: Path, capsys) -> None:
    """The whole command, as the review gave it."""
    assert main(["build", str(project), "--offline"]) == 0
    edited = shutil.copy2(project / "build" / "manuscript.docx", project / "edited.docx")
    asked = ["submit", str(project), "--offline", "--skip-checks", "--document", str(edited)]
    assert main(asked) == 0
    assert _said(project) is None
    _word_changed(project)
    assert main(asked) == 0
    assert "what edited.docx was built from" in (_said(project) or "")
