"""The reading while the author types: G2's pass over the unsaved text of one file.

It is G2's own pass (`gates.numbers_file.pass_over`) and not the after-edit hook's reading,
which classifies each number by itself: G2 judges a number under the headings above it, so
`p < 0.05` under Methods is a threshold and the same characters in Results a finding. Its
findings go through the stage policy as `check`'s do, at the stage `check` resolves.

A LaTeX file is read in its document, as `check` reads it: a file is under the headings its
`\\input` stands under, and one file defines what another uses. So the whole document is read
again, the text typed in the place of the file's, and every other file as it is saved. Where the
reader stops, at an environment that is not closed yet for one, nothing after it is read: that is
said here too, as `check` says it (`BUILD`), since the findings after it go at that moment and
an empty list would say that there are none.

What it reads besides the text is loaded at the moments the design names: when the server
first sees a project, when a check run ends, and when a watched file changes. Where the front
end runs the check itself, no run of the server's ends: it is loaded at each save instead. While
`paper.yaml` does not read, or names a stage the tool does not know, there is no reading.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.columns import as_json
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.findings import Report
from manuscript_guard.gates.numbers import (
    _is_latex,
    _latex_read,
    _markdown_read,
    is_supplementary,
    source_files,
)
from manuscript_guard.gates.numbers_file import Reading, pass_over, reading_for
from manuscript_guard.keys import keyed_json
from manuscript_guard.policy import apply_stage, resolve_stage


def key(path: Path | str) -> str:
    """One spelling of a file, whichever way an editor or `check` wrote it: through a link, a
    mapped drive or another case, it is the file the path leads to, as `find_root` reads it."""
    try:
        return os.path.normcase(str(Path(path).resolve()))
    except (OSError, RuntimeError):  # a path the system cannot follow is taken as written
        return os.path.normcase(os.path.abspath(str(path)))


@dataclass(frozen=True)
class Loaded:
    """What the reading while typing takes from a project: G2's reading of its numbers, the
    stage, and the files of the paper's text, by `key`, as `check` names them: the Markdown
    files G2 reads, or every `.tex` and `.sty` file of a LaTeX manuscript, whose folder
    `latex` then is."""

    reading: Reading
    stage: str
    files: dict[str, Path]
    latex: Path | None = None


@dataclass(frozen=True)
class Settings:
    """What the server takes from `paper.yaml`: the results and the literature folder to watch,
    where it parses, and the reading while typing, where it also reads and names a known stage;
    or why not."""

    results: Path | None
    loaded: Loaded | None
    said: str = ""
    literature: Path | None = None


def load(root: Path) -> Settings:
    """The project at `root` as the reading while typing needs it, read now."""
    try:
        project, _ = load_project(root)
    except ContractError as exc:
        return Settings(None, None, str(exc))
    results, cited = project.path("results"), project.path("literature")
    try:
        stage = resolve_stage(project, None, False)
        namespace, _results, literature, _ = load_namespace(project)
    except ContractError as exc:
        return Settings(results, None, str(exc), cited)
    folder = project.path("manuscript")
    latex = folder if _is_latex(project) else None
    paths = [path for glob in (("*.md",) if latex is None else ("*.tex", "*.sty"))
             for path in source_files(folder, glob=glob)]  # fmt: skip
    reading = reading_for(project, namespace, literature)
    loaded = Loaded(reading, stage, {key(path): path for path in paths}, latex)
    return Settings(results, loaded, literature=cited)


def read_unsaved(loaded: Loaded, path: Path, text: str) -> list[dict] | None:
    """The findings of G2's pass over `text`, the unsaved text of the manuscript file at
    `path`, held to the stage, in the form `check --json` gives them, their columns in
    `text`; of a LaTeX file, what stops its reader too. None where the paper as it is now does
    not read the file, one a journal's class inputs for instance."""
    if loaded.latex is None:
        report: Report | None = pass_over(loaded.reading, _markdown_read(path, text)).report
    else:
        # Line endings as the files are read with (`read_text`): a key is made of the words.
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        report = _latex_report(loaded.reading, loaded.latex, path, text)
    if report is None:
        return None
    staged, _ = apply_stage(report, loaded.stage)
    found = list(staged.findings)
    return keyed_json([one.keyed() for one in found], as_json(found, lambda _path: text))


def _latex_report(reading: Reading, folder: Path, path: Path, text: str) -> Report | None:
    """What stops the reader in the LaTeX file at `path`, holding `text`, and G2's pass over it."""
    from manuscript_guard.build.latex_check import refusals_said
    from manuscript_guard.text.latex import structure, views

    supplementary = is_supplementary(folder, path)
    document = structure.read_document(folder, supplementary=supplementary, typed={path: text})
    said = refusals_said(document, folder, supplementary=supplementary)
    stops = Report(tuple(one for one in said if one.path == path))
    name = path.relative_to(folder).as_posix()
    source = next((one for one in document.sources if one.path == name), None)
    if source is None:  # another document, which is said, or no file of the paper's text
        return stops if stops.findings else None
    return stops.merge(pass_over(reading, _latex_read(views.file(folder, source))).report)
