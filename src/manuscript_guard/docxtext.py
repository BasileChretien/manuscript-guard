"""Reading a Word document the way the person who opens it sees it.

A returned .docx is read for two things: which paragraph is which, from the invisible
identifier each one carries as a bookmark, and what each paragraph now says. Both used to be
regular expressions over the XML, and the text one wrote XML into the manuscript: `<w:t[^>]*>`
matches `<w:tab/>`, `<w:tabs>` and `<w:textAlignment .../>` as well as `<w:t>`, and the lazy
match then ran on to the next `</w:t>`. A paragraph with a tab in it merged
`</w:r><w:r><w:t xml:space="preserve">` into the source.

So the document is parsed, and a paragraph's text is its `w:t` elements and nothing else,
read as if every tracked change had been accepted: inserted text counts, deleted and
moved-away text does not, and a paragraph whose mark was deleted runs on into the next one,
which is what Word shows once the change is accepted. A paragraph deleted with Track Changes
on used to come back as an empty paragraph and be refused as "a number or a citation
changed".
An identifier is an empty bookmark at the very start of its paragraph, and Word treats an
empty bookmark as belonging to neither side of it. It does not carry one with the text it
cuts, and it puts text pasted or typed at the start of a paragraph after it. Where the
tracked changes say what happened, each identifier is put back on the paragraph it names;
see `_settled`.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part
from manuscript_guard.wordfonts import Fonts, RunFonts, symbol

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_VML_IMAGE = "{urn:schemas-microsoft-com:vml}imagedata"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
W16SE = "{http://schemas.microsoft.com/office/word/2015/wordml/symex}"

#: Subtrees whose text is not on the page once every tracked change is accepted, or is not
#: this paragraph's text at all: a text box holds paragraphs of its own, and an
#: AlternateContent fallback repeats its choice.
_UNSEEN = {
    W + "del",
    W + "moveFrom",
    W + "pPr",
    W + "rPr",
    W + "txbxContent",
    _MC + "Fallback",
}
#: Layout elements that read as a space. `w:tab` is also the name of a tab *stop* inside
#: `w:pPr/w:tabs`, which `_UNSEEN` keeps out.
_SPACES = {W + "tab", W + "ptab", W + "br", W + "cr"}
#: Text tracked as arriving: typed or pasted, or moved here. Skipped with `_UNSEEN`, what is
#: left is the text the document was sent with.
_ARRIVED = {W + "ins", W + "moveTo"}
_ARRIVED_OR_UNSEEN = _UNSEEN | _ARRIVED
#: The two ends of a tracked move's range, by the side of the move they mark.
_MOVE_STARTS = {W + "moveFromRangeStart": "moveFrom", W + "moveToRangeStart": "moveTo"}
_MOVE_ENDS = {W + "moveFromRangeEnd": "moveFrom", W + "moveToRangeEnd": "moveTo"}

_IDENTIFIER = re.compile(r"mg-p-[A-Za-z0-9_.-]+$")
#: The bookmark of the heading the build puts over the reference list
#: (`build/references_heading.lua`). It is the build's, in no paragraph of the source, and a
#: document built before it had none: `blocks` passes it over, so that a document is read
#: back as it was before the heading was added.
BUILT_HEADING = "mg-references"
_PICTURES = {W + "drawing", W + "pict", W + "object"}
#: The extent of one binding or citation, marked only in the build `import` compares with.
TOKEN = "mg-t-"
# Where a token opens and closes as the text is read, before whitespace is folded. Objects,
# not characters: the markers were U+E000 and U+E001 inside the text, so a genuine one - a
# glyph pasted from a PDF - vanished from every document read.
_OPEN, _CLOSE = object(), object()


class _Place(NamedTuple):
    """A paragraph identifier's bookmark, met where it is as the text is read."""

    name: str


#: Whitespace that is layout, not text: a source line wrapped by its author, a tab or a line
#: break in Word. A no-break space is not in it. Read as `\s`, one came back as a plain space,
#: so a merge could not carry it and refused every edited stretch that held one - and Word's
#: French AutoCorrect puts one before `:` and inside « », and authors put one in "5 mg".
_LAYOUT_CHARACTERS = " \t\n\r\f\v"
_LAYOUT = re.compile(f"[{_LAYOUT_CHARACTERS}]+")


def spaced(text: str) -> str:
    """Runs of layout whitespace as one space; every other space kept as the character it is.

    The ends are left alone. A paragraph's own are stripped by its reader, with every kind of
    space: the source paragraph is spliced without them, so they are not its text either.
    """
    return _LAYOUT.sub(" ", text)


class DocumentUnreadable(Exception):
    """The file is not a Word document this module can read safely."""


@dataclass(frozen=True)
class Block:
    """One paragraph of the body, or one table or figure, in document order."""

    #: The paragraph identifiers it carries. More than one means paragraphs were joined.
    names: tuple[str, ...] = ()
    #: What it says, with every tracked change accepted: layout whitespace as single spaces,
    #: a no-break space as itself. See `spaced`.
    text: str = ""
    #: Where each marked binding or citation sits in `text`, as (start, end). Only a
    #: document built with the tokens marked has any.
    tokens: tuple[tuple[int, int], ...] = ()
    #: "table", "figure" or "equation" for a block that is not prose, "" for a paragraph.
    kind: str = ""
    #: What tells a table, a figure or an equation apart from the others in another copy of
    #: the document: a digest of a table's text, of the picture a figure shows, or of the
    #: equation. Word renumbers and renames the parts a picture is stored in when it saves;
    #: the picture stays the same. Empty when the picture could not be read.
    key: str = ""
    #: Every word of it, and its paragraph mark, tracked as arriving here: typed, pasted, or
    #: moved here. It was not here in the document as sent, whatever identifier it carries.
    arrived: bool = False
    #: What its style says it is: "heading", "caption", "reference" (an entry of the reference
    #: list), "quote" (a block quotation), "list" (a list item, by its numbering too), or ""
    #: for anything else. See `_styles` and `_role`.
    role: str = ""
    #: The kind of paragraph it was made as: its style's name, lower-cased, then "+item" where
    #: its numbering draws a marker and "+blank" where it draws none. "" is the default style,
    #: not numbered. Compared with what the build made, never shown. See `_style`.
    style: str = ""
    #: Where each identifier's bookmark sits in `text`, as (identifier, offset), where that is
    #: known: not for one Word's tracked changes say belongs here from another paragraph (see
    #: `_settled`). Word keeps a joined paragraph's bookmark where its text begins, and puts a
    #: deleted one's in front of the next paragraph's own, so the text each identifier holds
    #: runs from its bookmark to the next one's.
    at: tuple[tuple[str, int], ...] = ()

    #: What Word draws in it that is not read as text, or not read exactly, named once for
    #: each occurrence: a Wingdings character, a piece of a tall bracket, a private-use
    #: character, Symbol-font text whose font a style sets. See `wordfonts`.
    unread: tuple[str, ...] = ()
    #: "figure" or "equation" for a block holding only identifiers that Word left on a figure
    #: or an equation, "" otherwise. A paragraph cut or deleted with Track Changes off leaves
    #: its bookmark behind, and Word puts it on the next paragraph; where that holds a picture
    #: or display maths and no text, the bookmark is all it carries. Read as a paragraph, the
    #: figure itself went missing, and import called it deleted. Read as the figure, the
    #: identifier went missing, and the paragraph before was read as joined with its text.
    #: So it is both: this block, empty, then the figure or equation.
    stranded: str = ""
    #: What Word keeps of it outside its text, in order, tracked changes accepted: each
    #: footnote's and endnote's text, with the equations and links' addresses in it, each
    #: equation in its text, and each link's address, as (kind, what it holds); kind is
    #: "footnote", "endnote", "equation", "link", or "autolink" for a link whose words are its
    #: address. A note that cannot be told holds None. See `_beyond` and `_named_beyond`.
    beyond: tuple[tuple[str, str | None], ...] = ()

    @property
    def table(self) -> bool:
        """A table, a figure or an equation: a block that is not prose, and not compared."""
        return bool(self.kind)


@dataclass(frozen=True)
class _Paragraph:
    names: tuple[str, ...]
    text: str
    comments: tuple[str, ...]
    #: Its paragraph mark was deleted as a tracked change, so it runs on into the next one.
    runs_on: bool
    table: bool
    #: It holds a picture: a figure, when it has no text. An identifier on it is read as one
    #: Word left there (`Block.stranded`).
    picture: bool = False
    tokens: tuple[tuple[int, int], ...] = ()
    #: The relationship ids of the pictures it shows, in order.
    embeds: tuple[str, ...] = ()
    #: The text of the equation it holds, None when it holds none. Word keeps maths as
    #: OMML, whose text is not `w:t`.
    maths: str | None = None
    #: How its paragraph mark was tracked: "ins", "del", "moveTo", "moveFrom", or "".
    mark: str = ""
    #: Its mark and all of its text were tracked as arriving: it was not in the document
    #: as it was sent.
    arrived: bool = False
    #: It arrived and was then deleted again, by a second reviewer: its mark carries both.
    retracted: bool = False
    #: The names of the tracked moves its moved text belongs to.
    moves: tuple[str, ...] = ()
    #: What its style says it is; see `Block.role`.
    role: str = ""
    unread: tuple[str, ...] = ()
    #: See `Block.style`.
    style: str = ""
    #: See `Block.at`.
    at: tuple[tuple[str, int], ...] = ()
    #: See `Block.beyond`: a note's id and a link's relationship id until `paragraphs_of`
    #: reads what they name.
    beyond: tuple[tuple[str, str | None], ...] = ()
    #: It is the heading the build put over the reference list (`BUILT_HEADING`).
    built: bool = False
    #: The `w:p` it was read from, for how its words are set (`word_marks`).
    element: ET.Element | None = field(default=None, compare=False, repr=False)


#: A heading level, which Word writes as an outline level of 0 to 8; 9 is body text.
_HEADING_LEVELS = frozenset("012345678")
_HEADING_NAME = re.compile(r"heading [1-9]")


class _Styles(NamedTuple):
    """What a document's styles and numberings say of its paragraphs."""

    #: Each paragraph style's role, by style id.
    roles: dict[str, str]
    #: Each paragraph style's name, by style id: lower-cased, and "" for the default style.
    names: dict[str, str]
    #: Whether each numbering draws a marker at each level, by numbering id, then level.
    markers: dict[str, dict[str, bool]]


#: Pandoc styles a paragraph "First Paragraph" after a heading, a list or a table and "Body
#: Text" after another paragraph: one kind of paragraph, by what stands before it.
_SAME_STYLE = {"first paragraph": "body text"}


def _styles(archive, what: str) -> _Styles:
    """Each paragraph style's role and name, by style id, and what each numbering draws.

    By name and outline level, never by id: Word renames the ids when it saves in another
    language - a Japanese Word saved pandoc's `Heading1` as `1` and `BodyText` as `a0` - and
    keeps the built-in names ("heading 1", "caption", "Bibliography"). A heading is a style
    whose outline level, its own or one it is based on, is a heading level; a table of
    contents heading is based on heading 1 and sets its own back to body text, and is not one.
    A caption or a reference entry is named so, or based on a style that is; so is a block
    quotation, which pandoc styles "Block Text". A list item is a style that numbers its
    paragraphs, or based on one; pandoc numbers each item itself instead (`_role`).
    """
    markers = _markers(archive, what)
    if "word/styles.xml" not in archive.namelist():
        return _Styles({}, {}, markers)
    styles: dict[str, tuple[str, str, str | None, str | None]] = {}
    default: set[str] = set()
    for style in read_part(archive, "word/styles.xml", what=f"{what}:styles").iter(W + "style"):
        if style.get(W + "type") != "paragraph":
            continue
        if style.get(W + "default") in ("1", "true"):
            default.add(style.get(W + "styleId", ""))
        name, based = style.find(W + "name"), style.find(W + "basedOn")
        level = style.find(f"{W}pPr/{W}outlineLvl")
        numbering = style.find(f"{W}pPr/{W}numPr/{W}numId")
        styles[style.get(W + "styleId", "")] = (
            (name.get(W + "val", "") if name is not None else "").strip().lower(),
            based.get(W + "val", "") if based is not None else "",
            level.get(W + "val") if level is not None else None,
            numbering.get(W + "val") if numbering is not None else None,
        )

    def role(style_id: str) -> str:
        names: list[str] = []
        outline: str | None = None
        numbered: str | None = None
        seen: set[str] = set()
        while style_id in styles and style_id not in seen:
            seen.add(style_id)
            name, based, level, numbering = styles[style_id]
            names.append(name)
            outline = level if outline is None else outline
            numbered = numbering if numbered is None else numbered
            style_id = based
        if outline in _HEADING_LEVELS or (
            outline is None and any(_HEADING_NAME.fullmatch(name) for name in names)
        ):
            return "heading"
        if "caption" in names:
            return "caption"
        if "bibliography" in names:
            return "reference"
        if "block text" in names:
            return "quote"
        return "list" if numbered not in (None, "0") else ""

    names = {
        style_id: "" if style_id in default else _SAME_STYLE.get(name, name)
        for style_id, (name, _based, _level, _numbering) in styles.items()
    }
    return _Styles({style_id: role(style_id) for style_id in styles}, names, markers)


def _markers(archive, what: str) -> dict[str, dict[str, bool]]:
    """Whether each numbering draws a marker at each level, by numbering id, then level.

    By what the level says, never by its id: Word 16 renumbers when it saves, and pandoc's
    numberings 1000 and 1001 came back as 1 and 2. A level whose text is only spaces, or
    whose format is "none", draws nothing: pandoc numbers a list item's further paragraphs
    so, to indent them with the item, and gives each an identifier, which it gives no item.
    A level a numbering overrides is read in its place.
    """
    if "word/numbering.xml" not in archive.namelist():
        return {}
    root = read_part(archive, "word/numbering.xml", what=f"{what}:numbering")

    def levels(parent: ET.Element) -> dict[str, bool]:
        found = {}
        for level in parent.iter(W + "lvl"):
            form, text = level.find(W + "numFmt"), level.find(W + "lvlText")
            shown = text is None or bool((text.get(W + "val") or "").strip())
            found[level.get(W + "ilvl", "")] = shown and (
                form is None or form.get(W + "val") != "none"
            )
        return found

    abstracts = {
        abstract.get(W + "abstractNumId", ""): levels(abstract)
        for abstract in root.iter(W + "abstractNum")
    }
    drawn = {}
    for num in root.iter(W + "num"):
        of = num.find(W + "abstractNumId")
        base = abstracts.get(of.get(W + "val", ""), {}) if of is not None else {}
        drawn[num.get(W + "numId", "")] = {**base, **levels(num)}
    return drawn


def _numbered(element: ET.Element, styles: _Styles) -> str:
    """How a paragraph is numbered itself: "item" where its numbering draws a marker, "blank"
    where it draws none, "" where it has none. A numbering of 0 is none: Word writes it to
    take a style's numbering off a paragraph. One that cannot be read is taken to draw a
    marker, as an item's does."""
    numbering = element.find(f"{W}pPr/{W}numPr/{W}numId")
    if numbering is None or numbering.get(W + "val") == "0":
        return ""
    level = element.find(f"{W}pPr/{W}numPr/{W}ilvl")
    at = level.get(W + "val", "0") if level is not None else "0"
    drawn = styles.markers.get(numbering.get(W + "val", ""), {}).get(at, True)
    return "item" if drawn else "blank"


def _role(element: ET.Element, styles: _Styles) -> str:
    """A paragraph's role: its style's, unless an outline level set on the paragraph itself
    says otherwise; and a list item's where it is numbered itself with a marker, as pandoc
    numbers each item, with its style the body text's ("Compact", or none in a loose list).
    A further paragraph of an item, numbered with no marker, is not a list item."""
    style = element.find(f"{W}pPr/{W}pStyle")
    found = styles.roles.get(style.get(W + "val", ""), "") if style is not None else ""
    level = element.find(f"{W}pPr/{W}outlineLvl")
    if level is not None and level.get(W + "val") in _HEADING_LEVELS:
        return "heading"
    if level is not None and found == "heading":
        found = ""
    if element.find(f"{W}pPr/{W}numPr/{W}numId") is not None and found in ("", "list"):
        return "list" if _numbered(element, styles) == "item" else ""
    return found


def _style(element: ET.Element, styles: _Styles) -> str:
    """The kind of paragraph this was made as (`Block.style`): its style by name, as
    `_styles` reads it, and how it is numbered itself (`_numbered`). A style the document
    does not define is known by its id."""
    style = element.find(f"{W}pPr/{W}pStyle")
    ident = style.get(W + "val", "") if style is not None else ""
    name = styles.names.get(ident, ident.lower())
    numbered = _numbered(element, styles)
    return f"{name}+{numbered}" if numbered else name


def _text(element: ET.Element, fonts: Fonts | None = None) -> str:
    """The visible text under `element`, tracked changes accepted."""
    return _read(element, fonts or Fonts())[0]


#: A paragraph's text, where each marked token sits in it, what in it is not read as text,
#: and where each identifier's bookmark sits in it (`Block.at`).
_Reading = tuple[str, tuple[tuple[int, int], ...], tuple[str, ...], tuple[tuple[str, int], ...]]


def _kept(element: ET.Element) -> bool:
    """Whether any text under `element` was there when the document was sent: text neither
    deleted nor moved away, nor typed, pasted or moved here."""
    stack = [element]
    while stack:
        node = stack.pop()
        if node.tag == W + "t" and (node.text or "").strip():
            return True
        stack.extend(child for child in node if child.tag not in _ARRIVED_OR_UNSEEN)
    return False


#: Given a field's code, the text to read in place of the words it shows, or None to read
#: them as shown. See `blocks`.
FieldReading = Callable[[str], str | None]


def _read(element: ET.Element, fonts: Fonts, fields: FieldReading | None = None) -> _Reading:
    """The visible text under `element`, where each marked token sits in it, what in it is
    not read as text, named, and where each identifier's bookmark sits in it.

    A character is read as the font it is in draws it: Insert > Symbol writes a `w:sym`,
    and text typed in the Symbol font is in that font's encoding. See `wordfonts`.

    A field is its code, read across every `instrText` run between its `begin` and its
    `separate`, then the words it shows up to its `end`. Where `fields` gives a text for the
    code, that text is read in place of the words, and the words are not read.
    """
    out: list[object] = []
    marked: set[str] = set()
    unread: list[str] = []
    paragraph = element if element.tag == W + "p" else None
    # The fields open at this point of the walk, innermost last: the code read so far, and
    # whether the words shown are being read in place of. A field that ends in a later
    # paragraph is read from that paragraph on as text.
    open_fields: list[dict] = []

    def shown_in_place() -> bool:
        return any(field["replaced"] for field in open_fields)

    def walk(node: ET.Element, run: RunFonts) -> None:
        if node.tag in _UNSEEN:
            return
        if node.tag == W + "r":
            run = fonts.run(node, paragraph)
        if node.tag == W + "fldChar":
            kind = node.get(W + "fldCharType", "")
            if kind == "begin":
                open_fields.append({"code": [], "shown": False, "replaced": False})
            elif kind == "separate" and open_fields and not open_fields[-1]["shown"]:
                field = open_fields[-1]
                field["shown"] = True
                instead = None if fields is None or shown_in_place() else fields(
                    "".join(field["code"])
                )
                if instead is not None:
                    out.append(instead)
                    field["replaced"] = True
            elif kind == "end" and open_fields:
                open_fields.pop()
        elif node.tag == W + "instrText" and open_fields and not open_fields[-1]["shown"]:
            open_fields[-1]["code"].append(node.text or "")
        elif shown_in_place() and node.tag not in (W + "bookmarkStart", W + "bookmarkEnd"):
            pass
        elif node.tag == W + "t" and node.text:
            text, missing = run.read(node.text)
            out.append(text)
            unread.extend(missing)
        elif node.tag in _SPACES:
            out.append(" ")
        elif node.tag == W + "noBreakHyphen":
            out.append("-")
        elif node.tag == W + "bookmarkStart" and node.get(W + "name", "").startswith(TOKEN):
            marked.add(node.get(W + "id", ""))
            out.append(_OPEN)
        elif node.tag == W + "bookmarkEnd" and node.get(W + "id", "") in marked:
            out.append(_CLOSE)
        elif node.tag == W + "bookmarkStart" and _IDENTIFIER.match(node.get(W + "name", "")):
            out.append(_Place(node.get(W + "name", "")))
        elif node.tag == W16SE + "symEx":
            # In the font it names, as text is in its run's: a symbol or icon font's code too.
            shown, name = fonts.drawn(extended_symbol(node), node.get(W16SE + "font"))
            out.append(shown)
            if name is not None:
                unread.append(name)
        elif node.tag == W + "sym":
            shown, name = symbol(node)
            if shown is None:
                unread.append(name)
            else:
                out.append(shown)
        for child in node:
            walk(child, run)

    walk(element, fonts.run(None, paragraph))
    text, tokens, places = _extents(out)
    return text, tokens, tuple(unread), places


def _extents(
    raw: list[object],
) -> tuple[str, tuple[tuple[int, int], ...], tuple[tuple[str, int], ...]]:
    """Fold whitespace as the rest of this module does, keeping each token's extent and
    each identifier's place.

    A token's extent starts at its first visible character and ends after its last, so a
    space pandoc put inside the bookmark belongs to the prose around it. Only layout
    whitespace is folded, as `spaced` folds it: a no-break space is a character of the text.
    The ends are stripped of every kind of space, as a paragraph's text is.
    """
    out: list[str] = []
    spans: list[list[int]] = []
    places: list[tuple[str, int]] = []
    open_: list[int] = []
    space = False
    for char in (c for piece in raw for c in (piece if isinstance(piece, str) else [piece])):
        if char is _OPEN:
            spans.append([-1, -1])
            open_.append(len(spans) - 1)
        elif char is _CLOSE:
            if open_:
                span = spans[open_.pop()]
                span[1] = len(out)
                if span[0] < 0:
                    span[0] = len(out)
        elif isinstance(char, _Place):
            places.append((char.name, len(out)))
        elif char in _LAYOUT_CHARACTERS:
            space = True
        else:
            if space and out:
                out.append(" ")
            space = False
            for index in open_:
                if spans[index][0] < 0:
                    spans[index][0] = len(out)
            out.append(char)
    text = "".join(out)
    lead = len(text) - len(text.lstrip())
    text = text.strip()
    return (
        text,
        tuple(
            (max(start - lead, 0), min(end - lead, len(text)))
            for start, end in spans
            if start >= 0
        ),
        tuple((name, min(max(at - lead, 0), len(text))) for name, at in places),
    )


def extended_symbol(node: ET.Element) -> str:
    """A `w16se:symEx` character, by its code point: an emoji inserted in Word can be one.

    Word writes it in an AlternateContent choice, with the character as text only in the
    fallback, which is not read. Read as nothing, an emoji the author inserted never came
    back, and one already in the source was deleted from it. The audit's reader uses this too.

    Only a character that document text could hold. A control character would pass for the
    mark the audit's reader puts on a heading's line, and a lone surrogate cannot be printed.
    """
    try:
        code = int(node.get(W16SE + "char", ""), 16)
    except ValueError:
        return " "
    text = 0x20 <= code < 0xD800 or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF
    return chr(code) if text else " "


def runs_on(paragraph: ET.Element) -> bool:
    """Whether a paragraph's mark was deleted, or moved away, as a tracked change.

    Once the change is accepted the paragraph runs on into the next one, with nothing
    between them: Word joins "-0.5" and "1" into "-0.51". The audit's reader uses this too.
    """
    mark = paragraph.find(f"{W}pPr/{W}rPr")
    return mark is not None and (
        mark.find(W + "del") is not None or mark.find(W + "moveFrom") is not None
    )


def _removes(element: ET.Element) -> bool:
    """It deleted or moved away text it was sent with: a deletion inside text that arrived
    is an edit to the arrival, and the paragraph mark's own change is in its properties."""

    def walk(node: ET.Element) -> bool:
        if node.tag in (W + "del", W + "moveFrom"):
            return True
        if node.tag in _ARRIVED or node.tag in (W + "pPr", W + "txbxContent", _MC + "Fallback"):
            return False
        return any(walk(child) for child in node)

    return any(walk(child) for child in element)


def _paragraph(
    element: ET.Element,
    *,
    table: bool,
    moves: tuple[str, ...],
    fonts: Fonts,
    styles: _Styles,
    fields: FieldReading | None = None,
) -> _Paragraph:
    names: list[str] = []
    comments: list[str] = []
    built = False
    for node in element.iter():
        if node.tag == W + "bookmarkStart":
            name = node.get(W + "name", "")
            if _IDENTIFIER.match(name) and name not in names:
                names.append(name)
            built = built or name == BUILT_HEADING
        elif node.tag == W + "commentRangeStart":
            comments.append(node.get(W + "id", ""))
    # What a reader sees once every tracked change is accepted. A picture or an equation
    # deleted, or moved away, with Track Changes on is still in the XML, and read from there
    # it came back as if untouched: the deletion or the move said "nothing came back".
    seen = list(_visible(element))
    picture = any(node.tag in _PICTURES for node in seen)
    embeds = tuple(
        rid
        for node in seen
        if (rid := node.get(_R + "embed") or (node.tag == _VML_IMAGE and node.get(_R + "id")))
    )
    properties = element.find(f"{W}pPr/{W}rPr")
    mark = next(
        (
            kind
            for kind in ("moveFrom", "del", "moveTo", "ins")
            if properties is not None and properties.find(W + kind) is not None
        ),
        "",
    )
    joined = runs_on(element)
    retracted = joined and properties is not None and any(
        properties.find(W + kind) is not None for kind in ("ins", "moveTo")
    )
    # Enter at the end of a paragraph marks its mark inserted too, and one retyped whole has
    # no text but inserted text: what it does have is the text it deleted.
    arrived = mark in ("moveTo", "ins") and not _kept(element) and not _removes(element)
    text, tokens, unread, places = _read(element, fonts, fields)
    maths = None
    if any(node.tag == _M + "oMath" for node in seen):
        # Word deletes an equation run by run with Track Changes on, leaving the `m:oMath`
        # around nothing: an equation with no text left is gone.
        maths = "".join(node.text or "" for node in seen if node.tag == _M + "t") or None
    at: dict[str, int] = {}
    for name, offset in places:
        at.setdefault(name, offset)
    return _Paragraph(
        tuple(names),
        text,
        tuple(comments),
        joined,
        table,
        picture,
        tokens,
        embeds,
        maths,
        mark=mark,
        arrived=arrived,
        retracted=retracted,
        moves=moves,
        role=_role(element, styles),
        unread=unread,
        style=_style(element, styles),
        at=tuple(at.items()),
        beyond=tuple(_beyond(seen)),
        built=built,
        element=element,
    )


#: The note references a paragraph's text holds, by the kind of note each names.
_NOTE_REFERENCES = {W + "footnoteReference": "footnote", W + "endnoteReference": "endnote"}


def _beyond(seen: list[ET.Element]) -> Iterable[tuple[str, str]]:
    """What a paragraph holds that Word keeps outside its text, in the order it stands, of
    the nodes `_visible` found: a note's id, an equation's text, and a link's relationship
    id, the bookmark it names and the words it shows, each ended by `_APART`.

    `import` compared paragraphs by their text alone, and Word keeps a footnote's text in
    `footnotes.xml`, an equation in `m:t` runs and a link's address in the relationships. An
    edit to any of them, or a footnote deleted, left the text as it was: nothing was merged
    or reported. The ids are Word's to renumber on a save, so `paragraphs_of` reads what each
    names. An equation is read with its tracked changes accepted, as the paragraph's own
    text is.

    A link inside a field is the field's: Zotero's plugin, refreshing a live build's
    citations, can link each to the reference list, and a field is read by its code
    (`blocks`, `fields`), not by what it shows."""
    simple = {id(n) for f in seen if f.tag == W + "fldSimple" for n in f.iter() if n is not f}
    fields = 0  # the complex fields open around the node, from their begin to their end
    for node in seen:
        if node.tag == W + "fldChar":
            kind = node.get(W + "fldCharType")
            fields += 1 if kind == "begin" else -1 if kind == "end" and fields else 0
        elif node.tag in _NOTE_REFERENCES:
            yield _NOTE_REFERENCES[node.tag], node.get(W + "id", "")
        elif node.tag == _M + "oMath":
            yield "equation", "".join(n.text or "" for n in _visible(node) if n.tag == _M + "t")
        elif node.tag == W + "hyperlink" and not fields and id(node) not in simple:
            shown = "".join(n.text or "" for n in _visible(node) if n.tag == W + "t")
            parts = (node.get(_R + "id", ""), node.get(W + "anchor", ""), shown)
            yield "link", _APART.join(parts)


#: What separates a link's relationship id, bookmark and words in what `_beyond` yields.
_APART = "\x00"


def _bare_address(text: str) -> str:
    """An address as one would type it: no scheme, no `mailto:`, no closing `/`, its host in
    any case and the rest as written."""
    bare = text.strip()
    for scheme in ("mailto:", "https://", "http://"):
        if bare[: len(scheme)].lower() == scheme:
            bare = bare[len(scheme) :]
            break
    host, slash, rest = bare.partition("/")
    return (host.lower() + slash + rest).rstrip("/")


def _targets(archive: zipfile.ZipFile, part: str, document: Path) -> dict[str, str]:
    """Each relationship id of a part, and its target, its percent-escapes decoded: a
    program saving the document may write `(` as `%28`, and the address is the same."""
    rels = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if rels not in archive.namelist():
        return {}
    root = read_part(archive, rels, what=f"{document.name}:{rels}")
    return {rel.get("Id", ""): unquote(rel.get("Target", "")) for rel in root.iter(_RELS)}


def _link(held: str, targets: dict[str, str]) -> tuple[str, str]:
    """A link of `_beyond` as ("link", its address), or ("autolink", its address) where its
    words are its address. The address is the target, then the bookmark it names, which Word
    may keep apart as `w:anchor`. A link whose words are its address is one Word's AutoFormat
    makes of an address typed, or an autolink of the source's: its words are the paragraph's
    text, and compared there, so it is no link added (`merge._beyond_changed`)."""
    rid, anchor, shown = held.split(_APART)
    address = (targets.get(rid, "") if rid else "") + (f"#{anchor}" if anchor else "")
    # The target's escapes are decoded once already (`_targets`); the words' are now.
    automatic = shown.strip() and _bare_address(unquote(shown)) == _bare_address(address)
    return ("autolink" if automatic else "link"), address


def _named_beyond(
    archive: zipfile.ZipFile,
    part: str,
    document: Path,
    fonts: Fonts,
    fields: FieldReading | None = None,
) -> Callable[[tuple[str, str]], tuple[str, str | None]]:
    """What each note id and link of `_beyond` names in this document: a link's address
    (`_link`), and a note's text, tracked changes accepted and each field in it read as the
    paragraph's own are (`fields`), with each equation and each link's address in it. None
    for a note that cannot be told: it holds a citation `fields` does not know.

    A citation in a footnote of a live build is a Zotero field, and the paragraph's text reads
    one by its code; read by its words, every refreshed one was a footnote changed in Word.
    The build's record names each citation it made, and a record an earlier release wrote
    names none in a footnote; nor does any record name one inserted there in Word. Such a
    note is not compared, as no note was before."""
    untold = False

    def reading(code: str) -> str | None:
        nonlocal untold
        from manuscript_guard.citationfields import citation_of

        text = fields(code) if fields is not None else None
        untold |= text is None and citation_of(code) is not None
        return text

    notes: dict[tuple[str, str], str | None] = {}
    for kind in ("footnote", "endnote"):
        name = f"word/{kind}s.xml"
        if name not in archive.namelist():
            continue
        root = read_part(archive, name, what=f"{document.name}:{name}")
        inside = _targets(archive, name, document)
        for note in root.iter(W + kind):
            untold = False
            text = " ".join(
                _read(p, fonts, reading if fields is not None else None)[0]
                for p in note.iter(W + "p")
            )
            held = [spaced(text).strip()]
            for what, value in _beyond(list(_visible(note))):
                if what == "link":
                    what, value = _link(value, inside)
                if what in ("link", "equation"):
                    held.append(f"{what}: {value}")
            notes[(kind, note.get(W + "id", ""))] = None if untold else _APART.join(held)
    targets = _targets(archive, part, document)

    def named(entry: tuple[str, str]) -> tuple[str, str | None]:
        kind, held = entry
        if kind in ("footnote", "endnote"):
            return kind, notes.get((kind, held), "")
        return _link(held, targets) if kind == "link" else entry

    return named


def _visible(element: ET.Element):
    """Every node under `element`, `element` included, outside the subtrees `_UNSEEN` hides."""
    stack = [element]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(child for child in reversed(node) if child.tag not in _UNSEEN)


def _walk_body(
    node: ET.Element,
    moves: dict[int, tuple[str, ...]],
    styles: _Styles,
    *,
    fonts: Fonts,
    table: bool = False,
    fields: FieldReading | None = None,
) -> list[_Paragraph]:
    out: list[_Paragraph] = []
    for child in node:
        if child.tag == W + "tr" and child.find(f"{W}trPr/{W}del") is not None:
            # A table row deleted with Track Changes on: gone once the change is accepted.
            continue
        if child.tag == W + "p":
            found = moves.get(id(child), ())
            out.append(
                _paragraph(
                    child, table=table, moves=found, fonts=fonts, styles=styles, fields=fields
                )
            )
        elif child.tag == W + "tbl":
            out.extend(_walk_body(child, moves, styles, fonts=fonts, table=True, fields=fields))
        elif child.tag not in _UNSEEN and child.tag != W + "sectPr":
            # Content controls, custom XML, table rows and cells: look inside.
            inside = table or child.tag == W + "tc"
            out.extend(
                _walk_body(child, moves, styles, fonts=fonts, table=inside, fields=fields)
            )
    return out


def _move_names(body: ET.Element) -> dict[int, tuple[str, ...]]:
    """The tracked moves each paragraph's moved text belongs to, by `id()` of the paragraph.

    Word marks a move with a range on each side, a start and an end sharing an id, and names
    the two ranges alike. The ends need not sit in the paragraph they begin in, or in any
    paragraph, so the ranges are followed through the body in document order.
    """
    found: dict[int, list[str]] = {}
    open_ranges: dict[tuple[str, str], str] = {}

    def walk(node: ET.Element, paragraph: ET.Element | None) -> None:
        if node.tag in _MOVE_STARTS:
            open_ranges[(_MOVE_STARTS[node.tag], node.get(W + "id", ""))] = node.get(
                W + "name", ""
            )
        elif node.tag in _MOVE_ENDS:
            open_ranges.pop((_MOVE_ENDS[node.tag], node.get(W + "id", "")), None)
        elif node.tag in (W + "moveFrom", W + "moveTo") and paragraph is not None:
            side = node.tag.removeprefix(W)
            names = found.setdefault(id(paragraph), [])
            names += [
                name
                for (kind, _id), name in open_ranges.items()
                if kind == side and name not in names
            ]
        # A paragraph mark's own move is in its properties, and says nothing about a range.
        if node.tag in (W + "pPr", W + "txbxContent", _MC + "Fallback"):
            return
        here = node if node.tag == W + "p" else paragraph
        for child in node:
            walk(child, here)

    walk(body, None)
    return {key: tuple(names) for key, names in found.items()}


def _settled(paragraphs: list[_Paragraph]) -> list[_Paragraph]:
    """Each identifier on the paragraph it names, where tracked changes say Word left it.

    - A paragraph moved with Track Changes on leaves its identifier in the moved-from copy.
      Word names each move, with the same name on the paragraphs it left and those it
      arrived as, so the identifier goes to the paragraph it became. Only a move of whole
      paragraphs is read, with as many arriving as leaving: the identifier then has exactly
      one place to go. Anything else keeps its identifiers where they are, and the import
      reports it rather than guessing.
    - A paragraph that arrived, mark and every word of it, in front of an identified one
      took that one's identifier, which goes back to the paragraph it names. That is a paste
      landing at the start of a paragraph, and Enter pressed there. It goes past a paragraph
      that arrived and was deleted again, and no further: a paragraph deleted whole takes
      its own identifier back and is reported deleted. Only a recorded move gives one to an
      empty line; text typed on the empty line a spacer such as `&nbsp;` renders as is text
      typed where that paragraph renders nothing, and is refused as such.

    Moves come first, so that an identifier a move carries is not then taken for one that
    slid.
    """
    out = list(paragraphs)
    carried: set[str] = set()
    for move in dict.fromkeys(name for paragraph in out for name in paragraph.moves):
        involved = [i for i, paragraph in enumerate(out) if move in paragraph.moves]
        left = [i for i in involved if out[i].mark == "moveFrom" and not out[i].text]
        # Enter at the end of the moved copy marks its mark inserted, not moved.
        arrived = [i for i in involved if out[i].mark in ("moveTo", "ins") and out[i].arrived]
        if not left or len(left) != len(arrived) or len(left) + len(arrived) != len(involved):
            continue
        for was, now in zip(left, arrived, strict=True):
            carried.update(out[was].names)
            out[now] = replace(out[now], names=out[was].names + out[now].names)
            out[was] = replace(out[was], names=())
    for index, paragraph in enumerate(out):
        slid = tuple(name for name in paragraph.names if name not in carried)
        if not (paragraph.arrived and slid) or paragraph.table:
            continue
        after = next(
            (
                i
                for i in range(index + 1, len(out))
                if not out[i].arrived and not (out[i].retracted and not out[i].text)
            ),
            None,
        )
        if after is None or out[after].table:
            continue
        if not out[after].text and not out[after].runs_on and paragraph.mark != "moveTo":
            continue
        out[after] = replace(out[after], names=slid + out[after].names)
        out[index] = replace(paragraph, names=tuple(n for n in paragraph.names if n in carried))
    return out



def paragraphs_of(
    document: Path, part: str = "word/document.xml", fields: FieldReading | None = None
) -> list[_Paragraph]:
    """Every paragraph in one part of the document, in order, tables included, each carrying
    the identifiers of the paragraph it is (see `_settled`)."""
    try:
        with open_archive(document) as archive:
            if part not in archive.namelist():
                return []
            root = read_part(archive, part, what=f"{document.name}:{part}")
            styles = _styles(archive, document.name)
            # Which font a run is in decides what its text is; see `wordfonts`.
            fonts = Fonts.of(archive, document.name)
            named = _named_beyond(archive, part, document, fonts, fields)
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    body = root.find(W + "body")
    body = body if body is not None else root
    walked = _walk_body(body, _move_names(body), styles, fonts=fonts, fields=fields)
    walked = [replace(p, beyond=tuple(map(named, p.beyond))) if p.beyond else p for p in walked]
    return _settled(walked)


def fields_of(document: Path) -> dict[str, list[str]]:
    """The code of each field in a paragraph, and the tag of each content control, by the
    identifier the paragraph carries, in order: what is seen, a field deleted as a tracked
    change being gone. A paragraph without an identifier is not listed.

    What `import` reads a citation a co-author inserted with a reference manager by: its
    words come back as prose, and its code names the work."""
    try:
        with open_archive(document) as archive:
            root = read_part(archive, "word/document.xml", what=document.name)
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    found: dict[str, list[str]] = {}
    for paragraph in root.iter(W + "p"):
        names = [
            node.get(W + "name", "")
            for node in paragraph.iter(W + "bookmarkStart")
            if _IDENTIFIER.match(node.get(W + "name", ""))
        ]
        if not names:
            continue
        codes: list[str] = []
        code: list[str] | None = None
        for node in _visible(paragraph):
            if node.tag == W + "fldChar":
                kind = node.get(W + "fldCharType", "")
                if kind == "begin":
                    code = []
                elif kind == "separate" and code is not None:
                    codes.append("".join(code))
                    code = None
            elif node.tag == W + "instrText" and code is not None:
                code.append(node.text or "")
            elif node.tag == W + "fldSimple":
                codes.append(node.get(W + "instr", ""))
            elif node.tag == W + "tag" and node.get(W + "val"):
                codes.append(node.get(W + "val", ""))
        if codes:
            found.setdefault(names[0], []).extend(codes)
    return found


def built_heading(element: ET.Element) -> bool:
    """Whether a `w:p` is the heading the build put over the reference list
    (`BUILT_HEADING`): what `blocks` and the marked-up copy pass over."""
    return element.tag == W + "p" and any(
        node.get(W + "name") == BUILT_HEADING for node in element.iter(W + "bookmarkStart")
    )


def built_heading_text(document: Path) -> str | None:
    """What the heading the build put over the reference list says, tracked changes accepted;
    None where the document has none (`BUILT_HEADING`)."""
    return next((p.text for p in paragraphs_of(document) if p.built and not p.table), None)


def blocks(document: Path, fields: FieldReading | None = None) -> list[Block]:
    """The body as a reader sees it once every tracked change is accepted.

    `fields` reads a field by its code where it gives a text for it (see `_read`): a
    citation of a live build, which shows whatever Zotero last formatted, is read as the
    source wrote it.

    Each table is one block: its cells carry no identifiers and are not compared. A
    paragraph whose mark was deleted is folded into the one after it - a join, which is how
    Word shows it. If nothing of it is left, it was deleted outright and its identifier goes
    with it rather than being carried into its neighbour, where it would read as a join.
    """
    paragraphs = paragraphs_of(document, fields=fields)
    pictures = _pictures(document, {r for p in paragraphs for r in p.embeds})
    out: list[Block] = []
    pending: list[_Paragraph] = []
    cells: list[str] | None = None
    for paragraph in paragraphs:
        # The build's heading over the reference list is not read back (`BUILT_HEADING`).
        if paragraph.built and not paragraph.table:
            continue
        if paragraph.table:
            if cells is None:
                out.extend(_fold(pending))
                pending, cells = [], []
            cells.append(paragraph.text)
            continue
        if cells is not None:
            out.append(Block(kind="table", key=_digest(cells)))
            cells = None
        if paragraph.picture and _no_text(paragraph):
            # A figure: a picture and no text. Read as an empty paragraph it was no boundary
            # at all, and a paragraph moved past it went unseen. An identifier on it is one
            # Word left there (see `Block.stranded`).
            out.extend(_stranded(pending, paragraph, "figure"))
            pending = []
            seen = [pictures.get(rid) for rid in paragraph.embeds]
            key = _digest(seen) if seen and all(seen) else ""
            out.append(Block(kind="figure", key=key))
            continue
        if paragraph.maths is not None and _no_text(paragraph):
            # Display maths: an equation and no text. Read as an empty paragraph, it could be
            # dragged into another section or deleted and import said "nothing came back".
            out.extend(_stranded(pending, paragraph, "equation"))
            pending = []
            out.append(Block(kind="equation", key=_digest([paragraph.maths])))
            continue
        pending.append(paragraph)
        if not paragraph.runs_on:
            out.extend(_fold(pending))
            pending = []
    if cells is not None:
        out.append(Block(kind="table", key=_digest(cells)))
    out.extend(_fold(pending))
    return out


def _digest(parts: Iterable[str | None]) -> str:
    return hashlib.sha256("\x00".join(part or "" for part in parts).encode("utf-8")).hexdigest()


def _pictures(document: Path, wanted: set[str]) -> dict[str, str]:
    """A digest of each picture the body shows, by relationship id.

    What tells one figure from another in a document Word has saved. The relationship id and
    the file it names are not: Word renumbers and renames them on every save. A picture that
    cannot be read gets no digest, and its figure is then known by its place alone.
    """
    if not wanted:
        return {}
    rels = "word/_rels/document.xml.rels"
    try:
        with open_archive(document) as archive:
            if rels not in archive.namelist():
                return {}
            digests: dict[str, str | None] = {}
            found = {}
            for rel in read_part(archive, rels, what=f"{document.name}:{rels}").iter(_RELS):
                rid, target = rel.get("Id", ""), rel.get("Target", "")
                if rid not in wanted or rel.get("TargetMode") == "External" or not target:
                    continue
                part = target[1:] if target.startswith("/") else posixpath.normpath(
                    f"word/{target}"
                )
                if part not in digests:
                    digests[part] = _digest_of(archive, part)
                if digests[part]:
                    found[rid] = digests[part]
            return found
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc


def _digest_of(archive: zipfile.ZipFile, part: str) -> str | None:
    """A digest of one part, or None when it cannot be read.

    Reading a picture is not what the import is for, so a part it cannot read must not stop
    it: a missing part, a compression `zipfile` does not support, an encrypted or corrupt one.
    Each decompressor fails in its own way - a list of the exceptions missed `lzma.LZMAError`
    and the import died with a traceback - so any failure means only that the figure is
    known by its place.
    """
    try:
        return hashlib.sha256(archive.read(part)).hexdigest()
    except Exception:
        return None


def _no_text(paragraph: _Paragraph) -> bool:
    """Whether a paragraph showing a picture or display maths is a figure or an equation: it
    holds no text. An identifier on it is not its own (see `Block.stranded`)."""
    return not paragraph.text


def _stranded(pending: list[_Paragraph], paragraph: _Paragraph, kind: str) -> list[Block]:
    """What comes before a figure or an equation: the paragraphs waiting to be folded, and
    the identifiers on the figure's or equation's own paragraph, as they were read before it
    was one. A paragraph run on into it keeps them, as a join does; on their own they are a
    block with no text, `stranded` on that kind."""
    if not paragraph.names:
        return _fold(pending)
    folded = _fold([*pending, replace(paragraph, picture=False, embeds=(), maths=None)])
    return [replace(b, stranded=kind) if not b.text else b for b in folded]


def _fold(run: list[_Paragraph]) -> list[Block]:
    if not run:
        return []
    # One holding only a symbol with no text is not an empty line: left out, its identifier
    # was dropped, and a paragraph joined in Word was reported deleted.
    kept = [p for p in run if p.text or p.unread or p is run[-1]]
    names = tuple(dict.fromkeys(n for p in kept for n in p.names))
    text = spaced(" ".join(p.text for p in kept if p.text)).strip()
    # Token extents are read from the build import compares with, which has no tracked
    # changes to fold; offsets into a joined paragraph would need shifting, so none are kept.
    tokens = kept[0].tokens if len(kept) == 1 else ()
    unread = tuple(u for p in run for u in p.unread)
    arrived = all(p.arrived for p in kept)
    # The role of the paragraph the block opens with, which carries its identifier: a
    # paragraph run on into the heading after it is that paragraph, joined, not a heading.
    role = kept[0].role
    return [
        Block(
            names=names,
            text=text,
            tokens=tokens,
            unread=unread,
            arrived=arrived,
            role=role,
            style=kept[0].style,
            at=_places(kept, text),
            beyond=tuple(entry for p in run for entry in p.beyond),
        )
    ]


def _places(kept: list[_Paragraph], text: str) -> tuple[tuple[str, int], ...]:
    """Where each identifier's bookmark sits in the text of paragraphs folded into one, a
    tracked join: each paragraph's own places, past the text of those before it. None where
    the folded text is not their texts joined by a space."""
    found: dict[str, int] = {}
    joined = ""
    for paragraph in kept:
        start = len(joined) + (1 if joined and paragraph.text else 0)
        for name, offset in paragraph.at:
            found.setdefault(name, start + offset)
        if paragraph.text:
            joined = f"{joined} {paragraph.text}" if joined else paragraph.text
    return tuple(found.items()) if joined == text else ()


def comment_anchors(document: Path) -> dict[str, str]:
    """Which paragraph each comment is attached to, by the comment's id.

    Not a table cell's bookmark, which `blocks` already refuses as an identity: every build
    before identifiers moved off tables put one in each pipe table's first cell, and a cell
    is never the source block the identifier names.
    """
    found: dict[str, str] = {}
    for paragraph in paragraphs_of(document):
        if paragraph.names and not paragraph.table:
            for ident in paragraph.comments:
                found[ident] = paragraph.names[0]
    return found


def comment_texts(document: Path) -> list[tuple[dict[str, str], str]]:
    """Each comment's attributes and its text, from `word/comments.xml`."""
    try:
        with open_archive(document) as archive:
            if "word/comments.xml" not in archive.namelist():
                return []
            root = read_part(archive, "word/comments.xml", what=f"{document.name}:comments")
            fonts = Fonts.of(archive, document.name)
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    out = []
    for comment in root.iter(W + "comment"):
        attributes = {key.removeprefix(W): value for key, value in comment.attrib.items()}
        text = " ".join(_text(p, fonts) for p in comment.iter(W + "p"))
        out.append((attributes, spaced(text).strip()))
    return out


_W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
_W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
_W16CID = "{http://schemas.microsoft.com/office/word/2016/wordml/cid}"


@dataclass(frozen=True)
class WordComment:
    """One comment as Word keeps it. A reply is a comment of its own, over the same words."""

    #: `w:id`, which ties the comment to its range in the body. Word renumbers it each time
    #: it saves (Word 16, 2026-10-20): a comment added above another moved the other's id on.
    identifier: str
    author: str
    #: As Word writes it: the local time of whoever commented, marked `Z` all the same.
    date: str
    #: Each paragraph of the comment, as text, on a line of its own.
    text: str
    #: The `w14:paraId` of each of its paragraphs, which a reply names its comment by.
    paragraphs: tuple[str, ...] = ()
    #: The paragraph of the comment this one replies to, "" for a comment that starts a thread.
    parent: str = ""
    #: Word's "Resolve" was clicked on its thread.
    done: bool = False
    #: `w16cid:durableId`, which Word keeps through a save, "" where it wrote none.
    durable: str = ""


def word_comments(document: Path) -> list[WordComment]:
    """Every comment in `word/comments.xml`, with what Word keeps of it in two other parts:
    which comment it replies to and whether its thread is resolved, in
    `word/commentsExtended.xml`, and the id it keeps through a save, in
    `word/commentsIds.xml`. A document without them has no replies, nothing resolved and no
    lasting ids: Word 16 writes all three, a pandoc-built document resolved in Word only once
    it is converted from compatibility mode (verified 2026-10-20)."""
    try:
        with open_archive(document) as archive:
            names = set(archive.namelist())
            if "word/comments.xml" not in names:
                return []

            def part(name: str) -> ET.Element | None:
                if name not in names:
                    return None
                return read_part(archive, name, what=f"{document.name}:{name.split('/')[-1]}")

            root = part("word/comments.xml")
            extended = part("word/commentsExtended.xml")
            lasting = part("word/commentsIds.xml")
            fonts = Fonts.of(archive, document.name)
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    parents: dict[str, str] = {}
    resolved: set[str] = set()
    for node in extended.iter(_W15 + "commentEx") if extended is not None else ():
        paragraph = node.get(_W15 + "paraId", "")
        if node.get(_W15 + "paraIdParent"):
            parents[paragraph] = node.get(_W15 + "paraIdParent", "")
        if node.get(_W15 + "done") in ("1", "true"):
            resolved.add(paragraph)
    durable = {
        node.get(_W16CID + "paraId", ""): node.get(_W16CID + "durableId", "")
        for node in (lasting.iter(_W16CID + "commentId") if lasting is not None else ())
    }
    out = []
    for comment in root.iter(W + "comment"):
        paragraphs = tuple(
            p.get(_W14 + "paraId", "") for p in comment.iter(W + "p") if p.get(_W14 + "paraId")
        )
        lines = [spaced(_text(p, fonts)).strip() for p in comment.iter(W + "p")]
        out.append(
            WordComment(
                identifier=comment.get(W + "id", ""),
                author=comment.get(W + "author", ""),
                date=comment.get(W + "date", ""),
                text="\n".join(lines).strip("\n"),
                paragraphs=paragraphs,
                parent=next((parents[p] for p in paragraphs if p in parents), ""),
                done=any(p in resolved for p in paragraphs),
                durable=next((durable[p] for p in paragraphs if durable.get(p)), ""),
            )
        )
    return out


def comment_ranges(document: Path) -> dict[str, str]:
    """The words each comment was made on, by the comment's `w:id`: the text between its
    `w:commentRangeStart` and `w:commentRangeEnd` in the body, every tracked change accepted
    and every break between paragraphs read as a space. "" for a comment made at a point."""
    try:
        with open_archive(document) as archive:
            root = read_part(archive, "word/document.xml", what=f"{document.name}:document")
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    opened: set[str] = set()
    found: dict[str, list[str]] = {}

    def add(text: str) -> None:
        for ident in opened:
            found[ident].append(text)

    # Depth first, in document order, without recursion: a range can start in one paragraph
    # and end in another, so its text is gathered across them.
    stack: list[ET.Element | None] = [root]
    while stack:
        node = stack.pop()
        if node is None:
            add(" ")  # the end of a paragraph
        elif node.tag == W + "commentRangeStart":
            ident = node.get(W + "id", "")
            opened.add(ident)
            found.setdefault(ident, [])
        elif node.tag == W + "commentRangeEnd":
            opened.discard(node.get(W + "id", ""))
        elif node.tag == W + "t":
            add(node.text or "")
        elif node.tag in _SPACES:
            add(" ")
        elif node.tag not in _UNSEEN:
            if node.tag == W + "p":
                stack.append(None)
            stack.extend(reversed(node))
    return {ident: spaced("".join(parts)).strip() for ident, parts in found.items()}
