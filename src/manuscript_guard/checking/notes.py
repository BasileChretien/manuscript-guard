"""A co-author's notes on the paper, written in the reading view of their checker page, filed as a
comment left in Word is filed.

DESIGN.md, "A co-author reads the paper where its checks are", has the reasons; Basile chose the
note on 2026-12-18. The page draws an identifier for each note, and sends the notes back in the
answers file with what the paper was built from (the stamp a Word copy built from the same text
carries) and what each of its paragraphs read then (`roundtrip.paragraph_record`, as a Word copy
records it). So a note is filed exactly as a Word comment is (`filed_comments`):

* in the record of that person's comments on the build it was made on, `review/comments/
  <document>-<build>/<person>.yaml`, beside the comments they left in a Word copy built from the
  same text. A note made on an earlier page and placed again by a later one, on text that reads
  as it did, is the later build's; one the later page could not place stays its first build's;
* known again by its identifier, `page:<id>`, so that a file saved twice files nothing twice and
  a note reworded since is kept as first filed, and said to read differently;
* on the paragraph it was made on, by the identifier the build gives it, only where that
  identifier is vouched for as a returned Word copy's is (`roundtrip.numbering_of_record`): the
  paragraph reads now as it did when the page was built, or is followed to where it stands now.
  Only a note of the build whose record the file carries is vouched for. Otherwise it keeps the
  words it was made on and is marked as not matched.

A note's words are the co-author's, stored as they are and never read as an instruction, as a
comment's are. G11 then holds it until the author answers it in the record.
"""

from __future__ import annotations

from datetime import date

from manuscript_guard.checking.answers import Answers
from manuscript_guard.filed_comments import (
    ANCHOR_KEPT,
    SUPPLEMENTARY,
    Filing,
    Thread,
    plan_filing,
)

#: How a note from the page is known again, before its identifier.
PAGE_KEY = "page"


def threads(project, answers: Answers) -> dict[tuple[bool, str], list[Thread]]:
    """The notes of one answers file as comment threads, by whether they were made in the
    supplement and the build they were made on, each on the paragraph its identifier is vouched
    for as naming now."""
    from manuscript_guard.filed_comments import _digest
    from manuscript_guard.roundtrip import numbering_of_record, tagged_paragraphs

    notes = answers.document.get("notes") or []
    if not notes:
        return {}
    numbered = numbering_of_record(project, dict(answers.document.get("paragraphs") or {}))
    vouched = {name: name for name in numbered.trusted} | dict(numbered.followed)
    sources = {name: entry[1] for name, entry in tagged_paragraphs(project).items()}
    stamp = answers.document["built_from"]
    out: dict[tuple[bool, str], list[Thread]] = {}
    for note in notes:
        # Whatever its kind: a paragraph the build tags inside a list item, a quotation or a
        # caption is shown with its identifier, and a Word comment on one is placed by it.
        named = note["where"]
        where = vouched.get(named, "") if note["built_from"] == stamp else ""
        source = sources.get(where) if where else None
        anchored = note["anchored"]
        if len(anchored) > ANCHOR_KEPT:
            anchored = anchored[:ANCHOR_KEPT] + " [...]"
        thread = Thread(
            key=f"{PAGE_KEY}:{note['id']}",
            author=answers.by,
            date=note["at"][:10],
            text=note["text"],
            block=note["block"],
            anchored=anchored,
            where=where if source is not None else "",
            paragraph_sha256=_digest(source) if source is not None else "",
            unmatched=bool(named) and source is None,
        )
        out.setdefault((note["document"] == SUPPLEMENTARY, note["built_from"]), []).append(thread)
    return out


def plan(project, answers: Answers, today: str | None = None) -> list[Filing]:
    """What filing the notes of one answers file would do, one `Filing` per document they were
    made in. Nothing is written: `filed_comments.write_filing` writes one."""
    return [
        filing
        for (supplementary, stamp), made in threads(project, answers).items()
        for filing in plan_filing(project, made, stamp=stamp, printed=None,
                                  supplementary=supplementary,
                                  today=today or date.today().isoformat())  # fmt: skip
    ]


def from_page(key: str) -> bool:
    """Whether a filed finding's key is a note's from the checker page."""
    return key.startswith(f"{PAGE_KEY}:")
