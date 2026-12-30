"""`manuscript-guard serve`: what the engine can do, told to a front end, and a map held to it.

The tests start `serve` as a process and speak to it in Content-Length frames, as the desktop
app will, so they check what the app receives (DESIGN.md, "The desktop app follows the engine,
which says what it can do"). What the document holds is held to where the engine keeps each
part: the commands to the parser `--help` prints, the gates to the gate modules, the features to
`docs/features.yaml` and the codes to the file `tools/finding_codes.py` derives.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

pytest.importorskip("pygls")

from pygls.exceptions import JsonRpcInvalidParams  # noqa: E402

from manuscript_guard.cli import HIDDEN_COMMANDS, Whole, build_parser  # noqa: E402
from manuscript_guard.contracts._schema import SCHEMA_DIR, load_schema  # noqa: E402
from manuscript_guard.serve import capabilities, jobs, parity  # noqa: E402
from manuscript_guard.serve.arguments import command_line  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cli import _typed_samples, sample_command_lines  # noqa: E402
from test_docs import declared_gates  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
#: The digest of the document's schema for each number of its shape. A change to the schema is
#: a decision: raise `capabilities.VERSION` (and the `$id`) for a change an app that read the
#: old shape would misread, or record the new digest under the same number where only a field
#: was added.
SHAPES = {1: "8532c172ec3b67ab7710d532f76780570276892496bf62983ada34fd253d7e5e"}
#: How long a test waits for an answer: the first `capabilities` imports every gate.
LIMIT = 120.0


class Serve:
    """`manuscript-guard serve` as a process, spoken to in Content-Length frames."""

    def __init__(self, env: dict[str, str] | None = None) -> None:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "manuscript_guard", "serve"], cwd=REPO, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )  # fmt: skip
        self.answers: dict[Any, dict] = {}
        #: The notifications the server sent, in order.
        self.notes: list[dict] = []
        #: Each frame as it came, and what the server wrote on its standard error, its log.
        self.frames: list[bytes] = []
        self.said: list[bytes] = []
        self.lock = threading.Condition()
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self.said.append(line)

    def _read(self) -> None:
        out = self.process.stdout
        assert out is not None
        while True:
            length = None
            while True:
                line = out.readline()
                if not line:
                    return
                if line in (b"\r\n", b"\n"):
                    break
                name, _, value = line.decode("ascii").partition(":")
                if name.lower() == "content-length":
                    length = int(value.strip())
            if length is not None:
                self.frames.append(out.read(length))
                message = json.loads(self.frames[-1].decode("utf-8"))
                with self.lock:
                    if "id" in message and "method" not in message:
                        self.answers[message["id"]] = message
                    else:
                        self.notes.append(message)
                    self.lock.notify_all()

    def send(self, message: dict) -> None:
        body = json.dumps(message).encode("utf-8")
        assert self.process.stdin is not None
        self.process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.process.stdin.flush()

    def ask(self, method: str, **params: Any) -> dict:
        """The whole answer to a request: `params` is left out where none are given, as a
        client may."""
        return self.answer(self.start(method, **params))

    def start(self, method: str, **params: Any) -> int:
        """Send a request, and return its id without waiting for the answer."""
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params:
            message["params"] = params
        self.send(message)
        return self.next_id

    def answer(self, asked: int, limit: float = LIMIT) -> dict:
        """The whole answer to the request `asked`, once it comes."""
        end = time.monotonic() + limit
        with self.lock:
            while asked not in self.answers:
                left = end - time.monotonic()
                assert left > 0, f"no answer to request {asked}"
                self.lock.wait(left)
            return self.answers.pop(asked)

    def cancel(self, asked: int) -> None:
        self.send({"jsonrpc": "2.0", "method": "$/cancelRequest", "params": {"id": asked}})

    def notes_of(self, asked: int, method: str) -> list[dict]:
        """The params of each notification `method` naming the request `asked`."""
        with self.lock:
            named = [one for one in self.notes if one.get("method") == method]
            return [one["params"] for one in named if one["params"].get("id") == asked]

    def until(self, test, what: str, limit: float = LIMIT) -> None:
        """Wait until `test()` holds, polling, and fail saying `what` did not happen."""
        end = time.monotonic() + limit
        while not test():
            assert time.monotonic() < end, f"{what} did not happen"
            time.sleep(0.05)

    def end(self, shutdown: bool = True) -> int:
        if shutdown:
            assert self.ask("shutdown") == {"jsonrpc": "2.0", "id": self.next_id, "result": None}
        self.send({"jsonrpc": "2.0", "method": "exit"})
        return self.process.wait(timeout=LIMIT)


@pytest.fixture(scope="module")
def served():
    server = Serve()
    yield server
    if server.process.poll() is None:
        server.process.kill()
        server.process.wait(timeout=LIMIT)


@pytest.fixture(scope="module")
def document(served: Serve) -> dict:
    """The document `serve` answers with, to a request with no `params`."""
    return served.ask("capabilities")["result"]


def _commands() -> dict[str, argparse.ArgumentParser]:
    (commands,) = [a for a in build_parser()._actions
                   if isinstance(a, argparse._SubParsersAction)]  # fmt: skip
    return dict(commands.choices)


# ------------------------------------------------------------------------- the document


def test_the_document_follows_its_schema_and_numbers_its_shape(document: dict) -> None:
    schema = load_schema(capabilities.SCHEMA)
    assert list(Draft202012Validator(schema).iter_errors(document)) == []
    assert document["version"] == capabilities.VERSION
    assert schema["$id"].endswith(f"/{capabilities.VERSION}")
    digest = hashlib.sha256((SCHEMA_DIR / "capabilities.schema.json").read_bytes()).hexdigest()
    assert SHAPES.get(capabilities.VERSION) == digest, (
        "the capabilities schema changed: raise capabilities.VERSION and its $id for a change an "
        "app reading the old shape would misread, or record this digest under the same number "
        f"in SHAPES where only a field was added: {digest}"
    )


def test_the_document_lists_every_command_help_lists_in_its_group(document: dict) -> None:
    from manuscript_guard.cli import COMMAND_GROUPS, DAILY_COMMANDS

    listed = [command["name"] for command in document["commands"]]
    assert sorted(listed) == sorted(set(_commands()) - HIDDEN_COMMANDS)
    assert listed == [name for _, names in COMMAND_GROUPS for name in names]
    daily = {command["name"] for command in document["commands"] if command["daily"]}
    assert daily == {name for name, _ in DAILY_COMMANDS}
    assert [group["name"] for group in document["groups"]] == [name for name, _ in COMMAND_GROUPS]


def test_the_document_lists_the_gates_the_features_and_the_codes(document: dict) -> None:
    from manuscript_guard.policy import STAGES

    assert {gate["id"] for gate in document["gates"]} == declared_gates()
    assert all(gate["says"] for gate in document["gates"]), "a gate with no words"
    source = yaml.safe_load((REPO / "docs" / "features.yaml").read_text(encoding="utf-8"))
    assert document["features"] == source["features"]
    assert document["work_stages"] == source["stages"]
    assert [stage["id"] for stage in document["paper_stages"]] == list(STAGES)
    derived = json.loads(capabilities.codes_file().read_text(encoding="utf-8"))
    assert {code["code"]: code["gates"] for code in document["codes"]} == derived["codes"]
    assert [one["prefix"] for one in document["code_prefixes"]] == derived["prefixes"]


def test_the_document_lists_the_tools_an_agent_may_be_given(document: dict) -> None:
    """From the one list, so that what the app says an assistant may do is what `mcp` allows."""
    from manuscript_guard.agent_tools.tools import TOOLS

    assert [tool["name"] for tool in document["tools"]] == list(TOOLS)
    commands = {command["name"]: command for command in document["commands"]}
    for told in document["tools"]:
        tool = TOOLS[told["name"]]
        assert told["arguments"] == tool.schema() and told["description"] == tool.description
        assert (told["writes"], told["asks_the_web"]) == (tool.writes, tool.asks_the_web)
        assert tool.takes <= set(commands[told["command"]]["arguments"]["properties"])


def test_each_command_says_the_features_that_name_it(document: dict) -> None:
    named = {command["name"]: set(command["features"]) for command in document["commands"]}
    for feature in document["features"]:
        for command in feature.get("commands") or ():
            assert feature["id"] in named[command], (command, feature["id"])


def test_every_command_with_json_has_a_row_of_outputs(document: dict) -> None:
    with_json = {name for name, command in _commands().items() if name not in HIDDEN_COMMANDS
                 and any("--json" in a.option_strings for a in command._actions)}  # fmt: skip
    assert set(capabilities.OUTPUTS) == with_json
    for command in document["commands"]:
        assert command["output"]["json"] == (command["name"] in with_json)
        for name in command["output"]["schemas"]:
            assert document["output_schemas"][name] == json.loads(
                (SCHEMA_DIR / name).read_text(encoding="utf-8"))


def test_every_type_an_argument_takes_has_a_kind_and_a_sample() -> None:
    """A type the document has no kind for would be shown as text, and one the sampler has no
    value for would be drawn with `x`: a new type joins both tables. A bare `int` is told as text
    too, which the parser then refuses: `Whole` says that it is a number, and from where."""
    from manuscript_guard.serve.arguments import _kinds

    known = {None, str, float, *_kinds(), *_typed_samples()} - {int}
    for name, command in _commands().items():
        for action in command._actions:
            held = isinstance(action.type, Whole) or action.type in known
            assert held, (name, action.dest, action.type)


def test_the_command_line_written_back_parses_to_the_same_values(document: dict) -> None:
    """Every line the sampler draws from the parser at the head is parsed, its values are
    given to the document's rules as the app would give them (JSON), and the line written
    back parses to the same values. A command or an option added later is drawn the same day."""
    by_name = {command["name"]: command for command in document["commands"]}
    lines = [argv for argv in sample_command_lines(build_parser()) if argv[0] in by_name]
    assert {argv[0] for argv in lines} == set(by_name), "every command is drawn"
    for argv in lines:
        parsed = vars(build_parser().parse_args(argv))
        schema = by_name[argv[0]]["arguments"]
        values = json.loads(json.dumps({dest: parsed[dest] for dest in schema["properties"]},
                                       default=lambda value: Path(value).as_posix()))  # fmt: skip
        again = command_line(argv[0], schema, values)
        assert vars(build_parser().parse_args(again)) == parsed, (argv, again)


def test_a_value_the_parser_would_take_for_an_option_is_refused(document: dict) -> None:
    """In every option that takes several values: the line written has no option that was not
    asked for. What the parser takes for a value is one, a row's label or a number below zero;
    since Python 3.14, whatever begins as such a number, `-12%` too; and, since a later release
    of Python 3.13, whatever stands second after an option that takes exactly two
    (`references --mark WORDS @KEY`)."""

    def line(name: str, schema: dict, values: dict) -> list[str]:
        written = command_line(name, schema, values)
        jobs._read_as_asked(written, schema, values)
        return written

    lists = [(command["name"], command["arguments"], dest)
             for command in document["commands"]
             for dest, prop in command["arguments"]["properties"].items()
             if prop["type"] == "array" and "option" in prop["x-argv"]
             and not prop["x-argv"].get("each")]  # fmt: skip
    assert ("audit", "against") in {(name, dest) for name, _, dest in lists}
    for name, schema, dest in lists:
        taken = {one: prop.get("enum", ["a"])[0] for one, prop in schema["properties"].items()}
        needed = {one: ["a"] if schema["properties"][one]["type"] == "array" else taken[one]
                  for one in schema.get("required", ()) if one != dest}  # fmt: skip
        exactly = schema["properties"][dest].get("maxItems")
        for option in ("--help", "-h", "--json", "-12%"):
            given = {**needed, dest: ["results", option]}
            try:
                written = line(name, schema, given)
            except JsonRpcInvalidParams as refused:
                assert "would be read as an option" in str(refused)
                continue
            assert exactly == 2 or option == "-12%", (name, dest, option)
            read = vars(build_parser().parse_args(written))
            bare = vars(build_parser().parse_args(line(name, schema, {**given, dest: ["a", "b"]})))
            read[dest] = [str(one) for one in read[dest]]
            assert read == {**bare, dest: ["results", option]}, (name, dest, option)
    audit = next(schema for name, schema, _ in lists if name == "audit")
    for value in ("- Female", "-0.5", "-", "-5"):
        values = {"paper": ["a.md"], "binary": ["Sex", value]}
        parsed = build_parser().parse_args(line("audit", audit, values))
        assert parsed.binary == ["Sex", value]


def test_what_an_option_given_bare_means_is_a_value_its_own_schema_takes(document: dict) -> None:
    """The value the document gives for it is taken by `run`, and written as the option bare:
    `checker --check` said `true`, and took text only."""
    bare = [(command["name"], dest, prop) for command in document["commands"]
            for dest, prop in command["arguments"]["properties"].items()
            if "x-const" in prop]  # fmt: skip
    assert ("checker", "check") in {(name, dest) for name, dest, _ in bare}
    for name, dest, prop in bare:
        errors = list(Draft202012Validator(prop).iter_errors(prop["x-const"]))
        assert errors == [], (name, dest)
        line = command_line(name, {"properties": {dest: prop}}, {dest: prop["x-const"]})
        assert line == [name, prop["x-argv"]["option"]]


def test_the_recap_checked_where_no_file_is_named_is_the_one_recap_writes(document: dict) -> None:
    from manuscript_guard.checking.recap import RECAP

    checker = next(one for one in document["commands"] if one["name"] == "checker")
    assert checker["arguments"]["properties"]["check"]["x-const"] == RECAP


# ------------------------------------------------------------- the line, with nothing run


def test_a_command_s_line_is_given_with_nothing_run(served: Serve, tmp_path: Path) -> None:
    values = {"title": "A study of -x", "path": "new paper"}
    answer = served.ask("line", command="init", values=values, folder=str(tmp_path))
    assert answer["result"] == {"line": ["init", "--title=A study of -x", "--", "new paper"]}
    assert not list(tmp_path.iterdir())


def test_the_line_is_the_one_run_answers_with(served: Serve, tmp_path: Path) -> None:
    asked = {"command": "stages", "values": {}, "folder": str(tmp_path)}
    ran = served.ask("run", **asked)["result"]
    assert served.ask("line", **asked)["result"] == {"line": ran["line"]}


def test_a_line_that_could_not_be_run_is_refused_as_run_refuses_it(served: Serve) -> None:
    for asked in ({"command": "nothing"}, {"command": "init", "values": {"loud": True}},
                  {"command": "search", "values": {}}, {"command": "search"}):  # fmt: skip
        refused, ran = served.ask("line", **asked)["error"], served.ask("run", **asked)["error"]
        assert refused["code"] == ran["code"] == -32602
        assert refused["message"] == ran["message"]


# ---------------------------------------------------------------------------- parity


def test_parity_with_the_document_s_own_map_is_empty(served: Serve, document: dict) -> None:
    own = parity.own_map(document)
    assert any(item["name"] == "install-skills" for item in own["commands"])
    answer = served.ask("parity", map=own)
    assert answer["result"] == {"missing": [], "unknown": []}


def test_parity_names_each_kind_the_map_lacks(served: Serve, document: dict) -> None:
    """The failing case: one of each kind taken out of the map, the command one whose name is
    also a feature's, which stays in the map."""
    taken = {"commands": "search", "gates": "G0", "features": "new-project",
             "codes": "ai-phrasing", "code_prefixes": "design-"}  # fmt: skip
    app_map = parity.own_map(document)
    assert any(item["name"] == "search" for item in app_map["features"])
    for kind, name in taken.items():
        app_map[kind] = [item for item in app_map[kind] if item["name"] != name]
    answer = served.ask("parity", map=app_map)["result"]
    assert answer == {"missing": [{"kind": kind, "name": name} for kind, name in taken.items()],
                      "unknown": []}  # fmt: skip


def test_parity_names_what_the_map_lists_and_the_engine_has_not(
    served: Serve, document: dict
) -> None:
    app_map = parity.own_map(document)
    app_map["commands"].append({"name": "invented", "shows": "screen"})
    app_map["codes"].append({"name": "never-reported", "shows": "generic"})
    answer = served.ask("parity", map=app_map)["result"]
    assert answer == {"missing": [], "unknown": [{"kind": "commands", "name": "invented"},
                                                 {"kind": "codes", "name": "never-reported"}]}


@pytest.mark.parametrize("app_map", [None, {"commands": "check"}, {"commands": [{"name": "x"}]}])
def test_a_map_of_another_shape_is_refused(served: Serve, app_map: Any) -> None:
    answer = served.ask("parity", map=app_map)
    assert answer["error"]["code"] == -32602 and "the map is refused" in answer["error"]["message"]


# ----------------------------------------------------------------------------- the server


def test_a_request_the_server_does_not_answer_is_refused(served: Serve) -> None:
    assert served.ask("check")["error"]["code"] == -32601


def test_exit_after_shutdown_ends_with_0_and_without_it_with_1() -> None:
    assert Serve().end(shutdown=True) == 0
    assert Serve().end(shutdown=False) == 1


def test_the_end_of_standard_input_ends_the_server() -> None:
    server = Serve()
    assert server.process.stdin is not None
    server.process.stdin.close()
    server.process.wait(timeout=LIMIT)


def test_without_pygls_serve_says_which_command_installs_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard import job_keys
    from manuscript_guard.cli import main
    from manuscript_guard.cli_editor import INSTALL_WITH

    # On Linux it would close this process, the tests' own, for good.
    monkeypatch.setattr(job_keys, "close_to_others", lambda: None)
    monkeypatch.setitem(sys.modules, "pygls", None)
    assert main(["serve"]) == 2
    said = capsys.readouterr().err.splitlines()
    assert len(said) == 2 and "`serve` needs the editor extra" in said[0]
    assert said[1].startswith(INSTALL_WITH)


def test_a_code_made_where_no_gate_is_named_has_none(document: dict) -> None:
    """A code's gates are those the source names where the finding is made. `binding-in-table`
    is made in `tables.py`, which names no gate, and G2 hands it on: the document lists none.
    `unclassified-number` is made under a `GATE` that `gates/numbers.py` imports, and a design
    round's seal is reported by the design review's gate."""
    gates = {code["code"]: code["gates"] for code in document["codes"]}
    assert gates["binding-in-table"] == []
    assert gates["unclassified-number"] == ["G2"]
    assert gates["design-reading-altered"] == ["G12"]


def test_a_code_an_audit_report_makes_as_its_own_item_is_listed(document: dict) -> None:
    """A code given to an item of `audit`'s or `compare`'s own report, directly or by a helper
    that makes the item, with the item's gate and what answers it."""
    codes = {code["code"]: code for code in document["codes"]}
    audits = {"skill": "paper-audit", "command": None, "who": "agent"}
    assert codes["abstract-conflict"] == {
        "code": "abstract-conflict", "gates": ["audit"], "binds_at": "design", "route": audits,
        "asks_nothing": False}  # fmt: skip
    assert codes["question-number-only-in"]["gates"] == ["audit"]
    assert codes["question-no-abstract"]["route"] == {**audits, "who": "author"}
    assert codes["unreadable"]["route"] == audits
    # A note asks nothing; a code nothing answers says so by having neither.
    assert codes["named"] == {"code": "named", "gates": ["compare"], "binds_at": "design",
                              "route": None, "asks_nothing": True}  # fmt: skip
    assert (codes["document-holds"]["route"], codes["document-holds"]["asks_nothing"]) == (
        None, False)  # fmt: skip


def test_the_codes_file_is_what_the_source_gives() -> None:
    """`data/finding_codes.json` is derived, and never edited by hand."""
    from test_guide import _finding_codes, reported_codes

    derived = _finding_codes().render(reported_codes())
    assert capabilities.codes_file().read_bytes() == derived.encode("utf-8"), (
        "src/manuscript_guard/data/finding_codes.json is stale: run python tools/finding_codes.py"
    )
