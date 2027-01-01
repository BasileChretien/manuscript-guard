"""The `lit.` namespace: numbers taken from published work.

Two files feed it. `ledger.yaml` holds values extracted from a source the toolkit stored,
and `attested.yaml` holds values the author read in a source that could not be retrieved.
They are separate files on purpose: keeping author-attested numbers in their own place
means the set resting on a person's word rather than a stored artefact can be reviewed at
a glance, instead of being buried among hundreds of ledger rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import (
    ContractError,
    read_structured,
    refused_items,
    validate,
)
from manuscript_guard.contracts.values import (
    ATTESTED,
    LITERATURE,
    DisplayError,
    Value,
    derive_display,
)
from manuscript_guard.findings import Finding, Report, merge_all
from manuscript_guard.said import say

LEDGER_FILE = "ledger.yaml"
ATTESTED_FILE = "attested.yaml"

FULL_TEXT = "full-text"
ABSTRACT_ONLY = "abstract-only"
USER_ATTESTED = "user-attested"


@dataclass(frozen=True)
class Literature:
    values: dict[str, Value]
    root: Path
    #: The key of each entry the schema refused, with the file it is in: a binding to one is
    #: said to rest on a refused entry, and not on a key that does not exist (HTA B1).
    refused: dict[str, str] = field(default_factory=dict)

    def get(self, key: str) -> Value | None:
        return self.values.get(key)

    def by_depth(self, depth: str) -> tuple[Value, ...]:
        return tuple(v for v in self.values.values() if (v.detail or {}).get("depth") == depth)


def _add(
    values: dict[str, Value],
    owner: dict[str, Path],
    entry: dict,
    origin: str,
    depth: str,
    path: Path,
    reports: list[Report],
) -> None:
    key = entry["key"]
    if key in owner:
        reports.append(
            Report(
                (
                    Finding(
                        gate="G0",
                        code="duplicate-key",
                        message=say("literature key {key} is defined twice", key=repr(key)),
                        path=path,
                        context=f"also defined in {owner[key].name}",
                        hint="a key may live in the ledger or in attested.yaml, not both",
                    ),
                )
            )
        )
        return
    try:
        display = derive_display(key, entry["value"], entry.get("display"), entry.get("digits"))
    except DisplayError as exc:
        reports.append(
            Report((Finding(gate="G0", code="no-display", message=str(exc), path=path),))
        )
        return
    owner[key] = path
    values[key] = Value(
        key=key,
        value=entry["value"],
        display=display,
        origin=origin,
        source=path,
        unit=entry.get("unit"),
        quoted=True,
        detail={**entry, "depth": depth},
    )


def _valid_entries(
    path: Path, schema: str, reports: list[Report], refused: dict[str, str]
) -> list[dict]:
    """The entries of one file the schema takes, its findings added to `reports`. An entry it
    refuses is left out alone, and its key, where it has one, goes in `refused` under the
    file's name; where the file itself is refused, every entry is. One entry refused used to
    leave the whole file out, and every key of it was said not to exist (HTA B1)."""
    document = read_structured(path)
    if document is None:
        return []
    report = validate(document, schema, path)
    reports.append(report)
    entries: Any = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        return []
    left_out = set() if report.ok else refused_items(document, schema)
    valid = []
    for index, entry in enumerate(entries):
        if left_out is not None and index not in left_out:
            valid.append(entry)
        elif isinstance(entry, dict) and isinstance(entry.get("key"), str):
            refused.setdefault(entry["key"], path.name)
    return valid


def attested_as_printed(literature_dir: Path) -> list[tuple[str, str]]:
    """The key of each value of attested.yaml and what the paper prints for it, by key. None of
    an entry that is refused, which nothing prints, or of a file that cannot be read: what is
    wrong with either is `load_literature`'s to say."""
    path = literature_dir / ATTESTED_FILE
    values: dict[str, Value] = {}
    owner: dict[str, Path] = {}
    try:
        entries = _valid_entries(path, "attested", [], {})
    except ContractError:
        return []
    for entry in entries:
        _add(values, owner, entry, ATTESTED, USER_ATTESTED, path, [])
    return sorted((key, value.display) for key, value in values.items())


def load_literature(literature_dir: Path) -> tuple[Literature, Report]:
    """Read ledger.yaml and attested.yaml. Neither is required; a project may cite nothing."""
    reports: list[Report] = []
    values: dict[str, Value] = {}
    owner: dict[str, Path] = {}
    refused: dict[str, str] = {}

    ledger_path = literature_dir / LEDGER_FILE
    for entry in _valid_entries(ledger_path, "ledger", reports, refused):
        _add(values, owner, entry, LITERATURE, entry["depth"], ledger_path, reports)

    attested_path = literature_dir / ATTESTED_FILE
    for entry in _valid_entries(attested_path, "attested", reports, refused):
        _add(values, owner, entry, ATTESTED, USER_ATTESTED, attested_path, reports)

    literature = Literature(values, literature_dir,
                            {key: file for key, file in refused.items() if key not in values})
    merged = merge_all(reports).with_counts(
        literature_values=len(values),
        literature_full_text=len(literature.by_depth(FULL_TEXT)),
        literature_abstract_only=len(literature.by_depth(ABSTRACT_ONLY)),
        literature_attested=len(literature.by_depth(USER_ATTESTED)),
    )
    return literature, merged
