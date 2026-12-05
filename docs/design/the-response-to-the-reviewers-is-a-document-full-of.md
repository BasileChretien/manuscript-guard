# The response to the reviewers is a document full of unchecked claims

Every other gate checks the manuscript. G13 checks the letter that goes with it.

A point-by-point response is made almost entirely of statements about the paper: "we have
revised the Methods", "the analysis has been rerun", "Table 2 now reports the counts". Each
is a claim nobody verifies. The journal cannot see the diff, and the authors wrote it from
memory at the end of a long revision. **The commonest failure is not dishonesty — it is a
response written before the change, and the change then made differently, or not at all.**

So a revision round records the manuscript as the journal received it, one digest per file,
and each response names what changed because of it. A claim that a file was revised is
checked against whether that file differs from what went out; a claim about a results key,
against whether the key exists. A point with neither a change nor a recorded rebuttal is
unanswered — "Done." names nothing and can be checked against nothing.

When the points come from a document this tool built, the anchor comes with them. A Word
comment records which paragraph it marks, and paired with the invisible paragraph
identifiers that turns "reviewer 2 said something about the Methods" into a point that knows
where it applies — so the round also stores a per-paragraph baseline, and a response claiming
a revision can be asked the tighter question. A file differing is satisfied by any change
anywhere in it, and a paper's Methods is one file.

The baseline is the whole mechanism, which is why `respond --open` says so: open the round
before revising, or there is nothing to compare with.

**A reasoned rebuttal is a complete answer.** Disagreeing with a reviewer is often the right
thing to do and is not the same as ignoring them — the same bargain as `overridden` on an
internal finding. What is enforced is that the reason exists and is not blank, and the
response document prints it in the author's own words rather than inventing agreement.

Severity follows the internal panel: an author part-way through a revision must still be
able to build something to read, so ordinary work warns and a resubmission fails.

**The letter is checked like the manuscript.** It goes to the journal with the paper, and
`response` and `rebutted` were printed in it word for word: "the adjusted OR is now 2.31
(95% CI 1.40 to 3.80)" typed into a reply went out unchecked, the core rule with a hole in a
document we send. G2 now reads the authors' own words in each round, the `note` of each
change as well (round 1 of #266), as it reads prose, in a
section of their own, so the Methods' conventions, an alpha among them, do not pass a
reply's "p < 0.001". A reply binds its results with `{{results.<key>}}` and `{{lit.<key>}}`,
which the letter fills in; a typed one is `reply-unbound-number`, which fails at submission,
since the letter is written while the analysis is run again. A number after a word that names
a place, "lines 120-125", "Reviewer 2", "comment 1.3", "page 4", is that place, and no binding
could give it. The reviewer's `comment` is the reviewer's, and is not read.

A reply that says the text "now reads" something names it as a `text` entry in `changed`,
with the `quote` and, where the reply says where, the `section`. Parsing "now reads" out of
the prose was the alternative, and it would have missed every other wording. The quote is
looked for in the manuscript as it renders now; in the section named, found by its heading;
and not in the copy of the manuscript as the journal received it, which `respond --open`
writes beside the round, rendered, in `revision/round-<N>/submitted/`. Digests could not
say whether a sentence was already there. A copy, not the commit: CI clones one commit
deep, and a round may be opened from a tree with changes not yet committed. A quote is
compared as a sentence, not as Markdown: comments, the marks of emphasis and code, and the
wrapping of lines are left out on both sides, and a binding in the quote is filled in.

What else must not reach a journal in a reply: G6's artefacts (all but the assistant's
register, since "Certainly, we have revised the Methods" opens many a reply); the tool's
name; a gate with one of its finding codes; a place in the source files, `main.md:120`,
which the journal never sees; the marker `[AUTHOR: ...]` that the `reviewer-response` skill
writes where the author still has to supply something; and the template's own text in a
`comment`. Each warns during the revision and fails at submission, as the rest of G13.
