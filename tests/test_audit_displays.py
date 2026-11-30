"""`audit` holds a paper's tables and figures to the order ICMJE asks for, as G2 holds a
project's, each kind counted by its legends alone (`auditing.displays`; Basile,
2026-11-27, wave B)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.auditing import displays
from manuscript_guard.cli import main


def said(text: str, name: str = "main.md") -> displays.Displays:
    return displays.of_files({name: text}, Path("m"))


def codes(read: displays.Displays) -> list[tuple[str, int | None]]:
    return [(f.code, f.line) for f in read.findings]


@pytest.mark.parametrize("legend", [
    "**Table 1.** Baseline", "Table 1. Baseline", "Table 1: Baseline", "Table 1 Baseline",
    "*Table 1.* Baseline", "Table 1 \N{EN DASH} Baseline", "Table 1",
])  # fmt: skip
def test_a_legend_in_each_form_a_paper_sets_one_counts_its_table(legend: str) -> None:
    read = said(f"Patients are in Table 1.\n\n{legend}\n")
    assert read.findings == () and read.notes == () and read.counted == 1, read


@pytest.mark.parametrize("legend", [
    # The corpus run of ea3fc52: Word sets a no-break space between the word and its number,
    # and pandoc writes a legend Word keeps a bookmark at, or links to, with its anchor.
    "Table\N{NO-BREAK SPACE}1", "[]{#_Ref82435516 .anchor}Table 1",
    "[[]{#_Ref89712232 .anchor}Table 1](#_Ref89712232)",
])  # fmt: skip
def test_a_legend_as_word_writes_one_counts_its_table(legend: str) -> None:
    read = said(f"Patients are in Table 1.\n\n{legend}\n")
    assert read.findings == () and read.notes == () and read.counted == 1, read


@pytest.mark.parametrize(("body", "kind"), [
    ("| a |\n|---|\n| 1 |\n\n| b |\n|---|\n| 2 |\n", "tables"),
    ("![](media/image1.png)\n\n![](media/image2.png)\n", "figures"),
    # Round 2 of #837: pandoc's own caption under a table is a legend the check does not read.
    ("| a |\n|---|\n| 1 |\n\n| b |\n|---|\n| 2 |\n\n: Table 2. B\n", "tables"),
])  # fmt: skip
def test_a_file_holding_more_of_a_kind_than_its_legends_leaves_pointers_past_them_unchecked(
    body: str, kind: str
) -> None:
    """The corpus run of ea3fc52: a legend the check does not read, in a layout table or in
    a picture, leaves the legends one short of the tables or pictures the file holds, and its
    citation would point at nothing. A pointer past the legends of such a kind is said not
    checked, and the kind is held to the rest (the fix-only round on f0bd603 of #837)."""
    word = "Table" if kind == "tables" else "Figure"
    read = said(f"In {word} 1 and {word} 2.\n\n{word} 1. A\n\n{body}")
    assert read.findings == () and read.counted == 1, read
    assert [note.code for note in read.notes] == [displays.PAST_UNCHECKED], read
    assert read.notes[0].message.startswith(f"'{word} 2' past its {kind[:-1]} legends was not "
                                            "checked"), read.notes  # fmt: skip
    assert f"and its legends number 1 {kind[:-1]}," in read.notes[0].message, read.notes


@pytest.mark.parametrize("legend", [
    "![Figure 1. Flow of patients](media/image1.png)", "Fig. 1. Flow", "Figure 1: Flow",
    '![Figure 1](media/image1.png){width="5in"}', "Figure 1\N{EM DASH}Flow",
])  # fmt: skip
def test_a_figure_s_legend_as_a_picture_or_with_fig_counts_its_figure(legend: str) -> None:
    read = said(f"The flow is in Figure 1.\n\n{legend}\n")
    assert read.findings == () and read.notes == () and read.counted == 1, read


@pytest.mark.parametrize("text", [
    # A sentence that opens with a pointer is no legend: it cites the table.
    "Table 1 shows the patients.\n\nTable 2. Outcomes\n",
    # Nor is a pointer that does not open its paragraph.
    "As in\nTable 1. Outcomes go on.\n\nTable 2. Outcomes\n",
])  # fmt: skip
def test_a_sentence_that_opens_with_a_pointer_is_a_citation_and_no_legend(text: str) -> None:
    read = said(text)
    # Table 1's only legend is missing, so the tables are not counted, and nothing is said of
    # them but that.
    assert read.findings == () and read.counted == 0, read
    assert ["not 1 to 1 once each" in note.message for note in read.notes] == [True], read


@pytest.mark.parametrize("opening", [
    # Round 1 of #837: a Word cross-reference's link, and a range, opening a paragraph.
    "[Table 1](#_Ref1) shows the patients.", "Tables 1\N{EN DASH}2 show the patients.",
    "Tables 1-2 show the patients.", "Table 1 shows the patients.",
    # Round 2: a range from a panel, and one of two links.
    "Tables 1A\N{EN DASH}C show the patients.",
    "[Table 1](#_Ref1)\N{EN DASH}[Table 2](#_Ref2) show the patients.",
])  # fmt: skip
def test_a_citation_that_opens_its_paragraph_is_no_legend(opening: str) -> None:
    read = said(f"Outcomes: Table 2.\n\n{opening}\n\nTable 1. A\n\nTable 2. B\n")
    assert codes(read) == [("cited-out-of-order", 1)] and read.notes == (), read


@pytest.mark.parametrize(("opening", "codes_said", "notes"), [
    # Issue #889: a pointer in bold a sentence goes on from is a citation.
    ("**Table 1** lists the count.", [], 0),
    ("**Tables 1** list the count.", [], 0),
    ("**Table 1**, which lists the count, is short.", [], 0),
    ("**Table 1**\\'s rows are the count.", [], 0),
    # A colon after it is a caption's, and a second legend of Table 1.
    ("**Table 1**: lists the count.", [], 1),
    # A caption, no legend and no citation.
    ("**Table 1** continued", [("display-not-cited", 1)], 0),
    ("**Table 1** [PEO]{.mark} counts", [("display-not-cited", 1)], 0),
    # DESIGN.md, Known gaps: the number alone in bold is no pointer.
    ("Table **1** lists the count.", [("display-not-cited", 1)], 0),
    ("As Table **1** shows, few did.", [("display-not-cited", 1)], 0),
])  # fmt: skip
def test_a_pointer_in_bold_opening_a_sentence_cites_the_table_its_legend_numbers(
    opening: str, codes_said: list[tuple[str, int]], notes: int
) -> None:
    read = said(f"**Table 1.** Legend of the table.\n\n{opening}\n")
    assert codes(read) == codes_said and len(read.notes) == notes, read


def test_the_supplement_s_legends_in_the_file_count_against_the_tables_it_holds() -> None:
    """Round 1 of #837: a file holding the main text's tables and the supplement's, each
    with its legend, has its main tables counted."""
    table = "| a |\n|---|\n| 1 |\n"
    read = said(f"In Table 2, then Table 1 and Table S1.\n\nTable 1. A\n\n{table}\n"
                f"Table 2. B\n\n{table}\nTable S1. C\n\n{table}")  # fmt: skip
    assert codes(read) == [("cited-out-of-order", 1)] and read.notes == (), read


@pytest.mark.parametrize("supplement", ["end", "start"])
def test_the_supplement_s_legends_listed_alone_do_not_hide_a_legend_unread(
    supplement: str,
) -> None:
    """Round 2 of #837 and the fix-only round on f0bd603: the supplement's legends listed
    without their displays, at the end or before the main text's, stand for none of the
    pictures it holds, and Figure 3, whose legend is inside its picture, is not said to be
    pointed at in vain."""
    listed = "Figure S1. C\n"
    body = ("Figure 1. A\n\n![](a.png)\n\nFigure 2. B\n\n![](b.png)\n\n![](c.png)\n")
    text = (f"In Figure 1, Figure 2 and Figure 3.\n\n{body}\n{listed}" if supplement == "end"
            else f"In Figure 1, Figure 2 and Figure 3.\n\n{listed}\n{body}")  # fmt: skip
    read = said(text)
    assert read.findings == () and read.counted == 1, read
    assert [note.message[:12] for note in read.notes] == ["'Figure 3' p"], read


def test_a_legend_below_its_picture_with_the_supplement_in_the_file_counts_the_figures(
) -> None:
    """The fix-only round on f0bd603: Word sets a figure's caption below its picture, so the
    supplement's first picture stands before its legend, and the main text's figures are
    held as before."""
    read = said("In Figure 1.\n\n![](a.png)\n\nFigure 1. A\n\n![](s.png)\n\n"
                "Figure S1. B\n")  # fmt: skip
    assert read.findings == () and read.notes == () and read.counted == 1, read


def test_a_display_cited_nowhere_is_not_said_to_be_cited_after_the_next() -> None:
    """Round 1 of #837: tables cited 1 then 3, with 2 cited nowhere, are cited in order."""
    read = said("In Table 1 and Table 3.\n\nTable 1. A\n\nTable 2. B\n\nTable 3. C\n")
    assert codes(read) == [("display-not-cited", 5)], read


def test_the_three_findings_each_at_its_place() -> None:
    text = ("Outcomes are in Table 2, patients in Table 1. See also Table 4.\n\n"
            "Table 1. Patients\n\nTable 2. Outcomes\n\nTable 3. Costs\n")
    read = said(text)
    assert codes(read) == [("pointer-to-nothing", 1), ("cited-out-of-order", 1),
                           ("display-not-cited", 7)]  # fmt: skip
    nothing, order, uncited = read.findings
    assert nothing.message == ("'Table 4' points at table 4, and the legends of the paper "
                               "number its tables 1 to 3")  # fmt: skip
    assert order.message == "Table 2 is first cited before table 1"
    assert uncited.message == "Table 3 has its legend in the paper and is cited nowhere in its text"
    assert {f.severity for f in read.findings} == {"warn"}


@pytest.mark.parametrize(("legends", "said_of"), [
    ("Table 1. A\n\nTable 3. B\n", "read 1, 3, not 1 to 2"),
    ("Table 1. A\n\nTable 1. A (continued)\n", "read 1, 1, not 1 to 2"),
    ("Table 2. A\n", "read 2, not 1 to 1"),
])  # fmt: skip
def test_legends_that_do_not_number_a_kind_1_to_n_leave_it_uncounted(
    legends: str, said_of: str
) -> None:
    read = said(f"In Table 1 and Table 2 and Table 3.\n\n{legends}")
    assert read.findings == () and read.counted == 0, read
    assert len(read.notes) == 1 and said_of in read.notes[0].message, read.notes
    assert read.notes[0].subject == "tables"


def test_a_kind_pointed_at_with_no_legend_is_said_not_counted_and_one_with_neither_is_silent(
) -> None:
    read = said("Patients are in Table 1 and the flow in Figure 2.\n\nNo legends here.\n")
    assert read.findings == () and read.counted == 0
    assert [note.subject for note in read.notes] == ["tables", "figures"]
    assert said("Nothing is pointed at.\n").notes == ()


def test_a_pointer_to_the_supplement_is_held_to_the_supplement_s_legends_wherever_given(
) -> None:
    main_text = said("In Table 1, Table S1 and Table S3.\n\nTable 1. Main\n")
    assert codes(main_text) == [] and main_text.to_supplement[0][:2] == ("table", 1)
    supplement = displays.of_files({"supplement.md": "Table S1. A\n\nTable S2. B\n"}, Path("m"))
    found, notes = displays.supplement_findings([main_text, supplement])
    assert [(f.code, f.line) for f in found] == [("pointer-to-nothing", 1)] and notes == []
    assert found[0].message.endswith("the legends of the supplement number its tables 1 to 2")
    # No supplement given: its pointers are not checked, and nothing is said.
    assert displays.supplement_findings([main_text]) == ([], [])
    # A supplement whose legends do not number it 1 to m is said not counted.
    gapped = displays.of_files({"s.md": "Table S1. A\n\nTable S3. B\n"}, Path("m"))
    found, notes = displays.supplement_findings([main_text, gapped])
    assert found == [] and len(notes) == 1 and "read 1, 3" in notes[0].message


@pytest.mark.parametrize(("word", "last"), [
    ("Table", "__Table 2__ B"),
    # Round 1 of #837: a legend set as a heading.
    ("Figure", "## Figure 2. B"),
])  # fmt: skip
def test_a_legend_g2_cannot_see_makes_its_citation_point_at_nothing(word: str, last: str) -> None:
    """DESIGN.md, Known gaps: a legend in a form the check does not read, bold set with
    underscores, which pandoc never writes, or a heading, leaves its kind one short where it
    is the last, and the citation of it reads as a pointer to nothing."""
    read = said(f"In {word} 1 and {word} 2.\n\n{word} 1. A\n\n{last}\n")
    assert codes(read) == [("pointer-to-nothing", 1)], read


def test_a_pdf_whose_lines_were_not_rebuilt_is_said_not_checked() -> None:
    read = displays.unread_pdf(Path("paper.pdf"))
    assert read.findings == () and read.counted == 0
    assert read.notes[0].message == displays.UNREBUILT and read.notes[0].path == Path("paper.pdf")


def _latex(tmp_path: Path, body: str) -> None:
    (tmp_path / "paper.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n" + body
        + "\\end{document}\n", encoding="utf-8")  # fmt: skip


def test_a_latex_paper_s_kind_not_counted_is_what_the_check_read_and_asks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Round 1 of #837: G2's note on a LaTeX kind it cannot count is a project's, which
    declares in paper.yaml what it sends as files, and no editor's kind took its code, so the
    letter asked the authors to look at it. The audit says its own, among what it read."""
    monkeypatch.chdir(tmp_path)
    _latex(tmp_path, "Patients are in Table 1 and the flow in Figure 1.\n\n"
                     "\\begin{table}\\caption{Patients}\\end{table}\n"
                     "\\begin{figure}\\includegraphics{flow}\\end{figure}\n")  # fmt: skip
    assert main(["audit", "paper.tex", "--json"]) == 0
    found = [f for f in json.loads(capsys.readouterr().out)["findings"] if f["gate"] == "G2"]
    assert [(f["code"], f["severity"]) for f in found] == [(displays.NOT_COUNTED, "info")]
    assert "its figures were not counted" in found[0]["message"]
    assert "paper.yaml" not in json.dumps(found)
    assert main(["audit", "paper.tex", "--letter", "letter.md"]) == 0
    capsys.readouterr()
    letter = (tmp_path / "letter.md").read_text(encoding="utf-8")
    assert "figure" not in letter.lower() and "Please look at this point" not in letter


def test_a_latex_paper_s_pointer_to_nothing_warns_with_the_audit_s_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Round 1 of #837: G2 fails a project's pointer to nothing, and tells it to declare in
    paper.yaml a table sent as a file; a paper audited is warned of it, as in every format."""
    monkeypatch.chdir(tmp_path)
    _latex(tmp_path, "Patients are in Table 1, and costs in Table 2.\n\n"
                     "\\begin{table}\\caption{Patients}\\end{table}\n")  # fmt: skip
    assert main(["audit", "paper.tex", "--json"]) == 0
    found = [f for f in json.loads(capsys.readouterr().out)["findings"] if f["gate"] == "G2"]
    assert [(f["code"], f["severity"]) for f in found] == [("pointer-to-nothing", "warn")]
    assert "paper.yaml" not in found[0]["hint"] and "\\caption" in found[0]["hint"]


def test_a_latex_paper_with_no_table_or_figure_says_none_is_numbered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Round 1 of #837: a LaTeX paper with no float and no pointer was counted as two kinds
    checked, and the summary said each was cited in order."""
    monkeypatch.chdir(tmp_path)
    _latex(tmp_path, "The patients did well.\n")
    assert main(["audit", "paper.tex"]) == 0
    assert "Tables and figures        no table or figure is numbered by a legend or pointed " \
        "at" in capsys.readouterr().out


def test_the_audit_reports_them_in_their_section_and_in_its_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "paper.md").write_text(
        "# Results\n\nOutcomes are in Table 2, patients in Table 1.\n\n"
        "Table 1. Patients\n\nTable 2. Outcomes\n", encoding="utf-8")  # fmt: skip
    assert main(["audit", "paper.md"]) == 0
    out = capsys.readouterr().out
    assert "Tables and figures        1 finding to look at (not counted by --strict)" in out
    assert "=== Tables and figures (G2) (not counted by --strict) ===" in out
    assert "Table 2 is first cited before table 1" in out
    assert main(["audit", "paper.md", "--strict"]) == 0
    capsys.readouterr()
    assert main(["audit", "paper.md", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [(f["gate"], f["code"]) for f in found if f["gate"] == "G2"] == [
        ("G2", "cited-out-of-order")]


def test_a_paper_whose_tables_and_figures_are_in_order_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "paper.md").write_text(
        "# Results\n\nPatients are in Table 1, outcomes in Table 2.\n\n"
        "Table 1. Patients\n\nTable 2. Outcomes\n", encoding="utf-8")  # fmt: skip
    assert main(["audit", "paper.md", "--details"]) == 0
    out = capsys.readouterr().out
    assert "Tables and figures        each counted from its legends is cited, and in the " \
        "order of its number" in out
    assert "Each table and figure counted from its legends is cited" in out


def test_the_section_claims_nothing_of_a_pointer_it_did_not_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """The fix-only round on f0bd603 of #837: a pointer past the legends of a paper that holds
    more pictures than they number is not checked, so the section does not say that nothing
    points at a figure the legends do not number."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "paper.md").write_text(
        "# Results\n\nIn Figure 1, Figure 2 and Figure 3.\n\nFigure 1. A\n\n![](a.png)\n\n"
        "Figure 2. B\n\n![](b.png)\n\n![](c.png)\n", encoding="utf-8")  # fmt: skip
    assert main(["audit", "paper.md"]) == 0
    out = capsys.readouterr().out
    assert "'Figure 3' past its figure legends was not checked" in out
    assert "nothing points at one the legends do not number" not in out
    assert "Each table and figure counted from its legends is cited, in the order of its " \
        "number." in out
    # The fix-only round on df69672: the figures were counted and held to their order, and
    # the editor is told only that a pointer past their legends was not checked.
    assert main(["audit", "paper.md", "--editor"]) == 0
    out = capsys.readouterr().out
    assert "could not be counted from their legends" not in out
    assert "Where a pointer past the legends was not checked" in out


def test_a_failure_of_the_check_is_recorded_and_leaves_the_words_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """A crash in reading the tables and figures is recorded as one, and G6 and G14 report
    as before."""
    from manuscript_guard.diagnostics import crashes

    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
    monkeypatch.chdir(tmp_path)
    recorded = []
    monkeypatch.setattr(crashes, "record", lambda exc, **kw: recorded.append((exc, kw)))

    def broken(*_args, **_kwargs):
        raise RuntimeError("a test")

    monkeypatch.setattr(displays, "of_files", broken)
    (tmp_path / "paper.md").write_text("# Results\n\nIn Table 1.\n\nTable 1. A\n",
                                       encoding="utf-8")  # fmt: skip
    assert main(["audit", "paper.md"]) == 0
    out = capsys.readouterr().out
    assert "Writing and language" in out and "Tables and figures" not in out
    assert [kw["name"] for _exc, kw in recorded] == ["G2 on the tables and figures"]
