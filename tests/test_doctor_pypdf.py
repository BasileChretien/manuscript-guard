"""`manuscript-guard doctor` on a pypdf older than 7.2.0, the first that mends a high-severity
flaw: a PDF made to do so uses up the computer's memory (GHSA-vxwm-8m4v-3m2w).

The copy installed is read from its metadata, which each test hands in: nothing here imports
pypdf, runs pip, conda, pixi or uv, or opens a connection.
"""

from __future__ import annotations

import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from test_doctor_conda import _daily, _env, _forge
from test_doctor_versions import Answers, _Dist, _seen

from manuscript_guard import doctor, streams
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.doctor import daily, old_pypdf, planning, probe, say, versions
from manuscript_guard.doctor.planning import Project

PIP_LINE = ("python", "-m", "pip", "install", "--upgrade", "pypdf")
WHY = ("7.1.3 installed; before 7.2.0, a PDF made to do so can make pypdf use up the "
       "computer's memory")  # fmt: skip


def _copy(version: str, kind: str = versions.PIP, **more: str) -> versions.Own:
    return versions.Own(version, kind, "python", **more)


def _machine(tmp_path: Path, copy: versions.Own | None, *, programs=(), **more) -> probe.Machine:
    found = {name: f"/bin/{name}" for name in programs}
    return probe.Machine(system=probe.WINDOWS, which=found.get, run=Answers(),
                         home=tmp_path / "home", exists=lambda path: False,
                         zotero_ping=lambda: False, has_module=lambda name: copy is not None,
                         pypdf=lambda: copy, **more)  # fmt: skip


def _check(tmp_path: Path, copy: versions.Own, **more) -> versions.Version:
    return versions.check(_machine(tmp_path, copy, **more), _seen("pypdf"))["pypdf"]


def _text(machine: probe.Machine) -> str:
    seen = doctor.look(machine)
    found = versions.check(machine, seen)
    planned = doctor.plan(seen, Project(), machine.system, machine.which, found)
    return say.text(seen, Project(), planned, found)


# ---------------------------------------------------------------------------- which are old


@pytest.mark.parametrize("version", ["7.1.0", "7.1.3", "6.21.4", "3.0", "7"])
def test_a_pypdf_before_7_2_0_is_out_of_date_and_says_why(tmp_path, version) -> None:
    found = _check(tmp_path, _copy(version))
    assert (found.state, found.installed) == (versions.OUTDATED, version)
    assert found.said == WHY.replace("7.1.3", version)
    assert versions.update_commands([found]) == (PIP_LINE,)


@pytest.mark.parametrize("version", ["7.2.0", "7.2", "7.10.0", "7.2.1", "10.0.0"])
def test_a_pypdf_from_7_2_0_on_is_not_compared_as_text(tmp_path, version) -> None:
    found = _check(tmp_path, _copy(version))
    assert found.state == versions.CURRENT
    assert versions.update_commands([found]) == ()
    assert "out of date" not in _text(_machine(tmp_path, _copy(version)))


@pytest.mark.parametrize("version", ["", "7.1.0.dev3", "unknown"])
def test_a_version_that_cannot_be_read_is_unknown_and_not_called_old(tmp_path, version) -> None:
    found = _check(tmp_path, _copy(version))
    assert found.state == versions.UNCHECKED and not found.commands
    shown = _text(_machine(tmp_path, _copy(version)))
    assert "Not checked for a newer version: pypdf (" in shown
    assert "whether it is older than 7.2.0" in shown and "out of date" not in shown


def test_a_pypdf_that_is_not_there_reads_as_before(tmp_path) -> None:
    machine = _machine(tmp_path, None)
    seen = doctor.look(machine)
    assert seen["pypdf"] == probe.Seen("pypdf", probe.MISSING, "not importable by this Python")
    assert "pypdf" not in versions.check(machine, seen)


# ---------------------------------------------------------------------------- the report


def test_the_report_gives_the_version_the_reason_and_the_line(tmp_path) -> None:
    shown = _text(_machine(tmp_path, _copy("7.1.3")))
    assert "found    pypdf (a Python package): 7.1.3, importable" in shown
    assert f"           out of date: {WHY}\n" in shown
    assert f"To update what is out of date, run this:\n  {' '.join(PIP_LINE)}\n" in shown


@pytest.fixture
def here(tmp_path, monkeypatch):
    machine = _machine(tmp_path, _copy("7.1.3"))
    monkeypatch.setattr(doctor, "here", lambda: machine)
    monkeypatch.setattr(streams, "_job", False)


def _json(capsys, tmp_path) -> dict:
    main(["doctor", str(tmp_path), "--json"])
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("doctor")).validate(said)
    return said


def test_json_says_it_and_offers_the_update(here, tmp_path, capsys) -> None:
    said = _json(capsys, tmp_path)
    version = next(row for row in said["versions"] if row["key"] == "pypdf")
    assert (version["state"], version["said"]) == ("outdated", WHY)
    assert said["plan"]["updates"] == [list(PIP_LINE)] and said["plan"]["updated"] == ["pypdf"]
    offered = next(row for row in said["plan"]["choices"] if row["key"] == "pypdf")
    assert (offered["does"], offered["actions"]) == ("update", [f"update: {' '.join(PIP_LINE)}"])
    assert "pypdf" not in said["lacking"], "a warning, not something missing"


def test_an_app_is_told_but_not_offered_it(here, tmp_path, capsys, monkeypatch) -> None:
    """The app's pypdf is part of the engine it brings, which its own releases update."""
    monkeypatch.setenv(streams.JOB, "1")
    said = _json(capsys, tmp_path)
    assert next(row for row in said["versions"] if row["key"] == "pypdf")["said"] == WHY
    assert said["plan"]["updates"] == []
    assert "pypdf" not in [row["key"] for row in said["plan"]["choices"]]


# ---------------------------------------------------------------------------- whose copy it is


def test_the_line_is_that_of_what_installed_it(tmp_path) -> None:
    prefix = str(tmp_path / "home" / ".pixi" / "envs" / "papers")
    lines = {
        versions.UV_PIP: ("uv", "pip", "install", "--python", "python", "--upgrade", "pypdf"),
        versions.CONDA: ("/bin/conda", "update", "--prefix", prefix, "-c", "conda-forge", "pypdf"),
        versions.PIXI_GLOBAL: ("pixi", "global", "update", "papers"),
        versions.CONDA_PIP: PIP_LINE,
    }
    for kind, line in lines.items():
        found = _check(tmp_path, _copy("7.1.3", kind, prefix=prefix), programs=("conda", "pixi"))
        assert (found.state, found.said) == (versions.OUTDATED, WHY)
        assert versions.update_commands([found]) == (line,), kind


def test_a_pixi_workspace_s_copy_is_left_at_its_lock_and_the_line_is_said(tmp_path) -> None:
    copy = _copy("7.1.3", versions.PIXI_PROJECT, manifest="/paper/pixi.toml")
    found = _check(tmp_path, copy, programs=("pixi",))
    assert found.state == versions.OUTDATED and versions.update_commands([found]) == ()
    assert found.said == (f"{WHY}. It stays at the lock of the pixi workspace of "
                          "/paper/pixi.toml, and `pixi update pypdf`, run there, updates it")


def test_the_installed_copy_is_read_from_its_metadata(tmp_path, monkeypatch) -> None:
    pypdf_record = "pypdf-7.1.3-pyhd8ed1ab_0.json"
    cases = [
        (tmp_path / "venv", "pip", versions.PIP),
        (tmp_path / "uv", "uv", versions.UV_PIP),
        (_env(tmp_path / "conda", pypdf_record), "", versions.CONDA),
        # conda's record of another package is not one of pypdf's.
        (_env(tmp_path / "pip-in-conda", "manuscript-guard-0.2.553-pyh_0.json",
              "pypdf-extra-1.0-pyh_0.json"), "pip", versions.CONDA_PIP),
    ]  # fmt: skip
    for prefix, installer, kind in cases:
        dist = _Dist("7.1.3", {"INSTALLER": f"{installer}\n"})
        monkeypatch.setattr(metadata, "distribution", {"pypdf": dist}.__getitem__)
        monkeypatch.setattr(sys, "prefix", str(prefix))
        copy = old_pypdf.installed()
        assert (copy.version, copy.kind, copy.python) == ("7.1.3", kind, sys.executable)


@pytest.mark.parametrize("wrong", [metadata.PackageNotFoundError("pypdf"), OSError("locked"),
                                   ValueError("not UTF-8")])  # fmt: skip
def test_metadata_that_is_absent_or_unreadable_gives_no_version(monkeypatch, wrong) -> None:
    def distribution(_name):
        raise wrong

    monkeypatch.setattr(metadata, "distribution", distribution)
    assert old_pypdf.installed().version == ""
    # A METADATA file with no Version line: `importlib.metadata` gives None for it.
    monkeypatch.setattr(metadata, "distribution", lambda _name: _Dist(None, {}))
    assert old_pypdf.installed().version == ""


def test_this_machine_reads_its_own_pypdf_and_does_not_import_it(monkeypatch) -> None:
    monkeypatch.delitem(sys.modules, "pypdf", raising=False)
    machine = probe.here()
    machine.has_module("pypdf")
    assert isinstance(machine.pypdf(), versions.Own)
    assert "pypdf" not in sys.modules


# ---------------------------------------------------------------------------- never unasked


@pytest.mark.parametrize("kind", [versions.PIP, versions.UV_PIP, versions.CONDA,
                                  versions.PIXI_GLOBAL])  # fmt: skip
def test_the_daily_update_leaves_pypdf_for_the_yes_and_says_so(tmp_path, kind) -> None:
    copy = _copy("7.1.3", kind, prefix="/envs/papers")
    engine = _copy("0.2.547", versions.SOURCE)
    report, ran, said = _daily(tmp_path, engine, has_module=lambda name: name == "pypdf",
                               pypdf=lambda: copy)  # fmt: skip
    assert ran == [], "pypdf was updated with no yes"
    assert report["left"] == ["pypdf"] and len(report["skipped"]) == 1
    assert said == [f"not run without your yes: {report['skipped'][0]}"]
    here = tmp_path / "updates"
    here.mkdir()
    (here / daily.REPORT).write_text(json.dumps(report), "utf-8")
    told = daily.notice({daily.FOLDER: str(here)})
    assert "Left for `manuscript-guard doctor --install`, which asks your yes: pypdf (" in told


def test_picked_alone_it_is_the_one_update(tmp_path) -> None:
    machine = _machine(tmp_path, _copy("7.1.3"))
    seen = doctor.look(machine)
    found = versions.check(machine, seen)
    made = planning.plan(seen, Project(), machine.system, machine.which, found, only=("pypdf",))
    assert (made.updates, made.commands) == ((PIP_LINE,), ())


def test_a_command_that_updates_manuscript_guard_too_still_runs_daily(tmp_path) -> None:
    """pixi global updates a whole environment by one command: an old pypdf in it, which waits
    for the yes, does not hold back the daily update of manuscript-guard beside it."""
    prefix = str(tmp_path / "home" / ".pixi" / "envs" / "papers")
    engine = _copy("0.2.553", versions.PIXI_GLOBAL, prefix=prefix)
    copy = _copy("7.1.3", versions.PIXI_GLOBAL, prefix=prefix)
    report, ran, _said = _daily(tmp_path, engine, programs=("pixi",), get=_forge(),
                                has_module=lambda name: name == "pypdf",
                                pypdf=lambda: copy)  # fmt: skip
    assert ran == [["pixi", "global", "update", "papers"]] and report["skipped"] == []


def test_what_another_update_brought_up_to_date_is_not_left_for_the_yes(tmp_path) -> None:
    """Round 1 of the review of #1229: `uv tool upgrade manuscript-guard` upgrades every package
    of its environment, a pypdf installed `--with` it too."""
    ran: list[list[str]] = []

    def run(argv, **_kwargs):
        if list(argv[:3]) != ["uv", "tool", "list"]:
            ran.append(list(argv))
            said = ""
        elif ran:
            said = "" if "--outdated" in argv else "manuscript-guard v0.2.560\n"
        else:
            said = "manuscript-guard v0.2.553" + (
                " [latest: 0.2.560]\n" if "--outdated" in argv else "\n")
        return subprocess.CompletedProcess(argv, 0, stdout=said, stderr="")

    machine = probe.Machine(
        system=probe.WINDOWS, which={"uv": "/bin/uv"}.get, run=run, home=tmp_path / "home",
        exists=lambda path: False, zotero_ping=lambda: False,
        own=lambda: _copy("0.2.560" if ran else "0.2.553", versions.UV_TOOL),
        has_module=lambda name: name == "pypdf",
        pypdf=lambda: _copy("7.4.2" if ran else "7.1.3", versions.UV_PIP))  # fmt: skip
    here = tmp_path / "updates"
    here.mkdir()
    report = daily.run(tmp_path, machine=machine, here=here, runner=run, out=lambda _said: None)
    assert ran == [["uv", "tool", "upgrade", "manuscript-guard"]]
    assert sorted(report["updated"]) == ["manuscript-guard", "pypdf"]
    assert report["left"] == [] and report["skipped"] == []
    assert "Left for" not in daily.notice({daily.FOLDER: str(here)})
