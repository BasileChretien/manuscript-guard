"""The comparison of two versions, run and reported, as text and as JSON.

v2 is audited as `audit` audits a paper with no outputs (`audit.audit`, G6 and G14 through
`auditing.gates.run_gates`), and so is v1, the same way. Each finding of v2's audit is marked
"stood in v1" where v1's audit gave a finding of the same gate and code that says the same,
word for word and number for number, the lines and files it names included, and "new in v2"
where it gave none: a finding on a line nobody touched can come from a change elsewhere, a
number of the Abstract that the Results no longer hold, and a finding that says only where
its problem is, a stray fence at line 50, is another finding than one at line 10. So one
whose line moved reads as new in v2, which sends the reader to read it (DESIGN.md, Known
gaps). Two alike in v2 and one in v1 are one of each.

The JSON is the audit's: `ok`, `counts`, and `findings`, each in the shape `check --json` gives
one, with its section and its mark. Nothing here is counted by `--strict` (decision 8 of the
editor and referee layer), so `ok` is true wherever the comparison ran.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.auditing.draft_word import not_the_draft_s
from manuscript_guard.auditing.progress import step
from manuscript_guard.auditing.report import Item, about, placed
from manuscript_guard.comparing import differences, letters
from manuscript_guard.comparing.commands import left_out_said
from manuscript_guard.comparing.differences import GATE
from manuscript_guard.comparing.versions import Version, read_version
from manuscript_guard.findings import INFO, lines_withheld, posix_path
from manuscript_guard.keys import NONE, keyed_json
from manuscript_guard.said import ours, say
from manuscript_guard.text.once import texts_once

VERSIONS = "Versions"
AUDITED = "v2 audited"
ORDER = (
    VERSIONS, differences.SECTIONS, differences.TABLES, differences.FIGURES,
    differences.COMMANDS, differences.NUMBERS, differences.CLAIMS, AUDITED, letters.LETTER,
    letters.COMMENTS,
)  # fmt: skip
NEW_IN_V2 = "new in v2"
STOOD_IN_V1 = "stood in v1"


@dataclass
class Comparison:
    old: Version
    new: Version
    #: Each item, with its mark where it is a finding of v2's audit.
    items: list[tuple[Item, str]] = field(default_factory=list)
    letter: Path | None = None
    comments: Path | None = None
    #: The findings of v2's audit that `audit --strict` would count, each with its mark, for
    #: the report draft's exact findings; `compare` itself counts none.
    exact: list[tuple[Item, str]] = field(default_factory=list)


@texts_once()
def compare(old: Path, new: Path, letter: Path | None = None,
            comments: Path | None = None) -> Comparison:  # fmt: skip
    """The two versions read and set side by side, v2 audited, and the letter and the
    referee's comments held to them, each step said as it starts (`auditing.progress`).
    Raises `versions.Unreadable`."""
    step("versions")
    was, now = read_version(old), read_version(new)
    letter_text = letters.read_text_of(letter, "the letter") if letter else None
    mine = letters.read_text_of(comments, "the comments file") if comments else None
    # The letter may answer a line of the draft that the referee left in the report.
    own, drafted = not_the_draft_s(comments, mine) if comments else (None, 0)
    found = Comparison(was, now, letter=letter, comments=comments)
    step("differences")
    unmarked = [*_read(was, now, letter, comments, drafted),
                *differences.sections(was, now), *differences.tables(was, now),
                *differences.figures(was, now), *differences.commands(was, now),
                *differences.numbers(was, now), *differences.claim_moves(was, now)]  # fmt: skip
    found.items = [(item, "") for item in unmarked] + audited(was, now, found.exact)
    if letter_text is not None:
        step("letter")
        found.items += [(item, "") for item in letters.letter_items(letter, letter_text, was,
                                                                    now, mine)]  # fmt: skip
    if own is not None:
        step("comments")
        found.items += [(item, "") for item in letters.comment_items(comments, own, was, now)]
    return found


def _read(old: Version, new: Version, letter: Path | None, comments: Path | None,
          drafted: int) -> list[Item]:  # fmt: skip
    """What each file was read as; `drafted` is how many lines of the comments file are the
    draft's it was begun from, and no comment."""
    from manuscript_guard.auditing.pdf import described

    def said(version: Version) -> str:
        sections = sum(1 for h in version.sections if h.level)
        if version.pdf is not None:
            return say("read as PDF: {sections} section(s), by the lines that hold a section's "
                       "name alone; its tables and figures are lines of text, not read as such",
                       sections=sections)  # fmt: skip
        return say("read as {kind}: {sections} section(s), {tables} table(s), {figures} "
                   "figure(s) by their captions", kind=version.kind, sections=sections,
                   tables=len(version.tables), figures=len(version.figures))  # fmt: skip

    # Each keyed by the version it is about, or the file (`keys`).
    named = ((old, "v1"), (new, "v2"))
    found = [about(Item(VERSIONS, GATE, "version-read", said(version), INFO, False,
                        version.path), which, NONE) for version, which in named]  # fmt: skip
    found += [Item(VERSIONS, GATE, "version-not-numbered", note, INFO, False, version.path)
              for version in (old, new) for note in version.notes]  # fmt: skip
    found += [about(Item(VERSIONS, GATE, "version-commands",
                         left_out_said(version.left_out, version.commands), INFO, False,
                         version.path), which, NONE)
              for version, which in named if version.left_out]  # fmt: skip
    found += [about(Item(VERSIONS, GATE, "version-pdf", described(version.pdf), INFO, False,
                         version.path), which, NONE)
              for version, which in named if version.pdf is not None]  # fmt: skip
    mine = (say("read as the referee's comments, without the {count} line(s) that stand as "
                "`--report-draft` wrote them", count=drafted) if drafted else
            say("read as the referee's comments"))  # fmt: skip
    theirs = say("read as the response letter")
    found += [about(Item(VERSIONS, GATE, "file-read", words, INFO, False, path), what, NONE)
              for what, path, words in (("response letter", letter, theirs),
                                       ("referee's comments", comments, mine)) if path]  # fmt: skip
    return found


# ------------------------------------------------------------------------ v2 audited


def _audit(version: Version) -> list[Item]:
    """A version's audit as `audit` runs it with no outputs, G6 and G14 with it."""
    from manuscript_guard.audit import audit
    from manuscript_guard.auditing.gates import run_gates
    from manuscript_guard.auditing.report import items

    report = audit([version.path], None)
    if version.kind == "LaTeX":
        report.gates = [run_gates(tree.entry, tree) for tree in report.trees]
    elif version.path in set(report.papers):
        report.gates = [run_gates(version.path)]
    return items(report)


def _said_of(item: Item) -> tuple[str | None, ...]:
    """What a finding of both versions' audits says alike: its gate, code and message, and what
    it withholds, since two findings on two keys read alike once each is withheld."""
    return (item.gate, item.code, item.message, item.withheld_subject,
            None if item.context else item.keyed_on)  # fmt: skip


def audited(old: Version, new: Version,
            exact: list[tuple[Item, str]] | None = None) -> list[tuple[Item, str]]:  # fmt: skip
    """v2's audit, each finding with its mark: whether v1's audit gave the same finding.
    Each that `audit --strict` would count goes into `exact` as well."""
    step("before")
    stood = Counter(map(_said_of, _audit(old)))
    found = []
    step("after")
    for item in _audit(new):
        key = _said_of(item)
        mark = STOOD_IN_V1 if stood[key] > 0 else NEW_IN_V2
        stood[key] -= 1 if stood[key] > 0 else 0
        # A key from the message is made of what is said here, the section before it.
        was = item.keyed_on
        if was and not item.context:
            was = f"{item.section}: {was}"
        # With what `--json` lists under a one-line note, its forms, names or entries.
        found.append((Item(AUDITED, item.gate, item.code,
                           say("{section}: {finding}", section=item.section,
                               finding=ours(item.message)),
                           item.severity, False, item.path, item.line, item.context, item.hint,
                           listed=item.listed, question=item.question, subject=item.subject,
                           sentence=item.sentence,
                           at=item.at, keyed_on=was, withheld_subject=item.withheld_subject),
                      mark))  # fmt: skip
        if item.counted and exact is not None:
            exact.append(found[-1])
    return found


# ------------------------------------------------------------------------------ output


def _where(found: Comparison, item: Item, root: Path | None) -> str:
    names = {found.old.path: "v1", found.new.path: "v2"}
    for name, version in (("v1", found.old), ("v2", found.new)):
        names.update({path: f"{name} {_shown(path, root)}" for path in version.files
                      if path != version.path})  # fmt: skip
    names.update({path: name for name, path in (("letter", found.letter),
                                                ("comments", found.comments)) if path})
    if item.path is None:
        return ""
    shown = names.get(item.path, _shown(item.path, root))
    pdf = _pdfs(found).get(item.path)
    if pdf is not None and item.line:
        return f"{shown}, {pdf.said(item.line)}"
    return f"{shown} line {item.line}" if item.line else shown


def _pdfs(found: Comparison) -> dict:
    """Each version that is a PDF, by its path: its lines are said as pages and lines."""
    return {version.path: version.pdf for version in (found.old, found.new)
            if version.pdf is not None}


def _shown(path: Path, root: Path | None) -> str:
    """A file from `root` where it is in it, with forward slashes on every system, as `audit`
    names one (`findings.posix_path`); its name alone elsewhere."""
    if root is not None:
        try:
            return posix_path(path.resolve().relative_to(root.resolve()))
        except ValueError:
            pass
    return path.name


def render(found: Comparison, root: Path | None = None) -> str:
    """The comparison as text, a section at a time, in `ORDER`."""
    lines = [f"Compared {_shown(found.old.path, root)} (v1) with {_shown(found.new.path, root)} "
             "(v2). Each line is a fact with its place; none says whether a change answers "
             "a comment."]  # fmt: skip
    for section in ORDER:
        mine = [(item, mark) for item, mark in found.items if item.section == section]
        if not mine:
            continue
        lines += ["", section + (" (each finding new in v2 or standing in v1)"
                                 if section == AUDITED else "")]  # fmt: skip
        for item, mark in mine:
            where = _where(found, item, root)
            tag = f"[{mark}] " if mark else ""
            lines.append(f"  {where + ': ' if where else ''}{tag}{item.message}")
            if item.context:
                lines.append(f"      {item.context}")
    return lines_withheld("\n".join(lines))


def counts(found: Comparison) -> dict[str, int]:
    codes = Counter(item.code for item, _mark in found.items if item.gate == GATE)
    marks = Counter(mark for _item, mark in found.items if mark)
    return {
        "sections_v1": sum(1 for h in found.old.sections if h.level),
        "sections_v2": sum(1 for h in found.new.sections if h.level),
        "tables_v1": len(found.old.tables), "tables_v2": len(found.new.tables),
        "figures_v1": len(found.old.figures), "figures_v2": len(found.new.figures),
        "commands_changed": codes["command-changed"],
        "facts_changed": codes["fact-changed"], "facts_gone": codes["fact-gone"],
        "facts_new": codes["fact-new"],
        "claims_moved": sum(1 for item, _m in found.items if item.section == differences.CLAIMS),
        "v2_findings": sum(1 for item, _m in found.items if item.section == AUDITED),
        "v2_findings_new": marks[NEW_IN_V2], "v2_findings_stood": marks[STOOD_IN_V1],
        "letter_quotations": sum(codes[code] for code in letters.SAID),
        "comments_not_matched": codes["comment-not-matched"],
    }  # fmt: skip


def as_json(found: Comparison) -> str:
    return json.dumps(
        {
            "ok": True,
            "old": posix_path(found.old.path),
            "new": posix_path(found.new.path),
            "letter": None if found.letter is None else posix_path(found.letter),
            "comments": None if found.comments is None else posix_path(found.comments),
            "counts": counts(found),
            "findings": keyed_json([item.keyed() for item, _mark in found.items], [
                placed(item.as_dict(routed=False), item.path, item.line, _pdfs(found))
                | {"mark": mark or None} for item, mark in found.items]),
        },
        indent=2,
        ensure_ascii=True,
    )
