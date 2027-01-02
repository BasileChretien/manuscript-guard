"""G4 against a journal profile's boxes, graphical abstract and sharing policy
(`gates/journal_boxes.py`, `text/boxes.py`): the boxes the journal prints beside the abstract
are in the main text and within its limits, a warning until submission and a failure there
where the box is required; G8 reads a box's numbers as a summary's; and each new rule of the
profile is quoted like every other."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts._schema import validate
from manuscript_guard.findings import FAIL, INFO, WARN
from manuscript_guard.gates import check_boxes, check_journal, check_reported
from manuscript_guard.gates.journal_quotes import rules_of
from manuscript_guard.gates.reported import Walk
from manuscript_guard.policy import BINDS_AT, DRAFTING, SUBMISSION
from manuscript_guard.text.boxes import box_rules, markdown_boxes, markdown_items

PROFILE = Path("profiles") / "journals" / "demo-journal.yaml"
MAIN = Path("manuscript") / "main.md"
CODES = ("box-missing", "box-items", "box-item-long", "box-over-limit", "box-headings-missing")

HIGHLIGHTS = {"id": "highlights", "heading": "^highlights$", "required": True, "items_min": 3,
              "items_max": 5, "item_max_chars": 85}  # fmt: skip
KEY_POINTS = {"id": "key-points", "heading": "^key points$", "max_words": 40,
              "headings": ["Question", "Findings", "Meaning"]}  # fmt: skip
WRITTEN = (
    "# Highlights\n\n- Reports of hepatic injury were disproportionate.\n"
    "- The odds ratio was {{results.ror.point}}.\n- Disproportionality is not incidence.\n\n"
    "# Key points\n\n**Question** Is hepatic injury reported more often?\n\n"
    "**Findings** Reports were disproportionate.\n\n**Meaning** A signal, not a risk.\n\n"
)


def _asks(root: Path, **blocks) -> None:
    path = root / PROFILE
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document.update(blocks)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _write(root: Path, boxes: str, *, into: Path = MAIN) -> None:
    path = root / into
    text = path.read_text(encoding="utf-8")
    if into == MAIN:
        text = text.replace("# Abstract\n", boxes + "# Abstract\n", 1)
    else:
        text = text + "\n\n" + boxes
    path.write_text(text, encoding="utf-8")


def _found(root: Path, stage: str = DRAFTING) -> list[tuple[str, str, str]]:
    project, _ = load_project(root)
    namespace = load_namespace(project)[0]
    report = check_boxes(project, namespace, stage)
    return [(f.code, f.severity, f.message) for f in report.findings]


def _codes(root: Path, stage: str = DRAFTING) -> dict[str, str]:
    return {code: severity for code, severity, _message in _found(root, stage)}


# ------------------------------------------------------------------------------ the profile


def test_the_new_blocks_are_a_valid_profile_and_each_rule_is_keyed_for_its_quote() -> None:
    document = {
        "schema": "manuscript-guard/journal/1", "name": "J", "source_url": "u",
        "retrieved_on": "2026-10-28",
        "graphical_abstract": {"required": True, "width_px": 1328, "height_px": 531,
                               "formats": ["tiff", "png"], "aspect_ratio": "2.5:1"},
        "boxes": [HIGHLIGHTS, KEY_POINTS],
        "sharing": {"source_url": "https://example.invalid/sharing", "retrieved_on": "2026-10-28",
                    "accepted": {"where": ["institutional-repository"], "embargo_months": 12}},
    }  # fmt: skip
    assert validate(document, "journal", Path("j.yaml")).ok
    rules = rules_of(document)
    assert {"graphical_abstract.required", "graphical_abstract.width_px", "boxes.highlights",
            "boxes.key-points", "sharing.accepted"} <= set(rules)  # fmt: skip
    # Where the policy was read, and when, are no rules of the page.
    assert "sharing.source_url" not in rules and "sharing.retrieved_on" not in rules


@pytest.mark.parametrize(
    "bad",
    [
        {"boxes": [{"id": "Highlights", "heading": "x"}]},
        {"boxes": [{"id": "highlights"}]},
        {"boxes": [{"id": "highlights", "heading": "x", "colour": "blue"}]},
        {"graphical_abstract": {"aspect_ratio": "wide"}},
        {"sharing": {"published": {"where": ["anywhere"]}}},
    ],
)
def test_a_box_or_a_policy_in_the_wrong_shape_is_refused(bad: dict) -> None:
    document = {"schema": "manuscript-guard/journal/1", "name": "J", "source_url": "u",
                "retrieved_on": "2026-10-28", **bad}  # fmt: skip
    assert not validate(document, "journal", Path("j.yaml")).ok


def test_a_box_with_no_quote_is_named_among_the_unquoted_rules(project: Path) -> None:
    _asks(project, boxes=[HIGHLIGHTS], sharing={"published": {"where": ["personal-site"]}})
    report = check_journal(load_project(project)[0])
    said = next(f.message for f in report.findings if f.code == "journal-rule-unquoted")
    assert "boxes.highlights" in said and "sharing.published" in said


def test_a_box_s_quote_is_held_to_the_stored_page(project: Path) -> None:
    profile = yaml.safe_load((project / PROFILE).read_text(encoding="utf-8"))
    quotes = {**profile["quotes"], "boxes.highlights": "Give three to five highlights."}
    _asks(project, boxes=[HIGHLIGHTS], quotes=quotes)
    report = check_journal(load_project(project)[0])
    assert [f.message for f in report.failures if f.code == "journal-quote-not-on-page"] == [
        'the quote for boxes.highlights is not on the stored page: "Give three to five '
        'highlights."'
    ]


# ------------------------------------------------------------------------------- the boxes


def test_boxes_written_as_the_journal_asks_pass_at_submission(project: Path) -> None:
    _asks(project, boxes=[HIGHLIGHTS, KEY_POINTS])
    _write(project, WRITTEN)
    assert _found(project, SUBMISSION) == []


@pytest.mark.parametrize(
    ("required", "stage", "severity"),
    [(True, DRAFTING, WARN), (True, SUBMISSION, FAIL), (False, SUBMISSION, WARN)],
)
def test_a_missing_box_warns_until_submission_and_fails_there_where_required(
    project: Path, required: bool, stage: str, severity: str
) -> None:
    _asks(project, boxes=[{**HIGHLIGHTS, "required": required}])
    assert _codes(project, stage) == {"box-missing": severity}


def test_a_box_in_the_supplement_is_not_the_box(project: Path) -> None:
    _asks(project, boxes=[HIGHLIGHTS])
    _write(project, WRITTEN, into=Path("manuscript") / "supplementary" / "S1_code_lists.md")
    project_, _ = load_project(project)
    report = check_boxes(project_, load_namespace(project_)[0], SUBMISSION)
    [finding] = report.findings
    assert (finding.code, finding.severity) == ("box-missing", FAIL)
    assert "manuscript/supplementary/S1_code_lists.md" in finding.hint


@pytest.mark.parametrize(
    ("written", "codes"),
    [
        # Two items, of three to five.
        ("# Highlights\n\n- One.\n- Two.\n\n", {"box-items"}),
        # Six.
        ("# Highlights\n\n" + "".join(f"- Item {n}.\n" for n in range(6)) + "\n", {"box-items"}),
        # An item hidden in a comment is no item: two, as printed.
        ("# Highlights\n\n- One.\n- Two.\n<!--\n- Three.\n-->\n\n", {"box-items"}),
        # An item of 86 characters.
        ("# Highlights\n\n- One.\n- Two.\n- " + "x" * 85 + ".\n\n", {"box-item-long"}),
        # Paragraphs where there is no list: three, each an item.
        ("# Highlights\n\nOne.\n\nTwo.\n\nThree.\n\n", set()),
    ],
)
def test_a_box_s_items_are_counted_and_measured_as_printed(
    project: Path, written: str, codes: set[str]
) -> None:
    _asks(project, boxes=[HIGHLIGHTS])
    _write(project, written)
    assert set(_codes(project, SUBMISSION)) == codes
    assert set(_codes(project, DRAFTING).values()) <= {WARN}


def test_a_binding_in_an_item_is_measured_as_its_display(project: Path) -> None:
    """`{{results.ror.point}}` is 21 characters as written and its display far fewer: an
    item measured as written failed a highlight the journal takes."""
    _asks(project, boxes=[{**HIGHLIGHTS, "item_max_chars": 30}])
    _write(project, "# Highlights\n\n- One.\n- Two.\n- The ROR was {{results.ror.point}}.\n\n")
    assert _codes(project, SUBMISSION) == {}
    _write(project, "# Highlights\n\n- One.\n- Two.\n- The reporting odds ratio was "
                    "{{results.ror.point}}.\n\n")  # fmt: skip
    [(code, _severity, message)] = _found(project, SUBMISSION)
    assert code == "box-item-long" and "The reporting odds ratio was 3." in message


def test_a_box_over_its_words_and_without_its_headings_is_reported(project: Path) -> None:
    _asks(project, boxes=[{**KEY_POINTS, "max_words": 10}])
    _write(project, "# Key points\n\n**Question** Is hepatic injury reported more often than "
                    "expected with this drug?\n\n**Findings** Yes.\n\n")  # fmt: skip
    assert _codes(project) == {"box-over-limit": WARN, "box-headings-missing": WARN}
    said = dict((code, message) for code, _s, message in _found(project))
    assert said["box-headings-missing"] == "the box key-points is missing: Meaning"


def test_a_box_heading_that_is_no_pattern_fails_and_the_rest_are_read(project: Path) -> None:
    _asks(project, boxes=[{"id": "highlights", "heading": "(unclosed"}, KEY_POINTS])
    _write(project, WRITTEN)
    assert _codes(project) == {"box-heading-invalid": FAIL}


def test_a_box_s_words_are_left_out_of_the_main_text_s_count_unless_the_limit_counts_them(
    project: Path,
) -> None:
    """A box the profile declares is left out of the main text's count, and the finding that
    gives the count names it; where the profile says the journal's limit counts the boxes
    (`limits.main_text_includes`), its words are counted, and can put the main text over the
    limit (Drug_Japan D40: until then a box's words always counted)."""
    _asks(project, boxes=[HIGHLIGHTS])
    before = check_journal(load_project(project)[0]).counts["main_text_words"]
    profile = yaml.safe_load((project / PROFILE).read_text(encoding="utf-8"))
    _asks(project, limits={**profile["limits"], "main_text_words": before})
    _write(project, "# Highlights\n\n- One two three.\n- Four.\n- Five.\n\n")
    report = check_journal(load_project(project)[0])
    assert report.counts["main_text_words"] == before
    assert "over-journal-limit" not in {f.code for f in report.failures}
    [near] = [f for f in report.findings if f.code == "near-journal-limit"
              and f.message.startswith("main text: ")]  # fmt: skip
    assert "leaving out the Highlights (6) and 3 statements (" in near.message, near.message
    _asks(project, limits={**profile["limits"], "main_text_words": before,
                           "main_text_includes": ["boxes"]})  # fmt: skip
    report = check_journal(load_project(project)[0])
    # The heading's word and the items' five.
    assert report.counts["main_text_words"] == before + 6
    assert "over-journal-limit" in {f.code for f in report.failures}


def test_a_box_whose_heading_and_items_are_in_two_files_is_a_box_of_no_items(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): a box is read in one file, so a heading at the
    end of one file over its items in the next is a box of no items; in one file it is read
    whole."""
    _asks(project, boxes=[HIGHLIGHTS])
    main = project / MAIN
    text = main.read_text(encoding="utf-8")
    items = "- One.\n- Two.\n- Three.\n"
    main.write_text(text + "\n# Highlights\n", encoding="utf-8")
    (project / "manuscript" / "zz_highlights.md").write_text(items, encoding="utf-8")
    assert [(code, message) for code, _severity, message in _found(project, SUBMISSION)] == [
        ("box-items", "the box highlights has 0 item(s); the journal asks for 3 to 5")]
    (project / "manuscript" / "zz_highlights.md").unlink()
    main.write_text(text + "\n# Highlights\n\n" + items, encoding="utf-8")
    assert _found(project, SUBMISSION) == []


def test_without_boxes_or_a_profile_nothing_is_said(project: Path) -> None:
    _write(project, WRITTEN)
    assert _found(project, SUBMISSION) == []


def test_no_sharing_block_refuses_nothing(project: Path) -> None:
    """Decided 2026-10-28: with no `sharing:` block a link to the DOI may be shared and
    nothing uploaded, which is the communicate commands' to hold. G4 says nothing of it."""
    report = check_journal(load_project(project)[0])
    assert not [f for f in report.findings if "sharing" in f.message]


# ------------------------------------------------------------------- graphical abstract


def test_a_required_graphical_abstract_is_noted_until_its_folder_exists(project: Path) -> None:
    _asks(project, graphical_abstract={"required": True})
    assert _codes(project, SUBMISSION) == {"graphical-abstract-missing": INFO}
    (project / "communication" / "graphical-abstract").mkdir(parents=True)
    assert _codes(project, SUBMISSION) == {}
    _asks(project, graphical_abstract={"required": False})
    (project / "communication" / "graphical-abstract").rmdir()
    assert _codes(project, SUBMISSION) == {}


# ------------------------------------------------------------------------------- LaTeX


def _latex(root: Path, body: str) -> None:
    folder = root / "manuscript"
    for path in folder.rglob("*.md"):
        path.unlink()
    (folder / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n" + body + "\\section{Introduction}\nx\n"
        "\\section{Results}\nThe ROR was \\mg{results.ror.point}.\n\\end{document}\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("body", "codes"),
    [
        ("\\begin{highlights}\n\\item One.\n\\item Two.\n\\item Three.\n\\end{highlights}\n", {}),
        ("\\begin{highlights}\n\\item One.\n\\item Two.\n% \\item Three.\n\\end{highlights}\n",
         {"box-items": FAIL}),
        ("\\section*{Highlights}\n\\begin{itemize}\n\\item One.\n\\item Two.\n\\item Three.\n"
         "\\end{itemize}\n", {}),
        ("\\section*{Highlights}\n\\begin{itemize}\n\\item One.\n\\item " + "x" * 90 + "\n"
         "\\item Three.\n\\end{itemize}\n", {"box-item-long": FAIL}),
        ("% \\begin{highlights}\n% \\item One.\n% \\end{highlights}\n", {"box-missing": FAIL}),
    ],
)  # fmt: skip
def test_a_latex_box_is_read_in_its_environment_or_under_its_heading(
    project: Path, body: str, codes: dict
) -> None:
    _asks(project, boxes=[HIGHLIGHTS])
    _latex(project, body)
    assert _codes(project, SUBMISSION) == codes


@pytest.mark.parametrize(
    "body",
    ["\\begin{highlights}\n\\item One.\n\\item Two.\n\\item Three.\n\\end{highlights}\n",
     "\\section*{Highlights}\n\\begin{itemize}\n\\item One.\n\\item Two.\n\\item Three.\n"
     "\\end{itemize}\n"],
)  # fmt: skip
def test_a_package_the_preamble_writes_hides_no_latex_box(project: Path, body: str) -> None:
    """Round 2 of #1083: a package written in the preamble by `filecontents` ends in
    `\\endinput`, and the box reader took it for where TeX stops reading the manuscript, so
    a box there was missing. That `\\endinput` ends the file written."""
    _asks(project, boxes=[HIGHLIGHTS])
    _latex(project, body)
    main = project / "manuscript" / "main.tex"
    text = main.read_text(encoding="utf-8")
    main.write_text(text.replace("\\begin{document}", "\\begin{filecontents*}{defs.sty}\n"
                                 "\\ProvidesPackage{defs}\n\\endinput\n\\end{filecontents*}\n"
                                 "\\usepackage{defs}\n\\begin{document}"), encoding="utf-8")
    assert _codes(project, SUBMISSION) == {}


def test_a_latex_box_s_heading_over_an_input_that_holds_its_list_has_no_items(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): a LaTeX box is read in its own file, so its
    heading over an `\\input` that holds its list is a box of no items."""
    _asks(project, boxes=[HIGHLIGHTS])
    listed = "\\begin{itemize}\n\\item One.\n\\item Two.\n\\item Three.\n\\end{itemize}\n"
    _latex(project, "\\section*{Highlights}\n\\input{highlights}\n")
    (project / "manuscript" / "highlights.tex").write_text(listed, encoding="utf-8")
    assert [(code, message) for code, _severity, message in _found(project, SUBMISSION)] == [
        ("box-items", "the box highlights has 0 item(s); the journal asks for 3 to 5")]
    # The other side: the same list in the box's own file is read, its three items in full.
    (project / "manuscript" / "highlights.tex").unlink()
    _latex(project, "\\section*{Highlights}\n" + listed)
    assert _found(project, SUBMISSION) == []


def _document_text(document: Path) -> str:
    import zipfile

    with zipfile.ZipFile(document) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def _built(project: Path, boxes: list[dict], written: str = WRITTEN) -> int:
    """`build --offline` of the example with `boxes` asked for and `written` in it."""
    import shutil

    from manuscript_guard.cli import main

    if shutil.which("pandoc") is None:
        pytest.skip("pandoc is not installed")
    _asks(project, boxes=boxes)
    _write(project, written)
    return main(["build", str(project), "--offline", "--skip-checks"])


def test_a_box_set_apart_is_built_as_a_file_of_its_own_and_left_out_of_the_manuscript(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`file: separate` (F12 of the Known-gaps triage; Basile, 2026-12-10): the build leaves
    the box's section out of the manuscript and writes it as `build/<id>.docx`, with its
    values in and its stamp beside it; the box that is not set apart stays in the paper; the
    submission pack takes the file; and `check` reads the box in the source as before."""
    from manuscript_guard.build import assemble_pack
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.freshness import check_freshness

    apart = {**HIGHLIGHTS, "file": "separate"}
    assert _built(project, [apart, KEY_POINTS]) == 0
    assert validate(read_structured(project / PROFILE), "journal", project / PROFILE).ok
    document = project / "build" / "manuscript.docx"
    box = project / "build" / "highlights.docx"
    paper, held = _document_text(document), _document_text(box)
    assert "Reports of hepatic injury were disproportionate." not in paper
    assert "Highlights" not in paper
    assert "Is hepatic injury reported more often?" in paper, "a box not set apart stays"
    assert "Reports of hepatic injury were disproportionate." in held
    assert "Highlights" in held and "Key points" not in held
    assert "{{" not in held and "The odds ratio was " in held, "its values are in"
    said = capsys.readouterr().out
    assert "highlights.docx (a box the journal takes as a file of its own" in said
    loaded = load_project(project)[0]
    results = load_namespace(loaded)[1]
    stale = [f.code for f in check_freshness(loaded, results).findings
             if "highlights" in f.message]  # fmt: skip
    assert stale == [], "the box's file carries the build's stamp"
    pack = assemble_pack(loaded, document, checked=False)
    packed = sorted(path.name for path in pack.directory.rglob("*") if path.is_file())
    assert "highlights.docx" in packed and "manuscript.docx" in packed
    assert _found(project) == [], "check reads the box where it is written"
    # The source edited: the box's file is stale, as the manuscript is, and the build that
    # writes both again is not held by either (round 1 of #1016).
    import argparse

    from manuscript_guard.cli import main
    from manuscript_guard.cli_build import _without_stale_document

    main_text = project / MAIN
    main_text.write_text(main_text.read_text(encoding="utf-8") + "\nA sentence more.\n",
                         encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    report = check_freshness(loaded, load_namespace(loaded)[1])
    stale = {Path(f.path).name for f in report.findings if f.code == "document-stale"}
    assert {"manuscript.docx", "highlights.docx"} <= stale
    asked = argparse.Namespace(annotated=False, output=None)
    left = _without_stale_document(report, loaded, asked)
    assert [f for f in left.findings if f.code == "document-stale"] == []
    # The other side: not set apart, the box is in the paper, and the build takes away the
    # file it wrote of it, with its stamp, which no build would write again.
    _asks(project, boxes=[HIGHLIGHTS, KEY_POINTS])
    loaded = load_project(project)[0]
    report = check_freshness(loaded, load_namespace(loaded)[1])
    left = _without_stale_document(report, loaded, asked)
    assert [f for f in left.findings if f.code == "document-stale"] == []
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    assert "Reports of hepatic injury were disproportionate." in _document_text(document)
    assert not box.exists()
    assert not [p.name for p in (project / "build").iterdir() if p.name.startswith("highlights")]
    pack = assemble_pack(load_project(project)[0], document, checked=False)
    assert not [p for p in pack.directory.rglob("*") if "highlight" in p.name.lower()]


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("- Pairs where a<b and c>d went.", "as HTML `<b and c>` (main.md:{line})"),
        ("- Of a<b with n={{results.ror.point}} and c>d.", "as HTML `<b with n="),
        ("- At \\alpha level.", "as TeX `\\alpha` (main.md:{line})"),
    ],
)
def test_a_box_set_apart_that_would_lack_words_is_refused_at_every_stage(
    project: Path, capsys: pytest.CaptureFixture[str], line: str, said: str
) -> None:
    """The box is cut before pandoc is asked about the paper, and pandoc was not asked about the
    box: `highlights.docx` said "Pairs where ad went." with nothing said. What an earlier build
    wrote is not left there to be packed."""
    apart = [{**HIGHLIGHTS, "file": "separate"}]
    assert _built(project, apart) == 0
    build = project / "build"
    assert (build / "highlights.docx").exists() and (build / "manuscript.docx").exists()
    capsys.readouterr()

    source = project / MAIN
    text = source.read_text(encoding="utf-8").replace("# Key points", f"{line}\n\n# Key points")
    source.write_text(text, encoding="utf-8")
    from manuscript_guard.build.document import SOURCE_STAMP
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--skip-checks"]) == 1
    refused = capsys.readouterr().err
    at = text[: text.index(line)].count("\n") + 1
    assert said.format(line=at) in refused and f"(main.md:{at})" in refused
    assert "the box 'highlights'" in refused and "leaves out of the document" in refused
    assert not (build / "highlights.docx").exists()
    assert not (build / f"highlights.docx{SOURCE_STAMP}").exists()

    # In the paper itself, where the box stays, it is refused as any text is.
    _asks(project, boxes=[HIGHLIGHTS])
    assert main(["build", str(project), "--offline", "--skip-checks"]) != 0
    assert f"(main.md:{at})" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("Pairs where a<b and c>d went.", "as HTML `<b and c>` (main.md:{at})"),
        ("Of a<b with n={{results.ror.point}} and c>d.", "(main.md:{at})"),
        ("At \\alpha level.", "as TeX `\\alpha` (main.md:{at})"),
    ],
)
def test_the_paper_s_own_lines_below_a_box_set_apart_are_named_as_they_stand(
    project: Path, capsys: pytest.CaptureFixture[str], line: str, said: str
) -> None:
    """Each was named too low by the length of the box, which the paper's text had lost (review
    of #1350)."""
    written = WRITTEN.replace("# Key points\n\n", f"# Key points\n\n{line}\n\n")
    assert _built(project, [{**HIGHLIGHTS, "file": "separate"}], written) != 0
    refused = capsys.readouterr().err
    text = (project / MAIN).read_text(encoding="utf-8")
    assert said.format(at=text[: text.index(line)].count("\n") + 1) in refused, refused


def test_a_macro_defined_outside_a_box_set_apart_is_not_known_in_its_file(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`check` reads the paper whole, where the macro is applied; the box's file has no such
    definition, and was printed without the word."""
    written = "\\newcommand{\\drug}{aspirin}\n\n" + WRITTEN.replace(
        "# Key points", "- Of \\drug{} only.\n\n# Key points")  # fmt: skip
    assert _built(project, [{**HIGHLIGHTS, "file": "separate"}], written) != 0
    refused = capsys.readouterr().err
    assert "as TeX `\\drug" in refused and "only where the box defines it" in refused


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("{{table.two_by_two}}", "holds a table or a figure"),
        ("{{ table.two_by_two }}", "holds a table or a figure"),
        ("{{ figure.forest }}", "holds a table or a figure"),
        ("![A plot](figures/forest.png)", "holds a picture"),
        ("- As was shown [@fictionalClassSignal2019].", "cites a work"),
    ],
)
def test_a_box_set_apart_that_holds_a_display_or_a_citation_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str], line: str, said: str
) -> None:
    """A box that goes to a file of its own holds text only: a table, a figure, a picture
    or a citation in it stops the build with a sentence that names the box (Basile,
    2026-12-10); the same box not set apart builds."""
    written = WRITTEN.replace("# Key points", f"{line}\n\n# Key points")
    assert _built(project, [{**HIGHLIGHTS, "file": "separate"}], written) != 0
    refused = capsys.readouterr().err
    assert "'highlights'" in refused and said in refused and "file: separate" in refused
    assert not (project / "build" / "highlights.docx").exists()


def test_a_box_set_apart_in_a_latex_manuscript_is_left_out_of_the_text_sent(
    project: Path,
) -> None:
    """`file: separate` in a LaTeX manuscript (Basile, 2026-12-14): `check` reads the box where
    it is written and notes nothing of its being set apart; the text the journal receives,
    and a review panel is sent, holds neither its heading nor what is under it, whether the
    box is a section or its environment; and a box not set apart stays in it."""
    from manuscript_guard.build.latex_pack import written_documents

    def sent() -> str:
        loaded = load_project(project)[0]
        namespace, results = load_namespace(loaded)[:2]
        [(name, text)] = written_documents(loaded, namespace, results).documents
        assert name == "manuscript"
        return text

    items = "".join(f"\\item Point {n} of the paper.\n" for n in "123")
    section = f"\\section*{{Highlights}}\n\\begin{{itemize}}\n{items}\\end{{itemize}}\n"
    _asks(project, boxes=[{**HIGHLIGHTS, "file": "separate"}])
    _latex(project, section)
    assert _codes(project) == {}, "check reads the box in the source, as before"
    text = sent()
    assert "Highlights" not in text and "Point 1" not in text, text
    assert "\\section{Introduction}\nx\n" in text and "\\begin{document}\n" in text
    _latex(project, f"\\begin{{highlights}}\n{items}\\end{{highlights}}\n")
    assert _codes(project) == {}
    text = sent()
    assert "highlights" not in text and "Point 1" not in text, text
    # The other side: not set apart, the box is sent with the paper.
    _asks(project, boxes=[HIGHLIGHTS])
    _latex(project, section)
    assert "\\section*{Highlights}" in sent() and _codes(project) == {}


def test_a_document_built_without_its_box_comes_back_and_the_box_is_left_alone(
    project: Path, tmp_path: Path
) -> None:
    """`import` compares the returned document with one built the same way, without the box
    set apart: a document sent and returned unedited imports clean, and the box in the
    source is as it was. Not set apart, the same document is one the box was deleted from."""
    import shutil

    from manuscript_guard.cli import main

    apart = {**HIGHLIGHTS, "file": "separate"}
    assert _built(project, [apart]) == 0
    before = (project / MAIN).read_text(encoding="utf-8")
    returned = tmp_path / "back.docx"
    shutil.copy2(project / "build" / "manuscript.docx", returned)
    assert main(["import", str(returned), str(project)]) == 0
    assert (project / MAIN).read_text(encoding="utf-8") == before
    assert "# Highlights" in before


# --------------------------------------------------------------------------------- G8


def test_a_number_a_box_gives_is_a_summary_s() -> None:
    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    text = ("# Highlights\n\n- {{results.a}} and {{results.b}}.\n\n# Results\n\n{{results.b}}."
            "\n\n# Discussion\n\n{{results.c}}.\n")  # fmt: skip
    given, reported = Walk(None, rules).read(text)
    assert [(one.key, one.heading) for one in given] == [("a", "Highlights"), ("b", "Highlights")]
    assert reported == {"b"}
    # Without the box, the heading names no part of the paper, as before.
    assert Walk(None).read(text)[0] == []


def test_g8_warns_of_a_number_only_a_box_gives(project: Path) -> None:
    _write(project, "# Highlights\n\n- The signal was met: {{results.signal.met}}.\n\n")
    project_, _ = load_project(project)

    def unreported() -> list[str]:
        results = load_namespace(project_)[1]
        return [f.message for f in check_reported(project_, results).findings]

    assert not any("results.signal.met" in said for said in unreported())
    _asks(project, boxes=[HIGHLIGHTS])
    assert any("results.signal.met is given under 'Highlights'" in s for s in unreported())


def test_g8_reads_a_latex_box_environment_as_a_summary(project: Path) -> None:
    _asks(project, boxes=[HIGHLIGHTS])
    _latex(project, "\\begin{highlights}\n\\item Met: \\mg{results.signal.met}.\n"
                    "\\item The ROR was \\mg{results.ror.point}.\n\\end{highlights}\n")
    project_, _ = load_project(project)
    results = load_namespace(project_)[1]
    said = [f.message for f in check_reported(project_, results).findings]
    assert said == ["results.signal.met is given under 'highlights' and reported nowhere in the "
                    "Methods, the Results, a table or a figure"]  # fmt: skip


# ------------------------------------------------------------------------ the reader


def test_a_list_item_runs_on_over_its_lines_and_a_paragraph_after_the_list_is_none() -> None:
    body = "\n- One\n  more.\n- Two\nlazily.\n\nAfter the list.\n\n## Sub\n\n"
    assert markdown_items(body) == ["One\n  more.", "Two\nlazily."]
    assert markdown_items("\nFirst.\n\nSecond\nline.\n\n### Head\n\nThird.\n") == [
        "First.", "Second\nline.", "Third."]


def test_a_box_s_heading_is_read_as_printed_and_front_matter_is_none() -> None:
    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    text = "---\ntitle: x\n# Highlights\n---\n\n## 1. **Highlights**\n\n- One.\n"
    [found] = markdown_boxes(text, rules, {})
    assert (found.title, found.line, found.items) == ("1. **Highlights**", 6, ("One.",))


def test_a_citation_or_a_footnote_in_an_item_is_measured_as_written() -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): a Markdown item keeps `[@key]`, `[^1]` and
    `^[...]` as written, which the style prints otherwise, and a LaTeX item a footnote's
    words; a LaTeX command the mask prints nothing of joins the words beside it."""
    from manuscript_guard.text.boxes import latex_boxes
    from manuscript_guard.text.latex.structure import read_tree

    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    text = "# Highlights\n\n- See [@key].\n- A note.[^1]\n- Inline.^[A note.]\n"
    [found] = markdown_boxes(text, rules, {})
    assert found.items == ("See [@key].", "A note.[^1]", "Inline.^[A note.]")
    body = ("\\begin{highlights}\n\\item A dose\\footnote{A note.}.\n"
            "\\item Two\\hspace{1em}words.\n\\item Five\\,mg.\n\\end{highlights}\n")  # fmt: skip
    document = "\\documentclass{article}\n\\begin{document}\n" + body + "\\end{document}\n"
    [source] = [s for s in read_tree({"main.tex": document}).sources if not s.loose]
    [found] = latex_boxes(source, rules, {})
    # The other side of the rule on commands: a thin space the mask prints as a space.
    assert found.items == ("A doseA note..", "Twowords.", "Five mg.")


def test_an_underlined_sub_heading_of_a_box_with_no_list_is_one_of_its_items() -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): an underlined sub-heading is read as a paragraph
    of the box, and so as an item where the box has no list; a `##` one is not."""
    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    for heading, items in (("Sub heading\n-----------", ("Sub heading", "One.", "Two.")),
                           ("## Sub heading", ("One.", "Two."))):  # fmt: skip
        [found] = markdown_boxes(f"# Highlights\n\n{heading}\n\nOne.\n\nTwo.\n", rules, {})
        assert found.items == items, heading
    listed = "# Highlights\n\nSub heading\n-----------\n\n- One.\n- Two.\n"
    assert markdown_boxes(listed, rules, {})[0].items == ("One.", "Two.")


@pytest.mark.parametrize(
    ("inner", "items"),
    [("compactitem", ("One", "inner", "Two.")), ("inparaenum", ("One", "inner", "Two.")),
     ("itemize", ("One inner", "Two."))],
)  # fmt: skip
def test_an_item_of_a_list_the_box_does_not_read_nested_in_an_item_is_the_box_s(
    inner: str, items: tuple
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): a LaTeX box's list is read by `itemize`,
    `enumerate` and `description`, so an `\\item` of `compactitem` or `inparaenum` nested in
    an item is counted as an item of the box, where one of a nested `itemize` is not."""
    from manuscript_guard.text.boxes import latex_boxes
    from manuscript_guard.text.latex.structure import read_tree

    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    body = (f"\\begin{{highlights}}\n\\item One\n\\begin{{{inner}}}\n\\item inner\n"
            f"\\end{{{inner}}}\n\\item Two.\n\\end{{highlights}}\n")  # fmt: skip
    document = "\\documentclass{article}\n\\begin{document}\n" + body + "\\end{document}\n"
    [source] = [s for s in read_tree({"main.tex": document}).sources if not s.loose]
    [found] = latex_boxes(source, rules, {})
    assert found.items == items


def test_the_box_codes_bind_at_submission() -> None:
    assert {code: BINDS_AT[code] for code in CODES} == dict.fromkeys(CODES, SUBMISSION)


@pytest.mark.parametrize("block", ["boxes", "graphical_abstract", "sharing"])
def test_the_template_s_example_of_each_new_block_is_a_valid_profile(block: str) -> None:
    """The template shows each block commented out; uncommented, it has to be what the schema
    takes, or the author's first edit fails."""
    from manuscript_guard.paths import SHIPPED_JOURNALS

    lines = (SHIPPED_JOURNALS / "TEMPLATE.yaml").read_text(encoding="utf-8").split("\n")
    start = lines.index(f"# {block}:")
    shown = []
    for line in lines[start:]:
        if not line.startswith("#"):
            break
        shown.append(line[2:])
    # A date as its text, as the profile's reader gives it.
    block_read = json.loads(json.dumps(yaml.safe_load("\n".join(shown)), default=str))
    document = {"schema": "manuscript-guard/journal/1", "name": "J", "source_url": "u",
                "retrieved_on": "2026-10-28", **block_read}  # fmt: skip
    report = validate(document, "journal", Path("TEMPLATE.yaml"))
    assert report.ok, report.render()


# ------------------------------------------------- a box's numbers, held to its quote


def _quoted(root: Path, **blocks) -> dict[str, str]:
    """The `journal-limit-not-in-quote` and `journal-quote-not-on-page` messages G4 gives with
    `blocks` set in the profile, the quotes among them added to its own."""
    profile = yaml.safe_load((root / PROFILE).read_text(encoding="utf-8"))
    quotes = {**profile["quotes"], **blocks.pop("quotes", {})}
    _asks(root, quotes=quotes, **blocks)
    report = check_journal(load_project(root)[0])
    codes = ("journal-limit-not-in-quote", "journal-quote-not-on-page", "journal-page-not-stored",
             "journal-page-changed")  # fmt: skip
    return sorted((f.code, f.message) for f in report.findings if f.code in codes)


def test_each_number_of_a_box_is_held_to_its_quote(project: Path) -> None:
    """A box's `item_max_chars` typed 58 for the page's 85 passed G4: only a limit's number was
    held to its quote."""
    quote = "Include 3 to 5 highlights, each of no more than 85 characters."
    page = project / "profiles" / "journals" / "sources" / "demo-journal.txt"
    page.write_text(page.read_text(encoding="utf-8") + "\n" + quote + "\n", encoding="utf-8")
    box = {**HIGHLIGHTS, "item_max_chars": 58}
    said = _quoted(project, boxes=[box], quotes={"boxes.highlights": quote})
    assert ("journal-limit-not-in-quote", "boxes.highlights item_max_chars is 58, and its "
            f"quote does not say 58: \"{quote}\"") in said  # fmt: skip
    assert not any("items_min" in m or "items_max" in m for _c, m in said)
    said = _quoted(project, boxes=[HIGHLIGHTS])
    assert not [m for c, m in said if c == "journal-limit-not-in-quote"]


def test_each_number_of_a_box_is_looked_for_anywhere_in_its_one_quote(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): a box has one quote, and each of its numbers is
    looked for anywhere in it, so `items_max: 3` passes against "3 to 5 highlights, 85
    characters"; a number the quote does not hold fails."""
    quote = "Include 3 to 5 highlights, each of no more than 85 characters."
    page = project / "profiles" / "journals" / "sources" / "demo-journal.txt"
    page.write_text(page.read_text(encoding="utf-8") + "\n" + quote + "\n", encoding="utf-8")
    said = _quoted(project, boxes=[{**HIGHLIGHTS, "items_max": 3}],
                   quotes={"boxes.highlights": quote})  # fmt: skip
    limits = "journal-limit-not-in-quote"
    assert [message for code, message in said if code == limits] == []
    said = _quoted(project, boxes=[{**HIGHLIGHTS, "items_max": 4}])
    assert [message for code, message in said if code == limits] == [
        f"boxes.highlights items_max is 4, and its quote does not say 4: \"{quote}\""]


def test_a_graphical_abstract_s_size_is_held_to_its_quote(project: Path) -> None:
    quote = "Images should be a minimum of 1328 x 531 pixels."
    blocks = {"graphical_abstract": {"required": True, "width_px": 1328, "height_px": 513},
              "quotes": {"graphical_abstract.width_px": quote,
                         "graphical_abstract.height_px": quote,
                         "graphical_abstract.required": "A graphical abstract is mandatory."}}
    said = [m for c, m in _quoted(project, **blocks) if c == "journal-limit-not-in-quote"]
    assert said == [f"graphical_abstract.height_px is 513, and its quote does not say 513: "
                    f"\"{quote}\""]  # fmt: skip


# ------------------------------------------------- a block's quotes, held to its own page

SHARING_QUOTE = "The accepted manuscript may be deposited after 12 months."
SHARING = {"page_file": "profiles/journals/sources/demo-journal-sharing.txt",
           "accepted": {"where": ["institutional-repository"], "embargo_months": 12}}


def _sharing_page(root: Path, text: str) -> Path:
    page = root / SHARING["page_file"]
    page.write_text(text, encoding="utf-8")
    return page


def test_a_block_s_quotes_are_held_to_the_page_it_names(project: Path) -> None:
    from manuscript_guard.gates.journal_quotes import page_digest

    text = f"Sharing policy.\n\n{SHARING_QUOTE}\n"
    _sharing_page(project, text)
    blocks = {"sharing": {**SHARING, "page_sha256": page_digest(text)},
              "quotes": {"sharing.accepted": SHARING_QUOTE}}
    assert _quoted(project, **blocks) == []


def test_a_block_s_quote_on_the_wrong_page_fails(project: Path) -> None:
    """The quote is on the instructions page, and the block names a page of its own: it is
    held to that one, where it is not."""
    page = project / "profiles" / "journals" / "sources" / "demo-journal.txt"
    page.write_text(page.read_text(encoding="utf-8") + SHARING_QUOTE + "\n", encoding="utf-8")
    _sharing_page(project, "Sharing policy.\n")
    said = _quoted(project, sharing=SHARING, quotes={"sharing.accepted": SHARING_QUOTE})
    assert ("journal-quote-not-on-page", f"the quote for sharing.accepted is not on the page of "
            f"sharing: \"{SHARING_QUOTE}\"") in said  # fmt: skip
    assert any(c == "journal-page-changed" and "demo-journal-sharing.txt" in m for c, m in said)


def test_a_block_s_own_page_not_stored_is_said(project: Path) -> None:
    said = _quoted(project, sharing=SHARING, quotes={"sharing.accepted": SHARING_QUOTE})
    assert ("journal-page-not-stored", "the journal's page is not stored at "
            "profiles/journals/sources/demo-journal-sharing.txt, so no quote of sharing can be "
            "held to it") in said  # fmt: skip
    # And no quote of the instructions page is taken for one gone from it.
    assert not [m for c, m in said if c == "journal-quote-not-on-page"]


def test_a_reread_reads_each_page_on_its_own(project: Path, capsys) -> None:
    """Read again, the instructions page is not held to the sharing policy's quote, and the
    policy's page, read again with `--page`, is held to it alone."""
    from manuscript_guard.cli import main

    _sharing_page(project, f"Sharing policy.\n\n{SHARING_QUOTE}\n")
    _asks(project, sharing=SHARING, quotes={
        **yaml.safe_load((project / PROFILE).read_text(encoding="utf-8"))["quotes"],
        "sharing.accepted": SHARING_QUOTE})  # fmt: skip
    instructions = project / "profiles" / "journals" / "sources" / "demo-journal.txt"
    again = project / "again.txt"
    again.write_text(instructions.read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(again)]) == 0
    assert "sharing.accepted" not in capsys.readouterr().out
    again.write_text("Sharing policy, revised.\n", encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(again),
                 "--page", SHARING["page_file"]]) == 1  # fmt: skip
    out = capsys.readouterr().out
    assert "NOT on the page    sharing.accepted" in out
    assert "limits.abstract_words" not in out and "manual: cover letter" not in out
    assert "in the profile's sharing." in out
    assert main(["journal", str(project), "--reread", str(again), "--page", "nowhere.txt"]) == 2


# ------------------------------------------------------------------------ round 1 of #464


def test_a_nested_list_is_the_text_of_its_item_whatever_the_list_s_indentation() -> None:
    assert markdown_items("- A\n  - a1\n- B\n") == ["A\na1", "B"]
    assert markdown_items("1. A\n   1. a1\n   2. a2\n2. B\n") == ["A\na1\na2", "B"]
    # A list indented as a whole is the box's list, and its own nesting is read from it.
    assert markdown_items("  - A\n  - B\n    - b1\n") == ["A", "B\nb1"]
    assert markdown_items("- A\n\n  - a1\n\n- B\n") == ["A\na1", "B"]


def test_a_graphical_abstract_s_ratio_and_decimals_are_held_to_their_quotes(
    project: Path,
) -> None:
    times = chr(0xD7)
    for written in ("16:9", "16 : 9", f"16{times}9", "16 x 9", "16/9",
                    "ratio:16:9", "16:9/4:3", "4:3/16:9"):  # the last three: fix-only round
        quote = f"an aspect ratio of {written}, no larger than 2.50 MB"
        said = _quoted(project, graphical_abstract={"aspect_ratio": "16:9", "max_file_mb": 2.5},
                       quotes={"graphical_abstract.aspect_ratio": quote,
                               "graphical_abstract.max_file_mb": quote})  # fmt: skip
        assert not [m for c, m in said if c == "journal-limit-not-in-quote"], written
    quote = "an aspect ratio of 5:2, no larger than 25 MB"
    said = _quoted(project, graphical_abstract={"aspect_ratio": "16:9", "max_file_mb": 2.5},
                   quotes={"graphical_abstract.aspect_ratio": quote,
                           "graphical_abstract.max_file_mb": quote})  # fmt: skip
    assert [m for c, m in said if c == "journal-limit-not-in-quote"] == [
        f"graphical_abstract.aspect_ratio is 16:9, and its quote does not say 16:9: \"{quote}\"",
        f"graphical_abstract.max_file_mb is 2.5, and its quote does not say 2.5: \"{quote}\"",
    ]


def test_a_quote_for_a_block_the_profile_lacks_is_held_to_the_stored_page(
    project: Path,
) -> None:
    said = _quoted(project, quotes={"boxes.nothing": "Words no page has."})
    assert ("journal-quote-not-on-page", "the quote for boxes.nothing is not on the stored "
            "page: \"Words no page has.\"") in said  # fmt: skip


def test_two_blocks_naming_one_page_with_two_digests_have_the_stale_one_said(
    project: Path,
) -> None:
    from manuscript_guard.gates.journal_quotes import page_digest

    text = f"Sharing policy.\n\n{SHARING_QUOTE}\n"
    _sharing_page(project, text)
    blocks = {"sharing": {**SHARING, "page_sha256": page_digest(text)},
              "graphical_abstract": {"required": False, "page_file": SHARING["page_file"],
                                     "page_sha256": "0" * 64},
              "quotes": {"sharing.accepted": SHARING_QUOTE}}  # fmt: skip
    said = [m for c, m in _quoted(project, **blocks) if c == "journal-page-changed"]
    assert len(said) == 1 and "0000000000" in said[0], said
    project_, _ = load_project(project)
    [finding] = [f for f in check_journal(project_).findings if f.code == "journal-page-changed"]
    assert finding.hint.endswith(" under graphical_abstract"), finding.hint


def test_a_block_s_own_date_is_held_to_its_age(project: Path) -> None:
    _asks(project, sharing={"retrieved_on": "2020-01-01", **SHARING},
          graphical_abstract={"required": False, "retrieved_on": "2099-01-01"})
    said = [f.message for f in check_journal(load_project(project)[0]).findings
            if f.code == "journal-profile-stale"]  # fmt: skip
    assert "the sharing rules were read on 2020-01-01" in said
    assert not any("graphical_abstract" in one for one in said)


def test_page_without_reread_is_refused_and_may_name_the_instructions_page(
    project: Path, capsys
) -> None:
    from manuscript_guard.cli import main

    instructions = "profiles/journals/sources/demo-journal.txt"
    assert main(["journal", str(project), "--page", instructions]) == 2
    assert "--reread" in capsys.readouterr().err
    again = project / "again.txt"
    again.write_text((project / instructions).read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(again), "--page", instructions]) == 0
    assert "limits.abstract_words" in capsys.readouterr().out


def test_a_reread_of_an_invalid_profile_exits_with_the_schema_s_message(
    project: Path, capsys
) -> None:
    from manuscript_guard.cli import main

    path = project / PROFILE
    path.write_text(path.read_text(encoding="utf-8") + "boxes: 3\n", encoding="utf-8")
    again = project / "again.txt"
    again.write_text("A page.\n", encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(again)]) == 2
    assert "boxes" in capsys.readouterr().err


# ------------------------------------------------------------------------ round 2 of #464


def test_a_reread_reads_a_profile_the_schema_refuses_outside_the_paged_blocks(
    project: Path, capsys
) -> None:
    """Base read the page again for a profile with an unknown key; round 1 refused it."""
    from manuscript_guard.cli import main

    path = project / PROFILE
    path.write_text(path.read_text(encoding="utf-8") + "not_a_key: 1\n", encoding="utf-8")
    instructions = project / "profiles" / "journals" / "sources" / "demo-journal.txt"
    again = project / "again.txt"
    again.write_text(instructions.read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(again)]) == 0
    assert "limits.abstract_words" in capsys.readouterr().out


def test_a_thematic_break_is_no_item_and_a_line_after_a_blank_needs_the_item_s_indent() -> None:
    assert markdown_items("- A\n- - -\n- B\n* * *\n***\n___\n") == ["A", "B"]
    # After a blank line, a line joins the open item only indented to its text.
    assert markdown_items("1. A\n\n  B\n") == ["A"]
    assert markdown_items("1. A\n\n   B\n") == ["A\n   B"]
    assert markdown_items("- A\n\n  B\n") == ["A\n  B"]


@pytest.mark.parametrize(
    ("body", "items"),
    [
        # An itemize's label is its mark; a description's is its term.
        ("\\begin{itemize}\n\\item[--] One two.\n\\item [--] Three.\n\\end{itemize}\n",
         ("One two.", "Three.")),
        ("\\begin{description}\n\\item[Term] One.\n\\end{description}\n", ("Term One.",)),
        # A list's options print nothing.
        ("\\begin{itemize}[noitemsep]\nIntro.\n\\item One \\begin{enumerate}[label=(\\alph*)]"
         "\\item x\\end{enumerate}\n\\end{itemize}\n", ("One x",)),
    ],
)  # fmt: skip
def test_a_latex_item_s_label_and_a_list_s_options_are_read_as_printed(
    body: str, items: tuple
) -> None:
    from manuscript_guard.text.boxes import latex_boxes
    from manuscript_guard.text.latex.structure import read_tree

    rules, _ = box_rules({"boxes": [HIGHLIGHTS]})
    document = ("\\documentclass{article}\n\\begin{document}\n\\section*{Highlights}\n" + body
                + "\\end{document}\n")  # fmt: skip
    [source] = [s for s in read_tree({"main.tex": document}).sources if not s.loose]
    [found] = latex_boxes(source, rules, {})
    assert found.items == items
    assert "noitemsep" not in found.text


def test_a_block_s_staleness_names_its_own_page(project: Path) -> None:
    _asks(project, sharing={**SHARING, "retrieved_on": "2020-01-01"})
    [hint] = [f.hint for f in check_journal(load_project(project)[0]).findings
              if f.code == "journal-profile-stale" and "sharing" in f.message]  # fmt: skip
    assert SHARING["page_file"] in hint, hint


def test_the_template_s_least_size_is_its_size() -> None:
    from manuscript_guard.paths import SHIPPED_JOURNALS

    text = (SHIPPED_JOURNALS / "TEMPLATE.yaml").read_text(encoding="utf-8")
    assert "#   # min_width_px: 1328\n#   # min_height_px: 531\n" in text
