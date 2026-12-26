"""The reading while the author types: G2's pass over the unsaved text of one Markdown file.

It is G2's own pass (`gates.numbers_file.pass_over`) and not the after-edit hook's reading,
which classifies each number by itself: G2 judges a number under the headings above it, so
`p < 0.05` under Methods is a threshold and the same characters in Results a finding. Its
findings go through the stage policy as `check`'s do, at the stage `check` resolves.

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
from manuscript_guard.gates.numbers import _is_latex, _markdown_read, source_files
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
    stage, and the Markdown files G2 reads, by `key`, as `check` names them."""

    reading: Reading
    stage: str
    files: dict[str, Path]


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
    files = {} if _is_latex(project) else {key(path): path for path in source_files(folder)}
    reading = reading_for(project, namespace, literature)
    return Settings(results, Loaded(reading, stage, files), literature=cited)


def read_unsaved(loaded: Loaded, path: Path, text: str) -> list[dict]:
    """The findings of G2's pass over `text`, the unsaved text of the manuscript file at
    `path`, held to the stage, in the form `check --json` gives them, their columns in
    `text`."""
    one = pass_over(loaded.reading, _markdown_read(path, text))
    staged, _ = apply_stage(one.report, loaded.stage)
    found = list(staged.findings)
    return keyed_json([one.keyed() for one in found], as_json(found, lambda _path: text))
