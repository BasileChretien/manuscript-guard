"""`review --report-check FILE.md`: a reviewer's report held to the works it cites.

The report is read as the audit reads a Markdown paper (`audit.audit`, `cited=True`): its
numbered reference list under a heading, each entry's DOIs and PMIDs, and each number in
brackets with the sentence it stands in (`auditing.cited`). A line of a block quote is left
out (`unquoted`): it holds the paper's words, as the skeleton quotes them, and the citations
in it are the paper's. A line opening on ">" under a line of the report's own goes on with
that paragraph, as pandoc reads it, and is the report's. It fails on

- a citation with no entry (`report-citation-no-entry`), and citations no list can hold
  (`report-citations-unread`: by author and year, or numbers with no numbered list);
- a cited work not looked up (`report-reference-not-looked-up`): every one without `--lookup`
  or in a dry run, and under it one no registry asked knows, or whose registries did not
  answer, or an entry with neither DOI nor PMID whose title Crossref did not match to one work;
  a work one registry knows and another did not answer about is a warning
  (`report-reference-partly-looked-up`), since what that one holds, a retraction among it, was
  not read;
- a cited work a registry marks retracted or withdrawn (`report-reference-retracted`);
- and what `passages` fails on.

What `--lookup` sends is the report's own works: each entry's DOI and PMID, an entry with
neither by its title's words, first author and year, as `audit --lookup` sends them; and each
cited work's PMID or DOI to Europe PMC. No sentence of the report. `--dry-run` lists it all and
sends nothing.
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard.findings import FAIL, INFO, WARN, Finding, cut
from manuscript_guard.reviewer_report import GATE
from manuscript_guard.reviewer_report import passages as passages_of
from manuscript_guard.said import in_turn, ours, say

#: A registry's word that the work is withdrawn from the record: a failure of the report.
RETRACTED = frozenset({"reference-retracted", "preprint-withdrawn"})
CONCERN = frozenset({"reference-under-concern"})


class RefusedError(Exception):
    """Why the report cannot be checked; nothing is."""


@dataclass
class Checked:
    """What the check found, and what it says besides: the counts, and in a dry run what
    would be sent."""

    findings: list[Finding] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    dry_run: bool = False

    @property
    def failed(self) -> bool:
        return any(finding.severity == FAIL for finding in self.findings)


def check_report(report: Path, passages: Path | None = None, *, lookup: bool = False,
                 dry_run: bool = False, cache: Path | None = None,
                 transport: Any = None) -> Checked:  # fmt: skip
    """Check `report`; raises `RefusedError` where it cannot be read. A dry run checks what
    a check without `--lookup` checks, each cited work not looked up, and says what
    `--lookup` would send."""
    if report.suffix.lower() not in (".md", ".markdown"):
        raise RefusedError(f"--report-check reads a Markdown report: {report.name} is not one")
    if not report.is_file():
        raise RefusedError(f"--report-check {report} does not exist")
    if passages is not None and not passages.is_file():
        raise RefusedError(f"--passages {passages} does not exist")
    from manuscript_guard.audit import read_text

    with read_report(report) as read:
        if not read.papers:
            raise RefusedError(f"--report-check {report} could not be read: "
                               + "; ".join(map(str, read.unreadable)))  # fmt: skip
        rows = read.cited.rows
        checked = Checked(dry_run=dry_run)
        text = read_text(report)
        checked.said += read_as_prose(text, citing_lines(text, rows))
        checked.findings += _unlisted(report, read)
        entries = _cited_entries(rows)
        sent = lookup and not dry_run
        unasked = "" if sent else say("a dry run sends nothing" if lookup else
                                      "the check ran without --lookup")  # fmt: skip
        if lookup and dry_run:
            checked.said += _would_send(read, rows, cache)
        looked, titles, abstracts = (_look_up(read, rows, cache, transport) if sent
                                     else ([], [], []))  # fmt: skip
    checked.findings += _references(report, entries, looked, titles, unasked)
    citing = _citing(rows, abstracts, sent, path=report, unasked=unasked)
    file = passages or passages_of.default_path(report)
    found, unreadable = passages_of.read_passages(file)
    checked.findings += unreadable + passages_of.check(citing, found, file)
    checked.said.append(_counts(rows, entries, looked, checked.findings, sent))
    return checked


# ----------------------------------------------------------------------- the report read

#: A line that opens on ">" after any spaces: a line of a block quote, however deep in a list
#: it stands, or else of a block of code, where it opens a block (`quoted_lines`).
_QUOTED = re.compile(r"[ \t]*>")
#: A line that, opening a block, is a heading or a rule, so that the next line opens one.
_OPENS_AND_ENDS = re.compile(r" {0,3}(?:#{1,6}(?:[ \t].*)?|(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}"
                             r"|(?:_[ \t]*){3,})")  # fmt: skip
#: A heading's underline, under a paragraph's first line.
_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
#: A code block's fence, which ends a paragraph above it and opens a block under it.
_FENCE = re.compile(r" {0,3}(?:`{3,}|~{3,})")
#: What the line above is, for `quoted_lines`: blank or none, one that ends its block, a
#: paragraph's first line, another of its lines, a quotation's.
_OPEN, _ENDED, _FIRST, _PARAGRAPH, _QUOTING = "open", "ended", "first", "paragraph", "quoting"


def quoted_lines(lines: list[str]) -> list[bool]:
    """For each of `lines`, whether it is a line of a block quote, as pandoc reads one
    (`blank_before_blockquote`): a line opening on ">" where a block opens, at the start,
    under a blank line, a heading, a rule or a fence, and each line opening on ">" after it
    up to a blank line. One under a paragraph's line goes on with that paragraph, a hard
    wrap's "> 0.05" in the reviewer's own sentence. A line without its ">" in a quotation
    is not one, nor one that opens on a list's marker."""
    found, above = [], _OPEN
    for line in lines:
        bare = line.rstrip("\r\n")
        marked = bool(_QUOTED.match(bare))
        above = _next(above, bare, marked)
        found.append(marked and above == _QUOTING)
    return found


def _next(above: str, bare: str, marked: bool) -> str:
    """What the line `bare`, opening on ">" if `marked`, is under a line that is `above`."""
    if not bare.strip():
        return _OPEN
    if above == _QUOTING or (marked and above in (_OPEN, _ENDED)):
        return _QUOTING
    if above in (_OPEN, _ENDED):
        return _ENDED if _OPENS_AND_ENDS.fullmatch(bare) or _FENCE.match(bare) else _FIRST
    if _FENCE.match(bare) or (above == _FIRST and _UNDERLINE.fullmatch(bare)):
        return _ENDED
    return _PARAGRAPH


def unquoted(text: str) -> str:
    """`text` with each line of a block quote left empty and every line in its place
    (`quoted_lines`). A quoted line holds the paper's words, as the skeleton quotes a
    finding's, and a number in brackets in it is the paper's citation, not the report's. A
    line ends at a line feed alone, as pandoc's and the audit's do."""
    lines = text.split("\n")
    return "\n".join(line[len(line.rstrip("\r")):] if quoted else line
                      for line, quoted in zip(lines, quoted_lines(lines), strict=True))  # fmt: skip


def citing_lines(text: str, rows: Iterable[Any]) -> set[int]:
    """The lines of `text` each citing sentence of `rows` stands on, from its own line to
    the one it ends on: a sentence goes on past a hard wrap that opens a line on ">" under
    the report's own (`claims.block_cuts`). A sentence the audit read in other words than
    the lines' (a comment taken out, say) stands on its own line alone."""
    lines = text.split("\n")
    return {at for row in rows for at in _spanned(lines, row.line, row.sentence)}


def _spanned(lines: list[str], first: int, sentence: str) -> range:
    """The lines from `first` that `sentence`, its words one space apart, stands on."""
    joined, ends = "", []
    for line in lines[first - 1:]:
        if not line.strip():
            break
        joined += " ".join(line.split()) + " "
        ends.append(len(joined))
        found = joined.find(sentence)
        if found >= 0:
            end = found + len(sentence)
            return range(first, first + next(n for n, at in enumerate(ends) if at >= end) + 1)
    return range(first, first + 1)


def read_as_prose(text: str, cited: set[int]) -> list[str]:
    """What is said of each line of `text` among `cited` that opens on ">" and is read as
    the report's, since it goes on with the paragraph above it."""
    lines = text.split("\n")
    return [f"line {at}: it opens on \">\" under a line of the report's own, so it is read "
            "as the report's, as pandoc reads it: a quotation of the paper needs a blank line "
            "above it"
            for at, (line, quoted) in enumerate(zip(lines, quoted_lines(lines), strict=True), 1)
            if at in cited and not quoted and _QUOTED.match(line)]  # fmt: skip


@contextmanager
def read_report(report: Path) -> Iterator[Any]:
    """The report as the audit reads a Markdown paper, its quoted lines left out
    (`unquoted`): a copy is read, which lasts as long as the `with`, and the rows' lines are
    the report's."""
    from manuscript_guard.audit import UnreadableText, audit, read_text

    try:
        text = read_text(report)
    except (UnreadableText, OSError) as exc:
        raise RefusedError(f"--report-check {report} could not be read: {exc}") from exc
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / report.name
        copy.write_text(unquoted(text), encoding="utf-8", newline="")
        yield audit([copy], None, cited=True)


# ------------------------------------------------------------------- citations and entries


def _unlisted(report: Path, read) -> list[Finding]:
    """A citation with no entry, citations no list can hold, and entries never cited."""
    found = [Finding(GATE, "report-citation-no-entry",
                     say("{citation}: {why}", citation=row.written, why=row.why), FAIL,
                     report, row.line, context=_shown(row.sentence),
                     hint="add the work to the References under that number, or cite the "
                     "entry that is there")
             for row in read.cited.rows if row.entry is None]  # fmt: skip
    unread = []
    if read.cited.author_year:
        unread.append(say("{count} by author and year", count=read.cited.author_year))
    if read.cited.pandoc:
        unread.append(say("{count} by citation key", count=read.cited.pandoc))
    unread += [note for _path, note in read.cited.notes]
    found += [Finding(GATE, "report-citations-unread",
                      say("citations not held to a list: {which}", which=said),
                      FAIL, report, hint="number the references under a References heading "
                      "and cite each by its number in brackets, [3]")
              for said in unread]  # fmt: skip
    found += [Finding(GATE, "report-entry-never-cited", problem.message, WARN, report,
                      problem.line, hint="cite it, or take it out of the References")
              for census in read.references for problem in census.problems
              if problem.code == "entry-never-cited"]  # fmt: skip
    return found


def _shown(text: str) -> str:
    return cut(" ".join(text.split()), 140)


def _cited_entries(rows: list) -> list:
    """Each entry a citation names, once, in the order cited."""
    seen: dict[tuple, Any] = {}
    for row in rows:
        if row.entry is not None:
            seen.setdefault((row.entry.line, row.entry.label), row.entry)
    return list(seen.values())


# ------------------------------------------------------------------------ the registries


def _would_send(read, rows: list, cache: Path | None) -> list[str]:
    """What `--lookup` would send, and that nothing was."""
    from manuscript_guard.auditing import cited
    from manuscript_guard.auditing.by_title import look_up_all

    looked, titles = look_up_all(read.references, dry_run=True, cache=cache)
    lines = ["what --lookup would send (the report's own works; no sentence of the report):"]
    lines += [f"  would ask {one.asked} ({one.entry.label})" for one in looked]
    lines += [f"  would ask {one.asked} ({one.entry.label})" for one in titles if one.asked]
    lines += [f"  would ask {one.asked} ({one.entry.label})"
              for one in cited.abstracts(rows, dry_run=True, cache=cache)]  # fmt: skip
    return [*lines, "a dry run: sent nothing"]


def _look_up(read, rows: list, cache: Path | None, transport: Any) -> tuple[list, list, list]:
    from manuscript_guard.auditing import cited
    from manuscript_guard.auditing.by_title import look_up_all

    looked, titles = look_up_all(read.references, cache=cache, transport=transport)
    return looked, titles, cited.abstracts(rows, cache=cache, transport=transport)


def _references(report: Path, entries: list, looked: list, titles: list,
                unasked: str) -> list[Finding]:  # fmt: skip
    """Each cited entry not looked up (every one, and why, where `unasked` says no registry
    was asked), retracted or withdrawn, under concern, or whose record says something else
    against it."""
    by_entry = {(one.entry.line, one.entry.label): one for one in looked}
    by_title = {(one.entry.line, one.entry.label): one for one in titles}
    found = []
    for entry in entries:
        key = (entry.line, entry.label)
        one = by_entry.get(key)
        why = _not_looked_up(one, by_title.get(key), unasked)
        if why:
            found.append(Finding(GATE, "report-reference-not-looked-up",
                                 say("{entry}: {why}", entry=entry.label, why=why),
                                 FAIL, report, entry.line, hint=_LOOK_UP_HINT))  # fmt: skip
        if one is None:
            continue
        found += [Finding(GATE, "report-reference-partly-looked-up",
                          say("{entry}: {problem}; another registry knows the work, and what "
                              "this one holds of it, a retraction among it, was not read",
                              entry=entry.label, problem=ours(problem.message)),
                          WARN, report, entry.line,
                          hint="run the check again once the registry answers")
                  for problem in one.problems
                  if not why and problem.code == "lookup-unanswered"]  # fmt: skip
        for problem in one.problems:
            if problem.code in RETRACTED:
                found.append(Finding(GATE, "report-reference-retracted", problem.message, FAIL,
                                     report, entry.line, hint="cite other evidence, or say in "
                                     "the sentence that the work was retracted"))  # fmt: skip
            elif problem.code in CONCERN:
                found.append(Finding(GATE, "report-reference-under-concern", problem.message,
                                     WARN, report, entry.line))  # fmt: skip
            elif problem.severity != INFO and problem.code != "lookup-unanswered":
                found.append(Finding(GATE, "report-reference-record",
                                     say("{code}: {problem}", code=problem.code,
                                         problem=ours(problem.message)), problem.severity,
                                     report, entry.line, hint=problem.hint))  # fmt: skip
    return found


_LOOK_UP_HINT = ("run `manuscript-guard review --report-check FILE.md --lookup --dry-run`, read "
                 "what it would send, then without --dry-run; give the entry its DOI or PMID")


def _not_looked_up(one, searched, unasked: str) -> str:
    """Why a cited entry was not looked up, or "" where a registry knows it."""
    if unasked:
        return say("not looked up: {why}", why=unasked)
    if one is not None and one.came and one.known:
        return ""
    if one is None:
        if searched is not None:
            from manuscript_guard.auditing.by_title import reason

            return say("it gives no DOI or PMID, and its title was not matched to one work "
                       "({why})", why=reason(searched, True))  # fmt: skip
        return say("it gives no DOI or PMID, and it was not looked up by its title")
    unanswered = [ours(p.message) for p in one.problems if p.code == "lookup-unanswered"]
    if unanswered:
        return say("the registries did not answer: {registries}", registries=in_turn(unanswered))
    return say("no registry asked knows it ({asked})", asked=one.asked)


# ------------------------------------------------------------------------- the passages


def _citing(rows: list, abstracts: list, lookup: bool, *, path: Path | None = None,
            unasked: str = "") -> list[passages_of.Citing]:  # fmt: skip
    """Each sentence and work it cites, at `path` where it is given, with the work's
    abstract where it was asked for, and else why it was not (`unasked`)."""
    by_entry = {(one.entry.line, one.entry.label): one for one in abstracts}
    citing = []
    for row in rows:
        if row.entry is None or row.entry.number is None:
            continue
        text, why = None, say("its abstract was not asked for ({why})",
                              why=unasked) if unasked else ""  # fmt: skip
        if lookup:
            one = by_entry.get((row.entry.line, row.entry.label))
            if one is None:
                text, why = "", say("the entry gives no DOI or PMID, so no abstract was asked "
                                    "for")  # fmt: skip
            elif one.answer.get("status") == "found" and one.answer.get("abstract"):
                text = str(one.answer["abstract"])
            elif one.answer.get("status") == "found":
                text, why = "", say("Europe PMC holds the work and no abstract")
            elif one.answer.get("status") == "absent":
                text, why = "", say("Europe PMC holds no work of this identifier, so no abstract")
            else:
                text, why = "", say(
                    "Europe PMC did not answer ({why}), so no abstract",
                    why=str(one.answer["why"]) if "why" in one.answer else
                    say("no reason given"))  # fmt: skip
        citing.append(passages_of.Citing(row.sentence, row.entry.number, path or row.path,
                                         row.line, text, why))  # fmt: skip
    return citing


def _counts(rows: list, entries: list, looked: list, findings: list[Finding],
            lookup: bool) -> str:  # fmt: skip
    known = sum(1 for one in looked if one.came and one.known)
    record = sum(1 for f in findings if f.code == "report-passage-record-only")
    failed = sum(1 for f in findings if f.severity == FAIL)
    return (f"{len(rows)} citation(s) of {len(entries)} work(s) read; "
            + (f"{known} known to a registry asked" if lookup else "none looked up")
            + f"; {record} resting on the bibliographic record only; {failed} failure(s)")
