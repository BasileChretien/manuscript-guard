"""The comments co-authors left in Word, for a program to show them: `comments` in what
`review --json` prints (`review_told.py`).

It says what `gates/comments.py` reads of each record, and where that gate finds a comment's
paragraph now. What the commenter wrote is under `raised` and what the check says under
`findings`, as for a reading, so that `review --answer` takes either by the same names: the
record's `file` and `digest`, the comment's `id` and its place in `raised`.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from manuscript_guard.checking.notes import from_page
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.filed_comments import SUPPLEMENTARY, records
from manuscript_guard.findings import Finding
from manuscript_guard.gates.comments import _answered, _Places, _read
from manuscript_guard.gates.revision import _passages

#: What became of the paragraph a comment was made on: it stands as it was when the comment was
#: filed, or it does not; or nobody can say.
AS_FILED, CHANGED, NOT_KNOWN = "as-filed", "changed", "not-known"
_ANSWER = ("resolution", "resolved_on", "overridden", "overridden_by")


def told(
    project: Project, said: Iterable[tuple[Finding, dict[str, Any]]],
    digests: dict[Path, str | None],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:  # fmt: skip
    """Each record of comments that can be read, and what the check says of the others. `said`
    is each finding of `check_comments`, in its order, with what `check --json` gives of it;
    `digests` are of the records, taken before that gate read them."""
    by: dict[Path | None, list[tuple[Finding, dict[str, Any]]]] = {}
    for finding, keyed in said:
        by.setdefault(finding.path, []).append((finding, keyed))
    read = [(path, document) for path in records(project)
            if (document := _read(path)[0]) is not None]  # fmt: skip
    places = _Places(project)
    # In the comment's own document: a supplement may repeat a paragraph that the paper changed.
    passages = {which: _known(project, which) for which in
                {document["document"] == SUPPLEMENTARY for _path, document in read}}  # fmt: skip
    rows = []
    for path, document in read:
        mine = by.pop(path, [])
        # The gate says one of each comment with no answer, in the order of the record.
        opened = iter([keyed for finding, keyed in mine if finding.code == "comment-unanswered"])
        supplementary = document["document"] == SUPPLEMENTARY
        raised = [
            {**_comment(one, places.of(one, supplementary), passages[supplementary]),
             "findings": [] if _answered(one) else [keyed for keyed in (next(opened, None),)
                                                    if keyed is not None]}
            for one in document["findings"]
        ]  # fmt: skip
        rows.append({
            "file": path.relative_to(project.root).as_posix(),
            "digest": digests.get(path),
            "commenter": document["commenter"],
            "document": document["document"],
            "filed_on": document["filed_on"],
            "counts": {"raised": len(raised), "open": sum(not one["answered"] for one in raised)},
            "raised": raised,
            "findings": [keyed for finding, keyed in mine if finding.code != "comment-unanswered"],
        })  # fmt: skip
    return rows, [keyed for left in by.values() for _finding, keyed in left]


def _known(project: Project, supplementary: bool) -> set[str] | None:
    """The digest of each passage of the paper or of its supplement, or None where it cannot be
    read."""
    try:
        return _passages(project, supplementary=supplementary)
    except ContractError:
        return None


def _comment(
    one: dict[str, Any], at: tuple[str, int] | None, passages: set[str] | None
) -> dict[str, Any]:
    digest = one.get("paragraph_sha256")
    answered = _answered(one)
    return {
        "id": one["id"],
        "severity": one["severity"],
        "finding": one["finding"],
        "date": one.get("date"),
        "block": one["block"],
        "anchored": one["anchored"],
        "at": None if at is None else {"file": at[0], "line": at[1]},
        "paragraph": NOT_KNOWN if not digest or passages is None
        else AS_FILED if digest in passages else CHANGED,
        "on_the_page": from_page(str(one.get("key") or "")),
        "resolved_in_word": bool(one.get("resolved_in_word")),
        "replies": [{"by": reply["by"], "date": reply.get("date"), "text": reply["text"]}
                    for reply in one.get("replies", ())],
        "answered": answered,
        "answer": {name: one.get(name) for name in _ANSWER} if answered else None,
    }  # fmt: skip


__all__ = ["told"]
