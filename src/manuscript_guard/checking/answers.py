"""Reading an answers file, and saying whose word it is.

A page built since the register exists writes `checking-answers/2`: the page's identifier, the
name and ORCID iD it was built for, its token and the digest of what it asked. Pages built before
wrote `checking-answers/1`, which has the identifier and the name only. A page with the paper's
notes writes `checking-answers/3`: `/2`, and the notes written in its reading view, with what the
paper was built from and what each of its paragraphs read then, which `checker import` files the
notes by (`notes.py`). A page on which its author can approve the paper writes
`checking-answers/4`: `/3`, and the approval where they gave one, with when and the version it is of
(`approving.py`). All four are read; a tool that reads only the earlier ones refuses the later
rather than drop its notes or its approval.

What the file says about who made it is then held to `checks/bundles.csv` (`register.py`):

* it names a page in the register: its token must hash to the one recorded, and its name and
  ORCID iD must be the page's, or the file is refused (`Refused`, exit 2 at the command), with
  the reason, and nothing from it is recorded; and an approval in it must be of the version that
  page showed;
* it names no page in the register, or is a `/1` file: it is recorded, and read as **claimed**:
  the name in it is whatever the file says, and nothing holds it to anything;
* a `/1` file that names a registered page is refused: no registered page writes one.

The name is then looked up in `authors.yaml` (`people.resolve`): by ORCID iD, full name or
family name, compared in Unicode's composed form and without case, and recorded under the
author's name as `authors.yaml` writes it. A file by a name two authors share is refused
(`people.Namesakes`). A name that is no author's is recorded as the file gives it, and the
import says so. A name that is an author's with an ORCID
iD that is not theirs is refused in a file from a registered page, and in any other file is
recorded as "Name <iD>", apart from the author, and marked.

The whole shape of the file is checked before anything from it is recorded.
"""

from __future__ import annotations

import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from manuscript_guard.approvals import fingerprint_of
from manuscript_guard.checking.register import REGISTER, Row, read_register, token_sha256

SCHEMA_1 = "manuscript-guard/checking-answers/1"
SCHEMA_2 = "manuscript-guard/checking-answers/2"
SCHEMA_3 = "manuscript-guard/checking-answers/3"
SCHEMA_4 = "manuscript-guard/checking-answers/4"
#: What the page writes now.
ANSWERS_SCHEMA = SCHEMA_4
READ = (SCHEMA_1, SCHEMA_2, SCHEMA_3, SCHEMA_4)
#: What a registered page writes: with its token, before the notes and since.
TOKENED = (SCHEMA_2, SCHEMA_3, SCHEMA_4)
#: The documents a note is made in, and the blocks it can be made on, as a Word comment's are
#: filed (`filed_comments`).
NOTE_DOCUMENTS = ("manuscript", "supplementary")
NOTE_BLOCKS = ("paragraph", "heading", "caption", "table", "list item", "quotation",
               "reference list", "text")  # fmt: skip
#: A note's identifier, which the page draws at random and `checker import` knows it again by.
_NOTE_ID = re.compile(r"[0-9a-f]{16,64}")
#: What a paper was built from, as `gates.review.document_digest` writes it: a record's folder
#: is named by it (`filed_comments.record_path`), so nothing else is taken.
_STAMP = re.compile(r"[0-9a-f]{64}")
#: What an approval calls each digest it holds (`approvals.Version.digests`).
_DIGEST_NAME = re.compile(r"[a-z]+(?:_[a-z]+)*_sha256")
#: When the page says an approval was given: its own clock, with the offset from UTC.
_GIVEN_AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", re.ASCII)
#: An entry of the record of paragraphs the page carries, as the build writes it
#: (`roundtrip.paragraph_record`): the identifier, and digests of the paragraph's text, of the
#: block before it and, where there is one, of the one after. `roundtrip._trusted` reads an
#: entry of any other form no further than a traceback, after the files before were recorded.
_PARAGRAPH = re.compile(r"mg-p-[A-Za-z0-9_.-]+")
_PARAGRAPH_READ = re.compile(r"[0-9a-f]{8}\.[0-9a-f]{6}(?:\.[0-9a-f]{6})?")


class AnswersError(Exception):
    """An answers file that cannot be read, or does not belong to this project."""


class Refused(AnswersError):
    """An answers file that names a page in the register and does not match it."""


class NoOnePerson(AnswersError):
    """An answers file whose name or ORCID iD authors.yaml gives to two authors."""


@dataclass(frozen=True)
class Answers:
    """One answers file, read, and what it is worth as attribution."""

    path: Path
    document: dict
    #: The name its decisions are recorded under: the author's, where `authors.yaml` has them.
    by: str
    #: Whether `authors.yaml` lists them; None where no project was given to look in.
    author: bool | None
    #: It names no page this project registered, so the name is the file's word.
    claimed: bool
    bundle: str
    #: The name is an author's and the ORCID iD is not theirs, or the other way round.
    orcid_differs: bool = False


def read_answers(answers_file: Path, *, project_root: Path, project=None,
                 register: dict[str, Row] | None = None) -> Answers:  # fmt: skip
    """Read one answers file and hold it to the register. Refuses (`AnswersError`) a file
    that is not one, and (`Refused`) one that does not match the page it names."""
    try:
        document = json.loads(answers_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AnswersError(
            f"{answers_file} is not an answers file this can read ({exc}). The page writes it "
            f"with its own button; a file edited by hand afterwards may no longer be JSON."
        ) from exc
    if not isinstance(document, dict) or document.get("schema") not in READ:
        said = document.get("schema") if isinstance(document, dict) else type(document).__name__
        raise AnswersError(
            f"{answers_file}: schema is {said!r}, and this reads {' or '.join(map(repr, READ))}"
        )
    _shaped(answers_file, document)
    said = str(document.get("by") or "").strip()
    if not said:
        raise AnswersError(f"{answers_file} does not say who made it")
    bundle = str(document.get("bundle") or "")
    if register is None:
        register = read_register(project_root)
    row = register.get(bundle) if bundle else None
    if row is not None:
        _held_to(answers_file, document, said, row)
    orcid = str(document.get("orcid") or "")
    found = _resolved(project, said, orcid, answers_file)
    if found is None:
        return Answers(path=answers_file, document=document, by=said, author=None,
                       claimed=row is None, bundle=bundle)  # fmt: skip
    if found.orcid_differs and row is not None:
        raise Refused(
            f"{answers_file} names page {row.bundle} ({REGISTER}), built for {row.person} with "
            f"the ORCID iD {row.orcid or 'none'}, and authors.yaml does not give that name that "
            f"iD now. Nothing from it is recorded: rebuild the page for them with "
            f"`checker build`, and ask them to answer on the new one."
        )
    return Answers(path=answers_file, document=document, by=found.by,
                   author=found.author is not None, claimed=row is None, bundle=bundle,
                   orcid_differs=found.orcid_differs)  # fmt: skip


#: Each field of the file, and of an answer in it, with the type it must have where it is given.
_FILE_FIELDS = {"schema": str, "bundle": str, "by": str, "built_on": str, "saved_on": str,
                "orcid": str, "token": str, "state": str, "answers": list, "notes": list,
                "built_from": str, "paragraphs": dict, "approves": dict}  # fmt: skip
_ANSWER_FIELDS = {"id": str, "digest": str, "status": str, "note": str, "at": str,
                  "title": str, "group": str}  # fmt: skip
_NOTE_FIELDS = {"id": str, "document": str, "block": str, "where": str, "anchored": str,
                "text": str, "at": str, "built_from": str}  # fmt: skip


def _shaped(answers_file: Path, document: dict) -> None:
    """Refuse a file whose fields are not of the shape the page writes, before any of it is
    recorded: an `answers` that is a number failed in the middle of an import of several files,
    after the files before it had been written."""
    def wrong(where: str, field: str, value, kind: type) -> AnswersError:
        return AnswersError(
            f"{answers_file}: {where}{field} is {type(value).__name__}, and the page writes "
            f"{kind.__name__}. Nothing from any file of this import is recorded."
        )

    for field, kind in _FILE_FIELDS.items():
        if document.get(field) is not None and not isinstance(document[field], kind):
            raise wrong("", field, document[field], kind)
    for n, answer in enumerate(document.get("answers") or (), 1):
        if not isinstance(answer, dict):
            raise wrong(f"answer {n} ", "itself", answer, dict)
        for field, kind in _ANSWER_FIELDS.items():
            if answer.get(field) is not None and not isinstance(answer[field], kind):
                raise wrong(f"answer {n}'s ", field, answer[field], kind)
        if not str(answer.get("id") or "").strip():
            raise AnswersError(f"{answers_file}: answer {n} names no item")
    _notes_shaped(answers_file, document, wrong)
    _approval_shaped(answers_file, document)


def _approval_shaped(answers_file: Path, document: dict) -> None:
    """Refuse an approval of another shape than the page writes, with the rest of the file: when
    it was given, and the digests that say of which version (`approvals.Version.digests`)."""
    given = document.get("approves")
    if given is None:
        return
    at = given.get("at")
    try:
        if document.get("schema") != SCHEMA_4 or not _GIVEN_AT.fullmatch(at):
            raise ValueError
        datetime.fromisoformat(at)
        of = given["of"]
        if not of or not all(_DIGEST_NAME.fullmatch(name) and _STAMP.fullmatch(digest)
                             for name, digest in of.items()):  # fmt: skip
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise AnswersError(f"{answers_file} holds an approval that is not as the page writes one. "
                           f"Nothing from any file of this import is recorded.") from exc


def _notes_shaped(answers_file: Path, document: dict, wrong) -> None:
    """Refuse notes of another shape than the page writes, with the rest of the file: a note
    names the document and the kind of block it was made on as `filed_comments` files them,
    an identifier the page drew, and the file what the paper was built from and the record of
    its paragraphs, by which `checker import` files it (`notes.py`)."""
    notes = document.get("notes") or ()
    for n, one in enumerate(notes, 1):
        if not isinstance(one, dict):
            raise wrong(f"note {n} ", "itself", one, dict)
        for field, kind in _NOTE_FIELDS.items():
            if not isinstance(one.get(field), kind):
                raise AnswersError(
                    f"{answers_file}: note {n}'s {field} is {type(one.get(field)).__name__}, and "
                    f"the page writes {kind.__name__}. Nothing from any file of this import is "
                    f"recorded."
                )
        for field, allowed in (("document", NOTE_DOCUMENTS), ("block", NOTE_BLOCKS)):
            if one[field] not in allowed:
                raise AnswersError(f"{answers_file}: note {n}'s {field} is {one[field]!r}, and "
                                   f"the page writes one of {', '.join(allowed)}. Nothing from "
                                   f"any file of this import is recorded.")  # fmt: skip
        if not _NOTE_ID.fullmatch(one["id"]):
            raise AnswersError(f"{answers_file}: note {n}'s id is not one the page draws. "
                               f"Nothing from any file of this import is recorded.")  # fmt: skip
        if not _STAMP.fullmatch(one["built_from"]):
            raise AnswersError(f"{answers_file}: note {n} does not say what the paper it was "
                               f"made on was built from, as the page writes it. Nothing from "
                               f"any file of this import is recorded.")  # fmt: skip
    if not notes:
        return
    if not _STAMP.fullmatch(str(document.get("built_from") or "")):
        raise AnswersError(f"{answers_file} holds notes and does not say what the paper was "
                           f"built from, as the page writes it. Nothing from any file of this "
                           f"import is recorded.")  # fmt: skip
    paragraphs = document.get("paragraphs")
    if not isinstance(paragraphs, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and _PARAGRAPH.fullmatch(k)
            and _PARAGRAPH_READ.fullmatch(v) for k, v in paragraphs.items()):
        raise AnswersError(f"{answers_file} holds notes and no record of the paper's paragraphs "
                           f"as the page writes it. Nothing from any file of this import is "
                           f"recorded.")  # fmt: skip


def _held_to(answers_file: Path, document: dict, said: str, row: Row) -> None:
    page = f"page {row.bundle}, built for {row.person} on {row.built_on} ({REGISTER})"
    if document.get("schema") not in TOKENED:
        raise Refused(
            f"{answers_file} names {page}, and is written as {document.get('schema')!r}: that "
            f"page writes {' or '.join(map(repr, TOKENED))} with its token. Nothing from the "
            f"file is recorded."
        )
    token = str(document.get("token") or "")
    # Compared in constant time, though nothing here is a server: it costs nothing.
    if not token or not hmac.compare_digest(token_sha256(token), row.token_sha256):
        raise Refused(
            f"{answers_file} names {page}, and its token is not that page's. The file was "
            f"edited, or made from another page. Nothing from it is recorded; ask "
            f"{row.person} to save their answers from the page again."
        )
    if said != row.person:
        raise Refused(
            f"{answers_file} says it is by {said}, and it names {page}. Nothing from it is "
            f"recorded: a page's answers carry the name it was built for."
        )
    orcid = str(document.get("orcid") or "")
    if row.orcid and orcid != row.orcid:
        raise Refused(
            f"{answers_file} gives the ORCID iD {orcid or 'none'}, and it names {page}, built "
            f"for {row.orcid}. Nothing from it is recorded."
        )
    given = document.get("approves")
    if given and fingerprint_of(given["of"]) != row.approves:
        what = ("the approval in it is of another version than that page showed" if row.approves
                else "it holds an approval of the paper, which that page did not ask for")
        raise Refused(
            f"{answers_file} names {page}, and {what}. The file was edited. Nothing from it is "
            f"recorded; ask {row.person} to save their answers from the page again."
        )


def _resolved(project, said: str, orcid: str, answers_file: Path):
    """Who the file is by, as `people.resolve` finds them; None where no project was given."""
    if project is None:
        return None
    from manuscript_guard.approvals import AmbiguousAuthor
    from manuscript_guard.checking.people import Namesakes, SharedOrcid, resolve

    try:
        return resolve(project, said, orcid)
    except (AmbiguousAuthor, Namesakes, SharedOrcid) as exc:
        raise NoOnePerson(f"{answers_file}: {exc}") from exc
