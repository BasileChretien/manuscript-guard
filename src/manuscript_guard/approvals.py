"""Each author's approval, tied to the manuscript they approved.

"All authors approved the final manuscript" is a sentence of the covering letter, typed, and
true or not. So an author's approval is recorded where it can be held to something:
`manuscript-guard approve --as <author>` writes `approvals/<author>.yaml`, one file per
author, with the digest of what decides the built document, the prose and the results, as
`check` reads it to say a build is current (`gates.review.document_digest`), and the digest of
what `submit` prints in the authors' names, the title page, the CRediT statement and the
declarations (`front_digest`). An approval is a person's statement, so the hooks put to the
person an agent's attempt to write one.

`submit` then says which authors have not approved, and which approved a manuscript that has
changed since. It warns and does not refuse: whether to send without an approval is the
corresponding author's decision, and an approval given by e-mail is still one.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date
from pathlib import Path

import yaml

from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.said import say

DIRECTORY = "approvals"
SCHEMA = "manuscript-guard/approval/1"


def front_digest(project: Project) -> str:
    """What `submit` prints in the authors' names: the title page but for its word counts,
    which the manuscript decides, the CRediT statement and the declarations (round 1 of #284:
    a new title, or an author added, left every approval of the old one standing). What none
    of them prints, a role named to sign a warning, stales nothing (round 1 of #355). A part
    that cannot be built from the data, with no `authors.yaml` or a field it needs missing,
    is an empty part."""
    from manuscript_guard.build.submission import (
        SubmissionError,
        credit_statement,
        declarations,
        printed_front,
    )

    digest = hashlib.sha256()
    for part in (printed_front, credit_statement, declarations):
        try:
            printed = part(project)
        except (SubmissionError, KeyError, TypeError, AttributeError, IndexError):
            printed = ""
        # Kept apart, so that text moved from one part to the next is a change.
        digest.update(printed.encode("utf-8", "surrogatepass") + b"\x00")
    return digest.hexdigest()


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


def approve(project: Project, author: dict, note: str | None = None) -> Path:
    """Write the author's approval of the manuscript as it stands."""
    from manuscript_guard.gates.review import document_digest

    record = {
        "schema": SCHEMA,
        "author": name_of(author),
        "approved_on": date.today().isoformat(),
        "document_sha256": document_digest(project),
        "front_sha256": front_digest(project),
    }
    if author.get("orcid"):
        record["orcid"] = str(author["orcid"])
    if note:
        record["note"] = note
    path = project.root / DIRECTORY / f"{slug_of(author)}.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        "# Written by `manuscript-guard approve`: this author's approval of the manuscript,\n"
        "# bound to what it said. Approve again after a change; never edit by hand.\n"
        + yaml.safe_dump(record, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )
    return path


def check_approvals(project: Project) -> Report:
    """A warning for each author with no approval, or one given to an earlier manuscript."""
    from manuscript_guard.gates.review import document_digest

    current, front = document_digest(project), front_digest(project)
    report = Report()
    for author in authors_of(project):
        name = name_of(author)
        path = project.root / DIRECTORY / f"{slug_of(author)}.yaml"
        if not path.is_file():
            report = report.with_findings(
                _finding("approval-missing", say("{author} has not approved the manuscript",
                                                 author=name), path,
                         say('they run `manuscript-guard approve --as "{author}"` once they have '
                             "read it", author=name))  # fmt: skip
            )
            continue
        document = read_structured(path)
        checked = validate(document, "approval", path)
        if not checked.ok:
            report = report.merge(checked)
            continue
        if not _names(document, author):
            report = report.with_findings(
                _finding("approval-missing",
                         say("{author} has not approved the manuscript: {file} is {other}'s",
                             author=name, file=path.name, other=str(document["author"])), path,
                         "they run `manuscript-guard approve` as themselves")  # fmt: skip
            )
            continue
        # An approval written before the title page was held to has no `front_sha256`, and is
        # judged by the manuscript alone, as it was given.
        recorded = document.get("front_sha256")
        text = document["document_sha256"] != current
        if text or (recorded and recorded != front):
            report = report.with_findings(
                _finding("approval-stale",
                         say("{author} approved the manuscript on {date}, and it has changed since"
                             if text else
                             "{author} approved the manuscript on {date}, and its title page, "
                             "CRediT statement or declarations have changed since",
                             author=name, date=str(document["approved_on"])), path,
                         "they read it again and approve it as it stands")  # fmt: skip
            )
    return report


def _finding(code: str, message: str, path: Path, hint: str) -> Finding:
    return Finding(gate="BUILD", code=code, severity=WARN, message=message, path=path, hint=hint)
