"""`manuscript-guard trace`: every number the manuscript prints, with its document and its
place, and the place read where it can be (Drug_Japan D30).

The corruption rows, a place that does not hold its number for each kind, are in
`tests/test_corruption.py`; the generated places in `tests/test_properties.py`.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from trace_files import DISPLAY, ELSEWHERE, HOLDS, VALUE, bind, emit, write_sources

from manuscript_guard import tracing
from manuscript_guard.auditing import pdf_layout
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.xlsx import WorkbookError, cell_texts, write_workbook


def _traced(project: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, list]:
    capsys.readouterr()
    code = main(["trace", str(project), "--json", *argv])
    return code, json.loads(capsys.readouterr().out)


def _row(rows: list[dict], key: str) -> dict:
    (found,) = [row for row in rows if row["binding"] == f"results.{key}"]
    return found


def test_trace_lists_each_binding_with_where_it_stands_and_what_it_prints(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every `{{results.*}}` and `{{lit.*}}` the main text and the supplement print is a row,
    with its file and line; a value of the literature is said to be checked by check's G7,
    with its stored source, and a value with no place says so. Nothing is written."""
    before = sorted(p.relative_to(project) for p in project.rglob("*"))
    code, rows = _traced(project, capsys)
    assert code == 0
    assert sorted(p.relative_to(project) for p in project.rglob("*")) == before
    assert {row["file"] for row in rows} >= {"manuscript/main.md",
                                             "manuscript/supplementary/S2_controls.md"}
    assert set(rows[0]) == set(tracing.FIELDS)
    lit = [row for row in rows if row["binding"].startswith("lit.")]
    assert lit and {row["state"] for row in lit} == {tracing.BY_G7}
    stored = [row for row in lit if row["places"]]
    assert stored and all(row["places"][0]["path"].startswith("literature/sources/")
                          for row in stored)  # fmt: skip
    results = [row for row in rows if row["binding"].startswith("results.")]
    assert {row["state"] for row in results} == {tracing.NO_PLACE}
    text = main_text(project)
    for row in rows:
        assert "{{" + row["binding"] + "}}" in text[row["file"]].splitlines()[row["line"] - 1]


def main_text(project: Path) -> dict[str, str]:
    return {p.relative_to(project).as_posix(): p.read_text(encoding="utf-8")
            for p in (project / "manuscript").rglob("*.md")}  # fmt: skip


def test_each_state_a_value_s_places_give(project: Path, capsys) -> None:
    """One place that holds the value is checked; one that does not is a mismatch, exit 1;
    several, or one marked computed, are computed and not checked; a whole file is not
    checked; and a binding of no value is said so."""
    write_sources(project)
    emit(project, [
        ("n.held", VALUE, {"display": DISPLAY, "at": HOLDS["row"]}),
        ("n.other", VALUE, {"display": DISPLAY, "at": ELSEWHERE["row"]}),
        ("n.several", VALUE, {"display": DISPLAY, "at": [HOLDS["row"], HOLDS["line"]]}),
        ("n.computed", VALUE, {"display": DISPLAY, "at": {**HOLDS["row"], "computed": True}}),
        ("n.whole", VALUE, {"display": DISPLAY, "at": {"path": "data/rows.csv"}}),
    ])  # fmt: skip
    bind(project, ["n.held", "n.other", "n.several", "n.computed", "n.whole", "n.gone"])
    code, rows = _traced(project, capsys)
    assert code == 1
    assert _row(rows, "n.held")["state"] == tracing.CHECKED
    other = _row(rows, "n.other")
    assert other["state"] == tracing.MISMATCH
    assert other["detail"] == "data/rows.csv row 1 column n holds '1200', not 1,278,354"
    assert _row(rows, "n.several")["state"] == tracing.COMPUTED
    assert _row(rows, "n.computed")["state"] == tracing.COMPUTED
    assert _row(rows, "n.whole")["state"] == tracing.WHOLE_FILE
    assert _row(rows, "n.gone")["state"] == tracing.NO_SUCH_VALUE
    assert _row(rows, "n.held")["places"] == [HOLDS["row"]]


def test_the_table_says_each_row_and_counts_the_states(project: Path, capsys) -> None:
    write_sources(project)
    emit(project, [("n.held", VALUE, {"display": DISPLAY, "at": HOLDS["line"]})])
    bind(project, ["n.held"])
    capsys.readouterr()
    assert main(["trace", str(project)]) == 0
    out = capsys.readouterr().out
    [line] = [line for line in out.splitlines() if "results.n.held" in line]
    assert "data/notes.txt line 2" in line and line.rstrip().endswith(tracing.CHECKED)
    summary = out.rstrip().splitlines()[-1]
    assert summary.startswith(f"{out.count('manuscript/')} bindings: 1 checked"), summary


def test_the_master_file_and_the_workbook_hold_the_rows_json_gives(
    project: Path, tmp_path: Path, capsys
) -> None:
    """`--csv` and `--xlsx` write the rows `--json` gives, one per binding under a header of
    the fields; the workbook, read back by the reader of cells, holds the same text and
    numbers. A text a spreadsheet would take for a formula gets a quote before it in the
    CSV."""
    write_sources(project)
    emit(project, [("n.other", VALUE, {"display": DISPLAY, "at": ELSEWHERE["line"]})])
    bind(project, ["n.other"])
    out_csv, out_xlsx = tmp_path / "trace.csv", tmp_path / "trace.xlsx"
    code, rows = _traced(project, capsys, "--csv", str(out_csv), "--xlsx", str(out_xlsx))
    assert code == 1
    with out_csv.open(encoding="utf-8", newline="") as handle:
        read = list(csv.reader(handle))
    assert read[0] == list(tracing.FIELDS)
    assert len(read) == len(rows) + 1
    at = next(i for i, row in enumerate(rows) if row["binding"] == "results.n.other")
    assert read[at + 1][2] == "results.n.other" and read[at + 1][6] == tracing.MISMATCH
    assert read[at + 1][5] == "data/notes.txt line 1"
    assert out_csv.read_bytes().count(b"\r") == 0
    sheet_row = at + 2
    assert cell_texts(out_xlsx, "Trace", f"C{sheet_row}") == ["results.n.other"]
    assert cell_texts(out_xlsx, "Trace", f"B{sheet_row}")[0] == str(rows[at]["line"])
    assert cell_texts(out_xlsx, "Trace", f"E{sheet_row}")[0] == str(VALUE)
    assert cell_texts(out_xlsx, "Trace", "H1") == ["detail"]
    assert tracing._guarded("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert tracing._guarded("-1.5") == "-1.5" and tracing._guarded("-x") == "'-x"


def test_a_page_with_no_pdftotext_is_not_checked(project: Path, capsys, monkeypatch) -> None:
    write_sources(project)
    emit(project, [("n.page", VALUE, {"display": DISPLAY, "at": HOLDS["page"]})])
    bind(project, ["n.page"])
    monkeypatch.setattr(pdf_layout, "program", lambda: None)
    code, rows = _traced(project, capsys)
    assert code == 0
    assert _row(rows, "n.page")["state"] == tracing.NO_PDFTOTEXT


def test_a_place_that_cannot_be_read_as_it_is_named_is_a_mismatch(tmp_path: Path) -> None:
    """A row, a line or a page past the file's end, a column the header does not name, a
    sheet or a cell the workbook does not hold, and a file that is not there."""
    write_sources(tmp_path)
    cases = {
        "the file has 3 data rows": {"path": "data/rows.csv", "row": 9},
        "no column of the header is named 'm'": {"path": "data/rows.csv", "row": 1,
                                                 "column": "m"},
        "the file has 4 lines": {"path": "data/notes.txt", "line": 5},
        "has no sheet 'Nope'": {"path": "data/book.xlsx", "cell": "Nope!A1"},
        "Counts!Z9 is empty": {"path": "data/book.xlsx", "cell": "Counts!Z9"},
        "there is no file data/gone.csv": {"path": "data/gone.csv", "row": 1},
    }
    if pdf_layout.program() is not None:
        # Poppler refuses the page; Xpdf gives nothing, and the pages are counted.
        cases["data/report.pdf page 7: "] = {"path": "data/report.pdf", "page": 7}
    for said, place in cases.items():
        state, detail = tracing.state_of(tmp_path, [place], DISPLAY, VALUE)
        assert (state, said in detail) == (tracing.MISMATCH, True), (place, detail)


def test_a_csv_row_is_counted_as_the_csv_reader_counts_it(tmp_path: Path) -> None:
    """A data row is counted as Python's csv reader counts rows, 1 the first after the
    header: a quoted cell that holds a line break is one row, though two lines of the file,
    so the row after it is row 2, not the file's line 4 less the header (Known gaps)."""
    (tmp_path / "x.csv").write_bytes(b'note,n\n"two\nlines",1200\nlast,1278354\n')
    assert tracing.state_of(tmp_path, [{"path": "x.csv", "row": 2, "column": "n"}],
                            DISPLAY, VALUE)[0] == tracing.CHECKED  # fmt: skip
    assert tracing.state_of(tmp_path, [{"path": "x.csv", "row": 3, "column": "n"}],
                            DISPLAY, VALUE)[0] == tracing.MISMATCH  # fmt: skip


def test_a_workbook_s_number_is_read_as_stored_not_as_excel_shows_it(tmp_path: Path) -> None:
    """A cell is read as the workbook stores it: a share stored 0.516 and shown by its
    format as 51.6% does not hold 51.6 (Known gaps)."""
    write_workbook(tmp_path / "b.xlsx", {"S": [["share"], [0.516]]})
    place = {"path": "b.xlsx", "cell": "S!A2"}
    assert tracing.state_of(tmp_path, [place], "51.6%", 51.6)[0] == tracing.MISMATCH
    assert tracing.state_of(tmp_path, [place], "0.516", 0.516)[0] == tracing.CHECKED


@pytest.mark.parametrize(
    ("printed", "value", "text", "held"),
    [
        ("1,278,354", 1278354, "total 1278354 reports", True),
        ("1,278,354", 1278354, "total 1 278 354 reports", True),
        ("1278354", 1278354, "total 1,278,354", True),
        ("1,278,354", 1278354, "total 41,278,354", False),
        ("3.42", 3.4211, "ROR 3.42 (2.1 to 5.0)", True),
        ("3.42", 3.4211, "ROR 13.42", False),
        ("52.1%", 52.1, "share 52.1", True),
        ("3.4", 3.4, "ROR 3.42", False),
        ("met", "met", "the signal was met", True),
        ("1,278,354", 1278354, "2019  1.005  1 278 354  415", True),
        ("1,278,354", 1278354, "2019\t1.005\t1 278 354\t415", True),
        ("1,278,354", 1278354, "2019 1.005 1 278 354 415", False),
    ],
)
def test_a_number_is_held_as_g7_reads_one(printed, value, text, held) -> None:
    assert tracing.holds([text], printed, value) is held


@pytest.mark.parametrize(
    ("printed", "value", "text", "held"),
    [
        ("12", 12, "12 000 reports", True),
        ("12", 12, "12\u2009000 reports", True),
        ("12", 12, "12\u00a0000 reports", True),
        ("1.2", 1.2, "1.2e+06", True),
        ("12", 12, "12'000", True),
        ("12", 12, "-12", True),
        ("12", 12, "rate \u00b712", True),
        ("12", 12, "n,12,7", False),
    ],
)
def test_a_number_continued_but_by_a_point_a_comma_or_a_middle_dot_is_read_as_the_value(
    printed, value, text, held
) -> None:
    """Known gaps: a number continued past the value in any way but a point, a comma or a
    middle dot and a digit, or before it by a digit and one of them, holds the value; a comma
    that parts a line's cells continues it."""
    assert tracing.holds([text], printed, value) is held


def test_the_forms_of_a_value_are_its_printed_form_and_its_digits_grouped() -> None:
    assert tracing.forms("1.28 million", 1278354) == ["1.28 million", "1278354", "1,278,354",
                                                     "1 278 354"]  # fmt: skip
    assert tracing.forms("3.42", 3.4211) == ["3.42", "3.4211"]
    assert tracing.forms("-1,200.5", -1200.5) == ["-1,200.5", "-1200.5", "-1 200.5"]
    assert tracing.forms("yes", True) == ["yes"]
    assert tracing.forms("2015-2024", "2015-2024") == ["2015-2024"]


def test_an_empty_project_has_nothing_to_trace(tmp_path: Path, capsys) -> None:
    root = tmp_path / "paper"
    assert main(["init", str(root)]) == 0
    for path in (root / "manuscript").rglob("*.md"):
        path.unlink()
    capsys.readouterr()
    assert main(["trace", str(root)]) == 0
    assert "nothing to trace" in capsys.readouterr().out


# ------------------------------------------------------------ the workbook, read and written


def test_the_workbook_written_reads_back_cell_for_cell(tmp_path: Path) -> None:
    """Text, in the shared strings or inline, numbers whole and not, an empty cell, a
    character XML cannot hold, a sheet with a space in its name: each cell reads back."""
    rows = [["name", "n", "share", None, "note"],
            ["a & <b>", 1278354, 41.2, None, "tab\there\x01"],
            ["Ünïcode 日本", -3, 1e-07, None, "=SUM(A1)"]]  # fmt: skip
    for inline in (False, True):
        out = tmp_path / f"w{inline}.xlsx"
        write_workbook(out, {"Trace": rows, "My sheet": [["only"]]}, inline=inline)
        assert cell_texts(out, "Trace", "A2") == ["a & <b>"]
        assert cell_texts(out, "Trace", "B2")[0] == "1278354"
        assert cell_texts(out, "Trace", "C2")[0] == "41.2"
        assert cell_texts(out, "Trace", "E2") == ["tab\there"]
        assert cell_texts(out, "Trace", "A3") == ["Ünïcode 日本"]
        assert "-3" in cell_texts(out, "Trace", "B3")
        assert "1e-07" in cell_texts(out, "Trace", "C3")
        assert cell_texts(out, "Trace", "E3") == ["=SUM(A1)"]
        assert cell_texts(out, "My sheet", "A1") == ["only"]
        with pytest.raises(WorkbookError, match="empty"):
            cell_texts(out, "Trace", "D2")
    assert (tmp_path / "wFalse.xlsx").read_bytes() != (tmp_path / "wTrue.xlsx").read_bytes()
    again = tmp_path / "again.xlsx"
    write_workbook(again, {"Trace": rows, "My sheet": [["only"]]})
    assert again.read_bytes() == (tmp_path / "wFalse.xlsx").read_bytes(), "the same bytes"


def test_a_sheet_name_excel_refuses_is_refused(tmp_path: Path) -> None:
    for name in ("", "a/b", "x" * 32, "[1]"):
        with pytest.raises(ValueError):
            write_workbook(tmp_path / "x.xlsx", {name: [["a"]]})


def test_excel_opens_the_workbook_written(tmp_path: Path) -> None:
    """Where Excel is installed and scriptable over COM, it opens the workbook `trace`
    writes and reads its cells as written: text, a whole number and a decimal. Excel is run
    unseen and quit in a `finally`, whatever happens."""
    if os.name != "nt" or shutil.which("powershell") is None:
        pytest.skip("Excel is scripted over COM on Windows only")
    out = tmp_path / "trace.xlsx"
    write_workbook(out, {"Trace": [["binding", "value"], ["results.n", 1278354],
                                   ["results.share", 41.2]]})  # fmt: skip
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "try { $excel = New-Object -ComObject Excel.Application } catch { exit 3 }\n"
        "$excel.Visible = $false\n$excel.DisplayAlerts = $false\n"
        "try {\n"
        f"  $book = $excel.Workbooks.Open('{out}', 0, $true)\n"
        "  $sheet = $book.Worksheets.Item('Trace')\n"
        "  $sheet.Range('A2').Text; $sheet.Range('B2').Value2; $sheet.Range('B3').Value2\n"
        "  $book.Close($false)\n"
        "} finally {\n  $excel.Quit()\n"
        "  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)\n}\n"
    )  # fmt: skip
    ps1 = tmp_path / "open.ps1"
    ps1.write_text(script, encoding="utf-8")
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-File", str(ps1)],
                          capture_output=True, text=True, timeout=180, check=False)  # fmt: skip
    if done.returncode == 3:
        pytest.skip("Excel is not installed")
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["results.n", "1278354", "41.2"]


def test_trace_reads_a_latex_manuscript_s_bindings(tmp_path: Path, capsys) -> None:
    """A LaTeX manuscript's `\\mg{results.*}` is a row as a Markdown binding is."""
    root = tmp_path / "paper"
    assert main(["init", str(root), "--latex"]) == 0
    tex = root / "manuscript" / "main.tex"
    text = tex.read_text(encoding="utf-8")
    tex.write_text(text.replace("\\end{document}", "We read \\mg{results.n.held} reports.\n"
                                "\\end{document}"), encoding="utf-8")  # fmt: skip
    write_sources(root)
    emit(root, [("n.held", VALUE, {"display": DISPLAY, "at": HOLDS["cell"]})])
    project, _report = load_project(root)
    [row] = [row for row in tracing.trace_rows(project) if row.binding == "results.n.held"]
    assert row.file == "manuscript/main.tex" and row.state == tracing.CHECKED
