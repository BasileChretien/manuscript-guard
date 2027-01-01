"""`review --finished FILE`: a person's reading filed whole: of the manuscript, which is sealed
(`finished_reading`), or of a figure (`finished_figure`). FILE says which, by its `schema`.

A file, and not options: what somebody wrote of a paper would stand in a command line, which other
programs of the computer can read and which Windows ends at 32,767 characters.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from manuscript_guard.contracts import Project

#: What `review` takes beside `--finished`: all else is in the file, or is another command.
_WITH_IT = {"finished", "dry_run"}
NOTHING = "nothing was filed: --dry-run says what would be"
#: What `args` holds that nobody gave as an option.
_NOT_OPTIONS = {"command", "path", "func"}


def add_option(review: argparse.ArgumentParser) -> None:
    review.add_argument(
        "--finished", type=Path, metavar="FILE",
        help="file a person's reading whole, and seal it: FILE holds, as JSON or YAML, who read, "
        "as which reviewer of which round, the digest of the text they were shown, their verdict "
        "and what they found; or a reading of a figure, with what they saw. A text or a picture "
        "that has changed since is refused. With --dry-run, say what would be found of each "
        "quote, and file nothing",
    )  # fmt: skip


def cmd_finished(args: argparse.Namespace) -> int:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.finished_figure import SCHEMA as FIGURE
    from manuscript_guard.finished_reading import SCHEMA, NotFiledError, finish
    from manuscript_guard.said import say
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
    reading = read_structured(args.finished)
    kind = reading.get("schema") if isinstance(reading, dict) else None
    if kind == f"manuscript-guard/{FIGURE}/1":
        return _figure(project, reading, args.dry_run)
    if kind != f"manuscript-guard/{SCHEMA}/1":
        raise NotFiledError(say(
            "this is not a finished reading: its `schema` is manuscript-guard/{schema}/1, or "
            "manuscript-guard/{figure}/1 for a figure's", schema=SCHEMA,
            figure=FIGURE))  # fmt: skip
    done = finish(project, reading, look=args.dry_run)
    where, count = done.path.relative_to(project.root).as_posix(), len(done.record["findings"])
    found = f"{count} finding{'' if count == 1 else 's'}"
    print(printable(f"filed and sealed {where}: {found}" if done.filed
                    else f"would be filed as {where}: {found}"))  # fmt: skip
    if done.said:
        print(printable(done.said))
    if not done.filed:
        print(NOTHING)
    return 0


def kept(was: dict[str, Any], file: str, filed: bool = True) -> str:
    """The line that says where the reading a figure had is kept."""
    return (f"the reading it had, by {was['reviewed_by']} on {was['reviewed_on']}, "
            f"{'is' if filed else 'would be'} kept as {file}")  # fmt: skip


def _figure(project: Project, reading: dict[str, Any], look: bool) -> int:
    from manuscript_guard.finished_figure import finish
    from manuscript_guard.text.shown import printable

    done = finish(project, reading, look=look)
    record = done.record
    does = "passes the figure" if record["verdict"] == "pass" else "has concerns about the figure"
    print(printable(f"{'filed' if done.filed else 'would be filed as'} {done.file}: "
                    f"{record['reviewed_by']} {does}"))  # fmt: skip
    if done.earlier:
        print(printable(kept(done.was, done.earlier, done.filed)))
    if not done.filed:
        print(NOTHING)
    return 0
