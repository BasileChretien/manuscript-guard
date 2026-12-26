"""What a manuscript file says, less what only its layout is.

Two versions of a file are compared to answer one question: does the paper print anything
else? A blank line added at the end, spaces at a line's end, other line ends, a line wrapped
at another word and a comment change the bytes and nothing a reader sees. A word, a letter,
a mark of emphasis, a heading, a paragraph moved, taken out or parted in two do.

So a file is read as a list of its pieces, in order: each paragraph, heading, list item or
table row as its words with one space between them, and each line of a listing as it stands.
Two versions print the same where the lists are equal. What it does not know is another way
to write the same thing, `_word_` for `*word*`: that reads as a change. Nor does it know the
two spaces that break a line inside a paragraph: those read as layout (Known gaps, "What a
claim that a file was revised is held to is the file's text and the copy of it").
"""

from __future__ import annotations

import json
import re

import yaml

from manuscript_guard.text.blocks import lines_going_on
from manuscript_guard.text.masking import (
    fenced_blocks,
    front_matter_end,
    html_comments,
)

#: Where a comment stood, until its line is read: a character no source holds.
_GONE = "\0"
#: Those that open a line, and the spaces after them: the line's text starts past them.
_COMMENTED = re.compile(rf"^([ \t]*)(?:{_GONE}[ \t]*)+")

#: A line that starts something of its own: a heading, a list item, a table's row, a div's
#: marker, a definition, a note, a rule, a line that is one HTML tag. A blank line above it is
#: layout, since the piece starts there with it and without it. In the middle of a paragraph
#: none but a definition starts anything (`blocks.lines_going_on`): "p" over "> 0.05".
_OPENS = re.compile(
    r"#{1,6}(?:\s|$)|[-+*]\s|\(?(?:\d+|#)[.)]\s|\||:::|>|:\s|\[[^\]]+\]:|"
    r"(?:[-=*_]\s*){3,}$|</?[A-Za-z][^>]*>$"
)
#: Of those, the ones that end on their line, so that the next line starts a piece as well.
_CLOSED = re.compile(r"#{1,6}(?:\s|$)|\||:::|(?:[-=*_]\s*){3,}$|</?[A-Za-z][^>]*>$")
_RULE = re.compile(r"(?:[-=*_]\s*){3,}$")
_DEFINES = re.compile(r":\s")
#: A note's own line. What stands under it without a blank line goes on its paragraph, which
#: `lines_going_on` does not look into.
_NOTE = re.compile(r"\[\^[^\]]+\]:")
#: A table's rule: how many dashes draw it is layout.
_DASHES = re.compile(r"-{2,}")
_CELL_EDGE = re.compile(r"\s*(?<!\\)\|\s*")

#: A LaTeX command, or a sign escaped, and whether it is one that stands apart from the text
#: round it: such a command and its arguments are a piece of their own wherever they stand.
_TEX_COMMAND = re.compile(
    r"\\(?:(?P<apart>(?:begin|end|part|chapter|(?:sub)*section|(?:sub)?paragraph|item|caption|"
    r"label|title|author|date|maketitle|input|include|documentclass|usepackage|newcommand|"
    r"renewcommand|bibliography|bibliographystyle|printbibliography|appendix|centering|"
    r"includegraphics|clearpage|newpage|mg)(?![A-Za-z@])\*?)|[A-Za-z@]+|.)"
)
#: A brace or a bracket, or a sign escaped, which is neither.
_TEX_BRACE = re.compile(r"\\.|[{}\[\]]")
#: A comment's sign with nothing after it, as the reader leaves a comment (`sent_copy`): not
#: `\\%`, the printed sign, and `\\\\%`, a line break before a comment.
_TEX_COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%[ \t]*$")


def prints_the_same(one: str, other: str, *, latex: bool = False) -> bool:
    """Whether two versions of a manuscript file print the same, layout and comments aside.
    A LaTeX file is given with each comment cut down to its `%`."""
    pieces = _latex_pieces if latex else _markdown_pieces
    return pieces(_plain(one)) == pieces(_plain(other))


def _plain(text: str) -> str:
    """With one kind of line end, and without the mark of UTF-8 in front."""
    return text.removeprefix("\N{ZERO WIDTH NO-BREAK SPACE}").replace("\r\n", "\n").replace(
        "\r", "\n")  # fmt: skip


def _markdown_pieces(text: str) -> list[str]:
    head = front_matter_end(text)
    # Without its comments first: a fence in a comment opens no listing.
    text = text[:head] + _uncommented(text, head)
    going_on = lines_going_on(text)
    pieces = _settings(text[:head])
    at = head
    for fence in fenced_blocks(text):
        if fence.start < head:
            continue
        pieces += _prose(text, at, fence.start, going_on)
        # A listing prints its lines as they are typed, a blank one too.
        pieces += [f"\n{line.rstrip()}" for line in text[fence.start : fence.end].splitlines()]
        at = fence.end
    return pieces + _prose(text, at, len(text), going_on)


def _settings(head: str) -> list[str]:
    """The front matter as what it sets: its comments, its order and its quotation marks are
    layout. One YAML cannot read is its words."""
    if not head.strip():
        return []
    try:
        documents = [one for one in yaml.safe_load_all(head) if one is not None]
        return [json.dumps(documents, sort_keys=True, ensure_ascii=False, default=str)]
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return [" ".join(head.split())]


def _uncommented(text: str, start: int) -> str:
    """The text from `start` on without its comments, and without each line that held one and
    nothing else, which parts no paragraph."""
    out, at = [], start
    for low, high in html_comments(text):
        if low < at:
            continue
        out += [text[at:low], _GONE]
        at = high
    lines = []
    for line in ("".join(out) + text[at:]).split("\n"):
        bare = _COMMENTED.sub(r"\1", line).replace(_GONE, "")
        if bare.strip() or _GONE not in line:
            lines.append(bare)
    return "\n".join(lines)


def _prose(text: str, start: int, end: int, going_on: frozenset[int]) -> list[str]:
    """The pieces of a stretch with no listing in it, `going_on` where each line of the text
    starts that goes on the one above."""
    lines, at = [], start
    for line in text[start:end].split("\n"):
        words = " ".join(line.split())
        lines.append((words, at in going_on and not _DEFINES.match(words)))
        at += len(line) + 1
    return _pieces(lines)


def _pieces(lines: list[tuple[str, bool]]) -> list[str]:
    """The lines joined into pieces. A line starts one after a blank line, where it opens
    something, and where the line before ended something; one that goes on the text above, or
    opens nothing, is joined to the last after a space."""
    pieces: list[str] = []
    fresh = True
    for line, goes_on in lines:
        if not line:
            fresh = True
            continue
        goes_on = goes_on or (not fresh and _goes_on_a_note(pieces[-1], line))
        if fresh or not (goes_on or not _OPENS.match(line)):
            pieces.append(line if goes_on else _row(line))
        else:
            pieces[-1] += " " + line
        fresh = not goes_on and _CLOSED.match(line) is not None
    return pieces


def _goes_on_a_note(piece: str, line: str) -> bool:
    return bool(_NOTE.match(piece)) and not (_NOTE.match(line) or _DEFINES.match(line))


def _row(line: str) -> str:
    """A table's row with its cells' padding and its rule's length taken out, and a rule or
    a title's underline at one length."""
    if _RULE.match(line):
        return line[0] * 3
    if not line.startswith("|"):
        return line
    return _DASHES.sub("-", _CELL_EDGE.sub("|", line))


def _latex_pieces(text: str) -> list[str]:
    paragraphs: list[str] = []
    fresh, joined = True, " "
    for line in text.split("\n"):
        cut = _TEX_COMMENT.sub(r"\1", line)
        # TeX passes over a line that is a comment, and joins the line after a comment to
        # what stands before it.
        if cut != line and not cut.strip():
            continue
        words = " ".join(cut.split())
        if not words:
            fresh = True
            continue
        if fresh:
            paragraphs.append(words)
        else:
            paragraphs[-1] += joined + words
        fresh, joined = False, "" if cut != line and not cut[-1:].isspace() else " "
    return [piece for paragraph in paragraphs for piece in _tex_parts(paragraph)]


def _tex_parts(paragraph: str) -> list[str]:
    """A LaTeX paragraph cut round each command that stands apart, its arguments with it, so
    that a line may end before it, after it or in an argument."""
    closes = _closers(paragraph)
    parts, at = [], 0
    for command in _TEX_COMMAND.finditer(paragraph):
        if command["apart"] is None or command.start() < at:  # or in the last one's argument
            continue
        end = command.end()
        while end in closes:
            end = closes[end] + 1
        parts += [paragraph[at : command.start()], paragraph[command.start() : end]]
        at = end
    return [part.strip() for part in (*parts, paragraph[at:]) if part.strip()]


def _closers(text: str) -> dict[int, int]:
    """Where each brace and bracket of LaTeX that opens closes, in one pass: a bracket at the
    first that closes one outside any brace opened since, as LaTeX reads an argument."""
    found: dict[int, int] = {}
    braces: list[int] = []
    brackets: list[list[int]] = [[]]
    for sign in _TEX_BRACE.finditer(text):
        at = sign.start()
        if sign[0] == "{":
            braces.append(at)
            brackets.append([])
        elif sign[0] == "}" and braces:
            found[braces.pop()] = at
            brackets.pop()
        elif sign[0] == "[":
            brackets[-1].append(at)
        elif sign[0] == "]":
            found |= dict.fromkeys(brackets[-1], at)
            brackets[-1] = []
    return found
