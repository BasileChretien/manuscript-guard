"""Somebody else's paper and what reads for a model: the panel, the assistant and an agent's tools.

`test_confidential.py` holds the mark, the command line and the watch. Here each way to a provider
is counted: a stand-in takes the provider's place, and nothing may reach it, with the mark made
before the run, between the yes and the sending, and in the middle. And each tool of an agent is
called on a paper with an invented word, which no answer may hold. No provider is called.
"""

from __future__ import annotations

import ast
import asyncio
import shutil
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_model import Says  # noqa: E402
from test_assistant_tools import ALL, call, loop, proposes_none  # noqa: E402, F401
from test_assistant_turn import METHODS, Talk  # noqa: E402
from test_confidential import TEXT, WORD, _no_watch, theirs  # noqa: E402, F401
from test_review_run import (  # noqa: E402, F401
    MODEL_A,
    Providers,
    answer,
    configure,
    providers,
    readings,
    reply_text,
)
from test_serve_assistant import MODEL, App, lab, paper, served  # noqa: E402, F401

from manuscript_guard import confidential, streams  # noqa: E402
from manuscript_guard.agent_tools.folder import Folder, Outside  # noqa: E402
from manuscript_guard.agent_tools.tools import TOOLS, values  # noqa: E402
from manuscript_guard.cli import main  # noqa: E402
from manuscript_guard.confidential import MARK  # noqa: E402
from manuscript_guard.panel import client  # noqa: E402
from manuscript_guard.panel.client import CallFailed, HttpResponse  # noqa: E402
from manuscript_guard.panel.providers import known_providers, named_model  # noqa: E402
from manuscript_guard.serve import assistant_tools, jobs  # noqa: E402


def mark(folder: Path) -> None:
    (folder / MARK).write_bytes(b"")


@pytest.fixture
def holds_theirs(project: Path) -> Path:
    """The example, with a marked folder moved into its manuscript."""
    folder = project / "manuscript" / "a paper"
    (folder / f"{WORD}-files").mkdir(parents=True)
    mark(folder)
    for file in (folder / f"{WORD}.md", folder / f"{WORD}-files" / "v2.md"):
        file.write_bytes(TEXT.encode())
    return project


# ------------------------------------------------------------------------- the review panel


@pytest.mark.parametrize("flags", [("--run", "--yes"), ("--run", "--dry-run")])
@pytest.mark.parametrize("model", [MODEL_A, "ollama/a-model"])
def test_no_panel_reads_it_whatever_the_model(
    project: Path, providers: Providers, model: str, flags: tuple[str, ...],  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    configure(project, model)
    mark(project)
    assert main(["review", str(project), *flags]) == 2
    assert providers.requests == []
    out, err = capsys.readouterr()
    assert "somebody else's paper" in err and not out


@pytest.mark.parametrize("watched", [True, False])
@pytest.mark.parametrize("where", ["", "manuscript"])
def test_a_panel_stops_once_the_mark_is_made(
    project: Path, providers: Providers, where: str, watched: bool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """In the middle of a run of several calls: the one that was out is the last. Without the watch
    too, which stops at the first file that is read again."""
    if not watched:
        monkeypatch.setattr(confidential, "for_a_model", _no_watch)
    shutil.rmtree(project / "review")
    configure(project, MODEL_A)

    def marks(_request):
        mark(project / where)
        return answer(reply_text())

    providers.default = marks
    assert main(["review", str(project), "--run", "--yes"]) != 0
    assert len(providers.requests) == 1
    assert "somebody else's paper" in "".join(capsys.readouterr())


@pytest.mark.parametrize("watched", [True, False])
def test_a_mark_made_while_the_person_is_asked_sends_nothing(
    project: Path, providers: Providers, watched: bool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """Between the yes and the sending."""
    if not watched:
        monkeypatch.setattr(confidential, "for_a_model", _no_watch)
    shutil.rmtree(project / "review")
    configure(project, MODEL_A)

    def yes(*_asked) -> str:
        mark(project)
        return "yes"

    monkeypatch.setattr("builtins.input", yes)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    assert main(["review", str(project), "--run"]) != 0
    assert (project / MARK).exists(), "it was not asked"
    assert providers.requests == []
    assert "somebody else's paper" in "".join(capsys.readouterr())


def test_a_call_looks_again_before_each_try(tmp_path: Path) -> None:
    """Alone, with neither the command line nor the watch before it."""
    model, asked = named_model("mistral/x", known_providers({})), []

    def busy(request, _timeout):
        asked.append(request)
        return HttpResponse(429, {}, b"{}")

    def calls(sleep) -> CallFailed:
        with pytest.raises(CallFailed) as failed:
            client.call(model, client.build_body(model, "s", "u"), of=[tmp_path], key="k",
                        transport=busy, sleep=sleep)  # fmt: skip
        return failed.value

    assert calls(lambda _seconds: mark(tmp_path)).kind == "confidential" and len(asked) == 1
    failed = calls(lambda _seconds: None)
    assert failed.kind == "confidential" and "was not asked" in str(failed) and len(asked) == 1


# --------------------------------------------------------------------------- the assistant


def test_the_app_is_told_apart_that_no_assistant_reads_it(
    served, paper: Path, lab, theirs: Path  # noqa: F811
) -> None:  # fmt: skip
    """The model is one on this computer: there is no other door than the one made for it."""
    app = App(served, paper)
    lab.answers(Says(["Never said."]))
    mark(paper)
    asks = {"assistant/ask": {"model": MODEL}, "assistant/ask-letter": {"model": MODEL, "round": 1},
            "assistant/begin": {"model": MODEL}}  # fmt: skip
    for folder in (paper, theirs):
        for request, more in asks.items():
            error = served.ask(request, folder=str(folder), **more)["error"]
            assert error["code"] == jobs.CONFIDENTIAL, (request, error)
            assert error["data"] == {"why": "confidential", "folder": str(folder)}
            assert WORD not in error["message"]
    turn = served.answer(app.starts(address=lab.address))
    assert turn["error"]["code"] == jobs.CONFIDENTIAL and lab.bodies == []


def test_a_turn_stops_once_the_mark_is_made(tmp_path: Path) -> None:
    """While a tool ran, between two requests: what it read is not sent."""
    talk = Talk("chat", Says(calls=[METHODS]), Says(["Never."]))
    talk.now = replace(talk.now, folders=(tmp_path,))

    def reads(_given):
        mark(tmp_path)
        return assistant_tools.Given(TEXT)

    talk.answers[METHODS[0]] = reads
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "confidential") and len(talk.model.asked) == 1
    assert "somebody else's paper" in ended.why
    assert talk.say("And now?").kind == "confidential" and len(talk.model.asked) == 1


def test_a_text_of_it_is_no_text_of_serve_s(served, paper: Path) -> None:  # noqa: F811
    assert "result" in served.ask("text/files", folder=str(paper))
    mark(paper)
    refused = served.ask("text/files", folder=str(paper))["error"]["message"]
    assert "somebody else's paper" in refused


# --------------------------------------------------------------------------- an agent's tools


def _example(tool, file: str) -> dict:
    """A call of `tool` with what it needs, each file it takes being `file`."""
    given = {}
    for one in tool.arguments:
        if one.needed or one.file:
            text = file if one.file else one.among[0] if one.among else "x"
            given[one.name] = [text] if one.kind is list else True if one.kind is bool else text
    return given


def _asked(name: str, root: Path, file: str) -> jobs.Asked:
    tool = TOOLS[name]
    given = values(tool, Folder(root), _example(tool, file))
    return jobs.for_a_model({"command": tool.command, "folder": str(root), "values": given})


@pytest.mark.parametrize("name", TOOLS)
def test_no_tool_gives_a_word_of_it(
    name: str, theirs: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    if TOOLS[name].arguments and any(one.of_the_text for one in TOOLS[name].arguments):
        # It asks for the paper's files before it starts a command, and there is no paper of theirs.
        with pytest.raises(Outside, match="somebody else's paper"):
            _asked(name, theirs, "x.md")
        return
    job = _asked(name, theirs, f"{WORD}.md")
    monkeypatch.setattr(streams, "_job", "")
    monkeypatch.setenv(streams.JOB, streams.FOR_A_MODEL)
    monkeypatch.chdir(theirs)
    assert main(job.line) == 2
    out, err = capsys.readouterr()
    assert WORD not in out + err and "somebody else's paper" in err


TAKES_A_FILE = [name for name, tool in TOOLS.items() if any(one.file for one in tool.arguments)]


@pytest.mark.parametrize("name", TAKES_A_FILE)
def test_no_tool_of_a_project_gives_a_word_of_it(
    name: str, holds_theirs: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    job = _asked(name, holds_theirs, f"manuscript/a paper/{WORD}.md")
    monkeypatch.setattr(streams, "_job", "")
    monkeypatch.setenv(streams.JOB, streams.FOR_A_MODEL)
    monkeypatch.chdir(holds_theirs)
    assert main(job.line) == 2
    out, err = capsys.readouterr()
    assert WORD not in out + err and "somebody else's paper" in err


def _run(job: jobs.Asked) -> tuple[int, str]:
    said: list[str] = []

    async def run() -> int:
        placed = await jobs.placed(job)
        ended = await jobs.run(placed, lambda _method, what: said.append(what.get("text", "")))
        return ended["exit"]

    return asyncio.run(run()), "".join(said)


def test_a_job_for_a_model_says_so_to_its_command(
    theirs: Path, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    """In a process of its own. The same command for a person goes on, `serve` started from an
    agent's shell included: then what it prints goes to the app."""
    given = {"command": "audit", "folder": str(theirs), "values": {"paper": [f"{WORD}.md"]}}
    ended, said = _run(jobs.for_a_model(given))
    assert ended == 2 and WORD not in said
    monkeypatch.setenv("CLAUDECODE", "1")
    ended, said = _run(jobs.asked(given))
    assert ended == 0 and WORD in said


def test_the_assistant_s_tools_run_for_a_model(
    holds_theirs: Path, loop: asyncio.AbstractEventLoop  # noqa: F811
) -> None:
    runner = assistant_tools.Runner(holds_theirs, loop, MODEL, proposes=proposes_none)
    found = call(runner, "read_text", file=f"manuscript/a paper/{WORD}.md")
    assert found.failed and "somebody else's paper" in found.text and WORD not in found.text


def test_a_change_is_not_proposed_to_a_file_of_it(
    holds_theirs: Path, loop: asyncio.AbstractEventLoop  # noqa: F811
) -> None:
    """What `serve` reads itself is watched too, on the turn's own thread and on no other."""
    others: list[bytes] = []
    file = holds_theirs / "manuscript" / "a paper" / f"{WORD}.md"

    def proposes(_given):
        person = threading.Thread(target=lambda: others.append(file.read_bytes()))
        person.start()
        person.join()
        return file.read_text(encoding="utf-8")

    runner = assistant_tools.Runner(holds_theirs, loop, MODEL, proposes=proposes)
    found = call(runner, "propose_edit", ALL, file="x", quote="a", becomes="b")
    assert found.failed and "somebody else's paper" in found.text and WORD not in found.text
    assert others == [TEXT.encode()]


# ------------------------------------------------------------------ what opens files unseen

#: Every package the engine imports that is not Python's own, and how it reads a file. Code in C
#: that opens one raises no event, and the watch does not see it. One added here has to be looked at
#: first: `sys.addaudithook(print)`, then have it read a file by its path.
PACKAGES = {
    "attrs": "reads none", "cycler": "reads none", "jsonschema": "is given what was read",
    "js": "the page's own, in the browser", "pyodide": "the page's own, in the browser",
    "lsprotocol": "reads none", "pygls": "reads none", "mcp": "reads none",
    "pydantic": "reads none", "matplotlib": "in an analysis alone: a palette is set",
    "numpy": "in an analysis alone: a model's numbers are read",
    "pypdf": "opens a PDF in Python", "yaml": "is given what was read",
}  # fmt: skip


def test_no_package_opens_a_file_that_the_watch_does_not_see() -> None:
    found = set()
    for path in Path(confidential.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            names = ([one.name for one in node.names] if isinstance(node, ast.Import) else
                     [node.module] if isinstance(node, ast.ImportFrom) and not node.level
                     and node.module else [])  # fmt: skip
            found |= {name.split(".")[0] for name in names}
    assert found - sys.stdlib_module_names - {"manuscript_guard"} == set(PACKAGES)
