"""G1 of a fragment `harvest` wrote: is the output still the one read, and what covers it?

A harvested fragment is held as an emitted one is, its inputs, its script and its digest
(`gates/freshness.py`), and to three more things:

- the output it was read from: one changed since fails (`harvested-output-changed`), as an
  input does, and one gone fails (`harvested-output-missing`), as an input does;
- the site's receipt, where one covers it: a receipt changed or gone since the harvest fails
  (`receipt-changed`), one whose output is not the output here fails
  (`receipt-output-mismatch`), and the script changed since the site ran it fails
  (`script-newer`), since the numbers are the site's run of the script as it was. Its inputs
  are at the site, and one not here is a note (`input-at-site`), not `input-missing`;
- what shows the script writes it: nothing does, until `verify` re-runs the script and reads
  the same values from what it wrote, or a site's receipt covers the run. Until then it warns
  (`harvest-declared`) at every stage, as the author decided (2026-10-28).
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.digests import input_digest_matches, source_digest_matches
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import say

GATE = "G1"
#: The start of the context of a finding only the site that holds the data can answer, by a
#: new run and receipt: `next` routes it to no command (`guide/routes.py`).
RECEIPT_CONTEXT = "answered by the receipt of"
#: A site whose receipt does not name it.
_THE_SITE = say("the site")


def receipted(fragment) -> bool:
    """Whether a site's receipt covers this fragment: its inputs are at the site."""
    return bool((fragment.harvested or {}).get("receipt"))


def input_at_site(fragment, declared: dict) -> Finding:
    site = fragment.harvested["receipt"].get("site", _THE_SITE)
    return Finding(
        gate=GATE, code="input-at-site", severity=INFO,
        message=say("input {file} is held at {site}; its receipt records its digest",
                    file=declared["path"], site=site),
        path=fragment.path,
    )  # fmt: skip


def check_harvested(project: Project, fragment) -> Report:
    """The findings of one fragment, none where `harvest` did not write it."""
    harvested = fragment.harvested
    if not isinstance(harvested, dict):
        return Report()
    from manuscript_guard.harvest import standing

    named = str(harvested.get("output", ""))
    output = _named(project, named)
    findings = []
    if output is None:
        findings.append(_finding(
            "harvested-output-missing", fragment,
            say("{output}, the output {fragment} was harvested from, is on another computer, and "
                "is not looked for", output=named, fragment=fragment.path.name),
            "on Windows just looking for it signs you in to that computer; copy the file into the "
            "project, name it there in harvest.yaml, and harvest it again",
        ))  # fmt: skip
    elif not output.is_file():
        findings.append(_finding(
            "harvested-output-missing", fragment,
            say("{output}, the output {fragment} was harvested from, is not there",
                output=harvested.get("output"), fragment=fragment.path.name),
            "restore it, or run the script that writes it and harvest it again",
        ))  # fmt: skip
    elif not input_digest_matches(output, str(harvested.get("sha256", ""))):
        findings.append(_finding(
            "harvested-output-changed", fragment,
            say("{output} changed since {fragment} was harvested from it",
                output=harvested.get("output"), fragment=fragment.path.name),
            "harvest it again (`manuscript-guard harvest`), so that the results are the "
            "output's",
        ))  # fmt: skip
    if receipted(fragment):
        findings += _receipt(project, fragment, output)
    covered = standing(project.path("build"), fragment.path, harvested)
    if covered == "declared":
        findings.append(Finding(
            gate=GATE, code="harvest-declared", severity=WARN,
            message=say("{fragment} was harvested from {output}, and that {script} writes it is "
                        "declared: nothing here ran it", fragment=fragment.path.name,
                        output=harvested.get("output"), script=fragment.generated_by),
            path=fragment.path,
            hint="run `manuscript-guard verify`, which runs the script in a copy and reads the "
            "output it writes; where the data are held at a site, its `verify --receipt`",
        ))  # fmt: skip
    return Report(tuple(findings))


def _named(project: Project, name: str) -> Path | None:
    """The file a results file or a receipt names, from the project's root; None for one on
    another computer, which is not looked for."""
    return None if other_computer(name, project.root) else project.root / name


def _receipt(project: Project, fragment, output: Path | None) -> list[Finding]:
    """What the receipt recorded for the fragment says now."""
    from manuscript_guard.harvest import HarvestError, read_receipt, run_of

    recorded = fragment.harvested["receipt"]
    path = _named(project, str(recorded.get("path", "")))
    site = recorded.get("site", _THE_SITE)
    if path is None:
        return [_finding(
            "receipt-changed", fragment,
            say("the receipt of {site}, {file}, is on another computer, and is not looked for",
                site=site, file=recorded.get("path")),
            "on Windows just looking for it signs you in to that computer; copy the receipt into "
            "receipts/ and harvest the output it covers again",
        )]  # fmt: skip
    # By its digest with its line endings left out, as an input's: git may check a receipt
    # out with CRLF, and that is the same receipt.
    if not path.is_file() or not input_digest_matches(path, str(recorded.get("sha256", ""))):
        return [_finding(
            "receipt-changed", fragment,
            say("the receipt of {site}, {file}, changed since {fragment} was harvested"
                if path.is_file() else
                "the receipt of {site}, {file}, is gone since {fragment} was harvested",
                site=site, file=recorded.get("path"), fragment=fragment.path.name),
            "a receipt is the site's record of its run; ask the site for theirs, and harvest "
            "the output it covers again",
        )]  # fmt: skip
    try:
        run = run_of(read_receipt(path), fragment.harvested["spec"]["key"])
    except (HarvestError, KeyError, TypeError):
        run = None
    if run is None:
        return [_finding("receipt-changed", fragment,
                         say("the receipt of {site} records no run of {fragment}", site=site,
                             fragment=fragment.path.stem),
                         "ask the site for the receipt of the run")]  # fmt: skip
    found = []
    named = [out for out in run["outputs"] if out["path"] == fragment.harvested.get("output")]
    sent = output is not None and output.is_file()
    if sent and not (named and input_digest_matches(output, named[0]["sha256"])):
        found.append(_finding(
            "receipt-output-mismatch", fragment,
            say("{output} is not the output the receipt of {site} records",
                output=fragment.harvested.get("output"), site=site),
            "harvest the output the site sent with its receipt",
        ))  # fmt: skip
    script = _named(project, run["script"]["path"])
    ran = script is not None and script.is_file()
    if ran and not source_digest_matches(script, run["script"]["sha256"]):
        found.append(Finding(
            gate=GATE, code="script-newer",
            message=say("{script} has changed since {site} ran it for its receipt of {day}",
                        script=run["script"]["path"], site=site, day=recorded.get("ran_at")),
            path=script,
            context=f"{RECEIPT_CONTEXT} {site}",
            hint=say("send the script to {site} and have them run `manuscript-guard verify "
                     "--receipt {site}` again", site=site),
        ))  # fmt: skip
    return found


def _finding(code: str, fragment, message: str, hint: str) -> Finding:
    return Finding(gate=GATE, code=code, severity=FAIL, message=message, path=fragment.path,
                   hint=hint)  # fmt: skip
