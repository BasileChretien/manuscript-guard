"""`manuscript-guard confidential`: the folder of a paper somebody else wrote and a journal sent
(`confidential_folder.py`; the mark and what stops at it are `confidential.py`)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from manuscript_guard.confidential_folder import Kept, Started

TOLD = "manuscript-guard/confidential-told/1"


def cmd_confidential(args: argparse.Namespace) -> int:
    """Make the folder of somebody else's paper, or show what one holds."""
    from datetime import date

    from manuscript_guard import confidential_folder as folder
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.text.shown import printable

    if args.verb == "start":
        started = folder.start(args.folder, args.paper, date.today())
        told, lines = _started_json(started), _started(started)
    else:
        if args.paper:
            raise ContractError("show takes the folder alone")
        kept = folder.show(args.folder)
        told, lines = _kept_json(kept), _kept(kept)
    if args.json:
        print(json.dumps(told, indent=2, ensure_ascii=False))
    else:
        for line in lines:
            print(printable(line))
    return 0


# ------------------------------------------------------------------------------- for a front end


def _kept_json(kept: Kept) -> dict[str, Any]:
    return {"schema": TOLD, "folder": str(kept.folder), "since": kept.since,
            "versions": kept.versions, "unread": kept.why, "gone": kept.gone,
            "other": kept.other}  # fmt: skip


def _started_json(started: Started) -> dict[str, Any]:
    from manuscript_guard.confidential_folder import rules_elsewhere

    repository = started.repository
    return {**_kept_json(started.kept), "started": {
        "copied_from": [str(path) for path in started.copied_from],
        "repository": str(repository) if repository else None,
        "claude_code_rules": rules_elsewhere(started.kept.folder)}}  # fmt: skip


# ----------------------------------------------------------------------------------- in words

_NAME = ("The folder's own name is not protected: it stands in every path to the paper. Give it "
         "one that says nothing of the paper.")  # fmt: skip


def _kept(kept: Kept) -> list[str]:
    since = f", kept since {kept.since}" if kept.since else ""
    lines = [f"{kept.folder}: somebody else's paper{since}. Nothing in it is given to a model."]
    if kept.versions is None:
        lines.append(f"  The folder is marked, but {kept.why}: name the paper's files yourself.")
    for number, version in enumerate(kept.versions or (), start=1):
        lines.append(f"  version {number}: {', '.join(version['files'])}")
        lines += [f"    {said}: {version[one]}" for one, said in _WITH_IT if one in version]
    lines += [f"  gone: {one}" for one in kept.gone]
    if kept.other:
        lines.append(f"  also there: {', '.join(kept.other)}")
    return [*lines, _NAME]


_WITH_IT = (("letter", "the authors' letter"), ("comments", "comments on it"))


def _started(started: Started) -> list[str]:
    from manuscript_guard.confidential_folder import SETTINGS, rules_elsewhere

    copied = ", ".join(str(path) for path in started.copied_from)
    lines = [*_kept(started.kept),
             f"Copied, and still where it was: {copied}. That copy has no mark: delete it "
             "yourself, or keep it from every agent."]  # fmt: skip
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


def add_confidential(sub: argparse._SubParsersAction) -> None:
    """Add `confidential`."""
    parser = sub.add_parser(
        "confidential",
        help="keep a paper a journal sent you to review in a folder of its own, marked so that "
        "it is kept from models",
        description="`start` makes the folder, marks it and copies the paper in; `show` says what "
        "one holds. While the mark, confidential-paper.yaml, is in the folder, no review panel, no "
        "assistant of the app and no agent that is recognised (Claude Code, and Codex where its "
        "sandbox has no network) is given anything of it, whatever a setting says. `audit`, "
        "`compare` and `screen` read it for you on this computer; another agent that runs one "
        "of them is taken for you.",
    )
    parser.add_argument("verb", choices=["start", "show"], help="what to do")
    parser.add_argument(
        "folder", type=Path, metavar="FOLDER",
        help="start: a new folder, outside any project; show: a marked one",
    )  # fmt: skip
    parser.add_argument("paper", nargs="*", type=Path, metavar="PAPER",
                        help="start: the paper's file, and those that came with it")  # fmt: skip
    parser.add_argument("--json", action="store_true", help="print what was made or found as JSON")
    parser.set_defaults(func=cmd_confidential)
