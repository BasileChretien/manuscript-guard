"""An app's map held to the engine: what the map lacks, and what it names that the engine has not.

The desktop app keeps a map of everything the engine has: each command, gate, feature, code
and start of a code, with how the app shows it, by a screen of its own (`screen`) or by the
screen drawn from the engine's description (`generic`). Its test sends the map to the engine
it bundles, and fails on any item `compare` returns. So an engine release that adds a command
fails the app's test until someone decides how the app shows it, and one that removes or
renames something the app names fails too (DESIGN.md, "The desktop app follows the engine,
which says what it can do"). The kinds are kept apart because a name can be in two: twenty
features have the name of a command.
"""

from __future__ import annotations

from typing import Any

SCHEMA = "app-map"
#: The kinds of a map, in the order `compare` reports them.
KINDS = ("commands", "gates", "features", "codes", "code_prefixes")
SHOWN = ("screen", "generic")


def names(document: dict[str, Any]) -> dict[str, list[str]]:
    """The names of each kind the capabilities document holds."""
    return {
        "commands": [one["name"] for one in document["commands"]],
        "gates": [one["id"] for one in document["gates"]],
        "features": [one["id"] for one in document["features"]],
        "codes": [one["code"] for one in document["codes"]],
        "code_prefixes": [one["prefix"] for one in document["code_prefixes"]],
    }


def own_map(document: dict[str, Any]) -> dict[str, Any]:
    """The map that lists everything `document` holds, each shown by the generic screen."""
    return {
        "engine": document["engine"],
        **{kind: [{"name": name, "shows": "generic"} for name in found]
           for kind, found in names(document).items()},
    }  # fmt: skip


class MapRefused(ValueError):
    """A map that is not of the shape `contracts/schemas/app-map.schema.json` gives."""


def held(app_map: Any) -> None:
    """Refuse a map its schema refuses, saying where (the first five places)."""
    from jsonschema import Draft202012Validator

    from manuscript_guard.contracts._schema import load_schema

    errors = sorted(Draft202012Validator(load_schema(SCHEMA)).iter_errors(app_map),
                    key=lambda error: [str(part) for part in error.absolute_path])  # fmt: skip
    if errors:
        raise MapRefused("; ".join(
            f"{'/'.join(str(part) for part in error.absolute_path) or '(root)'}: {error.message}"
            for error in errors[:5]))  # fmt: skip


def compare(document: dict[str, Any], app_map: Any) -> dict[str, list[dict[str, str]]]:
    """What the engine has and the map does not list (`missing`), and what the map lists and
    the engine has not (`unknown`), each as its kind and its name, in the order of `KINDS`
    and then of the names. A map of another shape is refused (`MapRefused`)."""
    held(app_map)
    has = names(document)
    missing, unknown = [], []
    for kind in KINDS:
        listed = {item["name"] for item in app_map.get(kind, ())}
        missing += [{"kind": kind, "name": name} for name in sorted(set(has[kind]) - listed)]
        unknown += [{"kind": kind, "name": name} for name in sorted(listed - set(has[kind]))]
    return {"missing": missing, "unknown": unknown}
