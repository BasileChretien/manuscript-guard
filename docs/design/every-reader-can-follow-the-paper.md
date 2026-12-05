# Every reader can follow the paper

The gates hold a paper's numbers to its analysis and its claims to its results. None held that
a reader could follow it. On a real manuscript, a census that 29 internal rounds had read for
its numbers, its consistency and its claims, one round of three readers with clarity remits
(the whole paper for a reader new to it, the statistics for a reader without statistical
training, the tables and figures alone) found about fifty problems, eight of them major:
terms used before they were defined or in two senses, the abstract's among them; methods
named with no plain gloss, and a test of the Results that the Methods never named; ranges
left unlabelled beside shares expected by chance, read as intervals; claims "by
construction" never explained; a result the Discussion interpreted that only the supplement
reported; captions that left symbols, columns, the comparator and the correction of the P
values unsaid, and one that pointed at "the line"; and a figure that drew the weakest
comparison where the text's headline used the strictest, so that the figure overstated the
result.

Most of these are judgements: whether a term is defined, whether a gloss says enough,
whether a display reads alone. A rule that guessed would be wrong as often as right, so they
go where judgements go:

- guidance, in the manuscript-writing skill's `references/clarity.md` (each reader's needs,
  glosses that work for a reader without statistical training, how to fit definitions into an
  abstract under its word limit, and which defects `check` finds) and in the methods-writer,
  results-binding and figure-review skills; the figure review's `caption-agrees` asks whether
  the figure draws the comparison the text headlines;
- remits, in the review-panel skill's `references/remits.md`: a reader new to the paper and
  statistics for a reader without statistical training, by either route; the displays alone,
  by route A only, a fresh agent sent the rendered figures and the tables as built and nothing
  of the text; and the abstract alone, which also asks which words its reader cannot
  understand from it;
- a third reader in the second round's starter panel (`plain-reader`), new to the paper and
  without statistical training, whose remit names no figure, since no model is sent one and
  G11 would warn (`figures-not-seen`).

Three shapes can be read with few false alarms, and are checked. Each is a warning, or a
note, at every stage: a new rule starts as one, until what it says of real papers is known.

- **A result the Discussion gives** (G8, `gates/reported.py`). The Discussion's bindings are
  read with the walk a summary's are read with, and held as a summary's are held, but by the
  main text alone: a key the Methods or the Results bind, one declared the same quantity, or
  one a placed table or figure prints, is reported; one only the supplement reports is a note
  (`discussion-in-supplement`); one nothing reports, a warning (`discussion-not-reported`).
  Read only where the paper has a Results section: a review with none weighs the work of
  others in its Discussion. A conclusion under the Discussion is a summary's, held once.
- **An analysis the Results name and the Methods never do** (G9, `gates/analyses_named.py`).
  A list (`data/statistical_methods.yaml`) holds tests, corrections, intervals, resampling
  methods and models, each under every name papers use for it; one the Results name, the main
  text's or the supplement's, that the Methods name under none of its names, the main text's
  or the supplement's, is a warning (`analysis-not-in-methods`) at its first use. The text is
  read as `claims` reads it, so not in a binding, a citation or code, and the sections as G8
  finds them (`Walk.parts`).
- **A caption that points at a line it never names** (G3, `gates/caption_marks.py`): "below
  the line", "right of the curves", with nothing between "the" and the mark and nothing after
  it that says which, its equation ("y = x") among what does, in a caption that names no
  line or curve any other way (`caption-line-unnamed`). "The area under the curve" is a
  measure, and points at nothing. The captions read are a Markdown file's legends and tables'
  captions as G14 finds them, an image's, a LaTeX file's `\caption`, and the caption the
  analysis emits for a table.

Not checked, and why:

- A term used before it is defined. A paper's own terms are on no list, and G14 reads short
  forms only. Declaring the terms in `paper.yaml` would let a gate find the first use, but
  not whether the sentence there defines it.
- A method with no gloss. What counts as a gloss, a clause, an apposition, the sentence
  before, cannot be read from its shape without many false alarms; the statistics reader
  judges it, and `analysis-not-in-methods` holds the one part that is exact.
- A display's short form that only the text defines. G14 holds a display's own definitions
  to its own uses (Basile, 2026-11-21, "Table stands alone"), and a use in a display that
  defines nothing to the text's definition (`language._loose`), so such a use is defined.
  Asking each display to define every form it uses would add a finding to a reading the
  author settled then, so it is left to the displays reader (Basile, 2026-11-27, "Leave to
  the reader").
- A figure that draws a weaker comparison than the text headlines: only a reader who looks at
  the figure sees what it draws.
