<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/banner-dark.svg">
    <img src="docs/img/brand/banner-light.svg" width="640" alt="Vord before a manuscript, blocking each mistake in turn with the gate that catches it, while a co-author reads.">
  </picture>
</p>

# manuscript-guard

[![PyPI](https://img.shields.io/pypi/v/manuscript-guard)](https://pypi.org/project/manuscript-guard/)
[![CI](https://github.com/BasileChretien/manuscript-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/BasileChretien/manuscript-guard/actions/workflows/ci.yml)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)](docs/agent-tools.md)
[![Codex plugin](https://img.shields.io/badge/Codex-plugin-412991)](docs/agent-tools.md#codex)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange)](#status)

**Write a scientific paper with AI agents, from the analysis plan to the submission. Code, not
AI, checks it.**

manuscript-guard is free, open-source software for researchers. It takes a paper through its
plan, analysis, text, references, figures, reporting checklist, journal rules, co-authors,
review and submission. It also audits papers written any other way, in Word, PDF, Markdown or
LaTeX, for their authors, referees and editors.

You write no code: your agent does, and you or someone you trust reads it. You bring the
question, and the agent puts each decision to you in plain words. Seventeen gates, checks made
by code that ask no model anything, hold the paper's numbers, references, methods, figures,
reporting checklist and journal rules, and decide whether it is clean. The analysis is in R or
Python, and the paper is built to Word or LaTeX; one written in LaTeX has [some commands
fewer](docs/latex.md#not-yet-for-latex). It is alpha: [Status](#status) says what it rests on.

- **Agent tools.** Claude Code and Codex install the skills as a plugin, with hooks that catch a
  mistake as it is made, in Codex once you have trusted them. Gemini CLI, Mistral Vibe and Kimi
  Code CLI can take [a copy of the
  skills](docs/agent-tools.md#gemini-cli-mistral-vibe-kimi-code-cli-and-other-agent-tools), with
  no hooks. So far, only under Claude Code have the skills been seen at work.
- **Models that review.** [A review panel](docs/review-panel.md) can be read by models from
  OpenAI, Anthropic, Google (Gemini), Mistral, DeepSeek, Moonshot (Kimi) or OpenRouter, or by one
  on your own computer with Ollama. The command sends nothing without a yes.

<!-- film: idea, sha256 7924dd5e5fec2c94755412109c4e092027ea81c16513dfae32077fc7f25f9a63 -->
https://github.com/user-attachments/assets/fd8e7fdb-fcc1-4978-9113-cc0d4c0e1850

In ten steps, a question becomes a paper held to seventeen checks, made by code. The scenes
are illustrated, and the checks' findings are the worked example's.

[Start with an agent](#try-it) ·
[Check a paper in your browser](https://basilechretien.github.io/manuscript-guard/audit/) ·
[All 102 features](docs/features.md) · [An invented paper, audited](docs/showcase.md) ·
[For supervisors and groups](docs/teams.md)

**Why.** In eight psychology journals from 1985 to 2013, half the papers that used
significance tests had at least one P value that did not fit its test statistic and degrees of
freedom ([Nuijten et al., 2016](https://doi.org/10.3758/s13428-015-0664-2)). In medicine, 16.9%
of quotations cite a reference that does not support the claim ([Baethge and Jergas, 46
studies, 2025](https://doi.org/10.1186/s41073-025-00173-z)). A paper written with
manuscript-guard ties each number to its result and each quoted value to its passage, so that
`check` fails a number that drifts from either.

## Write a research paper with your agent, step by step

| Step | You decide | Your agent | manuscript-guard |
|---|---|---|---|
| 1. Start | each answer, before anything is written | puts each decision to you as a question, then reads your answers back | writes the project as you answered ([setup](docs/setup.md)) |
| 2. Data | where the data are kept, and the smallest count to print | can write its code on a synthetic copy | says whether your agent can open the data, and holds small counts back ([vault](docs/vault.md)) |
| 3. Plan | the outcome, and when the plan is ready | drafts the analysis plan | says when a plan came after the results, and asks the plan to declare a later change |
| 4. Analyse | whether the code is right: you read it, or someone you trust does | writes the analysis in R or Python, and runs it | keeps each result with the script and data that made it; one edited by hand fails |
| 5. Write | the wording of any sentence | drafts the text, and ties each number to its result | fails a number typed by hand, and checks that a rewording kept the numbers |
| 6. Cite | the works you cite | proposes works, and stores each source with its passage | asks the registries about each DOI and PMID, and flags a retracted reference |
| 7. Check | what to do about a finding | fixes what fails; it never decides that the paper passes | runs every check, offline, with no model: the journal's rules among them, and the reporting guideline (STROBE, CONSORT, PRISMA and others) once its checklist is retrieved |
| 8. Co-authors | what to do with their answers | brings their edits in Word back into the paper | writes each one a page of what only a person can confirm; refuses a paragraph whose number changed ([co-authors](docs/co-authors.md)) |
| 9. Change your mind | anything: the journal, the stage, an answer | makes the change; its command to replace the journal is put to you first | changes that one setting, and keeps every other |
| 10. Approve | whether the paper is ready: only a person can | does not approve for you: its command to approve is put to you | records who approved, and when; the submission pack follows once the checks pass |

The questions of steps 9 and 10 come from the plugin's hooks, which [not every agent
tool](docs/agent-tools.md) runs.

No early answer is final. Change the plan, a sentence, a setting or a co-author's edit when you
like, and the same seventeen gates hold the new version.

## Try it

**With your agent.** Install the package and the plugin, then say what you want:

```bash
pip install manuscript-guard
claude plugin marketplace add BasileChretien/manuscript-guard
claude plugin install manuscript-guard@manuscript-guard
```

> Start a paper with manuscript-guard.

From then on the plugin's hooks run on their own, as long as the package is on the `PATH` your
agent tool sees. They refuse an edit of a result the analysis wrote, name a number tied to
nothing as soon as it is saved, stop a submission whose check fails, and put an approval to
you. Codex takes the same plugin, runs its hooks once you have trusted them, and cannot yet ask
you: there, such a call is refused and you run it yourself ([agent
tools](docs/agent-tools.md#codex)).

**Without an agent.** Every step is a command, and `next` says which comes now:

```bash
pip install manuscript-guard
manuscript-guard init my-paper
cd my-paper
manuscript-guard next
```

[Getting started](docs/getting-started.md) is the first hour, with the worked example in
[`example/`](example/), a synthetic study that exercises every gate but G13. The same `check`
runs on each push with [GitHub Actions](docs/github-actions.md).

## Check a paper, peer review one, answer your reviewers

`audit` reads a paper written any other way, in Word, PDF, Markdown or LaTeX. It asks no model
and never uploads the paper. What it reports is for you to look at, not a verdict, and [how
often a warning is wrong](docs/false-alarms.md) is measured. It runs in a web browser, on [the
audit page](https://basilechretien.github.io/manuscript-guard/audit/) ([how](docs/audit-page.md)),
or at a terminal with [uv](https://docs.astral.sh/uv/) and nothing else installed:

```bash
uvx manuscript-guard audit paper.docx
```

<!-- film: audit, sha256 9dc5fcb5fdf6c01f2450fe70a1efbd82a467756bd158839e0e532bb1bc97d441 -->
https://github.com/user-attachments/assets/6d4d809d-26cd-401a-b725-0fb0fa2cec37

The real audit page, on the showcase's invented paper: of 170 numbers read, 56 are found in the
outputs, 72 only as a rounding and 22 not found. The other scenes are illustrated.

- **Your own paper.** Its numbers are checked against the analysis outputs you give, and
  against each other with tests of the kind statcheck and GRIM run; its Abstract against its
  Results; and its reference list. Each finding can come back as a comment in your Word file
  ([audit](docs/audit.md)). A journal can serve the same page with its own rules built in
  ([hosting](docs/hosting-the-audit-page.md)).
- **A paper a journal sent you.** It is confidential, so it is not for your agent: the plugin's
  skill tells it to stop and give you the steps, and you run the audit yourself. It holds the
  paper to the journal's rules, looks up its references if you ask, starts your report from the
  findings, and sets the revision beside the first version. The editor's report works in part
  ([editors and reviewers](docs/refereeing.md)).
- **The reviews of your own paper.** `screen` quotes the text a letter hides from its reader
  before your agent reads it. Your agent drafts each answer, `respond` names one that says a
  manuscript file was revised when it has not changed, and `build --marked-up` writes the
  marked-up copy.

## The part no gate can check

A value can be right, its quote can be right, and the sentence around it can still name the
wrong denominator, subgroup or year. On the first manuscript written with this toolkit, that is
what happened, and a co-author reading one item against one quote found it. So
`manuscript-guard checker build --all` writes each co-author one page, which opens in a browser
with nothing installed and sends nothing ([working with co-authors](docs/co-authors.md)).

<!-- film: coauthor, sha256 6628580e1be7a3bc92c1f424b7e263d8c080c34f9052d7913f891cb468e0d913 -->
https://github.com/user-attachments/assets/e2041528-4004-4ebb-b89c-2ab52de4a43f

The worked example's page for Ada Example, its invented co-author. A number shows the result it
is traced to, a quoted source is set beside its question, and the answers come back to you.

## What is checked

Seventeen gates, each code that decides from the project's records, offline and in CI
([what each holds](docs/gates.md), [and why](docs/principles.md)). Vord, the project's guard,
stands for them, and each villain for a mistake that one of them catches ([the character
sheet](brand/README.md)).

| <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/stray-number-dark.svg"><img src="docs/img/brand/stray-number-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/forger-dark.svg"><img src="docs/img/brand/forger-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/ghost-citation-dark.svg"><img src="docs/img/brand/ghost-citation-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/impostor-doi-dark.svg"><img src="docs/img/brand/impostor-doi-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/plan-rewriter-dark.svg"><img src="docs/img/brand/plan-rewriter-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/stale-methods-dark.svg"><img src="docs/img/brand/stale-methods-light.svg" width="72" alt=""></picture> |
|:-:|:-:|:-:|:-:|:-:|:-:|
| The Stray Number, G2 | The Forger, G1 | The Ghost Citation, G7 | The Impostor DOI, G7 | The Plan Rewriter, G12 | Stale Methods, G9 |

A finding fails the run from the stage at which it starts to matter, and before that it is
printed and counted ([stages](docs/stages.md)).

<details>
<summary>Some of what <code>check</code> names, and from which stage it fails</summary>

| What went wrong | What `check` names | Fails from |
|---|---|---|
| A number was typed into the text where a result should be bound | the number, with its line and column | `drafting` |
| A results file was edited by hand | the file, which no longer matches what the analysis wrote | `analysis` |
| The script that wrote a results file, or an input it declared, changed afterwards | which of them, and the script to run again | `analysis` |
| A value taken from a paper is not in the sentence quoted for it | the value and the quote | `drafting` |
| A DOI or PMID names another work than the one cited | the reference, and what the registry has under it | `internal-review` |
| The analysis changed after the Methods were last read against it | the files that changed | `internal-review` |
| A reporting checklist item is not addressed | each item still open | `internal-review` |

</details>

<details>
<summary>The gates, in the groups <code>check</code> ends by sorting them into</summary>

| What it is about | Gates |
|---|---|
| computational reproducibility | G1 |
| numerical provenance | G2, G3, G7, G8 |
| reporting completeness | G4, G5, G13 |
| methodological validity | G9, G12, G15 |
| data | G16 |
| literature | G7 |
| review | G10, G11 |
| language and writing | G6, G14 |

G7 is in two groups, and G0 is in none: it holds that the manuscript can be read at all.

</details>

## How a number is tied to its source

In the manuscript, a number from your results is a binding:

```markdown
The database contained {{results.cohort.n_reports}} reports, of which
{{results.cohort.n_drug_reports}} named example-drug. The reporting odds ratio was
{{results.ror.point}} (95% CI {{results.ror.ci_low}} to {{results.ror.ci_high}}).
```

The analysis publishes its values from Python or R, with the script and inputs they came from:

```python
from manuscript_guard.emit import Emitter

em = Emitter(__file__, inputs=["data/reports.csv"])
em.value("cohort.n_reports", 4000)
em.value("ror.point", 3.4211, digits=2)
em.write()
```

A value from a paper, `{{lit.background.class_ror}}`, is bound to the sentence it was quoted
from, which has to be in the stored copy of its source. A bare number fails unless it is a
convention (a 95% confidence interval) or a pointer (Table 1). Change the analysis, run it again
and rebuild, and every bound number in the paper and its supplement follows.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.svg">
  <img src="docs/img/demo-light.svg" width="860" alt="Line 11 of the worked example's manuscript/main.md, with 4,000 typed where {{results.cohort.n_reports}} was. manuscript-guard check prints stage: drafting (writing the manuscript against results that exist), then [FAIL] G2 manuscript/main.md:11:17 '4,000' is not bound to any source. With the number bound again, check prints numerical provenance, checked: G2, G3, G7, G8: 0 failing, 1 warning, and its last line, 0 failing, 16 warnings.">
</picture>

## Everything it does

Each stage of a paper, from the plan to the deposit, and other people's papers beside them:
102 features, of which 89 work, 11 work in part and 2 are planned.
[Features](docs/features.md) gives each with its commands and the tests that hold it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/features-dark.svg">
  <img src="docs/img/features-light.svg" width="860" alt="The stages of a paper, and other people's papers beside them (Start, Plan, Analyse, Write, Cite, Check, Review, Submit, Other people's papers), each with the features that belong to it: 89 work, 11 work in part and 2 are planned.">
</picture>

## Commands

`manuscript-guard --help` leads with the five commands of every day, and
[Commands](docs/commands.md) has each one with what it does.

<details>
<summary>The six groups</summary>

- **[Setup & Guide](docs/commands.md#setup--guide):** start a project (`init`, `setup`), say
  what to install (`doctor`) and what to do now (`next`), and change a setting (`set`).
- **[Checking & Audit](docs/commands.md#checking--audit):** every gate (`check`), its findings
  in the editor (`lsp`), a paper written some other way (`audit`), two versions (`compare`).
- **[Analysis & Data](docs/commands.md#analysis--data):** run the analysis again (`verify`),
  take in what a script writes (`harvest`), and say whether the agent can open the data
  (`vault`).
- **[Literature](docs/commands.md#literature):** ask the registries (`lookup`), propose works
  to cite (`search`), and copy the cited works from Zotero (`sync-sources`).
- **[Co-Authors & Review](docs/commands.md#co-authors--review):** a review panel (`review`), a
  co-author's page (`checker`), Word edits (`import`), approvals (`approve`, `sign`).
- **[Build, Release & Communicate](docs/commands.md#build-release--communicate):** the
  document (`build`), the submission pack (`submit`), the deposit (`package`, `deposit`), and
  posts held to the paper (`communicate`).

</details>

## Agent tools

The pip package is the whole guarantee. An agent tool adds skills for the steps that need
judgement, and hooks that catch a mistake as it is made ([agent tools](docs/agent-tools.md)).

<details>
<summary>Which tools take the skills and the hooks</summary>

| | Skills | Hooks |
|---|---|---|
| Claude Code | plugin | five |
| Claude Code, [`manuscript-guard-skills`](https://github.com/BasileChretien/manuscript-guard-skills) | plugin | none |
| Codex | plugin | five, once you have trusted them |
| Gemini CLI, Mistral Vibe, Kimi Code CLI | copy, with `manuscript-guard install-skills` | none |

Install one of the two plugins, not both: the second is the skills alone.

</details>

## Install

Python 3.10 or later:

```bash
pip install manuscript-guard
manuscript-guard doctor
```

`manuscript-guard doctor` says which of pandoc, Zotero, poppler, R and LaTeX this machine has,
and the command that installs the rest. A release comes out most days; [the named
release](docs/install.md#the-named-release) moves by fixed rules each Monday
([installing](docs/install.md)).

## Status

Alpha: interfaces, file formats and what a gate reports can still change without a migration
path. What it rests on so far:

- **A real paper.** One manuscript, a narrative review by the toolkit's author, has been
  through `check`, `build`, `verify`, which ran the analysis again and reproduced each of
  its 1,483 values, and `import` of two rounds of edits made in Word, by script rather
  than by a co-author.
- **A measured set.** G7's reference checks, on the 740 references of 16 published
  open-access pharmacology and epidemiology papers: as published, 1.49 false alarms per
  100 references in all, of which 0.68 from the search by title and the comparison of
  authors; 1.08 from those two with every DOI and PMID taken out.
- **`audit`** has been pointed at one submitted paper, and what it found is recorded in
  DESIGN.md.
- **False alarms** were measured on 146 real papers with 0.2.552: of the warnings `audit` gives about a paper, 15% were judged false (95% interval 12% to 19%), and 31% (18% to 43%) on 48 papers held out from the tuning, with 0.2.519 (commit `cbd6acacb`). Of those `check` gives, 12% were (8.8% to 17%). [How often a warning is wrong](docs/false-alarms.md) gives the share for each code, and what it does not measure.
- **G6's thresholds** for AI phrasing were set from how often it fires on 384 biomedical
  research articles of 2010 to 2022, written by people; no text written by a model was read.
- **Not measured.** How much of a study an agent can carry with it, and whether the
  research is better for it. No study has yet gone from its plan to publication with the
  toolkit.

The rest has run on the worked example and the tests only ([what a claim rests
on](docs/design/what-a-claim-rests-on.md)). A passing `check` means that no finding due at the
project's stage is open, which is no evidence that a paper is right; what the toolkit cannot
see is under [Known gaps](docs/design/known-gaps.md).

## Documentation

<details>
<summary>Every page</summary>

- Writing a paper: [Getting started](docs/getting-started.md) · [Starting in conversation](docs/setup.md) ·
  [Installing](docs/install.md) · [What to do next](docs/next.md) · [Stages](docs/stages.md) ·
  [Commands](docs/commands.md) · [What is checked](docs/gates.md) · [Features](docs/features.md) ·
  [Harvest](docs/harvest.md) · [Searches](docs/searches.md) · [LaTeX](docs/latex.md) · [The guidelines](docs/guidelines.md) ·
  [Journal profiles](docs/journal-profiles.md) · [Co-authors](docs/co-authors.md) ·
  [Review panel](docs/review-panel.md) · [Deposit](docs/deposit.md) ·
  [Communicating the paper](docs/communicate.md) · [The vault](docs/vault.md) ·
  [Findings in the editor](docs/editor.md) · [GitHub Actions](docs/github-actions.md) ·
  [Agent tools](docs/agent-tools.md) · [Tools for Claude Desktop](docs/mcp.md) ·
  [When the tool fails](docs/failures.md)
- Other people's papers: [The audit page](docs/audit-page.md) · [Auditing a paper](docs/audit.md) ·
  [For editors and reviewers](docs/refereeing.md) · [For an editorial office](docs/editorial-office.md) ·
  [Hosting the audit page](docs/hosting-the-audit-page.md) · [An invented paper, audited](docs/showcase.md) ·
  [How often a warning is wrong](docs/false-alarms.md)
- Supervisors and groups: [For supervisors and research groups](docs/teams.md)
- Checking the tool, or building on it: [Principles](docs/principles.md) ·
  [Reviewing the code](docs/reviewing.md) · [One number, followed through the code](docs/one-number.md) ·
  [Measuring the gates](docs/corpus.md) · [What the engine can do, for a front end](docs/serve.md) ·
  [DESIGN.md](DESIGN.md) · [ATTRIBUTION.md](ATTRIBUTION.md) · [SECURITY.md](SECURITY.md)
- Helping: [Testers wanted](docs/testers.md) ([Japanese](docs/testers.ja.md),
  [Chinese](docs/testers.zh.md)) · [Supporting the project](docs/funding.md) ·
  [CONTRIBUTING.md](CONTRIBUTING.md)

</details>

## Contributing

The most useful contribution is a case where a gate is wrong, either way, with the smallest
text that shows it ([the issue template](.github/ISSUE_TEMPLATE/gate-got-it-wrong.md), or
`manuscript-guard report-issue`). Thanks to [@LUgABeEEE](https://github.com/LUgABeEEE), the
first outside tester, whose reports and two commits changed the audit.

## Citing

If you use manuscript-guard for a paper, the "Cite this repository" button on GitHub gives
the reference, from [CITATION.cff](CITATION.cff).

## Licence

The code is under the MIT licence. Vord, the emblem and the other drawings in `brand/` and
`docs/img/brand/`, and the landing page's video, are under CC BY 4.0 ([brand/LICENSE](brand/LICENSE)).
