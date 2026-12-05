# A model is read from its fit, and each variable says what it is

A parameter is one number. A model is a set of decisions: which outcome, which kind of
model for it, which variables, each entered how, against which reference, on which rows. A
Methods section states them in a sentence, and the sentence is written once and never read
against the fit again.

So the analysis records the model as the fit describes itself. `em.model("adjusted", fit,
name=..., description=...)` reads a statsmodels fit made through the formula API, and
`em$model()` an R `lm` or `glm`. Each records the engine (language, class, family, link), the
formula, every term with how each variable entered it (as a number, or as categories with
their levels and reference), the rows used and dropped, the events of a binary outcome by
level of each categorical term, and convergence. A fit the emitter cannot read is refused,
not described: a model typed by hand is the thing this replaces.

**The variables of a term are the data's columns.** `splines::ns(age, knots = knots)` reads
`age`; `knots` is an object of the script, and a variable nobody could declare. Python has
the frame the fit kept. In R a `glm` keeps its data and an `lm` only its call, whose `data`
is read again where the formula was made.

**A comparison is a term of its own.** `I(stage == 'IV')` is true or false of each row. It is
not `stage`: its levels are not the four stages and its reference is no stage, and Python
enters it as categories where R enters it as a number. Each emitter knows it by its syntax
(`==`, `!=`, `<`, `<=`, `>`, `>=`, `in` or `%in%`, at the top of the expression, bare or
inside `I()`, and the negation of one) and marks the term, or the outcome, `comparison`. G15
asks that the variable it reads be declared and holds the comparison to none of that
variable's kind, levels and reference. The mark is the one fact added to the fragment for
it: the gate could not tell a comparison from the expression without reading two languages.

**Grouped data are events among trials.** A binomial model of a table, one row a group, is
fitted to the proportion of each row, and the sum of those proportions is no number of
events. For `successes + failures ~ ...` in statsmodels, and in R for
`cbind(successes, failures) ~ ...` or a proportion with the trials as `weights`, the card
holds `events`, the successes summed over the rows, and `trials`. A card without `trials`
is one observation a row, as every card was. The columns of a grouped outcome are counts,
or their proportion, and are declared so: the binary outcome is each trial's.

The data cannot say what a variable is meant to be. 1 to 4 is a grade, a code or a count,
and an identifier looks like an integer. `em.variable("age_group", "categorical", label=...,
levels=..., reference=..., values=...)` says it, beside the code that derives the variable,
and records what the data held: the levels, the distinct values, the missing ones.

**Facts in the fragment, names derived once.** The emitters write facts and nothing else.
What a model is called (`logistic regression`), the sentence that describes it and the
table that prints it are derived when the results are read, from `data/models.yaml`, in
Python, for both languages. Two emitters naming models would be two lists to keep equal.
The model has two names and two descriptions. Its name (`Adjusted model`) and its
description (what it is for) are the author's, since no fit knows them. Its kind and the
generated sentence come from the fit, and that is what G15 checks the author's words
against. `{{results.model.<key>.kind}}` binds the kind, and `{{table.model_<key>}}` places the
table: the outcome and each variable with the kind it was declared, how it entered, and its
levels with the reference marked. A table the toolkit made from facts is not held to the
rule for typed cells, and is placed or reported like any emitted table.

**What G15 settles.** The comparisons a reader would make if they had the card in front of
them: the outcome is a kind the model is for (a binary outcome under a linear model fails);
each variable entered as the kind it was declared (a nominal code entered as one slope
fails, an ordinal one entered as a trend is a warning); the reference and levels the fit
used are the declared ones; every variable a model reads was declared; the fit converged
and no level of a categorical term is without events; rows dropped for missing values are
stated in the manuscript. Few events for each coefficient is a warning, at ten, Peduzzi's
rule, which the literature has argued over since. The kind of a model the analysis fitted, typed in
the Methods, fails as a typed parameter does, since it is the copy left behind when the model
changes; a kind it did not fit is a warning. Both are read in the prose G14 reads, in any
case, across a hyphen or a line break, and in the plural, and not in a heading, which names
the analysis it heads.

**A longer name is another model.** "Conditional logistic regression" holds the words
"logistic regression" and is not one: no `glm` fits it. Read as the fitted kind it failed,
and the hint offered a binding that misnamed the model. `data/models.yaml` therefore lists
the words that, directly before a name, make it the name of another model (conditional,
multinomial, ordinal, mixed-effects, penalised, Bayesian, zero-inflated, generalised and
their kin), and after one the name is not read at all, as the fitted kind or as a model
that was not fitted. The words that leave the fit what it is are kept off the list on
purpose: "multivariable", "adjusted", "crude", "weighted", and "modified" and "robust"
too, since a Poisson regression with a robust variance is the same fit and "modified
{{results.model.<key>.kind}}" is what to write. A list was chosen over a rule because no
rule knows which adjective changes a model; it is a judgement, and it is kept in the data
file where it can be corrected.

**What it leaves to people.** Whether the adjustment set is the right one, whether an
assumption holds, whether the model answers the question. `manuscript-guard models` prints
each card for that reading: the author's name and description beside the kind and the
generated sentence, and the table of variables. Once a co-author page can carry items, the
card is the item, and its digest covers both descriptions.

**The unit of analysis is declared, and counted from the fit.** A model fitted on several
rows per patient, a visit each, with ordinary standard errors is one of the commonest
statistical errors in clinical papers: every interval is too narrow, and nothing in the
numbers shows it. `em.model(..., unit="patient_id")` names the column of the data whose
values the rows belong to, in both emitters, and the card records how many units the rows
used hold, beside the fit's covariance type: statsmodels' `cov_type`, and "model-based" for
an R `lm` or `glm`, whose fit keeps no sandwich estimate. G15 warns
(`unit-rows-independent`) where there are more rows than units and the fit is neither
cluster-robust (`cluster`, or a HAC by group or panel) nor a mixed model or estimating
equations. The R emitter finds the data in the fit (`glm`) or where the call names it
(`lm`), and leaves out the rows the fit dropped.

**Two models compared are fitted on the same rows.** A crude and an adjusted estimate are
set side by side to say what the adjustment did, and a covariate's missing values drop rows
from the adjusted model only: the change between the two is then partly the rows'. Equal
counts can hide different rows, so each card records a digest of the labels of the rows
its fit used (`rows_sha256`: pandas' index, R's row names). G15 warns
(`models-on-different-rows`) where two models of one outcome, one's terms a strict subset
of the other's, were fitted on different rows. One outcome is the same variables written
the same way, spaces aside: `I(score > 5)` and `I(score > 10)` are two. The same terms on
different rows are a subgroup, by design, and are left alone.

**A Poisson regression of a binary outcome has a robust variance.** Poisson regression of a
binary outcome estimates a risk ratio, and its model-based variance overstates the error;
a sandwich variance corrects it (Zou, Am J Epidemiol 2004;159:702-6). G15 warns
(`poisson-binary-variance`) on a Poisson model of an outcome declared binary, or of a
comparison written in the formula, whose card records model-based standard errors. A fit
with an offset or an exposure is left alone: events over person-time estimate a rate ratio,
and that model's own variance is the right one. Each emitter records the offset on the card,
in the formula or given beside it, where it differs between rows: a constant one, nought or
the log of one person-time for all, is the intercept's and makes no rate.
