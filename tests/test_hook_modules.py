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
the hooks and of the guard they ask only (`hooks*.py`, `guard*.py`); the rest of the package is
not read here.

What is read. In the tests: `setattr` and `patch.object` on the module, under its own name,
under `manuscript_guard.` or under another name a file gives it (`import ... as`); `setattr`
and `patch` on a dotted string; and an assignment. In the package: an import by name,
written from `manuscript_guard` or from the dots of any depth, `import *`, and a name bound
at a module's top level to a hook module's (`emit = hooks_base._emit`).

What is not: a module or a name reached through `getattr` or `importlib`, a name bound
inside a function, and a replacement whose module or name is not written out where it is
made (a variable, a loop over names).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import manuscript_guard

SRC = Path(manuscript_guard.__file__).parent
TESTS = Path(__file__).parent

HOOK_MODULES = tuple(sorted(one.stem for of in ("hooks*.py", "guard*.py") for one in SRC.glob(of)))
_MODULE = "|".join(sorted(HOOK_MODULES, key=len, reverse=True))
# Another name a test file gives a hook module.
_ALIAS = re.compile(
    rf"(?:import\s+manuscript_guard\.({_MODULE})|from\s+manuscript_guard\s+import\s+({_MODULE}))"
    rf"\s+as\s+(\w+)"
)
# A dotted string that names a hook module's name, as `setattr` and `patch` take one.
_DOTTED = re.compile(
    rf"""(?:setattr|patch)\(\s*["']manuscript_guard\.({_MODULE})\.(\w+)["']"""
)


def _replaces(names: str) -> tuple[re.Pattern[str], ...]:
    """The ways a test replaces a name of a module it has under one of `names`:
    `setattr(module, "name", ...)` and `patch.object(module, "name", ...)`, and an
    assignment, which a script a test writes out for another process uses."""
    return (
        re.compile(
            rf"""(?:setattr|patch\.object)\(\s*(?:manuscript_guard\.)?({names})\s*,"""
            rf"""\s*["'](\w+)["']"""
        ),
        re.compile(rf"(?<![\w.])(?:manuscript_guard\.)?({names})\.(\w+) = "),
    )


def replaced(texts: dict[str, str]) -> dict[tuple[str, str], str]:
    """Each (module, name) a test replaces, with the first file that does."""
    found: dict[tuple[str, str], str] = {}
    for file, text in texts.items():
        called = {module: module for module in HOOK_MODULES}
        for match in _ALIAS.finditer(text):
            called[match.group(3)] = match.group(1) or match.group(2)
        names = "|".join(sorted(map(re.escape, called), key=len, reverse=True))
        for pattern in _replaces(names):
            for match in pattern.finditer(text):
                found.setdefault((called[match.group(1)], match.group(2)), file)
        for match in _DOTTED.finditer(text):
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


def _imported_from(node: ast.ImportFrom, file: str) -> str | None:
    """The hook module an import takes names from, or None: `from
    manuscript_guard.hooks_base import x`, and the same written with dots, one for a module
    beside it and one more for each folder the file is under."""
    if not node.module:
        return None
    if node.level:
        named = node.level == file.count("/") + 1
        module = node.module
    else:
        named = node.module.startswith("manuscript_guard.")
        module = node.module.removeprefix("manuscript_guard.")
    return module if named and module in HOOK_MODULES else None


def _bound_at_the_top(tree: ast.Module) -> list[tuple[str, str]]:
    """Each (hook module, name) a module binds to a name of its own where it is loaded:
    `emit = hooks_base._emit` keeps the original as an import by name does."""
    found = []
    for node in tree.body:
        value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
        if not isinstance(value, ast.Attribute):
            continue
        of = value.value
        module = of.id if isinstance(of, ast.Name) else of.attr if isinstance(
            of, ast.Attribute) else None  # fmt: skip
        if module in HOOK_MODULES:
            found.append((module, value.attr))
    return found


def taken_by_name(sources: dict[str, str]) -> dict[tuple[str, str], list[str]]:
    """Each (hook module, name) another file of the package keeps a copy of, with the files:
    it imports it by name, or binds it where it is loaded. `*` stands for every name."""
    found: dict[tuple[str, str], list[str]] = {}
    for file, source in sources.items():
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = _imported_from(node, file)
            if module:
                for alias in node.names:
                    found.setdefault((module, alias.name), []).append(file)
        for module, name in _bound_at_the_top(tree):
            if file != f"{module}.py":
                found.setdefault((module, name), []).append(file)
    return found


def misses(tests: dict[str, str], sources: dict[str, str]) -> list[str]:
    """Each replacement that would not reach every reader of the name, in a sentence."""
    taken = taken_by_name(sources)
    found = []
    for (module, name), file in sorted(replaced(tests).items()):
        if name not in defined(sources[f"{module}.py"]):
            found.append(f"{file} replaces {module}.{name}, which {module}.py does not define")
        for reader in (*taken.get((module, name), []), *taken.get((module, "*"), [])):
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
        # The module under its full name, and under another a file gives it.
        'monkeypatch.setattr(manuscript_guard.hooks_base, "_deny", refuse)\n',
        'import manuscript_guard.hooks_base as hb\nmonkeypatch.setattr(hb, "_deny", refuse)\n',
        'from manuscript_guard import hooks_base as hb\nhb._deny = refuse\n',
        # `unittest.mock`, on the module and on a dotted string.
        'with mock.patch.object(hooks_base, "_deny", refuse):\n',
        'with patch("manuscript_guard.hooks_base._deny", refuse):\n',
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
    """`from .hooks_base import _emit`, in a module beside it, is the same import; so is
    `from ..hooks_base import _emit` in a folder of the package, an `import *`, and a name
    bound to it where a module is loaded."""
    planted = {"test_planted.py": 'monkeypatch.setattr(hooks_base, "_emit", emit)\n'}
    for file, source in (
        ("planted.py", "from .hooks_base import _emit\n"),
        ("panel/planted.py", "from ..hooks_base import _emit\n"),
        ("deposit/remote/planted.py", "from ...hooks_base import _emit\n"),
        ("planted.py", "from manuscript_guard.hooks_base import *\n"),
        ("planted.py", "from . import hooks_base\nemit = hooks_base._emit\n"),
        ("planted.py", "import manuscript_guard\nemit = manuscript_guard.hooks_base._emit\n"),
    ):
        assert misses(planted, {**_sources(), file: source}) == [
            f"test_planted.py replaces hooks_base._emit, which {file} imports by name"
        ], source


def test_an_import_that_takes_no_name_of_a_hook_module_is_passed_over() -> None:
    """A module imported whole reads each name when it is called, and dots that stop in a
    folder of the package name a module of that folder, not one of the hooks."""
    planted = {"test_planted.py": 'monkeypatch.setattr(hooks_base, "_emit", emit)\n'}
    for file, source in (
        ("planted.py", "from . import hooks_base\n"),
        ("planted.py", "from manuscript_guard import hooks_base as shared\n"),
        ("panel/planted.py", "from .hooks_base import _emit\n"),
        ("planted.py", "def late():\n    return hooks_base._emit\n"),
    ):
        assert misses(planted, {**_sources(), file: source}) == [], source
