"""The daily update (`doctor.daily`): when the first command of the day starts it, what it
runs with no one to answer, what it leaves for `doctor --install`, and how `doctor` and
`next` say what it did, once.

Nothing here starts a process, runs a program, opens a connection or updates anything: the
process starter, the runner and the machine are each the test's own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from argparse import Namespace
from datetime import date
from pathlib import Path

import pytest

from manuscript_guard import cli, streams
from manuscript_guard.cli import main
from manuscript_guard.doctor import daily, probe
from manuscript_guard.guide import reading
from manuscript_guard.guide.model import PROJECT, State
from manuscript_guard.lookup.http import NoAnswer

TODAY = date(2026, 12, 12)
WINGET_TABLE = (
    "Name    Id         Version  Available\r\n"
    "--------------------------------------\r\n"
    "Git     Git.Git    2.45.2   2.56.1.2\r\n"
)


def _no_answer(_request, _timeout):
    raise NoAnswer("no network in a test")


class Popen:
    """A process starter that records what it was asked to start, and starts nothing."""

    def __init__(self, refuse_breakaway: bool = False):
        self.started: list[tuple[list[str], dict]] = []
        self.refuse_breakaway = refuse_breakaway

    def __call__(self, argv, **kwargs):
        if self.refuse_breakaway and kwargs.get("creationflags", 0) & 0x01000000:
            raise PermissionError(5, "Access is denied")
        self.started.append((list(argv), kwargs))
        return None


def _env(tmp_path: Path, **more: str) -> dict[str, str]:
    return {daily.FOLDER: str(tmp_path / "updates"), **more}


# ---------------------------------------------------------------------------- starting


@pytest.mark.parametrize("off", [
    {daily.OFF: "1"}, {"CI": "true"}, {daily.NO_NETWORK: "1"},
    # Whatever a runner sets CI to, and the runners that set no CI (round 1 of #1070).
    {"CI": "woodpecker"}, {"TF_BUILD": "True"}, {"JENKINS_URL": "https://ci.example/"},
    {"CODEBUILD_BUILD_ID": "build:1"}, {"TEAMCITY_VERSION": "2025.11"},
    {"bamboo_planKey": "PAPER-CHECK"},
])  # fmt: skip
def test_it_is_off_where_set_on_a_ci_runner_and_where_nothing_may_go_out(tmp_path, off):
    assert daily.folder(_env(tmp_path, **off)) is None
    popen = Popen()
    assert not daily.start("check", Namespace(), tmp_path, environ=_env(tmp_path, **off),
                           today=TODAY, popen=popen)  # fmt: skip
    assert popen.started == []


@pytest.mark.parametrize("ci", ["", "0", "false", "No", " off "])
def test_a_ci_variable_that_says_no_leaves_it_on(tmp_path, ci) -> None:
    assert daily.folder(_env(tmp_path, CI=ci, TF_BUILD="")) == tmp_path / "updates"


@pytest.mark.parametrize(("command", "args"), [
    ("doctor", Namespace()), ("hook", Namespace()), (None, Namespace()),
    ("build", Namespace(offline=True)), ("init", Namespace()), ("serve", Namespace()),
])  # fmt: skip
def test_doctor_a_hook_init_serve_and_an_offline_command_do_not_start_it(tmp_path, command, args):
    popen = Popen()
    assert not daily.start(command, args, tmp_path, environ=_env(tmp_path), today=TODAY,
                           popen=popen)  # fmt: skip
    assert popen.started == []


def test_a_check_pre_commit_runs_does_not_start_it(tmp_path) -> None:
    """pre-commit sets PRE_COMMIT in every hook, and runs `check` in an environment holding
    the release `rev:` names, which the update would replace with the latest."""
    popen = Popen()
    assert not daily.start("check", Namespace(), tmp_path, today=TODAY, popen=popen,
                           environ=_env(tmp_path, PRE_COMMIT="1"))  # fmt: skip
    assert popen.started == []
    assert not (tmp_path / "updates").exists(), "nothing is written for a run never started"
    assert daily.start("check", Namespace(), tmp_path, environ=_env(tmp_path), today=TODAY,
                       popen=popen), "the same command outside pre-commit starts it"


@pytest.mark.parametrize("job", [True, False], ids=["serve's job", "the terminal"])
def test_a_command_serve_runs_does_not_start_it(tmp_path, monkeypatch, job) -> None:
    """The desktop app asks before it installs anything (Basile, 2026-12-17), so a command
    `serve` runs for it starts no run; the same command at the terminal does."""
    for name in (daily.OFF, daily.NO_NETWORK, daily.PRE_COMMIT, "CI", *daily.RUNNERS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(daily.FOLDER, str(tmp_path / "updates"))
    monkeypatch.setattr(streams, "_job", False)
    if job:
        monkeypatch.setenv(streams.JOB, "1")
    started = []
    monkeypatch.setattr(daily, "_spawn", lambda _popen, argv, _log: started.append(argv))
    assert main(["stages"]) == 0
    assert len(started) == (0 if job else 1)
    assert (tmp_path / "updates").exists() is not job


def test_the_first_command_of_the_day_starts_it_once_in_a_process_of_its_own(tmp_path):
    popen = Popen()
    env = _env(tmp_path)
    assert daily.start("check", Namespace(), tmp_path / "paper", environ=env, today=TODAY,
                       popen=popen)  # fmt: skip
    (argv, kwargs), = popen.started
    assert argv == [sys.executable, "-m", "manuscript_guard.doctor.daily",
                    str(tmp_path / "paper")]
    assert kwargs["stdin"] == subprocess.DEVNULL
    if os.name == "nt":
        assert kwargs["creationflags"] & 0x01000000 and kwargs["creationflags"] & 0x08000000
    else:
        assert kwargs["start_new_session"] is True
    here = tmp_path / "updates"
    assert json.loads((here / daily.LAST).read_text("utf-8")) == {"date": "2026-12-12"}
    assert "started by `check`" in (here / daily.LOG).read_text("utf-8")
    (here / daily.LOCK).unlink()
    assert not daily.start("build", Namespace(), tmp_path, environ=env, today=TODAY,
                           popen=popen), "it ran today already"  # fmt: skip
    assert daily.start("build", Namespace(), tmp_path, environ=env,
                       today=date(2026, 12, 13), popen=popen)  # fmt: skip
    assert len(popen.started) == 2


def test_a_run_still_going_holds_the_next_day_back_until_its_lock_is_old(tmp_path) -> None:
    env, popen = _env(tmp_path), Popen()
    here = tmp_path / "updates"
    here.mkdir()
    (here / daily.LOCK).write_text("", "utf-8")
    held = (here / daily.LOCK).stat().st_mtime
    assert not daily.start("check", Namespace(), tmp_path, environ=env, today=TODAY,
                           popen=popen, now=lambda: held + 60)  # fmt: skip
    assert daily.start("check", Namespace(), tmp_path, environ=env, today=TODAY, popen=popen,
                       now=lambda: held + daily.LOCK_AGE + 1)  # fmt: skip


@pytest.mark.skipif(os.name != "nt", reason="the breakaway is Windows'")
def test_where_the_job_refuses_the_breakaway_it_starts_inside_it(tmp_path) -> None:
    popen = Popen(refuse_breakaway=True)
    assert daily.start("check", Namespace(), tmp_path, environ=_env(tmp_path), today=TODAY,
                       popen=popen)  # fmt: skip
    (_argv, kwargs), = popen.started
    assert not kwargs["creationflags"] & 0x01000000


def test_a_start_that_fails_never_stops_the_command(tmp_path) -> None:
    def broken(*_args, **_kwargs):
        raise OSError("no such program")

    assert daily.start("check", Namespace(), tmp_path, environ=_env(tmp_path), today=TODAY,
                       popen=broken) is False  # fmt: skip
    assert not (tmp_path / "updates" / daily.LOCK).exists(), "the next day can start one"


def test_every_command_hands_its_folder_to_the_start(tmp_path, monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(daily, "start", lambda command, args, root, **_: asked.append(
        (command, root)))
    assert main(["stages"]) == 0
    assert asked == [("stages", Path.cwd())]
    cli._start_daily_update(Namespace(command="check"), str(tmp_path))
    assert asked[-1] == ("check", tmp_path)


# ---------------------------------------------------------------------------- the run


def test_unattended_winget_is_held_to_the_user_one_program_at_a_time_and_sudo_is_left():
    assert daily.unattended(("sudo", "apt-get", "install", "-y", "pandoc")) == ()
    head = ("winget", "upgrade", "--scope", "user", "--silent", "--disable-interactivity",
            "--exact", "--source", "winget", "--accept-source-agreements")
    assert daily.unattended(("winget", "upgrade", "--exact", "--source", "winget",
                             "--accept-source-agreements", "JohnMacFarlane.Pandoc",
                             "Git.Git")) == ((*head, "JohnMacFarlane.Pandoc"), (*head, "Git.Git"))
    assert daily.unattended(("uv", "tool", "upgrade", "x")) == (("uv", "tool", "upgrade", "x"),)


#: What winget 1.30 printed in Japanese for a program it found ("found" and its name).
FOUND_IN_JAPANESE = "\u898b\u3064\u304b\u308a\u307e\u3057\u305f Pandoc"


def test_the_log_takes_what_a_package_manager_prints_in_any_language(tmp_path, monkeypatch):
    log = tmp_path / "log.txt"
    with open(log, "w", encoding="cp1252") as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        monkeypatch.setattr(daily, "run", lambda root, **_: print(FOUND_IN_JAPANESE))
        monkeypatch.setattr(daily, "folder", lambda: None)
        assert daily.main([str(tmp_path)]) == 0
    assert FOUND_IN_JAPANESE in log.read_text("utf-8")


def _machine(tmp_path: Path, programs: dict, table: dict) -> probe.Machine:
    def run(argv, **kwargs):
        assert "timeout" in kwargs
        said = table.get(tuple(argv[:2]), "")
        return subprocess.CompletedProcess(argv, 0, stdout=said, stderr="")

    return probe.Machine(system=probe.WINDOWS, which=lambda name: programs.get(name), run=run,
                         home=tmp_path / "home", exists=lambda path: False,
                         zotero_ping=lambda: False)  # fmt: skip


def _installing_runner(programs: dict, table: dict, ran: list):
    def runner(argv, **kwargs):
        assert kwargs["stdin"] == subprocess.DEVNULL and "timeout" in kwargs
        ran.append(list(argv))
        if argv[:2] == ["winget", "install"]:
            programs["pandoc"] = "/bin/pandoc"
        if argv[:2] == ["winget", "upgrade"]:
            table.pop(("winget", "upgrade"))
        return subprocess.CompletedProcess(argv, 0, stdout="done", stderr="")

    return runner


def test_the_run_installs_and_updates_with_no_one_to_answer_then_asks_again(tmp_path):
    (tmp_path / "paper.yaml").write_text("title: A paper\n", "utf-8")
    programs = {"winget": "w", "git": "/bin/git"}
    table = {("winget", "upgrade"): WINGET_TABLE}
    machine = _machine(tmp_path, programs, table)
    ran = []
    here = tmp_path / "updates"
    here.mkdir()
    report = daily.run(tmp_path, machine=machine, here=here,
                       runner=_installing_runner(programs, table, ran), out=lambda _: None,
                       today=TODAY, transport=_no_answer)  # fmt: skip
    installs = [argv for argv in ran if argv[:2] == ["winget", "install"]]
    assert installs and installs[0][2:6] == ["--scope", "user", "--silent",
                                             "--disable-interactivity"]
    assert "JohnMacFarlane.Pandoc" in installs[0]
    assert ran[-1][:4] == ["winget", "upgrade", "--scope", "user"] and "Git.Git" in ran[-1]
    assert "pandoc" in report["installed"] and report["updated"] == ["git"]
    assert "pandoc" not in report["left"] and "git" not in report["left"]
    assert json.loads((here / daily.REPORT).read_text("utf-8"))["seen"] is False


def test_outside_a_project_the_run_installs_nothing_and_updates(tmp_path) -> None:
    # A folder with no paper.yaml, as `stages` run from the home folder hands over: Basile's
    # yes was for what the project needs (round 1 of the review of #1070).
    programs = {"winget": "w", "git": "/bin/git"}
    table = {("winget", "upgrade"): WINGET_TABLE}
    machine = _machine(tmp_path, programs, table)
    ran = []
    report = daily.run(tmp_path, machine=machine,
                       runner=_installing_runner(programs, table, ran), out=lambda _: None,
                       today=TODAY, transport=_no_answer)  # fmt: skip
    assert [argv for argv in ran if argv[:2] == ["winget", "install"]] == []
    assert any(argv[:2] == ["winget", "upgrade"] and "Git.Git" in argv for argv in ran)
    assert report["installed"] == [] and report["updated"] == ["git"]
    assert report["better_bibtex"] is None and report["left"] == []


def test_what_does_not_take_is_left_for_the_yes_and_sudo_is_not_run(tmp_path) -> None:
    def run(argv, **kwargs):
        said = ("git/noble 2.56 amd64 [upgradable from: 2.45]\n"
                if argv[:2] == ["apt", "list"] else "")
        return subprocess.CompletedProcess(argv, 0, stdout=said, stderr="")

    machine = probe.Machine(system=probe.LINUX, which={"apt-get": "a", "git": "/bin/git"}.get,
                            run=run, home=tmp_path / "home", exists=lambda path: False,
                            zotero_ping=lambda: False)  # fmt: skip
    ran = []
    report = daily.run(tmp_path, machine=machine, runner=lambda argv, **_: ran.append(argv),
                       out=lambda _: None, today=TODAY, transport=_no_answer)  # fmt: skip
    assert ran == [], "apt asks for sudo"
    assert "git" in report["left"] and any("apt-get" in said for said in report["skipped"])


@pytest.mark.parametrize("renv", [False, True])
def test_an_renv_library_is_left_at_its_lock(tmp_path, monkeypatch, renv) -> None:
    from manuscript_guard import doctor
    from manuscript_guard.doctor.planning import Plan

    (tmp_path / "paper.yaml").write_text("title: A paper\n", "utf-8")
    if renv:
        (tmp_path / "renv.lock").write_text(json.dumps({"R": {"Version": "4.5.0"}}), "utf-8")
    monkeypatch.setattr(doctor, "plan", lambda *_args, **_kwargs: Plan(
        probe.WINDOWS, "winget", r_code="install.packages('digest')"))
    machine = probe.Machine(system=probe.WINDOWS, which={"Rscript": "/bin/Rscript"}.get,
                            run=lambda argv, **_: subprocess.CompletedProcess(argv, 0, "", ""),
                            home=tmp_path / "home", exists=lambda path: False,
                            zotero_ping=lambda: False)  # fmt: skip
    ran = []

    def runner(argv, **_):
        ran.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    daily.run(tmp_path, machine=machine, runner=runner, out=lambda _: None, today=TODAY,
              transport=_no_answer)  # fmt: skip
    r_runs = [argv for argv in ran if "install.packages('digest')" in argv]
    assert (r_runs == []) is renv, "R code runs but in an renv project"


# ---------------------------------------------------------------------------- saying it


def test_the_report_is_said_once_with_what_was_done_and_what_is_left(tmp_path) -> None:
    env = _env(tmp_path)
    here = tmp_path / "updates"
    here.mkdir()
    (here / daily.REPORT).write_text(json.dumps({
        "date": "2026-12-12", "installed": ["poppler"], "updated": ["pandoc", "zotero-mcp"],
        "left": ["r"], "skipped": [], "better_bibtex": None, "ran": [], "seen": False,
    }), "utf-8")
    said = daily.notice(env)
    assert said.startswith("The daily update of 2026-12-12 updated pandoc and the Zotero MCP "
                           "server; installed poppler.")
    assert "Left for `manuscript-guard doctor --install`, which asks your yes: R" in said
    assert "keeps the old version until it is restarted" in said
    assert f"set {daily.OFF}=1" in said
    assert daily.notice(env) is None, "said once"
    assert daily.notice({daily.OFF: "1"}) is None


def test_doctor_and_next_each_say_it(tmp_path, monkeypatch, capsys) -> None:
    here = tmp_path / "updates"
    here.mkdir()
    report = {"date": "2026-12-12", "installed": [], "updated": ["pandoc"], "left": [],
              "skipped": [], "better_bibtex": None, "ran": [], "seen": False}
    # CI's runner sets CI, which keeps the update off as OFF does: without lifting it, the
    # test passes only off CI.
    for name in (daily.OFF, daily.NO_NETWORK, "CI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(daily.FOLDER, str(here))
    (here / daily.REPORT).write_text(json.dumps(report), "utf-8")
    fake = probe.Machine(system=probe.WINDOWS, which={"pandoc": "/bin/pandoc"}.get,
                         run=lambda argv, **_: subprocess.CompletedProcess(argv, 0, "", ""),
                         home=tmp_path / "home", exists=lambda path: False,
                         zotero_ping=lambda: False)  # fmt: skip
    from manuscript_guard import doctor

    monkeypatch.setattr(doctor, "here", lambda: fake)
    # The test lifts the switches that keep the daily update off, so that `notice` reads its
    # folder: nothing may start one for real, whatever the rules say.
    monkeypatch.setattr(daily, "_spawn", lambda *_: pytest.fail("a test started the update"))
    main(["doctor", str(tmp_path)])
    assert "The daily update of 2026-12-12 updated pandoc" in capsys.readouterr().out
    (here / daily.REPORT).write_text(json.dumps(report), "utf-8")
    state = State(kind=PROJECT, root=tmp_path)
    noted = reading.with_programs(state, fake)
    assert any(note.startswith("The daily update of 2026-12-12") for note in noted.notes)
