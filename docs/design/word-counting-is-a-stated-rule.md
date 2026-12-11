# Word counting is a stated rule

A limit is only checkable if both sides agree what is counted, and journals rarely say. The
rule used is written down and the count reported beside the limit: whitespace-separated
tokens after citations, tables, images, code and markup are removed; abstract and
references counted separately; headings counted, because they are printed, and their
attribute blocks (`{#sec-methods}`, `{-}`) not, because pandoc does not print them. Counting
is done on the source rather than the built document, with each binding counted as the words
it prints: a pointer two ("Table 2"), its number alone one, and a value the words of its
printed form, read from the results, so that the count moves only when a value's printed
words do. Where the count is not given the results, a value counts one word. Until
2026-12-10 a binding counted no word, and a paper binding its pointers near the limit was
counted short (F12 of the Known-gaps triage).

The YAML front matter that opens a file is not counted, rendered keys included. The build
strips every file's block and prints the title from `paper.yaml`, so none of it is in the document a limit is
about, and a journal counts a title and an abstract against limits of their own anyway. An
abstract counts when it is written under an Abstract heading, which is where the build
prints one. One written in the front matter is refused rather than counted as 0 words (see
the build). Until 2026-09-24 the block counted as main text: `split_sections` trimmed the
text before the first heading, the closing `---` lost the newline the front-matter pattern
needs, and the example's title line took its main text from 557 words to 573. G4 had a second
route to the same mistake. It reads the main text as one string joined from every file, so
only the first file's block was at the top, and a later file's closing `---` underlined its
last YAML line into a heading: `title: Methods of the online appendix` satisfied a required
Methods section. The title page declares the count G4 checks, from the same text.

The main text is the article's body. Besides the Abstract and the References, its count leaves
out what a journal asks for apart from the body: each box the profile declares, read as G4's
checks of the boxes read one; a Keywords section; and the statements of the back matter, a
section at the top of the text whose heading the code names as a statement
(`section_names.names_statement`) or whose whole title a required statement's pattern names.
The Keywords and a statement are left out only before the body's first section or after its
last before the References: under another heading or between two sections of the body they
are the body's, "Ethics approval" under the Methods and "Ethical considerations" between the
Methods and the Results among them. A pattern that only opens a title, the template's
funding pattern in "Funding sources of the included trials", makes no statement of it
(round 1 of #1030). A profile counts the statements or the boxes back in where the journal's wording
says its limit does (`limits.main_text_includes`); the Keywords never. The finding that gives
the count names what it left out, so that an author whose own count is larger sees why, and
`measure` gives one count to G4, the audit and the title page alike. Until 2026-12-10 every
section but the Abstract and the References was main text: a review of 8,105 words was
reported at 8,351 against a limit of 8,000, 246 of them its Highlights, Keywords and
declarations (Drug_Japan D40).
