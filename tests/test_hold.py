"""One command at a time in a paper, whether `serve` runs it for a person or `mcp` for an agent
(`hold`). Each case that waits has the lock taken by another process, or by another holder here,
which the system keeps apart as it does two processes.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from manuscript_guard import hold
from manuscript_guard.hold import AGENT, PERSON, Held, Holder

#: Seconds for what should come at once, on a runner that is busy.
SOON = 60


@pytest.fixture(autouse=True)
def _its_own_locks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "holds"))


def _run(talk) -> None:
    asyncio.run(asyncio.wait_for(talk(), SOON))


class Command:
    """A command that has the paper from `started` until it is told to end."""

    def __init__(self, name: str, by: str, order: list[str], paper: str = "paper",
                 limit: float | None = None) -> None:  # fmt: skip
        self.waited_for: list[Holder] = []
        self.started, self._end = asyncio.Event(), asyncio.Event()
        self.task = asyncio.ensure_future(self._work(name, by, order, paper, limit))

    async def _work(self, name, by, order, paper, limit) -> None:
        async with hold.of(paper, name, by, waiting=self.waited_for.append, limit=limit):
            order.append(name)
            self.started.set()
            await self._end.wait()

    async def end(self) -> None:
        self._end.set()
        await self.task


async def _waits(command: Command) -> None:
    while not command.waited_for:
        await asyncio.sleep(0.01)
    assert not command.started.is_set()


def test_a_tool_waits_for_the_person_s_command_and_then_runs() -> None:
    async def talk() -> None:
        order: list[str] = []
        check = Command("check", PERSON, order)
        await check.started.wait()
        tool = Command("trace", AGENT, order)
        await _waits(tool)
        assert tool.waited_for == [Holder("check", PERSON)]
        await check.end()
        await tool.started.wait()
        await tool.end()
        assert order == ["check", "trace"]

    _run(talk)


def test_the_person_s_command_goes_before_every_tool_that_waits() -> None:
    """Three tools were waiting before the person pressed Check. Broken so that a tool takes the
    paper without asking whether a person waits, one of the three goes first."""

    async def talk() -> None:
        order: list[str] = []
        running = Command("audit", AGENT, order)
        await running.started.wait()
        tools = [Command(f"tool{n}", AGENT, order) for n in range(3)]
        for tool in tools:
            await _waits(tool)
        check = Command("check", PERSON, order)
        await _waits(check)
        await asyncio.sleep(3 * hold.LOOK)  # each tool looks again, and finds the person waiting
        assert check.waited_for == [Holder("audit", AGENT)]
        await running.end()
        await check.started.wait()
        await asyncio.sleep(3 * hold.LOOK)
        assert order == ["audit", "check"]
        await check.end()
        await asyncio.gather(*(tool.end() for tool in tools))  # in whatever order they run
        assert sorted(order[2:]) == ["tool0", "tool1", "tool2"]

    _run(talk)


def test_two_tools_never_have_the_paper_together() -> None:
    async def talk() -> None:
        inside = most = 0

        async def work(n: int) -> None:
            nonlocal inside, most
            async with hold.of("paper", f"tool{n}", AGENT if n % 3 else PERSON):
                inside += 1
                most = max(most, inside)
                await asyncio.sleep(0.02)
                inside -= 1

        done = await asyncio.gather(*(work(n) for n in range(9)), return_exceptions=True)
        assert most == 1
        assert all(one is None or isinstance(one, Held) for one in done) and done.count(None) >= 6

    _run(talk)


def test_a_second_command_of_the_person_s_is_refused_at_once() -> None:
    async def talk() -> None:
        order: list[str] = []
        first = Command("build", PERSON, order)
        await first.started.wait()
        with pytest.raises(Held) as refused:
            async with hold.of("paper", "check", PERSON):
                raise AssertionError("both have the paper")
        assert refused.value.holder == Holder("build", PERSON)
        # And so is one where another of theirs already waits for a tool.
        await first.end()
        tool = Command("trace", AGENT, order)
        await tool.started.wait()
        waiting = Command("import", PERSON, order)
        await _waits(waiting)
        with pytest.raises(Held) as refused:
            async with hold.of("paper", "check", PERSON):
                raise AssertionError("both have the paper")
        assert refused.value.holder == Holder("import", PERSON)
        await tool.end()
        await waiting.end()

    _run(talk)


def test_a_command_that_waits_is_not_passed_by_another_window_s() -> None:
    """The tool ends just as the second is asked for: the one that waited has the paper, and the
    second is refused. Taking the paper before asking who waits gave it to the second, and the
    first was refused after its wait."""

    async def talk() -> None:
        order: list[str] = []
        tool = Command("trace", AGENT, order)
        await tool.started.wait()
        first = Command("import", PERSON, order)
        await _waits(first)
        await tool.end()  # `first` looks again in a moment, and the paper is free until then
        with pytest.raises(Held) as refused:
            async with hold.of("paper", "check", PERSON):
                raise AssertionError("the second went before the one that waited")
        assert refused.value.holder == Holder("import", PERSON)
        await first.end()
        assert order == ["trace", "import"]

    _run(talk)


def test_two_papers_are_worked_in_side_by_side() -> None:
    async def talk() -> None:
        order: list[str] = []
        both = [Command("a", PERSON, order, "one"), Command("b", AGENT, order, "two")]
        for one in both:
            await one.started.wait()
        for one in both:
            await one.end()

    _run(talk)


def test_a_wait_that_is_stopped_or_has_lasted_leaves_the_place_to_the_next() -> None:
    async def talk() -> None:
        order: list[str] = []
        running = Command("audit", AGENT, order)
        await running.started.wait()
        stopped = Command("check", PERSON, order)
        await _waits(stopped)
        stopped.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stopped.task
        late = Command("bind", AGENT, order, limit=2 * hold.LOOK)
        with pytest.raises(Held) as refused:
            await late.task
        assert refused.value.holder == Holder("audit", AGENT)
        tool = Command("trace", AGENT, order)
        await _waits(tool)
        await running.end()
        await tool.started.wait()
        await tool.end()
        assert order == ["audit", "trace"]

    _run(talk)


#: Another program that takes the paper, says so and never ends.
TAKES = """import asyncio, sys, time
from manuscript_guard import hold
async def main():
    async with hold.of("paper", "verify", sys.argv[1]):
        print("taken", flush=True)
        time.sleep(600)
asyncio.run(main())
"""


@pytest.mark.parametrize("by", [PERSON, AGENT])
def test_a_program_that_is_killed_frees_the_paper(by: str) -> None:
    """The lock is the system's, so nothing has to be cleaned up after a program that ended
    without freeing it: a file that says who runs would hold the paper for ever."""
    other = subprocess.Popen([sys.executable, "-c", TAKES, by], stdout=subprocess.PIPE)
    assert other.stdout is not None

    async def talk() -> None:
        order: list[str] = []
        tool = Command("trace", AGENT, order)
        await _waits(tool)
        assert tool.waited_for == [Holder("verify", by)]
        other.kill()
        await tool.started.wait()
        await tool.end()
        async with hold.of("paper", "check", PERSON):
            pass

    try:
        assert other.stdout.readline().strip() == b"taken"
        _run(talk)
    finally:
        other.kill()
        other.wait(timeout=SOON)
        other.stdout.close()


def test_a_command_runs_where_the_system_gives_no_lock(tmp_path: Path, monkeypatch) -> None:
    """As every command did before there was a lock: a home folder that cannot be written in is
    no reason to refuse a person their check."""
    (tmp_path / "file").write_text("", encoding="utf-8")
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "file" / "holds"))

    async def talk() -> None:
        order: list[str] = []
        for by in (PERSON, AGENT):
            one = Command("check", by, order)
            await one.started.wait()
            await one.end()

    _run(talk)


def test_a_command_runs_where_the_system_names_no_home_folder(monkeypatch) -> None:
    """In a container under a user with no entry and no `HOME`, `Path.home` raises RuntimeError,
    and every command of `serve` and `mcp` ended there before it began (#1318, round 1)."""

    def none() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.delenv(hold.FOLDER)
    monkeypatch.setattr(Path, "home", none)

    async def talk() -> None:
        for by in (PERSON, AGENT):
            one = Command("check", by, [])
            await one.started.wait()
            await one.end()

    _run(talk)


def test_the_locks_are_where_every_application_sees_the_same_file(monkeypatch) -> None:
    """On Windows an application installed as a package is given a copy of AppData of its own, and
    on Linux one in a sandbox is given an `XDG_STATE_HOME` of its own."""
    monkeypatch.delenv(hold.FOLDER)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    where = hold.folder()
    assert where.is_relative_to(Path.home()) and "AppData" not in where.parts
    monkeypatch.setenv("XDG_STATE_HOME", str(Path.home() / "elsewhere"))
    assert hold.folder() == where


#: A program that a command starts and leaves running, as a browser it opens. It is given every
#: handle that can be passed on.
LEFT = "import sys; print('up', flush=True); sys.stdin.read()"


def test_a_program_a_command_leaves_running_does_not_keep_the_paper() -> None:
    left: list[subprocess.Popen] = []

    async def talk() -> None:
        async with hold.of("paper", "build", PERSON):
            left.append(subprocess.Popen([sys.executable, "-c", LEFT], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, close_fds=False))  # fmt: skip
            assert left[0].stdout.readline().strip() == b"up"
        async with hold.of("paper", "check", PERSON):
            assert left[0].poll() is None

    try:
        _run(talk)
    finally:
        for one in left:
            one.communicate(timeout=SOON)


# ------------------------------------------------------------------------ the two servers


SLEEPS = ("import pathlib, time; pathlib.Path('tool').touch()\n"
          "while not pathlib.Path('end').exists(): time.sleep(0.05)")  # fmt: skip


def _mcp(root: Path, monkeypatch, script: str):
    """`mcp`'s server here, its commands replaced by a script; `serve` beside it is a process of
    its own, whose commands are the engine's."""
    mcp = pytest.importorskip("mcp", reason="the mcp extra is not installed")
    from manuscript_guard.mcp_server import server
    from manuscript_guard.serve import jobs

    monkeypatch.setattr(jobs, "interpreter", lambda: [sys.executable, "-c", script])
    return mcp, server.build(root)


@pytest.fixture
def served():
    pytest.importorskip("pygls")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_serve import Serve

    server = Serve()
    yield server
    server.end()


def test_a_command_in_serve_waits_for_an_agent_s_tool_and_says_so(
    tmp_path: Path, monkeypatch, served
) -> None:
    """Two jobs in one folder, one from `mcp` and one from `serve`. Before, both ran."""
    paper = tmp_path / "paper"
    paper.mkdir()
    mcp, server = _mcp(paper, monkeypatch, SLEEPS)

    async def talk() -> None:
        async with mcp.Client(server) as client:
            tool = asyncio.ensure_future(client.call_tool("suggest_bindings", {}))
            while not (paper / "tool").exists():
                await asyncio.sleep(0.05)
            asked = served.start("run", command="next", folder=str(paper))
            while not served.notes_of(asked, "job/waiting"):
                await asyncio.sleep(0.05)
            assert [note["command"] for note in served.notes_of(asked, "job/waiting")] == ["bind"]
            # A second one of the person's is refused, as beside any job of theirs.
            again = await asyncio.to_thread(served.ask, "run", command="check", folder=str(paper))
            assert (again["error"]["code"], again["error"]["data"]["id"]) == (-32001, asked)
            assert not served.notes_of(asked, "job/output")
            assert not served.notes_of(asked, "job/begun")
            (paper / "end").touch()
            assert json.loads((await tool).content[0].text)["exit"] == 0
            answer = await asyncio.to_thread(served.answer, asked)
            assert answer["result"]["line"][:1] == ["next"], answer
            # Said once, so that a front end stops saying that the job waits.
            assert [set(note) for note in served.notes_of(asked, "job/begun")] == [{"id"}]
            free = await asyncio.to_thread(served.ask, "run", command="next", folder=str(paper))
            assert "result" in free and not served.notes_of(free["id"], "job/begun")

    asyncio.run(asyncio.wait_for(talk(), 5 * SOON))


def test_a_wait_for_a_tool_is_stopped_as_a_job_is(tmp_path: Path, monkeypatch, served) -> None:
    """And a job given a folder of the paper waits as one given the paper's own does."""
    (tmp_path / "paper.yaml").write_text("schema: manuscript-guard/paper/1\n", encoding="utf-8")
    (tmp_path / "analysis").mkdir()

    async def talk() -> None:
        async with hold.of(_key(tmp_path), "bind", AGENT):
            asked = served.start("run", command="next", folder=str(tmp_path / "analysis"))
            while not served.notes_of(asked, "job/waiting"):
                await asyncio.sleep(0.05)
            served.cancel(asked)
            answer = await asyncio.to_thread(served.answer, asked)
            assert answer["error"]["code"] == -32800

    asyncio.run(asyncio.wait_for(talk(), 5 * SOON))


def _key(folder: Path) -> str:
    from manuscript_guard.serve import jobs

    return jobs.folder_key(folder.resolve())


def test_serve_names_the_job_another_window_runs(tmp_path: Path, served) -> None:
    async def talk() -> None:
        async with hold.of(_key(tmp_path), "build", PERSON):
            again = await asyncio.to_thread(served.ask, "run", command="next",
                                            folder=str(tmp_path))  # fmt: skip
            assert again["error"]["code"] == -32001
            assert again["error"]["data"] == {"id": None, "command": "build",
                                              "folder": str(tmp_path.resolve())}  # fmt: skip

    asyncio.run(asyncio.wait_for(talk(), 5 * SOON))


def test_a_tool_waits_for_what_serve_runs_and_says_for_how_long_it_did(
    tmp_path: Path, monkeypatch
) -> None:
    mcp, server = _mcp(tmp_path, monkeypatch, "print('ran')")
    from manuscript_guard.mcp_server import server as module

    async def talk() -> None:
        said: list[str] = []

        async def told(_done, _total, message) -> None:
            said.append(message)

        async with mcp.Client(server) as client:
            async with hold.of(_key(tmp_path), "check", PERSON):
                call = asyncio.ensure_future(
                    client.call_tool("suggest_bindings", {}, progress_callback=told))  # fmt: skip
                while not said:
                    await asyncio.sleep(0.01)
                assert said == ["waiting for `check`, which runs in this paper"]
                assert not call.done()
            assert json.loads((await call).content[0].text)["text"].strip() == "ran"
            monkeypatch.setattr(module, "WAIT", 0)
            async with hold.of(_key(tmp_path), "check", PERSON):
                late = await client.call_tool("suggest_bindings", {})
            assert late.is_error and "nothing was run: `check` was" in late.content[0].text

    asyncio.run(asyncio.wait_for(talk(), 5 * SOON))


# ------------------------------------------------------------- one short thing at a time


def test_one_short_thing_is_done_at_a_time_in_a_paper_and_no_command_waits_for_it() -> None:
    with hold.alone("paper", "change"):
        with pytest.raises(Held) as held, hold.alone("paper", "change", limit=0.2):
            pass
        assert held.value.holder == Holder("change", PERSON)
        with hold.alone("another", "change", limit=0), hold.alone("paper", "other", limit=0):
            pass

        async def talk() -> None:
            async with hold.of("paper", "check", PERSON):
                pass

        _run(talk)
    with hold.alone("paper", "change", limit=0):
        pass


def test_a_short_thing_waits_for_the_one_another_program_does(tmp_path: Path) -> None:
    code = ("import sys\nfrom manuscript_guard import hold\n"
            "with hold.alone('paper', 'change'):\n    print('has it', flush=True)\n"
            "    sys.stdin.readline()\n")  # fmt: skip
    with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as other:  # fmt: skip
        assert other.stdout.readline().strip() == "has it"
        with pytest.raises(Held), hold.alone("paper", "change", limit=0.2):
            pass
        other.kill()
        with hold.alone("paper", "change", limit=SOON):
            pass


def test_what_is_done_alone_is_done_where_there_is_no_lock(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "file").write_text("", encoding="utf-8")
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "file" / "holds"))
    done = []
    with hold.alone("paper", "change", limit=0):
        done.append(1)
    assert done == [1]


def test_a_computer_first_asked_about_by_many_at_once_is_one(monkeypatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    together, replace = Barrier(4), hold.os.replace

    def slow(made, file) -> None:
        time.sleep(0.05)
        replace(made, file)

    def asks(_number: int) -> str:
        together.wait(SOON)
        return hold.computer()

    monkeypatch.setattr(hold.os, "replace", slow)
    with ThreadPoolExecutor(4) as pool:
        assert len({*pool.map(asks, range(4)), hold.computer()}) == 1


def test_a_computer_is_told_from_another_and_never_by_its_name(tmp_path: Path, monkeypatch) -> None:
    import hashlib
    import socket

    monkeypatch.setattr(socket, "gethostname", lambda: "ADAS-LAPTOP")
    this = hold.computer()
    assert hold.computer() == this and len(this) == 32 and int(this, 16) >= 0
    monkeypatch.setattr(socket, "gethostname", lambda: "dhcp-12.example.org")
    assert hold.computer() == this, "a name that changes with the network makes it no other"
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "another"))
    assert hold.computer() != this
    (tmp_path / "file").write_text("", encoding="utf-8")
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "file" / "holds"))
    named = hashlib.sha256(b"dhcp-12.example.org").hexdigest()
    assert hold.computer() == named[:32], "with nowhere to keep a number, it is its name's"
