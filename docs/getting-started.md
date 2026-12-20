# Getting started

This page is for someone new to keeping a study in code: a PhD student, a clinician writing a
first paper, anyone who has written papers in Word and typed the numbers in by hand. It says
what you need, who decides what, what to do in your first hour, and what you still check
yourself. If you have kept an analysis in code before, the README's
[Try it](../README.md#try-it) and [the worked example](#2-the-worked-example) below may be all
you need.

## What you need

To check a paper you have already written, you need not install manuscript-guard. The
[audit page](audit-page.md) runs `manuscript-guard audit` on a .docx, Markdown or PDF paper,
or a LaTeX project, in a web browser, with
nothing installed, and the paper is read there, not uploaded. At a terminal,
[uv](https://docs.astral.sh/uv/), once installed, runs the same audit in one line, and fetches
a Python if there is none:

```bash
uvx manuscript-guard audit paper.docx
```

A paper written with manuscript-guard from the start needs more, and some of it is new to
most authors:

- Python 3.10 or later for manuscript-guard itself, and Python or R for the analysis.
  The analysis is a script that reads the data and writes its results, and the manuscript's
  numbers come from those results rather than from a table copied by hand. An analysis in R
  needs the [R emitter](install.md#the-r-emitter-only-if-your-analysis-is-in-r).
- git, which keeps every version of the project, so that you, a co-author or a reviewer
  can see later what changed and when.
- pandoc, which turns the Markdown manuscript into the .docx you send.
  [Installing](install.md) lists the other tools, each needed for one step only.
- A terminal. Each step is a command. You type it, or an agent types it and you read what
  it did.

The work goes best with an agent tool such as Claude Code or Codex, which loads the skills that
carry each step and the hooks that catch a mistake as it is made ([agent tools](agent-tools.md)).
No check needs one, and a project can be run by hand from start to end.

You will read and change code. An agent can write much of it, but the analysis is yours, and
so is reading what the agent wrote before you rely on it.

## Who decides what

| Who | What |
|---|---|
| An agent, through the skills | drafts the analysis plan, writes and runs the analysis, binds the numbers, drafts the prose, fixes what `check` finds |
| The gates | decide from the records, offline and in CI, and ask no model anything |
| A person | answers the findings only a person may close, among them: an attestation that a value was read in its source, a judgement that a passage supports its sentence, an answer to a co-author's comment or to a major finding of a review; approves the manuscript (`approve`); signs off what is theirs to close (`sign`); answers a co-author's page of things to confirm (`checker`); is asked before the manuscript is sent to a model provider (`review --run`) and before a deposit is published (`deposit --publish`) |

What matters on the first day is where the gates stop. A gate can say that a number is the
one the analysis wrote, or that a quote is in the stored source. It cannot say that the
analysis was the right one, or that the source supports the sentence. Those are judgements for
people, and the tool records who made them and when.

The path a number takes, from the analysis to the document:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/loop-dark.svg">
  <img src="img/loop-light.svg" width="860" alt="The analysis writes results; the manuscript binds to them and to a literature ledger; check runs seventeen gates against the journal's rules and a reporting checklist; build writes the .docx; import brings a co-author's Word edits back to the manuscript.">
</picture>

## Your first hour

### 1. Your own paper

Give the audit page, or `uvx manuscript-guard audit`, a paper you wrote.
It reads the numbers against each other, the Abstract against the Results, the words and the
reference list, and says where each finding is. A number that agrees with another tells you
little about where it came from: [auditing a paper you already wrote](audit.md) says how
little, and what to do with what it finds.

### 2. The worked example

[`example/`](../example/) is a synthetic study kept as a project
from its plan to its build. It is in the repository and not in the installed package, so it
needs a clone, and a Python with manuscript-guard, statsmodels for its model and matplotlib
for its figure:

```bash
pip install manuscript-guard statsmodels matplotlib
git clone https://github.com/BasileChretien/manuscript-guard
cp -r manuscript-guard/example my-example && cd my-example
python analysis/00_simulate.py && python analysis/01_disproportionality.py && python figures/forest.py
manuscript-guard check
manuscript-guard build --offline
```

Then open `manuscript/main.md`, type a number over one of the `{{results.…}}` bindings, and
run `manuscript-guard check` again. It names the number, its line and column, and how to give
it a source. `manuscript-guard explain manuscript/main.md` prints every number in the file and
the rule that classified it.

### 3. Your own project

```bash
pip install manuscript-guard
manuscript-guard init my-paper
cd my-paper
manuscript-guard next
```

`init` writes the project: `paper.yaml`, the authors, an analysis plan to fill in, the
manuscript, the ledger of values quoted from the literature, and an `AGENTS.md` that gives
any agent working there the rules on one page. The plan is `design/plan.md`, written before
the analysis, since G12 holds the analysis to it. `next` walks you through it, and says what
to do now, with the command to run. With the plugin in Claude Code or Codex ([agent tools](agent-tools.md)), you need not run
`init` yourself: tell the agent to use manuscript-guard for your paper, and it asks you each
decision the project needs at its start and writes the project from your answers
([starting a paper in conversation](setup.md)). Then ask it to work through the paper with
you: the `guide` skill reads `next` and puts each choice to you as numbered options.

A paper kept on GitHub can start from the
[template repository](github-actions.md#starting-a-paper-from-the-template) instead: its
**Use this template** button makes a repository holding what `init` writes, with the
workflow that runs `check` on each push to its default branch and each pull request. Clone it
and run `manuscript-guard next` there.

A new project starts at the `design` stage, and `check` fails nothing on the project as `init`
wrote it: what is not due yet is printed and counted. Each finding fails from the stage at
which it starts to matter ([stages](stages.md)), so the checks arrive as the paper does.

## What you still check yourself

- **That the design answers the question.** `check` holds the analysis to its plan. It does not
  say whether the plan was the right one; that is for you and your supervisor or statistician,
  before the analysis is written.
- **The code an agent wrote.** A script that runs and writes its results can still compute the
  wrong thing. `check` holds the results to the script that wrote them, not the script to what
  it should compute. Read it, or have someone read it.
- **That each sentence says what its source says.** A number can be right, its quote can be
  right, and the sentence around it can still name the wrong group or year. The
  [checker](co-authors.md#what-no-gate-can-check-the-checker) puts that question to your
  co-authors, one page each. It records who looked and what they said, not that they read
  correctly.
- **What a passing check means.** That no finding due at the project's stage is open. It is not
  evidence that the paper is right ([status](../README.md#status)).

## Where next

- [For supervisors and research groups](teams.md): the same tool across a group's papers.
- [What to do next](next.md): how `next` decides what comes first.
- [Working with co-authors](co-authors.md): Word, comments, approvals and the checker.
- [For editors and reviewers](refereeing.md): reading someone else's manuscript.

[Back to the README](../README.md)
