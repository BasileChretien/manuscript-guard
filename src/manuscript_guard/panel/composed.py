"""`review --panel`: who reads a round, said before it has run, and written one change at a time.

A round's panel is `review/panel-N.yaml`, or `review/design/panel-N.yaml` for a round that reads
the plan. Where nobody wrote one, a round starts from the engine's own reviewers
(`plan.starter_panel`) or from those of the round before, and says which. With nothing chosen the
first of these is what `review --run` would ask, so that nobody is shown one panel while another is
sent; a run asks nobody of the second before the panel is written.

A change is of one reviewer, or of the panel's reason, and every other line of the file stays as
it was typed (`answering/points.py`). What a reader was asked stays once they have read it: a
reading answers the words it was given. No model is called here, and nothing is decided of who
should read; G11 and G12 then ask for each reading the panel names.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.answering.change import rewritten
from manuscript_guard.answering.points import (
    PointRefusedError,
    _after,
    _dash,
    _end,
    _holds_no_remark,
    _line_end,
    _line_out,
    _read,
    _Splice,
    _spliced,
    _value,
    _whole_lines,
    _written,
)
from manuscript_guard.contracts._schema import (
    ContractError,
    read_structured,
    structured,
    validate,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import cut
from manuscript_guard.gates.design_review import (
    design_panel_path,
    design_panels,
    design_record_path,
)
from manuscript_guard.gates.review import (
    files_beside,
    panel_path,
    panels,
    reading_path,
    reading_slug,
)
from manuscript_guard.panel.plan import next_round, starter_panel
from manuscript_guard.said import ours, say
from manuscript_guard.text_files import TextChangedError, held_bytes

SCHEMA = "manuscript-guard/review-panel/1"
#: Where the reviewers of a round come from: its file, the engine's own, or the round before.
FILE, STARTER, BEFORE = "file", "starter", "before"
#: The digest of a panel that has no file.
NO_FILE = "none"
#: The keys of a panel and of a reviewer, in the order they are written in.
_KEYS = ("schema", "round", "opened_on", "manuscript_sha256", "blinded", "rationale", "reviewers")
_OF_REVIEWER = ("id", "role", "remit", "why", "readers")
_WORDS = ("role", "remit", "why")
_ID = re.compile(r"[a-z][a-z0-9-]*")


@dataclass(frozen=True)
class Change:
    """What is to be otherwise in a panel: a reviewer added, changed or taken out, or why the
    panel is what it is. None leaves a thing as it is; empty words, and no readers, take it out."""

    reviewer: str | None = None
    role: str | None = None
    remit: str | None = None
    why: str | None = None
    readers: Sequence[str] | None = None
    remove: bool = False
    rationale: str | None = None


@dataclass(frozen=True)
class Composed:
    """The panel of a round as its file has it, or as the round would start."""

    project: Project
    number: int
    design: bool
    path: Path
    #: The panel, by its schema's keys. What only a file has is not in one that would start.
    document: dict[str, Any]
    #: `FILE`, `STARTER` or `BEFORE`, and the round before where it is that one.
    source: str
    before: int | None = None
    #: What a round with no file may start from, the first where nothing is chosen.
    starts: tuple[str, ...] = ()
    #: SHA-256 of the file's bytes, or None where there is none.
    digest: str | None = None
    #: Whether something was written; None where nothing was to be.
    changed: bool | None = None

    @property
    def file(self) -> str:
        return self.path.relative_to(self.project.root).as_posix()

    def as_json(self) -> str:
        """What `review --panel --json` prints (`review-panel.schema.json`). In ASCII, for the
        reason `Report.to_json` gives."""
        opened = self.document.get("opened_on")
        return json.dumps({
            "schema": SCHEMA,
            "round": self.number,
            "design": self.design,
            "file": self.file,
            "digest": self.digest,
            "changed": self.changed,
            "from": self.source,
            "before": self.before,
            "starts": list(self.starts),
            "opened_on": None if opened is None else str(opened),
            "blinded": bool(self.document.get("blinded", False)),
            "rationale": self.document.get("rationale"),
            "reviewers": [self._reviewer(one) for one in self.document["reviewers"]],
        }, indent=2, ensure_ascii=True)  # fmt: skip

    def _reviewer(self, one: dict[str, Any]) -> dict[str, Any]:
        plain, named = _files(self, one)
        readers = [str(reader) for reader in one.get("readers") or ()]
        return {
            **{key: one.get(key) for key in ("id", *_WORDS)},
            "asked": [{"reader": reader, "read": reading_slug(reader) in named}
                      for reader in readers] or [{"reader": None, "read": plain}],
            "read": _is_read(self, one),
        }  # fmt: skip


# --------------------------------------------------------------------------- what a round has


def composed(
    project: Project, number: int | None = None, *, design: bool = False, start: str | None = None
) -> Composed:
    """The panel of round `number`, the first that somebody has not read where none is given; or
    what it would start from, which is `start` where that is given. Nothing is written."""
    number = next_round(project, design=design) if number is None else number
    path = (design_panel_path if design else panel_path)(project, number)
    rounds = (design_panels if design else panels)(project)
    earlier = [one for one, _path in rounds if one < number]
    for one, held in rounds:
        # `panel-01.yaml` is round 1 to the check, and a run asks nobody by it.
        name = f"panel-{one}.yaml"
        if one in (number, number - 1) and not held.with_name(name).exists():
            raise PointRefusedError(say(
                "{file} is the panel of round {round} under a name that a run does not read; name "
                "it {panel} first", file=held.name, round=one, panel=name))  # fmt: skip
    if path.exists():
        if start is not None:
            raise PointRefusedError(say(
                "{file} is there already, so round {round} starts from nothing else",
                file=path.name, round=number))  # fmt: skip
        document, digest = _panel(path)
        return Composed(project, number, design, path, document, FILE, digest=digest)
    if number > 1 + max(earlier, default=0):
        raise PointRefusedError(say(
            "there is no round {round} to come yet: the next is round {next}",
            round=number, next=1 + max(earlier, default=0)))  # fmt: skip
    own = starter_panel(number, design=design)
    starts = (*([STARTER] if own else ()), *([BEFORE] if earlier else ()))
    source = start or starts[0]
    if source not in starts:
        raise PointRefusedError(say(
            "round {round} has no panel to start from in that way: it can start from {ways}",
            round=number, ways=" or ".join(starts)))  # fmt: skip
    if source == STARTER:
        reviewers, before = list(own), None
    else:
        before = max(earlier)
        reviewers = _panel((design_panel_path if design else panel_path)(project, before))[0][
            "reviewers"]  # fmt: skip
    document = {"blinded": number > 1, "rationale": _rationale(source, before, design),
                "reviewers": reviewers}  # fmt: skip
    return Composed(project, number, design, path, document, source, before, starts)


def _rationale(source: str, before: int | None, design: bool) -> str:
    from manuscript_guard.panel.run import STARTER_DESIGN_RATIONALE, STARTER_RATIONALE

    if source == STARTER:
        return STARTER_DESIGN_RATIONALE if design else STARTER_RATIONALE
    return (f"The reviewers of round {before}, asked again, and not shown what that round found. "
            "Edit them to fit what this round is for, and say why here.")  # fmt: skip


def _panel(path: Path) -> tuple[dict[str, Any], str]:
    """The panel a file holds and the digest of its bytes, or why it holds none."""
    digest = hashlib.sha256(held_bytes(path)).hexdigest()
    document = read_structured(path)
    report = validate(document, "panel", path)
    if not report.ok or not isinstance(document, dict):
        raise PointRefusedError(say(
            "{file} does not have the form of a panel: {why}. Put that right first",
            file=path.name, why=ours(report.findings[0].message)))  # fmt: skip
    ids = [one["id"] for one in document["reviewers"]]
    twice = next((one for one in ids if ids.count(one) > 1), None)
    if twice is not None:
        raise PointRefusedError(say(
            "{file} has two reviewers named {reviewer}; give each a name of its own first",
            file=path.name, reviewer=twice))  # fmt: skip
    return document, digest


def _files(now: Composed, reviewer: dict[str, Any]) -> tuple[bool, set[str]]:
    """Whether the reviewer's own record is there, and the names of the files beside it."""
    record = (design_record_path if now.design else reading_path)(
        now.project, now.number, reviewer["id"])  # fmt: skip
    return record.exists(), set(files_beside(record.parent, reviewer["id"]))


def _is_read(now: Composed, reviewer: dict[str, Any]) -> bool:
    """Whether somebody the panel asks has a reading on file. A file under any other name is a
    note, as G11 takes it."""
    plain, named = _files(now, reviewer)
    return plain or any(reading_slug(str(one)) in named for one in reviewer.get("readers") or ())


# ------------------------------------------------------------------------------- what is written


def change(
    project: Project, asked: Change, *, number: int | None = None, design: bool = False,
    start: str | None = None, digest: str | None = None, today: date | None = None,
) -> Composed:  # fmt: skip
    """Do `asked` to the panel of a round, or write it as it starts where it asks for nothing.
    With `digest`, the SHA-256 of the file as whoever asks read it, or `NO_FILE` where there was
    none, nothing is written to another."""
    from manuscript_guard.record import panel_lock

    # Asked before the lock is, whose folder a refusal would leave behind.
    now = composed(project, number, design=design, start=start)
    _wanted(now, asked)
    with panel_lock(now.path):
        now = composed(project, now.number, design=design, start=start)
        if digest is not None and digest.strip().lower() != (now.digest or NO_FILE):
            raise TextChangedError(say(
                "{file} has changed since it was read, so nothing was written. Read it again.",
                file=now.path.name))  # fmt: skip
        wanted = _wanted(now, asked)
        if now.source == FILE:
            if asked == Change():
                raise PointRefusedError(say("{file} is there already", file=now.path.name))
            done = rewritten(
                now.path, project.root, lambda text: _edited(text, asked, wanted), schema="panel",
                digest=now.digest,
            )  # fmt: skip
            return replace(now, document=wanted, digest=done.digest, changed=done.changed)
        return _new(now, wanted, today or date.today())


def _new(now: Composed, document: dict[str, Any], today: date) -> Composed:
    from manuscript_guard.panel.run import _dump, _write_new

    # What the text was is in the digests of each reading: a panel may be written days before.
    whole = {"schema": "manuscript-guard/panel/1", "round": now.number,
             "opened_on": today.isoformat(), **document}  # fmt: skip
    text = _dump(whole)
    try:
        _write_new(now.path, text)
    except FileExistsError:
        raise TextChangedError(say(
            "{file} has changed since it was read, so nothing was written. Read it again.",
            file=now.path.name)) from None  # fmt: skip
    return replace(now, document=whole, source=FILE, before=None, starts=(), changed=True,
                   digest=hashlib.sha256(text.encode("utf-8")).hexdigest())  # fmt: skip


def _wanted(now: Composed, asked: Change) -> dict[str, Any]:
    """The panel with `asked` done to it, or why it is not done."""
    from manuscript_guard.panel.run import _dump

    wanted = _done(now, asked)
    if _loaded(_dump(wanted)) != wanted:
        # YAML writes U+0085 as it is, for one, and reads it back as the end of a line.
        raise PointRefusedError(say(
            "the words hold a character that the panel's file would not keep as it is, such as a "
            "line's end from another system; take it out"))  # fmt: skip
    return wanted


def _done(now: Composed, asked: Change) -> dict[str, Any]:
    wanted = copy.deepcopy(now.document)
    if asked.rationale is not None:
        _put(wanted, "rationale", asked.rationale.strip())
    if asked.reviewer is None:
        return wanted
    name, reviewers = asked.reviewer.strip(), wanted["reviewers"]
    if not name:
        raise PointRefusedError(say("say which reviewer it is"))
    held = _named(wanted, name)
    if asked.remove:
        if held is None:
            raise PointRefusedError(say("{reviewer} is not on the panel of round {round}",
                                        reviewer=name, round=now.number))  # fmt: skip
        _still_unread(now, held)
        if len(reviewers) == 1:
            raise PointRefusedError(say(
                "nobody would read round {round} without {reviewer}; add another reviewer first",
                round=now.number, reviewer=name))  # fmt: skip
        wanted["reviewers"] = [one for one in reviewers if one is not held]
        return wanted
    if held is None:
        if not _ID.fullmatch(name):
            raise PointRefusedError(say(
                "{reviewer} names a file, so it is written in small letters, digits and hyphens, "
                "a letter first", reviewer=name))  # fmt: skip
        held = {"id": name}
        reviewers.append(held)
    before = dict(held)
    for key in _WORDS:
        words = getattr(asked, key)
        if words is not None and words.strip() != str(held.get(key) or "").strip():
            _put(held, key, words.strip())
    if not held.get("remit"):
        raise PointRefusedError(say("say what {reviewer} looks at", reviewer=name))
    if len(before) > 1 and any(held.get(key) != before.get(key) for key in _WORDS):
        _still_unread(now, before)
    if asked.readers is not None:
        _put(held, "readers", _readers(now, before, asked.readers))
    return wanted


def _put(held: dict[str, Any], key: str, value: Any) -> None:
    if value:
        held[key] = value
    else:
        held.pop(key, None)


def _still_unread(now: Composed, reviewer: dict[str, Any]) -> None:
    if _is_read(now, reviewer):
        raise PointRefusedError(say(
            "{reviewer}'s part has been read in round {round}, and what was read answers the words "
            "it was given: change them in the next round",
            reviewer=reviewer["id"], round=now.number))  # fmt: skip


def _readers(now: Composed, reviewer: dict[str, Any], asked: Sequence[str]) -> list[str]:
    """The readers asked for, none where that is one empty name; each names a file of its own,
    and none that has read is left out."""
    from manuscript_guard.record import MAX_READER_NAME

    names = [one.strip() for one in asked]
    if names == [""]:
        names = []
    found: dict[str, str] = {}
    for one in names:
        slug = reading_slug(one)
        if not slug:
            raise PointRefusedError(say(
                "a reader's name is part of the name of a file, so it needs a letter or a digit"))
        if len(slug.encode("utf-8")) > MAX_READER_NAME:
            raise PointRefusedError(say(
                "a reader's name is part of the name of a file, and this one is too long: "
                "{reader}; write it shorter", reader=f"{cut(one, 40)}..."))  # fmt: skip
        if slug in found:
            raise PointRefusedError(say(
                "what {first} and {second} read would be one file; name the two so that they "
                "differ in a letter or a digit", first=found[slug], second=one))  # fmt: skip
        found[slug] = one
    filed = _files(now, reviewer)[1]
    for one in reviewer.get("readers") or ():
        slug = reading_slug(str(one))
        if slug in filed and slug not in found:
            raise PointRefusedError(say(
                "{reader} has read for {reviewer} in round {round}, and what they wrote counts "
                "while the panel names them",
                reader=str(one), reviewer=reviewer["id"], round=now.number))  # fmt: skip
    return names


# ------------------------------------------------------------------------- in the file's lines


def _edited(typed: str, asked: Change, wanted: dict[str, Any]) -> str:
    """`typed`, a panel's file, as `wanted`, its line ends and every line that `asked` is not
    about as they were."""
    ends = "\r\n" if "\r\n" in typed else "\n"
    given = typed
    if not typed.endswith("\n"):
        typed += ends
    _read(typed.replace("\r\n", "\n"))
    before = _words(_loaded(typed))
    if before == _words(wanted):
        return given
    name = (asked.reviewer or "").strip()
    try:
        # One key at a time, and the file read again before the next: each moves the others.
        for key in _differ(before, _words(wanted), name):
            typed = _spliced(typed, _of_key(typed.replace("\r\n", "\n"), key, name, wanted), ends)
        after = _loaded(typed)
    except PointRefusedError:
        raise
    except (yaml.YAMLError, ContractError):
        after = None
    if after is None or _words(after) != _words(wanted):
        raise PointRefusedError(say(
            "the panel is laid out in a way this cannot change without changing more; change it "
            "in the file by hand"))  # fmt: skip
    return typed


def _loaded(text: str) -> dict[str, Any]:
    """The panel in `text`, as `_panel` reads its file: a day is text there, and none in YAML."""
    return structured(Path("panel.yaml"), text)


def _words(panel: dict[str, Any]) -> dict[str, Any]:
    """`panel` without the line end that a block ends in, or not, by where it stands in the file."""
    def bare(held: dict[str, Any]) -> dict[str, Any]:
        return {key: value.strip() if isinstance(value, str) else value
                for key, value in held.items()}  # fmt: skip

    return {**bare(panel), "reviewers": [bare(one) for one in panel["reviewers"]]}


def _named(panel: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((one for one in panel["reviewers"] if one["id"] == name), None)


def _differ(before: dict[str, Any], wanted: dict[str, Any], name: str) -> list[str]:
    """The keys that are to be otherwise: the panel's reason, and those of the reviewer `name`, or
    `id` alone where the reviewer comes or goes."""
    reason = ["rationale"] if before.get("rationale") != wanted.get("rationale") else []
    was, now = _named(before, name), _named(wanted, name)
    if was is None or now is None:
        return [*reason, *(["id"] if was != now else [])]
    return [*reason, *(key for key in _OF_REVIEWER if was.get(key) != now.get(key))]


def _of_key(text: str, key: str, name: str, wanted: dict[str, Any]) -> _Splice:
    """The change to one of the keys that `_differ` gives."""
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if key == "rationale":
        pairs = {one.value: (one, value) for one, value in root.value}
        if key in wanted:
            return _written(text, root, pairs, key, wanted[key], _KEYS)
        one, value = pairs[key]
        splice = _whole_lines(text, one.start_mark.index, _end(text, value))
        return _takes_no_remark(text, one.end_mark.index, value, splice)
    items, want = _value(root, "reviewers"), _named(wanted, name)
    node = next((one for one in items.value if _value(one, "id").value == name), None)
    if node is None:
        return _after(text, items, want)
    if items.flow_style or node.flow_style:
        raise PointRefusedError(say(
            "{reviewer} is written between brackets or braces; write it one `key: value` to a "
            "line first", reviewer=name))  # fmt: skip
    if want is None:
        dash = _dash(text, node)
        return _takes_no_remark(text, dash, node, _whole_lines(text, dash, _end(text, node)))
    pairs = {one.value: (one, value) for one, value in node.value}
    if key in want:
        return _written(text, node, pairs, key, want[key], _OF_REVIEWER)
    one, value = pairs[key]
    return _takes_no_remark(text, one.end_mark.index, value, _line_out(text, node, key))


def _takes_no_remark(text: str, start: int, node: yaml.Node, splice: _Splice) -> _Splice:
    """`splice`, which takes `node` out, unless a remark of the authors' would go with it: among
    its words, beside them or under them."""
    _holds_no_remark(text, start, node)
    end = max(splice.end, _line_end(text, _end(text, node)))
    found = text.find("#", _end(text, node), end)
    if found >= 0:
        raise PointRefusedError(say(
            "a comment on line {line} of the file stands with the words to take out, and would go "
            "with them; move it above them first",
            line=text.count("\n", 0, found) + 1))  # fmt: skip
    return splice


__all__ = ["BEFORE", "FILE", "NO_FILE", "STARTER", "Change", "Composed", "change", "composed"]
