"""What the gates on the plan and the data say keeps its pattern and its values (`said`): the
English is the one printed before, and a front end can make it again from `--json` alone."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from manuscript_guard.gates import design, held_out
from manuscript_guard.gates.controls import _failed
from manuscript_guard.gates.declarations import Control, HeldOut, read_declarations
from manuscript_guard.said import PLACE, made_of


def again(made: Any) -> str:
    """A sentence made again from what `--json` gives of it, as a front end makes it: one
    replacement in the pattern, a value that is a sentence made in its turn, a list said with
    commas."""
    if isinstance(made, list):
        return ", ".join(map(again, made))
    if not isinstance(made, dict):
        return str(made)

    def put(found) -> str:
        return found[0][0] if found[1] is None else again(made["values"][found[1]])

    return PLACE.sub(put, made["pattern"])


def told(said: str | None) -> dict[str, Any]:
    """What `--json` gives of a sentence, which says the whole of it."""
    made = json.loads(json.dumps(made_of(said)))
    assert made is not None and again(made) == said, said
    return made


def _control(rule: str, expected: float, null: float | None, distance: float | None = None):
    return Control("ctl", "negative", "ror", True, expected, rule, distance, 5, null)


@pytest.mark.parametrize(("control", "numbers", "text", "why"), [
    (_control("holds-expected", 2.5, 1), (1, 0.5, 2),
     "the control ctl fails its rule, holds-expected: 0.5 to 2 around 2.5 does not hold; and "
     "its interval, 0.5 to 2, holds its null, 1, so it cannot tell the effect it expects, 2.5, "
     "from none", "{broken}; and {null}"),
    (_control("within", 2.123456789, 1, 0.1), (5, 2, 9),
     "the control ctl fails its rule, within: 5, within 0.1 of 2.12346 does not hold",
     "{point}, within {distance} of {expected} does not hold"),
    (_control("holds-null", 1, None), (3, 2, 4),
     "the control ctl fails its rule, holds-null: 2 to 4 around 1 does not hold",
     "{low} to {high} around {expected} does not hold"),
    (_control("holds-expected", 2.5, 1), (2.5, 0.9, 3),
     "the control ctl fails: its interval, 0.9 to 3, holds its null, 1, so it cannot tell the "
     "effect it expects, 2.5, from none",
     "its interval, {low} to {high}, holds its null, {null}, so it cannot tell the effect it "
     "expects, {expected}, from none"),
])  # fmt: skip
def test_a_control_that_fails_says_each_reason_in_a_pattern_of_its_own(
    control: Control, numbers: tuple[float, float, float], text: str, why: str
) -> None:
    said = _failed("ctl", control, *numbers)
    assert said == text
    assert told(said)["values"]["why"]["pattern"] == why


def _read(path: str, **day: Any) -> held_out.Read:
    first = {"script": "x.py", "input": path, "plan": "p", "inputs": [], **day}
    return held_out.Read("x.py", path, first, True)


def _held(monkeypatch: pytest.MonkeyPatch, read: held_out.Read) -> str:
    entry = HeldOut("data/v.csv", "analysis/v.py", ("m.json",), (), 5)
    plan = ("```yaml\nheld_out:\n  - input: data/v.csv\n    validated_by: analysis/v.py\n"
            "    model: m.json\n```\n")  # fmt: skip
    held = held_out._Held(Path("design/plan.md"), plan, [entry], None,
                          {"plans": {"p": plan}, "reads": []}, False,
                          reads={entry.input: [read]})  # fmt: skip
    monkeypatch.setattr(held_out, "_held", lambda project, results: held)
    (finding,) = held_out.check_held_out_reads(None, SimpleNamespace(), "analysis").findings
    return finding.message


def test_a_leak_names_the_input_the_other_path_and_the_day_apart(monkeypatch) -> None:
    said = _held(monkeypatch, _read("copy.csv"))
    assert said == (
        "x.py read the held-out input data/v.csv (its bytes, as copy.csv), first on a day not "
        "recorded, and the plan did not then name it as the input's validator or reader: the "
        "validation by analysis/v.py is not independent")  # fmt: skip
    values = told(said)["values"]
    assert values["input"] == {"pattern": "{input} (its bytes, as {path})",
                               "values": {"input": "data/v.csv", "path": "copy.csv"}}  # fmt: skip
    # Words, which a translation says in its own; a day the record gives is a text.
    assert values["day"] == {"pattern": "a day not recorded", "values": {}}
    said = _held(monkeypatch, _read("data/v.csv", read_at="2026-01-02"))
    assert "input data/v.csv, first on 2026-01-02, and" in said
    assert told(said)["values"]["input"] == "data/v.csv"


@pytest.mark.parametrize(("day", "shown"), [
    ({}, "date not recorded"), ({"frozen_at": "2026-01-02"}, "2026-01-02"),
    # What is written there by hand is said as it was, a list's brackets too.
    ({"frozen_at": ["a", "b"]}, "['a', 'b']"), ({"frozen_at": None}, "None"),
    ({"frozen_at": "{x}"}, "{x}"),
])  # fmt: skip
def test_a_copy_kept_late_says_its_day_as_the_copy_writes_it(day: dict, shown: str) -> None:
    (finding,) = design._kept_late({"late": True, **day}, Path("p")).findings
    assert finding.message == (
        f"design/plan.frozen.yaml kept the plan ({shown}) when results were already written, so "
        "whether it was written before them cannot be told")  # fmt: skip
    assert told(finding.message)["values"]["day"] == (
        shown if day else {"pattern": "date not recorded", "values": {}})  # fmt: skip


@pytest.mark.parametrize(("raw", "said"), [
    (b"\xff\xfe#\x00 \x00A\x00\n\x00", "is UTF-16, not UTF-8, so it was read as UTF-16"),
    (b"# caf\xe9\n", "is not UTF-8 (byte 5), so it was read with the undecodable characters "
                     "replaced"),
    (b"# a\x00b\n", "holds a NUL (byte 3), which UTF-8 text does not, so it was read without it"),
])  # fmt: skip
def test_a_plan_that_is_not_utf_8_says_how_it_was_read(
    tmp_path: Path, raw: bytes, said: str
) -> None:
    (tmp_path / "plan.md").write_bytes(raw)
    _text, finding = design._read_plan(tmp_path / "plan.md")
    assert finding is not None and finding.message == f"design/plan.md {said}"
    assert again(told(finding.message)["values"]["said"]) == said


CONTROL = "  - key: ctl\n    kind: negative\n    of: ror.*\n"


@pytest.mark.parametrize(("body", "text", "pattern"), [
    ("controls: 3\n", "controls is not a list of entries", "{section} is not a list of entries"),
    ("controls: [\n", "the block is not YAML: ", "the block is not YAML: {problem}"),
    ("controls:\n" + CONTROL, "the control gives no expected and no rule",
     "the {what} gives no {missing}"),
    ("held_out:\n  - input: v.csv\n", "the held-out input gives no validated_by",
     "the {what} gives no {missing}"),
    ("controls:\n" + CONTROL + "    odd: 1\n",
     "'odd' is not a field of the control: one of distance, expected, key, kind, null, of, rule",
     "{field} is not a field of the {what}: one of {fields}"),
    ("controls:\n" + CONTROL + "    expected: 1\n    rule: often\n",
     "ctl: its rule 'often' is none of holds-expected, holds-null, within",
     "{key}: its rule {rule} is none of {rules}"),
    ("controls:\n  - a\n", "each entry is a mapping of key, kind, of, expected, rule",
     "each entry is a mapping of {fields}"),
    ("controls: []\ncontrols: []\n",
     "controls is given twice in the block, at line 2 too; the first is read and this one is "
     "not", "{section} is given twice in the block, at line {line} too; the first is read and "
     "this one is not"),
])  # fmt: skip
def test_a_declaration_not_read_says_why_with_a_pattern(body: str, text: str, pattern: str) -> None:
    plan = f"```yaml\n{body}```\n"
    (finding,) = design._declared(plan, Path("p"), "analysis").findings
    assert finding.message.startswith(f"the plan's declaration is not read: {text}")
    assert told(finding.message)["values"]["problem"]["pattern"] == pattern


def test_a_control_declared_twice_is_still_known_as_refused() -> None:
    """The key is read from the sentence's words (`read_declarations`), which are the same."""
    entry = CONTROL + "    expected: 1\n    rule: holds-null\n"
    read = read_declarations(f"```yaml\ncontrols:\n{entry}{entry}```\n")
    (problem,) = read.unreadable
    assert problem.message == "the control ctl is declared twice"
    assert told(problem.message)["values"] == {"named": "ctl"}
    assert read.refused_keys == ("ctl",)


def test_a_design_s_own_section_says_what_it_asks_apart_from_its_source() -> None:
    own = [says for name, _heading, says in design.required_for("cohort")
           if name not in {one for one, _h, _s in design.REQUIRED}]  # fmt: skip
    assert own
    for says in own:
        made = told(says)
        assert made["pattern"] == "{says} ({source})" and says.endswith(
            f" ({made['values']['source']})")  # fmt: skip
