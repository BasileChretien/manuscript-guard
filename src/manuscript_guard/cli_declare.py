"""`manuscript-guard declare`: what an author declares in their own name (`ai_use_declared.py`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manuscript_guard.statement import PURPOSES

AI_USE = "ai-use"


def cmd_declare(args: argparse.Namespace) -> int:
    """Write an author's declaration of the AI use no record shows. Their own act."""
    from manuscript_guard import ai_use_declared as declared
    from manuscript_guard.contracts import find_root
    from manuscript_guard.paper_edit import Refused
    from manuscript_guard.text.shown import printable

    given = any((args.tool, args.provider, args.purpose, args.what))
    if args.none == given:
        print(
            "manuscript-guard: say what is declared: --none where no AI tool did anything the "
            "records do not show, or else, once for each, --tool, --purpose and --what",
            file=sys.stderr,
        )
        return 2
    root = find_root(args.path)
    try:
        uses = declared.uses_of(args.tool, args.purpose, args.what, args.provider)
        done = declared.declare(root, args.as_, uses, reviewed=args.reviewed,
                                replace=args.replace, agreed=args.agreed)  # fmt: skip
    except Refused as exc:
        why = printable(str(exc))
        print(f"manuscript-guard: {root / 'authors.yaml'} is as it was: {why}", file=sys.stderr)
        return 2
    for line in _said(done):
        print(printable(line))
    return 0


def _said(done) -> list[str]:
    from manuscript_guard.ai_use_told import told

    if done.unchanged:
        return [f"{done.path}: {done.block['declared_by']} declared this today already; nothing "
                "written"]  # fmt: skip
    lines = [f"{done.path}: {done.block['declared_by']}, {done.block['declared_on']}, declares"]
    lines += [f"  {use['tool']}, {use['purpose']}: {use['what']}" for use in done.block["uses"]]
    if not done.block["uses"]:
        lines.append("  that no AI tool did anything the records do not show")
    if done.block.get("reviewed"):
        lines.append("  that the authors reviewed what the tools produced and answer for the paper")
    if done.taken:
        lines.append(f"Taken out: {'; '.join(done.taken)}")
    if done.moved:
        lines.append(f"{done.moved} comment(s) of yours that stood in the declaration now stand "
                     "above it.")  # fmt: skip
    made = told(done.project)["statement"]
    if made["text"] is not None:
        lines += ["The statement is now:", f"  {made['text']}"]
    where = ", ".join(made["placed_in"])
    lines.append(f"{where} prints it." if where else
                 f"No file of the text prints it yet: write {made['written']} where the statement "
                 "goes.")  # fmt: skip
    return lines


def add_declare(sub: argparse._SubParsersAction) -> None:
    """Add `declare`."""
    declare = sub.add_parser(
        "declare",
        help="record an author's word for which AI tools were used beyond what the records show, "
        "for the AI-use statement; the author's own act",
        description="Writes `ai_use` in authors.yaml, in the author's name and with today's date, "
        "and keeps every other line. `review --ai-use` lists what the records show already. Give "
        "every use, those declared before too: a use left out is refused unless --replace is "
        "given. `{{statement.ai_use}}` in the text then prints the statement.",
    )
    declare.add_argument("subject", choices=[AI_USE], help="what is declared")
    declare.add_argument("path", nargs="?", type=Path, default=Path("."))
    declare.add_argument(
        "--as", dest="as_", required=True,
        help="the author who declares it: ORCID iD, e-mail address, full name or family name",
    )  # fmt: skip
    declare.add_argument(
        "--none", action="store_true",
        help="no AI tool did anything the records do not show",
    )  # fmt: skip
    declare.add_argument(
        "--tool", action="append", default=[],
        help="a tool, with its version, as the statement names it; once for each use",
    )  # fmt: skip
    declare.add_argument(
        "--purpose", action="append", default=[], choices=PURPOSES,
        help="what it was used for; once for each --tool, in the same order",
    )  # fmt: skip
    declare.add_argument(
        "--what", action="append", default=[],
        help="what it did, and what the authors did with what it gave; once for each --tool",
    )  # fmt: skip
    declare.add_argument(
        "--provider", action="append", default=[],
        help="who makes it; once for each --tool, empty for one with none, or not at all",
    )  # fmt: skip
    declare.add_argument(
        "--reviewed", action="store_true",
        help="the authors reviewed what the tools produced, edited it as needed, and take full "
        "responsibility for the paper; the statement then says so, as some journals ask",
    )  # fmt: skip
    declare.add_argument(
        "--replace", action="store_true",
        help="take out what stands there and is not given now: a use declared before, or words "
        "that are not in the form of a declaration",
    )  # fmt: skip
    declare.add_argument(
        "--agreed", metavar="FINGERPRINT",
        help="write nothing unless the records and the declaration are still those `review "
        "--ai-use --json` gave this fingerprint of, for a program that shows them itself",
    )  # fmt: skip
    declare.set_defaults(func=cmd_declare)


__all__ = ["add_declare", "cmd_declare"]
