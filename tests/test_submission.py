"""The submission pack, and the pre-analysis design gate.

Everything in a submission except the covering letter is already recorded somewhere in the
project, so the tests are mostly about it not being written twice: the title page, the
CRediT statement and the declarations must come from authors.yaml and change when it does.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.build import (
    SubmissionError,
    assemble_pack,
    credit_statement,
    declarations,
    title_page,
)
from manuscript_guard.contracts import load_project
from manuscript_guard.gates import check_design
from manuscript_guard.gates.design import plan_path

AUTHORS = Path("authors.yaml")
PLAN = Path("design") / "plan.md"


def edit_yaml(path: Path, mutate) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


# ---------------------------------------------------------------- title page


def test_the_title_page_carries_what_the_manuscript_leaves_out(project: Path) -> None:
    page = title_page(load_project(project)[0])
    assert "Ada Example, PharmD, MSc" in page
    assert "Example University" in page
    assert "0000-0002-1825-0097" in page
    assert "ada.example@invalid.example" in page
    assert "Word count" in page


def test_the_title_page_declares_the_words_the_build_prints(project: Path) -> None:
    """The count the editor reads included the manuscript's front matter, which the build
    strips: the example's title page declared 573 words of main text for 557 printed."""
    from manuscript_guard.build.assemble import strip_front_matter
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.journal import printed_values
    from manuscript_guard.text.sections import measure

    printed, _title = strip_front_matter(
        (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    )
    loaded = load_project(project)[0]
    page = title_page(loaded)
    # Each value counted as the words it prints, as G4 counts it (F12).
    values = printed_values(load_namespace(loaded)[0])
    assert f"main text {measure(printed, printed=values).main_text_words}." in page
    assert measure(printed, printed=values) != measure(printed), "a value prints several words"


def test_the_title_page_declares_the_counts_g4_checks(project: Path) -> None:
    """The title page took `measure(main_text(...))` while G4 took `measured(...)`, which
    also counts a LaTeX manuscript's floats as LaTeX numbers them: a figure placed by hand
    was declared to the editor as none, and checked against the journal's limit as one."""
    from manuscript_guard.build.submission import _counts
    from manuscript_guard.gates.journal import measured

    loaded = load_project(project)[0]
    assert _counts(loaded) == measured(loaded)


def test_affiliation_superscripts_follow_the_declared_order(project: Path) -> None:
    page = title_page(load_project(project)[0])
    assert "Ada Example, PharmD, MSc^1^" in page
    assert "Blaise Sample, MD, PhD^2^" in page


def test_an_equal_contribution_group_is_marked_and_footnoted(project: Path) -> None:
    def mutate(document):
        for author in document["authors"]:
            author["equal_contribution"] = True

    edit_yaml(project / AUTHORS, mutate)
    page = title_page(load_project(project)[0])
    assert page.count("\\*") >= 3, "a mark on each author and the footnote"
    assert "contributed equally" in page


def test_the_title_page_changes_when_the_authors_do(project: Path) -> None:
    """The point of generating it is that it cannot list someone who left the paper."""
    before = title_page(load_project(project)[0])
    edit_yaml(project / AUTHORS, lambda d: d["authors"].pop())
    after = title_page(load_project(project)[0])
    assert "Blaise Sample" in before
    assert "Blaise Sample" not in after


# ---------------------------------------------------------------- CRediT and declarations


def test_credit_is_grouped_by_role_as_journals_print_it(project: Path) -> None:
    statement = credit_statement(load_project(project)[0])
    assert "**Conceptualization:** A.E." in statement
    assert "**Supervision:** B.S." in statement


def test_credit_roles_keep_the_taxonomy_order(project: Path) -> None:
    statement = credit_statement(load_project(project)[0])
    assert statement.index("Conceptualization") < statement.index("Formal analysis")
    assert statement.index("Methodology") < statement.index("Writing – original draft")


def test_missing_credit_roles_are_said_out_loud(project: Path) -> None:
    def mutate(document):
        for author in document["authors"]:
            author.pop("credit", None)

    edit_yaml(project / AUTHORS, mutate)
    assert "No CRediT roles are recorded" in credit_statement(load_project(project)[0])


def test_an_empty_competing_interest_is_not_a_declaration_of_none(project: Path) -> None:
    """The distinction journals care about, and the one an empty field destroys."""

    def mutate(document):
        document["authors"][0]["competing_interests"] = ""

    edit_yaml(project / AUTHORS, mutate)
    text = declarations(load_project(project)[0])
    assert "No declaration is recorded for: Ada Example" in text
    assert "not a declaration of none" in text


def test_funding_is_listed_per_author(project: Path) -> None:
    edit_yaml(project / AUTHORS, lambda d: d["authors"][0].update(funding=["Grant ABC/123"]))
    assert "A.E.: Grant ABC/123" in declarations(load_project(project)[0])


def test_a_project_without_authors_cannot_make_a_title_page(tmp_path: Path) -> None:
    root = tmp_path / "bare"
    (root / "manuscript").mkdir(parents=True)
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "T"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    with pytest.raises(SubmissionError, match="authors.yaml is required"):
        title_page(load_project(root)[0])


# ---------------------------------------------------------------- the pack


def test_the_pack_gathers_every_part(project: Path) -> None:
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")

    pack = assemble_pack(projekt, document)
    names = {p.name for p in pack.files}
    assert {"manuscript.docx", "title-page.md", "credit-statement.md", "declarations.md"} <= names
    assert any(n.startswith("checklist-") for n in names)
    assert any(p.suffix == ".png" for p in pack.files)


def test_the_pack_lists_each_figures_alternative_text_for_the_portal(project: Path) -> None:
    """A submission system that asks for each figure's alternative text in a box of its own
    gets it as the document carries it: each binding its display, and a figure with none
    said to have none."""
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")

    pack = assemble_pack(projekt, document)
    listed = (pack.directory / "alt-text.md").read_text(encoding="utf-8")
    assert "## forest" in listed and "Files: forest.png, forest.svg" in listed
    assert "on a log scale: 3.84 (95% CI 2.89 to 5.12)" in listed and "{{" not in listed

    sidecar = project / "figures" / "forest.guard.yaml"
    guard = yaml.safe_load(sidecar.read_text(encoding="utf-8"))
    del guard["alt"]
    sidecar.write_text(yaml.safe_dump(guard), encoding="utf-8")
    listed = (assemble_pack(projekt, document).directory / "alt-text.md").read_text("utf-8")
    assert "None: write it in figures/forest.guard.yaml under `alt:`." in listed


def test_the_manifest_records_what_was_sent(project: Path) -> None:
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")

    pack = assemble_pack(projekt, document)
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert manifest["journal"] == "demo-journal"
    assert len(manifest["files"]) == len(pack.files)
    assert all(len(entry["sha256"]) == 64 for entry in manifest["files"])
    assert len(manifest["manuscript_sha256"]) == 64


_PDF_ONLY = "Please submit a PDF as your main document."


def _takes_pdf(root: Path) -> None:
    """The example's journal takes its main document as PDF only, as Royal Society Open
    Science does."""
    edit_yaml(root / "profiles" / "journals" / "demo-journal.yaml", lambda d: (
        d.update(submission={"main_document": ["pdf"]}),
        d["quotes"].update({"submission.main_document": _PDF_ONLY})))  # fmt: skip


def test_a_pack_whose_main_document_the_journal_does_not_take_says_so(project: Path) -> None:
    """The pack offered a .docx to a journal that asks for a PDF, and said nothing: the
    profile had no field for it. Now the pack says it, the checklist carries it as an item to
    tick, and the manifest records what the main document is and what the journal takes."""
    _takes_pdf(project)
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")

    pack = assemble_pack(projekt, document)
    [said] = [note for note in pack.notes if "main document" in note]
    assert said.startswith("the journal takes its main document as PDF, and this pack's is "
                           "manuscript.docx, Word (.docx): ")  # fmt: skip
    assert "manuscript-guard submit --latex" in said and "refresh" in said
    checklist = (pack.directory / "journal-checklist.md").read_text(encoding="utf-8")
    assert "\n## The main document\n" in checklist
    assert f"- [ ] {said[0].upper()}{said[1:]}" in checklist and _PDF_ONLY in checklist
    # Round 1 of #724: under "The journal's rules that no check holds", an item G4 checks.
    # The page is what to check before sending; the rules no check holds have their own
    # heading, and the main document its own.
    assert checklist.startswith("# The journal's rules to check before sending\n")
    assert "\n## The rules no check holds\n" in checklist
    assert checklist.index("## The rules no check holds") < checklist.index("## The main")
    assert "no check holds" not in checklist[checklist.index("## The main"):]
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert manifest["main_document"] == {"file": "manuscript.docx", "formats": ["docx"],
                                         "journal_takes": ["pdf"],
                                         "as_the_journal_asks": False}  # fmt: skip


def test_a_pack_of_the_pdf_the_journal_asks_for_says_nothing_of_it(project: Path) -> None:
    """A LaTeX pack (`submit --latex`): the PDF, its source in latex/. The journal's format,
    so no note and no item; the manifest records it all the same."""
    _takes_pdf(project)
    projekt, _ = load_project(project)
    build = project / "build"
    build.mkdir(exist_ok=True)
    (build / "manuscript.pdf").write_bytes(b"%PDF-1.5 placeholder")
    (build / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")

    pack = assemble_pack(projekt, build / "manuscript.pdf", extra=[(build / "main.tex",
                                                                   "latex/main.tex")])
    assert not [note for note in pack.notes if "main document" in note]
    checklist = (pack.directory / "journal-checklist.md").read_text(encoding="utf-8")
    assert "The main document" not in checklist
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert manifest["main_document"] == {"file": "manuscript.pdf", "formats": ["pdf", "tex"],
                                         "journal_takes": ["pdf"],
                                         "as_the_journal_asks": True}  # fmt: skip


@pytest.mark.parametrize(
    ("takes", "main", "names", "latex", "advice"),
    [
        # A Markdown paper's .docx, to a journal that takes the LaTeX source.
        (["tex"], "manuscript.docx", [], False, "manuscript-guard submit --latex"),
        # A Markdown paper packed by `submit --latex`, to a journal that takes Word.
        (["docx"], "manuscript.pdf", ["latex/main.tex"], False, "without `--latex`"),
        # Word's older format: saved from Word, since no route here makes one.
        (["doc"], "manuscript.docx", [], False, "save it as Word (.doc)"),
        # A LaTeX paper, to a journal that takes Word: no route here makes one.
        (["docx", "rtf"], "manuscript.pdf", ["latex/main.tex"], True,
         "makes no Word (.docx) or RTF of a LaTeX source"),
    ],
)  # fmt: skip
def test_the_pack_says_how_to_make_the_main_document_the_journal_takes(
    takes, main, names, latex: bool, advice: str
) -> None:
    from manuscript_guard.gates.main_document import gap

    record, said = gap({"submission": {"main_document": takes}}, Path(main), names,
                       latex_manuscript=latex)  # fmt: skip
    assert record["as_the_journal_asks"] is False
    assert said is not None and advice in said


def _advice(takes: list[str], main: str, names: list[str], *, revision: bool = False) -> str:
    """What the pack says of a Markdown paper's main document `main` for a journal that
    takes `takes`, at a revision or not."""
    from manuscript_guard.gates.main_document import gap

    _record, said = gap({"submission": {"main_document": takes}}, Path(main), names,
                        latex_manuscript=False, revision=revision)  # fmt: skip
    assert said is not None
    return said


def test_a_journal_that_takes_the_latex_source_alone_is_offered_latex_alone() -> None:
    """Round 1 of #724: the .docx saved as PDF is no LaTeX source, and a journal taking only
    the source was told to send it."""
    said = _advice(["tex"], "manuscript.docx", [])
    assert "manuscript-guard submit --latex" in said and "save it as PDF" not in said


def test_word_s_other_formats_from_a_latex_pack_start_from_the_docx_route() -> None:
    """Round 1 of #724: a `--latex` pack holds no .docx to open, and the journal taking .doc
    was told to open one."""
    said = _advice(["doc"], "manuscript.pdf", ["latex/main.tex"])
    assert said.index("without `--latex`") < said.index("save it as Word (.doc)")


@pytest.mark.parametrize("revision", [False, True])
def test_the_latex_advice_at_a_revision_says_it_packs_no_marked_up_copy(revision: bool) -> None:
    """Round 1 of #724: `submit --latex` packs no marked-up copy, which a revision sends, and
    the advice to take it did not say so."""
    said = _advice(["pdf"], "manuscript.docx", [], revision=revision)
    assert ("no marked-up copy" in said) is revision


def test_a_profile_silent_on_the_main_document_has_it_recorded_and_judged_by_none(
    project: Path,
) -> None:
    manifest = _pack_manifest(project)
    assert manifest["main_document"] == {"file": "manuscript.docx", "formats": ["docx"]}


def test_a_checklist_with_no_manual_rule_still_carries_the_main_document(project: Path) -> None:
    """journal-checklist.md was written only for the `manual:` rules: a profile with none,
    whose journal takes no .docx, would have packed no item to tick."""
    _takes_pdf(project)
    edit_yaml(project / "profiles" / "journals" / "demo-journal.yaml",
              lambda d: d.pop("manual"))  # fmt: skip
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")
    checklist = (assemble_pack(projekt, document).directory / "journal-checklist.md")
    text = checklist.read_text(encoding="utf-8")
    assert "\n## The main document\n" in text and "| Checked | Rule |" not in text
    assert "no check holds" not in text
    assert "signed off" not in text.lower()


def _pack_manifest(root: Path) -> dict:
    projekt, _ = load_project(root)
    document = root / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")
    return yaml.safe_load(assemble_pack(projekt, document).manifest.read_text(encoding="utf-8"))


def test_the_manifest_says_what_made_it(project: Path) -> None:
    """The version that passed it, the dates of the guidelines it was held to, and the
    review findings a person left as they were, with why and who decided."""
    from manuscript_guard import __version__

    manifest = _pack_manifest(project)
    assert manifest["checked_with"] == f"manuscript-guard {__version__}"
    profile = yaml.safe_load(
        (project / "profiles" / "journals" / "demo-journal.yaml").read_text(encoding="utf-8")
    )
    assert manifest["journal_profile_retrieved_on"] == str(profile["retrieved_on"])
    assert [c["guideline"] for c in manifest["checklists"]] == ["DEMO-OBS"]
    dates = [c["retrieved_on"] for c in manifest["checklists"]]
    assert not {"no profile", "not stated"} & set(dates), dates
    overrides = manifest["overrides"]
    assert {(o["round"], o["finding"]) for o in overrides} == {
        (1, "r1-pe-03"), (1, "r1-bs-02"), (2, "r2-de-01")
    }  # fmt: skip
    assert all(o["reason"] and o["decided_by"] == "not recorded" for o in overrides)


def test_the_manifest_names_who_left_a_finding_as_it_was(project: Path) -> None:
    record = project / "review" / "round-2" / "desk-editor.yaml"
    edit_yaml(record, lambda d: d["findings"][0].update(overridden_by="Anne Fictional"))
    overrides = {o["finding"]: o for o in _pack_manifest(project)["overrides"]}
    assert overrides["r2-de-01"]["decided_by"] == "Anne Fictional"


def test_a_record_that_cannot_be_read_is_listed_and_the_pack_is_assembled(
    project: Path,
) -> None:
    """G11 reports the record; a pack assembled with --skip-checks despite it is assembled,
    as it was before the manifest listed the overrides (round 1 of #250)."""
    record = project / "review" / "round-1" / "biostatistician.yaml"
    record.write_text(
        record.read_text(encoding="utf-8") + "resolution: Fixed: it now says reporting\n",
        encoding="utf-8",
    )
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(projekt, document, checked=False)
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert {"round": 1, "reviewer": "biostatistician", "unreadable": "a record"} in (
        manifest["overrides"]
    )
    # Round 2 of #250: a panel that cannot be read is listed by its file, its round's
    # overrides with it.
    panel = project / "review" / "panel-2.yaml"
    panel.write_text(panel.read_text(encoding="utf-8") + "reviewers: [\n", encoding="utf-8")
    pack = assemble_pack(projekt, document, checked=False)
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert {"round": 2, "unreadable": "panel-2.yaml"} in manifest["overrides"]
    assert not [o for o in manifest["overrides"] if o.get("finding") == "r2-de-01"]


def test_an_unreadable_record_drops_the_overrides_of_the_readings_beside_it(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Review panels and their records"): a reviewer's
    plain record that cannot be read is listed as "a record", and the overrides of the
    named readings the panel lists beside it go with it. The 2026-11-09 triage planned a
    fix (F15), which will change this test."""
    from manuscript_guard.gates.review import overrides
    from manuscript_guard.record import write_review

    written = write_review(load_project(project)[0], "biostatistician", verdict="pass",
                           reading="Dr Tanaka")  # fmt: skip
    edit_yaml(written.path, lambda d: d["findings"].append(
        {"id": "t1", "severity": "minor", "finding": "Say synthetic.", "overridden": "It does."}
    ))  # fmt: skip
    # The other side: beside a record that reads, the named reading's override is listed.
    listed = [o for o in overrides(load_project(project)[0]) if o["round"] == 1]
    assert ("biostatistician [Dr Tanaka]", "t1") in [(o.get("reviewer"), o.get("finding"))
                                                     for o in listed]  # fmt: skip
    record = project / "review" / "round-1" / "biostatistician.yaml"
    record.write_text(
        record.read_text(encoding="utf-8") + "resolution: Fixed: it now says reporting\n",
        encoding="utf-8",
    )
    listed = [o for o in overrides(load_project(project)[0]) if o["round"] == 1
              and o.get("reviewer", "").startswith("biostatistician")]  # fmt: skip
    assert listed == [{"round": 1, "reviewer": "biostatistician", "unreadable": "a record"}]


def test_git_s_output_is_read_as_utf_8_whatever_the_locale(monkeypatch) -> None:
    import subprocess

    from manuscript_guard.build import submission

    asked = {}

    def run(*args, **kwargs):
        asked.update(kwargs)
        return subprocess.CompletedProcess(args, 0, stdout="0" * 40 + "\n", stderr="")

    monkeypatch.setattr(submission.subprocess, "run", run)
    assert submission._git(Path("."), "rev-parse", "HEAD") == "0" * 40 + "\n"
    assert (asked["encoding"], asked["errors"]) == ("utf-8", "replace")


def test_a_pack_outside_git_says_so(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Round 1 of #250: the assertion stood inside an `if` and said nothing where the test
    folder happened to be in a repository. Git is pointed at no repository here."""
    monkeypatch.setenv("GIT_DIR", str(project / "no-repository"))
    manifest = _pack_manifest(project)
    assert manifest["commit"].startswith("none") and manifest["tree"] == "unknown", manifest


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_manifest_records_the_commit_and_whether_the_tree_differs(project: Path) -> None:
    import subprocess

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "user.name=T", "-c",
             "user.email=t@example.org", "-c", "commit.gpgsign=false", "-C", str(project),
             *args],
            capture_output=True, text=True, check=True, timeout=60,
        ).stdout.strip()  # fmt: skip

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "a paper")
    head = git("rev-parse", "HEAD")
    manifest = _pack_manifest(project)
    assert (manifest["commit"], manifest["tree"]) == (head, "clean")
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8") + "\nOne more line.\n", encoding="utf-8")
    manifest = _pack_manifest(project)
    assert (manifest["commit"], manifest["tree"]) == (head, "1 file(s) changed or not committed")
    # Round 1 of #250: a folder git has not been given counted as one file.
    notes = project / "notes"
    notes.mkdir()
    (notes / "a.md").write_text("a\n", encoding="utf-8")
    (notes / "b.md").write_text("b\n", encoding="utf-8")
    manifest = _pack_manifest(project)
    assert (manifest["commit"], manifest["tree"]) == (head, "3 file(s) changed or not committed")


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_the_pack_holds_the_abstract_as_plain_text_with_its_numbers(project: Path) -> None:
    """For the portal's abstract box: every binding filled in with the value the build
    prints, and no Markdown."""
    from manuscript_guard.contracts import load_namespace

    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(projekt, document)
    text = (pack.directory / "abstract.txt").read_text(encoding="utf-8")
    point = load_namespace(projekt)[0]["results.ror.point"].display
    assert text.startswith("Background. Drug-induced hepatic injury")
    assert f"The reporting odds ratio was {point}" in text
    assert "{{" not in text and "**" not in text and "# " not in text
    manifest = yaml.safe_load(pack.manifest.read_text(encoding="utf-8"))
    assert "abstract.txt" in [entry["file"] for entry in manifest["files"]]


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_structured_abstract_keeps_its_headings_as_lines(project: Path) -> None:
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    main.write_text(
        text.replace("**Background.** Drug-induced", "## Background\n\nDrug-induced", 1),
        encoding="utf-8",
    )
    plain, _why = abstract_text(load_project(project)[0])
    assert plain.startswith("Background\n\nDrug-induced hepatic injury"), plain


def test_a_paper_with_no_abstract_section_gets_no_abstract_file(project: Path) -> None:
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace("# Abstract\n", "# Overview\n", 1),
        encoding="utf-8",
    )
    assert abstract_text(load_project(project)[0]) == (None, None)


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_abstract_screening_is_the_abstract_and_an_e_mail_autolink_is_refused(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The submission pack"): a heading "Abstract
    screening" is taken for the Abstract's, where "Abstracted data" is not; and an e-mail
    autolink, whose words are not its `mailto:` address, leaves the abstract out as a link
    with words of its own, where a web address's autolink is written."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    for title, found in (("Abstract screening", True), ("Abstracted data", False)):
        main.write_text(text.replace("# Abstract\n", f"# {title}\n", 1), encoding="utf-8")
        plain, why = abstract_text(load_project(project)[0])
        assert (plain is not None and plain.startswith("Background. Drug-induced")) is found
        assert why is None
    for link, written in (("<ada.example@invalid.example>", False),
                          ("<https://example.org/data>", True)):  # fmt: skip
        main.write_text(text.replace("cannot establish risk.",
                                     f"cannot establish risk. Write to {link}.", 1),
                        encoding="utf-8")  # fmt: skip
        plain, why = abstract_text(load_project(project)[0])
        if written:
            assert why is None and "Write to https://example.org/data." in plain, plain
        else:
            assert plain is None and why == (
                "abstract.txt is not written: the abstract holds what the build formats and "
                "plain text cannot (a citation, a footnote, maths, code, an image, a table, a "
                "figure, a link with words of its own, or a block other than a paragraph or a "
                "heading); copy it from the document"), why
            # The link is refused for its words, which are not its `mailto:` address.
            from manuscript_guard.build.submission import _plain

            link = {"t": "Link", "c": [["", [], []], [{"t": "Str", "c": "a@b.example"}],
                                       ["mailto:a@b.example", ""]]}  # fmt: skip
            assert not _plain(link)
            link["c"][2][0] = "a@b.example"
            assert _plain(link)


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize(
    "added",
    ["as reported [@fictionalHepaticCohort2021].", "as @fictionalHepaticCohort2021 found.",
     "as noted.[^a]\n\n[^a]: A note.", "as {{table.baseline}} shows.",
     # round 2 of #259: a braced key, an inline note, an image
     "as reported [@{10.1000/xyz}].", "as noted.^[A note.]", "\n\n![Flow](figures/flow.png)",
     # round 3: a link with words of its own, a block that is no paragraph
     "as [the trial](https://example.org) says.", "\n\n::: {.keywords}\nKeywords: x\n:::",
     # round 4: words struck out
     "as ~~not~~ shown.",
     # round 5: a power or a unit, which written flat is another number
     "At 10^0.5^ times.", "As x^*2*^.",
     # round 6: a superscript of letters is a power, not a label
     "A 2^k^ factorial design.", "As e^x^ grows."],
)  # fmt: skip
def test_an_abstract_the_build_formats_and_plain_text_cannot_is_left_out(
    project: Path, added: str
) -> None:
    """Round 1 of #259: a citation came out as the bare key, or in another style than the
    document's, and a footnote as its marker. Left out, and said."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "cannot establish risk.", f"cannot establish risk, {added}", 1
        ),
        encoding="utf-8",
    )
    plain, why = abstract_text(load_project(project)[0])
    assert plain is None and "abstract.txt is not written" in why


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_sub_or_superscript_is_written_as_the_plain_writer_can(project: Path) -> None:
    """Round 4 of #259: `C~max~` came out as `C_(max)`. Digits keep their Unicode form;
    letters are written as they are."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "cannot establish risk.",
            "cannot establish risk. C~max~ in the 2^nd^ H~2~O at 10^\N{MINUS SIGN}3^ mg.",
            1,
        ),
        encoding="utf-8",
    )
    plain, why = abstract_text(load_project(project)[0])
    assert why is None and (
        "Cmax in the 2nd H\N{SUBSCRIPT TWO}O at "
        "10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE} mg." in plain
    ), plain


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_footnote_defined_at_the_end_of_the_text_is_still_a_footnote(project: Path) -> None:
    """Round 3 of #259: read alone, the abstract's `[^a]` had no definition, was no
    footnote to pandoc, and was written as the literal marker."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8").replace("cannot establish risk.", "risk.[^a]", 1)
    main.write_text(text + "\n\n[^a]: A note.\n", encoding="utf-8")
    plain, why = abstract_text(load_project(project)[0])
    assert plain is None and "footnote" in why


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize("joined", ["\N{REVERSE SOLIDUS}\nKeywords: x", "  \nKeywords: x"])
def test_a_keywords_label_inside_a_paragraph_leaves_the_abstract_out(
    project: Path, joined: str
) -> None:
    """Round 3 of #259: a label after a hard break is in the paragraph above it, so no
    block opens with it; the abstract is left out rather than written with it."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace("establish risk.", f"establish risk.{joined}", 1),
        encoding="utf-8",
    )
    plain, why = abstract_text(load_project(project)[0])
    assert plain is None and "keywords label" in why


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize(
    "keywords",
    ["## Keywords\n\nhepatotoxicity", "**Keywords:** hepatotoxicity",
     "*Keywords*: hepatotoxicity", "Key words: hepatotoxicity",
     "**Keywords: hepatotoxicity**"],
)  # fmt: skip
def test_the_abstract_s_keywords_are_not_its_text(project: Path, keywords: str) -> None:
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "cannot establish risk.\n", f"cannot establish risk.\n\n{keywords}\n", 1
        ),
        encoding="utf-8",
    )
    plain, _why = abstract_text(load_project(project)[0])
    assert "hepatotoxicity" not in plain and plain.rstrip().endswith("cannot establish risk.")


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize(
    "keywords",
    ["**Keywords** hepatotoxicity", "**Keywords.** hepatotoxicity",
     "**Key words**. hepatotoxicity"],
)  # fmt: skip
def test_the_keywords_label_in_bold_with_no_colon_is_not_the_abstract(
    project: Path, keywords: str
) -> None:
    """Known gaps, the submission pack: `**Keywords**` with no colon, written as the
    abstract's own labels are, went into `abstract.txt`."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "cannot establish risk.\n", f"cannot establish risk.\n\n{keywords}\n", 1
        ),
        encoding="utf-8",
    )
    plain, why = abstract_text(load_project(project)[0])
    assert why is None and "hepatotoxicity" not in plain, (plain, why)
    assert plain.rstrip().endswith("cannot establish risk.")


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize(
    ("opened", "closed"), [("::: {.abstract}\n", ":::\n"), ("<div>\n", "</div>\n")]
)
def test_an_abstract_heading_inside_a_div_is_found(
    project: Path, opened: str, closed: str
) -> None:
    """Known gaps, the submission pack: the heading was looked for among the text's own
    blocks, so one inside a Div was not found and the abstract was left out, unsaid."""
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8").replace("# Abstract\n", f"{opened}# Abstract\n", 1)
    text = text.replace("# Introduction\n", f"{closed}\n# Introduction\n", 1)
    main.write_text(text, encoding="utf-8")
    plain, why = abstract_text(load_project(project)[0])
    assert why is None and plain.startswith("Background. Drug-induced"), (plain, why)
    assert "Introduction" not in plain


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_an_abstract_the_gates_read_and_pandoc_does_not_is_said(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the gates read an Abstract section and no heading pandoc reads names it, the
    abstract was left out without a word."""
    from manuscript_guard.build import submission

    monkeypatch.setattr(submission, "_abstract_blocks", lambda blocks: None)
    plain, why = submission.abstract_text(load_project(project)[0])
    assert plain is None and "abstract.txt is not written" in why and "pandoc" in why


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize(
    "added",
    [
        # round 2 of #259: the word in a sentence, not the label that opens the keywords
        "We searched using\nkeywords for liver injury; 412 reports.",
        "\n\nKey words in titles were screened in 412 reports.",
        # an @ that is no citation
        "Write to jane@example.org about the 412 reports.",
        "<!-- ask @smith --> The 412 reports.",
        # round 3: an emphasised word that opens a sentence, a binding inside a comment
        "\n\n*Key words* in titles were screened in 412 reports.",
        "<!-- move {{table.baseline}} here? --> The 412 reports.",
    ],
)
def test_an_abstract_that_only_mentions_keywords_or_an_at_sign_is_written_whole(
    project: Path, added: str
) -> None:
    from manuscript_guard.build.submission import abstract_text

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "cannot establish risk.", f"cannot establish risk. {added}", 1
        ),
        encoding="utf-8",
    )
    plain, why = abstract_text(load_project(project)[0])
    assert why is None and "412" in plain, (plain, why)


def test_the_pack_offers_a_checklist_a_journal_can_read(project: Path) -> None:
    """What the pack sent in answer to "attach your completed STROBE checklist" was YAML.

    An editor wants the items and where each is addressed. The YAML stays — it is the record,
    and it diffs — but a table goes beside it, generated so it cannot drift from the file the
    gate checks.
    """
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 placeholder")

    pack = assemble_pack(projekt, document)
    table = next(p for p in pack.files if p.name == "checklist-DEMO-OBS.md")
    text = table.read_text(encoding="utf-8")
    assert "| Item | Recommendation | Addressed in | Not applicable because |" in text
    assert '| Abstract: "' in text, text  # the heading, then the sentence it quotes
    assert any(p.name == "checklist-DEMO-OBS.yaml" for p in pack.files), "the record is still sent"


def test_an_unanswered_checklist_item_still_appears_in_the_table(project: Path) -> None:
    """The item text comes from the published guideline, not from the completion — so an item
    nobody answered shows with the answer blank rather than vanishing from what a journal
    receives, which is the difference between an incomplete checklist and a shorter one."""
    from manuscript_guard.build.submission import checklist_table

    completion = project / "reporting" / "DEMO-OBS.yaml"
    document = yaml.safe_load(completion.read_text(encoding="utf-8"))
    dropped = document["items"].pop()["id"]
    completion.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    projekt, _ = load_project(project)
    rows = checklist_table(projekt, completion).splitlines()
    assert any(row.startswith(f"| {dropped} |") for row in rows), rows[-4:]


def test_the_table_quotes_the_sentence_each_item_is_addressed_by(project: Path) -> None:
    """An item's `quote` (G5, #651) is printed beside its heading, each binding filled in as
    the build prints it: an editor reads the words, not `{{results.x}}`. An item with no
    quote keeps its heading alone."""
    from manuscript_guard.build.submission import checklist_table
    from manuscript_guard.gates.revision import displays

    completion = project / "reporting" / "DEMO-OBS.yaml"
    document = yaml.safe_load(completion.read_text(encoding="utf-8"))
    bound = next(item for item in document["items"] if "{{" in str(item.get("quote") or ""))
    plain = next(item for item in document["items"] if item.get("quote") and item is not bound)
    plain.pop("quote")
    completion.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    projekt, _ = load_project(project)
    rows = {row.split(" | ")[0].lstrip("| "): row for row in
            checklist_table(projekt, completion).splitlines() if row.startswith("| ")}
    printed = " ".join(bound["quote"].split())
    for ref, display in displays(projekt).items():
        printed = printed.replace("{{" + ref + "}}", display)
    assert f'{bound["where"]}: "{printed}"' in rows[str(bound["id"])]
    assert "{{" not in rows[str(bound["id"])]
    assert f'| {plain["where"]} |' in rows[str(plain["id"])]


def test_a_scale_is_not_sent_as_a_completed_reporting_checklist(project: Path) -> None:
    """An appraisal scale and a reporting checklist are different claims, and what a journal
    reads is the file name and the heading. Presented as a checklist, SANRA arrived headed
    "SANRA checklist" with its scoring anchors in a column called "Recommendation"."""
    from manuscript_guard.build.submission import assemble_pack, checklist_table

    profile = project / "profiles" / "reporting" / "DEMO-OBS.yaml"
    published = yaml.safe_load(profile.read_text(encoding="utf-8"))
    published["kind"] = "scale"
    published["long_name"] = "Demonstration Observational Appraisal Scale"
    published["applies_to"] = "Demonstrations; an appraisal scale, not a reporting guideline"
    first = published["items"][0]
    first["clarification"] = "(e.g., a clarifying line, as a scale prints one)"
    first["options"] = [
        {"score": "0", "statement": "Not done."},
        {"score": "2", "statement": "Done."},
    ]
    profile.write_text(yaml.safe_dump(published, sort_keys=False), encoding="utf-8")

    projekt, _ = load_project(project)
    completion = project / "reporting" / "DEMO-OBS.yaml"
    text = checklist_table(projekt, completion)

    assert text.startswith("# DEMO-OBS, completed appraisal scale")
    assert "| Item | Scoring options | Addressed in | Not applicable because |" in text
    assert "Recommendation" not in text
    assert "not a reporting guideline" in text
    assert "the scoring is the reader's to do" in text
    # The options as the form prints them: statement first, score after.
    assert "Not done. (0); Done. (2)" in text
    assert "(e.g., a clarifying line, as a scale prints one)" in text

    # The fixture copies the example without a build, so a pack test writes the document it
    # packs, as the others here do. Guarded on its existence instead, this block ran never and
    # the file names were held by nothing.
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04 a placeholder document, as the other pack tests use")
    pack = assemble_pack(projekt, document)
    names = [p.name for p in pack.files]
    assert "scale-DEMO-OBS.md" in names, names
    assert "scale-DEMO-OBS.yaml" in names, names
    assert not any(name.startswith("checklist-DEMO-OBS") for name in names), names

    # An answer to an item the published instrument does not have is labelled for what the
    # instrument is: inside a scale's table, "not in the published checklist" named the wrong
    # thing, and nothing held either label.
    answers = yaml.safe_load((project / "reporting" / "DEMO-OBS.yaml").read_text(encoding="utf-8"))
    answers["items"].append({"id": "not-an-item", "where": "Methods"})
    (project / "reporting" / "DEMO-OBS.yaml").write_text(
        yaml.safe_dump(answers, sort_keys=False), encoding="utf-8"
    )
    assert "*not in the published scale*" in checklist_table(projekt, completion)


def test_a_pipe_in_an_item_does_not_break_the_table(project: Path) -> None:
    """A pipe inside a cell ends the cell, and reporting checklists contain "and/or" lists."""
    from manuscript_guard.build.submission import checklist_table

    completion = project / "reporting" / "DEMO-OBS.yaml"
    document = yaml.safe_load(completion.read_text(encoding="utf-8"))
    document["items"][0]["where"] = "Methods | Statistical analysis"
    completion.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    projekt, _ = load_project(project)
    row = next(
        line
        for line in checklist_table(projekt, completion).splitlines()
        if "Statistical analysis" in line
    )
    assert "\\|" in row
    assert len(re.findall(r"(?<!\\)\|", row)) == 5, row


def test_reassembling_clears_the_previous_pack(project: Path) -> None:
    """A stale file left in the directory is a file that gets sent by mistake."""
    projekt, _ = load_project(project)
    document = project / "build" / "manuscript.docx"
    document.parent.mkdir(parents=True, exist_ok=True)
    document.write_bytes(b"PK\x03\x04")

    pack = assemble_pack(projekt, document)
    stray = pack.directory / "old-version.docx"
    stray.write_bytes(b"PK\x03\x04 stale")
    assemble_pack(projekt, document)
    assert not stray.exists()


# ---------------------------------------------------------------- the design gate


def test_a_complete_plan_is_recognised(project: Path) -> None:
    report = check_design(load_project(project)[0])
    assert report.ok
    assert report.counts["design_sections"] == report.counts["design_expected"]
    assert "plan-complete" in codes(report)


def test_analysis_without_a_plan_warns_but_never_blocks(project: Path) -> None:
    """Warning by decision: blocking exploratory work is a gate that gets bypassed."""
    shutil.rmtree(project / "design")
    report = check_design(load_project(project)[0])
    assert "no-analysis-plan" in codes(report)
    assert report.ok, "the design gate never fails a build"


def test_a_missing_section_is_named(project: Path) -> None:
    path = plan_path(load_project(project)[0])
    text = path.read_text(encoding="utf-8").replace("## Deviations from the plan", "## Notes")
    path.write_text(text, encoding="utf-8")
    report = check_design(load_project(project)[0])
    assert "plan-section-missing" in codes(report)
    assert any("deviations" in f.message for f in report.findings)


@pytest.mark.parametrize("filler", ["", "TBD", "n/a", "   ", "TODO"])
def test_a_heading_with_nothing_under_it_is_not_a_section(project: Path, filler: str) -> None:
    path = plan_path(load_project(project)[0])
    text = path.read_text(encoding="utf-8")
    head = text.index("## Deviations from the plan")
    path.write_text(text[:head] + f"## Deviations from the plan\n\n{filler}\n", encoding="utf-8")
    report = check_design(load_project(project)[0])
    assert "plan-section-empty" in codes(report)


def test_a_project_with_no_analysis_and_no_plan_is_quiet(tmp_path: Path) -> None:
    root = tmp_path / "empty"
    (root / "manuscript").mkdir(parents=True)
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "T"\nenglish_variant: en-GB\n', encoding="utf-8"
    )
    report = check_design(load_project(root)[0])
    assert report.ok
    assert not report.findings


def _replace_section(project: Path, heading: str, replacement: str) -> Path:
    """Swap one `## heading` section of the example plan, body and all, for `replacement`."""
    path = plan_path(load_project(project)[0])
    text = path.read_text(encoding="utf-8")
    start = text.index(f"## {heading}\n")
    end = text.index("\n## ", start + 1) + 1
    path.write_text(text[:start] + replacement + text[end:], encoding="utf-8")
    return path


def test_a_section_whose_content_is_in_subsections_is_not_empty(project: Path) -> None:
    """A section's body stopped at the next heading of any level, so a Population written
    entirely under `### Inclusion` and `### Exclusion` was "a heading with nothing under it"."""
    _replace_section(
        project,
        "Population and data source",
        "## Population and data source\n\n### Inclusion\n\nEvery report in the database.\n\n"
        "### Exclusion\n\nNone.\n\n",
    )
    report = check_design(load_project(project)[0])
    assert "plan-section-empty" not in codes(report)
    assert "plan-complete" in codes(report)


def test_a_subsection_titled_only_by_its_attribute_block_still_counts(project: Path) -> None:
    """Once a title lost its attribute block, `### {#inclusion}` had the empty title the
    plan's preamble has, and was dropped with it: the Population written under it was "a
    heading with nothing under it"."""
    _replace_section(
        project,
        "Population and data source",
        "## Population and data source\n\n### {#inclusion}\n\nAdults aged 18 or over.\n\n",
    )
    report = check_design(load_project(project)[0])
    assert "plan-section-empty" not in codes(report), [f.message for f in report.findings]


def test_a_section_with_only_empty_subsections_is_still_empty(project: Path) -> None:
    _replace_section(
        project,
        "Population and data source",
        "## Population and data source\n\n### Inclusion\n\nTBD\n\n### Exclusion\n\n",
    )
    report = check_design(load_project(project)[0])
    assert any(
        f.code == "plan-section-empty" and "population" in f.message for f in report.findings
    )


def test_the_plans_own_title_does_not_answer_for_its_analysis(project: Path) -> None:
    """`# Analysis plan` matched the "analysis" requirement, so an empty `## Analysis` —
    exactly what `init` scaffolds — was never reported."""
    _replace_section(project, "Analysis", "## Analysis\n\n")
    report = check_design(load_project(project)[0])
    assert any(
        f.code == "plan-section-empty" and "analysis section" in f.message
        for f in report.findings
    ), [f.message for f in report.findings]


def test_the_plans_own_title_does_not_stand_in_for_a_missing_analysis(project: Path) -> None:
    _replace_section(project, "Analysis", "")
    report = check_design(load_project(project)[0])
    assert any(
        f.code == "plan-section-missing" and f.message.endswith("about analysis")
        for f in report.findings
    ), [f.message for f in report.findings]


def test_a_plan_that_is_only_its_title_has_no_analysis(project: Path) -> None:
    """With nothing under it but prose, `# Analysis plan` still answered for "analysis"."""
    path = plan_path(load_project(project)[0])
    path.write_text("# Analysis plan\n\nWe will fit a model, and decide the rest later.\n", "utf-8")
    report = check_design(load_project(project)[0])
    missing = {f.message for f in report.findings if f.code == "plan-section-missing"}
    assert "the plan says nothing about analysis" in missing
    assert len(missing) == 7


def test_a_freshly_scaffolded_plan_reports_its_analysis_as_empty(tmp_path: Path) -> None:
    from manuscript_guard.scaffold import init_project

    root = tmp_path / "fresh"
    init_project(root, title="T")
    report = check_design(load_project(root)[0])
    empty = {f.message for f in report.findings if f.code == "plan-section-empty"}
    assert "the plan's analysis section is a heading with nothing under it" in empty


def test_a_plan_that_is_not_utf8_warns_and_is_still_read(project: Path) -> None:
    """Saved from an editor in Windows-1252, the plan crashed G12 — and a crashed gate is
    `gate-errored`, a failure at every stage, from a gate that is meant never to block."""
    path = plan_path(load_project(project)[0])
    text = path.read_text(encoding="utf-8").replace("Agreed", "Agrééd")
    path.write_bytes(text.encode("cp1252", errors="replace"))
    report = check_design(load_project(project)[0])
    assert report.ok
    assert "plan-not-utf8" in codes(report)
    assert report.counts["design_sections"] == report.counts["design_expected"]


def test_a_plan_with_a_byte_order_mark_is_read(project: Path) -> None:
    """Notepad's UTF-8 puts U+FEFF before the first `#`, which then starts no heading."""
    path = plan_path(load_project(project)[0])
    path.write_text("﻿" + path.read_text(encoding="utf-8"), encoding="utf-8")
    report = check_design(load_project(project)[0])
    assert "plan-complete" in codes(report)
    assert "plan-not-utf8" not in codes(report)


def test_a_plan_that_is_not_utf8_does_not_fail_check(project: Path) -> None:
    from manuscript_guard.running import run_all

    path = plan_path(load_project(project)[0])
    text = path.read_text(encoding="utf-8").replace("Agreed", "Agréed")
    path.write_bytes(text.encode("cp1252"))
    report, _project, _stage, _deferred = run_all(project, stage="design")
    assert "gate-errored" not in {f.code for f in report.findings}


def test_a_crlf_plan_with_underlined_headings_is_read(project: Path) -> None:
    """Decoding the bytes by hand kept the carriage returns, and a setext underline followed
    by one is not an underline: every section was reported missing."""
    path = plan_path(load_project(project)[0])
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            title = line[3:]
            lines += [title, "-" * len(title)]
        elif line.startswith("# "):
            lines += [line[2:], "=" * len(line[2:])]
        else:
            lines.append(line)
    path.write_bytes("\r\n".join(lines).encode("utf-8"))
    report = check_design(load_project(project)[0])
    assert "plan-complete" in codes(report), [f.message for f in report.findings]
