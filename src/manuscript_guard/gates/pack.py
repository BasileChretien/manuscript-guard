"""G1: the submission pack on disk is of the paper as it is.

`build/submission/` is what a journal receives, and what is looked at to say what it received.
A word changed after `submit` made it, and `check --stage submission` named the document in
`build/` built from the earlier text and said nothing of the pack (2026-12-30).

A pack's MANIFEST.yaml says what it is of, as an author's approval does (`approvals.approve`):
the digest of what decides the built document, `document_sha256`, and that of what is printed in
the authors' names, `front_sha256`. What else is packed from a file of its own it lists with its
checksum: each picture, each reporting record, the answers to the reviewers and the covering
letter. So each part is
held to what `submit` would pack now, by the functions `submit` packs it with.

A warning at submission, and no failure: `submit` refuses while a check fails, and it is what
makes the pack again. A note before, and once a revision is opened: the pack of the submission
before it is what the journal has, and the paper is to change.
"""

from __future__ import annotations

import hashlib
from typing import Any

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.digests import sha256_of
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.said import say

GATE = "G1"
CODE = "pack-stale"
MANIFEST = "MANIFEST.yaml"
#: What the manifest gives as the journal where the paper names none.
NO_JOURNAL = "(none chosen)"
#: The answers to the reviewers, as the pack names them.
RESPONSE = "response-to-reviewers.md"
#: And the covering letter, in text: the Word document beside it is made of the same words.
COVERING = "covering-letter.md"

TEXT = say("the manuscript or its results")
FRONT = say("the title page, the CRediT statement or the declarations")
JOURNAL = say("the target journal")

#: What a record no pack can be made from raises, as it is read or as its parts are.
_UNREADABLE = (ContractError, OSError, UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError,
               AttributeError)  # fmt: skip


def standing(project: Project) -> dict[str, str]:
    """What a pack made now is of, for its manifest."""
    from manuscript_guard.approvals import front_digest
    from manuscript_guard.gates.review import document_digest

    return {"document_sha256": document_digest(project), "front_sha256": front_digest(project)}


def check_pack(project: Project, stage: str) -> Report:
    """`pack-stale` where a pack is there and any part of it is of an earlier version."""
    from manuscript_guard.build.submission import submission_named
    from manuscript_guard.policy import SUBMISSION

    path = project.path("build") / "submission" / MANIFEST
    if not path.is_file():
        return Report()
    try:
        held = read_structured(path)
    except (ContractError, OSError):
        return Report()  # it says nothing of what the pack is of
    changed = _changed(project, held) if isinstance(held, dict) else []
    if not changed:
        return Report()
    this_one = held.get("submission", submission_named(project)) == submission_named(project)
    return Report((
        Finding(
            gate=GATE,
            code=CODE,
            severity=WARN if stage == SUBMISSION and this_one else INFO,
            message=say(
                "the submission pack is of an earlier version of the paper: what has changed "
                "since is {changed}",
                changed=changed,
            ),
            path=path,
            hint="`manuscript-guard submit` makes it again, in place of this one: keep a copy "
            "first if this is the one the journal has",
        ),
    ))  # fmt: skip


def _changed(project: Project, held: dict[str, Any]) -> list[str]:
    """The parts of the pack `held` is the manifest of that would be packed otherwise now."""
    from manuscript_guard.gates.review import manuscript_digest

    now = standing(project)
    # A pack made before its manifest had the two digests has the text's alone.
    text = ((held["document_sha256"], now["document_sha256"]) if "document_sha256" in held
            else (held.get("manuscript_sha256"), manuscript_digest(project)))  # fmt: skip
    parts = (
        (TEXT, *text),
        (FRONT, held.get("front_sha256"), now["front_sha256"]),
        (JOURNAL, held.get("journal"), project.target_journal or NO_JOURNAL),
    )
    return [part for part, then, today in parts if then is not None and then != today] + (
        _changed_files(project, held.get("files"))
    )


def _changed_files(project: Project, listed: object) -> list[str]:
    """Of what a pack holds from a file of its own, what is another now, gone or new. The
    documents are the text's, which is held above. A kind that cannot be read now is passed
    over: the gate that reads it says why, and `submit` stops at it."""
    if not isinstance(listed, list):
        return []
    then = {str(one["file"]): one.get("sha256") for one in listed
            if isinstance(one, dict) and "file" in one}  # fmt: skip
    if not then:
        return []  # no pack is empty: it does not say what it holds
    found: list[str] = []
    for is_one, packed_now in ((_is_figure, _figures), (_is_record, _records),
                               (RESPONSE.__eq__, _answers),
                               (COVERING.__eq__, _covering)):  # fmt: skip
        try:
            today = packed_now(project)
        except _UNREADABLE:
            continue
        names = {name for name in then if is_one(name)} | set(today)
        found += sorted(name for name in names if then.get(name) != today.get(name))
    return found


def _is_figure(name: str) -> bool:
    return name.startswith("figures/")


def _is_record(name: str) -> bool:
    return name.startswith(("checklist-", "scale-")) and name.endswith(".yaml")


def _figures(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import figures_sent

    return {name: sha256_of(path) for name, path in figures_sent(project)}


def _records(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import checklists_sent

    return {name: sha256_of(path) for name, path in checklists_sent(project)}


def _answers(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import response_letter

    return _of_a_text(RESPONSE, response_letter(project))


def _covering(project: Project) -> dict[str, str]:
    from manuscript_guard.build import covering

    return _of_a_text(COVERING, covering.text(project))


def _of_a_text(name: str, text: str | None) -> dict[str, str]:
    return {} if text is None else {name: hashlib.sha256(text.encode("utf-8")).hexdigest()}
