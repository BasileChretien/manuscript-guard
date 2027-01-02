"""Where the review panel stands, for a program to show it: `review --json`.

It says what `review` prints, from the same places: G11 for what is said of each round, each
reading and each finding (`gates/review.read_review`), and `quote_places.py` for the sections
a reading quotes and the sentences several readers are about. It decides nothing of its own.
`contracts/schemas/review-rounds.schema.json` describes it.

What a reader raised is under `raised`, and what the check says is under `findings`, as in
every other command's JSON, beside the round, the reading or the raised finding it is about.
Each finding of the check is there once. The comments co-authors left in Word, which G11 holds
too, are beside the rounds, in `comments` (`comments_told.py`).

One thing here `review` does not print. A record keeps where a quote stood in what its reader
read, and the text may have changed since, so each quote is looked for again in the text as it
is (`today`), in the way `review --seal` looks for it. That says whether the words still stand,
and nothing of whether a change answers the finding.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from manuscript_guard.comments_told import told
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.filed_comments import records
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.review import (
    ReadingSummary,
    ReviewRead,
    RoundRead,
    RoundSummary,
    _answered,
    _Filed,
    file_digests,
    manuscript_digest,
    quotes_of,
    read_review,
    reading_slug,
    review_root,
    summary_of,
)
from manuscript_guard.quote_places import Place, as_places, section_label, sections, shared
from manuscript_guard.text_files import held_bytes

SCHEMA = "manuscript-guard/review-rounds/1"
#: What was found of a quote: its words stand in the text, or do not; it is too short to be
#: looked for; the finding quotes nothing; or nobody looked.
FOUND, NOT_FOUND, TOO_SHORT, NO_QUOTE, NOT_CHECKED = (
    "found", "not-found", "too-short", "none", "not-checked")  # fmt: skip
STANDINGS = (FOUND, NOT_FOUND, TOO_SHORT, NO_QUOTE, NOT_CHECKED)
_ANSWER = ("resolution", "resolved_on", "overridden", "overridden_by")


def document(project: Project, *, submission: bool) -> dict[str, Any]:
    """The rounds as `review --json` says them, held to what `review` holds them to."""
    # Before the records are read: of a file changed since, the digest is not the one it has.
    filed = (*review_root(project).glob("round-*/*.yaml"), *records(project))
    digests = {path: _digest(path) for path in filed}
    read = read_review(project, submission=submission)
    found = _Said(read)
    today, not_printed = _today(project, read)
    rounds = [_round(project, one, found, today, digests) for one in read.rounds]
    comments, unread = told(project, found.of_comments, digests)
    return {
        "schema": SCHEMA,
        "ok": read.report.ok,
        "submission": submission,
        "manuscript_sha256": manuscript_digest(project),
        "rounds_required": read.required,
        "rounds_complete": read.complete,
        "counts": dict(read.report.counts),
        "not_printed": not_printed,
        "rounds": rounds,
        "comments": comments,
        "findings": [*found.rest, *unread],
    }


def as_json(said: dict[str, Any]) -> str:
    """What `review --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)


def _digest(path: Path) -> str | None:
    """The digest of a record, None where it cannot be read, which `read_review` then says."""
    try:
        return hashlib.sha256(held_bytes(path)).hexdigest()
    except OSError:
        return None


# --------------------------------------------------------------- what the check says, by place


class _Said:
    """Each finding of G11 as `check --json` gives it, by what it is about. They are keyed in
    G11's own order, so that two of one key keep the ordinals `check` gives them; and each is
    handed out once, whatever else has the same file or the same id."""

    def __init__(self, read: ReviewRead) -> None:
        keyed = _keyed(read.report)
        # By the panel's file, which a finding of a round names.
        self._rounds: dict[Path, list[dict[str, Any]]] = {one.path: [] for one in read.rounds}
        self._readings: dict[tuple[Path, Path], list[dict[str, Any]]] = {}
        self._raised: dict[tuple[Path, int], list[dict[str, Any]]] = {}
        self.rest: list[dict[str, Any]] = []
        for one in read.rounds:
            self._rounds[one.path] += _taken(one.of_panel, keyed)
        for one in read.rounds:
            filed = {reading.path for _at, reading in one.filed}
            for finding in one.of_readings.findings:
                if finding.path in filed:
                    self._readings.setdefault((one.path, finding.path), []).append(next(keyed))
                else:
                    self._rounds[one.path].append(next(keyed))
        for finding in read.of_rounds.findings:
            self._rounds.get(finding.path, self.rest).append(next(keyed))
        for one in read.unanswered:
            self._raised.setdefault((one.path, one.place), []).append(next(keyed))
        #: Those of the co-authors' comments, for `comments_told`.
        self.of_comments = [(finding, next(keyed)) for finding in read.comments.findings]

    def of_round(self, panel: Path) -> list[dict[str, Any]]:
        return self._rounds.pop(panel, [])

    def of_reading(self, panel: Path, path: Path) -> list[dict[str, Any]]:
        return self._readings.pop((panel, path), [])

    def of_raised(self, path: Path, place: int) -> list[dict[str, Any]]:
        """Handed out once, though two reviewers of one id are both given the reading."""
        left = self._raised.get((path, place), [])
        return [left.pop(0)] if left else []


def _keyed(report: Report) -> Iterator[dict[str, Any]]:
    from manuscript_guard import columns
    from manuscript_guard.keys import keyed_json

    found: list[Finding] = list(report.findings)
    return iter(keyed_json([one.keyed() for one in found],
                           columns.as_json(found, columns.on_disk)))  # fmt: skip


def _taken(report: Report, keyed: Iterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [next(keyed) for _finding in report.findings]


# ----------------------------------------------------------------------- the quotes, today

#: By the file of a reading and the place of a finding in it: what stands of its quote today.
_Standing = dict[tuple[Path, int], dict[str, Any]]


def _today(project: Project, read: ReviewRead) -> tuple[_Standing, str | None]:
    """What stands of each raised finding's quote in the manuscript's files as they are, and,
    where the text could not be made as the build prints it, why. Looked for all at once, so
    that the text is read once however many readings there are."""
    from manuscript_guard.record import look_for

    asked = {(reading.path, at): finding
             for one in read.rounds for _at, reading in one.filed
             for at, finding in enumerate(reading.document.get("findings", []))}  # fmt: skip
    if not asked:
        return {}, None
    # Numbered here: two readings give their findings the same ids.
    numbered = [{**finding, "id": str(number)} for number, finding in enumerate(asked.values())]
    try:
        quotes, why = look_for(project, sorted(file_digests(project)), numbered, every=True,
                               must_quote=False)  # fmt: skip
    except ContractError as exc:
        unread = {place: {"quote": _unlooked(finding), "places": None}
                  for place, finding in asked.items()}  # fmt: skip
        return unread, f"the manuscript could not be read as the build prints it ({exc})"
    lists = (quotes["anchored"], quotes["unanchored"])
    standing = {}
    for place, finding in zip(asked, numbered, strict=True):
        kept = as_places(quotes["places"].get(finding["id"]))
        standing[place] = {"quote": _standing(finding, lists),
                           "places": [_placed(one) for one in kept]}  # fmt: skip
    return standing, why.removeprefix("; ") or None


def _unlooked(finding: dict[str, Any]) -> str:
    from manuscript_guard.anchoring import quoted

    return NOT_CHECKED if quoted(finding) else NO_QUOTE


def _standing(finding: dict[str, Any], lists: tuple[list[str], list[str]] | None) -> str:
    """What `lists`, the ids anchored and the ids that are not, say of one finding's quote."""
    from manuscript_guard.anchoring import too_short

    if lists is None:
        return _unlooked(finding)
    anchored, missed = lists
    if finding["id"] in anchored:
        return FOUND
    if finding["id"] not in missed or _unlooked(finding) == NO_QUOTE:
        return _unlooked(finding)
    return NOT_FOUND if too_short(finding) is None else TOO_SHORT


def _placed(one: Place) -> dict[str, Any]:
    return {"file": one.file, "section": one.section, "label": section_label(one),
            "sentence": one.sentence, "heading": one.heading}  # fmt: skip


# ------------------------------------------------------------------------------- the rounds


def _round(
    project: Project, read: RoundRead, found: _Said, today: _Standing,
    digests: dict[Path, str | None],
) -> dict[str, Any]:  # fmt: skip
    panel = read.panel or {}
    reviewers = panel.get("reviewers", [])
    summaries = [summary_of(reviewers[place]["id"], reading) for place, reading in read.filed]
    by: dict[int, list[dict[str, Any]]] = {}
    for (place, reading), summary in zip(read.filed, summaries, strict=True):
        said = _reading(project, read, reading, summary, found, today)
        by.setdefault(place, []).append({**said, "digest": digests.get(reading.path)})
    return {
        "round": read.number,
        "file": _file(project, read.path),
        "readable": read.panel is not None,
        "opened_on": panel.get("opened_on"),
        "blinded": bool(panel.get("blinded", False)),
        "rationale": panel.get("rationale"),
        "complete": read.panel is not None and not read.unfinished,
        "outdated": read.outdated,
        "superseded_by": read.superseded_by,
        "strictest": _strictest(read, summaries),
        "reviewers": [
            {
                "id": one["id"],
                "role": one.get("role"),
                "remit": one["remit"],
                "why": one.get("why"),
                "asked": _asked(one, [reading for at, reading in read.filed if at == place]),
                "readings": by.get(place, []),
            }
            for place, one in enumerate(reviewers)
        ],
        "shared": _shared(summaries),
        "findings": found.of_round(read.path),
    }


def _file(project: Project, path: Path) -> str:
    return path.relative_to(project.root).as_posix()


def _strictest(read: RoundRead, summaries: list[ReadingSummary]) -> dict[str, Any] | None:
    if not summaries:
        return None
    one = RoundSummary(read.number, read.path, tuple(summaries)).strictest
    return {"verdict": one.verdict, "reviewer": one.reviewer, "reader": one.reader}


def _asked(reviewer: dict[str, Any], filed: Iterable[_Filed]) -> list[dict[str, Any]]:
    """Who is asked to read a remit, and whether a reading of theirs counts: each reader the
    panel lists, or, where it lists none, whoever files the reviewer's own record. Of two
    readers whose names are filed as one, one reading answers for the first."""
    have = {None if one.reader is None else reading_slug(one.reader) for one in filed}
    listed = [str(one) for one in reviewer.get("readers") or ()]
    if not listed:
        return [{"reader": None, "filed": None in have}]
    asked = []
    for one in listed:
        slug = reading_slug(one)
        asked.append({"reader": one, "filed": bool(slug) and slug in have})
        have.discard(slug)
    return asked


def _shared(summaries: list[ReadingSummary]) -> dict[str, Any]:
    found = shared(summaries)
    return {
        "places": [
            {**_placed(group.place),
             "readers": [{"who": who, "findings": [{"reviewer": reviewer, "id": ident}
                                                   for reviewer, ident in ids]}
                         for who, ids in group.readers]}
            for group in found.places
        ],
        "alone": found.alone,
        "nowhere": found.nowhere,
        "before": found.before,
    }  # fmt: skip


def _reading(
    project: Project, read: RoundRead, reading: _Filed, summary: ReadingSummary, found: _Said,
    today: _Standing,
) -> dict[str, Any]:  # fmt: skip
    held = reading.document
    sent = held.get("provenance")
    return {
        "file": _file(project, reading.path),
        "reader": reading.reader,
        "who": summary.who,
        "reviewed_by": held["reviewed_by"],
        "reviewed_on": held["reviewed_on"],
        "model": {"provider": sent["provider"], "model": sent["model"]} if sent else None,
        "verdict": summary.verdict,
        "summary": held.get("summary"),
        "outdated": reading.path in read.behind,
        "counts": {"raised": summary.findings, "major": summary.major,
                   "major_open": summary.open_major, "anchored": summary.anchored,
                   "unanchored": summary.unanchored},
        "sections": [{"label": label, "raised": count}
                     for label, count in sections(summary.places or ())],
        "raised": [_raised(reading, at, one, summary, found, today)
                   for at, one in enumerate(held.get("findings", []))],
        "findings": found.of_reading(read.path, reading.path),
    }  # fmt: skip


def _raised(
    reading: _Filed, at: int, finding: dict[str, Any], summary: ReadingSummary, found: _Said,
    today: _Standing,
) -> dict[str, Any]:  # fmt: skip
    # The record keeps what was found by the finding's id: of two that share one, it does not
    # say which was found.
    ids = [one["id"] for one in reading.document["findings"]]
    unsaid = ids.count(finding["id"]) > 1
    kept = (None if unsaid or summary.places is None
            else dict(summary.places).get(finding["id"], ()))  # fmt: skip
    return {
        "id": finding["id"],
        "severity": finding["severity"],
        "finding": finding["finding"],
        "where": finding.get("where"),
        "quote": finding.get("quote"),
        "ask": finding.get("ask"),
        "missing": finding.get("missing"),
        "edits": [{"old": one["old"], "new": one["new"]} for one in finding.get("edits", [])],
        "filed": {"quote": _standing(finding, None if unsaid else quotes_of(reading.document)),
                  "places": None if kept is None else [_placed(one) for one in kept]},
        "today": today[reading.path, at],
        "answered": _answered(finding),
        "answer": {name: finding.get(name) for name in _ANSWER} if _answered(finding) else None,
        "findings": found.of_raised(reading.path, at),
    }  # fmt: skip
