# A revision read beside the version before it

`compare OLD NEW` is the one new command of the editor and referee layer (decision 1): a referee
reading a revision has two versions and a letter that says what changed, and `audit` reads one
paper. It is a command of its own, in the "Checking & Audit" group, and it has no `--strict`:
nothing it reports is counted (decision 8). It prints the confidentiality notice every time
(`comparing.NOTICE`, decision 5), and the shell guard asks the person before an agent runs it,
whatever its options (`hooks._reads_in_confidence`, decision 4). It sends nothing.

**Reading** (`comparing/versions.py`). Each version is read as `audit` reads a paper: a Markdown
or text file as typed; a .docx through `read_docx_text`, a paragraph a line, its headings by
their styles and its tables cell by cell, with no pandoc; a LaTeX entry and the files it inputs
through `auditing.latex.read_latex`, as the Markdown its document prints (`printed`, the
quoting view), each line placed back at its `.tex` file and line, its tables' cells from the
audit's reading of the source, and its tables and figures numbered as the printed view G2's
pointers read numbers them (`printed._pointing_events`), in the order the document prints
them, each file where the file before it inputs it: a float of each kind `commands.FLOATS`
lists, one display for each caption, none for a float continued from the last, a file input
inside a float read as that float's, its caption and its cells. Where that view writes a
display it cannot count, a `longtable`'s caption, a `\captionof`, a float whose caption it
does not read, no table (or figure) of the version is numbered, and a note says so: each is
then matched by its caption alone (round 2 of #483: a regex of its own missed a
sidewaystable, counted a float of two captions once and a continued float again). A table
display has the cells of a table only where it is its float's one table display and the
float holds one table, its own or the one file it inputs, read for no other float; any other
count (two captions over two tables, one over two, a picture of a table, a file input not
read or read already) has its cells "not read", and is never said to be the same (the fix
round of #483: the second of two captions took no cells and read as the same). A PDF is
read as the audit reads one ("A PDF manuscript", below), with no table and no figure. A
version that holds no words is refused: there is nothing to set beside the other. Each version keeps its sections
(title as printed, `section_names.plain`, and its own text to the next heading), its tables
(label, caption, rows), its figures (label, caption) and the lines set apart from the prose,
the reference list's (`audit.bibliography_spans`) and the tables'.

**Setting side by side** (`comparing/differences.py`). Sections are matched by their folded
titles, a second section of one title with the second; the longest run of matched sections in
the same order stands, and the others are said to have moved. A table is matched by its label,
"Supplementary Table 1" and "Table S1" being one label, and one with no label by its caption,
then by the order of those with neither. Its columns are paired by their headers where a
header is in each version once, wherever the column stands, as typed first, and in any case
only where the header as typed has no partner ("n" and "N" are two columns), and by their
order only among columns with no header or one repeated; a column in one version only is said to be new or
gone and its cells are not compared (round 1 of #483: by their places, a column inserted paired
every later cell with the wrong one). Its rows are paired by their first cell. Figures are matched by label and their captions compared. The numbers,
citation keys and bindings of the prose are `reworded.facts`; the two proses are cut into
sentences and lined up as `claims.changed` lines them up, and within one changed stretch a
fact gone and one of its kind new are one fact changed where they stand in two sentences
paired as alike, each sentence of v1 with the one of v2 that shares most of its words, the
likest first, each taken once ("B was 7." made "C was 9. B was 8." changes 7 to 8 and makes 9
new; round 1 of #483 paired them in order); and so are two in a sentence that
stands once in each version and reads alike but for its citations and bindings, which a
sentence's words leave out. What is left over is gone or new, placed where its sentence is
not in the other version when those places account for it, and at every place it stands
otherwise. A .docx's paragraphs are set a blank line apart for this, so
that a heading is no part of the sentence after it, and its lines are read back to the
paragraph's. The claims are `claims.moved`, its "before the edit" said as "in v1".

**v2 audited** (`comparing/report.py`). `audit` runs on each version with no outputs, G6 and
G14 with it, and each finding of v2's is marked "stood in v1" where v1's audit gave one of the
same gate and code that says the same, word for word and number for number, the lines and
files it names included, and "new in v2" otherwise (the fix round of #483: with its lines
masked, a stray fence at line 10 of v1 and another at line 50 of v2 were one finding); two alike in v2 and one in v1 are one of each. Round 1
of #483 marked a finding by whether its sentence was in v1, and a finding on a line nobody
touched can come from a change elsewhere: the Abstract's 12% found nowhere once the Results
said 13%. The mark leans to "new in v2", which sends the reader to read.

**The letter and the referee's comments** (`comparing/letters.py`). The quotations are read as
G7 reads a prose quotation, four words or more in double marks (`gates.quotations.WORDS`), and
each paragraph of a block quotation besides. Straight marks are paired within a paragraph,
in order; where a paragraph's are odd in number, or one of them follows a digit, where it
may be an inch's mark (a 5" screen) or the end of a quotation that ends in a number, which
of them is no quotation's cannot be told, and none of its straight quotations is read: a
note names the paragraph, or the comment it is in (the fix round of #483 dropped an
inch's-mark rule that paired the openings of two quotations ending in numbers) (round 2 of #483: a rule that
took a stop before a capital for a sentence's end read neither quotation of a line that
quoted "the U.S. Food and Drug Administration"). Each is looked for in both versions as G13 looks
for a quoted revision (`revision.as_quoted`), as words of its own: not the start or the end of
a longer word or number ("was 2.1" is not in "was 2.15"), with a curly apostrophe read as a
straight one, and given one of four outcomes (docs/refereeing.md). A quotation in
neither version that the referee's own comments hold says so, as a note: a letter quotes each
comment before answering it. The tables, figures and section titles a letter or a comment
names are facts, changed or the same, never a verdict. A comment is matched only by what it
quotes or names; the rest are listed to read. A .docx letter or comments file is read a
paragraph a line, and each paragraph is set a blank line apart, so that each is a paragraph
of its own and, in a comments file with no numbers typed, a comment of its own: Word writes
a list's numbers into no text (round 2 of #483). No message says a comment was answered, and a
test holds that.

## A PDF manuscript (2026-10-30)

A referee is mostly sent a PDF, and an editor's system makes one of the submission. Decision 2
of the layer (Basile, 2026-10-29): its text is read as `proof` reads a proof, and nothing the
text cannot give is claimed (`auditing.pdf`). `audit` reads a PDF named on its own, and
`compare` a version that is one.

**Reading.** `pdftotext`, in UTF-8, in both its orders (`proof.reading._pdftotext`), each read
as `proof` reads one (`_paged`: the running head and foot, the page's number and the margin's
line numbers taken out, the printed number of each line kept where the PDF prints them). One
reading is kept. Where the `pdftotext` is poppler's and its drawing order holds fewer than 95%
of the layout order's words, the layout order; otherwise the one in which the margin's numbers
were read; then, under poppler, the drawing order; then the one with more lines, then the
layout order. On this machine's two builds (2026-10-30): Xpdf 4.00's layout order gives a
paragraph a line, a page's text one line where a manuscript's lines are numbered, and its
drawing order a line a line; poppler 24.04's layout order sets the margin's numbers apart as a
column, which `_paged` drops, and its drawing order keeps each in front of its line. Poppler's
drawing order is kept because its layout order, on two columns, sets a numbered reference
list's first entry after lines of the column before, and the entries are then not told apart;
its drawing order reads a page as Xpdf's does (Basile, 2026-12-16: lists told apart on the 200
papers of the reading measure, 179 in poppler's drawing order, 178 by Xpdf, 119 as poppler's
reading was kept before). Where a PDF sets its words apart by where it draws them rather than
by a space, poppler's drawing order runs them together ("Single-nucleusepigenomicprofiling")
and holds fewer words, each counted where it holds a letter: 68% to 94% of the layout order's
on the five PDFs measured that do it (three of the 200 papers, pdf-med-C6 and C8 of the
real-paper corpus), and 97.5% or more on the 250 others. Below 95% the layout order is kept,
though a reading run together often has more lines, and though the margin's numbers are read in
the drawing order alone, so that its lines are then placed by page and line without the numbers
the PDF prints (`auditing.pdf.DRAWN_WORDS`, Basile, 2026-12-16). A number is no word there:
numbers left in a reading, the margin's among them where they are not read as line numbers,
would lift a reading run together over the bound (review of #1131). Without `pdftotext` a PDF
is refused with one sentence, exit 2, before anything is read: pypdf is no
runtime dependency, and a PDF read some other way would not be read as this says. A PDF that
gives no text, a scan, is refused too; one `pdftotext` fails on (a damaged or encrypted file)
or does not answer is refused with that, not called a scan (round 1 of #486). `pdftotext` is
waited for 120 seconds, as for `proof`, and `pdfinfo` 30; a program that takes longer is said
not to have answered. A file read is kept while it is unchanged (its path and its bytes'
SHA-256), since `compare` reads each version in several places, and each reading is two
processes.

**Places.** The text is a line of the PDF to a line, and each line keeps its page, its line
counted down that page's text as read, and the number the PDF prints in front of it. Every
place the audit and `compare` give in a PDF is "page 3, line 12", with "(numbered 145)" where
the PDF prints that line's number; a number `_paged` counts on between two printed ones is
not shown as the PDF's (round 1 of #486), since it can be one off; in JSON `page`, `line` and `printed_line` (`auditing.report.placed`). The
readings that hold a line keep the line of the text, and the report says it as the page's
(`auditing.report._Show`); G4's, G6's and G14's findings, read on Markdown staged from the
text, are put back at the text's line (`auditing.gates._staged_pdf`, `_Staged.lines`).

**Places in a .docx.** The audit reads a .docx a paragraph to a line twice: its own reader's
text for the numbers (`text.docx`), and the Markdown pandoc converts it to for G4, G6 and
G14, a paragraph to a line with blank lines between. Neither line is one a reader can find in
Word: the author's audit of 2026-11-10 sent him to "line 34" and to "defined later at
paper.docx:517". So a place in a .docx is its heading and its paragraph under it, "Methods,
paragraph 3" (`auditing.paragraphs`): a line that is not blank and not a heading is a
paragraph, counted from 1 under each heading; a list's item is one, as Word counts it; a
table is one, every line of it, said "(a table)", the lines of its rows' starts and of its
empty cells among them, which the document's reader writes as " | " and as nothing; the
lines of a paragraph Word breaks inside (Shift+Enter), which pandoc ends with a backslash,
"\r\n" after it on Windows, are one; what stands before the first heading is "before the
first heading", and a document's notes, read after its body or written by pandoc after its
last paragraph ("[^1]: ..."), "the notes". The headings are those the audit reads for its
Abstract (a heading style, or a typed title where the document has none,
`text.docx.typed_heading_levels`) and, in the converted text, those `split_sections` reads,
their bold, attributes and escapes taken off; a heading with no words is none. The report
keeps both placers apart, the document's by its path (`AuditReport.places`) and the
converted text's on each run of the gates (`GateRun.places`, `JournalRun.places`), carried on
each of their items (`Item.placer`) for the JSON and the report draft; a place a message
names, "it was defined at paper.docx, Methods, paragraph 1", is said by the converted text's
(`_relocated`). In JSON a finding gives `heading` and `paragraph` beside its `line` (review
of #616, which found the draft reading the converted text's lines by the document's placer,
a table of two rows counted as three paragraphs, and a line break as two).

What a gate quotes from the converted text is said as Word prints it (`gates.as_in_word`):
Markdown's escapes taken off ("p\<0.05" was printed), and a word quoted in emphasis, "'*p*'",
said as "'p' in italics". A G6 phrasing finding no longer opens with its rule's name,
"importance-tail:", in any audit. A number's quote is its line around it, up to 60 characters
each side (`audit.around`): the line's first 140 characters were quoted, and in a .docx,
whose Abstract is a paragraph to a line, the number was often past them.

**A PDF report.** "The best would be an interactive pdf", the author wrote of the text
report (2026-11-10), and chose that the package write it itself, with no dependency, over
fpdf2 (LGPL, Pillow and fontTools, a font to ship) and over an HTML page the browser prints:
the page runs under Pyodide, where the package installs nothing a PDF library needs.
`audit --pdf FILE.pdf`, and the page's "Save the report as a PDF" from the same audit
(`web.report_pdf`), write the report's view with every place and every section
(`auditing.report_pdf`, the view `--details` gives the page) through `pdfwriter`: pages of
A4, the four standard fonts in their Windows-1252 encoding, lines broken at spaces by
Adobe's metrics and a word wider than the column at its edge, a bookmark for every heading,
nested by level, and a link from each check in the table to its section. A character the
encoding lacks is written as a reader would type it, its letters without their marks, or
"?" (`pdfwriter.printable`); a string's parentheses and backslashes are escaped. Held by
`tests/test_properties.py::test_a_pdf_report_prints_every_word_within_its_page_and_marks_every_heading`,
which reads the PDF strictly with pypdf, with five broken rules.

The author then asked for it "interactive and visually appealing ... professional, modern"
(2026-11-11), with a line saying it was made with manuscript-guard and one saying how few of
its checks an audit runs, with a link to using it fully. So `pdfwriter` draws shapes as well
as text, filled and rounded rectangles and lines in colour under the text that follows them,
links out to an address beside links to a place, and a frame on every page (`Margins`): the
title at the top of every page but the first, and at the foot "Made with manuscript-guard",
a link to the project's page, and the page's number of all. The report has a cover band;
a tile for each check, coloured by where it stands (`summary.standings`: nothing found, to
look at, counted as an error, not run), read from what the check found and not from its
line's words, each tile a link to its section; each section under an accent bar with a link
back to the summary; each kind with its count in a pill and its hint in a box; each place
with its quote under a rule; and a closing panel saying that an audit reads a finished paper
through a few of the gates, in part, against all of them for a paper written with the tool,
with the link. The panel names the gates this audit ran (`report_pdf.gates_run`): G2 always,
and G4, G6 and G14, or G7, only where they read something, not where they left only a note
of why not. A tile is clear only where its check found nothing: a check that did not run or
read nothing is not run, whatever note its section prints, and a section that lists
something for a reader, a rule to check by hand or the references by an author, is to look
at. Everything is still the four standard fonts; a heading still is a bookmark. Held by
`tests/test_report_pdf.py`.

**A report to move around in** (the author, 2026-11-12: "make the pdf really interactive",
once the page showed it). Under the summary, *In this report* lists each note (what was not
read, how the headings were read), each paper's words with each kind of finding and its
count under them, and each other section, each line a link to where it stands with the page
it prints; each paper's words have a place of their own, as two under one took the first's
(round 1 of #646). Each kind's heading links back to the contents, and the title over every
page after the first links back to the summary. The pages a contents gives are only known once the
report is drawn, so it is drawn twice: the numbers stand in a column of their own width, so
the second drawing is laid out as the first, and the test reads each printed page against
the bookmark of the kind it names.

**A commented copy.** The author asked for a report he could work in rather than read beside
the paper (2026-11-10, "an interactive" one). `audit --commented FILE.docx`, and the page's
"Save the paper with the findings as Word comments" from the same audit (`web.commented`),
write a copy of the .docx with each finding of the report on it as a Word comment by
"manuscript-guard audit" (`auditing.commented`): its section, message and hint, and whether
`--strict` counts it. The paragraph is found by the finding's quote, not by its place,
since the two readers count paragraphs apart where one drops one: the first paragraph that
holds the quote's longest stretch the report did not cut, its words matched across runs and
layout space, no word's edge asked of either end (a gate's quote is cut at a character
count); a quote in no paragraph as Word holds it, a gate's from the converted text with a
link's address or a mark Word does not print, falls back to the finding's own words where
they hold a letter. The comment stands on those words, the word the message quotes or opens
with where the quote holds it (`words_of`), the one of its places nearest where the quote
has it; on the quote's stretch where there are none; on the whole paragraph where they begin
or end in a field or a link. A finding with no line, no quote, or words in no paragraph is
listed in one comment over the first paragraph, so none is lost. The comment's range is put
between runs (`tracked._write_comment`) and no text moves; the comments part, its
relationship and its content type are added where missing, and every namespace the
document's root declared is declared again (`_declared_again`): ElementTree writes only
those its elements use, and without the ones Word names in `mc:Ignorable` Word 16 said the
author's copy was damaged (2026-11-10). A run split where a comment begins carries a
recorded change of its formatting into both halves, and the second is given an id of its
own (`tracked_copy.distinct`). Held by
`tests/test_properties.py::test_a_comment_stands_on_the_words_of_its_finding_and_changes_no_text`
with five broken rules; on the author's paper Word opens the copy with 49 comments.

**A copy in Track Changes.** The author's decision of 2026-11-11: `audit --tracked
FILE.docx` writes one copy of the .docx in which each correction G14 is sure of
(`gates.language.language_edits` through `corrections.corrections`) is a Word tracked change
by "manuscript-guard", and every other finding a comment as `--commented` writes it
(`auditing.tracked_copy`, inside `auditing.commented.write`). They are worked out only where
the copy is asked for (`run_gates(corrected=True)`, Basile, 2026-11-12: "only when asked"), so
an audit without `--tracked` reads G14 once, as before. The edits are of the Markdown
pandoc converts the document to, so each is first given as the document prints it
(`gates.as_tracked`): pandoc's escapes taken off, its two and three hyphens and three dots
put back as the en dash, em dash and ellipsis it writes them for (its `smart` extension,
pandoc 3.9), with up to 40 characters of its line either side, cut at a word and at the
nearest mark Markdown writes and the document does not print, and without the marks that
open a heading or an item of a list. One whose own words hold such a mark, or a quotation
mark pandoc writes straight for either curly one, or a line's end, is left out with why.
The rest are looked for in every paragraph as Word holds it, across its runs, the words
around matched across layout space and either curly quotation mark, and in the footnotes
and endnotes too, which pandoc converts with the body and where nothing is written: found in
no place, in two, only in a note, or in anything but a plain run, a correction is left out.
An edit `corrections` refuses, two readings changing the same words otherwise, is a place
of its finding left out as well (`gates._refused`, round 1 of #666). Each placed one is
written from difflib's opcodes on its old words and its new, so only the characters that
change are deleted (each run of them in a `w:del` of its own) and inserted (in the run
properties of the text they replace, or of the character before them); no paragraph mark
is deleted, which Word 16 never returns from accepting where it is the last (#396). A
finding's comment is left out where a placed correction of it stands on its line and holds
its own words, and no correction of it was left out (`covered`): of a kind said once for a
word (`spelling-variant`, `abbreviation-unused`), the corrections holding that word; of
any other, every correction of the kind; one left out because it changes nothing the
document prints keeps nothing. A run split where a change begins, or copied for the text
put in, carries no revision id of another: a copied change of formatting is dropped from the
inserted run, and each revision is given an id of its own (`distinct`). Before the copy is kept it is read back with this
copy's own revisions accepted and rejected, any the document had left as they stand: each
paragraph must read as the document's with each correction made, and as the document's.
Where either does not, no copy is written, and the audit says why. Held by
`tests/test_properties.py::test_a_tracked_copy_makes_each_correction_where_it_stands_and_nothing_else`
with six broken rules; in Word 16 over COM (2026-11-12) the copy opens without a word of
damage, and Accept All and Reject All each leave the text the check expects.

**Said for a reader.** The text the command line prints is for a script as much as for a
person: it says which flag would have run a check, "(--against)", "(--lookup)", and what
`--strict` counts, "(not counted by --strict)". The page, the PDF and the comments of the
commented copy are read by someone who runs no script and may never have seen the command
line, and the author found them "still hard to read and not user friendly" (2026-11-11). So
the view they are drawn from (`report.view`) and each comment's text go through
`auditing.reader`: each of the text's phrases for a script is said for a reader or left out,
"(counted by --strict)" is "(counted as an error)", not that the audit failed, which without
`--strict` it does not, and a finding's context is quoted without Markdown's marks of
emphasis, outside its code spans, as the document prints it. Its ends are not marked as cut:
a gate's context is cut at a character count, or not at all near a paragraph's edge, or is
no quote (a list of samples), and only the gate can say which. The text keeps every flag:
the page shows it in a fold, and CI holds it to the command line's word for word. The line
on what `--strict` counts goes with the phrases that name it, from the page and from the PDF;
neither heads the findings with the paper's name where one paper was audited, nor a kind with
its check's code (the page since #627, whose drawing of the view says so and draws the line
on `--strict` only where the view gives it). A place a
.docx's or a PDF's finding names in its own paper is said without the paper's name, "defined
later at Conclusions, paragraph 26", in the text too: the report names the paper above it
(`gates._relocated`). Held by `tests/test_audit_reader.py`, which audits papers whose text
names the flags, with a flow and a design given, and finds none in the view or in the PDF.

**Headings, exact.** A PDF marks no heading, and guessing one from a line's shape is a rule
that reads text. So a line is a heading only where it holds a section's name and nothing else
from a closed list (`auditing.pdf.HEADINGS`: the parts of a paper, the reference list's
names and the back matter's), numbered or not, its first letter a capital
(`heading_title`), and a test names each. A section under any other title is read as the one
before, and the report says so. A structured abstract's own headings, set on lines of their
own, are placed exactly where they can be: where the heading after the Abstract's is one a
structured abstract has (`ABSTRACT_PARTS`) and an Introduction comes after them, every
heading between the two is the Abstract's, a level under it (`PdfText.placed`), in `compare`
too (round 2 of #486): a Lancet "Summary" with its Funding line, or a BMJ abstract, is placed
so (the fix-only round of #486 kept this over ending the Abstract at a heading of another
name). Two shapes of line are headings besides (Basile, 2026-11-15, decisions 22 and 23, after
the real-paper corpus; `auditing.pdf.headings_of`), each only where the names read nothing,
as a Word paper's run-in label is read where no heading names the Abstract (round 1 of #686:
read anywhere, each made papers the names placed unplaced). Where no line names the
Abstract, the first line before the first heading that opens on the Abstract's run-in label
and goes on (`section_names.run_in_abstract`, a Word paper's rule) with a word, a capital
first, "Abstract: The second generation...", is the Abstract's heading, the rest of the line
its first text; one that goes on with a digit, a bracket or other punctuation, or a word in
lower case, is a title page's counts, "Abstract: 248 words; Main text: 3,512 words",
"Abstract: (248 words)", and no heading (round 4 of #686: Basile chose this exact rule after
a rule for the counts failed twice). It ends as an Abstract read from its lines does;
after it, a reference's title or a quotation that opens so titles nothing. And where the names cannot be placed alone and can
be with them, each line after the Abstract's end (where the name after the Abstract's is
no part of one or a Background after its words, at it; else at the first study's line,
which ends a structured Abstract's parts too, as in an APA paper with no heading over its
Introduction: rounds 2 and 3 of #686) that opens on "Experiment" or "Study", a
number or a Roman numeral and a colon (`study_title`), with a name after it before the next
such line that is no back matter's, is a multi-study paper's heading over the names after it, a level above them, to
the next such line or the end, so that each study's own "Method" and "Results" are placed
and a name stands twice only where it does under one study. A run-in "Keywords:" under
the Abstract's own heading, after its words and before the next heading, ends the Abstract by
a Word paper's rule (`section_names.keywords_end`, decision 24; window C of the real-paper
corpus, row 8): the line that opens on the label and goes on (`run_in_keywords`) is a heading
of its label, "Keywords", a run-in one like the Abstract's, where words stand after it before
the next heading, and the headings after it are the main text's either way
(`auditing.pdf.keywords_line`). A body whose numbered titles name no section, "1.1 Study
population", ran on as the Abstract to the next name. Where it is a heading, the rest of the
label's line is the list of keywords, a paragraph of its own where G4, G6 and G14 read the
PDF; with no words after it before the next heading, "Keywords: QXR; falls" over "1.
Introduction", it is no heading, and its line is staged as the next line of the Abstract's
paragraph, which G14 reads as the Abstract's prose, as on main. Where there
is no
Introduction after them, or one name stands on two lines among the Abstract's own headings or
among the rest, which section is the paper's cannot be told from the names: the PDF's lines
are placed in no section, so the Abstract is not compared with the Results and no causal word
is read, G4's limits on the abstract's and the main text's words are said not to be checked
(never passed or failed: round 1 of #486), and the report says why.

**What runs on the text.** Each P against its statistic, each estimate against its interval,
the numbers against `--against`, the Abstract against the Results, the reference list (found
by its heading, as in a .docx, and ended where a list under no heading ends,
`audit._end_under_no_heading`, at a caption or a title of back matter) and `--lookup`, the
causal words and the cited
sentences (a line of a paragraph a line: a sentence goes on from one line to the next,
`_Source.wrapped`), G6 and G14 on the text staged as Markdown with each heading made one, and
with `--journal` G4 on the same. Each line is a block to the classifier, as a .docx's
paragraph is.

**The reference list** (`references.census_of_printed`). A PDF's text has no blank line
between two entries, so an entry is told apart only by its number: the list's first line opens
one, and a line opens the next only where it starts with the number after the last, in the
form the first's number has: "2." or "2)" or "[2]", or the number alone before a capital, "2
Rosenquist R" after "1 Swerdlow SH", as Wiley, Oxford and the Royal Society of Chemistry
print one (Basile, 2026-12-07, "Bare numbers first"; a first line numbered alone opens such a
list only at 1).

A list whose first line carries no number, one by author and year, is told into entries
another way (`auditing.unnumbered`; Basile, 2026-12-08, "Indent, then shape"; 1,987 entries of
26 of the 200 PDFs of the reading measure were not told apart for this reason alone). Where
poppler gives each word's place and the list's lines are set at two edges, a line opens an
entry by the edge it is set at: the one set out in a list that hangs, the one set in where a
journal indents an entry's first line, as Frontiers sets some of its lists; the edge more of whose
lines start as an author's name does is the one tried first. Elsewhere, and for a line whose
edge nothing says, a line opens an entry where it starts as an author's name does after a
line that ends as an entry does. Either reading is kept only where the entries it gives are
in alphabetical order by their first words, 95% of them at least and five entries at least: a
list by author is sorted, and the lines a wrong reading opens on are not. The list ends at its
last entry in order, and what the PDF sets after it under no heading the audit reads, a
statement of interests or of copyright, goes on that entry, as the lines after a numbered
list's last number do. Such a list is "not numbered": its entries are counted, each
identifier is its entry's, an entry with none is looked up by its title, no citation is held to
an entry, and the report says how the entries were told apart. The audit asks poppler for the
words' places of such a list only.

Where a list with no number is in order neither way, an entry
holds more than one DOI or more than one PMID, or a line in the list's own form opens with a
number above the next one (an entry left out, "1. 2. 4."; round 2 of #486; in a list numbered
alone, where a wrapped line opens "18 Suppl 7", only where the number after it opens a line
before the one expected does), the entries are
not told apart, and the report says why, naming the numbers ("its numbers go from 2 to 4"): each
identifier is looked up alone, one that ends a line among them, so that a retracted work is
asked about; no citation is held to an entry or to their count (no `entry-never-cited`, no
`citation-beyond-list`); and the report says so (`entries-not-told-apart`). An identifier of
such a list that ends a line with more of the list after it may run on to the next: a registry
that has no record of it is said not to have it "as printed", with that said
(`not-found-as-printed`), never that the work's DOI is unregistered. In a list whose entries
are told apart, a DOI or a PMID that ends a line its entry goes on after is not sent, and is
listed as not looked up (`identifier-not-sent`), rather than sent cut and reported
unregistered (round 1 of #486); so is one cut before it starts, "10.1016/" or "doi:" alone at
a line's end, in any list (round 2), unless the identifier it introduces begins the next line
of the entry ("doi:" then "10.1016/...", as NLM breaks it; "PMID:" then its digits), where
that identifier is read and sent. A line that ends in a hyphen or a dash never ends an entry,
so a number line right after it, "112-" then "118. doi...", goes on the entry and is neither
an entry nor a skip, and a wrapped Vancouver list stays numbered (the fix-only round).

**What does not**, each said in the report: a table's cells (a PDF's table is lines of text;
its numbers are read as the text's, and no total, share, mean, flow or count held back is
read in it), the journal's limits on figures, tables and display items, and in `compare` the
tables and the figures (`displays-not-compared`, once for each, and a table or a figure the
letter or the comments name is "not compared": never "the same"). Where one version is a PDF
its tables cannot be set apart from its prose, so the other version's are not either: the
numbers of both are compared the same way, and the report says so once
(`tables-read-as-prose`; round 1 of #486: v1's table numbers were "new" in v2). The Document
section reads a PDF's Author field only, through `pdfinfo` where it is installed, and the
blinding check reads the text, the running heads and feet the reading takes out of it (each
said as "the running head of page 1", round 1 of #486) and that field; where `pdfinfo` is not
installed both say the field was not read. A PDF in a folder given to `audit` is not read and is counted in a note: one there is
as often a figure or a copy of the paper beside its source, and a LaTeX paper's folder holds
its figures as PDFs.
