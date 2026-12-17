"""How G12 reads the packages the scripts load and the plan names, in the places no other
test reached.

A mutation run on `gates/software.py` (December 2026) changed these lines and every test
still passed: R calls with brackets, strings or named arguments in them; a notebook's kernel
and its cells; which files count as scripts; a package the emitter recorded; the gate of two
findings. Each test here fails on such a change."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts.values import Value
from manuscript_guard.digests import write_digest
from manuscript_guard.gates.software import (
    PYTHON,
    Load,
    Planned,
    R,
    check_software,
    code_of,
    deviation_names,
    judge_software,
    own_modules,
    planned_packages,
    python_loads,
    r_loads,
    recorded,
    scripts,
)

# ------------------------------------------------------------------------------------ R


@pytest.mark.parametrize(("code", "loaded"), [
    # An argument holding brackets of each kind, a comma inside them, and the package named.
    ('library(lib.loc = paths[1, 2], package = "dplyr")', ["dplyr"]),
    ('library(lib.loc = {a; b}, package = "dplyr")', ["dplyr"]),
    ('library(lib.loc = c(f(a), b), package = "dplyr")', ["dplyr"]),
    # A string or a bare name, where the call takes either.
    ('library("dplyr")', ["dplyr"]),
    ("library(dplyr)", ["dplyr"]),
    ('requireNamespace("dplyr")', ["dplyr"]),
    ("requireNamespace(dplyr)", []),
    ('library("package" = "dplyr")', ["dplyr"]),
    ('library(r"(dplyr)")', ["dplyr"]),
    # What loads nothing: help, a named argument with no value after help, no package.
    ('library(tidyr, help = "tidyr")', []),
    ('library("dplyr", help = )', []),
    ('library(lib.loc = "~/R")', []),
    # An argument of two tokens, and a name R does not allow.
    ("library(dplyr + x)", []),
    ('library("x")', []),
    # A member's call, by `$` and by `@`.
    ("x$library(dplyr)", []),
    ("x@library(dplyr)", []),
    # The package's name computed, or not.
    ("library(dplyr, character.only = FALSE)", ["dplyr"]),
    ("library(dplyr, character.only = F)", ["dplyr"]),
    ("library(dplyr, character.only = TRUE)", []),
    # A namespace call, at the end of the text, and after a number.
    ("x <- dplyr::", ["dplyr"]),
    ("x <- 2pkg::f(1)", []),
    ("library(dplyr)\nx", ["dplyr"]),
    # A raw string closed, and one never closed, with the rest of the text after it.
    ('x <- r"(  )"; library(dplyr); y <- "a"', ["dplyr"]),
    ('x <- r"(never closed\nlibrary(dplyr)', []),
])  # fmt: skip
def test_what_an_r_line_loads(code: str, loaded: list[str]) -> None:
    assert [load.name for load in r_loads(code)] == loaded
    assert all(load.language == R for load in r_loads(code))


# ------------------------------------------------------------------------------- Python


@pytest.mark.parametrize(("code", "loaded"), [
    ('import importlib\nimportlib.import_module("pandas")', ["importlib", "pandas"]),
    ('loader.import_module("pandas")', []),
    ("import importlib\nimportlib.import_module()", ["importlib"]),
    ("import importlib\nimportlib.import_module(5)", ["importlib"]),
    ('import importlib\nimportlib.import_module("")', ["importlib"]),
    ('import importlib\nimportlib.import_module(".sub")', ["importlib"]),
    ('loaders[0]("pandas")', []),
    ("import a.b", ["a"]),
    # A function's import, before the module's own, comes in the order of the lines.
    ("def f():\n    import numpy\nimport pandas\n", ["numpy", "pandas"]),
])  # fmt: skip
def test_what_python_loads(code: str, loaded: list[str]) -> None:
    assert [load.name for load in python_loads(code)] == loaded


def test_python_that_does_not_parse_is_read_by_its_import_lines() -> None:
    """A trailing comma, a dotted module and a capitalised one, each read from the line."""
    code = "import os,\nimport pandas.api as pa\nimport Bio\nx = (\n"
    assert python_loads(code) == [Load("os", PYTHON, 1), Load("pandas", PYTHON, 2),
                                  Load("Bio", PYTHON, 3)]  # fmt: skip


# ---------------------------------------------------------------------------- notebooks


def _notebook(cells: list, **metadata) -> str:
    return json.dumps({"metadata": metadata, "cells": cells})


def _cell(source) -> dict:
    return {"cell_type": "code", "source": source}


@pytest.mark.parametrize(("text", "code"), [
    # The kernel's language comes first, then language_info's, then Python.
    (_notebook([_cell(["library(dplyr)\n", "!ls"])], kernelspec={"language": "R"},
               language_info={"name": "python"}), {R: "library(dplyr)\n!ls"}),
    (_notebook([_cell("library(dplyr)")], language_info={"name": "R"}),
     {R: "library(dplyr)"}),
    # A Python cell as a string, its magics and shell lines left out, and every cell kept.
    (_notebook([_cell("%matplotlib inline\nimport pandas"), _cell(["!pip install x\n",
                                                                   "import numpy"])]),
     {PYTHON: "\nimport pandas\n\nimport numpy"}),
    # A cell whose source is nothing, and cells that are nothing.
    (_notebook([_cell(None), _cell("import os")]), {PYTHON: "\nimport os"}),
    (json.dumps({"metadata": {}, "cells": None}), {PYTHON: ""}),
    # A kernel the check does not read.
    (_notebook([_cell("using DataFrames")], kernelspec={"language": "julia"}), {}),
])  # fmt: skip
def test_the_code_of_a_notebook(text: str, code: dict) -> None:
    assert code_of("analysis/notes.ipynb", text) == code


def test_a_scripts_line_endings_are_read_as_newlines() -> None:
    assert code_of("analysis/a.R", "library(dplyr)\r\nlibrary(tidyr)\rx") == {
        R: "library(dplyr)\nlibrary(tidyr)\nx"}


# ------------------------------------------------------------------ which files are scripts


def test_hidden_files_and_installed_libraries_are_not_scripts(tmp_path: Path) -> None:
    """With no analysis folder, the figures' scripts are read; a hidden file and a library's
    folder are not, and a folder of the project's own is."""
    figures = tmp_path / "figures"
    for relative in (".hidden.R", "renv/library.R", "own/plot.R", "a.R", "b.R", "notes.txt"):
        (figures / relative).parent.mkdir(parents=True, exist_ok=True)
        (figures / relative).write_text("library(dplyr)\n", encoding="utf-8")
    found = scripts(SimpleNamespace(root=tmp_path))
    assert sorted(found) == ["figures/a.R", "figures/b.R", "figures/own/plot.R"]


def test_a_script_is_read_past_its_byte_order_mark_and_bytes_that_are_not_utf8(
    tmp_path: Path,
) -> None:
    analysis = tmp_path / "analysis"
    analysis.mkdir()
    (analysis / "a.R").write_bytes(b"\xef\xbb\xbflibrary(dplyr)\n")
    (analysis / "b.R").write_bytes(b"# \xff\nlibrary(tidyr)\n")
    found = scripts(SimpleNamespace(root=tmp_path))
    assert found == {"analysis/a.R": "library(dplyr)\n",
                     "analysis/b.R": "# \ufffd\nlibrary(tidyr)\n"}  # fmt: skip


def _first_call_fails(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The first call of Path.<name> raises OSError, whichever path it is for."""
    real, calls = getattr(Path, name), []

    def failing(self, *args, **kwargs):
        calls.append(self)
        if len(calls) == 1:
            raise OSError("unreadable")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, name, failing)


def test_a_script_that_cannot_be_read_leaves_the_others_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysis = tmp_path / "analysis"
    analysis.mkdir()
    for name in ("a.R", "b.R", "c.R"):
        (analysis / name).write_text("library(dplyr)\n", encoding="utf-8")
    _first_call_fails(monkeypatch, "read_bytes")
    assert len(scripts(SimpleNamespace(root=tmp_path))) == 2


def test_a_folder_that_cannot_be_listed_leaves_the_others_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each of the three folders listed holds one module, and no folder holding one: the
    project's, and those of two scripts a level down."""
    for folder, module in (("analysis/x", "one"), ("figures/y", "two"), (".", "three")):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / folder / f"{module}.py").write_text("", encoding="utf-8")
    _first_call_fails(monkeypatch, "iterdir")
    found = own_modules(tmp_path, ["analysis/x/a.py", "figures/y/b.py"])
    assert len(found) == 2 and found <= {"one", "two", "three"}


def test_the_projects_own_modules_are_its_python_files_and_packages(tmp_path: Path) -> None:
    (tmp_path / "helpers.py").write_text("", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "x.py").write_text("", encoding="utf-8")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "y.py").write_text("", encoding="utf-8")
    assert own_modules(tmp_path, []) == frozenset({"helpers", "tools"})


# ------------------------------------------------------------------------------ the plan


def test_an_item_ends_at_a_blank_line_and_keeps_a_name_that_opens_with_x() -> None:
    plan = ("# Analysis plan\n\n## Software\n\n- `XML` 3.99\n- `dplyr`\n\n"
            "Figures use `ggplot2`.\n")
    assert planned_packages(plan) == [Planned(("XML",), 5, True), Planned(("dplyr",), 6, True)]


@pytest.mark.parametrize("plan", [
    # A heading underlined, its lines ended by CR LF.
    "# Plan\r\n\r\nDeviations from the plan\r\n------------------------\r\n\r\n"
    "- `brms` added\r\n",
    # Lines ended by CR alone.
    "# Plan\r\r## Deviations from the plan\r\r- `brms` added\r",
])  # fmt: skip
def test_the_deviations_are_read_whatever_ends_the_plans_lines(plan: str) -> None:
    assert deviation_names(plan) == {"brms"}


@pytest.mark.parametrize("plan", [
    "# Analysis plan\r\n\r\nSoftware\r\n--------\r\n\r\n- `dplyr` 1.1\r\n",
    "# Analysis plan\r\rSoftware\r--------\r\r- `dplyr` 1.1\r",
])  # fmt: skip
def test_the_software_section_is_read_whatever_ends_the_plans_lines(plan: str) -> None:
    assert planned_packages(plan) == [Planned(("dplyr",), 6, True)]


def test_a_software_heading_under_the_software_section_is_read_once() -> None:
    plan = "# Analysis plan\n\n## Software\n\n### R packages\n\n- `dplyr` 1.1\n"
    assert planned_packages(plan) == [Planned(("dplyr",), 7, True)]


def test_a_heading_after_the_packages_not_used_is_used_again() -> None:
    plan = ("# Analysis plan\n\n## Software\n\n### Considered and not used\n\n- `brms` 2.0\n\n"
            "### Modelling\n\n- `lme4` 1.1\n")
    assert planned_packages(plan) == [Planned(("brms",), 7, False), Planned(("lme4",), 11, True)]


def test_a_heading_under_the_packages_not_used_is_not_used_too() -> None:
    plan = ("# Analysis plan\n\n## Software\n\n- `dplyr` 1.1: reads the cases\n\n"
            "### Considered and not used\n\n#### Modelling\n\n- `brms` 2.0: too slow\n")
    assert planned_packages(plan) == [Planned(("dplyr",), 5, True),
                                      Planned(("brms",), 11, False)]  # fmt: skip


@pytest.mark.parametrize("lead", ["", "\n"])
def test_an_item_ends_at_a_heading_straight_after_a_fenced_listing(lead: str) -> None:
    # The heading needs no blank line before it after a fence, so nothing but the heading
    # ends the item, and the next section's names are not the plan's, wherever it starts.
    plan = (lead + "# Analysis plan\n\n## Software\n\n- `dplyr` for the joins\n"
            "```r\nlibrary(dplyr)\n```\n## Why `ggplot2` was left out\n\n- `lattice`\n")
    assert planned_packages(plan) == [Planned(("dplyr",), 5 + len(lead), True)]


def test_the_last_line_of_a_plan_with_no_line_break_after_it_is_read() -> None:
    plan = "# Analysis plan\n\n## Software\n\n- `dplyr` for the joins"
    assert planned_packages(plan) == [Planned(("dplyr",), 5, True)]


# ---------------------------------------------------------------------- what G12 says


def test_the_two_findings_of_the_software_section_are_g12s(tmp_path: Path) -> None:
    plan = "# Analysis plan\n\n## Software\n\n- `vigicaen` 0.15: reads the cases\n"
    read = {"analysis/a.R": "library(dplyr)\n"}
    found = judge_software(tmp_path, plan, read, [], frozenset(), "drafting").findings
    assert [(f.gate, f.code) for f in found] == [("G12", "planned-package-unloaded"),
                                                 ("G12", "plan-package-unnamed")]  # fmt: skip
    unloaded, unnamed = found
    assert unloaded.message == ("the plan's Software section names vigicaen, and no script in "
                                "analysis/ or figures/ loads it")
    assert unloaded.hint == (
        "load it in the script that does the step it was chosen for; or, if the analysis does "
        "not use it, say why under Deviations from the plan, naming it in backticks, "
        "`vigicaen`. A package scripts import by another name takes that name in its item too: "
        "`scikit-learn`, `sklearn`")
    assert unnamed.message == ("analysis/a.R loads dplyr, and the plan's Software section does "
                               "not name it")
    assert unnamed.hint == (
        "give it an item in the plan's Software section that opens with `dplyr`: its version, "
        "which of its functions does which step, and why it was chosen over what was "
        "considered; if it was taken up after the plan was agreed, say so under Deviations "
        "from the plan, naming it in backticks")


def test_a_package_considered_and_not_used_that_a_script_loads_is_said_so(
    tmp_path: Path,
) -> None:
    plan = ("# Analysis plan\n\n## Software\n\n### Considered and not used\n\n"
            "- `brms` 2.0: too slow\n")
    read = {"analysis/a.R": "library(brms)\n"}
    [found] = judge_software(tmp_path, plan, read, [], frozenset(), "drafting").findings
    assert found.message == ("analysis/a.R loads brms, and the plan's Software section lists it "
                             "among those considered and not used")


@pytest.mark.parametrize(("plan", "read", "emitted"), [
    # The emitter records data.table as software.data_table.
    ("- `data.table` 1.15: reads the cases\n", {"analysis/a.R": "x <- 1\n"}, ["data_table"]),
    # A module of the standard library, and the emitter, which no item needs but may name.
    ("- `json`: reads the settings\n- `manuscript_guard` 0.1: publishes the results\n",
     {"analysis/a.py": "import json\nimport manuscript_guard\n"}, []),
])  # fmt: skip
def test_an_item_is_loaded_by_any_spelling_of_its_name_and_by_any_load(
    tmp_path: Path, plan: str, read: dict, emitted: list,
) -> None:
    text = "# Analysis plan\n\n## Software\n\n" + plan
    found = judge_software(tmp_path, text, read, emitted, frozenset(), "drafting").findings
    assert found == ()


def test_a_package_recorded_by_the_emitter_is_read_back() -> None:
    def value(key: str, role: str) -> Value:
        return Value(key, "1.0", "1.0", "emitted", role=role)

    results = SimpleNamespace(values={key: value(key, role) for key, role in (
        ("software.pandas", "software"), ("software.other", "parameter"),
        ("other.key", "software"))})  # fmt: skip
    assert recorded(results) == ["pandas"]
    assert recorded(None) == []


def test_a_package_the_emitter_recorded_is_loaded_for_the_plan(project: Path) -> None:
    """An item no script loads is stood down by the emitter's record of its version."""
    plan = project / "design" / "plan.md"
    text = plan.read_text(encoding="utf-8")
    item = "- `matplotlib`:"
    plan.write_text(text.replace(item, "- `vigicaen` 0.15.6: reads the cases\n" + item),
                    encoding="utf-8")  # fmt: skip
    fragment = project / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    python = document["values"]["software.python"]
    document["values"]["software.vigicaen"] = {**python, "value": "0.15.6",
                                               "display": "0.15.6"}  # fmt: skip
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    loaded, _report = load_project(project)
    _namespace, results, _literature, _loaded = load_namespace(loaded)
    found = check_software(loaded, results, "drafting").findings
    assert "planned-package-unloaded" not in {f.code for f in found}
    del document["values"]["software.vigicaen"]
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    _namespace, results, _literature, _loaded = load_namespace(loaded)
    assert "planned-package-unloaded" in {
        f.code for f in check_software(loaded, results, "drafting").findings}
