# Auditing existing papers, and saying what the audit is worth

`check` works because manuscript source contains bindings: a results-derived number cannot
be written as a literal, so nothing passes by coincidence. An existing paper has no
bindings. Every number is a literal, and the only available question is the weak one — does
this number appear anywhere in the outputs?

That is precisely the set-membership check this project's predecessor was built on, and
which was measured and found near-vacuous: with the analysis outputs as the backing set,
100% of integers up to 100 and 97% up to 1000 already matched, and of fifteen deliberately
corrupted headline numbers it detected none while reporting success.

So `manuscript-guard audit` reports two things, and the second is not optional: the numbers
matching nothing, **and what a match is worth in this particular project**, computed from
the backing set the user actually supplied. On the worked example, pointed at the raw data,
it reports 100% chance-match on every integer and says a match means almost nothing. Pointed
at the analysis outputs, 24%. A clean report cannot be mistaken for a clean paper.

A number the outputs hold at more places than the paper prints is found as a rounding and
listed apart, not counted by `--strict` (#839, proposed and first written by LUgABeEEE in
#842; Basile, 2026-11-30). It is the relation the Abstract against Results takes for one
(`abstract.coarser`), at the places printed, trailing zeros included: 3.84 is not 3.80. What
a match is worth is measured a second time with the roundings in, since outputs at full
precision hold a rounding of most small whole numbers. `auditing/roundings.py` looks a
printed number up among the sorted outputs rather than writing out each output's forms.

A mark a paper writes around a value is no part of it there: "±0.51", "≈3.42", "3.4×",
"**3.42**†", "3.4-fold", and the hyphened "to" of "0.27-to-1.00" (#888, reported and first
written by LUgABeEEE in #891). The marks come off in `audit._as_printed`, after the
classifier has judged the atom as typed, and not in `text/tokens.py`, which `check` reads:
trimmed there, the "3×" of "grade 3× more often" was the label "grade 3" and a ratio typed
in the text passed G2 (Basile, 2026-11-30). `check`'s atoms and the findings' keys are
therefore what they were.

A percentage whose outputs hold the proportion, "38%" for 0.382, is found apart, as one
(#888; Basile, 2026-11-30). No unit of the outputs is read, so 0.382 may be 0.382%: the finding
names the number stored, `--strict` does not count it, and what it is worth is measured over
percentages alone. A hundred proportions at full precision hold some 63% of the whole
percentages and 10% of those of one decimal. A match and a rounding come first, and only numbers stored
from 0 to 1 are read so, where the paper types the percent sign at the number.

Making it usable on real documents needed four things, three of them lessons from the
predecessor:

- **Table cells kept apart.** Word stores a row with no separator between cells, so a naive
  read turns `39 | 20 | 26 | 16` into 39,202,616 and silently skips every table. A wrong
  count in Table 1 survived every check for exactly that reason.
- **Tracked changes resolved.** A document under review holds both the old text and the new;
  reading it raw reports corrections as errors and misses what will be published. Text moved
  away goes with the deletions, and so does a deleted line break or tab: read as a space, it
  parted a minus from its number. A paragraph whose mark was deleted or moved away runs on
  into the next one; read as two lines, "-0.5" and "1" matched two outputs where the paper
  prints -0.51. The joined line takes the last paragraph's style, and so ends a reference
  list only if that one is a heading. That is what Word 16 shows once the change is
  accepted: when it deletes a mark itself it first copies the first paragraph's style onto
  the second, keeping the old one in `w:pPrChange` (verified 2026-09-24). A text box is
  read after the paragraph holding it, not where it is anchored, which split that paragraph
  in two. It is read once: Word writes every text box twice, as DrawingML and again as VML
  in an `mc:AlternateContent` fallback (verified 2026-09-24, Word 16), and reading both
  reported each number in it twice. The fallback is skipped, as the import's reader skips
  it. What Word puts only in a fallback is read from the choice instead: an emoji inserted
  in Word can be a `w16se:symEx` there (pandoc issue 11113; set as text through Word's COM
  interface, one was saved as plain text), and without it "12", the emoji and "34" read as
  1234. The paragraphs of a text box deleted or moved away start no lines: left empty, one
  styled as a heading used to end the reference list it sat in. Nor does a table row
  deleted or moved away, although neither kind of row is wrapped in a deletion. A deleted
  row is marked in its own properties (`w:trPr/w:del`), and a row moved away is not marked
  as a row at all: Word 16 moves the mark of every paragraph in it, a nested table's
  included, and writes no row-level change, since the format has none for a move. A text
  box's paragraphs are left unmarked, the box going with the moved text it is anchored in,
  so they are not counted (verified 2026-09-25: each tracked copy Word wrote reads the same
  as Word's accepted copy). The row's text was dropped but its row and cells still broke
  lines, and a cell styled as a heading ended the reference list there. An inserted row
  (`w:trPr/w:ins`) is read. A table whose every row is gone parts nothing: a paragraph whose
  mark was deleted before it runs on into the one after it, as Word 16 shows it.
- **The bibliography dropped.** Recognised by heading where there is one and by entry shape
  where there is not (author-year, or the numbered styles' `2019;393:100`), because citeproc
  appends a reference list with no heading to cut at. It ends at the next heading, so an
  appendix or a footnote after it is still read. Otherwise every volume number and page
  range is reported. A heading is read without the attribute block pandoc takes off it:
  `# References {-}`, the usual way to leave the list unnumbered, was no heading at all, so
  nothing was cut and a book or a web page in the list had every number reported. On a line
  nothing marks as a heading the braces are printed, and it is not one.
- **Rendered citations classified.** In source a citation is `[@key]` and gets masked; in a
  built document it has already become "(Smith and Jones 2019)", and without a rule for that
  every citation in the paper is an unexplained number.

Verified end to end: the example's built document audits clean against its own outputs, and
one digit changed in the reporting odds ratio is reported with its line and context.

## Reading anything, and what needs no outputs (2026-10-28)

The audit read Markdown and Word, and refused a `.tex`. It now reads a LaTeX paper through
the reader every gate uses (`auditing/latex.py`): a `.tex` named is an entry, and its
folder's `.tex`, `.sty` and `.cls` files are what its `\input`s resolve to, as they are for a
project's `main.tex`; in a folder given, every file with `\documentclass` starts a paper of
its own, and a file no entry inputs, or that a class or a package inputs, is named under
"Passed over" rather than read. Each file is read as G2 reads one, at its `.tex` lines, its
`thebibliography` cut, and each refusal of the reader in a file the entry reads named where
`--strict` counts it. Its
tables are rows of cells (`text/latex/tables.py`), split where LaTeX splits them, so an n (%)
and a mean of whole numbers are held in a LaTeX table as in a Word one.

A `.txt`, `.md` or `.markdown` file in an entry's folder, or in a folder under it, is passed
over too, and named there a line to a file, unless it is also named on its own
(`auditing.latex.set_aside`; Basile, 2026-11-22). An arXiv bundle keeps a readme and its
ancillary data as text beside the source: the robustness sweep of 2026-11-21 found
`anc/featex-tran.txt` of arXiv 1709.01713, a 908 KB transcript, audited as a paper, and
classifying its 141,923 numbers took most of a 120 s budget. Passing over only `anc/` would
have read the next bundle's data kept anywhere else. An entry that prints `$body$` or
`${body}` outside a comment, a pandoc template, sets no text file aside itself, since the
Markdown paper beside it is the paper it prints; another entry's folder that holds that paper
still does. Only an entry a folder given holds sets aside what is under it, and only one with
`\documentclass`: `audit main.tex supplement/` reads the supplement's Markdown (round 1 of
#753).

`--against` is optional. A paper often reaches an auditor without its outputs, and the
checks that need none, the P worked out from its statistic among them, were out of reach
behind a required flag. Without it nothing is compared, and the report's first line says so:
"No outputs given: no number was compared with the analysis". The report is now in sections,
Membership, Arithmetic, Writing (G6) and Language (G14), References (G7), and `--json` gives
it in `check --json`'s shape, each finding with its section and whether `--strict` counts it.

G6 and G14 read a project's manuscript, so the paper is put into one made for it in a
temporary folder (`auditing/gates.py`), and each finding's path put back. A .docx goes through
`init --from`'s conversion, so that its words are read as they will be once the paper is
brought in, and without pandoc the two are passed over for it with a note (the author,
2026-10-28). G7's census needs no `references.bib`: the list the audit cuts is counted, its
DOIs and PMIDs, and its numbered citations held to it (`auditing/references.py`). The
registries are asked only with `--lookup`, through `lookup`'s transport, and read as G7 reads
a record; nothing is kept unless `--lookup-cache` names where.

`--strict` counts exact findings only (the author, 2026-10-28). In this PR that is what it
counted before; the P worked out from a statistic, G6, G14 and G7 are listed and not counted.

Round 1 of the review of #463 found the reader's refusals counted where the entry reads no
file: a supplement beside the paper, a document of its own, was refused as a second document
inside it, and a file passed over had its refusals counted under `--strict`. Only a refusal in
a file the entry reads is counted now. A `\bibitem` is reported in the file that holds it. A
.docx's list is numbered by place only where one Word numbering counts every entry 1, 2, 3
from the list (`text/word_numbering.py`, read from ECMA-376 part 1, 17.9): a bracketed number
in an author-year paper's text, `range [0, 100]`, had made every entry "cited nowhere", and an
empty list under a final heading had raised. A Markdown list is numbered as pandoc prints it,
from its first number up, and a number pandoc escaped, `1\.`, as typed. A DOI ends before
`](` and before a stop or a closing bracket it did not open; one no registry has, and a PMID
PubMed does not, is reported, and "no registry said a work was retracted" says how many
entries were asked and how many a registry knew. An entry with no DOI and no PMID cannot be
asked, and is not passed over: the summary's line counts those not looked up, and the
section names each at its place, by its number and its first 90 characters (the author's
audit, 2026-11-11: "we need to check all references, or say which ones were not checked and
why"; he chose that over a search by title, whose match no rule could vouch for, and on
2026-11-12 chose the search with a near-exact match: see "The references with no DOI or PMID,
sorted, and looked up by their title"). A table's rules and colours, `\midrule[1pt]`
and `\rowcolor{gray!20}`, print nothing (`text/latex/commands.py`), where their arguments had
been read as the cell's text and as the paper's numbers. Under `--json` an audit that did not
happen, exit 2, prints `{"ok": false, "error": ...}`: `check --json` prints nothing to stdout
for its errors, so this is the audit's own. An audit that did happen, and could not write a
file it was asked for, exits 2 as well and prints its report, the file and the reason in
`not_written` (the desktop app, 2026-12-24: the report as a PDF into a folder that was gone
showed no finding). It was refused before the paper was read, so that a mistyped name cost no
wait; the reason is still said on stderr before the reading starts. The status stays 2, which a
script that asked for the file already reads as its failure, and `ok` keeps its one meaning,
whether `--strict` would pass.

Round 2 found the table's rules and colours the mask now knows refused where an author
defines them, `\let\toprule\hline` among them, and the rest of the file read as typed by
every gate: they are a package's commands now, an author's own where booktabs or colortbl
is not loaded, and an author may define them again where it is. A SICI DOI keeps its
`<...>`, and an emphasis or a code mark after a DOI is no part of it. A Word level is read
as counting 1, 2, 3 only where it is resolved for sure, its own level's number alone in its
text, and an empty paragraph of a numbered list takes its number, as Word 16 prints it
(checked over COM). Word 16 also showed a numbering with a `startOverride` starting again at
1 after another of the same abstract numbering, and a third with none counting on from the
first, which is how `word_numbering.py` keys a count. What is compared above the list is the
count alone: a paragraph with words outside a table, numbered in the list's count, makes
the list not numbered by place; one in another count, an empty one, or one in a table's cell
is not looked at.

## A table's totals, and a count held back that they give away (2026-10-28)

A total printed beside its counts is arithmetic a reader can do, and nothing did it.
`stats/margins.py` reads a table, a paper's in `audit` or an emitted one in `check`, as
lines: a total and the two or more counts it totals. A row labelled Total, Totals, All or
Overall, anchored at both ends, any case, nothing after the word but an n, an "n (%)", footnote marks
and punctuation, totals the rows above it back to the last row with no count in it or the
last total row; a column so headed totals the columns before it back to the last total
column or the labels. The header is the first row and each row before the first row of
counts that is words or has no label, so a Word table's second header row of years is no
row of counts; a row of words further down changes no column. A cell is a count only where
its count is certain, the project's rule for a text-matching path that review keeps finding
wrong reads in (the fix-only round of #469, after three rounds of them): a whole number; a
count held back, "<5" or "≤4", the interval from 0 to the largest its bound allows
(`gates.custodian.held_largest`, which `_small` uses too); and an n (%), its share printed
or behind a bound ("12 (<0.1)"), only where its share is its n over a known n within the
rounding it is printed to: its own, its column's header n, or the count of its column's
next total row. An n (%) with no known n is no count, whatever `stats/shares.py` reads it
as, since a mean and its SD has its shape. A line with a cell that is no count is not read,
nor a row or a column that names another statistic, a P, a ratio by its abbreviation ("HR",
not the subgroup "HR+" nor "(HR)" in a longer label) or by its name ("Hazard ratio"), or a
"%" that says no n: "%" and "% (n)" are never counts, and a header cell of only an n or
"n (%)", read clean of its footnote marks, sets its column's n and changes nothing else.
One routine, `feasible`, serves both checks: each member's range given the total is
the total less the others' highs up to the total less their lows, within its own, and no
range at all is a total the printed counts cannot make, `sum-off`. A range of one value is
a count held back that the line gives away. Categories whose shares add up to 100
(`shares._summed`) and whose counts add up to more than their column's header n are the one
contradiction read of a header n (`over-header-n`); fewer is missing data. Over by no more
than (k + 1) / 2 for k categories, rounded down (`within_rounding`), is no contradiction:
rounding each of k weighted counts to a whole number moves it by half a count at most, and
rounding the weighted n once moves it by half a count too, so the printed counts can add up
to (k + 1) / 2 over the printed n, and both are whole. Rounded half to even, as R and
Python round, three counts of 11.5 print 36 against an n of 34.5 printed 34 (round 1 of #625; k / 2 alone allowed one). The audit says it as a note, which `--strict` does not count, and `--json` counts it apart
(`over_header_n_rounding`). Basile, 2026-11-11, after a 22-country survey in the corpus of
52 real preprints whose weighted, rounded tables gave 24 failures, each one to three over.

In `check`, G2's `count-recoverable` (from internal review, as `count-below-minimum`) reads
each emitted table the manuscript or the supplement binds, each declared sum, and each step
and the arms of each flow whose keys are all bound; a step whose reasons overlap is no
partition and is not read. A sum member whose value is not whole is no count, whatever its
display rounds it to. It fails only where the analysis declares the total a sum: a sum
relation or a flow. In a table it warns, both where a total row or column gives the count
away, since a total read from a table's label need not be the sum of the counts beside it
(the patients with any of several events), and where only a column's header n does, since
the n is the categories' total only where none of the column lacks the characteristic
(Basile, 2026-10-28 and 2026-10-29). Nought is no small cell, so a count given away as 0 is
not said. `deposit`'s preflight asks the same of every table of the results files it
carries, through `recoverable_cells`, and warns as `check` does: it does not refuse. In `audit` the Arithmetic section
lists the totals off and the categories over their n, and "Small cells recoverable by
subtraction" each count given away with its value, at `--minimum-cell-count` or, without
one, from 1; `--strict` counts `sum-off`, `over-header-n` and a count a printed total gives
away, and not one only the header n gives (the author's rule of 2026-10-28: exact findings
only), and `--json` counts the two apart. Two lines are never put together: see Known
gaps.

## A flow printed as a list, and the Abstract against the Results (2026-10-28)

A flow of participants a paper prints is arithmetic too, and so is an Abstract that restates
the Results. `audit` reads both, with no outputs needed (Task 3, PR 3).

`stats/flows.py` reads a flow from lists only: a Markdown nested list, as pandoc makes its
items (`blocks.nested_items`, which gives each item's depth and its list); a LaTeX
`itemize`, `enumerate` or `description` nested in another, its `\item`s read where the
reader reads them as commands, so a commented one is not; and a Word list, by each
paragraph's level (`Numbering.level_of`, its own `w:ilvl` or its style's), a heading's line
ending it. Only the list's shape is read. A list with two levels or more and two items or
more at the top, every item at every level giving exactly one count, `n = 412` or
`(n = 412)`, is a flow: its items at the top are the stages, the items under a stage the
exclusions of the step to the next stage, the items under an exclusion the reasons it totals,
and the items under the last stage the arms. That is `Emitter.flow`'s flow, two stages at the
least, and it is held to the same arithmetic, `emit.flow_problem`. Where a step's exclusions,
or an exclusion's reasons, add up to more than they total, they are read as overlapping
(`overlapping` for that step) and a note says so; one of them larger than the step is still
said. A list where an item gives no count or two is noted and not read; items under a reason
or under an arm are noted and not read. In a Word document, text boxes that give two counts
or more are noted: a flow drawn in boxes is not read.

Where the shape is not sure, the reading is a note, never a failure (round 1 of #472). Two
items or more under a stage that is not the last and that add up to it exactly are a
breakdown of it, arms randomised mid-flow or a review's sources, noted and never read as its
exclusions, and the items under one of its parts are noted and not read; a single item is
always an exclusion, a stage's count copied into it by mistake included (round 2). A step
that lists no exclusion, a funnel of stages alone or the step after a breakdown, is held
only to not growing, and what it removes is noted. A count is read with its thousands parted
by a comma or by a space, a no-break space or a narrow one ("n = 12 345", as the Lancet
prints it), and a count a space and a digit follow is no count. In Markdown, an ordered
marker under bullets, or another delimiter, "1)" under "1.", starts another list, with a
blank line between them or none, and another bullet, "*" under "-", does not: pandoc 3.9
reads them so (round 2).

A list of subgroups under their groups, men over smokers and women over smokers, has a
flow's shape, and its counts break a flow's arithmetic. So a broken flow is `flow-broken` in
the Arithmetic section, counted by `--strict`, only where it stands under a name for a flow
(Basile, 2026-10-29): the title of the nearest heading above the list in its file or of a
heading it stands under (round 1 of #472), or the caption or paragraph directly before it,
holds one of `stats.flows.FLOW_NAMES`: a patient, participant, study, trial or subject flow,
a flow of anything ("flow of patients through the trial"), a flow chart, a flow diagram, a
trial profile, participants, selection, CONSORT, PRISMA, STROBE, study population, enrolment,
recruitment, in any case. "Flow" alone names nothing, since "Blood flow" and "Flow
cytometry" hold it. Every heading of the chain names, a paper's title written as a heading
too (see Known gaps). Any other list of that shape is read the same way, and
what is wrong with it is a note, never counted. The heading is the one pandoc prints in
Markdown, the heading command of the `.tex` file in LaTeX, and the heading style in Word;
the paragraph before is the one ending directly before the list, past blank lines, and in
Word the paragraph before it.

The Abstract against Results section (`auditing/abstract.py`) places each line as G8 does,
through `gates.reported.Walk.placing`, which G8's `read` now goes through too: a Markdown
paper's headings (`split_sections`), a Word document's heading styles with their levels
(`DocxText.heading_levels`), and a LaTeX document's printed view, each of its lines read back
to the `.tex` line it was printed from (`printed`, `place_line`, through
`auditing.abstract.place_lines`, which keeps a line's place in the Abstract or where the
paper reports over a place that is neither where several printed lines share one `.tex`
line: the untitled heading that closes an abstract stands on `\end{abstract}`'s line, and
Results text can share a line with the `\section` after it, round 1 of #472). Each file
is placed by its own headings: round 1 carried a split paper's headings from one file into
the next, as G8 does, and took a file for a supplement by its name, which guessed, so round
2 put it back (see Known gaps). Where the paper reports is
every section but the Abstract, the Introduction and the sections that hold its material under
another name ("Related work", "Literature review", "Theoretical framework",
"Hypotheses"), the Discussion, a conclusion, a summary of the paper ("Author summary",
"Highlights", an Abstract in another language), the statements, the reference list and
a "Limitations" or an "Interpretation" of its own, the Methods and the Results as G8 reads them among
them (Basile, 2026-11-11: a "Participants" or an appendix was not searched, and its numbers
were said not found; round 1 of #641 left out the summaries, the material of the
Introduction, the back matter and the notes, which a wider search took for reports), every
table of every file, and the whole of a file whose document has no Abstract, a supplement.
A note is never searched, nor the title page above the Abstract's heading. The names of the
Introduction's material and of a summary are closed lists
(`text.section_names.INTRODUCTION_MATERIAL`, `PAPER_SUMMARIES`), read by the audit's
Abstract against Results alone: G7 and G8 do not read "Related work" as the Introduction. Each number of the Abstract the classifier leaves unexplained
is looked for in what the paper reports: found as printed, found as a rounding of a number
printed to more places ("53%" for "53.3%", the author, 2026-10-28), or not found. A number
a space was left out of is read, as no other number with letters in it is: one typed
against a word, "+0.41points", against a signed number, "to+0.77", and an atom closed up
by round brackets, colons or semicolons whose every piece is a number, a range, a level
named "95%CI", one of those shapes or a label of letters alone: each piece's number is
kept and a label skipped, "CI):+0.05", "students(66%", "45%(95%CI:40-50%)" giving 45%,
95%, 40 and 50; a piece of any other shape, a label with a digit in it, "CD4:350", leaves
the atom read whole (round 2 of #613) (the
author's Abstract, 2026-11-10, whose numbers were all reported not found for want of a
space). An ordinal with its own suffix against a word a rank takes, "2ndyear",
"21stcentury", "11thgrade", is not looked for; any other word after a suffix's letters is a
word, so "312students" is read (round 1 of #613, where any word opening with "st", "nd",
"rd" or "th" passed its number unread). The section
says how many of each, lists the roundings and the numbers not found, and ends with what a
match is worth against what the paper reports, the roundings counted in
(`measure_discrimination`). A conflict is an exact pairing only: an interval of the Abstract
(`reported_intervals`) of the same estimate, its abbreviation and its words read as one, and
the same level, as one interval where the paper reports, two of their three numbers agreeing
and the third not; or a test (`reported_tests`) of the same kind, degrees of freedom and
statistic as one test there, whose P cannot be the same. Two printed numbers agree where one
value could be printed as both, each to its own places: 1.5 and 1.52 do, 1.90 and 1.89 do
not, and P = 0.03 and P = 0.032 do. Where no file has an Abstract heading, or none a Results
heading outside it, nothing is compared, and the section asks the author. `--strict` counts a conflict,
`abstract-conflict`, and not a number not found (the author, 2026-10-28).

**Questions for the author (2026-11-16, decision 27).** Where no exact rule can decide, a
finding becomes a question: Basile's "rules to discuss with the author, like no abstract
found, are you sure that it's normal?", for a checker that is "perfect or close to perfect".
A question is a finding of its own kind (`auditing.report.question`): at INFO, never counted,
marked `"question": true` in `--json` with a code of its own; it says what the audit saw, asks
one question, and names the answer that ends it. The answer is recorded where the question
names it: in `audit`, by the change to the paper or the flag. The reports show the questions
apart, under "Questions for the author" before what each check found, and the notes on the
answers under "On the answers given" (`report._notes`): the text, the PDF's view and the
first paragraph's comment of a `--commented` or `--tracked` copy, each naming the answer's
flag, or, made by the web page, the page's box or tick (`reader.for_a_reader`, `page`; round
1 of #697: the page's words were in the command line's copies, which have no box);
`--report-draft`, for a referee, leaves the questions out and names no one who answered. A
question asks only what is true of the paper read: of a PDF, which cannot be given a heading,
it asks for one in the document the PDF was made from. The first two are the Abstract against Results': no
heading names the Abstract (`question-no-abstract`, answered by a heading "Abstract" or by
`--no-abstract`), and none is read as the Results (`question-no-results`, answered by
`--results TITLE` or `--no-results`). `--results` makes a heading whose whole title is TITLE,
as `section_names` compares a whole name (`abstract.given_title`), a Results heading to this
section alone (`abstract.placed`, `named`): searched whatever its name where it stands where
the section searches, and read by no other check. An answer the paper's headings contradict
is said and the headings win; a TITLE no heading has, or whose heading stands where nothing
is searched, is said by its name, and so is one whose heading is itself a section searched
for nothing otherwise, a Discussion, which is read as given. `check` compares no Abstract with the Results and asks none
of these; a question there would be answered by a setting in paper.yaml, as
`code_names_kept` is.

Part B asks two questions of single numbers once the Abstract is compared, each at the
number, and neither is `abstract-not-found` nor counted in `abstract_not_found`. A number
not found where the paper reports that the Introduction or its material, the Discussion, a
"Limitations" or a conclusion gives, as the comparison matches one, is asked about
(`question-number-only-in`): `placed` gives each such line an `Aside` holding the headings
over it that report nothing, and the question names each section by its heading and first
line and the `--results` that would read it, or asks for the number in the Methods or the
Results. The title page, the statements, the notes, the keywords, a summary of the paper and
the reference list count for nothing, as before. A number of a structured Abstract's
Background, under a heading or a run-in label of `BACKGROUND_PARTS` to the next run-in label
of any wording (`label_ends`), is looked for in the Introduction and its material too, as
printed and then as a rounding; found nowhere, it is asked about as the literature's
(`question-background-unsourced`), which the paper's change answers. A referee's draft says
each of the two among its findings, in words that name no flag and say the author is asked
(`Item.refereed`, round 1 of #700). The summary says the questions open, "2 questions", for
a check that has nothing else to say, where it said "clear" or "not run" (`summary.ASKED`;
Basile, 2026-11-17, "Show the questions"). Of the 24 numbers the corpus run on 0223ca005 did
not find, six became the first question, two the second, and tex-stat-ap-B2's two Background
figures, which its Introduction gives with the WHO's name, are found.

Another is G14's, in both readers (decision 30): the short forms used and never defined,
one question for the paper at the first one's first use, answered by `--known` in the audit
(on the page, "Words to leave alone") and by `language: known_abbreviations`, quoted, in a
project's paper.yaml. It is `check`'s first question, `findings.Question`, the smallest kind
that matches the audit's: INFO, never a failure or a warning, `"question": true` in
`--json`, shown apart under "Questions for the author" in the text. In the audit it stands
under the questions with its place, "paper.md, line 7: ...", and is no kind of finding on
the words (`summary.kinds_of`); `--details` still lists each form's first use under the
words. The summary says it open, "1 question", for the words where nothing else is found,
on the text's line, the PDF's tile and the page, as part B's do (`summary.ASKED`, "Show the
questions"). The referee's draft keeps it under Language and notation, where the warnings
stood, and counts it as one thing G14 reported, as it lists part B's among its findings: the
forms are a referee's to read, though the answer is the author's.

Two more are the arithmetic's, in both readers where both read the number (decision 31,
"Both"). A paper that says once, anywhere outside its reference list, that its P values are
adjusted for multiple comparisons (`stats/adjusted.py`: a closed list of names and phrases,
read as exact words, "adjusted for age and sex" none) has a P larger than the whole range its
statistic gives asked about: an adjustment only makes a P larger, so that is what one gives.
A method's surname counts only beside a word of a method in its clause and never as a
citation ("Holm et al.", "(Dunnett, 1955)"), and a word of negation anywhere in their clause
undoes them, a comma ending no such clause (rounds 1 and 2 of #703). The audit asks `question-p-adjusted`; `check`'s G8 asks with `findings.Question`, keeping the
code `p-inconsistent` or `p-decision-error` as G14 keeps `abbreviation-undefined`, so that
`next` routes it with G8's (the `questions` rule) and its hint says the answer: "adjusted"
beside the test, which `stats/reported.QUIET` already reads. A smaller P is wrong under any
adjustment and stays a finding. An interval's P (`p-against-interval`) stays a finding too:
an adjustment may widen the interval as well as raise the P, or touch only one, and no exact
rule says which way the two would then disagree. In the same way, a paper that says once that
its tests are one-sided (`stats/one_sided.py`) has a P that is half the two-sided one, or 1
less that half, asked about (`question-p-one-sided`; Basile, 2026-12-02, "Ask the author",
over saying nothing of it): the statement may be about another test, a power calculation's
alpha or one comparison, and a wrong P may be half of the right one by chance. The rule is
exact where decision 31's is a direction: both ranges are read over the printed digits, of a P
given with "=" and to two decimals, since "p < .05" and "p = .2" stand for too much to be
half of anything. An F or a chi-squared on one degree of freedom is the square of a t or a z
and has no direction, so only its half is read; on more it has no one-sided P. Over 1,937
papers of one journal in a public set (scienceverse's, Psychological Science, 2026-12-02), main
finds 1,018 tests whose P does not fit: 112 of them, in 22 papers, are asked about, and 13 are no
longer judged, each a test its sentence calls an equivalence test or one-tailed. A sentence that
reports a statistic, or a P given with "=", of its own states nothing of the paper: "by a
one-tailed test, t(20) = 2.00" and "r(48) = .30, one-tailed p = .02" speak of that test, and to
call one test so says the rest are not; nor does one that says "two-sided" or "two-tailed" in
the same clause (round 1 of #930). A threshold given with any sign but "=", "significance
was set at P < .05 (one-tailed)", is the paper's, and states it (round 2); one given with
"=" states nothing, and one test's own P given as a bound states it too (Known gaps). A P
an adjustment may explain
is asked about as that first. A table whose
caption, cells or note says
its shares are weighted has a share off its column's n asked about in the audit
(`question-share-weighted`, `auditing/adjusted.py`); only that table's, where a header says
it only that column's, and where a row's label says it only that row's. A note opens with a
note's mark and is no caption, and a legend, read whatever the case of "table", captions
the table its number names (Basile, 2026-11-18, after the scoped check of round 2 of #703,
where a guess at where a file's legends stood gave one table the next one's legend): "Table
N" captions the Nth table read, standing before it or after it with no other table and no
other legend between (round 3 of #703), where the file's legends number its tables 1 to the
count read, in one form, each once. Where they do not, a legend directly above a table,
the last paragraph before it with no table between, captions that table, and only that
table: one with a paragraph between it and its table captions nothing, and so does a legend
below a table unless it stands directly above the next table, which it then captions (Known
gaps) (Basile, 2026-11-21, "Adjacent fallback", `adjacent_captions`). Where the
numbering holds, the fallback is never read. "Nationally representative" says a table's
shares are weighted as "weighted" does, in the same places and under the same rule against a
word before it in its clause (Basile, 2026-11-21, "Caption wording"); a sentence of the
Methods still lets off no table. Legends are read on the
masked text with every line break of the text kept (`audit._legend_mask`), so a comment of
several lines leaves them on their lines, and "(" after "Table N" opens a legend only as
"(continued". pandoc's own caption syntax, "Table: ...", is its
table's, as pandoc gives it; where a numbered legend captions the same table, both are its
caption, each being exact by its own rule, so that a word of weighting in either lets the
table off. `check` holds no n
(%) of a project's tables to a denominator (`gates/custodian.py` reads the margins only for
the counts a total gives away), so the weighting has nothing to let off there. Both audit
questions stand at the number, under "Questions for the author" with their place, are
counted in `--json` as `asked_p_adjusted`, `asked_p_one_sided` and `asked_share_weighted`,
and make the
Arithmetic's tile say "N QUESTIONS" where it has nothing else to say. In the corpus run on
0223ca005 seven P values became questions, six of docx-sport-A3 ("Bonferroni corrections
were applied where necessary") and one of docx-psych-A3 (the false discovery rate), the
latter in `check` too; no share did, since docx-psych-B2's weighted supplementary tables
were captioned by legends that do not number them ("Table S1a", "Table S1b", ...), and their
words were none of the list. The two decisions of 2026-11-21 were made for those 31 shares,
each judged false on the corpus.

## The references with no DOI or PMID, sorted, and looked up by their title (2026-11-12)

On the author's paper seven entries gave neither a DOI nor a PMID, and the audit listed all
seven as "not looked up". Some were plainly articles or a book, others web pages and a
decree. His decision of 2026-11-12, which replaces his choice of 2026-11-11 to make no title
search, is in three parts, and `auditing/by_title.py` holds them.

**A new shape is added only where the reading measure shows what it gains (Basile,
2026-12-07).** The shapes `sort` reads, and those of `auditing/abnt.py`, `closing_year.py`,
`volume_colon.py` and `volume_year.py`, grow one measured step at a time. A pull request
that adds a shape to these modules, or a new reading of a title, runs the reading measure
([corpus.md](../corpus.md), "What is read of a PDF") at its head and scores it against the
run of `main`, and its body carries the figures: the titles read right or the entries told
apart are more than on `main`, and the titles read wrong are no more. Where neither rises,
the shape is not added, and an entry in that style keeps its note, `reference-not-sorted`
or `title-not-searchable`, and is not looked up by its title. A pull request that mends a
shape already read, where it is read wrong, needs no such figures. Eleven pull requests
added a shape or a reading between 2026-11-13 and 2026-12-03, and the entry of Known gaps
on sorting by shape came to 35 points. On the 200 open papers of the measure the titles
read right went from 72% to 82% in that time, while the entries told apart stayed at 63%,
none of them in a list by author and year with no number: an entry not told apart reaches
no shape rule, so that is where the next gain is.

**Each entry is sorted by its shape** (`sort`), the first rule that holds: a conference paper
(below), a chapter ("In:" after its title, or "In" and its editors), a journal article (a year then a volume, a volume
and its issue before its pages, a volume and pages after a comma, "vol.", "in press"), a
legal or official text (a law's opening word, "Arrêté", "Décret", "Loi", "Directive",
"Regulation" and a few more, not followed by initials as a person called Ley is, nor by a
hyphen as Ley-Cooper; or an official journal or register of law named, "JORF", "Official
Journal of the European Union", "Federal Register", Légifrance), a web page by its own marks
(an access or citation date, "[Internet]", "Available from"), a book (a place and a publisher
before the year, an edition, an ISBN, a city of the United States with its state, a
publisher's name, editors), an article or a conference paper by initials and a year alone, a
web page by its address alone, and otherwise not sorted. An
article comes before a web page, so that one that also gives its address is an article; a
page's own marks come before a book's, so that "[Internet]. Geneva: Example Agency; 2020" is a
page. A publication or a register of law, "Official Journal of the European Union", "Federal
Register", "Journal officiel", Légifrance, makes a legal text wherever it is named, a book's
marks after it or not. A law's and a page's other marks are read first outside the title the
entry is read to give; then a title that is a law's name, one that ends with it ("Data
Protection Act 2018", "Patient Protection and Affordable Care Act of 2010", "Public Law
111-148"), is a legal text; and only then come a book's marks, and a law's or a page's marks
inside the title. So "How patients accessed care. London: Example Press; 2019." and "The Data
Protection Act 2018 explained. London: ..." are books (round 1 of #650), and "United
Kingdom. Data Protection Act 2018. London: The Stationery Office; 2018." and "Commission
notice. Official Journal of the European Union. Luxembourg: Publications Office; 2020." are
legal texts (round 2). A web page and a legal
text are listed as "no DOI expected", with the mark that sorted them; an entry not sorted is
to be checked by hand.

**A conference paper** (Basile, 2026-11-30; issue #890, reported by LUgABeEEE, whose paper
had 23 conference papers of 29 references, none looked up) is known by what stands right
after the one title the entry is read to give, and by nothing in the title: "In" and
proceedings of a meeting or of its initials ("In Proceedings of the 5th Workshop on ...",
"In Proc. SIGIR", "In Advances in Neural Information Processing Systems"); "In" and a
meeting's name, capitalised words with a year, a number, "Annual" or "International" among
them, to its word (Conference, Symposium, Workshop, Congress, Meeting), which ends the name
or is followed by "on", "of", "for" or "in", or has the meeting's initials in brackets after
it; and "[Conference paper]". The grammar is closed (Basile, 2026-11-30, "Rewrite it
strict"): three review rounds of #899 found books, chapters, court proceedings and journals
that a wider one, with words refused, took for conference papers. "Proceedings of" needs a
meeting's word, or initials with a year, pages, "volume" or the entry's end after them, and
by initials alone an entry that its volume makes an article stays one; and a legal text is
one whatever else it says (round 5); and with no "In" it is not read, since a title and a
subtitle open with it too (the same day, "Drop that shape"). It comes before all but a legal
text, so that its publisher, its volume or its address makes it no book, article or web
page: one that gave its address alone was "no DOI expected". Initials and a year alone after
the title, "SIGIR 2009, 758-759.", with an address only where pages stand too, come after a
book's marks and are said "an article or a conference paper", since "BMJ 2019." has the same
shape. Both are held to the title, the first author and the year as an article is; one
Crossref does not have is asked of OpenAlex (Basile, 2026-11-30), the searched words of its
title alone, where its free daily allowance, read from its answers, lets it, and held to the
same title, first author and year. A work with a DOI is taken as one of Crossref's is, and
those with none are then left out of the count; one work with no DOI is found, and its
retraction, where OpenAlex marks it, is said from the same answer. One neither has is said
as an article not found is, with the words that they do not hold every conference's
proceedings, a note and never a warning; where OpenAlex did not answer or was not asked,
that is said and not kept. OpenAlex's host is already in the page's Content-Security-Policy.
On the corpus's 146 papers, 731 entries were of a type not read and about 24 of them
conference papers; 14 are now read, and 5 more that were sorted as a chapter, a book or an
article are said as what they are.

**An article that ends with its volume, its pages and its year in brackets** (Basile,
2026-11-30, "All three styles"), "Proc. Natl Acad. Sci. USA 104, 3089–3094 (2007).", is one where
nothing else sorts it and the entry opens with people, each read to the last by a closed grammar
of three styles (`auditing/closing_year.py`): Nature's, "Evans, E. & Ritchie, K. Title.", with "et
al." too; the Lecture Notes', "Ali, A., Rui, Y.: Title."; and Science's, "J. Kelly, K. Adeli, Title."
A title and a journal stand apart after them, with a word in small letters in the title, after its
last comma too, where a journal's abbreviation would stand ("masses, Phys. Rev. Lett."); and in
Science's style, where a comma alone ends the authors and a group or a name in full may follow it,
with no comma in the title but after a colon, and before a journal of one word or with no word in
small letters, or a title that ends in "?" (rounds 1 and 2 of #920). The year is the one at the end, not a page "1541–1555"
before it. A law, a body's report, a group among the people, a chapter "In" a book after a stop, a
book's part, a newspaper's date and a range of years are none. On the tuning corpus 104 of 717
entries of a type not read had this end, in six papers; 103 are now articles (the paper cuts the
other's title short), where 5 had their title, first author and year read. **A last author after a
stop is read with the others, in every kind** (the same day): "& Ritchie, K." and "et al." were read as the title of 32 entries
already sorted, articles, chapters and books, and "& Springer, T. A." made an article a book. Two
entries sorted as chapters and one not sorted are conference papers now that their title is read.

**An article that ends with its volume, a colon and its pages** (Basile, 2026-12-01), "Am J Physiol
284: F1006–1013.", its year before them, is one where nothing else sorts it, by one of three shapes
(`auditing/volume_colon.py`): the year in brackets after the authors, "Wang S, Hirschberg R (2003)
Title.", with APA's names too; a colon after the authors and the year before the volume, BMC's
"Story M, French S: Title. Future Child 2006, 16:109–142."; and a year with no brackets, read as
before, "Barbui C. 2016. Title. BMC Medicine 14:63". In the first two every author is read as a
person by their family name and initials, up to three with no stops, and no body ("Diabetes UK") or
title ("Vitamin D") with the shape of one. The title is held to a word in small letters as above.
One full stop stands between it and a journal printed with no stop, comma or semicolon, after a main
title that ends in "?" or "!" or not, and it follows a word that opens with a small letter or a
digit, or a name ("in Canada. Health Place"): so neither an initial's stop ("E. coli"), an
abbreviation's ("sp. PCC 6803, DNA Res") nor a journal's own ("cells, Acta orthop. Scand.") is taken
for the title's, which a list of abbreviations did not keep out (reviews of #923); the word before
the volume is no book's part, law, standard, month, book of scripture nor what stands before a
ratio; the journal names no handbook or meeting and is not "In" a book; and neither the volume nor
one page alone is a year, 1500 to 2099. A title after a colon was its journal's text till then,
"Health Rep 2011, 22(1):15–23", and is read for an article already sorted by its issue too. On the
tuning corpus (issue #890's capture) 148 entries not sorted held a volume, a colon and pages, in 17
papers; 71, in nine, are articles now, where 59 had their title, first author and year read, and 27
already articles in one paper have a title where they had a journal. About 30 whose PDF lost its
spaces are left unread, since they would be said to be found nowhere (his answer).

**A year right by a volume and its pages** (Basile, 2026-12-02). The measure of what is read of a
PDF (docs/corpus.md) put entries not sorted first among what `audit` reads wrong: 1210 in the 200
open papers. Two shapes, whose title was read right already, are articles now, by loose marks,
since a year right before a volume and pages is as telling as "2016;8" is: the year in brackets
before a volume, a colon and pages, "Front Oncol (2021) 11:644895", with a supplement between or
not, as Frontiers prints it; and a year, a volume and pages that hold letters or an article's long
number, "BMJ 2017, 357, j1794", as MDPI prints it, where only "e" and six digits were read. Nothing
but a full stop that opens no decimal, or the entry's end, follows the pages, so that "(2019) 2:1
mixtures", "in 2019, 12, R14 and others" and "(2019) 11:30.5 hours" give none. The two are
read after a law's, a book's and a page's marks, which stand, where "2016;8" is read before them
(round 1 of #938); and a year that follows a meeting's initials is no volume's, "In Proceedings of
ACL 2019, 12, R14." (round 2). Of the 1210, 418 and 51 are articles by the two, in 16 and 18
papers, counted again after both.

**A DOI's link is no web address** (Basile, 2026-12-02). "https://doi.org/10.1000/a" is the
work's identifier, and says no more of its kind than "doi: 10.1000/a" does; an entry that gave one
and no article's mark was a web page, "no DOI expected", and never looked up by its title: 229 in
the 200 open papers of the reading measure, in 13. The link is left out before the entry is sorted
(`by_title._without_doi_links`), with the comma before it, and one space stands where it stood
inside the entry, so that a closed form reads the pages before it as the entry's end, or as what
its year in brackets follows, "31, 3210–3212, https://doi.org/10.1000/a (2015)." An entry is then
sorted by its other marks, and "not sorted" where it has none, which is said once a paper and to
check by hand: of the 229, 183 are not sorted, 44 are articles by the year in brackets after
the link, one is a book, and one, which gives another address too, is a web page still. An
article's early marks (`_ARTICLE`), which are read before a book's,
are read with the link in its place, as before: "Springer US, Boston, MA, 2005, pp. 55-80,
https://doi.org/10.1000/a." is a book by its place still, and its year and pages are no volume
and pages because the link is out (Basile, 2026-12-03, round 3 of #940). `audit` sorts only an
entry in which it read no DOI, so this reaches a link
it could not read, cut at a line's end or with spaces inside, and what such a link leaves behind
keeps a closed form from reading the entry (Known gaps).

**Cureus's and Elsevier's styles** (Basile, 2026-12-02). Two more styles were not sorted, and the
title read of each was a word of its journal, so each has a closed reader, and is an article only
where that reads it: a wrong title looked up is worse than an entry left unsorted. Cureus prints
BMC's style with a stop after the journal and, often, a DOI after the pages, "Bennell KL, Hunter
DJ: Title. Curr Rheumatol Rep. 2017, 19:24. 10.1007/a"; without that stop, the DOI, which a
line's end may have cut once, and a space a PDF leaves before the title's stop, it is read as
BMC's is (`volume_colon.as_before_a_stop`). Elsevier's numbered style gives the names' initials
first and commas where others have stops, "D. Stanley, L.J. Mason, et al., Title, Nat. Med. 22
(2016) 1277–1284.", a DOI's link after it or not (`auditing/volume_year.py`). Basile chose three
things in it. The journal is the words after the title's last comma, or after a "?", each opening
with a capital; where the words before that comma are such words too, the title may end before
them, "in a wild-caught frog, Chad, Emerg. Infect. Dis." or "..., Plant, Cell & Environment", and
both titles are kept, a work being taken by either, unless they hold an abbreviation's stop,
"Biochim. Biophys. Acta, Mol. Cell Res.", which is refused. A comma alone ends the people, so what
follows may be a group or a name in full: an entry is refused where the title's first part, up to a
comma before its colon, has no word in small letters, and not, as in Science's style, wherever the
title holds a comma, which 19 real titles of 177 do. And the end alone, "22 (2016) 1277–1284",
sorts nothing, though the year stands right by the volume: the entries the reader refuses would
be looked up by their journal's abbreviation. In the 200 open papers of the reading measure, 47
of 57 entries in Cureus's style, in 4 papers, and 159 of 177 in Elsevier's, in 3, are articles
now, each with its title, and the entries not sorted go from 891 to 692.

**An article in the Brazilian standard's style** (ABNT; Basile, 2026-12-01), "ALAHI, M. E. E. et al.
Title. Sensors, v. 23, n. 11, p. 5206, 2023.", is one where nothing else but a bare address sorts
it, by a closed grammar (`auditing/abnt.py`) of its end, a volume, an issue's number or pages or both
("Pages or number"), a month, its year and an ISSN, and of the people it opens with: family names in
capitals, accented letters that a program left small too ("JOãO"), with initials or with given names
in full ("SILVA, João Carlos da", "Full given names too"), a semicolon between them. One full stop
ends the title, after a word that no short abbreviation is, and a journal holds a stop only where it
ends with one, "Rev. Bras. Bot.", and holds no word of three small letters or more nor an
article, "Rev. Inst. de Med. Trop.": so a title that holds one ("E. coli", a second sentence) is
left unread, but cut at it before a journal with stops where what follows it holds no word of three
small letters or more ("Review of IoT"), and one that parts nothing, "vs.", "St.", leaves it read
whole. A body, with or without a place or a unit by a word that is
listed ("OECD, Paris.", "USP, Escola Politécnica."), a law, an official journal, a place and a
publisher, an edition, a meeting, a thesis and a report are none. The year is the one at the end, not
a page "1719–1743" before it. On the tuning corpus (issue #890's capture) 67 entries not sorted gave a
volume so, all in `docx-socio-2`; 65 are articles now, where 47 had their title, first author and
year read. **A family name of two to four letters in capitals is one, in every kind** ("Every kind of
entry"), before a comma and dotted initials, "TANG, B.": it was read as initials, so that the entry
could match nothing. By this rule only a first author that was not read changes; in ABNT's form a
name is read whole, "SILVA LUZ, M.", whatever else sorts the entry.

**An article that ends with its volume, a comma and a first and a last page** (Basile, 2026-12-01),
"Klahr, D., & Nigam, M. (2004). The equivalence of learning paths. Psychological Science 15,
661–667.", is one where nothing else sorts it, by the first of the three shapes above with a comma
for the colon (`volume_colon.end`'s `comma`): the year in brackets after the authors, every one read
as a person, where one list may print them in both ways, "Benjamini, Y., & Hochberg Y.". Both pages
are given ("First and last page"); the volume is no year and the two pages no two years, "World War
2, 1939–1945" or "1939–45"; the word before the volume names no report, paper, war, age,
grade, class or the like, and the journal, what follows the last full stop, "?" or "!", is no
working paper,
report or report series nor a special issue (round 1 of #942). The title is held as above, or is one
in capitals, five words or more with a small one among them and no journal's word, "Effects of
Direct Instruction and Discovery Learning", before a journal that is no part alone, "Series B",
after which what stands before the stop is the journal's name. On the tuning corpus (issue #890's
capture) 7 entries not sorted had this end, in `docx-educ-A3` and `docx-educ-2`; 6 are articles
now, all with their title, first author and year read. The seventh, "CBE—Life Sci. Educ. 13,
54–64", has a journal with stops after a title with none, which the rule of #923 kept out.

**A journal abbreviated with stops, and a DOI typed after the pages** (Basile, 2026-12-08, "Both
readings"). Once a PDF's list by author and year was told into entries, 1,301 of its entries in
the 200 PDFs of the reading measure were sorted as no work with a title, most of them as
Frontiers prints one: "Aragaw, G., and Terefe, H. (2021). Spatial distribution of factors. Int.
J. Pest Manage. 67, 20–31. doi: 10.1080/09670874.2019.1668075". Two things kept the two forms
above from reading it, and each is now left out before they do (`auditing/journal_stops.py`).
A DOI typed after the pages, "doi: 10.1080/a" or "DOI 10.1080/a", cut in two by a line's end or
not, says no more of the kind of work than its link does: it is left out where it ends the
entry, and nowhere else. A journal's stops are left out where the journal is what stands between
the first stop that may end a title and the volume, is a journal's words by their shape
(`volume_year.names_a_journal`), and holds a stop: "Int. J. Pest Manage.", "Sci. Rep.", and a
journal of one word with a stop after it, "Gastroenterol.". The two forms then hold the rest as
they did: one stop between the title and the journal, the authors, and what is no journal. So
a title that holds a stop that ends a part is still not read ("Growth of E. coli in the gut", a
second sentence), nor one that goes on after a short form's stop, "Salmonella enterica ser.
Typhimurium. Appl. Environ. Microbiol.", by a closed list of such forms ("ser.", "sp.", "var.",
"cv." and the like), nor a part of a series alone, "Part B.". The title is read by what read it
before. On the reading measure, against the run before it: titles read right go from 5,604 to
6,403 of 7,813 (72% to 82%), titles read wrong stay at 269, first authors read right at 99%,
and nothing else moves. Three entries pinned as not sorted until then, "Biophys. J. 12:3-9",
"J. Records 23:345-350" and "Gastroenterol. 12:3-9", are articles.

**An article, a book, a chapter or a conference paper is looked up in Crossref by its title**, with `--lookup`
only, through the search `lookup` already makes for a reference with no identifier
(`lookup/unidentified.crossref`, `query.bibliographic` with the title, the first author's
family name and the year, filtered to the year with one either side, paced in Crossref's list
pool). What it is looked up by is read from the entry (`cited`): its authors end at the first
full stop not inside a run of initials ("Ross K. L."), or after "(2019)." where everything
before it is names, or, where the entry opens with initials as a BibTeX style prints it, at
the first stop after a word that is none; the title is the part after them, or the quoted
part; the year the one in brackets, or the first after the title, its address and an access
date left out. A title whose searched words are fewer than three is not looked up, as
`lookup` does not look one up (`gates/searched.unsearchable`).

**A work is taken only when it is a near-exact match** (`near_exact`): its title, or its
title and subtitle joined, the entry's once case, punctuation, accents and tags are folded
(`fold`; "Børte" is "borte"), the entry's title read as its first part after the authors or as
that part and the next one or two, so that a title that holds a full stop is still compared
whole, and the flag a registry puts before a retracted or withdrawn work's title,
"RETRACTED:" or Springer's "RETRACTED ARTICLE:", taken off as `gates/searched` takes it off
(it took off the second too from round 2 of #650); the family name of the first person
the work lists the first author's the entry is read to give, folded the same way, so that an
entry with its given names first, "K. L. Ross.", is matched by "Ross" (round 1 of #650: it
had been held to the entry's opening words, and never matched); and, where the entry gives a
year, one of the work's years that year. A word of the entry's title cut at a line's end, a
letter, a hyphen, a space and a small letter, "nephropa- thy", is compared as the two parts and as
the word joined, each such place on its own, in text from every format, since nothing in the text
tells a cut from a compound ("Three- dimensional") or a hyphen hung ("first- and second-trimester")
and a Word paper holds one too, pasted (Basile, 2026-12-01; `_with_words_joined`). Crossref is asked by the words of both readings, and its answers kept by those they share with either (Basile, 2026-12-15, `_joined_title`). In the tuning
papers 42 of 1,605 titles looked up held such a place, 25 a word cut: Crossref's work was taken for
none of the 25, and is for 22. The three others are an author's suffix, "Alley WR Jr", a name
registered with its degrees, and a superscript registered without its brackets. The title sent to
Crossref is as printed: joined, it found the same 22. The note on a DOI's title below reads the same
comparison, which can only clear an entry. Crossref's score is not read. A notice, a peer review
or a part of a work is never the work (`gates/searched._a_work`). Two works that match, with two DOIs, are neither taken. A
work taken is said as "found by its title: DOI …", and its DOI is then asked of the
registries as an entry's own DOI is (`by_title.look_up_all`), so a retraction, a withdrawal or
an expression of concern is said of it like any other. Where none is taken the entry is "an
article with no DOI given, and none found by its title: check it by hand"; where Crossref did
not answer, that is said, and the answer is not kept.

`--lookup --dry-run` says what each would ask, the title, the first author and the year, and
sends nothing; `--lookup-cache` keeps a search's answer under a name made from what was
searched for, and reads it from there the next time. Without `--lookup` the entries are still
sorted and listed, each article and book with "looked up in Crossref by its title only when
the references are looked up (--lookup)", and nothing is asked. Crossref's search is at the
host the page's Content-Security-Policy already names, `api.crossref.org`, so the page needed
no change. The summary's line counts the works found by their title among those looked up,
the entries with no DOI expected and those to check by hand, by why each is (`by_title.reason`:
none found by its title, more than one found, Crossref not answering, a title too short to
look up or not read, a type of work not read). Each entry to check by hand is a note of its
own, with a code for its reason, but the entries not sorted, which are one note for each paper (decision
16, 2026-11-14: 1,405 such notes on 22 of 52 real preprints, 598 on one, most of them from a
list that runs on into tables): "3 entries not looked up: the type of work could not be read
from the entry (...): entries 1, 3 and 4 of the list; check them by hand", at the first entry's
place, each reason said once with its entries (it said "not sorted" until issue #890, which
read as a list in the wrong order; its code, `reference-not-sorted`, stays, as the findings'
keys hold it), and each entry with its note and its line under it in `--json`
(`entries`), as the short forms left undefined and the names from the code are one finding
(`auditing.unsorted`, reusing `undefined.gathered`). The References line still counts the
entries, and the section still lists each one. A note on an entry not sorted
puts the References tile at "to look at", and so does any other, with `--lookup` and
without it; the report draft says how many titles were looked up in Crossref, and, where no
entry gives a DOI or a PMID and no title was found, says that too. The rules read text, so they are held over generated
entries of every kind in every example (`tests/generated.py::unidentified_entries`, the
reading "reference sorting"); the one note for each paper over two papers audited together,
one with an entry not sorted and one with several, one list numbered and one not
(`tests/generated.py::unsorted_references`, the reading "audit references not sorted").

## A name with a digit in it is listed apart, by its exact shape

`audit --against` reported "GPT-4", "LLaMA-2" and "top-50" as numbers in no output, so
`--strict` could pass no paper that names one (#887). The rule the issue proposed, a letter
first is a name, hides values: on 146 real papers 8,205 of the 71,724 unexplained numbers
start with a letter, 1,853 of them hold an "=", and one PDF's "≤8" is printed "B8". So a name
is one of four shapes, whose every token on those papers was read and none was a value, 876
tokens in 62 papers (`auditing/names.py`), or a token `--known` gives exactly. A token given
must start with a letter and hold no "=", or be one over a variable, "1/G" (an outside
tester's paper, issue #890; Basile, 2026-12-02), which holds no result: "412/N" is a count
and "1/day" a rate. Left out, for the values, labels or citation marks found in them: one capital and a digit, a capitalised
word and digits ("Smith1"), small letters ("i-1", "post-2018"), a decimal, anything with "=".
A shape's letters may not be, or end in, a statistic's, a measure's, a month's or a common
word's (`LABELS`), so that "BMI-27" or "meanAge65", a space lost, stays a number.

A name is still compared, and one not found is listed apart and not counted, as a number on
a line read as a reference entry is: nothing is hidden. It is the audit's alone (the author,
2026-11-30): in `check` a name passed is a number nobody binds, and `terms:` in paper.yaml
names one there. The Abstract against Results reads its numbers as before.
