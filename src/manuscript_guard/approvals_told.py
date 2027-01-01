"""`approve --json`: which authors have approved the paper as it is, whose approval is of an
earlier version, and what stands for the version they would approve now.

It says what `submit` says once it has made the pack, from the same place (`approvals.standing`),
before there is a pack. It writes nothing. Its schema is `contracts/schemas/approve.schema.json`.

A program that shows the paper and asks an author gives `fingerprint` back with their yes
(`approve --agreed`), and nothing is written where the text, the results or what `submit`
prints in their names has changed since. What they read is most often a document that was built,
so each is said to be of this version or not (`documents`): the fingerprint is of the sources,
and cannot tell that a page showed an old one. An approval is also of what `submit` prints in the
authors' names, which no document holds before the pack is made, so its words are here (`front`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.approvals import (
    UNREAD,
    Standing,
    Version,
    authors_of,
    name_of,
    path_of,
    standing,
    version_of,
)
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.said import say

SCHEMA = "manuscript-guard/approve/1"
#: What a built document says: the paper as it is, whose text and results are counted and its
#: title is not; an earlier version of it; the paper as it is, in a file another program has saved
#: since; or nothing that can be told.
CURRENT, EARLIER, EDITED, UNKNOWN = "current", "earlier", "edited", "unknown"
DOCUMENTS = ("manuscript.docx", "supplementary.docx", "manuscript.pdf", "supplementary.pdf")


def told(project: Project) -> dict[str, Any]:
    """The document."""
    from manuscript_guard.signing import author_as

    version = version_of(project)
    authors = authors_of(project)
    stands = [_standing(project, author, version) for author in authors]
    findings = given_as_findings([one.report.findings for one in stands])
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "project": str(project.root),
        "fingerprint": version.fingerprint,
        "documents": _documents(project, version),
        "front": [{"part": part, "text": text} for part, text in version.printed],
        "authors": [{
            "name": name_of(author),
            "as": author_as(project, author),
            "state": one.state,
            "approved_on": _field(one, "approved_on"),
            "note": _field(one, "note"),
            "came_by": (one.record or {}).get("came_by"),
            "file": one.path.relative_to(project.root).as_posix(),
            "findings": said,
        } for author, one, said in zip(authors, stands, findings, strict=True)],
    }  # fmt: skip


def as_json(said: dict[str, Any]) -> str:
    """What `approve --json` and `sign --json` print. In ASCII, for the reason `Report.to_json`
    gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)


def given_as_findings(groups: list[tuple[Finding, ...]]) -> list[list[dict[str, Any]]]:
    """The findings of each group as `check --json` gives a finding, with its key."""
    from manuscript_guard import columns
    from manuscript_guard.keys import keyed_json

    every = [finding for group in groups for finding in group]
    keyed = iter(keyed_json([one.keyed() for one in every],
                            columns.as_json(every, columns.on_disk)))  # fmt: skip
    return [[next(keyed) for _finding in group] for group in groups]


def _standing(project: Project, author: dict, version: Version) -> Standing:
    """`standing`, and one author's file that is no YAML said of that author: the others' stand."""
    try:
        return standing(project, author, version)
    except ContractError as exc:
        path = path_of(project, author)
        unread = Finding(gate="G0", code="schema-violation", path=path, message=say(
            "the approval of {author} cannot be read: {why}", author=name_of(author),
            why=str(exc)))  # fmt: skip
        return Standing(UNREAD, path, None, Report((unread,)))


def _field(one: Standing, name: str) -> str | None:
    value = (one.record or {}).get(name)
    return None if value is None else str(value)


def _documents(project: Project, version: Version) -> list[dict[str, str]]:
    build, made = project.path("build"), _made_of(project)
    return [{"file": _named(project, build / name), "version": _version(build / name, version)}
            for name in DOCUMENTS if name in made and (build / name).is_file()]  # fmt: skip


def _made_of(project: Project) -> set[str]:
    """The documents a build of the paper as it is makes. A supplement taken out of the paper
    leaves its document in the folder, which no build renews and `submit` does not pack: it was
    said to be of an `earlier` version for good (2027-01-01)."""
    from manuscript_guard.build.latex_values import entry_folders
    from manuscript_guard.gates.numbers import has_supplement
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if manuscript_format(folder) == LATEX:
        return {"manuscript.pdf", *(["supplementary.pdf"] if entry_folders(project)[1:] else [])}
    return {name for name in DOCUMENTS
            if name.startswith("manuscript.") or has_supplement(folder)}  # fmt: skip


def _version(document: Path, version: Version) -> str:
    from manuscript_guard.build.kept import _as_the_build_left_it
    from manuscript_guard.roundtrip import RoundTripError, stamp_of

    try:
        stamp = stamp_of(document)
    except RoundTripError:
        return UNKNOWN  # a PDF, or a document that cannot be opened
    if stamp is None:
        return UNKNOWN
    if stamp != version.document:
        return EARLIER
    return CURRENT if _as_the_build_left_it(document) else EDITED


def _named(project: Project, path: Path) -> str:
    inside = path.is_relative_to(project.root)
    return path.relative_to(project.root).as_posix() if inside else path.as_posix()


__all__ = ["SCHEMA", "as_json", "given_as_findings", "told"]
