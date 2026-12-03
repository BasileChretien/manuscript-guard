"""What one build's `audit` reads of one PDF, as JSON: `tools/reading.py` runs it with the
build's own Python under `-I`, so it imports the build and nothing beside it.

    <build's python> -I -X utf8 tools/reading_probe.py paper.pdf

`audit --json` gives its findings and not what it read, so the reading is asked of the same
functions `audit` asks (`audit._read_pdf`, `auditing.by_title`, `auditing.gates`,
`auditing.displays`). They are not a promise: a build that has one no more says so under
`missing`, and what it would have given is null rather than nothing read.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


def _reference_list(path: Path) -> dict:
    """The PDF read as `audit` reads it: its headings, its reference lists and their census."""
    from manuscript_guard import audit
    from manuscript_guard.auditing import by_title
    from manuscript_guard.auditing.references import UNTOLD, markers_in

    report = audit.AuditReport(papers=(path,))
    sources: list = []
    audit._read_pdf(report, sources, path)
    if report.unreadable:
        return {"unreadable": report.unreadable}
    pdf, census = report.pdfs[path], report.references[0]
    lines = pdf.text.split("\n")
    told = census.style != UNTOLD and not census.note
    hidden = sources[0].hidden
    return {
        "reader": pdf.reader,
        "headings": [title for _line, title in pdf.headings],
        "placed": pdf.placed is not None,
        "list": "\n".join(line for start, end in audit.pdf_spans(pdf)
                          for line in lines[start + 1:end]),
        "note": census.note,
        "style": census.style,
        "untold": census.untold,
        "untold_lines": _at_line(lines, census.untold),
        "entries": [_entry(one, census, by_title) for one in census.entries] if told else [],
        "dois": sorted({doi for one in census.entries for doi in one.dois}),
        "pmids": sorted({pmid for one in census.entries for pmid in one.pmids}),
        "unsent": [said for _line, said in census.unsent],
        "cited": sorted({number for _at, _said, numbers in
                         markers_in(hidden, audit._intervals(sources[0].scanned))
                         for number in numbers}),
    }  # fmt: skip


def _at_line(lines: list[str], untold: str) -> list[str]:
    """The line a number skipped is reported at, "at line 1126", and the line before it."""
    found = re.search(r"at line (\d+)", untold)
    if found is None or not 1 < int(found.group(1)) <= len(lines):
        return []
    at = int(found.group(1)) - 1
    return [lines[at - 1], lines[at]]


def _entry(entry: Any, census: Any, by_title: Any) -> dict:
    """An entry told apart, and what its title would be looked up by, whatever identifiers it
    holds: `audit --lookup` asks by title only where it holds none."""
    text = by_title._text(entry, census.style)
    kind = by_title.sort(text).kind
    said = by_title.cited(text) if kind in by_title.SEARCHED else None
    return {
        "number": entry.number, "text": entry.text, "dois": list(entry.dois),
        "pmids": list(entry.pmids), "held_back": entry.held_back, "kind": kind,
        "title": said.title if said else None, "titles": list(said.titles) if said else [],
        "family": said.family if said else None, "year": said.year if said else None,
    }  # fmt: skip


def _displays(path: Path) -> dict:
    """The legends G2 reads: the tables and figures of the main text, as `audit` stages a PDF
    for it; `unread` says why none was, where the lines were not rebuilt into paragraphs."""
    from manuscript_guard.auditing import displays, gates

    staged = gates._staged_pdf(path, paragraphs=True)
    if staged.placer is None:
        return {"unread": staged.read or displays.UNREBUILT, "legends": []}
    legends = [one for text in staged.files.values()
               for one in displays._read(text, path)[0] if not one.supplementary]  # fmt: skip
    return {"unread": "", "legends": sorted({(one.kind, one.number) for one in legends})}


def _names() -> list[str]:
    from manuscript_guard.auditing.pdf import HEADINGS, NUMBERED_ONLY

    return sorted({*HEADINGS, *NUMBERED_ONLY})


def probe(path: Path) -> dict:
    """Everything read of one PDF, each part apart from the others' failures."""
    import manuscript_guard

    said: dict = {"version": manuscript_guard.__version__, "missing": []}
    for name, read in (("reference_list", lambda: _reference_list(path)),
                       ("displays", lambda: _displays(path)), ("names", _names)):
        try:
            said[name] = read()
        except (ImportError, AttributeError, TypeError) as exc:
            said[name] = None
            said["missing"].append(f"{name}: {type(exc).__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001 - one part's crash is said, and the rest read
            said[name] = None
            said["missing"].append(f"{name} crashed: {type(exc).__name__}: {exc}")
    return said


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(json.dumps(probe(Path(sys.argv[1])), ensure_ascii=False))
