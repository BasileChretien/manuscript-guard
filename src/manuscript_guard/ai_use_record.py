"""What the app's writing assistant did for the paper, kept as it happens, for the AI-use statement.

Every other record of a model's work is a file somebody asked for: a reading, a search. What an
assistant drafts goes into the text and leaves none, and the author is asked months later what it
was. So each conversation has a file in the paper's folder, `ai-use/<day>-<name>.yaml`
(`contracts/schemas/assistant-record.schema.json`), begun when its first message goes out and added
to when a change it proposed is accepted or refused. G4, `review --ai-use` and the statement read it
as they read the other seven kinds (`gates/ai_use.py`).

**The changes, not the talk** (Basile, 2026-12-26). It holds the day, the provider, the model asked
for and the one that answered, and of each change accepted what it was for, its file, its section,
the text proposed and how it was taken. Of the changes refused it holds how many there were. No
message is in it: co-authors open this folder, and what an author asked an assistant is their own.

**It is written before the text.** A change is recorded with a mark, `unfinished`, that holds the
digests of the file before and after it, and the words it puts in the place of which (`Unfinished`);
then the text is written; then `finished` takes the mark off, with those words. So a change is never
in the text without being here, whenever the engine stops, and one that did not get there can be
offered again.
`withdrawn` takes out one whose text could not be written, and only while it has the mark.

A file is replaced whole, under a lock, so two writers lose nothing of each other's and a crash
leaves the record as it was. One that is cut or changed by hand all the same is known by its seal.
Nothing is added to it, nobody writes over it, and G4 says so (`records`).

Nothing here calls a model, nor knows who does: what is written is what the caller gives. The caller
leaves a key of the person's out of it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import time
from collections.abc import Callable, Collection, Iterable
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts._schema import (
    ContractError,
    Unreadable,
    read_structured,
    validate,
)
from manuscript_guard.said import say

FOLDER = "ai-use"
_FAMILY = "manuscript-guard/assistant-record/"
SCHEMA = f"{_FAMILY}1"
SEAL = "record_sha256"
#: What a change can be for, in the authors' own words for it (`statement.PURPOSES`).
PURPOSES = ("drafting", "editing", "translation")
#: How a person took what the model proposed.
WHOLE, IN_PART, CHANGED = "as proposed", "in part", "changed"

_HEADER = (
    "# What the writing assistant did for this paper in one conversation, kept as it happened by\n"
    "# manuscript-guard, for the AI-use statement. It is not written by hand: a change made here\n"
    "# is known by the digest at its end.\n"
)
#: The name `begin` gives a record. A synced folder may add to it ("… (conflicted copy)").
_NAMED = re.compile(r"\d{4}-\d{2}-\d{2}-[0-9a-f]{8}\b")
#: A file another program holds for a moment, a virus scanner or a sync, is tried again.
_ATTEMPTS = 5
_PAUSE = 0.05


class AssistantRecordError(Exception):
    """The record could not be begun or added to, and nothing of it was changed."""


@dataclass(frozen=True)
class Unfinished:
    """The mark of a change whose text is not written yet: the SHA-256 of the file before it and
    after it; the computer that is writing it, by a digest and never by its name (`hold.computer`);
    and the passage it takes the place of, with the words the person accepted for it."""

    before: str
    after: str
    computer: str
    passage: str
    words: str


@dataclass(frozen=True)
class Change:
    """A change a person accepted."""

    #: One of `PURPOSES`.
    purpose: str
    #: The file of the text: a path in the project, whole or from its folder.
    file: Path | str
    #: The heading it stands under, and None before the first one.
    section: str | None
    #: What the model proposed, whatever the person made of it.
    proposed: str
    #: `WHOLE`, `IN_PART` or `CHANGED`.
    taken: str
    #: The model that proposed it, as the provider named it, where it did.
    answered: str | None = None
    unfinished: Unfinished | None = None


# ----------------------------------------------------------------------------- writing it


def begin(root: Path, *, provider: str, model: str, today: date | None = None) -> Path:
    """Begin the record of a conversation in the project at `root`, and give its file. Called
    before the first message goes out: where it raises, nothing may be sent, since nothing would
    say that it was."""
    day = (today or date.today()).isoformat()
    folder = root / FOLDER
    try:
        folder.mkdir(exist_ok=True)
        record = _free(folder, day)
        _put(record, {"schema": SCHEMA, "begun_on": day, "provider": provider, "model": model,
                      "answered": [], "changes": [], "refused": 0})  # fmt: skip
    except OSError as exc:
        raise AssistantRecordError(say(
            "{folder}/ cannot be written to ({reason}), so no record of the conversation could be "
            "begun", folder=FOLDER, reason=exc.strerror or str(exc))) from exc  # fmt: skip
    return record


def still(record: Path) -> None:
    """Raises where `record` is not there any more, or can no longer be gone by. Asked before each
    further message goes out, for the reason `begin` gives."""
    _sound(record)


def answered(record: Path, model: str | None) -> None:
    """A model answered under this name, or under none (None): then it is the one asked for, as far
    as anybody knows. Written once for each name, and called at an answer's first words: a
    conversation nobody answered is no use of a model (`Assisted.used`)."""

    def named(held: dict[str, Any]) -> dict[str, Any]:
        name = _line(model) or held["model"]
        return held if name in held["answered"] else {**held, "answered": [*held["answered"], name]}

    _add(record, named)


def accepted(record: Path, change: Change, *, today: date | None = None) -> str:
    """A person accepted `change`. Gives its name in the record, for `finished` or `withdrawn`."""
    name = secrets.token_hex(4)
    mark = change.unfinished
    row = {
        "id": name,
        "accepted_on": (today or date.today()).isoformat(),
        **({"answered": by} if (by := _line(change.answered)) else {}),
        "purpose": change.purpose,
        "file": _from_the_project(record.parent.parent, change.file),
        "section": change.section,
        "proposed": change.proposed,
        "taken": change.taken,
        **({"unfinished": asdict(mark)} if mark is not None else {}),
    }  # fmt: skip
    _add(record, lambda held: {**held, "changes": [*held["changes"], row]})
    return name


def refused(record: Path) -> None:
    """A person refused a change it proposed. There is no place for its text."""
    _add(record, lambda held: {**held, "refused": held["refused"] + 1})


def finished(record: Path, change: str) -> None:
    """The text of the change is written: its mark is taken off."""

    def settled(held: dict[str, Any]) -> dict[str, Any]:
        _marked(held, change, needed=False)
        return {**held, "changes": [
            {key: value for key, value in one.items() if key != "unfinished"}
            if one["id"] == change else one for one in held["changes"]]}  # fmt: skip

    _add(record, settled)


def withdrawn(record: Path, change: str) -> None:
    """The text of the change was not written, so it was not made: it is taken out. One whose text
    is written stays, whatever is done to the text later."""

    def without(held: dict[str, Any]) -> dict[str, Any]:
        _marked(held, change, needed=True)
        return {**held, "changes": [one for one in held["changes"] if one["id"] != change]}

    _add(record, without)


def _marked(held: dict[str, Any], change: str, *, needed: bool) -> None:
    found = next((one for one in held["changes"] if one["id"] == change), None)
    if found is None:
        raise ValueError(f"the record holds no change {change!r}")
    if needed and "unfinished" not in found:
        raise ValueError(f"the text of the change {change!r} is written, so its record stays")


def _add(record: Path, edit: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Read the record, change it and put it back, alone."""
    from manuscript_guard.record import RecordError, panel_lock

    try:
        with panel_lock(record):
            held = _sound(record)
            made = edit(held)
            if made != held:
                _put(record, made)
    except RecordError as exc:
        raise AssistantRecordError(str(exc)) from exc
    except OSError as exc:
        raise AssistantRecordError(say(
            "{record} cannot be written ({reason}), so nothing was added to it",
            record=_shown(record), reason=exc.strerror or str(exc))) from exc  # fmt: skip


def _sound(record: Path) -> dict[str, Any]:
    held = _found(record)
    if held is None:
        raise AssistantRecordError(
            say("{record} is not there any more, so nothing was added to it",
                record=_shown(record)))  # fmt: skip
    if held.why:
        raise AssistantRecordError(
            say("nothing was added to {record}: {why}", record=_shown(record),
                why=held.why))  # fmt: skip
    return held.holds


def _put(record: Path, document: dict[str, Any]) -> None:
    """Write `document` at `record`, sealed: whole, or not at all."""
    sealed = {**{key: value for key, value in document.items() if key != SEAL}, SEAL: ""}
    sealed[SEAL] = _seal(sealed)
    wrong = validate(sealed, "assistant-record", record).findings
    if wrong:
        raise ValueError(f"not a record of the writing assistant's: {wrong[0].message}")
    data = _text(sealed).encode("utf-8")
    if record.exists() and not os.access(record, os.W_OK):
        raise PermissionError(13, "it is read-only", str(record))
    # Its name begins with a dot and ends in no `.yaml`, so that no reader takes it for a record.
    made = record.with_name(f".{record.stem}.{secrets.token_hex(4)}.tmp")
    try:
        with open(made, "xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if record.exists():
            shutil.copymode(record, made)
        _replace(made, record)
    finally:
        with contextlib.suppress(OSError):
            made.unlink()


def _replace(made: Path, record: Path) -> None:
    for _attempt in range(1, _ATTEMPTS):
        try:
            os.replace(made, record)
            return
        except OSError:
            time.sleep(_PAUSE)
    os.replace(made, record)


def _free(folder: Path, day: str) -> Path:
    """A name nothing has. No number: two computers that share the folder would both take it."""
    while True:
        record = folder / f"{day}-{secrets.token_hex(4)}.yaml"
        if not record.exists():
            return record


def _from_the_project(root: Path, file: Path | str) -> str:
    """A file from the project's folder. No path of the person's computer goes in a record: one
    outside the project is given by its name alone."""
    path = Path(os.path.realpath(root / file))
    base = Path(os.path.realpath(root))
    return path.relative_to(base).as_posix() if path.is_relative_to(base) else path.name


class _Readable(yaml.SafeDumper):
    """A text of several lines as somebody reads one, each on a line of its own."""


def _lines(dumper: yaml.SafeDumper, text: str) -> yaml.Node:
    style = "|" if "\n" in text else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style=style)


_Readable.add_representer(str, _lines)


def _text(document: dict[str, Any]) -> str:
    """The file's text. What a model wrote can hold anything, and a line separator inside a block
    is read back as something else: where the readable form does not give the same words again, each
    such character is written by its number."""
    for form, as_they_are in ((_Readable, True), (yaml.SafeDumper, False)):
        text = _HEADER + yaml.dump(document, Dumper=form, sort_keys=False,
                                   allow_unicode=as_they_are, width=88)  # fmt: skip
        with contextlib.suppress(yaml.YAMLError):
            if yaml.safe_load(text) == document:
                return text
    raise ValueError("the change holds a text that YAML does not give back as it was")


def _seal(document: dict[str, Any]) -> str:
    said = json.dumps({key: value for key, value in document.items() if key != SEAL},
                      sort_keys=True, ensure_ascii=True)  # fmt: skip
    return hashlib.sha256(said.encode("ascii")).hexdigest()


def _is_sealed(document: dict[str, Any]) -> bool:
    try:
        return document.get(SEAL) == _seal(document)
    except TypeError:  # keys of two kinds, which somebody typed
        return False


# ----------------------------------------------------------------------------- reading it


@dataclass(frozen=True)
class Found:
    """A record in the paper's folder."""

    path: Path
    #: What it holds, where it can be read, whether or not it is as it was written.
    holds: dict[str, Any] = field(default_factory=dict)
    #: Why it cannot be gone by, and empty where it can.
    why: str = ""
    #: It is whole, and holds what a later version of the package writes.
    later: bool = False

    @property
    def conversation(self) -> str:
        """What two copies of one conversation's record share: the name `begin` gave it, to which a
        synced folder adds its own words."""
        named = _NAMED.search(self.path.name)
        return named.group() if named else self.path.name


#: What marks a change whose text is not written yet.
_MARK = "unfinished"


def marked(root: Path) -> list[Found]:
    """Those of `records` that hold a change whose text may not be written. One that says so nowhere
    is not parsed: a paper that is opened asks this of each, and a long one takes half a second."""
    return _records(root, lambda path: _MARK.encode() in _bytes(path))


def records(root: Path) -> list[Found]:
    """Each record of the project at `root`, by its name, the damaged ones too. A YAML file that
    neither has a record's name nor says that it is one is the author's own."""
    return _records(root)


def _records(root: Path, which: Callable[[Path], bool] = lambda _path: True) -> list[Found]:
    folder = root / FOLDER
    if not folder.is_dir():
        return []
    found = [_found(path) for path in sorted(folder.glob("*.yaml")) if which(path)]
    return [one for one in found if one is not None
            and (_NAMED.match(one.path.name) or _form(one.holds).startswith(_FAMILY))]  # fmt: skip


def _bytes(path: Path) -> bytes:
    """What a record holds; where it cannot be read, the mark, so that it is looked at."""
    try:
        return path.read_bytes()
    except OSError:
        return _MARK.encode()


def _found(path: Path) -> Found | None:
    """The record at `path`, and None where there is no file."""
    try:
        document = _read(path)
    except ContractError as exc:
        # The first line of what the parser says: where it stopped, and not the text around it.
        said = str(exc).removeprefix(f"{path}: ").splitlines()[0]
        return Found(path, why=say("it cannot be read ({reason})", reason=said))
    if document is None and not path.exists():
        return None
    holds = document if isinstance(document, dict) else {}
    form = _form(holds)
    if not form.startswith(_FAMILY):
        return Found(path, holds, say("it holds no record"))
    later = form != SCHEMA and re.fullmatch(rf"{_FAMILY}\d+", form) is not None
    if not later and not _is_sealed(holds):
        return Found(path, holds, say("it was cut short or changed since it was written"))
    if later or validate(holds, "assistant-record", path).findings:
        # Sealed, so it is as it was written: a field this version has not is a later one's.
        return Found(path, holds, say("a later version of manuscript-guard wrote it, and this one "
                                      "does not read all of it"), later=True)  # fmt: skip
    return Found(path, holds)


def _read(path: Path) -> object:
    for _attempt in range(1, _ATTEMPTS):
        try:
            return read_structured(path)
        except Unreadable as exc:
            if not isinstance(exc.__cause__, OSError):
                raise
            time.sleep(_PAUSE)
    return read_structured(path)


def _form(holds: dict[str, Any]) -> str:
    form = holds.get("schema")
    return form if isinstance(form, str) else ""


def _shown(record: Path) -> str:
    return f"{record.parent.name}/{record.name}"


@dataclass(frozen=True)
class Taken:
    """A change a person accepted, as a record says it: all but its text."""

    #: Its name in the record.
    name: str | None = None
    #: The model that proposed it, where the record says.
    answered: str | None = None
    purpose: str | None = None
    how: str | None = None
    unfinished: bool = False


@dataclass(frozen=True)
class Assisted:
    """What came of a conversation, in numbers."""

    #: Each model that answered, as the provider named it, or as it was asked for where it did not.
    answered: tuple[str, ...] = ()
    changes: tuple[Taken, ...] = ()
    refused: int = 0
    #: This is the part of one model (`of`), and another answered too: a refused change, and an
    #: accepted one that names no model, may be of either.
    shared: bool = False

    @property
    def purposes(self) -> tuple[str, ...]:
        """What the changes that were accepted were for, in the order of `PURPOSES`."""
        what_for = {one.purpose for one in self.changes}
        return tuple(one for one in PURPOSES if one in what_for)

    @property
    def whole(self) -> int:
        return self._taken(WHOLE)

    @property
    def in_part(self) -> int:
        return self._taken(IN_PART)

    @property
    def changed(self) -> int:
        return self._taken(CHANGED)

    @property
    def unfinished(self) -> int:
        """How many of those accepted still have the mark: they count, since the person did."""
        return sum(one.unfinished for one in self.changes)

    @property
    def accepted(self) -> int:
        return self.whole + self.in_part + self.changed

    @property
    def used(self) -> bool:
        """A model answered. Where a provider refused every message, or could not be reached,
        there is a record and nothing was used."""
        return bool(self.answered or self.accepted or self.refused)

    def _taken(self, how: str) -> int:
        return sum(one.how == how for one in self.changes)

    def of(self, names: Collection[str]) -> Assisted:
        """What came of it from the model of these names. A change that says no model is of each
        that answered: which it was cannot be told, and left out it would be in no sentence."""
        return replace(
            self, answered=tuple(one for one in self.answered if one in names),
            changes=tuple(one for one in self.changes
                          if one.answered is None or one.answered in names),
            shared=any(one not in names for one in self.answered))  # fmt: skip


def assisted(copies: Iterable[dict[str, Any]]) -> Assisted:
    """What one conversation came to, from what its record holds, and each copy of it. One that is
    not as it was written says what it still can. A change is counted once, by its name; of the
    refused, which have none, the copy that has the most is gone by."""
    names: dict[str, None] = {}
    changes: dict[object, Taken] = {}
    refused_ = 0
    for holds in copies:
        rows = [one for one in _list(holds.get("changes")) if isinstance(one, dict)]
        for row in rows:
            one = Taken(_line(row.get("id")), _line(row.get("answered")), _line(row.get("purpose")),
                        _line(row.get("taken")), "unfinished" in row)  # fmt: skip
            changes.setdefault(one.name or object(), one)
        said = (*_list(holds.get("answered")), *(row.get("answered") for row in rows))
        names |= dict.fromkeys(name for one in said if (name := _line(one)))
        count = holds.get("refused")
        if isinstance(count, int) and not isinstance(count, bool):
            refused_ = max(refused_, count)
    return Assisted(tuple(names), tuple(changes.values()), refused_)


def _line(value: object) -> str | None:
    """A text on one line, as the paper prints a name, and None where it says nothing."""
    return (" ".join(value.split()) or None) if isinstance(value, str) else None


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


__all__ = [
    "CHANGED", "FOLDER", "IN_PART", "PURPOSES", "SCHEMA", "WHOLE", "Assisted",
    "AssistantRecordError", "Change", "Found", "Taken", "Unfinished", "accepted", "answered",
    "assisted", "begin", "finished", "records", "refused", "withdrawn",
]  # fmt: skip
