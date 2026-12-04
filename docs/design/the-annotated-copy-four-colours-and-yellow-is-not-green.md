# The annotated copy: four colours, and yellow is not green

`check` produces a verdict. It does not let a co-author, a supervisor or a reviewer *see*
why any individual number is trusted, and "the tool says it is fine" is not a thing a
careful reader should have to accept. `build --annotated` writes
`manuscript.annotated.docx`: every number highlighted by what backs it, carrying a link.
Hover it in Word and the provenance appears; click it and you land on its row in the
provenance appendix. Figures get a contact sheet in the same file — the picture, the values
declared presentational and why, and the record of the person who reviewed it.

**Four tiers, because a binary scheme would lie in the one place that matters.** Traced
means an artefact and a digest over it. Attested means a named person's written word, which
is traceable to a name and a date but not to a document. Exempt means a convention or a
structural reference: **the gate agreed not to look at this number.** Defect means unbound.
Colouring a convention like a traced value would make the annotated copy actively
misleading, in the document whose whole purpose is to be trusted at a glance — and an author
who sees how much of their Methods is amber has learned something the pass/fail line cannot
tell them.

Two implementation notes, both about not repeating this repository's recurring mistake.

The annotation is emitted **during substitution**, where the pipeline already knows exactly
which key it is replacing, and from the same classifier the gate uses. Re-reading the built
document and inferring what each number was would be a second implementation of "what is
this number", which is precisely the drift several rounds of review have been spent
correcting elsewhere.

The first version of this shipped two defects that a passing test suite could not have
caught, both found by opening the file. **The highlight never reached the page**: it was a
custom character style wrapping a link, OOXML allows one `w:rStyle` per run, pandoc's Link
writer puts `Hyperlink` there, and the custom style was silently discarded — styles defined,
document valid, every number unmarked. And **the annotated copy had no tables and no
figures**, because it annotated the source and substituted only *value* bindings, so
`{{table.baseline}}` printed literally. An audit document missing the artefacts a stale
number is likeliest to survive in is worse than none. The colour is direct run formatting
now, ordered after `w:rStyle` because Word drops run properties it finds out of place, and
the tests assert on the bytes rather than on the style definitions — reading the XML for a
style definition is exactly what missed it.

**Two numbers that read the same never share a provenance.** Marks are built from offsets —
a binding's span from the placeholder parser, a literal's from the tokenizer — and never by
matching text, so two keys that happen to render `1` are two marks with two anchors and two
tooltips. In a paper full of 1s and 2s that is the common case rather than an edge one. The
same reasoning runs the other way: a literal that happens to equal a published value is
still coloured red, because in source a results-derived number may not be a literal at all.

And the tooltips are injected into the `.docx` afterwards, because **pandoc drops a link
title** on the way to Word — verified before the design depended on it, not assumed. They
are keyed on a per-occurrence anchor rather than on the visible text, because two numbers
that read the same must not share a provenance, and in a paper full of 1s and 2s that
happens immediately. The highlight itself is a character style injected into pandoc's own
reference document, generated at build time rather than committed: a reference `.docx` is a
binary, and this repository ignores `*.docx` precisely so a build product cannot be mistaken
for a source.

**A mark never changes how the text reads.** The number finder reads raw text, and takes
markup in with a number: `HbA~1c` out of `HbA~1c~`, `CO~2` out of `CO~2~`, `span>7</span`
out of `<span>7</span>`. A mark around what it found left the closing `~` outside, so
pandoc read no subscript, and a number in a code span, `` `x2` ``, got its mark written
inside the span, where the link printed as text. So the annotator places each mark first:
- **Code, equations, a link's text and the front matter take no mark.** Code spans are
  paired a run of backticks with the next run of the same length in its paragraph, which
  is pandoc's rule but for two edges (see Known gaps). Equations are pandoc's dollars,
  looked for outside code: a `$` in `` `df$age` `` opened one that ran to the next code
  span's (review of #76). A dollar sign before a number is a currency's, not markup, and
  `US$5` is marked whole; one after a number stays outside the mark, where `5$ … 10$`
  faced each other across the marks between, and a backslash before a number goes
  inside it, where it escaped the mark's own bracket (the fix-only review of #76). An
  escaped dollar is text: `\$10-\$50` is marked whole, and `5\$` leaves its `\$` outside.
  So is a backslash before anything but a space, a bracket or a backslash, in a number
  read across several runs: pandoc makes text of a symbol after one, and keeps it before
  a letter or a digit, as text or a TeX command, the same inside a mark as outside, so
  `5\%-10\%`, `\~5-\~7`, `5\°-10\°`, `1.2\pm0.3` and `data\2021\05` are marked whole (the
  rounds after the extra one, and the follow-ups). A link's text, the target a URL or an
  anchor, can't hold a mark, which is itself a link. A bracket is a link's text when a
  target follows it; when a second bracket follows, by that one's label, or, the second
  empty or holding a citation or a footnote's marker, by its own text, which pandoc falls
  back to; and alone, by its own text. A label is a link's definition, at the margin or in a
  quotation under a blank line, a comment or another line shaped like one, or in the first
  line of a list item that opens a block, its label holding no `@` there
  (`text.link_definitions`), or a heading's title:
  pandoc reads `[95% CI 1.2-3.4][@smith2021]`, `[…][^2]` and `[12][13]` as text, and their
  numbers are marked (the extra round of #76, and the follow-ups). A number in a link's
  definition takes no mark, and a binding in a link's text is put in as its value, unmarked.
- **Inside other markup, the mark goes around the digits.** The mark goes around the one
  run free of markup that holds a digit, inside the subscript or the span, where pandoc
  reads a mark as well as anywhere: around `1c`, inside `HbA~1c~`. When several runs hold
  digits, `10^-3^`, it goes around the whole of what was found, if every sub- and
  superscript in it opens and closes there; brackets in it are escaped in the mark and
  read as text, `12][13`, and a `@` makes a citation, so none goes there. No mark opens
  straight after a `]`, where pandoc read two brackets as a reference, nor after a TeX
  command, which took it for its argument. An ordered list's own numbers take none: marked, the list was a paragraph.
  Otherwise the number is left unmarked.

That rule is a model of pandoc's inline reader, and models of pandoc's readers have been
found wrong round after round in this repository. So the build then asks pandoc: each file
is read with its marks and without, the marks unwrapped and each block compared, and every
mark in a block that reads differently is taken out. Which mark did it is not worked out,
so a paragraph can lose all its marks for one; a number in an HTML tag's attribute,
`width="300"`, is the example the tests hold. What still reads differently after that loses
every mark in the file, so the annotated copy never reads otherwise than the manuscript,
marks aside. Two things are left out of the comparison. A pipe table's column widths: a
longer row, marks in it, makes pandoc give the table widths, which changes the layout of
the annotated copy's tables and not their words. And a citation as written, which pandoc
keeps and citeproc replaces: with a mark on its locator, `p. 33`, it differed, and the
paragraph lost every mark (review of #76). A number left unmarked is
still listed in the appendix, with the reason, and the build says how many there are. It
costs two runs of pandoc's reader a file, and a third where a mark is taken out.

The annotated copy is deliberately **not stamped**. The source stamp is what G1 reads to
decide whether the document a co-author opens is current, and there must be exactly one such
document. This one is named so it cannot be mailed to a journal by accident, for the same
reason `manuscript.UNCHECKED.docx` is.
