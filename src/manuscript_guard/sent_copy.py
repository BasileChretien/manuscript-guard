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
manuscript file there has the digest the note records, and each paragraph the note records
the digest of; where the folder's own records fill each value its text binds; and where the
note of every round it is for can be written. Else nothing is.

A round may be opened from the files the journal received instead, a Word document or a LaTeX
source (`copy_of_files`): the copy is then their text, as `compare` reads one, and the note
names them under `submitted_from`. Their words are the printed paper's, so a quote is held to
them as printed (`gates/as_sent.py`), and no claim that a source file changed can be.

The Word documents kept beside the text are not held: an author may put the file they sent
there by hand (`markedup/rounds.py`), and no claim is checked against one.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import yaml

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project

if TYPE_CHECKING:
    from manuscript_guard.text.placeholders import Placeholder

#: The two fields of a round's note that hold its copy: each file's digest, and the digest
#: of all the note records of what was sent.
COPY, SEAL = "submitted_copy", "submitted_sha256"
#: The field that names the files a round was opened from, where it was from files.
FILES = "submitted_from"
#: What the seal is of.
RECORDED = ("submitted_files", "submitted_paragraphs", FILES, COPY)
#: The files a round is opened from, by suffix, each as `submitted_from` names its format.
WORD, LATEX_FILE = "word", "latex"
FORMATS = {".docx": WORD, ".tex": LATEX_FILE}
#: What `submitted_from` says of a file some of which could not be read.
IN_PART = "in_part"
#: How the two may part: the note was edited, or a file of the copy is gone or was edited.
RECORD, MISSING, CHANGED = "record", "missing", "changed"
#: Where the copy keeps each file of a LaTeX manuscript.
SOURCES = "sources"
#: What to do about a folder whose text is not the one a round records.
_OPEN_AGAIN = (
    "Where the round was opened on text already revised, set its points aside, delete it, and "
    "open it again with `manuscript-guard respond --open --sent <folder>`, and the `--from` it had."
)
#: The folder, as `paths` in `paper.yaml` names them, that fills a binding of each kind.
_FILLED_FROM = {"results": "results", "lit": "literature"}


class NotWhatWasSent(Exception):
    """Why no round can be given the copy a folder makes, in a sentence, and in others what
    to do about it (`way`)."""

    def __init__(self, why: str, way: str = _OPEN_AGAIN) -> None:
        super().__init__(why)
        self.way = way


@dataclass(frozen=True)
class Copy:
    """The copy of a manuscript as it is worked out, before anything is written: each file's
    bytes, and what to say where a part of it cannot be made."""

    files: dict[str, bytes]
    said: str | None = None

    def kept_in(self, folder: Path) -> Kept:
        digests = {name: _digest(data) for name, data in sorted(self.files.items())}
        return Kept(folder, digests, self.said)

    def write(self, folder: Path) -> Kept:
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in self.files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return self.kept_in(folder)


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
    return copy_of(sent).write(folder)


def copy_of(sent: Project) -> Copy:
    """The manuscript of `sent` as a round keeps it."""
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
    return Copy({name: text.encode("utf-8") for name, text in texts.items()}, said)


def _documents(sent: Project) -> tuple[tuple[tuple[str, str], ...], str | None]:
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_pack import written_documents
    from manuscript_guard.contracts import load_namespace

    namespace, results = load_namespace(sent)[:2]
    try:
        return written_documents(sent, namespace, results).documents, None
    except BuildError as exc:
        return (), f"the round keeps no copy of the LaTeX sources: {exc}"


class SentFile(NamedTuple):
    """A file the journal received: how the note names it, its text, and what of it could not be
    read, each in a sentence."""

    record: dict[str, Any]
    text: str
    unread: tuple[str, ...] = ()


def read_sent(path: Path) -> SentFile:
    """A Word document or a LaTeX source the journal received. `NotWhatWasSent` where it is
    neither, cannot be read, or inputs a file that is not there, whose sentences would all be
    taken for new ones."""
    from manuscript_guard.comparing.versions import Unreadable, latex_text, read_version

    form = FORMATS.get(path.suffix.lower())
    if form is None:
        raise NotWhatWasSent(
            f"{path.name} is neither a Word document nor a LaTeX source",
            "Give the .docx the journal received, or the .tex that starts the paper, beside the "
            "files it inputs; of a PDF, the document it was made from.",
        )
    from manuscript_guard.gates.as_sent import TYPED

    absent: list[str] = []
    unread: list[str] = []
    try:
        if form == LATEX_FILE:
            text, typed, absent, unread = latex_text(path)
            text = f"{text.replace(TYPED, ' ')}\n{TYPED}\n{typed}"
        else:
            text = read_version(path).text
    except Unreadable as exc:
        raise NotWhatWasSent(str(exc), "Give the file the journal received.") from None
    if absent:
        raise NotWhatWasSent(
            f"{path.name} is not whole there: {'; '.join(absent)}",
            "Put the files it inputs beside it, as they were sent, and run this again.",
        )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {"file": path.name, "format": form, "sha256": digest}
    return SentFile({**record, IN_PART: True} if unread else record, text, tuple(unread))


def copy_of_files(files: list[SentFile]) -> Copy:
    """The text of the files the journal received, as a round keeps it: one file each, in the
    order given."""
    return Copy({name: one.text.encode("utf-8")
                 for name, one in zip(_names(len(files)), files, strict=True)})  # fmt: skip


def _names(many: int) -> list[str]:
    """What the text of each file the journal received is kept as."""
    from manuscript_guard.gates.revision import PRINTED_COPY

    stem, dot, suffix = PRINTED_COPY.rpartition(".")
    return [PRINTED_COPY, *(f"{stem}-{at}{dot}{suffix}" for at in range(2, many + 1))]


def opened_from(document: dict[str, Any]) -> list[dict[str, Any]]:
    """The files a round was opened from, none where it was from the project."""
    return list(document.get(FILES) or [])


def as_files(
    project: Project, number: int, document: dict[str, Any]
) -> list[tuple[dict[str, Any], str]]:
    """Each file round `number` was opened from, as its note names it, with its text as the
    round keeps it. One whose text is lost is one that could not be read, as G13 says of it."""
    files, folder = opened_from(document), folder_of(project, number)
    found = []
    for record, name in zip(files, _names(len(files)), strict=True):
        path = folder / name
        found.append((record, read_text(path)) if path.is_file()
                     else ({**record, IN_PART: True}, ""))  # fmt: skip
    return found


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
    if not is_sealed(document) and not opened_from(document):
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
    held = _texts(project, number, document)
    return "\n\n".join(read_text(path) for path in held) if held else None


def keeps_text(project: Project, number: int, document: dict[str, Any]) -> bool:
    """Whether round `number` has a copy of the text for a quote to be looked for in, read or
    not: one that can no longer be read is a finding of G13's."""
    return bool(_texts(project, number, document))


def _texts(project: Project, number: int, document: dict[str, Any]) -> list[Path]:
    folder = folder_of(project, number)
    if is_sealed(document):
        named = [folder / name for name in document.get(COPY) or {} if name.endswith(".md")]
    else:
        named = sorted(folder.rglob("*.md"))
    return [path for path in named if path.is_file()]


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


def fills_its_values(sent: Project) -> None:
    """`NotWhatWasSent` where the manuscript of `sent` binds a value its own records do not
    hold: a folder without its `results/`, as where they are not in version control. The copy
    would keep the binding, which is read with today's value (G13), so that a claim that the
    result changed is refused. It is what `check` fails a paper for (`unresolved-binding`).

    Only a value is asked for: a table or a figure is placed by its binding in every copy, and
    the number of one is counted in the text."""
    from manuscript_guard.gates.revision import displays

    rendered = displays(sent)
    lacking = list(dict.fromkeys(
        one.ref for one in _bound(sent) if one.is_value and one.ref not in rendered))  # fmt: skip
    if not lacking:
        return
    kinds = dict.fromkeys(ref.split(".", 1)[0] for ref in lacking)
    where = " and ".join(_filled_from(sent, kind) for kind in kinds)
    raise NotWhatWasSent(
        f"its manuscript prints values that nothing there gives: {_some(lacking)}",
        f"Give the folder what its {where} held when the paper was sent, and run this again: a "
        f"checkout has it only if it was committed. `manuscript-guard check` in that folder says "
        f"what is wrong with a file that is there.",
    )


def _filled_from(sent: Project, kind: str) -> str:
    """What holds the values of the bindings of one kind, by the name it has in this paper."""
    if kind not in _FILLED_FROM:
        return "`authors.yaml`"  # a statement's (`statement.py`)
    folder = sent.path(_FILLED_FROM[kind])
    inside = folder.is_relative_to(sent.root)
    return f"`{(folder.relative_to(sent.root) if inside else folder).as_posix()}/`"


def _bound(sent: Project) -> list[Placeholder]:
    """Each binding of the manuscript, but those in a comment."""
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.placeholders import parse
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = sent.path("manuscript")
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.views import files

        return [one for file in files(folder) for one in file.placeholders]
    return [one for path in source_files(folder) for one in parse(read_text(path))[0]]


def _some(names: list[str]) -> str:
    more = len(names) - 5
    return ", ".join(names[:5]) + (f" and {more} more" if more > 0 else "")


def _anchored(document: dict[str, Any]) -> list[str]:
    """The paragraphs the note's points are on, each once."""
    points = [point for one in document["reviewers"] or [] if isinstance(one, dict)
              for point in one.get("points") or [] if isinstance(point, dict)]  # fmt: skip
    return list(dict.fromkeys(str(point["where"]) for point in points if point.get("where")))


def _holds_its_paragraphs(number: int, document: dict[str, Any], sent: Project) -> None:
    """`NotWhatWasSent` where the note's digest of a paragraph is not that of the paragraph in
    `sent`, whose files are the ones the note records: to seal it would be to say that the
    journal received it. Nothing tells a digest typed by hand from one of a round that was
    opened on revised text, or by a version that numbered paragraphs otherwise, so none is
    put right here. The same where a point is on a paragraph and the note has no digests:
    `respond --open --from` writes the two together."""
    from manuscript_guard.roundtrip import tagged_paragraphs

    recorded = document.get("submitted_paragraphs") or {}
    if not recorded:
        if named := _anchored(document):
            raise NotWhatWasSent(
                f"round {number} has a point on {_some(named)}, and no `submitted_paragraphs` "
                f"to say what was sent there",
                "Put the round's note back from version control, or take `where` out of the "
                "point: its claim is then held to the whole file.",
            )
        return
    held = {name: hashlib.sha256(entry[1].encode("utf-8")).hexdigest()
            for name, entry in tagged_paragraphs(sent).items()}  # fmt: skip
    differ = [name for name, digest in recorded.items() if held.get(name) != digest]
    if differ:
        raise NotWhatWasSent(
            f"round {number} records in `submitted_paragraphs` other text for {_some(differ)} "
            f"than that folder has there",
            "Where the note was edited, put it back from version control. Where the round was "
            "opened on text already revised, or by a version that numbered paragraphs "
            "otherwise, set its points aside, delete it, and open it again with "
            "`manuscript-guard respond --open --sent <folder>`, and the `--from` it had.",
        )


def give(project: Project, sent: Project) -> list[tuple[int, Kept]]:
    """Give each round whose note records the manuscript of `sent` its copy, and its note the
    record of it. `NotWhatWasSent` where no round's note does, or where one that does cannot
    be given it: every note is worked out before anything is written."""
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.revision import rounds

    found, refused = [], ""
    for number, note in rounds(project):
        document = read_structured(note)
        if not isinstance(document, dict) or "reviewers" not in document:
            continue
        if named := opened_from(document):
            refused = (f"round {number} was opened from {_some([one['file'] for one in named])} "
                       "and keeps the text of it")  # fmt: skip
            continue
        differ = not_as_recorded(document, sent)
        if differ or not document.get("submitted_files"):
            refused = (
                f"round {number} records other text for {', '.join(differ)}" if
                document.get("submitted_files") else f"round {number} records no digest of "
                "the manuscript sent, so nothing says which version that was"
            )  # fmt: skip
            continue
        found.append((number, note, document))
    if not found:
        raise NotWhatWasSent(refused)
    fills_its_values(sent)
    copy, notes = copy_of(sent), []
    for number, note, document in found:
        _holds_its_paragraphs(number, document, sent)
        held = sealed(document, copy.kept_in(folder_of(project, number)))
        notes.append((number, note, with_record(note, {COPY: held[COPY], SEAL: held[SEAL]})))
    given = []
    for number, note, written in notes:
        given.append((number, copy.write(folder_of(project, number))))
        note.write_bytes(written)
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
        f"the record of the copy cannot be added to it",
        "Write the note so, each setting at the start of a line of its own, and run this again.",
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
