"""A JATS full text read as a reader reads it (HTA B4).

PMC and Europe PMC serve an open paper's full text as JATS XML, and an author stores it as
`<key>.xml`. Read as plain text, its tags stayed in it: a quote across `<italic>`, a citation's
number or two cells of a table was never found, and a table's rows read as markup.

So a stored `.xml` whose root is a JATS `<article>`, or PMC's `<pmc-articleset>` around one,
is read as its text: every element a block of its own, apart from the words beside it,
except those set inside a line (`INLINE`) and MathML's, whose words join the words they
stand among as a browser shows them. Where two digits would meet across an element's edge
they are set apart, as are a digit with its stop or comma before the edge and a digit
after it: `13.4<sup>2</sup>` is 13.4 and an exponent, and a value followed by a citation's
number, after the sentence's stop or not, is the value, never 13.42 or 14.3;
`HbA<sub>1c</sub>` is HbA1c. Of
what is given in several forms (`<alternatives>`), a formula in TeX and MathML or a table as
its picture and its cells, the MathML is read, or else the first form that holds words, never
a picture's empty element (round 1 of #1049). The whole article
is read, its title, abstract, body, tables, captions and back matter, wherever a quote may be
taken from. Any other `.xml` is read as before, as text.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET

from manuscript_guard.safexml import parse_full_text

#: How much of a file's start is looked at to tell a JATS article: its declaration, its
#: document type and a comment or two stand before the root.
HEAD = 8192
#: The root of a JATS article, or of PMC's set of them, after what may stand before a root;
#: or a document type that names one, which `parse_full_text` refuses if it declares more.
_ROOT = re.compile(
    rb"\A(?:\xef\xbb\xbf)?\s*(?:<\?xml[^>]*\?>\s*)?(?:<!--.*?-->\s*)*"
    rb"(?:<!DOCTYPE\s+(?:article|pmc-articleset)\b"
    rb"|(?:<!DOCTYPE[^>\[]*>\s*)?(?:<!--.*?-->\s*)*<(?:article|pmc-articleset)[\s>/])",
    re.DOTALL,
)
#: The elements JATS sets inside a line of text: their words join the words beside them.
#: Every other element is a block, its text apart from what stands before and after it: a
#: paragraph, a title, a table's cell, a caption, an entry of the references.
INLINE = frozenset({
    "abbrev", "bold", "email", "ext-link", "fixed-case", "inline-formula", "inline-graphic",
    "italic", "monospace", "named-content", "overline", "private-char", "roman",
    "sans-serif", "sc", "strike", "styled-content", "sub", "sup", "underline", "uri", "xref",
})  # fmt: skip
#: MathML, whose elements are all set inside the line of the formula they make.
MATHML = "{http://www.w3.org/1998/Math/MathML}"
#: Where an inline element opens or closes, until the text is put together: a NUL, which no
#: article's text holds.
EDGE = "\x00"
#: Two digits that meet across an element's edge, or a digit and its stop or comma before
#: the edge and a digit after it: `14.<sup>3</sup>` is 14 and a citation's number, not 14.3.
_DIGITS_MEET = re.compile(r"(?<=\d)\x00+(?=\d)|(?<=\d[.,])\x00+(?=\d)")
_LINES = re.compile(r"[ \t]*\n\s*")


def is_jats(path: Path) -> bool:
    """Whether a stored file is a JATS article, or PMC's set of them, by what it opens with."""
    try:
        with path.open("rb") as file:
            head = file.read(HEAD)
    except OSError:
        return False
    return _ROOT.match(head) is not None


def jats_text(path: Path) -> str:
    """The article's text, a line to each block, the words of an inline element joined with
    the words beside it. Raises `safexml.UnsafeDocument` where it cannot be parsed safely."""
    parts = _parts(parse_full_text(path.read_bytes(), what=path.name))
    text = apart("".join(parts)).replace(EDGE, "")
    return _LINES.sub("\n", text).strip()


def apart(text: str) -> str:
    """The text with a space where two digits meet across an element's edge, or a digit and
    its stop or comma and a digit."""
    return _DIGITS_MEET.sub(" ", text)


def _local(tag: object) -> str:
    """An element's name without its namespace: `{http://www.w3.org/1998/Math/MathML}mi`."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _edge(node: ET.Element) -> str:
    inline = isinstance(node.tag, str) and node.tag.startswith(MATHML)
    return EDGE if inline or _local(node.tag) in INLINE else "\n"


#: The forms of `<alternatives>` that are pictures: what one says of itself, its
#: alternative text or its caption, is no reading of the table or formula it shows.
_PICTURES = frozenset({"graphic", "inline-graphic", "media", "inline-media"})


def _read(node: ET.Element) -> list[ET.Element]:
    """The children whose text is read: of `<alternatives>`, its MathML, or else the first
    that holds words and is no picture, or else its first."""
    children = list(node)
    if _local(node.tag) != "alternatives" or not children:
        return children
    mathml = [child for child in children if _local(child.tag) == "math"]
    worded = [
        child
        for child in children
        if _local(child.tag) not in _PICTURES and "".join(child.itertext()).strip()
    ]
    return mathml[:1] or worded[:1] or children[:1]


def _parts(root: ET.Element) -> list[str]:
    """The pieces of the article's text in order, each element's edge before and after it.
    Walked with a list rather than by recursion, as deep as the document is nested."""
    parts: list[str] = []
    todo: list[ET.Element | str] = [root]
    while todo:
        item = todo.pop()
        if isinstance(item, str):
            parts.append(item)
            continue
        edge = _edge(item)
        parts.append(edge)
        if item.text:
            parts.append(item.text)
        todo.append(edge)
        read = _read(item)
        for child in reversed(list(item)):
            if child.tail:
                todo.append(child.tail)
            if child in read:
                todo.append(child)
    return parts


__all__ = ["EDGE", "INLINE", "MATHML", "apart", "is_jats", "jats_text"]
