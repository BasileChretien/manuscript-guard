"""What of a key its PDF prints, for `tools/reading.py`.

A publisher's XML holds more than the page does: PubMed Central adds a DOI and a PMID to most
entries, and a journal may print neither. A value the PDF does not print is no miss of a
reader of the PDF, so it is dropped from the key before anything is scored. What is printed is
read from `pdftotext`'s own texts of the PDF, every reader and order there is, and never from
what the audit made of them.

An entry is found by its title, by the XML's own wording of it, by its DOI, or by its author
with its volume and first page close by; its other values are looked for between the entry
before it and the one after. How the entries are set, their number and the order and the
stops of their parts, is read from the same place, and is the paper's style. The Abstract is
printed where half of its words stand in a text in the same order.
"""

from __future__ import annotations

import bisect
import collections
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from reading_key import (
    SECTION_NUMBER,
    Key,
    Reference,
    folded,
    held,
    shingles,
    squeezed,
    tokens,
    unbroken,
)

#: The letters and digits of a title it is found by, at least; a half of a title, at least.
LEAST_TITLE = 12
LEAST_HALF = 24
#: The letters of an entry's own wording it is found by.
WORDING = 48
#: How far from an entry's anchor its other values are looked for, where no other entry
#: stands nearer: before it, its authors; after it, its journal and its identifiers.
BEFORE, AFTER = 1500, 700
#: The tokens an untitled entry's author, volume and first page stand within.
CLOSE = 60
#: The Abstract is printed where this share of its words stand in a text, in the same order.
PRINTED = 0.5
#: A line at a page's edge is a running one on this many pages or more.
RUNNING_PAGES, EDGE = 3, 3
_TOKEN = re.compile(r"[^\W_]+")
_NUMBER_FORMS = (
    ("[1]", re.compile(r"\[\d{1,3}\]")),
    ("(1)", re.compile(r"\(\d{1,3}\)")),
    ("1.", re.compile(r"\d{1,3}\.(?!\d)")),
    ("1)", re.compile(r"\d{1,3}\)")),
    ("1", re.compile(r"\d{1,3}(?=\s|$)")),
)


@dataclass(frozen=True)
class Text:
    """One text of a PDF, its running lines taken out, and its letters and digits with the
    place in it of each."""

    name: str
    said: str
    letters: str
    at: tuple[int, ...]

    def span(self, start: int, length: int) -> tuple[int, int]:
        """Where in `said` the letters from `start` stand."""
        return self.at[start], self.at[start + length - 1] + 1


@dataclass(frozen=True)
class Entry:
    """An entry of the key as its PDF prints it: which of its values stand there, and how it
    is set where its parts were all found."""

    reference: Reference
    values: frozenset[str] = frozenset()
    number_form: str = ""
    order: str = ""
    template: str = ""

    @property
    def printed(self) -> bool:
        return bool(self.values)


@dataclass(frozen=True)
class Printed:
    """What of a key its PDF prints."""

    entries: tuple[Entry, ...] = ()
    headings: dict = field(default_factory=dict)
    displays: frozenset = frozenset()
    style: str = ""
    number_form: str = ""
    order: str = ""
    #: Whether the PDF prints the XML's Abstract (`PRINTED`).
    abstract: bool = False


def text_of(name: str, said: str) -> Text:
    """A text as `pdftotext` writes it, a form feed after each page."""
    pages = [page.split("\n") for page in said.split("\f")]
    edges = [_edges(page) for page in pages]
    running = _running(pages, edges)
    kept = "\n".join(line for page, edge in zip(pages, edges, strict=True)
                     for at, line in enumerate(page)
                     if not (at in edge and _shape(line) in running))  # fmt: skip
    letters: list[str] = []
    places: list[int] = []
    for at, one in enumerate(kept):
        found = _LETTERS.get(one)
        if found is None:
            found = _LETTERS[one] = "".join(letter for letter in folded(one) if letter.isalnum())
        letters.append(found)
        places += [at] * len(found)
    return Text(name, kept, "".join(letters), tuple(places))


#: The letters and digits each character folds to, as they are met.
_LETTERS: dict[str, str] = {}


def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", " ".join(line.split()).casefold())


def _edges(page: list[str]) -> frozenset[int]:
    """The lines of a page that are among its first or last `EDGE` lines with words."""
    worded = [index for index, line in enumerate(page) if line.strip()]
    return frozenset(worded[:EDGE] + worded[-EDGE:])


def _running(pages: list[list[str]], edges: list[frozenset[int]]) -> frozenset[str]:
    """The shapes of the lines that stand at the edge of three pages or more."""
    seen: collections.Counter[str] = collections.Counter()
    for page, edge in zip(pages, edges, strict=True):
        seen.update({_shape(page[at]) for at in edge})
    return frozenset(shape for shape, count in seen.items() if count >= RUNNING_PAGES)


def printed(key: Key, texts: Iterable[Text]) -> Printed:
    """What of `key` the texts of its PDF print."""
    texts = list(texts)
    read = [_entries(key.references, text) for text in texts]
    if not read:
        return Printed()
    best = max(read, key=lambda entries: sum(one.printed for one in entries))
    merged = tuple(
        Entry(one.reference, frozenset().union(*(found[at].values for found in read)),
              one.number_form, one.order, one.template)
        for at, one in enumerate(best)
    )  # fmt: skip
    number_form, order, style = _style(best)
    return Printed(merged, _headings(key, texts), _displays(key, texts), style, number_form, order,
                   _abstract(key, texts))  # fmt: skip


def _abstract(key: Key, texts: list[Text]) -> bool:
    """Whether a text prints `PRINTED` of the Abstract's words or more, in the same order."""
    wanted = tokens(key.abstract)
    if not wanted:
        return False
    return any(sum(held(wanted, shingles(tokens(unbroken(text.said))))) >= PRINTED * len(wanted)
               for text in texts)  # fmt: skip


# --- the entries ------------------------------------------------------------------------


def _entries(references: Iterable[Reference], text: Text) -> list[Entry]:
    references = list(references)
    anchors = _anchors(references, text)
    known = sorted(anchors.items(), key=lambda one: one[1])
    order = [span for _at, span in known]
    found = []
    for at, reference in enumerate(references):
        if at not in anchors:
            found.append(Entry(reference))
            continue
        start, end = anchors[at]
        here = bisect.bisect_left(order, (start, end))
        floor = order[here - 1][1] if here else 0
        ceiling = order[here + 1][0] if here + 1 < len(order) else len(text.said)
        window = (max(floor, start - BEFORE), min(ceiling, end + AFTER))
        found.append(_entry(reference, text, window, (start, end)))
    return found


def _anchors(references: list[Reference], text: Text) -> dict[int, tuple[int, int]]:
    """Where each entry stands in the text, by the first of its marks found there. Two marks
    of one entry, or one title cited twice, are taken in the list's order where they can be:
    each after the entry before it, and else the last that stands in the text."""
    found: dict[int, tuple[int, int]] = {}
    last = 0
    for at, reference in enumerate(references):
        for mark in _marks(reference):
            places = _all(text.letters, mark)
            if places:
                start = next((one for one in places if one >= last), places[-1])
                found[at] = text.span(start, len(mark))
                last = start
                break
    missing = [at for at in range(len(references)) if at not in found]
    for at in missing:
        span = _by_tokens(references[at], text, found, at)
        if span is not None:
            found[at] = span
    return found


def _marks(reference: Reference) -> Iterable[str]:
    title = squeezed(reference.title)
    if len(title) >= LEAST_TITLE and not reference.formula:
        yield title
    if len(title) >= 2 * LEAST_HALF:
        yield title[: len(title) // 2]
        yield title[len(title) // 2:]
    said = squeezed(reference.said)
    if len(said) >= LEAST_HALF:
        yield said[:WORDING]
    if reference.doi:
        yield squeezed(reference.doi)


def _all(letters: str, mark: str) -> list[int]:
    found, at = [], letters.find(mark)
    while at >= 0:
        found.append(at)
        at = letters.find(mark, at + 1)
    return found


def _by_tokens(reference: Reference, text: Text, known: dict[int, tuple[int, int]],
               at: int) -> tuple[int, int] | None:  # fmt: skip
    """An entry with no mark found, by its author with its volume and first page close after,
    between the entries found on both sides of it."""
    wanted = [squeezed(reference.volume), squeezed(reference.first_page)]
    surname = _TOKEN.findall(folded(reference.surname))
    if not surname or not all(wanted):
        return None
    start = max((known[one][1] for one in known if one < at), default=0)
    end = min((known[one][0] for one in known if one > at), default=len(text.said))
    words = [(found.start() + start, found.end() + start, folded(found.group(0)))
             for found in _TOKEN.finditer(text.said[start:end])]  # fmt: skip
    for here, (first, _end, word) in enumerate(words):
        if word != surname[0]:
            continue
        near = words[here: here + CLOSE]
        ends = [next((stop for _s, stop, other in near if other == one), None) for one in wanted]
        if None not in ends:
            return first, max(stop for stop in ends if stop is not None)
    return None


def _entry(reference: Reference, text: Text, window: tuple[int, int],
           anchor: tuple[int, int]) -> Entry:  # fmt: skip
    said = text.said[window[0]: window[1]]
    letters = squeezed(said)
    words = {folded(one) for one in _TOKEN.findall(said)}
    values = {"entry"}
    title = squeezed(reference.title)
    if len(title) >= LEAST_TITLE and not reference.formula and title in letters:
        values.add("title")
    if reference.doi and squeezed(reference.doi) in letters:
        values.add("doi")
    if reference.surname and squeezed(reference.surname) in letters:
        values.add("surname")
    for name, value in (("pmid", reference.pmid), ("year", reference.year),
                        ("volume", reference.volume), ("first_page", reference.first_page)):
        if value and {folded(one) for one in _TOKEN.findall(value)} <= words:
            values.add(name)
    form, order, template = "", "", ""
    if "title" in values and "surname" in values:
        form, order, template = _set(reference, text, window, anchor)
    return Entry(reference, frozenset(values), form, order, template)


# --- how an entry is set ----------------------------------------------------------------


def _set(reference: Reference, text: Text, window: tuple[int, int],
         title: tuple[int, int]) -> tuple[str, str, str]:  # fmt: skip
    """An entry's number as printed, the order of its parts, and what stands between them
    after its title, where its journal, its volume and its first page were all found: "1.",
    "A T J Y V P", "J Y;V:P"."""
    before = text.said[window[0]: title[0]]
    after = text.said[title[1]: window[1]]
    author = _last_word(before, reference.surname)
    form = _number_form(text.said, window[0] + author) if author is not None else ""
    journal = _words_at(after, reference.source, 0)
    if author is None or journal is None or not (reference.volume and reference.first_page):
        return form, "", ""
    parts = {"J": journal}
    for name, value in (("V", reference.volume), ("P", reference.first_page)):
        found = _words_at(after, value, journal[1])
        if found is None:
            return form, "", ""
        parts[name] = found
    year = _words_at(after, reference.year, journal[1]) if reference.year else None
    opening = "A"
    if year is not None and year[0] < max(parts["P"][1], parts["V"][1]) + 25:
        parts["Y"] = year
    elif reference.year and _words_at(before[author:], reference.year, 0) is not None:
        opening = "A Y"
    set_in = sorted(parts.items(), key=lambda one: one[1])
    order = " ".join([opening, "T", *(name for name, _span in set_in)])
    pieces = [set_in[0][0]]
    for (_name, (_start, end)), (name, (start, _end)) in zip(set_in, set_in[1:], strict=False):
        pieces += [_between(after[end:start]), name]
    return form, order, "".join(pieces)


def _between(said: str) -> str:
    """What stands between two parts: its stops, its words as "w", its numbers as "#", an
    issue in brackets left out, since an entry of the same style may have none."""
    said = re.sub(r"\s*\((?:[^()\n]{0,20}\n?[^()]{0,20})\)", "", said)
    said = re.sub(r"\d+", "#", said)
    said = re.sub(r"[^\W\d_]+\.?", "w", said)
    said = re.sub(r"\s+", " ", said)
    return re.sub(r"(?:w ?)+", "w ", said).rstrip() or " " if said else " "


def _last_word(said: str, value: str) -> int | None:
    """Where the last of `value`'s first words stands in `said`."""
    first = _TOKEN.findall(folded(value))[:1]
    places = [found.start() for found in _TOKEN.finditer(said) if [folded(found.group(0))] == first]
    return places[-1] if places else None


def _words_at(said: str, value: str, start: int) -> tuple[int, int] | None:
    """Where `value`'s words first stand together in `said` from `start`."""
    wanted = [folded(one) for one in _TOKEN.findall(value)]
    words = [(one.start(), one.end(), folded(one.group(0)))
             for one in _TOKEN.finditer(said, start)]  # fmt: skip
    for at in range(len(words) - len(wanted) + 1):
        if wanted and [word for _s, _e, word in words[at: at + len(wanted)]] == wanted:
            return words[at][0], words[at + len(wanted) - 1][1]
    return None


def _number_form(said: str, author: int) -> str:
    """How the number in front of the author at `author` is printed: "[1]", "1.", "1", or
    "none", "apart" where it stands alone on the line before, "" where what stands between
    the line's start and the author is not a number and is long."""
    start = said.rfind("\n", 0, author) + 1
    front = said[start:author].strip()
    for name, form in _NUMBER_FORMS:
        if form.match(front):
            return name
    if re.search(r"\w{3}", front):
        return ""
    above = said[:start].rstrip("\n").rsplit("\n", 1)[-1].strip() if start else ""
    if any(form.fullmatch(above) for _name, form in _NUMBER_FORMS):
        return "apart"
    return "none"


def _style(entries: Iterable[Entry]) -> tuple[str, str, str]:
    """The number form, the order and the style most entries have."""
    entries = list(entries)
    form = _most(one.number_form for one in entries if one.number_form)
    order = _most(one.order for one in entries if one.order)
    template = _most(one.template for one in entries if one.order == order and one.template)
    return form or "not read", order or "not read", f"{form or '?'} {order or 'not read'}" + (
        f" ({template})" if template else "")  # fmt: skip


def _most(said: Iterable[str]) -> str:
    counted = collections.Counter(said).most_common(1)
    return counted[0][0] if counted else ""


# --- the headings and the displays ------------------------------------------------------


def _lines(text: Text) -> list[str]:
    return [line.strip() for line in text.said.split("\n") if line.strip()]


def _headings(key: Key, texts: list[Text]) -> dict[str, str]:
    """Each title of the key the PDF prints, by its letters, and how: "alone" on its line or
    its two lines, its section's number off; "letter-spaced", "A B S T R A C T"; "after a
    number and a bar", "1 | INTRODUCTION"; "its words run together", "Authors'contributions";
    or "run in", at the start of a line that goes on. Where one title is printed several
    ways, the first of those is said."""
    found: dict[str, set[str]] = collections.defaultdict(set)
    titles = {squeezed(one.title): one.title for one in key.headings}
    longest = max(map(len, titles), default=0)
    for text in texts:
        lines = _lines(text)
        for at, line in enumerate(lines):
            said = squeezed(SECTION_NUMBER.sub("", line, count=1))
            for letters in {said, squeezed(line)} & set(titles):
                found[letters].add(_how(line, titles[letters]))
            if at + 1 < len(lines) and said + squeezed(lines[at + 1]) in titles:
                found[said + squeezed(lines[at + 1])].add("alone")
            for length in range(4, min(len(said), longest) + 1):
                if said[:length] in titles and said[:length] != said:
                    found[said[:length]].add("run in")
    return {letters: next(how for how in HOW_PRINTED if how in ways)
            for letters, ways in found.items() if letters}  # fmt: skip


#: How a section's title may be printed, in the order said where it is printed several ways.
HOW_PRINTED = ("alone", "letter-spaced", "after a number and a bar", "its words run together",
               "run in")  # fmt: skip


def _how(line: str, title: str) -> str:
    """How a line that holds a title alone prints it."""
    if re.fullmatch(r"\s*(?:\S ){3,}\S\s*", line):
        return "letter-spaced"
    if re.match(r"\s*[\dIVX.]+\s*\|", line):
        return "after a number and a bar"
    if len(line.split()) < len(title.split()):
        return "its words run together"
    return "alone"


def _displays(key: Key, texts: list[Text]) -> frozenset[tuple[str, int]]:
    """Each table and figure of the key whose label opens a line of the PDF."""
    seen = set()
    for text in texts:
        for line in _lines(text):
            found = re.match(r"(tab(?:le)?|fig(?:ure)?)\b\.?\s*(\d{1,3})(?!\d)", folded(line))
            if found:
                kind = "table" if found.group(1).startswith("tab") else "figure"
                seen.add((kind, int(found.group(2))))
    return frozenset(seen & set(key.displays))
