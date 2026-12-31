# Auditing a paper you already wrote

A paper that was not written with manuscript-guard usually has its numbers typed in by hand.
One command checks it against the files its analysis saved:

```bash
manuscript-guard audit manuscript.docx supplement1.docx \
    --against results/ analysis_output.csv \
    --figures figures/
```

With nothing to install, the [audit page](https://basilechretien.github.io/manuscript-guard/audit/)
audits the paper against those files in a web browser, where they are read and not uploaded.
It reads no figures.

## What it reads

It reads a .docx, a Markdown or text file, and a LaTeX paper. A `.tex` named is read with
the files it inputs, from its own folder, as `check` reads a project's `main.tex`: its
numbers where they print, at the `.tex` line they stand on, and its tables cell by cell. In
a folder, every `.tex` with `\documentclass` starts a paper, and is audited as one: so is an
old draft, a cover letter or a template written in LaTeX, so name the paper's own file to
audit it alone. A file no paper inputs is named under "Passed over" and not read, and so is
a file a class or a package inputs. So is a `.txt`, `.md` or `.markdown` file in the folder
of such a paper or in any folder under it, as an arXiv bundle's readme and the data under its
`anc/` are, where the folder you give holds that paper: name the file, or give a folder under
the paper's that holds it, to audit it. A pandoc template, a `.tex` that prints `$body$`
outside a comment, sets no such file aside itself, so the Markdown paper beside it is read
unless another LaTeX paper's folder holds it too; a standalone figure's `.tex` with
`\documentclass` does set aside the Markdown paper in its folder. A `thebibliography` is cut
as a reference list is. Where
the LaTeX reader refuses a construct in a file the paper reads, nothing of that file past it
is read by any check: the file is named under "Could not read", which `--strict` counts, and
the summary's line for the words says it was not read past that line. A `\makeatletter` in
the body, or a conditional, is skipped to its `\makeatother` or its `\fi` rather than stopping
the reading: no check reads the lines it skips, which are named there in the same way, and
the file is read on past them. A paper that declares
latin1, latin9, cp1252 or ansinew as its input encoding is read in it.

A PDF named is read through `pdftotext`, its running heads, page numbers and margin line
numbers left out, and each place in it is a page and a line; without `pdftotext` it is
refused, exit 2. Its tables are lines of text there, so their numbers are compared and read
as the text's but no table's arithmetic is checked, and a line is a heading only where it
holds a section's name alone; the singular "Result" only numbered, "3. Result", since a
table's column headed "Result" is often a line of its own there. A PDF with no such line
is said to be read as one text. Three lines are headings besides, each only where those
lines read nothing. Where no line names the Abstract, a line before the first heading that
opens on a run-in "Abstract:" and goes on with a word, a capital first, as MDPI's layout
sets it, not with a number or a bracket ("Abstract: 248 words"): the rest of the line is the
Abstract's first text, up to the next heading. And where the names cannot be placed alone, as a multi-study paper's
repeated Method and Results cannot, a line after the Abstract that opens on "Experiment
2:" or "Study II:", a colon after the number and a section's name after it: each study's
heading over the sections it repeats, so that each study's Results are compared with the
Abstract. And where no line names the reference list alone, the first line that opens on
its name and goes on, "References for the supplementary tables", eight words at most with
no stop or colon at its end, where an entry opens the line after it: the list's heading,
and the same line repeated at the next page's top is text of the list. A PDF in a folder is
not read: name it.

For the writing and language checks (G6 and G14) alone, a PDF's lines are rebuilt into
paragraphs from where poppler's `pdftotext` sets each word on its page: its columns read in
order, a paragraph followed across a column, a page or a table, each table and figure
legend read as a display, as in a Word paper, so that a legend that gives a short form the
text's meaning says nothing and one that gives it another is asked about, and a citation set
as a superscript read as one. A word a line cuts with a hyphen is joined on that line: a short
form keeps the hyphen, "RE-" then "AIM", and a word in lower case, "com-" then "prises", is
joined as Xpdf's `pdftotext` joins it, the hyphen dropped, unless the paper prints its two
words joined by a hyphen inside a line, "well-known", where the hyphen stays. A line set
turned on its side, as a figure's y-axis label is, is read word by word up or down the page
as a level line is read across it, and a short number in it is no superscript citation. Their
places are still a page and a line, counted down the page in reading order, left column
first. Where no
poppler's `pdftotext` reads a PDF here, Xpdf's giving no word's place, those checks read the
PDF's lines as before, and the report says so; a short form Xpdf joined across a line's end
without its hyphen, "GPSRT", is read as the paper prints it elsewhere, "GPS-RT".
The PDF's lines are read by the first `pdftotext` on `PATH` that reads a one-page PDF, else
by the one `MANUSCRIPT_GUARD_POPPLER` names, and each word's place is asked of the variable's
where it reads one, else of the first poppler that does, so that a program that does not run
here is passed over ([install](install.md)).

## Copies of the report, and of the Word file

`--pdf FILE.pdf` also writes the report as a PDF, every place and every section in it, as
`--details` prints them: its sections and each kind of finding on the words are bookmarks,
each check in its table a link to its section, each place with its message and its quote.
It is set in the four fonts every PDF reader has, so a character they lack is written as a
reader would type it ("≥" as ">=", "α" as "alpha"). FILE must not exist yet. The page saves
the same PDF beside the report.

`--commented FILE.docx` also writes a copy of the .docx named first with each finding as a
Word comment at its place, by "manuscript-guard audit": on the number or the words it is
about, on its paragraph where those stand in a field or a link, and, for a finding with no
place in the text, in a list in a comment on the first paragraph. Nothing of the document's
text changes, and FILE must not exist yet. The page offers the same copy beside the report.

`--tracked FILE.docx` writes one copy of the .docx in which each correction G14 is sure of
is a Word tracked change by "manuscript-guard", to accept or reject in Word: a word
respelt in the English chosen with `--english`, a sign after P or n spaced as the rest of
the paper spaces it, an interval joined and a per cent sign set as most are, a space put
between a number and its unit, and an abbreviation defined and not used again written out,
unless a digit is in it, where it is asked about.
Only the characters that change are deleted and inserted, in the formatting of the text
around them. Every other finding is a comment, as `--commented` writes it, and so is a
finding one of whose corrections is left out, unless it changes nothing the document prints:
words the document holds in more than one place (its footnotes and endnotes counted), words
in a field, a link, a footnote or an endnote, words whose own text holds a mark Word does
not print (a link, emphasis that begins or ends inside them), a quotation mark the
converted text writes straight or a line's end, and words two corrections change
differently. The corrections are worked out only for this
copy: an audit without `--tracked` does not read them. The audit says how many corrections
are tracked changes, how many could not be placed, and how many findings are comments.
Before it keeps the copy it reads it with its own changes accepted and with its own changes
rejected, any the document already had left as they stand, and writes none where either is
not the paper as it should be. FILE must not exist yet, and may not be the file
`--commented` writes.

Where one of these files, or the one `--cited`, `--report-draft` or `--letter` names, cannot
be written, the audit is run and its findings given all the same: a folder that is not
there, a file there already, a name that does not end as the option asks, a paper named
first that is no .docx. It says why on stderr before it starts, names each file missing at
the end, and exits 2. `--json` lists them in `not_written`, each with its `option`, its
`path` and `why`; `ok` still says whether `--strict` would pass.

## What the report holds

A place in a .docx is its heading and its paragraph under it, "Methods, paragraph 3", as a
reader finds it in Word: a list's item is a paragraph, a table is one, and what stands before
the first heading is "before the first heading". `--json` gives it beside the line, as
`heading` and `paragraph`, as it gives a PDF's `page` and `line`.
[For editors and reviewers](refereeing.md#a-referee) has what is read in a PDF and what is
not.

`--against` may be left out. Then no number is compared with the analysis, the report says
so on its first line, "No outputs given: no number was compared with the analysis", and what
needs no outputs is read all the same: the numbers against each other, the words and the
reference list. The audit exits 2 when it did not happen: a path that is not there, a
folder with no paper in it, papers none of which could be read, outputs named in `--against`
none of which could, `--minimum-cell-count` below 1, or `--dry-run` or `--lookup-cache`
given without `--lookup`. With
`--json` it then prints `{"ok": false, "error": ...}`, with the reason, as well as saying it
on stderr. It exits 2 too where it did happen and a file it was asked for is
[not written](#copies-of-the-report-and-of-the-word-file).

The paper is never one of its own outputs. Where it lies in a folder `--against` names, or is
named there itself, it is left out, however its path is written, and the report says so under
"Outputs not read as given"; where that leaves no output, the audit did not happen, and it
exits 2. So where the outputs lie in a folder given as the paper, a `.md` or a `.txt` among
them is audited as a paper, and no number is looked for in it: name the paper's file instead,
`audit paper.docx --against results/`. In a LaTeX paper's folder, whose text files are not read
as papers, it is an output as anywhere else.

What `audit` or `compare` says of a paper is no output either: the report as you saved it, as
text or as `--json`, and the files `--cited`, `--report-draft` and `--letter` write; nor is the
report `review --report` starts. Each repeats the paper's numbers. It is known by the line that
says what it is, wherever that line stands, and `--json` by its keys, whatever the file's name,
and it is left out as the paper is; a log that holds such a report beside the analysis's own
output is left out whole.

Any other file that repeats the paper's numbers is still read as an output, and each of them is
then found: a copy in another format or under another name, an earlier version, the supplement,
a letter or a draft whose first line you have deleted or an editor has changed, or a report kept
inside something else, with a sign or a time before each line, or in a JSON list where its
opening brace does not start a line. Keep those out of the folder you name, or name the outputs
one by one.

After what was read and what was not, the report says what each check found, a line each
("What was checked"), and then gives the sections that have something to show: a check
that found nothing is that line alone. The findings on the words are grouped by kind, each
kind with its count and its first eight places, its hint said once where its places share
it and at each place where they do not, a failure marked, and G6's matched words shown
beside each of its places. `--details` prints every
section in full and every finding with its place, its context and its hint, as one list;
`--json` holds all of it either way. The sections:

| Section | What it holds | Counted by `--strict` |
|---|---|---|
| Numbers in the outputs | each number against the outputs, and what a match is worth there; a number the outputs hold only at more places than the paper prints it is listed apart as a rounding, a percentage they hold only as a proportion as one, and a name with a digit in it, not found, as a name | a number in no output, but for a name and one on a reference line |
| Arithmetic | a table's totals and the counts they total, a characteristic's categories and their column's n, a flow printed as a nested list; a P and its statistic, an estimate and its interval, an n (%) and its denominator, a mean of whole numbers and its n, a mean and its SD in a row named never negative | a total off, categories over their n, a flow that does not add up under a heading or caption naming a flow |
| Abstract against Results | each number of the Abstract looked for where the paper reports, and each of its intervals and tests held to its one counterpart there, ending with what a match is worth | an interval or a test that differs from its counterpart |
| Small cells recoverable by subtraction | each count held back ("<5") that a total beside it gives away, with the count it can only be | one a printed total gives away |
| Writing (G6) and Language (G14) | what `check` says of the words, on a project made for the paper | no |
| Statements (G4) | a statement that says it is still to come, a Data availability statement that promises a deposit and names nothing to find it by, and a statement printed twice, whatever the journal | no |
| References (G7) | the reference list counted, its numbered citations held to it, and with `--lookup` what the registries say | no |
| Journal (G4), with `--journal` | the main document held to the journal's profile: its limits, abstract, sections, statements, data statement and boxes; what was not checked; the profile's rules no gate checks, as a checklist | no |
| Document, with `--journal` | each .docx's tracked changes, comments and hidden text, and the names Word keeps; with `--authors`, an author named where the review is blind | an author named where the review is blind |
| Causal words, with `--design observational` | each sentence of the Abstract, the Discussion and the Conclusion that claims a cause, with no hedge, negation or citation | no |
| Baseline tables, with `--design trial` | the tables read and those captioned as of baseline characteristics, and each of those with a column of P values, which CONSORT advises against in a randomised trial; a PDF's tables are not read for it | no |
| Cited sentences, with `--cited FILE` | how many citations were listed in FILE, each beside its sentence and its entry | no |
| Self-citation, with `--journal` and `--authors` or `--lookup` | the references whose registry record lists an author, and those the journal published, counted | no |

`--journal`, `--authors`, `--design`, `--cited` and `--editor` are for an editor or a
referee, reading a paper someone else wrote: [For editors and reviewers](refereeing.md).

## Questions for the author

Where no exact rule can decide, the audit asks. A question
says what the audit saw, asks one question and names the answer that ends it. It is a
finding of its own kind: at INFO, never counted by `--strict`, marked `"question": true` in
`--json` (every other finding has `"question": false`). An answer
lasts the run it is given in: a run without it asks again. The text report lists the
questions under "Questions for the author", before what each check found, and the notes on
the answers given under "On the answers given". The PDF `--pdf` writes, and a `--commented`
or `--tracked` copy, which lists each as "A question for the author" in its comment at the
number it asks about, or on the first paragraph where it asks of none, name each answer's
flag; the web page, and the PDF and the copy it makes, name the page's box, tick or field
instead. `--report-draft`, for a referee, says under what was not checked why the Abstract
was not compared, naming no one, and says each question asked of a number among the further
findings in a referee's words: the number, where it stands, and that the author is asked,
naming no flag. Where a check asks questions and has nothing else to say, its line in "What
was checked" and its tile on the page and in the PDF say how many are open, "2 QUESTIONS",
not that nothing was found; a question still never fails a build (Basile, 2026-11-17).
Ten questions are asked so far: four of the Abstract against Results, below; three of the
Arithmetic, below; and G14's three (under Writing and Language, further down): the one on
the short forms never defined; one for each short form with a digit in it, CNR1, defined and
not used again, which `--known` answers where it is a name; and one for each that a table or a
figure gives another meaning. `--json` counts the two of the Abstract asked of single numbers,
`abstract_asked_only_in` and `abstract_asked_background`, and `abstract_not_found` counts
neither; it counts the Arithmetic's as `asked_p_adjusted`, `asked_p_one_sided` and
`asked_share_weighted`, where any is asked, and none is a number that does not fit:

- **No Abstract found** (`question-no-abstract`): no heading names the Abstract. If the
  paper's first paragraph, or the text under its title, is its Abstract, put the heading
  "Abstract" over it and audit it again; a PDF cannot be given one, so for a PDF the
  question asks for the heading in the document the PDF was made from, and for that
  document to be audited; where a PDF is read beside a file of another kind, the one
  question says both. If the paper has none, `--no-abstract` says so: the audit takes
  the question as answered, and the report says once that the author says the paper has no
  Abstract. Given for a paper that has a heading naming the Abstract, the paper's heading
  wins: the Abstract is compared as usual, and a note says the answer was not taken
  (`abstract-answer-contradicted`).
- **No Results found** (`question-no-results`): no heading is "Results" or one of the names
  they go by. `--results TITLE` names the heading that holds them, as many times as there
  are such headings: a heading whose whole title is TITLE, case, a number before it and a
  colon after it aside, is a Results heading to the Abstract against Results, and to no
  other check (G8, the parts `--design` and `--cited` place a sentence in, are as before).
  It is searched wherever it stands but in the Abstract, on the title page or under a
  section that reports nothing; one that stands there is said and not read
  (`results-heading-not-read`), a TITLE no heading has is said by its name
  (`results-heading-unmatched`), and the question is asked again. A heading that is itself
  such a section, `--results Discussion`, is read as the Results, as given, and said
  (`results-heading-reports-nothing`): a number of the Abstract it repeats is then found
  there. Where the results stand under a title that is read as no heading, typed in bold or
  numbered by Word, the question asks for it to be made a heading (in a PDF, in the document
  it was made from). A paper that reports no results, a methods paper, takes
  `--no-results`, said once as `--no-abstract` is; given for a paper with a Results
  heading, the heading wins, as above.
- **A number found only where the paper reports nothing** (`question-number-only-in`): a
  number of the Abstract not found where the paper reports, that the Introduction or its
  material, the Discussion, a "Limitations" or a conclusion gives, matched as the
  comparison matches one (as printed, as a rounding, an identifier whole, a power whole).
  It is no `abstract-not-found` note: the question names each section it stands in by
  its heading and its first line there, and asks whether the paper reports it there or
  gives it as background; where some of the number's parts are found where the paper
  reports, "30" of "30-40%", it names the part that is not. If it reports it there,
  `--results` with that heading reads the section as the Results, as above, and the number
  is found; a section under another that reports nothing, a "Limitations" under the
  Discussion, is named with both, and needs both, one given already among them. Otherwise the number is to be given in the Methods or the Results. A number found
  only on the title page, in a statement, a note, the keywords, a summary of the paper or
  the reference list is not found, as before. A number not found is a note, never a
  warning: on real papers it was right less than half the time, wrong where the paper gives
  the number another way, as a word, as a proportion, inside a name
  ([DESIGN.md](../DESIGN.md), "In an audit, a code's severity follows how often it was
  right").
- **A Background figure given nowhere** (`question-background-unsourced`): a structured
  Abstract's part titled or run in as Background, Introduction, Context, Rationale or
  Objective ("Background:", "**Objectives.**", a heading "Background" under the Abstract)
  runs to the next part's heading, or to its next run-in label of any wording, a few words
  with a capital first and a colon, JAMA's "Design, Setting, and Participants:" as well as
  "Methods:". A number there is looked for where the paper reports and in the Introduction
  and its material too, where a figure from the literature is given with its source: found
  there, as printed or as a rounding, it is found. One found nowhere is asked about: it
  is given nowhere in the paper; is it from the literature? The Introduction should give
  it, with its source, and that change to the paper ends the question. A number in any
  other part of the Abstract is read as before.
- **A P its paper's adjustment may explain** (`question-p-adjusted`): the paper says, once,
  anywhere outside its reference list, that its P values are adjusted for multiple
  comparisons, in words of a closed list, and a P is larger than the whole range its
  statistic gives. The false discovery rate or FDR, "adjusted (corrected) for multiple
  comparisons (testing)" and "multiple-comparison correction" stand alone; a method's
  surname (Bonferroni, Holm, Hochberg, Benjamini, Yekutieli, Šidák, Tukey, Dunnett) counts
  only beside a word of a method in its clause ("Holm correction", "Bonferroni-corrected",
  "Tukey's HSD"), and never as a citation: "Holm et al.", "Hochberg and colleagues",
  "(Dunnett, 1955)", "Holm (1979)", "Dunnett [12]". A clause that says, before the words or
  after them, that none was made ("P values were not adjusted for multiple comparisons",
  "Correction for multiple comparisons was not performed") states nothing, a comma
  ending no such clause ("P values were not, however, adjusted ..."); nor does "adjusted
  for age and sex". An adjustment only makes a P
  larger, so the question quotes the statement and its place, says the P and what the
  statistic gives on its own, and asks whether it is the adjusted P. Saying so beside the
  test ("Holm-adjusted P = 0.048") ends it: a test its sentence calls adjusted is not
  recomputed. A P smaller than its statistic gives is wrong under any adjustment and stays
  a number that does not fit, and so does an interval's P, since an adjustment may widen the
  interval as well, or not. A LaTeX paper is read as one across its files.
- **A P a one-sided test may explain** (`question-p-one-sided`): the paper says, once,
  anywhere outside its reference list, that tests are one-sided, and a P is half the
  two-sided one, or 1 less that half, for an effect that went the other way, over every
  value the printed digits allow. "One-sided" or "one-tailed" ("1-sided", "onetailed",
  any hyphen) says so in a clause that names a test, a P, a hypothesis, a comparison, a
  contrast, an alpha, a threshold or significance, with no word of negation or of Bayes in
  it, no "two-sided" or "two-tailed" beside it, and not after "rather than" or "instead of";
  a sentence that reports a statistic, or a P given with "=", speaks of that test alone and
  says nothing of the paper's, where "significance was set at P < .05 (one-tailed)" does. The P is one given with "=" and to two
  decimals at least, of a t or a z, or of an F or a chi-squared on one degree of freedom,
  the square of one, for which only the half is read. The question quotes the statement
  and its place and asks whether it is a one-sided P; saying "one-sided P = 0.020" beside
  the test ends it. Any other P stays a number that does not fit, "p < .05" among them,
  and a P an adjustment may explain is asked about as that (Basile, 2026-12-02).
- **A share its table's weighting may explain** (`question-share-weighted`): an n (%) off its
  column's n in a table whose caption or note says its shares are weighted, in a row whose
  label does, or under a column whose header does ("weighted %", "weighted percentages",
  "weighted n", "weighted statistics", "survey-weighted", "inverse probability weighted",
  "IPW", "After IPTW", "nationally representative"; not "unweighted", "Before IPTW", "not
  nationally representative" or "weighted mean"). A row's label lets
  off its row alone, and a header its column. A table's caption is the legend that numbers
  it: "Table N" (in any case) captions the Nth table of the file, standing before it or after
  it, with other paragraphs between but no other table and no other legend; one that cannot
  reach its table captions nothing, and the file's other legends caption theirs still. A
  sentence that opens on "Table 1 (" is no legend, unless the bracket says "(continued". This
  holds only where the file's
  legends number its tables: all in one form ("Table N", or all "Table SN", ...), numbered 1
  to the number of tables read, each once (Basile, 2026-11-18). Otherwise, as where a table
  is given as a picture, a "Table 2 (continued)" stands under a table, a "Table S1" stands
  beside a "Table 1", or "Table S1a" beside "Table S1b", a legend captions the table directly
  under it, with no paragraph and no other table between, and that table alone: a legend
  over a subtitle captions none there, and so does a legend below a table unless it stands
  directly above the next table (Basile, 2026-11-21). That is the limit: where such a file's
  legends stand below their tables, a legend below one table and right above the next is
  taken for the next one's, and in a .docx a legend over a table given as a picture is taken
  for the read table under the picture. In Markdown, pandoc's own
  caption, "Table: ...", is its table's too. The
  note is the paragraph after the table where it opens with "Note", "Abbreviations" or a
  footnote's mark (a lowercase letter, or an asterisk, a dagger or a section sign before a
  space), and is no caption, in Markdown and in a .docx; in a .docx a raised mark typed
  outside a table reads run on into its word, "aPercentages ...", so such a note is not
  read. In LaTeX the note is the float's text outside the table. The question says the share is not its count's of the column's n and
  asks whether it is the weighted share; if so, nothing is wrong. Another table of the same
  paper is held to its n as before, and a sentence elsewhere that says the paper weights
  lets off no table.

## `--strict` and `--json`

Beside what the table of [the report's sections](#what-the-report-holds) says, `--strict`
counts a paper, a figure or a stretch of one that could not be read, and an audit that read
no number. Of the arithmetic it counts what is exact, and nothing that rests
on reading a sentence or rounding (the author, 2026-10-28). `--json` prints the report in the shape `check --json` gives,
each finding with its section and whether `--strict` counts it; `ok` is what `--strict`
would say. Its `route` is the skill that answers it and whose action it is (`agent` or
`author`), or null where none does. It names no command, since the paper is in no project, and
is null for every finding where an [option for an editor or a referee](refereeing.md) is given,
and in `compare --json`: that paper may have been sent in confidence, and no agent is to work on
it. The report and `--json` name a file with forward slashes on every system,
`journals/examples.yaml` on Windows too, as the [audit page](audit-page.md) does. A program that
reads it can hold it to
[`audit.schema.json`](../src/manuscript_guard/contracts/schemas/audit.schema.json).

## The key of each finding

Each finding `check --json`, `audit --json` and `compare --json` print has a
`key`, `gate|code|subject|digest`, by which the findings of two runs can be paired. The
subject is what the finding is about, as its gate names it: a number or a statistic as
typed, its spaces, minus and point made one form; a short form and the part it is read in,
`HR@main`; a G6 rule and the words it matched; a reference entry's label; a fact compared,
as it was and is; a section's title. The digest is 12 hex characters of SHA-256 of the
sentence the finding stands in and its part (abstract, main or supplement), the sentence
read without its spaces, its emphasis or its case: a moved line or a re-wrapped paragraph
keeps the key, and an edited sentence moves it. A finding about a word or a form over the
whole paper, a short form never defined, a spelling, a notation, a name from the code, has
the digest `-`. Two findings of one sentence on one subject are numbered by where they
stand, `t(29)=2.05#1` and `#2`. A list has the key `G14|abbreviation-undefined|-|-` or
`G14|code-name-in-prose|-|-`, and each word under it the key its warning has in `check`. A
finding whose code names no subject yet is keyed by its context and says `"key_from":
"context"`. The text the commands print does not change.

**What a message is made of.** Where a finding's message or hint has values in it and has been
given a pattern, the same three commands give both apart under `said`, for a front end in another
language ([serve.md](serve.md#a-finding-in-another-language)). The notes on what
`audit` read have theirs too, and so has each message a finding lists (`forms`, `entries`). A few messages have none, an error's own words for instance.

**A key in the paper.** Where the paper's text or a file's name holds a key, a token or a
password, as `check` knows one ([deposit.md](deposit.md#keys-direct-identifiers-and-paths-on-your-computer)), `audit` and
`compare` say `[key withheld]` in its place: in the report as text, as a PDF and on the page, in
`--json`, `said` and the finding's key included, in the drafts and in the comments of a commented
copy, and where a quote is cut inside the key. The copy itself keeps the author's text, and the
table `--cited` writes quotes each sentence as the paper has it. In `--json`, `path`, and
`compare`'s `old`, `new`, `letter` and `comments`, name a file as it is, for a program to open,
and so does the line that says which file you named was written.

Two findings that differ only in what is withheld have two keys, each with a digest of what it
was. The `key` of some findings on such a line changed on 2026-12-24: it could print the token
itself, or be one for two tokens. manuscript-guard files no answer and no sign-off under a
finding's `key`. A program that does, or that pairs two runs by it, meets such a finding once
more as a new one, and asks again whoever had answered or accepted it. No finding on a line
without a token changed its `key`.

## The writing

G6 and G14 read a project's manuscript, so the paper is put into one made for
it in a temporary folder and the two gates run as `check` runs them. A .docx goes through
the conversion `init --from` makes, and each place is said as the document's heading and
paragraph, which the converted text's lines are counted into; without pandoc a .docx is not
converted, and the report says G6 and G14 were not run on it. A paper's citations typed as
text, "[12]" or "(Smith et al., 2020)", are its citations to G6: a claim beside one is
not a vague attribution.
`--english british` or `american` declares the paper's English, which G14 holds its spelling
to; without it G14 holds the paper to the English its spellings show: that of most of its
words, unless those are one word repeated against three or more different words of the
other. `--known` lists
the words the paper's readers know, names, an author's initials, an institution's acronym
and the field's terms (`--known CHU QR licence`): G14 neither asks for them to be defined,
reports their spelling, nor reads them as names from code, and a number printed exactly as
one of them, a letter first and no "=" in it or one over a variable ("1/G"), is a name ("A name with a digit in it",
below). A G14 hint that tells a project
to set something in `paper.yaml` names these instead, which a paper audited alone sets them
with.
The short forms the paper uses and does not define are one question to the author, not a
warning each (decision 30, 2026-11-16): it lists them in the order G14 reads them (the
Abstract, the main text file after file in the paper's order, then the supplement), stands
at the first use of the first, and asks "Do any of them need defining? Define each your
readers may not know, at its first use; pass those they know with `--known A B C`." The
forms `--known` names leave it. Like the Abstract's questions it is a note, never counted
by `--strict` and no kind of finding on the words: the report shows it under "Questions for
the author" with its place, the summary's line says it was asked, the page names its box,
"Words to leave alone", for `--known`, and the PDF and the copies with comments and with
tracked changes name the flag. `--json` marks it `"question": true` and keeps, under it,
each form with G14's warning on it and where it is first used (`forms`), and `--details`
lists them; the copy with comments puts the question on the first form. The referee's draft
lists it under Language and notation. A form
that journals' own style guides say needs no definition is not listed, and the finding says
how many it passed over and names them: the list,
`src/manuscript_guard/data/journal_abbreviations.yaml`, cites for each entry the guide that
lists it (the Cochrane Style Manual, Brain's instructions to authors and Medical Writing's),
and leaves out a form with a common second meaning in another field. Where every form left
undefined is on the list, a note (`abbreviations-passed-over`) says how many were passed
over, which, and by which list. `check` reads no such list, and asks the same question
in a project, of every form, answered by listing each, in quotes, under `language:
known_abbreviations` in paper.yaml
(the corpus run of 2026-11-11: 354 of 427 of the warnings it gave, one for each form, that
judges read on 52 preprints were false, the field's own terms, and the true ones were lost
among them; in the judges' later sample, 82%).
No definition is asked of a short form that stands only where none is due (decision 28,
2026-11-16), in the audit as in `check`: on the title page, all before the first heading
or block G14 reads as the paper's opening, where that names the Abstract (a heading,
"**Abstract**" in bold, "Abstract: ..."); where it names something else, or nothing opens
the paper, there is no title page, and the cover's affiliations are asked about as before;
in a statement, under a heading that names one ("Acknowledgements", "Funding", "Data
availability", "Ethics approval") or run in from such a label, in bold or in plain type
with its colon ("Funding:", as a PDF's text has it), and in a LaTeX
paper's `acknowledgements` environment or AASTeX's `\acknowledgments`; in a "Keywords",
"Key words" or "Index Terms" line at a paragraph's start, the label followed by a colon, a
spaced dash or an em dash; and, in a PDF, in a line its text repeats at the top or the foot
of half its pages or more, and of three at least, its digits read alike so that a running
head with the page's number in it is one, and never a line with a caption's shape, "Figure
S1. ...", which each page's figure has its own of. A form the text uses too is listed as before, its
uses in those places not counted, and a use there before the text's definition is no use
before it. What each place does to G14's four findings:

| place | undefined | used before defined | redefined | unused |
| --- | --- | --- | --- | --- |
| the title page | not asked; not counted | not a use before the definition | as before | as before |
| a statement | not asked; not counted | not a use before the definition | as before | as before |
| a keywords line | not asked; not counted | not a use before the definition | as before | as before |
| a PDF's running line | not asked; not counted | not a use before the definition | as before | as before |

"As before" for redefined and unused: a definition in these places is still one, and a use
there still keeps a definition the text gives from being unused, but for G14's own title
page (`text/title_page.py`), whose lines were never read for either.
The names written the way names in code are, `community_action_importance`, are one finding
in the same way: "3 names are written the way names in code are, as G14 reads the paper:
'community_action_importance' here, then ...", at the first use of the first, with `--known`
as its remedy, each name's warning under it in `--json` (`forms`) and listed by `--details`,
the summary counting the names. A name in a table's cell, in maths or right after `RRID:` is
not read at all, in the audit or in `check`, which still gives one warning for each name
(decision 13, 2026-11-13: 369 such warnings on 52 preprints, 82% of those judged false).
`--submission-residue` makes a residue of the revision that answers a reviewer a failure, as
`check` does at the submission stage. Neither gate is counted by `--strict`.
Two of their findings are notes in an audit, and in `compare`, where `check` warns on them
or fails them: the names from the code, and text a model or a template left behind ("xxxx",
"[url]", "TBD", "TODO", a journal template's instruction to its authors, Word's "Click or tap
here to enter text." in a field left empty). On real papers each was right less than half
the time, the second 1 time in 30
([DESIGN.md](../DESIGN.md), "In an audit, a code's severity follows how often it was
right"). A short form used before its definition is a note too where the audit read the text
from a PDF, a LaTeX or Word paper's own PDF among them: a PDF's paragraphs are gone, so a
table's or a legend's words read as prose. Of the 81 such findings judged on real papers,
from PDF papers and from LaTeX papers' own PDFs, 35 were right. From Word, LaTeX or Markdown
it is still a warning.

## The statements

Whatever the journal, and with no `--journal`, the audit reads each
paper's statements as `check` finds them: under a heading of their kind, after a paragraph's
label of it, and, under a Declarations heading, after a sentence that is only a statement's
name ("Funding.", "Data availability."), which is how a run-in heading reads once a PDF has
lost its bold. It makes three notes, none counted by `--strict`:

- `statement-placeholder`: a sentence of a statement that says its text is still to come ("to
  be added", "to be confirmed", "placeholder"); or a whole sentence, from its first word to
  its stop, of one of two forms. One is "[The|Our] [\<possessive> [kind]
  disclosure|declaration | [kind] \<what the statement is made of>]
  [details|information|number|form|report] [(…)] [of|for|from \<names>] is/are/remains
  [still|currently] pending.": "The disclosures of AB, CD and EF are still pending.", "CD's disclosure is still pending.", "The approval number is
  pending.". After a possessive only a disclosure or a declaration is read, so "AB's funding
  is pending." says nothing of the statement. The other is "[\<what it is made of>]
  [details|information] to follow.": "To follow.", "Funding details to follow.". Or a
  statement that says only that it is to come. A "patent pending", or a patent or grant
  application that is pending, is a disclosure and says no such thing, even after a clause
  that names the statement's matter. "TBD", "TODO" and "XXX" are G6's. These forms are
  the only ones read (Basile, 2026-12-17, "Strict exact forms").
- `data-deposit-promised`: a Data availability statement that promises a deposit and names no
  DOI, accession number, handle or archived link. A promise is a deposit verb in the future
  tense ("will archive", "will be deposited"), data "will be made publicly available", or
  data that will be deposited, shared or made available with acceptance or publication ending
  the clause ("are to be deposited upon acceptance", "will be made available on
  acceptance."). Nothing else is read as one: "Data on publication counts were obtained from
  Scopus." promises nothing, and nor do data offered on request or to those whose proposal is
  approved (Basile, 2026-12-17, "Strict exact forms").
- `statement-printed-twice`: a statement of a kind whose name and words are those of an
  earlier one, case, marks, white space and a heading's number ("6. Funding") aside, with
  where the first stands. Two statements
  that `check` reads as one kind under other names, "Funding" and "Acknowledgements" each
  saying "Not applicable.", are two. The other two notes are said of the first copy only.

The main text and the supplement are each read as one document: a statement printed in both is
printed once in each.

## The tables and figures

G2 holds a project's tables and figures to the order ICMJE asks
for ("Number tables consecutively in the order of their first citation in the text"), and the
audit holds a paper's the same way, in "Tables and figures (G2)", which `--strict` does not
count. A project's are counted by the bindings that place them; a paper's are counted by their
legends alone (the author, 2026-11-27): where the legends of a kind read "Table 1" to "Table
n", each once, the paper has n tables. A legend is the first pointer of a line that opens its
paragraph, set off from its title by a stop, a colon, a dash no number follows or the end of
its bold ("**Table 1.** Baseline", "Table 1: Baseline", "Figure 1 - Flow"), by a space and a
capital as BMC and Springer set one ("Table 1 Baseline characteristics"), alone on its line,
or opening a picture's caption as pandoc writes one from Word, its alternative text opening
`![Figure 1. Flow`, "Fig. 1." as well as "Figure 1.", after a bookmark Word keeps or inside a
link to one, and with Word's no-break space between the word and its number. Every other
pointer is a citation, "Figures 1-3 show", "Figures 1A-C show" and a cross-reference's link
opening a sentence among them, and so is one in bold that a sentence goes on from, "**Table 1**
lists the count"; but one in bold followed by a word a caption has, "**Table 1** continued",
is neither. A picture whose alternative text is nothing but its label, "Figure 1" alone,
and the legend of that figure in the next paragraph are one figure, whether the paper is
Markdown or Word; where one such pair of a kind does not agree, every picture of that kind
is a legend of its own, as before. What a picture says of itself cites nothing: the name of
its file, its title, its attributes, Word's alternative text among them, and an alternative
text pandoc prints nowhere, before a backslash, with words before or after it or a comment
after it, or in a pipe table's cell; nor does a link's definition. Counted, the main text's tables and figures are each held
to being cited (`display-not-cited`), to their first citations coming in the order of their
numbers (`cited-out-of-order`, the first that does not, among the numbers cited), and to no pointer
past the last legend (`pointer-to-nothing`). A pointer to the supplement, "Table S1",
"Supplementary Figure 2", "eTable 3", is held to the supplement's legends, read in every paper
given, the main text's file among them, and only where some are. Legends that number a kind
otherwise, "Table 1", "Table 3", or "Table 1 (continued)" beside "Table 1", leave the kind
uncounted, and so does a kind pointed at with no legend, as when the figures go to the journal
as files of their own: a note says so, and nothing else is said of it. Where a file holds more
tables, or more pictures, than its legends number, as where a legend stands inside a layout
table or in a picture, a pointer past the legends is said not checked rather than pointing at
nothing, and the rest is held as before. A LaTeX paper numbers its floats itself, and is held by G2's own reader of one, as `check` holds a LaTeX project, with the
audit's notes and hints. A PDF is read where its lines were rebuilt into paragraphs, each
display a block opening with its legend; one whose lines were not is said not checked. Each
finding is a warning until the corpus measures its code, and its severity then follows how
often it was right.

## The references

The list cut from the text is counted: its entries, and the DOIs and
PMIDs typed in them, a PubMed link's number among the PMIDs. In a PDF a DOI that ends its line
on a hyphen is joined with the next line's start, its hyphen kept. Where the entries carry their numbers, "1." or "[1]", each bracketed
citation of numbers in the text, `[3]`, `[3, 5]` or `[3-5]`, is held to the list: a number
the list does not hold is reported, and so is an entry no citation names. A Markdown list is
numbered as pandoc prints it, from its first number up, so a list typed "1." on every entry
is 1, 2, 3; a number pandoc escaped, `1\.`, is printed as typed. A list Word numbers itself
prints no number, so in a .docx an entry's number is its place in Word's count, where Word
numbers every entry 1, 2, 3 in one count that starts at the list; a bracketed number in the
text does not make an unnumbered list a numbered one. A bracket after a value that encloses
it, `64 [55-72]`, is an interval and no citation. In LaTeX each `\cite` key is held to the
`\bibitem`s, and an entry is reported in the file that holds it. Nothing is sent anywhere
unless you ask: `--lookup` asks Crossref and OpenAlex about each DOI, DataCite about one
Crossref has no record of and doi.org about one DataCite has none of either, and PubMed
about each PMID. It reports a work retracted, withdrawn, under an expression of concern or
published since, a DOI or a PMID no registry has, and a registry that did not answer, as G7
does in a project. Only where no registry reported anything of any entry does it say how many
entries were asked and how many a registry knew; an entry answered from the records kept
counts as asked.
Each entry's DOI is held to its title too (Basile, 2026-11-26): where the record Crossref or
OpenAlex holds for the DOI is of a work whose title, with its subtitle, holds under half the
searched words of the title the entry gives, the DOI is said to be another work's
(`reference-title-differs`), with both titles. A real DOI with an invented title is the
commonest fabricated citation, and its DOI alone looks right. It is a note, never a warning:
on 100 published papers (2026-11-27), 1 of the 6 such notes two readers judged was right,
and most of the others gave in English the title of a work written in Portuguese or
Spanish, which no count of shared words tells from another work's. A title of fewer than
three searched words is not compared, nor one the entry's reader took from the citation's
tail (a link, a DOI, a year in brackets with a volume and pages), nor an entry that holds its
record's title word for word outside the title read, nor one that says its title is a
translation ("[Article in Spanish]"). Each registry's record is counted alone, and the
finding quotes the one counted. An entry whose title its reader does not find, as often in a
list that gives the title between commas, is not compared.
The editor's report asks it of the authors, with its record (Basile, 2026-11-27).
An entry with neither a DOI nor a PMID is listed at its place and sorted by its shape: a
journal article (a year and a volume, the year in brackets too, "Front Oncol (2021) 11:644895"; a
volume and its pages, which after a year may hold letters or an article's long number, "BMJ 2017,
357, j1794"; or, after people's names, a
volume, pages and a year in brackets at its end, "Nature 423, 190–193 (2003).", or, with its year
before them, a volume, a colon and pages, "Blood 99: 3838–3843.", or the Brazilian standard's end,
"Sensors, v. 23, n. 11, p. 5206, 2023.", or, a stop after the journal, "Curr Rheumatol Rep.
2017, 19:24.", a DOI after it or not, or a volume, the year in brackets and pages, after given
names' initials and a title between commas, "Nat. Med. 22 (2016) 1277–1284.", or, after
people's names and a year in brackets, a
volume, a comma and a first and a last page, "Psychological Science 15, 661–667."), a book, a chapter
or a conference paper ("In Proceedings of ...", "In 2018 IEEE ... Conference on ...",
"[Conference paper]"); an article or a conference paper, where initials
and a year alone stand after the title ("ACL 2024."); a web page or a legal or official text,
listed as "no DOI expected" with what in it says so (an access date, a web address, "Arrêté", an
official journal); or of a type that could not be read, to check by hand. A DOI's link,
"https://doi.org/...", is no web address: an entry is sorted by what else it gives. Those not
sorted are one note for the
paper (`reference-not-sorted`), not a note each: "3 entries not looked up: the type of work
could not be read from the entry (by its shape neither an article, a book, a conference
paper, a web page nor a legal text): entries 1, 3 and 4 of the list; check them by hand", at
the first entry's place. It says nothing of the order the list is in. `--json` keeps each entry under it with its note
and its line (`entries`); the summary still counts the entries, and the section still lists
each one.
The title is read after the authors, or after the year in brackets; in IEEE's style it is the
part in quotation marks ("A. Smith, and B. Jones, “Title,” in ..."), and in ACL's, ACM's,
Chicago's and CSE's the part after the year ("Ann Devlin and Kim Lee. 2019. Title. In ..."). After
names in full, "Ann Devlin and Kim Lee", the last is read only before "In Proceedings ..." or a
meeting, and after a middle initial, "Aidan N. Gomez and Illia Polosukhin", there or where the
title stands in quotation marks. "et al." is no part
of a family name. A last author after a stop, "Evans, E. & Ritchie, K. Title" or "Marshall, B. T. et
al. Title", is none of the title. In BMC's style the title is the part after the authors' colon
("Story M, French S: Title. Future Child 2006, 16:109–142.").
With `--lookup`, each article, book, chapter and conference paper is
looked up in Crossref by its title, its first author and its year, and a work is taken only
when it is a near-exact match: the same title once case, punctuation and accents are folded, a
word cut at a line's end ("nephropa- thy") read as the two parts or as the word joined, as
Crossref is asked by both,
the same first author's family name, and the same year where the entry gives one. A work taken
is shown as "found by its title: DOI …", and that DOI is then looked up for a retraction, a
withdrawal or an expression of concern like the others. Where Crossref has no such work, or
two of them, the entry is said to be checked by hand; an entry that is or may
be a conference paper Crossref does not have is looked up in OpenAlex too, by the words of its title, and held to
the same title, first author and year. OpenAlex's work is taken as Crossref's is, or, where
OpenAlex gives it no DOI, said to be found, and said to be retracted where OpenAlex marks it so.
Of one neither has, the note says that they do not hold every conference's proceedings, so that
its absence is no word against it. A title of fewer than three searched
words is not looked up. Without `--lookup` the entries are sorted and listed, and nothing is
asked.

## Looking up registrations and references

With `--lookup`, each trial registration number the paper names outside its reference list
(an NCT, ISRCTN, EU PAS or PROSPERO number) is found too (Basile, 2026-11-26), and each
ClinicalTrials.gov and ISRCTN number looked up: they are sent the number and nothing else,
and what they
hold is shown under "Registration (G12)": the title, the date the study was registered, its
start, and its first primary outcome, for a reader to set beside the paper's
(`registration-record`). Nothing of the paper's own outcomes or dates is read. What is judged
is the registry's own dates alone: a study registered after its actual start, compared as far
as the less precise date goes, as G12 compares them in a project, is said
(`registration-late`); a start after the day the registry was asked is a plan, and never
makes a registration late. Only ClinicalTrials.gov says whether a start was actual or
expected, and only its actual start is judged. ISRCTN gives a recruitment start without
saying whether recruitment began then or was planned to, so an ISRCTN record shows it as
the start given, and its dates are never judged. A number its registry does not know is said
(`registration-unknown`), and one it could not answer for is a note. EU PAS and PROSPERO
are not asked: the note gives the page to read the record on. A number named only in the
reference list is another study's and is not asked; one named in the text is asked
whoever's it is, so a trial the Discussion cites by its number is shown beside the paper's
own. The editor's report puts the record, a late registration and a number no registry
knows under "Look at before you decide".

`--lookup --dry-run` lists what would be sent and sends nothing; `--lookup-cache DIR` keeps
each answer in `DIR` and reads it from there the next time. Without `--lookup-cache` nothing
is kept.

Where the first requests reach no registry and none answers, as on a computer with no network
or in an agent's sandbox with the network off, nothing more is sent: the report takes nothing
as looked up, says why under "Not audited" and in its draft, and the command says it once on
stderr, with what to do. What `--lookup-cache` holds is read all the same, and kept: the
report then says that only the cache was read, and each reference it did not hold says it was
not asked. A registry that is down while the others answer is said at each reference, as
before ([agent-tools.md](agent-tools.md#codex)).

## How a number is found in the outputs

It reads the .docx with **tracked changes accepted** and **table cells kept apart** (Word
stores a row with no separator, so a naive read turns `39 | 20 | 26 | 16` into the single
number 39,202,616 and silently skips every table), drops the bibliography, classifies
conventions and cross-references, and reports every remaining number that appears nowhere
in your outputs.

A paper prints fewer places than the analysis stored, "3.4" for 3.38 and "52%" for 51.6, so a
number the outputs hold at more places than the paper prints is found, and listed apart
under "FOUND ONLY AS A ROUNDING", with where it stands in the paper. It is a match, and a
weaker one than a number printed exactly: `--strict` does not count it, as it does not count
the Abstract's roundings. The relation is one way and exact at the places the paper prints:
3.84 rounds to 3.8 and to 4, and not to 3.9 nor to 3.80, so a stale number is still reported,
unless it rounds another number there: nothing says which of them it is.
A number on a line read as a reference entry is never said to be a rounding. An output's
number is read at the 16 or 17 digits a program prints, 0.5161290322580645 for 16/31; a run of
16 digits or hexadecimal letters that is no number's decimals, between spaces or punctuation
other than an underscore, is an identifier, and not read. Where JSON does not parse it, one of
more than 24 characters is compared as it is written, trailing zeros and exponent included.

A percentage whose outputs hold the proportion, "38%" for 0.382, is listed apart under
"FOUND ONLY AS A PERCENTAGE", with the number stored, as it is compared: "38%, found only as
a percentage of 0.382". It is found as it stands or as a rounding, among the numbers stored
from 0 to 1, where `%` is typed against the number or a space from it. One typed with a
decimal comma, "3,8%", is not, nor, in LaTeX, one not in plain text: it is found after a
word, in a bracket or in a table's cell, and not after a command, a brace, a formula's sign,
a digit or a minus. No unit of the outputs is read, so it is weaker than a rounding:
`--strict` does not count it, and the share of all percentages that are of a number there is
given beside it ("What a percentage is worth here", `what_a_percentage_is_worth` in
`--json`).

A mark written around a value is no part of it: `±`, `≈` or `≃` in front, `×` or a
footnote's `†`, `‡`, `§` or `¶` behind, a bracket between or not, the suffix of "3.4-fold",
and the word of "0.27-to-1.00", read as its two bounds. "±0.51" is found where the outputs
hold 0.51. A word closed up between two numbers, "2to3", is a name, a mark inside a range,
"0.72†–0.82†", leaves it reported, and "1.4M" is read as it is typed.

In a paper in Chinese, Japanese or Korean, a number is cut from the characters and the
full-width marks beside it, and full-width digits are read as the plain ones: of
"在120名参与者中，46名好转，比值比为１．８２", each of the three is looked for. The level of an
interval and "表1" are set aside. "46万" is one number, found where the outputs print it so and
not where they hold 46. A number written in Chinese numerals is not read.

The bibliography is found by its title in English, Spanish, Portuguese, French, German,
Italian, Turkish and Indonesian ("References", "Literature cited", "Reference list",
"Referencias", "Kaynakça", "Daftar pustaka" and the like), in a Markdown paper also where
Word's conversion has put the title in a block quote (`> **11. REFERENCES**:`) or made it
a link to Word's bookmark on it, and otherwise by the shape of its entries: journal articles in the numbered
and author-year styles, the BMJ's with no full stop before the year, books, chapters, web
pages and articles online first. A shape can be wrong, so the numbers on a line it accepts
are still compared, and those not found are listed apart. A list under a heading runs to
the next heading, or, once it holds an entry with a reference's shape outside a table, to
the first display before it: a table, a paragraph in a caption style, or a line typed as
a caption ("Fig 1.", "Figure 2:", "Table S1.", "S4 Table.", "Supplementary Table 3",
"Table A1."), and in Markdown a pipe or a grid table or an image too. So the figures'
captions and the supplementary tables after the references are audited, in a paper with
no heading after them as well. A reference list laid out in tables, under a caption or a
note or not, is read to the next heading. A title that is a plain paragraph
of a .docx, with no heading style, ends its list where `check` ends one under no heading: at
a figure's or a table's caption, a title such as "Funding" or "Figure legends" standing
alone, or a table. In a .docx whose sections are read from the titles typed alone on their
lines rather than from its heading styles, a list also ends at the next such title that names no
reference list, as a PDF's ends at its next heading line: a "References" in plain type in a
contents list on the cover is read as a list only up to the Abstract's title, not over the
paper. A .docx's list that no title names is found where its reference manager left its
field around it (Zotero's, EndNote's, Mendeley's, Citavi's or Word's own) or its paragraphs
are in the style "Bibliography" or "EndNote Bibliography", and it runs to where the field or
the style ends; the notice says which marked it. `init --from` puts a heading "References"
over it where nothing follows it before the next heading at the level of the paper's top
headings, or before the end; where text comes between, a deeper heading's section among it,
it puts none and says so, as a heading over the list would hide that text from `check`. A
.docx and a figure print `<!--` as typed, so nothing between it and
`-->` is hidden there. Numbers in names are classified as
`check` classifies them: an e-mail address is no number, nor a name the shipped terms hold,
such as "IL-4" or "interleukin-4". A Word 97-2003 document (.doc) is not read; save it as
.docx first. A .doc in a folder you give is named in the report as passed over, and does not
fail `--strict`.

## What a match is worth

**It also tells you how little that means.** The report ends with a measurement of the
backing set you supplied:

```
What a match is worth here: the share of all possible values a number would match by chance, being in the outputs
  integers 1-100      100%
  integers 1-1000     100%
  two-decimal           2%
  A match on a small integer means almost nothing here. Check those by hand.
  Point --against at the analysis outputs rather than the raw data if you can.
```

That measurement is the point. This audit can only ask whether a number appears *somewhere*
in the outputs, and in a previous project that question was measured as near-vacuous: 100%
of integers up to 100 already matched, and of fifteen deliberately corrupted headline
numbers it caught none. A clean audit report is not a clean paper, and the report says so
every time. Use `--strict` to exit non-zero on anything unmatched, but for a
name (below) and a number on a line read as a reference entry.

Where a number was found only as a rounding, the same three shares are given a second time,
the roundings counted in, under "What a rounding is worth here" (`what_a_rounding_is_worth`
in `--json`). Outputs with many decimals hold a rounding of most small whole numbers: a
count printed as "3" is found where they hold 3.37.

A name with a digit in it, "GPT-4", is in no output and is no number. Not found, it is
listed apart under "NOT FOUND, READ AS NAMES WITH A DIGIT IN THEM", each name once with its
places and its first place's words, and `--strict` does not count it. A name is one of four
shapes: two or more capitals, a hyphen and a whole number ("GPT-4", "ZSM-5"); a capital
inside the word and a whole number ("LLaMA-2", "ResNet50"); a code and words after it
("BM25-only", and "F1-score"); two or more capitals and one digit ("TREM2"). A letter first
is not enough, since "n=412", "beta2.5" and the "B8" a PDF's broken font prints for "≤8" are
values: those are reported, as are a statistic's or a measure's label against a number
("BMI-27", "eGFR60") and a number against a unit ("XY2-fold"), where the audit's lists hold
the label or the unit: a value against one they lack that has a name's shape, "KPS-80" or
"inGermany412" with a space lost, is listed as a name, so look the list over. Any other name
("e5", "Robust04", "top-50", "recall@5") is reported until you give it to `--known`, exactly
as printed, if it starts with a letter and holds no "=": `--known e5 Robust04 top-50
recall@5`. So is one over a variable, "1/G", until it is given the same way. More than one
over a variable ("412/N", a count), one over a unit the audit lists, in any case ("1/day",
"1/Day", "1/h", "1/mL", "1/dl", a rate), and a magnitude ("1.4M") stay numbers, given or not.
One over a unit it does not list, "1/W", and over a capital alone, "1/H" (but "1/L", a litre),
are taken as names where you give them. A depth printed wrong, "top-500", is another token and still reported. `check`
reads its numbers as before: there a name is listed under `terms:` in paper.yaml.

## Checks that need no outputs

Each t, F, chi-squared or z statistic with a P after it in
its sentence is held to that P: the P the statistic gives is worked out over every value
their printed digits allow, and a P that does not follow is listed apart, with whether it
falls on the other side of 0.05. A one-sided, adjusted or exact test the sentence names,
or one against a margin, an equivalence or a non-inferiority test,
is not judged, and `--strict` does not count these. A middle dot for the point, "0·62", is
read as one; a number written with a comma for its point, "0,62", is not read, so such a
paper has none of its tests judged. Each named estimate with a confidence
interval after it is held to it the same way: an estimate outside its own interval, a
ratio whose interval is lopsided on the log scale, and an interval that excludes its null beside a P above one less its level, or
includes it beside one below, are listed with them. A P in a sentence that names a test
against a margin, "P<0.001 for noninferiority", is not held to its interval.

### Counts and percentages

A table's n (%) is held to the denominator the table names for it, the count's own
("12/40 (30.0)") or the "n = 1200" of its column's header: 300 of 1200 is 25.0%, and a table
that prints 300 (26.0) is listed, with the denominators 26.0% of 300 would fit. Half a unit
in the share's last printed place is allowed. Only a column of shares is read: a "%" in the
cell, or "n (%)" in the row's label, the label over its rows or the column's header, says
so, or the shares of a characteristic's categories add up to 100. A row that names a mean,
a median, an SD, an IQR or a range is never read, nor a whole number up to 100 with no "%"
in a row whose label ends on a unit in percent ("Oxygen saturation, %"). A share of its row's own total, where the row's shares add
up to 100, and a share of its categories' own total, where they do, are not listed: a
subtype of another row, or a share of those with data. A row whose label carries a footnote
marker is listed as uncertain, since a note may give it another denominator. Pipe tables are
read in Markdown, and every table in a .docx. A share a sentence writes beside both its
counts, "12 of 40 patients (30%)", in any section or note, is held to them the same way,
in the shapes and with the rounding the Abstract against Results describes, and one that
does not fit is listed with the heading it stands under, "in Results, n (%) 12 of 40
patients (50%): ...", or "in the Abstract, "; in a .docx the place given names the
section, "Results, paragraph 3", and the words name none but "in the Abstract, ". A note is named by the heading
over its definition, the reference list's set apart: a Markdown note defined at the end of
the file by the last heading before the reference list, and a .docx's notes are placed as
"the notes". One that fits says nothing. The Abstract's own shares are said in the
Abstract against Results, where it compares, and a table's are read as a table's, so none
is said twice. A range written with a slash is no share: after "grade", "stage", "phase",
"type", "class", "level", "step", "line" or "cycle", "Grade 3/4 neutropenia (12%)", and
any two numbers in a row up to 10, "3/4", so a real "3/4 (50%)" is not checked.

### Totals

A row labelled Total, Totals, All or Overall, in any case and with nothing after the
word but an n ("Total (n = 1,200)"), an "n (%)", footnote marks and punctuation, totals the
counts of the rows above it, back to the last row with no count in it, a characteristic's
own label, or the last total row; a column so headed totals the counts of the columns before
it, back to the last total column or the column of labels. "Total cholesterol", "Overall
survival" and "All other drugs" are no totals. The header is the table's first row and
each row before the first row of counts that is words or has no label, so a second header
row of years is not read as counts. A cell is a count only where its count is certain: a
whole number, "1,200"; a cell held back, "<5" or "≤4", every count from 0 to the largest its
bound allows; or an n (%), its share printed or behind a bound, "12 (<0.1)", where its share
is its count over a known n, its own, its column's header n ("N = 120") or the count of its
column's total row. An n (%) with no n known is no count, since a mean and its SD has the
same shape, so where no n is printed its line is not read. A line with a cell in it that is
no count (a dash, an empty cell, a mean and its SD) is not read, nor a column headed by a
P, a ratio ("HR" or "Hazard ratio", not the subgroup "HR+"), a mean, or a "%" with no n,
"%" or "% (n)". A total its counts do not add up to is listed, `sum-off`, with what they add up to.
Where a characteristic's categories have shares that add up to 100 and counts that add up to
more than the n of their column's header, that is listed too, `over-header-n`; fewer is what
missing data look like, and is not said. Over by no more than (k + 1) / 2 for k
categories, rounded down, is a note, which `--strict` does not count: a table of weighted
counts prints each, and the n, rounded to a whole number, half a count off at most, so
they can add up to that much more than the n (three or four categories, two over; twenty,
ten). A larger gap fails as before.

### Small cells recoverable by subtraction

A count printed "<5" because the data custodian
forbids printing it is printed all the same where a total and the other counts beside it
are: the total less the others is the count. Each line, a total and its counts, is read for
the range each count held back can be, the total less the others' highest up to the total
less their lowest, within its own bound; where that is one count it is listed with that
count. `--minimum-cell-count N` gives the custodian's minimum: a count of N or more given
away is not listed. Without it, any count from 1 is: the cell held back says it hides what
it holds. A count only a column's header n gives away is listed apart and not counted, since
the n is the categories' total only where none of the column lacks the characteristic.
`--json` counts the two apart, `recoverable` and `recoverable_by_n`. In a project, `check`
only warns of a count a table's total gives away, since a total read from its label need
not be the sum of the counts beside it, and fails only on a sum or a flow the analysis
declares of its results values.
Each line is read on its own: a count that only a row and a column together give away is not
found.

### Flows of participants

A CONSORT or STROBE flow printed as a nested list is held to its arithmetic. A
list is read as a flow where it has two levels or more and two items or more at the top,
and every item at every level gives exactly one count, `n = 412` or `(n = 412)`:

```
- Assessed for eligibility (n = 412)
  - Excluded (n = 112)
    - Not meeting inclusion criteria (n = 87)
    - Declined to participate (n = 25)
- Randomised (n = 300)
  - Drug (n = 151)
  - Placebo (n = 149)
```

The items at the top are the stages, the items under a stage the exclusions of the step to
the next, the items under an exclusion the reasons it totals, and the items under the last
stage the arms. Each stage less its exclusions is the next stage, the reasons add up to
their exclusion, and the arms to the last stage; a flow that does not is listed,
`flow-broken`. `--strict` counts it only where the list stands under a name for a flow: a
heading over it, the nearest or one it stands under, or the caption or paragraph directly
before it, says patient flow, participant flow, study flow, a flow of patients, flow chart,
flow diagram, trial profile, participants, selection, CONSORT, PRISMA, STROBE, study
population, enrolment or recruitment, in any case (the author, 2026-10-29); "flow" alone, as
in "Blood flow", does not. Two items or more under a stage
mid-flow that add up to it exactly, arms randomised or a review's sources, are a breakdown
and no exclusions, and a step that lists no exclusion is held only to not growing: both are
notes. A single item under a stage is always an exclusion. A count may part its thousands with a space, "n = 12 345". Under anything else, "Results" or "Subgroups", a list
of the same shape is read the same way and its faults are notes, since a list of subgroups
under their groups has a flow's shape. The names are English only, so give a flow under
another heading a caption that names it. Exclusions or reasons that add up to more than they
total are read as overlapping, one record excluded for several reasons, with a note; one of
them larger than the step is still listed. A list in which an item gives no count or two
is noted and not read, and so are items under a reason or an arm. Markdown lists, LaTeX
`itemize`, `enumerate` and `description` lists, and Word lists by their levels are read;
a flow in prose, a text box, a drawing or a figure is not, and text boxes in a .docx that
give two counts or more are noted. The shape is all that is read, so a nested list of
subgroups in that shape is read as a flow too.

### Abstract against Results

Each number of the Abstract that the conventions do not
explain is looked for where the paper reports: every section but the Abstract, the Introduction and the sections that hold its material under
another name ("Related work", "Literature review", "Theoretical framework",
"Hypotheses"), the Discussion, a conclusion, a summary of the paper ("Author summary",
"Highlights", an Abstract in another language), the statements, the reference list and
a "Limitations" or an "Interpretation" of its own,
so the Methods and the Results and also a "Participants", a "Study design" or an appendix;
every table of every file; the whole of a file with no Abstract, a supplement; and, in a
Markdown paper, a .docx or a PDF, the lines between a reference list's end and the next
heading. A list ends before its next heading: once it holds an entry, at a table or a
caption; in Markdown at a thematic break or a heading pandoc prints as text, entry or no
entry; in a PDF at a caption or a back-matter title, or at the first page after the last
one that holds an entry, so that a figure's page after the list is the paper's, and in a
.docx under no heading at a typed caption, a table or a back-matter title, entry or no
entry. What follows it, a table
typed as text, a caption, a legend or an appendix with no heading, stood under "References" and was not searched. A
line anywhere in that stretch, after a caption, a table, a thematic break or a back-matter
title, that has an entry's shape, or opens with the list's next entry number in the form
the list numbers its entries in ("3." after "2.", "[3]" after "[2]"), resumes the list,
and is not searched up to where the list ends again. In LaTeX
what stands after `thebibliography` or
`\bibliography{}` stays under the section before the list, and is searched only where that
section reports. A
footnote or an endnote is not searched, in a Markdown paper or a .docx; nor is the title
page, above the Abstract's heading, nor the text above the first heading. A line stands
under the headings over it: Markdown's, a .docx's heading styles or its typed titles, a
LaTeX document's as it prints them. A .docx whose heading styles name no section and are
only on its title page, before the first typed title, or on paragraphs of prose of two
sentences or more, is placed
by its typed titles where they can be placed and name an Abstract and a Results. Where no heading of a .docx names the Abstract, its
Abstract is under a run-in label that opens its paragraph, "Abstract:" or "Abstract.", the
numbers on that line the Abstract's, or, in a paper with heading styles, under "Abstract"
alone on a line of its own, in bold or not, though the paper's other typed titles stay text
there. Such an Abstract ends at the next heading, or before it at a title typed on a line
of its own that is no part of it, an "Introduction", an "Author information" or an
"Acknowledgments" in bold, which is a heading too; a structured abstract's own parts are
its, up to its Introduction, typed or in a heading style. With neither after it, where it ends is not read, and neither is it, and
`init --from` makes the same headings. In a .docx, a paragraph that opens on a run-in
"Keywords:" ("Key words:", "KEYWORDS:") after the Abstract's own words, before the next
title, ends the Abstract, however its heading was read: the titles after it are the main
text's, a "Results" among them the paper's own and not the Abstract's part, and where words
stand after it before the next heading it is read as a heading "Keywords" at the
Abstract's level, under which nothing is searched, an Introduction with no heading of its
own. One between the Abstract's title and its first part titled on a line of its own ends
nothing, and nor does one after the parts, nor "Keywords" in a sentence. A PDF's run-in
"Keywords:" ends its Abstract by the same rule: only the label followed by a colon and words
on its line. "Keywords" alone on its line, "Keywords:" with nothing after it, a letter-spaced
"K E Y W O R D S", Springer's "Keywords Pharmacovigilance · Disproportionality"
with no colon and IEEE's "Index Terms—falls, records" end nothing. A heading over the Abstract or the Introduction, the
paper's title, names no section; one over a Methods subsection does, and the words under
it before that subsection are searched. A number reported to more places counts as matched as a
rounding, "53%" in the Abstract for "53.3%" in the Results, and is listed apart. Each number
found is a note that says where, so that it can be checked by eye: "93% in the Abstract is
found at page 5, line 12 (Results)", at the first line that holds it, in the order of the
files and their lines, with the title of the heading over that line where the place does not
name it, and "and 2 more" where other lines hold it too; a line once however often it holds
the number. A rounding's note says the same, and its lines are those of the number it
rounds, unless the number is printed as given elsewhere, which is then where it is found. A
range is found where each of its ends is, and a number of the Abstract's Background found
only in the Introduction, there (the author, 2026-12-16). An
identifier, a word with a number in it ("v8", "rs75015950", "chr15", "ieu-a-1185"), is
matched only as printed, the same word there, and never by the number it holds. A number in
scientific notation, `$-3.2 \times 10^{8}$`, and a power alone, a number with a caret and a
braced exponent or a single digit after it, `$10^{-2}$`, `$10^8$`, or pandoc's `10^-2^`,
are read whole, a bare power with a mantissa of 1, and matched only where the paper prints
the same sign, mantissa and power, the exponent spelled any way, `10^{-2}` or `10^{-2.0}`:
never by a part, nor by its value in another notation. A power after a times sign with no
mantissa before it, a column header's "(×10^8 cm^-3)", is a scale and no number. Any run of
spaces, TeX's spaces and a line break may stand around the times sign, a tie `~` too in
LaTeX and in a Markdown paper's maths as pandoc finds it, `$...$` across a line break and
`$$...$$` across lines, never in code nor `\(...\)` (in its text a `~` marks a subscript),
and a mantissa with a comma
in it, `1{,}5`, is matched only with the same digits and comma. A number
not found there is listed, its finding saying where it was looked for, and
not counted by `--strict`. A percentage the Abstract writes beside both its counts, "164
out of 250 (66%)", "164 of 250 (66%)", "164/250 (65.6%)", "164 of 250 patients (66%)",
"66% (164/250)" or "66% (n = 164/250)", is held to them as a table's n (%) is to its
denominator, half a unit in its last printed place allowed, and is not looked for: one its
counts give is counted as given by them, and one they do not give, "164 out of 250 (75%)",
is listed under Arithmetic with the other numbers that do not fit the ones beside them, not
counted by `--strict`. The counts are looked for as any number is. A count with no
denominator beside it, "n = 164 (66%)", gives no share, and its percentage is looked for.
The Methods are a heading that holds "methods", or whose whole
title is "Method", as APA titles it, or "Methodology", numbered or not, alone or with
"materials" ("Materials and method"); "Performance of the proposed method" and
"Methodological notes" are not. The section ends with what a match
is worth against the numbers the paper reports, the roundings counted in. A conflict is an
exact pairing: an interval of the Abstract with one interval in what the paper reports of
the same estimate ("OR" and "odds ratio" are one) and level, two of whose three numbers
agree and the third does not; or a test with one test of the same kind, degrees of freedom
and statistic whose P cannot be the same. Two numbers agree where one value could be
printed as both: 1.5 and 1.52 agree, 1.90 and 1.89 do not. A conflict is counted by
`--strict`. Where two intervals or tests could be the counterpart, none is said. Where no
file has an Abstract heading, or none a Results heading, nothing is compared, and the audit
asks the author why (below, "Questions for the author"). A heading whose whole title, numbered or not, "&" read as "and", is the Results by
another name is a Results heading here: "Experiments", "Experiments and results",
"Experimental results", "Empirical results", "Empirical analysis", "Main results",
"Evaluation", "Numerical results" or "Simulation results", besides those that open with
"Results" or "Findings". It counts only where the search reaches: not inside the Abstract,
not under a Discussion, and, unless its name says "results", not under the Methods, where
"Evaluation" tells how a model was judged. The Methods here are a heading whose whole title,
numbered or not, is a name the Methods go by, such as "Methods", "Method", "Methodology",
"Materials and methods", "Patients and methods", "Methods: data sources", "Design", "Study
design", "Protocol", "Statistical analysis", "Statistical methods", "Sensitivity analysis"
or "Analysis plan"; and only where no Abstract and no "Introduction" stands under it, as
one does under a paper's title written as a heading, "Methods and algorithms
for robust estimation". A listed name under them is refused, "Simulation results" there
counts, and under "Comparison with existing methods", no Methods, every listed name counts.
Not "Experiments on synthetic data", nor "Analysis", "Data analysis" or
"Statistical analysis", which as often head the Methods; and with none of them, nothing is
compared, never the whole body. The list is the audit's alone: no gate takes "Experiments"
for the Results. Each file is placed by its own headings, so a paper split into files has a
Discussion in a file of its own read as reported whole, as a supplement is; give the audit
the paper in one file where it can be.

### Means and standard deviations

A mean of whole numbers, answers on a Likert-type scale or a count, is a whole total over
its n, so not every mean can be printed for it: 28 answers average 3.46 or 3.50, never 3.47
(the granularity test of Brown and Heathers, 2017). Nothing in a paper says its numbers are
whole, so this is read only in the rows you name. `--whole-numbers "pain score" visits`
reads each table row whose label holds one of those, at word edges and in any case, and
holds each mean in it (alone, with its SD in brackets, or with ± and its SD) to the n of
its column's header. A mean that no whole total over n gives is listed with the other
disagreements, with the totals either side and the n it would fit, since a mean of those
with data has a smaller n than its column. A mean for whose n every mean printed to its
places is possible is listed apart as not assessable: so for 100 numbers or more at two
places, and for 80 and 96. A label under which no mean was read is said. A row whose label
carries a footnote marker or an n of its own is uncertain. Means in sentences are not read.
A mean of several items per person is read as a mean of one number each, so a mean that is
right for its items can be listed: name only rows of one number per person, or quote the
value in the literature ledger, which takes both (`mean_of_whole_numbers: {n: 28, items:
3}`).

In those rows an SD printed with a mean, "3.44 (2.47)" or "3.44 ± 2.47", is held to the mean
and n too (GRIMMER, Anaya 2016, as rsprite2's `GRIMMER_test` does it): the squares of n whole
numbers add up to a whole number of the parity of their total, so 18 numbers whose mean is
3.44 can have an SD of 2.45 or 2.48 but not 2.47. For two to four numbers the samples are
tried, since some such sums are ones no two, three or four whole numbers have. One that
cannot be is listed under Arithmetic as `sd-not-possible`, a warning `--strict` does not
count. The SD of a mean that cannot be is not held to it; the mean is listed. A spread that
the row's label, the header over its column or the header's first cell calls something
other than an SD, "mean (SE)", "median (IQR)", is held to nothing. One that only the
caption, a note or a section row above calls a standard error is held as an SD, and may be
listed: name only rows whose spread is an SD.

`--binary "male sex" smoker` names the rows whose cells are the means, or proportions, of
numbers each 0 or 1, with their SD: "0.19 (0.35)". The mean and SD of such numbers follow
from how many are 1, so each pair is held to the other and to its column's n (DEBIT,
Heathers and Brown 2019): no count of ones among 163 gives a mean of 0.19 and an SD of
0.35, since 31 ones give 0.19 and 0.39. The SD is the sample's, over n − 1. A pair that
cannot be is `binary-not-possible`, a warning `--strict` does not count, and a label under
which no mean with an SD was read is said. The option takes several labels and can be
given more than once. A cell is passed over, and counted as such, where its mean has no
point or is outside 0 to 1, as a count and its share, "85 (52.1)", or a percentage and its
SD, "19.0 (39.2)", are, and where the row's label, the header over its column or the
header's first cell names a percentage, "n (%)".
For a variable that cannot be negative, a mean less than twice its SD shows that the data
are skewed, and the mean (SD) describes them badly; a median and an interquartile range
would serve (Altman and Bland, BMJ 1996;313:1200). Nothing in a paper says a variable
cannot be negative, so this too is read only in the rows you name: `--non-negative weight
"length of stay"`, which may be given more than once, reads each table row whose label holds
one of those, at word edges and in any case, and each cell printed as a mean and its SD,
"12.3 (4.5)", "12.3 ± 4.5" or "12.3 +/- 4.5". A mean less than twice its SD is listed with
the other disagreements, with the mean, the SD and the floor of 0; exactly twice is not.
Neither is counted by `--strict`. Some rows and cells under a label you name are not means
and SDs of that measure. What can be said exactly decides, and what is unsure is said as
not read. In this order, a label's HTML tags taken off:

1. a label that names a standard error (SE, SEM, s.e., "standard error"), or a header of
   the table's first row over the cell that names one, is not read: an SE gives the SD only
   with the n;
2. a label that names a change or a difference ("change", "difference", "from baseline",
   "delta", Δ) is not read, since a change can be negative; a time to one, "days to
   treatment change", is read;
3. a label that names a mean or an SD ("mean", "SD", "± SD"), or the cell's own header in
   the first row, is read as a mean and its SD, whatever the caption says;
4. a label that names a category holds counts, and is not read: a comparator such as ≥
   or <, "n (%)", "%", "yes", "n/N", or "no" with neither a point nor "of" after it ("No.
   of days" is a number);
5. in a table that says n (%) ("n (%)", "N (%)", "No. (%)" or "n/N (%)" in its caption, the
   paragraph just above or below it, which ends at the next table's caption, or in its
   first row; a bare "%" header, "Missing, %", says nothing), a cell whose first number has
   a point is read, since a count is whole, and one whose first number is whole may be a
   count, and is not read;
6. anything else is read.

A label under which nothing was read is said. Means in sentences are not read, nor an SE
named only in a caption, a note or a second header row. In a table that says n (%), a
whole-number mean in a row whose label names no mean is not read, and is said; a mean of a
percentage whose label says only "%", "Body fat, %", is taken for a category. A variable
with another floor, a score of 1 to 7, is held to 0 here; `check` holds a project's means to the floor its data
dictionary gives.

## A paper still being written

For a paper still being written, bind the numbers instead — then a stale one is impossible
rather than merely searched for.

## Bringing a Word paper into a project

```bash
manuscript-guard init my-paper --from paper.docx
```

This makes a project whose manuscript is the paper, read by pandoc with tracked changes
accepted, and prints what it did. Converting with `pandoc paper.docx -t markdown` instead
writes most Word tables as multiline tables, whose lines of dashes `check` refuses at every
stage; on fifteen real papers it did so for seven. `init --from` changes these things:

- **Tables.** A table whose cells hold only paragraphs is written as a pipe table. A cell's
  paragraphs and line breaks are joined with spaces, a merged cell's text stands in its
  first row and column with the cells it covered left empty, and a second header row or a
  footer row becomes a row of the body. A table with a list, another table or a block of
  code in a cell is written as a grid table and named in what `init` prints: `check` reads
  its rows, and the audit does not read its cells.
- **Pictures** are saved in `manuscript/media/`, and each image points there.
- **The title page**, what stands before the first heading, is set aside in one HTML
  comment at the top of `main.md`, where it is kept and no gate reads it. Only up to 600
  words: a longer run is taken for the paper's own text, an introduction with no heading
  over it, and stays where it is.
- **Titles typed as lines of their own.** In a paper with no paragraph in a heading style,
  a paragraph whose words are a section's name alone, in bold or not, numbered or not, in
  capitals or not, "Abstract", "ABSTRACT", "2. Methods", "3. RESULTS", "RESULT:" in the
  singular, "References", "Declarations", is made a heading, and the title page before the
  first is set aside as above; the audit reads the .docx's sections the same way, and says so in the report. A
  title Word numbers itself, "1. INTRODUCTION" as an item of a numbered list, is one too
  where the item holds that line alone, and its heading is titled with its name alone,
  since pandoc's count of a list's items is not always Word's; the list is split there,
  and its other items stay a list. An item with its subsections numbered straight under
  it, or with a paragraph joined to it, is not. A sentence that opens with "Results", a
  bulleted list's item, a numbered list's sentence, a table's cell and a caption beside a
  table, an indented paragraph and one beside a picture are not titles. The names are a
  closed list, the one a PDF's lines are read by: a
  "Study design" or a "2.1 Data" is text. Give the titles Word's heading styles for a
  reading that rests on no list. With neither, nothing is set aside, and the report says
  the paper was read as one text. What `init` prints counts the headings it made. A paper
  whose heading styles are only on stray lines that name no section, its authors' line or
  a note before its first typed title, or a paragraph of prose, two sentences or more,
  anywhere, is
  read the same way where its typed titles can be placed and name an Abstract and a
  Results: each styled paragraph is made a paragraph of its own words, and the report says
  why. Otherwise it is read by its styles: a subheading "Participants" in Heading 2 under
  titles typed in bold stays "## Participants".
- **An Abstract no heading names.** A run-in "Abstract:" or "Abstract." opening a paragraph
  is made a heading "Abstract" over the paragraph's other words, and in a paper with heading
  styles a paragraph whose words are "Abstract" alone, in bold or not, is made a heading, at
  the level of the next heading, and so is a title typed after it that ends it, as the audit
  reads them (above, "Abstract against Results"). `init` prints the headings it made so.
  A run-in "Keywords:" that ends the Abstract with words after it is made a heading of its
  label over the keywords, at the Abstract's level, as the audit reads it, and `init` says
  so: what stands under it up to the next heading is no Abstract's, and is often the
  Introduction, to be given its heading.
- **The typed references.** The reference list under a heading or a title in bold that
  names one is read into `literature/references.bib`: each entry of an APA journal article,
  `Smith, J. A., & Jones, B. (2020). Title. *Journal*, *12*(3), 45--67.`, or book, `Lee, C.
  (2018). *Title*. Publisher.`, whose every field is read exactly, under a Better BibTeX key,
  `smith2020`, the list's letter kept, `smith2020a`. Each citation typed as text that names
  exactly one entry by all its authors and its year, "(Smith & Jones, 2020)", "(e.g., Smith
  & Jones, 2020; Lee, 2018)" or "Smith et al. (2019)", becomes `[@smith2020]`,
  `[e.g., @smith2020; @lee2018]` or `@smith2019`. Nothing is guessed: an entry not read is
  not written, a citation that names two entries or none stays as typed, and `init` lists
  each with its line and why. A numbered list is left as typed, and so is every citation
  where `references.bib` is already there. The typed list stays in `main.md`, where G2 does
  not read its numbers; `sync-bib` writes `references.bib` again from Zotero, so import it
  there first. It keeps only the entries a citation key points to: `check` notes each entry
  the paper cites only as typed text in brackets, as exactly its names and year, which
  `sync-bib` would drop. A citation in the sentence, "Smith (2020) showed", is not read, and
  nor is any citation in a bracket with a piece not read, even where that piece is a real
  citation: "(Smith, 2020; Jones, in press)", "(Smith, 2020; Lee, 2017a,b)", "(Smith, 2020;
  Jones 2020)". An entry cited only that way is one `check` says nothing cites: listed in
  the one note on `references.bib`, since the bibliography prints only the works cited, or a
  warning of its own where the paper prints every entry. Give it its key, and delete by hand
  an entry that really is not cited, since `sync-bib` would drop them all.

Where the title page stays in the text, as when the document opens on its title in a
heading style, G14 still does not read it for abbreviations: its authors' names, units and
institutions are not reported, and nothing on it defines a short form. It ends at the first
section a paper opens on, the Abstract, the Introduction, the Methods, at a letter's
salutation, or where running prose begins, and is taken for one only where it holds an
affiliation, an e-mail address, an ORCID iD, authors with their degrees or marks, or a label
such as "Corresponding author"; where nothing marks it, the opening is read as before.

What Word's Title, Author, Date and Abstract styles hold is what pandoc reads as the
document's metadata. The title goes to `paper.yaml` unless `--title` gives another, each
name of an Author paragraph to `authors.yaml` as the paper writes it, for you to split into
given and family name, and the abstract becomes the section `# Abstract`. pandoc reads the
Abstract style only straight after the Title, Author and Date paragraphs, so a paragraph in
that style elsewhere on the title page is found by reading the document again with its
styles, and joins the section where that reading matches the first. An Author
paragraph holding several names, a comma, a number or a superscript, and the date, go into
the comment. So does the Title paragraph, as well as `paper.yaml`'s plain title, where it
holds a note, a superscript, a link or a picture: a note on the title often names the funder
or the corresponding author. Nothing else is read from how a line looks, so names typed in
capitals on the title page stay in the comment. Read it: an abstract there in no Abstract style hides its
numbers from every gate until you move it out.

A `.doc` is refused: open it in Word and save it as `.docx`. `--from` makes nothing where
`manuscript/` already holds a manuscript or the folder already has a `paper.yaml` or an
`authors.yaml`, and is refused with `--latex`.

[Back to the README](../README.md)
