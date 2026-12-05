# Reading the figure

Some errors in figures are invisible to every parser. A truncated axis that makes a small
difference look decisive. A legend naming a series the plot no longer contains. A caption
describing the figure the author meant to make. Every number can trace to the results and
the picture can still mislead.

So the reading is delegated to a model or a person, and `figures/<name>.review.yaml`
records it: who reviewed it, when, seven required checks, findings, and a verdict. G10
enforces what can be enforced mechanically — that a review exists, covered all seven checks,
and applies to the figure as it now stands. **It cannot verify that the review was any
good.** Same bargain as `literature/attested.yaml`.

Two details worth stating plainly, because both were overstated here before.

A per-check `note` is *optional* in the schema, though the schema's own description explains
why it should not be ("a check marked ok with no note is indistinguishable from a check
nobody performed"). It is left optional deliberately — requiring prose produces prose — but
it means the record can be thinner than this paragraph once implied.

And G10 does more than check that the record exists: it reads each finding's own `severity`
and applies it, so a finding recorded as `fail` fails the run and the same observation
recorded as `info` does not. G11 does the same with `severity: major`. That is what "the
record is the contract" means, and it is the one place a model's output can change a
verdict — worth naming, since the README's deterministic-code claim is otherwise absolute.

Two normalisations make review currency workable. Render timestamps and randomly generated
element ids are excluded from the digest, so re-rendering an unchanged figure keeps its
review current while a real change invalidates it. Without that, every build would mark
every review stale, and an author would learn to ignore the gate.

The worked example earned this the hard way. Its first review returned `concerns`: the
manuscript said Figure 1 showed the estimate "against the comparators" and the figure had
one row. Every other gate passed it, because every number in the figure was correct. The
sentence was what was wrong.
