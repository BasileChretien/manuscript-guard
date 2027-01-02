"""Which calls a run would make, built exactly as they would be sent.

A plan is made before anything leaves the machine, and it is the whole of what would: every
request body, for every reviewer and model. The dry run prints it and writes the bodies to
`build/`, a run shows the same statement and asks, and both build the plan with this one
function, so what the author agreed to and what is sent cannot differ.

By default every configured model reads every reviewer's remit, because the point of several
models is that one's blind spot is another's finding. `one_each` is the cheaper mode: one
model per reviewer, dealt across the list in turn.

A remit that lists `readers` is read only by the models of the list those readers name, by
the name a reading is filed under (`reading_slug`): that is how the author keeps one model
off one remit (Drug_Japan D44). A remit whose readers name no model, people only, is sent to
none, and one with no `readers` to every model. `one_each` deals only among the models a
remit allows, and the statement says which pairings the panel left out.

A design round is planned the same way (`design=True`), from `review/design/`: its panel,
or a starter one in its first round, is sent the plan and the feasibility results
(`prompt.gather_design`) instead of the manuscript, and its readings are filed beside the
design panel's records.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.design_review import (
    design_panel_path,
    design_panels,
    design_record_path,
    design_root,
)
from manuscript_guard.gates.panel_names import panel_elsewhere
from manuscript_guard.gates.review import (
    panel_path,
    panels,
    reading_path,
    reading_slug,
    round_dir,
)
from manuscript_guard.panel.client import ANTHROPIC_DEFAULT_MAX_TOKENS, TIMEOUT_SECONDS, build_body
from manuscript_guard.panel.ollama import (
    NO_ANSWER,
    NO_OLLAMA,
    NOT_LISTED,
    SWITCHED_OFF,
    UNREADABLE,
    located,
)
from manuscript_guard.panel.prompt import (
    FROM_PANEL,
    FROM_PAPER,
    NOT_SENT,
    NOT_SENT_DESIGN,
    Material,
    PromptError,
    gather,
    gather_design,
    system_text,
)
from manuscript_guard.panel.providers import (
    ANTHROPIC,
    ConfigError,
    Model,
    configured_models,
    in_context_window,
    key_is_set,
    of_ollama,
    passed_on,
    passed_to,
    read_key,
    untold,
    whose,
)
from manuscript_guard.panel.terms import terms_for

DRY_RUN_DIR = ("review", "dry-run")
AS_TEXT = "as-text.txt"
RULE = "=" * 12
CHARS_PER_TOKEN = 4

#: Used when a round has no panel file, so that a first run needs nothing but the list of
#: models. Written for any empirical paper: no field, design or journal is assumed, and each
#: `why` says so. A panel fitted to the paper is better, and the file is there to be edited.
STARTER_PANELS: dict[int, tuple[dict, ...]] = {
    1: (
        {
            "id": "design-methods",
            "role": "Methodologist for this kind of study",
            "remit": "Whether the design can answer the question the paper asks. How the "
            "units studied, the comparison and the outcome are defined; the sources of bias "
            "and the alternative explanations the design leaves open; and whether the "
            "Methods say enough for someone else to repeat the work.",
            "why": "A conclusion can be no stronger than the design that produced it.",
        },
        {
            "id": "statistics",
            "role": "Statistician",
            "remit": "Whether the analysis fits the design and is stated fully enough to "
            "reproduce. Estimators and their intervals, small samples, multiple "
            "comparisons, missing data, and whether each reported number can be "
            "reconstructed from what the paper reports.",
            "why": "The results are numbers, and somebody has to check that they follow "
            "from the analysis the paper describes.",
        },
        {
            "id": "reporting-auditor",
            "role": "Reporting-guideline auditor",
            "remit": "Whether each item of the declared reporting guideline is addressed in "
            "the text, in the place a reader would look for it. Where no guideline is "
            "declared, whether a reader could tell what was done, to what, and how many "
            "were lost at each step.",
            "why": "Journals ask for the completed checklist at submission, and an item "
            "answered afterwards is an item nobody checked.",
        },
        {
            "id": "adversarial",
            "role": "Reviewer looking for the reason to reject",
            "remit": "The weakest link between the data and the central claim. Where the "
            "title, the abstract or the conclusion says more than the results support, and "
            "the single objection the authors would find hardest to answer.",
            "why": "The others each check that their own part holds. Somebody has to look "
            "for the reason the whole does not.",
        },
    ),
    # Deliberately nobody from round one: a second pass by the same remits mostly confirms
    # itself. These three meet the paper as its readers will: an editor, a specialist, and a
    # reader new to it with no statistical training. The last names no figure, which no model
    # is sent (G11's `figures-not-seen`): the displays alone are a remit read by route A.
    2: (
        {
            "id": "desk-editor",
            "role": "Journal editor deciding whether to send the paper to review",
            "remit": "Whether this would survive triage at the target journal: scope, "
            "whether the abstract claims what the paper shows, length and structure against "
            "the journal's requirements, and whether the required statements are present "
            "and say something.",
            "why": "Rejection without review is the most common outcome and the cheapest "
            "to avoid.",
        },
        {
            "id": "subject-reader",
            "role": "Specialist reader in the paper's field",
            "remit": "What a reader in the field would take away, and whether that is what "
            "the data support. Missing context, over-reading of the main result, and "
            "whether the limitations are stated where a hurried reader will meet them.",
            "why": "The paper will be read by people in its field, who will act on what "
            "they take from it.",
        },
        {
            "id": "plain-reader",
            "role": "Reader from the field who is new to this paper and has no statistical "
            "training",
            "remit": "Whether the paper can be followed by someone who has not seen it and "
            "has never studied statistics. Each term defined before or where it is first "
            "used, the abstract included, and used in one sense only; each statistical method "
            "given a plain one-sentence gloss where it first appears (what a ratio of 1 "
            "means, what an interval is, what a correction or an adjustment does); each range "
            "labelled; each test the Results use named in the Methods; each table readable "
            "without the text, its symbols, columns, comparator and corrections said in its "
            "caption or notes; and each claim said to hold by construction explained.",
            "why": "Readers who check the numbers do not notice what an outsider cannot "
            "follow, and most of the paper's readers are outsiders.",
        },
    ),
}

#: The first design round's panel, when it has none: the two readers a plan needs before
#: its analysis is run. As the manuscript's starters, it assumes no field.
STARTER_DESIGN_PANEL: tuple[dict, ...] = (
    {
        "id": "design-methods",
        "role": "Methodologist for this kind of study",
        "remit": "Whether the design can support the inference the plan intends. How the "
        "population, the exposure or intervention, the comparison and the outcome are "
        "defined, and whether the plan says how it meets each risk the study type carries: "
        "confounding, selection, immortal time, missing data, multiplicity, and leakage "
        "between what a model is fitted on and what it is tested on.",
        "why": "A design objection answered before the analysis is one the analysis can "
        "still meet.",
    },
    {
        "id": "statistics",
        "role": "Statistician",
        "remit": "Whether the planned analysis can estimate what the plan asks with the data "
        "the feasibility results describe: the cohort at each step, the events, the missing "
        "values and the date range; whether the models, their adjustment and their "
        "sensitivity analyses fit those numbers; and whether the sample can answer the "
        "question at all.",
        "why": "The feasibility results say what the data can answer before the analysis is "
        "fitted to them.",
    },
)

EXAMPLE = "review:\n  models: [openai/<model>, mistral/<model>, moonshot/<model>]"


class PlanError(Exception):
    """No plan can be made, and the reason is in the message."""


@dataclass(frozen=True)
class Call:
    reviewer: str
    model: Model
    #: The request body as it is sent. It never holds a key.
    body: bytes

    @property
    def prompt_sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    @property
    def filename(self) -> str:
        """The stem a reading by this model of this remit is filed under."""
        return f"{self.reviewer}.{reading_slug(self.model.reader)}"


@dataclass(frozen=True)
class Plan:
    round: int
    panel: Path
    panel_exists: bool
    reviewers: tuple[dict, ...]
    models: tuple[Model, ...]
    one_each: bool
    #: Every reviewer and reader this round is read by, as (reviewer id, reader), whether
    #: the reading is still to be asked for or already on file.
    pairs: tuple[tuple[str, str], ...]
    #: The pairs still to be asked for.
    calls: tuple[Call, ...]
    #: Pairs left out because their reading is already on file.
    already_filed: int
    max_output_tokens: int | None
    material: Material
    #: A design round: the plan is read, and the readings are filed under `review/design/`.
    design: bool = False
    #: The pairings of a remit and a listed model that the panel's `readers` leave out, as
    #: (reviewer id, reader): never asked (Drug_Japan D44).
    excluded: tuple[tuple[str, str], ...] = ()
    #: How long each call is waited for, in seconds: `review.timeout_seconds` in paper.yaml,
    #: or `client.TIMEOUT_SECONDS` (an author's panel, 2026-12-15: a model Ollama runs on the
    #: author's machine needed longer than the ten minutes no key could change).
    timeout_seconds: int = TIMEOUT_SECONDS

    @property
    def name(self) -> str:
        return f"{'design round' if self.design else 'round'} {self.round}"

    @property
    def fingerprint(self) -> str:
        """What stands for every request of this plan, where each goes, on from a server here
        too, and under which key, by its variable's name: a person who has said yes to one plan
        has said it to no other (`run_panel`'s `agreed`)."""
        sent = [
            [call.reviewer, call.model.reader, to.base_url, to.key_env, call.prompt_sha256,
             passed_to(call.model), untold(call.model)]
            for call in self.calls
            for to in [call.model.provider]
        ]
        return hashlib.sha256(json.dumps(sent).encode("utf-8")).hexdigest()

    @property
    def schema(self) -> str:
        """What the readings of this round are held to."""
        return "design-review" if self.design else "review"

    def reading_path(self, project: Project, reviewer: str, reader: str | None) -> Path:
        return _reading_path(project, self.round, reviewer, reader, design=self.design)

    def round_dir(self, project: Project) -> Path:
        if self.design:
            return design_root(project) / f"round-{self.round}"
        return round_dir(project, self.round)


def _reading_path(
    project: Project, number: int, reviewer: str, reader: str | None, *, design: bool
) -> Path:
    if design:
        return design_record_path(project, number, reviewer, reader)
    return reading_path(project, number, reviewer, reader)


def starter_panel(round_number: int, *, design: bool = False) -> tuple[dict, ...]:
    """The reviewers a run asks when the round has no panel file. Rounds 1 and 2 only, and
    the first design round."""
    if design:
        return tuple(dict(r) for r in STARTER_DESIGN_PANEL) if round_number == 1 else ()
    return tuple(dict(reviewer) for reviewer in STARTER_PANELS.get(round_number, ()))


def _reviewers_of(path: Path) -> list[dict]:
    try:
        document = read_structured(path)
    except ContractError as exc:
        raise PlanError(str(exc)) from None
    report = validate(document, "panel", path)
    if not report.ok or not isinstance(document, dict):
        said = "; ".join(finding.message for finding in report.findings[:3])
        raise PlanError(f"{path.name} is not a valid panel, so nothing is sent: {said}")
    ids = [reviewer["id"] for reviewer in document["reviewers"]]
    repeated = sorted({name for name in ids if ids.count(name) > 1})
    if repeated:
        # G11 reports this as `duplicate-reviewer`. Here it would be two calls whose replies
        # are filed under one name, the second refused after it had been paid for.
        raise PlanError(
            f"{path.name} lists {', '.join(repeated)} twice, so nothing is sent: give each "
            "reviewer an id of its own"
        )
    return list(document["reviewers"])


def _read_in_full(
    project: Project, number: int, reviewer: dict, *, design: bool = False
) -> bool:
    """Whether a remit has every reading its panel asks for, as G11 counts them: one from
    each reader it names, or the reviewer's plain record when it names none."""
    readers = reviewer.get("readers")
    if not readers:
        return _reading_path(project, number, reviewer["id"], None, design=design).exists()
    return all(
        _reading_path(project, number, reviewer["id"], str(reader), design=design).exists()
        for reader in readers
    )


def unread(project: Project, number: int, *, design: bool = False) -> list[tuple[str, str]]:
    """The readers a round's panel names whose reading is not on file, as (reviewer,
    reader). Empty when the round has no panel, or one that cannot be read.

    A run asks the models listed now. The panel may name others: a model since taken out of
    `review.models`, or one that `--one-each` dealt to another reviewer this time. The
    command must not call a round read while the panel is still waiting for them.
    """
    path = design_panel_path(project, number) if design else panel_path(project, number)
    if not path.exists():
        return []
    try:
        reviewers = _reviewers_of(path)
    except PlanError:
        return []
    return [
        (reviewer["id"], str(reader))
        for reviewer in reviewers
        for reader in reviewer.get("readers") or ()
        if not _reading_path(project, number, reviewer["id"], str(reader), design=design)
        .exists()
    ]  # fmt: skip


def next_round(project: Project, *, design: bool = False) -> int:
    """The first round in which somebody has not reported, else the one after the last."""
    last = 0
    for number, path in design_panels(project) if design else panels(project):
        last = max(last, number)
        try:
            reviewers = _reviewers_of(path)
        except PlanError:
            return number
        if not all(_read_in_full(project, number, reviewer, design=design)
                   for reviewer in reviewers):  # fmt: skip
            return number
    return last + 1


def allowed(reviewer: dict, models: Sequence[Model]) -> list[Model]:
    """The models of `models` a remit may be read by: every one where it lists no `readers`,
    else those its readers name, matched by the name a reading is filed under, so that the
    panel's `OpenAI/Model-A` is `openai/model-a` (Drug_Japan D44). None where its readers
    are people only."""
    readers = reviewer.get("readers")
    if not readers:
        return list(models)
    named = {reading_slug(str(reader)) for reader in readers}
    return [model for model in models if reading_slug(model.reader) in named]


def _pairs(reviewers: tuple[dict, ...], models: tuple[Model, ...], one_each: bool):
    """Each remit with the models that read it: every model it allows, or with `one_each`
    one of them, the first the deal comes to from the remit's turn on, so that a panel that
    restricts none deals as before."""
    if not one_each:
        return [(reviewer, model) for reviewer in reviewers for model in allowed(reviewer, models)]
    paired = []
    for turn, reviewer in enumerate(reviewers):
        may = allowed(reviewer, models)
        dealt = [models[(turn + step) % len(models)] for step in range(len(models))]
        paired += [(reviewer, next(model for model in dealt if model in may))] if may else []
    return paired


def left_out(reviewers: Sequence[dict], models: Sequence[Model]) -> list[tuple[str, str]]:
    """The pairings of a remit and a model of `review.models` that the panel's `readers`
    leave out, as (reviewer id, reader), in the panel's order (Drug_Japan D44)."""
    return [(reviewer["id"], model.reader) for reviewer in reviewers for model in models
            if model not in allowed(reviewer, models)]  # fmt: skip


def one_file_each(models: Sequence[Model]) -> None:
    """Refuse two models whose readings would be one file: the second would be paid for and lost."""
    names: dict[str, str] = {}
    for model in models:
        clash = names.setdefault(reading_slug(model.reader), model.reader)
        if clash != model.reader:
            raise PlanError(
                f"{clash} and {model.reader} would be filed under one file name "
                f"({reading_slug(model.reader)}); list one of them"
            )


def make_plan(
    project: Project,
    *,
    round_number: int | None = None,
    one_each: bool = False,
    design: bool = False,
) -> Plan:
    """Every call a run of this round would make. Nothing is written and nothing is sent.
    With `design`, of a design round: the plan is what is read. Where a call is of a model that
    Ollama serves here, that Ollama is asked where its models run (`panel.ollama`)."""
    try:
        models = configured_models(project.paper)
    except ConfigError as exc:
        raise PlanError(str(exc)) from None
    if not models:
        raise PlanError(
            "paper.yaml lists no models to read the panel. Add, for example:\n\n"
            f"{EXAMPLE}\n\n`manuscript-guard review --providers` lists the providers"
        )
    one_file_each(models)
    number = next_round(project, design=design) if round_number is None else round_number
    if number < 1:
        raise PlanError("rounds are numbered from 1")
    path = design_panel_path(project, number) if design else panel_path(project, number)
    exists = path.exists()
    elsewhere = None if exists else panel_elsewhere(path.parent, number)
    if elsewhere:
        raise PlanError(f"{elsewhere.message}, so nothing is sent; {elsewhere.hint}")
    reviewers = tuple(_reviewers_of(path)) if exists else starter_panel(number, design=design)
    if not reviewers:
        where = path.relative_to(project.root).as_posix()
        raise PlanError(
            f"design round {number} has no panel, and only the first has a starter. Say who "
            f"reads the plan in this round by writing {where}; the reviewers of an earlier "
            "design panel can be copied into it"
            if design else
            f"round {number} has no panel, and only rounds 1 and 2 have a starter. Say who "
            f"reads the manuscript in this round by writing review/{path.name}; the "
            "reviewers of an earlier panel can be copied into it"
        )  # fmt: skip

    try:
        material = gather_design(project) if design else gather(project)
    except PromptError as exc:
        raise PlanError(str(exc)) from None

    review = project.paper.get("review")
    cap = review.get("max_output_tokens") if isinstance(review, dict) else None
    if cap is not None and (isinstance(cap, bool) or not isinstance(cap, int) or cap < 1):
        raise PlanError(
            "review.max_output_tokens in paper.yaml is a whole number of tokens; "
            f"{cap!r} is not one"
        )
    wait = review.get("timeout_seconds", TIMEOUT_SECONDS) if isinstance(review, dict) else (
        TIMEOUT_SECONDS)  # fmt: skip
    if isinstance(wait, bool) or not isinstance(wait, int) or wait < 1:
        raise PlanError(
            "review.timeout_seconds in paper.yaml is a whole number of seconds; "
            f"{wait!r} is not one"
        )
    paired = _pairs(reviewers, models, one_each)
    calls: list[Call] = []
    filed = 0
    for reviewer, model in paired:
        if _reading_path(project, number, reviewer["id"], model.reader, design=design).exists():
            filed += 1
            continue
        body = build_body(model, system_text(reviewer, design=design), material.user,
                          max_output_tokens=cap)  # fmt: skip
        calls.append(Call(reviewer["id"], model, body))
    if any(of_ollama(call.model) for call in calls):
        models = located(models)
        placed = {model.reader: model for model in models}
        calls = [replace(call, model=placed[call.model.reader]) for call in calls]

    return Plan(
        round=number,
        panel=path,
        panel_exists=exists,
        reviewers=reviewers,
        models=models,
        one_each=one_each,
        pairs=tuple((reviewer["id"], model.reader) for reviewer, model in paired),
        calls=tuple(calls),
        already_filed=filed,
        max_output_tokens=cap,
        material=material,
        design=design,
        excluded=tuple(left_out(reviewers, models)),
        timeout_seconds=wait,
    )


# ------------------------------------------------------------------------- saying what it is


def passed_on_calls(plan: Plan, provider) -> list[Call]:
    """The calls of this plan to `provider` that are known to leave this machine from there.

    Counted from the calls about to be made, not the models listed: a cloud model whose
    readings are on file, or that `--one-each` dealt no reviewer, sends nothing.
    """
    return [
        call for call in plan.calls if call.model.provider == provider and passed_on(call.model)
    ]


def passed_on_to(plan: Plan, provider) -> list[str]:
    """Whom the server of `provider` here passes this plan's calls on to, in words."""
    hosts = [passed_to(call.model) or "" for call in passed_on_calls(plan, provider)]
    return list(dict.fromkeys(map(whose, hosts)))


STAYS = "this machine; nothing leaves it unless the server there passes it on"
THIRD_PARTY = "a third party"


def where_it_goes(plan: Plan, provider) -> str:
    """Where a provider's calls go, as far as this tool can know it."""
    if not provider.local:
        return THIRD_PARTY
    calls = [call.model for call in plan.calls if call.model.provider == provider]
    #: What is said of some of the calls, before and after how many they are, with their models.
    apart: dict[tuple[str, str], list[Model]] = {}
    for model in calls:
        why = untold(model)
        if passed_on(model):
            on = f" leave this machine through {whose(passed_to(model) or '')}"
            apart.setdefault(("", on), []).append(model)
        elif why:
            stay = ("it is not known whether ", f" stay on this machine: {why}")
            apart.setdefault(stay, []).append(model)
    if not apart:
        return STAYS
    said = []
    for (before, after), models in apart.items():
        names = ", ".join(dict.fromkeys(model.name for model in models))
        some = f"{before}{len(models)} of these {len(calls)} calls ({names}){after}"
        every = f"{before}all {len(calls)}{after} ({names})"
        said.append(every if len(models) == len(calls) else some)
    if sum(map(len, apart.values())) < len(calls):
        said.append("the rest stay unless the server here passes them on")
    return "; ".join(said)


def where_one_goes(model: Model) -> str:
    """Where what `model` is sent goes, as far as this tool can know it."""
    why = untold(model)
    if passed_on(model):
        return f"leaves this machine through {whose(passed_to(model) or '')}"
    if why:
        return f"not known whether it stays on this machine: {why}"
    return STAYS if model.provider.local else THIRD_PARTY


#: What a person can do where Ollama has not said where a model runs, for each reason.
WAYS = {
    NO_ANSWER: "Start Ollama and ask again",
    SWITCHED_OFF: f"Unset {NO_OLLAMA} and ask again",
    NOT_LISTED: "`ollama list` gives the names it has",
    UNREADABLE: "`ollama show` says what a model is made from",
}


def _terms_lines(plan: Plan) -> list[str]:
    """The terms of who reads what the Ollama here passes on, or may for all that is known
    (Basile, 2026-12-27): of a model on this machine nobody has looked them up."""
    said: dict[str, None] = {}
    for model in (call.model for call in plan.calls):
        if not of_ollama(model) or not (passed_on(model) or untold(model)):
            continue
        terms = terms_for(model)
        lines = [f"  Terms of {passed_to(model)}: none are recorded here."]
        if terms is not None:
            lines = [
                f"  Terms of {terms['who']}, read on {terms['read']}, for a call passed on to it:",
                f"    kept: {terms['kept']}",
                f"    used to train models: {terms['trained']}",
                f"    {' '.join(page['url'] for page in terms['pages'])}",
            ]
        said["\n".join(lines)] = None
    return list(said)


def not_known(plan: Plan) -> str:
    """Why a run of this plan sends nothing until Ollama has said where each of its models runs,
    or "" where it has (Basile, 2026-12-27). With `--yes` nobody reads the statement, and an
    Ollama that does not answer could read no paper either."""
    named: dict[str, list[str]] = {}
    for call in plan.calls:
        why = untold(call.model)
        if why and call.model.name not in named.setdefault(why, []):
            named[why].append(call.model.name)
    said = []
    for why, models in named.items():
        names, what = ", ".join(models), "plan" if plan.design else "manuscript"
        them = "them" if len(models) > 1 else "it"
        reason = why.replace(" it", f" {names}", 1)
        said.append(f"{reason[0].upper()}{reason[1:]}, so it is not known whether the {what} would "
                    f"stay on this machine with {names}. {WAYS.get(why, 'Ask again')}, or take "
                    f"{them} out of review.models in paper.yaml.")  # fmt: skip
    return " ".join(said)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _columns(rows: Sequence[tuple[str, ...]], indent: str = "  ") -> list[str]:
    if not rows:
        return []
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        indent
        + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


def _headline(plan: Plan) -> str:
    reviewers = _plural(len(plan.reviewers), "reviewer")
    calls = _plural(len(plan.calls), "call")
    which = plan.name[0].upper() + plan.name[1:]
    if plan.one_each:
        return f"{which}: {reviewers}, one model each = {calls}"
    less = (f", less {_plural(len(plan.excluded), 'pairing')} the panel leaves out"
            if plan.excluded else "")  # fmt: skip
    return f"{which}: {reviewers} x {_plural(len(plan.models), 'model')}{less} = {calls}"


def _left_out_lines(plan: Plan) -> list[str]:
    """What the panel's `readers` keep from the run: each remit with the listed models it
    is not sent to, and each sent to no model (Drug_Japan D44)."""
    if not plan.excluded:
        return []
    kept: dict[str, list[str]] = {}
    for reviewer, reader in plan.excluded:
        kept.setdefault(reviewer, []).append(reader)
    lines = ["", "Left out by the panel, whose `readers` do not name them:"]
    for reviewer, readers in kept.items():
        what = ("every model listed: no model is asked"
                if len(readers) == len(plan.models) else ", ".join(readers))  # fmt: skip
        lines.append(f"  {reviewer}: {what}")
    return lines


def describe(plan: Plan, project: Project, environ: Mapping[str, str] | None = None) -> str:
    """What a run of this plan would send, to whom, in words an author can agree to."""
    lines = [_headline(plan)]
    if plan.already_filed:
        lines.append(
            f"  ({_plural(plan.already_filed, 'reading')} already on file and not asked for "
            "again)"
        )
    if not plan.one_each and len(plan.models) > 1:
        dealt = len(_pairs(plan.reviewers, plan.models, True))
        lines.append(
            f"  (--one-each would make {dealt}: one model per reviewer, dealt in turn)"
        )
    lines += _left_out_lines(plan)

    lines.append("")
    panel = plan.panel.relative_to(project.root).as_posix()
    if plan.panel_exists:
        lines.append(f"The panel is {panel}:")
    else:
        lines.append(
            f"There is no {panel}. A run writes this starter panel there, for you to edit:"
        )
    lines += _columns(
        [(reviewer["id"], str(reviewer.get("role") or "")) for reviewer in plan.reviewers]
    )

    size = max((len(call.body) for call in plan.calls), default=0)
    lines += [
        "",
        f"Each call sends about {size:,} bytes, roughly {size // CHARS_PER_TOKEN:,} tokens "
        f"at {CHARS_PER_TOKEN} characters a token. That is an estimate, and no price is "
        "built in:",
    ]
    lines += _columns([(sent.label, sent.note) for sent in plan.material.sent])
    lines.append(f"  from paper.yaml: {FROM_PAPER}")
    lines.append(f"  {FROM_PANEL}, from the panel")
    if plan.material.unrendered:
        count = plan.material.unrendered
        lines.append(
            f"  ({_plural(count, 'binding')} {'has' if count == 1 else 'have'} no value yet "
            "and would be sent as written)"
        )
    kept = NOT_SENT_DESIGN if plan.design else NOT_SENT
    lines += ["", f"Not sent: {', '.join(kept)}.", "", "Where it goes:"]

    rows = []
    for provider in dict.fromkeys(model.provider for model in plan.models):
        count = sum(1 for call in plan.calls if call.model.provider == provider)
        state = key_is_set(provider, environ)
        if state is None:
            key = "no key"
        elif state and not usable(provider, environ):
            key = f"key in {provider.key_env}: set, but not a key"
        else:
            key = f"key in {provider.key_env}: {'set' if state else 'unset'}"
        where = where_it_goes(plan, provider)
        rows.append((provider.name, provider.host, _plural(count, "call"), key, where))
    lines += _columns(rows)
    lines += _terms_lines(plan)

    return "\n".join([*lines, "", *reply_lines(plan)])


def reply_lines(plan: Plan) -> list[str]:
    """How long a reply may be, and how long it is waited for."""
    if plan.max_output_tokens:
        uncapped = [
            m.reader
            for m in plan.models
            if m.provider.api != ANTHROPIC and not m.provider.max_tokens_field
        ]
        lines = [
            f"Each reply is capped at {plan.max_output_tokens:,} tokens"
            + (
                f", except {', '.join(uncapped)}, which gets no cap: its endpoint documents "
                "no way to set one."
                if uncapped
                else "."
            )
        ]
    else:
        capped = [m.reader for m in plan.models if m.provider.api == ANTHROPIC]
        lines = [
            "No cap is set on a reply (review.max_output_tokens in paper.yaml sets one)"
            + (
                f", except {', '.join(capped)}: {ANTHROPIC_DEFAULT_MAX_TOKENS:,} tokens, "
                "because that API requires one."
                if capped
                else "."
            )
        ]
        lines += _windows(plan)
    return [*lines, _waited(plan.timeout_seconds)]


def _waited(seconds: int) -> str:
    """How long each call is waited for, and the key that sets it (an author's panel,
    2026-12-15)."""
    return (
        f"Each call is waited for up to {seconds:,} s, and not sent again after that "
        "(review.timeout_seconds in paper.yaml sets how long)."
    )


def _windows(plan: Plan) -> list[str]:
    """For each model Ollama runs here, with no cap set: that the prompt and the reply share
    its context window (`num_ctx`), and the prompt's estimated tokens, the largest of its
    calls at `CHARS_PER_TOKEN` characters a token. Nothing is asked of Ollama to say it
    (Drug_Japan D45: a prompt of about 25,800 tokens of a 49,152-token window, and the
    model's reasoning took the rest)."""
    lines = []
    for model in dict.fromkeys(call.model for call in plan.calls):
        if not in_context_window(model):
            continue
        size = max(len(call.body) for call in plan.calls if call.model == model)
        lines.append(
            f"{model.reader}: the prompt and the reply share the model's context window "
            f"(Ollama's num_ctx), and the prompt takes about {size // CHARS_PER_TOKEN:,} "
            "tokens of it; the reply, and any reasoning before it, has the rest."
        )
    return lines


def usable(provider, environ: Mapping[str, str] | None) -> bool:
    """Whether the key that is set could be sent: a run refuses one that could not."""
    try:
        read_key(provider, environ)
    except ConfigError:
        return False
    return True


def dry_run_dir(plan: Plan, project: Project) -> Path:
    under = project.path("build") / DRY_RUN_DIR[0]
    under = under / "design" if plan.design else under
    return under / f"round-{plan.round}" / DRY_RUN_DIR[1]


def write_dry_run(plan: Plan, project: Project) -> list[Path]:
    """Write each request body where the author can read it. Under `build/` and nowhere else.

    Bodies from an earlier dry run are removed first: left behind, they would read as part
    of this plan.
    """
    directory = dry_run_dir(plan, project)
    directory.mkdir(parents=True, exist_ok=True)
    for stale in (*directory.glob("*.json"), directory / AS_TEXT):
        stale.unlink(missing_ok=True)
    written = []
    for call in plan.calls:
        path = directory / f"{call.filename}.json"
        path.write_bytes(call.body)
        written.append(path)
    (directory / AS_TEXT).write_text(as_text(plan), encoding="utf-8", newline="\n")
    return written


def as_text(plan: Plan) -> str:
    """The same messages the bodies carry, laid out to be read rather than sent.

    A body is JSON, with every line break written as an escape. This is what it says: each
    reviewer's instructions, then the one message every reviewer and model is given.
    """
    parts = [
        f"What {plan.name} of the panel would be sent. The files beside this one "
        "are the request bodies, byte for byte; this is their text, for reading.",
    ]
    asked = {call.reviewer for call in plan.calls}
    for reviewer in plan.reviewers:
        if reviewer["id"] in asked:
            told = system_text(reviewer, design=plan.design).rstrip()
            parts += [f"{RULE} instructions to {reviewer['id']}", told]
    parts += [f"{RULE} the message every reviewer is given", plan.material.user.rstrip()]
    return "\n\n".join(parts) + "\n"


__all__ = [
    "WAYS",
    "AS_TEXT",
    "Call",
    "Plan",
    "PlanError",
    "not_known",
    "passed_on_to",
    "where_one_goes",
    "as_text",
    "allowed",
    "describe",
    "dry_run_dir",
    "left_out",
    "make_plan",
    "next_round",
    "reply_lines",
    "starter_panel",
    "unread",
    "usable",
    "where_it_goes",
    "write_dry_run",
]
