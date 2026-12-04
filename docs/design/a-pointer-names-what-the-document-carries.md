# A pointer names what the document carries

"As Table 4 shows" is a number like any other, and G2 let it through as a cross-reference:
the rule read the word and whatever digits followed it. So "In step 1204 reports were
excluded, as Table 4000 and Figure 9 show" passed whole, a count hidden behind "step" and
two pointers at nothing. The example called its two tables "Table 2" and "Table 3" from the
day its first table moved to the supplement as Table S1, and nothing said so: the build
prints a table's caption as written and numbers nothing. LaTeX refuses a `\ref` to a label
nobody defined; G2 now does the same for a pointer typed as text. Each finding fails from
the internal-review stage, Basile's choice on 2026-10-14: while the draft is written its
tables move and are numbered again.

What the document carries is counted only where the count is known, Basile's choice on
2026-10-15. A kind, tables or figures, of one document, the main text or the supplement, is
checked where every one of them is placed by its binding, `{{table.<key>}}` or
`{{figure.<key>}}`, counted in the order the files print. "Table 3" names the main text's
third table; "Table S1", "Supplementary Table 1", "Supplemental Table 1", "eTable 1",
"Extended Data Table 1", "Appendix Table 1" and "Table 1 in the Supplement" the supplement's
first. A pointer to one there is not is `pointer-to-nothing`, a list read whole ("Tables 1
and 2", "Figures 2–4", "Tables S1–3" being S1 to S3), and a list joined by a word only after
a plural: "Table 2 and 3 patients" is one pointer. Where a document places one of a kind by
hand (a pipe, grid, simple or multiline table, a caption line, an image, raw HTML) or none
by its binding, as a paper whose figures go to the journal as files of their own does, its
pointers to that kind are not checked, and one note says so (`pointers-unchecked`). The
first version counted tables and images written by hand as well; its review found correct
papers failed by every form of either it did not count, and by figures sent as files.
Those a paper sends to the journal as files of their own, cited in the text and placed
nowhere in it (a flow chart drawn by hand beside a forest plot that is bound), are declared
in `paper.yaml`, `displays: {figures_as_files: 1}` and its three siblings for tables and the
supplement, Basile's choice on 2026-10-15: they are counted with the bound ones, numbered
with them, and have to be cited in order like them. A pointer that opens its paragraph and
ends in a stop or a colon ("**Table 2.** Counts") is a caption typed above a table and no
citation of it ("A caption carries its display's number" has the other forms); one that opens a line inside a paragraph ends a sentence. The main text's tables and figures are held to
what ICMJE asks for: each cited (`display-not-cited`), and first cited in the order they
are numbered (`cited-out-of-order`). "Number tables consecutively in the order of their
first citation in the text" and "Be sure that each table is cited in the text", from
icmje.org, Preparing for Submission, read 2026-10-14; it says the same of the figures'
order and gives the supplement no rule, so none is applied to it.

The words that point at nothing a gate can check, a step, a panel, a box, an item, take a
small number only: up to 20, as `categorical-label` does, and an item up to 99, since a
checklist runs to 27 items. "Step 1204" is a count. A list after a plural is read as
pointers by G2 too, where only its first number was before: "Tables 1 and 2 show" left its
2 unbound.
