"""Pandoc attribute blocks at the end of a heading, `# References {-}` or
`## Results {#sec-results}`, which pandoc reads and does not print; and pandoc's spans,
`[References]{.underline}`, whose brackets and block it does not print either.

Shared by the heading walk in `text/blocks.py`, which titles every heading without its
block, and the audit, which reads a heading line the same way.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# The spaces pandoc's `isSpace` takes, which is Haskell's: space, tab, the line breaks, form
# feed, vertical tab, the no-break space and the other space separators (category Zs). Not
# `\s`, which also takes U+0085, U+2028, U+2029 and U+001C to U+001F: a quoted value opening
# with one of those is a value to pandoc, and refusing it kept `{title="<U+0085>x y"}` in a
# Results title.
_PANDOC_SPACE = (
    r" \t\n\r\f\v\xa0\N{OGHAM SPACE MARK}\N{EN QUAD}-\N{HAIR SPACE}"
    r"\N{NARROW NO-BREAK SPACE}\N{MEDIUM MATHEMATICAL SPACE}\N{IDEOGRAPHIC SPACE}"
)

# One item of a pandoc attribute block, as pandoc 3 reads it: `#id`, `.class`, `key=value`
# or `-`, which pandoc reads as `.unnumbered`. A class or a key opens with a letter, which
# `strip_attributes` checks, since `[^\W\d_]` also takes `²` and `Ⅷ`. A value is quoted,
# and then may not open with one of pandoc's spaces (`title=" Works"` is not one, and pandoc
# prints the braces), or runs to a space, a tab, a line break or the closing brace. Only
# those: `\s` would also end it at a no-break space, a thin space or a form feed, which
# pandoc reads as part of the value, so a heading whose `lang=fr` and `FR` were joined by a
# no-break space kept its block.
#
# A value may hold backslash escapes, `title="the \"main\" one"` or `note=a\}b`, and an
# escaped `}` ends nothing: `{k=a\}` is not a block, and pandoc prints it. Each escape is one
# backslash and the character after it, and every other character is one of the rest, so a
# value can be read only one way. Items need no space between them: `{#a.b}` is one
# identifier and `{#a#b}` two, because pandoc takes the longest item it can at each point
# and never goes back. `strip_attributes` does the same, one item at a time. With the items
# under one quantifier in a single pattern, a run such as `#a.b.c` could be divided between
# items in more ways than it has characters, and a block that failed at its last character
# would try every one of them.
_ATTRIBUTE_ITEM = re.compile(
    r"#[\w:.-]+"
    r"|\.(?P<lead>[^\W\d_])[\w:.-]*"
    r"|(?P<key>[^\W\d_])[\w:.-]*="
    r"(?:\"(?![" + _PANDOC_SPACE + r"])(?:[^\"\\]|\\.)*\""
    r"|'(?![" + _PANDOC_SPACE + r"])(?:[^'\\]|\\.)*'"
    r"|(?:[^ \t\n\r}\\]|\\.)*)"
    r"|-"
)


def _escaped(text: str, index: int) -> tuple[bool, int]:
    """Whether the character at `index` is escaped, and where the backslashes before it
    start. An odd run escapes it: `\\{` is a brace, `\\\\{` a backslash and then a brace."""
    start = index
    while start > 0 and text[start - 1] == "\\":
        start -= 1
    return (index - start) % 2 == 1, start


def strip_attributes(text: str) -> str:
    """`text` without the pandoc attribute block it ends with, if it ends with one.

    `# References {-}` prints as "References", unnumbered, and `## Results {#sec-results}`
    as "Results". Kept in the title, the block made it another word: `is_methods` matches a
    title whole, so `Results {#sec-results}` was not Results, and a subsection under it named
    like a Methods one made a reported `p < 0.001` the alpha chosen in advance.

    Only what pandoc reads as attributes goes. "Results {and more}" and "Results \\{-}"
    print as they stand, and so does every block but the last. The block opens at the last
    brace no backslash escapes, and `{k=a\\{b}` is one block. Nothing else in the title
    changes: `# **Results**` keeps its asterisks. `text` comes back unchanged when nothing
    goes, so a caller can tell.

    Only spaces and tabs may follow the block, and only they are taken off what precedes it.
    `rstrip()` takes every Unicode space, and `# References {-}` with a no-break space after
    it, which pandoc prints braces and all, lost its block.

    A block straight after a closing bracket is a span's, `# [References]{.underline}`,
    which is how pandoc writes a Word heading that is also underlined: pandoc prints
    "References", underlined, and the heading keeps its block. Taken off, the title was
    "[References]", which no reader knew for the reference list (`without_spans`).
    """
    found = _block(text)
    return text if found is None else found[0]


def _spaced(text: str, at: int, end: int) -> int:
    """Past pandoc's `spnl` at `at`, before `end`: spaces and tabs, and one line break with
    those after it, unless the line after it is blank."""
    while at < end and text[at] in " \t":
        at += 1
    if at < end and text[at] == "\n":
        after = at + 1
        while after < end and text[after] in " \t":
            after += 1
        if after < end and text[after] != "\n":
            return after
    return at


def attributes_end(text: str, start: int, end: int) -> int | None:
    """Where the attribute block that opens at `start` ends, as pandoc's `attributes` reads
    one before `end`: a brace, items each as `strip_attributes` reads one, with spaces and
    a line break round them, and the closing brace; None where pandoc reads none there, as
    in `{1,2}` or `{not attrs}`, which it prints."""
    if not text.startswith("{", start):
        return None
    position = _spaced(text, start + 1, end)
    while position < end:
        if text[position] == "}":
            return position + 1
        item = _ATTRIBUTE_ITEM.match(text, position, end)
        if item is None:
            return None
        letter = item.group("lead") or item.group("key")
        if letter and not letter.isalpha():
            return None
        position = _spaced(text, item.end(), end)
    return None


def heading_identifier(text: str) -> str | None:
    """The identifier the attribute block a heading ends with gives it: `sampling` of
    `## Study sample {#sampling}` and of `## Study sample {.unnumbered #sampling}`. The block
    is read as `strip_attributes` reads it, so a block pandoc prints, a span's or one that
    holds an item pandoc refuses, gives none; so does a block with no `#` item. Of two, the
    first."""
    found = _block(text)
    if found is None:
        return None
    return next((item[1:] for item in found[1] if item.startswith("#")), None)


def _block(text: str) -> tuple[str, tuple[str, ...]] | None:
    """What `text` holds before the attribute block it ends with, and the block's items, or
    None where it ends with no block pandoc reads (`strip_attributes` says which)."""
    body = text.rstrip(" \t")
    if not body.endswith("}"):
        return None
    opening = len(body)
    while True:
        opening = body.rfind("{", 0, opening)
        if opening < 0:
            return None
        escaped, before = _escaped(body, opening)
        if not escaped:
            break
        opening = before
    if opening and body[opening - 1] == "]" and not _escaped(body, opening - 1)[0]:
        return None
    inner, position, items = body[opening + 1 : -1], 0, []
    while True:
        while position < len(inner) and inner[position] in " \t":
            position += 1
        if position == len(inner):
            return body[:opening].rstrip(" \t"), tuple(items)
        item = _ATTRIBUTE_ITEM.match(inner, position)
        if item is None:
            return None
        letter = item.group("lead") or item.group("key")
        if letter and not letter.isalpha():
            return None
        items.append(item.group(0))
        position = item.end()


#: A pandoc span with no bracket inside it: `[References]{.underline}`. Neither bracket is
#: escaped; `\[References\]{.underline}` prints as it stands. The block holds no brace and
#: no line break, and `strip_attributes` says whether it is one.
_SPAN = re.compile(r"(?<!\\)\[(?P<words>[^\[\]\n]*)(?<!\\)\](?P<block>\{[^{}\n]*\})")
#: How deep spans are taken off: pandoc writes one for each of underline, small capitals,
#: highlighting and a Word character style, `**[[References]{.smallcaps}]{.underline}**`.
_NESTED = 4


def without_spans(text: str) -> str:
    """`text` with each pandoc span in it written as its words, as pandoc prints it.

    Pandoc writes an underlined Word title as `**[References]{.underline}**`, a highlighted
    one as `[...]{.mark}`, one in small capitals as `[...]{.smallcaps}`. Read with the
    brackets, none was a title: a paper whose headings were underlined had its reference
    list read as prose by G14, and its Results, Methods and statements went unread by every
    gate that knows a section by its name. A bracket followed by something other than an
    attribute block is text, `[References]{see below}` and a link included. Spans are taken
    off from the innermost out, `_NESTED` deep, and each pass is one scan of `text`."""
    for _depth in range(_NESTED):
        if "]{" not in text:
            return text
        written = _SPAN.sub(_words_of, text)
        if written == text:
            return text
        text = written
    return text


def _words_of(span: re.Match[str]) -> str:
    """A span's words where its block is an attribute block, else the span as it stands."""
    return span.group("words") if _is_a_span(span) else span.group(0)


def _is_a_span(span: re.Match[str]) -> bool:
    """Whether the block after the bracket `span` found is an attribute block pandoc reads."""
    return strip_attributes(f"x{span.group('block')}") == "x"


#: What stands in for a span's or a link's markup once it is read, so that the span round
#: it is found on the next pass: no bracket, brace or line break.
_READ = "\x00"


def span_markup(text: str, links: Iterable[tuple[int, int]] = ()) -> list[tuple[int, int, int]]:
    """Where each pandoc span in `text` stands, as `without_spans` reads one: its opening
    bracket, its closing one, and the end of its attribute block, none of which pandoc
    prints (Basile, 2026-11-28, "Span defines nothing", for G14). Nested spans each, the
    innermost first and `_NESTED` deep; and a span round a link, `[[HR](https://...)]{.mark}`,
    where the brackets round each link's text in `links`, where it stands with them, are read
    as none."""
    if "]{" not in text:
        return []
    chars = list(text)
    for start, end in links:
        chars[start] = chars[end - 1] = _READ
    working = "".join(chars)
    found: list[tuple[int, int, int]] = []
    for _depth in range(_NESTED):
        spans = [span for span in _SPAN.finditer(working) if _is_a_span(span)]
        if not spans:
            break
        chars = list(working)
        for span in spans:
            block = span.start("block")
            found.append((span.start(), block - 1, span.end()))
            chars[span.start()] = _READ
            chars[block - 1 : span.end()] = _READ * (span.end() - block + 1)
        working = "".join(chars)
    return sorted(found)


__all__ = ["span_markup", "strip_attributes", "without_spans"]
