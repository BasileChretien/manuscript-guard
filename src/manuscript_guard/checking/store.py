"""The record of who checked what, and the reading of a co-author's answers.

One append-only CSV, `checks/decisions.csv`, holding every decision anyone has made. Append-only
because the question "was this checked, and by whom, and when" is asked months later by a person
answering a reviewer, and a file that is rewritten cannot answer it. The latest decision by one
person for one item is the one that counts; the earlier ones stay, and say what changed.

A decision carries the digest of the item as its maker saw it. An answer whose digest no longer
matches the project is not counted as agreement: the sentence or the value moved after they
looked, so their yes is about text nobody has now, and the item is outstanding again. That is
the whole reason the digest exists. Such an answer is still written down, with the digest they
saw, because the note in it may be the one thing that says what is wrong.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from manuscript_guard.checking.answers import (
    ANSWERS_SCHEMA,
    Answers,
    AnswersError,
    Refused,
    read_answers,
)
from manuscript_guard.checking.items import DEFAULT_ANSWERS, Items

__all__ = ["ANSWERS_SCHEMA", "Answers", "AnswersError", "Refused", "read_answers"]

DECISIONS = "checks/decisions.csv"
FIELDS = ["when", "by", "id", "group", "title", "status", "note", "digest", "bundle"]
#: What a person may answer. "unsure" is not a failure of the checker; it is the honest answer
#: when a document is ambiguous, and it keeps the item outstanding for someone else. "code",
#: the code needs changing and not the text, is an answer only in a group that lists it
#: (`items.answers_of`), the methods group.
STATUSES = ("ok", "wrong", "code", "unsure")
#: What a person flags: the item needs something done, or someone else's reading.
FLAGS = ("wrong", "code", "unsure")


@dataclass(frozen=True)
class Decision:
    when: str
    by: str
    id: str
    group: str
    title: str
    status: str
    note: str
    digest: str
    bundle: str


#: What becomes of an answer: it is recorded and counts; it is recorded and counts for nothing,
#: its item having changed since, or being one this project does not have now; the record holds
#: it already; or it is not recorded.
COUNTS, CHANGED, GONE, ALREADY, NOT_RECORDED = BECAME = (
    "counts", "changed", "gone", "already", "not-recorded")  # fmt: skip


@dataclass(frozen=True)
class Outcome:
    """What recording a file does with one of its answers."""

    #: What to call the item: its title, or its identifier where it has none.
    called: str
    #: The answer as the file gives it.
    answer: dict
    became: str
    #: Why it is not recorded, or counts for nothing.
    why: str = ""
    #: The row, where one is written.
    decision: Decision | None = None
    #: The person's own answer that counts until now, where this one says something else and
    #: takes its place. Without its time where that is the import's own.
    replaces: Decision | None = None


@dataclass(frozen=True)
class Imported:
    """What one answers file added, and what it could not."""

    by: str
    #: The decisions that count: each about an item as the project has it now.
    recorded: tuple[Decision, ...]
    #: Recorded with the digest the person saw, and counting for nothing: (what to call the
    #: item, why). The note is kept with it.
    stale: tuple[tuple[str, str], ...]
    #: Recorded, and counting for nothing: what to call each item this project does not have.
    unknown: tuple[str, ...]
    #: Not recorded at all: an answer that is none of `STATUSES`, (what to call it, why).
    refused: tuple[tuple[str, str], ...] = ()
    #: Answers identical to the person's latest decision on the item, so not written again.
    skipped: int = 0
    #: The file names no page this project registered: the name is the file's word.
    claimed: bool = True
    #: Whether `authors.yaml` lists them; None where no project was given to look in.
    author: bool | None = None
    #: The stale and unknown decisions as written, which count for nothing.
    kept: tuple[Decision, ...] = ()


def decisions_path(project_root: Path) -> Path:
    return project_root / DECISIONS


def read_decisions(project_root: Path) -> list[Decision]:
    path = decisions_path(project_root)
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            Decision(**{field: str(row.get(field) or "") for field in FIELDS})
            for row in csv.DictReader(handle)
            if row.get("id")
        ]


def _append(project_root: Path, decisions: list[Decision]) -> None:
    path = decisions_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        if new:
            writer.writeheader()
        for decision in decisions:
            writer.writerow(decision.__dict__)


def import_answers(project_root: Path, answers_file: Path, items: Items, *,
                   project=None) -> Imported:  # fmt: skip
    """Read one co-author's answers file, hold it to the register, and record it."""
    answers = read_answers(answers_file, project_root=project_root, project=project)
    return record(project_root, answers, items)


#: Why an answer that is recorded counts for nothing.
SINCE_CHANGED = ("the item changed after it was checked, so the answer is about text this project "
                 "no longer has")  # fmt: skip
SINCE_GONE = ("this project has no such item now; a cited sentence edited since the page was built "
              "is a new item, to send again")  # fmt: skip


def _said(one: Decision) -> tuple[str, str, str]:
    return (one.status, one.note, one.digest)


def _already(one: Decision, stamped: bool, earlier: list[Decision]) -> bool:
    """Whether a new decision is one the record holds already, so that writing it again would
    say something the person did not say again.

    It is, where it gives the answer, note and digest of the person's latest decision on the
    item; and, where the page stamped it with the time it was given, where it is any earlier
    decision of theirs on the item given at that time. The page it came from is not compared:
    a page rebuilt for the same person carries the answers they gave on the last one, under its
    own identifier. Without the second rule a file imported again after a later one from the
    same person was the latest once more, and its old answer took the place of the new one.
    A person who changes their mind back gives the answer at a new time, which is recorded.
    """
    if earlier and _said(one) == _said(earlier[-1]):
        return True
    return stamped and any(_said(one) == _said(d) and one.when == d.when for d in earlier)


def _unmade(items: Items, item: dict | None, answer: dict, status: str) -> str:
    """Why an answer is about an item of a group that could not be made this run, or "".

    By the group the page wrote with the answer; a page that wrote none is known only by an
    answer no other group gives, `code`, which only the methods group asks."""
    if item is not None or not items.unavailable:
        return ""
    group = str(answer.get("group") or "")
    if group in items.unavailable:
        return items.unavailable[group]
    if status not in DEFAULT_ANSWERS and len(items.unavailable) == 1:
        return next(iter(items.unavailable.values()))
    return ""


def record(project_root: Path, answers: Answers, items: Items) -> Imported:
    """Record one answers file, already read and held to the register, as `plan` says it."""
    outcomes = plan(project_root, answers, items)
    write(project_root, outcomes)
    return Imported(
        by=answers.by,
        recorded=tuple(one.decision for one in outcomes if one.became == COUNTS),
        stale=tuple((one.called, one.why) for one in outcomes if one.became == CHANGED),
        unknown=tuple(one.called for one in outcomes if one.became == GONE),
        refused=tuple((one.called, one.why) for one in outcomes if one.became == NOT_RECORDED),
        skipped=sum(one.became == ALREADY for one in outcomes),
        claimed=answers.claimed, author=answers.author,
        kept=tuple(one.decision for one in outcomes if one.became in (CHANGED, GONE)),
    )  # fmt: skip


def rows_of(outcomes: Iterable[Outcome]) -> list[Decision]:
    return [one.decision for one in outcomes if one.decision is not None]


def write(project_root: Path, outcomes: Iterable[Outcome]) -> None:
    """Write what `plan` said one file adds."""
    if rows := rows_of(outcomes):
        _append(project_root, rows)


def plan(project_root: Path, answers: Answers, items: Items,
         after: Sequence[Outcome] = ()) -> tuple[Outcome, ...]:  # fmt: skip
    """What recording one answers file does with each of its answers, in its order. Nothing is
    written. `after` are the answers of the files before it in one import, not in the record yet.

    An answer about an item that has changed since it was answered is recorded with the digest
    its maker saw, and so is one about an item this project no longer has: both count for
    nothing (`status` holds every decision to the item as it is now), and the note in each is
    kept. An answer the record already holds (`_already`) is not written again, so importing
    a file twice, or again after a later one, adds nothing.
    """
    by = answers.by
    known = {str(item["id"]): item for item in items.items}
    when = datetime.now().astimezone().isoformat(timespec="seconds")
    history: dict[tuple[str, str], list[Decision]] = {}
    for held in (*read_decisions(project_root), *rows_of(after)):
        history.setdefault((held.by, held.id), []).append(held)
    # Recorded with the time of the import, which a look before it cannot say.
    undated = [one.decision for one in after if not one.answer.get("at")]
    out: list[Outcome] = []

    for answer in answers.document.get("answers") or ():
        identifier = str(answer.get("id") or "")
        item = known.get(identifier)
        # By the title, not the twelve hex characters of the id: the person reading this has to
        # find the thing and ask somebody about it again. For an item the project no longer has,
        # by the title the page sent with the answer: a cited sentence edited since the page was
        # built is a new item with a new id.
        called = str((item or answer).get("title") or identifier)
        status = str(answer.get("status") or "").strip()
        if not identifier or status not in STATUSES:
            out.append(Outcome(called, answer, NOT_RECORDED,
                               f"answered {status!r}, which is not one of {STATUSES}"))  # fmt: skip
            continue
        unmade = _unmade(items, item, answer, status)
        if unmade:
            # Its item is missing because its group could not be made this run, not because
            # the project no longer has it: recorded, it would be an orphan for no reason.
            out.append(Outcome(called, answer, NOT_RECORDED, unmade))
            continue
        # An item this project no longer has is in no group, so only the answers every group
        # has are taken for it: `code` belongs to a group that lists it, and which group that
        # was cannot be known. It counts for nothing, and is written down for its note.
        allowed = items.answers_for(item) if item is not None else DEFAULT_ANSWERS
        if status not in allowed:
            why = ("which its group does not ask" if item is not None
                   else "and this project no longer has the item, so its group cannot be known")
            out.append(Outcome(called, answer, NOT_RECORDED,
                               f"answered {status!r}, {why}: one of {allowed}"))  # fmt: skip
            continue
        note = str(answer.get("note") or "").strip()
        seen = str(answer.get("digest") or "")
        decision = Decision(
            when=str(answer.get("at") or when),
            by=by,
            id=identifier,
            group=str((item or {}).get("group") or ""),
            title=called,
            status=status,
            note=note,
            digest=seen,
            bundle=answers.bundle,
        )
        earlier = history.setdefault((by, identifier), [])
        if _already(decision, bool(answer.get("at")), earlier):
            out.append(Outcome(called, answer, ALREADY))
            continue
        if status != "ok" and not note:
            # As the page asks: a "does not match" with no reason has someone find the problem
            # again from nothing. After the record is asked, so that one written before this
            # rule, and imported again, is passed over as the rest of the file is.
            out.append(Outcome(called, answer, NOT_RECORDED,
                               f"answered {status!r} with no note saying why"))  # fmt: skip
            continue
        replaces = None
        if item is None:
            became, why = GONE, SINCE_GONE
        elif seen != item["digest"]:
            became, why = CHANGED, SINCE_CHANGED
        else:
            became, why = COUNTS, ""
            # As `_latest` counts them: the last one about the item as it is now.
            counted = next((one for one in reversed(earlier) if one.digest == seen), None)
            if counted is not None and _said(counted) != _said(decision):
                replaces = (replace(counted, when="")
                            if any(one is counted for one in undated) else counted)  # fmt: skip
        earlier.append(decision)
        if not answer.get("at"):
            undated.append(decision)
        out.append(Outcome(called, answer, became, why, decision, replaces))
    return tuple(out)


@dataclass(frozen=True)
class Standing:
    """Where the checking stands, for one project."""

    people: tuple[str, ...]
    by_person: dict[str, dict[str, int]]          # person -> status -> how many
    answered: dict[str, set[str]]                 # item id -> the people who answered it
    wrong: tuple[Decision, ...]                   # anything anyone flagged (`FLAGS`)
    disagreements: tuple[tuple[str, tuple[Decision, ...]], ...]
    outstanding: int
    already: int
    #: Decisions whose item has changed since: the person answered about text nobody has now, so
    #: the item is outstanding again and their answer counts for nothing.
    stale: tuple[Decision, ...] = ()
    #: Decisions about an id this project no longer has at all.
    orphaned: tuple[Decision, ...] = ()
    #: The decision that counts, for each person and item they answered as it is now.
    counting: tuple[Decision, ...] = ()
    #: A "wrong", an "unsure" or a note about an earlier version of an item, recorded after the
    #: person's decision about this version: it counts for nothing, and is said.
    earlier: tuple[Decision, ...] = ()

    @property
    def unanswered(self) -> int:
        return self.outstanding


def _latest(decisions: list[Decision], now: dict[str, str]) -> dict[tuple[str, str], Decision]:
    """Each person's decision on each item: the latest about the item as it is now, where they
    gave one, and otherwise the latest of all. An answer about an earlier version of an item,
    imported after one about this version, says nothing about this version, so it cannot take
    the place of the answer that does: an old round's file imported late would otherwise have
    put back in the queue every item it named."""
    latest: dict[tuple[str, str], Decision] = {}
    for decision in decisions:
        key = (decision.by, decision.id)
        held = latest.get(key)
        current = decision.digest == now.get(decision.id)
        if held is None or current or held.digest != now.get(held.id):
            latest[key] = decision
    return latest


def counting_of(decisions: list[Decision], now: dict[str, str]) -> tuple[Decision, ...]:
    """Each person's decision that counts on each item `now` gives the digest of, as `status`
    counts it: their latest about the item as it is now (`_latest`)."""
    latest = _latest(decisions, now)
    return tuple(decision for (_person, identifier), decision in sorted(latest.items())
                 if identifier in now and decision.digest == now[identifier])  # fmt: skip


def status(project_root: Path, items: Items) -> Standing:
    """Who has answered what, where two people disagree, and what nobody has answered.

    Only the latest decision per person per item counts (`_latest`); the superseded ones stay in
    the file.

    **Every decision is held against the item as it is now**, not only as it was at import. The
    first version compared the digest once, when the answers came in, and never again: a value
    edited the day after a round still read as answered by everybody, which is the opposite of
    what the digest is for. A decision whose item has changed since is `stale` — the item is
    outstanding again — and one about an id the project no longer has is `orphaned`.

    An "unsure" is not an answer. The question was put and the person could not settle it, so the
    item stays outstanding for someone else, which is what this toolkit says of it in three
    places and did not do.
    """
    now = {str(item["id"]): str(item.get("digest") or "") for item in items.items}
    every = read_decisions(project_root)
    latest = _latest(every, now)

    answered: dict[str, set[str]] = {}
    by_person: dict[str, dict[str, int]] = {}
    stale: list[Decision] = []
    orphaned: list[Decision] = []
    counting: list[Decision] = []
    for (person, identifier), decision in sorted(latest.items()):
        held = now.get(identifier)
        if held is None:
            orphaned.append(decision)
            continue
        # A decision with no digest is about nothing anyone can name, and so not about this.
        if decision.digest != held:
            stale.append(decision)
            continue
        counting.append(decision)
        counts = by_person.setdefault(person, {})
        counts[decision.status] = counts.get(decision.status, 0) + 1
        if decision.status != "unsure":
            answered.setdefault(identifier, set()).add(person)

    outstanding = [
        item for item in items.outstanding if not answered.get(str(item["id"]))
    ]
    disagreements = []
    for identifier, people in sorted(answered.items()):
        said = {latest[(person, identifier)].status for person in people}
        if len(said) > 1:
            disagreements.append(
                (identifier, tuple(latest[(person, identifier)] for person in sorted(people)))
            )
    return Standing(
        people=tuple(sorted(by_person)),
        by_person=by_person,
        answered=answered,
        wrong=tuple(d for d in counting if d.status in FLAGS),
        disagreements=tuple(disagreements),
        outstanding=len(outstanding),
        already=len(items.items) - len(items.outstanding),
        stale=tuple(stale),
        orphaned=tuple(orphaned),
        counting=tuple(counting),
        earlier=_flagged_earlier(every, latest, now),
    )


def _flagged_earlier(every: list[Decision], latest: dict[tuple[str, str], Decision],
                     now: dict[str, str]) -> tuple[Decision, ...]:  # fmt: skip
    """The last flag on an earlier version of an item that a person gave after the decision
    of theirs that counts: `_latest` keeps it from counting, and this keeps its note from
    being lost to sight."""
    seen: dict[tuple[str, str], Decision] = {}
    after: set[tuple[str, str]] = set()
    for decision in every:
        key = (decision.by, decision.id)
        counted = latest.get(key)
        if decision is counted:
            after.add(key)
            seen.pop(key, None)
        elif (key in after and decision.digest != now.get(decision.id)
              and (decision.status != "ok" or decision.note)):  # fmt: skip
            seen[key] = decision
    return tuple(seen[key] for key in sorted(seen))
