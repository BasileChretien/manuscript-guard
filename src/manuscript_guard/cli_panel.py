"""`review --panel`: who reads a round, said before it has run and written one change at a time."""

from __future__ import annotations

import argparse
import sys
import textwrap
from collections.abc import Iterable
from typing import TYPE_CHECKING

from manuscript_guard.contracts import load_project
from manuscript_guard.text.shown import printable

if TYPE_CHECKING:
    from manuscript_guard.panel.composed import Composed

#: What goes with `--panel` alone, by the name `args` has it under, and what it is typed as.
_OPTIONS = {"start": "--start", "from_": "--from", "reviewer": "--reviewer", "role": "--role",
            "why": "--why", "read_by": "--read-by", "remove": "--remove",
            "rationale": "--rationale", "panel_digest": "--panel-digest"}  # fmt: skip
#: What is changed of one reviewer; `--remit` goes with `--record` too.
_OF_REVIEWER = {"role": "--role", "remit": "--remit", "why": "--why", "read_by": "--read-by",
                "remove": "--remove"}  # fmt: skip
#: Those of `review`'s other options that go with it.
_WITH_IT = frozenset({"panel", "round", "design", "remit", "json"})


def misused(args: argparse.Namespace, others: Iterable[str]) -> str | None:
    """Why the options given do not go together, or None. `others` are the rest of `review`'s,
    of which those of `_WITH_IT` go with these."""
    given = [name for name in _OPTIONS if _given(args, name)]
    if not args.panel:
        return (f"{_OPTIONS[given[0]]} goes with --panel, which says who reads a round"
                if given else None)  # fmt: skip
    other = next((name for name in others if name not in _WITH_IT and _given(args, name)), None)
    if other is not None:
        return ("--panel says and writes who reads a round, on its own, and not with "
                f"--{other.replace('_', '-')}")  # fmt: skip
    changed = [name for name in _OF_REVIEWER if _given(args, name)]
    if changed and args.reviewer is None:
        return f"{_OF_REVIEWER[changed[0]]} goes with --reviewer, which names whose it is"
    if args.reviewer is not None and not changed:
        return ("--reviewer says who, and one of --role, --remit, --why, --read-by and --remove "
                "what to change")  # fmt: skip
    if args.remove and len(changed) > 1:
        return "--remove takes the reviewer out, and goes with no other change of them"
    if args.start and _changes(args):
        return ("--start writes the panel as it starts; with a change it is written without "
                "--start")  # fmt: skip
    if args.panel_digest is not None and not (args.start or _changes(args)):
        return "--panel-digest goes with a change, or with --start"
    return None


def _given(args: argparse.Namespace, name: str) -> bool:
    return getattr(args, name, None) not in (None, False)


def _changes(args: argparse.Namespace) -> bool:
    return args.reviewer is not None or args.rationale is not None


def cmd_panel(args: argparse.Namespace) -> int:
    """Say who reads the round, or write what was asked and say that; with `--json`, as data."""
    from manuscript_guard.panel.composed import Change, change, composed
    from manuscript_guard.record import RecordError

    project, _ = load_project(args.path)
    if not (args.start or _changes(args)):
        now = composed(project, args.round, design=args.design, start=args.from_)
        print(now.as_json() if args.json else "\n".join(_lines(now)))
        return 0
    asked = Change(
        args.reviewer, role=args.role, remit=args.remit, why=args.why, readers=args.read_by,
        remove=args.remove, rationale=args.rationale,
    )  # fmt: skip
    try:
        done = change(project, asked, number=args.round, design=args.design, start=args.from_,
                      digest=args.panel_digest)  # fmt: skip
    except RecordError as error:
        print(f"manuscript-guard: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(done.as_json())
        return 0
    who = ", ".join(one["id"] for one in done.document["reviewers"])
    print(f"wrote {done.file}, for round {done.number}: {who}" if done.changed
          else f"{done.file} says so already")  # fmt: skip
    return 0


def _lines(now: Composed) -> list[str]:
    """Who reads the round, for a person at a terminal."""
    from manuscript_guard.panel.composed import BEFORE, FILE, STARTER

    whose = {FILE: f"Round {now.number}, as {now.file} has it",
             STARTER: f"{now.file} is not written yet. Round {now.number} would start from the "
                      "engine's own reviewers",
             BEFORE: f"{now.file} is not written yet. Round {now.number} would start from the "
                     f"reviewers of round {now.before}"}[now.source]  # fmt: skip
    lines = [f"{whose}:"]
    for one in now.document["reviewers"]:
        readers = [printable(str(reader)) for reader in one.get("readers") or ()]
        named = f": {printable(one['role'])}" if one.get("role") else ""
        lines += ["", f"{one['id']}{named}", *_told("looks at", one["remit"])]
        lines += _told("why", one["why"]) if one.get("why") else []
        lines += _told("read by", ", ".join(readers) or "every model of review.models, or "
                       "whoever files the reading")  # fmt: skip
    if now.source != FILE:
        lines += ["", "--start writes it as it is, and --reviewer with a change of one of them."]
        other = next((one for one in now.starts if one != now.source), None)
        if other is not None:
            lines.append(f"--from {other} starts from "
                         + (f"the reviewers of round {now.number - 1}." if other == BEFORE
                            else "the engine's own reviewers."))  # fmt: skip
    return lines


def _told(what: str, words: str) -> list[str]:
    return textwrap.wrap(f"{what}: {printable(' '.join(words.split()))}", 88,
                         initial_indent="  ", subsequent_indent="    ")  # fmt: skip


def add_options(review: argparse.ArgumentParser) -> None:
    """Those of `review --panel`, with which `--round`, `--design`, `--remit` and `--json` go."""
    one = review.add_argument_group("who reads a round")
    one.add_argument(
        "--panel", action="store_true",
        help="say who reads the round (--round, else the first somebody has not read): each "
        "reviewer, what they look at and why, and who reads it. Where the round has no panel "
        "yet, whom it would start from. Writes nothing without one of the options below. With "
        "--design, of a round that reads the plan",
    )  # fmt: skip
    one.add_argument(
        "--start", action="store_true", help="write the round's panel as it starts"
    )
    one.add_argument(
        "--from", dest="from_", choices=["starter", "before"],
        help="start from the engine's own reviewers, or from those of the round before; not "
        "given, from the first of the two that the round has",
    )  # fmt: skip
    one.add_argument(
        "--reviewer", metavar="ID",
        help="the reviewer to change, or to add where the panel has none of this name, with "
        "--remit. The rest of the file stays as it is. Once somebody has read, what they were "
        "asked is not changed",
    )  # fmt: skip
    one.add_argument("--role", metavar="TEXT", help="who the reviewer is; empty to take it out")
    one.add_argument(
        "--why", metavar="TEXT", help="why the paper needs this reviewer; empty to take it out"
    )
    one.add_argument(
        "--read-by", action="append", metavar="READER",
        help="who reads as this reviewer: a model of review.models (openai/<model>) or a "
        "person's name; once for each, in place of those there were, and empty for no list",
    )  # fmt: skip
    one.add_argument("--remove", action="store_true", help="take the reviewer out of the panel")
    one.add_argument(
        "--rationale", metavar="TEXT",
        help="why this panel, for this paper and this journal; empty to take it out",
    )  # fmt: skip
    one.add_argument(
        "--panel-digest", metavar="SHA256",
        help="write nothing unless the panel is still the file of this digest, as `review "
        "--panel --json` gave it, or `none` where it gave none",
    )  # fmt: skip


__all__ = ["add_options", "cmd_panel", "misused"]
