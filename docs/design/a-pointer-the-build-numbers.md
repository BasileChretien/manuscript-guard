# A pointer the build numbers

A typed pointer can only be checked. It goes stale every time a table moves, and the author
renumbers it by hand once G2 says so. LaTeX's `\ref`, and the cross-references of MyST
(Jupyter Book) and pandoc-crossref, print the number from a label instead. Jupyter Book was
looked at on 2026-10-20 for ideas, and this is the one taken: its executed inline expressions
would run code at build time, and its web and JATS outputs are not what journals take. The
label is the key the display is placed by already, so nothing new is declared:
`{{ref.table.baseline}}` prints "Table 2" where `{{table.baseline}}` is the second table the
main text places, and "Table S1" where it is the supplement's first. The count is G2's
(`gates/pointers.py`, `display_numbers`), so the gate and the build cannot disagree about
it: one document at a time, its files in the order the build prints them. Move the table and
every mention follows, and a mention cannot point at a table that is not there.

Basile's choices of 2026-10-20, each asked with the alternatives:

- **Two forms.** `{{ref.table.key}}` prints the pointer whole. `{{num.table.key}}` prints the
  number alone, "2" or "S1", for a list or a range the author writes: "Tables
  {{num.table.a}} and {{num.table.b}}". A list binding that wrote the "and" itself was the
  other choice, and it would have decided the serial comma and the dash for every paper. A
  num is held to the words before it: G2 reads the text with each binding printed, and a num
  that the pointer around it reads as another kind or the other document ("Figure
  {{num.table.a}}", "Supplementary Table {{num.table.a}}" for a table of the main text), or
  that no pointer word stands before, is `pointer-word-mismatch`. That fails from the
  internal review, as a typed pointer's findings do: the words go stale as the table moves,
  the way a typed number does. A ref is held the same way, so "Supplementary
  {{ref.table.a}}" is refused too. A range written with two nums, "Tables
  {{num.table.a}}-{{num.table.c}}", takes in whatever is placed between its ends, and
  nothing records what was meant: `check` notes what it covers (`num-range-covers`), and
  the author reads it.
- **The journal's form.** How a pointer is written is the target journal's: the profile's
  `pointers:` gives a form for each kind of each document, "eTable {n}", "Fig. {n}",
  "Supplementary Table {n}", quoted under `pointers.<kind>` like any rule of the page. Where
  it gives none: Table {n}, Figure {n}, Table S{n}, Figure S{n}. A num prints the word of the
  form that holds the number, so "S1" under "Table S{n}" and "1" under "eTable {n}". A form
  G2 does not read back, whole, as a pointer to that kind of that document is
  `pointer-form-unread`, from the start: a ref printed in it would be a pointer G2 could not
  hold to anything.
- **Exact numbers only.** Where a document also places a kind by hand, or sends some to the
  journal as files of their own (`displays:`), where a bound one falls among them is not
  known, and a ref to that kind of that document is `ref-number-unknown`. So is a ref to a
  key placed twice, which has two numbers. These fail from the drafting stage, since the
  build would have nothing to print, and the build refuses them too. Numbering the files
  after the placed ones was the other choice, and it is wrong for the usual case, a flow
  chart drawn by hand that is Figure 1.

A ref to a key nothing places, or one that names no kind (`{{ref.baseline}}`), is
`unresolved-binding`, as a value's typo is. G2 reads a printed ref as a citation where it
stands, so the main text's tables are cited in order and each one cited
(`cited-out-of-order`, `display-not-cited`) with refs and typed pointers mixed; it is never
`pointer-to-nothing`. The build, the annotated copy (green, labelled with the key and the
display it was counted from), `render`, the text a review panel is sent, the response to the
reviewers, the copy of the manuscript a revision round keeps as submitted and the abstract
for the journal's portal print the same number (`revision.displays`); the response round
looked for a quoted sentence in text that still read `{{ref.` until round 1 of #378.
`explain` lists each ref with what it prints and from which display.

In Word, the number a ref prints is a binding like any other: the marked build bookmarks it,
and a co-author who changes "Table 2" to "Table 3" has the paragraph refused, with "'Table 2'
comes from ref.table.two_by_two, numbered where the build places it". A paragraph that is
only a ref gets an identifier, as one that is only a value does. `reworded` reads a ref as a
binding, so a pointer typed and then bound is not a rewording.

`bind --pointers` turns typed pointers into refs, a list's numbers into nums, each only where
the binding prints what is typed, character for character: "Table S1" under "Table S{n}", not
"Supplementary Table 1", which would print as "Table S1". A range that names a number it does
not write ("Tables 1-3") is not offered. With `--apply` the example's every pointer is bound
and its build prints what it printed before.

## A caption carries its display's number

Basile's third choice of 2026-10-20: the build prints an emitted table's caption after the
table's number, "Table 2. Reports by drug group.", from the same count and in the journal's
form, and a table that emits no caption gets its number alone as one. The analysis cannot
know the number, which depends on where the text places the table. A figure's caption is a
paragraph the author writes under it, and opens with `{{ref.figure.forest}}.`, which prints
"Figure 1." and is styled as a caption by the build as a typed "Figure 1." always was.

A caption the analysis numbered already, "Table 2. Baseline ...", "Table 2 Baseline" or
"**Table 2.** Baseline", is printed as it is: adding the number again would print "Table 2.
Table 2.", in every paper that numbered its own captions before. So is the emitted caption
of a table that has a caption typed beside it, as a paragraph or a heading set straight
above it, which was how a paper numbered its tables before refs: the typed caption prints
the number (round 1 of #381 found both printed twice). A caption between two tables is the
caption of the one it names, and the other keeps its number (round 2). A typed caption's
number is set off by a stop, a colon, the end of its bold or a dash between spaces: "Table 2
shows the counts." above a table is a sentence. So is "**Table 2** shows the counts.": where a
word all in small letters follows the bold, a comma and one, or a possessive, the bold sets
nothing off (issue #889; Basile, 2026-11-30). In the corpus of real papers all 41 bold pointers
that open a paragraph are captions and none has such a word after it, and of the 459 captions
with a stop or a colon none has a title that opens on one, while sentences that open with a
plain pointer do ("shows", "also shows", "dichotomizes"). "Continued", "here", "about here"
and a panel's letter stay a caption's, as does a word with a capital, a hyphen or a mark in it.
"**Table 1**: lists the count" keeps its colon's reading, a caption: a sentence opens so as
seldom as a title does in small letters, and the audit says the kind was not counted. G2 holds an emitted caption's number to the
table's, and so it holds a caption typed beside a display: the block directly under a
figure placed by its binding, or directly above or under a table, when it opens with a
pointer that cites nothing there (a caption, or a heading). One that names no display it
stands beside, typed or printed by a ref, is `caption-names-another`, failing from the
internal review as the other pointer findings do; a block between two tables is the caption
of whichever it names. A heading with prose between it and the table, as the example's
supplement writes "## Table S1. Code lists", captions nothing and is not held.
