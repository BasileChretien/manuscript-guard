"""The items a project offers a co-author, found by the toolkit itself.

Five of them need nothing a project has to write:

* **every value quoted from the literature** — the ledger holds the value, the quote it came
  from, the source and the locator, and the manuscript says where it is used;
* **every sentence that cites something** — the sentence is the claim, and whether the cited
  paper supports it is the judgement no gate can make;
* **every Methods text G9 reads** — each claim beside the code of the steps it points at, and
  each Methods paragraph that points at none (`checking/methods.py`);
* **every reference** — the record as `references.bib` holds it, and whether a copy is stored;
* **every author** — their name, degrees, identifier, affiliations and roles.

A sixth kind, a number transcribed from a table in a source document, is not here and cannot be:
only the project knows that this value came from row 14 of that workbook, which is what its own
tracing records. A project contributes those by writing `checks/items.json`, and they are merged
with these — its groups first, because a project that went to the trouble knows what it wants
asked first.

A cited sentence and a value quoted from the literature say, in `unstored`, each work they cite
that this computer holds no full copy of, and whether any of its words are on the page; `checker
build` lists those works (`unstored_lines`) so that the author can store them before sending.

What those two kinds quote of a work whose PDF is stored is in `sources`, the file and the
passage, for `checker build` to show the page the passage is on (`checking/pages.py`); a cited
sentence with no passage of the work names the file alone. Nothing here draws it: a picture is
how the page is shown and not what it asks, and poppler draws it where it is installed. A
project that can render a page of something else, a scanned table, puts those items in its own
file.
"""

from __future__ import annotations

import os
import re
from bisect import bisect_right
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.checking.items import SCHEMA
from manuscript_guard.checking.methods import GROUP as METHODS_GROUP
from manuscript_guard.checking.methods import _section
from manuscript_guard.literature.bibfile import read_entries as _records_read_here
from manuscript_guard.other_computers import other_computer
from manuscript_guard.text.citekeys import KEY, key_of
from manuscript_guard.text.placeholders import ANCHOR, PLACEHOLDER, without_anchors
from manuscript_guard.titles import printed_setting

#: What is asked of each kind, in words needing no instructions.
GROUPS = (
    {
        "id": "literature",
        "title": "Numbers from the literature",
        "ask": "Does the quoted passage say this number?",
        "seconds": 25,
    },
    {
        "id": "claim",
        "title": "Cited statements",
        "ask": "Does the cited source say what this sentence says?",
        "seconds": 40,
    },
    METHODS_GROUP,
    {
        "id": "reference",
        "title": "References",
        "ask": "Is this reference right, and does it exist?",
        "seconds": 15,
    },
    {
        "id": "author",
        "title": "Authors",
        "ask": "Is this author's name, affiliation and role right?",
        "seconds": 20,
    },
)

#: Group ids that are the toolkit's alone: a project's own items file may not declare one.
RESERVED_GROUPS = frozenset({METHODS_GROUP["id"]})

#: What the computer that builds the page holds of a cited work, where it is not the full text:
#: an item's `unstored` entries, and what `checker build` lists them by.
NOTHING_STORED = "nothing stored"
ONLY_ABSTRACT = "only its abstract"
KEPT_AWAY = "kept out of git, not on this computer"
#: What is listed in a DOI link's place.
NO_LINK = "no DOI in literature/references.bib"
#: What G7 reads and is no work: a table and a citation file, the kinds `copies.NOT_THE_WORK`
#: is written for. That set also holds every text kind `sync-sources` does not take from
#: Zotero, .md and .xml among them, which G7 reads as a work and holds a quote to.
_NOT_A_WORK = frozenset({".csv", ".bib", ".nbib", ".ris"})

#: A binding, as the manuscript writes it. The toolkit's own pattern, from
#: `text/placeholders.py`: it accepts `{{ lit.x }}` with spaces, which the renderer resolves and
#: an exact-string search here did not, so that value's sentences were neither shown nor digested.
BINDING = PLACEHOLDER
#: A citation as the manuscript writes it, bracketed or narrative.
CITEKEY = re.compile(rf"@({KEY})")
#: A stop, then a space, then something that can start a sentence. The opening bracket matters:
#: a numbered-citation style writes "Okada et al. [@key]." and the stop in "al." is not an end.
#: A stop, then spaces, then what may open a sentence: a capital, a quotation mark, straight
#: or typographic, or a bracket. A typographic one is how LaTeX prints ``...`` (round 1 of G7
#: in step 8).
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[\u201c\u2018])")
#: Words that end in a stop and do not end a sentence. Lower-cased, without their stops. Short on
#: purpose: each one is a word a manuscript really writes before a citation or a figure. A word
#: with a stop inside it ("U.S.", "e.g.", "Ph.D.") is never an end and needs no entry here: see
#: `_ends_a_sentence`.
NOT_AN_END = frozenset({
    "al", "cf", "ca", "approx", "ibid", "viz", "vs", "etc", "fig", "figs", "suppl", "supp",
    "tab", "tabs", "eq", "eqs", "ref", "refs", "no", "nos", "vol", "vols", "pp", "ed", "eds",
    "st", "dr", "prof", "mr", "mrs", "ms", "sr", "jr", "inc", "ltd", "dept", "univ",
})
#: The last word before a stop, with any stops of its own: "al." of "et al.", "e.g." whole.
LAST_WORD = re.compile(r"([A-Za-z][A-Za-z.]*)\.$")

#: A reference's fields as a reader wants them, each under every name a .bib file calls it.
#: Better BibTeX exports biblatex (`journaltitle`, `date`) and a hand-kept file is often plain
#: BibTeX (`journal`, `year`); a co-author shown a reference with no journal and no year cannot
#: tell whether it is right, which is the whole question being put to them.
REFERENCE_FIELDS = (
    # The `type` field where the entry has one, "phdthesis" of a `@thesis`, as it was shown
    # before the reader kept the two apart (round 1 of #345).
    ("Kind of record", ("type_field", "type")),
    ("Authors", ("author", "editor")),
    ("Title", ("title",)),
    ("Journal", ("journaltitle", "journal", "booktitle", "institution", "organization")),
    ("Date", ("date", "year")),
    ("Volume", ("volume",)),
    ("Issue", ("number", "issue")),
    ("Pages", ("pages",)),
    ("DOI", ("doi",)),
    ("URL", ("url",)),
)
#: The shorter form shown beside a cited sentence: enough to recognise the paper.
CITED_FIELDS = (
    ("Reference", ("title",)),
    ("Authors", ("author", "editor")),
    ("Journal", ("journaltitle", "journal", "booktitle")),
    ("Date", ("date", "year")),
    ("DOI", ("doi",)),
)


#: The TeX a .bib file writes that a reader should not be shown. Deliberately small: these are
#: what a real bibliography holds in the fields a co-author reads — a page range's dash, and the
#: escapes a journal name needs. Anything more belongs to a .bib parser, which this is not.
TEX_IN_FIELDS = (
    ("---", "—"),
    ("--", "–"),
    ("~", " "),
    ("\\&", "&"),
    ("\\%", "%"),
    ("\\_", "_"),
    ("\\$", "$"),
    ("\\#", "#"),
)
#: Fields left exactly as written: a dash turned into an en dash would break the link, and a few
#: DOIs really do carry a double hyphen.
VERBATIM_FIELDS = frozenset({"doi", "url", "eprint"})


def _readable(name: str, value: str) -> str:
    if name in VERBATIM_FIELDS:
        return value
    for tex, plain in TEX_IN_FIELDS:
        value = value.replace(tex, plain)
    return " ".join(value.split())


def _field(record: dict[str, str], names: tuple[str, ...]) -> str:
    for name in names:
        if record.get(name):
            return _readable(name, record[name])
    return ""


def _rows_for(record: dict[str, str], fields) -> list[list[str]]:
    rows = []
    for label, names in fields:
        found = _field(record, names)
        if found:
            rows.append([label, found])
    return rows


def _short(text: str, limit: int = 110) -> str:
    """A title for the list down the side, said to be cut where it is cut."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


def _identifier(*parts: str) -> str:
    """Stable across runs and across machines, so an answer keeps meaning."""
    import hashlib

    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:12]


def _ends_a_sentence(before: str) -> bool:
    """Whether the stop at the end of `before` ends a sentence.

    It does not after "et al.", "e.g." or "Fig.", nor after a single initial — and the split that
    matters most is exactly there, because a numbered-citation style writes "described by Okada
    et al. [@key]." and cutting it leaves one item reading "[@key]." with no claim in it.

    A word with a stop inside it is never an end, whatever the word: "the U.S. Food and Drug
    Administration [@key]" was cut after "U.S.", and the item's whole text was "Food and Drug
    Administration [@key]." — the subject of the claim on no item. A list cannot hold every such
    word ("U.K.", "Ph.D.", "b.i.d."), and the rule needs none of them.
    """
    found = LAST_WORD.search(before)
    if found is None:
        return True
    word = found.group(1).rstrip(".").lower()
    return not (word in NOT_AN_END or len(word) == 1 or "." in word)


def _split(flat: str) -> list[str]:
    """One paragraph's sentences, each as written.

    Two rules beyond the stop: a stop after an abbreviation is not an end, and a piece carrying
    no word of its own belongs to the piece before it — so a citation left alone by a split this
    reader did not foresee is put back rather than shown to a co-author as a claim to judge.

    The stops are looked for in the paragraph as it prints, with its Methods anchors taken out
    (`_printed`): "the scores. {{method.a}} Then" was one sentence, a stop followed by a brace
    and not a capital, and the passage recorded for the first went stale the moment the anchor
    was written. An anchor between two sentences stays with the one before it, the text it
    claims.
    """
    printed, written_at = _printed(flat)
    pieces: list[str] = []
    at = 0
    for found in SENTENCE_END.finditer(printed):
        if not _ends_a_sentence(printed[:found.start()]):
            continue
        # Cut where the next sentence starts, not after the stop: what lies between is spaces
        # and anchors, and the anchors are the sentence's before it.
        cut = written_at(found.end())
        pieces.append(flat[at:cut])
        at = cut
    pieces.append(flat[at:])

    joined: list[str] = []
    for piece in (p.strip() for p in pieces):
        if not piece:
            continue
        if joined and not _has_words(piece):
            joined[-1] = f"{joined[-1]} {piece}"
            continue
        joined.append(piece)
    return joined


def _printed(flat: str) -> tuple[str, Callable[[int], int]]:
    """The paragraph without its anchors, and the place in `flat` of each place in it.

    A place just after an anchor's gap is put after the anchor, so a cut there leaves the
    anchor with the text before it. Without an anchor the paragraph is its own print, and the
    long paragraphs G7 reads at every `check` pay for nothing more."""
    gaps = [found.span() for found in ANCHOR.finditer(flat)] if "{{" in flat else []
    if not gaps:
        return flat, lambda place: place
    printed: list[str] = []
    printed_at: list[int] = []  # where each gap falls in the printed text
    removed: list[int] = []  # how much of `flat` lies in the gaps up to and including each
    at = gone = 0
    for start, end in gaps:
        printed.append(flat[at:start])
        printed_at.append(start - gone)
        gone += end - start
        removed.append(gone)
        at = end
    printed.append(flat[at:])

    def written_at(place: int) -> int:
        before = bisect_right(printed_at, place)
        return place + (removed[before - 1] if before else 0)

    return "".join(printed), written_at


def _has_words(piece: str) -> bool:
    """Whether a piece says anything a reader reads: a citation key is not a word of the
    claim, and an anchor prints nothing."""
    return any(ch.isalpha() for ch in CITEKEY.sub("", without_anchors(piece)))


def _sentences_of(text: str, *, citing: bool = False) -> list[tuple[int, str]]:
    """Each sentence of each paragraph, with the line the **paragraph** starts on.

    The paragraph's line, not the sentence's: it is how a reader finds the passage, and nothing
    is keyed on it.

    `citing` cuts only the paragraphs with an `@` in them, which are the only ones that can
    hold a sentence that cites: the cut reads a long paragraph slowly, and G7 asks it of every
    file at every `check` (the quotation gate found five thousand lines of one paragraph took
    `check` past its budget).
    """
    out: list[tuple[int, str]] = []
    line = 1
    for paragraph in text.split("\n\n"):
        if not citing or "@" in paragraph:
            for sentence in _split(" ".join(paragraph.split())):
                out.append((line, sentence))
        line += paragraph.count("\n") + 2
    return out


def _without_bindings(sentence: str) -> str:
    """A sentence as a reader sees it: a binding stands for the value, which a co-author checking
    the claim does not need resolved and could not check from here. An anchor prints nothing,
    and is nothing here: it was shown as `[step]`, a value the paper does not print."""
    printed = " ".join(without_anchors(sentence).split())
    return BINDING.sub(lambda found: f"[{found.group('key').split('.')[-1]}]", printed)


def _uses_binding(text: str, key: str) -> bool:
    """Whether this text writes that binding, however it spaces it."""
    return any(
        f"{found.group('ns')}.{found.group('key')}" == key for found in BINDING.finditer(text)
    )


def _plain(fact: Any) -> str:
    """A field as a reader should see it, whatever shape the file holds it in.

    `degrees: [PharmD, MSc]` is a list in the file and "PharmD, MSc" to the person whose degrees
    they are, and `corresponding: true` is "yes". A co-author shown `['PharmD', 'MSc']` is being
    asked to check the project's data structures, which is not their job.
    """
    if isinstance(fact, bool):
        return "yes" if fact else "no"
    if isinstance(fact, (list, tuple)):
        return ", ".join(_plain(part) for part in fact)
    return str(fact)


#: One manuscript file: its path, its text, and its sentences with the line each starts on.
Document = tuple[Path, str, list[tuple[int, str]]]


@dataclass(frozen=True)
class CitedSentence:
    """A sentence of the manuscript that cites, as a co-author is shown it: its file, the line
    its paragraph starts on, its words as written, and the works it cites, in order."""

    path: Path
    line: int
    text: str
    keys: tuple[str, ...]


def citing_document(path: Path, text: str) -> Document:
    """One manuscript file as G7 reads it for its cited sentences: comments blanked, and only
    the paragraphs that can cite cut into sentences (`_sentences_of`)."""
    from manuscript_guard.text.masking import blank_comments

    body = blank_comments(text)
    return path, body, _sentences_of(body, citing=True)


def cited_sentences(documents: list[Document]) -> list[CitedSentence]:
    """Every sentence that cites a work, in the order the files and sentences come: what the
    checker asks a co-author about, and what G7 holds a supporting passage to. A sentence
    written twice is here twice; a sentence of nothing but citations is not here at all."""
    from manuscript_guard.zotero import find_citations

    cited: list[CitedSentence] = []
    for path, text, sentences in documents:
        # The toolkit's own reader says whether this file cites anything at all, and which keys
        # it knows; which of them a given sentence carries is read from the sentence, because a
        # citation group can span lines and a line can hold two sentences.
        known = {use.citekey for use in find_citations(text, path)}
        if not known:
            continue
        for line, sentence in sentences:
            keys = sorted(
                {
                    # `.rstrip(".,;:")` as `zotero/citations.py` does it: a narrative citation
                    # that ends a sentence is written "as @key." and the stop is not part of the
                    # key, so without this the sentence was on no item at all.
                    key_of(found.group(1))
                    for found in CITEKEY.finditer(sentence)
                    if key_of(found.group(1)) in known
                }
            )
            if not keys:
                continue
            if not _has_words(sentence):
                # A paragraph that is nothing but a citation — the splitter joins a claimless
                # piece to the one before it, but a whole paragraph has nothing before it. There
                # is no claim in it to judge, so nobody is asked about it.
                continue
            cited.append(CitedSentence(path, line, sentence, tuple(keys)))
    return cited


def _manuscript(project) -> list[Document]:
    """Every manuscript file, split into sentences once, with its comments blanked.

    Once, because every value's uses are looked for in these: splitting inside that loop is a
    whole manuscript re-read per key, and a real paper has a hundred or more of them.

    Blanked, with `text/masking.py`'s own function, because a sentence a draft has commented out
    is not a sentence of the paper — and a co-author sent "Dropped from this draft: the risk
    doubles in adults over 65 [@key]" as a claim to check has been asked about nothing. Blanking
    keeps every offset and line ending, so the lines a reader is pointed at stay right.
    """
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.masking import blank_comments

    documents: list[Document] = []
    for path in source_files(project.path("manuscript")):
        body = blank_comments(path.read_text(encoding="utf-8", errors="replace"))
        documents.append((path, body, _sentences_of(body)))
    return documents


def _uses_of(key: str, documents: list[Document], folder: Path) -> list[dict]:
    """Where the manuscript uses one binding, as sentences a reader can judge. `file` is
    the sentence's file under `manuscript/`, which `impact` matches an answer by: `section`,
    the file's name, is what a co-author is shown and what the item's digest holds, and a
    file of the main text and one of the supplement may share it (F17 of the Known-gaps
    triage)."""
    found: list[dict] = []
    for path, text, sentences in documents:
        if not _uses_binding(text, key):
            continue
        for line, sentence in sentences:
            if _uses_binding(sentence, key):
                found.append(
                    {
                        "text": _without_bindings(sentence),
                        "section": path.name,
                        "file": _section(path, folder),
                        "line": line,
                    }
                )
    return found[:8]


def _bib_records(project) -> dict[str, dict[str, str]]:
    """Every entry of `references.bib`, as fields, read by one reader everywhere.

    There were two: pandoc where it was on the path, and the small reader below where it was not.
    They disagreed on 58 of 58 references of a real bibliography, so a page built on one machine
    and imported on another refused every reference answer, saying the item had changed when
    nothing had. That is the digest's own guarantee fired on the state of a machine, and the
    message was false. pandoc also dropped a particle ("von Elm, Erik" shown as "Elm, Erik") and
    lower-cased an unbraced title, proper nouns and all, on a page whose question is whether the
    reference is right. So a digest depends on the paper and on nothing about the machine: the
    fields as the file writes them.
    """
    path = project.path("literature") / "references.bib"
    if not path.is_file():
        return {}
    return _records_read_here(path)


Holdings = Callable[[str], "tuple[str, str] | None"]


def stored_pdfs(project, literature=None) -> Callable[[str], list[Path]]:
    """The PDFs on this computer that are a cited work's full text, by its citation key, its
    filed copy first: the copies `holdings` counts, of that kind."""
    from manuscript_guard.literature.sources import PDF_SUFFIXES, is_abstract, stored_files

    folder = project.path("literature") / "sources"
    named, read_as_abstract = _named_copies(project, literature)

    def stored(key: str) -> list[Path]:
        filed = stored_files(folder, key) if folder.is_dir() else []
        found = {}
        for path in [*filed, *named.get(key, [])]:
            if (path.suffix.lower() in PDF_SUFFIXES and not is_abstract(path)
                    and _same(path) not in read_as_abstract):  # fmt: skip
                found.setdefault(_same(path), path)
        return list(found.values())

    return stored


def _source(project, key: str, path: Path, passage: str) -> dict | None:
    """What an item says of a passage it quotes from the PDF at `path`, "" where it quotes
    none, for `checker build` to show the page; None for a file outside the project's folder."""
    try:
        file = Path(os.path.abspath(path)).relative_to(os.path.abspath(project.root)).as_posix()
    except ValueError:
        return None
    return {"key": key, "file": file, "passage": passage}


def _sources(project, quoted: Iterable[tuple[str, list[Path], str]]) -> list[dict]:
    """One entry for each passage quoted, from the first file of its work."""
    found = (_source(project, key, paths[0], passage) for key, paths, passage in quoted
             if key and paths)  # fmt: skip
    return [one for one in found if one is not None]


def holdings(project, literature=None) -> Holdings:
    """What this computer holds of each cited work, by its citation key: None where its full
    text is stored, and otherwise its state and what is to be said of it.

    A copy is a file of a kind G7 reads as the work (`_a_work_kind`, so never a table or a
    citation file): one of `literature/sources/` under the work's filed name (`stored_files`),
    one a ledger entry citing the work names as its `source_file`, or one
    `literature/sources.yaml` records as the work's, each of the last two read as G7 reads a
    ledger's (`_named_copies`). One the record lists and git keeps out of the
    repository is on another computer, as in CI. An abstract alone is a part of the work, not
    the work, whether it is here or away: a file named `<key>.abstract.<suffix>`, or one every
    ledger entry naming it reads at `depth: abstract-only`, whatever its name (round 2 of
    #810)."""
    from manuscript_guard.literature.away import away
    from manuscript_guard.literature.sources import is_abstract, stored_files

    folder = project.path("literature") / "sources"
    kept = away(project)
    named, read_as_abstract = _named_copies(project, literature)

    def an_abstract(path: Path) -> bool:
        return is_abstract(path) or _same(path) in read_as_abstract

    def held(key: str) -> tuple[str, str] | None:
        filed = stored_files(folder, key) if folder.is_dir() else []
        files = [path for path in filed if _a_work_kind(path)] + named.get(key, [])
        if any(not an_abstract(path) for path in files):
            return None
        elsewhere = [name for name in kept.of(key) if _a_work_kind(name)]
        whole = [name for name in elsewhere if not an_abstract(folder / name)]
        if whole:
            return KEPT_AWAY, (f"A copy of @{key} ({', '.join(whole)}) is recorded in "
                               "literature/sources.yaml, kept out of git, and is not on the "
                               "computer that built this page")  # fmt: skip
        if files:
            return ONLY_ABSTRACT, f"Only the abstract of @{key} is stored ({files[0].name})"
        if elsewhere:
            return ONLY_ABSTRACT, (f"Only the abstract of @{key} ({', '.join(elsewhere)}) is "
                                   "recorded in literature/sources.yaml, kept out of git, and it "
                                   "is not on the computer that built this page")  # fmt: skip
        return NOTHING_STORED, f"No copy of @{key} is stored in literature/sources/"

    return held


def _a_work_kind(name: str | Path) -> bool:
    """Whether a file so named is of a kind G7 reads as the work: one `read_source` reads (text
    of any kind, a file with no suffix, HTML, a PDF), and not a table or a citation file
    (round 3 of #810). A Word document G7 does not read at all."""
    from manuscript_guard.literature.sources import HTML_SUFFIXES, PDF_SUFFIXES, TEXT_SUFFIXES

    suffix = Path(name).suffix.lower()
    read = TEXT_SUFFIXES | HTML_SUFFIXES | PDF_SUFFIXES | {""}
    return suffix in read and suffix not in _NOT_A_WORK


def _same(path: Path) -> str:
    """A path as two spellings of one file compare: a ledger's `sources/x.txt` from
    `literature/` and the filed name found in `literature/sources/`."""
    return os.path.normcase(os.path.abspath(path))


def _named_copies(project, literature) -> tuple[dict[str, list[Path]], frozenset[str]]:
    """The files on this computer named as a cited work's copy, by its key, and the files the
    ledger reads only as an abstract (`_same`).

    A ledger entry's `source_file` is read as G7 reads it (gates/literature.py,
    gates/citations.py): its spaces taken off, from `literature/`. Each file the record lists
    is read from `literature/sources/`. Either is a copy only of a kind G7 reads as the work
    (`_a_work_kind`): never a table or a citation file, nor a Word document, which G7 cannot
    read (rounds 2 and 3 of #810). A file is read as an abstract where each entry naming it
    says `depth: abstract-only`: the ledger says what the file is, and nothing reads the
    file to see (Known gaps)."""
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.contracts.literature import ABSTRACT_ONLY
    from manuscript_guard.literature.copies import read_record

    root = project.path("literature")

    def the_work(path: Path) -> bool:
        return _a_work_kind(path) and path.is_file()

    named: dict[str, list[Path]] = {}
    depths: dict[str, set[str]] = {}
    for value in (literature.values.values() if literature is not None else ()):
        detail = value.detail or {}
        source = str(detail.get("source_file") or "").strip()
        if not source or other_computer(source, project.root):
            continue
        path = root / source
        depths.setdefault(_same(path), set()).add(str(detail.get("depth") or ""))
        key = str(detail.get("citekey") or "")
        if key and the_work(path):
            named.setdefault(key, []).append(path)
    try:
        recorded = read_record(project)
    except (ContractError, OSError):
        recorded = {}  # a record that cannot be read vouches for no copy, as for G7
    for name, entry in recorded.items():
        path = root / "sources" / name
        if isinstance(entry, dict) and entry.get("key") and the_work(path):
            named.setdefault(str(entry["key"]), []).append(path)
    read_as_abstract = frozenset(where for where, said in depths.items()
                                 if said == {ABSTRACT_ONLY})  # fmt: skip
    return named, read_as_abstract


def _unstored(held: Holdings, keys, shown: set[str],
              records: dict[str, dict[str, str]] | None = None,
              excepted: Callable[[str], dict | None] | None = None) -> list[dict]:  # fmt: skip
    """What an item says of each work it cites that this computer holds no full copy of.

    `shown` holds the works some of whose words the item quotes (a ledger quote, a passage
    recorded): those words are the author's copy, and nothing on the page holds them to the
    work. A work none of whose words are shown leaves the co-author the reference alone.
    `records` are the entries of references.bib, whose DOI gives the link a work is had by.
    `excepted` gives the exception of a work whose document cannot be had, as the page shows it
    (`exception_shown`), or None. A work that is a program or data (`@software`, `@dataset`)
    needs no copy, and nothing is said of it (Basile, 2026-12-11).
    Outside the item's digest (`items.digest_of`), as how to read an item is: a copy stored
    afterwards changes nothing a person was asked."""
    from manuscript_guard.gates.identifiers import doi_of
    from manuscript_guard.literature.exceptions import needs_a_copy
    from manuscript_guard.literature.sources import filed_name

    said = []
    for key in dict.fromkeys(keys):
        # The toolkit's own key whether references.bib holds it or not: the build adds its
        # entry (round 1 of #1051: cited with no entry, it stopped `checker build`).
        if not needs_a_copy(key, (records or {}).get(key)):
            continue
        found = held(key)
        if found is None:
            continue
        state, words = found
        exception = excepted(key) if excepted is not None else None
        then = (", so the words quoted above are as the author copied them, and nothing here "
                "holds them to the work." if key in shown else
                ", and this page shows none of its words: to answer, read the work itself, or "
                'answer "not sure".')  # fmt: skip
        how = (" The author can build the page on the computer that holds it, or store it again "
               "with `manuscript-guard sync-sources`." if state == KEPT_AWAY else
               " The author says it cannot be had: why, and what stands in for it, is below."
               if exception else
               " The author adds a copy with `manuscript-guard sync-sources`, or by saving its "
               f"PDF as literature/sources/{filed_name(key, '.pdf')}.")  # fmt: skip
        entry = {"key": key, "state": state, "says": words + then + how}
        if exception and state != KEPT_AWAY:
            entry["exception"] = exception
        doi = doi_of((records or {}).get(key, {}))
        if doi:
            entry["link"] = f"https://doi.org/{doi}"
        said.append(entry)
    return said


@dataclass(frozen=True)
class Missing:
    """A cited work the items name of which this computer holds no full copy: what it holds,
    the DOI's link, "" where references.bib gives none, and how many items cite it."""

    key: str
    state: str
    link: str
    items: int
    #: Whether an exception the author signed says its document cannot be had.
    excepted: bool = False


def missing_sources(items) -> list[Missing]:
    """Each such work once, in the order the items first name it."""
    found: dict[str, Missing] = {}
    for item in items.items:
        for entry in item.get("unstored") or ():
            key = str(entry["key"])
            before = found.get(key)
            found[key] = Missing(key, str(entry["state"]), str(entry.get("link") or ""),
                                 (before.items if before else 0) + 1,
                                 bool(entry.get("exception")))  # fmt: skip
    return list(found.values())


def not_gathered(items) -> list[Missing]:
    """The works the items cite with neither a full copy stored, here or kept out of git, nor
    an exception that counts: while one is left, `checker build` writes no page (Basile,
    2026-12-11)."""
    return [one for one in missing_sources(items) if one.state != KEPT_AWAY and not one.excepted]


@dataclass(frozen=True)
class Excepts:
    """The exceptions of the cited works whose document cannot be had and that count
    (`gates/gathered.gathered`), each as the page shows it."""

    entries: dict
    shown: dict

    def of(self, key: str) -> dict | None:
        return self.shown.get(key)


def excepts(project, literature=None) -> Excepts:
    """The exceptions that count, read once for the items: of the works the file names, so that
    the manuscript is not read again here, and a file of it that cannot be read is the items'
    to say."""
    from manuscript_guard.gates.gathered import gathered
    from manuscript_guard.literature.copies import read_wanted
    from manuscript_guard.literature.exceptions import read_exceptions

    named = list(read_exceptions(project).works)
    if not named:
        return Excepts({}, {})
    found = gathered(project, literature, keys=named)
    if not found.excepted:
        return Excepts({}, {})
    wanted = read_wanted(project)
    return Excepts(dict(found.excepted), {
        key: exception_shown(project, entry, wanted.get(key), found.away, literature)
        for key, entry in found.excepted.items()})  # fmt: skip


#: The most of a stand-in's text a page carries: an abstract, or an excerpt typed by hand.
_STAND_IN_TEXT = 6000


def exception_shown(project, entry, tried: dict | None, away=frozenset(),
                    literature=None) -> dict:  # fmt: skip
    """An exception as the page shows it: why, who says so and when, what stands in, its text
    where it is text, and what `sync-sources` tried."""
    from manuscript_guard.literature.exceptions import ABSTRACT, EXCERPT, SECONDARY

    shown: dict[str, Any] = {"reason": entry.reason, "why": entry.why(), "by": entry.by,
                             "signed_on": entry.signed_on}  # fmt: skip
    if entry.entered_by:
        shown["entered_by"] = entry.entered_by
    text = ""
    if entry.instead == ABSTRACT:
        abstract = _abstract_file(project, entry.key, literature)
        text = _text_of(abstract)
        shown["instead"] = ("Its abstract stands in, below." if text else
                            "Its abstract stands in; it is not on the computer that built this "
                            "page.")  # fmt: skip
    elif entry.instead == SECONDARY:
        shown["instead"] = (f"@{entry.secondary}, which reports it, stands in: its page is "
                            "shown below where its PDF is stored.")  # fmt: skip
    elif entry.instead == EXCERPT:
        path = project.path("literature") / entry.file
        text = "" if path.suffix.lower() == ".pdf" else _text_of(path)
        here = path.is_file() and entry.file not in away
        shown["instead"] = (f"The author's own copy of the cited words ({entry.file}) stands in, "
                            "below." if here else
                            f"The author's own copy of the cited words ({entry.file}) stands in; "
                            "it is not on the computer that built this page.")  # fmt: skip
    else:
        shown["instead"] = "Nothing stands in for it: the reference is all there is to read."
    if text:
        shown["text"] = text[:_STAND_IN_TEXT] + (" …" if len(text) > _STAND_IN_TEXT else "")
    if isinstance(tried, dict) and tried.get("tried"):
        shown["tried"] = [str(one) for one in tried["tried"]]
        shown["tried_since"] = str(tried.get("since") or "")
    return shown


def _stand_ins(project, unstored: list[dict], found: Excepts, held: Holdings,
               stored: Callable[[str], list[Path]]) -> list[tuple[str, list[Path], str]]:
    """The PDFs the exceptions of an item's works say stand in, for their pages to be drawn as a
    stored work's are: the secondary work's copy, with the passage that reports the work where
    the exception gives one, or the author's excerpt."""
    from manuscript_guard.literature.exceptions import EXCERPT, SECONDARY

    read = []
    for one in unstored:
        entry = found.entries.get(str(one["key"])) if one.get("exception") else None
        if entry is None:
            continue
        if entry.instead == SECONDARY and held(entry.secondary) is None:
            read.append((entry.secondary, stored(entry.secondary), entry.passage))
        elif entry.instead == EXCERPT:
            path = project.path("literature") / entry.file
            if path.suffix.lower() == ".pdf" and path.is_file():
                read.append((entry.key, [path], ""))
    return read


def _abstract_file(project, key: str, literature=None) -> Path | None:
    """The work's abstract on this computer, as `holdings` finds it: a file under its filed name
    `<key>.abstract.<suffix>`, or one every ledger entry naming it reads as the abstract."""
    from manuscript_guard.literature.sources import is_abstract, stored_files

    folder = project.path("literature") / "sources"
    named, read_as_abstract = _named_copies(project, literature)
    filed = stored_files(folder, key) if folder.is_dir() else []
    found = [path for path in [*filed, *named.get(key, [])]
             if path.is_file() and (is_abstract(path) or _same(path) in read_as_abstract)]
    return found[0] if found else None


def _text_of(path: Path | None) -> str:
    """A stand-in's text, "" where there is none here or it cannot be read. A text file is shown
    with its lines as written; `read_source` joins them, for matching."""
    from manuscript_guard.literature.sources import UnreadableSource, read_source

    if path is None or not path.is_file():
        return ""
    try:
        if path.suffix.lower() in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="replace").strip()
        return read_source(path).strip()
    except (UnreadableSource, OSError, ValueError):
        return ""


def unstored_lines(items) -> list[str]:
    """What `checker build` prints of the items that cite a work with no copy on this computer:
    how many items, then one line per group, each work by its key with how many items cite it,
    what is held of it and the name its PDF is to be saved under, then each work's DOI link,
    and what to do. Empty where every cited work's copy is here."""
    from manuscript_guard.literature.sources import filed_name

    titles = {str(group.get("id")): str(group.get("title") or group.get("id"))
              for group in items.groups}  # fmt: skip
    found: dict[str, dict[str, list]] = {}
    total = 0
    for item in items.items:
        entries = item.get("unstored") or ()
        # Items, not works: a sentence citing two missing works is one item (round 1 of #810).
        total += 1 if entries else 0
        for entry in entries:
            exception = entry.get("exception") or {}
            counted = found.setdefault(str(item.get("group")), {}).setdefault(
                str(entry["key"]), [0, entry["state"], str(exception.get("reason") or "")])
            counted[0] += 1
    if not found:
        return []
    lines = [f"{total} item(s) on the page cite a work with no copy stored on this computer, and "
             "say so to the co-author:"]  # fmt: skip

    def said(key: str, count: int, state: str, reason: str) -> str:
        # The name `stored_files` finds it by: a key's characters a file name cannot hold
        # written `_` (round 1 of #810).
        where = ("" if state == KEPT_AWAY else
                 f"; its exception ({reason}) is shown" if reason else
                 f"; save its PDF as literature/sources/{filed_name(key, '.pdf')}")  # fmt: skip
        return f"@{key}, {count} item{'' if count == 1 else 's'} ({state}{where})"

    for group, works in found.items():
        listed = ", ".join(said(key, *counted) for key, counted in works.items())
        lines.append(f"  {titles.get(group, group)}: {listed}")
    lines.append("The link of each work:")
    lines += [f"  @{one.key}: {one.link or NO_LINK}" for one in missing_sources(items)]
    if any(not one.excepted for one in missing_sources(items)):
        lines.append("Store them before the pages are sent, with `manuscript-guard sync-sources` "
                     "(the literature-verify skill gets a paywalled one through the author's own "
                     "browser), or save each PDF under the name given; then build the pages "
                     "again. sync-sources looks again at each run for a work with an exception, "
                     "too.")  # fmt: skip
    else:
        lines.append("Each has an exception, which its items show with what stands in for it. "
                     "sync-sources looks again at each run, and a copy it stores is shown "
                     "instead.")  # fmt: skip
    return lines


def _quoted_pdf(project, detail: dict, stored: Callable[[str], list[Path]]) -> list[Path]:
    """The PDF a ledger entry's quote is looked for in: the file it names, where that is a PDF
    and not the work's abstract, else the work's own copy, a quote taken from its saved page or
    its abstract being in the paper too."""
    from manuscript_guard.contracts.literature import ABSTRACT_ONLY
    from manuscript_guard.literature.sources import is_abstract

    source = str(detail.get("source_file") or "").strip()
    if other_computer(source, project.root):
        return stored(str(detail.get("citekey") or ""))
    path = project.path("literature") / source
    abstract = is_abstract(path) or detail.get("depth") == ABSTRACT_ONLY
    if path.suffix.lower() == ".pdf" and not abstract and path.is_file():
        return [path]
    return stored(str(detail.get("citekey") or ""))


def _literature_items(project, literature, documents,
                      excepted: Excepts | None = None) -> list[dict]:  # fmt: skip
    records = _bib_records(project)
    held = holdings(project, literature)
    stored = stored_pdfs(project, literature)
    found = excepted if excepted is not None else excepts(project, literature)
    items = []
    for key, value in sorted(literature.values.items()):
        detail = value.detail or {}
        quote = str(detail.get("quote") or "")
        shown = str(value.display or value.value)
        facts = [["Value as printed", shown]]
        wanted = (
            ("Unit", "unit"),
            ("Cited", "citekey"),
            ("Source", "source"),
            ("Where in the source", "locator"),
        )
        for label, field in wanted:
            if detail.get(field):
                facts.append([label, _plain(detail[field])])
        evidence: list[dict] = []
        if quote:
            evidence.append(
                {
                    "kind": "quote",
                    "caption": f"{detail.get('citekey', 'the source')}"
                    + (f", {detail['locator']}" if detail.get("locator") else ""),
                    "text": quote,
                    "mark": [shown],
                    "note": "the sentence this value was taken from, as the source prints it",
                }
            )
        if detail.get("source_file"):
            evidence.append(
                {
                    "kind": "facts",
                    "caption": "the stored copy",
                    "rows": [["File", str(detail["source_file"])],
                             ["Read at", str(detail.get("depth") or "")]],
                }
            )
        if detail.get("statement"):
            # An attested value has no quote and no stored file, by definition: it rests on a
            # person having read something the toolkit could not keep. That person's statement
            # is what there is to check, and a co-author should be told it is all there is.
            rows = [["Attested by", _plain(detail.get("attested_by") or "")]]
            if detail.get("attested_on"):
                rows.append(["Attested on", _plain(detail["attested_on"])])
            evidence.append(
                {
                    "kind": "facts",
                    "caption": "no stored source — the author's attestation",
                    "rows": rows,
                    "note": _plain(detail["statement"]),
                }
            )
        item = {
            "id": _identifier("lit", key),
            "group": "literature",
            "title": f"{shown} — lit.{key}",
            "facts": facts,
            "sentences": _uses_of(f"lit.{key}", documents, project.path("manuscript")),
            "evidence": evidence or [{"kind": "none"}],
        }
        # An attested value has no stored copy by definition, and its attestation says so.
        cited = str(detail.get("citekey") or "")
        unstored = (_unstored(held, [cited], {cited} if quote else set(), records, found.of)
                    if cited and not detail.get("statement") else [])  # fmt: skip
        if unstored:
            item["unstored"] = unstored
        pdf = _quoted_pdf(project, detail, stored) if quote else []
        sources = _sources(project, [(cited, pdf, quote),
                                     *_stand_ins(project, unstored, found, held, stored)])
        if sources:
            item["sources"] = sources
        items.append(item)
    return items


def _claim_items(project, literature, documents, passages=(),
                 excepted: Excepts | None = None) -> list[dict]:  # fmt: skip
    from manuscript_guard.literature.passages import Belonging

    belonging = Belonging(passages)
    stored = stored_pdfs(project, literature)
    quoted: dict[str, list[dict]] = {}
    for value in literature.values.values():
        detail = value.detail or {}
        if detail.get("citekey") and detail.get("quote"):
            quoted.setdefault(str(detail["citekey"]), []).append(
                {"quote": str(detail["quote"]), "locator": str(detail.get("locator") or ""),
                 "value": str(value.display or value.value),
                 "pdf": _quoted_pdf(project, detail, stored)}
            )

    records = _bib_records(project)
    held = holdings(project, literature)
    found = excepted if excepted is not None else excepts(project, literature)
    items = []
    seen: set[str] = set()
    for cited in cited_sentences(documents):
        path, line, sentence, keys = cited.path, cited.line, cited.text, cited.keys
        identifier = claim_identifier(cited)
        if identifier in seen:
            # One sentence written twice in a file is one claim, and asking it twice would
            # also give two items one id, which the schema refuses for the whole build.
            continue
        seen.add(identifier)
        facts = [["Cites", ", ".join("@" + k for k in keys)]]
        evidence: list[dict] = []
        shown: set[str] = set()
        read: list[tuple[str, list[Path], str]] = []
        for key in keys:
            record = records.get(key, {})
            rows = _rows_for(record, CITED_FIELDS)
            if rows:
                evidence.append({"kind": "facts", "caption": f"@{key}", "rows": rows})
            belong = list(belonging.of(cited, key))
            passages = [_passage_evidence(key, one) for one in belong]
            evidence += passages
            read += [(key, stored(key), one.passage) for one in belong]
            if passages or quoted.get(key):
                shown.add(key)
            else:
                read.append((key, stored(key), ""))
            for one in quoted.get(key, [])[:4]:
                read.append((key, one["pdf"], one["quote"]))
                evidence.append(
                    {
                        "kind": "quote",
                        "caption": f"@{key}, quoted in the ledger"
                        + (f": {one['locator']}" if one["locator"] else ""),
                        "text": one["quote"],
                        "note": f"for the value {one['value']}",
                    }
                )
        item = (
            {
                # Keyed on the file and the sentence as written, and on nothing else.
                # The line was in it, so adding one paragraph to the Introduction threw away
                # every claim answer below — the case DESIGN.md said had been removed, which
                # had been removed from the digest and left here. The sentence is taken whole
                # rather than cut at 80 characters, so two long sentences with the same
                # opening are two items.
                "id": identifier,
                "group": "claim",
                "title": _short(_without_bindings(sentence)),
                "facts": facts,
                "sentences": [
                    {
                        "text": _without_bindings(sentence),
                        "section": path.name,
                        "file": _section(path, project.path("manuscript")),
                        "line": line,
                    }
                ],
                "evidence": evidence or [{"kind": "none"}],
            }
        )
        unstored = _unstored(held, keys, shown, records, found.of)
        if unstored:
            item["unstored"] = unstored
        sources = _sources(project, read + _stand_ins(project, unstored, found, held, stored))
        if sources:
            item["sources"] = sources
        items.append(item)
    return items


def claim_identifier(cited: CitedSentence) -> str:
    """The identifier of the claim item that asks about `cited`: one for a sentence written
    twice in a file. Keyed on the sentence as it prints: an anchor added to it gave the claim a
    new id, and the answer a co-author had given about the same printed words was lost. A
    sentence with no anchor keeps the id it had."""
    return _identifier("claim", str(cited.path.name), " ".join(
        without_anchors(cited.text).split()))  # fmt: skip


def _passage_evidence(key: str, held) -> dict:
    """The passage recorded as supporting a sentence, for a co-author to read against it.

    Its words and its locator only, which are in the item's digest: a passage replaced after a
    co-author read it leaves their answer about one they never saw. Neither whether G7 found
    it in the stored copy, which depends on the PDF reader of the machine that built the page,
    nor what the author judged of it, which would tell the co-author the answer before they
    read."""
    return {
        "kind": "quote",
        "caption": f"@{key}, the passage recorded as supporting this sentence: {held.locator}",
        "text": held.passage,
        "note": "the cited work's words, as the author copied them from its stored copy",
    }


#: What follows a key's filed name in the name of one of its stored copies.
_ONE_COPY = re.compile(r"\.(?:abstract\.)?[^.]+")


def reference_items(project, literature, keys: Iterable[str]) -> dict[str, dict]:
    """The reference item of each of `keys` that `references.bib` holds, as the checker asks
    it now, its digest included: what a co-author's answer on it is held to (G7's
    `identifier-key-unconfirmed`)."""
    from manuscript_guard.checking.items import digest_of

    wanted = frozenset(keys)
    items = _reference_items(project, literature, wanted)
    by_id = {_identifier("ref", key): key for key in wanted}
    return {by_id[item["id"]]: {**item, "digest": digest_of(item)} for item in items}


def _reference_items(project, literature, only: frozenset[str] | None = None) -> list[dict]:
    cited = {
        str((value.detail or {}).get("citekey"))
        for value in literature.values.values()
        if (value.detail or {}).get("citekey")
    }
    from manuscript_guard.literature.away import away
    from manuscript_guard.literature.sources import filed_name

    kept = away(project)
    items = []
    for key, record in sorted(_bib_records(project).items()):
        if only is not None and key not in only:
            continue
        facts = _rows_for(record, REFERENCE_FIELDS)
        # Under the name a source is filed by, the key's `:` and `/` made `_`, or a copy of an
        # identifier key was never found; and that name with one suffix, or `.abstract.` and
        # one: a DOI holds dots, and the copy of `<doi>.s001` is not `<doi>`'s (round 2 of 2c).
        sources = project.path("literature") / "sources"
        stem = filed_name(key, ".")[:-1]
        stored = sorted(path.name for path in sources.glob(stem + ".*")
                        if _ONE_COPY.fullmatch(path.name[len(stem):])
                        ) if sources.is_dir() else []  # fmt: skip
        said = ", ".join(stored)
        # A copy recorded, kept out of git and not on this computer, as in CI.
        elsewhere = kept.of(key)
        if elsewhere:
            said += ("; " if said else "") + (
                f"{', '.join(elsewhere)}, recorded in literature/sources.yaml, kept out of "
                "git and not on this computer")  # fmt: skip
        rows = [["Stored copy", said or "none in the project"]]
        if key in cited:
            rows.append(["Quoted from", "yes — a value in the ledger comes from this source"])
        items.append(
            {
                "id": _identifier("ref", key),
                "group": "reference",
                "title": _short(f"{key}: {_field(record, ('title',))}"),
                "facts": facts,
                "evidence": [{"kind": "facts", "caption": "what the project holds", "rows": rows}],
            }
        )
    return items


def _author_items(project) -> list[dict]:
    document = project.authors or {}
    people = document.get("authors") or []
    # An author's affiliations are ids in the file, and the text is held once at the top. The
    # person asked to check their own affiliation needs the text, not the id.
    texts = {
        str(place.get("id")): str(place.get("text") or "")
        for place in document.get("affiliations") or []
    }
    items = []
    for person in people:
        name = " ".join(str(person.get(part, "")) for part in ("given", "family")).strip()
        facts = []
        for label, field in (("Degrees", "degrees"), ("ORCID", "orcid"), ("Email", "email"),
                             ("Corresponding author", "corresponding")):
            if person.get(field):
                facts.append([label, _plain(person[field])])
        for which in person.get("affiliations") or []:
            facts.append(["Affiliation", texts.get(str(which)) or _plain(which)])
        if person.get("credit"):
            facts.append(["CRediT roles", _plain(person["credit"])])
        if person.get("competing_interests"):
            facts.append(["Competing interests", _plain(person["competing_interests"])])
        items.append(
            {
                # Name, identifier and address: two authors of one name would otherwise share an
                # id, and the schema refuses the whole build for it.
                "id": _identifier(
                    "author",
                    name,
                    str(person.get("orcid") or ""),
                    str(person.get("email") or ""),
                ),
                "group": "author",
                "title": name or "an author with no name",
                "facts": facts,
                "evidence": [
                    {
                        "kind": "none",
                        "caption": "the project's record of this author",
                        "note": "Nothing is stored to check this against: it is what the "
                        "submission will say about this person, and the person is the source. "
                        "Say what is wrong in the box.",
                    }
                ],
            }
        )
    return items


def produce(project) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Everything the toolkit can offer a co-author for this project, and what it could not read.

    The second half matters: one ledger entry that fails its schema takes **every** literature
    value out of the round, because the contract reads the file as a whole. That used to happen
    in silence — a page with two items instead of a hundred and thirty, and three ordinary lines
    of output. The warnings come back with the document now, and `build` prints them.
    """
    document, unread, _notes, _unavailable = produce_with_notes(project)
    return document, unread


def _method_items(project) -> tuple[list[dict], list[str], str | None]:
    """The methods group (`checking/methods.py`): each claim G9 reads and each Methods
    paragraph that points at no step; the lines `build` prints about what is not sent; and,
    where the group could not be made at all, why.

    Read as G9 reads them, strictly, with the results the claims bind: a manuscript file that
    is not UTF-8, or a results file that cannot be read, leaves the group out, and says which
    file, while the other groups, which read neither so, are sent as before."""
    from manuscript_guard.checking.methods import method_items, ran_of
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.gates.methods import anchored
    from manuscript_guard.gates.pointers import display_numbers

    try:
        claims, open_ = anchored(project)
        if not claims and not open_:
            return [], [], None
        # What a cross-reference prints, "Figure 1", where the document's count is exact.
        numbers = display_numbers(project).bindings()
        namespace, results = load_namespace(project)[:2]
    except ContractError as exc:
        return [], [], f"the Methods could not be read: {exc}"
    shown = {ref: str(value.display or value.value) for ref, value in namespace.items()}
    folder = project.path("manuscript")
    items, notes = method_items(claims, open_, folder=folder, ran=ran_of(project, results),
                                shown=numbers | shown, order=_reading_order(folder))  # fmt: skip
    return items, notes, None


def _reading_order(folder: Path) -> tuple[str, ...]:
    """The manuscript's files under `manuscript/` as the documents print them: the main
    text's, then the supplement's."""
    from manuscript_guard.gates.numbers import is_supplementary, printed_order, source_files

    files = source_files(folder)
    main = printed_order([p for p in files if not is_supplementary(folder, p)],
                         supplementary=False)  # fmt: skip
    supplement = printed_order([p for p in files if is_supplementary(folder, p)],
                               supplementary=True)  # fmt: skip
    return tuple(p.relative_to(folder).as_posix() for p in (*main, *supplement))


def produce_with_notes(
    project,
) -> tuple[dict[str, Any], tuple[str, ...], tuple[str, ...], dict[str, str]]:
    """As `produce`; the lines `build` prints about the methods group, each claim not sent and
    each script changed, missing or unrecorded since its run; and each group that could not be
    made this run, with why: its answers cannot be told apart from answers about items gone,
    so `import` refuses them with that reason (`Items.unavailable`)."""
    from manuscript_guard.contracts.literature import load_literature
    from manuscript_guard.literature.passages import read_passages

    literature, report = load_literature(project.path("literature"))
    # A passages file that cannot be used takes every passage off the page, and says so as the
    # ledger does.
    passages, passages_report = read_passages(project.path("literature"))
    unread = tuple(
        f"{finding.code}: {finding.message}"
        for finding in (*report.failures, *passages_report.failures)
    )
    documents = _manuscript(project)
    methods, notes, failed = _method_items(project)
    unavailable = {METHODS_GROUP["id"]: failed} if failed else {}

    found = excepts(project, literature)
    items = (
        _literature_items(project, literature, documents, found)
        + _claim_items(project, literature, documents, passages, found)
        + methods
        + _reference_items(project, literature)
        + _author_items(project)
    )
    return {
        "schema": SCHEMA,
        "title": printed_setting(project, "short_title") or printed_setting(project, "title"),
        "groups": [dict(group) for group in GROUPS],
        "items": items,
    }, unread + tuple(f"methods: {why}" for why in unavailable.values()), tuple(notes), unavailable


def merge(
    produced: dict[str, Any], contributed: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, int]]:
    """A project's own items in front of the toolkit's, and its groups first.

    Returns the merged document and, per group, how many of the toolkit's items were left out
    because the project supplies that group itself.

    **A group the project fills is the project's, whole.** Not item by item: the two producers
    make their ids from different inputs, so the same value gets two ids and a co-author is asked
    twice. The project that wrote its own literature items traced each to a row of a source
    document, which is more than the toolkit can see, and it did not do that for the toolkit's
    version to be asked beside it. So a group with one contributed item in it takes none of the
    toolkit's, and the build says how many it left out, because that is a thing worth noticing
    rather than a thing to discover from a co-author.
    """
    offered = contributed or {}
    groups = list(offered.get("groups") or [])
    known = {group["id"] for group in groups}
    groups += [group for group in produced["groups"] if group["id"] not in known]

    items = list(offered.get("items") or [])
    taken = {item["id"] for item in items}
    owned = {item["group"] for item in items}
    # A group is how the page asks its question, so an item in a group nothing declares has no
    # question to put and is not sent. This runs whether or not a project contributed anything:
    # a producer with a group it forgot to declare should fail the same way in both.
    kinds = {group["id"] for group in groups}
    skipped: dict[str, int] = {}
    for item in produced["items"]:
        if item["id"] in taken or item["group"] not in kinds:
            continue
        if item["group"] in owned:
            skipped[item["group"]] = skipped.get(item["group"], 0) + 1
            continue
        items.append(item)
    document = {
        "schema": SCHEMA,
        "title": offered.get("title") or produced.get("title") or "",
        "groups": groups,
        "items": items,
    }
    return document, skipped
