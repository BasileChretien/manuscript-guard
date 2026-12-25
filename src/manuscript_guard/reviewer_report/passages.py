"""The passage behind each sentence of a reviewer's report that cites a work.

The report's passages file (`--passages`, by default the report's name with `.passages.yaml`)
holds, for a citing sentence and a work it cites by number, the passage of the work it rests
on and where it was copied from: `abstract` (Europe PMC's, under `--lookup`), the path of a
stored copy, or `record` with why only the bibliographic record could be checked.

A citing sentence with no passage for a work it cites fails (`report-passage-missing`), and so
does a passage not where `from` says (`report-passage-not-in-source`) or not checkable there
(`report-passage-unchecked`): the way out of the last is a stored copy or `from: record` with
its reason. `record` is said plainly, and fails nothing. A passage found is compared with its
sentence as G7 compares a manuscript's (`claims.compare_pair`), a warning where the sentence
claims more (D2.1). Only a person judges support: `does-not` fails, `partly` warns, a model's
name as the judge fails, as in G7 (`gates.passages`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import claims
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, cut
from manuscript_guard.other_computers import other_computer
from manuscript_guard.reviewer_report import GATE
from manuscript_guard.said import say
from manuscript_guard.signatures import names_a_model

SCHEMA = "manuscript-guard/report-passages/1"
ABSTRACT = "abstract"
RECORD = "record"
#: The fewest words a passage holds for it to say more than that its words are in the work.
WORDS = 4
#: A number in brackets, or a run of them, as the report cites: no word of the sentence.
_MARKER = re.compile(r"\[\s*\d+(?:\s*[-–,;]\s*\d+)*\s*\]")
#: How `claims.compare_pair`'s codes are said here, as G7 says them (`gates.passages`).
CLAIM_CODES = {
    claims.STRONGER: ("report-passage-claim-stronger",
                      say("the sentence claims more than the passage does")),
    claims.NEGATION: ("report-passage-claim-stronger",
                      say("the sentence may say the opposite of what the passage says")),
    claims.MOVED: ("report-passage-claim-moved",
                   say("how strongly the sentence claims differs from the passage, and which way "
                       "cannot be told")),
}  # fmt: skip


@dataclass(frozen=True)
class Passage:
    """One entry of the passages file."""

    sentence: str
    cites: int
    source: str
    passage: str = ""
    why: str = ""
    support: str = ""
    judged_by: str = ""
    index: int = 0

    @property
    def folded(self) -> str:
        return folded(self.sentence)


@dataclass(frozen=True)
class Citing:
    """A sentence of the report and a work it cites: its entry's number, where the sentence
    stands, and the abstract Europe PMC gave for the work, "" where none, None where none was
    asked for."""

    sentence: str
    number: int
    path: Path
    line: int
    abstract: str | None
    #: Why no abstract is there to read, where there is none.
    no_abstract: str = ""

    @property
    def folded(self) -> str:
        return folded(self.sentence)


def folded(sentence: str) -> str:
    """The words a passage is matched on: as G7 folds a cited statement's
    (`literature.passages.statement_words`), with each number in brackets taken out."""
    from manuscript_guard.literature.passages import statement_words

    return " ".join(statement_words(_MARKER.sub(" ", sentence)).split())


def default_path(report: Path) -> Path:
    return report.with_name(report.stem + ".passages.yaml")


def read_passages(path: Path) -> tuple[list[Passage], list[Finding]]:
    """The file's passages, or none and why where it cannot be read or does not fit its
    schema. A file that is not there holds none."""
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.contracts._schema import read_structured, validate

    if not path.exists():
        return [], []
    try:
        document = read_structured(path)
    except ContractError as exc:
        return [], [_unreadable(path, str(exc))]
    checked = validate(document, "report-passages", path, gate=GATE,
                       code="report-passages-unreadable")  # fmt: skip
    if not checked.ok:
        return [], [_unreadable(path, finding.message) for finding in checked.findings]
    return [Passage(str(one["sentence"]), int(one["cites"]), str(one["from"]).strip(),
                    str(one.get("passage") or ""), str(one.get("why") or ""),
                    str(one.get("support") or ""), str(one.get("judged_by") or ""), at)
            for at, one in enumerate(document["passages"])], []  # fmt: skip


def _unreadable(path: Path, why: str) -> Finding:
    return Finding(GATE, "report-passages-unreadable",
                   say("{file}: {why}", file=path.name, why=why), FAIL, path,
                   hint="nothing of the file is read until it fits its schema: each entry has "
                   "sentence, cites and from, a passage unless from is record, and why with "
                   "record")  # fmt: skip


def belongs(passage: Passage, one: Citing) -> bool:
    """Whether `passage` is of the sentence `one`: the sentence's words, the numbers in
    brackets aside, and the entry it cites."""
    return passage.cites == one.number and passage.folded == one.folded


def belonging(citing: list[Citing], passages: list[Passage]) -> list[list[Citing]]:
    """For each passage, in order, the citing sentences it is of."""
    return [[one for one in citing if belongs(passage, one)] for passage in passages]


def check(citing: list[Citing], passages: list[Passage], file: Path) -> list[Finding]:
    """What is said of each citing sentence's passages, and of each passage no sentence
    holds."""
    found: list[Finding] = []
    read: dict[Path, str | Exception] = {}
    used: set[int] = set()
    seen: set[tuple[str, int]] = set()
    for one in citing:
        if (one.folded, one.number) in seen:
            continue
        seen.add((one.folded, one.number))
        mine = [p for p in passages if belongs(p, one)]
        used.update(p.index for p in mine)
        if not mine:
            found.append(Finding(
                GATE, "report-passage-missing",
                say("entry {number}: no passage in {file} for this sentence", number=one.number,
                    file=file.name),
                FAIL, one.path, one.line, context=_shown(one.sentence),
                hint=say("add one under passages: sentence, cites: {number}, the passage copied "
                         "from the work, and from: abstract, a stored copy's path, or record "
                         "with why", number=one.number),
            ))  # fmt: skip
            continue
        for passage in mine:
            found += _passage(one, passage, file, read)
    found += [Finding(GATE, "report-passage-stale",
                      say("{file}, passage {passage} (entry {number}): no sentence of the report "
                          "that cites the entry has these words now", file=file.name,
                          passage=p.index + 1, number=p.cites), WARN, file,
                      context=_shown(p.sentence),
                      hint="move it to the sentence's new words, or take it out")
              for p in passages if p.index not in used]  # fmt: skip
    return found


def _shown(text: str) -> str:
    return cut(" ".join(text.split()), 140)


def _passage(one: Citing, passage: Passage, file: Path,
             read: dict[Path, str | Exception]) -> list[Finding]:  # fmt: skip
    """What is said of one passage of one citing sentence."""
    number = one.number
    found = _judged(passage, one)
    if passage.source == RECORD:
        return [_of(one, "report-passage-record-only",
                    say("entry {number}: only the bibliographic record could be checked: {why}",
                        number=number, why=passage.why), INFO), *found]  # fmt: skip
    text, why = _source_text(one, passage, file, read)
    if text is None:
        return [_of(one, "report-passage-unchecked",
                    say("entry {number}: the passage could not be checked: {why}", number=number,
                        why=why),
                    hint="store a copy of the work and name its path in from, or say from: "
                    "record with why only the record could be checked"), *found]  # fmt: skip
    from manuscript_guard.gates.quotations import words_in
    from manuscript_guard.literature.passages import passage_words

    if passage_words(passage.passage) < WORDS:
        found.append(_of(one, "report-passage-too-short",
                         say("entry {number}: the passage holds {count} word(s), which shows only "
                             "that they are somewhere in the work", number=number,
                             count=passage_words(passage.passage)), WARN))  # fmt: skip
    if not words_in(text, passage.passage):
        return [_of(one, "report-passage-not-in-source",
                    say("entry {number}: the passage is not in {source}", number=number,
                        source=why),
                    hint="copy the words from the source rather than retyping them, marking "
                    "words left out with [...]"), *found]  # fmt: skip
    moved = claims.compare_pair(passage.passage, _MARKER.sub(" ", one.sentence))
    if moved is not None and moved.code in CLAIM_CODES:
        code, lead = CLAIM_CODES[moved.code]
        found.append(_of(one, code,
                         say("entry {number}: {lead}: {moved}", number=number, lead=lead,
                             moved=moved.message.values["moved"]), WARN,
                         "keep the work's hedges, limits and negations, and association "
                         "where it found an association; if the move is meant, nothing needs "
                         "doing"))  # fmt: skip
    return found


def _of(one: Citing, code: str, message: str, severity: str = FAIL,
        hint: str | None = None) -> Finding:  # fmt: skip
    """A finding on a citing sentence, at the sentence."""
    return Finding(GATE, code, message, severity, one.path, one.line,
                   context=_shown(one.sentence), hint=hint)  # fmt: skip


def _source_text(one: Citing, passage: Passage, file: Path,
                 read: dict[Path, str | Exception]) -> tuple[str | None, str]:  # fmt: skip
    """The text the passage is looked for in, and what it is called; None and why where
    there is none."""
    if passage.source == ABSTRACT:
        if one.abstract is None:
            return None, one.no_abstract or say(
                "its abstract was not asked for (no --lookup)")  # fmt: skip
        if not one.abstract.strip():
            return None, one.no_abstract or say("Europe PMC holds no abstract of the work")
        return one.abstract, say("the abstract Europe PMC holds")
    from manuscript_guard.literature.sources import UnreadableSource, read_source

    if other_computer(passage.source, file.absolute().parent):
        return None, say(
            "{file} is on another computer, and is not looked for: on Windows that alone signs "
            "you in there. Copy it beside the report's passages and name it there",
            file=passage.source,
        )
    path = (file.parent / passage.source).resolve()
    if not path.is_file():
        return None, say("{file} is not there", file=passage.source)
    if path not in read:
        try:
            read[path] = read_source(path)
        except (UnreadableSource, OSError) as exc:
            read[path] = exc
    text = read[path]
    if isinstance(text, Exception):
        return None, say("{file} could not be read ({error})", file=passage.source,
                         error=str(text))  # fmt: skip
    return text, passage.source


def _judged(passage: Passage, one: Citing) -> list[Finding]:
    if not passage.support:
        return []
    if names_a_model(passage.judged_by):
        return [_of(one, "report-judgement-not-human",
                    say("entry {number}: {judge} cannot judge a passage: only a person can",
                        number=one.number, judge=repr(passage.judged_by)),
                    hint="a person reads the passage against the sentence and signs it with their "
                    "name")]  # fmt: skip
    if passage.support == "does-not":
        return [_of(one, "report-passage-does-not-support",
                    say("entry {number}: {judge} judged that the passage does not support the "
                        "sentence", number=one.number, judge=passage.judged_by),
                    hint="say less, cite another work, or take the sentence out")]  # fmt: skip
    if passage.support == "partly":
        return [_of(one, "report-passage-partly-supports",
                    say("entry {number}: {judge} judged that the passage supports the sentence in "
                        "part", number=one.number, judge=passage.judged_by), WARN)]  # fmt: skip
    return []
