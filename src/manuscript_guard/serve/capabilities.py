"""What the engine can do, as `manuscript-guard serve` tells a front end.

The desktop app draws a screen for any command from its arguments, and a view for any finding,
from the engine it bundles (DESIGN.md, "The desktop app follows the engine, which says what it
can do"). This module writes that description: every command `--help` lists, with its
arguments as a JSON Schema and what it may do beyond the paper's folder (`declared`); every
gate; every feature and stage of `docs/features.yaml`; the stages a paper moves through;
every finding code with its gates, the stage from which it fails and the route `next` gives it;
the tools an AI agent may be given (`agent_tools`); and the app's own assistant (`assistant`).
Each part is read from where the engine keeps it. `parity` holds an app's map to it.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import json
import pkgutil
import re
from pathlib import Path
from typing import Any

#: The number of the document's shape. Raised only when the shape changes so that an app that
#: read the old one would misread the new: a field removed or renamed, or its meaning changed.
#: A field added does not raise it, nor does a command, gate, feature or code added or removed.
#: `tests/test_serve.py` keeps the digest of the schema beside it (`SHAPES`).
VERSION = 1
SCHEMA = "capabilities"

#: The schemas of what each command with `--json` prints, where one is written. A command
#: with `--json` and no schema maps to an empty tuple; `tests/test_serve.py` holds every
#: command with a `--json` option to a row here. The schemas of `build`, `package`, `respond` and
#: `review`'s rounds refer to that of `check` for their findings, `respond`'s to `build`'s for a
#: letter that was changed and kept, and `submit`'s to both, so a front end is given each.
OUTPUTS: dict[str, tuple[str, ...]] = {
    "approve": ("approve", "check"), "audit": ("audit",),
    "checklist": ("checklist", "check"),
    "bind": ("bind",), "build": ("build", "check"), "check": ("check",),
    "checker": ("checker-build", "checker-import", "checker-status"),
    "communicate": (), "compare": ("compare",),
    "confidential": ("confidential", "confidential-deletion", "confidential-read",
                     "confidential-reading"),
    "covering-letter": ("covering-letter", "check"),
    "doctor": ("doctor",), "impact": (), "import": ("import",),
    "journal": ("journal-rules", "journal-sending"), "next": ("next",),
    "package": ("packaging", "check"), "palettes": (), "passages": (),
    "proof": ("proof",), "read": (), "references": (), "related": (),
    "respond": ("respond", "check", "build", "letter"),
    "review": ("review-rounds", "check", "ai-use", "figures", "review-providers",
               "review-sending", "review-answer", "review-panel", "review-suggestions"),
    "reworded": (), "screen": (), "search": (),
    "setup": ("setup-questions", "setup-applied"), "sign": ("sign", "check"),
    "submit": ("submit", "build", "check", "submit-made"), "trace": (),
}  # fmt: skip

_PACKAGE = Path(__file__).resolve().parent.parent
#: A gate module's docstring starts with the gate and its words: `"""G0: a manuscript ...`.
_DOC_GATE = re.compile(r"(G\d+r?): (.+?)\.?$")


def features_file() -> Path:
    """`docs/features.yaml`: in the package where the wheel takes it in, else in the checkout
    the package is run from, as `skillcopy.shipped` finds the skills."""
    packaged = _PACKAGE / "data" / "features.yaml"
    if packaged.is_file():
        return packaged
    return _PACKAGE.parents[1] / "docs" / "features.yaml"


def codes_file() -> Path:
    """The codes the source reports, which `tools/finding_codes.py` writes."""
    return _PACKAGE / "data" / "finding_codes.json"


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    (commands,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return dict(commands.choices)


def _helps(parser: argparse.ArgumentParser) -> dict[str, str]:
    (commands,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return {choice.dest: choice.help or "" for choice in commands._choices_actions}


def _commands(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from manuscript_guard import cli
    from manuscript_guard.serve import declared
    from manuscript_guard.serve.arguments import schema_of

    parser = cli.build_parser()
    commands = _subcommands(parser)
    helps = _helps(parser)
    daily = dict(cli.DAILY_COMMANDS)
    listed = []
    for group, names in cli.COMMAND_GROUPS:
        for name in names:
            command = commands[name]
            arguments = schema_of(command)
            effects, undeclared = declared.of_command(name, arguments)
            listed.append({
                "name": name,
                "group": group,
                "daily": name in daily,
                "help": helps[name],
                "description": command.description or "",
                "arguments": declared.with_paths(name, arguments),
                "effects": effects,
                "undeclared": undeclared,
                "output": {
                    "json": any("--json" in a.option_strings for a in command._actions),
                    "schemas": [f"{one}.schema.json" for one in OUTPUTS.get(name, ())],
                },
                "features": [entry["id"] for entry in features
                             if name in (entry.get("commands") or ())],
            })  # fmt: skip
    return listed


def _gate_words(module) -> str | None:
    """The words a gate module's docstring opens with, for a gate `gates.GATES` gives none."""
    first = (module.__doc__ or "").strip().splitlines()[:1]
    found = _DOC_GATE.match(first[0]) if first else None
    return found.group(2) if found and found.group(1) == module.GATE else None


def _gates() -> list[dict[str, Any]]:
    """Each gate a module of `gates` declares, as `docs/gates.md` lists them, with its words.
    G0's are kept in its module and not in `gates.GATES`, whose length the audit's reports
    print as the number of gates."""
    import manuscript_guard.gates as gates

    declared: dict[str, str | None] = {}
    for found in pkgutil.iter_modules(gates.__path__):
        module = importlib.import_module(f"manuscript_guard.gates.{found.name}")
        gate = getattr(module, "GATE", None)
        if isinstance(gate, str):
            declared[gate] = gates.GATES.get(gate) or _gate_words(module)
    return [{"id": gate, "says": declared[gate]}
            for gate in sorted(declared, key=lambda g: int(g[1:].rstrip("r")))]  # fmt: skip


def _codes() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from manuscript_guard.guide.routes import NO_ACTION, route_of
    from manuscript_guard.policy import binds_at

    def route(code: str) -> dict[str, Any] | None:
        found = route_of(code)
        return None if found is None else found.as_dict()

    derived = json.loads(codes_file().read_text(encoding="utf-8"))
    codes = [{"code": code, "gates": gates, "binds_at": binds_at(code), "route": route(code),
              "asks_nothing": code in NO_ACTION}
             for code, gates in derived["codes"].items()]  # fmt: skip
    prefixes = [{"prefix": prefix, "route": route(prefix)} for prefix in derived["prefixes"]]
    return codes, prefixes


def _tools() -> list[dict[str, Any]]:
    """What an agent may be given, from the list `mcp` gives them from."""
    from manuscript_guard.agent_tools.tools import TOOLS

    return [{"name": tool.name, "title": tool.title, "description": tool.description,
             "command": tool.command, "arguments": tool.schema(), "writes": tool.writes,
             "asks_the_web": tool.asks_the_web} for tool in TOOLS.values()]  # fmt: skip


@functools.cache
def document() -> dict[str, Any]:
    """The capabilities document, which `contracts/schemas/capabilities.schema.json`
    describes. Built once for each process: what it reads does not change while it runs."""
    import yaml

    from manuscript_guard import __version__, cli
    from manuscript_guard.contracts._schema import load_schema
    from manuscript_guard.policy import DESCRIPTIONS, STAGES
    from manuscript_guard.serve import assistant

    listed = yaml.safe_load(features_file().read_text(encoding="utf-8"))
    features = listed["features"]
    commands = _commands(features)
    codes, prefixes = _codes()
    helper = assistant.described()
    named = sorted({one for command in commands for one in command["output"]["schemas"]}
                   | set(helper["schemas"]))  # fmt: skip
    return {
        "version": VERSION,
        "engine": __version__,
        "groups": [{"name": group, "commands": list(names)} for group, names in cli.COMMAND_GROUPS],
        "commands": commands,
        "gates": _gates(),
        "work_stages": listed["stages"],
        "features": features,
        "paper_stages": [{"id": stage, "says": DESCRIPTIONS[stage]} for stage in STAGES],
        "codes": codes,
        "code_prefixes": prefixes,
        "tools": _tools(),
        "assistant": helper,
        "output_schemas": {name: load_schema(name.removesuffix(".schema.json")) for name in named},
    }
