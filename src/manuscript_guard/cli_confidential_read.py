"""`manuscript-guard confidential read`: one reading of somebody else's paper by a model that runs
on this computer, where the journal allows it (`confidential_model.py`)."""

from __future__ import annotations

import argparse
import math
import sys
from datetime import date
from typing import TYPE_CHECKING, Any

from manuscript_guard.cli_confidential import OLLAMA_KEEPS, say_it, says_yes
from manuscript_guard.contracts import ContractError

if TYPE_CHECKING:
    from manuscript_guard.confidential_model import Paper, Reading
    from manuscript_guard.panel.here import Chosen, Models

READ = "manuscript-guard/confidential-read/1"
MINUTES = 60
_QUESTION = ("Many journals forbid this, or want to be asked first, even for a model on your own "
             "computer. Has this journal allowed it? Type yes to go on, anything else to "
             "stop: ")  # fmt: skip


def cmd_read(args: argparse.Namespace) -> int:
    """Exit 0 where the paper was read, or what would be was shown; 1 where the person did not say
    yes, or the model gave nothing that can be used; 2 where nothing was begun."""
    from manuscript_guard.panel import here

    if args.dry_run and args.agreed is not None:
        raise ContractError("--dry-run reads nothing, and --agreed reads: give one of them")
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
    say_it(args, _told(paper, said, model, done), _said(paper, done))
    return 1 if done.failed else 0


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
