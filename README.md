<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/banner-dark.svg">
    <img src="docs/img/brand/banner-light.svg" width="860" alt="Vord before a manuscript, blocking each mistake in turn with the gate that catches it, while a co-author reads.">
  </picture>
</p>

# manuscript-guard

[![PyPI](https://img.shields.io/pypi/v/manuscript-guard)](https://pypi.org/project/manuscript-guard/)
[![CI](https://github.com/BasileChretien/manuscript-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/BasileChretien/manuscript-guard/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange)](#status)

**Every number traceable to its source.**

manuscript-guard keeps a scientific paper tied to the analysis that produced it, the sources it
cites and the plan it was written to, from before the analysis to the deposit after its
publication. An
agent such as Claude Code or Codex can do much of the work, and a person makes the calls. The
checks are code that asks no model anything and runs offline and in CI. They record the
scientific judgements made; they do not make them.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/img/demo-dark.svg">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/img/demo-light.svg">
  <img src="docs/img/video/catch.webp" width="860" alt="Vord beside a manuscript page whose numbers are bound values. In an editor, 4,000 is typed over {{results.cohort.n_reports}}, and manuscript-guard check prints [FAIL] G2 manuscript/main.md:11:17, '4,000' is not bound to any source. The author puts the binding back on line 11, and check runs again: stage: drafting (writing the manuscript against results that exist); numerical provenance, checked: G2, G3, G7, G8: 0 failing, 1 warning; and its last line, 0 failing, 16 warnings.">
</picture>

[Check a paper in your browser](https://basilechretien.github.io/manuscript-guard/audit/) ·
[Start a paper](docs/getting-started.md) · [An invented paper, audited](docs/showcase.md) ·
[Every feature](docs/features.md) · [For supervisors and groups](docs/teams.md)

## What it does

It has a part for each stage of a paper. [Features](docs/features.md) lists every one, with
the commands that do it and the tests that hold it.

| Stage | What it does |
|---|---|
| Start | a project from one command, or from the authors' answers to an agent ([setup](docs/setup.md)); `next` says what to do now; `doctor` says what to install; the check on each push ([GitHub Actions](docs/github-actions.md)) |
| Plan | the analysis plan, frozen when the first results are written; the dataset chosen and its dictionary; the registration; the methods of similar studies; a review of the design |
| Analyse | results from Python or R, each kept with the script and inputs that made it ([harvest](docs/harvest.md) takes in the rest); `verify` runs it all again; models held to their variables; small counts held back; the data kept from the agent ([vault](docs/vault.md)) |
| Write | every number bound to a result or to a quoted source; tables and figures placed by key; Markdown built to Word, or [LaTeX](docs/latex.md); the Methods read against the code; AI phrasing, spelling and notation |
| Cite | live Zotero citations; each DOI and PMID asked of the registries, retractions among the answers; a stored copy of each cited work; the passage that supports each claim; whether a cited work is still the one to cite |
| Check | seventeen gates in one `check`, and their findings in the editor ([editor](docs/editor.md)); the journal's rules quoted from its page ([journal profiles](docs/journal-profiles.md)); the reporting checklist ([guidelines](docs/guidelines.md)); the declarations; the arithmetic |
| Review | a page for each co-author of what no gate can check; their Word edits and comments brought back ([co-authors](docs/co-authors.md)); a review panel of people or models ([review panel](docs/review-panel.md)); approvals and sign-offs |
| Submit | the submission pack; replies to the reviewers held to the revision; the marked-up copy; the publisher's proof; the code and results deposited ([deposit](docs/deposit.md)); posts held to the paper ([communicate](docs/communicate.md)) |
| Other people's papers | `audit` of a paper written some other way, a PDF among them ([audit](docs/audit.md)); `compare` of two versions; a referee's or an editor's report ([refereeing](docs/refereeing.md)); the audit page on a journal's site ([hosting](docs/hosting-the-audit-page.md)) |

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/img/video/plan-still.webp">
  <img src="docs/img/video/plan.webp" width="860" alt="Eight stages on the worked example. Start: init and next, and the files init writes. Plan: the headings of design/plan.md, and the record of its freezing by the first results. Analyse: the emitter in Python, and verify. Write: a sentence with two bindings, built as Of 4000 reports, 77 described. Cite: lookup and sync-sources, and a ledger entry with the sentence it was quoted from. Check: check, and the eight groups it sorts the gates into. Review: a page for each co-author, review and approve. Submit: build, submit and deposit.">
</picture>

> **What it rests on so far.** It is alpha.
>
> - **A real paper.** One manuscript, a narrative review by the toolkit's author, has been
>   through `check`, `build`, `verify`, which ran the analysis again and reproduced each of
>   its 1,483 values, and `import` of two rounds of edits made in Word, by script rather
>   than by a co-author.
> - **A measured set.** G7's reference checks, on the 740 references of 16 published
>   open-access pharmacology and epidemiology papers: as published, 1.49 false alarms per
>   100 references in all, of which 0.68 from the search by title and the comparison of
>   authors; 1.08 from those two with every DOI and PMID taken out.
> - **Not measured.** How much of a study an agent can carry with it, and whether the
>   research is better for it. No study has yet gone from its plan to publication with the
>   toolkit.
>
> [Status](#status) has the rest.

## Try it

**Audit a paper you have.** `audit` reads a paper written some other way: its numbers against
each other and against the analysis outputs you give it, its Abstract against its Results, its
words and its references. [The audit page](https://basilechretien.github.io/manuscript-guard/audit/)
runs it in a web browser, and the paper is not uploaded ([how](docs/audit-page.md)). At a
terminal, with [uv](https://docs.astral.sh/uv/) and nothing else installed:

```bash
uvx manuscript-guard audit paper.docx
```

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/img/video/audit-still.webp">
  <img src="docs/img/video/audit.webp" width="860" alt="The audit page in a browser. It says the paper is never uploaded. An invented paper, submitted.docx, is chosen with its six results files. The report says what each check found, and its first page lists the checks with the count of each. The paper can be downloaded with its findings as Word comments.">
</picture>

**Start a paper.**

```bash
pip install manuscript-guard
manuscript-guard init my-paper
cd my-paper
manuscript-guard next
```

`next` says what to do now, with the command to run. [Getting started](docs/getting-started.md)
is the first hour, with the worked example in [`example/`](example/), a synthetic study that
exercises every gate but G13.

**With an agent.** With the plugin ([agent tools](#agent-tools)), say that you want to start a
paper with manuscript-guard: the agent asks you each decision and writes the project from your
answers ([setup](docs/setup.md)).

## How it works

A number in a paper comes from your results, from the literature, or from a convention of
writing. In the manuscript source, a number from your results is a binding:

```markdown
The database contained {{results.cohort.n_reports}} reports, of which
{{results.cohort.n_drug_reports}} named example-drug. The reporting odds ratio was
{{results.ror.point}} (95% CI {{results.ror.ci_low}} to {{results.ror.ci_high}}).
```

A value from a paper, `{{lit.background.class_ror}}`, is bound to a ledger entry that holds
the sentence it was quoted from and the stored copy of the source. Tables and figures are
placed by key. In LaTeX the binding is `\mg{results.cohort.n_reports}`.

The analysis publishes its values through an emitter, for Python or R, which records the
script and the inputs they came from:

```python
from manuscript_guard.emit import Emitter

em = Emitter(__file__, inputs=["data/reports.csv"])
em.value("cohort.n_reports", 4000)
em.value("ror.point", 3.4211, digits=2)
em.write()
```

Then three commands do most of the work:

```bash
manuscript-guard next      # what to do now, with the command to run
manuscript-guard check     # every gate, against the source
manuscript-guard build     # the .docx, with live Zotero citations
```

In the source a bare number is a defect unless it is a convention (a 95% confidence interval)
or a pointer (Table 1). Change the analysis, run it again and rebuild, and every bound number
in the paper and its supplement follows.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/loop-dark.svg">
  <img src="docs/img/loop-light.svg" width="860" alt="The analysis writes results; the manuscript binds to them and to a literature ledger; check runs seventeen gates against the journal's rules and a reporting checklist; build writes the .docx; import brings a co-author's Word edits back to the manuscript.">
</picture>

## What it catches

Vord, the project's guard, stands for the gates, and each villain for a mistake that one of
them catches, named with that gate ([the character sheet](brand/README.md)).

| <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/stray-number-dark.svg"><img src="docs/img/brand/stray-number-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/forger-dark.svg"><img src="docs/img/brand/forger-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/ghost-citation-dark.svg"><img src="docs/img/brand/ghost-citation-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/impostor-doi-dark.svg"><img src="docs/img/brand/impostor-doi-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/plan-rewriter-dark.svg"><img src="docs/img/brand/plan-rewriter-light.svg" width="72" alt=""></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/brand/stale-methods-dark.svg"><img src="docs/img/brand/stale-methods-light.svg" width="72" alt=""></picture> |
|:-:|:-:|:-:|:-:|:-:|:-:|
| The Stray Number, G2 | The Forger, G1 | The Ghost Citation, G7 | The Impostor DOI, G7 | The Plan Rewriter, G12 | Stale Methods, G9 |

A finding fails the run from the stage at which it starts to matter, and before that it is
printed and counted ([stages](docs/stages.md)). Some of them:

| What went wrong | What `check` names | Fails from |
|---|---|---|
| A number was typed into the text where a result should be bound | the number, with its line and column | `drafting` |
| A results file was edited by hand | the file, which no longer matches what the analysis wrote | `analysis` |
| The script that wrote a results file, or an input it declared, changed afterwards | which of them, and the script to run again | `analysis` |
| A value taken from a paper is not in the sentence quoted for it | the value and the quote | `drafting` |
| A DOI or PMID names another work than the one cited | the reference, and what the registry has under it | `internal-review` |
| The analysis changed after the Methods were last read against it | the files that changed | `internal-review` |
| A reporting checklist item is not addressed | each item still open | `internal-review` |

## The part no gate can check

A value can be right, its quote can be right, and the sentence around it can still name the
wrong denominator, subgroup or year with every check passing. On the first manuscript written
with this toolkit, that is what happened, and a co-author reading one item against one quote
found it. `manuscript-guard checker build --all` writes each co-author one page, which opens
in a browser with nothing installed and sends nothing; each answer carries the digest of what
its maker saw ([working with co-authors](docs/co-authors.md)).

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/img/video/coauthor-still.webp">
  <img src="docs/img/video/coauthor.webp" width="860" alt="Ada Example's page for the worked example: the paper, every number marked. Selecting 3.84 shows that it is traced to results.ror.point. Selecting a sentence that quotes a source asks whether the quoted passage says this number, beside the passage, and the answer is counted.">
</picture>

## What is checked

Seventeen gates, each code that decides from the project's records, offline and in CI.
`check` ends by grouping what they did by what it is about, and the same groups sort them
here:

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
[What is checked](docs/gates.md) has what each gate holds and what `check` prints, and
[principles](docs/principles.md) what each guarantees and why it is built that way.

## Commands

`manuscript-guard --help` leads with the five commands of every day, then names every command
under its group, and [Commands](docs/commands.md) has each with what it does.

- **[Setup & Guide](docs/commands.md#setup--guide):** start a project (`init`, `setup`), say
  what to install (`doctor`) and what to do now (`next`), and change a setting (`set`).
- **[Checking & Audit](docs/commands.md#checking--audit):** every gate (`check`), its findings
  in the editor (`lsp`), a paper written some other way (`audit`), two versions (`compare`).
- **[Analysis & Data](docs/commands.md#analysis--data):** run the analysis again (`verify`),
  take in what a script writes (`harvest`), and keep the data from the agent (`vault`).
- **[Literature](docs/commands.md#literature):** ask the registries (`lookup`), propose works
  to cite (`search`), and copy the cited works from Zotero (`sync-sources`).
- **[Co-Authors & Review](docs/commands.md#co-authors--review):** a review panel (`review`), a
  co-author's page (`checker`), Word edits (`import`), approvals (`approve`, `sign`).
- **[Build, Release & Communicate](docs/commands.md#build-release--communicate):** the
  document (`build`), the submission pack (`submit`), the deposit (`package`, `deposit`), and
  posts held to the paper (`communicate`).

## Agent tools

The pip package is the whole guarantee. An agent tool adds skills for the steps that need
judgement, and hooks that catch a mistake as it is made ([agent tools](docs/agent-tools.md)).

### The Claude Code plugin

```bash
claude plugin marketplace add BasileChretien/manuscript-guard
claude plugin install manuscript-guard@manuscript-guard
```

Start with the `guide` and `project-setup` skills. Codex takes the same plugin, and
`manuscript-guard install-skills` copies the skills for tools that read them from a folder.
[manuscript-guard-skills](https://github.com/BasileChretien/manuscript-guard-skills) is the
skills alone, for Anthropic's plugin directory: install one or the other.

| | Skills | Hooks |
|---|---|---|
| Claude Code | plugin | five |
| Claude Code, `manuscript-guard-skills` | plugin | none |
| Codex | plugin | five, once you have trusted them |
| Gemini CLI, Mistral Vibe, Kimi Code CLI | copy | none |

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
path. Beside the real paper and the reference checks above:

- **`audit`** has been pointed at one submitted paper, and what it found is recorded in
  DESIGN.md.
- **False alarms** were measured on 146 real papers with 0.2.552: of the warnings `audit` gives about a paper, 15% were judged false (95% interval 12% to 19%), and 31% (18% to 43%) on 48 papers held out from the tuning, with 0.2.519 (commit `cbd6acacb`). Of those `check` gives, 12% were (8.8% to 17%). [How often a warning is wrong](docs/false-alarms.md) gives the share for each code, and what it does not measure.
- **G6's thresholds** for AI phrasing were set from how often it fires on 384 biomedical
  research articles of 2010 to 2022, written by people; no text written by a model was read.

The rest has run on the worked example and the tests only ([what a claim rests
on](docs/design/what-a-claim-rests-on.md)). A passing `check` means that no finding due at the
project's stage is open, which is no evidence that a paper is right; what the toolkit cannot
see is under [Known gaps](docs/design/known-gaps.md).

## Documentation

- Writing a paper: [Getting started](docs/getting-started.md) · [Starting in conversation](docs/setup.md) ·
  [Installing](docs/install.md) · [What to do next](docs/next.md) · [Stages](docs/stages.md) ·
  [Commands](docs/commands.md) · [What is checked](docs/gates.md) · [Features](docs/features.md) ·
  [Harvest](docs/harvest.md) · [LaTeX](docs/latex.md) · [The guidelines](docs/guidelines.md) ·
  [Journal profiles](docs/journal-profiles.md) · [Co-authors](docs/co-authors.md) ·
  [Review panel](docs/review-panel.md) · [Deposit](docs/deposit.md) ·
  [Communicating the paper](docs/communicate.md) · [The vault](docs/vault.md) ·
  [Findings in the editor](docs/editor.md) · [GitHub Actions](docs/github-actions.md) ·
  [Agent tools](docs/agent-tools.md) · [When the tool fails](docs/failures.md)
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
