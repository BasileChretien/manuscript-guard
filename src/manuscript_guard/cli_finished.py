"""`review --finished FILE`: a person's reading filed whole and sealed (`finished_reading`).

A file, and not options: what somebody wrote of a paper would stand in a command line, which other
programs of the computer can read and which Windows ends at 32,767 characters.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: What `review` takes beside `--finished`: all else is in the file, or is another command.
_WITH_IT = {"finished", "dry_run"}
#: What `args` holds that nobody gave as an option.
_NOT_OPTIONS = {"command", "path", "func"}


def add_option(review: argparse.ArgumentParser) -> None:
    review.add_argument(
        "--finished", type=Path, metavar="FILE",
        help="file a person's reading whole, and seal it: FILE holds, as JSON or YAML, who read, "
        "as which reviewer of which round, the digest of the text they were shown, their verdict "
        "and what they found. A text that has changed since is refused. With --dry-run, say what "
        "would be found of each quote, and file nothing",
    )  # fmt: skip


def cmd_finished(args: argparse.Namespace) -> int:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.finished_reading import finish
    from manuscript_guard.text.shown import printable

    given = {name for name, value in vars(args).items() if value not in (None, False, [])}
    if given - _WITH_IT - _NOT_OPTIONS:
        print("manuscript-guard: --finished files the reading that FILE holds, which says all of "
              "it, and goes with --dry-run alone: `review --finished FILE`", file=sys.stderr)
        return 2
    if not args.finished.is_file():
        print(printable(f"manuscript-guard: there is no file {args.finished}"), file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    done = finish(project, read_structured(args.finished), look=args.dry_run)
    where, count = done.path.relative_to(project.root).as_posix(), len(done.record["findings"])
    found = f"{count} finding{'' if count == 1 else 's'}"
    print(printable(f"filed and sealed {where}: {found}" if done.filed
                    else f"would be filed as {where}: {found}"))  # fmt: skip
    if done.said:
        print(printable(done.said))
    if not done.filed:
        print("nothing was filed: --dry-run says what would be")
    return 0
