"""The entries of a PDF's reference list that prints no number, told apart.

A PDF's text has no blank line between two entries, and `references.census_of_printed`
tells an entry from the next by its number. A list by author and year prints none. Its
entries are told apart here in one of two ways, and the split is kept only where the list
it gives is in alphabetical order (Basile, 2026-12-08, "Indent, then shape"):

- by indent, where poppler gives the place of each line (`placed`) and the list is set in
  two edges: an entry's first line is set left of the lines it goes on with, a hanging
  indent, or right of them, a paragraph's indent, as Frontiers sets a list (`by_indent`);
- else by shape: a line opens an entry where it starts as an author's name does and the
  line before it ends as an entry does (`by_shape`).

A list by author is sorted by its first authors, and the first words of a wrong split are
not: a line that goes on an entry opens on any word. So the order of what a split opens
says whether it is right (`in_order`), and a list neither way splits in order stays not
told apart. A list sorted otherwise, by year or as cited, is refused with them. The list
ends at its last entry in order (`_ended`): a statement the PDF sets after it under no
heading goes on that entry, as the lines after a numbered list's last number do. One entry
filed out of its place, "van Dijk" under D, ends no list: the entries after it are its too.

Nothing here runs a program: `placed` reads what `pdf_layout.markup` wrote.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from manuscript_guard.said import say

#: How a split was made, as the report says it.
INDENT = "by where each line is set, an entry's first line left of the lines after it"
INDENTED = "by where each line is set, an entry's first line right of the lines after it"
SHAPE = "by how each line opens, an author's name after a line that ends an entry"

#: The least share of a list's lines placed for its indent to be read.
PLACED = 0.8
#: Two lines are of one column where their left edges are within this many points, and a
#: line is set in from another where it starts this many points right of it at least; two
#: lines start together within `FLUSH`.
COLUMN = 60.0
HANG = 4.0
FLUSH = 2.0
#: A list is set in two edges where this share of its lines at least goes on, by the edge
#: it is set at, and two lines at least open an entry by theirs.
HANGING = 0.2
#: A split is in order where this share of its entries at least opens on a word that sorts
#: no earlier than the entry before's, by its first `SORTED` letters, and it opens
#: `ENTRIES` entries at least.
ORDERED = 0.95
SORTED = 4
ENTRIES = 5
#: The most lines after a list's last entry in order that are read as what the PDF sets
#: after the list (`_ended`): with more, the list is not in order.
TAIL = 16
#: The most lines of the text that one line of the PDF is read in parts as (`placed`).
PARTS = 6

_NAME = r"[^\W\d_a-z][\w'\N{RIGHT SINGLE QUOTATION MARK}\N{HYPHEN}-]*"
_PARTICLE = r"(?:(?:de|del|della|der|den|di|da|dos|du|la|le|van|von|ten|ter|el|al)\s+)*"
#: A line that opens as an entry by author does: a surname, its particles before it or not,
#: then initials, a given name and an initial, or "et al.", "and" or "&".
_OPENS = re.compile(
    rf"{_PARTICLE}{_NAME}[, ]+"
    r"(?:[^\W\d_a-z][^\W\d_a-z.\N{HYPHEN}-]{0,4}[,.;: ]"
    rf"|{_NAME},? [^\W\d_a-z]\b|et al|and |& )"
)
#: A line that ends as an entry does: on a stop, a closing bracket or a digit, or on a word
#: that holds a digit and a stop, a slash or a hyphen, the end of a DOI or of a link,
#: "s41598-023-38514-x", "tb02448.x".
_ENDS = re.compile(r"(?:[.\])]|\d|(?<!\S)(?=\S*\d)(?=\S*[./-])\S+)\s*$")
#: The first word of an entry, which its list is sorted by.
_FIRST = re.compile(r"[^\W\d_][\w'\N{RIGHT SINGLE QUOTATION MARK}]*")
#: A year, which a list by author prints in each of its entries.
_YEAR = re.compile(r"(?<!\d)(?:1[5-9]|20)\d\d(?!\d)")
#: The letters Unicode gives no letter and accent for, each as a list files it: "Łukasz"
#: under L and "Østergaard" under O, which would else sort after "z".
_FILED = str.maketrans({
    "\N{LATIN SMALL LETTER L WITH STROKE}": "l", "\N{LATIN SMALL LETTER O WITH STROKE}": "o",
    "\N{LATIN SMALL LETTER AE}": "ae", "\N{LATIN SMALL LIGATURE OE}": "oe",
    "\N{LATIN SMALL LETTER D WITH STROKE}": "d", "\N{LATIN SMALL LETTER ETH}": "d",
    "\N{LATIN SMALL LETTER THORN}": "th", "\N{LATIN SMALL LETTER DOTLESS I}": "i",
})  # fmt: skip


@dataclass(frozen=True)
class Set:
    """Where a line of a PDF is set: its page, and its left and top edges in points; and
    whether it is a part of the line before it, which the text gives as two lines (`placed`):
    it opens no entry."""

    page: int
    left: float
    top: float
    within: bool = False


@dataclass(frozen=True)
class Split:
    """A list's lines told into entries: whether each opens one, and how it was read
    (`INDENT`, `INDENTED` or `SHAPE`)."""

    opens: tuple[bool, ...]
    how: str


def split(lines: Sequence[str], places: Sequence[Set | None] | None) -> Split | str:
    """The lines of one list with no number told into entries: by indent where `places`,
    one for each line or None where it was not placed, shows the list set in two edges,
    else by shape; the first of them whose entries are in alphabetical order. Otherwise,
    why not, as the end of "its first entry carries no number, ...".

    Of a list's two edges, the one more of whose lines start as an author's name does is
    the one its entries open at, and that way is tried first: read the other way, a short
    list's lines that go on can be in order by chance."""
    tried = []
    ways = [(SHAPE, by_shape(lines))]
    set_out = edges(lines, places) if places is not None else None
    if set_out is not None:
        two = [(INDENT, by_indent(lines, places)),
               (INDENTED, by_indent(lines, places, hanging=False))]  # fmt: skip
        ways = [*(two if _named(lines, set_out, 1) >= _named(lines, set_out, -1)
                  else reversed(two)), *ways]  # fmt: skip
    for how, opens in ways:
        if opens is None:
            continue
        opens = _ended(lines, _whole(lines, opens))
        if in_order(lines, opens):
            return Split(tuple(opens), how)
        tried.append(say("how each line opens" if how == SHAPE else "where each line is set"))
    by = list(dict.fromkeys(tried))
    return say("and its lines told into entries by {way} give no list in alphabetical order"
               if len(by) == 1 else
               "and its lines told into entries by {way} or by {other} give no list in "
               "alphabetical order", way=by[0], other=by[-1])  # fmt: skip


def _named(lines: Sequence[str], set_out: Sequence[int], edge: int) -> float:
    """The share of the lines set at one edge, out (1) or in (-1), that start as an author's
    name does (`_OPENS`); 0 where none is set there."""
    at_edge = [line for line, state in zip(lines, set_out, strict=True) if state * edge > 0]
    return sum(1 for line in at_edge if _OPENS.match(line.strip())) / max(len(at_edge), 1)


def _whole(lines: Sequence[str], opens: Sequence[bool]) -> list[bool]:
    """`opens` with the first line opening an entry, as in a numbered list."""
    return [at == 0 or bool(here) for at, here in enumerate(opens)]


def _ended(lines: Sequence[str], opens: Sequence[bool]) -> list[bool]:
    """`opens` with the list ended at its last entry in order, the last whose first word
    sorts no earlier than every entry's before it: what the PDF sets after the list under
    no heading, a statement of interests or of copyright, opens no entry and goes on the
    last one, as the lines after a numbered list's last number do. `TAIL` such lines at
    most: with more, `opens` as it is, a list in no order.

    An entry filed out of its place is not one the entries before are held to: one whose
    first word sorts after those of the two entries after it, where those two are in order
    after the entries before, "van Dijk" between "Dunn" and "Evans, Ford". The list does
    not end at it (round 1 of #980). With one such entry after it only, it is the list's
    last, and what follows a statement: "Reed" before "Publisher's Note" (round 2). And
    the two after it are entries by more than their order, each opening as an author's name
    does (`_OPENS`) and holding a year: Springer's two statements in order after "Zhou"
    are none (round 3)."""
    words = [(at, first_word(line)[:SORTED])
             for at, (line, here) in enumerate(zip(lines, opens, strict=True)) if here]
    starts = [at for at, _word in words] + [len(lines)]

    def an_entry(index: int) -> bool:
        return bool(_OPENS.match(lines[starts[index]].strip())) and bool(
            _YEAR.search(" ".join(lines[starts[index]:starts[index + 1]])))

    last, highest = 0, ""
    for index, (at, word) in enumerate(words):
        if not word or word < highest:
            continue
        after = [found for _at, found in words[index + 1:index + 3]]
        if (len(after) == 2 and highest <= after[0] <= after[1] < word
                and an_entry(index + 1) and an_entry(index + 2)):
            continue
        last, highest = at, word
    if sum(1 for here in opens[last + 1:] if here) > TAIL:
        return list(opens)
    return [here and at <= last for at, here in enumerate(opens)]


def by_shape(lines: Sequence[str]) -> list[bool]:
    """Whether each line opens an entry by its shape: it starts as an author's name does
    (`_OPENS`) and the line before it ends as an entry does (`_ENDS`), not on a comma, as a
    line of authors that goes on does."""
    return [bool(_ENDS.search(lines[at - 1] if at else ".")) and bool(_OPENS.match(line.strip()))
            for at, line in enumerate(lines)]  # fmt: skip


def edges(lines: Sequence[str], places: Sequence[Set | None]) -> list[int] | None:
    """For each line, whether it is set out, above 0, or set in, below 0, of the two edges
    a list's lines are set at, 0 where nothing says; None where too few of the lines are
    placed for the list's edges to be read (`PLACED`). Of two lines one under the other in
    a column, the one that starts left of the other is set out and the other set in; lines
    that start together are alike, and are what most of them are."""
    count = len(lines)
    if not count or sum(1 for place in places if place is not None) < PLACED * count:
        return None
    whole = [at for at in range(count) if places[at] is None or not places[at].within]
    alike = list(range(count))

    def of(at: int) -> int:
        while alike[at] != at:
            alike[at] = alike[alike[at]]
            at = alike[at]
        return at

    out: set[int] = set()
    into: set[int] = set()
    for at, next_at in zip(whole, whole[1:], strict=False):
        here, after = places[at], places[next_at]
        if (here is None or after is None or here.page != after.page
                or after.top <= here.top or abs(after.left - here.left) >= COLUMN):
            continue
        apart = after.left - here.left
        if abs(apart) < FLUSH:
            alike[of(next_at)] = of(at)
        elif apart >= HANG:
            out.add(at)
            into.add(next_at)
        elif apart <= -HANG:
            into.add(at)
            out.add(next_at)
    votes: dict[int, int] = {}
    for at in out:
        votes[of(at)] = votes.get(of(at), 0) + 1
    for at in into:
        votes[of(at)] = votes.get(of(at), 0) - 1
    return [votes.get(of(at), 0) if places[at] is not None else 0 for at in range(count)]


def by_indent(lines: Sequence[str], places: Sequence[Set | None], *,
              hanging: bool = True) -> list[bool] | None:  # fmt: skip
    """Whether each line opens an entry by where it is set (`edges`), or None where the
    list's indent says nothing: its edges are not read, or it is not set at two
    (`HANGING`). In a list that hangs, the line set out opens and the one set in goes on;
    in one that does not (`hanging` false), the line set in opens. A line nothing says the
    edge of, a column of lines all set alike, opens where its shape does; a part of the
    line before it (`Set.within`) opens none."""
    set_out = edges(lines, places)
    if set_out is None:
        return None
    states = [state if hanging else -state for state in set_out]
    whole = sum(1 for place in places if place is None or not place.within)
    if (sum(1 for state in states if state < 0) < HANGING * whole
            or sum(1 for state in states if state > 0) < 2):
        return None
    shaped = by_shape(lines)
    return [places[at] is None or not places[at].within
            if state > 0 else not state and shaped[at] and (
                places[at] is None or not places[at].within)
            for at, state in enumerate(states)]  # fmt: skip


def first_word(line: str) -> str:
    """The word a list is sorted by at `line`, an entry's first: its first word, without
    its accents and in no case, a letter with a stroke or two letters in one as a list
    files them (`_FILED`); "" where it opens on none."""
    found = _FIRST.search(line)
    if found is None or line[:found.start()].strip():
        return ""
    plain = unicodedata.normalize("NFKD", found.group(0).casefold().translate(_FILED))
    return "".join(char for char in plain if not unicodedata.combining(char)).casefold()


def in_order(lines: Sequence[str], opens: Sequence[bool]) -> bool:
    """Whether the entries `opens` tells apart are in alphabetical order: `ENTRIES` of them
    at least, and `ORDERED` of them at least opening on a word that sorts no earlier than
    the one before's, by its first `SORTED` letters. An entry that opens on no word is out of
    order."""
    words = [first_word(line)[:SORTED] for line, here in zip(lines, opens, strict=True) if here]
    if len(words) < ENTRIES:
        return False
    kept = sum(1 for one, two in zip(words, words[1:], strict=False) if one and one <= two)
    return kept >= ORDERED * (len(words) - 1)


def _letters(line: str) -> str:
    """The letters and digits of `line`, without their accents: what a line is found by in
    poppler's markup, which may set an accent before its letter where the text sets it
    after, or on a line of its own."""
    return "".join(char for char in unicodedata.normalize("NFKD", line) if char.isalnum())


def placed(marked: str, lines: Sequence[str], pages: Sequence[int]) -> list[Set | None]:
    """Where each of `lines` is set, by poppler's markup of its PDF (`pdf_layout.markup`):
    each on its page of `pages`, found there by its letters and digits (`_letters`), the
    first line of those not yet taken. None for a line not found so: the text was
    read by another program, or in another order."""
    from manuscript_guard.auditing.pdf_layout import parse

    wanted = set(pages)
    where: dict[tuple[int, str], list[Set]] = {}
    for page in parse(marked):
        if page.number not in wanted:
            continue
        for block in page.blocks:
            for line in block.lines:
                where.setdefault((page.number, _letters(line.text)), []).append(
                    Set(page.number, line.x0, line.y0))
    found: list[Set | None] = []
    for line, page in zip(lines, pages, strict=True):
        held = where.get((page, _letters(line))) if _letters(line) else None
        found.append(held.pop(0) if held else None)
    # A line the text gives in parts, "Mu" and its accent and "ller" each on a line of its
    # own: the parts in a row, none placed, whose words together are one line's.
    at = 0
    while at < len(found):
        if found[at] is not None:
            at += 1
            continue
        said = _letters(lines[at])
        for end in range(at + 1, min(at + PARTS, len(found))):
            if found[end] is not None or pages[end] != pages[at]:
                break
            said += _letters(lines[end])
            held = where.get((pages[at], said)) if said else None
            if held:
                whole = held.pop(0)
                found[at] = whole
                for part in range(at + 1, end + 1):
                    found[part] = Set(whole.page, whole.left, whole.top, within=True)
                at = end
                break
        at += 1
    return found
