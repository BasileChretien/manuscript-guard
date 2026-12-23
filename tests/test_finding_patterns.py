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
    # Each of the audit's notes (`keys.Notice`) has its pattern, none left for later.
    assert [one for one in _read().left if one[2] in _tool().NOTES["Notice"]] == []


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


#: Two classes named `Refusal`, as `text/latex/mask.py` and `merge.py` have, only the first a
#: finding's; two named `Question`, as `findings.py` and `setup/questions.py` have, the second
#: re-exported by its package and imported under another name; a class made from a finding's,
#: twice over, and across four files; and a helper named as another file's.
NAMED = {
    "findings.py": "class Finding:\n    gate: str\n    code: str\n    message: str\n"
                   "    hint: str\n\n\nclass Question(Finding):\n    asked: bool = True\n",
    "gates.py": "from manuscript_guard.findings import Question\n\n\n"
                "def asked(n):\n    return Question(gate='G1', code='c', message=f'{n}?')\n",
    "setup/questions.py": "class Question:\n    id: str\n    ask: str\n    why: str\n\n\n"
                          "def title(name):\n    return Question('t', 'Title?', f'{name}.')\n",
    "setup/__init__.py": "from manuscript_guard.setup.questions import Question\n",
    "wizard.py": "from manuscript_guard.setup import Question as Put\n\n\n"
                 "def put(n):\n    return Put('n', 'Which?', f'{n} decides.')\n",
    "intake.py": "from manuscript_guard.setup import Question\n\n\n"
                 "def took(n):\n    return Question('n', 'Which?', f'{n} decides.')\n",
    "chain/a.py": "from manuscript_guard.findings import Finding\n\n\n"
                  "class A(Finding):\n    pass\n",
    "chain/b.py": "from manuscript_guard.chain.a import A\n\n\nclass B(A):\n    pass\n",
    "chain/c.py": "from manuscript_guard.chain.b import B\n\n\nclass C(B):\n    pass\n",
    "chain/d.py": "from manuscript_guard.chain.c import C\n\n\n"
                  "def said(n):\n    return C(gate='G1', code='d', message=f'{n} deep')\n",
    "mask.py": "class Refusal:\n    code: str\n    offset: int\n    message: str\n\n\n"
               "def stop(at):\n    return Refusal('tex-refused', at, f'stopped at {at}')\n",
    "merge.py": "class Refusal:\n    name: str\n    text: str\n    why: tuple\n\n\n"
                "def refuse(name, n):\n    return Refusal(name, '', (f'{n} times',))\n",
    "cli.py": "from manuscript_guard.merge import Refusal\n\n\n"
              "def told(name, why):\n    return Refusal(name, '', why)\n",
    "listed.py": "from manuscript_guard.findings import Finding\n\n\n"
                 "class Listed(Finding):\n    forms: tuple = ()\n\n\n"
                 "def made(n):\n    return Listed(gate='G1', code='a', message=f'{n} forms')\n",
    "asked.py": "from manuscript_guard.listed import Listed\n\n\n"
                "class Asked(Listed):\n    asked: bool = True\n\n\n"
                "def asked(n):\n    return Asked(gate='G1', code='b', message=f'{n} asked')\n",
    "held.py": "def said(code, message, hint=None):\n    return message\n",
    "skew.py": "def said(mean, sd):\n    return f'{mean} ({sd})'\n\n\n"
               "def shown(m, s):\n    return said(m, s)\n",
}


def test_a_call_is_of_the_class_its_own_file_means(tmp_path) -> None:
    """A name is the class or the function its file defines or imports, and no other of the
    package's by the same name: `merge.Refusal` takes no message where `mask.Refusal` does,
    setup's `Question` is no finding's, through its package and under another name too, and a
    helper `said` of one file is not another's that takes a code and a message. A class made
    from a finding's takes its message where the finding's does, however far down."""
    home = tmp_path / "manuscript_guard"
    home.mkdir()
    (home / "__init__.py").write_text("", encoding="utf-8")
    for where, text in NAMED.items():
        (home / where).parent.mkdir(exist_ok=True)
        (home / where).write_text(text, encoding="utf-8")
    (home / "chain" / "__init__.py").write_text("", encoding="utf-8")
    read = _tool().Reader(home).all()
    assert sorted(where for where, _line, _part in read.left) == [
        "asked.py", "chain/d.py", "gates.py", "listed.py", "mask.py"]  # fmt: skip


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
