# A name from the code is no word of the prose

"hr_adj_main was 1.42" and "patients with ckd_flag" are sentences written from the
script's side. The name is the analysis's, and the reader has never seen the analysis. A
paper written beside its code picks these up when a sentence is drafted from a results file
or a model's output. G14's fifth reading (`gates/code_names.py`) reports three kinds of word
as `code-name-in-prose` (Basile, D12.1, 2026-11-06):

| Kind | Example | The finding says |
|---|---|---|
| a key the analysis emitted, bare or with its binding's namespace | `ror.point`, `results.ror.point` | that it is a key of the results, and how to bind its value |
| a variable of the data dictionary | `age_group` | the label the dictionary gives it, to write instead |
| any word with underscores between its parts | `hr_adj_main`, `C_max` | to say what it is, and how a subscript is typed |

**A key or a variable counts where it is shaped as code is** (D12.4, 2026-11-07): with an
underscore or a dot in it, or in camelCase from two small letters, `ckdFlag`. The example's
dictionary names a variable `sex`, and a clinical one may name one `BMI` or `eGFR`: those
are the prose's words too. The camelCase rule wants a small letter after the first capital,
so that `lncRNA`, `circRNA` and `mtDNA` are not read as names.

**A code span is printed too** (D12.3). A key or a variable in one, `` `hr_adj_main` ``, is
read as it is in a sentence: the journal prints the backticks' contents in another font, and
the reader still does not know the name. Any other word with underscores in a code span is
not read: it is usually a function's or a package's name, put there on purpose.

**What is not prose is not read.** The reading takes the two views G14 already makes of a
file, the sentences and headings with everything else NUL, and, new here, the code spans
with everything else NUL, so bindings, citation keys, URLs, link targets, listings,
comments, maths, LaTeX's commands, the front matter, captions and the reference list are
gone before it looks; the code view hides what the prose view hides, so a key in code in a
caption or a reference is not read either (round 1). On top of that it sets aside a word in a
path or an address (its run of characters holds a slash, an `@` or a backslash between
folders), a file's name (a dotted word whose last part reads as an extension,
`ckd_flag.csv`), and in Markdown what pandoc does not print into the document: a fenced
div's line, an HTML tag, an attribute with an `=`, a TeX command, a reference link's
definition, and the label of a reference link the file defines (one nothing defines is
printed as typed). Each of these was checked against what `pandoc -t plain` prints. An underscore escaped as Markdown escapes it, `hr\_adj`, or as LaTeX must,
`hr\_adj`, is the underscore it prints. A table's cells are not read either, and only its
cells: a Markdown table of the four kinds pandoc reads (`text.tables.table_lines`), and so a
Word table converted to one, and a LaTeX `tabular`, `tabular*`, `tabularx`, `tabulary` or
`longtable`. A name there labels a row or a column, the series' mnemonics of a data paper
(decision 13, 2026-11-13: tex-econ-em-A2's 98 findings were all in its tabulars). A table's
caption is prose and is read, pandoc's `Table:` line and a `longtable`'s `\caption`, and so
is a `\footnote` typed in a cell, which LaTeX prints at the foot of the page (round 1 of
#673). An RRID's accession,
`RRID:SCR_006571`, is an identifier, and G14 reads it nowhere (#663).

**Machine text a paper quotes is set aside in two exact shapes, and no other** (Basile,
2026-11-22, "Exact shapes only"; two papers' appendices quoting an LLM's prompt and a TOML
file). A name standing alone in angle brackets is a placeholder that a program fills, not a
name the reader has to know: `<PAPER_TEXT>` bare in Markdown, which pandoc reads as an HTML
tag and prints nothing of, `\<PAPER_TEXT\>` as pandoc writes it from a .docx, and
`<PAPER\_TEXT>` in LaTeX, on a line of its own or in a sentence. Nothing of a word may stand
against either bracket, an escaped one too (`n\<max_len\> m`), and no blank inside them, so
`n < max_len > m` is a comparison and is read. A line that is only `name = value` is a
configuration's line where the value is a quoted string (its quotes escaped as pandoc writes
them from a .docx, `\"secret key\"`, or not), a literal string, a number, `true` or `false`
or a list in brackets, and a line that is only a `[section]` header, bold as Word writes it
or not (`**\[app\]**`), its key starting with a letter so that a reference's `[1]` alone on
a line is none, stands above it with only such lines or blank ones between. The line is set
aside from the sentences only: a key or a variable in a code span inside its value is read
as in any code span (#768 round 1). A value whose quote does not close on its line,
one the Word conversion broke over paragraphs, runs on to the paragraph that ends with its
closing quote, and those paragraphs are that line's; the configuration goes on after it
(Basile, 2026-11-22, "Quote may close later"). The quotes must pair: a value that does not
close before the next `name = value` line, the next `[section]` line, a heading as the
reading finds headings (Markdown's ATX and setext, LaTeX's sectioning commands; a `# x` line
in a listing is none) or the end of the text, or a paragraph between with a quote in it that does not end it, is no
configuration line,
and the configuration ends where it opened. A `name = value` line with no such header above
it, or with a sentence between, is prose, and so is a value quoted over paragraphs there. A
boxed environment, a `tcolorbox`, is not set aside as such: what is in it is read as before.

**The audit says them in one finding** (decision 13). `audit` makes G14's warnings on a
paper's names from the code one finding, as it makes the short forms left undefined one
(#640, `auditing.undefined`), by the same grouping (`auditing.code_names`): the names in
G14's order, at the first use of the first, with `--known` as its remedy, the summary, the
page and the referee's draft counting the names. `--json` keeps each name's warning under the
finding (`forms`), and `--details` lists them. `check` in a project still warns once for each
name.

**A warning while the paper is written, a failure at submission** (D12.2). Nothing about
such a word is a question of taste: the version a journal receives should have none. A word
that is right with its underscores, a taxon as GTDB writes it (`g__Bacteroides`), a strain,
or a variable a data paper documents on purpose, is listed under `language:
code_names_kept:` in `paper.yaml`, one word to an entry as printed, and is then not read
anywhere (D12.5). Each name is reported once, where it first stands, with how often it is
used, as G14's other readings report.

The example's prose names nothing from its code, so it has nothing to report.
