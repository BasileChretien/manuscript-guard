# The design gate warns and never blocks

Writing down what you intended before you did it is the strongest single thing available for
the credibility of a result — not because deviating is wrong, but because a deviation that
was declared is a decision, and one nobody recorded is indistinguishable from having tried
several things and reported the best.

Blocking would be the stronger discipline and would be unworkable. Exploratory work is real
work, and a gate that prevents you writing code until a plan is agreed is a gate that gets
bypassed on the first afternoon it costs something. So G12 warns: when analysis code exists
with no plan behind it, and when a plan's section is a heading with nothing under it. A
"Deviations from the plan" heading followed by nothing is the common case, and naming it is
most of the value.

**A plan is written knowing what the data hold.** A plan can set out an analysis of data
nobody has counted: an adjustment for a covariate missing in half the rows, a subgroup of
twelve patients. The author's own script counts them, never the tool, and publishes the
counts like any result under `feasibility.`: the cohort at each selection step, the
outcome's events, the missing values of each planned variable, the date range, the
duplicates. At the `design` stage, G12 warns (`feasibility-not-run`) where the plan's
analysis section says something and no result is emitted under `feasibility.`. It is a
warning, as the rest of this gate is: an author may know the data from a registry's own
report. It is asked at the `design` stage only: from the `analysis` stage on, the results
say what the data hold, and it is not asked, whether anything was emitted under
`feasibility.` or not.

**A panel reads the plan before there are results.** A review panel reads the manuscript,
which exists once the analysis has run; by then the design is spent, and a reviewer who says
the comparison cannot answer the question says it too late. A design round is a panel that
reads `design/plan.md` and the feasibility results at the `design` stage. It is kept apart
from the manuscript's rounds, in `review/design/` (`panel-<n>.yaml`, and
`round-<n>/<reviewer>.yaml` for a reading), so it never counts toward `rounds_required`
and no manuscript round answers it. `manuscript-guard review --record <reviewer> --design
--round <n> --verdict <verdict>` files a reading with the digest of what it read: the
plan's bytes and each `feasibility.*` result's value and display. G12 then says a reading of
a plan that has changed since, or of data counted again, is stale (`design-review-stale`),
until a later round's reading of the plan as it stands supersedes it: a reading of the
same remit, its spaces folded, by the same reader, who for a plain record is the one
`reviewed_by` names, a reviewer's plain records of the remit superseding each other as
well (`design-review-superseded`, information; its open majors still bind);
a reviewer on the panel who has not read (`design-review-missing`); and a major finding not
answered by a resolution or an override with its reason (`design-major-open`). The last is
a warning, and a failure at submission only, as the author decided: what an unanswered
design objection means is the author's to weigh while there is still an analysis to change.
A reading is sealed as a manuscript reading is (`review --seal <reviewer> --design`), and
one changed after its seal is said (`design-reading-altered`), failing at submission. A
project with no design round reads as it did before, counts included.

A design round is read by the models as a manuscript round is: `review --design --run`
plans it from `review/design/`, says what would be sent where, asks, and files each reply
as a design reading, `round-<n>/<reviewer>.<model>.yaml`, sealed and carrying the digest of
the plan it read (`plan_sha256`). What is sent is a list of its own (`prompt.gather_design`):
the paper's facts from `paper.yaml`, `design/plan.md` without its front matter and comments
and with its feasibility results printed into it, and the feasibility results and the counts
of the data checks (`quality.*`, "The data are held to the dictionary"), each under its key.
Not the manuscript, and no result but those: a binding in the plan to any other result, a
value or a table, is sent as written, since a design round reads the plan
before there are results (round 1 of #316: a table the plan bound was printed whole).
Where `paper.yaml` declares a study design (`study_type`), what a plan for that design has
to settle is sent too, under "What this study design needs": each section
`data/study_types.yaml` gives the design, what it says and the guideline item it comes from,
for the reviewer to ask of the plan as far as their remit goes. So a cohort's plan is asked
about its time zero and follow-up, its confounding and its missing data, and a trial's
about its estimand, its randomisation and its interim analyses: the risks of the study type
item 46 asks the remits to name, from one table that G12 and G5 read too. Each
reviewer is told it reads a plan before its analysis is run, and that a major finding is one
the design cannot meet: the instructions are the manuscript round's, rewritten in ten places
and naming no manuscript, so the reply asked for is the same. A
first design round with no panel gets a starter one, a methodologist whose remit names the
study type's risks and a statistician who reads the plan against the feasibility results;
a later design round needs its panel written. The guard hook puts `review --design --run
--yes` to the author as it puts `review --run --yes`, saying that the plan is what goes. A
command that sends both rounds is put with both, and one that does not tell which it sends,
`review $KIND --run --yes`, is said not to: the manuscript's round is named only where no word
of its `review` can hide a `--design`, as a variable can, or a backslash before a `-`.

A design remit read more than once, by several models or by a model and a person, is filed
as a manuscript round's is: each reader the panel lists for the reviewer under `readers` has
a reading of its own, `round-<n>/<reviewer>.<reader>.yaml`, written by `review --record
<reviewer> --design --reading <reader>`, which also lists the reader in the panel. Each is
read and judged on its own: stale, superseded by a later reading of the same remit by the
same reader, sealed, its majors open or answered, and an override of one signed by the
statistician under a key that names the reader. A reader the panel names who has not read is
`design-review-missing`; a named reading that says another reader inside is
`design-reading-misfiled` and not counted; and a file beside the record whose reader the
panel does not name is said (`design-reading-unnamed`) and not read, as is a reading by a
reviewer the round's panel does not list and every file of a round folder with no panel.
A panel's file is named as a manuscript round's is, and another name is no round
(`design-panel-misnamed`).
A named reading is found by its reader's name composed and in lower case, as G11 finds
one, so one filed under other capitals is read, and two files that are one reader's are
said (`design-duplicate-reading`) and neither is read; a misfiled reading has no override
to sign. Until this, a design
panel's named readers were not read at all, and a remit read by two models counted one
reading. As in G11, a reviewer the panel lists twice is said (`design-duplicate-reviewer`)
and read once, with the readers every one of its entries names and its plain record where
one names none, so that one record does not
answer two remits nor its overrides go to the statistician twice; a reading that gives one id to two findings is said
(`design-finding-id-repeated`), since an answer and a sign-off are held to a finding by its
id; and two readers whose names would be filed as one, or a name with no letter or digit,
are `design-reader-unnamed`. All three fail at submission, as G11's do (rounds 1 of #308,
#313 and #315).

An override of a design-round major, a reason given for leaving the objection standing, is
the statistician's to accept, not the author's alone (`sign_offs`): G12 warns
(`design-override-unsigned`) until the statistician `authors.yaml` names signs it, with
`manuscript-guard sign --as <them> --finding G12/design-override/<round>/<reviewer>/<id>`.
The sign-off is bound to the objection's words and the reason, and to its `where`, `ask`
and `overridden_by` where it has them (Basile, 2026-12-14), so a reason rewritten or an ask
changed after it wants it again. An override signed without those its finding has, before
they were written or by a version before they were signed, is signed once again, and the
hint says what the signature did not take rather than that anything changed. A finding with
a resolution needs none: the plan changed to meet it.

**The results the plan promised are reported.** G2 says when the analysis emits a value
that nothing quotes (`unquoted-result`); nothing said when the plan promised a result the
analysis never emitted. A plan may now hold a section headed "Planned results", not one of
the seven, whose list items each open with the key of a result the paper will report, in
backticks: `ror.point`, or `results.ror.point` as the manuscript binds it, or a group,
`ror.*`. The first code span of each item is its key, read up to the next item or the
item's first blank line, and a span with no dot is code, not a key; a key with no dot of its
own is written bound, `results.dose`. Once the stage is past
`design`, G12 warns where a key listed there names no value, table or model the analysis
emitted (`planned-result-missing`; `table.*` and `model.*` name the tables and the models),
or names only values emitted with `quoted=False`
(`planned-result-unquoted`), unless the Deviations section names the key: dropping a
promised result is a deviation, and saying so is the remedy. A section that names no key at
all is a warning of its own (`planned-results-unkeyed`). A plan without the section says
nothing to hold the results to and gets no finding. A heading that is also the Deviations
section's heads the Deviations where the words of a change come first, "Changes to the
planned results", and the list where the planned results do, "Planned results and
amendments".

**The plan is frozen when the first results are written.** A plan rewritten after the
results are known is the pattern of a hypothesis fitted to its results, and it can be told
mechanically. The first time either emitter writes results, it keeps the plan as it stood:
`design/plan.frozen.yaml` holds its text, its digest, the day and the script, and nothing
writes it again; the write hook refuses an edit of it. Counts of what the data hold are not
results here: a write whose values are all under `feasibility.` or `quality.`, with no table
and no model, freezes nothing (`emit.counts_only`, `mg_counts_only` in R), because the plan is
settled on them. The analysis-plan skill asks for a feasibility script first and for its counts
in the plan as bindings, and until #808 that script's write froze the plan before they were in
it, so that doing as the skill says was `plan-changed-after-results` (the bisphosphonates
paper, 2026-11-26; the author chose, the same day, that a feasibility-only write does not
freeze). A key outside the two, a dataset's or a piece of software's among them, freezes as it
did. In a file of its own, beside the plan,
because the results folder is cleared and written again on every run, and a copy kept there
would be frozen again on the changed plan. Written as JSON, which is YAML too, so that R needs
no package to write it. G12 warns (`plan-changed-after-results`) when the plan's words differ
from the copy's and its Deviations section has no entry the copy's did not have: changed with
nothing said. An entry is a paragraph of that section or an item of a list marked by a
bullet or a number, compared by its words without their punctuation. A table, or a list
marked by letters or roman numerals, is one entry, so a row or an item added to it is an
edit of it, and the hint says to add the deviation as a paragraph or an item of its own:
no change goes undeclared by its layout. A number opens an item at the start of a paragraph,
at 1, or one after the item being read, so a line wrapped at a year, "2026. The", stays in its
entry, as one wrapped at an initial, "A. Jones", does. An entry whose words are at least half
the same, in order, as those of one the copy had and the plan has no longer is an edit of it,
each gone entry the edit of one at most: a word or a date changed in an entry already written
declares nothing, and a short entry whose words all change, "None." to "Nothing.", reads as
new (Basile, 2026-12-14; round 1 of #1078 and its fix-only round). A copy kept when the
results folder
already held results, of a run before the copy or after it was deleted, says so (`"late":
true`), and G12 warns (`plan-frozen-late`): such a plan may have been written after the
results, and only version control can tell. The vault's release marks its copy the same way
where the project held results, since the run it releases empties the results folder first.
A plan re-wrapped without a word changed is unchanged, and so is one saved with or without a
byte order mark: both emitters keep the plan without the mark, and G12 compares it without
one. Results with no copy, written before
the emitters kept one, are a note (`plan-not-frozen`), counts of what the data hold aside.
The worked example commits its copy beside its plan, as it commits its results. Until it did, every run of its analysis left the copy in a file git
neither tracked nor ignored, which the next `git add -A` would have committed; a test now
runs the example's analysis and `check` in a copy of its tracked files (skipped outside a git checkout) and fails on any such file. The
test fixture deletes the copy along with the results, so that its run is a first run.

**A plan says what its design needs.** The seven sections are the same for every plan, so a
disproportionality analysis with no case definition or comparator, or a trial with no
estimand, passed. A project names its design in `paper.yaml` (`study_type`: cohort,
case-control, self-controlled, disproportionality, trial, systematic-review,
prediction-model), and G12 then asks the plan for the sections that design needs as well:
the estimand of a trial (ICH E9(R1)), the time zero and the confounders of a cohort
(STROBE, TARGET), the risk windows of a self-controlled design, the deduplication, case
definition, comparator and measure of a disproportionality analysis (READUS-PV). Each
section in `data/study_types.yaml` names the guideline item it comes from and the date that
item was read, and the finding's hint carries it. The same table gives the guidelines the
paper follows, so G5 says (`reporting-guideline-for-design`) when the design is named and
none of them is declared; the reporting-checklist skill shows the table, and a test holds
the two to one another. A project that names no design is asked for the seven, as before.
What the sections say is the author's and the panel's to judge, never a gate's.
