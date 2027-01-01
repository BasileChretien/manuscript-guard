"""What a returned document changes, for a program to read: `import --json`.

An import says what it merges, what it leaves and why in sentences, as it goes. Each place that
says one tells it here as well, and `document` puts what was told into the object
`import.schema.json` describes. So the object repeats the import and decides nothing: `files` is
what `merge.rewritten` gives, which `--apply` writes, and what is left is the plan's.

What is told goes to the import being recorded (`recording`), which `cli_review.cmd_import`
starts, with `--json` and without, and the tests hold every import they run to the sentences it
printed (tests/held_json.py). Those that say why something is left (`WHY`) are printed from here,
so that a person and a program read the same ones.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.contracts import ContractError
from manuscript_guard.findings import lines_withheld

if TYPE_CHECKING:
    from manuscript_guard.hidden.screen import Reading
    from manuscript_guard.text_files import TextFiles
    from manuscript_guard.word_marks import Place

SCHEMA = "manuscript-guard/import/1"

#: Why nothing of the document's edits is imported, whatever they are.
MARKED_UP = "marked-up-copy"
NO_RECORD = "no-record"
UNDECIDED = "undecided"
NUMBERING = "numbering"
OLDER = "older-source"
WHICH = "which-document"
REFUSALS = (MARKED_UP, NO_RECORD, UNDECIDED, NUMBERING, OLDER, WHICH)

#: What came back and is left as it is.
REWORDED = "reworded"
DELETED = "deleted"
COPIED = "moved-and-reworded"
JOINED = "joined"
SECTION = "moved-to-another-section"
BESIDE_NEW = "moved-beside-new-text"
UNSAFE = "moved-where-lost"
ELSEWHERE = "moved-other"
NOT_FOUND = "not-found"
OTHER_TEXT = "other-text"
NOT_COMPARED = "not-compared"
NOT_RETURNED = "not-returned"
FORMATTING = "formatting"
LEFT = (REWORDED, DELETED, COPIED, JOINED, SECTION, BESIDE_NEW, UNSAFE, ELSEWHERE, NOT_FOUND,
        OTHER_TEXT, NOT_COMPARED, NOT_RETURNED, FORMATTING)  # fmt: skip

#: What stands at a place that changed.
PARAGRAPH, TEXT = "paragraph", "text"

#: Why each is left, and what to do. A paragraph reworded has the reasons of its refusal, and one
#: not compared the sentence that counts them (`cli_review._not_compared`).
WHY = {
    SECTION: (
        "Not applied: import only reorders paragraphs within a section, and a heading, "
        "a table, a figure, a list, a quotation or anything else without an identifier, "
        "another file, or a paragraph it holds in place ends one. An HTML comment or a "
        "`\\newpage` ends one too, though Word shows nothing there. It holds a paragraph "
        "Word shows as an empty line, one with a line such as `\\end{table}` directly "
        "under it in the .md, one with a `<!--` that never closes, and one Word shows as "
        "more than one paragraph. Move it in the .md yourself."
    ),
    ELSEWHERE: (
        "Not applied: each goes where the .md puts it. Move the heading or other text, "
        "the table's or figure's placeholder, or the equation, in the .md yourself; a "
        "caption goes with its table or figure."
    ),
    UNSAFE: (
        "Not applied, nor any other move in that section. With what would be around it, "
        "pandoc would read that paragraph as something other than itself - a definition, a "
        "heading, part of a comment: no identifier, so a later edit to it could not come "
        "back. Move them in the .md yourself."
    ),
    NOT_FOUND: (
        "Nothing about them is applied, and a paragraph moved past one cannot be seen. "
        "Tables and figures are built from the analysis: change them there, or remove "
        "the placeholder from the .md. An equation is edited in the .md."
    ),
    OTHER_TEXT: (
        "Not applied; make these edits in the .md. They also mark where sections "
        "begin, so a paragraph moved past one of them may not be reported as moved: "
        "compare the two documents as text before trusting the rest."
    ),
    BESIDE_NEW: (
        "Their section also came back with text the document as sent did not have - a "
        "paragraph split, a new one, a heading or caption edited - with a paragraph "
        "whose identifier is on other text, or with one among them that was not "
        "compared, so where each of its paragraphs now stands cannot be read with "
        "certainty. Move them in the .md yourself if the moves were intended."
    ),
    JOINED: (
        "Not applied: each of them is left as it was. Join them in the .md yourself "
        "if that was intended, and make any rewording there."
    ),
    COPIED: (
        "Nothing in the returned document says which paragraph the copy above is - "
        "Word did not record the move, or recorded one that did not take whole "
        "paragraphs - so it is not applied. Move the paragraph in the .md, and make any "
        "rewording there. Do not delete it and retype Word's copy: its numbers and "
        "citations would come back as typed text, not as bindings."
    ),
    DELETED: (
        "delete it in the .md yourself if that was intended. If it was moved instead, "
        "move it in the .md: retyped from Word's copy, its numbers and citations would "
        "come back as typed text."
    ),
    FORMATTING: (
        "Not applied: import takes words from Word, and not how they are set. Where you "
        "agree, set them so in the .md."
    ),
}


def on_another(kind: str) -> str:
    """Why a paragraph reported moved or deleted left its identifier on a `kind`, a figure or an
    equation."""
    return (
        f"Its identifier came back on the {kind} that stood after it, which has "
        f"no text: cut or deleted with Track Changes off, a paragraph leaves its "
        f"identifier on the paragraph after it. The {kind} is not read as a paragraph."
    )


def out_of_place(plan) -> tuple[list[tuple[str, str]], list[str], int]:
    """The headings, tables, figures and equations that came back somewhere else, the text that
    came back in another order, and how many of its first were in the one list and the other.

    Text out of place among texts that all came back, only reordered, is one reorder: named in
    both it was said twice, each list naming its own share of the items, and a swapped list item
    was called a heading. It is named first, so that one named in both is never cut from the
    end."""
    together = bool(plan.reordered)
    strayed = [(kind, text) for kind, text in plan.strayed if not (together and kind == TEXT)]
    folded = [text for kind, text in plan.strayed if (kind, text) not in strayed]
    rest = [*plan.reordered]
    for text in folded:
        if text in rest:
            rest.remove(text)
    return strayed, folded + rest, len(folded)


@dataclass
class Told:
    """One import, as it tells what it does."""

    document: str
    #: Whether what is told is written, and not only what would be.
    applied: bool
    part: str | None = None
    refused: dict[str, Any] | None = None
    files: list[dict[str, Any]] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)
    left: list[dict[str, Any]] = field(default_factory=list)
    comments: list[dict[str, Any]] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)
    suggestions: list[dict[str, Any]] = field(default_factory=list)
    answers: list[dict[str, Any]] = field(default_factory=list)
    replies: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: What the document hides from its reader, or says to a model, as `screen --json` says it.
    screened: dict[str, Any] = field(default_factory=dict)
    #: The names on the tracked changes of the document.
    changed_by: list[str] = field(default_factory=list)
    #: The files of the text as the import found them, which `files` holds the digests of.
    found: TextFiles | None = None
    #: The digest of the document as it was read, then each option that changes what is done.
    of: tuple[str, ...] = ()
    #: The files of the text, before anything of them was read.
    text: TextFiles | None = None
    #: With `--agreed`, whether what the import would do was what had been agreed to.
    agreed: bool | None = None
    #: The exit status, once it has ended.
    status: int | None = None

    def holds(self, digest: str) -> None:
        """Raise where the document, of that digest now, or the text is not what this import
        read: what is written next would not be what this one said."""
        if self.of[:1] != (digest,):
            raise ContractError(f"{self.document} changed while the command ran, so nothing was "
                                "written. Run it again.")  # fmt: skip
        if self.text is not None:
            self.text.unchanged()


_NOW: ContextVar[Told | None] = ContextVar("the import being recorded", default=None)


@contextlib.contextmanager
def recording(document: Path, *, applied: bool) -> Iterator[Told]:
    """The import that runs inside is recorded."""
    told = Told(document.name, applied)
    token = _NOW.set(told)
    try:
        yield told
    finally:
        _NOW.reset(token)


def refused(code: str, says: str, *, force: bool = False) -> str:
    """Nothing of the edits is imported, and why; `force` where `--force` imports them. Gives
    the sentence back, to print."""
    if (told := _NOW.get()) is not None:
        told.refused = {"code": code, "says": _folded(says), "force": force}
    return says


def note(says: str) -> str:
    """What the person should know of the import besides. Gives the sentence back, to print."""
    if (told := _NOW.get()) is not None and says.strip():
        told.notes.append(_folded(says))
    return says


def of_part(supplementary: bool) -> None:
    """Which of the paper's two documents came back."""
    if (told := _NOW.get()) is not None:
        told.part = "supplement" if supplementary else "main"


def asked(digest: str, *options: str) -> None:
    """The document as it was read, and the options that change what is done with it."""
    if (told := _NOW.get()) is not None:
        told.of = (digest, *options)


def over(text: TextFiles) -> None:
    """The files of the text, as they were before anything of them was read."""
    if (told := _NOW.get()) is not None:
        told.text = text


def hides(reading: Reading) -> None:
    """What the document hides from its reader (`hidden.screen`)."""
    if (told := _NOW.get()) is not None:
        from manuscript_guard.letters.told import screened

        told.screened = screened(reading)


def whose(names: Iterable[str]) -> None:
    """The names on the document's tracked changes."""
    if (told := _NOW.get()) is not None:
        told.changed_by = list(names)


def planned(project, known: Mapping[str, tuple], plan, *, found, sent: Mapping[str, str],
            followed: Iterable[str] = (), stranded: Mapping[str, str] | None = None,
            set_otherwise: Sequence[Place] = (),
            ) -> None:  # fmt: skip
    """What the plan writes and what it leaves, taken before it is written: a place is one of
    the text as it stood. `found` is that text's files; `sent` is each paragraph as the document
    that was sent printed it; `set_otherwise` is the words that came back in italics or the like."""
    if (told := _NOW.get()) is None:
        return
    from manuscript_guard.merge import rewritten

    told.found = found
    places = _Places(project, known, sent)
    told.files = found.told(rewritten(known, plan))
    told.changes = _changes(known, plan, places)
    told.left += _left(plan, places, set(followed), stranded or {})
    if set_otherwise:
        told.left.append(_group(FORMATTING, [places.words(one) for one in set_otherwise],
                                WHY[FORMATTING]))  # fmt: skip


def not_compared(strangers: Mapping[str, str], missing: Sequence[tuple[Sequence[str], str]],
                 says: str) -> None:  # fmt: skip
    """The paragraphs whose identifier the import could not vouch for: those that came back,
    with their text and what is said of them, and each group of those that did not."""
    if (told := _NOW.get()) is None:
        return
    if strangers:
        told.left.append(_group(NOT_COMPARED, [_item(name, now=text)
                                               for name, text in strangers.items()], says))
    told.left += [_group(NOT_RETURNED, [_item(name) for name in names], why)
                  for names, why in missing if names]  # fmt: skip


def commented(project, threads: Iterable) -> None:
    """The comments of the document, each with the paragraph it was made on, where one is
    vouched for."""
    if (told := _NOW.get()) is None:
        return
    from manuscript_guard.roundtrip import tagged_paragraphs

    places = _Places(project, tagged_paragraphs(project), {})
    for thread in threads:
        file, line = places.of(thread.where)
        told.comments.append({
            "key": thread.key, "by": thread.author, "date": thread.date, "text": thread.text,
            "on": thread.block, "words": thread.anchored,
            "paragraph": thread.where or None, "file": file, "line": line,
            "resolved": thread.resolved, "round": None,
            "replies": [reply.as_dict() for reply in thread.replies],
        })  # fmt: skip


def in_a_round(key: str, number: int) -> None:
    """The comment is a point of that revision round already, and is not filed again."""
    if (told := _NOW.get()) is not None:
        for one in told.comments:
            if one["key"] == key:
                one["round"] = number


def filed(project, filing, refused: str | None) -> None:
    """The record a commenter's comments go in, and what of them is new there."""
    if (told := _NOW.get()) is not None:
        told.records.append({
            "file": filing.path.relative_to(project.root).as_posix(),
            "new": list(filing.added), "extended": list(filing.extended),
            "kept": filing.kept, "reworded": list(filing.reworded),
            "refused": refused,
        })  # fmt: skip


def decided(decision) -> None:
    """What was done in Word with an edit the review panel suggested."""
    if (told := _NOW.get()) is not None:
        told.suggestions.append({
            "by": decision.offered["author"], "finding": decision.offered["finding"],
            "state": decision.state,
            "replies": [{"by": one.author or "", "text": one.text} for one in decision.replies],
        })  # fmt: skip


def answered(project, answer, *, closes: bool, says: str) -> None:
    """The answer a panel's finding gets in its record, or why it is left open."""
    if (told := _NOW.get()) is not None:
        told.answers.append({
            "file": answer.record.relative_to(project.root).as_posix(),
            "finding": answer.finding, "closes": closes, "says": _folded(says),
        })  # fmt: skip


def replied(found: Iterable) -> None:
    """The replies to the comments `references --comments` wrote."""
    if (told := _NOW.get()) is not None:
        told.replies += [{"entry": one.offered["entry"], "by": one.by, "text": one.text}
                         for one in found]  # fmt: skip


def fingerprint(told: Told) -> str:
    """16 hexadecimal digits that stand for all an import would do: the document it reads, how it
    was asked, and what it says it would write, file and leave."""
    would = {"of": told.of, "part": told.part, "refused": told.refused, **_what(told)}
    return hashlib.sha256(json.dumps(would, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _what(told: Told) -> dict[str, Any]:
    """What came back, and what becomes of each part of it."""
    return {
        "changed_by": told.changed_by,
        "files": told.files,
        "changes": told.changes,
        "left": told.left,
        "comments": told.comments,
        "records": told.records,
        "suggestions": told.suggestions,
        "answers": told.answers,
        "reference_replies": told.replies,
        "notes": told.notes,
    }


def document(told: Told) -> dict[str, Any]:
    """The import as `import --json` says it. Raises `TextChangedError` where nothing was
    written and a file of the text was saved since it was read: the text said here would not be
    the digest's. `--apply` holds each file to it as it writes."""
    if told.found is not None and not told.applied:
        told.found.unchanged()
    return {
        "schema": SCHEMA,
        "ok": told.status == 0,
        "applied": told.applied,
        "agreed": told.agreed,
        "fingerprint": None if told.applied else fingerprint(told),
        "document": told.document,
        "part": told.part,
        "refused": told.refused,
        "screened": told.screened,
        **_what(told),
    }


def as_json(told: Told) -> str:
    """What `import --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(document(told), indent=2, ensure_ascii=True)


def _folded(says: str) -> str:
    """A sentence laid out for a terminal, as one line."""
    return lines_withheld(" ".join(says.split()))


class _Places:
    """Where each paragraph stands in its file, and what it reads as."""

    def __init__(self, project, known: Mapping[str, tuple], sent: Mapping[str, str]) -> None:
        self.root, self.known, self.sent = project.root, known, sent
        self._texts: dict[Path, str] = {}

    def of(self, name: str) -> tuple[str | None, int | None]:
        """Its file, and the line it starts at; None for each where the import has none."""
        if name not in self.known:
            return None, None
        from manuscript_guard.contracts._schema import read_text

        path, _source, start = self.known[name]
        if path not in self._texts:
            self._texts[path] = read_text(path)
        inside = path.relative_to(self.root) if path.is_relative_to(self.root) else path
        return inside.as_posix(), self._texts[path].count("\n", 0, start) + 1

    def item(self, name: str, *, now: str | None = None) -> dict[str, Any]:
        """The paragraph, what it was in the document sent, and what came back of it."""
        file, line = self.of(name)
        was = self.sent.get(name)
        if was is None and name in self.known:
            was = self.known[name][1]
        return _item(name, file=file, line=line, was=was, now=now)

    def words(self, one: Place) -> dict[str, Any]:
        """Words of a paragraph that are set otherwise."""
        file, line = (None, None) if one.paragraph is None else self.of(one.paragraph)
        return _item(one.paragraph, what=TEXT, file=file, line=line, was=one.was, now=one.now)


def place_of(project, known: Mapping[str, tuple], name: str | None) -> str:
    """Where a paragraph stands, as `file:line`; nothing for one with no identifier."""
    file, line = (None, None) if name is None else _Places(project, known, {}).of(name)
    return "" if file is None else f"{file}:{line}"


def _item(name: str | None = None, *, what: str = PARAGRAPH, file: str | None = None,
          line: int | None = None, was: str | None = None,
          now: str | None = None) -> dict[str, Any]:  # fmt: skip
    from manuscript_guard.roundtrip import AS_SENT

    return {"what": what, "paragraph": None if name is None else name.removesuffix(AS_SENT),
            "file": file, "line": line, "was": was, "now": now}  # fmt: skip


def _group(kind: str, items: list[dict[str, Any]], *why: str) -> dict[str, Any]:
    return {"kind": kind, "why": [_folded(one) for one in why], "items": items}


def _changes(known: Mapping[str, tuple], plan, places: _Places) -> list[dict[str, Any]]:
    """Each paragraph the plan writes in other words, in another place or both, in the order
    the text has them."""
    moved = {name for name, _was_at, _now_at in plan.moved}
    changes = []
    for name in sorted({*plan.merged, *moved}, key=lambda one: (str(known[one][0]), known[one][2])):
        file, line = places.of(name)
        source = known[name][1]
        changes.append({
            "paragraph": name, "file": file, "line": line,
            "was": source, "now": plan.merged.get(name, source), "moved": name in moved,
            "plain": list(plan.flattened.get(name, ())),
        })  # fmt: skip
    return changes


def _left(plan, places: _Places, followed: set[str],
          stranded: Mapping[str, str]) -> list[dict[str, Any]]:  # fmt: skip
    """Each thing that came back and is not applied, as the terminal lists them."""
    def alone(kind: str, name: str, now: str | None = None) -> dict[str, Any]:
        more = [on_another(stranded[name])] if name in stranded else []
        return _group(kind, [places.item(name, now=now)], WHY[kind], *more)

    strayed, reordered, _shown = out_of_place(plan)
    groups = [_group(REWORDED, [places.item(one.name, now=one.text)], *one.why)
              for one in plan.refused]  # fmt: skip
    for name in sorted(plan.misplaced):
        since = ("The .md changed above it since the build: check before moving it.",)
        groups.append(_group(SECTION, [places.item(name)], WHY[SECTION],
                             *(since if name in followed else ())))  # fmt: skip
    if strayed:
        groups.append(_group(ELSEWHERE, [_item(what=kind, was=text or None, now=text or None)
                                         for kind, text in strayed], WHY[ELSEWHERE]))
    for name, lost in plan.held_back:
        both = [places.item(name)] + ([places.item(lost)] if lost != name else [])
        groups.append(_group(UNSAFE, both, WHY[UNSAFE]))
    if plan.lost:
        groups.append(_group(NOT_FOUND, [_item(what=kind) for kind in plan.lost], WHY[NOT_FOUND]))
    other = [*(_item(what=TEXT, was=text) for text in plan.vanished),
             *(_item(what=TEXT, now=text) for text in plan.unidentified),
             *(_item(what=TEXT, was=text, now=text) for text in reordered)]  # fmt: skip
    if other:
        groups.append(_group(OTHER_TEXT, other, WHY[OTHER_TEXT]))
    if plan.withheld:
        beside = [*map(places.item, plan.withheld),
                  *(_item(what=TEXT, now=text) for text in plan.held_by)]  # fmt: skip
        groups.append(_group(BESIDE_NEW, beside, WHY[BESIDE_NEW]))
    groups += [_group(JOINED, [places.item(name) for name in group], WHY[JOINED])
               for group in plan.joined]  # fmt: skip
    groups += [alone(COPIED, name, text) for name, text in plan.displaced]
    groups += [alone(DELETED, name) for name in plan.gone]
    return groups
