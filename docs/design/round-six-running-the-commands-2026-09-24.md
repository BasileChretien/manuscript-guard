# Round six: running the commands, 2026-09-24

Eleven defects, each found by running a command on a copy of `example/` and reading what came
back, and a twelfth from a review of the same code. Round five's pattern again, in four
shapes.

**A claim that outran its code.** `normalise_number` promised "no sign noise" while the
pattern that read the outputs had no sign at all: -0.51 went into the backing set as 0.51,
so a paper quoting it correctly, with a hyphen or U+2212, was reported as not found, and a
paper printing 0.51 for it was reported as found. The second half is the one that matters,
and it is in the corruption harness. `split_sections` promised that "subsections stay inside
their parent's body" and ended every body at the next heading of any level, so G12 called a
Population written under `### Inclusion` a heading with nothing under it. Two more callers
had the same defect: G9 reported software named under `## Statistical analysis` as absent
from the Methods, and a structured abstract written with `##` headings had its words counted
as main text, where the abstract's limit could not see them. This file said the bibliography
was recognised "by entry shape"; the only shape was author-year, so every numbered style
was missed, and so was a heading reading "Reference list". The `--against` help named four
formats and the code read seven.

**A check that could not look, reported as a check that looked.** A reference heading cut
everything after it: an appendix after the references was never audited, and neither were
a .docx's footnotes and endnotes, which are read after the body. The author-year entry shape
was a capitalised word, a comma, another capitalised word and a year within 200 characters,
and in a .docx a line is a paragraph, so "Overall, Japanese patients accounted for 412 of
8,393 cases between 2010 and 2019." was a reference entry and none of its numbers was
compared with anything (found by a separate review). Each entry shape now has to carry the
year the way an entry does, "(2019)." or ". 2021." or "2019;393:100", with nothing but names
before an author-year one, and neither is consulted at all in a file whose reference list
was found by its heading. Four review rounds of this change each still found a caption some
shape accepted, and a caption can always be written to fit a shape. So a shape no longer
decides anything by itself: a line it accepts is compared like any other, and what matches
nothing is listed apart from the findings, in a section of its own. An SVG with its
labels drawn as outlines was listed among the audited files, with nothing unmatched in it. A path
in `--against` that did not exist, or a format the audit does not read, vanished; a typo
gave "0 output file(s)", every number in the paper reported missing, and exit 0. A .json
written with a byte-order mark, as Windows PowerShell 5.1 writes UTF-8, failed to parse and
was dropped the same way. Worse, an output in UTF-16, which PowerShell 5 writes for `>`, was
read as UTF-8 with a NUL after every character, so "8393,3.84" went into the backing set as
8, 3, 9 and 4, and a paper printing 3 for anything matched. A byte-order mark now names the
encoding, and NUL bytes without one are refused rather than guessed at (both found by a
review of the plugin that ships the audit skill).

The first fix for the sign was reviewed before it landed, and read "50%-60%" as 50 and -60:
it said where a minus could not be a sign, and a percent sign was not on the list. It now
says where a minus can be one.

**Advice that failed when followed.** `init` and two hints said to call `emit()`, which
exists in neither language. `bind` suggested `--only main.md:12` for a selector that has to
be `manuscript/main.md:12`, so the one command it printed exited 2. `respond --open --from`
refused an unstamped document and said `--force` would help; `--force` was refused too.

**The design gate failing at the one thing it does.** G12 warns and never blocks, by
decision. A plan saved in Windows-1252 made it raise, and a gate that raises is
`gate-errored`, which fails at every stage. And `# Analysis plan`, the title `init` writes,
satisfied the "analysis" requirement, so the empty `## Analysis` scaffolded beneath it was
never reported.

The reference list now ends at the next heading, which a .docx gives only in paragraph
styles, read by style name because a French Word's heading style id is `Titre1`. Notes are
read after the cut rather than through it, and the report names the lines it did not audit,
so a cut in the wrong place shows.

**What papers converted from Word showed.** Papers downloaded as Word files were audited,
and checked as projects pandoc converted them into (2026-10-23).
A Word 97-2003 document, a compound file with NULs among its bytes, was refused with "if it
is UTF-16, save it as UTF-8"; it is now named as a .doc to be saved as .docx, by the audit
and by every reader that opens a .docx, which looks for the compound file's signature before
the zip, since a zip is read from its end and a .doc with an embedded object can end in one.
A .doc in a folder given to the audit was passed over without a word, as any file the audit
does not read is, and the paper in it went unaudited with nothing to say so. Each one is now
named under "Passed over in a folder", with the same advice, as a note: the papers beside it
were audited, so `--strict` does not count it, and a folder holding nothing else, or
nothing else that could be read, has nothing to audit and says which .doc it passed over.
A file named .doc that is no compound file, Rich Text saved under that name, is named as
no Word 97-2003 document; and Word's lock file beside an open document, "~$" and the rest
of its name, is no paper: a folder's "~$x.docx" was read as one, could not be read, and
failed `--strict`. Neither it nor a "~$x.doc" is read or named.
G6 counted the bold of a table's cells towards the rate of bold in the prose, and where a
cell's bold ran on to its next line, paired `**` across the cells; pandoc writes a Word
table as a simple or a multiline table where it can, which no rate passed over. The bold
rate now leaves out a table of each kind. A Turkish paper's "Kaynakça" was no reference
list title, so the audit fell back to telling its entries by their shape; the titles in
seven more languages are now known wherever a reference list is found by its title. And an
e-mail address and "IL-4" were listed as numbers: G2 reads them the same way, so the fix is
in what both read, an address as structural and the interleukins among the shipped terms.
