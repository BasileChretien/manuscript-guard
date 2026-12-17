"""The language server's warm spare: a child that imports the tool before the run it is for,
and waits to be told to check (src/manuscript_guard/editor/spare.py, design page of the
language server, "A warm spare").

A spare's check is the one a new process gives; a spare is used once; a run never waits for a
spare's imports; a spare that ended, or whose tool was installed again, hands the run to a new
process; the limit runs from the word; and a spare whose server is gone runs nothing.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from manuscript_guard.editor import runs, spare

#: A spare as the server sees one, for the run's side of it. Its mode, the second argument:
#: `warm` says it is ready at once; `later` once the file `warm-now` is in the root; `warns`
#: says something first, as a module may on import; `dies` ends at once, saying why; `stale`
#: ends as a spare whose tool was installed again; `vanishes` ends at the word having written
#: nothing, as one ended from outside while it waited; `hangs` never answers the word.
STAND_IN = r"""
import json, pathlib, sys, time
root, mode = pathlib.Path(sys.argv[1]), sys.argv[2]
if mode == "dies":
    print("an import that broke", file=sys.stderr, flush=True)
    sys.exit(3)
if mode == "later":
    for _ in range(1200):
        if (root / "warm-now").exists():
            break
        time.sleep(0.05)
if mode == "warns":
    print("a warning at import", file=sys.stderr, flush=True)
print("ready", file=sys.stderr, flush=True)
word = sys.stdin.buffer.readline().decode()
if mode == "stale":
    print("manuscript-guard: installed again since this check's process started", file=sys.stderr)
    sys.exit(75)
if mode == "vanishes":
    sys.exit(1)
if mode == "hangs":
    time.sleep(60)
print(json.dumps({"findings": [], "by": "spare", "word": word}))
"""

#: A check in a process of its own, for the run's side of it.
NEW = "import json; print(json.dumps({'findings': [], 'by': 'new'}))"


@pytest.fixture
def stood_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "command", lambda python, root: [python, "-c", NEW])

    def spare_command(python: str, root: Path) -> list[str]:
        return [python, "-c", STAND_IN, str(root), root.name]

    monkeypatch.setattr(runs, "spare_command", spare_command)


async def _until(test: object, *, tries: int = 1200) -> None:
    for _ in range(tries):
        if test():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("not reached in a minute")


# ------------------------------------------------------------------ the run's side


def test_a_warm_spare_runs_the_check_once_told_to(tmp_path: Path, stood_in: None) -> None:
    async def scenario() -> runs.Outcome:
        waiting = await runs.start_spare(tmp_path / "warm")
        assert waiting is not None
        await _until(lambda: waiting.warm)
        assert runs.take(waiting) == (waiting, None)
        outcome = await runs.run_check(tmp_path, warm=waiting)
        assert waiting.child.returncode == 0
        return outcome

    outcome = asyncio.run(scenario())
    assert outcome.report == {"findings": [], "by": "spare", "word": "check\n"}


def test_a_spare_still_importing_is_kept_and_the_run_starts_its_own_process(
    tmp_path: Path, stood_in: None
) -> None:
    root = tmp_path / "later"
    root.mkdir()

    async def scenario() -> tuple[runs.Outcome, runs.Outcome]:
        waiting = await runs.start_spare(root)
        assert waiting is not None
        assert runs.take(waiting) == (None, waiting)
        now = await runs.run_check(root, warm=None)
        (root / "warm-now").write_text("", encoding="utf-8")
        await _until(lambda: waiting.warm)
        assert runs.take(waiting) == (waiting, None)
        then = await runs.run_check(root, warm=waiting)
        return now, then

    now, then = asyncio.run(scenario())
    assert now.report == {"findings": [], "by": "new"}
    assert then.report is not None and then.report["by"] == "spare"


def test_what_a_spare_says_before_it_is_ready_comes_first_in_its_run_s_log(
    tmp_path: Path, stood_in: None
) -> None:
    """A module that warns on import writes the warning before `ready`, as it would at the
    start of a new process's error output."""

    async def scenario() -> runs.Outcome:
        waiting = await runs.start_spare(tmp_path / "warns")
        assert waiting is not None
        await _until(lambda: waiting.warm or waiting.gone)
        assert waiting.warm
        return await runs.run_check(tmp_path, warm=waiting)

    outcome = asyncio.run(scenario())
    assert outcome.report is not None and outcome.report["by"] == "spare"
    assert outcome.log.splitlines()[0] == "a warning at import"
    assert outcome.said == "a warning at import"


def test_a_spare_that_ended_before_its_run_is_not_used_and_the_log_says_why(
    tmp_path: Path, stood_in: None
) -> None:
    async def scenario() -> str:
        waiting = await runs.start_spare(tmp_path / "dies")
        assert waiting is not None
        await _until(lambda: waiting.gone)
        assert runs.take(waiting) == (None, None)
        return await runs.ended(waiting)

    said = asyncio.run(scenario())
    assert said == "a spare check process ended before its run (code 3): an import that broke"


def test_a_spare_whose_tool_was_installed_again_hands_the_run_to_a_new_process(
    tmp_path: Path, stood_in: None
) -> None:
    async def scenario() -> runs.Outcome:
        waiting = await runs.start_spare(tmp_path / "stale")
        assert waiting is not None
        await _until(lambda: waiting.warm)
        return await runs.run_check(tmp_path, warm=waiting)

    outcome = asyncio.run(scenario())
    assert outcome.report == {"findings": [], "by": "new"}
    assert "installed again" in outcome.log


def test_a_spare_that_ended_unseen_while_it_waited_hands_the_run_to_a_new_process(
    tmp_path: Path, stood_in: None
) -> None:
    """Ended from outside, by the system or the author, before the server saw it end: it wrote
    nothing after `ready`, so no check ran in it."""

    async def scenario() -> runs.Outcome:
        waiting = await runs.start_spare(tmp_path / "vanishes")
        assert waiting is not None
        await _until(lambda: waiting.warm)
        return await runs.run_check(tmp_path, warm=waiting)

    outcome = asyncio.run(scenario())
    assert outcome.report == {"findings": [], "by": "new"}


def test_a_spare_s_limit_runs_from_the_word_and_a_spare_past_it_is_ended(
    tmp_path: Path, stood_in: None
) -> None:
    async def scenario() -> tuple[runs.Outcome, int | None]:
        waiting = await runs.start_spare(tmp_path / "hangs")
        assert waiting is not None
        await _until(lambda: waiting.warm)
        outcome = await runs.run_check(tmp_path, limit=0.5, warm=waiting)
        return outcome, waiting.child.returncode

    outcome, code = asyncio.run(scenario())
    assert outcome.report is None
    assert outcome.said.endswith("it had not ended after 0.5 seconds")
    assert code is not None


@pytest.mark.parametrize("mode", ["later", "warm"])
def test_a_spare_let_go_is_ended_and_its_pipes_read_to_their_end(
    tmp_path: Path, stood_in: None, mode: str
) -> None:
    """Still importing, or waiting for the word, as the server shuts down."""
    root = tmp_path / mode
    root.mkdir()

    async def scenario() -> runs.Spare:
        waiting = await runs.start_spare(root)
        assert waiting is not None
        if mode == "warm":
            await _until(lambda: waiting.warm)
        await runs.end(waiting)
        return waiting

    ended = asyncio.run(scenario())
    assert ended.child.returncode is not None
    assert ended.child.stdout.at_eof() and ended.child.stderr.at_eof()


# ----------------------------------------------------------------- the spare's side

#: `spare.serve` in a process of its own, with `cli.main` stood in for by a run that says what
#: it was given: its command line, its standard input and its folder.
SERVED = r"""
import json, os, pathlib, sys
from manuscript_guard.editor import spare
package = pathlib.Path(sys.argv[2])
stamp = tuple(json.loads(sys.argv[3]))
def run():
    print(json.dumps({"argv": sys.argv, "input": sys.stdin.read(), "cwd": os.getcwd()}))
    return 0
sys.exit(spare.serve(sys.argv[1], sys.stdin.buffer, package=package, stamp=stamp, run=run))
"""


def _served(tmp_path: Path, stamp: tuple[int, int] | None = None) -> subprocess.Popen:
    root = tmp_path / "paper"
    root.mkdir(exist_ok=True)
    package = tmp_path / "__init__.py"
    if stamp is None:
        package.write_text("__version__ = '1'\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(exist_ok=True)
    stamp = spare.stamp_of(package) if stamp is None else stamp
    return subprocess.Popen(
        [sys.executable, "-c", SERVED, str(root), str(package), json.dumps(stamp)],
        cwd=elsewhere,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def test_a_told_spare_runs_check_as_python_m_would_in_the_project_with_no_input(
    tmp_path: Path,
) -> None:
    """The server's pipe stays open after the word: a check that read its input would wait on
    it, where a new process's is the null device."""
    served = _served(tmp_path)
    try:
        served.stdin.write(spare.WORD)
        served.stdin.flush()
        code = served.wait(timeout=120)
        printed, complained = served.stdout.read(), served.stderr.read()
    finally:
        served.kill()
        served.communicate()
    assert code == 0, complained
    assert complained.decode().split() == [spare.READY]
    given = json.loads(printed)
    root = tmp_path / "paper"
    assert given["argv"] == [str(tmp_path / "__main__.py"), "check", "--json", str(root)]
    assert given["input"] == ""
    assert os.path.samefile(given["cwd"], root)


def test_a_spare_whose_input_closes_runs_nothing(tmp_path: Path) -> None:
    """The server ended, or let the spare go: its end of the pipe closed."""
    printed, complained = _served(tmp_path).communicate(timeout=120)
    assert printed == b""
    assert complained.decode().split() == [spare.READY]


@pytest.mark.parametrize("again", ["written again", "moved away"])
def test_a_spare_whose_package_was_installed_again_runs_nothing_and_says_so(
    tmp_path: Path, again: str
) -> None:
    """An installer writes every file of the package again, or, as `uv tool` may, puts the
    package somewhere else and removes the old one."""
    package = tmp_path / "__init__.py"
    package.write_text("__version__ = '1'\n", encoding="utf-8")
    stamp = spare.stamp_of(package)
    if again == "written again":
        package.write_text("__version__ = '1.1'\n", encoding="utf-8")
    else:
        package.unlink()
    served = _served(tmp_path, stamp)
    printed, complained = served.communicate(spare.WORD, timeout=120)
    assert served.returncode == spare.STALE
    assert printed == b""
    assert "installed again" in complained.decode()


# --------------------------------------------------------------------- the real thing


def test_a_spare_s_check_is_the_one_a_new_process_gives(project: Path) -> None:
    """The example checked in a new process, then in a spare that imported the whole tool while
    it waited, and whose project's folder was moved and moved back meanwhile: the same report.
    """

    async def scenario() -> tuple[runs.Outcome, runs.Outcome]:
        new = await runs.run_check(project)
        waiting = await runs.start_spare(project)
        assert waiting is not None
        await asyncio.wait_for(waiting.ready, runs.LIMIT)
        assert waiting.warm, await runs.ended(waiting)
        moved = project.with_name("moved")
        project.rename(moved)
        moved.rename(project)
        warm = await runs.run_check(project, warm=waiting)
        assert waiting.child.returncode is not None
        return new, warm

    new, warm = asyncio.run(scenario())
    assert new.report is not None, new.said
    assert warm.report is not None, warm.said
    assert warm.report["findings"] == new.report["findings"]
    assert warm.report.get("stage") == new.report.get("stage")


# ------------------------------------------------------------------ the server's side


def test_each_run_after_the_first_goes_in_the_spare_the_last_one_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first run starts its own process and a spare beside it; a warm spare is used once,
    and the next one starts once its run has ended; one still importing is kept; one that
    ended is said in the log and replaced."""
    pytest.importorskip("pygls")
    from manuscript_guard.editor import server

    class Waiting:
        def __init__(self) -> None:
            self.warm = self.gone = False

    made: list[Waiting] = []
    #: The spare each run was given, and how many spares had been started when it began.
    given: list[tuple[Waiting | None, int]] = []

    async def start_spare(_root: Path) -> Waiting:
        made.append(Waiting())
        return made[-1]

    async def run_check(_root: Path, *, warm: Waiting | None = None) -> runs.Outcome:
        given.append((warm, len(made)))
        return runs.Outcome({"findings": []})

    async def ended(_gone: Waiting) -> str:
        return "it ended"

    monkeypatch.setattr(runs, "start_spare", start_spare)
    monkeypatch.setattr(runs, "run_check", run_check)
    monkeypatch.setattr(runs, "ended", ended)

    class Server:
        logged: list[str] = []

        def window_log_message(self, params: object) -> None:
            self.logged.append(params.message)

    editor = server.Editor(Server())
    project = server.Project(tmp_path)

    async def scenario() -> None:
        await editor.run(project)  # its own process, and the next run's spare beside it
        assert given == [(None, 1)] and project.spare is made[0] and len(made) == 1
        made[0].warm = True
        await editor.run(project)  # in the spare; the next starts once the run has ended
        assert given[-1] == (made[0], 1) and project.spare is made[1] and len(made) == 2
        await editor.run(project)  # the spare is still importing: kept
        assert given[-1] == (None, 2) and project.spare is made[1] and len(made) == 2
        made[1].gone = True
        await editor.run(project)  # it ended: said, and replaced beside the run
        assert given[-1] == (None, 3) and project.spare is made[2] and len(made) == 3

    asyncio.run(scenario())
    assert Server.logged == [f"{tmp_path}: it ended"]
