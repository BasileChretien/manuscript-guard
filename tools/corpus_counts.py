"""The counts the false-alarm page is drawn from, `docs/false-alarms.yaml`, made from a run of
the corpus and its verdicts.

`python tools/corpus.py counts <run>` writes them; `tools/false_alarms.py` draws
`docs/false-alarms.md` from them, with no corpus. It is one of the two files the corpus tool
writes inside the checkout (the other is the editor's records, below), and it holds counts
only: for each paper, report and code of the run, the warnings the run gave and, among them,
the judged ones that were true and false. A paper is named by its slug, its format and its
field, never by its title or its text, and no finding's message, context or sentence is read
into it. The verdicts quote the papers, and the papers are not this repository's to publish
(docs/corpus.md).

The held-out set is counted at a milestone only (Basile, 2026-11-23), and its section is
kept as it stands when the tuning corpus is counted again. Its papers are numbered, not named,
and its rows name no code: builders never see its papers, and a row by code would point them
at the codes it fails on (Basile, 2026-11-25).

`counts` writes the editor's records too, `src/manuscript_guard/data/finding_records.json`
(Basile, 2026-11-25, "Merge, then one source"): for each kind of finding of the editor's
report (`auditing.editor.KINDS`), how many judged findings of it were right, in how many
papers, and the share right, weighted as the page's shares are. A kind is a finding's, not a
code's, so that a code the report parts between kinds is counted in each apart. The notes,
which the page leaves out since they accuse nothing, count for a kind that the audit gives
only as notes, whatever `check` warns of; and a kind the run's audits give in no form counts
its judged warnings, or with none its judged notes.
"""

from __future__ import annotations

import collections
import datetime
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml
from corpus_judging import EXPECTED_IN_NEW_PROJECT, NOTICES, code_of
from corpus_keys import parts
from corpus_match import loud
from corpus_run import CorpusError, load_json
from false_alarms import share

#: What a stratum is counted by: its paper, its report and its code.
REPORTS = ("audit", "audit-pdf", "check", "compare")
#: A code as a run's findings give it, gate and code; and a paper's format and field.
CODE = re.compile(r"[A-Za-z0-9]+/[a-z0-9][a-z0-9-]*")
WORD = re.compile(r"[a-z0-9][a-z0-9-]*")
SOURCE = re.compile(r"[a-z0-9][a-z0-9-]*(:[a-z0-9][a-z0-9-]*)?")
FORMATS = ("docx", "pdf", "latex", "markdown")

HEADER = """\
# The counts docs/false-alarms.md is drawn from. Written by `python tools/corpus.py counts`
# from a run of the corpus and its verdicts, and never edited by hand: docs/corpus.md, "The
# false-alarm page". Counts only: no paper's title or text, no finding's message.
#
# papers   each paper of the run: its format, its field and where it was found
# given    the warnings and failures about the paper the run gave, by report and code, in
#          every paper
# strata   [paper, report, code, warnings, judged true, judged false], where a judged warning
#          of that code stands in that paper's report: warnings counts all of them there
# heldout  the held-out papers at their last milestone, numbered, each with its format alone;
#          each row is one report and code of one paper, [paper, report, warnings, judged
#          true, judged false], the code unnamed
"""


def about_the_paper(finding: dict, report: str) -> bool:
    """Whether a finding is about the paper: not a reading notice, nor in `check` one of the
    codes every new project gives before anyone writes in it."""
    return finding.get("code") not in NOTICES and not (
        report == "check" and finding.get("code") in EXPECTED_IN_NEW_PROJECT)


def accuses(finding: dict, report: str) -> bool:
    """Whether a finding is a warning or a failure about the paper: a note or a question
    accuses nothing."""
    return loud(finding) and not finding.get("question") and about_the_paper(finding, report)


def warnings(found: list[dict], report: str) -> collections.Counter:
    """The warnings and failures about the paper in a report, by code."""
    return collections.Counter(code_of(f) for f in found if accuses(f, report))


def strata(run, rows: list[dict]) -> tuple[dict, list[list]]:
    """The warnings of a run by report and code, and one row for each paper, report and code
    that holds a judged warning: the judged findings `measure` reports under their own code,
    the rest left out (asked, elsewhere and gone accuse nothing under it)."""
    given: dict[str, collections.Counter] = {}
    at = {}
    for slug, report, found in run.all_reports():
        said = warnings(found, report)
        given.setdefault(report, collections.Counter()).update(said)
        at.update({(slug, report, code): n for code, n in said.items()})
    judged: dict[tuple, list[int]] = collections.defaultdict(lambda: [0, 0])
    for row in rows:
        if row["state"] == "reported" and not row["notice"] and not row.get("held_by"):
            judged[(row["slug"], row["report"], row["code"])][row["verdict"] == "false"] += 1
    out = []
    for where in sorted(judged):
        true, false = judged[where]
        if true + false > at.get(where, 0):
            raise CorpusError(f"{' '.join(where)}: {true + false} judged warnings, more than the "
                              f"{at.get(where, 0)} the run gave there")  # fmt: skip
        out.append([*where, at[where], true, false])
    return {report: dict(sorted(given[report].items())) for report in REPORTS
            if given.get(report)}, out


# --- the editor's records ---------------------------------------------------------------

#: A record counts the warnings and failures of a kind where the audit gives any, or its notes
#: where it gives only those; where it gives neither, its judged warnings, else judged notes.
WARNINGS, NOTES = "warnings", "notes"
#: The reports that are the audit's own, which the editor's report is.
AUDITS = ("audit", "audit-pdf")


def editor():
    """The editor's table, from the source beside this tool and not from an installed copy."""
    source = str(Path(__file__).resolve().parent.parent / "src")
    if source not in sys.path:
        sys.path.insert(0, source)
    from manuscript_guard.auditing import editor as table

    return table


def kind_of(finding: dict) -> str | None:
    """The kind of the editor's report a run's finding is of, by its gate, code, severity,
    question and subject, the last from its key (`G6|model-artefact|placeholder-word: todo|…`);
    None where the report puts it in what the check read or in the summary line, or names no
    kind for it. A kind that asks what the Word file holds is not told from a finding alone."""
    table = editor()
    key = finding.get("key")
    item = SimpleNamespace(
        gate=finding.get("gate"), code=finding.get("code"),
        severity=str(finding.get("severity")).lower(), question=bool(finding.get("question")),
        subject=parts(key)[2] if isinstance(key, str) else None, path=None)  # fmt: skip
    kind = table.kind_of(item, None)
    if kind.part in (table.READ, table.SUMMARY) or kind is table.FURTHER:
        return None
    return kind.name


def _units(finding: dict) -> int:
    """How many things a finding says: the forms of a question that lists several, else one."""
    forms = finding.get("forms")
    return len(forms) if isinstance(forms, list) and forms else 1


def editor_records(run, rows: list[dict]) -> tuple[dict, int]:
    """Each kind's judged findings in a run, the judged of it weighted as a page's share, and
    how many judged findings were left out because they are of more kinds than one (those of
    no kind, `check`'s and `compare`'s own say, are not counted among them).

    A judged finding counts under the kind of the run's finding it is matched to, where that
    has its own code: a verdict on one code says nothing of a finding of another at its place.
    A finding judged a warning counts with the warnings; one the run gives as a note or a
    question, with the notes, under the forms a question lists. Each paper's judged findings
    stand for all that the run gave there of the code and basis, as the page's rows do (Basile,
    2026-11-25). A kind the audit gives a warning of, in any paper, is counted in its
    warnings, whatever was judged; one the audit only notes, in its notes; and one the run's
    audits give in no form, in what was judged of it, the warnings first."""
    given: collections.Counter = collections.Counter()
    warned: set[str] = set()
    noted: set[str] = set()
    for slug, report, found in run.all_reports():
        for f in found:
            kind = about_the_paper(f, report) and kind_of(f)
            if kind:
                basis, n = (WARNINGS, 1) if accuses(f, report) else (NOTES, _units(f))
                given[(kind, basis, slug, report, code_of(f))] += n
                if report in AUDITS:
                    (warned if basis == WARNINGS else noted).add(kind)
    judged: dict[tuple, list[int]] = collections.defaultdict(lambda: [0, 0])
    left = 0
    for row in rows:
        # A row another holds its finding for is counted for that one (`held_once`).
        if row["notice"] or row["state"] not in ("reported", "asked") or row.get("held_by"):
            continue
        found = run.findings(row["slug"], row["report"]) or []
        kinds = {(kind_of(found[i]), accuses(found[i], row["report"]))
                 for i in row["used"] if code_of(found[i]) == row["code"]}
        loud_kinds = {k for k, accusing in kinds if k and accusing}
        quiet_kinds = {k for k, accusing in kinds if k and not accusing}
        reported = row["state"] == "reported"
        chosen = loud_kinds if reported else quiet_kinds
        if len(chosen) != 1:
            left += len(chosen) > 1
            continue
        where = (next(iter(chosen)), WARNINGS if reported else NOTES, row["slug"],
                 row["report"], row["code"])  # fmt: skip
        judged[where][row["verdict"] == "false"] += 1
    by_kind: dict[str, dict[str, list[tuple]]] = collections.defaultdict(
        lambda: {WARNINGS: [], NOTES: []})
    for where in sorted(judged):
        kind, basis, slug, _report, _code = where
        true, false = judged[where]
        # A question's list holds each form once, and may be judged by its form and as a whole:
        # the notes have no page to hold them to, so it weighs as much as was judged.
        n = given[where] if basis == WARNINGS else max(given[where], true + false)
        if true + false > n:
            raise CorpusError(f"{' '.join(where)}: {true + false} judged {basis}, more than "
                              f"the {n} the run gave there")  # fmt: skip
        by_kind[kind][basis].append((slug, n, true, false))
    out = {}
    for kind in (k.name for k in editor().KINDS):
        if kind not in by_kind:
            continue
        judged_of = by_kind[kind]
        if kind in warned:
            basis = WARNINGS
        elif kind in noted:
            basis = NOTES
        else:
            basis = WARNINGS if judged_of[WARNINGS] else NOTES
        rows_of = judged_of[basis]
        if not rows_of:
            continue
        measured = share(rows_of)
        out[kind] = {"basis": basis, "papers": measured.papers, "judged": measured.judged,
                     "true": measured.true, "right": round(1 - measured.share, 4)}  # fmt: skip
    return out, left


def records_document(run, rows: list[dict]) -> tuple[dict, int]:
    """The records file's content: what it was counted on, and the kinds."""
    kinds, left = editor_records(run, rows)
    made_of = made(run)
    return {"measured": {k: made_of[k] for k in ("run", "commit", "version")},
            "kinds": kinds}, left


def check_records(document: object, names: frozenset[str]) -> None:
    """Refuse a records file that holds anything but the counts and the names they are counted
    by, the report's kinds."""
    if not isinstance(document, dict) or set(document) != {"measured", "kinds"}:
        raise CorpusError("the records hold `measured` and `kinds`, and nothing else")
    measured, kinds = document["measured"], document["kinds"]
    if not isinstance(measured, dict) or set(measured) != {"run", "commit", "version"} or not (
            all(isinstance(v, str) for v in measured.values())
            and re.fullmatch(r"[0-9a-f]{40}", measured["commit"])
            and re.fullmatch(rf"(main-)?{measured['commit'][:9]}", measured["run"])
            and re.fullmatch(r"\d+\.\d+\.\d+", measured["version"])):  # fmt: skip
        raise CorpusError("the records' `measured` is a main run, its commit and its version")
    if not isinstance(kinds, dict):
        raise CorpusError("the records' `kinds` is a mapping of each kind to its counts")
    for name, said in kinds.items():
        if name not in names:
            raise CorpusError(f"the records' {name!r} is no kind of the editor's report")
        if not isinstance(said, dict) or set(said) != {"basis", "papers", "judged", "true",
                                                       "right"}:  # fmt: skip
            raise CorpusError(f"the records' {name}: basis, papers, judged, true and right")
        whole = [said[k] for k in ("papers", "judged", "true")]
        if any(isinstance(v, bool) or not isinstance(v, int) for v in whole):
            raise CorpusError(f"the records' {name}: whole numbers of papers and judged")
        papers, judged, true = whole
        if said["basis"] not in (WARNINGS, NOTES) or not 0 <= true <= judged or papers < 1:
            raise CorpusError(f"the records' {name}: {said!r} is no record")
        right = said["right"]
        if isinstance(right, bool) or not isinstance(right, (int, float)) or not 0 <= right <= 1:
            raise CorpusError(f"the records' {name}: a share right from 0 to 1")


def papers(root: Path, run) -> dict[str, list[str]]:
    """Each paper of the run, removed ones apart, with its format, its field and where it was
    found, as its meta.json names them."""
    out = {}
    for folder in sorted(p for p in run.folder.iterdir() if p.is_dir()):
        if folder.name in run.removed:
            continue
        meta = load_json(root / "corpus" / folder.name / "meta.json")
        if not isinstance(meta, dict):
            raise CorpusError(f"{folder.name}: no corpus/{folder.name}/meta.json to give its "
                              "format, field and source")  # fmt: skip
        said = [str(meta.get(k, "")) for k in ("format", "field", "source")]
        if said[0] not in FORMATS or not WORD.fullmatch(said[1]) or not SOURCE.fullmatch(said[2]):
            raise CorpusError(f"{folder.name}: its meta.json names no format of {FORMATS}, or no "
                              "field or source in lower-case letters, digits, '-' and "
                              "':'")  # fmt: skip
        out[folder.name] = said
    return out


def made(run) -> dict:
    """The commit and version the run's `run.json` names."""
    said = load_json(run.folder / "run.json")
    if not isinstance(said, dict) or not said.get("sha") or not said.get("version"):
        raise CorpusError(f"{run.name}: its run.json names no sha or version")
    return {"run": run.name, "commit": str(said["sha"]), "version": str(said["version"])}


#: The reasons the corpus tool leaves a verdict out for, kept by name: any other verdict word
#: is a judge's own, counted as "verdict other" so that its words go nowhere.
REASONS = ("verdict miss", "verdict unclear", "paper removed after judging",
           "no finding in the packet at its index")  # fmt: skip


def verdicts(rows: list[dict], skipped: dict) -> dict:
    """How many verdicts were read, the first packets' and the batches', and those left out."""
    left = collections.Counter({reason: n for reason, n in skipped.items() if reason in REASONS})
    left["verdict other"] += sum(n for reason, n in skipped.items() if reason not in REASONS)
    return {"first": sum(not r["batch"] for r in rows), "batches": sum(bool(r["batch"])
            for r in rows), "left_out": dict(sorted((+left).items()))}  # fmt: skip


def tuning(root: Path, run, result: dict) -> dict:
    """The tuning corpus's section: the run, the papers, the warnings and the strata."""
    given, rows = strata(run, result["findings"])
    return {**made(run), "date": datetime.date.today().isoformat(),
            "verdicts": verdicts(result["findings"], result["skipped"]),
            "papers": papers(root, run), "given": given, "strata": rows}  # fmt: skip


def heldout(root: Path, run, result: dict, milestone: int) -> dict:
    """The held-out set's section: its papers numbered in the order of their slugs, each with
    its format alone, since a field and a source beside it could name the paper; and one row
    for each report and code of a paper, its report named and its code not."""
    named = papers(root, run)
    number = {slug: f"h{n:02d}" for n, slug in enumerate(named, 1)}
    _, rows = strata(run, result["findings"])
    return {**made(run), "milestone": milestone,
            "papers": {number[slug]: said[0] for slug, said in named.items()},
            "strata": [[number[slug], report, n, true, false]
                       for slug, report, _code, n, true, false in rows]}  # fmt: skip


def write(path: Path, document: dict) -> None:
    """The counts, in the order the page reads them, a row to a line."""

    class Rows(yaml.SafeDumper):
        pass

    def row(dumper: yaml.SafeDumper, data: list) -> yaml.Node:
        flow = not any(isinstance(item, (list, dict)) for item in data)
        return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flow)

    Rows.add_representer(list, row)
    text = yaml.dump(document, Dumper=Rows, sort_keys=False, allow_unicode=False, width=100)
    path.write_text(HEADER + text, "utf-8", newline="\n")


def write_records(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, indent=1, ensure_ascii=True) + "\n", "utf-8",
                    newline="\n")  # fmt: skip


def read(path: Path) -> dict:
    if not path.is_file():
        return {}
    said = yaml.safe_load(path.read_text("utf-8"))
    return said if isinstance(said, dict) else {}
