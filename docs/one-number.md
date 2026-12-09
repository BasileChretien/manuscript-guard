# One number, followed through the code

The example project reports a reporting odds ratio of 3.84. This page follows that one
number from the script that computes it to the Word document, and names at each step the
function that handles it, what would go wrong there, and the test that fails if the step is
broken.

It is the companion to [Reviewing the code](reviewing.md), which says which files carry the
guarantee. A reference is written `file::name`, and a test holds each one to the code.

To follow along:

```bash
cd example
python analysis/00_simulate.py && python analysis/01_disproportionality.py
manuscript-guard check
manuscript-guard build --offline
```

## The path

| Step | Where the number is | Who handles it |
|---|---|---|
| 1 | A Python variable in the analysis script | the script |
| 2 | `results/01_disproportionality.json`, with a digest beside it | `Emitter` |
| 3 | A table of every value, under the name `results.ror.point` | `load_namespace` |
| 4 | A binding in the text, `{{results.ror.point}}` | the author |
| 5 | Checked: the file, the binding, the numbers around it | G1 and G2 |
| 6 | Pass or fail, for the stage the paper is at | `apply_stage` |
| 7 | "3.84" in `build/manuscript.docx` | `assemble` |
| 8 | Computed again and compared | `verify` |

## 1. The analysis computes it

`example/analysis/01_disproportionality.py` reads `data/reports.csv` and computes the odds
ratio as an ordinary float, `3.843972469205093`. Nothing of the tool is involved yet.

## 2. The emitter writes it, with what made it

The script publishes the value through the emitter and never writes the file itself:

```python
em = Emitter(__file__, ci_level="95%")
em.interval("ror", ror, low, high, digits=2)
em.write()
```

`src/manuscript_guard/emit.py::interval` records three values, `ror.point`, `ror.ci_low` and
`ror.ci_high`. Each keeps the full value and the text to print, here `3.84`, because
`digits=2` was given. A float with no rounding stated is refused
(`tests/test_emit.py::test_a_float_must_say_how_it_rounds`), so the number of decimals is
decided once, in the analysis, and not by whoever types the sentence.

`src/manuscript_guard/emit.py::write` writes the file. Beside the values it records the
script's path and SHA-256, the SHA-256 of each input the script declared, the commit, and
the time. Then `src/manuscript_guard/digests.py::write_digest` writes
`01_disproportionality.json.sha256`, the digest of the file just written.

**What could go wrong here.** Someone opens the JSON and changes 3.84 to 4.84. The digest no
longer matches, and step 5 fails with `results-edited`. Someone writes a results file by
hand with no digest: step 5 fails with `no-digest`.

## 3. The values are loaded into one table

`src/manuscript_guard/contracts/__init__.py::load_namespace` gives one table of every value. The
files under `results/` are read by `src/manuscript_guard/contracts/results.py::load_results`,
and the values recorded from the literature by
`src/manuscript_guard/contracts/literature.py::load_literature`. Our number is in the table
under `results.ror.point`. A value from a published paper would be under `lit.` and its
name. One more entry is there where the manuscript places it: the statement the build
writes from the project's records.

This table is the only place a binding is looked up, for the check and for the build alike.
That is why the two cannot disagree about what a binding means.

## 4. The author writes a binding, not the number

In `example/manuscript/main.md` the sentence is:

```text
The reporting odds ratio was {{results.ror.point}}
(95% CI {{results.ror.ci_low}} to {{results.ror.ci_high}}).
```

The author never types 3.84. `95%` is typed, and it passes because a confidence level is on
the list of conventions (`src/manuscript_guard/data/conventions.yaml`).

## 5. `check` reads the source

Every command that checks comes through `src/manuscript_guard/running.py::gate_run`, which
calls each gate from one list. Two gates concern our number.

**G1, the results file** (`src/manuscript_guard/gates/freshness.py::check_freshness`):

| It asks | If not | The test that breaks it |
|---|---|---|
| Is the file's digest the one the emitter wrote? | `results-edited` | `tests/test_corruption.py::test_hand_edited_results_file_is_caught` |
| Is there a digest at all? | `no-digest` | `tests/test_corruption.py::test_a_hand_written_results_fragment_is_caught` |
| Is the script the one that wrote the file? | `script-newer` | `tests/test_corruption.py::test_modified_analysis_script_is_caught` |
| Are the inputs the ones it read? | `input-changed` | `tests/test_corruption.py::test_changed_input_data_is_caught` |

**G2, the numbers in the text** (`src/manuscript_guard/gates/numbers.py::check_numbers`):

| It asks | If not | The test that breaks it |
|---|---|---|
| Does each binding name a value in the table? | `unresolved-binding` | `tests/test_corruption.py::test_typo_in_a_binding_is_caught` |
| Is each typed number a convention or a structural reference? | `unclassified-number` | `tests/test_corruption.py::test_every_binding_when_inlined_is_caught` |
| Is each value the analysis meant for the text used somewhere? | `unquoted-result` | `tests/test_corruption.py::test_unreferenced_result_is_caught` |

The second row is the centre of the tool. `src/manuscript_guard/text/placeholders.py::parse`
finds the bindings; every other number in the text goes to
`src/manuscript_guard/classify.py::Classifier`. If the author had typed `3.84` in place of
the binding, the classifier would find no rule for it and G2 would report
`unclassified-number`. That fails from the `drafting` stage on; before it, at `design` and
`analysis`, it is shown and counted (step 6). The number would be
correct that day. It fails anyway, because a typed result goes stale the next time the
analysis runs, and nothing would notice. The gate does not compare 3.84 with the results to
let it through: a number that passes because it happens to match is what this design
exists to prevent.

The third row runs the other way. A value the analysis publishes and no sentence uses is a
failure too, unless the script marked it `quoted=False`. Without it, a paper could bind five
numbers out of two hundred and be told it is clean.

**If a gate crashes.** `src/manuscript_guard/running.py::guarded` turns the crash into a
finding, `gate-errored`, which fails at every stage
(`tests/test_policy.py::test_a_gate_that_crashes_is_reported_rather_than_dropped`). A gate
that could not check is never counted as a pass.

## 6. The stage decides what fails

All findings go to `src/manuscript_guard/policy.py::apply_stage` with the stage the paper
declares (`design`, `analysis`, and so on up to `submission`). A finding that is not due yet
is shown and counted, but does not fail
(`tests/test_policy.py::test_a_finding_that_is_not_due_is_demoted_not_dropped`). A finding
whose code the table does not list fails at every stage
(`tests/test_policy.py::test_an_unlisted_code_binds_immediately`), so a new check cannot be
optional by accident.

The run is clean when no finding is a failure (`src/manuscript_guard/findings.py::Report`,
its `ok`). `check` then exits 0, otherwise 1.

## 7. `build` writes the document

`build` runs the same `gate_run` first and stops if it fails
(`tests/test_cli.py::test_build_refuses_while_a_gate_fails`).

Then `src/manuscript_guard/build/assemble.py::assemble` takes the same table as step 3. It finds
the bindings with the same `src/manuscript_guard/text/placeholders.py::parse` as the check, and
replaces each by its value's text in a loop of its own: `{{results.ror.point}}` becomes
`3.84`. Pandoc turns the result into `build/manuscript.docx`.

| It holds | The test |
|---|---|
| Each binding is replaced by its value | `tests/test_build.py::test_assembly_substitutes_values_tables_and_figures` |
| No binding is left in the document | `tests/test_build.py::test_the_built_document_carries_no_unresolved_bindings` |
| A document built before the analysis ran again is reported as stale | `tests/test_cli.py::test_a_rerun_analysis_makes_the_built_document_stale` |

`--skip-checks` builds anyway, for an author who wants to read a draft. The file then gets a
name that says it was not checked
(`tests/test_cli.py::test_build_skip_checks_builds_under_a_name_that_says_so`).

## 8. `verify` runs the analysis again

Steps 2 and 5 detect an accident. They do not stop a person who edits the file and writes a
new digest. `manuscript-guard verify` answers that: it runs the analysis into a scratch
folder and compares each value with the one on file (`src/manuscript_guard/verify.py`,
`tests/test_verify.py::test_a_re_signed_edit_is_caught_even_though_g1_passes`).

It is a separate command because it runs the project's code, which `check` never does, and
because it takes as long as the analysis.

## What this path does not show

- **Whether 3.84 is the right analysis.** The tool holds the number to the code that made
  it. Whether the code computes what the Methods say is G9's question and, in the end, a
  person's.
- **Whether the sentence says what the number means.** "The odds ratio was 3.84" and "the
  risk was 3.84 times higher" bind the same value. No gate tells them apart.
- **A number in a figure or a table.** Figures go through G3 and tables through the
  emitter's `table`; the idea is the same and the code is different.
- **A LaTeX manuscript.** The binding is written as a LaTeX command and found by another
  reader; see [LaTeX](latex.md).
