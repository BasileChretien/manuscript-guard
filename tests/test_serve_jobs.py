"""A command run through `serve` as a job (stage E2 of the desktop app).

A front end sends `run` with a command and the values a person filled in on its screen; `serve`
runs the command line the terminal would run, passes on what it prints as it comes, and answers
when it has ended (`serve/jobs.py`). These tests start `serve` as a process and speak to it as
the app will, and compare each job with the same command line run at the terminal.

A job that runs long is `verify` of a project whose analysis starts a program of its own that
writes a beat to a file and never ends: `verify` runs each script in a process group of its own,
so the beat stops only where a cancel stops every program below the command.
"""

from __future__ import annotations

import asyncio
import gc
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_process_tree import WRITES, Watched  # noqa: E402
from test_serve import LIMIT, Serve  # noqa: E402

from manuscript_guard import build_told, process_tree, streams  # noqa: E402
from manuscript_guard.auditing import progress  # noqa: E402
from manuscript_guard.serve import jobs  # noqa: E402

needs_pandoc = pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")

#: A paper with one reference, whose audit says every step (tests/test_web.py).
PAPER = (
    "# Abstract\n\nOf 250 students, 164 (66%) took part.\n\n# Results\n\n164 took part [1].\n\n"
    "# References\n\n1. Martin L. A study. J Invented Educ. 2021;4:12-19. doi:10.1234/abc.5\n"
)
#: The analysis of a project whose `verify` runs until it is stopped. Its program writes a dot
#: to the file `beat` every twentieth of a second, and holds none of the script's pipes, for
#: whose end asyncio's own wait for a command waits too.
ENDLESS = """import subprocess, sys, time
none = subprocess.DEVNULL
BEAT = "import time\\nwhile True:\\n    open(%r, 'a').write('.')\\n    time.sleep(0.05)"
subprocess.Popen([sys.executable, "-c", BEAT % {beat!r}], stdin=none, stdout=none, stderr=none)
time.sleep(3600)
"""


#: `serve` starts the command, then puts it in its job: what the command starts before that is not
#: in it. `verify` takes longer than this to start anything, and a plain command does not.
ONCE_IN_ITS_JOB = "import time; time.sleep(2)\n"
#: A command that starts the program it is given, with nothing of the command's own, and runs on.
BELOW = f"""{ONCE_IN_ITS_JOB}import subprocess, sys, time
none = subprocess.DEVNULL
subprocess.Popen([sys.executable, "-c", *sys.argv[1:]], stdin=none, stdout=none, stderr=none)
time.sleep(600)
"""
#: A command that starts a program and ends, leaving it running with nothing of the command's own.
OPENS = f"""{ONCE_IN_ITS_JOB}import subprocess, sys
none = subprocess.DEVNULL
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=none, stdout=none,
                 stderr=none)
"""


#: What the `manuscript-guard` script runs: it puts its own folder first on the module path, not
#: the folder it runs in, and sets nothing in the environment.
SCRIPT = "import sys\nfrom manuscript_guard.cli import main\nsys.exit(main())\n"


@pytest.fixture(scope="module")
def served():
    server = Serve()
    yield server
    server.end()


@pytest.fixture(scope="module")
def console(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The `manuscript-guard` script, in a folder of its own."""
    script = tmp_path_factory.mktemp("console") / "manuscript-guard.py"
    script.write_text(SCRIPT, encoding="utf-8")
    return script


def terminal(
    line: list[str], folder: Path, console: Path, env: dict[str, str] | None = None
) -> tuple[int, str, str]:
    """The command line run at the terminal, by the `manuscript-guard` script, in the
    environment `serve` was started in (`Serve`, given `env`): its exit status, and what it
    printed."""
    done = subprocess.run(
        [sys.executable, str(console), *line], cwd=folder, capture_output=True,
        stdin=subprocess.DEVNULL, timeout=600,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})},
    )  # fmt: skip
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")


def printed(server: Serve, asked: int, stream: str) -> str:
    return "".join(n["text"] for n in server.notes_of(asked, jobs.OUTPUT) if n["stream"] == stream)


def through_serve(server: Serve, command: str, values: dict, folder: Path) -> tuple[dict, str, str]:
    asked = server.start("run", command=command, values=values, folder=str(folder))
    answer = server.answer(asked, limit=600)
    assert "result" in answer, answer
    return answer["result"], printed(server, asked, "stdout"), printed(server, asked, "stderr")


def _same(text: str, folder: Path) -> str:
    """`text` with the project's folder put as `<folder>`, in each of the ways it is written."""
    for one in (folder.resolve(), folder):
        for written in (str(one), one.as_posix(), str(one).replace("\\", "\\\\")):
            text = text.replace(written, "<folder>")
    return re.sub(r"\d+(\.\d+)? ?(ms|s)\b", "<time>", text)


def endless(project: Path, tmp_path: Path) -> Path:
    """Make `project`'s `verify` run until it is stopped; the path its program beats to."""
    beat = tmp_path / "beat.txt"
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(ENDLESS.format(beat=str(beat)), encoding="utf-8")
    return beat


def beating(beat: Path) -> bool:
    return beat.is_file() and beat.stat().st_size > 0


def stopped(beat: Path) -> bool:
    """Whether the program writing to `beat` has ended: nothing is written for a second."""
    before = beat.stat().st_size
    time.sleep(1)
    return beat.stat().st_size == before


# ---------------------------------------------------------------- the terminal's command line


@needs_pandoc
def test_a_whole_project_runs_through_serve_as_at_the_terminal(
    served: Serve, project: Path, tmp_path: Path, console: Path
) -> None:
    """The stage is done when a client runs a whole project through `serve`: the example,
    checked, explained, built and asked what is next. Each job runs the command line written
    from the form's values, and prints and ends as that line does at the terminal, run in a
    second copy of the project."""
    twin = tmp_path / "twin"
    shutil.copytree(project, twin)
    steps = [
        ("check", {}, ["check"]),
        ("check", {"json": True}, ["check", "--json"]),
        ("explain", {"file": "manuscript/main.md"}, ["explain", "--", "manuscript/main.md"]),
        ("build", {"offline": True}, ["build", "--offline"]),
        ("next", {}, ["next"]),
    ]
    for command, values, line in steps:
        result, out, err = through_serve(served, command, values, project)
        assert result["line"] == line
        code, there_out, there_err = terminal(line, twin, console)
        assert result["exit"] == code, (line, err, there_err)
        assert _same(out, project) == _same(there_out, twin), line
        assert _same(err, project) == _same(there_err, twin), line
        if "--json" in line:
            assert result["json"]["counts"] and result["json"] == json.loads(out)
        else:
            assert result["json"] is None
    built = sorted(p.name for p in (project / "build").iterdir())
    assert "manuscript.docx" in built
    assert built == sorted(p.name for p in (twin / "build").iterdir())


def test_a_job_says_the_steps_an_audit_says_and_the_terminal_shows_none(
    served: Serve, tmp_path: Path, console: Path
) -> None:
    """An audit's steps come as `job/step` notifications, in order, with the count of the
    references looked up; none of them is in what the job printed, nor in what the same line
    prints at the terminal."""
    (tmp_path / "paper.md").write_text(PAPER, encoding="utf-8")
    values = {"paper": ["paper.md"], "lookup": True, "dry_run": True}
    asked = served.start("run", command="audit", values=values, folder=str(tmp_path))
    answer = served.answer(asked)
    line = ["audit", "--lookup", "--dry-run", "--", "paper.md"]
    assert answer["result"]["line"] == line and answer["result"]["exit"] == 0
    steps = [(n["step"], n["done"], n["total"]) for n in served.notes_of(asked, jobs.STEP)]
    assert list(dict.fromkeys(key for key, _done, _total in steps)) == list(progress.STEPS)
    assert ("lookup", 0, 1) in steps
    err = printed(served, asked, "stderr")
    assert progress.MARK not in err + printed(served, asked, "stdout")
    _code, out, there_err = terminal(line, tmp_path, console)
    assert progress.MARK not in out + there_err
    assert err == there_err


@needs_pandoc
def test_a_build_says_its_steps_and_answers_with_what_it_built(
    served: Serve, project: Path
) -> None:
    """A build is silent for half a minute, so it says each step as it starts, and nothing of
    them is in what it printed; its answer is the object `--json` prints, and the sentences are
    on standard error."""
    asked = served.start("run", command="build", values={"offline": True, "json": True},
                         folder=str(project))  # fmt: skip
    result = served.answer(asked, limit=600)["result"]
    assert result["line"] == ["build", "--offline", "--json"] and result["exit"] == 0
    steps = [(n["step"], n["done"], n["total"]) for n in served.notes_of(asked, jobs.STEP)]
    assert steps == [(step, 0, 0) for step in build_told.STEPS]
    said, err = result["json"], printed(served, asked, "stderr")
    assert json.loads(printed(served, asked, "stdout")) == said and said["sendable"]
    assert [one["kind"] for one in said["built"]] == ["manuscript", "supplement"]
    assert "built " in err and progress.MARK not in err
    asked = served.start("run", command="build", folder=str(project),
                         values={"offline": True, "annotated": True, "json": True})  # fmt: skip
    assert served.answer(asked, limit=600)["result"]["exit"] == 0
    assert [n["step"] for n in served.notes_of(asked, jobs.STEP)] == ["check", "write"]


def test_a_script_verify_runs_finds_the_module_beside_it_as_at_the_terminal(
    served: Serve, project: Path, tmp_path: Path, console: Path
) -> None:
    """The job's own Python is told not to put the folder first on the module path; the programs
    the command starts are not told, so an analysis that imports the module beside it runs
    under `verify` through `serve` as at the terminal (round 1 of #1192)."""
    script = project / "analysis" / "01_disproportionality.py"
    (project / "analysis" / "beside.py").write_text("WORD = 'found'\n", encoding="utf-8")
    code = script.read_text(encoding="utf-8")
    future = "from __future__ import annotations\n"
    assert code.count(future) == 1
    code = code.replace(future, f"{future}import beside  # noqa: F401\n")
    script.write_text(code, encoding="utf-8")
    twin = tmp_path / "twin"
    shutil.copytree(project, twin)
    result, out, err = through_serve(served, "verify", {"only": ["01_disproportionality"]}, project)
    assert result["line"] == ["verify", "--only", "01_disproportionality"]
    assert "ModuleNotFoundError" not in out + err
    assert result["exit"] == terminal(result["line"], twin, console)[0] == 0


#: Put in an analysis: it writes down the variables of Python's and of the tool's that it sees.
SEEN = """import json as seen_json, os as seen_os
with open({dump!r}, "a", encoding="utf-8") as seen:
    seen.write(seen_json.dumps({{name: value for name, value in sorted(seen_os.environ.items())
                                 if name.startswith(("PYTHON", "MANUSCRIPT_GUARD"))}}) + "\\n")
"""


def test_an_analysis_verify_runs_sees_the_environment_serve_was_started_in(
    project: Path, tmp_path: Path, console: Path
) -> None:
    """What the job is given so that it writes UTF-8 and says its steps, it takes out of its
    environment before it starts anything: an analysis `verify` runs sees the variables it would
    see at the terminal, and nothing serve added. Given `PYTHONIOENCODING=utf-8`, an analysis
    printing a character its own encoding lacks passed `verify` through `serve` and failed it at
    the terminal (round 3 of #1192). `serve` is started as by a person who set no encoding."""
    dump = tmp_path / "seen.jsonl"
    script = project / "analysis" / "01_disproportionality.py"
    code = script.read_text(encoding="utf-8")
    future = "from __future__ import annotations\n"
    assert code.count(future) == 1
    script.write_text(code.replace(future, future + SEEN.format(dump=str(dump))), encoding="utf-8")
    twin = tmp_path / "twin"
    shutil.copytree(project, twin)
    plain = {"PYTHONIOENCODING": ""}
    server = Serve(plain)
    try:
        result, _out, _err = through_serve(
            server, "verify", {"only": ["01_disproportionality"]}, project
        )
    finally:
        server.end()
    at_terminal = terminal(result["line"], twin, console, plain)[0]
    served, there = (json.loads(line) for line in dump.read_text(encoding="utf-8").splitlines())
    assert served == there
    assert not served.get("PYTHONIOENCODING")
    assert not [name for name in served if name.startswith("MANUSCRIPT_GUARD_JOB")]
    assert result["exit"] == at_terminal == 0


def test_a_job_finds_a_program_installed_since_serve_started(tmp_path, monkeypatch) -> None:
    """On Windows an installer adds its folder to the PATH of terminals opened after it, and
    serve was started before: a job has the new folder after serve's own, and those serve has
    already once."""
    ours, new = str(tmp_path / "ours"), str(tmp_path / "Pandoc")
    monkeypatch.setenv("PATH", os.pathsep.join([ours, str(tmp_path / "venv")]))
    monkeypatch.setattr(jobs, "path_now", lambda: os.pathsep.join([ours + os.sep, new]))
    assert jobs._environment()["PATH"].split(os.pathsep) == [ours, str(tmp_path / "venv"), new]
    monkeypatch.setattr(jobs, "path_now", lambda: None)
    assert jobs._environment()["PATH"] == os.environ["PATH"], "elsewhere PATH is serve's own"


def test_a_job_s_input_is_closed_so_nobody_is_at_its_prompt(served: Serve, tmp_path: Path) -> None:
    """A job runs with its standard input closed, as under a script: a command that would ask
    the person refuses or takes no (Basile, 2026-12-19). `serve` itself, run as a job, reads its
    input to its end at once, and so ends with 0, having printed nothing."""
    result, out, _err = through_serve(served, "serve", {}, tmp_path)
    assert (result["exit"], out) == (0, "")


@pytest.mark.parametrize("encoding", ["", "cp1252"], ids=["none-set", "cp1252"])
def test_what_a_job_prints_is_read_as_written_whatever_encoding_serve_was_given(
    tmp_path: Path, encoding: str
) -> None:
    """`serve` reads what a job prints as UTF-8, and a job writes UTF-8 to its pipes whatever
    `PYTHONIOENCODING` says (`streams.JOB`). Started where a person set no encoding, or another
    one, an `é` the job prints arrives as `é` (rounds 2 and 3 of #1192)."""
    folder = tmp_path / "café"
    folder.mkdir()
    server = Serve({"PYTHONIOENCODING": encoding})
    try:
        result, out, _err = through_serve(server, "next", {}, folder)
    finally:
        server.end()
    assert result["exit"] == 0
    assert "café" in out and "\ufffd" not in out


#: A command that prints a line, then one of a program it starts, then waits to be told to go on.
WAITS = """import subprocess, sys
from manuscript_guard.streams import utf8_when_piped
utf8_when_piped()
print("the command's")
subprocess.run([sys.executable, "-c", "print('a program it starts')"], stdin=subprocess.DEVNULL)
sys.stdin.readline()
"""


def test_a_line_a_job_prints_goes_out_as_it_is_printed() -> None:
    """Python keeps what it writes to a pipe until it has a block of it, so a job's lines came
    when it ended, after those of every program it had started. In a job each goes out as it is
    printed, in the order a terminal shows them."""
    with subprocess.Popen(
        [sys.executable, "-c", WAITS], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, streams.JOB: "1"},
    ) as waiting:  # fmt: skip
        came: list[str] = []
        reads = threading.Thread(daemon=True, target=lambda: came.extend(
            waiting.stdout.readline().decode("utf-8").strip() for _ in range(2)))  # fmt: skip
        reads.start()
        reads.join(60)
        while_it_waits = list(came)
        waiting.stdin.write(b"go on\n")
        waiting.stdin.close()
    assert while_it_waits == ["the command's", "a program it starts"]


# ---------------------------------------------------------------- stopping a job


def test_a_cancelled_job_ends_with_every_program_it_started(
    served: Serve, project: Path, tmp_path: Path
) -> None:
    """`$/cancelRequest` stops the command and the programs below it, though `verify` ran the
    script in a group of its own; the answer is the error -32800, sent once they have ended;
    and the folder takes a job again."""
    beat = endless(project, tmp_path)
    asked = served.start("run", command="verify", folder=str(project))
    served.until(lambda: beating(beat), "the analysis's program starting")
    served.cancel(asked)
    assert served.answer(asked)["error"]["code"] == -32800
    assert stopped(beat)
    assert through_serve(served, "next", {}, project)[0]["exit"] == 0


def test_a_job_past_its_limit_is_stopped_and_answered_so(
    served: Serve, project: Path, tmp_path: Path
) -> None:
    beat = endless(project, tmp_path)
    asked = served.start("run", command="verify", folder=str(project), limit=1)
    error = served.answer(asked)["error"]
    assert error["code"] == jobs.OVERRAN and "had not ended after 1 s" in error["message"]
    assert error["data"] == {"line": ["verify"]}
    assert not beating(beat) or stopped(beat)


def _cancelled(folder: Path, began: Path, then: Callable[[], Any]) -> Any:
    """Run a job, cancel it once `began` is there, and give what `then` says at the answer."""

    async def run() -> Any:
        job = jobs.Asked("verify", [], folder, LIMIT, False)
        running = asyncio.ensure_future(jobs.run(job, lambda _method, _params: None))
        until = time.monotonic() + LIMIT
        while not began.is_file():
            assert time.monotonic() < until and not running.done()
            await asyncio.sleep(0.05)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        return then()

    return asyncio.run(run())


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere the command alone is waited for")
def test_a_cancel_is_answered_once_what_was_being_written_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows ends a program that is writing once that write is done. On GitHub's machines the
    analysis's program wrote once more after the answer, up to a second later, in 4 of 100 jobs
    stopped at their limit. Here a program below the command writes one large piece after
    another."""
    written = tmp_path / "written"
    command = [sys.executable, "-c", BELOW, WRITES, str(written)]
    monkeypatch.setattr(jobs, "interpreter", lambda: command)
    began = written.with_name("written.pid")
    end, watched = process_tree.Job.end, []

    def seen(job: process_tree.Job, process: subprocess.Popen) -> None:
        if not watched:
            watched.append(Watched(int(began.read_text())))
        end(job, process)

    monkeypatch.setattr(process_tree.Job, "end", seen)
    try:
        assert _cancelled(tmp_path, began, lambda: watched[0].ended(0))
    finally:
        for one in watched:
            one.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere the command alone is waited for")
def test_a_program_started_as_the_job_is_ended_is_ended_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A program that comes into the job just after it was ended was not told to end: the job is
    ended again while it holds one. Here the first end reaches the command alone."""
    beat = tmp_path / "beat.txt"
    command = [sys.executable, "-c", ONCE_IN_ITS_JOB + ENDLESS.format(beat=str(beat))]
    monkeypatch.setattr(jobs, "interpreter", lambda: command)
    end, asked = process_tree.Job.end, []

    def first_the_command(job: process_tree.Job, process: subprocess.Popen) -> None:
        asked.append(job)
        if len(asked) == 1:
            process.kill()
        else:
            end(job, process)

    monkeypatch.setattr(process_tree.Job, "end", first_the_command)
    size = _cancelled(tmp_path, beat, lambda: beat.stat().st_size)
    assert len(asked) > 1
    time.sleep(1)
    assert beat.stat().st_size == size


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere the command alone is waited for")
def test_what_a_command_left_running_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command that ended on its own just before its job was cancelled: the browser it opened
    is left, and the answer does not wait for it."""
    monkeypatch.setattr(jobs, "interpreter", lambda: [sys.executable, "-c", OPENS])

    async def stopped_after() -> tuple[int, int]:
        child, group = await jobs._start(jobs.Asked("next", [], tmp_path, 60, False))
        await child.wait()
        assert group is not None
        left = group.running()
        await asyncio.wait_for(jobs._stop(child, group), jobs.ENDING / 3)
        await asyncio.sleep(0.5)  # Long enough for one that was told to end to have ended.
        still = group.running()
        while group.running():  # It would hold the folder.
            group.end(child._transport.get_extra_info("subprocess"))
            await asyncio.sleep(0.02)
        return left, still

    left, still = asyncio.run(stopped_after())
    assert left and still


def test_a_second_job_in_a_folder_is_refused_and_one_elsewhere_runs(
    served: Serve, project: Path, tmp_path: Path
) -> None:
    """A second job in a paper where one runs is refused, naming it (Basile, 2026-12-19), whichever
    way the folder is written, and whichever folder of the paper it is given; a job in another
    folder runs beside it."""
    beat = endless(project, tmp_path)
    first = served.start("run", command="verify", folder=str(project))
    served.until(lambda: beating(beat), "the analysis's program starting")
    again = served.ask("run", command="next", folder=str(project / "analysis" / ".."))
    assert again["error"]["code"] == jobs.BUSY
    running = {"id": first, "command": "verify", "folder": str(project.resolve())}
    assert again["error"]["data"] == running
    below = served.ask("run", command="next", folder=str(project / "analysis"))
    assert (below["error"]["code"], below["error"]["data"]) == (jobs.BUSY, running)
    # `line` starts nothing, so it answers all the same.
    shown = served.ask("line", command="next", folder=str(project))
    assert shown["result"]["line"][:1] == ["next"], shown
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert through_serve(served, "next", {}, elsewhere)[0]["exit"] == 0
    served.cancel(first)
    assert served.answer(first)["error"]["code"] == -32800


def test_a_cancel_then_exit_at_once_still_stop_every_program(project: Path, tmp_path: Path) -> None:
    """A front end closing down cancels its job, then sends `shutdown` and `exit` at once. The
    stop lists the processes below the command and stops them with no wait between, so the
    second cancel `exit` gives the job does not end the stop before anything is stopped (round 1
    of #1192)."""
    server = Serve()
    beat = endless(project, tmp_path)
    asked = server.start("run", command="verify", folder=str(project))
    server.until(lambda: beating(beat), "the analysis's program starting")
    server.cancel(asked)
    assert server.end() == 0
    assert stopped(beat)


def test_exit_stops_every_job_still_running(project: Path, tmp_path: Path) -> None:
    server = Serve()
    beat = endless(project, tmp_path)
    server.start("run", command="verify", folder=str(project))
    server.until(lambda: beating(beat), "the analysis's program starting")
    assert server.end() == 0
    assert stopped(beat)


# --------------------------------------------------- a folder on a computer that is off


#: Seconds a folder named `away` is looked for where nothing ends it: as long as a test may take
#: to see that nothing else waits, and less than Windows takes for a computer that is off.
HELD = 30.0
#: Read by `serve`'s Python as it starts, as its `sitecustomize`. A folder named `away` is looked
#: for until the file `AWAY` names is there. Each look is a dot in the file beside it, and one
#: that has ended a dot in another.
AWAY = f"""import os, pathlib, time
looks = pathlib.Path.stat


def stat(self, *given, **named):
    if self.name == "away":
        end = time.monotonic() + {HELD}
        with open(os.environ["AWAY"] + ".looks", "a") as seen:
            seen.write(".")
        while not os.path.exists(os.environ["AWAY"]) and time.monotonic() < end:
            time.sleep(0.02)
        with open(os.environ["AWAY"] + ".ended", "a") as seen:
            seen.write(".")
    return looks(self, *given, **named)


pathlib.Path.stat = stat
"""


class Away(Serve):
    """A `serve` that waits for the folder `folder`, until `found` is called."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = tmp_path / "away"
        self.until_there = tmp_path / "there"
        self.looks = tmp_path / "there.looks"
        self.ended = tmp_path / "there.ended"
        site = tmp_path / "site"
        site.mkdir()
        (site / "sitecustomize.py").write_text(AWAY, encoding="utf-8")
        path = os.pathsep.join(filter(None, [str(site), os.environ.get("PYTHONPATH")]))
        super().__init__({"PYTHONPATH": path, "AWAY": str(self.until_there)})
        self.ask("capabilities")  # imports every gate, so that nothing below waits for that

    def looked(self) -> int:
        return len(self.looks.read_text(encoding="utf-8")) if self.looks.is_file() else 0

    def run_there(self) -> int:
        """Ask for a run in the folder, and return once it is being looked for."""
        asked = self.start("run", command="next", folder=str(self.folder))
        self.until(lambda: self.looked(), "the folder being looked for")
        return asked

    def found(self) -> None:
        self.until_there.touch()


@pytest.fixture
def away(tmp_path: Path):
    server = Away(tmp_path)
    yield server
    server.found()
    if server.process.poll() is None:
        server.process.kill()
        server.process.wait(timeout=LIMIT)


@pytest.mark.parametrize("asking", ["run", "line"])
def test_a_folder_that_is_away_holds_up_no_other_request(
    away: Away, project: Path, tmp_path: Path, asking: str
) -> None:
    """Windows takes about 43 seconds to say that a computer that is off has no such folder.
    `serve` answered nothing meanwhile: a check could not be stopped, and the app stood still."""
    beat = endless(project, tmp_path)
    check = away.start("run", command="verify", folder=str(project))
    away.until(lambda: beating(beat), "the analysis's program starting")
    waits = away.start(asking, command="next", folder=str(away.folder))
    away.until(lambda: away.looked(), "the folder being looked for")
    assert away.ask("line", command="next")["result"] == {"line": ["next"]}
    away.cancel(check)
    assert away.answer(check)["error"]["code"] == -32800
    assert stopped(beat)
    assert waits not in away.answers, "the folder was still being looked for"
    away.found()
    error = away.answer(waits)["error"]
    assert error["code"] == -32602 and "is not a folder" in error["message"]


def test_a_stop_ends_the_wait_for_a_folder_that_is_away(away: Away) -> None:
    asked = away.run_there()
    away.cancel(asked)
    assert away.answer(asked)["error"]["code"] == -32800
    assert not away.ended.exists(), "it waited for the look to end"
    # Asked for again while the system still looks, it is not looked for a second time.
    away.folder.mkdir()
    again = away.start("run", command="next", folder=str(away.folder))
    assert away.ask("line", command="next")["result"] == {"line": ["next"]}
    assert away.looked() == 1
    away.found()
    assert away.answer(again)["result"]["exit"] == 0


def test_exit_does_not_wait_for_a_folder_that_is_away(away: Away) -> None:
    away.run_there()
    assert away.end() == 0
    assert not away.ended.exists(), "it waited for the look to end"


def test_of_two_runs_in_a_folder_looked_for_the_first_is_the_one_that_runs(away: Away) -> None:
    away.folder.mkdir()
    first = away.run_there()
    second = away.start("run", command="next", folder=str(away.folder))
    assert away.ask("line", command="next")["result"] == {"line": ["next"]}
    away.found()
    error = away.answer(second)["error"]
    assert (error["code"], error["data"]["id"]) == (jobs.BUSY, first)
    assert away.answer(first)["result"]["exit"] == 0


def test_a_folder_the_system_cannot_reach_is_refused_with_what_it_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A network that is down is an error of the system's, which was answered as a fault of the
    engine, or, from Python 3.14, as a folder that is not there."""

    def unreachable(_self: Path, **_named: Any) -> os.stat_result:
        raise OSError(22, "The network location cannot be reached")

    asked = jobs.asked({"command": "next", "folder": "//computer/share"})
    with monkeypatch.context() as patched:
        patched.setattr(Path, "stat", unreachable)
        with pytest.raises(jobs.JsonRpcInvalidParams, match="network location cannot be reached"):
            asyncio.run(jobs.placed(asked))


@pytest.mark.parametrize("name", ["missing", "file.txt", "file.txt/below", "nul\0"])
def test_what_is_no_folder_is_refused_as_none(tmp_path: Path, name: str) -> None:
    (tmp_path / "file.txt").write_text("a file\n", encoding="utf-8")
    asked = jobs.asked({"command": "next", "folder": f"{tmp_path}/{name}"})
    with pytest.raises(jobs.JsonRpcInvalidParams, match="is not a folder"):
        asyncio.run(jobs.placed(asked))


def test_a_folder_left_out_is_the_one_serve_was_started_in_as_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resolved, a mapped drive became its share, which a `.cmd` a job starts cannot run in
    (round 1 of #1284)."""
    monkeypatch.setattr(jobs, "_look", lambda folder: folder / "where it was looked for")
    assert asyncio.run(jobs.placed(jobs.asked({"command": "next"}))).folder == Path.cwd()


def test_those_who_wait_for_one_folder_are_answered_in_the_order_they_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whenever the look ends, and with one who asked first gone: a second run that came just as
    it ended could be the one that ran."""
    there = threading.Event()
    monkeypatch.setattr(jobs, "_look", lambda folder: there.wait(30) and folder)
    asked = jobs.asked({"command": "next", "folder": str(tmp_path)})
    order: list[int] = []

    async def wait(number: int) -> None:
        await jobs.placed(asked)
        order.append(number)

    async def all_of_them() -> None:
        waiting = [asyncio.ensure_future(wait(0)), asyncio.ensure_future(wait(1))]
        await asyncio.sleep(0)
        waiting[0].cancel()
        there.set()
        time.sleep(0.2)  # the look has ended, and the loop has not heard of it yet
        waiting += [asyncio.ensure_future(wait(2)), asyncio.ensure_future(wait(3))]
        await asyncio.gather(*waiting, return_exceptions=True)

    asyncio.run(asyncio.wait_for(all_of_them(), 30))
    assert order == [1, 2, 3] and not jobs._LOOKED_FOR


def test_a_look_nobody_waits_for_any_more_says_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """asyncio logs an error nobody asked for, and from Python 3.14 one that was asked for too,
    and `serve`'s log is the front end's to show."""
    there = threading.Event()
    refused = jobs.JsonRpcInvalidParams("no folder")
    monkeypatch.setattr(jobs, "_look", lambda _folder: there.wait(30) and refused)

    async def given_up() -> None:
        job = jobs.asked({"command": "next", "folder": str(tmp_path)})
        waiting = asyncio.ensure_future(jobs.placed(job))
        await asyncio.sleep(0)
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)
        there.set()
        while jobs._LOOKED_FOR:
            await asyncio.sleep(0.01)

    asyncio.run(asyncio.wait_for(given_up(), 30))
    gc.collect()
    assert not caplog.records


def test_a_folder_is_looked_for_again_where_no_thread_could_be_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The system can refuse one. The folder was then said to be looked for, by nobody, and each
    later request that named it waited for ever (the security review of #1284)."""

    def start(_self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    asked = jobs.asked({"command": "next", "folder": str(tmp_path)})
    with monkeypatch.context() as patched, pytest.raises(RuntimeError, match="new thread"):
        patched.setattr(threading.Thread, "start", start)
        asyncio.run(jobs.placed(asked))
    found = asyncio.run(asyncio.wait_for(jobs.placed(asked), 30))
    assert found.folder == tmp_path.resolve()


# ---------------------------------------------------------------- what is refused


@pytest.mark.parametrize(
    ("params", "said"),
    [
        ({"command": "nothing"}, "no command is named 'nothing'"),
        ({"command": "hook"}, "no command is named 'hook'"),
        ({"command": "check", "values": {"json": "yes"}}, "json: 'yes' is not of type 'boolean'"),
        ({"command": "check", "values": {"loud": True}}, "values: Additional properties"),
        ({"command": "check", "folder": "no such folder"}, "is not a folder"),
        ({"command": "check", "limit": 0}, "is no number of seconds"),
        ({"command": "check", "limit": True}, "is no number of seconds"),
        # Read as the option it names, it had the audit send the references, where the values
        # asked for no lookup and nobody was asked (security reading of #1245).
        ({"command": "audit", "values": {"paper": ["a.md"], "against": ["results", "--lookup"]}},
         "against: '--lookup' would be read as an option"),
    ],
)
def test_a_job_that_cannot_be_run_is_refused_with_what_is_wrong(
    served: Serve, params: dict, said: str
) -> None:
    error = served.ask("run", **params)["error"]
    assert error["code"] == -32602 and said in error["message"]


def test_run_without_an_object_is_refused(served: Serve) -> None:
    assert served.ask("run")["error"]["code"] == -32602


# ---------------------------------------------------------------- what is passed on


def _passed_on(data: bytes, stream: str = "stdout", keep: bool = True) -> tuple[list, list]:
    said: list[tuple[str, dict]] = []
    kept: list[str] | None = [] if keep else None

    async def read() -> None:
        reader = asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        await jobs._pass_on(reader, stream, lambda method, one: said.append((method, one)), kept)

    asyncio.run(read())
    return said, kept or []


def test_output_is_passed_on_whole_though_a_line_is_longer_than_a_read() -> None:
    """A line longer than one read (`--json`'s report can be) comes in pieces, a character that
    a read cuts in two is whole, and output that ends without a line break is not lost."""
    text = "é" * (jobs.CHUNK + 7) + "\nnext line\r\nlast"
    said, kept = _passed_on(text.encode("utf-8"))
    assert "".join(one["text"] for _method, one in said) == text == "".join(kept)
    assert {method for method, _one in said} == {jobs.OUTPUT}
    assert [one["text"] for _method, one in said][-2:] == ["next line\r\n", "last"]


def test_only_a_marked_line_that_holds_a_step_is_taken_for_one() -> None:
    mark = progress.MARK
    data = (f'{mark}{{"step": "read", "done": 0, "total": 0}}\r\n{mark}not a step\n'
            f'{mark}["read"]\nplain\n').encode()  # fmt: skip
    said, _kept = _passed_on(data, "stderr", keep=False)
    assert said[0] == (jobs.STEP, {"step": "read", "done": 0, "total": 0})
    assert [one["text"] for method, one in said[1:]] == [
        f"{mark}not a step\n", f'{mark}["read"]\n', "plain\n"
    ]
    on_stdout, _kept = _passed_on(data, "stdout")
    assert {method for method, _one in on_stdout} == {jobs.OUTPUT}
