"""A claim of new words held to the files the journal received, where a round was opened from
them (G13).

`gates/as_sent.py` says whether a sentence is new against a file's text. This asks it of each
file the round keeps, and says what is made of the answer. A sentence that may be new and may
not is `quoted-text-unsure`, and an author's sign-off settles it (`sign_offs.ANY_AUTHOR`): a
person who sees the two sentences says that theirs is new, under their name. The sign-off is
bound to the sentence and to the copy the round keeps, so it is of no other sentence and of no
other file.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from manuscript_guard.contracts._schema import read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding, cut
from manuscript_guard.gates.as_sent import (
    APART,
    NEW,
    OLD,
    SIGNS,
    UNREAD,
    UNSURE,
    WITHIN,
    Newness,
    newness,
)
from manuscript_guard.said import Said, say
from manuscript_guard.sent_copy import COPY, IN_PART, LATEX_FILE, as_files

GATE = "G13"
CODE = "quoted-text-unsure"
#: The id a sign-off of a sentence is filed under: the round, and the sentence's digest.
PREFIX = "G13/"
#: Why a sentence the files do not hold may not be new all the same, beside `UNREAD`: it stands
#: in the supplement and one file is kept.
SUPPLEMENT = "supplement"
#: How much of the sentence that comes nearest a finding shows.
_SHOWN = 300


@dataclass(frozen=True)
class Unsure:
    """A claim whose words may be new and may not, for a program to put to an author: why, its
    words with the values filled in, which are those a word is kept for, the words of the sent
    file that come nearest, what `sign` calls it, and who signed it."""

    why: str
    filled: str
    nearest: str | None
    finding: str
    signed: dict[str, str] | None = None

    def as_json(self) -> dict[str, Any]:
        return {"why": self.why, "filled": self.filled, "nearest": self.nearest,
                "finding": self.finding, "signed": self.signed}  # fmt: skip


def held_to_files(
    project: Project, number: int, document: dict[str, Any], quote: str, *, in_main: bool
) -> Newness:
    """Whether `quote`, with its values filled in, is new against the files round `number` was
    opened from; `in_main` where it stands in the paper itself and not in its supplement."""
    files = as_files(project, number, document)
    found = [newness(quote, text, source=record["format"] == LATEX_FILE)
             for record, text in files]  # fmt: skip
    for answer in (OLD, UNSURE):
        if known := next((one for one in found if one.answer == answer), None):
            return known
    if any(record.get(IN_PART) for record, _text in files):
        return Newness(UNSURE, UNREAD)
    if not in_main and len(files) == 1:
        return Newness(UNSURE, SUPPLEMENT)
    return Newness(NEW)


def _why(where: Said, found: Newness, names: str) -> Said:
    """What is not known, as the finding says it."""
    if found.why == SUPPLEMENT:
        return say(
            "{point}: whether the quoted text is new cannot be told: it is in the supplement, and "
            "the round was opened from {files} alone", point=where, files=names)  # fmt: skip
    if found.why == UNREAD and found.nearest is None:
        return say(
            "{point}: whether the quoted text is new cannot be told: some of {files} could not be "
            "read, and the rest does not hold it", point=where, files=names)  # fmt: skip
    nearest = repr(cut(found.nearest or "", _SHOWN))
    if found.why == UNREAD:
        return say(
            "{point}: whether the quoted text is new cannot be told for sure: {files} has these "
            "words where it is not read in full, so what the journal saw there is not known: "
            "{nearest}",
            point=where, files=names, nearest=nearest)  # fmt: skip
    if found.why == WITHIN:
        return say(
            "{point}: whether the quoted text is new cannot be told for sure: the journal received "
            "the same words within a longer sentence: {nearest}",
            point=where, nearest=nearest)  # fmt: skip
    if found.why == APART:
        return say(
            "{point}: whether the quoted text is new cannot be told for sure: the journal received "
            "each of its sentences, and not one after the other: {nearest}",
            point=where, nearest=nearest)  # fmt: skip
    if found.why == SIGNS:
        return say(
            "{point}: whether the quoted text is new cannot be told for sure: the journal received "
            "the same words, with other signs, spaces or capitals: {nearest}",
            point=where, nearest=nearest)  # fmt: skip
    return say(
        "{point}: whether the quoted text is new cannot be told for sure: what the journal "
        "received differs only in what a change elsewhere can move, such as the number of a "
        "citation or a table: {nearest}", point=where, nearest=nearest)  # fmt: skip


def finding_id(number: int, quote: str) -> str:
    """What `sign` calls the doubt about a sentence of a round: the same wherever it is claimed."""
    words = " ".join(quote.split())
    return f"{PREFIX}round-{number}/{hashlib.sha256(words.encode('utf-8')).hexdigest()[:12]}"


def settled(
    project: Project, number: int, document: dict[str, Any], where: Said, quote: str,
    found: Newness, severity: str,
) -> tuple[tuple[Finding, ...], Unsure, Any]:  # fmt: skip
    """The finding on a claim that is `UNSURE`, information where an author signed it; the same
    for a program; and what `sign` may sign."""
    from manuscript_guard.sign_offs import ANY_AUTHOR, Signable, digest_of, path_of, settle

    names = ", ".join(record["file"] for record, _text in as_files(project, number, document))
    known, filled = finding_id(number, quote), " ".join(quote.split())
    finding = Finding(
        gate=GATE,
        code=CODE,
        severity=severity,
        message=_why(where, found, names),
        context=cut(quote, 140),
        hint=say("read the two. Where the text said this already, take the claim out, or say in "
                 "`rebutted` that it did"),
    )  # fmt: skip
    signable = Signable(
        role=ANY_AUTHOR, id=known, findings=(finding,),
        digest=digest_of("new", number, filled,
                         sorted((document.get(COPY) or {}).items())))  # fmt: skip
    said = settle(project, signable)
    signed = None
    if all(one.severity == INFO for one in said):
        record = read_structured(path_of(project, known))
        signed = {"by": str(record["person"]), "on": str(record["signed_on"])}
    unsure = Unsure(str(found.why), filled, found.nearest, known, signed)
    return said, unsure, signable
