"""`audit` reads anything a paper is written in, and what needs no outputs.

A LaTeX paper through its include tree, its tables as rows of cells; `--against` optional,
with the report saying at its top that nothing was compared; the report in sections, and as
JSON; G6 and G14 on a project made for the paper; G7's census of the reference list, and the
registries asked only with `--lookup`, here on a loopback port and nowhere else.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from manuscript_guard.audit import audit
from manuscript_guard.auditing import references as references_module
from manuscript_guard.auditing.references import census_of_text, markers_in
from manuscript_guard.cli import main
from manuscript_guard.lookup import run as lookup
from manuscript_guard.lookup.http import NoAnswer, Request, default_transport
from manuscript_guard.text.latex.structure import read_tree
from manuscript_guard.text.latex.tables import latex_tables

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
BS = chr(92)

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def tex(text: str) -> str:
    """LaTeX written with `!` for each backslash, so that none is lost on the way here."""
    return text.replace("!", BS)


#: Two numberings of one count, decimal from 1 ("1."), and one of bullets.
NUMBERINGS = (
    f"<w:numbering {NS}>"
    "<w:abstractNum w:abstractNumId='0'><w:lvl w:ilvl='0'><w:start w:val='1'/>"
    "<w:numFmt w:val='decimal'/><w:lvlText w:val='%1.'/></w:lvl></w:abstractNum>"
    "<w:abstractNum w:abstractNumId='1'><w:lvl w:ilvl='0'><w:start w:val='1'/>"
    "<w:numFmt w:val='bullet'/><w:lvlText w:val='-'/></w:lvl></w:abstractNum>"
    "<w:num w:numId='1'><w:abstractNumId w:val='0'/></w:num>"
    "<w:num w:numId='2'><w:abstractNumId w:val='1'/></w:num>"
    "<w:num w:numId='3'><w:abstractNumId w:val='0'/></w:num>"
    "</w:numbering>"
)


def make_docx(
    path: Path, paragraphs: list[str], heading: str | None = None,
    numbered: dict[str, str] | None = None, numberings: str = "",
) -> Path:  # fmt: skip
    """A .docx of `paragraphs`, `heading` styled as one, and each of `numbered` numbered by
    Word with the numbering it names (`NUMBERINGS`, or `numberings`), or with the
    paragraph properties it gives, where they start with `<`."""
    styles = (f"<w:styles {NS}><w:style w:type='paragraph' w:styleId='Heading1'>"
              "<w:name w:val='heading 1'/></w:style></w:styles>")  # fmt: skip
    body = ""
    for text in paragraphs:
        styled = "<w:pStyle w:val='Heading1'/>" if text == heading else ""
        num = (numbered or {}).get(text)
        if num is not None and num.startswith("<"):
            styled += num
        elif num is not None:
            styled += f"<w:numPr><w:ilvl w:val='0'/><w:numId w:val='{num}'/></w:numPr>"
        styled = f"<w:pPr>{styled}</w:pPr>" if styled else ""
        body += f"<w:p>{styled}<w:r><w:t xml:space='preserve'>{text}</w:t></w:r></w:p>"
    document = f"<?xml version='1.0'?><w:document {NS}><w:body>{body}</w:body></w:document>"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(zipfile.ZipInfo("word/document.xml", (2020, 1, 1, 0, 0, 0)), document)
        archive.writestr(zipfile.ZipInfo("word/styles.xml", (2020, 1, 1, 0, 0, 0)), styles)
        if numbered:
            archive.writestr(zipfile.ZipInfo("word/numbering.xml", (2020, 1, 1, 0, 0, 0)),
                             numberings or NUMBERINGS)  # fmt: skip
    return path


def _source(text: str):
    return read_tree({"paper.tex": text}, "paper.tex").sources[0]


# ---------------------------------------------------------------------- a LaTeX table's cells


TABLE = tex(
    "!documentclass{article}\n"
    "!begin{document}\n"
    "!begin{tabular}{lrr}\n"
    "!toprule\n"
    " & Cases (n = 40) & Controls (n = 40) !!\n"
    "!midrule\n"
    "Male & 12 (30.0!%) & !multicolumn{1}{c}{20 (50.0)} !![2pt]\n"
    "!multirow{2}{*}{Age} & 40 & 41 !! !cline{2-3}\n"
    "A !& B & !makecell{1!!2} & 3 !! % 4 & 5 !!\n"
    "!multicolumn{2}{l}{Total} & 81 !tabularnewline\n"
    "!bottomrule\n"
    "!end{tabular}\n"
    "!end{document}\n"
)


def test_a_latex_table_is_read_as_rows_of_cells_where_latex_splits_them() -> None:
    """A row at each `!!` and `!tabularnewline`, a cell at each `&`: not an escaped one, not
    one in a comment, not a `!!` inside braces. Rules are no row, a `!multicolumn` spans
    its columns, a `!multirow` prints its text, and the space after `!![2pt]` is not read."""
    [table] = latex_tables(_source(TABLE))
    assert [[(c.text, c.line, c.span) for c in row] for row in table] == [
        [("", 5, 1), ("Cases (n = 40)", 5, 1), ("Controls (n = 40)", 5, 1)],
        [("Male", 7, 1), ("12 (30.0%)", 7, 1), ("20 (50.0)", 7, 1)],
        [("Age", 8, 1), ("40", 8, 1), ("41", 8, 1)],
        [("A & B", 9, 1), ("1 2", 9, 1), ("3", 9, 1)],
        [("Total", 10, 2), ("81", 10, 1)],
    ]


def test_a_table_with_a_width_reads_its_rows_after_its_column_specification() -> None:
    text = tex("!begin{document}\n!begin{tabular*}{!linewidth}{@{}l{r}}\nA & 1 !!\n"
               "!end{tabular*}\n!end{document}\n")  # fmt: skip
    [table] = latex_tables(_source(text))
    assert [[c.text for c in row] for row in table] == [["A", "1"]]


def test_a_longtable_s_caption_is_a_row_and_its_repeated_head_is_read_once() -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on macros and tables drawn from files): a `longtable`'s caption is read as a row of it,
    and the head `!endhead` repeats on every page is read once, where it is typed."""
    text = tex("!documentclass{article}\n!usepackage{longtable}\n!begin{document}\n"
               "!begin{longtable}{lr}\n!caption{Reports in 2019, 333 of them}!!\n"
               "Name & Count !!\n!endhead\nMale & 12 !!\nFemale & 28 !!\n!end{longtable}\n"
               "!end{document}\n")  # fmt: skip
    [table] = latex_tables(_source(text))
    assert [[(c.text, c.line) for c in row] for row in table] == [
        [("Reports in 2019, 333 of them", 5)], [("Name", 6), ("Count", 6)],
        [("Male", 8), ("12", 8)], [("Female", 9), ("28", 9)]]  # fmt: skip


def test_a_number_a_macro_prints_or_a_table_drawn_from_a_file_is_not_read_there(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on macros and tables drawn from files): the 999 an author's macro prints is read where
    the macro is defined, not where it is used; the 555 of a file `!csvautotabular` or
    `!pgfplotstabletypeset` draws is not read, and the reader refuses the command."""
    (tmp_path / "out.csv").write_text("n\n7\n", encoding="utf-8")
    (tmp_path / "data.csv").write_text("a,b\nx,555\n", encoding="utf-8")
    paper = tmp_path / "paper.tex"
    paper.write_text(tex("!documentclass{article}\n!newcommand{!nrep}{999}\n!begin{document}\n"
                         "!section{Results}\nOf !nrep{} reports, 7 were serious, 12 not.\n"
                         "!end{document}\n"), encoding="utf-8")  # fmt: skip
    report = audit([paper], [tmp_path / "out.csv"])
    assert [(c.text, c.line) for c in report.unmatched] == [("999", 2), ("12", 5)]
    for command in ("csvautotabular", "pgfplotstabletypeset"):
        paper.write_text(tex("!documentclass{article}\n!begin{document}\n!section{Results}\n"
                             f"Of 7, 12 were not.\n!{command}{{data.csv}}\n!end{{document}}\n"),
                         encoding="utf-8")  # fmt: skip
        report = audit([paper], [tmp_path / "out.csv"])
        assert [(c.text, c.line) for c in report.unmatched] == [("12", 4)], command
        assert any(command in said and "prints a file no gate reads" in said
                   for said in report.unreadable), report.unreadable  # fmt: skip


# ---------------------------------------------------------------------------- a LaTeX paper


PAPER = tex(
    "!documentclass{article}\n"
    "!begin{document}\n"
    "!section{Results}\n"
    "Of 412 reports, the odds ratio was 2.10 !cite{smith}.\n"
    "!input{tables}\n"
    "!begin{thebibliography}{9}\n"
    "!bibitem{smith} Smith J. Lancet. 2019;393:100-10. doi:10.5555/fictional.1\n"
    "!end{thebibliography}\n"
    "!end{document}\n"
)
TABLES = tex(
    "!begin{tabular}{lr}\n"
    "& Cases (n = 40) !!\n"
    "Male & 12 (35.0!%) !!\n"
    "Female & 28 (70.0!%) !!\n"
    "!end{tabular}\n"
)


@pytest.fixture
def latex_paper(tmp_path: Path) -> Path:
    folder = tmp_path / "paper"
    folder.mkdir()
    (folder / "paper.tex").write_text(PAPER, encoding="utf-8")
    (folder / "tables.tex").write_text(TABLES, encoding="utf-8")
    (folder / "old-draft.tex").write_text("An old draft, 999 cases.\n", encoding="utf-8")
    (tmp_path / "out.csv").write_text("n,or\n412,2.10\n", encoding="utf-8")
    return folder


def test_a_latex_paper_is_read_through_the_files_it_inputs(latex_paper: Path) -> None:
    """Its numbers where they print, at the `.tex` line; its `thebibliography` cut and named;
    a file of the folder that nothing inputs passed over, not read."""
    report = audit([latex_paper / "paper.tex"], [latex_paper.parent / "out.csv"])
    assert {path.name for path in report.papers} == {"paper.tex", "tables.tex"}
    assert not [c for c in report.unmatched if c.source.name == "paper.tex"]
    assert ("tables.tex", 3, "12") in {(c.source.name, c.line, c.text) for c in report.unmatched}
    assert report.not_audited == ["paper.tex: lines 6-8, read as the reference list"]
    assert any("old-draft.tex" in said for said in report.passed_over)
    assert not any(c.text == "999" for c in report.unmatched)


def test_a_share_in_a_latex_table_is_held_to_its_denominator(latex_paper: Path) -> None:
    report = audit([latex_paper / "paper.tex"], None)
    off = [(d.source.name, d.line) for d in report.disagreements]
    assert off == [("tables.tex", 3)], report.disagreements


def test_rows_a_tabular_inputs_are_read_as_text_and_held_to_no_denominator(
    latex_paper: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on rows a tabular `!input`s): the rows xtable or esttab write to a file of their own are
    read where they stand, as text, and the 35.0% of 12 out of 40 is held to nothing, where
    the same rows typed in the tabular are (the test above)."""
    (latex_paper / "tables.tex").write_text(tex("!begin{tabular}{lr}\n& Cases (n = 40) !!\n"
                                                "!input{rows}\n!end{tabular}\n"),
                                            encoding="utf-8")  # fmt: skip
    (latex_paper / "rows.tex").write_text(tex("Male & 12 (35.0!%) !!\nFemale & 28 (70.0!%) !!\n"),
                                          encoding="utf-8")  # fmt: skip
    report = audit([latex_paper / "paper.tex"], [latex_paper.parent / "out.csv"])
    assert report.disagreements == []
    assert [(c.source.name, c.line, c.text) for c in report.unmatched] == [
        ("tables.tex", 2, "40"), ("rows.tex", 1, "12"), ("rows.tex", 1, "35.0%"),
        ("rows.tex", 2, "28"), ("rows.tex", 2, "70.0%")]  # fmt: skip


def test_in_a_folder_only_a_file_with_a_document_class_starts_a_paper(
    latex_paper: Path, capsys
) -> None:
    assert main(["audit", str(latex_paper), "--against", str(latex_paper.parent / "out.csv")]) == 0
    out = capsys.readouterr().out
    assert "Audited 2 file(s)" in out and "old-draft.tex" in out


def test_a_tex_with_a_document_class_anywhere_in_it_is_a_paper_of_its_own(
    tmp_path: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on a folder's entries): a standalone figure's file, and files whose `!documentclass`
    stands in a `!verb` or a `comment` environment, are each audited as a paper; a `.tex`
    with none is passed over."""
    (tmp_path / "main.tex").write_text(_document("Of 412."), encoding="utf-8")
    (tmp_path / "figure.tex").write_text(tex(
        "!documentclass{standalone}\n!usepackage{tikz}\n!begin{document}\n"
        "!begin{tikzpicture}!node{n = 999};!end{tikzpicture}\n!end{document}\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "notes.tex").write_text(
        tex("Start each paper with !verb|!documentclass{article}|; we had 888.\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "commented.tex").write_text(
        tex("!begin{comment}\n!documentclass{article}\n!end{comment}\nWe had 777.\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "plain.tex").write_text("We had 666.\n", encoding="utf-8")
    assert main(["audit", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Audited 4 file(s).")
    for name in ("commented.tex", "figure.tex", "main.tex", "notes.tex"):
        assert f"  {name}: no reference list was found" in out, name
    assert "plain.tex: no entry inputs it, so it was not read" in out


def test_a_folder_of_latex_with_no_document_class_has_nothing_to_audit(tmp_path: Path, capsys):
    (tmp_path / "part.tex").write_text("Of 412 reports.\n", encoding="utf-8")
    assert main(["audit", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "nothing to audit" in err and "part.tex" in err


def test_a_stretch_the_latex_reader_refuses_fails_strict(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.tex"
    paper.write_text(tex("!documentclass{article}\n!begin{document}\nOf 412.\n"
                         "!input{missing}\n!end{document}\n"), encoding="utf-8")  # fmt: skip
    assert main(["audit", str(paper)]) == 0
    assert main(["audit", str(paper), "--strict"]) == 1
    assert "missing" in capsys.readouterr().out


def _document(text: str) -> str:
    return tex(f"!documentclass{{article}}\n!begin{{document}}\n{text}\n!end{{document}}\n")


def test_two_documents_in_a_folder_are_two_papers_and_neither_is_refused(
    tmp_path: Path, capsys
) -> None:
    """Round 1 of #463: each of a folder's complete documents is an entry, read as one, and
    the other's `tex-second-document` refusal is no stretch that could not be read."""
    (tmp_path / "main.tex").write_text(_document("Of 412 reports."), encoding="utf-8")
    (tmp_path / "supplement.tex").write_text(_document("Of 40 cases."), encoding="utf-8")
    report = audit([tmp_path / "main.tex", tmp_path / "supplement.tex"], None)
    assert report.unreadable == []
    assert {path.name for path in report.papers} == {"main.tex", "supplement.tex"}
    assert main(["audit", str(tmp_path), "--strict"]) == 0
    assert "Could not read" not in capsys.readouterr().out


def test_a_passed_over_file_is_refused_nothing(tmp_path: Path, capsys) -> None:
    """Round 1 of #463: a `.tex` nothing inputs is not read, so what the reader would refuse
    in it is not counted; it is named as passed over."""
    (tmp_path / "main.tex").write_text(_document("Of 412 reports."), encoding="utf-8")
    (tmp_path / "notes.tex").write_text(tex("!catcode`@=11 Of 3.\n"), encoding="utf-8")
    report = audit([tmp_path / "main.tex"], None)
    assert report.unreadable == []
    assert [said.split(": ", 1)[1] for said in report.passed_over] == [
        "no entry inputs it, so it was not read; name it, or \\input it from the paper's main "
        "file"
    ]
    assert main(["audit", str(tmp_path / "main.tex"), "--strict"]) == 0


def test_a_file_a_class_inputs_is_the_class_text(tmp_path: Path) -> None:
    """Round 1 of #463: a journal's class inputs its list of journals, which is not the
    paper's; it is passed over as the class's, not as a file no entry inputs."""
    (tmp_path / "main.tex").write_text(tex("!documentclass{journal}\n!begin{document}\nOf 412."
                                           "\n!end{document}\n"), encoding="utf-8")  # fmt: skip
    (tmp_path / "journal.cls").write_text(tex("!input{journals}\n"), encoding="utf-8")
    (tmp_path / "journals.tex").write_text("Journal 1, Journal 2.\n", encoding="utf-8")
    report = audit([tmp_path / "main.tex"], None)
    [said] = report.passed_over
    assert said.endswith("journals.tex: a class or a package the paper loads inputs it, so it "
                         "is theirs and not the paper's text, and was not read"), said


# ---------------------------------------------------------------------------- no outputs


def test_without_outputs_nothing_is_compared_and_the_report_says_so(tmp_path: Path, capsys):
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nThe ratio was 9.99 (t = 2.0, df = 100, P = 0.9).\n",
                     encoding="utf-8")  # fmt: skip
    assert main(["audit", str(paper), "--strict"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].endswith("No outputs given: no number was compared with the "
                                        "analysis.")  # fmt: skip
    assert "What a match is worth" not in out and "NOT FOUND" not in out
    assert "=== Arithmetic ===" in out and "P" in out


def test_without_outputs_a_paper_with_no_number_still_fails_strict(tmp_path: Path) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nNothing here.\n", encoding="utf-8")
    assert main(["audit", str(paper), "--strict"]) == 1
    assert main(["audit", str(paper)]) == 0


def test_the_json_report_counts_what_strict_counts(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nThe ratio was 9.99, in 412 reports.\n", encoding="utf-8")
    outputs = tmp_path / "out.csv"
    outputs.write_text("n\n412\n", encoding="utf-8")
    assert main(["audit", str(paper), "--against", str(outputs), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] is False and said["compared"] is True
    counted = [f for f in said["findings"] if f["counted"]]
    assert [(f["section"], f["code"], f["line"]) for f in counted] == [
        ("Numbers in the outputs", "not-found", 3)
    ]
    assert said["what_a_match_is_worth"]["integers_1_100"] == 0.0
    assert main(["audit", str(paper), "--against", str(outputs), "--strict", "--json"]) == 1


# ------------------------------------------------------------- totals and small cells


TOTALS = """# Results

| Characteristic | Cases (n = 120) | Controls (n = 100) |
|---|---|---|
| Sex | | |
| Men | 60 | 50 |
| Women | <5 | 47 |
| Other | 56 | 3 |
| Total | 120 | 99 |
| Region | | |
| North | 70 (50.0) | 40 (50.0) |
| South | 70 (50.0) | 40 (50.0) |
"""


def test_a_total_off_categories_over_n_and_a_count_given_away_count_for_strict(
    tmp_path: Path, capsys
) -> None:
    """Exact arithmetic, which --strict counts (the author, 2026-10-28): the controls add up
    to 100 and their total prints 99; the regions add up to 140 of 120 cases; and the women
    held back are 4, which the total row gives away, where the minimum is 5."""
    paper = tmp_path / "paper.md"
    paper.write_text(TOTALS, encoding="utf-8")
    assert main(["audit", str(paper), "--minimum-cell-count", "5", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    counted = [(f["section"], f["code"], f["line"]) for f in said["findings"] if f["counted"]]
    assert counted == [
        ("Arithmetic", "sum-off", 9), ("Arithmetic", "over-header-n", 11),
        ("Small cells recoverable by subtraction", "count-recoverable", 7)]  # fmt: skip
    assert (said["counts"]["totals_off"], said["counts"]["over_header_n"],
            said["counts"]["recoverable"], said["counts"]["recoverable_by_n"]) == (1, 1, 1, 0)
    assert main(["audit", str(paper), "--strict"]) == 1
    out = capsys.readouterr().out
    assert "=== Small cells recoverable by subtraction ===" in out
    assert "<5 in row 'Women', column 'Cases (n = 120)' can only be 4" in out
    assert "No minimum given (--minimum-cell-count)" in out
    # Under a minimum of four, a count of four is no small cell.
    assert main(["audit", str(paper), "--minimum-cell-count", "4", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert "count-recoverable" not in {f["code"] for f in said["findings"]}


WEIGHTED = """# Results

| Characteristic | N = 12,765^1^ | Panel (n = 120) |
|---|---|---|
| Age group | | |
| 18-29 | 2,553 (20.0) | 30 (25.0) |
| 30-44 | 3,830 (30.0) | 30 (25.0) |
| 45-59 | 3,829 (30.0) | 30 (25.0) |
| 60 or over | 2,554 (20.0) | 30 (25.0) |
"""


def test_categories_over_their_n_by_no_more_than_rounding_are_a_note(
    tmp_path: Path, capsys
) -> None:
    """Basile, 2026-11-11, after the corpus of 52 real preprints (slug psych): a survey's
    weighted, rounded counts put its age groups at 12,766 under "N = 12,765^1^", and the
    audit failed it, and 23 others like it. One over the n of four categories is a note,
    which --strict does not count; three over is a failure, as before."""
    paper = tmp_path / "paper.md"
    paper.write_text(WEIGHTED, encoding="utf-8")
    assert main(["audit", str(paper), "--strict"]) == 0
    out = capsys.readouterr().out
    assert "BY NO MORE THAN ROUNDING WEIGHTED COUNTS CAN MAKE" in out
    assert "the gap may be rounding of weighted counts" in out
    assert "1 column over its n by no more than rounding" in out
    assert main(["audit", str(paper), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    [note] = [f for f in said["findings"] if f["code"] == "over-header-n"]
    assert (note["severity"], note["counted"], note["line"]) == ("info", False, 6)
    assert (said["counts"]["over_header_n"], said["counts"]["over_header_n_rounding"]) == (0, 1)
    # Three over four categories is beyond what rounding can make.
    paper.write_text(WEIGHTED.replace("2,554 (20.0)", "2,556 (20.0)"), encoding="utf-8")
    assert main(["audit", str(paper), "--strict"]) == 1
    out = capsys.readouterr().out
    assert "add up to 12768, more than its n = 12765" in out


def test_a_count_only_the_header_n_gives_away_is_listed_and_not_counted(
    tmp_path: Path, capsys
) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(TOTALS.replace("| Total | 120 | 99 |\n", "").replace("70 (50.0) | 40",
                                                                         "60 (50.0) | 40"),
                     encoding="utf-8")  # fmt: skip
    assert main(["audit", str(paper), "--strict"]) == 0
    out = capsys.readouterr().out
    assert "GIVEN AWAY BY ITS COLUMN'S N" in out and "can only be 4" in out
    # The JSON counts them apart, as the text does (round 1 of #469).
    assert main(["audit", str(paper), "--json"]) == 0
    counts = json.loads(capsys.readouterr().out)["counts"]
    assert (counts["recoverable"], counts["recoverable_by_n"]) == (0, 1)


def test_a_latex_tables_total_is_held_to_its_counts(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.tex"
    paper.write_text(tex(
        "!documentclass{article}\n!begin{document}\n!begin{tabular}{lrr}\n"
        " & Cases & Controls !!\n!midrule\nMen & 60 & 50 !!\nWomen & 40 & 47 !!\n"
        "!midrule\nTotal & 100 & 99 !!\n!end{tabular}\n!end{document}\n"), encoding="utf-8")
    assert main(["audit", str(paper), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert [(f["code"], f["line"]) for f in said["findings"] if f["code"] == "sum-off"] == [
        ("sum-off", 9)]


def test_a_minimum_below_one_is_refused(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(TOTALS, encoding="utf-8")
    assert main(["audit", str(paper), "--minimum-cell-count", "0"]) == 2
    assert "--minimum-cell-count is a whole number from 1" in capsys.readouterr().err
    # In the JSON as well, as docs/audit.md says of what cannot be asked.
    assert main(["audit", str(paper), "--minimum-cell-count", "0", "--json"]) == 2
    said = json.loads(capsys.readouterr().out)
    assert not said["ok"] and "--minimum-cell-count is a whole number from 1" in said["error"]


# ---------------------------------------------------------------------------- G6 and G14


WORDS = (
    "# Methods\n\nIn response to the reviewer, we added a sensitivity analysis. The color of "
    "the PDA was recorded.\n\n# Results\n\nThe color was recorded in 412 cases.\n"
)


def test_g6_and_g14_read_a_markdown_paper_at_its_own_path(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(WORDS, encoding="utf-8")
    assert main(["audit", str(paper), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    residue = [f for f in found if f["code"] == "revision-residue"]
    assert [(f["gate"], f["severity"], f["counted"], Path(f["path"]).name, f["line"])
            for f in residue] == [("G6", "warn", False, "paper.md", 3)]  # fmt: skip
    assert any(f["gate"] == "G14" and "PDA" in f["message"] for f in found), found
    assert not any("mg-audit-" in json.dumps(f) for f in found)


def test_a_place_a_finding_names_is_in_the_audited_file(tmp_path: Path, capsys) -> None:
    """G14 says where an abbreviation was defined first, and that place was a line of the
    project the audit makes for the paper: "it was defined at manuscript/main.md:3" of a
    paper called paper.md, and of one called main.md elsewhere. It names the paper now, at
    its own line."""
    paper = tmp_path / "paper.md"
    paper.write_text(
        "# Methods\n\nWe report the standard deviation (SD) of each score.\n\n"
        "# Results\n\nThe SD was small, and the standard deviation (SD) was stable.\n",
        encoding="utf-8",
    )
    assert main(["audit", str(paper), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    again = [f["message"] for f in found if f["gate"] == "G14" and "defined again" in f["message"]]
    assert again == ["SD is defined again; it was defined at paper.md:3"], found
    assert not any("main.md" in json.dumps(f) for f in found), found

    assert main(["audit", str(paper)]) == 0
    out = capsys.readouterr().out
    assert "it was defined at paper.md:3" in out and "main.md" not in out


def test_a_place_in_a_latex_tree_or_a_pdf_is_the_papers_own() -> None:
    """The entry of a LaTeX tree is staged as main.tex and is named by its own name, another
    file of the tree by its path in it; a line of a PDF's staged Markdown is the page and
    the line of its text, as the report says a PDF's place."""
    from manuscript_guard.auditing.gates import _relocated

    tree = _relocated({"main.tex": Path("/x/paper.tex"), "sections/intro.tex":
                       Path("/x/sections/intro.tex")})  # fmt: skip
    assert tree("SD was defined at manuscript/main.tex:12 and manuscript/sections/intro.tex:4"
                ) == "SD was defined at paper.tex:12 and sections/intro.tex:4"  # fmt: skip
    assert tree("in manuscript/main.tex.") == "in paper.tex."
    assert tree("(manuscript/main.tex:9).") == "(paper.tex:9)."
    assert tree("not manuscript/main.texts:3 nor my-manuscript/main.tex:3") == (
        "not manuscript/main.texts:3 nor my-manuscript/main.tex:3")
    pdf = _relocated({"main.md": Path("/x/paper.pdf")}, (1, 1, 1, 2, 7),
                     lambda line: f"page 1, line {line}")  # fmt: skip
    # The paper's own place, without its name again: the report names the paper above it.
    assert pdf("defined at manuscript/main.md:5") == "defined at page 1, line 7"


def test_a_place_in_a_docx_is_its_paragraph_and_one_outside_a_pdf_s_map_is_line_none() -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on places put back in the paper): a line of a converted .docx is said as its section and
    paragraph; the words a finding quotes are rewritten with the rest, "TODO: see
    manuscript/main.md" becoming "see paper.md"; and a staged line of a PDF outside the map
    reads "line None", where one inside it reads as its page and line."""
    from manuscript_guard.auditing.gates import _relocated
    from manuscript_guard.auditing.paragraphs import Paragraph, Paragraphs
    from manuscript_guard.auditing.pdf import PdfText, Place

    placed = Paragraphs((None, Paragraph("Methods", 3)))
    docx = _relocated({"main.md": Path("/x/paper.docx")}, (), placed.said)
    assert docx("defined at manuscript/main.md:2") == "defined at Methods, paragraph 3"
    assert docx("defined at manuscript/main.md:1") == "defined at line 1"
    quoted = _relocated({"main.md": Path("/x/paper.md")})
    assert quoted('it says "TODO: see manuscript/main.md"') == 'it says "TODO: see paper.md"'
    read = PdfText(Path("/x/paper.pdf"), "pdftotext", 1, "a\nb\n", (Place(1, 1), Place(1, 2)))
    pdf = _relocated({"main.md": Path("/x/paper.pdf")}, (1, 2), read.said)
    assert pdf("at manuscript/main.md:2") == "at page 1, line 2"
    assert pdf("at manuscript/main.md:9") == "at line None"


def test_a_place_in_a_latex_tree_is_named_by_its_path_in_the_tree(tmp_path: Path,
                                                                    capsys) -> None:
    """End to end, as round 1 of #545 asked (finding 4): G14 says where an abbreviation was
    defined first, in a file the entry of a LaTeX tree inputs, by that file's path in the
    tree, and no finding names the project the audit makes for the paper."""
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections" / "methods.tex").write_text(
        "\\section{Methods}\nWe report the standard deviation (SD) of each score.\n",
        encoding="utf-8",
    )
    paper = tmp_path / "paper.tex"
    paper.write_text(
        "\\documentclass{article}\n\\begin{document}\n\\input{sections/methods}\n"
        "\\section{Results}\nThe SD was small, and the standard deviation (SD) was stable.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    assert main(["audit", str(paper), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    again = [f["message"] for f in found if f["gate"] == "G14" and "defined again" in f["message"]]
    assert again == ["SD is defined again; it was defined at sections/methods.tex:2"], found
    assert not any("main.tex" in json.dumps(f) for f in found), found


def test_submission_residue_and_english_are_what_check_reads(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(WORDS, encoding="utf-8")
    assert main(["audit", str(paper), "--json", "--submission-residue",
                 "--english", "british", "--strict"]) == 0  # fmt: skip
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [f["severity"] for f in found if f["code"] == "revision-residue"] == ["fail"]
    spelt = [f for f in found if f["gate"] == "G14" and "color" in f["message"]]
    assert spelt and all(not f["counted"] for f in spelt), found


@needs_pandoc
def test_g6_and_g14_read_a_docx_as_init_from_converts_it(tmp_path: Path, capsys) -> None:
    (tmp_path / "paper.md").write_text("# Methods\n\nIn response to the reviewer, we added 12 "
                                       "cases.\n", encoding="utf-8")  # fmt: skip
    subprocess.run(["pandoc", "paper.md", "-o", "paper.docx"], cwd=tmp_path, check=True,
                   timeout=120)  # fmt: skip
    assert main(["audit", str(tmp_path / "paper.docx"), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["findings"]
    residue = [f for f in found if f["code"] == "revision-residue"]
    assert [Path(f["path"]).name for f in residue] == ["paper.docx"], found


def test_without_pandoc_a_docx_is_not_converted_and_says_so(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.build import document

    def absent() -> str:
        raise document.BuildError("pandoc is not on PATH")

    monkeypatch.setattr(document, "pandoc", absent)
    paper = make_docx(tmp_path / "paper.docx", ["In response to the reviewer, 12 cases."])
    assert main(["audit", str(paper)]) == 0
    out = capsys.readouterr().out
    assert "G6 and G14 were not run on paper.docx" in out and "pandoc" in out
    # The note is audit's, not `init --from`'s (round 1 of #463).
    assert ("pandoc is not on PATH; audit needs it to convert paper.docx to the text G6 and "
            "G14 read") in out and "init needs it" not in out  # fmt: skip


# ---------------------------------------------------------------------------- G7's census


NUMBERED = (
    "# Results\n\nThe rate rose [1], as before [2, 4], with a median of 64 [55-72] days [5].\n\n"
    "# References\n\n"
    "1. Smith J. A cohort. Lancet. 2019;393:100-10. doi:10.5555/fictional.1\n"
    "2. Jones K. A trial. BMJ 2020;370:m1. PMID: 31000001\n"
    "3. Brown L. A note. Drug Saf. 2021;44:1-2.\n"
    "4. Green M. A review. Pharmacoepidemiol Drug Saf. 2018;27:3-4.\n"
)


def test_a_numbered_list_is_held_to_the_citations_by_number(tmp_path: Path) -> None:
    """[5] cites what the list does not hold, entry 3 is cited nowhere, and the interval after
    the median is no citation."""
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    [census] = audit([paper], None).references
    assert (len(census.entries), census.dois, census.pmids, census.style) == (4, 1, 1, "numbered")
    assert [(p.code, p.line) for p in census.problems] == [
        ("citation-beyond-list", 3), ("entry-never-cited", 9)
    ]
    assert "[5] cites entry 5" in census.problems[0].message


@pytest.mark.parametrize("rule", ["---", "***", "___", "- - -", "   * * *"])
def test_a_thematic_break_ends_the_reference_list(tmp_path: Path, rule: str) -> None:
    """A block after a rule under the list, a note on where the numbers came from, was read
    as one more entry with no number, so the list was "not numbered" and no citation was
    held to it, and nothing said so. A rule ends the list, as a heading does, and what
    follows it is the paper's text again."""
    paper = tmp_path / "paper.md"
    paper.write_text(
        "# Results\n\nThe rate rose [1], as before [2, 4].\n\n# References\n\n"
        "[1] Smith J. A cohort. Lancet. 2019;393:100-10.\n\n"
        "[2] Jones K. A trial. BMJ 2020;370:m1.\n\n"
        "[3] Brown L. A note. Drug Saf. 2021;44:1-2.\n\n"
        f"{rule}\n\n"
        "- Every number above is rendered from the saved results, commit 1234567.\n",
        encoding="utf-8",
    )
    [census] = audit([paper], None).references
    assert (len(census.entries), census.style) == (3, "numbered")
    assert [(p.code, p.line) for p in census.problems] == [
        ("citation-beyond-list", 3), ("entry-never-cited", 11)
    ]


def test_a_setext_heading_s_underline_ends_no_list_it_opens() -> None:
    """The dashes under a setext `References` are its underline, not a thematic break: read
    as one, the heading ended its own list there, the entries' numbers were read as prose
    and G7 was given an empty list (review of #553). Indented four spaces, `---` is code."""
    from manuscript_guard.audit import bibliography_spans

    entry = "1. Smith J. A cohort. Lancet. 2019;393:100-10.\n"
    assert bibliography_spans("References\n----------\n\n" + entry) == [(0, 4)]
    assert bibliography_spans("# References\n\n" + entry + "\n    ---\n\n" + entry) == [(0, 7)]


_ENTRIES = ("1. Smith J. A cohort. Lancet. 2019;393:100-10.",
            "2. Jones K. A trial. BMJ 2020;370:m1.", "3. Brown L. A note. Drug Saf. 2021;44:1-2.",
            "4. Green M. A review. Pharmacoepidemiol Drug Saf. 2018;27:3-4.")  # fmt: skip
_ONE, _REST = _ENTRIES[0], "\n".join(_ENTRIES[1:])


@pytest.mark.parametrize(
    ("listed", "span", "numbers"),
    [
        ("# References\n***\n" + "\n".join(_ENTRIES), (0, 1), []),
        (f"# References\n\n{_ONE}\n{_ENTRIES[1]}\n\n---\n\n" + "\n".join(_ENTRIES[2:]), (0, 5),
         [1, 2]),
        (f"# References\n\n{_ONE}\n- - -\n{_REST}", (0, 8), [1, 2, 3, 4]),
        ("# References\n---\n" + "\n".join(_ENTRIES), (0, 7), [None, 1, 2, 3, 4]),
        (f"# References\n\n{_ONE}\n{_ENTRIES[1]}\n---\n" + "\n".join(_ENTRIES[2:]), (0, 3), [1]),
        ("# References\n\n-----  -----\n\n" + "\n".join(_ENTRIES), (0, 2), []),
    ],
    ids=["a rule right under the heading", "a rule between two groups",
         "a spaced rule directly under an entry", "a rule directly under the heading",
         "a plain rule directly under entry 2", "a simple table's rule"],
)
def test_where_a_dashed_or_starred_line_ends_a_markdown_reference_list(
    tmp_path: Path, listed: str, span: tuple[int, int], numbers: list[int | None]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A Markdown reference list ends at any line shaped
    as a thematic break"): `***` right under the heading leaves the list empty; a rule
    between two groups ends it at the first, and a citation of an entry after it is beyond
    the list; a dash line directly under a line of text ends nothing, a spaced `- - -` under
    an entry or `---` under the heading, and the list runs on to the next heading, the
    `---` read as an entry with no number, as before #553; a plain `---` under entry 2 makes
    it a setext heading, and entries 2 to 4 are prose; a simple table's rule after a blank
    line ends the list there."""
    from manuscript_guard.audit import bibliography_spans

    text = f"{listed}\n\n# Appendix\n\nText.\n"
    assert bibliography_spans(text) == [span]
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\nThe rate rose [1, 2, 3, 4].\n\n{text}", encoding="utf-8")
    [census] = audit([paper], None).references
    assert [entry.number for entry in census.entries] == numbers
    beyond = [p.line for p in census.problems if p.code == "citation-beyond-list"]
    assert beyond == ([3] if numbers in ([1], [1, 2]) else [])


def test_the_entries_under_a_simple_table_s_rule_are_read_as_the_paper_s_text(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A Markdown reference list ends at any line shaped
    as a thematic break"): a simple table's dashed rule under the heading, after a blank
    line, ends the list there, and the years, volumes and pages of the entries below it are
    compared as the paper's numbers: a false alarm. Pandoc 3.9.0.2 reads this as a Table."""
    outputs = tmp_path / "out.json"
    outputs.write_text('{"n": 77}', encoding="utf-8")
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nWe saw 77.\n\n# References\n\n-----  -----\n"
                     + "\n".join(_ENTRIES[:2]) + "\n-----  -----\n\n# Appendix\n\nText.\n",
                     encoding="utf-8")  # fmt: skip
    report = audit([paper], [outputs])
    assert report.not_audited == ["paper.md: lines 5-6, read as the reference list"]
    assert [(c.text, c.line) for c in report.unmatched] == [("2019;393:100-10", 8),
                                                           ("2020;370:m1", 9)]  # fmt: skip
    assert report.reference_like == []


def test_a_horizontal_line_word_draws_ends_no_reference_list(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A Markdown reference list ends at any line shaped
    as a thematic break"): a .docx has no thematic break in the text the audit reads, and a
    paragraph's bottom border, the line Word draws for `---`, ends nothing."""
    ruled = ("<w:p><w:pPr><w:pBdr><w:bottom w:val='single' w:sz='6' w:space='1' w:color='auto'/>"
             "</w:pBdr></w:pPr></w:p>")  # fmt: skip
    entries = [e.split(". ", 1)[1] for e in _ENTRIES]
    paper = make_docx(tmp_path / "paper.docx", ["The rate rose [1, 2, 3, 4].", "References",
                                                *entries], heading="References")  # fmt: skip
    with zipfile.ZipFile(paper) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    second = f"<w:t xml:space='preserve'>{entries[1]}</w:t></w:r></w:p>".encode()
    assert parts["word/document.xml"].count(second) == 1
    parts["word/document.xml"] = parts["word/document.xml"].replace(second, second + ruled.encode())
    with zipfile.ZipFile(paper, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    [census] = audit([paper], None).references
    assert len(census.entries) == 4


SMITH, JONES = "Smith J. A cohort. Lancet. 2019;393:100-10.", "Jones K. A trial. BMJ 2020;370:m1."


def test_a_docx_list_word_numbers_is_numbered_by_place(tmp_path: Path) -> None:
    paper = make_docx(tmp_path / "paper.docx", ["The rate rose [1, 3].", "References", SMITH,
                                                JONES], heading="References",
                      numbered={SMITH: "1", JONES: "1"})  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == "numbered by place"
    # A .docx is read a paragraph to a line, after the line its body opens with.
    assert [(p.code, p.line) for p in census.problems] == [
        ("citation-beyond-list", 2), ("entry-never-cited", 5)
    ]


@pytest.mark.parametrize(
    "numbered",
    [None, {SMITH: "2", JONES: "2"}, {SMITH: "1", JONES: "2"},
     {"Methods.": "3", SMITH: "1", JONES: "1"}],
    ids=["not numbered", "bullets", "two numberings", "a count begun before the list"],
)
def test_a_bracket_in_the_text_numbers_no_list_word_does_not_count(tmp_path: Path,
                                                                   numbered) -> None:  # fmt: skip
    """Round 1 of #463: one bracketed number in an author-year paper, `range [0, 100]`, made
    every entry "cited nowhere". A list is numbered by place only where Word counts it 1, 2,
    3; numberings 1 and 3 share a count, so 3 numbering the Methods begins it there."""
    paper = make_docx(tmp_path / "paper.docx", ["Methods.", "Scores range [0, 100] (Smith "
                                                "2019).", "References", SMITH, JONES],
                      heading="References", numbered=numbered)  # fmt: skip
    [census] = audit([paper], None).references
    assert (census.style, census.problems) == ("not numbered", [])


def _numbering(level: str, linked: str = "", lower: str = "") -> str:
    """One numbering of one abstract numbering: its level 0 as `level` says, a link to a
    numbering style, and a level 1 below it."""
    return (f"<w:numbering {NS}><w:abstractNum w:abstractNumId='0'>{linked}<w:lvl w:ilvl='0'>"
            f"{level}</w:lvl>{lower}</w:abstractNum><w:num w:numId='1'><w:abstractNumId "
            "w:val='0'/></w:num></w:numbering>")  # fmt: skip


_DECIMAL = "<w:start w:val='1'/><w:numFmt w:val='decimal'/><w:lvlText w:val='%1.'/>"
_LEVEL_1 = ("<w:lvl w:ilvl='1'><w:start w:val='1'/><w:numFmt w:val='decimal'/>"
            "<w:lvlText w:val='%2)'/></w:lvl>")  # fmt: skip


@pytest.mark.parametrize(
    ("numberings", "methods", "style"),
    [
        (_numbering(_DECIMAL), None, "numbered by place"),
        (_numbering(_DECIMAL.replace("decimal", "lowerLetter")), None, "not numbered"),
        (_numbering(_DECIMAL.replace("'1'", "'2'")), None, "not numbered"),
        (_numbering(_DECIMAL, "<w:numStyleLink w:val='RefList'/>"), None, "not numbered"),
    ],
    ids=["decimal from 1", "letters", "from 2", "linked to a numbering style"],
)
def test_a_docx_list_is_numbered_by_place_only_by_a_decimal_count_from_one(
    tmp_path: Path, numberings: str, methods: str | None, style: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on the census): a numbering in another format, from another start, or linked to a
    numbering style is taken for none, and the list is counted and not held to the text's
    numbers."""
    numbered = {SMITH: "1", JONES: "1", **({"Methods.": methods} if methods else {})}
    paper = make_docx(tmp_path / "paper.docx", ["Methods.", "The rate rose [1, 3].",
                                                "References", SMITH, JONES],
                      heading="References", numbered=numbered, numberings=numberings)  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == style
    held = [("citation-beyond-list", 3), ("entry-never-cited", 6)]
    assert [(p.code, p.line) for p in census.problems] == (held if style != "not numbered" else [])


@pytest.mark.parametrize(("above", "style"), [("restarted", "not numbered"),
                                              ("not restarted", "not numbered"),
                                              ("", "numbered by place")])  # fmt: skip
def test_a_level_a_paragraph_above_restarts_is_not_looked_at(
    tmp_path: Path, above: str, style: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on the census): the entries are numbered at level 1, and so is a paragraph with words
    higher up. A paragraph at level 0 between them restarts level 1, so Word prints the
    entries 1 and 2, but only the count is compared: the paragraph above is in it, and the
    list is taken for not numbered. With no "Step." between, Word prints 2) and 3), and "not
    numbered" is right. With nothing above, the list is numbered by place."""
    level_1 = "<w:numPr><w:ilvl w:val='1'/><w:numId w:val='1'/></w:numPr>"
    level_0 = "<w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr>"
    numbered = {SMITH: level_1, JONES: level_1}
    if above:
        numbered |= {"Methods.": level_1}
    if above == "restarted":
        numbered |= {"Step.": level_0}
    paper = make_docx(tmp_path / "paper.docx", ["Methods.", "Step.", "The rate rose [1, 3].",
                                                "References", SMITH, JONES],
                      heading="References", numbered=numbered,
                      numberings=_numbering(_DECIMAL, lower=_LEVEL_1))  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == style
    held = [("citation-beyond-list", 4), ("entry-never-cited", 7)]
    assert [(p.code, p.line) for p in census.problems] == ([] if above else held)


#: Two numberings of one abstract numbering, the second restarting its level at 1.
_RESTARTED = (f"<w:numbering {NS}><w:abstractNum w:abstractNumId='0'><w:lvl w:ilvl='0'>"
              f"{_DECIMAL}</w:lvl></w:abstractNum><w:num w:numId='1'><w:abstractNumId "
              "w:val='0'/></w:num><w:num w:numId='2'><w:abstractNumId w:val='0'/><w:lvlOverride "
              "w:ilvl='0'><w:startOverride w:val='1'/></w:lvlOverride></w:num></w:numbering>")


@pytest.mark.parametrize(("methods", "style"), [("2", "not numbered"),
                                                ("1", "numbered by place")])  # fmt: skip
def test_a_paragraph_above_in_the_numbering_that_restarts_the_list_s_level_begins_its_count(
    tmp_path: Path, methods: str, style: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on the census): a paragraph with words above the list, numbered in the same numbering
    where it restarts the level, begins the count, and the list is not held to the text's
    numbers; numbered in the other numbering of that abstract numbering, it does not."""
    paper = make_docx(tmp_path / "paper.docx", ["Methods.", "The rate rose [1, 3].",
                                                "References", SMITH, JONES],
                      heading="References", numbered={"Methods.": methods, SMITH: "2",
                                                      JONES: "2"},
                      numberings=_RESTARTED)  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == style
    held = [("citation-beyond-list", 3), ("entry-never-cited", 6)]
    assert [(p.code, p.line) for p in census.problems] == (held if style != "not numbered" else [])


_LIST = ("# References\n\n1. Smith J. A cohort. Lancet. 2019;393:100-10.\n"
         "2. Jones K. A trial. BMJ 2020;370:m1.\n3. Brown L. A note. Drug Saf. 2021;44:1-2.\n")
_FIRST = "1. Smith J. A cohort. Lancet. 2019;393:100-10.\n2. Jones K. A trial. BMJ 2020;370:m1.\n"
_SECOND = "1. Brown L. A note. Drug Saf. 2021;44:1-2.\n2. Green M. A review. J Ex. 2018;27:3-4.\n"


@pytest.mark.parametrize(
    ("text", "markers", "numbers", "problems"),
    [
        ("It rose^1^ and fell^2^, as before [3].\n\n" + _LIST, 1, [1, 2, 3],
         [("entry-never-cited", 7), ("entry-never-cited", 8)]),
        ("It rose (1) and fell (2), as before [3].\n\n" + _LIST, 1, [1, 2, 3],
         [("entry-never-cited", 7), ("entry-never-cited", 8)]),
        ("It rose [1, 2, 3], by equation [4].\n\n" + _LIST, 2, [1, 2, 3],
         [("citation-beyond-list", 3)]),
        (f"It rose [1, 2, 3, 4].\n\n# References\n\n{_FIRST}\n{_SECOND}", 1, [1, 2, 3, 4], []),
        (f"It rose [1, 2, 3, 4].\n\n# References\n\n{_FIRST}\nFurther reading:\n\n{_SECOND}", 1,
         [1, 2, None, 1, 2], []),
        ("It rose [1, 2].\n\n# References\n\n1. Smith J. A cohort.\nLancet. 2019;393:100-10.\n"
         "2. Jones K. A trial.\nBMJ 2020;370:m1.\n", 1, [1, 2], []),
        ("It rose [1, 2].\n\n# References\n\nSmith J. A cohort.\nLancet. 2019;393:100-10.\n"
         "Jones K. A trial.\nBMJ 2020;370:m1.\n", 1, [None], []),
    ],
    ids=["superscript", "in parentheses", "an equation's number", "two lists apart",
         "two lists with a line between", "wrapped, each numbered", "wrapped, not numbered"],
)
def test_what_the_census_reads_as_a_citation_and_an_entry(
    tmp_path: Path, text: str, markers: int, numbers: list[int | None], problems: list
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on the census): a citation in superscript or in parentheses is not read, and an
    equation's `[4]` is; two lists each numbered from 1 are read as one, renumbered on, or
    with the line between them an entry, so not numbered; an entry wrapped over lines is one
    only where each starts with its number."""
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\n{text}", encoding="utf-8")
    [census] = audit([paper], None).references
    assert (census.markers, [entry.number for entry in census.entries]) == (markers, numbers)
    assert [(p.code, p.line) for p in census.problems] == problems


def test_a_list_found_by_its_entries_shape_alone_is_not_counted(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on the census): with no heading over it, a list is not counted, and `[3]` beyond it is
    not said."""
    paper = tmp_path / "paper.md"
    paper.write_text("It rose [1, 3].\n\n" + _FIRST, encoding="utf-8")
    [census] = audit([paper], None).references
    assert (census.entries, census.problems) == ((), [])
    assert census.note == "no reference list was found under a heading, so none was counted"


def _numbered_cell(text: str) -> str:
    props = "<w:pPr><w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr></w:pPr>"
    return (f"<w:tbl><w:tr><w:tc><w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p></w:tc></w:tr>"
            "</w:tbl>")  # fmt: skip


@pytest.mark.parametrize(("in_a_cell", "style"), [(True, "numbered by place"),
                                                  (False, "not numbered")])  # fmt: skip
def test_a_paragraph_word_numbers_in_a_table_s_cell_is_given_no_count(
    tmp_path: Path, in_a_cell: bool, style: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on a paragraph in a table's cell): one numbered in the list's count above the list does
    not stop the list being numbered by place, and its entries are 1 and 2, where the same
    paragraph outside a table begins the count above the list."""
    paper = make_docx(tmp_path / "paper.docx", ["The rate rose [1, 3].", "Step one.",
                                                "References", SMITH, JONES],
                      heading="References", numbered={"Step one.": "1", SMITH: "1",
                                                      JONES: "1"})  # fmt: skip
    if in_a_cell:
        with zipfile.ZipFile(paper) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        step = ("<w:p><w:pPr><w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr></w:pPr>"
                "<w:r><w:t xml:space='preserve'>Step one.</w:t></w:r></w:p>")  # fmt: skip
        document = parts["word/document.xml"].decode("utf-8")
        assert step in document
        parts["word/document.xml"] = document.replace(step, _numbered_cell("Step one.")).encode()
        with zipfile.ZipFile(paper, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
    [census] = audit([paper], None).references
    assert census.style == style
    if in_a_cell:
        assert [entry.number for entry in census.entries] == [1, 2]
        assert [p.code for p in census.problems] == ["citation-beyond-list", "entry-never-cited"]


@pytest.mark.parametrize("cited", ["We found 2 [1,3], as did another [2].",
                                   "We found 2 [1,3].",
                                   "We found 2 studies [1,3], as did another [2]."])  # fmt: skip
def test_a_citation_enclosing_the_number_before_it_cites_its_entries(
    tmp_path: Path, cited: str
) -> None:
    """`found 2 [1,3]` is read as an interval after its value, and entries 1 and 3 were
    reported as cited nowhere (round 1 of #463; F10 of the 2026-11-09 triage). A bracket
    whose numbers are all entries of the list cites them all the same (Basile,
    2026-12-09)."""
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\n{cited}\n\n{_LIST}", encoding="utf-8")
    [census] = audit([paper], None).references
    never = [8] if "[2]" not in cited else []
    assert [(p.code, p.line) for p in census.problems] == [("entry-never-cited", n) for n in never]


def test_an_interval_of_entries_numbers_counts_them_cited(tmp_path: Path) -> None:
    """A known gap (Known gaps, "What `audit` reads of a LaTeX paper", its point on a
    citation that encloses the number before it): a real interval whose bounds are entries
    of the list, a median of 2 [1-3], counts those entries as cited, so one of them that
    nothing cites is not reported; an interval that names a number the list does not hold
    cites nothing."""
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\nThe median was 2 [1-3] days.\n\n{_LIST}", encoding="utf-8")
    [census] = audit([paper], None).references
    assert census.problems == []
    paper.write_text(f"# Results\n\nThe median was 2 [1-4] days [2].\n\n{_LIST}",
                     encoding="utf-8")  # fmt: skip
    [census] = audit([paper], None).references
    assert [(p.code, p.line) for p in census.problems] == [("entry-never-cited", 7),
                                                           ("entry-never-cited", 9)]  # fmt: skip


@pytest.mark.parametrize(
    "cited",
    ["As shown before (4).", "As shown before.^4^", "As shown before.<sup>4</sup>"],
)
def test_an_interval_of_entries_numbers_holds_no_paper_cited_another_way(
    tmp_path: Path, cited: str
) -> None:
    """Round 1 of #1007: in a paper that cites in parentheses or raised numbers, a median
    of 2 [1-3] is the only bracket of whole numbers. It counted entries 1 to 3 as cited
    and then held the list to it, reporting each other entry as cited nowhere, where
    nothing was said before. A bracket read as an interval holds the list to nothing: it
    only counts where the text has bracketed citations, or cites nothing at all."""
    more = "4. Green M. A review. J Ex. 2018;27:3-4.\n5. White N. A letter. JAMA 2017;1:2.\n"
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\n{cited} The median stay was 2 [1-3] days.\n\n{_LIST}{more}",
                     encoding="utf-8")  # fmt: skip
    [census] = audit([paper], None).references
    assert census.problems == []


def test_a_docx_whose_last_heading_is_the_reference_list_is_counted(tmp_path: Path) -> None:
    """Round 1 of #463: an empty list under a final heading, with `[1]` in the text, raised
    ValueError on `max()` of no entries."""
    paper = make_docx(tmp_path / "paper.docx", ["Text [1].", "References"],
                      heading="References")  # fmt: skip
    [census] = audit([paper], None).references
    assert (census.entries, census.problems) == ((), [])


def test_an_author_year_list_is_counted_and_not_held_to_numbers(tmp_path: Path) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nThe rate rose (Smith 2019) [7].\n\n# References\n\n"
                     "Smith, J. (2019). A cohort. Lancet, 393, 100.\n", encoding="utf-8")
    [census] = audit([paper], None).references
    assert (len(census.entries), census.style, census.problems) == (1, "not numbered", [])


@pytest.mark.parametrize(
    ("typed", "numbers"),
    [(("1.", "2.", "3."), [1, 2, 3]), (("1.", "1.", "1."), [1, 2, 3]),
     (("4.", "4.", "4."), [4, 5, 6]), (("1.", "1)", "1)"), [1, 1, 2]),
     (("1" + BS + ".", "2" + BS + ".", "3" + BS + "."), [1, 2, 3]),
     (("1" + BS + ".", "1" + BS + ".", "3" + BS + "."), [1, 1, 3])],
    ids=["typed in order", "1. on every entry", "from 4", "a new stop starts a new list",
         "escaped by pandoc", "escaped, printed as typed"],
)
def test_a_markdown_list_is_numbered_as_pandoc_prints_it(tmp_path: Path, typed, numbers) -> None:
    """Round 1 of #463: a list numbered `1.` on every entry is 1, 2, 3, as pandoc prints it,
    where it was held as one entry; and a number pandoc escaped, `1!.`, is read as typed."""
    paper = tmp_path / "paper.md"
    listed = "\n".join(f"{stop} Author {at}. A work. J Ex. 2019;1:1-2."
                       for at, stop in enumerate(typed))  # fmt: skip
    paper.write_text(f"# Results\n\nIt rose [1-3].\n\n# References\n\n{listed}\n",
                     encoding="utf-8")  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == "numbered"
    assert [entry.number for entry in census.entries] == numbers


@pytest.mark.parametrize(
    "written",
    ["[10.5555/fictional.1](https://doi.org/10.5555/fictional.1)",
     "(doi:10.5555/fictional.1).", "https://doi.org/10.5555/fictional.1;",
     "[https://doi.org/10.5555/fictional.1](https://doi.org/10.5555/fictional.1)"],
    ids=["a link's text", "in brackets", "before a stop", "a link to itself"],
)
def test_a_doi_ends_where_the_sentence_takes_over(written: str) -> None:
    """Round 1 of #463: `_DOI` ran on through `](`, and the DOI looked up was none."""
    assert references_module.identifiers(f"Smith J. A cohort. {written}") == (
        ("10.5555/fictional.1",), ()
    )


def test_a_doi_keeps_the_brackets_it_opens() -> None:
    doi = "10.1016/s0140-6736(19)30000-0"
    assert references_module.identifiers(f"Lancet. ({doi})") == ((doi,), ())


def test_a_bibitem_is_reported_in_the_file_that_holds_it(tmp_path: Path, capsys) -> None:
    """Round 1 of #463: a `thebibliography` in a file the paper inputs had its lines shown
    against the paper's main file."""
    (tmp_path / "main.tex").write_text(_document("See !cite{a}.\n!input{refs}"),
                                       encoding="utf-8")  # fmt: skip
    (tmp_path / "refs.tex").write_text(tex("!begin{thebibliography}{9}\n!bibitem{a} A.\n"
                                           "!bibitem{x} X.\n!end{thebibliography}\n"),
                                       encoding="utf-8")  # fmt: skip
    [census] = audit([tmp_path / "main.tex"], None).references
    assert [(p.code, p.path.name, p.line) for p in census.problems] == [
        ("entry-never-cited", "refs.tex", 3)
    ]
    assert main(["audit", str(tmp_path / "main.tex"), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)["findings"]
    assert [(Path(f["path"]).name, f["line"]) for f in said
            if f["code"] == "entry-never-cited"] == [("refs.tex", 3)]  # fmt: skip
    assert main(["audit", str(tmp_path / "main.tex")]) == 0
    assert "refs.tex line 3: \\bibitem{x} is cited nowhere" in capsys.readouterr().out


def test_an_entry_not_looked_up_is_placed_in_the_file_that_holds_it(tmp_path: Path, registries,
                                                                   capsys) -> None:  # fmt: skip
    """The review of #632: an entry of a `thebibliography` in an input file, not looked up,
    is placed in that file, as its problems are."""
    (tmp_path / "main.tex").write_text(_document("See !cite{a}.\n!input{refs}"),
                                       encoding="utf-8")  # fmt: skip
    (tmp_path / "refs.tex").write_text(tex("!begin{thebibliography}{9}\n!bibitem{a} A.\n"
                                           "!bibitem{x} X.\n!end{thebibliography}\n"),
                                       encoding="utf-8")  # fmt: skip
    assert main(["audit", str(tmp_path / "main.tex"), "--lookup"]) == 0
    out = capsys.readouterr().out
    assert "      refs.tex line 2: " in out and "      refs.tex line 3: " in out, out
    assert registries.seen == []


def test_an_interval_after_its_value_is_no_citation() -> None:
    assert markers_in("a median of 64 [55-72] and [3]", [(15, 22)]) == [(1, "[3]", [3])]


def test_with_no_list_under_a_heading_nothing_is_counted(tmp_path: Path) -> None:
    census = census_of_text(tmp_path / "p.md", "Text [1].\n", [], "Text [1].\n", [], docx=False)
    assert census.entries == () and "no reference list" in census.note


def test_a_latex_cite_is_held_to_the_bibitems(tmp_path: Path) -> None:
    paper = tmp_path / "paper.tex"
    paper.write_text(tex("!documentclass{article}\n!begin{document}\nSee !cite{a,b}.\n"
                         "!begin{thebibliography}{9}\n!bibitem{a} A.\n!bibitem{c} C.\n"
                         "!end{thebibliography}\n!end{document}\n"), encoding="utf-8")
    [census] = audit([paper], None).references
    assert [(p.code, p.line) for p in census.problems] == [
        ("citation-not-listed", 3), ("entry-never-cited", 6)
    ]


# ---------------------------------------------------------------------------- G7's lookup


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.seen.append(self.path)
        name = self.path.strip("/").split("/")[0].split("?")[0]
        status, data = self.server.answers.get(name, (404, {}))
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def log_message(self, *args) -> None:
        pass


DOI = "10.5555/fictional.1"
PACER = lookup.Pacer
RETRACTED = {
    "status": "ok", "message-type": "work",
    "message": {"DOI": DOI, "type": "journal-article", "title": ["A cohort"],
                "updated-by": [{"type": "retraction", "DOI": "10.5555/notice",
                                "updated": {"date-parts": [[2022, 1, 2]]}}]},
}  # fmt: skip


@pytest.fixture
def registries(monkeypatch: pytest.MonkeyPatch):
    """A loopback server standing in for Crossref, OpenAlex and PubMed, which the audit is
    pointed at: no test reaches a registry."""
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    except OSError as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"cannot listen on a loopback port: {exc}")
    httpd.seen = []
    httpd.answers = {
        "crossref": (200, RETRACTED),
        "openalex": (200, {"id": "W1", "is_retracted": True, "title": "A cohort"}),
        "pubmed": (200, {"header": {"type": "esummary"}, "result": {"uids": ["31000001"],
                   "31000001": {"uid": "31000001", "title": "A trial.", "pubtype": [
                       "Journal Article"], "articleids": []}}}),
    }
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        default_transport(Request(url + "/probe"), 5)
    except NoAnswer as exc:  # pragma: no cover - depends on the machine
        httpd.shutdown()
        pytest.skip(f"loopback connections are not allowed here: {exc}")
    httpd.seen.clear()
    services = lookup.Services(crossref=f"{url}/crossref/", openalex=f"{url}/openalex/doi:",
                               datacite=f"{url}/datacite/", doi_org=f"{url}/doi_org/",
                               pubmed=f"{url}/pubmed/esummary.fcgi",
                               esearch=f"{url}/esearch/esearch.fcgi",
                               crossref_search=f"{url}/crossref_search",
                               openalex_search=f"{url}/openalex_search")  # fmt: skip
    monkeypatch.setattr(lookup, "Services", lambda: services)
    monkeypatch.setattr(lookup, "Pacer", lambda: PACER(sleep=lambda seconds: None))
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_nothing_is_sent_without_lookup(tmp_path: Path, registries, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper)]) == 0
    assert registries.seen == []
    assert "Nothing was looked up" in capsys.readouterr().out


def test_a_dry_run_lists_what_would_be_sent_and_sends_nothing(tmp_path: Path, registries,
                                                               capsys) -> None:  # fmt: skip
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--lookup", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert registries.seen == []
    # Every registry a DOI may be asked of is named (round 1 of #463).
    assert ("would ask Crossref and OpenAlex, then DataCite and doi.org where Crossref has no "
            f"record, for doi:{DOI} (entry 1)") in out  # fmt: skip
    assert "would ask PubMed for PMID 31000001 (entry 2)" in out


def test_a_doi_and_a_pmid_no_registry_knows_are_said(tmp_path: Path, registries,
                                                     capsys) -> None:  # fmt: skip
    """Round 1 of #463: a DOI no registry knows was not reported, and "no registry said a
    work was retracted" covered a DOI that was never checked."""
    registries.answers = {"pubmed": (200, {"header": {"type": "esummary"}, "result": {
        "uids": ["31000001"], "31000001": {"uid": "31000001", "error": "cannot get document "
                                           "summary"}}}),
        "doi_org": (404, {"responseCode": 100})}  # fmt: skip
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--lookup", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)["findings"]
    assert [(f["code"], f["line"]) for f in said
            if f["code"] in ("doi-unregistered", "pmid-unknown")] == [
        ("doi-unregistered", 7), ("pmid-unknown", 8)]  # fmt: skip
    assert main(["audit", str(paper), "--lookup"]) == 0
    assert "no registry said a work was retracted" not in capsys.readouterr().out


def test_no_retraction_says_how_many_were_asked_and_known(tmp_path: Path, registries,
                                                          capsys) -> None:  # fmt: skip
    found = {"status": "ok", "message-type": "work",
             "message": {"DOI": DOI, "type": "journal-article", "title": ["A cohort"]}}
    registries.answers["crossref"] = (200, found)
    registries.answers["openalex"] = (200, {"id": "W1", "is_retracted": False,
                                            "title": "A cohort"})  # fmt: skip
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--lookup"]) == 0
    assert ("no registry said a work was retracted, withdrawn or under concern: 2 asked, 2 "
            "known to a registry that answered") in capsys.readouterr().out


def test_each_entry_not_looked_up_is_named_with_why(tmp_path: Path, registries, capsys) -> None:
    """An entry with no DOI and no PMID is not looked up, and the report says which and why,
    in its line and its section, rather than leaving it out of the count (the author's
    audit, 2026-11-11: "we need to check all references, or say which ones were not checked
    and why"). Without --lookup they are listed too, sorted, and nothing is asked (the
    author's decision of 2026-11-12)."""
    found = {"status": "ok", "message-type": "work",
             "message": {"DOI": DOI, "type": "journal-article", "title": ["A cohort"]}}
    registries.answers["crossref"] = (200, found)
    registries.answers["openalex"] = (200, {"id": "W1", "is_retracted": False,
                                            "title": "A cohort"})  # fmt: skip
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--lookup"]) == 0
    out = capsys.readouterr().out
    assert ("4 entries read, 1 with a DOI; 2 works looked up; 2 entries to check by hand (its "
            "title too short to look up, or not read): see below") in out  # fmt: skip
    short = ("        an article with no DOI given, not looked up by its title, as its title has "
             "too few words to search for: check it by hand\n")  # fmt: skip
    assert ("    with no DOI or PMID given: 2 entries\n"
            "      line 9: entry 3: Brown L. A note. Drug Saf. 2021;44:1-2.\n" + short +
            "      line 10: entry 4: Green M. A review. Pharmacoepidemiol Drug Saf. "
            "2018;27:3-4.\n" + short) in out  # fmt: skip
    # Titles of two words are searched for by nobody: nothing was asked of Crossref's search.
    assert not [path for path in registries.seen if path.startswith("/crossref_search")]
    registries.seen.clear()
    assert main(["audit", str(paper)]) == 0
    out = capsys.readouterr().out
    assert registries.seen == []
    assert "line 9: entry 3: Brown L. A note." in out
    assert ("none looked up in the registries (--lookup); of the 2 entries with no DOI or PMID, "
            "2 entries to check by hand (its title too short to look up, or not read): see "
            "below") in out  # fmt: skip
    # Every item typed "1.", as Markdown allows: entry 3's text opens "1.", said once.
    paper.write_text(re.sub(r"(?m)^\d\. ", "1. ", NUMBERED), encoding="utf-8")
    assert main(["audit", str(paper), "--lookup"]) == 0
    assert "line 9: entry 3: Brown L. A note." in capsys.readouterr().out


def test_a_retracted_work_is_said_and_kept_only_where_asked(tmp_path: Path, registries,
                                                            capsys) -> None:  # fmt: skip
    paper, outputs = tmp_path / "paper.md", tmp_path / "outputs.txt"
    for written in (paper, outputs):
        written.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--lookup", "--strict", "--against", str(outputs)]) == 0
    out = capsys.readouterr().out
    assert "entry 1 is retracted, by what Crossref and OpenAlex say" in out
    assert registries.seen and not list(tmp_path.rglob("*.json"))
    cache = tmp_path / "kept"
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(cache)]) == 0
    capsys.readouterr()
    asked = len(registries.seen)
    assert sorted(p.name for p in cache.iterdir()) == [
        "doi_10.5555_fictional.1.json", "pmid_31000001.json"
    ]
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(cache)]) == 0
    assert len(registries.seen) == asked, "a kept record is read, not asked for again"
    assert "entry 1 is retracted" in capsys.readouterr().out


def test_lookup_asks_of_the_first_identifiers_and_keeps_a_record_however_old(
    tmp_path: Path, registries, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What `audit` reads of a LaTeX paper", its point
    on `--lookup`): of an entry's two DOIs and two PMIDs only the first of each is asked
    about, and Crossref is asked for the title of an article with neither, not of a web
    page; a record kept with `--lookup-cache` is read however old it is, by its file and by
    the date it says it was looked up on, and asked for again only once the DOI it was asked
    for changes."""
    import os

    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED.replace("doi:10.5555/fictional.1", "doi:10.5555/fictional.1 "
                                      "doi:10.5555/second.2")
                     .replace("PMID: 31000001", "PMID: 31000001 PMID: 31000002")
                     .replace("Brown L. A note.", "Brown L. Hepatic injury in a national "
                              "cohort of older adults.")
                     .replace("Green M. A review. Pharmacoepidemiol Drug Saf. 2018;27:3-4.",
                              "Example Agency. Hepatic injury in older adults [Internet]. "
                              "Geneva: Example Agency; 2020 [cited 2021 Mar 5]. Available "
                              "from: https://example.org/injury"), encoding="utf-8")  # fmt: skip
    assert main(["audit", str(paper), "--lookup", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"for doi:{DOI} (entry 1)" in out and "second.2" not in out
    assert "would ask PubMed for PMID 31000001 (entry 2)" in out and "31000002" not in out
    assert ('an article: would ask Crossref for the title "Hepatic injury in a national cohort '
            'of older adults", first author Brown, 2021') in out  # fmt: skip
    # The other side: a web page with neither is not searched for by its title.
    assert out.count("would ask Crossref for the title") == 1
    assert "no DOI expected: a web page (it says when it was accessed)" in out
    paper.write_text(NUMBERED, encoding="utf-8")
    cache = tmp_path / "kept"
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(cache)]) == 0
    for kept in cache.iterdir():
        record = json.loads(kept.read_text(encoding="utf-8"))
        assert "looked_up_on" in record, record
        record["looked_up_on"] = "2000-01-01"
        kept.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.utime(kept, (0, 0))
    registries.seen.clear()
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(cache)]) == 0
    assert registries.seen == []
    paper.write_text(NUMBERED.replace(DOI, "10.5555/fictional.9"), encoding="utf-8")
    assert main(["audit", str(paper), "--lookup", "--lookup-cache", str(cache)]) == 0
    assert any("fictional.9" in path for path in registries.seen), registries.seen
    capsys.readouterr()


def test_lookup_options_go_with_lookup(tmp_path: Path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", str(paper), "--dry-run"]) == 2
    assert "--lookup" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("given", "error"),
    [(["--dry-run"], "manuscript-guard audit: --dry-run and --lookup-cache go with --lookup"),
     (["--against", "absent.csv"], "manuscript-guard audit: absent.csv does not exist")],
    ids=["a lookup option alone", "a path not there"],
)
def test_under_json_an_audit_that_did_not_happen_says_why_on_stdout(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch, given, error
) -> None:
    """Round 1 of #463: with `--json`, exit 2 printed nothing to stdout, and a script reading
    it was handed nothing to parse."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "paper.md").write_text(NUMBERED, encoding="utf-8")
    assert main(["audit", "paper.md", "--json", *given]) == 2
    captured = capsys.readouterr()
    said = json.loads(captured.out)
    assert (said["ok"], said["error"]) == (False, error)
    assert error in captured.err


def test_the_help_names_every_registry_a_doi_is_asked_of(capsys) -> None:
    with pytest.raises(SystemExit):
        main(["audit", "--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "DataCite and then doi.org about one Crossref has no record of" in out


def test_the_docs_name_every_registry_and_every_exit_2() -> None:
    """Round 1 of #463: docs/audit.md named Crossref and OpenAlex only, and said the audit
    exits 2 only when nothing could be read."""
    docs = Path(__file__).resolve().parents[1] / "docs" / "audit.md"
    said = " ".join(docs.read_text(encoding="utf-8").split())
    assert "DataCite about one Crossref has no record of and doi.org" in said
    assert "or `--dry-run` or `--lookup-cache` given without `--lookup`" in said
    assert "exits 2 only when nothing could be read" not in said


def test_an_answer_that_did_not_come_is_said_and_not_kept(tmp_path: Path) -> None:
    def fails(request, timeout):
        raise NoAnswer("refused")

    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED, encoding="utf-8")
    report = audit([paper], None)
    cache = tmp_path / "kept"
    looked = references_module.look_up(report.references, cache=cache, transport=fails,
                                       pacer=lookup.Pacer(sleep=lambda s: None))  # fmt: skip
    assert any(p.code == "lookup-unanswered" for one in looked for p in one.problems)
    assert not cache.exists() or not list(cache.iterdir())


# ---------------------------------------------------------------------- round 2 of #463


@pytest.mark.parametrize(
    "defined",
    ["!let!toprule!hline", "!def!toprule{!hline}", "!newcommand{!midrule}{!hline}",
     "!renewcommand{!bottomrule}{!hline}", "!newcommand{!rowcolor}[1]{}",
     "!usepackage{booktabs}!renewcommand{!bottomrule}{!hline}",
     "!usepackage{colortbl}!let!cellcolor!relax"],
)
def test_an_author_s_own_rule_or_colour_command_is_not_refused(defined: str) -> None:
    """Round 2 of #463: the mask's new table commands refused an author's own definition of
    them as defined again, and read the rest of the file as typed, for every gate."""
    text = tex(f"!documentclass{{article}}\n{defined}\n!begin{{document}}\nOf 412.\n"
               "!end{document}\n")  # fmt: skip
    assert read_tree({"p.tex": text}, "p.tex").refusals == ()


def test_every_rule_and_colour_before_a_cell_prints_nothing_in_it() -> None:
    """Round 2 of #463: a `!multicolumn` after these opened no cell, and an overhang's
    lengths were read as the cell's text."""
    rules = ["!columncolor{red}", "!arrayrulecolor{blue}", "!rowcolors{2}{gray}{white}",
             "!Xhline{2pt}", "!hdashline", "!cdashline{1-2}", "!noalign{!vskip 2pt}",
             "!rowcolor{gray}[2pt][3pt]"]  # fmt: skip
    rows = "\n".join(f"{rule} !multicolumn{{2}}{{l}}{{A}} & {at} !!"
                     for at, rule in enumerate(rules))  # fmt: skip
    text = tex("!documentclass{article}\n!begin{document}\n!begin{tabular}{lrr}\n"
               f"{rows}\n!end{{tabular}}\n!end{{document}}\n")  # fmt: skip
    found = [[(c.text, c.span) for c in row] for table in latex_tables(_source(text))
             for row in table]  # fmt: skip
    assert found == [[("A", 2), (str(at), 1)] for at in range(len(rules))]


def test_a_colour_s_overhangs_are_no_numbers_of_the_paper(tmp_path: Path) -> None:
    paper = tmp_path / "paper.tex"
    paper.write_text(_document("!begin{tabular}{lr}\n!rowcolor{gray}[2pt][3pt] A & 412 !!\n"
                               "!end{tabular}"), encoding="utf-8")  # fmt: skip
    report = audit([paper], [])
    assert [c.text for c in report.unmatched] == ["412"]


def test_an_unreadable_tex_beside_a_markdown_paper_is_passed_over(tmp_path: Path) -> None:
    """Round 2 of #463: a `.tex` that could not be read was taken for an entry, and failed
    `--strict` beside a Markdown paper."""
    (tmp_path / "paper.md").write_text("# Results\n\nOf 412 reports.\n", encoding="utf-8")
    (tmp_path / "old.tex").write_bytes("Of 3".encode("utf-16-le"))
    assert main(["audit", str(tmp_path), "--strict"]) == 0


@pytest.mark.parametrize(
    "written",
    ["10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E.",
     "*doi:10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E*",
     "<https://doi.org/10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E>",
     "`10.1002/(SICI)1097-0258(19980430)17:8<857::AID-SIM777>3.0.CO;2-E`"],
    ids=["a SICI DOI", "in emphasis", "in an autolink", "in code"],
)
def test_a_sici_doi_keeps_its_angle_brackets(written: str) -> None:
    """Round 2 of #463: a SICI DOI was cut at its `<`, and emphasis and code marks were kept
    after a DOI."""
    assert references_module.identifiers(f"Smith J. {written}") == (
        ("10.1002/(sici)1097-0258(19980430)17:8<857::aid-sim777>3.0.co;2-e",), ()
    )


def test_a_citation_pandoc_escaped_is_read(tmp_path: Path) -> None:
    """Round 2 of #463: `!![3!!]`, as pandoc writes a citation it escapes, was not read."""
    paper = tmp_path / "paper.md"
    paper.write_text(NUMBERED.replace("[1]", BS + "[1" + BS + "]").replace("[5]", BS + "[5"
                     + BS + "]"), encoding="utf-8")  # fmt: skip
    [census] = audit([paper], None).references
    assert [(p.code, p.line) for p in census.problems] == [
        ("citation-beyond-list", 3), ("entry-never-cited", 9)
    ]


TWO_LEVELS = (
    f"<w:numbering {NS}><w:abstractNum w:abstractNumId='0'><w:lvl w:ilvl='0'><w:start "
    "w:val='1'/><w:numFmt w:val='decimal'/><w:lvlText w:val='%1.'/></w:lvl><w:lvl "
    "w:ilvl='1'><w:start w:val='1'/><w:numFmt w:val='decimal'/><w:lvlText w:val='%1.%2'/>"
    "</w:lvl></w:abstractNum><w:num w:numId='1'><w:abstractNumId w:val='0'/></w:num>"
    "</w:numbering>"
)


SUPERSCRIPT_TWO = chr(0xB2)


@pytest.mark.parametrize(
    ("props", "numberings"),
    [("<w:numPr><w:ilvl w:val='1'/><w:numId w:val='1'/></w:numPr>", TWO_LEVELS),
     ("<w:numPr><w:numId w:val='1'/></w:numPr>", TWO_LEVELS),
     (f"<w:numPr><w:ilvl w:val='{SUPERSCRIPT_TWO}'/><w:numId w:val='1'/></w:numPr>",
      TWO_LEVELS.replace("w:ilvl='1'", f"w:ilvl='{SUPERSCRIPT_TWO}'"))],
    ids=["another level's number printed", "no level written", "a level not a digit"],
)
def test_a_level_word_may_not_count_1_2_3_is_no_numbering(
    tmp_path: Path, props: str, numberings: str
) -> None:
    """Round 2 of #463: "%1.%2" prints 1.1, 1.2; a level left out is not resolved for sure;
    and a superscript two, taken for a digit, raised."""
    paper = make_docx(tmp_path / "paper.docx", ["The rate rose [1, 3].", "References", SMITH,
                                                JONES], heading="References",
                      numbered={SMITH: props, JONES: props}, numberings=numberings)  # fmt: skip
    [census] = audit([paper], None).references
    assert (census.style, census.problems) == ("not numbered", [])


def test_an_empty_numbered_paragraph_takes_its_number(tmp_path: Path) -> None:
    """Round 2 of #463: Word prints the number of an empty paragraph of a numbered list
    (Word 16, over COM: 1, 2, 3 for the empty one, 4), and every entry after it was
    numbered one less."""
    paper = make_docx(tmp_path / "paper.docx", ["The rate rose [1, 3].", "References", SMITH,
                                                "", JONES], heading="References",
                      numbered={SMITH: "1", "": "1", JONES: "1"})  # fmt: skip
    [census] = audit([paper], None).references
    assert census.style == "numbered by place"
    assert [entry.number for entry in census.entries] == [1, 3]
    assert census.problems == []


def test_the_docs_say_when_the_count_line_appears() -> None:
    docs = Path(__file__).resolve().parents[1] / "docs" / "audit.md"
    said = " ".join(docs.read_text(encoding="utf-8").split())
    assert "where no registry reported anything of any entry" in said
    assert "an entry answered from the records kept counts as asked" in said


# ------------------------------------------------------------ the fix-only round of #463


def test_an_escaped_interval_after_its_value_is_no_citation(tmp_path: Path) -> None:
    """Fix-only round of #463: an escaped `!![55-72!!]` was read as a citation once escaped
    citations were, and a two-entry list reported it beyond itself."""
    paper = tmp_path / "paper.md"
    paper.write_text(f"# Results\n\nMedian 64 {BS}[55-72{BS}] days {BS}[1{BS}], {BS}[2{BS}].\n\n"
                     "# References\n\n1. A. J Ex. 2019;1:1-2.\n2. B. J Ex. 2019;1:1-2.\n",
                     encoding="utf-8")  # fmt: skip
    [census] = audit([paper], None).references
    assert (census.markers, census.problems) == (2, [])


@pytest.mark.parametrize("tag", ["</span> more", "<br> more", "<br>. more", "<br/>PMID",
                                 "<i>J</i>"])  # fmt: skip
def test_a_tag_after_a_doi_is_none_of_it(tag: str) -> None:
    """Fix-only rounds of #463: a `<` kept in a DOI read a tag after it into the DOI, also
    where text follows the tag at once."""
    assert references_module.identifiers(f"doi:10.1000/xyz{tag}")[0] == ("10.1000/xyz",)


def test_a_folder_with_only_an_unreadable_tex_says_it_could_not_be_read(
    tmp_path: Path, capsys
) -> None:
    (tmp_path / "old.tex").write_bytes("Of 3".encode("utf-16-le"))
    assert main(["audit", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "old.tex could not be read" in err and "documentclass" not in err


# ------------------------------------------- text files in a LaTeX paper's folder (2026-11-22)


def _bundle(folder: Path) -> Path:
    """A LaTeX paper's folder as arXiv bundles one: the paper, a readme beside it, and under
    `anc/` a data transcript and a note."""
    (folder / "anc").mkdir(parents=True)
    (folder / "paper.tex").write_text(_document("Of 412 reports."), encoding="utf-8")
    (folder / "README.md").write_text("# Notes\n\nBuilt in 3 passes.\n", encoding="utf-8")
    (folder / "anc" / "data.txt").write_text("0.125 0.250 999\n" * 50, encoding="utf-8")
    (folder / "anc" / "notes.markdown").write_text("Run 7 of 9.\n", encoding="utf-8")
    return folder


def _audited(capsys, *args: str) -> dict:
    assert main(["audit", *args, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _passed_over(report: dict) -> dict[str, str]:
    return {f["key"]: f["message"] for f in report["findings"] if f["code"] == "passed-over"}


def test_a_text_file_in_a_latex_paper_s_folder_is_passed_over_and_named(
    tmp_path: Path, capsys
) -> None:
    """The robustness sweep of 2026-11-21: in arXiv 1709.01713's bundle `audit` read
    `anc/featex-tran.txt`, 908 KB of numbers, as a paper beside the LaTeX one, and spent most
    of 120 s classifying 141,923 of them. In a LaTeX paper's folder and in each folder under
    it, a `.txt`, `.md` or `.markdown` file is not read as a paper, and each is named under
    "Passed over", a line to a file (Basile, 2026-11-22)."""
    report = _audited(capsys, str(_bundle(tmp_path / "bundle")))
    assert report["counts"]["files"] == 1
    notes = _passed_over(report)
    for shown in ("README.md", "anc/data.txt", "anc/notes.markdown"):
        assert notes[f"audit|passed-over|{shown}|-"].endswith(
            f"{shown}: it is in the folder of the LaTeX paper paper.tex, so it was not read as "
            "a paper; name it to audit it"
        ), notes
    assert not [f for f in report["findings"] if "data.txt:" in f.get("file", "")]


def test_a_text_file_of_a_latex_paper_s_folder_is_read_where_it_is_named(
    tmp_path: Path, capsys
) -> None:
    bundle = _bundle(tmp_path / "bundle")
    assert _audited(capsys, str(bundle / "anc" / "data.txt"))["counts"]["files"] == 1
    notes = _passed_over(_audited(capsys, str(bundle), str(bundle / "anc" / "notes.markdown")))
    assert "audit|passed-over|anc/notes.markdown|-" not in notes
    assert "audit|passed-over|anc/data.txt|-" in notes


def test_a_markdown_paper_outside_a_latex_paper_s_folder_is_read(tmp_path: Path, capsys) -> None:
    """Only the LaTeX paper's own folder and those under it: a Markdown paper in the folder
    given, beside the LaTeX paper's folder, is a paper."""
    given = tmp_path / "given"
    _bundle(given / "bundle")
    (given / "paper.md").write_text("# Results\n\nOf 40 cases.\n", encoding="utf-8")
    report = _audited(capsys, str(given))
    assert report["counts"]["files"] == 2
    assert "audit|passed-over|paper.md|-" not in _passed_over(report)
    assert "audit|passed-over|bundle/anc/data.txt|-" in _passed_over(report)


@pytest.mark.parametrize("body", ["$body$", "${body}", "Of 50!% $body$"])
def test_a_pandoc_template_sets_no_text_file_aside(tmp_path: Path, capsys, body: str) -> None:
    """A pandoc template has a document class and prints the Markdown paper beside it, where
    `$body$` stands: it is read as a paper, as it was (Known gaps), and sets nothing aside
    (Basile, 2026-11-22)."""
    (tmp_path / "template.tex").write_text(
        tex(f"!documentclass{{$documentclass$}}\n!begin{{document}}\n{body}\n!end{{document}}\n"),
        encoding="utf-8",
    )  # fmt: skip
    (tmp_path / "paper.md").write_text("# Results\n\nOf 40 cases.\n", encoding="utf-8")
    report = _audited(capsys, str(tmp_path))
    assert report["counts"]["files"] == 2
    assert not [said for said in _passed_over(report).values() if "paper.md" in said]


def test_a_markdown_paper_beside_a_standalone_figure_is_passed_over(
    tmp_path: Path, capsys
) -> None:
    """Known gaps, "What `audit` reads of a LaTeX paper": a standalone figure's `.tex` is an
    entry, so the Markdown paper in its folder is passed over, and named; named itself, it is
    read."""
    (tmp_path / "figure.tex").write_text(
        tex("!documentclass{standalone}\n!begin{document}\nA\n!end{document}\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "paper.md").write_text("# Results\n\nOf 40 cases.\n", encoding="utf-8")
    assert "audit|passed-over|paper.md|-" in _passed_over(_audited(capsys, str(tmp_path)))
    assert _audited(capsys, str(tmp_path / "paper.md"))["counts"]["files"] == 1


@pytest.mark.parametrize("named", [
    "!documentclass{article}\n!begin{document}\nOf 412.\n!end{document}\n",
    "Of 412 reports.\n",
], ids=["paper", "chapter"])  # fmt: skip
def test_a_tex_named_above_a_folder_given_sets_none_of_it_aside(
    tmp_path: Path, capsys, named: str
) -> None:
    """Round 1 of #753: `audit proj/main.tex proj/supplement` passed over the supplement's
    Markdown, which the paper given above it sets aside only where a folder given holds the
    paper, and a named `.tex` with no document class sets nothing aside."""
    proj = tmp_path / "proj"
    (proj / "supplement").mkdir(parents=True)
    (proj / "main.tex").write_text(tex(named), encoding="utf-8")
    (proj / "supplement" / "supp.md").write_text("# Results\n\nOf 40 cases.\n",
                                                 encoding="utf-8")  # fmt: skip
    report = _audited(capsys, str(proj / "main.tex"), str(proj / "supplement"))
    assert report["counts"]["files"] == 2
    assert _passed_over(report) == {}


def test_a_named_tex_with_no_document_class_sets_nothing_aside_in_its_folder(
    tmp_path: Path, capsys
) -> None:
    (tmp_path / "chapter.tex").write_text("Of 412 reports.\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("# Results\n\nOf 40 cases.\n", encoding="utf-8")
    report = _audited(capsys, str(tmp_path / "chapter.tex"), str(tmp_path))
    assert "audit|passed-over|notes.md|-" not in _passed_over(report)


@pytest.mark.parametrize("line", ["% built from a $body$ template", "Of 50 % from $body$"])
def test_a_body_in_a_comment_makes_no_paper_a_template(
    tmp_path: Path, capsys, line: str
) -> None:
    """Round 1 of #753: a `$body$` in a comment of a LaTeX paper took it for a pandoc
    template, and the data under its `anc/` was read as a paper again."""
    bundle = _bundle(tmp_path / "bundle")
    paper = bundle / "paper.tex"
    paper.write_text(f"{line}\n" + paper.read_text(encoding="utf-8"),
                     encoding="utf-8")  # fmt: skip
    assert "audit|passed-over|anc/data.txt|-" in _passed_over(_audited(capsys, str(bundle)))


def test_a_pandoc_template_leaves_aside_what_another_paper_s_folder_sets_aside(
    tmp_path: Path, capsys
) -> None:
    """Round 1 of #753: the template sets nothing aside of itself; a document beside it,
    a letter, still sets aside the Markdown paper in their folder."""
    (tmp_path / "template.tex").write_text(
        tex("!documentclass{$documentclass$}\n!begin{document}\n$body$\n!end{document}\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "cover.tex").write_text(
        tex("!documentclass{letter}\n!begin{document}\nDear editor.\n!end{document}\n"),
        encoding="utf-8")  # fmt: skip
    (tmp_path / "paper.md").write_text("# Results\n\nOf 40 cases.\n", encoding="utf-8")
    notes = _passed_over(_audited(capsys, str(tmp_path)))
    assert notes["audit|passed-over|paper.md|-"].endswith(
        "it is in the folder of the LaTeX paper cover.tex, so it was not read as a paper; "
        "name it to audit it")


@pytest.mark.parametrize(
    ("entry", "held"),
    [
        # Numbered with a stop and no entry's shape: a numbered section's title is so.
        ("3. A tiny network for masks - https://example.org/tiny", 2),
        # Its author and year, with no shape the audit reads as an entry's.
        ("Brown, L. A tiny network for masks. Online, 2021.", 2),
    ],
)
def test_an_entry_styled_as_a_heading_with_no_shape_told_ends_a_word_list(
    tmp_path: Path, entry: str, held: int
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A Word paper's reference entry styled as a
    heading goes on with the list only where it is numbered in brackets or shaped as an
    entry."): an entry in a heading style that is numbered "3." with no entry's shape, or
    that gives its author and year with no shape the audit reads, ends the list, and the
    entries after it are read as text."""
    numbered = ["1. Dataset - https://example.org/data", "2. A review - https://example.org/r"]
    named = ["Smith, J. A dataset. Online, 2019.", "Jones, K. A review. Online, 2020."]
    above = numbered if entry[:1].isdigit() else named
    paper = make_docx(tmp_path / "paper.docx", ["Results", "The rate rose.", "REFERENCES",
                                                *above, entry, "Green, M. A note. Online, 2022."],
                      heading=entry)  # fmt: skip
    [census] = audit([paper], None).references
    assert len(census.entries) == held, [e.label for e in census.entries]


def test_an_entry_typed_as_a_markdown_heading_ends_the_list(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, as above): in Markdown, as `init --from` writes a
    Word paper's entry in a heading style, `# \\[2\\] ...` ends the list, in the audit and
    in `check`'s reading of it (`text.reference_lists`)."""
    from manuscript_guard.text.reference_lists import reference_lists

    text = ("# Results\n\nThe rate rose [1-3].\n\n**REFERENCES**\n\n"
            "\\[1\\] Dataset - <https://example.org/data>\n\n"
            "# \\[2\\] A review - <https://example.org/review>\n\n"
            "\\[3\\] A note - <https://example.org/note>\n")  # fmt: skip
    paper = tmp_path / "paper.md"
    paper.write_text(text, encoding="utf-8")
    [census] = audit([paper], None).references
    assert len(census.entries) == 1, [e.label for e in census.entries]
    [(start, end)] = reference_lists(text)
    assert text[start:end].count("Dataset") == 1 and "A review" not in text[start:end]


def test_an_entry_word_numbers_styled_as_a_heading_ends_the_list(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, as above): an entry Word numbers itself, "[%1]",
    keeps its number out of the text, which gives it a mark only (`text.docx._line_start`),
    so one in a heading style with no entry's shape ends the list, as before (round 2 of
    #782)."""
    numberings = (
        f"<w:numbering {NS}>"
        "<w:abstractNum w:abstractNumId='0'><w:lvl w:ilvl='0'><w:start w:val='1'/>"
        "<w:numFmt w:val='decimal'/><w:lvlText w:val='[%1]'/></w:lvl></w:abstractNum>"
        "<w:num w:numId='1'><w:abstractNumId w:val='0'/></w:num>"
        "</w:numbering>"
    )
    entries = ["Dataset - https://example.org/data",
               "Face detection: a review - https://example.org/review",
               "A note - https://example.org/note"]  # fmt: skip
    paper = make_docx(tmp_path / "paper.docx", ["Results", "The rate rose.", "REFERENCES",
                                                *entries],
                      heading=entries[1], numbered=dict.fromkeys(entries, "1"),
                      numberings=numberings)  # fmt: skip
    [census] = audit([paper], None).references
    assert len(census.entries) == 1, [e.label for e in census.entries]
