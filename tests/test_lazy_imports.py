"""The gates are imported when a command first calls one, and the names stay where they were.

`manuscript_guard.gates`, `manuscript_guard.build` and `manuscript_guard.cli` each name what
they put off twice: once under `TYPE_CHECKING`, for a reader and a type checker, and once in
the table the import is made from. These tests hold the two equal, hold every name to the
object its home module has, and hold that starting the command line imports no gate it does
not need.
"""

from __future__ import annotations

import ast
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

import manuscript_guard
from manuscript_guard import _lazy

SRC = Path(manuscript_guard.__file__).parent

#: Each module that puts imports off, and the name of its table (None: the call to `bind`).
LAZY_MODULES = {
    "manuscript_guard.gates": ("gates/__init__.py", "_HOMES"),
    "manuscript_guard.build": ("build/__init__.py", "_HOMES"),
    "manuscript_guard.cli": ("cli.py", None),
    "manuscript_guard.running": ("running.py", None),
}


def _declared(tree: ast.Module) -> dict[str, tuple[str, ...]]:
    """What the module imports under `if TYPE_CHECKING:`, a module to its names."""
    found: dict[str, list[str]] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "TYPE_CHECKING"
        ):
            for statement in node.body:
                assert isinstance(statement, ast.ImportFrom) and statement.module
                found.setdefault(statement.module, []).extend(a.name for a in statement.names)
    return {module: tuple(names) for module, names in found.items()}


def _table(tree: ast.Module, name: str | None) -> dict[str, tuple[str, ...]]:
    """The table the imports are made from: an assignment to `name`, or `bind`'s argument."""
    for node in ast.walk(tree):
        if name is None:
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "bind"
            ):
                return ast.literal_eval(node.args[1])
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
            and node.value is not None
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"no table {name or 'bind(...)'}")


def _tables(module: str) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    path, name = LAZY_MODULES[module]
    tree = ast.parse((SRC / path).read_text(encoding="utf-8"))
    return _declared(tree), _table(tree, name)


@pytest.mark.parametrize("module", sorted(LAZY_MODULES))
def test_the_table_names_what_type_checking_imports(module: str) -> None:
    declared, table = _tables(module)
    assert table, module
    assert {m: sorted(n) for m, n in declared.items()} == {m: sorted(n) for m, n in table.items()}


@pytest.mark.parametrize("module", sorted(LAZY_MODULES))
def test_every_lazy_name_is_the_object_its_home_has(module: str) -> None:
    _, table = _tables(module)
    holder = importlib.import_module(module)
    for home, names in table.items():
        for name in names:
            got = getattr(holder, name)
            if isinstance(got, _lazy.Lazy):
                got = got._load()
            assert got is getattr(importlib.import_module(home), name), (home, name)


def test_a_package_name_that_is_also_a_submodule_stays_the_function() -> None:
    # `build.assemble` is a submodule and a function. Put off, the function would be lost to
    # the module the first time anything imported the submodule.
    from manuscript_guard.build import assemble
    from manuscript_guard.build.assemble import assemble as real

    assert assemble is real


def test_a_package_refuses_a_name_it_does_not_have() -> None:
    import manuscript_guard.gates as gates

    with pytest.raises(AttributeError, match="check_nothing_at_all"):
        gates.check_nothing_at_all  # noqa: B018
    with pytest.raises(ImportError):
        exec("from manuscript_guard.gates import check_nothing_at_all", {})


def test_a_stand_in_is_replaced_at_its_first_call() -> None:
    namespace: dict[str, object] = {}
    _lazy.bind(namespace, {"json": ("dumps",)})
    stand_in = namespace["dumps"]
    assert isinstance(stand_in, _lazy.Lazy)
    assert stand_in([1]) == "[1]"  # type: ignore[operator]
    import json

    assert namespace["dumps"] is json.dumps


def test_a_stand_in_leaves_a_replaced_name_alone() -> None:
    namespace: dict[str, object] = {}
    _lazy.bind(namespace, {"json": ("dumps",)})
    stand_in = namespace["dumps"]
    namespace["dumps"] = patched = object()
    assert stand_in.__name__ == "dumps"  # type: ignore[attr-defined]
    assert namespace["dumps"] is patched


def _modules_after(code: str) -> set[str]:
    done = subprocess.run(
        [sys.executable, "-c", f"import sys\n{code}\nprint('\\n'.join(sys.modules))"],
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    assert done.returncode == 0, done.stderr
    return set(done.stdout.split())


#: Gates no start of the command line needs: the largest, and one from each way of import.
NOT_AT_START = (
    "manuscript_guard.gates.language",
    "manuscript_guard.gates.review",
    "manuscript_guard.gates.methods",
    "manuscript_guard.gates.currency",
    "manuscript_guard.build.submission",
)


def test_importing_the_command_line_imports_no_gate_it_has_not_called() -> None:
    loaded = _modules_after("import manuscript_guard.cli")
    assert not [name for name in NOT_AT_START if name in loaded]


def test_the_version_is_printed_without_the_gates() -> None:
    loaded = _modules_after(
        "import contextlib, io\n"
        "from manuscript_guard import cli\n"
        "with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(SystemExit):\n"
        "    cli.main(['--version'])"
    )
    assert not [name for name in NOT_AT_START if name in loaded]


@pytest.mark.parametrize("option", ["--help", "--help-all"])
def test_the_help_is_printed_without_the_gates(option: str) -> None:
    loaded = _modules_after(
        "import contextlib, io\n"
        "from manuscript_guard import cli\n"
        "with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(SystemExit):\n"
        f"    cli.main([{option!r}])"
    )
    assert not [name for name in NOT_AT_START if name in loaded]
