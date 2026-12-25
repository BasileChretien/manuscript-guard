"""A command's arguments as a JSON Schema, and the command line written back from values.

A front end draws a form for any command from what `capabilities` says of its arguments, and
writes the command line from what the person filled in. Both come from the parser `--help`
prints, so a command or an option added to the parser is in the form the day it is added.

Each argument is a property keyed by its `dest`. Beside JSON Schema's own words, a property
holds `x-argv`, which says how it is written: `{"option": "--stage"}` in full (the parser takes
no abbreviation, `cli._Parser`) or `{"position": 0}` among the positionals, with `"each": true`
for an option written once for each of its values, and `"sets"` for a flag, the value it gives
when it is written; `x-kind` for a
string, which says what the text is (`path` or `text`), and for a number of `seconds`;
`x-const` for an option that can be given without its value, and then means that value; and
`x-default` in words where the default is no value JSON holds. A number's `minimum` and
`maximum` are those of its type in the parser (`cli.Whole`). The options argparse holds apart are
listed in `x-exclusive`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

#: The current folder, as the commands' defaults give it: `Path.cwd()` or `Path(".")`.
HERE = "the folder the command runs in"


def _kinds() -> dict[Any, str]:
    """What the text of an argument of each type is. A type no row names is plain text, which
    `tests/test_serve.py` holds: a new type joins this table and the sampler's."""
    return {Path: "path"}


def _whole(given: Any) -> dict[str, Any] | None:
    """The schema of a whole number with the limits its type holds, or None where `given` is
    another type."""
    from manuscript_guard import cli, verify

    if given is cli._seconds:
        return {"type": "integer", "x-kind": "seconds", "minimum": 1,
                "maximum": verify.MOST_SECONDS}  # fmt: skip
    if isinstance(given, cli.Whole):
        most = {} if given.most is None else {"maximum": given.most}
        return {"type": "integer", "minimum": given.least, **most}
    return None


def _item(action: argparse.Action) -> dict[str, Any]:
    """The schema of one value of `action`."""
    if action.choices is not None:
        values = list(action.choices)
        kind = "integer" if all(isinstance(v, int) for v in values) else "string"
        return {"type": kind, "enum": values}
    whole = _whole(action.type)
    if whole is not None:
        return whole
    if action.type is float:
        return {"type": "number"}
    return {"type": "string", "x-kind": _kinds().get(action.type, "text")}


def _many(action: argparse.Action) -> bool:
    """Whether the action keeps a list."""
    if isinstance(action, (argparse._AppendAction, argparse._ExtendAction)):
        return True
    return action.nargs in ("*", "+") or isinstance(action.nargs, int)


def _default(action: argparse.Action) -> dict[str, Any]:
    default = action.default
    if default is None or default is argparse.SUPPRESS:
        return {}
    if isinstance(default, Path):
        return {"x-default": HERE} if default in (Path("."), Path.cwd()) else {
            "default": default.as_posix()}  # fmt: skip
    if isinstance(default, (bool, int, float, str)):
        return {"default": default}
    if isinstance(default, (list, tuple)) and all(
        isinstance(one, (bool, int, float, str)) for one in default
    ):
        return {"default": list(default)}
    return {"x-default": repr(default)}


def _property(action: argparse.Action, position: int | None) -> dict[str, Any]:
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        schema: dict[str, Any] = {"type": "boolean"}
    elif _many(action):
        schema = {"type": "array", "items": _item(action)}
        if action.nargs == "+" or isinstance(action, argparse._ExtendAction):
            schema["minItems"] = 1
        if isinstance(action.nargs, int):
            schema["minItems"] = schema["maxItems"] = action.nargs
    else:
        schema = _item(action)
    if action.help and action.help is not argparse.SUPPRESS:
        schema["description"] = action.help % {"default": action.default, "prog": ""} if (
            "%(" in action.help) else action.help  # fmt: skip
    schema.update(_default(action))
    if action.nargs == "?" and action.option_strings and action.const is not None:
        schema["x-const"] = action.const
    written = sorted(action.option_strings, key=lambda one: (not one.startswith("--"), one))
    argv: dict[str, Any] = {"option": written[0]} if written else {"position": position}
    if isinstance(action, argparse._AppendAction):
        argv["each"] = True
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        argv["sets"] = action.const
    schema["x-argv"] = argv
    return schema


def _required(action: argparse.Action) -> bool:
    if action.option_strings:
        return bool(action.required)
    return action.nargs not in ("?", "*")


def schema_of(command: argparse.ArgumentParser) -> dict[str, Any]:
    """The JSON Schema of a command's arguments: every argument but `--help`."""
    properties: dict[str, Any] = {}
    required: list[str] = []
    position = 0
    for action in command._actions:
        if isinstance(action, argparse._HelpAction):
            continue
        if action.option_strings:
            properties[action.dest] = _property(action, None)
        else:
            properties[action.dest] = _property(action, position)
            position += 1
        if _required(action):
            required.append(action.dest)
    schema: dict[str, Any] = {"type": "object", "properties": properties,
                              "additionalProperties": False}  # fmt: skip
    if required:
        schema["required"] = required
    exclusive = [
        [one.dest for one in group._group_actions] for group in command._mutually_exclusive_groups
    ]
    if exclusive:
        schema["x-exclusive"] = exclusive
    return schema


def _text(value: Any) -> str:
    # JSON Schema takes `3600.0` for an integer, and the parser does not.
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value.as_posix() if isinstance(value, Path) else str(value)


def command_line(name: str, schema: dict[str, Any], values: dict[str, Any]) -> list[str]:
    """The command line that gives `values`, written by what `schema` says of each argument.

    A value left out, or None, is not written, nor is a flag that is off. An option that takes
    one value is written as `--option=value`, so that a value starting with `-` is not read
    as an option. The positionals come after the options, behind `--`, so that an option that
    takes several values does not take them too, and a positional starting with `-` is not
    read as an option. Among the several values of one option nothing keeps a value from being
    read as an option: `jobs.asked` refuses one that would be.
    """
    options: list[str] = []
    positionals: list[tuple[int, list[str]]] = []
    for dest, prop in schema["properties"].items():
        value = values.get(dest)
        if value is None:
            continue
        written = prop["x-argv"]
        if "position" in written:
            parts = [_text(one) for one in value] if prop["type"] == "array" else [_text(value)]
            positionals.append((written["position"], parts))
            continue
        option = written["option"]
        if prop["type"] == "boolean":
            if value == written["sets"]:
                options.append(option)
        elif "x-const" in prop and value == prop["x-const"]:
            options.append(option)
        elif prop["type"] == "array":
            options.extend(_many_values(option, written, prop, value))
        else:
            options.append(f"{option}={_text(value)}")
    rest = [part for _, parts in sorted(positionals) for part in parts]
    return [name, *options, *(["--", *rest] if rest else [])]


def _many_values(option: str, written: dict[str, Any], prop: dict[str, Any],
                 value: list[Any]) -> list[str]:  # fmt: skip
    """An option that keeps a list: once for each value, or once with all of them. An empty
    list is the default where the default is one, and otherwise the option given bare."""
    if written.get("each"):
        return [f"{option}={_text(one)}" for one in value]
    if not value:
        return [] if prop.get("default") == [] else [option]
    return [option, *(_text(one) for one in value)]
