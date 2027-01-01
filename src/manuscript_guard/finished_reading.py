"""A person's reading of the manuscript, filed whole and sealed in one write: `review --finished`,
and `reading/finish` for a front end.

By hand it takes two commands with a file typed between them: `review --record` writes the record
with the digests of the text as it then stands, and `review --seal` looks for each quote and seals
it. A front end holds the reading until the person says it is finished, and gives it here with the
digest of the text they were shown. The record is the one those two commands would have filed.

**A text that has another digest by now is refused.** Filed with the old digest, the reading would
count for nothing in its round, and a round takes one reading of each reader: they would have to
read again in the next. Filed with the new one, it would say that they read what they did not.

A seal is written once. So a caller can first ask what would be found of each quote (`look`), and
nothing is written then. No message repeats a word of the reading, as a front end's log keeps
messages: it names the place (`findings/1/finding`). A FILE that is no YAML is the exception, shown
by its line to whoever typed it; a front end gives none.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from manuscript_guard.contracts import Project
from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.record import MAX_READER_NAME, NOT_PRINTED, RecordError, _quotes_read
from manuscript_guard.said import say
from manuscript_guard.text_files import TextChangedError, TextNotWrittenError

SCHEMA = "finished-reading"
#: What stands at the head of a record filed so.
HEADER = (
    "# Filed by `manuscript-guard review --finished` as the reader named below gave it.\n"
    "# Answer each major finding by adding `resolution:` (what was done) or `overridden:`\n"
    "# (why it was not) to it. Nothing else here is yours to edit: `reading_sha256` seals\n"
    "# what the reader wrote, and a second reading is a further round.\n"
)
#: What became of a finding's quote, for a program.
FOUND, NOT_FOUND, TOO_SHORT = "found", "not-found", "too-short"
#: A finding's words that may be left out, or be empty, which is the same.
_OPTIONAL = ("where", "quote", "ask", "missing")


class NotFiledError(ContractError):
    """The reading cannot be filed as it was given, and nothing was."""


@dataclass(frozen=True)
class Finished:
    """What was filed at `path`, or would be where `filed` is false; and what the seal says of
    its quotes, where any was looked for."""

    path: Path
    filed: bool
    record: dict[str, Any]
    said: str

    def findings(self) -> list[dict[str, Any]]:
        """Each finding's id, and what became of its quote: `words` is how many a quote too
        short to be looked for holds."""
        from manuscript_guard.anchoring import too_short

        anchored = set((self.record.get("quotes") or {}).get("anchored") or ())
        told = []
        for finding in self.record["findings"]:
            quote, words = None, None
            if finding["id"] in anchored:
                quote = FOUND
            elif "quote" in finding:
                words = too_short(finding)
                quote = NOT_FOUND if words is None else TOO_SHORT
            told.append({"id": finding["id"], "quote": quote, "words": words})
        return told

    def not_printed(self) -> str | None:
        """Why the text could not be made as the build prints it, where it could not: a quote
        with a printed number in it is then not found, and nobody could look for it."""
        at = self.said.find(NOT_PRINTED)
        return self.said[at:] if at >= 0 else None


def finish(
    project: Project, given: Any, *, look: bool = False, today: date | None = None
) -> Finished:
    """File `given`, a finished reading, and seal it; with `look`, say only what would be."""
    from manuscript_guard.gates.review import panel_path, reading_digest, reading_path
    from manuscript_guard.panel.run import _dump, _write_new
    from manuscript_guard.record import _ensure_panel, _name_reader, panel_lock

    _is_one(given)
    number, reviewer, reader = given["round"], given["reviewer"], given["reader"].strip()
    _names_a_file(reader)
    path = reading_path(project, number, reviewer, reader)
    if path.exists():
        raise _there_already(path, number)
    _is_on_the_panel(project, given)
    _is_the_text(project, given)
    record = _record(project, given, reader, today or date.today())
    quotes, said = _quotes_read(project, record)
    if quotes is not None:
        record["quotes"] = quotes
    record["reading_sha256"] = reading_digest(record)
    if not validate(record, "review", path).ok:  # pragma: no cover - the schemas agree
        raise NotFiledError(say("the record would not fit its schema, so nothing was filed"))
    _keeps_its_words(record)
    _is_the_text(project, given)
    if look:
        return Finished(path, False, record, said)
    held = panel_path(project, number)
    try:
        with panel_lock(held):
            _is_the_text(project, given)  # another program may have been waited for
            _ensure_panel(project, number, reviewer, _remit(given), today or date.today())
            record["reader"] = record["reviewed_by"] = _name_reader(held, reviewer, reader)
        _write_new(path, HEADER + _dump(record))
    except FileExistsError:
        raise _there_already(path, number) from None
    except RecordError as error:
        raise TextNotWrittenError(str(error)) from None
    except OSError as error:
        raise TextNotWrittenError(say(
            "{file} could not be written ({why}), so nothing was filed", file=path.name,
            why=error.strerror or "refused")) from None  # fmt: skip
    return Finished(path, True, record, said)


def _is_one(given: Any, schema: str = SCHEMA) -> None:
    """`given` has the form of a finished reading, or the first place where it has not."""
    if not isinstance(given, dict) or given.get("schema") != f"manuscript-guard/{schema}/1":
        raise NotFiledError(say(
            "this is not a finished reading: its `schema` is manuscript-guard/{schema}/1",
            schema=schema))  # fmt: skip
    report = validate(given, schema, Path(f"{schema}.json"))
    # A whole number to JSON Schema is `9.0` too, which would be part of the files' names.
    if report.ok and type(given.get("round", 1)) is int:
        _is_writable(given)
        return
    message = report.findings[0].message if report.findings else "round: "
    where, _, said = message.partition(": ")
    raise NotFiledError(message if said.endswith("is a required property") else say(
        "{where} is not what a finished reading holds there", where=where))  # fmt: skip


def _is_writable(given: dict[str, Any]) -> None:
    """No word holds half of a character, which JSON can and no file."""
    for where, words in _places(given):
        try:
            str(words).encode("utf-8")
        except UnicodeEncodeError:
            raise NotFiledError(say("{where} holds half of a character", where=where)) from None


def _names_a_file(reader: str) -> None:
    from manuscript_guard.gates.review import reading_slug

    slug = reading_slug(reader)
    if not slug:
        raise NotFiledError(say(
            "`reader` becomes part of a file's name, so it needs a letter or a digit"))  # fmt: skip
    if len(slug.encode("utf-8")) > MAX_READER_NAME:
        raise NotFiledError(say(
            "`reader` becomes part of a file's name, and this one is over {most} bytes; name the "
            "reader more shortly", most=MAX_READER_NAME))  # fmt: skip


def _is_on_the_panel(project: Project, given: dict[str, Any]) -> None:
    """The panel can be read, and has the reviewer or can be given them. It writes nothing."""
    from manuscript_guard.gates.review import panel_path, panels
    from manuscript_guard.record import _joining

    number, held = given["round"], panel_path(project, given["round"])
    last = max((round_number for round_number, _path in panels(project)), default=0)
    if number > last + 1:
        # A slip in the number would make a panel of its own, with rounds missing before it.
        raise NotFiledError(say("round {round} cannot begin: the last is round {last}",
                                round=number, last=last) if last else say(
            "round {round} cannot begin: no round has yet", round=number))  # fmt: skip
    try:
        if held.exists() and not validate(read_structured(held), "panel", held).ok:
            raise ContractError(held.name)
        _joining(project, number, given["reviewer"], _remit(given))
    except ContractError:
        raise NotFiledError(say(
            "{file} cannot be read as a panel; `manuscript-guard check` says why. Put that right "
            "first", file=held.name)) from None  # fmt: skip
    except RecordError:
        raise NotFiledError(say(
            "{reviewer} is on no panel up to round {round}: say in `remit` what they look at",
            reviewer=given["reviewer"], round=number)) from None  # fmt: skip


def _is_the_text(project: Project, given: dict[str, Any]) -> None:
    from manuscript_guard.gates.review import manuscript_digest

    if manuscript_digest(project) != given["manuscript_sha256"]:
        raise TextChangedError(say(
            "the manuscript has changed since it was read, so nothing was filed. Read what "
            "changed, and finish the reading again"))  # fmt: skip


def _remit(given: dict[str, Any]) -> str:
    return given.get("remit", "").strip()


def _record(project: Project, given: dict[str, Any], reader: str, today: date) -> dict[str, Any]:
    """The review record, as `review --record` writes one, with the findings in it."""
    from manuscript_guard.gates.review import file_digests

    summary, number = given.get("summary", ""), given["round"]
    return {
        "schema": "manuscript-guard/review/1", "round": number, "reviewer": given["reviewer"],
        "reader": reader, "reviewed_by": reader, "reviewed_on": today.isoformat(),
        "manuscript_sha256": given["manuscript_sha256"],
        "file_sha256": dict(sorted(file_digests(project).items())), "verdict": given["verdict"],
        **({"summary": summary} if summary.strip() else {}),
        "findings": [
            {"id": f"r{number}-{index:02d}", "severity": finding["severity"],
             **{key: finding[key] for key in _OPTIONAL if finding.get(key, "").strip()},
             "finding": finding["finding"]}
            for index, finding in enumerate(given["findings"], start=1)
        ],
    }  # fmt: skip


def _keeps_its_words(record: dict[str, Any]) -> None:
    """The record says what the reader said once it is a file: YAML writes U+0085, for one, as it
    is, and in most places reads it back as the end of a line."""
    import yaml

    from manuscript_guard.panel.run import _dump

    try:
        kept = dict(_places(yaml.safe_load(_dump(record))))
    except yaml.YAMLError:
        kept = {}
    for where, words in _places(record):
        if kept.get(where) != words:
            raise NotFiledError(say(
                "{where} holds a character that a record would not keep as it is, such as a "
                "line's end from another system; take it out", where=where))  # fmt: skip


def _places(node: Any, at: str = "") -> Iterator[tuple[str, Any]]:
    """Each value of a document that holds no other, with its place in it."""
    held = (node.items() if isinstance(node, dict)
            else enumerate(node) if isinstance(node, list) else None)  # fmt: skip
    if not held:
        yield at.removeprefix("/"), node
        return
    for key, value in held:
        yield from _places(value, f"{at}/{key}")


def _there_already(path: Path, number: int) -> NotFiledError:
    return NotFiledError(say(
        "{file} is in round {round} already, and a reading is filed once: a second one by the "
        "same reader is a further round", file=path.name, round=number))  # fmt: skip


__all__ = ["Finished", "NotFiledError", "finish"]
