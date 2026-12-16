# A P follows from its statistic

A paper's own results are bound, and their arithmetic is the analysis's. Three kinds of
number are not: a value quoted from another paper, a number typed into the prose, and two
bound values that come from different keys. "t(23) = {{results.crude.t}}, p =
{{results.adjusted.p}}" passes G2 once for each value, and says something no analysis
computed.

A t, F, chi-squared or z statistic with its degrees of freedom gives its P, and the P
printed after it in the same sentence can be held to it. G8 does this in the manuscript as
it prints, each binding replaced by its display; G7 does it in each ledger quote, where a
disagreement means the source's own numbers disagree; `audit` does it in a paper that was
never bound. The P is worked out over every value the statistic's printed digits allow:
"2.45" stands for anything from 2.445 to 2.455, and "p = .041" for anything from 0.0405 to
0.0415. The two disagree (`p-inconsistent`) when those ranges do not meet, and the
disagreement is a decision error (`p-decision-error`) when they fall on either side of the
significance level, the `param.alpha` the analysis emits or 0.05. "p < .05" stands for
anything below 0.05.

A sentence that calls its test one-sided, adjusted or corrected, Welch's,
sphericity-corrected, exact, permutation or simulated, or names a test against a margin, an
equivalence or a non-inferiority one, is read and not judged: the P of
such a test does not follow from the statistic by the textbook formula. All of it is a
warning, and in `audit` it is listed apart and not counted by `--strict`, because a test
can be one of those without its sentence saying so.

The package depends on nothing numerical, and the four distributions need two functions
beyond the standard library, the regularized incomplete beta and gamma functions. They are
written from their definitions in the NIST Digital Library of Mathematical Functions,
chapter 8, whose equations `stats/special.py` names, and they are tested against values
SciPy computed once, outside the package. The two agree to a relative 1e-10.

An estimate printed with its confidence interval is held to it the same way, on the same
three surfaces (`stats/intervals.py`). An estimate outside its own interval over every value
the printed digits allow, a bound transposed past it or an estimate from another analysis,
is `interval-excludes-estimate`, whatever kind of interval it is. And two identities hold
for a Wald interval:

- **A ratio's interval is symmetric on the log scale.** The arm from the lower bound up to
  the estimate equals the arm from the estimate up to the upper bound. A bound misprinted,
  or the crude estimate printed with the adjusted interval, makes them unequal.
  `ratio-interval-asymmetric` is said where they differ by more than 30% of the
  half-width at the least, over every value the three numbers' printed digits allow.
  "ROR 2.6, 95% CI 2.1-3.2" differs by 2.8% as printed and by nothing within its rounding.
- **The interval excludes the null exactly when P is below one less its level.** The null
  is 1 for an odds, risk, hazard, rate or reporting ratio and 0 for a difference; a 90%
  interval goes with 0.10. `p-against-interval` is said where the whole rounding box of a
  bound is past the null and P is on the wrong side of the level as printed, or the reverse.

The 30% was set against the intervals that are not Wald ones and whose sentence may not say
so. A profile-likelihood interval (R's `confint()` on a logistic model) and an exact
conditional one were worked out for 2-by-2 tables, once and outside the package. Their arms
differ by 2 to 7% with tens of events in each group, 11 to 20% with three to five in the
smaller, 23 to 25% with two, and 42% with one. So 30% leaves both alone except at one or two
events, and still finds most misprinted bounds; a crude estimate beside an adjusted
interval, which differ by less, is found only when they differ by a fair share of the
half-width.

A sentence that calls its interval profile-likelihood, exact, bootstrap, permutation,
simulated, Bayesian or credible is read and judged on neither identity. One that calls its
P one-sided, or adjusted or corrected for multiplicity, is not judged on the second.
"Adjusted" alone stands nothing down: it is said of estimates far more often than of P
values, and an adjusted odds ratio's interval is as symmetric as a crude one's. A P is taken
as the estimate's own only where no other interval stands between them, nothing near it
says it is a P for interaction, trend or heterogeneity, and its sentence names no test
against a margin (Basile, 2026-12-02, "Whole sentence"): "hazard ratio, 0.95; 95% CI, 0.85
to 1.06; P<0.001 for noninferiority", as the New England Journal of Medicine prints it, was
read as a contradiction, "noninferiority" being none of the words another test's P goes by,
where "non-inferiority" was one. Those words are still what `interval_words` reads as
another test's name, so a claim beyond its interval beside such a P is still said. The words
between a name and its
estimate do not run across another estimate's name: "No difference in mortality, HR 0.83"
names a hazard ratio, held to 1. Bounds whose signs cannot be read
for sure are not read: "-0.9--0.1" is an en dash in Markdown or a hyphen and a minus.

The words of the sentence are held to its interval as well (`stats/interval_words.py`; item
9 of the borrowed checks, Basile's decisions D9.1 and D9.2 of 2026-11-06). Where an
interval includes its null over its whole rounding box, a sentence that states an effect or
a difference with no hedge, "increased the risk", "was associated with a higher risk", is
`claim-beyond-interval`, and one that calls the estimate significant is
`significance-beyond-interval`: an interval that includes the null at a level no higher
than one less the paper's significance level goes with a P at or above that level. Both
are warnings. A sentence that says there is no effect, "no difference", "did not affect",
"was similar", while a ratio's interval reaches above 1.5 or below 1/1.5 over every value
its digits allow, is `no-effect-from-interval`, a note that names those bounds: such an
interval does not exclude effects that matter. "No significant difference", "a
non-significant increase" and "no evidence of" speak of the test or the evidence and are
left alone, and so is a sentence that hedges or says the estimate is uncertain ("a trend",
"imprecise", "compatible with"), that calls something in it not significant ("higher, but
the difference was not significant"), or that names another test ("the test for
interaction was significant"). The words are lists of this project's own, in
`data/claim_strength.yaml` under `interval`; the hedges and the negations are the ladder's;
another test is named by a word of the list `stats/intervals.py` reads as a P's for
another test (interaction, trend, heterogeneity, homogeneity, inferiority, equivalence,
linearity, global, omnibus) with a P or the word "test" within 40 characters of it, so
"an interaction with warfarin" names none.
A negation turns a word round from up to four words before it, "did not increase", "was
not significantly associated". An interval is judged only where G8 would judge it against
its P: not one the sentence calls profile-likelihood, exact, bootstrap or Bayesian, not
beside a P it calls one-sided or adjusted, not an estimate outside its own interval, and not
at 99% where the paper tests at 0.05. The first two are said of a sentence only where every
interval in it includes its null and every interval it names is one the reader reads, since
its words may be about another estimate; the third is said of each ratio's interval in a
sentence that says there is no effect, up to a word that turns the sentence ("but",
"whereas", "while", "however", "although") or a semicolon.

An n (%) in a table of a paper given to `audit` is held to its denominator
(`stats/shares.py`): the count's own, "640/1200 (53.3)", or the "n = 1200" of its column's
header, the nearest above it in a row with no count. The count over the denominator has to
give the share printed within half a unit of its last place. The table is read as rows of
cells (`text/tables.py`): a Markdown pipe table from the masked text, so that one in a
fenced listing is not a table, and a .docx table as Word lays it out, from marks the reader
puts on the first line of each cell and takes out again, so the text the rest of the audit
reads is unchanged. A cell spanning columns counts as each.

What is read is only a column of shares. A label that names a mean, a median, an SD, an
IQR, a range or a CI, the row's or the one over its rows, or a header that does, bars it,
"%" or not: "HbA1c, %, mean (SD)" holds two numbers that are not a count and its share. So
does a row's label that ends on a unit in percent, "Oxygen saturation, %" or "LVEF (%)",
with no "n" before the "%", for a cell with no "%" of its own and a number no more than 100:
a measure, whose mean (SD) is printed as whole numbers beside the shares, and not "Male sex
(%) | 640 (58.0%)" (rounds 1 and 2 of #314). Of the rest, a cell is read where something
says it is a share: a "%" in the cell, or "n (%)", "No. (%)" or "n/N (%)" in the row's
label, in the label over its rows or in its column's header. A "%" alone in a label is a
unit and says nothing; read as "these are shares", it listed a mean saturation of 96 (3) as
8% of its column (round 1 of #314). Or a cell is read where it is one of a characteristic's
categories: the rows under a label of their own, which may have its P value beside it or a
dash, all of whose shares in its column add up to about 100 (round 2 of #314: a P beside the
label made it a header). Where the longest run of them from the top that adds up to about 100
is shorter than all of them, it is still the categories for letting a share off as a share of
their total, the row after them being the next characteristic (round 2: a row after the
subtypes joined them); but it never says a cell is a share (round 3: a whole-number mean's
running sum with the shares passed through 100, and the mean was listed).

A share is listed only where no reading of it gives the share printed: of its denominator;
of its row's total, where the row's shares add up to 100 across it; or of its categories'
total, where their shares add up to 100 down the column. The last is what the subtypes of
another row are, "Type 1" and "Type 2" as shares of those with diabetes, and what a
characteristic counted among those with data is (round 1 of #314: both were listed as
errors). A row whose label carries a footnote marker, a superscript, a footnote's reference,
a dagger, or which names an n of its own, is listed as uncertain: a note under the table may
give it the patients with data as its denominator. A share that is off says which
denominators it would fit, which is what a share of those with data looks like. Listed with
the other disagreements, and not counted by `--strict`.

A mean of whole numbers is held to its n (`stats/granularity.py`), which is the granularity
test of Brown and Heathers (*Social Psychological and Personality Science* 2017;8:363-9):
the mean of N whole numbers is a whole total over N, so 3.47 is no mean of 28 answers, whose
totals 97 and 98 give 3.46 and 3.50. A mean is possible where some whole total over N is
within half a unit of its last printed place, both ends taken, so that a mean rounded half
up and one rounded half to even are both read as printed. N is the sample size times the
number of items each person answered, where the mean is of their item means. Where N is 10
to the power of the places printed or more, the interval of totals is a unit wide or more
and holds one whatever the mean, so the mean is not assessable and said to be so, not
passed. So it is for a few N just under, whose totals and the ties between them, each read
both ways, print every mean: 8 at one place, 80 and 96 at two, 800, 960 and 992 at three
(round 1 of #331, where the generated tables found 96). Each mean of one unit is tried for
N from half the power up; under half, each total prints at most two means, so some mean is
none. Trailing noughts are places: 2.50 is printed to two.

Nothing reads a mean as one of whole numbers on its own. A paper does not say so, and a
guess from a label, "number of" or "score", would read a mean of rates or of a continuous
scale as a misprint. So the author says it. In the literature ledger an entry takes
`mean_of_whole_numbers: {n, items}`, and G7 holds the value, as its quote prints it, to
them: `quote-mean-not-possible` (a warning) where no total gives it,
`quote-mean-not-assessable` (a note) where N is too large or the value is not a decimal. In
`audit`,
`--whole-numbers` names the rows of a table that hold such means, by words of their labels,
matched at word edges in any case. Each cell of such a row shaped as a mean, alone, "3.47
(1.20)", "3.47 [1.20]" or "3.47 ± 1.20", a minus sign read as one, is held to its column's n,
read from the header cells as the shares read theirs. A mean that does not fit is listed
with the disagreements, with the totals either side and the nearest sample sizes it fits,
below and above, since a mean of those with data has a smaller n than its column; one not
assessable is listed apart, and a label under which no mean was read is said. A row whose
label carries a footnote marker or names an n of its own is uncertain. Every cell that is
not a mean is read for the n it names, in a named row too: a header whose first cell is the
scale's name, "Pain score | Treated (n = 28)", is still a header (round 1 of #331, where
it was read as a row of means and nothing under it was read). The row's own n is not
taken for its means: with two columns it would name one of them. The rows are held over
generated tables (`mean_tables` in `tests/generated.py`), with a row of every kind in each
and a pair of means half a unit from a total.

An SD printed with such a mean goes further (GRIMMER: Anaya, *PeerJ Preprints* 2016,
doi:10.7287/peerj.preprints.2400v1). The squares of n whole numbers add up to a whole number
of the parity of their total, and to no less than the squares of the total spread as evenly
as it can be, so only some SDs can be printed: 18 numbers whose mean is 3.44 have an SD of
2.45 or 2.48, never 2.47. `sd_possible` is a port of rsprite2's `GRIMMER_test` (ATTRIBUTION.md
has the version and the licence), its rounding rules kept and its arithmetic made exact.
That is enough from five numbers on. For two to four, a sum of squares of the right parity
and size can still be one no numbers have: three whole numbers totalling 13 can have
squares summing to 69 or 73 but not to 71, which a mean of 4.3 with an SD of 2.7 needs. There
`sd_possible` tries the samples, the greatest number and for four the next one value after
another and the last two worked out, and says the SD is not assessable past 100,000 of them;
the SDs a finding offers as nearest are samples' too. This came from holding GRIMMER to
scrutiny 1.0.0 (`tests/test_oracles.py`), which tries samples for n under 5 as well.
In `audit --whole-numbers` the SD of each mean GRIM leaves possible or cannot tell is held to
it and its column's n: one that cannot be is `sd-not-possible`, a warning `--strict` does not
count, as a mean that cannot be is a disagreement it does not count; the SD of a mean GRIM
rules out is not said again. In the ledger, `mean_of_whole_numbers` takes `sd`, a string so
that its noughts are kept, printed in the quote, and G7 says `quote-sd-not-possible` (a
warning) or `quote-sd-not-assessable` (a note). The mean and SD of numbers each 0 or 1
follow from how many are 1 (DEBIT: Heathers and Brown, 2019, osf.io/5vb3u, no DOI): k ones
among n have the mean k/n and the sample SD sqrt(k(n - k) / (n(n - 1))), the one that paper
uses. `audit --binary` names the rows of such means, or proportions, with their SDs, and each
pair is held to the other and to its column's n (`binary-not-possible`); in the ledger,
`mean_of_binary_data: {n, sd}` (`quote-binary-not-possible`). rsprite2 has no DEBIT, so it is
written from the paper; both ends of each half unit are taken, as for GRIM and GRIMMER. A
spread the row's label, the header over its column or the header's first cell names as no SD,
"mean (SE)", is held to nothing (`auditing/spreads.py`). None of this reads an emitted
result, which the analysis computed itself. The rows are held over generated tables
(`sd_tables`), with an SD rounded down and one up from real answers, one between two
that such numbers give, the population SD of binary data where the sample's differs, a
standard error named in a label, over a column and over a table, and a row of the wrong n.
A mean and its SD for a variable that cannot fall below a floor are read the same way in
`check` and in `audit` (`stats/skew.py`). Altman and Bland (BMJ 1996;313:1200) note that
for a variable that cannot be negative a mean less than twice its SD shows skewed data, and
the Cochrane Handbook (section 10.5.3) gives the check from a floor other than zero: the
mean minus the lowest possible value, over the SD, below 2. In `check`, G15 reads it for a
mean that names its variable with `variable=` and each SD of it (`spread="sd"`, `of` the
mean), the floor being the `range.min` the data dictionary gives the variable;
`mean-sd-skewed` warns at every stage, and `skewed_ok="<reason>"` on the mean stands it
down, a sentence and not a blank. A `variable=` with no entry is G16's `not-in-dictionary`.
In `audit`, `--non-negative` names the rows, by words of their labels as `--whole-numbers`
does, and each cell printed as a mean and its SD is held to 0; one less than twice its SD
is listed with the disagreements. What can be said exactly decides whether a cell is read,
and what is unsure is said as not read: an SE or a change is not read, a mean or an SD
named by the label or the cell's header is, a category is not, and in a table that says
n (%) a cell whose first number is whole may be a count and is not read. A message cites
Altman and Bland where the floor is 0 and the Handbook where it is another. The limits are
under "Known gaps".
