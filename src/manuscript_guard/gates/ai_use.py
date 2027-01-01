"""G4: the AI-use statement names the models the records hold.

More journals ask which AI tools were used and for what, and part of the answer is on file:
a record of a model's work names the model (DESIGN.md, "The AI-use statement names the
models the records hold"). What no record holds the authors declare under `ai_use` in
`authors.yaml`. The statement is then held to both, by the names alone (`text/model_names`):

- `ai-use-model-unnamed`: a statement is found, by the profile's `kind: ai_use` entry or
  under a heading of the default kind, and a model on record or a tool declared is not
  named in it. A warning, and a failure at submission where the profile's entry found it.
- `ai-use-not-stated`: the profile has no such entry, no heading of the default kind is in
  the main text or the supplement, and a model or a tool is named nowhere in the manuscript
  (a note, D6.3).
- `ai-use-undeclared`: the profile has such an entry and `authors.yaml` has no `ai_use`
  (a note).
- `ai-use-record-damaged`: a record of the writing assistant's work is not as it was written, so
  what the model did is not known whole. A failure at submission: no other gate reads these, and
  the statement is not made from a part of them.

A record says a model made it by a `provenance` with a `model`, or by its maker's name
written `provider/model` (D6.4). Nine kinds of record are read (D6.7), each known by its
`schema` line. A refused reply is not, nor anything a record does not say a model made.

One kind is told and not asked of the statement, a reading of the journal's own page: the one
exception to D6.7, in one place (`NOT_NEEDED`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from manuscript_guard.ai_use_record import Assisted, Found, assisted, records
from manuscript_guard.contracts._schema import ContractError, read_structured, read_text, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.said import in_turn, say
from manuscript_guard.text.blocks import find_headings, scannable
from manuscript_guard.text.model_names import named, names_of, one_model

GATE = "G4"
KIND = "ai_use"
UNNAMED = "ai-use-model-unnamed"
NOT_STATED = "ai-use-not-stated"
UNDECLARED = "ai-use-undeclared"
RECORD_DAMAGED = "ai-use-record-damaged"

#: The words at the head of a finding's resolution when a wording it asks for was taken: in Word,
#: as `import --apply` writes it (`suggestions._answer`), or in the text (`answering.taken`).
TAKEN_IN_WORD, TAKEN_HERE = "Edited in Word as", "Edited in the text as"
TAKEN = (TAKEN_IN_WORD, TAKEN_HERE)

#: A maker's name written as a model's: no white space, a provider, a slash and a model.
_MODEL_NAME = re.compile(r"[^\s/]+/\S*[^\s/]")

#: What each kind of record says a model did, the keys that name its maker, its date's key
#: and the key of its round or number.
_KINDS = {
    "manuscript-guard/review/1": ("read the manuscript", ("reader", "reviewed_by"),
                                  "reviewed_on", "round"),
    "manuscript-guard/design-review/1": ("read the analysis plan", ("reader", "reviewed_by"),
                                         "reviewed_on", "round"),
    "manuscript-guard/currency-reading/1": ("read a cited work for its currency", ("reader",),
                                            "read_on", "number"),
    "manuscript-guard/currency-assessment/1": ("read a reply in Word", ("reader",),
                                               "assessed_on", "number"),
    "manuscript-guard/figure-review/1": ("read a figure", ("reviewed_by",), "reviewed_on",
                                         None),
    "manuscript-guard/currency-search/1": ("wrote a literature search's terms", ("terms_by",),
                                           "searched_on", "number"),
}  # fmt: skip
#: What `journal --propose` has a model do (`journal_proposals`).
READ_THE_PAGE = "read the journal's page"
_KINDS["manuscript-guard/journal-reading/1"] = (READ_THE_PAGE, ("reader",), "read_on", None)
APPRAISED = "appraised a similar study's method"
#: What a conversation with the writing assistant is, whatever came of it.
ASSISTED = "was used as a writing assistant"


@dataclass(frozen=True)
class Kind:
    """A kind of record a model's work is filed in: its name, as the data names it, what a list
    of them is headed by, and what the model did there, which `Work.did` says."""

    name: str
    title: str
    did: str


#: Every kind there is, in the order the design page lists them. A front end draws its list from
#: these (`ai_use_told`), so a kind added here is on its page.
KINDS = (
    Kind("manuscript-reading", "Readings of the manuscript", "read the manuscript"),
    Kind("plan-reading", "Readings of the analysis plan", "read the analysis plan"),
    Kind("cited-work-reading", "Readings of a cited work, to see whether it is still the one to "
         "cite", "read a cited work for its currency"),
    Kind("reply-reading", "Readings of a co-author's reply in Word", "read a reply in Word"),
    Kind("figure-reading", "Readings of a figure", "read a figure"),
    Kind("search-terms", "Terms written for a literature search",
         "wrote a literature search's terms"),
    Kind("journal-page-reading", "Readings of the journal's instructions", READ_THE_PAGE),
    Kind("appraisal", "Appraisals of a similar study's method", APPRAISED),
    Kind("assistant", "Conversations with the writing assistant", ASSISTED),
)  # fmt: skip

#: The kinds whose models the statement need not name. D6.7 has it name each model on record, and
#: this is the one exception (Basile, 2027-01-01): a model that read the journal's page read nothing
#: of the paper and wrote nothing of it. Such a record is told apart by `review --ai-use`. With
#: nothing in this list its models are named like any other, and nothing else is to be changed.
NOT_NEEDED: tuple[str, ...] = ("journal-page-reading",)

#: A heading of the default kind holds a word for the tool and a word for the statement,
#: each singular or plural.
_TOOL = re.compile(
    r"\b(?:AIs?|artificial intelligences?|generative|language models?|LLMs?|chatbots?)\b",
    re.IGNORECASE,
)
_STATEMENT = re.compile(
    r"\b(?:uses?|used|using|statements?|declarations?|disclosures?|assisted|assistances?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Work:
    """One record of a model's work."""

    provider: str | None
    #: The model as it was asked for, without the provider a `provider/model` name gave.
    model: str
    #: The model as the provider named it in its answer, where the record has it.
    reported: str | None
    #: What the model did, as `review --ai-use` says it.
    did: str
    #: The record, relative to the project's folder, with forward slashes.
    record: str
    number: int | None = None
    on: str | None = None
    #: The findings of the reading whose suggested wording `import` took, or the changes of the
    #: writing assistant's a person accepted.
    taken: int = 0
    #: What came of a conversation with the writing assistant, for a record of one.
    assisted: Assisted | None = None

    @property
    def models(self) -> dict[str, tuple[str, tuple[str, ...]]]:
        """Each model this record shows at work: its name, and every spelling the record gives it,
        by the name after any slash with upper and lower case as one.

        A reading is one model's, by the name asked for and the one reported. A conversation is of
        each that answered. The paper's sentence is made from it, and `openrouter/auto`, or a model
        another stood in for, wrote nothing (the review of #1321). The name asked for is kept where
        nothing else is known, and where an answer's name is the same model's with its date."""
        came = self.assisted
        if came is None or not came.answered:
            spelt = (self.model, *([self.reported] if self.reported else []))
            return {_key(self.model): (self.model, tuple(dict.fromkeys(spelt)))}
        out: dict[str, tuple[str, tuple[str, ...]]] = {}
        for name in came.answered:
            asked = one_model(self.model, name)
            shown = self.model if asked else name
            first, spelt = out.get(_key(shown), (shown, (shown,)))
            out[_key(shown)] = first, tuple(dict.fromkeys((*spelt, name)))
        return out


def _key(name: str) -> str:
    return name.rsplit("/", 1)[-1].casefold()


def made_by(name: object, provenance: object) -> tuple[str | None, str, str | None] | None:
    """(provider, model, model reported) where a record says a model made it, else None: a
    `provenance` with a `model` (D6.7), or a maker's name written `provider/model` (D6.4)."""
    if isinstance(provenance, dict):
        model = provenance.get("model")
        if isinstance(model, str) and model.strip():
            provider, reported = provenance.get("provider"), provenance.get("model_reported")
            return (provider.strip() if isinstance(provider, str) and provider.strip() else None,
                    model.strip(),
                    reported.strip() if isinstance(reported, str) and reported.strip()
                    else None)  # fmt: skip
    if isinstance(name, str) and _MODEL_NAME.fullmatch(name.strip()):
        provider, model = name.strip().split("/", 1)
        return provider, model, None
    return None


def _read(path: Path) -> object:
    try:
        return read_structured(path)
    except (ContractError, OSError, UnicodeDecodeError):
        return None


def _shown(project: Project, path: Path) -> str:
    """A record's path as the findings name it: from the project's folder, with forward
    slashes, or whole where a configured folder lies outside it."""
    try:
        return path.relative_to(project.root).as_posix()
    except ValueError:
        return path.as_posix()


def _whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _dated(value: object) -> str | None:
    return str(value) if value not in (None, "") else None


def _work(project: Project, path: Path, document: object) -> Work | None:
    if not isinstance(document, dict) or document.get("schema") not in _KINDS:
        return None
    did, makers, dated, numbered = _KINDS[document["schema"]]
    name = next((document.get(key) for key in makers if document.get(key)), None)
    found = made_by(name, document.get("provenance"))
    if found is None:
        return None
    findings = document.get("findings") if isinstance(document.get("findings"), list) else []
    taken = sum(
        1 for finding in findings
        if isinstance(finding, dict)
        and str(finding.get("resolution") or "").lstrip().startswith(TAKEN)
    )  # fmt: skip
    return Work(*found, did, _shown(project, path),
                _whole(document.get(numbered)) if numbered else None,
                _dated(document.get(dated)), taken)  # fmt: skip


def _candidates(project: Project) -> Iterator[Path]:
    """The files a model's work may be filed in, in a stable order."""
    from manuscript_guard.currency.records import folder as currency
    from manuscript_guard.gates.design_review import design_root
    from manuscript_guard.gates.review import review_root
    from manuscript_guard.journal_proposals import READINGS

    rounds = [review_root(project), design_root(project)]
    for root in rounds:
        if root.is_dir():
            for folder in sorted(root.glob("round-*")):
                if folder.is_dir():
                    yield from sorted(folder.glob("*.yaml"))
    for name in ("readings", "replies", "searches"):
        where = currency(project) / name
        if where.is_dir():
            yield from sorted(where.glob("*.yaml"))
    figures = project.path("figures")
    if figures.is_dir():
        yield from sorted(figures.rglob("*.review.yaml"))
    yield from sorted((project.root / READINGS).glob("*/*.yaml"))


def _appraisals(project: Project) -> Iterator[Work]:
    """The appraisals of `design/methods_review.yaml` a model proposed."""
    from manuscript_guard.methods_review import review_path

    path = review_path(project)
    document = _read(path) if path.is_file() else None
    if not isinstance(document, dict):
        return
    record = _shown(project, path)
    for study in _items(document.get("studies")):
        for method in _items(study.get("methods") if isinstance(study, dict) else None):
            given = method.get("appraisal") if isinstance(method, dict) else None
            # One appraisal, or a list of them: the schema takes both.
            for appraisal in _items(given) if isinstance(given, list) else [given]:
                if not isinstance(appraisal, dict):
                    continue
                found = made_by(appraisal.get("proposed_by"), None)
                if found is not None:
                    yield Work(*found, APPRAISED, record, None,
                               _dated(appraisal.get("proposed_on")))  # fmt: skip


def _conversations(project: Project) -> Iterator[Work]:
    """The conversations with the writing assistant in which a model answered, each once however
    many copies of its record a synced folder made. One whose record is damaged counts for what it
    still says: the part that is gone may have held the answer."""
    copies: dict[str, list[Found]] = {}
    for found in records(project.root):
        copies.setdefault(found.conversation, []).append(found)
    for group in copies.values():
        # The one a copy was made of has the shorter name.
        group.sort(key=lambda one: (len(one.path.name), one.path.name))
        came = assisted(one.holds for one in group)
        reported = next(iter(came.answered), None)
        for found in group:
            made = made_by(None, {**found.holds, "model_reported": reported})
            if made is not None and (came.used or any(one.why for one in group)):
                yield Work(*made, ASSISTED, _shown(project, found.path), None,
                           _dated(found.holds.get("begun_on")), came.accepted, came)  # fmt: skip
                break


def damaged(project: Project) -> list[Found]:
    """The records of the writing assistant's work that cannot be gone by. A reading cut short is
    reported by the gate that reads it; nothing else reads these."""
    return [found for found in records(project.root) if found.why]


def damage(project: Project, found: Found) -> str:
    return say(
        "what the writing assistant did is not known whole from {record}: {why}",
        record=_shown(project, found.path), why=found.why)  # fmt: skip


def mend(found: Found) -> str:
    """What to do about one."""
    if found.later:
        return say("update manuscript-guard: `manuscript-guard doctor` gives the command "
                   "for this copy")  # fmt: skip
    return say(
        "put back the copy your version control or your synced folder keeps of the record; where "
        "there is none, delete it and declare what the assistant did, with `manuscript-guard "
        "declare ai-use`")  # fmt: skip


def _items(value: object) -> list:
    """`value` where it is a list, and nothing otherwise: a record that does not fit its
    schema is G0's to report, not a reason for this check to stop."""
    return value if isinstance(value, list) else []


def every_work(project: Project) -> list[Work]:
    """Every record of a model's work in the project, of the nine kinds."""
    found = [work for path in _candidates(project)
             if (work := _work(project, path, _read(path))) is not None]  # fmt: skip
    return [*found, *_appraisals(project), *_conversations(project)]


def model_work(project: Project) -> list[Work]:
    """The records whose models the statement names."""
    return [work for work in every_work(project) if not _not_needed(work)]


def not_needed(project: Project) -> list[Work]:
    """The records whose models it need not name (`NOT_NEEDED`)."""
    return [work for work in every_work(project) if _not_needed(work)]


def _not_needed(work: Work) -> bool:
    return any(kind.did == work.did for kind in KINDS if kind.name in NOT_NEEDED)


@dataclass(frozen=True)
class Named:
    """A model on record, or a tool the authors declare: what must be named."""

    shown: str
    spellings: tuple[str, ...]
    #: Where it comes from: the records, or the authors' `ai_use`.
    sources: tuple[str, ...]
    provider: str | None = None


def models(works: Iterable[Work]) -> list[Named]:
    """Each model on record once, with every spelling the records give it."""
    grouped: dict[str, list[Work]] = {}
    for work in works:
        for key in work.models:
            grouped.setdefault(key, []).append(work)
    out = []
    for key, group in grouped.items():
        spellings = tuple(dict.fromkeys(s for w in group for s in w.models[key][1]))
        provider = next((w.provider for w in group if w.provider), None)
        out.append(Named(group[0].models[key][0], spellings,
                         tuple(dict.fromkeys(w.record for w in group)), provider))  # fmt: skip
    return out


def work_of(model: Named, works: Iterable[Work]) -> list[Work]:
    """The records of one of `models`: of a conversation several answered, its part alone."""
    key = _key(model.shown)
    return [work if work.assisted is None
            else replace(work, assisted=work.assisted.of(work.models[key][1]))
            for work in works if key in work.models]  # fmt: skip


def _block(project: Project) -> object:
    """What stands under `ai_use` in `authors.yaml`, whatever its form."""
    return project.authors.get("ai_use") if isinstance(project.authors, dict) else None


def declaration(project: Project) -> dict | None:
    """The authors' `ai_use`, where `authors.yaml` has one."""
    block = _block(project)
    return block if isinstance(block, dict) else None


#: What is read of a declaration, and of a use in it (`contracts/schemas/authors.schema.json`).
_READ = ("declared_by", "declared_on", "reviewed", "uses")
_READ_OF_A_USE = ("tool", "provider", "purpose", "what")


def unread(project: Project) -> list[str]:
    """What stands under `ai_use` and is not read as a declaration, each part as YAML reads it (a
    `5.10` with no quotes is 5.1). With no list of uses that is all of it. Whoever types it is the
    likeliest to miss its form, and what they typed is their word all the same: it is said, and
    never taken for nothing declared (the review of #1317)."""
    block = _block(project)
    if block is None or block in ("", [], {}):
        return []
    if not isinstance(block, dict) or not isinstance(block.get("uses"), list):
        return [_typed(block)]
    out = [f"{key}: {_typed(value)}" for key, value in block.items()
           if key not in _READ or (key != "uses" and isinstance(value, (dict, list)))
           or (key == "reviewed" and not isinstance(value, (bool, type(None))))]  # fmt: skip
    for use in block["uses"]:
        if isinstance(use, dict):
            out += [f"{key}: {_typed(value)}, of {_typed(use.get('tool') or 'a use')}"
                    for key, value in use.items()
                    if key not in _READ_OF_A_USE or isinstance(value, (dict, list))]  # fmt: skip
        elif use is not None:
            out.append(_typed(use))
    return out


def _typed(value: object) -> str:
    """A part of the block on one line, as somebody types it."""
    if isinstance(value, str):
        return " ".join(value.split())
    said = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, sort_keys=False,
                          width=float("inf"))  # fmt: skip
    return " ".join(said.removesuffix("...\n").split())


def declared(project: Project) -> list[Named]:
    """Each tool the authors declare."""
    block = declaration(project) or {}
    uses = block.get("uses") if isinstance(block.get("uses"), list) else []
    out: dict[str, Named] = {}
    for use in uses:
        tool = use.get("tool") if isinstance(use, dict) else None
        if isinstance(tool, str) and tool.strip() and tool.strip().casefold() not in out:
            provider = use.get("provider") if isinstance(use.get("provider"), str) else None
            out[tool.strip().casefold()] = Named(tool.strip(), (tool.strip(),),
                                                 ("authors.yaml, ai_use",), provider)  # fmt: skip
    return list(out.values())


def wanted(project: Project) -> list[Named]:
    """Everything the statement must name (D6.5): each model on record, then each tool the
    authors declare that is not one of them. A tool is one of them where each names the
    other: "GPT-4o mini" names `gpt-4o`, a longer name naming a shorter one, and is another
    model all the same (round 1 of the code)."""
    on_record = models(model_work(project))

    def same(tool: Named, model: Named) -> bool:
        # The record's spelling shortened too, as a statement is held to it (round 2).
        return named(tool.shown, model.spellings) and any(
            named(short, tool.spellings) for short in names_of(*model.spellings))

    tools = [tool for tool in declared(project)
             if not any(same(tool, model) for model in on_record)]  # fmt: skip
    return on_record + tools


# ------------------------------------------------------------------- the statement's text


def ai_use_entries(document: object) -> list[dict]:
    """The profile's required statements of `kind: ai_use`."""
    if not isinstance(document, dict):
        return []
    return [entry for entry in document.get("required_statements") or []
            if isinstance(entry, dict) and entry.get("kind") == KIND]  # fmt: skip


def _profile(project: Project) -> tuple[list[dict], Path | None]:
    from manuscript_guard.gates.journal import profile_path

    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    if path is None:
        return [], None
    document = _read(path)
    if not validate(document, "journal", path, gate=GATE).ok:
        return [], path
    return ai_use_entries(document), path


_BLANK = re.compile(r"\n[ \t\r]*\n")


def _paragraph(written: str, at: int, comments: list[tuple[int, int]]) -> tuple[int, int]:
    """The paragraph `at` is in: between the blank lines of the text as written around it.
    A blank line inside an HTML comment ends no paragraph (round 1 of the code)."""
    start, end = 0, len(written)
    for blank in _BLANK.finditer(written):
        if any(begin < blank.start() and blank.end() < finish for begin, finish in comments):
            continue
        if blank.end() <= at:
            start = blank.end()
        elif blank.start() >= at:
            end = blank.start()
            break
    return start, end


def _section(printed: str, headings: list, index: int) -> tuple[int, int]:
    """A heading's own line and its section, to the next heading of its level or above."""
    heading = headings[index]
    closes = next((later.start for later in headings[index + 1 :]
                   if later.level <= heading.level), len(printed))  # fmt: skip
    return heading.start, closes


def places(text: str, pattern: str) -> list[str]:
    """What each match of `pattern` in `text` is in (DESIGN.md, "Where the statement is
    read"): a heading's line and section where the match starts on a heading's line, the
    paragraph otherwise. Comments and fenced listings are blanked, as G4 reads every
    required statement. In the order the text holds them, each once."""
    from manuscript_guard.text.masking import fenced_blocks, html_comments

    printed = scannable(text)
    headings = find_headings(printed)
    comments = html_comments(text, fenced_blocks(text))
    spans: dict[tuple[int, int], None] = {}
    for match in re.finditer(pattern, printed, re.IGNORECASE | re.MULTILINE):
        at = match.start()
        on = next((index for index, heading in enumerate(headings)
                   if heading.start <= at <= _line_end(printed, heading.start)), None)  # fmt: skip
        span = (_section(printed, headings, on) if on is not None
                else _paragraph(text, at, comments))  # fmt: skip
        spans[span] = None
    return [printed[start:end] for start, end in sorted(spans)]


def _places(text: str, pattern: object) -> list[str]:
    """`places`, or none where the profile's pattern is no regular expression: G4's own
    check of the statements reads it first, and reports it there."""
    if not isinstance(pattern, str):
        return []
    try:
        return places(text, pattern)
    except re.error:
        return []


def _line_end(text: str, at: int) -> int:
    end = text.find("\n", at)
    return len(text) if end < 0 else end


def default_places(text: str) -> list[str]:
    """Each heading of the default kind in `text`, with its line and its section."""
    printed = scannable(text)
    headings = find_headings(printed)
    return [printed[slice(*_section(printed, headings, index))]
            for index, heading in enumerate(headings)
            if _TOOL.search(heading.title) and _STATEMENT.search(heading.title)]  # fmt: skip


def supplement_text(project: Project) -> str:
    """The supplement as G4 reads the main text (`journal.main_text`): every supplementary
    source in the order the build prints it, less its front matter; a LaTeX supplement's
    printed view."""
    from manuscript_guard.gates.numbers import is_supplementary, printed_order, source_files
    from manuscript_guard.statement import printed_in
    from manuscript_guard.text.masking import without_front_matter
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if not folder.is_dir():
        return ""
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.printed import printed_view
        from manuscript_guard.text.latex.structure import read_document

        if not any(is_supplementary(folder, path)
                   for path in source_files(folder, glob="*.tex")):  # fmt: skip
            return ""
        document = read_document(folder, supplementary=True)
        return printed_in(project, printed_view(
            [source for source in document.sources if not source.loose
             and not source.path.lower().endswith(".sty")]))  # fmt: skip
    sources = [path for path in source_files(folder) if is_supplementary(folder, path)]
    return printed_in(project, "\n\n".join(
        without_front_matter(read_text(path))
        for path in printed_order(sources, supplementary=True)))  # fmt: skip


# ------------------------------------------------------------------------------- the check


def check_ai_use(project: Project, stage: str | None = None) -> Report:
    """G4's AI-use check on the project, at `stage` (see the module's docstring)."""
    from manuscript_guard.gates.journal import main_text
    from manuscript_guard.policy import SUBMISSION

    entries, profile = _profile(project)
    report = Report().with_findings(*(
        Finding(gate=GATE, code=RECORD_DAMAGED, severity=FAIL, path=found.path,
                message=damage(project, found), hint=mend(found))
        for found in damaged(project)
    ))  # fmt: skip
    if entries and declaration(project) is None:
        report = report.with_findings(Finding(
            gate=GATE, code=UNDECLARED, severity=INFO, path=profile,
            message="the journal asks for an AI-use statement, and authors.yaml declares "
            "nothing of the AI use no record shows",
            hint="an author declares, with `manuscript-guard declare ai-use`, what an AI tool "
            "did outside the records (help with drafting or editing, analysis code, "
            "translation), or, with `--none`, that there was nothing (`uses: []`); the "
            "submission-pack skill asks you",
        ))  # fmt: skip
    must = wanted(project)
    if not must:
        return report
    main = main_text(project)
    supplement = supplement_text(project)
    if entries:
        found = [place for entry in entries for place in _places(main, entry.get("pattern"))]
        if not found:
            # No statement: `missing-required-statement`, from the journal's own check.
            return report
        severity = FAIL if stage == SUBMISSION else WARN
        return report.with_findings(*_unnamed(must, found, supplement, severity, profile))
    found = default_places(main) + default_places(supplement)
    if found:
        return report.with_findings(*_unnamed(must, found, "", WARN, None))
    whole = [scannable(main), scannable(supplement)]
    missing = [item for item in must if not _in_any(item, whole)]
    if not missing:
        return report
    from manuscript_guard.gates.statements import AI_USE, asked_for

    if AI_USE in asked_for(project):
        # One gap, one finding: `declaration-missing` asks for the statement, the models on
        # record in its hint (round 1 of #819).
        return report
    return report.with_findings(Finding(
        gate=GATE, code=NOT_STATED, severity=INFO,
        message=say(
            "the records show AI use the manuscript does not state: {models}",
            models=_listed(missing),
        ),
        hint=say(
            'write a statement under a heading such as "Use of AI" that names each of '
            "them ({sources}); the submission-pack skill drafts it from `manuscript-guard "
            "review --ai-use`",
            sources=_sources(missing),
        ),
    ))  # fmt: skip


def _in_any(item: Named, places: Iterable[str]) -> bool:
    return any(named(place, item.spellings) for place in places)


def _unnamed(must: list[Named], found: list[str], supplement: str, severity: str,
             profile: Path | None) -> tuple[Finding, ...]:  # fmt: skip
    missing = [item for item in must if not _in_any(item, found)]
    if not missing:
        return ()
    elsewhere = [item.shown for item in missing if supplement and _in_any(item, [supplement])]
    hint = [say("name each as the records spell it ({sources})", sources=_sources(missing))]
    if elsewhere:
        hint.append(say("{models} named in the supplement, where the journal does "
                        "not read its statements", models=elsewhere))  # fmt: skip
    return (Finding(gate=GATE, code=UNNAMED, severity=severity, path=profile,
                    message=say(
                        "the AI-use statement does not name {models}", models=_listed(missing)
                    ),
                    hint=in_turn(hint)),)  # fmt: skip


def _listed(items: list[Named]) -> list[str]:
    return [f"{item.shown} ({item.provider})" if item.provider else item.shown
            for item in items]  # fmt: skip


def _sources(items: list[Named]) -> str:
    return in_turn([say("{model}: {source} and {count} more" if len(item.sources) > 1
                        else "{model}: {source}", model=item.shown, source=item.sources[0],
                        count=len(item.sources) - 1) for item in items])  # fmt: skip


def statement_hint(project: Project) -> str:
    """What `missing-required-statement` adds for an `ai_use` entry: the models on record."""
    must = wanted(project)
    if not must:
        return ""
    return say("the records show {models}, and `manuscript-guard review --ai-use` lists "
               "what each did", models=_listed(must))  # fmt: skip


# ----------------------------------------------------------------- review --ai-use


def describe(project: Project) -> list[str]:
    """What `review --ai-use` prints: each model on record and what it did, then each use
    the authors declare. Writes nothing."""
    works, not_whole, apart = model_work(project), damaged(project), not_needed(project)
    lines = []
    if not works and not not_whole:
        lines.append("No record shows a model's work" + (" on the paper." if apart else "."))
    for model in models(works):
        mine = work_of(model, works)
        names = ", ".join(model.spellings)
        lines.append(f"{model.shown}" + (f", from {model.provider}" if model.provider else "")
                     + (f" (spelt {names})" if len(model.spellings) > 1 else ""))  # fmt: skip
        lines += [f"  {said}" for said in _what_it_did(mine)]
        lines += _came_of_it([work.assisted for work in mine if work.assisted is not None])
        taken = sum(work.taken for work in mine if work.assisted is None)
        if taken:
            lines.append(f"  its suggested wording taken in {taken} finding(s)")
    lines += [f"{damage(project, found)}. To mend it: {mend(found)}" for found in not_whole]
    if apart:
        lines.append("Not named in the statement, since nothing of the paper was read:")
        lines += [f"  {model.shown} {said}" for model in models(apart)
                  for said in _what_it_did(work_of(model, apart))]  # fmt: skip
    block, left = declaration(project), unread(project)
    not_read = [f"authors.yaml, under `ai_use`, not read as a declaration: {one}" for one in left]
    uses = block.get("uses") if block is not None else None
    if block is None or not isinstance(uses, list):
        if not left:
            lines.append("authors.yaml declares no AI use outside the records (no `ai_use`).")
        return [*lines, *not_read]
    who = f"{block.get('declared_by', 'nobody named')}, {block.get('declared_on', 'undated')}"
    if not uses:
        lines.append(f"authors.yaml: no AI use outside the records ({who}).")
    for use in uses:
        if isinstance(use, dict):
            lines.append(f"declared ({who}): {use.get('tool')}, {use.get('purpose')}: "
                         f"{' '.join(str(use.get('what', '')).split())}")  # fmt: skip
    if block.get("reviewed") is True:
        lines.append(f"declared ({who}): the authors reviewed what the tools produced and answer "
                     "for the paper")  # fmt: skip
    return [*lines, *not_read]


def _what_it_did(works: list[Work]) -> list[str]:
    """What one model did, a line to a kind of record, with how many there are and when."""
    lines = []
    for did in dict.fromkeys(work.did for work in works):
        done = [work for work in works if work.did == did]
        numbers = sorted({w.number for w in done if w.number is not None})
        dates = sorted({w.on for w in done if w.on})
        said = f"{did}: {len(done)} record(s)"
        if numbers:
            said += f", round or number {', '.join(map(str, numbers))}"
        if dates:
            said += f", {dates[0]}" + (f" to {dates[-1]}" if dates[-1] != dates[0] else "")
        lines.append(said)
    return lines


def _came_of_it(talks: list[Assisted]) -> list[str]:
    """What came of the conversations with one model, on a line."""
    from manuscript_guard.statement import for_what

    if not talks:
        return []
    refused = f"; {sum(one.refused for one in talks)} refused"
    if any(one.shared for one in talks):
        refused += (" (more than one model answered: a refused change, and one that names no "
                    "model, count with each)")  # fmt: skip
    accepted = sum(one.accepted for one in talks)
    if not accepted:
        return [f"  none of its changes accepted{refused}"]
    how = (f"{sum(one.whole for one in talks)} as proposed, {sum(one.in_part for one in talks)} in "
           f"part, {sum(one.changed for one in talks)} changed")  # fmt: skip
    left = sum(one.unfinished for one in talks)
    return [f"  {accepted} of its changes accepted ({how}), for {for_what(talks)}{refused}"
            + (f"; the text of {left} perhaps not written yet" if left else "")]  # fmt: skip


__all__ = [
    "ASSISTED", "GATE", "KIND", "KINDS", "NOT_NEEDED", "NOT_STATED", "RECORD_DAMAGED", "TAKEN",
    "TAKEN_HERE", "TAKEN_IN_WORD",
    "UNDECLARED", "UNNAMED", "Named", "Work", "ai_use_entries", "check_ai_use", "damage", "damaged",
    "declaration", "declared", "default_places", "describe", "every_work", "made_by", "mend",
    "model_work", "models", "not_needed", "places", "statement_hint", "supplement_text", "unread",
    "wanted", "work_of",
]  # fmt: skip
