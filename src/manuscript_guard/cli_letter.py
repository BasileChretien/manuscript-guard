"""`covering-letter`: begin the letter to the journal, and say where it stands."""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

from manuscript_guard import covering_letter, covering_told
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.covering_letter import Letter
from manuscript_guard.findings import Report, lines_withheld
from manuscript_guard.policy import SUBMISSION, apply_stage


def cmd_covering_letter(args: argparse.Namespace) -> int:
    """Exits 0 with a letter just begun, or one that nothing stops; 1 where there is none, or
    something in it stops the submission; and 2 where one was to be begun and cannot be. With
    `--json` the object is alone on standard output, and the sentences go to standard error."""
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
        project, _ = load_project(args.path)
        letter, error, report = covering_letter.of(project), None, Report()
        unread: str | None = None
        if args.begin:
            try:
                letter = covering_letter.begin(project)
            except covering_letter.NotBegun as refused:
                error = (refused.why, str(refused))
                print(f"manuscript-guard: {refused}", file=sys.stderr)
        elif letter is None or not letter.path.is_file():
            error = ("none", _none(project, letter))
            print(error[1])
        if error is None and letter is not None:
            try:
                report = _read(project)
            except ContractError as exc:
                if not args.begin:
                    raise
                unread = lines_withheld(str(exc).strip())  # the letter is there all the same
            _said(project, letter, report, begun=args.begin)
            if unread is not None:
                print(f"What is in the letter was not looked at: {unread}")
        status = (0 if error is None else 2) if args.begin else int(
            error is not None or not report.ok)  # fmt: skip
    if args.json:
        print(covering_told.as_json(covering_told.document(
            project, letter, report, status=status, begun=args.begin and error is None,
            error=error, unread=unread)))  # fmt: skip
    return status


def _read(project: Project) -> Report:
    """What `check` finds in the letter at submission."""
    from manuscript_guard.gates.covering_letter import check_covering_letter

    namespace, _results, literature, _said = load_namespace(project)
    return apply_stage(check_covering_letter(project, namespace, literature.refused),
                       SUBMISSION)[0]  # fmt: skip


def _none(project: Project, letter: Letter | None) -> str:
    if letter is None:
        return ("there is no covering letter, and none can be begun until `target_journal` in "
                "paper.yaml names the journal")  # fmt: skip
    return (f"there is no covering letter to {letter.name or letter.journal}: `manuscript-guard "
            f"covering-letter --begin` begins {letter.file(project)} with what is on record")


def _said(project: Project, letter: Letter, report: Report, *, begun: bool) -> None:
    file = letter.file(project)
    if begun:
        print(f"wrote {file}, with what is on record. Each [TO BE WRITTEN: ...] is for you.")
    elif report.ok:
        print(f"{file} has nothing left that stops the submission")
    else:
        print(f"{file} is not ready: {len(report.failures)} of what is found stops the submission")
    if letter.asks:
        print("What the journal asks of it, which no check reads:")
        for rule, quote in letter.asks:
            print(f"  {rule} (“{quote}”)")
    # A letter just begun has its gaps, and to call each a failure would be to blame its author.
    if report.findings and not begun:
        print(report.render(project.root))


def add_covering_letter(sub: argparse._SubParsersAction) -> None:
    """Add `covering-letter`."""
    letter = sub.add_parser(
        "covering-letter",
        help="begin the covering letter to the journal, or say what it still lacks",
        description="The covering letter is a text of the project, covering-letters/<journal>.md, "
        "one for each journal and for each revision. `--begin` writes it with what is on record: "
        "the journal, the title, who corresponds, the earlier papers it overlaps with and the "
        "confirmations; and leaves a marked gap for what the paper reports and why this journal, "
        "which are yours to write. Without it, says what in the letter would stop the submission: "
        "a gap left, or a number typed by hand. `check` reads it too, and `submit` packs it, in "
        "text and as a Word document.",
    )
    letter.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    letter.add_argument(
        "--begin",
        action="store_true",
        help="write the letter to the journal paper.yaml names; one that is there is left as it is",
    )
    letter.add_argument(
        "--json",
        action="store_true",
        help="print where the letter stands, for a program to read; the sentences go to standard "
        "error",
    )
    letter.set_defaults(func=cmd_covering_letter)
