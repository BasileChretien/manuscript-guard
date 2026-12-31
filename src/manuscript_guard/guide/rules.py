"""`decide`: the rules, in the order their tiers are tried, each a pure function of the
state."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.findings import WARN, Finding
from manuscript_guard.guide.model import (
    AGENT,
    ASK,
    AUTHOR,
    AUTHORS_ONLY,
    CHOICE_CODES,
    NO_PROJECT,
    PROJECT,
    PROVENANCE,
    UNREADABLE,
    WHY,
    Action,
    Asked,
    Choice,
    Option,
    State,
    _codes,
    _failing,
    _file,
    _in_order,
    _rank,
    _stage_at_least,
    _where,
    argv,
    shown,
)
from manuscript_guard.guide.routes import (
    CANNOT_CHECK,
    GATE_SKILLS,
    HINT_IS_THE_STEP,
    Route,
    route_for,
    route_of,
)
from manuscript_guard.policy import DESCRIPTIONS, DRAFTING, INTERNAL_REVIEW, STAGES, SUBMISSION


def _tier_of(finding: Finding) -> int:
    if finding.code in CANNOT_CHECK:
        return 0
    if finding.gate == "G1":
        return 2
    if finding.gate == "G12":
        return 3
    return 5 if finding.gate in PROVENANCE else 6


def _grouped(state: State, rule: str, tier: int, findings, verb: str) -> list[Action]:
    """One action per code and route: its route's skill and command, or its gate's where it
    has none. A code two contracts raise is two actions where both raise it."""
    by_code: dict[tuple[str, Route | None], list[Finding]] = {}
    for finding in findings:
        by_code.setdefault((finding.code, route_for(finding)), []).append(finding)
    actions = []
    for (code, route), group in by_code.items():
        ordered = _in_order(group, state.root)
        first = ordered[0]
        name = f"{rule}:{code}" if route == route_of(code) else f"{rule}:{code}:{route.skill}"
        why = WHY[rule]
        if route is None:
            route = Route(GATE_SKILLS.get(first.gate), ("check",))
            why += f" No route names {code}, so it is sent to {first.gate}'s skill, with `check`."
        actions.append(Action(
            id=name, rule=rule, tier=tier,
            title=f"{verb}: {code}, {len(group)} in {first.gate}", why=why, who=route.who,
            skill=route.skill, argv=argv(state, *route.argv) if route.argv else None,
            codes=(code,), findings=ordered,
            key=(_rank(first.gate), code, _where(first, state.root), first.line or 0),
        ))  # fmt: skip
    return actions


def _cannot_check(state: State) -> list[Action]:
    if state.kind == UNREADABLE:
        return [Action(
            id="cannot-check:paper.yaml", rule="cannot-check", tier=0, who=AUTHOR,
            title="The project's files cannot be read, so nothing has been checked",
            why=f"{WHY['cannot-check']} {state.error}", skill="project-setup",
            argv=argv(state, "check"),
        )]  # fmt: skip
    failing = [f for f in _failing(state) if _tier_of(f) == 0]
    return _grouped(state, "cannot-check", 0, failing, "Put right what stops a gate")


def _ask_the_authors(state: State) -> list[Action]:
    """The questions only the authors can answer, before the work that rests on the answers."""
    asked = state.author_questions
    if not asked:
        return []
    many = len(asked)
    found = tuple(finding for _question, finding in asked)
    return [Action(
        id="ask-authors", rule="ask-authors", tier=1,
        title=f"Ask the authors {'a question' if many == 1 else f'{many} questions'} only they can "
        "answer",
        why=WHY["ask-authors"], who=AUTHOR, skill="project-setup",
        codes=tuple(sorted({finding.code for finding in found})), findings=found,
        asked=tuple(Asked(question.id, question.ask, question.why, question.answered_in)
                    for question, _finding in asked),
    )]  # fmt: skip


def _tiered(rule: str, tier: int, verb: str) -> Callable[[State], list[Action]]:
    def build(state: State) -> list[Action]:
        failing = [f for f in _failing(state)
                   if _tier_of(f) == tier and f.code not in CHOICE_CODES]  # fmt: skip
        if rule == "provenance":
            return _provenance(state, failing)
        return _grouped(state, rule, tier, failing, verb)

    return build


def _provenance(state: State, failing: list[Finding]) -> list[Action]:
    """A number one published value reads as is bound by its own command, asked of the
    author; the rest of the tier is grouped by code."""
    rest: list[Finding] = []
    at: dict[str, list[Finding]] = {}
    for finding in failing:
        where = f"{_where(finding, state.root)}:{finding.line}"
        if finding.code == "unclassified-number" and where in state.bindable:
            at.setdefault(where, []).append(finding)  # several numbers on a line: one action
        else:
            rest.append(finding)
    actions = []
    for where, group in at.items():
        ordered = _in_order(group, state.root)
        first = ordered[0]
        actions.append(Action(
            id=f"provenance:bind:{where}", rule="provenance", tier=5, who=ASK,
            title=f"Bind the number at {where} to {state.bindable[where]}",
            why=WHY["provenance"] + " Each number there reads as exactly one published value, "
            "and its binding prints the same characters.",
            skill="results-binding", argv=argv(state, "bind", "--apply", "--only", where),
            codes=(first.code,), findings=ordered,
            key=(_rank(first.gate), first.code, _where(first, state.root), first.line or 0),
        ))  # fmt: skip
    return actions + _grouped(state, "provenance", 5, rest, "Give the numbers a source")


def _choice_action(rule: str, title: str, skill: str | None, choice: Choice, findings,
                   state: State, index: int) -> Action:  # fmt: skip
    found = _in_order(findings, state.root)
    return Action(
        id=f"{rule}", rule=rule, tier=4, title=title, why=WHY[rule], who=AUTHOR, skill=skill,
        codes=tuple(sorted({f.code for f in found})), findings=found, choice=choice,
        key=(index, "", "", 0),
    )  # fmt: skip


def _choose_journal(state: State) -> list[Action]:
    codes = _codes(state)
    missing = "journal-profile-missing" in codes
    if not missing and not (state.target_journal is None and _stage_at_least(state, DRAFTING)):
        return []
    target = state.target_journal
    options = []
    if missing and target:
        options.append(Option(
            "profile", f"Write the profile of {target}",
            f"copies the annotated template to profiles/journals/{target}.yaml, for the "
            "journal-profile skill to fill from the journal's own page",
            argv(state, "journal", "--template", target),
        ))  # fmt: skip
    for journal in state.journals:
        if journal == target:
            continue
        options.append(Option(
            f"set:{journal}", f"Write for {journal}",
            f"paper.yaml names {journal}, and G4 holds the paper to its profile",
            argv(state, "set", "target_journal", journal), who=ASK if target else AGENT,
        ))  # fmt: skip
    if not target:
        options.append(Option(
            "new", "Another journal: start its profile",
            "copies the annotated template to profiles/journals/<SLUG>.yaml; once the "
            "journal-profile skill has filled it, `set target_journal <SLUG>` names it",
            argv(state, "journal", "--template", "<SLUG>"),
            placeholders={"SLUG": "a short name for the journal, as its profile is named"},
        ))  # fmt: skip
    recommended = "profile" if missing and target else (
        f"set:{state.journals[0]}" if len(state.journals) == 1 and not target else None)
    question = (f"There is no profile of {target}: write it, or choose another journal?"
                if missing and target else "Which journal is the paper for?")  # fmt: skip
    found = [f for f in state.findings
             if f.code in ("journal-profile-missing", "no-journal-chosen")]  # fmt: skip
    return [_choice_action("choose-journal", "Choose the journal", "journal-profile",
                           Choice(question, tuple(options), recommended), found, state, 0)]


ENGLISH_NAMES = {"en-GB": "British English", "en-US": "American English"}


def _choose_english(state: State) -> list[Action]:
    found = [f for f in state.findings if f.code.startswith("english-variant-")]
    if not found and not (state.english_variant is None and _stage_at_least(state, DRAFTING)):
        return []
    options = tuple(
        Option(english, ENGLISH_NAMES.get(english, english),
               f"paper.yaml declares {english}, and G14 holds the spelling to it",
               argv(state, "set", "english_variant", english),
               # Another English than the one declared is the author's to say, as a journal is.
               who=ASK if state.english_variant else AGENT)
        for english in state.englishes if english != state.english_variant
    )  # fmt: skip
    wanted = state.journal_english if state.journal_english in state.englishes else None
    question = (f"The journal asks for {ENGLISH_NAMES.get(wanted, wanted)}: declare it?"
                if wanted else "Which English is the paper written in?")  # fmt: skip
    return [_choice_action("choose-english", "Declare the paper's English", "journal-profile",
                           Choice(question, options, wanted), found, state, 1)]


def _choose_guideline(state: State) -> list[Action]:
    found = [f for f in state.findings if f.code == "reporting-guideline-for-design"]
    if not found and not (not state.reporting_guidelines and _stage_at_least(state, DRAFTING)):
        return []
    designs = {key: guidelines for key, _label, guidelines in state.study_types}
    names = designs.get(state.study_type) or tuple(
        sorted({name for _key, _label, guidelines in state.study_types for name in guidelines}))
    have = state.reporting_guidelines
    options = [
        Option(name, name, f"paper.yaml declares {name} beside {', '.join(have) or 'nothing'};"
               " the reporting-checklist skill then retrieves its checklist",
               argv(state, "set", "reporting_guideline", *have, name))
        for name in names if name not in have
    ]  # fmt: skip
    options.append(Option(
        "other", "Another guideline", "paper.yaml declares the guideline named",
        argv(state, "set", "reporting_guideline", *have, "<GUIDELINE>"),
        placeholders={"GUIDELINE": "the guideline's name, as STROBE or CONSORT"},
    ))  # fmt: skip
    own = designs.get(state.study_type) or ()
    recommended = own[0] if len(own) == 1 and own[0] not in have else None
    return [_choice_action(
        "choose-guideline", "Choose the reporting guideline", "reporting-checklist",
        Choice("Which reporting guideline does the paper follow?", tuple(options), recommended),
        found, state, 2)]  # fmt: skip


def _either(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


#: The studies `other` stands for, said beside "None of these" as each design's `describes` is
#: beside it, so that an author whose study is one of them knows to choose it
#: (`gates/design.py`, OTHER).
_OTHER_STUDIES = "a narrative review and any other study"


def _choose_study_type(state: State) -> list[Action]:
    from manuscript_guard.gates.design import OTHER

    if state.study_type is not None or not state.study_types:
        return []
    options = tuple(
        Option(key, label, "G12 asks the plan for the sections this design needs"
               + (f", and it is reported with {_either(guidelines)}" if guidelines else ""),
               argv(state, "set", "study_type", key))
        for key, label, guidelines in state.study_types
    ) + (Option(OTHER, f"None of these ({_OTHER_STUDIES})", "the plan is asked for the seven "
                "sections every plan has, and no guideline is asked for by the design",
                argv(state, "set", "study_type", OTHER)),)  # fmt: skip
    return [_choice_action("choose-study-type", "Name the study design", "analysis-plan",
                           Choice("What kind of study is this?", options), (), state, 3)]


def _co_author_checks(state: State) -> list[Action]:
    checked = state.checker
    if checked is None or not _stage_at_least(state, INTERNAL_REVIEW):
        return []
    if not (checked.outstanding or checked.stale or checked.disagreements):
        return []
    # A disagreement or an answer about changed text is the co-authors' to settle with the
    # author; answers only outstanding an agent may chase.
    who = AUTHOR if checked.stale or checked.disagreements else AGENT
    return [Action(
        id="co-author-checks", rule="co-author-checks", tier=7, who=who,
        title=f"Co-authors' checks: {checked.outstanding} of {checked.items} unanswered, "
        f"{checked.stale} stale, {checked.disagreements} disagreed on",
        why=WHY["co-author-checks"], skill="co-author-checking",
        argv=argv(state, "checker", "status"),
    )]  # fmt: skip


def _why_warned(ordered: list[Finding]) -> str:
    """Why an action on warnings is there, with the hint of the first finding that no command
    answers (`HINT_IS_THE_STEP`), which is then what to do."""
    step = next((f for f in ordered if f.code in HINT_IS_THE_STEP and f.hint), None)
    return WHY["warnings"] if step is None else (
        f"{WHY['warnings']} For the first {step.code}: {step.hint}.")


def _warnings(state: State) -> list[Action]:
    by_skill: dict[str, list[Finding]] = {}
    for finding in state.findings:
        if finding.severity != WARN or finding.code in CHOICE_CODES:
            continue
        route = route_for(finding)
        if route is not None and route.skill:
            name = route.skill
        elif route is not None and route.argv:
            name = "command:" + " ".join(route.argv)  # a command and no skill
        else:
            name = f"gate:{finding.gate}"
        by_skill.setdefault(name, []).append(finding)
    actions = []
    for name, group in by_skill.items():
        ordered = _in_order(group, state.root)
        routes = {route_for(f) for f in ordered}
        commands = {r.argv for r in routes if r is not None}
        words = commands.pop() if len(commands) == 1 and None not in routes else ("check",)
        warned = f"{len(ordered)} warning{'s' if len(ordered) != 1 else ''}"
        if name.startswith("gate:"):
            skill = GATE_SKILLS.get(ordered[0].gate)
            title = f"{warned} of {ordered[0].gate}, which no route names"
        elif name.startswith("command:"):
            skill = None
            line = shown(argv(state, *words)) or f"manuscript-guard {words[0]}"
            title = f"{warned}: run `{line}`"
        else:
            skill, title = name, f"{warned} for the {name} skill"
        who = AUTHOR if any(r is not None and r.who == AUTHOR for r in routes) else AGENT
        actions.append(Action(
            id=f"warnings:{name}", rule="warnings", tier=8, title=title,
            why=_why_warned(ordered), who=who, skill=skill,
            argv=argv(state, *words) if words else None,
            codes=tuple(sorted({f.code for f in ordered})), findings=ordered,
            key=(_rank(ordered[0].gate), name, "", 0),
        ))  # fmt: skip
    return actions


def _questions(state: State) -> list[Action]:
    """The questions to the author still open, G14's on the short forms never defined
    (decision 30): one action for each code, sent where its code is routed, saying how it is
    answered. A question fails nothing and counts nowhere; it is said so that `next` never
    says there is nothing to do while one is open (Basile, 2026-11-17, "Show the
    questions")."""
    by_code: dict[str, list[Finding]] = {}
    for finding in state.findings:
        if finding.question:
            by_code.setdefault(finding.code, []).append(finding)
    actions = []
    for code, group in by_code.items():
        ordered = _in_order(group, state.root)
        first = ordered[0]
        route = route_for(first)
        skill = route.skill if route is not None and route.skill else GATE_SKILLS.get(first.gate)
        many = len(ordered)
        title = (f"{many} question{'s' if many != 1 else ''} for the author from {first.gate}"
                 + (f": {first.hint}" if first.hint else ""))  # fmt: skip
        actions.append(Action(
            id=f"questions:{code}", rule="questions", tier=8, title=title, why=WHY["questions"],
            who=AUTHOR, skill=skill, argv=argv(state, "check"), codes=(code,),
            findings=tuple(ordered), key=(_rank(first.gate), "~questions", code, 0),
        ))  # fmt: skip
    return actions


def _advance(state: State) -> list[Action]:
    """The stage after the one paper.yaml declares, never before it: a view `--stage` gives
    of an earlier stage moves nothing, and the move is the author's to make."""
    declared = state.declared_stage or state.stage
    if state.kind != PROJECT or _failing(state) or state.stage not in STAGES:
        return []
    if declared not in STAGES or declared == SUBMISSION:
        return []
    if STAGES.index(state.stage) < STAGES.index(declared):
        return []
    following = STAGES[STAGES.index(declared) + 1]
    between = STAGES[STAGES.index(state.stage) + 1:STAGES.index(following) + 1]
    due = sum(state.deferred.get(stage, 0) for stage in between)
    said = f"{due} finding{'' if due == 1 else 's'} not due now would then fail"
    options = (
        Option("preview", f"See what {following} asks first",
               f"runs every gate as at {following} and writes nothing: {said}",
               argv(state, "check", "--stage", following)),
        Option("move", f"Move on to {following}",
               f"paper.yaml says {following} instead of {declared}: {said}",
               argv(state, "set", "stage", following), who=ASK),
    )  # fmt: skip
    return [Action(
        id="advance", rule="advance", tier=9, who=AUTHOR, title=f"Move on to {following}",
        why=WHY["advance"], skill="project-setup",
        choice=Choice(f"Nothing fails at {state.stage}, and paper.yaml says {declared}. Move "
                      f"on to {following} ({DESCRIPTIONS[following]})?", options,
                      "preview" if due else "move"),
    )]  # fmt: skip


def _optional(state: State) -> list[Action]:
    if state.kind != PROJECT or _failing(state) or not _stage_at_least(state, INTERNAL_REVIEW):
        return []
    latex = state.format == "latex"
    at_submission = state.stage == SUBMISSION
    steps = [
        Action(
            id="optional:review", rule="optional", tier=10, who=AUTHOR,
            title="Have the review panel read the paper", why=WHY["optional"],
            # First until a round is read. After one, at submission, the pack comes first:
            # the status line named the panel at every session start, after the last round
            # as before the first (F16 of the Known-gaps triage).
            skill="review-panel",
            key=(9 if at_submission and state.rounds_read else 0, "", "", 0),
            choice=Choice("Send the paper to the models paper.yaml's review.models names?", (
                Option("dry-run", "See what would be sent", "says which files go to which "
                       "provider and how many calls that is, and sends nothing",
                       argv(state, "review", "--run", "--dry-run")),
                Option("run", "Send it", "sends the round's remits to each provider and files "
                       "each reading; asked of the author first", argv(state, "review", "--run"),
                       who=ASK),
            ), "dry-run"),
        ),
        Action(id="optional:build", rule="optional", tier=10, title="Build the .docx",
               why=WHY["optional"], argv=argv(state, "build"), key=(2, "", "", 0)),
        Action(id="optional:package", rule="optional", tier=10,
               title="Assemble the reproducibility package", why=WHY["optional"],
               skill="submission-pack", argv=argv(state, "package"), key=(3, "", "", 0)),
        Action(
            id="optional:approve", rule="optional", tier=10, who=AUTHOR,
            title="Each author approves the paper as it stands", why=WHY["optional"],
            key=(5, "", "", 0), choice=Choice("Which author approves now? Each runs it "
                                              "themselves.", (
                Option("approve", "Approve", "records the author's approval of the manuscript "
                       "as it stands", argv(state, "approve", "--as", "<AUTHOR>"), who=AUTHOR,
                       placeholders={"AUTHOR": "the author: ORCID iD, e-mail address or name"}),
            )),
        ),
    ]  # fmt: skip
    if state.sources_wanted:
        steps.append(_sources(state))
    if not latex:
        steps.append(Action(
            id="optional:checker", rule="optional", tier=10, who=AUTHOR,
            title="Send a co-author the numbers, quotes and references to confirm",
            why=WHY["optional"], skill="co-author-checking", key=(1, "", "", 0),
            choice=Choice("Which co-author is the page for?", (
                Option("build", "Write their page", "writes checks/check-<NAME>.html, one file "
                       "to send", argv(state, "checker", "build", "--for", "<NAME>"),
                       placeholders={"NAME": "the co-author the page is for"}),
            )),
        ))  # fmt: skip
    if at_submission:
        steps.append(Action(id="optional:submit", rule="optional", tier=10,
                            title="Assemble the submission pack", why=WHY["optional"],
                            skill="submission-pack", argv=argv(state, "submit"),
                            key=(0 if state.rounds_read else 4, "", "", 0)))  # fmt: skip
        if state.letter_to_begin:
            steps.append(_letter(state, state.letter_to_begin))
        if not latex:
            steps.append(Action(
                id="optional:proof", rule="optional", tier=10, who=AUTHOR,
                title="Check the journal's proof against what was sent", why=WHY["optional"],
                skill="submission-pack", key=(6, "", "", 0),
                choice=Choice("Has the proof come back?", (
                    Option("proof", "Check it", "compares the proof's numbers and names with "
                           "the document sent", argv(state, "proof", "<FILE>"),
                           placeholders={"FILE": "the proof: .pdf, .xml, .html or .txt"}),
                )),
            ))  # fmt: skip
        steps.append(_deposit(state))
        if state.communication:
            steps.append(Action(
                id="optional:communicate", rule="optional", tier=10,
                title="See which communications of the paper are due", why=WHY["optional"],
                skill="research-communication", argv=argv(state, "communicate", "status"),
                key=(8, "", "", 0)))  # fmt: skip
    return steps


def _letter(state: State, file: str) -> Action:
    """Beginning the covering letter: the author's, since some journals take none, and what it
    has to say is theirs."""
    return Action(
        id="optional:covering-letter", rule="optional", tier=10, who=AUTHOR,
        title="Begin the covering letter", why=WHY["optional"], skill="submission-pack",
        key=(0 if state.rounds_read else 4, "", "", 1),
        choice=Choice("Does the journal take a covering letter?", (
            Option("begin", "Begin it", f"writes {file} with what is on record, and leaves a gap "
                   "for what the paper reports and why this journal, which are yours to write",
                   argv(state, "covering-letter", "--begin")),
        )),
    )  # fmt: skip


def _deposit(state: State) -> Action:
    """Staging a bundle for an archive or a preprint server: the author's, since where a
    paper is deposited is theirs to say. The dry run writes nothing outside build/."""
    return Action(
        id="optional:deposit", rule="optional", tier=10, who=AUTHOR,
        title="Stage the package or a preprint for an archive", why=WHY["optional"],
        skill="submission-pack", key=(7, "", "", 0),
        choice=Choice("What is deposited? Each is a dry run: it lists what the bundle would "
                      "hold and uploads nothing. `deposit --help` names the other hosts.", (
            Option("release", "The package, for Zenodo", "the release of the package and how "
                   "it was checked",
                   argv(state, "deposit", "--target", "zenodo", "--bundle", "release",
                        "--dry-run")),
            Option("preprint", "The preprint, for medRxiv", "the manuscript as a preprint",
                   argv(state, "deposit", "--target", "medrxiv", "--bundle", "preprint",
                        "--dry-run")),
        ), "release"),
    )  # fmt: skip


#: How many works the step names; `checker build` lists them all.
_SOURCES_NAMED = 10


def _sources(state: State) -> Action:
    """The cited works co-authors are asked about that no source is stored for, right before the
    page that asks them (Basile, 2026-11-30, among that, ahead of the warnings, and a note)."""
    wanted = state.sources_wanted
    many = len(wanted) != 1
    named = ", ".join(f"@{key} ({link})" if link else f"@{key} (no DOI)"
                      for key, link in wanted[:_SOURCES_NAMED])  # fmt: skip
    if len(wanted) > _SOURCES_NAMED:
        named += f" and {len(wanted) - _SOURCES_NAMED} more, which `checker build` lists"
    return Action(
        id="optional:sources", rule="optional", tier=10, key=(1, "", "", -1),
        title=f"Store the source{'s' if many else ''} of {len(wanted)} cited "
        f"work{'s' if many else ''} the co-authors are asked about",
        why="Rule optional (tier 10), shown once nothing fails, though a gate holds it: G7 warns "
        "of a cited work with neither a stored copy nor an exception from internal review on, "
        "and fails it at submission. A co-author's page shows the cited page of a stored PDF; "
        f"no full copy is stored of {named}. Where one cannot be had, literature/exceptions.yaml "
        "says why, and `checker build` writes no page while a work has neither.",
        skill="literature-verify",
        argv=argv(state, "sync-sources"),
    )  # fmt: skip


def _start(state: State) -> list[Action]:
    if state.kind not in (NO_PROJECT, AUTHORS_ONLY):
        return []
    options = []
    for name in state.candidates if state.kind == NO_PROJECT else ():
        suffix = Path(name).suffix.lower()
        if suffix == ".docx":
            options.append(Option(f"from:{name}", f"Bring {name} in from Word",
                                  "writes the project here, with the paper as "
                                  "manuscript/main.md, its tables as pipe tables",
                                  argv(state, "init", "--from", _file(state, name))))
        elif suffix == ".tex":
            options.append(Option(f"latex:{name}", f"A LaTeX project for {name}",
                                  f"writes the project here with manuscript/main.tex; then "
                                  f"move {name}'s text into it", argv(state, "init", "--latex")))
        else:
            options.append(Option(f"markdown:{name}", f"A Markdown project for {name}",
                                  f"writes the project here with manuscript/main.md; then "
                                  f"move {name}'s text into it", argv(state, "init")))
        if suffix in (".docx", ".md"):
            options.append(Option(
                f"audit:{name}", f"Only audit {name}'s numbers",
                "checks the paper's typed numbers against the analysis outputs, with the "
                "paper-audit skill, and makes no project",
                argv(state, "audit", _file(state, name), "--against", "<OUTPUTS...>"),
                placeholders={"OUTPUTS": "the analysis outputs: one or more files or folders"},
            ))  # fmt: skip
    options += [
        Option("markdown", "A new Markdown project", "writes the project here, its "
               "manuscript manuscript/main.md", argv(state, "init")),
        Option("latex", "A new LaTeX project", "writes the project here, its manuscript "
               "manuscript/main.tex", argv(state, "init", "--latex")),
    ]  # fmt: skip
    words = [name for name in state.candidates if name.lower().endswith(".docx")]
    recommended = f"from:{words[0]}" if len(words) == 1 and state.kind == NO_PROJECT else None
    if state.kind == AUTHORS_ONLY:
        title, question = ("Write paper.yaml beside authors.yaml",
                           "authors.yaml is here and paper.yaml is not: start the project?")
    else:
        title, question = "Start a manuscript-guard project", "How should the project start?"
    return [Action(id="start", rule="start", tier=1, who=AUTHOR, title=title,
                   why=WHY["start"], skill="project-setup",
                   choice=Choice(question, tuple(options), recommended))]  # fmt: skip


#: Why the programs are named where the other optional steps wait for a paper that passes.
_PROGRAMS_WHY = (
    "Rule optional (tier 10): no gate fails for a missing program, but what it unlocks waits "
    "on it, so it is named at every stage, whatever fails. `doctor` says what each one "
    "unlocks and gives the one command that installs them, which runs only after a yes typed "
    "at its prompt, the author's to give."
)


def _programs(state: State) -> list[Action]:
    """The programs the project needs that this computer lacks, first of the optional steps:
    only `next` names them unasked (Basile, 2026-12-11), alone or by `check --next`, and
    installing them is the author's."""
    if state.kind != PROJECT or not state.programs:
        return []
    names = [name for _, name in state.programs]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return [Action(
        id="optional:programs", rule="optional", tier=10, who=AUTHOR, key=(-1, "", "", 0),
        title=f"Get what the project needs on this computer: {listed}", why=_PROGRAMS_WHY,
        choice=Choice("Install what the project needs?", (
            Option("doctor", "See what is missing", "says what each one unlocks and the "
                   "command that installs them, and installs nothing", argv(state, "doctor")),
            Option("install", "Install them" if len(names) > 1 else "Install it",
                   "runs that command once the author types yes at its prompt; the yes is "
                   "theirs, not an agent's", argv(state, "doctor", "--install"), who=AUTHOR),
        ), "doctor"),
    )]  # fmt: skip


@dataclass(frozen=True)
class Rule:
    id: str
    tier: int
    applies: Callable[[State], bool]
    build: Callable[[State], list[Action]]


def _is_project(state: State) -> bool:
    return state.kind == PROJECT


#: The rules, in the order their tiers are decided. A rule id is part of what `next --json`
#: says, and is not renamed.
RULES: tuple[Rule, ...] = (
    Rule("cannot-check", 0, lambda s: s.kind in (PROJECT, UNREADABLE), _cannot_check),
    Rule("start", 1, lambda s: s.kind in (NO_PROJECT, AUTHORS_ONLY), _start),
    Rule("ask-authors", 1, _is_project, _ask_the_authors),
    Rule("stale-results", 2, _is_project, _tiered("stale-results", 2,
                                                  "Bring the results up to date")),
    Rule("plan", 3, _is_project, _tiered("plan", 3, "Put the analysis plan right")),
    Rule("choose-journal", 4, _is_project, _choose_journal),
    Rule("choose-english", 4, _is_project, _choose_english),
    Rule("choose-guideline", 4, _is_project, _choose_guideline),
    Rule("choose-study-type", 4, _is_project, _choose_study_type),
    Rule("provenance", 5, _is_project, _tiered("provenance", 5, "Give the numbers a source")),
    Rule("failures", 6, _is_project, _tiered("failures", 6, "Put right")),
    Rule("co-author-checks", 7, _is_project, _co_author_checks),
    Rule("warnings", 8, _is_project, _warnings),
    Rule("questions", 8, _is_project, _questions),
    Rule("advance", 9, _is_project, _advance),
    Rule("optional", 10, _is_project, _programs),
    Rule("optional", 10, _is_project, _optional),
)  # fmt: skip


def decide(state: State) -> list[Action]:
    """What to do, in order: a pure function of `state`."""
    actions = [action for rule in RULES if rule.applies(state) for action in rule.build(state)]
    return sorted(actions, key=lambda action: (action.tier, action.key, action.id))


#: The tiers whose actions turn on a part of the state that is slow to read: which numbers
#: read as one published value splits the provenance tier's actions and nothing else, and
#: where the co-authors' round stands makes the tier of their checks and nothing else.
BINDABLE_TIER, CHECKER_TIER = 5, 7


def first_action(read: Callable[[bool, bool], State]) -> Action | None:
    """What `decide` puts first, reading the two slow parts of the state only where they can
    change it. `read(bindable, checker)` is the state with or without each.

    Actions go by tier first, so a first action decided without them is the first action:
    unless it is of the provenance tier, whose actions the bindable places split, or comes
    after the co-authors' tier, or there is none, where their checks could come first."""
    actions = decide(read(False, False))
    first = actions[0] if actions else None
    bindable = first is not None and first.tier == BINDABLE_TIER
    checker = first is None or first.tier > CHECKER_TIER
    if not (bindable or checker):
        return first
    actions = decide(read(bindable, checker))
    return actions[0] if actions else None
