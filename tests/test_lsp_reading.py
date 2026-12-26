"""The language server's parts that need no editor: where a finding stands in the editor's
lines, which findings an edited document shows, the queue of check runs, and the reading while
typing held to `check` (design page of the language server, "Tests of the server").

tests/test_lsp.py speaks to the server itself, as an editor does.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from manuscript_guard.editor import diagnostics, edits, runs
from manuscript_guard.editor.positions import UTF8, UTF16, UTF32, lines_of, span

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


def test_the_underline_runs_to_the_last_of_a_finding_s_words() -> None:
    line = "\N{MATHEMATICAL ITALIC SMALL P} was shown to be safe, and more"
    words = "was shown to be safe"
    first = line.index(words) + 1
    placed = span([line], 1, first, UTF16, first + len(words) - 1)
    # The letter before the words is two units to the editor, and one character here.
    assert (placed.start, placed.end) == (first, first + len(words))
    mark = diagnostics.mark(
        {"gate": "G4", "code": "a-code", "severity": "warn", "message": "said", "path": __file__,
         "line": 1, "col": first, "last_col": first + len(words) - 1, "key": "k",
         "route": {"skill": "a-skill"}},
        Path(__file__).parent, lambda _path: [line], UTF16,
    )  # fmt: skip
    assert (mark.span, mark.key, mark.gate, mark.route) == (
        placed, "k", "G4", {"skill": "a-skill"})  # fmt: skip
    # The line edited since, and shorter than the finding's last column: to its end.
    assert span(["was shown"], 1, 1, UTF16, 20).end == len("was shown")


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
        {"code": "a", "path": str(marked), "line": 1, "col": 10, "last_col": 13},
        {"code": "at-the-mark", "path": str(marked), "line": 1, "col": 1, "last_col": None},
        {"code": "b", "path": str(marked), "line": 2, "col": 10},
        {"code": "c", "path": str(plain), "line": 1, "col": 9},
    ]}  # fmt: skip
    found = by_file(report, tmp_path)
    columns = {f["code"]: f["col"] for fs in found.values() for f in fs}
    assert columns == {"a": 9, "at-the-mark": 1, "b": 10, "c": 9}
    assert {f["last_col"] for fs in found.values() for f in fs if f["code"] == "a"} == {12}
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
    """The check's findings that the pass gave on the text the check read give way to the pass's
    over the text now. Every other finding of the check stands, moved, among them one of G2
    with a code the pass gives too: `pointers` says `unresolved-binding` of a `{{ref...}}`
    (round 1 of #1132)."""
    passed = [{"gate": "G2", "code": "unclassified-number", "line": 3, "col": 1, "message": "old"}]
    checked = [
        {"gate": "G2", "code": "unclassified-number", "line": 3, "col": 1, "message": "old"},
        {"gate": "G1", "code": "results-edited", "line": 3, "message": "kept"},
        {"gate": "G2", "code": "unresolved-binding", "line": 2, "col": 5, "message": "kept too"},
        {"gate": "G2", "code": "unquoted-result", "line": None, "message": "no line"},
    ]
    typed = [{"gate": "G2", "code": "unclassified-number", "line": 4, "col": 1, "message": "new"}]
    before, now = ["a", "b", "c"], ["a", "added", "b", "c"]
    shown = edits.merged(checked, before, now, typed, passed)
    assert [(f["message"], f["line"]) for f in shown] == [
        ("kept", 4), ("kept too", 3), ("no line", None), ("new", 4)]  # fmt: skip
    # The pass's finding at another place, or said otherwise, is not the check's finding.
    for other in ({"line": 2}, {"col": 2}, {"message": "other"}, {"gate": "G7"}):
        shown = edits.merged(checked, before, now, typed, [{**passed[0], **other}])
        assert "old" in [f["message"] for f in shown], other
    # With the reading while typing off, the check's findings all stand, moved the same way.
    shown = edits.merged(checked, before, now, None, passed)
    assert [(f["message"], f["line"]) for f in shown] == [
        ("old", 4), ("kept", 4), ("kept too", 3), ("no line", None)]  # fmt: skip


def test_a_path_through_a_link_is_the_file_it_leads_to(tmp_path: Path) -> None:
    """`find_root` resolves the paths `check` and the reading give, while an editor names a file
    as it was opened: through a link, a mapped drive or another case (round 1 of #1132)."""
    from lsp_client import link_folder

    from manuscript_guard.editor.unsaved import key

    real = tmp_path / "real"
    (real / "manuscript").mkdir(parents=True)
    link_folder(tmp_path / "link", real)
    assert key(tmp_path / "link" / "manuscript" / "main.md") == key(real / "manuscript" / "main.md")
    assert key(str(real / "manuscript" / ".." / "manuscript")) == key(real / "manuscript")


def test_a_reading_of_a_version_replaced_while_it_ran_is_never_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A change that comes while the reading of the version before it is under way: that
    reading's findings are never shown, and the new version's are (round 1 of #1132)."""
    pytest.importorskip("pygls")
    import threading

    from manuscript_guard.editor import server, unsaved

    (tmp_path / "paper.yaml").write_text("stage: drafting\n", encoding="utf-8")
    path = tmp_path / "main.md"
    path.write_text("saved\n", encoding="utf-8")
    started, release = threading.Event(), threading.Event()

    def reading(_loaded: object, at: Path, text: str) -> list[dict]:
        if text != "saved\n":  # the reading of the text being typed, held until released
            started.set()
            release.wait(10)
        return [{"gate": "G2", "code": "unclassified-number", "severity": "fail", "line": 1,
                 "col": 1, "path": str(at), "message": f"read {text.strip()}"}]  # fmt: skip

    monkeypatch.setattr(unsaved, "read_unsaved", reading)

    class Document:
        version, source = 1, "saved\n"

    class Workspace:
        position_encoding = "utf-16"

        def get_text_document(self, _uri: str) -> Document:
            return Document

    class Server:
        workspace = Workspace()
        published: list = []

        def text_document_publish_diagnostics(self, params: object) -> None:
            self.published.append(params)

        def window_log_message(self, params: object) -> None:
            raise AssertionError(params)

    editor = server.Editor(Server())
    loaded = unsaved.Loaded(None, "drafting", {unsaved.key(path): path})
    project = server.Project(tmp_path, settings=unsaved.Settings(None, loaded, None))
    editor.projects[unsaved.key(tmp_path)] = project
    opened = server.Opened(path.as_uri(), path, tmp_path, saved="saved\n", checked="saved\n")
    editor.opened[unsaved.key(path)] = opened

    def shown() -> list[str]:
        return [d.message for params in Server.published for d in params.diagnostics]

    async def scenario() -> None:
        Document.version, Document.source = 2, "first\n"
        editor.typed_later(opened, at_once=True)
        while not started.is_set():
            await asyncio.sleep(0.01)
        Document.version, Document.source = 3, "second\n"
        editor.typed_later(opened)  # as the change does
        release.set()
        for _ in range(1000):
            if "read second" in shown():
                return
            await asyncio.sleep(0.01)

    asyncio.run(scenario())
    assert "read second" in shown()
    assert "read first" not in shown()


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


@pytest.mark.skipif(sys.version_info < (3, 11), reason="3.10 has no PYTHONSAFEPATH (Known gaps)")
def test_a_module_at_the_project_s_root_is_not_imported_by_the_check(project: Path) -> None:
    """The check runs with the project's root as its folder, under `python -m`, which would put
    that folder first on the module path."""
    (project / "yaml.py").write_text("raise SystemExit('the project folder was read')\n",
                                     encoding="utf-8")  # fmt: skip
    outcome = asyncio.run(runs.run_check(project))
    assert outcome.report is not None, outcome.said


def test_the_summary_is_what_check_prints_last() -> None:
    found = [{"severity": "fail"}, {"severity": "warn"}, {"severity": "info", "question": True}]
    assert runs.summary({"stage": "drafting", "findings": found}) == (
        "1 failing, 1 warning, at stage drafting")  # fmt: skip


# ------------------------------------------------------------- the reading while typing


def test_the_reading_of_a_saved_file_is_what_check_says_of_it_from_g2_s_pass(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each manuscript file of the example, in the main text and in the supplement, with a
    number typed, a table row written by hand, a binding misspelt and one malformed, and a
    pointer to a table that is not there: every finding the reading while typing gives on its
    saved text is one `check --json` gives for that file, with the same code, severity, line,
    columns, message, key and route, one number typed twice in a sentence among them. Edited,
    the file shows the check's other findings, the pointer's `unresolved-binding` among
    them, and the reading's over the new text (round 1 of #1132)."""
    from collections import Counter

    from manuscript_guard.cli import main
    from manuscript_guard.editor.positions import lines_of
    from manuscript_guard.editor.unsaved import key, load, read_unsaved

    folder = project / "manuscript"
    files = sorted(folder.rglob("*.md"))
    assert any("supplementary" in path.parts for path in files)
    # `check` reads a byte-order mark as a character of the first line (Known gaps).
    assert not [path for path in files if path.read_bytes().startswith(b"\xef\xbb\xbf")]
    for path in files:
        # In words of each file's own: one sentence in two files has its keys numbered in both.
        own = "".join(letter for letter in path.stem if letter.isalpha())
        seeded = f"\n\nIn {own} we saw 4.37 of them, " \
                 "and {{results.no_such_key}} and {{results.}}.\n\n" \
                 f"The {own} part saw 4.37 of them, and 4.37 again.\n\n" \
                 f"| Arm | n |\n|---|---|\n| {own} | 12 |\n\n" \
                 "See {{ref.table.no_such_table}}.\n"  # fmt: skip
        path.write_text(path.read_text(encoding="utf-8") + seeded, encoding="utf-8")

    capsys.readouterr()
    main(["check", str(project), "--json"])
    report = json.loads(capsys.readouterr().out)

    def said(finding: dict) -> tuple:
        return (finding["gate"], finding["code"], finding["severity"], finding.get("line"),
                finding["col"], finding["last_col"], finding["message"], finding["key"],
                json.dumps(finding["route"], sort_keys=True))  # fmt: skip

    loaded = load(project).loaded
    assert loaded is not None
    for path in files:
        checked = [f for f in report["findings"] if f.get("path") and key(f["path"]) == key(path)]
        saved = path.read_text(encoding="utf-8")
        passed = read_unsaved(loaded, loaded.files[key(path)], saved)
        assert {"unclassified-number", "unresolved-binding", "malformed-placeholder",
                "hand-authored-table"} <= {f["code"] for f in passed}, path  # fmt: skip
        assert Counter(map(said, passed)) <= Counter(map(said, checked)), path
        others = Counter(map(said, checked)) - Counter(map(said, passed))
        assert [s for s in others if s[:2] == ("G2", "unresolved-binding")], path
        edited = saved + "\nOne more line, and 5.55.\n"
        typed = read_unsaved(loaded, loaded.files[key(path)], edited)
        shown = edits.merged(checked, lines_of(saved), lines_of(edited), typed, passed)
        assert Counter(map(said, shown)) == others + Counter(map(said, typed)), path
