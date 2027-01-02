"""The report draft as a Word file (`--report-draft FILE.docx`), from the paragraphs the Markdown
one is written from (`auditing.draft`).

It is written here, part by part, and no other program is asked: a referee may have no pandoc,
and the page in the browser has none. The words of a finding, and those it quotes of the paper,
are set as they stand: Word reads no Markdown, so "*p*<0.05" is what the paper prints. In the
draft's own sentences the name of an option or of a code stands apart in a fixed-width face, and
its backticks are left out.

The file holds no date and no name, and the same draft gives the same bytes. Word writes who
saved a file into it, and a journal may promise that nobody is told who its referees are, so the
file asks Word to leave that out (`w:removePersonalInformation`).

It keeps a short sum of each line it was made with (`MARK`), a document variable, which Word
keeps and shows nobody. The finished report is named as the referee's comments when the revision
comes (`compare --comments`), and `not_the_draft_s` tells by them the lines that nobody changed
from those the referee wrote. A style cannot: Word gives a new line the style of the one before.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part

if TYPE_CHECKING:
    from manuscript_guard.auditing.draft import Block

#: The first date a .zip can hold: the file says nothing of the day it was made.
_WHEN = (1980, 1, 1, 0, 0, 0)
#: What XML 1.0 cannot hold, left out of a text.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
#: The name of an option or of a code in the draft's own sentences.
_NAMED = re.compile(r"`([^`]+)`")
#: The style of each kind of paragraph, by `draft`'s names for them.
_STYLES = {
    "note": "DraftNote", "heading": "Heading1", "under": "Heading2", "said": "",
    "point": "ListBullet", "more": "ListContinue", "quoted": "QuotedWords", "model": "",
}  # fmt: skip

#: The document variables that hold a sum of each line of the draft, by how their names begin;
#: how many sums one holds, since Word reads none past 65,280 characters; and their part.
MARK = "manuscript-guard-draft"
_SUMS = 4000
_SETTINGS_PART = "word/settings.xml"

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f'xmlns:w="{_NAMESPACE}"'
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml"

_TYPES = (
    f'{_HEAD}<Types xmlns="{_PACKAGE}/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    f'<Override PartName="/word/document.xml" ContentType="{_WORD}.document.main+xml"/>'
    f'<Override PartName="/word/styles.xml" ContentType="{_WORD}.styles+xml"/>'
    f'<Override PartName="/word/numbering.xml" ContentType="{_WORD}.numbering+xml"/>'
    f'<Override PartName="/word/settings.xml" ContentType="{_WORD}.settings+xml"/>'
    "</Types>"
)
_ROOT = (
    f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
    f'<Relationship Id="rId1" Type="{_OFFICE}/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)
_PARTS = (
    f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
    + "".join(
        f'<Relationship Id="rId{at}" Type="{_OFFICE}/{part}" Target="{part}.xml"/>'
        for at, part in enumerate(("styles", "numbering", "settings"), start=1)
    )
    + "</Relationships>"
)
# Without the mode of today's Word it opens the file as one of 2007's, and says so.
_SETTINGS = (
    f"{_HEAD}<w:settings {_W}><w:removePersonalInformation/><w:compat>"
    '<w:compatSetting w:name="compatibilityMode" '
    'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>'
    "</w:compat>"
)
_NUMBERING = (
    f'{_HEAD}<w:numbering {_W}><w:abstractNum w:abstractNumId="0">'
    '<w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
    '<w:numFmt w:val="bullet"/><w:pStyle w:val="ListBullet"/><w:lvlText w:val="\u2022"/>'
    '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl>'
    '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
)


def _style(name: str, called: str, paragraph: str = "", run: str = "", more: str = "") -> str:
    """A paragraph's style, on the default one: Word's own by its name, or one of ours."""
    ours = "" if called.lower().startswith(("heading", "list")) else ' w:customStyle="1"'
    return (
        f'<w:style w:type="paragraph"{ours} w:styleId="{name}"><w:name w:val="{called}"/>'
        f'<w:basedOn w:val="Normal"/>{more}<w:qFormat/><w:pPr>{paragraph}</w:pPr>'
        f"<w:rPr>{run}</w:rPr></w:style>"
    )


def _heading(level: int, size: int) -> str:
    return _style(
        f"Heading{level}", f"heading {level}",
        f'<w:keepNext/><w:spacing w:before="{320 - 80 * level}" w:after="80"/>'
        f'<w:outlineLvl w:val="{level - 1}"/>',
        f'<w:b/><w:sz w:val="{size}"/>',
        '<w:next w:val="Normal"/>',
    )  # fmt: skip


_STYLE_SHEET = (
    f"{_HEAD}<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr>"
    '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/>'
    '<w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
    '<w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    "</w:docDefaults>"
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
    "<w:qFormat/></w:style>"
    + _style("DraftNote", "Draft note", run="<w:i/>")
    + _heading(1, 30)
    + _heading(2, 25)
    + _style(
        "ListBullet", "List Bullet",
        '<w:numPr><w:numId w:val="1"/></w:numPr><w:spacing w:after="60"/>'
        '<w:ind w:left="360" w:hanging="360"/>',
    )
    + _style("ListContinue", "List Continue", '<w:spacing w:after="60"/><w:ind w:left="360"/>')
    # No spelling is checked in the paper's words: they are not the referee's to mend.
    + _style("QuotedWords", "Quoted words", '<w:spacing w:after="60"/><w:ind w:left="360"/>',
             '<w:noProof/><w:color w:val="595959"/>')
    + '<w:style w:type="character" w:customStyle="1" w:styleId="NamedOption">'
    '<w:name w:val="Named option"/><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" '
    'w:cs="Consolas"/><w:noProof/></w:rPr></w:style>'
)  # fmt: skip
#: The style of the mark that a model's paragraph begins with, and not of the paragraph: whoever
#: deletes the mark has a paragraph like the others. Only a file that a model wrote in has it.
_MODEL_MARK = (
    '<w:style w:type="character" w:customStyle="1" w:styleId="ModelMark">'
    '<w:name w:val="Model mark"/><w:rPr><w:b/><w:noProof/><w:color w:val="B4400A"/></w:rPr>'
    "</w:style>"
)


#: What sets the name of an option apart in its sentence, and the mark of a model's paragraph.
_APART = '<w:rPr><w:rStyle w:val="NamedOption"/></w:rPr>'
_MARKED = '<w:rPr><w:rStyle w:val="ModelMark"/></w:rPr>'


def made(blocks: Sequence[Block]) -> bytes:
    """The Word file of a draft's paragraphs."""
    mark = _MODEL_MARK if any(block.kind == "model" for block in blocks) else ""
    body = "".join(_paragraph(block) for block in blocks)
    parts = {
        "[Content_Types].xml": _TYPES,
        "_rels/.rels": _ROOT,
        "word/document.xml": f"{_HEAD}<w:document {_W}><w:body>{body}</w:body></w:document>",
        "word/_rels/document.xml.rels": _PARTS,
        "word/styles.xml": f"{_STYLE_SHEET}{mark}</w:styles>",
        "word/numbering.xml": _NUMBERING,
        _SETTINGS_PART: f"{_SETTINGS}{_marked(blocks)}</w:settings>",
    }
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(zipfile.ZipInfo(name, _WHEN), text.encode("utf-8"),
                             zipfile.ZIP_DEFLATED)  # fmt: skip
    return held.getvalue()


def _sum(line: str) -> str:
    """A short sum of what a line says, without its spaces, which are set and read back
    differently, and without the backticks and what else the file leaves out. "" for a line
    that says nothing."""
    said = "".join(_NOT_XML.sub("", line).replace("`", "").split())
    return hashlib.sha256(said.encode("utf-8")).hexdigest()[:12] if said else ""


def _marked(blocks: Sequence[Block]) -> str:
    """The document variables with a sum of each paragraph, a line where the file is read."""
    sums = list(dict.fromkeys(filter(None, (_sum(block.text) for block in blocks))))
    held = "".join(
        f'<w:docVar w:name="{MARK}-{at // _SUMS + 1}" w:val="{",".join(sums[at : at + _SUMS])}"/>'
        for at in range(0, len(sums), _SUMS)
    )
    return f"<w:docVars>{held}</w:docVars>" if held else ""


def not_the_draft_s(path: Path, text: str) -> tuple[str, int]:
    """A Word file's text with each line emptied that the draft it was begun from had and nobody
    changed, so that every other line keeps its place; and how many were emptied. None is where
    the file was no draft, or where what wrote it last kept no mark."""
    try:
        with open_archive(path) as archive:
            settings = read_part(archive, _SETTINGS_PART)
    except UnsafeDocument:
        return text, 0
    name, value = f"{{{_NAMESPACE}}}name", f"{{{_NAMESPACE}}}val"
    drafted = {one for mark in settings.iter(f"{{{_NAMESPACE}}}docVar")
               if (mark.get(name) or "").startswith(MARK)
               for one in (mark.get(value) or "").split(",") if one}  # fmt: skip
    lines = text.split("\n")
    kept = ["" if _sum(line) in drafted else line for line in lines]
    return "\n".join(kept), sum(now != was for now, was in zip(kept, lines, strict=True))


def _paragraph(block: Block) -> str:
    style = _STYLES[block.kind]
    kind = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    runs = "".join(
        f"<w:r>{face}{_text(words)}</w:r>" for words, face in _runs(block)
    )
    return f"<w:p>{kind}{runs}</w:p>"


def _runs(block: Block) -> Iterator[tuple[str, str]]:
    """The block's words, and the face of each piece: that of the name of an option or of a code,
    or of the mark that a model's paragraph begins with."""
    if block.kind == "model":
        mark, space, words = block.text.partition(" ")
        yield mark, _MARKED
        yield space + words, ""
        return
    if not block.own:
        yield block.text, ""
        return
    for at, words in enumerate(_NAMED.split(block.text)):
        if words:
            yield words, _APART if at % 2 else ""


def _text(words: str) -> str:
    """A run's words, each new line and each tab as Word writes it."""
    words = _NOT_XML.sub("", words.replace("\r\n", "\n").replace("\r", "\n"))
    return "".join(
        {"\n": "<w:br/>", "\t": "<w:tab/>"}.get(
            piece, f'<w:t xml:space="preserve">{escape(piece)}</w:t>'
        )
        for piece in re.split(r"([\n\t])", words)
        if piece
    )


__all__ = ["MARK", "made", "not_the_draft_s"]
