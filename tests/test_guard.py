"""The guard on a write, asked through one function (`guard.py`).

The hook asks it before an agent tool's edit, and lets through what it cannot tell: a hook that
stops a session over a file it cannot read is a hook the author takes out. What the app's
assistant would write is asked with `strict`, and there what cannot be told is no. What the hook
answers of each rule is held by `tests/test_hooks.py`; here is that the hook gives the guard's
answer, and that every way of not knowing ends in no where it is asked strictly.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_serve_text import _linked  # noqa: E402

from manuscript_guard import guard, guard_journal, guard_rules, hooks_confidential  # noqa: E402
from manuscript_guard.diagnostics import crashes  # noqa: E402
from manuscript_guard.guard import (  # noqa: E402
    ALLOWED,
    PERSON,
    REFUSED,
    Answer,
    asked,
    writing,
)
from manuscript_guard.hooks import dispatch  # noqa: E402

#: Every rule there is, by its name, with the module that holds it. One added goes in this list,
#: since the test below fails where the guard asks a rule that is not here.
RULES = {**dict.fromkeys((
    "_refusal", "_baseline", "_records_the_assistant", "_attests", "_excepts", "_judges",
    "_decides", "_answers", "_drops", "_an_approval", "_reserves", "_declares",
), guard_rules), "edited": hooks_confidential, "confirms": guard_journal}  # fmt: skip


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    for name, text in {
        "paper.yaml": "title: A paper\n",
        "authors.yaml": "authors: []\n",
        "manuscript/main.md": "# Results\n\nOne line.\n",
        "results/table.json": "{}\n",
        "approvals/ada.yaml": "author: Ada\n",
        "literature/passages.yaml": "passages: []\n",
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


@pytest.fixture(autouse=True)
def kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The faults of the tool recorded, as an author's are, in a folder of the test's own."""
    for name in (crashes.OFF, crashes.DEBUG, "CI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(crashes.FOLDER, str(tmp_path / "reports"))


def hook_says(event: dict, capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    """The hook's answer to an event, in the guard's words."""
    assert dispatch("guard-write", event) == 0
    said = capsys.readouterr().out.strip()
    if not said:
        return ALLOWED, ""
    given = json.loads(said)["hookSpecificOutput"]
    return ({"deny": REFUSED, "ask": PERSON}[given["permissionDecision"]],
            given["permissionDecisionReason"])  # fmt: skip


@pytest.mark.parametrize(
    ("file", "says"),
    [("manuscript/main.md", ALLOWED), ("paper.yaml", ALLOWED), ("results/table.json", REFUSED),
     ("approvals/ada.yaml", PERSON)],
)  # fmt: skip
def test_the_hook_gives_the_guards_answer_and_the_guard_gives_it_strictly_too(
    paper: Path, file: str, says: str, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(paper))
    event = writing(paper / file, "title: Another\n")
    answer = asked(event)
    assert (answer.says, answer.why) == hook_says(event, capsys)
    assert answer.says == says and bool(answer.why) == (says != ALLOWED)
    assert asked(event, strict=True) == answer
    assert answer.allowed == (says == ALLOWED)


# -------------------------------------------------------- what it cannot tell, strictly


def _nothing(paper: Path) -> dict:
    return {}


def _of_no_words(paper: Path) -> dict:
    return {"tool_input": "manuscript/main.md"}


def _of_a_stretch(paper: Path) -> dict:
    """The words it would change are not in the file."""
    file = str(paper / "manuscript" / "main.md")
    return {"tool_name": "Edit",
            "tool_input": {"file_path": file, "old_string": "Two", "new_string": "3"}}  # fmt: skip


def _of_a_notebook(paper: Path) -> dict:
    file = paper / "analysis.ipynb"
    file.write_text("{}", encoding="utf-8")
    return {"tool_input": {"notebook_path": str(file), "new_source": "x = 1"}}


def _of_text_that_is_none(paper: Path) -> dict:
    return {"tool_input": {"file_path": str(paper / "manuscript" / "main.md"), "content": None}}


def _in_no_paper(paper: Path) -> dict:
    loose = paper.parent / "notes.md"
    loose.write_text("Mine.\n", encoding="utf-8")
    return writing(loose, "Yours.\n")


def _not_there(paper: Path) -> dict:
    return writing(paper / "manuscript" / "new.md", "New.\n")


def _a_folder(paper: Path) -> dict:
    return writing(paper / "manuscript", "New.\n")


def _with_settings_that_do_not_parse(paper: Path) -> dict:
    """`results` may be anywhere: a file of any folder may be one the analysis wrote."""
    (paper / "paper.yaml").write_text("paths: {results: output\n", encoding="utf-8")
    return writing(paper / "manuscript" / "main.md", "New.\n")


def _with_a_path_that_names_no_folder(paper: Path) -> dict:
    (paper / "paper.yaml").write_text("paths:\n  results:\n", encoding="utf-8")
    return writing(paper / "manuscript" / "main.md", "New.\n")


def _over_bytes_that_are_no_text(paper: Path) -> dict:
    (paper / "manuscript" / "main.md").write_bytes("Déjà vu.\n".encode("cp1252"))
    return writing(paper / "manuscript" / "main.md", "New.\n")


def _over_yaml_that_does_not_parse(paper: Path) -> dict:
    (paper / "literature" / "passages.yaml").write_text("passages: [\n", encoding="utf-8")
    return writing(paper / "literature" / "passages.yaml", "passages: []\n")


def _into_yaml_that_does_not_parse(paper: Path) -> dict:
    return writing(paper / "literature" / "passages.yaml", "passages: [\n")


@pytest.mark.parametrize(
    ("event", "why"),
    [
        (_nothing, "does not say"),
        (_of_a_stretch, "does not say"),
        (_of_a_notebook, "does not say"),
        (_of_text_that_is_none, "does not say"),
        (_in_no_paper, "in no paper"),
        (_not_there, "no file"),
        (_a_folder, "no file"),
        (_with_settings_that_do_not_parse, "paper.yaml"),
        (_with_a_path_that_names_no_folder, "paper.yaml"),
        (_over_bytes_that_are_no_text, "UTF-8"),
        (_over_yaml_that_does_not_parse, "passages.yaml"),
        (_into_yaml_that_does_not_parse, "passages.yaml"),
    ],
)
def test_what_cannot_be_told_is_let_through_by_the_hook_and_refused_strictly(
    paper: Path, event: Callable[[Path], dict], why: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = event(paper)
    assert hook_says(given, capsys) == (ALLOWED, "")
    answer = asked(given, strict=True)
    assert answer.says == REFUSED and why in answer.why, answer
    for folder in (str(paper.parent), paper.parent.as_posix()):
        assert folder not in answer.why, "a model is told why, and a folder names the person"
    assert crashes.records() == [], "what an author's file says is no fault of the tool"


def test_an_event_of_another_shape_is_refused_strictly(paper: Path) -> None:
    for given in (_of_no_words(paper), {"tool_input": None}, [], None):
        assert asked(given, strict=True).says == REFUSED  # type: ignore[arg-type]


def test_a_file_named_from_no_folder_is_refused_strictly(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder a process runs in is not the paper's: the same name is another file there."""
    monkeypatch.chdir(paper)
    file = Path("manuscript/main.md")
    why = f"It cannot be told whether this may be written: {file} is not a whole path"
    assert asked(writing(file, "New.\n"), strict=True) == Answer(REFUSED, why)


def test_a_file_named_in_another_case_is_refused_strictly(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows gives the name as its folder has it, whatever case it was asked in; Linux finds
    no such file; and macOS finds it and keeps the case it was asked in, so that the rule on
    `results/` would say nothing of it."""
    event = writing(paper / "RESULTS" / "TABLE.JSON", "{}\n")
    assert asked(event, strict=True).says == REFUSED
    event = writing(paper / "manuscript" / "main.md", "New.\n")
    assert asked(event, strict=True).allowed
    monkeypatch.setattr(os, "listdir", lambda _folder: ["Manuscript", "Main.md"])
    answer = asked(event, strict=True)
    assert answer.says == REFUSED and "listed under" in answer.why


@pytest.mark.parametrize(
    ("settings", "at"),
    [('title: A paper\npaths:\n  figures: "C:\\Users\\Ada\\figs"\n', "cannot parse at line 3"),
     ("title: A paper: by Ada\n", "cannot parse at line 1"),
     ("title: *Ada wrote it\n", "cannot parse at line 1"),
     ("title: !Ada a paper\n", "cannot parse at line 1"),
     ("title: !!int Ada\n", "cannot parse"),
     ("paths:\n  figures: //ada-computer/figs\n", "`paths.figures`"),
     ("paths:\n  figures: [Ada]\n", "`paths.figures`"), ("paths: Ada\n", "`paths`")],
)  # fmt: skip
def test_a_strict_no_says_where_a_file_stopped_it_and_nothing_the_file_says(
    paper: Path, settings: str, at: str
) -> None:
    """The no goes to a model, and a reader quotes the line it stopped at, or a word of it."""
    (paper / "paper.yaml").write_text(settings, encoding="utf-8")
    answer = asked(writing(paper / "manuscript" / "main.md", "New.\n"), strict=True)
    assert answer.says == REFUSED and "paper.yaml" in answer.why and at in answer.why
    assert "ada" not in answer.why.lower()


@pytest.mark.parametrize("other", ["literature/Attested.yaml", "notes.yaml"])
def test_a_file_asked_for_by_another_name_is_judged_strictly_by_its_own(
    paper: Path, other: str
) -> None:
    """Another case of it on Windows, and a link to it. The rule goes by the name `attested.yaml`,
    and said nothing of either."""
    (paper / "literature" / "attested.yaml").write_text("values: []\n", encoding="utf-8")
    if other == "notes.yaml":
        _linked(paper / other, paper / "literature" / "attested.yaml")
    text = "values:\n- key: a\n  attested_by: Ada Lovelace\n"
    its_own = asked(writing(paper / "literature" / "attested.yaml", text), strict=True)
    assert its_own.says == PERSON
    answer = asked(writing(paper / other, text), strict=True)
    # Linux has no file of another case, and macOS keeps the case that was asked.
    assert answer == its_own if other == "notes.yaml" or os.name == "nt" else not answer.allowed


def test_values_that_repeat_without_end_are_refused_before_a_rule_spells_them_out(
    paper: Path,
) -> None:
    lists = "\n".join(f"  - &{name} [{', '.join([f'*{of}'] * 10)}]"
                      for of, name in zip("abcde", "bcdef", strict=True))  # fmt: skip
    text = f"kept:\n  - &a [1, 1, 1, 1, 1, 1, 1, 1, 1, 1]\n{lists}\n" \
           "passages:\n- {sentence: *f, judged_by: Ada}\n"  # fmt: skip
    answer = asked(writing(paper / "literature" / "passages.yaml", text), strict=True)
    assert answer.says == REFUSED and answer.why.endswith("passages.yaml: cannot parse")


@pytest.mark.parametrize("rule", RULES)
def test_a_rule_that_fails_lets_the_hook_go_on_and_is_a_no_strictly(
    paper: Path, rule: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*_given: object) -> str | None:
        raise KeyError("a fault of the rule")

    monkeypatch.setattr(RULES[rule], rule, broken)
    event = writing(paper / "manuscript" / "main.md", "New.\n")
    assert hook_says(event, capsys) == (ALLOWED, "")
    assert crashes.records() == []
    answer = asked(event, strict=True)
    assert answer.says == REFUSED and "KeyError" in answer.why
    assert "a fault of the rule" not in answer.why, "it may hold a line of the paper"
    assert [one["name"] for one in crashes.records()] == ["guard-write"]


def test_a_disk_that_answers_nothing_is_a_no_strictly_and_no_fault_of_the_tool(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = paper / "manuscript" / "main.md"

    def broken(*_given: object) -> str | None:
        raise PermissionError(13, "Access is denied", str(file))

    monkeypatch.setattr(guard_rules, "_refusal", broken)
    answer = asked(writing(file, "New.\n"), strict=True)
    why = "It cannot be told whether this may be written: Access is denied"
    assert answer == Answer(REFUSED, why)
    assert crashes.records() == []


def test_the_guard_asks_each_rule_once_and_no_other(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the test above holds of each rule, it holds of all of them."""
    met: list[str] = []
    for rule in RULES:
        monkeypatch.setattr(RULES[rule], rule, lambda *_given, name=rule: met.append(name))
    looks = []
    monkeypatch.setattr(guard, "_told", lambda look, path: looks.append(look) or look(path))
    assert asked(writing(paper / "manuscript" / "main.md", "New.\n"), strict=True).allowed
    assert sorted(met) == sorted(RULES) and len(looks) == len(RULES)


def test_an_event_that_says_two_things_is_read_strictly_for_the_file_and_its_text_alone(
    paper: Path,
) -> None:
    """A rule that found a patch beside the text would read the patch."""
    topics = paper / "literature" / "topics.yaml"
    topics.write_text("topics:\n- {id: age, name: Age}\n", encoding="utf-8")
    patch = "*** Begin Patch\n*** Update File: literature/topics.yaml\n@@\n-x\n+y\n*** End Patch"
    event = {"tool_name": "apply_patch", "cwd": str(paper),
             "tool_input": {"file_path": str(topics), "content": "topics: []\n",
                            "command": patch}}  # fmt: skip
    assert asked(event, strict=True).says == PERSON
