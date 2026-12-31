"""A person's reading of one figure, filed whole in one write: `review --finished` with a FILE of
that kind, and `figure/finish` for a front end.

By hand, `review --record-figure` writes the record with the picture's digest and the seven
questions unanswered, and what was seen is typed over each. A front end holds the reading until
the person says it is finished, and gives it here with the digest of the picture they were shown
(`review --figures --json`). The record is the one those two steps would have filed.

It holds to what `finished_reading` holds to: **a picture that is another by now is refused**, no
word of an earlier reading is lost (`earlier_readings` keeps the one there is), and no message
repeats a word of the reading. What G10 would call no reading is refused too: a question of the
seven with no answer, or answered by the question itself. What it says against the figure is filed
as it was said.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from manuscript_guard.contracts import Project
from manuscript_guard.contracts._schema import validate
from manuscript_guard.earlier_readings import Before, before, file_over, is_the_question
from manuscript_guard.finished_reading import NotFiledError, _is_one, _keeps_its_words
from manuscript_guard.gates.figure_review import REQUIRED_CHECKS, review_path, reviewable
from manuscript_guard.gates.figures import content_digest
from manuscript_guard.said import say
from manuscript_guard.text_files import TextChangedError

SCHEMA = "figure-reading"
#: What stands at the head of a record filed so.
HEADER = (
    "# Filed by `manuscript-guard review --finished` as the reader named below gave it.\n"
    "# It is their record: answer what it raises in `{reply}` beside it.\n"
)


@dataclass(frozen=True)
class Finished:
    """What was filed at `path`, or would be where `filed` is false. `file` is that path from the
    project's folder; of a picture outside it, the file's name alone. `earlier` is where the
    reading it had is kept, named in the same way, and `was` that reading's record."""

    path: Path
    file: str
    filed: bool
    record: dict[str, Any]
    earlier: str | None = None
    was: dict[str, Any] | None = None


def finish(
    project: Project, given: Any, *, look: bool = False, today: date | None = None
) -> Finished:
    """File `given`, somebody's reading of a figure; with `look`, say only where it would be."""
    from manuscript_guard.gates.figure_review import reply_path
    from manuscript_guard.gates.placed_figures import _named
    from manuscript_guard.panel.run import _dump

    _is_one(given, SCHEMA)
    answers = _answers(given["checks"])
    figure = _figure(project, given)
    path, root = review_path(figure), project.root.absolute()
    _is_the_picture(figure, given)
    was = before(figure)
    record = _record(figure, given, answers, today or date.today())
    if not validate(record, "figure_review", path).ok:  # pragma: no cover - the schemas agree
        raise NotFiledError(say("the record would not fit its schema, so nothing was filed"))
    _keeps_its_words(record)
    _is_another(record, was)
    _is_the_picture(figure, given)
    if not look:
        file_over(figure, HEADER.format(reply=reply_path(figure).name) + _dump(record), was)
    return Finished(path, _named(path, root), not look, record,
                    _named(was.path, root) if was else None,
                    was.record if was else None)  # fmt: skip


def _is_another(record: dict[str, Any], was: Before | None) -> None:
    """`record` is not the reading that is there, sent a second time: that would be kept as an
    earlier reading of itself. The day is not looked at, which is not the reader's to say."""
    if was and {**was.record, "reviewed_on": ""} == {**record, "reviewed_on": ""}:
        raise NotFiledError(say(
            "{file} holds this reading already, word for word, so nothing was filed",
            file=review_path(was.figure).name))  # fmt: skip


def _answers(checks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each question's answer: all seven, once each, in words that are not the question's own,
    which is how `--record-figure` leaves the ones nobody has answered."""
    answers: dict[str, dict[str, Any]] = {}
    for at, check in enumerate(checks):
        if check["id"] in answers:
            raise NotFiledError(say("{check} is answered twice", check=check["id"]))
        if is_the_question(check["id"], check["note"]):
            raise NotFiledError(say(
                "checks/{at}/note is the question; say what was seen", at=at))  # fmt: skip
        answers[check["id"]] = check
    left = [check for check in REQUIRED_CHECKS if check not in answers]
    if left:
        raise NotFiledError(say(
            "{checks} has no answer: a figure's reading answers all {count} questions",
            checks=", ".join(left), count=len(REQUIRED_CHECKS)))  # fmt: skip
    return {check: answers[check] for check in REQUIRED_CHECKS}


def _figure(project: Project, given: dict[str, Any]) -> Path:
    """The figure whose `file` is the one given, as `review --figures` gives it: two folders of
    `figures/` can hold a `forest.svg` each, so a name alone does not say which was read. Of two
    outside the project, which have their names alone, the one that was shown."""
    from manuscript_guard.gates.placed_figures import _named

    root = project.root.absolute()
    there = [figure for figure, _name in reviewable(project)
             if _named(figure, root) == given["figure"]]  # fmt: skip
    if not there:
        raise NotFiledError(say(
            "no figure to read is at {figure}; `review --figures --json` gives each one's `file`",
            figure=repr(given["figure"])))  # fmt: skip
    return next((figure for figure in there if _digest(figure) == given["content_sha256"]),
                there[0])  # fmt: skip


def _digest(figure: Path) -> str | None:
    try:
        return content_digest(figure)
    except OSError:
        return None


def _is_the_picture(figure: Path, given: dict[str, Any]) -> None:
    if _digest(figure) != given["content_sha256"]:
        raise TextChangedError(say(
            "{figure} has been drawn again since it was read, so nothing was filed. Look at it "
            "as it is now, and finish the reading again", figure=figure.name))  # fmt: skip


def _record(
    figure: Path, given: dict[str, Any], answers: dict[str, dict[str, Any]], today: date
) -> dict[str, Any]:
    """The review record, as `--record-figure` writes one, with what was seen in it."""
    raised = [{"severity": one["severity"], "message": one["message"],
               **({"where": one["where"]} if one.get("where", "").strip() else {})}
              for one in given.get("findings") or ()]  # fmt: skip
    return {
        "schema": "manuscript-guard/figure-review/1", "figure": figure.name,
        "content_sha256": given["content_sha256"], "reviewed_by": given["reader"].strip(),
        "reviewed_on": today.isoformat(), "verdict": given["verdict"],
        "checks": [{"id": check, "ok": one["ok"], "note": one["note"]}
                   for check, one in answers.items()],
        **({"findings": raised} if raised else {}),
    }  # fmt: skip


__all__ = ["Finished", "finish"]
