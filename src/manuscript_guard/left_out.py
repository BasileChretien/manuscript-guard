"""The findings `check` and `next` leave out for a reader who may not be shown what they quote.

A gate quotes what it judges: a reviewer's comment that has no answer, a line of a figure's
script. So a report can hold the journal's letter, which many journals say is confidential, and
the analysis code. A reader who may see the paper and neither of these, such as the model of an
assistant whose person has not agreed to send them, is given the report without those findings
and is told how many there are, by kind (Basile, 2026-12-28).

**By where a finding's words come from**, and never by what they look like: a message can quote a
comment in any words. A finding of G13, or one placed at a file under `revision/`, is of the letter;
one placed at a script is of the code. That is so of a code nobody has thought of too: the few
that say nothing of what stands in the file are listed (`ABOUT_THE_FILE`), and every other is left
out. A gate that could not run says why, and its error can quote what it was reading, so it goes
by what its gate reads (`READS`, which `tests/test_left_out.py` holds to the files each gate opens).

**Nothing passes for being left out.** The exit status, the counts and what `next` decides are those
of the whole paper, and the report says how many findings it does not show.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.agent_tools.kinds import CODE, LETTER
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.said import Said, revalued, say

if TYPE_CHECKING:
    from manuscript_guard.guide.model import State

KINDS = (LETTER, CODE)
#: The codes that name a script, or a file of a round, and say nothing of what stands in it: that it
#: changed, or on which line a key or a path is.
ABOUT_THE_FILE = frozenset({
    "absolute-path-in-script", "analysis-newer", "figure-script-ignores-results",
    "figure-source-unread", "key-in-script", "script-newer", "submitted-copy-altered",
})  # fmt: skip
#: The codes whose hint says where a step's code is, which can name its function.
AT_A_STEP = frozenset({"method-claim-changed", "method-pair-unread", "method-step-changed"})
_FUNCTION = re.compile(r" \(\S+ at (.+)\)$")
#: A gate that could not run, and the gates that open a file of each kind. G4 asks a round which
#: journal it answers, for the covering letter to that one.
STOPPED = "gate-errored"
READS = {LETTER: frozenset({"G2", "G4", "G13"}), CODE: frozenset({"G1", "G3", "G9", "G12"})}
_LETTERS_GATE = "G13"
_ROUND = re.compile(r"round-(\d+)(?:\.yaml)?")
_QUOTES = {LETTER: "the journal's letter or an answer to it", CODE: "a script"}
_LEVELS = {FAIL: "failing", WARN: "warning", INFO: "note"}


@dataclass(frozen=True)
class LeaveOut:
    """What a report on the paper at `root` leaves out: each of `kinds`, but of the letter not the
    rounds `kept`. `rounds` are those the paper has."""

    root: Path
    kinds: frozenset[str]
    rounds: frozenset[int] = frozenset()
    kept: frozenset[int] = frozenset()

    def kind(self, finding: Finding) -> str | None:
        """The kind `finding` is left out for, or None where it is shown."""
        if LETTER in self.kinds and self._of_the_letter(finding):
            return LETTER
        return CODE if CODE in self.kinds and _of_the_code(finding) else None

    def _of_the_letter(self, finding: Finding) -> bool:
        if finding.code in ABOUT_THE_FILE:
            return False
        if finding.code == STOPPED:
            return finding.gate in READS[LETTER] and self._some_round_is_not_kept()
        within = self._within_the_rounds(finding.path)
        if finding.gate != _LETTERS_GATE and within is None:
            return False
        number = _numbered(within) or _named(finding.message)
        return self._some_round_is_not_kept() if number is None else number not in self.kept

    def _some_round_is_not_kept(self) -> bool:
        return bool(self.rounds - self.kept)

    def _within_the_rounds(self, path: Path | None) -> Sequence[str] | None:
        """The parts of a path under the folder of the rounds, or None where it is elsewhere."""
        from manuscript_guard.gates.revision import REVISION_DIR

        if path is None or not path.is_relative_to(self.root / REVISION_DIR):
            return None
        return path.relative_to(self.root / REVISION_DIR).parts

    # ------------------------------------------------------------ what becomes of the findings

    def shown(self, report: Report) -> Report:
        """`report` without what is left out, for its text: its counts are the gates' own."""
        return replace(report, findings=tuple(
            self.given(f) for f in report.findings if self.kind(f) is None))  # fmt: skip

    def given(self, finding: Finding) -> Finding:
        """`finding` as it is shown: a step's code by its file and lines, not by its function."""
        if CODE not in self.kinds or finding.code not in AT_A_STEP \
                or not isinstance(finding.hint, Said):  # fmt: skip
            return finding
        return replace(finding, hint=revalued(
            finding.hint, lambda one: _FUNCTION.sub(r" (at \1)", one)))  # fmt: skip

    def counted(self, findings: Iterable[Finding]) -> dict[str, dict[str, int]]:
        """How many of `findings` are left out, by kind and by severity: what `--json` gives as
        `left_out`."""
        counts = {kind: dict.fromkeys(_LEVELS, 0) for kind in KINDS if kind in self.kinds}
        for finding in findings:
            kind = self.kind(finding)
            if kind is not None:
                counts[kind][finding.severity] += 1
        return counts

    def said(self, findings: Iterable[Finding]) -> str:
        """The line the text ends with."""
        return line(self.counted(findings))

    def of_state(self, state: State) -> State:
        """What `next` decides on: every finding, those left out with a sentence of ours for their
        words, so that it never says that nothing fails where something does."""

        def hidden(finding: Finding) -> Finding:
            kind = self.kind(finding)
            return self.given(finding) if kind is None else replace(
                finding, message=say("not shown: it quotes the journal's letter or an answer to it")
                if kind == LETTER else say("not shown: it quotes a script"),
                context=None, hint=None, subject=None, sentence=None, keyed_on=None)  # fmt: skip

        return replace(state, findings=tuple(hidden(one) for one in state.findings),
                       left_out=self.counted(state.findings))  # fmt: skip


def _of_the_code(finding: Finding) -> bool:
    from manuscript_guard.gates.methods import LOCK
    from manuscript_guard.sent.paths import is_script

    if finding.code == STOPPED:
        return finding.gate in READS[CODE]
    return (finding.path is not None and finding.path.name != LOCK and is_script(finding.path.name)
            and finding.code not in ABOUT_THE_FILE)  # fmt: skip


def _numbered(within: Sequence[str] | None) -> int | None:
    """The round whose note, or whose folder, a path is."""
    found = _ROUND.fullmatch(within[0]) if within else None
    return int(found[1]) if found else None


def _named(message: str) -> int | None:
    """The round a finding of G13 says it is about. It is a value the sentence was made with
    (`said`), never read from its words, which hold a reviewer's."""
    return next(_rounds_in(message), None)


def _rounds_in(message: Any) -> Iterator[int]:
    if isinstance(message, Said):
        number = message.values.get("round")
        if isinstance(number, int):
            yield number
        for value in message.values.values():
            yield from _rounds_in(value)


def line(counted: dict[str, dict[str, int]]) -> str:
    """How many findings were left out, for a person or a model who reads the text."""
    parts = []
    for kind, levels in counted.items():
        if count := sum(levels.values()):
            of = ", ".join(f"{number} {_LEVELS[level]}{'s' if number > 1 and level != FAIL else ''}"
                           for level, number in levels.items() if number)  # fmt: skip
            parts.append(f"{count} that quote{'s' if count == 1 else ''} {_QUOTES[kind]} ({of})")
    if not parts:
        return "Left out, as asked: nothing. No finding quotes " + " or ".join(
            _QUOTES[kind] for kind in counted) + "."  # fmt: skip
    total = sum(sum(levels.values()) for levels in counted.values())
    many = f"{total} finding{'s' if total > 1 else ''}"
    return (f"Left out, as asked: {many}, {' and '.join(parts)}. "
            "What fails still fails. Without --leave-out, all of them are shown.")  # fmt: skip


def add_to(parser: argparse.ArgumentParser) -> None:
    """The two options, for `check` and for `next`."""
    from manuscript_guard.cli import Whole

    parser.add_argument(
        "--leave-out", action="append", choices=KINDS,
        help="for a reader who may not be shown it: leave out the findings that quote the "
        "journal's letter or an answer to it (letter), or a script of the analysis or of a figure "
        "(code), and say how many. What fails still fails",
    )  # fmt: skip
    parser.add_argument(
        "--keep-round", action="append", type=Whole(1), metavar="N",
        help="with `--leave-out letter`, a round whose letter may be shown all the same",
    )  # fmt: skip


def asked(root: Path, kinds: Sequence[str] | None, kept: Sequence[int] | None) -> LeaveOut | None:
    """What `--leave-out` and `--keep-round` ask for of the paper at `root`, or None where nothing
    is to be left out."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.revision import rounds

    if not kinds:
        return None
    project, _report = load_project(root)
    return LeaveOut(project.root, frozenset(kinds), frozenset(n for n, _path in rounds(project)),
                    frozenset(kept or ()))  # fmt: skip


def refused(kinds: Sequence[str] | None, kept: Sequence[int] | None) -> str | None:
    """Why the two options do not go together, or None where they do."""
    if kept and LETTER not in (kinds or ()):
        return "--keep-round says which round of the letter to show with --leave-out letter"
    return None


__all__ = ["ABOUT_THE_FILE", "KINDS", "READS", "LeaveOut", "add_to", "asked", "line", "refused"]
