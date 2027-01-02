"""What each command may do beyond the paper's folder, and what each path it takes is
(`serve/declared.py`), held to the code.

The capabilities document says of every command whether it sends something off the computer,
installs something, is a person's own act, needs a terminal or runs the project's code, so that
an app can ask before it runs one (docs/serve.md). A table kept beside the code is wrong the day
the code changes, so these tests hold it on each side: every argument the parser has is in its
command's row, and what a row says is what the command does with every connection refused and
written down, what the plugin's hooks put to the person, and what `mcp` gives an agent.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml

pytest.importorskip("pygls")

from manuscript_guard import hooks  # noqa: E402
from manuscript_guard.agent_tools.tools import TOOLS  # noqa: E402
from manuscript_guard.cli import HIDDEN_COMMANDS, build_parser, main  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.currency import command as currency  # noqa: E402
from manuscript_guard.serve import capabilities, declared  # noqa: E402
from manuscript_guard.serve.arguments import HERE, schema_of  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import currency_records as case  # noqa: E402
from test_audit_sends_nothing import PAPER  # noqa: E402
from test_cli import _commands_of, sample_command_lines  # noqa: E402
from test_currency_searches import _lookup  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src" / "manuscript_guard"


@pytest.fixture(scope="module")
def commands() -> dict[str, dict[str, Any]]:
    """Each command of the capabilities document, by its name."""
    return {one["name"]: one for one in capabilities.document()["commands"]}


def _lines() -> list[list[str]]:
    """Every sample line of every command `--help` lists (`test_cli.sample_command_lines`)."""
    return [one for one in sample_command_lines(build_parser()) if one[0] not in HIDDEN_COMMANDS]


def _values(line: list[str]) -> dict[str, Any]:
    return vars(build_parser().parse_args(line))


def _kinds(commands: dict, line: list[str]) -> set[str]:
    return {one["kind"] for one in declared.applying(commands[line[0]], _values(line))}


def _name(command: str, effect: declared.Effect) -> str:
    """An effect by its command, its kind and what it depends on, as the tables below name it."""
    given = [word for one in effect.when for word in (one.argument, *one.among)]
    return " ".join([command, effect.kind, *given])


# ---------------------------------------------------------------------- nothing is left out


def test_every_command_has_a_row_and_every_argument_is_in_it_once(commands: dict) -> None:
    """A command added, or an option, fails here until what it may do is said."""
    parsed = {name: one for name, one in _commands_of(build_parser()).items()
              if name not in HIDDEN_COMMANDS}  # fmt: skip
    assert declared.COMMANDS.keys() == parsed.keys(), (
        "say in src/manuscript_guard/serve/declared.py what the command may do")
    for name, row in declared.COMMANDS.items():
        arguments = set(schema_of(parsed[name])["properties"])
        assert row.names() == arguments, (
            f"{name}: say in src/manuscript_guard/serve/declared.py what each argument changes "
            f"({sorted(row.names() ^ arguments)})")  # fmt: skip
        in_effects = {one.argument for effect in row.effects
                      for one in (*effect.when, *effect.unless)}  # fmt: skip
        assert not row.plain & (in_effects | {one.yes for one in row.effects}), name
        assert not row.plain & row.paths.keys(), name
        assert commands[name]["undeclared"] == [], name


def test_what_nobody_declared_is_said_to_be_unknown_and_never_none(monkeypatch) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("paper")
    parser.add_argument("--shout", action="store_true")
    schema = schema_of(parser)
    effects, undeclared = declared.of_command("a-new-command", schema)
    assert effects is None and undeclared == ["paper", "shout"]
    new = {"name": "a-new-command", "effects": effects, "undeclared": undeclared}
    assert [one["kind"] for one in declared.applying(new, {})] == [declared.UNDECLARED]

    monkeypatch.setitem(declared.COMMANDS, "a-new-command",
                        declared.Declared(plain=frozenset({"paper"})))  # fmt: skip
    effects, undeclared = declared.of_command("a-new-command", schema)
    assert effects == [] and undeclared == ["shout"]
    known = {"name": "a-new-command", "effects": effects, "undeclared": undeclared}
    asked = declared.applying(known, {"paper": "x", "shout": True})
    assert [one["kind"] for one in asked] == [declared.UNDECLARED] and "shout" in asked[0]["says"]
    assert declared.applying(known, {"paper": "x", "shout": False}) == []


#: What each of these lines is said to do: every kind it has, once for each effect. A row is
#: held to it whole, so an effect taken out of `declared.py`, or a condition of one, fails here
#: whether or not the line is among those run below.
SAID: dict[str, str] = {
    "doctor": "sends", "doctor --install": "installs sends",
    "set stage design": "act", "set reporting_guideline STROBE": "act",
    "set target_journal a-journal": "act", "set english_variant en-GB": "",
    "set package.share data/a.csv": "act", "set package.licence MIT": "act",
    "set package.doi 10.5281/zenodo.1234567": "act",
    "style": "sends", "style --dry-run": "",
    "confidential show x": "", "confidential delete x": "act",
    "confidential delete x --dry-run": "",
    "confidential read x --model m": "act", "confidential read x --model m --agreed 0": "act",
    "confidential read x --model m --dry-run": "", "confidential read x --dry-run": "",
    "confidential read x --model m --report-draft r.md": "act",
    "confidential read x --report-draft r.md": "", "confidential show x --model m": "",
    "install-skills": "installs", "install-skills --verify": "", "install-skills --dry-run": "",
    "report-issue --title x": "", "report-issue --title x --open": "sends",
    "lsp": "terminal", "serve": "runs terminal", "mcp": "runs terminal",
    "audit a.md": "", "audit a.md --lookup": "sends", "audit a.md --lookup --dry-run": "",
    "fetch STROBE": "sends",
    "checklist --json": "", "checklist --item 6a --quote x": "",
    "verify": "runs",
    "vault check": "", "vault run": "act runs terminal", "vault release": "act terminal",
    "vault init": "", "vault init --agent-settings": "terminal",
    "vault check --agent-settings": "",
    "lookup": "sends", "lookup --dry-run": "",
    "search x": "sends", "search x --dry-run": "",
    "sync-sources": "sends", "sync-sources --dry-run": "", "sync-sources --no-fetch": "",
    "references": "",
    "references --search c1 --terms x --as Ada": "sends",
    "references --search c1 --terms x --as Ada --dry-run": "",
    "references --replay c1": "sends", "references --replay c1 --dry-run": "",
    "references --comments": "",
    "references --refuse c1 --as Ada --why x": "act",
    "references --assess c1 --says refuses": "act", "references --assess c1 --says agrees": "",
    "references --not-a-claim x --as Ada": "act",
    "references --hand-search c1 a.csv --as Ada": "act",
    "references --mark x @y": "", "references --mark x @y --id c1": "act",
    "record value --citekey x": "",
    "record search --search e --records 1 --on 2026-11-02 --as Ada": "act",
    "review": "", "review --run": "sends", "review --run --yes": "sends",
    "review --run --dry-run": "",
    "review --report-check a.md": "", "review --report-check a.md --lookup": "sends",
    "review --report-check a.md --lookup --dry-run": "",
    "review --suggestions": "", "review --figures": "", "review --figures --json": "",
    "review --answer r1 --in a.yaml --done x": "", "review --answer r1 --in a.yaml --take-back": "",
    "review --answer r1 --in a.yaml --leave x --as Ada": "act",
    "review --panel": "", "review --panel --start": "",
    "review --panel --reviewer r --read-by openai/x": "",
    "review --panel --reviewer r --remove": "",
    "checker status": "", "checker build": "", "checker import a.yaml": "act",
    "checker import --answers a.json --dry-run": "",
    "checker import --answers a.json --agreed 0": "act",
    "import a.docx": "sends", "import a.docx --apply --agreed 0": "sends",
    "journal": "", "journal --begin a --name x --url https://example.invalid": "",
    "journal --confirm limits.tables --as Ada": "act",
    "journal --confirm --as Ada": "act terminal",
    "journal --no-rule limits.tables --as Ada": "act", "journal --take-out limits.tables": "act",
    "journal --propose --model openai/x --article-type y": "sends",
    "journal --propose --model openai/x --article-type y --dry-run": "",
    "approve --as Ada": "act", "approve --json": "", "approve --as Ada --agreed 0": "act",
    "sign --json": "", "sign --json --finding x": "", "sign --as Ada --finding x": "act",
    "declare ai-use --as Ada --none": "act",
    "sign --as Ada --finding DEPOSIT/custodian/medrxiv/preprint": "act",
    "build": "sends sends", "build --offline": "", "build --latex": "",
    "submit": "sends sends", "submit --offline": "", "submit --latex": "",
    "submit --document a.docx": "", "submit --made": "", "submit --made --json": "",
    "deposit --target zenodo --bundle release": "",
    "deposit --target zenodo --bundle release --reserve-doi": "sends terminal",
    "deposit --target zenodo --bundle release --reserve-doi --dry-run": "",
    "deposit --target zenodo --bundle release --stage": "sends",
    "deposit --target zenodo --bundle release --stage --dry-run": "",
    "deposit --target zenodo --bundle release --publish": "act sends terminal",
    "deposit --target zenodo --bundle release --publish --dry-run": "",
    "deposit --target medrxiv --bundle preprint": "",
    "deposit --target medrxiv --bundle preprint --dry-run": "",
    "communicate status": "", "communicate orcid": "sends",
    "communicate approve bluesky-post": "act", "communicate publish bluesky-post": "",
    "communicate publish bluesky-post --post": "act sends",
    "communicate publish researchgate --done": "act",
    "communicate publish bluesky-post --abandon": "act",
    "communicate brief --post": "", "communicate brief --done": "",
    "communicate brief --abandon": "",
}  # fmt: skip


def _each_kind(row: declared.Declared, values: dict[str, Any]) -> str:
    """The kinds of the effects `row` gives a line of these values, as `SAID` writes them."""
    return " ".join(sorted(one.kind for one in row.effects if one.applies(values)))


def test_each_line_does_what_it_is_said_to_and_no_condition_is_there_for_nothing() -> None:
    lines: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for line, kinds in SAID.items():
        name, values = line.split()[0], _values(line.split())
        assert _each_kind(declared.COMMANDS[name], values) == kinds, line
        lines.setdefault(name, []).append((values, kinds))
    for name, row in declared.COMMANDS.items():
        for wrong, how in _broken(row):
            assert any(_each_kind(wrong, values) != kinds for values, kinds in lines[name]), (
                f"{name}: no line of SAID fails {how}")  # fmt: skip


def _broken(row: declared.Declared) -> Iterator[tuple[declared.Declared, str]]:
    """The row with one effect taken out, or one condition of one, or one value of it."""
    for at, effect in enumerate(row.effects):
        def put(*other: declared.Effect, at: int = at) -> declared.Declared:
            return replace(row, effects=(*row.effects[:at], *other, *row.effects[at + 1 :]))

        yield put(), f"without {effect.kind!r}: {effect.says}"
        for one in effect.unless:
            fewer = tuple(other for other in effect.unless if other != one)
            yield put(replace(effect, unless=fewer)), f"without 'unless {one.argument}'"
        for one in effect.when:
            fewer = tuple(other for other in effect.when if other != one)
            yield put(replace(effect, when=fewer)), f"without 'when {one.argument}'"
            for value in one.among if len(one.among) > 1 else ():
                rest = declared.Given(one.argument, tuple(v for v in one.among if v != value))
                yield put(replace(effect, when=(*fewer, rest))), f"without {value!r}"


def test_an_import_says_that_it_records_an_approval_too() -> None:
    """Since R10 (#1393) a co-author's file can hold their approval of the paper. The hook says so
    when it puts an import to the person, and the desktop app shows this before the yes."""
    from manuscript_guard.hooks import _approves

    [effect] = declared.COMMANDS["checker"].effects
    for said in (effect.says, _approves("manuscript-guard checker import --answers a.json")):
        assert "their approval of the paper where the file holds one" in said


def test_every_effect_is_one_a_command_line_can_have() -> None:
    """A value no argument takes, or a kind misspelt, is an effect that never applies."""
    parsed = _commands_of(build_parser())
    for name, row in declared.COMMANDS.items():
        properties = schema_of(parsed[name])["properties"]
        for effect in row.effects:
            assert effect.kind in declared.KINDS, name
            assert effect.says.endswith("."), effect.says
            for one in (*effect.when, *effect.unless):
                prop = properties[one.argument]
                taken = prop.get("enum") or prop.get("items", {}).get("enum")
                assert taken is None or set(one.among) <= set(taken), (name, one)
            assert effect.yes is None or effect.yes in properties, name


# --------------------------------------------------------------------------------- paths


def test_every_path_says_what_it_is_and_nothing_else_does(commands: dict) -> None:
    for name, command in commands.items():
        for dest, prop in command["arguments"]["properties"].items():
            is_path = (prop.get("items") or prop).get("x-kind") == "path"
            assert is_path == ("x-path" in prop), (name, dest)
            if not is_path:
                continue
            assert set(prop["x-path"]) <= set(declared.ROLES), (name, dest)
            if prop.get("x-default") == HERE:
                assert prop["x-path"] == [declared.FOLDER], (name, dest)


# ------------------------------------------------------------ what the hooks put to a person

#: Lines the plugin's hook stops that have no effect here. It stops an agent's reading of a
#: manuscript somebody sent in confidence; it reads `communicate brief --post` as a post, which it
#: is not; it stops any line with a fingerprint, which without `--run` the command refuses; and it
#: asks before `approve` and `sign` whatever they are given (Known gaps, "Sign-offs and approvals").
CONFIDENTIAL = "an agent would read a manuscript the journal sent in confidence"
READ_AS_A_POST = "the hook takes any `communicate` with these for one that posts"
A_YES = "a fingerprint stands for the person's yes, whatever else the line has"
ONLY_LOOKS = "with --json the command says how things stand and writes nothing"
NOT_THE_AGENTS = "what --dry-run lists is of a paper a journal sent, and a model is told none of it"


def _stopped(line: list[str], folder: Path, capsys) -> bool:
    """Whether the plugin's hook refuses the line to an agent, or puts it to the person."""
    hooks.guard_submission({
        "tool_name": "Bash", "cwd": str(folder),
        "tool_input": {"command": shlex.join(["manuscript-guard", *line])},
    })  # fmt: skip
    said = capsys.readouterr().out.strip()
    return bool(said) and json.loads(said)["hookSpecificOutput"]["permissionDecision"] != "allow"


def _why_only_the_hook(line: list[str]) -> str | None:
    if line[0] in ("audit", "compare"):
        return CONFIDENTIAL
    if line[:2] == ["communicate", "brief"]:
        return READ_AS_A_POST
    if line[0] == "review" and "--agreed" in line and "--run" not in line:
        return A_YES
    if line[0] in ("approve", "sign") and "--json" in line:
        return ONLY_LOOKS
    if line[:2] == ["confidential", "read"] and "--model" not in line:
        return "no model is asked: a draft is made of what one said before, for the person"
    if line[:2] in (["confidential", "delete"], ["confidential", "read"]) and "--dry-run" in line:
        return NOT_THE_AGENTS
    return None


def test_an_act_is_what_the_hooks_keep_from_an_agent(
    commands: dict, tmp_path: Path, monkeypatch, capsys
) -> None:
    """Every line that is a person's act is one the hook stops, and every line the hook stops
    has an effect a person is asked about, so an app and an agent are held to the same acts."""
    monkeypatch.chdir(tmp_path)
    seen: set[str] = set()
    for line in _lines():
        if line[0] == "references" and "--id" in line:
            # An entry by the id it has, with what `--id` goes with. In no project the hook asks.
            line = ["references", "--mark", "A sentence.", "@x", "--id", "c1"]
        kinds, stopped = _kinds(commands, line), _stopped(line, tmp_path, capsys)
        if declared.ACT in kinds:
            assert stopped, f"the hook lets an agent run: {' '.join(line)}"
            seen |= {_name(line[0], one) for one in declared.COMMANDS[line[0]].effects
                     if one.kind == declared.ACT and one.applies(_values(line))}  # fmt: skip
        elif stopped and not kinds:
            assert _why_only_the_hook(line), f"no effect is declared for: {' '.join(line)}"
    acts = {_name(name, one) for name, row in declared.COMMANDS.items() for one in row.effects
            if one.kind == declared.ACT}  # fmt: skip
    # A verb and an option at once are no sample line: the option alone is, and is stopped.
    assert acts - seen <= {"communicate act verb publish post", "communicate act verb publish done",
                           "communicate act verb publish abandon",
                           "confidential act verb read model"}  # fmt: skip
    for line in (*(["communicate", "publish", "bluesky-post", option]
                   for option in ("--post", "--done", "--abandon")),
                 ["confidential", "read", "x", "--model", "m"]):  # fmt: skip
        assert declared.ACT in _kinds(commands, line) and _stopped(line, tmp_path, capsys), line


def test_a_stage_moved_forward_is_said_to_be_an_act_too(
    commands: dict, tmp_path: Path, capsys
) -> None:
    """The hook reads the project and lets an agent move the paper forward; a row reads the
    arguments alone, so a front end asks for that too (Known gaps)."""
    assert main(["init", str(tmp_path / "small"), "--title", "A small paper"]) == 0
    capsys.readouterr()
    forward = ["set", "stage", "analysis"]
    assert not _stopped(forward, tmp_path / "small", capsys)
    assert declared.ACT in _kinds(commands, forward)


# --------------------------------------------------------- what a command does when it is run

#: Run each command line of the file given, in a copy of the project given, with every
#: connection refused, no program started but those that only read, and a terminal at which
#: nobody answers. Print, for each, the hosts it would have reached, what it asked and the
#: programs it would have started, and what was at each path it names, before and after.
WATCH = r"""
import builtins, contextlib, io, json, os, shutil, socket, subprocess, sys
import urllib.error, urllib.request, webbrowser
from pathlib import Path

seen = {"asked": [], "sent": [], "ran": []}
HERE = ("localhost", "127.0.0.1", "::1")
READERS = ("git", "pandoc", "pdftotext")


def refuse(where, *args, **kwargs):
    host = where[0] if isinstance(where, tuple) else where
    if host not in HERE:
        seen["sent"].append(str(host))
    raise OSError("this test refuses every connection")


socket.getaddrinfo = socket.create_connection = refuse
connect, paired = socket.socket.connect, socket.socketpair
socket.socket.connect = socket.socket.connect_ex = lambda self, where: refuse(where)


def pair(*args, **kwargs):
    # Windows has no pair of sockets of its own: Python connects one to the other, and asyncio,
    # which `mcp` runs on, starts by asking for one.
    refused, socket.socket.connect = socket.socket.connect, connect
    try:
        return paired(*args, **kwargs)
    finally:
        socket.socket.connect = refused


socket.socketpair = pair
opened = urllib.request.OpenerDirector.open


def answered(self, address, *args, **kwargs):
    url = address if isinstance(address, str) else address.full_url
    try:
        return opened(self, address, *args, **kwargs)
    except OSError:
        # Refused, and answered as not found: a run that reached nothing at all stops.
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"")) from None


urllib.request.OpenerDirector.open = answered
webbrowser.open = lambda url, *args, **kwargs: seen["sent"].append(url.split("/")[2]) or True


class Terminal:
    encoding = "utf-8"

    def isatty(self):
        return True

    def readline(self, *args):
        seen["asked"].append("a line")
        return ""

    @property
    def buffer(self):
        seen["asked"].append("the program at the other end")
        raise EOFError


def nobody(prompt=""):
    seen["asked"].append(str(prompt))
    raise EOFError


builtins.input, sys.stdin = nobody, Terminal()
started = subprocess.Popen


class Popen(started):
    def __init__(self, command, *args, **kwargs):
        words = [command] if isinstance(command, (str, os.PathLike)) else list(command)
        if Path(str(words[0])).stem.lower() not in READERS:
            seen["ran"].append(" ".join(Path(str(one)).name for one in words[:3]))
            self.returncode = 0
            raise FileNotFoundError(2, "this test starts no such program", str(words[0]))
        super().__init__(command, *args, **kwargs)


subprocess.Popen = Popen
from manuscript_guard import cli



def found(values):
    # What is at each path the values hold: a file, a folder or nothing.
    listed = {name: one if isinstance(one, list) else [one] for name, one in values.items()}
    return {name: ["file" if one.is_file() else "folder" if one.is_dir() else None for one in paths]
            for name, paths in listed.items() if paths and isinstance(paths[0], Path)}


root, out = Path(sys.argv[1]), sys.stdout
for number, line in enumerate(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))):
    folder = root.parent / f"run-{number}"
    shutil.copytree(root, folder)
    os.chdir(folder)
    for one in seen.values():
        one.clear()
    values = vars(cli.build_parser().parse_args(line))
    before = found(values)
    said = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        try:
            code = cli.main(line)
        except SystemExit as stop:
            code = stop.code
        except EOFError:
            code = "the end of its input"
    after = found(values)
    os.chdir(root.parent)
    said = said.buffer.getvalue().decode("utf-8", "replace")
    print(json.dumps({"line": line, "code": code, "said": said[-600:],
                      "before": before, "after": after,
                      **{name: sorted(set(what)) for name, what in seen.items()}}), file=out)
"""

SEARCH = ["references", "--search", "c1", "--terms", "drug class hepatic injury",
          "--as", "Ada Example"]  # fmt: skip
#: The lines watched: one at least for each command that can be run without a build, on the
#: example, with a work it cites by its DOI and a claim marked; and with each option that
#: starts or stops an effect. `{paper}` is a paper of its own to audit, `{small}` a project
#: just made. In parts, so that they run side by side.
WATCHED: dict[str, list[list[str]]] = {
    "literature": [
        ["search", "liver injury"], ["search", "liver injury", "--dry-run"],
        ["lookup", "--again"], ["lookup", "--again", "--dry-run"],
        SEARCH, [*SEARCH, "--dry-run"], ["references"],
        ["audit", "{paper}", "--against", "results", "--lookup"],
        ["audit", "{paper}", "--against", "results", "--lookup", "--dry-run"],
        ["audit", "{paper}", "--against", "results"],
        ["fetch", "STROBE", "--url", "https://journal.example/strobe.docx"],
        ["style"], ["style", "--dry-run"],
        ["communicate", "orcid"], ["communicate", "status"],
        ["sync-bib"], ["passages"], ["read", "code"], ["cite"], ["related"],
        ["record", "value", "--citekey", "x", "--locator", "p. 1"],
        ["compare", "{paper}", "{paper}", "--out", "new/compared.html"],
        ["audit", "{paper}", "--against", "results", "--cited", "cited.csv"],
        ["audit", "{paper}", "--against", "results", "--commented", "commented.docx"],
        ["audit", "{paper}", "--against", "results", "--editor", "--report-draft", "draft.md"],
        ["audit", "{paper}", "--against", "results", "--editor", "--letter", "letter.md"],
        ["trace", "--csv", "trace.csv", "--xlsx", "trace.xlsx"],
        ["dictionary", "--csv", "dictionary.csv", "--redcap", "redcap.csv"],
        ["checker", "build", "--for", "Ada Example", "--output", "page.html"],
        ["covering-letter", "--begin"],
    ],
    "the rest": [
        ["review", "--run", "--round", "2"], ["review", "--run", "--round", "2", "--yes"],
        ["review", "--run", "--round", "2", "--dry-run"], ["review", "--providers"], ["review"],
        ["review", "--figures"],
        ["doctor"], ["report-issue", "--title", "x"], ["report-issue", "--title", "x", "--open"],
        ["verify"], ["lsp"], ["serve"], ["mcp"],
        ["check", "{small}"], ["next", "{small}"], ["render", "{small}"], ["methods", "{small}"],
        ["init", "new", "--title", "x"], ["setup", "questions"], ["stages"], ["journal"],
        ["set", "english_variant", "en-GB"], ["install-skills", "--verify"], ["screen", "{paper}"],
        ["explain", "manuscript/main.md"], ["bind"], ["impact", "authors.yaml"], ["reworded"],
        ["checklist", "--json"], ["checklist", "--item", "4", "--take-back"],
        ["checklist"], ["transcribe"], ["harvest"], ["values"], ["trace"], ["models"],
        ["dictionary"], ["palettes"], ["checker", "status"], ["respond"], ["vault", "check"],
        ["covering-letter"],
        ["approve", "--as", "Nobody"], ["sign", "--finding", "x", "--as", "Nobody"],
        ["approve", "--json"], ["sign", "--json"],
        ["declare", "ai-use", "--as", "Ada Example", "--none"], ["review", "--ai-use", "--json"],
        ["package", "--dry-run"], ["confidential", "start", "theirs", "{paper}"],
        ["confidential", "delete", "{marked}"], ["confidential", "delete", "{marked}", "--dry-run"],
        # With a model it asks only where Ollama says that it runs here: `test_confidential_read`.
        ["confidential", "read", "{marked}", "--dry-run"],
    ],
}  # fmt: skip

#: The commands no line above runs, each with the test that shows what it does: those that build
#: a document, and the ones that need another program or a host stood up for them. `SAID` holds
#: every row, theirs too.
NOT_WATCHED = {
    "build": "tests/test_declared.py::test_only_a_live_build_and_import_fetch_what_a_paper_names",
    "submit": "tests/test_declared.py::test_only_a_live_build_and_import_fetch_what_a_paper_names",
    "import": "tests/test_declared.py::test_only_a_live_build_and_import_fetch_what_a_paper_names",
    "deposit": "tests/test_deposit_remote.py::"
               "test_a_sandbox_doi_is_reserved_recorded_and_never_written",
    "proof": "tests/test_declared.py::test_only_these_modules_open_a_connection_or_ask",
    "sync-sources": "tests/test_fetch_sources.py::test_a_dry_run_asks_the_web_nothing",
}  # fmt: skip


@pytest.fixture
def watched_paper(built_example: Path, tmp_path: Path) -> Path:
    """The example, where each command that sends has something to send."""
    root = tmp_path / "paper"
    shutil.copytree(built_example, root, ignore=shutil.ignore_patterns("build", "__pycache__"))
    case.given_a_doi(root)
    currency.mark(load_project(root)[0], case.MARKED, "@" + case.CITED_KEY, "Ada Example")
    _lookup(root)
    with (root / "paper.yaml").open("a", encoding="utf-8", newline="\n") as paper:
        paper.write("\nreview:\n  models: [openai/model-a]\n"
                    "\ncommunication:\n  enabled: true\n"
                    "\npublication:\n  doi: 10.5555/this.paper\n")  # fmt: skip
    (profile,) = (root / "profiles" / "journals").glob("demo-journal.yaml")
    with profile.open("a", encoding="utf-8", newline="\n") as journal:
        journal.write("\nreferences: {csl: vancouver}\n")
    return root


def _watch(root: Path, lines: list[list[str]]) -> Iterator[dict[str, Any]]:
    """What each line did, run in one process of its own (`WATCH`)."""
    paper = root.parent / "submitted.md"
    paper.write_text(PAPER, encoding="utf-8")
    small = root.parent / "small"
    assert main(["init", str(small), "--title", "A small paper"]) == 0
    marked = root.parent / "marked"
    assert main(["confidential", "start", str(marked), str(paper)]) == 0
    listed = root.parent / "lines.json"
    listed.write_text(json.dumps([[one.format(paper=paper, small=small, marked=marked)
                                   for one in line]
                                  for line in lines]), encoding="utf-8")  # fmt: skip
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "CI": "true",
           "OPENAI_API_KEY": "invented-for-this-test"}  # fmt: skip
    env.pop("MANUSCRIPT_GUARD_NO_NETWORK", None)
    done = subprocess.run([sys.executable, "-c", WATCH, str(root), str(listed)],
                          env=env, capture_output=True, text=True, encoding="utf-8",
                          timeout=600)  # fmt: skip
    assert done.returncode == 0, done.stderr[-3000:]
    return map(json.loads, done.stdout.splitlines())


#: What the sentence shown to the person calls each host the lines reach.
CALLED = {
    "eutils.ncbi.nlm.nih.gov": "PubMed", "www.ebi.ac.uk": "Europe PMC", "doi.org": "doi.org",
    "api.crossref.org": "Crossref", "api.openalex.org": "OpenAlex",
    "api.datacite.org": "DataCite", "clinicaltrials.gov": "ClinicalTrials.gov",
    "raw.githubusercontent.com": "GitHub", "api.github.com": "GitHub", "github.com": "GitHub",
    "pub.orcid.org": "ORCID", "api.openai.com": "the model providers paper.yaml lists",
    "api.anaconda.org": "conda-forge",
    "journal.example": "from its publisher's address, or the one given",
}  # fmt: skip
#: What `doctor` asks through a program it starts, `apt list --upgradable` for one. It opens a
#: connection of its own only where something is missing that conda-forge would bring, so on a
#: machine that has it all, as CI's, the program is all there is to see.
BY_PROGRAM = declared.COMMANDS["doctor"].effects[0].says


def _wrong(saw: dict[str, Any], effects: list[dict[str, Any]], values: dict[str, Any]) -> list[str]:
    """How what a line did differs from the effects that apply to it."""
    asks = [one for one in effects if one["kind"] == declared.TERMINAL
            or (one["yes"] and not values.get(one["yes"]))]  # fmt: skip
    kinds = {one["kind"] for one in effects if one not in asks}
    wrong = []
    by_program = saw["ran"] and any(one["says"] == BY_PROGRAM for one in effects)
    if bool(saw["sent"] or by_program) != (declared.SENDS in kinds):
        wrong.append(f"it reached for {saw['sent']}")
    said = " ".join(one["says"] for one in effects if one["kind"] == declared.SENDS)
    wrong += [f"nobody is told that it asks {host}" for host in saw["sent"]
              if CALLED.get(host, host) not in said]  # fmt: skip
    if bool(saw["asked"]) != bool(asks):
        wrong.append(f"it asked {saw['asked']}")
    # What `serve` and `mcp` run is what they are asked for, which nobody did here.
    if declared.RUNS in kinds and not asks and not saw["ran"]:
        wrong.append("it ran nothing")
    if saw["ran"] and not kinds & {declared.RUNS, declared.INSTALLS, declared.SENDS}:
        wrong.append(f"it started {saw['ran']}")
    return wrong


def _wrong_paths(saw: dict[str, Any], roles: dict[str, tuple[str, ...]]) -> list[str]:
    """How what was at each path the line names differs from what the row says it is."""
    wrong = []
    for name, before in saw["before"].items():
        said = set(roles.get(name, ()))
        for was, now in zip(before, saw["after"][name], strict=True):
            if (was or now) == "folder" and declared.FOLDER not in said:
                wrong.append(f"{name} is a folder")
            if was == "file" and not said & {declared.READ, declared.WRITE}:
                wrong.append(f"{name} is a file")
            if was is None and now == "file" and declared.WRITE not in said:
                wrong.append(f"it wrote {name}")
            if now is None and said == {declared.WRITE} and saw["code"] in (0, 1):
                wrong.append(f"it did not write {name}")
    return wrong


def test_the_filter_s_sentence_is_of_the_filter_that_runs() -> None:
    """Better BibTeX's filter is not in the repository, so what it asks of the web was read in
    the file at this commit: a `mediabag.fetch` of Zotero's address on this computer, and one of
    https://retorque.re. When the pin moves, read the new file's, and then move it here."""
    from manuscript_guard.build import document

    assert document.LUA_COMMIT == "736265327bf5673d495730a3884dafe84f450788"
    for name in ("build", "submit"):
        said = [one.says for one in declared.COMMANDS[name].effects if "filter" in one.says]
        assert len(said) == 1 and "GitHub" in said[0] and "retorque.re" in said[0], name


def test_the_audit_s_sentence_names_the_registries_it_asks_and_no_other() -> None:
    """A recipient named and not asked would have the person think the registration was looked
    up there."""
    from manuscript_guard.auditing.registration import ASKED
    from manuscript_guard.registrations import CLINICALTRIALS, EU_PAS, ISRCTN, OSF

    called = {CLINICALTRIALS: "ClinicalTrials.gov", ISRCTN: "ISRCTN", OSF: "OSF", EU_PAS: "EU PAS"}
    (sends,) = declared.COMMANDS["audit"].effects
    assert {one for one, name in called.items() if name in sends.says} == set(ASKED)


@pytest.mark.parametrize("part", WATCHED)
def test_a_command_reaches_out_asks_and_runs_only_where_it_says_so(
    part: str, commands: dict, watched_paper: Path
) -> None:
    """And where it says so it does: a row that says too much is wrong too."""
    wrong = []
    for saw in _watch(watched_paper, WATCHED[part]):
        line = saw["line"]
        if line == ["mcp"] and importlib.util.find_spec("mcp") is None:
            continue
        values = _values(line)
        found = _wrong(saw, declared.applying(commands[line[0]], values), values)
        found += _wrong_paths(saw, declared.COMMANDS[line[0]].paths)
        wrong += [f"{' '.join(line)}: {one} ({saw['code']}: {saw['said']})" for one in found]
        # The row emptied, a line that reached out, asked or ran something is caught.
        if saw["sent"] or saw["asked"] or saw["ran"]:
            assert _wrong(saw, [], values), line
        assert not any(saw["after"].values()) or _wrong_paths(saw, {}), line
    assert not wrong, "\n\n".join(wrong)


def test_every_command_is_watched_or_names_the_test_that_answers_for_it() -> None:
    watched = {line[0] for lines in WATCHED.values() for line in lines}
    assert watched | NOT_WATCHED.keys() == declared.COMMANDS.keys()
    assert not watched & NOT_WATCHED.keys()
    for test in NOT_WATCHED.values():
        path, name = test.split("::")
        assert f"def {name}(" in (REPO / path).read_text(encoding="utf-8"), test


# ------------------------------------------------------------------ the doors, and the agent


def _doors(*names: str) -> set[str]:
    """The modules of the package whose code names one of `names`: a word, `input`, or one
    after a point, `.urlopen`."""
    found = set()
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if any(name in text for name in names) and any(
            (isinstance(node, ast.Name) and node.id in names)
            or (isinstance(node, ast.Attribute) and f".{node.attr}" in names)
            for node in ast.walk(ast.parse(text))
        ):
            found.add(path.relative_to(SRC).as_posix())
    return found


def test_only_these_modules_open_a_connection_or_ask() -> None:
    """A module that starts to open a connection, a page of the browser or a prompt fails here:
    say in `serve/declared.py` what the commands that reach it now do, and add it."""
    assert _doors("urlopen", ".urlopen", "build_opener", ".build_opener", ".HTTPConnection",
                  ".HTTPSConnection", "socket", "webbrowser") == {
        "build/document.py", "cli_setup.py", "deposit/remote/http.py", "lookup/download.py",
        "lookup/http.py", "panel/client.py", "reporting/fetch.py",
        "panel/assistant/streaming.py",  # a turn of the app's assistant, which `serve` takes
        "zotero/client.py",  # this computer's Zotero, which is asked on this computer
        "serve/jobs.py",  # a pair of sockets in place of a pipe to its own job, no address
        "hold.py",  # this computer's own name, asked of its system
    }  # fmt: skip
    assert _doors("input", ".stdin", "getpass") == {
        "cli_confidential.py", "cli_confidential_read.py", "cli_editor.py",
        "deposit/remote/command.py", "doctor/install.py", "panel/commands.py",
        "cli_journal_propose.py",
        "vault/person.py",
        "hooks_base.py", "editor/spare.py",  # an agent's hook and an editor, no command here
        "gates/declarations.py",  # a file that is an input, by that name
        "serve/jobs.py", "streams.py",  # a job's keys, written there and read, never a prompt
    }  # fmt: skip


def test_only_these_modules_have_pandoc_fetch_what_a_paper_names() -> None:
    """Pandoc fetches the images named by a web address where it writes a Word file, and the
    style where it formats the citations, but where it is kept from it (`build/offline.py`): a
    module that comes to one of these has its commands say that they send, or keeps pandoc
    from asking, and one added comes to `FETCHED` below."""
    assert _doors("build_document", ".build_document", "write_boxes", ".write_boxes") == {
        "build/document.py", "cli.py", "cli_build.py", "cli_review.py", "currency/comments.py",
        "deposit/preprint.py", "suggestions.py",
    }  # fmt: skip
    formats = {path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py")
               if '"--citeproc"' in path.read_text(encoding="utf-8")}  # fmt: skip
    assert formats == {"build/document.py", "build/latex_out.py", "build/response.py",
                       "checking/reading.py"}  # fmt: skip
    asking = {path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py")
              if "fetches=True" in path.read_text(encoding="utf-8")}  # fmt: skip
    assert asking == {"cli_review.py"}


#: A citation style that depends on another, by its web address, and one that depends on none.
DEPENDENT = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0"><info><title>A journal</title>
<id>{at}/journal</id><link href="{at}/style" rel="independent-parent"/>
<updated>2020-01-01T00:00:00+00:00</updated></info></style>"""
INDEPENDENT = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0"><info>
<title>A style</title><id>style</id><updated>2020-01-01T00:00:00+00:00</updated></info>
<citation><layout><text variable="title"/></layout></citation>
<bibliography><layout><text variable="title"/></layout></bibliography></style>"""


class _Web(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self.server.asked.append(self.path)
        if self.path != "/style":
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(INDEPENDENT.encode())

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def web(monkeypatch) -> Iterator[ThreadingHTTPServer]:
    """A web of this computer, which has one citation style and writes down what it is asked."""
    for proxy in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Web)
    server.asked = []
    server.at = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


LIVE = "build {paper} --skip-checks"
BUILT = "build {paper} --offline --skip-checks"
STYLED = f"{BUILT} --csl {{style}}"
#: Lines that have pandoc write the paper or format it, each with what stands ready before it, a
#: line run or the style's parent kept, and what is then asked for: the image the paper names by
#: a web address, or the style that the one given, `{style}`, depends on.
FETCHED = [
    ("", LIVE, "/image"),
    ("", "submit {paper} --skip-checks", "/image"),
    (LIVE, "import {built} {paper}", "/image"),
    ("", BUILT, ""),
    ("", STYLED, ""),
    ("", f"{BUILT} --annotated", ""),
    ("", "build {paper} --latex --skip-checks", ""),
    ("", "build {paper} --latex --skip-checks --csl {style}", ""),
    ("", "submit {paper} --offline --skip-checks", ""),
    (LIVE, "submit {paper} --skip-checks --document {built}", ""),
    ("", "deposit {paper} --target medrxiv --bundle preprint --dry-run", ""),
    ("", "sign {paper} --as Ada --finding DEPOSIT/custodian/medrxiv/preprint", ""),
]
#: The same of a paper with no image, built in the style while its parent was kept, which has
#: been taken away since: the pages are in the style the document was built in.
IN_THE_STYLE = [
    ("checker build {paper} --for Ada", ""),
    ("set --path {paper} stage internal-review", ""),
    ("import {built} {paper}", "/style"),
]


def _small_paper(root: Path) -> Path:
    paper = root / "small"
    assert main(["init", str(paper), "--title", "A small paper"]) == 0
    authors = paper / "authors.yaml"
    named = authors.read_text(encoding="utf-8").replace('given: ""', 'given: "Ada"', 1)
    authors.write_text(named.replace('family: ""', 'family: "Example"', 1), encoding="utf-8")
    return paper


def _argv(words: str, paper: Path) -> list[str]:
    built = paper / "build" / "manuscript.docx"
    return [one.format(paper=paper, style=paper / "journal.csl", built=built)
            for one in words.split()]  # fmt: skip


@pytest.fixture
def no_filter(monkeypatch, tmp_path: Path) -> None:
    """A live build of a paper that cites nothing asks Zotero nothing, and here downloads no
    filter: one that does nothing stands in for Better BibTeX's."""
    from manuscript_guard.build import document

    empty = tmp_path / "none.lua"
    empty.write_text("return {}\n", encoding="utf-8")
    monkeypatch.setattr(document, "ensure_zotero_lua", lambda _cache: empty)
    monkeypatch.delenv("CI", raising=False)


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.paper_view
@pytest.mark.parametrize(("first", "line", "asked"), FETCHED)
def test_only_a_live_build_and_import_fetch_what_a_paper_names(
    first: str, line: str, asked: str, commands: dict, web: ThreadingHTTPServer, tmp_path: Path,
    no_filter: None, monkeypatch, capsys,
) -> None:  # fmt: skip
    """By a live build and by `import`, and by nothing that builds the paper offline."""
    from manuscript_guard.deposit import command
    from manuscript_guard.findings import Report

    monkeypatch.setattr(command, "_checked", lambda *_: Report())
    paper = _small_paper(tmp_path)
    (paper / "journal.csl").write_text(DEPENDENT.format(at=web.at), encoding="utf-8")
    text = paper / "manuscript" / "main.md"
    # A line in the style names no image, which would stop the build before the style is asked of.
    if "{style}" not in line:
        text.write_text(text.read_text(encoding="utf-8") + f"\n![The flow]({web.at}/image)\n",
                        encoding="utf-8")  # fmt: skip
    if first:
        assert main(_argv(first, paper)) == 0, capsys.readouterr()
    web.asked.clear()
    main(_argv(line, paper))
    assert set(web.asked) == ({asked} if asked else set()), capsys.readouterr()
    assert declared.SENDS in _kinds(commands, _argv(line, paper)) or not asked


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.paper_view
@pytest.mark.parametrize(("line", "asked"), IN_THE_STYLE)
def test_a_style_whose_parent_is_gone_is_fetched_by_import_alone(
    line: str, asked: str, commands: dict, web: ThreadingHTTPServer, tmp_path: Path,
    no_filter: None, capsys,
) -> None:  # fmt: skip
    paper = _small_paper(tmp_path)
    parent = paper / "style.csl"
    parent.write_text(INDEPENDENT, encoding="utf-8")
    (paper / "journal.csl").write_text(DEPENDENT.format(at=web.at), encoding="utf-8")
    assert main(_argv(STYLED, paper)) == 0, capsys.readouterr()
    parent.unlink()
    main(_argv(line, paper))
    assert set(web.asked) == ({asked} if asked else set()), capsys.readouterr()
    assert declared.SENDS in _kinds(commands, _argv(line, paper)) or not asked


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
@pytest.mark.parametrize("kept_from_it", [True, False])
def test_the_response_in_word_fetches_nothing(
    kept_from_it: bool, commands: dict, web: ThreadingHTTPServer, tmp_path: Path, monkeypatch,
    capsys,
) -> None:  # fmt: skip
    """Not the image a reviewer names, and not the one in the entry of a work an answer cites,
    which nothing reads before pandoc does: a pandoc not kept from it asks for that one."""
    from manuscript_guard.build import offline

    paper = _small_paper(tmp_path)
    assert main(["respond", str(paper), "--open"]) == 0
    note = paper / "revision" / "round-1.yaml"
    held = yaml.safe_load(note.read_text(encoding="utf-8"))
    point = {"id": "1.1", "comment": f"See ![a plot]({web.at}/comment).", "response": "As [@a]."}
    held["reviewers"] = [{"id": "reviewer-1", "points": [point]}]
    note.write_text(yaml.safe_dump(held), encoding="utf-8")
    (paper / "literature" / "references.bib").write_text(
        f"@article{{a, author={{Example, Ada}}, year={{2020}},"
        f" title={{A plot \\includegraphics{{{web.at}/image}}}}}}\n", encoding="utf-8")  # fmt: skip
    if not kept_from_it:
        monkeypatch.setattr(offline, "environment", lambda: None)
    line = ["respond", str(paper), "--word"]
    main(line)
    assert set(web.asked) == (set() if kept_from_it else {"/image"}), capsys.readouterr()
    assert declared.SENDS not in _kinds(commands, line)


@pytest.mark.parametrize("name", TOOLS)
def test_a_tool_an_agent_has_does_nothing_a_person_is_asked_about(
    name: str, commands: dict
) -> None:
    """`mcp`'s tools say which ask the web, by hand: the rows and they must agree. And none of
    them, with whatever it takes, is a person's act, installs, runs a script or asks."""
    tool = TOOLS[name]
    command = commands[tool.command]
    kinds = {one["kind"] for given in [{}, *({one: "x"} for one in tool.takes)]
             for one in declared.applying(command, {**given, **tool.fixed})}  # fmt: skip
    assert kinds == ({declared.SENDS} if tool.asks_the_web else set())
