"""`checker import`, and what `checker build`, `import` and `status` print with `--json`."""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING

from manuscript_guard.checking import told

if TYPE_CHECKING:
    from manuscript_guard.checking.approving import Approval
    from manuscript_guard.checking.incoming import Incoming
    from manuscript_guard.checking.items import Items
    from manuscript_guard.contracts.project import Project

RECAP = "recap"


def misplaced(args: argparse.Namespace) -> str:
    """Why an option given does not go with the verb, or ""."""
    if args.check is not None and args.verb != RECAP:
        return "--check belongs to `checker recap`"
    if args.json and args.verb == RECAP:
        return "--json is for `checker build`, `import` and `status`: a recap is a file to read"
    if args.verb != told.IMPORT and (args.dry_run or args.agreed is not None):
        return "--dry-run and --agreed belong to `checker import`"
    if args.dry_run and args.agreed is not None:
        return ("--agreed goes with an import that records, and --dry-run records nothing: give "
                "one of them")  # fmt: skip
    return ""


def recorded(args: argparse.Namespace, run: Callable[[argparse.Namespace], int]) -> int:
    """`run`, and with `--json` what it did as one object, alone on standard output, its
    sentences going to standard error. The object is printed too where the command stopped, with
    why."""
    with (
        told.recording(args.verb) as record,
        contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext(),
    ):
        record.status = run(args)
    if args.json:
        print(told.as_json(record))
    return record.status


def stops(code: str, says: str, **of: object) -> int:
    """The command stops: said, and told with its `code`."""
    print(f"manuscript-guard: {told.refused(code, says, **of)}", file=sys.stderr)
    return 2


def bring(project: Project, items: Items, args: argparse.Namespace) -> int:
    """`checker import`: say what each file is and what becomes of it, and record it, or with
    `--dry-run` write nothing. With `--agreed` it records only what a look gave that
    fingerprint of."""
    from manuscript_guard import cli
    from manuscript_guard.checking import incoming
    from manuscript_guard.checking.answers import NoOnePerson, Refused
    from manuscript_guard.checking.register import read_register
    from manuscript_guard.checking.store import DECISIONS, AnswersError, read_answers
    from manuscript_guard.text.shown import unbroken

    if not args.answers:
        # Without this the missing flag reached `Path.read_text` on `None` and the author
        # got an AttributeError. A forgotten flag is not a bug in the project.
        return stops(told.NO_FILE,
                     "checker import needs the files the co-authors sent back: "
                     "`checker import --answers answers-<name>.json [more.json ...]`")  # fmt: skip
    register = read_register(project.root)
    screened = [cli._screened_first(path) for path in args.answers]
    # Every file is read, checked and held to the register before any is recorded: one refused
    # file leaves the record as it was, and the import can be run again without it.
    read = []
    for path in args.answers:
        try:
            read.append(read_answers(path, project_root=project.root, project=project,
                                     register=register))  # fmt: skip
        except AnswersError as exc:
            code = (told.NOT_ITS_PAGE if isinstance(exc, Refused) else
                    told.WHO if isinstance(exc, NoOnePerson) else told.UNREAD)  # fmt: skip
            # It can hold the name the file gives.
            return stops(code, unbroken(str(exc)), file=os.path.abspath(path))
    files = incoming.plan(project, items, zip(read, screened, strict=True))
    planned = told.incoming(project, files, register, items)
    stands = told.fingerprint(planned)
    told.said(files=planned, fingerprint=stands)
    if args.agreed is not None and args.agreed != stands:
        return stops(told.NOT_AGREED,
                     "what these files would record is not what was agreed to: the files, the "
                     "manuscript or the record changed since. Nothing is recorded; look again "
                     "with --dry-run")  # fmt: skip
    if not args.dry_run:
        done: list[Incoming] = []
        try:
            for one in incoming.write(project, files):
                done.append(one)
        except OSError as exc:
            # A spreadsheet that has the record open, as Excel holds it on Windows.
            told.said(written=bool(done) and incoming.recorded(done),
                      files=told.incoming(project, done, register, items))
            for one in done:
                _say(project, one, dry_run=False)
            left = ", ".join(one.answers.path.name for one in files[len(done):])
            return stops(told.NOT_WRITTEN,
                         f"{DECISIONS} could not be written ({exc}), so nothing from {left} is "
                         "recorded. Close whatever holds it open, and import again: what is "
                         "recorded already is not written twice.",
                         file=str((project.root / DECISIONS).resolve()))  # fmt: skip
        files = tuple(done)
        told.said(written=incoming.recorded(files),
                  files=told.incoming(project, files, register, items))  # fmt: skip
    for one in files:
        _say(project, one, dry_run=args.dry_run)
    filed = sum(len(filing.added) for one in files for filing in one.filings)
    if args.dry_run:
        print("Nothing is recorded: this was a look. The same command without --dry-run records "
              f"it, and with --agreed {stands} only if it would still do exactly this.")
    elif filed:
        print("G11 reports each note until it is answered in its record: what was done in "
              "`resolution`, or why it is left in `overridden`.")  # fmt: skip
    # As before: nothing that counts came in, and something was wrong with what did.
    counted = any(one.counts for one in files)
    return 1 if any(one.troubled for one in files) and not counted else 0


def _say(project: Project, one: Incoming, *, dry_run: bool) -> None:
    """What importing one file did, or, with `dry_run`, would do. Each sentence is one line,
    whatever the name, the title or the note in it holds: they are the file's, and a line of
    theirs would read as the tool's own."""
    from manuscript_guard.checking.store import (
        ALREADY,
        CHANGED,
        COUNTS,
        FLAGS,
        GONE,
        NOT_RECORDED,
    )
    from manuscript_guard.text.shown import unbroken

    def under(line: str) -> None:
        print(f"  {unbroken(line)}")

    answers = one.answers
    recorded, filed = ("to record", "to file") if dry_run else ("recorded", "filed")
    said = ["claimed: the file names no page in checks/bundles.csv, so the name is its word"
            ] if answers.claimed else []  # fmt: skip
    if answers.orcid_differs:
        said.append("ORCID differs from authors.yaml")
    elif answers.author is False:
        said.append("not an author in authors.yaml")
    marks = f" ({'; '.join(said)})" if said else " (from the page built for them)"
    print(unbroken(f"{answers.path.name}: {len(one.became(COUNTS))} decision(s) {recorded} for "
                   f"{answers.by}{marks}"))  # fmt: skip
    if already := one.became(ALREADY):
        under(f"{len(already)} answer(s) already recorded, not written again")
    for outcome in one.became(COUNTS):
        if (counted := outcome.replaces) is not None:
            given = outcome.answer.get("at") or "no date"
            under(f"{recorded} in the place of their [{counted.status}] of "
                  f"{counted.when or 'no date'}: "
                  f"{outcome.called}, now [{outcome.decision.status}] of {given}"
                  + (f"; the note was: {counted.note}" if counted.note else ""))  # fmt: skip
    for outcome in one.became(CHANGED):
        under(f"{recorded}, counting for nothing: {outcome.called} — {outcome.why}; the note is "
              "kept")  # fmt: skip
    for outcome in one.became(GONE):
        under(f"{recorded}, counting for nothing: {outcome.called} — {outcome.why}")
    for outcome in one.became(NOT_RECORDED):
        under(f"not recorded: {outcome.called} — {outcome.why}")
    if dry_run:
        for outcome in one.outcomes:
            status = str(outcome.answer.get("status") or "").strip()
            if status in FLAGS:
                note = str(outcome.answer.get("note") or "").strip()
                under(f"[{status}] {outcome.called}: {note or '—'}")
    for filing in one.filings:
        where = filing.path.relative_to(project.root).as_posix()
        if filing.refused:
            under(f"notes from the page not filed in {where}: {filing.refused}.")
            continue
        if filing.document is not None:
            under(f"{len(filing.added)} note(s) from the page {filed} in {where}: "
                  f"{', '.join(filing.added)}")  # fmt: skip
        if filing.kept:
            under(f"{filing.kept} note(s) from the page filed already in {where}, not again")
        for identifier in filing.reworded:
            under(f"{identifier} reads differently in {answers.path.name}; the record keeps "
                  f"the words it was filed with.")  # fmt: skip
    if one.approval is not None:
        under(_approval(one.approval, recorded))


def _approval(one: Approval, recorded: str) -> str:
    """What becomes of the approval of the paper a file holds, in a sentence."""
    from manuscript_guard.checking.approving import APPROVES, EARLIER, NOT_RECORDED

    given = f"their approval of {one.at}"
    if one.became == APPROVES:
        return f"{given} {recorded}: they approve the paper as it is ({one.path.name})"
    if one.became == EARLIER:
        return (f"{given} {recorded}, of an earlier version ({one.path.name}): the paper, or what "
                "is printed in the authors' names, has changed since, and `submit` says so until "
                "they approve it as it is")  # fmt: skip
    return f"{given} not {'recorded' if one.became == NOT_RECORDED else 'written'}: {one.why}"
