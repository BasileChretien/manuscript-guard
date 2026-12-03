"""A package that runs from itself alone: the code its scripts load goes in with them, what
stays out is said, and `verify --package` runs the analysis from the package and nothing else.

Found on 2026-12-01 in a copy of the example whose analysis imported `lib/helpers.py` through
`sys.path`: `verify` in the project reproduced 70 of 70 values, `package` left the helper out
without a word, and in the package the script stopped on ModuleNotFoundError. Basile chose on
2026-12-02 that a helper git tracks goes in, that one still left out refuses the package, that
the run is `verify --package`, and that a release says whether it was made without requiring it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from test_package import EMIT_R, MIT, RSCRIPT, _git, built, contents, ready, with_package

from manuscript_guard.cli import main

GIT = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
SCRIPT = Path("analysis") / "01_disproportionality.py"
#: The probe's lines, after the emitter's import: the helper's folder on sys.path, by a path
#: from the script's own, and a function of it that the analysis calls.
PROBE = (
    "from manuscript_guard.emit import Emitter\n\nimport sys\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parent.parent / \"lib\"))\n"
    "from helpers import log_se  # noqa: E402\n"
)
HELPER = ("Z = 1.96\n\n\ndef log_se(a, b, c, d):\n"
          "    return (1 / a + 1 / b + 1 / c + 1 / d) ** 0.5\n")


def _probe(root: Path) -> Path:
    """The example with its analysis importing `lib/helpers.py`, and run again."""
    script = root / SCRIPT
    text = script.read_text(encoding="utf-8")
    assert "from manuscript_guard.emit import Emitter\n" in text
    script.write_text(text.replace("from manuscript_guard.emit import Emitter\n", PROBE, 1),
                      encoding="utf-8")  # fmt: skip
    (root / "lib").mkdir()
    (root / "lib" / "helpers.py").write_text(HELPER, encoding="utf-8")
    ran = subprocess.run([sys.executable, str(SCRIPT)], cwd=root, capture_output=True,
                         text=True)  # fmt: skip
    assert ran.returncode == 0, ran.stderr
    return ready(root)


def _codes(root: Path) -> dict[str, str]:
    """What the plan says, by code and severity."""
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.deposit import plan_package

    loaded, _ = load_project(root)
    _namespace, results, _literature, _ = load_namespace(loaded)
    found: dict[str, str] = {}
    for finding in plan_package(loaded, results).report.findings:
        found.setdefault(finding.code, finding.severity)
    return found


def _messages(root: Path, code: str) -> list[str]:
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.deposit import plan_package

    loaded, _ = load_project(root)
    _namespace, results, _literature, _ = load_namespace(loaded)
    return [f.message for f in plan_package(loaded, results).report.findings if f.code == code]


# ---------------------------------------------------------------------- the probe


def test_the_probe_s_helper_is_packaged_and_the_package_runs_alone(project: Path, capsys) -> None:
    """The finding itself: before this, the package held no `lib/helpers.py`, and its run
    stopped on ModuleNotFoundError with 0 values reproduced."""
    _probe(project)
    assert main(["package", str(project)]) == 0, capsys.readouterr().out
    folder = built(project)
    assert "lib/helpers.py" in contents(folder)
    readme = (folder / "README.md").read_text(encoding="utf-8")
    assert "| `lib/` | code the scripts load |" in readme
    from manuscript_guard.verify_package import verify_package

    run = verify_package(folder.with_suffix(".zip"))
    assert run.result.ok and not run.result.skipped
    assert run.reproduced == run.values > 10


def test_verify_package_says_what_the_old_package_could_not_do(project: Path, capsys) -> None:
    """The package as it was written before, the helper taken out of it and its manifest
    written again: `verify --package` runs it and says the script failed, where `verify` in
    the project reproduces every value."""
    from manuscript_guard.verify import verify
    from manuscript_guard.verify_package import verify_package

    _probe(project)
    assert main(["package", str(project)]) == 0
    folder = built(project)
    (folder / "lib" / "helpers.py").unlink()
    _manifest_again(folder)
    run = verify_package(folder)
    (failed,) = run.result.comparisons
    assert not failed.ran and "No module named 'helpers'" in str(failed.error)
    from manuscript_guard.contracts import load_project

    assert verify(load_project(project)[0]).ok


def _manifest_again(folder: Path) -> None:
    """MANIFEST.yaml and SHA256SUMS written again over what the folder holds now."""
    import hashlib

    import yaml

    manifest = folder / "MANIFEST.yaml"
    document = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                   if p.is_file() and p.name not in ("MANIFEST.yaml", "SHA256SUMS"))  # fmt: skip
    document["files"] = [{"file": name, "bytes": (folder / name).stat().st_size,
                          "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest()}
                         for name in files]  # fmt: skip
    manifest.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    names = [*files, "MANIFEST.yaml"]
    (folder / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in sorted(names)),
        encoding="utf-8")  # fmt: skip


# ---------------------------------------------------------- reading Python


def _tree(tmp_path: Path, files: dict[str, str]):
    from manuscript_guard.deposit.code_loads import Reading
    from manuscript_guard.deposit.code_places import Tree

    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return Reading(Tree(tmp_path))


def _found(reading, script: str) -> set[str]:
    return {found.path for found in reading.read(script).found}


def test_python_imports_are_found_where_python_looks(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.py": (
            "import sys, os\nfrom pathlib import Path\n"
            "ROOT = Path(__file__).resolve().parents[1]\n"
            "sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', "
            "'lib'))\nsys.path.insert(0, str(ROOT / 'tools'))\n"
            "import helpers\nfrom shared import fit\nimport pkg.models as m\nimport sibling\n"
            "def later():\n    import late\n"),
        "analysis/sibling.py": "", "lib/helpers.py": "", "tools/shared/__init__.py": "",
        "tools/shared/fit.py": "", "pkg/__init__.py": "", "pkg/models.py": "",
        "lib/late.py": "",
    })  # fmt: skip
    assert _found(reading, "analysis/a.py") == {
        "analysis/sibling.py", "lib/helpers.py", "tools/shared/__init__.py",
        "tools/shared/fit.py", "pkg/__init__.py", "pkg/models.py", "lib/late.py"}  # fmt: skip


def test_a_name_python_has_itself_is_not_looked_for_at_the_root(tmp_path: Path) -> None:
    """`import statistics` is the standard library's, whatever the project's root holds; a
    file of that name beside the script stands for it, as Python takes it."""
    reading = _tree(tmp_path, {"analysis/a.py": "import statistics\nimport json\n",
                               "statistics.py": "", "analysis/json.py": ""})  # fmt: skip
    assert _found(reading, "analysis/a.py") == {"analysis/json.py"}


def test_a_relative_import_in_a_helper_and_a_file_run_by_its_path(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.py": ("import runpy\nimport importlib.util as u\n"
                          "runpy.run_path('lib/setup.py')\n"
                          "u.spec_from_file_location('m', 'lib/m.py')\n"
                          "exec(open('lib/x.py').read())\n"),
        "lib/setup.py": "", "lib/m.py": "", "lib/x.py": "",
        "pkg/__init__.py": "from . import part\nfrom .sub import deep\n",
        "pkg/part.py": "", "pkg/sub/__init__.py": "", "pkg/sub/deep.py": "",
    })  # fmt: skip
    assert _found(reading, "analysis/a.py") == {"lib/setup.py", "lib/m.py", "lib/x.py"}
    assert _found(reading, "pkg/__init__.py") == {"pkg/part.py", "pkg/sub/__init__.py",
                                                  "pkg/sub/deep.py"}  # fmt: skip


def test_an_import_the_code_can_do_without_is_optional(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.py": ("try:\n    import fast\nexcept ImportError:\n    fast = None\n"
                          "import plain\n"),
        "analysis/fast.py": "", "analysis/plain.py": ""})  # fmt: skip
    by = {found.path: found.optional for found in reading.read("analysis/a.py").found}
    assert by == {"analysis/fast.py": True, "analysis/plain.py": False}


def test_a_python_path_the_code_computes_is_said_unread_not_guessed(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.py": ("import sys, importlib\nsys.path.insert(0, sys.argv[1])\n"
                          "name = input()\nimportlib.import_module(name)\n"
                          "exec(compile(code, 'x', 'exec'))\n"),
        "lib/helpers.py": ""})  # fmt: skip
    loaded = reading.read("analysis/a.py")
    assert not loaded.found
    said = " ".join(one.said for one in loaded.unread)
    assert "a folder the code computes" in said
    assert "import_module() of a name the code computes" in said
    assert "exec() of code it computes" in said


def test_a_python_path_outside_the_project_is_said(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {"analysis/a.py": ("import sys\nsys.path.append('/opt/shared')\n"
                                                 "sys.path.append('../elsewhere')\n")})
    said = [one.said for one in reading.read("analysis/a.py").outside]
    assert any("/opt/shared, which is outside the project" in one for one in said)
    assert any("../elsewhere, which is outside the project" in one for one in said)


# ------------------------------------------------------------------- reading R


def test_r_sources_are_found_from_the_root_and_from_the_script(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.R": (
            'source("R/clean.R")\nsys.source(file.path("R", "fit.R"), envir = e)\n'
            'source(here::here("R", "plot.R"))\nDIR <- "R"\nsource(file.path(DIR, "x.R"))\n'
            'base::source("../R/up.R")\nreticulate::source_python("lib/py.py")\n'
            'box::use(./mods/util, alias = ../R/boxed[f])\nbox::use(dplyr[filter])\n'
            'obj$source("not/this.R")\n# source("commented.R")\n'
        ),
        "R/clean.R": "", "R/fit.R": "", "R/plot.R": "", "R/x.R": "", "R/up.R": "",
        "lib/py.py": "", "analysis/mods/util.R": "", "R/boxed.r": "", "commented.R": "",
        "not/this.R": "",
    })  # fmt: skip
    assert _found(reading, "analysis/a.R") == {
        "R/clean.R", "R/fit.R", "R/plot.R", "R/x.R", "R/up.R", "lib/py.py",
        "analysis/mods/util.R", "R/boxed.r"}  # fmt: skip


def test_the_files_of_a_folder_a_script_sources_are_found_and_optional(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.R": ('invisible(lapply(list.files("R", full.names = TRUE), source))\n'
                         'for (f in c("lib/a.R", "lib/b.R")) source(f)\n'),
        "R/one.R": "", "R/two.r": "", "R/deeper/three.R": "", "lib/a.R": "", "lib/b.R": "",
    })  # fmt: skip
    loaded = reading.read("analysis/a.R")
    by = {found.path: found.optional for found in loaded.found}
    assert by == {"R/one.R": True, "R/two.r": True, "lib/a.R": False, "lib/b.R": False}


def test_an_r_path_the_code_computes_is_said_unread_not_guessed(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/a.R": ('f <- function(where) source(file.path(where, "x.R"))\n'
                         'lapply(files, source)\nDIR <- "a"\nDIR <- "b"\n'
                         'source(file.path(DIR, "x.R"))\nsource(commandArgs(TRUE)[1])\n'),
        "a/x.R": "", "b/x.R": ""})  # fmt: skip
    loaded = reading.read("analysis/a.R")
    assert not loaded.found
    assert len(loaded.unread) == 4, loaded.unread


def test_an_r_path_of_this_computer_is_said(tmp_path: Path) -> None:
    inside = (tmp_path / "R" / "own.R").as_posix()
    reading = _tree(tmp_path, {"analysis/a.R": (f'source("C:/Users/someone/lib.R")\n'
                                                f'source("{inside}")\n'),
                               "R/own.R": ""})  # fmt: skip
    loaded = reading.read("analysis/a.R")
    assert {found.path for found in loaded.found} == {"R/own.R"}
    said = " ".join(one.said for one in loaded.outside)
    assert "C:/Users/someone/lib.R, which is outside the project" in said
    assert "a path only this computer has" in said


def test_an_r_markdown_file_looks_from_its_own_folder_first(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "analysis/report.Rmd": '```{r}\nsource("helpers.R")\n```\n\n```\nsource("shown.R")\n```\n',
        "analysis/helpers.R": "", "helpers.R": "", "shown.R": ""})  # fmt: skip
    assert _found(reading, "analysis/report.Rmd") == {"analysis/helpers.R"}


def test_the_project_s_own_r_package_is_its_source(tmp_path: Path) -> None:
    reading = _tree(tmp_path, {
        "DESCRIPTION": "Package: mycompendium\nVersion: 0.1\n", "NAMESPACE": "",
        "R/fit.R": "", "src/fast.cpp": "",
        "analysis/a.R": "library(mycompendium)\n", "analysis/b.R": "devtools::load_all()\n"})
    expected = {"DESCRIPTION", "NAMESPACE", "R/fit.R", "src/fast.cpp"}
    assert _found(reading, "analysis/a.R") == expected
    assert _found(reading, "analysis/b.R") == expected


def test_what_the_reading_does_not_follow_is_neither_found_nor_said(tmp_path: Path) -> None:
    """DESIGN.md, Known gaps: a script another program is told to run, an R Markdown child, a
    notebook's `%run`, a Stan model read as data and `sys.path` under another name are not
    read; the run of the package alone finds them."""
    reading = _tree(tmp_path, {
        "analysis/a.py": ("import subprocess, sys\n"
                          "subprocess.run([sys.executable, 'lib/x.py'], check=True)\n"),
        "analysis/e.py": "import sys as s\ns.path.append('lib')\nimport helpers\n",
        "lib/helpers.py": "",
        "analysis/b.R": 'system("Rscript lib/y.R")\nm <- cmdstanr::cmdstan_model("lib/m.stan")\n',
        "analysis/c.Rmd": '```{r child = "lib/part.Rmd"}\n```\n',
        "analysis/d.ipynb": json.dumps({"cells": [{"cell_type": "code",
                                                   "source": ["%run lib/z.py\n"]}]}),
        "lib/x.py": "", "lib/y.R": "", "lib/m.stan": "", "lib/part.Rmd": "", "lib/z.py": "",
    })  # fmt: skip
    for script in ("analysis/a.py", "analysis/b.R", "analysis/c.Rmd", "analysis/d.ipynb",
                   "analysis/e.py"):
        loaded = reading.read(script)
        assert not (loaded.found or loaded.unread or loaded.outside), script


# ------------------------------------------------------------ what the plan does


@GIT
def test_a_helper_git_does_not_track_refuses_the_package(project: Path, capsys) -> None:
    _probe(project)
    _git(project, "init", "-q")
    _git(project, "add", "-A")
    _git(project, "rm", "-q", "--cached", "lib/helpers.py")
    _git(project, "commit", "-q", "-m", "x")
    assert _codes(project)["package-code-left-out"] == "fail"
    (said,) = _messages(project, "package-code-left-out")
    assert said == ("analysis/01_disproportionality.py imports lib/helpers.py, which the "
                    "package leaves out (git does not track it)")  # fmt: skip
    assert main(["package", str(project)]) == 1
    assert not (project / "build" / "package").exists()
    _git(project, "add", "lib/helpers.py")
    assert "package-code-left-out" not in _codes(project)


@GIT
def test_an_optional_helper_left_out_warns(project: Path) -> None:
    script = project / SCRIPT
    script.write_text(script.read_text(encoding="utf-8").replace(
        "from manuscript_guard.emit import Emitter\n",
        "from manuscript_guard.emit import Emitter\n\ntry:\n    import speedups  # noqa: F401\n"
        "except ImportError:\n    speedups = None\n", 1), encoding="utf-8")  # fmt: skip
    (project / "analysis" / "speedups.py").write_text("", encoding="utf-8")
    ready(project)
    _git(project, "init", "-q")
    _git(project, "add", "-A")
    _git(project, "rm", "-q", "--cached", "analysis/speedups.py")
    _git(project, "commit", "-q", "-m", "x")
    assert _codes(project)["package-code-left-out"] == "warn"


def test_a_helper_declared_an_input_and_withheld_is_a_note(project: Path) -> None:
    from test_package import edit_fragment

    _probe(project)

    def change(document: dict) -> None:
        document["provenance"]["inputs"].append({"path": "lib/helpers.py", "sha256": "0" * 64})

    edit_fragment(project, change)
    with_package(project, request="Write to the corresponding author.")
    codes = _codes(project)
    assert codes["package-code-withheld"] == "info"
    assert "package-code-left-out" not in codes


def test_what_cannot_be_read_is_said_and_stops_nothing(project: Path) -> None:
    script = project / SCRIPT
    script.write_text(script.read_text(encoding="utf-8").replace(
        "from manuscript_guard.emit import Emitter\n",
        "from manuscript_guard.emit import Emitter\n\nimport sys\n"
        "sys.path.append(sys.argv[0] + '_lib')\nsys.path.append('/opt/elsewhere')\n", 1),
        encoding="utf-8")  # fmt: skip
    ready(project)
    codes = _codes(project)
    assert codes["package-code-unread"] == "info"
    assert codes["package-code-outside"] == "warn"
    assert main(["package", str(project), "--skip-checks"]) == 0


def test_an_import_found_nowhere_that_a_file_of_the_project_is_named_for_is_said(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A helper reached through PYTHONPATH: the script runs in the project, imports nothing it
    can be seen to look for, and the package run alone does not have the folder."""
    from manuscript_guard.verify_package import verify_package

    script = project / SCRIPT
    script.write_text(script.read_text(encoding="utf-8").replace(
        "from manuscript_guard.emit import Emitter\n",
        "from manuscript_guard.emit import Emitter\n\nfrom helpers import log_se  # noqa\n", 1),
        encoding="utf-8")  # fmt: skip
    (project / "lib").mkdir()
    (project / "lib" / "helpers.py").write_text(HELPER, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(project / "lib"),
                                                        os.environ.get("PYTHONPATH", "")])}
    ran = subprocess.run([sys.executable, str(SCRIPT)], cwd=project, env=env,
                         capture_output=True, text=True)  # fmt: skip
    assert ran.returncode == 0, ran.stderr
    ready(project)
    (said,) = _messages(project, "package-code-unread")
    assert "imports helpers" in said and "lib/helpers.py" in said
    assert main(["package", str(project)]) == 0
    # The project's folder on PYTHONPATH, as it was when the analysis ran: the run of the
    # package alone takes it away.
    monkeypatch.setenv("PYTHONPATH", env["PYTHONPATH"])
    run = verify_package(built(project).with_suffix(".zip"))
    (failed,) = run.result.comparisons
    assert not failed.ran and "helpers" in str(failed.error)


def test_the_script_that_wrote_results_outside_analysis_goes_with_them(tmp_path: Path) -> None:
    root = tmp_path / "paper"
    for sub in ("code", "results", "manuscript"):
        (root / sub).mkdir(parents=True)
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "T"\n'
                                     "english_variant: en-GB\npackage:\n  licence: MIT\n",
                                     encoding="utf-8")  # fmt: skip
    (root / "LICENSE").write_text(MIT, encoding="utf-8")
    (root / "code" / "run.py").write_text("from manuscript_guard.emit import Emitter\n"
                                          "em = Emitter(__file__)\nem.value('n.a', 3)\n"
                                          "em.write()\n", encoding="utf-8")  # fmt: skip
    ran = subprocess.run([sys.executable, "code/run.py"], cwd=root, capture_output=True,
                         text=True)  # fmt: skip
    assert ran.returncode == 0, ran.stderr
    assert main(["package", str(root)]) == 0
    assert "code/run.py" in contents(built(root))


# ------------------------------------------------------------ verify --package


def _two_scripts(tmp_path: Path) -> Path:
    """Two scripts: one reads a synthetic input, the other one declared restricted."""
    root = tmp_path / "paper"
    for sub in ("analysis", "data", "manuscript", "results"):
        (root / sub).mkdir(parents=True)
    (root / "paper.yaml").write_text(
        'schema: manuscript-guard/paper/1\ntitle: "Two"\nenglish_variant: en-GB\n'
        "package:\n  licence: MIT\n  request: Write to the custodian.\n", encoding="utf-8")
    (root / "LICENSE").write_text(MIT, encoding="utf-8")
    (root / "data" / "open.csv").write_text("a\n1\n2\n", encoding="utf-8")
    (root / "data" / "secret.csv").write_text("a\n1\n2\n3\n", encoding="utf-8")
    for name, data, flag in (("01_open.py", "open", "synthetic"),
                             ("02_secret.py", "secret", "restricted")):  # fmt: skip
        (root / "analysis" / name).write_text(
            "from pathlib import Path\nfrom manuscript_guard.emit import Emitter\n"
            "em = Emitter(__file__)\n"
            f"em.add_input('data/{data}.csv', {flag}=True)\n"
            f"rows = Path('data/{data}.csv').read_text().splitlines()[1:]\n"
            f"em.value('n.{data}', len(rows))\nem.write()\n", encoding="utf-8")  # fmt: skip
        ran = subprocess.run([sys.executable, f"analysis/{name}"], cwd=root,
                             capture_output=True, text=True)  # fmt: skip
        assert ran.returncode == 0, ran.stderr
    return root


def test_a_script_whose_input_is_withheld_is_said_not_run_never_failed(tmp_path: Path,
                                                                      capsys) -> None:  # fmt: skip
    root = _two_scripts(tmp_path)
    assert main(["package", str(root)]) == 0
    archive = built(root).with_suffix(".zip")
    capsys.readouterr()
    assert main(["verify", "--package", str(archive)]) == 0
    said = capsys.readouterr().out
    assert "data/secret.csv (declared restricted): analysis/02_secret.py" in said
    assert ("[SKIP] 02_secret.json: analysis/02_secret.py was not run: it reads "
            "data/secret.csv (declared restricted), which the package withholds") in said
    assert "1/1 values reproduced" in said and "[FAIL]" not in said
    record = json.loads((root / "build" / "package-run.json").read_text(encoding="utf-8"))
    assert record["ok"] is True and record["reproduced"] == 1 and record["values"] == 2
    assert [one["fragment"] for one in record["not_run"]] == ["02_secret.json"]


def test_a_package_none_of_whose_scripts_can_run_verifies_nothing(tmp_path: Path,
                                                                 capsys) -> None:  # fmt: skip
    root = _two_scripts(tmp_path)
    (root / "results" / "01_open.json").unlink()
    (root / "results" / "01_open.json.sha256").unlink()
    (root / "analysis" / "01_open.py").unlink()
    assert main(["package", str(root)]) == 0
    assert main(["verify", "--package", str(built(root))]) == 2
    assert "Nothing was re-run" in capsys.readouterr().err


def test_a_package_not_as_its_manifest_lists_it_is_not_run(tmp_path: Path, capsys) -> None:
    root = _two_scripts(tmp_path)
    assert main(["package", str(root)]) == 0
    folder = built(root)
    script = folder / "analysis" / "01_open.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["verify", "--package", str(folder)]) == 2
    assert "not as its own records list it" in capsys.readouterr().err
    assert not (root / "build" / "package-run.json").exists()


def test_verify_package_takes_no_receipt_and_needs_a_package(tmp_path: Path, capsys) -> None:
    assert main(["verify", "--package", str(tmp_path / "none.zip"), "--receipt", "x"]) == 2
    assert main(["verify", "--package", str(tmp_path / "none.zip")]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_a_package_run_from_a_zip_runs_where_no_project_is(tmp_path: Path) -> None:
    """A reader with the .zip and nothing else: nothing is recorded, since no project's build
    folder holds it."""
    from manuscript_guard.verify_package import owner, verify_package

    root = _two_scripts(tmp_path)
    assert main(["package", str(root)]) == 0
    elsewhere = tmp_path / "reader" / "deposit.zip"
    elsewhere.parent.mkdir()
    shutil.copyfile(built(root).with_suffix(".zip"), elsewhere)
    assert owner(elsewhere) is None
    run = verify_package(elsewhere)
    assert run.reproduced == 1 and [name for name, _why in run.result.skipped] == ["02_secret.json"]


def test_the_release_says_the_run_of_the_package_alone(tmp_path: Path) -> None:
    """VERIFICATION.md says the run and whether its files are the release's, and the release
    warns where it was not made, or not of these files, and stops for neither."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.deposit.bundles import _run_alone
    from manuscript_guard.deposit.verification import _package_run_lines, package_run
    from manuscript_guard.verify_package import files_digest, verify_package

    root = _two_scripts(tmp_path)
    loaded, _ = load_project(root)
    assert [f.code for f in _run_alone(loaded, "x")] == ["package-not-run-alone"]
    assert main(["package", str(root)]) == 0
    archive = built(root).with_suffix(".zip")
    assert main(["verify", "--package", str(archive)]) == 0
    files = verify_package(archive).files_sha256
    with zipfile.ZipFile(archive) as opened:
        import yaml

        listed = yaml.safe_load(opened.read(f"{archive.stem}/MANIFEST.yaml"))
    assert files == files_digest({f["file"]: f["sha256"] for f in listed["files"]})
    assert _run_alone(loaded, files) == []
    run = package_run(loaded, files)
    assert run["passed"] and run["files_unchanged_since"] and run["reproduced"] == 1
    lines = "\n".join(_package_run_lines(run))
    assert "1 of 2 values reproduced; it passed." in lines
    assert "- 02_secret.json: analysis/02_secret.py was not run" in lines
    other = _run_alone(loaded, "0" * 64)
    assert other[0].severity == "warn" and "with other files than these" in other[0].message


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_release_of_the_files_run_alone_says_so_and_does_not_warn(project: Path,
                                                                   capsys) -> None:  # fmt: skip
    """The package `package` writes and the release `deposit` stages are one set of files to
    the run: the release made after the run says it, and warns of nothing."""
    ready(project)
    assert main(["deposit", str(project), "--target", "zenodo", "--bundle", "release",
                 "--dry-run"]) == 0  # fmt: skip
    assert "the package was never run alone" in capsys.readouterr().out
    assert main(["package", str(project)]) == 0
    assert main(["verify", "--package", str(built(project).with_suffix(".zip"))]) == 0
    capsys.readouterr()
    assert main(["deposit", str(project), "--target", "zenodo", "--bundle", "release"]) == 0
    assert "run alone" not in capsys.readouterr().out
    staged = project / "build" / "deposit" / "zenodo-release"
    record = json.loads((staged / "VERIFICATION.json").read_text(encoding="utf-8"))
    run = record["package_run"]
    assert run["passed"] and run["files_unchanged_since"] and run["reproduced"] == run["values"]
    markdown = (staged / "VERIFICATION.md").read_text(encoding="utf-8")
    assert "## The last run of the package alone" in markdown


@pytest.mark.skipif(RSCRIPT is None, reason="R is not installed")
def test_an_r_analysis_that_sources_a_helper_runs_from_its_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.verify_package import verify_package

    root = tmp_path / "rpaper"
    for sub in ("analysis", "R", "manuscript", "results"):
        (root / sub).mkdir(parents=True)
    (root / "paper.yaml").write_text('schema: manuscript-guard/paper/1\ntitle: "R"\n'
                                     "english_variant: en-GB\npackage:\n  licence: MIT\n",
                                     encoding="utf-8")  # fmt: skip
    (root / "LICENSE").write_text(MIT, encoding="utf-8")
    (root / "R" / "helpers.R").write_text("twice <- function(x) 2 * x\n", encoding="utf-8")
    (root / "analysis" / "01_r.R").write_text(
        'if (!requireNamespace("jsonlite", quietly = TRUE)) quit(status = 3)\n'
        f'source("{EMIT_R.as_posix()}")\nsource(file.path("R", "helpers.R"))\n'
        'em <- mg_emitter("analysis/01_r.R")\nem$value("n.twice", twice(21))\nem$write()\n',
        encoding="utf-8")  # fmt: skip
    ran = subprocess.run([RSCRIPT, "--vanilla", "analysis/01_r.R"], cwd=root,
                         capture_output=True, text=True)  # fmt: skip
    if ran.returncode == 3:
        pytest.skip("jsonlite is not installed for this R")
    assert ran.returncode == 0, ran.stderr
    codes = _codes(root)
    # The emitter sourced from outside the project, as the tests do: a warning, which stops
    # nothing (DESIGN.md, Known gaps).
    assert codes.get("package-code-outside") == "warn" and "package-code-left-out" not in codes
    assert main(["package", str(root)]) == 0
    assert "R/helpers.R" in contents(built(root))
    monkeypatch.setenv("PATH", os.pathsep.join([str(Path(RSCRIPT).parent),
                                                str(Path(sys.executable).parent),
                                                os.environ.get("PATH", "")]))  # fmt: skip
    run = verify_package(built(root).with_suffix(".zip"))
    assert run.result.ok and run.reproduced == 1
