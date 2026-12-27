"""Python code read by Python's own parser, which on some systems does not say that code is
nested too deep: it ends the process (`python_source`).

`check` ended so on a script that adds up some thirty thousand names, on Python 3.10 for
Windows, with nothing printed and no `except` that sees it. What is held here is that such a
script is refused as one with a mistake in it is, on every Python, and that a script which is
only long is parsed.
"""

from __future__ import annotations

import ast
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from manuscript_guard import emit_code, emit_models, python_source
from manuscript_guard.checking.methods import functions_in
from manuscript_guard.deposit.python_code import python_code
from manuscript_guard.gates.software import python_loads

#: As deep as the parser lets a word nest, in one string of code.
NOTS = "not " * 5_900


def _in_strings(words: str) -> str:
    """`words` before a name, in each of the four strings that can stand one in another."""
    code = f"{words}a"
    for quote in ('"', "'", '"' * 3, "'" * 3):
        code = f"{words}f{quote}{{{code}}}{quote}"
    return code


#: Code nested some forty thousand levels deep, or as deep as its form goes. The last seven are
#: forms that a reading of the code's own words took for shallow (the security readings of this
#: change). Each f-string was read by a parser of its own before Python 3.12, on one stack.
DEEP = {
    "minus": "x = a" + " - a" * 40_000,
    "dots": "x = a" + ".a" * 40_000,
    "calls": "x = a" + "()" * 40_000,
    "indexes": "x = a" + "[a]" * 40_000,
    "shifts": "x = a" + "<<a" * 40_000,
    "lines": "x = (a" + "\n@a # b\r" * 40_000 + ")",
    "accents": "x = a\u0301" + "-a\u0301" * 40_000,
    "decimals": "x = 1.5.real" + ".real" * 40_000,
    "in a string": 'x = f"{a' + "-a" * 40_000 + '}"',
    "values": "x = True" + " + True" * 40_000,
    "ellipses": "x = ..." + " + ..." * 40_000,
    "brackets in brackets": "x = " + "(" * 5 + "a" + (" + a" * 9_000 + ")") * 5,
    "beside a comma": "x = " + "(" * 5 + "a" + (" + a" * 9_000 + ", a)[0]") * 5,
    "after a line only the parser takes": "if 1:\n    pass\n  \\\n\n    x = a" + " + a" * 40_000,
    "before a mistake": "x = a" + "-a" * 40_000 + "\n)",
    "strings in strings": "x = " + _in_strings(NOTS),
}


def test_code_nested_past_what_the_parser_holds_is_refused(tmp_path: Path) -> None:
    """In a process of its own, which is what it would end."""
    paths = []
    for number, code in enumerate(DEEP.values()):
        paths.append(tmp_path / f"{number}.py")
        paths[-1].write_bytes(code.encode("utf-8"))
    code = (
        "import sys, pathlib\nfrom manuscript_guard.python_source import parsed\n"
        "for path in sys.argv[1:]:\n"
        "    try:\n        parsed(pathlib.Path(path).read_bytes().decode('utf-8'))\n"
        "        print('parsed')\n"
        "    except SyntaxError:\n        print('refused')\n"
    )
    done = subprocess.run([sys.executable, "-c", code, *map(str, paths)], capture_output=True,
                          text=True, timeout=300)  # fmt: skip
    said = dict(zip(DEEP, done.stdout.split(), strict=False))
    assert said == dict.fromkeys(DEEP, "refused"), (hex(done.returncode), done.stderr[-500:])


def test_each_reader_of_a_script_takes_one_nested_too_deep(tmp_path: Path) -> None:
    """Each one read Python by itself, and `check` alone runs three of them."""
    deep = f"import numpy\ndef f():\n    pass\n{DEEP['minus']}\n"
    script = tmp_path / "deep.py"
    script.write_text(deep, encoding="utf-8")
    assert [load.name for load in python_loads(deep)] == ["numpy"]
    assert functions_in(deep) == {}
    assert not python_code(deep, "deep.py").parsed
    assert emit_code.definition_code(deep, "f") is None
    assert emit_code.step_code(script, 2, "fit") is None
    assert emit_models._variables_in(DEEP["minus"][4:], {"a"}) == []
    assert not emit_models._is_comparison(DEEP["minus"][4:])


def test_nothing_else_of_the_package_calls_the_parser() -> None:
    src = Path(python_source.__file__).parent
    parser = re.compile(r"\bast\.(?:parse|literal_eval)\b")
    calls = [path.name for path in src.rglob("*.py")
             if parser.search(path.read_text(encoding="utf-8"))]  # fmt: skip
    assert calls == ["python_source.py"]


def test_no_code_nests_deeper_than_the_signs_it_has() -> None:
    """The stack is made for that many levels, so one that needed no sign would end the process.
    A few levels are the statement's own, and the names' at the ends."""
    draw = random.Random(0)

    def made(levels: int) -> str:
        code = draw.choice(["a", "True", "...", "1.5", "'a'", "[]", "a, b", "f'{a-b}'"])
        for _ in range(levels):
            code = draw.choice(
                ["{} - a", "{}.a", "{}()", "{}[a]", "{} // 2.5", "({})", "({}, 1)[0]", "{} @ ...",
                 "f({})", "{}(a=b)", "{}[1:2]", "{} << None", "[{}, -1.5]", "{} ** a", "{} | {{}}"]
            ).format(code if draw.random() < 0.8 or "," not in code else f"({code})")  # fmt: skip
        return code

    seen = 0
    for _ in range(400):
        code = made(draw.randrange(60))
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        seen += 1
        assert python_source._levels(tree) <= len(python_source._SIGN.findall(code)) + 6, code
    assert seen > 200


@pytest.mark.parametrize(
    "code",
    ["import a" + ".a" * 5_000, "from .a" + ".a" * 5_000 + " import b",
     "import a" + " . \\\n a" * 5_000, "import e\u0301" + ".e\u0301" * 5_000,
     'said = """' + "Yes.\n" * 160 + '"""'],
    ids=["import", "from", "over lines", "accents", "words in a string"],
)  # fmt: skip
def test_a_name_of_thousands_of_parts_is_refused_unread(
    monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """On every Python the parser joins the name anew at each dot and keeps each one: a script
    of 200,000 characters, the most `serve` reads, took it ten gigabytes. Words with a point after
    each are taken for one in a string too (Known gaps)."""
    ast.parse(code)  # it is Python, so what is refused below is its length
    parses = []
    with monkeypatch.context() as patch:  # no longer than that: pytest reads code with it as well
        patch.setattr(python_source.ast, "parse", lambda *_, **__: parses.append(1))
        with pytest.raises(SyntaxError, match="deeper"):
            python_source.parsed(code)
    assert not parses


def test_a_script_of_many_dots_is_no_name_of_many_parts() -> None:
    lines = [
        "import a" + ".a" * 90,
        "# " + "." * 5_000,
        "# " + "1. 0. " * 5_000,
        "x = [" + "0.5, " * 5_000 + "]",
        "y = '" + "0.5 " * 5_000 + "'",
        "z = '" + "A word. " * 900 + "'",
        *("import a.b.c" for _ in range(5_000)),
    ]
    assert len(python_source.parsed("\n".join(lines)).body) == 5_004


@pytest.mark.parametrize("ends", [True, False])
def test_a_long_script_is_parsed_on_every_python(
    monkeypatch: pytest.MonkeyPatch, ends: bool
) -> None:
    """A script of three thousand lines has more dots and brackets than the parser holds levels,
    and no line of it is deep: refused as one that is, its steps would not be found."""
    monkeypatch.setattr(python_source, "_ENDS_THE_PROCESS", ends)
    lines = "x = df.loc[df.age > 65].groupby('sex').agg(f(a), g(b))\n" * 4_000
    lines += "y = [" + "-1.5, (1, 2), " * 20_000 + "]\n"
    assert list(functions_in(lines + "def last():\n    pass\n")) == ["last"]
    with pytest.raises(SyntaxError, match="invalid syntax"):
        python_source.parsed(lines + "x = = 1\n")


@pytest.mark.parametrize("ends", [True, False])
def test_no_script_is_read_past_the_most_levels_on_any_python(
    monkeypatch: pytest.MonkeyPatch, ends: bool
) -> None:
    """Python 3.14 goes as deep as the stack of its thread, forty thousand levels under Linux.
    3.12 and 3.13 refuse some code before the most, so it is a most and not one depth for all."""
    monkeypatch.setattr(python_source, "_ENDS_THE_PROCESS", ends)
    monkeypatch.setattr(python_source, "DEEPEST", 500)
    assert python_source.parsed("x = a" + "-a" * 450)
    with pytest.raises(SyntaxError, match="deeper"):
        python_source.parsed("x = a" + "-a" * 550)


def test_where_no_such_stack_can_be_had_the_script_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_source, "_ENDS_THE_PROCESS", True)
    before = python_source.threading.stack_size()
    lines = "x = a.b(c)\n" * 6_000

    def none_left(_thread) -> None:
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(python_source.threading.Thread, "start", none_left)
        with pytest.raises(SyntaxError):
            python_source.parsed(lines)
    for largest in (1 << 20, 1 << 60):  # past what is asked for, and past what a system gives
        with monkeypatch.context() as patch:
            patch.setattr(python_source, "_LARGEST", largest)
            patch.setattr(python_source, "_LEVEL", 1 << 40)
            with pytest.raises(SyntaxError):
                python_source.parsed(lines)
    assert python_source.parsed(lines).body and python_source.threading.stack_size() == before
