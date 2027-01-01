# Reviewing the code

This page is for a person who wants to check the tool by reading it. The package is about
500 Python files and 200,000 lines (2026-12-09), so it cannot be read from top to bottom. It
does not need to be. The guarantee rests on a small part, and this page says which part, in
what order to read it, and why the rest cannot make a manuscript pass.

[One number, followed through the code](one-number.md) is the companion to this page: it
takes one value of the example project from the analysis to the built document, step by
step.

A reference here is written `file::name`, the file from the repository's root and a function,
class or test in it. A test holds every such reference to the code, so a name on this page
exists.

## What the tool guarantees

One sentence: in the manuscript's source, a number is either a binding to a value the
analysis wrote, a value recorded from the literature, a writing convention on a reviewed
list, or a failure. [Principles](principles.md) gives the reasoning.

Three things follow, and each is a place in the code:

1. A results file is written by the analysis and by nothing else.
2. `check` reads the source and fails on a number that is none of the four. It fails from
   the `drafting` stage on; at `design` and `analysis` the finding is shown and counted,
   since there is no prose yet to hold to it.
3. `build` puts into the document the values `check` read, and refuses when `check` fails.

## What to read, in order

About 8,300 lines, in fifteen files, carry the three points above. Read them in this order; each file's opening
comment says what it is for.

| Step | File | Lines | What it decides |
|---|---|---|---|
| 1 | `src/manuscript_guard/findings.py` | 300 | What a finding is, and that a run is clean only when no finding is a failure (`src/manuscript_guard/findings.py::Report`) |
| 2 | `src/manuscript_guard/running.py` | 500 | Which checks run, in one list, for every command (`src/manuscript_guard/running.py::gate_run`). A check that crashes becomes a failure (`src/manuscript_guard/running.py::guarded`) |
| 3 | `src/manuscript_guard/policy.py` | 500 | Which findings fail at which stage of the work (`src/manuscript_guard/policy.py::apply_stage`). A code the table does not list fails at every stage |
| 4 | `src/manuscript_guard/emit.py`, `src/manuscript_guard/digests.py` | 2,100, 340 | How an analysis writes a value, with the script and the inputs that made it (`src/manuscript_guard/emit.py::Emitter`), and the digest beside the file (`src/manuscript_guard/digests.py::write_digest`). What the emitter reads of a fitted model and of the analysis's own code is in `emit_models.py` and `emit_code.py` beside it, 670 lines that this count leaves out |
| 5 | `src/manuscript_guard/contracts/__init__.py`, `src/manuscript_guard/contracts/results.py`, `src/manuscript_guard/contracts/literature.py` | 70, 540, 120 | How the results files are read (`src/manuscript_guard/contracts/results.py::load_results`) and the values recorded from the literature (`src/manuscript_guard/contracts/literature.py::load_literature`), and how the two become the one table a binding is looked up in (`src/manuscript_guard/contracts/__init__.py::load_namespace`). The table has one more entry where the manuscript places it: the statement the build writes from the project's records |
| 6 | `src/manuscript_guard/gates/freshness.py` | 500 | G1: the results file is as the analysis wrote it, and the script and its inputs have not changed since (`src/manuscript_guard/gates/freshness.py::check_freshness`) |
| 7 | `src/manuscript_guard/text/placeholders.py` | 200 | How a binding is found in the text (`src/manuscript_guard/text/placeholders.py::parse`). The check and the build both find bindings with it |
| 8 | `src/manuscript_guard/classify.py` | 800 | Which typed numbers are a convention or a structural reference (`src/manuscript_guard/classify.py::Classifier`). The lists are data: `src/manuscript_guard/data/conventions.yaml` and `src/manuscript_guard/data/structural.yaml` |
| 9 | `src/manuscript_guard/gates/numbers.py`, `src/manuscript_guard/gates/numbers_file.py` | 750, 300 | G2: every number is classified, every binding names a value, every quoted value is used (`src/manuscript_guard/gates/numbers.py::check_numbers`). Each file is read by G2's pass over one file (`src/manuscript_guard/gates/numbers_file.py::pass_over`), and what is said across files is gathered in `check_numbers`. What it checks of an interval, of a number typed as the analysis's choice and of the replies to reviewers is in `numbers_intervals.py`, `numbers_typed.py` and `numbers_replies.py` beside it, 700 lines that this count leaves out |
| 10 | `src/manuscript_guard/build/assemble.py` | 400 | The build's replacement of each binding by its value's text, in a loop of its own over what `parse` found (`src/manuscript_guard/build/assemble.py::assemble`) |
| 11 | `src/manuscript_guard/verify.py` | 900 | The one command that runs the analysis again and compares value by value. It is not part of `check`, which never runs a project's code |

`emit.py` is the longest. For the guarantee, the parts to read are `Emitter.value`,
`Emitter.write`, with the digest functions, which are all of `digests.py`; the rest of
`emit.py` publishes tables, models and data checks through the same two.

The tests to read beside them are in `tests/test_corruption.py`. Its headline test replaces
every binding of the example, one at a time, by the number it stands for, and each of those
manuscripts must fail
(`tests/test_corruption.py::test_every_binding_when_inlined_is_caught`).

## What the rest is, and why it cannot make a manuscript pass

Everything else adds a check, helps a person, or produces a file. None of it is asked
whether the manuscript is clean.

| Part | Size | What it is | Why it cannot pass a manuscript |
|---|---|---|---|
| `src/manuscript_guard/gates/` | 98 files, 43,000 lines | The other gates, G3 to G16: figures, the journal's rules, reporting checklists, writing, citations, methods, review, the plan, language, models, data quality | Each can only add findings. All but one are called from the one list in `running.py`, under `guarded`. The one is `src/manuscript_guard/gates/formats.py::check_format`, which `gate_run` calls after the list and outside `guarded`: it reports a manuscript folder written in two formats |
| `src/manuscript_guard/text/` | 37 files, 15,500 lines | Reading Markdown, LaTeX, Word and PDF text: what is prose, what is a table, where a sentence ends | A reader that hides text from a gate would be a hole. Its rules are held over generated inputs (`tests/test_properties.py`) |
| `src/manuscript_guard/auditing/`, `audit.py` | 48 files, 22,000 lines | `audit`: a report on a paper written without the tool | It reports what a match is worth. It is a separate command, and `check` does not call it |
| `src/manuscript_guard/hooks.py`, the `hooks_*.py`, `guard.py` and `guard_rules.py` | 8 files, 4,600 lines | What runs when an agent tool is about to edit a file or run a command | A hook refuses, asks the person, or adds a note (`src/manuscript_guard/hooks_base.py::_deny`). It reports nothing to `check`, and no gate imports it (`tests/test_reviewing.py::test_no_gate_imports_the_hooks`) |
| `plugin/skills/` | text | Instructions an agent reads | Text. A skill runs nothing |
| `src/manuscript_guard/panel/` | 9 files, 3,500 lines | The one part that calls a model: it sends a review panel's questions to the providers an author lists | No gate imports it (`tests/test_review_plan.py::test_no_gate_imports_the_provider_layer`). What comes back is filed as a review record, and a record's major findings are answered by a person |
| `src/manuscript_guard/lookup/`, `currency/`, `literature/`, `zotero/` | about 14,000 lines | Asking registries about a reference and keeping the answers; reading the reference library | What the registries said is read from the answers kept, and no gate imports the code that asks them (`tests/test_lookup.py::test_no_gate_imports_the_lookup`). One gate does go outside the project's files: G7 (`src/manuscript_guard/gates/citations.py::check_citations`) asks the Zotero running on the same computer, when there is one, about the keys the paper cites. It is asked about citations, never about a number |
| `src/manuscript_guard/build/`, `roundtrip.py`, `merge.py`, `from_word.py` | about 15,000 lines | Writing the Word document and the submission pack, and bringing a co-author's edits back | `build` refuses when `check` fails. An edit brought back is written to the source, which `check` then reads like any other. Gates read some of the files written here. For instance, G1 reads each `build/*.docx` with the stamp `build` writes beside it (`.source.sha256`), and where the stamp is not the digest of the manuscript, the results files, the literature ledger, the values a person attests, the bibliography, the bound figures' alternative text and the AI-use statement where the manuscript places it, as they are on disk (`src/manuscript_guard/gates/review.py::document_digest`), the document is `document-stale` (`src/manuscript_guard/gates/freshness.py::_check_built_document`); and G4 reads the format of the main document from the pack's `build/submission/MANIFEST.yaml`, which `submit` writes (`src/manuscript_guard/gates/main_document.py::check_main_document`). For the others, search `src/manuscript_guard/gates/` for `path("build")` |
| `src/manuscript_guard/deposit/`, `communicate/`, `proof/`, `sent/`, `vault/` | about 23,000 lines | Sending the paper and its files somewhere, and keeping restricted data out of reach | Most of it acts after `check`, on what it passed. Gates read some of what these parts write, and a reviewer should read the gates that read it. For instance: the deposit's receipts, to which the DOI the paper gives for its files is held (`src/manuscript_guard/gates/data_statement.py::check_deposit_doi`). `design/vault.yaml`, which `vault` writes: G1 holds an input kept in the vault to the digest registered there. The results files `vault release` copies into the project, each with its digest: every gate then reads them as it reads any results, G2 included, so their numbers can be bound in the manuscript. Such a file is held to the records under `approvals/vault-releases/`, which `vault release` also writes: one that read the vault's data and that no record names with the digest it has now is `vault-result-unreleased`, a warning before the internal review and a failure from it on (`src/manuscript_guard/gates/vault.py::check_vault_results`, for the registry and the records). The folder `communication/graphical-abstract/`, which `communicate` makes: where the journal requires a graphical abstract and the folder is absent, a note says so (`src/manuscript_guard/gates/journal_boxes.py::check_boxes`). For the others, search `src/manuscript_guard/gates/` for what it imports from these packages |

Two exceptions to "no model decides" are deliberate. G10 and G11 read a recorded review, and
a review record says how serious each of its findings is. A model may write the record. The
gate checks that the record exists, covers the manuscript as it now stands, and that a person
answered what it calls major. It does not ask a model anything.

## How to check a claim on this page

- **Every gate runs.** Read the one list in `gate_run`. Then
  `tests/test_policy.py::test_a_gate_that_crashes_is_reported_rather_than_dropped`.
- **A stage hides nothing.**
  `tests/test_policy.py::test_a_finding_that_is_not_due_is_demoted_not_dropped` and
  `tests/test_policy.py::test_an_unlisted_code_binds_immediately`.
- **A check that read nothing is not a pass.** `tests/test_reads_nothing.py` lists every gate
  and command with what it does when there is nothing to read.
- **What a gate promises, it catches.** `tests/test_corruption.py` breaks the example in the
  way each gate names and expects the failure.
- **What each feature is and which tests prove it.** [Features](features.md), drawn from
  `docs/features.yaml`.
- **What is known not to work.** `docs/design/known-gaps-index.md` lists the titles; each
  entry ends in `Accepted.` or names the test that pins it.

## What this page does not cover

It does not say that the tool is right about science. No gate asks whether a sentence says
what its source says; that goes to a person ([Working with co-authors](co-authors.md)). It
does not cover the R package under `r/manuscriptguard`, which writes the same results file
from R and is held to the Python emitter by `tests/test_r_emitter.py`.
