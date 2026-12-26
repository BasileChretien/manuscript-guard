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

from manuscript_guard.text.masking import (
    fenced_blocks,
    front_matter_end,
    html_comments,
)

#: Where a comment stood, until its line is read: a character no source holds.
_GONE = "\0"

#: A line that starts something of its own wherever it stands: a heading, a list item, a
#: table's row, a div's marker, a definition, a note, a rule, a line that is one HTML tag. A
#: blank line above it is layout, since the piece starts there with it and without it.
_OPENS = re.compile(
    r"#{1,6}(?:\s|$)|[-+*]\s|\(?(?:\d+|#)[.)]\s|\||:::|>|:\s|\[[^\]]+\]:|"
    r"(?:[-=*_]\s*){3,}$|</?[A-Za-z][^>]*>$"
)
#: Of those, the ones that end on their line, so that the next line starts a piece as well.
_CLOSED = re.compile(r"#{1,6}(?:\s|$)|\||:::|(?:[-=*_]\s*){3,}$|</?[A-Za-z][^>]*>$")
_RULE = re.compile(r"(?:[-=*_]\s*){3,}$")
#: A table's rule: how many dashes draw it is layout.
_DASHES = re.compile(r"-{2,}")
_CELL_EDGE = re.compile(r"\s*(?<!\\)\|\s*")

#: LaTeX's commands that start something of their own at a line's start.
_TEX_OPENS = re.compile(
    r"\\(?:begin|end|part|chapter|(?:sub)*section|(?:sub)?paragraph|item|caption|label|title|"
    r"author|date|maketitle|input|include|documentclass|usepackage|newcommand|renewcommand|"
    r"bibliography|bibliographystyle|printbibliography|appendix|centering|includegraphics|"
    r"clearpage|newpage|mg)(?![A-Za-z@])"
)
#: And a line that is such a command and its arguments alone.
_TEX_CLOSED = re.compile(_TEX_OPENS.pattern + r"\*?(?:\[[^\]]*\])*(?:\{.*\})*\s*$")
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
    fences = fenced_blocks(text)
    comments = html_comments(text, fences)
    pieces = _settings(text[:head])
    at = head
    for fence in fences:
        if fence.start < head:
            continue
        pieces += _prose(_without(text, comments, at, fence.start))
        # A listing prints its lines as they are typed, a blank one too.
        pieces += [f"\n{line.rstrip()}" for line in text[fence.start : fence.end].splitlines()]
        at = fence.end
    return pieces + _prose(_without(text, comments, at, len(text)))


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


def _without(text: str, comments: list[tuple[int, int]], start: int, end: int) -> str:
    """The stretch with a mark where each comment stood."""
    out, at = [], start
    for low, high in comments:
        if low < at or low >= end:
            continue
        out += [text[at:low], _GONE]
        at = min(high, end)
    return "".join(out) + text[at:end]


def _prose(text: str) -> list[str]:
    lines = []
    for line in text.split("\n"):
        bare = line.replace(_GONE, "")
        # A line that held a comment and nothing else is not there, and parts no paragraph.
        if bare.strip() or _GONE not in line:
            lines.append((bare.strip(), False))
    return _pieces([(_row(line), glued) for line, glued in lines], _OPENS, _CLOSED)


def _row(line: str) -> str:
    """A table's row with its cells' padding and its rule's length taken out, and a rule or
    a title's underline at one length."""
    if _RULE.match(line):
        return line[0] * 3
    if not line.startswith("|"):
        return line
    return _DASHES.sub("-", _CELL_EDGE.sub("|", line))


def _latex_pieces(text: str) -> list[str]:
    lines = []
    for line in text.split("\n"):
        cut = _TEX_COMMENT.sub(r"\1", line)
        # TeX passes over a line that is a comment, and joins the line after a comment to
        # what stands before it.
        if cut != line and not cut.strip():
            continue
        glued = cut != line and not cut[-1:].isspace()
        lines.append((cut.strip(), glued))
    return _pieces(lines, _TEX_OPENS, _TEX_CLOSED)


def _pieces(
    lines: list[tuple[str, bool]], opens: re.Pattern[str], closed: re.Pattern[str]
) -> list[str]:
    """The lines joined into pieces. A line starts one where it opens something, where the
    line before ended something, and after a blank line; otherwise it goes on with the last,
    after a space, or straight after it where that line is `glued` to the next."""
    pieces: list[str] = []
    fresh, joined = True, " "
    for line, glued in lines:
        if not line:
            fresh = True
            continue
        words = " ".join(line.split())
        if fresh or opens.match(line):
            pieces.append(words)
        else:
            pieces[-1] += joined + words
        fresh, joined = closed.match(line) is not None, "" if glued else " "
    return pieces
