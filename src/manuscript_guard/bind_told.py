"""The numbers nothing accounts for and what `bind` writes in their place, for a program to read:
`bind --json`.

It says what `bind` prints: each number, or with `--pointers` each typed pointer to a table or a
figure, where it stands, the bindings that read the same, and the one `bind --apply` puts there.
`files` is each file as it reads with those in it, which is what `--apply` writes with the same
`--only`. Its schema is `contracts/schemas/bind.schema.json`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from manuscript_guard.binding import Unbound, rewritten
from manuscript_guard.columns import Lines, columns
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding
from manuscript_guard.text_files import TextFiles

SCHEMA = "manuscript-guard/bind/1"


def document(project: Project, items: list[Unbound], chosen: list[Unbound], found: TextFiles, *,
             applying: bool, pointers: bool) -> dict[str, Any]:  # fmt: skip
    """What `bind` found, `items`, and what putting the bindings of `chosen` in their place
    changes; with `applying`, once it is written. A place is one of the text as it stood."""
    texts, applied = rewritten(chosen)
    taken = {(item.path, item.start) for item, _binding in applied}
    typed = _typed(project, items, taken)
    if applying:
        found.write({path: text.encode("utf-8") for path, text in texts.items()})
    else:
        # Of a file saved since it was found, the text would not be the digest's.
        found.unchanged()
    left = 0 if pointers else sum(not one["taken"] for one in typed) if applying else len(typed)
    return {
        "schema": SCHEMA,
        "ok": not left,
        "applied": applying,
        "pointers": pointers,
        "files": found.told(texts),
        "typed": typed,
    }


def as_json(said: dict[str, Any]) -> str:
    """What `bind --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(said, indent=2, ensure_ascii=True)


def _typed(project: Project, items: Iterable[Unbound],
           taken: set[tuple[Path, int]]) -> list[dict[str, Any]]:  # fmt: skip
    lines: dict[Path, Lines] = {}
    said = []
    for item in items:
        if item.path not in lines:
            lines[item.path] = Lines(read_text(item.path))
        # Counted as a finding's are, so that the two never point at two places.
        first, last = columns(
            Finding("", "", "", path=item.path, line=item.line, span=(item.start, item.end)),
            lines[item.path])  # fmt: skip
        inside = item.path.is_relative_to(project.root)
        said.append({
            "file": (item.path.relative_to(project.root) if inside else item.path).as_posix(),
            "line": item.line, "col": first, "last_col": last, "text": item.text,
            "binding": None if item.certain is None else item.binding(item.certain),
            "taken": (item.path, item.start) in taken,
            "candidates": [{"key": key, "binding": item.binding(key)} for key in item.candidates],
            "why_not": item.not_offered or None,
            "hint": item.hint,
        })  # fmt: skip
    return said
