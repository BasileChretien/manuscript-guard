"""The limits of the numbers a command takes: in the capabilities document (docs/serve.md), so
that a form refuses what the engine would, and refused by the command's own parser, or by the
command itself for those of `LATER`."""

from __future__ import annotations

import pytest

from manuscript_guard.cli import Whole, build_parser
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.serve import capabilities


def _numbers() -> dict[tuple[str, str], dict]:
    """Each argument the document says is a number, or a list of them, whose limits are each
    one's, by its command and its name."""
    return {
        (command["name"], name): {**said, **said.get("items", {})}
        for command in capabilities.document()["commands"]
        for name, said in command["arguments"]["properties"].items()
        if "integer" in (said["type"], said.get("items", {}).get("type"))
    }


def _parsed(command: str, name: str, value: int) -> object:
    """What the parser gives for the option, the command's positionals filled in."""
    said = _numbers()[command, name]
    positional = {"harvest": ["out.csv"], "record": ["search"], "search": ["words"]}
    line = [command, f"{said['x-argv']['option']}={value}", *positional.get(command, ())]
    given = getattr(build_parser().parse_args(line), name)
    return given[0] if isinstance(given, list) else given


def test_only_the_options_named_here_leave_a_limit_to_their_command() -> None:
    from argparse import _SubParsersAction

    (sub,) = [a for a in build_parser()._actions if isinstance(a, _SubParsersAction)]
    assert {(name, action.dest) for name, command in sub.choices.items()
            for action in command._actions
            if isinstance(action.type, Whole) and action.type.later} == LATER  # fmt: skip


def test_each_number_says_its_limits() -> None:
    """Every number a command takes has a least, and these a most. One added later says its own:
    `cli.Whole` is the type of an option that takes one."""
    assert {key: (said.get("minimum"), said.get("maximum"))
            for key, said in _numbers().items()} == {
        ("audit", "minimum_cell_count"): (1, None),
        ("build", "round"): (1, None),
        ("check", "keep_round"): (1, None),
        ("harvest", "digits"): (0, 12),
        ("next", "keep_round"): (1, None),
        ("palettes", "colours"): (1, None),
        ("record", "records"): (0, None),
        ("references", "replaces"): (1, None),
        ("references", "reply"): (1, None),
        ("respond", "round"): (1, None),
        ("respond", "without"): (1, None),
        ("review", "place"): (1, None),
        ("review", "round"): (1, None),
        ("search", "limit"): (1, 50),
        ("search", "since"): (1000, 9999),
        ("verify", "timeout"): (1, 604800),
    }  # fmt: skip


def test_the_limits_are_those_the_engine_holds_elsewhere() -> None:
    from manuscript_guard import verify
    from manuscript_guard.lookup import search

    said = _numbers()
    assert said["search", "limit"]["maximum"] == search.MAX_LIMIT
    assert said["verify", "timeout"]["maximum"] == verify.MOST_SECONDS
    entry = load_schema("harvest")["$defs"]["entry"]["properties"]
    whole, by_column = entry["digits"]["oneOf"]
    for held in (whole, by_column["additionalProperties"]):
        assert {key: said["harvest", "digits"][key] for key in ("minimum", "maximum")} == {
            key: held[key] for key in ("minimum", "maximum")}  # fmt: skip


#: Refused by the command, whose `--json` says why (`cli.Whole`, `later`): test_audit_sections.py,
#: `test_a_minimum_below_one_is_refused`.
LATER = {("audit", "minimum_cell_count")}


@pytest.mark.parametrize("key", sorted(set(_numbers()) - LATER), ids=lambda key: "-".join(key))
def test_the_parser_takes_each_limit_and_nothing_past_it(key: tuple[str, str], capsys) -> None:
    said = _numbers()[key]
    for end, step in (("minimum", -1), ("maximum", 1)):
        if end not in said:
            continue
        assert _parsed(*key, said[end]) == said[end]
        with pytest.raises(SystemExit) as stopped:
            _parsed(*key, said[end] + step)
        assert stopped.value.code == 2
        printed = capsys.readouterr().err
        assert f"argument {said['x-argv']['option']}: " in printed
        assert str(said[end]) in printed.rsplit("error:", 1)[1], "the limit is said"


def test_a_number_past_its_limit_is_refused_before_the_line_is_written() -> None:
    """The form let 604801 seconds through, and `verify` refused it after the person said yes."""
    pytest.importorskip("pygls")
    from pygls.exceptions import JsonRpcInvalidParams

    from manuscript_guard.serve import jobs

    asked = {"command": "verify", "values": {"timeout": 604801}}
    with pytest.raises(JsonRpcInvalidParams, match="timeout: 604801 is greater than"):
        jobs.asked(asked, "line")
    taken = jobs.asked({**asked, "values": {"timeout": 604800}}, "line")
    assert taken.line == ["verify", "--timeout=604800"]
    # An integer to JSON Schema, which the parser would not read as written.
    taken = jobs.asked({**asked, "values": {"timeout": 3600.0}}, "line")
    assert taken.line == ["verify", "--timeout=3600"]
