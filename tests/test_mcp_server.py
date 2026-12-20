"""`manuscript-guard mcp`: what an agent may run, where, and what it is answered."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

from manuscript_guard import cli
from manuscript_guard.mcp_server.tools import TOOLS, Folder, Outside, values
from manuscript_guard.serve import arguments

EXAMPLE = Path(__file__).resolve().parent.parent / "example"

#: What only a person does, or what leaves the paper's folder or this computer. No tool runs
#: one of these commands, and none gives one of these options.
NEVER = {"approve", "sign", "submit", "deposit", "doctor", "set", "setup", "init", "review",
         "respond", "import", "checker", "verify", "vault", "package", "install-skills",
         "report-issue", "lookup", "search", "journal", "style", "methods",
         "references"}  # fmt: skip
NEVER_GIVEN = {"lookup", "skip_checks", "submission", "output", "apply", "source", "inbox",
               "csv", "xlsx", "commented", "tracked", "report_draft", "letter", "out", "pdf",
               "path"}  # fmt: skip


def _schema(command: str) -> dict:
    sub = next(a for a in cli.build_parser()._actions if a.dest == "command")
    return arguments.schema_of(sub.choices[command])


def test_no_tool_does_what_only_a_person_does() -> None:
    assert not {tool.command for tool in TOOLS.values()} & NEVER
    for tool in TOOLS.values():
        assert not (tool.takes | set(tool.fixed)) & NEVER_GIVEN, tool.name


def test_the_tools_that_write() -> None:
    """The document, the sources' copies, and what a source says, held to G7 first."""
    assert {name: tool.command for name, tool in TOOLS.items() if tool.writes} == {
        "build_document": "build", "gather_sources": "sync-sources",
        "record_value": "record", "record_passage": "record"}  # fmt: skip
    assert [name for name, tool in TOOLS.items() if tool.asks_the_web] == [
        "build_document", "gather_sources"]  # fmt: skip


def test_each_tool_gives_options_its_command_has_and_names_those_that_are_paths() -> None:
    for tool in TOOLS.values():
        options = _schema(tool.command)["properties"]
        assert tool.takes | set(tool.fixed) <= set(options), tool.name
        kinds = {name: (options[name].get("items") or options[name]).get("x-kind")
                 for name in tool.takes}  # fmt: skip
        given = {name for name, kind in kinds.items() if kind == "path"}
        assert given <= tool.paths, f"{tool.name} gives {sorted(given - tool.paths)} unguarded"


def test_the_page_lists_each_tool_with_its_command() -> None:
    page = (EXAMPLE.parent / "docs" / "mcp.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `(\w+)` \|.*\| `([a-z-]+)[^`|]*` \|$", page, re.M))
    assert rows == {name: tool.command for name, tool in TOOLS.items()}


def test_a_file_outside_the_folder_is_refused(tmp_path) -> None:
    paper, other = tmp_path / "paper", tmp_path / "other"
    (paper / "manuscript").mkdir(parents=True)
    other.mkdir()
    (other / "secret.csv").write_text("1\n", encoding="utf-8")
    folder = Folder(paper)
    assert folder.inside("manuscript/../manuscript") == "manuscript"
    assert folder.inside(str(paper / "manuscript")) == "manuscript"
    for given in ("../other/secret.csv", str(other / "secret.csv"), "..", "../paper-2/a.md"):
        with pytest.raises(Outside):
            folder.inside(given)
    try:
        os.symlink(other, paper / "link", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    with pytest.raises(Outside):
        folder.inside("link/secret.csv")


def test_an_option_a_tool_does_not_take_is_refused(tmp_path) -> None:
    with pytest.raises(ValueError, match="skip_checks"):
        values(TOOLS["build_document"], Folder(tmp_path), {"skip_checks": True})
    audit = TOOLS["audit_paper"]
    said = values(audit, Folder(tmp_path), {"paper": ["a.md"], "against": None})
    assert said == {"paper": ["a.md"], "json": True}
    with pytest.raises(Outside):
        values(audit, Folder(tmp_path), {"paper": ["a.md"], "against": ["../x.csv"]})


def test_a_text_that_git_would_read_as_an_option_is_refused(tmp_path) -> None:
    """`git diff --output=<file>` writes the file."""
    impact, folder = TOOLS["impact"], Folder(tmp_path)
    assert values(impact, folder, {"since": "HEAD~2"})["since"] == "HEAD~2"
    with pytest.raises(ValueError, match="may not open with"):
        values(impact, folder, {"since": "--output=results/a.json"})
    with pytest.raises(ValueError, match="may not open with"):
        values(TOOLS["audit_paper"], folder, {"paper": ["a.md"], "known": ["CHU", "--lookup"]})


@pytest.mark.parametrize("name", ["--lookup", "./--lookup", "--report-draft=notes.md",
                                  "--report-draft=/tmp/x.md", "results/../--lookup"])
def test_a_file_name_that_would_be_read_as_an_option_is_refused(tmp_path, name) -> None:
    """`--against` takes several values, so one that opens with `-` would be the next option:
    `--lookup` sends the paper's references out, and `--report-draft` writes a file."""
    for given in ({"paper": ["a.md"], "against": ["results", name]}, {"paper": [name]}):
        with pytest.raises(ValueError, match="may not open with"):
            values(TOOLS["audit_paper"], Folder(tmp_path), given)


def test_words_copied_from_a_paper_may_open_with_a_dash(tmp_path) -> None:
    """Their command gives them to no other program, and each is written `--value=-0.5`."""
    given = {"key": "a.b", "value": "-0.5", "quote": "- 0.5 points", "citekey": "a2020",
             "locator": "p. 1"}  # fmt: skip
    said = values(TOOLS["record_value"], Folder(tmp_path), given)
    line = arguments.command_line("record", _schema("record"), said)
    assert "--value=-0.5" in line and "--quote=- 0.5 points" in line
    parsed = cli.build_parser().parse_args(line)
    assert (parsed.kind, parsed.value, parsed.quote) == ("value", "-0.5", "- 0.5 points")
    with pytest.raises(ValueError, match="may not open with"):
        values(TOOLS["record_value"], Folder(tmp_path), {**given, "citekey": "--x"})


def test_a_folder_inside_a_paper_is_not_served_as_one(tmp_path, capsys) -> None:
    """Every command looks for `paper.yaml` upwards, so the tools would read and build the
    paper above the folder that was named."""
    pytest.importorskip("mcp", reason="the mcp extra is not installed")
    (tmp_path / "paper" / "manuscript").mkdir(parents=True)
    inside = tmp_path / "paper" / "manuscript"
    (tmp_path / "paper" / "paper.yaml").write_text("title: x\n", encoding="utf-8")
    with pytest.raises(Outside):
        Folder(inside).holds_its_paper()
    assert cli.main(["mcp", str(inside)]) == 2
    assert "is part of the paper in" in capsys.readouterr().err
    Folder(tmp_path / "paper").holds_its_paper()
    # With no paper.yaml anywhere, the folder is one to audit a paper in.
    Folder(tmp_path).holds_its_paper()


def test_a_call_is_refused_once_a_paper_stands_above_the_folder(tmp_path) -> None:
    (tmp_path / "in").mkdir()
    folder = Folder(tmp_path / "in")
    assert values(TOOLS["check"], folder, {}) == {"json": True}
    (tmp_path / "paper.yaml").write_text("title: x\n", encoding="utf-8")
    with pytest.raises(Outside):
        values(TOOLS["check"], folder, {})


def test_the_command_says_what_it_needs(monkeypatch, capsys, tmp_path) -> None:
    monkeypatch.setitem(sys.modules, "mcp", None)
    if sys.version_info >= (3, 11):
        assert cli.main(["mcp", str(tmp_path)]) == 2
        said = capsys.readouterr().err
        assert "install it with: " in said and "mcp" in said.split("install it with: ")[1]
    monkeypatch.setattr("manuscript_guard.cli_editor.MCP_PYTHON", (99, 0))
    assert cli.main(["mcp", str(tmp_path)]) == 2
    assert "Every other command runs on it" in capsys.readouterr().err


@pytest.mark.parametrize(("setting", "refused"), [
    ("build: ../shared", ["build_document", "check", "gather_sources"]),
    ("literature: ../shared", ["gather_sources", "record_value", "record_passage"]),
    ("data: ../shared", []),
])  # fmt: skip
def test_a_tool_that_would_write_outside_the_folder_is_refused(tmp_path, setting, refused) -> None:
    """`paper.yaml` may put the build folder anywhere, and `check` keeps its cache there."""
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "paper.yaml").write_text(
        f"schema: manuscript-guard/paper/1\ntitle: x\npaths:\n  {setting}\n",
        encoding="utf-8")  # fmt: skip
    folder, stopped = Folder(tmp_path / "paper"), []
    for name in ("build_document", "check", "gather_sources", "record_value", "record_passage"):
        try:
            values(TOOLS[name], folder, {})
        except Outside as said:
            assert "write in the paper's folder alone" in str(said)
            stopped.append(name)
    assert stopped == refused


# --- through the protocol, with the SDK's own client --------------------------------------


@pytest.fixture
def paper(tmp_path) -> Path:
    folder = tmp_path / "paper"
    shutil.copytree(EXAMPLE, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    return folder


def _talk(folder: Path, talk, mode: str = "auto"):
    mcp = pytest.importorskip("mcp", reason="the mcp extra is not installed")

    async def run():
        server = mcp.StdioServerParameters(
            command=sys.executable, args=["-m", "manuscript_guard", "mcp", str(folder)],
            env=dict(os.environ), cwd=str(folder.parent))  # fmt: skip
        # Not its own default, the `sys.stderr` there was when `mcp` was first imported: under
        # `capsys`, one with no file descriptor to give the server.
        async with mcp.Client(mcp.stdio_client(server, errlog=sys.__stderr__),
                              mode=mode) as client:  # fmt: skip
            return await talk(client)

    return asyncio.run(asyncio.wait_for(run(), 600))


def _files(folder: Path) -> dict[str, str]:
    """Every file of the folder by its digest, but for the last check's cache, which `check`
    keeps under the build folder and reads back."""
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file() and ".cache" not in path.parts}


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_an_old_and_a_new_client_are_given_the_same_tools(paper, mode) -> None:
    """`legacy` opens with `initialize`, as clients before 2026-07-28 do."""

    async def talk(client):
        return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in _talk(paper, talk, mode)}
    assert set(tools) == set(TOOLS)
    for name, tool in tools.items():
        hints = tool.annotations
        assert hints.read_only_hint is not TOOLS[name].writes
        assert hints.open_world_hint is TOOLS[name].asks_the_web
        assert tool.description and "\n    " not in tool.description
        assert set(tool.input_schema.get("properties", {})) == {
            {"no_fetch": "from_the_web"}.get(one, one) for one in TOOLS[name].takes}  # fmt: skip


def test_the_reading_tools_answer_and_write_nothing(paper) -> None:
    given = {"explain_file": {"file": "manuscript/main.md"},
             "audit_paper": {"paper": ["manuscript/main.md"], "against": ["results"]},
             "impact": {"files": ["analysis/01_disproportionality.py"]},
             "compare_versions": {"old": "manuscript/main.md",
                                  "new": "manuscript/main.md"}}  # fmt: skip
    reading = [name for name, tool in TOOLS.items() if not tool.writes]

    async def talk(client):
        return {name: await client.call_tool(name, given.get(name, {})) for name in reading}

    before = _files(paper)
    answers = _talk(paper, talk)
    assert _files(paper) == before
    for name, answer in answers.items():
        said = json.loads(answer.content[0].text) if not answer.is_error else {}
        assert said, f"{name}: {answer.content[0].text}"
        assert said["command"].startswith(f"manuscript-guard {TOOLS[name].command}")
        assert said.get("report") or said.get("text"), name


def test_a_value_is_recorded_once_its_copy_holds_it(paper) -> None:
    given = {"key": "cohort.incidence", "value": "14", "citekey": "fictionalHepaticCohort2021",
             "locator": "Results, paragraph 2", "quote": "The crude incidence of drug-induced "
             "hepatic injury was 14 per 100 000 person-years."}  # fmt: skip
    ledger = paper / "literature" / "ledger.yaml"
    before = ledger.read_bytes()

    async def talk(client):
        wrong = await client.call_tool("record_value", {**given, "value": "41"})
        assert ledger.read_bytes() == before
        return wrong, await client.call_tool("record_value", given)

    wrong, right = _talk(paper, talk)
    assert wrong.is_error and "nothing was recorded" in wrong.content[0].text
    assert "{{lit.cohort.incidence}}" in json.loads(right.content[0].text)["text"]
    assert ledger.read_bytes().startswith(before) and ledger.read_bytes() != before


def test_a_refused_call_says_why_and_the_server_goes_on(paper) -> None:
    async def talk(client):
        outside = await client.call_tool("explain_file", {"file": "../other.md"})
        unchecked = await client.call_tool("build_document",
                                           {"offline": True, "skip_checks": True})  # fmt: skip
        return outside, unchecked

    (paper / "results" / "01_disproportionality.json").unlink()
    outside, unchecked = _talk(paper, talk)
    assert outside.is_error and "not in the paper's folder" in outside.content[0].text
    said = json.loads(unchecked.content[0].text)
    assert said["exit"] == 1 and "not building" in said["text"]
    assert "--skip-checks" not in said["command"]
    assert not list(paper.glob("build/*.docx"))


def _in_process(tmp_path, monkeypatch, script: str):
    """The server itself, its commands replaced by a Python script."""
    mcp = pytest.importorskip("mcp", reason="the mcp extra is not installed")
    from manuscript_guard.mcp_server import server
    from manuscript_guard.serve import jobs

    monkeypatch.setattr(jobs, "interpreter", lambda: [sys.executable, "-c", script])
    return mcp, server.build(tmp_path)


def test_a_call_the_client_gives_up_stops_its_command(tmp_path, monkeypatch) -> None:
    script = "import pathlib, time; pathlib.Path('started').touch(); time.sleep(120)"
    mcp, server = _in_process(tmp_path, monkeypatch, script)
    from manuscript_guard.serve import jobs

    stopped = []
    stop = jobs._stop

    async def seen(child, group):
        await stop(child, group)
        stopped.append(child.returncode)

    monkeypatch.setattr(jobs, "_stop", seen)

    async def run():
        async with mcp.Client(server) as client:
            call = asyncio.ensure_future(client.call_tool("check", {}))
            while not (tmp_path / "started").exists():
                await asyncio.sleep(0.1)
            call.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await call
            while not stopped:
                await asyncio.sleep(0.1)

    asyncio.run(asyncio.wait_for(run(), 60))
    assert len(stopped) == 1 and stopped[0] not in (None, 0)


def test_two_calls_run_one_after_the_other(tmp_path, monkeypatch) -> None:
    """The engine has no file locks: two commands in one folder could write the same files."""
    script = ("import pathlib, time; p = pathlib.Path('running'); "
              "print('together' if p.exists() else 'alone'); p.touch(); time.sleep(1); p.unlink()")
    mcp, server = _in_process(tmp_path, monkeypatch, script)

    async def run():
        async with mcp.Client(server) as client:
            return await asyncio.gather(*(client.call_tool("suggest_bindings", {})
                                          for _ in range(3)))  # fmt: skip

    said = [json.loads(one.content[0].text)["text"] for one in asyncio.run(run())]
    assert [one.strip() for one in said] == ["alone"] * 3


def test_a_command_that_gives_no_report_is_an_error_in_its_own_words(tmp_path, monkeypatch) -> None:
    script = "import sys; print('no paper.yaml here', file=sys.stderr); sys.exit(2)"
    mcp, server = _in_process(tmp_path, monkeypatch, script)

    async def run():
        async with mcp.Client(server) as client:
            return await client.call_tool("check", {})

    answer = asyncio.run(run())
    assert answer.is_error and "no paper.yaml here" in answer.content[0].text
