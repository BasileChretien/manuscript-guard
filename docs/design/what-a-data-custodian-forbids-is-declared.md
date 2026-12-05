# What a data custodian forbids is declared

Many custodians of health data, pharmacovigilance and claims databases among them, forbid
publishing a count below a minimum, since a cell of two patients in a rare category can name
them, and forbid the data leaving their hands. Neither was written anywhere a gate could
read. `paper.yaml` now says the custodian's minimum (`custodian: {minimum_cell_count: 5}`),
and G2 fails each count the manuscript or the supplement binds that is at least one and
below it (`count-below-minimum`), naming the key, from the `internal-review` stage: a team
reads its own small counts while it drafts, and a panel sent to a model provider is already
outside it. A count is a whole number the analysis emitted with no unit, that is neither a
parameter, a software version nor a label; "3 years" is emitted with its unit and is no
count of people, and nought is no small cell. A display that holds the count back behind a
bound, "<5" or "≤4", its bound a whole number or a decimal, alone or followed by a word,
"<5 patients", passes only where the bound allows every count the custodian forbids: "<2"
or "≤3" under a minimum of five still say the count is one, or at most three, and fail
(round 3 of #275, round 1 of #341). A count the analysis emits as a decimal, 3.0, or with a
unit naming people, "patients", is not taken for one (pinned by
`test_what_the_count_reading_gets_wrong_is_pinned`).

An input is declared restricted where the analysis declares it, in either emitter
(`em.add_input(path, restricted=True)`, `em$add_input(path, restricted = TRUE)`), and the
results record it. G1 fails while git tracks such a file (`restricted-input-tracked`), from
the first stage: a pushed repository is a copy outside the custodian's hands. Git is asked
with a time limit, in English, whose words are read, for the path as written, not as a
pattern ("data[1].csv" is not "data1.csv"), and whatever its case where git ignores case; a
path outside the repository's work tree is not tracked by it (round 1 of #275). git's answer
is read as UTF-8, so a restricted file whose name is in another script or carries an accent
is found, where the system's code page could not read it (round 1 of #341). Where git
cannot be asked, the finding is a warning.

An input is declared synthetic the same way (`em.add_input(path, synthetic=True)`,
`em$add_input(path, synthetic = TRUE)`): simulated data, a dummy extract, a test fixture, on
which an analysis is often written while access to the real data is waited for. A binding
proves where a number came from, not that the data it came from were real, and a number from
such a run passed every gate. G1 now names, for each run that read a synthetic input, the
results of it the manuscript binds (`synthetic-input-quoted`): a warning while the paper is
written, a failure at submission, so that `submit` refuses. A run whose results nothing binds
puts no number into the paper, and is not said. A paper that is a demonstration, a worked
example or a teaching paper, says so in `paper.yaml` (`demonstration: true`): the finding is
then information, and the submission pack's title page says that the data are synthetic. The
example declares its simulated reports and is a demonstration. Nothing guesses that an input
is synthetic from its name or its contents: a declaration is the author's, and a heuristic
would be wrong both ways.
