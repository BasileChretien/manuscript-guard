"""`respond --word`: the response letter as a Word document, beside the one in text."""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import ContractError

if TYPE_CHECKING:
    from manuscript_guard.answering.told import Letter
    from manuscript_guard.contracts.project import Project

#: What opens a round or gives one its copy, and writes no letter.
_OTHERS = {"open": "--open", "source": "--from", "sent": "--sent"}

#: Why there is no letter where nothing is there to answer, which `respond` has said by then.
NO_ROUND = "there are no revision rounds"


def cmd_word(args: argparse.Namespace, respond: Callable[[argparse.Namespace], int]) -> int:
    """`respond` as ever, then the Word letter of the same rounds. With `--json` the object says
    where the rounds stand and what became of the letter, alone on standard output, and the
    sentences go to standard error. It is printed too where the letter could not be made."""
    given = [flag for name, flag in _OTHERS.items() if getattr(args, name) not in (None, False)]
    if given:
        print(f"manuscript-guard: --word writes the letter of the rounds there are, so it is given "
              f"without {' or '.join(given)}", file=sys.stderr)  # fmt: skip
        return 2
    from manuscript_guard import build_told
    from manuscript_guard.answering import told
    from manuscript_guard.build import response
    from manuscript_guard.build.document import BuildError

    stopped: BuildError | None = None
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        try:
            status = respond(args)
        except ContractError as exc:
            # A round that cannot be read is told with the others, or ends the command below.
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            status = 2
        project, _ = load_project(args.path)
        said = told.document(project, submission=args.submission)
        output = project.path("build") / response.DOCUMENT
        letter = told.Letter(output, why=NO_ROUND)
        if said["rounds"]:
            with build_told.recording() as record:
                try:
                    letter = _letter(project, output, said, submission=args.submission)
                except BuildError as exc:
                    letter, stopped = told.Letter(output, why=str(exc)), exc
            letter = replace(letter, kept=tuple(record.kept))
            status = max(status, 2 if stopped else int(not letter.ok))
    if args.json:
        print(told.as_json(told.document(load_project(args.path)[0], submission=args.submission,
                                         status=status, letter=letter)))  # fmt: skip
    if stopped is not None:
        raise stopped  # `cli.main` says it, and ends with 2
    return status


def _letter(project: Project, output: Path, said: dict[str, Any], *, submission: bool) -> Letter:
    """Write the letter, and say so; or say why there is none. At a submission one that is not
    ready is not written, and an earlier one is not left there to be sent; nor is one that fails
    what a built paper is held to."""
    from manuscript_guard.answering.told import Letter
    from manuscript_guard.build import kept, response

    name = output.relative_to(project.root).as_posix()
    unread = [one["file"] for one in said["rounds"] if not one["readable"]]
    why = f"{' and '.join(unread)} cannot be read as a round" if unread else (
        response.unfinished(said))  # fmt: skip
    if unread or (why and submission):
        if submission:
            kept.take_away(project, output)
        print(f"{name} was not written: {why}")
        return Letter(output, why=why)
    made = response.word(project, said)
    kept_back = None
    if submission and (made.why or not made.report.ok):
        kept.take_away(project, output)
        kept_back = made.why or "a document that is sent may not hold what is found below"
        print(f"{name} was not written: {kept_back}")
    else:
        print(f"wrote {name}")
        if made.why:
            print(f"  {response.draft(made.why)}")
    if made.not_held:
        print(f"  {made.not_held}")
    if made.report.findings:
        print(made.report.render(project.root))
    return Letter(output, why=kept_back, draft=None if kept_back else made.why or None,
                  unknown=made.unknown, report=made.report)  # fmt: skip
