"""`literature/exceptions.yaml`: the cited works whose document cannot be stored, and why.

A co-author asked whether a cited work says what a sentence says needs the work, and the
checker page shows its cited page (`checking/pages.py`). So every cited work is gathered
before the pages go out (Basile, 2026-12-11): `sync-sources` takes each one it can, the author
saves the rest by hand, and a work nobody can get is written here, with

* the reason, one of `REASONS`, and a note in the author's own words;
* what stands in for it on the co-author's page (`instead`): its stored abstract, a secondary
  work that reports it and whose copy is stored, the author's own copy of the cited words in a
  file, or nothing;
* the person who says so (`by`), and the day. An agent may draft the entry and name itself in
  `entered_by`; a model's name may not sign it, and an entry nobody has signed counts as none.

It is the author's file: no command writes it. What `sync-sources` tried for each work it
could not get is in its own record, `literature/sources.yaml` (`copies.read_wanted`), and is
shown beside the exception. Kept apart from `attested.yaml`, which holds values read in such a
source: a work cited for what it says carries no value.

A work whose entry in references.bib is `@software` or `@dataset` needs neither a copy nor an
exception: it is a program or data, not a text to hold a sentence to (`needs_a_copy`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.findings import Finding, Report
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import say
from manuscript_guard.signatures import names_a_model

FILE = "exceptions.yaml"
SCHEMA = "manuscript-guard/exceptions/1"
GATE = "G7"

#: Each reason a document cannot be had, as the page says it.
REASONS = {
    "paywalled": "no author has access to it",
    "print-only": "it exists only in print",
    "gone": "it was withdrawn, and no archived copy was found",
    "restricted": "it is confidential, or may not be shared",
    "personal-communication": "it is a personal communication, and nothing written exists",
    "other": "",
}
#: What stands in for the document on the co-author's page.
ABSTRACT = "abstract"
SECONDARY = "secondary"
EXCERPT = "excerpt"
NOTHING = "nothing"
#: The kinds of entry whose work is a program or data, not a text (Basile, 2026-12-11).
NEEDS_NONE = frozenset({"software", "dataset"})
#: A place held for a signer's name, not a name: "TBD", "TODO", "<author>", "[name]", "?", "-",
#: and "NA", R's and the spreadsheets' not-available marker, in every case but "Na", a name
#: (rounds 2 of #1051 and 1 of #1066).
_PLACE_HELD = re.compile(
    r"(?i:<[^>]*>|\[[^\]]*\]|tbd|tba|todo|xxx+|n/a|none|unknown)|NA|na|nA|\?+|-+"
)


@dataclass(frozen=True)
class Excepted:
    """One work's exception, as the file writes it."""

    key: str
    reason: str
    note: str
    instead: str
    by: str
    signed_on: str
    entered_by: str = ""
    secondary: str = ""
    passage: str = ""
    file: str = ""

    @property
    def signed(self) -> bool:
        """Whether a person signs it: a name, and not a model's, nor a place held for one
        ("TBD", "<author>": round 1 of #1051)."""
        name = (self.by or "").strip()
        return bool(name) and not names_a_model(name) and not _PLACE_HELD.fullmatch(name)

    def why(self) -> str:
        """The reason in words, then the author's note."""
        said = REASONS.get(self.reason, "")
        return f"{said[:1].upper()}{said[1:]}. {self.note}" if said else self.note


@dataclass(frozen=True)
class Exceptions:
    """The file's entries by key, the first of two that share one, and what reading it found."""

    works: dict[str, Excepted] = field(default_factory=dict)
    report: Report = field(default_factory=Report)
    path: Path | None = None


def _a_day(text: str) -> bool:
    """Whether `text`, YYYY-MM-DD by the schema, is a day of the calendar."""
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def exceptions_path(project) -> Path:
    return project.path("literature") / FILE


def read_exceptions(project) -> Exceptions:
    """The exceptions the author wrote. None is required: the file need not exist. One the schema
    refuses is said (G0), and none of its entries counts; a second entry for one work is said, and
    the first counts."""
    path = exceptions_path(project)
    try:
        document = read_structured(path)
    except ContractError as exc:
        return Exceptions(report=Report((Finding(
            gate="G0", code="schema-violation", message=str(exc), path=path,
            hint="see the exceptions schema"),)), path=path)  # fmt: skip
    if document is None:
        return Exceptions(path=path)
    report = validate(document, "exceptions", path)
    if not report.ok or not isinstance(document, dict):
        return Exceptions(report=report, path=path)
    # The schema's pattern holds the form; a day the calendar lacks, quoted, passes it (round 2
    # of #1051), and is refused as the schema refuses: no entry counts.
    no_day = tuple(Finding(
        gate="G0", code="schema-violation", path=path,
        message=say("works/{index}/signed_on: {day} is no day of the calendar", index=index,
                    day=repr(entry["signed_on"])),
        hint="give the day the person signed, as YYYY-MM-DD",
    ) for index, entry in enumerate(document.get("works") or ())
        if not _a_day(str(entry["signed_on"])))  # fmt: skip
    if no_day:
        return Exceptions(report=report.with_findings(*no_day), path=path)
    works: dict[str, Excepted] = {}
    for entry in document.get("works") or ():
        key = str(entry["key"])
        if key in works:
            report = report.with_findings(Finding(
                gate="G0", code="duplicate-key", path=path,
                message=say("@{key} has two entries in {file}", key=key, file=FILE),
                hint="keep one entry for each work: the first is read, and the second is not",
            ))  # fmt: skip
            continue
        works[key] = Excepted(
            key=key,
            reason=str(entry["reason"]),
            note=" ".join(str(entry["note"]).split()),
            instead=str(entry["instead"]),
            by=str(entry.get("by") or "").strip(),
            signed_on=str(entry["signed_on"]),
            entered_by=str(entry.get("entered_by") or "").strip(),
            secondary=str(entry.get("secondary") or ""),
            passage=" ".join(str(entry.get("passage") or "").split()),
            file=str(entry.get("file") or "").strip(),
        )
    return Exceptions(works, report.with_counts(source_exceptions=len(works)), path)


def needs_a_copy(key: str, record: dict[str, str] | None) -> bool:
    """Whether a cited work needs a stored copy or an exception: not a `@software` or `@dataset`
    entry, nor the toolkit's own, which the build adds."""
    from manuscript_guard import software

    if key == software.KEY:
        return False
    return str((record or {}).get("type") or "").lower() not in NEEDS_NONE


def inside_literature(project, name: str) -> Path | None:
    """The path an exception's `file` names, from `literature/`; None for one outside it,
    which one named on another computer is, by its name: resolving it would look for it."""
    if other_computer(name, project.root):
        return None
    root = project.path("literature").resolve()
    path = (root / name).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path


__all__ = ["ABSTRACT", "EXCERPT", "FILE", "NEEDS_NONE", "NOTHING", "REASONS", "SCHEMA",
           "SECONDARY", "Excepted", "Exceptions", "exceptions_path", "inside_literature",
           "needs_a_copy", "read_exceptions"]  # fmt: skip
