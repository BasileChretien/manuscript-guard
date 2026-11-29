"""Where a manuscript defines an abbreviation outside a sentence, for G14.

Two places. A glossary, the list of abbreviations a journal asks for, defines each of its
entries where it stands. A caption or a legend has to be read alone, so it may restate a
definition the text has given, and a definition there is not given twice.

A glossary stands under a heading that names it (`sections`), or opens with a paragraph of
its own that does, "List of abbreviations and acronyms used in the text.", as a paper typed
in Word often has it, with no title (`opened`).

Both are read in the text G14 reads its abbreviations in, offsets kept: a Markdown file
with what is not a sentence made spaces, or a LaTeX file's words. Where a form depends on
what was typed, a table's row or a definition list's item, the file as typed (`raw`, at
the same offsets) is looked at too.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable, Iterable
from dataclasses import dataclass

#: The headings a glossary stands under, as words of a title, case aside. Their own words:
#: a heading that only holds one of them, "Abbreviations used in the scores", is not one.
GLOSSARY_TITLES = frozenset(
    {"abbreviations", "list of abbreviations", "glossary", "acronyms", "list of acronyms"}
)

#: A short form, its parts joined by a hyphen or by a stop a letter follows: `WHO-ART`,
#: `L.AS`, as G14 reads a word (`language._PARTS`, which holds no digit after a stop).
_SHORT = r"[^\W_]+(?:-[^\W_]+|\.(?=[^\W\d_])[^\W_]+)*"
#: The marks a short form may wear in a glossary: `**ROR**`, `*ROR*`, `_ROR_`.
_MARKS = "*_"
#: A list item's marker, which a glossary may be written as.
_ITEM = re.compile(r"[ \t]*(?:[-+*]|\d{1,3}[.)])[ \t]+")
#: "ROR = reporting odds ratio", "ROR: ...", "ROR – ...": the short form, a sign, the
#: long form. A dash only with a space on each side, or `ROR-based` would be an entry; LaTeX
#: writes the en dash `--`, and its words keep the two hyphens.
_SEPARATED = re.compile(
    rf"[{_MARKS}]*(?P<short>{_SHORT})[{_MARKS}]*[ \t]*"
    r"(?:=|:|[ \t](?:\N{EN DASH}|\N{EM DASH}|-{1,3})[ \t])[ \t]*(?P<long>\S.*)"
)
#: The short form alone, then the long form: how a two-column table's row reads, and a
#: definition list's term with its definition.
_SPACED = re.compile(rf"[{_MARKS}]*(?P<short>{_SHORT})[{_MARKS}]*[ \t]+(?P<long>\S.*)")
#: The line of a Markdown definition list's definition: `:   reporting odds ratio`.
_DEFINITION = re.compile(r"[ \t]{0,3}:[ \t]+(?P<long>\S.*)")
#: A LaTeX table's row and a `description` item, as typed: what tells "ROR reporting odds
#: ratio" in a table or a list from a sentence that opens with an abbreviation.
_LATEX_PAIRED = re.compile(r"&|\\item\s*\[")
_BLANK = re.compile(r"\n[ \t\r]*\n")
_EDGES = " \t.,;:*_"


@dataclass(frozen=True)
class Entry:
    """One entry of a glossary: where its short form stands, the short form, and its long
    form."""

    at: int
    short: str
    long: str


def is_glossary(title: str) -> bool:
    """Whether a heading's title names a glossary: "Abbreviations", "List of acronyms",
    "GLOSSARY", with a colon or a stop after it or not, in a span or not, as pandoc writes
    an underlined title, "[Abbreviations]{.underline}" (`without_spans`)."""
    from manuscript_guard.text.attributes import without_spans

    title = without_spans(title)
    words = " ".join(title.replace("*", " ").replace("_", " ").split()).strip(" .:").lower()
    return words in GLOSSARY_TITLES


def sections(
    headings: Iterable[tuple[int, int, int, str]], length: int
) -> list[tuple[int, int]]:
    """The body of each glossary among `headings`, each given as where it starts, where its
    title ends, its level and its title: from the end of its title to the next heading of
    its level or above, or the end of the file."""
    ordered = sorted(headings)
    spans = []
    for index, (_start, end, level, title) in enumerate(ordered):
        if not is_glossary(title):
            continue
        stop = next((later[0] for later in ordered[index + 1 :] if later[2] <= level), length)
        spans.append((end, stop))
    return spans


#: The words a paragraph opens with when it opens a glossary that has no title: "List of
#: abbreviations and acronyms used in the text, tables, and figures.", "Abbreviations used
#: in this paper", "Glossary of terms". Case aside, past the marks of bold or italics, at
#: the paragraph's start only: "We list the abbreviations below" opens none.
_OPENS = re.compile(
    r"[ \t]*[*_]{0,3}(?:list[ \t\n]+of[ \t\n]+)?(?:abbreviations|acronyms|glossary)\b",
    re.IGNORECASE,
)
#: A label a glossary groups its entries under: a capital letter, or two with a dash between,
#: alone in its paragraph, in bold or not: "**A--C**", "D–I", "L".
_LETTERS = re.compile(
    r"[ \t]*[*_]{0,3}[A-Z](?:[ \t]*(?:-{1,3}|\N{EN DASH}|\N{EM DASH})[ \t]*[A-Z])?"
    r"[*_]{0,3}[ \t]*"
)


def opens_one(paragraph: str) -> bool:
    """Whether a paragraph opens with the words a glossary with no title opens with
    (`_OPENS`); the title page ends at one (`text/title_page.py`)."""
    return _OPENS.match(paragraph) is not None


#: The fewest pairs of one paragraph that are a key, and not one pair of a sentence's.
_KEYS = 3


def keys(prose: str, offsets: Iterable[int]) -> frozenset[int]:
    """Those of `offsets`, where pairs "X: long form" and "X = long form" define their short
    forms, that stand in a key: a paragraph of `_KEYS` of them or more, a figure's legend or a
    table's note, "BB: plant height, DS: branch number, TV: seed yield" (docx-agri-1,
    pdf-med-C3). Its forms are the figure's, which is not read, so none is unused where
    nothing in the text uses it (Basile, 2026-11-29, "Figure-legend keys"). Not one that opens
    as a list of abbreviations does, "Abbreviations: ..." (`opens_one`; pdf-med-C4), whose
    entries the text is to use."""
    spans = _paragraph_spans(prose)
    starts = [start for start, _end in spans]
    by: dict[int, list[int]] = {}
    for offset in offsets:
        by.setdefault(bisect_right(starts, offset) - 1, []).append(offset)
    return frozenset(
        offset for at, group in by.items() if len(group) >= _KEYS and at >= 0
        and not opens_one(prose[slice(*spans[at])]) for offset in group)


def is_letters(title: str) -> bool:
    """Whether a paragraph's or a heading's text is a label a glossary groups its entries
    under, a letter or a range of letters: "A--C", "D–I", "L"."""
    return _LETTERS.fullmatch(title.strip()) is not None


def opened(
    prose: str,
    raw: str,
    headings: Iterable[tuple[int, int, int, str]],
    shaped: Callable[[str], bool],
) -> list[tuple[int, int]]:
    """The glossaries of `prose` that a paragraph of their own opens, with no heading over
    them, each from where that paragraph starts to where its last entry ends.

    The paragraph opens with "List of abbreviations", "List of acronyms", "Abbreviations",
    "Acronyms" or "Glossary" (`_OPENS`). The glossary runs over the paragraphs after it that
    open with an entry (`entries`), and over the labels between them, a letter or a range
    alone in its paragraph ("**A--C**"), and it ends with the last of those paragraphs that
    has an entry whose short form is `shaped` like an abbreviation. So "- **df**: degrees of
    freedom", an item of its own as Word's list writes it, is read where it stands among
    them, and "Note: the scores were ..." after the last entry is text. It ends before the
    first paragraph that is neither, and at a heading whose title is no such label, so the
    text after it is read as text. A paragraph that opens with those words and has no such
    entry after it opens none. `headings` are given as `sections` takes them."""
    stops = _stops(headings)
    paragraphs = _paragraph_spans(prose)
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(paragraphs):
        start, end = paragraphs[index]
        if _OPENS.match(prose, start) is None:
            index += 1
            continue
        last, ended, following = None, end, index + 1
        while following < len(paragraphs):
            begin, finish = paragraphs[following]
            if any(ended <= stop < begin for stop in stops):
                break
            if not is_letters(prose[begin:finish]):
                found = _opening_entries(prose, raw, (begin, finish))
                if not found:
                    break
                if _ends_here(found, shaped):
                    last = (following, finish)
            ended, following = finish, following + 1
        if last is None:
            index += 1
            continue
        spans.append((start, last[1]))
        index = last[0] + 1
    return spans


def _stops(headings: Iterable[tuple[int, int, int, str]]) -> list[int]:
    """Where the headings stand that end a glossary with no title: all but a letter's, "###
    A--C", which groups its entries."""
    return sorted(start for start, _end, _level, title in headings if not is_letters(title))


def _ends_here(found: list[Entry], shaped: Callable[[str], bool]) -> bool:
    """Whether a paragraph of entries may be a glossary's last: where one of them is `shaped`
    like an abbreviation. "- **df**: degrees of freedom" is read among others, and "Note:
    the scores were ..." after the last is not taken into it."""
    return any(shaped(entry.short) for entry in found)


def _opening_entries(prose: str, raw: str, span: tuple[int, int]) -> list[Entry]:
    """The entries of the paragraph over `span`, where its first line opens one or is a
    table's line: "- **AIC**: Akaike Information Criterion" has one, and so has a table
    whose header row is "| Abbreviation | Meaning |"; "We used the AIC: it ..." none."""
    begin, finish = span
    first_line_end = prose.find("\n", begin, finish)
    first_line_end = finish if first_line_end < 0 else first_line_end
    found = entries(prose, raw, span)
    if not found:
        return []
    tabled = _TABLE_LINE.match(prose, begin) is not None
    return found if tabled or found[0].at < first_line_end else []


def _paragraph_spans(prose: str) -> list[tuple[int, int]]:
    """Where each paragraph of `prose` runs, a blank line between two, leaving out the ones
    that hold only spaces, which a heading hidden from the prose leaves."""
    spans, start = [], 0
    for gap in (*_BLANK.finditer(prose), None):
        end = len(prose) if gap is None else gap.start()
        if prose[start:end].strip():
            spans.append((start, end))
        if gap is not None:
            start = gap.end()
    return spans


def united(spans: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    """`spans` in order, those that overlap or touch made one, as halving them needs: a
    glossary a paragraph opens under a heading that names one is the heading's."""
    out: list[list[int]] = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return tuple((start, end) for start, end in out)


def entries(prose: str, raw: str, span: tuple[int, int]) -> list[Entry]:
    """The entries of the glossary that runs over `span` of `prose`.

    An entry is a line that opens with a short form and a sign, "=", ":" or a dash with
    spaces, or a list item that does; or a short form and its long form side by side where
    a table's row or a definition list's item puts them: a Markdown table's cells, a
    definition list's term and the `:` line under it, a LaTeX table's row or a
    `description` item. A long form runs on to the lines under it that are not an entry,
    as far as a blank line. A line that is none of these is not read."""
    start, end = span
    found: list[list] = []
    lines = _lines(prose, start, end)
    index = 0
    while index < len(lines):
        at, line = lines[index]
        if not line.strip():
            found.append([])
            index += 1
            continue
        following = lines[index + 1][1] if index + 1 < len(lines) else ""
        joined, where, taken = _paragraph(lines, index, raw)
        pieces = _run_on(joined, 0)
        if len(pieces) > 1:
            for piece_at, piece in pieces:
                separated = _SEPARATED.fullmatch(piece)
                found.append([where[piece_at + separated.start("short")], separated["short"],
                              [separated["long"]]])  # fmt: skip
            index += taken
            continue
        entry = _entry(line, at, raw, following)
        if entry is not None:
            found.append([entry[0], entry[1], [entry[2]]])
        elif found and found[-1] and not _DEFINITION.match(line) and not _TABLE_LINE.match(line):
            found[-1][2].append(line.strip())
        index += 1
    out = []
    for each in found:
        if not each:
            continue
        at, short, parts = each
        long = " ".join(" ".join(parts).split()).strip(_EDGES)
        if long and len(long) > len(short):
            out.append(Entry(at, short, long))
    return out


#: A semicolon between two entries run on in one paragraph, "ROR: ...; PRR: ...".
_RUN_ON = re.compile(r";[ \t]*")


def _run_on(line: str, at: int) -> list[tuple[int, str]]:
    """A line of entries run on in one paragraph, "ROR: ...; PRR: ...", as BMC prints its
    "List of abbreviations", cut into one piece per entry with where each starts (round 1
    of #446: the first entry's long form took all the others). Only a line that opens with
    a short form and a sign is cut, and only at a semicolon after which another short form
    and sign open: a semicolon inside a long form stays in it. A line that is not cut is
    one piece."""
    if _SEPARATED.match(line.lstrip()) is None:
        return [(at, line)]
    pieces, begin = [], 0
    for cut in _RUN_ON.finditer(line):
        if _SEPARATED.fullmatch(line, cut.end()) is not None:
            pieces.append((at + begin, line[begin : cut.start()]))
            begin = cut.end()
    pieces.append((at + begin, line[begin:]))
    if not all(_SEPARATED.fullmatch(piece.lstrip()) for _at, piece in pieces):
        return [(at, line)]
    return [(piece_at + len(piece) - len(piece.lstrip()), piece.lstrip())
            for piece_at, piece in pieces]  # fmt: skip


def _paragraph(
    lines: list[tuple[int, str]], index: int, raw: str
) -> tuple[str, list[int], int]:
    """The line at `index` with the lines under it that carry its long form on, joined with
    a space, as a hard-wrapped paragraph of entries is one text (round 2 of #446: a wrap
    inside "PRR: proportional / reporting ratio; IC: ..." left IC's entry in PRR's long
    form). Also where each character of the joined text stands in the prose, and how many
    lines it took. A line under it that opens an entry of its own, a definition list's term
    with the `:` line under it among them (round 3 of #446), a definition's `:` line, a
    table's line or a blank line ends it."""
    texts: list[str] = []
    where: list[int] = []
    taken = 0
    for here, (at, line) in enumerate(lines[index:], start=index):
        following = lines[here + 1][1] if here + 1 < len(lines) else ""
        if not line.strip() or (taken and (
            _DEFINITION.match(line) or _TABLE_LINE.match(line)
            or _entry(line, at, raw, following) is not None
        )):  # fmt: skip
            break
        if texts:
            where.append(where[-1] + 1)
        texts.append(line)
        where.extend(range(at, at + len(line)))
        taken += 1
    return " ".join(texts), where, max(taken, 1)


def _lines(prose: str, start: int, end: int) -> list[tuple[int, str]]:
    lines, at = [], start
    for line in prose[start:end].split("\n"):
        lines.append((at, line))
        at += len(line) + 1
    return lines


def _entry(line: str, at: int, raw: str, following: str) -> tuple[int, str, str] | None:
    """The entry a line opens, as where its short form stands, the short form and the first
    line of its long form; None where it opens none."""
    stripped = line.lstrip()
    if stripped.startswith("|"):
        return _row(line, at)
    item = _ITEM.match(line)
    begin = item.end() if item else len(line) - len(stripped)
    separated = _SEPARATED.fullmatch(line, begin)
    if separated is not None:
        return at + separated.start("short"), separated["short"], separated["long"]
    typed = raw[at : at + len(line)]
    if _LATEX_PAIRED.search(typed):
        spaced = _SPACED.fullmatch(line, begin)
        if spaced is not None:
            return at + spaced.start("short"), spaced["short"], spaced["long"]
    spelt = _spelt_entry(line, begin)
    if spelt is not None:
        return at + spelt[0], spelt[1], spelt[2]
    definition = _DEFINITION.match(following)
    term = re.fullmatch(rf"[ \t]*[{_MARKS}]*(?P<short>{_SHORT})[{_MARKS}]*[ \t]*", line)
    if definition is not None and term is not None:
        return at + term.start("short"), term["short"], definition["long"]
    return None


#: What a spaced entry's long form ends before: a bracket, and what follows it, a link's
#: address, "(www.dtls.nl)".
_BRACKET_ON = re.compile(r"[ \t]*[(\[].*\Z")


def _spelt_entry(line: str, begin: int) -> tuple[int, str, str] | None:
    """An entry of a list typed in Word, the short form and its long form with the tab between
    them printed as a space, "DTL Dutch Techcentre for Life Science (www.dtls.nl)", as where
    its short form stands in `line`, the short form and the long form: only where the words
    after the short form, up to a bracket, are its long form whole as the letter rule reads
    one after a short form (`language._spelt_after`; Basile, 2026-11-27, docx-meta-2), one word
    among them as the short form's bracket reads it, "HCQ Hydroxychloroquine" (decision D8;
    round 1 of #838). A sentence under the heading, "NPOS was set up in 2016.", is none."""
    from manuscript_guard.gates.language import _may_be_defined, _spelt_after

    spaced = _SPACED.fullmatch(line, begin)
    if spaced is None or not _may_be_defined(spaced["short"]):
        return None
    long = _spelt_after(spaced["short"], _BRACKET_ON.sub("", spaced["long"]).split(),
                        one_word=True)
    if long is None:
        return None
    return spaced.start("short"), spaced["short"], long


def _row(line: str, at: int) -> tuple[int, str, str] | None:
    """A Markdown table's row read as an entry: its first cell a short form alone, its
    second the long form."""
    bars = [index for index, char in enumerate(line) if char == "|"]
    cells = [(left + 1, line[left + 1 : right])
             for left, right in zip(bars, bars[1:], strict=False)]  # fmt: skip
    filled = [(offset, cell) for offset, cell in cells if cell.strip()]
    if len(filled) < 2:
        return None
    offset, first = filled[0]
    term = re.fullmatch(rf"[ \t]*[{_MARKS}]*(?P<short>{_SHORT})[{_MARKS}]*[ \t]*", first)
    if term is None:
        return None
    return at + offset + term.start("short"), term["short"], filled[1][1].strip()


#: A Markdown table's caption line, as pandoc reads one: `Table: ...`, or `: ...` beside a
#: table.
_TABLE_CAPTION = re.compile(r"[ ]{0,3}(?P<table>[Tt]able:|:(?![^\w\s]))")
#: A line of a table, pipe or grid.
_TABLE_LINE = re.compile(r"[ \t]{0,3}[|+]")


def markdown_captions(prose: str) -> list[tuple[int, int]]:
    """Where a Markdown file's captions and legends run: a table's caption line, `Table:`,
    or `:` next to a table, to the end of its paragraph; and a paragraph that opens with
    the display it captions, "Figure 1." or "**Table 2.**", as a legend typed in Word is.
    A figure's caption, the text of its image, is not read at all."""
    from manuscript_guard.gates.pointers import opening_pointer

    spans = []
    start = 0
    for gap in (*_BLANK.finditer(prose), None):
        end = len(prose) if gap is None else gap.start()
        paragraph = prose[start:end]
        if _legend(paragraph, opening_pointer):
            spans.append((start, end))
        else:
            spans += _table_captions(prose, start, end)
        if gap is not None:
            start = gap.end()
    return spans


#: What follows the display a typed legend opens with: a stop, a colon or a dash, past the
#: marks of bold or italics. "Table 2 shows ..." opens a sentence, not a legend.
_AFTER_POINTER = re.compile(r"[*_]*[ \t]*[.:|\N{EN DASH}\N{EM DASH}-]")


def _legend(paragraph: str, opening_pointer) -> bool:
    """Whether a paragraph is a legend typed as one: "Figure 1. ...", "**Table 2.** ..."."""
    found = opening_pointer(paragraph.lstrip())
    if found is None:
        return False
    return _AFTER_POINTER.match(paragraph.lstrip(), found.end()) is not None


def _table_captions(prose: str, start: int, end: int) -> list[tuple[int, int]]:
    """The caption line of a table in the paragraph from `start` to `end`, to the paragraph's
    end: `Table:` anywhere, and `:` where a table's line is next to it, in the paragraph or
    across the blank line above or below it."""
    lines = [line for _at, line in _lines(prose, start, end)]
    at = start
    for index, line in enumerate(lines):
        caption = _TABLE_CAPTION.match(line)
        if caption is not None and (
            caption["table"] != ":" or _beside_a_table(prose, lines, index, start, end)
        ):
            return [(at, end)]
        at += len(line) + 1
    return []


def _beside_a_table(prose: str, lines: list[str], index: int, start: int, end: int) -> bool:
    """Whether a table's line is next to the paragraph's line `index`: the line before it or
    after it, and for the paragraph's first and last lines the line above the paragraph and
    the line below it (`_line_above`, `_line_below`), looked for only then."""
    previous = lines[index - 1] if index else _line_above(prose, start)
    if _TABLE_LINE.match(previous):
        return True
    following = lines[index + 1] if index + 1 < len(lines) else _line_below(prose, end)
    return _TABLE_LINE.match(following) is not None


def _line_above(prose: str, start: int) -> str:
    """The last line of `prose[:start].rstrip()`, found without copying the text before
    `start`. A copy of all the text before each paragraph, and of all after it, made the
    captions quadratic in the paragraphs: 24 s of a book of 3,221 paragraphs (the robustness
    sweep of 2026-11-21)."""
    stop = start
    while stop and prose[stop - 1].isspace():
        stop -= 1
    return prose[prose.rfind("\n", 0, stop) + 1 : stop]


def _line_below(prose: str, end: int) -> str:
    """The first line of `prose[end:].lstrip("\\r\\n")`, found without copying the text after
    `end` (`_line_above`)."""
    begin = end
    while begin < len(prose) and prose[begin] in "\r\n":
        begin += 1
    stop = prose.find("\n", begin)
    return prose[begin:] if stop < 0 else prose[begin:stop]


def latex_captions(source) -> list[tuple[int, int]]:
    """Where the text of each `\\caption` of a LaTeX file runs, inside its braces."""
    from manuscript_guard.text.latex.printed import caption_spans

    return caption_spans(source)
