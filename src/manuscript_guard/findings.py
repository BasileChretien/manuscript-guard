"""The single reporting vocabulary shared by every gate.

Gates never print and never exit. They return findings, and the caller decides what a
finding means. That keeps each gate testable in isolation and lets the CLI, a hook and a
CI job present the same result three different ways.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path, PurePath
from typing import TYPE_CHECKING

from manuscript_guard.keys import Keyed, Notice, keyed_json, paths_of
from manuscript_guard.keys import key as key_of
from manuscript_guard.said import Said, revalued, reworded, with_said

if TYPE_CHECKING:
    from manuscript_guard.left_out import LeaveOut

FAIL = "fail"
WARN = "warn"
INFO = "info"

_ORDER = {FAIL: 0, WARN: 1, INFO: 2}
#: What a finding says, each a key in it withheld (`withhold`); its subject as well
#: (`_withheld_subject`).
_SHOWN = ("message", "context", "hint")


def _withheld(said: str | None) -> str | None:
    """`said` with each key in it withheld (`sent.keys.withheld`), a note on what was read
    still knowing its subject (`Notice`); `said` itself where it holds none, or where it is
    no text. Of a sentence made of a pattern, each value is read by itself first: the words
    around it are ours, and a key that stood in them, `terms: [sk-ant-...]`, was read with
    them and not known for one."""
    if not isinstance(said, str) or not said:
        return said
    shown = _read_whole(revalued(said, _read_whole) if isinstance(said, Said) else said)
    if shown is said or not isinstance(said, Notice):
        return shown
    return said.again(shown)


def _read_whole(said: str) -> str:
    # Here, not at the top: the package `sent` makes findings, and imports this module.
    from manuscript_guard.sent.keys import withheld

    return reworded(said, withheld)


def _withheld_subject(said: str | None) -> str | None:
    """A subject with each key in it withheld, since it is part of its finding's key in
    `--json` (`keys.SCHEME` 4), and the digest of what it was after it, 12 hex characters of
    SHA-256 that say nothing of a key: two findings on two tokens with no sentence keep two
    keys (round 1 of #947), tokens that differ only in their letters' case too (round 2).
    The digest is of the subject with its spaces made one, so that spaces alone make no other
    key, as they make none for a subject that holds no key (round 1 of #948), and canonically
    normalised (NFC), so that an accent typed apart from its letter makes none either (round
    3); nothing else is folded, and a `|`, a letter's width or its case still tell two keys
    apart (round 2).
    A finding copied keeps the subject withheld as it was (`Finding.withheld_subject`)."""
    shown, typed = _withheld(said), _typed(said)
    if said is None or shown == typed:
        return shown
    typed = unicodedata.normalize("NFC", " ".join(typed.split()))
    return f"{shown} ~{hashlib.sha256(typed.encode()).hexdigest()[:12]}"


class Cut(str):
    """A text cut to a length, each key in it withheld (`cut`), and `typed`, the same cut of
    the text as it was: what a finding's key is made of, so that the key does not move."""

    typed: str

    def __new__(cls, shown: str, typed: str) -> Cut:
        made = super().__new__(cls, shown)
        made.typed = typed
        return made

    def __getnewargs__(self) -> tuple[str, str]:  # type: ignore[override]
        return str(self), self.typed

    # What a gate does with a text it has cut, and says it in: the rest makes a plain text.
    def __add__(self, more: str) -> Cut:
        return Cut(str(self) + str(more), self.typed + _plain(more))

    def __radd__(self, before: str) -> Cut:
        return Cut(str(before) + str(self), _plain(before) + self.typed)

    def __repr__(self) -> str:
        return Cut(repr(str(self)), repr(self.typed))

    def rstrip(self, chars: str | None = None) -> Cut:  # type: ignore[override]
        return Cut(str(self).rstrip(chars), self.typed.rstrip(chars))


def _plain(said: str) -> str:
    return said.typed if isinstance(said, Cut) else str(said)


def cut(text: str, end: int | None = None, start: int | None = None) -> str:
    """`text[start:end]` as a finding or a report quotes it: the one way a text is cut to a
    length, or a window taken of it, for what `check`, `audit` and `compare` print
    (`tests/test_cuts.py` reads the source for any other). A key is known by the whole of it,
    or by the name before it, so it is looked for in the text and not in what is left of it: a
    key that stands in the part shown, whole or not, is said as `[key withheld]` there. The
    slice itself where none does."""
    # Here, not at the top, as in `_read_whole`.
    from manuscript_guard.sent.keys import withheld_between

    first, last, _ = slice(start, end).indices(len(text))
    typed = str(text[first:last])
    shown = withheld_between(text, first, last)
    return typed if shown == typed else Cut(shown, typed)


def on_one_line(said: str) -> str:
    """`said` with the spaces and line breaks between its words made one space each: a text cut
    (`cut`) still knows what it was."""
    folded = " ".join(said.split())
    return Cut(folded, " ".join(said.typed.split())) if isinstance(said, Cut) else folded


def first_words(text: str, count: int) -> str:
    """The first `count` words of `text`, and " ..." where it has more, cut as `cut` cuts."""
    said = " ".join(text.split())
    words = said.split(" ")
    return said if len(words) <= count else cut(said, len(" ".join(words[:count]))) + " ..."


def _typed(said: str | None) -> str | None:
    """What `said` was before a key was withheld from a cut of it (`Cut`), its own or one of
    its values'; `said` itself where none was."""
    if isinstance(said, Said):
        return revalued(said, _typed)
    return said.typed if isinstance(said, Cut) else said


def _as_shown(said: str | None) -> str | None:
    """`said` with nothing left of what a cut in it was (`Cut.typed`)."""
    if isinstance(said, Said):
        return revalued(said, _as_shown)
    return str(said) if isinstance(said, Cut) else said


def _subject_kept(subject: str | None, withheld_subject: str | None) -> bool:
    """Whether a finding's subject is the one it was withheld as, a copy's: it is kept, not
    withheld again (`Finding.withheld_subject`). A subject given anew is withheld."""
    return subject is not None and subject == withheld_subject


def withhold(said: Finding, *more: str) -> None:
    """Each key, token or password withheld from what `said` says (`_SHOWN`, and its fields
    `more`) and from its subject, as it is made: the one way of a finding and of an audit's or
    a comparison's `Item` (`auditing.report`), which has the same fields for it. A key made
    from the context is made of what was said before (`keyed_on`), and stays the key it was; a
    subject withheld says the digest of what it was (`_withheld_subject`), and stays as it is
    when `said` is copied (`withheld_subject`). A text cut through a key (`cut`) has it withheld
    before it comes here, and is keyed the same way by what it was (`Cut.typed`)."""
    shown = {name: _as_shown(_withheld(getattr(said, name))) for name in (*_SHOWN, *more)}
    if not _subject_kept(said.subject, said.withheld_subject):
        shown["subject"] = _withheld_subject(said.subject)
    changed = {name: now for name, now in shown.items() if now is not getattr(said, name)}
    typed = _typed(said.context) or _typed(said.message)
    if said.keyed_on is None and typed != (shown["context"] or shown["message"]):
        object.__setattr__(said, "keyed_on", str(typed))
    if not changed:
        return
    if "subject" in changed:
        object.__setattr__(said, "withheld_subject", changed["subject"])
    for name, now in changed.items():
        object.__setattr__(said, name, now)


def lines_withheld(text: str) -> str:
    """A report's text with each key withheld from each of its lines, a line read by itself as
    a finding's quote is: for what a report prints outside its findings, a file's name or the
    line a number stands on (`auditing.report.render`). `text` itself where it is one line
    that holds none."""
    if "\n" not in text:
        return _withheld(text)
    return "\n".join(_withheld(line) for line in text.split("\n"))


@dataclass(frozen=True)
class Finding:
    """One problem, located as precisely as the gate can manage.

    `hint` is not decoration. A gate that reports "unclassified number" without saying
    what the author should do about it converts a useful check into an obstacle, and
    obstacles get switched off.
    """

    gate: str
    code: str
    message: str
    severity: str = FAIL
    path: Path | None = None
    line: int | None = None
    col: int | None = None
    context: str | None = None
    hint: str | None = None
    #: What the finding is about, the sentence it stands in and its offset there, which make
    #: its key in `--json` (`keys`): never compared, so that two findings alike but for
    #: them are one, as they were.
    subject: str | None = field(default=None, compare=False, repr=False)
    sentence: str | None = field(default=None, compare=False, repr=False)
    at: int | None = field(default=None, compare=False, repr=False)
    #: Where the words it is about start and end in the text of its file, for the columns
    #: `--json` gives (`columns`), or where a binding starts, twice: in no key, and never
    #: compared.
    span: tuple[int, int] | None = field(default=None, compare=False, repr=False)
    #: The words a key from the context is made of, where a finding reworded keeps the key of
    #: what it said before (G7's `reference-uncited`): never shown.
    keyed_on: str | None = field(default=None, compare=False, repr=False)
    #: The subject as it was withheld, where it held a key: a finding copied with that
    #: subject is not withheld again, since a second reading may find a key where the mark
    #: stands, `password = "&[key withheld]"`, and its key would move (round 1 of #948).
    #: Never shown.
    withheld_subject: str | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        """A key, token or password in what the finding says is said as `[key withheld]`,
        as soon as the finding is made, so that nothing that prints a finding prints it:
        the text, `--json`, the audit's page, a CI job's report, a hook. G3 quoted a figure
        script's line whole, a token on it too. Its key stays the key it was (`withhold`)."""
        withhold(self)

    def located(self) -> str:
        if self.path is None:
            return "-"
        where = str(self.path)
        if self.line is not None:
            where += f":{self.line}"
            if self.col is not None:
                where += f":{self.col}"
        return where

    @property
    def question(self) -> bool:
        """Whether it is a question to the author (`Question`), which no other finding is."""
        return False

    def keyed(self) -> Keyed:
        """What its key is made of (`keys.Keyed`)."""
        return Keyed(self.gate, self.code, self.subject, self.sentence, self.at,
                     self.keyed_on or self.context, self.message,
                     paths_of(self.path))  # fmt: skip

    @property
    def key(self) -> str:
        """Its key, with no ordinal: `keys.assign` gives that among the findings of a run."""
        return key_of(self.keyed())

    def as_dict(self) -> dict:
        out = {name: value for name, value in asdict(self).items()
               if name not in ("subject", "sentence", "at", "span", "keyed_on",
                               "withheld_subject")}  # fmt: skip
        out["path"] = None if self.path is None else str(self.path)
        return keyed_json([self.keyed()], [with_said(out)])[0]


@dataclass(frozen=True)
class Question(Finding):
    """A question to the author: what a gate saw where no exact rule can decide, one question,
    and the answer that ends it. It never fails and is never counted as a warning, so it
    changes no exit code at any stage: a note (INFO), which `--json` marks
    `"question": true` and the text shows apart, under `QUESTIONS` (Basile, 2026-11-16,
    decisions 27 and 30). The stage leaves it as it is: `policy.apply_stage` moves only
    failures."""

    severity: str = INFO

    @property
    def question(self) -> bool:
        return True

    def as_dict(self) -> dict:
        return {**super().as_dict(), "question": True}


#: The heading the text puts the questions to the author under, apart from the findings.
QUESTIONS = "Questions for the author (they never fail, and are not counted as warnings):"


@dataclass(frozen=True)
class Report:
    """An immutable collection of findings, plus counters a gate wants on the record.

    `counts` carries the denominators that make a pass meaningful: "0 unclassified out of
    412 numeric tokens examined" is a result, while "0 unclassified" alone is compatible
    with having examined nothing.
    """

    findings: tuple[Finding, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def failures(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == FAIL)

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == WARN)

    @property
    def ok(self) -> bool:
        return not self.failures

    def with_findings(self, *findings: Finding) -> Report:
        return replace(self, findings=self.findings + findings)

    def with_counts(self, **counts: int) -> Report:
        return replace(self, counts={**self.counts, **counts})

    def merge(self, other: Report) -> Report:
        merged = dict(self.counts)
        for key, value in other.counts.items():
            merged[key] = merged.get(key, 0) + value
        return Report(self.findings + other.findings, merged)

    def sorted(self) -> Report:
        return replace(
            self,
            findings=tuple(
                sorted(
                    self.findings,
                    key=lambda f: (_ORDER.get(f.severity, 9), str(f.path or ""), f.line or 0),
                )
            ),
        )

    def to_json(self, *, stage: str | None = None, assurance: list[str] | None = None,
                decided: dict | None = None, left_out: LeaveOut | None = None) -> str:  # fmt: skip
        """The report as `check --json` prints it. `check` adds the stage it held the
        manuscript to and the lines its text output ends with, so that a report kept apart
        from its run, a CI job's artefact, says both; and with `--next` what `next --json`
        prints, `decided`, under `next`. What `left_out` leaves out is counted there and not
        given, and each finding given keeps its key of the whole report. Never the tool's
        version: the reading of `check` in tests/readings.py compares this whole, and would
        differ on every release."""
        said: dict = {"ok": self.ok}
        if stage is not None:
            said["stage"] = stage
        said["counts"] = self.counts
        found = self.sorted().findings
        # Read here, since it is written over this module's findings.
        from manuscript_guard import columns

        shown = found if left_out is None else [left_out.given(f) for f in found]
        given = keyed_json([f.keyed() for f in found], columns.as_json(shown, columns.on_disk))
        if left_out is not None:
            said["left_out"] = left_out.counted(found)
            given = [one for one, f in zip(given, found, strict=True) if left_out.kind(f) is None]
        said["findings"] = given
        if assurance is not None:
            said["assurance"] = assurance
        if decided is not None:
            said["next"] = decided
        return json.dumps(
            said,
            indent=2,
            # Escaped rather than literal. The machine-readable channel gets piped, and a
            # pipe on Windows is cp1252 — a literal em dash in a message killed `print`
            # with UnicodeEncodeError mid-document, handing the caller truncated JSON and
            # exit 2. `—` parses back to the same character everywhere.
            ensure_ascii=True,
        )

    def render(self, root: Path | None = None, *, posix: bool = False) -> str:
        """The findings, failures first, a few lines each; then the questions to the author,
        apart, under `QUESTIONS`; then the counts. With `posix`, each file is named with
        forward slashes on every system (`placed_at`)."""
        lines: list[str] = []
        found = self.sorted().findings
        for finding in found:
            if not finding.question:
                lines += _rendered(finding, root, posix)
        asked = [finding for finding in found if finding.question]
        if asked:
            lines += ["", QUESTIONS] if lines else [QUESTIONS]
            for finding in asked:
                lines += _rendered(finding, root, posix)
        if self.counts:
            lines.append("  " + "  ".join(f"{k}={v}" for k, v in sorted(self.counts.items())))
        return "\n".join(lines) if lines else "  (nothing to report)"


def posix_path(path: PurePath | str) -> str:
    """`path` with forward slashes on every system, as `audit` names a file in its report
    and its `--json` (`placed_at`)."""
    return (path if isinstance(path, PurePath) else PurePath(path)).as_posix()


def placed_at(finding: Finding, root: Path | None, *, posix: bool = False) -> str:
    """Where a finding is, "path:line:col", its file from `root` where it is in it. With
    `posix`, the file with forward slashes on every system, as `audit` names one (Basile,
    2026-11-25): on Windows it said `journals\\examples.yaml` where Linux and the page say
    `journals/examples.yaml`. `check` names it as the platform writes it."""
    where = finding.located()
    if finding.path is None:
        return where
    shown = finding.path
    if root is not None and finding.path.is_relative_to(root):
        shown = finding.path.relative_to(root)
    return where.replace(str(finding.path), posix_path(shown) if posix else str(shown), 1)


def _rendered(finding: Finding, root: Path | None, posix: bool = False) -> list[str]:
    """One finding as `Report.render` prints it: its severity, gate and place, its message,
    its context and its hint."""
    where = placed_at(finding, root, posix=posix)
    lines = [f"  [{finding.severity.upper():4}] {finding.gate} {where}",
             f"         {finding.message}"]  # fmt: skip
    if finding.context:
        lines.append(f"         > {finding.context}")
    if finding.hint:
        lines.append(f"         hint: {finding.hint}")
    return lines


def merge_all(reports: list[Report]) -> Report:
    out = Report()
    for report in reports:
        out = out.merge(report)
    return out
