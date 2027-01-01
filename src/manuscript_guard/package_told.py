"""What `package` would write, or wrote, for a program to read: `package --json`.

`package` lists what would go in and what stays out, and then writes it. `Told` keeps the plan it
lists, what the checks found, the place it is written at and why it stopped, each where the
command prints it; `document` puts them into the object `packaging.schema.json` describes. So the
object repeats the command and decides nothing: what may go is `deposit/plan.py`'s to say. The
tests hold every `package` they run to what it printed (tests/held_json.py).
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from argparse import Namespace
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from manuscript_guard.build_told import Instead
from manuscript_guard.findings import Report, lines_withheld

if TYPE_CHECKING:
    from manuscript_guard.contracts import Project
    from manuscript_guard.deposit import Plan

#: Why no package was written, or none could be planned.
NO_PROJECT = "project"
IN_CONFIDENCE = "in-confidence"
CHECKS = "checks-failing"
REFUSED = "refused"
NO_RESULTS = "no-results"
NO_PANDOC = "pandoc-missing"
NOT_WRITTEN = "not-written"
PACKAGE = "package"
UNEXPECTED = "unexpected"
ERRORS = (NO_PROJECT, IN_CONFIDENCE, CHECKS, REFUSED, NO_RESULTS, NO_PANDOC, NOT_WRITTEN,
          PACKAGE, UNEXPECTED)  # fmt: skip

#: What makes a package although the checks fail.
TO_SEE_IT = Instead("Use --skip-checks only to see what it would hold; MANIFEST.yaml says so.",
                    {"skip_checks": True})  # fmt: skip


@dataclass
class Told:
    """One `package`, as it tells what it does."""

    dry_run: bool
    project: Project | None = None
    stage: str | None = None
    #: Whether the checks before it passed, once they have run.
    checked: bool | None = None
    report: Report = field(default_factory=lambda: Report(()))
    plan: Plan | None = None
    #: Whether the folder and the .zip were written.
    written: bool = False
    #: What `--root-citation` did at the project's root, or would.
    root: list[str] = field(default_factory=list)
    error: tuple[str, str, tuple[Instead, ...]] | None = None
    #: The exit status, once it has ended.
    status: int | None = None

    def held_to(self, stage: str, checks: Report) -> None:
        """The checks ran: at which stage, and what they found."""
        self.stage, self.checked = stage, checks.ok
        self.report = self.report.merge(checks)

    def planned(self, plan: Plan) -> None:
        """What would go in and what would stay out is known, and what stops it."""
        self.plan = plan
        self.report = self.report.merge(plan.report)

    def stopped(self, status: int, code: str, says: str, *instead: Instead) -> int:
        """The package is not written, for a reason the command has printed."""
        self.error = (code, says, instead)
        return status


def answered(args: Namespace, command: Callable[[Namespace, Told], int]) -> int:
    """Run `command`, and with `--json` print what it told as one object, on every exit but a
    command line it could not read. Its sentences then go to standard error."""
    from manuscript_guard.confidential import Confidential

    told = Told(dry_run=bool(args.dry_run))
    as_asked = getattr(args, "json", False)
    aside = contextlib.redirect_stdout(sys.stderr) if as_asked else contextlib.nullcontext()
    try:
        with aside:
            told.status = command(args, told)
    except BrokenPipeError:
        raise
    except (Exception, Confidential) as exc:
        # `cli.main` says it, and ends with 2.
        told.status = told.stopped(2, *_why(exc))
        if as_asked:
            print(as_json(told))
        raise
    if as_asked:
        print(as_json(told))
    return told.status


def _why(exc: BaseException) -> tuple[str, str]:
    from manuscript_guard.confidential import Confidential
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.diagnostics import crashes

    if isinstance(exc, Confidential):
        return IN_CONFIDENCE, str(exc)
    if isinstance(exc, ContractError):
        return NO_PROJECT, str(exc)
    if isinstance(exc, OSError):
        return NOT_WRITTEN, str(exc)
    if crashes.on_purpose(exc):
        return PACKAGE, str(exc)
    return UNEXPECTED, f"{type(exc).__name__}: {exc}"


def _declared(project: Project | None) -> dict[str, Any]:
    """What `paper.yaml` says of the deposit now, for a page that lets a person change it with
    `set`: nothing of a setting of another type, which the findings name."""
    from manuscript_guard.deposit.plan import request_of, settings

    if project is None:
        return {"licence": [], "request": None, "doi": None}
    held = settings(project)
    licence = held.get("licence")
    named = [licence] if isinstance(licence, str) else licence if isinstance(licence, list) else []
    request, doi = request_of(project), held.get("doi")
    return {"licence": [one for one in named if isinstance(one, str) and one],
            # A folded text ends with a line break, which `set` would not take back.
            "request": lines_withheld(request.strip()) if request else None,
            "doi": doi if isinstance(doi, str) and doi else None}  # fmt: skip


def document(told: Told) -> dict[str, Any]:
    """The package as `package --json` says it."""
    from manuscript_guard.deposit.write import place

    plan, error = told.plan, None
    if told.error is not None:
        code, says, instead = told.error
        error = {"code": code, "says": lines_withheld(says),
                 "instead": [{"says": one.says, "values": one.values} for one in instead]}
    where = {"name": None, "folder": None, "archive": None}
    if plan is not None and told.project is not None:
        folder, archive = place(told.project, plan)
        where = {"name": plan.name, "folder": os.path.abspath(folder),
                 "archive": os.path.abspath(archive)}  # fmt: skip
    return {
        "ok": told.status == 0,
        "stage": told.stage,
        "dry_run": told.dry_run,
        "written": told.written,
        "checked": told.checked,
        **where,
        "files": [{"path": one.path, "why": lines_withheld(str(one.why)), "bytes": one.size}
                  for one in (plan.entries if plan else ())],
        "withheld": [{"path": one.path, "why": lines_withheld(str(one.why))}
                     for one in (plan.withheld if plan else ())],
        "inputs": [{"path": one.path, "included": one.included, "code": one.word,
                    "why": lines_withheld(str(one.why)), "shareable": one.shareable,
                    "shared": one.shared, "read_by": list(one.read_by), "bytes": one.size}
                   for one in (plan.inputs if plan else ())],
        **_declared(told.project),
        "root_citation": [lines_withheld(line) for line in told.root],
        "error": error,
        # The findings and the counts as `check --json` gives them, from what gives it them.
        **{name: value for name, value in json.loads(told.report.to_json()).items()
           if name in ("counts", "findings")},
    }  # fmt: skip


def as_json(told: Told) -> str:
    """What `package --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(document(told), indent=2, ensure_ascii=True)
