"""The commands of co-authors and review.

`review`, `import`, `respond`, `approve`, `sign` and `checker`: what each does, and the
arguments each takes. `cli.build_parser` calls the `add_...` functions where it added these
subcommands itself, so they stand in the order they stood in. Each takes its command's
function from `cli`, by name, as `build_parser` did.

Nothing here imports `cli` when it is loaded, since `cli` imports this module. What these
commands use of `cli`, a function that stayed there or a name `cli` binds when it is first
used, is looked up there when it is called (`_cli`): a caller that puts another in its place
in `cli`, as the tests do, is given the one it put.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from manuscript_guard import import_told
from manuscript_guard.contracts import ContractError, load_namespace, load_project
from manuscript_guard.other_computers import other_computer
from manuscript_guard.record import FIGURE_VERDICTS
from manuscript_guard.record import VERDICTS as RECORD_VERDICTS
from manuscript_guard.text.shown import printable


def _cli() -> ModuleType:
    """`manuscript_guard.cli`, read when a command runs."""
    from manuscript_guard import cli

    return cli


def _round_lines(summary) -> list[str]:
    """Who read each remit of a round and what each concluded, with the strictest verdict.

    The verdict is reported and decides nothing: what blocks a submission is an unanswered
    major finding, which the report below lists with the reader who raised it. Under each
    reading, the sections its anchored quotes stand in; after them, the sentences two readers
    or more quote (`quote_places.py`, Basile, 2026-11-08), which decide nothing either.
    """
    from manuscript_guard.quote_places import reading_line, round_lines

    if summary is None or not summary.readings:
        return []
    strictest = summary.strictest
    by = ", ".join(part for part in (strictest.reviewer, strictest.reader) if part)
    lines = [f"strictest verdict: {strictest.verdict} ({by})"]
    rows = []
    for reading in summary.readings:
        found = f"{reading.findings} finding{'' if reading.findings == 1 else 's'}"
        if reading.major:
            found += f", {reading.major} major ({reading.open_major} open)"
        if reading.anchored is not None:
            # Apart, as Basile asked (D1.1): a finding whose quote is not in what its reader
            # read is no evidence that the paper was read.
            found += f"; {reading.anchored} anchored, {reading.unanchored} unanchored"
        rows.append((reading.reviewer, reading.reader or "", reading.verdict, found))
    widths = [max(len(row[column]) for row in rows) for column in range(3)]
    for row, reading in zip(rows, summary.readings, strict=True):
        cells = [cell.ljust(width) for cell, width in zip(row, widths, strict=False)]
        lines.append("  ".join([*cells, row[3]]).rstrip())
        sections = reading_line(reading.places)
        if sections:
            lines.append(f"  {printable(sections)}")
    return lines + [printable(line) for line in round_lines(summary.readings)]


def _ai_use(args: argparse.Namespace) -> int:
    """`review --ai-use`: what the records show of a model's work and what the authors
    declare, for the AI-use statement (`gates/ai_use.describe`). It writes nothing."""
    others = (args.record or args.record_figure or args.seal or args.providers or args.run
              or args.dry_run or args.design or args.suggestions or args.digest or args.files)
    if others:
        print(
            "manuscript-guard: --ai-use lists what the records show of a model's work, on its "
            "own: `review --ai-use`",
            file=sys.stderr,
        )
        return 2
    project, _ = load_project(args.path)
    if args.json:
        from manuscript_guard.ai_use_told import as_json

        print(as_json(project))
        return 0
    from manuscript_guard.gates.ai_use import describe

    for line in describe(project):
        print(printable(line))
    return 0


#: What `review --seal` takes besides the reviewer: the round, the reading and `--design`.
#: Every other flag is refused (F15 of the Known-gaps triage): `--digest` was answered and
#: nothing sealed, and `--verdict pass` was passed over, sealing whatever verdict the record
#: held while seeming to set one.
_NOT_SEALING = (
    "record", "record_figure", "providers", "run", "dry_run", "digest", "files",
    "submission", "one_each", "yes", "verdict", "summary", "by", "remit", "ai_use",
    "suggestions", "report", "report_check", "audit", "passages", "lookup", "lookup_cache",
    "json", "agreed",
)  # fmt: skip


def _not_sealing(args: argparse.Namespace) -> bool:
    """Whether `review --seal` was given a flag it does not take."""
    return _given_any(args, _NOT_SEALING)


#: What `review --json` does not take where it gives the rounds: all but `--submission`. It
#: gives every round, as `review` prints every one, so `--round` would be passed over.
_NOT_WITH_ROUNDS = (
    *(name for name in _NOT_SEALING if name not in ("submission", "json")),
    "seal", "design", "reading", "round",
)  # fmt: skip


def _given_any(args: argparse.Namespace, names: tuple[str, ...]) -> bool:
    return any(getattr(args, name, None) not in (None, False) for name in names)


def cmd_review(args: argparse.Namespace) -> int:
    """Show where the review stands, and write the record a reviewer has to file."""
    if args.reading is not None and not (args.record or args.seal):
        # Ignored in silence, it looked as though a reading had been filed.
        print(
            "manuscript-guard: --reading names who made a reading and goes with --record or "
            "--seal: `review --record <reviewer> --reading <reader> --verdict <verdict>`",
            file=sys.stderr,
        )
        return 2
    if args.seal and _not_sealing(args):
        print(
            "manuscript-guard: --seal seals a reading already filed, on its own: "
            "`review --seal <reviewer> --round <n>`",
            file=sys.stderr,
        )
        return 2
    if (args.json and not (args.ai_use or args.providers or (args.run and args.dry_run))
            and _given_any(args, _NOT_WITH_ROUNDS)):  # fmt: skip
        print(
            "manuscript-guard: --json gives every round as data on its own or with --submission "
            "(`review --json`), and says as data what --ai-use, --providers or --run --dry-run "
            "says: `review --ai-use --json`, `review --providers --json`, `review --run --dry-run "
            "--json`",
            file=sys.stderr,
        )
        return 2
    if args.agreed is not None and (not (args.run and args.yes) or args.dry_run):
        print(
            "manuscript-guard: --agreed goes with --run --yes: it is the fingerprint of what the "
            "person said yes to, from `review --run --dry-run --json`",
            file=sys.stderr,
        )
        return 2
    if (args.record or args.record_figure) and (args.providers or args.run or args.dry_run):
        # The models' part of the command answered first, and the record was not filed.
        print(
            "manuscript-guard: --record files a record, and --providers, --run and --dry-run "
            "are about the models that read the panel: give one or the other",
            file=sys.stderr,
        )
        return 2
    if args.suggestions and (
        args.record or args.record_figure or args.seal or args.providers or args.run
        or args.dry_run or args.design
    ):  # fmt: skip
        print(
            "manuscript-guard: --suggestions writes the round's suggested edits into a "
            "document, on its own: `review --suggestions --round <n>`",
            file=sys.stderr,
        )
        return 2
    if args.report is not None or args.report_check is not None:
        from manuscript_guard.reviewer_report.commands import reviewer_report

        return reviewer_report(args)
    if args.audit or args.passages or args.lookup or args.lookup_cache:
        print("manuscript-guard: --audit goes with --report, and --passages, --lookup and "
              "--lookup-cache with --report-check", file=sys.stderr)
        return 2
    if args.ai_use:
        return _ai_use(args)
    if args.design:
        return _design_round(args)
    if args.suggestions:
        return _write_suggestions(args)
    if args.providers:
        # Before the project is loaded: the list of providers is worth having without one.
        from manuscript_guard.panel.commands import list_providers

        return list_providers(args.path, as_json=args.json)
    if args.run or args.dry_run:
        from manuscript_guard.panel.commands import run_panel

        if not args.run:
            print(
                "manuscript-guard: --dry-run goes with --run: `review --run --dry-run` shows "
                "what a run of the panel would send",
                file=sys.stderr,
            )
            return 2
        return run_panel(
            args.path,
            round_number=args.round,
            one_each=args.one_each,
            dry_run=args.dry_run,
            yes=args.yes,
            as_json=args.json,
            agreed=args.agreed,
        )

    project, _ = load_project(args.path)
    digest = _cli().manuscript_digest(project)
    if args.digest:
        print(digest)
        return 0

    if args.seal:
        from manuscript_guard.record import RecordError, seal_review

        try:
            sealed = seal_review(
                project,
                args.seal,
                round_number=1 if args.round is None else args.round,
                reading=args.reading,
            )
        except RecordError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        print(f"sealed {sealed.path}")
        if sealed.said:
            print(printable(sealed.said))
        print(
            "Answer its findings in `resolution:` or `overridden:`. Anything else changed "
            "in what the reader wrote is reported as reading-altered."
        )
        return 0

    if args.record or args.record_figure:
        from manuscript_guard.record import RecordError, write_figure_review, write_review

        if not args.verdict:
            print(
                "manuscript-guard: --verdict is required. The record is written after the "
                "reading, and a placeholder verdict is a claim that somebody looked.",
                file=sys.stderr,
            )
            return 2
        try:
            if args.record_figure:
                written = write_figure_review(
                    project, args.record_figure, verdict=args.verdict, reviewed_by=args.by
                )
            else:
                written = write_review(
                    project,
                    args.record,
                    verdict=args.verdict,
                    round_number=1 if args.round is None else args.round,
                    reviewed_by=args.by,
                    remit=args.remit or "",
                    summary=args.summary or "",
                    reading=args.reading,
                )
        except RecordError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        if written.panel is not None:
            print(f"panel: {written.panel}")
        print(f"wrote {written.path}")
        print("Add the findings there. An empty list says the reviewer found nothing.")
        if args.record:
            from manuscript_guard.gates.review import reading_word

            again = f" --round {args.round}" if args.round is not None else ""
            named = f" --reading {reading_word(args.reading.strip())}" if args.reading else ""
            print(
                "Then seal what the reader wrote: "
                f"`manuscript-guard review --seal {args.record}{again}{named}`"
            )
        return 0

    if args.files:
        # Paste-ready, because a reviewer who has to assemble this by hand will instead
        # omit it and go back to having a typo void their review.
        from manuscript_guard.gates.review import file_digests

        print("file_sha256:")
        for name, value in sorted(file_digests(project).items()):
            print(f"  {name}: {value}")
        return 0

    if args.json:
        from manuscript_guard import review_told

        said = review_told.document(project, submission=args.submission)
        print(review_told.as_json(said))
        return 0 if said["ok"] else 1

    print(f"manuscript digest: {digest}")
    found = _cli().panels(project)
    if not found:
        print("no review panels. The review-panel skill assembles one.")
    else:
        from manuscript_guard.gates.review import round_summaries

        summaries = {summary.number: summary for summary in round_summaries(project)}
        for number, path in found:
            print(f"  round {number}: {path.name}")
            for line in _round_lines(summaries.get(number)):
                print(f"    {line}")
    report = _cli().check_review(project, submission=args.submission)
    print(report.render(project.root))
    return 0 if report.ok else 1


def _write_suggestions(args: argparse.Namespace) -> int:
    """`review --suggestions`: the round's suggested edits as tracked changes in a copy of
    the document, for the author to accept or refuse in Word."""
    from datetime import datetime, timezone

    from manuscript_guard.build.document import relative_to_root
    from manuscript_guard.suggestions import SuggestionsError, write_round

    project, _ = load_project(args.path)
    found = _cli().panels(project)
    number = args.round if args.round is not None else (found[-1][0] if found else 1)
    style = _cli()._journal_style(project, argparse.Namespace(csl=None, offline=True))
    when = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    try:
        outcome = write_round(project, number, csl=style, date=when)
    except SuggestionsError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    for note in outcome.notes:
        print(f"round {number}: {note}")
    if not outcome.placed:
        print(f"round {number}: no reading the gate counts suggests an edit.")
        return 0
    written = [p for p in outcome.placed if not p.dropped]
    dropped = [p for p in outcome.placed if p.dropped]

    def who(placed) -> str:
        return printable(f"{placed.edit.author}, {placed.edit.finding}")

    if written:
        print(f"round {number}: {len(written)} edit(s) written as tracked changes, each with "
              "its finding as a comment:")  # fmt: skip
        for placed in written:
            print(f"  {who(placed)}: {printable(_cli()._shown(placed.shown_old))} -> "
                  f"{printable(_cli()._shown(placed.shown_new))}")  # fmt: skip
    if dropped:
        print(f"round {number}: {len(dropped)} edit(s) not written; each stays a finding to "
              "answer in its record:")  # fmt: skip
        for placed in dropped:
            print(f"  {who(placed)}: {printable(_cli()._shown(placed.edit.old))}: {placed.dropped}")
    if outcome.report is not None and outcome.report.findings:
        print(outcome.report.render(project.root))
    for document in outcome.documents:
        shown = relative_to_root(project, document)
        print(
            f"\nwrote {shown}. Open it in Word and accept or reject each change; to refuse one "
            f"with a reason, reply to its comment. Then `manuscript-guard import {shown} "
            f"--apply` brings the accepted words into the source and records each finding's "
            f"answer. It is for you, not for the journal."
        )
    return 0


def _design_round(args: argparse.Namespace) -> int:
    """`review --design`: file or seal a design round's reading, or say where they stand."""
    from manuscript_guard.gates.design_review import check_design_rounds
    from manuscript_guard.record import RecordError, seal_design_review, write_design_review

    if args.providers or args.record_figure:
        print(
            "manuscript-guard: --design is a design round: `review --design --run` has the "
            "models read the plan, and `review --record <reviewer> --design --verdict "
            "<verdict>` files a reading by hand",
            file=sys.stderr,
        )
        return 2
    if args.run or args.dry_run:
        from manuscript_guard.panel.commands import run_panel

        if not args.run:
            print(
                "manuscript-guard: --dry-run goes with --run: `review --design --run "
                "--dry-run` shows what a run of the design panel would send",
                file=sys.stderr,
            )
            return 2
        return run_panel(
            args.path, round_number=args.round, one_each=args.one_each,
            dry_run=args.dry_run, yes=args.yes, design=True, as_json=args.json,
            agreed=args.agreed,
        )  # fmt: skip
    if args.files:
        # Passed over, the status was printed in its place (F15 of the Known-gaps triage).
        print(
            "manuscript-guard: a design reading records the digest of the plan it read, not "
            "the digests of the manuscript's files: `review --design --digest` prints the "
            "plan's",
            file=sys.stderr,
        )
        return 2
    if args.digest and args.record:
        print(
            "manuscript-guard: --digest prints the plan's digest, on its own: `review "
            "--design --digest`. `--record` writes it into the reading itself",
            file=sys.stderr,
        )
        return 2
    project, _ = load_project(args.path)
    if args.digest:
        # What `--record --design` writes into a reading of the plan as it stands.
        from manuscript_guard.gates.design_review import plan_digest

        print(plan_digest(project))
        return 0
    round_number = 1 if args.round is None else args.round
    try:
        if args.seal:
            sealed = seal_design_review(
                project, args.seal, round_number=round_number, reading=args.reading
            )
            print(f"sealed {sealed}")
            return 0
        if args.record:
            if not args.verdict:
                print("manuscript-guard: --verdict is required", file=sys.stderr)
                return 2
            written = write_design_review(
                project, args.record, verdict=args.verdict, round_number=round_number,
                reviewed_by=args.by, remit=args.remit or "", summary=args.summary or "",
                reading=args.reading,
            )  # fmt: skip
            print(f"panel: {written.panel}")
            print(f"wrote {written.path}")
            from manuscript_guard.gates.review import reading_word

            named = f" --reading {reading_word(args.reading.strip())}" if args.reading else ""
            print(
                "Add the findings there, then seal what the reader wrote: "
                f"`manuscript-guard review --seal {args.record} --design --round {round_number}"
                f"{named}`"
            )
            return 0
    except RecordError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    from manuscript_guard.gates.design_review import design_panels

    report = check_design_rounds(project, submission=args.submission)
    if not design_panels(project) and not report.findings:
        # "(nothing to report)" alone read as a clean design review (F15 of the Known-gaps
        # triage).
        print(
            "no design rounds. `manuscript-guard review --design --run` has the models in "
            "review.models read the plan, and `manuscript-guard review --record <reviewer> "
            "--design --verdict <verdict>` files a reading by hand."
        )
        return 0
    print(report.render(project.root))
    return 0 if report.ok else 1


def _built_heading_note(sent: Path, returned: Path) -> str:
    """What `import` says of the heading the build puts over the reference list, where it came
    back with other words: it is the build's (`docxtext.BUILT_HEADING`), in no file of the
    manuscript, so `blocks` reads it in neither document and nothing of it is applied. A
    document without it, built before it or with it deleted, says nothing."""
    from manuscript_guard.docxtext import DocumentUnreadable, built_heading_text, spaced

    try:
        wrote, back = built_heading_text(sent), built_heading_text(returned)
    except DocumentUnreadable:
        return ""
    if wrote is None or back is None or spaced(wrote).strip() == spaced(back).strip():
        return ""
    return (f'The heading over the reference list came back as "{spaced(back).strip()}", and '
            f'the build wrote "{spaced(wrote).strip()}". The build writes it, from no file of '
            f'the manuscript, so nothing of it is applied: it is "References", or the journal '
            f"profile's `references.heading`.")  # fmt: skip


def _unexamined(document: Path, identified: int, listed: bool = False) -> str:
    """How much of the returned document this command could not look at.

    Import compares paragraphs that carry an identifier. Table cells, headings, captions,
    list items, block quotes and any paragraph the co-author newly wrote carry none, so an
    edit to one is not merged and not refused. Outside tables such an edit is at least
    listed; inside one it is only counted here. A co-author who corrects a number in a table
    has every reason to believe it landed.
    """
    import re as _re
    import zipfile as _zip

    try:
        with _zip.ZipFile(document) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
    except (OSError, KeyError, _zip.BadZipFile):
        return ""
    total = len(_re.findall(r"<w:p\b", xml))
    missed = max(0, total - identified)
    if not missed:
        return ""
    return (
        f"{missed} of {total} paragraphs in {document.name} carry no identifier and were "
        f"not compared: table cells, headings, captions, list items, block quotes, "
        f"paragraphs tied to markup in or around them, such as display maths, a comment "
        f"closing past them, or a fence, `</div>` or definition directly under them, and "
        f"anything newly written. "
        + (
            "Those outside tables that changed are listed above; "
            if listed
            else "None outside a table changed; "
        )
        + "an edit inside a table is not reported at all."
    )


def _which_document(project, known: dict, returned, name: str) -> bool | None:
    """Whether a returned document is the supplement; None when it is not one document.

    `build` writes the supplement as a document of its own, and import compared every
    returned document with a fresh build of the paper. An edited supplementary.docx reported
    every paragraph of the paper as deleted in Word, exit 1, and its own edits went nowhere.
    The paragraph identifiers a document carries say which one it is, because each names its
    source file; the source stamp cannot, since both documents carry the same one. A document
    carrying neither kind is refused when the project has a supplement, because it could be
    either, and compared with the paper when it has none. Whether there is a supplement is
    read from the source files: read from the identifiers, a supplement of headings and tables,
    which has none, was taken for no supplement, and compared with the paper.
    """
    supplementary, refusal = _document_kind(project, known, returned, name)
    if refusal:
        print(import_told.refused(import_told.WHICH, refusal))
    return supplementary


def _document_kind(project, known: dict, returned, name: str) -> tuple[bool | None, str]:
    """`_which_document`'s answer, and what it says when there is none."""
    from manuscript_guard.gates.numbers import is_supplementary, source_files

    manuscript_dir = project.path("manuscript")
    kinds = {
        is_supplementary(manuscript_dir, known[identifier][0])
        for block in returned
        for identifier in block.names
        if identifier in known
    }
    has_supplement = any(is_supplementary(manuscript_dir, p) for p in source_files(manuscript_dir))
    if not kinds and has_supplement:
        return None, (
            f"{name} carries no paragraph identifier this manuscript knows, so there is no "
            f"telling whether it is the manuscript or its supplement, and import compares "
            f"paragraphs only through those identifiers. Nothing was imported. A supplement of "
            f"headings, tables and figures carries none, and holds nothing import compares; "
            f"otherwise, import the document the co-author was sent, edited in place."
        )
    if kinds == {True, False}:
        return None, (
            f"{name} carries paragraphs of both the manuscript and its supplement. They are "
            f"built as two documents and imported one at a time, and a paragraph pasted from "
            f"one into the other is not something import can apply. Nothing was imported: "
            f"make the move in the .md yourself, and import each document on its own."
        )
    return kinds == {True}, ""


def _refused_inserted(plan, inserted: dict[str, list], returned: list, project):
    """The plan with each paragraph that holds a citation a co-author inserted with a
    reference manager refused, naming the work, where it was merged or let be: its words
    came back as prose, and merged they were written into the source as text, a year G2 then
    caught as a number nobody bound. Where `references.bib` holds the work, its key is given."""
    from dataclasses import replace

    from manuscript_guard.merge import Refusal

    entries = _bib_entries(project)
    why_of = {
        name: tuple(_said_inserted(work, entries) for work in works)
        for name, works in inserted.items()
    }
    text_of = {name: block.text for block in returned for name in block.names}
    refused = [
        replace(refusal, why=refusal.why + why_of[refusal.name])
        if refusal.name in why_of
        else refusal
        for refusal in plan.refused
    ]
    told = {refusal.name for refusal in refused}
    refused += [
        Refusal(name, text_of.get(name, ""), why)
        for name, why in why_of.items()
        if name not in told and name in text_of
    ]
    merged = {name: text for name, text in plan.merged.items() if name not in why_of}
    return replace(plan, merged=merged, refused=tuple(refused))


def _bib_entries(project) -> dict[str, dict[str, str]]:
    from manuscript_guard.literature.bibfile import read_entries

    path = project.path("literature") / "references.bib"
    try:
        return read_entries(path) if path.is_file() else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}


def _plain_title(text: str) -> str:
    """A title as compared: letters and digits of any script, case and the rest folded."""
    return " ".join(re.sub(r"[\W_]+", " ", text.replace("{", "").replace("}", "")).lower().split())


def _first_family(authors: str) -> str:
    """The first author's family name in a `.bib` author field: before the comma, or the
    last word."""
    first = authors.replace("{", "").replace("}", "").split(" and ")[0].strip()
    family = first.split(",")[0] if "," in first else (first.split() or [""])[-1]
    return family.strip().lower()


def _doi_of(written: str) -> str:
    """A DOI as the gates read it, whatever it is dressed in, `doi:`, `http://dx.doi.org/`
    or a stop after it, in one case (round 2 of #350: only `https://doi.org/` was taken off,
    and the entry with the DOI written otherwise lost to a duplicate without one)."""
    from manuscript_guard.gates.identifiers import normal_doi

    return normal_doi(written).lower()


def _the_work(work, fields: dict[str, str]) -> bool:
    """Whether a `.bib` entry is the work a citation field names: by its DOI where both give
    one, or else by its title, and then by its year and first author wherever both say them.
    A title alone was too little: two works whose titles share only "COVID-19" in Latin
    letters were one. An entry with no DOI is matched by its title (round 2 of #298: it was
    never found where the field gave a DOI)."""
    doi, known = _doi_of(work.doi), _doi_of(fields.get("doi", ""))
    if doi and known:
        return known == doi
    title = _plain_title(work.title)
    if not title or _plain_title(fields.get("title", "")) != title:
        return False
    year = fields.get("year", "").strip()
    if work.year and year and work.year != year:
        return False
    family = _first_family(fields.get("author", ""))
    return not (work.author and family and work.author.strip().lower() != family)


def _said_inserted(work, entries: dict[str, dict[str, str]]) -> str:
    """What the import says of a work a co-author cited with their reference manager. The
    entry with the field's DOI first, wherever it stands: a duplicate with no DOI above it was
    taken for the work (round 1 of #350)."""
    doi = _doi_of(work.doi)
    key = next((key for key, fields in entries.items()
                if doi and _doi_of(fields.get("doi", "")) == doi), None)  # fmt: skip
    if key is None:
        key = next((key for key, fields in entries.items() if _the_work(work, fields)), None)
    said = f"{work} was cited in Word with a reference manager, whose field the build does not read"
    if key is not None:
        return f"{said}: cite it in the .md as [@{key}]"
    return f"{said}, and is not in references.bib: add it to the library, then cite it in the .md"


def _style_built_with(
    project, name: str, digest: str, recorded: str | None, given: Path | None
) -> tuple[Path | None, str | None]:
    """The citation style a document was built with, found by the digest it carries: the
    file `--csl` names, or else the one where the build recorded it. None, and why, where
    neither is that style."""
    from manuscript_guard.roundtrip import style_digest

    if given is not None:
        if given.is_file() and style_digest(given) == digest:
            return given, None
        return None, (
            f"{given} is not the citation style {name} was built with: its digest differs, "
            "or it is not a file"
        )
    if recorded and other_computer(recorded, project.root):
        return None, (
            f"{name} was built with a citation style on another computer, {recorded}, which is not "
            "looked for: on Windows that alone signs you in there. Its citations are compared with "
            "the default style's, so each paragraph that cites is refused below. Pass the style it "
            "was built with: --csl FILE."
        )
    if recorded:
        place = Path(recorded)
        place = place if place.is_absolute() else project.root / place
        if place.is_file() and style_digest(place) == digest:
            return place, None
    where = f", {recorded}," if recorded else ""
    return None, (
        f"{name} was built with a citation style{where} that is not there now, or has changed "
        f"since. Its citations are compared with the default style's, so each paragraph that "
        f"cites is refused below. Pass the style it was built with: --csl FILE."
    )


def cmd_import(args: argparse.Namespace) -> int:
    """`import`, or with `--json` what the document changes and what is left of it, as one
    object. The sentences then go to standard error, so that standard output holds the object
    alone; and nothing is there where the import could not be made (exit status 2)."""
    with (
        import_told.recording(args.document, applied=args.apply) as told,
        contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext(),
    ):
        told.status = _import(args)
    if args.json and told.status != 2:
        print(import_told.as_json(told))
    return told.status


def _import(args: argparse.Namespace) -> int:
    """Bring a co-author's edits back from Word, without losing the bindings.

    Everything is keyed on the invisible identifier each paragraph carries, so "which
    paragraph is this" is an exact question. That makes moves and wording changes orthogonal:
    a paragraph can be reordered, reworded, or both, and `merge` applies all of it in one
    pass from one reading of the file.
    """
    import tempfile
    from dataclasses import replace

    from manuscript_guard.build.document import OFFLINE, PLAIN, BuildError, abbreviations
    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.merge import apply_plan, plan_import
    from manuscript_guard.roundtrip import (
        LIVE_CITATIONS,
        OFFLINE_CITATIONS,
        RoundTripError,
        cited_of,
        inserted_citations,
        named_now,
        numbering,
        numbering_refusal,
        read_blocks,
        read_citations,
        read_printed,
        recorded_citations,
        records_moves,
        stamp_of,
        tagged_paragraphs,
    )
    from manuscript_guard.text_files import TextFiles

    project, _loaded = load_project(args.path)
    edited = args.document
    if not edited.exists():
        print(f"manuscript-guard: {edited} does not exist", file=sys.stderr)
        return 2
    _cli()._screened_first(edited)

    try:
        carried = stamp_of(edited)
    except RoundTripError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2

    if marked_up := _cli()._refused_marked_up(edited, "imported"):
        import_told.refused(import_told.MARKED_UP, marked_up)
        return 1
    if carried is None:
        print(import_told.refused(
            import_told.NO_RECORD,
            f"{edited.name} carries no record of the source it was built from, so there is "
            f"no way to tell which text these edits were made against. Only a document this "
            f"tool built can be imported.",
        ))  # fmt: skip
        return 1
    # A document of a review panel's suggested edits (`review --suggestions`): each is a
    # tracked change, and one still undecided is neither accepted nor refused. Read as
    # accepted, as every other tracked change is, a suggestion nobody looked at would merge.
    from manuscript_guard.tracked import TrackedError, currency_offered_of, offered_of, pending

    try:
        offered = offered_of(edited) or []
        undecided = pending(edited, {entry["author"] for entry in offered}) if offered else 0
        currency = currency_offered_of(edited) or []
    except TrackedError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if undecided:
        print(import_told.refused(
            import_told.UNDECIDED,
            f"{edited.name} still holds {undecided} tracked change(s) the review panel "
            f"suggested. Accept or reject each one in Word first, save, and import it again: "
            f"an edit nobody decided is neither, and nothing is imported while one is left.",
        ))  # fmt: skip
        return 1
    # The comments the tool wrote, a panel's and reference currency's, which are not a
    # co-author's; a reply to a currency comment is filed apart, whatever becomes of the edits.
    ours = [*offered, *({**one, "comment": one["written"]} for one in currency)]
    if currency and not _currency_replies(project, edited, currency, applying=args.apply):
        return 2
    # The text as it is before anything of it is read: `--apply` writes only where it still is.
    found = TextFiles.of(project)
    # Before the digest, and past --force: under other numbering an edit has no hunk to
    # check by hand, only a paragraph that is not the one it was made in.
    stale = carried != document_digest(project)
    try:
        numbered = numbering(project, edited, stale=stale)
    except RoundTripError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if numbered.refusal:
        print(import_told.refused(
            import_told.NUMBERING, numbering_refusal(edited.name, numbered.refusal)))  # fmt: skip
        _comments_all_the_same(project, edited, carried, numbered, ours, applying=args.apply)
        return 1
    if stale and not args.force:
        print(import_told.refused(
            import_told.OLDER,
            f"{edited.name} was built from a different version of the manuscript than the "
            f"one on disk. Merging edits made against text that has since changed is how a "
            f"correction lands on the wrong sentence.\n"
            f"  Resolve it by hand, or re-send the co-author a current build.\n"
            f"  --force imports anyway: an edit is merged only where the paragraph it was "
            f"made in reads as it did at the build, and every hunk still has to be read.",
            force=True,
        ))  # fmt: skip
        _comments_all_the_same(project, edited, carried, numbered, ours, applying=args.apply)
        return 1

    try:
        returned = read_blocks(edited)
    except RoundTripError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    decided = []
    if offered:
        from manuscript_guard.suggestions import decisions

        try:
            decided, told = decisions(edited, offered)
        except TrackedError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        # The panel's own comments are its findings, which are in the records, and a reply
        # to one is an answer, said with the suggestions: neither is filed (`_threads`).
    known = tagged_paragraphs(project)
    supplementary = _which_document(project, known, returned, edited.name)
    if supplementary is None:
        # The comments need no identifier to be read, and are the most useful thing in the
        # document: refusing the edits is no reason to drop them. With no telling which
        # document it is they have no record to go in, so they are printed and not filed.
        threads = _threads(project, edited, {}, ours) or []
        _report_comments(threads)
        if threads:
            print("\n" + import_told.note(
                f"The comments are not filed: each is filed with the document it was made "
                f"in, and there is no telling which one {edited.name} is. Import the "
                f"document the co-author was sent, edited in place, and they are filed "
                f"with it."))  # fmt: skip
        return 1
    import_told.of_part(supplementary)
    try:
        # Its record is the one written for the document it is, the paper or the supplement:
        # both carry the same source stamp, and the supplement's record passed for the
        # paper's.
        printed, record = read_printed(
            project.path("build"), edited, supplementary=supplementary
        )
        cited = cited_of(edited)
    except RoundTripError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2

    # The comparison is built as the document was: see `roundtrip.CITED_PROPERTY`.
    citations = read_citations(project.path("build"), edited, supplementary=supplementary)
    try:
        # A citation a co-author inserted with their own reference manager; see below.
        inserted = inserted_citations(
            edited, citations.get("fields") if cited == LIVE_CITATIONS else None
        )
    except RoundTripError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    mode, style, narrative = OFFLINE, None, None
    if cited == LIVE_CITATIONS:
        # Each citation as the source writes it, on both sides: in the build compared with,
        # and in the returned document, each field read by what it cites.
        mode = PLAIN
        fields = citations.get("fields")
        narrative = citations.get("names")
        if fields is None:
            print(import_told.note(
                f"{edited.name} was built with live Zotero citations, and the record of what "
                f"each one cites is not here: it is written beside the build that made the "
                f"document. A citation Zotero has refreshed reads as changed, and its "
                f"paragraph is refused below. Import it where it was built.\n"
            ))  # fmt: skip
        else:
            try:
                returned = read_blocks(edited, fields=recorded_citations(fields))
            except RoundTripError as exc:
                print(f"manuscript-guard: {exc}", file=sys.stderr)
                return 2
    elif cited != OFFLINE_CITATIONS:
        style, said = _style_built_with(
            project, edited.name, cited.split()[1], citations.get("style"), args.csl
        )
        if style is None and args.csl is not None:
            print(f"manuscript-guard: {said}", file=sys.stderr)
            return 2
        if said:
            print(import_told.note(said) + "\n")

    namespace, results, _literature, _r = load_namespace(project)
    # What the assembly reports is not import's to enforce: a source the build refuses is
    # still refused by `check` and the build after the import, and refusing here blocked
    # the return of a document built before a refusal existed.
    assembled, _ar = _cli().assemble(project, namespace, results)

    # The document as it was sent, rebuilt from the source, is what the returned one is
    # compared with - so import needs everything a build needs, pandoc first. A second copy
    # has every binding and citation bookmarked, which is how a reworded paragraph learns
    # where each of them begins and ends without guessing at how they render.
    marked_assembly, _mr = _cli().assemble(project, namespace, results, mark=True)
    with tempfile.TemporaryDirectory() as scratch:
        reference = Path(scratch) / "reference.docx"
        tokens = Path(scratch) / "reference-tokens.docx"
        try:
            for assembly, output in ((assembled, reference), (marked_assembly, tokens)):
                _cli().build_document(
                    project,
                    assembly,
                    mode=mode,
                    csl=style,
                    narrative=narrative,
                    output=output,
                    supplementary=supplementary,
                    verify_reading=False,
                    sent=True,
                    # As the document that came back has it: without its picture a paragraph
                    # reads as changed.
                    fetches=True,
                )
            abbreviated = abbreviations()
        except BuildError as exc:
            print(
                f"manuscript-guard: import compares {edited.name} with a fresh build of the "
                f"source, and the build failed: {exc}",
                file=sys.stderr,
            )
            return 2
        sent = read_blocks(reference)
        heading_note = _built_heading_note(reference, edited)
        # The marked build is this command's own, not a document anyone sent, and a failure
        # to read it once stopped the import of every paragraph over a file the author had
        # never seen. Without it no token has a position: a reworded paragraph holding a
        # binding or citation is refused, and every other change is still examined.
        try:
            marked: list | None = read_blocks(tokens)
        except RoundTripError as exc:
            print("manuscript-guard: " + import_told.note(
                f"{exc}. That is the build import reads where each binding "
                f"and citation sits from, so no reworded paragraph holding a binding or "
                f"citation can be merged this time; each is refused below. Please report it."),
                file=sys.stderr)  # fmt: skip
            marked = None

    # Only the identifiers that still name the paragraph they named at the build. The rest
    # would put an edit into whichever paragraph now sits there. A value paragraph an older
    # document may never have carried is asked about only in the document it belongs to:
    # a supplement does not lack the paper's.
    present = {n for b in returned if not b.table for n in b.names}
    building = {n for b in sent for n in b.names}
    unsure = numbered.unsure & building
    trusted = numbered.trusted | (unsure & present)
    # And those followed to where their paragraph stands now, compared under the identifier
    # it has now: the returned document is read under those, and the source is not renamed.
    followed = numbered.followed
    vouched, compared = trusted | set(followed), trusted | set(followed.values())
    every = known
    known = {name: entry for name, entry in every.items() if name in compared}
    # And one the document's record does not hold: its block had no identifier when it was
    # built - a list item made a paragraph since, or a release that tags more kinds of block.
    # Never compared, it is still weighed as a join into the paragraph above it, as main
    # weighs every paragraph; left out, the join merged as a rewording and its text was in
    # the source twice.
    untagged_then = building - set(numbered.sent) if numbered.recorded else set()
    now_named = named_now(followed)
    # What the document printed when it was built, read under the same names. Its record is
    # a file beside the build that built it: on another machine, or with build/ cleaned, it
    # is not there, and the import says so rather than read the document less exactly
    # without a word.
    if printed is None and record is not None:
        build = project.path("build")
        where = f"{build.name}/{record.parent.name}/{record.name}"
        print(import_told.note(
            f"{edited.name} names a record of what it printed when it was built, {where}, "
            f"which is not here or is not this document's: it is written beside the build, on "
            f"the machine that built it, and that build says so where it could not write it. "
            f"The import goes by the rules for a document built before that record, which "
            f"refuse more.\n"
        ))  # fmt: skip
    if printed is not None:
        printed = [replace(b, names=tuple(map(now_named, b.names))) for b in printed]
    # Where each bookmark sits goes by the same names: read under the old ones, a block
    # holding two identifiers could not say whose text either held.
    renamed = [
        replace(
            block,
            names=tuple(map(now_named, block.names)),
            at=tuple((now_named(name), offset) for name, offset in block.at),
        )
        for block in returned
    ]
    # The words of each suggestion accepted in Word, which are written where they were
    # found rather than merged from Word's text: see `merge.plan_import`.
    accepted = None
    if decided:
        from manuscript_guard.suggestions import accepted_words

        accepted = accepted_words(project, decided, named=now_named)
    plan = plan_import(
        known,
        sent,
        renamed,
        marked,
        abbreviated,
        every=every,
        built=tuple(map(now_named, numbered.sent)),
        unsure=unsure | untagged_then,
        beside_changed=numbered.beside_changed,
        followed=frozenset(followed.values()),
        same_text={now_named(was): now for was, now in numbered.same_text.items()},
        stale=stale,
        printed=printed,
        accepted=accepted,
    )
    if inserted:
        # Only the paragraphs compared, `known`, which goes by the names they have now: one
        # that is not is said to be so below, and is named in a refusal as having no file.
        plan = _refused_inserted(
            plan,
            {
                now_named(name): works
                for name, works in inserted.items()
                if now_named(name) in known
            },
            renamed,
            project,
        )

    # Only paragraphs carrying an identifier are compared at all. Everything else - table
    # cells, headings, captions, list items, block quotes, the reference list, and anything
    # the co-author newly wrote - is invisible to this command, and saying nothing about
    # that let a co-author believe they had corrected a table when the correction went
    # nowhere.
    # A figure or equation deleted or dragged is outside a table too: asked only of the
    # paragraphs without an identifier, the note said none had changed beside the report
    # that a figure could not be found.
    outside = [k for k in plan.lost if k != "table"] + [k for k, _ in plan.strayed if k != "table"]
    unexamined = _unexamined(
        edited,
        sum(1 for b in returned if b.names and not b.table),
        listed=bool(plan.unidentified or plan.vanished or plan.reordered or outside),
    )
    # A paragraph whose identifier no longer names the text it was built from: the source
    # changed there since, or this version numbers or tags paragraphs by other rules. Its
    # edit belongs to a paragraph that is not there now, so it is not compared; saying so is
    # the only way it does not vanish. An empty one in a document that records nothing is
    # what releases before 0.2.45 put under an HTML comment, and nobody wrote in it.
    strangers = sorted(
        {
            n
            for b in returned
            if not b.table and (numbered.recorded or b.text.strip())
            for n in b.names
            if n not in vouched
        }
    )
    # And one that did not come back, deleted or joined in Word. Looked for among those that
    # came back only, its deletion left no trace, and the import said nothing came back.
    unaccounted = [n for n in numbered.sent if n not in vouched and n not in present]
    values = sorted(unsure - present)
    said = _not_compared(edited, strangers, unaccounted, values)
    for part in (unexamined, heading_note):
        import_told.note(part)
    came_back = {n: b.text for b in returned if not b.table for n in b.names}
    import_told.not_compared(
        {n: came_back[n] for n in strangers},
        [(unaccounted, said.of_unaccounted), (values, said.of_values)],
        said.of_strangers,
    )
    unexamined = "\n  ".join(part for part in (unexamined, *said, heading_note) if part)
    unaccounted = [*unaccounted, *values]

    # Each comment, anchored where the import vouches for the paragraph it was made on, with
    # the identifier that paragraph has now, as `respond --open` anchors a point.
    threads = _threads(project, edited, {name: name for name in trusted} | dict(followed), ours)
    unread = threads is None
    threads = threads or []
    if plan.empty and not threads and not strangers and not unaccounted and not unread:
        what = "supplement" if supplementary else "manuscript"
        print(f"nothing came back: the document matches the {what} on disk.")
        if unexamined:
            print(f"  {unexamined}")
        _answer_suggestions(project, decided, {}, applying=args.apply, named=now_named)
        return 0

    # What each paragraph read as in the document sent, for the part of a refused one that
    # changed: what it printed at the build, where the record says, else the fresh build.
    as_sent = {b.names[0]: b.text for b in sent if b.names and not b.table}
    as_sent |= {b.names[0]: b.text for b in printed or () if b.names and not b.table}
    # Identifiers Word left on a figure or an equation: see `docxtext.Block.stranded`.
    stranded = {n: b.stranded for b in renamed if b.stranded for n in b.names}
    import_told.planned(project, known, plan, found=found, sent=as_sent,
                        followed=followed.values(), stranded=stranded)  # fmt: skip
    if args.apply:
        # Before the report, which says what is merged: where the text has changed since it was
        # read, nothing is, and none of these comments is filed. Run again, it does both.
        apply_plan(known, plan, found)
    _report_plan(
        project,
        known,
        plan,
        applying=args.apply,
        followed=set(followed.values()),
        stranded=stranded,
        sent=as_sent,
    )
    if not records_moves(edited):
        print(import_told.note(
            f"\n{edited.name} was built before manuscript-guard let Word record moves: its "
            f"settings ask Word not to. A paragraph moved in it comes back as a deletion and new "
            f"text, and is refused. Rebuild and resend the document for moves to come back."
        ))  # fmt: skip

    if args.apply:
        if plan.moved:
            print(f"\nreordered {len(plan.moved)} paragraph(s) in the manuscript source.")
        if plan.merged:
            print(f"merged {len(plan.merged)} reworded paragraph(s), bindings intact.")

    filed = _file_comments(
        project, edited, threads, stamp=carried, supplementary=supplementary, applying=args.apply
    )
    _answer_suggestions(project, decided, plan.merged, applying=args.apply, named=now_named)

    if unexamined:
        print(f"\n{unexamined}")

    if not args.apply and (plan.moved or plan.merged):
        print(f"\n`manuscript-guard import {edited} --apply` applies the safe changes.")

    # Comments alone are not a failure. Exit 1 meant a hook or a CI step keyed on the code
    # reported a problem when a co-author had done nothing but leave notes. Anything not
    # applied is: a paragraph moved into another file was reported "not applied" and still
    # exited 0.
    outstanding = bool(
        plan.refused
        or plan.gone
        or plan.displaced
        or plan.joined
        or plan.misplaced
        or plan.withheld
        or plan.lost
        or plan.strayed
        or plan.unidentified
        or plan.vanished
        or plan.reordered
        or plan.held_back
    ) or (not args.apply and bool(plan.moved or plan.merged))
    # A paragraph not compared is not applied either, nor a comment that could not be filed.
    return 1 if outstanding or strangers or unaccounted or not filed or unread else 0


def _currency_replies(project, edited: Path, offered: list[dict], *, applying: bool) -> bool:
    """What `import` says of the replies to the comments `references --comments` wrote, and
    with `--apply` each filed under literature/currency/replies/ (`currency.replies`). Filed
    as Word kept them, they decide nothing: `references --assess` records what each says.
    False where they could not be read or filed, with the reason."""
    from manuscript_guard.currency.replies import file_replies, replies_in
    from manuscript_guard.tracked import TrackedError

    try:
        found = replies_in(edited, offered)
        said = file_replies(project, edited, found, applying=applying)
    except (TrackedError, ContractError, FileExistsError, OSError) as exc:
        print(f"manuscript-guard: the replies to the reference proposals were not filed: {exc}",
              file=sys.stderr)  # fmt: skip
        return False
    import_told.replied(found)
    print(f"reference proposals in {edited.name}: {len(offered)}, replies: {len(found)}")
    for line in said:
        print(f"  {printable(line)}")
    for one in found:
        who = printable(one.by or "an unnamed author")
        print(f"    reply by {who} to {one.offered['entry']}, quoted:")
        print(quoted(one.text))
    if found:
        print("  A reply decides nothing until it is read: `manuscript-guard references "
              "--assess <id> --reply <n> --says refuses|agrees|other --quote \"<its words>\" "
              "--as <you>`; `references` lists them.\n")  # fmt: skip
    return True


def _answer_suggestions(project, decided, merged, *, applying: bool, named) -> None:
    """What `import` says of a review panel's suggested edits, and with `--apply` the answer
    each finding's record gets (`suggestions.answers`)."""
    if not decided:
        return
    from manuscript_guard.record import RecordError, answer_finding
    from manuscript_guard.suggestions import answers

    print(f"\nsuggested edits: {len(decided)}")
    for decision in decided:
        entry = decision.offered
        import_told.decided(decision)
        print(f"  {printable(entry['author'])}, {printable(entry['finding'])}: {decision.state}")
        for reply in decision.replies:
            print(f"    reply by {printable(reply.author or 'an unnamed author')}:")
            print(quoted(reply.text))
    for answer in answers(project, decided, merged=merged, today=date.today(), named=named):
        where = answer.record.name
        if answer.fields is None:
            import_told.answered(project, answer, closes=False, says=answer.said)
            print(f"  {where}, {printable(answer.finding)}: left open; {answer.said}")
            continue
        if not applying:
            import_told.answered(project, answer, closes=True, says=answer.said)
            print(f"  {where}, {printable(answer.finding)}: {answer.said}; --apply records it")
            continue
        try:
            answer_finding(answer.record, answer.finding, answer.fields)
        except RecordError as exc:
            import_told.answered(project, answer, closes=False, says=str(exc))
            print(f"  {where}, {printable(answer.finding)}: not recorded: {exc}")
            continue
        import_told.answered(project, answer, closes=True, says=answer.said)
        print(f"  {where}, {printable(answer.finding)}: {answer.said}; recorded")


class _NotCompared(NamedTuple):
    """What `import` says of the paragraphs whose identifier it could not vouch for:
    those that came back, those it was built with that did not, and the value paragraphs a
    document that records nothing may never have carried. Empty where there are none."""

    of_strangers: str = ""
    of_unaccounted: str = ""
    of_values: str = ""


def _not_compared(
    edited: Path, strangers: list[str], unaccounted: list[str], values: list[str]
) -> _NotCompared:

    def shown(names: list[str]) -> str:
        return ", ".join(names[:5]) + (", …" if len(names) > 5 else "")

    said = _NotCompared()
    if strangers:
        said = said._replace(of_strangers=(
            f"{len(strangers)} paragraph(s) in {edited.name} were not compared, because their "
            f"identifier no longer names the paragraph it named when the document was built "
            f"({shown(strangers)}): the source changed there since, or this version numbers "
            f"or tags paragraphs differently. Carry any edit in them over by hand. A paragraph "
            f"moved past one of them in Word may not be reported as moved."
        ))  # fmt: skip
    if unaccounted:
        said = said._replace(of_unaccounted=(
            f"{len(unaccounted)} paragraph(s) {edited.name} was built with did not come back, "
            f"deleted or joined in Word, and were not compared, because their identifier no "
            f"longer names the paragraph it named then ({shown(unaccounted)}). Delete or join "
            f"them in the .md yourself if that was intended."
        ))  # fmt: skip
    if values:
        said = said._replace(of_values=(
            f"{len(values)} paragraph(s) that are only a value are not in {edited.name} "
            f"({shown(values)}): deleted or joined in Word, or never in it, since the release "
            f"that built it may be one before 0.2.49, which gave them no identifier. Delete or "
            f"join them in the .md yourself if that was intended."
        ))  # fmt: skip
    return said


#: How much of a comment is printed: enough to find it in Word.
COMMENT_SHOWN = 200


def quoted(text: str, limit: int = COMMENT_SHOWN) -> str:
    """Text somebody else wrote, framed as a quotation: each line behind `> `, cut at
    `limit` characters, and every control character, an escape sequence's included, shown
    as `?`. Printed this way a co-author's words cannot pass for the tool's own, to a person
    or to an agent reading the output, and cannot move the cursor or recolour the terminal."""
    shown = text if len(text) <= limit else text[:limit] + " [...]"
    return "\n".join(f"    > {line}" for line in printable(shown).split("\n"))


def _report_comments(comments) -> None:
    """Each co-author comment, with what it was made on and the replies to it. The comment
    is the co-author's text, quoted, never the tool's words."""
    from manuscript_guard.filed_comments import made_on
    from manuscript_guard.gates.comments import NO_WORDS

    for comment in comments:
        author = printable(f"{comment.author} ({comment.date})").replace("\n", " ")
        block = getattr(comment, "block", "")
        on = f", {made_on(block)}" if block else ""
        print(f"\ncomment from {author}{on}, quoted:")
        print(quoted(comment.text) if comment.text else f"    {NO_WORDS}")
        for reply in getattr(comment, "replies", ()):
            by = printable(f"{reply.by} ({reply.date})").replace("\n", " ")
            print(f"  reply from {by}, quoted:")
            print(quoted(reply.text) if reply.text else f"    {NO_WORDS}")


def _threads(project, edited: Path, vouched: dict[str, str], offered) -> list | None:
    """The comment threads of a returned document (`filed_comments.threads_of`), less a
    review panel's own (`offered`), or None once it has said why they cannot be read."""
    from manuscript_guard.filed_comments import FilingError, threads_of
    from manuscript_guard.roundtrip import tagged_paragraphs

    sources = {name: entry[1] for name, entry in tagged_paragraphs(project).items()}
    try:
        threads = threads_of(edited, vouched=vouched, sources=sources, panel=offered)
        import_told.commented(project, threads)
        return threads
    except FilingError as exc:
        print("manuscript-guard: " + import_told.note(f"{exc}. Its comments are not filed."),
              file=sys.stderr)  # fmt: skip
        return None


def _comments_all_the_same(
    project, edited: Path, stamp: str, numbered, offered, *, applying: bool
) -> None:
    """File the comments of a document whose edits were refused whole: a comment nobody
    transcribed is lost to the checks, whatever became of the edits. Only where the
    identifiers say which document it is, and anchored only to a paragraph whose identifier
    the import vouches for, as an edit is merged only there."""
    from manuscript_guard.roundtrip import RoundTripError, read_blocks, tagged_paragraphs

    try:
        returned = read_blocks(edited)
    except RoundTripError as exc:
        print("\n" + import_told.note(f"The comments in {edited.name} are not filed: {exc}"))
        return
    present = {n for b in returned if not b.table for n in b.names}
    trusted = numbered.trusted | (numbered.unsure & present)
    threads = _threads(project, edited, {n: n for n in trusted} | dict(numbered.followed), offered)
    if not threads:
        return
    supplementary, _refusal = _document_kind(
        project, tagged_paragraphs(project), returned, edited.name
    )
    if supplementary is None:
        _report_comments(threads)
        print("\n" + import_told.note(
            f"The comments are not filed: each is filed with the document it was made in, "
            f"and there is no telling which one {edited.name} is."))  # fmt: skip
        return
    if _file_comments(project, edited, threads, stamp=stamp, supplementary=supplementary,
                      applying=applying) and applying:  # fmt: skip
        print("The edits were not imported; the comments are filed all the same.")


def _file_comments(
    project, edited: Path, threads, *, stamp: str, supplementary: bool, applying: bool
) -> bool:
    """Print each comment, and with `--apply` file it as a finding the author answers
    (`filed_comments`); without, say what would be filed. False where some could not be."""
    from manuscript_guard.filed_comments import (
        FilingError,
        not_seeded,
        plan_filing,
        seeded,
        write_filing,
    )
    from manuscript_guard.roundtrip import printed_of

    if not threads:
        return True
    _report_comments(threads)
    threads, answered_there = not_seeded(threads, seeded(project))
    for thread, number in answered_there:
        import_told.in_a_round(thread.key, number)
        print(f"\n{printable(thread.commenter)}'s comment of {thread.date or 'no date'} is a "
              f"point of revision round {number} already, answered in the response, and is "
              f"not filed again.")  # fmt: skip
    filings = plan_filing(
        project, threads, stamp=stamp, printed=printed_of(edited), supplementary=supplementary,
        today=date.today().isoformat(),
    )  # fmt: skip
    ok = True
    if filings:
        print()
    for filing in filings:
        where = filing.path.relative_to(project.root).as_posix()
        if filing.refused:
            ok = False
            import_told.filed(project, filing, filing.refused)
            print(f"not filed in {where}: {filing.refused}.")
            continue
        said = []
        if filing.added:
            said.append(f"{len(filing.added)} new ({', '.join(filing.added)})")
        if filing.extended:
            said.append(f"replies or Word's Resolve added to {', '.join(filing.extended)}")
        if filing.kept:
            said.append(f"{filing.kept} filed already")
        if filing.document is None:
            print(f"{where}: {'; '.join(said)}, nothing new.")
        elif not applying:
            print(f"--apply files in {where}: {'; '.join(said)}.")
        else:
            try:
                write_filing(filing)
            except (FilingError, OSError) as exc:
                ok = False
                import_told.filed(project, filing, str(exc))
                print(f"not filed in {where}: {exc}")
                continue
            print(f"filed in {where}: {'; '.join(said)}.")
        import_told.filed(project, filing, None)
        for identifier in filing.reworded:
            print(f"  {identifier} reads differently in {edited.name}; the record keeps the "
                  f"words it was filed with.")  # fmt: skip
    if filings and ok:
        print("G11 reports each comment until it is answered in its record: what was done in "
              "`resolution`, or why it is left in `overridden`.")  # fmt: skip
    return ok


def _report_plan(
    project,
    known: dict,
    plan,
    *,
    applying: bool,
    followed=frozenset(),
    stranded=None,
    sent=None,
) -> None:
    """Say what the returned document changed and what will, or will not, be applied.

    `known` holds the paragraphs compared. A join can take in one that was not, which is
    named by its identifier: what the source now has under it is another paragraph.
    `followed` names those compared where they stand now, their identifier having shifted.
    `stranded` names the kind of block, figure or equation, an identifier came back on.
    `sent` is what each paragraph read as in the document sent, which a refusal is shown
    against.
    """
    from manuscript_guard.preview import changes
    from manuscript_guard.preview import opening as first_words
    from manuscript_guard.roundtrip import AS_SENT

    WHY = import_told.WHY

    stranded = stranded or {}

    def left_on(name: str) -> None:
        # Said where the paragraph is reported moved or deleted. Read as that paragraph, the
        # figure was said to be deleted, with advice to take its placeholder out of the .md.
        if name in stranded:
            print(f"    {import_told.on_another(stranded[name])}")

    def changed(was: str, now: str) -> None:
        # Each changed stretch, what was there and what is there now, with a few words
        # either side, every changed word in it shown, and a binding, or a bracket or a short
        # parenthesis that holds no other, never cut (`preview.changes`); where no word
        # changed, the paragraph's opening words.
        found, more = changes(was, now)
        for removed, added in found:
            for mark, words in (("-", removed), ("+", added)):
                if words:
                    print(f"    {mark} {words}")
        if more:
            print(f"    (and {more} more changed stretch(es) in it, not shown)")
        if not found:
            print(f"    + {first_words(now)}")

    def where(name: str) -> str:
        return known[name][0].relative_to(project.root).as_posix()

    def opening(name: str) -> str:
        if name not in known:
            return f"({name.removesuffix(AS_SENT)}, not compared)"
        # On one line: a held comment's source runs over several.
        return " ".join(known[name][1].split())[:80]

    if plan.misplaced:
        print(f"{len(plan.misplaced)} paragraph(s) were moved into a different section or file:")
        for name in sorted(plan.misplaced):
            # Its identifier shifted, so the .md changed above it since the build, and a
            # heading moved past it there reads the same as a move in Word.
            since = " (the .md changed above it since the build: check before moving it)"
            print(f"    {opening(name)}{since if name in followed else ''}")
        print(f"    {WHY[import_told.SECTION]}")

    # One named in both lists keeps its line here, and the rest twelve of their own: sharing
    # them, twelve texts out of place cut a heading the ordering kept.
    strayed, reordered, first = import_told.out_of_place(plan)
    shown = first + 12
    if strayed:
        print(
            f"{len(strayed)} heading(s) or other text, table(s), figure(s) or equation(s) came "
            f"back somewhere else:"
        )
        for kind, text in strayed:
            article = "an" if kind == "equation" else "a"
            print(f"    '{text[:80]}'" if kind == "text" else f"    {article} {kind}")
        print(f"    {WHY[import_told.ELSEWHERE]}")

    if plan.held_back:
        print(
            f"{len(plan.held_back)} paragraph(s) were moved where a paragraph would reach the "
            "next build without its identifier:"
        )
        for name, lost in plan.held_back:
            print(f"    {opening(name)}")
            if lost != name:
                print(f"      (it would leave behind: {opening(lost)})")
        print(f"    {WHY[import_told.UNSAFE]}")

    if plan.lost:
        what = " and ".join(f"{plan.lost.count(k)} {k}(s)" for k in sorted(set(plan.lost)))
        print(
            f"{what} of the document as sent could not be found in the returned one: deleted, "
            f"pasted twice, or changed while others were added or removed."
        )
        print(f"    {WHY[import_told.NOT_FOUND]}")

    if plan.unidentified or plan.vanished or reordered:
        if reordered:
            print(
                "\nParagraphs without an identifier - headings, list items, quotations, "
                "captions - came back in a different order, and were not compared:"
            )
        else:
            print(
                f"\n{max(len(plan.unidentified), len(plan.vanished))} paragraph(s) without "
                f"an identifier - a heading, list item, quotation or caption, new text, or a "
                f"paragraph tied to markup in or around it, such as display maths, a comment "
                f"closing past it, or a fence, `</div>` or definition directly under it - came "
                f"back different and were not compared:"
            )
        for text in plan.vanished[:12]:
            print(f"    - {text[:120]}")
        for text in plan.unidentified[:12]:
            print(f"    + {text[:120]}")
        for text in reordered[:shown]:
            print(f"    ~ {text[:120]}")
        if len(reordered) > shown:
            print(f"    ~ and {len(reordered) - shown} more")
        print(f"    {WHY[import_told.OTHER_TEXT]}")

    if plan.moved:
        print(f"{len(plan.moved)} paragraph(s) came back in a different place:")
        for name, was_at, now_at in plan.moved:
            print(f"    position {was_at} -> {now_at}: {opening(name)}")

    if plan.withheld:
        print(f"{len(plan.withheld)} paragraph(s) came back in a different place, not applied:")
        for name in plan.withheld:
            print(f"    {opening(name)}")
        print(f"    {WHY[import_told.BESIDE_NEW]}")
        for text in plan.held_by[:3]:
            print(f"    new text: {text.strip()[:110]}")

    verb = "merging" if applying else "would merge"
    for name, rebuilt in plan.merged.items():
        print(f"\n{verb} into {where(name)}:")
        changed(known[name][1], rebuilt)
        for words in plan.flattened.get(name, ()):
            print(f"    written as Word's plain text: '{words[:110]}'")
        if plan.flattened.get(name):
            print(
                "    The edit there meets bold, italics, code or a straight quote of the .md, "
                "and Word's text does not say how they go round the new words, so they are "
                "not kept there. Put them back in the .md where they mattered."
            )

    for refusal in plan.refused:
        print(f"\nNOT merged into {where(refusal.name)}:")
        changed((sent or {}).get(refusal.name, ""), refusal.text)
        for line in refusal.why:
            print(f"    {line}")

    for group in plan.joined:
        home = next(name for name in group if name in known)
        print(f"\n{len(group)} paragraphs came back joined into one, in {where(home)}:")
        for name in group:
            print(f"    {opening(name)}")
        print(f"    {WHY[import_told.JOINED]}")

    for name, text in plan.displaced:
        print(f"\nmoved in Word, left in place here: {known[name][1].strip()[:110]}")
        print(f"    + {text.strip()[:150]}")
        print(f"    {WHY[import_told.COPIED]}")
        left_on(name)

    for name in plan.gone:
        print(f"\ndeleted in Word, left in place here: {known[name][1].strip()[:110]}")
        print(f"    {WHY[import_told.DELETED]}")
        left_on(name)


def _seeded(
    source: Path, trusted: frozenset[str], followed: dict[str, str] | None = None
) -> list[dict]:
    """Reviewers and their points, read from the comments in a returned document.

    A comment keeps its paragraph only where the identifier is in `trusted`, still naming
    the text it named at the build, or `followed` to the identifier naming that text now
    (`roundtrip.Numbering.followed`), which is what G13 looks up. Anywhere else it would
    anchor the point to whatever paragraph sits there now, and G13 would then check the
    revision against the wrong one.

    A journal usually sends a PDF or an email and the points get typed in, which is where
    a point quietly becomes the easier point next to it. When the reviewer commented in a
    document this tool built, their words and the place they were about are both already in
    the file - and losing either on the way in is work the author redoes by hand.
    """
    from manuscript_guard.roundtrip import comments_in

    # Grouped by the slug, not the raw author. "Reviewer 2" and "REVIEWER 2" are two
    # buckets and one id, which put two people's points under one heading in the letter that
    # goes to the journal.
    anchors = {name: name for name in trusted} | (followed or {})
    by_author: dict[str, list[dict]] = {}
    for comment in comments_in(source):
        slug = re.sub(r"[^a-z0-9]+", "-", comment.author.lower()).strip("-")
        by_author.setdefault(slug or "reviewer", []).append(
            {
                "id": "",
                "comment": comment.text,
                "response": "",
                **({"where": anchors[comment.where]} if comment.where in anchors else {}),
            }
        )

    reviewers = []
    for index, (slug, points) in enumerate(sorted(by_author.items()), start=1):
        for position, point in enumerate(points, start=1):
            point["id"] = f"{index}.{position}"
        reviewers.append({"id": slug, "points": points})
    if reviewers:
        return reviewers
    empty = {"id": "1.1", "comment": "No comments found in the document.", "response": ""}
    return [{"id": "reviewer-1", "points": [empty]}]


def cmd_respond(args: argparse.Namespace) -> int:
    """`respond`, or with `--json` where the rounds stand once it has ended, as one object. The
    sentences then go to standard error, so that standard output holds the object alone; and
    with nothing else asked, the rounds are read and the letter is not written."""
    misused = _point_misused(args)
    if misused:
        print(f"manuscript-guard: {misused}", file=sys.stderr)
        return 2
    if args.letter is not None and args.divided is None:
        from manuscript_guard.letters.commands import cmd_letter

        return cmd_letter(args)
    if args.word:
        from manuscript_guard.cli_respond_word import cmd_word

        return cmd_word(args, _respond)
    run = (_change_point if args.point is not None
           else _put_letter_in if args.divided is not None else _respond)  # fmt: skip
    if not args.json:
        return run(args)
    from manuscript_guard.answering import told
    from manuscript_guard.policy import resolve_stage

    status = None
    if args.open or args.sent is not None or args.point is not None or args.divided is not None:
        # Asked before anything is written: with a stage that is none, a round was opened and
        # no object printed, and a program that tried again opened a second (review of #1308).
        resolve_stage(load_project(args.path)[0], None, args.submission)
        with contextlib.redirect_stdout(sys.stderr):
            status = run(args)
    said = told.document(load_project(args.path)[0], submission=args.submission, status=status)
    print(told.as_json(said))
    return status if status is not None else int(not said["ok"])


#: What `respond` takes with `--point` alone, by the name `args` has it under.
_OF_A_POINT = ("reviewer", "round", "comment", "response", "rebutted", "reads", "changed",
               "section", "at", "note", "without", "remove", "digest")  # fmt: skip


def _point_misused(args: argparse.Namespace) -> str | None:
    """Why the options given do not go together, or None."""
    given = [f"--{name}" for name in _OF_A_POINT if getattr(args, name) not in (None, [], False)]
    if args.divided is not None:
        if args.point is not None or set(given) - {"--round", "--digest"}:
            return "--divided adds the points of a letter, and goes with no other change of one"
        if args.open or args.sent is not None or args.source is not None or args.word:
            return ("--divided adds points to a round that is open: it does not go with --open, "
                    "--sent, --from or --word")  # fmt: skip
        return None
    if args.point is None:
        return f"{given[0]} goes with --point, which names the point" if given else None
    if args.open or args.sent is not None or args.source is not None or args.word:
        return ("--point changes a round that is open: it does not go with --open, --sent, --from "
                "or --word")  # fmt: skip
    if args.remove and set(given) - {"--remove", "--reviewer", "--round", "--digest"}:
        return "--remove takes the point out whole, and goes with none of what a point holds"
    claims = args.reads is not None or args.changed is not None
    if args.note is not None and not claims:
        return "--note says more of a change, given with --reads or --changed"
    if args.reads is None and (args.section is not None or args.at is not None):
        return "--section and --at say where the words given with --reads stand"
    if args.at is not None and not re.fullmatch(r".+:[1-9]\d*", args.at):
        return f"--at takes a file and a line of it, such as manuscript/main.md:12, not {args.at}"
    if not set(given) - {"--reviewer", "--round", "--digest"}:
        return "--point says which point; say what to do with it, such as --response or --reads"
    return None


def _change_point(args: argparse.Namespace) -> int:
    """`respond --point`: one point of a round added, changed or taken out, and what is then
    found of it. What is found refuses nothing: the round is written, as one typed by hand is."""
    from manuscript_guard.answering.change import Edit, change
    from manuscript_guard.answering.claim import claims
    from manuscript_guard.findings import WARN, merge_all
    from manuscript_guard.gates.revision import read_rounds

    project, _ = load_project(args.path)
    new: list[dict[str, str]] = []
    if args.reads is not None:
        file, _, line = (args.at or "").rpartition(":")
        new += claims(project, args.reads, at=(file, int(line)) if file else None,
                      section=args.section)  # fmt: skip
    if args.changed is not None:
        kind, name = args.changed
        new.append({"kind": kind, "name": name})
    if args.note is not None:
        new = [{**claim, "note": args.note} for claim in new]
    words = {name: getattr(args, name) for name in ("comment", "response", "rebutted")
             if getattr(args, name) is not None}  # fmt: skip
    edit = Edit(args.point, args.reviewer, words, tuple(new), tuple(args.without), args.remove)
    written = change(project, edit, number=args.round, digest=args.digest)
    where = written.path.relative_to(project.root).as_posix()
    if not written.changed:
        print(f"{where} says this of point {args.point} already")
    else:
        print(f"{'took point' if args.remove else 'wrote point'} {args.point} "
              f"{'out of' if args.remove else 'in'} {where}")  # fmt: skip
    for claim in new:
        place = f" ({claim['section']})" if claim.get("section") else ""
        print(f"  it now claims: {printable(claim.get('quote') or claim['name'])}{place}")
    found = [point.report for one in read_rounds(project, WARN) if one.path == written.path
             for point in one.points if point.point["id"] == args.point
             and (args.reviewer is None or point.reviewer == args.reviewer)]  # fmt: skip
    if any(report.findings for report in found):
        print(merge_all(found).render(project.root))
    return 0


def _put_letter_in(args: argparse.Namespace) -> int:
    """`respond --divided`: the points of a letter, as somebody has divided it, in a round."""
    from manuscript_guard.answering.points import PointRefusedError
    from manuscript_guard.letters import into_round, source

    project, _ = load_project(args.path)
    try:
        letter = None if args.letter is None else source.of_file(args.letter)
    except source.LetterUnreadable as error:
        raise PointRefusedError(str(error)) from None
    points = into_round.divided(into_round.of_file(args.divided), letter)
    done = into_round.put_in(project, points, number=args.round, digest=args.digest)
    where = done.written.path.relative_to(project.root).as_posix()
    print(f"{done.added} point{'' if done.added == 1 else 's'} added to {where}"
          + (f"; {done.kept} there already, left as they are" if done.kept else ""))  # fmt: skip
    return 0


def _respond(args: argparse.Namespace) -> int:
    """Open a revision round, or write the point-by-point response.

    A response is a document made almost entirely of claims about the paper - "we have
    revised the Methods" - and nothing checked any of them. Opening a round records the
    manuscript as the journal received it, so each claim can be checked against whether the
    file it names actually changed.
    """
    import yaml

    from manuscript_guard.gates.review import file_digests
    from manuscript_guard.gates.revision import check_revision
    from manuscript_guard.sent_copy import (
        NotWhatWasSent,
        fills_its_values,
        folder_of,
        keep,
        sealed,
    )

    project, _ = load_project(args.path)
    sent = project
    if args.sent and not all(one.is_dir() for one in args.sent):
        return _open_from_files(args, project)
    if args.sent:
        if len(args.sent) > 1:
            print("manuscript-guard: --sent takes one folder, the project as it was sent",
                  file=sys.stderr)  # fmt: skip
            return 2
        # Asked of the folder itself: a project is looked for upwards, and a folder inside
        # this paper would be read as this paper.
        folder = args.sent[0]
        if not (folder / "paper.yaml").is_file():
            print(
                f"manuscript-guard: {folder} holds no paper.yaml: --sent takes the whole "
                f"project as it was sent, such as a checkout of that commit, or the file the "
                f"journal received",
                file=sys.stderr,
            )
            return 2
        if args.open and folder.samefile(project.root):
            # By any name of it, a link or a drive of the network: only the system knows that
            # two are one folder.
            print(
                f"manuscript-guard: {folder} is this project itself, as it is now: leave --sent "
                f"out where its text and its results are still as they were when the paper was "
                f"sent. Otherwise give --sent the project as it was then, such as a checkout of "
                f"that commit, or the file the journal received",
                file=sys.stderr,
            )
            return 2
        sent, _ = load_project(folder)
        if not args.open:
            return _give_sent(project, sent)
        try:
            fills_its_values(sent)
        except NotWhatWasSent as exc:
            print(f"no round was opened from {sent.root}: {exc}.\n  {exc.way}")
            return 1

    if args.open:
        if args.source:
            # The same refusal `import` makes, for the same reason. Reading anchors out of a
            # document built from text that has since changed records a baseline describing
            # two different manuscripts - one command called that dangerous while the other
            # baked it into the revision record without a word.
            from manuscript_guard.gates.review import document_digest
            from manuscript_guard.roundtrip import (
                RoundTripError,
                numbering,
                numbering_refusal,
                stamp_of,
            )

            if args.source.is_file():
                _cli()._screened_first(args.source)
            try:
                carried = stamp_of(args.source)
            except RoundTripError as exc:
                print(f"manuscript-guard: {exc}", file=sys.stderr)
                return 2
            if _cli()._refused_marked_up(args.source, "read for comments"):
                return 1
            if carried is None:
                # Not offered --force: there is no baseline to override. The refusal used to
                # suggest it, and then refused it.
                print(
                    f"{args.source.name} carries no record of the source it was built from, so "
                    f"there is no telling which paragraphs its comments point at. Only a "
                    f"document this tool built can seed a round, and --force does not change "
                    f"that.\n  Run `manuscript-guard respond --open` without --from and type "
                    f"the points into the round file."
                )
                return 1
            try:
                numbered = numbering(
                    sent, args.source, stale=carried != document_digest(sent)
                )
            except RoundTripError as exc:
                print(f"manuscript-guard: {exc}", file=sys.stderr)
                return 2
            if numbered.refusal:
                print(numbering_refusal(args.source.name, numbered.refusal))
                return 1
            trusted = numbered.trusted
            if numbered.unsure:
                # As `import` does: one the document carries, it was built with.
                from manuscript_guard.roundtrip import paragraph_order

                try:
                    trusted |= numbered.unsure & set(paragraph_order(args.source))
                except RoundTripError as exc:
                    print(f"manuscript-guard: {exc}", file=sys.stderr)
                    return 2
            if carried != document_digest(sent) and not args.force:
                print(
                    f"{args.source.name} was not built from the manuscript as it now stands, "
                    f"so the paragraphs its comments point at are not the paragraphs on disk."
                    f"\n  Give the version it was built from with --sent <folder>, re-send a "
                    f"current build, or pass --force and check every anchor."
                )
                return 1

        number, document = _new_round(project, file_digests(sent))
        path = project.root / "revision" / f"round-{number}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        if args.source:
            document["reviewers"] = _seeded(args.source, trusted, numbered.followed)
        if args.source:
            # The paragraphs as they stood when the comments were made, so a point anchored
            # to one can be checked against that paragraph and not merely its file.
            # Hashed from the *source*, because that is what the gate re-hashes when it
            # checks. Hashing the .docx text instead made the two representations - rendered
            # prose against markdown carrying `{{bindings}}` - never equal, so the
            # comparison could not fire and the check was dead code. Its test passed because
            # the test built the baseline the way the gate reads it, not the way this
            # command writes it.
            from manuscript_guard.roundtrip import tagged_paragraphs

            document["submitted_paragraphs"] = {
                name: hashlib.sha256(entry[1].encode("utf-8")).hexdigest()
                for name, entry in tagged_paragraphs(sent).items()
            }
        kept = keep(sent, folder_of(project, number))
        document = sealed(document, kept)
        path.write_text(
            yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
            newline="\n",
        )
        print(f"opened {path.relative_to(project.root).as_posix()}")
        print(
            f"  {kept.folder.relative_to(project.root).as_posix()}/ keeps the manuscript as it "
            f"renders {'there' if args.sent else 'now'}, which every claimed revision is "
            f"checked against; the round's note holds a digest of each file, so leave both as "
            f"they are"
        )
        if kept.said:
            print(f"  {kept.said}")
        from manuscript_guard.markedup.rounds import keep_sent

        documents, missing = keep_sent(project, number, sent)
        for path in documents:
            print(
                f"  {path.relative_to(project.root).as_posix()} is the document the journal "
                f"received, which `build --marked-up` shows the revision's changes against"
            )
        if missing:
            print(f"  {missing}")
        if args.source:
            seeded = sum(len(r["points"]) for r in document["reviewers"])
            anchored = sum(
                1 for r in document["reviewers"] for p in r["points"] if p.get("where")
            )
            print(
                f"  {seeded} point(s) read from {args.source.name}, {anchored} of them "
                f"knowing which paragraph they are about."
            )
            from manuscript_guard.roundtrip import comments_in

            loose = sum(1 for c in comments_in(args.source) if c.where and c.where not in trusted)
            if loose:
                print(
                    f"  {loose} comment(s) were attached to a paragraph whose identifier no "
                    f"longer names the text commented on, so they are recorded without one: "
                    f"say in each point which paragraph it is about."
                )
        if args.sent is None:
            print(
                "  submitted_files records the manuscript as it stands now, which is what a\n"
                "  claimed revision is checked against. Open the round *before* you start\n"
                "  revising. If revising has begun, open it from what you sent, with\n"
                "  `respond --open --sent <file>`, the document the journal received, or\n"
                "  `--sent <folder>`, a checkout of that commit."
            )
        return 0

    # The same renderer the submission pack uses, so the letter an author reads here and the
    # letter the journal receives cannot come apart.
    from manuscript_guard.build.submission import response_letter

    letter = response_letter(project)
    if letter is None:
        print("no revision rounds. `manuscript-guard respond --open` starts one.")
        return 1

    output = project.path("build") / "response-to-reviewers.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(letter, encoding="utf-8", newline="\n")
    print(f"wrote {output.relative_to(project.root).as_posix()}")

    report = check_revision(project, submission=args.submission)
    print(report.render(project.root))
    return 0 if report.ok else 1


def _new_round(project, submitted: dict[str, str]) -> tuple[int, dict]:
    """The number of the round to open, and its note with one point to fill in."""
    from manuscript_guard.gates.revision import TEMPLATE_COMMENT, rounds

    number = max((n for n, _p in rounds(project)), default=0) + 1
    return number, {
        "schema": "manuscript-guard/revision/1",
        "round": number,
        "journal": project.paper.get("target_journal", "the journal"),
        "received_on": date.today().isoformat(),
        "submitted_files": submitted,
        "reviewers": [{"id": "reviewer-1", "points": [
            {"id": "1.1", "comment": TEMPLATE_COMMENT, "response": ""}]}],
    }  # fmt: skip


def _open_from_files(args: argparse.Namespace, project) -> int:
    """`respond --open --sent <file>`: a round held to the document the journal received, and
    not to the text as it is that day. The round keeps the text of each file, and of a Word
    document the document too, for the marked-up copy."""
    import yaml

    from manuscript_guard.markedup.rounds import PAPER, SUPPLEMENT
    from manuscript_guard.sent_copy import (
        FILES,
        WORD,
        NotWhatWasSent,
        copy_of_files,
        folder_of,
        read_sent,
        sealed,
    )

    refused = (
        "--sent <file> opens a round from that file: add --open" if not args.open else
        "--from reads the comments of a document this project built, and --sent <file> takes one "
        "from anywhere: with --from, give --sent the project as it was sent"
        if args.source else
        "--sent takes the paper, and once more its supplement where that was a file of its own"
        if len(args.sent) > 2 else
        "--sent takes one folder, or the files the journal received, and not both"
        if any(one.is_dir() for one in args.sent) else None
    )  # fmt: skip
    if refused:
        print(f"manuscript-guard: {refused}", file=sys.stderr)
        return 2
    for path in args.sent:
        if path.is_file() and path.suffix.lower() == ".docx":
            _cli()._screened_first(path)
    try:
        files = [read_sent(path) for path in args.sent]
    except NotWhatWasSent as exc:
        print(f"no round was opened: {exc}.\n  {exc.way}")
        return 1
    number, document = _new_round(project, {})
    path = project.root / "revision" / f"round-{number}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    folder = folder_of(project, number)
    kept = copy_of_files(files).write(folder)
    document[FILES] = [one.record for one in files]
    path.write_text(yaml.safe_dump(sealed(document, kept), sort_keys=False, allow_unicode=True),
                    encoding="utf-8", newline="\n")  # fmt: skip
    names = " and ".join(one.record["file"] for one in files)
    print(f"opened {path.relative_to(project.root).as_posix()}")
    print(f"  {folder.relative_to(project.root).as_posix()}/ keeps the text of {names}, which "
          f"every claim of new words is held to as it is printed. The round's note holds a digest "
          f"of it, so leave both as they are.")  # fmt: skip
    for one, source, name in zip(files, args.sent, (PAPER, SUPPLEMENT), strict=False):
        if one.record["format"] == WORD:
            # The one it kept may be all there is, once its note is lost.
            if not (folder / name).exists() or not source.samefile(folder / name):
                shutil.copy2(source, folder / name)
            print(f"  {(folder / name).relative_to(project.root).as_posix()} is a copy of "
                  f"{one.record['file']}, which `build --marked-up` shows the revision's changes "
                  f"against")  # fmt: skip
        for said in one.unread:
            print(f"  not read: {said}")
        if one.unread:
            print(f"  An author is asked about each new sentence that {one.record['file']} may "
                  "have held there.")  # fmt: skip
    return 0


def _give_sent(project, sent) -> int:
    """`respond --sent`: give each round whose note records the manuscript of `sent` its copy
    of it, where the round has none, or has one of text already revised."""
    from manuscript_guard.gates.revision import rounds
    from manuscript_guard.markedup.rounds import keep_sent
    from manuscript_guard.sent_copy import NotWhatWasSent, give

    if not rounds(project):
        print("no revision rounds. `manuscript-guard respond --open --sent <folder>` starts one "
              "from the version in that folder.")  # fmt: skip
        return 1
    try:
        given = give(project, sent)
    except NotWhatWasSent as exc:
        print(f"no round was given the version in {sent.root}: {exc}.\n  Nothing was written. "
              f"{exc.way}")  # fmt: skip
        return 1
    for number, kept in given:
        print(f"round {number} now keeps the manuscript as it was sent, in "
              f"{kept.folder.relative_to(project.root).as_posix()}/")  # fmt: skip
        if kept.said:
            print(f"  {kept.said}")
        for path in keep_sent(project, number, sent, over=False)[0]:
            print(f"  {path.relative_to(project.root).as_posix()} is the document the journal "
                  "received, which `build --marked-up` shows the revision's changes "
                  "against")  # fmt: skip
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    """Record an author's approval of the manuscript as it stands. The author's own act."""
    from manuscript_guard.approvals import NoSuchAuthor, approve, find_author, name_of

    project, _ = load_project(args.path)
    try:
        author = find_author(project, args.as_)
    except NoSuchAuthor as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    path = approve(project, author, args.note)
    print(f"{name_of(author)} approved the manuscript as it stands: {path}")
    return 0


def cmd_sign(args: argparse.Namespace) -> int:
    """Record a named person's sign-off of a finding only they may close. Their own act."""
    from manuscript_guard.approvals import NoSuchAuthor
    from manuscript_guard.deposit import package_signables
    from manuscript_guard.gates.design_review import override_signables
    from manuscript_guard.gates.identifier_confirmation import identifier_signables
    from manuscript_guard.gates.journal_quotes import manual_signables
    from manuscript_guard.gates.models import signables
    from manuscript_guard.panel.custodian import send_signables
    from manuscript_guard.sign_offs import (
        ANY_AUTHOR,
        CORRESPONDING,
        ROLES,
        author_named,
        holder,
        is_holder,
        sign,
    )

    # As `deposit` refuses it where it labels nothing (round 2 of #460).
    if args.retrospective is not None and not args.finding.startswith("DEPOSIT/"):
        print(f"manuscript-guard: --retrospective is for a plan's deposit, "
              f"DEPOSIT/custodian/<target>/preregistration, and {args.finding} is not a "
              "deposit's", file=sys.stderr)  # fmt: skip
        return 2
    project, _ = load_project(args.path)
    _namespace, results, _literature, _loaded = load_namespace(project)
    standing = signables(project, results) + override_signables(project) + \
        manual_signables(project) + send_signables(project)  # fmt: skip
    # An identifier key's, only where one is asked for: its work is read from its record.
    if args.finding.startswith("G7/identifier/"):
        standing += identifier_signables(project)
    # A revision round's, only where one is asked for: the manuscript is read for them.
    if args.finding.startswith("G13/"):
        from manuscript_guard.gates.revision import signables as round_signables

        standing += round_signables(project)
    # What the app's assistant may send, only where it is asked for: its provider is chosen in the
    # app, so `review.models` need not name it.
    if args.finding.startswith("G11/custodian/"):
        from manuscript_guard.panel.assistant.custodian import assistant_signables

        standing += assistant_signables(project, args.finding)
    # The package's, only where a sign-off of one is asked for: they are worked out from
    # every file the package would hold.
    if args.finding.startswith("PACKAGE/"):
        notes: list[str] = []
        standing += package_signables(project, results, notes)
        for note in dict.fromkeys(notes):
            print(f"manuscript-guard: {note}", file=sys.stderr)
    # The vault's, only where one is asked for: a run's small counts are worked out from its
    # outbox, inside the vault, and said without the counts.
    if args.finding.startswith("VAULT/"):
        from manuscript_guard.vault.release import vault_signables

        vaulted, notes = vault_signables(project, args.finding)
        for note in notes:
            print(f"manuscript-guard: {args.finding} cannot be worked out: {note}",
                  file=sys.stderr)  # fmt: skip
        standing += vaulted
    # A bundle's, only where one is asked for: it is worked out from every file it holds.
    if args.finding.startswith("DEPOSIT/"):
        from manuscript_guard.deposit.bundles import DepositError
        from manuscript_guard.deposit.command import deposit_signable

        try:
            bundled = deposit_signable(project, results, args.finding, args.retrospective)
        except DepositError as exc:
            if str(exc):
                print(f"manuscript-guard: {args.finding} cannot be planned: {exc}",
                      file=sys.stderr)  # fmt: skip
            return exc.status
        standing += [bundled] if bundled is not None else []
    found = [signable for signable in standing if signable.id == args.finding]
    if not found:
        ids = ", ".join(signable.id for signable in standing) or "none"
        print(
            f"manuscript-guard: no finding {args.finding} stands to be signed off "
            f"(those that do: {ids})",
            file=sys.stderr,
        )
        return 2
    signable = found[0]
    role = ROLES[signable.role]
    if signable.role == ANY_AUTHOR:
        # Any author authors.yaml lists signs that an identifier key names the work cited.
        try:
            person = author_named(project, args.as_)
        except NoSuchAuthor as exc:
            print(f"manuscript-guard: {exc}; any author signs off {signable.id}",
                  file=sys.stderr)  # fmt: skip
            return 2
        path = sign(project, signable, person, args.note)
        print(f"{person.name}, {role}, signed off {signable.id} as it stands: {path}")
        return 0
    try:
        person = holder(project, signable.role)
    except NoSuchAuthor as exc:
        print(f"manuscript-guard: roles: {signable.role} in authors.yaml: {exc}", file=sys.stderr)
        return 2
    if person is None:
        # The corresponding author is marked on an author, not named under `roles:`, whose
        # schema refuses the key (round 1 of #318).
        missing = f"names no {signable.role} under `roles:`"
        if signable.role == CORRESPONDING:
            missing = "marks no single author `corresponding: true`"
        print(
            f"manuscript-guard: authors.yaml {missing}; only {role} signs off {signable.id}",
            file=sys.stderr,
        )
        return 2
    if not is_holder(project, person, args.as_):
        print(
            f"manuscript-guard: {args.as_!r} is not {role}; authors.yaml names {person.name}",
            file=sys.stderr,
        )
        return 2
    path = sign(project, signable, person, args.note)
    print(f"{person.name}, {role}, signed off {signable.id} as it stands: {path}")
    return 0


def cmd_checker(args: argparse.Namespace) -> int:
    """Send a co-author the numbers to check, and take their answers back.

    Four verbs, and they are the whole of a round: `build` writes one file per person, `import`
    records what they sent back, `status` says where the round stands, and `recap` writes
    `checks/recap.md`, who checked what, or with `--check` holds one to the record. Nothing
    here asks the
    co-author to install, sign in or configure anything, and nothing here is particular to a
    model or a vendor: the file is a page, the answers are JSON, the record is a CSV.
    """
    from manuscript_guard.checking import ItemsError

    if getattr(args, "check", None) is not None and args.verb != "recap":
        print("manuscript-guard: --check belongs to `checker recap`", file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    try:
        items = _cli()._checking_items(project, args.items, build=args.verb == "build")
    except ItemsError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.verb == "build":
        return _cli()._checker_build(project, items, args)
    if args.verb == "import":
        return _checker_import(project, items, args)
    if args.verb == "recap":
        return _checker_recap(project, items, args)
    return _checker_status(project, items)


def _checker_import(project, items, args) -> int:
    from manuscript_guard.checking.register import read_register
    from manuscript_guard.checking.store import AnswersError, read_answers, record

    if not args.answers:
        # Without this the missing flag reached `Path.read_text` on `None` and the author
        # got an AttributeError. A forgotten flag is not a bug in the project.
        print(
            "manuscript-guard: checker import needs the files the co-authors sent back: "
            "`checker import --answers answers-<name>.json [more.json ...]`",
            file=sys.stderr,
        )
        return 2
    register = read_register(project.root)
    for path in args.answers:
        _cli()._screened_first(path)
    # Every file is read, checked and held to the register before any is recorded: one refused
    # file leaves the record as it was, and the import can be run again without it.
    try:
        read = [read_answers(path, project_root=project.root, project=project,
                             register=register) for path in args.answers]  # fmt: skip
    except AnswersError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    counted, troubled, notes_filed = 0, False, False
    for answers in read:
        brought = record(project.root, answers, items)
        counted += len(brought.recorded)
        troubled = troubled or bool(brought.stale or brought.unknown or brought.refused)
        said = [] if brought.claimed is False else [
            "claimed: the file names no page in checks/bundles.csv, so the name is its word"]
        if answers.orcid_differs:
            said.append("ORCID differs from authors.yaml")
        elif brought.author is False:
            said.append("not an author in authors.yaml")
        marks = f" ({'; '.join(said)})" if said else " (from the page built for them)"
        print(f"{answers.path.name}: {len(brought.recorded)} decision(s) recorded for "
              f"{brought.by}{marks}")  # fmt: skip
        if brought.skipped:
            print(f"  {brought.skipped} answer(s) already recorded, not written again")
        for called, why in brought.stale:
            print(f"  recorded, counting for nothing: {called} — {why}; the note is kept")
        for called in brought.unknown:
            print(
                f"  recorded, counting for nothing: {called} — this project has no such item "
                f"now; a cited sentence edited since the page was built is a new item, to "
                f"send again"
            )
        for called, why in brought.refused:
            print(f"  not recorded: {called} — {why}")
        filed, refused = _file_page_notes(project, answers)
        counted += filed
        troubled = troubled or refused
        notes_filed = notes_filed or bool(filed)
    if notes_filed:
        print("G11 reports each note until it is answered in its record: what was done in "
              "`resolution`, or why it is left in `overridden`.")  # fmt: skip
    # As before: nothing that counts came in, and something was wrong with what did.
    return 1 if troubled and not counted else 0


def _file_page_notes(project, answers) -> tuple[int, bool]:
    """File the notes an answers file holds, as `import` files a Word copy's comments
    (`checking/notes.py`), and say what was filed where. How many were filed or added to, and
    whether a record refused them."""
    from manuscript_guard.checking import notes
    from manuscript_guard.filed_comments import FilingError, write_filing

    filed, refused = 0, False
    for filing in notes.plan(project, answers):
        where = filing.path.relative_to(project.root).as_posix()
        if filing.refused:
            refused = True
            print(f"  notes from the page not filed in {where}: {filing.refused}.")
            continue
        if filing.document is not None:
            try:
                write_filing(filing)
            except (FilingError, OSError) as exc:
                refused = True
                print(f"  notes from the page not filed in {where}: {exc}")
                continue
            filed += len(filing.added)
            print(f"  {len(filing.added)} note(s) from the page filed in {where}: "
                  f"{', '.join(filing.added)}")  # fmt: skip
        if filing.kept:
            print(f"  {filing.kept} note(s) from the page filed already in {where}, not again")
        for identifier in filing.reworded:
            print(f"  {identifier} reads differently in {answers.path.name}; the record keeps "
                  f"the words it was filed with.")  # fmt: skip
    return filed, refused


def _checker_recap(project, items, args) -> int:
    """Write `checks/recap.md`, or with `--check` hold a recap to the record as it is now."""
    from manuscript_guard.checking import recap

    try:
        if args.check is not None:
            # A file named relative to the project, as every path in it is; an absolute
            # one stands as given.
            path = project.root / args.check
            code, said = recap.check(project, items, path)
            for line in said:
                print(line)
            return code
        made = recap.write(project, items)
    except recap.RecapError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    print(f"{project.root / recap.RECAP}: {len(items.items)} item(s), {made.head.rows} row(s) "
          f"of checks/decisions.csv, chain head {made.head.head}; root digest {made.root}")
    if made.earlier is not None and not made.earlier_holds:
        # Said and written into the recap, not refused: the recap is the record of it, and
        # `--check` against an earlier copy is what fails.
        print(f"  the earlier recap counted {made.earlier.rows} row(s) with chain head "
              f"{made.earlier.head}, and the record's first rows no longer give it: a row was "
              "edited, deleted or moved since")
    for flag in made.flags:
        print(f"  [{flag.status}] {flag.by} on {flag.title or flag.id}: {flag.note or '—'}")
    return 0


def _checker_status(project, items) -> int:
    from manuscript_guard.checking import status
    from manuscript_guard.checking.people import standing_of
    from manuscript_guard.checking.register import read_register

    standing = status(project.root, items)
    register = read_register(project.root)

    def claimed(decision) -> str:
        return "" if decision.bundle in register else " (claimed)"

    print(f"{len(items.items)} item(s); {standing.outstanding} nobody has answered")
    if standing.already:
        print(f"{standing.already} were already checked before this round")
    if standing.stale:
        print(
            f"{len(standing.stale)} answer(s) are about text that has changed since, so those "
            f"items are outstanding again:"
        )
        for decision in standing.stale:
            note = f": {decision.note}" if decision.note else ""
            print(f"  {decision.by}{claimed(decision)} on {decision.title or decision.id}{note}")
    if standing.earlier:
        print(
            f"{len(standing.earlier)} flag(s) on an earlier version of an item, given after the "
            f"same person's answer about this version; they count for nothing:"
        )
        for decision in standing.earlier:
            print(f"  [{decision.status}] {decision.by}{claimed(decision)} on "
                  f"{decision.title or decision.id}: {decision.note or '—'}")  # fmt: skip
    if standing.orphaned:
        print(
            f"{len(standing.orphaned)} answer(s) are about items this project no longer has; "
            f"they stay in the record and count for nothing:"
        )
        # By the person and the sentence: a cited sentence edited since it was answered is a new
        # item, and the old answer, named by its id, could not be traced to anyone or anything.
        for decision in standing.orphaned:
            print(f"  {decision.by}{claimed(decision)} on {decision.title or decision.id}")
    for person in standing.people:
        counts = standing.by_person[person]
        said = ", ".join(f"{n} {name}" for name, n in sorted(counts.items()))
        number = sum(1 for d in standing.counting if d.by == person and d.bundle not in register)
        marks = [f"{number} claimed, from no page in checks/bundles.csv"] if number else []
        why = standing_of(project, person)
        marks += [why] if why else []
        print(f"  {person}: {said}" + (f" ({'; '.join(marks)})" if marks else ""))
    for decision in standing.wrong:
        print(f"  [{decision.status}] {decision.by}{claimed(decision)} on {decision.title}: "
              f"{decision.note or '—'}")  # fmt: skip
    for identifier, decisions in standing.disagreements:
        who = "; ".join(f"{d.by}{claimed(d)} says {d.status}" for d in decisions)
        print(f"  disagreement on {decisions[0].title or identifier}: {who}")
    return 0


def add_review(sub: argparse._SubParsersAction) -> None:
    """Add `review`."""
    review = sub.add_parser("review", help="show where the review stands")
    review.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    review.add_argument("--digest", action="store_true", help="print the manuscript digest only")
    review.add_argument(
        "--files",
        action="store_true",
        help="print the per-file digests a review record lists as what it read",
    )
    review.add_argument("--submission", action="store_true")
    review.add_argument(
        "--record",
        metavar="REVIEWER",
        help="write review/round-N/REVIEWER.yaml for the manuscript as it now stands, with "
        "the digests filled in. G11 blocks submission until every reviewer has filed one, "
        "and there was no command that produced one",
    )
    review.add_argument(
        "--reading",
        metavar="READER",
        help="with --record or --seal: who made this reading, where a remit is read more "
        "than once "
        "(openai/<model>, or a person's name). Written as review/round-N/REVIEWER.READER.yaml "
        "beside the reviewer's plain record (under review/design/ with --design), so neither "
        "replaces the other, and listed among the reviewer's readers in the panel, which is "
        "what makes the gate read it",
    )
    review.add_argument(
        "--seal",
        metavar="REVIEWER",
        help="seal review/round-N/REVIEWER.yaml (or its reading, with --reading) once its "
        "findings are written: adds reading_sha256, a digest of what the reader wrote, and "
        "G11 reports reading-altered if that changes. Once only; `review --run` seals what "
        "it files",
    )
    review.add_argument(
        "--design",
        action="store_true",
        help="a design round: with --record, write review/design/round-N/REVIEWER.yaml for "
        "the analysis plan and the feasibility results as they now stand; with --seal, seal "
        "it; with --run, have the models in review.models read the plan; alone, say where "
        "the design rounds stand (G12)",
    )
    review.add_argument(
        "--record-figure",
        metavar="FIGURE",
        help="write <figure>.review.yaml, with the content digest G10 asks for and never "
        "printed; a figure the manuscript places outside figures/ by its path from the "
        "project's root",
    )
    review.add_argument(
        "--verdict",
        choices=sorted({*RECORD_VERDICTS, *FIGURE_VERDICTS}),
        help="required with --record or --record-figure",
    )
    review.add_argument(
        "--round",
        type=_cli().Whole(1),
        help="review round. Default 1 with --record; with --run, the first round somebody "
        "has not reported in",
    )
    review.add_argument("--by", help="who did the reading; defaults to the reviewer id")
    review.add_argument("--remit", help="what this reviewer is responsible for noticing")
    review.add_argument("--summary", help="the reviewer's overall comment")
    review.add_argument(
        "--ai-use",
        action="store_true",
        help="list each model the records show at work, what it did and when, and the AI use "
        "authors.yaml declares, for the AI-use statement; writes nothing",
    )
    review.add_argument(
        "--providers",
        action="store_true",
        help="list the model providers a panel can be read by, the environment variable "
        "each key comes from, and whether it is set. No key is printed",
    )
    review.add_argument(
        "--run",
        action="store_true",
        help="have the round's panel read by the models in paper.yaml's review.models and "
        "file each reading as a review record. Says which files go to which provider and "
        "how many calls that is, then needs a yes before anything is sent",
    )
    review.add_argument(
        "--dry-run",
        action="store_true",
        help="with --run: say which files would go to which provider and how many calls "
        "that is, write the exact request bodies under build/, and send nothing",
    )
    review.add_argument(
        "--one-each",
        action="store_true",
        help="with --run: one model per reviewer, dealt across review.models in turn, "
        "instead of every model reading every remit",
    )
    review.add_argument(
        "--yes",
        action="store_true",
        help="with --run: send without being asked. For a script the author wrote; an "
        "agent asks the author first. The statement of what is sent where is still printed",
    )
    review.add_argument(
        "--json",
        action="store_true",
        help="print where the rounds stand as data: each reading with its verdict, and what it "
        "raised with the words it is about, whether they still stand in the text, and its "
        "answer. With --providers or --run --dry-run: say the same as data, with what each "
        "provider's own pages said of what it keeps and trains on, for a program that puts the "
        "question to the person itself. With --ai-use: what the records show, as data",
    )
    review.add_argument(
        "--agreed",
        metavar="FINGERPRINT",
        help="with --run --yes: the `fingerprint` of the statement the person said yes to, as "
        "--run --dry-run --json gave it. Nothing is sent where what would be sent has changed "
        "since",
    )
    review.add_argument(
        "--suggestions",
        action="store_true",
        help="write the edits the round's readings suggest into "
        "build/suggestions/round-N.docx as Word tracked changes, each under its reader's "
        "name with its finding as a comment; accept or refuse them in Word, then `import` "
        "that document to record what was decided. An edit that would change a number, a "
        "binding or a citation, or whose words are not found exactly once, is not written",
    )
    review.add_argument(
        "--report",
        metavar="FILE.md",
        type=Path,
        help="write the start of a reviewer's report from a round's readings (--round, else "
        "the last): each remit's major and minor findings with their quotes and readers, and "
        "how the review was prepared; never over a file. It quotes the manuscript",
    )
    review.add_argument(
        "--audit",
        metavar="AUDIT.json",
        type=Path,
        help="with --report: a saved `audit --json`, whose counts, chance-match rates and "
        "reference lookups the report gives",
    )
    review.add_argument(
        "--report-check",
        metavar="FILE.md",
        type=Path,
        help="hold a reviewer's report to the works it cites: each citation to its numbered "
        "entry, each work to the registries (--lookup), each citing sentence to its passage "
        "(--passages); exit 1 on a citation with no entry, a work not looked up or retracted, "
        "or a passage missing or not in its source",
    )
    review.add_argument(
        "--passages",
        metavar="FILE.yaml",
        type=Path,
        help="with --report-check: the report's passages, by default its name with "
        ".passages.yaml",
    )
    review.add_argument(
        "--lookup",
        action="store_true",
        help="with --report-check: ask the registries about each work the report cites, and "
        "Europe PMC for its abstract; sends only the report's own DOIs, PMIDs and titles. "
        "With --dry-run, says what it would send and sends nothing",
    )
    review.add_argument(
        "--lookup-cache",
        metavar="DIR",
        type=Path,
        help="with --report-check --lookup: keep each answer in DIR, and read it from there",
    )
    review.set_defaults(func=_cli().cmd_review)


def _add_point_options(respond: argparse.ArgumentParser) -> None:
    """Those of `respond --point`, which none of the others goes with but --json."""
    point = respond.add_argument_group("one point of a round")
    point.add_argument(
        "--point", metavar="ID",
        help="add or change this point of the round, such as 1.3, and leave the rest of its "
        "file as it is; what is not given stays",
    )  # fmt: skip
    point.add_argument(
        "--reviewer", metavar="ID",
        help="whose point it is, such as reviewer-1: for a new one, or where two have one of "
        "this name",
    )  # fmt: skip
    point.add_argument("--round", type=_cli().Whole(1), metavar="N",
                       help="the round (default: the last)")  # fmt: skip
    point.add_argument("--comment", metavar="TEXT", help="what the reviewer wrote")
    point.add_argument("--response", metavar="TEXT", help="the answer; empty takes it out")
    point.add_argument(
        "--rebutted", metavar="TEXT", help="why nothing changed; empty takes it out"
    )
    point.add_argument(
        "--reads", metavar="WORDS",
        help="claim that the text now reads these words: the whole sentences they are in, or "
        "the title, the heading or the cell, are quoted, and the section named",
    )  # fmt: skip
    point.add_argument(
        "--section", metavar="TITLE",
        help="with --reads: the section to name, where it is not the heading above the words",
    )  # fmt: skip
    point.add_argument(
        "--at", metavar="FILE:LINE",
        help="with --reads: where the words are, where the text has them more than once",
    )  # fmt: skip
    point.add_argument(
        "--changed", nargs=2, metavar=("KIND", "NAME"),
        help="claim another change: results, figure, analysis or manuscript, and its name, "
        "such as figure forest.svg",
    )  # fmt: skip
    point.add_argument(
        "--note", metavar="TEXT", help="with --reads or --changed: what else to say of the change"
    )
    point.add_argument(
        "--without", type=_cli().Whole(1), action="append", default=[], metavar="N",
        help="take out the change the point claims in this place, counted from 1; may be given "
        "more than once",
    )  # fmt: skip
    point.add_argument("--remove", action="store_true", help="take the point out")
    point.add_argument(
        "--digest", metavar="SHA256",
        help="write nothing unless the round's file is still the one of this digest, as "
        "`respond --json` gave it",
    )  # fmt: skip


def add_import(sub: argparse._SubParsersAction) -> None:
    """Add `import`, `respond`, `approve` and `sign`."""
    importer = sub.add_parser(
        "import", help="bring a co-author's Word edits back into the manuscript source"
    )
    importer.add_argument("document", type=Path, help="the edited .docx")
    importer.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    importer.add_argument("--apply", action="store_true", help="merge the safe hunks")
    importer.add_argument(
        "--force", action="store_true", help="import even if it was built from older source"
    )
    importer.add_argument(
        "--csl",
        type=Path,
        help="the citation style the document was built with, where it is no longer where "
        "the build found it",
    )
    importer.add_argument(
        "--json", action="store_true",
        help="print what the document changes, what is left and why, and its comments, as data; "
        "with --apply, what was changed",
    )  # fmt: skip
    importer.set_defaults(func=_cli().cmd_import)

    respond = sub.add_parser(
        "respond", help="open a revision round, or write the point-by-point response"
    )
    respond.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    respond.add_argument("--open", action="store_true", help="start a new round")
    respond.add_argument(
        "--from",
        dest="source",
        type=Path,
        help="seed the round from the comments in a returned .docx",
    )
    respond.add_argument(
        "--sent",
        type=Path,
        action="append",
        metavar="PATH",
        help="what the journal received. With --open, the file that was sent, a .docx or the .tex "
        "that starts the paper, and once more for a supplement sent as a file of its own; or the "
        "project as it was sent, its results too, such as a checkout of that commit. Alone, that "
        "folder gives a round that has no copy of what was sent, or the wrong one, its copy, if "
        "the files there are the ones the round records",
    )
    respond.add_argument("--submission", action="store_true")
    respond.add_argument(
        "--word", action="store_true",
        help="write the letter as a Word document too; one that is not ready says so in itself, "
        "and with --submission is not written",
    )  # fmt: skip
    respond.add_argument(
        "--force", action="store_true", help="seed even from an out-of-date document"
    )
    respond.add_argument(
        "--letter", type=Path, metavar="FILE",
        help="divide the journal's letter, a Word document, a PDF or a text file, into its "
        "reviewers' points, and say what is no point and what is not sure; it needs no project "
        "and writes nothing",
    )  # fmt: skip
    respond.add_argument(
        "--json", action="store_true",
        help="print where each round stands: its points, and what is found of each; alone, it "
        "writes no letter; with --letter, print the division",
    )  # fmt: skip
    respond.add_argument(
        "--divided", type=Path, metavar="FILE",
        help="put the points of a divided letter in the open round, from a file that holds what "
        "`--letter FILE --json` prints, once put right. The words stay the letter's, and with "
        "--letter as well, no line of it may be missing. A point that is there stays as it is",
    )  # fmt: skip
    _add_point_options(respond)
    respond.set_defaults(func=_cli().cmd_respond)

    approve_ = sub.add_parser(
        "approve",
        help="record an author's approval of the manuscript as it stands; the author's own act",
    )
    approve_.add_argument("path", nargs="?", type=Path, default=Path("."))
    approve_.add_argument(
        "--as", dest="as_", required=True,
        help="the author: ORCID iD, e-mail address, full name or family name",
    )  # fmt: skip
    approve_.add_argument("--note", help="anything the author says with the approval")
    approve_.set_defaults(func=_cli().cmd_approve)

    sign_ = sub.add_parser(
        "sign",
        help="record a named person's sign-off of a finding only they may close, such as a "
        "G15 warning for the statistician; that person's own act",
    )
    sign_.add_argument("path", nargs="?", type=Path, default=Path("."))
    sign_.add_argument(
        "--as", dest="as_", required=True,
        help="the person authors.yaml names for the role, or any author for an identifier "
        "key's finding or a revised sentence's: ORCID iD, e-mail address or name",
    )  # fmt: skip
    sign_.add_argument(
        "--finding", required=True, help="the id the finding's hint names, such as "
        "G15/model-few-events/adjusted",
    )  # fmt: skip
    sign_.add_argument("--note", help="anything the person says with the sign-off")
    sign_.add_argument("--retrospective", metavar="WHY",
                       help="for a plan deposited after its first results "
                       "(DEPOSIT/custodian/<target>/preregistration): the reason `deposit` was "
                       "given, which its README holds")  # fmt: skip
    sign_.set_defaults(func=_cli().cmd_sign)


def add_checker(sub: argparse._SubParsersAction) -> None:
    """Add `checker`."""
    checker = sub.add_parser(
        "checker", help="send a co-author the numbers to check, and take their answers back"
    )
    checker.add_argument("verb", choices=["build", "import", "status", "recap"])
    checker.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    checker.add_argument("--for", dest="name", default="", help="build: who the file is for")
    checker.add_argument(
        "--all", dest="every", action="store_true",
        help="build: one page for each author in authors.yaml",
    )  # fmt: skip
    checker.add_argument(
        "--except", dest="leave_out", action="append", default=[], metavar="AUTHOR",
        help="build --all: leave this author out (again for more)",
    )  # fmt: skip
    checker.add_argument(
        "--to", default="",
        help="build: who they send the answers back to (the corresponding author unless given)",
    )  # fmt: skip
    checker.add_argument(
        "-o", "--output", type=Path,
        help="build: where to write the file, or with --all the folder for the files",
    )  # fmt: skip
    checker.add_argument("--title", help="build: what the page calls itself")
    checker.add_argument(
        "--answers", type=Path, nargs="+", help="import: the files the co-authors sent back"
    )
    checker.add_argument(
        "--items", type=Path,
        help="the items file, if not checks/items.json; a relative path is read from the "
        "working folder, where --check's is read under the project",
    )
    checker.add_argument(
        "--check", nargs="?", const="checks/recap.md", default=None, metavar="FILE",
        help="recap: make the recap in FILE (checks/recap.md unless given; a relative FILE "
        "is under the project) again from the record and the manuscript, and exit 1 at the "
        "first line that differs; name the project before --check",
    )  # fmt: skip
    checker.set_defaults(func=_cli().cmd_checker)
