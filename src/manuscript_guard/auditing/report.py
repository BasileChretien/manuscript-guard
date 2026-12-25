"""The audit's report, in sections, as text and as JSON.

What was read and what was not comes first, then a section for each kind of check:

* Membership: each number against the outputs given, and what a match is worth there. With
  no outputs given, no number is compared, and the report says so at its top.
* Arithmetic: numbers held to the ones beside them, which needs no outputs: a table's
  totals to the counts they total, a characteristic's categories to their column's n, and a
  flow printed as a nested list to its own arithmetic (`stats.flows`).
* Abstract against Results: each number of the Abstract looked for where the paper reports,
  and each of its intervals and tests held to its one counterpart there
  (`auditing.abstract`).
* Small cells recoverable by subtraction: each count held back ("<5") that a total beside it
  gives away, with the count it can only be.
* Writing (G6) and Language (G14): the gates `check` runs on the words, on a project made for
  the paper (`auditing.gates`).
* References (G7): the reference list counted, and the numbered citations held to it; what
  the registries said, with `--lookup`.
* Journal (G4), with `--journal`: the main document held to the journal's profile, what was
  not checked, and the profile's rules no gate checks (`auditing.journal`).
* Document, with `--journal`: what each .docx holds besides its text (`auditing.document`),
  and with `--authors` each author named where the journal's review is blind.
* Causal words, with `--design`: each sentence of the Abstract, the Discussion and the
  Conclusion that claims a cause with no hedge, negation or citation (`auditing.causal`).
* Baseline tables, with `--design trial`: each table captioned as of baseline
  characteristics that has a column of P values (`auditing.baseline`).
* Cited sentences, with `--cited`: how many rows the file holds and what was not read
  (`auditing.cited`); the sentences themselves are in the file only.
* Self-citation, with `--journal` and `--authors` or `--lookup`: the references whose
  registry record lists an author, and those the journal published (`auditing.selfcite`).

`--strict` counts the numbers not found in the outputs, a paper or a stretch of one that
could not be read, an audit that read no number, and what is exact arithmetic: a total that
its counts do not add up to (`sum-off`), categories that add up to more than their column's
n (`over-header-n`; a note where by no more than rounding weighted counts can make, Basile,
2026-11-11), and a count held back that a printed total gives away
(`count-recoverable`), a flow whose arithmetic does not hold under a heading, a caption or a
paragraph that names a flow (`flow-broken`; under none it is a note, Basile, 2026-10-29), and an
interval or a test of the Abstract that differs from its counterpart where the paper reports
(`abstract-conflict`); and an author named in a document the journal reviews blind
(`blind-document-names-author`, Basile, 2026-10-29). Nothing else is counted: the P worked
out from a statistic, G6 and G14 (the author, 2026-10-28), G7's findings, a count held back
that only a column's n gives away, which holds only where none of the column lacks the
characteristic, a number of the Abstract not found where the paper reports (the author,
2026-10-28), G4's findings and the Document section's counts, the
causal words, the cited sentences and the self-citation counts (Basile, 2026-10-29).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from operator import is_
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.auditing import spreads
from manuscript_guard.findings import (
    FAIL,
    INFO,
    WARN,
    Finding,
    Report,
    cut,
    lines_withheld,
    placed_at,
    posix_path,
    withhold,
)
from manuscript_guard.keys import NONE, Keyed, keyed_json, paths_of, statistic
from manuscript_guard.said import in_turn, ours, say, with_said

if TYPE_CHECKING:
    from manuscript_guard.audit import Unwritten

#: The report's sections, each a sentence of its own: `compare` says a finding of the audit
#: after its section's name.
INPUTS = say("Inputs")
MEMBERSHIP = say("Numbers in the outputs")
ARITHMETIC = say("Arithmetic")
SMALL_CELLS = say("Small cells recoverable by subtraction")
ABSTRACT = say("Abstract against Results")
#: Where the Abstract against Results looks for an Abstract's number, as each number not
#: found says and the heading over them: "found nowhere the paper reports" said more than
#: was searched, as the main text's Introduction and Discussion are not. Every other section
#: is searched (Basile, 2026-11-11), so a number under "Participants" is found.
ABSTRACT_SEARCHED = say(
    "the tables or any part of the paper but the Introduction and its material, the Discussion "
    "with its limitations, an interpretation, a conclusion or a closing summary, a summary of the "
    "paper, the title page, the back matter and the notes"
)
WRITING = say("Writing (G6)")
LANGUAGE = say("Language (G14)")
REFERENCES = say("References (G7)")
JOURNAL = say("Journal (G4)")
#: G4's notes on what the statements say, whatever the journal (`auditing.statements`).
STATEMENTS = say("Statements (G4)")
DOCUMENT = say("Document")
DISPLAYS = say("Tables and figures (G2)")
CAUSAL = say("Causal words")
CITED = say("Cited sentences")
SELF_CITATION = say("Self-citation")
PACKAGE = say("Package")
#: What the numbers set aside as conventions and references are, as the report's top says.
SET_ASIDE = "(years, citation and figure numbers, the 95 of a 95% CI and the like)"
#: What the report says at its top where no outputs were given.
NO_OUTPUTS = "No outputs given: no number was compared with the analysis"
#: How many items of one kind are listed for one file before only a count.
LISTED = 40
#: The headings the questions to the author and the notes on their answers are shown under,
#: apart from the findings (`question`).
QUESTIONS = "Questions for the author (not counted by --strict):"
ANSWERS = "On the answers given (a note, not counted by --strict):"


def _asked(pdf: str) -> dict[str, str]:
    """Each question by its code, as asked where the papers read are all PDFs ("all"), PDFs
    beside papers of another kind ("some"), or none ("")."""
    from manuscript_guard.auditing import abstract

    if pdf == "all":
        return {abstract.ASKED_NO_ABSTRACT: abstract.ASK_NO_ABSTRACT_PDF,
                abstract.ASKED_NO_RESULTS: abstract.ASK_NO_RESULTS_PDF}  # fmt: skip
    if pdf == "some":
        return {abstract.ASKED_NO_ABSTRACT: abstract.ASK_NO_ABSTRACT_MIXED,
                abstract.ASKED_NO_RESULTS: abstract.ASK_NO_RESULTS_MIXED}  # fmt: skip
    return {abstract.ASKED_NO_ABSTRACT: abstract.ASK_NO_ABSTRACT,
            abstract.ASKED_NO_RESULTS: abstract.ASK_NO_RESULTS}  # fmt: skip


def _a_pdf(report) -> str:
    """Whether the papers read, figures aside, are all PDFs, which cannot be given a heading
    ("all"), PDFs beside papers of another kind ("some"), or none (""). The question is asked
    once for the run, so a mixed run is asked in words true of both (round 2 of #697, and
    the check of 643700b)."""
    papers, pdfs = getattr(report, "papers", ()), getattr(report, "pdfs", None) or {}
    if not pdfs:
        return ""
    other = any(path.suffix.lower() in (".docx", ".md", ".markdown", ".txt", ".tex")
                for path in papers)  # fmt: skip
    return "some" if other else "all"


@dataclass(frozen=True)
class Item:
    """One thing the report says, in the shape `check --json` gives a finding, with its
    section and whether `--strict` counts it."""

    section: str
    gate: str
    code: str
    message: str
    severity: str
    counted: bool
    path: Path | None = None
    line: int | None = None
    context: str | None = None
    hint: str | None = None
    #: What says where its line stands, where that is not its path's: a converted .docx's
    #: text, which G6, G14 and G4 read (`auditing.paragraphs`).
    placer: object = None
    #: What `--json` gives beside it: for the short forms used and not defined, and for the
    #: names from the code, each with G14's warning on it and its place
    #: (`auditing.undefined.listed`); for a paper's entries not sorted, each with its note
    #: and its place (`auditing.unsorted`).
    listed: dict | None = None
    #: Whether it is a question to the author (`question`), which `--json` marks.
    question: bool = False
    #: What a referee's draft says of a question in its place (`draft`), naming no flag: ""
    #: for a question the draft leaves to the author whole.
    refereed: str = ""
    #: What it is about, the digest of its sentence and its offset there, which make its key
    #: in `--json` (`keys`), as a finding's do.
    subject: str | None = field(default=None, compare=False)
    sentence: str | None = field(default=None, compare=False)
    at: int | None = field(default=None, compare=False)
    #: As a finding's (`findings.Finding`): the words a key from the context is made of, where
    #: they held a key, and the subject as it was withheld. Never shown.
    keyed_on: str | None = field(default=None, compare=False, repr=False)
    withheld_subject: str | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        """A key, token or password in what the item says is said as `[key withheld]`, as a
        finding's is, from the moment it is made (`findings.withhold`): in the paper's line it
        quotes, or in the name of the file a note is about. In what `--json` lists beside it as
        well; its `path` names the file as it is, which a program opens."""
        withhold(self, "refereed")
        if self.listed:
            object.__setattr__(self, "listed", _all_withheld(self.listed))

    def keyed(self) -> Keyed:
        return Keyed(self.gate, self.code, self.subject, self.sentence, self.at,
                     self.keyed_on or self.context, self.message, paths_of(self.path))

    def as_dict(self, routed: bool = True) -> dict:
        """The item as `--json` gives it, with no route where nobody here is to work on the
        paper: one read in confidence, or a comparison's."""
        from manuscript_guard.guide.routes import audited_route

        said = {
            "section": self.section, "gate": self.gate, "code": self.code,
            "severity": self.severity, "counted": self.counted, "question": self.question,
            "message": self.message,
            "path": None if self.path is None else posix_path(self.path), "line": self.line,
            "context": self.context, "hint": self.hint,
            "route": audited_route(self) if routed else None,
            **(self.listed or {}),
        }  # fmt: skip
        return keyed_json([self.keyed()], [with_said(said)])[0]


def _all_withheld(said: Any) -> Any:
    """`said`, a JSON value, with each key withheld from every line of its texts, but for a
    file's `path` and a finding's `key`, which a program reads; `said` itself where none
    holds one."""
    if isinstance(said, str):
        shown = lines_withheld(said)
        return said if shown == said else shown
    if isinstance(said, dict):
        now = {name: one if name in ("path", "key") else _all_withheld(one)
               for name, one in said.items()}  # fmt: skip
        return said if all(now[name] is one for name, one in said.items()) else now
    if isinstance(said, list):
        listed = [_all_withheld(one) for one in said]
        return said if all(map(is_, listed, said)) else listed
    return said


def about(item: Item, subject: str | None, sentence: str | None = None,
          at: int | None = None) -> Item:  # fmt: skip
    """`item` with what its key is made of (`keys`)."""
    return replace(item, subject=subject, sentence=sentence, at=at)


def of_number(item: Item, found) -> Item:
    """`item`, said of a number or a statistic `found` (`audit.Candidate`,
    `audit.Disagreement`), keyed by it as typed and by its sentence."""
    typed = getattr(found, "subject", None) or getattr(found, "text", None)
    return about(item, None if typed is None else statistic(typed),
                 getattr(found, "sentence", None), getattr(found, "at", None))


def question(section: str, code: str, message: str, path: Path | None = None,
             line: int | None = None, context: str | None = None,
             refereed: str = "") -> Item:  # fmt: skip
    """A question to the author: a finding of its own kind, where no exact rule can decide,
    that says what the audit saw, asks one question and names the answer that ends it. It
    never fails and never counts, at INFO, and the reports show it apart, under
    `QUESTIONS` (Basile, 2026-11-16, decision 27); one asked of a number stands at it."""
    return Item(section, "audit", code, message, INFO, False, path, line, context,
                question=True, refereed=refereed)  # fmt: skip


def items(report) -> list[Item]:
    """Everything the report says, item by item, in the order of its sections."""
    found = [
        *(Item(INPUTS, "audit", "unreadable", said, FAIL, True) for said in report.unreadable),
        *(Item(INPUTS, "audit", "output-not-read", said, WARN, False) for said in report.skipped),
        *(_notice("passed-over", said) for said in report.passed_over),
        *(_notice("not-audited", said) for said in report.not_audited),
        *(_notice("headings-read", said) for said in report.headings),
    ]
    if not report.examined:
        found.append(about(Item(INPUTS, "audit", "nothing-read", "the audit read no number in "
                                "what it was given, so nothing was checked", FAIL, True),
                           NONE, NONE))  # fmt: skip
    found += [
        of_number(Item(MEMBERSHIP, "audit", "not-found",
                       say("{number} is in no output given", number=c.text),
                       FAIL, True, c.source, c.line, c.context), c)
        for c in report.unmatched
    ]  # fmt: skip
    found += [
        of_number(Item(MEMBERSHIP, "audit", "found-only-as-a-rounding",
                       say("{number} is in the outputs only as a rounding of a number there",
                           number=c.text), INFO, False,
                       c.source, c.line, c.context), c)
        for c in report.rounded
    ]  # fmt: skip
    found += [
        of_number(Item(MEMBERSHIP, "audit", "found-only-as-a-percentage",
                       say("{number} is in the outputs only as a percentage of {of}",
                           number=c.text, of=of), INFO, False,
                       c.source, c.line, c.context), c)
        for c, of in report.as_percentage
    ]  # fmt: skip
    found += [
        of_number(Item(MEMBERSHIP, "audit", "not-found-on-a-reference-line",
                       say("{number} is in no output given, on a line read as a reference entry",
                           number=c.text), WARN, False,
                       c.source, c.line, c.context), c)
        for c in report.reference_like
    ]  # fmt: skip
    found += [
        of_number(Item(MEMBERSHIP, "audit", "not-found-in-a-name",
                       say("{number} is in no output given, and is read as a name with a digit "
                           "in it", number=c.text), WARN, False,
                       c.source, c.line, c.context), c)
        for c in report.names
    ]  # fmt: skip
    found += [
        of_number(Item(ARITHMETIC, "audit", d.code, d.message, WARN, False, d.source, d.line,
                       d.context), d)
        for d in report.disagreements
    ]  # fmt: skip
    found += _arithmetic_questions(report)
    found += [
        Item(ARITHMETIC, "audit", "sum-off", d.message, FAIL, True, d.source, d.line, d.context)
        for d in report.sums_off
    ]  # fmt: skip
    found += [
        Item(ARITHMETIC, "audit", "over-header-n", d.message, FAIL, True, d.source, d.line,
             d.context)
        for d in report.over_n
    ]  # fmt: skip
    found += [
        Item(ARITHMETIC, "audit", "over-header-n", d.message, INFO, False, d.source, d.line,
             d.context)
        for d in report.over_n_rounding
    ]  # fmt: skip
    found += [
        Item(ARITHMETIC, "audit", "mean-not-assessable", d.message, INFO, False, d.source,
             d.line, d.context)
        for d in report.means_not_assessable
    ]  # fmt: skip
    found += [
        Item(ARITHMETIC, "audit", "whole-numbers-unfound",
             say("--whole-numbers {label}: no mean was read in a row whose label holds it",
                 label=repr(label)), INFO, False)
        for label in report.whole_numbers_unfound
    ]  # fmt: skip
    found += spreads.items(report)
    found += _non_negative_items(report)
    found += _flow_items(report)
    found += _abstract_items(report.abstract, _a_pdf(report), report.placers)
    found += [
        Item(SMALL_CELLS, "G2", "count-recoverable", d.message, FAIL, True, d.source, d.line,
             d.context)
        for d in report.recovered
    ]  # fmt: skip
    found += [
        Item(SMALL_CELLS, "G2", "count-recoverable",
             say("{finding}, if none of the column lacks the characteristic",
                 finding=ours(d.message)),
             WARN, False, d.source, d.line, d.context)
        for d in report.recovered_by_n
    ]  # fmt: skip
    for run in report.gates:
        if run.note:
            found.append(about(Item(WRITING, "G6", "gates-not-run", run.note, INFO, False,
                                    run.paper), Path(run.paper).name, NONE))  # fmt: skip
        for section, findings in ((WRITING, run.writing), (LANGUAGE, run.language),
                                  (STATEMENTS, run.statements)):  # fmt: skip
            found += [_from_finding(section, finding, run.places) for finding in findings]
    for census in report.references:
        found += [
            about(Item(REFERENCES, "G7", p.code, p.message, WARN, False, p.path or census.path,
                       p.line), p.subject, getattr(p, "sentence", None))
            for p in census.problems
        ]  # fmt: skip
        found += _printed_items(census)
    for looked in report.lookups or []:
        entry = looked.entry
        where = entry.path or looked.path
        if not looked.came:
            found.append(about(Item(REFERENCES, "G7", "would-ask",
                                    _would_ask(entry.label, looked.asked),
                                    INFO, False, where, entry.line), entry.label))  # fmt: skip
            continue
        found.append(about(Item(REFERENCES, "G7", "looked-up",
                                say("{label}: asked {asked}, answered from the records kept"
                                    if looked.came == "kept" else "{label}: asked {asked}",
                                    label=entry.label, asked=looked.asked),
                                INFO, False, where, entry.line), entry.label))  # fmt: skip
        found += [
            about(Item(REFERENCES, "G7", p.code, p.message, p.severity, False, p.path, p.line,
                       hint=p.hint), p.subject)
            for p in looked.problems
        ]  # fmt: skip
    found += _title_items(report)
    found += display_items(report)
    if getattr(report, "registration", None) is not None:
        from manuscript_guard.auditing.registration import findings as registration

        found += registration(report.registration)
    return (found + _journal_items(report.journal) + _document_items(report)
            + _causal_items(report.causal) + _baseline_items(report.baseline)
            + _cited_items(report.cited)
            + _self_citation_items(report.self_citation)
            + list(getattr(report.package, "found", [])))  # fmt: skip


def _would_ask(label: str, asked: str) -> str:
    """What a dry run would ask of one entry."""
    return say("{label}: would ask {asked}", label=label, asked=asked)


def _notice(kind: str, said: str) -> Item:
    """A note of the kind `kind` on what was read of the inputs, keyed by the file or the
    part it is about, which its reader gives (`keys.Notice`)."""
    return about(Item(INPUTS, "audit", kind, said, INFO, False), getattr(said, "subject", None),
                 NONE)  # fmt: skip


def _arithmetic_questions(report) -> list[Item]:
    """Each question asked of a number that may fit after all, at the number: a P larger than
    its statistic gives in a paper that says its P values are adjusted, a P a one-sided test
    gives in a paper that says its tests are one-sided, a share off its column's n in a table
    that says it is weighted (`auditing.adjusted`, decision 31 and Basile, 2026-12-02)."""
    return [of_number(question(ARITHMETIC, d.code, d.message, d.source, d.line, d.context,
                               d.refereed), d)
            for d in getattr(report, "arithmetic_asked", [])]  # fmt: skip


def display_items(report) -> list[Item]:
    """What G2 says of each paper's tables and figures (`auditing.displays`), and of the
    pointers to the supplement, held to the legends of every paper given: each at its place."""
    from manuscript_guard.auditing.displays import supplement_findings

    runs = [run for run in report.gates if getattr(run, "displays", None) is not None]
    found = [_from_finding(DISPLAYS, finding, run.places) for run in runs
             for finding in (*run.displays.findings, *run.displays.notes)]  # fmt: skip
    places = {Path(run.paper).resolve(): run.places for run in runs}
    more, notes = supplement_findings([run.displays for run in runs])
    return found + [_from_finding(DISPLAYS, finding,
                                  places.get(Path(finding.path).resolve()) if finding.path
                                  else None) for finding in (*more, *notes)]  # fmt: skip


def displays_counted(report) -> int:
    """How many kinds of the papers' main texts G2 counted from their legends."""
    return sum(run.displays.counted for run in report.gates
               if getattr(run, "displays", None) is not None)  # fmt: skip


def _displays(report, show) -> list[str]:
    """The section on the tables and figures: each finding at its place, then the notes."""
    said = display_items(report)
    lines: list[str] = []
    for item in (one for one in said if one.severity != INFO):
        where = (show.within(item.path, item.placer).located(item.path, item.line)
                 if item.path is not None else "-")  # fmt: skip
        lines += [f"  [{item.severity.upper():4}] {item.gate} {where}",
                  f"         {item.message}"]  # fmt: skip
        if item.context:
            lines.append(f"         > {item.context}")
        if item.hint:
            lines.append(f"         hint: {item.hint}")
    if not lines and displays_counted(report):
        # A pointer past the legends is said only where none was left unchecked (the fix-only
        # round on f0bd603 of #837).
        unchecked = any(item.severity == INFO for item in said)
        lines.append("  Each table and figure counted from its legends is cited, in the order of "
                     "its number" + ("." if unchecked else
                                     ", and nothing points at one the legends do not number."))
    return lines + [f"  {show(item.path)}: {item.message}" if item.path is not None
                    else f"  {item.message}" for item in said if item.severity == INFO]


def _title_items(report) -> list[Item]:
    """What is said of each entry with no DOI and no PMID that a reader is to look at: what
    a dry run would ask of Crossref, and, with `--lookup` or without it, each one to check by
    hand, a note with why (`by_title.reason`). The tile counts the same entries (round 1 of
    #650). One found is said as the DOI it gave is asked about (`by_title.look_up_all`); a
    web page or a legal text no DOI is expected of is listed in the section only. The entries
    not sorted are one note for each paper (`auditing.unsorted`, decision 16)."""
    from manuscript_guard.auditing import by_title, unsorted

    looked_up = report.lookups is not None
    unreached = bool(getattr(report, "unreached", ""))
    papers: dict[Path, list[Item]] = {}
    for one in by_title.without_identifier(report):
        entry, where = one.entry, one.entry.path or one.path
        why = by_title.reason(one, looked_up)
        found = papers.setdefault(one.path, [])
        if looked_up and one.asked and not one.came:
            found.append(about(Item(REFERENCES, "G7", "would-ask",
                                    _would_ask(entry.label, one.asked),
                                    INFO, False, where, entry.line), entry.label))  # fmt: skip
        elif why in by_title.REASONS:
            found.append(about(Item(REFERENCES, "G7", by_title.CODES[why],
                                    say("{label}: {note}", label=entry.label,
                                        note=by_title.said(one, looked_up, unreached=unreached)),
                                    INFO, False, where, entry.line), entry.label))  # fmt: skip
    placers = report.placers

    def at(path: Path | None, line: int | None) -> str:
        # A .docx's entry by its heading and paragraph, as the audit places things there.
        placer = placers.get(path) if path is not None else None
        return placer.said(line) if placer is not None else say("line {line}", line=line)

    return [item for found in papers.values() for item in unsorted.one_finding(found, at)]


def _non_negative_items(report) -> list[Item]:
    from manuscript_guard.auditing.skew import items as non_negative

    return non_negative(report)


def _printed_items(census) -> list[Item]:
    """What is said of a PDF's reference list: entries not told apart, and each identifier
    not looked up since it may go on on the next line (`references.census_of_printed`)."""
    from manuscript_guard.auditing.measured import measured
    from manuscript_guard.auditing.references import UNTOLD

    found = []
    if census.style == UNTOLD:
        # A warning, by how often it was right on real papers (`auditing.measured`).
        found.append(measured(Item(REFERENCES, "G7", "entries-not-told-apart",
                                   untold_said(census.untold), INFO, False,
                                   census.path)))  # fmt: skip
    found += [Item(REFERENCES, "G7", "identifier-not-sent",
                   say("{identifier}: {not_sent}", identifier=said, not_sent=NOT_SENT), INFO,
                   False, census.path, line) for line, said in census.unsent]  # fmt: skip
    return found


def untold_said(why: str) -> str:
    """What is said of a PDF's reference list whose entries could not be told apart."""
    return say(
        "its entries could not be told apart ({why}): each DOI and PMID is counted and looked up "
        "alone, one that ends a line among them, and no citation is held to an entry or to their "
        "count",
        why=why,
    )


#: What is said of an identifier that ends a line its entry goes on after.
NOT_SENT = say("not looked up: it may continue on the next line")


def _causal_items(read) -> list[Item]:
    """Each sentence that claims a cause, a warning not counted; and each file none of whose
    sentences was read, as a note."""
    if read is None:
        return []
    from manuscript_guard.auditing.causal import CODE, HINT, said

    return [
        *(Item(CAUSAL, "audit", CODE, said(one), WARN, False, one.path, one.line, one.sentence,
               HINT) for one in read.found),
        *(Item(CAUSAL, "audit", "causal-words-not-read", _unplaced(path), INFO, False, path)
          for path in read.unplaced),
        *(Item(CAUSAL, "audit", "causal-words-not-read",
               say("{file}: {note}", file=path.name, note=note), INFO, False,
               path) for path, note in read.notes),
    ]  # fmt: skip


def _baseline_items(read) -> list[Item]:
    from manuscript_guard.auditing.baseline import items as baseline_items

    return baseline_items(read)


def _unplaced(path: Path) -> str:
    return say(
        "{file}: no heading names its Abstract, Discussion or Conclusion, so none of its "
        "sentences was read for causal words",
        file=path.name,
    )


def _cited_items(read) -> list[Item]:
    """The cited sentences: how many rows the file holds, never a sentence; what was not
    listed; and what Europe PMC would be asked, on a dry run."""
    if read is None:
        return []
    found = [Item(CITED, "audit", "cited-written", _cited_said(read), INFO, False,
                  read.written)]  # fmt: skip
    found += [Item(CITED, "audit", "cited-not-listed", note, INFO, False, path)
              for path, note in read.notes]  # fmt: skip
    if read.dry_run:
        found += [Item(CITED, "audit", "would-ask", _would_ask(one.entry.label, one.asked),
                       INFO, False, one.entry.path, one.entry.line)
                  for one in read.fetched or []]  # fmt: skip
    return found


def _cited_said(read) -> str:
    """How many rows the file holds, and what more is in it."""
    rows = len(read.rows)
    sentences = len({(row.path, row.line, row.sentence) for row in read.rows})
    listed = sum(1 for row in read.rows if row.entry is not None)
    said = [
        say(
            "{rows}, one for each work a citation names, in {sentences}; {listed} with its entry "
            "of the reference list, {unlisted} with none",
            rows=say("{count} row" if rows == 1 else "{count} rows", count=rows),
            sentences=say(
                "{count} sentence" if sentences == 1 else "{count} sentences", count=sentences
            ),
            listed=listed,
            unlisted=rows - listed,
        )
    ]
    if read.written is not None:
        said.append(say("written to {file}", file=read.written))
    fetched = read.fetched
    if fetched and not read.dry_run:
        from manuscript_guard.lookup.http import NOT_ASKED

        # A work not sent, no registry having been reached, is not said as asked (round 3
        # of #1110).
        unsent = sum(1 for one in fetched if one.answer.get("why") == NOT_ASKED)
        asked = len(fetched) - unsent
        found = sum(1 for one in fetched if one.answer.get("abstract"))
        if asked:
            said.append(
                say(
                    "Europe PMC asked of {asked} work, {found} with an abstract"
                    if asked == 1
                    else "Europe PMC asked of {asked} works, {found} with an abstract",
                    asked=asked,
                    found=found,
                )
            )
        if unsent:
            said.append(
                say(
                    "{count} work not asked of Europe PMC, no registry having been reached"
                    if unsent == 1
                    else "{count} works not asked of Europe PMC, no registry having been reached",
                    count=unsent,
                )
            )
    if read.author_year or read.pandoc:
        said.append(
            say(
                "not listed: {author_year} citation(s) by author and year, {pandoc} pandoc "
                "citation(s) by key",
                author_year=read.author_year,
                pandoc=read.pandoc,
            )
        )
    return in_turn(said)


def _self_citation_items(said) -> list[Item]:
    """The self-citation counts, each with its list of entries; none counted."""
    if said is None:
        return []
    if said.note:
        return [Item(SELF_CITATION, "audit", "self-citation-not-counted", said.note, INFO,
                     False)]  # fmt: skip
    found = [Item(SELF_CITATION, "audit", "self-citation-read", _looked_said(said), INFO, False)]
    if said.authors_note:
        found.append(Item(SELF_CITATION, "audit", "self-citation-not-counted",
                          said.authors_note, INFO, False))  # fmt: skip
    found += [Item(SELF_CITATION, "audit", "self-citation-author",
                   say("{author}: {references}, whose registry record lists an author of that "
                       "family name and first initial", author=author.shown,
                       references=_entries_said(listed)), INFO, False)
              for author, listed in said.authors]  # fmt: skip
    if said.journal:
        found.append(Item(SELF_CITATION, "audit", "self-citation-journal",
                          say("{journal}: {references}, published in it by what the registries "
                              "say", journal=said.journal,
                              references=_entries_said(said.in_journal)), INFO, False))  # fmt: skip
    return found


def _entries_said(listed: list) -> str:
    count = len(listed)
    said = say("{count} reference" if count == 1 else "{count} references", count=count)
    if not listed:
        return said
    return say(
        "{references} ({entries})", references=said, entries=[one.entry.label for one in listed]
    )


def _looked_said(said) -> str:
    return say(
        "{count} entry looked up, {no_people} of them with no author list from a registry and "
        "{no_journal} with no journal; {unlooked} not looked up, having no DOI or PMID, and not "
        "counted"
        if said.looked == 1
        else "{count} entries looked up, {no_people} of them with no author list from a registry "
        "and {no_journal} with no journal; {unlooked} not looked up, having no DOI or PMID, and "
        "not counted",
        count=said.looked,
        no_people=said.no_people,
        no_journal=said.no_journal,
        unlooked=said.unlooked,
    )


def _journal_items(run) -> list[Item]:
    """G4 held to the journal's profile: its findings, none counted; what it did not check,
    and the profile's rules no gate checks, as notes."""
    if run is None:
        return []
    if run.note:
        found = [Item(JOURNAL, "G4", "journal-not-run", run.note, INFO, False, run.paper)]
    else:
        found = [_from_finding(JOURNAL, finding, run.places) for finding in run.findings]
    found += [Item(JOURNAL, "G4", "journal-not-checked",
                   say("not checked here: {what}", what=what), INFO,
                   False, run.profile) for what in run.skipped]  # fmt: skip
    found += [Item(JOURNAL, "G4", "journal-manual-rule",
                   say("to check by hand: {rule}", rule=rule), INFO,
                   False, run.profile, context=quote or None)
              for rule, quote in run.manual]  # fmt: skip
    found += [Item(JOURNAL, "G4", "journal-not-main-document",
                   say("{file} was read as the rest of the submission, and not held to the "
                       "journal's limits", file=other.name), INFO,
                   False, other) for other in run.others]  # fmt: skip
    return found


def _document_items(report) -> list[Item]:
    """What each .docx holds besides its text, none counted; and each author named in a
    document the journal reviews blind, each counted."""
    from manuscript_guard.auditing.document import described

    found: list[Item] = []
    for facts in report.documents:
        held = (facts.insertions + facts.deletions + facts.moves + facts.comments + facts.hidden
                + facts.unseen + facts.zero_width + facts.to_a_model)
        found.append(Item(DOCUMENT, "audit", "document-unreadable" if facts.note else
                          "document-holds", described(facts), INFO if facts.note or not held
                          else WARN, False, facts.path))  # fmt: skip
        found += [Item(DOCUMENT, "audit", "document-person",
                       say("{where}: {person}", where=where, person=name), INFO, False,
                       facts.path) for where, name in facts.people]  # fmt: skip
    run = report.journal
    if run is not None:
        found += [Item(DOCUMENT, "audit", f.code, f.message, FAIL, True, f.path, f.line,
                       f.context, f.hint) for f in run.named]  # fmt: skip
        if run.blind_note:
            found.append(Item(DOCUMENT, "audit", "authors-not-looked-for", run.blind_note,
                              INFO, False, run.paper))  # fmt: skip
    return found


def _flow_items(report) -> list[Item]:
    """Each flow whose arithmetic does not hold, and each note on one."""
    return [
        *(Item(ARITHMETIC, "audit", "flow-broken", d.message, FAIL, True, d.source, d.line,
               d.context) for d in report.flows_broken),
        *(Item(ARITHMETIC, "audit", "flow-note", d.message, INFO, False, d.source,
               d.line or None, d.context or None) for d in report.flow_notes),
    ]  # fmt: skip


def _abstract_items(read, pdf: str = "", placers: dict | None = None) -> list[Item]:
    """What the Abstract against Results says, item by item: a conflict counted, the rest
    not; where there is nothing to compare, the question to the author in place of the
    reason, or the reason where they answered; and each note on the answers given. Once
    compared, each question asked of a number, at the number, the places it names said as
    the report says a place (`placers`)."""
    if read is None:
        return []
    from manuscript_guard.auditing.abstract import (
        ASKED_BACKGROUND,
        ASKED_ONLY_IN,
        ask_background,
        asked_only_in,
        found_key,
        referee_background,
        referee_only_in,
    )
    from manuscript_guard.auditing.measured import measured

    show = _Show(None, placers)
    # Each said once of the run, keyed by its code alone.
    answered = [about(Item(ABSTRACT, "audit", one.code, one.said, INFO, False), NONE, NONE)
                for one in getattr(read, "answered", [])]  # fmt: skip
    if not read.compared:
        asked = getattr(read, "question", "")
        if asked:
            return [*answered, about(question(ABSTRACT, asked, _asked(pdf)[asked]), NONE, NONE)]
        return [*answered, about(Item(ABSTRACT, "audit", "abstract-not-compared",
                                      say("not compared: {why}", why=read.why_not),
                                      INFO, False),
                                 NONE, NONE)]  # fmt: skip
    def at(found_in: Path, line: int, path: Path) -> str:
        return show.at(found_in, line) if found_in == path else show.located(found_in, line)

    def found_at(c) -> str:
        # Where it was found: the first place in reading order, under the heading over it
        # where the place does not name it, and how many more (Basile, 2026-12-16).
        places = getattr(read, "found_at", {}).get(found_key(c), ())
        if not places:
            return ""
        found_in, titles, line = places[0]
        said = at(found_in, line, c.source)
        if titles and titles[-1] not in said:
            said = say("{place} ({heading})", place=said, heading=titles[-1])
        if len(places) > 1:
            said = say("{place} and {count} more", place=said, count=len(places) - 1)
        return said

    def rounded(c) -> str:
        place = found_at(c)
        return say(
            "{number} in the Abstract is found only as a rounding of a number the paper "
            "reports, at {place}"
            if place
            else "{number} in the Abstract is found only as a rounding of a number the paper "
            "reports",
            number=c.text,
            place=place,
        )

    def met(c) -> str:
        place = found_at(c)
        return say(
            "{number} in the Abstract is found at {place}"
            if place
            else "{number} in the Abstract is found where the paper reports",
            number=c.text,
            place=place,
        )

    return [
        *answered,
        *(of_number(question(ABSTRACT, ASKED_ONLY_IN, asked_only_in(c.text, said, parts),
                             c.source, c.line, c.context, referee_only_in(c.text, said, parts)),
                    c)
          for c, said, parts in ((c, [(titles, at(found_in, line, c.source))
                                      for found_in, titles, line in places], parts)
                                 for c, places, parts in getattr(read, "only_in", []))),
        *(of_number(question(ABSTRACT, ASKED_BACKGROUND, ask_background(c.text),
                             c.source, c.line, c.context, referee_background(c.text)), c)
          for c in getattr(read, "unsourced", [])),
        *(of_number(Item(ABSTRACT, "audit", "abstract-conflict", d.message, FAIL, True,
                         d.source, d.line, d.context), d) for d in read.conflicts),
        # A note, by how often it was right on real papers (`auditing.measured`).
        *(measured(of_number(Item(ABSTRACT, "audit", "abstract-not-found",
                                  say("{number} in the Abstract is not found in {searched}",
                                      number=c.text, searched=ABSTRACT_SEARCHED), WARN, False,
                                  c.source, c.line, c.context), c))
          for c in read.not_found),
        *(of_number(Item(ABSTRACT, "audit", "abstract-rounded", rounded(c), INFO, False,
                         c.source, c.line, c.context), c)
          for c in read.rounded),
        *(of_number(Item(ABSTRACT, "audit", "abstract-found", met(c), INFO, False,
                         c.source, c.line, c.context), c) for c in getattr(read, "found", [])),
    ]  # fmt: skip


def _from_finding(section: str, finding: Finding, placer: object = None) -> Item:
    """A gate's finding on the paper as the audit's own. One with no subject whose line holds a
    key is keyed by the line as the gate quoted it, as in `check`, and not as it is printed:
    two lines that differ in their keys alone read alike, `[key withheld]`, and had one key."""
    from manuscript_guard.auditing.undefined import listed

    keyed = finding.keyed()
    return Item(section, finding.gate, finding.code, finding.message, finding.severity, False,
                finding.path, finding.line, finding.context, finding.hint,
                placer, listed(finding) or None, finding.question, subject=keyed.subject,
                sentence=keyed.sentence, at=keyed.at, keyed_on=finding.keyed_on,
                withheld_subject=finding.withheld_subject)  # fmt: skip


def words_of(run) -> list[Finding]:
    """G6's and G14's findings on a paper, its questions to the author left out: those are
    said apart (`asked_of_words`)."""
    return [finding for finding in (*run.writing, *run.language) if not finding.question]


def asked_of_words(report) -> list[str]:
    """What G14 asks the author of each paper, the short forms used and never defined
    (`auditing.undefined`) and each short form it asks of by itself, said with the report's
    other questions (`_notes`): at the place of the first form, which its message quotes, as
    the findings on the words say a place (`_placing`) after the paper's name, "paper.md, line
    3: 2 short forms ...", or by its path in the paper's folder in another file of it,
    "sections/methods.tex:3: ..."."""
    asked = []
    for run in report.gates:
        show = _Show(None, report.placers).within(run.paper, run.places)
        at = _placing(run.paper, show)
        for finding in run.language:
            if not finding.question:
                continue
            where = at(finding.path, finding.line)
            if finding.path is None or Path(finding.path) == Path(run.paper):
                where = f"{show(run.paper)}, {where}"
            asked.append(f"{where}: {finding.message}")
    return asked


def asked_of_numbers(report) -> list[str]:
    """Each question asked of a number of the arithmetic (`_arithmetic_questions`), said with
    the report's other questions (`_notes`) after its place, as the report says a place:
    "paper.md:12: ...", "paper.docx, Results, paragraph 3: ...", "paper.pdf, page 2, line
    14: ..."."""
    show = _Show(None, report.placers)
    return [f"{show.located(d.source, d.line)}: {d.message}"
            for d in getattr(report, "arithmetic_asked", [])]  # fmt: skip


def failed(report) -> bool:
    """What `--strict` fails on."""
    return any(item.counted for item in items(report))


def as_json(report, discrimination) -> str:
    """The report as `check --json` gives one: `ok` is what `--strict` would say."""
    listed = items(report)
    counts = {
        "files": len(report.papers),
        "outputs": len(report.backing_files),
        "numbers": report.examined,
        "classified": report.classified,
        "matched": len(report.matched),
        # Found only as a rounding of a number in the outputs: a match, not counted.
        "found_only_as_a_rounding": len(report.rounded),
        # Found only as a percentage of a proportion in the outputs: weaker, and not counted.
        "found_only_as_a_percentage": len(report.as_percentage),
        "not_found": len(report.unmatched),
        "not_found_on_reference_lines": len(report.reference_like),
        "not_found_names": len(report.names),
        "not_compared": report.uncompared,
        "totals_off": len(report.sums_off),
        "over_header_n": len(report.over_n),
        # Over by no more than rounding weighted counts can make: a note, not counted.
        "over_header_n_rounding": len(report.over_n_rounding),
        # Apart, as the text says them: --strict counts the first and not the second.
        "recoverable": len(report.recovered),
        "recoverable_by_n": len(report.recovered_by_n),
        "flows": report.flows_read,
        "flows_named": report.flows_named,
        "flows_broken": len(report.flows_broken),
        # The questions asked of numbers that may fit after all, by kind (decision 31).
        **_arithmetic_counts(report),
        **_abstract_counts(report.abstract),
        "reference_entries": sum(len(c.entries) for c in report.references),
        **_reader_counts(report),
        # Only where --lookup asked about a registration number the papers name.
        **({} if getattr(report, "registration", None) is None else
           {"registration_numbers": len(report.registration.asked)}),
        **_package_counts(report.package),
        **_baseline_counts(report.baseline),
    }
    worth = rounding = percentage = None
    if discrimination is not None and report.compared:
        worth = _worth_json(discrimination)
        # Only where a number was found as a rounding alone: the roundings counted in.
        rounding = _worth_json(_worth_of_roundings(report)) if report.rounded else None
        if report.as_percentage:
            share = _worth_of_percentages(report)
            percentage = {"whole_percentages": share.whole,
                          "one_decimal_percentages": share.one_decimal,
                          "verdict": share.verdict()}  # fmt: skip
    abstract = getattr(report.abstract, "discrimination", None)
    return json.dumps(
        {
            "ok": not any(item.counted for item in listed),
            "compared": report.compared,
            "counts": counts,
            "what_a_match_is_worth": worth,
            **({} if rounding is None else {"what_a_rounding_is_worth": rounding}),
            **({} if percentage is None else {"what_a_percentage_is_worth": percentage}),
            "abstract_compared": bool(report.abstract and report.abstract.compared),
            "what_an_abstract_match_is_worth":
                None if abstract is None else _worth_json(abstract),
            **({} if report.package is None else {"package_said": _package_said()}),
            **unwritten_said(report.not_written),
            "findings": keyed_json([item.keyed() for item in listed], [
                placed(item.as_dict(not report.in_confidence), item.path, item.line,
                       {item.path: item.placer} if item.placer is not None else report.placers)
                for item in listed]),  # fmt: skip
        },
        indent=2,
        # As `check --json`: a pipe on Windows is cp1252.
        ensure_ascii=True,
    )


def unwritten_said(files: Iterable[Unwritten]) -> dict[str, list[dict[str, str]]]:
    """`not_written` of the audit's `--json`, there only where a file asked for is missing."""
    return {} if not files else {"not_written": [
        {"option": one.option, "path": lines_withheld(posix_path(one.path)), "why": one.why}
        for one in files]}  # fmt: skip


def _worth_json(worth) -> dict:
    return {"integers_1_100": worth.small_integers, "integers_1_1000": worth.medium_integers,
            "two_decimals": worth.two_decimals, "verdict": worth.verdict()}  # fmt: skip


def _package_said() -> str:
    from manuscript_guard.auditing.package import WORDING

    return WORDING


def _package_counts(read) -> dict[str, int]:
    if read is None:
        return {}
    from manuscript_guard.auditing.package import counts

    return counts(read)


def _baseline_counts(read) -> dict[str, int]:
    from manuscript_guard.auditing.baseline import counts

    return counts(read)


def _reader_counts(report) -> dict[str, int]:
    """The counts of what `--journal` and `--authors` read, where either was given."""
    counts: dict[str, int] = {}
    run = report.journal
    if run is not None:
        counts["journal_findings"] = len(run.findings)
        counts["journal_manual_rules"] = len(run.manual)
        counts["authors_named"] = len(run.named)
    # A PDF's are not read, and are not counted as none (`auditing.document.pdf_facts`).
    word = [facts for facts in report.documents if not facts.pdf]
    if word:
        for key, name in (("tracked_insertions", "insertions"), ("tracked_deletions",
                          "deletions"), ("tracked_moves", "moves"), ("comments", "comments"),
                          ("hidden_runs", "hidden"), ("unseen_runs", "unseen"),
                          ("zero_width_words", "zero_width"),
                          ("to_a_model_places", "to_a_model")):  # fmt: skip
            counts[key] = sum(getattr(facts, name) for facts in word)
    if report.causal is not None:
        counts["causal_sentences_read"] = report.causal.read
        counts["causal_words"] = len(report.causal.found)
    if report.cited is not None:
        counts["cited_rows"] = len(report.cited.rows)
        counts["cited_sentences"] = len({(row.path, row.line, row.sentence)
                                         for row in report.cited.rows})  # fmt: skip
    said = report.self_citation
    if said is not None and not said.note:
        counts["self_citation_looked_up"] = said.looked
        if said.journal:
            counts["self_citation_journal"] = len(said.in_journal)
    return counts


def _arithmetic_counts(report) -> dict[str, int]:
    """The questions asked of a P an adjustment or a one-sided test may explain and of a share
    weighting may, by kind, where any is asked."""
    from manuscript_guard.auditing.adjusted import (
        ASKED_ADJUSTED,
        ASKED_ONE_SIDED,
        ASKED_WEIGHTED,
    )

    asked = [d.code for d in getattr(report, "arithmetic_asked", [])]
    if not asked:
        return {}
    return {"asked_p_adjusted": asked.count(ASKED_ADJUSTED),
            "asked_p_one_sided": asked.count(ASKED_ONE_SIDED),
            "asked_share_weighted": asked.count(ASKED_WEIGHTED)}  # fmt: skip


def _abstract_counts(read) -> dict[str, int]:
    if read is None or not read.compared:
        return {}
    return {"abstract_numbers": read.numbers, "abstract_matched": read.matched,
            "abstract_matched_as_rounding": len(read.rounded),
            "abstract_not_found": len(read.not_found),
            "abstract_from_counts": len(read.from_counts),
            "abstract_off_counts": len(read.off_counts),
            "abstract_conflicts": len(read.conflicts),
            # The questions asked of single numbers, by kind, none of them not found.
            "abstract_asked_only_in": len(getattr(read, "only_in", [])),
            "abstract_asked_background": len(getattr(read, "unsourced", []))}  # fmt: skip


# ------------------------------------------------------------------------------- the text


class _Show:
    """How the report names a file and a place in it: a file relative to `root`, with forward
    slashes on every system as `--json` names it (`findings.placed_at`); a line as "line
    12", a line of a PDF's text as its page and its line (`auditing.pdf`), and a line of a
    .docx's as its section and its paragraph (`auditing.paragraphs`): `placers`, by the
    paper's path (`AuditReport.placers`). `resolve`, a file given by a path relative to the
    folder it is run in is named from `root` too, as `compare` names one: two versions of
    one name in folders of their own (round 1 of #854); the audit names such a file by its
    name alone."""

    def __init__(self, root: Path | None, placers: dict | None = None, *,
                 resolve: bool = False) -> None:  # fmt: skip
        self.root = root
        self.placers = placers or {}
        self.resolve = resolve

    def __call__(self, path: Path) -> str:
        if self.root is None:
            return path.name
        try:
            if self.resolve:
                return posix_path(path.resolve().relative_to(self.root.resolve()))
            return posix_path(path.relative_to(self.root))
        except ValueError:
            return path.name

    def placer(self, path: Path | None):
        return self.placers.get(path) if path is not None else None

    def within(self, paper: Path, places) -> _Show:
        """The same, with the lines of `paper` placed by `places`, a converted .docx's text
        that G6, G14 and G4 read, where it is not None."""
        return self if places is None else _Show(self.root, {**self.placers, paper: places},
                                                 resolve=self.resolve)

    def at(self, path: Path | None, line: int | None) -> str:
        """"line 12", "page 3, line 12" in a PDF, "Methods, paragraph 3" in a .docx."""
        placer = self.placer(path)
        return placer.said(line) if placer is not None else say("line {line}", line=line)

    def located(self, path: Path, line: int | None) -> str:
        """"paper.md:12", "paper.pdf, page 3, line 12", "paper.docx, Methods, paragraph 3"."""
        placer = self.placer(path)
        if placer is None:
            return f"{self(path)}:{line}" if line else self(path)
        return f"{self(path)}, {placer.said(line)}" if line else self(path)


def _shown(root: Path | None, placers: dict | None = None, *, resolve: bool = False) -> _Show:
    return _Show(root, placers, resolve=resolve)


def placed(item_dict: dict, path: Path | None, line: int | None, placers: dict) -> dict:
    """A finding as JSON, its line given as a page and a line where it is a PDF's
    (`auditing.pdf.Place`), as a section and a paragraph where it is a .docx's
    (`auditing.paragraphs.Paragraph`). Each short form a finding lists, the same, at its
    own line (`auditing.undefined.listed`), and each entry the note on a paper's entries not
    sorted lists (`auditing.unsorted`)."""
    for key in ("forms", "entries"):
        if item_dict.get(key):
            item_dict = {**item_dict, key: [
                placed(form, path if form["path"] is None else Path(form["path"]),
                       form["line"], placers) for form in item_dict[key]]}  # fmt: skip
    placer = placers.get(path) if path is not None else None
    place = placer.place(line) if placer is not None else None
    return item_dict if place is None else {**item_dict, **place.as_dict()}


def _rendered(found, root: Path | None, show: _Show) -> str:
    """Findings as `Report.render` gives them, a PDF's at its page and line, a .docx's at
    its section and paragraph."""
    if not any(show.placer(finding.path) is not None for finding in found):
        return Report(tuple(found)).render(root, posix=True)
    lines: list[str] = []
    for finding in Report(tuple(found)).sorted().findings:
        if show.placer(finding.path) is not None:
            where = show.located(finding.path, finding.line)
        else:
            where = placed_at(finding, root, posix=True)
        lines.append(f"  [{finding.severity.upper():4}] {finding.gate} {where}")
        lines.append(f"         {finding.message}")
        if finding.context:
            lines.append(f"         > {finding.context}")
        if finding.hint:
            lines.append(f"         hint: {finding.hint}")
    return "\n".join(lines)


def _anything_in_arithmetic(report) -> bool:
    """Whether the Arithmetic section says more than that nothing disagrees."""
    return bool(report.sums_off or report.over_n or report.over_n_rounding
                or report.disagreements or report.whole_numbers or report.flows_read
                or report.flow_notes or report.binary or report.non_negative
                or getattr(report, "arithmetic_asked", None))  # fmt: skip


def _anything_in_references(report) -> bool:
    """Whether the References section says more than the summary's line: an entry's
    problem, an identifier not sent, a note, entries not told apart, or what the registries
    said."""
    from manuscript_guard.auditing.references import UNTOLD

    return report.lookups is not None or any(
        census.note or census.problems or census.unsent or census.style == UNTOLD
        for census in report.references)  # fmt: skip


def _grouped_gates(report, show: _Show) -> list[str]:
    """G6 and G14 on each paper, their findings grouped by kind (`auditing.summary`)."""
    from manuscript_guard.auditing.summary import counted, grouped, kinds_of

    lines: list[str] = []
    for run in report.gates:
        if run.note:
            lines.append(f"  {run.note}")
            continue
        found = words_of(run)
        if not found:
            continue
        converted = ("; lines are those of the text pandoc converts it to, as `init --from` "
                     "writes it" if run.converted and run.places is None else "")  # fmt: skip
        # The short forms left undefined counted as their kind's line counts them.
        many = counted(found)
        kinds = sum(1 for kind in kinds_of(found).values() if counted(kind))
        said = (f"{many} finding{'s' if many != 1 else ''} in {kinds} kind"
                f"{'s' if kinds != 1 else ''}" if many else "a note, and no finding to look at")
        lines.append(f"  {show(run.paper)}: {said}{converted}")
        lines += grouped(found, _placing(run.paper, show.within(run.paper, run.places)))
    return lines


def _placing(paper: Path, show: _Show) -> Callable[[Path | None, int | None], str]:
    """How a place of a finding on `paper`'s words is said: its line, or a PDF's page and
    line; with its file's name where the finding stands in another file of the paper, one a
    LaTeX paper inputs (round 1 of #600: "line 12" under the main file's name)."""

    def at(path: Path | None, line: int | None) -> str:
        if path is None or Path(path) == Path(paper):
            return show.at(path, line)
        # By its path within the paper's folder: two inputs both named intro.tex in two
        # folders are told apart (round 2 of #600).
        try:
            within = Path(path).relative_to(Path(paper).parent).as_posix()
        except ValueError:
            return show.located(Path(path), line)
        return f"{within}:{line}" if line else within

    return at


def _ranges(numbers: list[int]) -> str:
    """"3-25, 29": sorted line numbers, with any no more than two apart shown as a range,
    since reference entries are usually separated by blank lines."""
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number - runs[-1][-1] <= 2:
            runs[-1].append(number)
        else:
            runs.append([number])
    return ", ".join(f"{r[0]}-{r[-1]}" if len(r) > 1 else str(r[0]) for r in runs)


def render(report, discrimination, root: Path | None = None, *, details: bool = False) -> str:
    """The report as text: what was read, what each check found in a line, then the
    sections that have something to show, the findings on the words grouped by kind. With
    `details`, every section in full, every finding with its place, context and advice."""
    from manuscript_guard.auditing.summary import checks

    show = _shown(root, report.placers)
    lines = _header(report)
    for heading, said in _notes(report):
        lines += ["", heading, *(f"  {item}" for item in said)]
    lines += ["", "What was checked:", *checks(report)]
    for heading, said in _sections(report, discrimination, root, show, details=details):
        lines += ["", f"=== {heading} ===", *said]
    lines.append("")
    if not details and any(run.writing or run.language for run in report.gates):
        from manuscript_guard.auditing.summary import DETAILS

        lines += [f"Every place of every finding, with its context and what to do: {DETAILS}.",
                  ""]  # fmt: skip
    lines.append(_closing(report))
    return lines_withheld("\n".join(lines))


#: The heading of the section of the findings on the words, which the page draws as folds.
WORDS = f"{WRITING} and {LANGUAGE} (not counted by --strict)"


def _notes(report) -> list[tuple[str, list[str]]]:
    """What was not read, or not read as given, under its heading, where there is any; and
    first the questions to the author, and the notes on the answers given, each under a
    heading of its own (`QUESTIONS`, `ANSWERS`), apart from the findings."""
    asked = [item for item in _abstract_items(report.abstract, _a_pdf(report),
                                              report.placers) if item.question]
    answered = [said for _code, said in getattr(report.abstract, "answered", None) or []]
    notes = (
        (QUESTIONS, [*asked_of_numbers(report), *(item.message for item in asked),
                     *asked_of_words(report)]),
        (ANSWERS, answered),
        ("Could not read:", report.unreadable),
        ("Outputs not read as given:", report.skipped),
        ("Passed over in a folder (a note, not counted by --strict):", report.passed_over),
        ("Not audited:", report.not_audited),
        ("How the headings were read:", report.headings),
    )
    return [(heading, list(said)) for heading, said in notes if said]


def _sections(
    report, discrimination, root: Path | None, show: _Show, *, details: bool
) -> list[tuple[str, list[str]]]:
    """Each section the report prints, its heading and its lines: every one with `details`,
    else those with something to show."""
    out: list[tuple[str, list[str]]] = []
    if details or report.compared:
        out.append((MEMBERSHIP, _membership(report, discrimination, show)))
    if details or _anything_in_arithmetic(report):
        out.append((ARITHMETIC, _arithmetic(report, show)))
    if report.abstract is not None and (details or report.abstract.compared):
        out.append((ABSTRACT, _abstract(report.abstract, show)))
    if details or report.recovered or report.recovered_by_n:
        out.append((SMALL_CELLS, _small_cells(report, show)))
    words = _gates(report, root, show) if details else _grouped_gates(report, show)
    if report.gates and words:
        out.append((WORDS, words))
    shown = _displays(report, show) if report.gates else []
    if shown and (details or display_items(report)):
        out.append((f"{DISPLAYS} (not counted by --strict)", shown))
    if any(run.statements for run in report.gates):
        out.append((f"{STATEMENTS} (not counted by --strict)", _statements(report, root, show)))
    if report.references and (details or _anything_in_references(report)):
        out.append((f"{REFERENCES} (not counted by --strict)", _references(report, show)))
    if getattr(report, "registration", None) is not None:
        from manuscript_guard.auditing.registration import SECTION, findings

        out.append((f"{SECTION} (--lookup; not counted by --strict)",
                    [f"  {show.located(item.path, item.line)}: {item.message}"
                     for item in findings(report.registration)]))  # fmt: skip
    if report.journal is not None:
        out.append((f"{JOURNAL} (not counted by --strict)", _journal(report.journal, root, show)))
    if report.documents or report.journal is not None:
        out.append((DOCUMENT, _document(report, show)))
    if report.causal is not None:
        out.append((f"{CAUSAL} (--design {report.causal.design}; not counted by --strict)",
                    _causal(report.causal, show)))  # fmt: skip
    if report.baseline is not None:
        from manuscript_guard.auditing.baseline import SECTION, lines

        out.append((f"{SECTION} (--design {report.baseline.design}; not counted by --strict)",
                    lines(report.baseline, show, _listed)))  # fmt: skip
    if report.cited is not None:
        out.append((f"{CITED} (not counted by --strict)", _cited(report.cited, show)))
    if report.self_citation is not None:
        out.append((f"{SELF_CITATION} (not counted by --strict)",
                    _self_citation(report.self_citation)))  # fmt: skip
    if report.package is not None:
        from manuscript_guard.auditing.package import render as package

        out.append((PACKAGE, package(report.package, show)))
    return out


def _closing(report) -> str:
    """What the audit cannot say, last."""
    if report.compared:
        return ("This audit asks only whether a number appears somewhere in the outputs. It "
                "cannot tell whether it appears in the right place, or whether the sentence "
                "around it is true. For a paper still being written, bind the numbers instead: "
                "`manuscript-guard init`.")  # fmt: skip
    return ("No number was compared with the analysis: give --against the outputs to compare "
            "them. For a paper still being written, bind the numbers instead: "
            "`manuscript-guard init`.")  # fmt: skip


def view(report, discrimination, root: Path | None = None, *, details: bool = False,
         page: bool = False) -> dict:
    """The report as the web page draws it: its first lines, what was not read, what each
    check found, the findings on the words by kind with every place of each, the other
    sections with something to show (every one with `details`), as their text, and its last
    line. The same content as `render`, every place of the words' findings in its fold, said
    for a reader, who runs no script and types no flag (`reader.readable`): with `page`, a
    reader of the web page, told of the page's box or tick where a question names a flag;
    else one of a copy the command line wrote, `--pdf`, told of the flag (round 1 of #697)."""
    from manuscript_guard.auditing.reader import readable
    from manuscript_guard.auditing.summary import STRICT, asked, kinds, rows, standings

    show = _shown(root, report.placers)
    words = []
    for run in report.gates:
        found = words_of(run)
        at = _placing(run.paper, show.within(run.paper, run.places))
        words.append({"paper": show(run.paper), "note": run.note or None,
                      "converted": run.converted,
                      "kinds": kinds(found, at, details=details)})  # fmt: skip
    return _all_withheld(readable({
        "header": _header(report),
        "notes": [[heading, said] for heading, said in _notes(report)],
        "checks": [[name, said] for name, said in rows(report)],
        # Where each check stands, by its name: what the PDF colours its tile by.
        "standing": standings(report),
        # How many questions each check asks, what a tile that stands "asked" says.
        "asked": asked(report),
        "strict": STRICT,
        "words": words,
        "sections": [[heading, "\n".join(said)] for heading, said
                     in _sections(report, discrimination, root, show, details=details)
                     if heading != WORDS],  # fmt: skip
        "closing": _closing(report),
    }, page=page))


def _header(report) -> list[str]:
    if report.compared:
        first = (f"Audited {len(report.papers)} file(s) against {len(report.backing_values)} "
                 f"distinct numbers from {len(report.backing_files)} output file(s).")  # fmt: skip
        apart = (
            f", and {len(report.reference_like)} not found on lines read as reference entries"
            if report.reference_like
            else ""
        )
        if report.names:
            apart += f", and {len(report.names)} not found, read as names with a digit in them"
        rounded = (
            f", {len(report.rounded)} found only as a rounding of a number there"
            if report.rounded
            else ""
        )
        if report.as_percentage:
            rounded += (f", {len(report.as_percentage)} found only as a percentage of a "
                        "proportion there")  # fmt: skip
        second = (f"{report.examined} numbers read: {report.classified} set aside as "
                  f"conventions and references {SET_ASIDE}, {len(report.matched)} found in the "
                  f"outputs{rounded}, {len(report.unmatched)} not found{apart}.")  # fmt: skip
        return [first, second]
    return [
        f"Audited {len(report.papers)} file(s). {NO_OUTPUTS}.",
        f"{report.examined} numbers read: {report.classified} set aside as conventions and "
        f"references {SET_ASIDE}, {report.uncompared} not compared.",
    ]


def _membership(report, discrimination, show) -> list[str]:
    if not report.compared:
        return ["  Nothing was compared: --against names the outputs to compare the numbers "
                "with."]
    lines: list[str] = []
    if report.unmatched:
        lines.append("NOT FOUND IN ANY OUTPUT — check each of these:")
        by_source: dict[Path, list] = {}
        for candidate in report.unmatched:
            by_source.setdefault(candidate.source, []).append(candidate)
        for source, listed in by_source.items():
            lines.append(f"  {show(source)}")
            for candidate in listed[:LISTED]:
                lines.append(f"    {show.at(source, candidate.line)}: {candidate.text}")
                lines.append(f"      {candidate.context}")
            if len(listed) > LISTED:
                lines.append(f"    (+{len(listed) - LISTED} more)")
    if report.rounded:
        lines += [""] if lines else []
        lines.append(
            "FOUND ONLY AS A ROUNDING — the outputs hold it at more places than the paper "
            "prints it, which is what printing does (not counted by --strict):"
        )
        by_source: dict[Path, list] = {}
        for candidate in report.rounded:
            by_source.setdefault(candidate.source, []).append(candidate)
        for source, listed in by_source.items():
            lines.append(f"  {show(source)}")
            for candidate in listed[:LISTED]:
                lines.append(f"    {show.at(source, candidate.line)}: {candidate.text}")
                lines.append(f"      {candidate.context}")
            if len(listed) > LISTED:
                lines.append(f"    (+{len(listed) - LISTED} more)")
    if report.as_percentage:
        lines += [""] if lines else []
        lines += _as_percentages(report, show)
    if report.reference_like:
        lines += [""] if lines else []
        lines.append(
            "NOT FOUND, ON LINES READ AS REFERENCE ENTRIES — mostly volumes, pages and years; "
            "a caption or sentence misread as an entry shows up here (not counted by --strict):"
        )
        by_line: dict[Path, dict[int, list[str]]] = {}
        for candidate in report.reference_like:
            numbers = by_line.setdefault(candidate.source, {})
            numbers.setdefault(candidate.line, []).append(candidate.text)
        for source, numbers in by_line.items():
            lines.append(f"  {show(source)}")
            ordered = sorted(numbers)
            for number in ordered[:LISTED]:
                lines.append(f"    {show.at(source, number)}: {', '.join(numbers[number])}")
            if len(ordered) > LISTED:
                ranges = "" if show.placer(source) else f": {_ranges(ordered[LISTED:])}"
                lines.append(f"    (+{len(ordered) - LISTED} more lines{ranges})")
    if report.names:
        lines += [""] if lines else []
        lines += _names(report, show)
    if not lines:
        lines.append("  Every number compared is in the outputs.")
    lines += ["", *_worth(discrimination)]
    if report.rounded:
        worth = _worth(_worth_of_roundings(report))
        worth[0] = "What a rounding is worth here: the same share, the roundings counted in"
        lines += ["", *worth[:5]]
    if report.as_percentage:
        share = _worth_of_percentages(report)
        lines += [
            "",
            "What a percentage is worth here: the share of all percentages that are of a number "
            "there by chance, the roundings counted in",
            f"  whole, 1% to 100%            {share.whole:6.0%}",
            f"  one decimal, 0.1% to 99.9%   {share.one_decimal:6.0%}",
            f"  {share.verdict()}",
        ]
    return lines


def _as_percentages(report, show) -> list[str]:
    lines = ["FOUND ONLY AS A PERCENTAGE — the outputs hold a number from 0 to 1 it is a "
             "percentage of, as it stands or rounded, and no unit of theirs is read (not "
             "counted by --strict):"]  # fmt: skip
    by_source: dict[Path, list] = {}
    for candidate, of in report.as_percentage:
        by_source.setdefault(candidate.source, []).append((candidate, of))
    for source, listed in by_source.items():
        lines.append(f"  {show(source)}")
        for candidate, of in listed[:LISTED]:
            lines.append(f"    {show.at(source, candidate.line)}: {candidate.text}, found only "
                         f"as a percentage of {of}")  # fmt: skip
            lines.append(f"      {candidate.context}")
        if len(listed) > LISTED:
            lines.append(f"    (+{len(listed) - LISTED} more)")
    return lines


def _worth_of_percentages(report):
    from manuscript_guard.auditing.percentages import measure

    return measure(report.percentages)


def _names(report, show) -> list[str]:
    """The names with a digit in them, each said once in its paper with its places."""
    lines = [
        "NOT FOUND, READ AS NAMES WITH A DIGIT IN THEM — a model, a gene, a dataset, or a word "
        "given as known; a value typed against its label shows up here where it has a name's "
        "shape (not counted by --strict):"
    ]
    by_source: dict[Path, dict[str, list]] = {}
    for candidate in report.names:
        by_source.setdefault(candidate.source, {}).setdefault(candidate.text, []).append(candidate)
    for source, named in by_source.items():
        lines.append(f"  {show(source)}")
        for text, found in list(named.items())[:LISTED]:
            places = list(dict.fromkeys(candidate.line for candidate in found))
            said = ", ".join(show.at(source, place) for place in places[:LISTED])
            more = f" (+{len(places) - LISTED} more)" if len(places) > LISTED else ""
            # The first place's words, to tell a name from a value of its shape by.
            lines += [f"    {text}: {said}{more}", f"      {found[0].context}"]
        if len(named) > LISTED:
            lines.append(f"    (+{len(named) - LISTED} more names)")
    return lines


def _worth_of_roundings(report):
    from manuscript_guard.audit import measure_discrimination

    return measure_discrimination(report.backing_values, report.roundings)


def _worth(discrimination) -> list[str]:
    lines = [
        "What a match is worth here: the share of all possible values a number would match "
        "by chance, being in the outputs",
        f"  integers 1-100    {discrimination.small_integers:6.0%}",
        f"  integers 1-1000   {discrimination.medium_integers:6.0%}",
        f"  two-decimal       {discrimination.two_decimals:6.0%}",
        f"  {discrimination.verdict()}",
    ]
    if discrimination.small_integers > 0.5:
        lines.append(
            "  Point --against at the analysis outputs rather than the raw data if you can. "
            "A row-level dataset contains most small integers, so it matches almost anything."
        )
    return lines


def _listed(heading: str, found: list, show) -> list[str]:
    """A heading, then each item under the file it is in, with its line and its row."""
    if not found:
        return []
    lines = [heading]
    by_paper: dict[Path, list] = {}
    for item in found:
        by_paper.setdefault(item.source, []).append(item)
    for source, listed in by_paper.items():
        lines.append(f"  {show(source)}")
        for item in listed[:LISTED]:
            lines.append(f"    {show.at(source, item.line)}: {item.message}")
            lines.append(f"      {item.context}")
        if len(listed) > LISTED:
            lines.append(f"    (+{len(listed) - LISTED} more)")
    return lines


def _arithmetic(report, show) -> list[str]:
    lines = _listed("TOTALS THAT THEIR COUNTS DO NOT ADD UP TO (counted by --strict):",
                    report.sums_off, show)  # fmt: skip
    over = _listed("CATEGORIES THAT ADD UP TO MORE THAN THEIR COLUMN'S N, their shares to 100 "
                   "(counted by --strict):", report.over_n, show)  # fmt: skip
    lines += ([""] if lines and over else []) + over
    rounded = _listed("CATEGORIES THAT ADD UP TO MORE THAN THEIR COLUMN'S N BY NO MORE THAN "
                      "ROUNDING WEIGHTED COUNTS CAN MAKE, half a count for each category and for "
                      "the n (not counted by --strict):", report.over_n_rounding, show)  # fmt: skip
    lines += ([""] if lines and rounded else []) + rounded
    if lines and report.disagreements:
        lines.append("")
    if report.disagreements:
        lines.append(
            "NUMBERS THAT DO NOT FIT THE ONES BESIDE THEM: a P and its statistic, t and z "
            "read as two-sided; a ratio and its interval; an interval and its P; an n (%) "
            "and its denominator; a mean of whole numbers and its n; a mean and its SD of a "
            "variable that cannot be negative (not counted by --strict):"
        )
        by_paper: dict[Path, list] = {}
        for item in report.disagreements:
            by_paper.setdefault(item.source, []).append(item)
        for source, listed in by_paper.items():
            lines.append(f"  {show(source)}")
            for item in listed:
                lines.append(f"    {show.at(source, item.line)}: {item.message}")
                lines.append(f"      {item.context}")
    asked = len(getattr(report, "arithmetic_asked", []))
    if asked:
        lines += [""] if lines else []
        heading = QUESTIONS.split(" (")[0]
        lines.append(f"  {asked} {'question' if asked == 1 else 'questions'} for the author "
                     "on numbers that may fit after all, a P the paper's adjustment for "
                     "multiple comparisons may explain or a share its table's weighting may "
                     f"(under \"{heading}\"; not counted by --strict).")  # fmt: skip
    if report.whole_numbers:
        lines += [""] if lines else []
        lines.append(
            f"Means of whole numbers (--whole-numbers): {report.means_read} read in the rows "
            f"named, {len(report.means_not_assessable)} not assessable, every mean printed "
            f"to their places being possible for their n (any n of 10 to the power of the "
            f"places or more, and a few just under)."
        )
        apart: dict[Path, list] = {}
        for item in report.means_not_assessable:
            apart.setdefault(item.source, []).append(item)
        for source, listed in apart.items():
            lines.append(f"  {show(source)}")
            lines += [f"    {show.at(source, item.line)}: {item.message}"
                      for item in listed[:LISTED]]  # fmt: skip
            if len(listed) > LISTED:
                lines.append(f"    (+{len(listed) - LISTED} more)")
        lines += [
            f"  --whole-numbers {label!r}: no mean was read in a row whose label holds it"
            for label in report.whole_numbers_unfound
        ]
    sds = spreads.lines(report, show)
    lines += ([""] if lines and sds else []) + sds
    lines += _non_negative_lines(report, show, bool(lines))
    flows = _flows(report, show)
    lines += ([""] if lines and flows else []) + flows
    return lines or ["  Nothing read here disagrees with the numbers beside it."]


def _non_negative_lines(report, show, after: bool) -> list[str]:
    from manuscript_guard.auditing.skew import lines

    said = lines(report, show)
    return ([""] if said and after else []) + said


def _flows(report, show) -> list[str]:
    """The flows read from nested lists: a count of them, each whose arithmetic does not
    hold, and the notes."""
    if not report.flows_read and not report.flow_notes:
        return []
    lines = [f"Flows read from nested lists: {report.flows_read}, each held to its arithmetic "
             "(a stage less its exclusions is the next, the arms add up to the last stage); "
             f"{report.flows_named} under a heading, a caption or a paragraph that names a "
             "flow, whose faults --strict counts."]
    lines += _listed("FLOWS WHOSE ARITHMETIC DOES NOT HOLD, under a name for a flow (counted by "
                     "--strict):", report.flows_broken, show)  # fmt: skip
    if report.flow_notes:
        lines.append("Notes on flows (not counted by --strict):")
        by_paper: dict[Path, list] = {}
        for item in report.flow_notes:
            by_paper.setdefault(item.source, []).append(item)
        for source, listed in by_paper.items():
            lines.append(f"  {show(source)}")
            lines += [f"    {show.at(source, item.line) + ': ' if item.line else ''}"
                      f"{item.message}"
                      for item in listed[:LISTED]]  # fmt: skip
            if len(listed) > LISTED:
                lines.append(f"    (+{len(listed) - LISTED} more)")
    return lines


def _abstract(read, show) -> list[str]:
    """The Abstract against Results, ending with what a match is worth there."""
    if not read.compared:
        return [f"  Not compared: {read.why_not}."]
    lines = [f"{read.numbers} number(s) in the Abstract, conventions and references set "
             f"aside, looked for where the paper reports its results ({ABSTRACT_SEARCHED}, "
             f"a file with no Abstract): {read.matched} found, "
             f"{len(read.rounded)} found only as a rounding, {_from_counts(read)}"
             f"{len(read.not_found)} not found{_asked_of_numbers(read)}."]
    for heading, found in (
        ("AN INTERVAL OR A TEST THAT DIFFERS FROM ITS COUNTERPART IN ONE NUMBER (counted by "
         "--strict):", read.conflicts),
        (f"NOT FOUND IN {ABSTRACT_SEARCHED.upper()} (not counted by --strict):",
         read.not_found),
        ("FOUND ONLY AS A ROUNDING (not counted by --strict):", read.rounded),
    ):
        listed = [_Said(c.source, c.line, c.message if hasattr(c, "message") else c.text, c.context)
                  for c in found]  # fmt: skip
        listing = _listed(heading, listed, show)
        lines += ([""] if listing else []) + listing
    worth = _worth(read.discrimination)
    worth[0] = ("What a match is worth here: the share of all possible values a number "
                "would match by chance, being among those the paper reports, roundings "
                "counted in")
    return [*lines, "", *worth[:5]]


def _asked_of_numbers(read) -> str:
    """The questions asked of the Abstract's numbers, as the section's first line counts
    them, where there are any: none of them is not found (`QUESTIONS`)."""
    from manuscript_guard.auditing.summary import questions_open

    asked = questions_open(read)
    heading = QUESTIONS.split(" (")[0]
    many = "question" if asked == 1 else "questions"
    return f', {asked} {many} for the author (under "{heading}")' if asked else ""


def _from_counts(read) -> str:
    """The percentages of the Abstract written beside both their counts, as the section's
    first line counts them: those the counts give, and those they do not, which are listed
    with the arithmetic."""
    said = f"{len(read.from_counts)} given by the counts beside them, " if read.from_counts else ""
    if read.off_counts:
        said += (f"{len(read.off_counts)} that the counts beside them do not give (listed "
                 f"under {ARITHMETIC}), ")  # fmt: skip
    return said


@dataclass(frozen=True)
class _Said:
    source: Path
    line: int
    message: str
    context: str


def _small_cells(report, show) -> list[str]:
    if report.minimum is None:
        lines = ["No minimum given (--minimum-cell-count): a count held back is taken to hide "
                 "every count from 1 to its bound."]  # fmt: skip
    else:
        lines = [f"The data custodian's minimum: {report.minimum} (--minimum-cell-count)."]
    found = _listed("GIVEN AWAY BY A TOTAL PRINTED BESIDE IT (counted by --strict):",
                    report.recovered, show)  # fmt: skip
    by_n = _listed("GIVEN AWAY BY ITS COLUMN'S N, if none of the column lacks the "
                   "characteristic (not counted by --strict):", report.recovered_by_n, show)
    lines += found + ([""] if found and by_n else []) + by_n
    if not found and not by_n:
        lines.append("  No count held back (\"<5\") can be worked out from a total beside it.")
    return lines


def _gates(report, root: Path | None, show: _Show) -> list[str]:
    from manuscript_guard.auditing.summary import counted

    lines: list[str] = []
    for run in report.gates:
        if run.note:
            lines.append(f"  {run.note}")
            continue
        # G14's questions, which are said with the other questions; the forms of the one on
        # those never defined are listed below (decision 30).
        many = sum(1 for finding in run.language if finding.question)
        asked = (f", and its question{'s' if many > 1 else ''} for the author "
                 f"(under \"{QUESTIONS.split(' (')[0]}\")" if many else "")
        lines.append(f"  {show(run.paper)}: {len(run.writing)} from G6, "
                     f"{counted(run.language)} from G14{asked}"
                     + ("; lines are those of the text pandoc converts it to, as `init "
                        "--from` writes it" if run.converted and run.places is None
                        else ""))  # fmt: skip
        found = words_of(run)
        if found:
            lines.append(_rendered(found, root, show.within(run.paper, run.places)))
        lines += _each_form(run, show.within(run.paper, run.places))
    return lines


def _each_form(run, show: _Show) -> list[str]:
    """Where each short form the paper uses and does not define is first used, and each name
    from the code it prints, and what G14 said of it, which the one finding on them stands
    for (`auditing.undefined`, `auditing.code_names`)."""
    from manuscript_guard.auditing.undefined import Listed

    lines: list[str] = []
    at = _placing(run.paper, show)
    for finding in run.language:
        if isinstance(finding, Listed) and finding.forms:
            lines.append(f"  {finding.each}")
            lines += [f"    {at(warning.path, warning.line)}: {warning.message}"
                      for _form, warning in finding.forms]  # fmt: skip
    return lines


def _references(report, show) -> list[str]:
    from manuscript_guard.auditing.references import UNTOLD

    lines: list[str] = []
    looked: dict[Path, list] = {}
    for one in report.lookups or []:
        looked.setdefault(one.path, []).append(one)
    for census in report.references:
        if census.note:
            lines.append(f"  {show(census.path)}: {census.note}")
            continue
        count = len(census.entries)
        style = census.style
        if census.markers and style not in ("not numbered", UNTOLD):
            style += f", {census.markers} citation{'s' if census.markers != 1 else ''} read"
        if census.split:
            # A PDF's list with no number (`auditing.unnumbered`).
            style += (f", its entries told apart {census.split}, and kept as the list they "
                      "give is in alphabetical order")  # fmt: skip
        if style == UNTOLD:
            # One "entry" an identifier (`references.census_of_printed`).
            lines.append(f"  {show(census.path)}: {census.dois} DOI(s) and {census.pmids} "
                         f"PMID(s) read; {untold_said(census.untold)}")  # fmt: skip
        else:
            lines.append(f"  {show(census.path)}: {count} entr{'y' if count == 1 else 'ies'}, "
                         f"{census.dois} with a DOI, {census.pmids} with a PMID; "
                         f"{style}")  # fmt: skip
        lines += [f"    {show.at(census.path, line)}: {said}: {NOT_SENT}"
                  for line, said in census.unsent]  # fmt: skip
        for problem in census.problems[:LISTED]:
            lines.append(f"    {_at(problem.path, problem.line, census.path, show)}"
                         f"{problem.message}")  # fmt: skip
        if len(census.problems) > LISTED:
            lines.append(f"    (+{len(census.problems) - LISTED} more)")
        lines += _looked(looked.get(census.path, []), census.path, show)
        if style != UNTOLD:
            titles = getattr(report, "titles", None)
            lines += _unlooked(census, show, titles if report.lookups is not None else None,
                               unreached=bool(getattr(report, "unreached", "")))
    if report.lookups is None and getattr(report, "unreached", ""):
        lines.append("  Nothing was looked up: no registry could be reached, and \"Not "
                     "audited\" says what to do")  # fmt: skip
    elif report.lookups is None:
        lines.append(
            "  Nothing was looked up: --lookup asks Crossref and OpenAlex of each DOI, and "
            "DataCite and doi.org of one Crossref has no record of, and PubMed of each PMID, "
            "whether the work was retracted, withdrawn or put under concern, and Crossref for "
            "the title of an article, a book or a conference paper that gives neither, and "
            "OpenAlex for the title of what is or may be a conference paper where Crossref has "
            "none, and --lookup --dry-run "
            "shows what would be sent."
        )
    return lines


def _journal(run, root: Path | None, show) -> list[str]:
    """G4 held to the profile: what it found, what it did not check, and the editor's
    checklist."""
    lines = [f"  {show(run.paper)} held to {show(run.profile)}"
             + ("; lines are those of the text pandoc converts it to"
                if run.converted and run.places is None else "")]  # fmt: skip
    show = show.within(run.paper, run.places)
    if run.note:
        lines.append(f"  {run.note}")
    elif run.findings:
        lines.append(_rendered(run.findings, root, show))
    elif run.limits_unchecked:
        # Not "within every limit" where a limit was not checked (round 2 of #478).
        lines.append("  Nothing found in what was checked; a limit not checked is listed "
                     "below.")  # fmt: skip
    else:
        lines.append("  Within every limit, and every section and statement the profile "
                     "requires is there.")  # fmt: skip
    lines += [f"  {other.name}: read as the rest of the submission, not held to the journal's "
              "limits" for other in run.others]  # fmt: skip
    lines.append("  Not checked here:")
    lines += [f"    {what}" for what in run.skipped]
    if run.manual:
        lines.append("  The journal's rules no gate checks, for the editor to check by hand:")
        for rule, quote in run.manual:
            lines.append(f"    [ ] {rule}")
            if quote:
                lines.append(f"        \"{quote}\"")
    return lines


def _statements(report, root: Path | None, show: _Show) -> list[str]:
    """G4's notes on each paper's statements, under the paper's name."""
    lines: list[str] = []
    for run in report.gates:
        if run.statements:
            lines.append(f"  {show(run.paper)}")
            lines.append(_rendered(run.statements, root, show.within(run.paper, run.places)))
    return lines


def _document(report, show) -> list[str]:
    """What each .docx holds besides its text, the names Word keeps, and the authors named in
    a document the journal reviews blind."""
    from manuscript_guard.auditing.document import described

    lines: list[str] = []
    if not report.documents:
        lines.append("  Not applicable: no .docx was given, nor a PDF; tracked changes, "
                     "comments and the names Word keeps are a Word file's.")  # fmt: skip
    for facts in report.documents:
        lines.append(f"  {described(facts)} (not counted by --strict)")
        if facts.note or (facts.pdf and facts.unread):
            continue
        fields = "the PDF's Author field" if facts.pdf else "the fields Word keeps"
        lines += [f"    {where}: {name}" for where, name in facts.people] or [
            f"    no person's name in {fields}"]
    run = report.journal
    if run is None:
        return lines
    if run.named:
        lines.append("AN AUTHOR NAMED IN A DOCUMENT THE JOURNAL REVIEWS BLIND (counted by "
                     "--strict):")  # fmt: skip
        lines += [f"  {show(f.path)}: {f.message}" for f in run.named]
    if run.blind_note:
        lines.append(f"  {run.blind_note}")
    elif run.looked and not run.named:
        # Only where the authors were looked for: a review that is not blind, with no
        # --authors, is said nothing of (round 1 of #478).
        lines.append(f"  The journal's review is {run.looked}-blind, and no author was found "
                     "named in what was read.")  # fmt: skip
    return lines


def _causal(read, show) -> list[str]:
    """The causal words: what was read, what was passed over and why, and each sentence."""
    from manuscript_guard.auditing.causal import said

    passed = read.hedged + read.negated + read.cited
    lines = [f"  {read.read} sentence{'s' if read.read != 1 else ''} read in the Abstract, the "
             f"Discussion and the Conclusion; {passed} with a causal word passed over: "
             f"{read.hedged} hedged, {read.negated} negated, {read.cited} cited."]  # fmt: skip
    found = [_Said(one.path, one.line, said(one), one.sentence) for one in read.found]
    lines += _listed("A CAUSAL WORD IN A SENTENCE WITH NO HEDGE, NEGATION OR CITATION (not "
                     "counted by --strict):", found, show)  # fmt: skip
    if not read.found:
        lines.append("  No sentence read claims a cause with no hedge, negation or citation.")
    lines += [f"  {_unplaced(path)}" for path in read.unplaced]
    lines += [f"  {show(path)}: {note}" for path, note in read.notes]
    return lines


def _cited(read, show) -> list[str]:
    """The cited sentences, as counts: the sentences are in the file only."""
    lines = [f"  {_cited_said(read)}."]
    lines += [f"  {show(path)}: {note}." for path, note in read.notes]
    if read.dry_run:
        lines += [f"  would ask {one.asked} ({one.entry.label})" for one in read.fetched or []]
    return lines


def _self_citation(said) -> list[str]:
    """The self-citation counts, each with its entries; never a ratio or a verdict."""
    if said.note:
        return [f"  {said.note}."]
    lines = [f"  {_looked_said(said)}."]
    if said.authors_note:
        lines.append(f"  {said.authors_note}.")
    lines += [f"  {author.shown}: {_entries_said(listed)}, whose registry record lists an author "
              "of that family name and first initial (a namesake counts too)"
              for author, listed in said.authors]  # fmt: skip
    if said.journal:
        lines.append(f"  {said.journal}: {_entries_said(said.in_journal)}, published in it by "
                     "what the registries say")  # fmt: skip
    return lines


def _at(path: Path | None, line: int | None, paper: Path, show) -> str:
    """"line 3: ", or "refs.tex line 3: " where the line is another file's than the paper's:
    a LaTeX paper's `thebibliography` in a file it inputs (round 1 of #463)."""
    if not line:
        return ""
    return (f"{show(path)} {show.at(path, line)}: " if path is not None and path != paper
            else f"{show.at(paper, line)}: ")  # fmt: skip


#: How much of an entry is quoted where the report names one it could not look up.
ENTRY_QUOTED = 90
#: The number an entry is typed with, which the report says as its label.
_LIST_NUMBER = re.compile(r"^\\?[\[(]?\d{1,4}\\?[\].)]\s+")


def _unlooked(census, show, titles: list | None = None, *, unreached: bool = False) -> list[str]:
    """Each entry of `census`'s list with no DOI and no PMID, at its place, by its number and
    its first words, and under it what it is and what came of it: a web page or a legal text
    no DOI is expected of, an article or a book found by its title, or one to check by hand
    (`by_title.said`). An entry no DOI or PMID could be looked up by is said, not passed over
    (the author's audit, 2026-11-11: "we need to check all references, or say which ones
    were not checked and why"; his decision of 2026-11-12 to sort them and look up the
    articles and books by their title). Every one, as the reader asked for each. `titles` is
    what `--lookup` found (`by_title.look_up_all`); None without it, or where it reached no
    registry (`unreached`)."""
    from manuscript_guard.auditing import by_title
    from manuscript_guard.auditing.references import BY_PLACE

    looked_up = titles is not None
    if looked_up:
        sorted_ = [one for one in titles if one.path == census.path]
    else:
        sorted_ = by_title.unasked(census)
    if not sorted_:
        return []
    count = len(sorted_)
    lines = [f"    with no DOI or PMID given: {count} entr{'y' if count == 1 else 'ies'}"]
    for one in sorted_:
        entry = one.entry
        # "3. Brown L. ..." under "entry 3": the number once, typed as it may be ("1." on
        # every item of a Markdown list, "3\.").
        typed = " ".join(entry.text.split())
        if entry.number is not None and census.style != BY_PLACE:
            # Only a list whose numbers are typed has its entry's taken off (round 2 of #632:
            # an unnumbered entry, or one Word numbers, may open on its year).
            typed = _LIST_NUMBER.sub("", typed, count=1)
        quoted = typed if len(typed) <= ENTRY_QUOTED else cut(typed, ENTRY_QUOTED).rstrip() + "…"
        lines.append(f"      {_at(entry.path, entry.line, census.path, show)}{entry.label}"
                     + (f": {quoted}" if quoted else ""))  # fmt: skip
        lines.append(f"        {by_title.said(one, looked_up, unreached=unreached)}")
    return lines


def _looked(looked: list, paper: Path, show) -> list[str]:
    if not looked:
        return []
    if not looked[0].came:
        return [f"    would ask {one.asked} ({one.entry.label})" for one in looked]
    kept = sum(1 for one in looked if one.came == "kept")
    lines = [f"    looked up {len(looked)} entr{'y' if len(looked) == 1 else 'ies'}"
             + (f", {kept} from the records kept" if kept else "")]  # fmt: skip
    said = [problem for one in looked for problem in one.problems]
    for p in said:
        lines.append(f"    {_at(p.path, p.line, paper, show)}{p.message}")
        if p.hint:
            lines.append(f"      {p.hint}")
    # A note of a title is no word on a work's standing (round 1 of #846).
    if not [p for p in said if p.severity != INFO]:
        known = sum(1 for one in looked if one.known)
        lines.append(f"    no registry said a work was retracted, withdrawn or under concern: "
                     f"{len(looked)} asked, {known} known to a registry that answered")  # fmt: skip
    return lines
