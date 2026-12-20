"""The list of every pattern of what a finding says (`data/finding_patterns.json`), derived
from the source by `tools/finding_patterns.py`, and the count of what has no pattern yet."""

from __future__ import annotations

import importlib.util
import json
import sys
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


@cache
def _tool():
    for name in ("finding_codes", "finding_patterns"):
        if name not in sys.modules:
            spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
            sys.modules[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(sys.modules[name])
    return sys.modules["finding_patterns"]


@cache
def _read():
    return _tool().Reader().all()


def test_the_list_is_what_the_source_gives() -> None:
    written = _tool().TARGET.read_text(encoding="utf-8")
    assert written == _tool().render(_read()), (
        "src/manuscript_guard/data/finding_patterns.json is stale: run python "
        "tools/finding_patterns.py")  # fmt: skip


def test_the_list_has_the_patterns_written_beside_say_itself() -> None:
    """`said.py` imports no `say`: what joins two parts of a message is in the list all the same."""
    assert {"{first} and {rest}", "{first}; {rest}"} <= set(
        json.loads(_tool().TARGET.read_text(encoding="utf-8"))["patterns"])  # fmt: skip


def test_every_pattern_is_written_whole_and_given_its_values() -> None:
    """`say` with a name it has no value for raises where a person runs the gate, so each call
    is read here, the rarest too."""
    assert _read().wrong == []


def test_no_file_gains_a_message_without_a_pattern() -> None:
    counts = _tool().counted(_read())
    pinned = json.loads(_tool().LEFT.read_text(encoding="utf-8"))
    more = {where: n for where, n in counts.items() if n > pinned.get(where, 0)}
    assert not more, (
        f"{more}: these files say more without a pattern than before. Write the message or "
        "the hint with `say` (src/manuscript_guard/said.py); `python "
        "tools/finding_patterns.py --left` names each place")
    assert counts == pinned, (
        "fewer are left than tests/data/findings_left.json says: run python "
        "tools/finding_patterns.py, which lowers it")  # fmt: skip


SOURCE = """
import dataclasses
from dataclasses import replace
from dataclasses import replace as _again

from manuscript_guard.findings import Finding
from manuscript_guard.said import say

HINT = "bind {it}"


def _helper(code, message, hint=None):
    return Finding("G1", code, message, hint=hint)


def check(n, name, odd):
    said = say("{count} row" if n == 1 else "{count} rows", count=n)
    _helper("a-b", said, HINT)
    _helper("a-b", f"{name} is empty")
    _helper("a-b", "no file", hint="put one there" if odd else None)
    _helper("a-b", "the " + name)
    _helper("a-b", say(CALL))


def later(finding, name):
    first = replace(finding, message=f"{finding.message}, as {name} says")
    _again(first, hint=f"ask {name}")
    dataclasses.replace(first, hint="ask " + name, severity="info")
    replace(first, message=say("{said}, again", said=first.message), hint="ask again")
    return first.message.replace("a", "b")
"""


#: A helper of another module, called through the module and by its name, and one that hands on
#: a hint it does not name.
OTHER = """
from manuscript_guard.findings import Finding
from manuscript_guard.gates import one
from manuscript_guard.gates.one import _helper as _h


def _loose(code, message, **rest):
    return Finding(gate="G1", code=code, message=message, **rest)


def check(name):
    one._helper("a-b", f"{name} is late", "send it")
    _h("a-b", f"{name} is lost")
    _loose("a-b", "it is torn", hint=f"mend {name}")
    _loose("a-b", "it is torn", hint="mend it")
"""


def test_a_helper_of_another_file_and_one_that_hands_on_the_rest_are_read(tmp_path) -> None:
    home = tmp_path / "manuscript_guard"
    (home / "gates").mkdir(parents=True)
    for where, text in {
        "__init__.py": "", "gates/__init__.py": "",
        "findings.py": "class Finding:\n    gate: str\n    code: str\n    message: str\n"
                       "    hint: str\n",
        "gates/one.py": SOURCE.replace("CALL", '"it is gone"'), "gates/two.py": OTHER,
    }.items():  # fmt: skip
        (home / where).write_text(text, encoding="utf-8")
    read = _tool().Reader(home).all()
    assert {"send it", "it is torn", "mend it"} <= read.patterns
    assert sorted(part for where, _line, part in read.left if where == "gates/two.py") == [
        "hint", "message", "message"]  # fmt: skip


@pytest.mark.parametrize(("call", "wrong"), [
    ('"{name} is gone", name=name', None),
    ('"{name} is gone"', "no value for ['name']"),
    ('"{name!r} is gone", name=name', "a brace stands alone"),
    ('"it is gone", name=name', "['name'] stands in no pattern"),
    ('HINT', "put together"),
])  # fmt: skip
def test_the_source_is_read_for_patterns_and_for_what_has_none(tmp_path, call, wrong) -> None:
    home = tmp_path / "manuscript_guard"
    (home / "gates").mkdir(parents=True)
    (home / "findings.py").write_text(
        "class Finding:\n    gate: str\n    code: str\n    message: str\n    hint: str\n",
        encoding="utf-8")  # fmt: skip
    (home / "gates" / "one.py").write_text(SOURCE.replace("CALL", call), encoding="utf-8")
    read = _tool().Reader(home).all()
    assert {"{count} row", "{count} rows", "bind {{it}}", "no file", "put one there"} <= (
        read.patterns)
    assert {"{said}, again", "ask again"} <= read.patterns
    assert {where for where, _line, _part in read.left} == {"gates/one.py"}
    assert sorted(part for _where, _line, part in read.left) == [
        "hint", "hint", "message", "message", "message"], "each f-string, each text put together"
    assert any(wrong in said for said in read.wrong) if wrong else read.wrong == []
