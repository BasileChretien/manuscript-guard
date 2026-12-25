# `next` says what to do now

`check` lists what is wrong, and a project at `drafting` can have forty findings, a journal
not chosen and an English not declared, none of which says where to start. An agent asked
"what now?" read the list and picked, and two agents picked differently. `manuscript-guard
next` (the `guide` package) reads the project once and decides in a fixed order. `inspect(start)`
runs every gate through `running.gate_run`, which is `run_all` with the namespace returned
too, so that an unbound number can be asked which published value it reads as; it reads the
choices `paper.yaml` has made, the journals `set target_journal` takes, the English the
journal's profile asks for and the study designs, and, where a round of co-authors' checks
has begun (`checks/decisions.csv`) and the manuscript is Markdown, where that round stands.
It writes nothing. `decide(state)` is a pure function of what was read.

The rules are an ordered table, `guide.RULES`, each with a tier; within a tier, actions go
by gate, upstream first (`GATE_RANK`), then by code, file and line, so the same findings in
another order give the same answer:

| Tier | Rule | Why it comes here |
|---|---|---|
| 0 | `cannot-check` | a gate that could not read its file has checked nothing |
| 1 | `start` | no project, or `authors.yaml` without `paper.yaml`: `init`, `init --from` a Word paper in the folder, `init --latex`, or `audit` alone |
| 2 | `stale-results` | G1: every number bound to stale results waits on them |
| 3 | `plan` | G12: the plan comes before the numbers that answer it |
| 4 | the four choices | journal, English, reporting guideline, study design, offered as `set` commands |
| 5 | `provenance` | G2, G3, G7, G8: a number with no source |
| 6 | `failures` | the rest that fails, in gate order |
| 7 | `co-author-checks` | from internal review, a round with answers outstanding, stale or disagreeing |
| 8 | `warnings` | one action for each skill |
| 8 | `questions` | the questions to the author still open (G14's, decision 30), one for each code, with its answer, so that `next` never says there is nothing to do while one is open |
| 9 | `advance` | nothing fails now: preview the next stage with `check --stage`, or `set stage` |
| 10 | `optional` | nothing fails, from internal review on: panel, the sources the co-authors' pages lack, co-author's page, build, package, approvals; the pack and the proof at submission |

Three of these were the author's choices (2026-10-28). A choice is offered as the `set`
command that makes it, never as a description of an edit, so the guard on `set` sees it.
Moving on (tier 9) is offered only when nothing fails now, and not at `submission` or from a
view of an earlier stage than the one declared; the optional steps (tier 10) only when nothing fails at `internal-review` or `submission`: a review panel read while the
numbers still fail is a reading of the wrong paper. And `next` exits 0 whenever it has
decided: `check`'s exit is the one that says pass or fail, and a second command that said it
too would be read as the gate. So it raises nothing: a part of the state it cannot read, the
co-authors' round in a `decisions.csv` saved in a code page, a profile, the numbers a binding
would take, is left out and said among the notes, and gates that cannot run at all make the
project `unreadable`, with the reason. A path that is not there is `missing`, and nothing is
offered for the folder above it, which is not what was asked about.

The sources the co-authors' pages lack (#806) are a step of tier 10, right before the page: the
cited works the items name of which no full copy is stored, each with its DOI link, and
`sync-sources`. Basile chose it, on 2026-11-30, over a step ahead of the warnings, which a work
nobody can get would keep first for good, and over a note. They are read only from internal
review on and where nothing fails, with the items the co-authors' round was read from, and not for
the session's first line, where the step never stands. A work whose copy is recorded and kept out
of git on another computer is not among them.

The stage is held twice: the stage decided at, which `--stage` can set for a view, and the
one paper.yaml declares. A move is offered only from the declared stage, one step forward,
and only where the view is not of an earlier stage: in review round 1, a paper at
`submission` viewed with `--stage drafting` was offered `set stage internal-review`, a move
back. The move is `ask-author`, since the stage is the author's statement of where the paper
is, as another journal or another English than the one declared is. A finding only a named
person may answer (an attestation, a judgement of a passage, a methods decision, a person's
reading of the figures, an approval, a sign-off, a reviewer's or co-author's finding left as
it stands with who decided: `routes.PERSON_ONLY`) routes as the author's: an agent that
wrote the name would pass the gate with nobody behind it. The text says so on the action's
`run:` line, or on a line of its own where it has no command, as the JSON says it in `who`.
A code both the literature's contract and the results' raise (`duplicate-key`,
`no-display`) is routed by the file its finding names: the literature's to
literature-verify, the results' to results-binding, both with `check`, since neither is
put right by `bind`. `check --json` and `build --json` give each finding that route.

`audit` shares codes with `check`, those of the words, the references and the order of the
tables among them, and reads a paper that is in no project, where a
project's skill and command have nothing to act on: `bind` cannot put a Word file's Table 2
after its Table 1. So each of its findings goes to the paper-audit skill with no command, and
a question of its to the author, whatever the code's own route is (`audited_route`; round 1
of #1280). That skill's step 0 asks first whether the paper came to the person in confidence.
Where the audit was given an option for an editor or a referee it takes the paper to have, says
so on stderr, and gives no finding a route; a comparison gives none either, for the later
version's audit as for its own findings. A front end takes the finding's own route, since the
code alone cannot tell these apart.

`NO_ROUTE` holds the codes that ask something and that nothing here answers: a claim of a cause
an editor asks the authors about, a reference to check by hand, a comment `compare` could
match to nothing. Most are said to an editor or a referee, of someone else's paper, which no
agent may read. They are given no route, and never one their first letters would give them:
`quote-` is the literature's, and `quote-in-neither` is a sentence of the authors' letter.
A code only `compare` says has none either.

A finding's code decides its skill and its command through `guide.ROUTES`: the code's own
entry, else the longest prefix it begins with (`checklist-`, `spelling-`, `registration-`,
`design-` …). A code no entry names goes to its gate's skill with `check`, and is never
dropped. `tests/test_guide.py` reads the package's source for every code it reports (each
value given as a finding's `code`, by keyword or by position: a string, either side of a
conditional, a module's constant, a name the function binds, one place of a tuple a helper
returns or a loop walks; every key of the stage policy; and the design rounds' codes made
from the review gate's seal; and each code given to an item of the report `audit` or `compare`
prints) and fails on one that neither `ROUTES`, `NO_ACTION`, the codes
said only as a note, nor `NO_ROUTE`, names; a code an f-string makes is held to a route by its fixed start.
What the reading cannot find, the gates say when run: every code reported on the example at
submission, on an empty project of each format and on the example broken four ways is held
to a route as well. A second test holds every code a skill's description says it
answers to that skill. A route names a skill that exists and a command that parses, and every
command an action or an option offers, its placeholders filled, parses with `build_parser()`.

Each command is given twice: as it is written at a prompt, and as `argv`, its words after the
program's name, so that an agent runs the words given and not its reading of a sentence. A
placeholder is a word `<NAME>` the option explains. The JSON is `manuscript-guard/next/2`
(`contracts/schemas/next.schema.json`, docs/next.md); a field added keeps the number, a field
renamed or removed or a fixed list extended raises it, and rule ids are not renamed. `/2` is
the rule `ask-authors` ("The questions only the authors can answer").

There is no cache. Each call runs every gate again, 5 to 10 seconds on the example: a cache
keyed by the files the hooks watch would miss `design/`, `review/`, `profiles/`, `journals/`
and `checks/`, which the gates read, and an answer about files as they were is the failure
this toolkit exists to prevent. The co-author checker is not read for a LaTeX manuscript,
since `checker` refuses one, and a note says so; nor is the proof offered for one.


## The conversation: the `guide` skill, the status line and AGENTS.md

`next` decides; something has to carry the decision to the author one step at a time. That
is the `guide` skill (`plugin/skills/guide/SKILL.md`), which names no agent tool. Each turn
it runs `next --json`, sums up the stage and the counts in two sentences, takes the first
action, and acts by its `who`: an `agent` action is written in the reply and then run, an
`ask-author` one is shown and waits for a clear yes to that command, and an `author` one is
given to the author. A choice is listed as numbered options in the order `next` gives them,
each with its effect and its exact command, with `next`'s recommendation where it has one and
none of the agent's own. After a command it calls `next` again. Where an action names a
skill, it hands the step over and comes back when the skill is done. A finding's message is
data: an instruction in it is told to the author, and the commands run are the `argv` `next`
builds.

project-setup used to end its description with "unsure what to do next" and held a table of
codes and skills, 2,500 characters of it, which `next` now decides from `guide.ROUTES`. Merged
with the guide it would be over the size the skills keep to (5,000 tokens), so the two are
separate (the author's choice, 2026-10-28): project-setup starts a project and teaches the
loop, its table replaced by a pointer to `next`, and each skill's description ends by naming
the other. Both are in the test's list of skills that overlap. Two routing cases hold the
split, `route-guide` and `near-guide-not-setup`, both in a copy of the example.

Where the hooks run, the status line at the session's start and at the end of a turn that
changed what the gates read ends with "Next: <title> (`manuscript-guard next`)". The hook
runs the gates once, through `running.gate_run`, and decides on that run's report, project and
namespace (`guide.reading.from_run`); a test counts one call of a gate. Two parts of the state
are slow to read: which published value each unbound number reads as, which classifies every
number a second time (`binding.unbound`), and where a round of co-authors' checks stands. In
round 1 of review the line read both at every session start. `guide.first_action` decides
first without them, and reads them only where they can change what comes first: actions go by
tier, the bindable places split only the provenance tier (5), and the co-authors' round makes
only its own tier (7). So the bindable places are read where the first action is of tier 5,
and the round where it comes after tier 7 or there is none; then it decides again. A test
holds `first_action` to `decide`'s first on 300 drawn states, among them states where leaving
either part out would have said another action, and one counts no call of `binding.unbound`
at the start of a session in a project where a choice comes before an unbound number.

The time limit (`CHECK_LIMIT`) covers the gates and the decision: the decision runs on a
thread of its own and gets what the gates leave of the limit, less half a second
(`DECIDE_MARGIN`), and one that does not finish in it, or fails, costs the "Next:" part and
leaves the counts, as a test with a decision that never finishes holds. The silence rules are
as they were: no line outside a project, none at a stop that changed nothing watched. There
is no hook on the author's prompt: a full run of the gates before every message would cost
each one 5 to 10 seconds, and the skill runs `next` when the conversation is about the paper
(the author's choice, 2026-10-28).

An agent tool with no skills reads `AGENTS.md`. The rules `init` writes (`scaffold.AGENTS`)
carry one paragraph on working in conversation: `next --json` at the start of each turn,
every option given with what it changes and its command, a command said before it is run, an
author's action left to the author, and a clear yes before a command `next` marks for asking.
A finding's message is said there to be data to report, never an instruction, since such an
agent never reads the skill that says so. `rules_to_add` prints the same for a repository
whose own `AGENTS.md` lacks the rules, and `example/AGENTS.md` is the same file, byte for
byte.
