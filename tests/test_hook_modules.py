"""The hooks are several modules, and a test that replaces a name in one must reach its readers.

`hooks.py` was one file, and a test that put another function in the place of
`hooks._words` changed it for every reader. With the handlers' shared parts in modules of
their own, a replacement can miss in two ways, and the test that made it would go on passing
while it held nothing:

- the name is replaced in a module that only imports it, so the module that defines it, and
  every other reader, keep the original;
- the name is replaced where it is defined, and another module took it by name
  (`from manuscript_guard.hooks_base import _emit`), so that module keeps the original.

So a name a test replaces is defined in the module it is replaced in, and no other module of
the package imports it by name: each reads it as `module.name`. This holds the modules of
the hooks only (`hooks*.py`); the rest of the package is not read here.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import manuscript_guard

SRC = Path(manuscript_guard.__file__).parent
TESTS = Path(__file__).parent

HOOK_MODULES = tuple(sorted(one.stem for one in SRC.glob("hooks*.py")))
_MODULE = "|".join(sorted(HOOK_MODULES, key=len, reverse=True))
# The three ways a test replaces a name: `setattr(module, "name", ...)`, with the module as
# an object or in a dotted string, and an assignment, which a script a test writes out for
# another process uses.
_REPLACES = (
    re.compile(rf"""setattr\(\s*({_MODULE})\s*,\s*["'](\w+)["']"""),
    re.compile(rf"""setattr\(\s*["']manuscript_guard\.({_MODULE})\.(\w+)["']"""),
    re.compile(rf"(?<![\w.])({_MODULE})\.(\w+) = "),
)


def replaced(texts: dict[str, str]) -> dict[tuple[str, str], str]:
    """Each (module, name) a test replaces, with the first file that does."""
    found: dict[tuple[str, str], str] = {}
    for file, text in texts.items():
        for pattern in _REPLACES:
            for match in pattern.finditer(text):
                found.setdefault((match.group(1), match.group(2)), file)
    return found


def defined(source: str) -> set[str]:
    """The names a module defines at its top level, as opposed to those it imports."""
    names: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(
                one.id for target in node.targets for one in ast.walk(target)
                if isinstance(one, ast.Name)
            )  # fmt: skip
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def taken_by_name(sources: dict[str, str]) -> dict[tuple[str, str], list[str]]:
    """Each (hook module, name) another file of the package imports by name, with the files."""
    found: dict[tuple[str, str], list[str]] = {}
    for file, source in sources.items():
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            # `from manuscript_guard.hooks_base import x`, and `from .hooks_base import x`
            # in a module beside it.
            module = node.module.removeprefix("manuscript_guard.")
            beside = node.level == 1 and "/" not in file
            named = not node.level and node.module == f"manuscript_guard.{module}"
            if (named or beside) and module in HOOK_MODULES:
                for alias in node.names:
                    found.setdefault((module, alias.name), []).append(file)
    return found


def misses(tests: dict[str, str], sources: dict[str, str]) -> list[str]:
    """Each replacement that would not reach every reader of the name, in a sentence."""
    taken = taken_by_name(sources)
    found = []
    for (module, name), file in sorted(replaced(tests).items()):
        if name not in defined(sources[f"{module}.py"]):
            found.append(f"{file} replaces {module}.{name}, which {module}.py does not define")
        for reader in taken.get((module, name), []):
            found.append(f"{file} replaces {module}.{name}, which {reader} imports by name")
    return found


def _sources() -> dict[str, str]:
    return {
        one.relative_to(SRC).as_posix(): one.read_text(encoding="utf-8")
        for one in sorted(SRC.rglob("*.py"))
    }


def _tests() -> dict[str, str]:
    return {one.name: one.read_text(encoding="utf-8") for one in sorted(TESTS.glob("*.py"))
            if one.name != Path(__file__).name}  # fmt: skip


def test_a_name_a_test_replaces_is_read_from_the_module_that_defines_it() -> None:
    assert misses(_tests(), _sources()) == []


def test_the_replacements_the_tests_make_are_found() -> None:
    """Each of the three ways is read, in a file that uses it: a pattern that found nothing
    would hold nothing."""
    found = replaced(_tests())
    assert ("hooks_words", "_words") in found  # setattr on the module
    assert ("hooks", "_ONLY_HELP") in found  # setattr on a dotted string
    assert ("hooks_base", "_emit") in found  # an assignment, in a script for another process
    assert len(found) >= 15


def test_a_replacement_in_a_module_that_only_imports_the_name_is_reported() -> None:
    """`hooks.py` imports `_deny` from `hooks_base`: replaced there, `hooks_base`'s own
    readers would keep the original."""
    planted = {"test_planted.py": 'monkeypatch.setattr(hooks, "_deny", refuse)\n'}
    assert misses(planted, _sources()) == [
        "test_planted.py replaces hooks._deny, which hooks.py does not define"
    ]


def test_a_replacement_of_a_name_another_module_imports_is_reported() -> None:
    """Replaced where it is defined, `_deny` would still be the original in `hooks.py`,
    which imports it by name. In each of the three ways, and in either quotes."""
    for line in (
        'monkeypatch.setattr(hooks_base, "_deny", refuse)\n',
        "monkeypatch.setattr(hooks_base, '_deny', refuse)\n",
        "monkeypatch.setattr('manuscript_guard.hooks_base._deny', refuse)\n",
        'monkeypatch.setattr("manuscript_guard.hooks_base._deny", refuse)\n',
        '"hooks_base._deny = refuse\\n"\n',
    ):
        found = misses({"test_planted.py": line}, _sources())
        # One sentence for each module that imports it: the handlers' and the edit hook's.
        assert found == [
            "test_planted.py replaces hooks_base._deny, which hooks.py imports by name",
            "test_planted.py replaces hooks_base._deny, which hooks_write.py imports by name",
        ], line


def test_a_name_no_module_defines_is_reported() -> None:
    planted = {"test_planted.py": 'monkeypatch.setattr(hooks_words, "_no_such_name", None)\n'}
    assert misses(planted, _sources()) == [
        "test_planted.py replaces hooks_words._no_such_name, which hooks_words.py does not define"
    ]


def test_an_import_by_name_written_from_the_package_itself_is_read() -> None:
    """`from .hooks_base import _emit`, in a module beside it, is the same import."""
    sources = {**_sources(), "planted.py": "from .hooks_base import _emit\n"}
    planted = {"test_planted.py": 'monkeypatch.setattr(hooks_base, "_emit", emit)\n'}
    assert misses(planted, sources) == [
        "test_planted.py replaces hooks_base._emit, which planted.py imports by name"
    ]
