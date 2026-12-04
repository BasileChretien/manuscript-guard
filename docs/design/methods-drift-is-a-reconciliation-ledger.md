# Methods drift is a reconciliation ledger

Methods sections go stale in a specific way: the analysis changes, and nothing forces the
prose to follow. Nobody re-reads their own Methods.

No checker can read code and prose and decide whether they agree. G9 therefore records
something it *can* verify — that a person read the Methods against the analysis, and
whether anything has changed since. `methods.lock` holds a digest of every analysis file as
it stood at that moment; the gate compares and names **which files** changed, so the
re-reading is targeted rather than a vague instruction to check everything.

Digests, not timestamps: copying a tree or re-saving a file is not a change.

The claim is modest and true. It does not verify that the Methods are correct. It verifies
that somebody looked, and that nothing has moved since they did — the same bargain as the
figure review and the literature attestation. Reconciling without reading makes the file a
lie, and the skill says so in those words, because a machine-checkable lie is worse than no
check.

The lock can also carry parameters that must appear in the prose — the significance
threshold, the software version. Presence, not correctness, but those are exactly what a
reviewer queries and exactly what is left behind when an analysis is redone.

**A section that counts as present is a section that is read.** G4 counts a required
section present by finding its name in a heading, and so "2. Methods" and "Patients and
methods" answered a required Methods section. G9 found the Methods by a pattern of its own,
"Methods" or "Materials and methods" at the start of a heading, and under either of the
others it compared the lock's parameters with no text: a wrong `alpha: 0.07` was reported
under "# Methods" and passed under "# 2. Methods", with nothing said. Since 2026-10-14 one
test says which heading is the Methods, `text/section_names.py`. Its words are G4's own, a
title holding "methods", so "2. Methods", "**2. Methods**", "Materials & methods" and
"Patients and methods" are the Methods to G9 as they always were to G4. Two earlier drafts
said it by the words of a title, and each failed review: one left out headings G4 had always
counted, the other took a paper's title for its Methods. What decides between titles holding
the word is where they stand. A heading inside the abstract is the abstract's, and one under
a heading that names another part of the paper ("Limitations of existing methods" under the
Introduction) belongs to that part. One over another part is no Methods either:
"# Statistical methods for signal detection", a paper's title written as a heading over
`##` sections, is over its Results, and G9 read that whole paper as the Methods, a wrong
parameter in the Results among them. Of the headings left, one named as the Methods, by a
name of G2's, comes first, its name read here as a reader sees it though G2 reads it as
typed: "(3) Methods", "**2. Methods**" and "Materials & methods" came after "Limitations
of existing methods" standing before them (round 3 of #246). G4 uses the test for a required
section named "Methods", G9 reads the
first such section of the main text, and a project with analysis code and no such heading is
told so (`methods-not-found`, a warning). G2 and G15 read the Methods as places, where a
heading names the method without the word ("Statistical analysis", "Study design"); they
take numbered headings and
"<anything> and methods" too now, and never a heading that also names the results:
"Methods and results", a research letter's combined section, let every threshold convention
through under its results. They read fewer headings than G4 counts, and a Methods they miss
makes them report a number, not pass one.

**The supplement's Methods are read with the paper's.** Every gate read
`manuscript/supplementary/`, and G9 read the Methods of the main text alone, because G4's
required section is the main text's. A parameter of the lock that eMethods stated was
reported absent, and in a paper whose Methods are all in its supplement, as a research
letter's often are, the lock's parameters were compared with no text: a wrong one was told
only as `methods-not-found`. Since 2026-10-21 (Basile's choice) G9 keeps one ledger. It reads
the main text's Methods as before, then, in each file of the supplement, every section that
the main text's Methods would be found as: a heading holding "methods", "Supplementary
methods", "eMethods 1. Data source", "S1 Methods" or "Appendix 1: Methods", with no Results
heading over it. Every one and not the first, since a supplement numbers its Methods and puts
its tables between them. Of each it reads its own text and that of each section under it
that names a method too ("Statistical analysis", "eMethods 2"), and not everything under it,
as it reads the main text's Methods. A supplement often has "Supplementary methods" over all
of it, as the example's has: its tables, a paragraph of results, its reporting statement. As
first written, the whole of such a file was the Methods, and a P the paragraph reported
passed G2 as a threshold chosen in advance, which main failed as unbound (round 1 of #395;
Basile then chose the narrower reading for G2, G15 and G9 alike). A parameter of the lock
is stated where either states it. The rest of the supplement is not read for one: an eTable
holds numbers of every kind, and a parameter matched in one would be no check. G4's required
Methods are still the main text's. The anchors were read in every file already, so a claim
in the supplement was held to its step, and a step pointed at from there was one some text
describes. The supplement's paragraphs that point at no step are now listed by
`methods --explain` with the main text's, where G2 reads them as the Methods.

G2 and G15 found the Methods by names of their own (`classify.METHODS_SECTIONS`), none of
them a supplement's. Under "eMethods 1" a threshold typed as a convention was a number
nothing classified, with the wrong advice, and the kind of the fitted model typed there was
never read. `classify.SUPPLEMENT_METHODS` holds the supplement's names: "Supplementary",
"Supplemental" or "Online methods", "eMethods" and "S1 Methods", each with a number or the
title of its part after it, and "Methods" under the label of an appendix or a supplement
("Appendix 1: Methods", "Appendix S1. Supplementary methods", "Supplement 1. eMethods 2").
`is_methods` takes them where one opens the run of headings, innermost outwards, that each
name a method: under "eMethods 1", or "Supplementary methods" over "Statistical analysis",
and not under "Supplementary methods" over "Table S2. The adjusted model". The main text's
names hold everything under them, as they always have. G9's paragraphs that point at no step
are found under the same headings. A name G9 reads and these do not, "Supplementary methods
and results" or "Detailed methods", is read as the main text's "Methods and results" is. No supplement's name puts a heading first
among the main text's Methods: in a main text with "Laboratory methods" and then
"Supplementary methods", the first is still the one read.

**A lock read against the main text alone stays valid, and is said of.** The lock holds no
digest of the Methods: the analysis files' digests, the parameters, and each pair's words and
its code's digest. Reading the supplement makes no lock wrong and needs no migration. But a
lock written when G9 read the main text's Methods alone may vouch for eMethods nobody read
against the code. `methods --reconcile` now writes `manuscript-guard/methods-lock/2`. A lock
of `/1`, or of no schema or an empty one, that records the files, in a project whose
supplement has Methods,
is said of once, `methods-supplement-unreconciled`, a warning at every stage that names the
supplement's files, and its files and pairs are held as before. `methods --reconcile <step>`
leaves the files and their schema as they were, since nobody read the files again. A lock of
pairs alone claims no reading of the files and is written `/2`.

The abstract is found the same way for G4's limit and its headings, G14's regions and the
word count: "Abstract" or "Structured abstract", numbered or not, or the title the
journal's profile gives it (`structure.abstract_title: Summary` for The Lancet). With a
limit on the abstract and no heading naming one, G4 says so (`abstract-not-found`, a
warning): the limit was checked against nothing and the abstract counted as main text. And
the headings inside the abstract are the abstract's. A structured abstract's "Methods" and
"Results" answered the journal's required sections in a paper whose body had neither.
