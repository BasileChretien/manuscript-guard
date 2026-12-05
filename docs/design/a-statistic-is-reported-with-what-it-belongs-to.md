# A statistic is reported with what it belongs to

A p value means nothing without the estimate it tests, a percentage without the counts it
is a share of, and an estimate without its interval. Bound one by one, each passed G2 alone:
"P = 0.012" in a sentence of its own, "52.1% were women" with no n/N, an odds ratio quoted
everywhere with its upper bound only.

So a statistic says what it belongs to when it is emitted, in both emitters: `of` names a p
value's estimate or a share's numerator, `over` a share's denominator, and `family` the tests
a p value is one of. G2 reads which bindings sit together in a sentence, and nothing of what
the sentence says: a p value quoted in a sentence that binds no estimate of it, or a share in
one that binds neither of its counts, is `quoted-alone`; an estimate emitted with an
interval and quoted in no sentence with both its bounds is `interval-not-quoted-whole`. Both
are warnings: a paper may rightly give a p value again a line after its estimate. Sentences
end where the labels of a spread read them to end (`sentence_stops`): the stop of "s.d.",
"s.e." or "s.e.m." before a number or a word in lower case ends none, so "(s.e. 0.21), P =
..." keeps its P with its estimate. A statistic whose `of` or `over` names a key no fragment
emits is told so, once per quote and whatever the sentence holds, rather than told it is
quoted alone. And the schema holds
what the emitters refuse, so that a fragment written by hand cannot step around these
checks: `over` and `family` only with `of`, and never both on one value.

Multiple comparisons are declared, never guessed. `correction("secondary", "holm")` says how
a family is corrected, and "none" is a declaration too, with its reason. G8 warns on a
family of more than one p value with no correction declared (`family-uncorrected`).
