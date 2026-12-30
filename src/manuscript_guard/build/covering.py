"""The covering letter as it is sent: in text, and as a Word document.

Both have every binding filled in, as the paper does. The Word document is made as the letter to
the reviewers is (`response.py`): what pandoc would leave out is printed as it was typed, and a
citation prints its authors and its year, with the works it cites at the end. It is for the editor,
who knows the authors, so it is not held to blind review as the paper and that letter are.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import covering_letter
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Report

NAME = "covering-letter"
DOCUMENT = f"{NAME}.docx"
TEXT = f"{NAME}.md"


@dataclass(frozen=True)
class Made:
    """The Word file, what is found of it, which where it fails keeps it from being sent, and the
    works it cites that the library has no entry for, whose citations are printed as typed."""

    path: Path
    report: Report
    unknown: tuple[str, ...]


def text(project: Project) -> str | None:
    """The letter of the next submission as it is sent, or None where there is none: each binding
    filled in, and the remarks the authors wrote to one another in it left out."""
    from manuscript_guard.gates.revision import displays
    from manuscript_guard.text.placeholders import substitute

    letter = covering_letter.of(project)
    if letter is None or not letter.path.is_file():
        return None
    return substitute(_without_remarks(read_text(letter.path)), displays(project))


def _without_remarks(text: str) -> str:
    from manuscript_guard.text.masking import fenced_blocks, html_comments

    kept, at = [], 0
    for start, end in html_comments(text, fenced_blocks(text)):
        kept.append(text[at:start])
        at = end
    said = "".join([*kept, text[at:]])
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", said) if kept else said


def word(project: Project, said: str) -> Made:
    """Write `said`, the letter as `text` gives it, in the build folder. `BuildError` where pandoc
    is not here or refuses, where the letter places a picture that would be fetched, and where
    Word holds the file open."""
    from manuscript_guard.build import document, response
    from manuscript_guard.build.elsewhere import refuse_elsewhere
    from manuscript_guard.build.hidden_text import check_hidden_text
    from manuscript_guard.gates.citations import bib_keys

    program, output = document.pandoc(), project.path("build") / DOCUMENT
    document.refuse_held_open(output)
    refuse_elsewhere(said, project.root.resolve(), program, offline=True)
    answers = response._Answers(bib_keys(project), under=0)
    blocks = answers.kept(response._asked(program, said, "the covering letter")["blocks"])
    warned = response.in_word(project, program, output, blocks, answers)
    return Made(output, warned.merge(check_hidden_text(output)), tuple(sorted(answers.unknown)))
