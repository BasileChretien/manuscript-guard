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
from manuscript_guard.vault.run import RunRefused, command_for, scripts_to_run
from manuscript_guard.verify import (
    PYTHON_VARIABLE,
    VerifyError,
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


def test_the_environment_is_not_copied_with_the_project(tmp_path: Path) -> None:
    """Hundreds of megabytes, and on Windows paths too long for the scratch folder."""
    body = SAYS_ITS_PYTHON.replace("sys.prefix", 'str(Path(".venv").exists())')
    root = _project(tmp_path, body)
    fragment = root / "results" / "01.json"
    fragment.write_text(json.dumps({"provenance": {"generated_by": "analysis/01.py"},
                                    "values": {"prefix": {"value": "as recorded"}}}),
                        encoding="utf-8")  # fmt: skip
    _venv(root / ".venv")
    assert _prefix(verify(load_project(root)[0])) == "False"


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


def test_a_package_that_is_missing_says_which_python_ran_and_how_to_name_another(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path, "import a_package_nobody_has\n")
    [failed] = to_report(verify(load_project(root)[0])).failures
    assert failed.code == "rerun-failed" and "a_package_nobody_has" in failed.message
    assert sys.executable in failed.hint
    assert "--python" in failed.hint and PYTHON_VARIABLE in failed.hint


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
    _stand_in(root / ".venv")
    sign(root)
    ran = [one.interpreter[2] for one in verify_package(root).result.comparisons]
    assert ran and set(ran) == {sys.executable}
    named = _venv(tmp_path / "mine")
    for one in verify_package(root, python=str(named)).result.comparisons:
        assert one.interpreter[2] == str(named)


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
    assert command_for(script, tmp_path / "s", tmp_path / "w", root)[0] == str(named)
    monkeypatch.setenv(PYTHON_VARIABLE, str(tmp_path / "gone"))
    with pytest.raises(RunRefused, match=f"{PYTHON_VARIABLE} names .*, which is not a program"):
        scripts_to_run(root, ["analysis/01.py"])


def test_another_python_is_asked_its_version(tmp_path: Path) -> None:
    python = _venv(tmp_path / "other")
    assert interpreter_of([str(python)], tmp_path / "01.py") == (
        "Python", ".".join(map(str, sys.version_info[:3])), str(python))  # fmt: skip
