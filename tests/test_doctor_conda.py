"""`manuscript-guard doctor` and its daily update for a copy that conda or pixi installed:
Basile's choice of 2026-12-17, never pip inside a conda environment.

A copy is read from the environment it runs in, as conda and pixi leave one: `conda-meta/` in
the interpreter's prefix, conda's record of the package there, pixi's own file
(`conda-meta/pixi`), and the folder where pixi global keeps its environments. Its latest
version is conda-forge's, from conda-forge's record at anaconda.org. Every prefix here is a
folder the test makes: no conda, pixi or pip runs, and nothing is fetched.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator
from test_doctor_versions import Answers, _Dist, _seen

from manuscript_guard import doctor
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.doctor import daily, planning, probe, say, versions
from manuscript_guard.doctor.planning import Project
from manuscript_guard.doctor.probe import FOUND, Seen
from manuscript_guard.lookup.http import NoAnswer, Response

#: conda's record of the package in `conda-meta/`, as conda-forge's noarch build is named.
RECORD = "manuscript-guard-0.2.553-pyhd8ed1ab_0.json"
TODAY = date(2026, 12, 17)
PIP_INDEX = ("python", "-m", "pip", "index")
PIP_SAYS = "manuscript-guard (0.2.560)\n  LATEST:    0.2.560\n"
PIP_LINE = ("python", "-m", "pip", "install", "--upgrade", "manuscript-guard")


def _env(root: Path, *records: str, pixi: dict | None = None) -> Path:
    """An environment as conda or pixi leaves one at `root`: `conda-meta/` holding `records`,
    and pixi's own file where `pixi` is given."""
    meta = root / "conda-meta"
    meta.mkdir(parents=True)
    for name in records:
        (meta / name).write_text("{}", "utf-8")
    if pixi is not None:
        (meta / "pixi").write_text(json.dumps(pixi), "utf-8")
    return root


def _kind(prefix: Path, installer: str = "", environ: dict | None = None,
          home: Path | None = None) -> tuple[str, str]:
    return versions.environment(prefix, installer, environ or {},
                                home or prefix.parent / "home")  # fmt: skip


def _forge(latest: str = "0.2.560", asked: list | None = None):
    """conda-forge's record of manuscript-guard at anaconda.org, naming `latest`."""

    def get(url: str):
        if asked is not None:
            asked.append(url)
        return Response(200, {}, json.dumps({"name": "manuscript-guard",
                                             "latest_version": latest}).encode())

    return get


def _machine(tmp_path: Path, *, programs=(), run=None, own=None, env=None, get=None,
             exists=None) -> probe.Machine:
    found = {name: f"/bin/{name}" for name in programs}
    return probe.Machine(system=probe.WINDOWS, which=found.get, run=run or Answers(),
                         env=dict(env or {}), home=tmp_path / "home",
                         exists=exists or (lambda path: False), zotero_ping=lambda: False,
                         own=own, get=get)  # fmt: skip


def _check(tmp_path: Path, mine: versions.Own, **machine) -> dict[str, versions.Version]:
    return versions.check(_machine(tmp_path, own=lambda: mine, **machine), _seen())


# ---------------------------------------------------------------------------- the environment


def test_a_prefix_without_conda_meta_is_neither_conda_s_nor_pixi_s(tmp_path) -> None:
    assert _kind(tmp_path / "venv") == ("", "")
    (tmp_path / "venv").mkdir()
    assert _kind(tmp_path / "venv", "pip") == ("", "")


def test_a_conda_environment_is_read_from_conda_s_record_of_the_package(tmp_path) -> None:
    conda = _env(tmp_path / "envs" / "papers", RECORD, "python-3.12.8-h1_0.json")
    assert _kind(conda, "pip") == (versions.CONDA, "")
    # rattler-build writes conda in INSTALLER, in place of pip's word (the trial of the
    # conda-forge recipe, 2026-12-17).
    assert _kind(_env(tmp_path / "built"), "conda") == (versions.CONDA, "")


def test_pip_s_copy_in_a_conda_environment_is_told_apart_from_conda_s(tmp_path) -> None:
    pip = _env(tmp_path / "envs" / "papers", "python-3.12.8-h1_0.json",
               "manuscript-guard-extras-1.0-0.json")  # fmt: skip
    assert _kind(pip, "pip") == (versions.CONDA_PIP, "")


def test_pixi_global_is_read_from_where_pixi_keeps_its_environments(tmp_path) -> None:
    home = tmp_path / "home"
    default = _env(home / ".pixi" / "envs" / "manuscript-guard", RECORD)
    assert _kind(default, "conda", {}, home) == (versions.PIXI_GLOBAL, "")
    moved = _env(tmp_path / "pixi-home" / "envs" / "papers", RECORD)
    environ = {"PIXI_HOME": str(tmp_path / "pixi-home")}
    assert _kind(moved, "conda", environ, home) == (versions.PIXI_GLOBAL, "")
    assert _kind(moved, "conda", {}, home) == (versions.CONDA, ""), "PIXI_HOME is not set"
    # pixi's own file says so wherever the environment is: its manifest is pixi global's.
    marked = _env(tmp_path / "old-home" / "envs" / "papers", RECORD, pixi={
        "manifest_path": str(tmp_path / "old-home" / "manifests" / "pixi-global.toml"),
        "environment_name": "papers"})
    assert _kind(marked, "conda", environ, home) == (versions.PIXI_GLOBAL, "")


def test_a_pixi_workspace_s_environment_names_its_manifest(tmp_path) -> None:
    manifest = tmp_path / "paper" / "pixi.toml"
    workspace = _env(tmp_path / "paper" / ".pixi" / "envs" / "default", RECORD,
                     pixi={"manifest_path": str(manifest), "environment_name": "default"})
    assert _kind(workspace, "conda") == (versions.PIXI_PROJECT, str(manifest))
    unread = _env(tmp_path / "other" / ".pixi" / "envs" / "default", RECORD)
    (unread / "conda-meta" / "pixi").write_text("not json", "utf-8")
    assert _kind(unread, "conda") == (versions.PIXI_PROJECT, "")


def test_a_pixi_workspace_in_the_home_folder_is_still_a_workspace(tmp_path) -> None:
    """Round 1 of the review of #1145, finding 1: a workspace at `~/pixi.toml` keeps its
    environments in `~/.pixi/envs`, where pixi global keeps its own."""
    home = tmp_path / "home"
    manifest = home / "pixi.toml"
    workspace = _env(home / ".pixi" / "envs" / "default", RECORD,
                     pixi={"manifest_path": str(manifest), "environment_name": "default"})
    assert _kind(workspace, "conda", {}, home) == (versions.PIXI_PROJECT, str(manifest))


def test_pip_s_copy_in_a_pixi_global_environment_is_pip_s(tmp_path) -> None:
    """Round 1 of the review of #1145, finding 2: `pixi global update python` would update the
    person's other packages, and not manuscript-guard, which pixi did not install."""
    home = tmp_path / "home"
    marked = _env(home / ".pixi" / "envs" / "python", "python-3.12.8-h1_0.json", pixi={
        "manifest_path": str(home / ".pixi" / "manifests" / "pixi-global.toml")})
    assert _kind(marked, "pip", {}, home) == (versions.CONDA_PIP, "")
    bare = _env(home / ".pixi" / "envs" / "tools", "python-3.12.8-h1_0.json")
    assert _kind(bare, "pip", {}, home) == (versions.CONDA_PIP, "")


def test_own_reads_the_environment_it_runs_in(tmp_path, monkeypatch) -> None:
    from importlib import metadata

    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("PIXI_HOME", raising=False)
    cases = [
        (_env(tmp_path / "conda", RECORD), "conda", versions.CONDA),
        (_env(home / ".pixi" / "envs" / "manuscript-guard", RECORD), "conda",
         versions.PIXI_GLOBAL),
        (_env(tmp_path / "with-pip"), "pip", versions.CONDA_PIP),
        (tmp_path / "venv", "pip", versions.PIP),
    ]
    for prefix, installer, kind in cases:
        monkeypatch.setattr(sys, "prefix", str(prefix))
        monkeypatch.setattr(metadata, "distribution", lambda _name, said=installer: _Dist(
            "0.2.553", {"INSTALLER": said}))
        mine = versions.own()
        assert (mine.kind, mine.version) == (kind, "0.2.553")
        assert mine.prefix == ("" if kind == versions.PIP else str(prefix))


# ---------------------------------------------------------------------------- doctor


def test_a_conda_copy_is_updated_by_conda_in_its_environment(tmp_path) -> None:
    prefix = str(tmp_path / "envs" / "papers")
    mine = versions.Own("0.2.553", versions.CONDA, "python", prefix=prefix)
    asked, run = [], Answers({PIP_INDEX: (0, PIP_SAYS)})
    found = _check(tmp_path, mine, programs=("conda",), run=run, get=_forge(asked=asked))
    own = found[versions.OWN]
    assert (own.state, own.latest) == (versions.OUTDATED, "0.2.560")
    assert own.said == "0.2.553 installed; 0.2.560 is on conda-forge"
    assert versions.update_commands(found.values()) == (
        ("/bin/conda", "update", "--prefix", prefix, "-c", "conda-forge", "manuscript-guard"),)
    assert asked == [versions.CONDA_FORGE_RECORD]
    assert not any("pip" in argv for argv in run.calls), "pip was run in a conda environment"


def test_conda_is_the_one_its_activation_names_else_the_one_on_path(tmp_path) -> None:
    exe = tmp_path / "miniforge3" / "Scripts" / "conda.exe"
    mine = versions.Own("0.2.553", versions.CONDA, "python", prefix="/envs/papers")

    def first(**machine) -> str:
        return versions.update_commands(_check(tmp_path, mine, get=_forge(), **machine)
                                        .values())[0][0]  # fmt: skip

    assert first(programs=("conda",), env={"CONDA_EXE": str(exe)},
                 exists=lambda path: Path(path) == exe) == str(exe)
    assert first(programs=("conda",), env={"CONDA_EXE": str(exe)}) == "/bin/conda", "no file"
    # micromamba or mamba alone: conda's line, for a terminal where conda is (Known gaps).
    assert first() == "conda"


def test_a_conda_copy_is_held_to_conda_forge_not_to_pypi(tmp_path) -> None:
    mine = versions.Own("0.2.553", versions.CONDA, "python", prefix="/envs/papers")
    current = _check(tmp_path, mine, get=_forge("0.2.553"))[versions.OWN]
    assert (current.state, current.said) == (versions.CURRENT,
                                             "0.2.553, the latest on conda-forge")
    for get in (None, lambda _url: None, lambda _url: Response(404, {}, b"{}"),
                lambda _url: Response(200, {}, b"not json")):
        unread = _check(tmp_path, mine, get=get)[versions.OWN]
        assert unread.state == versions.UNCHECKED and not unread.commands
        assert unread.said == "0.2.553; conda-forge's record did not say which is its latest"


def test_a_pixi_global_copy_is_updated_by_pixi(tmp_path) -> None:
    prefix = str(tmp_path / "home" / ".pixi" / "envs" / "manuscript-guard")
    mine = versions.Own("0.2.553", versions.PIXI_GLOBAL, "python", prefix=prefix)
    run = Answers({PIP_INDEX: (0, PIP_SAYS)})
    found = _check(tmp_path, mine, programs=("pixi",), run=run, get=_forge())
    assert found[versions.OWN].state == versions.OUTDATED
    assert versions.update_commands(found.values()) == (
        ("pixi", "global", "update", "manuscript-guard"),)
    assert not any("pip" in argv for argv in run.calls)
    # An environment of another name is updated by its name; pixi, off PATH, where its
    # installer puts it.
    papers = versions.Own("0.2.553", versions.PIXI_GLOBAL, "python",
                          prefix=str(tmp_path / "home" / ".pixi" / "envs" / "papers"))
    beside = tmp_path / "home" / ".pixi" / "bin" / "pixi.exe"
    found = _check(tmp_path, papers, get=_forge(), exists=lambda path: Path(path) == beside)
    assert versions.update_commands(found.values()) == ((str(beside), "global", "update",
                                                         "papers"),)  # fmt: skip


def test_a_pixi_workspace_s_copy_is_left_at_its_lock(tmp_path) -> None:
    manifest = str(tmp_path / "paper" / "pixi.toml")
    mine = versions.Own("0.2.553", versions.PIXI_PROJECT, "python",
                        prefix=str(tmp_path / "paper" / ".pixi" / "envs" / "default"),
                        manifest=manifest)  # fmt: skip
    asked = []
    found = _check(tmp_path, mine, programs=("pixi",), get=_forge(asked=asked))
    own = found[versions.OWN]
    assert own.state == versions.UNCHECKED
    assert own.said == (f"0.2.553, from the pixi workspace of {manifest}: it stays at that "
                        "workspace's lock, and `pixi update manuscript-guard`, run there, "
                        "updates it")
    assert versions.update_commands(found.values()) == () and asked == []


def test_pip_s_copy_in_a_conda_environment_gets_pip_s_line_after_a_yes_alone(tmp_path):
    mine = versions.Own("0.2.553", versions.CONDA_PIP, "python", prefix="/envs/papers")
    found = _check(tmp_path, mine, run=Answers({PIP_INDEX: (0, PIP_SAYS)}), get=_forge())
    own = found[versions.OWN]
    assert own.state == versions.OUTDATED and own.attended
    assert own.said == ("0.2.553 installed; 0.2.560 is on PyPI. pip installed it in a conda "
                        "environment, so the daily update leaves it for `doctor --install`")
    assert versions.update_commands(found.values()) == (PIP_LINE,)


def test_the_report_says_the_conda_line(tmp_path) -> None:
    prefix = str(tmp_path / "my envs" / "papers")
    mine = versions.Own("0.2.553", versions.CONDA, "python", prefix=prefix)
    machine = _machine(tmp_path, programs=("conda",), own=lambda: mine, get=_forge())
    found = versions.check(machine, _seen())
    planned = planning.plan(_seen(), Project(), probe.WINDOWS, machine.which, found)
    shown = say.text(_seen(), Project(), planned, found)
    assert "OLDER    manuscript-guard: 0.2.553 installed; 0.2.560 is on conda-forge" in shown
    assert f'/bin/conda update --prefix "{prefix}" -c conda-forge manuscript-guard' in shown


# ---------------------------------------------------------------------------- the daily update


def _daily(tmp_path: Path, mine: versions.Own, **machine) -> tuple[dict, list, list]:
    ran, said = [], []

    def runner(argv, **kwargs):
        assert kwargs["stdin"] == subprocess.DEVNULL and "timeout" in kwargs
        ran.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    def offline(_request, _timeout):
        raise NoAnswer("offline")

    report = daily.run(tmp_path, machine=_machine(tmp_path, own=lambda: mine, **machine),
                       runner=runner, out=said.append, today=TODAY,
                       transport=offline)  # fmt: skip
    return report, ran, said


def test_unattended_conda_answers_its_own_question_and_pixi_has_none() -> None:
    conda = ("C:\\miniforge3\\Scripts\\conda.exe", "update", "--prefix", "C:\\envs\\papers",
             "-c", "conda-forge", "manuscript-guard")
    assert daily.unattended(conda) == ((*conda, "--yes"),)
    assert daily.unattended(("/bin/conda", "update", "x")) == (("/bin/conda", "update", "x",
                                                                "--yes"),)  # fmt: skip
    pixi = ("pixi", "global", "update", "manuscript-guard")
    assert daily.unattended(pixi) == (pixi,)


def test_the_daily_update_runs_conda_or_pixi_where_they_installed_it(tmp_path) -> None:
    prefix = str(tmp_path / "envs" / "papers")
    conda = versions.Own("0.2.553", versions.CONDA, "python", prefix=prefix)
    report, ran, _said = _daily(tmp_path, conda, programs=("conda",), get=_forge())
    assert ran == [["/bin/conda", "update", "--prefix", prefix, "-c", "conda-forge",
                    "manuscript-guard", "--yes"]]  # fmt: skip
    pixi = versions.Own("0.2.553", versions.PIXI_GLOBAL, "python", prefix=str(
        tmp_path / "home" / ".pixi" / "envs" / "manuscript-guard"))
    report, ran, _said = _daily(tmp_path, pixi, programs=("pixi",), get=_forge())
    assert ran == [["pixi", "global", "update", "manuscript-guard"]]
    workspace = versions.Own("0.2.553", versions.PIXI_PROJECT, "python", prefix="/w/.pixi/envs/d",
                             manifest="/w/pixi.toml")  # fmt: skip
    report, ran, _said = _daily(tmp_path, workspace, programs=("pixi",), get=_forge())
    assert ran == [] and report["left"] == [] and report["skipped"] == []


def test_the_daily_update_leaves_pip_in_a_conda_environment_for_the_yes(tmp_path) -> None:
    mine = versions.Own("0.2.553", versions.CONDA_PIP, "python", prefix="/envs/papers")
    report, ran, said = _daily(tmp_path, mine, run=Answers({PIP_INDEX: (0, PIP_SAYS)}))
    assert ran == [], "pip ran unasked in a conda environment"
    assert report["left"] == ["manuscript-guard"]
    assert report["skipped"] == [" ".join(PIP_LINE)]
    assert ("not run without your yes, as pip in a conda environment: "
            "python -m pip install --upgrade manuscript-guard") in said
    here = tmp_path / "updates"
    here.mkdir()
    (here / daily.REPORT).write_text(json.dumps(report), "utf-8")
    told = " ".join(daily.notice({daily.FOLDER: str(here)}).split())
    assert ("Left for `manuscript-guard doctor --install`, which asks your yes: manuscript-guard "
            "(an administrator's rights, pip in a conda environment, or a failed install, as "
            "its log says)") in told


# ---------------------------------------------------------------------------- the pixi offer


def test_where_pandoc_or_poppler_is_missing_pixi_is_offered_once_conda_forge_has_it(tmp_path):
    lacking = _seen("zotero", "better-bibtex", "git")
    assert planning.conda_forge_helps(lacking, Project())
    offered = planning.plan(lacking, Project(), probe.WINDOWS, {"winget": "w"}.get,
                            conda_forge=True)  # fmt: skip
    assert offered.conda_forge == ("pixi", "global", "install", "manuscript-guard")
    shown = say.text(lacking, Project(), offered)
    assert ("Or, with pixi (https://pixi.sh), install a copy of manuscript-guard of its own "
            "from conda-forge, which brings pandoc and poppler with it:\n"
            "  pixi global install manuscript-guard") in shown
    assert "To install what is missing, run:" in shown
    # No package manager here: the offer still stands beside the pages.
    bare = planning.plan(lacking, Project(), probe.LINUX, {}.get, conda_forge=True)
    assert "pixi global install manuscript-guard" in say.text(lacking, Project(), bare)
    # Not yet on conda-forge: not offered, a line that would fail.
    unlisted = planning.plan(lacking, Project(), probe.WINDOWS, {"winget": "w"}.get)
    assert unlisted.conda_forge == () and "pixi" not in say.text(lacking, Project(), unlisted)
    # pandoc and poppler both there: nothing to bring.
    both = _seen("pandoc", "poppler")
    assert not planning.conda_forge_helps(both, Project())
    assert planning.plan(both, Project(), probe.WINDOWS, {"winget": "w"}.get,
                         conda_forge=True).conda_forge == ()  # fmt: skip
    # In a LaTeX project, pandoc is not needed, and poppler there is enough.
    latex = Project(root=tmp_path, format="latex")
    assert not planning.conda_forge_helps(_seen("poppler"), latex)
    assert planning.conda_forge_helps(_seen("pandoc"), latex), "poppler is missing"


def test_doctor_asks_conda_forge_only_where_pandoc_or_poppler_is_missing(tmp_path, monkeypatch,
                                                                         capsys) -> None:
    asked = []

    def machine(programs: dict) -> probe.Machine:
        return probe.Machine(system=probe.WINDOWS, which=programs.get, run=Answers(),
                             home=tmp_path / "home", exists=lambda path: False,
                             zotero_ping=lambda: False, get=_forge(asked=asked))  # fmt: skip

    monkeypatch.setattr(doctor, "here", lambda: machine({"winget": "w"}))
    assert main(["doctor", str(tmp_path), "--json"]) == 1
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("doctor")).validate(said)
    assert said["plan"]["conda_forge"] == "pixi global install manuscript-guard"
    assert asked == [versions.CONDA_FORGE_RECORD]
    asked.clear()
    found = {"winget": "w", "pandoc": "/bin/pandoc", "pdftotext": "/bin/pdftotext"}
    monkeypatch.setattr(doctor, "here", lambda: machine(found))
    monkeypatch.setattr(doctor, "look", lambda _machine: {
        **_seen(), "pandoc": Seen("pandoc", FOUND, "here"), "poppler": Seen("poppler", FOUND,
                                                                             "here")})
    main(["doctor", str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out)["plan"]["conda_forge"] is None
    assert asked == []


def test_a_machine_asks_conda_forge_only_where_it_is_handed_how(tmp_path) -> None:
    assert _machine(tmp_path).get is None
    assert probe.here().get is probe._get


def test_the_session_start_hook_names_pip_s_pin_whatever_installed_the_copy(
        tmp_path, monkeypatch) -> None:
    """Round 1 of the review of #1145, finding 4, as it stands: the warning at the start of a
    session that the plugin is older than the tool gives pip's and pipx's line for the
    plugin's release, and does not ask what installed the copy, conda or pixi among them."""
    from manuscript_guard import hooks

    plugin = tmp_path / "plugin" / ".claude-plugin"
    plugin.mkdir(parents=True)
    (plugin / "plugin.json").write_text(json.dumps({"version": "0.0.1"}), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin.parent))
    mine = versions.Own("0.2.553", versions.CONDA, "python", prefix=str(tmp_path / "env"))
    monkeypatch.setattr(versions, "own", lambda: mine)
    said = hooks.stale_plugin_notice()
    assert said is not None and "pip install manuscript-guard==0.0.1" in said, said
    assert "conda" not in said, said
