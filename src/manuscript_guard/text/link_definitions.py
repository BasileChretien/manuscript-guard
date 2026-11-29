"""Link definitions, `[label]: target "title"`, read as pandoc 3.9's Markdown reader reads
them (`referenceKey`, Text.Pandoc.Readers.Markdown), which prints nothing of one.

A definition opens a block: under a blank line, another definition, or, for one in a list
item, a line of another item; at the margin, in a quotation, or after a list item's marker.
Its label is no citation's bracket (`_cited`). Its target is an address in angle brackets
or pieces up to a title, on its line or the next; its title is in quotation marks or round
brackets, on the target's line or the next, and may run over line breaks; attributes may
follow, and then nothing but the line's end. Where anything else follows, pandoc prints the
whole as a paragraph's text.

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


# ------------------------------------------------------------------ a citation's bracket

#: What a word pandoc reads as one `Str` ends in, after which a `@` opens no citation's key.
_AFTER_A_WORD = "._*"
_KEY_INSIDE = ":.#$%&-+?<>~/"


def _brace_closes(label: str) -> dict[int, int]:
    """Where each `{` of `label` closes, the place after the `}` that brings its braces
    back to none, with no space between: a braced key's braces, `@{qq 2020}` holding none.
    Read in one pass. A brace read from each `@{` to its close, or to the label's end when
    none closed it, took a square of the label's length for a run of them (round 2 of the
    review)."""
    closes: dict[int, int] = {}
    opened: list[int] = []
    for index, char in enumerate(label):
        if char.isspace():
            opened.clear()
        elif char == "{":
            opened.append(index)
        elif char == "}" and opened:
            closes[opened.pop()] = index + 1
    return closes


def _key_end(label: str, at: int, closes: dict[int, int] | None = None) -> int | None:
    """Where the citation's key whose `@` stands at `at` ends, as pandoc's `citeKey` reads
    one, or None: not after a word, then a letter, a digit, `_` or `*` and the rest of an
    identifier, or braces round characters that are no space (`closes`, `_brace_closes` of
    `label`, read here where not given)."""
    if _after_a_word(label, at) or _escapes_before(label, at):
        return None
    at += 1
    if label.startswith("{", at):
        return (_brace_closes(label) if closes is None else closes).get(at)
    if at >= len(label) or not (label[at].isalnum() or label[at] in "_*"):
        return None
    at += 1
    while at < len(label):
        char, after = label[at], label[at + 1 : at + 2]
        word = after.isalnum() or after == "_"
        inside = (char in _KEY_INSIDE and word) or (char in ":/" and after == "/")
        if not (char.isalnum() or char == "_" or inside):
            break
        at += 1
    return at


def _inside(label: str, at: int) -> bool:
    """Whether the `_` at `at` stands inside a word, after a character that is no space and
    no `_`, where pandoc reads it as a letter of the text and no emphasis: a key may follow
    it, as in `[x_@a]`, where `[_@a]` and `[x__@a]` hold none."""
    before = label[at - 1 : at]
    return label[at] == "_" and bool(before) and not before.isspace() and before != "_"


def _key_at(label: str, at: int, closes: dict[int, int] | None = None) -> int | None:
    """Where a key that opens at `at`, `@key` or `-@key`, ends, or None."""
    if label.startswith("-@", at):
        return _key_end(label, at + 1, closes)
    return _key_end(label, at, closes) if label.startswith("@", at) else None


def _blank(text: str, at: int) -> int:
    while at < len(text) and text[at].isspace():
        at += 1
    return at


def _paired(words: str) -> bool:
    """Whether the emphasis marks in a citation's words before or after its key pair, by
    their number alone: an odd number of `*` or of `_` leaves the bracket a citation's no
    more, as an emphasis pandoc's inline reader cannot close does. That is not pandoc's
    rule of emphasis, and three shapes are read otherwise (DESIGN.md, Known gaps)."""
    return all((words.count(mark) - words.count("\\" + mark)) % 2 == 0 for mark in "*_")


_TICKS = re.compile(r"`+")


def _code_in(label: str) -> list[tuple[int, int]]:
    """Where pandoc's `code` reads inline code in `label`. From a backtick, the rest of its
    run opens code that the next run of the same length closes, the runs between being
    code, a backslash in it a letter. Where no run closes it, the first backtick is text,
    and code is read again from the next one, the run one shorter. A backslash outside
    code escapes the first backtick of a run.

    Each run's next run of a length is looked up, not read for. A pattern that read the
    label for code took a cube of its length for a run of backticks, and the run read
    whole as text read `` ``a` `` otherwise than pandoc (round 2 of the review)."""
    runs = [found.span() for found in _TICKS.finditer(label)]
    of_length: dict[int, list[int]] = {}
    for index, (start, end) in enumerate(runs):
        of_length.setdefault(end - start, []).append(index)
    spans: list[tuple[int, int]] = []
    index, outside = 0, 0
    while index < len(runs):
        start, end = runs[index]
        at = start + 1 if start >= outside and _escapes_before(label, start) else start
        close = None
        while at < end and close is None:
            later = of_length.get(end - at, [])
            found = bisect.bisect_right(later, index)
            close, at = (later[found], at) if found < len(later) else (None, at + 1)
        if close is None:
            index += 1
            continue
        spans.append((at, runs[close][1]))
        outside, index = runs[close][1], close + 1
    return spans


def _escapes_before(text: str, at: int) -> bool:
    """Whether an odd run of backslashes stands just before `at`, which escapes it."""
    run = at
    while run > 0 and text[run - 1] == "\\":
        run -= 1
    return (at - run) % 2 == 1


def _after_a_word(label: str, at: int) -> bool:
    """Whether the `@` at `at` follows a word pandoc reads as one `Str`, after which it
    opens no key: a letter or a digit, or one of `_AFTER_A_WORD` that is no `_` inside a
    word. A character a backslash escapes is no word's, and nor is a TeX command, `\\name`,
    which pandoc reads as raw TeX, so `[see \\\\@a]` and `[see \\a@a]` are citations
    (round 2 of the review)."""
    before = label[at - 1 : at]
    if not before or (not before.isalnum() and _escapes_before(label, at - 1)):
        return False
    if before.isalnum():
        word = at - 1
        while word > 0 and label[word - 1].isalnum():
            word -= 1
        command = label[word:at].isascii() and label[word:at].isalpha()
        return not (command and _escapes_before(label, word))
    return before in _AFTER_A_WORD and not _inside(label, at - 1)


def _separator(label: str, at: int) -> int:
    """Where the next `;` from `at` that parts a citation's keys stands, or -1: one a
    backslash escapes is a letter of the words."""
    at = label.find(";", at)
    while at != -1 and _escapes_before(label, at):
        at = label.find(";", at + 1)
    return at


def _cited(label: str) -> bool:
    """Whether pandoc reads the bracket round `label` as a citation's, `[@key]`, `[see
    @key, p. 3]` or `[@a; @b]`, before a definition (`normalCite`): each part a key with
    words before and after it, the parts split by `;`. Words before a key hold no `;`, so
    `[see; @key]` is none, and so is a part with no key, or with emphasis marks unpaired in
    its words (`_paired`). A `@` in its inline code opens no key (`_code_in`)."""
    chars = list(label)
    for start, end in _code_in(label):
        chars[start:end] = " " * (end - start)
    label = "".join(chars)
    closes = _brace_closes(label)
    at = _blank(label, 0)
    while True:
        end, index = None, at
        stop = _separator(label, at)
        stop = len(label) if stop == -1 else stop
        while index < stop:
            if label[index] in "-@":
                end = _key_at(label, index, closes)
                if end is not None:
                    break
            index += 1
        if end is None:
            return False
        semicolon = _separator(label, end)
        after = label[end:] if semicolon == -1 else label[end:semicolon]
        inside = index > at and _inside(label, index - 1)
        before = label[at : index - 1] if inside else label[at:index]
        if not (_paired(before) and _paired(after)):
            return False
        if semicolon == -1:
            return True
        at = _blank(label, semicolon + 1)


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


def definitions(text: str) -> list[tuple[int, int, str, int]]:
    """Each link definition in `text` as pandoc reads one, outside listings and comments:
    where it starts and ends, from its label's line to the end of its last line, its label,
    and where its label's bracket opens."""
    from manuscript_guard.text.sections import scannable

    scanned = scannable(text)
    lines = scanned.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    readers: dict[bool, _Reader] = {}
    found: list[tuple[int, int, str, int]] = []
    starts, listed = True, False
    index = 0
    while index < len(lines):
        line = lines[index]
        opened, marks, item = _opener_end(line)
        defined = _DEFINED.match(line, opened)
        end = None
        if defined is not None and (starts or (item and listed)) and not _cited(defined[1]):
            if bool(marks) not in readers:
                readers[bool(marks)] = _Reader(_unquoted(scanned) if marks else scanned)
            end = readers[bool(marks)].end(offsets[index] + defined.end())
        if end is not None:
            last = bisect.bisect_right(offsets, end) - 1
            # A blank line the target was looked for on is none of the definition's.
            while last > index and not lines[last].strip():
                last -= 1
            end = min(end, offsets[last] + len(lines[last]))
            found.append((offsets[index], end, defined[1], offsets[index] + defined.start(1) - 1))
            starts, listed, index = True, listed or item, last + 1
            continue
        blank = not line[opened:].strip()
        listed = (item and (starts or listed)) or (listed and not blank)
        starts = blank
        index += 1
    return found


def _unquoted(text: str) -> str:
    """`text` with the quotation marks that open each line made spaces, as pandoc reads a
    quotation's lines inside it."""
    lines = text.split("\n")
    return "\n".join(" " * _marks_end(line) + line[_marks_end(line) :] for line in lines)
