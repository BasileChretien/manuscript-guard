"""Findings a named person signs off, each sign-off bound to what was signed.

Some findings are not the author's to close. A warning about a model the analysis fitted is
for the statistician to judge, an exception to the rule on small cells for the data
custodian. `authors.yaml` names these people under `roles:`, and a gate that raises such a
finding hands it here as a `Signable`: the role that may sign it, an id, and the digest of
what is signed. A finding of the role `author` (`ANY_AUTHOR`) is signed by any author
`authors.yaml` lists: that an identifier key names the work cited, which G7 asks before
submission. `manuscript-guard sign --as <person> --finding <id>` writes that digest to
`approvals/sign-offs/`, in a file named by the id (`path_of`). The gate then reports the
finding as information that says who signed it and when. A sign-off by someone who no longer
holds the role counts for nothing, and so does one of something that has changed since it
was signed. The finding then stands, with a hint that names who signs it.

A sign-off is a person's statement, as an author's approval is (`approvals.py`): the hooks
put to the person an agent's `sign` and an agent's edit of a file under `approvals/`.

`standing` says where a sign-off stands, for the gates (`settle`) and for what `sign --json`
prints (`sign_offs_told.py`). What stands to be signed, and by whom, is `signing.py`'s to say.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import yaml

from manuscript_guard.approvals import DIRECTORY as APPROVALS
from manuscript_guard.approvals import NoSuchAuthor, find_author, name_of
from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding
from manuscript_guard.said import ours, say

DIRECTORY = f"{APPROVALS}/sign-offs"
SCHEMA = "manuscript-guard/sign-off/1"

#: The roles `authors.yaml` may name under `roles:`, each as a finding's hint calls it. The
#: corresponding author is one too, named not under `roles:` but by `corresponding: true` on
#: one author (`CORRESPONDING`).
ROLES = {
    "statistician": say("the statistician"),
    "data_custodian": say("the data custodian"),
    "ethics_lead": say("the person responsible for ethics approval"),
    "corresponding_author": say("the corresponding author"),
    "author": say("an author"),
}
CORRESPONDING = "corresponding_author"
#: The role of a finding any author signs off: `holder` names nobody for it, and the person is
#: the author `--as` names (`author_named`).
ANY_AUTHOR = "author"
#: Where a sign-off stands: it is of what is there now, by the person who may give it; there is
#: none; it is of less than there is now, or of what has changed since; the file is somebody
#: else's, or another finding's; the file cannot be read; or `authors.yaml` names nobody who may
#: give it, whatever the file says.
SIGNED, NONE, EARLIER, ANOTHER = "signed", "none", "earlier", "another"
UNREAD, NOBODY = "unread", "nobody"
#: An id a shell reads as it is written, which a hint gives unquoted.
_BARE_ID = re.compile(r"[\w./:-]+")

#: How long the readable part of a sign-off's file name may be.
_SLUG = 60


@dataclass(frozen=True)
class Holder:
    """The person named for a role: an author, or someone the project names beside them."""

    name: str
    orcid: str | None = None
    email: str | None = None


@dataclass(frozen=True)
class Signable:
    """Findings one person may sign off together: the role, the id the hint names, the
    digest of what is signed, and the findings themselves.

    `quotes` are the words the person reads before they sign, each with what it is of: a
    journal's rule, and the page's sentence for it.

    `earlier` holds the digest an earlier version signed for the same findings, where it
    took less, each with what it did not take: such a signature no longer stands, and the
    hint says why rather than that something changed (round 1 of #1076)."""

    role: str
    id: str
    digest: str
    findings: tuple[Finding, ...]
    earlier: tuple[tuple[str, str], ...] = ()
    quotes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Standing:
    """Where a sign-off stands: its state, the signable's findings as that leaves them, with
    any fault in the record, and the record where one was read."""

    state: str
    findings: tuple[Finding, ...]
    record: dict | None = None


def digest_of(*parts: object) -> str:
    """The digest of what is signed, from parts that JSON can write."""
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def holder(project: Project, role: str) -> Holder | None:
    """The person `authors.yaml` names for the role, or None where it names nobody.

    Raises NoSuchAuthor where the role names an author `authors.yaml` does not list. The
    corresponding author is the one author marked `corresponding: true`, and nobody where
    none or several are."""
    if role == CORRESPONDING:
        listed = project.authors.get("authors") if isinstance(project.authors, dict) else None
        marked = [author for author in listed or () if isinstance(author, dict)
                  and author.get("corresponding") is True]  # fmt: skip
        if len(marked) != 1:
            return None
        return Holder(name_of(marked[0]), marked[0].get("orcid"), marked[0].get("email"))
    roles = project.authors.get("roles") if isinstance(project.authors, dict) else None
    said = (roles or {}).get(role) if isinstance(roles, dict) else None
    if isinstance(said, str):
        said = {"author": said}
    if not isinstance(said, dict):
        return None
    if said.get("author"):
        author = find_author(project, str(said["author"]))
        return Holder(name_of(author), author.get("orcid"), author.get("email"))
    if said.get("name"):
        return Holder(str(said["name"]).strip(), said.get("orcid"), said.get("email"))
    return None


def author_named(project: Project, said: str) -> Holder:
    """The author `said` names, as `--as` gives it, for a finding any author signs off.
    Raises NoSuchAuthor."""
    author = find_author(project, said)
    return Holder(name_of(author), author.get("orcid"), author.get("email"))


def command_for(finding_id: str, who: str) -> str:
    """The `sign` command that signs a finding off, with its id quoted where a shell would read
    it otherwise: an identifier key's DOI may hold a bracket or a semicolon."""
    shown = finding_id if _BARE_ID.fullmatch(finding_id) else f'"{finding_id}"'
    return f"`manuscript-guard sign --as {who} --finding {shown}`"


def is_holder(project: Project, person: Holder, said: str) -> bool:
    """Whether `said`, as `--as` gives it, names the person: as an author is found, by ORCID
    iD, e-mail address, full name or family name, or for someone who is not an author by
    ORCID iD, e-mail address or full name."""
    try:
        author = find_author(project, said)
    except NoSuchAuthor:
        wanted = " ".join(said.split()).casefold()
        return wanted in {
            str(value).casefold() for value in (person.name, person.orcid, person.email) if value
        }
    return name_of(author) == person.name and author.get("orcid") == person.orcid


def path_of(project: Project, finding_id: str) -> Path:
    """The file a sign-off of this id is kept in: its id as a file name can carry it, with
    eight characters of the id's digest so that two ids never share one."""
    slug = re.sub(r"[^\w.-]+", "-", finding_id.casefold()).strip("-.")[:_SLUG]
    tag = hashlib.sha256(finding_id.encode("utf-8")).hexdigest()[:8]
    return project.root / DIRECTORY / f"{slug}-{tag}.yaml"


def sign(project: Project, signable: Signable, person: Holder, note: str | None = None) -> Path:
    """Write the person's sign-off of what the signable holds as it stands."""
    record = {
        "schema": SCHEMA,
        "finding": signable.id,
        "role": signable.role,
        "person": person.name,
        "signed_on": date.today().isoformat(),
        "signed_sha256": signable.digest,
        # Its text alone: YAML does not write a sentence that keeps its pattern (`said.Said`).
        "said": [str(finding.message) for finding in signable.findings],
    }
    if person.orcid:
        record["orcid"] = str(person.orcid)
    if note:
        record["note"] = note
    path = path_of(project, signable.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Written by `manuscript-guard sign`: a named person's sign-off of a finding, bound\n"
        "# to what it said. Sign again after a change; never edit by hand.\n"
        + yaml.safe_dump(record, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )
    return path


def settle(project: Project, signable: Signable) -> tuple[Finding, ...]:
    """The signable's findings as they stand: information naming who signed them, where the
    person the role names signed what is there now; otherwise the findings as raised, with
    a hint that says who signs them and how, and any fault in the record."""
    return standing(project, signable).findings


def standing(project: Project, signable: Signable) -> Standing:
    """Where the sign-off of the signable stands, with its findings as `settle` gives them."""
    role = ROLES[signable.role]
    if signable.role == ANY_AUTHOR:
        return _standing_by_an_author(project, signable)
    try:
        person = holder(project, signable.role)
    except NoSuchAuthor as exc:
        return Standing(NOBODY, _waiting(signable, say(
            "`roles: {role}` in authors.yaml: {why}", role=signable.role,
            why=str(exc))))  # fmt: skip
    if person is None:
        return Standing(NOBODY, _waiting(signable, say(
            "mark one author `corresponding: true` in authors.yaml; if they judge it acceptable, "
            "they sign it off with {command}" if signable.role == CORRESPONDING else
            "name {role} under `roles:` in authors.yaml; if they judge it acceptable, they sign it "
            "off with {command}", role=role,
            command=command_for(signable.id, "<them>"))))  # fmt: skip
    command = command_for(signable.id, f'"{person.name}"')
    path = path_of(project, signable.id)
    if not path.is_file():
        return Standing(NONE, _waiting(
            signable, say("{person}, {role}, signs it off with {command} if they judge it "
                          "acceptable", person=person.name, role=role, command=command)
        ))  # fmt: skip
    record, unread = _record(path, signable)
    if record is None:
        return Standing(UNREAD, unread)
    if record["finding"] != signable.id or record["role"] != signable.role:
        return Standing(ANOTHER, _waiting(signable, say(
            "{file} signs another finding; {person} runs {command}", file=path.name,
            person=person.name, command=command)), record)  # fmt: skip
    if not _signed_by(record, person):
        return Standing(ANOTHER, _waiting(
            signable, say("{file} was signed by {signer}, who is not {role}; {person} signs it off "
                          "with {command}", file=path.name, signer=str(record["person"]),
                          role=role, person=person.name, command=command)
        ), record)  # fmt: skip
    return _by_its_person(signable, record, person, command)


def _standing_by_an_author(project: Project, signable: Signable) -> Standing:
    """As `standing`, for a finding any author signs off: the record names an author
    `authors.yaml` lists now."""
    command = command_for(signable.id, "<author>")
    path = path_of(project, signable.id)
    if not path.is_file():
        return Standing(NONE, _waiting(signable, say(
            "any author signs it off with {command} if they judge it acceptable",
            command=command)))  # fmt: skip
    record, unread = _record(path, signable)
    if record is None:
        return Standing(UNREAD, unread)
    if record["finding"] != signable.id or record["role"] != signable.role:
        return Standing(ANOTHER, _waiting(signable, say(
            "{file} signs another finding; an author runs {command}", file=path.name,
            command=command)), record)  # fmt: skip
    person = _author_of(project, record)
    if person is None or not _signed_by(record, person):
        # True whether nobody has the name, two authors share it, or the ORCID iD is now
        # another author's (round 2 of 2c).
        return Standing(ANOTHER, _waiting(
            signable, say("{file} was signed by {signer}, and authors.yaml lists no one author of "
                          "that name and ORCID iD; an author signs it off with {command}"
                          if record.get("orcid") else
                          "{file} was signed by {signer}, and authors.yaml lists no one author of "
                          "that name; an author signs it off with {command}", file=path.name,
                          signer=str(record["person"]), command=command)
        ), record)  # fmt: skip
    # By the ORCID iD where there is one: `sign` refuses a name two authors share.
    who = str(person.orcid) if person.orcid else f'"{person.name}"'
    return _by_its_person(signable, record, person, command_for(signable.id, who))


def _author_of(project: Project, record: dict) -> Holder | None:
    """The author a sign-off names: by its ORCID iD where it gives one, which tells apart two
    authors of one name (round 1 of 2c), and otherwise by name; None for nobody listed."""
    for said in (record.get("orcid"), record["person"]):
        if said:
            try:
                return author_named(project, str(said))
            except NoSuchAuthor:
                continue
    return None


def _record(path: Path, signable: Signable) -> tuple[dict | None, tuple[Finding, ...]]:
    """The sign-off in `path`, or None and the findings that say why it cannot be read."""
    try:
        record = read_structured(path)
    except ContractError as exc:
        # Round 1 of #304: raised, it stopped G15, and every finding of the gate went with it.
        unread = Finding(gate="G0", code="schema-violation", message=str(exc), path=path)
        return None, (unread, *_waiting(signable, _not_read(path)))
    checked = validate(record, "sign-off", path)
    if not checked.ok:
        return None, checked.findings + _waiting(signable, _not_read(path))
    return record, ()


def _not_read(path: Path) -> str:
    return say("{file} is not a sign-off it can read", file=path.name)


def _signed_by(record: dict, person: Holder) -> bool:
    """Whether a sign-off names the person: their name, and their ORCID iD where both give one."""
    return record["person"] == person.name and not (
        person.orcid and record.get("orcid") and str(record["orcid"]) != str(person.orcid))


def _by_its_person(signable: Signable, record: dict, person: Holder,
                   command: str) -> Standing:  # fmt: skip
    """Where a sign-off by its person leaves the signable's findings: information naming them
    where it signed what is there now, and otherwise the findings, with why not."""
    role = ROLES[signable.role]
    untaken = dict(signable.earlier).get(record["signed_sha256"])
    if record["signed_sha256"] != signable.digest and untaken:
        return Standing(EARLIER, _waiting(
            signable, say("{person} signed it off on {date}, and the signature did not take its "
                          "{what}; if it still stands, they sign it again with {command}",
                          person=person.name, date=str(record["signed_on"]), what=untaken,
                          command=command)
        ), record)  # fmt: skip
    if record["signed_sha256"] != signable.digest:
        return Standing(EARLIER, _waiting(
            signable, say("{person} signed it off on {date}, and it has changed since; if it still "
                          "stands, they sign it again with {command}", person=person.name,
                          date=str(record["signed_on"]), command=command)
        ), record)  # fmt: skip
    note = record.get("note")
    return Standing(SIGNED, tuple(
        replace(
            finding,
            severity=INFO,
            message=say("{finding}; signed off by {person}, {role}, on {date}",
                        finding=ours(finding.message), person=person.name, role=role,
                        date=str(record["signed_on"])),
            hint=say("they said: {note}", note=str(note)) if note else None,
        )
        for finding in signable.findings
    ), record)  # fmt: skip


def _waiting(signable: Signable, why: str) -> tuple[Finding, ...]:
    return tuple(
        replace(finding, hint=say("{hint}; or {why}", hint=ours(finding.hint), why=why)
                if finding.hint else why)  # fmt: skip
        for finding in signable.findings
    )
