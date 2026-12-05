# Round four, 2026-08-04

Four reviewers, three of which ran their own reproductions. The domain reviewer had no
shell, so every one of its fourteen claims was executed here before being acted on; all
fourteen held. The pattern of this round is worth naming: **most of what it found was in
code written the same day**, by the fixes for round three.

**The composed-cell exemption verified nothing.** It checked the *declared* literal instead
of the cell, so an entry declaring an empty literal exempted whatever the cell actually
said — and `Verbatim`, whose own docstring claimed a script could not build one, was an
ordinary importable dataclass. `check` passed on a table cell reading "True mortality
4281003.55% (fabricated)". Separately, `parts` were folded into one project-wide allowlist,
so a phantom entry in a table with no rows whitelisted its strings in another fragment.
DESIGN had already called this "verified rather than trusted". It was not. It is now: the
fragment records the template, the gate rebuilds the cell from template and parts and
requires the result to equal the text on the page, and a code-list cell — which holds no
number the emitter derived — is checked against the code list published beside it.

**A regression from this same day's performance work.** `$` in `ratio-null-value` had meant
end-of-string inside a 160-character window; under the `re.MULTILINE` the document-wide scan
needs, it came to mean end-of-line. Every manuscript here is hard-wrapped, so "...that
excluded 1\npatient with missing data..." read as the null value of a ratio because of where
an editor wrapped. A value passing by coincidence, in the file whose header says that cannot
happen. `\Z` now.

**Five rule leaks, four of them the shape-not-value mistake yet again**, and one worse:
`is_methods` matched *any* heading in the chain, so a Results subsection called "Sensitivity
analyses" — which most pharmacoepidemiology papers have — re-admitted every `methods_only`
rule, and a reported `p < 0.001` classified as the pre-specified threshold. That is precisely
the failure `methods_only` was built to close, reintroduced through the chain rather than
through the heading text. A Methods-like heading now counts only while no ancestor is a
section that reports what happened.

**A footnote is read where it stands and where it is referenced.** Pandoc prints a footnote
at its reference, and G2 read its text under the section its definition line sits in only,
so a finding referenced from Results and defined under Methods, `p < 0.001`, passed as the
alpha chosen in advance, while the document printed it as a footnote to a Results sentence
(found reviewing #65). `sections.footnote_index` finds each definition's text and its
references, and a number in it must pass under the section where it stands and under the
section of every reference in the same file (`chains_at`, `Classifier.classify_under`; see
Known gaps for another file): a note referenced
from Results fails there, and one referenced from Methods and from Results must pass in
both. `explain`, `bind` and the annotated copy read it the same way. A number is judged in
no fewer places than before, so nothing that failed passes. The first version judged it at
the references alone, and review of #77 found five ways the gates took text for a note's
that pandoc prints where it stands: a `[^n]:` line pandoc reads as the paragraph above's,
paragraphs a list item or a comment holds, a line of no-break spaces taken for blank, a
note nested in another's, and a note referenced from another file. Each let a Results
claim pass at a Methods reference. Judged where it stands as well, each fails as it did.
The note's text is the definition's line, the lines under it up to a blank one or one that
may start a block, then each block after blank lines indented four spaces or a tab; where
that misreads pandoc, it only adds a section to pass in. Each note's reference chains are
found once, one in Methods and one elsewhere at most, since a verdict reads nothing else
of a section: judged under every section referencing it, a note of a thousand numbers
referenced from a thousand sections took two minutes (the fix-only review of #77).

**And the worked example named the wrong guideline.** It claimed STROBE and RECORD-PE;
RECORD-PE is for routinely collected health data and the example is a spontaneous-report
disproportionality study, so the guideline that applies is READUS-PV. It declared neither in
`reporting_guideline:`, used `p < 0.05` as a decision rule, and never demonstrated
`code_list()`. Every new user copies that file. The deeper fault was that **no gate read the
sentence**: an adherence claim is a claim about the paper's own conduct, which makes it worse
than an unbound number, and nothing reconciled it with the checklist actually completed. G5
does now, sentence by sentence, over masked text — so a guideline named in a comment is a
note rather than a claim.
