# What `import` refuses on its own, and what still needs you

Part of the word-roundtrip skill, read when the dry run names a move, a join, a split, a
deletion or anything else `import` will not apply.

`import` prints, under each thing it leaves, why and what to do. What it does not say:

- A word beside a value is merged like any other, though it can change what the value says:
  "3.84 days", "over 3.84". A sign (`– 3.84`, `<3.84`) or a unit's symbol (`3.84 mg`, `3.84%`)
  is refused; a unit written as a word is not. Look for such words in the diff.
- A paragraph deleted just before a heading or a caption is reported deleted, except where the
  new title or caption was also edited and shares most of its words with the paragraph: that
  merges into the paragraph's place. Look for it in the diff.
- A rewording is refused when the edited text carries something Word's text cannot bring back:
  a footnote, an HTML comment, a link, an image, an equation, raw TeX or HTML, a superscript or
  subscript (`10^9^` reads "109" in Word), a hard line break, emphasis or code wrapped around a
  binding, or code holding a `--`, a `...` or a quote. In a paragraph with a binding, such markup
  on one side of the binding does not stop an edit on the other side. Markup the import does not
  recognise does: `[Methods]`, a link to the heading, refuses every edit to its paragraph. A
  paragraph without a binding is all one piece, so one `kg/m^2^` in it refuses every edit to it.
- An edit that would make pandoc read a citation differently is refused: a space deleted after
  a full stop before a citation, or between two citations, or text deleted between a citation
  and a number.

What is still yours to do by hand: every refused, joined or deleted paragraph, and every
paragraph without an identifier. Port those edits from the dry run and the text diff of step 3 in SKILL.md.
`--apply` takes all the safe changes at once; there is no way to pick among them, so if the
dry run shows a merge you do not want, port the whole import by hand instead.

Some things still need care:

- Words a co-author put in italics, bold, a subscript or the like, or took out of it, are listed
  as the source would write them (`- E. coli`, `+ *E. coli*`) and are not applied. Set them so in
  the `.md` where the author agrees; a species or a gene name is often right. In a table or a
  footnote, or where the text changed since (`--force`), they are not looked at.
- A footnote or an equation edited in Word, a changed link address, or a deleted footnote
  is not seen at all: `import` reads each paragraph's text, and those live elsewhere in the
  file. Look for them in the text diff of step 3 in SKILL.md.
