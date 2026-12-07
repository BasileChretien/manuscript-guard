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
heading goes on that entry, as the lines after a numbered list's last number do.

Nothing here runs a program: `placed` reads what `pdf_layout.markup` wrote.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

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
ENTRIES = 3
#: The most lines of the text that one line of the PDF is read in parts as (`placed`).
PARTS = 6

#: What a line that ends a page range ends with, which no entry ends with
#: (`references._RANGE_OPEN`).
_RANGE_OPEN = ("-", "\N{EN DASH}", "\N{EM DASH}")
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
#: What a line that goes on ends with, whatever comes before it.
_GOES_ON = (",", "&", " and", ";", ":")
#: The first word of an entry, which its list is sorted by.
_FIRST = re.compile(r"[^\W\d_][\w'\N{RIGHT SINGLE QUOTATION MARK}]*")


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
    why not, as the end of "its first entry carries no number, ..."."""
    tried = []
    ways = [(SHAPE, by_shape(lines))]
    if places is not None:
        ways = [(INDENT, by_indent(lines, places)),
                (INDENTED, by_indent(lines, places, hanging=False)), *ways]  # fmt: skip
    for how, opens in ways:
        if opens is None:
            continue
        opens = _ended(lines, _whole(lines, opens))
        if in_order(lines, opens):
            return Split(tuple(opens), how)
        tried.append("how each line opens" if how == SHAPE else "where each line is set")
    return ("and its lines told into entries by " + " or by ".join(dict.fromkeys(tried))
            + " give no list in alphabetical order")


def _whole(lines: Sequence[str], opens: Sequence[bool]) -> list[bool]:
    """`opens` with the first line opening an entry, and no line after one that ends in a
    hyphen or a dash: "112-" then "118." is a page range wrapped."""
    return [at == 0 or (bool(here) and not lines[at - 1].rstrip().endswith(_RANGE_OPEN))
            for at, here in enumerate(opens)]  # fmt: skip


def _ended(lines: Sequence[str], opens: Sequence[bool]) -> list[bool]:
    """`opens` with the list ended at its last entry in order, the last whose first word
    sorts no earlier than every entry's before it: what the PDF sets after the list under
    no heading, a statement of interests or of copyright, opens no entry and goes on the
    last one, as the lines after a numbered list's last number do."""
    last, highest = 0, ""
    for at, (line, here) in enumerate(zip(lines, opens, strict=True)):
        word = first_word(line)[:SORTED] if here else ""
        if word and word >= highest:
            last, highest = at, word
    return [here and at <= last for at, here in enumerate(opens)]


def by_shape(lines: Sequence[str]) -> list[bool]:
    """Whether each line opens an entry by its shape: it starts as an author's name does
    (`_OPENS`) and the line before it ends as an entry does (`_ENDS`), not on a comma, an
    "and" or a colon."""
    opens = []
    for at, line in enumerate(lines):
        before = lines[at - 1].rstrip() if at else "."
        ended = bool(_ENDS.search(before)) and not before.endswith(_GOES_ON)
        opens.append(ended and bool(_OPENS.match(line.strip())))
    return opens


def by_indent(lines: Sequence[str], places: Sequence[Set | None], *,
              hanging: bool = True) -> list[bool] | None:  # fmt: skip
    """Whether each line opens an entry by where it is set, or None where the list's indent
    says nothing: too few of its lines are placed (`PLACED`), or it is not set in two edges
    (`HANGING`). Of two lines one under the other in a column, the one set out opens and the
    one set in goes on, in a list that hangs; in one that does not (`hanging` false), the
    one set in opens. Lines that start together are alike. A line its neighbours say nothing
    of, a column of lines all set alike, opens where its shape does; a part of the line
    before it (`Set.within`) opens none."""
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
    sign = 1 if hanging else -1
    states = [sign * votes.get(of(at), 0) if places[at] is not None else 0
              for at in range(count)]  # fmt: skip
    if (sum(1 for state in states if state < 0) < HANGING * len(whole)
            or sum(1 for state in states if state > 0) < 2):
        return None
    shaped = by_shape(lines)
    return [places[at] is None or not places[at].within
            if state > 0 else not state and shaped[at] and (
                places[at] is None or not places[at].within)
            for at, state in enumerate(states)]  # fmt: skip


def first_word(line: str) -> str:
    """The word a list is sorted by at `line`, an entry's first: its first word, without
    its accents and in no case, "" where it opens on none."""
    found = _FIRST.search(line)
    if found is None or line[:found.start()].strip():
        return ""
    plain = unicodedata.normalize("NFKD", found.group(0))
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
