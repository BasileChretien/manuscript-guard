"""A checklist printed in a PDF as paragraphs of running text, each opening with its number.

SRQR's items are printed in its paper's supplement as paragraphs, each opening "Item 4." and
the item's name and a colon, and each followed by an explanation and examples, under headings
in capitals. There is no table to read, no grid of columns and no numbers set apart from the
text, so none of the other readers can read it. Laid out, with invented items rather than
published ones, since no transcribed item text is committed here:

    OPENING

    Item 1. Name of the thing: What the thing is, said
    plainly, and why.

    Explanation:
    A paragraph on the item, and examples, which are not the item.

**What is read.** Each page of the recipe's `pages`, as `pdftotext -layout` sets it out, each
line with its runs of white space made one space. Blank lines are passed over, since poppler
sets one between every two lines of such a page and Xpdf does not, and so is a line equal to
one of `ignore`, the running header and footer, wherever it stands. Reading begins after the
first line equal to `start_after` and ends at the first equal to `stop_at`; where the recipe
names one and no line equals it, the reading is refused.

**A heading** is a line equal to one of the recipe's `sections`. They are found in the recipe's
order, each once: a heading out of that order, read twice or not found is refused, and so is an
item before the first.

**An item** opens at a line that begins with the recipe's `label`, a number, a full stop and a
space ("Item 4. "). It runs, over line and page breaks, to the line before the first that begins
with `ends_at`; a heading, another item's opening or the end of the reading before that line is
refused. Its lines are joined with a space, except after a line that ends in a hyphen, where
they are joined with none, as the rows reader joins them. Its name is what stands between the
number and the first colon followed by a space, and its text is what follows; an item with no
such colon, or nothing on either side of it, is refused. The numbers run from one, each the
one before it and one, and how many there are is held to `items`.

**What lies between** is passed over: the text before the first heading, and each item's
explanation and examples, from its `ends_at` line to the next item or heading. An item whose
label was misprinted would be passed over with them; the numbering is what refuses it.

**What is checked.** Each item as read, label, number, name and text, is looked for in the same
pages read again without `-layout`, with the `ignore` lines taken out of them. The two readings
set the page's lines down by different rules, so an item whose lines were read out of order,
or from two columns at once, is not found there, and the profile says which were not. A word
`pdftotext` misreads the same way in both readings is found, and is not caught.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.reporting.rows import joined
from manuscript_guard.reporting.transcribe import Item, RecipeError

#: What a profile whose every item was found again says of itself.
VERIFICATION = (
    "read from paragraphs of the PDF (pdftotext -layout), each item from its label to the line "
    "the recipe says follows it; held to the headings and the item count the recipe states; "
    "each item found verbatim in the same pages read again without -layout"
)

#: What a refused line says of a number: YAML reads 043 as 35, which no page prints.
QUOTED = "; a line that is a number goes in quotes"


@dataclass(frozen=True)
class ParagraphsRecipe:
    document: str
    pages: tuple[int, ...]
    #: The word that opens each item, before its number: "Item".
    label: str
    #: How the line after an item begins: "Explanation:".
    ends_at: str
    #: The headings as printed, in order.
    sections: tuple[str, ...]
    items: int
    start_after: str | None = None
    stop_at: str | None = None
    ignore: tuple[str, ...] = ()

    @classmethod
    def from_layout(cls, document: str, layout: dict) -> ParagraphsRecipe:
        """The recipe's `pdf-paragraphs` keys, each checked for its kind, so that a recipe
        written wrongly is refused in a sentence rather than read wrongly or not at all: an
        `ignore` written as one line was read letter by letter, and `pages: 7` was a
        TypeError (round 2 of #862). A key left out or null gets its default, and no other
        value does (round 3)."""
        for key in ("label", "ends_at"):
            if not _is_text(layout.get(key)):
                raise RecipeError(f"a pdf-paragraphs recipe names its `{key}`")
        for key in ("start_after", "stop_at"):
            if layout.get(key) is not None and not _is_text(layout[key]):
                raise RecipeError(f"`{key}` is a line of text, as the page prints it{QUOTED}")
        sections = _texts(layout.get("sections"))
        if not sections:
            raise RecipeError("a pdf-paragraphs recipe lists its `sections` as printed")
        ignore = _texts([] if layout.get("ignore") is None else layout["ignore"])
        if ignore is None:
            raise RecipeError(
                f"`ignore` lists the lines to pass over, each as the page prints it{QUOTED}"
            )
        pages = [1] if layout.get("pages") is None else layout["pages"]
        if not isinstance(pages, list) or not pages or not all(map(_is_count, pages)):
            raise RecipeError("`pages` lists the pages to read, each by its number from 1")
        if not _is_count(layout.get("items")):
            raise RecipeError("a pdf-paragraphs recipe states how many `items` the checklist has")
        return cls(
            document=document,
            pages=tuple(pages),
            label=_spaced(layout["label"]),
            ends_at=_spaced(layout["ends_at"]),
            sections=tuple(_spaced(s) for s in sections),
            items=layout["items"],
            start_after=_spaced(layout["start_after"]) if layout.get("start_after") else None,
            stop_at=_spaced(layout["stop_at"]) if layout.get("stop_at") else None,
            ignore=tuple(_spaced(line) for line in ignore),
        )


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_count(value: object) -> bool:
    """A whole number from 1, and not a truth value, which YAML's `true` is and Python counts
    as one."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _texts(value: object) -> list[str] | None:
    """A list of lines of text, or None where the value is anything else."""
    if not isinstance(value, list) or not all(_is_text(one) for one in value):
        return None
    return value


def _spaced(text: str) -> str:
    """A line with its runs of white space made one space, as each line is compared."""
    return " ".join(str(text).split())


def page_lines(path: Path, recipe: ParagraphsRecipe) -> list[tuple[int, str]]:
    """Every line of the recipe's pages that is not blank, with its page, from the start of the
    reading to its end, the `ignore` lines taken out."""
    from manuscript_guard.reporting.columns import run_pdftotext

    started = recipe.start_after is None
    read: list[tuple[int, str]] = []
    for page in recipe.pages:
        for raw in run_pdftotext(path, page, "-layout").splitlines():
            line = _spaced(raw)
            if not line:
                continue
            if not started:
                started = line == recipe.start_after
                continue
            if line in recipe.ignore:
                continue
            if recipe.stop_at is not None and line == recipe.stop_at:
                return read
            read.append((page, line))
    if not started:
        raise RecipeError(f"no line reads {recipe.start_after!r}, where the recipe starts")
    if recipe.stop_at is not None:
        raise RecipeError(f"no line reads {recipe.stop_at!r}, where the recipe stops")
    return read


def read_items(lines: list[tuple[int, str]], recipe: ParagraphsRecipe) -> list[tuple[Item, str]]:
    """Each item, with its paragraph as read, from its opening line to the line before the
    first that begins with `ends_at`."""
    opening = re.compile(rf"{re.escape(recipe.label)} (?P<number>\d{{1,3}})\. ")
    headings = list(recipe.sections)
    section: str | None = None
    found: list[tuple[Item, str]] = []
    current: tuple[int, int, list[str]] | None = None  # (page, number, lines)

    for page, line in lines:
        opens = opening.match(line)
        if line in recipe.sections:
            if current is not None:
                raise RecipeError(_unended(current, f"the heading {line!r}", recipe))
            if not headings or line != headings[0]:
                raise RecipeError(
                    f"page {page}: the heading {line!r} is read out of the recipe's order, "
                    f"or twice" + (f"; {headings[0]!r} comes next" if headings else "")
                )
            section = headings.pop(0)
        elif opens:
            if current is not None:
                raise RecipeError(_unended(current, f"item {opens['number']}", recipe))
            if section is None:
                raise RecipeError(
                    f"page {page}: item {opens['number']} stands before the first heading, "
                    f"{recipe.sections[0]!r}"
                )
            current = (page, int(opens["number"]), [line])
        elif current is not None:
            if line.startswith(recipe.ends_at):
                found.append(_item(current, section or "", opening))
                current = None
            else:
                current[2].append(line)
    if current is not None:
        raise RecipeError(_unended(current, "the end of the reading", recipe))
    if headings:
        raise RecipeError(f"the heading {headings[0]!r} is not found where the recipe puts it")
    return found


def _unended(current: tuple[int, int, list[str]], what: str, recipe: ParagraphsRecipe) -> str:
    page, number, _lines = current
    return (
        f"page {page}: item {number} runs into {what} before a line that begins with "
        f"{recipe.ends_at!r}"
    )


def _item(
    current: tuple[int, int, list[str]], section: str, opening: re.Pattern
) -> tuple[Item, str]:
    """One item from its lines: the name before the first colon, the text after it."""
    page, number, lines = current
    paragraph = joined(lines)
    name, colon, text = paragraph[opening.match(paragraph).end():].partition(": ")
    if not colon or not name.strip() or not text.strip():
        raise RecipeError(
            f"page {page}: item {number} has no name and text either side of a colon: "
            f"{paragraph[:60]!r}"
        )
    item = Item(id=str(number), topic=name.strip(), text=text.strip(), section=section)
    return item, paragraph


def second_reading(path: Path, recipe: ParagraphsRecipe) -> str:
    """The recipe's pages read without `-layout`, as one text with the `ignore` lines taken
    out: they are matched in it as runs of words, since a reading without `-layout` may set
    two of them on one line."""
    from manuscript_guard.reporting.columns import run_pdftotext

    text = " ".join(_spaced(run_pdftotext(path, page)) for page in recipe.pages)
    for line in recipe.ignore:
        text = text.replace(line, " ")
    return text


def transcribe_paragraphs(path: Path, recipe: ParagraphsRecipe) -> tuple[list[Item], list[str]]:
    """Apply a pdf-paragraphs recipe to a PDF: the items, and the numbers of those the second
    reading does not hold."""
    from manuscript_guard.literature.sources import contains

    try:
        read = read_items(page_lines(path, recipe), recipe)
    except RecipeError as refused:
        raise RecipeError(f"{path.name}: {refused}") from refused
    numbers = [int(item.id) for item, _paragraph in read]
    for expected, number in enumerate(numbers, start=1):
        if number != expected:
            raise RecipeError(
                f"{path.name}: item {number} is read where item {expected} should be; the "
                f"numbers run from 1, one after another"
            )
    if len(read) != recipe.items:
        raise RecipeError(
            f"{path.name}: {len(read)} items read, and the recipe says the checklist has "
            f"{recipe.items}"
        )
    haystack = second_reading(path, recipe)
    unverified = [item.id for item, paragraph in read if not contains(haystack, paragraph)]
    return [item for item, _paragraph in read], unverified
