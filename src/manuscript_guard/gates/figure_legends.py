"""The legend each figure of the manuscript has, by the file the figure is.

In Markdown it is the paragraph under the figure that opens with its number, "**Figure 1.** ...",
as G4 counts its words (`figure_files._legend_after`), or for an image, where it has no such
paragraph, the image's own description, which pandoc prints as its caption. In LaTeX it is the
caption of the float that holds the figure, where the float holds one figure and one caption: of
two, which caption is of which figure is not guessed at.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_text
from manuscript_guard.contracts.project import Project


@dataclass(frozen=True)
class Legend:
    """A legend as it is written, its bindings as `{{...}}`, and the file and line it is at."""

    text: str
    path: Path
    line: int


#: A figure as its folder and its name with no suffix, since its exports in several formats are
#: one figure (`figure_review.choose`).
Named = tuple[Path, str]


def named(path: Path) -> Named:
    return path.resolve().parent, path.stem


def legends(project: Project) -> dict[Named, Legend]:
    """The legend of each figure the manuscript places; the first, where it is placed twice."""
    from manuscript_guard.text.reader import LATEX, manuscript_format

    manuscript = project.path("manuscript")
    if not manuscript.is_dir():
        return {}
    read = _latex if manuscript_format(manuscript) == LATEX else _markdown
    found: dict[Named, Legend] = {}
    for figure, legend in read(project, manuscript):
        found.setdefault(figure, legend)
    return found


def _markdown(project: Project, manuscript: Path) -> Iterator[tuple[Named, Legend]]:
    from manuscript_guard.gates.figure_files import _legend_after
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.gates.placed_figures import images_in, picture_elsewhere
    from manuscript_guard.text.masking import blank_comments
    from manuscript_guard.text.placeholders import parse

    figures = project.path("figures").resolve()
    for path in source_files(manuscript):
        try:
            text = blank_comments(read_text(path))
        except (ContractError, OSError):
            continue  # a file that cannot be read is named by the check that reads it
        placed = [(one.start, one.end, (figures, one.key), "") for one in parse(text)[0]
                  if one.namespace == "figure"]  # fmt: skip
        # pandoc looks for an image from the project's root. One on another computer is never
        # looked for, and `check` says it is there (`figure-on-another-computer`).
        placed += [(one.start, one.end, named(project.root / one.target), one.described)
                   for one in images_in(text)
                   if not picture_elsewhere(one.target, project.root)]  # fmt: skip
        for start, end, figure, described in sorted(placed, key=lambda one: one[0]):
            under = _legend_after(text, end)
            legend = under or described
            if legend.strip():
                at = start if under is None else text.index(under, end)
                line = text.count("\n", 0, at) + 1
                yield figure, Legend(" ".join(legend.split()), path, line)


def _latex(project: Project, manuscript: Path) -> Iterator[tuple[Named, Legend]]:
    from manuscript_guard.gates.placed_figures import (
        _included_at,
        graphics_folders,
        resolve_graphic,
    )
    from manuscript_guard.text.latex.printed import captions_in
    from manuscript_guard.text.latex.structure import ENTRY, SUPPLEMENT_ENTRY, read_document
    from manuscript_guard.text.latex.views import bindings

    figures = project.path("figures").resolve()
    for supplementary in (False, True):
        entry = SUPPLEMENT_ENTRY if supplementary else ENTRY
        try:
            document = read_document(manuscript, supplementary=supplementary)
        except (ContractError, OSError):
            continue
        tree = [one for one in document.sources if not one.loose]
        folders = graphics_folders(one.text for one in tree)
        sources = [one for one in tree if not one.path.lower().endswith(".sty")]
        captions = captions_in(sources)
        for source in sources:
            placed = [(one.start, (figures, one.key)) for one in bindings(source)[0]
                      if one.namespace == "figure"]  # fmt: skip
            for at, written in _included_at(source):
                file = resolve_graphic(manuscript, entry, source.imported, folders, written)
                if file is not None:
                    placed.append((at, named(file)))
            for start, end in source.reading.figures:
                first, last = (source.text.count("\n", 0, at) + 1 for at in (start, end))
                inside = {figure for at, figure in placed if start <= at < end}
                said = [(line, text) for path, line, text in captions
                        if path == source.path and first <= line <= last]  # fmt: skip
                if len(inside) == 1 and len(said) == 1:
                    line, text = said[0]
                    yield inside.pop(), Legend(" ".join(text.split()),
                                               manuscript / source.path, line)  # fmt: skip


__all__ = ["Legend", "Named", "legends", "named"]
