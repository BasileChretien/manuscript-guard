# A choice the code makes is declared, bound and read

The ledger records that someone looked. Some of what they look for needs no reading: the
alpha, the minimum number of cases, the software version. These are choices made in the
code and stated in the Methods, and typed there they pass G2 as conventions or as the name of
a thing. `explain` on the example showed `0.05 convention alpha-level` and `3 convention
disproportionality-criterion`: the gate had agreed not to look at the two numbers in the
Methods most likely to drift from the code. The example's own Methods had already drifted.
They defined a signal as at least 3 cases with a lower bound above 1, and the code computed no
signal at all.

So the analysis declares them, in both emitters: `alpha = em.parameter("alpha", 0.05)` records
`param.alpha` and hands the value back for the code to use. `em.software("statsmodels")`
records the version the run imported, and refuses a distribution the run never imported. The
Methods bind both. A version is the environment and not a result, so `verify`, re-running the
analysis on another machine, reports a version other than the one on disk as a warning
(`rerun-other-software`) and holds every other value to agreeing. Which values are versions
it reads from the re-run, so a fragment edited to call a changed result "software" is still
a difference. A fitted model's last digits are the machine's too: an iterative fit
on macOS and on Linux agree to about fifteen digits and not to the last bit. So verify holds
a float to agreeing in nine significant digits, and its display, which is what the paper
prints, to agreeing exactly. G2 fails a declared value typed instead: a Methods-only
convention whose number equals a parameter, or a software version equal to a declared one.
Only the Methods-only conventions count, because they are the thresholds an author chooses in
advance; the `2` of a `2 x 2` table names a structure whatever a parameter equals. A figure
typed against a letter, of any alphabet, is part of a name too. The convention that accepts
"I2 > 50%" covers the name of the statistic with its threshold, and read from its first digit
`I2` stated 2: an analysis that declared a parameter of 2 was told to bind the name, and one
that declared none of 2 was told `I2` was a threshold no parameter has. A name states no
number and is no threshold. The figure after it is, in an atom of its own or in the name's
(`I2>50%`).

**Declared is not used.** A parameter bound in the Methods prints the right number for a step
the code may not take, which is exactly what the example's signal criterion was. Each
emitter therefore reads the code round the call to `parameter()`, Python with its `ast` in
the file the call stands in, R with its parse data in the script the emitter was given,
and records whether the value handed back is read again (`read`). The
value thrown away, or assigned to a name nothing in its scope reads, is `false`, and G2 fails
it from the `analysis` stage. Where the value goes somewhere the reading does not follow, as
onto a class or into a list, nothing is recorded and nothing fails: a parameter kept as
`Settings.ALPHA` was once looked for as a name, found unread, and failed in use. A value
read again is not shown to change anything. It can be
read in a `print`, or in a branch that never runs, or compared with data it never decides
for. Perturbing it and re-running would not settle that either: a threshold of 3 cases with 77
cases in the data changes no result whether or not the code applies it. The record says what
was established, a read, and nothing more.

**A copy that no longer agrees is named, not failed.** The rule above finds a typed copy only
while it still equals the parameter. Once the analysis declares parameters, a Methods
threshold equal to none of them is reported as `threshold-undeclared`, a warning. It is either a
choice the code makes and does not declare, or the copy left behind by a change, and which
one is a question for the author.

A threshold is not a measurement, so a float parameter is written as typed (fifteen
significant digits, in both languages) unless `digits` or `display` says otherwise: 0.025
rounded to two places is 0.03, a different test.

**A coding dictionary is declared like a version.** "Events were coded with MedDRA version
26.1 and drugs with WHODrug Global B3 2025" passed `26.1` as a software version tied to
nothing, and failed `B3` and `2025` with no declared way to bind them. In a
pharmacovigilance paper the release of MedDRA decides which preferred terms exist. So
`em.dictionary("MedDRA", release_file=...)` records `dictionary.meddra` with the role
`dictionary`, in both emitters, and digests the file it names as an input, so that a new
release is a change G1 sees. MedDRA's ASCII release states its version in
`meddra_release.asc`, the first `$`-separated field of its first line, and the emitter reads
it from there; another dictionary's release is given, and checked against nothing, and R
refuses one that is not a single value. G2 fails a declared release typed where the
dictionary is named within a few words before it on its line (`typed-dictionary-release`),
with or without a `v` before it ("MedDRA v26.1"), and only there: "2019" is the release of
ICD-10 and the year of many other things.
