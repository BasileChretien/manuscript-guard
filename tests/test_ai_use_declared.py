"""`review --ai-use --json` and `declare ai-use`: what the records show of a model's work as data,
and the authors' word for what no record shows, written in `authors.yaml` in a person's name.

DESIGN.md, "The AI-use statement names the models the records hold". A front end asks the authors in
plain words, shows them what the records hold and what the paper will print, and writes their answer
by this command. So each test holds one of three things: the document says all of it, the file keeps
every other line, and nothing is written in a name that is not an author's.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

from manuscript_guard import ai_use_declared, statement
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.gates.ai_use import KINDS, model_work
from manuscript_guard.scaffold import AUTHORS

BINDING = "{{statement.ai_use}}"
READING = {
    "schema": "manuscript-guard/review/1", "reader": "openai/gpt-5.1",
    "reviewed_on": "2026-11-20", "round": 1,
    "provenance": {"provider": "openai", "model": "gpt-5.1", "model_reported": "gpt-5.1-2026"},
    "findings": [{"id": "f1", "severity": "minor", "finding": "x",
                  "resolution": "Edited in Word as gpt (openai/gpt-5.1) suggested: y"}],
}  # fmt: skip
DRAFTED = ("--tool", "Claude Opus 5", "--provider", "Anthropic", "--purpose", "drafting",
           "--what", "It drafted the Introduction, which the authors rewrote.")  # fmt: skip


@pytest.fixture
def paper(project: Path) -> Path:
    """The example with no record of a model at work."""
    for work in model_work(load_project(project)[0]):
        (project / work.record).unlink(missing_ok=True)
    return project


def read_by_a_model(root: Path, name: str = "gpt", **changed: Any) -> None:
    folder = root / "review" / "round-1"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.yaml").write_text(yaml.safe_dump({**READING, **changed}), encoding="utf-8")


def place(root: Path, text: str = BINDING) -> None:
    path = root / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n## Use of AI\n\n{text}\n",
                    encoding="utf-8")  # fmt: skip


def told(root: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    """What `review --ai-use --json` prints, held to its schema."""
    capsys.readouterr()
    assert main(["review", str(root), "--ai-use", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("ai-use")).validate(said)
    return said


def declare(root: Path, *words: str, who: str = "Ada Example") -> int:
    return main(["declare", "ai-use", str(root), "--as", who, *words])


def held(root: Path) -> dict[str, Any] | None:
    return (load_project(root)[0].authors or {}).get("ai_use")


# ------------------------------------------------------------------------------ as data


def test_every_kind_of_record_is_listed_those_with_none_too(paper: Path, capsys) -> None:
    """A page that lists the kinds takes them from here, so that a kind added is on it."""
    said = told(paper, capsys)
    assert [one["kind"] for one in said["kinds"]] == [kind.name for kind in KINDS]
    assert len(said["kinds"]) == 8
    assert all(one["title"] and one["did"] and one["records"] == [] for one in said["kinds"])


def test_the_kinds_are_those_the_records_can_have() -> None:
    from manuscript_guard.gates import ai_use

    can = [did for did, *_rest in ai_use._KINDS.values()]
    can += [ai_use.APPRAISED, ai_use.ASSISTED]
    assert [kind.did for kind in KINDS] == can


def test_a_record_says_its_model_its_file_and_its_day(paper: Path, capsys) -> None:
    read_by_a_model(paper)
    said = told(paper, capsys)
    ((kind, record),) = [(one["kind"], each) for one in said["kinds"] for each in one["records"]]
    assert kind == "manuscript-reading"
    assert record == {
        "provider": "openai", "model": "gpt-5.1", "reported": "gpt-5.1-2026",
        "record": "review/round-1/gpt.yaml", "number": 1, "on": "2026-11-20", "taken": 1,
        "assistant": None,
    }  # fmt: skip


def test_with_no_declaration_it_says_why_there_is_no_statement(paper: Path, capsys) -> None:
    read_by_a_model(paper)
    said = told(paper, capsys)
    assert said["declaration"] is None
    assert said["statement"]["text"] is None
    assert "declares nothing" in said["statement"]["why"]


def test_with_one_it_gives_the_statement_as_the_paper_prints_it(paper: Path, capsys) -> None:
    read_by_a_model(paper)
    assert declare(paper, *DRAFTED) == 0
    said = told(paper, capsys)
    printed = statement.ai_use_statement(load_project(paper)[0]).plain
    assert said["statement"]["text"] == printed and said["statement"]["why"] is None
    assert "gpt-5.1 (openai) read the manuscript" in printed and "Claude Opus 5" in printed
    assert said["declaration"] == {
        "declared_by": "Ada Example", "declared_on": date.today().isoformat(), "reviewed": False,
        "uses": [{"tool": "Claude Opus 5", "provider": "Anthropic", "purpose": "drafting",
                  "what": "It drafted the Introduction, which the authors rewrote."}],
    }  # fmt: skip


def test_it_says_where_the_statement_stands_in_the_text(paper: Path, capsys) -> None:
    assert told(paper, capsys)["statement"]["written"] == BINDING
    assert told(paper, capsys)["statement"]["placed_in"] == []
    place(paper, f"<!-- {BINDING} -->")
    assert told(paper, capsys)["statement"]["placed_in"] == []
    place(paper)
    assert told(paper, capsys)["statement"]["placed_in"] == ["manuscript/main.md"]


def test_it_names_who_may_declare_and_what_a_use_can_be_for(paper: Path, capsys) -> None:
    said = told(paper, capsys)
    assert said["authors"] == ["Ada Example", "Blaise Sample"]
    properties = load_schema("authors")["properties"]["ai_use"]["properties"]
    assert [one["purpose"] for one in said["purposes"]] == (
        properties["uses"]["items"]["properties"]["purpose"]["enum"])  # fmt: skip
    assert all(one["says"] for one in said["purposes"])


def test_json_of_another_flag_is_refused_and_names_ai_use(paper: Path, capsys) -> None:
    assert main(["review", str(paper), "--digest", "--json"]) == 2
    assert "--ai-use" in capsys.readouterr().err


# --------------------------------------------------------------------------- the command


def test_it_writes_who_when_and_each_use(paper: Path, capsys) -> None:
    assert declare(paper, *DRAFTED, "--tool", "DeepL", "--provider", "", "--purpose",
                   "translation", "--what", "A quotation from\n  the German.") == 0  # fmt: skip
    assert held(paper) == {
        "declared_by": "Ada Example", "declared_on": date.today().isoformat(),
        "uses": [
            {"tool": "Claude Opus 5", "provider": "Anthropic", "purpose": "drafting",
             "what": "It drafted the Introduction, which the authors rewrote."},
            {"tool": "DeepL", "purpose": "translation", "what": "A quotation from the German."},
        ],
    }  # fmt: skip
    said = capsys.readouterr().out
    assert "Ada Example" in said and "DeepL" in said and BINDING in said


@pytest.mark.parametrize("who", ["ada example", "Example", "ada.example@invalid.example",
                                 "0000-0002-1825-0097"])  # fmt: skip
def test_the_name_written_is_the_one_authors_yaml_gives(paper: Path, who: str) -> None:
    assert declare(paper, "--none", who=who) == 0
    assert held(paper)["declared_by"] == "Ada Example"


def test_none_says_the_records_are_the_whole_of_it(paper: Path) -> None:
    assert declare(paper, "--none") == 0
    assert held(paper)["uses"] == []
    made = statement.ai_use_statement(load_project(paper)[0])
    assert made.sentences == (statement.NONE_USED,)


def _refused(root: Path, capsys, *words: str, who: str = "Ada Example") -> str:
    """What the command says as it refuses, with the file as it was."""
    path = root / "authors.yaml"
    before = path.read_bytes()
    capsys.readouterr()
    assert declare(root, *words, who=who) == 2
    assert path.read_bytes() == before
    return capsys.readouterr().err


def test_somebody_who_is_no_author_declares_nothing(paper: Path, capsys) -> None:
    assert "not an author" in _refused(paper, capsys, "--none", who="Nobody Here")


def test_a_model_declares_nothing_though_authors_yaml_lists_it(paper: Path, capsys) -> None:
    path = paper / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("given: Ada", "given: Claude")
                    .replace("family: Example", "family: Opus 5", 1), encoding="utf-8")  # fmt: skip
    assert "a person" in _refused(paper, capsys, "--none", who="Claude Opus 5")


def test_nothing_said_of_the_use_is_refused(paper: Path, capsys) -> None:
    assert "--none" in _refused(paper, capsys)
    assert "--none" in _refused(paper, capsys, "--none", *DRAFTED)


@pytest.mark.parametrize(("words", "said"), [
    (("--tool", "DeepL", "--purpose", "translation"), "--what"),
    (("--tool", "DeepL", "--what", "A quotation."), "--purpose"),
    ((*DRAFTED, "--tool", "DeepL", "--purpose", "translation", "--what", "A quotation."),
     "--provider"),
    (("--tool", " ", "--purpose", "translation", "--what", "A quotation."), "tool"),
    (("--tool", "DeepL", "--purpose", "translation", "--what", " . "), "what"),
    ((*DRAFTED, *DRAFTED), "twice"),
])  # fmt: skip
def test_a_use_not_said_whole_is_refused(paper: Path, capsys, words: tuple, said: str) -> None:
    assert said in _refused(paper, capsys, *words)


def test_a_use_declared_already_is_not_lost_without_a_word(paper: Path, capsys) -> None:
    """Run again for a second tool, it took the first one's place, and the paper said one."""
    second = ("--tool", "DeepL", "--provider", "", "--purpose", "translation",
              "--what", "A quotation.")  # fmt: skip
    assert declare(paper, *DRAFTED) == 0
    said = _refused(paper, capsys, *second)
    assert "Claude Opus 5" in said and "--replace" in said
    assert "--replace" in _refused(paper, capsys, "--none")
    assert declare(paper, *DRAFTED, *second) == 0
    assert [use["tool"] for use in held(paper)["uses"]] == ["Claude Opus 5", "DeepL"]
    assert declare(paper, "--none", "--replace") == 0
    assert held(paper)["uses"] == []


#: What somebody typed under `ai_use` by hand that is no declaration, or has more in it than one is
#: read for, and the words of theirs that are to be said.
TYPED = {
    "a sentence": ("ai_use: We used ChatGPT for editing.", ["We used ChatGPT for editing."]),
    "a sentence on two lines": ("ai_use: |\n  We used ChatGPT\n  for editing.",
                                ["We used ChatGPT for editing."]),
    "one use, with no `uses`": (
        "ai_use: {tool: ChatGPT, purpose: editing, what: Polished the Discussion}",
        ["{tool: ChatGPT, purpose: editing, what: Polished the Discussion}"]),
    "a list": ("ai_use:\n  - tool: ChatGPT\n    purpose: editing\n    what: Polished",
               ["[{tool: ChatGPT, purpose: editing, what: Polished}]"]),
    "`uses` with one use and no list": (
        "ai_use:\n  declared_by: Ada Example\n  uses: {tool: ChatGPT, what: Polished}",
        ["{declared_by: Ada Example, uses: {tool: ChatGPT, what: Polished}}"]),
    "a name and a day, and no `uses`": (
        "ai_use: {declared_by: Ada Example, declared_on: 2026-11-20}", ["Ada Example"]),
    "a word": ("ai_use: false", ["false"]),
    "a use that is a sentence": (
        "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n"
        "  uses: [ChatGPT polished the Discussion]", ["ChatGPT polished the Discussion"]),
    "a key of a use that is not known": (
        "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n  uses:\n"
        "    - {tool: ChatGPT, version: '5.1', purpose: editing, what: Polished}",
        ["version: 5.1, of ChatGPT"]),
    "a list where a text goes": (
        "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n  uses:\n"
        "    - {tool: ChatGPT, purpose: editing, what: [Polished, Shortened]}",
        ["what: [Polished, Shortened], of ChatGPT"]),
    "a key of the block that is not known": (
        "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n"
        "  notes: Bo has the chats\n  uses: []", ["notes: Bo has the chats"]),
    "two who declare": (
        "ai_use:\n  declared_by: [Ada Example, Blaise Sample]\n  declared_on: 2026-11-20\n"
        "  uses: []", ["declared_by: [Ada Example, Blaise Sample]"]),
    "`reviewed` in words": (
        "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n"
        "  reviewed: by all of us\n  uses: []", ["reviewed: by all of us"]),
}  # fmt: skip


def _type(root: Path, block: str) -> str:
    path = root / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8") + f"\n{block}\n", encoding="utf-8")
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", TYPED)
def test_what_was_typed_in_another_form_is_said_and_never_lost_without_a_word(
    paper: Path, capsys, kind: str
) -> None:
    """Each was deleted by `--none`, which ended with 0, and the paper then said that no AI tool was
    used (the review of #1317)."""
    block, words = TYPED[kind]
    before = _type(paper, block)
    said = told(paper, capsys)
    assert all(any(word in one for one in said["unread"]) for word in words), said["unread"]

    for given in (["--none"], DRAFTED, ["--none", "--agreed", said["fingerprint"]]):
        refused = _refused(paper, capsys, *given)
        assert all(word in refused for word in words) and "--replace" in refused
        assert (paper / "authors.yaml").read_text(encoding="utf-8") == before

    assert main(["review", str(paper), "--ai-use"]) == 0
    listed = capsys.readouterr().out
    assert all(word in listed for word in words), listed

    assert declare(paper, "--none", "--replace") == 0
    out = capsys.readouterr().out
    assert "Taken out" in out and all(word in out for word in words)
    assert told(paper, capsys)["unread"] == [] and held(paper)["uses"] == []


@pytest.mark.parametrize("kind", ["a sentence", "one use, with no `uses`", "a list",
                                  "`uses` with one use and no list",
                                  "a name and a day, and no `uses`", "a word"])  # fmt: skip
def test_what_is_no_declaration_is_neither_none_nor_a_declaration_of_none(
    paper: Path, capsys, kind: str
) -> None:
    _type(paper, TYPED[kind][0])
    said = told(paper, capsys)
    assert said["declaration"] is None and said["unread"]
    assert said["statement"]["text"] is None
    assert "not in the form of a declaration" in said["statement"]["why"]
    assert "declares nothing" not in said["statement"]["why"]
    assert main(["review", str(paper), "--ai-use"]) == 0
    listed = capsys.readouterr().out
    assert "no AI use" not in listed and "nobody named" not in listed


def test_a_use_left_out_beside_what_is_not_read_is_named_before_it_is_taken_out(
    paper: Path, capsys
) -> None:
    """Only the `version` was named, with the advice to add `--replace`, which then took DeepL out
    too (the second review of #1317)."""
    _type(paper, "ai_use:\n  declared_by: Ada Example\n  declared_on: 2026-11-20\n"
                 "  reviewed: true\n  uses:\n"
                 "    - {tool: ChatGPT, version: '5.1', purpose: editing, what: Polished}\n"
                 "    - {tool: DeepL, purpose: translation, what: A quotation}")  # fmt: skip
    given = ("--tool", "ChatGPT 5.1", "--purpose", "editing", "--what", "Polished")
    said = _refused(paper, capsys, *given)
    lost = ("version: 5.1, of ChatGPT", "ChatGPT, editing: Polished",
            "DeepL, translation: A quotation", "the authors reviewed")  # fmt: skip
    assert all(one in said for one in lost), said
    assert declare(paper, *given, "--replace") == 0
    out = capsys.readouterr().out
    assert all(one in out for one in lost), out


def test_a_use_that_does_not_say_all_is_named_by_what_it_says(paper: Path, capsys) -> None:
    _type(paper, "ai_use:\n  uses:\n    - {tool: ChatGPT}\n    - {purpose: editing, what: Cut.}")
    said = _refused(paper, capsys, "--none")
    assert "lost: ChatGPT; a use that names no tool, editing: Cut. Give every use" in said


def test_a_key_written_twice_is_refused_though_told_to_replace(paper: Path, capsys) -> None:
    """YAML keeps the second, so the first is a word of theirs that nothing here reads."""
    for block in ("ai_use: We used ChatGPT.\nai_use: We used DeepL.",
                  "ai_use:\n  uses:\n    - tool: ChatGPT\n      what: Cut\n      what: Edited"):
        path = paper / "authors.yaml"
        kept = path.read_text(encoding="utf-8")
        _type(paper, block)
        assert "written twice" in _refused(paper, capsys, "--none", "--replace")
        path.write_text(kept, encoding="utf-8")


@pytest.mark.parametrize("block", ["ai_use:", "ai_use: {}", "ai_use: []", "ai_use: ''"])
def test_a_key_with_nothing_under_it_holds_no_word_of_anybody_s(
    paper: Path, capsys, block: str
) -> None:
    _type(paper, block)
    said = told(paper, capsys)
    assert said["declaration"] is None and said["unread"] == []
    assert declare(paper, "--none") == 0


def test_a_declaration_read_whole_leaves_nothing_unread(paper: Path, capsys) -> None:
    assert told(paper, capsys)["unread"] == []
    assert declare(paper, *DRAFTED, "--reviewed") == 0
    assert told(paper, capsys)["unread"] == []


def test_the_fingerprint_stands_for_what_could_not_be_read_too(paper: Path, capsys) -> None:
    _type(paper, "ai_use: We used ChatGPT for editing.")
    shown = told(paper, capsys)["fingerprint"]
    path = paper / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("for editing", "for the Discussion"),
                    encoding="utf-8")  # fmt: skip
    assert told(paper, capsys)["fingerprint"] != shown
    assert "has changed" in _refused(paper, capsys, "--none", "--replace", "--agreed", shown)


def test_what_the_author_was_shown_has_to_stand_still(paper: Path, capsys) -> None:
    """A reading filed, or a use declared by a co-author, after the page was drawn: the author
    said that what they saw was the whole of it, and it no longer is."""
    shown = told(paper, capsys)["fingerprint"]
    read_by_a_model(paper)
    assert "changed" in _refused(paper, capsys, "--none", "--agreed", shown)
    shown = told(paper, capsys)["fingerprint"]
    assert declare(paper, "--none", "--agreed", shown) == 0
    assert "changed" in _refused(paper, capsys, *DRAFTED, "--replace", "--agreed", shown)
    assert told(paper, capsys)["fingerprint"] != shown


# -------------------------------------------------------- what the authors answer for


def test_the_sentence_of_responsibility_is_printed_only_where_it_was_said(paper: Path) -> None:
    assert declare(paper, *DRAFTED) == 0
    assert statement.REVIEWED not in statement.ai_use_statement(load_project(paper)[0]).sentences
    assert declare(paper, *DRAFTED, "--reviewed") == 0
    assert held(paper)["reviewed"] is True
    made = statement.ai_use_statement(load_project(paper)[0])
    assert made.sentences[-1] == statement.REVIEWED
    assert made.plain.index(statement.REVIEWED) < made.plain.index("manuscript-guard, version")


def test_with_no_tool_at_all_there_is_nothing_it_can_be_of(paper: Path) -> None:
    assert declare(paper, "--none", "--reviewed") == 0
    made = statement.ai_use_statement(load_project(paper)[0])
    assert made.sentences == (statement.NONE_USED,)
    read_by_a_model(paper)
    assert statement.ai_use_statement(load_project(paper)[0]).sentences[-1] == statement.REVIEWED


def test_it_is_not_dropped_without_a_word(paper: Path, capsys) -> None:
    assert declare(paper, *DRAFTED, "--reviewed") == 0
    assert "--reviewed" in _refused(paper, capsys, *DRAFTED)


# --------------------------------------------------------------------- the file is kept


HEAD = "schema: manuscript-guard/authors/1\n# The order is agreed.\naffiliations: []\nauthors: []\n"
BLOCK = {"declared_by": "Ada Example", "declared_on": "2026-12-28", "uses": [
    {"tool": "Claude Opus 5", "provider": "Anthropic", "purpose": "drafting",
     "what": "It's a draft: \"rewritten\" # by us"}]}  # fmt: skip
#: The block in every way a person or a library writes one, with what follows it.
WRITTEN = {
    "absent": "",
    "the template's example": AUTHORS[AUTHORS.index("# The AI use") :],
    "one key to a line": (
        "ai_use:\n  declared_by: Bo\n  declared_on: 2026-11-07\n  uses:\n    - tool: DeepL\n"
        "      purpose: translation\n      what: A quotation.\n"),
    "folded": (
        "ai_use:\n  declared_by: Bo\n  declared_on: 2026-11-07\n  uses:\n  - tool: DeepL\n"
        "    purpose: translation\n    what: >-\n      A quotation\n      # of ours.\n"),
    "between braces": "ai_use: {declared_by: Bo, declared_on: 2026-11-07, uses: []}\n",
    "empty": "ai_use:\n",
}  # fmt: skip


@pytest.mark.parametrize("end", ["\n", "\r\n"])
@pytest.mark.parametrize("after", ["", "\n# Asked on Monday.\nroles:\n  statistician: Bo\n"])
@pytest.mark.parametrize("written", WRITTEN)
def test_the_rest_of_the_file_is_kept_line_for_line(written: str, after: str, end: str) -> None:
    text = (HEAD + WRITTEN[written] + after).replace("\n", end)
    new = ai_use_declared.edited(text, BLOCK).text
    before = {**yaml.safe_load(text), "ai_use": None}
    after_it = {**yaml.safe_load(new), "ai_use": None}
    assert before == after_it
    assert ai_use_declared.block_of(new) == BLOCK
    kept = [one for one in (HEAD + after).replace("\n", end).split(end) if one]
    lines = new.split(end)
    assert [one for one in lines if one in kept] == kept
    assert "\r" not in new.replace("\r\n", "") and new.count("\n") == new.count(end)
    # Written again it is the same file: nothing piles up.
    assert ai_use_declared.edited(new, BLOCK).text == new


def test_a_comment_of_the_authors_in_the_block_is_kept_above_it_and_the_template_s_is_not() -> None:
    example = re.sub(r"(?m)^# ?", "", AUTHORS[AUTHORS.index("# ai_use:") :])
    text = HEAD + example.replace('tool: "" ', "tool: DeepL").replace(
        'what: ""', "what: A quotation.   # Bo has the letter")  # fmt: skip
    text = text.replace("  uses:\n", "  # asked on the phone\n  uses:\n")
    new = ai_use_declared.edited(text, BLOCK)
    assert new.moved == 2
    assert "# asked on the phone\n# Bo has the letter\nai_use:\n" in new.text
    assert "as the statement names it" not in new.text.split("ai_use:")[1]


def test_a_file_whose_lines_cannot_be_trusted_is_refused(paper: Path, capsys) -> None:
    path = paper / "authors.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("- id: uni", "- &one\n    id: uni", 1), encoding="utf-8")
    assert "anchor" in _refused(paper, capsys, "--none")


def test_a_file_that_ends_inside_a_text_of_several_lines_is_refused(paper: Path, capsys) -> None:
    """With no line end after its last line, a line added is one more end in that text."""
    path = paper / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "ethics:\n  statement: |\n    Approved.",
                    encoding="utf-8")  # fmt: skip
    assert "by hand" in _refused(paper, capsys, "--none")


def test_the_file_s_byte_order_mark_and_line_ends_are_kept(paper: Path) -> None:
    path = paper / "authors.yaml"
    windows = path.read_text(encoding="utf-8").replace("\n", "\r\n")
    path.write_bytes(("\ufeff" + windows).encode("utf-8"))
    assert declare(paper, "--none") == 0
    written = path.read_bytes().decode("utf-8")
    assert written.startswith("\ufeff" + windows) and written.count("\ufeff") == 1
    assert written.count("\n") == written.count("\r\n")


def test_the_listing_for_a_person_says_what_was_declared(paper: Path, capsys) -> None:
    assert declare(paper, *DRAFTED, "--reviewed") == 0
    capsys.readouterr()
    assert main(["review", str(paper), "--ai-use"]) == 0
    out = capsys.readouterr().out
    assert "declared (Ada Example" in out and "the authors reviewed what the tools produced" in out


def test_a_file_saved_while_the_command_runs_is_not_written_over(
    paper: Path, capsys, monkeypatch
) -> None:
    path = paper / "authors.yaml"
    real = ai_use_declared.edited

    def and_somebody_saves(text: str, block: dict) -> Any:
        path.write_text(text + "\n# Bo's line\n", encoding="utf-8")
        return real(text, block)

    monkeypatch.setattr(ai_use_declared, "edited", and_somebody_saves)
    assert declare(paper, "--none") == 2
    assert path.read_text(encoding="utf-8").endswith("# Bo's line\n")
    assert held(paper) is None


def test_the_same_said_again_on_the_day_writes_nothing(paper: Path, capsys) -> None:
    assert declare(paper, *DRAFTED) == 0
    path = paper / "authors.yaml"
    was = path.stat().st_mtime_ns
    capsys.readouterr()
    assert declare(paper, *DRAFTED) == 0
    assert "nothing written" in capsys.readouterr().out and path.stat().st_mtime_ns == was


def test_a_new_project_with_no_author_named_is_told_to_name_one(tmp_path: Path, capsys) -> None:
    assert main(["init", str(tmp_path / "new"), "--title", "A paper"]) == 0
    assert "not an author" in _refused(tmp_path / "new", capsys, "--none")
    assert told(tmp_path / "new", capsys)["authors"] == []
