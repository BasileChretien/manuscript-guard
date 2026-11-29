"""A checklist set as a table in a PDF, read from where each word sits on the page.

Three checklists are published as a PDF of a table that no other reader can read. The EASE
SAGER checklist prints each item's number centred against its text, so the number of a
two-line item stands on a line of its own between them, and the first line of the next item
follows the last line of this one with nothing between. The MDAR checklist prints no numbers
at all: each row is a title, then its text, beside a box for the page it is reported on. Both
builds of `pdftotext` read here set those lines in different places, and Xpdf's sets SAGER's
numbers against the wrong items. The COREQ checklist prints each number on the first line of
its row, between a topic and a question either of which may run on longer than the other, and
its headings in the topics' own column.

So this reader takes each word's position from poppler's `pdftotext -bbox` and reads the
table from those. What it reads by:

**The page.** Words whose middles lie within two points of each other, top to bottom, are one
line. A line is cut into the recipe's `columns` by where each word starts, in points from the
page's left edge; a word that starts left of the first column, as poppler sets text left of
the crop box, is refused. Reading begins after the first line whose words, joined, equal
`start_after`, and ends at the first equal to `stop_at`; a line equal to one of `ignore` is
passed over wherever it is. A word in a column the recipe calls `blank` is refused.

**A heading**, under the first two rules below, is a line with words in the `section` column
and nowhere else. A heading that shares its line with an item's text or number is refused.

**`rows: centred-id`** (SAGER). Each number in the `id` column is centred against its own
text: the run of `text` lines that starts at the first line not yet read, and whose top and
bottom are as far from the number's middle as each other, give or take a point, is that
item's. A run never crosses a heading or a page. The lines on a later page above its first
heading, where no number stands among them, carry on the last item of the page before; that
is a row Word broke across the pages, with its number on the first part. A line no number's
run takes is refused, and so is a number no run is centred on.

**`rows: topics`** (MDAR). The checklist prints no numbers, so the recipe lists each row's
title as printed and gives it an identifier of the recipe's own. A row runs from the line of
the `text` column that equals its title to the next title or heading. Titles are found in the
recipe's order, each once; one not found is refused. Text after a heading and before the next
title is the section's own preamble, and is passed over. Where the recipe names a `marker`,
the line opening the box each row prints in its `form` column, every row must hold exactly one
such line: a title left out of the recipe gives the row above it two, and is refused.

**`rows: top-id`** (COREQ). Each number in the `id` column stands on the first line of its
row, with words in the `topic` and `text` columns on that line; a number with none on either
side is refused. The row runs from there to the next number or heading, over a page break
too, and takes what each line holds in the two columns. A heading stands in the `topic` column
alone, over one line or several, and so can the end of a topic longer than its text: the
recipe lists the headings in `sections`, as printed and in order, and a line, or a run of
lines joined, that equals the next of them is that heading. A heading not found is refused,
and so are an item before the first, and a line under a heading that no number opens. The
numbers are whole and run from one, each the one before it and one. A ligature, one character
for "fi", is read as the letters it draws, in an item and in a heading alike: it is the page's
font.

The lines of an item are joined with a space, except after a line that ends in a hyphen,
where they are joined with none: Word sets no hyphen of its own unless asked, so one at the
end of a line is the text's, and here it is always a compound broken at its hyphen. The count
the recipe states in `items` is held, and so is each identifier being used once.

**What is checked.** Under the first two rules the items are what the words' positions say, and
nothing reads them a second way: there is no comparison of the text with another extraction.
Under `top-id` each item's topic, number and text are looked for, one after the other, in the
same pages read again in the file's own order (`pdftotext -raw`), in which COREQ's table stands
row by row: a topic set against another's question is not found there, nor is an item whose
topic took in a heading the recipe left out. The profile says which check it has.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.reporting.transcribe import Item, RecipeError

#: Words whose vertical middles differ by no more than this, in points, are one line. The
#: lines of a checklist set at ten points stand eleven to eighteen apart.
LINE_TOLERANCE = 2.0

#: How far, in points, a run of lines may be from centred on its number. SAGER's are within a
#: tenth of a point; the next line up or down moves the middle by nine.
CENTRE_TOLERANCE = 1.0

#: The roles a column can play. `form` holds the box a row leaves for the page it is reported
#: on, read only for the recipe's `marker`.
ROLES = ("section", "topic", "id", "text", "form", "blank")
ROW_RULES = ("centred-id", "top-id", "topics")

#: The columns each rule reads.
NEEDED = {"centred-id": {"text", "id"}, "top-id": {"text", "id", "topic"}, "topics": {"text"}}

#: A SAGER number: "1", "3a", "12b".
ITEM_ID = re.compile(r"\d{1,3}[a-z]?")

#: A COREQ number: "1", "32".
WHOLE_ID = re.compile(r"\d{1,3}")

#: What each ligature of a page's font draws.
LIGATURES = str.maketrans(
    {
        "\N{LATIN SMALL LIGATURE FF}": "ff",
        "\N{LATIN SMALL LIGATURE FI}": "fi",
        "\N{LATIN SMALL LIGATURE FL}": "fl",
        "\N{LATIN SMALL LIGATURE FFI}": "ffi",
        "\N{LATIN SMALL LIGATURE FFL}": "ffl",
    }
)

_WORD = re.compile(
    r'<word xMin="(?P<x0>[-\d.]+)" yMin="(?P<y0>[-\d.]+)" xMax="(?P<x1>[-\d.]+)" '
    r'yMax="(?P<y1>[-\d.]+)">(?P<text>[^<]*)</word>'
)

VERIFICATION = {
    "centred-id": (
        "read from where each word sits on the page (poppler's pdftotext -bbox), each item's "
        "lines those centred on its number; held to the item count the recipe states; the text "
        "is compared with no other reading of the page"
    ),
    "topics": (
        "read from where each word sits on the page (poppler's pdftotext -bbox), each item "
        "running from its title, as the recipe names it, to the next; held to the item count "
        "the recipe states and to one form box per item; the text is compared with no other "
        "reading of the page"
    ),
    "top-id": (
        "read from where each word sits on the page (poppler's pdftotext -bbox), each item's "
        "row from its number to the next number or heading; held to the headings and the item "
        "count the recipe states; each item's topic, number and text found together in the "
        "same pages read in the file's own order (pdftotext -raw)"
    ),
}


@dataclass(frozen=True)
class Word:
    x0: float
    top: float
    bottom: float
    text: str

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass(frozen=True)
class Line:
    """One line of a page, cut into the recipe's columns."""

    page: int
    top: float
    bottom: float
    text: str
    cells: dict[str, str]

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    def cell(self, role: str) -> str:
        return self.cells.get(role, "")


@dataclass(frozen=True)
class RowsRecipe:
    document: str
    pages: tuple[int, ...]
    #: (role, the x in points where the column starts), left to right, the first at 0.
    columns: tuple[tuple[str, float], ...]
    rows: str
    items: int
    start_after: str | None = None
    stop_at: str | None = None
    ignore: tuple[str, ...] = ()
    #: (identifier, title as printed), for `rows: topics`.
    topics: tuple[tuple[str, str], ...] = ()
    marker: str | None = None
    #: The headings as printed, in order, for `rows: top-id`.
    sections: tuple[str, ...] = ()

    @classmethod
    def from_layout(cls, document: str, layout: dict) -> RowsRecipe:
        """The recipe's `pdf-rows` keys, checked for what each reading needs."""
        columns = layout.get("columns")
        if not isinstance(columns, dict) or not columns:
            raise RecipeError("a pdf-rows recipe names its `columns`, as role: x")
        unknown = set(columns) - set(ROLES)
        if unknown:
            raise RecipeError(f"unknown column roles: {', '.join(sorted(unknown))}")
        if not all(_is_place(x) for x in columns.values()):
            raise RecipeError("each of `columns` starts at a number of points from the left")
        ordered = tuple(sorted(((r, float(x)) for r, x in columns.items()), key=lambda c: c[1]))
        rows = layout.get("rows")
        if rows not in ROW_RULES:
            raise RecipeError(f"`rows` is one of {', '.join(ROW_RULES)}, not {rows!r}")
        needed = set(NEEDED[rows])
        if layout.get("marker"):
            needed.add("form")
        missing = needed - set(columns)
        if missing or ordered[0][1] != 0:
            raise RecipeError(
                f"`rows: {rows}` needs the columns {', '.join(sorted(needed))}, the first "
                f"starting at 0"
            )
        entries = layout.get("topics") or ()
        if not isinstance(entries, (list, tuple)) or not all(
            isinstance(e, dict) and e.get("id") and e.get("topic") for e in entries
        ):
            raise RecipeError("each of `topics` is a mapping with an `id` and a `topic`")
        topics = tuple((str(e["id"]), str(e["topic"])) for e in entries)
        if (rows == "topics") != bool(topics):
            raise RecipeError("`topics` goes with `rows: topics`, and only with it")
        if not isinstance(layout.get("items"), int):
            raise RecipeError("a pdf-rows recipe states how many `items` the checklist has")
        _held_to_top_id(layout, rows, set(columns))
        return cls(
            document=document,
            pages=tuple(layout.get("pages") or (1,)),
            columns=ordered,
            rows=rows,
            items=layout["items"],
            start_after=_folded(layout.get("start_after")),
            stop_at=_folded(layout.get("stop_at")),
            ignore=tuple(_folded(line) for line in layout.get("ignore") or ()),
            topics=topics,
            marker=layout.get("marker"),
            sections=tuple(_folded(s) for s in layout.get("sections") or ()),
        )


def _held_to_top_id(layout: dict, rows: str, columns: set[str]) -> None:
    """What `rows: top-id` adds to a recipe goes with no other rule, and each key such a recipe
    holds is of its kind: an `ignore` written as one line would be read letter by letter."""
    if rows != "top-id":
        if layout.get("sections") is not None or "topic" in columns:
            raise RecipeError("`sections` and a `topic` column go with `rows: top-id`")
        return
    if layout.get("marker") is not None:
        raise RecipeError("`marker` goes with `rows: topics`, and only with it")
    if {"section", "form"} & columns:
        # A column nothing reads would take words of an item without a word (round 1 of #873).
        raise RecipeError(
            "`section` and `form` columns go with the other rules; under `rows: top-id` the "
            "answers' column is `blank`"
        )
    if not layout.get("sections") or not _are_lines(layout["sections"]):
        raise RecipeError("a `rows: top-id` recipe lists its `sections` as printed, in order")
    if layout.get("ignore") is not None and not _are_lines(layout["ignore"]):
        raise RecipeError("`ignore` lists the lines to pass over, each as the page prints it")
    for key in ("start_after", "stop_at"):
        if layout.get(key) is not None and not _are_lines([layout[key]]):
            raise RecipeError(f"`{key}` is a line of text, as the page prints it")
    pages = [1] if layout.get("pages") is None else layout["pages"]
    if not isinstance(pages, list) or not pages or not all(map(_is_count, pages)):
        raise RecipeError("`pages` lists the pages to read, each by its number from 1")
    if not _is_count(layout["items"]):
        raise RecipeError("a pdf-rows recipe states how many `items` the checklist has")


def _is_place(value: object) -> bool:
    """A number of points, and not YAML's `true`, which Python counts as one."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _folded(line: object) -> object:
    """A line of a recipe with its runs of white space made one space, as the page's lines
    are read; anything else as it is."""
    return " ".join(line.split()) if isinstance(line, str) else line


def _are_lines(value: object) -> bool:
    """A list of lines of text."""
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def _is_count(value: object) -> bool:
    """A whole number from 1, and not YAML's `true`, which Python counts as one."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def knows_no_bbox(stderr: str) -> bool:
    """Whether a failed pdftotext answered with its usage, listing no -bbox: what Xpdf 4.00's
    writes, and exits 99 on, when it is asked for an option it does not have. Poppler's also
    exits 99 on a page past the end, so the status alone says nothing."""
    return "Usage: pdftotext" in stderr and "-bbox" not in stderr


def page_words(path: Path, page: int) -> list[Word]:
    """Every word of one page with its place, from poppler's `pdftotext -bbox`."""
    from manuscript_guard.reporting.columns import PdftotextFailed, run_pdftotext

    try:
        out = run_pdftotext(path, page, "-bbox")
    except PdftotextFailed as failed:
        if not knows_no_bbox(failed.stderr):
            # Poppler failing on the document itself: damaged, encrypted, or too short.
            raise RecipeError(
                f"pdftotext -bbox failed on page {page} of {path.name}: {failed.stderr[:400]}"
            ) from failed
        raise RecipeError(
            f"pdftotext would not give the place of each word on page {page} of {path.name} "
            f"(-bbox), which reading a checklist laid out as rows needs. Poppler's pdftotext "
            f"gives it; Xpdf's, which Git for Windows puts on PATH, does not"
        ) from failed
    if "<page" not in out:
        raise RecipeError(
            f"pdftotext -bbox gave no page {page} of {path.name}; poppler's pdftotext is needed"
        )
    return [
        Word(
            x0=float(found["x0"]),
            top=float(found["y0"]),
            bottom=float(found["y1"]),
            text=html.unescape(found["text"]),
        )
        for found in _WORD.finditer(out)
    ]


def lines_of(words: list[Word], page: int, columns: tuple[tuple[str, float], ...]) -> list[Line]:
    """The page's words as lines, top to bottom, each cut into columns."""
    groups: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.middle, w.x0)):
        if groups and abs(word.middle - groups[-1][0].middle) <= LINE_TOLERANCE:
            groups[-1].append(word)
        else:
            groups.append([word])
    lines = []
    for group in groups:
        group.sort(key=lambda w: w.x0)
        cells: dict[str, list[str]] = {}
        for word in group:
            roles = [r for r, start in columns if word.x0 >= start]
            if not roles:
                # Poppler gives a negative x to text that starts left of the crop box. It is
                # outside every column the recipe draws, so it is refused, not given one.
                raise RecipeError(
                    f"page {page}: {word.text[:40]!r} starts at {word.x0:g} points, left of "
                    f"the first column, which starts at {columns[0][1]:g}"
                )
            cells.setdefault(roles[-1], []).append(word.text)
        lines.append(
            Line(
                page=page,
                top=min(w.top for w in group),
                bottom=max(w.bottom for w in group),
                text=" ".join(w.text for w in group),
                cells={role: " ".join(parts) for role, parts in cells.items()},
            )
        )
    return lines


def window(pages: list[list[Line]], recipe: RowsRecipe) -> list[Line]:
    """The lines between `start_after` and `stop_at`, with the `ignore` lines taken out."""
    started = recipe.start_after is None
    read: list[Line] = []
    for line in (line for page in pages for line in page):
        if not started:
            started = line.text == recipe.start_after
            continue
        if line.text in recipe.ignore:
            continue
        if recipe.stop_at is not None and line.text == recipe.stop_at:
            return read
        if line.cell("blank"):
            raise RecipeError(
                f"page {line.page}: {line.cell('blank')[:60]!r} stands in a column the recipe "
                f"says is blank"
            )
        read.append(line)
    if not started:
        raise RecipeError(f"no line reads {recipe.start_after!r}, where the recipe starts")
    if recipe.stop_at is not None:
        raise RecipeError(f"no line reads {recipe.stop_at!r}, where the recipe stops")
    return read


def joined(parts: list[str]) -> str:
    """Lines as one text: a space between them, none after a line ending in a hyphen."""
    text = ""
    for part in parts:
        if text and not text.endswith("-"):
            text += " "
        text += part
    return text


def _heading(line: Line) -> str | None:
    """The heading on this line, if it is one; refused where it shares the line."""
    if not line.cell("section"):
        return None
    if line.cell("text") or line.cell("id"):
        raise RecipeError(
            f"page {line.page}: the heading {line.cell('section')[:40]!r} shares its line with "
            f"{(line.cell('id') + ' ' + line.cell('text')).strip()[:40]!r}"
        )
    return line.cell("section").rstrip(":").strip()


def _segments(lines: list[Line]) -> list[tuple[str, list[Line], bool]]:
    """The lines between headings, page by page: (section, lines, opens its page)."""
    segments: list[tuple[str, list[Line], bool]] = []
    section, page = "", None
    for line in lines:
        heading = _heading(line)
        if line.page != page:
            page = line.page
            segments.append((section, [], True))
        if heading is not None:
            section = heading
            segments.append((section, [], False))
            continue
        segments[-1][1].append(line)
    return [s for s in segments if s[1]]


def _centred_runs(section: str, lines: list[Line]) -> list[Item]:
    """The items of one stretch between headings, each number taking the run centred on it."""
    text = [line for line in lines if line.cell("text")]
    numbers = [line for line in lines if line.cell("id")]
    items: list[Item] = []
    start = 0
    for number in numbers:
        identifier = number.cell("id")
        if not ITEM_ID.fullmatch(identifier):
            raise RecipeError(f"page {number.page}: {identifier!r} is not an item's number")
        end = _centred_end(text, start, number.middle)
        if end is None:
            raise RecipeError(
                f"page {number.page}: no run of lines is centred on item {identifier}"
                + (f", from {text[start].cell('text')[:40]!r}" if start < len(text) else "")
            )
        run = [line.cell("text") for line in text[start : end + 1]]
        items.append(Item(id=identifier, topic=section, text=joined(run), section=section))
        start = end + 1
    if start < len(text):
        raise RecipeError(
            f"page {text[start].page}: {text[start].cell('text')[:60]!r} is in no item's run"
        )
    return items


def _centred_end(text: list[Line], start: int, middle: float) -> int | None:
    """The last line of the run from `start` whose top and bottom are centred on `middle`."""
    for end in range(start, len(text)):
        if abs((text[start].top + text[end].bottom) / 2 - middle) <= CENTRE_TOLERANCE:
            return end
    return None


def read_centred(lines: list[Line]) -> list[Item]:
    items: list[Item] = []
    for section, segment, opens_page in _segments(lines):
        carried = opens_page and items and not any(line.cell("id") for line in segment)
        if carried:
            # A row broken across the pages: its number was on the part before the break.
            more = [line.cell("text") for line in segment if line.cell("text")]
            last = items[-1]
            items[-1] = Item(id=last.id, topic=last.topic, text=joined([last.text, *more]),
                             section=last.section)
            continue
        items.extend(_centred_runs(section, segment))
    return items


def read_top(lines: list[Line], recipe: RowsRecipe) -> list[Item]:
    """Each row from the line its number stands on to the next number or heading."""
    headings = list(recipe.sections)
    section: str | None = None
    rows: list[_Row] = []
    current: _Row | None = None
    at = 0
    while at < len(lines):
        taken = _lines_of_heading(lines, at, headings)
        if taken:
            section, current = headings.pop(0), None
            at += taken
            continue
        line = lines[at]
        at += 1
        topic, text = line.cell("topic"), line.cell("text")
        if line.cell("id"):
            current = _Row(_whole_number(line, section), section or "", [], [])
            rows.append(current)
        elif current is None and (topic or text):
            said = f"{topic} {text}".strip()
            raise RecipeError(f"page {line.page}: {said[:60]!r} stands in no item's row")
        if current is not None:
            current.topic.extend([topic] if topic else [])
            current.text.extend([text] if text else [])
    if headings:
        raise RecipeError(f"the heading {headings[0]!r} is not found where the recipe puts it")
    _numbered_from_one(rows)
    return [
        Item(id=row.number, topic=joined(row.topic), text=joined(row.text), section=row.section)
        for row in rows
    ]


@dataclass(frozen=True)
class _Row:
    """One row under `top-id`, with the lines of its topic and of its text."""

    number: str
    section: str
    topic: list[str]
    text: list[str]


def _lines_of_heading(lines: list[Line], at: int, headings: list[str]) -> int:
    """How many lines from `at`, in the topic column alone, make up the next heading, if any."""
    run: list[str] = []
    for line in lines[at:] if headings else ():
        if not line.cell("topic") or line.cell("id") or line.cell("text"):
            return 0
        run.append(line.cell("topic"))
        if joined(run) == headings[0]:
            return len(run)
    return 0


def _whole_number(line: Line, section: str | None) -> str:
    """The number that opens a row on this line, with a topic and a text beside it."""
    number = line.cell("id")
    if not WHOLE_ID.fullmatch(number):
        raise RecipeError(f"page {line.page}: {number!r} is not an item's number")
    if section is None:
        raise RecipeError(f"page {line.page}: item {number} stands before the first heading")
    if not line.cell("topic") or not line.cell("text"):
        raise RecipeError(
            f"page {line.page}: item {number}'s first line has no topic or no text beside it"
        )
    return number


def _numbered_from_one(rows: list[_Row]) -> None:
    for expected, row in enumerate(rows, start=1):
        if int(row.number) != expected:
            raise RecipeError(
                f"item {row.number} is read where item {expected} should be; the numbers run "
                f"from 1, one after another"
            )


def read_topics(lines: list[Line], recipe: RowsRecipe) -> list[Item]:
    """Each row from its title to the next, and one form box in each."""
    topics = list(recipe.topics)
    rows: list[tuple[str, str, str, Line, list[str]]] = []
    current: list[str] | None = None
    section = ""
    for line in lines:
        heading = _heading(line)
        if heading is not None:
            section, current = heading, None
            continue
        cell = " ".join(line.cell("text").split())
        if topics and cell == topics[0][1]:
            identifier, title = topics.pop(0)
            current = []
            rows.append((identifier, title, section, line, current))
        elif cell and current is not None:
            current.append(cell)
    if topics:
        raise RecipeError(
            f"the title {topics[0][1]!r} ({topics[0][0]}) is not found where the recipe puts it"
        )
    if recipe.marker:
        _one_box_each(lines, rows, recipe.marker)
    for identifier, title, _section, _line, text in rows:
        if not text:
            raise RecipeError(f"{identifier} ({title}) has no text under its title")
    return [
        Item(id=identifier, topic=title, text=joined(text), section=section)
        for identifier, title, section, _line, text in rows
    ]


def _one_box_each(lines: list[Line], rows: list, marker: str) -> None:
    """Every row holds one line opening with `marker`, and every such line is in a row.

    A row reaches from half a line above its title, since a box of two lines is centred on a
    title of one, to where the next row or heading reaches."""
    starts = [
        ((line.page, line.top - (line.bottom - line.top) / 2), identifier)
        for identifier, _title, _section, line, _text in rows
    ] + [((line.page, line.top), None) for line in lines if _heading(line) is not None]
    starts.sort(key=lambda s: s[0])
    held = {identifier: 0 for identifier, *_rest in rows}
    for line in lines:
        if not line.cell("form").startswith(marker):
            continue
        before = [owner for place, owner in starts if place <= (line.page, line.middle)]
        if not before or before[-1] is None:
            raise RecipeError(f"page {line.page}: a form box stands under no item's title")
        held[before[-1]] += 1
    wrong = {identifier: n for identifier, n in held.items() if n != 1}
    if wrong:
        said = ", ".join(f"{identifier} has {n}" for identifier, n in wrong.items())
        raise RecipeError(
            f"each row has one form box ({marker!r}), and {said}; a title the recipe leaves "
            f"out gives the row above it two"
        )


def transcribe_rows(path: Path, recipe: RowsRecipe) -> list[Item]:
    """Apply a pdf-rows recipe to a PDF."""
    words = [(page, page_words(path, page)) for page in recipe.pages]
    if recipe.rows == "top-id":
        words = [(page, [_spelt_out(word) for word in found]) for page, found in words]
    try:
        pages = [lines_of(found, page, recipe.columns) for page, found in words]
        lines = window(pages, recipe)
        if recipe.rows == "centred-id":
            items = read_centred(lines)
        elif recipe.rows == "top-id":
            items = read_top(lines, recipe)
        else:
            items = read_topics(lines, recipe)
    except RecipeError as refused:
        raise RecipeError(f"{path.name}: {refused}") from refused
    seen: set[str] = set()
    for item in items:
        if item.id in seen:
            raise RecipeError(f"{path.name}: item {item.id} is read twice")
        seen.add(item.id)
    if len(items) != recipe.items:
        raise RecipeError(
            f"{path.name}: {len(items)} items read, and the recipe says the checklist has "
            f"{recipe.items}"
        )
    return items


def _spelt_out(word: Word) -> Word:
    """The word with each ligature as the letters it draws."""
    return replace(word, text=word.text.translate(LIGATURES))


def not_in_second_reading(path: Path, recipe: RowsRecipe, items: list[Item]) -> list[str]:
    """The numbers of the items whose topic, number and text do not follow each other in the
    pages read in the file's own order, the `ignore` lines taken out; none for the rules that
    have no second reading."""
    from manuscript_guard.literature.sources import contains
    from manuscript_guard.reporting.columns import run_pdftotext

    if recipe.rows != "top-id":
        return []
    read = [
        " ".join(line.translate(LIGATURES).split())
        for page in recipe.pages
        for line in run_pdftotext(path, page, "-raw").splitlines()
    ]
    haystack = joined([line for line in read if line and line not in recipe.ignore])
    return [
        item.id for item in items if not contains(haystack, f"{item.topic} {item.id} {item.text}")
    ]
