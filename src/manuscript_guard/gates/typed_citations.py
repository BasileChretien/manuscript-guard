"""A citation typed as text, read where G2 finds its year unbound, so the hint can name the key.

A co-author who types "(Fictional, 2018)" in Word leaves a year that `import` merges as
text, and G2 then fails it as a number nobody bound. The generic hint told the author to bind
it with `{{results.<key>}}` or to declare it a convention, and the fix they needed was
`[@fictionalCohort2018]`. What fails does not change here: the year is still unbound and G2
still fails it. Only the hint does: it says the year may be a citation's, and names the key
of each work `references.bib` holds by that first author's family name from that year, as a
work the author may mean and not as the one they meant: neither the year's letter ("2021b")
nor a given name is compared. The hint G2 gave before follows it.

A name in `references.bib` is read as a reader sees it, TeX and accents folded as G7 folds
the names it compares (`gates.authors.name_words`): `{\\AA}ngstr{\\"o}m` is "Ångström" and
"Angstrom", `L{\\o}kke` is "Løkke" and "Lokke". A name holding TeX that reading does not know
is not said to be missing: the hint names its entry to look at before adding the work.
Where nothing matches, the hint never says the work is missing either, since a name can be
missed: it says to cite the work by its key, adding it to `references.bib` if it is not there.

The forms read are the author-year ones: "(Name, 2018)", "(Name 2018)", "(Name et al.,
2018)", "(Name & Other, 2018)", "(Name and Other, 2018)", each part of a group "(Name, 2018;
Other, 2019)", and the narrative "Name (2018)", "Name et al. (2018)", "Name and Other (2018)".
Each may hold a page after the year, as G7 reads one (`gates.cited_as_typed`), its spaces
made one: "(Name, 2018, p. 4)", "Name (2018, pp. 5-9)". A part may open with a lead-in and
its comma, "(e.g., Name, 2018)", "(see, e.g., Name, 2018)", from a fixed list (`_LEADS`),
one with a capital and no stop only before another, "(See, e.g., Name, 2018)", "(For a
review, see Name, 2018)", and one with a stop in any case, "(E.g., Name, 2018)"; a narrative
name may be possessive, "Name's (2018)", read without its "'s"; and LaTeX's tie,
`Name~(2018)` or `Name et~al. (2018)`, is read as a space where it stands between letters or
before the bracket (Basile, 2026-12-14). After a lead-in and its comma, a name with two
capitals or more is read only with a comma before its year, "(e.g., WHO, 2020)": "(e.g.,
SARS 2003)" and "(e.g., SARS-CoV 2003)" are short forms', as G14 reads them (Basile,
2026-12-14, rounds 1 to 3 of #1081).

A name is a word that opens with a capital, or with a letter of a script that has none,
Chinese, Japanese or Korean among them; a month is not one, so "(March, 2018)" is a date. A
name that opens with a lower-case letter, "(bell hooks, 2000)", is read only for G2's hint and
only where `references.bib` holds a work by that name from that year (`typed_in`), since a
lower-case word before a year is mostly no name: "(reports, 2018)".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard.said import say

if TYPE_CHECKING:
    from manuscript_guard.literature.names import Authors

#: A year a citation gives: four digits from 1800 to 2099, with a letter after where an
#: author has two works in one year.
_YEAR = re.compile(r"(?:18|19|20)\d\d[a-z]?")
_MONTHS = frozenset((
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
    "sept", "oct", "nov", "dec",
))  # fmt: skip
#: How far back a citation's names are looked for.
_BACK = 200
_AND = frozenset({"and", "&"})
#: A page or a range of them after a citation's year, as G7 reads one with its spaces made one
#: (`gates.cited_as_typed`): ", p. 5", ", pp. 5-7", any spaces after the comma and the stop, a
#: line break or a no-break space among them, LaTeX's tie (`p.~5`) or none.
_PAGE = re.compile(r",\s*pp?\.[\s~]*[A-Za-z]?\d+(?:[-\N{EN DASH}][A-Za-z]?\d+)?")
#: The words a citation's part may open with before a comma, passed over so the name after
#: them is read: "(e.g., Name, 2018)", "(see, e.g., Name, 2018)", "(for a review, see Name,
#: 2018)", with a stop in any case, "(E.g., Name, 2018)", and with a capital and no stop
#: before another, "(See, e.g., Name, 2018)". No other words are: a lower-case first author
#: is a name, "(bell hooks, Smith, 2000)" (Basile, 2026-12-14, rounds 1 to 3 of #1081).
_LEADS = frozenset((
    "e.g.", "e.g", "e. g.", "eg", "eg.", "i.e.", "i.e", "i. e.", "ie", "ie.", "see", "see also",
    "also see", "but see", "see e.g.", "see e.g", "cf.", "cf", "compare", "for example",
    "see for example", "for instance", "for a review", "for review", "reviewed in",
    "reviewed by",
))  # fmt: skip
#: LaTeX's tie, read as the space it prints where it stands between two letters, after an
#: abbreviation's stop, or before a bracket: `Name~(2018)`, `Name et~al.~(2018)`. A tilde
#: before or after a digit is not one: `H~2~O` is a subscript in Markdown.
_TIE = re.compile(r"(?<=[^\W\d_]|\.)~(?=[^\W\d_]|\()")
#: A possessive's ending on a narrative name: "Name's", "Jones'", "et al.'s".
_POSSESSIVE = re.compile(r"(?<=[\w.])['\N{RIGHT SINGLE QUOTATION MARK}]s?$")


@dataclass(frozen=True)
class Typed:
    """A citation typed as text: the first author's name as written, the year, and the words
    as they stand in the manuscript."""

    name: str
    year: str
    shown: str


def _flat(text: str) -> str:
    return " ".join(text.split())


def _is_name(word: str, lower: bool = False) -> bool:
    """A family name's word: letters, a hyphen or an apostrophe inside, opening with a capital
    or with a letter of a script that has none ("山田", "张"), and no month. With `lower`, it
    may open with a lower-case letter ("hooks")."""
    letters = word.replace("-", "").replace("'", "").replace("\N{RIGHT SINGLE QUOTATION MARK}", "")
    return (
        bool(letters)
        and letters.isalpha()
        and word[0].isalpha()
        and (lower or not word[0].islower())
        and word.rstrip(".").lower() not in _MONTHS
    )


def _narrated(words: list[str], lower: bool = False) -> str | None:
    """The first author's name in the words before "(2018)": the word before "et al.", the
    first of "Name and Other", "Name & Other" or "Name, Other and Third", else the last word;
    a possessive's "'s" left off the last word, "Name's" and "Name et al.'s"."""
    words = [*words[:-1], _POSSESSIVE.sub("", words[-1])]
    if words[-2:] in (["et", "al."], ["et", "al"]):
        words = words[:-2]
    else:
        # "and" one or two words before the bracket, a second author's name after it.
        ands = [at for at in range(max(1, len(words) - 3), len(words) - 1) if words[at] in _AND]
        if ands and _is_name(words[ands[-1] - 1].rstrip(","), lower):
            words = words[: ands[-1]]
            while len(words) > 1 and words[-2].endswith(",") and _is_name(words[-2][:-1], lower):
                words = words[:-1]
    name = words[-1].rstrip(",") if words else ""
    return name if _is_name(name, lower) else None


def _lead_in(piece: str, after: str) -> bool:
    """Whether the words before a comma are a lead-in of `_LEADS`: in lower case, or with a
    stop, which no surname holds, "E.g.,"; or with a capital where the words after the comma
    open with another lead-in, "See, e.g.,", "For a review, see Name", so that "(See, Smith,
    & Lee, 2010)" is See's (Basile, 2026-12-14, rounds 2 and 3 of #1081)."""
    words = _flat(piece)
    if words.lower() not in _LEADS:
        return False
    if not words[0].isupper() or "." in words:
        return True
    following = _flat(after).lower()
    return any(following == lead or following.startswith(f"{lead} ") for lead in _LEADS)


def _capitals(name: str) -> bool:
    """Whether a name has two capitals or more, as G14 reads a short form
    (`gates.language._may_be_defined`): "SARS", "SARS-CoV", "IgG", and "McDonald" too."""
    return sum(letter.isupper() for letter in name) >= 2


def _short_form(name: str, led: bool, rest: str) -> bool:
    """Whether a part's name is a short form's and no author's: two capitals or more after a
    lead-in, its year after it with no comma between, "e.g., SARS-CoV 2003", which G14 asks
    about (Basile, 2026-12-14, rounds 1 and 2 of #1081). "e.g., WHO, 2020" and "SARS 2003"
    are citations."""
    return led and _capitals(name) and not rest.rstrip().endswith(",")


def _bracketed(part: str, lower: bool = False) -> str | None:
    """The first author's name in a citation's part of a bracket: the last word before its
    first comma, "&", "and" or "et al.", so "see Fictional" is Fictional and "Van der Berg"
    is Berg, as a family name is compared. A lead-in and its comma are passed over where more
    follows that comma (`_lead_in`), "e.g., Fictional" and "see, e.g., Fictional"; after
    one, a name with two capitals needs a comma before its year (`_short_form`)."""
    pieces, led = part.split(","), False
    while len(pieces) > 1 and pieces[1].strip() and _lead_in(pieces[0], pieces[1]):
        pieces, led = pieces[1:], True
    rest = ",".join(pieces)
    first = re.split(r",|\s&\s|\sand\s|\set\s+al\b", f" {rest} ")[0].split()
    if not first or not _is_name(first[-1], lower) or _short_form(first[-1], led, rest):
        return None
    return first[-1]


def typed_citation(text: str, start: int, end: int, *, lower: bool = False) -> Typed | None:
    """The citation typed as text whose year is `text[start:end]`, or None where the number is
    not one. Only the year's own part of a group is read, so each year of "(Fictional, 2018;
    Other, 2019)" names its own author. With `lower`, a name may open with a lower-case
    letter, as `typed_in` reads one."""
    year = text[start:end]
    if not _YEAR.fullmatch(year):
        return None
    raw = text[max(0, start - _BACK) : start].replace("\x00", " ")
    # A tie stands between two characters that are not spaces, so the two flattened texts
    # are as long as each other: what is read is `plain`, what is shown is `before`.
    before, plain = _flat(raw), _flat(_TIE.sub(" ", raw))
    page = _PAGE.match(text, end)
    upto = page.end() if page else end
    after = text[upto : upto + 3].lstrip()
    if plain.endswith("(") and after.startswith(")"):
        # Narrative: Name (2018), Name (2018, p. 4).
        words = plain[:-1].split()[-6:]
        name = _narrated(words, lower) if words else None
        if name is None:
            return None
        at = plain.rfind(name, 0, len(plain) - 1)
        return Typed(name, year[:4], f"{before[at:]}{_flat(text[start:upto])})")
    opened, closed = plain.rfind("("), plain.rfind(")")
    if opened <= closed or after[:1] not in (")", ";"):
        return None
    cut = max(opened, plain.rfind(";")) + 1
    name = _bracketed(plain[cut:].strip(), lower)
    if name is None:
        return None
    return Typed(name, year[:4], f"{before[cut:].strip()} {_flat(text[start:upto])}")


def typed_in(text: str, start: int, end: int, works: Works) -> Typed | None:
    """The citation typed as text G2's hint reads at `text[start:end]`: `typed_citation`'s,
    and else one whose name opens with a lower-case letter, "(bell hooks, 2000)", where
    `references.bib` holds a work by that name from that year (Basile, 2026-12-14). A
    lower-case word before a year is mostly no name, "(reports, 2018)", and where nothing
    matches the hint stays the one G2 gave before."""
    typed = typed_citation(text, start, end)
    if typed is not None:
        return typed
    loose = typed_citation(text, start, end, lower=True)
    return loose if loose is not None and keys_for(loose, works) else None


def _fold(name: str) -> str:
    """A family name's last word as two are compared, read as G7 reads the names it compares
    (`gates.authors.name_words`): TeX read as the letters it prints, then accents, case and
    the letters of their own folded to what a reader types, "Løkke" as "lokke"."""
    from manuscript_guard.gates.authors import name_words

    words = name_words(name)
    return words[-1] if words else ""


def _unread(family: str) -> bool:
    """Whether a `.bib` family name holds TeX that `_fold` does not read, which it would leave
    out: a command that is neither a letter, an accent nor a wrapper it knows (`{\\IJ}ssel`),
    or a backslash left over."""
    from manuscript_guard.gates import lookups

    text = family.replace("{", "").replace("}", "")
    for found in lookups._COMMAND.finditer(text):
        name = found.group(1)
        if name[0] not in lookups._ACCENTS and not any(map(name.startswith, lookups._KNOWN)):
            return True
    return "\\" in lookups._SIGN.sub("", lookups._COMMAND.sub("", text))


@dataclass(frozen=True)
class Works:
    """`references.bib`'s keys by first author and year, as `_fold` and four digits, by year
    the keys of the works whose first author's name holds TeX `_fold` does not read, and each
    key found by first author with all the work's authors and its title
    (`gates.cited_as_typed`)."""

    keys: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    unread: dict[str, list[str]] = field(default_factory=dict)
    people: dict[str, Authors] = field(default_factory=dict)
    titles: dict[str, str] = field(default_factory=dict)


def works_by(path: Path) -> Works:
    """The works of `references.bib` as the hint looks for them, its first author's name read
    as `literature.names` reads an author field. An unreadable file holds none: the hint then
    says to cite the work by its key."""
    from manuscript_guard.literature.bibfile import read_entries
    from manuscript_guard.literature.names import cited

    try:
        entries = read_entries(path, braces=True) if path.is_file() else {}
    except (OSError, ValueError):
        return Works()
    found: dict[tuple[str, str], list[str]] = {}
    unread: dict[str, list[str]] = {}
    authors: dict[str, Authors] = {}
    titles: dict[str, str] = {}
    for key, fields in entries.items():
        year = re.search(r"\d{4}", fields.get("year") or fields.get("date") or "")
        written = cited(fields.get("author") or fields.get("editor") or "")
        people = written.names
        if not year or not people or not people[0].family:
            continue
        if _unread(people[0].family):
            unread.setdefault(year.group(), []).append(key)
        elif family := _fold(people[0].family):
            found.setdefault((family, year.group()), []).append(key)
            authors[key] = written
            titles[key] = fields.get("title") or ""
    return Works({where: sorted(keys) for where, keys in found.items()},
                 {year: sorted(keys) for year, keys in unread.items()}, authors,
                 titles)  # fmt: skip


def keys_for(typed: Typed, works: Works) -> list[str]:
    """The keys of the works `typed` may be: its first author's family name and its year."""
    return works.keys.get((_fold(typed.name), typed.year), [])


def hint(typed: Typed, works: Works, *, latex: bool, otherwise: str) -> str:
    """What G2 says of the year of a citation typed as text: that it may be one, and the key
    of each work in `references.bib` by that family name from that year, which the author may
    mean, not the one they meant. A capitalised word before a year need not be an author
    ("Japan (2018)"), so `otherwise`, the hint G2 gave before, follows in every case."""

    def cite(key: str) -> str:
        return f"\\cite{{{key}}}" if latex else f"[@{key}]"

    def listed(keys: list[str]) -> str:
        return say("{keys} and {last}", keys=[cite(key) for key in keys[:-1]],
                   last=cite(keys[-1])) if len(keys) > 1 else cite(keys[0])  # fmt: skip

    keys = keys_for(typed, works)
    if len(keys) == 1:
        return say(
            'if this is a citation typed as text, "{text}", references.bib holds a work by '
            "{name} from {year}: if it is the one meant, cite it with its key, {cite}, in place "
            "of the typed text. Otherwise, {otherwise}",
            text=typed.shown,
            name=typed.name,
            year=typed.year,
            cite=cite(keys[0]),
            otherwise=otherwise,
        )
    if keys:
        return say(
            'if this is a citation typed as text, "{text}", references.bib holds {count} works '
            "by {name} from {year}, {cites}: if one of them is the work meant, cite it with its "
            "key in place of the typed text. Otherwise, {otherwise}",
            text=typed.shown,
            count=len(keys),
            name=typed.name,
            year=typed.year,
            cites=listed(keys),
            otherwise=otherwise,
        )
    unread = works.unread.get(typed.year, [])
    if unread:
        return say(
            'if this is a citation typed as text, "{text}", cite the work with its key, {cite}, '
            "in place of the typed text; the name of {cites}, from {year}, holds TeX this check "
            "does not read, so look there before adding the work to references.bib. Otherwise, "
            "{otherwise}",
            text=typed.shown,
            cite=cite("key"),
            cites=listed(unread),
            year=typed.year,
            otherwise=otherwise,
        )
    return say(
        'if this is a citation typed as text, "{text}", cite it with its key from '
        "references.bib, {cite}, in place of the typed text, adding the work there first if it "
        "is not yet in it (sync-bib reads it from Zotero). Otherwise, {otherwise}",
        text=typed.shown,
        cite=cite("key"),
        otherwise=otherwise,
    )
