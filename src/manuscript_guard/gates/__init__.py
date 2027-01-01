"""The gates.

Every gate is a pure function from loaded contracts to a `Report`. None of them prints,
exits, or reads configuration of its own, which is what lets the same code back the CLI, a
git hook and a CI job without any of the three disagreeing about the verdict.
"""

from typing import TYPE_CHECKING

from manuscript_guard._lazy import attribute_loader

if TYPE_CHECKING:
    from manuscript_guard.gates.ai_use import check_ai_use
    from manuscript_guard.gates.bound_comparisons import check_bound_comparisons
    from manuscript_guard.gates.bound_units import check_bound_units
    from manuscript_guard.gates.citations import check_citations, sync_bib
    from manuscript_guard.gates.consistency import check_consistency
    from manuscript_guard.gates.covering_letter import check_covering_letter
    from manuscript_guard.gates.datasets import check_datasets
    from manuscript_guard.gates.design import check_design
    from manuscript_guard.gates.figure_review import check_figure_reviews, review_path
    from manuscript_guard.gates.figure_source import check_figure_source
    from manuscript_guard.gates.figures import check_figures, content_digest
    from manuscript_guard.gates.freshness import check_freshness
    from manuscript_guard.gates.interpretation import check_interpretation
    from manuscript_guard.gates.journal import check_journal
    from manuscript_guard.gates.journal_boxes import check_boxes
    from manuscript_guard.gates.language import check_language
    from manuscript_guard.gates.literature import check_literature_chain
    from manuscript_guard.gates.main_document import check_main_document
    from manuscript_guard.gates.methods import check_methods, reconcile
    from manuscript_guard.gates.models import check_models
    from manuscript_guard.gates.numbers import check_numbers, source_files
    from manuscript_guard.gates.pack import check_pack
    from manuscript_guard.gates.passages import check_passages
    from manuscript_guard.gates.quotations import check_prose_quotations
    from manuscript_guard.gates.recomputed import check_recomputed
    from manuscript_guard.gates.recycling import check_recycling
    from manuscript_guard.gates.relations import check_relations
    from manuscript_guard.gates.reported import check_reported
    from manuscript_guard.gates.reporting import (
        available_checklists,
        check_reporting,
        scaffold_completion,
    )
    from manuscript_guard.gates.review import (
        check_review,
        manuscript_digest,
        open_panel,
        panels,
    )
    from manuscript_guard.gates.revision import check_revision, rounds
    from manuscript_guard.gates.weak_sources import check_weak_sources
    from manuscript_guard.gates.writing import check_writing

#: Each submodule and the names this package gives from it. One is imported when a name
#: of its own is first asked for, so a command that reads one gate imports one.
_HOMES: dict[str, tuple[str, ...]] = {
    "manuscript_guard.gates.ai_use": ("check_ai_use",),
    "manuscript_guard.gates.bound_comparisons": ("check_bound_comparisons",),
    "manuscript_guard.gates.bound_units": ("check_bound_units",),
    "manuscript_guard.gates.citations": ("check_citations", "sync_bib"),
    "manuscript_guard.gates.consistency": ("check_consistency",),
    "manuscript_guard.gates.datasets": ("check_datasets",),
    "manuscript_guard.gates.design": ("check_design",),
    "manuscript_guard.gates.figure_review": ("check_figure_reviews", "review_path"),
    "manuscript_guard.gates.figure_source": ("check_figure_source",),
    "manuscript_guard.gates.figures": ("check_figures", "content_digest"),
    "manuscript_guard.gates.freshness": ("check_freshness",),
    "manuscript_guard.gates.interpretation": ("check_interpretation",),
    "manuscript_guard.gates.journal": ("check_journal",),
    "manuscript_guard.gates.journal_boxes": ("check_boxes",),
    "manuscript_guard.gates.language": ("check_language",),
    "manuscript_guard.gates.literature": ("check_literature_chain",),
    "manuscript_guard.gates.main_document": ("check_main_document",),
    "manuscript_guard.gates.methods": ("check_methods", "reconcile"),
    "manuscript_guard.gates.models": ("check_models",),
    "manuscript_guard.gates.numbers": ("check_numbers", "source_files"),
    "manuscript_guard.gates.covering_letter": ("check_covering_letter",),
    "manuscript_guard.gates.pack": ("check_pack",),
    "manuscript_guard.gates.passages": ("check_passages",),
    "manuscript_guard.gates.quotations": ("check_prose_quotations",),
    "manuscript_guard.gates.recomputed": ("check_recomputed",),
    "manuscript_guard.gates.recycling": ("check_recycling",),
    "manuscript_guard.gates.relations": ("check_relations",),
    "manuscript_guard.gates.reported": ("check_reported",),
    "manuscript_guard.gates.reporting": (
        "available_checklists",
        "check_reporting",
        "scaffold_completion",
    ),
    "manuscript_guard.gates.review": ("check_review", "manuscript_digest", "open_panel", "panels"),
    "manuscript_guard.gates.revision": ("check_revision", "rounds"),
    "manuscript_guard.gates.weak_sources": ("check_weak_sources",),
    "manuscript_guard.gates.writing": ("check_writing",),
}

__getattr__ = attribute_loader(__name__, globals(), _HOMES)

GATES = {
    "G1": "results freshness",
    "G2": "number classification and coverage",
    "G3": "figure sources, rendered figures, their alternative text and their colours",
    "G4": "journal guidelines",
    "G5": "reporting checklist completeness",
    "G6": "signs of machine-written prose",
    "G7": "citation integrity",
    "G8": "cross-artefact consistency",
    "G9": "the Methods still describe the code",
    "G10": "figures have a current review",
    "G11": "the manuscript has been reviewed by a recorded panel",
    "G12": "there was an analysis plan before there was an analysis",
    "G13": "the response to the reviewers answers every point, and its claims hold",
    "G14": "abbreviations are defined once, one term is kept for one thing, the "
    "spelling is one English and the notation is one; prose in a script the gates do not "
    "read is said",
    "G15": "each model is the model its variables call for, each mean and SD the summary "
    "their variable calls for, and the Methods name the model fitted",
    "G16": "the data were held to the data dictionary, and the paper says what they held",
}

__all__ = [
    "check_models",
    "check_recomputed",
    "check_recycling",
    "check_revision",
    "rounds",
    "GATES",
    "check_ai_use",
    "check_bound_comparisons",
    "check_bound_units",
    "check_citations",
    "check_passages",
    "check_weak_sources",
    "check_prose_quotations",
    "check_consistency",
    "check_datasets",
    "check_relations",
    "check_reported",
    "check_interpretation",
    "check_design",
    "check_figure_reviews",
    "check_figure_source",
    "check_figures",
    "available_checklists",
    "check_freshness",
    "check_journal",
    "check_boxes",
    "check_main_document",
    "check_language",
    "check_literature_chain",
    "check_methods",
    "check_numbers",
    "check_covering_letter",
    "check_pack",
    "reconcile",
    "check_reporting",
    "check_review",
    "check_writing",
    "manuscript_digest",
    "open_panel",
    "panels",
    "scaffold_completion",
    "content_digest",
    "review_path",
    "source_files",
    "sync_bib",
]
