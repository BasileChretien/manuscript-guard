"""`manuscript-guard checklist`: the paper's answers to a reporting guideline, one to an item.

Alone it writes the file they are kept in, one row to an item. With `--json` it says as data what
the guideline asks and what the paper answers, and writes nothing. With `--item` it writes the
answer to one item, and leaves the rest of the file as it is.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manuscript_guard.text.shown import one_line, printable

#: The answers there are to an item, of which one is given.
_ANSWERS = {"quote": "--quote", "not_applicable": "--not-applicable", "take_back": "--take-back"}
#: What a checklist is whose items cannot be given, which the document says.
_NOT_READ = ("not-retrieved", "unreadable")
#: What goes with one of them alone.
_WITH_AN_ANSWER = {"where": "--where", "agreed": "--agreed"}


def _refused(why: str, status: int = 2) -> int:
    print(f"manuscript-guard: {printable(why)}", file=sys.stderr)
    return status


def _given(args: argparse.Namespace, names: dict[str, str]) -> list[str]:
    return [option for name, option in names.items() if getattr(args, name) not in (None, False)]


def _misused(args: argparse.Namespace) -> str | None:
    """Why the options given do not go together, or None."""
    answers, rest = _given(args, _ANSWERS), _given(args, _WITH_AN_ANSWER)
    if args.item is None:
        named = [*answers, *rest]
        return f"{named[0]} goes with --item, which names the item" if named else None
    if len(answers) > 1:
        return f"an item has one answer: {answers[0]} or {answers[1]}"
    if answers:
        return ("--where says where the words of --quote stand, and goes with it"
                if args.where is not None and args.quote is None else None)  # fmt: skip
    if rest or not args.json:
        return ("--item takes one of these: --quote and the words of the paper that address it, "
                "--not-applicable and why, or --take-back; or --json, to see it")  # fmt: skip
    return None


def cmd_checklist(args: argparse.Namespace) -> int:
    """Write or extend the completion file for a reporting guideline, say it as data, or write
    the answer to one of its items."""
    from manuscript_guard.contracts import load_project

    misused = _misused(args)
    if misused is not None:
        return _refused(misused)
    project, _ = load_project(args.path)
    named = [str(one) for one in project.reporting_guidelines]
    if _given(args, _ANSWERS):
        if args.guideline is None and len(named) != 1:
            return _refused(
                f"say which guideline the item is of: {', '.join(named)}" if named
                else "no reporting guideline set in paper.yaml, and none named")  # fmt: skip
        return _answered(args, project, args.guideline or named[0])
    if args.json:
        return _told(args, project)
    names = [args.guideline] if args.guideline else named
    if not names:
        print("no reporting guideline set in paper.yaml, and none named", file=sys.stderr)
        return 2
    return _scaffolded(project, names)


def _scaffolded(project, names: list[str]) -> int:
    from manuscript_guard.gates.reporting import scaffold_completion

    for name in names:
        try:
            path, total, added = scaffold_completion(project, name)
        except FileNotFoundError as exc:
            return _refused(str(exc))
        if added:
            print(f"{path}: {total} items, {added} new to answer")
        else:
            print(f"{path}: {total} items, all already present")
    return 0


def _told(args: argparse.Namespace, project, name: str | None = None, written=None) -> int:
    from manuscript_guard import checklist_told
    from manuscript_guard.contracts import load_namespace

    namespace, results, _literature, _loaded = load_namespace(project)
    said = checklist_told.told(project, namespace, results, name=name or args.guideline,
                               item=args.item, written=written)  # fmt: skip
    if args.item is not None:
        lists = [one for one in said["checklists"] if one["state"] not in _NOT_READ]
        if lists and not any(one["items"] for one in lists):
            return _refused(f"no item {args.item} in {', '.join(one['name'] for one in lists)}")
    print(checklist_told.as_json(said))
    return 0


def _answered(args: argparse.Namespace, project, name: str) -> int:
    """The answer written, and said: what it is, and what it took the place of."""
    from manuscript_guard.checklist_answer import Answer, answer
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.reporting import Reading

    namespace, results, _literature, _loaded = load_namespace(project)
    given = Answer(args.item, args.quote, args.where, args.not_applicable)
    done = answer(project, name, given, Reading(project, namespace, results), agreed=args.agreed)
    if args.json:
        return _told(args, project, name, done)
    file, held = done.path.relative_to(project.root).as_posix(), done.item.answer or {}
    item = printable(f"{name} {args.item}")
    if not done.changed:
        print(f"{file} has this answer to {item} already")
        return 0
    if args.take_back:
        said = f"took the answer to {item} out of {file}"
    else:
        where = str(held.get("where") or "").strip()
        said = f"wrote the answer to {item} in {file}" + (
            f", under {printable(where)}" if where else "")  # fmt: skip
    if done.instead:
        words = done.instead.get("quote") or done.instead.get("not_applicable") or (
            done.instead["where"])  # fmt: skip
        said += (': "' if args.take_back else ', in place of: "') + one_line(words, 120) + '"'
    print(said)
    return 0


def add_checklist(sub: argparse._SubParsersAction) -> None:
    """Add `checklist`."""
    checklist = sub.add_parser(
        "checklist",
        help="write the completion file for a checklist, or the answer to one of its items",
    )
    checklist.add_argument("guideline", nargs="?", help="e.g. STROBE; defaults to paper.yaml")
    checklist.add_argument("--path", type=Path, default=Path.cwd())
    checklist.add_argument(
        "--json", action="store_true",
        help="print the items of each guideline in its own words, what the paper answers to each "
        "and what is said of the answer, as data; writes nothing, unless it is given with an "
        "answer",
    )  # fmt: skip
    one = checklist.add_argument_group("the answer to one item")
    one.add_argument(
        "--item", metavar="ID",
        help="the item to answer, by the guideline's own number, such as 6a; the rest of the file "
        "is left as it is",
    )  # fmt: skip
    one.add_argument(
        "--quote", metavar="WORDS",
        help="the sentence of the paper that addresses it, or four words of it or more; nothing is "
        "written where the paper does not have them",
    )  # fmt: skip
    one.add_argument(
        "--where", metavar="PLACE",
        help="with --quote: the heading, table or figure the words stand under, or Title; found "
        "from the words where it is not given",
    )  # fmt: skip
    one.add_argument(
        "--not-applicable", metavar="WHY",
        help="why the item does not apply to this study, in words a reviewer can read",
    )
    one.add_argument(
        "--take-back", action="store_true", help="take the answer out: the item is open again"
    )
    one.add_argument(
        "--agreed", metavar="FINGERPRINT",
        help="write nothing unless the item and its answer are still those `checklist --json` gave "
        "this fingerprint of, for a program that shows them to the person itself",
    )  # fmt: skip
    checklist.set_defaults(func=cmd_checklist)


__all__ = ["add_checklist", "cmd_checklist"]
