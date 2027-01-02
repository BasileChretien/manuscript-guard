"""`manuscript-guard confidential`: the folder of a paper somebody else wrote and a journal sent
(`confidential_folder.py`; the mark and what stops at it are `confidential.py`)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from manuscript_guard.confidential_delete import Left, Look
    from manuscript_guard.confidential_folder import Added, Kept, Started

TOLD = "manuscript-guard/confidential-told/1"
DELETION = "manuscript-guard/confidential-deletion/1"


def cmd_confidential(args: argparse.Namespace) -> int:
    """Make the folder of somebody else's paper, add to one, show what one holds, or delete it."""
    from datetime import date

    from manuscript_guard import confidential_folder as folder
    from manuscript_guard.contracts import ContractError

    for name, verbs in _TAKEN_BY.items():
        if getattr(args, name) not in (None, False) and args.verb not in verbs:
            raise ContractError(f"--{name.replace('_', '-')} goes with {' and '.join(verbs)}")
    if args.paper and args.verb != "start":
        raise ContractError("add takes the next version's files after --version"
                            if args.verb == "add" else
                            f"{args.verb} takes the folder alone")  # fmt: skip
    if args.verb == "delete":
        return _delete(args)
    if args.verb == "read":
        from manuscript_guard.cli_confidential_read import cmd_read

        return cmd_read(args)
    if args.verb == "start":
        started = folder.start(args.folder, args.paper, date.today())
        told, lines = _started_json(started), _started(started)
    elif args.verb == "add":
        added = folder.add(args.folder, args.version or [], args.letter, args.comments)
        told, lines = _added_json(added), _added(added)
    else:
        kept = folder.show(args.folder)
        told, lines = _kept_json(kept), _kept(kept)
    say_it(args, told, lines)
    return 0


#: The verbs that take each option.
_TAKEN_BY = {"version": ("add",), "letter": ("add",), "comments": ("add",),
             "model": ("read",), "file": ("read",), "minutes": ("read",),
             "report_draft": ("read",),
             "dry_run": ("delete", "read"), "agreed": ("delete", "read")}  # fmt: skip


def say_it(args: argparse.Namespace, told: dict[str, Any], lines: list[str]) -> None:
    from manuscript_guard.text.shown import printable

    if args.json:
        print(json.dumps(told, indent=2, ensure_ascii=True))
        return
    for line in lines:  # on Linux a file's name may be no text, which no terminal takes
        print(printable(line.encode("utf-8", "replace").decode()))


def _delete(args: argparse.Namespace) -> int:
    """Exit 0 where the folder is gone, or was shown; 1 where the person did not say yes or
    something is left of it; 2 where nothing was asked, or it is not what was shown."""
    from manuscript_guard import confidential_delete as deleting
    from manuscript_guard.contracts import ContractError

    if args.dry_run and args.agreed is not None:
        raise ContractError("--dry-run deletes nothing, and --agreed deletes: give one of them")
    if args.agreed is not None:
        seen, left = deleting.delete(args.folder, args.agreed)
    else:
        seen = deleting.look(args.folder)
        if args.dry_run:
            say_it(args, _look_json(seen), [*_look(seen), "Nothing was deleted."])
            return 0
        if args.json or sys.stdin is None or not sys.stdin.isatty():
            raise ContractError("delete asks you to type yes, at a terminal. Without one, look at "
                                "what `--dry-run --json` gives, and give its fingerprint to "
                                "--agreed. Nothing was deleted")  # fmt: skip
        say_it(args, {}, _look(seen))
        if not says_yes(f"Type yes to delete all of it for good ({_many(seen)}), anything else "
                        "to stop: "):  # fmt: skip
            print("Nothing was deleted.")
            return 1
        seen, left = deleting.delete(args.folder, seen.fingerprint)
    say_it(args, _look_json(seen, deleted=not left, left=left), _gone(seen, left))
    return 1 if left else 0


def says_yes(question: str) -> bool:
    try:
        answer = input(question)
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer.strip().lower() == "yes"


# ------------------------------------------------------------------------------- for a front end


def _kept_json(kept: Kept) -> dict[str, Any]:
    return {"schema": TOLD, "folder": str(kept.folder), "since": kept.since,
            "versions": kept.versions, "unread": kept.why, "gone": kept.gone,
            "other": kept.other, "readings": kept.readings}  # fmt: skip


def _started_json(started: Started) -> dict[str, Any]:
    from manuscript_guard.confidential_folder import rules_elsewhere

    repository = started.repository
    return {**_kept_json(started.kept), "started": {
        "copied_from": [str(path) for path in started.copied_from],
        "repository": str(repository) if repository else None,
        "claude_code_rules": rules_elsewhere(started.kept.folder)}}  # fmt: skip


def _added_json(added: Added) -> dict[str, Any]:
    return {**_kept_json(added.kept), "added": {
        "version": added.version,
        "copied_from": [str(path) for path in added.copied_from]}}  # fmt: skip


def _look_json(seen: Look, *, deleted: bool = False, left: list[Left] | None = None) -> dict:
    from manuscript_guard.confidential_delete import FOLDER, LINK

    return {"schema": DELETION, "folder": str(seen.folder),
            "files": [{"path": one.path, "size": one.size, "link": one.kind == LINK}
                      for one in seen.files],
            "folders": sorted(one.path for one in seen.entries if one.kind == FOLDER),
            "bytes": sum(one.size for one in seen.files),
            "repository": str(seen.repository) if seen.repository else None,
            "readings": _readings(seen), "fingerprint": seen.fingerprint, "deleted": deleted,
            "left": [{"path": one.path, "why": one.why} for one in left or ()]}  # fmt: skip


# ----------------------------------------------------------------------------------- in words

_NAME = ("The folder's own name is not protected: it stands in every path to the paper. Give it "
         "one that says nothing of the paper.")  # fmt: skip


def _kept(kept: Kept) -> list[str]:
    since = f", kept since {kept.since}" if kept.since else ""
    but = ", but to one on this computer where you had it read" if kept.readings else ""
    lines = [f"{kept.folder}: somebody else's paper{since}. Nothing in it is given to a "
             f"model{but}."]  # fmt: skip
    if kept.versions is None:
        lines.append(f"  The folder is marked, but {kept.why}: name the paper's files yourself.")
    for number, version in enumerate(kept.versions or (), start=1):
        lines.append(f"  version {number}: {', '.join(version['files'])}")
        lines += [f"    {said}: {version[one]}" for one, said in _WITH_IT if one in version]
    lines += [f"  gone: {one}" for one in kept.gone]
    if kept.readings:
        lines.append(f"  read by a model on this computer: {', '.join(kept.readings)}")
    if kept.other:
        lines.append(f"  also there: {', '.join(kept.other)}")
    return [*lines, _NAME]


_WITH_IT = (("letter", "the authors' letter"), ("comments", "comments on it"))


def _started(started: Started) -> list[str]:
    from manuscript_guard.confidential_folder import SETTINGS, rules_elsewhere

    lines = [*_kept(started.kept), *_copied(started.copied_from)]
    if started.repository:
        lines.append(f"The folder is in the git repository {started.repository}: a commit there "
                     "would carry the paper, and deleting the folder would not take it out "
                     "again.")  # fmt: skip
    lines.append(f"Claude Code's own file tools are kept out by {SETTINGS} in the folder, for a "
                 "session that starts there.")  # fmt: skip
    rules = rules_elsewhere(started.kept.folder)
    if rules:
        written = json.dumps(rules, ensure_ascii=False)
        lines.append("For one that starts elsewhere, add these to `permissions.deny` in your own "
                     f"settings of Claude Code: {written}")  # fmt: skip
    return lines


def _copied(files: list[Path]) -> list[str]:
    if not files:
        return []
    return [f"Copied, and still where it was: {', '.join(map(str, files))}. That copy has no mark: "
            "delete it yourself, or keep it from every agent."]  # fmt: skip


def _added(added: Added) -> list[str]:
    return [*_kept(added.kept), *_copied(added.copied_from)]


def _look(seen: Look) -> list[str]:
    from manuscript_guard.confidential_delete import LINK

    return [f"{seen.folder}: {_many(seen)}, with everything else it holds:",
            *(f"  {one.path} ({'a link' if one.kind == LINK else _size(one.size)})"
              for one in seen.files),
            _BEYOND, *_beyond(seen)]  # fmt: skip


_BEYOND = ("It is deleted for good, and not to the bin. What that does not reach: the file you "
           "copied in, a copy made elsewhere, the history of a cloud drive, a backup.")  # fmt: skip


_FOR_A_DAY = ("on some Macs, on the disk for a day after its last use (its MLX engine, unless "
              "OLLAMA_KV_CACHE_DISK_SIZE is 0).")  # fmt: skip

#: What Ollama may do with a text it was given, which no request can keep it from.
OLLAMA_KEEPS = f"Ollama can keep what a model read: {_FOR_A_DAY}"

#: The same at a deletion, said of every folder: a reading that was stopped or failed leaves none.
_KEPT_BY_OLLAMA = ("If a model on this computer was given the paper, Ollama can keep what it read: "
                   f"{_FOR_A_DAY} Deleting the folder does not reach that.")  # fmt: skip


def _readings(seen: Look) -> list[str]:
    from manuscript_guard.confidential_folder import readings_in

    return readings_in(one.path for one in seen.files)


def _beyond(seen: Look) -> list[str]:
    """What else the deletion does not reach, for this folder."""
    held = [f"Nor does it reach the git repository {seen.repository}, where a commit may hold it."]
    return [*(held if seen.repository else ()), _KEPT_BY_OLLAMA]


def _many(seen: Look) -> str:
    files = "1 file" if len(seen.files) == 1 else f"{len(seen.files)} files"
    return f"{files}, {_size(sum(one.size for one in seen.files))}"


def _size(size: int) -> str:
    for unit in ("bytes", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def _gone(seen: Look, left: list[Left]) -> list[str]:
    from manuscript_guard.confidential import MARK

    if [one.path for one in left] == ["."]:
        return [f"{_many(seen)} deleted for good. The folder {seen.folder} is empty, and stays: "
                f"{left[0].why}", _BEYOND, *_beyond(seen)]  # fmt: skip
    if left:
        what = ("still marked. Close what has it open, and delete it again"
                if os.path.lexists(seen.folder / MARK) else "no longer marked. Delete it by hand")
        return [f"{seen.folder} is not all deleted, and what is left is {what}:",
                *(f"  {one.path}: {one.why}" for one in left)]  # fmt: skip
    return [f"{seen.folder} is deleted, {_many(seen)}.", _BEYOND, *_beyond(seen)]


def add_confidential(sub: argparse._SubParsersAction) -> None:
    """Add `confidential`."""
    parser = sub.add_parser(
        "confidential",
        help="keep a paper a journal sent you to review in a folder of its own, marked so that "
        "it is kept from models",
        description="`start` makes the folder, marks it and copies the paper in; `add` adds the "
        "next version, the authors' letter or your comments; `show` says what one holds; `read` "
        "has a model that Ollama runs on this computer read the paper once, where you say that the "
        "journal allows it; `delete` lists all that is in it and, once you have typed yes, deletes "
        "it for good. While the "
        "mark, confidential-paper.yaml, is in the folder, no review panel, no assistant of the app "
        "and no agent that is recognised (Claude Code, and Codex where its sandbox has no network) "
        "is given anything of it, whatever a setting says. `audit`, `compare` and `screen` read it "
        "for you on this computer: given the folder, `audit` its newest version and `compare` the "
        "last two. Another agent that runs one of them is taken for you.",
    )
    parser.add_argument("verb", choices=["start", "add", "show", "read", "delete"],
                        help="what to do")  # fmt: skip
    parser.add_argument(
        "folder", type=Path, metavar="FOLDER",
        help="start: a new folder, outside any project; the others: a marked one",
    )  # fmt: skip
    parser.add_argument("paper", nargs="*", type=Path, metavar="PAPER",
                        help="start: the paper's file, and those that came with it")  # fmt: skip
    parser.add_argument(
        "--version", nargs="+", type=Path, metavar="FILE",
        help="add: the next version's file, and those that came with it",
    )  # fmt: skip
    parser.add_argument(
        "--letter", type=Path, metavar="FILE",
        help="add: the authors' letter that came with the newest version",
    )  # fmt: skip
    parser.add_argument(
        "--comments", type=Path, metavar="FILE",
        help="add: your own comments on the newest version, or, with --version, on the one before "
        "it",
    )  # fmt: skip
    parser.add_argument(
        "--model", metavar="NAME",
        help="read: the model, by its name in Ollama on this computer; one that Ollama passes on "
        "to other servers is refused",
    )  # fmt: skip
    parser.add_argument(
        "--file", nargs="+", type=Path, metavar="FILE",
        help="read: these files of the folder, in place of the newest version with what came with "
        "it",
    )  # fmt: skip
    parser.add_argument(
        "--minutes", type=float, metavar="N",
        help="read: how long the model may take (60 where you do not say)",
    )  # fmt: skip
    parser.add_argument(
        "--report-draft", type=Path, metavar="FILE",
        help="read: write the beginning of your report from the reading, in Markdown (.md) or as a "
        "Word file (.docx), each paragraph of the model's marked; without --model, from the "
        "reading that is kept",
    )  # fmt: skip
    parser.add_argument("--dry-run", action="store_true",
                        help="delete: list what would go, and delete nothing; read: say what would "
                        "be read and by which model, and read nothing")  # fmt: skip
    parser.add_argument(
        "--agreed", metavar="FINGERPRINT",
        help="delete and read: the fingerprint that --dry-run --json gave of what the person said "
        "yes to, in place of the question; where what is there is no longer that, nothing is done",
    )  # fmt: skip
    parser.add_argument("--json", action="store_true",
                        help="print what was made, found, read or deleted as JSON")  # fmt: skip
    parser.set_defaults(func=cmd_confidential)
