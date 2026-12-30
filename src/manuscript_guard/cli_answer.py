"""`review --answer`: one finding of a reading, or one comment of a co-author, answered in its
record."""

from __future__ import annotations

import argparse
from collections.abc import Iterable

from manuscript_guard.contracts import load_project
from manuscript_guard.text.shown import one_line, printable

#: What goes with `--answer` alone, by the name `args` has it under, and what it is typed as.
_OPTIONS = {"in_": "--in", "done": "--done", "leave": "--leave", "as_": "--as",
            "take_back": "--take-back", "place": "--place",
            "record_digest": "--record-digest"}  # fmt: skip
#: The answers there are, of which one is given.
_ANSWERS = ("done", "leave", "take_back")


def misused(args: argparse.Namespace, others: Iterable[str]) -> str | None:
    """Why the options given do not go together, or None. `others` are the rest of `review`'s,
    none of which goes with these."""
    given = [name for name in _OPTIONS if _given(args, name)]
    if args.answer is None:
        return (f"{_OPTIONS[given[0]]} goes with --answer, which names the finding"
                if given else None)  # fmt: skip
    other = next((name for name in others if _given(args, name)), None)
    if other is not None:
        return f"--answer answers one finding, on its own, and not with --{other.replace('_', '-')}"
    if args.in_ is None:
        return ("--in names the record that holds the finding, such as "
                "review/round-1/biostatistician.yaml")  # fmt: skip
    if sum(name in given for name in _ANSWERS) != 1:
        return ("--answer takes one of these: --done and what was done, --leave and why it is left "
                "as it is, or --take-back")  # fmt: skip
    if args.leave is not None and args.as_ is None:
        return "--leave says why a finding is left as it is, and --as which author decides it"
    if args.leave is None and args.as_ is not None:
        return "--as names the author who decides to leave a finding, and goes with --leave"
    return None


def _given(args: argparse.Namespace, name: str) -> bool:
    return getattr(args, name, None) not in (None, False)


def cmd_answer(args: argparse.Namespace) -> int:
    """Write the answer, and say what was written and what it took the place of; with `--json`,
    as data."""
    from manuscript_guard.answering.finding import Answer, answer

    project, _ = load_project(args.path)
    given = Answer(args.answer, done=args.done, left=args.leave, by=args.as_, place=args.place)
    done = answer(project, args.in_, given, digest=args.record_digest)
    if args.json:
        print(done.as_json(project, args.answer))
        return 0
    where = done.path.relative_to(project.root).as_posix()
    finding = printable(args.answer)
    if not done.changed:
        print(f"{where} has this answer to {finding} already")
        return 0
    before = f': "{one_line(done.instead, 120)}"' if done.instead else ""
    if args.take_back:
        print(f"took the answer to {finding} out of {where}{before}")
    else:
        print(f"wrote the answer to {finding} in {where}"
              + (f", in place of{before}" if before else ""))  # fmt: skip
    return 0


def add_options(review: argparse.ArgumentParser) -> None:
    """Those of `review --answer`, which none of the others goes with but --json."""
    from manuscript_guard import cli

    one = review.add_argument_group("one finding, or one comment of a co-author, answered")
    one.add_argument(
        "--answer", metavar="FINDING",
        help="answer this finding, such as R1-03, in the record that --in names, and leave the "
        "rest of the file as it is",
    )  # fmt: skip
    one.add_argument(
        "--in", dest="in_", metavar="FILE",
        help="the record that holds the finding, from the project's root: one of "
        "review/round-N/, review/design/round-N/ or review/comments/",
    )  # fmt: skip
    one.add_argument("--done", metavar="TEXT", help="what was done, in a sentence")
    one.add_argument(
        "--leave", metavar="TEXT",
        help="why it is left as it is, with --as: a reason on record is an answer too",
    )  # fmt: skip
    one.add_argument(
        "--as", dest="as_", metavar="AUTHOR",
        help="with --leave: the author who decides it, by ORCID iD, e-mail address, full name or "
        "family name",
    )  # fmt: skip
    one.add_argument(
        "--take-back", action="store_true", help="take the answer out: the finding is open again"
    )
    one.add_argument(
        "--place", type=cli.Whole(1), metavar="N",
        help="which finding of the record it is, counted from 1, where two have one id",
    )  # fmt: skip
    one.add_argument(
        "--record-digest", metavar="SHA256",
        help="write nothing unless the record is still the file of this digest, as `review --json` "
        "gave it",
    )  # fmt: skip


__all__ = ["add_options", "cmd_answer", "misused"]
