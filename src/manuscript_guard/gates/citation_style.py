"""G4: the journal's citation style is the one every build formats with.

The profile names the journal's style (`references: {csl: ...}`). A live build hands it to
Zotero; an offline build uses the copy `manuscript-guard style` keeps in the project. Where
there is no copy, or the copy is not what was fetched, the offline build formats in pandoc's
default style, and the document a co-author or CI builds looks like no journal's. And a style
that numbers its citations, for a journal the profile says does not (or the other way
round), is a profile with one of the two wrong. Each is a warning, read offline.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.journal_style import (
    NUMERIC,
    changed,
    is_file_name,
    profile_style,
    read_record,
    record_path,
    style_name,
)
from manuscript_guard.said import say

GATE = "G4"
#: How a style formats its citations, as CSL names it, in words a translation may change.
_FORMATS = {
    "numeric": say("numeric"),
    "author-date": say("author-date"),
    "author": say("author"),
    "note": say("note"),
    "label": say("label"),
}


def _finding(code: str, message: str, hint: str, path: Path) -> Report:
    return Report((Finding(GATE, code, message, severity=WARN, path=path, hint=hint),))


def check_style(project: Project, document: dict, path: Path) -> Report:
    named = profile_style(document)
    if not named:
        return Report()
    name = style_name(named)
    if name is None:
        return _finding(
            "journal-style-not-stored",
            say(
                "the profile names the citation style {style}, which is not a name of the CSL "
                "style repository; a name with `.csl` is a file's, and the repository's has none, "
                "so an offline build formats citations in pandoc's default style"
                if is_file_name(named)
                else "the profile names the citation style {style}, which is not a name of the "
                "CSL style repository, so an offline build formats citations in pandoc's default "
                "style",
                style=repr(named),
            ),
            "name the style as the repository does (`the-lancet`, or its zotero.org/styles "
            "URL) and run `manuscript-guard style`, or build with `--csl FILE`",
            path,
        )
    record = read_record(project, name)
    if record is None:
        return _finding(
            "journal-style-not-stored",
            say(
                "the profile names the citation style {style}, and the project holds no copy of "
                "it, so an offline build formats citations in pandoc's default style",
                style=name,
            ),
            "run `manuscript-guard style` to fetch it from the CSL style repository once",
            path,
        )
    report = Report()
    wrong = changed(project, record)
    if wrong:
        report = report.merge(
            _finding(
                "journal-style-changed",
                say(
                    "the stored citation style {style} is not as it was fetched on {day}: "
                    "{files}; an offline build does not use it, and formats citations in pandoc's "
                    "default style",
                    style=name,
                    day=record["retrieved_on"],
                    files=wrong,
                ),
                "run `manuscript-guard style --again` to fetch it again; a style you changed "
                "on purpose is passed by hand, with `--csl FILE`",
                record_path(project, name),
            )
        )
    numbered = (document.get("references") or {}).get("numbered")
    found = record.get("citation_format")
    if isinstance(numbered, bool) and found and numbered != (found == NUMERIC):
        report = report.merge(
            _finding(
                "journal-style-format",
                say(
                    "the profile says citations are numbered, and the style {style} formats them "
                    "{format}"
                    if numbered
                    else "the profile says citations are not numbered, and the style {style} "
                    "formats them {format}",
                    style=name,
                    format=_FORMATS.get(found, found),
                ),
                "one of the two is wrong: read the journal's instructions again, and correct "
                "`numbered:` or `csl:` in the profile",
                path,
            )
        )
    return report


__all__ = ["check_style"]
