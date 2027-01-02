"""G12 — a panel reads the plan before there are results.

A review panel reads the manuscript, which is written once the analysis has run: by then
the design is spent, and a reviewer who says the comparison cannot answer the question is
saying it too late. So a design round is a panel that reads `design/plan.md`, and the
feasibility results (`feasibility.*`), at the `design` stage. Its remits ask whether the
design supports the inference the plan intends, and name the risks of the study type:
confounding, selection, immortal time, missing data, multiplicity, leakage.

It is kept apart from the manuscript's rounds, in `review/design/`: `panel-<n>.yaml` names
the readers and their remits, and `round-<n>/<reviewer>.yaml` is a reading, written by
`manuscript-guard review --record <reviewer> --design --round <n> --verdict <verdict>` with
the digest of the plan it read. So a design round never counts toward the manuscript's
rounds, and a manuscript round never answers the design. A remit read more than once, by
several models or by a model and a person, is filed as a manuscript round's is: each reader
the panel lists for the reviewer under `readers` has a reading of its own,
`round-<n>/<reviewer>.<reader>.yaml` (`--reading <reader>`), and nothing else beside the
record is read.

A reading of a plan that has changed since is stale. A major finding not answered, by a
resolution or by an override with its reason, is a warning, and a failure at submission
only: what an unanswered design objection means is the author's to weigh while there is
still an analysis to change. An override, an objection left standing, is the
statistician's to accept, and is said until they sign it (`override_signables`). A reading
is sealed as a manuscript reading is (`review --seal <reviewer> --design --round <n>`), and
one changed after its seal fails at submission.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.emit import FEASIBILITY, QUALITY
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report, cut
from manuscript_guard.gates.panel_names import misnamed_in, panels_in
from manuscript_guard.gates.review import (
    _answered,
    _check_seal,
    files_beside,
    reading_slug,
    reading_word,
    review_root,
)
from manuscript_guard.said import anded, ours, say
from manuscript_guard.sign_offs import Signable, digest_of, settle

GATE = "G12"
DESIGN_DIR = "design"
SCHEMA = "manuscript-guard/design-review/1"

def design_root(project: Project) -> Path:
    return review_root(project) / DESIGN_DIR


def design_panel_path(project: Project, round_number: int) -> Path:
    return design_root(project) / f"panel-{round_number}.yaml"


def design_record_path(
    project: Project, round_number: int, reviewer: str, reader: str | None = None
) -> Path:
    """Where one reading of a design remit is filed: the reviewer's plain record, or a named
    reader's beside it, as `gates.review.reading_path` files a manuscript round's."""
    name = reviewer if reader is None else f"{reviewer}.{reading_slug(reader)}"
    return design_root(project) / f"round-{round_number}" / f"{name}.yaml"


def design_panels(project: Project) -> list[tuple[int, Path]]:
    return panels_in(design_root(project))


def plan_digest(project: Project, *, checks: bool = True, plan: bytes | None = None) -> str:
    """What a design round reads: the plan's bytes, each feasibility result's and each
    data check's value and display, by key, and the methods review's bytes where there is
    one. A plan edited, the data counted again, or a method appraised or decided again is
    another plan to read. A project with no methods review has the digest it had before
    there was one. `checks=False` leaves the data checks' counts out. `plan` is the plan's
    bytes as they were read for a request, so that the digest is of what was sent."""
    from manuscript_guard.gates.design import plan_path
    from manuscript_guard.methods_review import review_path

    wanted = (FEASIBILITY, QUALITY) if checks else (FEASIBILITY,)
    digest = hashlib.sha256()
    if plan is None:
        path = plan_path(project)
        plan = path.read_bytes() if path.is_file() else b""
    digest.update(plan)
    review = review_path(project)
    if review.is_file():
        digest.update(b"\0methods review\0" + review.read_bytes())
    counted: dict[str, list] = {}
    results = project.path("results")
    for path in sorted(results.glob("*.json")) if results.is_dir() else []:
        try:
            document = read_structured(path)
        except ContractError:
            continue
        values = document.get("values") if isinstance(document, dict) else None
        for key, spec in (values or {}).items() if isinstance(values, dict) else ():
            if key.startswith(wanted) and isinstance(spec, dict):
                counted[key] = [spec.get("value"), spec.get("display")]
    digest.update(json.dumps(counted, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return digest.hexdigest()


def plan_digests(project: Project) -> frozenset[str]:
    """The digests a reading of the plan as it stands may carry: with the data checks'
    counts, and without them. A round read before any data was checked read the plan and
    the feasibility results alone, and the counts the analysis makes later are nothing it
    read (round 1 of #389: each such reading was said to be of a plan changed since). A
    round that read counts carries the first, and is held to them."""
    return frozenset({plan_digest(project), plan_digest(project, checks=False)})


def check_design_rounds(project: Project, *, submission: bool = False) -> Report:
    """Each design round's readings against the plan as it stands, and their major
    findings answered; and the files in a round's folder that no panel asks for."""
    found = design_panels(project)
    severity = FAIL if submission else WARN
    other_names = Report(tuple(
        _finding("design-panel-misnamed", one.message, one.path, hint=one.hint,
                 severity=WARN if one.number is None else severity)
        for one in misnamed_in(design_root(project))
    ))  # fmt: skip
    if not found:
        # Nothing, counts included: a project with no design round reads as it did before.
        # A round folder with no panel is said, and counts nothing.
        return other_names.merge(_unasked(project, {}))
    current = plan_digests(project)
    report = other_names
    open_major = 0
    readings: list[tuple[int, _Read]] = []
    listed: dict[int, list[str]] = {}
    current_rounds = 0
    for number, path in found:
        try:
            panel = read_structured(path)
        except ContractError as exc:
            report = report.with_findings(_finding("design-panel-unreadable", str(exc), path))
            listed[number] = []
            continue
        checked = validate(panel, "panel", path, gate=GATE)
        report = report.merge(checked)
        if not checked.ok or not isinstance(panel, dict):
            listed[number] = []
            continue
        repeated = _repeated([reviewer["id"] for reviewer in panel["reviewers"]])
        if repeated:
            report = report.with_findings(_finding(
                "design-duplicate-reviewer",
                say(
                    "design round {number}: {repeated} appears more than once in the "
                    "panel, so one record answers each of its remits",
                    number=number,
                    repeated=repeated,
                ), path, severity=severity,
                hint="give each reviewer a distinct id; two reviewers with the same remit are "
                "one reviewer",
            ))  # fmt: skip
        listed[number] = [str(reviewer["id"]) for reviewer in panel["reviewers"]]
        fresh_round = True
        for reviewer in _once_each(panel["reviewers"]):
            said, filed = _readings(project, number, reviewer, current, severity)
            report = report.merge(said)
            for read in filed:
                readings.append((number, read))
                fresh_round = fresh_round and read.fresh
                open_major += read.opened
        current_rounds += int(fresh_round)
    report = report.merge(_superseded(readings)).merge(_unasked(project, listed))
    for signable in override_signables(project):
        report = report.with_findings(*settle(project, signable))
    return report.with_counts(
        design_rounds=len(found), design_rounds_current=current_rounds,
        design_open_major=open_major,
    )  # fmt: skip


@dataclass(frozen=True)
class _Read:
    """One reading a design round asks for: as it is shown, what is said of it, whether it
    read the plan as it stands, how many of its major findings are open, and whom it is
    of (`_keys`)."""

    label: str
    report: Report
    fresh: bool
    opened: int
    keys: frozenset[tuple[str, str, str]]


def _keys(remit: object, name: str, reader: str | None, reviewed_by: object) -> frozenset:
    """Whom a reading is of, for a later one to supersede it: its remit, its spaces folded,
    read by its reader, a named reading's `reader` or a plain record's `reviewed_by`; and a
    plain record's reviewer, whose plain records of the remit supersede each other as they
    always did (F15 of the Known-gaps triage; Basile, 2026-12-14)."""
    folded = " ".join(str(remit or "").split())
    who = reading_slug(reader if reader is not None else str(reviewed_by or ""))
    keys = {("reader", folded, who)} if who else set()
    if reader is None:
        keys.add(("plain", folded, name))
    return frozenset(keys)


def _superseded(readings: list[tuple[int, _Read]]) -> Report:
    """What the readings say, a stale one said as superseded where a later reading of the
    plan as it stands is of the same remit by the same reader (`_keys`): rounds 1 and 2 of
    #308, the further round the stale hint asks for left it stale for good, and then a later
    round of one reviewer silenced the others' too. Its open majors still bind: a later
    reading does not answer them."""
    read_again: dict[tuple[str, str, str], tuple[int, str]] = {}
    for number, read in readings:
        for key in read.keys if read.fresh else ():
            read_again[key] = max(read_again.get(key, (0, "")), (number, read.label))
    report = Report()
    for number, read in readings:
        later, by = max((read_again.get(key, (0, "")) for key in read.keys), default=(0, ""))
        said = read.report
        if not read.fresh and later > number:
            said = Report(tuple(
                replace(f, code="design-review-superseded", severity=INFO,
                        message=say(
                            "{message} [superseded by design round {later}]",
                            message=ours(f.message),
                            later=later,
                        ),
                        hint=say(
                            "{by} read the plan as it stands in design round {later}",
                            by=by,
                            later=later,
                        ))
                if f.code == "design-review-stale" else f
                for f in said.findings
            ))  # fmt: skip
        report = report.merge(said)
    return report


def _unasked(project: Project, listed: dict[int, list[str]]) -> Report:
    """The files in a design round's folder that no panel asks for, said and not read: a
    reading by a reviewer the round's panel does not list, and each file of a round folder
    with no panel (F15 of the Known-gaps triage: both were passed over in silence, their
    major findings with them). `listed` holds the reviewers of each round whose panel was
    read, and no reviewer for one that could not be, whose fault is said already. A file
    beside a listed reviewer's record is that reviewer's to say (`_readings`)."""
    root = design_root(project)
    report = Report()
    for folder in sorted(root.glob("round-*")) if root.is_dir() else ():
        number = folder.name.split("-", 1)[1]
        if not (folder.is_dir() and number.isascii() and number.isdigit()):
            continue
        ids = listed.get(int(number))
        if ids == []:
            continue
        panel = design_panel_path(project, int(number)).name
        seen = {folder / f"{reviewer}.yaml" for reviewer in ids or ()}
        for reviewer in ids or ():
            seen.update(path for paths in files_beside(folder, reviewer).values()
                        for path in paths)  # fmt: skip
        for path in sorted(folder.glob("*.yaml")):
            if not path.is_file() or path in seen:
                continue
            by = path.name.split(".", 1)[0]
            report = report.with_findings(_finding(
                "design-reading-unnamed",
                say(
                    "design round {number}: {file} is by {by}, who is not on the panel, so "
                    "it is not read"
                    if ids is not None else
                    "design round {number}: {file} is in a design round with no panel, so it is "
                    "not read",
                    number=number, file=path.name, by=by,
                ), path, severity=WARN,
                hint=say(
                    "if it is a reading, add {by} to {panel} with a remit; if it is a copy or a "
                    "note, keep it outside the round"
                    if ids is not None else
                    "a design round's panel names who reads it: write {panel} with {by} and a "
                    "remit; if it is a copy or a note, keep it outside the round",
                    by=by, panel=panel,
                ),
            ))  # fmt: skip
    return report


def _repeated(names: list) -> list:
    """The names given more than once, each once, sorted."""
    return sorted({name for name in names if names.count(name) > 1}, key=str)


def _once_each(reviewers: list[dict]) -> list[dict]:
    """The panel's reviewers, one entry for each id: one record answers every slot sharing
    its id, so it is not read again, and its overrides not listed twice (round 1 of #313).
    The entry names the readers of every such slot, so that a reader named only by a later
    one is still read (round 1 of #348). A slot that names none still asks for the plain
    record (round 2 of #348)."""
    merged: dict = {}
    for reviewer in reviewers:
        name = reviewer["id"]
        entry = merged.setdefault(name, {**reviewer, "readers": []})
        named = reviewer.get("readers") or ()
        entry["readers"] += [r for r in named if r not in entry["readers"]]
        entry[_PLAIN] = entry.get(_PLAIN, False) or not named
    return list(merged.values())


#: Set on a reviewer merged from several slots where one names no reader, so that its
#: plain record is asked for as that slot alone would ask for it.
_PLAIN = "_plain_record_asked"


def _asked(
    project: Project, number: int, reviewer: dict, severity: str = WARN
) -> tuple[list[str | None], Report]:
    """Whose readings of one remit the round asks for: the reviewer's plain record, unless
    the panel names readers and there is none, and each reader the panel names. And what is
    wrong with the names: a reader whose name has no letter or digit, or two that would be
    filed as one, said as G11 says a reader it cannot file, a failure at submission (round 1
    of #315: it was always a warning)."""
    name = reviewer["id"]
    readers = [str(reader) for reader in reviewer.get("readers") or ()]
    plain = design_record_path(project, number, name)
    asked: list[str | None] = (
        [None] if plain.is_file() or not readers or reviewer.get(_PLAIN) else []
    )
    report = Report()
    known: dict[str, str] = {}
    for reader in readers:
        slug = reading_slug(reader)
        if slug and slug not in known:
            known[slug] = reader
            asked.append(reader)
            continue
        report = report.with_findings(_finding(
            "design-reader-unnamed",
            say(
                "design round {number}: {name}'s reader {reader} would be filed as {other}'s "
                "reading"
                if slug else
                "design round {number}: {name}'s reader {reader} has no letter or digit to name "
                "its file",
                number=number, name=name, reader=repr(reader), other=known.get(slug),
            ),
            design_panel_path(project, number), severity=severity,
            hint="a reader is known by the letters and digits of its name; name each so "
            "that they differ in those, and list each once",
        ))  # fmt: skip
    return asked, report


def _located(
    project: Project, number: int, reviewer: dict, severity: str = WARN
) -> tuple[list[tuple[str | None, list[Path]]], list[Path], Report]:
    """Each reading the round asks of one remit with the files it is filed in, the files
    beside the record whose reader the panel does not name, and what is wrong with the
    names. A named reading is found as G11 finds one, by its reader's name composed and in
    lower case (`files_beside`): opened at the path its name gives, one filed under other
    capitals was missing on a file system that tells case apart, and of two files that are
    one reader's, one went unsaid (F15 of the Known-gaps triage)."""
    name = reviewer["id"]
    asked, report = _asked(project, number, reviewer, severity)
    plain = design_record_path(project, number, name)
    beside = files_beside(plain.parent, name) if plain.parent.is_dir() else {}
    found = [
        (reader, ([plain] if plain.is_file() else []) if reader is None
         else beside.pop(reading_slug(reader), []))
        for reader in asked
    ]  # fmt: skip
    return found, [path for paths in beside.values() for path in paths], report


def _readings(
    project: Project, number: int, reviewer: dict, current: frozenset[str], severity: str
) -> tuple[Report, list[_Read]]:
    """What is wrong with one remit's names and the files beside it, and each reading the
    round asks for (`_Read`). A file beside the record that the panel names no reader for
    is said and not read, as G11 leaves one."""
    name = reviewer["id"]
    found, stray, report = _located(project, number, reviewer, severity)
    filed = []
    for reader, paths in found:
        label = name if reader is None else f"{name} ({reader})"
        read, fresh, opened, by = _reading(project, number, name, reader, paths, current,
                                           severity)  # fmt: skip
        keys = _keys(reviewer.get("remit"), name, reader, by)
        filed.append(_Read(label, read, fresh, opened, keys))
    for path in stray:
        report = report.with_findings(_finding(
            "design-reading-unnamed",
            say(
                "design round {number}: {file} is not a reading the panel asks for, "
                "so it is not read",
                number=number,
                file=path.name,
            ), path, severity=WARN,
            hint=say(
                "if it is a reading, add its reader to {name}'s `readers` in "
                "{panel}; if it is a copy or a note, keep "
                "it outside the round",
                name=name,
                panel=design_panel_path(project, number).name,
            ),
        ))  # fmt: skip
    return report, filed


def override_signables(project: Project) -> list[Signable]:
    """Each major finding of a design round that is overridden and not resolved: the
    statistician signs the override, bound to the finding's words and to the reason given,
    and to its place, its ask and who decided it where it has them, so that any of these
    rewritten after the signature wants it again. An objection to the design left standing
    is a judgement of the design, and the author's reason alone does not settle it. A named
    reader's findings are signed apart from the plain record's: their ids are numbered by
    each reading. Only readings G12 counts: one misfiled, or one of two files that are one
    reader's, has no override to sign (F15 of the Known-gaps triage)."""
    out: list[Signable] = []
    for number, path in design_panels(project):
        panel = _read(path)
        if not validate(panel, "panel", path, gate=GATE).ok:
            continue
        for reviewer in _once_each(panel["reviewers"]):
            name = reviewer["id"]
            for reader, paths in _located(project, number, reviewer)[0]:
                if len(paths) != 1:
                    continue
                document = _read(paths[0])
                if not validate(document, "design-review", paths[0], gate=GATE).ok or \
                        _misfiled(document, number, name, reader) is not None:  # fmt: skip
                    continue
                who = name if reader is None else f"{name}.{reading_slug(reader)}"
                out += _overridden(number, who, document, paths[0])
    return out


#: The fields of an overridden finding the statistician's signature covers where the finding
#: has them, besides its words and the reason, as a reading's seal takes `ask` (Basile,
#: 2026-12-14): the override of a finding that has none of them keeps its signature. One
#: signed without those the finding has, by a version before them or before they were
#: written, is signed once again, and the hint names what its signature did not take (round
#: 1 of #1076).
SIGNED_WHERE_GIVEN = ("where", "ask", "overridden_by")


def _overridden(number: int, who: str, document: dict, record: Path) -> list[Signable]:
    out = []
    for finding in document.get("findings") or []:
        reason = str(finding.get("overridden") or "").strip()
        if finding.get("severity") != "major" or not reason or \
                str(finding.get("resolution") or "").strip():  # fmt: skip
            continue
        key = f"{GATE}/design-override/{number}/{who}/{finding['id']}"
        raised = _finding(
            "design-override-unsigned",
            # What was overridden, and why; who signs is the hint's, as `settle` writes it
            # (round 1 of #313: "nobody has signed" stayed once signed).
            say(
                "design round {number}: {who} {id} is overridden ({reason})",
                number=number,
                who=who,
                id=finding["id"],
                reason=reason if len(reason) <= 100 else cut(reason, 99) + "…",
            ),
            record, severity=WARN,
        )  # fmt: skip
        given = {field: finding[field] for field in SIGNED_WHERE_GIVEN if field in finding}
        digest = digest_of(key, finding.get("finding"), reason, *([given] if given else []))
        fields = [f"`{field}`" for field in given]
        untaken = " and ".join([", ".join(fields[:-1]), fields[-1]] if len(fields) > 1 else fields)
        earlier = ((digest_of(key, finding.get("finding"), reason), untaken),) if given else ()
        out.append(Signable("statistician", key, digest, (raised,), earlier))
    return out


def _read(path: Path) -> dict:
    """A panel or a reading as a mapping, or an empty one where it cannot be read: the
    rounds' own check says why."""
    try:
        document = read_structured(path)
    except ContractError:
        return {}
    return document if isinstance(document, dict) else {}


def _reading(
    project: Project,
    number: int,
    name: str,
    reader: str | None,
    paths: list[Path],
    current: frozenset[str],
    severity: str,
) -> tuple[Report, bool, int, str | None]:
    """What one reading says: the report, whether it read the plan as it stands, how many
    of its major findings are open, and who it says read it (`reviewed_by`), from the files
    it is filed in."""
    label = name if reader is None else f"{name} ({reader})"
    reading = "" if reader is None else f" --reading {reading_word(reader)}"
    report = Report()
    if not paths:
        return report.with_findings(_finding(
            "design-review-missing", say(
                "design round {number}: {label} has not read the plan", number=number, label=label
            ),
            design_record_path(project, number, name, reader), severity=WARN,
            hint=say(
                "once they have, `manuscript-guard review --record {name} --design --round "
                "{number}{reading} --verdict <verdict>`",
                name=name,
                number=number,
                reading=reading,
            ),
        )), False, 0, None  # fmt: skip
    if len(paths) > 1:
        return report.with_findings(_finding(
            "design-duplicate-reading",
            say(
                "design round {number}: {name} has two readings by {reader} ({paths})",
                number=number,
                name=name,
                reader=reader,
                paths=anded([path.name for path in paths]),
            ), paths[1], severity=severity,
            hint="one reader reads a remit once in a design round, and neither is read while "
            "both are there; a second reading of a changed plan is a further design round",
        )), False, 0, None  # fmt: skip
    path = paths[0]
    try:
        document = read_structured(path)
    except ContractError as exc:
        return report.with_findings(_finding("design-review-unreadable", str(exc), path)), \
            False, 0, None  # fmt: skip
    checked = validate(document, "design-review", path, gate=GATE)
    if not checked.ok or not isinstance(document, dict):
        return report.merge(checked), False, 0, None
    misfiled = _misfiled(document, number, name, reader)
    if misfiled is not None:
        return report.with_findings(_finding(
            "design-reading-misfiled", say(
                "design round {number}: {file} {misfiled}",
                number=number,
                file=path.name,
                misfiled=misfiled,
            ),
            path, severity=severity,
            hint="a reading is filed under its reviewer and its reader, and says the same "
            "inside; it is not counted until it does",
        )), False, 0, None  # fmt: skip
    fresh = document["plan_sha256"] in current
    if not fresh:
        report = report.with_findings(_finding(
            "design-review-stale",
            say(
                "design round {number}: {label} read a plan that has changed since",
                number=number,
                label=label,
            ), path,
            severity=WARN, context=f"read {document['reviewed_on']} by "
            f"{document['reviewed_by']}",
            hint=say(
                "the plan or the feasibility results changed after the reading; record a "
                "further design round in which {label} reads the plan as it stands",
                label=label,
            ),
        ))  # fmt: skip
    sealed = _check_seal(
        path, document, number, label, severity,
        f"`manuscript-guard review --seal {name} --design --round {number}{reading}`",
    )  # fmt: skip
    report = report.with_findings(*(
        replace(f, gate=GATE, code=f"design-{f.code}",
                message=say("design {message}", message=ours(f.message)))
        for f in sealed.findings
    ))  # fmt: skip
    # An override is signed by its finding's id, so two findings of one id share one
    # sign-off, and either answers for the other (round 1 of #313).
    repeated = _repeated([f.get("id") for f in document.get("findings") or [] if f.get("id")])
    if repeated:
        report = report.with_findings(_finding(
            "design-finding-id-repeated",
            say(
                "design round {number}: {label} gives {ids} to more than one finding",
                number=number,
                label=label,
                ids=repeated,
            ), path, severity=severity,
            hint="number each finding of a reading once: an answer and a sign-off are held to "
            "the finding by its id",
        ))  # fmt: skip
    opened = 0
    for finding in document.get("findings") or []:
        if finding.get("severity") == "major" and not _answered(finding):
            opened += 1
            report = report.with_findings(_finding(
                "design-major-open",
                say(
                    "design round {number}: {label} {id}: {text}",
                    number=number,
                    label=label,
                    id=finding.get("id"),
                    text=cut(str(finding.get("finding", "")), 120),
                ), path, severity=severity,
                hint="answer it in `resolution` with what the plan now does, or in "
                "`overridden` with why it stands; a design objection answered before the "
                "analysis is one the analysis can still meet",
            ))  # fmt: skip
    return report, fresh, opened, str(document.get("reviewed_by") or "")


def _misfiled(document: dict, number: int, name: str, reader: str | None) -> str | None:
    """Why a named reading is not the one its file name says, or None. The reviewer's plain
    record is read as it stands, as G11 reads a manuscript round's."""
    if reader is None:
        return None
    said = document.get("reader")
    if reading_slug(str(said or "")) != reading_slug(reader):
        return say("is {reader}'s reading and says its reader is {said}" if said else
                   "is {reader}'s reading and says its reader is nobody",
                   reader=reader, said=said)  # fmt: skip
    if document["reviewer"] != name:
        return say("says it is {name}'s remit", name=document["reviewer"])
    if document["round"] != number:
        return say("says it is of design round {round}", round=document["round"])
    return None


def _finding(
    code: str, message: str, path: Path, *, severity: str = FAIL, hint: str | None = None,
    context: str | None = None,
) -> Finding:
    return Finding(gate=GATE, code=code, severity=severity, message=message, path=path,
                   hint=hint, context=context)  # fmt: skip
