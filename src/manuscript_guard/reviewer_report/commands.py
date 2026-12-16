"""`review --report` and `review --report-check`: the commands, their refusals and output."""

from __future__ import annotations

import argparse
import sys

from manuscript_guard.findings import FAIL, Finding

#: The flags of `review` that go with neither mode: each is another task of the command's.
_OTHER = ("record", "record_figure", "seal", "reading", "providers", "run", "digest", "files",
          "submission", "one_each", "yes", "verdict", "summary", "by", "remit", "ai_use",
          "suggestions", "design")  # fmt: skip


def reviewer_report(args: argparse.Namespace) -> int:
    """Draft the report (`--report`) or check it (`--report-check`)."""
    other = [f"--{name.replace('_', '-')}" for name in _OTHER
             if getattr(args, name, None) not in (None, False)]  # fmt: skip
    if args.report is not None and args.report_check is not None:
        return _refused("--report drafts a report and --report-check checks one: give one")
    if other:
        return _refused(f"--report and --report-check go on their own, not with "
                        f"{', '.join(other)}")  # fmt: skip
    if args.report is not None:
        return _draft(args)
    return _check(args)


def _refused(said: str) -> int:
    print(f"manuscript-guard review: {said}", file=sys.stderr)
    return 2


def _draft(args: argparse.Namespace) -> int:
    if args.passages or args.lookup or args.lookup_cache or args.dry_run:
        return _refused("--passages, --lookup, --lookup-cache and --dry-run go with "
                        "--report-check; --report reads only the records and --audit")
    from manuscript_guard.contracts import load_project
    from manuscript_guard.reviewer_report.skeleton import (
        QUOTES_THE_PAPER,
        RefusedError,
        write_skeleton,
    )

    project, _ = load_project(args.path)
    try:
        number = write_skeleton(project, args.report, args.round, args.audit)
    except RefusedError as exc:
        return _refused(str(exc))
    print(f"manuscript-guard review: {QUOTES_THE_PAPER}", file=sys.stderr)
    print(f"wrote {args.report}, from round {number}")
    print("The summary, the prose that brings the findings together and the references are "
          "yours. Then hold the report to the works it cites: `manuscript-guard review "
          f"--report-check {args.report} --lookup --dry-run`, and without --dry-run once the "
          "requests are read")  # fmt: skip
    return 0


def _check(args: argparse.Namespace) -> int:
    if args.audit is not None or args.round is not None:
        return _refused("--audit and --round go with --report")
    if (args.dry_run or args.lookup_cache) and not args.lookup:
        return _refused("--dry-run and --lookup-cache go with --lookup")
    from manuscript_guard.reviewer_report.check import RefusedError, check_report

    try:
        checked = check_report(args.report_check, args.passages, lookup=args.lookup,
                               dry_run=args.dry_run, cache=args.lookup_cache)  # fmt: skip
    except RefusedError as exc:
        return _refused(str(exc))
    for line in checked.said[:-1] if not checked.dry_run else checked.said:
        print(line)
    if checked.dry_run:
        return 0
    order = {FAIL: 0, "warn": 1, "info": 2}
    for finding in sorted(checked.findings, key=lambda f: (order.get(f.severity, 3),
                                                           f.line or 0)):  # fmt: skip
        print(_line(finding, args.report_check.parent))
    print(checked.said[-1])
    return 1 if checked.failed else 0


def _line(finding: Finding, root) -> str:
    from manuscript_guard.findings import placed_at

    lines = [f"  [{finding.severity.upper():4}] {placed_at(finding, root)} {finding.code}: "
             f"{finding.message}"]  # fmt: skip
    if finding.context:
        lines.append(f"         > {finding.context}")
    if finding.hint:
        lines.append(f"         hint: {finding.hint}")
    return "\n".join(lines)
