"""Bringing a co-author's edits back from Word without losing the bindings.

The design says the document is a build artefact and never edited. That is the right rule
and it is also, on its own, unusable: co-authors edit in Word, senior ones especially, and
"please learn Markdown" is not a thing anyone gets to say. So the round trip has to exist,
and the question is what it is allowed to carry.

Converting a built document back shows exactly what is at stake. `{{results.ror.point}}`
returns as `3.84`, `[@fictionalClassSignal2019]` returns as "(Fictional and Fictional 2021)",
and an emitted table returns as ordinary text. A naive import would replace every binding
with the literal it currently renders to — turning a checked manuscript into an unchecked
one that still *passes*, because the literals match what the analysis said at that moment.
It would fail silently, months later, the first time the analysis changed.

So: **prose comes back; generated things do not.** A hunk that touches a binding or a
citation is refused and reported — "'3.84' comes from results.ror.point. Change the
analysis, not the document." — and the refusal is the feature rather than a limitation.
Comments become review findings, because a co-author's comment is the most valuable thing
in the returned file and losing it on import would be worse than not importing at all.

Everything is keyed on an invisible per-paragraph identifier carried into the document as
a Word bookmark, so "which paragraph is this" is exact rather than a similarity score.
That makes a move and a rewording orthogonal, and it makes sub-paragraph alignment
possible: a paragraph can be reworded around its bindings without them being touched.
"""

from __future__ import annotations

import bisect
import contextlib
import difflib
import hashlib
import html
import itertools
import json
import os
import re
import time
import unicodedata
import uuid
import zipfile
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.docxtext import TOKEN, spaced
from manuscript_guard.safexml import UnsafeDocument, parse_xml, read_member
from manuscript_guard.said import say
from manuscript_guard.text.fences import fenced_spans
from manuscript_guard.text.placeholders import INLINE_NAMESPACES, PLACEHOLDER, parse

#: Where the source digest travels. A sidecar cannot survive being emailed, and the whole
#: point is to recognise a document that came back from somebody else's machine.
PROPERTY = "manuscript-guard-source"
_CUSTOM = "docProps/custom.xml"

#: What each identifier named when the document was built: a short hash of its source
#: paragraph. An identifier is positional, `mg-p-<file>-<n>`, so once the source changed
#: above a paragraph, or a release numbered paragraphs by other rules, the same identifier
#: names other text, and an edit made under it lands in another paragraph. Recorded, the
#: question is exact for each paragraph whatever the cause: an identifier whose paragraph no
#: longer reads as it did is not merged into. A number for the rules would do it only as
#: long as every change to them remembered to bump it, and each review of that found
#: another change that had not.
#:
#: Text alone cannot tell apart two paragraphs that read the same, and papers repeat
#: "Not applicable." under one declaration after another: with one more added above them,
#: the first one's identifier named the new one, read the same, and took a co-author's
#: ethics approval. So each paragraph's record also hashes the block before it.
#:
#: And the blocks without an identifier around it, up to the paragraphs on either side
#: (`_beside_of`). `import` recognises a heading run into a paragraph in Word by the heading
#: beside it in the source now, which is the one the co-author had only if none of those
#: changed since the build. A heading written straight above a paragraph, with no blank
#: line, shares its block and the text hash starts after it, and one past a comment or at
#: the top of the next file is beside it in Word though not in the file: renamed or removed
#: since, each was in no hash, and the run-in merged.
#:
#: Split over several properties, each short of 255 characters, which Word may cut a text
#: property to when it saves.
PARAGRAPHS_PROPERTY = "manuscript-guard-paragraphs"
_CHUNK = 240

#: The name of the record of what the document printed when it was built: the SHA-256 of
#: that record's bytes. The record itself is a file beside the build, `build/records/<name>
#: .json`, holding every block of the document in order: a paragraph's identifier and its
#: text as printed, a heading's or caption's text, a marker for a table, figure or equation.
#:
#: `import` compares a returned document with a fresh build of the source, which is what
#: the co-author had only while the source and its results stand as they did. What a
#: paragraph deleted in Word had said, when the `.md` changed it since; what a value printed
#: before the analysis was re-run; which heading stood under a paragraph: each was guessed
#: at, and each guess was a refusal too many or a wrong write. Recorded, they are read.
#:
#: Beside the build and not in the document: the document goes to co-authors and on to
#: whoever they send it to, and a copy of its text in its properties would stay there
#: through everything they deleted. The document carries the name alone, which says nothing
#: of the text and lets the import know its record from any other. A sidecar does not
#: survive an email, and this one need not: the import runs where the source is. Where the
#: record is not - another machine, a cleaned build/ - the import says so and reads the
#: document as it read one built before the record.
PRINTED_PROPERTY = "manuscript-guard-printed"

#: How the document's citations were made, which is how `import` makes them again for the
#: document it compares a returned one with: "offline" for the default style, "offline "
#: and the digest of the style for one built with `--csl`, "live" for Zotero's fields. A
#: document built before it carries none, and is read as "offline". Compared with an offline
#: build in the default style, a document built in a journal's style came back with every
#: cited paragraph refused, and one with live fields with every one Zotero had refreshed.
CITED_PROPERTY = "manuscript-guard-citations"
LIVE_CITATIONS, OFFLINE_CITATIONS = "live", "offline"
RECORDS = "records"
_PRINTED_FORMAT = 1
_RECORD_NAME = re.compile(r"[0-9a-f]{64}")

#: Where releases up to 0.2.12 took the front matter to end, and where releases from 0.2.13
#: until 0.2.47 did. Kept for documents built before paragraphs were recorded: whether they
#: still name the right paragraphs.
_OLD_FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*\r?\n", re.DOTALL)
_MID_FRONT = re.compile(
    r"\A---[ \t]*\r?\n(?![ \t]*\r?\n)(.*?)\r?\n(?:---|\.\.\.)[ \t]*\r?\n", re.DOTALL
)
_PAST_FRONTS = (_OLD_FRONT, _MID_FRONT)

#: A paragraph that is only a placeholder. Releases before 0.2.49 gave none an identifier,
#: and since then one that is only a value has one.
_LONE = re.compile(r"\{\{[^}]*\}\}")

_CUSTOM_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
    'custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/'
    'docPropsVTypes">{properties}</Properties>'
)
_CUSTOM_PROPERTY = (
    '<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="2" name="{name}">'
    "<vt:lpwstr>{value}</vt:lpwstr></property>"
)
_CUSTOM_RELS = (
    '<Override PartName="/docProps/custom.xml" ContentType="application/'
    'vnd.openxmlformats-officedocument.custom-properties+xml"/>'
)
_CUSTOM_REL = (
    '<Relationship Id="rIdMgCustom" Type="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>'
)


class RoundTripError(Exception):
    """The edits could not be brought back."""


@dataclass(frozen=True)
class Comment:
    """One Word comment, which becomes something the author has to answer."""

    author: str
    date: str
    text: str
    #: The paragraph it is attached to, when the document carries identifiers. A reviewer's
    #: point is about a *place* in the paper, and losing that on the way in means the author
    #: re-finds it by hand for every point.
    where: str = ""


_PROPERTY_ELEMENT = re.compile(r"<property\b[^>]*>.*?</property>", re.DOTALL)

#: Pandoc's own inputs, which it writes into the document as properties because they are
#: metadata. They are paths on the machine that built it, and useless to anyone reading it.
_BUILD_INPUTS = ("bibliography", "csl")


def _recorded_as(text: str, before: str, beside: str | None = None) -> str:
    """What the record keeps of one paragraph: `<hash of its text>.<hash of the block
    before it>.<hash of the blocks without an identifier around it>` (`_beside_of`), the last
    left out when `beside` is None, as releases before it wrote it."""

    def hashed(what: str, length: int) -> str:
        return hashlib.sha256(what.encode("utf-8")).hexdigest()[:length]

    recorded = f"{hashed(text, 8)}.{hashed(before, 6)}"
    return recorded if beside is None else f"{recorded}.{hashed(beside, 6)}"


_ENTRY = re.compile(r"(\d+)\.([0-9a-f]{8}\.[0-9a-f]{6}(?:\.[0-9a-f]{6})?)")


def _encoded(paragraphs: dict[str, str]) -> list[str]:
    """The paragraph record as property values, `<slug>:<index>.<text>.<before>,...`, each
    value one file's and shorter than `_CHUNK`, in the order given. Always at least one, so
    that an empty record still says it was recorded."""
    by_slug: dict[str, list[str]] = {}
    for name, recorded in paragraphs.items():
        slug, _, index = name.removeprefix("mg-p-").rpartition("-")
        by_slug.setdefault(slug, []).append(f"{index}.{recorded}")
    chunks: list[str] = []
    for slug, entries in by_slug.items():
        current: list[str] = []
        for entry in entries:
            if current and len(slug) + 1 + len(",".join([*current, entry])) > _CHUNK:
                chunks.append(f"{slug}:{','.join(current)}")
                current = []
            current.append(entry)
        chunks.append(f"{slug}:{','.join(current)}")
    return chunks or [""]


def _ours(element: str) -> bool:
    """A property this stamp writes, or one of pandoc's inputs, which it drops."""
    found = re.search(r'name="([^"]*)"', element)
    name = found.group(1) if found else ""
    return name in (PROPERTY, PRINTED_PROPERTY, CITED_PROPERTY, *_BUILD_INPUTS) or name.startswith(
        f"{PARAGRAPHS_PROPERTY}-"
    )


def _custom_properties(
    existing: str | None,
    digest: str,
    paragraphs: dict[str, str] | None = None,
    printed: str | None = None,
    cited: str | None = None,
) -> str:
    """The custom-properties part with the source stamp added, every other property kept.

    It used to be replaced whole. Pandoc writes metadata there, and Word's Zotero plugin
    keeps a document's citation style there (ZOTERO_PREF_1, ...): the stamp erased the
    style, and Word asked for one again after every build. Kept, except pandoc's own inputs:
    `bibliography` carried the absolute path of references.bib to every co-author.

    The paragraph map goes in beside the digest: see `PARAGRAPHS_PROPERTY`. So does the
    name of the record of what the document printed, `printed`: see `PRINTED_PROPERTY`.
    And how its citations were made, `cited`: see `CITED_PROPERTY`.
    """
    ours = [_CUSTOM_PROPERTY.format(name=PROPERTY, value=digest)]
    if printed is not None:
        ours.append(_CUSTOM_PROPERTY.format(name=PRINTED_PROPERTY, value=printed))
    if cited is not None:
        ours.append(_CUSTOM_PROPERTY.format(name=CITED_PROPERTY, value=cited))
    if paragraphs is not None:
        ours += [
            _CUSTOM_PROPERTY.format(name=f"{PARAGRAPHS_PROPERTY}-{number}", value=chunk)
            for number, chunk in enumerate(_encoded(paragraphs), start=1)
        ]
    kept = [
        element
        for element in _PROPERTY_ELEMENT.findall(existing or "")
        if not _ours(element)
    ]
    # Property ids must be unique, and custom properties number from 2.
    numbered = [
        re.sub(r'\bpid="\d+"', f'pid="{i}"', element, count=1)
        for i, element in enumerate(kept + ours, start=2)
    ]
    return _CUSTOM_XML.format(properties="".join(numbered))


#: Pandoc's reference document tells Word not to record a move as a move. With Track Changes
#: on, a paragraph cut and pasted then came back as a deletion and an unrelated insertion,
#: without the one piece of markup - a name shared by the two places - that says which
#: paragraph arrived where. Word records moves by default; the setting only takes that away.
_NO_MOVES = re.compile(r"<w:doNotTrackMoves\b[^>]*/>")


def stamp_into(
    document: Path,
    digest: str,
    paragraphs: dict[str, str] | None = None,
    printed: str | None = None,
    cited: str | None = None,
) -> None:
    """Record the source digest inside the .docx itself, and what each paragraph
    identifier named when `paragraphs` is given: `paragraph_record`, restricted to the
    paragraphs this document carries and in their order. And the name of the record of what
    it printed, `printed` (`write_printed`), and how its citations were made, `cited`
    (`CITED_PROPERTY`). And let Word record moves.

    The sidecar `.source.sha256` tells *this* machine whether its own build is current. It
    cannot survive an email, and a document coming back from a co-author is precisely the
    case where the question matters: edits made against text that has since changed must not
    be merged into it silently.
    """
    scratch = document.with_suffix(".stamping.docx")
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(
        scratch, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        names = set(zin.namelist())
        existing = zin.read(_CUSTOM).decode("utf-8") if _CUSTOM in names else None
        for item in zin.infolist():
            if item.filename == _CUSTOM:
                continue
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml" and _CUSTOM not in names:
                data = data.decode("utf-8").replace("</Types>", _CUSTOM_RELS + "</Types>")
                data = data.encode("utf-8")
            elif item.filename == "_rels/.rels" and _CUSTOM not in names:
                data = data.decode("utf-8").replace(
                    "</Relationships>", _CUSTOM_REL + "</Relationships>"
                )
                data = data.encode("utf-8")
            elif item.filename == "word/settings.xml":
                data = _NO_MOVES.sub("", data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
        # Dated as pandoc dated the rest, not by the clock: under SOURCE_DATE_EPOCH the
        # document is then the same bytes from the same sources (round 1 of #460).
        dated = zin.infolist()[0].date_time if zin.infolist() else (1980, 1, 1, 0, 0, 0)
        info = zipfile.ZipInfo(_CUSTOM, date_time=dated)
        info.compress_type = zipfile.ZIP_DEFLATED
        # As a Unix member, as `deposit/write._zip` writes them: the platform's default made
        # a document signed on Windows other bytes on Linux (round 2 of #460).
        info.create_system = 3
        info.external_attr = 0o600 << 16
        zout.writestr(info, _custom_properties(existing, digest, paragraphs, printed, cited))
    scratch.replace(document)


def records_moves(document: Path) -> bool:
    """Whether Word was free to record a move as a move in this document.

    A document built before the build removed pandoc's setting still asks Word not to, and
    every paragraph moved in it comes back as a deletion and new text. The document says so
    itself, which a version number printed nowhere in it could not.
    """
    try:
        with zipfile.ZipFile(document) as archive:
            if "word/settings.xml" not in archive.namelist():
                return True
            settings = read_member(archive, "word/settings.xml").decode("utf-8", "replace")
    except (OSError, zipfile.BadZipFile, UnsafeDocument):
        return True
    return _NO_MOVES.search(settings) is None


def stamp_of(document: Path) -> str | None:
    """The source digest a returned document carries, if it carries one."""
    try:
        with zipfile.ZipFile(document) as archive:
            if _CUSTOM not in archive.namelist():
                return None
            xml = read_member(archive, _CUSTOM).decode("utf-8")
    except (OSError, zipfile.BadZipFile, UnsafeDocument) as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    # By name: the part now holds other properties too, and the first 64-hex value in it
    # need not be ours.
    found = re.search(rf'name="{PROPERTY}"[^>]*>\s*<vt:lpwstr>([0-9a-f]{{64}})</vt:lpwstr>', xml)
    return found.group(1) if found else None


def cited_of(document: Path) -> str:
    """How a returned document's citations were made (`CITED_PROPERTY`): "offline" where it
    does not say, as a document built before it does not, or says what this cannot read."""
    try:
        with zipfile.ZipFile(document) as archive:
            if _CUSTOM not in archive.namelist():
                return OFFLINE_CITATIONS
            xml = read_member(archive, _CUSTOM).decode("utf-8")
    except (OSError, zipfile.BadZipFile, UnsafeDocument) as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    found = re.search(
        rf'name="{CITED_PROPERTY}"[^>]*>\s*<vt:lpwstr>(live|offline(?: [0-9a-f]{{64}})?)'
        r"</vt:lpwstr>",
        xml,
    )
    return found.group(1) if found else OFFLINE_CITATIONS


def style_digest(style: Path) -> str:
    """The digest a document built with `style` carries (`CITED_PROPERTY`): of the file's
    bytes with its line endings as LF, since a checkout can change them and nothing else."""
    return hashlib.sha256(style.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def own_citation(code: str) -> str | None:
    """A citation field of a document just built live, read as the source writes it: the
    build's field shows "<Do Zotero Refresh: ...>" and its code holds the citation's text."""
    from manuscript_guard.citationfields import citation_of

    found = citation_of(code)
    return found.formatted if found is not None and found.formatted else None


def recorded_citations(fields: dict[str, str]):
    """A citation field of a returned document, read as the source wrote the citation it
    still cites (`fields`, from the record of the build): its words are Zotero's, made
    afresh at every Refresh. A field that cites anything else is read as the words it shows,
    which the comparison then reads as a changed citation."""
    from manuscript_guard.citationfields import citation_of

    def read(code: str) -> str | None:
        found = citation_of(code)
        return fields.get(found.identity) if found is not None else None

    return read


def inserted_citations(document: Path, known: dict[str, str] | None = None) -> dict[str, list]:
    """The citations a co-author inserted in Word with a reference manager, by the identifier
    of the paragraph each is in: the works each names (`citationfields.Work`). Its words come
    back as prose, which a merge would write into the source as text. A field of a live build
    the record knows (`known`, as `recorded_citations` reads it) is the source's own."""
    from manuscript_guard.citationfields import citation_of, inserted
    from manuscript_guard.docxtext import DocumentUnreadable, fields_of

    try:
        codes = fields_of(document)
    except DocumentUnreadable as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    found: dict[str, list] = {}
    for name, listed in codes.items():
        for code in listed:
            ours = citation_of(code)
            if ours is not None and known and ours.identity in known:
                continue
            works = inserted(code)
            if works is not None:
                found.setdefault(name, []).extend(works)
    return found


def paragraphs_of(document: Path) -> dict[str, str] | None:
    """What each identifier named when the document was built, as `paragraph_record` gives
    it and in the document's order, or None when it records nothing: a document built before
    paragraphs were recorded.

    Whatever cannot be read is left out, so an identifier it would have covered is not
    trusted: a damaged record can refuse a paragraph, never merge into the wrong one.
    """
    try:
        with zipfile.ZipFile(document) as archive:
            if _CUSTOM not in archive.namelist():
                return None
            xml = read_member(archive, _CUSTOM).decode("utf-8")
    except (OSError, zipfile.BadZipFile, UnsafeDocument) as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    values = re.findall(
        rf'name="{PARAGRAPHS_PROPERTY}-\d+"[^>]*>\s*<vt:lpwstr>([^<]*)</vt:lpwstr>', xml
    )
    if not values:
        return None
    recorded: dict[str, str] = {}
    for value in values:
        slug, separator, entries = value.partition(":")
        if not separator:
            continue
        for entry in entries.split(","):
            found = _ENTRY.fullmatch(entry)
            if found:
                recorded[f"mg-p-{slug}-{found.group(1)}"] = found.group(2)
    return recorded


_PRINTED_FIELDS = ("text", "kind", "key", "role", "style")
#: Which of a project's two documents a record describes. Both carry the same source
#: stamp, so the stamp alone let the supplement's record pass for the paper's.
_DOCUMENTS = {False: "manuscript", True: "supplementary"}


class RecordNotWritten(Exception):
    """The record of what a document printed could not be written beside its build."""

    def __init__(self, name: str, reason: OSError) -> None:
        super().__init__(str(reason))
        #: The name it would have had, which the document still carries: an import then
        #: looks for the record, does not find it, and says so.
        self.name = name


#: How many times a record is put in place before the build gives up on it.
_PUT_ATTEMPTS = 5


def _put(path: Path, written: bytes) -> None:
    """`written` as the file at `path`, unless that file holds exactly it already.

    Compared by its bytes, not by its being there: a record cut short was left alone under
    its name, and every later build of the same text named a file no import would trust.
    Written under a name of this writer's own and renamed into place: two builds of one
    project at once shared `<name>.json.tmp`, and one of them failed on it.
    """
    with contextlib.suppress(OSError):
        if path.read_bytes() == written:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Not `tempfile.mkstemp`, which would leave the record readable by its owner alone.
    pending = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        pending.write_bytes(written)
        for attempt in range(_PUT_ATTEMPTS):
            try:
                os.replace(pending, path)
                return
            except OSError:
                # Another build is putting the same record there in the same moment, and
                # Windows will not replace a file that is open, nor read one being replaced:
                # nothing is missing once it reads as this one.
                with contextlib.suppress(OSError):
                    if path.read_bytes() == written:
                        return
                if attempt == _PUT_ATTEMPTS - 1:
                    raise
                time.sleep(0.05)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(pending)


def write_printed(
    build_dir: Path,
    document: Path,
    digest: str,
    *,
    supplementary: bool = False,
    cited: str = OFFLINE_CITATIONS,
    style: str | None = None,
) -> str:
    """Write the record of what `document` printed under `build_dir`, and return its name
    (`PRINTED_PROPERTY`). `digest` is the source stamp the document carries, which the
    record names in turn, so that it serves no document built from other sources; and it
    names which of the project's documents it describes, the paper or its supplement.

    Every block as `docxtext.blocks` reads it, which is how `import` reads the document
    when it comes back, in the document's order: its identifier, its text, what it is and
    what it holds that is not read as text; for a table, figure or equation, the digest that
    tells it from the others; and where its identifier's bookmark sits, when that is not the
    start of the block, where a build puts it. Each field is left out where it is empty. A
    record already there and whole is left alone: it is named by its content, so it is the
    same, and records of earlier builds are never removed, a document sent last week being
    still out there.

    And how its citations were made, beside `CITED_PROPERTY`: for a live document, what
    each citation field cites and the citation as the source writes it, which is how
    `import` reads a field Zotero has refreshed; for one built with `--csl`, where the style
    was (`style`), which is how `import` builds with it again.

    Raises `RecordNotWritten`, with the record's name, where the file cannot be written.
    """
    from manuscript_guard.citationfields import citation_of
    from manuscript_guard.docxtext import blocks

    cites: dict[str, set[str]] = {}

    def own(code: str) -> str | None:
        found = citation_of(code)
        if found is None or not found.formatted:
            return None
        cites.setdefault(found.identity, set()).add(found.formatted)
        return found.formatted

    from manuscript_guard.build.code_links import made_by_the_build

    kept = []
    for block in blocks(document, fields=own if cited == LIVE_CITATIONS else None):
        if made_by_the_build(block):
            continue  # as `read_blocks` leaves it out of what comes back
        entry = {"id": block.names[0]} if block.names else {}
        entry |= {name: getattr(block, name) for name in _PRINTED_FIELDS if getattr(block, name)}
        if block.unread:
            entry["unread"] = list(block.unread)
        # Where its identifier's bookmark sits, where that is not the start of the block.
        if block.names and dict(block.at).get(block.names[0]):
            entry["at"] = dict(block.at)[block.names[0]]
        kept.append(entry)
    record = {
        "manuscript-guard-printed": _PRINTED_FORMAT,
        "source": digest,
        "document": _DOCUMENTS[supplementary],
        "blocks": kept,
    }
    if cited == LIVE_CITATIONS:
        # One identity written two ways in the source, `[@a]` and `[@a ]`, cannot say which
        # its field was: left out, the field is read as its words.
        record["citations"] = {
            "fields": {key: next(iter(texts)) for key, texts in cites.items() if len(texts) == 1},
            "names": narrative_names(document),
        }
    elif style is not None:
        record["citations"] = {"style": style}
    written = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    name = hashlib.sha256(written).hexdigest()
    try:
        _put(build_dir / RECORDS / f"{name}.json", written)
    except OSError as exc:
        raise RecordNotWritten(name, exc) from exc
    return name


def printed_of(document: Path) -> str | None:
    """The name of the record of what a returned document printed when it was built, if it
    carries one: a document built before the record carries none. Only a name that is a
    SHA-256 is one. It comes from a file anyone may have written, and names a file to open.
    """
    try:
        with zipfile.ZipFile(document) as archive:
            if _CUSTOM not in archive.namelist():
                return None
            xml = read_member(archive, _CUSTOM).decode("utf-8")
    except (OSError, zipfile.BadZipFile, UnsafeDocument) as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    found = re.search(rf'name="{PRINTED_PROPERTY}"[^>]*>\s*<vt:lpwstr>([^<]*)</vt:lpwstr>', xml)
    return found.group(1) if found and _RECORD_NAME.fullmatch(found.group(1)) else None


_RECORD_KEYS = frozenset({"manuscript-guard-printed", "source", "document", "blocks"})
_ENTRY_KEYS = frozenset({"id", "unread", "at", *_PRINTED_FIELDS})


def _writable(value: object) -> bool:
    """Whether a value read from a record is text that can be written out again: a JSON
    string may escape half of a surrogate pair, which no file or terminal takes."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _blocks_of(record: object, stamp: str | None, supplementary: bool) -> list | None:
    """The blocks a record holds, or None where it is not one this release wrote for this
    document: anything but the shape `write_printed` gives it.

    A record is a file, and its name is in a document anyone may have edited: bytes that
    hash to that name say they are the file named, not that a build wrote it. One written
    by hand with a list for an identifier passed, and the import ended in a traceback where
    the identifiers are looked up. So every value is of the type written, and nothing is
    there that is not written.
    """
    from manuscript_guard.docxtext import Block

    if not isinstance(record, dict) or set(record) - {"citations"} != _RECORD_KEYS:
        return None
    if "citations" in record and _citations_of(record) is None:
        return None
    version, entries = record["manuscript-guard-printed"], record["blocks"]
    if type(version) is not int or version != _PRINTED_FORMAT:
        return None
    if not _writable(record["source"]) or record["source"] != stamp:
        return None
    if record["document"] != _DOCUMENTS[supplementary]:
        return None
    if not isinstance(entries, list):
        return None
    found = []
    for entry in entries:
        if not isinstance(entry, dict) or not set(entry) <= _ENTRY_KEYS:
            return None
        unread = entry.get("unread", [])
        texts = [entry[field] for field in ("id", *_PRINTED_FIELDS) if field in entry]
        if not isinstance(unread, list) or not all(map(_writable, [*texts, *unread])):
            return None
        if "id" in entry and not entry["id"]:
            return None
        behind = entry.get("at", 0)
        if type(behind) is not int or behind < 0 or ("at" in entry and "id" not in entry):
            return None
        found.append(
            Block(
                names=(entry["id"],) if "id" in entry else (),
                at=((entry["id"], behind),) if "id" in entry else (),
                unread=tuple(unread),
                **{field: entry.get(field, "") for field in _PRINTED_FIELDS},
            )
        )
    return found


def _citations_of(record: dict) -> dict | None:
    """The `citations` of a record in the shape `write_printed` gives it, or None."""
    found = record.get("citations")
    if not isinstance(found, dict):
        return None
    if set(found) == {"style"}:
        return found if _writable(found["style"]) and found["style"] else None
    if set(found) != {"fields", "names"}:
        return None
    for part in (found["fields"], found["names"]):
        if not isinstance(part, dict):
            return None
        if not all(_writable(key) and _writable(text) for key, text in part.items()):
            return None
    return found


def narrative_names(document: Path) -> dict[str, str]:
    """The author's name a live build printed before each narrative citation, by the
    citation as the source writes it (`@key`): Better BibTeX's zotero.lua writes it as a run
    of plain text before a field that leaves the author out. The build `import` compares
    with puts it before the citation as the live build did (`build/narrative.lua`); a
    citation printed with two names is left out."""
    from manuscript_guard.citationfields import citation_of

    try:
        with zipfile.ZipFile(document) as archive:
            root = parse_xml(read_member(archive, "word/document.xml"), what=document.name)
    except (OSError, zipfile.BadZipFile, KeyError, UnsafeDocument):
        return {}
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    found: dict[str, set[str]] = {}
    for paragraph in root.iter(w + "p"):
        before: str | None = None
        code: list[str] | None = None
        lead: str | None = None
        for run in paragraph.iter(w + "r"):
            marks = [m.get(w + "fldCharType") for m in run.iter(w + "fldChar")]
            if "begin" in marks:
                code, lead = [], before
            elif "separate" in marks and code is not None:
                cited = citation_of("".join(code))
                # Only a field whose first item leaves the author out has the name printed
                # before it: `@a [p. 3; see also @b]` is one citation, `a` narrative and `b` not.
                if (
                    cited is not None
                    and lead
                    and cited.formatted.startswith("@")
                    and json.loads(cited.identity)[0].get("suppress-author")
                ):
                    found.setdefault(cited.formatted, set()).add(lead)
                code = None
            elif code is not None:
                code += [node.text or "" for node in run.iter(w + "instrText")]
            texts = [node.text or "" for node in run.iter(w + "t")]
            before = "".join(texts) if texts and not marks else None
    return {said: next(iter(names)) for said, names in found.items() if len(names) == 1}


def read_citations(build_dir: Path, document: Path, *, supplementary: bool = False) -> dict:
    """What the record of `document` says of how its citations were made: `{"fields":
    {...}, "names": {...}}` for a live document (`write_printed`), `{"style": path}` for one
    built with `--csl`, and `{}` where it says nothing or is no record of this document
    (`read_printed`)."""
    name = printed_of(document)
    if name is None:
        return {}
    try:
        written = (build_dir / RECORDS / f"{name}.json").read_bytes()
        record = json.loads(written.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if hashlib.sha256(written).hexdigest() != name:
        return {}
    if _blocks_of(record, stamp_of(document), supplementary) is None:
        return {}
    return _citations_of(record) or {}


def read_printed(
    build_dir: Path, document: Path, *, supplementary: bool = False
) -> tuple[list | None, Path | None]:
    """What `document` printed when it was built, as `docxtext.Block`s in its order, and the
    file that is its record: (None, None) for a document that names no record, and (None,
    the file) where the record it names is not there or is not to be trusted.

    A record is used only if its bytes hash to the name the document carries, only if it
    was written for the source stamp the document carries, and only if it describes this
    document, the paper or the supplement (`supplementary`, which the document's
    identifiers say): a file edited since, the record of another build, or the supplement's
    record named by the paper, is no record of this one. And only if it has the shape a
    build writes (`_blocks_of`). Nothing else in it is trusted further than a returned
    document is.
    """
    name = printed_of(document)
    if name is None:
        return None, None
    path = build_dir / RECORDS / f"{name}.json"
    try:
        written = path.read_bytes()
    except OSError:
        return None, path
    if hashlib.sha256(written).hexdigest() != name:
        return None, path
    try:
        record = json.loads(written.decode("utf-8"))
    except (ValueError, RecursionError):
        # Not JSON, or JSON nested deeper than Python will read.
        return None, path
    return _blocks_of(record, stamp_of(document), supplementary), path


def comments_in(document: Path) -> list[Comment]:
    """Word comments, read from the file rather than through pandoc.

    Straight out of `word/comments.xml`, because that is where the author and the date are.
    A co-author's comment is the most useful thing in a returned document and the easiest
    to lose.

    The anchor lives in `document.xml`, as a `w:commentRangeStart` inside the paragraph it
    marks. Paired with the invisible paragraph identifiers, that turns "reviewer 2 said
    something about the Methods" into a point that knows which paragraph it is about - and
    a claimed revision can then be checked against *that* paragraph rather than against the
    file containing it.
    """
    from manuscript_guard.docxtext import DocumentUnreadable, comment_anchors, comment_texts

    try:
        found = comment_texts(document)
        anchors = comment_anchors(document) if found else {}
    except DocumentUnreadable as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc

    out: list[Comment] = []
    for attributes, text in found:
        if text:
            out.append(
                Comment(
                    author=attributes.get("author") or "an unnamed reviewer",
                    date=attributes.get("date", "")[:10],
                    text=text,
                    where=anchors.get(attributes.get("id", ""), ""),
                )
            )
    return out


def _plain(text: str) -> str:
    """Source text with its bindings and citations flattened, for comparison only."""
    text = re.sub(r"\{\{[^}]*\}\}", " ", text)
    text = re.sub(r"\[@[^\]]*\]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


GENERATED = re.compile(r"\{\{|\[@")

#: An invisible per-paragraph identifier, carried into the .docx as a Word bookmark.
#:
#: Pandoc emits `[]{#id}` as `w:bookmarkStart`, which is invisible and survives editing.
#: That makes "which source paragraph is this" an exact question rather than a similarity
#: score for every paragraph left where it was.
#:
#: It does *not* travel with a paragraph Word cuts and pastes, which is what this comment
#: used to promise. The bookmark is empty, and Word leaves an empty bookmark where it was:
#: in the moved-from copy with Track Changes on, on the next paragraph without. So a move is
#: read from Word's record of it (`docxtext._settled`), and one Word did not record is
#: refused as a move rather than guessed at from the text.
#:
#: Pandoc does *not* read bookmarks back into markdown, so they are read from
#: `word/document.xml` directly.
_TAG = "mg-p-{slug}-{index}"


def paragraph_slug(relative: str) -> str:
    """A per-file component that is unique, stable, and legal in a Word bookmark.

    Keyed on the path relative to `manuscript/`, not on the filename. `source_files` walks
    subdirectories, so two files named `notes.md` in different folders produced identical
    identifiers - and the consequence was not a confused report but silent data loss: the
    built document carried the same bookmark twice, `paragraph_text` could only return one
    of them, and a co-author's edit to the other was neither merged nor refused. It vanished,
    with `import --apply` exiting 0 and saying "nothing came back".

    `gates/review.py` already learned this and keys `file_digests` on the relative path; the
    lesson had not reached here. A short digest carries the uniqueness because a bookmark
    name may not contain a separator, and a readable stem is kept in front of it because the
    identifier ends up in a revision record a person reads.
    """
    import hashlib

    stem = re.sub(r"[^A-Za-z0-9]+", "_", Path(relative).stem)[:12].strip("_") or "f"
    return f"{stem}{hashlib.sha256(relative.encode('utf-8')).hexdigest()[:6]}"
_TAGGED = re.compile(r"^\[\]\{#(mg-p-[A-Za-z0-9_.-]+)\}")

#: What an identifier numbers: the blocks between blank lines, and the blank runs between
#: them, so the pieces join back into the text they came from.
_BREAK = re.compile(r"(\n\s*\n)")

# Blocks that are not paragraphs of prose. A marker in front of a fence turns it into text:
# `[]{#id}::: {#refs}` printed ":::" in the document, and the reference list it was meant to
# place never appeared. A marker in front of a code fence would do the same to the code.
_FENCE = re.compile(r"(:::|```|~~~)")
# On a later line a fenced div's `:::` counts too: `Inner paragraph.\n:::` closes the div,
# and a marked block would take the closer with it when `import` spliced the paragraph.
_FENCE_LINE = re.compile(r" {0,3}(?:`{3,}|~{3,}|:{3,})")

# Four columns of indent: an indented code block, or a list item's continuation.
_INDENTED = re.compile(r"(?: {4}| {0,3}\t)")
_BULLET = re.compile(r" {0,3}[-*+](?:[ \t]|$)")
# `1.` `1)` `(1)` `a.` `(a)` `iv.` `II.` `#.` `(@)` `@label.`, then a space, a tab or nothing.
_ENUMERATOR = re.compile(
    r" {0,3}(?P<open>\()?(?P<num>\d+|[A-Za-z]+|#|@[\w-]*)"
    r"(?(open)\)|(?P<delim>[.)]))(?P<gap>[ \t]+|$)"
)
# Pandoc's own reading of a roman numeral, which is lenient about order and strict about
# letters: `mix.` is 1009 and a list, `dim.` is a word.
_ROMAN = re.compile(
    r"m*(?:cm)?d?(?:cd)?c*(?:xc)?l?(?:xl)?x*(?:ix)?v?(?:iv)?i*"
    r"|M*(?:CM)?D?(?:CD)?C*(?:XC)?L?(?:XL)?X*(?:IX)?V?(?:IV)?I*"
)
# A block quote; a line block or a pipe table.
_QUOTE_OR_BAR = re.compile(r" {0,3}[>|]")
# A setext underline, a table's ruling, a grid border, `---`. Only these characters, and at
# least one dash or equals sign among them.
_RULE = re.compile(r"(?=[^-=\n]*[-=])[ \t]*[-=:|+][-=:|+ \t]*")
_THEMATIC = re.compile(r" {0,3}([*_])(?:[ \t]*\1){2,}[ \t]*")
# A definition (`: text` or `~ text`, or the marker alone on its line), which also covers a
# `: caption` under a table.
_DEFINITION = re.compile(r" {0,3}[:~](?:[ \t]|$)")
# `: text` or `~ text`: a definition less the marker alone, which `_continues_a_note` takes
# into a footnote (see there).
_DEFINITION_TEXT = re.compile(r" {0,3}[:~][ \t]")
# A table's caption: `Table:`, `table:`, or a colon alone, which pandoc takes for one beside a
# table. One block cannot tell whether a table is beside it, so any of them is a caption.
_CAPTION = re.compile(r" {0,3}(?:[Tt]able)?:")
# A link or footnote definition, `[reg]: https://...` or `[^1]: The note.`, which pandoc
# reads only at the start of a block. With a marker in front it was a paragraph: every
# `[text][reg]` in the manuscript printed with its brackets and linked nowhere, and the
# definition printed as a line of text, on every build.
#
# A block goes without a marker only when every line of it is a definition in a shape that
# pandoc can read no other way (`_definitions`, asked by `_blocks`). Taking every block that
# opens `[label]:` for one left prose unmarked that pandoc printed - `[Note]: patients (all
# adults) were enrolled.` - and a co-author's edit to it was never compared. Three versions
# that modelled pandoc's grammar more closely were each caught in review doing the same, and
# one took minutes over a line of attributes. Anything else that opens so is judged as any
# block is: a definition written another way prints as text, which is visible where the
# other is not.
#
# A link: a plain label, one token for its address - no real address has a space - and
# perhaps a title, on one line. Pandoc takes almost any words after `[label]:` for an
# address, so `[Methods]: patients were enrolled.` is a definition to it and prints nothing;
# marked, it prints as written. The label is read as inline markup: with `@` in it the line
# may be a citation, and code, maths or HTML opened in it can run past its `]`. No brace
# anywhere: a binding is filled in after this reading, and its value could change it.
_LINK_LINE = re.compile(
    r" {0,3}\[[^\[\]\\`$<@^|{\n]*\]:[ \t]+"
    r"(?:<[^<>\s\\{]+>|[^\s\"'(<\[{\\][^\s\[\]\\{]*)"
    r"(?:[ \t]+(?:\"[^\s\"\\\[\]{][^\"\\\[\]{\n]*\"|'[^\s'\\\[\]{][^'\\\[\]{\n]*'"
    r"|\([^()\\\[\]{\n]*\)))?"
    r"[ \t]*"
)
# A footnote: its label and its text, which may wrap onto the lines under it
# (`_continues_a_note`). Pandoc parses a note's text by itself, so nothing in it reaches the
# body - but a line under it is more of the note, even a link's definition, and that link
# then resolves nowhere. So links come first. And a note runs on
# through every line pandoc does not take for blank, and past a blank line into an indented
# one, and the paragraph it takes in leaves the body. So a note is left alone only when a
# blank line ends it and the block after that is not indented (`_blank_below`). A line
# holding only a no-break space is no blank line to pandoc; beside one, `_blocks` leaves
# both blocks unmarked anyway. At the end of a file nothing follows; the build puts an
# empty div between files, so the next file's first paragraph cannot run into it either.
_NOTE_LINE = re.compile(r" {0,3}\[\^[^\s\[\]\\`^]+\]:[ \t]+\S[^\n]*")
# Where pandoc 3.9 ends a note (`rawLine`): a line opening a note's marker - `[^`, then no
# space, tab, caret or bracket, then `]`, colon or not.
_NOTE_ENDS = re.compile(r" {0,3}\[\^[^\r\n\t ^\[\]]+\]")
_INDENT = re.compile(r"[ \t]*")

# What a block opens with that carries no identifier, above a paragraph that does. Pandoc
# reads a heading only where a block starts, under a line it takes for blank, and wants no
# blank line after one, nor after a link's definition: `# Methods` with its paragraph on the
# next line is a heading and a paragraph. Every block starting with `#` went unmarked, so
# that paragraph reached Word without an identifier, and a co-author's edit to it was
# dropped while `import` said nothing came back; and a paragraph straight under a
# definition was marked with it, which printed the definition.
#
# Pandoc tries a setext heading first: any line, at any indent, over an underline of `=` or
# `-` in the first column - unless the line is a bullet or a fence, which it reads before
# headings. A bullet's marker has a space, a tab or the end of the line after it: `-` alone
# is an empty list item, and the underline under it the item's text. Taken for a title, it
# had the paragraph under it marked, and the marker printed inside the list. An ordered
# marker alone, `1.` or `a.`, is a title to pandoc. An ATX heading is hashes in the first
# column, then a space, a tab or the end of the line: `#Methods` is text to it. Indented,
# ` # Methods` is text at the top level and a heading inside a list item, so it is left
# alone (`_ATX_OPENS`) and never passed over. A link's definition is a `_LINK_LINE`; a
# note's is never passed over, because the line under a note is more of it.
_SETEXT = re.compile(
    r"(?![ \t]*(?:[-*+](?:[ \t]|\r?\n)|```|~~~))[ \t]*\S[^\n]*\n(?:=+|-+)[ \t]*(?:\n|\Z)"
)
_ATX = re.compile(r"#+(?:[ \t][^\n]*)?(?:\n|\Z)")
_ATX_OPENS = re.compile(r"(?:[ \t]*\n)*[ \t]*#+(?:[ \t\n]|\Z)")
# A heading that can be passed over: plain text, with no character that can open markup.
# Pandoc reads the next line into an ATX heading, or a setext title and all under it into
# one paragraph, whenever something opened in the heading's line closes on a later one - a
# code span, a comment, a citation's locator, maths, a link's destination, a tag's
# attributes. A TeX environment opened there and closed later leaves no heading at all:
# pandoc reads the line up to it as text and the environment as a raw block. Each list of
# those that review was given, it found one more; so anything but plain text keeps the
# block as it was, unmarked. Emphasis marks, `*`, `_`, `~` and `^`, are kept out too,
# though pandoc closes none of them on the next line: the allowlist is what ended the
# search, and an exception to it would start one again. A closed attribute block may end
# the line, `{#sec-methods}`, since cross-references need one.
_PLAIN_LINE = re.compile(r"[^`@$\[\]<>\\*_~^{}&]*(?:\{[#.\w\- =:]*\}[ \t]*)?")
_BLANK_LINES = re.compile(r"(?:[ \t]*\n)*")
# The line under a link's definition that may hold its title or attributes: pandoc reads
# `[reg]: url` over `(which is public) and more` as one paragraph, and a marker between them
# would make a definition and a paragraph instead.
_TITLE_NEXT = re.compile(r"[ \t]*[\"'({]")
# Under a heading, a line that opens with what may be a definition's label in a shape
# `_LINK_LINE` does not take: its title on the next line, `{attributes}`, several words. The
# block is left unmarked, as it always was; a marker in front of it would print the
# definition and break every link to it. A label may hold one level of brackets.
_DEFINITION_OPENS = re.compile(r"[ ]{0,3}\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]:")
# An image alone in its paragraph, which pandoc makes a figure with a caption. Loosely, from
# `![` to a closing bracket: captions nest brackets and paths hold parentheses, and a
# paragraph that opens with an image and ends on a bracket losing its identifier is the
# safe way to be wrong.
_FIGURE = re.compile(r"!\[.*[)\]}]", re.DOTALL)
# A TeX command. `\newpage` alone is a raw block, and marked it became an empty paragraph.
_TEX = re.compile(r" {0,3}\\[A-Za-z]")
# The tags pandoc's reader takes for a block: its `blockHtmlTags`, `blockDocBookTags` and
# `epubTags` (Text/Pandoc/Readers/HTML/TagCategories.hs, 3.9.0.2), taken from its source and
# checked by `test_a_tag_ends_a_paragraph_exactly_when_pandoc_ends_it`, which asks pandoc about
# each. These end a paragraph wherever they stand: `text <div>x</div> more` is three blocks.
# Pandoc reads DocBook in markdown, so `<note>` and `<example>` are blocks as much as `<div>`;
# the first version of this list held HTML's own and marked a table row under `<example>`.
_BLOCK_HTML = (
    "address|article|aside|blockquote|body|canvas|caption|center|col|colgroup|dd|details|dir|"
    "div|dl|dt|fieldset|figcaption|figure|footer|form|frameset|h[1-6]|head|header|hgroup|hr|"
    "html|isindex|li|main|menu|meta|nav|noframes|ol|output|p|pre|script|section|summary|table|"
    "tbody|td|textarea|tfoot|th|thead|title|tr|ul|"
    "bibliolist|calloutlist|caution|classsynopsis|cmdsynopsis|epigraph|equation|example|"
    "formalpara|funcsynopsis|glosslist|important|informalequation|informalexample|"
    "informalfigure|informaltable|itemizedlist|literallayout|mediaobject|msgset|note|"
    "orderedlist|para|procedure|programlisting|programlistingco|qandaset|screen|screenco|"
    "screenshot|segmentedlist|sidebar|simpara|simplelist|synopsis|task|tip|variablelist|warning|"
    "case|default|switch"
)
# A raw HTML block only where a block starts, inline after text: pandoc's
# `eitherBlockOrInline`, less `script`, which it also lists as a block and splits at mid-line,
# and with `style`, which it lists as a block and reads inline mid-line all the same.
_OPENING_HTML = (
    "applet|area|audio|button|del|embed|iframe|ins|map|noscript|object|progress|source|style|"
    "svg|track|video"
)
# A tag pandoc does not know is inline wherever it stands, so "Concentrations <LLOQ and
# >ULOQ were excluded." is one paragraph. Anything but these used to be taken for a block,
# and such a paragraph went without an identifier. `_HTML_TAG` is the first line of a block,
# where either list opens one; `_HTML_LINE` a later line, where only a block tag does.
_HTML_TAG = re.compile(
    rf" {{0,3}}</?(?:{_BLOCK_HTML}|{_OPENING_HTML})(?=[\s/>]|$)", re.IGNORECASE
)
_HTML_LINE = re.compile(rf" {{0,3}}</?(?:{_BLOCK_HTML})(?=[\s/>]|$)", re.IGNORECASE)
# A block tag, whole, anywhere in a line - and not escaped: `\<div>` is text to pandoc, which
# is how `import` writes a `<div>` a co-author typed. `\\<div>` is a backslash and a tag.
_HTML_BLOCK_TAG = re.compile(
    rf"(?<!\\)(?:\\\\)*</?(?:{_BLOCK_HTML})(?![\w-])(?:\s[^<>]*)?/?>", re.IGNORECASE
)
# Tags pandoc reads as inline. The tagger no longer asks this list, since pandoc reads a tag
# it does not know as inline too; `gates.revision` does, and takes a line holding one whole
# tag that is not on it for a boundary between runs of a paragraph's lines.
_INLINE_HTML = (
    "a|abbr|b|bdi|bdo|br|cite|code|data|dfn|em|font|i|img|kbd|mark|q|s|samp|small|span|"
    "strike|strong|sub|sup|time|tt|u|var|wbr"
)
_TEX_ENVIRONMENT = re.compile(r"\\begin[ \t]*\{")
# A brace not escaped: after an even number of backslashes, none included.
_UNESCAPED_OPEN = re.compile(r"(?<!\\)(?:\\\\)*\{")
_UNESCAPED_CLOSE = re.compile(r"(?<!\\)(?:\\\\)*\}")


def _brace_group_runs_on(stripped: str) -> bool:
    """Whether a block holds half of a brace group: an open brace left unclosed, the head of
    a group that runs on past the blank line, or a close brace nothing opened, its tail.

    Only an unescaped brace counts, either way: an escaped one is text. Counting every
    brace refused the `\\{&lbrace;` `import` writes before a binding, three against two. And
    `import` escapes both braces a co-author types, so `{{table.x}}` typed in Word comes back
    `\\{\\{table.x\\}\\}`, none against none. A close brace used to go back bare and was a
    tail with nothing opened: `The ratio } was...` merged and went without an identifier.
    """
    return len(_UNESCAPED_OPEN.findall(stripped)) != len(_UNESCAPED_CLOSE.findall(stripped))


def _backslashed(text: str, at: int) -> bool:
    """Whether the character at `at` is escaped: an odd number of backslashes before it.

    Pandoc reads `\\<!--`, `\\<div>` and `\\\\begin{x}` as the text they show, and `import`
    writes what a co-author typed in Word so: taken for markup all the same, a `<!--` typed
    there hid every paragraph up to the next `-->`. Two backslashes escape each other, and
    what follows them is markup again."""
    run = at
    while run > 0 and text[run - 1] == "\\":
        run -= 1
    return (at - run) % 2 == 1


def _unescaped(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    """The first match of `pattern` in `text` that no backslash escapes."""
    return next(
        (found for found in pattern.finditer(text) if not _backslashed(text, found.start())),
        None,
    )


def splits_a_paragraph(text: str) -> str | None:
    """What in `text` ends a paragraph, or sets part of it apart in Word, wherever in the
    paragraph it stands; None if nothing does.

    Pandoc ends a paragraph at a LaTeX environment or a block-level HTML tag, mid-line too,
    and carries on with a raw block, unless it is escaped. Display maths stays in the
    paragraph for pandoc's reader, and its Word writer gives it a paragraph of its own. A
    paragraph whose source holds any of them gets no identifier (`_untagged`). A binding's
    value is substituted after that, so G2 asks the same of every value a paragraph prints.
    """
    if _unescaped(_TEX_ENVIRONMENT, text) is not None:
        return say("a LaTeX environment")
    if _unescaped(_HTML_BLOCK_TAG, text) is not None:
        return say("an HTML block tag")
    if "$$" in text:
        return say("display maths")
    return None


# A comment, a declaration, a processing instruction. Opening a block only: inside a
# paragraph a comment is inline and the paragraph survives.
_HTML_LEAD = re.compile(r" {0,3}<[!?]")


def _enumerates(line: str) -> bool:
    """Whether a line starts an ordered list, by pandoc's rules rather than by its look."""
    found = _ENUMERATOR.match(line)
    if found is None:
        return False
    num, gap = found["num"], found["gap"]
    if len(num) > 1 and num.isalpha() and _ROMAN.fullmatch(num) is None:
        return False
    if found["delim"] == "." and len(num) == 1 and num.isupper() and gap:
        # "C. difficile was isolated" is a sentence. Pandoc wants two spaces or a tab after
        # a single capital and a period, so that an initial does not start a list.
        return gap[:2] == "  " or gap[:1] == "\t"
    return True


def _opens_block(line: str) -> bool:
    """Whether a block's first line makes it something other than a paragraph."""
    return (
        _INDENTED.match(line) is not None
        or _BULLET.match(line) is not None
        or _enumerates(line)
        or _QUOTE_OR_BAR.match(line) is not None
        or _RULE.fullmatch(line) is not None
        or _THEMATIC.fullmatch(line) is not None
        or _DEFINITION.match(line) is not None
        or _CAPTION.match(line) is not None
        or _TEX.match(line) is not None
        or _HTML_LEAD.match(line) is not None
        or _HTML_TAG.match(line) is not None
    )


def _untagged(block: str) -> bool:
    """Whether a block is anything other than one ordinary paragraph.

    Only a paragraph can carry the marker. In front of anything else it changes what pandoc
    reads: `[]{#id}- item one` is no longer a list, and the document printed every list in
    the manuscript as one run-on paragraph with its dashes in it. The same went for block
    quotes, numbered lists, line blocks, grid tables, rules, footnote definitions and a lone
    image, which stopped being a figure.

    Some blocks survive a marker and are still refused one. `[]{#id}| a | b |` is a table
    with a bookmark in its first cell; `[]{#id}Term\\n: definition` is a definition list with
    a bookmark on the term; a paragraph followed without a blank line by a code fence or a
    `<div>` becomes a paragraph and something else. `import` reads the bookmarked Word
    paragraph and splices its text over the *whole* source block, so a co-author's edit to
    one cell would have replaced the table with that cell's text. A block qualifies only if
    pandoc reads the whole of it as one paragraph.
    """
    lines = block.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return True
    stripped = block.strip()
    value = PLACEHOLDER.fullmatch(stripped)
    if (
        # A heading, which a marker would unmake. Only as pandoc reads one: `#Methods` and
        # ` # Methods` are paragraphs, and went unmarked when any `#` did.
        _ATX_OPENS.match(block) is not None
        # A LaTeX environment or a block-level HTML tag, wherever it opens, or display maths:
        # one paragraph to pandoc's reader and three to its Word writer, which gives the
        # equation a paragraph of its own. The bookmark stayed on the words before it, and
        # `import` spliced them over the equation and everything after it.
        or splits_a_paragraph(stripped) is not None
        # A brace group left open runs on across the blank line when it is raw TeX -
        # `\footnote{In one analysis.\n\nAnd in another.}` is one paragraph - so neither half
        # is the paragraph the bookmark lands in.
        or _brace_group_runs_on(stripped)
        or _FENCE.match(stripped) is not None
        # A lone table or figure, or a misspelt placeholder. Not a lone value or pointer,
        # which is a paragraph printing a number: skipped, a paragraph cut down to its number
        # in Word lost its identifier, and its next edit was dropped with "nothing came back".
        or (
            re.fullmatch(r"\{\{[^}]*\}\}", stripped) is not None
            and not (value and value.group("ns") in INLINE_NAMESPACES)
        )
        or _FIGURE.fullmatch(stripped) is not None
        or _opens_block(lines[0])
    ):
        return True
    # What can end a paragraph without a blank line. At the top level a list, a quote or a
    # heading cannot - pandoc wants a blank line before those. A definition follows a
    # one-line term, so only the second line can start one.
    rest = lines[1:]
    if (rest != [] and _DEFINITION.match(rest[0]) is not None) or any(
        _RULE.fullmatch(line) is not None
        or _FENCE_LINE.match(line) is not None
        or _HTML_LINE.match(line) is not None
        for line in rest
    ):
        return True
    # Inside a list item, which is what an indented block is, a nested list, the list's next
    # item or a definition needs no blank line. `  Matched on:\n  - age\n- Drugs were
    # mapped.` is a paragraph and two list items, and `import` spliced the items away with
    # the paragraph.
    return lines[0][:1] == " " and any(
        _BULLET.match(line.lstrip()) is not None
        or _enumerates(line.lstrip())
        or _DEFINITION.match(line.lstrip()) is not None
        for line in rest
    )


# Raw content pandoc carries across blank lines without reading it as markdown, wherever it
# opens: an HTML comment, a LaTeX environment (`\begin {table}` with a space included), and
# an HTML element whose content is verbatim.
_VERBATIM = "(?i:pre|script|style|textarea)"
_RAW_OPEN = re.compile(
    rf"<!--|\\begin[ \t]*\{{[^{{}}\n]+\}}|<(?P<tag>{_VERBATIM})(?=[\s>]|$)"
)
_RAW_CLOSE = re.compile(
    rf"(?P<comment>-->)|\\(?P<tex>begin|end)[ \t]*\{{(?P<env>[^{{}}\n]+)\}}"
    rf"|</(?P<tag>{_VERBATIM})(?=[\s>]|$)"
)


class _Closers:
    """Where each piece of raw content closes, found in one pass over the text.

    Searching from each block to the end of the text for its closer was quadratic: 80,000
    paragraphs that each left a comment open took 26 seconds, and so did 80,000 LaTeX
    environments with different names, in code `check` reaches through G13. Every closer is
    indexed once instead, and a LaTeX environment is matched to its own `\\end` the way
    pandoc matches it, nested environments of the same name included.
    """

    def __init__(self, text: str) -> None:
        self._comments: list[int] = []
        self._tags: dict[str, list[int]] = {}
        self._environments: dict[int, int] = {}
        open_environments: dict[str, list[int]] = {}
        for found in _RAW_CLOSE.finditer(text):
            if found["comment"]:
                # Inside a comment or a verbatim element pandoc reads no escapes: `\-->`
                # closes it. A LaTeX command after an odd run of backslashes is none - `\\`
                # is a line break, and `end{x}` text after it.
                self._comments.append(found.end())
            elif found["tag"]:
                self._tags.setdefault(found["tag"].lower(), []).append(found.end())
            elif _backslashed(text, found.start()):
                continue
            elif found["tex"] == "begin":
                open_environments.setdefault(found["env"], []).append(found.start())
            elif open_environments.get(found["env"]):
                self._environments[open_environments[found["env"]].pop()] = found.end()

    def end_of(self, opened: re.Match[str]) -> int:
        """Where the raw content `opened` starts ends, or -1 if it never closes."""
        if opened["tag"]:
            ends = self._tags.get(opened["tag"].lower(), [])
        elif opened.group(0) == "<!--":
            ends = self._comments
        else:
            return self._environments.get(opened.start(), -1)
        at = bisect.bisect_right(ends, opened.end())
        return ends[at] if at < len(ends) else -1


def _raw_end(text: str, start: int, end: int, closers: _Closers) -> int:
    """Where raw content opened in `text[start:end]` ends if it runs past the block, else 0.

    The blocks it swallows are not paragraphs, and a marker in one names a paragraph no
    document contains. The block that opens it is not a whole paragraph either. An opener
    that never closes hides nothing: pandoc reads it as text.
    """
    position = start
    while (opened := _RAW_OPEN.search(text, position, end)) is not None:
        if _backslashed(text, opened.start()):
            # Escaped, it is the text it shows, and opens nothing (see `_backslashed`).
            position = opened.start() + 1
            continue
        closed = closers.end_of(opened)
        if closed > end:
            return closed
        position = opened.end() if closed < 0 else closed
    return 0


# A multiline table's rows are separated by blank lines, and a YAML block in the body may
# hold them too: both open on a line of dashes and close on one (or on `...`, for YAML).
# Any line of dashes ends a table, however short; see `_opens_table` for what opens one.
_DASH_GROUPS = re.compile(r" {0,3}-+(?:[ \t]+-+)*[ \t]*")
# A YAML block in the body: pandoc tries every `---` in column 0 with text straight under
# it, up to the first `---` or `...` in column 0, wherever in a block that falls. Read to
# the end without a limit: every attempt opens on an exact `---`, which is itself a stop
# line, so no two attempts read the same text.
_YAML_OPEN = re.compile(r"---[ \t]*")
_YAML_STOP = re.compile(r"(?:---|\.\.\.)[ \t]*")
_MAPPING, _OTHER = "mapping", "other"
_YAML_DEPTH = 100
_SEQUENCE_ITEMS = re.compile(r"(?:[ \t]*-(?:[ \t]+|$))+")


def _nesting(text: str) -> int:
    """How deep YAML's flow brackets or block sequences nest, read without parsing."""
    depth = deepest = 0
    for char in text:
        if char in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif char in "]}":
            depth = max(depth - 1, 0)
    for line in text.split("\n"):
        items = _SEQUENCE_ITEMS.match(line)
        if items:
            deepest = max(deepest, items.group(0).count("-"))
    return deepest


def _yaml_kind(text: str) -> str:
    """`_MAPPING` if pandoc keeps this as metadata; `_OTHER` otherwise.

    Composed, not loaded: constructing values raised on YAML pandoc accepts -
    `date: 2026-02-30` is a ValueError to PyYAML - and nothing here needs the values. With
    the pure-Python loader, not the C one: thousands of nesting levels overflowed the C
    stack and took the interpreter down, where Python's recursion limit raises instead.
    Nothing at all, a comment alone or a null, is empty metadata to pandoc, not something
    it gives up on.
    """
    import yaml

    if _nesting(text) > _YAML_DEPTH:
        # Composing thousands of levels ran into the recursion limit only after seconds,
        # once per opener. Too deep to be anyone's metadata; left unmarked all the same.
        return _OTHER
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except Exception:  # noqa: BLE001 - any failure to parse is "not metadata"
        return _OTHER
    empty = node is None or (
        isinstance(node, yaml.ScalarNode) and node.tag == "tag:yaml.org,2002:null"
    )
    return _MAPPING if empty or isinstance(node, yaml.MappingNode) else _OTHER


def _yaml_stop(pieces: list[str], index: int) -> tuple[int, bool, str] | None:
    """Where a YAML block tried at `pieces[index]` stops, whether the stop line is the first
    line of its block, and what it holds.

    Pandoc keeps a mapping as metadata. Anything else it gives up on quietly and reads as a
    rule, a table or prose - but only while nothing in it breaks the YAML: a marker at the
    start of a line inside it turns that fallback into a parse error, and the build fails.
    So whatever pandoc tries as YAML is left unmarked, mapping or not.
    """
    lines = pieces[index].split("\n")
    # A file's first block can open on blank lines, which pandoc skips.
    while lines and not lines[0].strip():
        lines.pop(0)
    if not (lines and _YAML_OPEN.fullmatch(lines[0]) and len(lines) > 1 and lines[1].strip()):
        return None
    body: list[str] = []
    for at in range(index, len(pieces)):
        chunk = lines[1:] if at == index else pieces[at].split("\n")
        for position, line in enumerate(chunk):
            if _YAML_STOP.fullmatch(line):
                # Only a `---` can open anything; a block opening on `...` is prose, and
                # marked, the marker removed the stop pandoc was reading to.
                opens = at != index and position == 0 and line.startswith("---")
                return at, opens, _yaml_kind("\n".join(body))
            body.append(line)
    return None


def _opens_table(line: str) -> bool:
    """A line of dashes that can open a multiline table. `-` and `- -` are list items to
    pandoc, which it tries first; a line with a first run of two dashes, or three dashes in
    all - a first column one dash wide - is not."""
    if _DASH_GROUPS.fullmatch(line) is None:
        return False
    return len(line.strip().split()[0]) >= 2 or line.count("-") >= 3


# Lines after which pandoc starts a new block whatever the next line holds, so a table can
# open straight under them: a setext `=` underline, a grid table's border, a line opening on
# `|`, `\end{...}`, a comment's closing `-->` and a YAML block's closing `...`. Fences, pipe
# rows and whole lines of block-level HTML are tested in `_ends_line`. Under prose, a list
# item, a quote, a definition, a caption, a TeX command, an image or a one-line reference
# definition, pandoc 3.9 opens no table: over a line of dashes, most of those are the header
# of a simple table, whose rows end at the next blank line.
_ENDS_LINE = re.compile(
    r" {0,3}(?:=+[ \t]*|\+(?:[-=:]+\+)+[ \t]*|\|.*|\\end[ \t]*\{.*)|\.\.\.[ \t]*"
    r"|(?:(?!<!--).)*-->[ \t]*"
)
# A heading or a whole-line comment ends a block too, but over a single run of dashes pandoc
# reads it as the text of a setext heading, and no table opens.
_HEADING_OR_COMMENT = re.compile(r" {0,3}(?:#+(?:[ \t].*)?|<[!?].*>[ \t]*)")
# A pipe table's separator row. The rows under it end a block without a leading `|` too.
_PIPE_SEPARATOR = re.compile(r" {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*")


def _ends_line(line: str, opener: str, piped: bool) -> bool:
    """Whether a table can open on `opener`, straight under `line`. `piped` says a pipe
    table's separator row sits above `line` in the block."""
    if _HEADING_OR_COMMENT.fullmatch(line):
        return len(opener.split()) > 1
    if _ENDS_LINE.fullmatch(line) or _FENCE_LINE.match(line) or (piped and "|" in line):
        return True
    # Either list: a line holding only `<del>` that starts a block is a raw block, and a table
    # opens under it. Asked only of block tags, this missed the table and marked its row.
    return _HTML_TAG.match(line) is not None and line.rstrip().endswith(">")


@dataclass(frozen=True)
class _Row:
    """One non-blank line of a block, as the table reader sees it."""

    block: int
    dashes: bool
    #: A line that can open a table, with text straight under it. A table and a YAML block
    #: both need that text, so a line of dashes with a blank line under it is only a rule.
    opens: bool
    #: The last line of its block, with a blank line under it.
    ends_block: bool
    #: The last line of its block, with a line pandoc does not call blank under it.
    joined: bool


class _Ruled:
    """Tables and YAML blocks that run across blank lines: where each one ends.

    Without this the middle rows of a three-row multiline table were ordinary-looking
    blocks, and a marker printed into a cell. Asked lazily, by `_blocks`, only of a block
    that is not already inside code, a comment or an earlier span - an example `---` inside
    a code fence is not an opener, and treated as one it swallowed the real YAML after it.
    """

    def __init__(self, pieces: list[str]) -> None:
        self._pieces = pieces
        self._rows: list[_Row] = []
        self._first_row: dict[int, int] = {}
        # Rows that open a table mid-block, straight under a line that ends a block.
        self._inner: dict[int, list[int]] = {}
        for index in range(0, len(pieces), 2):
            lines = [line for line in pieces[index].split("\n") if line.strip()]
            if not lines:
                continue
            # A "blank" line holding a no-break space straight under the block is text to
            # pandoc, however the text was split.
            joined = index + 1 < len(pieces) and (
                re.match(r"\n[ \t]*[^ \t\n]", pieces[index + 1]) is not None
            )
            self._first_row[index] = len(self._rows)
            for at, line in enumerate(lines):
                ends_block = at == len(lines) - 1 and not joined
                dashes = _DASH_GROUPS.fullmatch(line) is not None
                self._rows.append(
                    _Row(
                        block=index,
                        dashes=dashes,
                        opens=dashes and not ends_block and _opens_table(line),
                        ends_block=ends_block,
                        joined=at == len(lines) - 1 and joined,
                    )
                )
            self._inner[index] = self._inner_openers(lines, self._first_row[index])
        # Where the table read from each opening row ends, filled in as asked. Tables that
        # open straight under one another share an end, so each chain is walked once.
        self._ends: dict[int, int | None] = {}
        # The next line of dashes after each row, for finding where a table ends.
        self._next_dashes: list[int | None] = [None] * len(self._rows)
        following: int | None = None
        for row in range(len(self._rows) - 1, -1, -1):
            self._next_dashes[row] = following
            if self._rows[row].dashes:
                following = row
        self._opens = {
            block
            for block, row in self._first_row.items()
            if self._rows[row].opens and not self._closed_in(block, row)
        }

    def _inner_openers(self, lines: list[str], first: int) -> list[int]:
        """The rows of one block, after its first, where pandoc may open a table: straight
        under a line that always ends a block, or under a setext underline of dashes. Only
        the first line of a block was asked, and a table under a `::: {#tbl-a}` fence or a
        heading printed a marker into its rows. Wrong here, a table is followed that pandoc
        does not read, and paragraphs go unmarked, which corrupts nothing."""
        rows = self._rows
        found: list[int] = []
        piped = False
        for at in range(1, len(lines)):
            row, above = first + at, lines[at - 1]
            if rows[row].opens and (
                _ends_line(above, lines[at], piped)
                or (at >= 2 and rows[row - 1].dashes and not rows[row - 2].dashes)
            ):
                found.append(row)
            piped = piped or _PIPE_SEPARATOR.fullmatch(above) is not None
        return found

    def _end_row(self, start: int) -> int | None:
        """The row where the table pandoc reads from the opening line at row `start` ends.

        Pandoc tries a headed multiline table first. Its header runs down to the next line
        of dashes, and when there is a header above that line and text straight under it,
        the rows run on to the line of dashes after. A line holding only a no-break space
        is a header line too. Otherwise the table is headless and ends on the first line of
        dashes. Where a line that can open a table follows the end straight away, another
        table begins there. Ending always on the first line of dashes printed a marker into
        the rows of a headed table.

        Each row a walk passes is remembered with the walk's end, so a chain is walked once.
        What is remembered holds for a row however it is reached: a table opening straight
        under another that never finds its closing line leaves the first table's end,
        `row - 1`. Only a table asked about directly can find no line of dashes after it and
        be no table at all, and that is answered before anything is remembered.
        """
        if self._next_dashes[start] is None:
            return None
        rows = self._rows
        walked: list[int] = []
        end = start - 1
        while start not in self._ends:
            walked.append(start)
            first = self._next_dashes[start]
            if first is None:
                break
            headed = first > start + 1 or rows[start].joined
            under = rows[first].joined or (
                not rows[first].ends_block
                and first + 1 < len(rows)
                and rows[first + 1].block == rows[first].block
                and not rows[first + 1].dashes
            )
            end = first
            if headed and under and self._next_dashes[first] is not None:
                end = self._next_dashes[first]
            after = end + 1
            if not (
                after < len(rows)
                and rows[after].block == rows[end].block
                and rows[after].opens
            ):
                break
            start = after
        else:
            end = self._ends[start]
        for row in walked:
            self._ends[row] = end
        return end

    def _closed_in(self, block: int, row: int) -> bool:
        """Whether the table read from the block's opening line ends inside the block."""
        end = self._end_row(row)
        return end is not None and self._rows[end].block == block

    def _table_end(self, index: int) -> int | None:
        """The block where the table pandoc reads from the rule opening `index` ends."""
        end = self._end_row(self._first_row[index])
        return None if end is None else self._rows[end].block

    def end(self, index: int) -> int | None:
        """The block a span opened in `index` ends in, or None if it opens none: from the
        block's first line, or from a table opening further down it."""
        ends = [self._opened_end(index), self.inner_end(index)]
        found = [end for end in ends if end is not None]
        return max(found) if found else None

    def inner_end(self, index: int) -> int | None:
        """The last block reached by a table opening mid-block in `index`, if past it."""
        ends = [self._end_row(row) for row in self._inner.get(index, ())]
        blocks = [self._rows[end].block for end in ends if end is not None]
        later = [block for block in blocks if block > index]
        return max(later) if later else None

    def _opened_end(self, index: int) -> int | None:
        """The block a span opened on the first line of `index` ends in.

        A table runs to a line of dashes: a row that happens to read `...` is a row. A
        `---` pandoc tries as YAML is hidden up to where the YAML stops; a mapping ends
        there, and anything else pandoc reads again as a table from the same `---`.
        """
        if index not in self._opens:
            return None
        rule = self._table_end(index)
        tried = _yaml_stop(self._pieces, index)
        if tried is None:
            return rule
        stop, opens_block, kind = tried
        if kind == _MAPPING:
            return stop if stop != index else None
        # Given up on, the tried text must stay unbroken up to the stop, and pandoc reads a
        # table from the same `---` instead. When that table ends on the stop's own `---`, or
        # past it, the line is part of the table. When it ended earlier, the stop's `---` is
        # pandoc's next opener to try, and it has to be asked.
        tried_to = stop - 2 if opens_block and rule is not None and rule < stop else stop
        ends = [end for end in (tried_to, rule) if end is not None and end > index]
        return max(ends) if ends else None


def _definitions(block: str, above: str, below: str) -> bool:
    """Whether a block is link and footnote definitions and nothing else, in shapes pandoc
    reads no other way, with a blank line above it and nothing a note would run into below.
    `above` and `below` are what `_around` gives."""
    return _blank_above(above) and _only_definitions(block, below)


def only_definitions_between(text: str) -> bool:
    """Whether `text`, the source between two paragraphs, holds nothing but blank lines and
    the definitions `tag` leaves unmarked for being definitions - nothing that renders in the
    body.

    `merge` asks it where a section ends, by the same test `_blocks` marks by: a definition
    is no boundary, because pandoc reads it wherever it stands. A line pandoc does not take
    for blank - one holding only a no-break space - is a boundary, as `_blocks` has it: it
    leaves the blocks on both sides unmarked, whatever they are, and pandoc prints the line.
    """
    pieces = _BREAK.split(text)
    return all(
        re.search(r"[^ \t\n]", piece) is None
        if index % 2
        else not piece.strip() or _definitions(piece, *_around(pieces, index))
        for index, piece in enumerate(pieces)
    )


def _only_definitions(block: str, below: str) -> bool:
    """Whether every line of a block is a link or footnote definition in a shape pandoc
    can only read as one, the links before the notes, and no note takes in what is below.
    Not the stripped block: a no-break space is text to pandoc, and a line that ends in one
    is not a definition; nor is one indented four spaces."""
    lines = block.strip("\n").split("\n")
    links = 0
    while links < len(lines) and _LINK_LINE.fullmatch(lines[links]):
        links += 1
    notes = lines[links:]
    if not notes:
        return True
    return (
        _NOTE_LINE.fullmatch(notes[0]) is not None
        and all(
            _NOTE_LINE.fullmatch(line)
            or _continues_a_note(line, _NOTE_LINE.fullmatch(above) is not None)
            for above, line in itertools.pairwise(notes)
        )
        and _blank_below(below)
    )


def _continues_a_note(line: str, under_label: bool) -> bool:
    """Whether pandoc reads `line`, under a footnote's first line, as more of that footnote;
    `under_label` when the line above it is a note's label.

    A note's label decides it, and pandoc takes almost any line under it into the note: a
    hard-wrapped footnote is one. Marked for its second line, it printed as text on every
    build, though #25 had let it work. Not a line pandoc ends the note at (`_NOTE_ENDS`),
    which opens another note or prints; not a link's definition, which would resolve
    nowhere inside the note; not an underline or a table's rule, which directly under the
    label make it a heading, and further down leave the block to `_untagged`, which marks
    none; and not, directly under the label, a definition list's `:` or `~` with a space
    after it, which make it a term. Further down pandoc takes those into the note too.

    Refusing a line is not the safe side by itself: a block not left alone is read for raw
    content, where pandoc keeps a `<!--` inside the note or the term, and it then hid the
    paragraphs below. So a bare `:` under the label, which also makes a term, and a `:::`
    line, which ends the note inside a fenced div, are taken in. The term prints visibly;
    what follows the `:::` in the block, `_untagged` leaves unmarked either way, as it does
    any block with a div fence inside it."""
    return not (
        _NOTE_ENDS.match(line)
        or _LINK_LINE.fullmatch(line)
        or _RULE.fullmatch(line)
        or (under_label and _DEFINITION_TEXT.match(line))
    )


def _term_under_a_note(block: str, above: str) -> bool:
    """Whether a block is a note's label with a definition list's `:` or `~` directly under
    it - with text, a space or tab, or alone, indented up to three spaces - which pandoc
    reads as a definition list: the label its term, the rest its definition. `above` is what
    `_around` gives.

    Neither part is a note, but each is read by itself all the same, the term as one line of
    inline text and the definition as blocks of its own, so a `<!--` or a `<pre>` in either
    opens nothing beyond them. Followed on, a comment opened in the label hid the paragraphs
    below up to the next `-->`, while pandoc printed them.

    Only the two lines, the label and the definition's, with nothing after them in the
    block. A lazy line of the definition ends where pandoc starts something else - a code
    fence, a list's first item, the close of a div or of any tag it takes for a block around
    the block - and what follows it is at the top level, where a comment opened hides what
    is below it. Two review rounds each found another such line that a list of them had
    missed, and taken for a term's by itself, the paragraphs in the comment were marked. A
    longer block is followed as any is."""
    lines = block.strip("\n").split("\n")
    return (
        _blank_above(above)
        and len(lines) == 2
        and _NOTE_LINE.fullmatch(lines[0]) is not None
        and _DEFINITION.match(lines[1]) is not None
    )


def _blank_below(below: str) -> bool:
    """Whether the next block starts afresh after a note. `below` is what separates them
    and the next block's first line, empty at the end of the text.

    Pandoc ends a note at a line blank to it - empty, or spaces and tabs - unless the line
    after that is indented four columns, a tab reaching the next four: that line opens the
    note's next paragraph, and the unindented lines under it are more of it. So the note is
    left alone only when some line between it and the next block is blank, and the line
    after the last such line is indented less. Indented, a zero-width space in the next
    block showed nothing and took the paragraph under it into the footnote. A note of
    several paragraphs is marked with it, as it always was."""
    lines = below.split("\n")[1:]
    if not lines:
        return True
    blank = [at for at, line in enumerate(lines[:-1]) if line.strip(" \t") == ""]
    return bool(blank) and len(_INDENT.match(lines[blank[-1] + 1]).group().expandtabs(4)) < 4


def _blank_above(above: str) -> bool:
    """Whether the line directly above a block is blank to pandoc too: empty, or spaces and
    tabs. `above` is the whole run the split took for blank. Only its last line matters:
    under a full-width space and then an empty line, a block starts afresh."""
    lines = above.split("\n")
    return len(lines) < 2 or lines[-2].strip(" \t") == ""


def _around(pieces: list[str], index: int) -> tuple[str, str]:
    """What separates `pieces[index]` from the blocks before and after it. `below` also
    holds the next block's first line, whose indent decides whether a note runs on into it;
    both are empty at the edges of the text."""
    above = pieces[index - 1] if index else ""
    below = ""
    if index + 2 < len(pieces):
        below = pieces[index + 1] + pieces[index + 2].partition("\n")[0]
    return above, below


def _lead_end(block: str, above: str) -> tuple[int, bool]:
    """How far into `block` the headings and link definitions it opens with run - 0 when it
    opens with neither, or under a line pandoc does not take for blank - and whether a
    heading is among them. Only a heading of plain text is passed over (`_PLAIN_LINE`):
    markup opened in its line can close on the next, and pandoc then reads that line into
    the heading. Passed over, a citation's locator there was the paragraph's to `import`,
    and an edit in Word wrote it into the source cut off from its citation."""
    if not _blank_above(above):
        return 0, False
    at = start = _BLANK_LINES.match(block).end()
    headed = False
    while at < len(block):
        heading = _SETEXT.match(block, at) or _ATX.match(block, at)
        if heading and all(map(_PLAIN_LINE.fullmatch, heading.group().split("\n"))):
            at, headed = heading.end(), True
            continue
        if heading:
            break
        end = block.find("\n", at)
        end = len(block) if end < 0 else end
        if not _LINK_LINE.fullmatch(block, at, end) or _TITLE_NEXT.match(block, end + 1):
            break
        at = min(end + 1, len(block))
    return (at, headed) if at > start else (0, False)


def _marker_at(block: str, above: str, below: str) -> int | None:
    """Where in `block` its identifier goes, or None when it gets none: in front of its
    first character, or in front of the paragraph under the headings and link definitions
    it opens with, when what follows them is one paragraph by `_untagged`'s reading.

    Under a heading - at the top of the block or after a link - a line that may open a
    definition gets none, nor does anything that is not one paragraph, as a block holding a
    heading never did. Under a link's definition alone, what is not one paragraph goes
    unmarked with it, as it would on its own."""
    head, headed = _lead_end(block, above)
    if head:
        rest = block[head:]
        if not rest.strip() or _definitions(rest, "", below):
            return None
        if (headed and _DEFINITION_OPENS.match(rest)) or _untagged(rest):
            return None
        return head + len(rest) - len(rest.lstrip(" \t"))
    if _untagged(block) or _definitions(block, above, below):
        return None
    return len(block) - len(block.lstrip())


def _blocks(text: str) -> Iterator[tuple[int, str, int | None]]:
    """Every piece of `text` in order, with its index and where in it the identifier goes:
    None for none, or an offset into the piece (`_marker_at`).

    `tag` and `tagged_paragraphs` both iterate this rather than splitting for themselves, so
    the identifier a document carries and the one `import` looks up are computed by the same
    code and cannot drift apart.

    Most of the decision is `_untagged`, one block at a time. What it cannot see is a block
    that is inside something opened earlier: the second half of a fenced code block with a
    blank line in it, or of a comment. A marker there would print inside the code, or name a
    paragraph that reaches no document.
    """
    fences = iter(fenced_spans(text))
    fence = next(fences, None)
    closers = _Closers(text)
    hidden = 0
    cursor = 0
    pieces = _BREAK.split(text)
    # A "blank" line holding a non-breaking space, an em or ideographic space or a form feed
    # separates blocks for the numbering and not for pandoc, which reads one paragraph
    # across it. Marked, the first half's bookmark sat on the whole joined paragraph and
    # `import` spliced it over the first half, writing the second half twice. Both halves go
    # unmarked instead: renumbering would move every identifier after them.
    joined = [
        index % 2 == 1 and re.search(r"[^ \t\n]", piece) is not None
        for index, piece in enumerate(pieces)
    ]
    ruled = _Ruled(pieces)
    ends = list(itertools.accumulate(len(piece) for piece in pieces))
    for index, piece in enumerate(pieces):
        apart = not (joined[max(index - 1, 0)] or joined[min(index + 1, len(pieces) - 1)])
        origin = cursor
        start = cursor + len(piece) - len(piece.lstrip())
        end = cursor + len(piece)
        cursor = end
        while fence is not None and fence.end <= start:
            fence = next(fences, None)
        inside = fence is not None and fence.start <= start
        if inside or start < hidden:
            # What hid this block can end inside it, and raw content opened after that point
            # swallows the blocks that follow just the same.
            resume = max(fence.end if inside else 0, hidden)
            if resume == end == hidden:
                # The block where a table or YAML span ends: something can open after the
                # span in it. Read from the block's start, which only hides more, or from
                # where its code closes; missed, a second table's rows were marked.
                if not inside:
                    resume = start
                elif fence.end < end:
                    resume = fence.end
            if resume < end:
                hidden = max(hidden, _raw_end(text, resume, end, closers))
                # A table can open in it too and is followed as in any block: on its first
                # line or further down, or only further down when the block starts inside
                # code - its first line is code. A span pandoc does not have, from a line
                # taken for an opener, ran on to a real table's header underline and ended
                # there; read only further down, the block missed the real table's own top
                # rule, and its rows were marked. What seems to open inside the span, or in
                # the code above the close, only hides more.
                table = ruled.inner_end(index) if inside else ruled.end(index)
                if table is not None:
                    hidden = max(hidden, ends[table])
            yield index, piece, None
            continue
        # A definition's text is read by itself: a `<!--` or a `<pre>` in a note, or in a
        # link's title, opens nothing beyond it. Followed on, it hid every paragraph after the
        # note up to the next `-->`, while pandoc printed them all.
        definitions = apart and _definitions(piece, *_around(pieces, index))
        term = apart and _term_under_a_note(piece, _around(pieces, index)[0])
        # From the block's own first character, indentation included: `  <pre>` opens a
        # line, and a search starting at the `<` cannot see that it does.
        runs_on = 0 if definitions or term else _raw_end(text, origin, end, closers)
        closer = None if definitions else ruled.end(index)
        if closer is not None:
            runs_on = max(runs_on, ends[closer])
        hidden = max(hidden, runs_on)
        at = None if runs_on or not apart or definitions else _marker_at(
            piece, *_around(pieces, index)
        )
        yield index, piece, at


def tag(text: str, relative: str, *, mark: bool = False) -> str:
    """Give every ordinary paragraph of one source file an invisible identifier.

    Headings are skipped: `[]{#id}# Methods` is not a heading. So are lists, quotes, tables,
    fenced divs, code, and paragraphs that are nothing but a table or figure placeholder,
    because those become a table or a figure rather than a paragraph. A misspelt
    placeholder standing alone is skipped with them; `check` refuses it. `_untagged` says
    why each one. So are link and footnote definitions, which put nothing in the body
    (`_definitions`).

    With `mark`, every binding and citation in a tagged paragraph gets a Word bookmark
    around it as well, written as raw OpenXML that pandoc passes through untouched. Only the
    build `import` compares with is marked, and it is what tells `align` exactly where each
    token's rendering begins and ends. It was a `[token]{#id}` span first, and a span adds
    brackets: beside an unbalanced one, pandoc paired them differently, the text still read
    the same, and the extent lost its first character - so a rewording wrote a `[` twice.
    """
    slug = paragraph_slug(relative)
    out = []
    counter = iter(range(1_000_000))
    for index, piece, at in _blocks(text):
        if at is None:
            out.append(piece)
            continue
        marker = _TAG.format(slug=slug, index=index)
        body = piece[at:].rstrip()
        end = at + len(body)
        if mark:
            code = [m.span() for m in _SCAN.finditer(body) if m.lastgroup in ("code", "coded")]
            spans = [t.span() for t in _tokens(body) if _markable(body, t.start(), code)]
            bookmarked = [
                (_APART if body[a - 1 : a] == "`" else "") + _bookmarked(body[a:b], slug, counter)
                for a, b in spans
            ]
            for (a, b), replacement in reversed(list(zip(spans, bookmarked, strict=True))):
                body = body[:a] + replacement + body[b:]
        # By position: under a heading, the paragraph's words can be the heading's too.
        out.append(f"{piece[:at]}[]{{#{marker}}}{body}{piece[end:]}")
    return "".join(out)


# A bookmark is raw inline code, and its opening backtick has to open it. Straight after a
# code span's closing backtick it joined that run instead: pandoc read the code and the
# bookmark as one raw span and wrote `age<65` into the document as XML, so the marked build
# was not a readable .docx and `import` stopped for the whole manuscript. An empty comment
# keeps the two apart, and the Word writer drops it.
_APART = "<!-- -->"


def _markable(body: str, start: int, code: list[tuple[int, int]]) -> bool:
    """Whether the token at `start` can carry bookmarks.

    Not inside code, where pandoc reads no raw span, and not after an odd run of
    backslashes, which would escape the bookmark's backtick. Unmarked, the token has no
    extent, and a rewording of its paragraph is refused, as one whose extents cannot be read
    is.
    """
    if any(a < start < b for a, b in code):
        return False
    before = body[:start]
    return (len(before) - len(before.rstrip("\\"))) % 2 == 0


def _bookmarked(token: str, slug: str, counter) -> str:
    """`token` between a raw bookmark start and end, invisible in the built document."""
    number = next(counter)
    # Far above the identifiers pandoc numbers its own bookmarks with.
    ident = 1_000_000 + number
    start = f'`<w:bookmarkStart w:id="{ident}" w:name="{TOKEN}{slug}-{number}"/>`{{=openxml}}'
    end = f'`<w:bookmarkEnd w:id="{ident}"/>`{{=openxml}}'
    return f"{start}{token}{end}"


def tagged_paragraphs(project) -> dict[str, tuple[Path, str, int]]:
    """The identifier of every source paragraph: its file, its text, and where it starts.

    The offset is what makes a merge exact. Splicing by `text.replace(original, rebuilt, 1)`
    rewrote the *first* paragraph reading that way — and a limitation restated in the
    Abstract and again in the Discussion is ordinary in a paper, so an edit to the second
    copy silently rewrote the first and left the second alone. Two corruptions, nothing
    reported, after the identifier had been established precisely so nothing had to be
    guessed. `bind` already learned this; the round trip had not.
    """
    return {
        name: (path, text, start)
        for path, relative, raw in _sources(project)
        for name, text, start in identified(raw, relative)
    }


def _sources(project) -> list[tuple[Path, str, str]]:
    """Every source file: its path, its path within `manuscript/`, and its text."""
    from manuscript_guard.gates.numbers import source_files

    root = project.path("manuscript")
    return [
        (path, path.relative_to(root).as_posix(), read_text(path))
        for path in source_files(root)
    ]


def identified(
    raw: str, relative: str, *, front: re.Pattern[str] | None = None
) -> list[tuple[str, str, int]]:
    """Each tagged paragraph of one source file: its identifier, its text, and its offset.

    `front` numbers them with the front matter taken to end where a past release took it
    to, one of `_PAST_FRONTS`, for a document built before paragraphs were recorded.
    """
    return [(name, text, start) for name, text, start, _before in _walk(raw, relative, front)]


def _body(raw: str, front: re.Pattern[str] | None = None) -> str:
    """The text of a source file that is tagged: without its front matter, stripped exactly
    as `assemble` strips it before tagging. Indexing the raw source while the document was
    tagged from the stripped text put every identifier one block out of step - the two must
    read the same string or the identifier stops naming anything."""
    if front is not None:
        found = front.match(raw)
        return raw[found.end() :].lstrip("\n") if found else raw
    from manuscript_guard.build.assemble import strip_front_matter

    return strip_front_matter(raw)[0]


def _walk(
    raw: str, relative: str, front: re.Pattern[str] | None = None
) -> list[tuple[str, str, int, str]]:
    """`identified`, with the text of the block before each paragraph: a heading, a
    paragraph, anything but blank lines, or nothing at the top of the file."""
    text = _body(raw, front)
    slug = paragraph_slug(relative)
    # Offsets are into the file on disk, not into the stripped copy: the merge splices into
    # the real file, and a paragraph would land one front matter earlier.
    cursor = len(raw) - len(text)
    out: list[tuple[str, str, int, str]] = []
    before = ""
    for index, para, at in _blocks(text):
        if at is not None:
            # The paragraph alone, under any headings: `import` splices exactly this.
            name = _TAG.format(slug=slug, index=index)
            out.append((name, para[at:].rstrip(), cursor + at, before))
        cursor += len(para)
        if para.strip():
            before = para.strip()
    return out


def _beside_of(sources: list[tuple[Path, str, str]]) -> dict[str, str]:
    """For each paragraph, the blocks without an identifier on either side of it, up to the
    paragraphs before and after it in its document: headings, captions, tables, comments,
    link definitions, a heading written straight above a paragraph with no blank line.

    Across files, because the main text's files are one document and the supplement's
    another, so the heading opening the next file stands directly under the last paragraph
    of this one in Word; in the order the build prints them (`printed_order`). Only what has
    no identifier: a paragraph reworded beside it could not have been a heading the
    co-author ran into it.
    """
    return {
        name: repr((runs[position], runs[position + 1]))
        for names, runs in _printed(sources)
        for position, name in enumerate(names)
    }


def _printed(sources: list[tuple[Path, str, str]]) -> list[tuple[list[str], list[list[str]]]]:
    """Each document's paragraphs, the main text's and then the supplement's, in the order
    the build prints them, and the blocks without an identifier in each stretch around them:
    before the first, between each two, and after the last. See `_beside_of`."""
    from manuscript_guard.gates.numbers import SUPPLEMENTARY, printed_order

    documents: list[tuple[list[str], list[list[str]]]] = []
    for supplement in (False, True):
        files = {
            path: (relative, raw)
            for path, relative, raw in sources
            if relative.startswith(f"{SUPPLEMENTARY}/") == supplement
        }
        names: list[str] = []
        runs: list[list[str]] = [[]]
        for path in printed_order(list(files), supplementary=supplement):
            relative, raw = files[path]
            slug = paragraph_slug(relative)
            for index, para, at in _blocks(_body(raw)):
                shown = (para if at is None else para[:at]).strip()
                if shown:
                    runs[-1].append(shown)
                if at is not None:
                    names.append(_TAG.format(slug=slug, index=index))
                    runs.append([])
        documents.append((names, runs))
    return documents


def paragraph_record(project) -> dict[str, str]:
    """What the build records of each paragraph, `{identifier: <text>.<before>.<around>}`:
    a hash of its text, one of the block before it, and one of the blocks without an
    identifier around it (`_beside_of`). See `PARAGRAPHS_PROPERTY`."""
    sources = _sources(project)
    around = _beside_of(sources)
    return {
        name: _recorded_as(text, before, around[name])
        for _path, relative, raw in sources
        for name, text, _start, before in _walk(raw, relative)
    }


def renumbered(project) -> dict[str, str]:
    """The source files whose paragraphs a past release numbered differently from this one,
    as their identifier slug and their path within `manuscript/`.

    A document that records no paragraphs was numbered by one of the releases whose front
    matter rule is in `_PAST_FRONTS`, or, if built by a later one before paragraphs were
    recorded, as now. Where they all agree it does not matter which, and it is read as it
    always was; only these files are a question.
    """
    changed = {}
    for _path, relative, raw in _sources(project):
        now = [entry[:2] for entry in identified(raw, relative)]
        if any(
            [entry[:2] for entry in identified(raw, relative, front=rule)] != now
            for rule in _PAST_FRONTS
        ):
            changed[paragraph_slug(relative)] = relative
    return changed


def _slug_of(identifier: str) -> str:
    """The file an identifier belongs to: the slug between `mg-p-` and its index."""
    return identifier.removeprefix("mg-p-").rpartition("-")[0]


@dataclass(frozen=True)
class Numbering:
    """Which of the manuscript's paragraph identifiers a returned document can be read by."""

    #: Why the document cannot be read against this manuscript at all, or None.
    refusal: str | None = None
    #: The identifiers that name, in the source on disk, the paragraph they named when the
    #: document was built. Only these, and those `followed`, are compared, moved or anchored.
    trusted: frozenset[str] = frozenset()
    #: Whether the document records its paragraphs.
    recorded: bool = False
    #: Every identifier it was built with, in its order, when it records them. One that is
    #: not trusted and did not come back was deleted or joined in Word, and is named.
    sent: tuple[str, ...] = ()
    #: For one that records nothing: identifiers given now to a paragraph that is only a
    #: value, which releases before 0.2.49 did not tag. Left out of `trusted`, since the
    #: document may never have carried them; one it does carry is trusted after all.
    unsure: frozenset[str] = frozenset()
    #: Trusted identifiers whose paragraph stands among other blocks without an identifier
    #: than at the build (`_beside_of`): a heading, caption, table or comment beside it changed
    #: since. A heading run into one in Word cannot be recognised by the heading beside it
    #: now, so no rewording is merged into it. Known only of a document that records them,
    #: as releases from this one do.
    beside_changed: frozenset[str] = frozenset()
    #: Identifiers not trusted where they stand, each mapped to the one naming its paragraph
    #: now, where the source around it reads as at the build (`_followed`). Compared, moved
    #: and anchored under that one, as a trusted identifier is under its own.
    followed: dict[str, str] = field(default_factory=dict)
    #: Each identifier it was built with, mapped to one naming a paragraph whose source reads
    #: now as that one's read at the build (`_same_text`), where there is one. What a
    #: paragraph that did not come back said as sent is known from it: see
    #: `merge.plan_import`.
    same_text: dict[str, str] = field(default_factory=dict)


def _followed(
    recorded: dict[str, str],
    now: dict[str, str],
    printed: list[list[str]],
    trusted: frozenset[str],
) -> dict[str, str]:
    """Recorded identifiers not `trusted`, each mapped to the identifier of the paragraph
    standing now among what it stood among at the build, where that is certain.

    Identifiers are positional, so a paragraph added to the source since the build, or one
    removed, moves every identifier below it by a block: each then names its neighbour, and
    every co-author edit below it had to be carried over by hand. What `import` asks beside
    a paragraph - a heading run into it, a paragraph joined to it - it asks of the source as
    it is now, so a paragraph is followed only where that is what the co-author had: its own
    record, which holds its text, the block before it and the blocks without an identifier
    around it up to the paragraphs on either side (`_beside_of`); and the text of those two
    paragraphs, before and after it in the document as the build prints it. The record holds
    nothing of the paragraphs beside, and with one added directly after it since the build,
    a join made in Word was weighed against text the co-author never had. #84 looked past
    each kind of block added beside a paragraph instead, and each of three rounds of review
    found another; a heading written straight above the paragraph, outside its text hash,
    was the fourth. That whole window must be found once in its file, then and now, or an
    edit could land in a look-alike. So the paragraph directly beside what the author added,
    removed or changed is not followed, nor any in a document whose record holds no blocks
    beside its paragraphs, as releases before #93 wrote it.

    And only where the paragraphs compared keep their order. Followed to where the author
    moved it, a paragraph comes back from Word in its old place, which `import` reads as the
    co-author moving it back, and `--apply` would undo the author's move.
    """

    def windows(record: dict[str, str], documents: list[list[str]]) -> dict[str, tuple]:
        found = {}
        for names in documents:
            for at, name in enumerate(names):
                before = record[names[at - 1]].partition(".")[0] if at else None
                after = record[names[at + 1]].partition(".")[0] if at + 1 < len(names) else None
                found[name] = (_slug_of(name), record[name], before, after)
        return found

    then, here = windows(recorded, [list(recorded)]), windows(now, printed)
    once_then, once_now = Counter(then.values()), Counter(here.values())
    standing = {window: name for name, window in here.items()}
    followed = {
        old: standing[window]
        for old, window in then.items()
        if old not in trusted
        and once_then[window] == 1
        and once_now[window] == 1
        and standing[window] not in trusted
    }

    def orders(pairs: dict[str, str]) -> tuple[list[str], list[str]]:
        compared = {name: name for name in trusted} | pairs
        kept = set(compared.values())
        return (
            [compared[name] for name in recorded if name in compared],
            [name for names in printed for name in names if name in kept],
        )

    sent, shown = orders(followed)
    if sent != shown:
        matcher = difflib.SequenceMatcher(a=sent, b=shown, autojunk=False)
        kept = {sent[m.a + k] for m in matcher.get_matching_blocks() for k in range(m.size)}
        followed = {old: new for old, new in followed.items() if new in kept}
        sent, shown = orders(followed)
    return followed if sent == shown else {}


def named_now(followed: dict[str, str]):
    """How `import` reads an identifier a returned document carries: a followed one as the
    identifier naming its paragraph now (`Numbering.followed`), and one carried for another
    paragraph, which a followed paragraph has now, under a name no paragraph has."""
    taken = set(followed.values())

    def named(name: str) -> str:
        if name in followed:
            return followed[name]
        return f"{name}{AS_SENT}" if name in taken else name

    return named


#: What `named_now` puts after an identifier that a followed paragraph has now. A bookmark
#: name holds no `#`, so no paragraph has the name it makes.
AS_SENT = "#as-sent"


def _same_text(recorded: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """For each recorded identifier, one naming a paragraph whose text now hashes as its did
    at the build: its own where it still does, or any other. Text alone decides, since it is
    the words that are asked about, not the place."""
    holding: dict[str, str] = {}
    for name, value in now.items():
        holding.setdefault(value.partition(".")[0], name)
    found = {}
    for name, value in recorded.items():
        text = value.partition(".")[0]
        if name in now and now[name].partition(".")[0] == text:
            found[name] = name
        elif text in holding:
            found[name] = holding[text]
    return found


def _trusted(recorded: dict[str, str], now: dict[str, str]) -> frozenset[str]:
    """The identifiers whose paragraph reads now as it read at the build.

    Its text must be the same. So must the block before it, unless its text is found once
    in its file both then and now: a paragraph reading like another could be that other.
    Asked of every paragraph, it would refuse one whenever the paragraph above it changed.
    """

    def counted(record: dict[str, str]) -> Counter:
        return Counter((_slug_of(name), value.partition(".")[0]) for name, value in record.items())

    then, since = counted(recorded), counted(now)
    trusted = set()
    for name, value in now.items():
        was = recorded.get(name)
        if was is None:
            continue
        ours, before = value.split(".")[:2]
        ours_then, before_then = was.split(".")[:2]
        once = then[(_slug_of(name), ours)] == 1 and since[(_slug_of(name), ours)] == 1
        if ours == ours_then and (before == before_then or once):
            trusted.add(name)
    return frozenset(trusted)


def _beside_changed(
    recorded: dict[str, str], now: dict[str, str], trusted: frozenset[str]
) -> frozenset[str]:
    """Those of `trusted` with other blocks without an identifier around them than at the
    build (`Numbering.beside_changed`), of a document that records them."""
    changed = set()
    for name in trusted:
        then = recorded[name].split(".")
        if len(then) == 3 and then[2] != now[name].split(".")[2]:
            changed.add(name)
    return frozenset(changed)


def numbering(project, document: Path, *, stale: bool) -> Numbering:
    """Which identifiers `document` still names its paragraphs by. `stale` says it was
    built from other inputs than are on disk.

    A document that records its paragraphs is read paragraph by paragraph: an identifier
    whose paragraph on disk no longer reads as it did at the build, because the source
    changed there or a release numbers paragraphs by other rules, is left out, and nothing
    is merged into it, unless its paragraph is followed to where it stands now
    (`_followed`). One that records nothing was built before paragraphs were recorded; it is
    refused whole where its numbering cannot be vouched for.
    """
    known = tagged_paragraphs(project)
    recorded = paragraphs_of(document)
    if recorded is not None:
        return numbering_of_record(project, recorded)
    # Whether the old rules and these number its files alike can only be asked of the text
    # it was built from, and a stale document was built from other text.
    if stale:
        return Numbering(
            refusal="records nothing of the paragraphs it was built from, and was built from "
            "other inputs than are on disk (the manuscript, its results, the ledger or the "
            "bibliography), so there is no checking that its paragraphs are numbered as they "
            "are now"
        )
    # Only the files it carries: an identifier names its file, so a supplement read
    # differently now says nothing about the main text's document. The document's
    # paragraphs are read only here, where the answer depends on them.
    changed = renumbered(project)
    carried = (
        sorted({changed[s] for s in map(_slug_of, paragraph_order(document)) if s in changed})
        if changed
        else []
    )
    if carried:
        return Numbering(
            refusal=f"records nothing of the paragraphs it was built from, and the front "
            f"matter of {', '.join(carried)} is taken to end in a different place now than "
            f"when that was not recorded, so the version that built it may have numbered its "
            f"paragraphs differently"
        )
    unsure = frozenset(name for name, (_p, text, _s) in known.items() if _LONE.fullmatch(text))
    return Numbering(trusted=frozenset(known) - unsure, unsure=unsure)


def numbering_of_record(project, recorded: dict[str, str]) -> Numbering:
    """Which identifiers a record of paragraphs, `{identifier: <text>.<before>.<around>}` as a
    build writes it (`paragraph_record`), still names its paragraphs by: those whose paragraph
    reads now as it did, and those followed to where it stands now. A document's record, read
    from its properties (`numbering`), or a checker page's, sent back with a co-author's notes
    (`checking/notes.py`)."""
    now = paragraph_record(project)
    trusted = _trusted(recorded, now)
    printed = [names for names, _runs in _printed(_sources(project))]
    return Numbering(
        trusted=trusted,
        recorded=True,
        sent=tuple(recorded),
        beside_changed=_beside_changed(recorded, now, trusted),
        followed=_followed(recorded, now, printed, trusted),
        same_text=_same_text(recorded, now),
    )


def numbering_refusal(name: str, problem: str) -> str:
    """The refusal `import` and `respond --open` print for `Numbering.refusal`."""
    return (
        f"{name} {problem}. An edit or comment in it could land in a paragraph other than "
        f"the one it was made in.\n"
        f"  Rebuild, send the new document, and carry over by hand anything already written "
        f"in this one. --force does not change this: the import shows what an edit becomes, "
        f"not which paragraph it replaces, so there is no hunk to check."
    )


def marked_blocks(raw: str) -> list[tuple[int, str, int]]:
    """Every block of one source file that `tag` gives an identifier: its place in the
    split, its text, and where that text starts in `raw`.

    Read by `_walk`, as `tagged_paragraphs` reads every file, so that `import` reads the file
    as it would write it the same way, to refuse a change after which the next build would
    not find a paragraph again.
    """
    return [
        (int(name.rsplit("-", 1)[1]), text, start)
        for name, text, start, _before in _walk(raw, "")
    ]


def read_blocks(document: Path, fields=None):
    """The body of a document as a reader sees it; see `docxtext.blocks`, and for `fields`,
    `recorded_citations`."""
    from manuscript_guard.build.code_links import made_by_the_build
    from manuscript_guard.docxtext import DocumentUnreadable, blocks

    try:
        read = blocks(document, fields=fields)
    except DocumentUnreadable as exc:
        raise RoundTripError(f"{document.name} is not a readable .docx: {exc}") from exc
    # A display's link to its script is the build's, written after the table or the figure
    # where `code_links` is on, and no edit of the author's (`build/code_links.py`).
    return [block for block in read if not made_by_the_build(block)]


def paragraph_order(document: Path) -> list[str]:
    """The identifiers a returned document carries, in the order they now appear.

    Read from the XML because pandoc discards bookmarks on the way back to markdown. This is
    what makes a move visible: the same identifier, in a different place.
    """
    return [name for block in read_blocks(document) for name in block.names]


def moves(before: list[str], after: list[str]) -> list[tuple[str, int, int]]:
    """Paragraphs that came back in a different position, as (id, was, now).

    Only a reordering is reported. A move needs no content from Word at all — the text is
    already on disk — so applying one cannot lose a binding, which is why it is safe for
    exactly the paragraphs the content merge has to refuse.
    """
    shared = [name for name in after if name in set(before)]
    original = [name for name in before if name in set(after)]
    if shared == original:
        return []

    # Only the paragraphs outside the stable backbone. Comparing positions directly said
    # that moving one paragraph moved fifteen, because everything after it shifted by one -
    # true, and useless to a reader trying to see what their co-author did.
    matcher = difflib.SequenceMatcher(a=original, b=shared, autojunk=False)
    settled: set[str] = set()
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag == "equal":
            settled.update(original[i1:i2])
    return [
        (name, original.index(name), shared.index(name))
        for name in shared
        if name not in settled
    ]


#: A binding or a citation: the parts of a paragraph the author does not own. Citations
#: are read in the forms pandoc reads - `[see @key, p. 4]` with its prefix and locator,
#: `[@key, p. 3 [emphasis added]]` with brackets inside it, and a narrative `@key`, with
#: its locator in `@key [p. 33]` - because only `[@key]` was protected at first, and a
#: rewording of a paragraph citing `@smith2020` merged it back as the text "Smith (2020)".
_BINDING = re.compile(r"\{\{[^}]*\}\}")
#: A key as pandoc reads one: a letter of any alphabet, a digit or an underscore, then
#: word characters, each mark of punctuation between them single, or anything but a space
#: in braces - `@2019who`, `@Élodie2020`, `@{10.1000/xyz}`. Starting it at an ASCII letter
#: left those in the prose, and `@key::a` is the key `key` to pandoc. A `:` or `/` before a
#: `/` continues it too, as in a URL: `@key//` is the key `key/`.
_KEY = r"-?@(?:\{[^{}\s]+\}|\w(?:\w|[:.#$%&+?<>~/-](?=\w)|[:/](?=/))*)"
#: A key at a bracket group's own level makes the group a citation. A narrative key ends on
#: a word character, so a full stop after it stays prose; an email address is no key, and
#: nor is `\@admin`, which is how a co-author's typed `@` is written back. Pandoc reads no
#: key straight after a full stop either: `cohort.@key`, a space deleted in Word, printed
#: the key. Nor straight after a dash, which would make `-@key` of it.
_OWN_KEY = re.compile(rf"(?<![\w@\\.]){_KEY}")
_NARRATIVE = re.compile(rf"(?<![\w`\[@\\.-]){_KEY}")
#: Whatever the patterns above miss, a key left in the prose: the paragraph is refused
#: rather than merged, since Word's text holds the citation's rendering and not the key.
_LOOSE_KEY = re.compile(r"(?<![\w`@\\.])@[\w{]")


def _bracket_groups(text: str) -> list[tuple[int, int]]:
    """Balanced bracket groups as (start, end), escaped brackets skipped."""
    groups: list[tuple[int, int]] = []
    open_: list[int] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "[":
            open_.append(index)
        elif char == "]" and open_:
            groups.append((open_.pop(), index + 1))
        index += 1
    return sorted(groups)


#: What may stand between a narrative key and the bracket after it, for pandoc to read the
#: two as one citation: nothing, spaces, and a line break in a hard-wrapped source.
_LOCATOR = re.compile(r"[ \t]*(?:\n[ \t]*)?\[")
#: What makes a bracket group a link or a span rather than a citation or a locator.
_LINKED = re.compile(r"\(|\{(?!\{)")


def _protected_spans(
    text: str, literal: Sequence[tuple[int, int]] = ()
) -> list[tuple[int, int]]:
    """Where the bindings and citations of a source paragraph are, in order.

    A bracketed citation is a balanced bracket group with a key at its own level, not only
    inside a nested group: "[see [@key]]" cites through its inner group, and
    "[@key, p. 3 [emphasis added]]" is one citation. Found by balance, because a pattern
    either stopped at the first inner bracket - and protected nothing - or started at the
    first `[` of the paragraph, and made the prose "[low, high) were rescaled as in" part of
    a citation. A narrative key takes the bracket group after it, as pandoc does: `@key
    [p. 33]` is a key and its locator, and `@a [see @b]` is one citation. A group followed
    by `(` or `{` is a link or a span, and neither.

    A citation is one token with any binding inside it, `[@key, table {{results.t}}]`:
    found as a binding first, it dropped the citation, which then stayed in the prose. None
    is read in code or an autolink, `literal`, where pandoc reads none either.
    """
    groups = _bracket_groups(text)

    def within(at: int, spans: Sequence[tuple[int, int]]) -> bool:
        return any(s <= at < e for s, e in spans)

    groups = [(s, e) for s, e in groups if not _LINKED.match(text, e)]
    cites: list[tuple[int, int]] = []
    for start, end in groups:  # in order of start, so a group comes before those inside it
        if within(start, cites) or within(start, literal):
            continue
        inner = [(s, e) for s, e in groups if start < s and e < end]
        own = list(text[start + 1 : end - 1])
        for s, e in inner:
            own[s - start - 1 : e - start - 1] = " " * (e - s)
        if _OWN_KEY.search("".join(own)):
            cites.append((start, end))
    for match in _NARRATIVE.finditer(text):
        start, end = match.span()
        if within(start, cites) or within(start, literal):
            continue
        locator = _LOCATOR.match(text, end)
        group = locator and next((g for g in groups if g[0] == locator.end() - 1), None)
        if group:
            cites = [(s, e) for s, e in cites if not (group[0] <= s and e <= group[1])]
            end = group[1]
        cites.append((start, end))
    bindings = [
        m.span()
        for m in _BINDING.finditer(text)
        if not within(m.start(), cites) and not _ANCHOR.fullmatch(m.group())
    ]
    return sorted(cites + bindings)


#: A Methods anchor, `{{method.ci}}`. It prints nothing, so it is no token of the paragraph:
#: a token is placed back by the words Word shows for it, and an anchor shows none. One that
#: ends its paragraph is set aside before the paragraph is aligned and put back after it
#: (`anchors_apart`); an edit to a paragraph with one anywhere else is refused.
_ANCHOR = re.compile(r"\{\{\s*method\.[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*\s*\}\}")
_ENDING_ANCHORS = re.compile(rf"(?:\s*{_ANCHOR.pattern})+\s*\Z")


def anchors_apart(paragraph: str) -> tuple[str, str] | None:
    """The paragraph without the anchors that end it, and those anchors as written, with the
    spaces around them; None when an anchor stands anywhere else in it.

    Only an anchor the build reads counts: one in a comment is not an anchor, and is prose
    like the rest of the comment.
    """
    anchors = [found for found in parse(paragraph)[0] if found.is_anchor]
    if not anchors:
        return paragraph, ""
    ending = _ENDING_ANCHORS.search(paragraph)
    if ending is None or anchors[0].start < ending.start():
        return None
    return paragraph[: ending.start()], paragraph[ending.start() :]


def paragraph_text(document: Path) -> dict[str, str]:
    """The text of every identified paragraph, keyed by its identifier.

    Read from the XML rather than through pandoc, because pandoc discards the bookmarks and
    the bookmark is the identity. The cost is inline formatting: `<w:t>` runs concatenate to
    plain text, so a merged segment loses its bold. `realign` limits that to the segments
    that actually changed.
    """
    return {
        block.names[0]: block.text
        for block in read_blocks(document)
        if block.names and not block.table
    }


#: Inline Markdown that does not reach Word as its own text, by kind: what a refusal calls
#: it, its pattern, and the group Word's paragraph shows of it (None: nothing at all). An
#: empty name is something a merge can bring back, because `_escaped` writes Word's text
#: into the source so that it reads as it did in Word.
#:
#: Only bindings and citations used to be told apart from prose, and everything else was
#: taken to read in Word as it did in the source. A comment, a footnote and raw TeX read as
#: nothing there, a link as its words without the address, `10^9^/L` as "109/L". A rewording
#: rebuilt from Word's text deleted them, or printed 109, and nothing was reported.
_INLINE: dict[str, tuple[str, str, str | None]] = {
    # A hard line break reaches Word's text as a space, and nothing in it says there was one.
    "break": ("a line break", r"(?:\\|[ ]{2,})(?P<break_text>\n)", "break_text"),
    # Pandoc's no-break space, which Word's text carries as the character; see `_shows`. The
    # character itself, and every other space but layout, is text and needs no kind.
    "nbsp": ("", r"\\ ", None),
    "escape": ("", r"\\(?P<escape_text>[!-/:-@\[-`{-~])", "escape_text"),
    "raw": ("a raw inline", r"(?P<raw_ticks>`+).+?(?<!`)(?P=raw_ticks)\{=[^}]*\}", None),
    "coded": (
        "code with attributes",
        r"(?P<coded_ticks>`+)(?P<coded_text>.+?)(?<!`)(?P=coded_ticks)\{(?!\{)[^}]*\}",
        "coded_text",
    ),
    "code": ("", r"(?P<code_ticks>`+)(?P<code_text>.+?)(?<!`)(?P=code_ticks)(?!`)", "code_text"),
    # Shown decoded; see `_shows`. After code, where `&amp;` is printed as it is written.
    "entity": ("", r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);", None),
    "comment": ("an HTML comment", r"<!--.*?-->", None),
    # Two levels of brackets inside, which covers a citation with a locator in a footnote.
    "note": ("a footnote", r"\^\[(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])*\]", None),
    "note_ref": ("a footnote", r"\[\^[^\]\s]+\]", None),
    "image": ("an image", r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])", None),
    "link": ("a link", r"\[(?P<link_text>[^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", "link_text"),
    "span": ("a span with attributes", r"\[(?P<span_text>[^\]]*)\]\{(?!\{)[^}]*\}", "span_text"),
    "autolink": (
        "a link",
        r"<(?P<autolink_text>[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]+|[^\s<>@]+@[^\s<>@]+)>",
        "autolink_text",
    ),
    # Pandoc's rule for a dollar: no space inside either end, no digit after the closing one.
    # So "US$ 5" and "$5 and $10" are prose. `_read` fills each binding in with digits before
    # scanning, so `US$5–US${{results.hi}}` is read as pandoc will read it; `{{` is refused
    # here too for `segments`, which scans the paragraph before any binding is filled in.
    "math": (
        "an equation",
        r"\$\$.+?\$\$|(?<![\\$])\$(?=\S)[^$]*?(?<=\S)\$(?!\d|\{\{)",
        None,
    ),
    "tex": ("raw TeX", r"\\[A-Za-z]+\*?(?:\[[^\]]*\])*(?:\{[^{}]*\})*", None),
    # A tag only if its attributes are attributes: pandoc prints `<LOD ... LOD/2 and >` as
    # the text it is.
    "html": (
        "inline HTML",
        r"</?[A-Za-z][A-Za-z0-9-]*"
        r"(?:\s+[A-Za-z_:][\w:.-]*(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?)*\s*/?>",
        None,
    ),
    "struck": ("struck-through text", r"~~(?P<struck_text>.+?)~~", "struck_text"),
    "sup": ("a superscript", r"\^(?P<sup_text>(?:[^\s^\\]|\\.)+)\^", "sup_text"),
    "sub": ("a subscript", r"~(?P<sub_text>(?:[^\s~\\]|\\.)+)~", "sub_text"),
}

#: One pass, the first alternative winning at each position: a citation inside a footnote
#: belongs to the footnote, and a comment inside backticks is code.
_SCAN = re.compile(
    "|".join(f"(?P<{kind}>{pattern})" for kind, (_name, pattern, _shows) in _INLINE.items()),
    re.DOTALL,
)

#: What renders nothing into the paragraph, so a binding or a citation inside it is not one
#: of the paragraph's own tokens: it is printed in a footnote, or dropped with the comment.
_OPAQUE = frozenset({"raw", "comment", "note", "note_ref", "image", "math", "tex", "html"})

#: Where pandoc reads no citation, though a binding inside is filled in all the same.
_LITERAL = frozenset({"code", "coded", "autolink"})

#: Kinds whose shown text is itself Markdown, so emphasis inside it is read as emphasis.
_MARKDOWN_INSIDE = frozenset({"link", "span", "struck", "sup", "sub"})

#: Emphasis, strong before single so `***x***` and `*a **b** c*` pair up as pandoc pairs
#: them: no space just inside a delimiter, and an underscore inside a word is a letter.
_EMPHASIS = (
    (2, re.compile(r"\*\*(?=[^\s*]).*?(?<=[^\s*])\*\*", re.DOTALL)),
    (2, re.compile(r"(?<![^\W_])__(?=[^\s_]).*?(?<=[^\s_])__(?![^\W_])", re.DOTALL)),
    (1, re.compile(r"\*(?=[^\s*]).*?(?<=[^\s*])\*", re.DOTALL)),
    (1, re.compile(r"(?<![^\W_])_(?=[^\s_]).*?(?<=[^\s_])_(?![^\W_])", re.DOTALL)),
)

#: Emphasis or code wrapped around a binding is split between the prose on either side of
#: it. Rebuilding one side from Word's text dropped its delimiter and kept the other, and
#: `**ratio {{results.x}} was**` merged as `**ratio {{results.x}} was`: literal asterisks in
#: the document, where the author had bold.
_HALF_SPAN = "one end of an emphasis or code span"

#: Code keeps literal what pandoc typesets in prose: dashes, an ellipsis, quotes. Rebuilt
#: from Word's text, code is prose, and `--offline` printed as "–offline", `<!--` as "<!–"
#: and `"exact"` with curly quotes. Escaping them would print Word's text as it is, and
#: would print a `--` a co-author typed as `--` too, where pandoc makes it the dash they
#: meant; so an edited stretch holding such code is refused instead.
_TYPESET_IN_CODE = "code with `--`, `...` or a quote in it"
_TYPESETS = re.compile(r"--|\.\.\.|['\"]")


def _uncarried(names: Sequence[str], edited: str) -> tuple[str, ...]:
    """What an edited stretch held that Word's text cannot carry back, as `edited` came back.

    Code pandoc would typeset counts only while Word's text still holds something to
    typeset: an edit that deleted the code was refused, naming code Word no longer showed.
    """
    return tuple(
        name for name in names if name != _TYPESET_IN_CODE or _TYPESETS.search(edited)
    )

#: Every space but layout, as a character that is neither a space nor a letter, for pairing
#: emphasis. Pandoc reads a no-break space as text, so a `*` with one just inside it still
#: opens or closes italics; `_EMPHASIS` reads `\s`, took it for a space, and the paragraph
#: was refused as unaligned.
_TEXT_SPACES = str.maketrans(
    {chr(code): "." for code in range(0x80, 0x3001) if chr(code).isspace()}
)


def _shows(match: re.Match[str]) -> str:
    """What Word's paragraph shows of one construct `_SCAN` found."""
    kind = match.lastgroup or ""
    if kind == "entity":
        return html.unescape(match.group(0))
    if kind == "nbsp":
        return "\u00a0"
    group = _INLINE[kind][2]
    return match.group(group) if group else ""


def _named(match: re.Match[str]) -> str:
    """What a refusal calls it; empty for what a merge brings back."""
    return _INLINE[match.lastgroup or ""][0]


@dataclass(frozen=True)
class _Token:
    """One binding or citation found in a paragraph, answering as a regex match would."""

    at: int
    to: int
    text: str

    def start(self) -> int:
        return self.at

    def end(self) -> int:
        return self.to

    def span(self) -> tuple[int, int]:
        return (self.at, self.to)

    def group(self, _index: int = 0) -> str:
        return self.text


def _tokens(paragraph: str) -> list[_Token]:
    """The paragraph's own bindings and citations: not those inside a footnote or comment,
    and no citation in code, an autolink or a link's address."""
    scanned = list(_SCAN.finditer(paragraph))
    opaque = [m.span() for m in scanned if m.lastgroup in _OPAQUE]
    literal = [m.span() for m in scanned if m.lastgroup in _LITERAL]
    # A link's address: `(https://mastodon.social/@someone)` holds no citation.
    literal += [
        (m.end("link_text") + 1, m.end())
        for m in scanned
        if m.lastgroup == "link" and paragraph.startswith("(", m.end("link_text") + 1)
    ]
    return [
        _Token(a, b, paragraph[a:b])
        for a, b in _protected_spans(paragraph, literal)
        if not any(start <= a < end for start, end in opaque)
    ]


def segments(paragraph: str) -> tuple[list[str], list[str]]:
    """Split a source paragraph into its prose and the parts the author does not own.

    Returns `(prose, protected)` with `len(prose) == len(protected) + 1`, so the paragraph is
    `prose[0] + protected[0] + prose[1] + ...`. A binding or a citation inside a footnote or a
    comment stays in the prose, with the markup it belongs to.
    """
    tokens = _tokens(paragraph)
    edges = [0] + [edge for m in tokens for edge in m.span()] + [len(paragraph)]
    prose = [paragraph[a:b] for a, b in zip(edges[::2], edges[1::2], strict=True)]
    return prose, [m.group(0) for m in tokens]


def _unchanged(was: str, now: str) -> bool:
    """Whether a stretch came back as it was rendered, spaces kept at the ends.

    Both are Word's text, and Word changes no character nobody typed, so every difference is
    an edit. Quotes were compared as quotes at first, and a co-author turning ‘em the right
    way round left a stretch that read as untouched: the correction was dropped, and import
    said nothing had come back. What is written keeps Word's own quotes too: straightening
    them for pandoc to curl again turned „ein Signal“ into “ein Signal”.
    """
    return _spaced(was) == _spaced(now)


#: A straight single quote where pandoc reads it as opening a quotation, and one where it
#: reads it as closing one. Between two letters, as in "they're", it is neither. At the end
#: of a stretch a token follows it, so a quote there opens: `'{{results.x}} to one'`.
_OPENS = re.compile(r"'(?!\s)")
_CLOSES = re.compile(r"'(?!\w)")
#: Word's closing quote, where pandoc would read a straight one there as closing.
_WORD_CLOSES = re.compile("\u2019(?!\\w)")


def _left_open(stretch: str, first: bool, was_open: bool) -> bool:
    """Whether a straight single quote of the source is still open after this stretch.

    Pandoc pairs a straight opening quote with a straight closing one, across a number or a
    citation if need be. A stretch after a token starts beside it, so a quote at its very
    start is not opening one.
    """
    is_open = was_open
    for match in re.finditer(r"(?<!\\)'", stretch):
        at = match.start()
        after_space = at == 0 and first or at > 0 and not stretch[at - 1].isalnum()
        if after_space and _OPENS.match(stretch, at):
            is_open = True
        elif is_open and _CLOSES.match(stretch, at):
            is_open = False
    return is_open


def _spaced(text: str) -> str:
    """Runs of layout whitespace as one space, kept at the ends: a stretch retyped from
    `3.84%` to `3.84 %` differs only there, and stripping it made the edit disappear. A
    no-break space is kept, as Word's text keeps it; see `docxtext.spaced`."""
    return spaced(text)


def _emphasis(text: str) -> list[tuple[int, int, int]]:
    """Emphasis spans in `text`, as (start, end, delimiter width)."""
    work = text
    found: list[tuple[int, int, int]] = []
    for width, pattern in _EMPHASIS:
        while spans := [m.span() for m in pattern.finditer(work)]:
            for start, end in spans:
                # Marked, not removed: offsets stay put, and a marked delimiter still reads
                # as something that is not a space, so `***x***` pairs its outer asterisks.
                inside = work[start + width : end - width]
                work = work[:start] + "\x01" * width + inside + "\x01" * width + work[end:]
                found.append((start, end, width))
    return found


@dataclass(frozen=True)
class _Reading:
    """A source paragraph read the way Word shows it, stretch by stretch.

    The paragraph is read whole, with each binding filled in by digits, because what a
    stretch is depends on its neighbours: `*{{results.x}}*` is emphasis around a number and
    `US$5–US${{results.hi}}` is a price, and neither is either when a stretch is read alone.
    """

    prose: list[str]
    protected: list[str]
    #: What Word shows of each stretch of prose, spaces normalised.
    shown: list[str]
    #: What each stretch holds that Word's text cannot carry back, named for the author.
    lost: list[tuple[str, ...]]
    #: The whole paragraph as Word shows it, with each token as the rendering given for it.
    whole: str
    #: Where each stretch of prose is in the paragraph, as (start, end).
    ranges: tuple[tuple[int, int], ...] = ()
    #: What each character of the paragraph puts into Word's text, layout spaces as typed:
    #: what `rewording` lines a stretch up with what the build printed of it by.
    shows: tuple[str, ...] = ()
    #: The markup in the paragraph that Word's text holds none of, as (start, end, inner
    #: start, inner end, formatting): emphasis with the text inside its delimiters, and each
    #: construct `_SCAN` finds, with no inside (-1) - words are not written into one. The
    #: last says it is emphasis or code, which a reworded stretch written plain loses.
    marks: tuple[tuple[int, int, int, int, bool], ...] = ()


def _read(paragraph: str, renderings: Sequence[str] = ()) -> _Reading:
    tokens = _tokens(paragraph)
    filled = list(paragraph)
    for m in tokens:
        filled[m.start() : m.end()] = "0" * (m.end() - m.start())
    filled_text = "".join(filled)

    shows = list(paragraph)  # what each character of the source puts into Word's text
    plain = list(filled_text)  # where emphasis is read: constructs set aside, as digits
    marks: list[tuple[int, int, str]] = []
    quiet: list[tuple[int, int]] = []  # where an `@` is not a key: code, a footnote, ...
    spans: list[tuple[int, int, int, int, bool]] = []
    for m in _SCAN.finditer(filled_text):
        kind = m.lastgroup or ""
        start, end = m.span()
        spans.append((start, end, -1, -1, kind in ("code", "coded")))
        if kind in _OPAQUE | _LITERAL:
            quiet.append((start, end))
        group = _INLINE[kind][2]
        inner = m.span(group) if group else (start, start)
        shows[start:end] = [""] * (end - start)
        if kind in ("entity", "nbsp"):
            shows[start] = _shows(m)
        elif group:
            shows[inner[0] : inner[1]] = list(paragraph[inner[0] : inner[1]])
        keep = inner if kind in _MARKDOWN_INSIDE else (start, start)
        plain[start:end] = [
            filled_text[p] if keep[0] <= p < keep[1] else "0" for p in range(start, end)
        ]
        if name := _named(m):
            marks.append((start, end, name))
        elif kind in ("code", "coded") and any(start < t.start() < end for t in tokens):
            ticks = len(m.group(f"{kind}_ticks"))
            closing = m.end(f"{kind}_text")
            marks += [(start, start + ticks, _HALF_SPAN), (closing, closing + ticks, _HALF_SPAN)]
        elif kind == "code" and _TYPESETS.search(m.group("code_text")):
            marks.append((start, end, _TYPESET_IN_CODE))

    # A key the token patterns missed: Word's text holds its rendering, not the key.
    marks += [
        (m.start(), m.end(), "a citation")
        for m in _LOOSE_KEY.finditer(paragraph)
        if not any(s <= m.start() < e for s, e in quiet)
    ]

    for start, end, width in _emphasis("".join(plain).translate(_TEXT_SPACES)):
        spans.append((start, end, start + width, end - width, True))
        shows[start : start + width] = [""] * width
        shows[end - width : end] = [""] * width
        if any(start < t.start() < end for t in tokens):
            marks += [(start, start + width, _HALF_SPAN), (end - width, end, _HALF_SPAN)]

    for index, m in enumerate(tokens):
        shows[m.start() : m.end()] = [""] * (m.end() - m.start())
        if index < len(renderings):
            shows[m.start()] = renderings[index]

    edges = [0] + [edge for m in tokens for edge in m.span()] + [len(paragraph)]
    ranges = list(zip(edges[::2], edges[1::2], strict=True))
    return _Reading(
        prose=[paragraph[a:b] for a, b in ranges],
        protected=[m.group(0) for m in tokens],
        shown=[_spaced("".join(shows[a:b])) for a, b in ranges],
        lost=[
            tuple(dict.fromkeys(name for start, end, name in marks if start < b and end > a))
            for a, b in ranges
        ],
        whole=_spaced("".join(shows)).strip(),
        ranges=tuple(ranges),
        shows=tuple(shows),
        marks=tuple(spans),
    )


#: A paragraph that opens like a block by its first character: a heading, a block quote, a
#: line block, a bullet - a `-` or `+` alone is one too. A numbered list, a caption and a
#: definition are judged by `_opened`, with the tagger's own reading of them.
_OPENER = re.compile(r"(?P<mark>[#>|])|(?P<bullet>[-+])(?=\s|$)")


def _opened(text: str, whole: bool = True) -> str:
    """Word's text escaped where it would open a paragraph as something else. `whole` says
    the text is the paragraph's last stretch, with no token after it to make it more.

    The writer used to keep its own short list of openers, and the tagger read blocks by
    pandoc's rules: `B) the ratio was...` merged as typed, pandoc made a list of it at the
    next build, `tag` gave it no identifier, and its next edit in Word was dropped with
    nothing reported. So a numbered list is judged here by the same `_enumerates` that
    `tag` asks, which knows "E. coli" is a sentence and "IV. The" is not, and a caption by
    the same `_CAPTION`, which takes any opening colon for one: beside a table or under a
    paragraph a bare `:` makes a caption or a definition. What they would read as a block
    gets one backslash, and pandoc prints it as typed. A paragraph that is nothing but a
    rule, `---` or `===`, has every dash and equals sign escaped: with the first alone,
    `\\---` printed a hyphen and an en dash. A stretch with a token after it is no rule.
    Only one of these applies, the first that does, so a rule that opens with `|` or a
    colon is escaped there alone: `|---|` prints as `|—|` and `:---:` as `:—:`, pandoc's
    usual typesetting of the dashes.
    """
    if block := _OPENER.match(text):
        at = next(block.start(g) for g in ("mark", "bullet") if block.group(g))
        return text[:at] + "\\" + text[at:]
    # Judged as it may end up: `_respaced` turns pandoc's no-break space after an
    # abbreviation into a plain one after this, and "p." then "4" opens a list.
    first = text.split("\n", 1)[0].replace(_NBSP, " ")
    if (found := _ENUMERATOR.match(first)) and _enumerates(first):
        at = found.start("open") if found.group("open") else found.start("delim")
        return text[:at] + "\\" + text[at:]
    if found := _CAPTION.match(first):
        return text[: found.end() - 1] + "\\" + text[found.end() - 1 :]
    if whole and _RULE.fullmatch(first):
        line = text.split("\n", 1)[0]
        return re.sub(r"[-=]", lambda m: "\\" + m.group(0), line) + text[len(line) :]
    return text

#: A `<` pandoc can start a tag with: one before a letter of any script, or before the `/`,
#: `!` or `?` of a closing tag, a comment or a processing instruction. `<1b`, `< b` and `<_b`
#: print as typed; `<µg` opened a tag when only an ASCII letter was looked for. `[^\W\d_]`
#: also takes a numeral that is not a digit, `²` or `½`, on which pandoc opens nothing; that
#: costs a backslash, not a word.
_TAG_OPEN = r"<(?=[^\W\d_]|[/!?])"
_TAG_OPENS = re.compile(_TAG_OPEN)

#: Inside a tag, pandoc's whitespace is ASCII's. A no-break space Word's text holds is part of
#: an attribute's value: `dose=5 mg\>1`, with one in "5 mg", closed the tag when Python's `\s`
#: was taken for pandoc's. Pandoc's own after "e.g." is written back as a plain space, which
#: ends the value; it is read here as it came back, which only errs safe.
_TAG_SPACE = "[ \t\n\r\f]"
#: An attribute's value about to begin: an `=` and nothing after it but spaces.
_VALUE = re.compile(rf"={_TAG_SPACE}*\Z")
#: An unquoted attribute value running up to a `>`: an `=`, any spaces, then no space. Inside
#: a tag pandoc takes a backslash there for part of the value, so `=\>` and `HR=2.1\>1`
#: closed the tag the backslash was meant to keep shut.
_UNQUOTED = re.compile(rf"={_TAG_SPACE}*[^ \t\n\r\f]*\Z")
#: What a would-be tag can be closed or carried on by.
_TAG_PUNCTUATION = re.compile("[>'\"]")
#: A `<` Word typed, set aside where it is escaped and so opens nothing; see `_opens_value`.
_SET_ASIDE = "\x00"


def _opens_value(shown_before: str, bare_before: str | None, text: str, at: int) -> bool:
    """Whether a straight quote at `at` in Word's `text` would open a quoted attribute
    value: straight after an `=`, once a `<` of the source's or a value's stands before it.

    `bare_before` is `shown_before` with each `<` Word typed set aside, or None to count
    every `<` in `shown_before`; those in `text` are Word's and set aside either way. Word's
    own is escaped and opens nothing, and a quote escaped for it printed
    straight where pandoc had curled it, `family='binomial'` coming back as `'binomial’`. A
    kept stretch is read as Word shows it, so a `<` the source escaped counts too: that
    costs a straight quote, never a word.
    """
    where = len(shown_before) + at
    before = shown_before if bare_before is None else bare_before
    bare = _TAG_OPENS.search(before + text.replace("<", _SET_ASIDE))
    if bare is None or bare.start() >= where:
        return False
    return _VALUE.search(shown_before + text, 0, where) is not None


def _closers(shown_before: str, text: str, bare_before: str | None = None) -> list[str]:
    """How to write each `>`, `'` and `"` of Word's `text`, read after `shown_before`.

    A `>` is bare where no `<` that can open a tag stands before it. After one it is `\\>`,
    or `&gt;` at the end of an unquoted attribute value, where a backslash would be read as
    part of the value: an entity closes no tag anywhere, but G2 reads `\\>` as a threshold's
    `>` and not `&gt;`. A straight quote straight after an `=` opened a quoted value, which
    ran on past the paragraph's end, and the tag closed at a `>` in the next one. Escaped
    where `_opens_value` says it would, it opens nothing, and prints straight.
    """
    shown = shown_before + text
    opens = _TAG_OPENS.search(shown)
    out = []
    for found in _TAG_PUNCTUATION.finditer(text):
        char, at = found.group(), len(shown_before) + found.start()
        if char != ">":
            quoted = _opens_value(shown_before, bare_before, text, found.start())
            out.append("\\" + char if quoted else char)
        elif opens is None or opens.start() >= at:
            out.append(">")
        elif _UNQUOTED.search(shown, 0, at):
            out.append("&gt;")
        else:
            out.append("\\>")
    return out

#: Every character Markdown can read as the start or end of markup, wherever it stands in
#: Word's text. Asking this module's own reading which ones mattered was tried first, and
#: its reading is close to pandoc's, not the same: `<LLOQ in mg/L and >` is a tag to pandoc
#: and was text to it, so the words were merged bare and deleted at the next build. A
#: backslash before punctuation never changes what pandoc prints, except before a quote, a
#: hyphen or a full stop, which it would stop typesetting; those are left alone here, and
#: only `_opened` escapes one, where it would open the paragraph as a list.
_MARKDOWN = re.compile(
    r"[\\`*\[^~{}$]"
    rf"|{_TAG_OPEN}"  # a tag, a comment or an autolink; "p < 0.05" is not one
    r"|(?<![A-Za-z0-9])@"  # a citation; the @ of an e-mail address follows a letter
    r"|&(?=#?\w+;)"  # an entity
    r"|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])"  # emphasis; inside a word it is a letter
    r"|(?<=\])\("  # a link's address, whose `[` may stand in the source's own prose
)


def _escaped(
    text: str,
    opening: bool,
    after_token: bool = False,
    before_token: bool = False,
    shown_before: str = "",
    bare_before: str | None = None,
) -> str:
    """Word's text written into Markdown so that it reads as the text it is.

    Word's text is literal. Put into the source as it is, a `*` typed there opens italics,
    an `@name` is a citation, a `{{results.x}}` is a binding - a number the co-author typed,
    entering the manuscript as though the analysis had produced it - and `CYP2D6\\*4`, shown
    in Word as `CYP2D6*4`, came back as the start of an emphasis span.

    Its edges are read with what will stand beside them. A `(` straight after a citation's
    `]` makes a link, and `(see Table 2)` became the address of one; a `<` straight before a
    binding whose value is a word opens a tag, and a `]` before one whose value opens with
    `(` makes the value a link's address. At the end of the text none of them looked like
    markup, because the citation and the binding were not there to see. The value is not
    seen here either, so a `]` is escaped before any token, whatever follows it.

    A `{` before a binding is written as an entity. Escaped, it still joined the binding's
    own braces: `\\{{{results.x}}` reads as the binding `{{{results.x}}`, which `check`
    refuses as malformed. The entity is a named one because `&#123;` puts the number 123
    into the prose, and `check` refuses that as a number bound to no source.

    A `>` is escaped once Word's paragraph shows, before it, a `<` that can open a tag: in
    this text, or in `shown_before`, the text ahead of it (Word's, with each citation as its
    key, as pandoc reads it; `bare_before` is the same with Word's own `<` set aside, since
    this escapes it). That `<` need not be Word's:
    one the source kept bare, or one a binding's value brings, opens a tag that a `>` later in
    Word's text closes, and `Samples <LLOQ in {{results.unit}} and >ULOQ` printed "Samples
    ULOQ". Pandoc's tags are looser than `_read`'s, and `_read` fills a binding with digits,
    so the read-back saw text. A `<` that cannot open one is not counted, so `p < 0.05 and
    ROR > 2` stays as typed. A `<` in Word's text is escaped itself, above or at a token's
    edge, so counting one only adds a backslash pandoc does not need; it is counted all the
    same, in case this escaper and pandoc disagree about it, and G2 reads `\\>` as the `>` it
    prints. After an `=` the `>` is written `&gt;`, and a straight quote gets a backslash
    after a `<` of the source's or a value's, not after one Word typed; see `_closers`.
    """
    brace = before_token and text.endswith("{")
    closers = _closers(shown_before, text, bare_before)
    text = _MARKDOWN.sub(lambda m: "\\" + m.group(0), text)
    # `_MARKDOWN` neither adds nor removes a `>` or a quote, so they are the ones `closers` read.
    head, *rest = _TAG_PUNCTUATION.split(text)
    text = head + "".join(closer + part for closer, part in zip(closers, rest, strict=True))
    if after_token and text.startswith("("):
        text = "\\" + text
    if before_token and text.endswith(("<", "&", "]")):
        text = text[:-1] + "\\" + text[-1]
    if brace:
        text = text.removesuffix("\\{") + "&lbrace;"
    return _opened(text, whole=not before_token) if opening else text


_NBSP = "\u00a0"


def _respaced(text: str, abbreviations: frozenset[str], *, lead: bool, binding_next: bool) -> str:
    """Word's text as Markdown, the no-break space pandoc puts after an abbreviation written
    as the plain space pandoc makes one of again.

    Pandoc's smart typesetting turns the space after a word on its list - "e.g.", "al.",
    "p." - into a no-break space, before anything but a citation, a footnote reference or a
    line break. Carried back as the character, it went into the .md where nobody can see
    it: a diff showed the line as changed there, and a search for "et al. 2020" missed it.

    Only where pandoc will put it back, or the document would lose it. The word before it
    must be whole, as pandoc's reader takes words - letters, digits and single full stops -
    so `xe.g.` is no abbreviation, and neither is `p\\.`, whose full stop `_escaped` set
    apart at the opening, nor `desk@p.` (see `_run_on`). What follows must not be a space,
    and at the end of the stretch it must be a binding, never a citation. A word at the
    start of a stretch that follows a token is left alone, because the token's value may
    run into it.
    """
    if not abbreviations or _NBSP not in text:
        return text
    out = list(text)
    for at, char in enumerate(text):
        following = text[at + 1 : at + 2]
        if char != _NBSP or following.isspace() or not (following or binding_next):
            continue
        start = at
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "."):
            start -= 1
        if text[start:at] in abbreviations and not _run_on(text, start, lead):
            out[at] = " "
    return "".join(out)


def _run_on(text: str, start: int, lead: bool) -> bool:
    """Whether the word that ends at `start` runs on from something pandoc reads with it.

    Pandoc reads a bare `@` and the label after it - letters and digits, joined by `-` or
    `_` - as an example reference, so the abbreviation in `desk@p.` or `desk@lab-p.` is part
    of the label, and no no-break space follows it. `_escaped` leaves an `@` bare after a
    letter or a digit; an escaped `\\@` is a character of its own. Looking only at the
    character before the word missed `desk@lab-p.`, so the whole word is searched, once:
    a regular expression over the text before it rescanned a long URL from every place in
    it. A word reaching back to a token before the stretch runs on from the token's value,
    which may hold a label of its own. Either way the no-break space is kept, and where
    pandoc would have made one anyway, that costs nothing that shows.
    """
    word = start
    while word > 0 and not text[word - 1].isspace():
        word -= 1
    if word == 0 and not lead:
        return True
    backslashes = 0
    for char in text[word:start]:
        if char == "@" and backslashes % 2 == 0:
            return True
        backslashes = backslashes + 1 if char == "\\" else 0
    return False


def _reads_as(
    rebuilt: str, protected: Sequence[str], renderings: Sequence[str], returned: str
) -> bool:
    """Whether the rebuilt source, built, would read as what came back from Word.

    Its tokens must be the source's, each read as it was and none touching another. Counting
    them was not enough: an edit that left `[@a][@b]` read as a link, `@a:{{results.x}}` as
    the key `a:3.84`, and `cohort.@key` as no citation at all, with as many tokens found.
    A binding is read here as digits, so what its value does beside a key is checked apart:
    `@a {{results.x}}` with a value of `[pooled]` is a key and its locator.
    """
    reading = _read(rebuilt, renderings)
    if reading.protected != list(protected):
        return False
    found = _tokens(rebuilt)
    for index, (first, second) in enumerate(zip(found, found[1:], strict=False)):
        between = rebuilt[first.end() : second.start()]
        if not between:
            return False
        # A narrative key without its locator. One with it ends at the `]`, so nothing after it
        # reads on into the key, and pandoc takes no second locator.
        bare = first.text.lstrip("-").startswith("@") and not first.text.endswith("]")
        if not bare or not _BINDING.fullmatch(second.text):
            continue
        value = renderings[index + 1]
        # One mark of punctuation reads a key on into a value put straight after it; a key in
        # braces ends at its `}`.
        glued = not first.text.endswith("}") and re.fullmatch(r"[:.#$%&+?<>~/-]", between)
        # Spaces, a tab or one line break make a value that opens with `[` the key's locator,
        # as they make a bracket in the source one; a no-break space does not.
        located = _LOCATOR.fullmatch(between + "[") and value.startswith("[")
        if (glued and re.match(r"\w", value)) or located:
            return False
    return _untypeset(reading.whole) == _untypeset(returned)


#: Pandoc's `smart` typesetting puts a no-break space after an abbreviation it knows - "e.g.",
#: "et al.", "p." - where the source has a plain one. So where the source is read against
#: Word's text, that character stands for a space. Word's text read against Word's text
#: compares it as itself, so one the co-author typed is an edit.
_PANDOC_SPACE = {"\u00a0": " "}

#: Pandoc typesets prose: quotes curl, `--` becomes an en dash. None of that is an edit, and
#: none of it is something the source holds that Word's text lost.
_TYPESET = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2013": "--", "\u2014": "---", "\u2026": "...",
        **_PANDOC_SPACE,
    }
)


def _untypeset(text: str) -> str:
    return _spaced(text.translate(_TYPESET)).strip()


#: Pandoc's whitespace inside a tag, which is ASCII's; see `_TAG_SPACE`.
_IN_TAG_SPACE = " \t\n\r\f"
#: What pandoc's reader reads no tag in: code, raw inlines, maths, autolinks and comments,
#: which `_pandoc_tags` reads apart.
_NO_TAGS = frozenset({"code", "coded", "raw", "math", "autolink", "comment"})


def _tag_name(name: str) -> bool:
    """Whether pandoc takes `name` for a tag's or an attribute's name: a letter of any
    script, then letters, digits, `:`, `-` and `_`; a tag's never ends in `:`."""
    return (
        name[:1].isalpha()
        and all(char.isalnum() or char in ":-_" for char in name[1:])
    )


#: What `_tag_end` says of a tag still open where the paragraph ends, in a place where what
#: follows the paragraph can carry it on and close it.
_RUNS_ON = -1


def _tag_end(text: str, at: int) -> int | None:
    """Where the tag pandoc reads at the `<` at `at` ends; None where it reads text, and
    `_RUNS_ON` where the tag is still open at the end of `text` and the paragraph after it
    can close it.

    Pandoc hands what follows a `<` to TagSoup, which is forgiving, and keeps what it found
    where the tag's name is a name and, in an opening tag, so is each attribute's
    (`_tag_name`). A value may hold anything, quoted or not, and a `/` between attributes
    only separates them: to pandoc 3.9, `<LLOQ in mg/L at Caen and >` is a tag, and with a
    digit, a comma, a bracket or a full stop where an attribute's name would be it is text.
    A closing tag, `</x`, and a processing instruction, `<?`, run to the next `>` whatever
    stands between. Measured against pandoc 3.9, on the shapes
    `tests/test_pandoc_agreement.py` holds the two to.

    TagSoup reads on past the paragraph's end. The paragraph after it opens with its
    identifier, `[]{#mg-p-...}`, which is no attribute's name, so a tag open between two
    attributes ends there as text; one open after an `=`, inside a quoted value, or a
    closing tag or instruction with no `>` yet, takes in the next paragraph."""
    if text.startswith("<!--", at):
        end = text.find("-->", at + 4)
        return None if end < 0 else end + 3
    size, index = len(text), at + 1
    if text.startswith("?", index):
        end = text.find(">", index)
        return _RUNS_ON if end < 0 else end + 1
    closing = text.startswith("/", index)
    index += closing
    start = index
    while index < size and text[index] not in _IN_TAG_SPACE + "/>":
        index += 1
    name = text[start:index]
    if not _tag_name(name) or name.endswith(":"):
        return None
    while index < size:
        char = text[index]
        if char in _IN_TAG_SPACE or char == "/":
            index += 1
            continue
        if char == ">":
            return index + 1
        start = index
        index += 1  # a name's first character may be anything, `=` included
        while index < size and text[index] not in _IN_TAG_SPACE + "/>=":
            index += 1
        if not closing and not _tag_name(text[start:index]):
            return None
        while index < size and text[index] in _IN_TAG_SPACE:
            index += 1
        if index >= size or text[index] != "=":
            continue
        index += 1
        while index < size and text[index] in _IN_TAG_SPACE:
            index += 1
        if index >= size:
            return _RUNS_ON
        if text[index] in "\"'":
            closer = text.find(text[index], index + 1)
            if closer < 0:
                return _RUNS_ON
            index = closer + 1
        else:
            while index < size and text[index] not in _IN_TAG_SPACE + ">":
                index += 1
    return _RUNS_ON if closing else None


def _pandoc_tags(text: str) -> list[str]:
    """Every tag pandoc reads in a paragraph of Markdown, as written: from each `<` no
    backslash escapes, outside code, maths, a raw inline, an autolink or a comment of
    `_SCAN`'s, which a comment is read as here too. A tag that can run on into the next
    paragraph (`_RUNS_ON`) is read to the paragraph's end, with "..." after it."""
    apart = [m.span() for m in _SCAN.finditer(text) if m.lastgroup in _NO_TAGS]
    found = []
    upto = 0  # a `<` inside a tag read already is part of it
    for match in re.finditer("<", text):
        at = match.start()
        if at < upto or _backslashed(text, at) or any(a < at < b for a, b in apart):
            continue
        if any(a == at for a, b in apart) and not text.startswith("<!--", at):
            continue
        end = _tag_end(text, at)
        if end == _RUNS_ON:
            found.append(text[at:] + "...")
            break
        if end is not None:
            found.append(text[at:end])
            upto = end
    return found


def _valued(text: str, renderings: Sequence[str]) -> str:
    """`text` with each binding written as the value Word shows for it, which is what pandoc
    reads there once the build has put the value in; a citation stays its key, as pandoc
    reads it. `renderings` holds one for each of the paragraph's tokens, in order."""
    out, cursor = [], 0
    for token, rendering in zip(_tokens(text), renderings, strict=False):
        if _BINDING.fullmatch(token.text):
            out += [text[cursor : token.start()], rendering]
            cursor = token.end()
    return "".join(out) + text[cursor:]


def _tag_made(rebuilt: str, source: str, renderings: Sequence[str] = ()) -> str:
    """A tag pandoc would read in the rebuilt paragraph that it did not read in the source,
    or "": each read with its values in, as the build prints them.

    The read-back (`_reads_as`) fills a binding with digits, and reads tags by this module's
    pattern, which is stricter than pandoc: with values that are words, `Samples <LLOQ in
    {{results.unit}} (see Table 2) at {{results.site}} and >ULOQ were redone.` printed as
    typed, because "(see" is not an attribute's name, and with "(see Table 2)" deleted in
    Word the merge read back as text and pandoc printed "Samples ULOQ were redone." Word's
    own `<` is escaped, so a tag only the rebuilt paragraph has is one the edit made of the
    source's `<` and `>`, and of the values beside them."""
    made = Counter(_pandoc_tags(_valued(rebuilt, renderings)))
    made.subtract(_pandoc_tags(_valued(source, renderings)))
    return next((tag for tag, count in made.items() if count > 0), "")


@dataclass(frozen=True)
class Alignment:
    """What `align` made of one reworded paragraph, and why not when it made nothing."""

    rebuilt: str | None
    #: The protected tokens that did not come back as they rendered, as (rendered, token):
    #: `("3.84", "{{results.ror.point}}")`. This is what lets a refusal name the value and
    #: where it comes from instead of saying that something, somewhere, changed.
    changed: tuple[tuple[str, str], ...] = ()
    #: The paragraph could not be lined up with its own rendering, so nothing can be said
    #: about which part of it is a number, or what a rewording of it would lose.
    unaligned: bool = False
    #: What the edited text carries that plain Word text cannot bring back, named for the
    #: author: `("a footnote", "an HTML comment")`.
    markup: tuple[str, ...] = ()
    #: Rebuilt, it would not read as what came back: Markdown the merge could not keep from
    #: being read as markup, or markup beside the edit that it would change.
    misread: bool = False
    #: Everything between two tokens was deleted, so rebuilt they would touch.
    touching: bool = False
    #: Rebuilt, it would be only this, which `tag` gives no identifier: a table, a figure,
    #: or a misspelt placeholder, `"{{result.ror.point}}"`. A later edit to it in Word could
    #: not come back, and would be skipped with "nothing came back".
    alone: str = ""
    #: Rebuilt, a brace kept from the source would lose its partner, written from Word and so
    #: escaped: `Set {x, {{results.x}}, y\} was chosen.` The source's braces paired, these do
    #: not, and the next build would give the paragraph no identifier.
    unpaired: bool = False
    #: Merged, the co-author's words written from Word's text over markup of the source's
    #: that they replaced or ran into: emphasis, code or a straight quote, which they lose.
    #: What `import` lists beside the merge, as Word's text has them.
    flattened: tuple[str, ...] = ()
    #: A sign set before a value or a unit after it changed in Word, as `_beside_values`
    #: reads each: (kind, what Word shows, the binding, the unit it had, the unit it has).
    beside: tuple[tuple[str, str, str, str | None, str | None], ...] = ()
    #: Rebuilt, pandoc would read this as an HTML tag, with the values in, and print none of
    #: it, where it read the source as text (`_tag_made`).
    tag: str = ""


def _own_markup(reading: _Reading, index: int) -> bool:
    """Whether the stretch `index` holds emphasis, code or a straight quote of the source's,
    which it loses when it is written from Word's text whole."""
    start, end = reading.ranges[index]
    if any(
        formatting and start <= a and b <= end for a, b, _i, _e, formatting in reading.marks
    ):
        return True
    return re.search(r"(?<!\\)['\"]", reading.prose[index]) is not None


#: A word for alignment: a number with its decimal and thousands separators, a run of
#: letters, a run of whitespace, or one other character. Numbers are whole words so that
#: '13.84' can never contain '3.84'.
_WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+|\s+|.", re.DOTALL)

#: A sign or a comparison put directly in front of a value changes it: any dash, which
#: covers the en and em dashes Word's AutoCorrect makes of a hyphen, and any mathematical
#: symbol (minus, plus, plus-minus, <, less-or-equal, ~, approximately-equal). Listing
#: the four obvious ones missed the dashes, and `-{{results.ror.point}}` typed through
#: AutoCorrect merged as a negative ratio.
_SIGNS = frozenset({"Pd", "Sm"})


def _words(rendered: str, spans: list[tuple[int, int]]) -> tuple[list[str], list[tuple[int, int]]]:
    """The rendered paragraph as words, with a word boundary forced at every token's edge.

    Returns the words and, for each token, the range of word indices it occupies.
    """
    words: list[str] = []
    ranges: list[tuple[int, int]] = []
    cursor = 0
    for start, end in spans:
        words += _WORD.findall(rendered[cursor:start])
        first = len(words)
        words += _WORD.findall(rendered[start:end])
        ranges.append((first, len(words)))
        cursor = end
    words += _WORD.findall(rendered[cursor:])
    return words, ranges


def _undone(returned: str, shown: str, sent: str) -> bool:
    """Whether Word's text only undid pandoc's typesetting: it reads as the source does, and
    the source reads as what was sent, but for typesetting.

    The second half is the guard. The reading is wrong where pandoc prints as text what it
    takes for markup - a footnote reference with no note, an image with no file - and a
    co-author who deleted that text matched it: the source was kept and the edit dropped.
    """
    return _spaced(returned) == shown and _untypeset(shown) == _untypeset(sent)


def _between(words: list[str], tokens: list[tuple[int, int]]) -> list[str]:
    """The prose either side of each token, given the range of words each token occupies."""
    prose: list[str] = []
    cursor = 0
    for start, end in tokens:
        prose.append("".join(words[cursor:start]))
        cursor = end
    prose.append("".join(words[cursor:]))
    return prose


def _place(
    tokens: list[str], ranges: list[tuple[int, int]], before: list[str], after: list[str]
) -> tuple[list[tuple[int, int]], list[int], list[bool]]:
    """Where each token's words landed in `after`, which tokens did not come back whole, and
    which words of `after` stand in a stretch the two texts share.

    A token must sit inside one stretch the two texts share, so none of its words changed; a
    sign typed directly in front of a value that starts that stretch is a change to it.
    """
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    equal = [op for op in matcher.get_opcodes() if op[0] == "equal"]
    kept = [False] * len(after)
    for _op, _a1, _a2, b1, b2 in equal:
        kept[b1:b2] = [True] * (b2 - b1)
    placed: list[tuple[int, int]] = []
    missing: list[int] = []
    for index, (first, last) in enumerate(ranges):
        block = next((op for op in equal if op[1] <= first and last <= op[2]), None)
        if block is None:
            missing.append(index)
            continue
        at = first + block[3] - block[1]
        glued = after[at - 1] if at > 0 else ""
        if first == block[1] and _signs(glued) and tokens[index][:1].isdigit():
            missing.append(index)
            continue
        placed.append((at, at + last - first))
    return placed, missing, kept


def _signs(word: str) -> bool:
    """Whether a word of `_WORD`'s is one sign or comparison of `_SIGNS`."""
    return len(word) == 1 and unicodedata.category(word) in _SIGNS


def _beside_values(
    protected: Sequence[str],
    tokens: Sequence[str],
    spans: Sequence[tuple[int, int]],
    rendered: str,
    returned: str,
    placed: Sequence[tuple[int, int]],
    after: list[str],
    kept: Sequence[bool],
) -> tuple[tuple[str, str, str, str | None, str | None], ...]:
    """Each value whose sign or unit was changed in Word, as (kind, what Word shows, the
    binding, the unit it had, the unit it has): kind "sign" for a sign or a comparison typed
    in front of it with a space between, "unit" for a unit or percent sign after it added,
    changed or taken out.

    Only a sign glued to a value used to be a change to it (`_place`). Set apart by a space,
    "– 3.84" read as punctuation and merged, and so did "3.84%" and "3.84 mg": each says
    something else of the value than "3.84" did, and `check` saw the binding intact. A unit
    is read as G2 reads one after a binding (`bound_units.unit_at`), in Word's text before
    and after the edit, and two spellings of one unit are one. A dash after a number is a
    range, "2 – 3.84", not a sign. A value that does not open with a digit has no sign to
    change, and one that does not end with one has its unit in it; a citation has neither.
    """
    from manuscript_guard.gates.bound_units import same_unit, unit_at

    out = []
    for index, token in enumerate(protected):
        value = tokens[index]
        if not _BINDING.fullmatch(token):
            continue
        at, to = placed[index]
        sign = at - 1
        while sign >= 0 and after[sign].isspace():
            sign -= 1
        signed = value[:1].isdigit() and 0 <= sign < at - 1 and not kept[sign]
        # An equals sign set apart says the value is what it was: "the OR = 3.84".
        if signed and _signs(after[sign]) and after[sign] != "=" and not _a_range(after, sign):
            out.append(("sign", "".join(after[sign:to]), token, None, None))
            continue
        if not value[-1:].isdigit():
            continue
        end = len("".join(after[:to]))
        was, now = unit_at(rendered, spans[index][1]), unit_at(returned, end)
        if (was is None) != (now is None) or (was and now and not same_unit(was, now)):
            stop = returned.index(now, end) + len(now) if now else end
            shown = returned[len("".join(after[:at])) : stop]
            out.append(("unit", shown, token, was, now))
    return tuple(out)


def _a_range(after: list[str], sign: int) -> bool:
    """Whether the sign at `sign` in Word's words is a dash that is no sign of the value: one
    after a number, with its unit or percent sign if it has one, which makes a range of it and
    the value, "2 – 3.84" or "12% – 15%", or an em dash, typed or made of three hyphens as
    pandoc makes one, which is punctuation and never a minus. The unit is read as G2 reads
    one after a number (`bound_units.ends_in_a_number`): "12 mg/L – 15 mg/L", "36 °C – 38 °C"."""
    from manuscript_guard.gates.bound_units import ends_in_a_number

    if after[sign] == "—" or after[max(sign - 2, 0) : sign + 1] == ["-", "-", "-"]:
        return True
    if unicodedata.category(after[sign]) != "Pd":
        return False
    return ends_in_a_number("".join(after[:sign]).rstrip())


def align(
    source: str,
    rendered: str,
    returned: str,
    tokens: Sequence[tuple[int, int]] | None,
    abbreviations: frozenset[str] = frozenset(),
) -> Alignment:
    """Rewrite one source paragraph with a co-author's wording, keeping its bindings.

    The paragraph-level merge had to refuse anything carrying a binding, because splicing
    the returned text in would replace `{{results.ror.point}}` with `3.84`. Refusing is safe
    and, in a paper where most paragraphs quote a number, refuses almost everything.

    Alignment makes the finer move possible. A source paragraph is prose and protected
    tokens in alternation, and `tokens` says where each token's rendering sits in `rendered`
    - read from bookmarks around them in a second build, so nothing about how a number or a
    citation renders is guessed. It used to be: the prose was looked for in the rendered
    text and the tokens were what lay between, and "(Smith et al. 2020)." ending a paragraph
    had its citation cut at "al.", merging as `[@smith2020]. 2020).`.

    Those rendered forms are then found in the returned text by aligning the two word by
    word. The first version searched for each rendered form as a substring from the start of
    the paragraph: '3.84' was found inside '13.84' and merged as `1{{results.ror.point}}`,
    and in "Table 1 shows 1 events" the binding went onto the table number. Here a number is
    one word and cannot be found inside a longer one, and each token is placed where the
    unchanged words around it say it is. Tokens that come back out of order cannot both sit
    in shared stretches, so a transposed interval is still refused.

    Otherwise the text between the tokens is the new prose, and the paragraph is rebuilt from
    the *source's* tokens and the *co-author's* words. An unchanged prose segment is kept
    exactly as the source has it, which preserves its markdown. An edited one used to be
    written whole from Word's text, and one word changed after a bold lead-in lost the bold
    and turned every straight apostrophe in the stretch curly. Now only the words that
    changed are written, where the source has them (`rewording.rewritten`); where an edit
    meets emphasis or code other than from inside it, that span alone is written from
    Word's text, and where the edit cannot be placed exactly, the stretch. `flattened`
    lists what lost its markup so.

    Losing bold is a cost; losing a footnote is a corruption. An edited segment that holds
    something Word's text cannot carry back - a footnote, a comment, a link's address, the
    raised 9 in 10^9 - refuses the paragraph and names it. Only the edited segment counts:
    a footnote in a stretch the co-author left alone is kept from the source, where it was.

    Then the rebuilt paragraph is read back, by this module's reading of Markdown, and must
    read as what the co-author wrote. That catches what the reading can see - a delimiter
    left without its partner, a span stretched over new words - and not where it and
    pandoc disagree, which is why `_escaped` does not consult it.

    `abbreviations` are the words pandoc puts a no-break space after; see `_respaced`.
    """
    from manuscript_guard.rewording import rewritten

    reading = _read(source)
    prose, protected = reading.prose, reading.protected
    if not protected:
        return _align_plain(source, reading, rendered, returned, abbreviations)

    spans = _checked(tokens, len(protected), len(rendered))
    if spans is None:
        return Alignment(None, unaligned=True)
    tokens = [rendered[start:end] for start, end in spans]
    before, ranges = _words(rendered, spans)
    after = _WORD.findall(returned)
    placed, missing, kept = _place(tokens, ranges, before, after)
    if missing:
        return Alignment(None, changed=tuple((tokens[i], protected[i]) for i in missing))
    if beside := _beside_values(protected, tokens, spans, rendered, returned, placed, after, kept):
        return Alignment(None, beside=beside)

    new_prose = _between(after, placed)

    # Each stretch as the build rendered it, between the same tokens: what a returned piece
    # is compared with, rendered text against rendered text.
    edges = [0] + [edge for span in spans for edge in span] + [len(rendered)]
    was_prose = [rendered[a:b] for a, b in zip(edges[::2], edges[1::2], strict=True)]

    def rebuild(fine: bool) -> tuple[Alignment, bool]:
        """The paragraph rebuilt, and whether a stretch of it was written word by word: each
        edited stretch so where `fine` lets it be (`rewording.rewritten`), else from Word's
        text whole."""
        # What lies ahead of each stretch, for the rules that read a would-be tag; see
        # `_closers`. A `<` there that can open one, kept from the source or brought by a
        # binding's value, is bare, and a `>` in the stretch would close it; an `=` can make
        # the `>` end an attribute's value. Word's text, but a citation as its key: `(Smith
        # 2020)` has a space, `[@smith2020]` has none, and `HR=[@smith2020]\>1` closed a tag
        # where Word's text said it could not. `bare` is the same with each `<` Word typed
        # set aside: the merge escapes it.
        ahead = bare = ""
        out: list[str] = []
        lost: list[str] = []
        flattened: list[str] = []
        unread = worded = False
        # A straight ' kept from the source that opens a quotation closed in an edited
        # stretch: Word's closing ’ there is written straight, or pandoc reads the kept one
        # as an apostrophe and prints "’a ratio of 3.84’". Only that one; the rest stay as
        # typed.
        quote_open = False
        for index, piece in enumerate(new_prose):
            # Unchanged prose keeps the source's own markdown. Unchanged means it came back
            # as it was sent, which catches a no-break space the co-author typed, or as the
            # source reads, which lets pandoc's own after "e.g." be taken out again in Word
            # without costing the stretch its formatting. See `_undone`.
            if _unchanged(was_prose[index], piece) or _undone(
                piece, reading.shown[index], was_prose[index]
            ):
                out.append(prose[index])
                # Open only if pandoc did open it: it prints the ' of 'Tis or '90s as ’.
                opened = quote_open or "‘" in was_prose[index]
                quote_open = opened and _left_open(prose[index], index == 0, quote_open)
                bare += piece
            else:
                lost += [n for n in _uncarried(reading.lost[index], piece) if n not in lost]
                # What the build printed of the stretch must be what the source reads as, or
                # part of it is something Word's text does not hold: `[Methods]` is a link
                # to the heading, and pandoc reads `<LLOQ in mg/L and >` as a tag.
                unread |= _untypeset(reading.shown[index]) != _untypeset(was_prose[index])
                binding_next = bool(
                    index < len(protected) and _BINDING.fullmatch(protected[index])
                )
                # Only the words that changed are written, where the source has them, and
                # the rest of the stretch is kept, its markup and its quotes with it. Where
                # that cannot be done exactly, the stretch is written from Word's text.
                written = None
                if fine and not quote_open:
                    written = rewritten(
                        reading, index, was_prose[index], piece,
                        ahead=ahead, bare=bare, last=index == len(protected),
                        binding_next=binding_next, abbreviations=abbreviations,
                    )  # fmt: skip
                if written is not None:
                    out.append(written.text)
                    bare += written.bare
                    flattened += written.flattened
                    worded = True
                    opened = "‘" in was_prose[index]
                    quote_open = opened and _left_open(written.text, index == 0, False)
                else:
                    if _own_markup(reading, index):
                        flattened.append(" ".join(piece.split()))
                    if quote_open and _WORD_CLOSES.search(piece):
                        # Straight even where `_closers` will escape it, after an `=`: left
                        # curly, it closed nothing, and a value the source's own `='` had
                        # opened ran on into the next paragraph. Escaped, it prints straight,
                        # the source's opener prints as an apostrophe, and every word prints.
                        piece = _WORD_CLOSES.sub("'", piece, count=1)
                        quote_open = False
                    beside = {"after_token": index > 0, "before_token": index < len(protected)}
                    # The paragraph is stripped once rebuilt, so the first stretch is escaped
                    # as it will open it: behind a space, a `#` or `:::` was not seen by
                    # `_OPENER`, and the paragraph merged as a heading.
                    opening = piece.lstrip() if index == 0 else piece
                    tag = {"shown_before": ahead, "bare_before": bare}
                    out.append(
                        _respaced(
                            _escaped(opening, opening=index == 0, **tag, **beside),
                            abbreviations,
                            lead=index == 0,
                            binding_next=binding_next,
                        )
                    )
                    bare += piece.replace("<", _SET_ASIDE)
            ahead += piece
            if index < len(protected):
                out.append(protected[index])
                start, end = placed[index]
                shown = "".join(after[start:end])
                token = shown if _BINDING.fullmatch(protected[index]) else protected[index]
                ahead += token
                bare += token
        if lost:
            return Alignment(None, markup=tuple(lost)), worded
        # With nothing between them there is nothing to escape: a citation's `]` against a
        # value that opens with `(` is a link, and the interval was its address. Nor can two
        # touching tokens be lined up again, so every later edit to the paragraph would be
        # refused. After the markup: a footnote deleted with the words around it is the
        # reason to name.
        if not all(new_prose[1:-1]):
            return Alignment(None, touching=True), worded
        if unread:
            return Alignment(None, unaligned=True), worded
        rebuilt = "".join(out).strip()
        # A paragraph cut down to one token is still a paragraph, and keeps its identifier -
        # unless the token is one `tag` skips: a table, a figure, or a misspelt placeholder.
        # Merged, that would build without one. Only that shape is refused here, because it
        # is the one the reason names: `_untagged` skips more than a lone token, and asked of
        # any rewording it refused `B) the ratio was...` as "everything but it was deleted".
        if re.fullmatch(r"\{\{[^}]*\}\}", rebuilt) and _untagged(rebuilt):
            return Alignment(None, alone=rebuilt), worded
        # A stretch kept from the source keeps its braces bare, and one written from Word has
        # them escaped, so a pair with one half on each side of a token no longer pairs. The
        # paragraph would build without an identifier, and its next edit could not come
        # back. Writing Word's half bare again is not safe: next to a `]`, a `)`, a `>`, a
        # value or a kept `{`, a bare brace completes what pandoc reads as attributes, and
        # three review rounds of #90 each found such a shape that printed wrong text and
        # passed `check` (`[a [b] c]{k={{results.x}}}` printed without its value). So the
        # rewording is refused.
        if _brace_group_runs_on(rebuilt) and not _brace_group_runs_on(source):
            return Alignment(None, unpaired=True), worded
        if not _reads_as(rebuilt, protected, tokens, returned):
            return Alignment(None, misread=True), worded
        if made := _tag_made(rebuilt, source, tokens):
            return Alignment(None, tag=made), worded
        return Alignment(rebuilt or None, flattened=tuple(flattened)), worded

    aligned, worded = rebuild(True)
    # Words written into the source can read otherwise than Word's text beside markup kept
    # from it: a word typed straight before a kept `_x_` makes letters of its underscores.
    # Every edited stretch is then written from Word's text whole, as it was before.
    if worded and aligned.rebuilt is None:
        aligned = rebuild(False)[0]
    return aligned


def _align_plain(
    source: str,
    reading: _Reading,
    rendered: str,
    returned: str,
    abbreviations: frozenset[str] = frozenset(),
) -> Alignment:
    """A paragraph with no binding or citation, which Word's text replaces whole.

    Unless that would lose something. What `_INLINE` names is refused by name. Anything it
    does not know is caught by reading the source as Word should show it: if that is not
    what Word does show, part of the source did not reach Word as text, and a rewording
    rebuilt from Word's text would delete it.
    """
    # As it was sent, or as the source reads; see `align`.
    if _spaced(returned).strip() == _spaced(rendered).strip() or _undone(
        returned.strip(), reading.shown[0].strip(), rendered
    ):
        return Alignment(source)
    if lost := _uncarried(reading.lost[0], returned):
        return Alignment(None, markup=lost)
    if _untypeset(reading.shown[0]) != _untypeset(rendered):
        return Alignment(None, unaligned=True)
    # Only the words that changed, as in a stretch between two tokens; see `align`.
    from manuscript_guard.rewording import rewritten

    written = rewritten(
        reading, 0, rendered, returned, ahead="", bare="", last=True, binding_next=False,
        abbreviations=abbreviations,
    )  # fmt: skip
    # Words written into the source keep its own `<` and `>` bare, and what the edit took out
    # from between them may have kept them from being a tag; see `_tag_made`.
    if (
        written is not None
        and _reads_as(written.text.strip(), (), (), returned)
        and not _tag_made(written.text.strip(), source)
    ):
        return Alignment(written.text.strip() or None, flattened=written.flattened)
    rebuilt = _respaced(
        _escaped(returned.strip(), opening=True), abbreviations, lead=True, binding_next=False
    )
    if not _reads_as(rebuilt, (), (), returned):
        return Alignment(None, misread=True)
    if made := _tag_made(rebuilt, source):
        return Alignment(None, tag=made)
    flattened = (" ".join(returned.split()),) if _own_markup(reading, 0) else ()
    return Alignment(rebuilt or None, flattened=flattened)


def _checked(
    tokens: Sequence[tuple[int, int]] | None, count: int, length: int
) -> list[tuple[int, int]] | None:
    """The token extents, if there is one per token and they read in order with a seam.

    Two tokens with nothing between them - `{{results.a}}{{results.b}}` - are known apart in
    the build, but not in Word's text, where '1' and '2' come back as '12'. Refused here, as
    what it is, rather than further on as a value that changed when none had.
    """
    if tokens is None or len(tokens) != count:
        return None
    spans = [(int(start), int(end)) for start, end in tokens]
    edges = [edge for span in spans for edge in span]
    if any(start >= end for start, end in spans) or edges != sorted(edges) or edges[-1] > length:
        return None
    if any(first[1] == second[0] for first, second in zip(spans, spans[1:], strict=False)):
        return None
    return spans


def realign(
    source: str,
    rendered: str,
    returned: str,
    tokens: Sequence[tuple[int, int]] | None,
) -> str | None:
    """The rebuilt paragraph, or None when it cannot be merged. See `align`."""
    return align(source, rendered, returned, tokens).rebuilt
