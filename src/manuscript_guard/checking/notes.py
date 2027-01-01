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
* known again by its identifier, `page:<id>`, in any record of that person's, whatever build it
  was filed under and wherever the record now is: a file saved twice, or a later page that
  placed the note again as of its own build, files nothing twice (round 1 of #1176), and a note
  reworded since is kept as first filed, and said to read differently. While a record that
  cannot be read names one of the file's notes, whatever the record's name, whether the note is
  filed in it cannot be told, and none of the file's notes is filed (round 2 of #1176, round 1
  of #1179); one that names none of them cannot hold one, and the notes are filed, but for those
  its own build would put in it, which it cannot be written to (`plan_filing`, round 1 of #1180);
* on the paragraph it was made on, by the identifier the build gives it, only where that
  identifier is vouched for as a returned Word copy's is (`roundtrip.numbering_of_record`): the
  paragraph reads now as it did when the page was built, or is followed to where it stands now.
  Only a note of the build whose record the file carries is vouched for. Otherwise it keeps the
  words it was made on and is marked as not matched.

A note's words are the co-author's, stored as they are and never read as an instruction, as a
comment's are. G11 then holds it until the author answers it in the record.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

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
        # On a paragraph only, as a Word comment is (`filed_comments.threads`): the build tags no
        # paragraph in a list or a quotation (`roundtrip.tag`), and the page sends an identifier
        # with no other kind.
        named = note["where"] if note["block"] == "paragraph" else ""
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


#: Why no note of a file is filed while a record that names one of them cannot be read.
UNREAD = ("it cannot be read as a comments record, and it names a note of this file, which may "
          "be filed in it already; put it right, then import again")  # fmt: skip


def _filed_under(
    project, commenter: str, ids: set[str], pending: Mapping[Path, dict]
) -> tuple[list[Path], dict[str, tuple[Path, str, str]]]:
    """The records that cannot be read and whose text names one of the notes `ids`, whatever
    the record's name or person: whether the note is filed there cannot be told (Basile,
    2026-12-18, round 1 of #1179); and each note from the page filed already in a record of
    `commenter`'s that can, with the record, the finding's id and its words: the first, where a
    record copied by hand holds it twice. By the record's place as it is, not where its build
    would put it: a record moved by hand is where the note is filed."""
    from manuscript_guard.contracts._schema import ContractError, read_structured
    from manuscript_guard.filed_comments import records
    from manuscript_guard.gates.review import reading_slug

    slug = reading_slug(commenter) or "unnamed"
    named = [identifier.encode("utf-8") for identifier in ids if identifier]
    unread: list[Path] = []
    found: dict[str, tuple[Path, str, str]] = {}
    for path in sorted({*records(project), *pending}):
        try:
            record = pending[path] if path in pending else read_structured(path)
        except (ContractError, OSError, ValueError, RecursionError):
            record = None
        if not isinstance(record, dict) or not isinstance(record.get("findings"), list):
            try:
                text = path.read_bytes()
            except OSError:
                text = None
            # A note's identifier is drawn at random: found in the text, it is that note.
            if text is None or any(identifier in text for identifier in named):
                unread.append(path)
            continue
        if (reading_slug(str(record.get("commenter"))) or "unnamed") != slug:
            continue
        for finding in record["findings"]:
            key = finding.get("key") if isinstance(finding, dict) else None
            if isinstance(key, str) and from_page(key):
                found.setdefault(key, (path, str(finding.get("id")), str(finding.get("finding"))))
    return unread, found


def plan(project, answers: Answers, today: str | None = None,
         pending: Mapping[Path, dict] | None = None) -> list[Filing]:  # fmt: skip
    """What filing the notes of one answers file would do: one `Filing` per document they are
    filed in, and one per record holding notes filed already. Nothing is written:
    `filed_comments.write_filing` writes one. `pending` are the records the files before it in
    one import would write, each as it would then be."""
    pending = pending or {}
    made = threads(project, answers)
    if not made:
        return []
    ids = {str(note.get("id") or "") for note in answers.document.get("notes") or []}
    unread, filed = _filed_under(project, answers.by, ids, pending)
    if unread:
        return [Filing(path, answers.by, refused=UNREAD) for path in unread]
    out: list[Filing] = []
    known: dict[Path, tuple[int, tuple[str, ...]]] = {}
    for (supplementary, stamp), group in made.items():
        new = [thread for thread in group if thread.key not in filed]
        for thread in group:
            if thread.key in filed:
                path, identifier, words = filed[thread.key]
                kept, reworded = known.get(path, (0, ()))
                # Counted as kept reworded or not, as `plan_filing` counts a Word comment.
                known[path] = (kept + 1, reworded + ((identifier,) if words != thread.text else ()))
        if new:
            out += plan_filing(project, new, stamp=stamp, printed=None, supplementary=supplementary,
                               today=today or date.today().isoformat(),
                               pending=pending)  # fmt: skip
    out += [Filing(path, answers.by, kept=kept, reworded=reworded)
            for path, (kept, reworded) in known.items()]  # fmt: skip
    return out


def from_page(key: str) -> bool:
    """Whether a filed finding's key is a note's from the checker page."""
    return key.startswith(f"{PAGE_KEY}:")
