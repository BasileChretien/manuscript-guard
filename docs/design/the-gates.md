# The gates

All deterministic, all runnable in CI without Claude.

| | Gate | Fails when |
|---|---|---|
| G1 | Results freshness | a results file whose script, or an input that script declared, has changed since it was written; a dataset's date pinned to other data than the results were computed from |
| G2 | Number classification | a numeric token is unclassified, or a display value has no bound claim |
| G3 | Figures | a number in a figure's output or in its source is not traceable to results |
| G4 | Journal profile | word counts, structure, reference style, required statements |
| G5 | Reporting checklist | a checklist item is unaddressed, or its quote is not under the heading it names |
| G6 | AI-writing lint | banned constructions and cadence tells; words to the reviewers left in the paper |
| G7 | Citation integrity | unpinned or unresolvable citation key; literature claim with no stored source |
| G8 | Cross-artifact consistency | a quantity differs between abstract, results, table and figure |
| G9 | Methods drift | analysis code changed since the Methods text was last reconciled; per step, a step or the text pointing at it changed since the pair was read |
| G10 | Figure review | a figure has no current review, or its review raised concerns |
| G11 | Panel review | no review round, a stale review, a file nobody read, or an unanswered major finding |
| G12 | Methods appropriateness | the analysis plan does not answer the question asked |
| G13 | Response to reviewers | a point unanswered, or a claimed revision that did not happen |
| G14 | Abbreviations, terms, spelling, notation and names from the code | at submission, a name from the code in a sentence: a key of the results, a variable of the data dictionary or a word written with underscores (a warning before); otherwise never: it warns when an abbreviation is used before it is defined, defined twice, defined for nothing or never defined, when the manuscript uses a term its author gave up for another, when a word is in the spelling of the English the paper does not declare, when a P value, an interval or a percentage is written in two ways, and when a number runs into its unit |
| G15 | Models and their variables | a model of an outcome its kind is not for, a variable entered as another kind than it was declared, a reference or a level other than the declared one, an undeclared variable, a fit that did not converge or has a level without events, rows dropped and never stated (warnings: few events for each coefficient, an ordinal variable entered as a trend, a model the Methods name and the analysis did not fit, a mean less than twice its SD above the floor its variable's dictionary entry gives) |
| G16 | The data and their dictionary | at submission: a dictionary nothing was checked against, an entry or a rule no count covers, counts neither the Methods nor the supplement bind (warnings before; a variable the analysis uses with no entry warns, from the analysis stage) |

Plus one code that belongs to no gate: `gate-errored`, raised when a gate itself throws. It
is in no stage's deferral list and so fails everywhere, because a checker that could not
check is not a pass. Where what the gate threw is the project's own error about a file it
reads, a review record that is not UTF-8 for one, the finding carries that sentence, which
names the file, and does not call it a bug.

And one for the manuscript itself: `manuscript-unreadable`, for a manuscript file whose text
cannot be had, because it is not UTF-8 or the system will not open it. Each gate that reads
the manuscript stops at such a file, so it is reported once for each file, at the file and
the line, with the gates that did not run. The other gates report as usual. It fails at
every stage too. Outside `check`, a command that reads the manuscript's text says the same
sentence and exits 2. Of those, the dry run of a review panel is the one that does not: it
decodes the files itself, names the file and exits 2, with neither the byte and the line nor
the encoding. `review` reads only the bytes, for the digest, and the note after an edit reads
the text with the bytes it cannot decode replaced; neither says anything of the encoding.

And two that `check` takes from the build, under `BUILD`, without making a document. One is
the shapes the build would refuse, read from the sources. The other is TeX in the text that
the Word writer would leave out, and words taken for HTML, `tex-in-the-text`. For that one
`check` runs pandoc, once for the paper and once for its supplement, on the text the build
would hand it, and reports what the build refuses, in the build's sentence, at the file and the
line. It fails from `drafting` on, and the build's warning of a layout command,
`tex-does-nothing`, comes with it. Like the reading of a PDF, this finding depends on a program
outside the package, and on its version, as the build does: a pandoc that reads a line
otherwise than the one CI pins reports otherwise, in `check` and in the build alike.

The same finding names words that pandoc reads as HTML, which the Word writer leaves out too:
"where a<b and c>d" was printed "where ad", since `<` right before a letter opens a tag wherever a
`>` comes after it. So is a name to be filled in, `<name>`, a whole `<pre>` with its words, and a
block marked `{=html}`. A tag that is one and nothing more, `<sub>`, holds no word and passes, and
so do a remark, a style sheet and a script (`text/raw_html.py`). It is pandoc that says what is
HTML. A name alone that is not on that module's list, `<mean>`, is taken for a word, and so is an
attribute with no value that is not, `<b and c>`; one with a value passes whatever the names are,
`<m n=5>`, as does a tag that closes, `</anything>`. A few attributes that are words of a text too,
`checked` or `selected`, pass only in a tag that holds a value in quotes. The finding says how a
tag it takes for words passes: with a value in quotes, `<video class="">`.

Where pandoc is not on PATH, `check` judges neither TeX nor HTML in the text. Its exit code is
that of a pass, and it says so once, in a note: `tex-not-judged`, whose severity is `info` and
whose code is its own, with the count `documents_read_for_tex` at 0. Every other gate runs as
usual.
`check` gives pandoc ten seconds for each document and then stops it: a document pandoc has not
read by then, one it cannot read, and a pandoc that cannot be run are each that same note, for
that document.

**Tables and figures are generated from results, never hand-authored.** Tables are emitted
by code from `results.json`; figure scripts may read `results.json` and nothing else. This
closes the hole that, in the predecessor project, let a wrong count reach Table 1 and
survive every check.
