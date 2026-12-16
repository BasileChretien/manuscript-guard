"""G2's pass over one manuscript file: its bindings, its numbers and its listings.

`check_numbers` runs it on each file as saved and gathers what it returns across files. The
language server is to run it on the unsaved text of the file the author is typing in (design:
"The editor shows `check`'s findings, on save and as the author types"). The two then judge a
number the same way, under the headings above it (`Classifier.classify_under`): `p < 0.05`
under Methods is the threshold the author chose, and the same characters in Results a finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard import statement
from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.contracts.literature import Literature
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates import numbers_typed
from manuscript_guard.gates.numbers_intervals import _interval_order, in_sentences
from manuscript_guard.gates.numbers_said import (
    GATE,
    _hint_for,
    _keyed,
    _statement_hint,
    unresolved,
)
from manuscript_guard.gates.numbers_typed import (
    _typed_finding,
    _undeclared_threshold,
    _within,
    typed_choice,
)
from manuscript_guard.gates.typed_citations import Works, works_by
from manuscript_guard.keys import in_supplement, placed
from manuscript_guard.roundtrip import splits_a_paragraph
from manuscript_guard.text.tokens import find_atoms

if TYPE_CHECKING:
    from manuscript_guard.gates.numbers import _Read

# Unbound numbers reported per file before the rest are counted rather than listed.
#
# Nobody reads twenty thousand findings, and building them was quadratic — each one copied
# the whole findings tuple, so a file of 20,000 loose numbers took 72 seconds inside a
# command that is supposed to be safe to run on a manuscript someone sent you. Capping is
# also the honest shape: the count is still exact and the overflow says so, which is the
# same rule the AI-writing lint follows for a repeated phrase.
PER_FILE_CAP = 50

#: The codes the pass gives, each under gate G2: its own, a front matter's (`_markdown_read`),
#: an interval's (`_interval_order`), a typed choice's (`numbers_typed`) and a listing's
#: (`_fenced_code` and `_listings`, through `figure_source.judge_code_numbers`). No other check
#: of G2 gives one of them on a manuscript file: `unclassified-number` is also said of
#: `paper.yaml`, and two others of a reply to the reviewers. In a document edited since the
#: last check, the language server takes these out of the check's findings and shows the
#: pass's over the unsaved text instead. tests/test_lsp_reading.py holds the list to the code
#: that gives them.
CODES = frozenset(
    {
        "malformed-placeholder",
        "unresolved-binding",
        "value-splits-paragraph",
        "unclassified-number",
        "hand-authored-table",
        "front-matter-unreadable",
        "front-matter-abstract",
        "interval-reversed",
        "typed-parameter",
        "typed-software-version",
        "typed-dictionary-release",
        "threshold-undeclared",
        "raw-block",
        "code-block-text-number",
        "code-block-unread",
    }
)


@dataclass(frozen=True)
class Reading:
    """What a run of G2 knows before it reads a file: the project's rules for numbers, the
    values the analysis and the literature declare, and the works the bibliography holds.
    `check_numbers` makes one for each run."""

    project: Project
    namespace: dict[str, Value]
    #: The key of each literature entry the schema refused, with the file it is in.
    refused: dict[str, str]
    classifier: Classifier
    #: The values a typed number may stand for: a parameter, a software version, a release.
    choices: list[Value]
    dictionaries: list[Value]
    #: The conventions that hold only in the Methods (`numbers_typed.chosen_rules`).
    chosen: frozenset[str]
    #: Whether the analysis declares any parameter, so an undeclared threshold is worth saying.
    declares: bool
    works: Works


def reading_for(project: Project, namespace: dict[str, Value], literature: Literature) -> Reading:
    """The reading G2 makes of a project's files, with what it knows before the first."""
    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    choices = [value for value in namespace.values() if value.role]
    return Reading(
        project=project,
        namespace=namespace,
        refused=literature.refused,
        classifier=classifier,
        choices=choices,
        dictionaries=[value for value in choices if value.role == "dictionary"],
        chosen=numbers_typed.chosen_rules(classifier),
        declares=any(value.role == "parameter" for value in choices),
        works=works_by(project.path("literature") / "references.bib"),
    )


@dataclass(frozen=True)
class FilePass:
    """What G2's pass over one file found, and what it adds to what `check_numbers` gathers
    across files."""

    report: Report
    #: What the file's bindings refer to (`results.key`, `lit.key`, ...), which
    #: `_prose_as_value` and `_coverage` read across the files.
    referenced: frozenset[str]
    #: The file, its Markdown view and each binding with the sentence it stands in, for
    #: `quoted_whole`, `labelled` and `data_dates`.
    sentenced: tuple[Path, str, list]
    #: The file's numbers by kind, and its bindings, counted as `check` reports them.
    counts: dict[str, int]
    #: How many of its numbers each of the project's own `conventions:` or `terms:` accepted.
    by_project: dict[str, int]


def pass_over(reading: Reading, read: _Read) -> FilePass:
    """G2's pass over one file, as `read` holds its text."""
    report = Report().merge(read.notes).merge(_malformed(read))
    bound, referenced = _bindings(reading, read)
    report = report.merge(bound)
    # The sentences, the labels and the rules are read in the file as Markdown writes
    # it: a LaTeX file's Markdown view (`text/latex/views.py`), a Markdown file itself.
    view = read.view
    report = report.merge(_interval_order(read.placeholders, reading.namespace, read.path, view))
    sentenced = (read.path, view, in_sentences(read.placeholders, view))
    numbers, counts, by_project = _numbers(reading, read)
    report = report.merge(numbers).merge(read.code(reading.classifier))
    return FilePass(
        report=report,
        referenced=referenced,
        sentenced=sentenced,
        counts={**counts, "placeholders": len(read.placeholders)},
        by_project=by_project,
    )


def _malformed(read: _Read) -> Report:
    report = Report()
    for raw, offset, line in read.malformed:
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="malformed-placeholder",
                message=f"{raw} is not a valid binding and will be printed literally",
                path=read.path,
                line=line,
                hint=read.spell("the form is {{results.key}}, {{lit.key}}, {{table.key}}, "
                                "{{figure.key}}, {{ref.table.key}}, {{num.table.key}}, "
                                "{{method.step}} or {{statement.ai_use}}"),  # fmt: skip
                subject=raw, at=offset,
                sentence=placed(read.text, offset, in_supplement(read.path)),
            )
        )
    return report


def _bindings(reading: Reading, read: _Read) -> tuple[Report, frozenset[str]]:
    """The file's bindings that resolve to nothing, or print what breaks their paragraph; and
    what all of them refer to."""
    path, text, namespace = read.path, read.text, reading.namespace
    report = Report()
    for placeholder in read.placeholders:
        if placeholder.is_value and placeholder.ref not in namespace:
            said, hint = unresolved(placeholder.raw, placeholder.ref, namespace,
                                    reading.refused)  # fmt: skip
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="unresolved-binding",
                    message=said,
                    path=path,
                    line=placeholder.line,
                    col=placeholder.col,
                    hint=_statement_hint(reading.project, placeholder.key)
                    if placeholder.namespace == statement.NAMESPACE
                    else hint,
                    subject=placeholder.ref, at=placeholder.start,
                    sentence=placed(text, placeholder.start, in_supplement(path)),
                )
            )
        elif placeholder.is_value and (what := _splits(namespace[placeholder.ref])):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="value-splits-paragraph",
                    message=f"{placeholder.raw} prints {what} into its paragraph, where "
                    f"it can break the paragraph in parts in Word",
                    path=path,
                    line=placeholder.line,
                    col=placeholder.col,
                    hint="a value is printed inside a sentence; write what it holds in the "
                    f"{path.suffix}, as a block of its own, and bind only the numbers in it",
                    subject=placeholder.ref, at=placeholder.start,
                    sentence=placed(text, placeholder.start, in_supplement(path)),
                )
            )
    return report, frozenset(placeholder.ref for placeholder in read.placeholders)


def _numbers(reading: Reading, read: _Read) -> tuple[Report, dict[str, int], dict[str, int]]:
    """The file's numbers: each one typed for a declared value, accepted by a rule, or bound to
    nothing; with how many there were of each kind, and of each of the project's own rules."""
    path, text, classifier = read.path, read.text, reading.classifier
    report = Report()
    counts = dict.fromkeys(("atoms", "term", "structural", "convention", "project"), 0)
    by_project: dict[str, int] = {}
    loose = 0
    # One scan of this file per rule, reused by every atom in it. Matching each rule
    # against a window around each atom re-read the same characters once per number.
    scan = read.scan(classifier)
    releases = numbers_typed.typed_releases(read.view, reading.dictionaries)
    said: set[int] = set()
    for atom in find_atoms(text, read.masked):
        counts["atoms"] += 1
        release = _within(releases, atom)
        if release is not None:
            start, value = release
            if start not in said:
                said.add(start)
                report = report.with_findings(_typed_finding(value, atom, path, text))
            continue
        # Where the number sits decides what some rules mean. `p < 0.05` under Methods
        # is the threshold the author chose in advance; the same characters in Results
        # are a finding, and were passing as a convention.
        # A footnote's text is judged where it stands and at every reference to it in
        # the same file, where pandoc prints it.
        verdict = classifier.classify_under(atom, read.chains(atom.start), scan)
        if verdict.kind != UNCLASSIFIED:
            counts[verdict.kind] += 1
            if classifier.is_project_exemption(verdict):
                counts["project"] += 1
                label = verdict.rule if verdict.rule != "terms" else f"terms: {verdict.detail}"
                by_project[label] = by_project.get(label, 0) + 1
            typed = typed_choice(atom.text, verdict, reading.choices, reading.chosen)
            if typed is not None:
                report = report.with_findings(_typed_finding(typed, atom, path, text))
            elif reading.declares and numbers_typed.typed_threshold(
                atom.text, verdict, reading.chosen
            ):
                report = report.with_findings(_undeclared_threshold(atom, path, text))
            continue
        loose += 1
        if loose <= PER_FILE_CAP:
            report = report.with_findings(_unbound(reading, read, atom))
    if loose > PER_FILE_CAP:
        report = report.with_findings(_further(loose, path))
    return report, counts, by_project


def _unbound(reading: Reading, read: _Read, atom) -> Finding:
    path = read.path
    in_table = read.in_table(atom)
    return Finding(
        gate=GATE,
        code="hand-authored-table" if in_table else "unclassified-number",
        message=(
            f"{atom.text!r} in a hand-written table row"
            if in_table
            else f"{atom.text!r} is not bound to any source"
        ),
        path=path,
        line=atom.line,
        col=atom.col,
        context=atom.line_text.strip()[:160],
        hint=read.spell(
            "tables are generated from results; replace the table with "
            "{{table.<key>}} and emit it from the analysis"
            if in_table
            else _hint_for(atom, reading.works, latex=path.suffix == ".tex")
        ),
        **_keyed(atom, read.text, path),
    )


def _further(loose: int, path: Path) -> Finding:
    return Finding(
        gate=GATE,
        code="unclassified-number",
        message=f"{loose - PER_FILE_CAP} further unbound number(s) in "
        f"{path.name}, not listed individually",
        path=path,
        hint="the first "
        f"{PER_FILE_CAP} are above; a file in this state usually needs its "
        "numbers bound in bulk rather than one finding at a time",
        # One for the file, past the cap (`keys`).
        subject=f"further numbers in {path.name}", sentence="-",
    )


def _splits(value: Value) -> str | None:
    """What in a value's display would break the paragraph that prints it; None if nothing.

    Identifiers are given to the source before bindings are substituted, and a paragraph whose
    source holds display maths gets none (`roundtrip.splits_a_paragraph`). A value printing
    `$$y = 2.1 x$$` put it into a paragraph that had one: pandoc gave the equation a Word
    paragraph of its own, only the part before it carried the identifier, and a co-author's
    swap of that part moved the whole sentence in the .md. A line break is refused too: what
    can start on the next line - a blank line, a fence, a `<div>` - ends the paragraph there.
    """
    if "\n" in value.display or "\r" in value.display:
        return "a line break"
    return splits_a_paragraph(value.display)
