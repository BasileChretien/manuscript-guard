"""The files a package or a bundle would send, as `manuscript_guard.sent` reads them.

`package` reads every file of the package for keys and every script for paths, and every
shared data file for direct identifiers: an input the analysis declared synthetic or that
`package.share` lists, and a data file committed under `analysis/` or `figures/`, which goes
in as a script would (DESIGN.md, Known gaps). `deposit` reads every file of the bundle for
keys and paths (`preflight.last`); a release's identifiers are the package's, said with the
package's findings and signed off once.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding
from manuscript_guard.sent import Sent, check_sent
from manuscript_guard.sent.identifiers import TABLES, UNREAD
from manuscript_guard.sign_offs import Signable

from .plan import DESIGN_INPUT, RESULTS_INPUT, Entry, Input

#: What a data file committed beside the scripts is named with: delimited text but notes,
#: and the formats the tool does not read but the records a figure or a script keeps in
#: JSON, YAML or XML.
_DATA = (TABLES - {".txt", ".dat"}) | (UNREAD - {".json", ".jsonl", ".ndjson", ".xml"})


def _folder(project: Project, name: str) -> str | None:
    try:
        return project.path(name).resolve().relative_to(project.root.resolve()).as_posix()
    except ValueError:
        return None


def _shared(project: Project, entries: list[Entry], inputs: list[Input]) -> set[str]:
    """The paths of the shared data files among the entries."""
    declared = {i.path for i in inputs if i.included and i.why not in (RESULTS_INPUT,
                                                                       DESIGN_INPUT)}
    folders = [f"{f}/" for f in (_folder(project, "analysis"), _folder(project, "figures")) if f]
    beside = {e.path for e in entries if e.source is not None
              and any(e.path.startswith(f) for f in folders)
              and PurePosixPath(e.path).suffix.lower() in _DATA}  # fmt: skip
    return declared | beside


def as_sent(entries, shared: set[str] = frozenset()) -> list[Sent]:
    return [Sent(e.path, e.sha256, e.source, e.data, e.path in shared) for e in entries]


def package_findings(project: Project, entries: list[Entry],
                     inputs: list[Input]) -> tuple[list[Finding], Signable | None]:  # fmt: skip
    """What the package's files carry, and the identifiers for the custodian to sign off."""
    from .counts import GATE

    return check_sent(project, as_sent(entries, _shared(project, entries, inputs)), gate=GATE,
                      prefix="package")  # fmt: skip


def bundle_findings(project: Project, entries) -> list[Finding]:
    """Keys and paths in a bundle's files."""
    from .preflight import GATE

    findings, _identifiers = check_sent(project, as_sent(entries), gate=GATE, prefix="deposit")
    return findings


__all__ = ["as_sent", "bundle_findings", "package_findings"]
