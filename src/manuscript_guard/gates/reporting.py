"""G5 — the reporting checklist is complete, and completed honestly.

Journals ask for a completed STROBE or CONSORT checklist at submission, and it is usually
filled in the night before by working backwards from the manuscript. That is the wrong way
round: the checklist is meant to surface what is missing while there is still time to add
it.

Producing it as a build artefact reverses that. Every item must say either where it is
addressed or why it does not apply, and "n/a" is not a reason. Where an item points at a
section, the section has to exist, and the item quotes the sentence there that addresses it
(`checklist_quotes.py`): a heading alone is satisfied by any manuscript. An item addressed in
the title points at "Title", and its quote is held to the title the document prints: a
Markdown manuscript's from `paper.yaml`, a LaTeX one's `\\title{}`.

The item lists themselves are retrieved from each guideline's own site and stored with
their source. None is written from memory: a checklist whose items are approximately right
is worse than none, because it produces confident coverage of the wrong things.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from manuscript_guard.contracts import ContractError
from manuscript_guard.contracts._schema import read_structured, read_text, validate
from manuscript_guard.contracts.project import PAPER_FILE, Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report, cut, first_words
from manuscript_guard.gates.numbers import source_files
from manuscript_guard.other_computers import other_computer
from manuscript_guard.paths import SHIPPED_CHECKLISTS, recipes
from manuscript_guard.said import anded, in_turn, ored, say
from manuscript_guard.text.masking import mask
from manuscript_guard.text.reader import LATEX, manuscript_format
from manuscript_guard.text.sections import headings

GATE = "G5"
CHECKLIST_DIR = SHIPPED_CHECKLISTS
COMPLETION_DIR = "reporting"

#: What an item of a checklist comes to. Answered: the sentence it quotes stands where it says.
#: Excluded: it says why it does not apply. Unanswered: neither. No reason: "n/a" and its like.
#: Unquoted: it names a heading and quotes nothing there, or too little to show anything.
#: Misplaced: what it quotes is not where it says, or G5 cannot tell.
ANSWERED, EXCLUDED, UNANSWERED = "answered", "excluded", "unanswered"
NO_REASON, UNQUOTED, MISPLACED = "no-reason", "unquoted", "misplaced"
#: What a checklist comes to: no list of its items here; a file of it that cannot be read; no
#: answer yet; an item with no answer or none that is a reason; or none such, which is what
#: `check` counts as complete, whatever G5 says of a quote.
NOT_RETRIEVED, UNREADABLE, NOT_STARTED = "not-retrieved", "unreadable", "not-started"
OPEN, COMPLETE = "open", "complete"

_NON_REASONS = {"n/a", "na", "-", "none", "no", "not applicable", "n.a.", "nil"}


def checklist_path(project: Project, name: str) -> Path | None:
    """The guideline's checklist, the project's before the shipped one. One named on another
    computer is not looked for: None, which G5 says why of."""
    if other_computer(str(name), project.root):
        return None
    local = project.root / "profiles" / "reporting" / f"{name}.yaml"
    if local.exists():
        return local
    shipped = CHECKLIST_DIR / f"{name}.yaml"
    return shipped if shipped.exists() else None


def available_checklists(project: Project) -> list[str]:
    found = set()
    for directory in (project.root / "profiles" / "reporting", CHECKLIST_DIR):
        if directory.exists():
            found.update(p.stem for p in directory.glob("*.yaml"))
    return sorted(found)


def recipe_names(project: Project) -> list[str]:
    """The guidelines a recipe exists for: those the package ships and any the project wrote."""
    return sorted(recipes(project.root))


def retrieval_advice(project: Project, name: str) -> str:
    """How to get a checklist that has not been retrieved.

    `fetch` and `transcribe` work from a recipe, so naming them for a guideline that has none
    sent the author to a command that answers "no recipe for ...".
    """
    known = recipe_names(project)
    if name in known:
        return say(
            "`manuscript-guard fetch {name}` then `manuscript-guard transcribe {name}` "
            "retrieve it from the guideline's own site and build it from that copy, and the "
            "reporting-checklist skill walks through it",
            name=name,
        )
    return say(
        "there is no recipe for {name} (recipes: {recipes}), "
        "so `fetch` and `transcribe` cannot retrieve it; the reporting-checklist skill "
        "explains how to write one",
        name=name,
        recipes=known or say("none"),
    )


def recipe_says(project: Project, name: str) -> dict:
    """What the guideline's recipe says of its document (`meta`). Nothing where there is none."""
    path = recipes(project.root).get(name)
    if path is None:
        return {}
    try:
        document = read_structured(path)
    except ContractError:  # an unreadable recipe is `transcribe`'s to report
        return {}
    meta = document.get("meta") if isinstance(document, dict) else None
    return meta if isinstance(meta, dict) else {}


def superseded_by(project: Project, name: str) -> str | None:
    """The guideline that replaced this one, as its recipe records from its authors' word."""
    replaced = recipe_says(project, name).get("superseded_by")
    return str(replaced) if replaced else None


def _superseded(project: Project, wanted: list) -> Report:
    findings = []
    for name in wanted:
        replaced = superseded_by(project, str(name))
        if replaced:
            findings.append(
                Finding(
                    gate=GATE,
                    code="guideline-superseded",
                    severity=WARN,
                    message=say(
                        "{name} has been replaced by {replaced}, its authors say",
                        name=name,
                        replaced=replaced,
                    ),
                    path=project.root / PAPER_FILE,
                    hint=say(
                        "name {replaced} in reporting_guideline unless the journal asks "
                        "for {name}: `manuscript-guard fetch {replaced}` and `transcribe` "
                        "retrieve it",
                        replaced=replaced,
                        name=name,
                    ),
                )
            )
    return Report(tuple(findings))


def completion_path(project: Project, name: str) -> Path:
    return project.root / COMPLETION_DIR / f"{name}.yaml"


#: Reporting guidelines a manuscript might claim adherence to in prose. Named rather than
#: pattern-matched, for the same reason the classifier's rules are: a shape would catch
#: every capitalised acronym in the paper.
CLAIMABLE = (
    "STROBE", "RECORD-PE", "RECORD", "CONSORT", "SPIRIT", "PRISMA", "TRIPOD", "ARRIVE",
    "READUS-PV", "READUS", "MOOSE", "SQUIRE", "STARD", "COREQ", "SRQR", "CHEERS", "ENTREQ",
    # A case report and a case series have recipes, CARE-2013 and PROCESS-2023, and are
    # said to follow them (round 1 of #851). Both are words too, read in capitals only,
    # and names of other things, read as a guideline only as `_AS_GUIDELINE` says.
    "CARE", "PROCESS",
)
#: The names of `CLAIMABLE` that are also a macro's, a scale's, a cohort's or a trial's
#: ("the PROCESS macro", "the CARE Measure", "the CARE trial"): read as a guideline only
#: where a year follows it, "PROCESS 2023", "CARE-2013", or a word that makes it one,
#: "the CARE guidelines" (round 2 of #851). The word may be in capitals, "the CARE
#: Guidelines", and come after a hyphen, "CARE-guidelines", after words of a case report
#: or a series, "the CARE case report guidelines", after other names, "the CARE and
#: STROBE statements", or after a parenthesis, "the CARE (CAse REport) guidelines"; the
#: name may be emphasised, "the **CARE** guidelines" (round 3). A year in a parenthesis
#: alone is not the guideline's, "with PROCESS (2022) for SPSS" cites Hayes's macro, and
#: "reporting" alone is a verb, "PROCESS reporting 5000 samples" (round 3). Round 1 of
#: #858: each name may have "the" before it and a parenthesis or a citation after it, "the
#: CARE (2013) and the STROBE [@strobe] statements", and a hyphen may be Word's or an en
#: dash, "CARE–2013"; but a clause after a comma is no list, "Hayes's PROCESS, and STROBE
#: guidelines were followed", nor are a trial's criteria or a cohort's year the guideline's,
#: "enrolled according to the CARE criteria", "the CARE 2019 cohort". Round 2 of #858:
#: names join in chains, "the CARE and STROBE and PRISMA guidelines", and a name joined has
#: "the" before it only if the first has, and a parenthesis after it whenever the first
#: has one, so that Hayes's macro cited, "with PROCESS (Hayes, 2022) and STROBE guidelines
#: were followed", or a clause, "used PROCESS and the STROBE checklist was followed", is not
#: read as a list.
QUALIFIED = ("CARE", "PROCESS")
#: The words that make one of `QUALIFIED` the guideline's name, in any case.
_GUIDELINE_WORD = r"(?i:guidelines?|guidance|statements?|checklists?)\b"
#: The words of a case report or a series that may stand between the name and the word.
_BETWEEN = r"(?i:case|cases|clinical|surgical|reports?|reporting|series)\b"
#: A hyphen as a paper types it: U+2010, Word's non-breaking U+2011, an en dash, and last
#: the hyphen itself, which ends the class it goes into.
_DASHES = chr(0x2010) + chr(0x2011) + chr(0x2013) + "-"
#: A space or a hyphen between two words, with the stars of Markdown's emphasis round it.
#: Each part below opens with the stars that close an emphasis, and none but this one,
#: which a word follows, ends with stars, so that no two runs of stars stand side by side
#: for the engine to share out.
_GAP = rf"\**[\s{_DASHES}]+\**"
#: A parenthesis or a citation after a name: "CARE (CAse REport)", "CARE [@gagnier2013]".
_PARENTHESIS = r"(?:\**\s*(?:\([^()]*\)|\[[^\[\]]*\]))"
#: What joins the name to another, "CARE and STROBE", "CARE/STROBE": not a comma.
_JOIN = r"(?:(?:and|or)\b|&|/)"
#: A year right after the name, unless a study follows it, "the CARE 2019 cohort".
_NOT_A_STUDY = (r"(?!\**\s+(?i:cohorts?|trials?|study|studies|groups?|registry|registries|"
                r"participants|patients)\b)")  # fmt: skip
_YEAR = rf"\**[\s{_DASHES}](?:19|20)\d\d\b{_NOT_A_STUDY}"
#: What ends the lookahead: a year, or the guideline's word after words between if any.
_ENDING = rf"(?:{_YEAR}|(?:{_GAP}{_BETWEEN})*{_GAP}{_GUIDELINE_WORD})"


def _joined(other: str) -> str:
    """The others a name is joined to, each `other`: a chain, "CARE and STROBE and PRISMA",
    "CARE/STROBE", or a list, "CARE, STROBE, and PRISMA", whose comma never comes first
    before "and" or "or" (round 1 of #858)."""
    return (rf"(?:(?:\**\s*{_JOIN}\s*{other})+"
            rf"|(?:\**\s*,\s*{other})+\**\s*,?\s*{_JOIN}\s*{other})")  # fmt: skip


def _as_guideline(the: bool) -> str:
    """What must follow one of `QUALIFIED`, as a lookahead, with "the" before the name if
    `the`. A name joined to it has "the" before it only if `the`, and a parenthesis after
    it if any when the first has none, but always when the first has one (round 2 of
    #858)."""
    name = (r"(?:the\s+)?" if the else "") + r"\**[A-Z][A-Z0-9+-]+"
    plain = _joined(rf"(?:{name}{_PARENTHESIS}?)")
    cited = _joined(rf"(?:{name}{_PARENTHESIS})")
    return rf"(?=(?:{plain}?|{_PARENTHESIS}{cited}?){_ENDING})"


#: The lookahead after a name with no "the" before it, and after one with.
_AS_GUIDELINE = _as_guideline(the=False)
_AFTER_THE = _as_guideline(the=True)
#: "the" before the name, the stars of an emphasis between if any.
_THE_BEFORE = r"(?:(?<=\b[Tt]he[ \n])|(?<=\b[Tt]he[ \n]\*)|(?<=\b[Tt]he[ \n]\*\*))"

#: Words that turn a mention of a guideline into a claim of having followed it.
_CLAIMING = re.compile(
    r"(?i)\b(?:follow\w*|adher\w*|accord\w*|conform\w*|complian\w*|compliant|prepared|"
    r"reported|written|guided|checklist|statement)\b"
)

#: Case-sensitive, because several of these acronyms are ordinary English words. Matched
#: case-insensitively, "According to the medical record" claimed adherence to RECORD and
#: "patients who arrive at the emergency department" claimed ARRIVE — so the gate warned
#: about a guideline on the Methods section of essentially every observational paper, which
#: teaches an author to stop reading its output. Guideline names are published in capitals
#: and written that way; requiring the published casing costs nothing and removes the family.
def _named(as_guideline: str, after_the: str) -> re.Pattern[str]:
    """`CLAIMABLE`, longest first, each of `QUALIFIED` read only where `after_the` follows
    it, after "the", or `as_guideline`."""

    def one(name: str) -> str:
        if name not in QUALIFIED:
            return name
        return rf"(?:{_THE_BEFORE}{name}{after_the}|{name}{as_guideline})"

    names = sorted(CLAIMABLE, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(one(name) for name in names) + r")\b")


_NAMED = _named(_AS_GUIDELINE, _AFTER_THE)

#: Sentence-ish. A claim and the guidelines it names sit in one sentence, and "followed
#: STROBE and RECORD-PE" names two - a single regex spanning verb to name caught only the
#: first, because the match consumed the text the second one needed. A sentence runs over a
#: single line break, as a hard-wrapped source writes one, and stops at a blank line and
#: before a line that opens a Markdown heading or a table's row (Known gaps, 2026-10-27: a
#: claim whose verb and name stood on two lines was not read), and before one that opens a
#: list's item, `- `, `* `, `+ `, `1. ` or `1) `: run into one, "reported" in one item and
#: STROBE in the next were a claim (round 1 of #452).
_SENTENCE = re.compile(
    r"(?:[^.!?\n]|\n(?![ \t]*(?:\n|$|[#|]|[-*+](?:[ \t]|$)|\d{1,9}[.)](?:[ \t]|$))))+"
    r"(?:[.!?]|\n|$)"
)


def _claimed_in_prose(project: Project, declared: set[str]) -> Report:
    """A guideline the manuscript says it followed must be one the project completed.

    The worked example said "Analyses followed STROBE and RECORD-PE" while declaring a
    different profile entirely — and RECORD-PE was the wrong guideline for its design. No
    gate reconciled the sentence with the checklist, so a reader who went looking for the
    RECORD-PE items would find none. An adherence claim nothing checks is exactly the
    untraceable assertion this toolkit exists to remove, and it is a claim about the paper's
    own conduct, which makes it worse than an unbound number.
    """
    report = Report()
    named = _claims(_prose_texts(project))

    for name, path in sorted(named.items()):
        if any(name == entry or name in entry or entry in name for entry in declared):
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="guideline-claimed-not-declared",
                severity=WARN,
                message=say(
                    "the manuscript says it followed {name}, which is not in "
                    "`reporting_guideline:`",
                    name=name,
                ),
                path=path,
                hint=say(
                    "declare {name} and complete its checklist, or drop the sentence; a "
                    "reader will look for those items",
                    name=name,
                ),
            )
        )
    return report


def _for_design(project: Project, declared: set[str], wanted: list | None = None) -> Report:
    """Said where paper.yaml names a study design and none of its guidelines, which are named
    as paper.yaml writes them (`wanted`), not in the capitals they are compared in.

    The same table gives the plan's sections and the guidelines (`data/study_types.yaml`):
    a cohort study is reported with STROBE, or an extension of it such as RECORD, and a
    paper that declares a design and no guideline for it is checked against none of them.
    The guideline of the design's protocol counts too (SPIRIT 2025, PRISMA-P): the paper is
    the protocol. A guideline counts as its name, its name with a version after it, or an
    extension the table names (STROBE-MR, TRIPOD+AI), with a version or not; "STROBE-anything"
    does not (Basile, 2026-12-14). A checklist for abstracts (PRISMA-Abstracts, CONSORT for
    Abstracts) is not the paper's guideline, and does not count (F14 of the Known-gaps
    triage).
    """
    from manuscript_guard.gates.design import extensions, study_types

    design = project.study_type
    types = study_types()
    if design is None or design not in types:
        return Report()
    counted = [str(name) for name in types[design]["guidelines"]]
    counted += [str(name) for name in types[design].get("protocol") or ()]
    if any(_counts_as(given, name, extensions(name)) for given in declared for name in counted):
        return Report()
    named = [str(name) for name in wanted] if wanted else sorted(declared)
    said = sorted(named, key=str.upper) or say("none")
    return Report(
        (
            Finding(
                gate=GATE,
                code="reporting-guideline-for-design",
                severity=WARN,
                message=say(
                    "a {label} is reported with {guidelines}, and paper.yaml declares {said}",
                    label=types[design]["label"],
                    guidelines=ored(types[design]["guidelines"]),
                    said=said,
                ),
                hint="add the guideline to reporting_guideline in paper.yaml, or say why "
                "another one fits this design better; an extension of the guideline that "
                "is not counted is one data/study_types.yaml does not name yet",
            ),
        )
    )


_ABSTRACTS = re.compile(r"\bABSTRACTS?\b")
#: What may follow a guideline's name and leave it the guideline, in the capitals and the
#: hyphens `_spelt` writes: nothing, or a version, `-2025`, `2025`, `-V4`, `-VERSION-2.0`.
_VERSION = re.compile(r"(?:-?(?:V(?:ERSION)?-?)?\d+(?:\.\d+)*)?")


def _for_abstracts(given: str) -> bool:
    """Whether a guideline, in capitals, is a checklist for abstracts."""
    return _ABSTRACTS.search(given.upper()) is not None


def _spelt(name: str) -> str:
    """A guideline's name as it is compared: in capitals, each run of spaces, hyphens and
    underscores one hyphen, and no space around a plus (`TRIPOD + AI` is `TRIPOD+AI`)."""
    joined = re.sub(r"\s*\+\s*", "+", name.strip().upper())
    return re.sub(r"[\s_-]+", "-", joined)


def _counts_as(given: str, name: str, extensions: tuple[str, ...]) -> bool:
    """Whether a declared guideline is `name`, `name` with a version after it, or one of its
    `extensions`, with a version or not; never a checklist for abstracts."""
    if _for_abstracts(given):
        return False
    spelt = _spelt(given)
    return any(spelt.startswith(stem) and _VERSION.fullmatch(spelt[len(stem):]) is not None
               for stem in map(_spelt, (name, *extensions)))  # fmt: skip


def _one_space(said: str) -> str:
    """A sentence with each run of white space in it one space, so that "the" before CARE
    or PROCESS is seen by `_THE_BEFORE`, a lookbehind of a fixed width, however it is
    spaced: two spaces, a line break and an indent, a tab, a no-break space (round 3 of
    #858)."""
    return " ".join(said.split())


def _claims(texts: list[tuple[Path, str]]) -> dict[str, Path]:
    """Each guideline a sentence of the texts says was followed, with the first file that
    says so."""
    named: dict[str, Path] = {}
    for path, text in texts:
        for sentence in _SENTENCE.finditer(text):
            said = sentence.group(0)
            if not _CLAIMING.search(said):
                continue
            for name in _NAMED.findall(_one_space(said)):
                named.setdefault(name.upper(), path)
    return named


def _prose_texts(project: Project) -> list[tuple[Path, str]]:
    """Each manuscript file as its claims are read, so that a claim inside a comment or code
    does not count: a comment reaches no document, and an author explaining a guideline in a
    note to themselves is not claiming to have followed it. A Markdown file is masked; a
    LaTeX file is its Markdown view, where a comment and what `\\iffalse` leaves out are
    spaces, with its code, `\\verb` and `\\texttt`, blanked as well (step 8)."""
    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        return [(path, mask(read_text(path))) for path in source_files(folder)]
    from manuscript_guard.text.latex.views import files

    # A file nothing inputs and an author's package print nothing (round 1 of G8r in step 8).
    return [(found.path, _latex_prose(found.source, found.view)) for found in files(folder)
            if not found.source.loose and found.path.suffix.lower() != ".sty"]  # fmt: skip


def _latex_prose(source, view: str) -> str:
    """A LaTeX file's Markdown view with its code blanked, and a reference list typed in
    `thebibliography`, which cites a guideline's statement and claims nothing, as a Markdown
    paper's list from `references.bib` is never read (round 2 of G8r in step 8). A typed
    table's line ends end a sentence, as a Markdown table's rows do (`_SENTENCE`), since a
    sentence runs over a line break (2026-10-27). So does an `\\item`, as a Markdown list's
    marker does: the view blanks it, and a list's items ran into one sentence (round 1 of
    #452)."""
    out = list(_blanked(view, (*source.reading.code, *source.reading.references)))
    for start, end in source.reading.tables:
        for index in range(start, min(end, len(out))):
            if out[index] == "\n":
                out[index] = "."
    for found in _ITEM.finditer(source.text):
        if found.start() < len(out) and out[found.start()] == " ":
            out[found.start()] = "."
    return "".join(out)


#: A list's item in LaTeX, which ends the sentence before it (`_latex_prose`).
_ITEM = re.compile(r"\\item(?![A-Za-z@])")


def _blanked(text: str, spans) -> str:
    out = list(text)
    for start, end in spans:
        for index in range(start, end):
            if out[index] != "\n":
                out[index] = " "
    return "".join(out)


def _printed_manuscript(project: Project) -> str:
    """The manuscript whose headings a checklist's answer may point at: a LaTeX one as its
    documents print, its headings `#` lines (step 8)."""
    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        return "\n\n".join(read_text(p) for p in source_files(folder))
    from manuscript_guard.text.latex.printed import printed_document

    return "\n\n".join(printed_document(folder, supplementary=part) for part in (False, True))


def check_reporting(
    project: Project, namespace: dict | None = None, results=None, stage: str | None = None
) -> Report:
    """G5. `namespace` and `results` give the values a quote may be copied with and the
    tables whose captions it may stand in, and are loaded here where they are not given;
    `stage` says how a missing quote, or one not found, is told (`_quote_severity`)."""
    wanted = project.reporting_guidelines
    report = of_the_choice(project)
    if not wanted:
        return report.with_counts(checklists=0)
    reading = Reading(project, namespace, results, stage)
    found = [read_checklist(project, str(name), reading) for name in wanted]
    for one in found:
        report = report.merge(Report(one.every_finding, one.counts))
    return report.with_counts(
        checklists=len(wanted), checklists_complete=sum(one.state == COMPLETE for one in found)
    )


def of_the_choice(project: Project) -> Report:
    """What G5 says of which guidelines `paper.yaml` names, before it looks at any: one the text
    says was followed, one its design is reported with, and one that has been replaced."""
    wanted = project.reporting_guidelines
    declared = {str(name).upper() for name in wanted}
    return (
        _claimed_in_prose(project, declared)
        .merge(_for_design(project, declared, list(wanted)))
        .merge(_superseded(project, wanted))
    )


@dataclass(frozen=True)
class Item:
    """One item of a checklist: as it is published, what the paper answers, None where its file
    has no such item, what that comes to, and what G5 says of it."""

    published: dict
    answer: dict | None
    state: str
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class Checklist:
    """A guideline the paper follows, as G5 finds it. `findings` are those of no one item, and
    `counts` the files read by their schema, as `check` counts them."""

    name: str
    state: str
    published: dict | None = None
    items: tuple[Item, ...] = ()
    findings: tuple[Finding, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def every_finding(self) -> tuple[Finding, ...]:
        return (*(one for item in self.items for one in item.findings), *self.findings)


def read_checklist(project: Project, name: str, reading: Reading) -> Checklist:
    """The guideline `name`: the list of its items, and how the paper answers each."""
    path = checklist_path(project, name)
    if path is None and other_computer(name, project.root):
        return Checklist(name, NOT_RETRIEVED, findings=(_checklist_elsewhere(name),))
    if path is None:
        return Checklist(name, NOT_RETRIEVED, findings=(
            Finding(
                gate=GATE,
                code="checklist-not-retrieved",
                message=say(
                    "{name} is required but its item list has not been retrieved", name=name
                ),
                hint=say(
                    "{advice}; available: {available}",
                    advice=retrieval_advice(project, name),
                    available=available_checklists(project) or say("none"),
                ),
            ),
        ))  # fmt: skip

    document = read_structured(path)
    report = validate(document, "reporting", path, gate=GATE)
    if not report.ok or not isinstance(document, dict):
        return Checklist(name, UNREADABLE, findings=report.findings, counts=report.counts)
    found = _answered(project, name, document, reading)
    return replace(found, counts={**report.counts, **found.counts})


def _checklist_elsewhere(name: str) -> Finding:
    return Finding(
        gate=GATE,
        code="checklist-not-retrieved",
        message=say(
            "reporting_guideline names a checklist on another computer ({name}), which is not "
            "looked for",
            name=name,
        ),
        hint="on Windows just looking for it signs you in to that computer; copy the checklist "
        "into profiles/reporting/, and give reporting_guideline its name alone, without a folder "
        "or `.yaml`",
    )


def _answered(project: Project, name: str, checklist: dict, reading: Reading) -> Checklist:
    """The checklist with the paper's answers, from the file they are kept in."""
    path = completion_path(project, name)
    items = checklist["items"]

    if not path.exists():
        none = tuple(Item(item, None, UNANSWERED) for item in items)
        return Checklist(name, NOT_STARTED, checklist, none, (
            Finding(
                gate=GATE,
                code="checklist-not-started",
                message=say(
                    "{name} has {count} items and none are answered",
                    name=name,
                    count=len(items),
                ),
                path=path,
                hint=say(
                    "run `manuscript-guard checklist {name}` to write the file, "
                    "then say where each item is addressed",
                    name=name,
                ),
            ),
        ))  # fmt: skip

    document = read_structured(path)
    report = validate(document, "reporting_completion", path, gate=GATE)
    if not report.ok or not isinstance(document, dict):
        return Checklist(
            name, UNREADABLE, checklist, findings=report.findings, counts=report.counts
        )

    answered = {entry["id"]: entry for entry in document.get("items", [])}
    read = tuple(_item(project, name, item, answered.get(item["id"]), reading) for item in items)
    unknown = sorted(set(answered) - {i["id"] for i in items})
    return Checklist(
        name,
        OPEN if any(one.state in (UNANSWERED, NO_REASON) for one in read) else COMPLETE,
        checklist,
        read,
        tuple(
            Finding(
                gate=GATE,
                code="checklist-item-unknown",
                severity=WARN,
                message=say(
                    "{name}: item {extra} is not in the published checklist",
                    name=name,
                    extra=repr(extra),
                ),
                path=path,
                hint="the checklist may have been revised; re-retrieve it",
            )
            for extra in unknown
        ),
    )


def _item(project: Project, name: str, item: dict, entry: dict | None, reading: Reading) -> Item:
    """What the paper answers to one item, and what G5 says of it."""
    path = completion_path(project, name)
    label = f"{name} {item['id']} ({item['topic']})"

    if entry is None:
        return Item(item, None, UNANSWERED, (
            Finding(
                gate=GATE,
                code="checklist-item-missing",
                message=say("{label} is not in the completed checklist", label=label),
                path=path,
                context=cut(item["text"], 140),
                hint=say("re-run `manuscript-guard checklist {name}` to add new items", name=name),
            ),
        ))  # fmt: skip

    where = str(entry.get("where", "")).strip()
    reason = str(entry.get("not_applicable", "")).strip()

    if not where and not reason:
        return Item(item, entry, UNANSWERED, (
            Finding(
                gate=GATE,
                code="checklist-item-unanswered",
                message=say("{label} is neither addressed nor excluded", label=label),
                path=path,
                context=cut(item["text"], 140),
            ),
        ))  # fmt: skip

    if not_a_reason(reason):
        return Item(item, entry, NO_REASON, (
            Finding(
                gate=GATE,
                code="checklist-non-reason",
                message=say(
                    "{label}: {reason} is a tick, not a reason",
                    label=label,
                    reason=repr(reason),
                ),
                path=path,
                hint="say why the item does not apply, e.g. 'no interventions were "
                "assigned'; a reviewer reads this file",
            ),
        ))  # fmt: skip

    titled = _several_titles(where, reason, reading)
    if titled:
        # Which `\title` prints is not guessed at, and the quote is held to none. Told as
        # a quote is at the stage, and an answer that quotes nothing is still said to
        # (round 3 of #813).
        several = Finding(
            gate=GATE,
            code="checklist-location-unknown",
            severity=_quote_severity(reading.stage),
            message=say(
                "{label} points at the title, and the manuscript sets "
                "\\title in {count} places TeX reads: {titled}",
                label=label,
                count=len(titled),
                titled=in_turn(titled),
            ),
            path=path,
            hint="keep one \\title, the one the paper prints: which of them it is "
            "cannot be told from the source",
        )
        quoted = reading.manuscript.judged(str(entry.get("quote") or ""), where) is not None
        if quoted:
            return Item(item, entry, MISPLACED, (several,))
        return Item(item, entry, UNQUOTED,
                    (several, *_quote_findings(label, entry, where, reading, path)[1]))  # fmt: skip

    findings: tuple[Finding, ...] = ()
    if where and not (
        _points_somewhere_real(where, reading.headings)
        or _names_the_title(project, where)
        or reading.manuscript.names_display(where)
    ):
        findings = (
            Finding(
                gate=GATE,
                code="checklist-location-unknown",
                severity=WARN,
                message=say(
                    "{label} points at {where}, which is not a heading",
                    label=label,
                    where=repr(where),
                ),
                path=path,
                hint=say(
                    "headings: {headings}",
                    # A lone `#` is a heading with no title, which names none.
                    headings=sorted(reading.headings) if any(reading.headings) else say("none"),
                ),
            ),
        )

    # An item excluded with a reason quotes nothing.
    if reason:
        return Item(item, entry, EXCLUDED, findings)
    state, said = _quote_findings(label, entry, where, reading, path)
    return Item(item, entry, state, (*findings, *said))


def not_a_reason(reason: str) -> bool:
    """Whether `reason` says that an item does not apply and not why: "n/a", "none"."""
    return reason.strip().lower() in _NON_REASONS


class Reading:
    """What G5 holds an answer to: the manuscript's headings; for its `quote` the manuscript, read
    once and only when an item is answered (`checklist_quotes.of_project`); and the stage, which
    says how a quote is told."""

    def __init__(self, project: Project, namespace: dict | None = None, results=None,
                 stage: str | None = None):  # fmt: skip
        from manuscript_guard.policy import DRAFTING

        self._project, self._namespace, self._results = project, namespace, results
        self.stage = stage or DRAFTING
        self.headings = {h.lower() for h in headings(_printed_manuscript(project))}
        self._manuscript = None

    @property
    def manuscript(self):
        if self._manuscript is None:
            from manuscript_guard.gates.checklist_quotes import of_project

            self._manuscript = of_project(self._project, self._namespace, self._results)
        return self._manuscript


def _quote_severity(stage: str) -> str:
    """A missing quote, or one not found, is a note while the paper is drafted, a warning
    from internal review and a failure at submission (Basile, 2026-11-12)."""
    from manuscript_guard.policy import INTERNAL_REVIEW, SUBMISSION, stage_index

    if stage_index(stage) < stage_index(INTERNAL_REVIEW):
        return INFO
    return FAIL if stage == SUBMISSION else WARN


#: How many of a quote's first words a finding shows.
_SHOWN_WORDS = 8


def _first_words(quote: str) -> str:
    return first_words(quote, _SHOWN_WORDS)


def _quote_findings(label: str, entry: dict, where: str, quoting: Reading, path: Path
                    ) -> tuple[str, list[Finding]]:  # fmt: skip
    """What an answered item's quote comes to and what G5 says of it: nothing where it stands
    under what `where` names; `checklist-quote-missing` where there is none, or one too short to
    show anything; `checklist-quote-not-found` where it is not there, with where it stands
    instead."""
    from manuscript_guard.anchoring import words
    from manuscript_guard.gates import checklist_quotes

    severity = _quote_severity(quoting.stage)
    quote = str(entry.get("quote") or "").strip()
    placed = quoting.manuscript.judged(quote, where)
    if placed is None:
        fewest, counted = checklist_quotes.QUOTE_WORDS, words(quote)
        said = say("quotes nothing there")
        if quote:
            said = say(
                "quotes {quote}, 1 word: fewer than {fewest} are found in any paper"
                if counted == 1
                else "quotes {quote}, {count} words: fewer than {fewest} are found in any paper",
                quote=repr(quote),
                count=counted,
                fewest=fewest,
            )
        return UNQUOTED, [Finding(
            gate=GATE, code="checklist-quote-missing", severity=severity, path=path,
            message=say(
                "{label} says it is addressed under {where} and {said}",
                label=label,
                where=repr(where),
                said=said,
            ),
            hint=say(
                "copy into `quote:` the sentence under {where} that addresses the item, "
                "or {fewest} words of it or more; a heading alone is satisfied by any manuscript",
                where=repr(where),
                fewest=fewest,
            ),
        )]  # fmt: skip
    if placed.under:
        return ANSWERED, []
    searched = (ored(placed.searched) if placed.searched
                else say("{where}, which names no heading and no caption",
                         where=repr(where)))  # fmt: skip
    message = say(
        "{label}: the quote {quote} is not under {searched}; it stands under {elsewhere}"
        if placed.elsewhere
        else "{label}: the quote {quote} is not under {searched}",
        label=label,
        quote=repr(_first_words(quote)),
        searched=searched,
        elsewhere=anded(placed.elsewhere),
    )
    if placed.elsewhere:
        # A section first; the title only where no section holds the quote (round 1 of #813).
        hint = say(
            "point `where` at {at}, where the sentence is, or quote "
            "the sentence under {where} that addresses the item",
            at="`Title`" if placed.in_title else placed.elsewhere[0],
            where=repr(where),
        )
    else:
        hint = ("copy the sentence as the manuscript has it, its bindings as written or the "
                "values the build prints, with `...` for words left out; where no sentence "
                "addresses the item, it is not addressed yet")  # fmt: skip
    return MISPLACED, [
        Finding(gate=GATE, code="checklist-quote-not-found", severity=severity, path=path,
                message=message, context=cut(quote, 140), hint=hint)]  # fmt: skip


def _several_titles(where: str, reason: str, quoting: Reading) -> tuple[str, ...]:
    """Where each `\\title` stands, for an answer whose `where` names the title in a LaTeX
    manuscript that sets several TeX reads (round 2 of #813); nothing otherwise, and nothing
    for an item excluded with a reason, which points at no title."""
    from manuscript_guard.gates.checklist_quotes import names_title

    if not where or reason or not names_title(where):
        return ()
    return quoting.manuscript.title_places


def _names_the_title(project: Project, where: str) -> bool:
    """Whether `where` says "Title" and `paper.yaml` gives the paper a title, which is where
    the item is then addressed (`checklist_quotes.names_title`)."""
    from manuscript_guard.gates.checklist_quotes import names_title

    title = project.paper.get("title")
    return names_title(where) and isinstance(title, str) and bool(title.strip())


def _points_somewhere_real(where: str, known_headings: set[str]) -> bool:
    lowered = where.lower()
    return any(heading and (heading in lowered or lowered in heading) for heading in known_headings)


def scaffold_completion(project: Project, name: str) -> tuple[Path, int, int]:
    """Write or extend the completion file, preserving answers already given."""
    text, total, added = completion_text(project, name)
    path = completion_path(project, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path, total, added


def completion_text(project: Project, name: str) -> tuple[str, int, int]:
    """What `scaffold_completion` writes, how many items it has, and how many of them are new."""
    import yaml

    source = checklist_path(project, name)
    if source is None:
        raise FileNotFoundError(f"no checklist for {name}; {retrieval_advice(project, name)}")
    checklist = read_structured(source)
    path = completion_path(project, name)

    existing: dict[str, dict] = {}
    if path.exists():
        current = read_structured(path) or {}
        existing = {e["id"]: e for e in current.get("items", [])}

    items = []
    added = 0
    for item in checklist["items"]:
        if item["id"] in existing:
            items.append(existing[item["id"]])
        else:
            added += 1
            items.append({"id": item["id"], "where": "", "quote": "", "note": item["topic"]})

    text = yaml.safe_dump(
        {
            "schema": "manuscript-guard/reporting-completion/1",
            "guideline": name,
            "items": items,
        },
        sort_keys=False,
        allow_unicode=True,
    )
    return text, len(items), added
