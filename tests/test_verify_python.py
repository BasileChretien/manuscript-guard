"""Which Python `verify` runs a Python analysis with: the one named, else the project's own
`.venv`, else manuscript-guard's (Basile, 2026-12-24). In the desktop app, and after a pipx
install, manuscript-guard's own has none of the packages an analysis uses."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.harvest import Entry, HarvestError, append_entry, make_receipt
from manuscript_guard.vault.run import RunRefused, command_for, programs_of, scripts_to_run
from manuscript_guard.verify import (
    PYTHON_VARIABLE,
    VerifyError,
    _within,
    interpreter_of,
    project_python,
    runner_for,
    to_report,
    verify,
)

#: A script that writes, as its results, which Python ran it.
SAYS_ITS_PYTHON = textwrap.dedent("""
    import json, sys
    from pathlib import Path
    Path("results/01.json").write_text(json.dumps({
        "provenance": {"generated_by": "analysis/01.py"},
        "values": {"prefix": {"value": sys.prefix}},
    }), encoding="utf-8")
""")


@pytest.fixture(autouse=True)
def _no_python_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PYTHON_VARIABLE, raising=False)


def _project(folder: Path, body: str = SAYS_ITS_PYTHON) -> Path:
    from test_verify import _bare

    return _bare(folder, "analysis/01.py", body)


def _venv(folder: Path) -> Path:
    """A virtual environment at `folder`, and its Python."""
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(folder)], check=True,
                   timeout=300)  # fmt: skip
    return folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _stand_in(folder: Path) -> Path:
    """What only looks like a virtual environment: enough for what is chosen, not run."""
    python = folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    python.chmod(0o755)
    (folder / "pyvenv.cfg").write_text("home = nowhere\n", encoding="utf-8")
    return python


def _prefix(result) -> str:
    """The `sys.prefix` of the Python that ran the script."""
    [comparison] = result.comparisons
    assert comparison.ran, comparison.error
    [(_key, _was, (now, _unit))] = comparison.differed
    return str(now)


def test_the_project_s_own_environment_runs_its_analysis(tmp_path: Path) -> None:
    root = _project(tmp_path)
    fragment = root / "results" / "01.json"
    fragment.write_text(json.dumps({"provenance": {"generated_by": "analysis/01.py"},
                                    "values": {"prefix": {"value": "as recorded"}}}),
                        encoding="utf-8")  # fmt: skip
    python = _venv(root / ".venv")
    result = verify(load_project(root)[0])
    # Where it stands, and not a copy of it in the scratch folder the script runs in.
    assert Path(_prefix(result)).resolve() == (root / ".venv").resolve()
    language, version, program = result.comparisons[0].interpreter
    assert (language, program) == ("Python", str(python))
    assert version == ".".join(map(str, sys.version_info[:3]))


def test_a_script_still_finds_the_environment_by_a_relative_path(tmp_path: Path) -> None:
    """As before `verify` ran it: an R script may name it to reticulate, and a Python one start
    its Python. Leaving it out of the copy broke both (round 1 of #1260)."""
    body = SAYS_ITS_PYTHON.replace("sys.prefix", 'str(Path(".venv/pyvenv.cfg").exists())')
    root = _project(tmp_path, body)
    fragment = root / "results" / "01.json"
    fragment.write_text(json.dumps({"provenance": {"generated_by": "analysis/01.py"},
                                    "values": {"prefix": {"value": "as recorded"}}}),
                        encoding="utf-8")  # fmt: skip
    _venv(root / ".venv")
    assert _prefix(verify(load_project(root)[0])) == "True"
    assert _prefix(verify(load_project(root)[0], python=sys.executable)) == "True"


def test_the_python_named_comes_first_the_flag_over_the_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "analysis" / "01.py"
    own = _stand_in(tmp_path / ".venv")
    by_variable = _stand_in(tmp_path / "one")
    by_flag = _stand_in(tmp_path / "two")
    assert runner_for(script)[0] == sys.executable
    assert runner_for(script, root=tmp_path)[0] == str(own)
    monkeypatch.setenv(PYTHON_VARIABLE, str(by_variable))
    assert runner_for(script, root=tmp_path)[0] == str(by_variable)
    assert runner_for(script, root=tmp_path, python=str(by_flag))[0] == str(by_flag)
    # An R script is run with R whatever names a Python.
    assert runner_for(tmp_path / "01.R", rscript=sys.executable, python=str(by_flag))[0] == (
        os.path.abspath(sys.executable))  # fmt: skip


@pytest.mark.parametrize("what", ["no .venv", "a folder of that name", "made on another system"])
def test_with_no_environment_of_its_own_to_run_it_is_manuscript_guard_s_python(
    tmp_path: Path, what: str
) -> None:
    if what == "a folder of that name":
        (tmp_path / ".venv" / "notes").mkdir(parents=True)
    if what == "made on another system":
        other = tmp_path / ".venv" / ("bin" if sys.platform == "win32" else "Scripts")
        other.mkdir(parents=True)
        (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = nowhere\n", encoding="utf-8")
    assert project_python(tmp_path) is None
    assert runner_for(tmp_path / "01.py", root=tmp_path)[0] == sys.executable


def test_a_python_named_that_is_no_program_stops_the_run_before_any_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _project(tmp_path, "from pathlib import Path\nPath(r'%s').touch()\n"
                    % (tmp_path / "ran"))  # fmt: skip
    absent = str(tmp_path / "gone" / "python.exe")
    with pytest.raises(VerifyError, match="--python names .*, which is not a program"):
        verify(load_project(root)[0], python=absent)
    assert main(["verify", str(root), "--python", absent]) == 2
    assert "--python names" in capsys.readouterr().err
    monkeypatch.setenv(PYTHON_VARIABLE, absent)
    with pytest.raises(VerifyError, match=f"{PYTHON_VARIABLE} names"):
        verify(load_project(root)[0])
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize("body", [
    "import a_package_nobody_has\n",
    "from json import a_name_only_a_later_json_has\n",
    "this is no Python any version reads\n",
])  # fmt: skip
def test_a_script_that_fails_says_which_python_ran_and_how_to_name_another(
    tmp_path: Path, body: str
) -> None:
    root = _project(tmp_path, body)
    [failed] = to_report(verify(load_project(root)[0])).failures
    assert failed.code == "rerun-failed"
    assert sys.executable in failed.hint
    assert "--python" in failed.hint and PYTHON_VARIABLE in failed.hint


def test_a_receipt_that_fails_says_it_too_and_repeats_nothing_printed(tmp_path: Path) -> None:
    from test_verify import _receipted_bare

    root = _receipted_bare(tmp_path, "analysis/02_est.py",
                           "print('a row of the data')\nimport a_package_nobody_has\n")  # fmt: skip
    with pytest.raises(HarvestError) as refused:
        make_receipt(load_project(root)[0], "site-a")
    said = str(refused.value)
    assert sys.executable in said and "--python" in said and PYTHON_VARIABLE in said
    assert "a row of the data" not in said and "a_package_nobody_has" not in said


def test_a_receipt_is_made_with_the_project_s_own_environment(tmp_path: Path) -> None:
    from test_verify import _receipted_bare

    root = _receipted_bare(
        tmp_path, "analysis/02_est.py",
        "import sys\nfrom pathlib import Path\nPath('output').mkdir(exist_ok=True)\n"
        f"Path(r'{tmp_path / 'prefix.txt'}').write_text(sys.prefix)\n"
        "Path('output/est.csv').write_text('group,n\\nDrug,40\\n')\n",
    )  # fmt: skip
    _venv(root / ".venv")
    make_receipt(load_project(root)[0], "site-a")
    ran = Path((tmp_path / "prefix.txt").read_text(encoding="utf-8"))
    assert ran.resolve() == (root / ".venv").resolve()


def test_a_receipt_refuses_a_python_that_is_no_program(tmp_path: Path) -> None:
    root = _project(tmp_path)
    append_entry(root, Entry("est", "output/est.csv", "analysis/01.py", row_key="group",
                             receipt="site-a"))  # fmt: skip
    with pytest.raises(HarvestError, match="--python names .*, which is not a program"):
        make_receipt(load_project(root)[0], "site-a", python=str(tmp_path / "gone"))


def test_a_package_s_own_environment_is_never_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A package comes from somebody else: its scripts run with a Python of this person's."""
    from test_audit_package import sign
    from test_package_alone import _two_scripts

    from manuscript_guard.verify_package import verify_package

    root = _two_scripts(tmp_path)
    own = _stand_in(root / ".venv")
    sign(root)
    ran = [one.interpreter[2] for one in verify_package(root).result.comparisons]
    assert ran and set(ran) == {sys.executable}
    named = _venv(tmp_path / "mine")
    for one in verify_package(root, python=str(named)).result.comparisons:
        assert one.interpreter[2] == str(named)
    # Nor where it is the one named, as a variable set for a person's own projects may name it.
    with pytest.raises(VerifyError, match="is inside the package"):
        verify_package(root, python=str(own))
    monkeypatch.chdir(root)
    monkeypatch.setenv(PYTHON_VARIABLE, str(own.relative_to(root)))
    with pytest.raises(VerifyError, match="not a whole path"):
        verify_package(root)


def test_the_vault_takes_a_python_named_and_no_environment_it_finds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`vault run` lists each script changed since the last run before the data are read, and
    lists nothing of a hidden folder: a `.venv` an agent made would have run unseen."""
    root = _project(tmp_path)
    _stand_in(root / ".venv")
    script = root / "analysis" / "01.py"
    assert scripts_to_run(root, ["analysis/01.py"]) == ["analysis/01.py"]
    assert command_for(script, tmp_path / "s", tmp_path / "w", root)[0] == sys.executable
    named = _stand_in(tmp_path / "mine")
    monkeypatch.setenv(PYTHON_VARIABLE, str(named))
    assert scripts_to_run(root, ["analysis/01.py"]) == ["analysis/01.py"]
    assert command_for(script, tmp_path / "s", tmp_path / "w", root)[0] == str(named)
    assert programs_of(root, ["analysis/01.py"]) == [str(named)]
    monkeypatch.setenv(PYTHON_VARIABLE, str(tmp_path / "gone"))
    with pytest.raises(RunRefused, match=f"{PYTHON_VARIABLE} names .*, which is not a program"):
        scripts_to_run(root, ["analysis/01.py"])


@pytest.mark.parametrize("how", ["whole", "with ..", "relative", "bare"])
def test_the_vault_refuses_a_python_an_agent_could_have_put_in_the_project(
    tmp_path: Path, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Naming the project's own `.venv` is the first thing to try where `vault run` lacks a
    package, and an agent writes there (security reading of #1260)."""
    root = _project(tmp_path)
    own = _stand_in(root / ".venv")
    monkeypatch.chdir(root)
    (tmp_path / "elsewhere").mkdir()
    named, why = {
        "whole": (str(own), "is inside the project"),
        "with ..": (str(tmp_path / "elsewhere" / ".." / own.relative_to(tmp_path)),
                    "is inside the project"),
        "relative": (str(own.relative_to(root)), "not a whole path"),
        "bare": ("python", "not a whole path"),
    }[how]  # fmt: skip
    monkeypatch.setenv(PYTHON_VARIABLE, named)
    with pytest.raises(RunRefused, match=why):
        scripts_to_run(root, ["analysis/01.py"])
    # `verify` runs the person's own project with what they name, as they name it.
    if how != "bare":
        assert Path(runner_for(root / "analysis" / "01.py", root=root)[0]).samefile(own)


def _linked(link: Path, to: Path, *, folder: bool = False) -> Path:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(to, target_is_directory=folder)
    except OSError:
        if not folder or os.name != "nt":
            pytest.skip("this account may make no link")
        import _winapi

        _winapi.CreateJunction(str(to), str(link))
    return link


def test_a_python_is_inside_the_project_wherever_its_path_passes_through_it(
    tmp_path: Path
) -> None:
    root = tmp_path / "Paper"
    mine = _stand_in(tmp_path / "mine")
    own = _stand_in(root / ".venv")
    assert _within(str(own), root) and not _within(str(mine), root)
    # The project by a link to it, a folder of it by one, and one whose name begins as its own.
    linked = _linked(tmp_path / "linked", root, folder=True)
    assert _within(str(linked / own.relative_to(root)), root)
    assert _within(str(own), linked)
    inner = _linked(tmp_path / "inner", root / ".venv", folder=True)
    assert _within(str(inner / own.relative_to(root / ".venv")), root)
    assert not _within(str(_stand_in(tmp_path / "Paper2")), root)
    # Out of the project by a link that who writes in it can change, and by `..`, which nobody can.
    away = _linked(root / "away", tmp_path / "mine", folder=True)
    assert _within(str(away / mine.relative_to(tmp_path / "mine")), root)
    assert not _within(str(root / ".." / mine.relative_to(tmp_path)), root)
    other = tmp_path / "pAPER"
    if other.exists():  # a disk that takes a name in either case
        assert _within(str(other / own.relative_to(root)), root)


def test_a_python_that_leads_out_of_the_project_is_inside_it(tmp_path: Path) -> None:
    """The Python of an environment is a link to the system's, and a link outside the project to
    it opens through the project (round 2 of #1260)."""
    root = tmp_path / "paper"
    own = _linked(root / ".venv" / "bin" / "python", Path(sys.executable))
    assert _within(str(own), root)
    assert _within(str(_linked(tmp_path / "bin" / "py", own)), root)
    assert not _within(str(_linked(tmp_path / "bin" / "other", Path(sys.executable))), root)
    round_ = _linked(tmp_path / "round", tmp_path / "round")
    assert _within(str(round_ / "python"), root)  # opens nothing, so nothing is lost by refusing


def test_another_python_is_asked_its_version(tmp_path: Path) -> None:
    python = _venv(tmp_path / "other")
    assert interpreter_of([str(python)], tmp_path / "01.py") == (
        "Python", ".".join(map(str, sys.version_info[:3])), str(python))  # fmt: skip
