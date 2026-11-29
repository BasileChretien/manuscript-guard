"""Link definitions, `[label]: target "title"`, read as pandoc 3.9's Markdown reader reads
them (`referenceKey`, Text.Pandoc.Readers.Markdown), which prints nothing of one.

A definition opens a block: under a blank line, another definition, or, for one in a list
item, a line of another item; at the margin, in a quotation, or after a list item's marker.
A label is taken as it is typed, but for one that holds a `@`: a citation's bracket before
a colon, `[@key]:`, is printed, and which labels pandoc's inline reader takes for one is not
modelled. Such a line is found at the margin or in a quotation, and alone, as it was before
(round 4 of the review), and `inline.hidden_definitions` hides none, nor any after it in its
paragraph. A definition's target is an address in angle brackets or pieces up to a title, on
its line or the next; its title is in quotation marks or round brackets, on the target's
line or the next, and may run over line breaks; attributes may follow, and then nothing but
the line's end. Where anything else follows, a comment too, pandoc prints the whole as a
paragraph's text.

The titles, the addresses in angle brackets and the brackets a target stops at are read
once for each paragraph, from its end back (`_Paragraph`), so that a line of many pieces
that each open one, `"a "a "a`, is read in time linear in its length: from each place, what
the reading from there gives is known from what the reading from a later place gave.
"""

from __future__ import annotations

import bisect
import re

from manuscript_guard.text.attributes import attributes_end

# The quotation marks that open a line, at the margin or in a quotation, which pandoc reads
# only where a block may start. Their pattern is `(?:[ ]{0,3}>(?:[ ]{0,4}>)*[ ]?)?`, but that
# pattern is not what reads them. Two earlier ways of reading them were slow on a line of `> `:
# - with a space of its own after each mark, a line that was no definition was read every way;
# - as written above, the pattern kept a position for each mark. The number of steps was
#   linear, but each mark cost more once the positions outgrew the cache, and by how much
#   depended on the machine.
# `_marks_end` reads the run of spaces and `>` in one piece and keeps nothing for each mark.
_MARK_RUN = re.compile(r"[ >]*")
#: A definition's label: its bracket, not a footnote's, and what is in it, a backslash and
#: the character after it read as one, so that `\]` closes no label.
_DEFINED = re.compile(r"[ ]{0,3}\[(?!\^)((?:[^\[\]\n\\]|\\[^\n])+)\]:")
_TOO_FAR = " " * 5
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


def _marks_end(text: str, start: int = 0) -> int:
    """Where the quotation marks that open the line at `start` end: `start` where there
    are none. A mark stands at most three spaces from the margin and four from the mark
    before it, and the last one takes one space after it."""
    run = text[start : _MARK_RUN.match(text, start).end()]
    apart = run.find(_TOO_FAR)
    if apart != -1:
        run = run[:apart]
    last = run.rfind(">")
    if last == -1 or len(run) - len(run.lstrip(" ")) > 3:
        return start
    end = start + last + 1
    return end + 1 if text.startswith(" ", end) else end


#: A roman numeral as pandoc's `romanNumeral` reads one, in small letters, and in capitals
#: two letters at the least: a single capital is a letter's marker.
_ROMAN = r"(?=[ivxlcdm])m*(?:cm)?d?(?:cd)?c*(?:xc)?l?(?:xl)?x*(?:ix)?v?(?:iv)?i*"
_ROMAN_CAPITALS = r"(?=[IVXLCDM]{2})" + _ROMAN[len("(?=[ivxlcdm])") :].upper()
#: What numbers an ordered item, as pandoc's fancy and example lists read one: digits, `#`,
#: an example's `@` and its label, a roman numeral, or a letter.
_ORDINAL = rf"(?:\d+|\#|@[\w-]*|{_ROMAN}|{_ROMAN_CAPITALS}|[a-zA-Z])"


def _item_mark(bracketed: bool = True) -> re.Pattern[str]:
    """A list item's marker, as pandoc's Markdown reads one: a bullet; an ordinal with a
    stop, a bracket after it or, where `bracketed`, brackets round it; a single capital
    with a stop only before two spaces or a tab, so "B. Russell" is a paragraph's. Then one
    to four spaces or a tab: five spaces make the item's text a listing."""
    round_it = rf"|\({_ORDINAL}\)" if bracketed else ""
    stopped = rf"(?:\d+|\#|@[\w-]*|{_ROMAN}|{_ROMAN_CAPITALS}|[a-z])\."
    return re.compile(
        rf"[ ]{{0,3}}(?:[-*+]|{_ORDINAL}\){round_it}|{stopped}|[A-Z]\.(?=[ ]{{2}}|\t))"
        r"(?:[ ]{1,4}|\t)(?=\S)"
    )


_ITEM_MARK = _item_mark()


def _opener_end(line: str) -> tuple[int, int, bool]:
    """Where the quotation marks and list items' markers that open `line` end, in any order,
    `> - [ROR]` or `- > [ROR]`; how many quotation marks there are; and whether a marker
    is among them."""
    at, marks, item = 0, 0, False
    while True:
        end = _marks_end(line, at)
        marks += line.count(">", at, end)
        found = _ITEM_MARK.match(line, end)
        if found is None:
            return end, marks, item
        at, item = found.end(), True


def _defined(line: str) -> re.Match[str] | None:
    """The link definition `line` opens, its label in group 1, or None. The label's
    bracket follows the marks: after fewer of them there is another mark, and no bracket."""
    return _DEFINED.match(line, _opener_end(line)[0])


# ------------------------------------------------------------------------ the reading

#: Whether a quotation mark before a letter or a digit inside a title opens a title of its
#: own, as pandoc's `nestedChunk` reads one.
_NESTED_QUOTES = True


def _escapes(text: str, at: int) -> bool:
    """Whether the backslash at `at` escapes the character after it, as pandoc's
    `escapedChar'` reads one: any character but a letter, a digit or a line break."""
    after = text[at + 1 : at + 2]
    return after not in ("", "\n") and not after.isalnum()


class _Paragraph:
    """What pandoc's readers of a title, of an address in angle brackets and of a bracket
    read from each place of one paragraph, `text[start:end]`, `end` being where it stops,
    a line break before a blank line or the text's end, which none of them reads past.

    Each is read from the end back. A title in quotation marks from a place is the end of
    the first mark there or after it that closes one, a mark before no letter or digit;
    a mark before one opens a title inside, and the reading goes on from where that ends,
    or fails where that fails. The round brackets are read the same way, and so are the
    square ones and the angle bracket's close."""

    def __init__(self, text: str, start: int, end: int) -> None:
        self.start, self.end = start, end
        size = end - start + 1
        reads: dict[str, list[int | None]] = {kind: [None] * (size + 1) for kind in "\"'([<"}
        for at in range(end - 1, start - 1, -1):
            char, after = text[at], text[at + 1 : at + 2]
            here, step = at - start, (2 if char == "\\" and _escapes(text, at) else 1)
            for kind, read in reads.items():
                read[here] = self._read(text, at, char, after, kind, read, step)
        self.reads = reads

    def _read(self, text: str, at: int, char: str, after: str, kind: str,
              read: list[int | None], step: int) -> int | None:  # fmt: skip
        close = {"(": ")", "[": "]", "<": ">"}.get(kind, kind)
        if char == close and (kind not in "\"'" or not after.isalnum()):
            return at + 1
        if char == kind and kind != "<" and (kind in "([" or _NESTED_QUOTES):
            inner = read[at + 1 - self.start]
            return None if inner is None else read[inner - self.start]
        return read[at + step - self.start] if at + step <= self.end else None

    def after(self, kind: str, at: int) -> int | None:
        """Where what opens at `at`, a mark or a bracket of `kind`, closes, or None."""
        return self.reads[kind][at + 1 - self.start]


class _Reader:
    """One text, its quotation marks made spaces or not, as its definitions are read."""

    def __init__(self, text: str) -> None:
        self.text = text.replace("\r", " ")
        ends = [at for at, char in enumerate(self.text) if char == "\n" and self._ends(at)]
        self.ends = [*ends, len(self.text)]
        self.paragraphs: dict[int, _Paragraph] = {}

    def _ends(self, at: int) -> bool:
        """Whether the line break at `at` ends a paragraph: the line after it is blank."""
        after = at + 1
        while after < len(self.text) and self.text[after] in " \t":
            after += 1
        return after >= len(self.text) or self.text[after] == "\n"

    def _paragraph(self, at: int) -> _Paragraph:
        index = bisect.bisect_left(self.ends, at)
        end = self.ends[index]
        if end not in self.paragraphs:
            self.paragraphs[end] = _Paragraph(self.text, at, end)
        return self.paragraphs[end]

    def _closes(self, kind: str, at: int) -> int | None:
        paragraph = self._paragraph(at)
        if at < paragraph.start:
            paragraph = self.paragraphs[paragraph.end] = _Paragraph(self.text, at, paragraph.end)
        return paragraph.after(kind, at)

    def _title(self, at: int) -> int | None:
        """Where a title that opens at `at` ends, as `referenceTitle` reads one, or None."""
        char = self.text[at : at + 1]
        if char in ('"', "'"):
            after = self.text[at + 1 : at + 2]
            return None if after.isspace() else self._closes(char, at)
        return self._closes("(", at) if char == "(" else None

    def _spaces(self, at: int) -> int:
        while at < len(self.text) and self.text[at] in " \t":
            at += 1
        return at

    def end(self, at: int) -> int | None:
        """Where the definition whose label ends at `at`, after its colon, ends: the line
        break after its last line; None where pandoc prints it as text."""
        text = self.text
        at = _target_start(text, at)
        if text.startswith("[", at):
            return None
        angled = self._closes("<", at) if text.startswith("<", at) else None
        at = angled if angled is not None else self._pieces(at)
        title = self._title(_title_start(text, at))
        at = title if title is not None else at
        spaced = _next_line(text, at)
        attributes = attributes_end(text, spaced, self._paragraph(spaced).end)
        at = attributes if attributes is not None else at
        return _line_end(text, at)

    def _pieces(self, at: int) -> int:
        """Past the pieces of a target with no angle brackets: runs of what is no space,
        up to a title, attributes or a bracket (`sourceURL`)."""
        text = self.text
        while True:
            start = self._spaces(at)
            if start >= len(text) or text[start].isspace():
                return at
            if self._title(start) is not None or (
                attributes_end(text, start, self._paragraph(start).end) is not None
            ) or (text.startswith("[", start) and not text.startswith("[^", start)
                  and self._closes("[", start) is not None):  # fmt: skip
                return at
            while start < len(text) and not text[start].isspace():
                start += 2 if text[start] == "\\" and _escapes(text, start) else 1
            at = start


def _across(text: str, at: int) -> int:
    """Past spaces at `at`, a line break and the spaces after it."""
    while at < len(text) and text[at] in " \t":
        at += 1
    if text.startswith("\n", at):
        at += 1
        while at < len(text) and text[at] in " \t":
            at += 1
    return at


def _target_start(text: str, at: int) -> int:
    """Where a definition's target starts, after its colon: on its line or the next."""
    return _across(text, at)


def _title_start(text: str, at: int) -> int:
    """Where `referenceTitle` looks for a title after a target: on its line or the next."""
    return _across(text, at)


def _next_line(text: str, at: int) -> int:
    """Past `spnl` at `at`: spaces, and a line break and spaces unless a blank line is
    next."""
    while at < len(text) and text[at] in " \t":
        at += 1
    if text.startswith("\n", at):
        after = at + 1
        while after < len(text) and text[after] in " \t":
            after += 1
        if after < len(text) and text[after] != "\n":
            return after
    return at


def _line_end(text: str, at: int) -> int | None:
    """The line break that ends a definition at `at`, past spaces (`blanklines`); None
    where anything else follows."""
    while at < len(text) and text[at] in " \t":
        at += 1
    return at if at >= len(text) or text[at] == "\n" else None


def _commented(comments: list[tuple[int, int]], offsets: list[int]) -> set[int]:
    """The lines one of `comments` stands on, whole or in part, `offsets` being where the
    lines start. One with nothing else on it opens no block for G14: under a paragraph's line
    pandoc reads the comment in the paragraph, which goes on under it (round 4 of the
    review). Under a heading it opens one, and the definition under it is read."""
    return {
        index
        for start, end in comments
        for index in range(bisect.bisect_right(offsets, start) - 1,
                           bisect.bisect_right(offsets, end - 1))
    }  # fmt: skip


def _under_torn(text: str, comments: list[tuple[int, int]], offsets: list[int]) -> set[int]:
    """The lines straight under one of `comments` that opens after anything else on its
    line and runs over a blank line. What pandoc ends there depends on what that is, a
    definition or a list item's text, so no line there opens a block for G14."""
    return {
        bisect.bisect_right(offsets, end - 1)
        for start, end in comments
        if _BLANK_LINE.search(text, start, end)
        and text[offsets[bisect.bisect_right(offsets, start) - 1] : start].strip()
    }


def _depths(
    text: str, comments: list[tuple[int, int]], offsets: list[int]
) -> dict[int, tuple[int | None, bool]]:
    """How deep in quotation marks each comment of `text` stands, by the line it opens on,
    None where it is indented or its lines are not all as deep, and whether it runs over
    several lines. A quotation or a list may end inside a comment that does not keep to
    its depth, and pandoc prints the rest of it (round 8 of the review): no block opens
    under such a one for G14, up to a blank line, nor under a long one in a list."""
    found: dict[int, tuple[int | None, bool]] = {}
    for start, end in comments:
        first = bisect.bisect_right(offsets, start) - 1
        last = bisect.bisect_right(offsets, end - 1)
        long = last - first > 1
        if first in found and not long:
            continue
        ends = [(offsets[index], _marks_end(text, offsets[index]))
                for index in range(first, last)]  # fmt: skip
        deep = {text.count(">", *marks) for marks in ends}
        indented = first not in found and text[ends[0][1] : start].isspace()
        depth = None if indented or len(deep) > 1 else deep.pop()
        found[first] = (depth if found.get(first, (depth,))[0] == depth else None, long)
    return found


def _kept(depth: int | None, within: int, quoted: int, starts: bool) -> bool:
    """Whether a comment `depth` quotation marks deep keeps to the quotation it stands in:
    as deep as any a line above may still go on in, and no deeper inside a paragraph."""
    return depth is not None and within <= depth and (starts or depth <= quoted)


def _listed(listed: int | None, marks: int, item: bool, opens: bool, empty: bool) -> int | None:
    """How many quotation marks deep the list is after a line, or None: one an item opens,
    none under an empty line or an item that opens none there, whose paragraph goes on."""
    if item and opens:
        return marks
    return None if empty or item else listed


def _as_typed(scanned: str, text: str, comments: list[tuple[int, int]]) -> str:
    """`scanned` with the `comments` of `text` put back: pandoc reads what follows a label as
    it is typed, so a comment after a title leaves no definition (round 4 of the review)."""
    pieces: list[str] = []
    at = 0
    for start, end in comments:
        pieces += [scanned[at:start], text[start:end]]
        at = end
    return "".join([*pieces, scanned[at:]])


def definitions(text: str, printing: bool = False) -> list[tuple[int, int, str, int]]:
    """Each link definition in `text` as pandoc reads one, or a line whose label holds a `@`,
    outside listings and comments: where it starts and ends, from its label's line to the
    end of its last line, its label, and where its label's bracket opens.

    `printing` is G14's reading, which leaves out what pandoc may print: one is found only
    where a block surely starts (`starts`), and none after a line whose label holds a `@` in
    the same paragraph, up to a blank line or, under an item's line, the next item, since
    pandoc prints a citation's paragraph whole. The link labels and annotate take one outside
    a list item wherever they did before (`loose`), after a comment and after any line shaped
    like one, where pandoc may print it: a definition they missed was marked, and broken
    (round 5 of the review)."""
    from manuscript_guard.text.masking import html_comments
    from manuscript_guard.text.sections import scannable

    scanned = scannable(text)
    comments = html_comments(text)
    typed = _as_typed(scanned, text, comments)
    lines = scanned.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    commented = _commented(comments, offsets)
    under_torn = _under_torn(text, comments, offsets)
    depths = _depths(text, comments, offsets)
    readers: dict[bool, _Reader] = {}
    found: list[tuple[int, int, str, int]] = []
    # Whether a block starts on this line, surely and as the labels take it; how many
    # quotation marks deep the list is whose item's line this follows, or None; how many
    # deep the quotation is that the line above stands in; and how deep one may still go on
    # under a line with fewer marks, up to a blank line.
    starts, loose = True, True
    listed: int | None = None
    quoted = within = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if index in under_torn:
            starts, listed, quoted = False, None, 0
        opened, marks, item = _opener_end(line)
        within = max(within, marks)
        defined = _DEFINED.match(line, opened)
        mailed = defined is not None and "@" in defined[1]
        opens = starts or (item and listed == marks)
        end = None
        if defined is not None and (
            opens and not mailed if item else starts or (loose and not printing)
        ):
            if bool(marks) not in readers:
                readers[bool(marks)] = _Reader(_unquoted(typed) if marks else typed)
            end = readers[bool(marks)].end(offsets[index] + defined.end())
        if end is not None:
            alone = mailed or not opens
            last = index if alone else bisect.bisect_right(offsets, end) - 1
            # A blank line the target was looked for on is none of the definition's.
            while last > index and not lines[last].strip():
                last -= 1
            end = min(end, offsets[last] + len(lines[last]))
            found.append((offsets[index], end, defined[1], offsets[index] + defined.start(1) - 1))
            quoted = marks if starts else min(quoted, marks)
            starts, loose = opens and not mailed, True
            listed = None if mailed else marks if item else listed
            index = last + 1
            continue
        # A quotation mark in a paragraph that stands in no quotation of its depth is the
        # paragraph's text, alone on its line or not (`blank_before_blockquote`).
        empty = not line[opened:].strip()
        blank = empty and (starts or marks <= quoted)
        loose = empty or (defined is not None and not item)
        index += 1
        if not (blank and index - 1 in commented):
            listed = _listed(listed, marks, item, opens, empty)
            quoted = marks if starts else min(quoted, marks)
            starts = blank
            if not line.strip():
                within = 0
        if index - 1 in depths:
            depth, long = depths[index - 1]
            if not _kept(depth, within, quoted, starts) or (long and listed is not None):
                starts, listed, quoted = False, None, 0
    return found


def _unquoted(text: str) -> str:
    """`text` with the quotation marks that open each line made spaces, as pandoc reads a
    quotation's lines inside it."""
    lines = text.split("\n")
    return "\n".join(" " * _marks_end(line) + line[_marks_end(line) :] for line in lines)
