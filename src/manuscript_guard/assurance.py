"""What `check` assures, dimension by dimension, and what it leaves to people.

A run with no failure reads as "the paper is right", and it says much less: each gate holds
one thing to a record, and some things no gate looks at. So `check` ends by grouping what it
did by what it is about. For each dimension it says which gates checked it by machine and
what they found, what was recorded and by whom and when, and, in words, what no gate
decides. There is no score and no percentage, since a single number would be read as the
verdict this is not. The exit code is the findings' at the project's stage, as before.

The three kinds of statement are the evidence the toolkit has: a deterministic check that
ran, a record somebody made (a panel's reading, a figure review, a value attested, a re-run
of the analysis), and nothing.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, WARN, Report

#: Where `verify` records its last run, in the project's build folder: it says what this
#: checkout re-ran, so it is never committed.
VERIFIED = "verify.json"
VERIFIED_SCHEMA = "manuscript-guard/verify-run/1"


@dataclass(frozen=True)
class Dimension:
    name: str
    gates: tuple[str, ...]
    #: What no gate decides in this dimension, said in words wherever the check is printed:
    #: a clause that follows "not checked:".
    unchecked: str


DIMENSIONS = (
    Dimension(
        "computational reproducibility", ("G1",),
        "whether the analysis gives these results when run again, which "
        "`manuscript-guard verify` tests in a copy",
    ),
    Dimension(
        "numerical provenance", ("G2", "G3", "G7", "G8"),
        "whether a number is the right one to report; each is held to the result or source "
        "it is bound to",
    ),
    Dimension(
        "reporting completeness", ("G4", "G5", "G13"),
        "whether an item is reported well; each is held to being answered",
    ),
    Dimension(
        "methodological validity", ("G9", "G12", "G15"),
        "whether the design supports the conclusion",
    ),
    Dimension(
        "data", ("G16",),
        "whether a value is right: one the data dictionary allows can still be wrong, and "
        "a check the dictionary does not declare is not made",
    ),
    Dimension(
        "literature", ("G7",),
        "whether a source supports what the paper says of it, beyond the words quoted from "
        "it",
    ),
    Dimension(
        "review", ("G10", "G11"),
        "whether the readers were right; each review is held to what it read",
    ),
    Dimension(
        "language and writing", ("G6", "G14"),
        "whether the paper is clear",
    ),
)

#: A gate `check` names otherwise when it stops: the reporting gate's findings are G5's, and
#: it stops as G8r (round 1 of #306).
STOPPED_AS = {"G8r": "G5"}

#: The count that says how much a gate read, where reading nothing is worth saying.
READ = {
    "G1": "fragments_checked", "G2": "numeric_atoms", "G3": "figures_checked",
    "G5": "checklists", "G6": "prose_words", "G7": "citations", "G9": "analysis_files",
    "G10": "figures_reviewed", "G11": "review_rounds", "G12": "design_sections",
    "G13": "revision_rounds", "G14": "abbreviations_read", "G15": "models",
}  # fmt: skip


def assurance(report: Report, project: Project) -> list[str]:
    """The lines `check` prints after its findings: one block a dimension."""
    lines = ["What was checked, by what (no score: none of this says the paper is right):"]
    recorded = {
        "computational reproducibility": [*_verified(project), *_harvested(project)],
        "literature": [*_attested(project), *_excepted(report), *_passages(report, project),
                       *_currency(report, project), *_novelty(report)],
        "methodological validity": ["no review of the design", *_similar(report)],
        "review": [*_rounds(project), *_comments(project), *_figures(project)],
    }
    for dimension in DIMENSIONS:
        lines.append(f"  {dimension.name}")
        lines.append(f"    checked:     {_machine(report, dimension.gates)}")
        lines.append(f"    not checked: {dimension.unchecked}")
        for said in recorded.get(dimension.name, []):
            lines.append(f"    recorded:    {said}")
    return lines


def _machine(report: Report, gates: tuple[str, ...]) -> str:
    """What the dimension's gates found: failures and warnings, and which read nothing or
    did not run."""
    found = [f for f in report.findings if STOPPED_AS.get(f.gate, f.gate) in gates]
    failing = sum(f.severity == FAIL for f in found)
    warning = sum(f.severity == WARN for f in found)
    said = f"{', '.join(gates)}: {failing} failing, {warning} warning{'' if warning == 1 else 's'}"
    stopped = sorted(
        {STOPPED_AS.get(f.gate, f.gate) for f in found if f.code == "gate-errored"},
        key=gates.index,
    )
    empty = [
        gate for gate in gates
        if gate not in stopped and gate in READ and report.counts.get(READ[gate], 0) == 0
    ]  # fmt: skip
    if stopped:
        said += f"; {', '.join(stopped)} did not run"
    if empty:
        said += f"; {', '.join(empty)} read nothing"
    return said


def _verified(project: Project) -> list[str]:
    """What the last `verify` in this checkout said, and whether the results are still the
    ones it re-ran."""
    path = project.path("build") / VERIFIED
    try:
        record = read_structured(path)
    except ContractError:
        record = None
    if not isinstance(record, dict) or record.get("schema") != VERIFIED_SCHEMA:
        return ["no run of `verify` in this checkout"]
    when, total = record.get("ran_on", "an unrecorded date"), record.get("values", 0)
    said = f"`verify` re-ran the analysis on {when}: {record.get('reproduced', 0)} of {total} " \
        "values reproduced"  # fmt: skip
    left = record.get("not_rerun")
    if isinstance(left, list) and left:
        said += f"; {len(left)} fragment{'s' if len(left) > 1 else ''} not re-run"
    if not record.get("ok"):
        said += "; it did not pass"
    # A re-run with another R or Python than the results were written with, or another R
    # than renv.lock pins, is no reproduction of them as written (rounds 1 and 2 of #820).
    for code, clause in (("rerun-other-interpreter", "the R or Python the results were written "
                          "with"), ("rerun-r-not-locked", "the R renv.lock pins")):  # fmt: skip
        other = [entry["message"] for entry in record.get("environment") or []
                 if isinstance(entry, dict) and entry.get("code") == code
                 and isinstance(entry.get("message"), str)]  # fmt: skip
        if other:
            said += f"; not with {clause} ({'; '.join(other)})"
    if fragments_digest(project) != record.get("results_sha256"):
        said += "; the results have changed since"
    return [said]


def _harvested(project: Project) -> list[str]:
    """The fragments `harvest` read from outputs, and what covers each: a site's receipt, a
    run of `verify` that reproduced it, or the declaration in harvest.yaml alone."""
    from manuscript_guard.harvest import standing

    said: dict[str, int] = {}
    results = project.path("results")
    for path in sorted(results.glob("*.json")) if results.is_dir() else []:
        harvested = _read(path).get("provenance", {})
        harvested = harvested.get("harvested") if isinstance(harvested, dict) else None
        if isinstance(harvested, dict):
            covered = standing(project.path("build"), path, harvested)
            said[covered] = said.get(covered, 0) + 1
    if not said:
        return []
    words = {"declared": "declared, by harvest.yaml alone", "reproduced": "reproduced by `verify`",
             "receipt": "run at the site its receipt names"}  # fmt: skip
    total = sum(said.values())
    return [f"{total} results file{'s' if total > 1 else ''} harvested from outputs: "
            + "; ".join(f"{said[k]} {words[k]}" for k in words if k in said)]


def fragments_digest(project: Project) -> str:
    """One digest of the results fragments as they are on disk, by name and bytes."""
    return results_digest(project.path("results"))


def results_digest(results: Path) -> str:
    """`fragments_digest` of a folder of results: what VERIFICATION.json records, which
    `audit --package` recomputes from the results a package holds."""
    digest = hashlib.sha256()
    for path in sorted(results.glob("*.json")) if results.is_dir() else []:
        digest.update(path.name.encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def record_verified(project: Project, result) -> Path:
    """Write what `verify` found, for `check` to say: when, how many of the values on disk
    it reproduced, the fragments it did not re-run, whether it passed, and the results it
    re-ran. Rounds 1 and 2 of #306: counted from the fragments that re-ran alone, a skipped or
    a failed one went unsaid, and "31 of 31" was printed of an analysis not all re-run. A
    fragment not re-run carries no values in the comparison, so its values are counted from
    the file, as `verify` counts them."""
    from manuscript_guard.verify import ENVIRONMENT_CODES, _values_of, to_report

    comparisons = result.comparisons
    left = [name for name, _why in result.skipped] + [c.fragment for c in comparisons if not c.ran]
    on_disk = 0
    for name in left:
        document = _read(project.path("results") / name)
        on_disk += len(_values_of(document)) if document else 0
    path = project.path("build") / VERIFIED
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": VERIFIED_SCHEMA,
        "ran_on": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        # A version found other on the re-run is a value on disk too, and counted as the
        # fragments not re-run count it (round 2 of #306).
        "values": on_disk + sum(
            len(c.agreed) + len(c.differed) + len(c.only_on_disk) + len(c.environment)
            for c in comparisons if c.ran
        ),
        "reproduced": sum(len(c.agreed) for c in comparisons),
        "not_rerun": left,
        # Each fragment whose every value the re-run reproduced, by the digest it had: G1
        # says a harvested one is covered while it is that file (`harvest.standing`).
        "fragments_reproduced": {
            c.fragment: _digest(project.path("results") / c.fragment) for c in comparisons if c.ok
        },
        "ok": bool(result.ok),
        "results_sha256": fragments_digest(project),
        # What ran each script, and where it was not what wrote the results, for `check` to
        # say (round 1 of #820).
        "interpreters": {
            c.fragment: dict(zip(("language", "version", "program"), c.interpreter, strict=True))
            for c in comparisons if c.interpreter is not None
        },
        "environment": [{"code": f.code, "message": f.message}
                        for f in to_report(result).warnings if f.code in ENVIRONMENT_CODES],
    }
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _rounds(project: Project) -> list[str]:
    """The panel's last round with readings: its number, its readers and when they read."""
    from manuscript_guard.gates.review import review_root

    rounds: dict[int, list[tuple[str, str]]] = {}
    for path in review_root(project).glob("round-*/*.yaml"):
        number = path.parent.name.removeprefix("round-")
        record = _read(path)
        if number.isdigit() and record.get("reviewed_by"):
            readers = rounds.setdefault(int(number), [])
            readers.append((str(record["reviewed_by"]), str(record.get("reviewed_on", ""))))
    if not rounds:
        return ["no panel's reading"]
    last = max(rounds)
    readers = sorted({by for by, _on in rounds[last]})
    dates = sorted({on for _by, on in rounds[last] if on})
    return [
        f"{len(rounds)} panel round{'s' if len(rounds) > 1 else ''} read; the last, round "
        f"{last}, by {', '.join(readers)}" + (f" on {dates[-1]}" if dates else "")
    ]


def _comments(project: Project) -> list[str]:
    """The co-authors' Word comments `import` filed, and how many are still unanswered."""
    from manuscript_guard.filed_comments import records

    findings = []
    for path in records(project):
        listed = _read(path).get("findings")
        # One the schema refuses is G11's to report, as it is G11's to count.
        findings += [f for f in listed if isinstance(f, dict)] if isinstance(listed, list) else []
    if not findings:
        return []
    open_ = sum(
        1
        for f in findings
        if not (str(f.get("resolution") or "").strip() or str(f.get("overridden") or "").strip())
    )
    return [
        f"{len(findings)} comment{'s' if len(findings) > 1 else ''} from Word filed, "
        f"{open_} of them unanswered"
    ]


def _figures(project: Project) -> list[str]:
    """Who reviewed the figures, and the last time one was. Of a figure read again the newest
    reading alone: the run rests on none before it."""
    from manuscript_guard.earlier_readings import is_earlier

    records = sorted(project.path("figures").rglob("*.review.yaml"))
    reviews = [_read(path) for path in records if not is_earlier(path)]
    reviews = [review for review in reviews if review.get("reviewed_by")]
    if not reviews:
        return []
    readers = sorted({str(review["reviewed_by"]) for review in reviews})
    dates = sorted(str(review.get("reviewed_on", "")) for review in reviews)
    when = (f", the last on {dates[-1]}" if len(reviews) > 1 else f" on {dates[-1]}") \
        if dates[-1] else ""  # fmt: skip
    return [
        f"{len(reviews)} figure review{'s' if len(reviews) > 1 else ''}, by "
        f"{', '.join(readers)}{when}"
    ]


def _attested(project: Project) -> list[str]:
    """The values a person attested having read in a source the toolkit could not store."""
    from manuscript_guard.contracts.literature import ATTESTED_FILE

    entries = _read(project.path("literature") / ATTESTED_FILE).get("entries")
    if not isinstance(entries, list):
        return []
    attested = [e for e in entries if isinstance(e, dict) and e.get("attested_by")]
    if not attested:
        return []
    people = sorted({str(entry["attested_by"]) for entry in attested})
    return [
        f"{len(attested)} value{'s' if len(attested) > 1 else ''} attested as read in a source "
        f"that could not be stored, by {', '.join(people)}"
    ]


def _excepted(report: Report) -> list[str]:
    """How many cited works are stored, and how many have an exception a person signed, as G7
    counted them (`gates/gathered.py`): the second rest on that person's word."""
    cited = report.counts.get("sources_cited", 0)
    if not cited:
        return []
    stored = report.counts.get("sources_stored", 0)
    excepted = report.counts.get("sources_excepted", 0)
    left = report.counts.get("sources_not_gathered", 0)
    said = f"cited works with a stored copy: {stored} of {cited}"
    if excepted:
        said += (f"; {excepted} with an exception a person signed, saying the document cannot be "
                 "had")  # fmt: skip
    if left:
        said += f"; {left} with neither"
    return [said]


def _similar(report: Report) -> list[str]:
    """The methods of similar studies `design/methods_review.yaml` records, as G12 counted
    them: how many rest on a standard and a domain it knows, and how many a person decided.
    Whether an appraisal is right is not among them."""
    methods = report.counts.get("similar_methods", 0)
    if not methods:
        return []
    studies = report.counts.get("similar_studies", 0)
    return [
        f"methods of similar studies: {methods} from {studies} "
        f"stud{'y' if studies == 1 else 'ies'}, "
        f"{report.counts.get('similar_methods_appraised', 0)} judged against a named "
        f"standard, {report.counts.get('similar_methods_decided', 0)} decided by a person"
    ]


def _passages(report: Report, project: Project) -> list[str]:
    """How many cited statements carry a passage of a work they cite, and how many passages a
    person judged against the sentence the manuscript has, as G7 counted them, and by whom.
    Neither a judgement a model's name signs, which G7 refuses, nor one of a stale passage is
    counted, nor named (rounds 1 and 2 of #374: both were said to be recorded)."""
    from manuscript_guard.gates.passages import current_judges

    total = report.counts.get("cited_statements", 0)
    if not total:
        return []
    carrying = report.counts.get("cited_statements_with_passage", 0)
    said = f"cited statements with a passage of a work they cite: {carrying} of {total}"
    judged = report.counts.get("passages_judged", 0)
    if judged:
        try:
            people = current_judges(project)
        except ContractError:  # a manuscript that cannot be read: `check` has said so
            people = []
        said += (
            f"; passages judged against their sentence by a person: {judged}"
            + (f", by {', '.join(people)}" if people else "")
        )
    return [said]


def _novelty(report: Report) -> list[str]:
    """How many claims of novelty or absence the list read, how many rest on a recorded
    search within six months, how many on one older, and how many a person said are no claim.
    Whether a claim is true is not among them: the search is graded, not the novelty."""
    claims = report.counts.get("novelty_claims", 0)
    if not claims:
        return []
    return [f"claims of novelty or absence: {claims}, {report.counts.get('novelty_searched', 0)} "
            f"searched, {report.counts.get('novelty_stale', 0)} searched more than six months "
            f"ago, {report.counts.get('novelty_not_claims', 0)} no claim by a person's word"]


def _currency(report: Report, project: Project) -> list[str]:
    """How many entries on whether a cited work is still the one to cite the rules decided,
    and from whose readings, one reader who read an entry twice said so; and how many a
    person decided. Whether a reading is right is not among them."""
    from manuscript_guard.gates.currency import readers_of

    entries = report.counts.get("currency_entries", 0)
    if not entries:
        return []
    by_rules = report.counts.get("currency_by_rules", 0)
    said = (f"entries on whether a cited work is still the one to cite: {entries}, "
            f"{by_rules} decided by the rules")  # fmt: skip
    if by_rules:
        try:
            readers = readers_of(project)
        except ContractError:  # a file that cannot be read: `check` has said so
            readers = []
        said += f" from readings by {'; '.join(readers)}" if readers else ""
    return [said + f", {report.counts.get('currency_by_person', 0)} by a person"]


def _read(path: Path) -> dict:
    """A record as a mapping, or an empty one where it cannot be read: the gates say why."""
    try:
        record = read_structured(path)
    except ContractError:
        return {}
    return record if isinstance(record, dict) else {}
