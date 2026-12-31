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
from lsp_client import link_folder

from manuscript_guard import cli
from manuscript_guard.agent_tools.folder import Folder, Outside
from manuscript_guard.agent_tools.tools import TOOLS, values
from manuscript_guard.serve import arguments

EXAMPLE = Path(__file__).resolve().parent.parent / "example"

#: What only a person does, or what leaves the paper's folder or this computer. No tool runs
#: one of these commands, and none gives one of these options.
NEVER = {"approve", "sign", "submit", "deposit", "doctor", "set", "setup", "init", "review",
         "respond", "import", "checker", "verify", "vault", "package", "install-skills",
         "report-issue", "lookup", "search", "journal", "style", "methods",
         "references", "covering-letter"}  # fmt: skip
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
        for one in tool.arguments:
            option = options[one.sets]
            path = (option.get("items") or option).get("x-kind") == "path"
            assert one.file or not path, f"{tool.name} gives {one.name} unguarded"
            assert option["type"] == one.schema()["type"], (tool.name, one.name)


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


def test_a_value_its_description_does_not_allow_is_refused(tmp_path) -> None:
    """A call is held to the schema its caller was given, whoever the caller is: `mcp`'s kit
    looks at the types itself, and a model the engine calls has no kit before it."""
    folder = Folder(tmp_path)
    for name, given, said in [
        ("check", {"stage": "printing"}, "stage"),
        ("list_passages", {"missing": "false"}, "missing"),
        ("gather_sources", {"from_the_web": "false"}, "from_the_web"),
        ("audit_paper", {"paper": "a.md"}, "paper"),
        ("audit_paper", {"paper": []}, "paper"),
        ("compare_versions", {"old": "a.md"}, "new"),
    ]:
        with pytest.raises(ValueError, match=said):
            values(TOOLS[name], folder, given)


def test_the_web_is_asked_only_when_the_agent_says_so(tmp_path) -> None:
    """`from_the_web` is the command's `--no-fetch` turned round: saying nothing sets it."""
    gather, folder = TOOLS["gather_sources"], Folder(tmp_path)
    for given in ({}, {"from_the_web": None}, {"from_the_web": False}):
        assert values(gather, folder, given) == {"no_fetch": True}
    assert values(gather, folder, {"from_the_web": True}) == {"no_fetch": False}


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


def _refused(paper: Path) -> list[str]:
    """The tools a call of is refused for where they would write."""
    stopped = []
    for name, tool in TOOLS.items():
        if any(one.of_the_text for one in tool.arguments):
            assert not tool.written  # And it takes files of a text, which this folder has none of.
            continue
        needed = {one.name: ["a.md"] if one.kind is list else "a.md"
                  for one in tool.arguments if one.needed}  # fmt: skip
        try:
            values(tool, Folder(paper), needed)
        except Outside as said:
            assert "write in the paper's folder alone" in str(said)
            stopped.append(name)
    return stopped


#: The tools that keep the last check's cache, and nothing else.
KEEPING = ["check", "next_step"]


@pytest.mark.parametrize(("setting", "refused"), [
    ("build: ../shared", [*KEEPING, "build_document"]),
    ("literature: ../shared", ["gather_sources", "record_value", "record_passage"]),
    ("data: ../shared", []),
])  # fmt: skip
def test_a_tool_that_would_write_outside_the_folder_is_refused(tmp_path, setting, refused) -> None:
    """`paper.yaml` may put the build folder anywhere, and `check` keeps its cache there. A tool
    that writes nothing there reads the paper as before (round 3 of #1203)."""
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "paper.yaml").write_text(
        f"schema: manuscript-guard/paper/1\ntitle: x\npaths:\n  {setting}\n",
        encoding="utf-8")  # fmt: skip
    assert _refused(tmp_path / "paper") == refused


def _paper_and_other(tmp_path) -> tuple[Path, Path]:
    paper, other = tmp_path / "paper", tmp_path / "other"
    paper.mkdir()
    (paper / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: x\n",
                                      encoding="utf-8")  # fmt: skip
    other.mkdir()
    (other / "x.part").write_text("somebody's", encoding="utf-8")
    return paper, other


@pytest.mark.parametrize(("link", "refused"), [
    ("build", [*KEEPING, "build_document"]),
    ("build/.cache", [*KEEPING, "build_document"]),
    ("build/.cache/texts", [*KEEPING, "build_document"]),
    ("build/latex/main/figures", ["build_document"]),
    ("checks", ["build_document"]),
    ("literature/sources", ["gather_sources"]),
    # Read, and never written in.
    ("checks/answers", []),
    ("literature/kept", []),
    ("literature/sources/supplements", []),
    ("results/shared", []),
])  # fmt: skip
def test_a_linked_folder_is_refused_where_a_tool_writes_in_it(tmp_path, link, refused) -> None:
    """A run of `check` takes away the `.part` files of `build/.cache/texts`, and with that
    folder a link, those of the folder it led to (round 3 of #1203)."""
    paper, other = _paper_and_other(tmp_path)
    (paper / link).parent.mkdir(parents=True, exist_ok=True)
    link_folder(paper / link, other)
    assert _refused(paper) == refused


@pytest.mark.parametrize(("link", "refused"), [
    ("build/.cache/last-check.json", [*KEEPING, "build_document"]),
    ("build/manuscript.md", ["build_document"]),
    ("checks/bundles.csv", ["build_document"]),
    ("literature/sources.yaml", ["gather_sources"]),
    ("literature/ledger.yaml", ["record_value"]),
    ("literature/passages.yaml", ["record_passage"]),
    # A copy is put in the place of a link, and never written through it.
    ("literature/sources/smith2020.pdf", []),
    ("literature/references.bib", []),
    ("checks/items.json", []),
])  # fmt: skip
@pytest.mark.parametrize("there", [True, False])
def test_a_linked_file_is_refused_where_a_tool_writes_it(tmp_path, link, refused, there) -> None:
    """One whose file is not there yet too: writing to the link makes it."""
    paper, other = _paper_and_other(tmp_path)
    (paper / link).parent.mkdir(parents=True, exist_ok=True)
    try:
        (paper / link).symlink_to(other / ("x.part" if there else "new"))
    except OSError:
        pytest.skip("no links here")
    assert _refused(paper) == refused


def test_a_source_s_copy_takes_the_place_of_a_link(tmp_path) -> None:
    """Why a PDF kept elsewhere and linked to does not stop `gather_sources`."""
    from manuscript_guard.literature import copies

    paper, other = _paper_and_other(tmp_path)
    (tmp_path / "from_zotero.pdf").write_bytes(b"%PDF the copy")
    link = paper / "smith2020.pdf"
    try:
        link.symlink_to(other / "x.part")
    except OSError:
        pytest.skip("no links here")
    copies._write(tmp_path / "from_zotero.pdf", link)
    assert link.read_bytes() == b"%PDF the copy" and not link.is_symlink()
    assert (other / "x.part").read_text(encoding="utf-8") == "somebody's"


def test_a_link_that_stays_in_the_folder_is_followed_once(tmp_path) -> None:
    """To a folder a tool may write in, and out of it again from there."""
    paper, other = _paper_and_other(tmp_path)
    (paper / "build").mkdir()
    (paper / "drafts").mkdir()
    link_folder(paper / "build" / "again", paper / "build")
    link_folder(paper / "build" / "drafts", paper / "drafts")
    assert _refused(paper) == []
    link_folder(paper / "drafts" / "far", other)
    assert _refused(paper) == ["build_document"]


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
    """Every file of the folder by its digest."""
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file()}  # fmt: skip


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
            one.name for one in TOOLS[name].arguments}  # fmt: skip


@pytest.mark.parametrize("settings", [None, "schema: manuscript-guard/paper/1\ntitle: x\n"])
def test_in_somebody_else_s_paper_it_starts_and_each_tool_says_why_it_reads_nothing(
    tmp_path, settings
) -> None:
    """A server that does not start shows no reason in the application that starts it."""
    folder = tmp_path / "theirs"
    folder.mkdir()
    (folder / "confidential-paper.yaml").touch()
    (folder / "zorvexin.md").write_text("# Zorvexin and falls\n", encoding="utf-8")
    if settings:
        (folder / "paper.yaml").write_text(settings, encoding="utf-8")

    async def talk(client):
        return [await client.call_tool(name, given) for name, given in (
            ("audit_paper", {"paper": ["zorvexin.md"]}), ("check", {}), ("read_text", {}))]

    for answer in _talk(folder, talk):
        said = answer.content[0].text
        assert answer.is_error and "somebody else's paper" in said
        assert "zorvexin" not in said.lower()


def _given(tmp_path) -> dict[str, dict]:
    """The tools as the kit gives them to a client, without starting the server."""
    pytest.importorskip("mcp", reason="the mcp extra is not installed")
    from manuscript_guard.mcp_server import server

    tools = asyncio.run(server.build(tmp_path).list_tools())
    return {tool.name: tool.model_dump(mode="json", by_alias=True, exclude_none=True)
            for tool in tools}  # fmt: skip


#: Each tool as a client was given it once: its name, its arguments and what it says of itself,
#: its description left out. An agent's application is set up on these, so a tool in this file
#: stays as it is there, and a new tool adds its line. The first thirteen are of bfebf0c12, before
#: the list was moved to `agent_tools`.
GIVEN = Path(__file__).resolve().parent / "data" / "mcp_tools.json"


def test_a_tool_is_given_as_it_was(tmp_path) -> None:
    now = _given(tmp_path)
    then = json.loads(GIVEN.read_text(encoding="utf-8"))
    assert [one["name"] for one in then] == list(now), "a new tool needs its line"
    for one in then:
        assert {**one, "description": TOOLS[one["name"]].description} == now[one["name"]]


def test_the_kit_s_schema_and_the_list_s_own_ask_for_the_same(tmp_path) -> None:
    """`mcp`'s is written by the kit, and `serve` gives the list's own."""
    for name, tool in _given(tmp_path).items():
        mine, kit = TOOLS[name].schema(), tool["inputSchema"]
        assert mine["required"] == kit.get("required", [])
        assert list(mine["properties"]) == list(kit.get("properties", {}))
        for one, said in mine["properties"].items():
            theirs = kit["properties"][one]
            with_none = [form for form in theirs.get("anyOf", []) if form != {"type": "null"}]
            theirs = {**theirs, **(with_none[0] if with_none else {})}
            assert said == {key: theirs[key] for key in said}, (name, one)


def test_the_reading_tools_answer_and_write_nothing(paper) -> None:
    """But for the cache `check` and `next_step` keep under the build folder and read back."""
    given = {"explain_file": {"file": "manuscript/main.md"},
             "audit_paper": {"paper": ["manuscript/main.md"], "against": ["results"]},
             "impact": {"files": ["analysis/01_disproportionality.py"]},
             "compare_versions": {"old": "manuscript/main.md",
                                  "new": "manuscript/main.md"}}  # fmt: skip
    reading = [name for name, tool in TOOLS.items() if not tool.writes]
    assert [name for name in reading if TOOLS[name].written] == KEEPING

    async def talk(client):
        async def each(names):
            return {name: await client.call_tool(name, given.get(name, {})) for name in names}

        answers = await each([name for name in reading if name not in KEEPING])
        after = _files(paper)
        return answers | await each(KEEPING), after

    before = _files(paper)
    answers, after = _talk(paper, talk)
    assert after == before
    kept = _files(paper)
    assert {name: kept[name] for name in before} == before
    assert all(name.startswith("build/.cache/") for name in set(kept) - set(before))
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


def test_an_agent_that_asks_to_explain_the_data_is_not_shown_them(paper) -> None:
    async def talk(client):
        return [await client.call_tool("explain_file", {"file": name})
                for name in ("data/reports.csv", "results/01_disproportionality.json",
                             "manuscript/main.md")]  # fmt: skip

    data, results, text = _talk(paper, talk)
    for refused, name in ((data, "data/reports.csv"), (results, "results/01")):
        assert refused.is_error
        said = refused.content[0].text
        assert name in said and "no file of the paper's text" in said
    assert json.loads(text.content[0].text)["text"]


def test_a_refused_call_says_why_and_the_server_goes_on(paper) -> None:
    async def talk(client):
        outside = await client.call_tool("explain_file", {"file": "../other.md"})
        misspelled = await client.call_tool("gather_sources", {"dry-run": True})
        unchecked = await client.call_tool("build_document",
                                           {"offline": True, "skip_checks": True})  # fmt: skip
        return outside, misspelled, unchecked, await client.call_tool("build_document",
                                                                      {"offline": True})

    (paper / "results" / "01_disproportionality.json").unlink()
    before = _files(paper)
    outside, misspelled, unchecked, built = _talk(paper, talk)
    assert outside.is_error and "not in the paper's folder" in outside.content[0].text
    # The kit drops an argument it does not know, and the sources were then really gathered.
    assert misspelled.is_error
    assert "gather_sources takes no dry-run" in misspelled.content[0].text
    assert unchecked.is_error and "build_document takes no skip_checks" in unchecked.content[0].text
    after = _files(paper)
    assert [name for name in {*before, *after} if name.startswith("literature/")
            and before.get(name) != after.get(name)] == []  # fmt: skip
    said = json.loads(built.content[0].text)
    assert said["exit"] == 1 and "not building" in said["text"]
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
