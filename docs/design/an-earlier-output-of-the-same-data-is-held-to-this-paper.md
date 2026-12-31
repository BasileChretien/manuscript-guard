# An earlier output of the same data is held to this paper

Several papers come out of one database extraction or one cohort: a conference abstract, a
preprint, a protocol paper, the article, a second article on another outcome. A cohort of
1,204 in the abstract and 1,187 in the article, with nothing said, is a number nobody can
account for, and an article that does not say the abstract exists is an undeclared
overlapping publication, which ICMJE asks authors to declare and journals treat as
misconduct. Nothing compared this paper with anything outside it.

`literature/related.yaml` names each earlier output, what it is, and what this paper shares
with it (`data`, `study`, `authors`), as the author says it (Basile, 2026-10-21, the seven
answers below all his). G8 reads it; without it G8 says nothing new, and no count is added,
so a project that keeps none reads as before.

**The earlier work's own files, where an author of this paper made it.** A comparison read
from a PDF is a comparison of what was printed, rounded, with the reader's eye between. Where
an author of this paper is an author of the earlier output, the skill asks for that work's
files: its manuscript-guard project, at the revision the output was made from, or, with no
project, its analysis outputs copied in. The path is the author's answer and is never
looked for. `manuscript-guard related --take <id>` copies the project's results fragments,
its frozen plan, its plan and its data dictionary, as git holds them at that revision (or as
they stand, with HEAD recorded, and a difference from it where git lists one), into
`literature/related/<id>/`, with a record of each file's digest. A file that revision holds
and git does not hand back, its object lost or git past its time, stops the copy and is
named, and an earlier copy stays as it was: left out, it would take its numbers out of the
comparison and nothing would say so. `check` reads the copy and
never the project, so CI and a co-author's machine, where the earlier project is not, give
the author's answer: the lookup's pattern of asking once and keeping what came back. A
copied file whose digest changed, or a file added beside them, fails from drafting
(`related-snapshot-edited`), as an edited lookup record does: a result edited in the copy
compares an invented number. Each digest is taken as an analysis's input's is
(`input_digest`), its line endings folded for `.json`, `.yaml` and `.md`: a plan saved with
CRLF and committed under the `eol=lf` that `init` writes is checked out with LF everywhere
else, and was read as an edit on every machine but the author's (round 1 of #391). A file
whose name begins with a dot, the `.DS_Store` a system leaves, is neither copied nor counted,
and the fragments' `.sha256` beside them are not copied, since nothing reads them there.
`--take` writes over nothing it did not write. Until one of
the three is there, or `files_unavailable` says why they cannot be had, an output that
shares the data or the study with authors warns (`related-files-missing`); one of the same
authors on other data (`shares: [authors]`) is listed for what other checks read of it and
has nothing to compare (round 1 of #391). A project named and never copied warns, and
fails at submission (`related-not-taken`): nothing was compared. A copy of another project or revision
than the entry now names warns, and fails at submission (`related-taken-elsewhere`): it
compared another output than the one named.

**Numbers: every key both emit, and the pairs the author declares.** Through a copy, each
results key that both projects emit and both papers print (`quoted`) is compared. A key
renamed since is paired (`earlier: n_cases`, `here: cohort.n`); keys that share a name and
not a meaning are set apart by pattern with a reason (`not_compared: ror.*`). Comparing only
declared pairs would be quieter, and would never show the difference the author did not
think of. Two values are the same where they print alike, or where both are numbers equal to
nine significant digits, as `verify` holds a re-run: "2.3" and "2.31" of one estimate are
one value printed to other places. A pair naming a key one side does not emit compares
nothing, and warns and fails at submission (`related-pair-unmatched`).

From a published text, or from outputs copied in, the author records each value as the
ledger does: as the earlier output prints it, with the sentence that states it and the
stored copy under `literature/` it is quoted from. The sentence is held to the copy and the
value to the sentence by the ledger's own functions (`related-quote-not-in-source`,
`related-value-not-in-quote`, `related-source-missing`, failing from drafting as the
ledger's do). The printed value is compared with this paper's as a number, to within half a
unit of the coarser of the two printings, where both read as one (grouped by commas or
spaces, a middle dot for the point, a sign, a percent sign, and no zero before the point
in a style that drops it, ".45"), and as text otherwise. A value YAML would read as a number,
`1.50` or `0.00005`, is read as typed, and so is a revision that is a short commit of
digits: read as numbers, `1.50` was `1.5`, which its quote's "1.50" does not state (round 1).

**A difference is explained when the manuscript says why.** The pair or the value records
the reason (`because`) and the manuscript's sentence that tells the reader
(`manuscript_says`), and the sentence is looked for as G13 looks for a quoted change: in
the manuscript with its bindings filled in, without comments, emphasis or line breaks, and
with a binding in the sentence filled in too. A reason the reader is never given explains
nothing to the reader. Explained, it is a note (`related-number-explained`); with a reason
and no sentence found, `related-reason-not-in-text`; with neither, `related-number-differs`.
Both warn and fail at submission. No new reading of text is made: the rule is G13's
`as_quoted` and `rendered_manuscript`, held by the generated inputs already ("as quoted").

**A choice of the analysis that changed is a change of method.** A value the analysis
declared as a parameter or a coding dictionary's release, or a label (a period, a verdict
in words), that differs is `related-method-differs`: a warning at every stage, a note with
a reason (`related-method-explained`), and never a failure, since a method may rightly
change between two papers and the review panel, not a gate, weighs whether it was said and
justified. A software version is not compared: every later paper runs later software.

The same holds of what both projects record of their methods as data (Basile's answer 5).
A model both fitted under one key is compared by its card: its family and link, its outcome
as the formula writes it, and every way it enters each variable, its expression, as what and
its reference ("its family is Poisson/Log there and Binomial/Logit here; it enters sex here
and not there"; `age` and `np.log(age)` differ though both are numerical, and so do `age`
alone and `age` with `I(age**2)`: round 1 of #402). And each section both plans have under
one heading is compared word by word: the earlier plan as it stood when its first results
were written (the copy's `plan.frozen.yaml`, or its `plan.md` where it kept none), this
paper's plan as it stands, each read as G12 reads a plan (its line endings made `\n`, a
byte-order mark left out, and one not in UTF-8 read with what cannot be decoded replaced,
not refused). The sections are read as G12 reads a plan's, and a heading is matched by its own words,
without its number ("2.", "2.1" or "2", not "2019"), emphasis or case. A heading that stands
twice in either plan, a `### Definition` under the Exposure and another under the Outcome, is
not compared, since which answers which would be a guess, and a note says so
(`related-section-ambiguous`): matching by the headings above needed the plan's title told
from its first section, and two rules for that each broke an ordinary plan (rounds 2 and 3 of
#402); words without comments, emphasis or line breaks and in either case,
as G13 reads a quotation (`as_quoted`); and the plans' Deviations and Planned results, which
are each paper's own, are not compared, nor anything under them. A section that reads
otherwise is said with a few words of each side from where they part. Each is
`related-method-differs`, a note with a reason under `methods:` (`model:` or
`plan_section:`, a heading both plans have once, and `because:`), and never a failure. A reason that names no model both fitted, or no section both plans have, explains
nothing and is said (`related-pair-unmatched`). What the words mean is
not compared: two sections that say one thing in other words differ, and the panel's
earlier-outputs remit reads them.

**The data dictionaries, variable by variable.** Answer 5 named the data dictionary as well,
which was on no branch then; #382 brought it. Where both projects keep one (the copy holds
the earlier project's `design/data_dictionary.yaml`, and this paper's is read by the loader
G12 reads it with), each variable both have under one name, its case included, is compared
part by part:

- its definition, word by word, in either case and with line breaks aside. A dictionary is
  YAML, not Markdown, so a `*` or a backtick in it is read as written, which G13's reading
  of a quotation would drop: "ALT above 3*ULN" is not "ALT above 3ULN";
- its type;
- its codes, as the values they give, written out or named by their list alike: a code one
  side has and the other lacks, a code labelled otherwise (in either case), and an ordinal
  scale's codes in another order;
- its unit, as written, its case included, since mg and Mg are two units;
- its range, a bound read as a number where it is one, so that 110 and 110.0 are one bound,
  and as a date or a time where it is one, as the loader reads it: YAML gives an unquoted
  timestamp in ISO form and keeps a quoted one as typed, and `2015-01-01 10:00:00Z` and
  `2015-01-01T10:00:00+00:00` are one instant (round 1 of #415). That reading is the
  type's, so it is used where both sides give the variable one type; a variable whose
  type changed has its bounds compared as written, and a date there and a datetime here
  of one written range is said to differ in its type alone (round 2);
- its standard: another system, or one side with none, is one difference; within one
  system, its release, its level, its term and its code each (the level and the term in
  either case);
- what it is derived from, in any order, and its derivation, word by word as a definition.

The study period, the dictionary's own, is compared as well, and one given on one side only
differs. Each variable that differs is one `related-method-differs` that says every part
that does ("variable hepatic: its MedDRA version is 26.0 there and 27.1 here"), and the study
period one of its own; each is a note with a reason under `methods:` (`variable:`, the name
both dictionaries write, or `dictionary: study_period`) and never a failure. A reason that
names a variable not in both, or a study period neither gives, explains nothing and is said
(`related-pair-unmatched`). A dictionary on one side only is compared with nothing, and
nothing is said. One that does not read, on either side, is said in a note
(`related-dictionary-unreadable`), and nothing of either is compared: this paper's own is
failed by G12 as `dictionary-invalid` already, and the copy's is what the earlier project
held at that revision, which only another revision can change.

**An overlap of data or study with authors is disclosed.** It is disclosed where the
manuscript cites the earlier output (its citekey, in a citation a reader sees, comments left
out), or where `disclosed_by` gives the manuscript's sentence that says so, found as above,
for an abstract a journal does not want cited. Undisclosed, it warns and fails at submission
(`related-undisclosed`). The covering letter is begun with each of them named, `check` warns where
it names one no longer (`letter-overlap-undeclared`), and `submit` lists those left to declare.

**The supplement is held as the main text is** (Basile, 2026-10-21): cohort counts and
definitions often stand in an eTable or the eMethods. On this paper's side, values are
compared by results key wherever they are printed, so a count bound only in
`manuscript/supplementary/` is compared like any other, and a sentence that explains a
difference or discloses the overlap, or a citation of the earlier output, counts in the
supplement as in the main text: G8 reads the manuscript's files as every gate that reads prose
does. On the earlier output's side, a copy holds every result its project emitted, those its
supplement printed among them, and a value read from its text may be quoted from its
supplement stored beside it (`sources/<citekey>-supplement.pdf`).

`manuscript-guard related` prints every value compared, both printings and what came of it,
and `--json` the same with the findings: what the author and a panel read, beside what
`check` decides.
