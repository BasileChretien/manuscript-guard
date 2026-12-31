"""`manuscript-guard confidential read`: one reading of somebody else's paper by a model that runs
on this computer, where the journal allows it (`confidential_model.py`)."""

from __future__ import annotations

import argparse
import math
import os
import sys
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.cli_confidential import OLLAMA_KEEPS, say_it, says_yes
from manuscript_guard.contracts import ContractError

if TYPE_CHECKING:
    from manuscript_guard.confidential_model import Paper, Reading
    from manuscript_guard.panel.here import Chosen, Models

READ = "manuscript-guard/confidential-read/1"
MINUTES = 60
#: Why a run whose reading is there ends as failed: its draft could not be written.
NO_DRAFT = "no-draft"
_QUESTION = ("Many journals forbid this, or want to be asked first, even for a model on your own "
             "computer. Has this journal allowed it? Type yes to go on, anything else to "
             "stop: ")  # fmt: skip


def cmd_read(args: argparse.Namespace) -> int:
    """Exit 0 where the paper was read, or what would be was shown; 1 where the person did not say
    yes, or the model gave nothing that can be used; 2 where nothing was begun."""
    from manuscript_guard.panel import here

    if args.dry_run and args.agreed is not None:
        raise ContractError("--dry-run reads nothing, and --agreed reads: give one of them")
    if args.report_draft is not None:
        _may_be_written(args)
        if args.model is None:
            return _from_what_is_kept(args)
    if args.model is None and not args.dry_run:
        raise ContractError("read takes the name of a model that runs on this computer, after "
                            "--model. `--dry-run` lists them")  # fmt: skip
    minutes = MINUTES if args.minutes is None else args.minutes
    if not math.isfinite(minutes) or minutes <= 0:
        raise ContractError("--minutes takes a number above 0")
    try:
        with here.nowhere_else():
            return _read(args, minutes)
    except here.Elsewhere as stopped:
        raise ContractError(str(stopped)) from None


def _read(args: argparse.Namespace, minutes: float) -> int:
    from manuscript_guard import confidential_model as reading

    paper, said, model = _what(args)
    if args.dry_run:
        say_it(args, _told(paper, said, model), [*_look(paper, said, model), "Nothing was read."])
        return 0
    if args.agreed is None:
        if args.json or sys.stdin is None or not sys.stdin.isatty():
            raise ContractError("read asks you, at a terminal, whether this journal allows it. "
                                "Without one, look at what `--dry-run --json` gives, and give its "
                                "fingerprint to --agreed. Nothing was read")  # fmt: skip
        say_it(args, {}, [*_look(paper, said, model),
                          f"It may take long, and is stopped after {minutes:g} minutes. Ctrl-C "
                          "stops it."])  # fmt: skip
        if not says_yes(_QUESTION):
            print("Nothing was read.")
            return 1
        shown = paper.fingerprint(model)
        paper, said, model = _what(args)
    else:
        shown = args.agreed
    try:
        done = reading.read(paper, model, shown, minutes, date.today())
    except KeyboardInterrupt:
        print("Stopped. Nothing was kept.", file=sys.stderr)
        return 1
    told, lines = _told(paper, said, model, done), _said(paper, done)
    if args.report_draft is not None and done.record is not None:
        why = _drafted(args, done.record, paper.newest)
        told["draft"] = None if why else str(args.report_draft)
        if why and not done.failed:
            told["failed"] = {"why": NO_DRAFT, "said": why}
        lines += _of_the_draft(args, paper.folder, why)
    say_it(args, told, lines)
    return 1 if told["failed"] else 0


def _may_be_written(args: argparse.Namespace) -> None:
    """An error where the draft cannot be: better before an hour of reading than after it."""
    from manuscript_guard.auditing.draft import refused

    if args.dry_run:
        raise ContractError("--dry-run writes nothing, and --report-draft writes: give one of them")
    if why := refused(args.report_draft, args.file or []):
        raise ContractError(f"{why}. Nothing was read, and nothing was written")
    beside = [name for name in ("file", "minutes", "agreed")
              if args.model is None and getattr(args, name) is not None]  # fmt: skip
    if beside:
        raise ContractError(f"--{beside[0]} goes with --model. Without it the draft is made from "
                            "the reading that is kept. Nothing was written")  # fmt: skip


def _from_what_is_kept(args: argparse.Namespace) -> int:
    """The draft from the newest reading in the folder. No model is asked."""
    from manuscript_guard.confidential_report import kept

    found = kept(args.folder)
    record = found.record
    why = _drafted(args, record, found.newest)
    told = {
        "schema": READ, "folder": str(found.folder), "version": record["version"],
        "newest": found.newest,
        "files": record["files"], "not_read": record["not_read"], "notes": record["notes"],
        "words": record["words"], "to_a_model": record["to_a_model"], "ollama": None,
        "silent": None, "models": [], "model": None, "fingerprint": None, "reading": record,
        "kept": found.name, "draft": None if why else str(args.report_draft),
        "failed": {"why": NO_DRAFT, "said": why} if why else None,
    }  # fmt: skip
    source = f"{found.name}, of {record['day']}"
    say_it(args, told, _of_the_draft(args, found.folder, why, source))
    return 1 if why else 0


def _drafted(args: argparse.Namespace, record: Mapping[str, Any], newest: int | None) -> str:
    """Write the draft, and why it could not be, or ""."""
    from manuscript_guard.auditing.draft import write
    from manuscript_guard.confidential_report import draft

    try:
        write(args.report_draft, draft(record, newest))
    except FileExistsError:
        return f"{args.report_draft} is there already, and was not written over"
    except OSError as error:
        what = error.strerror or type(error).__name__
        return f"{args.report_draft} could not be written ({what})"
    return ""


def _of_the_draft(args: argparse.Namespace, folder: Path, why: str, source: str = "") -> list[str]:
    from manuscript_guard.auditing.draft import MODEL_S

    if why:
        return [f"No draft was written: {why}."]
    at = Path(os.path.realpath(args.report_draft))
    inside = at.is_relative_to(os.path.realpath(folder))
    where = ("It is deleted with the folder." if inside else
             f"It is outside {folder}: it has words of the paper in it, no mark keeps it from a "
             "model, and it stays when the folder is deleted.")  # fmt: skip
    made = f"{args.report_draft}{f', from {source}' if source else ''}"
    return [f"The draft of a report is in {made}. {where}",
            f"Each paragraph that the model wrote begins with {MODEL_S}."]  # fmt: skip


def _what(args: argparse.Namespace) -> tuple[Paper, Models, Chosen | None]:
    """The paper as it is now, and the model as Ollama now has it."""
    from manuscript_guard import confidential_model as reading
    from manuscript_guard.panel import here

    paper = reading.gather(args.folder, args.file or [])
    said = here.models()
    return paper, said, None if args.model is None else reading.chosen(paper, args.model, said)


# ------------------------------------------------------------------------------- for a front end


def _told(paper: Paper, said: Models, model: Chosen | None,
          done: Reading | None = None) -> dict[str, Any]:  # fmt: skip
    return {
        "schema": READ,
        "folder": str(paper.folder),
        "version": paper.version,
        "newest": paper.newest,
        "files": [{"path": one.path, "sha256": one.sha256} for one in paper.files],
        "not_read": list(paper.not_read),
        "notes": list(paper.notes),
        "words": paper.words,
        "to_a_model": paper.to_a_model,
        "ollama": said.version,
        "silent": said.silent,
        "models": [{"name": one.name, "why": one.why, "said": one.said} for one in said.listed],
        "model": model and {"name": model.name, "digest": model.digest, "holds": model.holds},
        "fingerprint": model and paper.fingerprint(model),
        "reading": done and done.record,
        "kept": done and done.kept,
        "draft": None,
        "failed": {"why": done.failed[0], "said": done.failed[1]}
                  if done and done.failed else None,
    }  # fmt: skip


# ----------------------------------------------------------------------------------- in words


def _look(paper: Paper, said: Models, model: Chosen | None) -> list[str]:
    lines = [f"{paper.folder}: {_which(paper)}, {paper.words} words: "
             f"{', '.join(one.path for one in paper.files)}", *_not_read(paper)]  # fmt: skip
    if paper.to_a_model:
        lines.append(f"  Words that tell a model what to do stand in {_places(paper.to_a_model)}. "
                     "The model is told to follow none, and may all the same.")  # fmt: skip
    if model is not None:
        return [*lines, f"To be read by {model.name}, which Ollama says it runs on this computer. "
                f"{OLLAMA_KEEPS}"]  # fmt: skip
    if said.silent:
        return [*lines, f"No model of this computer can read it: {said.silent}."]
    if not said.listed:
        return [*lines, "Ollama has no model on this computer."]
    return [*lines, "The models of this computer's Ollama, one of which is named with --model:",
            *(f"  {one.name}{f': not used, {one.said}' if one.why else ''}"
              for one in said.listed)]  # fmt: skip


def _which(paper: Paper) -> str:
    if paper.version is None:
        return "files of no one version"
    older = paper.newest is not None and paper.version < paper.newest
    return f"version {paper.version}{f', and the newest is {paper.newest}' if older else ''}"


def _places(count: int) -> str:
    return "one place" if count == 1 else f"{count} places"


def _not_read(paper: Paper) -> list[str]:
    left = [f"  not read: {', '.join(paper.not_read)}"] if paper.not_read else []
    return [*left, *(f"  {one[0].upper()}{one[1:]}" for one in paper.notes)]


_WHY = {"not-in-paper": "the words it quotes are not in the paper",
        "too-short": "the words it quotes are too few to be looked for",
        "verdict": "it says what should become of the paper"}  # fmt: skip


def _said(paper: Paper, done: Reading) -> list[str]:
    failed = done.failed[1] if done.failed else ""
    if done.record is None:
        return [f"There is no reading: {failed}."]
    record = done.record
    lines = [f"{record['model']['name']} read {_which(paper)}, on this computer. A model is often "
             "wrong. Each point quotes words that are in the paper, and what it says of them is "
             "the model's: look at each in the paper.", *_not_read(paper)]  # fmt: skip
    if record["to_a_model"]:
        lines.append(f"  Words that tell a model what to do stand in {_places(paper.to_a_model)} "
                     "of the paper: doubt all it says.")  # fmt: skip
    lines += ["", "What the paper claims, as the model says it:",
              "  Set apart: it says what should become of the paper." if record["summary_apart"]
              else f"  {' '.join(record['summary'].split())}"]  # fmt: skip
    place: tuple[str, str | None] | None = None
    for one in record["points"]:
        if (one["file"], one["section"]) != place:
            place = one["file"], one["section"]
            of = f" ({one['file']})" if len(record["files"]) > 1 else ""
            lines += ["", f"{one['section'] or 'In no section'}{of}"]
        lines += _point(one)
    if not record["points"]:
        lines += ["", "No point of the model's can be used."]
    if record["apart"]:
        lines += ["", "Set apart, and not for use:"]
        for one in record["apart"]:
            lines += _point(one, f" ({_WHY[one['why']]})")
    return [*lines, "", f"Not kept: {failed}." if failed else
            f"Kept in {done.kept}, and deleted with the folder."]  # fmt: skip


def _point(one: dict[str, Any], why: str = "") -> list[str]:
    return [f"  {one['severity']}: {' '.join(one['point'].split())}{why}",
            f'    "{" ".join(one["quote"].split())}"']  # fmt: skip
