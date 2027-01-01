"""Each author's approval, tied to the manuscript they approved.

"All authors approved the final manuscript" is a sentence of the covering letter, and
true or not. So an author's approval is recorded where it can be held to something:
`manuscript-guard approve --as <author>` writes `approvals/<author>.yaml`, one file per
author, with the digest of what decides the built document, the prose, the results and the
values taken from the literature, as `check` reads it to say a build is current
(`gates.review.document_digest`), and the digest of what `submit` prints in the authors'
names, the title page, the CRediT statement and the declarations (`front_digest`). An
approval is a person's statement, so the hooks put to the person an agent's attempt to write
one.

`submit` then says which authors have not approved, and which approved a manuscript that has
changed since. It warns and does not refuse: whether to send without an approval is the
corresponding author's decision, and an approval given by e-mail is still one.

A program that shows the author the paper and asks them, as the desktop app does, gives back
the `fingerprint` of what it showed (`Version`), and nothing is written where the paper has
changed since. A co-author without the toolkit approves on their checker page, and `checker import`
writes the approval, of the version that page showed (`checking/approving.py`). `standing` says
where an author's approval stands, for `submit` and for what `approve --json` prints
(`approvals_told.py`).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.said import say

DIRECTORY = "approvals"
SCHEMA = "manuscript-guard/approval/1"

#: Where an author's approval stands: it is of the paper as it is; there is none; it is of an
#: earlier version; or the file that would hold it is another author's.
APPROVED, NONE, EARLIER, ANOTHER = "approved", "none", "earlier", "another"
#: The file is there and is no approval that can be read.
UNREAD = "unread"


def front_of(project: Project) -> tuple[tuple[str, str], ...]:
    """What `submit` prints in the authors' names, each part by its name: the title page but for
    its word counts, which the manuscript decides, the CRediT statement and the declarations
    (round 1 of #284: a new title, or an author added, left every approval of the old one
    standing). What none of them prints, a role named to sign a warning, is not here and stales
    nothing (round 1 of #355). A part that cannot be built from the data, with no `authors.yaml`
    or a field it needs missing, is an empty part."""
    from manuscript_guard.build.submission import (
        SubmissionError,
        credit_statement,
        declarations,
        printed_front,
    )

    parts = []
    for name, part in (("title_page", printed_front), ("credit", credit_statement),
                       ("declarations", declarations)):  # fmt: skip
        try:
            printed = part(project)
        except (SubmissionError, KeyError, TypeError, AttributeError, IndexError):
            printed = ""
        parts.append((name, printed))
    return tuple(parts)


def _digest_of(front: tuple[tuple[str, str], ...]) -> str:
    digest = hashlib.sha256()
    for _name, printed in front:
        # Kept apart, so that text moved from one part to the next is a change.
        digest.update(printed.encode("utf-8", "surrogatepass") + b"\x00")
    return digest.hexdigest()


def fingerprint_of(digests: Mapping[str, str]) -> str:
    """What stands for a version, by all that an approval of it holds (`Version.digests`): each
    digest with its name, in whatever order they come."""
    return hashlib.sha256(json.dumps(dict(digests), sort_keys=True).encode("ascii")).hexdigest()


def front_digest(project: Project) -> str:
    """The digest of `front_of`, which an approval records."""
    return _digest_of(front_of(project))


@dataclass(frozen=True)
class Version:
    """What an approval is of: the digest of what decides the built document, and what `submit`
    prints in the authors' names, with its digest."""

    document: str
    printed: tuple[tuple[str, str], ...]

    @property
    def front(self) -> str:
        return _digest_of(self.printed)

    @property
    def digests(self) -> dict[str, str]:
        """What an approval of it holds, by name: what `approve` records, and what a checker page
        carries and its answers file gives back. A digest added is added here and in the schema."""
        return {"document_sha256": self.document, "front_sha256": self.front}

    @property
    def fingerprint(self) -> str:
        """What stands for them all, for a program to give back with the author's yes."""
        return fingerprint_of(self.digests)

    def is_of(self, given: Mapping) -> bool:
        """Whether what an approval holds, `given`, is of this version. One given before a digest
        was held to has none of it, and is judged by the others, as it was given."""
        return all(given.get(name) in (None, now) for name, now in self.digests.items())


def version_of(project: Project) -> Version:
    from manuscript_guard.gates.review import document_digest

    return Version(document_digest(project), front_of(project))


class ChangedSinceShown(Exception):
    """What would be approved is no longer what the author was shown."""


class NoSuchAuthor(Exception):
    """`--as` names nobody `authors.yaml` lists, or more than one of them."""


class AmbiguousAuthor(NoSuchAuthor):
    """`--as` names more than one author: a family name two of them share."""


def authors_of(project: Project) -> list[dict]:
    listed = (project.authors or {}).get("authors") if isinstance(project.authors, dict) else []
    return [a for a in listed or [] if isinstance(a, dict)]


def name_of(author: dict) -> str:
    return " ".join(str(author.get(part) or "").strip() for part in ("given", "family")).strip()


def slug_of(author: dict) -> str:
    """The file an author's approval is kept in: by the ORCID iD where there is one, then the
    e-mail address, then the name with its own letters kept. Two authors named alike, or two
    names an ASCII fold empties, shared one file before (round 1 of #284)."""
    for field in ("orcid", "email"):
        value = str(author.get(field) or "").strip()
        if value:
            return re.sub(r"[^\w.@-]+", "-", value.lower()).strip("-")
    named = unicodedata.normalize("NFKC", name_of(author)).casefold()
    return re.sub(r"[^\w]+", "-", named).strip("-") or "author"


def _names(document: dict, author: dict) -> bool:
    """Whether an approval record is this author's: by name, and by ORCID iD where both
    give one."""
    if str(document.get("author") or "").strip() != name_of(author):
        return False
    orcid, recorded = str(author.get("orcid") or ""), str(document.get("orcid") or "")
    return not (orcid and recorded and orcid != recorded)


def find_author(project: Project, said: str) -> dict:
    """The author `said` names: by ORCID iD, e-mail address, full name or family name."""
    wanted = " ".join(said.split()).casefold()
    authors = authors_of(project)
    for field in ("orcid", "email"):
        found = [a for a in authors if str(a.get(field) or "").casefold() == wanted]
        if found:
            return found[0]
    for test in (
        lambda a: name_of(a).casefold() == wanted,
        lambda a: str(a.get("family") or "").strip().casefold() == wanted,
    ):
        found = [a for a in authors if test(a)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise AmbiguousAuthor(f"{said!r} names {len(found)} authors; give the ORCID iD")
    names = ", ".join(name_of(a) for a in authors) or "none"
    raise NoSuchAuthor(f"{said!r} is not an author in authors.yaml (they are: {names})")


def path_of(project: Project, author: dict) -> Path:
    """The file an author's approval is kept in."""
    return project.root / DIRECTORY / f"{slug_of(author)}.yaml"


def approve(project: Project, author: dict, note: str | None = None,
            agreed: str | None = None) -> Path:  # fmt: skip
    """Write the author's approval of the manuscript as it stands. With `agreed`, the
    `fingerprint` of the version they were shown, `ChangedSinceShown` and nothing written where
    it is no longer that one. What is written is the version compared, so a file saved
    meanwhile leaves an approval of what was shown."""
    version = version_of(project)
    if agreed is not None and agreed != version.fingerprint:
        raise ChangedSinceShown(
            "the paper, or what is printed in the authors' names, has changed since it was "
            "shown; read it again before you approve it"
        )
    path = path_of(project, author)
    write_record(path, record_of(author, version.digests, date.today().isoformat(), note=note))
    return path


def record_of(author: dict, digests: Mapping[str, str], on: str, *, note: str | None = None,
              came_by: dict[str, str] | None = None) -> dict:  # fmt: skip
    """The record of an author's approval, given on the day `on`, of the version the digests are
    of (`Version.digests`); with `came_by`, by the answers file of their checker page."""
    record = {"schema": SCHEMA, "author": name_of(author), "approved_on": on, **digests}
    if author.get("orcid"):
        record["orcid"] = str(author["orcid"])
    if note:
        record["note"] = note
    if came_by:
        record["came_by"] = came_by
    return record


def write_record(path: Path, record: dict) -> None:
    by = "checker import` from the file of their page" if record.get("came_by") else "approve`"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        f"# Written by `manuscript-guard {by}: this author's approval of the manuscript,\n"
        "# bound to what it said. Approve again after a change; never edit by hand.\n"
        + yaml.safe_dump(record, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )


def recorded_for(
    project: Project, author: dict, pending: Mapping[Path, dict] | None = None
) -> tuple[dict | None, str]:
    """The approval on record for this author, or None, and why the file that would hold it
    cannot be used, or "". One that is about to be written, in `pending` by its file, counts as
    on record: two authors can have one file (`slug_of`)."""
    path = path_of(project, author)
    named = f"{DIRECTORY}/{path.name}"
    if pending and path in pending:
        held = pending[path]
        return (held, "") if _names(held, author) else (None, f"{named} is {held['author']}'s")
    if not path.is_file():
        return None, ""
    try:
        document = read_structured(path)
    except ContractError as exc:
        return None, f"{named} cannot be read ({exc})"
    if not validate(document, "approval", path).ok:
        return None, f"{named} is no approval that can be read"
    if not _names(document, author):
        return None, f"{named} is {document['author']}'s"
    return document, ""


#: What is said after an approval that came by the author's checker page.
BY_PAGE = ", by the file of their checker page"


def by_page(record: dict | None) -> str:
    """`BY_PAGE` where the approval came so, or ""."""
    return BY_PAGE if (record or {}).get("came_by") else ""


@dataclass(frozen=True)
class Standing:
    """Where one author's approval stands: its state, the file it is or would be kept in, the
    record where there is one of theirs, and what `submit` says of it."""

    state: str
    path: Path
    record: dict | None
    report: Report


def standing(project: Project, author: dict, version: Version) -> Standing:
    """Where the author's approval stands, the paper being `version`. A file that is no YAML
    raises `ContractError`."""
    name, path = name_of(author), path_of(project, author)
    if not path.is_file():
        return _stands(NONE, path, None, _finding(
            "approval-missing", say("{author} has not approved the manuscript", author=name),
            path, say('they run `manuscript-guard approve --as "{author}"` once they have '
                      "read it", author=name)))  # fmt: skip
    document = read_structured(path)
    checked = validate(document, "approval", path)
    if not checked.ok:
        return Standing(UNREAD, path, None, checked)
    if not _names(document, author):
        return _stands(ANOTHER, path, None, _finding(
            "approval-missing", say("{author} has not approved the manuscript: {file} is {other}'s",
                                    author=name, file=path.name, other=str(document["author"])),
            path, "they run `manuscript-guard approve` as themselves"))  # fmt: skip
    # An approval written before the title page was held to has no `front_sha256`, and is
    # judged by the manuscript alone, as it was given.
    recorded = document.get("front_sha256")
    text = document["document_sha256"] != version.document
    if text or (recorded and recorded != version.front):
        return _stands(EARLIER, path, document, _finding(
            "approval-stale", say("{author} approved the manuscript on {date}, and it has "
                                  "changed since" if text else
                                  "{author} approved the manuscript on {date}, and its title page, "
                                  "CRediT statement or declarations have changed since",
                                  author=name, date=str(document["approved_on"])),
            path, "they read it again and approve it as it stands"))  # fmt: skip
    return _stands(APPROVED, path, document)


def _stands(state: str, path: Path, record: dict | None, *found: Finding) -> Standing:
    return Standing(state, path, record, Report().with_findings(*found))


def check_approvals(project: Project) -> Report:
    """A warning for each author with no approval, or one given to an earlier manuscript."""
    version = version_of(project)
    report = Report()
    for author in authors_of(project):
        report = report.merge(standing(project, author, version).report)
    return report


def _finding(code: str, message: str, path: Path, hint: str) -> Finding:
    return Finding(gate="BUILD", code=code, severity=WARN, message=message, path=path, hint=hint)
