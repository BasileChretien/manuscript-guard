"""`sign --json`: what can be signed off, why it needs a signature, who may give it, and where the
one there is stands.

It says what the checks of the paper say of each, from the same place (`sign_offs.standing`), and
writes nothing. Its schema is `contracts/schemas/sign.schema.json`. `named_only` is what the list
leaves out, with what the ids start with: `sign --json --finding <id>` says one of those.

Each has a `fingerprint` of its own, since each is signed for itself. It stands for what the person
was shown of it: what is said, what is signed, and the sign-off there was, so that nobody writes
over one given meanwhile. Given back with their yes (`sign --agreed`), nothing is written where any
of it has changed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.approvals_told import as_json, given_as_findings
from manuscript_guard.contracts.project import Project
from manuscript_guard.sign_offs import ROLES, Signable, Standing, path_of, standing

SCHEMA = "manuscript-guard/sign/1"


def told(project: Project, found: list[Signable]) -> dict[str, Any]:
    """The document, of each signable `found`: those the paper asks for (`signing.asked`), or the
    one that was named."""
    from manuscript_guard.signing import NAMED

    stands = [standing(project, one) for one in found]
    findings = given_as_findings([one.findings for one in stands])
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "project": str(project.root),
        "sign_offs": [_said(project, one, stand, said)
                      for one, stand, said in zip(found, stands, findings, strict=True)],
        "named_only": [{"starts": one.starts, "says": one.says, "command": one.command}
                       for one in NAMED],
    }  # fmt: skip


def fingerprint_of(project: Project, signable: Signable) -> str:
    """What stands for the signable as a person would be shown it now."""
    return _fingerprint(signable, standing(project, signable))


def _fingerprint(signable: Signable, stand: Standing) -> str:
    # All of the sign-off on file, and not only what is shown of it: one given again the same day
    # reads as the one before it did.
    held = [signable.id, signable.role, signable.digest,
            [str(finding.message) for finding in signable.findings],
            stand.state, stand.record]  # fmt: skip
    text = json.dumps(held, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _signed(stand: Standing) -> dict[str, str | None] | None:
    """The sign-off there is, where it can be read: whose, when, and what they said."""
    record = stand.record
    return None if record is None else {
        "person": str(record["person"]), "on": str(record["signed_on"]),
        "note": None if record.get("note") is None else str(record["note"]),
    }  # fmt: skip


def _said(project: Project, signable: Signable, stand: Standing,
          findings: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    from manuscript_guard.signing import signer_as, signers

    who, nobody = signers(project, signable)
    return {
        "id": signable.id,
        "role": signable.role,
        "role_says": str(ROLES[signable.role]),
        "who": [{"name": one.name, "as": signer_as(project, signable, one)} for one in who],
        "nobody": nobody,
        "state": stand.state,
        "signed": _signed(stand),
        "file": path_of(project, signable.id).relative_to(project.root).as_posix(),
        "quotes": [{"of": of, "quote": quote} for of, quote in signable.quotes],
        "findings": findings,
        "fingerprint": _fingerprint(signable, stand),
    }


__all__ = ["SCHEMA", "as_json", "fingerprint_of", "told"]
