"""G1: the submission pack on disk is of the paper as it is.

`build/submission/` is what a journal receives, and what is looked at to say what it received.
A word changed after `submit` made it, and `check --stage submission` named the document in
`build/` built from the earlier text and said nothing of the pack (2026-12-30).

A pack's MANIFEST.yaml says what it is of (`standing`): a digest of the manuscript's text, of the
values it prints, of the entries of the works it cites, of its figures' alternative texts, and of
what is printed in the authors' names (`approvals.front_digest`), and each picture its documents
hold. What is packed from a file of its own it lists with its checksum. So each part is held to
what `submit` would pack now, and named where it differs.

The values are held as they print, not by the files that hold them, which is where this and the
digest a build is stamped with (`review.document_digest`) part. An analysis run again on the same
data writes the time into its results, and a value recorded for a sentence not yet written goes in
the ledger: neither changes a word of the pack (round 1 of #1357). A sentence taken out takes its
value with it, and no result has changed: what is named is what the paper prints (its round 2).

A warning at submission, and no failure: `submit` refuses while a check fails, and it is what
makes the pack again. A note before, and once a revision is opened: the pack of the submission
before it is what the journal has, and the paper is to change.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.digests import sha256_of
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.said import say

GATE = "G1"
CODE = "pack-stale"
MANIFEST = "MANIFEST.yaml"
#: What the manifest gives as the journal where the paper names none.
NO_JOURNAL = "(none chosen)"
#: The answers to the reviewers, as the pack names them.
RESPONSE = "response-to-reviewers.md"
#: And the covering letter, in text: the Word document beside it is made of the same words.
COVERING = "covering-letter.md"

TEXT = say("the manuscript's text")
VALUES = say("the values it prints")
REFERENCES = say("the works it cites, as references.bib has them")
ALT = say("the figures' alternative texts")
FRONT = say("the title page, the CRediT statement or the declarations")
JOURNAL = say("the target journal")
#: What is packed from files of its own, named here only where it cannot be compared at all.
FIGURES = say("the figures")
RECORDS = say("the reporting checklists")
ANSWERS = say("the answers to the reviewers")
LETTER = say("the covering letter")
PICTURES = say("the pictures its documents hold")
FILES = say("the files it holds")

#: Where the manifest says what a document given to `submit` was built from, by the document's
#: own stamp, which is not what there is to build it from now.
BUILT_FROM = "built_from_sha256"
#: The Word documents packed beside the main one that the rest of the list does not speak for,
#: each with what it was built from. A supplement an earlier build made, left beside the document
#: that was given, went into the pack, which was called one of the paper as it is (#1394).
BESIDE = "beside"
#: The file beside a box's document that says what the box was built from. The two go together: a
#: new box beside the old record is taken for the old one.
RECORD = "record"
#: Whether `submit` built the document, was given it, or was given one with no record of what it
#: was built from. A plain `submit` puts a document of its own in the place of one that was given.
DOCUMENT = "document"
BUILT, GIVEN, UNSTAMPED = "built", "given", "given, and it does not say what it was built from"
#: The names `submit` packs a document of its own by.
_BUILT_NAMES = ("manuscript.docx", "manuscript.pdf")
#: Where it has the digest of the text, each file of it by its place (`_text`).
TEXT_OF = "text_sha256"
#: The files of the author's own, beside the `.tex` ones, that a LaTeX paper is set with.
_SET_WITH = {".sty", ".cls", ".clo", ".bst", ".bbx", ".cbx", ".lbx", ".dbx", ".def", ".cfg",
             ".ldf", ".fd", ".tikz", ".pgf"}  # fmt: skip

#: What a record no pack can be made from raises, as it is read or as its parts are.
_UNREADABLE = (ContractError, OSError, UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError,
               AttributeError)  # fmt: skip


def standing(project: Project, *, given: Path | None = None) -> dict[str, Any]:
    """What a pack made now is of, for its manifest. `given` is the document `submit --document`
    packs as it is: where it was built from other sources than there are, it is of those."""
    from manuscript_guard.approvals import front_digest
    from manuscript_guard.gates.review import manuscript_digest, stamp_holds

    front = {"front_sha256": front_digest(project)}
    stamp = None if given is None else _stamp(given)
    was = {DOCUMENT: BUILT if given is None else UNSTAMPED if stamp is None else GIVEN}
    if stamp is not None and not stamp_holds(project, stamp):
        return {**was, BUILT_FROM: stamp, **front}
    pictures = _read(_drawn, project)
    return {
        **was,
        "manuscript_sha256": manuscript_digest(project),
        **{name: said for name, _part, digest in _PRINTED
           if (said := _read(digest, project)) is not None},
        **front,
        **({} if pictures is None else {
            "pictures": [{"file": name, "sha256": its} for name, its in sorted(pictures.items())]}),
    }  # fmt: skip


def beside(project: Project, of: dict[str, Any], supplements: Iterable[Path],
           boxes: Iterable[Path]) -> dict[str, Any]:  # fmt: skip
    """For the manifest of a pack that is `of` what `standing` says: the documents packed beside
    the main one that are to be held to what they were built from, each on its own. All are, where
    the main one is of other sources than there are, since the list then says of the paper only what
    that one is of. A PDF is the compile's own, made as the pack is."""
    from manuscript_guard.build.document import SOURCE_STAMP
    from manuscript_guard.gates.review import stamp_holds

    boxes = list(boxes)
    records = [*((one, _stamp) for one in supplements), *((one, _stamp_beside) for one in boxes)]
    stamps = [(one.name, read(one)) for one, read in records if one.suffix.lower() == ".docx"]
    of_boxes = {box.name: box.name + SOURCE_STAMP for box in boxes}
    held = [{"file": name, **({} if stamp is None else {BUILT_FROM: stamp}),
             **({RECORD: of_boxes[name]} if stamp is not None and name in of_boxes else {})}
            for name, stamp in stamps
            if BUILT_FROM in of or not stamp_holds(project, stamp)]  # fmt: skip
    return {BESIDE: held} if held else {}


def check_pack(project: Project, stage: str) -> Report:
    """`pack-stale` where a pack is there and any part of it is of an earlier version."""
    path = project.path("build") / "submission" / MANIFEST
    if not path.is_file():
        return Report()
    try:
        held = read_structured(path)
    except (ContractError, OSError):
        return Report()  # it says nothing of what the pack is of
    if not isinstance(held, dict):
        return Report()
    return said_stale(project, held, held_to(project, held).changed, stage)


def for_this_submission(project: Project, held: dict[str, Any]) -> bool:
    """Whether the pack `held` is the manifest of was made for the submission a pack made now
    would be for, and not for one before it, which the journal has."""
    from manuscript_guard.build.submission import submission_named

    named = submission_named(project)
    return held.get("submission", named) == named


def said_stale(project: Project, held: dict[str, Any], changed: list[str], stage: str) -> Report:
    """What is said where a pack is not of the paper as it is, `changed` being the parts."""
    from manuscript_guard.policy import SUBMISSION

    if not changed:
        return Report()
    hint, _values = made_again(project, held, changed)
    return Report((
        Finding(
            gate=GATE,
            code=CODE,
            severity=WARN if stage == SUBMISSION and for_this_submission(project, held) else INFO,
            message=say(
                "the submission pack is of an earlier version of the paper: what has changed "
                "since is {changed}",
                changed=changed,
            ),
            path=project.path("build") / "submission" / MANIFEST,
            hint=hint,
        ),
    ))  # fmt: skip


def made_again(project: Project, held: dict[str, Any], changed: Sequence[str]
               ) -> tuple[str, dict[str, Any] | None]:  # fmt: skip
    """The command that makes this pack again, and the values of its arguments, None where no
    `submit` alone does. A plain `submit` puts a Word pack in the place of a Markdown paper's
    LaTeX one, and builds a document without what a co-author wrote in the one that was given.
    That one is packed again only while nothing of the paper has `changed`: it would be called a
    pack of the paper as it is now. Where all that has is a document packed beside it, that one
    alone is to be another."""
    from manuscript_guard.text.reader import LATEX, manuscript_format

    names = _listed(held.get("files"))
    latex = any(name.startswith("latex/") for name in names)
    # A list from before it said so is known by the document's name alone.
    given = (held[DOCUMENT] != BUILT if DOCUMENT in held
             else not latex and next(iter(names), "") not in _BUILT_NAMES)  # fmt: skip
    left = [name for name, stamp in _beside(held) if _source(name) in changed]
    if left and len(left) == len(changed):
        return _without_the_old(_with_records(held, left), given), None
    if (BUILT_FROM in held or given) and changed:
        return say("what was written in the document that was packed has to be taken into the "
                   "manuscript, as `manuscript-guard import` does of one that `build` made, and "
                   "`manuscript-guard submit` then makes the pack again, in place of this one: "
                   "keep a copy first if this is the one the journal has"), None
    if given:
        return say("`manuscript-guard submit --document` with the document that was given makes it "
                   "again, in place of this one: keep a copy first if this is the one the journal "
                   "has. `manuscript-guard submit` alone builds another document, without what was "
                   "written in that one"), None
    if latex and manuscript_format(project.path("manuscript")) != LATEX:
        return say("`manuscript-guard submit --latex` makes it again, in place of this one: keep a "
                   "copy first if this is the one the journal has"), {"latex": True}
    return say("`manuscript-guard submit` makes it again, in place of this one: keep a copy first "
               "if this is the one the journal has"), {}


def _with_records(held: dict[str, Any], left: list[str]) -> list[str]:
    """These documents, each box with the record that goes with it."""
    records = {str(one["file"]): str(one[RECORD]) for one in held[BESIDE] if RECORD in one}
    return [one for name in left for one in (name, records.get(name)) if one]


def _without_the_old(left: list[str], given: bool) -> str:
    """What makes the pack again where the documents `left` of an earlier version are all that is
    wrong with it."""
    if given:
        return say("`manuscript-guard build` makes {documents} of the paper as it is: with what it "
                   "makes beside the document that was given, in place of what is there, "
                   "`manuscript-guard submit --document` makes the pack again, in place of this "
                   "one: keep a copy first if this is the one the journal has. What somebody wrote "
                   "in the earlier version has to be taken into the manuscript first",
                   documents=left)  # fmt: skip
    return say("no build wrote {documents} again: with that out of the build folder, "
               "`manuscript-guard submit` makes the pack again, in place of this one: keep a copy "
               "first if this is the one the journal has", documents=left)  # fmt: skip


@dataclass(frozen=True)
class Held:
    """A pack held to the paper as it is: the parts that would be packed otherwise now, and those
    nothing can be said of, since its manifest does not give them, or they cannot be read now."""

    changed: list[str]
    untold: list[str]


def held_to(project: Project, held: dict[str, Any]) -> Held:
    """The pack `held` is the manifest of, held to what would be packed now."""
    from manuscript_guard.approvals import front_digest
    from manuscript_guard.gates.review import document_digest, manuscript_digest, stamp_holds

    now = document_digest(project)
    source = _source(next(iter(_listed(held.get("files"))), ""))
    if BUILT_FROM in held:
        # Of which part an earlier build's document is older, its stamp does not say.
        text = [] if stamp_holds(project, held[BUILT_FROM]) else [
            (source, held[BUILT_FROM], now)]  # fmt: skip
    else:
        # A pack made before its manifest had more has the text's digest alone.
        text = [] if TEXT_OF in held else [
            (TEXT, held.get("manuscript_sha256"), manuscript_digest(project))]  # fmt: skip
        text += [(part, held.get(name), _read(digest, project) if name in held else None)
                 for name, part, digest in _PRINTED if name != TEXT_OF or name in held]  # fmt: skip
        # Packed as it was given, it may be of any text. A list from before this does not say.
        text += [] if held.get(DOCUMENT) in (BUILT, GIVEN) else [(source, None, None)]
    parts = (
        *text,
        *((_source(name), stamp, now) for name, stamp in _beside(held)
          if not stamp_holds(project, stamp)),
        (FRONT, held.get("front_sha256"), front_digest(project)),
        (JOURNAL, held.get("journal"), project.target_journal or NO_JOURNAL),
    )
    files = _files_held_to(project, held)
    return Held(
        [*(part for part, then, today in parts if None not in (then, today) and then != today),
         *files.changed],
        [*(part for part, then, today in parts if None in (then, today)), *files.untold],
    )  # fmt: skip


def _source(document: str) -> str:
    return say("what {document} was built from", document=document)


def _beside(held: dict[str, Any]) -> list[tuple[str, str | None]]:
    """Each document the list says is to be held on its own, and what it was built from."""
    entries = held.get(BESIDE)
    return [(str(one["file"]), one.get(BUILT_FROM)) for one in
            (entries if isinstance(entries, list) else [])
            if isinstance(one, dict) and "file" in one]  # fmt: skip


def _listed(entries: object) -> dict[str, Any]:
    """The checksum of each file a list of the manifest names."""
    if not isinstance(entries, list):
        return {}
    return {str(one["file"]): one.get("sha256") for one in entries
            if isinstance(one, dict) and "file" in one}  # fmt: skip


def _files_held_to(project: Project, held: dict[str, Any]) -> Held:
    """Of the files a pack holds as they are, on their own or in its documents, what is another
    now, gone or new. The documents are the text's, which is held above. A kind that cannot be
    read now is passed over: the gate that reads it says why, and `submit` stops at it."""
    then = _listed(held.get("files"))
    if then:
        found = Held([], [])
        for part, is_one, packed_now in ((FIGURES, _is_figure, _figures),
                                         (RECORDS, _is_record, _records),
                                         (ANSWERS, RESPONSE.__eq__, _answers),
                                         (LETTER, COVERING.__eq__, _covering)):  # fmt: skip
            listed = {name: its for name, its in then.items() if is_one(name)}
            found = _differ(found, part, listed, _read(packed_now, project))
    else:
        found = Held([], [FILES])  # no pack is empty: one without does not say what it holds
    pictures = _listed(held["pictures"]) if "pictures" in held else None
    return _differ(found, PICTURES, pictures, _read(_drawn, project))


def _differ(found: Held, part: str, then: dict[str, Any] | None,
            today: dict[str, str] | None) -> Held:  # fmt: skip
    """`found`, and each file of this part that is another now, gone or new; or the part itself,
    where there is nothing to compare."""
    if then is None or today is None:
        return Held(found.changed, [*found.untold, part])
    return Held([*found.changed, *sorted(name for name in {*then, *today}
                                         if then.get(name) != today.get(name))],
                found.untold)  # fmt: skip


def _read(part: Callable[[Project], Any], project: Project) -> Any:
    """A part of the paper as it is, None where what holds it cannot be read."""
    try:
        return part(project)
    except _UNREADABLE:
        return None


def _stamp(document: Path) -> str | None:
    """What a Word document says it was built from; None where it does not say."""
    from manuscript_guard.roundtrip import RoundTripError, stamp_of

    try:
        return stamp_of(document)
    except RoundTripError:
        return None


def _stamp_beside(box: Path) -> str | None:
    """What a box's document was built from: the build writes that in a file beside it, and nothing
    in it (`build/document._stamp_source`), so that one copied elsewhere alone does not say."""
    from manuscript_guard.build.document import SOURCE_STAMP

    try:
        with box.with_name(box.name + SOURCE_STAMP).open("rb") as record:
            said = record.read(4096).split()
    except OSError:
        return None
    return said[0].decode("utf-8", "replace") if said else None


def _digest(printed: object) -> str:
    said = json.dumps(printed, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(said.encode("ascii")).hexdigest()


def _text(project: Project) -> str:
    """Each file of the manuscript by its place, since one moved to `supplementary/` is of
    another document, and those of the author's own that a LaTeX paper is set with."""
    from manuscript_guard.gates.review import file_digests
    from manuscript_guard.text.reader import LATEX, manuscript_format

    root = project.path("manuscript")
    own = {path.relative_to(root).as_posix(): sha256_of(path) for path in root.rglob("*")
           if path.suffix.lower() in _SET_WITH and path.is_file()}  # fmt: skip
    return _digest(file_digests(project) | (own if manuscript_format(root) == LATEX else {}))


def _values(project: Project) -> str:
    """Each value and each table the manuscript's files place, as it prints."""
    from manuscript_guard import statement
    from manuscript_guard.build.assemble import render_table
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.text.reader import bound_files

    namespace, results, _literature, _report = load_namespace(project)
    printed: dict[str, str | None] = {}
    for placeholder in (one for bound in bound_files(project) for one in bound.placeholders):
        if placeholder.ref == statement.REF:
            # Without the sentence that names the toolkit's version, as `document_digest` has it.
            printed[placeholder.ref] = statement.said_by(project)
        elif placeholder.is_value:
            value = namespace.get(placeholder.ref)
            printed[placeholder.ref] = None if value is None else value.display
        elif placeholder.namespace == "table":
            table = results.tables.get(placeholder.key)
            printed[placeholder.ref] = None if table is None else render_table(table)
    return _digest(printed)


def _references(project: Project) -> str:
    """The entry of each work the paper cites, as `references.bib` has it, with those it takes
    fields from; every entry where the paper prints them all."""
    from manuscript_guard.build.latex_pack import _cut
    from manuscript_guard.gates.citations import BIB_FILE
    from manuscript_guard.gates.printed_entries import prints_every_entry
    from manuscript_guard.text.reader import citation_uses

    path = project.path("literature") / BIB_FILE
    held = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    cited = None if prints_every_entry(project) else {
        use.citekey for use in citation_uses(project)}  # fmt: skip
    return _digest(_cut(held, cited))


def _alternative_texts(project: Project) -> str:
    """Each figure's, as the build writes it in the picture and `submit` in `alt-text.md`."""
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.figure_alt import alt_texts, printed_alt

    namespace = load_namespace(project)[0]
    return _digest([[name, printed_alt(raw, namespace)] for name, _file, raw in alt_texts(project)])


#: What of the paper is held by a digest of what it prints: its name in the manifest, what it is
#: called where it has changed, and the digest.
_PRINTED: tuple[tuple[str, str, Callable[[Project], str]], ...] = (
    (TEXT_OF, TEXT, _text),
    ("values_sha256", VALUES, _values),
    ("references_sha256", REFERENCES, _references),
    ("alternative_texts_sha256", ALT, _alternative_texts),
)


def _is_figure(name: str) -> bool:
    return name.startswith("figures/")


def _is_record(name: str) -> bool:
    return name.startswith(("checklist-", "scale-")) and name.endswith(".yaml")


def _figures(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import figures_sent

    return {name: sha256_of(path) for name, path in figures_sent(project)}


def _drawn(project: Project) -> dict[str, str]:
    """Each picture the documents hold that is no file of the pack's own, by its path from the
    project's root: one placed from another folder, or in a format `figures_sent` leaves."""
    from manuscript_guard.build.assemble import find_figure
    from manuscript_guard.build.submission import figures_sent
    from manuscript_guard.gates.figure_files import _placed
    from manuscript_guard.gates.placed_figures import _named, pictures_placed

    root = project.root.absolute()
    bound = [find_figure(project, name) for name, _supplementary in _placed(project)]
    drawn = {_named(path.absolute(), root): path for path in bound if path is not None}
    apart = {path.resolve() for _name, path in figures_sent(project)}
    return {name: sha256_of(path) for name, path in {**drawn, **pictures_placed(project)}.items()
            if path.resolve() not in apart}  # fmt: skip


def _records(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import checklists_sent

    return {name: sha256_of(path) for name, path in checklists_sent(project)}


def _answers(project: Project) -> dict[str, str]:
    from manuscript_guard.build.submission import response_letter

    return _of_a_text(RESPONSE, response_letter(project))


def _covering(project: Project) -> dict[str, str]:
    from manuscript_guard.build import covering

    return _of_a_text(COVERING, covering.text(project))


def _of_a_text(name: str, text: str | None) -> dict[str, str]:
    return {} if text is None else {name: hashlib.sha256(text.encode("utf-8")).hexdigest()}
