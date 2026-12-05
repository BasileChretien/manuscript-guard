# One set of plan questions, answered before the data or quoted from a draft

Designed 2026-11-25, not built. In the same conversation as the section above, the other
answer was a plan builder: the analysis plan asked of an author who has never written one, in
words they understand, with neither a terminal nor an agent. Basile agreed, warned that it is
hard to make well, and added that it "could also be used as a checker for those who already
have a v1 paper". This section is that design. Nothing here is built before Basile says to
start.

**Basile's answers** (question boxes, 2026-11-25; each the recommendation):

| Question | Answer |
|---|---|
| 1. An open item ("not decided yet") | a warning at every stage, as `plan-section-empty` is |
| 2. Usual answers shown | where a section's source lists them, as that source's list, cited |
| 3. A written paper's plan questions | asked whenever `audit --design` names a design |
| 4. A plan from a written paper | also written by `plan write --after-results` into a project brought in from Word, headed as written after the results |
| 5. Helping an author name the design | a sentence beside each option now; a series of questions only if authors watched using the page still choose the wrong design |

## What exists

- `REQUIRED` in `gates/design.py` names the seven sections every plan has (question, design,
  population, exposure, outcome, analysis, deviations), each by the pattern its heading is
  matched by. `data/study_types.yaml` adds, for each of seven designs, the sections a plan of
  that design states (a cohort study's time zero and follow-up, confounding, missing data and
  sensitivity analyses; a trial's estimand, sample size, randomisation, missing data,
  sensitivity and interim analyses), each with what it has to say and the guideline item it
  comes from, read on a stated date.
- G12 holds `design/plan.md` to those sections (`plan-section-missing`, `plan-section-empty`),
  which warn at every stage, as "The design gate warns and never blocks" (above) decided.
  Several of G12's other checks (among them the registration, the controls, the held-out data,
  the data sources and the reviews of the design) have findings that fail from one stage or
  another, as `policy.py` and those checks set them. The plan is held to what came after it: `plan-changed-after-results`, the `planned-result-…` findings and
  the registration's outcomes (`registration-…`).
- `next` asks for the design first (`choose-study-type`), and the analysis-plan skill puts the
  sections to the author through an agent.
- `audit` asks no question of a plan. Its `--design` takes `observational` or `trial`, for the
  causal words and the baseline tables.

What is missing: questions a newcomer can answer, the designs newcomers write most, a way to
answer with neither a terminal nor an agent, and a way to put the same questions to a paper
already written.

## The rules

1. **One list of questions.** The seven sections of `REQUIRED` move into the file beside the
   designs' own, so that `check`, `audit`, a new `plan` command, the page and the skill all
   read one list. Each section gains two fields: `ask`, the question in plain words ("How will
   you handle people with missing values?"), and `explain`, a sentence or two on why a reader
   needs the answer. Both are the project's words, citing the section's item, and quote no
   guideline whose page gives no licence, as the file already requires.
2. **Two ways to answer.** Before the data, an answer is text, written under the section's
   heading in `design/plan.md`. For a paper already written, an answer is a quote: the sentence
   of the paper that answers the question, held to be in the paper as a reporting checklist's
   quote is.
3. **The tool asks and records; it chooses nothing.** It proposes no test, no model, no
   adjustment set and no way of handling missing data. Where a section's own source lists the
   usual answers, they may be shown as that source's list, cited (answer 2); otherwise the
   answer is the author's text.
4. **"Not decided yet" is an answer.** It names who is to decide, a role or a person the author
   names, and is kept as an open item rather than left as an empty heading: a warning at every
   stage, as `plan-section-empty` is (answer 1).
5. **A plan made from a written paper says when it was made.** Its answers are quotes, it is
   headed as written after the results, and nothing in it reads as a preregistration.

## Asking a paper already written

- `audit --design` takes each design of `study_types.yaml` as well as `observational` and
  `trial`; each design says in the file which of the two it implies for the checks that read
  them (a cohort study is observational).
- Whenever `--design` names a design of the file (answer 3), a section "Questions of the plan"
  asks the design's questions of the Methods. `observational` names none and asks nothing;
  `trial` is one, so an audit run with `--design trial` today gains the section. Each section of
  the file gains a third field, `finds`: what a sentence answering it is matched by, apart from
  `heading`, since a sentence is not a heading. Where sentences match, the first three are
  offered as candidates with their places; where none does, the question is said to be
  unanswered: "No sentence of the Methods says how missing values were handled. A reviewer will
  ask." It is a question for the author, and `--strict` does not count it.
- A section's `finds` is measured on the corpus before it offers candidates. A pattern as broad
  as "analysis" can match many sentences of a Methods section; a section whose first candidate
  is the answer in fewer than half of the corpus's papers offers none, and its question stands
  alone. A candidate is judged as the corpus's findings are, by two judges, which is a verdict
  of a new kind for the corpus's ledger: the candidate is the answer, or it is not.
- The page shows the same section, with each candidate as a choice and a box for another
  sentence. The quotes chosen are saved as an answers file (below), which `audit` reads back
  with `--plan-answers FILE` and holds to the paper.

## Answering before the data

- Two commands, neither of which waits for a person, so that an agent can drive them and a
  script can run them: `manuscript-guard plan questions [--design T] [--json]` prints the
  questions, and `manuscript-guard plan write ANSWERS` writes `design/plan.md` from an answers
  file. `plan write` refuses where `design/plan.md` has text under any heading, rather than
  merge into an author's plan. `plan write --after-results` takes an answers file of quotes
  and writes its plan headed as written after the results, for a project brought in from
  Word (answer 4).
- The answers file (`manuscript-guard/plan-answers/1`) names the design and, for each
  section's id, one of: `text`; `quote`, with its place in the paper; or `open`, with `who` and
  a note.
- The skill asks from the command. The analysis-plan skill reads `plan questions --json`
  rather than its own copy of the sections, the list in its `SKILL.md` and
  `references/study-designs.md`, so that the skill, the page and the command ask the same
  questions in the same words.
- The page. A form, one question at a time, run in the browser as the audit page is, with
  nothing uploaded. It saves `plan.md`, the answers file and a PDF of the plan, made by the
  writer that makes the audit's PDF, with the SHA-256 of `plan.md` printed on it.
- The date. A plan is worth as much as the proof that it came before the results, and a file
  made in a browser proves nothing about when. The PDF says so, and the page and `plan write`
  say what does: a registration at OSF, which is free, public and dated, and which G12 already
  looks up; or a commit pushed before the analysis is run. A project's own rule, the plan frozen
  when the first results are written, is unchanged.

## New designs

Cross-sectional studies (STROBE), case reports (CARE), case series, diagnostic accuracy studies
(STARD 2015) and qualitative studies (SRQR, COREQ). Each section of each is read from its
guideline's own page on the day of its pull request, as the file requires, and
`choose-study-type` offers the design. STROBE, STARD 2015, CARE 2013 (since 2026-11-27),
PROCESS 2023 and SRQR 2014 (both since 2026-11-28) and COREQ (since 2026-11-29) have recipes.
A case series here is a descriptive series
of patients, not the self-controlled case series, which `self-controlled` already covers
(labelled "self-controlled design (case series or case-crossover)"); its label,
"descriptive case series", says so. No guideline is written for case series in every
field, so G5 takes PROCESS 2023, written for surgical case series, or Kempen 2011, for
uncontrolled case series, and its sections cite PROCESS 2023 (Basile, 2026-11-27).

A qualitative study is one design, `qualitative`, whether its data come from interviews,
focus groups, observation or documents. G5 takes SRQR (O'Brien et al., Acad Med 2014),
written for qualitative research of any kind, or COREQ (Tong et al., Int J Qual Health Care
2007), for interviews and focus groups, and its six sections cite SRQR's items with COREQ's
beside them (Basile, 2026-11-28). Neither paper states a licence, so both are cited by
item: SRQR's items were read in its supplement, whose every page says the Association of
American Medical Colleges holds its copyright, and COREQ's in the checklist EQUATOR links
to. Each has its recipe, in a pull request of its own (Basile, 2026-11-28): `SRQR-2014` reads
SRQR's items from that supplement, and `COREQ` COREQ's from that checklist. The sections'
heading words were taken from the Methods headings of 171
open-access qualitative protocols and studies at Europe PMC, gathered before the patterns
were written, and kept narrow, as #853's three rounds on the case series' comparison
taught: a heading they miss names its section exactly.

`gates/design.py` named cross-sectional surveys, case series and reports, and qualitative
studies among the studies `other` covers; the first of them is a design of its own since
#801, and case reports since 2026-11-27, their plans not asked for an analysis or
deviations, which a case report has no use for (`not_asked`; Basile, 2026-11-27), and
descriptive case series since 2026-11-28, whose plans are asked for all seven (Basile,
2026-11-27), and qualitative studies since 2026-11-28, whose plans are not asked for an
exposure, an outcome or an analysis (`not_asked`; Basile, 2026-11-28): a qualitative study
compares nothing, names no main outcome and fits no model, and its analysis is asked for as
its analytic approach, so a plan that holds one is not asked for the feasibility results a
model's analysis is. `other` stays, for a narrative review and the rest. A project that chose `other` keeps it: nothing writes to its `paper.yaml`, and the author
may `set study_type` to a new design.

`choose-study-type` also gains a sentence beside each option saying what makes a study that
design, in the project's words, so that an author who does not know the name can recognise
the study (answer 5).

## How we will know it works

- `finds` reads text: its pull request runs the corpus gate, and each section's candidates are
  judged for the threshold above.
- `tests/generated.py` draws Methods with each section's answer present, reworded, moved and
  removed; `tests/readings.py` gains the audit's plan questions as a reading; a property holds
  that a question is said to be unanswered exactly where its answer is gone; and a broken
  `finds` is added to `BROKEN` and `CHANGED` and fails under a dozen seeds.
- `tests/test_corruption.py` holds a paper whose sentence on missing data is cut, which the
  audit must say is unanswered.
- Moving `REQUIRED` into the file must change nothing G12 reports. The `check` reading of
  `tests/readings.py` draws no plan today: the plan it checks is the one `init` writes. So the
  first pull request adds drawn plans to that reading's inputs (each design's headings present,
  reworded, missing and empty) before it moves anything, and the old-against-new job then
  compares G12's findings on them.

## Pull requests, in order

1. The list. Drawn plans in the `check` reading first; then `REQUIRED` moved into
   `study_types.yaml`, `ask` and `explain` for every section, and a sentence for each design in
   `choose-study-type`.
2. The new designs, one pull request each, with a recipe where one is lacking.
3. A paper's plan questions in `audit`: `--design` takes the designs, `finds` is measured on
   the corpus, and the page shows the section.
4. `plan questions` and `plan write`, the answers file, open items in G12, and the skill
   reading the command.
5. The page's form and its PDF.

## Not verified

- Whether COREQ's paper states a licence: on 2026-11-28 and 2026-11-29 it stood at OUP behind
  a bot check, and Crossref and Europe PMC record none. Its items were read in the checklist
  EQUATOR links to (above), from which `COREQ` reads them, and which states no licence: they
  were not compared with the paper's own table. SRQR's
  supplement, from which `SRQR-2014` reads its items, says on every page that the Association
  of American Medical Colleges holds its copyright and prohibits its reproduction, and neither
  it nor the article states a licence; Crossref records none. A descriptive case series answers to
  PROCESS 2023 (Int J Surg 2023, PMC10720832, CC BY-NC-ND 4.0), read at Europe PMC on
  2026-11-28, whose Table 3 gives its items and `PROCESS-2023` reads, or to Kempen 2011 (Am J Ophthalmol, PMC3052978),
  whose full text Europe PMC's service does not return, so its checklist was not read for
  this design; no guideline written for case series in any field was found. CARE's checklist was read on its own page on 2026-11-27: thirteen items, the
  site showing a CC BY-NC badge beside a copyright page that reserves all rights, and the
  2013 article that publishes it CC BY-NC-ND 3.0 at Europe PMC (PMC3833570). STROBE's checklist for cross-sectional studies was read on its own page on
  2026-11-26 (#801): cited by item, its site giving a copyright line and no licence.
- A published classification of study designs to take a series of questions from, should the
  sentences beside the options not be enough (answer 5).
- How an OSF registration is made from a plan file, and whether the page can link to it with
  the plan attached.
- How the corpus's ledger holds a verdict on a candidate, which is not a finding.
