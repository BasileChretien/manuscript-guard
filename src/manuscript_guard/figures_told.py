"""`review --figures`: each figure G10 asks a reading of, and where that reading stands.

It says what `check` says of them, from the same place (`gates.figure_review.read_figure`), at the
stage the paper is at, with what somebody who looks at a figure needs beside it: its files, its
legend and its alternative text as they print, and the seven questions a reading answers, each
with what was seen. It writes nothing. Its schema is `contracts/schemas/figures.schema.json`.

`content_sha256` stands for the picture as it is now: a reading is of a picture, and one drawn
again is another.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.approvals_told import as_json, given_as_findings
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.earlier_readings import earlier, record_at
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.figure_alt import Shown, alt_in, figures_placed, fold
from manuscript_guard.gates.figure_files import _files_of
from manuscript_guard.gates.figure_legends import Legend, legends, named
from manuscript_guard.gates.figure_review import (
    CONCERNS,
    GATE,
    INCOMPLETE,
    PASSED,
    REQUIRED_CHECKS,
    REVIEWABLE,
    STALE,
    UNREAD,
    UNREADABLE,
    Built,
    FigureRead,
    _answers,
    _said,
    read_figure,
    reply_path,
    review_path,
    reviewable,
)
from manuscript_guard.gates.figures import content_digest
from manuscript_guard.gates.placed_figures import _from_root, _named
from manuscript_guard.policy import apply_stage, resolve_stage
from manuscript_guard.said import say
from manuscript_guard.text.placeholders import substitute

SCHEMA = "manuscript-guard/figures/1"
#: How the manuscript places a figure: by its binding, so that the build writes its alternative
#: text into its picture; as a file typed there; or not at all.
BOUND, TYPED, NOT_PLACED = "bound", "typed", "not-placed"
#: Where a figure stands, as a line of the terminal says it, with who read it and when.
_STANDS = {
    UNREAD: "nobody has read it",
    UNREADABLE: "its record, {file}, cannot be read",
    STALE: "changed since {by} read it on {on}",
    INCOMPLETE: "read by {by} on {on}, with a question of the seven left out",
    CONCERNS: "read by {by} on {on}, who has concerns",
    PASSED: "read by {by} on {on}, who passes it",
}


#: What an earlier reading said, as a line of the terminal gives it.
_SAID = {"pass": "passed it", "concerns": "had concerns"}


def told(project: Project) -> dict[str, Any]:
    """The document."""
    stage = resolve_stage(project, None, False)
    built = Built(project)
    read = [_read(figure, name, built) for figure, name in reviewable(project)]
    # A sidecar's name is the figure's whole, `fig1.2`, whose stem would be another figure's.
    placed = {(one.sidecar.parent.resolve(), one.sidecar.name.removesuffix(".guard.yaml")): one
              for one in figures_placed(project)}  # fmt: skip
    under, shown = legends(project), _displays(project)
    findings = given_as_findings([_at(stage, one.report) for one in read])
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "project": str(project.root),
        "stage": stage,
        "questions": [{"id": check, "asks": asks} for check, asks in REQUIRED_CHECKS.items()],
        "figures": [
            {**_figure(project, one, placed.get(named(one.figure)), under.get(named(one.figure)),
                       shown), "findings": said}
            for one, said in zip(read, findings, strict=True)
        ],
    }  # fmt: skip


def lines(said: dict[str, Any]) -> list[str]:
    """The same as sentences: a figure to a line."""
    if not said["figures"]:
        return ["the paper has no figure to read"]
    out = []
    for one in said["figures"]:
        reading = one["reading"] or {"by": "", "on": ""}
        stands = _STANDS[one["state"]].format(
            by=reading["by"], on=reading["on"], file=one["review_file"])  # fmt: skip
        if one["earlier"]:
            stands += "; before that, " + ", ".join(map(_before, one["earlier"]))
        out.append(f"{one['name']}: {stands}")
    return out


def _before(kept: dict[str, Any]) -> str:
    was = kept["reading"]
    return f"{was['by']} {_SAID[was['verdict']]}" if was else (
        f"{kept['file']}, which cannot be read")  # fmt: skip


def _read(figure: Path, name: str, built: Built) -> FigureRead:
    """`read_figure`, and a record that is no YAML said of its figure: the others are read."""
    try:
        return read_figure(figure, name, content_digest, built, replied=_replied)
    except ContractError as exc:
        return FigureRead(figure, name, UNREADABLE, report=Report((Finding(
            gate=GATE, code="schema-violation", path=review_path(figure), message=say(
                "the review of {name} cannot be read: {why}", name=name, why=str(exc))),
        )))  # fmt: skip


def _replied(figure: Path, raised: list[dict]) -> tuple[dict[str, dict], Report]:
    """The author's answers, and a reply that is no YAML said of the reply: the review stands."""
    try:
        return _answers(figure, raised)
    except ContractError as exc:
        return {}, Report((Finding(
            gate=GATE, code="schema-violation", path=reply_path(figure), message=say(
                "the reply to the review of {name} cannot be read: {why}", name=figure.name,
                why=str(exc))),
        ))  # fmt: skip


def _displays(project: Project) -> dict[str, str]:
    """What each binding prints; none where the results cannot be read, which `check` says."""
    from manuscript_guard.gates.revision import displays

    try:
        return displays(project)
    except (ContractError, OSError):
        return {}


def _at(stage: str, report: Report) -> tuple[Finding, ...]:
    """The findings as `check` gives them at the paper's stage."""
    return apply_stage(report, stage)[0].findings


def _figure(
    project: Project, one: FigureRead, placed: Shown | None, legend: Legend | None,
    shown: dict[str, str],
) -> dict[str, Any]:  # fmt: skip
    root = project.root.absolute()
    guard = one.figure.with_name(f"{one.figure.stem}.guard.yaml")
    alt = alt_in(guard)
    return {
        "name": one.name,
        "file": _named(one.figure, root),
        "outside": _from_root(one.figure, root) is None,
        "files": [_named(path, root) for path in _files(one.figure)],
        "placed": NOT_PLACED if placed is None else BOUND if placed.bound else TYPED,
        "supplementary": None if placed is None else placed.supplementary,
        "content_sha256": content_digest(one.figure),
        "legend": None if legend is None else {
            "text": fold(substitute(legend.text, shown)),
            "file": _named(legend.path, root),
            "line": legend.line,
        },
        "alt": None if alt is None else fold(substitute(alt, shown)),
        "alt_file": _named(guard, root),
        "state": one.state,
        "review_file": _named(review_path(one.figure), root),
        "reading": _reading(one),
        "earlier": [{"file": _named(review_path(kept), root), "reading": _kept(kept)}
                    for kept in earlier(one.figure)],
    }  # fmt: skip


def _files(figure: Path) -> list[Path]:
    """Every file of it, in the order a build prefers them; last, those of a format that no
    journal's rules name, which `_files_of` leaves out: a `.webp`."""
    known = _files_of(figure.parent, figure.stem)
    try:
        beside = sorted(figure.parent.iterdir())
    except OSError:
        beside = [figure]
    return known + [path for path in beside if path not in known and path.is_file()
                    and os.path.normcase(path.stem) == os.path.normcase(figure.stem)
                    and path.suffix.lower() in REVIEWABLE]  # fmt: skip


def _reading(one: FigureRead) -> dict[str, Any] | None:
    """The record as it was filed, of this picture or of an earlier one, which `state` says. G10
    looks for the author's answers in a whole reading of this picture alone; they are here for
    any, for whoever reads the figure again."""
    if one.record is None:
        return None
    return _as_filed(one.figure, one.record, one.answers)


def _kept(figure: Path) -> dict[str, Any] | None:
    """An earlier reading, or None where its record cannot be read any more."""
    record = record_at(review_path(figure))
    return None if record is None else _as_filed(figure, record)


def _as_filed(
    figure: Path, record: dict[str, Any], answers: dict[str, dict] | None = None
) -> dict[str, Any]:
    if answers is None:
        answers, _unsaid = _replied(figure, record.get("findings") or [])
    return {
        "by": record["reviewed_by"],
        "on": str(record["reviewed_on"]),
        "verdict": record["verdict"],
        "content_sha256": record["content_sha256"],
        "checks": [{"id": check["id"], "ok": check["ok"], "note": check.get("note")}
                   for check in record["checks"]],
        "raised": [{
            "severity": raised["severity"],
            "message": raised["message"],
            "where": raised.get("where"),
            "answer": (answers.get(_said(raised["message"])) or {}).get("quote"),
        } for raised in record.get("findings") or ()],
    }  # fmt: skip


__all__ = ["SCHEMA", "as_json", "lines", "told"]
