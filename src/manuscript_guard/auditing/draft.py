"""`--report-draft FILE` of `audit` and of `compare`: the findings and their places as the
start of a referee's or an editor's report, in Markdown or as a Word file, by the ending of
FILE, with no opinion in it.

Its first line says so (`FIRST`). Then, in this order: what was read and what was not checked;
the exact findings, those `--strict` counts; the further findings, by section; the references;
language and notation (G6 and G14, grouped by code); and the checks that ran and found nothing,
each with what it read, "read none" where it read nothing. It never says a paper has no
problems: a check that found nothing says what it read. The same report gives the same bytes:
nothing reads a clock, and the file is written once (mode "x"), never over one there.

The draft is a list of paragraphs (`Block`), and both files are written from it, so that they
say the same (`Draft`; the Word file is `draft_word`'s).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard import __version__
from manuscript_guard.auditing import report as sections
from manuscript_guard.auditing.report import Item
from manuscript_guard.auditing.summary import questions_open
from manuscript_guard.findings import INFO, lines_withheld

FIRST = (f"Draft from manuscript-guard {__version__}: findings and their places only; the "
         "judgement is yours.")  # fmt: skip
#: The sections a finding goes to the References or the Language part of the draft from.
REFERENCE_SECTIONS = frozenset({sections.REFERENCES, sections.CITED, sections.SELF_CITATION})
LANGUAGE_SECTIONS = frozenset({sections.WRITING, sections.LANGUAGE})
#: The notes "What was not checked" says, left out of the further findings; and the questions
#: the audit asks the author (`report.question`), which are the author's to answer and not a
#: referee's, and whose reason "What was not checked" says. A question asked of a number is
#: said among the further findings, in the referee's words (`Item.refereed`): left out, the
#: numbers base listed as not found vanished from the draft (round 1 of #700).
UNCHECKED_CODES = frozenset({"journal-not-checked", "abstract-not-compared",
                             "question-no-abstract", "question-no-results"})
#: The places listed for one code under Language and notation.
FIRST_PLACES = 3
#: What a draft always lists as not checked, whatever was given.
NEVER_CHECKED = (
    "The reporting checklist (CONSORT, STROBE and the rest): it needs the authors' completed "
    "checklist, which a manuscript does not hold.",
    "The models: the model checks read the analysis's model cards, which a manuscript does not "
    "hold.",
    "Citations by author and year: they are not held to the reference list, and a citation's "
    "number is held to it only in a numbered list.",
)
_KINDS = {".docx": "Word", ".md": "Markdown", ".markdown": "Markdown", ".txt": "plain text",
          ".tex": "LaTeX", ".pdf": "PDF", ".svg": "SVG figure"}  # fmt: skip

Show = Callable[[Path], str]

#: What a paragraph of the draft is: its first line, a heading and one under it, a paragraph of
#: the draft's own, a point of a list, what is said more of the point before, the words of
#: the paper that point is about, and a paragraph a model wrote, which begins with `MODEL_S`
#: (`confidential_report`).
NOTE, HEADING, UNDER, SAID, POINT, MORE, QUOTED, MODEL = (
    "note", "heading", "under", "said", "point", "more", "quoted", "model",
)  # fmt: skip
_OPENS = {NOTE: "", HEADING: "## ", UNDER: "### ", SAID: "", POINT: "- ", MORE: "  ",
          QUOTED: "  ", MODEL: ""}  # fmt: skip
#: A word and no colour alone: a colour is gone once the text is pasted into a journal's form.
MODEL_S = "[Model]"
#: The kinds that follow the paragraph before with no blank line between, in Markdown: a point
#: only where one stands before it.
_IN_A_LIST = frozenset({POINT, MORE, QUOTED})


@dataclass(frozen=True)
class Block:
    """One paragraph of the draft. `own` is whether its words are the draft's own, where what
    stands between backticks is an option's or a code's name; a finding's words may be the
    paper's, and in the Word file they are set as they stand."""

    kind: str
    text: str
    own: bool = True


class Draft(str):
    """The draft in Markdown, and the paragraphs it is written from, for the Word file: in both
    each key is withheld."""

    blocks: tuple[Block, ...]

    def __new__(cls, blocks: Sequence[Block]) -> Draft:
        made = super().__new__(cls, lines_withheld(_markdown(blocks)))
        made.blocks = tuple(replace(one, text=lines_withheld(one.text)) for one in blocks)
        return made


def _markdown(blocks: Sequence[Block]) -> str:
    lines: list[str] = []
    before = ""
    for block in blocks:
        if before and not (block.kind in _IN_A_LIST and before in _IN_A_LIST):
            lines.append("")
        words = _code(block.text) if block.kind == QUOTED else block.text
        lines.append(_OPENS[block.kind] + words)
        before = block.kind
    return "\n".join([*lines, ""])


def _points(lines: Iterable[str]) -> list[Block]:
    """The draft's own lines, each a point of a list."""
    return [Block(POINT, line) for line in lines]


#: The endings of what is written in Markdown, and of a Word file.
_TEXT = (".md", ".markdown")
_WORD = ".docx"


def refused(target: Path, given: Iterable[Path], flag: str = "--report-draft") -> str:
    """Why the draft cannot be written to `target`, or "": said of `flag`, the option that
    names it (`--letter` and `review --report` write by the same rule, in Markdown alone)."""
    word = flag == "--report-draft"
    if target.suffix.lower() not in (*_TEXT, *([_WORD] if word else [])):
        what, endings = ("Markdown or a Word file", ".md or .docx") if word else ("Markdown", ".md")
        return f"{flag} writes {what}: name a file ending {endings}, not {target.name}"
    if target.exists():
        return (f"{flag} {target}: the file is there already, and may hold your own "
                "words; name another, or move it away")  # fmt: skip
    if not target.parent.is_dir():
        return f"{flag} {target}: its folder does not exist"
    if any(target.resolve() == path.resolve() for path in given):
        return f"{flag} {target}: that is a file the command reads"
    return ""


def write(target: Path, text: str) -> None:
    """Write the draft, never over a file: `FileExistsError` where one appeared meanwhile. A
    `Draft` is written as a Word file where the name ends so, and any text as it is."""
    if isinstance(text, Draft) and target.suffix.lower() == _WORD:
        from manuscript_guard.auditing import draft_word

        made = draft_word.made(text.blocks)
        with target.open("xb") as opened:
            opened.write(made)
        return
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def _code(text: str) -> str:
    """`text` as inline code, its fence longer than any run of backticks in it."""
    text = " ".join(text.split())
    longest = current = 0
    for char in text:
        current = current + 1 if char == "`" else 0
        longest = max(longest, current)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _place(item: Item, show: Show) -> str:
    if item.path is None:
        return ""
    # The report's own `_Show` gives a PDF's line as its page and line, and a .docx's as its
    # heading and paragraph: by the item's own placer where its line is of the text pandoc
    # converts the .docx to, G4's, G6's and G14's (review of #616).
    within = getattr(show, "within", None)
    if within is not None and item.placer is not None:
        show = within(item.path, item.placer)
    at = getattr(show, "at", None)
    where = (at(item.path, item.line) if at else f"line {item.line}") if item.line else ""
    return f"{show(item.path)}" + (f" {where}" if where else "")


def _bullet(item: Item, show: Show, mark: str = "") -> list[Block]:
    place = _place(item, show)
    tag = f"[{mark}] " if mark else ""
    note = " (a note)" if item.severity == INFO else ""
    said = [Block(POINT, f"{place + ': ' if place else ''}{tag}{item.message}{note}", own=False)]
    if item.context:
        said.append(Block(QUOTED, " ".join(item.context.split()), own=False))
    return said


def _by_section(found: list[tuple[Item, str]], show: Show) -> list[Block]:
    """Warnings first, then notes, under a heading for each section in its order."""
    order: list[str] = []
    for item, _mark in found:
        if item.section not in order:
            order.append(item.section)
    said: list[Block] = []
    for section in order:
        mine = [(i, m) for i, m in found if i.section == section]
        mine = ([(i, m) for i, m in mine if i.severity != INFO]
                + [(i, m) for i, m in mine if i.severity == INFO])  # fmt: skip
        said.append(Block(UNDER, section))
        for item, mark in mine:
            said += _bullet(item, show, mark)
    return said


def _language(found: list[Item], show: Show) -> list[Block]:
    """G6 and G14 grouped by code: how many, and the first places."""
    groups: dict[tuple[str, str, str], list[Item]] = {}
    for item in found:
        groups.setdefault((item.gate, item.code, item.severity), []).append(item)
    said: list[Block] = []
    for (gate, code, severity), mine in groups.items():
        places = [p for p in (_place(item, show) for item in mine[:FIRST_PLACES]) if p]
        more = f", and {len(mine) - FIRST_PLACES} more" if len(mine) > FIRST_PLACES else ""
        said += _points([f"`{code}` ({gate}, {severity.lower()}): {len(mine)}"
                         + (f", at {'; '.join(places)}{more}" if places else "")])  # fmt: skip
        said.append(Block(MORE, f"e.g. {mine[0].message}", own=False))
    return said or _points(["G6 and G14 reported nothing in what they read."])


def _ran(checks: list[tuple[str, str, int]]) -> list[Block]:
    """Each check that ran and reported nothing, with what it read."""
    lines = []
    for name, said, found in checks:
        if found:
            continue
        lines.append(f"{name}: {said}, and it reported nothing." if said
                     else f"{name}: read none.")  # fmt: skip
    return _points(lines or ["Each check that ran reported something: see the findings above."])


def _compose(read: list[Block], unchecked: list[str], exact: list[tuple[Item, str]],
             further: list[tuple[Item, str]], references: list[Block], language: list[Block],
             nothing: list[Block], show: Show) -> Draft:  # fmt: skip
    counted = [block for item, mark in exact for block in _bullet(item, show, mark)]
    return Draft([
        Block(NOTE, FIRST),
        Block(HEADING, "What was read"), *read,
        Block(UNDER, "What was not checked"), *_points(unchecked),
        Block(HEADING, "Exact findings"),
        Block(SAID, "Those `--strict` counts: exact arithmetic, an unreadable input, and the like "
                    "(docs/refereeing.md)."),
        *(counted or _points(["None of what was read gave a finding `--strict` counts."])),
        Block(HEADING, "Further findings"),
        Block(SAID, "Warnings, then notes, by section; none counted by `--strict`."),
        *(_by_section(further, show) if further else _points(["None."])),
        Block(HEADING, "References"), *references,
        Block(HEADING, "Language and notation"), *language,
        Block(HEADING, "Checks that ran and found nothing"), *nothing,
    ])  # fmt: skip


# ----------------------------------------------------------------------------------- audit


def _read_of_audit(report, flags: list[str], show: Show) -> list[Block]:
    counts = report.read
    lines = [f"{show(path)} ({_KINDS.get(path.suffix.lower(), path.suffix or 'a file')})"
             for path in report.papers]  # fmt: skip
    entries = sum(len(census.entries) for census in report.references)
    lines.append(f"{_n(counts.get('headings', 0), 'heading')}, "
                 f"{_n(counts.get('tables', 0), 'table')} and "
                 f"{_n(entries, 'reference entry', 'reference entries')} read; "
                 f"{_n(report.examined, 'number')}")  # fmt: skip
    if report.package is not None:
        from manuscript_guard.auditing.package import WORDING, summary

        lines.append(f"the package {show(report.package.given)}: {summary(report.package)}. "
                     f"{WORDING}")  # fmt: skip
    return _points([*lines, _given(flags)])


def _given(flags: list[str]) -> str:
    return "options given: " + (", ".join(f"`{flag}`" for flag in flags) or "none")


def _unchecked_of_audit(report) -> list[str]:
    found = list(NEVER_CHECKED)
    if not report.compared:
        found.append("The results: no number was compared with the analysis's outputs "
                     "(`--against` or `--package` names them).")  # fmt: skip
    else:
        found.append("The results ledger: each number is only looked for among the outputs "
                     "given, not bound to the place the analysis put it.")  # fmt: skip
    # A PDF paper is in `report.pdfs` and is no figure; a PDF given with --figures is not in it.
    figures = [path for path in report.papers
               if path.suffix.lower() in (".svg", ".pdf") and path not in report.pdfs]
    if not figures:
        found.append("Figures: none was given (`--figures`), so no figure's numbers were read"
                     + (" as a figure's; the labels a figure in the PDF paper draws as text "
                        "were read as the paper's text" if report.pdfs else "") + ".")  # fmt: skip
    if report.pdfs:
        found.append("A PDF's tables and lists: pdftotext gives their lines, not their cells or "
                     "items, so no total, share, n or flow in them was checked; their numbers "
                     "were read as the text's.")  # fmt: skip
    if report.abstract is not None and not report.abstract.compared:
        from manuscript_guard.auditing.abstract import TOLD

        # Who gave the answer the draft does not say: the manuscript's authors said nothing
        # to the audit a referee ran (round 1 of #697).
        why = TOLD.get(report.abstract.why_not, report.abstract.why_not)
        found.append(f"The Abstract against Results: not compared, {why}.")
    titles = getattr(report, "titles", None) or []
    if report.lookups is None and getattr(report, "unreached", ""):
        # --lookup given, and nothing reached: not "(`--lookup`)", as though it had not been.
        found.append(f"The registries: nothing was looked up: {report.unreached}.")
    elif report.lookups is None:
        found.append("The registries: the references were not looked up (`--lookup`).")
    elif not report.lookups and not any(one.asked for one in titles):
        found.append("The registries: not asked, since " + (
            "no reference list was read." if all(census.note for census in report.references)
            else "no reference gives a DOI or a PMID, nor an article's or a book's title to "
            "look up."))  # fmt: skip
    elif not any(one.came for one in [*report.lookups, *titles]):
        # Round 2 of #487: a dry run asked nothing, and was said to have asked.
        found.append("The registries: not looked up (dry run); what would be asked is listed "
                     "under References.")  # fmt: skip
    elif not report.lookups:
        # Sent to Crossref by title, and nothing taken: said as the section says each, by why
        # (round 1 of #650: not passed over; round 2: an unanswered search, or one that found
        # two works, is no work "not found").
        from manuscript_guard.auditing import by_title

        sent = [one for one in titles if one.came]
        reasons = [by_title.reason(one, True) for one in sent]
        said = "; ".join(f"{why}: {reasons.count(why)}" for why in by_title.REASONS
                         if reasons.count(why))  # fmt: skip
        found.append(f"The registries: no reference gives a DOI or a PMID, and of the "
                     f"{_n(len(sent), 'title')} sent to Crossref{_and_openalex(sent)} none was "
                     f"taken ({said}); each is listed under References.")  # fmt: skip
    found += [f"The journal's rules read from a project: {what}." for what in
              getattr(report.journal, "skipped", [])]  # fmt: skip
    if report.package is not None:
        found.append("The package's analysis: nothing in it was run; `verify` re-runs it, in a "
                     "container or a virtual machine.")  # fmt: skip
    return found


def _references_of_audit(report, items: list[Item], show: Show) -> list[Block]:
    lines = []
    for census in report.references:
        if census.note:
            lines.append(f"{show(census.path)}: {census.note}")
        else:
            lines.append(f"{show(census.path)}: {len(census.entries)} entries, {census.dois} "
                         f"with a DOI, {census.pmids} with a PMID; {census.style}")  # fmt: skip
    # What was asked is the report's to list; what a dry run would ask is listed, once.
    shown = [item for item in items if item.section in REFERENCE_SECTIONS
             and item.code != "looked-up"]  # fmt: skip
    said = [*_points(lines), *(block for item in shown for block in _bullet(item, show))]
    return said or _points(["No reference list was read."])


def _read(count: int, one: str, many: str | None = None, more: str = "read") -> str:
    """"3 tables read", or "" where none was, which the draft says as "read none"."""
    return f"{_n(count, one, many)} {more}" if count else ""


def _checks_of_audit(report, items: list[Item]) -> list[tuple[str, str, int]]:
    read, abstract = report.read, report.abstract
    tables = read.get("tables", 0)
    checks: list[tuple[str, str, int]] = []
    if report.compared:
        compared = (len(report.matched) + len(report.rounded) + len(report.as_percentage)
                    + len(report.unmatched) + len(report.reference_like) + len(report.names))
        among = _n(len(report.backing_files), "output")
        checks.append(("Numbers against the outputs",
                       _read(compared, "number", more=f"looked for among {among}"),
                       compared - len(report.matched)))  # fmt: skip
    beside = read.get("tests", 0) + read.get("intervals", 0) + read.get("shares", 0)
    checks += [
        ("Tests, intervals and n (%) against the numbers beside them",
         f"{_n(read.get('tests', 0), 'test')}, {_n(read.get('intervals', 0), 'interval')} and "
         f"{read.get('shares', 0)} n (%) read" if beside else "",
         # A check that asked something reported something (decision 31).
         len(report.disagreements) + len(getattr(report, "arithmetic_asked", []))),
        ("Table totals and categories against their n", _read(tables, "table"),
         len(report.sums_off) + len(report.over_n) + len(report.over_n_rounding)),
        ("Counts held back that a total gives away", _read(tables, "table"),
         len(report.recovered) + len(report.recovered_by_n)),
        ("Flows printed as lists", _read(report.flows_read, "flow"),
         len(report.flows_broken) + len(report.flow_notes)),
    ]  # fmt: skip
    if abstract is not None and abstract.compared:
        checks.append(("Abstract against Results",
                       _read(abstract.numbers, "number", more="of the Abstract read"),
                       len(abstract.conflicts) + len(abstract.not_found)
                       + len(abstract.rounded) + questions_open(abstract)))  # fmt: skip
    from manuscript_guard.auditing.summary import counted

    for run in report.gates:
        if not run.note:
            # The findings counted as the summary counts them, and G14's question on the
            # short forms never defined, which the draft lists under Language and notation,
            # as one: a check that asked something reported something (decision 30).
            checks += [(f"{name} on {run.paper.name}", "its words read",
                        counted(found) + sum(1 for one in found if one.question))
                       for name, found in (("Writing (G6)", run.writing),
                                           ("Language (G14)", run.language))]  # fmt: skip
    entries = sum(len(census.entries) for census in report.references)
    checks.append(("The reference list (G7)", _read(entries, "entry", "entries"),
                   sum(len(census.problems) for census in report.references)))  # fmt: skip
    if report.lookups and any(one.came for one in report.lookups):
        kept = sum(one.came == "kept" for one in report.lookups)
        said = _read(len(report.lookups), "entry", "entries", "asked about" if not kept
                     else f"looked up, {kept} answered from the records kept")  # fmt: skip
        checks.append(("The registries (--lookup)", said,
                       sum(len(one.problems) for one in report.lookups)))  # fmt: skip
    # A title Crossref did not answer for was not looked up (round 2 of #650); the note on it
    # says so.
    searched = [one for one in getattr(report, "titles", None) or []
                if one.came and not one.unanswered]  # fmt: skip
    if searched:
        # The titles looked up in Crossref, and those to check by hand among them (round 1
        # of #650: with none found the draft said nothing of the searches).
        from manuscript_guard.auditing import by_title

        kept = sum(one.came == "kept" for one in searched)
        more = " and OpenAlex" if _and_openalex(searched) else ""
        said = _read(len(searched), "title", more="looked up in Crossref"
                     + _and_openalex(searched) + (
            f", {kept} answered from the records kept" if kept else ""))  # fmt: skip
        checks.append((f"Titles in Crossref{more} (--lookup)", said, sum(
            1 for one in searched if by_title.outcome(one, True) == by_title.TO_CHECK)))
    checks += _reader_checks(report, items)
    return checks


def _and_openalex(titles: list) -> str:
    """How many of the titles were sent to OpenAlex too, or ""."""
    from manuscript_guard.auditing.by_title import SPENT

    count = sum(one.openalex not in ("", SPENT) for one in titles)
    return f" ({count} to OpenAlex too)" if count else ""


def _reader_checks(report, items: list[Item]) -> list[tuple[str, str, int]]:
    checks: list[tuple[str, str, int]] = []
    run = report.journal
    if run is not None and not run.note:
        checks.append(("The journal's profile (G4)", f"{run.paper.name} held to it",
                       len(run.findings)))  # fmt: skip
    if run is not None and run.looked:
        checks.append(("Authors named where the review is blind", "each document given read",
                       len(run.named)))  # fmt: skip
    if report.causal is not None:
        causal = report.causal
        checks.append(("Causal words (--design)", f"{_n(causal.read, 'sentence')} read"
                       if causal.read else "", len(causal.found)))  # fmt: skip
    if report.baseline is not None:
        baseline = report.baseline
        checks.append(("Baseline tables with P values (--design)",
                       f"{_n(baseline.tables, 'table')} read" if baseline.tables else "",
                       len(baseline.found)))  # fmt: skip
    if report.package is not None:
        checks += _package_checks(report.package)
    return checks


def _package_checks(package) -> list[tuple[str, str, int]]:
    on_files = [i for i in package.found if i.code in (
        "package-manifest-invalid", "package-file-missing", "package-file-changed",
        "package-file-unlisted", "package-sums-differ", "package-sums-missing")]  # fmt: skip
    # A receipt or a VERIFICATION.json quoted in a note is not a finding.
    on_results = [i for i in package.found if i.code.startswith("package-result")
                  or i.code == "package-script-missing"
                  or (i.code.startswith(("package-receipt", "package-verification"))
                      and i.severity != INFO)]  # fmt: skip
    return [
        ("Package files against MANIFEST.yaml and SHA256SUMS", _read(package.files, "file"),
         len(on_files)),
        ("Package results against their scripts and receipts",
         _read(package.results, "results file"), len(on_results)),
    ]  # fmt: skip


def for_package(package, flags: list[str], show: Show) -> Draft:
    """The draft of `audit --package` with no paper: the package alone."""
    from manuscript_guard.auditing.package import WORDING, summary

    read = _points([f"the package {show(package.given)}: {summary(package)}. {WORDING}",
                    _given(flags)])  # fmt: skip
    unchecked = ["No manuscript was read: name one before `--package` to have its numbers "
                 "looked for among the package's results.",
                 "The package's analysis: nothing in it was run; `verify` re-runs it, in a "
                 "container or a virtual machine."]  # fmt: skip
    exact = [(item, "") for item in package.found if item.counted]
    further = [(item, "") for item in package.found if not item.counted]
    none = _points(["No manuscript was read."])
    return _compose(read, unchecked, exact, further, none, none,
                    _ran(_package_checks(package)), show)  # fmt: skip


def for_audit(report, flags: list[str], show: Show) -> Draft:
    """The draft of an audit's report (`auditing.report.items`), each question asked of a
    number said as a referee is told it (`Item.refereed`)."""
    items = [replace(item, message=item.refereed) if item.refereed else item
             for item in sections.items(report)]  # fmt: skip
    exact = [(item, "") for item in items if item.counted]
    unchecked = _unchecked_of_audit(report)
    further = [(item, "") for item in items if not item.counted
               and item.section not in REFERENCE_SECTIONS | LANGUAGE_SECTIONS
               and item.code not in UNCHECKED_CODES]  # fmt: skip
    language = _language([item for item in items if item.section in LANGUAGE_SECTIONS], show)
    return _compose(_read_of_audit(report, flags, show), unchecked, exact, further,
                    _references_of_audit(report, items, show), language,
                    _ran(_checks_of_audit(report, items)), show)  # fmt: skip


# --------------------------------------------------------------------------------- compare


def for_compare(found, flags: list[str], show: Show) -> Draft:
    """The draft of a comparison (`comparing.report.Comparison`)."""
    from manuscript_guard.comparing import differences
    from manuscript_guard.comparing.commands import left_out_said
    from manuscript_guard.comparing.differences import _pdf_of
    from manuscript_guard.comparing.report import AUDITED, VERSIONS

    read = []
    for name, version in (("v1", found.old), ("v2", found.new)):
        read.append(f"{name}: {show(version.path)} ({version.kind}), "
                    f"{_n(sum(1 for h in version.sections if h.level), 'section')}, "
                    f"{_n(len(version.tables), 'table')}, "
                    f"{_n(len(version.figures), 'figure')}")  # fmt: skip
    read += [f"{what}: {show(path)}" for what, path in (("the response letter", found.letter),
             ("your comments", found.comments)) if path is not None]  # fmt: skip
    read.append(_given(flags))
    unchecked = [*NEVER_CHECKED,
                 "The results: no number was compared with the analysis's outputs.",
                 "The figures' pictures: a figure is compared by its caption only.",
                 "Whether a change answers a comment: that is yours to read."]  # fmt: skip
    pdf = _pdf_of(found.old, found.new)
    if pdf is not None:
        unchecked.append(f"The tables and the figures: not compared, since "
                         f"{'v2' if pdf is found.new else 'v1'} is a PDF, which holds no table "
                         "or figure as one.")  # fmt: skip
    unchecked += [f"{name}: {left_out_said(version.left_out, version.commands)}."
                  for name, version in (("v1", found.old), ("v2", found.new))
                  if version.left_out]  # fmt: skip
    exact = list(found.exact)
    exact_ids = {id(item) for item, _mark in exact}
    same = {f"{part}-same" for part in ("section", "table", "figure")}
    rest = [(item, mark) for item, mark in found.items if item.section != VERSIONS
            and item.code not in same and id(item) not in exact_ids]  # fmt: skip
    further = [(item, mark) for item, mark in rest
               if not (item.section == AUDITED and item.gate in ("G6", "G14", "G7"))]
    language = _language([item for item, _m in rest if item.section == AUDITED
                          and item.gate in ("G6", "G14")], show)  # fmt: skip
    references = [block for item, mark in rest if item.section == AUDITED and item.gate == "G7"
                  for block in _bullet(item, show, mark)] or _points(
        ["v2's audit reported nothing of its reference list."])
    counted = {section: sum(1 for item, _m in rest if item.section == section)
               for section in (differences.SECTIONS, differences.TABLES, differences.FIGURES,
                               differences.COMMANDS, differences.NUMBERS, differences.CLAIMS,
                               AUDITED)}  # fmt: skip
    # v2's counted findings are in the exact findings, and found by its audit all the same
    # (round 1 of #487: "v2 audited" was said to report nothing beside them).
    counted[AUDITED] += len(exact)
    old, new = found.old, found.new

    def both(of: Callable) -> str:
        n1, n2 = of(old), of(new)
        return f"{n1} in v1 and {n2} in v2 read" if n1 or n2 else ""

    checks = [
        ("Sections", both(lambda v: sum(1 for h in v.sections if h.level)),
         counted[differences.SECTIONS]),
        ("Tables, cell by cell", both(lambda v: len(v.tables)), counted[differences.TABLES]),
        ("Figures, by their captions", both(lambda v: len(v.figures)),
         counted[differences.FIGURES]),
        *([("Commands of the authors' own", both(lambda v: len(v.commands.definitions)),
            counted[differences.COMMANDS])] if old.commands or new.commands else []),
        ("Numbers, citations and bindings of the prose", "the prose of both versions read",
         counted[differences.NUMBERS]),
        ("Claims made stronger, weaker or turned round", "the changed sentences read",
         counted[differences.CLAIMS]),
        ("v2 audited", "v2 read as `audit` reads a paper", counted[AUDITED]),
    ]  # fmt: skip
    if pdf is not None:  # the tables and the figures were not compared at all
        checks = [check for check in checks if check[0] not in (
            "Tables, cell by cell", "Figures, by their captions")]  # fmt: skip
    return _compose(_points(read), unchecked, exact, further, references, language,
                    _ran(checks), show)  # fmt: skip


__all__ = ["FIRST", "Block", "Draft", "for_audit", "for_compare", "for_package", "refused",
           "write"]  # fmt: skip
