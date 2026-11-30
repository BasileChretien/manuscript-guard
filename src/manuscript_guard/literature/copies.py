"""`manuscript-guard sync-sources`: each cited work's own copy, taken from Zotero.

A co-author asked whether a cited paper says what a sentence says needs the paper, and G7
needs its text to hold a quote to it. The author mostly has both already: Zotero keeps the
PDF or the saved page of the items it holds, saved from the author's browser by the Zotero
Connector or fetched by "Find Available PDF", from an open copy or through the library's
proxy. So this copies, for each work the manuscript cites, what Zotero holds into
`literature/sources/<key>.<suffix>`, the name G7 reads, and lists the works it could not.

What it takes, for each attachment Better BibTeX lists for the key:

* the file, where it is on this computer and is a PDF, a saved page or plain text;
* else Zotero's text of it, `.zotero-ft-cache` in the attachment's folder, which Zotero keeps
  for a file it indexed, where the file is not downloaded here or is an EPUB, filed as
  `<key>.txt`; never for a table or a citation file;
* else nothing, and the reason is said.

The other kinds G7 reads, a table or a citation file, are not taken: attached to an item in
Zotero they are a supplement's data or the item's own reference, not the work's text. Two
different files that would take one name are neither of them copied: which is the article and
which the supplement is not a thing to guess. A file under `literature/sources/` that this
command did not write, or that was changed since it wrote it, is never written over; one it
wrote, and that is as it wrote it, is replaced when Zotero's copy has changed. A file found in
place with Zotero's bytes is entered as the author's, so it stays theirs (round 1 of #361).
Nothing is deleted. What it wrote is recorded in `literature/sources.yaml`: each file's
name, the work, the SHA-256 and size of what was written, and whether it is the file or
Zotero's text. The record holds no path on anyone's computer.

A file saved by hand under a cited work's name, or one the ledger names, is entered in the
record too, as the author's (`from: author`), with its digest as it is now; it is never
replaced. A new project keeps `literature/sources/` out of git and the record in it (Basile,
2026-10-20, confirmed 2026-11-05), so the record is what CI has of the folder: G7 notes a copy
it lists that is not on the computer and git ignores (`away`), where it fails one that nobody
stored. So an entry stays while its file is absent, as it is on every fresh clone (Basile,
2026-11-05, reversing round 2 of #361 for this case): the command's copy is taken again and its
entry rewritten, and nothing is written into the name of an absent file of the author's.

With `--from <folder>` the files are taken from a folder of PDFs named by DOI instead of from
Zotero (`downloads`), under the same rules, and recorded as from the folder with the DOI they
were matched by; with `--inbox <folder>`, from a folder of PDFs matched by the DOI or title
they show (`inbox`). A file one source wrote is not replaced from the other: one paper
downloaded twice can differ in its bytes, and each run would put its own back.

A work none of these gave a full text for is then looked for on the web (`fetching`): its open
copy, its publisher's PDF through this computer's access, else its abstract. What is fetched
is filed by the same rules, and recorded with the URL it was asked at.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.literature.sources import (
    HTML_SUFFIXES,
    PDF_SUFFIXES,
    TEXT_SUFFIXES,
    filed_name,
    stored_files,
)
from manuscript_guard.zotero import Attachment, Reference, client

if TYPE_CHECKING:
    from manuscript_guard.literature.downloads import Offer
    from manuscript_guard.literature.fetching import Work

#: The second version can hold the author's own files (`from: author`), the third the copies
#: fetched from the web and from an inbox; the earlier ones are read as they were written, and
#: the record is written again as the third. A manuscript-guard that reads only the second
#: then says the record is a newer one's and to upgrade, rather than that it is not a record.
SCHEMA = "manuscript-guard/sources/3"
#: The versions this tool reads. A later one was written by a newer manuscript-guard.
READS = ("manuscript-guard/sources/1", "manuscript-guard/sources/2", SCHEMA)
_VERSION = re.compile(r"manuscript-guard/sources/(\d+)")
#: Under `literature/`, beside `sources/` rather than in it, so that it can be kept in git
#: where the sources are not.
RECORD = "sources.yaml"
FOLDER = "sources"
#: The text Zotero keeps of a file it indexed, in the attachment's own folder.
ZOTERO_TEXT = ".zotero-ft-cache"
#: The kinds taken as the work's own text: G7 reads more (`TEXT_SUFFIXES`), but a table or a
#: citation file attached in Zotero is not the work (round 1 of #361).
TAKEN = frozenset(PDF_SUFFIXES | HTML_SUFFIXES | {".txt"})
#: The kinds on this computer whose Zotero text is taken in their place: a book's text, and
#: not a table's or a citation file's, which Zotero may index too (round 2 of #361).
TEXT_IN_PLACE_OF = frozenset({".epub"})
#: A table or a citation file: neither it nor Zotero's text of it is taken, here or not (#364).
NOT_THE_WORK = frozenset(TEXT_SUFFIXES) - TAKEN
#: What `from` says of a PDF taken from the folder named with `--from`.
FROM_FOLDER = "folder"
#: What `from` says of a file the author saved there: recorded, and never replaced.
FROM_AUTHOR = "author"
#: What `from` says of an open copy fetched from the web, of a publisher's PDF fetched
#: through this computer's access, of an abstract fetched from a registry, and of a PDF of
#: the folder named with `--inbox`, matched by the DOI or title it shows.
FROM_OPEN = "open"
FROM_PUBLISHER = "publisher"
FROM_ABSTRACT = "abstract"
FROM_INBOX = "inbox"
#: Who holds the copy each kind came from, as the command names it.
_HOLDERS = {"zotero": "Zotero", "zotero-text": "Zotero", FROM_FOLDER: "the folder",
            FROM_INBOX: "the inbox", FROM_OPEN: "the web", FROM_PUBLISHER: "the web",
            FROM_ABSTRACT: "the web"}  # fmt: skip

COPIED = "copied"
UPDATED = "updated"
UNCHANGED = "unchanged"
KEPT = "kept"
STORED = "stored"
NO_COPY = "no copy"
#: Another item of the same work in Zotero, for the author to merge with the one cited.
TWIN = "another item"
#: A name the record holds, as its schema says.
_NAME = re.compile(r"[A-Za-z0-9_.-]+")
#: Kept, because the other source wrote it: said apart, counted as kept.
_OTHERS = "the other source's"

HEADER = (
    "# Written by `manuscript-guard sync-sources`: the files under literature/sources/, kept\n"
    "# in git where the copies are not. One it copied from Zotero, or from a folder of\n"
    "# downloaded PDFs, it may replace when the copy it came from changes, and only while it\n"
    "# is as the command wrote it. One marked `from: author` was saved there by hand, and is\n"
    "# never replaced. Not edited by hand.\n"
)


class NothingToCopy(Exception):
    """The manuscript cites nothing."""


@dataclass(frozen=True)
class Candidate:
    """A file Zotero or the folder holds for a work, and the name it is filed under."""

    name: str
    origin: Path
    kind: str
    attachment: str | None
    sha256: str
    size: int
    #: What the copy is, as the command says it: "from Zotero", or which file Zotero's text is of.
    about: str = "from Zotero"
    #: The DOI a file of the folder was matched by, or of the work a fetched copy is of.
    doi: str | None = None
    #: Where a fetched copy was asked for: the open copy's URL, the DOI's link, the registry's.
    url: str | None = None
    #: How a fetched or an inbox's PDF showed it is the work: by its "doi" or its "title".
    matched: str | None = None
    #: Which version an open copy is, as OpenAlex says: published, accepted or submitted.
    version: str | None = None


def _holder(kind: str) -> str:
    return _HOLDERS.get(kind, "Zotero")


@dataclass(frozen=True)
class Outcome:
    """What became of one file of a cited work, or of the work where nothing was copied."""

    key: str
    status: str
    said: str
    name: str | None = None


def record_path(project: Project) -> Path:
    return project.path("literature") / RECORD


def read_record(project: Project) -> dict[str, dict[str, Any]]:
    """The files the command wrote, by name. A record it cannot use stops it: without it, it
    cannot tell its own files from the author's."""
    path = record_path(project)
    document = read_structured(path)
    if document is None:
        return {}
    newer = _newer(document)
    if newer is not None:
        raise ContractError(
            f"{path} was written by a newer version of manuscript-guard ({newer}). Upgrade "
            "this one (pip install --upgrade manuscript-guard) and run it again; keep the "
            "record as it is, since it says which files are the authors' own"
        )
    report = validate(document, "sources", path)
    if not report.ok:
        problems = "; ".join(f.message for f in report.failures)
        raise ContractError(
            f"{path}: not a record sync-sources can use ({problems}). Put it right, or delete "
            "it: the files it listed are then treated as put there by hand, and kept"
        )
    return dict(document["files"])


def _newer(document: object) -> str | None:
    """The version a record says it is, where it is one this tool does not know and later."""
    schema = document.get("schema") if isinstance(document, dict) else None
    found = _VERSION.fullmatch(schema) if isinstance(schema, str) else None
    if found is None or schema in READS:
        return None
    return schema if int(found.group(1)) > len(READS) else None


def recorded_names(project: Project) -> frozenset[str] | None:
    """The names under `literature/sources/` the record lists, for G7; None where there is a
    record and it is not one, which then vouches for no copy. Read, never raised on: `check`
    reports a missing copy whatever the record says."""
    try:
        return frozenset(read_record(project))
    except (ContractError, OSError):
        return None


def newer_record(project: Project) -> str | None:
    """The schema of a record a newer manuscript-guard wrote, which this one cannot read, for
    a hint; None for any other record, or none (round 2 of #525: such a record was said to be
    one `sync-sources` did not write)."""
    try:
        return _newer(read_structured(record_path(project)))
    except (ContractError, OSError):
        return None


def recorded_name(source_file: str) -> str | None:
    """The name a ledger's `source_file`, relative to `literature/`, has in the record: that of
    a file directly under `sources/`, or None for a file anywhere else."""
    parts = Path(os.path.normpath(source_file.strip())).parts
    return parts[1] if len(parts) == 2 and parts[0] == FOLDER else None


def write_record(project: Project, files: dict[str, dict[str, Any]]) -> Path:
    path = record_path(project)
    document = {"schema": SCHEMA, "files": {name: files[name] for name in sorted(files)}}
    report = validate(document, "sources", path)
    if not report.ok:
        problems = "; ".join(f.message for f in report.failures)
        raise ContractError(f"the record of copied sources is not valid: {problems}")
    text = HEADER + yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100)
    path.write_bytes(text.encode("utf-8"))
    return path


def digest(path: Path) -> tuple[str, int]:
    """The SHA-256 of a file's bytes, and how many there are."""
    sha = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
            size += len(block)
    return sha.hexdigest(), size


def candidates(key: str, held: list[Attachment]) -> tuple[list[Candidate], list[str]]:
    """The files to copy for a work, and why each attachment that gave none gave none."""
    found: dict[str, dict[str, Candidate]] = {}
    why: list[str] = []
    for one in held:
        if one.path is None:
            why.append("only a link, or an attachment with no file")
            continue
        path = Path(one.path)
        suffix = path.suffix.lower()
        here = path.is_file()
        text = path.parent / ZOTERO_TEXT
        about = "from Zotero"
        if suffix in NOT_THE_WORK:
            why.append(f"a {suffix} file, not taken as the work's text")
            continue
        if here and suffix in TAKEN:
            origin, kind, name = path, "zotero", filed_name(key, suffix)
        elif (not here or suffix in TEXT_IN_PLACE_OF) and text.is_file():
            origin, kind, name = text, "zotero-text", filed_name(key, ".txt")
            about = (
                f"Zotero's text of a {suffix} file"
                if here
                else "Zotero's text of a file that is not on this computer"
            )
        elif here:
            why.append(f"a {suffix or 'suffixless'} file, not taken as the work's text")
            continue
        else:
            why.append(f"its {suffix} file is not on this computer, nor Zotero's text of it")
            continue
        try:
            sha, size = digest(origin)
        except OSError as exc:
            why.append(f"its file could not be read ({exc.strerror or exc})")
            continue
        found.setdefault(name, {}).setdefault(
            sha, Candidate(name, origin, kind, one.item, sha, size, about)
        )
    chosen = []
    for name, versions in found.items():
        if len(versions) == 1:
            chosen.extend(versions.values())
        else:
            why.append(
                f"{len(versions)} {Path(name).suffix} files that differ, and which is the "
                f"work's is not guessed: save it as literature/sources/{name}"
            )
    return chosen, why


#: Where a title's subtitle begins.
_SUBTITLE = re.compile(r"[:.?!;]\s|\s[\u2013\u2014-]\s|[\u2014]")


def _letters(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).casefold()
    return "".join(ch for ch in plain if ch.isalnum())


#: A piece after a title's head that numbers a part of the work, or is its supplement: another
#: work. A number a subtitle only opens with ("10-year follow-up", "no association") is none.
_PART = re.compile(
    r"\s*[(\[]?\s*(?:(?:part|chapter|section|volume|vol|no|number|abstract|study)\.?\s+"
    r"(?:\d+|[ivx]+)\b"
    r"|suppl\w*|appendix|(?:\d+|[ivx]+)[\W_]*\Z)", re.IGNORECASE)  # fmt: skip


def _heads(title: str) -> set[str]:
    """A title as it may be written without its subtitle: each start of it that ends where a
    subtitle begins, unless a piece of what follows numbers a part."""
    return {_letters(title[:found.start()]) for found in _SUBTITLE.finditer(title)
            if not any(_PART.match(piece) for piece in _SUBTITLE.split(title[found.end():]))
            }  # fmt: skip


def _pdfs(held: list[Attachment] | None) -> int:
    """How many PDFs an item holds, here or not: with two, which is the work's is not guessed."""
    return sum(1 for one in held or () if one.path
               and Path(one.path).suffix.lower() in PDF_SUFFIXES)  # fmt: skip


def _same_title(one: str, other: str) -> bool:
    """Whether two titles are one work's, as a record and a publisher's page write them: the same
    letters and digits, whole, or one of them without its subtitle. An equal DOI is not enough:
    the abstracts of a congress's supplement, and a book's chapters, are entered under one, and
    neither is a title's start ("Part 1", "Part 10"; rounds 2 and 3 of #903)."""
    first, second = _letters(one), _letters(other)
    if not first or not second:
        return False
    return first == second or first in _heads(other) or second in _heads(one)


@dataclass(frozen=True)
class Others:
    """How Zotero is asked of a work's other items: the items of a DOI, the names of its
    libraries, the one that answers for a key, and the files of a library's item."""

    items: Callable[[str], list[Reference]] = client.same_doi
    names: Callable[[], dict[int, str]] = client.library_names
    library: Callable[[str, dict[int, str]], str | None] = client.holding_library
    files: Callable[[str, str], list[Attachment]] = client.attachments_in


def _of_the_same_doi(
    key: str,
    work: Work,
    held: bool,
    cited: frozenset[str],
    zotero: Others,
) -> tuple[list[Candidate], list[str], Outcome | None]:
    """The PDF of Zotero's other items of a cited work, why each gave none, and what is said of
    those items (#806). The Zotero Connector saves a work already in the library as a second
    item, with a key of its own and the PDF, while the one cited has none.

    Strict, since what is taken is filed as the work cited (round 1 of #903): an item of the same
    DOI and the same title, that the manuscript does not cite itself; of the cited item's own
    library, where Zotero holds that one, and nothing where the search does not give it; each
    asked for its files in its own library; and its PDF alone, a saved page being as often the
    page with the paywall."""
    found = zotero.items(work.doi or "")
    if not any(one.citekey not in cited for one in found):
        return [], [], None
    # The cited item is the one whose files were asked: a key two libraries hold names two items
    # (round 2 of #903).
    names = zotero.names()
    library = zotero.library(key, names) if held else None
    own = next((one for one in found if one.citekey == key and held
                and one.csl.get("library") == library), None)  # fmt: skip
    if held and own is None:
        return [], [], None
    title = own.title if own is not None else work.title or ""
    # In a library whose name no other has, since its files are asked of it by its name.
    others = [one for one in found if one.citekey not in cited
              and one.csl.get("library") in names.values()
              and (own is None or one.csl.get("library") == own.csl.get("library"))
              and _same_title(one.title, title)]  # fmt: skip
    if not others:
        return [], [], None
    gave: dict[Path, str] = {}
    attached: list[Attachment] = []
    why: list[str] = []
    for one in others:
        for each in zotero.files(str(one.csl.get("library") or ""), one.citekey):
            if not each.path or Path(each.path).suffix.lower() not in PDF_SUFFIXES:
                continue
            if Path(each.path).is_file():
                attached.append(each)
                gave[Path(each.path)] = one.citekey
            else:
                why.append(f"the PDF of @{one.citekey}, of the same DOI, is not on this computer "
                           "(where Zotero syncs its files, open it there once)")  # fmt: skip
    chosen, refused = candidates(key, attached)
    why = list(dict.fromkeys([*why, *refused]))
    chosen = [replace(one, about=f"from Zotero's item @{gave[one.origin]}, of the same DOI")
              for one in chosen]  # fmt: skip
    named = ", ".join(f"@{one.citekey}" for one in others)
    if held:
        said = (f"Zotero also holds this work as {named} (DOI {work.doi}): merge the two in "
                f"Zotero, under Duplicate Items, and keep the citation key {key}")  # fmt: skip
    else:
        said = (f"Zotero holds this work as {named} (DOI {work.doi}) and not as @{key}: give the "
                f"item the citation key {key}, or cite the one it has")  # fmt: skip
    return chosen, why, Outcome(key, TWIN, said)


def _decide(dest: Path, candidate: Candidate, ours: dict[str, Any] | None) -> str:
    if not dest.exists():
        return COPIED
    if not dest.is_file():
        return KEPT
    if ours is not None and ours["from"] == FROM_AUTHOR:
        # The author's, whatever its bytes: recorded so that CI knows it was stored, not so
        # that the command may replace it.
        return UNCHANGED if digest(dest)[0] == candidate.sha256 else KEPT
    current, _ = digest(dest)
    if current == candidate.sha256:
        return UNCHANGED
    if ours is not None and ours.get("sha256") == current:
        return UPDATED if _holder(ours["from"]) == _holder(candidate.kind) else _OTHERS
    return KEPT


def _write(origin: Path, dest: Path) -> tuple[str, int]:
    """Copy through a file beside the destination, so that a copy cut short leaves the old
    file whole; returns the digest of what was written."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=dest.parent, prefix=".sync-sources-")
    os.close(handle)
    try:
        shutil.copyfile(origin, temporary)
        written = digest(Path(temporary))
        os.replace(temporary, dest)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return written


def _entry(key: str, candidate: Candidate, written: tuple[str, int], today: date) -> dict:
    entry: dict[str, Any] = {"key": key, "sha256": written[0], "bytes": written[1]}
    entry["from"] = candidate.kind
    if candidate.attachment:
        entry["attachment"] = candidate.attachment
    for name in ("doi", "url", "matched", "version"):
        if getattr(candidate, name):
            entry[name] = getattr(candidate, name)
    entry["copied"] = today.isoformat()
    return entry


def _size(size: int) -> str:
    for unit, step in (("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= step:
            return f"{size / step:.1f} {unit}"
    return f"{size} bytes"


def _said(status: str, candidate: Candidate, dry_run: bool, ours: str | None = None) -> str:
    where = f"literature/sources/{candidate.name}"
    holder = _holder(candidate.kind)
    what = candidate.about
    if status == COPIED:
        verb = ("would download", "downloaded") if holder == "the web" else ("would copy", "copied")
        return f"{verb[0] if dry_run else verb[1]} {where} ({what}, {_size(candidate.size)})"
    if status == UPDATED:
        verb = "would replace" if dry_run else "replaced"
        return f"{verb} {where} with {holder}'s newer copy ({what}, {_size(candidate.size)})"
    if status == UNCHANGED:
        return f"{where} is {holder}'s copy already"
    if status == _OTHERS:
        other = _holder(ours or "")
        return (
            f"{where} was copied from {other}, and {holder}'s differs: left as it is. Move it "
            f"away to take {holder}'s."
        )
    return (
        f"{where} is not the file {holder} holds, and is not as sync-sources wrote it: left as "
        f"it is. Move it away to take {holder}'s."
    )


def _without_copy(folder: Path, key: str, why: list[str], holder: str = "Zotero",
                  away: tuple[str, ...] = (), noted: frozenset[str] = frozenset(),
                  ) -> Outcome:  # fmt: skip
    """What became of a work nothing was copied for. Each file of the author's that the
    record lists and that is not on this computer (`away`) is said to come from whoever saved
    it. It counts as stored only where G7 notes it rather than fails it (`noted`: git ignores
    it and the copies are not committed); elsewhere the work has no copy (round 1 of #534)."""
    reasons = "; ".join(why) or "no attachment"
    stored = [p.name for p in stored_files(folder, key)]
    said = [f"{', '.join(stored)} is stored already"] if stored else []
    said += [_by_hand_away(name) for name in away if name in noted]
    gone = [_by_hand_away(name) for name in away if name not in noted]
    if said:
        return Outcome(key, STORED, f"nothing to copy from {holder} ({reasons}); "
                       + "; ".join(said + gone))  # fmt: skip
    return Outcome(key, NO_COPY, "no copy: " + "; ".join([reasons, *gone]))


def _by_hand_away(name: str) -> str:
    return (f"literature/sources/{name} was saved there by hand and is not on this computer: "
            "get it from whoever saved it")  # fmt: skip


def _noted(project: Project) -> frozenset[str]:
    """The recorded names G7 notes rather than fails where they are absent: git ignores them
    and the copies are not committed (`literature/away.py`). Asked of git afresh, since the
    record is written again at the end of this run."""
    from manuscript_guard.literature.away import kept_away

    return frozenset(kept_away(project).works)


def _away_of(recorded: dict[str, dict[str, Any]], folder: Path, key: str) -> tuple[str, ...]:
    """The names of the work's files the author saved, as the record lists them, that are not
    on this computer, as on a fresh clone."""
    return tuple(sorted(name for name, entry in recorded.items()
                        if entry["key"] == key and entry["from"] == FROM_AUTHOR
                        and not (folder / name).exists()))  # fmt: skip


def wanted_keys(project: Project) -> list[str]:
    """The works whose copies are kept: those the manuscript cites, in order of first use,
    then those the methods review names, the studies first. A methods review is read at the
    design stage, before there is a manuscript to cite them (Basile, 2026-10-21)."""
    from manuscript_guard.lookup.run import cited_keys
    from manuscript_guard.methods_review import review_keys

    return list(dict.fromkeys(cited_keys(project) + review_keys(project)))


def _review_said(project: Project) -> str:
    """What the methods review names, for a message: no study, or why it could not be read
    (round 1 of #386: a review out of its schema was said to name no study)."""
    from manuscript_guard.methods_review import REVIEW, read_review

    review, report = read_review(project)
    if review is None and report.findings:
        why = "; ".join(finding.message for finding in report.findings[:3])
        return f"{REVIEW.as_posix()} could not be read ({why})"
    return f"{REVIEW.as_posix()} names no study"


def sync(
    project: Project,
    *,
    dry_run: bool = False,
    today: date | None = None,
    fetch: Callable[[str], list[Attachment] | None] | None = None,
    offered: Offer | None = None,
    web: Callable[[str], tuple[list[Candidate], list[str]]] | None = None,
    others: Others | None = None,
) -> list[Outcome]:
    """Copy each cited work's files from Zotero, or from the folder `offered` was read from,
    and, where `web` is given, look on the web for each work none of them gave a full text
    for; record them, and say what became of each. A work with no full text under its own item
    in Zotero is asked of the other items of its DOI, which are said (`others`)."""
    from manuscript_guard.literature.fetching import works_of

    keys = wanted_keys(project)
    if not keys:
        raise NothingToCopy(f"the manuscript cites nothing and {_review_said(project)}, so "
                            "there is no source to copy")  # fmt: skip
    # A caller with a Zotero of its own has no other items in it unless it gives them.
    others = others or (Others() if fetch is None else None)
    fetch = fetch or client.attachments
    works = works_of(project, keys) if offered is None else {}
    holder = "Zotero" if offered is None else "the folder"
    folder = project.path("literature") / FOLDER
    on_disk = read_record(project)
    # An entry stays while its file is absent: with the copies out of git, every fresh clone
    # lacks them, and dropping the entries emptied the record CI reads (Basile, 2026-11-05,
    # reversing round 2 of #361 for this case). A file saved in its place with the bytes the
    # command wrote is then taken for the command's (#364).
    recorded = dict(on_disk)
    files = dict(recorded)
    noted = _noted(project)
    outcomes: list[Outcome] = []
    try:
        files.update(_authors_files(project, keys, folder, files, today or date.today()))
        recorded = {**recorded, **{name: files[name] for name in files
                                   if files[name]["from"] == FROM_AUTHOR}}  # fmt: skip
        for key in keys:
            if offered is not None:
                chosen, why = offered.candidates(key)
            elif (held := fetch(key)) is None:
                chosen, why = [], ["not in Zotero"]
            else:
                chosen, why = candidates(key, held)
            away = _away_of(recorded, folder, key)
            # A full text the author saved, recorded and not on this computer (a fresh clone),
            # is the work's copy: one from the web would be refused in its name, or filed
            # beside it under another suffix (round 1 of #565).
            theirs = any(not _is_abstract(name) for name in away)
            work = works.get(key)
            if (others is not None and work is not None and work.doi and not theirs
                    and not _full_text_in(chosen) and not _full_text_stored(folder, key)
                    and _pdfs(held) < 2):  # fmt: skip
                more, other_why, said_of = _of_the_same_doi(
                    key, work, held is not None, frozenset(keys), others)
                chosen, why = chosen + more, why + other_why
                if said_of is not None:
                    outcomes.append(said_of)
            if (web is not None and not theirs and not _full_text_in(chosen)
                    and not _full_text_stored(folder, key)):  # fmt: skip
                fetched, said = web(key)
                # What Zotero said comes first, and "no attachment" is what it says by giving
                # nothing; the web's reasons follow.
                said_before = why or (["no attachment"] if offered is None else [])
                chosen, why = chosen + fetched, said_before + said
            if not chosen:
                outcomes.append(_without_copy(folder, key, why, holder, away, noted))
                continue
            for candidate in chosen:
                outcomes.append(
                    _file(key, candidate, folder, recorded, files, dry_run, today or date.today())
                )
            # An absent file of the author's that no copy offered shares a name with, a page
            # where Zotero has a PDF, is said too (round 2 of #525).
            names = {candidate.name for candidate in chosen}
            outcomes.extend(Outcome(key, KEPT, _by_hand_away(name), name)
                            for name in away if name not in names)  # fmt: skip
    finally:
        # Zotero stopping halfway leaves the files copied so far recorded as the command's.
        if not dry_run and files != on_disk:
            write_record(project, files)
    return outcomes


def _named_by_the_ledger(project: Project) -> list[tuple[str, str]]:
    """Each file directly under `sources/` a ledger entry names, with the entry's work."""
    from manuscript_guard.contracts.literature import load_literature

    try:
        literature, _report = load_literature(project.path("literature"))
    except ContractError:
        # A ledger that cannot be read is `check`'s to report (G0); the copies of the cited
        # works are still taken, and the files under their names still recorded.
        return []
    named = []
    for value in literature.values.values():
        detail = value.detail or {}
        name = recorded_name(str(detail.get("source_file") or ""))
        if name is not None and detail.get("citekey"):
            named.append((str(detail["citekey"]), name))
    return named


def _authors_files(
    project: Project,
    keys: list[str],
    folder: Path,
    files: dict[str, dict[str, Any]],
    today: date,
) -> dict[str, dict[str, Any]]:
    """The record's entries for the files saved by hand: each stored file of a wanted work,
    and each file the ledger names, that the command did not write, as it is now. A name the
    record cannot hold, or a file that cannot be read, is passed over: G7 holds it as it held
    every hand-saved file before."""
    wanted = [(key, path.name) for key in keys for path in stored_files(folder, key)]
    found: dict[str, dict[str, Any]] = {}
    for key, name in wanted + _named_by_the_ledger(project):
        held = files.get(name)
        if name in found or (held is not None and held["from"] != FROM_AUTHOR):
            continue
        if not _NAME.fullmatch(name) or not (folder / name).is_file():
            continue
        try:
            sha, size = digest(folder / name)
        except OSError:
            continue
        if held is not None and held["sha256"] == sha:
            continue
        found[name] = {"key": key, "sha256": sha, "bytes": size, "from": FROM_AUTHOR,
                       "copied": today.isoformat()}  # fmt: skip
    return found


def _file(
    key: str,
    candidate: Candidate,
    folder: Path,
    recorded: dict[str, dict[str, Any]],
    files: dict[str, dict[str, Any]],
    dry_run: bool,
    today: date,
) -> Outcome:
    """Copy one file where it is due, and enter it in `files`. Only a file the command writes
    is entered: one found in place with its source's bytes stays the author's (round 1 of
    #361)."""
    dest = folder / candidate.name
    where = f"literature/sources/{candidate.name}"
    ours = recorded.get(candidate.name)
    if ours is not None and ours["from"] == FROM_AUTHOR and not dest.exists():
        # The author's own file, recorded and not on this computer, as on a fresh clone:
        # another copy put in its name would be taken for theirs (Basile, 2026-11-05).
        holder = _holder(candidate.kind)
        said = f"{_by_hand_away(candidate.name)}; {holder}'s copy is not put in its place"
        return Outcome(key, KEPT, said, candidate.name)
    try:
        status = _decide(dest, candidate, ours)
    except OSError as exc:
        said = f"{where} could not be read ({exc.strerror or exc}): left as it is"
        return Outcome(key, KEPT, said, candidate.name)
    if not dry_run and status in (COPIED, UPDATED):
        try:
            written = _write(candidate.origin, dest)
        except OSError as exc:
            said = f"{where} could not be written ({exc.strerror or exc}): left as it was"
            return Outcome(key, KEPT, said, candidate.name)
        files[candidate.name] = _entry(key, candidate, written, today)
    said = _said(status, candidate, dry_run, ours["from"] if ours else None)
    return Outcome(key, KEPT if status == _OTHERS else status, said, candidate.name)


def _is_abstract(name: str) -> bool:
    return ".abstract." in name


def _full_text_in(chosen: list[Candidate]) -> bool:
    return any(not _is_abstract(candidate.name) for candidate in chosen)


def _full_text_stored(folder: Path, key: str) -> bool:
    """Whether a file of the work other than its abstract is on this computer: the web is not
    asked again for a work it gave a copy of, nor for one the author saved."""
    return any(not _is_abstract(path.name) for path in stored_files(folder, key))


ZOTERO_ADVICE = (
    "  For each: in Zotero, save it from the publisher's page with the Zotero Connector, "
    "or use Find Available PDF, or open its attachment once so that the file is "
    "downloaded here; then run this again. Or save the file as "
    "literature/sources/<key>.pdf yourself."
)
FOLDER_ADVICE = (
    "  For each: save its PDF in the folder under its DOI, with each character a file name "
    "cannot hold written as _ (10.1000/abc.1 as 10.1000_abc.1.pdf), as auto-paper-harvester "
    "does; then run this again. Or save the file as literature/sources/<key>.pdf yourself."
)


def _about_folder(offered: Offer) -> list[str]:
    if offered.inbox:
        return _about_inbox(offered)
    lines = [
        f"The folder's {one}: no PDF in it was looked at."
        for one in offered.unread
    ]
    if not offered.pdfs:
        lines.append(
            "The folder holds no PDF where a DOI names one: <name>.pdf, <name>/<name>.pdf "
            "or _browser_fallback/<name>.pdf."
        )
    elif offered.unmatched:
        many = offered.unmatched != 1
        lines.append(
            f"{offered.unmatched} PDF{'s' if many else ''} in the folder "
            f"{'are' if many else 'is'} named for no DOI the manuscript cites, and "
            f"{'were' if many else 'was'} not copied."
        )
    return lines


def _about_inbox(offered: Offer) -> list[str]:
    lines = [one[0].upper() + one[1:] + "." for one in offered.unread]
    if not offered.pdfs:
        lines.append("The folder holds no PDF directly in it; those in folders under it are "
                     "not read.")  # fmt: skip
    elif offered.unmatched:
        many = offered.unmatched != 1
        lines.append(
            f"{offered.unmatched} PDF{'s' if many else ''} in the folder show"
            f"{'' if many else 's'} no cited work's DOI or title on {'their' if many else 'its'} "
            f"first pages, and {'were' if many else 'was'} not copied."
        )
    return lines


def report(
    outcomes: list[Outcome],
    *,
    dry_run: bool = False,
    offered: Offer | None = None,
    asked: list[str] | None = None,
) -> list[str]:
    """What `sync-sources` prints: a line for each file, a count, the works with no copy, and,
    from a folder, how many of its PDFs no cited DOI names. `asked` is what the web left to ask
    the user for (`fetching.asked`), which says how to give it, in place of the advice."""
    lines = [f"@{one.key}: {one.said}" for one in outcomes]
    counts = Counter(one.status for one in outcomes)
    parts = [
        f"{counts[status]} {label}"
        for status, label in (
            (COPIED, "to copy" if dry_run else "copied"),
            (UPDATED, "to replace" if dry_run else "replaced"),
            (UNCHANGED, "unchanged"),
            (KEPT, "kept as they are"),
            (STORED, "works stored by hand"),
        )
        if counts[status]
    ]
    works = len({one.key for one in outcomes})
    counted = ", ".join(parts) or "nothing copied"
    lines.append(f"{works} cited work{'' if works == 1 else 's'}: {counted}")
    if offered is not None:
        lines.extend(_about_folder(offered))
    missing = [one for one in outcomes if one.status == NO_COPY]
    if missing:
        lines.append(f"No copy for {len(missing)} cited work{'' if len(missing) == 1 else 's'}:")
        lines.extend(f"  @{one.key}: {one.said.removeprefix('no copy: ')}" for one in missing)
        # The list of what the web left to ask for says how to give it, Zotero's way among
        # them; a folder named by DOI is filled by naming each file so.
        if offered is not None and not offered.inbox:
            lines.append(FOLDER_ADVICE)
        elif asked is None:
            lines.append(ZOTERO_ADVICE)
    return lines + (asked or [])


__all__ = [
    "COPIED",
    "FROM_ABSTRACT",
    "FROM_AUTHOR",
    "FROM_FOLDER",
    "FROM_INBOX",
    "FROM_OPEN",
    "FROM_PUBLISHER",
    "KEPT",
    "NO_COPY",
    "RECORD",
    "SCHEMA",
    "STORED",
    "TWIN",
    "UNCHANGED",
    "UPDATED",
    "Candidate",
    "NothingToCopy",
    "Outcome",
    "candidates",
    "newer_record",
    "read_record",
    "recorded_name",
    "recorded_names",
    "report",
    "sync",
    "write_record",
]
