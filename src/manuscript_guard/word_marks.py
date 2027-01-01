"""How the words of a returned document are set: bold, italics, a subscript and the like.

`import` takes a co-author's words from Word and no formatting, as Word's text is plain. So a
species name put in italics came back with nothing said of it, and where it was the only change,
the import said that nothing had come back. This reads how each word is set in the document that
was sent and in the one that came back, and gives the places where they differ. It writes
nothing: the author sets the words in the source.

Each side is read as Word shows it, tracked changes accepted: a mark put on with Track Changes off
counts as well. Words in a field (a citation of a reference manager's) are passed over, since a
citation is set as its style has it.
"""

from __future__ import annotations

import difflib
import itertools
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree as ET

from manuscript_guard.docxtext import (
    _SPACES,
    _UNSEEN,
    DocumentUnreadable,
    FieldReading,
    W,
    paragraphs_of,
)
from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part

BOLD, ITALIC, STRIKE, SMALL_CAPS = "bold", "italic", "strike", "small caps"
UNDERLINE, SUPERSCRIPT, SUBSCRIPT = "underline", "superscript", "subscript"
HIGHLIGHT = "highlight"

Marks = frozenset[str]
NONE: Marks = frozenset()

#: How the source writes each, in the order they open.
MARKDOWN = {
    HIGHLIGHT: ("[", "]{.mark}"),
    UNDERLINE: ("[", "]{.underline}"),
    SMALL_CAPS: ("[", "]{.smallcaps}"),
    STRIKE: ("~~", "~~"),
    BOLD: ("**", "**"),
    ITALIC: ("*", "*"),
    SUPERSCRIPT: ("^", "^"),
    SUBSCRIPT: ("~", "~"),
}

#: What a run's properties, or a character style's, set.
_TAGS = {
    W + "b": BOLD, W + "i": ITALIC, W + "strike": STRIKE, W + "smallCaps": SMALL_CAPS,
    W + "u": UNDERLINE, W + "highlight": HIGHLIGHT,
}  # fmt: skip
_OFF = frozenset({"0", "false", "off", "none"})
_RAISED = {"superscript": SUPERSCRIPT, "subscript": SUBSCRIPT}
#: A link is underlined as a link, whoever made it.
_LINKS = frozenset({"hyperlink", "followedhyperlink"})
#: A word, or one character of a script written without spaces between its words.
_WORD = re.compile(
    "[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
    "|[^\\s\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+"
)


@dataclass(frozen=True)
class Text:
    """A paragraph, each character with how it is set."""

    chars: tuple[tuple[str, Marks], ...]
    #: What it says, a citation that is a field read as the source writes it: by this a paragraph
    #: with no identifier is found, since its words pass such a citation over.
    said: str = ""

    @property
    def words(self) -> list[tuple[int, int]]:
        """Where each word begins and ends."""
        return [found.span() for found in _WORD.finditer("".join(char for char, _ in self.chars))]

    def reads(self, word: tuple[int, int]) -> str:
        return "".join(char for char, _marks in self.chars[slice(*word)])

    def marks(self, word: tuple[int, int]) -> list[Marks]:
        return [marks for _char, marks in self.chars[slice(*word)]]

    @property
    def plain(self) -> str:
        return " ".join(map(self.reads, self.words))


@dataclass(frozen=True)
class Difference:
    """Words that came back set otherwise, as the source would write them: how they were, None for
    new words, and how they are."""

    was: str | None
    now: str


@dataclass(frozen=True)
class Place:
    """One difference, and the paragraph it is in; None for one with no identifier."""

    paragraph: str | None
    was: str | None
    now: str


def markdown(chars: Sequence[tuple[str, Marks]]) -> str:
    """Those characters as the source would write them. A space between words that are not set
    alike is set as neither is, and so is one at either end: Markdown has no bold space."""
    settled: list[tuple[str, Marks]] = []
    for at, (char, marks) in enumerate(chars):
        if char.isspace():
            before = next((m for c, m in reversed(chars[:at]) if not c.isspace()), None)
            after = next((m for c, m in chars[at:] if not c.isspace()), None)
            marks = before if before is not None and before == after else NONE
        settled.append((char, marks))
    out = ""
    for marks, run in itertools.groupby(settled, key=lambda one: one[1]):
        words = "".join(char for char, _marks in run)
        if marks & {SUPERSCRIPT, SUBSCRIPT}:
            words = words.replace(" ", "\\ ")
        pairs = [pair for mark, pair in MARKDOWN.items() if mark in marks]
        opens, closes = "".join(a for a, _b in pairs), "".join(b for _a, b in reversed(pairs))
        out += f"{opens}{words}{closes}"
    return out


def differences(sent: Text, came: Text) -> list[Difference]:
    """The words of `came` that are set otherwise than in `sent`, each run of them once.

    New words count where they have a mark that the words they replace, or those on both sides
    of them, have not: words typed inside bold are bold, and the source has them so."""
    a, b = sent.words, came.words
    ours, theirs = [sent.reads(one) for one in a], [came.reads(one) for one in b]
    blocks = [("equal", 0, len(a), 0, len(b))]
    if ours != theirs:
        blocks = difflib.SequenceMatcher(a=ours, b=theirs, autojunk=False).get_opcodes()
    found = []
    for tag, a0, a1, b0, b1 in blocks:
        if tag == "equal":
            other = [n for n in range(b1 - b0) if sent.marks(a[a0 + n]) != came.marks(b[b0 + n])]
        else:
            there = _around(sent, a, a0, a1)
            other = [n for n in range(b1 - b0) if any(m - there for m in came.marks(b[b0 + n]))]
        for first, last in _runs(other):
            was = None
            if tag == "equal":
                was = markdown(sent.chars[a[a0 + first][0] : a[a0 + last][1]])
            now = markdown(came.chars[b[b0 + first][0] : b[b0 + last][1]])
            found.append(Difference(was, now))
    return found


def _around(sent: Text, words: Sequence[tuple[int, int]], first: int, last: int) -> Marks:
    """Any mark of the words replaced; where none are, the marks of the words on both sides."""
    if first < last:
        return NONE.union(*(m for word in words[first:last] for m in sent.marks(word)))
    if first == 0 or first == len(words):
        return NONE
    return sent.marks(words[first - 1])[-1] & sent.marks(words[first])[0]


def _runs(numbers: Iterable[int]) -> list[tuple[int, int]]:
    """Each run of numbers that follow one another, as its first and its last."""
    runs: list[tuple[int, int]] = []
    for number in numbers:
        if runs and runs[-1][1] == number - 1:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


def texts(document: Path, fields: FieldReading | None = None) -> list[tuple[tuple[str, ...], Text]]:
    """Each paragraph outside a table, with its identifiers, in order; `fields` reads a citation
    that is a field, as it does for the document's text. One whose paragraph mark was deleted is
    left out: what becomes of it is said as a join or a deletion."""
    try:
        with open_archive(document) as archive:
            styles = _styles(archive, document.name)
    except UnsafeDocument as exc:
        raise DocumentUnreadable(str(exc)) from exc
    return [
        (one.names, replace(_read(one.element, styles), said=" ".join(one.text.split())))
        for one in paragraphs_of(document, fields=fields)
        if not one.table and not one.runs_on and one.element is not None
    ]


def compared(
    sent: Sequence[tuple[tuple[str, ...], Text]],
    came: Sequence[tuple[tuple[str, ...], Text]],
    *,
    named: Callable[[str], str],
    known: Iterable[str],
) -> list[Place]:
    """Where the document that came back sets words otherwise than the one that was sent. A
    paragraph is found by its identifier, `named` giving the one it has now, where it is one of
    `known`; a heading or a list item, which has none, by its words."""
    vouched = set(known)
    ours = {names[0]: text for names, text in sent if names}
    loose = _by_words(sent)
    others = {words: texts for words, texts in _by_words(came).items()
              if len(texts) == len(loose.get(words, ()))}  # fmt: skip
    places = []
    for names, text in came:
        name = named(names[0]) if len(names) == 1 else None
        if name is not None:
            was = ours.get(name) if name in vouched else None
        else:
            was = loose[text.said].pop(0) if not names and text.said in others else None
        if was is not None:
            places += [Place(name, one.was, one.now) for one in differences(was, text)]
    return places


def _by_words(paragraphs: Iterable[tuple[tuple[str, ...], Text]]) -> dict[str, list[Text]]:
    """The paragraphs with no identifier, by what they say."""
    found: dict[str, list[Text]] = {}
    for names, text in paragraphs:
        if not names and text.said:
            found.setdefault(text.said, []).append(text)
    return found


def _read(element: ET.Element, styles: Mapping[str, Mapping[str, bool]]) -> Text:
    """The words of one paragraph, and how each is set."""
    chars: list[tuple[str, Marks]] = []
    fields = 0

    def walk(node: ET.Element, marks: Marks) -> None:
        nonlocal fields
        if node.tag in _UNSEEN or node.tag == W + "fldSimple":
            return
        if node.tag == W + "fldChar":
            fields += {"begin": 1, "end": -1}.get(node.get(W + "fldCharType", ""), 0)
            fields = max(fields, 0)
        elif node.tag == W + "r":
            marks = _marks(node.find(W + "rPr"), styles)
        elif not fields and node.tag == W + "t":
            chars.extend((char, marks) for char in node.text or "")
        elif node.tag in _SPACES:
            chars.append((" ", marks))
        elif node.tag == W + "noBreakHyphen":
            chars.append(("-", marks))
        for child in node:
            walk(child, marks)

    walk(element, NONE)
    return Text(tuple(chars))


def _marks(properties: ET.Element | None, styles: Mapping[str, Mapping[str, bool]]) -> Marks:
    """How a run is set: by its character style, and by its own properties over that."""
    if properties is None:
        return NONE
    style = properties.find(W + "rStyle")
    held = dict(styles.get(style.get(W + "val", ""), {})) if style is not None else {}
    held |= _set(properties)
    return frozenset(mark for mark, is_on in held.items() if is_on)


def _set(properties: ET.Element | None) -> dict[str, bool]:
    """Each mark that properties put on or take off."""
    held: dict[str, bool] = {}
    for node in properties if properties is not None else ():
        value = node.get(W + "val", "")
        if node.tag in _TAGS:
            held[_TAGS[node.tag]] = value not in _OFF
        elif node.tag == W + "vertAlign":
            held |= dict.fromkeys((SUPERSCRIPT, SUBSCRIPT), False)
            if value in _RAISED:
                held[_RAISED[value]] = True
    return held


def _styles(archive, what: str) -> dict[str, dict[str, bool]]:
    """What each character style puts on, with what the one it is based on does. Not a style's
    highlight: the annotated copy colours its numbers by styles of its own."""
    if "word/styles.xml" not in archive.namelist():
        return {}
    read: dict[str, tuple[str, str, dict[str, bool]]] = {}
    for style in read_part(archive, "word/styles.xml", what=f"{what}:styles").iter(W + "style"):
        if style.get(W + "type") != "character":
            continue
        name, based = style.find(W + "name"), style.find(W + "basedOn")
        own = _set(style.find(W + "rPr"))
        own.pop(HIGHLIGHT, None)
        read[style.get(W + "styleId", "")] = (
            (name.get(W + "val", "") if name is not None else "").replace(" ", "").lower(),
            based.get(W + "val", "") if based is not None else "",
            own,
        )

    def whole(style_id: str, seen: frozenset[str] = frozenset()) -> dict[str, bool]:
        if style_id not in read or style_id in seen:
            return {}
        name, based, own = read[style_id]
        return {} if name in _LINKS else {**whole(based, seen | {style_id}), **own}

    return {style_id: whole(style_id) for style_id in read}
