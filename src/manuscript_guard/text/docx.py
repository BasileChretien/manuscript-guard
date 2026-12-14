"""Reading the text of a Word document, correctly.

Two details decide whether an audit of an existing paper works at all, and both were learned
the hard way in the project that preceded this one.

**Table cells must be separated.** Word stores a row as a sequence of cells with no
separator between their text. Concatenating naively turns the row

    Unique publishers | 39 | 20 | 26 | 16

into `Unique publishers39202616`, which reads as the single number 39,202,616. No cell can
then be matched against anything, so every table in the paper is silently skipped — and a
wrong count in Table 1 survived every check for exactly that reason.

**Tracked changes must be resolved.** A document under review contains both the old text and
the new. Reading it raw gives numbers that were deleted and numbers that were inserted, mixed
together, so the audit reports corrections as errors and misses the text that will actually
be published. Insertions are kept and deletions dropped, which is what the reader will see,
and so is text moved away: the reader sees it where it was moved to. A deleted line break
or tab is dropped with the text, not read as a space, and a paragraph whose mark was deleted
or moved away runs on into the next with nothing between them, as Word joins them. A table
row deleted or moved away is dropped whole, its cells and lines with its text.

**The body and the notes are kept apart**, and the body says which of its lines are
headings. Both are for finding the reference list: the audit drops it, and used to drop
everything after its heading too — every appendix, and every footnote and endnote, because
the notes were read after the body. A heading is the only thing that says where a reference
list ends, and in Word only a paragraph's style says it is one.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from manuscript_guard.docxtext import W16SE, extended_symbol, runs_on
from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part
from manuscript_guard.text.tables import Table, TableCell
from manuscript_guard.text.word_numbering import Numbering
from manuscript_guard.wordfonts import Fonts, symbol

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

PARTS = ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml")
BODY, NOTES = PARTS[0], PARTS[1:]

# Put in front of a heading paragraph, or one inside a table cell, while the text is
# assembled, and taken out once its line is known. XML 1.0 cannot carry these characters,
# so no document text contains them.
_HEADING_MARK = "\x1e"
_CELL_MARK = "\x1f"
# And after the cell mark, on the first line of each cell of a table that is not inside
# another: a table opens here, a row does, and a cell does, once for each column it spans.
# Inside a cell's line, around the text of a run raised as superscript, and in place of a
# footnote's or an endnote's reference mark: what a row's label points to a note with.
# Taken out with the others, so that the body reads as it did without them.
_TABLE_MARK = "\x1b"
_ROW_MARK = "\x1d"
_COLUMN_MARK = "\x1c"
_RAISED = "\x1a"
_NOTE_REFERENCE = "\x19"
# After the heading mark, on the line of a body paragraph outside a table that Word numbers:
# the numbering is the next of those `_part_text` lists, in the order of the marks.
_NUMBERED_MARK = "\x18"
# In front of the line of a body paragraph outside a table, in no heading style, every word
# of which is in bold, as pandoc reads bold (`_run_bold`); after the numbering mark, where
# Word numbers it.
_BOLD_MARK = "\x17"
# In front of the line of a body paragraph outside a table and a text box, in no heading
# style and no caption style, that holds words and no link or note's mark, and that pandoc
# reads as no item of a list but the lone item of a numbered one (`_in_lists`): a line a
# section's title can be typed as (`DocxText.typed`). Before the bold mark, and after the
# numbering mark, where Word numbers it.
_TYPED_MARK = "\x16"
# After the bold mark, on the line of a body paragraph outside a table and a text box, in no
# heading style and not numbered by Word, that is in a caption style (`_caption_styles`).
_CAPTION_MARK = "\x15"
# After the text of a run raised as superscript, directly or by its character style, that
# holds a digit, wherever it is: what says a line holds a number set as a superscript
# citation is, though its digits run on into the word before it once the marks are gone
# (`DocxText.raised`).
_RAISED_DIGIT = "\x14"
# At the end of the line of a body paragraph outside a table and a text box that holds words
# and that a reference manager or Word marks as its reference list (`_listed_paragraphs`):
# what marks it is the next of those `_part_text` lists, in the order of the marks. Not on
# an empty line, which `_tidy` folds into the empty lines around it, as it did before.
_LISTED_MARK = "\x13"
_MARKS = (_HEADING_MARK, _CELL_MARK, _TABLE_MARK, _ROW_MARK, _COLUMN_MARK, _RAISED,
          _NOTE_REFERENCE, _NUMBERED_MARK, _BOLD_MARK, _TYPED_MARK, _CAPTION_MARK,
          _RAISED_DIGIT, _LISTED_MARK)  # fmt: skip
#: The names of the paragraph styles a reference list is set in, in small letters, with how
#: the audit names each: Word's built-in "Bibliography", named so in every language, which
#: Zotero and Word's References tab write a list in, and EndNote's. A list in one is a list
#: with no field round it too, as Zotero's "Unlink citations" leaves one (Basile,
#: 2026-12-14). By id where the document defines no style with that id or that name, as
#: `_heading_styles` reads "Heading1".
BIBLIOGRAPHY_STYLES = {
    "bibliography": 'the style "Bibliography"',
    "endnote bibliography": 'the style "EndNote Bibliography"',
}
_BIBLIOGRAPHY_IDS = {"Bibliography": "bibliography", "EndNoteBibliography": "endnote bibliography"}
#: The names of the paragraph styles pandoc reads as a caption, in small letters: Word's own,
#: named "caption" in every language as "heading 1" is the heading's, and the two pandoc
#: writes (3.9.0.2: a paragraph in one beside a table is the table's caption to it, and one
#: in a style whose id is "Caption" and whose name is another is not).
_CAPTION_NAMES = frozenset({"caption", "table caption", "image caption"})
_STRUCTURE = re.compile(f"{_CELL_MARK}({_TABLE_MARK}?)({_ROW_MARK}?)({_COLUMN_MARK}*)")
_RAISED_TEXT = re.compile(f"{_RAISED}([^{_RAISED}]*){_RAISED}")
_NOTE_REFERENCES = {W + "footnoteReference", W + "endnoteReference"}
_HEADING_NAME = re.compile(r"heading\s*[1-9]", re.IGNORECASE)


class NotADocx(Exception):
    """The file is not a readable Word document."""


@dataclass(frozen=True)
class DocxText:
    """A document's text: the body, then the footnotes and endnotes, read apart."""

    body: str
    notes: str
    #: 0-based indexes of the lines of `body` styled as a heading: a line's paragraph, or for
    #: paragraphs joined by a mark deleted or moved away, the last of them.
    headings: frozenset[int]
    #: 0-based indexes of the lines of `body` inside a table cell, where "References" is a
    #: column header rather than the start of a bibliography.
    cells: frozenset[int] = frozenset()
    #: Each table that is not inside another, as rows of cells: what `audit` reads an n (%)
    #: in. A superscript is written `^a^`, as Markdown writes one.
    tables: tuple[Table, ...] = ()
    #: Each line of `body` outside a table whose paragraph Word numbers, 1-based, with the
    #: count it is in, whether that count prints 1, 2, 3 from 1 (`word_numbering`), and its
    #: place in the count, every paragraph of it outside a table counted, an empty one too,
    #: which Word numbers (Word 16, over COM), and none in a table's cell (DESIGN.md, "Known
    #: gaps"): what says a reference list is numbered by Word rather than typed, and what
    #: number Word prints for each entry.
    numbering: tuple[tuple[int, str, bool, int], ...] = ()
    #: The level of each line in `headings`, 1 for "heading 1": by 0-based line, what the
    #: audit's Abstract against Results places a line under (`gates.reported.Walk`). None
    #: where every line of `headings` is a table's cell, which then place nothing, or where
    #: they name no section and the typed titles are read instead (`styles_set_aside`).
    heading_levels: tuple[tuple[int, int], ...] = ()
    #: Each line of `body` outside a table and a text box that is an item of a list Word
    #: numbers or bullets, and not a heading, 1-based, with its level, 0 the outermost
    #: (`word_numbering.Numbering.level_of`): what a flow is read from (`stats/flows.py`).
    levels: tuple[tuple[int, int], ...] = ()
    #: The text of each text box of the body, a shape's included, which a flow drawn in
    #: boxes is: read for the note that it is not read as one.
    boxed: tuple[str, ...] = ()
    #: Each 0-based line of `body` whose paragraph is outside a table, in no heading style,
    #: numbered by Word or not, and every word of it in bold as pandoc reads bold. A title in
    #: bold was the only one read as a heading in a document with no heading style; a title
    #: typed is now, in bold or not (`typed`, Basile, 2026-11-11).
    bold: frozenset[int] = frozenset()
    #: Each 0-based line of `body` whose paragraph is outside a table and a text box, in no
    #: heading style, not in Word's caption style, not indented as pandoc quotes a paragraph
    #: (`_block_quote`), holds words and no link, picture or note's mark, bold or not, and that
    #: pandoc reads as no list's item but the lone item of a numbered list in no other
    #: (`_in_lists`): a line a section's title can be typed as in a document with no heading
    #: style (`typed_heading_levels`), as `init --from` reads a top-level paragraph of words
    #: and such an item (`from_word.typed_headings`). pandoc sets a caption beside a table as
    #: the table's, an indented paragraph in a block quote and a picture's paragraph as an
    #: image beside words, and a bulleted item, one holding more than its line, one in
    #: another and a cell are no title's paragraph to it (Basile, 2026-11-14: a title Word
    #: numbers, "1. INTRODUCTION", is a typed title).
    typed: frozenset[int] = frozenset()
    #: Each 0-based line of `body` whose paragraph is outside a table and a text box, in no
    #: heading style, not numbered by Word, and in a style pandoc reads as a caption
    #: (`_caption_styles`): what ends a reference list, as a table does (`audit`).
    captions: frozenset[int] = frozenset()
    #: Each 0-based line of `body`, and of `notes` in `notes_raised`, holding a run raised as
    #: superscript, by its own properties or by its character style's, whose text holds a
    #: digit, as a number set as a superscript citation does, or a note's reference mark,
    #: which Word raises as a number. Read as text, its digits run on
    #: into the word before it, "disease12", or stand alone after a space; G7 reads no
    #: numbered list's entry as never cited in a paper that holds one (`auditing.references`).
    raised: frozenset[int] = frozenset()
    notes_raised: frozenset[int] = frozenset()
    #: Whether the document holds a citation field of Word's or of a reference manager's, in
    #: its body or its notes, a deleted one too (`citationfields.is_citation_field`).
    cited_by_field: bool = False
    #: Each run of lines of `body` a reference manager or Word marks as its reference list,
    #: 0-based `[start, end)`, from its first line with words to its last, with what marks
    #: it: "Zotero's bibliography field", 'the style "Bibliography"' (`_listed_paragraphs`).
    #: A run goes on over an empty line between two it marks, and starts and ends at no line
    #: in a heading style. What the audit reads as a list where no heading names it
    #: (`audit.docx_bibliography_spans`).
    listed: tuple[tuple[int, int, str], ...] = ()

    @property
    def text(self) -> str:
        return _tidy(f"{self.body}\n{self.notes}") if self.notes else self.body


def _inside(node: ET.Element, parents: dict, tag: str) -> bool:
    current = parents.get(node)
    while current is not None:
        if current.tag == tag:
            return True
        current = parents.get(current)
    return False


#: What Word does not show at this place once every tracked change is accepted: deleted
#: text, and text moved away, which it shows where it was moved to. And a paragraph's
#: properties, where a tab *stop* is a `w:tab` too: read as a typed tab, it put a space
#: between two paragraphs joined by a deleted mark, and "-0.5" and "1" were read apart.
#: And an AlternateContent fallback, which repeats its choice for readers that predate it:
#: Word writes every text box twice, as DrawingML and again as VML, and read twice, each
#: number in a text box was reported twice.
_UNSEEN = {W + "del", W + "moveFrom", W + "pPr", MC + "Fallback"}


def _paragraphs(element: ET.Element) -> list[ET.Element]:
    """The paragraphs in `element`, leaving out any inside something `_UNSEEN` there."""
    found, pending = [], [element]
    while pending:
        for child in pending.pop():
            if child.tag not in _UNSEEN:
                if child.tag == W + "p":
                    found.append(child)
                pending.append(child)
    return found


def _row_gone(row: ET.Element) -> bool:
    """Whether Word drops a table row on accepting every tracked change.

    A deleted row is marked in its own properties, not by wrapping it, and a row moved away
    is not marked as a row at all: Word 16 moves the mark of every paragraph in it instead,
    a nested table's included. Not a text box's, whose anchor was moved with the text around
    it, so the box goes too. Either way the row's text was dropped while its row and cells
    still started lines, and a cell styled as a heading was an empty heading, which ended
    the reference list it stood in. An inserted row is kept, and so is a row not deleted,
    with any paragraph mark left in place.
    """
    if row.find(f"{W}trPr/{W}del") is not None:
        return True
    paragraphs = _paragraphs(row)
    moved = f"{W}pPr/{W}rPr/{W}moveFrom"
    return bool(paragraphs) and all(p.find(moved) is not None for p in paragraphs)


def _hidden(root: ET.Element) -> frozenset[ET.Element]:
    """The elements Word does not show, nor anything in them, once changes are accepted."""
    return frozenset(
        node
        for node in root.iter()
        if node.tag in _UNSEEN or (node.tag == W + "tr" and _row_gone(node))
    )


def _placed(node: ET.Element, parents: dict, hidden: frozenset) -> tuple[ET.Element | None, bool]:
    """The paragraph `node` belongs to, and whether it is on the page there."""
    paragraph, seen = None, True
    current = parents.get(node)
    while current is not None:
        if paragraph is None and current.tag == W + "p":
            paragraph = current
        seen = seen and current not in hidden
        current = parents.get(current)
    return paragraph, seen


def _seen(node: ET.Element, parents: dict, hidden: frozenset) -> bool:
    """Whether `node` is on the page: neither it nor anything it sits in is `hidden`."""
    return node not in hidden and _placed(node, parents, hidden)[1]


def _heading_styles(archive: zipfile.ZipFile, names: set[str], what: str) -> dict[str, int]:
    """The paragraph style ids that are headings, each with its level.

    Read from the style's name rather than its id: the id is localised — a French Word
    writes `Titre1` — while a built-in style is named "heading 1" in every language. A
    style with an outline level and no such name is at that level, counted from 1.
    """
    found = {f"Heading{n}": n for n in range(1, 10)}
    if "word/styles.xml" not in names:
        return found
    try:
        styles = read_part(archive, "word/styles.xml", what=f"{what}:word/styles.xml")
    except UnsafeDocument:
        return found
    for style in styles.iter(W + "style"):
        name = style.find(W + "name")
        named = name is not None and _HEADING_NAME.fullmatch(name.get(W + "val", ""))
        outline = style.find(f"{W}pPr/{W}outlineLvl")
        if named:
            found[style.get(W + "styleId", "")] = int(named.group(0)[-1])
        elif outline is not None:
            found[style.get(W + "styleId", "")] = _outline_level(outline)
    return found


def _bold_styles(archive: zipfile.ZipFile, names: set[str], what: str) -> dict[str, bool]:
    """Each character style that says itself whether its runs are bold, by id: what a run in
    it is read as where it says nothing itself. Not what a style it is based on says, which
    pandoc does not read either (3.9.0.2: a run in a style based on a bold one is plain text
    to it), and the audit and `init --from` must take the same paragraphs for titles."""
    if "word/styles.xml" not in names:
        return {}
    try:
        styles = read_part(archive, "word/styles.xml", what=f"{what}:word/styles.xml")
    except UnsafeDocument:
        return {}
    found: dict[str, bool] = {}
    for style in styles.iter(W + "style"):
        bold = style.find(f"{W}rPr/{W}b")
        if style.get(W + "type") == "character" and bold is not None:
            found[style.get(W + "styleId", "")] = _on(bold)
    return found


def _caption_styles(archive: zipfile.ZipFile, names: set[str], what: str) -> frozenset[str]:
    """The ids of the paragraph styles pandoc reads as a caption, by their names
    (`_CAPTION_NAMES`): it reads a paragraph in one beside a table as the table's caption
    (3.9.0.2), and goes by the name, not the id, so neither is done here."""
    if "word/styles.xml" not in names:
        return frozenset()
    try:
        styles = read_part(archive, "word/styles.xml", what=f"{what}:word/styles.xml")
    except UnsafeDocument:
        return frozenset()
    found = set()
    for style in styles.iter(W + "style"):
        name = style.find(W + "name")
        if style.get(W + "type") == "paragraph" and name is not None and \
                name.get(W + "val", "").strip().casefold() in _CAPTION_NAMES:  # fmt: skip
            found.add(style.get(W + "styleId", ""))
    return frozenset(found)


def named_styles(styles: ET.Element, wanted: Collection[str]) -> dict[str, str]:
    """The ids of the styles of `styles`, a document's `word/styles.xml`, named one of
    `wanted`, small letters, each with its name in small letters. Word keeps a built-in
    style's name in English, and a localised Word may give it another id: a French Word's
    "Bibliography" is `Bibliographie` (round 1 of #273). What the blind check passes over
    a reference list by (`build.blinding`) and the audit finds one by."""
    found = {}
    for style in styles.iter(W + "style"):
        name = style.find(W + "name")
        named = name.get(W + "val", "").strip().casefold() if name is not None else ""
        if named in wanted:
            found[style.get(W + "styleId", "")] = named
    return found


def _bibliography_styles(archive: zipfile.ZipFile, names: set[str], what: str) -> dict[str, str]:
    """The ids of the paragraph styles a reference list is set in (`BIBLIOGRAPHY_STYLES`),
    each with how the audit names it: by name, and by Word's id for it where the document
    defines no style with that id and none with that name, so that a style of another name
    whose id is "Bibliography" is no list's (review of #1086). A styles part that cannot be
    read safely defines none."""
    fallback = {style: BIBLIOGRAPHY_STYLES[name] for style, name in _BIBLIOGRAPHY_IDS.items()}
    if "word/styles.xml" not in names:
        return fallback
    try:
        styles = read_part(archive, "word/styles.xml", what=f"{what}:word/styles.xml")
    except UnsafeDocument:
        return fallback
    named = named_styles(styles, BIBLIOGRAPHY_STYLES)
    defined = {style.get(W + "styleId", "") for style in styles.iter(W + "style")}
    found = {style: BIBLIOGRAPHY_STYLES[name] for style, name in named.items()}
    for style, name in _BIBLIOGRAPHY_IDS.items():
        if style not in defined and name not in named.values():
            found[style] = BIBLIOGRAPHY_STYLES[name]
    return found


def _listed_paragraphs(
    root: ET.Element, parents: dict, hidden: frozenset, styles: dict[str, str]
) -> dict[ET.Element, str]:
    """The paragraphs of `root`, the body, outside a table and a text box, that a reference
    manager or Word marks as its reference list, each with what marks it
    (`DocxText.listed`): every one from the paragraph a bibliography field begins in to the
    one it ends in (`citationfields.bibliography_field`), or of its simple field; every one in
    a content control tagged as a bibliography (`citationfields.bibliography_control`); and
    every one in a style of `styles`, by id (`_bibliography_styles`). What Word does not
    show marks nothing. A field that does not end marks no paragraph, where nothing says
    where its list ends; a field nested in it, a link's, does not end it."""
    from manuscript_guard.citationfields import bibliography_control, bibliography_field

    paragraphs = [p for p in root.iter(W + "p") if not _inside(p, parents, W + "tc")
                  and not _inside(p, parents, W + "txbxContent") and _seen(p, parents, hidden)]
    order = {p: at for at, p in enumerate(paragraphs)}
    found: dict[ET.Element, str] = {}

    def mark(first: int, last: int, what: str) -> None:
        for paragraph in paragraphs[first : last + 1]:
            found.setdefault(paragraph, what)

    def place(node: ET.Element) -> int | None:
        owner, seen = _placed(node, parents, hidden)
        return order.get(owner) if seen else None

    # Each field open, innermost last: its code so far (None once read), the paragraph it
    # began in, and what it is once its code is read.
    fields: list[list] = []
    for node in root.iter():
        if node.tag == W + "fldChar" and _seen(node, parents, hidden):
            kind, at = node.get(W + "fldCharType", ""), place(node)
            if kind == "begin":
                fields.append([[], at, None])
            elif fields and kind in ("separate", "end"):
                field = fields[-1]
                if field[0] is not None:
                    field[2], field[0] = bibliography_field("".join(field[0])), None
                if kind == "end":
                    fields.pop()
                    if field[2] and field[1] is not None and at is not None:
                        mark(field[1], at, field[2])
        elif node.tag == W + "instrText" and fields and fields[-1][0] is not None and \
                _seen(node, parents, hidden):  # fmt: skip
            fields[-1][0].append(node.text or "")
        elif node.tag == W + "fldSimple" and _seen(node, parents, hidden):
            what, at = bibliography_field(node.get(W + "instr", "")), place(node)
            if what and at is not None:
                mark(at, at, what)
        elif node.tag == W + "sdt" and _seen(node, parents, hidden):
            tag = node.find(f"{W}sdtPr/{W}tag")
            what = bibliography_control(tag.get(W + "val", "")) if tag is not None else None
            inside = [order[p] for p in node.iter(W + "p") if p in order]
            if what and not inside and place(node) is not None:
                inside = [place(node)]
            if what and inside:
                mark(min(inside), max(inside), what)
    for paragraph in paragraphs:
        style = _paragraph_style(paragraph)
        if style in styles:
            found.setdefault(paragraph, styles[style])
    return found


def _paragraph_style(paragraph: ET.Element) -> str | None:
    """The id of the style a paragraph is in, or None for the default."""
    style = paragraph.find(f"{W}pPr/{W}pStyle")
    return style.get(W + "val", "") if style is not None else None


def _twips(value: str | None) -> int:
    try:
        return int(value) if value is not None else 0
    except ValueError:
        return 0


def _quoted(paragraph: ET.Element) -> bool:
    """Whether pandoc reads a paragraph as a block quote: indented from the left, by its own
    `w:ind`, more than it hangs (3.9.0.2: `w:left` or `w:start` 720 is a quote, and so is 720
    hanging 360; 720 hanging 720, a first line indented and a negative indent are not)."""
    indent = paragraph.find(f"{W}pPr/{W}ind")
    if indent is None:
        return False
    left = indent.get(W + "left", indent.get(W + "start"))
    return _twips(left) - _twips(indent.get(W + "hanging")) > 0


def _block_quote(paragraph: ET.Element, shape: tuple[str, int, str] | None) -> bool:
    """Whether pandoc (3.9.0.2) sets a paragraph in a block quote: by its own indent
    (`_quoted`), where it names no numbering (`Numbering.pandoc_item`). One that names one is
    read by its numbering whatever its indent, an item indented as Word indents a list's,
    and a numbering of 0 or of no level a paragraph (round 1 of #682)."""
    return shape is None and _quoted(paragraph)


#: What holds a picture in a paragraph, whose words pandoc reads beside an image: no title's.
_PICTURES = (W + "drawing", W + "pict", W + "object")


def _pictured(paragraph: ET.Element) -> bool:
    return any(node.tag in _PICTURES for node in paragraph.iter())


def _on(toggle: ET.Element) -> bool:
    """Whether a property such as `w:b` is on: with no value, or any value but off's."""
    return toggle.get(W + "val", "true").lower() not in ("0", "false", "off")


def _run_bold(run: ET.Element | None, styles: dict[str, bool]) -> bool:
    """Whether a run is in bold as pandoc reads bold: by the run's own `w:b`, else by its
    character style's. A paragraph style's bold pandoc does not read (verified with pandoc
    3.9.0.2: a paragraph in a bold style is plain text to it), so neither is it read here."""
    properties = run.find(W + "rPr") if run is not None and run.tag == W + "r" else None
    if properties is None:
        return False
    bold = properties.find(W + "b")
    if bold is not None:
        return _on(bold)
    style = properties.find(W + "rStyle")
    return style is not None and styles.get(style.get(W + "val", ""), False)


def _outline_level(outline: ET.Element) -> int:
    """A heading's level from its `w:outlineLvl`, which counts from 0: 1 to 9."""
    value = outline.get(W + "val", "0")
    return min(int(value), 8) + 1 if value.isascii() and value.isdigit() else 1


def _heading_level(paragraph: ET.Element, styles: dict[str, int]) -> int | None:
    """The level of a paragraph that is a heading, by its outline level or its style's,
    or None for one that is no heading."""
    props = paragraph.find(W + "pPr")
    if props is None:
        return None
    outline = props.find(W + "outlineLvl")
    if outline is not None:
        return _outline_level(outline)
    style = props.find(W + "pStyle")
    return styles.get(style.get(W + "val", "")) if style is not None else None


#: Layout elements that read as a space. A manual line break read as nothing ran the
#: numbers either side of it together: "-0.51" over "-0.72 to -0.30" became "-0.51-0.72".
#: A deleted one reads as nothing, as Word shows it: read as a space, it split "-0.51" into
#: -0.5 and 1, and parted a minus from its number.
_SPACES = {W + "tab", W + "ptab", W + "br", W + "cr"}


def _symbol(node: ET.Element) -> str:
    """A `w:sym` character: Insert > Symbol writes one, not text; see `wordfonts`. One with
    no text of its own reads as a space, so the numbers either side stay apart."""
    shown, _name = symbol(node)
    return shown if shown is not None else " "


#: Characters Word writes as elements rather than text. Read as nothing, a non-breaking
#: hyphen (Ctrl+Shift+-, used to keep a minus on its number) or a Symbol-font minus left
#: "-0.30" as 0.30, and a flipped bound matched. An emoji Word inserts is one too, in an
#: AlternateContent choice, with the character as text only in the fallback, which is not
#: read: "12", an emoji and "34" read as 1234.
_CHARACTERS = {
    W + "noBreakHyphen": lambda node: "-",
    W + "softHyphen": lambda node: "",
    W + "sym": _symbol,
    W16SE + "symEx": extended_symbol,
}


_SHOWN = {W + "t", *_SPACES, *_CHARACTERS}
#: What starts a line or a cell.
_BREAKS = {W + "p", W + "tr", W + "tc"}


def _shown(node: ET.Element, fonts: Fonts, parents: dict, paragraph: ET.Element | None) -> str:
    """What one element puts on the page: its text, a space, or a character.

    Text is read as its font draws it: typed in the Symbol font, "40" can be the private-use
    U+F034 U+F030, which are not digits, and the number went unaudited. See `wordfonts`.
    """
    if node.tag == W + "t":
        run = parents.get(node)
        run = run if run is not None and run.tag == W + "r" else None
        return fonts.run(run, paragraph).read(node.text or "", missing=" ")[0]
    if node.tag == W16SE + "symEx":
        return fonts.drawn(extended_symbol(node), node.get(W16SE + "font"), missing=" ")[0]
    if node.tag in _SPACES:
        return " "
    return _CHARACTERS[node.tag](node)


def _dropped(element: ET.Element, parents: dict, hidden: frozenset) -> bool:
    """Whether `element` is a table Word drops whole: nothing in it is on the page."""
    if element.tag != W + "tbl":
        return False
    paragraphs = list(element.iter(W + "p"))
    return bool(paragraphs) and not any(_seen(p, parents, hidden) for p in paragraphs)


def _joins(root: ET.Element, parents: dict, hidden: frozenset) -> dict[ET.Element, ET.Element]:
    """Each paragraph whose mark was deleted or moved away, and the one it runs on into.

    Only its next sibling: a text box's paragraphs sit inside the paragraph that holds it,
    and nothing runs on into those. An empty element between the two - a bookmark, a
    comment's range, the end of a move - leaves them adjacent, and so does a table whose
    every row was deleted or moved away: Word 16 joins "-0.5" and "1" either side of one
    into -0.51. A table, a content control, anything else with content of its own, parts
    them, although Word 16 runs a paragraph on into the first cell of a table after it
    (DESIGN.md, Known gaps).
    """
    joins: dict[ET.Element, ET.Element] = {}
    # Only a parent of a paragraph that runs on can hold a join; most documents have none.
    holders = dict.fromkeys(parents[p] for p in root.iter(W + "p") if p in parents and runs_on(p))
    for parent in holders:
        before = None
        for child in parent:
            if child.tag == W + "p":
                if before is not None:
                    joins[before] = child
                before = child if runs_on(child) else None
            elif len(child) and not _dropped(child, parents, hidden):
                before = None
    return joins


def _line_start(
    paragraph: ET.Element, joins: dict, parents: dict, headings: dict, opens: _Opens,
    numbering: Numbering | None = None, counts: list | None = None,
    levels: list | None = None,
) -> str:  # fmt: skip
    """The break and the marks a paragraph's line starts with.

    A joined line has the last paragraph's style, because its mark is the one left: Word 16
    keeps it on accepting the change, and when Word deletes a mark itself it first copies
    the first paragraph's style onto the second. A heading style ends a reference list. Its
    numbering is the last paragraph's too, which is in its properties, beside its style.
    A heading's level goes in `levels`, in the order of the headings' lines; and with each
    count, the level of the list the line is an item of, None for a heading or a line in a
    text box.
    """
    last = paragraph
    while last in joins:
        last = joins[last]
    level = _heading_level(last, headings)
    heading = _HEADING_MARK if level is not None else ""
    if heading and levels is not None:
        levels.append(level)
    if not _inside(paragraph, parents, W + "tc"):
        numbered = numbering.of_paragraph(last) if numbering is not None else None
        if numbered is None or counts is None:
            return "\n" + heading
        listed = None if heading or _inside(paragraph, parents, W + "txbxContent") else (
            numbering.level_of(last))  # fmt: skip
        counts.append((*numbered, listed))
        return "\n" + heading + _NUMBERED_MARK
    return "\n" + heading + _CELL_MARK + opens.take()


class _Opens:
    """What the next line in a cell opens: a table, a row, a cell. Set by the table, the row
    and the cell elements of a table that is not inside another, and taken by the first
    paragraph after them, which is the cell's, or the first of a table inside it."""

    def __init__(self) -> None:
        self.table, self.row, self.columns = False, False, 0

    def take(self) -> str:
        marks = (_TABLE_MARK if self.table else "") + (_ROW_MARK if self.row else "") + \
            _COLUMN_MARK * self.columns  # fmt: skip
        self.table, self.row, self.columns = False, False, 0
        return marks


#: The most columns a Word table has: a larger span is no table Word made, and one of
#: 999999999 built a string of marks of about a gigabyte (round 1 of #314).
_MOST_COLUMNS = 63


def _span(cell: ET.Element) -> int:
    """How many grid columns a cell spans."""
    span = cell.find(f"{W}tcPr/{W}gridSpan")
    value = span.get(W + "val", "1") if span is not None else "1"
    if not (value.isascii() and value.isdigit() and int(value) > 0):
        return 1
    return min(int(value), _MOST_COLUMNS)


def _superscript_styles(archive: zipfile.ZipFile, names: set[str], what: str) -> frozenset[str]:
    """The ids of the character styles that raise their runs as superscript themselves, as
    Word's "Endnote Reference" does: by their own properties, not a style's they are based
    on."""
    if "word/styles.xml" not in names:
        return frozenset()
    try:
        styles = read_part(archive, "word/styles.xml", what=f"{what}:word/styles.xml")
    except UnsafeDocument:
        return frozenset()
    found = set()
    for style in styles.iter(W + "style"):
        align = style.find(f"{W}rPr/{W}vertAlign")
        if style.get(W + "type") == "character" and align is not None and \
                align.get(W + "val") == "superscript":  # fmt: skip
            found.add(style.get(W + "styleId", ""))
    return frozenset(found)


def _raised_digit(node: ET.Element, parents: dict, shown: str, styles: frozenset[str]) -> bool:
    """Whether `shown`, a run's text, holds a digit and the run is raised as superscript, by
    its own properties or, where they set no alignment, by its character style's
    (`_superscript_styles`): a run's own baseline or subscript is what Word draws."""
    if not any(char.isdecimal() for char in shown):
        return False
    run = parents.get(node)
    if run is None or run.tag != W + "r":
        return False
    align = run.find(f"{W}rPr/{W}vertAlign")
    if align is not None:
        return align.get(W + "val") == "superscript"
    style = run.find(f"{W}rPr/{W}rStyle")
    return style is not None and style.get(W + "val", "") in styles


def _raised(node: ET.Element, parents: dict) -> bool:
    """Whether a run's text is raised as superscript, as a footnote marker typed is."""
    run = parents.get(node)
    if run is None or run.tag != W + "r":
        return False
    align = run.find(f"{W}rPr/{W}vertAlign")
    return align is not None and align.get(W + "val") == "superscript"


def _part_text(
    root: ET.Element, headings: dict[str, int] | None = None, fonts: Fonts | None = None,
    numbering: Numbering | None = None, counts: list | None = None,
    levels: list | None = None, bold: dict[str, bool] | None = None,
    captions: frozenset[str] = frozenset(), superscripts: frozenset[str] = frozenset(),
    bibliography: dict[str, str] | None = None, reasons: list | None = None,
) -> str:  # fmt: skip
    """The part's text, a line to a paragraph, with the marks of what its lines are; with
    `numbering`, each line Word numbers outside a table is marked and its count put in
    `counts`, in order, and each heading's level in `levels`; with `bold`, the character
    styles that are bold or not, each plain line of words is marked (`_TYPED_MARK`) unless
    it is in one of the caption styles `captions`, and each plain line every word of which
    is in bold (`_BOLD_MARK`). The text of a run raised as superscript that holds a digit is
    followed by its mark (`_RAISED_DIGIT`), the run raised by its own properties or, where
    they set no alignment, by one of the character styles `superscripts`; and so is a line of
    words holding a note's reference mark. With `bibliography`, the ids of the styles a reference
    list is set in, each line of words a reference manager or Word marks as its list is
    marked (`_LISTED_MARK`) and what marks it put in `reasons`, in order
    (`_listed_paragraphs`)."""
    headings = headings or {}
    fonts = fonts or Fonts()
    parents = {child: parent for parent in root.iter() for child in parent}
    hidden = _hidden(root)
    joins = _joins(root, parents, hidden)
    # Each paragraph's line, shared with the paragraph it runs on into. A text box's
    # paragraphs get lines of their own, after the line of the paragraph holding it: read
    # where the box is anchored, they split that paragraph in two.
    lines: dict[ET.Element, list[str]] = {}
    pieces: list[str | list[str]] = []
    opens = _Opens()
    # By line, whether every word read on it so far is in bold, and whether every one is a
    # word outside a link.
    weights: dict[int, bool] = {}
    worded: dict[int, bool] = {}
    # By line outside a table and a text box, what pandoc reads it as (`pandoc_item`).
    listed: dict[int, tuple[str, int, str] | None] = {}
    # The lines, by id, that hold a note's reference mark (`_RAISED_DIGIT`).
    noted: set[int] = set()

    for node in root.iter():
        if node.tag in _BREAKS and not _seen(node, parents, hidden):
            # Its text is not read, so it starts no line either: the fallback copy of a text
            # box gave each of its lines twice, and a deleted one, or a table row deleted or
            # moved away, left empty lines, where a heading's ended the reference list.
            continue
        if node.tag == W + "tc":
            # Cell boundary. Without this, adjacent cells concatenate into one number.
            pieces.append(" | ")
            if not _inside(node, parents, W + "tc"):
                opens.columns += _span(node)
        elif node.tag == W + "tr":
            pieces.append("\n")
            if not _inside(node, parents, W + "tc"):
                opens.row, opens.columns = True, 0
        elif node.tag == W + "tbl":
            if not _inside(node, parents, W + "tc") and _seen(node, parents, hidden):
                opens.table, opens.row, opens.columns = True, False, 0
        elif node.tag == W + "p":
            if node not in lines:
                lines[node] = [_line_start(node, joins, parents, headings, opens, numbering,
                                           counts, levels)]  # fmt: skip
                pieces.append(lines[node])
                if numbering is not None and not _inside(node, parents, W + "tc") and \
                        not _inside(node, parents, W + "txbxContent"):  # fmt: skip
                    last = node
                    while last in joins:
                        last = joins[last]
                    listed[id(lines[node])] = numbering.pandoc_item(last)
            if node in joins:
                lines[joins[node]] = lines[node]
        elif node.tag in _SHOWN:
            owner, seen = _placed(node, parents, hidden)
            if seen:
                shown = _shown(node, fonts, parents, owner)
                if shown and owner is not None and _raised(node, parents) and \
                        _inside(owner, parents, W + "tc"):  # fmt: skip
                    shown = _RAISED + shown + _RAISED
                if owner is not None and _raised_digit(node, parents, shown, superscripts):
                    shown += _RAISED_DIGIT
                (lines[owner] if owner is not None else pieces).append(shown)
                if bold is not None and owner is not None and shown.strip():
                    # A link's words are no title's, as pandoc reads a link in one.
                    key = id(lines[owner])
                    linked = _inside(node, parents, W + "hyperlink")
                    weights[key] = (weights.get(key, True) and _run_bold(parents.get(node), bold)
                                    and not linked)  # fmt: skip
                    worded[key] = worded.get(key, True) and not linked
        elif node.tag in _NOTE_REFERENCES:
            owner, seen = _placed(node, parents, hidden)
            if seen and owner is not None and owner in lines and \
                    _inside(owner, parents, W + "tc"):  # fmt: skip
                lines[owner].append(_NOTE_REFERENCE)
            if seen and owner is not None and owner in lines:
                # A note's mark Word raises as a superscript number: a line that may cite.
                noted.add(id(lines[owner]))
                # Nor a line with a note's mark: pandoc's title holds the note (round 1 of #598).
                weights[id(lines[owner])] = False
                worded[id(lines[owner])] = False

    # A plain line, in no heading style, in no table and no text box: typed where it is in no
    # caption style, by its last paragraph's, whose mark is the one left (`_line_start`), and
    # where pandoc reads it as a paragraph of the text or as the lone item of a numbered list
    # (`_in_lists`); and all in bold. A numbered line's marks go after its numbering's.
    styled = {id(line): _paragraph_style(owner) for owner, line in lines.items()
              if owner not in joins}  # fmt: skip
    quoted = {id(line) for owner, line in lines.items()
              if owner not in joins and _block_quote(owner, listed.get(id(line)))}  # fmt: skip
    pictured = {id(line) for owner, line in lines.items() if _pictured(owner)}
    listed_in = _in_lists(pieces, listed, pictured)
    for owner, line in lines.items():
        if line[0] not in ("\n", "\n" + _NUMBERED_MARK) or _inside(owner, parents,
                                                                   W + "txbxContent"):
            continue
        # Only a line with words: a mark on an empty one would keep it from `_tidy`.
        captioned = id(line) in worded and styled.get(id(line)) in captions
        typed = (worded.get(id(line)) and not captioned
                 and id(line) not in quoted | pictured | listed_in)  # fmt: skip
        line[0] += ((_TYPED_MARK if typed else "")
                    + (_BOLD_MARK if weights.get(id(line)) else "")
                    + (_CAPTION_MARK if captioned else ""))  # fmt: skip
    # A note's mark is read as a raised number on a line of words: marked once the lines'
    # kinds are read, so that a line holding the mark alone stays an empty one.
    for line in {id(line): line for line in lines.values() if id(line) in noted}.values():
        if "".join(line[1:]).strip():
            line.append(_RAISED_DIGIT)
    if bibliography is not None and reasons is not None:
        found = _listed_paragraphs(root, parents, hidden, bibliography)
        _mark_listed(found, lines, joins, pieces, reasons)
    return "".join(piece if isinstance(piece, str) else "".join(piece) for piece in pieces)


def _mark_listed(found: dict[ET.Element, str], lines: dict, joins: dict, pieces: list,
                 reasons: list) -> None:  # fmt: skip
    """Each line of a paragraph of `found` that holds words marked (`_LISTED_MARK`), in the
    order of the text, and what marks it put in `reasons`. Paragraphs joined by a mark
    deleted share a line, which is marked as its last paragraph is, whose mark is the one
    left, or else as the first of them that is marked."""
    marked: dict[int, str] = {}
    for owner, line in lines.items():
        what = found.get(owner)
        if what is not None and (id(line) not in marked or owner not in joins):
            marked[id(line)] = what
    for piece in pieces:
        if isinstance(piece, list) and id(piece) in marked and "".join(piece[1:]).strip():
            piece.append(_LISTED_MARK)
            reasons.append(marked.pop(id(piece)))


def _in_lists(pieces: list, listed: dict[int, tuple[str, int, str] | None],
              pictured: set[int]) -> set[int]:  # fmt: skip
    """The lines pandoc (3.9.0.2) reads as no paragraph of the text and as no lone item of a
    numbered list that is in no other: an item of a bulleted list, of a list inside an item,
    and one holding a list or a paragraph besides its own; and a paragraph naming a numbering
    pandoc reads no level of, joined to the item before it (`Numbering.pandoc_item`). What
    `init --from` makes a typed title of is a top-level paragraph, or such an item, so a
    line among these is no title to the audit either. pandoc drops an empty paragraph and
    keeps an empty item; any other line between two items ends their list."""
    found: set[int] = set()
    run: list[list] = []
    for piece in [*pieces, " | "]:
        shape = listed.get(id(piece)) if isinstance(piece, list) else None
        if shape is not None and shape[2] != "plain":
            run.append([id(piece), shape[0], shape[1], shape[2], False])
            continue
        text = "".join(piece[1:]) if isinstance(piece, list) else piece
        if not text.strip() and id(piece) not in pictured:
            continue
        if shape is not None and run:
            run[-1][4] = True
            found.add(id(piece))
            continue
        found |= _list_run(run)
        run = []
    return found


def _list_run(run: list[list]) -> set[int]:
    """Of a run of items with nothing between them, `[line, numId, level, kind, joined]`,
    those that are not the lone item of a numbered list in no other: pandoc's lists are a
    first item and each after it at a deeper level or at its own with its numId, and an item
    of one at a level deeper than its first is inside the item before it."""
    found: set[int] = set()
    first = 0
    while first < len(run):
        _line, num, level, kind, _joined = run[first]
        end = first + 1
        while end < len(run) and (run[end][2] > level or (run[end][2] == level
                                                          and run[end][1] == num)):  # fmt: skip
            end += 1
        for at in range(first, end):
            line, _num, deep, _kind, joined = run[at]
            holds = at + 1 < end and run[at + 1][2] > level
            if kind != "ordered" or deep != level or holds or joined:
                found.add(line)
        first = end
    return found


def _tidy(text: str) -> str:
    # Collapse runs of spaces but keep line structure, so findings can cite a line.
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def read_docx_text(path: Path) -> DocxText:
    """Visible text of a .docx with tracked changes accepted, tables kept separable.

    The document may have come from a collaborator, so it is parsed through `safexml`:
    size-capped, compression-ratio-checked, and refused outright if a part declares a DTD.
    """
    try:
        archive = open_archive(path)
    except UnsafeDocument as exc:
        raise NotADocx(str(exc)) from exc

    names = set(archive.namelist())
    if BODY not in names:
        raise NotADocx(f"{path.name}: no word/document.xml; is this really a .docx?")

    try:
        fonts = Fonts.of(archive, path.name)
    except UnsafeDocument:
        # As for the heading styles: what cannot be read safely is not read, and only the
        # fonts a run names itself are known.
        fonts = Fonts()

    def root_of(part: str) -> ET.Element:
        try:
            return read_part(archive, part, what=f"{path.name}:{part}")
        except UnsafeDocument as exc:
            raise NotADocx(str(exc)) from exc

    superscripts = _superscript_styles(archive, names, path.name)

    def text_of(part: str) -> str:
        return _part_text(root_of(part), None, fonts, superscripts=superscripts)

    counts: list = []
    heads: list[int] = []
    reasons: list[str] = []
    body_root = root_of(BODY)
    raw = _part_text(body_root, _heading_styles(archive, names, path.name),
                     fonts, Numbering.of(archive, names, path.name), counts, heads,
                     _bold_styles(archive, names, path.name),
                     _caption_styles(archive, names, path.name), superscripts,
                     _bibliography_styles(archive, names, path.name), reasons)  # fmt: skip
    raw, counts = _numbered_lines(raw, counts)
    marked = _tidy(raw)
    lines = marked.split("\n")
    marked_lines = [i + 1 for i, line in enumerate(lines) if _NUMBERED_MARK in line[:2]]
    # A mark for each count kept; were they ever to differ, no line is said to be numbered,
    # rather than a count given to the wrong line.
    same = len(marked_lines) == len(counts)
    numbering = tuple(zip(marked_lines, counts, strict=True)) if same else ()
    heading_lines = [i for i, line in enumerate(lines) if line.startswith(_HEADING_MARK)]
    headings = frozenset(heading_lines)
    # A level for each heading's line, in order; were they ever to differ, every heading is
    # said to be at level 1 rather than a level given to the wrong line.
    heading_levels = tuple(zip(heading_lines, heads if len(heads) == len(heading_lines)
                               else [1] * len(heading_lines), strict=True))  # fmt: skip
    cells = frozenset(i for i, line in enumerate(lines) if _CELL_MARK in line[:2])
    if headings and headings <= cells:
        # Where a table's cells are the only paragraphs in a heading style, they place
        # nothing, and the paper is placed by its typed titles: pandoc keeps them in their
        # cells, and `init --from` makes no heading of them (docx-med-A3 of the corpus run of
        # 2026-11-13). Beside a heading outside a table they place as before: a boxed
        # Abstract titled in its cell. Either way they end a reference list.
        heading_levels = ()
    # A numbered line's marks follow its numbering's (`_part_text`).
    bold = frozenset(i for i, line in enumerate(lines) if _BOLD_MARK in line[:2]
                     or line.startswith(_NUMBERED_MARK) and _BOLD_MARK in line[1:3])  # fmt: skip
    typed = frozenset(i for i, line in enumerate(lines)
                      if line.startswith((_TYPED_MARK, _NUMBERED_MARK + _TYPED_MARK)))
    captioned = frozenset(i for i, line in enumerate(lines) if _CAPTION_MARK in line[:2]
                          or line.startswith(_NUMBERED_MARK) and _CAPTION_MARK in line[1:3])
    # The notes keep what they always had, the cell mark of a table in a note among it; the
    # marks the tables are read by go from both.
    noted = _tidy("\n".join(text_of(part) for part in NOTES if part in names))
    notes = _unmarked(noted, _MARKS[2:])
    body = _unmarked(marked, _MARKS)
    raised = frozenset(i for i, line in enumerate(lines) if _RAISED_DIGIT in line)
    notes_raised = frozenset(i for i, line in enumerate(noted.split("\n"))
                             if _RAISED_DIGIT in line)  # fmt: skip
    cited = any(_cites_by_field(root) for root in
                [body_root, *(root_of(part) for part in NOTES if part in names)])
    return _stray_styles_set_aside(DocxText(
        body=body, notes=notes, headings=headings, cells=cells, tables=_tables(lines),
        numbering=tuple((line, *count[:3]) for line, count in numbering),
        heading_levels=heading_levels,
        levels=tuple((line, count[3]) for line, count in numbering if count[3] is not None),
        boxed=_boxes(body_root, fonts), bold=bold, typed=typed, captions=captioned,
        raised=raised, notes_raised=notes_raised, cited_by_field=cited,
        listed=_listed_runs(lines, reasons, headings)))


def _listed_runs(lines: list[str], reasons: list[str],
                 headings: frozenset[int]) -> tuple[tuple[int, int, str], ...]:  # fmt: skip
    """The runs of `lines`, the body's marked lines, that a reference manager or Word marks
    as its reference list (`DocxText.listed`), each named by the first field or control that
    marks a line of it, or else by its style; `reasons` says what marks each marked line, in
    order. A run goes on over an empty line in no heading style, and drops a line in a
    heading style it starts or ends with. Where the marks and the reasons ever differ in
    number, no run is given, rather than a reason given to the wrong line."""
    marked = [at for at, line in enumerate(lines) if _LISTED_MARK in line]
    if len(marked) != len(reasons):
        return ()
    runs: list[list[tuple[int, str]]] = []
    for at, what in zip(marked, reasons, strict=True):
        if runs and all(not _unmarked(lines[between], _MARKS).strip() and between not in headings
                        for between in range(runs[-1][-1][0] + 1, at)):  # fmt: skip
            runs[-1].append((at, what))
        else:
            runs.append([(at, what)])
    found = []
    for run in runs:
        while run and run[0][0] in headings:
            run = run[1:]
        while run and run[-1][0] in headings:
            run = run[:-1]
        if run:
            named = [what for _at, what in run]
            what = next((one for one in named if not one.startswith("the style")), named[0])
            found.append((run[0][0], run[-1][0] + 1, what))
    return tuple(found)


def _cites_by_field(root: ET.Element) -> bool:
    """Whether `root`, a part of the document, holds a citation field: a field's code, read
    whole from its `instrText` runs up to its result, a field nested in another's code read
    apart; a simple field's; or a content control's tag, which Mendeley writes a citation as
    (`citationfields.is_citation_field`). What Word does not show is read too: a citation
    field deleted as a change is still one a reference manager wrote."""
    from manuscript_guard.citationfields import is_citation_field

    # The code of each field open, None once its result has begun.
    codes: list[list[str] | None] = []
    for node in root.iter():
        if node.tag == W + "fldChar":
            kind = node.get(W + "fldCharType", "")
            if kind == "begin":
                codes.append([])
            elif kind in ("separate", "end") and codes:
                code = codes[-1]
                if code is not None and is_citation_field("".join(code)):
                    return True
                if kind == "end":
                    codes.pop()
                else:
                    codes[-1] = None
        elif node.tag in (W + "instrText", W + "delInstrText") and codes and \
                codes[-1] is not None:  # fmt: skip
            codes[-1].append(node.text or "")
        elif node.tag in _CODED and is_citation_field(node.get(_CODED[node.tag], "")):
            return True
    return any(code is not None and is_citation_field("".join(code)) for code in codes)


#: What holds a field's code in an attribute, and which: a simple field, and a content
#: control's tag.
_CODED = {W + "fldSimple": W + "instr", W + "tag": W + "val"}


def names_no_section(styled: Sequence[str]) -> bool:
    """Whether none of `styled`, the words of a paper's paragraphs in a heading style, names
    a section alone (`section_name_alone`, the closed list)."""
    from manuscript_guard.text.section_names import section_name_alone

    return all(section_name_alone(words) is None for words in styled)


def names_abstract_and_results(titles: Sequence[str]) -> bool:
    """Whether `titles`, a paper's typed titles as placed, include an Abstract and a
    Results (`names_abstract`, `names_results`)."""
    from manuscript_guard.text.section_names import names_abstract, names_results

    return any(names_abstract(title) for title in titles) and any(
        names_results(title) for title in titles)


def only_stray_lines(styled: Sequence[tuple[str, bool]]) -> bool:
    """Whether each of `styled`, the words of a paper's paragraphs in a heading style with
    whether it stands before its first typed title, is a stray line (Basile, 2026-11-15,
    "Only stray lines"): on the title page, before the first typed title, an authors' line
    or a note; or a paragraph of prose, which holds two sentences, one ending before another
    (`title_page.two_sentences`), as docx-med-A2's do. A styled subheading under a typed
    title, "Participants" or "Statistical analysis" in an APA paper (round 1 of #688), or
    one of a sentence's words, "Strengths and limitations of this study" (round 2), is
    neither, and keeps the paper read by its styles."""
    from manuscript_guard.text.title_page import two_sentences

    return all(before or two_sentences(words) for words, before in styled)


def styles_set_aside(styled: Sequence[tuple[str, bool]], titles: Sequence[str],
                     placed: bool) -> bool:  # fmt: skip
    """Whether a Word paper that uses a heading style is read by its typed titles instead,
    as the audit and `init --from` both decide it (Basile, 2026-11-15, "Yes, narrowly", and
    "Only stray lines"): only where no paragraph in a heading style names a section alone
    and each is a stray line (`only_stray_lines`), `styled` their words with whether each
    stands before the first typed title; its typed titles, `titles` their words, can be
    `placed`; and they include an Abstract and a Results. A paper whose heading styles are
    on its authors' line and a note (docx-psych-A1 of the real-paper corpus) or on two
    paragraphs of prose (docx-med-A2) had its Abstract compared with nothing, its typed
    titles text."""
    words = [one for one, _before in styled]
    return bool(styled) and names_no_section(words) and only_stray_lines(styled) and \
        placed and names_abstract_and_results(titles)  # fmt: skip


def own_words(line: str) -> str:
    """A line of a .docx's body without the boundary " | " the next cell of its row puts at
    its end, as `_tables` reads a cell: a styled header row's "Methods | " is "Methods", as
    pandoc reads it (round 1 of #688)."""
    text = line.strip()
    return text[:-1].rstrip() if text.endswith("|") else text


def _stray_styles_set_aside(document: DocxText) -> DocxText:
    """`document` placed by its typed titles where its heading styles are set aside
    (`styles_set_aside`): its `heading_levels` emptied, as for a table's cells (#678), and
    its `headings` kept, which still end a reference list."""
    from dataclasses import replace

    if not document.heading_levels:
        return document
    lines = document.body.split("\n")
    unstyled = replace(document, heading_levels=())
    levels = typed_heading_levels(unstyled)
    found = [at for at, _title in typed_titles(unstyled)] if levels is None else [
        at for at, _level in levels]
    first = found[0] if found else len(lines)
    # A cell's line ends in the next cell's boundary; read by its own words.
    styled = [(own_words(lines[at]) if at in document.cells else lines[at], at < first)
              for at in sorted(document.headings)]  # fmt: skip
    titles = [lines[at] for at in found]
    return unstyled if styles_set_aside(styled, titles, levels is not None) else document


def typed_titles(document: DocxText) -> list[tuple[int, str]]:
    """In a document with no paragraph in a heading style but a table's cells or ones set
    aside (`styles_set_aside`), each line a
    title can be typed as (`DocxText.typed`) whose words are a section's name alone
    (`section_name_alone`), in bold or not, numbered as typed or by Word or not, in capitals
    or not, "ABSTRACT", "3. RESULTS", by 0-based line, with its name; none in a document
    with a heading style outside a table, read by its styles."""
    from manuscript_guard.text.section_names import section_name_alone

    if document.heading_levels:
        return []
    lines = document.body.split("\n")
    return [(at, title) for at in sorted(document.typed)
            if (title := section_name_alone(lines[at])) is not None]  # fmt: skip


def typed_heading_levels(document: DocxText) -> tuple[tuple[int, int], ...] | None:
    """Each line of `typed_titles`, by 0-based line, with its level (`section_levels`): the
    headings `from_word.typed_headings` makes of the same paragraphs. Where they cannot be
    placed exactly, those wholly in bold alone, where they can be, as a title in bold alone
    was read before a typed one was (round 2 of #641: a "Results" typed twice left a paper
    its bold titles placed unplaced). Empty where the document has a heading style or no
    such line; None where neither can be placed, as a PDF's lines then are not
    (`auditing.pdf.UNPLACED`): placed at one level, a structured abstract's own "Results"
    would be the paper's, and the Abstract compared with itself."""
    found = typed_titles(document)
    if not found:
        return ()
    bold = [(at, title) for at, title in found if at in document.bold]
    for titles in (found, bold):
        levels = _levels(document.body.split("\n"), titles, document.typed)
        if levels is not None:
            return levels
    return None


def _levels(lines: list[str], found: list[tuple[int, str]], typed: frozenset[int] = frozenset()
            ) -> tuple[tuple[int, int], ...] | None:  # fmt: skip
    from manuscript_guard.text.section_names import section_levels

    if not found:
        return None
    ends = [at for at, _title in found[1:]] + [len(lines)]
    worded = [any(lines[k].strip() for k in range(at + 1, end))
              for (at, _title), end in zip(found, ends, strict=True)]  # fmt: skip
    ended = [keywords_line(lines, typed, at + 1, end) is not None
             for (at, _title), end in zip(found, ends, strict=True)]  # fmt: skip
    levels = section_levels([title for _at, title in found], worded, ended)
    if levels is None:
        return None
    return tuple((at, level) for (at, _title), level in zip(found, levels, strict=True))


def keywords_line(lines: list[str], typed: frozenset[int], start: int, end: int) -> int | None:
    """The 0-based line from `start` up to `end`, the words under a title, on which a run-in
    "Keywords:" ends them (`section_names.keywords_end`), on a line a title can be typed as
    (`DocxText.typed`), so in no table's cell and no list Word numbers; None where none
    does."""
    from manuscript_guard.text.section_names import keywords_end, run_in_keywords

    span = range(start, end)
    found = keywords_end([bool(lines[k].strip()) for k in span],
                         [k in typed and run_in_keywords(lines[k]) is not None for k in span])
    return None if found is None else span[found]


def _boxes(root: ET.Element, fonts: Fonts) -> tuple[str, ...]:
    """The text of each text box in `root` that is on the page, once: not the fallback copy
    Word writes of each, nor one in text deleted or moved away, nor a box inside another,
    which is read with it."""
    parents = {child: parent for parent in root.iter() for child in parent}
    hidden = _hidden(root)
    return tuple(
        _unmarked(_tidy(_part_text(box, None, fonts)), _MARKS).strip()
        for box in root.iter(W + "txbxContent")
        if _seen(box, parents, hidden) and not _inside(box, parents, W + "txbxContent")
    )


def _numbered_lines(raw: str, counts: list) -> tuple[str, list]:
    """`raw` without the numbering mark of a line that holds nothing else, and the counts of
    the marks kept: an empty line is one `_tidy` may fold into the blank lines around it, as
    it did before lines were marked, and a mark on it would keep it and move every line
    after it down one. Each count kept carries its place in its count, which the empty
    paragraph takes too: Word prints its number, and the next one's after it (round 2 of
    #463)."""
    parts: list[str] = []
    kept = []
    places: dict[str, int] = {}
    at = 0
    for index, found in enumerate(re.finditer(_NUMBERED_MARK, raw)):
        end = raw.find("\n", found.end())
        rest = raw[found.end() : end if end >= 0 else len(raw)]
        parts.append(raw[at : found.start()])
        count, from_one, listed = counts[index]
        places[count] = places.get(count, 0) + 1
        if rest:
            parts.append(_NUMBERED_MARK)
            kept.append((count, from_one, places[count], listed))
        at = found.end()
    parts.append(raw[at:])
    return "".join(parts), kept


def _unmarked(text: str, marks: tuple[str, ...]) -> str:
    """`text` without `marks`. One inside a line, a raised run's, can stand between two
    spaces that `_tidy` then left apart, so they are made one again: where there was no
    such mark, there are no two spaces to make one."""
    for mark in marks:
        text = text.replace(mark, "")
    return re.sub(r"[ \t]+", " ", text)


def _tables(lines: list[str]) -> tuple[Table, ...]:
    """The tables the marks lay out (`_TABLE_MARK`), each cell's text from its lines, each
    line without the cell boundary the next cell put at its end."""
    tables: list[list[list[tuple[list[str], int, int]]]] = []
    cell: tuple[list[str], int, int] | None = None
    for number, line in enumerate(lines):
        start = line.find(_CELL_MARK, 0, 2)
        if start < 0:
            continue
        opened = _STRUCTURE.match(line, start)
        assert opened is not None
        table, row, columns = opened.group(1), opened.group(2), len(opened.group(3))
        if table or (columns and not tables):
            tables.append([])
        if columns and (row or not tables[-1]):
            tables[-1].append([])
        if columns:
            cell = ([], number + 1, columns)
            tables[-1][-1].append(cell)
        if cell is not None:
            text = line[opened.end() :].rstrip()
            cell[0].append(text[:-1] if text.endswith("|") else text)
    return tuple(
        tuple(tuple(TableCell(_cell_text(texts), line, span) for texts, line, span in row)
              for row in table)
        for table in tables
    )  # fmt: skip


def _cell_text(texts: list[str]) -> str:
    """A cell's lines as one, a raised run written `^a^` and a note's reference `^*^`."""
    joined = " ".join(texts).replace(_RAISED_DIGIT, "").replace(_RAISED * 2, "")
    joined = _RAISED_TEXT.sub(
        lambda raised: f"^{raised.group(1).strip()}^" if raised.group(1).strip() else " ",
        joined,
    )
    return " ".join(joined.replace(_NOTE_REFERENCE, "^*^").split())


def read_docx(path: Path) -> str:
    """The whole visible text, body then notes. See `read_docx_text`."""
    return read_docx_text(path).text


def is_docx(path: Path) -> bool:
    return path.suffix.lower() == ".docx"
