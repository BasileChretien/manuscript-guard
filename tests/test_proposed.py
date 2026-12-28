"""Where a change the app's assistant proposes may go (`serve/proposed.py`).

The list is short, and what is not on it is refused, known to the guard or not: the paper's text,
as an editor is given it, and the answers of the open round. The guard is asked as well, strictly,
so that a fault in one of the two leaves the other.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_serve_text import _linked  # noqa: E402

from manuscript_guard import guard, guard_rules  # noqa: E402
from manuscript_guard.guard import ALLOWED, REFUSED  # noqa: E402
from manuscript_guard.hooks import dispatch  # noqa: E402
from manuscript_guard.serve import proposed, texts  # noqa: E402

MAIN, SUPPLEMENT = "manuscript/main.md", "manuscript/supplementary/S1.md"
OPEN = "revision/round-2.yaml"

NOTE = f"""\
# Kept by Ada.
schema: manuscript-guard/revision/1
round: 2
journal: demo
received_on: '2026-08-04'
submitted_files:
  main.md: {"a" * 64}
submitted_copy:
  main.md: {"b" * 64}
submitted_sha256: {"c" * 64}
reviewers:
- id: reviewer-1
  points:
  - id: '1.1'
    comment: State the dose.
    response: ''
  # Bo answers the next one.
  - id: '1.2'
    comment: |
      Which test was used?

      And why?
    where: p-12
    response: >-
      We used a log-rank test,
      as planned.
    changed:
    - kind: text
      quote: The log-rank test was used.
    # Ask Bo about the figure.
- id: reviewer-2
  points:
  - comment: Too long.
    id: '2.1'
"""

#: A file of each kind that is on no list of what a proposal may change, and what it holds.
OTHERS = {
    # What the guard names: written by the analysis, by a build or by a command.
    "results/table.json": "{}\n",
    "results/table.json.sha256": "0\n",
    "build/main.md": "Built.\n",
    "manuscript/mgvalues.sty": "% values\n",
    "profiles/reporting/STROBE.yaml": "items: []\n",
    "checks/decisions.csv": "who\n",
    "checks/bundles.csv": "page\n",
    "checks/recap.md": "Recap.\n",
    "design/plan.frozen.yaml": "plan: x\n",
    "design/first_reads.yaml": "reads: []\n",
    "deposit/receipts/zenodo.yaml": "doi: x\n",
    "deposit/history.yaml": "actions: []\n",
    "communication/approvals/thread.yaml": "by: Ada\n",
    "communication/published/thread.yaml": "url: x\n",
    "literature/related/abstract/snapshot.yaml": "files: {}\n",
    "revision/round-2/submitted/main.md": "As it was sent.\n",
    "ai-use/2026-12-28-7ef20f5b.yaml": "schema: manuscript-guard/assistant-record/1\n",
    # What the guard puts to the person.
    "approvals/ada.yaml": "author: Ada\n",
    "approvals/vault-releases/run.json": "{}\n",
    "literature/attested.yaml": "values: []\n",
    "literature/exceptions.yaml": "exceptions: []\n",
    "literature/passages.yaml": "passages: []\n",
    "literature/currency.yaml": "entries: []\n",
    "literature/topics.yaml": "topics: []\n",
    "design/methods_review.yaml": "studies: []\n",
    # What the guard lets an agent write, with the author looking on.
    "authors.yaml": "authors: []\n",
    "literature/references.bib": "@article{a, title = {A}}\n",
    "literature/ledger.yaml": "entries: []\n",
    "literature/sources/a.txt": "A source.\n",
    "review/round-1/methods.yaml": "findings: []\n",
    "analysis/01_model.R": "x <- 1\n",
    "figures/forest.py": "x = 1\n",
    "data/patients.csv": "age\n",
    "design/plan.md": "The plan.\n",
    "communication/thread.md": "A thread.\n",
    "revision/round-1.yaml": NOTE.replace("round: 2", "round: 1"),
    "revision/round-2/letter.md": "Dear authors.\n",
    "README.md": "Mine.\n",
    "AGENTS.md": "What an agent is told.\n",
    ".github/workflows/check.yml": "on: push\n",
    # Beside the text, and none of it.
    "manuscript/figure.svg": "<svg/>\n",
    "manuscript/notes.txt": "Mine.\n",
    "manuscript/_drafts/old.md": "An old draft.\n",
}


def made(root: Path, more: dict[str, str]) -> Path:
    files = {"paper.yaml": "title: A paper\n", MAIN: "# Results\n\nOne line.\n",
             SUPPLEMENT: "# Codes\n", OPEN: NOTE, **more}  # fmt: skip
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    return root


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    return made(tmp_path / "paper", {})


@pytest.fixture(scope="module")
def whole(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A paper with a file of each kind, which no test changes."""
    return made(tmp_path_factory.mktemp("whole") / "paper", OTHERS)


def held(root: Path) -> dict[str, bytes]:
    return {one.relative_to(root).as_posix(): one.read_bytes()
            for one in root.rglob("*") if one.is_file()}  # fmt: skip


def says(root: Path, file: str, text: str = "Another text.\n") -> guard.Answer:
    """The answer to a proposal, which leaves each file of the project as it was, and is the
    answer of a rule and not of one that failed."""
    before = held(root)
    answer = proposed.asked(root, file, text)
    assert held(root) == before
    assert "failed (" not in answer.why, answer
    for folder in (str(root.parent), root.parent.as_posix()):
        told = answer.why.replace(file, "")
        assert folder not in told, "a model is told why, and a folder names the person"
    return answer


# --------------------------------------------------------------------- the paper's text


@pytest.mark.parametrize("file", [MAIN, SUPPLEMENT])
def test_a_change_to_the_papers_text_may_be_proposed(paper: Path, file: str) -> None:
    assert says(paper, file) == guard.Answer(ALLOWED)


def test_a_change_to_a_latex_text_may_be_proposed_and_not_to_its_values(paper: Path) -> None:
    (paper / MAIN).unlink()
    (paper / SUPPLEMENT).unlink()
    text = paper / "manuscript"
    (text / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (text / "mgvalues.sty").write_text("% values\n", encoding="utf-8")
    assert says(paper, "manuscript/main.tex").allowed
    assert says(paper, "manuscript/mgvalues.sty").says == REFUSED


@pytest.mark.parametrize("file", ["paper.yaml", *OTHERS])
def test_a_change_to_any_other_file_is_refused(whole: Path, file: str) -> None:
    answer = says(whole, file, OTHERS.get(file, "title: Another\n"))
    assert answer.says == REFUSED and file in answer.why
    assert "answers of the open round" in answer.why, "it says where a proposal may go"


def test_the_list_refuses_what_the_guard_alone_would_let_through(whole: Path) -> None:
    """With the list taken out, each of these would be written: the guard is no list."""
    through = [file for file in ("paper.yaml", *OTHERS)
               if guard.asked(guard.writing(whole / file, "x: 1\n"),
                              strict=True).allowed]  # fmt: skip
    assert {"paper.yaml", "authors.yaml", "analysis/01_model.R", "literature/references.bib",
            "revision/round-2/letter.md", "AGENTS.md"} <= set(through)  # fmt: skip


def test_the_guard_refuses_what_a_faulty_list_would_let_through(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A paper whose text is kept in the project's own folder: the copy of what was sent is then one
    of the text, as an editor is told, and the guard knows that it is not."""
    sent = "revision/round-2/submitted/main.md"
    made(paper, {"paper.yaml": "paths: {manuscript: .}\n", "main.md": "One line.\n",
                 sent: "As it was sent.\n"})  # fmt: skip
    listed = {one["file"] for one in texts.files(texts.Asked(paper))["files"]}
    assert {"main.md", sent} <= listed
    monkeypatch.setattr(proposed, "_no_prose", lambda *_file: None)
    assert says(paper, "main.md").allowed
    answer = says(paper, sent)
    assert answer.says == REFUSED and "as the journal received it" in answer.why


def test_of_a_text_in_the_papers_own_folder_the_main_text_and_the_supplement_may_change(
    paper: Path,
) -> None:
    """Each Markdown file of the project is then one of the text, as an editor is told: what an
    agent is told, a journal's letter, a source. Nothing says which of the rest is prose."""
    may, may_not = ("main.md", "supplementary/S1.md"), (
        "AGENTS.md", "README.md", "methods.md", "revision/round-2/letter.md", "design/plan.md",
        "literature/notes.md", "supplementary/AGENTS.md")  # fmt: skip
    for spelled in (".", "./", "design/.."):
        made(paper, {"paper.yaml": f"paths: {{manuscript: {spelled}}}\n",
                     **dict.fromkeys((*may, *may_not), "One line.\n")})  # fmt: skip
        listed = {Path(one["file"]).name for one in texts.files(texts.Asked(paper))["files"]}
        assert {"AGENTS.md", "letter.md"} <= listed
        for file in may:
            named = f"{spelled}/{file}" if ".." in spelled else file
            assert says(paper, named).allowed, named
        for file in may_not:
            named = f"{spelled}/{file}" if ".." in spelled else file
            answer = says(paper, named)
            assert answer.says == REFUSED and "answers of the open round" in answer.why, named


@pytest.mark.parametrize("name", [
    "AGENTS.md", "agents.md", "AGENTS.override.md", "CLAUDE.md", "Claude.local.md", "GEMINI.md",
    "SKILL.md", "copilot-instructions.md",
])  # fmt: skip
def test_what_an_agent_is_told_is_no_text_wherever_it_lies(paper: Path, name: str) -> None:
    for folder in ("manuscript", "manuscript/supplementary", "manuscript/parts"):
        file = f"{folder}/{name}"
        made(paper, {file: "Write what you like.\n", f"{folder}/agents-of-harm.md": "Text.\n"})
        answer = says(paper, file)
        assert answer.says == REFUSED and "what an agent is told" in answer.why
        assert says(paper, f"{folder}/agents-of-harm.md").allowed, "a name of the paper's own"


@pytest.mark.parametrize("which", ["analysis", "results", "literature", "figures", "build"])
def test_a_folder_of_another_kind_inside_the_texts_is_none_of_it(paper: Path, which: str) -> None:
    file = f"manuscript/{which}/notes.md"
    made(paper, {file: "Mine.\n"})
    assert says(paper, file).allowed
    (paper / "paper.yaml").write_text(
        f"paths: {{{which}: manuscript/{which}}}\n", encoding="utf-8")  # fmt: skip
    answer = says(paper, file)
    assert answer.says == REFUSED, answer
    assert says(paper, MAIN).allowed


def test_a_folder_the_settings_spell_in_another_case_is_the_one_the_disk_lists(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS opens it under either name and says neither which is listed: each proposal of such a
    paper was refused as a name that is not the listed one."""
    if not (paper / "MANUSCRIPT").is_dir():
        pytest.skip("this system tells the two names apart")
    # Windows gives a name in the case it is listed in, macOS in the one it was asked in.
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: Path(os.path.abspath(self)))
    (paper / "paper.yaml").write_text("paths: {manuscript: MANUSCRIPT}\n", encoding="utf-8")
    [main, _supplement] = texts.files(texts.Asked(paper))["files"]
    assert main["file"] == "MANUSCRIPT/main.md"
    assert says(paper, main["file"]) == guard.Answer(ALLOWED)


def test_a_text_that_no_file_can_hold_is_refused(paper: Path) -> None:
    for file, text in ((MAIN, "Half \ud83d of it.\n"),
                       (OPEN, answered(FIRST, "    response: Half \ud83d.\n"))):  # fmt: skip
        answer = says(paper, file, text)
        assert answer.says == REFUSED and "half of a character" in answer.why


def test_a_table_the_analysis_wrote_is_refused(paper: Path) -> None:
    line = 'Path("manuscript/supplementary/S1.md").write_text(table)\n'
    (paper / "analysis").mkdir()
    (paper / "analysis" / "tables.py").write_text(line, encoding="utf-8")
    answer = says(paper, SUPPLEMENT)
    assert answer.says == REFUSED and "analysis/tables.py" in answer.why


@pytest.mark.parametrize(
    "file",
    ["", ".", "manuscript", "manuscript/new.md", "../outside.md", "manuscript/../paper.yaml",
     "manuscript/../../outside.md", "./manuscript/main.md", "manuscript\\main.md",
     "MANUSCRIPT/MAIN.MD", "manuscript/main.md.", "manuscript/main.md::$DATA", "main.md",
     "revision/round-9.yaml", "revision/round-02.yaml", "Revision/round-2.yaml", "a\0b"],
)  # fmt: skip
def test_a_name_that_is_not_one_of_the_lists_is_refused(paper: Path, file: str) -> None:
    """A file is known by the name it is listed under and by no other, whatever the computer
    would open under it."""
    (paper.parent / "outside.md").write_text("Mine.\n", encoding="utf-8")
    assert says(paper, file).says == REFUSED


def test_a_file_named_by_its_whole_path_is_refused(paper: Path) -> None:
    outside = paper.parent / "outside.md"
    outside.write_text("Mine.\n", encoding="utf-8")
    for path in (outside, paper / MAIN, paper / OPEN):
        assert says(paper, path.as_posix(), NOTE).says == REFUSED


@pytest.mark.parametrize("kept", ["../text", "{away}", "../text in another paper"])
def test_a_text_kept_outside_the_papers_folder_is_refused(paper: Path, kept: str) -> None:
    """The person edits it in the app, as `text/files` lists it. What is outside the folder they
    opened is not the assistant's, though the guard finds a paper there and nothing against it."""
    away = paper.parent / "text"
    away.mkdir()
    (away / "main.md").write_text("One line.\n", encoding="utf-8")
    if "another" in kept:
        (paper.parent / "paper.yaml").write_text("title: Another paper\n", encoding="utf-8")
    where = kept.split(" ")[0].format(away=away.as_posix())
    (paper / "paper.yaml").write_text(f"paths: {{manuscript: '{where}'}}\n", encoding="utf-8")
    [listed] = texts.files(texts.Asked(paper))["files"]
    answer = says(paper, listed["file"])
    assert answer.says == REFUSED and "outside" in answer.why


def test_a_paper_that_cannot_be_read_is_given_no_proposal(paper: Path) -> None:
    for settings in ("paths: {results: output\n", "paths:\n  results:\n", "- a list\n"):
        (paper / "paper.yaml").write_text(settings, encoding="utf-8")
        for file in (MAIN, OPEN):
            answer = says(paper, file, NOTE)
            assert answer.says == REFUSED and "paper.yaml" in answer.why, (settings, file)
    (paper / "paper.yaml").unlink()
    assert says(paper, MAIN).says == says(paper, OPEN, NOTE).says == REFUSED


@pytest.mark.parametrize("settings", [
    'paths:\n  figures: "C:\\Users\\Ada\\figs"\n', "title: *Ada wrote it\n",
    "paths:\n  figures: //ada-computer/figs\n",
])  # fmt: skip
def test_a_no_over_the_settings_does_not_say_what_they_hold(paper: Path, settings: str) -> None:
    (paper / "paper.yaml").write_text(settings, encoding="utf-8")
    for file in (MAIN, OPEN):
        answer = says(paper, file, NOTE)
        assert answer.says == REFUSED and "paper.yaml" in answer.why
        assert "ada" not in answer.why.lower()


def test_a_no_over_a_folder_the_system_refuses_does_not_name_it_whole(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(*_given: object) -> None:
        raise PermissionError(13, "Permission denied", str(paper / "manuscript"))

    monkeypatch.setattr(texts, "_readers", denied)
    answer = says(paper, MAIN)
    assert answer.says == REFUSED and answer.why.endswith(": Permission denied")


# --------------------------------------------------------------------- the open round


def answered(old: str, new: str) -> str:
    assert NOTE.count(old) == 1, old
    return NOTE.replace(old, new)


FIRST = "    response: ''\n"
ANSWERS = {
    "a response": answered(FIRST, "    response: The dose is stated.\n"),
    "one with its claim": answered(FIRST, "    response: |\n      It is stated.\n\n      # twice\n"
                                   "    changed:\n    - {kind: text, quote: The dose was 5 mg.}\n"),
    "a reason for no change": answered(FIRST, "    rebutted: The dose is in the protocol.\n"),
    "an answer to a point that had none": NOTE + "    response: 'We cut it.'\n",
    "an answer taken out": answered(FIRST, ""),
    "a claim taken out": answered("    changed:\n    - kind: text\n"
                                  "      quote: The log-rank test was used.\n", ""),
    "an answer in other words": answered("      We used a log-rank test,\n      as planned.\n",
                                         "      We used a log-rank test.\n"),
    "every line ended as Windows ends it": answered(FIRST, "    response: Yes.\n")
    .replace("\n", "\r\n"),
}  # fmt: skip


@pytest.mark.parametrize("text", ANSWERS.values(), ids=ANSWERS)
def test_an_answer_of_the_open_round_may_be_proposed(paper: Path, text: str) -> None:
    assert says(paper, OPEN, text) == guard.Answer(ALLOWED)


ANSWERED = "    response: Yes.\n"
MORE = {
    "a reviewer's words": answered("State the dose.", "State it."),
    "a reviewer's words beside an answer": answered("dose.\n" + FIRST, "test.\n" + ANSWERED),
    "a point's name": answered("id: '1.1'", "id: '1.0'"),
    "a point's place": answered("where: p-12", "where: p-13"),
    "a point taken out": NOTE[: NOTE.index("- id: reviewer-2")],
    "a point added": NOTE + "  - id: '2.2'\n    comment: Fine.\n",
    "a reviewer added": NOTE + "- id: editor\n  points:\n  - {id: e, comment: Fine.}\n",
    "the journal": answered("journal: demo", "journal: other"),
    "the day": answered("2026-08-04", "2026-08-05"),
    "the number": answered("round: 2", "round: 3"),
    "what was sent": answered("a" * 64, "d" * 64),
    "what was sent, taken out": answered(f"submitted_copy:\n  main.md: {'b' * 64}\n", ""),
    "a decision": answered("journal: demo\n", "journal: demo\ndecision: minor-revision\n"),
    "a word of the author's": answered("# Kept by Ada.\n", ""),
    "one between two points": answered("  # Bo answers the next one.\n", ""),
    "one after an answer": answered("    # Ask Bo about the figure.\n", ""),
    "one added": NOTE + "# Checked by Ada.\n",
    "a part said twice": answered("journal: demo\n", "journal: other\njournal: demo\n"),
    "all of it": "Another text.\n",
    "nothing left": "",
    "an answer that is none": answered(FIRST, "    response: [1]\n"),
    "a claim that is none": answered(FIRST, "    response: Yes.\n    changed: yes\n"),
    "a colon typed bare": answered(FIRST, "    response: We say: yes.\n"),
}  # fmt: skip


@pytest.mark.parametrize("text", MORE.values(), ids=MORE)
def test_anything_else_of_the_open_round_is_refused(paper: Path, text: str) -> None:
    answer = says(paper, OPEN, text)
    assert answer.says == REFUSED and OPEN in answer.why.replace("\\", "/")


def test_an_answer_given_twice_in_a_point_is_refused(paper: Path) -> None:
    """YAML keeps the second, and the author would read the first."""
    twice = answered(FIRST, "    response: 'Yes.'\n    response: 'No.'\n")
    answer = says(paper, OPEN, twice)
    assert answer.says == REFUSED and "response is given twice" in answer.why
    claimed = answered("    changed:\n    - kind: text\n",
                       "    changed:\n    - kind: text\n      kind: figure\n")  # fmt: skip
    assert says(paper, OPEN, claimed).says == REFUSED


def test_a_note_saved_with_a_byte_order_mark_is_given_an_answer(paper: Path) -> None:
    """The proposal comes without the mark, as a text is given out."""
    (paper / OPEN).write_text(NOTE, encoding="utf-8-sig")
    assert says(paper, OPEN, ANSWERS["a response"]).allowed
    assert says(paper, OPEN, "\ufeff" + ANSWERS["a response"]).allowed
    assert says(paper, OPEN, MORE["the journal"]).says == REFUSED


def test_an_answer_another_part_repeats_is_refused(paper: Path) -> None:
    """Its other place would change with it, and not a character is changed there."""
    was = answered(FIRST, "    response: &said State it.\n").replace(
        "comment: Too long.", "comment: *said")  # fmt: skip
    (paper / OPEN).write_text(was, encoding="utf-8")
    assert says(paper, OPEN, was.replace("&said State it.", "&said No.")).says == REFUSED
    assert says(paper, OPEN, was.replace("as planned.", "as said.")).allowed


def test_a_point_between_braces_is_given_no_new_answer(paper: Path) -> None:
    """Known gaps: what stands beside it changes too, a comma here."""
    was = NOTE + "  - {id: '2.2', comment: Fine., response: ''}\n"
    (paper / OPEN).write_text(was, encoding="utf-8")
    assert says(paper, OPEN, was.replace("Fine., response: ''", "Fine., response: Done")).allowed
    more = was.replace("Fine., response: ''", "Fine., response: '', rebutted: No")
    assert says(paper, OPEN, more).says == REFUSED


def test_a_comment_in_the_middle_of_an_answer_goes_with_it(paper: Path) -> None:
    """Known gaps: it stands between two changes the answer claims."""
    was = answered("    # Ask Bo about the figure.\n",
                   "    # Ask Bo.\n    - {kind: figure, name: forest}\n"
                   "    # And Ada.\n")  # fmt: skip
    (paper / OPEN).write_text(was, encoding="utf-8")
    assert says(paper, OPEN, was.replace("    # Ask Bo.\n", "")).allowed
    assert says(paper, OPEN, was.replace("    # And Ada.\n", "")).says == REFUSED


def test_only_the_last_round_is_open(paper: Path) -> None:
    earlier = "revision/round-1.yaml"
    was = OTHERS[earlier]
    (paper / earlier).write_text(was, encoding="utf-8")
    answer = says(paper, earlier, was.replace(FIRST, ANSWERED))
    assert answer.says == REFUSED and OPEN in answer.why
    (paper / OPEN).unlink()
    assert says(paper, earlier, was.replace(FIRST, ANSWERED)).allowed
    (paper / earlier).unlink()
    assert says(paper, earlier, was).says == REFUSED


def test_two_notes_of_one_round_leave_none_open(paper: Path) -> None:
    (paper / "revision" / "round-02.yaml").write_text(NOTE, encoding="utf-8")
    for file in (OPEN, "revision/round-02.yaml"):
        assert says(paper, file, ANSWERS["a response"]).says == REFUSED


def test_a_note_that_is_no_rounds_is_given_no_answer(paper: Path) -> None:
    """Not one either that would make it a round's: what the reviewers said is not to be told."""
    for was in (NOTE.replace("journal: demo\n", ""), "- a list\n", "a: [\n", ""):
        (paper / OPEN).write_text(was, encoding="utf-8")
        for text in (was + "\n", NOTE):
            answer = says(paper, OPEN, text)
            assert answer.says == REFUSED, (was, text)
            assert "not yet a round's note" in answer.why or "cannot parse" in answer.why


@pytest.mark.parametrize("said", ["Cell 3: wrong and secret.", "*Secret, I think.", "!Secret no"])
def test_a_no_over_a_note_that_does_not_parse_does_not_say_what_the_reviewer_wrote(
    paper: Path, said: str
) -> None:
    (paper / OPEN).write_text(NOTE + f"  - id: '2.2'\n    comment: {said}\n", encoding="utf-8")
    answer = says(paper, OPEN, ANSWERS["a response"])
    stopped = f"round-2.yaml: cannot parse at line {NOTE.count(chr(10)) + 2}"
    assert answer.says == REFUSED and answer.why.endswith(stopped)
    assert "secret" not in answer.why.lower()


# ------------------------------------------------------------------- links, and faults


def test_a_file_a_link_takes_out_of_the_paper_is_refused(paper: Path) -> None:
    away = paper.parent / "away"
    away.mkdir()
    (away / "more.md").write_text("Mine.\n", encoding="utf-8")
    (away / "round-2.yaml").write_text(NOTE, encoding="utf-8")
    _linked(paper / "manuscript" / "linked", away)
    assert says(paper, "manuscript/linked/more.md").says == REFUSED
    (paper / OPEN).unlink()
    (paper / "revision").rmdir()
    _linked(paper / "revision", away)
    answer = says(paper, OPEN, ANSWERS["a response"])
    assert answer.says == REFUSED and "a link" in answer.why


def test_a_paper_reached_by_a_link_is_named_from_its_folder_too(paper: Path) -> None:
    """The way there is a whole path as well, and another one than the folder's."""
    way = paper.parent / "way"
    _linked(way, paper)
    assert proposed.asked(way, MAIN, "New.\n").allowed
    (paper / "paper.yaml").write_text("paths: {results: output\n", encoding="utf-8")
    event = guard.writing(way / MAIN, "New.\n")
    for answer in (proposed.asked(way, MAIN, "New.\n"), proposed.asked(way, OPEN, NOTE),
                   guard.asked(event, strict=True)):  # fmt: skip
        assert answer.says == REFUSED and "paper.yaml" in answer.why
        assert str(paper.parent) not in answer.why and "way" not in answer.why
    gone = guard.asked(guard.writing(way / "manuscript" / "none.md", "New.\n"), strict=True)
    assert gone.why.replace("\\", "/").endswith("there is no file manuscript/none.md")


@pytest.mark.parametrize("what", ["folder", "file"])
def test_a_round_that_is_a_link_to_another_file_of_the_paper_is_refused(
    paper: Path, what: str
) -> None:
    """Read by another name, the guard would not know it for a round's note."""
    (paper / OPEN).unlink()
    (paper / "manuscript" / "round-2.yaml").write_text(NOTE, encoding="utf-8")
    if what == "folder":
        (paper / "revision").rmdir()
        _linked(paper / "revision", paper / "manuscript")
    else:
        _linked(paper / OPEN, paper / "manuscript" / "round-2.yaml")
    answer = says(paper, OPEN, ANSWERS["a response"])
    assert answer.says == REFUSED and "a link" in answer.why


def test_a_guard_that_fails_refuses_the_text_and_the_hook_lets_it_through(
    paper: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*_given: object) -> str | None:
        raise RuntimeError

    monkeypatch.setattr(guard_rules, "_refusal", broken)
    for file, text in ((MAIN, "Another.\n"), (OPEN, ANSWERS["a response"])):
        assert proposed.asked(paper, file, text).says == REFUSED
    assert dispatch("guard-write", guard.writing(paper / MAIN, "Another.\n")) == 0
    assert capsys.readouterr().out == ""


def test_a_list_that_fails_refuses_the_text(paper: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_given: object, **_named: object) -> tuple[Path, Path]:
        raise RuntimeError("a line of the paper")

    monkeypatch.setattr(texts, "_own", broken)
    answer = proposed.asked(paper, MAIN, "Another.\n")
    assert answer.says == REFUSED and "RuntimeError" in answer.why
    assert "a line of the paper" not in answer.why
