# Getting a number out of the red

`check` says a number is unbound and the annotated copy colours it red. Neither says what to
type next, and the four routes out are not equally likely: usually the value is already in
`results/` and the author typed it instead of binding it. `manuscript-guard bind` looks for
that case, and `--apply` makes the replacement.

**A value match is a suggestion, never evidence.** The gate refuses to accept a number
because it *matches* one — nothing may pass by coincidence, which is the whole reason a
results-derived number cannot be a literal at all. Offering a match as a fix is a different
act entirely: the author accepts it, the literal becomes a binding, and the binding is then
checked structurally like every other. The comparison decides what to *suggest* and never
what is true, which is why `bind` can use the value while G2 must not.

Where two published values read the same, the suggestion is refused rather than guessed. The
worked example makes the case concrete: `77` is both `results.case.n_cases` and
`results.table2x2.a`, so `bind` lists both and changes nothing. Quietly picking the first
would write the wrong binding into the manuscript, which is worse than leaving the number
red — and it is the same collision that makes a lone table cell weaker than a composed one.

Replacement is by offset, never by text. "Replace 1 with a binding" done by search-and-
replace would be a catastrophe in a paper full of 1s, and structural numbers — Table 8, item
8 — must be left exactly where they are.

A year is often a citation's. A co-author who types "(Fictional, 2018)" in Word sends back
text, `import` merges it as text, and G2 fails the year as a number nobody bound. The hint
told the author to bind it with `{{results.<key>}}` or call it a convention, where what they
needed was the work's key. G2 still fails the year, matched or not; its hint now reads it as
the year of a citation typed as text (`gates.typed_citations`), in brackets, in a group or
in the sentence, finds the entries of `references.bib` with that first author's family name
and that year, and names the key of each as a work the author may mean, to cite if it is the
one: neither the year's letter ("2021b") nor a given name is compared, so it is never said to
be the work (round 1 of #510: it was, and "(Fictional, 2021b)" was told the key of the 2021
work). Where there is none it says to cite the work by its key, adding it to the file if
it is not yet there, and never that the file holds no such work: a group's name, `{{World
Health Organization}}`, or TeX the reading gets wrong, `\c{C}{\i}tan` (Known gaps, "G7 reads
a .bib's TeX with the braces gone"), matches nothing either (round 2 of #510; its example,
`Ben{\'\i}tez`, is read right since #520). The usual hint
follows in every case, since a capitalised word before a year in brackets need not be an
author. A name in `references.bib` is read as a reader sees it, its TeX read and its letters
folded as G7 folds the names it compares (`gates.authors.name_words`): `{\AA}ngstr{\"o}m` is
found for "(Ångström, 2018)" and "(Angstrom, 2018)", `L{\o}kke` for "Løkke" and "Lokke"
(round 1 of #510: TeX was read as letters, `{\aa}` as "aa", and the hint said the work was
missing). A name holding TeX that reading does not know is never said to be missing: the
hint names its entry, to look at before adding the work. The year is read in the author-year
forms, with a page after it, "(Fictional, 2018, p. 4)", on its line or the next, a lead-in
and its comma before the name, "(e.g., Fictional, 2018)", a name in a script with no
capitals, "(山田, 2015)", LaTeX's tie, `Fictional~(2018)`, and a possessive, "Fictional's
(2018)"; a name in lower case, "(bell hooks, 2000)", only where `references.bib` holds a work
by it from that year, since a lower-case word before a year is mostly no name (Basile,
2026-12-14). The lead-ins are a fixed list, "e.g.", "see", "cf." and the like, one with a
stop in any case, "(E.g., Fictional, 2018)", and one with a capital and no stop only before
another, "(See, e.g., Fictional, 2018)", "(For a review, see Fictional, 2018)"; after one, a
name with two capitals is read only with a comma before its year, "(e.g., WHO, 2020)", since
"(e.g., SARS 2003)" is a short form G14 asks about (rounds 1 to 3 of #1081). `bind` and the
annotated copy give the year the same hint.
