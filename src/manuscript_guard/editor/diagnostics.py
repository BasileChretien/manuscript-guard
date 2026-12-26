"""Each finding of `check --json`, or of the reading while typing, as one diagnostic.

A finding goes on the file it names. One with no path, or whose path is a folder or no file,
goes on the first line of `paper.yaml`, with what it names at the start of its message
(`journal-profile-missing` has no path). The message is the finding's, then its hint on a line
of its own, as the CI annotation puts it; a question to the author starts "Question:".
Nothing here imports the protocol's types: a `Mark` is what the server turns into one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts.project import PAPER_FILE
from manuscript_guard.editor.positions import Span, span
from manuscript_guard.findings import FAIL, WARN

#: LSP's DiagnosticSeverity.
ERROR, WARNING, INFORMATION = 1, 2, 3

#: What a diagnostic's `source` says.
SOURCE = "manuscript-guard"


@dataclass(frozen=True)
class Mark:
    """One finding, placed: the file it goes on, where, how severe, and what it says."""

    path: Path
    span: Span
    severity: int
    code: str
    message: str
    #: The finding's key, which a later quick fix can name it by.
    key: str | None
    gate: str
    #: What answers it, as `check --json` says it, or None.
    route: dict | None = None


def severity(finding: dict) -> int:
    """A failure is an Error, a warning a Warning, and anything else Information."""
    if finding.get("question"):
        return INFORMATION
    return {FAIL: ERROR, WARN: WARNING}.get(str(finding.get("severity")), INFORMATION)


def message(finding: dict) -> str:
    said = str(finding.get("message") or "")
    if finding.get("question"):
        said = f"Question: {said}"
    hint = finding.get("hint")
    return f"{said}\n{hint}" if hint else said


def target(finding: dict, root: Path) -> tuple[Path, str]:
    """The file a finding goes on, and what its message is to start with: `paper.yaml` and
    the folder or file it names, where it names no file there is."""
    raw = finding.get("path")
    if not raw:
        return root / PAPER_FILE, ""
    path = Path(str(raw))
    if not path.is_absolute():
        path = root / path
    if path.is_file():
        return path, ""
    try:
        named = path.relative_to(root).as_posix()
    except ValueError:
        named = path.as_posix()
    return root / PAPER_FILE, f"{named}{'/' if path.is_dir() else ''}: "


def as_the_editor_counts(finding: dict) -> dict:
    """A finding of `check` on the first line of a file saved with a byte-order mark, with its
    columns as the editor counts them: `check` reads the mark as the line's first character, and
    the editor leaves it out. One to the left, never before the first character. The reading
    while typing reads the editor's text, and its columns stand as they are."""
    if finding.get("line") != 1:
        return finding
    return {**finding, **{name: max(finding[name] - 1, 1) for name in ("col", "last_col")
                          if isinstance(finding.get(name), int)}}  # fmt: skip


def mark(
    finding: dict, root: Path, lines_of: Callable[[Path], list[str]], encoding: str
) -> Mark:
    """`finding` placed in the lines `lines_of` gives for its file, its columns already as
    the editor counts them."""
    path, named = target(finding, root)
    on_file = not named
    line = finding.get("line") if on_file else None
    col, last = (finding.get("col"), finding.get("last_col")) if on_file else (None, None)
    return Mark(
        path=path,
        span=span(lines_of(path), line, col, encoding, last),
        severity=severity(finding),
        code=str(finding.get("code") or ""),
        message=named + message(finding),
        key=finding.get("key"),
        gate=str(finding.get("gate") or ""),
        route=finding.get("route"),
    )
