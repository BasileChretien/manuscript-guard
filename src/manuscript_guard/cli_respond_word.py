"""`respond --word`: the response letter as a Word document, beside the one in text."""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Callable
from typing import Any

from manuscript_guard.contracts import load_project

#: What opens a round or gives one its copy, and writes no letter.
_OTHERS = {"open": "--open", "source": "--from", "sent": "--sent"}


def cmd_word(args: argparse.Namespace, respond: Callable[[argparse.Namespace], int]) -> int:
    """`respond` as ever, then the Word letter of the same rounds. With `--json` the object says
    where the rounds stand, alone on standard output, and the sentences go to standard error."""
    given = [flag for name, flag in _OTHERS.items() if getattr(args, name) not in (None, False)]
    if given:
        print(f"manuscript-guard: --word writes the letter of the rounds there are, so it is given "
              f"without {' or '.join(given)}", file=sys.stderr)  # fmt: skip
        return 2
    from manuscript_guard.answering import told

    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        status = respond(args)
        said = told.document(load_project(args.path)[0], submission=args.submission)
        if said["rounds"]:
            status = max(status, _letter(args, said))
    if args.json:
        print(told.as_json(told.document(load_project(args.path)[0], submission=args.submission,
                                         status=status)))  # fmt: skip
    return status


def _letter(args: argparse.Namespace, said: dict[str, Any]) -> int:
    """Write the letter, and say so; or say why there is none, and 1. At a submission one that is
    not ready is not written, and an earlier one is not left there to be sent; nor is one that
    fails what a built paper is held to."""
    from manuscript_guard.build import kept, response

    project, _ = load_project(args.path)
    output = project.path("build") / response.DOCUMENT
    name = output.relative_to(project.root).as_posix()
    unread = [one["file"] for one in said["rounds"] if not one["readable"]]
    why = f"{' and '.join(unread)} cannot be read as a round" if unread else (
        response.unfinished(said))  # fmt: skip
    if unread or (why and args.submission):
        if args.submission:
            kept.take_away(project, output)
        print(f"{name} was not written: {why}")
        return 1
    made = response.word(project, said)
    kept_back = args.submission and (made.why or not made.report.ok)
    if kept_back:
        kept.take_away(project, output)
        why = made.why or "a document that is sent may not hold what is found below"
        print(f"{name} was not written: {why}")
    else:
        print(f"wrote {name}")
        if made.why:
            print(f"  {response.draft(made.why)}")
    if made.not_held:
        print(f"  {made.not_held}")
    if made.report.findings:
        print(made.report.render(project.root))
    return int(bool(kept_back) or not made.report.ok)
