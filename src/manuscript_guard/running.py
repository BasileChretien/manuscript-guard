"""The run of the gates on a project.

`run_all` loads the project, runs every gate on it and applies the stage's policy to what
they found; `gate_run` is the same and gives the namespace the gates read as well. `check`,
`next`, `build`, `submit`, the deposit and the hooks all come through here, so a gate is run
the same way whoever asks.

Every gate always runs (`gate_run` says why), each of them under `guarded`: one that raises is
a finding, `gate-errored`, and not a silent absence. The gates are most of what this module
would import, so each is imported at its first call (`_lazy`).

This was part of `cli.py`, under the names `_run_gates`, `_gate_run` and `_guarded`. It
imports nothing of the command line: the commands, the hooks and the tests take it from here.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard import _lazy, digest_cache
from manuscript_guard.contracts import (
    ContractError,
    Unreadable,
    load_namespace,
    load_project,
    read_text,
)
from manuscript_guard.digests import digests_once, keep_digests
from manuscript_guard.findings import Report, merge_all
from manuscript_guard.policy import SUBMISSION, apply_stage, resolve_stage
from manuscript_guard.said import say
from manuscript_guard.text.once import texts_once
from manuscript_guard.text.reader import LATEX, manuscript_files, manuscript_format

if TYPE_CHECKING:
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
        check_covering_letter,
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
        check_pack,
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
    from manuscript_guard.gates.gathered import check_gathered
    from manuscript_guard.gates.held_out import check_held_out, check_held_out_reads
    from manuscript_guard.gates.journal_confirmed import check_rules_confirmed
    from manuscript_guard.gates.methods_review import check_method_passages, check_methods_review
    from manuscript_guard.gates.placed_figures import check_placed
    from manuscript_guard.gates.registration import check_registration
    from manuscript_guard.gates.related import check_related
    from manuscript_guard.gates.rrids import check_rrids
    from manuscript_guard.gates.searches import check_searches
    from manuscript_guard.gates.sent_scripts import check_sent_scripts
    from manuscript_guard.gates.shortlist import check_shortlist
    from manuscript_guard.gates.software import check_software
    from manuscript_guard.gates.software_methods import check_software_cited
    from manuscript_guard.gates.statements import check_statements
    from manuscript_guard.gates.summaries import check_summaries
    from manuscript_guard.gates.synthetic import check_synthetic_inputs
    from manuscript_guard.gates.topics import check_topics
    from manuscript_guard.gates.vault import check_vault_results
else:
    # Each gate is imported at its first call: `--version`, `--help` and the small commands
    # call none of them, and a hook that only reads a tool's event calls few.
    _lazy.bind(
        globals(),
        {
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
                "check_covering_letter",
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
                "check_pack",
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
            "manuscript_guard.gates.gathered": ("check_gathered",),
            "manuscript_guard.gates.held_out": ("check_held_out", "check_held_out_reads"),
            "manuscript_guard.gates.journal_confirmed": ("check_rules_confirmed",),
            "manuscript_guard.gates.methods_review": (
                "check_method_passages",
                "check_methods_review",
            ),
            "manuscript_guard.gates.placed_figures": ("check_placed",),
            "manuscript_guard.gates.registration": ("check_registration",),
            "manuscript_guard.gates.related": ("check_related",),
            "manuscript_guard.gates.rrids": ("check_rrids",),
            "manuscript_guard.gates.searches": ("check_searches",),
            "manuscript_guard.gates.sent_scripts": ("check_sent_scripts",),
            "manuscript_guard.gates.shortlist": ("check_shortlist",),
            "manuscript_guard.gates.software": ("check_software",),
            "manuscript_guard.gates.software_methods": ("check_software_cited",),
            "manuscript_guard.gates.statements": ("check_statements",),
            "manuscript_guard.gates.summaries": ("check_summaries",),
            "manuscript_guard.gates.synthetic": ("check_synthetic_inputs",),
            "manuscript_guard.gates.topics": ("check_topics",),
            "manuscript_guard.gates.vault": ("check_vault_results",),
        },
    )


def run_all(
    start: Path, *, submission: bool = False, stage: str | None = None, cached: bool = False
) -> tuple[Report, object, str, dict]:
    """Run every gate, then apply the stage policy: `gate_run` without the namespace."""
    report, project, chosen, deferred, _namespace = gate_run(
        start, submission=submission, stage=stage, cached=cached
    )
    return report, project, chosen, deferred


def gate_run(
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
    pack or a deposit does. Such a run answers from the text of a stored PDF kept between runs
    too (`text_cache`).
    """
    import contextlib

    from manuscript_guard.text_cache import texts_kept

    with digests_once(), texts_once(), contextlib.ExitStack() as kept:
        project, contract_report = load_project(start)
        namespace, results, literature, load_report = load_namespace(project)

        chosen = resolve_stage(project, stage, submission)
        at_submission = chosen == SUBMISSION
        if cached and digest_cache.wanted(at_submission=at_submission):
            keep_digests(project.path("build"))
            kept.enter_context(texts_kept(project.path("build")))

        unreadable = _unreadable_sources(project)
        stopped: list[str] = []
        gate_reports: list[Report] = []
        latex = manuscript_format(project.path("manuscript")) == LATEX
        unread: list[str] = []
        for name, gate in (
            ("G11", lambda: check_review(project, submission=at_submission)),
            ("G1", lambda: check_freshness(project, results)),
            ("G1", lambda: check_pack(project, chosen)),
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
            # Every cited work stored, or excepted with why (Basile, 2026-12-11).
            ("G7", lambda: check_gathered(project, literature, chosen)),
            ("G7", lambda: check_literature_chain(project, literature)),
            ("G7", lambda: check_prose_quotations(project)),
            ("G7", lambda: check_passages(project, chosen)),
            ("G7", lambda: check_currency(project, chosen, literature)),
            # Every topic the paper means to cover, and every one a reviewer says it leaves out,
            # ended in the paper or in a recorded decision.
            ("G7", lambda: check_topics(project, namespace, results, chosen)),
            # The searches the paper rests on, on file as they were run.
            ("G7", lambda: check_searches(project, chosen)),
            ("G7", lambda: check_weak_sources(project)),
            ("G7", lambda: check_recycling(project, chosen)),
            # The RRIDs the manuscript types, held to what `lookup --resources` recorded.
            ("G7", lambda: check_rrids(project)),
            ("G4", lambda: check_journal(project, namespace=namespace)),
            ("G4", lambda: check_boxes(project, namespace, chosen)),
            # The pack's main document in a format the journal takes, as the last pack's manifest
            # records it, or as `submit` will pack it.
            ("G4", lambda: check_main_document(project, chosen)),
            ("G4", lambda: check_rules_confirmed(project, chosen)),
            ("G4", lambda: check_covering_letter(project, namespace, literature.refused)),
            ("G4", lambda: check_shortlist(project)),
            ("G4", lambda: check_package_doi(project, submission=at_submission)),
            # It reads paper.yaml, the receipts, references.bib and its lookup records, and
            # the manuscript's citations only where an entry gives a reserved DOI.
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
            ("G6", lambda: check_writing(project, results, submission=at_submission,
                                         printed=_printed(namespace))),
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
            if latex and MARKDOWN_BUILD & set(gate.__code__.co_names):
                # The Markdown build's own checks: a LaTeX manuscript's build is checked by
                # `check_latex` and its compile (step 13).
                continue
            if latex and NOT_READ_IN_LATEX & set(gate.__code__.co_names):
                # A check that reads only Markdown would read nothing here and pass: it is not
                # run, and its gate says so once.
                if name not in unread:
                    unread.append(name)
                continue
            report = guarded(name, gate, unreadable)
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
#: `run_all` calls. On a LaTeX manuscript they are not run, and each of their gates reports
#: `not-read-in-latex`. A check leaves this set in the step that teaches it LaTeX (DESIGN.md,
#: "LaTeX manuscripts", Order of work).
NOT_READ_IN_LATEX: frozenset[str] = frozenset()


#: The Markdown build's own checks: of the shapes it refuses, of TeX in its text, and of the
#: title a Markdown file's header gives against paper.yaml's. A LaTeX manuscript has none of
#: them: its build is checked by `check_latex`, which reads it as the reader does, and by its
#: compile, so these do not run on one and nothing is said (step 13). Its `\title` is not
#: compared with paper.yaml's (DESIGN.md, the LaTeX known gaps).
MARKDOWN_BUILD = frozenset({"check_shapes", "check_tex"})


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

    hint = None
    if stopped:
        hint = say("{gate} read the manuscript and did not run" if len(stopped) == 1 else
                   "{gates} and {gate} read the manuscript and did not run",
                   gates=stopped[:-1], gate=stopped[-1])  # fmt: skip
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
                message=say("{file}: {why}", file=shown, why=error.reason),
                path=path,
                line=error.line,
                hint=hint,
            )
        )
    return Report(tuple(findings))


def guarded(name: str, gate, unreadable: Collection[Path] = ()) -> Report | None:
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
                    message=say("{gate} could not run: {why}", gate=name, why=str(exc)),
                    hint="put that file right; the manuscript has not been checked by this gate",
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001 - any gate failure must be visible, not fatal
        from manuscript_guard.diagnostics import crashes

        recorded = crashes.record(exc, kind=crashes.GATE, name=name)
        hint = say("this is a bug in manuscript-guard, or a file it could not read; the "
                   "manuscript has not been checked by this gate")  # fmt: skip
        if recorded is not None:
            hint = say("{bug}; `manuscript-guard report-issue {record}` writes a report of it",
                       bug=hint, record=recorded.stem)  # fmt: skip
        return Report(
            (
                Finding(
                    gate=name,
                    code="gate-errored",
                    message=say("{gate} could not run: {error}: {why}", gate=name,
                                error=type(exc).__name__, why=str(exc)),
                    hint=hint,
                ),
            )
        )


def _printed(namespace) -> dict[str, str]:
    """Each value's printed form by its name, for a count of words."""
    from manuscript_guard.gates.journal import printed_values

    return printed_values(namespace)
