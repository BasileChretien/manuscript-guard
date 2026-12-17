"""`manuscript-guard lsp` as an editor meets it: started as a process and spoken to over its
standard input and output (tests/lsp_client.py), on a copy of the example (design page of the
language server, "Tests of the server").

A check run of the example takes some twenty seconds, so one session goes through the faults in
a few runs. tests/test_lsp_reading.py holds the parts that need no editor.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("pygls")

from lsp_client import Client, link_folder, uri  # noqa: E402

ERROR, WARNING, INFORMATION = 1, 2, 3


def _at(text: str, needle: str) -> tuple[int, int]:
    """Where `needle` first stands in `text`, as LSP counts: line and UTF-16 column from 0."""
    before = text[: text.index(needle)]
    line = before.count("\n")
    column = before[before.rfind("\n") + 1 :]
    return line, len(column.encode("utf-16-le")) // 2


def _starts(diagnostics: list[dict], code: str) -> list[tuple[int, int]]:
    return [(d["range"]["start"]["line"], d["range"]["start"]["character"])
            for d in diagnostics if d["code"] == code]  # fmt: skip


def _mentions(client: Client, path: Path, words: str) -> list[dict]:
    return [d for d in client.of(path) if words in d["message"]]


def test_an_editor_is_shown_the_check_on_save_and_g2_s_reading_as_the_author_types(
    project: Path, tmp_path: Path
) -> None:
    # The main text is opened through a link to the project's folder, as an editor opens a
    # file under a linked folder or a mapped drive: its diagnostics come to the name it was
    # opened by (round 1 of #1132).
    link_folder(tmp_path / "linked", project)
    main = tmp_path / "linked" / "manuscript" / "main.md"
    supplement = project / "manuscript" / "supplementary" / "S2_controls.md"
    client = Client(project)
    try:
        client.open(main)
        client.wait_run(0)
        # The example passes `check` at its stage.
        assert not [d for d in client.of(main) if d["severity"] == ERROR]
        assert client.registered, "the server asks to be told when paper.yaml or a result changes"

        # A binding replaced with its value, in the main text and in the supplement, and a table
        # row written by hand; the two later saves come during the run the first started.
        inlined = main.read_text(encoding="utf-8").replace(
            "\n{{results.case.n_cases}} of", "\n47 of", 1)  # fmt: skip
        client.save(main, inlined)
        client.until(lambda: client.runs_begun() >= 2, 120, "a run started by the save")
        client.open(supplement)
        text = supplement.read_text(encoding="utf-8")
        supplemented = text.replace("{{results.control.simulated.point}}", "1.42", 1)
        client.save(supplement, supplemented)
        tabled = inlined + "\n| Arm | n |\n|---|---|\n| A | 12 |\n"
        client.save(main, tabled)
        client.wait_run(2)
        time.sleep(3)
        # One run queued by the two saves during the second, and none stopped.
        assert client.runs_begun() == 3
        assert not [v for v in client.progress if "stopped" in str(v.get("message"))]
        assert _at(tabled, "47 of") in _starts(client.of(main), "unclassified-number")
        assert _starts(client.of(main), "hand-authored-table")
        assert _at(supplemented, "1.42") in _starts(client.of(supplement), "unclassified-number")

        # A number typed is shown before any save, at its place; a reading of a version
        # replaced before it was published is never published.
        typing = tabled.replace("# Results\n", "# Results\n\nWe saw 7.77 of them.\n", 1)
        client.change(main, typing)
        typed = tabled.replace("# Results\n", "# Results\n\nWe saw 8.88 of them.\n", 1)
        client.change(main, typed)
        client.until(lambda: _mentions(client, main, "'8.88'"), 60, "the reading while typing")
        found = _mentions(client, main, "'8.88'")
        assert [d["severity"] for d in found] == [ERROR]
        assert _starts(found, "unclassified-number") == [_at(typed, "8.88")]
        assert not [d for _path, _version, ds in client.published for d in ds
                    if "'7.77'" in d["message"]]  # fmt: skip
        # The check's findings below the typed line moved down with it.
        assert _at(typed, "47 of") in _starts(client.of(main), "unclassified-number")

        # With the reading while typing off, a number typed waits for the save.
        client.notify("workspace/didChangeConfiguration",
                      {"settings": {"manuscriptGuard": {"checkWhileTyping": False}}})  # fmt: skip
        later = typed.replace("We saw 8.88", "We saw 8.88 and 9.99", 1)
        client.change(main, later)
        time.sleep(3)
        assert not _mentions(client, main, "'9.99'")
        ended = client.runs_ended()
        client.save(main, later)
        client.wait_run(ended)
        assert _mentions(client, main, "'9.99'")

        # A results file edited by hand, and a journal with no profile, with no save in the
        # editor: the watched files start the run.
        results = project / "results" / "01_disproportionality.json"
        document = json.loads(results.read_text(encoding="utf-8"))
        document["values"]["ror.point"]["display"] = "9.99"  # as tests/test_corruption.py edits it
        results.write_text(json.dumps(document, indent=2), encoding="utf-8")
        paper = project / "paper.yaml"
        paper.write_text(paper.read_text(encoding="utf-8").replace(
            "target_journal: demo-journal", "target_journal: no-such-journal"), encoding="utf-8")
        client.changed_on_disk(results)
        client.changed_on_disk(paper)

        def shown_for(path: Path, code: str) -> list[dict]:
            return [d for d in client.of(path) if d["code"] == code]

        client.until(lambda: shown_for(results, "results-edited") and shown_for(
            paper, "journal-profile-missing"), 1200, "the run the watched files started")
        # A finding of no file is placed on the first line of paper.yaml.
        assert shown_for(paper, "journal-profile-missing")[0]["range"]["start"]["line"] == 0

        # The command checks the project of the document it is given, one not seen before
        # among them (round 1 of #1132).
        from manuscript_guard.scaffold import init_project

        second = tmp_path / "second"
        init_project(second)
        client.request("workspace/executeCommand", {
            "command": "manuscript-guard.check",
            "arguments": [uri(second / "manuscript" / "main.md")]})  # fmt: skip
        client.until(lambda: [v for v in client.progress if v.get("kind") == "begin"
                              and v.get("message") == str(second.resolve())],
                     600, "a run of the project the command named")  # fmt: skip
    finally:
        client.close()


def test_a_server_shut_down_with_a_spare_waiting_ends_it_and_complains_of_nothing(
    tmp_path: Path,
) -> None:
    """The first run of a project starts the next run's spare beside it, so a spare is waiting
    when the editor shuts the server down. Its pipes left open, asyncio would write a
    traceback for each to the server's error output, which the editor shows in its log."""
    from manuscript_guard.scaffold import init_project

    paper = tmp_path / "paper"
    init_project(paper)
    client = Client(paper)
    try:
        client.open(paper / "manuscript" / "main.md")
        client.wait_run(0)
    finally:
        client.close()
    said = b"".join(client.stderr).decode("utf-8", errors="replace")
    assert client.process.returncode == 0, said[-3000:]
    assert "Exception ignored" not in said and "unclosed" not in said, said[-3000:]


def test_without_pygls_lsp_says_which_command_installs_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main
    from manuscript_guard.cli_editor import INSTALL_WITH

    monkeypatch.setitem(sys.modules, "pygls", None)
    assert main(["lsp", "--stdio"]) == 2
    said = capsys.readouterr().err.splitlines()
    assert len(said) == 2 and "editor extra" in said[0]
    assert said[1].startswith(INSTALL_WITH) and ("pygls" in said[1] or "[editor]" in said[1])
