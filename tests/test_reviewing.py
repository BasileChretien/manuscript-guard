"""The two pages for a person who reviews the code name what the code has.

`docs/reviewing.md` says which files carry the guarantee and why the rest cannot pass a
manuscript; `docs/one-number.md` follows one value of the example from the analysis to the
document. Both name files, functions and tests, as `file::name`, and a page that names a
function since renamed, or a test since removed, sends its reader nowhere. So each reference
is held to the repository here, and so is the one claim of the first page that no other test
held: no gate imports the hooks.
"""

from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PAGES = (REPO / "docs" / "reviewing.md", REPO / "docs" / "one-number.md")

#: `file::name` in backticks, and a file or a folder of the repository on its own.
_NAMED = re.compile(r"`((?:src|tests|plugin|docs|example)/[\w./-]+?)(?:::(\w+))?`")


def references(text: str) -> list[tuple[str, str | None]]:
    """Each file a page names, with the function, class or test it names in it, if any."""
    return [(match.group(1), match.group(2)) for match in _NAMED.finditer(text)]


def defines(source: str, name: str) -> bool:
    """Whether a Python file defines `name`: a function, a method, a class, or a name bound
    at its top level."""
    return name in _defined(source)


@functools.cache
def _defined(source: str) -> frozenset[str]:
    """Every name `defines` finds in a file, read once: a page names the 48,000 lines of
    `tests/test_corruption.py` seven times, and parsing them for each took a minute."""
    tree = ast.parse(source)
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    named = {node.name for node in ast.walk(tree) if isinstance(node, kinds)}
    bound = {
        target.id
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name)
    }
    return frozenset(named | bound)


def missing(text: str, root: Path) -> list[str]:
    """Each reference of a page that leads nowhere under `root`, as it is written."""
    found = []
    for file, name in references(text):
        path = root / file
        if not path.exists():
            found.append(file)
        elif name is not None and not defines(path.read_text(encoding="utf-8"), name):
            found.append(f"{file}::{name}")
    return found


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_every_file_function_and_test_a_page_names_is_there(page: Path) -> None:
    text = page.read_text(encoding="utf-8")
    assert len(references(text)) >= 20, "the page's references are no longer read"
    assert missing(text, REPO) == []


def test_a_reference_that_leads_nowhere_is_reported(tmp_path: Path) -> None:
    """A file that is gone, a function renamed, a test removed: each is told, and a name the
    file has, as a function, a method, a class or a name at its top level, is not."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "one.py").write_text(
        "LIMIT = 3\n\n\nclass Kept:\n    def held(self):\n        return LIMIT\n\n\n"
        "def read():\n    inner = 1\n    return inner\n",
        encoding="utf-8",
    )
    page = (
        "`src/one.py` has `src/one.py::Kept`, `src/one.py::held`, `src/one.py::read` and "
        "`src/one.py::LIMIT`. Not `src/one.py::inner`, `src/one.py::renamed` or `src/two.py`, "
        "nor `src/two.py::read`."
    )
    assert missing(page, tmp_path) == [
        "src/one.py::inner", "src/one.py::renamed", "src/two.py", "src/two.py",
    ]  # fmt: skip


def test_the_two_pages_lead_to_each_other() -> None:
    reviewing, one_number = (page.read_text(encoding="utf-8") for page in PAGES)
    assert "(one-number.md)" in reviewing
    assert "(reviewing.md)" in one_number


def test_no_gate_imports_the_hooks() -> None:
    """A hook refuses or questions what an agent is about to do. It is not asked whether the
    manuscript is clean, and a gate that read one would let an agent tool's event decide."""
    gates = REPO / "src" / "manuscript_guard" / "gates"
    importing = []
    for path in sorted(gates.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or "", *(alias.name for alias in node.names)]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            if any(re.search(r"(^|\.)(hooks|guard)(_\w+)?$", name) for name in names):
                importing.append(path.name)
    assert importing == []
    assert len(list(gates.rglob("*.py"))) >= 90, "the gates are no longer read"
