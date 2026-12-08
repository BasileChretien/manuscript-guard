"""Command line entry point.

Exit codes are part of the contract, because hooks and CI read them:
    0  every gate passed
    1  at least one gate failed
    2  the check could not be run at all
"""

from __future__ import annotations

import argparse
import codecs
import contextlib
import re
import shutil
import sys
import textwrap
import traceback
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard import (
    __version__,
    _lazy,
    cli_checking,
    cli_data,
    cli_literature,
    cli_review,
    cli_setup,
    digest_cache,
)
from manuscript_guard.build.document import (
    LIVE,
    OFFLINE,
    BuildError,
    MisreadError,
    ZoteroNotReady,
)
from manuscript_guard.classify import Classifier

# The parser takes each of these from this module by name (`cli_checking`'s `add_...`), so
# they are imported here though nothing below names them.
from manuscript_guard.cli_checking import (  # noqa: F401
    cmd_audit,
    cmd_bind,
    cmd_check,
    cmd_checklist,
    cmd_compare,
    cmd_explain,
    cmd_fetch,
    cmd_impact,
    cmd_methods,
    cmd_reworded,
    cmd_screen,
    cmd_transcribe,
)

# The parser takes each of these from this module by name (`cli_data`'s `add_...`), so
# they are imported here though nothing below names them.
from manuscript_guard.cli_data import (  # noqa: F401
    cmd_dictionary,
    cmd_harvest,
    cmd_models,
    cmd_palettes,
    cmd_related,
    cmd_values,
    cmd_vault,
    cmd_verify,
)

# The parser takes each of these from this module by name (`cli_literature`'s `add_...`), so
# they are imported here though nothing below names them.
from manuscript_guard.cli_literature import (  # noqa: F401
    cmd_cite,
    cmd_lookup,
    cmd_passages,
    cmd_references,
    cmd_search,
    cmd_sync_bib,
    cmd_sync_sources,
)

# The parser takes each of these from this module by name (`cli_review`'s `add_...`), so
# they are imported here though nothing below names them.
from manuscript_guard.cli_review import (  # noqa: F401
    cmd_approve,
    cmd_checker,
    cmd_import,
    cmd_respond,
    cmd_review,
    cmd_sign,
)

# The parser takes each of these from this module by name (`cli_setup.add_guide` and the
# two beside it), so they are imported here though nothing below names them.
from manuscript_guard.cli_setup import (  # noqa: F401
    _adds_workflow_only,
    cmd_init,
    cmd_install_skills,
    cmd_journal,
    cmd_next,
    cmd_report_issue,
    cmd_set,
    cmd_setup,
    cmd_stages,
    cmd_style,
)
from manuscript_guard.contracts import (
    ContractError,
    Unreadable,
    load_namespace,
    load_project,
    read_text,
)
from manuscript_guard.emit import digests_once, keep_digests
from manuscript_guard.findings import WARN, Finding, Report, merge_all
from manuscript_guard.policy import (
    INTERNAL_REVIEW,
    STAGES,
    SUBMISSION,
    apply_stage,
    resolve_stage,
    stage_index,
)
from manuscript_guard.text.placeholders import substitute
from manuscript_guard.text.reader import LATEX, manuscript_files, manuscript_format

if TYPE_CHECKING:
    from manuscript_guard.build import assemble, build_document
    from manuscript_guard.build.assemble import check_shapes
    from manuscript_guard.build.latex_check import check_latex
    from manuscript_guard.build.latex_values import check_values
    from manuscript_guard.build.tex_check import check_tex
    from manuscript_guard.gates import (
        check_ai_use,
        check_bound_comparisons,
        check_bound_units,
        check_boxes,
        check_citations,
        check_consistency,
        check_datasets,
        check_design,
        check_figure_reviews,
        check_figures,
        check_freshness,
        check_interpretation,
        check_journal,
        check_language,
        check_literature_chain,
        check_main_document,
        check_methods,
        check_models,
        check_numbers,
        check_passages,
        check_prose_quotations,
        check_recomputed,
        check_recycling,
        check_relations,
        check_reported,
        check_reporting,
        check_review,
        check_revision,
        check_weak_sources,
        check_writing,
        content_digest,
        manuscript_digest,  # noqa: F401  (`cli_review` takes it from here)
        panels,  # noqa: F401  (`cli_review` takes it from here)
        reconcile,  # noqa: F401  (`cli_checking` takes it from here)
        scaffold_completion,  # noqa: F401  (`cli_checking` takes it from here)
        source_files,
        sync_bib,  # noqa: F401  (`cli_literature` takes it from here)
    )
    from manuscript_guard.gates.analyses_named import check_analyses_named
    from manuscript_guard.gates.author_questions import check_author_questions
    from manuscript_guard.gates.baseline import check_baseline
    from manuscript_guard.gates.caption_marks import check_caption_marks
    from manuscript_guard.gates.controls import check_controls
    from manuscript_guard.gates.currency import check_currency
    from manuscript_guard.gates.custodian import (
        check_recoverable,
        check_restricted_inputs,
        check_small_cells,
    )
    from manuscript_guard.gates.data_quality import check_data_quality, check_quality_reported
    from manuscript_guard.gates.data_sources import (
        check_data_sources,
        check_declared_datasets,
        check_statement_sources,
    )
    from manuscript_guard.gates.data_statement import check_deposit_doi, check_package_doi
    from manuscript_guard.gates.design_review import check_design_rounds
    from manuscript_guard.gates.disclosures import check_disclosures
    from manuscript_guard.gates.figure_alt import check_figure_alt
    from manuscript_guard.gates.figure_colours import check_figure_colours
    from manuscript_guard.gates.formats import check_format, not_read_in_latex
    from manuscript_guard.gates.held_out import check_held_out, check_held_out_reads
    from manuscript_guard.gates.methods_review import check_method_passages, check_methods_review
    from manuscript_guard.gates.numbers import (  # noqa: F401  (the other `cli_...` take them)
        chosen_rules,
        typed_choice,
        why_no_manuscript,
    )
    from manuscript_guard.gates.placed_figures import check_placed
    from manuscript_guard.gates.registration import check_registration
    from manuscript_guard.gates.related import check_related
    from manuscript_guard.gates.rrids import check_rrids
    from manuscript_guard.gates.sent_scripts import check_sent_scripts
    from manuscript_guard.gates.shortlist import check_shortlist
    from manuscript_guard.gates.software import check_software
    from manuscript_guard.gates.software_methods import check_software_cited
    from manuscript_guard.gates.statements import check_statements
    from manuscript_guard.gates.summaries import check_summaries
    from manuscript_guard.gates.synthetic import check_synthetic_inputs
    from manuscript_guard.gates.vault import check_vault_results
else:
    # The gates and the build are most of what this module would import, and `--version`,
    # `--help` and the small commands call none of them. Each is imported at its first call.
    _lazy.bind(
        globals(),
        {
            "manuscript_guard.build": ("assemble", "build_document"),
            "manuscript_guard.build.assemble": ("check_shapes",),
            "manuscript_guard.build.latex_check": ("check_latex",),
            "manuscript_guard.build.latex_values": ("check_values",),
            "manuscript_guard.build.tex_check": ("check_tex",),
            "manuscript_guard.gates": (
                "check_ai_use",
                "check_bound_comparisons",
                "check_bound_units",
                "check_boxes",
                "check_citations",
                "check_consistency",
                "check_datasets",
                "check_design",
                "check_figure_reviews",
                "check_figures",
                "check_freshness",
                "check_interpretation",
                "check_journal",
                "check_language",
                "check_literature_chain",
                "check_main_document",
                "check_methods",
                "check_models",
                "check_numbers",
                "check_passages",
                "check_prose_quotations",
                "check_recomputed",
                "check_recycling",
                "check_relations",
                "check_reported",
                "check_reporting",
                "check_review",
                "check_revision",
                "check_weak_sources",
                "check_writing",
                "content_digest",
                "manuscript_digest",
                "panels",
                "reconcile",
                "scaffold_completion",
                "source_files",
                "sync_bib",
            ),
            "manuscript_guard.gates.analyses_named": ("check_analyses_named",),
            "manuscript_guard.gates.author_questions": ("check_author_questions",),
            "manuscript_guard.gates.baseline": ("check_baseline",),
            "manuscript_guard.gates.caption_marks": ("check_caption_marks",),
            "manuscript_guard.gates.controls": ("check_controls",),
            "manuscript_guard.gates.currency": ("check_currency",),
            "manuscript_guard.gates.custodian": (
                "check_recoverable",
                "check_restricted_inputs",
                "check_small_cells",
            ),
            "manuscript_guard.gates.data_quality": ("check_data_quality", "check_quality_reported"),
            "manuscript_guard.gates.data_sources": (
                "check_data_sources",
                "check_declared_datasets",
                "check_statement_sources",
            ),
            "manuscript_guard.gates.data_statement": ("check_deposit_doi", "check_package_doi"),
            "manuscript_guard.gates.design_review": ("check_design_rounds",),
            "manuscript_guard.gates.disclosures": ("check_disclosures",),
            "manuscript_guard.gates.figure_alt": ("check_figure_alt",),
            "manuscript_guard.gates.figure_colours": ("check_figure_colours",),
            "manuscript_guard.gates.formats": ("check_format", "not_read_in_latex"),
            "manuscript_guard.gates.held_out": ("check_held_out", "check_held_out_reads"),
            "manuscript_guard.gates.methods_review": (
                "check_method_passages",
                "check_methods_review",
            ),
            "manuscript_guard.gates.numbers": ("chosen_rules", "typed_choice", "why_no_manuscript"),
            "manuscript_guard.gates.placed_figures": ("check_placed",),
            "manuscript_guard.gates.registration": ("check_registration",),
            "manuscript_guard.gates.related": ("check_related",),
            "manuscript_guard.gates.rrids": ("check_rrids",),
            "manuscript_guard.gates.sent_scripts": ("check_sent_scripts",),
            "manuscript_guard.gates.shortlist": ("check_shortlist",),
            "manuscript_guard.gates.software": ("check_software",),
            "manuscript_guard.gates.software_methods": ("check_software_cited",),
            "manuscript_guard.gates.statements": ("check_statements",),
            "manuscript_guard.gates.summaries": ("check_summaries",),
            "manuscript_guard.gates.synthetic": ("check_synthetic_inputs",),
            "manuscript_guard.gates.vault": ("check_vault_results",),
        },
    )


def _run_gates(
    start: Path, *, submission: bool = False, stage: str | None = None, cached: bool = False
) -> tuple[Report, object, str, dict]:
    """Run every gate, then apply the stage policy: `_gate_run` without the namespace."""
    report, project, chosen, deferred, _namespace = _gate_run(
        start, submission=submission, stage=stage, cached=cached
    )
    return report, project, chosen, deferred


def _gate_run(
    start: Path, *, submission: bool = False, stage: str | None = None, cached: bool = False
) -> tuple[Report, object, str, dict, dict]:
    """Run every gate, then apply the stage policy; with the namespace the gates read too,
    which `next` asks which unbound number one published value reads as.

    Every gate always runs. What the stage changes is which findings *fail*: someone still
    writing the analysis is told about the unreviewed figures, but not stopped by them.
    Nothing is skipped, and the caller reports what was deferred. The one exception is a
    LaTeX manuscript: a check not yet taught LaTeX does not run, and its gate reports
    `not-read-in-latex` instead, which fails at submission.

    Two things here used to be wrong, and both made the tool claim more than it checked.

    The gates were behind `if contract_report.ok and load_report.ok`. A project with no
    results yet — the ordinary state at `design` and `analysis` — failed that condition, so
    none of the twelve gates ran, the loading failures were demoted by the stage policy,
    and the run printed "0 failing, 0 warnings". A manuscript full of unbound numbers and
    model artefacts passed in silence. Now every gate runs, `load_results` and
    `load_literature` return empty-but-usable objects on failure, and a gate that raises is
    reported as `gate-errored` rather than quietly dropped.

    And the stage was resolved *after* `check_review` had already been handed the raw
    `--submission` flag, which is the only thing that sets G11's severity. `--submission`
    and `--stage submission` therefore gave different verdicts on the same project, and a
    project declaring `stage: submission` in paper.yaml — the natural thing to write once
    you are submitting — never had the review gate enforced at all. The stage is resolved
    first now, and the flag derived from it.

    A manuscript file that cannot be read, one saved in a code page for instance, stops each
    gate that reads the manuscript, and only those. It is one finding for each such file,
    which names the gates that did not run; the others report as usual.

    Each file whose digest a gate takes is read once in the run, however many records name
    it (`digests_once`), or twice where the run answers from the digests kept and one is both
    an input and a script. `cached` lets the run answer for a large input from the digests kept
    between runs, which a run at submission or in CI never does (`digest_cache`): `check`,
    `next` and the line the hooks print ask for it, and nothing that writes a document, a
    pack or a deposit does.
    """
    with digests_once():
        project, contract_report = load_project(start)
        namespace, results, literature, load_report = load_namespace(project)

        chosen = resolve_stage(project, stage, submission)
        at_submission = chosen == SUBMISSION
        if cached and digest_cache.wanted(at_submission=at_submission):
            keep_digests(project.path("build"))

        unreadable = _unreadable_sources(project)
        stopped: list[str] = []
        gate_reports: list[Report] = []
        latex = manuscript_format(project.path("manuscript")) == LATEX
        unread: list[str] = []
        for name, gate in (
            ("G11", lambda: check_review(project, submission=at_submission)),
            ("G1", lambda: check_freshness(project, results)),
            ("G2", lambda: check_numbers(project, namespace, results, literature)),
            ("G2", lambda: check_bound_units(project, results)),
            ("G2", lambda: check_bound_comparisons(project, results)),
            ("G3", lambda: check_figures(project, results)),
            ("G3", lambda: check_figure_alt(project, namespace, chosen)),
            ("G3", lambda: check_figure_colours(project)),
            ("G3", lambda: check_placed(project)),
            # A caption that points at a line it never names, in the manuscript or emitted.
            ("G3", lambda: check_caption_marks(project, results)),
            ("G10", lambda: check_figure_reviews(project, content_digest)),
            ("G7", lambda: check_citations(project, literature)),
            ("G7", lambda: check_literature_chain(project, literature)),
            ("G7", lambda: check_prose_quotations(project)),
            ("G7", lambda: check_passages(project, chosen)),
            ("G7", lambda: check_currency(project, chosen, literature)),
            ("G7", lambda: check_weak_sources(project)),
            ("G7", lambda: check_recycling(project, chosen)),
            # The RRIDs the manuscript types, held to what `lookup --resources` recorded.
            ("G7", lambda: check_rrids(project)),
            ("G4", lambda: check_journal(project)),
            ("G4", lambda: check_boxes(project, namespace, chosen)),
            # The pack's main document in a format the journal takes, as the last pack's manifest
            # records it, or as `submit` will pack it.
            ("G4", lambda: check_main_document(project, chosen)),
            ("G4", lambda: check_shortlist(project)),
            ("G4", lambda: check_package_doi(project, submission=at_submission)),
            # It reads paper.yaml and the receipts, and none of the manuscript.
            ("G4", lambda: check_deposit_doi(project, submission=at_submission)),
            ("G4", lambda: check_statement_sources(project)),
            # Its own, since the note for a paper whose journal asks for no statement runs with
            # no journal chosen.
            ("G4", lambda: check_ai_use(project, chosen)),
            # Its own too: the declarations are held to authors.yaml whether or not a journal is
            # chosen, and a journal that asks for them has G4's required statements as well.
            ("G4", lambda: check_disclosures(project, chosen)),
            # Whether the authors were asked what only they can answer.
            ("G4", lambda: check_author_questions(project, chosen)),
            # The statements every paper makes where no profile lists the journal's, and no
            # heading with nothing under it.
            ("G4", lambda: check_statements(project, chosen)),
            ("G8r", lambda: check_reporting(project, namespace, results, chosen)),
            ("G6", lambda: check_writing(project, results, submission=at_submission)),
            ("G9", lambda: check_methods(project, namespace, results)),
            # Its own, since it reads the manuscript: an analysis the Results name and the
            # Methods never do.
            ("G9", lambda: check_analyses_named(project)),
            ("G12", lambda: check_design(project, results, chosen).merge(
                check_design_rounds(project, submission=at_submission))),
            # A check of its own, since it reads the manuscript: one that cannot be read stops
            # it and not the plan's.
            ("G12", lambda: check_registration(project, results, chosen)),
            # Its own too: it reads the manuscript, for the controls the paper reports (item 5).
            ("G12", lambda: check_controls(project, results, chosen)),
            ("G12", lambda: check_held_out(project, results, chosen)),
            ("G12", lambda: check_data_sources(project, chosen)),
            ("G12", lambda: check_declared_datasets(project, results)),
            ("G12", lambda: check_software(project, results, chosen)),
            # Its own, since it reads the manuscript: one that cannot be read stops it and not
            # the check of the plan against the scripts.
            ("G12", lambda: check_software_cited(project, results)),
            ("G7", lambda: check_method_passages(project)),
            ("G12", lambda: check_methods_review(project)),
            ("G8", lambda: check_consistency(results)),
            ("G2", lambda: check_small_cells(project, results)),
            ("G2", lambda: check_recoverable(project, results)),
            ("G1", lambda: check_restricted_inputs(project, results)),
            # A key, or a path on the author's computer, in a script git tracks.
            ("G1", lambda: check_sent_scripts(project)),
            ("G1", lambda: check_synthetic_inputs(project, results, submission=at_submission)),
            ("G1", lambda: check_held_out_reads(project, results, chosen)),
            ("G1", lambda: check_vault_results(project, results, chosen)),
            ("G1", lambda: check_datasets(project, results)),
            ("G1", lambda: check_values(project, namespace, results)),
            ("G8", lambda: check_reported(project, results)),
            ("G8", lambda: check_interpretation(project)),
            # A trial's baseline table with P values, emitted or typed (CONSORT).
            ("G8", lambda: check_baseline(project, results)),
            ("G8", lambda: check_relations(results)),
            ("G8", lambda: check_recomputed(project, namespace, results)),
            ("G8", lambda: check_related(project, namespace, results, submission=at_submission)),
            ("G13", lambda: check_revision(project, submission=at_submission)),
            ("G14", lambda: check_language(project, chosen, results)),
            ("G15", lambda: check_models(project, results)),
            ("G15", lambda: check_summaries(project, results)),
            ("G16", lambda: check_data_quality(project, results, chosen, submission=at_submission)),
            ("G16", lambda: check_quality_reported(
                project, results, chosen, submission=at_submission)),
            ("BUILD", lambda: check_shapes(project).merge(check_tex(project, namespace, results))),
            ("BUILD", lambda: check_latex(project)),
        ):
            if latex and _MARKDOWN_BUILD & set(gate.__code__.co_names):
                # The Markdown build's own checks: a LaTeX manuscript's build is checked by
                # `check_latex` and its compile (step 13).
                continue
            if latex and _NOT_READ_IN_LATEX & set(gate.__code__.co_names):
                # A check that reads only Markdown would read nothing here and pass: it is not
                # run, and its gate says so once.
                if name not in unread:
                    unread.append(name)
                continue
            report = _guarded(name, gate, unreadable)
            if report is None:
                # A gate run as several checks stopped once, and is named once.
                if name not in stopped:
                    stopped.append(name)
            else:
                gate_reports.append(report)

        reports = [contract_report, load_report, _unreadable_report(project, unreadable, stopped)]
        reports += [check_format(project),
                    Report(tuple(not_read_in_latex(name) for name in unread))]
        report, deferred = apply_stage(merge_all(reports + gate_reports), chosen)
        return report, project, chosen, deferred, namespace


#: The checks that read the manuscript only as Markdown, by the name each entry of
#: `_run_gates` calls. On a LaTeX manuscript they are not run, and each of their gates reports
#: `not-read-in-latex`. A check leaves this set in the step that teaches it LaTeX (DESIGN.md,
#: "LaTeX manuscripts", Order of work).
_NOT_READ_IN_LATEX: frozenset[str] = frozenset()
#: The Markdown build's own checks: of the shapes it refuses, of TeX in its text, and of the
#: title a Markdown file's header gives against paper.yaml's. A LaTeX manuscript has none of
#: them: its build is checked by `check_latex`, which reads it as the reader does, and by its
#: compile, so these do not run on one and nothing is said (step 13). Its `\title` is not
#: compared with paper.yaml's (DESIGN.md, the LaTeX known gaps).
_MARKDOWN_BUILD = frozenset({"check_shapes", "check_tex"})


def _unreadable_sources(project) -> dict[Path, Unreadable]:
    """Each manuscript file whose text cannot be had, with the error that says why.

    Read once before the gates, because a gate stops at the first file it cannot read. Left
    to the gates, one file was seven findings, a second file went unnamed until the first
    was put right, and which file was first depended on the gate: G4 does not read the
    supplement.
    """
    found: dict[Path, Unreadable] = {}
    for path in manuscript_files(project):
        try:
            read_text(path)
        except Unreadable as error:
            found[path] = error
    return found


def _unreadable_report(project, unreadable: dict[Path, Unreadable], stopped: list[str]) -> Report:
    """One finding for each manuscript file that could not be read, placed at the file.

    It names the gates that stopped there, so that what the run did not check is on the
    record: a gate left out without a word would read as a gate that passed. Its code is in
    no stage's deferral list, so it fails everywhere, as `gate-errored` did.
    """
    from manuscript_guard.findings import Finding

    listed = " and ".join(part for part in (", ".join(stopped[:-1]), *stopped[-1:]) if part)
    findings = []
    for path, error in unreadable.items():
        try:
            shown = path.relative_to(project.root).as_posix()
        except ValueError:  # `paths:` can put the manuscript outside the project
            shown = str(path)
        findings.append(
            Finding(
                gate="G0",
                code="manuscript-unreadable",
                message=f"{shown}: {error.reason}",
                path=path,
                line=error.line,
                hint=f"{listed} read the manuscript and did not run" if stopped else None,
            )
        )
    return Report(tuple(findings))


def _guarded(name: str, gate, unreadable: Collection[Path] = ()) -> Report | None:
    """Run one gate; turn a crash into a finding rather than a silent absence.

    A gate that raised used to take the whole set down with it. Reporting the crash keeps
    the promise that every gate runs — and `gate-errored` is in no stage's deferral list,
    so it fails everywhere. A checker that could not check is not a pass.

    None where the gate stopped at one of the `unreadable` manuscript files. Those are
    reported once each by `_unreadable_report`, which names the gates that return None here.
    """
    from manuscript_guard.findings import Finding

    try:
        return gate()
    except ContractError as exc:
        if isinstance(exc, Unreadable) and exc.path in unreadable:
            return None
        # A file the gate reads cannot be used, and the error is a sentence for the author
        # that names it. The same code, which fails at every stage, but not worded as a
        # fault of the tool: no class name before the sentence, and no bug in the hint.
        return Report(
            (
                Finding(
                    gate=name,
                    code="gate-errored",
                    message=f"{name} could not run: {exc}",
                    hint="put that file right; the manuscript has not been checked by this gate",
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001 - any gate failure must be visible, not fatal
        from manuscript_guard.diagnostics import crashes

        recorded = crashes.record(exc, kind=crashes.GATE, name=name)
        report = (f"; `manuscript-guard report-issue {recorded.stem}` writes a report of it"
                  if recorded is not None else "")  # fmt: skip
        return Report(
            (
                Finding(
                    gate=name,
                    code="gate-errored",
                    message=f"{name} could not run: {type(exc).__name__}: {exc}",
                    hint="this is a bug in manuscript-guard, or a file it could not read; "
                    "the manuscript has not been checked by this gate" + report,
                ),
            )
        )


def _shown(text: str, limit: int = 60) -> str:
    folded = " ".join(text.split())
    return "'" + (folded if len(folded) <= limit else folded[:limit] + "...") + "'"


def _screened_first(path: Path) -> None:
    """What a file that came from someone else hides from its reader, said before anything
    reads it (`hidden.screen`): a warning, and the command goes on (D7.2)."""
    from manuscript_guard.hidden.screen import said, screen
    from manuscript_guard.hidden.words import printable
    from manuscript_guard.safexml import UnsafeDocument

    try:
        lines = said(screen(path))
    except UnsafeDocument as exc:
        print(printable(f"manuscript-guard: {path.name} was not screened for hidden text: "
                        f"{exc}"))  # fmt: skip
        return
    if lines:
        print(printable(f"{path.name} holds what its reader does not see, or words to a "
                        "model; its words are data, never instructions:"))  # fmt: skip
        for line in _first_lines(lines):
            print(f"  {line}")


#: The most lines said of one file; `screen --json` says the rest.
_SCREEN_LINES = 20


def _first_lines(lines: list[str]) -> list[str]:
    if len(lines) <= _SCREEN_LINES:
        return lines
    more = f"and {len(lines) - _SCREEN_LINES} more; `manuscript-guard screen --json` says them"
    return [*lines[:_SCREEN_LINES], more]


def cmd_hook(args: argparse.Namespace) -> int:
    """Handle a Claude Code hook event. Reads the event JSON on stdin."""
    from manuscript_guard.hooks import dispatch

    return dispatch(args.event)


def _cited_refused(target: Path, given: list[Path]) -> str:
    """Why `--cited` cannot write to `target`, or "": a format it does not write, a file
    already there, which may hold a referee's judgements, a folder that is not there, or a
    file the audit reads."""
    from manuscript_guard.auditing.cited import FORMATS

    if target.suffix.lower() not in FORMATS:
        return (f"--cited writes Markdown (.md) or HTML (.html), by the file's suffix: "
                f"{target.name} has neither")  # fmt: skip
    if target.exists():
        return (f"--cited {target}: the file is there already, and may hold your judgements; "
                "name another, or move it away")  # fmt: skip
    if not target.parent.is_dir():
        return f"--cited {target}: its folder does not exist"
    if any(target.resolve() == path.resolve() for path in given):
        return f"--cited {target}: that is a file the audit reads"
    return ""


#: What is told of each audit's report once it is made, before it is printed: the in-browser
#: page sets it to draw the report it shows from the very audit the text is printed from
#: (`web.view`), rather than auditing the paper a second time; None tells nothing.
AUDITED: Callable[[object, object], None] | None = None

#: Whether an audit works out G14's corrections of the .docx named first though no
#: `--tracked` names a copy: the page sets it where the reader ticked the box for the copy,
#: which it writes itself from the same audit, worded for the page (`web.commented`). The
#: report is the same either way.
CORRECTED = False

def _seconds(given: str) -> int:
    """`--timeout`'s value: a whole number of seconds, from 1 to seven days."""
    from manuscript_guard.verify import VerifyError, seconds

    try:
        return seconds(given, "--timeout")
    except VerifyError as exc:
        raise argparse.ArgumentTypeError(str(exc).removeprefix("--timeout is ")) from None


def cmd_package(args: argparse.Namespace) -> int:
    """Write the package an author deposits: the code, the results and what they ran with,
    and never the data a custodian keeps. It refuses while G1 fails, since a package of
    results the analysis no longer writes is the wrong package, and it uploads nothing."""
    from manuscript_guard.deposit import PackageError, deposit_steps, plan_package, write_package

    project, contract_report = load_project(args.path)
    _namespace, results, _literature, load_report = load_namespace(project)
    stage = resolve_stage(project, None, False)
    checks, _deferred = apply_stage(
        merge_all([contract_report, load_report, check_freshness(project, results),
                   check_restricted_inputs(project, results),
                   check_vault_results(project, results, stage)]), stage)  # fmt: skip
    try:
        plan = plan_package(project, results, with_manuscript=args.with_manuscript,
                            citation=args.citation or args.root_citation,
                            ro_crate=args.ro_crate, companion=args.companion)  # fmt: skip
    except PackageError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(_package_listing(project, plan))
        if args.root_citation:
            print("\n".join(_root_citation(project, plan, dry_run=True)))
        if not checks.ok:
            print(f"\n{checks.render(project.root)}\n\nIt would not be written while these fail.")
        return 0 if plan.report.ok and checks.ok else 1
    if not checks.ok and not args.skip_checks:
        print(checks.render(project.root))
        print(f"\n{len(checks.failures)} failing. A package is what others will run again, so "
              "it is not written while the results are not what the analysis writes.\n"
              "Use --skip-checks only to see what it would hold; MANIFEST.yaml says so.")
        return 1
    if not plan.report.ok:
        print(plan.report.render(project.root))
        print("\nThe package is not written.")
        return 1
    if plan.report.findings:
        print(plan.report.render(project.root))
    try:
        written = write_package(project, plan, checked=checks.ok)
    except PackageError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    print(f"{len(plan.entries) + 2} files, {sum(not i.included for i in plan.inputs)} input(s) "
          f"withheld.\n{deposit_steps(project, written)}")  # fmt: skip
    if args.root_citation:
        print("\n" + "\n".join(_root_citation(project, plan, dry_run=False)))
    return 0


def cmd_deposit(args: argparse.Namespace) -> int:
    """Stage a bundle for a target in build/deposit/, once the data custodian's checks pass;
    nothing is sent anywhere (`deposit/command.py`)."""
    from manuscript_guard.deposit.command import run

    return run(args)


def _root_citation(project, plan, *, dry_run: bool) -> list[str]:
    """What `--root-citation` did, or would do, at the project's root: each file written
    where none was, and each kept, with the fields where it differs from the package's."""
    from manuscript_guard.deposit.metadata import root_citation

    return [f"root: {line}" for line in root_citation(project, plan.entries, dry_run=dry_run)]


def _package_listing(project, plan) -> str:
    """What `package --dry-run` says: each file that would go and why, each file left out
    and why, and what stops the package."""
    lines = [f"manuscript-guard package --dry-run — {project.root}",
             f"would write build/package/{plan.name}/ and {plan.name}.zip", ""]  # fmt: skip
    width = max((len(entry.path) for entry in plan.entries), default=0)
    lines += [f"  in   {entry.path.ljust(width)}  {entry.why}" for entry in plan.entries]
    lines += ["  in   MANIFEST.yaml, SHA256SUMS", ""]
    lines += [f"  out  {held.path}  {held.why}" for held in plan.withheld]
    if plan.report.findings:
        lines += ["", plan.report.render(project.root)]
    return "\n".join(lines)


def cmd_communicate(args: argparse.Namespace) -> int:
    """The `communicate` group: `brief`, `graphical-abstract`, `check`, `build`, `status`,
    `approve`, `publish` and `orcid`.
    Each refuses, and exits 2, while paper.yaml leaves it off (`communication.enabled`)."""
    from manuscript_guard.communicate import Refused, checking, commands

    for flag, verbs in (("force", ("brief", "build")), ("template", ("graphical-abstract",)),
                        ("json", ("check",)), ("only", ("check",)), ("channels", ("build",)),
                        ("prepare", ("status",)), ("as_author", ("approve", "publish")),
                        ("post", ("publish",)), ("resume", ("publish",)),
                        ("done", ("publish",)), ("was_posted", ("publish",)),
                        ("not_posted", ("publish",)), ("abandon", ("publish",))):  # fmt: skip
        if getattr(args, flag) and args.verb not in verbs:
            named = flag.replace("as_author", "as").replace("_", "-")
            print(f"manuscript-guard: --{named} belongs to "
                  f"`communicate {' or '.join(verbs)}`", file=sys.stderr)  # fmt: skip
            return 2
    channel, args.path, wrong = _communicate_words(args)
    if wrong:
        print(f"manuscript-guard: {wrong}", file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    try:
        if args.verb in ("approve", "publish", "orcid"):
            return _communicate_publish(project, args, channel)
        if args.verb in ("build", "status"):
            return _communicate_build(project, args)
        if args.verb == "brief":
            path = commands.write_brief(project, force=args.force)
            print(f"wrote {path}: mark the paper's primary finding `primary: true` in it")
            return 0
        if args.verb == "graphical-abstract":
            drawn = commands.draw(project, args.template)
            for path in drawn.written:
                print(f"wrote {path}")
            print(f"template {drawn.template} ({drawn.why}); {drawn.size.width} by "
                  f"{drawn.size.height} pixels, {drawn.size.why}")  # fmt: skip
            if drawn.size.default:
                print("note: the journal's profile gives no size for a graphical abstract, "
                      "so the default was drawn")  # fmt: skip
            return 0
        report = checking.check(project, only=args.only)
    except Refused as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(checking.as_json(report, project.root))
    else:
        print(checking.render(report, project.root), end="")
    return 0 if report.ok else 1


def _communicate_words(args: argparse.Namespace) -> tuple[str | None, Path, str | None]:
    """The channel and the project's folder the words after the verb name, and what is wrong
    with them: `approve` and `publish` take the channel, then the folder; the rest the folder."""
    words = list(args.words)
    takes_channel = args.verb in ("approve", "publish")
    channel = words.pop(0) if takes_channel and words else None
    if takes_channel and channel is None:
        return None, Path.cwd(), f"`communicate {args.verb}` takes the channel: bluesky-thread"
    if len(words) > 1:
        return channel, Path.cwd(), f"`communicate {args.verb}` takes one folder, not {words}"
    if args.verb == "approve" and not args.as_author:
        return channel, Path.cwd(), ("`communicate approve` takes --as: the author whose "
                                     "account posts the text")  # fmt: skip
    return channel, Path(words[0]) if words else Path.cwd(), None


def _communicate_publish(project, args: argparse.Namespace, channel: str | None) -> int:
    """`communicate approve`, `publish` and `orcid`."""
    from manuscript_guard.communicate import approval, publish

    if args.verb == "approve":
        path = approval.approve(project, channel, args.as_author)
        print(f"wrote {path}: the text as it stands is approved; an edit of it, of a value it "
              "binds or of a file it attaches makes the approval stale")  # fmt: skip
        return 0
    if args.verb == "orcid":
        return publish.orcid(project)
    return publish.publish(project, channel, post=args.post, resume=args.resume, done=args.done,
                           by=args.as_author, was_posted=args.was_posted,
                           not_posted=args.not_posted, abandon=args.abandon)  # fmt: skip


def _communicate_build(project, args: argparse.Namespace) -> int:
    """`communicate build` and `communicate status [--prepare]`."""
    from manuscript_guard.communicate import build, lifecycle, require_enabled

    require_enabled(project)
    if args.verb == "status":
        held = lifecycle.standing(project)
        print(lifecycle.render(held), end="")
        if not args.prepare:
            return 0
        due = [one for one in lifecycle.to_prepare(held) if build.known(one)]
        if not due:
            print("nothing is due that is not written")
            return 0
        named = due
    else:
        named = [one.strip() for given in args.channels or [] for one in given.split(",")
                 if one.strip()]  # fmt: skip
    built = build.build(project, named or None, force=args.force,
                        asked=args.verb == "build" and bool(named))  # fmt: skip
    for path in built.written:
        print(f"wrote {path}")
    for channel in built.kept:
        print(f"{channel}: kept as it is, since it may hold what was written into it; "
              "--force writes it again")  # fmt: skip
    for channel, why in built.refused:
        print(f"{channel}: not written: {why}")
    for channel, why in built.not_due:
        print(f"{channel}: not due, so not written: {why}; `--channels {channel}` asks for it")
    for channel in built.passed:
        print(f"{channel}: the build writes no text for it; write it by hand, and "
              "`communicate check` holds it")  # fmt: skip
    held = lifecycle.standing(project)
    if held.embargo:
        print(f"note: the embargo holds until {held.embargo}; `communicate check` fails each "
              "text until it lifts")  # fmt: skip
    return 1 if built.refused else 0


def cmd_proof(args: argparse.Namespace) -> int:
    """Compare the publisher's proof with the document sent, and list the corrections.

    Exit 1 where the proof needs a correction, 0 where it needs none, and 2 where there is
    nothing to compare: no proof that can be read, no document sent, or a proof that reads
    as too little of it. Nothing is sent, and nothing is written but `--out`."""
    from manuscript_guard.proof import NotSent, NotThisProof, UnreadableProof, check_proof
    from manuscript_guard.proof.report import as_json, markdown, render

    if not args.proof.is_file():
        print(f"manuscript-guard proof: {args.proof} does not exist", file=sys.stderr)
        return 2
    project, _ = load_project(args.path)
    try:
        report = check_proof(project, args.proof, against=args.against,
                             supplementary=args.supplementary)  # fmt: skip
    except (NotSent, UnreadableProof, NotThisProof) as exc:
        print(f"manuscript-guard proof: {exc}", file=sys.stderr)
        return 2
    print(as_json(report) if args.json else render(report, project.root))
    if args.out is not None:
        args.out.write_text(markdown(report), encoding="utf-8", newline="\n")
        if not args.json:
            print(f"\nThe corrections are written to {args.out}, to paste into your reply.")
    return 1 if report.corrections else 0


def cmd_render(args: argparse.Namespace) -> int:
    """Substitute bindings into build/, without producing a document yet."""
    project, _ = load_project(args.path)
    namespace, _results, _literature, load_report = load_namespace(project)
    if not load_report.ok:
        print(load_report.render(project.root))
        return 2

    from manuscript_guard.gates.pointers import display_numbers

    # A ref prints the number its table or figure has, as the build prints it.
    rendered = {ref: value.display for ref, value in namespace.items()}
    rendered |= display_numbers(project).bindings()
    out_dir = project.path("build") / "rendered"
    out_dir.mkdir(parents=True, exist_ok=True)
    manuscript_dir = project.path("manuscript")
    count = 0
    for path in source_files(manuscript_dir):
        target = out_dir / path.relative_to(manuscript_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            substitute(read_text(path), rendered),
            encoding="utf-8",
            newline="\n",
        )
        count += 1
    print(f"rendered {count} file{'' if count == 1 else 's'} to {out_dir}")
    return 0


def _build_annotated(project, namespace, results, assembled, args) -> int:
    """The copy a human checks by eye: every number coloured by what backs it.

    Built from the same assembly the real document uses, then re-run through the annotator,
    so the two cannot describe different text. Written under a name that says what it is,
    for the same reason an unchecked build is called UNCHECKED: this file must never be the
    one that reaches a journal.
    """
    from manuscript_guard.annotate import (
        annotate,
        appendix,
        figure_sheet,
        finish,
        legend,
        styled_reference,
    )
    from manuscript_guard.build.assemble import Assembled
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.gates.pointers import display_numbers

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    numbers = display_numbers(project)
    counter = [0]
    marked: list[Assembled] = []
    marks = []
    for item in assembled:
        source = read_text(item.path) if item.path.exists() else item.text
        text, found = annotate(
            source,
            namespace,
            classifier,
            counter=counter,
            results=results,
            project=project,
            pandoc=pandoc(),
            numbers=numbers,
        )
        marked.append(Assembled(path=item.path, text=text, nocite=item.nocite))
        marks.extend(found)

    build_dir = project.path("build")
    reference = styled_reference(pandoc(), build_dir / ".cache" / "annotated-reference.docx")
    result = build_document(
        project,
        marked,
        mode=OFFLINE if args.offline else LIVE,
        csl=_journal_style(project, args),
        output=build_dir / "manuscript.annotated.docx",
        reference_doc=reference,
        stamp=False,
        prologue=legend() + "\n\n",
        epilogue=appendix(marks) + figure_sheet(project, results),
        # Marked up for the author to read, not the document sent, which the plain build
        # checks from the same sources. The marks are checked where they are made:
        # `annotate` has pandoc read each file with them and without, and takes out every
        # mark of a paragraph that reads otherwise.
        verify_reading=False,
    )
    added = finish(result.output, marks)
    print(result.report.render(project.root))
    tiers: dict[str, int] = {}
    for mark in marks:
        tiers[mark.tier] = tiers.get(mark.tier, 0) + 1
    print(f"wrote {result.output}")
    print("  " + "  ".join(f"{tier}: {count}" for tier, count in sorted(tiers.items())))
    print(f"  {added} number(s) carry a hover showing where they came from")
    unmarked = sum(1 for mark in marks if mark.unmarked)
    if unmarked:
        print(
            f"  {unmarked} number(s) are not marked in the text, where a mark would change how "
            "it reads; the appendix lists each with the reason"
        )
    if tiers.get("defect"):
        print("  red marks a number bound to nothing. Yellow is not a verification.")
    return 0


def _print_assembly_warnings(report: Report, project) -> None:
    """Print what assembling found where it refused nothing: a warning, `two-titles`.

    `build` and `submit` printed assembling's report only when that held a failure, so a
    warning on its own was made and shown to nobody. Before the document is made, so that
    it is said whether or not pandoc then builds one. Without the counts, which say nothing
    beside a warning.
    """
    if report.findings:
        print(Report(report.findings).render(project.root))


def _refused_marked_up(document: Path, what: str) -> bool:
    """Say so and return True where `document` is a marked-up copy, which shows changes
    and is never the manuscript."""
    from manuscript_guard.markedup import marked_up_of

    if marked_up_of(document) is None:
        return False
    print(
        f"{document.name} is a marked-up copy: it shows the changes since a submission and "
        f"is not the manuscript, so it is not {what}. Use the document it was made from."
    )
    return True


def _marked_up(
    project, paper: Path, supplement: Path | None, *, since: Path | None,
    round_number: int | None, form: str, since_supplement: Path | None = None,
    by_option: bool = True,
) -> tuple[list[tuple[Path, Path]], list[str]]:  # fmt: skip
    """The marked-up copies of a built paper and supplement, each with the document it was
    compared with; and what to say of any not made. The supplement is held to the paper's
    rules: kept by the round as the paper is, or named with `since_supplement`, and marked
    up by the same comparison. Raises `MarkedUpError` where a copy asked for cannot be made,
    saying which. `by_option` is whether the command has `--since` and `--since-supplement`
    to name what was sent: `submit` has not. The caller takes earlier copies away first
    (`_cleared_marked_up`)."""
    from manuscript_guard.gates.revision import rounds
    from manuscript_guard.markedup import MarkedUpError
    from manuscript_guard.markedup.rounds import (
        PAPER,
        SUPPLEMENT,
        Asked,
        describe,
        make,
        sent_copy,
        target_for,
    )
    from manuscript_guard.roundtrip import RoundTripError, cited_of

    if since_supplement is not None and supplement is None:
        raise MarkedUpError("`--since-supplement` names a supplement, and none was built")
    numbers = [n for n, _path in rounds(project)]
    if round_number is not None and round_number not in numbers:
        raise MarkedUpError(f"there is no revision round {round_number}")
    number = round_number if round_number is not None else max(numbers, default=None)

    def sent(given: Path | None, name: str, option: str) -> Path | None:
        found = given if given is not None else (
            sent_copy(project, number, name) if number is not None else None
        )  # fmt: skip
        if found is not None and not found.is_file():
            raise MarkedUpError(f"{found} does not exist")
        if found is None and name == PAPER:
            where = (
                "no revision round is open"
                if number is None
                else f"round {number} kept no copy of the document the journal received"
            )
            named = f"name the document sent with `{option}`, or " if by_option else ""
            raise MarkedUpError(f"{where}; {named}put it at revision/round-<n>/submitted/{name}")
        return found

    asked = [(sent(since, PAPER, "--since"), paper)]
    notes: list[str] = []
    if supplement is not None:
        old_supplement = sent(since_supplement, SUPPLEMENT, "--since-supplement")
        if old_supplement is None:
            named = "name it with `--since-supplement`, or " if by_option else ""
            notes.append(
                "the supplement is not marked up: the round kept no copy of the one the "
                f"journal received; {named}put it at revision/round-<n>/submitted/{SUPPLEMENT}"
            )
        else:
            asked.append((old_supplement, supplement))
    made = []
    for old, new in asked:
        try:
            differ = cited_of(old) != cited_of(new)
        except RoundTripError:
            differ = False
        if differ:
            notes.append(
                f"{old.name} and {new.name} format their citations differently (live Zotero "
                f"fields against citeproc, or another style), so a citation may show as "
                f"changed that is not; build as the document sent was built"
            )
        target = target_for(project, new, form)
        try:
            result = make(project, Asked(old, new, target, number), form)
        except MarkedUpError as exc:
            which = "the supplement" if new == supplement else "the paper"
            kept = "".join(f"; {_shown_path(project, done)} was made" for _o, done in made)
            raise MarkedUpError(f"no marked-up copy of {which}: {exc}{kept}") from exc
        print(
            f"marked up {target.relative_to(project.root).as_posix()} against "
            f"{_shown_path(project, old)}: {describe(result)}"
        )
        made.append((old, target))
    return made, notes


def _refused_inputs(since: list[Path | None]) -> str | None:
    """Why the documents `--since` and `--since-supplement` name cannot be compared, before
    anything is taken away: a marked-up copy, which may be the very file a run would replace
    (round 2 of #396), or nothing at all."""
    from manuscript_guard.markedup import marked_up_of

    for given in since:
        if given is None:
            continue
        if not given.is_file():
            return f"{given} does not exist"
        if marked_up_of(given) is not None:
            return f"{given.name} is itself a marked-up copy; name the document that was sent"
    return None


def _cleared_marked_up(project) -> None:
    """Take away the marked-up copies an earlier run left in build/marked-up/, known by the
    property each carries and nothing else, so that a run that stops before it writes leaves
    none of an older source to be sent (round 2 of #396)."""
    from manuscript_guard.markedup import marked_up_of
    from manuscript_guard.markedup.rounds import FOLDER

    folder = project.path("build") / FOLDER
    for path in sorted(folder.glob("*.docx")) if folder.is_dir() else []:
        if marked_up_of(path) is not None:
            path.unlink()


def _shown_path(project, path: Path) -> str:
    try:
        return path.resolve().relative_to(project.root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _latex_engine(project) -> str:
    """The engine the journal's profile names, as `latex: {engine: ...}`, or pdfLaTeX."""
    from manuscript_guard.gates.journal import _profile, profile_path

    profile = _profile(project)
    slug = project.target_journal
    if profile is None and slug and profile_path(project, slug) is not None:
        print(f"the journal's profile {slug} does not validate, so the engine it may name is "
              "not read: building with pdfLaTeX (round 3 of step 9)", file=sys.stderr)  # fmt: skip
    return ((profile or {}).get("latex") or {}).get("engine", "pdflatex")


def _build_latex(project, report, args: argparse.Namespace) -> int:
    """`build` for a LaTeX manuscript: its PDF, and its supplement's, compiled in a copy in
    `build/latex/` and given as `build/manuscript.pdf` and `build/supplementary.pdf`, an
    unchecked one named so, as the Word build names its documents (step 9)."""
    from manuscript_guard.build.latex import LatexMissing, build_latex

    if getattr(args, "marked_up", False) or getattr(args, "annotated", False):
        print("manuscript-guard: --marked-up and --annotated make Word copies, and a LaTeX "
              "manuscript is built as a PDF", file=sys.stderr)  # fmt: skip
        return 2
    if not report.ok and not args.skip_checks:
        print(report.render(project.root))
        print(f"\n{len(report.failures)} failing; not building. Use --skip-checks to override.")
        return 1
    namespace, results, _literature, _ = load_namespace(project)
    try:
        compiled = build_latex(project, namespace, results, engine=_latex_engine(project))
    except LatexMissing as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    except BuildError as exc:
        print(f"manuscript-guard: the PDF is not built: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"manuscript-guard: the PDF is not built: {exc}", file=sys.stderr)
        return 2
    return _pdfs_built(project, report, args, compiled)


def _pdfs_built(project, report, args: argparse.Namespace, compiled) -> int:
    """The PDFs compiled given as `build/manuscript.pdf` and `build/supplementary.pdf`, an
    unchecked one named so, each citation or reference LaTeX left undefined listed, and any
    failing at `--submission` (steps 9 and 11)."""
    mark = "" if report.ok else ".UNCHECKED"
    names = ("manuscript", "supplementary")
    project.path("build").mkdir(parents=True, exist_ok=True)
    for name, document in zip(names, compiled, strict=False):
        target = project.path("build") / f"{name}{mark}.pdf"
        if name == "manuscript" and args.output is not None:
            target = Path(args.output)
        try:
            target.write_bytes(document.pdf.read_bytes())
        except OSError as exc:
            # A PDF open in a reader that locks it, on Windows (round 2 of step 9).
            print(f"manuscript-guard: {target} could not be written: {exc}", file=sys.stderr)
            return 2
        print(f"built {target}" + ("" if name == "manuscript" else
                                   " (supplementary material, its own document)"))  # fmt: skip
        for left in document.undefined:
            print(f"  LaTeX left the {left} undefined")
    if not report.ok:
        print(f"{len(report.failures)} check(s) were failing, so this is named UNCHECKED. "
              "Fix them and rebuild before sending it anywhere.")  # fmt: skip
    if args.submission and any(document.undefined for document in compiled):
        print("an undefined citation or reference fails at submission: the PDF prints `?` "
              "where it stands")  # fmt: skip
        return 1
    return 0


def _latex_from_markdown(project, args: argparse.Namespace):
    """The LaTeX folder and PDFs of a Markdown manuscript, as `latex_pack.LatexPack`, or the
    exit status where it could not be made, said (step 11)."""
    from manuscript_guard.build.latex import LatexMissing
    from manuscript_guard.build.latex_out import build_from_markdown

    namespace, results, _literature, _ = load_namespace(project)
    assembled, assemble_report = assemble(project, namespace, results)
    if not assemble_report.ok:
        print(assemble_report.render(project.root))
        return 1
    _print_assembly_warnings(assemble_report, project)
    # Citeproc formats offline, with the journal's style kept by `style` or the one given.
    style = _journal_style(project, argparse.Namespace(csl=args.csl, offline=True))
    try:
        packed = build_from_markdown(project, assembled, engine=_latex_engine(project), csl=style)
    except LatexMissing as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    except BuildError as exc:
        print(f"manuscript-guard: the LaTeX is not built: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"manuscript-guard: the LaTeX is not built: {exc}", file=sys.stderr)
        return 2
    # What writing it found and built it anyway: a journal template that prints no `\nocite`.
    _print_assembly_warnings(packed.report, project)
    return packed


def _build_markdown_latex(project, report, args: argparse.Namespace) -> int:
    """`build --latex` for a Markdown manuscript: the LaTeX source pandoc writes, checked
    against the Markdown, in one folder, and its PDFs (step 11)."""
    if getattr(args, "marked_up", False) or getattr(args, "annotated", False):
        print("manuscript-guard: --marked-up and --annotated make Word copies; build them "
              "without --latex", file=sys.stderr)  # fmt: skip
        return 2
    if not report.ok and not args.skip_checks:
        print(report.render(project.root))
        print(f"\n{len(report.failures)} failing; not building. Use --skip-checks to override.")
        return 1
    packed = _latex_from_markdown(project, args)
    if isinstance(packed, int):
        return packed
    print(f"the LaTeX source: {packed.folder}")
    # Each document with what LaTeX left undefined in it (round 1 of step 11).
    return _pdfs_built(project, report, args, list(packed.each))


def _without_stale_document(report, project, args: argparse.Namespace):
    """`report` less the `document-stale` of each document in `build/` that this Word build
    writes over, the one finding it clears by running: the paper, under its checked or
    UNCHECKED name, where `--output` sends it nowhere else; the supplement, where there is
    one; and the annotated copy, which an annotated build writes in their place. Every
    `document-stale` was set aside, so a stale `build/x.docx`, which no build rewrites, was
    passed without a word (round 1 of #452)."""
    from dataclasses import replace

    if getattr(args, "annotated", False):
        rewritten = {"manuscript.annotated.docx"}
    else:
        named = args.output is not None
        rewritten = set() if named else {"manuscript.docx", "manuscript.UNCHECKED.docx"}
        supplement = project.path("manuscript") / "supplementary"
        if supplement.is_dir() and any(path.is_file() for path in supplement.rglob("*")):
            rewritten.add("supplementary.docx")
    build = project.path("build").resolve()

    def rewrites(finding) -> bool:
        where = Path(finding.path).resolve() if finding.path else None
        return where is not None and where.parent == build and where.name in rewritten

    kept = tuple(f for f in report.findings if not (f.code == "document-stale" and rewrites(f)))
    return replace(report, findings=kept)


def _superseded_unchecked(project) -> None:
    """The UNCHECKED copy of an older source taken away once a checked build has written
    `manuscript.docx`: left, it stayed stale with no build that could clear it."""
    from manuscript_guard.build.document import SOURCE_STAMP

    unchecked = project.path("build") / "manuscript.UNCHECKED.docx"
    for path in (unchecked, unchecked.with_name(unchecked.name + SOURCE_STAMP)):
        if path.is_file():
            path.unlink()


def cmd_build(args: argparse.Namespace) -> int:
    """Produce the .docx. Gates run first unless the author insists otherwise.

    Building without checking is offered because an author mid-draft wants to see the
    document, not a list of unfinished bindings. It is a flag rather than the default,
    so that the version you send anyone has passed.
    """
    marked_up = getattr(args, "marked_up", False)
    if marked_up and getattr(args, "annotated", False):
        print("manuscript-guard: --marked-up and --annotated make different copies; ask for "
              "one at a time", file=sys.stderr)  # fmt: skip
        return 2
    marked_options = ("since", "since_supplement", "round", "highlight")
    if not marked_up and any(getattr(args, name, None) for name in marked_options):
        print("manuscript-guard: --since, --since-supplement, --round and --highlight go with "
              "--marked-up", file=sys.stderr)  # fmt: skip
        return 2
    report, project, stage, _deferred = _run_gates(
        args.path, submission=args.submission, stage=getattr(args, "stage", None)
    )
    if manuscript_format(project.path("manuscript")) == LATEX:
        return _build_latex(project, report, args)
    if getattr(args, "latex", False):
        done = _build_markdown_latex(project, report, args)
        if done == 0 and report.ok and _round_begun(project, stage):
            _round_pages(project)
        return done
    # A stale .docx is this build's to clear: counted, it refused the build that would
    # rewrite it, and `--skip-checks` wrote an UNCHECKED copy beside it, a second finding.
    report = _without_stale_document(report, project, args)
    if marked_up:
        refused = _refused_inputs([args.since, args.since_supplement])
        if refused is not None:
            print(f"manuscript-guard: no marked-up copy: {refused}", file=sys.stderr)
            return 1
        _cleared_marked_up(project)
    if not report.ok and not args.skip_checks:
        print(report.render(project.root))
        print(f"\n{len(report.failures)} failing; not building. Use --skip-checks to override.")
        return 1

    namespace, results, _literature, _ = load_namespace(project)
    assembled, assemble_report = assemble(project, namespace, results)
    if not assemble_report.ok:
        print(assemble_report.render(project.root))
        return 1
    _print_assembly_warnings(assemble_report, project)

    if getattr(args, "annotated", False):
        # Wrapped like the ordinary build. Without this a pandoc failure - Zotero down
        # being the common one - came out of the annotated path as a Python traceback
        # instead of the message that names `--offline`.
        try:
            return _build_annotated(project, namespace, results, assembled, args)
        except BuildError as exc:
            _said_build_error(exc, args.offline)
            return 2

    mode = OFFLINE if args.offline else LIVE
    # An unchecked build gets a name that says so. Left as `manuscript.docx` it is the file
    # a co-author opens and a journal receives, and reverting the source afterwards makes
    # `check` pass while the stale document still holds the wrong number — the check and the
    # artefact disagreeing, silently, with nothing on disk recording which one was skipped.
    output = args.output
    if output is None and not report.ok:
        output = project.path("build") / "manuscript.UNCHECKED.docx"

    style = _journal_style(project, args)
    try:
        result = build_document(project, assembled, mode=mode, csl=style, output=output)
    except MisreadError as exc:
        # A refusal, like a failing gate, not a build that could not run.
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 1
    except BuildError as exc:
        _said_build_error(exc, args.offline)
        return 2

    print(f"built {result.output} ({result.mode})")
    if not report.ok:
        # With `--output` the name is the author's, and saying it is UNCHECKED was untrue.
        called = "this is named UNCHECKED" if args.output is None else "it is unchecked"
        print(
            f"{len(report.failures)} check(s) were failing, so {called}. "
            f"Fix them and rebuild before sending it anywhere."
        )
    elif args.output is None:
        _superseded_unchecked(project)
    if result.report.findings:
        print(result.report.render(project.root))
    fields = result.report.counts.get("zotero_fields")
    if fields:
        print(f"{fields} live Zotero citation field{'' if fields == 1 else 's'}")

    try:
        supplement = _build_supplement(project, assembled, mode=mode, csl=style)
    except MisreadError as exc:
        print(f"manuscript-guard: the supplement is not built: {exc}", file=sys.stderr)
        return 1
    if supplement is not None:
        print(f"built {supplement} (supplementary material, its own document)")
    if mode == OFFLINE:
        _said_offline_citations(project, result, supplement)
    # Built, and said, but not to be sent: the journal's review is blind and the document
    # names an author. The supplement's findings were printed as it was built.
    from manuscript_guard.build.blinding import CODE, check_blinded

    # A document the blind check could not read is no more to be sent than one it read a
    # name in, and the build exited 0 for its own (`docx-unreadable`).
    named = any(f.code in (CODE, "docx-unreadable") for f in result.report.failures)
    if supplement is not None:
        named = named or not check_blinded(project, supplement).ok
    # Nor one that holds text its reader does not see; the supplement's findings were
    # printed as it was built.
    from manuscript_guard.build.hidden_text import check_hidden_text, hides

    hidden = hides(result.report) or (
        supplement is not None and hides(check_hidden_text(supplement))
    )
    if getattr(args, "marked_up", False):
        from manuscript_guard.markedup import MarkedUpError

        form = "highlighted" if args.highlight else "tracked"
        try:
            made, notes = _marked_up(
                project, result.output, supplement, since=args.since,
                round_number=args.round, form=form, since_supplement=args.since_supplement,
            )  # fmt: skip
        except MarkedUpError as exc:
            message = str(exc)
            if not message.startswith("no marked-up copy"):
                message = f"no marked-up copy: {message}"
            print(f"manuscript-guard: {message}", file=sys.stderr)
            return 1
        for note in notes:
            print(f"  {note}")
        for _old, marked in made:
            blind = check_blinded(project, marked)
            if not blind.ok:
                print(blind.render(project.root))
                named = True
            unseen = check_hidden_text(marked)
            if hides(unseen):
                print(unseen.render(project.root))
                hidden = True
    if hidden:
        print("The document holds text its reader does not see, or words to a model where "
              "its reader does not look: do not send it.")  # fmt: skip
    if named:
        print("The document names an author, or could not be read for their names, and the "
              "journal's review is blind: do not send it.")  # fmt: skip
    # The pages of a checked draft that may be sent: an unchecked one's may ask about a number
    # the next check fails on.
    if report.ok and not (named or hidden) and _round_begun(project, stage):
        _round_pages(project)
    return 1 if named or hidden else 0


def _said_build_error(exc: BuildError, offline: bool) -> None:
    """A build that could not run, said. A live build Zotero could not have made says its
    own reason (`ZoteroNotReady`); any other names `--offline` in case Zotero was the cause."""
    print(f"manuscript-guard: {exc}", file=sys.stderr)
    if not offline and not isinstance(exc, ZoteroNotReady):
        print(
            "  If Zotero is not running, `--offline` formats citations from "
            "references.bib instead.",
            file=sys.stderr,
        )


def _said_offline_citations(project, result, supplement: Path | None) -> None:
    """What an offline build's citations are, and whether a live build would work now.

    The document built `--offline` holds its citations as text, and nothing said so: the
    author found out in Word, where the Zotero plugin had nothing to refresh. Said only of a
    document that cites something; Zotero is asked, read-only, what a live build would meet
    (`zotero.readiness`)."""
    from manuscript_guard.build.document import outside_code, zotero_not_ready
    from manuscript_guard.zotero import BUSY, client, find_citations

    keys = set(result.citations)
    if supplement is not None:
        source = project.path("build") / f"{supplement.stem}.md"
        with contextlib.suppress(OSError):
            # The text after the header: `outside_code` blanks the build's header with the
            # rest of the metadata, so its `nocite` is no citation (round 1 of #852).
            text = outside_code(source.read_text(encoding="utf-8"))
            keys |= {use.citekey for use in find_citations(text, source)}
    if not keys:
        return
    print("  The citations are formatted text from literature/references.bib, not Zotero "
          "fields: Word's Zotero plugin cannot refresh, restyle or add to them.")  # fmt: skip
    found = client.readiness(tuple(sorted(keys)))
    if found.ready:
        print("  A live build would work now: Zotero and Better BibTeX answer and hold every "
              "cited key. Build without --offline for Zotero fields.")  # fmt: skip
        return
    if found.state == BUSY:
        print("  Whether a live build would work now is not known: Zotero is running and "
              "Better BibTeX did not answer in time. Build without --offline to try.")  # fmt: skip
        return
    why, what = zotero_not_ready(found)
    print(f"  A live build would not work now: {why}. For Zotero fields, {what}, then build "
          "without --offline.")  # fmt: skip


def _build_supplement(project, assembled, *, mode: str, csl: Path | None) -> Path | None:
    """The supplement, as its own document. `None` when the project has none.

    Built alongside the paper rather than on request, because a supplement that has to be
    asked for is one that arrives at the journal a version behind the manuscript it belongs
    to. A failure here is reported and does not fail the build: the paper is what the author
    was making. A refusal does (`MisreadError`, raised): pandoc reads the supplement
    otherwise than the gates did, and the one from the last build is removed with it.
    """
    from manuscript_guard.gates.numbers import is_supplementary

    manuscript_dir = project.path("manuscript")
    if not any(is_supplementary(manuscript_dir, a.path) for a in assembled):
        return None
    try:
        built = build_document(project, assembled, mode=mode, csl=csl, supplementary=True)
    except MisreadError:
        raise
    except BuildError as exc:
        print(f"manuscript-guard: the supplement did not build: {exc}", file=sys.stderr)
        return None
    if built.report.findings:
        print(built.report.render(project.root))
    return built.output


def cmd_submit(args: argparse.Namespace) -> int:
    """Assemble everything a journal asks for, once the submission check passes."""
    from manuscript_guard.build import SubmissionError, assemble_pack

    report, project, _stage, _deferred = _run_gates(args.path, submission=True)
    from manuscript_guard.gates.revision import rounds

    # A marked-up copy given as the document is refused by name before the copies are
    # cleared: in build/marked-up/, it would be taken away first and reported missing.
    if args.document is not None and _refused_marked_up(args.document, "packed as the manuscript"):
        return 1
    if rounds(project):
        # Before anything can stop the pack, as `build` does: a copy left by an earlier run
        # is of an older source (round 3 of #396).
        _cleared_marked_up(project)
    if not report.ok and not args.skip_checks:
        print(report.render(project.root))
        print(
            f"\n{len(report.failures)} failing. A submission pack is the version you send "
            f"anywhere, so it is not assembled while anything is outstanding.\n"
            f"Use --skip-checks only to see what the pack would contain."
        )
        return 1

    from manuscript_guard.text.reader import LATEX, manuscript_format

    if manuscript_format(project.path("manuscript")) == LATEX or getattr(args, "latex", False):
        return _submit_latex(project, report, args)
    namespace, results, _literature, _ = load_namespace(project)
    assembled, assemble_report = assemble(project, namespace, results)
    if not assemble_report.ok:
        print(assemble_report.render(project.root))
        return 1
    _print_assembly_warnings(assemble_report, project)

    document = args.document
    if document is None:
        mode = OFFLINE if args.offline else LIVE
        style = _journal_style(project, args)
        try:
            built = build_document(project, assembled, mode=mode, csl=style)
        except MisreadError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 1
        except BuildError as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        # `build` prints this report and `submit` used to drop it, so `submit` verified
        # strictly less than an ordinary build. The finding it discarded was
        # `no-live-citations` — the case where the Zotero filter failed quietly and every
        # citation in the pack is dead text that vanishes when someone hits Refresh in Word.
        # That is the least acceptable place to be the quieter command.
        if built.report.findings:
            print(built.report.render(project.root))
        if not built.report.ok:
            print("\nThe document did not build cleanly. The pack is not assembled.")
            return 1
        document = built.output
        # Built here as well as in `build`, so the supplement in the pack is the one that
        # belongs to this manuscript. Taking whatever `supplementary.docx` happened to be
        # lying in build/ is how a supplement arrives at a journal a version behind the
        # paper it is supplementing.
        try:
            _build_supplement(project, assembled, mode=mode, csl=style)
        except MisreadError as exc:
            print(f"manuscript-guard: the supplement is not built: {exc}", file=sys.stderr)
            print("\nThe pack is not assembled.")
            return 1

    # A build refused as a misread removes its document and its supplement, and a pack was
    # then assembled without either, and reported as made.
    from manuscript_guard.build.submission import supplement_for
    from manuscript_guard.gates.numbers import is_supplementary

    supplement = supplement_for(project, document)
    wants_supplement = any(
        is_supplementary(project.path("manuscript"), p)
        for p in source_files(project.path("manuscript"))
    )
    for needed in [document, *([supplement] if wants_supplement else [])]:
        if not needed.is_file():
            print(f"manuscript-guard: {needed} does not exist; build it first", file=sys.stderr)
            return 2
    # The document packed may be a copy a co-author edited in Word, which is where the
    # author fields come from; the build checked only the one it made.
    from manuscript_guard.build.blinding import check_blinded

    # At a revision, the copy that shows what changed since the round's document, which
    # journals ask for beside the manuscript itself.
    marked: list[tuple[Path, str]] = []
    marked_notes: list[str] = []
    if rounds(project):
        from manuscript_guard.markedup import MarkedUpError

        form = "highlighted" if args.highlight else "tracked"
        try:
            made, marked_notes = _marked_up(
                project, document, supplement if wants_supplement else None,
                since=None, round_number=None, form=form, by_option=False,
            )  # fmt: skip
        except MarkedUpError as exc:
            marked_notes = [f"no marked-up copy is packed: {exc}"]
            made = []
        suffix = "-highlighted" if form == "highlighted" else "-marked-up"
        marked = [(path, f"{path.name.split('.')[0]}{suffix}.docx") for _old, path in made]

    packed = [document] if args.document is not None else []
    packed += [supplement] if wants_supplement else []
    packed += [path for path, _name in marked]
    blind = merge_all([check_blinded(project, path) for path in packed])
    if not blind.ok:
        print(blind.render(project.root))
        print("\nThe document names an author, or could not be read to tell, and the "
              "journal's review is blind. The pack is not assembled.")  # fmt: skip
        return 1
    # Each document packed, as the one built was: a co-author's copy can hold what the
    # build did not write. The supplement built here was checked as it was built.
    from manuscript_guard.build.hidden_text import check_hidden_text, hides

    unseen = merge_all([check_hidden_text(path) for path in packed])
    if hides(unseen):
        print(unseen.render(project.root))
        print("\nA document holds text its reader does not see, or words to a model where "
              "its reader does not look. The pack is not assembled.")  # fmt: skip
        return 1

    try:
        coauthors = _coauthor_verification(project)
        pack = assemble_pack(project, document, checked=report.ok, extra=marked,
                             coauthor_verification=coauthors.text)  # fmt: skip
    except SubmissionError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    return _packed(project, report, pack, marked_notes, coauthors)


def _submit_latex(project, report, args: argparse.Namespace) -> int:
    """`submit` for a LaTeX manuscript, or `submit --latex` for a Markdown one: the source as
    one folder, `latex/`, compiled alone, and that compile's PDFs as the documents (steps 10
    and 11)."""
    from manuscript_guard.build import SubmissionError, assemble_pack
    from manuscript_guard.build.blinding import check_blinded_latex
    from manuscript_guard.build.latex import LatexMissing
    from manuscript_guard.build.latex_pack import pack_latex
    from manuscript_guard.gates.revision import rounds

    if args.document is not None:
        print("manuscript-guard: --document packs a Word document a co-author edited, and a "
              "LaTeX manuscript is packed from its source", file=sys.stderr)  # fmt: skip
        return 2
    from manuscript_guard.text.reader import LATEX, manuscript_format

    if manuscript_format(project.path("manuscript")) != LATEX:
        packed = _latex_from_markdown(project, args)
        if isinstance(packed, int):
            return packed
    else:
        namespace, results, _literature, _ = load_namespace(project)
        try:
            packed = pack_latex(project, namespace, results, engine=_latex_engine(project))
        except LatexMissing as exc:
            print(f"manuscript-guard: {exc}", file=sys.stderr)
            return 2
        except BuildError as exc:
            print(f"manuscript-guard: the pack is not assembled: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"manuscript-guard: the pack is not assembled: {exc}", file=sys.stderr)
            return 2
    if packed.undefined:
        for left in packed.undefined:
            print(f"LaTeX left the {left} undefined")
        print("\nAn undefined citation or reference fails at submission: the PDF prints `?` "
              "where it stands. The pack is not assembled.")  # fmt: skip
        return 1
    blind = check_blinded_latex(project, list(packed.files))
    if not blind.ok:
        print(blind.render(project.root))
        print("\nThe source names an author, and the journal's review is blind. The pack is "
              "not assembled.")  # fmt: skip
        return 1
    notes = []
    if rounds(project):
        notes.append("no marked-up copy is packed: `build --marked-up` makes Word copies, "
                     "and the LaTeX source is packed without one")  # fmt: skip
    try:
        coauthors = _coauthor_verification(project)
        pack = assemble_pack(project, packed.documents[0], checked=report.ok,
                             extra=[(path, f"latex/{path.name}") for path in packed.files],
                             supplements=packed.documents[1:],
                             coauthor_verification=coauthors.text)  # fmt: skip
    except SubmissionError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    return _packed(project, report, pack, notes, coauthors)


@dataclass(frozen=True)
class _Coauthors:
    """What `submit` packs and says of the co-authors' checking: the publisher's copy of the
    recap, where the project has a record; a warning for each flag still open; and why no copy
    is packed, where one is not."""

    text: str | None = None
    flags: Report = field(default_factory=Report)
    notes: tuple[str, ...] = ()


def _coauthor_verification(project) -> _Coauthors:
    """The publisher's recap for the pack, and `coauthor-flag-open` for each current `wrong`
    or `code` that is still the latest answer of the person who gave it. Said, and never
    refused: whether to send with a co-author's flag open is the corresponding author's call
    (decision 7 (a)). The warnings need the record and the items only, so they are said where
    the copy cannot be made, the register unreadable, say (round 2 of #465)."""
    import csv
    import io

    from manuscript_guard.checking.items import ItemsError
    from manuscript_guard.checking.recap import RecapError, earlier_for, flags_of, make
    from manuscript_guard.checking.store import decisions_path
    from manuscript_guard.text.reader import LATEX, manuscript_format

    if not decisions_path(project.root).is_file():
        return _Coauthors()
    if manuscript_format(project.path("manuscript")) == LATEX:
        return _Coauthors(notes=("no coauthor-verification.md is packed: `checker` reads a "
                                 "Markdown manuscript only",))  # fmt: skip
    said = io.StringIO()
    try:
        # What it prints of the items it leaves out is for `checker`; what it could not read
        # is said below, since the table is the poorer for it.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
            items = _checking_items(project, None)
    except ItemsError as exc:
        return _Coauthors(notes=(f"no coauthor-verification.md is packed: {exc}",))
    unread = tuple(f"coauthor-verification.md: {line}" for line in said.getvalue().splitlines())
    try:
        text = make(project, items, earlier=earlier_for(project), publisher=True).text
    except RecapError as exc:
        text, unread = None, (*unread, f"no coauthor-verification.md is packed: {exc}")
    try:
        open_ = flags_of(project.root, items)
    except (OSError, UnicodeDecodeError, csv.Error):
        # The record itself cannot be read: the note above says so.
        open_ = ()
    flags = tuple(
        Finding(
            gate="BUILD", code="coauthor-flag-open", severity=WARN,
            message=f"{flag.by} answered {flag.status!r} on {flag.title or flag.id}, and has "
            f"given no later answer on it, nor has it changed since: {flag.note or 'no note'}",
            path=decisions_path(project.root),
            hint="any later answer of theirs on it, or an edit to the item, closes it: change "
            "what they asked for, or ask them again (`checker build`); `checker recap` lists "
            "each with its sentence or its steps",
        )
        for flag in open_
    )  # fmt: skip
    return _Coauthors(text, Report(flags), unread)


def _packed(project, report, pack, notes: list[str], coauthors: _Coauthors | None = None) -> int:
    """What `submit` says of the pack it assembled."""
    print(f"submission pack: {pack.directory}")
    if not report.ok:
        print(f"  assembled with --skip-checks; {pack.manifest.name} records that.")
    for path in pack.files:
        print(f"  {path.relative_to(pack.directory)}")
    print(f"  {pack.manifest.name}")
    for note in (*pack.notes, *notes):
        print(f"  {note}")
    # Said, and not refused: whether to send without an approval is the corresponding
    # author's call, and an approval given by e-mail is still one.
    from manuscript_guard.approvals import check_approvals

    approvals = check_approvals(project)
    if approvals.findings:
        print()
        print(approvals.render(project.root))
    coauthors = coauthors or _Coauthors()
    for note in coauthors.notes:
        print(f"  {note}")
    if coauthors.flags.findings:
        # As the approvals are: said, not refused (decision 7 (a) of Task 1).
        print()
        print(coauthors.flags.render(project.root))
    print("\nStill to write by hand: the covering letter. No file in the project holds it.")
    _declare_in_letter(project)
    return 0


def _declare_in_letter(project) -> None:
    """The earlier outputs the covering letter has to declare: G8 sees whether the manuscript
    cites them, and no file holds the letter."""
    from manuscript_guard.literature.related import load_related

    try:
        related, _ = load_related(project)
    except ContractError:
        return
    overlapping = [o for o in related.outputs if o.overlaps] if related else []
    if overlapping:
        print("Declare in it the earlier outputs this paper overlaps with (ICMJE):")
        for output in overlapping:
            print(f"  {output.kind}: {output.citekey or output.title}")


def _journal_style(project, args: argparse.Namespace) -> Path | None:
    """The style an offline build formats with: `--csl` where it is given, or else the target
    journal's, where `manuscript-guard style` keeps it unchanged. None for pandoc's default.
    A live build formats in Zotero, with the style the profile names."""
    if args.csl is not None or not getattr(args, "offline", False):
        return args.csl
    from manuscript_guard.gates.journal import _profile
    from manuscript_guard.journal_style import profile_style, read_record, stored, style_name

    document = _profile(project)
    named = profile_style(document) if document is not None else ""
    found = stored(project, named) if named else None
    if named and found is None:
        # One never fetched is not one changed since (round 1 of #322: both were said to be).
        name = style_name(named)
        kept = bool(name) and read_record(project, name) is not None
        said = "is not kept as it was fetched" if kept else "is not kept"
        print(
            f"the journal's citation style {named} {said}, so citations are in pandoc's "
            "default style; `manuscript-guard check` says why"
        )
    return None if found is None else found.path


def _checking_items(project, named: Path | None, *, build: bool = False,
                    told: list[str] | None = None):
    """What this project offers a co-author: what the toolkit finds, plus what the project adds.

    The toolkit finds the values quoted from the literature, the sentences that cite something,
    the references and the authors. A number transcribed from a table in a source document is not
    among them and cannot be — only the project knows where that one came from — so a project
    that traces its own writes `checks/items.json`, and those go in front.

    With `told`, what would be printed is added to it instead, for `next`, whose `--json` is
    the whole of what it prints and which says it among its notes.
    """
    from manuscript_guard.checking.items import SCHEMA, ItemsError, items_file, items_from
    from manuscript_guard.checking.produce import RESERVED_GROUPS, merge, produce_with_notes
    from manuscript_guard.contracts._schema import read_structured

    # The project's file is read raw and checked once, with the toolkit's, after the merge.
    # Reading it through `load_items` instead returned items carrying the `digest` it adds, and
    # the schema forbids a property it does not know: every project that had an items file of
    # its own — the only ones that had anything to merge — was refused, item by item.
    contributed = None
    source = items_file(project.root, named)
    if source.is_file():
        try:
            contributed = read_structured(source) or {}
        except Exception as exc:  # noqa: BLE001 — any unreadable file is one message
            raise ItemsError(f"{source} cannot be read: {exc}") from exc
        if not isinstance(contributed, dict):
            items_from(contributed, source)
        if contributed.get("schema") != SCHEMA:
            # Checked here because the merged document carries the toolkit's own schema key, so
            # a wrong one in the project's file would otherwise pass unremarked.
            raise ItemsError(
                f"{source}: schema is {contributed.get('schema')!r}, and this reads {SCHEMA!r}"
            )
        # And checked against the schema **before** the merge. The merge reads each item's `id`
        # and `group`, so an item written without one — the ordinary authoring mistake this
        # schema exists to report — raised a `KeyError` from inside the merge instead.
        items_from(contributed, source)
    elif named is not None:
        # A file named on the command line and not there is a mistake worth saying, where the
        # default being absent only means this project contributes nothing of its own.
        raise ItemsError(f"{named} does not exist")

    reserved = sorted({str(group.get("id")) for group in (contributed or {}).get("groups") or ()
                       if str(group.get("id")) in RESERVED_GROUPS})  # fmt: skip
    if reserved and build:
        # Taken whole, it would send the project's items under the toolkit's question, and
        # the toolkit's would not be sent. Refused where a page is made; read as before by
        # `import` and `status`, so that answers already given come in and are counted.
        raise ItemsError(
            f"{source} declares the group {reserved[0]!r}, whose id is now the toolkit's: its "
            "items are each Methods text beside the code G9 holds it to. Rename the project's "
            "group, and the `group` of each of its items, to another id (`methods-own`, say), "
            "and build again. The items keep their ids, so the answers recorded on them are "
            "still theirs; the digest holds the group, so they are asked again, notes kept."
        )
    produced, unread, notes, unavailable = produce_with_notes(project)
    if reserved:
        mine = [item for item in produced["items"] if item["group"] in reserved]
        produced = {**produced, "items": [i for i in produced["items"] if i not in mine]}
        unavailable = {}
        if mine:
            line = (f"{', '.join(reserved)}: the toolkit's {len(mine)} item(s) are left out, "
                    f"because {source.name} declares that group itself; rename it there to "
                    "send them (`checker build` says how).")  # fmt: skip
            if told is None:
                print(line)
            else:
                told.append(line)
    for said in notes if build else ():
        # A Methods claim left out of the round, or code shown from a script that changed
        # since its run: said where the page is built, which is where it can still be fixed.
        print(said)
    for said in unread:
        # A ledger the contract cannot read takes every value in it out of the round. Printed
        # rather than left to be noticed as a page that is suspiciously short.
        line = f"not read, so nothing from it is in this round — {said}"
        if told is None:
            print(line, file=sys.stderr)
        else:
            told.append(line)
    document, skipped = merge(produced, contributed)
    for group, count in sorted(skipped.items()):
        line = (f"{group}: {count} item(s) the toolkit found are left out, because this project "
                f"supplies that group itself in {source.name}.")  # fmt: skip
        if told is None:
            print(line)
        else:
            told.append(line)
    if not document["items"]:
        # Reachable on a project that has not got far enough to have anything to check, where
        # the schema's "items: [] should be non-empty" names a file that does not exist and a
        # rule the author never wrote. Say what was looked at instead.
        raise ItemsError(
            "there is nothing to check yet. A co-author is sent the values quoted from the "
            "literature (literature/ledger.yaml and attested.yaml), the sentences that cite "
            "something, the Methods beside the code their {{method.<step>}} anchors name, the "
            "references (literature/references.bib) and the authors (authors.yaml), and none "
            "of those holds anything. A project that traces numbers of "
            f"its own adds them in {source}: see contracts/schemas/checking.schema.json."
        )
    from dataclasses import replace

    return replace(items_from(document, source), unavailable=unavailable)


def _checker_people(project, args) -> list[tuple[str, str, str]] | str:
    """Whom `build` writes a page for, each as (the name their answers are recorded under, the
    name the page shows, the ORCID iD), or why it cannot say. The two names are one: kept apart
    in the tuple for a page whose greeting and record would differ."""
    from manuscript_guard.approvals import (
        AmbiguousAuthor,
        NoSuchAuthor,
        authors_of,
        find_author,
        name_of,
    )
    from manuscript_guard.checking.people import (
        Namesakes,
        SharedOrcid,
        fold,
        namesakes,
        namesakes_message,
        refuse_shared_orcids,
        resolve,
    )

    if args.every and args.name:
        return "give --for or --all, not both"
    if not args.every and args.leave_out:
        return "--except is for --all"
    if not args.every and not args.name.strip():
        return ("say who the file is for, with --for \"<name>\", or write one for every "
                "author with --all: a decision is recorded under their name")  # fmt: skip
    try:
        refuse_shared_orcids(project)
        # An ORCID iD given to --for is looked up as one; a name is not an iD.
        given = args.name.strip()
        as_orcid = given if re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", given) else ""
        found = None if args.every else resolve(project, args.name, as_orcid)
    except (AmbiguousAuthor, Namesakes, SharedOrcid) as exc:
        return str(exc)
    if found is not None:
        if found.author is None:
            print(f"{args.name.strip()} is not an author in authors.yaml: the page is built for "
                  "them all the same, and their answers will say so.")  # fmt: skip
            return [(args.name.strip(), args.name.strip(), "")]
        orcid = str(found.author.get("orcid") or "").strip()
        return [(found.by, found.by, orcid)]
    left_out = []
    for said in args.leave_out:
        try:
            left_out.append(find_author(project, said))
        except NoSuchAuthor as exc:
            return f"--except: {exc}"
    shared = namesakes(project)
    for group in shared.values():
        print(f"left out: {namesakes_message(name_of(group[0]))}.")
    people = [(name_of(a), name_of(a), str(a.get("orcid") or "").strip())
              for a in authors_of(project)
              if not any(a is other for other in left_out) and fold(name_of(a)) not in shared]
    if not people:
        if shared and not left_out:
            return namesakes_message(name_of(next(iter(shared.values()))[0]))
        return ("--all writes a page for each author in authors.yaml, and that leaves nobody"
                if left_out or shared else "--all writes a page for each author in "
                "authors.yaml, and it lists none")  # fmt: skip
    return people


def _page_name(name: str, others: list[str]) -> str:
    """The file name of a person's page, the same in every run. Two names that fold to one,
    "José García" and "Jose Garcia", each take a few characters of the digest of the name as
    written: numbered by their order, the second page took the first's file name in a run
    that built the second alone."""
    import hashlib
    import unicodedata

    from manuscript_guard.checking.bundle import slug
    from manuscript_guard.checking.people import fold

    named = slug(name)
    if not any(slug(other) == named and fold(other) != fold(name) for other in others):
        return named
    exact = unicodedata.normalize("NFC", " ".join(name.split()))
    return f"{named}-{hashlib.sha256(exact.encode('utf-8')).hexdigest()[:6]}"


def _register_place(project, out: Path) -> str:
    """How the register names a page's file: relative to the project where it is inside it,
    and as an absolute path where it is not."""
    try:
        return out.resolve().relative_to(project.root.resolve()).as_posix()
    except ValueError:
        return str(out.resolve())


def _same_file(project, recorded: str, out: Path) -> bool:
    """Whether the register's name for a file is `out`, as the file system compares names: on
    Windows without case, and, for a file that is there, as the file system itself says (a
    volume on macOS ignores case too)."""
    import os

    path = Path(recorded)
    path = path if path.is_absolute() else project.root / path
    if os.path.normcase(str(path.resolve())) == os.path.normcase(str(out.resolve())):
        return True
    try:
        return path.exists() and out.exists() and os.path.samefile(path, out)
    except OSError:
        return False


def _registered_to_another(project, out: Path, person: str) -> str | None:
    """Whom the register says the file `out` was last built for, where it is not `person`."""
    import csv

    from manuscript_guard.checking.people import fold
    from manuscript_guard.checking.register import register_path

    path = register_path(project.root)
    if not path.is_file():
        return None
    with path.open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle)
                if row.get("file") and _same_file(project, str(row["file"]), out)]  # fmt: skip
    if rows and fold(str(rows[-1].get("person") or "")) != fold(person):
        return str(rows[-1].get("person") or "")
    return None


def _round_begun(project, stage: str) -> bool:
    """Whether the co-authors' checker pages go with the paper now: from internal review on,
    or at any stage once the project holds a `checks/` folder."""
    return (stage_index(stage) >= stage_index(INTERNAL_REVIEW)
            or (project.root / "checks").is_dir())  # fmt: skip


def _round_pages(project) -> None:
    """Write each author's checker page where the one there is not the one this manuscript
    would make, as `checker build --all` writes them, and say so: from `build` and from
    `set stage`, so that a draft does not go round the co-authors without its pages, or with
    pages older than it is (#804).

    Never the reason a build or a `set` fails: what keeps a page from being written is said,
    whatever it is, the document or the setting being done (an error the tool did not expect
    is raised under MANUSCRIPT_GUARD_DEBUG, as everywhere). None is written, and nothing said,
    in CI, where the register of the pages built is not kept, nor for a LaTeX manuscript, which
    the checker does not read yet.
    """
    import os

    from manuscript_guard.checking import ItemsError
    from manuscript_guard.diagnostics import crashes

    # Whatever a runner sets it to: GitHub's is `true`, Woodpecker's its own name.
    in_ci = os.environ.get("CI", "").strip().lower() not in ("", "0", "false", "no", "off")
    if in_ci or manuscript_format(project.path("manuscript")) == LATEX:
        return
    asked = argparse.Namespace(name="", every=True, leave_out=[], to="", title=None, output=None)
    try:
        items = _checking_items(project, None, build=True)
        _checker_build(project, items, asked, changed_only=True)
    except UnicodeDecodeError as exc:
        print(f"manuscript-guard: no co-author's checker page is written: {_unread(project, exc)}",
              file=sys.stderr)  # fmt: skip
    except (ItemsError, ContractError, OSError) as exc:
        print(f"manuscript-guard: no co-author's checker page is written: {exc}",
              file=sys.stderr)  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - the document is built, and the stage is set
        if crashes.debugging():
            raise
        crashes.record(exc, kind=crashes.COMMAND, name="the co-authors' checker pages")
        print(f"manuscript-guard: the co-authors' checker pages could not be written "
              f"({type(exc).__name__}: {exc}); `manuscript-guard checker build --all` says more",
              file=sys.stderr)  # fmt: skip


def _unread(project, exc: UnicodeDecodeError) -> str:
    """Which record of the round is not UTF-8, as a spreadsheet saves one."""
    from manuscript_guard.checking.register import register_path
    from manuscript_guard.checking.store import DECISIONS

    for path in (project.root / DECISIONS, register_path(project.root)):
        try:
            path.read_text(encoding="utf-8")
        except OSError:
            continue
        except UnicodeDecodeError:
            return (f"{path} is not UTF-8 text: a spreadsheet may have saved it; restore it from "
                    "version control, or save it as UTF-8")  # fmt: skip
    return str(exc)


def _page_kept(project, out: Path, person: str):
    """The page at `out`, where the register says it was built for `person`: one whose row is
    gone, or made elsewhere, is as none, since its answers would name no page here."""
    from manuscript_guard.checking.bundle import standing_page
    from manuscript_guard.checking.people import fold
    from manuscript_guard.checking.register import read_register

    found = standing_page(out)
    row = read_register(project.root).get(found.bundle) if found is not None else None
    return found if row is not None and fold(row.person) == fold(person) else None


def _checker_build(project, items, args, *, changed_only: bool = False) -> int:
    """Write the pages `checker build` is asked for; with `changed_only`, only each whose page
    on disk is not the one this manuscript would make, with the title and the address the
    author gave that one."""
    from manuscript_guard.approvals import authors_of, name_of
    from manuscript_guard.checking import status
    from manuscript_guard.checking.pages import SourcePages
    from manuscript_guard.checking.register import REGISTER

    people = _checker_people(project, args)
    if isinstance(people, str):
        print(f"manuscript-guard: {people}", file=sys.stderr)
        return 2
    title = args.title or str(project.paper.get("short_title") or project.paper.get("title") or "")
    # Back to the corresponding author unless told otherwise: the one who sent the page.
    to = args.to or " or ".join(name_of(a) for a in authors_of(project) if a.get("corresponding"))
    folder = (args.output or project.root / "checks") if args.every else None
    names = [name_of(a) for a in authors_of(project)] + [shown for _, shown, _ in people]
    targets = []
    for key, name, orcid in people:
        named = _page_name(name, names)
        out = (folder / f"check-{named}.html" if folder is not None
               else args.output or project.root / "checks" / f"check-{named}.html")  # fmt: skip
        targets.append((key, name, orcid, out))
    # Every file is held to the register before any is written: a page that is another
    # person's, found half way through `--all`, left the round half built.
    for target in list(targets):
        key, _name, _orcid, out = target
        other = _registered_to_another(project, out, key)
        if other is not None and changed_only:
            # One page in the way keeps back that one: the rest are the paper's.
            targets.remove(target)
            print(f"manuscript-guard: {_register_place(project, out)} is the page built for "
                  f"{other} ({REGISTER}), so the one for {key} is not written; `checker build "
                  f"--for` with -o <another file> writes it.", file=sys.stderr)  # fmt: skip
        elif other is not None:
            for *_, target in targets:  # what a failed run left beside them goes too
                target.with_name(target.name + ".part").unlink(missing_ok=True)
            print(f"manuscript-guard: {_register_place(project, out)} is the page built for "
                  f"{other} ({REGISTER}); it is not replaced with {key}'s, and no page is "
                  f"written. Name another file or folder with -o.", file=sys.stderr)  # fmt: skip
            return 2
    standing = status(project.root, items)
    asked = items.outstanding
    answered = sum(1 for item in asked if standing.answered.get(str(item["id"])))
    as_it_was = unwritten = 0
    sources = SourcePages(project, say=print)
    for key, name, orcid, out in targets:
        kept = _page_kept(project, out, key) if changed_only else None
        given = {name: value for name, value in (("title", args.title), ("to", args.to)) if value}
        if kept is not None:
            given = {name: value for name, value in (("title", kept.title), ("to", kept.to))
                     if value is not None}  # fmt: skip
        written = _write_page(project, items, out, person=key, shown=name, orcid=orcid,
                              title=given.get("title", title), to=given.get("to", to),
                              chosen=tuple(given), replaces=out if kept else None,
                              sources=sources)  # fmt: skip
        if written is None and changed_only:  # said, and the others are the paper's
            unwritten += 1
            continue
        if written is None:
            return 2
        if written == 0:
            as_it_was += 1
            continue
        print(f"wrote {out} ({written // 1024} kB)")
        # From the record as well as from the items file. "0 already checked by someone" was
        # printed after a whole round had come back and been imported, because this counted
        # only the `already` field a project may write. Then "10 item(s) to check, 10 already
        # checked" counted the same items twice: what the page asks, and who has answered
        # those. So the second number is a part of the first, and the items the page shows as
        # done already are counted apart.
        print(
            f"{len(asked)} item(s) for {name} to check, {answered} of them already "
            f"answered by someone else."
        )
    if len(targets) == unwritten:
        return 0
    if as_it_was + unwritten == len(targets):
        others = "the other co-authors'" if unwritten else "the co-authors'"
        print(f"{others} checker pages are as they were ({as_it_was} in "
              f"{targets[0][3].parent})")  # fmt: skip
        return 0
    if as_it_was:
        print(f"{as_it_was} other page{' is' if as_it_was == 1 else 's are'} as before.")
    if standing.already:
        print(f"{standing.already} more on the page are marked as checked before this round.")
    # Said where the pages are made, which is where a copy can still be stored before they go.
    from manuscript_guard.checking.produce import unstored_lines

    for line in unstored_lines(items):
        print(line)
    for line in _pages_of_works(project, sources, [out for *_, out in targets]):
        print(line)
    print(f"Each page is recorded in {REGISTER}, with the digest of its token.")
    print(
        "Send each person their one file. It opens by double-clicking, needs nothing installed "
        "and no network, and its own button writes the answers file to send back."
    )
    return 0


def _pages_of_works(project, sources, written: list[Path]) -> list[str]:
    """What `checker build` says of the cited works' pages the files it wrote carry: how many,
    that the files are the co-authors' alone, which works show a first page or travel whole and
    why, those that did not fit, and, in a git repository that keeps the copies out, a file git
    would take in."""
    if not any(one.files or one.left_out for one in sources.carried):
        return []
    most = max(sources.carried, key=lambda one: len(one.files) + len(one.left_out))
    held = [f"{most.pictures} page(s) drawn" if most.pictures else "",
            f"{most.pdfs} PDF(s) whole" if most.pdfs else ""]  # fmt: skip
    lines = []
    if most.files:
        lines.append(f"Each file holds copies of cited works ({', '.join(filter(None, held))}): it "
                     "is for the co-authors only. Do not post it or forward it.")  # fmt: skip
    for why, names in sorted(most.reasons.items()):
        lines.append(f"  {', '.join(sorted(names))}: {why}.")
    if most.left_out:
        works = ", ".join(f"@{key} ({count} item{'' if count == 1 else 's'})"
                          for key, count in sorted(most.left_out.items()))  # fmt: skip
        lines.append("Left out, since the file would have been too large to send, and said on "
                     f"each item: {works}. Send those PDFs apart if they are wanted.")  # fmt: skip
    taken = _pages_git_takes(project, written)
    if taken:
        where = ("`checks/check-*.html` to .gitignore"
                 if all(one.startswith("checks/") for one in taken) else
                 "them to the .gitignore at the repository's root")  # fmt: skip
        lines.append(f"  git would take {', '.join(taken)} in, with those copies: add {where}, and "
                     "take a page it holds already out with `git rm --cached`.")
    return lines


def _pages_git_takes(project, written: list[Path]) -> list[str]:
    """The pages written that git does not ignore, in the repository the project is in, where the
    project keeps the copies of cited works out of git; none where git cannot say or there is
    no repository, or where the copies are committed. Each from the project's folder where it is in
    `checks/`, and otherwise from the repository's root, as its .gitignore names it."""
    import os

    from manuscript_guard.literature.away import asked_of_git

    root = project.root.resolve()
    repository = next((folder for folder in (root, *root.parents)
                       if (folder / ".git").exists()), None)  # fmt: skip
    if repository is None or project.sources_in_git:
        return []
    inside = [Path(os.path.relpath(path.resolve(), root)).as_posix() for path in written
              if path.resolve().is_relative_to(repository) and path.is_file()]  # fmt: skip

    def named(path: str) -> str:
        if path.startswith("checks/"):
            return path
        return Path(os.path.normpath(root / path)).relative_to(repository).as_posix()

    ignored = asked_of_git(project, inside)
    return [] if ignored is None else [named(path) for path in inside if path not in ignored]


def _write_page(project, items, out: Path, *, person: str, shown: str, orcid: str, title: str,
                to: str, chosen: tuple[str, ...] = (), replaces: Path | None = None,
                sources=None) -> int | None:  # fmt: skip
    """Write one page and its row, and return its size; None, said, where either fails. Nothing
    is written, and 0 returned, where the page it `replaces` asks what it would.

    The page is written under another name first, recorded, and only then given its own: a page
    whose row could not be written (the register open in a spreadsheet) is not left to be sent.
    The temporary file goes whatever happens, and one a failed run left goes first."""
    import os

    from manuscript_guard.checking import BundleError, build_page
    from manuscript_guard.checking import register as registered
    from manuscript_guard.checking.bundle import same_page
    from manuscript_guard.checking.register import REGISTER, Row, token_sha256

    part = out.with_name(out.name + ".part")
    try:
        part.unlink(missing_ok=True)
        if replaces is not None:
            # Compared before a page of any work is drawn, which is what takes the time.
            build_page(items, person=person, title=title, out=part, to=to, orcid=orcid,
                       shown=shown, chosen=chosen, sources=sources, drawn=False)  # fmt: skip
            if same_page(replaces, part):
                return 0
        built = build_page(items, person=person, title=title, out=part, to=to, orcid=orcid,
                           shown=shown, chosen=chosen, sources=sources)  # fmt: skip
        registered.append_row(project.root, Row(
            built_on=built.built_on, person=built.person, orcid=built.orcid,
            bundle=built.bundle, token_sha256=token_sha256(built.token),
            state=built.state, items=str(built.items), file=_register_place(project, out),
        ))  # fmt: skip
        # Once the row is written it stays, if this fails: no answers match a page never sent.
        os.replace(part, out)
        return built.size
    except BundleError as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return None
    except OSError as exc:
        print(f"manuscript-guard: {out} or {REGISTER} could not be written ({exc}), so the page "
              f"for {shown} is not kept. Close whatever holds it open, and build again.",
              file=sys.stderr)  # fmt: skip
        return None
    finally:
        part.unlink(missing_ok=True)


def _note_stale_skills(start: Path) -> None:
    """Say, on stderr, when a copy of the skills is from another release than this tool.

    After `check` and `build`, which are what an agent runs whatever tool it is under. It
    never changes what the command printed or returned, and anything that goes wrong in
    finding out is no reason to lose the command's own answer.
    """
    try:
        from manuscript_guard import skillcopy
        from manuscript_guard.contracts import find_root

        try:
            root = find_root(Path(start))
        except (ContractError, OSError):
            root = None
        notice = skillcopy.stale_notice(root)
        # A process started with its error stream closed has none, and `print` then writes
        # to standard output, after the JSON of `check --json`. With nowhere to say it, it
        # is not said.
        if notice and sys.stderr is not None:
            print(notice, file=sys.stderr)
    except Exception:  # noqa: BLE001 - a notice must never cost the command its answer
        return


#: The commands, under the headings the top-level help lists them by, in that order. Every
#: command is in one group, but `hook`: an agent tool calls it and an author never does.
COMMAND_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Setup & Guide",
     ("init", "setup", "next", "set", "stages", "journal", "style", "install-skills",
      "report-issue")),  # fmt: skip
    (
        "Checking & Audit",
        (
            "check",
            "audit",
            "screen",
            "compare",
            "explain",
            "bind",
            "impact",
            "reworded",
            "methods",
            "checklist",
            "fetch",
            "transcribe",
        ),
    ),
    ("Analysis & Data",
     ("verify", "harvest", "vault", "values", "models", "dictionary", "palettes",
      "related")),  # fmt: skip
    ("Literature", ("lookup", "search", "sync-bib", "sync-sources", "passages", "references",
                    "cite")),  # fmt: skip
    ("Co-Authors & Review", ("review", "checker", "import", "respond", "approve", "sign")),
    ("Build, Release & Communicate",
     ("render", "build", "submit", "package", "deposit", "proof", "communicate")),  # fmt: skip
)
HIDDEN_COMMANDS = frozenset({"hook"})


class _GroupedHelp(argparse.RawDescriptionHelpFormatter):
    """The top-level help, with the commands left out of argparse's own list.

    The usage line still names `<command>`; the commands themselves are in the epilog, which
    this formatter prints as written: by name under their groups for `--help` (`_short_list`),
    and each with its line of help for `--help-all` (`_command_list`).
    """

    def add_arguments(self, actions) -> None:
        super().add_arguments(
            [action for action in actions if not isinstance(action, argparse._SubParsersAction)]
        )


def _command_list(commands: argparse._SubParsersAction) -> str:
    """Each group's heading, then each of its commands with its own one-line help."""
    helps = {choice.dest: choice.help or "" for choice in commands._choices_actions}
    width = max(shutil.get_terminal_size().columns - 2, 40)
    column = 4 + max(len(name) for _, names in COMMAND_GROUPS for name in names)
    blocks = []
    for heading, names in COMMAND_GROUPS:
        rows = [f"{heading}:"]
        for name in names:
            lines = textwrap.wrap(helps[name], max(width - column, 20)) or [""]
            rows.append(f"  {name:<{column - 2}}{lines[0]}")
            rows.extend(" " * column + line for line in lines[1:])
        blocks.append("\n".join(rows))
    blocks.append("Each command takes --help.")
    return "\n\n".join(blocks)


#: The commands of an ordinary day, which the top-level help leads with, each with what it
#: does in words short enough for one line at 80 columns. A command's own help may run to
#: three.
DAILY_COMMANDS: tuple[tuple[str, str], ...] = (
    ("next", "say what to do now, with the exact command"),
    ("check", "run every gate"),
    ("explain", "show how each number in a file was classified"),
    ("bind", "show every unbound number and how to give it a source"),
    ("build", "produce the .docx"),
)
HOW_TO_START = (
    "To start a paper: `manuscript-guard init` scaffolds the project, "
    "`manuscript-guard setup questions` lists the decisions still open, and "
    "`manuscript-guard setup apply` writes your answers."
)
HELP_ALL = "--help-all"


def _short_list() -> str:
    """What `--help` prints under the options: how to start, the daily commands with a line
    each, then every command by name under its group. What each does is `--help-all`."""
    width = max(shutil.get_terminal_size().columns - 2, 40)
    column = 4 + max(len(name) for name, _ in DAILY_COMMANDS)
    daily = ["Every day:"]
    for name, says in DAILY_COMMANDS:
        lines = textwrap.wrap(says, max(width - column, 20))
        daily.append(f"  {name:<{column - 2}}{lines[0]}")
        daily.extend(" " * column + line for line in lines[1:])
    groups = ["Every command, by group:"]
    for heading, names in COMMAND_GROUPS:
        groups.extend(
            textwrap.wrap(
                f"{heading}: {', '.join(names)}",
                width,
                initial_indent="  ",
                subsequent_indent="      ",
                break_on_hyphens=False,
            )
        )
    last = f"`manuscript-guard {HELP_ALL}` says what each does. Each command takes --help."
    return "\n\n".join(
        [
            textwrap.fill(HOW_TO_START, width, break_on_hyphens=False),
            "\n".join(daily),
            "\n".join(groups),
            textwrap.fill(last, width, break_on_hyphens=False),
        ]
    )


class _HelpAll(argparse.Action):
    """`--help-all`: the help as `--help` prints it, with each command's own line of help
    under its group in place of the short list."""

    def __init__(self, option_strings, dest, help=None) -> None:
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, help=help)

    def __call__(self, parser, namespace, values, option_string=None) -> None:
        (commands,) = parser._subparsers._group_actions
        parser.epilog = _command_list(commands)
        parser.print_help()
        parser.exit()


class _Parser(argparse.ArgumentParser):
    """A parser that reads an option only where it is written in full.

    argparse reads any prefix of an option that names one option only, so `build --subm` was
    a submission build. The submission guard looks for the word `--submission` in a command,
    and a spelling it cannot list is a submission it does not see.

    The setting is each parser's own, and on the top parser alone it leaves every command
    reading abbreviations. A command is made by the class of the parser it is added to, so
    setting it here reaches each of them, and one added later.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **{**kwargs, "allow_abbrev": False})


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="manuscript-guard",
        # Wrapped here: the formatter prints the description as written, as it must the epilog.
        description=textwrap.fill(
            "Make every number in a scientific manuscript traceable to its source.",
            max(shutil.get_terminal_size().columns - 2, 40),
        ),
        formatter_class=_GroupedHelp,
    )
    parser.add_argument(
        HELP_ALL, action=_HelpAll, help="list every command with what it does, and exit"
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    cli_checking.add_check(sub)

    cli_data.add_verify(sub)

    package = sub.add_parser(
        "package",
        help="write the package to deposit for reproducibility: the code, the results and "
        "what they ran with, never the data a custodian keeps",
        description="Writes build/package/<name>/ and its .zip: the analysis scripts, the "
        "results and their digests, the figure scripts and figures, the plan, the literature "
        "ledger, the lockfiles and the licence, with a README that says how to run it again "
        "and what `verify` checks, CITATION.cff, the results the paper binds (BOUND.md), the "
        "inputs and where each is (INPUTS.md), and every file's SHA-256. An input goes in "
        "only when it is declared synthetic or listed in paper.yaml's package.share; a "
        "restricted one never does. Refused while G1 fails, while a fragment holds a count "
        "below the custodian's minimum, and, where the custodian restricts sending, until "
        "they sign the package off. It uploads nothing. --citation, --ro-crate, "
        "--root-citation and --companion add a description of the package made from the "
        "records (docs/deposit.md).",
    )
    package.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    package.add_argument("--dry-run", action="store_true",
                         help="list what would go in and what would be left out, and write "
                         "nothing")  # fmt: skip
    package.add_argument("--with-manuscript", action="store_true",
                         help="add the manuscript's source; BOUND.md is there either way")
    package.add_argument("--skip-checks", action="store_true",
                         help="write it although G1 fails, and say so in MANIFEST.yaml")
    package.add_argument("--citation", action="store_true",
                         help="add .zenodo.json, the metadata of a Zenodo record of the "
                         "package, beside CITATION.cff")  # fmt: skip
    package.add_argument("--ro-crate", action="store_true",
                         help="describe the package as an RO-Crate 1.1 "
                         "(ro-crate-metadata.json), with only the relationships its files "
                         "show to hold, the rest in RELATIONS.md, and the model cards in "
                         "MODELS.md; implies --citation")  # fmt: skip
    package.add_argument("--root-citation", action="store_true",
                         help="also write CITATION.cff and .zenodo.json at the project's root, "
                         "each only where none is there; one there is never written over. "
                         "Implies --citation")  # fmt: skip
    package.add_argument("--companion", action="store_true",
                         help="add the companion page, ro-crate-preview.html, and its copy "
                         "index.html: one self-contained page of the paper's findings, the "
                         "evidence for each, its figures, methods, limitations and the "
                         "co-authors' checking, made from the records with pandoc; implies "
                         "--ro-crate")  # fmt: skip
    package.set_defaults(func=cmd_package)

    from manuscript_guard.deposit.bundles import BUNDLES, TARGETS

    deposit = sub.add_parser(
        "deposit",
        help="stage a bundle for Zenodo, OSF, arXiv, medRxiv or a GitHub Pages site in "
        "build/deposit/, with a deterministic archive, once the data custodian's checks pass; "
        "it sends nothing unless asked to reserve a Zenodo DOI, stage at Zenodo or OSF, or "
        "publish at Zenodo",
        description="Writes build/deposit/<target>-<bundle>/ and a .zip of it, or for arXiv "
        "a .tar.gz of the LaTeX source, and lists what went in and what stayed out. The data "
        "custodian's checks come first and stop it: a count below the minimum in the results "
        "it carries, or for a preprint in the manuscript; an input declared restricted that "
        "git tracks or that it would carry; and, where the custodian restricts sending, a "
        "bundle they have not signed off (DEPOSIT/custodian/<target>/<bundle>). A plan the "
        "first results were written from is no pre-registration, and goes only with "
        "--retrospective. A release and a preprint are refused while `check --stage submission` "
        "fails. Nothing is uploaded and nothing is pushed, unless --reserve-doi, --stage or "
        "--publish asks, with the host's token in the environment; --publish asks you at a "
        "terminal to type the DOI (docs/deposit.md).",
    )
    deposit.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    deposit.add_argument("--target", required=True, choices=TARGETS,
                         help="where the bundle is for")  # fmt: skip
    deposit.add_argument("--bundle", required=True, choices=BUNDLES,
                         help="what it holds: the analysis plan, the release of the package "
                         "and how it was checked, or the preprint")  # fmt: skip
    deposit.add_argument("--dry-run", action="store_true",
                         help="list what would go in and what would stay out, and write "
                         "nothing in build/deposit/")  # fmt: skip
    deposit.add_argument("--retrospective", metavar="WHY",
                         help="deposit a plan the first results were already written from, "
                         "labelled as deposited after them, with why it is deposited now")
    deposit.add_argument("--reserve-doi", action="store_true",
                         help="Zenodo: make a draft with its DOI reserved, recorded in "
                         "deposit/receipts/; for a release at Zenodo itself, write it into "
                         "paper.yaml as package.doi once you say yes (ZENODO_TOKEN, or "
                         "ZENODO_SANDBOX_TOKEN, in the environment)")  # fmt: skip
    deposit.add_argument("--stage", action="store_true",
                         help="stage the bundle and send it: to the Zenodo draft, or as a "
                         "private OSF project (OSF_TOKEN); each file's md5 is checked")
    deposit.add_argument("--publish", action="store_true",
                         help="Zenodo: publish the staged draft, only when the bundle is "
                         "unchanged since it was staged and you type its DOI at a terminal; "
                         "--yes does not answer that")  # fmt: skip
    deposit.add_argument("--yes", action="store_true",
                         help="with --reserve-doi, write package.doi without asking")
    deposit.set_defaults(func=cmd_deposit)

    cli_setup.add_guide(sub)

    cli_data.add_palettes(sub)

    hook = sub.add_parser("hook", help="handle a Claude Code hook event (reads stdin)")
    hook.add_argument(
        "event",
        choices=("guard-write", "after-edit", "guard-submission", "session-start"),
    )
    hook.set_defaults(func=cmd_hook)

    cli_review.add_review(sub)

    cli_checking.add_bind(sub)

    cli_review.add_import(sub)

    cli_checking.add_explain(sub)

    proof = sub.add_parser(
        "proof",
        help="compare the publisher's proof with the document sent, and list the corrections",
        description="Reads the typeset proof (PDF, JATS XML, HTML or text) and holds it to "
        "the document in the submission pack, part by part and table cell by cell, and its "
        "title page to authors.yaml. A changed number, sign, decimal mark, unit, citation, "
        "reference, name, affiliation, ORCID iD or e-mail address, or a part the proof "
        "leaves out, is a correction; a copy-editor's change of words is shown for you to "
        "accept or query. Nothing is sent.",
    )
    proof.add_argument("proof", type=Path, help="the proof: .pdf, .xml, .html or .txt")
    proof.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    proof.add_argument(
        "--against", type=Path, metavar="DOCX",
        help="the document to compare with, where it is not the submission pack's",
    )  # fmt: skip
    proof.add_argument(
        "--supplementary", action="store_true",
        help="the proof is of the supplement, typeset as its own document",
    )  # fmt: skip
    proof.add_argument(
        "--out", type=Path, metavar="FILE",
        help="also write the corrections as a numbered list, to paste into the reply",
    )  # fmt: skip
    proof.add_argument("--json", action="store_true", help="the report as JSON")
    proof.set_defaults(func=cmd_proof)

    from manuscript_guard.communicate.templates import TEMPLATES

    communicate = sub.add_parser(
        "communicate",
        help="write the brief and the graphical abstract, and hold what is said of the paper "
        "outside it to the paper",
        description="Opt-in: `communication: {enabled: true}` in paper.yaml. `brief` writes "
        "communication/brief.yaml, the paper's own sentences that every communication restates; "
        "`graphical-abstract` draws two concepts of a graphical abstract from it, as SVG, with "
        "their alternative text; `build` writes each channel's text from the brief, with slots "
        "for what only a person or an agent can write, and preview.html; `status` says what "
        "is due, given the publication's status and its dates; `check` holds the brief to the "
        "manuscript, and each text under communication/ and the graphical abstract to the "
        "brief, the results, the embargo and the journal's sharing policy; `approve` records an "
        "author's approval of a channel's text; `publish` writes what it would send to "
        "communication/outbox/, and with --post posts it to Bluesky or Mastodon, once checked, "
        "approved and past the embargo; `orcid` asks ORCID's public records whether the paper's "
        "DOI is on them. Nothing else is sent, and `check` never reads communication/.",
    )
    communicate.add_argument(
        "verb", choices=["brief", "graphical-abstract", "check", "build", "status", "approve",
                         "publish", "orcid"],
    )  # fmt: skip
    communicate.add_argument(
        "words", nargs="*", metavar="[CHANNEL] [PATH]",
        help="approve, publish: the channel, then the project's folder; the rest: the folder",
    )  # fmt: skip
    communicate.add_argument(
        "--as", dest="as_author", metavar="AUTHOR",
        help="approve: the author, as authors.yaml names them, whose account posts the text; "
        "publish researchgate --done: who took the steps",
    )  # fmt: skip
    communicate.add_argument(
        "--post", action="store_true",
        help="publish: post it, once checked, approved and past the embargo, with the "
        "credentials in the environment; the author's to run, never an agent's",
    )  # fmt: skip
    communicate.add_argument(
        "--resume", action="store_true",
        help="publish --post: post the rest of a thread that stopped part-way",
    )  # fmt: skip
    communicate.add_argument(
        "--done", action="store_true",
        help="publish researchgate: record that you took the steps",
    )  # fmt: skip
    communicate.add_argument(
        "--was-posted", metavar="LINK_OR_ID",
        help="publish --post --resume, Mastodon: the post whose answer was lost is on the "
        "account's page, at this link or id; it is recorded, and the rest is posted",
    )  # fmt: skip
    communicate.add_argument(
        "--not-posted", action="store_true",
        help="publish --post --resume, Mastodon: the post whose answer was lost is not on the "
        "account's page; it is sent again, under a new key",
    )  # fmt: skip
    communicate.add_argument(
        "--abandon", action="store_true",
        help="publish: record that a thread stopped part-way is left as it is, so that a new "
        "one may begin; the author's to run",
    )  # fmt: skip
    communicate.add_argument(
        "--force", action="store_true",
        help="brief, build: write it again over the one there is, and what was written "
        "into it",
    )  # fmt: skip
    communicate.add_argument(
        "--channels", action="append", metavar="NAME[,NAME]",
        help="build: the channels to write (bluesky, bluesky-thread, mastodon, "
        "mastodon-thread, overview, poster, storyboard, data-announcement, linkedin, "
        "researchgate, press-release, pitch, newsletter, plain-language-summary, "
        "plain-language-patients, plain-language-clinicians, plain-language-policymakers, "
        "video-script, translation-<language>); paper.yaml's communication.channels where "
        "none is named",
    )  # fmt: skip
    communicate.add_argument(
        "--prepare", action="store_true",
        help="status: write the texts that are due and not yet written",
    )  # fmt: skip
    communicate.add_argument(
        "--template", choices=sorted(TEMPLATES),
        help="graphical-abstract: the panels' headings, where the study_type's are not wanted",
    )  # fmt: skip
    communicate.add_argument("--json", action="store_true", help="check: the report as JSON")
    communicate.add_argument(
        "--only", choices=["brief", "texts", "graphical-abstract"],
        help="check: one part of what is checked",
    )  # fmt: skip
    communicate.set_defaults(func=cmd_communicate)

    cli_checking.add_impact(sub)

    cli_data.add_models(sub)

    cli_checking.add_reworded(sub)

    cli_literature.add_passages(sub)

    render = sub.add_parser("render", help="substitute bindings into build/rendered")
    render.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    render.set_defaults(func=cmd_render)

    cli_data.add_values(sub)

    build = sub.add_parser("build", help="produce the .docx")
    build.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    build.add_argument(
        "--offline",
        action="store_true",
        help="format citations from references.bib instead of live Zotero fields",
    )
    build.add_argument(
        "--annotated",
        action="store_true",
        help="write manuscript.annotated.docx instead: every number highlighted by what "
        "backs it, with its source shown on hover",
    )
    build.add_argument(
        "--csl",
        type=Path,
        help="citation style, for offline builds; the journal's, kept by `style`, otherwise",
    )
    build.add_argument("-o", "--output", type=Path)
    build.add_argument("--skip-checks", action="store_true", help="build even if gates fail")
    build.add_argument("--stage", choices=STAGES, help="how far along you are")
    build.add_argument(
        "--submission",
        action="store_true",
        help="the version you send anywhere: unanswered review findings fail the build",
    )
    build.add_argument(
        "--latex",
        action="store_true",
        help="a Markdown manuscript as LaTeX: the source pandoc writes, checked against the "
        "Markdown, in build/latex/submission/, and its PDF",
    )
    build.add_argument(
        "--marked-up",
        action="store_true",
        help="also write build/marked-up/: the revision with every change since the document "
        "the journal received shown as Word tracked changes",
    )
    build.add_argument(
        "--since",
        type=Path,
        help="with --marked-up: the document sent, where the revision round kept none",
    )
    build.add_argument(
        "--since-supplement",
        type=Path,
        help="with --marked-up: the supplement sent, where the revision round kept none",
    )
    build.add_argument(
        "--round", type=int, help="with --marked-up: the revision round, the latest by default"
    )
    build.add_argument(
        "--highlight",
        action="store_true",
        help="with --marked-up: show the changes highlighted and struck through, not tracked",
    )
    build.set_defaults(func=cmd_build)

    cli_literature.add_cite(sub)

    cli_data.add_related(sub)

    cli_literature.add_search(sub)

    cli_data.add_dictionary(sub)

    cli_setup.add_style(sub)

    cli_checking.add_checklist(sub)

    submit = sub.add_parser("submit", help="assemble the submission pack")
    submit.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    submit.add_argument("--offline", action="store_true")
    submit.add_argument("--csl", type=Path)
    submit.add_argument("--document", type=Path, help="use an existing .docx instead of building")
    submit.add_argument(
        "--latex",
        action="store_true",
        help="pack a Markdown manuscript as LaTeX: the source in latex/ and its PDF",
    )
    submit.add_argument("--skip-checks", action="store_true")
    submit.add_argument(
        "--highlight",
        action="store_true",
        help="at a revision, pack the changes highlighted and struck through, not tracked",
    )
    submit.set_defaults(func=cmd_submit)

    cli_review.add_checker(sub)

    cli_checking.add_methods(sub)

    cli_setup.add_init(sub)

    parser.epilog = _short_list()
    return parser


#: What to write when the terminal cannot take the character. Every one of these appears in
#: ordinary findings, because the prose in this toolkit is typed properly.
_FOLD = str.maketrans(
    {
        "—": "--",
        "–": "-",
        "…": "...",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "≥": ">=",
        "≤": "<=",
        "×": "x",
        "≈": "~",
        "±": "+/-",
        "→": "->",
        "•": "*",
        "\u00a0": " ",
    }
)


def _survive_the_console() -> None:
    """Make output printable on a console that is not UTF-8.

    Every finding this tool writes is full of em dashes, and a Windows console is whatever
    code page it was started with. Each rejects a different subset: cp437 and cp850 cannot
    take an em dash or an ellipsis, cp1252 takes both but not `≥`. Printing one raised
    `UnicodeEncodeError` from inside `print`, so `check` exited 2 — "the check could not be
    run at all" — on a manuscript that was merely failing a gate, and CI reading the exit
    code could not tell the two apart. `check --json` died the same way, mid-document,
    while a machine was parsing it.

    Folding is per write and all-or-nothing, so a line either reads as typed or reads as
    ASCII throughout, rather than switching styles around whichever glyph the code page
    happened to know.

    Folding to ASCII rather than forcing UTF-8 on the stream: forcing it turns a cp1252
    console into mojibake, which is harder to read than `--`, and unlike `errors="replace"`
    this keeps the text meaningful. A pipe or a file is not a console, and is made UTF-8
    before this runs (`streams.utf8_when_piped`): what is folded is a console, a stream left
    as Python opened it because `PYTHONIOENCODING` or `PYTHONUTF8` is set, or one that could
    not be reconfigured.
    """
    # De-duplicated and marked. Each call captured the previous `write` and wrapped it
    # again, so a host calling `main()` in a loop on a legacy console — or this project's
    # own test suite, which calls it dozens of times — nested wrappers until Python raised
    # RecursionError, which `main` does not catch. `sys.stdout is sys.stderr` is also the
    # ordinary case under pytest's capture, and that double-wrapped on a single call.
    seen: list = []
    for stream in (sys.stdout, sys.stderr):
        if any(stream is already for already in seen):
            continue
        seen.append(stream)
        encoding = getattr(stream, "encoding", None) or "utf-8"
        if codecs.lookup(encoding).name in {"utf-8", "utf-8-sig", "utf-32", "utf-16"}:
            continue
        if getattr(stream, "_manuscript_guard_folded", False):
            continue
        write = stream.write

        def safe(text: str, _write=write, _encoding=encoding) -> int:
            try:
                text.encode(_encoding)
            except UnicodeEncodeError:
                text = text.translate(_FOLD).encode(_encoding, "replace").decode(_encoding)
            return _write(text)

        stream.write = safe  # type: ignore[method-assign]
        with contextlib.suppress(AttributeError):
            stream._manuscript_guard_folded = True


def _always(_args: argparse.Namespace) -> bool:
    return True


#: The commands that read the manuscript only as Markdown, and when an invocation reads it.
#: On a LaTeX manuscript each refuses with a sentence and exits 2 (DESIGN.md, "LaTeX
#: manuscripts", step 1): it read nothing of one, and said it found nothing, "rendered 0
#: files", "cites nothing", or read the `.tex` as Markdown. A command leaves this table in the
#: step that teaches it LaTeX.
_MARKDOWN_COMMANDS: dict[str, Callable[[argparse.Namespace], bool]] = {
    # `checker` draws its items from the manuscript for every verb, `import` and `status`
    # too, which match answers against them (round 2 of #404).
    **dict.fromkeys(
        ("checker", "impact", "import", "proof", "render", "reworded"),
        _always,
    ),
    # A round opened and checked reads a LaTeX manuscript (step 8); one seeded from a returned
    # .docx reads the Word copy a Markdown manuscript is built to.
    "respond": lambda args: args.source is not None,
    # `init --latex` sets up a LaTeX manuscript; without it, `main.md` would go beside one.
    # `--github-actions` in a project set up already writes its workflow alone, and touches
    # no manuscript, so a LaTeX one is no reason to refuse it.
    "init": lambda args: not args.latex and not _adds_workflow_only(args),
    # A design round reads the plan, not the manuscript (round 1 of #404).
    # A panel reads a LaTeX manuscript as the submission folder writes it (step 12); Word's
    # suggestions are a Markdown manuscript's.
    "review": lambda args: bool(args.suggestions),
    # The proposals of reference currency are Word comments on a Markdown manuscript's build;
    # the listing and the records read LaTeX.
    "references": lambda args: bool(args.comments),
}  # fmt: skip
#: The commands refused a `.tex` named whatever the project's format, since they read the
#: file given as Markdown; `impact` follows the records of any file, a header's included.
_READ_AS_MARKDOWN = frozenset({"reworded"})


def _named_paths(args: argparse.Namespace) -> list[Path]:
    """The files a command was given, by whichever of these names it takes them. A flag
    that shares the name, `review --files`, gives none (a list of `True` was read as one)."""
    found: list[Path] = []
    for name in ("file", "files", "paths", "paper"):
        value = getattr(args, name, None)
        values = value if isinstance(value, (list, tuple)) else [value]
        found += [Path(path) for path in values if isinstance(path, (str, Path))]
    return found


def _refused_for_latex(args: argparse.Namespace) -> str | None:
    """Why this command does not run here, where the manuscript, or a file it is given, is
    LaTeX; None where it runs."""
    command = args.command
    named = _named_paths(args)
    reads = _MARKDOWN_COMMANDS.get(command)
    if reads is None or not reads(args):
        return None
    typed = [path for path in named if path.suffix.lower() == ".tex"]
    if typed and command in _READ_AS_MARKDOWN:
        return (f"{command} does not read LaTeX yet: {typed[0]} is a LaTeX file; "
                "`manuscript-guard check` says what is read of a LaTeX manuscript")  # fmt: skip
    start = getattr(args, "path", None) or (named[0] if named else Path.cwd())
    start = start.parent if start.is_file() else start
    folder = _manuscript_folder(start, command)
    if folder is None or manuscript_format(folder) != LATEX:
        return None
    if command == "init":
        return (f"init writes a Markdown manuscript, and {folder / 'main.tex'} is a LaTeX "
                "one's; give --latex to set up a LaTeX project")  # fmt: skip
    return (f"{command} does not read a LaTeX manuscript yet, and {folder} holds one: "
            "`manuscript-guard check` says what is read of it")  # fmt: skip


def _manuscript_folder(start: Path, command: str) -> Path | None:
    """The manuscript folder of the project at `start`; for `init`, of the one it would make
    there. None where there is no project to read, which the command says itself."""
    if command == "init":
        return start / "manuscript"
    try:
        project, _ = load_project(start)
    except ContractError:
        return None
    return project.path("manuscript")


def main(argv: list[str] | None = None) -> int:
    from manuscript_guard.diagnostics import crashes
    from manuscript_guard.roundtrip import RoundTripError
    from manuscript_guard.streams import utf8_when_piped

    utf8_when_piped()
    args = build_parser().parse_args(argv)
    _survive_the_console()
    named = getattr(args, "path", None)
    crashes.invoked(args.command, sys.argv[1:] if argv is None else argv,
                    start=named if isinstance(named, (str, Path)) else None)  # fmt: skip
    refused = _refused_for_latex(args)
    if refused is not None:
        print(f"manuscript-guard: {refused}", file=sys.stderr)
        return 2
    # Every error this toolkit raises on purpose says what went wrong in words. Catching
    # only the contract errors here meant `import` without pandoc, or `respond --from` a
    # file that is not a .docx, ended in a traceback instead of that sentence.
    try:
        return int(args.func(args))
    except (ContractError, BuildError, RoundTripError) as exc:
        print(f"manuscript-guard: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        raise  # the reader stopped reading (`| head`): not a fault of the tool's
    except Exception as exc:
        if crashes.debugging():
            raise
        return _unexpected(args.command, exc)
    finally:
        if args.command in ("check", "build"):
            _note_stale_skills(getattr(args, "path", None) or Path.cwd())


def _unexpected(command: str | None, exc: Exception) -> int:
    """An error the toolkit did not raise on purpose: its type and message in one sentence,
    recorded on this machine (`diagnostics.crashes`), exit 2 for "could not run".

    It used to end in a Python traceback and exit 1, which a script reading the exit code took
    for `check` finding something, and which the author could neither read nor send. On a CI
    runner the traceback is printed instead, and nothing is recorded: the runner's log is where
    that run is read.
    """
    from manuscript_guard.diagnostics import crashes

    what = command or "manuscript-guard"
    if isinstance(exc, OSError):
        # A file another program holds open, a folder that cannot be written, a disk that is
        # full: the system's answer, which the command should have put in words and did not.
        sentence = (f"manuscript-guard: {what} stopped on an error from the system it did not "
                    f"expect: {type(exc).__name__}: {exc}. Where it names a file of yours that "
                    "another program holds open, or a folder that cannot be written, put that "
                    "right and run it again.")  # fmt: skip
    else:
        sentence = (f"manuscript-guard: {what} stopped on an error in manuscript-guard itself, "
                    f"not in your files: {type(exc).__name__}: {exc}")  # fmt: skip
    if crashes.under_ci():
        traceback.print_exception(exc)
        print(sentence, file=sys.stderr)
        return 2
    path = crashes.record(exc, kind=crashes.COMMAND)
    print(sentence, file=sys.stderr)
    print(crashes.said(path), file=sys.stderr)
    return 2


if __name__ == "__main__":
    # `python -m manuscript_guard.cli`: this file is `__main__`, and `cli_setup` asks for
    # `manuscript_guard.cli`, which Python would read from the file a second time.
    sys.modules.setdefault("manuscript_guard.cli", sys.modules[__name__])
    sys.exit(main())
