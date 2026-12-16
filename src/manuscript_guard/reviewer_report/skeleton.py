"""`review --report FILE.md`: the start of a reviewer's report, from a round's readings.

A section for each remit, in the panel's order, with each reading's major and then minor
findings as its reader wrote them, the reader, the finding's id, its quote and where it says it
stands; the comments counted. Then "How this review was prepared", from facts the toolkit holds
and nothing else: the readings' verdicts and counts and the quotes the seal found, and, from a
saved `audit --json`, the audit's counts, what a match is worth and what the reference list's
lookup found. The Summary and the References are headings for the writer to fill.

Nothing here calls a number verified: a finding is its reader's, a quote was found by the seal,
and a match is said with what it is worth. Nothing reads a clock, so the same round gives the
same bytes; the file is written once, never over one (`auditing.draft.write`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard import __version__

FIRST = (f"Draft from manuscript-guard {__version__}: the panel's findings as its readers wrote "
         "them, and how the review was prepared, from the records; the summary, the prose "
         "that brings the findings together and the references are yours.")  # fmt: skip
#: Said on stderr each time a skeleton is written: each finding's quote is the paper's words.
QUOTES_THE_PAPER = (
    "the report quotes the manuscript (each finding's quote): keep it as you keep the "
    "manuscript, and do not send it, or the manuscript, to a model that does not keep it "
    "confidential"
)
#: The audit's findings under this section are the reference list's (`auditing.report`).
REFERENCES_SECTION = "References (G7)"
#: The codes that say the registries were asked, or would be.
ASKED = ("looked-up", "would-ask")


class RefusedError(Exception):
    """Why the skeleton cannot be written; nothing is."""


@dataclass(frozen=True)
class Reading:
    """One reading of a remit, as the report says it."""

    reviewer: str
    who: str
    document: dict


def write_skeleton(project, target: Path, round_number: int | None,
                   audit_json: Path | None) -> int:  # fmt: skip
    """Write the skeleton to `target` and return the round it was drafted from; raises
    `RefusedError` where it cannot."""
    from manuscript_guard.auditing.draft import refused, write

    said = refused(target, [*([audit_json] if audit_json else [])], "--report")
    if said:
        raise RefusedError(said)
    audit = read_audit(audit_json) if audit_json is not None else None
    number, panel, readings = _round(project, round_number)
    text = skeleton(project, number, panel, readings, audit,
                    audit_json.name if audit_json else None)  # fmt: skip
    try:
        write(target, text)
    except FileExistsError as exc:
        raise RefusedError(f"--report {target}: the file is there already") from exc
    except OSError as exc:
        raise RefusedError(f"--report {target} could not be written: {exc}") from exc
    return number


def read_audit(path: Path) -> dict[str, Any]:
    """A saved `audit --json`, or `RefusedError` saying why it is not one. It is read as the
    audit reads an output, by its byte-order mark: Windows PowerShell 5.1's `>` writes UTF-16
    (`audit.read_text`)."""
    from manuscript_guard.audit import UnreadableText, read_text

    try:
        document = json.loads(read_text(path))
    except FileNotFoundError as exc:
        raise RefusedError(f"--audit {path} does not exist") from exc
    except (OSError, ValueError, UnreadableText) as exc:
        raise RefusedError(f"--audit {path} could not be read as JSON: {exc}") from exc
    counts = document.get("counts") if isinstance(document, dict) else None
    if not (isinstance(counts, dict) and isinstance(counts.get("numbers"), int)
            and isinstance(counts.get("classified"), int)
            and isinstance(document.get("findings"), list)):  # fmt: skip
        raise RefusedError(f"--audit {path} is not what `manuscript-guard audit --json` writes: "
                           "save that command's output and name it")  # fmt: skip
    return document


def _round(project, round_number: int | None) -> tuple[int, dict, list[Reading]]:
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.review import filed_readings, panel_path, panels

    found = panels(project)
    if not found:
        raise RefusedError("there is no review panel: the review-panel skill assembles one")
    number = round_number if round_number is not None else found[-1][0]
    if number not in {n for n, _path in found}:
        raise RefusedError(f"round {number} has no panel (review/panel-{number}.yaml); the "
                           f"rounds are {', '.join(str(n) for n, _ in found)}")  # fmt: skip
    panel = read_structured(panel_path(project, number))
    filed = filed_readings(project, number)
    if not filed or not isinstance(panel, dict):
        raise RefusedError(f"round {number} has no reading the review gate counts: "
                           "`manuscript-guard review` says why")  # fmt: skip
    readings = [Reading(reviewer, str(reader or document.get("reviewed_by") or reviewer),
                        document) for reviewer, reader, _path, document in filed]  # fmt: skip
    return number, panel, readings


# ------------------------------------------------------------------------------ the text


def skeleton(project, number: int, panel: dict, readings: list[Reading],
             audit: dict | None, audit_name: str | None) -> str:  # fmt: skip
    """The skeleton's text."""
    lines = [FIRST, "", "# Report", "", "## Summary", "",
             "_Yours: what the paper claims, and whether its evidence supports it._", ""]
    for reviewer in panel.get("reviewers") or []:
        lines += _remit(reviewer, [r for r in readings if r.reviewer == reviewer.get("id")])
    lines += _prepared(project, number, panel, readings, audit, audit_name)
    lines += ["## References", "",
              "_Yours: number the works this report cites, one entry each with its DOI or "
              "PMID, and cite them by number in brackets. `manuscript-guard review "
              "--report-check` holds each citation to its entry, each work to the registries "
              "and each citing sentence to its passage._", ""]  # fmt: skip
    return "\n".join(lines).rstrip("\n") + "\n"


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


def _remit(reviewer: dict, readings: list[Reading]) -> list[str]:
    lines = [f"## {_one_line(reviewer.get('role') or reviewer.get('id'))}", "",
             f"_Remit: {_one_line(reviewer.get('remit', ''))}_", ""]  # fmt: skip
    if not readings:
        return [*lines, "No reading of this remit is counted in the round.", ""]
    listed = False
    for severity, heading in (("major", "### Major"), ("minor", "### Minor")):
        found = [(reading, finding) for reading in readings
                 for finding in reading.document.get("findings") or []
                 if finding.get("severity") == severity]  # fmt: skip
        if not found:
            continue
        listed = True
        lines += [heading, ""]
        for at, (reading, finding) in enumerate(found, 1):
            lines += _finding(at, reading, finding)
    if not listed:
        lines += ["No major or minor finding.", ""]
    comments = sum(1 for reading in readings for finding in reading.document.get("findings")
                   or [] if finding.get("severity") == "comment")  # fmt: skip
    if comments:
        lines += [f"Comments: {comments}, not listed (`manuscript-guard review` and the records "
                  "hold them).", ""]  # fmt: skip
    return lines


def _finding(at: int, reading: Reading, finding: dict) -> list[str]:
    where = f"; {_one_line(finding['where'])}" if finding.get("where") else ""
    lines = [f"{at}. {_one_line(finding.get('finding', ''))} ({reading.who}, "
             f"{finding.get('id')}{where})", ""]  # fmt: skip
    if finding.get("quote"):
        lines += [f"   > {_one_line(finding['quote'])}", ""]
        if str(finding.get("id")) in _unfound(reading.document):
            lines += ["   (The seal did not find this quote in what the reader read.)", ""]
    return lines


def _unfound(document: dict) -> set[str]:
    """The ids of a sealed reading's findings whose quote the seal did not find."""
    from manuscript_guard.gates.review import quotes_of

    found = quotes_of(document)
    return set() if found is None else set(found[1])


# --------------------------------------------------------- how the review was prepared


def _prepared(project, number: int, panel: dict, readings: list[Reading],
              audit: dict | None, audit_name: str | None) -> list[str]:  # fmt: skip
    opened = f", opened on {panel['opened_on']}" if panel.get("opened_on") else ""
    lines = ["## How this review was prepared", "",
             f"Round {number} of the review panel (review/panel-{number}.yaml){opened}"
             f"{_kept_from(number, panel)}: {len(readings)} "
             f"reading{'s' if len(readings) != 1 else ''}.", "",
             "| Reader | Remit | Verdict | Major | Minor | Comment | Quotes found |",
             "|---|---|---|---|---|---|---|"]  # fmt: skip
    for reading in readings:
        findings = reading.document.get("findings") or []

        def count(severity: str, findings: list = findings) -> int:
            return sum(1 for finding in findings if finding.get("severity") == severity)

        lines.append(f"| {_cell(reading.who)} | {_cell(reading.reviewer)} | "
                     f"{reading.document.get('verdict', '')} | {count('major')} | "
                     f"{count('minor')} | {count('comment')} | {_quotes(reading.document)} |")
    lines += ["", "Quotes found: of a reading's findings that quote the manuscript, how many "
              "quotes the seal found in what its reader read (`review --seal`, `review --run`). "
              "\"not sealed\": the reading carries no seal, or no longer reads as sealed, and "
              "its quotes are not counted; \"not checked\": sealed before quotes were looked "
              "for.", ""]  # fmt: skip
    return lines + _audit_lines(audit, audit_name)


def _kept_from(number: int, panel: dict) -> str:
    """What the panel's `blinded` records, and only that: whether its readers were kept from
    the earlier rounds' findings, which a first round has none of. It says nothing of whose
    names the readers saw, which is what an editor reads "blind" as."""
    if number <= 1:
        return ""
    kept = "kept from" if panel.get("blinded") else "not kept from"
    return f", its readers {kept} the earlier rounds' findings"


def _cell(text: str) -> str:
    return _one_line(text).replace("|", "\\|")


def _quotes(document: dict) -> str:
    """What the seal found of a reading's quotes, as the table says it."""
    from manuscript_guard.gates.review import quotes_of, reading_digest

    sealed = document.get("reading_sha256")
    if sealed is None or reading_digest(document) != sealed:
        return "not sealed"
    if not any(finding.get("quote") for finding in document.get("findings") or []):
        return "none quoted"
    found = quotes_of(document)
    if found is None:
        return "not checked"
    anchored, unanchored = found
    return f"{len(anchored)} of {len(anchored) + len(unanchored)}"


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def _audit_lines(audit: dict | None, name: str | None) -> list[str]:
    """What a saved `audit --json` says, in sentences; that it was not given, where not."""
    if audit is None:
        return ["The audit's figures were not given: name a saved `manuscript-guard audit "
                "--json` with `--audit` for its counts, what a match is worth and what the "
                "reference list's lookup found.", ""]  # fmt: skip
    counts = audit["counts"]
    lines = [f"The audit ({name}): {_n(counts['numbers'], 'number')} read, "
             f"{counts['classified']} of them set aside as conventions and references "
             "(years, citation and figure numbers and the like)."]  # fmt: skip
    if audit.get("compared"):
        lines.append(
            f"Compared with the outputs given: {counts.get('matched', 0)} found there, "
            f"{counts.get('found_only_as_a_rounding', 0)} found only as a rounding, "
            f"{counts.get('found_only_as_a_percentage', 0)} only as a percentage, and "
            f"{counts.get('not_found', 0)} not found.")  # fmt: skip
    else:
        lines.append("No number was compared with outputs: none were given.")
    worth = audit.get("what_a_match_is_worth")
    if isinstance(worth, dict) and "integers_1_100" in worth:
        lines.append(
            f"What a match is worth: {_share(worth['integers_1_100'])} of the integers from 1 "
            f"to 100, {_share(worth.get('integers_1_1000'))} of those from 1 to 1000 and "
            f"{_share(worth.get('two_decimals'))} of two-decimal numbers would match the "
            f"outputs by chance. {worth.get('verdict', '')}".rstrip())  # fmt: skip
    lines.append(_references(audit))
    return [" ".join(lines), ""]


def _share(value: object) -> str:
    return f"{round(float(value) * 100)}%" if isinstance(value, (int, float)) else "not given"


def _references(audit: dict) -> str:
    """The reference list's entries, and what the audit said of them by code."""
    entries = int(audit["counts"].get("reference_entries", 0))
    codes: dict[str, int] = {}
    for finding in audit["findings"]:
        if isinstance(finding, dict) and finding.get("section") == REFERENCES_SECTION:
            code = str(finding.get("code"))
            codes[code] = codes.get(code, 0) + 1
    said = f"The reference list: {_n(entries, 'entry', 'entries')}."
    if not any(code in codes for code in ASKED):
        said += " The registries were not asked about them (no `--lookup`)."
    if codes:
        said += " What the audit said of it, by code: " + "; ".join(
            f"{code}: {count}" for code, count in sorted(codes.items())) + "."
    return said
