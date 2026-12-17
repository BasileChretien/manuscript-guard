"""What the audit read of a PDF, scored against the key its PDF prints, for `tools/reading.py`.

A paper's score is counts, so that papers add up: for each part of what is read, how many the
key holds that the PDF prints, how many of those the audit read, and how many it read right.
Where it read one wrong or not at all, the paper's `causes` say why, each a short phrase of
its own, so that the same cause in two papers counts twice (docs/corpus.md, "What is read of
a PDF").
"""

from __future__ import annotations

import collections
import re
import unicodedata
from dataclasses import dataclass, field
from itertools import pairwise

from reading_key import Key, Reference, held, runs, shingles, squeezed, tokens, unbroken
from reading_printed import CLOSE, LEAST_TITLE, Entry, Printed

#: A list is read whole where this share of the entries the PDF prints stand in it.
WHOLE = 0.9
#: The kinds of work, as the XML's `publication-type` names them, whose title `audit --lookup`
#: searches for: a web page, a report or a law it is right to leave alone.
TITLED = frozenset({"journal", "article", "periodical", "book", "confproc", "chapter"})
#: What the scores count, in the order the tables give them: each a pair, how many the PDF
#: prints and how many of them were read, or read right.
COUNTS = (
    "entries", "in_list", "told_apart", "numbered_right",
    "dois", "dois_read", "dois_with_entry", "pmids", "pmids_read", "pmids_with_entry",
    "titles", "titles_right", "titles_among", "titles_wrong", "years", "years_right",
    "surnames", "surnames_right", "volumes", "volumes_in_entry", "first_pages",
    "first_pages_in_entry", "headings", "headings_found", "named", "named_found",
    "headings_extra", "displays", "displays_found", "displays_extra", "cited", "cited_read",
    "cited_extra", "dropped_dois", "dropped_titles", "dropped_pmids",
    "prose_words", "prose_apart", "abstract_words", "abstract_read", "abstract_said",
    "abstract_more", "garbled_words", "garbled_held", "publisher_words", "publisher_held",
    "tabled_words", "cell_pairs", "cells_joined",
)  # fmt: skip
#: Words in a row that the XML does not hold, at least, that count as read apart from it:
#: fewer are a word the PDF breaks otherwise than the XML spells it, a symbol, a formula.
RUN = 4
#: The parts of what G14 reads that are the paper's text (`reading_probe._part`): the rest
#: it reads otherwise (the title page, the reference list, a display, a running line, a
#: keywords line) or not at all.
TEXT_PARTS = frozenset({"abstract", "beside", "main"})
#: How the causes of what is read as the text open, which the report lists apart from the
#: others: they reach most papers, and would push the reference list's causes out of its tables.
OF_THE_TEXT = ("read as the text: ", "read under the Abstract: ", "the Abstract's words read ")
#: Where else a stretch of the Abstract's words may have been read, by the part it stands in.
READ_AS = {"title page": "on the title page", "main": "as the main text",
           "beside": "as another Abstract", "display": "as a table or a figure",
           "references": "as the reference list", "running": "as a running line",
           "undue": "as a keywords line or a statement",
           "garbled": "on a line passed over as a maths font read wrongly",
           "publisher": "as the publisher's matter"}  # fmt: skip
#: The characters a maths font's glyphs come out as where the PDF gives them other
#: characters' codes: "\u00f0" and "\u00de" for round brackets, "\u00bd" for a square one,
#: "\u00e6" and "\u00c6" for angle brackets, so "(4)" reads "\u00f04\u00de".
MATHS = frozenset("\u00f0\u00de\u00bd\u00e6\u00c6")
#: How many of them a line holds, a control character counted with them (no text prints
#: one), at least, where its words read apart are counted as a maths font read wrongly.
MATHS_LEAST = 2
#: The cause of words read apart where most of them stand on such lines.
MISREAD = "a maths font read wrongly"


@dataclass
class Score:
    """One paper's counts and causes."""

    slug: str
    journal: str = ""
    publisher: str = ""
    style: str = ""
    order: str = ""
    number_form: str = ""
    template: str = ""
    cites: str = ""
    #: "" where scored; else why the paper was not: no key, nothing read, no list printed.
    refused: str = ""
    list_found: bool = False
    list_whole: bool = False
    told: bool = False
    counts: collections.Counter = field(default_factory=collections.Counter)
    causes: collections.Counter = field(default_factory=collections.Counter)

    def as_dict(self) -> dict:
        return {"slug": self.slug, "journal": self.journal, "publisher": self.publisher,
                "style": self.style, "order": self.order, "number_form": self.number_form,
                "template": self.template, "cites": self.cites, "refused": self.refused,
                "list_found": self.list_found, "list_whole": self.list_whole,
                "told": self.told, "counts": dict(self.counts),
                "causes": dict(self.causes)}  # fmt: skip


def score(slug: str, key: Key, printed: Printed, probe: dict | None) -> Score:
    """The score of one paper: what `probe` read against what of `key` is `printed`."""
    found = Score(slug, key.journal, key.publisher, cites=key.cites)
    found.style, found.order, found.number_form = (printed.style, printed.order,
                                                   printed.number_form)  # fmt: skip
    found.template = printed.style.partition("(")[2].rstrip(")")
    read = (probe or {}).get("reference_list")
    if not isinstance(read, dict) or "unreadable" in read:
        found.refused = "the audit read nothing of it" if not isinstance(read, dict) else (
            f"the audit could not read it: {'; '.join(read['unreadable'])[:200]}")
        return found
    entries = [one for one in printed.entries if one.printed]
    if not entries:
        found.refused = "its PDF prints no entry of the XML's list"
        return found
    _dropped(found, key, printed)
    _references(found, entries, read)
    _headings(found, key, printed, read, (probe or {}).get("names") or [])
    _displays(found, printed, (probe or {}).get("displays"))
    _cited(found, key, read)
    _prose(found, key, printed, (probe or {}).get("prose"))
    return found


def _dropped(found: Score, key: Key, printed: Printed) -> None:
    """How many of the XML's values the PDF does not print, which nothing is scored on, of
    those it could: every DOI and PMID, and every title an entry can be found by (twelve
    letters or more, no formula)."""
    shown = {one.reference.place: one.values for one in printed.entries}
    for reference in key.references:
        values = shown.get(reference.place, frozenset())
        title = len(squeezed(reference.title)) >= LEAST_TITLE and not reference.formula
        for name, there in (("doi", bool(reference.doi)), ("pmid", bool(reference.pmid)),
                            ("title", title)):
            found.counts[f"key_{name}s"] += there
            found.counts[f"dropped_{name}s"] += there and name not in values


# --- the reference list ------------------------------------------------------------------


def _marks(reference: Reference, values: frozenset) -> list[str]:
    """What an entry of the audit's is told to hold `reference` by, of what the PDF prints:
    its title, its own wording's start, its DOI."""
    title = squeezed(reference.title)
    marks = [title] if "title" in values and len(title) >= LEAST_TITLE else []
    said = squeezed(reference.said)
    if len(said) >= 2 * LEAST_TITLE:
        marks.append(said[:48])
    if reference.doi and "doi" in values:
        marks.append(squeezed(reference.doi))
    return marks


def _holds(text: str, reference: Reference, values: frozenset) -> str | None:
    """The mark of `reference` that `text`, an entry the audit read, holds, or else "by its
    parts" where its author, volume and first page all stand in it."""
    letters = squeezed(text)
    for mark in _marks(reference, values):
        if mark in letters:
            return mark
    words = set(tokens(text))
    parts = [*tokens(reference.surname)[:1], *tokens(reference.volume),
             *tokens(reference.first_page)]  # fmt: skip
    if len(parts) >= 3 and set(parts) <= words:
        return "by its parts"
    return None


def _in_list(listed: str, reference: Reference, values: frozenset) -> bool:
    """Whether the list the audit read holds `reference`: one of its marks, or its first author
    with its volume and first page within `CLOSE` words after, as an untitled entry is found
    in the PDF's text; not its parts strewn over other entries."""
    letters = squeezed(listed)
    if any(mark in letters for mark in _marks(reference, values)):
        return True
    surname = tokens(reference.surname)[:1]
    volume, page = tokens(reference.volume), tokens(reference.first_page)
    if not surname or not volume or not page:
        return False
    words = tokens(listed)
    return any(word == surname[0] and {*volume, *page} <= set(words[at: at + CLOSE])
               for at, word in enumerate(words))  # fmt: skip


def _references(found: Score, entries: list, read: dict) -> None:
    counts, causes = found.counts, found.causes
    found.list_found = not read.get("note")
    found.told = bool(read.get("entries"))
    listed = read.get("list") or ""
    in_list = [one for one in entries if _in_list(listed, one.reference, one.values)]
    counts["entries"] += len(entries)
    counts["in_list"] += len(in_list)
    found.list_whole = found.list_found and len(in_list) >= WHOLE * len(entries)
    if not found.list_found:
        causes[f"no list: {_said(read.get('note', ''))}"] += 1
    elif not found.list_whole:
        causes["the list read holds under 90% of the entries printed"] += 1
    if found.list_found and not found.told:
        causes["entries not told apart: " + _untold(read.get("untold", ""), found.number_form,
                                                    read.get("untold_lines") or [])] += 1
    owners = _owners(entries, read.get("entries") or [])
    all_dois = {_doi(one) for one in read.get("dois") or []}
    unsent = {_doi(one) for one in read.get("unsent") or []}
    all_pmids = set(read.get("pmids") or [])
    for one in entries:
        reference, values = one.reference, one.values
        owner = owners.get(reference.place)
        entry = owner if isinstance(owner, dict) else None
        counts["told_apart"] += entry is not None
        if found.told and entry is None:
            causes[f"entry not told apart: {owner or 'in no entry read'}"] += 1
        if entry is not None and reference.number is not None and found.number_form != "none":
            counts["numbered"] += 1
            counts["numbered_right"] += entry["number"] == reference.number
        _identifier(found, "doi", reference.doi, values, (all_dois, unsent, listed),
                    {_doi(d) for d in entry["dois"]} if entry else set())  # fmt: skip
        _identifier(found, "pmid", reference.pmid, values, (all_pmids, set(), listed),
                    set(entry["pmids"]) if entry else set())  # fmt: skip
        if entry is not None:
            _entry_values(found, reference, values, entry)


def _owners(entries: list, read: list[dict]) -> dict[int, dict | str]:
    """For each entry the PDF prints, the one entry of the audit's that holds it and none
    else; or, where there is none such, why: "merged with another", "split over two"."""
    holding: dict[int, list[int]] = collections.defaultdict(list)
    held: dict[int, list[tuple[int, str]]] = collections.defaultdict(list)
    for at, entry in enumerate(read):
        for one in entries:
            mark = _holds(entry["text"], one.reference, one.values) or _by_number(entry, one)
            if mark is not None:
                holding[one.reference.place].append(at)
                held[at].append((one.reference.place, mark))
    for at, places in held.items():
        # A title another's holds, "Obesity" in "Obesity in children", is that one's only.
        held[at] = [(place, mark) for place, mark in places
                    if not any(mark != other and mark in other for _p, other in places)]
    owners: dict[int, dict | str] = {}
    for one in entries:
        place = one.reference.place
        mine = [at for at in holding.get(place, []) if place in {p for p, _m in held[at]}]
        if len(mine) == 1 and len(held[mine[0]]) == 1:
            owners[place] = read[mine[0]]
        elif len(mine) == 1:
            owners[place] = "merged with another"
        elif len(mine) > 1:
            owners[place] = "split over two or more"
    return owners


def _by_number(entry: dict, one: Entry) -> str | None:
    """"by its number" where the audit's entry has the number of the key's, and its first
    author and its year stand in it: an entry with no first page in the XML (PLoS ONE's), and
    a title the audit's text holds otherwise than the page prints it."""
    reference = one.reference
    if entry["number"] is None or entry["number"] != reference.number:
        return None
    wanted = [*tokens(reference.surname)[:1], *tokens(reference.year)]
    return "by its number" if len(wanted) == 2 and set(wanted) <= set(tokens(entry["text"])) \
        else None


def _doi(said: str) -> str:
    return said.strip().rstrip(".,;").lower()


#: What may stand inside an identifier as a PDF sets it: a space, a line's end, a soft hyphen,
#: and the zero-width spaces Springer sets after each of a DOI's stops.
_INVISIBLE = "\N{ZERO WIDTH SPACE}\N{ZERO WIDTH NON-JOINER}\N{WORD JOINER}\N{SOFT HYPHEN}"
_INSIDE = rf"[\s{_INVISIBLE}]*"


def _identifier(found: Score, kind: str, value: str, values: frozenset,
                read: tuple[set, set, str], own: set) -> None:  # fmt: skip
    """One DOI or PMID the PDF prints: read anywhere in the list, read with its entry, or why
    not. `read` is every one the audit read, those it held back, and its list's text."""
    if not value or kind not in values:
        return
    anywhere, unsent, listed = read
    value = _doi(value) if kind == "doi" else value
    counts, causes = found.counts, found.causes
    counts[f"{kind}s"] += 1
    counts[f"{kind}s_read"] += value in anywhere or value in own
    counts[f"{kind}s_with_entry"] += value in own
    if value in own or value in anywhere and not found.told:
        return
    if value in anywhere:
        causes[f"{kind} read, not with its entry"] += 1
    elif value in unsent:
        causes[f"{kind} held back whole: it ends a line its entry goes on after"] += 1
    elif any(value.startswith(one) and one != value for one in anywhere | unsent):
        cut = [one for one in anywhere | unsent if value.startswith(one) and one != value]
        if any(value.startswith(one) for one in unsent):
            causes[f"{kind} cut short at a line's end, held back"] += 1
        elif any(_ends_a_line(one, listed) for one in cut):
            causes[f"{kind} cut short at a line's end, looked up as one that may run on"] += 1
        else:
            causes[f"{kind} cut short within its line"] += 1
    elif any(one.startswith(value) and one != value for one in anywhere):
        causes[f"{kind} run on into what follows"] += 1
    else:
        causes[f"{kind} printed, not read: {_set_in(value, listed)}"] += 1


def _ends_a_line(said: str, listed: str) -> bool:
    """Whether `said` stands at the end of a line of the list's text, a stop after it or not."""
    return re.search(re.escape(said) + rf"[.{_INVISIBLE}]?[ \t]*\n", listed,
                     re.IGNORECASE) is not None


def _set_in(value: str, listed: str) -> str:
    """How an identifier the audit did not read stands in its list's text."""
    if value in listed.lower():
        return "it stands whole in the list"
    found = re.search(_INSIDE.join(map(re.escape, value)), listed, re.IGNORECASE)
    if found is None:
        return "not in the list read"
    if any(one in found.group(0) for one in _INVISIBLE):
        return "zero-width spaces inside it"
    return "a space or a line's end inside it"


def _entry_values(found: Score, reference: Reference, values: frozenset, entry: dict) -> None:
    counts, causes = found.counts, found.causes
    words = set(tokens(entry["text"]))
    for name, value in (("volumes", reference.volume), ("first_pages", reference.first_page)):
        if value and name[:-1] in values:
            counts[name] += 1
            counts[f"{name}_in_entry"] += set(tokens(value)) <= words
    if "title" in values and reference.kind in TITLED:
        counts["titles"] += 1
        said, wanted = squeezed(entry["title"] or ""), squeezed(reference.title)
        if wanted not in squeezed(entry["text"]):
            causes["title not whole in the entry's text as the audit read it"] += 1
        elif said == wanted:
            counts["titles_right"] += 1
        elif wanted in {squeezed(one) for one in entry["titles"]}:
            counts["titles_among"] += 1
            causes["title right only as a longer reading"] += 1
        elif entry["title"] is None:
            causes[f"title not read: {_kind(entry)}"] += 1
        else:
            counts["titles_wrong"] += 1
            causes[f"title read wrong: {_wrong(said, wanted)}"] += 1
    if entry["title"] is None:
        return
    if reference.year and "year" in values:
        counts["years"] += 1
        counts["years_right"] += str(entry["year"]) == reference.year
    if reference.surname and "surname" in values:
        counts["surnames"] += 1
        counts["surnames_right"] += squeezed(entry["family"] or "") == squeezed(reference.surname)


def _kind(entry: dict) -> str:
    kind = entry.get("kind") or "not sorted"
    if kind in ("article", "book", "chapter", "conference", "venue"):
        return f"sorted as {kind}, its title not found"
    return "not sorted as a work with a title" if kind == "not sorted" else f"sorted as {kind}"


def _wrong(said: str, wanted: str) -> str:
    if wanted in said:
        return "the title and more"
    if said and wanted.endswith(said) and len(wanted) - len(said) <= 20:
        return "the title less a word or two before it, which the XML may tag as the title's"
    if said in wanted:
        return "part of the title"
    if said and wanted.startswith(said[:12]):
        return "the title's start, then other words"
    return "other words"


def _said(note: str) -> str:
    """A note of the audit's cut to its kind, so that papers share it."""
    return re.sub(r"\d+", "#", note.split(",")[0])[:80] or "none said"


def _untold(why: str, number_form: str, lines: list[str]) -> str:
    """Why the entries were not told apart, as a kind, with how the PDF numbers them, and for
    a number skipped what the line that skips it is: `lines` are it and the line before."""
    if "first entry carries no number" in why:
        return f"its first line holds no number (entries numbered: {number_form or 'not read'})"
    if "numbers go from" in why:
        before, line = lines[:2] if len(lines) >= 2 else ("", "")
        if _WRAPPED.search(before.strip()):
            return "a number skipped: a DOI or a link wrapped onto a line that opens with digits"
        if _ALONE.fullmatch(line):
            return "a number skipped: an entry's number alone on its line"
        return "a number skipped: an entry broken over a column or a page, or another cause"
    if "more than one" in why:
        return "an entry holds two DOIs or two PMIDs"
    return _said(why)


#: A line that ends inside a DOI or a link; a line that holds an entry's number alone.
_WRAPPED = re.compile(rf"(?:doi|10\.\d{{4,9}}/|https?:)[^\s]*[.{_INVISIBLE}]?$", re.IGNORECASE)
_ALONE = re.compile(r"\s*\[?\d{1,3}[.)\]]?\s*")


# --- headings, displays and citations ----------------------------------------------------


_NUMBER = re.compile(r"\s*(?:\d{1,2}(?:\.\d{1,2})*\.?|[IVX]{1,5}\.|[A-Z]\.)\s+")


def _headings(found: Score, key: Key, printed: Printed, read: dict, names: list[str]) -> None:
    counts, causes = found.counts, found.causes
    read_titles = {squeezed(_NUMBER.sub("", one, count=1)) for one in read.get("headings") or []}
    named = {squeezed(one) for one in names}
    seen: set[str] = set()
    for heading in key.headings:
        title = squeezed(heading.title)
        if heading.depth != 1 or title in seen or title not in printed.headings:
            continue
        seen.add(title)
        counts["headings"] += 1
        counts["headings_found"] += title in read_titles
        if title in named:
            counts["named"] += 1
            counts["named_found"] += title in read_titles
            if title not in read_titles:
                causes[f"heading named, not found: {printed.headings[title]}"] += 1
    every = {squeezed(one.title) for one in key.headings}
    counts["headings_extra"] += len(read_titles - every)


def _displays(found: Score, printed: Printed, read: dict | None) -> None:
    if not isinstance(read, dict):
        return
    legends = {(kind, number) for kind, number in read.get("legends") or []}
    found.counts["displays"] += len(printed.displays)
    found.counts["displays_found"] += len(printed.displays & legends)
    found.counts["displays_extra"] += len(legends - printed.displays)
    if read.get("unread") and printed.displays:
        found.causes["displays not read: lines not rebuilt into paragraphs"] += 1


def _cited(found: Score, key: Key, read: dict) -> None:
    """The entries the text cites by bracketed number, where the list numbers its entries."""
    numbers = {one.place: one.number for one in key.references}
    if key.cites != "bracketed" or None in numbers.values():
        return
    wanted = {numbers[place] for place in key.cited}
    said = set(read.get("cited") or [])
    found.counts["cited"] += len(wanted)
    found.counts["cited_read"] += len(wanted & said)
    found.counts["cited_extra"] += len(said - wanted)


# --- what is read as the text -------------------------------------------------------------


def _prose(found: Score, key: Key, printed: Printed, read: list | None) -> None:
    """The words G14 reads as the paper's text that the XML's text does not hold, a run of
    `RUN` or more at a time, each run with where the XML holds it; and the Abstract's words
    read under the Abstract (`_abstract`)."""
    if not isinstance(read, list):
        return
    lined = [(part, *_lined(said)) for part, said in read
             if isinstance(part, str) and isinstance(said, str)]  # fmt: skip
    stretches = [(part, words) for part, words, _misread in lined]
    text = shingles(tokens(key.text))
    places = _places(key)
    tables = Tables.of(key)
    for part, words, misread in lined:
        if part in ("garbled", "publisher"):
            found.counts[f"{part}_words"] += len(words)
            found.counts[f"{part}_held"] += sum(held(words, text))
        if part == "display":
            tables.joined(found, words)
        if part not in TEXT_PARTS:
            continue
        found.counts["prose_words"] += len(words)
        found.counts["tabled_words"] += tables.read_as_text(words)
        for start, end in runs(held(words, text), RUN):
            found.counts["prose_apart"] += end - start
            where = (MISREAD if 2 * sum(misread[start:end]) > end - start
                     else _where(words[start:end], places))  # fmt: skip
            found.causes[f"read as the text: {where}"] += 1
    _abstract(found, key, printed, stretches, [("the XML's text", text), *places])


@dataclass
class Tables:
    """What the XML's tables hold, to tell what of them is read as the text and what is read
    in a display joined across their cells."""

    #: The runs of words of the text less the tables' cells, and of the tables' cells, row by
    #: row and each cell apart.
    untabled: frozenset
    tabled: frozenset
    #: The words some cell holds, and each two words one cell holds side by side.
    words: frozenset[str]
    pairs: frozenset[tuple[str, str]]

    @classmethod
    def of(cls, key: Key) -> Tables:
        cells = [tokens(cell) for cell in key.cells]
        return cls(shingles(tokens(key.untabled)),
                   shingles(tokens(key.tables)).union(*(shingles(cell) for cell in cells)),
                   frozenset(word for cell in cells for word in cell),
                   frozenset(pair for cell in cells for pair in pairwise(cell)))  # fmt: skip

    def read_as_text(self, words: list[str]) -> int:
        """How many of `words`, read as the text, only the tables' cells hold: in a run of
        `RUN` or more the text less the cells does not hold, the words the cells hold."""
        return sum(sum(held(words[start:end], self.tabled))
                   for start, end in runs(held(words, self.untabled), RUN))  # fmt: skip

    def joined(self, found: Score, words: list[str]) -> None:
        """Each two words read side by side in a paragraph of a display that cells hold
        (`cell_pairs`), and of them those no one cell holds side by side (`cells_joined`):
        two cells read as one."""
        for pair in pairwise(words):
            if pair[0] in self.words and pair[1] in self.words:
                found.counts["cell_pairs"] += 1
                found.counts["cells_joined"] += pair not in self.pairs


def misread(line: str) -> int:
    """How many characters of `line` a maths font read wrongly gives: its glyphs as letters
    of another script (`MATHS`), and the control characters, which no text prints."""
    return sum(char in MATHS or (unicodedata.category(char) == "Cc" and not char.isspace())
               for char in line)  # fmt: skip


def _lined(said: str) -> tuple[list[str], list[bool]]:
    """The words of `said` (`tokens`, a word a line's end breaks made one), each with whether
    the line it stands on holds `MATHS_LEAST` or more characters a maths font read wrongly
    gives (`misread`)."""
    words: list[str] = []
    misreads: list[bool] = []
    for line in unbroken(said).split("\n"):
        found = tokens(line)
        words += found
        misreads += [misread(line) >= MATHS_LEAST] * len(found)
    return words, misreads


def of_the_text(cause: str) -> bool:
    """Whether `cause` is one of what is read as the text (`OF_THE_TEXT`)."""
    return cause.startswith(OF_THE_TEXT)


def _places(key: Key) -> list[tuple[str, frozenset]]:
    """Where the XML holds what is not its text, each with its runs of words."""
    return [(where, shingles(tokens(said))) for where, said in (
        ("a box", key.boxes), ("a statement the XML keeps in its front matter", key.statements),
        ("the XML's front matter", key.front), ("the XML's reference list", key.listed),
        ("a text apart in the XML", key.apart))]


def _where(words: list[str], places: list[tuple[str, frozenset]],
           nowhere: str = "nowhere in the XML") -> str:  # fmt: skip
    """The place that holds the most of `words`, the first of two that hold as many; `nowhere`
    where none holds any."""
    best, most = nowhere, 0
    for where, grams in places:
        count = sum(held(words, grams))
        if count > most:
            best, most = where, count
    return best


def _abstract(found: Score, key: Key, printed: Printed, stretches: list,
              places: list[tuple[str, frozenset]]) -> None:  # fmt: skip
    """The Abstract's words read under the audit's Abstract, where the PDF prints it, each
    stretch of them read elsewhere with where; and the words read under it that the XML's
    Abstract does not hold, each stretch with where the XML holds it."""
    said = [words for part, words in stretches if part == "abstract"]
    own = shingles(tokens(key.abstract))
    for words in said:
        found.counts["abstract_said"] += len(words)
        for start, end in runs(held(words, own), RUN):
            found.counts["abstract_more"] += end - start
            found.causes[f"read under the Abstract: {_where(words[start:end], places)}"] += 1
    if not printed.abstract:
        return
    wanted = tokens(key.abstract)
    under = frozenset().union(*(shingles(words) for words in said))
    missed = runs(held(wanted, under), RUN)
    found.counts["abstract_words"] += len(wanted)
    found.counts["abstract_read"] += len(wanted) - sum(end - start for start, end in missed)
    elsewhere = [(READ_AS[part], frozenset().union(*(shingles(words) for one, words in stretches
                                                     if one == part)))
                 for part in READ_AS]  # fmt: skip
    for start, end in missed:
        where = _where(wanted[start:end], elsewhere, "not at all")
        found.causes[f"the Abstract's words read {where}"] += 1
