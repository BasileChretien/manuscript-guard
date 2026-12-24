"""What a Word file holds besides its text, for the editor or the referee it was sent to.

A submission sent with its tracked changes still in it, a comment left in, text formatted as
hidden, or the names of the people who edited it in its properties, says things its authors
did not mean to send. Each is read from the document's XML as Word writes it, exactly, and
counted (`document_facts`):

- tracked insertions and deletions: each `w:ins` and `w:del` that holds text, in the body,
  the notes, the headers and the footers. A change Word marks on a paragraph mark alone, or
  on formatting, holds no text and is not counted;
- tracked moves: each move once, by the name Word gives the range it was moved to
  (`w:moveToRangeStart`), however many paragraphs it wraps in a `w:moveTo` of their own
  (Word 365, 2026-10-29); a `w:moveTo` that holds text in no named range counts once;
- comments: each `w:comment` of `word/comments.xml`;
- hidden text, as `hidden.read_hidden` reads it: each run with text hidden by its own
  properties or by its styles (`w:vanish`), or in a picture or a box Word does not show;
  and, said where there are any, the runs a reader cannot see for their colour or their
  size, the words with zero-width characters inside them, and the places that hold words
  to a model;
- the names Word keeps, each with the field it is in: the document's author (`dc:creator`)
  and last editor (`cp:lastModifiedBy`), the author of each tracked change and comment
  (`w:author`), and the people `word/people.xml` lists.

None of it is counted by `--strict`: some journals ask for a revision with its changes
tracked. Whether a name there is one of the authors' is the blinding check's
(`auditing.journal`), with `--authors`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.hidden import BACKGROUND, HIDDEN, TINY, TO_A_MODEL, ZERO_WIDTH, read_hidden
from manuscript_guard.hidden.words import printable
from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part
from manuscript_guard.said import in_turn, reworded, say

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_CORE = {
    "{http://purl.org/dc/elements/1.1/}creator": say("the document's author (dc:creator)"),
    "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}lastModifiedBy": say(
        "the document's last editor (cp:lastModifiedBy)"
    ),
}
#: Where an author of a tracked change or a comment is written: the body, the notes, the
#: comments, the headers and the footers.
_PARTS = ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml")
_HEADER_FOOTER = ("word/header", "word/footer")
#: What a tracked change that holds text holds it in.
_TEXT = (f"{_W}t", f"{_W}delText", f"{_W}instrText", f"{_W}delInstrText")


@dataclass
class DocumentFacts:
    """What one .docx holds besides its text."""

    path: Path
    insertions: int = 0
    deletions: int = 0
    moves: int = 0
    comments: int = 0
    hidden: int = 0
    #: Runs of text a reader cannot see for their colour or their size.
    unseen: int = 0
    #: Words with a zero-width character inside them, and runs of tag characters.
    zero_width: int = 0
    #: Places that hold words to a model.
    to_a_model: int = 0
    #: The parts not read for hidden text, each with why.
    parts_unread: tuple[str, ...] = ()
    #: Each name Word keeps, with the field it is in, in the order read, once per field.
    people: list[tuple[str, str]] = field(default_factory=list)
    #: Why the document could not be read, where it could not.
    note: str = ""
    #: Whether it is a PDF, which holds no tracked change, comment or hidden text as Word
    #: keeps them, and whose Author field alone is read (`pdf_facts`).
    pdf: bool = False
    #: For a PDF, why its Author field was not read, where it was not.
    unread: str = ""


def _parts(names: list[str]) -> list[str]:
    return [name for name in names if name in _PARTS or (
        name.startswith(_HEADER_FOOTER) and name.endswith(".xml"))]  # fmt: skip


def _holds_text(element) -> bool:
    return any(node.tag in _TEXT and (node.text or "").strip() for node in element.iter())


def _elements(root):
    """Each element of a part, in document order, but those of an AlternateContent's
    fallback: Word writes a text box twice, the fallback for readers that predate it, and
    `text.docx` reads only the choice (round 2 of #478: a change in a box counted twice)."""
    stack = [root]
    while stack:
        element = stack.pop()
        if element.tag == _FALLBACK:
            continue
        yield element
        stack.extend(reversed(list(element)))


def _moves(root) -> int:
    """The moves of one part, each once: the named ranges a move went to, and each `w:moveTo`
    holding text outside any of them. Word wraps each paragraph of a move in a `w:moveTo` of
    its own, between one `w:moveToRangeStart` and its `w:moveToRangeEnd`."""
    named: set[str] = set()
    open_ranges: set[str] = set()
    alone = 0
    for element in _elements(root):
        if element.tag == f"{_W}moveToRangeStart":
            open_ranges.add(element.get(f"{_W}id", ""))
            named.add(element.get(f"{_W}name") or f"#{element.get(f'{_W}id', '')}")
        elif element.tag == f"{_W}moveToRangeEnd":
            open_ranges.discard(element.get(f"{_W}id", ""))
        elif element.tag == f"{_W}moveTo" and not open_ranges and _holds_text(element):
            alone += 1
    return len(named) + alone


def document_facts(path: Path) -> DocumentFacts:
    """What `path`, a .docx, holds besides its text (see the module's docstring)."""
    facts = DocumentFacts(path)
    try:
        with open_archive(path) as archive:
            names = archive.namelist()
            authors: list[str] = []
            for name in _parts(names):
                root = read_part(archive, name)
                facts.moves += _moves(root)
                for element in _elements(root):
                    if element.tag in (f"{_W}ins", f"{_W}del") and _holds_text(element):
                        if element.tag == f"{_W}ins":
                            facts.insertions += 1
                        else:
                            facts.deletions += 1
                    elif element.tag == f"{_W}comment" and name == "word/comments.xml":
                        facts.comments += 1
                    author = element.get(f"{_W}author")
                    if author and author.strip() and author.strip() not in authors:
                        authors.append(author.strip())
            if "docProps/core.xml" in names:
                for node in read_part(archive, "docProps/core.xml"):
                    if node.tag in _CORE and node.text and node.text.strip():
                        facts.people.append((_CORE[node.tag], node.text.strip()))
            facts.people += [(say("the author of a tracked change or a comment (w:author)"), a)
                             for a in authors]  # fmt: skip
            if "word/people.xml" in names:
                listed = []
                for node in read_part(archive, "word/people.xml").iter(f"{_W15}person"):
                    person = (node.get(f"{_W15}author") or "").strip()
                    if person and person not in listed:
                        listed.append(person)
                facts.people += [(say("the people who edited it (word/people.xml)"), p)
                                 for p in listed]  # fmt: skip
        _hidden_facts(facts)
    except UnsafeDocument as exc:
        facts.note = reworded(
            say("{file} could not be read for what it holds besides its text: {why}",
                file=path.name, why=str(exc)), printable)  # fmt: skip
    return facts


def _hidden_facts(facts: DocumentFacts) -> None:
    """What `hidden.read_hidden` finds in the document, counted."""
    reading = read_hidden(facts.path)
    kinds = [item.kind for item in reading.found]
    facts.hidden = sum(item.runs for item in reading.found if item.kind == HIDDEN)
    facts.unseen = sum(item.runs for item in reading.found if item.kind in (BACKGROUND, TINY))
    facts.zero_width = kinds.count(ZERO_WIDTH)
    facts.to_a_model = kinds.count(TO_A_MODEL)
    facts.parts_unread = reading.unread


def pdf_facts(path: Path) -> DocumentFacts:
    """What a PDF holds besides its text, as far as it is read: the Author of its Info
    dictionary, through `pdfinfo` (`auditing.pdf.author`). Its other fields, its XMP
    metadata and its annotations are not read (DESIGN.md, Known gaps)."""
    from manuscript_guard.auditing.pdf import AUTHOR_FIELD, author

    name, why = author(path)
    facts = DocumentFacts(path, pdf=True, unread=why if name is None else "")
    if name:
        facts.people.append((AUTHOR_FIELD, name))
    return facts


def described(facts: DocumentFacts) -> str:
    """One line of what the document holds: its tracked changes, comments and hidden text."""
    if facts.note:
        return facts.note
    if facts.pdf:
        return say("{file}: a PDF, whose tracked changes, comments and hidden text, a Word "
                   "file's, are not read, nor its annotations; its Author field was not read: "
                   "{why}" if facts.unread else
                   "{file}: a PDF, whose tracked changes, comments and hidden text, a Word "
                   "file's, are not read, nor its annotations", file=facts.path.name,
                   why=facts.unread)  # fmt: skip
    count = facts.insertions
    held = [say("{count} tracked insertion" if count == 1 else "{count} tracked insertions",
                count=count)]  # fmt: skip
    count = facts.deletions
    held.append(say("{count} tracked deletion" if count == 1 else "{count} tracked deletions",
                    count=count))  # fmt: skip
    count = facts.moves
    held.append(say("{count} tracked move" if count == 1 else "{count} tracked moves",
                    count=count))  # fmt: skip
    count = facts.comments
    held.append(say("{count} comment" if count == 1 else "{count} comments", count=count))
    count = facts.hidden
    held.append(say("{count} run of hidden text" if count == 1 else "{count} runs of hidden text",
                    count=count))  # fmt: skip
    # Said where there are any, so that a document with none reads as it always has.
    if count := facts.unseen:
        held.append(say("{count} run of text too faint or too small to read" if count == 1 else
                        "{count} runs of text too faint or too small to read",
                        count=count))  # fmt: skip
    if count := facts.zero_width:
        held.append(say("{count} word with zero-width characters in it" if count == 1 else
                        "{count} words with zero-width characters in them",
                        count=count))  # fmt: skip
    if count := facts.to_a_model:
        held.append(say("{count} place with words to a model" if count == 1 else
                        "{count} places with words to a model", count=count))  # fmt: skip
    return say("{file}: {held}; not read for hidden text: {parts}" if facts.parts_unread else
               "{file}: {held}", file=facts.path.name, held=held,
               parts=in_turn(facts.parts_unread))  # fmt: skip
