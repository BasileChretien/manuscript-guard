"""G11 — the manuscript has been read by people qualified to object to it.

Every other gate checks a property of the text. This one checks that somebody competent
disagreed with it, or failed to, on the record.

The same bargain as the figure review and the literature attestation, and it is worth being
explicit about the limit before describing the mechanism: **this cannot tell you a review
was any good.** It verifies that a panel was assembled and written down, that each member
produced a record covering their remit, that the records apply to the manuscript as it now
stands, and that every major finding was answered — resolved, or overridden with a reason.
A reviewer who writes "looks fine" satisfies the gate and helps nobody.

Two design points carry most of the value.

**The panel is recorded, not improvised.** A panel's composition decides what it can see;
three methodologists will not notice that the clinical framing is wrong. Writing down who
was asked and why makes the gaps visible while there is still time to fill them.

**The second panel is blinded by default.** A second round that reads the first round's
report inherits its blind spots, which is the one thing a second panel exists to avoid.

Severity depends on what is being built. An author mid-draft should be able to produce a
document to read; the version that goes to a journal should not have unanswered major
findings. So the gate warns during ordinary work and fails for a submission build.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report, cut
from manuscript_guard.gates.panel_names import misnamed_in, panels_in
from manuscript_guard.said import anded, in_turn, ours, say
from manuscript_guard.text.reader import manuscript_files

GATE = "G11"
REVIEW_DIR = "review"
DEFAULT_ROUNDS_REQUIRED = 2
#: From the most lenient to the strictest, in the vocabulary a journal uses.
VERDICT_ORDER = ("pass", "minor-revision", "major-revision", "reject")


def _bytes(path: Path) -> bytes:
    """A manuscript file's bytes, and none of a folder named like a source
    (`manuscript/notes.md/`): the gates that read text fail for it by name, and the digest
    raised `PermissionError` on Windows and `IsADirectoryError` elsewhere, which G11 gave as
    its own and `review` stopped on (F16 of the Known-gaps triage)."""
    return b"" if path.is_dir() else path.read_bytes()


def manuscript_digest(project: Project) -> str:
    """A digest of the manuscript source, so a review can be tied to what it read."""
    digest = hashlib.sha256()
    for path in manuscript_files(project):
        digest.update(path.name.encode("utf-8"))
        digest.update(_bytes(path))
    return digest.hexdigest()


def file_digests(project: Project) -> dict[str, str]:
    """One digest per manuscript file, so a record can say what it actually read.

    Keyed by the path relative to `manuscript/`, not by filename. `source_files` walks
    subdirectories — that is a documented feature — and keying on `path.name` collapsed two
    files sharing a name into one dict entry. The loser vanished not only from
    `file_sha256` but from the set `review-uncovered` subtracts from, so a whole file could
    be unreviewed while the round reported complete. Splitting a paper into per-section
    folders, or two co-authors each writing a `results.md`, is enough to trigger it.
    """
    root = project.path("manuscript")
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(_bytes(path)).hexdigest()
        for path in manuscript_files(project)
    }


def stale_files(recorded: dict, project: Project) -> list[str]:
    """Of the files a record says it read, which have changed or gone.

    `manuscript_digest` hashes every byte of every file, and `review-stale` is a hard
    failure at submission — so removing one comma from the Discussion invalidated both
    completed panel rounds, including the biostatistician's read of the Methods.
    Copy-editing is the last thing anyone does to a paper, which put the harshest failure
    in the toolkit at the worst possible moment.

    So a record may list the files it read, and is judged on those alone. That is scoping,
    not leniency: it only holds because `review-uncovered` separately refuses to call a
    round complete while some manuscript file is in nobody's list. Without that companion
    check this would be a way to review one file and pass.

    Empty when the record lists nothing — an older record falls back to the
    whole-manuscript comparison its writer intended, rather than being silently treated as
    current.
    """
    if not isinstance(recorded, dict) or not recorded:
        return []
    current = file_digests(project)
    return sorted(
        name for name, digest in recorded.items() if current.get(name) != digest
    )


def document_digest(project: Project, *, attested: bool = True) -> str:
    """Everything that decides what a built document says: the prose *and* the results.

    `manuscript_digest` covers `manuscript/*.md`, which is what a reviewer read — and it is
    the wrong question for a built `.docx`, because in this toolkit the numbers in the
    document come from `results/`, not from the prose. Stamping a build with the manuscript
    digest alone meant the ordinary workflow slipped through: re-run the analysis on new
    data, leave the sentences untouched, and the stamp still matched while the document
    showed the old number. An adversarial review walked an ROR from 3.84 to 28.80 with
    `check --submission` reporting nothing.

    Cheap enough to recompute on every `check`: the fragments are already loaded, and their
    sidecars are 64 bytes each.

    Without `attested`, the digest as it was before it held the values a person attests, which
    is what a file made before then carries (`stamp_holds`).
    """
    digest = hashlib.sha256()
    digest.update(manuscript_digest(project).encode("ascii"))

    results = project.path("results")
    if results.exists():
        for path in sorted(results.glob("*.json")):
            digest.update(path.name.encode("utf-8"))
            digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))

    # The ledger *and* the bibliography. An offline build runs citeproc over
    # `references.bib`, so the formatted citations — author names, year, title — are baked
    # into the .docx from that file. Leaving it out meant editing a reference's authors
    # changed what the document says while the stamp still matched: the same slip this
    # function was written to close, for the one input it forgot.
    for name in ("ledger.yaml", "references.bib"):
        path = project.path("literature") / name
        if path.exists():
            digest.update(name.encode("utf-8"))
            digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))

    # The values a person attests, which the paper prints as it does the ledger's: one corrected
    # in `attested.yaml` left the document and every approval of it current (2026-12-30). Each by
    # its key and as it prints, not the file's bytes, since the person may sign an entry after a
    # co-author has approved, and a name prints nowhere. Only where there is one, so that a
    # project without keeps the stamps and the approvals it had.
    from manuscript_guard.contracts.literature import attested_as_printed

    values = attested_as_printed(project.path("literature")) if attested else []
    if values:
        digest.update(b"attested:")
        digest.update(hashlib.sha256(json.dumps(values).encode("ascii")).hexdigest()
                      .encode("ascii"))  # fmt: skip

    # Each bound figure's alternative text, which the build writes into its picture from the
    # figure's guard file (`gates/figure_alt.py`). Only where there is one, so a project
    # without keeps the stamp it had. Not a figure placed the ordinary way: the build writes
    # no guard file's text into it, and the document is the same with or without (round 1
    # of #630). A manuscript file that cannot be read places no
    # figure here: G0 says why.
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.gates.figure_alt import alt_texts

    try:
        alts = alt_texts(project, bound_only=True)
    except ContractError:
        alts = []
    for name, _sidecar, raw in alts:
        digest.update(f"alt:{name}".encode())
        digest.update(hashlib.sha256(raw.encode("utf-8")).hexdigest().encode("ascii"))

    # The AI-use statement, where the manuscript places the binding: the build writes it from
    # authors.yaml and the records of models at work, neither of which is here otherwise
    # (round 1 of #893). Only where it is placed, as the alternative texts.
    from manuscript_guard.statement import said_by

    said = said_by(project)
    if said is not None:
        digest.update(b"statement:")
        digest.update(hashlib.sha256(said.encode("utf-8")).hexdigest().encode("ascii"))
    return digest.hexdigest()


def stamp_holds(project: Project, stamp: str | None) -> bool:
    """Whether a document stamped `stamp` was built from the manuscript as it stands, as far as
    the stamp can say. One from before the values of `attested.yaml` were in the digest says
    nothing of them and is held to the rest: it is for the file a journal or a co-author has,
    which keeps the stamp it was sent with (round 1 of #1389). A document in `build/` and an
    approval are held to the whole digest: either can be made again."""
    return stamp is not None and (
        stamp == document_digest(project) or stamp == document_digest(project, attested=False))


#: The fields of a finding that are the reader's, with its `ask` where it has one, which is
#: sealed only there (`reading_digest`). The author answers a finding in the others
#: (`resolution`, `resolved_on`, `overridden`, `overridden_by`), and those stay out of the
#: seal.
READER_FINDING_FIELDS = ("id", "severity", "where", "finding")
#: The reader's fields a finding may leave out, sealed only where it has them, so that a
#: record sealed before a finding could have one keeps its seal.
SEALED_WHERE_GIVEN = ("ask", "edits", "missing", "quote")


def reading_digest(document: dict) -> str:
    """SHA-256 of what the reader of a review record wrote, as `reading_sha256` holds it.

    The verdict, the summary, the rejection tests, and each finding's id, severity, place
    and words, in their order. A major finding binds until it is answered, and before this
    a filed reading could be made to stop binding by turning its `major` into `minor`, by
    rewording it or by deleting it, with nothing in `check` to say so. The answers are left
    out, so answering a finding is not an edit of the reading. So are the digests of what
    was read: `file_sha256` is trimmed by hand when a reader read only some files. What was
    found of the findings' quotes when the reading was filed (`quotes`) is in it where it is
    given: a finding made anchored by hand is an edit of the reading.

    Serialised as `checking/items.py` serialises an item, so the same words digest the same
    on any machine whatever the YAML around them looks like.
    """
    core = {
        "verdict": document.get("verdict"),
        "summary": document.get("summary"),
        "rejection_tests": document.get("rejection_tests"),
        "findings": [
            # What a finding asks is the reader's too, and sealed where it is said: only
            # there, so that every record sealed before findings could ask keeps its seal.
            # So are the edits it suggests, which become tracked changes in the author's
            # document under the reader's name.
            {field: finding.get(field) for field in READER_FINDING_FIELDS}
            | {field: finding[field] for field in SEALED_WHERE_GIVEN if field in finding}
            for finding in document.get("findings") or []
        ],
    }
    if "quotes" in document:
        # Only where it is given, so that every record sealed before quotes were checked
        # keeps its seal (D1.4).
        core["quotes"] = document["quotes"]
    canonical = json.dumps(core, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def review_root(project: Project) -> Path:
    return project.root / REVIEW_DIR


def panel_path(project: Project, round_number: int) -> Path:
    return review_root(project) / f"panel-{round_number}.yaml"


def round_dir(project: Project, round_number: int) -> Path:
    return review_root(project) / f"round-{round_number}"


def reading_slug(reader: str) -> str:
    """A reader's name as the part of a file name: `openai/gpt-x.1` is `openai-gpt-x-1`.

    Letters, digits and the marks that belong to them are kept, in any script, lower-cased
    and composed; every run of anything else is one hyphen. Empty for a name with no letter
    or digit in it, which names no file.

    The marks matter: in scripts that write vowels as marks on a consonant, two names can
    differ in nothing else, and dropping them made two people one file. Composing matters
    because some file systems store a name decomposed, and the same name must make the same
    file wherever the project is checked out.

    This form is also how the gate knows a reader. The panel's `Dr. Tanaka` and a reading
    filed as `Dr Tanaka` are the same file, so they are the same reader: matched letter for
    letter, the gate asked for a file that existed and `review --record` refused to write it.
    """
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFC", reader).lower())
    kept = "".join(
        char if char.isalnum() or unicodedata.category(char).startswith("M") else "-"
        for char in text
    )
    return re.sub("-+", "-", kept).strip("-")


def reading_word(reader: str) -> str:
    """A reader's name as it is typed after `--reading` in a command a message prints.

    As written, bare or between double quotes, where bash, PowerShell and cmd all read it so
    (`shell_words.word`). Otherwise the name its reading is filed under, `dr-bob-smith` for
    `Dr "Bob" Smith`, which every shell reads bare: `--seal` finds the reading by that name,
    and `--record` writes the panel's spelling of the reader it names. So is a name that opens
    with a hyphen, `bob` for `-bob`, which argparse may take for an option after `--reading`:
    it took `-bob` for one, though not `-1` or `-Dr Tanaka` (round 1 of #1082). A name with
    no letter or digit names no reading, and is given as bash would quote it.
    """
    import shlex

    from manuscript_guard import shell_words

    written = None if reader.startswith("-") else shell_words.word(reader)
    return written or reading_slug(reader) or shlex.quote(reader)


def reading_path(
    project: Project, round_number: int, reviewer: str, reader: str | None = None
) -> Path:
    """Where one reading of a remit is filed.

    A remit can be read more than once, by several models or by a model and a person. The
    plain `<reviewer>.yaml` is the reading nobody named, which is every record written before
    readings had names. A named reading sits beside it as `<reviewer>.<reader>.yaml`. A
    reviewer's id cannot hold a dot, so the first dot always ends it.
    """
    name = reviewer if reader is None else f"{reviewer}.{reading_slug(reader)}"
    return round_dir(project, round_number) / f"{name}.yaml"


def files_beside(directory: Path, reviewer: str) -> dict[str, list[Path]]:
    """The files beside a reviewer's record, by the name each is filed under.

    `<reviewer>.<name>.yaml`, files only, the name composed and lower-cased as a reader's
    is, so a file stored decomposed, or in another case, is found under the same name. Two
    files under one name is possible on a file system that tells them apart, and is the
    caller's to report.
    """
    found: dict[str, list[Path]] = {}
    for path in sorted(directory.glob(f"{reviewer}.*.yaml")):
        if path.is_file():
            name = path.name[len(reviewer) + 1 : -len(".yaml")]
            name = unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).lower())
            found.setdefault(name, []).append(path)
    return found


def panels(project: Project) -> list[tuple[int, Path]]:
    """The rounds of the review, each with the file of its panel."""
    return panels_in(review_root(project))


@dataclass(frozen=True)
class Open:
    #: The reviewer, and the reader in brackets when the reading has one.
    reviewer: str
    finding_id: str
    text: str
    #: The file of the reading, and the finding's place in it: no rule says that ids differ.
    path: Path
    place: int
    #: What the finding asks the authors to do, where the reader said.
    ask: str | None = None
    #: Whether its quote was found in none of what its reader read, or a model gave none.
    unanchored: bool = False


@dataclass(frozen=True)
class _Filed:
    """One reading of a remit that counts: it fits the schema and is filed as itself."""

    path: Path
    reader: str | None
    document: dict

    def who(self, reviewer: str) -> str:
        return reviewer if self.reader is None else f"{reviewer} [{self.reader}]"


def _misfiled(filed_as: str, reviewer: str, number: int, document: dict) -> str | None:
    """Why a reading is not what its file name says it is, or None when it is.

    The file name is how a reader the panel names is looked for. A record under one reader's
    name that says another's inside is one reading standing in for two, and the same goes
    for a record copied from another remit or another round.
    """
    reader = document.get("reader")
    if not reader:
        return say("names no reader")
    if reading_slug(str(reader)) != filed_as:
        return say(
            "says its reader is {reader}, whose reading is filed as {file}",
            reader=reader,
            file=f"{reviewer}.{reading_slug(str(reader))}.yaml",
        )
    if document["reviewer"] != reviewer:
        return say("says it is {name}'s remit", name=document["reviewer"])
    if document["round"] != number:
        return say("says it is of round {round}", round=document["round"])
    return None


def _named_reading(
    path: Path, filed_as: str, reviewer: str, number: int, severity: str
) -> tuple[_Filed | None, Report]:
    """The reading the panel asks for under this name, or what is wrong with the file.

    The panel names the reader, so this file is that reader's reading whatever it holds,
    and anything that stops it being read is a failure: its findings cannot be counted, the
    unanswered ones included. A reading is edited by hand, to answer its findings, and
    `resolution: Fixed: it now says reporting` is not YAML.
    """
    try:
        document = read_structured(path)
    except (ContractError, OSError, ValueError, RecursionError):
        return None, Report().with_findings(
            Finding(
                gate=GATE,
                code="reading-unreadable",
                message=say(
                    "round {number}: {file} cannot be read as a review record",
                    number=number,
                    file=path.name,
                ),
                path=path,
                hint="the panel asks for this reading, and while it cannot be parsed nothing "
                "in it is counted, its unanswered findings included. It must be UTF-8 YAML; "
                "a value that holds a colon and a space needs quotes: "
                "resolution: 'Fixed: it now says reporting'",
            )
        )
    schema_report = validate(document, "review", path, gate=GATE)
    if not schema_report.ok or not isinstance(document, dict):
        return None, schema_report
    why = _misfiled(filed_as, reviewer, number, document)
    if why is not None:
        return None, schema_report.with_findings(
            Finding(
                gate=GATE,
                code="reading-misfiled",
                severity=severity,
                message=say("round {number}: {file} {why}", number=number, file=path.name, why=why),
                path=path,
                hint="a reading is filed as <reviewer>.<reader>.yaml and says the same "
                "inside. It is not counted until it does; a reading by another reader is "
                "another record "
                "(`manuscript-guard review --record <reviewer> --reading <reader>`)",
            )
        )
    return _Filed(path, str(document["reader"]), document), schema_report


def _readings(
    project: Project,
    number: int,
    reviewer: dict,
    severity: str,
    *,
    unreadable: list[Path] | None = None,
) -> tuple[list[_Filed], Report, bool]:
    """Every reading of one remit that counts, what is wrong with the rest, and whether the
    remit is unfinished.

    **The panel says who reads.** A remit is read by the reviewer's plain record, and by
    each reader its panel entry lists under `readers`, whose reading is the file named for
    that reader. Nothing else beside the record is a reading, and nothing else is opened.

    Two review rounds of this gate each found a reading that dropped out of a round without
    a failure, because the gate decided from a file's contents whether it was a reading: one
    that stopped parsing was taken for a note, then one saved in UTF-16 was, and a note in
    another code page took the gate down. The author chose to stop guessing. Which files are
    readings is written in the panel, by `review --record --reading` when it files one, and
    a file the panel does not name is reported and left unread.

    `unreadable`, where it is given, takes the reviewer's plain record when it cannot be
    parsed, and the readings beside it are read all the same: what the submission manifest
    lists of the overrides (`overrides`). Where it is not, such a record stops the gate.
    """
    name = reviewer["id"]
    directory = round_dir(project, number)
    report = Report()
    filed: list[_Filed] = []
    unfinished = False

    # The reviewer's own record, read as it always was: one that cannot be parsed stops the
    # gate, and its `reviewer` and `round` are not compared with its place.
    plain = directory / f"{name}.yaml"
    refused = False
    if plain.exists():
        try:
            document = read_structured(plain)
        except ContractError:
            if unreadable is None:
                raise
            unreadable.append(plain)
            refused = unfinished = True
        else:
            schema_report = validate(document, "review", plain, gate=GATE)
            report = report.merge(schema_report)
            if schema_report.ok and isinstance(document, dict):
                filed.append(_Filed(plain, None, document))
            else:
                refused = unfinished = True

    expected = [str(reader) for reader in reviewer.get("readers") or ()]
    asked: dict[str, str] = {}
    for reader in expected:
        known = reading_slug(reader)
        if not known:
            unfinished = True
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="reading-missing",
                    severity=severity,
                    message=say(
                        "round {number}: {name} has no reading by {reader}",
                        number=number,
                        name=name,
                        reader=reader,
                    ),
                    path=panel_path(project, number),
                    context=cut(reviewer["remit"], 140),
                    hint="a reader's name needs a letter or a digit: it names the file the "
                    "reading is filed in. Give this reader a name in the panel",
                )
            )
        elif known in asked:
            # One file cannot hold two readings, so one reading would answer for both.
            unfinished = True
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="duplicate-reader",
                    severity=severity,
                    message=say(
                        "round {number}: {name}'s readers {asked} and {reader} "
                        "would both be filed as {file}",
                        number=number,
                        name=name,
                        asked=asked[known],
                        reader=reader,
                        file=f"{name}.{known}.yaml",
                    ),
                    path=panel_path(project, number),
                    hint="a reader is known by the letters and digits of its name. Name "
                    "these two so that they differ in those, or list the reader once",
                )
            )
        else:
            asked[known] = reader

    beside = files_beside(directory, name)
    for known, reader in asked.items():
        paths = beside.pop(known, [])
        if not paths:
            unfinished = True
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="reading-missing",
                    severity=severity,
                    message=say(
                        "round {number}: {name} has no reading by {reader}",
                        number=number,
                        name=name,
                        reader=reader,
                    ),
                    path=reading_path(project, number, name, reader),
                    context=cut(reviewer["remit"], 140),
                    hint="the panel names this reader for the remit. File its reading, or "
                    "take the reader out of the panel if it is not going to report",
                )
            )
        elif len(paths) > 1:
            unfinished = True
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="duplicate-reading",
                    severity=severity,
                    message=say(
                        "round {number}: {name} has two readings by {reader} ({paths})",
                        number=number,
                        name=name,
                        reader=reader,
                        paths=anded([path.name for path in paths]),
                    ),
                    path=paths[1],
                    hint="one reader reads a remit once in a round; a second reading of a "
                    "changed manuscript is a further round",
                )
            )
        else:
            reading, problems = _named_reading(paths[0], known, name, number, severity)
            report = report.merge(problems)
            if reading is None:
                unfinished = True
            else:
                filed.append(reading)

    # Whatever else sits beside the record. Before readings had names nothing looked at
    # `biostatistician.old.yaml` or at notes kept in the round, and a copy must not start
    # failing a submission, nor a note in UTF-16 take the gate down. So these are not
    # opened. They are said, because a reading filed by hand without its reader in the
    # panel would otherwise be ignored in silence.
    for paths in beside.values():
        for path in paths:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="reading-unnamed",
                    severity=WARN,
                    message=say(
                        "round {number}: {file} is not a reading the panel asks "
                        "for, so it is not read or counted",
                        number=number,
                        file=path.name,
                    ),
                    path=path,
                    hint=say(
                        "if it is a reading, add its reader to {name}'s `readers` in "
                        "{panel} by hand: `manuscript-guard review "
                        "--record` names a reader when it files the reading, and does not write "
                        "over a file that is there. If it is a copy or a note, keep it outside "
                        "the round",
                        name=name,
                        panel=panel_path(project, number).name,
                    ),
                )
            )

    if not expected and not filed and not refused:
        unfinished = True
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="review-missing",
                severity=severity,
                message=say("round {number}: {name} has not reported", number=number, name=name),
                path=reading_path(project, number, name),
                context=cut(reviewer["remit"], 140),
            )
        )
    return filed, report, unfinished


def _answered(finding: dict) -> bool:
    return bool(
        str(finding.get("resolution", "")).strip() or str(finding.get("overridden", "")).strip()
    )


#: What a round says when it no longer describes the manuscript: a record is stale, or a
#: file is on nobody's list. Both are superseded by a later round that is complete.
OUTDATED = frozenset({"review-stale", "review-uncovered"})
#: A round's own warnings that a later complete round makes history too: what its panel was
#: (`round-one-provider`, `figures-not-seen`) and a file left beside one of its records
#: (`reading-unnamed`), said of a round that no longer describes the manuscript (F15 of the
#: Known-gaps triage; Basile, 2026-12-14). Not `reading-unsealed`: the round's open major
#: findings still bind, and only the seal shows that none was softened.
HISTORY = frozenset({"round-one-provider", "figures-not-seen", "reading-unnamed"})


@dataclass(frozen=True)
class _Round:
    number: int
    report: Report
    #: A record is missing or malformed: the round never happened in full.
    unfinished: bool
    #: Finished when it was read, but not of the manuscript as it now stands.
    outdated: bool
    unresolved: tuple[Open, ...]
    #: Readings that were read: one for each reviewer, more where several read a remit.
    readings: int = 0
    #: Findings whose quote was found in what their reader read, and findings whose quote
    #: was not, as the readings' `quotes` say.
    anchored: int = 0
    unanchored: int = 0
    #: The readings that count, each with its reviewer's place in the panel.
    filed: tuple[tuple[int, _Filed], ...] = ()
    #: Of those, the files of the ones that read an earlier manuscript.
    behind: frozenset[Path] = frozenset()

    @property
    def current(self) -> bool:
        return not self.unfinished and not self.outdated


@dataclass(frozen=True)
class OpenFinding:
    """A major finding of a reading that nobody has answered, and what is said of it."""

    path: Path
    #: Its place in the reading.
    place: int
    said: Finding


@dataclass(frozen=True)
class RoundRead:
    """One round as `check_review` reads it, for what says it otherwise than in one report
    (`review_told.py`)."""

    number: int
    path: Path
    #: The panel, or None where it fits no panel's schema: then nothing of the round is read.
    panel: dict | None
    #: What is said of the panel's file, and what is said of the readings and of the round.
    of_panel: Report
    of_readings: Report = Report()
    #: The readings that count, each with its reviewer's place in the panel: by place, since
    #: two reviewers of one id are answered by the same files.
    filed: tuple[tuple[int, _Filed], ...] = ()
    behind: frozenset[Path] = frozenset()
    unfinished: bool = False
    outdated: bool = False
    #: The later round that read the manuscript as it stands, where this one is history.
    superseded_by: int | None = None


@dataclass(frozen=True)
class ReviewRead:
    """What G11 finds, by what each part is about; `report` is all of it, in G11's order."""

    rounds: tuple[RoundRead, ...]
    required: int
    complete: int
    of_rounds: Report
    unanswered: tuple[OpenFinding, ...]
    #: The comments co-authors left in Word.
    comments: Report
    counts: dict[str, int]

    @property
    def report(self) -> Report:
        report = Report()
        for one in self.rounds:
            report = report.merge(one.of_panel)
        for one in self.rounds:
            report = report.merge(one.of_readings)
        report = report.merge(self.of_rounds)
        report = report.with_findings(*(one.said for one in self.unanswered))
        return report.merge(self.comments).with_counts(**self.counts)


def _superseded(round_: _Round, latest: int) -> Report:
    """An earlier round's staleness, as history rather than as a failure.

    Editing the manuscript made every earlier record stale, and recording a new round —
    what `review --record` says to do, since it will not re-stamp a record — cleared none
    of them. `check --submission` then passed only if somebody hand-edited a digest or
    deleted a round, the two things a record exists to prevent. Once a later round is
    complete and current, the earlier ones are the history of the review: still listed,
    still counted, and their unanswered major findings still bind. The round's warnings of
    what its panel was are history with it (`HISTORY`), under their own codes.
    """

    def lowered(finding: Finding) -> Finding:
        if finding.code in OUTDATED:
            return replace(
                finding,
                code="review-superseded",
                severity=INFO,
                message=say(
                    "{message}  [superseded by round {latest}]",
                    message=ours(finding.message),
                    latest=latest,
                ),
                hint=say(
                    "round {latest} read the manuscript as it stands; this record stays as "
                    "the history of the review",
                    latest=latest,
                ),
            )
        if finding.code in HISTORY and finding.severity == WARN:
            return replace(
                finding, severity=INFO, message=say(
                    "{message}  [superseded by round {latest}]",
                    message=ours(finding.message),
                    latest=latest,
                )
            )
        return finding

    findings = tuple(lowered(finding) for finding in round_.report.findings)
    return replace(round_.report, findings=findings)


def rounds_required(project: Project) -> int:
    # `setting`, so a `review:` the schema refuses is the schema's finding and not a crash
    # here: `review: [1]` has no `get`, and `rounds_required: two` is no number.
    review = project.setting("review") or {}
    return int(review.get("rounds_required", DEFAULT_ROUNDS_REQUIRED))


def check_review(project: Project, *, submission: bool = False) -> Report:
    """`submission` raises every warning here to a failure. The comments co-authors left in
    Word, which `import` files, are counted here too, panel or none (`gates/comments.py`)."""
    return read_review(project, submission=submission).report


def read_review(project: Project, *, submission: bool = False) -> ReviewRead:
    """What `check_review` finds, each part beside the round, the reading or the finding it is
    about."""
    from manuscript_guard.gates.comments import check_comments

    severity = FAIL if submission else WARN
    found = panels(project)
    required = rounds_required(project)
    comments = check_comments(project, submission=submission)
    other_names = Report(tuple(
        Finding(gate=GATE, code="panel-misnamed", message=one.message, path=one.path, hint=one.hint,
                # One that gives no number was never read, and may be a copy.
                severity=WARN if one.number is None else severity)
        for one in misnamed_in(review_root(project))
    ))  # fmt: skip

    if not found:
        nobody = other_names.merge(Report(
            (
                Finding(
                    gate=GATE,
                    code="no-review",
                    severity=FAIL if submission else INFO,
                    message=say(
                        "nobody has reviewed this manuscript ({required} round(s) expected)",
                        required=required,
                    ),
                    hint="the review-panel skill assembles a panel and records it; "
                    "see the panel schema; `manuscript-guard review` shows where the review stands",
                ),
            )
        ))  # fmt: skip
        return ReviewRead((), required, 0, nobody, (), comments, {"review_rounds": 0})

    current = manuscript_digest(project)
    checked: list[_Round] = []
    read: list[RoundRead] = []

    for number, path in found:
        document = read_structured(path)
        report = validate(document, "panel", path, gate=GATE)
        if not report.ok or not isinstance(document, dict):
            read.append(RoundRead(number, path, None, report))
            continue

        ids = [reviewer["id"] for reviewer in document["reviewers"]]
        repeated = sorted({name for name in ids if ids.count(name) > 1})
        if repeated:
            # One review file answers every slot sharing its id, so a duplicate let a single
            # record stand in for two reviewers — and a panel's composition is the whole
            # point of recording it. "Three methodologists will not notice that the clinical
            # framing is wrong" is only true if there really were three people.
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="duplicate-reviewer",
                    severity=severity,
                    message=say(
                        "round {number}: {repeated} appears more than once in "
                        "the panel, so one record answers each of its remits",
                        number=number,
                        repeated=repeated,
                    ),
                    path=path,
                    hint="give each reviewer a distinct id; two reviewers with the same "
                    "remit are one reviewer",
                )
            )

        checked.append(_check_round(project, number, document, current, severity))
        read.append(RoundRead(number, path, document, report))

    # The latest round that describes the manuscript as it stands supersedes every outdated
    # round before it. A round that never finished is not rescued: a missing record is a
    # remit nobody answered, whenever it was.
    latest = max((r.number for r in checked if r.current), default=0)
    complete_rounds = 0
    readings = anchored = unanchored = 0
    open_major: list[Open] = []
    # In their order: `checked` has no place for a panel that could not be read.
    left = iter(checked)
    for at, one in enumerate(read):
        if one.panel is None:
            continue
        round_ = next(left)
        superseded = round_.outdated and round_.number < latest
        read[at] = replace(
            one, of_readings=_superseded(round_, latest) if superseded else round_.report,
            filed=round_.filed, behind=round_.behind, unfinished=round_.unfinished,
            outdated=round_.outdated, superseded_by=latest if superseded else None,
        )  # fmt: skip
        complete_rounds += int(round_.current or (superseded and not round_.unfinished))
        open_major.extend(round_.unresolved)
        readings += round_.readings
        anchored += round_.anchored
        unanchored += round_.unanchored

    report = other_names
    if complete_rounds < required:
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="rounds-outstanding",
                severity=severity,
                message=say(
                    "{complete_rounds} of {required} review round(s) complete",
                    complete_rounds=complete_rounds,
                    required=required,
                ),
                hint="set review.rounds_required in paper.yaml if this paper needs fewer",
            )
        )

    if len(found) > 1:
        report = report.merge(_check_blinding(project, found, severity))

    unanswered: list[OpenFinding] = []
    for item in open_major:
        raised = f"{item.reviewer} {item.finding_id}"
        if item.unanchored:
            raised = say("{finding} [unanchored]", finding=raised)
        if item.ask in _ASKS:
            raised = say("{finding} (asks for {ask})", finding=raised, ask=_ASKS[item.ask])
        unanswered.append(OpenFinding(
            item.path, item.place, Finding(
                gate=GATE,
                code="open-major-finding",
                severity=severity,
                message=say("{finding}: {text}", finding=raised, text=cut(item.text, 120)),
                hint=(
                    "record what was done in `resolution`, or why it was not in `overridden`. "
                    "Its quote is not in what its reader read: weigh it so, and answer it as "
                    "any other"
                    if item.unanchored
                    else "record what was done in `resolution`, or why it was not in `overridden`"
                ),
            )
        ))  # fmt: skip

    return ReviewRead(tuple(read), required, complete_rounds, report, tuple(unanswered), comments, {
        "review_rounds": len(found),
        "review_rounds_complete": complete_rounds,
        "review_open_major": len(open_major),
        "review_readings": readings,
        "review_findings_anchored": anchored,
        "review_findings_unanchored": unanchored,
    })  # fmt: skip


#: The vendors a model's family is named by, where one has several names: OpenRouter's name
#: for a vendor a built-in provider serves, and the built-in providers that are one vendor
#: (`panel/providers.py`). Any other name is its own family.
_VENDORS = {
    "mistralai": "mistral",
    "moonshotai": "moonshot",
    "kimi": "moonshot",
    "moonshot-cn": "moonshot",
    "google": "gemini",
}


def model_family(provenance: dict) -> tuple[str, str]:
    """The family of the models a reading came from, and the provider it came through.

    The family is the vendor a model's id names before its `/`, as a router names models
    (`openai/gpt-4o` sent through `openrouter`), and the provider where the id names none:
    a round read through one router by models of several vendors is not one family's blind
    spots (F15 of the Known-gaps triage; Basile, 2026-12-14); OpenRouter's `~anthropic/...`,
    a vendor's latest model, is that vendor's. A local server's model with no
    vendor in its name (Ollama's `llama3.1`) is of its provider's family: the name does not
    say whose it is.
    """
    provider = str(provenance.get("provider") or "").strip().lower()
    vendor, slash, rest = str(provenance.get("model") or "").partition("/")
    vendor = vendor.strip().lower().lstrip("~")
    named = vendor if slash and vendor and rest.strip() else ""
    family = named or provider
    return _VENDORS.get(family, family), provider


#: What a finding asks, as the open finding names it.
_ASKS = {
    "disclosure": say("a disclosure"),
    "computation": say("a computation"),
    "new-data": say("new data"),
}
#: A remit that covers the figures, which a model is never sent.
_FIGURES = re.compile(r"\b(?:figures?|plots?|graphs?|charts?|graphics?)\b", re.IGNORECASE)
#: Where a chart is taken for a patient's record and no figure: where the words beside it say
#: so, for instance a chart review or audit, chart notes, or a medical, nursing or electronic
#: chart (F15 of the Known-gaps triage). Any other chart is a figure: "the charts of cases
#: were abstracted" is taken to ask for the figures.
_RECORD_CHARTS = re.compile(
    r"\bcharts?(?:[\s-]+(?:reviews?|reviewed|reviewers?|reviewing|abstractions?|abstracted"
    r"|abstractors?|abstracting|audits?|audited|notes?))+\b"
    r"|\b(?:medical|patients?(?:['\N{RIGHT SINGLE QUOTATION MARK}]s?)?|clinical|hospital"
    r"|inpatient|outpatient|nursing|paper|electronic)[\s-]+charts?\b",
    re.IGNORECASE,
)


def covers_figures(remit: str) -> bool:
    """Whether a remit's words ask for the figures: it names figures, plots, graphs,
    graphics or charts, a chart that is a patient's record left out. "Whether the chart
    review was blinded" asks for no figure, and a model's pass of it was said as figures
    not seen (F15 of the Known-gaps triage)."""
    return _FIGURES.search(_RECORD_CHARTS.sub(" ", remit)) is not None


def _check_round(
    project: Project, number: int, panel: dict, current: str, severity: str
) -> _Round:
    report = Report()
    directory = round_dir(project, number)
    unresolved: list[Open] = []
    unfinished = behind = False
    # A record that lists no files read the whole manuscript, so one of those settles
    # coverage for the round. Otherwise coverage is the union of what the records listed.
    covered: set[str] = set()
    read_everything = False
    records = anchored = unanchored = 0
    # Who made each reading: a model's family and provider from its provenance, or None for
    # a person.
    families: list[tuple[str, str] | None] = []
    counted: list[tuple[int, _Filed]] = []
    earlier: set[Path] = set()

    for place, reviewer in enumerate(panel["reviewers"]):
        name = reviewer["id"]
        filed, problems, incomplete = _readings(project, number, reviewer, severity)
        report = report.merge(problems)
        unfinished = unfinished or incomplete

        for reading in filed:
            document = reading.document
            who = reading.who(name)
            counted.append((place, reading))
            # Per file when the record says which files it read, whole-manuscript otherwise.
            # Hashing every byte of every file meant one comma in the Discussion voided both
            # completed rounds — and `review-stale` is a hard failure at submission, so the
            # harshest check in the toolkit fired at the moment an author is copy-editing.
            records += 1
            read = document.get("file_sha256")
            if isinstance(read, dict) and read:
                changed = stale_files(read, project)
                outdated = bool(changed)
                covered |= set(read)
            else:
                changed = []
                outdated = document["manuscript_sha256"] != current
                read_everything = True
            if outdated:
                behind = True
                earlier.add(reading.path)
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="review-stale",
                        severity=severity,
                        message=say(
                            "round {number}: {who} reviewed an earlier manuscript ({changed})"
                            if changed
                            else "round {number}: {who} reviewed an earlier manuscript",
                            number=number,
                            who=who,
                            changed=changed,
                        ),
                        path=reading.path,
                        context=f"reviewed {document['reviewed_on']} by "
                        f"{document['reviewed_by']}",
                        hint="the text has changed since. Record a further round that reads "
                        "it as it stands (`manuscript-guard review --record <reviewer> "
                        "--round <n> --verdict <verdict>`); once that round is complete it "
                        "supersedes this one",
                    )
                )

            report = report.merge(_check_seal(reading.path, document, number, who, severity))
            report = report.merge(_unseen(reading.path, document, reviewer, number, who))
            sent = document.get("provenance")
            families.append(model_family(sent) if isinstance(sent, dict) else None)
            found, missed = quotes_of(document) or ([], [])
            anchored += len(found)
            unanchored += len(missed)
            report = report.merge(_unanchored(reading.path, document, missed, number, who))

            # Every reading's major findings bind, whoever else read the remit: another
            # reader's clean reading does not answer them, and nor does a quote not found.
            for at, finding in enumerate(document.get("findings", [])):
                if finding["severity"] == "major" and not _answered(finding):
                    unresolved.append(
                        Open(who, finding["id"], finding["finding"], reading.path, at,
                             finding.get("ask"), finding["id"] in missed)  # fmt: skip
                    )

    # What makes per-file scoping honest. A record listing the files it read is judged on
    # those alone, which is only defensible while every manuscript file is on somebody's
    # list — otherwise "reviewed" would mean "reviewed the Methods", and a Discussion added
    # after the round would sail through as reviewed by people who never saw it.
    if records and not read_everything:
        uncovered = sorted(set(file_digests(project)) - covered)
        if uncovered:
            behind = True
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="review-uncovered",
                    severity=severity,
                    message=say(
                        "round {number}: no reviewer read {uncovered}",
                        number=number,
                        uncovered=uncovered,
                    ),
                    path=directory,
                    hint="add the file to the `file_sha256` map of whoever read it, or give "
                    "the round a reviewer whose remit covers it",
                )
            )

    if families and None not in families and len({one[0] for one in families}) == 1:
        family = families[0][0]
        through = sorted({one[1] for one in families})
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="round-one-provider",
                # A warning at every stage, as a new rule starts: it says what the panel is,
                # not that the paper is wrong.
                severity=WARN,
                message=say(
                    "round {number}: every reading came from models of one family, {family}, "
                    "whose models share their blind spots"
                    if through == [family]
                    else "round {number}: every reading came from models of one family, {family} "
                    "(read through {through}), whose models share their blind spots",
                    number=number,
                    family=family,
                    through=anded(through),
                ),
                path=directory,
                hint="have the round read by a model of another family as well "
                "(review.models in paper.yaml), or by a person. Behind a router such as "
                "openrouter, a model's family is the vendor its id names before its '/'",
            )
        )
    return _Round(
        number, report, unfinished, behind, tuple(unresolved), records, anchored, unanchored,
        tuple(counted), frozenset(earlier),
    )


def quotes_of(document: dict) -> tuple[list[str], list[str]] | None:
    """The findings of a reading whose quote stands in what its reader read, and those whose
    quote does not, as its `quotes` say: the check made when it was filed (`anchoring.py`).
    The gate never reads the text again. None where no check was made, which is every
    reading filed before quotes were checked (D1.4), and where the reading is not sealed, or
    no longer reads as sealed: the lists are the tool's, and only the seal says that they
    still are. Ids of no finding of the reading are passed over."""
    quotes = document.get("quotes")
    sealed = document.get("reading_sha256")
    if not isinstance(quotes, dict) or sealed is None or reading_digest(document) != sealed:
        return None
    ids = {str(finding["id"]) for finding in document.get("findings") or []}

    def listed(key: str) -> list[str]:
        given = quotes.get(key)
        return [one for one in dict.fromkeys(map(str, given)) if one in ids] if isinstance(
            given, list) else []  # fmt: skip

    found = listed("anchored")
    return found, [one for one in listed("unanchored") if one not in found]


def _unanchored(path: Path, document: dict, missed: list[str], number: int, who: str) -> Report:
    """A note where findings of a reading quote words that are not in what it read, or, from
    a model, quote nothing: a finding raised is no evidence the paper was read (DESIGN.md,
    "What the panel finds of the defects we know"). A note at every stage (Basile,
    2026-11-07): the reading is sealed, so the author could never clear a warning, and its
    major findings still bind as any others do (D1.1)."""
    if not missed:
        return Report()
    from manuscript_guard.anchoring import short_said, too_short

    findings = [finding for finding in document.get("findings") or []
                if isinstance(finding, dict) and "id" in finding]  # fmt: skip
    total = len(document.get("findings") or [])
    # A quote too short to be looked for is told so, apart from one not found, from the
    # record's own words (Basile, 2026-12-15, "Whole cells count").
    counted = {str(finding["id"]): too_short(finding) for finding in findings}
    unfound = [ident for ident in missed if counted.get(ident) is None]
    short = short_said(findings, missed)
    said = say(
        "round {number}: {missed} of {total} finding of {who} quote {quoted}"
        if total == 1
        else "round {number}: {missed} of {total} findings of {who} quote {quoted}",
        number=number,
        missed=len(missed),
        total=total,
        who=who,
        quoted=say("nothing found in what it read ({unfound})", unfound=unfound)
        if unfound
        else say("too few words to be looked for"),
    )
    return Report(
        (
            Finding(
                gate=GATE,
                code="finding-unanchored",
                severity=INFO,
                message=in_turn([said, short] if short else [said]),
                path=path,
                hint="each finding quotes the words it is about, four or more, or the heading "
                "where what is missing belongs, or two whole cells of a table's row or more; "
                "these quotes were not found when the reading was filed, or were too short to "
                "be looked for. A "
                "finding raised is no evidence that the paper was read, so weigh these so, "
                "and answer a major one as any other",
            ),
        )
    )


def _unseen(path: Path, document: dict, reviewer: dict, number: int, who: str) -> Report:
    """A warning where a model passed a remit that covers the figures, which no model is
    sent: the reading passed what its reader never saw."""
    if "provenance" not in document or document.get("verdict") != "pass":
        return Report()
    if not covers_figures(str(reviewer.get("remit") or "")):
        return Report()
    return Report(
        (
            Finding(
                gate=GATE,
                code="figures-not-seen",
                severity=WARN,
                message=say(
                    "round {number}: {who} passed a remit that covers the figures, and "
                    "the figures are not sent to a model",
                    number=number,
                    who=who,
                ),
                path=path,
                hint="have a person read the figures for that remit, as the figure review "
                "(G10) does, before the pass is counted on for them",
            ),
        )
    )


#: The command that seals a reading of a manuscript round, as `_check_seal` gives it.
_TO_SEAL = say(
    "`manuscript-guard review --seal <reviewer> --round <n>`, with `--reading <reader>` for a "
    "named reading"
)


def _check_seal(path: Path, document: dict, number: int, who: str, severity: str,
                to_seal: str = _TO_SEAL) -> Report:  # fmt: skip
    """Whether a reading still says what its reader wrote, where it was sealed.

    `review --run` seals each reading it files; `review --seal` seals one filed by hand once
    its findings are written. An unsealed reading is said, never failed, since every record
    written before the seal existed is one: a reading with a major finding, and any reading
    `review --run` filed (it has `provenance`). For those the major finding may be the one
    that is gone: a seal taken out and a `major` made `minor` left nothing to say otherwise.
    `to_seal` is the command that seals this one.
    """
    sealed = document.get("reading_sha256")
    if sealed is None:
        filed_by_run = "provenance" in document
        major = any(finding["severity"] == "major" for finding in document.get("findings", []))
        if not (filed_by_run or major):
            return Report()
        why = (
            say(
                "`review --run` seals what it files, so this one was filed before readings were "
                "sealed or has had its seal taken out"
            )
            if filed_by_run
            else say("a major finding in it could be softened or deleted without a trace")
        )
        return Report().with_findings(
            Finding(
                gate=GATE,
                code="reading-unsealed",
                severity=WARN,
                message=say(
                    "round {number}: {who}'s reading is not sealed: {why}",
                    number=number,
                    who=who,
                    why=why,
                ),
                path=path,
                hint=say(
                    "read it against what was filed (`git log -p` on the file), then seal it: "
                    "{command}",
                    command=to_seal,
                ),
            )
        )
    if reading_digest(document) == sealed:
        return Report()
    return Report().with_findings(
        Finding(
            gate=GATE,
            code="reading-altered",
            severity=severity,
            message=say(
                "round {number}: {who}'s reading has been changed since it was sealed",
                number=number,
                who=who,
            ),
            path=path,
            hint="the seal covers what the reader wrote: the verdict, the summary, the "
            "rejection tests, and each finding's id, severity, where, quote, finding, ask "
            "and missing, and the quotes found when it was filed. Put them back as they were "
            "(`git diff` shows what changed), and answer a finding in `resolution:` or "
            "`overridden:` instead",
        )
    )


@dataclass(frozen=True)
class ReadingSummary:
    reviewer: str
    reader: str | None
    verdict: str
    findings: int
    major: int
    open_major: int
    #: Of its findings, how many quote words of what it read and how many do not, where the
    #: quotes were checked when it was filed; None where they were not.
    anchored: int | None = None
    unanchored: int | None = None
    #: Who made the reading: a named reading's reader, else `reviewed_by`. The readers of
    #: one place are counted by it (`quote_places.py`).
    who: str = ""
    #: Each anchored finding with the places its quote stands in, as the record keeps them;
    #: None where its quotes are not counted or were checked before places were kept.
    places: tuple | None = None


@dataclass(frozen=True)
class RoundSummary:
    number: int
    panel: Path
    readings: tuple[ReadingSummary, ...]

    @property
    def strictest(self) -> ReadingSummary | None:
        """The reading with the strictest verdict; the first of them when several share it.

        Reported, and nothing more. G11 has never decided anything on a verdict: a record
        cannot be re-stamped, so a verdict could only be cleared by a further round, and the
        thing an author can act on is a finding. What blocks a submission is an unanswered
        major finding, from any reader.
        """
        if not self.readings:
            return None
        return max(self.readings, key=lambda reading: VERDICT_ORDER.index(reading.verdict))


def round_summaries(project: Project) -> list[RoundSummary]:
    """Who read what in each round and what each concluded, for `manuscript-guard review`.

    Only readings the gate counts: one that fails its schema or is misfiled is in the gate's
    report, not here.
    """
    summaries = []
    for number, path in panels(project):
        document = read_structured(path)
        if not validate(document, "panel", path, gate=GATE).ok or not isinstance(document, dict):
            continue
        readings = []
        for reviewer in document["reviewers"]:
            filed, _problems, _incomplete = _readings(project, number, reviewer, WARN)
            readings += [summary_of(reviewer["id"], reading) for reading in filed]
        summaries.append(RoundSummary(number, path, tuple(readings)))
    return summaries


def summary_of(reviewer: str, reading: _Filed) -> ReadingSummary:
    """What `manuscript-guard review` says of one reading that counts."""
    from manuscript_guard.quote_places import places_of

    document = reading.document
    majors = [one for one in document.get("findings", []) if one["severity"] == "major"]
    quotes = quotes_of(document)
    return ReadingSummary(
        reviewer=reviewer,
        reader=reading.reader,
        verdict=document["verdict"],
        findings=len(document.get("findings", [])),
        major=len(majors),
        open_major=sum(1 for finding in majors if not _answered(finding)),
        anchored=None if quotes is None else len(quotes[0]),
        unanchored=None if quotes is None else len(quotes[1]),
        # A named reading's reader, as the panel lists them; a plain record's `reviewed_by`.
        who=str(reading.reader or document.get("reviewed_by") or reviewer),
        places=places_of(document),
    )


def filed_readings(
    project: Project, number: int
) -> list[tuple[str, str | None, Path, dict]]:
    """Each reading of round `number` the gate counts, as (reviewer, reader, path,
    document), in the panel's order: what `review --suggestions` takes edits from. A reading
    the gate refuses, or a panel that does not fit its schema, gives none."""
    path = panel_path(project, number)
    if not path.exists():
        return []
    document = read_structured(path)
    if not validate(document, "panel", path, gate=GATE).ok or not isinstance(document, dict):
        return []
    found = []
    for reviewer in document["reviewers"]:
        filed, _problems, _incomplete = _readings(project, number, reviewer, WARN)
        found += [(reviewer["id"], r.reader, r.path, r.document) for r in filed]
    return found


def overrides(project: Project) -> list[dict]:
    """Every review finding a person chose to leave as it is, round by round: the decisions
    made in place of the gate, which the submission manifest lists with the reason and who
    made each. Only readings the gate counts, as in `round_summaries`. A panel or a record
    that cannot be read is listed as such: G11 reports it, and a pack assembled with
    `--skip-checks` despite it is still assembled. So an entry is one of three: an
    override, a panel that could not be read, or a reviewer's record that could not be read,
    by its file's name. The named readings beside such a record are read all the same."""
    found: list[dict] = []
    for number, path in panels(project):
        try:
            document = read_structured(path)
        except ContractError:
            found.append({"round": number, "unreadable": path.name})
            continue
        if not validate(document, "panel", path, gate=GATE).ok or not isinstance(document, dict):
            continue
        for reviewer in document["reviewers"]:
            unreadable: list[Path] = []
            filed, _problems, _incomplete = _readings(
                project, number, reviewer, WARN, unreadable=unreadable
            )
            found += [
                {"round": number, "reviewer": reviewer["id"], "unreadable": record.name}
                for record in unreadable
            ]
            for reading in filed:
                for finding in reading.document.get("findings", []):
                    reason = " ".join(str(finding.get("overridden", "")).split())
                    if not reason:
                        continue
                    by = " ".join(str(finding.get("overridden_by", "")).split())
                    found.append(
                        {
                            "round": number,
                            "reviewer": reading.who(reviewer["id"]),
                            "finding": finding["id"],
                            "severity": finding["severity"],
                            "reason": reason,
                            "decided_by": by or "not recorded",
                        }
                    )
    return found


def _check_blinding(project: Project, found: list[tuple[int, Path]], severity: str) -> Report:
    """A later panel that read the earlier findings is not an independent look."""
    report = Report()
    for number, path in found[1:]:
        document = read_structured(path)
        if isinstance(document, dict) and not document.get("blinded", False):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="round-not-blinded",
                    # Always a warning, including under --submission. Written as
                    # `WARN if severity == WARN else severity` this was a tautology equal to
                    # `severity`, so it became a failure at submission — while DESIGN says,
                    # and still says, that an unblinded later round warns. Keeping it a
                    # warning is also the safer incentive: refusing to submit over it would
                    # be answered by not recording the second round at all, and a recorded
                    # unblinded review is worth more than an unrecorded one.
                    severity=WARN,
                    message=say(
                        "round {number} was not blinded to the earlier rounds", number=number
                    ),
                    path=path,
                    hint="a second panel that reads the first panel's report inherits its "
                    "blind spots, which is the one thing a second panel is for",
                )
            )
    return report


def open_panel(
    project: Project,
    round_number: int,
    reviewers: list[dict],
    *,
    blinded: bool | None = None,
) -> Path:
    """Write a panel file and the empty round directory."""
    from datetime import date

    import yaml

    path = panel_path(project, round_number)
    path.parent.mkdir(parents=True, exist_ok=True)
    round_dir(project, round_number).mkdir(parents=True, exist_ok=True)

    document = {
        "schema": "manuscript-guard/panel/1",
        "round": round_number,
        "opened_on": date.today().isoformat(),
        "manuscript_sha256": manuscript_digest(project),
        "blinded": (round_number > 1) if blinded is None else blinded,
        "reviewers": reviewers,
    }
    path.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )
    return path
