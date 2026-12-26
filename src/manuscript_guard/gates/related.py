"""G8 — this paper against the earlier outputs of the same study or the same data.

A cohort of 1,204 in the conference abstract and 1,187 in the article, with nothing said,
reads to an editor as a number nobody can account for. Two papers from one database
extraction, the second not saying the first exists, read as duplicate publication, which
ICMJE asks authors to declare and journals treat as misconduct.

What is compared is what both sides state as data, never what their prose means:

- through a copy of the earlier project (`related --take`), every result key both emit,
  and the pairs the author declares for a key renamed since, value against value;
- through the earlier output's text or copied outputs, each value the author recorded
  with the sentence that states it, the sentence checked against the stored copy as the
  ledger's quotes are.

A difference is explained when the author records why, and the manuscript tells the reader
in a sentence that can be found in it. Unexplained, it warns, and fails at submission. A
difference in a declared choice of the analysis (a parameter, a coding dictionary's
release, a label such as the study period) is a change of method: it is listed, warns
without a reason, and never fails, since a method may rightly change between two papers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from fnmatch import fnmatchcase
from pathlib import Path

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.dictionary import Dictionary
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results, load_results
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report, cut
from manuscript_guard.gates.design import plan_path
from manuscript_guard.gates.numbers import source_files
from manuscript_guard.gates.related_methods import (
    ambiguous_headings,
    earlier_plan,
    folded_title,
    models_compared,
    period_compared,
    read_dictionaries,
    section_keys,
    sections_compared,
    shown,
    this_plan,
    variables_compared,
)
from manuscript_guard.gates.revision import as_quoted, quoted_in, rendered_manuscript
from manuscript_guard.literature.related import (
    GATE,
    Output,
    Pair,
    Recorded,
    Related,
    load_related,
    read_snapshot,
)
from manuscript_guard.literature.sources import (
    UnreadableSource,
    quote_found,
    read_unfolded,
    states_value,
)
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import anded, in_turn, ours, say
from manuscript_guard.text.masking import blank_comments
from manuscript_guard.text.placeholders import substitute
from manuscript_guard.text.reader import LATEX, citation_uses, manuscript_format
from manuscript_guard.zotero.citations import find_citations

#: The roles of a value that is a choice of the analysis rather than a measurement.
METHOD_ROLES = frozenset({"parameter", "dictionary"})
#: A version of what the analysis ran on: not compared, since every later paper runs later
#: software, and not a method of the paper.
SOFTWARE = "software"

#: What each finding of a difference says of it, in the listing `related` prints.
STATES = {
    "related-number-differs": "differs",
    "related-reason-not-in-text": "differs; reason not in the text",
    "related-number-explained": "explained",
    "related-method-differs": "method changed",
    "related-method-explained": "method changed; reason given",
}


@dataclass(frozen=True)
class Compared:
    """One value held to the earlier output's: the keys, both printings, and what came of it."""

    output: str
    earlier: str
    here: str
    then: str
    now: str
    state: str
    #: A model or a section of the plan, which the counts of values compared leave out.
    method: bool = False


@dataclass
class _Seen:
    """What is read of the manuscript once, for every output that needs it."""

    project: Project
    displays: dict[str, str]
    _cited: frozenset[str] | None = None
    _text: str | None = None
    rows: list[Compared] = field(default_factory=list)
    #: Values whose copy is recorded, kept out of git and not on this computer.
    not_here: int = 0

    @property
    def cited(self) -> frozenset[str]:
        """Every citekey the manuscript cites where a reader sees it, comments left out."""
        if self._cited is None:
            keys = set()
            if manuscript_format(self.project.path("manuscript")) == LATEX:
                keys.update(_printed_citekeys(self.project))
            for path in source_files(self.project.path("manuscript")):
                text = blank_comments(read_text(path))
                keys.update(use.citekey for use in find_citations(text, path))
            self._cited = frozenset(keys)
        return self._cited

    def says(self, sentence: str) -> bool:
        """Whether the manuscript prints `sentence`, as G13 looks for a quoted change: with
        its bindings filled in, comments, emphasis and line breaks left out. A binding in the
        sentence is read filled in too, as it is in a response's quote."""
        if self._text is None:
            self._text = as_quoted(rendered_manuscript(self.project, self.displays))
        return quoted_in(as_quoted(substitute(sentence, self.displays)), self._text)


def _printed_citekeys(project: Project) -> set[str]:
    """Each key a LaTeX paper cites where a reader sees it: the reader masks a comment, as
    `blank_comments` does; a file nothing inputs prints nothing, and `\\nocite` puts an entry
    in the list without citing it in the text (round 1 of G13 in step 8)."""
    from manuscript_guard.text.latex.structure import read_document

    folder = project.path("manuscript")
    loose = {folder / source.path for part in (False, True)
             for source in read_document(folder, supplementary=part).sources if source.loose}
    return {use.citekey for use in citation_uses(project)
            if use.path not in loose and not use.raw.startswith("\\nocite")}  # fmt: skip


def check_related(
    project: Project,
    namespace: dict[str, Value],
    results: Results,
    *,
    submission: bool = False,
) -> Report:
    """Each earlier output in `literature/related.yaml`, held to this paper."""
    return compare_related(project, namespace, results, submission=submission)[0]


def compare_related(
    project: Project,
    namespace: dict[str, Value],
    results: Results,
    *,
    submission: bool = False,
) -> tuple[Report, list[Compared]]:
    """The findings, and every value compared with what came of it."""
    related, report = load_related(project)
    if related is None:
        return report, []
    strict = FAIL if submission else WARN
    seen = _Seen(project, {ref: value.display for ref, value in namespace.items()})
    for output in related.outputs:
        report = report.merge(_files(project, related, output))
        report = report.merge(_disclosed(related, output, strict, seen))
        report = report.merge(_against_copy(project, related, output, results, strict, seen))
        for recorded in output.values:
            report = report.merge(
                _recorded(project, related, output, recorded, results, strict, seen)
            )
    counted = report.with_counts(
        related_outputs=len(related.outputs),
        related_values_compared=sum(1 for row in seen.rows if not row.method),
        related_values_differ=sum(1 for row in seen.rows if not row.method and row.state != "same"),
        related_values_not_here=seen.not_here,
    )
    return counted, seen.rows


def _finding(related: Related, code: str, message: str, **rest) -> Finding:
    return Finding(gate=GATE, code=code, message=message, **{"path": related.path, **rest})


# ----------------------------------------------------------------------- what is shared


def _files(project: Project, related: Related, output: Output) -> Report:
    """Its own files where it shares the data or the study with authors, and those it names."""
    findings = []
    literature = project.path("literature")
    for name in output.files:
        if other_computer(name, project.root):
            findings.append(
                _finding(
                    related,
                    "related-file-missing",
                    say(
                        "{name}: {file} is on another computer, and is not looked for",
                        name=output.name,
                        file=name,
                    ),
                    severity=WARN,
                    line=output.line,
                    hint="on Windows just looking for it signs you in to that computer; copy the "
                    "earlier analysis's output under literature/ and name it there, or take it "
                    "off `files`",
                )
            )
        elif not (literature / name).is_file():
            findings.append(
                _finding(
                    related,
                    "related-file-missing",
                    say(
                        "{name}: {name_2} is not under {name_2x}/",
                        name=output.name,
                        name_2=name,
                        name_2x=literature.name,
                    ),
                    severity=WARN,
                    line=output.line,
                    hint="copy the earlier analysis's output there, or take it off `files`",
                )
            )
    # An earlier paper of the same authors on other data has nothing to compare: its files
    # are asked for only where it shares the data or the study as well.
    if (
        output.overlaps
        and output.project is None
        and not output.files
        and output.files_unavailable is None
    ):
        findings.append(
            _finding(
                related,
                "related-files-missing",
                say(
                    "{name}: it shares {shares} with this paper, and "
                    "neither "
                    "its project nor its outputs are given, so it can be compared only with "
                    "what it printed",
                    name=output.name,
                    shares=anded(output.shares),
                ),
                severity=WARN,
                line=output.line,
                hint="name its manuscript-guard project (`project:`, `revision:`) and run "
                "`manuscript-guard related --take`, or copy its analysis outputs in (`files:`), "
                "or say why they cannot be had (`files_unavailable:`)",
            )
        )
    return Report(tuple(findings))


def _disclosed(related: Related, output: Output, strict: str, seen: _Seen) -> Report:
    """Data or a study shared with authors is told to the journal: cited, or said."""
    if not output.overlaps:
        return Report()
    if output.citekey is not None and output.citekey in seen.cited:
        return Report()
    if output.disclosed_by is not None and seen.says(output.disclosed_by):
        return Report()
    if output.disclosed_by is not None:
        said = say("the sentence `disclosed_by` gives is not in the manuscript")
    elif output.citekey is not None:
        said = say("the manuscript does not cite it")
    else:
        said = say("the manuscript neither cites it nor says it")
    return Report(
        (
            _finding(
                related,
                "related-undisclosed",
                say(
                    "{name} shares {shares} with this paper, and {said}",
                    name=output.name,
                    shares=anded(output.shares),
                    said=said,
                ),
                severity=strict,
                line=output.line,
                context=output.disclosed_by,
                hint="cite it, or give in `disclosed_by` the manuscript's sentence that "
                "discloses it; declare it in the covering letter as well (ICMJE: overlapping "
                "publications)",
            ),
        )
    )


# ----------------------------------------------------------------------- the copy


def _against_copy(
    project: Project,
    related: Related,
    output: Output,
    results: Results,
    strict: str,
    seen: _Seen,
) -> Report:
    """Every key both projects emit, and every pair, value against value."""
    snapshot, problem = read_snapshot(project, output.id)
    if problem is not None:
        return Report(
            (
                _finding(
                    related,
                    "related-snapshot-unreadable",
                    say(
                        "{name}: its copy cannot be read: {problem}",
                        name=output.name,
                        problem=problem,
                    ),
                    severity=strict,
                    line=output.line,
                    hint=say("take it again: `manuscript-guard related --take {id}`", id=output.id),
                ),
            )
        )
    if snapshot is None:
        if output.project is None:
            return Report()
        return Report(
            (
                _finding(
                    related,
                    "related-not-taken",
                    say(
                        "{name}: its project is named and no copy of it is kept, so its "
                        "numbers were not compared",
                        name=output.name,
                    ),
                    severity=strict,
                    line=output.line,
                    hint=say("run `manuscript-guard related --take {id}`", id=output.id),
                ),
            )
        )
    report = Report()
    manifest = snapshot.manifest
    if snapshot.edited:
        report = report.with_findings(
            _finding(
                related,
                "related-snapshot-edited",
                say(
                    "{name}: its copy changed since it was taken: {files}",
                    name=output.name,
                    files=list(snapshot.edited),
                ),
                path=snapshot.folder,
                hint=say(
                    "a copied result edited by hand compares nothing; take it again: "
                    "`manuscript-guard related --take {id}`",
                    id=output.id,
                ),
            )
        )
        return report
    if (manifest["project"], manifest.get("revision")) != (output.project, output.revision):
        report = report.with_findings(
            _finding(
                related,
                "related-taken-elsewhere",
                say(
                    "{name}: its copy was taken from {project} at {revision}, which the entry no "
                    "longer names, so another output was compared"
                    if manifest.get("revision")
                    else "{name}: its copy was taken from {project}, which the entry no longer "
                    "names, so another output was compared",
                    name=output.name,
                    project=manifest["project"],
                    revision=manifest.get("revision"),
                ),
                severity=strict,
                line=output.line,
                hint=say("take it again: `manuscript-guard related --take {id}`", id=output.id),
            )
        )
    earlier, loaded = load_results(snapshot.folder / "results")
    if not loaded.ok:
        first = loaded.failures[0]
        return report.with_findings(
            _finding(
                related,
                "related-snapshot-unreadable",
                say(
                    "{name}: its copied results cannot be read: {message}",
                    name=output.name,
                    message=ours(first.message),
                ),
                severity=strict,
                line=output.line,
                hint=say("take it again: `manuscript-guard related --take {id}`", id=output.id),
            )
        )
    paired = {pair.earlier for pair in output.pairs} | {pair.here for pair in output.pairs}
    for key in sorted(set(earlier.values) & set(results.values) - paired):
        if any(fnmatchcase(key, apart.keys) for apart in output.not_compared):
            continue
        if not (earlier.values[key].quoted and results.values[key].quoted):
            # Printed by neither paper or by one only: no reader sees the two side by side.
            continue
        report = report.merge(
            _compare(related, output, earlier.values[key], results.values[key], None, strict, seen)
        )
    for pair in output.pairs:
        then, now = earlier.values.get(pair.earlier), results.values.get(pair.here)
        if then is None or now is None:
            missing = (
                say("the earlier project emits no {earlier}", earlier=pair.earlier)
                if then is None
                else say("this project emits no {here}", here=pair.here)
            )
            report = report.with_findings(
                _finding(
                    related,
                    "related-pair-unmatched",
                    say(
                        "{name}: {missing}, so the pair compares nothing",
                        name=output.name,
                        missing=missing,
                    ),
                    severity=strict,
                    line=pair.line,
                    hint=say(
                        "name keys both emit; the copy's are under {file}/results/",
                        file=snapshot.folder.name,
                    ),
                )
            )
            continue
        report = report.merge(_compare(related, output, then, now, pair, strict, seen))
    return report.merge(
        _methods(project, (related, output), snapshot.folder, (earlier, results), strict, seen)
    )


def _methods(
    project: Project,
    entry: tuple[Related, Output],
    folder: Path,
    both: tuple[Results, Results],
    strict: str,
    seen: _Seen,
) -> Report:
    """The models both fitted under one key, the sections both plans have under one
    heading, and the variables both data dictionaries have under one name, with the study
    period: each that differs is a change of method, said and never judged."""
    (related, output), (earlier, results) = entry, both
    report = Report()
    for key, said in models_compared(earlier.models, results.models):
        because = next((c.because for c in output.methods if c.model == key), None)
        then, now = earlier.models[key].formula, results.models[key].formula
        what = say("model {name}", name=key)
        report = report.merge(_method(related, output, what, said, because, (then, now), seen))
    plan, then_plan = plan_path(project), earlier_plan(folder)
    plans = (then_plan, this_plan(plan)) if then_plan is not None and plan.is_file() else None
    for title, key, there, here in sections_compared(*plans) if plans else ():
        because = next((c.because for c in output.methods
                        if c.plan_section is not None and folded_title(c.plan_section) == key),
                       None)  # fmt: skip
        said = say("it reads '{there}' there and '{here}' here", there=there, here=here)
        what = say("the plan's {title}", title=title)
        report = report.merge(_method(related, output, what, said, because, (there, here), seen))
    for title in ambiguous_headings(*plans) if plans else ():
        report = report.with_findings(
            _finding(related, "related-section-ambiguous",
                     say("{name}: the plan's {title} stands twice in one of the two plans, "
                         "so which answers which is not guessed and it is not compared",
                         name=output.name, title=title),
                     severity=INFO, line=output.line,
                     hint="give each section a heading of its own in both plans")  # fmt: skip
        )
    dictionaries, unread = _dictionaries(project, folder, (related, output))
    report = report.merge(unread).merge(_dictionary_methods((related, output), dictionaries, seen))
    compared = {
        "model": set(earlier.models) & set(results.models),
        "plan_section": section_keys(plans[0]) & section_keys(plans[1]) if plans else set(),
        "variable": set(dictionaries[0].names) & set(dictionaries[1].names)
        if dictionaries
        else set(),
        "dictionary": {"study_period"}
        if dictionaries and any(d.study_period for d in dictionaries)
        else set(),
    }
    return report.merge(_unmatched(related, output, compared, strict))


def _dictionaries(
    project: Project, folder: Path, entry: tuple[Related, Output]
) -> tuple[tuple[Dictionary, Dictionary] | None, Report]:
    """Both data dictionaries, where both projects keep one and both read. One that does
    not read is said, as a note, and nothing of either is compared: this paper's own is
    failed by G12 already, and the copy's is what the earlier project held then."""
    related, output = entry
    both, unread = read_dictionaries(folder, project)
    if unread is None:
        return both, Report()
    found = _finding(related, "related-dictionary-unreadable",
                     say("{name}: {unread}, so the two dictionaries were not compared",
                         name=output.name, unread=unread),
                     severity=INFO, line=output.line,
                     hint="put this paper's right where G12 says; the copy's is the earlier "
                     "project's as it stood, and is compared once a revision whose "
                     "dictionary reads is taken")  # fmt: skip
    return None, Report((found,))


def _dictionary_methods(
    entry: tuple[Related, Output],
    dictionaries: tuple[Dictionary, Dictionary] | None,
    seen: _Seen,
) -> Report:
    """Each variable both dictionaries have that is recorded otherwise, and the study
    period: each a change of method, said and never judged."""
    if dictionaries is None:
        return Report()
    related, output = entry
    report = Report()
    for name, differs in variables_compared(*dictionaries):
        because = next((c.because for c in output.methods if c.variable == name), None)
        said, what = in_turn([d.said for d in differs]), say("variable {name}", name=name)
        report = report.merge(_method(related, output, what, said, because, shown(differs), seen))
    period = period_compared(*dictionaries)
    if period is not None:
        because = next((c.because for c in output.methods if c.dictionary == "study_period"),
                       None)  # fmt: skip
        report = report.merge(
            _method(related, output, say("the data dictionary"), period.said, because,
                    shown([period]), seen)  # fmt: skip
        )
    return report


def _named(part: str, name: str) -> str:
    """How a finding names what a reason under `methods:` names."""
    if part == "model":
        return say("model {name}", name=name)
    if part == "plan_section":
        return say("section {name}", name=name)
    if part == "variable":
        return say("variable {name}", name=name)
    return say("data dictionary's study period")


def _unmatched(
    related: Related, output: Output, compared: dict[str, set[str]], strict: str
) -> Report:
    """A reason that names no model both fitted, no section both plans have, no variable
    both dictionaries have, or a study period neither gives, explains nothing, as a pair
    naming a key nobody emits compares nothing (round 1 of #402)."""
    findings = []
    for changed in output.methods:
        part, name = changed.named
        if (folded_title(name) if part == "plan_section" else name) in compared[part]:
            continue
        findings.append(
            _finding(related, "related-pair-unmatched",
                     say("{name}: `methods:` names the {named}, which is not compared in both "
                         "projects (missing from one, or standing twice), so its reason explains "
                         "nothing", name=output.name, named=_named(part, name)),
                     severity=strict, line=output.line,
                     hint="name a model both fitted, a heading both plans have once, a "
                     "variable both data dictionaries have, or a study period one of them "
                     "gives")  # fmt: skip
        )
    return Report(tuple(findings))


def _method(
    related: Related,
    output: Output,
    what: str,
    said: str,
    because: str | None,
    printed: tuple[str, str],
    seen: _Seen,
) -> Report:
    message = say("{name}: {what}: {said}", name=output.name, what=what, said=said)
    if because is not None:
        found = _finding(related, "related-method-explained", say(
            "{message}: {because}", message=message, because=because
        ),
                         severity=INFO, line=output.line)  # fmt: skip
    else:
        found = _finding(
            related,
            "related-method-differs",
            message,
            severity=WARN,
            line=output.line,
            hint="say in the Methods why it changed, and record why under `methods:`; the "
            "review panel weighs it, nothing here judges it",
        )
    seen.rows.append(
        Compared(output.id, str(what), str(what), *printed, STATES[found.code], method=True)
    )
    return Report((found,))


def _compare(
    related: Related,
    output: Output,
    then: Value,
    now: Value,
    pair: Pair | None,
    strict: str,
    seen: _Seen,
) -> Report:
    if SOFTWARE in (then.role, now.role):
        return Report()
    row = Compared(output.id, then.key, now.key, then.display, now.display, "same")
    if _same(then, now):
        seen.rows.append(row)
        return Report()
    said = say(
        "{name}: {key} is {there} there and {now} here"
        if then.key == now.key
        else "{name}: {key} (here {here}) is {there} there and {now} here",
        name=output.name,
        key=then.key,
        here=now.key,
        there=then.display,
        now=now.display,
    )
    method = bool({then.role, now.role} & METHOD_ROLES) or then.label or now.label
    line = pair.line if pair is not None else output.line
    because = pair.because if pair is not None else None
    says = pair.manuscript_says if pair is not None else None
    judged = _judged(related, said, method, because, says, line, strict, seen)
    seen.rows.append(replace(row, state=STATES[judged.findings[0].code]))
    return judged


def _judged(
    related: Related,
    said: str,
    method: bool,
    because: str | None,
    says: str | None,
    line: int | None,
    strict: str,
    seen: _Seen,
) -> Report:
    """A difference: explained, a change of method, or a number nobody accounts for."""
    if method:
        if because is not None:
            return Report(
                (_finding(related, "related-method-explained", say(
                    "{said}: {because}", said=said, because=because
                ),
                          severity=INFO, line=line),)
            )  # fmt: skip
        return Report(
            (
                _finding(
                    related,
                    "related-method-differs",
                    say("{said}: a choice of the analysis changed", said=said),
                    severity=WARN,
                    line=line,
                    hint="record why in a pair (`because:`) and say it in the Methods; the "
                    "review panel weighs it, nothing here judges it",
                ),
            )
        )
    if because is not None and says is not None and seen.says(says):
        return Report(
            (_finding(related, "related-number-explained", say(
                "{said}: {because}", said=said, because=because
            ),
                      severity=INFO, line=line),)
        )  # fmt: skip
    if because is not None:
        return Report(
            (
                _finding(
                    related,
                    "related-reason-not-in-text",
                    say(
                        "{said}; the reason is recorded ({because}) and the manuscript does not "
                        "print the sentence `manuscript_says` gives"
                        if says is not None
                        else "{said}; the reason is recorded ({because}) and no sentence of the "
                        "manuscript is given that tells the reader",
                        said=said,
                        because=because,
                    ),
                    severity=strict,
                    line=line,
                    context=says,
                    hint="give in `manuscript_says` the manuscript's sentence that says why, "
                    "as the manuscript writes it (a binding may be filled in)",
                ),
            )
        )
    return Report(
        (
            _finding(
                related,
                "related-number-differs",
                say("{said}, and nothing says why", said=said),
                severity=strict,
                line=line,
                hint="if one of them is wrong, put it right; otherwise record why in a pair "
                "(`because:`) and the manuscript's sentence that says so (`manuscript_says:`); "
                "keys that are not the same quantity go under `not_compared`",
            ),
        )
    )


def _same(then: Value, now: Value) -> bool:
    """Printed alike, or the same number to nine significant digits, as `verify` holds a
    re-run to: "2.3" and "2.31" of one estimate are one value printed to other places."""
    if _folded(then.display) == _folded(now.display):
        return True
    a, b = then.value, now.value
    if _numeric(a) and _numeric(b):
        return f"{float(a):.9g}" == f"{float(b):.9g}"
    return a == b


def _numeric(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# ----------------------------------------------------------------------- the text


def _recorded(
    project: Project,
    related: Related,
    output: Output,
    recorded: Recorded,
    results: Results,
    strict: str,
    seen: _Seen,
) -> Report:
    """A value read from the earlier output: in its stored copy, and as this paper has it.

    A copy recorded, kept out of git and not on this computer, as in CI (`literature/away.py`),
    is noted; what needs no copy runs all the same: the value in its quote, the pair, the
    comparison with this paper's result."""
    from manuscript_guard.literature.away import away

    path = project.path("literature") / recorded.source_file
    where = say("{name}: {value}", name=output.name, value=recorded.value)
    if other_computer(recorded.source_file, project.root):
        return Report(
            (
                _finding(
                    related,
                    "related-source-missing",
                    say(
                        "{where} is read from {source_file}, on another computer, which is not "
                        "looked for",
                        where=where,
                        source_file=recorded.source_file,
                    ),
                    line=recorded.line,
                    hint="on Windows just looking for it signs you in to that computer; copy the "
                    "file into literature/sources/ and name it there",
                ),
            )
        )
    if not path.is_file() and away(project).holds(recorded.source_file):
        seen.not_here += 1
        note = _finding(
            related,
            "related-source-not-here",
            say(
                "{where} is read from {source_file}, which is not on this computer. "
                "literature/sources.yaml records it as stored, and the copies are kept out of "
                "git, so the quote was not checked against it here",
                where=where,
                source_file=recorded.source_file,
            ),
            severity=INFO,
            line=recorded.line,
            hint="on the computer that holds the copies, `check` holds the quote to it",
        )
        return Report((note,)).merge(_stated(related, output, recorded, results, strict, seen))
    if not path.is_file():
        return Report(
            (
                _finding(
                    related,
                    "related-source-missing",
                    say(
                        "{where} is read from {source_file}, which is not in the "
                        "literature folder",
                        where=where,
                        source_file=recorded.source_file,
                    ),
                    line=recorded.line,
                    hint="store the published copy under sources/, or the copied output "
                    "where `files` names it",
                ),
            )
        )
    try:
        text = read_unfolded(path)
    except UnreadableSource as exc:
        return Report(
            (_finding(related, "related-source-unreadable", say(
                "{where}: {exc}", where=where, exc=str(exc)
            ), severity=WARN,
                      line=recorded.line,
                      hint="the value cannot be held to a copy nothing can read"),)
        )  # fmt: skip
    # As G7 looks for a ledger quote: laid out, in a PDF's reading order, and with the
    # hyphens between letters dropped (Drug_Japan D7).
    if not quote_found(path, recorded.quote, text):
        return Report(
            (
                _finding(
                    related,
                    "related-quote-not-in-source",
                    say(
                        "{where}: the quote is not in {source_file}",
                        where=where,
                        source_file=recorded.source_file,
                    ),
                    line=recorded.line,
                    context=cut(recorded.quote, 140),
                    hint="copy the sentence from the stored copy rather than retyping it",
                ),
            )
        )
    return _stated(related, output, recorded, results, strict, seen)


def _stated(
    related: Related,
    output: Output,
    recorded: Recorded,
    results: Results,
    strict: str,
    seen: _Seen,
) -> Report:
    """What needs no copy of a value read from the earlier output: that its quote states it,
    and how it compares with this paper's."""
    where = say("{name}: {value}", name=output.name, value=recorded.value)
    if not states_value(recorded.quote, recorded.value):
        return Report(
            (
                _finding(
                    related,
                    "related-value-not-in-quote",
                    say("{where} is not in the quote offered for it", where=where),
                    line=recorded.line,
                    context=cut(recorded.quote, 140),
                    hint="quote the sentence that states it, or record it as the earlier "
                    "output prints it",
                ),
            )
        )
    now = results.values.get(recorded.here)
    if now is None:
        return Report(
            (
                _finding(
                    related,
                    "related-pair-unmatched",
                    say(
                        "{where}: this project emits no {here}, so it is compared with nothing",
                        where=where,
                        here=recorded.here,
                    ),
                    severity=strict,
                    line=recorded.line,
                    hint="name the key this paper reports the same quantity under",
                ),
            )
        )
    if now.role == SOFTWARE:
        return Report()
    row = Compared(output.id, recorded.here, now.key, recorded.value, now.display, "same")
    if _same_printed(recorded.value, now):
        seen.rows.append(row)
        return Report()
    said = say(
        "{name}: {key} is {there} there and {now} here",
        name=output.name,
        key=recorded.here,
        there=recorded.value,
        now=now.display,
    )
    method = now.role in METHOD_ROLES or now.label
    judged = _judged(
        related, said, method, recorded.because, recorded.manuscript_says, recorded.line,
        strict, seen,
    )  # fmt: skip
    seen.rows.append(replace(row, state=STATES[judged.findings[0].code]))
    return judged


#: The spaces a printed number may group its digits with (no-break, thin, narrow no-break),
#: and the minus sign, each as the ASCII it is read as. Written by code point, since each
#: looks like the character it stands for.
_SPACES = str.maketrans({chr(0x00A0): " ", chr(0x2009): " ", chr(0x202F): " ", chr(0x2212): "-"})
_MIDDLE_DOT = chr(0x00B7)
#: A number as a paper prints it: a sign, digits that may be grouped by commas or spaces, a
#: decimal point or a middle dot, and a percent sign. The digits before the point may be left
#: out, as a style that drops the leading zero writes ".45".
_PRINTED = re.compile(
    r"^([-+]?)(\d{1,3}(?:[, ]\d{3})+|\d+)?(?:[." + _MIDDLE_DOT + r"](\d+))?\s?%?$"
)


def _printed(text: str) -> tuple[Decimal, int] | None:
    """The number a printed value is, and its decimal places; None for anything else."""
    found = _PRINTED.match(text.translate(_SPACES).strip())
    if found is None:
        return None
    sign, whole, fraction = found.groups()
    if whole is None and fraction is None:
        return None  # a sign alone, or a percent sign
    try:
        number = Decimal(sign + re.sub(r"[, ]", "", whole or "0") + "." + (fraction or "0"))
    except InvalidOperation:
        return None
    return number, len(fraction or "")


def _same_printed(printed: str, now: Value) -> bool:
    """Whether a value the earlier output printed is this one: as numbers where both
    printings are one, otherwise as text."""
    then, here = _printed(printed), _printed(now.display)
    if then is None or here is None:
        return _folded(printed) == _folded(now.display)
    return _within(then, here)


def _within(then: tuple[Decimal, int], here: tuple[Decimal, int]) -> bool:
    """Within half a unit of the coarser printing: "2.3" there is "2.31" here. Each side is
    the value rounded to its own places, and the coarser grid's midpoints lie on the finer
    one, so one value printed twice is never further apart than that."""
    places = min(then[1], here[1])
    return abs(then[0] - here[0]) <= Decimal(5) / Decimal(10) ** (places + 1)


def _folded(text: str) -> str:
    return " ".join(text.translate(_SPACES).split()).casefold()
