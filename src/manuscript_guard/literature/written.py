"""The entries `lookup` writes into `references.bib` for the works cited by their identifier
(DESIGN.md, "A work cited by its identifier is looked up, and its entry written from the
answer").

They stand in a block of the file between two `@comment` lines, which BibTeX, biber, pandoc
and the toolkit's readers pass over. The block holds one entry for each cited identifier key
whose lookup record has something to write it from, under its key, in BibLaTeX. Everything
outside the block is the author's or Zotero's, and is kept as it is, byte for byte. A key
with an entry outside the block is the author's to keep, and none is written for it.

An entry is a function of its record: `expected` gives the block the records write today,
`lookup` writes it (`refresh`), and G7 says where the file holds another
(`identifier-entries-stale`).
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.character_references import unescaped
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.identifier_keys import looked_up, normal
from manuscript_guard.literature.bibfile import entry_spans
from manuscript_guard.literature.lookups import (
    SCHEMA,
    answers_digest,
    identifier_digest,
    read_record,
)
from manuscript_guard.literature.title_case import locked_words
from manuscript_guard.said import ored, say

BIB_FILE = "references.bib"
BEGIN = ("@comment{manuscript-guard: the entries below are written by lookup from "
         "literature/lookups; edit nothing here}")  # fmt: skip
END = "@comment{manuscript-guard: end of the written entries}"


class Broken(ValueError):
    """The two lines that hold the block are not one pair, the first before the second."""


@dataclass(frozen=True)
class Parts:
    """A `.bib` file's text cut at its block: what comes before the line that opens it, the
    entries between the two lines, and what comes after the line that closes it. `inside`
    is None where the file has no block, and `before` is then the whole file."""

    before: str
    inside: str | None
    after: str


def parts(text: str) -> Parts:
    """`text` cut at its block. Raises `Broken` where only one of its lines is there, either
    is there twice, or the closing one comes first."""
    lines = text.splitlines(keepends=True)
    opens = [at for at, line in enumerate(lines) if line.strip() == BEGIN]
    closes = [at for at, line in enumerate(lines) if line.strip() == END]
    if not opens and not closes:
        return Parts(text, None, "")
    if len(opens) != 1 or len(closes) != 1 or closes[0] < opens[0]:
        raise Broken(
            f"references.bib holds the line that opens the written entries {len(opens)} "
            f"time(s) and the line that closes them {len(closes)} time(s)"
            + (", the closing one first" if opens and closes and closes[0] < opens[0] else "")
        )
    first, last = opens[0], closes[0]
    return Parts("".join(lines[:first]), "".join(lines[first + 1 : last]),
                 "".join(lines[last + 1 :]))  # fmt: skip


def with_block(text: str, inside: str) -> str:
    """`text` with its block holding `inside`, everything else as it was. A file with no
    block gains one at its end, and none where `inside` is empty."""
    found = parts(text)
    if found.inside is None:
        if not inside:
            return text
        before = text if not text or text.endswith("\n\n") else text.rstrip("\n") + "\n\n"
        return (before if text.strip() else "") + _block(inside)
    return found.before + _block(inside) + found.after


def _block(inside: str) -> str:
    return f"{BEGIN}\n{inside}{END}\n"


def _read(path: Path) -> str:
    # Bytes that are no UTF-8 are kept as they were when the file is written back.
    return path.read_bytes().decode("utf-8", "surrogateescape") if path.is_file() else ""


def inside_keys(text: str) -> frozenset[str]:
    """The keys of the entries the block of a `.bib` file's text holds; none where it has no
    block or a broken one."""
    try:
        inside = parts(text).inside
    except Broken:
        return frozenset()
    return frozenset(span[1] for span in entry_spans(inside or ""))


@functools.lru_cache(maxsize=8)
def _keys_of(path: str, _stamp: tuple[int, int]) -> frozenset[str]:
    return inside_keys(_read(Path(path)))


def written_keys(project: Project, *, strict: bool = False) -> frozenset[str]:
    """The keys whose entries stand in the block of the project's `references.bib`; none
    where its block is broken, and with `strict` it raises `Broken`."""
    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return frozenset()
    if strict:
        return frozenset(span[1] for span in entry_spans(parts(_read(path)).inside or ""))
    stat = path.stat()
    return _keys_of(str(path), (stat.st_mtime_ns, stat.st_size))


def bound(project: Project, citekey: str) -> tuple[str, dict[str, str]] | None:
    """What a lookup record of `citekey` is bound to, where the key's entry is a written one:
    the digest of its identifier alone, and the key's identifier, which the record names.
    None for any other entry, whose record is bound to the entry's fields."""
    key = looked_up(citekey)
    if key is None or citekey not in written_keys(project):
        return None
    identifier = normal(key)
    return identifier_digest(key.kind, identifier), {key.kind: identifier}


def hand_written(text: str) -> frozenset[str]:
    """The keys of the entries outside the block: the author's or Zotero's."""
    try:
        found = parts(text)
    except Broken:
        return frozenset(span[1] for span in entry_spans(text))
    return frozenset(span[1] for span in entry_spans(found.before + found.after))


def kept(text: str) -> str:
    """What `sync-bib` keeps of a `.bib` file's text when it writes the file from Zotero's
    answer: every entry under an identifier key outside the block, which the author wrote
    by hand and Zotero is not asked for, then the block as it stands. One under a key G7
    refuses because pandoc cannot read it is kept too: it is the author's text, and G7 says
    what is wrong with it. Raises `Broken`."""
    from manuscript_guard.gates.identifier_keys import identifier_key, looked_up, unreadable

    def by_hand(key: str) -> bool:
        named = identifier_key(key)
        return looked_up(key) is not None or (named is not None and bool(unreadable(named)))

    found = parts(text)
    outside = found.before + found.after
    hand = [outside[start:end].rstrip() + "\n" for _kind, key, start, _body, end
            in entry_spans(outside) if by_hand(key)]  # fmt: skip
    block = [_block(found.inside)] if found.inside is not None else []
    return "\n".join(hand + block)


def binding(project: Project, citekey: str, fields: dict[str, str]) -> tuple[str, dict[str, str]]:
    """What the lookup record of a cited entry is bound to, as G7 and `lookup` judge it: for
    an entry `lookup` wrote, the digest of the key's identifier and the identifier
    (`bound`); for any other, the digest of the entry's fields and its DOI and PMID."""
    from manuscript_guard.gates.identifiers import doi_of, pmid_of
    from manuscript_guard.literature.lookups import entry_digest

    found = bound(project, citekey)
    if found is not None:
        return found
    ids = {k: v for k, v in (("doi", doi_of(fields)), ("pmid", pmid_of(fields))) if v}
    return entry_digest(fields), ids


# ------------------------------------------------------------------------- the entries


@dataclass(frozen=True)
class Unwritten:
    """Why no entry can be written from a record, and whether asking again may change that
    (an answer that did not come)."""

    why: str
    again: bool = False


def record_of(project: Project, citekey: str) -> dict[str, Any] | None:
    """The lookup record of an identifier key, where it is as `lookup` wrote it and names the
    key's identifier; None otherwise."""
    key = looked_up(citekey)
    record = read_record(project, citekey) if key is not None else None
    if record is None or answers_digest(record) != record.get("answers_sha256"):
        return None
    identifier = normal(key)
    if record["identifiers"] != {key.kind: identifier}:
        return None
    return record if record["entry_sha256"] == identifier_digest(key.kind, identifier) else None


def entry(citekey: str, record: dict[str, Any]) -> str | Unwritten:
    """The BibLaTeX entry `lookup` writes for an identifier key from its record, or why it
    writes none."""
    answers, identifiers = record["sources"], record["identifiers"]
    if "pmid" in identifiers:
        return _from_pubmed(citekey, identifiers["pmid"], answers)
    if "arxiv" in identifiers:
        return _from_arxiv(citekey, identifiers["arxiv"], record)
    if "isbn" in identifiers:
        return _from_isbn(citekey, identifiers["isbn"], answers)
    return _from_crossref(citekey, record)


def _status(answers: dict[str, Any], name: str) -> str:
    return (answers.get(name) or {}).get("status", "")


def _late(answers: dict[str, Any], names: Iterable[str]) -> Unwritten | None:
    late = [_NAMES[name] for name in names if _status(answers, name) == "unresolvable"]
    return Unwritten(say("no answer came from {names} when it was looked up", names=ored(late)),
                     again=True) if late else None  # fmt: skip


_NAMES = {"crossref": "Crossref", "datacite": "DataCite", "doi_org": "doi.org",
          "pubmed": "PubMed", "arxiv": "arXiv", "open_library": "Open Library",
          "citoid": "Citoid"}  # fmt: skip


def _from_crossref(citekey: str, record: dict[str, Any]) -> str | Unwritten:
    answers = record["sources"]
    if _status(answers, "crossref") == "found":
        return _render(citekey, *_crossref_fields(answers["crossref"]))
    late = _late(answers, ("crossref", "datacite", "doi_org"))
    if late is not None:
        return late
    if _status(answers, "datacite") == "found":
        return _from_datacite(citekey, record, None)
    if _status(answers, "doi_org") == "found":
        return Unwritten(say("only doi.org knows the DOI, which another agency registered (JaLC, "
                             "mEDRA or KISTI, for instance), and it gives nothing to write an "
                             "entry from"))  # fmt: skip
    return Unwritten(say("no registry knows the DOI: Crossref, DataCite and doi.org each said "
                         "so"))  # fmt: skip


def _from_datacite(citekey: str, record: dict[str, Any], cited: str | None) -> str | Unwritten:
    """The entry DataCite's record writes, of a DOI Crossref does not know or of the DOI arXiv
    registers for a preprint (`cited`, the arXiv identifier the key names, with its version
    where it names one)."""
    datacite = record["sources"]["datacite"]
    if record["schema"] != SCHEMA:
        return Unwritten(say("it was looked up before DataCite's creators were kept"),
                         again=True)  # fmt: skip
    doi = datacite.get("doi") or ""
    typed = citekey.partition(":")[2]
    if cited is None and doi.startswith(ARXIV_DOI) and typed.lower().startswith(ARXIV_DOI):
        # The key's own text: DataCite's DOI is in small letters, and arXiv's address of an
        # identifier of the old form needs its archive's capitals, `math.GT/0309136`.
        cited = typed[len(ARXIV_DOI):]
    if cited is None:
        return _render(citekey, *_datacite_fields(datacite))
    if said := unknown_version(cited, datacite):
        # DataCite registers a version a day or two after arXiv; `lookup` asks again.
        return Unwritten(said, again=True)
    version = _version(cited)
    date = (datacite.get("submitted") or {}).get(f"v{version or 1}")
    fields = [
        ("author", _authors(datacite.get("authors") or [], initials=False)),
        ("title", title(datacite.get("title") or "")),
        ("date", date or str(datacite.get("year") or "")),
        *_eprint(cited, version),
        ("doi", doi),
    ]
    return _render(citekey, "online", fields)


def unknown_version(cited: str, datacite: dict[str, Any]) -> str:
    """Why DataCite's record cannot date the version of a preprint the key names: the
    version is above the last one DataCite knows. "" where it can, or no version is named."""
    version, latest = _version(cited), str(datacite.get("version") or "")
    if version and latest.isdigit() and int(version) > int(latest):
        return say("the key names version {version}, and DataCite knows {latest} version(s) of "
                   "the preprint", version=version, latest=latest)  # fmt: skip
    return ""


#: The DOIs arXiv registers at DataCite, `10.48550/arXiv.<id>`, as DataCite gives them.
ARXIV_DOI = "10.48550/arxiv."
#: DataCite's general types of a work, as BibLaTeX names them; any other is `@misc`.
_DATACITE_TYPES = {"Dataset": "dataset", "Software": "software", "Book": "book",
                   "BookChapter": "incollection", "JournalArticle": "article",
                   "ConferencePaper": "inproceedings", "Preprint": "online"}  # fmt: skip


def _datacite_fields(datacite: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
    kind = _DATACITE_TYPES.get(datacite.get("type") or "", "misc")
    contained = kind in _CONTAINER
    fields = [
        ("author", _authors(datacite.get("authors") or [], initials=False)),
        ("title", title(datacite.get("title") or "")),
        (_CONTAINER.get(kind, ""), _text(datacite.get("container") or "")),
        # Pandoc prints a version as "V. 1.2.0" for software and none for a dataset.
        ("version", _text(datacite.get("version") or "") if kind == "software" else ""),
        ("publisher", "" if contained else _text(datacite.get("publisher") or "")),
        ("date", str(datacite.get("year") or "")),
        ("doi", datacite.get("doi") or ""),
    ]
    return kind, fields


def _version(cited: str) -> str:
    """The version an arXiv identifier names, "2" of "1706.03762v2", or "" where it names
    none."""
    found = re.search(r"v(\d+)$", cited)
    return found.group(1) if found else ""


def _eprint(cited: str, version: str) -> list[tuple[str, str]]:
    """The fields that name a preprint at arXiv, which pandoc reads as its address at arXiv
    and, for a version, as "Version 2" (pandoc 3.9.0.2, 2026-12-16)."""
    return [("eprint", cited), ("eprinttype", "arxiv"), ("version", version)]


def _from_arxiv(citekey: str, cited: str, record: dict[str, Any]) -> str | Unwritten:
    answers = record["sources"]
    if _status(answers, "datacite") == "found":
        return _from_datacite(citekey, record, cited)
    late = _late(answers, ("datacite", "arxiv"))
    if late is not None:
        return late
    if _status(answers, "arxiv") == "found":
        arxiv, version = answers["arxiv"], _version(cited)
        fields = [
            ("author", _authors(arxiv.get("authors") or [], initials=False)),
            ("title", title(arxiv.get("title") or "")),
            # Asked with the version, arXiv dates that version as `updated`.
            ("date", (arxiv.get("updated") if version else arxiv.get("published")) or ""),
            *_eprint(cited, version),
        ]
        return _render(citekey, "online", fields)
    if _status(answers, "arxiv") == "refused":
        return Unwritten(say("DataCite does not know it, and {why}",
                             why=answers["arxiv"]["why"]))  # fmt: skip
    return Unwritten(say("neither DataCite nor arXiv knows the arXiv identifier"))


def _from_isbn(citekey: str, isbn: str, answers: dict[str, Any]) -> str | Unwritten:
    """The entry of a book, from Open Library's record, with the edition and, where it gives
    none, the place from Citoid's where the two agree; from Citoid's where only Citoid has
    the ISBN. G7 says where only one has it or the two disagree (`isbn-unconfirmed`)."""
    library, citoid = (answers.get(name) or {} for name in ("open_library", "citoid"))
    found = [r for r in (library, citoid) if r.get("status") == "found"]
    if not found:
        late = _late(answers, ("open_library", "citoid"))
        return late if late is not None else Unwritten(
            say("neither Open Library nor Citoid has the ISBN"))  # fmt: skip
    first = found[0]
    filled = citoid if len(found) == 2 and unconfirmed(answers) is None else {}
    if first is citoid:
        filled = citoid
    # Citoid's names, where Open Library lists none and the two hold one book.
    authors = first.get("authors") or filled.get("authors") or []
    editors = first.get("editors") or filled.get("editors") or []
    fields = [
        ("author", _authors(authors, initials=False)),
        ("editor", "" if authors else _authors(editors, initials=False)),
        ("title", title(first.get("title") or "")),
        ("subtitle", title(first.get("subtitle") or "")),
        ("edition", _edition(filled.get("edition") or "")),
        ("publisher", _text(first.get("publisher") or "")),
        ("location", _text(first.get("place") or filled.get("place") or "")),
        ("date", str(first.get("year") or "")),
        ("isbn", isbn),
    ]
    return _render(citekey, "book", fields)


def _edition(written: str) -> str:
    """An edition as a number where a catalogue writes one, "3rd ed." as "3": a style adds
    its own "ed." to a number."""
    found = re.fullmatch(r"(?i)\s*(\d+)\s*(?:st|nd|rd|th)?\.?\s*(?:ed(?:ition|\.)?)?\s*",
                         written)  # fmt: skip
    return found.group(1) if found else _text(written)


def unconfirmed(answers: dict[str, Any]) -> str | None:
    """Why the entry of an ISBN key rests on one catalogue's word: one alone has the ISBN, or
    the two give titles that disagree. None where both have it and their titles agree by G7's
    rule, each holding 85% of the other's words, and where neither has it."""
    library, citoid = (answers.get(name) or {} for name in ("open_library", "citoid"))
    statuses = library.get("status"), citoid.get("status")
    if statuses == ("found", "found"):
        if _titles_agree(library, citoid.get("title") or ""):
            return None
        return say("Open Library names it {library} and Citoid {citoid}, titles that disagree",
                   library=repr(library.get("title")),
                   citoid=repr(citoid.get("title")))  # fmt: skip
    if "found" not in statuses:
        return None
    one, other = (("Open Library", "citoid") if statuses[0] == "found"
                  else ("Citoid", "open_library"))  # fmt: skip
    if _status(answers, other) == "unresolvable":
        return say("only {one} has it: no answer came from {other}", one=one, other=_NAMES[other])
    return say("only {one} has it, and {other} does not", one=one, other=_NAMES[other])


def _titles_agree(library: dict[str, Any], theirs: str) -> bool:
    """Whether Open Library's title, alone or with its subtitle, and Citoid's each hold 85%
    of the other's words (`gates/lookups.title_held`); a title of another script than Latin,
    whose words are not compared, where the two are written alike."""
    from manuscript_guard.gates.lookups import TITLE_HELD, title_held

    mine = [library.get("title") or ""]
    if library.get("subtitle"):
        mine.append(f"{mine[0]}: {library['subtitle']}")
    for one in mine:
        held = title_held(one, theirs), title_held(theirs, one)
        if None in held:
            if " ".join(one.casefold().split()) == " ".join(theirs.casefold().split()):
                return True
        elif min(held) >= TITLE_HELD:
            return True
    return False


def _from_pubmed(citekey: str, pmid: str, answers: dict[str, Any]) -> str | Unwritten:
    if _status(answers, "pubmed") == "found":
        return _render(citekey, *_pubmed_fields(pmid, answers["pubmed"]))
    late = _late(answers, ("pubmed",))
    return late if late is not None else Unwritten(say("PubMed does not know the PMID"))


#: Crossref's types of a work, as BibLaTeX names them; any other is `@misc`.
_TYPES = {
    "journal-article": "article", "book": "book", "monograph": "book", "edited-book": "book",
    "reference-book": "book", "book-chapter": "incollection", "book-section": "incollection",
    "book-part": "incollection", "reference-entry": "incollection",
    "proceedings-article": "inproceedings", "dataset": "dataset",
    # A preprint: pandoc's BibLaTeX reader takes no type for CSL's `article`, the type of a
    # preprint, and `@misc` for none at all; `@online` it reads as `webpage` (pandoc
    # 3.9.0.2, 2026-12-16).
    "posted-content": "online",
}  # fmt: skip
#: Where a type names the work its part is in.
_CONTAINER = {"article": "journaltitle", "incollection": "booktitle",
              "inproceedings": "booktitle"}  # fmt: skip


def _crossref_fields(work: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
    kind = _TYPES.get(work.get("type") or "", "misc")
    pages = work.get("page") or work.get("article_number")
    fields = [
        ("author", _authors(work.get("authors") or [], initials=False)),
        ("title", title(work.get("title") or "")),
        ("subtitle", title(work.get("subtitle") or "")),
        (_CONTAINER.get(kind, ""), _text(work.get("container") or "")),
        ("date", (work.get("dates") or {}).get("issued")
         or str((work.get("years") or {}).get("issued") or "")),
        ("volume", _text(work.get("volume") or "")),
        ("pages", _pages(pages or "")),
        ("doi", work.get("doi") or ""),
    ]
    return kind, fields


def _pubmed_fields(pmid: str, summary: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
    # PubMed ends a title with a full stop, which is not the title's.
    written = summary.get("title") or ""
    if written.endswith(".") and not written.endswith(".."):
        written = written[:-1]
    fields = [
        ("author", _authors(summary.get("authors") or [], initials=True)),
        ("title", title(written)),
        ("journaltitle", _text(summary.get("journal") or "")),
        ("shortjournal", _text(summary.get("journal_abbreviation") or "")),
        ("date", str(summary.get("year") or "")),
        ("volume", _text(summary.get("volume") or "")),
        # Its `elocation` is most often the DOI again, "doi: 10.1056/...", and not a page.
        ("pages", _pages(summary.get("pages") or "")),
        ("doi", summary.get("doi") or ""),
        ("eprint", pmid),
        ("eprinttype", "pubmed"),
    ]
    return "article", fields


def _render(citekey: str, kind: str, fields: list[tuple[str, str]]) -> str:
    lines = [f"  {name} = {{{value}}}," for name, value in fields if name and value]
    return f"@{kind}{{{citekey},\n" + "\n".join(lines) + "\n}\n"


def _authors(people: list[dict[str, str]], *, initials: bool) -> str:
    names = []
    for person in people:
        if person.get("group"):
            names.append("{" + _text(person["group"]) + "}")
            continue
        given = person.get("given", "")
        if initials and re.fullmatch(r"[A-Z]{1,4}", given):
            # PubMed runs a person's initials together, "JA", which a style reads as one
            # given name.
            given = " ".join(f"{letter}." for letter in given)
        family = _text(person.get("family", ""))
        names.append(f"{family}, {_text(given)}" if given else family)
    return " and ".join(names)


def _pages(written: str) -> str:
    """A page range with BibLaTeX's dash; a range PubMed shortens, "1123-30", written whole,
    "1123--1130"."""
    found = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", written.strip())
    if found is None:
        return _text(written)
    first, last = found.groups()
    if len(last) < len(first):
        last = first[: len(first) - len(last)] + last
    return f"{first}--{last}"


# ----------------------------------------------------------------- text, for LaTeX


#: The characters LaTeX reads as commands, each as it is written to stand for itself. The
#: tilde and the circumflex as accents on nothing, which pandoc prints as the character and
#: G7 reads as no word (`gates/lookups.title_words`), where `\\textasciitilde{}` was the
#: word "asciitilde"; a backslash's command is still read as "backslash" (Known gaps).
_ESCAPES = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%",
            "$": r"\$", "#": r"\#", "_": r"\_", "~": r"\~{}", "^": r"\^{}"}  # fmt: skip
_SPECIAL = re.compile("[" + re.escape("".join(_ESCAPES)) + "]")
#: The markup a registry writes in a title that LaTeX can keep: italics, subscripts and
#: superscripts. Any other tag is taken out, its text kept.
_STYLES = {"i": "textit", "em": "textit", "sub": "textsubscript", "sup": "textsuperscript"}
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9:-]*)[^>]*>")
#: A word as `literature/title_case.py` reads one; and what ends a title's sentence.
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
_STOPS = ":?!.—"


def _text(value: str) -> str:
    """A value as LaTeX reads it back: markup taken out, entities read, specials escaped."""
    plain = unescaped(_TAG.sub("", value))
    return _SPECIAL.sub(lambda found: _ESCAPES[found.group()], " ".join(plain.split()))


def _segments(value: str) -> list[tuple[str, str]]:
    """A title as runs of text, each with the command its markup becomes, or ""."""
    runs: list[tuple[str, str]] = []
    styles: list[str] = []
    at = 0
    for tag in _TAG.finditer(value):
        runs.append((unescaped(value[at : tag.start()]), styles[-1] if styles else ""))
        closing, name = tag.group(1), tag.group(2).lower()
        if name in _STYLES:
            if closing and styles:
                styles.pop()
            elif not closing:
                styles.append(_STYLES[name])
        at = tag.end()
    runs.append((unescaped(value[at:]), styles[-1] if styles else ""))
    return [(text, style) for text, style in runs if text]


def title(value: str) -> str:
    """A registry's title as a BibLaTeX value. In a title in sentence case, each word with a
    capital after its first word and after a stop is locked in braces, as Better BibTeX
    locks a Zotero title's, so that pandoc, which lowers the capitals braces leave free,
    keeps a name's ("United Kingdom", "Escherichia"). A title in Title Case is written
    unlocked: what is a name in it cannot be told (Basile, 2026-12-16). A title is in Title
    Case where, locked, it is what G7's `reference-title-locked` warns of
    (`literature/title_case.locked_words`), so that no written entry is warned of. A
    subtitle is a title of its own: its first word opens a sentence."""
    runs = [(re.sub(r"\s+", " ", text), style) for text, style in _segments(value)]
    locked = _written(runs, locking=True)
    return _written(runs, locking=False) if locked_words(locked) else locked


def _written(runs: list[tuple[str, str]], *, locking: bool) -> str:
    written, starts = [], True
    for text, style in runs:
        piece, starts = _locked(text, locking, starts)
        written.append(f"\\{style}{{{piece}}}" if style else piece)
    return "".join(written).strip()


def _locked(text: str, locking: bool, starts: bool) -> tuple[str, bool]:
    """A run of a title escaped, its words with a capital locked where `locking`; and
    whether the title's next word opens a sentence."""
    out, at = [], 0
    for word in _WORD.finditer(text):
        gap = text[at : word.start()]
        out.append(_escaped(gap))
        starts = starts or any(mark in gap for mark in _STOPS)
        token = word.group()
        lock = locking and not starts and any(c.isupper() for c in token)
        out.append("{" + token + "}" if lock else token)
        starts, at = False, word.end()
    tail = text[at:]
    out.append(_escaped(tail))
    return "".join(out), starts or any(mark in tail for mark in _STOPS)


def _escaped(text: str) -> str:
    return _SPECIAL.sub(lambda found: _ESCAPES[found.group()], text)


#: What `_text` and `title` write that is not the value's own text: an escape, a style's
#: command and a brace.
_WRITTEN = re.compile("|".join([*(re.escape(escaped) for escaped in _ESCAPES.values()),
                                r"\\text(?:it|subscript|superscript)\{", r"[{}]"]))  # fmt: skip
_READ_BACK = {escaped: character for character, escaped in _ESCAPES.items()}


def plain(value: str) -> str:
    """A value `lookup` wrote, read with its braces, as its words read: what `_text` and
    `title` escape, lock or style, undone."""
    return " ".join(_WRITTEN.sub(lambda found: _READ_BACK.get(found.group(), ""), value).split())


# ------------------------------------------------------------------------ the block


def expected(project: Project, cited: Iterable[str]) -> str:
    """The block the records write today for the cited keys, in the order of their keys:
    one entry for each DOI or PMID key with no entry of the author's and a record that
    writes one."""
    path = project.path("literature") / BIB_FILE
    theirs = hand_written(_read(path))
    entries = []
    for citekey in sorted(set(cited)):
        if looked_up(citekey) is None or citekey in theirs:
            continue
        record = record_of(project, citekey)
        written = entry(citekey, record) if record is not None else None
        if isinstance(written, str):
            entries.append(written)
    return "\n".join(entries)


def current(project: Project) -> str:
    """The block as the project's `references.bib` holds it, "" where it has none. Raises
    `Broken`."""
    return parts(_read(project.path("literature") / BIB_FILE)).inside or ""


def refresh(project: Project, cited: Iterable[str]) -> bool:
    """Write the block the records write, where the file holds another; whether it did."""
    path = project.path("literature") / BIB_FILE
    text = _read(path)
    new = with_block(text, expected(project, cited))
    if new == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(new.encode("utf-8", "surrogateescape"))
    return True


__all__ = ["ARXIV_DOI", "BEGIN", "END", "Broken", "Parts", "Unwritten", "binding", "bound",
           "current", "entry", "expected", "hand_written", "inside_keys", "kept", "parts",
           "plain", "record_of", "refresh", "title", "unconfirmed", "unknown_version",
           "with_block", "written_keys"]
