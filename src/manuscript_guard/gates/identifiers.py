"""G7, offline: each reference's identifiers are well formed, and its fields are there.

What can be known of `references.bib` without asking anyone: whether a DOI has the shape of
one, a PMID is digits, a PMCID is "PMC" and digits, an ISBN's check digit is right, an arXiv
identifier has one of its two forms, and whether an entry has the fields its type needs to be
printed (an article its journal, a thesis its school), or takes them from the entry its
`crossref` names, and whether a title is in Title Case with its words locked in braces, which
a style in sentence case cannot lower (`literature/title_case.py`). It runs in CI, needs no
network and reads the committed file, so it means the same on every machine.

Whether a well-formed DOI is registered, names the work the entry describes, or has been
retracted is another question, for a lookup that records what it found.
"""

from __future__ import annotations

import re

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, WARN, Finding, Report
from manuscript_guard.literature.bibfile import read_entries
from manuscript_guard.literature.title_case import locked_words
from manuscript_guard.said import Said, ored, say

GATE = "G7"
BIB_FILE = "references.bib"

#: A DOI as Crossref and DataCite issue them: the directory "10.", a registrant code of
#: four to nine digits (dotted subcodes allowed), a slash, and a suffix with no space.
_DOI = re.compile(r"10\.\d{4,9}(?:\.\d+)*/\S+")
#: What a DOI is often written with: a scheme, with its colon or a space after it, a
#: resolver, with its scheme or without and with `www.` or `dx.` (round 1 of #249), a
#: trailing stop. The resolver is tried first, so that the "doi" of "doi.org/" is not taken
#: for the scheme; "doi10." has lost its colon and is left as it is (round 1 of #345).
_DOI_DRESSING = re.compile(
    r"^(?:(?:https?://)?(?:www\.|dx\.)?doi\.org/|doi(?:\s*:\s*|\s+))", re.IGNORECASE
)
_PMID = re.compile(r"\d{1,9}")
_PMCID = re.compile(r"PMC\d{1,9}", re.IGNORECASE)
#: arXiv's two forms: "2101.01234v2" since 2007, "hep-th/9901001" before.
_ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z][a-z.-]*(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?")

#: The fields an entry of each type needs in both formats a `.bib` file is written in: what
#: BibTeX's standard styles require (btxdoc, "Entry Types") and BibLaTeX's also require (its
#: manual, section 2.1.1), under either's name. `sync-bib` writes BibLaTeX, and BibLaTeX asks
#: no publisher of a book or a collection's chapter and no note of an unpublished work, so
#: those are not required here. Each tuple is one field, any of whose names will do. A book
#: or a part of one with editors and no author passes, as BibTeX has it, though BibLaTeX asks
#: for an author (round 2 of #249).
REQUIRED: dict[str, tuple[tuple[str, ...], ...]] = {
    "article": (("author",), ("title",), ("journal", "journaltitle"), ("year", "date")),
    "book": (("author", "editor"), ("title",), ("year", "date")),
    "inbook": (("author", "editor"), ("title",), ("year", "date")),
    "incollection": (("author",), ("title",), ("booktitle",), ("year", "date")),
    "inproceedings": (("author",), ("title",), ("booktitle",), ("year", "date")),
    "conference": (("author",), ("title",), ("booktitle",), ("year", "date")),
    "mastersthesis": (("author",), ("title",), ("school", "institution"), ("year", "date")),
    "phdthesis": (("author",), ("title",), ("school", "institution"), ("year", "date")),
    "techreport": (("author",), ("title",), ("institution",), ("year", "date")),
    "proceedings": (("title",), ("year", "date")),
    "manual": (("title",),),
    "booklet": (("title",),),
    "unpublished": (("author",), ("title",)),
}  # fmt: skip


#: A character a `.bib` file escapes for TeX, `10.1000/abc\_def`: the character is the DOI's.
_TEX_ESCAPED = re.compile(r"\\([_%&#$])")
#: A printable ASCII character a resolver's link encodes, `%28` for `(`; one outside ASCII,
#: whose bytes a single escape does not make, stays as written.
#: Only a printed character other than a space: `%20` read as a space, a DOI written with
#: one was called malformed (round 1 of #452), and `%7F` is no character that prints.
_PERCENT_ENCODED = re.compile(r"%(2[1-9A-Fa-f]|[3-6][0-9A-Fa-f]|7[0-9A-Ea-e])")


def normal_doi(written: str) -> str:
    """A DOI without the scheme, the resolver or the stop it is often written with, and as
    it is registered: a TeX escape, `\\_`, read as the character, and a resolver link's
    `%28` as `(`. Compared as written, one work cited under two keys was not found, and a
    PDF named for the DOI was looked for under `10.1000_abc__def`."""
    doi = _DOI_DRESSING.sub("", written.strip()).rstrip(".").strip()
    doi = _TEX_ESCAPED.sub(r"\1", doi)
    return _PERCENT_ENCODED.sub(lambda found: chr(int(found.group(1), 16)), doi)


def isbn_valid(written: str) -> bool:
    """Whether an ISBN-10 or ISBN-13, hyphens and spaces aside, has the right check digit."""
    digits = re.sub(r"[\s-]", "", written).upper()
    if re.fullmatch(r"\d{9}[\dX]", digits):
        total = sum((10 - at) * (10 if d == "X" else int(d)) for at, d in enumerate(digits))
        return total % 11 == 0
    if re.fullmatch(r"\d{13}", digits):
        total = sum(int(d) * (1 if at % 2 == 0 else 3) for at, d in enumerate(digits))
        return total % 10 == 0
    return False


def doi_of(fields: dict[str, str]) -> str | None:
    """An entry's DOI as it is looked up: well formed, undressed, in lower case (a DOI is
    matched without regard to case). None where it has none, or one G7 says is malformed."""
    doi = normal_doi(fields.get("doi", ""))
    return doi.lower() if doi and _DOI.fullmatch(doi) else None


def pmid_of(fields: dict[str, str]) -> str | None:
    """An entry's PMID, where it has a well-formed one, in either place it is written."""
    eprinttype = (fields.get("eprinttype") or fields.get("archiveprefix") or "").lower()
    pmid = fields.get("pmid", "").strip() or (
        fields.get("eprint", "").strip() if eprinttype == "pubmed" else ""
    )
    return pmid if pmid and _PMID.fullmatch(pmid) else None


#: What an ISBN field holds beside its numbers: a label, "ISBN-13", "ISBN 13:", "e-ISBN" or
#: "eISBN"; a qualifier in brackets; and the qualifiers written without them, "pbk." (round 2
#: of #249: each stuck to the ISBN beside it). A "10" or "13" after the label is the label's
#: only where no digit follows it, so an ISBN-10 that opens "13" keeps them.
_ISBN_ASIDE = re.compile(
    r"\b(?:e-?)?ISBN(?:[-\s]?1[03](?!\d))?\s*:?|\([^()]*\)"
    r"|\b(?:pbk|hbk|paperback|hardback|hardcover|softcover|cloth|print|online|electronic"
    r"|e-?book)\b\.?",
    re.IGNORECASE,
)


def _isbn_length(written: str) -> int:
    return len(re.sub(r"[\s-]", "", written))


def _isbns(field: str) -> list[str]:
    """The ISBNs of one field, which may hold several: parted by commas, semicolons or
    slashes, or by spaces, which can also part the groups of one ISBN ("978 0 306 40615
    7"). Words are joined until they make ten or thirteen characters. Ten is an ISBN-10
    unless the run opens as an ISBN-13 does, with 978 or 979, and enough follows to make
    thirteen: an ISBN-13 is not cut after its tenth character."""
    found: list[str] = []
    for part in re.split(r"[,;/]", _ISBN_ASIDE.sub(" ", field)):
        words = part.split()
        run: list[str] = []
        for at, word in enumerate(words):
            run.append(word)
            compact = re.sub(r"[\s-]", "", "".join(run))
            longer = _isbn_length("".join(run + words[at + 1 :]))
            thirteen_to_come = compact[:3] in ("978", "979") and longer >= 13
            if len(compact) == 13 or (len(compact) == 10 and not thirteen_to_come):
                found.append(" ".join(run))
                run = []
        if run:
            found.append(" ".join(run))
    return found


def problems(
    key: str, fields: dict[str, str], parent: dict[str, str] | None = None
) -> list[tuple[str, Said]]:
    """What is wrong with one entry: each as a code and a sentence. `parent` is the entry its
    `crossref` names, whose fields it takes where it gives none of its own."""
    found: list[tuple[str, Said]] = []

    def malformed(message: Said) -> None:
        found.append(("identifier-malformed", message))

    doi = fields.get("doi", "").strip()
    if doi and not _DOI.fullmatch(normal_doi(doi)):
        malformed(say('@{key}: the DOI {value} is not "10.", a registrant code, a slash and a '
                      "suffix", key=key, value=repr(doi)))  # fmt: skip
    eprinttype = (fields.get("eprinttype") or fields.get("archiveprefix") or "").lower()
    pmid = fields.get("pmid", "").strip() or (
        fields.get("eprint", "").strip() if eprinttype == "pubmed" else ""
    )
    if pmid and not _PMID.fullmatch(pmid):
        malformed(say("@{key}: the PMID {value} is not a number", key=key, value=repr(pmid)))
    pmcid = fields.get("pmcid", "").strip() or (
        fields.get("eprint", "").strip() if eprinttype == "pmc" else ""
    )
    if pmcid and not _PMCID.fullmatch(pmcid):
        malformed(say('@{key}: the PMCID {value} is not "PMC" and a number', key=key,
                      value=repr(pmcid)))  # fmt: skip
    arxiv = fields.get("eprint", "").strip() if eprinttype == "arxiv" else ""
    if arxiv and not _ARXIV.fullmatch(re.sub(r"(?i)^arxiv:", "", arxiv)):
        malformed(say('@{key}: the arXiv identifier {value} has neither of its forms, '
                      '"2101.01234" or "hep-th/9901001"', key=key,
                      value=repr(arxiv)))  # fmt: skip
    isbns = _isbns(fields.get("isbn", ""))
    for isbn in isbns:
        if not isbn_valid(isbn):
            malformed(_check_digit(key, isbn.strip()))
    # A field of labels and qualifiers alone, "online", holds none (round 1 of #345). An ISBN
    # written in brackets is set aside with them, and is read there (round 2).
    written = fields.get("isbn", "").strip()
    bracketed = [re.sub(r"[\s-]", "", inner).upper() for inner in re.findall(r"\(([^()]*)\)",
                                                                              written)]
    in_brackets = [b for b in bracketed if re.fullmatch(r"\d{9}[\dX]|\d{13}", b)]
    for isbn in in_brackets:
        if not isbn_valid(isbn):
            malformed(_check_digit(key, isbn))
    if written and not any(isbn.strip() for isbn in isbns) and not in_brackets:
        malformed(say("@{key}: the ISBN {value} holds no ISBN, only what is written beside one",
                      key=key, value=repr(written)))  # fmt: skip

    kind = fields.get("type", "").lower()
    given = {**inherited(parent), **{name: v for name, v in fields.items() if v.strip()}}
    for names in REQUIRED.get(kind, ()):
        if not any(given.get(name, "").strip() for name in names):
            found.append(
                (
                    "reference-field-missing",
                    say(
                        "@{key}: an @{type} entry needs its {fields}, and has none",
                        key=key,
                        type=kind,
                        fields=ored(names),
                    ),
                )
            )
    return found


def _check_digit(key: str, isbn: str) -> Said:
    return say("@{key}: the ISBN {value} has a check digit that does not add up", key=key,
               value=repr(isbn))  # fmt: skip


def undated(
    key: str, fields: dict[str, str], parent: dict[str, str] | None = None
) -> list[tuple[str, Said]]:
    """An entry of a type `REQUIRED` asks no date of, with none of its own or its parent's:
    the reference list prints the style's word for none in the year's place, "n.d." or "In
    press" (athlete-leakage-study A4). A type that requires one is told so by `problems`."""
    kind = fields.get("type", "").lower()
    if DATED in REQUIRED.get(kind, ()):
        return []
    given = {**inherited(parent), **{name: v for name, v in fields.items() if v.strip()}}
    if any(given.get(name, "").strip() for name in (*DATED, *DATED_ALSO)):
        return []
    return [(
        "reference-undated",
        say("@{key}: the @{type} entry has no year or date, and the reference list prints the "
            "style's word for none in its place, \"n.d.\" or \"In press\"", key=key,
            type=kind or "untyped"),
    )]  # fmt: skip


def title_locked(braced: dict[str, str]) -> tuple[str, ...]:
    """The words an entry's title locks, where it is in Title Case with its words locked in
    braces, read from the fields as written, braces kept: a style in sentence case prints it
    in Title Case (athlete-leakage-study A7); else none. A `langid` other than English, or
    BibLaTeX's older `hyphenation`, leaves it as it is, since pandoc lowers no capital of
    such a title."""
    language = braced.get("langid", "") or braced.get("hyphenation", "")
    return locked_words(braced.get("title", ""), language)


def titles_locked(braced: dict[str, dict[str, str]]) -> list[tuple[str, Said, str]]:
    """One finding for every entry whose title is locked Title Case (`title_locked`), as its
    code, its message and every key: the fix is the same for each, and a corpus paper whose
    list locked every title had 254 findings, one per entry (Basile, 2026-12-11). One entry is
    said with its words; several by their number and their first keys."""
    locked = {key: words for key in sorted(braced) if (words := title_locked(braced[key]))}
    if not locked:
        return []
    keys = list(locked)
    if len(keys) == 1:
        words = locked[keys[0]]
        shown = [f'"{word}"' for word in words[:3]] + (["..."] if len(words) > 3 else [])
        message = say("@{key}: the title is in Title Case with its words locked in braces "
                      "({words}), so a style that sets titles in sentence case prints it in "
                      "Title Case", key=keys[0], words=shown)  # fmt: skip
    else:
        shown = [f"@{key}" for key in keys[:3]] + (["..."] if len(keys) > 3 else [])
        message = say("{count} entries have their titles in Title Case with the words locked in "
                      "braces ({works}), so a style that sets titles in sentence case prints them "
                      "in Title Case", count=len(keys), works=shown)  # fmt: skip
    return [("reference-title-locked", message, ", ".join(f"@{key}" for key in keys))]


#: Where an entry's date is written: BibTeX's year, BibLaTeX's date.
DATED = ("year", "date")
#: What says an entry has no date yet and why: BibLaTeX's `pubstate`, "inpress" or
#: "forthcoming", which a style prints in the year's place, as it should. Not `urldate`, the
#: day a page was read, which no style prints as the work's year (athlete-leakage-study A4:
#: ten undated pages and programs printed "In press" under a style for the Royal Society).
DATED_ALSO = ("pubstate",)


#: What a part does not take from the work that holds it: the parent's title, which becomes
#: the part's `booktitle` and is not its title (round 1 of #345: a paper with no title of
#: its own took the proceedings' name for one), and what names the parent's own entry.
NOT_INHERITED = (
    "title", "subtitle", "titleaddon", "shorttitle", "type", "type_field", "crossref", "xref",
    "ids", "entryset", "label", "shorthand", "sortkey",
)  # fmt: skip


#: Where biber puts a parent's title, by the parent's type (BibLaTeX's manual, appendix B):
#: a book's, a collection's, proceedings' or a reference work's is the part's `booktitle`, a
#: periodical's the article's `journaltitle`, a multi-volume work's `maintitle`, which no
#: type requires (round 3 of #345).
TITLE_GOES_TO = {
    "book": "booktitle", "collection": "booktitle", "proceedings": "booktitle",
    "reference": "booktitle", "periodical": "journaltitle",
}  # fmt: skip


def inherited(parent: dict[str, str] | None) -> dict[str, str]:
    """What an entry takes from the one its `crossref` names: every field it lacks but the
    title, as biber inherits it (BibLaTeX's manual, appendix B), the author of a book given
    to its chapter (round 2 of #345); and the parent's title where biber puts it, a book's as
    the part's `booktitle`, which BibTeX's parent writes itself (round 1 of #249: a
    hand-written `@inproceedings` was told it had no booktitle)."""
    if not parent:
        return {}
    fields = {name: value for name, value in parent.items() if name not in NOT_INHERITED}
    goes_to = TITLE_GOES_TO.get(parent.get("type", "").lower())
    if goes_to and parent.get("title", "").strip() and not fields.get(goes_to, "").strip():
        fields[goes_to] = parent["title"]
    return fields


def parent_of(fields: dict[str, str], entries: dict[str, dict[str, str]]) -> dict | None:
    """The entry `fields` names in its `crossref`, matched exactly, as biber matches keys
    (round 1 of #345: a key in other capitals was taken for it, and the build does not).
    None where it names none, or one the file does not hold."""
    named = fields.get("crossref", "").strip()
    return entries.get(named) if named else None


def check_identifiers(project: Project) -> Report:
    """Every entry of the committed `references.bib`, cited or not."""
    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return Report().with_counts(references_read=0)
    entries = read_entries(path)
    braced = read_entries(path, braces=True)
    found: list[tuple[str, str, str | None]] = []
    for key, fields in sorted(entries.items()):
        parent = parent_of(fields, entries)
        said = problems(key, fields, parent) + undated(key, fields, parent)
        found += [(code, message, None) for code, message in said]
    report = Report()
    for code, message, context in found + titles_locked(braced):
        # The finding for the whole list is about the file: its key holds still as entries
        # are put right or added (round 1 of #1059).
        about = BIB_FILE if code == "reference-title-locked" else None
        report = report.with_findings(
            Finding(
                gate=GATE,
                code=code,
                message=message,
                severity=_SEVERITY.get(code, FAIL),
                path=path,
                context=context,
                hint=_HINTS[code],
                subject=about,
            )
        )
    return report.with_counts(references_read=len(entries))


#: What is not a failure at any stage: how a title is printed, not what the list says
#: (Basile, 2026-12-11).
_SEVERITY = {"reference-title-locked": WARN}


_HINTS = {
    "identifier-malformed": "correct it in Zotero, then `manuscript-guard sync-bib`; a "
    "mistyped identifier sends a reader, and any lookup, to another work or to none",
    "reference-field-missing": "fill the field in Zotero, then `manuscript-guard sync-bib`: "
    "the reference list prints the entry without it",
    "reference-undated": "give it its date in Zotero (the day a page or a program was "
    "published or last updated, a release's year), then `manuscript-guard sync-bib`; for a "
    "work not yet published, write `tex.pubstate: forthcoming` in its Extra field, which "
    "Better BibTeX writes as the entry's pubstate",
    "reference-title-locked": "store each title in sentence case in Zotero, names and acronyms "
    "keeping their capitals, then `manuscript-guard sync-bib`: Zotero keeps titles in sentence "
    "case, and Better BibTeX locks each capital after a title's first word as a name's",
}


__all__ = [
    "DATED",
    "DATED_ALSO",
    "REQUIRED",
    "check_identifiers",
    "doi_of",
    "inherited",
    "isbn_valid",
    "normal_doi",
    "parent_of",
    "pmid_of",
    "problems",
    "title_locked",
    "titles_locked",
    "undated",
]
