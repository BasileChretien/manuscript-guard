"""G2 — every number in the manuscript source is accounted for, in both directions.

Forward: no numeric atom in any source file may be unclassified. A results-derived number
cannot appear as a literal, because in source it must be a `{{results.key}}` placeholder.

Backward: every results value declared as quoted must actually be referenced somewhere. A
registry that binds a handful of numbers and reports "all clear" is worse than no registry,
because it converts an unexamined manuscript into a confident one. Coverage is therefore
part of the gate rather than a footnote in its output.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as _field
from functools import partial
from pathlib import Path

from manuscript_guard.classify import (
    UNCLASSIFIED,
    Classifier,
    Scan,
)
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.literature import Literature
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import INFO, WARN, Finding, Report, cut
from manuscript_guard.gates import numbers_intervals
from manuscript_guard.gates.data_dates import data_dates, dates_in_english
from manuscript_guard.gates.labels import labelled
from manuscript_guard.gates.numbers_file import pass_over, reading_for
from manuscript_guard.gates.numbers_intervals import _STOPS, _declared_intervals
from manuscript_guard.gates.numbers_replies import _replies
from manuscript_guard.gates.numbers_said import GATE, _how_to_declare
from manuscript_guard.gates.numbers_settings import setting_bindings
from manuscript_guard.gates.numbers_typed import _unread_parameters
from manuscript_guard.keys import MAIN, NONE, digest, statistic
from manuscript_guard.said import ours, reworded, say
from manuscript_guard.text.latex import views as latex_views
from manuscript_guard.text.masking import (
    NUL,
    fenced_blocks,
    front_matter_abstract,
    front_matter_end,
    front_matter_problem,
    mask,
)
from manuscript_guard.text.placeholders import parse
from manuscript_guard.text.reference_lists import reference_lists
from manuscript_guard.text.sections import chain_at, chains_at, footnote_index, heading_index
from manuscript_guard.text.tokens import find_atoms
from manuscript_guard.titles import BOUND_SETTINGS

SOURCE_GLOB = "*.md"

#: Everything under here is supplementary material: checked like the rest of the manuscript,
#: built as its own document, and not counted against the main text's limits. A directory
#: rather than a declaration, because that is how figures and results already work — and
#: because a heading can be renamed without anyone noticing what left the submission.
SUPPLEMENTARY = "supplementary"


def source_files(
    manuscript_dir: Path, *, main_text_only: bool = False, glob: str = SOURCE_GLOB
) -> list[Path]:
    """Every Markdown source, skipping directories whose name starts with `_` or `.`. `glob`
    is for `text/reader.py`, which lists a LaTeX manuscript's `.tex` files the same way.

    The underscore convention gives an author somewhere to keep notes and abandoned drafts
    without either polluting the report or being silently exempted from it: the rule is
    visible in the directory name.

    `main_text_only` drops `supplementary/`. Every gate that reads prose should read the
    supplement too — a fabricated number in a supplementary table is still fabricated — so
    this is for the two places that mean the main text specifically: the journal's word and
    display-item limits, and the count the title page declares to the editor.
    """
    if not manuscript_dir.exists():
        return []
    out = []
    for path in sorted(manuscript_dir.rglob(glob)):
        parts = path.relative_to(manuscript_dir).parts
        if any(part.startswith((".", "_")) for part in parts):
            continue
        if main_text_only and len(parts) > 1 and parts[0] == SUPPLEMENTARY:
            continue
        out.append(path)
    return out


def why_no_manuscript(project: Project) -> str | None:
    """Why the gates have no manuscript to read, in a sentence, or None where they have one.

    A folder that holds no Markdown the gates read is a `.qmd` draft, a mistyped
    `paths.manuscript`, or every file kept under `_drafts/`. The gates that read the
    manuscript then read nothing, and the run failed only through what that left behind:
    every result quoted nowhere, one finding each."""
    folder = project.path("manuscript")
    if source_files(folder):
        return None
    try:
        shown = folder.relative_to(project.root).as_posix() + "/"
    except ValueError:
        shown = str(folder)
    if not folder.exists():
        return say("there is no manuscript folder: {folder} does not exist", folder=shown)
    found = [path for path in folder.rglob("*") if path.is_file()]
    said = say(
        "{folder} holds no Markdown file the gates read: they read every {glob} in it and its "
        "subfolders, except one whose name, or a folder's above it, starts with '.' or '_'",
        folder=shown,
        glob=SOURCE_GLOB,
    )
    aside = sum(1 for path in found if path.match(SOURCE_GLOB))
    if aside:
        more = say(
            "1 such file is set aside by its name"
            if aside == 1
            else "{count} such files are set aside by their names",
            count=aside,
        )
        said = say("{first}; {then}", first=said, then=more)
    others = sorted({path.suffix.lower() for path in found if not path.match(SOURCE_GLOB)} - {""})
    if others:
        more = say("it holds {suffixes} file(s), which are not read", suffixes=others)
        said = say("{first}; {then}", first=said, then=more)
    return said


def is_supplementary(manuscript_dir: Path, path: Path) -> bool:
    """Does this source belong to the supplement rather than to the paper?"""
    try:
        parts = Path(path).relative_to(manuscript_dir).parts
    except ValueError:
        return False
    return len(parts) > 1 and parts[0] == SUPPLEMENTARY


def has_supplement(manuscript_dir: Path) -> bool:
    """Whether the paper has a supplement for the Word build to make: a Markdown source of one,
    and no other file in its folder."""
    return any(is_supplementary(manuscript_dir, path) for path in source_files(manuscript_dir))


def printed_order(paths: list[Path], *, supplementary: bool) -> list[Path]:
    """The files of one document in the order the build prints them: the supplement's by
    file name, the main text's with `main.md` first and the rest by file name, whatever
    their paths sort as. Shared with the paragraph record, which reads what stands beside a
    paragraph across the files: read in path order, `1_methods.md` came before `main.md`,
    and the heading opening it was beside no paragraph it stands beside in Word."""
    if supplementary:
        return sorted(paths, key=lambda path: path.name)
    main = [path for path in paths if path.name == "main.md"]
    return main + sorted((path for path in paths if path.name != "main.md"), key=lambda p: p.name)


def check_numbers(
    project: Project,
    namespace: dict[str, Value],
    results: Results,
    literature: Literature,
) -> Report:
    reading = reading_for(project, namespace, literature)
    classifier = reading.classifier
    report = Report()
    referenced: set[str] = set()
    totals = dict.fromkeys(
        ("files", "atoms", "placeholders", "term", "structural", "convention", "project"), 0
    )
    # Each file's bindings, with the sentence each stands in, for the checks that a
    # statistic is quoted with what it belongs to and an interval is quoted whole.
    sentenced: list[tuple[Path, str, list]] = []
    # What the project's own allowlist accounted for, and which entries did it. Reported
    # every run: `conventions:` and `terms:` are self-service on purpose, but a project that
    # exempts half its numbers should not read exactly like one that exempts none.
    by_project: dict[str, int] = {}

    # Each file is read by G2's pass over one file (`numbers_file`), which the language
    # server also runs on the text the author is typing; what is said across files is
    # gathered here.
    for read in _files_read(project):
        one = pass_over(reading, read)
        totals["files"] += 1
        for kind, count in one.counts.items():
            totals[kind] += count
        for label, count in one.by_project.items():
            by_project[label] = by_project.get(label, 0) + count
        referenced |= one.referenced
        sentenced.append(one.sentenced)
        report = report.merge(one.report)

    report = report.merge(numbers_intervals.quoted_whole(sentenced, namespace))
    report = report.merge(labelled(sentenced, namespace))
    report = report.merge(data_dates(sentenced, namespace))
    report = report.merge(dates_in_english(namespace, project.english_variant))
    report = report.merge(_paper_yaml_prose(project, classifier))
    in_settings, quoted_there = setting_bindings(project, namespace)
    report = report.merge(in_settings)
    referenced |= quoted_there
    report = report.merge(_replies(project, classifier, namespace, literature.refused))
    report = report.merge(_emitted_tables(results, classifier))
    report = report.merge(_declared_intervals(namespace))
    report = report.merge(_unread_parameters(namespace))
    report = report.merge(_prose_as_value(namespace, referenced))

    if by_project:
        listed = "; ".join(
            f"{rule} ({count})" for rule, count in sorted(by_project.items(), key=lambda i: -i[1])
        )
        share = totals["project"] / totals["atoms"] if totals["atoms"] else 0
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="project-exemption",
                severity=WARN if share >= 0.25 else INFO,
                message=say(
                    "{project} of {atoms} numbers were accepted by "
                    "this project's own `conventions:` or `terms:`, not by the shipped rules — "
                    "{listed}",
                    project=totals["project"],
                    atoms=totals["atoms"],
                    listed=listed,
                ),
                hint="that is what those settings are for, but a large share means the gate "
                "is mostly agreeing with the project about itself; worth a look in review",
            )
        )

    empty = why_no_manuscript(project) if not totals["files"] else None
    if empty is None:
        report = report.merge(_coverage(results, literature, referenced))
    else:
        # One finding that says what is wrong, in place of one for each result that the
        # manuscript nobody could read quotes nowhere.
        report = report.with_findings(
            Finding(
                gate="G0",
                code="manuscript-empty",
                message=empty,
                path=project.path("manuscript"),
                hint="put the manuscript's .md files there, or point `paths.manuscript` in "
                "paper.yaml at them; a draft in another format has to be Markdown first",
                subject="manuscript", sentence=NONE,
            )
        )
    # A pointer to a table or a figure is let through above as a cross-reference; what it
    # points at is held here: a Markdown manuscript's in `gates/pointers.py`, a LaTeX one's
    # in `gates/pointers_latex.py` (step 13).
    from manuscript_guard.gates.pointers import check_pointers

    if _is_latex(project):
        from manuscript_guard.gates.pointers_latex import check_pointers_latex

        report = report.merge(check_pointers_latex(project))
    else:
        report = report.merge(check_pointers(project, results))
    return report.with_counts(
        source_files=totals["files"],
        numeric_atoms=totals["atoms"],
        bindings=totals["placeholders"],
        atoms_term=totals["term"],
        atoms_structural=totals["structural"],
        atoms_convention=totals["convention"],
        atoms_project_exempt=totals["project"],
    )


@dataclass(frozen=True)
class _Read:
    """One manuscript file as G2 reads it, from the Markdown reader or the LaTeX one: the text
    as typed, from which a finding's line and context come; its numbers' mask; its Markdown
    view, where sentences and labels are read, and the view the rules read, both the text
    itself for Markdown; its bindings; the heading chains a number at an offset is judged
    under; whether a number is in a table typed by hand; and its listings, judged as code."""

    path: Path
    text: str
    masked: str
    view: str
    scanned: str
    placeholders: list
    malformed: list
    chains: Callable[[int], tuple]
    in_table: Callable[[object], bool]
    code: Callable[[Classifier], Report]
    #: The findings a file's front matter gives, read before the rest.
    notes: Report = _field(default_factory=Report)
    #: Whether a heading or a list item may open with typed numbering, as in Markdown.
    blocks: bool = True
    #: A hint as it is written for this file's format.
    spell: Callable[[str], str] = lambda hint: hint
    #: Where a LaTeX file sets its pages, its definitions' bodies, in which a TeX length is
    #: layout (`classify.TEX_LENGTH`; 2026-10-23).
    layout: tuple[tuple[int, int], ...] = ()

    def scan(self, classifier: Classifier) -> Scan:
        """The file's rule matches, as G2, `explain` and `bind` judge its numbers by."""
        return classifier.scan(self.scanned, blocks=self.blocks, layout=self.layout)


def _is_latex(project: Project) -> bool:
    from manuscript_guard.text.reader import LATEX, manuscript_format

    return manuscript_format(project.path("manuscript")) == LATEX


def _files_read(project: Project) -> list[_Read]:
    """Every manuscript file, as G2 reads it: a Markdown file as it always was, a LaTeX
    manuscript's through its include tree, the main text's files and then the supplement's."""
    folder = project.path("manuscript")
    if _is_latex(project):
        return [_latex_read(found) for found in latex_views.files(folder)]
    return [_markdown_read(path, read_text(path)) for path in source_files(folder)]


def _markdown_read(path: Path, text: str) -> _Read:
    headings = heading_index(text)
    notes = footnote_index(text)
    found = Report()
    # Read as prose until it is fixed, a `# Methods` in it heads a section here while pandoc
    # refuses the whole file; see `front_matter_problem`.
    problem = front_matter_problem(text)
    if problem is not None:
        found = found.with_findings(unreadable_header(path, *problem, GATE))
    # Read here and printed by nothing: the build strips the block.
    abstract = front_matter_abstract(text)
    if abstract is not None:
        found = found.with_findings(abstract_in_header(path, *abstract, GATE))
    placeholders, malformed = parse(text)
    # A reference list typed in the manuscript, under "# References" or "**References**",
    # holds the years, volumes and pages of other people's papers, not the author's claims:
    # its numbers are not read, as a LaTeX file's `thebibliography` is not (the real-paper
    # corpus: a paper converted from Word failed 169 of them, each told to bind it). Where
    # the list ends, at a table or a caption after it, numbers are read again
    # (`reference_lists`). A binding typed in it is still one.
    listed = _outside(reference_lists(text), placeholders)
    return _Read(
        path, text, _blanked(mask(text), listed, NUL), text, text, placeholders, malformed,
        chains=lambda offset: chains_at(headings, notes, offset),
        in_table=lambda atom: atom.line_text.lstrip().startswith("|"),
        code=lambda classifier: _fenced_code(path, text, classifier, headings),
        notes=found,
    )  # fmt: skip


#: A binding as Markdown writes one in a hint, `{{results.key}}`, and as LaTeX does.
_HINTED_BINDING = re.compile(r"\{\{([a-z]+\.[^{}\s]*)\}\}")


def _latex_read(found: latex_views.File) -> _Read:
    source = found.source
    tables = latex_views.Tables(source.reading.tables)
    # A reference list typed in `thebibliography` is not read, as a Markdown project's list,
    # which the build makes, is not: its years and pages are no numbers of the paper's
    # (Known gaps, 2026-10-27). A binding typed in it is still one.
    listed = _outside(source.reading.references, found.placeholders)
    masked, view, scanned = (_blanked(written, listed, fill) for written, fill in (
        (source.reading.masked, latex_views.NUL), (found.view, " "),
        (found.scanned, latex_views.NUL)))  # fmt: skip
    return _Read(
        found.path, source.text, masked, view, scanned,
        list(found.placeholders), list(found.malformed),
        # LaTeX prints a footnote where it is written, so a number is judged there alone.
        chains=lambda offset: (latex_views.chain(source, offset),),
        in_table=lambda atom: atom.start in tables,
        code=lambda classifier: _listings(found.path, source, classifier),
        blocks=False,
        spell=lambda hint: reworded(hint, partial(_HINTED_BINDING.sub, r"\\mg{\1}")),
        layout=source.reading.bodies,
    )  # fmt: skip


def _outside(
    spans: tuple[tuple[int, int], ...], placeholders
) -> list[tuple[int, int]]:
    """`spans` less each binding's: the pieces between the bindings that stand in them."""
    pieces = []
    for start, end in spans:
        at = start
        for placeholder in sorted(placeholders, key=lambda found: found.start):
            if start <= placeholder.start < end:
                pieces.append((at, placeholder.start))
                at = placeholder.end
        pieces.append((at, end))
    return [(start, end) for start, end in pieces if start < end]


def _blanked(written: str, spans: list[tuple[int, int]], fill: str) -> str:
    """`written` with `fill` for each character of `spans`, line breaks kept."""
    if not spans:
        return written
    out = list(written)
    for start, end in spans:
        for index in range(start, min(end, len(out))):
            if out[index] not in "\r\n":
                out[index] = fill
    return "".join(out)


def _listings(path: Path, source, classifier: Classifier) -> Report:
    """A LaTeX file's listings, judged as code as a fenced block is (`_fenced_code`): what an
    `lstlisting`'s `language=` names is the language, and a `verbatim` names none."""
    from manuscript_guard.gates.figure_source import judge_code_numbers

    report = Report()
    # The line breaks before each listing are counted on from the last, the listings being in
    # the order they stand (round 1 of #400: each was counted from the top, twice).
    counted, breaks = 0, 0
    for listing in source.reading.listings:
        breaks += source.text.count("\n", counted, listing.start)
        counted = listing.start
        report = report.merge(
            judge_code_numbers(
                source.text[listing.start : listing.end],
                listing.language,
                path=path,
                line_offset=breaks,
                gate=GATE,
                classifier=classifier,
                what=say("listing at line {line}", line=breaks + 1),
                section=latex_views.chain(source, listing.start),
            )
        )
    return report


def _fenced_code(path: Path, text: str, classifier: Classifier, headings=()) -> Report:
    """Numbers inside a fenced block, judged as code rather than as prose.

    A listing renders, so it cannot go unchecked — but its numbers are code. Read as prose
    they produced eleven failures on one honest `## Statistical analysis` section: a `1.96`,
    a seed, a slice index, a package version. That is friction on correct writing, which is
    how a gate comes to be switched off, and the documented escape is `conventions:` — the
    one mechanism that makes G2 vacuous.

    So the same reader G3 uses on figure scripts runs here. A number in a string literal is
    a claim, because that is text the listing prints; a loop bound, an index or an argument
    is not. A block whose language the lexer does not know is left alone and said to be
    left alone, rather than passed over in silence.
    """
    from manuscript_guard.gates.figure_source import judge_code_numbers

    report = Report()
    head = front_matter_end(text)
    for fence in fenced_blocks(text):
        line = text.count("\n", 0, fence.start) + 1
        body = text[fence.body_start : fence.body_end]

        if fence.is_raw and fence.start < head:
            # The build strips the manuscript's front matter, so a raw block there - LaTeX
            # under `header-includes`, the usual one - reaches no document, and reporting it
            # as written straight into the build was a false alarm on every such paper.
            continue
        if fence.is_raw:
            # ```{=openxml} and friends are not listings. pandoc splices the contents into
            # the output verbatim, so this reaches the reader as formatted prose — and it
            # was being reported as "a language with no lexer", whose advice was to tag the
            # fence, which would only have made it quieter.
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="raw-block",
                    message=say(
                        "a raw {info} block at line {line} is written "
                        "straight into the built document, and nothing can read it",
                        info=fence.info.strip(),
                        line=line,
                    ),
                    path=path,
                    line=line,
                    context=cut(body.strip(), 160),
                    hint="write it as Markdown so the gates can read it; a raw block is a "
                    "hole in every check this toolkit performs",
                )
            )
            continue

        report = report.merge(
            judge_code_numbers(
                body,
                fence.language,
                path=path,
                line_offset=text.count("\n", 0, fence.body_start),
                gate=GATE,
                classifier=classifier,
                what=say("fenced block at line {line}", line=line),
                # A listing inside a manuscript sits under real headings, so a `p < 0.001`
                # printed from one in the Results is a finding. A figure legend has no
                # heading chain and keeps every rule, which is why this is passed rather
                # than assumed.
                section=chain_at(headings, fence.start),
            )
        )
    return report


# Keys in paper.yaml that `build/document.py::_front_matter` writes into the YAML header
# pandoc receives. They render, so they are prose.
PAPER_PROSE = ("title", "short_title", "keywords")


def _in_a_setting(atom, key: str) -> str:
    """What to do about a number in `paper.yaml`'s `key`, which the build prints."""
    said = (
        say(
            "bind it, {binding} as in the text, or reword it: the build writes this into the "
            "document's front matter, where pandoc renders it",
            binding="{{results.<key>}}",
        )
        if key in BOUND_SETTINGS
        else say(
            "reword the keyword: the build writes this into the document's front matter, where "
            "pandoc renders it"
        )
    )
    declare = _how_to_declare(atom)
    return say("{declare}{otherwise}", declare=declare, otherwise=said) if declare else said


def _paper_yaml_prose(project: Project, classifier: Classifier) -> Report:
    """Numbers in the front matter the *build* generates, which no gate read.

    Round one closed "front matter was masked whole" for `manuscript/*.md`. But the build
    synthesises a second YAML header from `paper.yaml` — `title`, `subtitle` from
    `short_title`, and `keywords` — and G2 only ever looked at `manuscript/`. So a
    `short_title` of "A 9.99-fold excess in 41 200 reports" arrived as a Subtitle-styled
    paragraph at the top of the .docx with `check` reporting nothing at all.

    The same classifier as prose, because that is what it becomes. The title and the short
    title may bind a number instead, as the text does (`numbers_settings`; Drug_Japan D4).
    """
    report = Report()
    for key in PAPER_PROSE:
        raw = project.paper.get(key)
        if not raw:
            continue
        for value in raw if isinstance(raw, list) else [raw]:
            text = str(value)
            for atom in find_atoms(text, mask(text)):
                if classifier.classify(atom, ("Title",)).kind != UNCLASSIFIED:
                    continue
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="unclassified-number",
                        message=say(
                            "{text} in paper.yaml `{key}` is not bound to any source",
                            text=repr(atom.text),
                            key=key,
                        ),
                        path=project.root / "paper.yaml",
                        context=cut(text, 160),
                        hint=_in_a_setting(atom, key),
                        # The setting's value is its sentence (`keys`).
                        subject=statistic(atom.text), at=atom.start,
                        sentence=digest(MAIN, f"{key}: {text}"),
                    )
                )
    return report


_SENTENCE_END = re.compile(rf"[{_STOPS}](?:\s|$)")


def unreadable_header(path: Path, reason: str, line: int, gate: str) -> Finding:
    """A file that opens with a `---` block pandoc cannot read as YAML, and so refuses."""
    return Finding(
        gate=gate,
        code="front-matter-unreadable",
        message="the block at the top of this file opens like YAML front matter, and "
        "pandoc cannot read it as YAML, so it refuses to build the paper",
        path=path,
        line=line,
        context=reason,
        hint="fix the YAML, or close the header with `---` or `...` before the text "
        "starts; a line of dashes meant as a rule needs a blank line under it",
    )


def abstract_in_header(path: Path, line: int, words: str, gate: str) -> Finding:
    """An abstract in a file's front matter, which the build does not print.

    Refused rather than printed from the header: under an Abstract heading it prints, is
    counted against the journal's abstract limit, and carries the paragraph identifiers
    the Word import maps edits back with, like the rest of the text.
    """
    return Finding(
        gate=gate,
        code="front-matter-abstract",
        message=say(
            "{file} has an abstract in its front matter, which the build does not print",
            file=path.name,
        ),
        path=path,
        line=line,
        context=cut(words, 120),
        hint="move it out of the front matter and under a `# Abstract` heading, where "
        "the build prints it and the journal's abstract limit counts it",
    )


def _prose_as_value(namespace: dict[str, Value], referenced: set[str]) -> Report:
    """A binding that substitutes words rather than a number.

        em.value("conclusion", "The drug causes liver failure and should be withdrawn")

    resolves, passes every gate, and is painted green in the annotated copy — "traced to a
    results value", the strongest thing that document says — on a sentence the author typed
    into an analysis script. It also leaves the manuscript sources, which is where G6 reads
    prose, so the writing lint never sees it either. Publishing a claim through the results
    file is the one route by which text escapes everything that reads text.

    A warning rather than a refusal, and judged on whether the display carries a digit rather
    than on whether it reads like a sentence. A drug name or a cohort label is a perfectly
    good thing to keep in one place, and `label=True` already means "this is a name, not a
    measurement" — so saying so is both the way out and a declaration on the record.
    """
    report = Report()
    for ref in sorted(referenced):
        value = namespace.get(ref)
        if value is None or value.label:
            continue
        if any(character.isdigit() for character in value.display):
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="prose-as-value",
                severity=WARN,
                message=say(
                    "{{{{{ref}}}}} substitutes words rather than a number: {display}",
                    ref=ref,
                    display=repr(cut(value.display, 60)),
                ),
                path=value.source,
                hint="prose belongs in the manuscript, where the writing gate reads it and a "
                "reviewer sees it in context. If this is a name rather than a claim, emit it "
                "with label=True",
            )
        )
    return report


def _emitted_tables(results: Results, classifier: Classifier) -> Report:
    """The same rule the emitter applies, applied to what is actually on disk.

    "Tables are emitted, not written" rested entirely on a check inside the Python emitter,
    which held for exactly as long as Python was the only language that could emit a table.
    A rule enforced in one emitter is a rule an author steps around by switching language,
    and the results fragment is meant to be a cross-language contract — so the check has to
    be answerable from the fragment.

    It also turns the guarantee from trusted into verified. A fragment written by hand, or
    re-signed after an edit, or produced by an emitter nobody here has seen, is judged the
    same way as one this package wrote a second ago.
    """
    from manuscript_guard.tables import problems_in

    report = Report()
    if not results.tables:
        return report

    # Published values only. Folding every composed cell's `parts` into one set let a
    # single entry anywhere in the project whitelist its strings everywhere, including from
    # a table with no rows at all. A composed cell's parts excuse that cell alone, and
    # `tables.rebuilt` is what checks they really produced it.
    known = {value.display for value in results.values.values()}
    known.discard("")
    known |= {shown.replace(",", "") for shown in known}

    for key, table in results.tables.items():
        if table.generated:
            continue
        spec = {
            "columns": list(table.columns),
            "rows": [list(row) for row in table.rows],
            "caption": table.caption,
            "composed": list(table.composed),
        }
        for problem in problems_in(key, spec, known, classifier, results.code_lists):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code=problem.code,
                    message=say("{where}: {message}", where=problem.where,
                                message=ours(problem.message)),
                    path=table.source,
                    hint=_BINDING_HINT if problem.code == "binding-in-table" else _TABLE_HINT,
                )
            )
    return report


_TABLE_HINT = ("emit the table from the analysis rather than editing the fragment; "
               "a cell nothing published is a number with no origin")  # fmt: skip
#: A binding left in emitted text is no typed number: what it needs is said apart.
_BINDING_HINT = ("in the analysis, emit the value the binding stands for and compose the text "
                 "with it, or move the sentence into the manuscript's prose, where a binding "
                 "is resolved")  # fmt: skip


def _harvested(results: Results, source) -> bool:
    """Whether `harvest` wrote the results file at `source`, whose table no script emits."""
    return any(f.path == source and f.harvested for f in results.fragments)


def _coverage(results: Results, literature: Literature, referenced: set[str]) -> Report:
    """Direction two: declared values that nothing quotes."""
    report = Report()
    unquoted = sorted(k for k in results.quoted_keys if f"results.{k}" not in referenced)
    for key in unquoted:
        value = results.values[key]
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="unquoted-result",
                message=say(
                    "results key {key} is declared as quoted but nothing references it",
                    key=repr(key),
                ),
                path=value.source,
                hint=say(
                    "reference it as {{{{results.{key}}}}}, or mark it quoted=false in the "
                    "analysis to declare it an intermediate",
                    key=key,
                ),
            )
        )

    unplaced = sorted(k for k in results.quoted_tables if f"table.{k}" not in referenced)
    for key in unplaced:
        table = results.tables[key]
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="unplaced-table",
                message=say("table {key} is emitted but no source file places it", key=repr(key)),
                path=table.source,
                hint=say(
                    "write {{{{table.{key}}}}} where it belongs, or give its entry of "
                    "harvest.yaml `quoted: false` if it is working output"
                    if _harvested(results, table.source)
                    else "write {{{{table.{key}}}}} where it belongs, or emit it with "
                    "quoted=False if it is working output",
                    key=key,
                ),
            )
        )

    read = _read_by_analysis(results)
    unquoted_lit = sorted(k for k in literature.values if f"lit.{k}" not in referenced)
    unused = [key for key in unquoted_lit if key not in read]
    for key in (key for key in unquoted_lit if key in read):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="literature-read-by-analysis",
                severity=INFO,
                message=say(
                    "literature key {key} is quoted nowhere, and {read} reads it",
                    key=repr(key),
                    read=read[key],
                ),
                path=literature.values[key].source,
            )
        )
    for key in unused:
        value = literature.values[key]
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="unused-literature",
                severity=WARN,
                message=say("literature key {key} is never quoted", key=repr(key)),
                path=value.source,
                hint=say(
                    "remove the entry, or quote it; where the analysis reads it, read it with "
                    'em.literature("{key}") in Python or em$literature("{key}") in R, which '
                    "counts it as in use",
                    key=key,
                ),
            )
        )

    return report.with_counts(
        results_quoted=len(results.quoted_keys),
        results_uncovered=len(unquoted),
        tables_unplaced=len(unplaced),
        literature_unused=len(unused),
        literature_read_by_analysis=len(unquoted_lit) - len(unused),
    )


def _read_by_analysis(results: Results) -> dict[str, str]:
    """Each entry of the ledger an analysis read (`Emitter.literature`), with the first
    script that read it. An entry an analysis reads to check its own output is in use,
    though the text quotes it nowhere, and the warning that it is never quoted said to remove
    it, which would stop the analysis (Drug_Japan D36)."""
    read: dict[str, str] = {}
    for fragment in results.fragments:
        for record in fragment.inputs:
            entries = record.get("entries") if isinstance(record, dict) else None
            for key in entries if isinstance(entries, dict) else ():
                read.setdefault(key, fragment.generated_by)
    return read


