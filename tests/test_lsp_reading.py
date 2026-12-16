"""The language server's parts that need no editor: where a finding stands in the editor's
lines, which findings an edited document shows, the queue of check runs, and the reading while
typing held to `check` (design page of the language server, "Tests of the server").

tests/test_lsp.py speaks to the server itself, as an editor does.
"""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pytest

from manuscript_guard.editor import diagnostics, edits, runs
from manuscript_guard.editor.positions import UTF8, UTF16, UTF32, lines_of, span
from manuscript_guard.gates.numbers_file import CODES

SOURCE = Path(__file__).resolve().parents[1] / "src" / "manuscript_guard"


# ----------------------------------------------------------------------------- positions


def test_a_character_outside_the_bmp_before_a_number_moves_its_column_by_two_utf16_units() -> None:
    line = "\U0001f600 we saw 4.37, then 5"
    at = line.index("4.37")
    by16 = span([line], 1, at + 1, UTF16)
    by32 = span([line], 1, at + 1, UTF32)
    by8 = span([line], 1, at + 1, UTF8)
    assert (by16.start, by16.end) == (at + 1, at + 5)
    assert (by32.start, by32.end) == (at, at + 4)
    assert (by8.start, by8.end) == (at + 3, at + 7)


@pytest.mark.parametrize(
    ("line", "word", "covered"),
    [
        ("We saw (4.37).", "4.37", "4.37"),
        ("p = 0.03; then", "0.03", "0.03"),
        ("ends with 12", "12", "12"),
        ("a lone ) here", ")", ")"),
        ("{{results.x}}, as said", "{{results.x}}", "{{results.x}}"),
    ],
)
def test_the_underline_runs_to_the_end_of_the_word(line: str, word: str, covered: str) -> None:
    at = line.index(word)
    placed = span([line], 1, at + 1, UTF16)
    assert line[placed.start : placed.end] == covered


def test_a_finding_with_no_column_or_no_line_or_past_the_end_is_placed() -> None:
    lines = lines_of("first line\r\n  second, indented  \nthird")
    assert lines == ["first line", "  second, indented  ", "third"]
    whole = span(lines, 2, None, UTF16)
    assert lines[1][whole.start : whole.end] == "second, indented"
    assert span(lines, None, None, UTF16).line == 0
    assert span(lines, 40, 1, UTF16).line == 2
    assert span(lines, 3, 99, UTF16).start == len("third")


# --------------------------------------------------------------------------- diagnostics


def test_a_finding_s_severity_and_message_are_said_as_the_ci_annotation_says_them() -> None:
    finding = {"gate": "G2", "code": "x", "severity": "fail", "message": "said", "hint": "do"}
    assert diagnostics.severity(finding) == diagnostics.ERROR
    assert diagnostics.severity({**finding, "severity": "warn"}) == diagnostics.WARNING
    assert diagnostics.severity({**finding, "severity": "info"}) == diagnostics.INFORMATION
    assert diagnostics.message(finding) == "said\ndo"
    question = {**finding, "severity": "info", "question": True, "hint": None}
    assert diagnostics.severity(question) == diagnostics.INFORMATION
    assert diagnostics.message(question) == "Question: said"


def test_a_finding_on_no_file_goes_on_the_first_line_of_paper_yaml(tmp_path: Path) -> None:
    (tmp_path / "manuscript").mkdir()
    (tmp_path / "manuscript" / "main.md").write_text("x\n", encoding="utf-8")
    paper = tmp_path / "paper.yaml"
    assert diagnostics.target({"path": None}, tmp_path) == (paper, "")
    assert diagnostics.target({"path": str(tmp_path / "manuscript")}, tmp_path) == (
        paper, "manuscript/: ")  # fmt: skip
    assert diagnostics.target({"path": "manuscript/main.md"}, tmp_path) == (
        tmp_path / "manuscript" / "main.md", "")  # fmt: skip
    assert diagnostics.target({"path": str(tmp_path / "gone.md")}, tmp_path) == (
        paper, "gone.md: ")  # fmt: skip
    placed = diagnostics.mark(
        {"code": "journal-profile-missing", "severity": "fail", "message": "no profile",
         "path": str(tmp_path / "manuscript"), "line": 7, "col": 3},
        tmp_path, lambda _path: ["stage: drafting"], UTF16,
    )  # fmt: skip
    assert placed.path == paper and placed.span.line == 0
    assert placed.message.startswith("manuscript/: no profile")


def test_a_file_saved_with_a_byte_order_mark_has_its_first_line_at_the_editor_s_columns(
    tmp_path: Path,
) -> None:
    pytest.importorskip("pygls")
    from manuscript_guard.editor.server import by_file, disk_text

    marked = tmp_path / "marked.md"
    marked.write_bytes("﻿# Title 4.37\nline two 5.1\n".encode())
    plain = tmp_path / "plain.md"
    plain.write_bytes(b"# Title 4.37\n")
    # As `check` counts: the mark is the first character of the first line.
    report = {"findings": [
        {"code": "a", "path": str(marked), "line": 1, "col": 10},
        {"code": "at-the-mark", "path": str(marked), "line": 1, "col": 1},
        {"code": "b", "path": str(marked), "line": 2, "col": 10},
        {"code": "c", "path": str(plain), "line": 1, "col": 9},
    ]}  # fmt: skip
    found = by_file(report, tmp_path)
    columns = {f["code"]: f["col"] for fs in found.values() for f in fs}
    assert columns == {"a": 9, "at-the-mark": 1, "b": 10, "c": 9}
    lines = lines_of(disk_text(marked))
    placed = diagnostics.mark(next(f for f in found[next(iter(found))] if f["code"] == "a"),
                              tmp_path, lambda _path: lines, UTF16)  # fmt: skip
    assert lines[0][placed.span.start : placed.span.end] == "4.37"


# --------------------------------------------------------------------------------- edits


def test_a_finding_moves_by_the_lines_added_or_removed_above_it() -> None:
    before = ["# Results", "one", "two", "three"]
    where = edits.moved(before, ["# Results", "new", "new too", "one", "two", "three"])
    assert [where(n) for n in (1, 2, 3, 4)] == [1, 4, 5, 6]
    where = edits.moved(before, ["# Results", "three"])
    assert where(4) == 2
    # A line edited stays on its line; one taken out goes to the place it was.
    where = edits.moved(before, ["# Results", "one, edited", "two", "three"])
    assert where(2) == 2
    where = edits.moved(before, ["# Results", "three"])
    assert where(2) == 2 and where(3) == 2


def test_an_edited_document_shows_the_pass_over_its_text_in_place_of_the_check_s() -> None:
    checked = [
        {"gate": "G2", "code": "unclassified-number", "line": 3, "message": "old"},
        {"gate": "G1", "code": "results-edited", "line": 3, "message": "kept"},
        # Another gate's finding with a code of the pass's is the check's still.
        {"gate": "G7", "code": "unresolved-binding", "line": 2, "message": "kept too"},
        {"gate": "G2", "code": "unquoted-result", "line": None, "message": "no line"},
    ]
    typed = [{"gate": "G2", "code": "unclassified-number", "line": 4, "message": "new"}]
    before, now = ["a", "b", "c"], ["a", "added", "b", "c"]
    shown = edits.merged(checked, before, now, typed)
    assert [(f["message"], f["line"]) for f in shown] == [
        ("kept", 4), ("kept too", 3), ("no line", None), ("new", 4)]  # fmt: skip
    # With the reading while typing off, the check's findings all stand, moved the same way.
    shown = edits.merged(checked, before, now, None)
    assert [(f["message"], f["line"]) for f in shown] == [
        ("old", 4), ("kept", 4), ("kept too", 3), ("no line", None)]  # fmt: skip


def _codes(module: str, functions: set[str] | None = None) -> set[str]:
    """Each code `module`'s functions (or those named) give: `code=` and `code = ` a string."""
    tree = ast.parse((SOURCE / module).read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or (functions and node.name not in functions):
            continue
        for sub in ast.walk(node):
            keyword = isinstance(sub, ast.keyword) and sub.arg == "code"
            assigned = isinstance(sub, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "code" for t in sub.targets
            )
            given = sub.value if keyword or assigned else None
            for leaf in ast.walk(given) if given is not None else ():
                if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str):
                    found.add(leaf.value)
    return found


#: Where G2's pass over one file finds what it says, module by module.
PASS = {
    "gates/numbers_file.py": None,
    "gates/numbers.py": {"unreadable_header", "abstract_in_header", "_fenced_code", "_listings"},
    "gates/numbers_intervals.py": {"_interval_order"},
    "gates/numbers_typed.py": {"_typed_finding", "_undeclared_threshold"},
    "gates/figure_source.py": {"judge_code_numbers"},
}


def test_the_pass_s_codes_are_those_its_code_gives() -> None:
    assert set().union(*(_codes(module, names) for module, names in PASS.items())) == CODES


def test_no_other_check_of_g2_gives_one_of_the_pass_s_codes_on_a_manuscript_file() -> None:
    """Else an edited document would lose that check's finding while the author types. Two
    say one of them of another file: `_paper_yaml_prose` of `paper.yaml`, and the replies to
    the reviewers (`numbers_replies`) of the reply."""
    elsewhere = set()
    for module in ("gates/numbers.py", "gates/numbers_intervals.py", "gates/numbers_typed.py"):
        tree = ast.parse((SOURCE / module).read_text(encoding="utf-8"))
        names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        rest = names - (PASS.get(module) or set()) - {"_paper_yaml_prose"}
        elsewhere |= _codes(module, rest)
    for module in ("gates/labels.py", "gates/data_dates.py", "gates/numbers_settings.py",
                   "gates/bound_units.py", "gates/bound_comparisons.py", "gates/pointers.py",
                   "gates/pointers_latex.py", "gates/custodian.py"):  # fmt: skip
        elsewhere |= _codes(module)
    assert not elsewhere & CODES


# ---------------------------------------------------------------------------------- runs


def test_a_save_during_a_run_queues_exactly_one_more_run_and_stops_none() -> None:
    async def scenario() -> tuple[int, list[runs.Outcome]]:
        gates: list[asyncio.Event] = []
        done: list[runs.Outcome] = []

        async def start() -> runs.Outcome:
            gates.append(asyncio.Event())
            await gates[-1].wait()
            return runs.Outcome({"findings": [], "run": len(gates)})

        async def ended(outcome: runs.Outcome) -> None:
            done.append(outcome)

        queue = runs.Runs(start, ended)
        queue.ask()
        await asyncio.sleep(0)
        for _ in range(3):  # three saves while the first run goes on
            queue.ask()
        assert len(gates) == 1
        gates[0].set()
        while len(gates) < 2:
            await asyncio.sleep(0)
        gates[1].set()
        while queue.running:
            await asyncio.sleep(0)
        return len(gates), done

    started, done = asyncio.run(scenario())
    assert started == 2
    assert [outcome.report["run"] for outcome in done] == [1, 2]


def test_a_run_that_prints_no_report_says_why(tmp_path: Path) -> None:
    outcome = asyncio.run(runs.run_check(tmp_path))
    assert outcome.report is None
    assert "paper.yaml" in outcome.said and outcome.said in outcome.log


def test_a_run_past_its_limit_is_stopped(project: Path) -> None:
    outcome = asyncio.run(runs.run_check(project, limit=0.5))
    assert outcome.report is None
    assert outcome.said.endswith("it had not ended after 0.5 seconds")


def test_the_summary_is_what_check_prints_last() -> None:
    found = [{"severity": "fail"}, {"severity": "warn"}, {"severity": "info", "question": True}]
    assert runs.summary({"stage": "drafting", "findings": found}) == (
        "1 failing, 1 warning, at stage drafting")  # fmt: skip


# ------------------------------------------------------------- the reading while typing


def test_the_reading_of_a_saved_file_is_what_check_says_of_it_from_g2_s_pass(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each manuscript file of the example, in the main text and in the supplement, with a
    number typed, a table row written by hand, a binding misspelt and one malformed: the reading
    while typing of its saved text gives what `check --json` gives for that file from G2's
    pass, the same codes, severities, lines, columns and messages."""
    from manuscript_guard.cli import main
    from manuscript_guard.editor.unsaved import key, load, read_unsaved

    folder = project / "manuscript"
    files = sorted(folder.rglob("*.md"))
    assert any("supplementary" in path.parts for path in files)
    # `check` reads a byte-order mark as a character of the first line (Known gaps).
    assert not [path for path in files if path.read_bytes().startswith(b"\xef\xbb\xbf")]
    seeded = "\n\nWe saw 4.37 of them, and {{results.no_such_key}} and {{results.}}.\n\n" \
             "| Arm | n |\n|---|---|\n| A | 12 |\n"  # fmt: skip
    for path in files:
        path.write_text(path.read_text(encoding="utf-8") + seeded, encoding="utf-8")

    capsys.readouterr()
    main(["check", str(project), "--json"])
    report = json.loads(capsys.readouterr().out)

    def said(finding: dict) -> tuple:
        return (finding["code"], finding["severity"], finding.get("line"), finding.get("col"),
                finding["message"])  # fmt: skip

    loaded = load(project).loaded
    assert loaded is not None
    for path in files:
        checked = sorted(said(f) for f in report["findings"]
                         if f.get("path") and key(f["path"]) == key(path) and edits.is_the_pass(f))
        typed = sorted(said(f) for f in read_unsaved(loaded, loaded.files[key(path)],
                                                     path.read_text(encoding="utf-8")))
        assert {"unclassified-number", "unresolved-binding", "malformed-placeholder",
                "hand-authored-table"} <= {code for code, *_ in checked}, path  # fmt: skip
        assert typed == checked, path
