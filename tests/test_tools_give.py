"""What each tool's answer holds of a paper, held to what the tool says it gives.

A person is asked about each kind of thing before a model's provider is sent it, so a tool that
gives a kind it does not name would send what nobody was asked about. The paper here is the example,
with a word of its own in each kind of file, and each tool is run on it as an agent's call is.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.agent_tools import kinds
from manuscript_guard.agent_tools.folder import Folder, Outside
from manuscript_guard.agent_tools.tools import TOOLS, values
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.gates.review import file_digests

EXAMPLE = Path(__file__).resolve().parents[1] / "example"
MAIN, PLOT, MODEL = "manuscript/main.md", "figures/forest.py", "analysis/02_model.R"
SENT = "revision/round-1/submitted/main.md"
#: The word that stands in each kind of file, and nowhere else.
WORDS = {
    kinds.PAPER: "Zpaperish", kinds.RESULTS: "Zresultish", kinds.REFERENCES: "Zreferish",
    kinds.PASSAGES: "Zpassagish", kinds.CODE: "Zcodish", kinds.LETTER: "Zletterish",
    "data": "Zdatish",
}  # fmt: skip


@pytest.fixture(scope="module")
def marked(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("marked") / "paper"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", "__pycache__"))

    def adds(name: str, text: str) -> None:
        path = root / name
        was = path.read_text(encoding="utf-8") if path.exists() else ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(was + text, encoding="utf-8")

    adds(PLOT, '\n\ndef more(ax):\n    ax.text(0.5, 0.5, "OR 2.97 Zcodish")\n')
    adds(MODEL, "library(survival)\nfit <- glm(Zcodish ~ x, data = d)  # Zcodish\n")
    adds("data/reports.csv", ",".join(["Zdatish"] * 7) + "\n")
    adds("literature/references.bib", "\n@article{zed2020, title={Zreferish}, author={Zed, A},"
         " year={2020}, journal={J Inv}}\n")  # fmt: skip
    adds("literature/sources/zed2020.txt", "Zpassagish was seen in 41 of 90 adults.\n")
    adds(SENT, (root / MAIN).read_text(encoding="utf-8"))
    adds(MAIN, "\n\nZpaperish was seen in 77 adults [@zed2020].\n")
    for file in ("ledger", "passages"):
        _quotes(root / "literature" / f"{file}.yaml")
    results = root / "results" / "01_disproportionality.json"
    results.write_text(results.read_text(encoding="utf-8").replace(
        '"values": {', '"values": {"zed": {"value": "Zresultish", "display": "Zresultish", '
        '"label": true},', 1), encoding="utf-8")  # fmt: skip
    changed = [{"kind": "text", "quote": "Zletterish was never written here"}]
    points = [{"id": "1", "comment": "Zletterish: say more of the 12 lost."},
              {"id": "2", "comment": "Say more.", "response": "Zletterish, and 88 more.",
               "changed": changed}]  # fmt: skip
    (root / "revision" / "round-1.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/revision/1", "round": 1, "journal": "demo-journal",
        "received_on": "2026-08-04", "submitted_files": file_digests(load_project(root)[0]),
        "submitted_copy": {"main.md": "0" * 64},
        "reviewers": [{"id": "reviewer-1", "points": points}]}), encoding="utf-8")  # fmt: skip
    (root / "revision" / "letter.md").write_text(
        'Dear editor,\n\nYou wrote "Zletterish was seen in few adults".\n', encoding="utf-8"
    )
    return root


def _quotes(path: Path) -> None:
    """Put the word of a cited work into each quotation the file records."""
    said = path.read_text(encoding="utf-8")
    path.write_text(
        re.sub(r'(?m)^( +(?:quote|passage): ")(?=[A-Z])', r"\1Zpassagish ", said), encoding="utf-8"
    )


def held(root: Path, capsys, name: str, given: dict) -> frozenset[str]:
    """The kinds of files whose word is in what the tool answers."""
    from manuscript_guard.serve.jobs import asked

    line = asked({"command": TOOLS[name].command, "folder": str(root),
                  "values": values(TOOLS[name], Folder(root.resolve()), given,
                                   of_the_text=True)}).line  # fmt: skip
    capsys.readouterr()
    main(line)
    said = capsys.readouterr()
    assert said.out.strip(), said.err
    return frozenset(kind for kind, word in WORDS.items() if word in said.out + said.err)


#: Calls of the tools that read the paper, and what each answer is seen to hold here. An answer
#: on another paper may hold more, so a tool may name a kind that is not seen.
CALLS = [
    ("check", {}, {kinds.PAPER, kinds.PASSAGES, kinds.CODE, kinds.LETTER}),
    ("next_step", {"stage": "submission"}, {kinds.PASSAGES}),
    ("suggest_bindings", {}, set()),
    ("trace_numbers", {}, set()),
    ("explain_file", {"file": MAIN}, set()),
    ("impact", {"files": [MODEL]}, set()),
    ("impact", {"files": ["data/reports.csv"]}, set()),
    ("list_passages", {}, {kinds.PAPER}),
    ("read_text", {"file": MAIN}, {kinds.PAPER}),
    ("list_results", {}, {kinds.RESULTS}),
    ("list_references", {}, {kinds.REFERENCES}),
    ("read_code", {"file": MODEL}, {kinds.CODE}),
    ("compare_versions", {"old": SENT, "new": MAIN}, {kinds.PAPER}),
]  # fmt: skip


@pytest.mark.parametrize(("name", "given", "seen"), CALLS)
def test_an_answer_holds_no_kind_its_tool_does_not_name(
    marked: Path, capsys, monkeypatch, name: str, given: dict, seen: set[str]
) -> None:
    monkeypatch.chdir(marked)
    found = held(marked, capsys, name, given)
    assert found == seen and found <= TOOLS[name].gives


#: A table of patients, under names that a tool reading any text would take.
ROW = "Zylberstein;1951-03-02;melanoma;34"
PATIENTS = ["data/patients.csv", "data/notes.md", "revision/round-1/submitted/patients.md"]
QUOTING = [
    ("explain_file", {"file": "{}"}), ("compare_versions", {"old": "{}", "new": MAIN}),
    ("compare_versions", {"old": MAIN, "new": "{}"}),
    ("compare_versions", {"old": MAIN, "new": MAIN, "response": "{}"}),
    ("audit_paper", {"paper": ["{}"]}), ("audit_paper", {"paper": [MAIN], "against": ["{}"]}),
]  # fmt: skip


@pytest.fixture
def small(tmp_path: Path) -> Path:
    """A paper of one line that was sent once, with patients in three files."""
    root = tmp_path / "paper"
    note = "submitted_copy:\n  main.md: '0'\n"
    files = {"paper.yaml": "schema: paper/v1\ntitle: A paper\n", MAIN: "Adults.\n",
             SENT: "Adults.\n", "revision/round-1.yaml": note,
             "revision/letter.md": "Dear editor,\n", **dict.fromkeys(PATIENTS, ROW)}  # fmt: skip
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root.resolve()


def _refused(root: Path, name: str, given: dict) -> bool:
    try:
        values(TOOLS[name], Folder(root), given, of_the_text=True)
    except Outside as said:
        assert "no file of the paper's text" in str(said)
        return True
    return False


@pytest.mark.parametrize(("name", "given"), QUOTING)
def test_a_tool_that_quotes_a_file_is_held_to_the_text(small: Path, name: str, given: dict) -> None:
    for asked in (*PATIENTS, "revision/letter.md", "analysis"):
        call = {key: [one.format(asked) for one in value] if isinstance(value, list)
                else value.format(asked) for key, value in given.items()}  # fmt: skip
        values(TOOLS[name], Folder(small), call)  # As a client of `mcp` has it today.
        assert _refused(small, name, call), asked


def test_the_text_and_the_copy_that_was_sent_are_given(small: Path) -> None:
    assert not _refused(small, "compare_versions", {"old": SENT, "new": MAIN})
    assert not _refused(small, "explain_file", {"file": MAIN})
    assert not _refused(small, "impact", {"files": ["data/patients.csv"]})


def test_a_note_cannot_call_the_data_a_copy_of_what_was_sent(small: Path) -> None:
    """The names in a round's note are of its copy's folder, and one that leads out is none."""
    note = small / "revision" / "round-1.yaml"
    note.write_text("submitted_copy:\n  ../../../data/notes.md: '0'\n", encoding="utf-8")
    assert _refused(small, "explain_file", {"file": "data/notes.md"})
    for broken in ("[", "submitted_copy: 3\n", "- a list\n"):
        note.write_text(broken, encoding="utf-8")
        assert _refused(small, "explain_file", {"file": SENT})


def test_where_no_paper_can_be_read_nothing_is_its_text(small: Path) -> None:
    (small / "paper.yaml").write_text("[", encoding="utf-8")
    assert _refused(small, "explain_file", {"file": MAIN})


def test_a_file_whose_words_an_answer_shows_is_marked_as_quoted() -> None:
    """`impact` names a file and never says what stands in it."""
    for tool in TOOLS.values():
        for one in tool.arguments:
            if one.file:
                assert one.quoted == (tool.name != "impact"), (tool.name, one.name)


def test_every_tool_names_kinds_a_person_is_asked_about() -> None:
    for tool in TOOLS.values():
        assert tool.gives and tool.gives <= kinds.KINDS, tool.name
