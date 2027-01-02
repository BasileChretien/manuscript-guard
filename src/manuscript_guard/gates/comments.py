"""G11, for the comments co-authors leave in Word: each is answered, or it is reported.

`import` files every comment of a returned document as a finding, in a record of its own
kind under `review/comments/` (`filed_comments`), and `checker import` files there the notes a
co-author wrote in the reading view of their checker page (`checking/notes.py`), each said to
be one. Here each record is read, and a finding
with neither a `resolution` nor an `overridden` reason is reported, whatever its severity:
a warning while the paper is written, a failure in `check --submission`. The author chose
that on 2026-10-20: a co-author's note left unanswered at submission is what filing them is
for, and one line answers a remark that needs nothing done.

A comment made on a paragraph that has changed since is said to be, so that one the change
may have answered is told apart from one nobody looked at. The paragraph is found by its
text, as G13 finds a reviewer's (`revision._passages`): a paragraph added above it since
moves its identifier, and its text is still there. That is information and never an answer:
the author still says what was done.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path

from manuscript_guard.checking.notes import from_page
from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.filed_comments import SUPPLEMENTARY, made_on
from manuscript_guard.filed_comments import _digest as digest_of
from manuscript_guard.findings import FAIL, WARN, Finding, Report
from manuscript_guard.said import in_turn, say
from manuscript_guard.text.shown import one_line

GATE = "G11"
#: How much of a comment a finding shows.
SHOWN = 120
#: What is shown of a comment with no words: a picture alone, or an empty comment.
NO_WORDS = say("(no words: a picture, or nothing Word keeps as text)")


def _answered(finding: dict) -> bool:
    return bool(
        str(finding.get("resolution", "")).strip() or str(finding.get("overridden", "")).strip()
    )


def check_comments(project, *, submission: bool = False) -> Report:
    """Every filed comment that is not answered, and every record that cannot be counted."""
    from manuscript_guard.filed_comments import records, words_digest
    from manuscript_guard.gates.revision import _passages

    severity = FAIL if submission else WARN
    report = Report()
    filed = unanswered = 0
    passages: set[str] | None = None
    places = _Places(project)
    for path in records(project):
        document, problems = _read(path)
        report = report.merge(problems)
        if document is None:
            continue
        if words_digest(document) != document.get("words_sha256"):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="comments-altered",
                    severity=severity,
                    message=say(
                        "{commenter} ({record}): the comments record has been changed since it "
                        "was filed",
                        commenter=_commenter(document),
                        record=path.parent.name,
                    ),
                    path=path,
                    hint="the seal covers what the commenter wrote: each finding's words, "
                    "place and replies, and the findings themselves. Put them back as they "
                    "were (`git diff` shows what changed), and answer a comment in "
                    "`resolution:` or `overridden:` instead",
                )
            )
        for finding in document["findings"]:
            filed += 1
            if _answered(finding):
                continue
            unanswered += 1
            if passages is None and finding.get("paragraph_sha256"):
                try:
                    passages = _passages(project)
                except ContractError:
                    # A manuscript file that cannot be read is reported once, by
                    # `check`; the comments are reported all the same, and whether
                    # their paragraphs changed is not said.
                    passages = frozenset()
            report = report.with_findings(_unanswered(path, document, finding, passages,
                                                      severity, places))  # fmt: skip
    return report.with_counts(review_comments=filed, review_comments_open=unanswered)


def tally(project) -> tuple[dict[str, tuple[int, int]], list[Path]]:
    """How many comments each commenter's records hold, and how many of them have no answer; and
    the records that cannot be counted, which `check_comments` says why of."""
    from manuscript_guard.filed_comments import records

    counts: dict[str, tuple[int, int]] = {}
    unread: list[Path] = []
    for path in records(project):
        document, _problems = _read(path)
        if document is None:
            unread.append(path)
            continue
        every, open_ = counts.get(document["commenter"], (0, 0))
        left = sum(not _answered(finding) for finding in document["findings"])
        counts[document["commenter"]] = (every + len(document["findings"]), open_ + left)
    return counts, unread


def _read(path: Path) -> tuple[dict | None, Report]:
    try:
        document = read_structured(path)
    except (ContractError, OSError, ValueError, RecursionError):
        return None, Report().with_findings(
            Finding(
                gate=GATE,
                code="comments-unreadable",
                message=say(
                    "{file} cannot be read as a comments record",
                    file=f"{path.parent.name}/{path.name}",
                ),
                path=path,
                hint="while it cannot be parsed none of its comments is counted, its "
                "unanswered ones included. It must be UTF-8 YAML; a value that holds a colon "
                "and a space needs quotes: resolution: 'Done: it now says reporting'",
            )
        )
    schema_report = validate(document, "comments", path, gate=GATE)
    if not schema_report.ok or not isinstance(document, dict):
        return None, schema_report
    return document, schema_report


def _commenter(document: dict) -> str:
    return one_line(str(document["commenter"]), 60)


class _Places:
    """Where in the manuscript a comment's paragraph is now, for a finding to name it as the
    author finds it: a file and a line. The source files are read once, at the first comment
    that asks (`_passages` reads them once more, for whether a paragraph changed)."""

    def __init__(self, project) -> None:
        self.project = project
        self._read: list[tuple[Path, str, int, bool, list]] | None = None

    def _files(self) -> list[tuple[Path, str, int, bool, list]]:
        """Each source file: its path, its text, where its body starts past the front
        matter, whether it is the supplement's, and its tagged paragraphs."""
        if self._read is None:
            from manuscript_guard.gates.numbers import is_supplementary
            from manuscript_guard.roundtrip import _body, _sources, identified

            root = self.project.path("manuscript")
            try:
                self._read = [
                    (path, raw, len(raw) - len(_body(raw)), is_supplementary(root, path),
                     identified(raw, relative))
                    for path, relative, raw in _sources(self.project)
                ]  # fmt: skip
            except (ContractError, OSError, UnicodeDecodeError):
                self._read = []
        return self._read

    def of(self, finding: dict, supplementary: bool) -> tuple[str, int] | None:
        """The file and the line of the paragraph the comment was made on, in the comment's
        own document (the paper or its supplement). The one paragraph with the digest filed
        with the comment, where only one has it, unless the one its identifier names is another
        wording of it; else, where the commented words stand once in the document's body (for a
        table, in a row typed there), the paragraph its identifier names if they are in it, or
        the line they are on. None where none of these holds: two paragraphs that read the same,
        a paragraph that moved or was reworded beside its copy, or words that stand twice, are
        not guessed between. The identifier is a position: a paragraph written above makes it
        name the neighbour, or a copy once enough is (review of #1355)."""
        files = [entry for entry in self._files() if entry[3] == supplementary]
        paragraphs = {name: (path, raw, text, start) for path, raw, _body, _supp, tagged in files
                      for name, text, start in tagged}  # fmt: skip
        digest = finding.get("paragraph_sha256")
        named = paragraphs.get(finding.get("where") or "")
        same = [entry for entry in paragraphs.values() if digest and digest_of(entry[2]) == digest]
        if same:
            # What was commented on read as these do: its words, were they found, would be another
            # paragraph's, which has them without the marks these have them in.
            if len(same) > 1 or named and named not in same and _rewords(named[2], same[0][2]):
                return None
            return self._line(same[0][0], same[0][1], same[0][3])
        # "text" has no paragraph in the source, the title above all: its words are quoted, since
        # where else the body holds them is not where it is (round 2 of #511). Nor is the prose the
        # place of a table's, which may be put in by its name (review of #1355).
        anchored = _plain(finding.get("anchored") or "") if finding["block"] != "text" else ""
        rows = finding["block"] == "table"
        found = [(path, raw, at) for path, raw, body, _supp, _tagged in files if anchored
                 for at in _plain_finds(raw, anchored, body)
                 if not rows or _in_a_row(raw, at)]  # fmt: skip
        if len(found) != 1:
            return None
        path, raw, at = found[0]
        if named and named[0] == path and named[3] <= at < named[3] + len(named[2]):
            return self._line(path, raw, named[3])
        return self._line(path, raw, at)

    def _line(self, path: Path, raw: str, start: int) -> tuple[str, int]:
        try:
            shown = path.relative_to(self.project.root).as_posix()
        except ValueError:
            shown = path.name
        return shown, raw.count(chr(10), 0, start) + 1


def _rewords(text: str, other: str) -> bool:
    """Whether one of these reads as another wording of the other: most of their words are the
    same, in the same order."""
    return difflib.SequenceMatcher(None, text.split(), other.split(), autojunk=False).ratio() > 0.6


def _in_a_row(raw: str, at: int) -> bool:
    """Whether the line of `raw` that holds `at` is a row of a table typed there."""
    start = raw.rfind(chr(10), 0, at) + 1
    end = raw.find(chr(10), at)
    return "|" in raw[start : end if end >= 0 else len(raw)]


def _plain(text: str) -> str:
    """Words as they are compared with the source: the mark of a cut taken off, every run of
    white space one space."""
    return " ".join(text.removesuffix(" [...]").split())


def _plain_finds(raw: str, words: str, body: int) -> list[int]:
    """Where in `raw`, past `body`, the words stand, line breaks and runs of spaces read as
    one space."""
    pattern = re.compile(r"\s+".join(re.escape(word) for word in words.split()))
    return [found.start() for found in pattern.finditer(raw, body)]


def _unanswered(path: Path, document: dict, finding: dict, passages, severity: str,
                places: _Places) -> Finding:  # fmt: skip
    notes = []
    # `passages` is a frozenset where the manuscript could not be read, and says nothing.
    known = isinstance(passages, set)
    if known and finding.get("paragraph_sha256") and finding["paragraph_sha256"] not in passages:
        notes.append(say("the paragraph has changed since"))
    if finding.get("unmatched"):
        notes.append(say("made on a paragraph not matched to the source when it was filed"))
    if finding.get("resolved_in_word"):
        notes.append(say("resolved in Word"))
    if from_page(str(finding.get("key") or "")):
        notes.append(say("made on the checker page"))
    anchored = finding.get("anchored") or ""
    # Where it is, as the author finds it: a file and a line, or the words it was made on.
    # The paragraph's identifier, `mg-p-main3f2a1c-34`, is found in no file the author opens.
    plain = _plain(anchored)
    on = made_on(finding["block"])
    place = places.of(finding, document.get("document") == SUPPLEMENTARY)
    if place:
        on = say("{block} in {file}, line {line}", block=on, file=place[0], line=place[1])
    elif plain:
        on = say('{block}, at the words "{words}"', block=on, words=one_line(plain, 60))
    return Finding(
        gate=GATE,
        code="comment-unanswered",
        severity=severity,
        message=say(
            "{commenter} ({record}) {comment}, {place}: {words}  [{notes}]"
            if notes
            else "{commenter} ({record}) {comment}, {place}: {words}",
            commenter=_commenter(document),
            record=path.parent.name,
            comment=finding["id"],
            place=on,
            words=one_line(finding["finding"], SHOWN) or NO_WORDS,
            notes=in_turn(notes),
        ),
        path=path,
        context="made on: " + one_line(anchored, 140) if anchored else None,
        hint="answer it in this record: what was done in `resolution` (with `resolved_on`), "
        "or why it is left in `overridden`, with who decided in `overridden_by`. A reply in "
        "Word, or Word's Resolve, is not an answer: neither says what was done",
    )


__all__ = ["GATE", "check_comments"]
