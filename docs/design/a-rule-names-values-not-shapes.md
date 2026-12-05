# A rule names values, not shapes

The classifier's allowlists are the one place where being generous is the same as being
wrong, and the same mistake has now been made nine times: a rule written to match a
*shape* rather than to name specific *values*, which then swallows a real measurement.
`rate-denominator` took any digit run after "per". `age-band` made the unit optional.
`categorical-label` and `time-label` took any number after a keyword. `author-year-citation`
spanned a whole parenthetical. `software-version` was narrowed from `\d+\.\d+` — which had
classified an odds ratio of 3.84 — to "three or more components", and promptly absorbed
`2.10-7.02`, which is how a confidence interval is written in this field. `confidence-level`
let any three words stand between a level and "CI", so "90% of the reported CIs excluded 1"
and "80% had wide confidence intervals", shares, passed as levels.

Every one of those was caught by a person reading the regex, never by a test, because each
rule only ever had positive cases. `tests/data/rule_cases.yaml` now carries `accepts` and
`rejects` for every shipped rule, and `tests/test_rules.py` fails the build if any rule
lacks a negative case — so a rule cannot be added without someone writing down what it must
not do. Negative cases are checked against the *whole* rule set rather than their own rule,
because `2.10-7.02` was absorbed by `software-version`, which nobody would have thought to
test.

There is one exception to "name the values", and it is worth being precise about why.
`alphanumeric-identifier` matches a general shape — one to three letters followed by digits
— and is safe not by enumeration but by construction: **nothing that begins with a letter is
a quantity.** It covers ICD-10 `K71.0`, ATC `L01XC`, trial registrations `NCT01234567`, and
the named disproportionality statistics `IC025` and `EB05`, and it cannot absorb a
measurement because a measurement is not written that way. Rules that match digits get no
such licence.

A realistic pharmacovigilance Methods section produced 27 findings, 25 of them false: coding
systems, the null value of a ratio and the published signal criteria all read as unexplained
numbers. That is the failure mode that gets a gate switched off, and it mattered more than
any individual rule. What fixed it was four rules — the identifier rule above,
`coding-system-code`, `ratio-null-value` and `disproportionality-criterion` — each written
so that the numbers a paper is actually claiming stay unbound. `IC025 > 0` is a criterion;
`IC025 was 1.42` is a finding. The Methods section now classifies completely and the
Results section is untouched.

Two of them needed care about *span* rather than value. A rule matching from "ROR" through
"excluded 1" would also cover the interval in between — `the ROR (1.02 to 3.84) excluded 1`
— and file both bounds, the actual result, as conventional. `ratio-null-value` therefore
anchors on the comparison word and stops at the end of the clause, which is also what
separates "the interval excluded 1" from "the cohort excluded 1 patient": a null value ends
its clause, a count is followed by what it counts. `coding-system-code` has to reach, since
real prose writes "coded with MedDRA version 26.1; the preferred term 10019663" — so the
bridge between the system name and the code is a whitelist of punctuation, version numbers
and function words. Nothing a measurement can be written as is allowed to sit in it.

An interval's level is named in its forms (a comment on #890, reported by LUgABeEEE;
Basile, 2026-12-02). "Confidence intervals are 95% paired bootstrap over queries" was a
percentage in no output to `audit`, or one of a 0.95 the outputs held, and a number bound to
nothing to G2, for "95% CI" was the one form read. The rules now read a level of 80, 90, 95,
99 or 99.9% before an interval's name, the names of 350 papers' intervals among them (HDI,
HPD, a confidence limit, region or ellipse, a credible region, C.I., and "conﬁdence" or
"confi- dence" as a PDF spells it) and the same form in none of them (an uncertainty or
tolerance interval, a confidence band or bound, a credible band or set, limits of agreement);
a list of levels after "the", "both" or "with" before a plural; "95% intervals", or an
interval made by a named method; one stated by a sentence that opens on an interval's full
name, "Confidence intervals are 95%", where the clause ends at the level or a named method
follows (a sentence opens at the start of the text, after a blank line, or after a stop, a
question or exclamation mark, a colon or a semicolon and then one space, tab or line break, or
two spaces or tabs, or after one of those marks, a closing bracket or quote and one space, tab
or line break: a capital alone, "coverage of Highest Posterior Density intervals was 95%",
opens none); and one after the name, where no bound follows. Between a level and the name stand
only named words: how the interval was made, and a few more. The short forms are read in the
case they are written in, so "95% cis product" and "80% CIS patients" are no levels. On the
corpus and the robustness pool, none held out, this reads 89 levels more in 13 papers and no
number it read before is lost. Each name is written once, in `conventions.yaml`'s `pieces:`,
which the rules name as `<<name>>` and `classify._rules_of` reads into them.

Dates needed no rule at all. A date already binds as one unit, which is what a study period
should do: `em.value("period.start", "2015-01-01", display="1 January 2015")` and
`{{results.period.start}}`. The reported study period ought to be the data's actual range,
so making it traceable is the point rather than the friction — but the finding's hint now
says that, instead of telling an author to bind a year to a result.
