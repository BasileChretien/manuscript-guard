"""Producing documents from manuscript source.

Everything here is regeneration. The .docx is never edited and never patched; it is thrown
away and rebuilt, which is what makes a stale number impossible rather than merely
unlikely.
"""

from typing import TYPE_CHECKING

from manuscript_guard._lazy import attribute_loader
from manuscript_guard.build.assemble import Assembled, assemble, find_figure, render_table

if TYPE_CHECKING:
    from manuscript_guard.build.document import (
        LIVE,
        OFFLINE,
        PLAIN,
        BuildError,
        BuildResult,
        MisreadError,
        build_document,
        ensure_zotero_lua,
    )
    from manuscript_guard.build.styles import FIGURE_CAPTION, reference_with
    from manuscript_guard.build.submission import (
        Pack,
        SubmissionError,
        assemble_pack,
        credit_statement,
        declarations,
        title_page,
    )

#: Each submodule and the names this package gives from it. One is imported when a name
#: of its own is first asked for, so a command that reads one gate imports one.
_HOMES: dict[str, tuple[str, ...]] = {
    "manuscript_guard.build.document": (
        "LIVE",
        "OFFLINE",
        "PLAIN",
        "BuildError",
        "BuildResult",
        "MisreadError",
        "build_document",
        "ensure_zotero_lua",
    ),
    "manuscript_guard.build.styles": ("FIGURE_CAPTION", "reference_with"),
    "manuscript_guard.build.submission": (
        "Pack",
        "SubmissionError",
        "assemble_pack",
        "credit_statement",
        "declarations",
        "title_page",
    ),
}

__getattr__ = attribute_loader(__name__, globals(), _HOMES)

__all__ = [
    "FIGURE_CAPTION",
    "LIVE",
    "OFFLINE",
    "PLAIN",
    "Assembled",
    "BuildError",
    "BuildResult",
    "MisreadError",
    "Pack",
    "SubmissionError",
    "assemble",
    "assemble_pack",
    "build_document",
    "credit_statement",
    "declarations",
    "ensure_zotero_lua",
    "find_figure",
    "reference_with",
    "render_table",
    "title_page",
]
