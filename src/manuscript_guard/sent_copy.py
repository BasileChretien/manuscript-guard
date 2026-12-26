"""The manuscript as the journal received it, as a revision round keeps it.

`respond --open` writes it in `revision/round-<n>/submitted/`: each Markdown file with its
bindings filled in; of a LaTeX manuscript, its documents as LaTeX prints them
(`printed.md`), each of its files with its values in and its comments cut down to their
signs (`sources/`), and each document as the submission folder writes it (`latex/`).

G13 holds what a response claims to that copy, so the round's note holds the copy: its
digest of each file, under `submitted_copy`, and one digest of all the note records of the
manuscript sent, under `submitted_sha256`. A copy edited, lost or replaced no longer agrees
with the note, and neither does a note edited to say that another version was sent. As with
every seal here, that catches an edit made without care, and not one by a person who works
the digest out again.

A round opened by an older version has neither field, and may have no copy. `respond --sent`
gives it one from the project as it was sent, in a folder of its own: only where each
manuscript file there has the digest the note records.

The Word documents kept beside the text are not held: an author may put the file they sent
there by hand (`markedup/rounds.py`), and no claim is checked against one.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project

#: The two fields of a round's note that hold its copy: each file's digest, and the digest
#: of all the note records of what was sent.
COPY, SEAL = "submitted_copy", "submitted_sha256"
#: What the seal is of.
RECORDED = ("submitted_files", "submitted_paragraphs", COPY)
#: How the two may part: the note was edited, or a file of the copy is gone or was edited.
RECORD, MISSING, CHANGED = "record", "missing", "changed"
#: Where the copy keeps each file of a LaTeX manuscript.
SOURCES = "sources"


class NotWhatWasSent(Exception):
    """Why a folder is not taken for the project as it was sent, in a sentence."""


@dataclass(frozen=True)
class Kept:
    """A copy written: each file's digest, and what to say where a part of it was not."""

    folder: Path
    digests: dict[str, str]
    said: str | None = None


def folder_of(project: Project, number: int) -> Path:
    from manuscript_guard.gates.revision import REVISION_DIR, SUBMITTED_DIR

    return project.root / REVISION_DIR / f"round-{number}" / SUBMITTED_DIR


def _digest(data: bytes) -> str:
    """The digest of a kept text, whichever line ends it was checked out with."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


# --------------------------------------------------------------------------- what is kept


def file_texts(project: Project, displays: dict[str, str]) -> dict[str, str]:
    """Each file of the manuscript as a claim on it is read, by its path from `manuscript/`:
    its bindings filled in, and of a LaTeX file each comment cut down to its sign, with what
    LaTeX does not print of it left out."""
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.placeholders import substitute
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        return {path.relative_to(folder).as_posix(): substitute(read_text(path), displays)
                for path in source_files(folder)}  # fmt: skip
    from manuscript_guard.text.latex.views import files

    found: dict[str, str] = {}
    for file in files(folder):
        found.setdefault(file.source.path, latex_text(file.source, file.placeholders, displays))
    return found


def latex_text(source, placeholders, displays: dict[str, str]) -> str:
    """A LaTeX file as a claim on it is read (`file_texts`)."""
    edits = [(start + 1, end, "") for start, end in source.reading.comments]
    edits += [(start, end, "") for start, end in source.reading.unprinted]
    edits += [(one.start, one.end, displays[one.ref]) for one in placeholders
              if one.ref in displays]  # fmt: skip
    return _edited(source.text, edits)


def _edited(text: str, edits: list[tuple[int, int, str]]) -> str:
    out, at = [], 0
    for start, end, new in sorted(edits):
        if start < at:  # inside one already made: a comment in what is not printed
            continue
        out += [text[at:start], new]
        at = max(at, end)
    return "".join(out) + text[at:]


def keep(sent: Project, folder: Path) -> Kept:
    """Write the manuscript of `sent` into `folder` as the round keeps it."""
    from manuscript_guard.gates.revision import PRINTED_COPY, displays, rendered_manuscript
    from manuscript_guard.text.reader import LATEX, manuscript_format

    rendered = displays(sent)
    texts, said = file_texts(sent, rendered), None
    if manuscript_format(sent.path("manuscript")) == LATEX:
        texts = {f"{SOURCES}/{name}": text for name, text in texts.items()
                 if name.endswith(".tex")}  # fmt: skip
        # The documents as LaTeX prints them, values in, which is what G13 looks for a quote
        # in (step 8); and the sources as the submission folder writes them, inputs and
        # values in and comments out, the text the journal received (step 12).
        texts[PRINTED_COPY] = rendered_manuscript(sent, rendered)
        documents, said = _documents(sent)
        texts |= {f"latex/{name}.tex": text for name, text in documents}
    digests = {}
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        target.write_bytes(data)
        digests[name] = _digest(data)
    return Kept(folder, dict(sorted(digests.items())), said)


def _documents(sent: Project) -> tuple[tuple[tuple[str, str], ...], str | None]:
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_pack import written_documents
    from manuscript_guard.contracts import load_namespace

    namespace, results = load_namespace(sent)[:2]
    try:
        return written_documents(sent, namespace, results).documents, None
    except BuildError as exc:
        return (), f"the round keeps no copy of the LaTeX sources: {exc}"


# ------------------------------------------------------------------- the note and the copy


def seal_of(document: dict[str, Any]) -> str:
    """The digest of what the note records of the manuscript sent."""
    from manuscript_guard.currency.records import sealed_digest

    return sealed_digest({key: document[key] for key in RECORDED if key in document}, SEAL)


def sealed(document: dict[str, Any], kept: Kept) -> dict[str, Any]:
    """The note with its record of the copy, before the points."""
    held = {key: value for key, value in document.items() if key not in (COPY, SEAL)}
    held[COPY] = kept.digests
    held[SEAL] = seal_of(held)
    return {**{key: value for key, value in held.items() if key != "reviewers"},
            "reviewers": held["reviewers"]}  # fmt: skip


def is_sealed(document: dict[str, Any]) -> bool:
    return COPY in document or SEAL in document


def differences(
    project: Project, number: int, note: Path, document: dict[str, Any]
) -> list[tuple[Path, str]]:
    """Where the note of round `number` and the copy it keeps no longer agree: the file, and
    which of `RECORD`, `MISSING` and `CHANGED` it is. Nothing for a round an older version
    opened, which records no copy."""
    if not is_sealed(document):
        return []
    found = []
    if COPY not in document or document.get(SEAL) != seal_of(document):
        found.append((note, RECORD))
    for name, digest in (document.get(COPY) or {}).items():
        path = folder_of(project, number) / name
        if not path.is_file():
            found.append((path, MISSING))
        elif _digest(path.read_bytes()) != digest:
            found.append((path, CHANGED))
    return found


def quoted_from(project: Project, number: int, document: dict[str, Any]) -> str | None:
    """The manuscript as the journal received it in round `number`, as a quote is looked for
    in it, or None where the round has no copy. A copy that is not UTF-8 is refused in a
    sentence that names it (`read_text`), where G13 "could not run" under the name of the
    error."""
    folder = folder_of(project, number)
    if is_sealed(document):
        named = [folder / name for name in document.get(COPY) or {} if name.endswith(".md")]
    else:
        named = sorted(folder.rglob("*.md"))
    held = [path for path in named if path.is_file()]
    return "\n\n".join(read_text(path) for path in held) if held else None


def file_as_sent(project: Project, number: int, document: dict[str, Any], name: str) -> str | None:
    """One file of the manuscript as the journal received it, or None where the round's copy
    does not hold it."""
    kept = f"{SOURCES}/{name}" if name.endswith(".tex") else name
    if is_sealed(document) and kept not in (document.get(COPY) or {}):
        return None
    path = folder_of(project, number) / kept
    return read_text(path) if path.is_file() else None


# ------------------------------------------------------------------------- `respond --sent`


def _is_the_file(path: Path, digest: str) -> bool:
    """Whether the file has the digest a note records, whichever line ends it was checked
    out with."""
    if not path.is_file():
        return False
    data = path.read_bytes()
    lines = data.replace(b"\r\n", b"\n")
    return digest in {hashlib.sha256(one).hexdigest()
                      for one in (data, lines, lines.replace(b"\n", b"\r\n"))}  # fmt: skip


def not_as_recorded(document: dict[str, Any], sent: Project) -> list[str]:
    """The manuscript files that `sent` holds otherwise than the note records them, holds
    and the note does not, or does not hold."""
    from manuscript_guard.gates.review import file_digests

    recorded = document.get("submitted_files") or {}
    folder = sent.path("manuscript")
    return sorted({name for name in file_digests(sent) if name not in recorded}
                  | {name for name, digest in recorded.items()
                     if not _is_the_file(folder / name, digest)})  # fmt: skip


def give(project: Project, sent: Project) -> list[tuple[int, Kept]]:
    """Give each round whose note records the manuscript of `sent` its copy, and its note the
    record of it. `NotWhatWasSent` where no round's note does."""
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.revision import rounds

    given, refused = [], ""
    for number, note in rounds(project):
        document = read_structured(note)
        if not isinstance(document, dict) or "reviewers" not in document:
            continue
        differ = not_as_recorded(document, sent)
        if differ or not document.get("submitted_files"):
            refused = (
                f"round {number} records other text for {', '.join(differ)}" if
                document.get("submitted_files") else f"round {number} records no digest of "
                "the manuscript sent, so nothing says which version that was"
            )  # fmt: skip
            continue
        # Worked out before anything is written: a note that cannot be is refused first.
        with_record(note, {COPY: {}, SEAL: "0" * 64})
        kept = keep(sent, folder_of(project, number))
        held = sealed(document, kept)
        note.write_bytes(with_record(note, {COPY: held[COPY], SEAL: held[SEAL]}))
        given.append((number, kept))
    if not given:
        raise NotWhatWasSent(refused)
    return given


def with_record(note: Path, fields: dict[str, Any]) -> bytes:
    """The bytes of a round's note with these fields written, and every other line as it was
    typed: each takes the place of the lines that held it, or stands before `reviewers:`.
    `NotWhatWasSent` where the note is not written one setting to a line, as `respond --open`
    writes it, so that what an edit of its text would do cannot be told."""
    typed = note.read_bytes().decode("utf-8")
    end = "\r\n" if "\r\n" in typed else "\n"
    text = typed.replace("\r\n", "\n")
    cut = _outside(text.split("\n"), set(fields))
    at = next((i for i, line in enumerate(cut) if re.match(r"reviewers[ \t]*:", line)), None)
    refusal = NotWhatWasSent(
        f"{note.name} is not written as `respond --open` writes it, one setting to a line, so "
        f"the record of the copy cannot be added to it"
    )
    if at is None:
        raise refusal
    # Above the comment or the blank line that stands over the points, which is theirs.
    while at and (not cut[at - 1].strip() or cut[at - 1].startswith("#")):
        at -= 1
    record = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True).rstrip("\n").split("\n")
    written = "\n".join([*cut[:at], *record, *cut[at:]])
    try:
        before, after = yaml.safe_load(text), yaml.safe_load(written)
    except Exception as exc:
        raise refusal from exc
    if after != {**before, **fields}:
        raise refusal
    return written.replace("\n", end).encode("utf-8")


def _outside(lines: list[str], fields: set[str]) -> list[str]:
    """The lines, less those that hold one of the fields: its own, and each under it."""
    kept, inside = [], False
    for line in lines:
        named = re.match(r"([A-Za-z0-9_]+)[ \t]*:", line)
        if named:
            inside = named[1] in fields
        elif inside and not line.startswith((" ", "\t")):
            inside = False
        if not inside:
            kept.append(line)
    return kept
