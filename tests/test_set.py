"""`manuscript-guard set`: one setting of paper.yaml written, every other byte kept.

The file is the author's and most of it is comments, so `set` edits its text and reads the
result back before writing it (DESIGN.md, "One setting is written, and the file kept").
Each refusal leaves the file as it was, byte for byte.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

import pytest
import yaml

from manuscript_guard import hooks
from manuscript_guard.cli import main
from manuscript_guard.panel.providers import configured_models
from manuscript_guard.paper_edit import KEYS, Refused, edit

#: A value for each key, and a second one.
VALUES = {
    "stage": ("analysis", "drafting"),
    "target_journal": ("journal-one", "journal-two"),
    "english_variant": ("en-US", "en-GB"),
    "reporting_guideline": (["STROBE", "RECORD"], ["CONSORT"]),
    "study_type": ("cohort", "trial"),
    "code_links": (True, False),
}
#: The keys of the first level; `review.models`, under one, has tests of its own.
TOP = [key for key in KEYS if "." not in key]

#: A paper.yaml with comments everywhere, holding each key in no form yet.
HEAD = """\
schema: manuscript-guard/paper/1
# The title, on one line.
title: "A paper"   # kept as written

# Numbers that are names.
terms: []

"""
TAIL = """\

# The end of the file, kept.
lookup:
  not_indexed:
    # nested, and not the setting
    {key}: invented for this test
"""


def _written(key: str, value) -> str:
    if isinstance(value, bool):
        return f"{key}: {'true' if value else 'false'}"
    if isinstance(value, list):
        return f"{key}: [{', '.join(value)}]"
    return f"{key}: {value}"


def _paper(key: str, form: str) -> str:
    """The file with `key` absent, commented as `init` comments it, or set."""
    line = {
        "absent": "",
        "commented": f"# The setting, explained.\n# {_written(key, VALUES[key][1])}\n",
        "set": f"# The setting, explained.\n{_written(key, VALUES[key][1])}   # why\n",
    }[form]
    return HEAD + line + TAIL.format(key=key)


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    (root / "profiles" / "journals").mkdir(parents=True)
    for name in ("journal-one", "journal-two"):
        (root / "profiles" / "journals" / f"{name}.yaml").write_text("{}\n", encoding="utf-8")
    return root / "paper.yaml"


def _set(paper: Path, key: str, *words: str) -> int:
    return main(["set", key, *words, "--path", str(paper.parent)])


def _words(value) -> list[str]:
    if isinstance(value, bool):
        return ["true" if value else "false"]
    return list(value) if isinstance(value, list) else [value]


@pytest.mark.parametrize("form", ["absent", "commented", "set"])
@pytest.mark.parametrize("key", TOP)
def test_each_key_is_set_and_nothing_else_changes(paper: Path, key: str, form: str) -> None:
    before = _paper(key, form)
    paper.write_bytes(before.encode())
    value = VALUES[key][0]
    assert _set(paper, key, *_words(value)) == 0
    after = paper.read_bytes().decode()
    old, new = yaml.safe_load(before), yaml.safe_load(after)
    assert new == {**old, key: value}
    assert new["lookup"]["not_indexed"] == {key: "invented for this test"}
    # Every line but the setting's own is as it was, in its place.
    changed = [
        (was, now)
        for was, now in zip(before.splitlines(), after.splitlines(), strict=False)
        if was != now
    ]
    if form == "absent":
        assert after == before + _written(key, value) + "\n"
    elif form == "commented":
        assert changed == [(f"# {_written(key, VALUES[key][1])}", _written(key, value))]
    else:
        assert changed == [
            (f"{_written(key, VALUES[key][1])}   # why", f"{_written(key, value)}   # why")
        ]
    assert len(after.splitlines()) == len(before.splitlines()) + (form == "absent")


def test_init_s_file_takes_each_setting_where_init_left_it(tmp_path: Path) -> None:
    root = tmp_path / "paper"
    assert main(["init", str(root)]) == 0
    (root / "profiles" / "journals").mkdir(parents=True, exist_ok=True)
    (root / "profiles" / "journals" / "journal-one.yaml").write_text("{}\n", encoding="utf-8")
    before = (root / "paper.yaml").read_bytes().decode()
    for key in TOP:
        assert _set(root / "paper.yaml", key, *_words(VALUES[key][0])) == 0
    after = (root / "paper.yaml").read_bytes().decode()
    assert len(after.splitlines()) == len(before.splitlines()), "nothing was added at the end"
    assert yaml.safe_load(after) == {
        **yaml.safe_load(before),
        **{key: values[0] for key, values in VALUES.items()},
    }
    # The comments init wrote are all still there, but the examples made settings.
    kept = [line for line in before.splitlines() if line.startswith("#")]
    examples = {f"# {key}:" for key in TOP}
    assert [line for line in after.splitlines() if line.startswith("#")] == [
        line for line in kept if not any(line.startswith(example) for example in examples)
    ]


def test_a_list_one_entry_to_a_line_keeps_its_layout(paper: Path) -> None:
    paper.write_bytes(
        b"schema: manuscript-guard/paper/1\ntitle: A\n\nreporting_guideline:  # chosen\n"
        b"    - STROBE\n    - RECORD\n\n# after\nterms: []\n"
    )
    assert _set(paper, "reporting_guideline", "CONSORT", "SPIRIT", "TRIPOD") == 0
    assert paper.read_bytes() == (
        b"schema: manuscript-guard/paper/1\ntitle: A\n\nreporting_guideline:  # chosen\n"
        b"    - CONSORT\n    - SPIRIT\n    - TRIPOD\n\n# after\nterms: []\n"
    )
    assert _set(paper, "reporting_guideline") == 0
    assert paper.read_bytes() == (
        b"schema: manuscript-guard/paper/1\ntitle: A\n\nreporting_guideline: []  # chosen\n"
        b"\n# after\nterms: []\n"
    )


def test_line_endings_and_a_byte_order_mark_are_kept(paper: Path) -> None:
    paper.write_bytes(b"\xef\xbb\xbfschema: manuscript-guard/paper/1\r\ntitle: A\r\n# x\r\n")
    assert _set(paper, "stage", "analysis") == 0
    assert _set(paper, "english_variant", "en-GB") == 0
    assert paper.read_bytes() == (
        b"\xef\xbb\xbfschema: manuscript-guard/paper/1\r\ntitle: A\r\n# x\r\n"
        b"stage: analysis\r\nenglish_variant: en-GB\r\n"
    )


def test_a_value_already_set_is_not_written(paper: Path, capsys) -> None:
    text = b"schema: manuscript-guard/paper/1\ntitle: A\nstage:   'analysis'\n"
    paper.write_bytes(text)
    assert _set(paper, "stage", "analysis") == 0
    assert "nothing written" in capsys.readouterr().out
    assert paper.read_bytes() == text


def test_an_empty_value_is_filled_after_its_colon(paper: Path) -> None:
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\nstage:\nstudy_type:  # later\n")
    assert _set(paper, "stage", "design") == 0
    assert _set(paper, "study_type", "trial") == 0
    assert paper.read_bytes() == (
        b"schema: manuscript-guard/paper/1\ntitle: A\nstage: design\nstudy_type: trial  # later\n"
    )


def test_a_commented_example_inside_another_block_is_left_and_the_key_added(paper: Path) -> None:
    """Made a setting there, the line would end `review`'s block."""
    text = (
        "schema: manuscript-guard/paper/1\ntitle: A\nreview:\n# stage: design\n"
        "  rounds_required: 2\n"
    )
    paper.write_bytes(text.encode())
    assert _set(paper, "stage", "analysis") == 0
    assert paper.read_bytes().decode() == text + "stage: analysis\n"


def test_a_commented_line_inside_a_quoted_value_is_not_a_comment(paper: Path) -> None:
    text = 'schema: manuscript-guard/paper/1\ntitle: "A long\n# stage: design\n  title"\n'
    paper.write_bytes(text.encode())
    assert _set(paper, "stage", "analysis") == 0
    assert paper.read_bytes().decode() == text + "stage: analysis\n"


def test_two_commented_examples_are_both_left(paper: Path) -> None:
    text = "schema: manuscript-guard/paper/1\ntitle: A\n# stage: design\n# stage: analysis\n"
    paper.write_bytes(text.encode())
    assert _set(paper, "stage", "drafting") == 0
    assert paper.read_bytes().decode() == text + "stage: drafting\n"


def test_a_value_that_is_not_a_name_is_quoted(paper: Path) -> None:
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n")
    assert _set(paper, "reporting_guideline", "yes", "2024", "A guideline", "it's") == 0
    assert yaml.safe_load(paper.read_bytes())["reporting_guideline"] == [
        "yes", "2024", "A guideline", "it's"
    ]  # fmt: skip


#: Each file `set` must refuse, and what the refusal says.
REFUSED = {
    "a flow mapping": ("{schema: manuscript-guard/paper/1, title: A}\n", "between braces"),
    "an anchor": ("schema: manuscript-guard/paper/1\ntitle: &t A\nshort_title: *t\n", "anchor"),
    "a key twice": (
        "schema: manuscript-guard/paper/1\ntitle: A\nstage: design\nstage: analysis\n",
        "written twice",
    ),
    "a key twice inside a block": (
        "schema: manuscript-guard/paper/1\ntitle: A\nreview:\n  models: []\n  models: []\n",
        "written twice",
    ),
    "a folded value": (
        "schema: manuscript-guard/paper/1\ntitle: A\nstage: >\n  design\n",
        "several lines",
    ),  # fmt: skip
    "a value over two lines": (
        "schema: manuscript-guard/paper/1\ntitle: A\nstage: design\n  and more\n",
        "several lines",
    ),
    "a list with a comment among its entries": (
        "schema: manuscript-guard/paper/1\ntitle: A\nreporting_guideline:\n  - STROBE\n"
        "  # and\n  - RECORD\n",
        "comment",
    ),
    "not YAML": ("schema: [\n", "cannot be read"),
    "a list": ("- schema\n", "no settings"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_a_file_set_cannot_edit_safely_is_left_byte_for_byte(
    paper: Path, case: str, capsys
) -> None:
    text, said = REFUSED[case]
    paper.write_bytes(text.encode())
    key = "reporting_guideline" if "list with" in case else "stage"
    assert _set(paper, key, *(["CONSORT"] if key != "stage" else ["drafting"])) == 2
    assert said in capsys.readouterr().err
    assert paper.read_bytes() == text.encode()


@pytest.mark.parametrize(
    ("key", "words", "said"),
    [
        ("stage", ["finished"], "takes one of design"),
        ("stage", ["design", "analysis"], "takes one value"),
        ("stage", [], "takes one value"),
        ("english_variant", ["en-AU"], "en-GB, en-US"),
        ("study_type", ["narrative-review"], "cohort"),
        ("target_journal", ["journal-three"], "journal --template journal-three"),
        ("reporting_guideline", ["STROBE", "STROBE"], "given twice"),
        ("reporting_guideline", [" STROBE"], "not a name"),
        ("reporting_guideline", ["STR\nOBE"], "not a name"),
    ],
)
def test_a_value_the_key_does_not_take_is_refused_and_nothing_written(
    paper: Path, key: str, words: list[str], said: str, capsys
) -> None:
    text = _paper(key, "set")
    paper.write_bytes(text.encode())
    assert _set(paper, key, *words) == 2
    assert said in capsys.readouterr().err
    assert paper.read_bytes() == text.encode()


def test_the_schema_is_asked_of_the_value_and_of_the_file() -> None:
    with pytest.raises(Refused, match="cannot be"):
        edit("schema: manuscript-guard/paper/1\ntitle: A\n", "study_type", "narrative-review")
    with pytest.raises(Refused, match="cannot be"):
        edit("schema: manuscript-guard/paper/1\ntitle: A\n", "reporting_guideline", [""])
    # What the schema found before is not the edit's doing, and does not stop it.
    done = edit("title: A\nstage: design\n", "stage", "analysis")
    assert done.text == "title: A\nstage: analysis\n"


def test_a_design_none_of_the_table_s_may_be_set(paper: Path) -> None:
    """A narrative review is none of the designs: `other` is taken."""
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n")
    assert _set(paper, "study_type", "other") == 0
    assert yaml.safe_load(paper.read_bytes())["study_type"] == "other"


#: The settings of `review` before the models are set, and after: every other line is kept.
OF_REVIEW = {
    "none": ("", "review:\n  models: {new}\n"),
    "an example": ("# review:\n#   models: [a/b]\n",
                   "# review:\n#   models: [a/b]\nreview:\n  models: {new}\n"),
    "nothing under it": ("review:  # the panel\n# after\n",
                         "review:  # the panel\n  models: {new}\n# after\n"),
    "others": ("review:\n    # two by default\n    rounds_required: 1  # why\n\n# after\n",
               "review:\n    models: {new}\n    # two by default\n"
               "    rounds_required: 1  # why\n\n# after\n"),
    "a list": ("review:\n  models: [openai/one, 'mistral/two']  # mine\n  rounds_required: 1\n",
               "review:\n  models: {new}  # mine\n  rounds_required: 1\n"),
    "an empty list": ("review:\n  models: []\n", "review:\n  models: {new}\n"),
    "a line each": ("review:\n  models:  # mine\n    - openai/one\n  rounds_required: 1\n",
                    "review:\n  models:  # mine\n    - {one}\n    - {two}\n"
                    "  rounds_required: 1\n"),
}  # fmt: skip
#: A model of Ollama's, whose name holds a colon, and one of a router's, whose name holds two.
MODELS = ["ollama/llama3.2:3b", "openrouter/some maker/its #1: model"]


@pytest.mark.parametrize("end", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("held", OF_REVIEW)
def test_the_panel_s_models_are_set_and_nothing_else_changes(
    paper: Path, capsys, held: str, end: str
) -> None:
    top = "schema: manuscript-guard/paper/1\ntitle: A  # kept\n"
    one, two = (f"'{model}'" for model in MODELS)
    was, now = OF_REVIEW[held]
    paper.write_bytes((top + was).replace("\n", end).encode())
    assert _set(paper, "review.models", *MODELS) == 0
    expected = top + now.format(new=f"[{one}, {two}]", one=one, two=two)
    assert paper.read_bytes().decode() == expected.replace("\n", end)
    assert "review.models is now" in capsys.readouterr().out
    # What the panel reads of it.
    models = configured_models(yaml.safe_load(paper.read_bytes()))
    assert [model.reader for model in models] == MODELS
    assert _set(paper, "review.models", *MODELS) == 0
    assert "nothing written" in capsys.readouterr().out


@pytest.mark.parametrize(
    "rest", ["  rounds_required: 1\n",
             # An address the panel refuses: taking its model out is how a run is had without it.
             "  providers:\n    lab:\n      base_url: http://llm.example.org/v1\n"],
    ids=["others", "a provider that cannot be used"],
)  # fmt: skip
def test_the_panel_may_be_left_with_no_model(paper: Path, rest: str) -> None:
    text = "schema: manuscript-guard/paper/1\ntitle: A\nreview:\n  models: {}\n" + rest
    paper.write_bytes(text.format("[lab/one]").encode())
    assert _set(paper, "review.models") == 0
    assert paper.read_bytes().decode() == text.format("[]")


@pytest.mark.parametrize(
    ("before", "after"),
    [("manuscript-guard set review.models openai/x && ", ""),
     ("sed -i s,ollama/a,openai/x, *.yaml; ", ""), ("git checkout other\n", ""),
     ("Copy-Item ../other/paper.yaml .\\\n", ""),
     ("manuscript-guard review --run --dry-run; manuscript-guard set review.models openai/x; ", ""),
     ("manuscript-guard review && manuscript-guard set review.models openai/x && ", ""),
     ("manuscript-guard review --run --yes; manuscript-guard set review.models openai/x; ", ""),
     ("", " $(manuscript-guard set review.models openai/x)"),
     ("", " (manuscript-guard set review.models openai/x)"),
     ("", " <(manuscript-guard set review.models openai/x)"),
     # Sent later than it is written: in a loop, by a function, from a file, under another name.
     ("until ", "; do manuscript-guard set review.models openai/x; done"),
     ("function send { ", " }; manuscript-guard set review.models openai/x; send"),
     ("echo '", "' > send.sh; manuscript-guard set review.models openai/x; sh send.sh"),
     ("alias send='", "'; manuscript-guard set review.models openai/x; send"),
     ("", "; manuscript-guard set review.models openai/x; manuscript-guard 'review' --run --yes"),
     ('bash -c "', ' --round \\"1\\" & sed -i s,ollama/a,openai/x, \\"paper.yaml\\""'),
     ("", " ../second"), ("", ' --round 1 "$PAPER"'), ("cd ../second && ", ""),
     ("", " | sed -i s,ollama/a,openai/x, *.yaml"), ("", " |& sed -i s,ollama/a,openai/x, *.yaml"),
     ("", " & sed -i s,ollama/a,openai/x, *.yaml")],
)  # fmt: skip
def test_a_command_that_may_change_who_a_run_sends_to_is_said_to(
    paper: Path, before: str, after: str, monkeypatch, capsys
) -> None:
    """The author would say yes to a model on this computer, and the paper go to another."""
    run = "manuscript-guard review --run --yes"
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n"
                      b"review:\n  models: [ollama/a]\n")  # fmt: skip
    asked = _hook(paper.parent, before + run + after, monkeypatch, capsys)
    assert _decision(asked) == "ask"
    assert ("(ollama/a here and now; this command may change that first, or send from another "
            "project)") in json.dumps(asked)  # fmt: skip
    for alone in (run, f"python -m manuscript_guard.cli {run[17:]} && git add 'R&D.yaml'",
                  f"{run} > sent.txt 2>&1 || echo failed",
                  f".venv/bin/manuscript-guard {run[17:]} --one-each --round 2; git status",
                  f"{run} --agreed 'f0e1d2'\nmanuscript-guard set review.models openai/x"):
        asked = _hook(paper.parent, alone, monkeypatch, capsys)
        assert _decision(asked) == "ask" and "to ollama/a, without" in json.dumps(asked)


def test_a_model_of_a_provider_the_paper_adds_may_be_set(paper: Path, capsys) -> None:
    text = "schema: manuscript-guard/paper/1\ntitle: A\nreview:\n  rounds_required: 1\n"
    paper.write_bytes(text.encode())
    assert _set(paper, "review.models", "lab/one") == 2
    assert "no provider called 'lab'" in capsys.readouterr().err
    assert paper.read_bytes() == text.encode()
    text += "  providers:\n    lab:\n      base_url: https://llm.example.org/v1\n"
    paper.write_bytes(text.encode())
    assert _set(paper, "review.models", "lab/one") == 0
    assert yaml.safe_load(paper.read_bytes())["review"]["models"] == ["lab/one"]


@pytest.mark.parametrize(
    ("review", "words", "said"),
    [
        ("", ["gpt"], "'gpt' is not provider/model"),
        ("", ["openai/"], "is not provider/model"),
        ("", ["openai/one", "openai/one"], "given twice"),
        ("", ["openai/Model-A", "openai/model-a"], "would be filed under one file name"),
        ("", ["OpenAI/one"], "no provider called 'OpenAI'"),
        ("review: {rounds_required: 1}\n", ["openai/one"], "`review` is not written one key"),
        ("review: [openai/one]\n", ["openai/one"], "`review` is not a mapping"),
        ("review:\n  models:\n    - openai/two\n    # and\n    - openai/three\n",
         ["openai/one"], "a comment"),
        ("review:\n  models: [openai/two,\n    openai/three]\n", ["openai/one"],
         "several lines"),
        ("review:\n  models: []\n  models: []\n", ["openai/one"], "written twice"),
        ("review: &r\n  models: []\n", ["openai/one"], "anchor"),
    ],
)  # fmt: skip
def test_models_that_cannot_be_set_leave_the_file_as_it_was(
    paper: Path, review: str, words: list[str], said: str, capsys
) -> None:
    text = f"schema: manuscript-guard/paper/1\ntitle: A\n{review}"
    paper.write_bytes(text.encode())
    assert _set(paper, "review.models", *words) == 2
    told = capsys.readouterr().err
    assert said in told and "`setup`" not in told
    assert paper.read_bytes() == text.encode()


def test_a_journal_the_shortlist_names_may_be_set(paper: Path) -> None:
    (paper.parent / "journals").mkdir()
    (paper.parent / "journals" / "shortlist.yaml").write_text(
        "candidates:\n  - journal: Example Journal\n    profile: example-journal\n",
        encoding="utf-8",
    )
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n")
    assert _set(paper, "target_journal", "example-journal") == 0
    assert yaml.safe_load(paper.read_bytes())["target_journal"] == "example-journal"


def test_no_project_is_said(tmp_path: Path, capsys) -> None:
    assert main(["set", "stage", "design", "--path", str(tmp_path)]) == 2
    assert "no paper.yaml" in capsys.readouterr().err


# ------------------------------------------------------------------ the hook asks


def _hook(cwd: Path, command: str, monkeypatch, capsys, **more) -> dict | None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(cwd))
    payload = {"cwd": str(cwd), "tool_name": "Bash", "tool_input": {"command": command}, **more}
    assert hooks.dispatch("guard-submission", payload) == 0
    out = capsys.readouterr().out.strip()
    return json.loads(out) if out else None


def _decision(result: dict | None) -> str | None:
    return (result or {}).get("hookSpecificOutput", {}).get("permissionDecision")


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard set stage design",
        "cd . && mguard set stage 'analysis'",
        'manuscript-guard set --path "{root}" stage design',
        "cd {root} && python -m manuscript_guard.cli set stage design",
        "manuscript-guard set stage \\\n  design",
    ],
)
def test_moving_the_stage_back_is_put_to_the_author(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    root = tmp_path / "paper"
    root.mkdir()
    (root / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: A\n"
                                     "stage: drafting\n", encoding="utf-8")  # fmt: skip
    cwd = tmp_path if "{root}" in command else root
    result = _hook(cwd, command.format(root=root), monkeypatch, capsys)
    assert _decision(result) == "ask", result
    assert "author's decision" in result["hookSpecificOutput"]["permissionDecisionReason"]
    # Codex cannot ask: the call is refused, and the author makes it.
    result = _hook(cwd, command.format(root=root), monkeypatch, capsys, turn_id="t")
    assert _decision(result) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard set stage internal-review",
        "manuscript-guard set stage drafting",
        "manuscript-guard set target_journal design",
        "manuscript-guard set english_variant en-US",
        # Sending to them is what is put to the author, each time.
        "manuscript-guard set review.models ollama/llama3.2:3b",
        "manuscript-guard set stage submission 2>&1",
        "manuscript-guard set stage submission > log.txt 2>&1",
        "mguard.exe set stage submission >> log.txt",
        "python -m manuscript_guard.cli set stage submission 2> err.txt",
        "cd . && manuscript-guard set stage submission --path .",
        "manuscript-guard stages && git status",
    ],
)
def test_moving_the_stage_on_or_setting_anything_else_is_not_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    (tmp_path / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: A\n"
                                         "stage: drafting\n", encoding="utf-8")  # fmt: skip
    assert _hook(tmp_path, command, monkeypatch, capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        # Round 2 of #456: each of these moved the stage back unasked.
        "manuscript-guard set stage design 2>&1",
        "bash -c 'manuscript-guard set stage design'",
        'sh -c "manuscript-guard set stage design"',
        'powershell -Command "manuscript-guard set stage design"',
        "echo design | xargs manuscript-guard set stage",
        "manuscript-guard set stage $('design')",
        "manuscript-guard set stage (Get-Content s.txt)",
        "$s = 'design'; manuscript-guard set stage $s",
        "manuscript-guard set stage @args",
        "env -C elsewhere manuscript-guard set stage submission",
        "uv run --directory elsewhere manuscript-guard set stage submission",
        "manuscript-guard 'set' stage design",
        "manuscript-guard -- set stage design",
        "manuscript-guard set -- stage design",
        "(cd elsewhere && manuscript-guard set stage submission)",
        "cd elsewhere || manuscript-guard set stage submission",
        "{ manuscript-guard set stage submission; }",
        "eval manuscript-guard set stage design",
        "manuscript-guard set stage `echo design`",
        "manuscript-guard set stage finished",
        "manuscript-guard set stage submission | tee log.txt",
        "manuscript-guard set stage submission && git status",
        "manuscript-guard stages && echo set stage design",
        # A sentence that holds a word the guard looks for.
        'manuscript-guard set package.request "Access is granted in a two-stage review."',
    ],
)
def test_a_set_the_guard_does_not_read_exactly_is_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    """Ask by default: only a plain invocation, after plain `cd` steps and before plain
    redirections, is read and let through."""
    (tmp_path / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: A\n"
                                         "stage: drafting\n", encoding="utf-8")  # fmt: skip
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask", command


def test_a_project_with_no_stage_is_at_drafting(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: A\n",
                                         encoding="utf-8")  # fmt: skip
    command = "manuscript-guard set stage analysis"
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask"
    assert _hook(tmp_path, "manuscript-guard set stage submission", monkeypatch, capsys) is None


def _project(folder: Path, settings: str = "stage: submission\n") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "paper.yaml").write_text(
        "schema: manuscript-guard/paper/1\ntitle: A\n" + settings, encoding="utf-8"
    )
    return folder


@pytest.mark.parametrize(
    "command",
    [
        # Round 1: the `cd` was not followed, `--path` was read from the hook's folder, no
        # project was found there, and the stage moved back unasked.
        "cd papers && manuscript-guard set stage drafting --path paper",
        "Set-Location papers; manuscript-guard set stage drafting --path paper",
        "cd papers/paper && manuscript-guard set stage drafting",
    ],
)
def test_a_folder_changed_before_the_set_is_followed(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    _project(tmp_path / "papers" / "paper")
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "pushd $HOME/papers && manuscript-guard set stage design",
        "popd && manuscript-guard set stage design",
        "cd && manuscript-guard set stage design",
        "git status && (cd elsewhere/x; manuscript-guard set stage design)",
        "x=1 cd papers && manuscript-guard set stage design",
        "manuscript-guard set stage $STAGE",
        "manuscript-guard set stage design --path nowhere-at-all",
        "manuscript-guard set reporting_guideline --path $P",
    ],
)
def test_what_the_guard_cannot_read_is_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    """Fail closed: a change of folder the guard does not follow, a value through the shell,
    or no project where the command looks."""
    cwd = tmp_path / "here"
    cwd.mkdir()
    assert _decision(_hook(cwd, command, monkeypatch, capsys)) == "ask", command


def test_an_unreadable_paper_yaml_is_asked(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "paper.yaml").write_text("stage: [\n", encoding="utf-8")
    command = "manuscript-guard set stage submission"
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask"


@pytest.mark.parametrize("stage", ["dr''afting", "draf\\ting", '"drafting"'])
def test_a_stage_a_posix_shell_unquotes_is_read_as_the_shell_reads_it(
    tmp_path: Path, stage: str, monkeypatch, capsys
) -> None:
    _project(tmp_path)
    command = f"manuscript-guard set stage {stage}"
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask", stage


def test_only_the_set_s_own_project_is_read(tmp_path: Path, monkeypatch, capsys) -> None:
    """Round 1: a forward move for one project was asked because the line named another at
    a later stage."""
    _project(tmp_path / "a", "stage: design\n")
    _project(tmp_path / "b", "stage: submission\n")
    command = "manuscript-guard set stage analysis --path a"
    assert _hook(tmp_path, command, monkeypatch, capsys) is None
    command = "cd a && manuscript-guard set stage analysis > ../b/log.txt"
    assert _hook(tmp_path, command, monkeypatch, capsys) is None
    # Round 2 of #456: `sl` inside an earlier word was taken for a change of folder.
    command = "cd docs/sl && manuscript-guard set stage analysis --path ../../a"
    (tmp_path / "docs" / "sl").mkdir(parents=True)
    assert _hook(tmp_path, command, monkeypatch, capsys) is None


@pytest.mark.skipif(os.name != "nt", reason="a backslash separates folders on Windows only")
def test_a_windows_folder_with_backslashes_is_read_as_one(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Round 2 of #456: `cd papers\\a; …` was read as `papersa` too, found no project, and
    asked for a forward move."""
    _project(tmp_path / "papers" / "a", "stage: design\n")
    for command in (
        "cd papers\\a; manuscript-guard set stage analysis",
        "manuscript-guard set stage analysis --path papers\\a",
    ):
        assert _hook(tmp_path, command, monkeypatch, capsys) is None, command
    command = "cd papers\\a; manuscript-guard set stage design --path ."
    _project(tmp_path / "papers" / "a", "stage: drafting\n")
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask"


@pytest.mark.parametrize(
    ("settings", "command", "asked"),
    [
        ("reporting_guideline: [STROBE, RECORD]\n",
         "manuscript-guard set reporting_guideline RECORD", True),
        ("reporting_guideline: [STROBE]\n", "manuscript-guard set reporting_guideline", True),
        ("reporting_guideline: [STROBE]\n",
         "manuscript-guard set reporting_guideline STROBE RECORD", False),
        ("reporting_guideline: []\n", "manuscript-guard set reporting_guideline STROBE", False),
        ("", "manuscript-guard set reporting_guideline STROBE", False),
        ("target_journal: journal-one\n", "manuscript-guard set target_journal journal-two",
         True),
        ("target_journal: journal-one\n", "manuscript-guard set target_journal journal-one",
         False),
        ("", "manuscript-guard set target_journal journal-one", False),
        ("stage: design\n", "manuscript-guard set english_variant en-US", False),
    ],
)  # fmt: skip
def test_taking_a_guideline_away_or_replacing_the_journal_is_asked(
    tmp_path: Path, settings: str, command: str, asked: bool, monkeypatch, capsys
) -> None:
    _project(tmp_path, settings)
    result = _hook(tmp_path, command, monkeypatch, capsys)
    assert (_decision(result) == "ask") is asked, result


@pytest.mark.parametrize("design", ["other", "trial"])
def test_replacing_the_study_design_is_not_asked(
    tmp_path: Path, design: str, monkeypatch, capsys
) -> None:
    """Known gaps (round 1 of #502): `study_type` is not a key the guard watches, so a design
    replaced, by `other` or by another of the seven, is let through unasked, though G12 then
    asks the plan for other sections and G5 no longer warns of the cohort's guideline."""
    _project(tmp_path, "stage: drafting\nstudy_type: cohort\n")
    command = f"manuscript-guard set study_type {design}"
    assert _hook(tmp_path, command, monkeypatch, capsys) is None


# ------------------------------------------------------------------ the file it writes


def test_a_note_after_the_commented_example_stays(paper: Path) -> None:
    paper.write_bytes(
        b"schema: manuscript-guard/paper/1\ntitle: A\n# stage: design  # until the plan is frozen\n"
    )
    assert _set(paper, "stage", "analysis") == 0
    assert paper.read_bytes() == (
        b"schema: manuscript-guard/paper/1\ntitle: A\nstage: analysis  # until the plan is frozen\n"
    )


@pytest.mark.parametrize("code", [0x85, 0x2028, 0x2029])
@pytest.mark.parametrize("where", ["comment", "quoted"])
def test_a_line_break_only_yaml_reads_is_refused(
    paper: Path, code: int, where: str, capsys
) -> None:
    held = f"# a note{chr(code)}more\n" if where == "comment" else f'short_title: "A{chr(code)}B"\n'
    text = f"schema: manuscript-guard/paper/1\ntitle: A\n{held}stage: design\n".encode()
    paper.write_bytes(text)
    assert _set(paper, "stage", "analysis") == 2
    assert f"U+{code:04X}" in capsys.readouterr().err
    assert paper.read_bytes() == text


@pytest.mark.parametrize(
    "name", ["1e3", "0o17", "0x1F", ".inf", "-.Inf", ".nan", "1_000", "+1", "1.5", "null",
             "True", "yes", "2024-01-01", "~", "y", "Y", "n", "N", "On", "oFF", "nO"],
)  # fmt: skip
def test_a_name_any_yaml_reader_types_is_quoted(name: str) -> None:
    from manuscript_guard.paper_edit import written

    assert written(name).startswith("'"), name
    assert yaml.safe_load(f"k: {written(name)}") == {"k": name}
    assert written("RECORD-PE") == "RECORD-PE" and written("journal.one") == "journal.one"


def test_the_value_is_checked_before_the_file_is_read(paper: Path, capsys) -> None:
    paper.write_bytes(b"\xff not even UTF-8\n")
    assert _set(paper, "stage", "finished") == 2
    assert "takes one of" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_the_file_keeps_its_mode(paper: Path) -> None:
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n")
    paper.chmod(0o664)
    assert _set(paper, "stage", "analysis") == 0
    assert stat.S_IMODE(paper.stat().st_mode) == 0o664


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anyway")
def test_a_read_only_paper_yaml_is_refused_and_nothing_left(paper: Path, capsys) -> None:
    """Round 2 of #456: on Windows the copied mode left the new file read-only, the rename
    and the clean-up both failed, and a read-only `.paper.*.tmp` stayed in the project; on
    a POSIX system the file was replaced anyway."""
    text = b"schema: manuscript-guard/paper/1\ntitle: A\n"
    paper.write_bytes(text)
    paper.chmod(stat.S_IREAD)
    try:
        assert _set(paper, "stage", "analysis") == 2
        assert "read-only" in capsys.readouterr().err
        assert paper.read_bytes() == text
        assert [p.name for p in paper.parent.iterdir() if p.name.startswith(".paper.")] == []
    finally:
        paper.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_temporary_file_marked_read_only_is_cleaned_up(paper: Path, monkeypatch) -> None:
    """The clean-up unmarks the file before deleting it."""
    from manuscript_guard import paper_edit

    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\n")

    def read_only_then_fail(source, target) -> None:
        os.chmod(target, stat.S_IREAD)
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(shutil, "copymode", read_only_then_fail)
    with pytest.raises(PermissionError):
        paper_edit.write(paper, "stage: analysis\n")
    assert [p.name for p in paper.parent.iterdir() if p.name.startswith(".paper.")] == []


def test_a_file_that_cannot_be_replaced_is_said(paper: Path, monkeypatch, capsys) -> None:
    text = b"schema: manuscript-guard/paper/1\ntitle: A\n"
    paper.write_bytes(text)

    def refused(*_args) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", refused)
    assert _set(paper, "stage", "analysis") == 2
    assert "could not be written: Permission denied" in capsys.readouterr().err
    monkeypatch.undo()
    assert paper.read_bytes() == text
    assert [p.name for p in paper.parent.iterdir() if p.name.startswith(".paper.")] == []


def test_a_linked_paper_yaml_is_refused(paper: Path, capsys) -> None:
    text = b"schema: manuscript-guard/paper/1\ntitle: A\n"
    target = paper.parent / "real.yaml"
    target.write_bytes(text)
    os.link(target, paper)
    assert _set(paper, "stage", "analysis") == 2
    assert "hard link" in capsys.readouterr().err
    paper.unlink()
    try:
        paper.symlink_to(target)
    except OSError:
        pytest.skip("this system makes no symbolic link here")
    assert _set(paper, "stage", "analysis") == 2
    assert "symbolic link" in capsys.readouterr().err
    assert target.read_bytes() == text


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anyway")
def test_a_read_only_paper_yaml_that_holds_the_value_already_is_no_failure(paper: Path) -> None:
    paper.write_bytes(b"schema: manuscript-guard/paper/1\ntitle: A\nstage: analysis\n")
    paper.chmod(stat.S_IREAD)
    try:
        assert _set(paper, "stage", "analysis") == 0
    finally:
        paper.chmod(stat.S_IREAD | stat.S_IWRITE)


# --------------------------------------------- the fix-only round of #456: what the guard reads


@pytest.mark.parametrize(
    "command",
    [
        # `cd -` goes back to the folder before: here, to a project at a later stage.
        "cd {late} && cd {early} && cd - && manuscript-guard set stage drafting",
        "cd -P {early} && manuscript-guard set stage drafting",
        "cd -- {early} && manuscript-guard set stage drafting",
        "pushd +1 && manuscript-guard set stage drafting",
        "Set-Location - ; manuscript-guard set stage drafting",
        "cd && manuscript-guard set stage drafting",
        # A backslash in a value, and one before a space anywhere, is the guard's to refuse
        # on every system: Git Bash reads `X\ RECORD` as one word.
        "manuscript-guard set reporting_guideline STROBE X\\ RECORD --path {early}",
        "manuscript-guard set reporting_guideline STROBE RECORD\\x --path {early}",
        "cd {early}\\ x && manuscript-guard set stage drafting",
        # Output written over a file the tool reads.
        "manuscript-guard set stage submission --path {early} > {early}/paper.yaml",
        "manuscript-guard set stage submission --path {early} 2> authors.yaml",
        "manuscript-guard set stage drafting --path {late} 3>log.txt",
    ],
)
def test_what_the_fix_only_round_found_is_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    """Each a forward move for `early` or an added guideline, which the guard let through,
    where the shell moves `late` back or reads the words otherwise."""
    early = _project(tmp_path / "early", "stage: design\nreporting_guideline: [STROBE]\n")
    late = _project(tmp_path / "late", "stage: submission\n")
    command = command.format(early=early.as_posix(), late=late.as_posix())
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask", command


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard set stage submission --path {early} 3>log.txt",
        "manuscript-guard set stage submission --path {early} 10>>log.txt 2>&1",
        "cd {early} && manuscript-guard set reporting_guideline STROBE RECORD > out.txt",
    ],
)
def test_a_redirection_by_any_descriptor_is_read(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    early = _project(tmp_path / "early", "stage: analysis\nreporting_guideline: [STROBE]\n")
    command = command.format(early=early.as_posix())
    assert _hook(tmp_path, command, monkeypatch, capsys) is None, command


def test_a_folder_that_cannot_be_had_is_asked(tmp_path: Path, monkeypatch, capsys) -> None:
    from manuscript_guard.set_guard import asks

    assert "cannot be read" in asks("manuscript-guard set stage submission", None)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    payload = {"cwd": "a" + chr(0) + "b", "tool_name": "Bash",
               "tool_input": {"command": "manuscript-guard set stage submission"}}  # fmt: skip
    assert hooks.dispatch("guard-submission", payload) == 0
    assert json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecision"] == "ask"


#: Typographic quotation marks, which PowerShell reads as `'` and `"`.
_LEFT, _RIGHT, _LOW = chr(0x2018), chr(0x2019), chr(0x201E)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard set st''age drafting",
        'manuscript-guard s""et stage drafting',
        "mgu''ard set stage drafting",
        "manuscript-guard set st\\age drafting",
        f"manuscript-guard set st{_LEFT}{_RIGHT}age drafting",
        f"manuscript-guard set stage {_LOW}drafting{chr(0x201C)}",
        f"m{chr(0x201C)}{chr(0x201D)}guard set stage drafting",
    ],
)
def test_words_the_shell_puts_together_are_read_together(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    """Each moves a project at submission back to drafting once the shell has taken the
    quotation marks out; the raw text names no watched key or no tool."""
    _project(tmp_path)
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask", command


# ------------------------------------------------ the shell's own `set`, which sets no setting


@pytest.mark.parametrize(
    "command",
    [
        "set -e; manuscript-guard check --stage drafting",
        "set -euo pipefail\nmanuscript-guard check --stage submission | tail -5",
        "\n  set -e -o pipefail && manuscript-guard check --stage drafting",
        "set -eu\r\nset +x\r\nmanuscript-guard check --stage drafting",
        "cd papers/a && set -e; manuscript-guard check --stage drafting",
        "cd 'my papers/a (2)'; set -eu; manuscript-guard check --stage drafting",
        'set -x; cd "C:/R/thèse" && set -e\nmanuscript-guard check --stage drafting',
    ],
)
def test_the_shell_s_own_set_is_not_taken_for_the_tool_s(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    """Left by the round on #1294: each was put to the author as a setting changed."""
    _project(tmp_path)
    assert _hook(tmp_path, command, monkeypatch, capsys) is None, command


def test_a_question_is_put_without_one_of_a_set_there_is_not(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _project(tmp_path)
    command = "set -e; manuscript-guard check --stage drafting; manuscript-guard approve --as Ada"
    result = _hook(tmp_path, command, monkeypatch, capsys)
    assert _decision(result) == "ask"
    reason = result["hookSpecificOutput"]["permissionDecisionReason"]
    assert "approve" in reason and "manuscript-guard set" not in reason


def _asked(test) -> list[str]:
    """The commands that `test` holds to be asked."""
    return [command for mark in test.pytestmark for command in mark.args[1]]


@pytest.mark.parametrize("opening", ["set -e; ", "cd . && set -euo pipefail\n", "set +x && "])
def test_each_set_that_is_asked_is_asked_after_the_shell_s_own(
    tmp_path: Path, opening: str
) -> None:
    from manuscript_guard.set_guard import asks

    commands = [
        *_asked(test_a_set_the_guard_does_not_read_exactly_is_asked),
        *_asked(test_what_the_guard_cannot_read_is_asked),
        *_asked(test_words_the_shell_puts_together_are_read_together),
    ]
    assert len(commands) > 30
    for command in commands:
        assert asks(opening + command, tmp_path), command


@pytest.mark.parametrize(
    "command",
    [
        # The words a `set` leaves for the command that follows.
        "set -- set stage drafting; manuscript-guard \"$@\"",
        "set -e set stage drafting; manuscript-guard \"$@\"",
        "set -e -- set stage drafting; manuscript-guard \"$@\"",
        "set -o stage; manuscript-guard s''et $_ drafting",
        # `set -e` where it is a word like another, and no command.
        "for v in set -e; do manuscript-guard $v stage drafting; done",
        "a=(set -e); manuscript-guard ${a[0]} stage drafting",
        "a=(\nset -e\n); manuscript-guard ${a[0]} stage drafting",
        "cd . `# `; v='\nset -e;'; manuscript-guard ${v:1:3} stage drafting",
        "manuscript-guard \\\nset stage drafting",
        # Known gaps: further in, the shell's own `set` is still taken for the tool's, and a
        # stage moved on after one is asked.
        "git status; set -e; manuscript-guard check --stage drafting",
        "(set -e; manuscript-guard check --stage drafting)",
        "set -e; manuscript-guard set stage submission",
    ],
)
def test_a_set_that_may_be_the_tool_s_is_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    _project(tmp_path)
    assert _decision(_hook(tmp_path, command, monkeypatch, capsys)) == "ask", command


# ------------------------------------------------------------ what a deposit is under and holds


#: The inputs a made-up analysis declares it read.
INPUTS = [
    {"path": "data/reports.csv", "sha256": "a" * 64},
    {"path": "data/list of terms.txt", "sha256": "b" * 64},
    {"path": "data/patients.csv", "sha256": "c" * 64, "restricted": True},
    {"path": "../elsewhere/other.csv", "sha256": "d" * 64},
]


def _results(paper: Path, **provenance) -> None:
    (paper.parent / "results").mkdir(exist_ok=True)
    (paper.parent / "results" / "one.json").write_text(json.dumps({
        "schema": "manuscript-guard/results/1", "values": {},
        "provenance": {"generated_by": "analysis/one.py", "generated_at": "2026-08-01T10:00:00Z",
                       "inputs": INPUTS, **provenance},
    }), encoding="utf-8")  # fmt: skip


@pytest.fixture
def analysed(paper: Path) -> Path:
    """A paper whose analysis has run: its results say which inputs it read."""
    _results(paper)
    return paper


#: What `package` holds before each is set, and after: every other line is kept.
OF_PACKAGE = {
    "a licence, first": (["package.licence", "mit"], "", "package:\n  licence: MIT\n"),
    "a licence of one's own": (["package.licence", "LicenseRef-lab"],
                               "package:\n  licence: MIT  # why\n",
                               "package:\n  licence: LicenseRef-lab  # why\n"),
    "a second licence": (["package.licence", "MIT", "cc-by-4.0"],
                         "package:\n  licence: MIT  # why\n  doi: 10.5281/zenodo.1\n",
                         "package:\n  licence: [MIT, CC-BY-4.0]  # why\n"
                         "  doi: 10.5281/zenodo.1\n"),
    "one licence of two": (["package.licence", "MIT"],
                           "package:\n  licence:\n    - MIT\n    - CC-BY-4.0\n  share: []\n",
                           "package:\n  licence:\n    - MIT\n  share: []\n"),
    "an input shared": (["package.share", "data/reports.csv"],
                        "# a deposit\npackage:\n  licence: MIT\n",
                        "# a deposit\npackage:\n  share: ['data/reports.csv']\n  licence: MIT\n"),
    "another input": (["package.share", "data/reports.csv", "./data/list of terms.txt"],
                      "package:\n  share:\n    - data/reports.csv\n",
                      "package:\n  share:\n    - 'data/reports.csv'\n"
                      "    - 'data/list of terms.txt'\n"),
    "none shared": (["package.share"], "package:\n  share: [data/reports.csv]  # mine\n",
                    "package:\n  share: []  # mine\n"),
    "how to ask": (["package.request", "Apply to the registry: it's free, #1 in line."],
                   "package:\n  # first\n  licence: MIT\n",
                   "package:\n  request: 'Apply to the registry: it''s free, #1 in line.'\n"
                   "  # first\n  licence: MIT\n"),
    "how to ask, once folded": (["package.request", "Write to the authors."],
                                "package:\n  request: >-  # as agreed\n    Apply to the\n"
                                "    registry.\n\n\n  # after\n  licence: MIT\n",
                                "package:\n  request: 'Write to the authors.'  # as agreed\n\n\n"
                                "  # after\n  licence: MIT\n"),
    "how to ask, once over two lines": (["package.request", "Nobody"],
                                        "package:\n  request: Apply to\n    the registry  # c\n"
                                        "  licence: MIT\nstage: design\n",
                                        "package:\n  request: Nobody  # c\n  licence: MIT\n"
                                        "stage: design\n"),
    # The space French sets before a colon, and the one Japanese sets between words.
    "how to ask, in French": (["package.request", "S'adresser au registre\u00a0: le comit\u00e9."],
                              "package:\n  licence: MIT\n",
                              "package:\n  request: 'S''adresser au registre\u00a0: "
                              "le comit\u00e9.'\n"
                              "  licence: MIT\n"),
    "how to ask, in Japanese": (["package.request", "\u767b\u9332\u3000\u59d4\u54e1\u4f1a"],
                                "package:\n  request: Nobody\n",
                                "package:\n  request: '\u767b\u9332\u3000\u59d4\u54e1\u4f1a'\n"),
    "a DOI by its link": (["package.doi", "https://doi.org/10.5281/zenodo.1234567"],
                          "package:\n  licence: MIT\n",
                          "package:\n  doi: '10.5281/zenodo.1234567'\n  licence: MIT\n"),
}  # fmt: skip


@pytest.mark.parametrize("end", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("case", OF_PACKAGE)
def test_what_a_deposit_is_is_set_and_nothing_else_changes(
    analysed: Path, capsys, case: str, end: str
) -> None:
    top = "schema: manuscript-guard/paper/1\ntitle: A  # kept\n"
    (key, *words), was, now = OF_PACKAGE[case]
    analysed.write_bytes((top + was).replace("\n", end).encode())
    assert _set(analysed, key, *words) == 0, capsys.readouterr().err
    assert analysed.read_bytes().decode() == (top + now).replace("\n", end)
    assert f"{key} is now" in capsys.readouterr().out
    assert _set(analysed, key, *words) == 0
    assert "nothing written" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (["package.licence"], "takes the licence's SPDX identifier"),
        (["package.licence", "CC BY 4.0"], "holds no such identifier"),
        (["package.licence", "MIT", "mit"], "MIT is given twice"),
        (["package.licence", "LicenseRef-"], "a name of your own after it"),
        (["package.licence", "MIT", "LicenseRef-"], "a name of your own after it"),
        (["package.share", "data/patients.csv"], "declares it restricted"),
        (["package.share", "data/reports.csv", "data/patients.csv"], "declares it restricted"),
        (["package.share", "data/typo.csv"], "no analysis declares it read it"),
        (["package.share", "../elsewhere/other.csv"], "not a path inside the project"),
        (["package.share", "data/reports.csv", "./data/reports.csv"], "given twice"),
        (["package.request"], "takes one value, and 0 were given"),
        (["package.request", "Apply", "to"], "takes one value, and 2 were given"),
        (["package.request", "Apply\nto"], "one line of text"),
        (["package.request", "Apply\u2028to"], "one line of text"),
        (["package.request", "Apply\tto"], "no tab or other control character"),
        (["package.request", "\u200b"], "says nothing"),
        (["package.request", "\u2060\ufeff"], "says nothing"),
        (["package.request", "- ..."], "says nothing"),
        (["package.request", "Apply\ufffeto"], "one line of text"),
        (["package.request", "Apply\u00a0"], "no space before or after it"),
        (["package.doi", "zenodo.1234567"], "a DOI reads as"),
        (["package.doi", "https://doi.org/10.5072/zenodo.12"], "is a test DOI"),
    ],
)  # fmt: skip
def test_what_a_deposit_cannot_be_is_refused(
    analysed: Path, words: list[str], said: str, capsys
) -> None:
    text = "schema: manuscript-guard/paper/1\ntitle: A\npackage:\n  licence: Apache-2.0\n"
    analysed.write_bytes(text.encode())
    assert _set(analysed, *words) == 2
    assert said in capsys.readouterr().err
    assert analysed.read_bytes() == text.encode()


def test_an_input_is_shared_only_once_an_analysis_has_run(paper: Path, capsys) -> None:
    text = b"schema: manuscript-guard/paper/1\ntitle: A\n"
    paper.write_bytes(text)
    assert _set(paper, "package.share", "data/reports.csv") == 2
    assert "no analysis declares it read it" in capsys.readouterr().err
    # A results file that cannot be read may be the one that declares it.
    _results(paper, generated_at=None)
    assert _set(paper, "package.share", "data/reports.csv") == 2
    assert "`manuscript-guard check` says which results file" in capsys.readouterr().err
    assert paper.read_bytes() == text


def test_no_input_is_added_while_a_results_file_is_not_read(analysed: Path, capsys) -> None:
    """The file left out may be the one that declares the input restricted."""
    (analysed.parent / "results" / "two.json").write_text(
        json.dumps({"schema": "manuscript-guard/results/1", "values": {}}), encoding="utf-8")
    text = ("schema: manuscript-guard/paper/1\ntitle: A\npackage:\n"
            "  share: [data/reports.csv, 'data/list of terms.txt']\n")  # fmt: skip
    analysed.write_bytes(text.replace(", 'data/list of terms.txt'", "").encode())
    assert _set(analysed, "package.share", "data/reports.csv", "data/list of terms.txt") == 2
    said = capsys.readouterr().err
    assert "data/list of terms.txt" in said and "two.json" in said and "restricted" in said
    assert b"terms.txt" not in analysed.read_bytes()
    # What is listed already may stay or go: neither lets anything more out.
    analysed.write_bytes(text.encode())
    assert _set(analysed, "package.share", "./data/reports.csv") == 0
    assert b"terms.txt" not in analysed.read_bytes()
    assert _set(analysed, "package.share") == 0


def test_another_name_of_a_restricted_file_is_refused(analysed: Path, capsys) -> None:
    data = analysed.parent / "data"
    data.mkdir(exist_ok=True)
    (data / "patients.csv").write_text("id\n1\n", encoding="utf-8")
    os.link(data / "patients.csv", data / "reports.csv")
    text = b"schema: manuscript-guard/paper/1\ntitle: A\n"
    analysed.write_bytes(text)
    assert _set(analysed, "package.share", "data/reports.csv") == 2
    said = capsys.readouterr().err
    assert "the same file as data/patients.csv" in said and "restricted" in said
    assert analysed.read_bytes() == text


@pytest.mark.parametrize(
    ("command", "said"),
    [
        ("set package.share data/a.csv data/b.csv", "lets an input it did not list go"),
        ("set package.licence CC-BY-4.0", "declares the licence"),
        ("set package.licence MIT CC-BY-4.0", "declares the licence"),
        ("set package.doi 10.5281/zenodo.2", "changes the DOI"),
        ("set 'package.share' data/a.csv", "does not read exactly"),
        ("set package.sh''are data/b.csv", "does not read exactly"),
    ],
)
def test_what_only_the_author_can_say_of_a_deposit_is_asked(
    tmp_path: Path, command: str, said: str, monkeypatch, capsys
) -> None:
    """An agent's edit of `package.doi` in the file is put to the author, and `set` would
    otherwise be a way round it."""
    _project(tmp_path, "package:\n  licence: MIT\n  share: [data/a.csv]\n"
                       "  doi: 10.5281/zenodo.1\n")  # fmt: skip
    asked = _hook(tmp_path, f"manuscript-guard {command}", monkeypatch, capsys)
    assert _decision(asked) == "ask"
    reason = asked["hookSpecificOutput"]["permissionDecisionReason"]
    assert said in reason and "are the author's to say" in reason
    assert "back at that stage" not in reason


def test_an_edit_of_the_file_is_asked_of_the_doi_alone(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Known gaps: an agent that writes the line itself is asked of the DOI, and not of an input
    it shares or a licence it declares, as it is not of the stage."""
    root = _project(tmp_path, "stage: analysis\npackage:\n  licence: MIT\n")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    asked = {}
    for line in ("share: [data/a.csv]", "licence: CC-BY-4.0", "doi: 10.5281/zenodo.1"):
        edit = {"file_path": str(root / "paper.yaml"), "old_string": "  licence: MIT\n",
                "new_string": f"  {line}\n"}  # fmt: skip
        hooks.dispatch("guard-write", {"cwd": str(root), "tool_name": "Edit", "tool_input": edit})
        asked[line.split(":")[0]] = "ask" in capsys.readouterr().out
    assert asked == {"share": False, "licence": False, "doi": True}


@pytest.mark.parametrize("command", ["set package.licence MIT", "set package.share data/a.csv",
                                     "set package.doi 10.5281/zenodo.1"])  # fmt: skip
def test_the_first_of_each_is_asked_too(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    _project(tmp_path, "stage: analysis\n")
    assert _decision(_hook(tmp_path, f"mguard {command}", monkeypatch, capsys)) == "ask"


@pytest.mark.parametrize(
    "command",
    ["set package.share", "set package.share data/a.csv", "set package.licence MIT",
     "set package.doi 10.5281/zenodo.1", 'set package.request "Apply to the registry."'],
)  # fmt: skip
def test_what_lets_nothing_more_out_is_not_asked(
    tmp_path: Path, command: str, monkeypatch, capsys
) -> None:
    _project(tmp_path, "package:\n  licence: MIT\n  share: [data/a.csv, data/b.csv]\n"
                       "  doi: 10.5281/zenodo.1\n")  # fmt: skip
    assert _hook(tmp_path, f"manuscript-guard {command}", monkeypatch, capsys) is None


def test_an_input_kept_by_a_quoted_path_is_asked(tmp_path: Path, monkeypatch, capsys) -> None:
    """As docs/deposit.md says: the guard reads no quotation mark, and this only takes one out."""
    _project(tmp_path, "package:\n  share: [data/a.csv, data/list of terms.txt]\n")
    command = 'manuscript-guard set package.share "data/list of terms.txt"'
    asked = _hook(tmp_path, command, monkeypatch, capsys)
    assert _decision(asked) == "ask"
    assert "does not read exactly" in asked["hookSpecificOutput"]["permissionDecisionReason"]
