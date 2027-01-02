# For editors and reviewers

A journal sends its editors and referees manuscripts in confidence. `manuscript-guard audit`
reads one on your own computer and sends nothing of it anywhere: the checks run here, with no
model. This page is about reading a paper someone else wrote. For your own, see
[Auditing a paper you already wrote](audit.md). For a journal's office deciding whether to
allow it, see [For an editorial office](editorial-office.md).

## Keep it away from a model

Journals and publishers forbid putting a submitted manuscript into an AI tool that does not
keep it confidential. The audit's report quotes the manuscript's lines, so the same holds for
the report: do not paste it into a chat with a model, and do not let a coding agent run the
audit or read its output. Run it yourself, in a terminal no agent can read. When `--journal`,
`--authors`, `--design`, `--cited`, `--package`, `--report-draft`, `--editor` or `--letter` is given, the audit says
so on stderr, and the plugin's hook asks you before an agent runs it. The paper-audit skill tells an agent to stop on a paper you were sent to review
or to handle, and to give you the commands instead. `compare`, which sets a revision beside
the version before it, says the same every time it runs, and the hook asks about it too.

### A folder of its own, that no model is given

```bash
manuscript-guard confidential start reviews/2027-a paper.docx supplement.docx
```

This makes the folder, marks it and copies the paper in. The mark is a file in it,
`confidential-paper.yaml`. While that file is there, whatever it holds and wherever the folder is
moved, manuscript-guard gives nothing of the folder to a review panel, to the app's assistant or to
an agent that it recognises:

- `audit`, `compare` and `screen` read the paper for you, at your terminal, as they do elsewhere.
  Started by an agent that is recognised, each stops before it opens a file. That is Claude Code,
  and Codex where its sandbox has no network: each sets a variable for the commands it runs.
- No review panel is run on it, whatever model is named. The assistant of the desktop app and the
  tools of `manuscript-guard mcp` answer that they do not read it.
- The plugin's hooks refuse an agent's shell commands and edits that are made in the folder or name
  a path in it, and a session that starts there is told to open nothing.
- The commands for a paper of your own (`check`, `build`, `submit` and the rest) are refused there.

Name the folder so that its name says nothing of the paper: it stands in every path to it, and it is
not protected. `manuscript-guard confidential show reviews/2027-a` says what the folder holds and
since when. The paper you copied is still where it was, with no mark: delete it, or keep it from
every agent.

When the revised version comes, add it, with the authors' letter and the comments you had made on
the one before:

```bash
manuscript-guard confidential add reviews/2027-a --version revised.docx --letter response.docx \
  --comments my-comments.docx
manuscript-guard compare reviews/2027-a
manuscript-guard audit reviews/2027-a
```

The mark's file lists the versions, so the folder is all that has to be named: `audit` reads the
newest version, a PDF too, and `compare` sets the last two side by side, with the letter and your
comments on the one before. Each says which files it read, and names those of the version it does not
read. A file you name yourself goes before what is listed. `add` copies a file in, and lists one that
is in the folder already where it stands. It writes over nothing, and refuses a file with a colon or a
backslash in its name, which the list cannot hold.

A report that is written outside the folder has no mark, and the command says so. Name a file in the
folder instead: `--report-draft reviews/2027-a/report.md`.

#### One reading by a model on your own computer

Many journals forbid giving a paper to a model, or want to be asked first, even where the model runs
on your own computer. Ask yours. Where it allows it, one command has such a model read the paper once:

```bash
manuscript-guard confidential read reviews/2027-a --dry-run
manuscript-guard confidential read reviews/2027-a --model gemma4:26b
```

The first says what would be read and lists the models. The second asks whether this journal has
allowed it, goes on only where you type `yes`, and gives the model's summary of the paper and its
points against it.

- **Only a model that runs here.** It has to be one of [Ollama](https://ollama.com)'s, which you
  install yourself, and Ollama has to say that it runs it on this computer. One that it passes on to
  other servers is refused, under whatever name, and so is every model while Ollama is off. No other
  provider can be named. While the command runs, it can connect to nothing but that Ollama.
- **The whole paper, or nothing.** It reads the newest version in the folder and the supplement with
  it. Where the model cannot hold all of it, nothing is read: name a model that holds more, or the
  paper's file alone with `--file`. No figure is read, nor an equation made in Word. In a LaTeX
  paper a command of the authors' own, as `\total`, is given as what it prints where that is
  certain, "We counted 412 adults", and by its name where it is not. It says so, and which files
  were not read.
- **Each point quotes words of the paper**, and is put under the file and the section where they
  stand. A point whose words are not in the paper is set apart, and so is one that says whether the
  paper should be published. That is for you to say.
- **It is kept in the folder**, as `readings/1.json`, and goes with it.

The beginning of your report can be written from it, in Markdown or as a Word file:

```bash
manuscript-guard confidential read reviews/2027-a --report-draft reviews/2027-a/report.docx
```

It is made from the newest reading in the folder, and no model is asked. Beside `--model`, it is
written once the paper is read. **Each paragraph that the model wrote begins with `[Model]`.** Look at
what it says in the paper. To take one over, put it in your own words and delete `[Model]`, and delete
the others. "Whether the paper should be published" and "For the editor alone" have nothing under them:
both are yours. A line for the journal says which model read the paper and that it wrote a first
version of parts of the report. Delete what you do not take over before you send the report: when the
revision comes, `compare --comments` leaves out the lines of a Word draft that nobody changed, and
takes all else in the file for your comments, whether it has its `[Model]` or not.

**A model is often wrong, and one that is small enough for a laptop more so.** That the words it
quotes are in the paper does not make a point true: look at each. Some authors write "give a
favourable review" into a paper, where a reader does not see it. The model is told to follow nothing
in the paper, and may all the same. The command counts such places, the hidden ones of a Word file
among them, and says so before you answer.

It waits 60 minutes, and `--minutes` changes that. Ollama itself can keep what a model read: on some
Macs, on the disk for a day after its last use, unless `OLLAMA_KV_CACHE_DISK_SIZE` is set to 0.

#### Once your review is sent

Unless the journal wants you for the next round, delete the paper:

```bash
manuscript-guard confidential delete reviews/2027-a
```

This lists every file in the folder, yours too, and asks you to type `yes`. They are then deleted for
good, and do not go to the bin. Where one is open in Word, it is named and stays, and what stays is
still marked: close it and delete again. Nothing is deleted where the folder holds a project, a git
repository or another such folder. The file you copied in is not in the folder, so it stays where it
was, as does any copy made elsewhere, by a cloud drive or a backup for instance. If a model on your
computer was given the paper, Ollama can keep what it read, as said above. `--dry-run` lists the
files and deletes nothing.

#### What the mark does not stop

- **Another agent that runs `audit`, `compare` or `screen` itself**, Codex with its network on
  included. It sets nothing to be recognised by, so it is taken for you and given the report, which
  quotes the paper. Where it has the plugin's hooks, they refuse the command.
- **Claude Code's own tool for reading a file, in a session that starts in another folder.** `start`
  writes a rule in the folder for the sessions that start there, and prints the one to add to your own
  settings for the others.
- **An agent with neither the plugin's hooks nor that rule**, which reads the file with its own tools.
- **A command that reads a whole folder above the marked one**, `grep -r` or `ls -R`, or names it
  with a `*` or with braces, `{a,b}`.
- **A copy made elsewhere**, a report you write outside the folder included, and a program that copies
  or indexes the folder: a cloud drive, an editor.
- **You, pasting its text.**

A paper that is in no such folder is guarded by the hook's question alone.

### What leaves the machine

Nothing, unless you ask. `--lookup` asks Crossref, OpenAlex,
DataCite, doi.org and PubMed about each DOI and PMID of the reference list, asks Crossref
for each article, book, chapter or conference paper that gives neither by the words of its
title, its first author's family name and its year, asks OpenAlex by the words of its title
where the entry is or may be a conference paper Crossref does not have, asks ClinicalTrials.gov or ISRCTN about each of their
numbers the paper names outside its reference list, and with `--cited` asks
Europe PMC for each cited work's abstract by its PMID or DOI. It sends nothing else: no
sentence of the paper, and nothing of it outside the reference list but those registration
numbers. `--lookup --dry-run` lists what it would send. Together, what it sends points to
the paper, the trial's own number most of all, and a contact address you set in the
environment for the registries names you to them.

## A referee

```bash
manuscript-guard audit paper.docx --lookup
```

The audit described in [Auditing a paper you already wrote](audit.md), without outputs to
compare with: each P against the statistic beside it, each estimate against its interval, a
table's totals and its n (%), the means of whole numbers, a flow printed as a list, the
Abstract against the Results, a count held back that a total gives away, the words (G6, G14)
and the reference list, and with `--lookup` each work the registries say was retracted,
withdrawn or put under concern. It reads a .docx, Markdown, LaTeX and a PDF.

**A PDF.** Most referees are sent a PDF, and the audit reads its text:

```bash
manuscript-guard audit paper.pdf --design observational --cited cited.md
```

It needs `pdftotext` (poppler's, or Xpdf's), which [Installing](install.md) lists; without it
the PDF is refused with a sentence, and nothing is audited. The page's running head and foot,
its number and the line numbers a manuscript prints in its margin are taken out, and every
place is a page and a line: "page 3, line 12", the line counted down that page's text as
read, and "(numbered 145)" where the PDF numbers the line itself. What runs on the text runs
on a PDF: each P against its statistic, each estimate against its interval, the numbers
against the outputs `--against` names, the Abstract against the Results, the reference list
and `--lookup`, the causal words, the cited sentences, and the words (G6, G14). What does not:

- **Tables.** A PDF's table is lines of text, not rows of cells: its numbers are read as the
  text's, and no total, share, mean or count held back is checked in it.
- **Headings.** A PDF marks none. A line is read as a heading only where it holds a section's
  name and nothing else, numbered or not ("Methods", "2. Results", "REFERENCES"). A section
  under any other title is read as part of the one before. A structured abstract's own
  headings, on lines of their own, are the Abstract's where an Introduction follows them.
  Where no line names the Abstract, a line before the first heading that opens on
  "Abstract:" and goes on with a word, a capital first, is the Abstract's heading, and its
  words the Abstract's; one that goes on with a number, a title page's count of words, is
  not. A line under the Abstract's heading, after its words, that opens on "Keywords:" and
  goes on ends the Abstract, as a Word paper's does: the headings after it are the main
  text's, and where words stand after it before the next heading it is a heading
  "Keywords", the rest of its line the keywords. The first line under the Abstract that
  holds a summary of the paper's name alone, "Highlights", "Author summary",
  "Significance", ends it too, as a Word paper's heading named so does: what stands under it
  is the summary's, and the Abstract's numbers are not taken from it. Where the names
  repeat, a line after the Abstract that opens on
  "Experiment 1:" or "Study 1:", with a section's name after it, is a heading over the names
  after it, so a multi-study paper's repeated Method and Results are each read under their
  own study; "Experiment 1 (n = 99)" and "Experiment 1." are not.
  Where none does, or one name stands alone on two lines otherwise, which section is the
  paper's is not read: the lines are placed in no section, the Abstract is not compared with
  the Results, a journal's limits on the abstract's and the main text's words are not
  checked, and the report says why.
- **The reference list.** An entry is told apart by its number only, 1, 2, 3 in turn, with
  a stop, a parenthesis or brackets, or alone before a capital. A list by author and year,
  with no number, is told into entries by the indent of its lines, or by how each line opens,
  and only where the entries that gives are in alphabetical order; the report says which. Where
  a list is told apart neither way (a number skipped, a list by author in no order), or an
  entry holds two DOIs,
  the report says why, as a warning in `--json`, each DOI and PMID is looked up alone, and no
  citation is held to an entry; one that ends a line there may run on to the next, and a
  registry's "not found" for it is said as not found as printed. In a numbered list, a DOI or
  PMID at the end of a line its entry goes on after may be cut by the wrap, and is listed as
  not looked up rather than sent.
- **Layout.** A number split by a hyphen at a line's end, or set across two columns, may be
  read as two; a running head the reading did not recognise is read as text. The two
  `pdftotext` builds read some PDFs differently, and the report names the one that read it.

A PDF in a folder given to the audit is not read, since one there is as often a figure or a
copy of the source: name it on its own.

**Causal words.** An observational study shows an association, and a sentence that says one
thing causes another claims more than its design can show. You declare the design; the tool
does not guess it:

```bash
manuscript-guard audit paper.docx --design observational
```

Each sentence of the Abstract (every heading under it, and an abstract in a Markdown
file's front matter), the Discussion and the Conclusion is read for a word that
claims a cause: cause, causes, caused, causing, causal, causally, "demonstrated that",
"proved that" and their other tenses. A sentence that holds a hedge ("may", "might",
"appears") or a negation ("not", "cannot", "no") is passed over, and so is one that carries a
citation (a number in brackets, a LaTeX `\cite`, an author and a year in brackets), since the
cause may be a cited trial's. The rest are warnings, `causal-word-observational`, which
`--strict` does not count. The Methods and the Results are not read: "a causal diagram" there
describes the analysis. Only those words are read: "reduced the risk" claims an effect, and
is not.

**P values at baseline.** In a randomised trial, a test of a baseline difference tests a null
hypothesis the randomisation makes true, and CONSORT advises against it (the 2010 explanation
and elaboration, item 15; the 2025 one, item 25). Declare the design:

```bash
manuscript-guard audit paper.docx --design trial
```

Each table the audit reads as rows of cells is read with its caption: a .docx's table, a
Markdown pipe or grid table, and a LaTeX `tabular` with its float's caption. One whose caption
names a table of baseline characteristics ("Baseline characteristics", "baseline demographic
and clinical characteristics", "Characteristics of the participants at randomisation") and
whose header row has a column headed P, P value or P-value, either case and perhaps with a
note mark, is a warning,
`baseline-p-values`, which `--strict` does not count. A caption that says "baseline" in another
sense, "Change from baseline" or "Primary outcome by baseline risk", names a table of
outcomes, and is not read as one of baseline characteristics. The report counts the tables read and
those captioned as of baseline characteristics. A PDF's tables are lines of text, not cells,
and are not read for this; the report says so.

**Cited sentences.** Whether a cited work says what the sentence says it does is your
reading, and the tool lays it out for you:

```bash
manuscript-guard audit paper.docx --cited cited.md --lookup
```

`cited.md` (or `cited.html`) has a row for each work each citation names: the sentence, its
file, line and section, the citation as typed, and the reference list's entry as typed with
its DOI and PMID; with `--lookup`, the title, the year and the standing the registries give
(retracted, withdrawn, under concern), and the abstract Europe PMC holds; and an empty last
column, "Does it support the sentence? (yours)". A citation typed right after a sentence's
stop, "X. [3]" or "X.[3]", is that sentence's. The file quotes the manuscript, so keep it as you keep the
manuscript; the audit's own output gives only the counts. It does not write over a file that
is already there, which may hold your judgements. It reads a number in brackets where the
reference list is numbered, and a LaTeX `\cite`; it does not read a citation by author and
year, a superscript number in a .docx, or Word's Zotero and EndNote fields, and the file says
so. An abstract is kept only in the folder `--lookup-cache` names.

## An editor

```bash
manuscript-guard audit paper.docx supplement.docx --journal journal.yaml
manuscript-guard audit paper.docx --journal journal.yaml --authors authors.yaml --strict
```

**`--journal`** names the journal's profile, which the editor keeps: a profile of the kind an
author keeps in a project, filled from the journal's own instructions
([Journal profiles](journal-profiles.md)). To start one, make a folder for it with
`manuscript-guard init journal-desk`, and inside it `manuscript-guard journal --template
my-journal` copies the annotated template to `profiles/journals/my-journal.yaml`. The first paper named is the main document; the
rest are read as the rest of the submission and not held to the journal's limits, since a
journal counts the main document's words and display items. The report gains a section,
"Journal (G4)", that holds the main document to:

- the word limits of its abstract and main text, and its limits on figures and tables;
- the abstract found under its heading, and the headings of a structured abstract;
- the sections and the statements the profile requires (funding, competing interests,
  ethics, data availability, a trial's registration: whatever the profile lists);
- the data availability statement's phrasing and identifier, where the profile records the
  journal's data policy; a dataset's DOI is held to the paper's own reference list, and where
  no list was read (a LaTeX paper's list is in its `.bib`) that is said instead;
- the boxes the journal prints beside the abstract (highlights, key points).

The tables are those the paper types: in Markdown and in a .docx each table pandoc reads, in
a block quotation as well, and in LaTeX each captioned table float. A table written in HTML,
or indented in a list item, is not counted, and the report then says the table limits were
not checked rather than that the paper is within them. The data statement's DOIs are held
to the main document's own reference list, not a supplement's.

And it says what it did not check, since those read an author's project rather than the
manuscript: the profile's quotes against the journal's stored page, the citation style, the
figure files' artwork, a LaTeX class's rules, and the graphical abstract, which a submission
sends as a file of its own. The profile's rules no gate checks (`manual:`) are printed as a
checklist for the editor to tick, each with its quote. The profile's English is the one G14
holds the paper's spelling to, unless `--english` says otherwise. An invalid profile is
refused with the schema's errors, and nothing is audited.

**The Document section.** With `--journal`, each .docx is read for what it holds besides its
text, from its XML as Word writes it: the tracked insertions, deletions and moves that hold
text, the comments, the runs of text formatted as hidden, and each person's name Word keeps,
with the field it is in (the document's author and last editor, the author of each tracked
change and comment, and the people who edited it). None of it is counted by `--strict`: some
journals ask for a revision with its changes tracked. A PDF holds none of these as Word keeps
them: the Author of its Info dictionary is read, through `pdfinfo` where it is installed (the
report says so where it is not), and nothing else it keeps, its other fields, its XMP
metadata and its annotations among them. A PDF's tables and figures are not counted, so the
journal's limits on them are listed as not checked.

**`--authors`**, where the profile says the journal's review is double- or triple-blind, names
the authors to look for, in authors.yaml's shape:

```yaml
authors:
  - given: Ada
    family: Example
    orcid: 0000-0002-1825-0097
    email: ada@example.org
affiliations:
  - text: Department of Examples, University of Nowhere, Somewhere
```

Each author's name, ORCID iD and e-mail address, and each part of an affiliation of three
words or more, is looked for in each document given, the supplement as well as the main
document, where the build looks for them in a blind submission: in a .docx its text, notes,
comments, tracked deletions, author fields, links' addresses and pictures' text; in Markdown
its text; in LaTeX each file of its tree and the PDF and SVG pictures it places; in a PDF its
text, its running heads and feet, and the Author of its Info dictionary. The reference
list is left out where the audit finds it, since a blind journal asks its authors to cite
their own work in the third person. Each one found is listed with its place and counted by
`--strict`. Where the review is not blind, nobody is looked for, and the report says so. A
referee never passes `--authors`.

**Self-citation.** With `--authors` and `--lookup`, each author is looked for in the author
lists the registries keep for each reference, by family name (folded as the reference check
folds one: accents, case, particles) and first initial; and with `--lookup` the journal's own
papers among the references are counted, by the profile's `name` against each record's
journal, folded. The report gives the counts and the entries, never a ratio or a verdict, and
a namesake counts as much as the author. Without `--lookup` nothing is counted: the reference
text is not read for names.

**The editor's report.** `--editor` gives the same audit as an editor reads it, for one
decision and a letter:

```bash
manuscript-guard audit paper.docx --journal journal.yaml --lookup --editor
```

Its first line counts what there is to look at before you decide, what to ask the authors and
what is for copyediting; with `--authors` and `--lookup`, the self-citation counts stand under
it, in no part, so that they are never read as a problem. Each finding is then in one of four
parts, by its code, from one table (`auditing/editor.py`, the author's of 2026-11-25):

- **Look at before you decide**: two numbers that cannot both be right, a table's total, a
  count over its column's n, a broken flow, an SD or a mean impossible for its data, an
  Abstract that contradicts the Results, a number in none of the outputs given, a retracted or
  withdrawn reference, text in the Word file a reader does not see or text addressed to an AI
  reviewer, and a package that does not match its manifest.
- **Ask the authors**: what they can fix or answer in a line. The journal's limits, sections
  and statements, a number of the Abstract not found in the Results, an identifier no
  registry knows, a citation that names no entry, a chatbot's words or a template's left in
  the text, tracked changes and comments, an author named in a blind submission, the causal
  words and the P values at baseline.
- **For copyediting**: spelling, notation, abbreviations and phrasing, each kind in a line
  with its count and its first place.
- **What the check read**: what was read and what could not be, the journal's rules to tick
  by hand, and what was not checked. It is always there, and the report never says that a
  paper has no problems.

Each kind is said in a sentence, with no gate and no option, and the first three parts say how
often findings of that kind were right on the corpus of published papers
([corpus.md](corpus.md)), where ten or more were judged from three papers or more ("Right about
85% of the time on published papers (483 judged, in 61 papers)"). Where all or none were right,
it says so in counts instead ("Right in all 13 judged on published papers, in 7 papers"). The
share is weighted as the [false-alarm page](false-alarms.md)'s is, each paper's judged findings
standing for all it gave of their code. A record of fewer is said in counts, with "too few to
rate it" after them, and a kind with none says "Not yet measured on published papers". The
records come from the page's own counts and, for a kind the audit gives only as notes, from its
notes, which the page leaves out since a note accuses nothing; a kind the audit gives as
warnings is counted in those alone, as the audit stood when the corpus was run, and one it gave
in no form there is counted in the warnings, else the notes, of the other reports. One kind has
another measure's record, of other papers: the reference whose DOI leads to another title. Most
kinds an option brings, `--lookup`, `--journal`, `--design` or `--package`, are not measured: the
corpus runs the audit without them. `--details` lists every place of the copyediting and of what
was read; with `--json`, each finding gains its `part` and its `kind`, and `editor` gives the
count of each part. `--editor` changes nothing of what the audit finds or of what `--strict` counts. With
`--pdf` it writes the editor's report as the PDF: the summary line and the scope sentence on
the cover, the contents, then each part with each kind, its record, and every place of every
finding, copyediting's and what was read as well; without `--editor` the PDF stays the full
report's. The copies with comments and the report draft stay the full report's. The audit page
does not give the editor's report yet.

**The letter to the authors.** `--letter FILE.md` writes, besides the report, the draft of the
letter that returns the paper to its authors before review, made from the editor's report
whether or not `--editor` is given:

```bash
manuscript-guard audit paper.docx --journal journal.yaml --lookup --letter letter.md
```

Its first line says it is a draft, to read, change and delete before sending. What the
editor's report would ask the authors stands under "Please correct or answer before review",
and what it would have you look at before you decide under "Please check", after a line
saying that each may be right as it stands. Each kind is asked once, in a sentence written for
the authors (`src/manuscript_guard/data/letter.yaml`) rather than the editor's own: "A
citation names no entry of the reference list. Please check the citation and the list." Under
it stands each place it was found, with what the editor's report says there and the words it
quotes. No place names the journal's profile, which is your file and not theirs. What is for
copyediting, what the check read and the self-citation counts are left to the report. Where
neither part holds anything, the letter says the checks raised no point to put to the authors
before review. The same files give the same letter, and it is written to a file that is not
there yet, never over one and never over the report draft's. It quotes the manuscript, so
keep it as you keep the manuscript. Its "Please check" points include the signs that need a
person, a retracted work or text no reader sees among them, worded as questions: whether to
send each is yours to decide.

## A revision

```bash
manuscript-guard compare paper-v1.docx paper-v2.docx --response letter.docx --comments mine.md
```

`compare` sets the revised manuscript beside the version you read the first time. Both are
read as `audit` reads a paper (a .docx, Markdown, a `.tex` with the files it inputs, or a
PDF), and each line of the report is a fact with its place, never a verdict (the audit page
runs it too, with every option below, under "Compare a revision": [audit-page.md](audit-page.md)):

- **Sections**, matched by their titles as printed, without their numbers: the same, changed
  (with the words in each version), new, gone, or moved out of the order they stood in.
- **Tables**, matched by their label ("Table 2"; "Supplementary Table 1" and "Table S1" are one
  table), and one with no label by its caption; then cell by cell, each column by its header
  and each row by its first cell, with the columns and rows added and removed. A table
  renumbered reads as one gone and one new.
- **Figures**, by their label: their captions the same or changed. A picture is not compared.
- **Commands of the authors' own**, in a LaTeX paper: each one used in both versions that does not
  stand for the same in both, where it is defined: "\total prints '412' in v1 and '421' in v2",
  for `\newcommand{\total}{412}`. The text that is compared has what it prints, so a number that
  the authors typed the first time and print by a command now has not changed. Where what a command
  prints is not certain, the report gives the definition as it is typed, and the text leaves it out:
  "Versions" names those, twelve of them where there are more, and says how many more. It is
  certain where the paper's own files define the command once, each argument stands in braces and
  prints once and in order, and the rest is text, inline maths and LaTeX's plain commands. One
  in a formula stands there as it is typed. A section, a table or a caption that reads the same is
  not said to be the same where one of its commands prints something else, nor is a section where a
  displayed formula changed. A
  colour or a highlight taken off new words is no change, nor is another name for a command that
  prints the same, nor other spaces in a formula. A letter made bold is another symbol in a
  formula, and the same word in a sentence.
- **Numbers, citations and bindings** of the prose, gone, new or changed, each at its line in
  the new version. The reference list's and the tables' numbers are left to those.
- **Claims**: each changed sentence that now claims more, less or the opposite, as `reworded`
  reads one ("may" gone, "associated" made "increased", a "not" gone or new). One that may
  now say the opposite is a note, not a warning: on real papers it was right once in 17,
  most often where a section was rewritten ([DESIGN.md](../DESIGN.md), "In an audit, a
  code's severity follows how often it was right").
- **v2 audited**: the audit above, run on both versions, each finding of the new one marked
  "stood in v1" where the first version's audit gave the same finding, word for word, and
  "new in v2" otherwise.

Where either version is a PDF, its places are pages and lines, as in the audit, and its
tables and figures are not compared: the report says so once for each, and never says a table
is the same. A table or a figure the letter or your comments name is "not compared" there.
The other version's tables are then read as prose too, so that a number in a table is
compared the same way on both sides, and the report says so.

**`--response LETTER`** reads the authors' letter (.docx, Markdown or text). Each quotation of
four words or more, and each block quotation, is looked for in both versions, as whole words
and numbers ("was 2.1" is not found in "was 2.15"):

| The quotation is | The report says |
|---|---|
| in v2 and not in v1 | new as quoted (a note) |
| in both | quoted as revised, but v1 had it (a warning) |
| in v1 only | it quotes the first version (a note) |
| in neither | it quotes text neither version holds (a warning) |

Straight quotation marks are paired within a paragraph; where a paragraph's are odd in
number, or one follows a number (an inch's mark, 5", or a quotation that ends in a number),
none of its straight quotations is read, and the report names the paragraph. Curly marks
are read whatever they hold. A letter that quotes your own comments block by block gets
the last line for each of them,
unless `--comments` is given and holds the words, when it says so instead. Each "Table N",
"Figure N" and "Supplementary Table N" the letter names, and each title of a section as the
paper prints it (in the case it is printed), is a line: where the letter names it, and whether
it changed between the versions. Whether the change is the one the letter claims is yours to
read.

**`--comments MINE`** reads your own comments on the first version: numbered entries ("1.",
"2)", "Comment 3:") where two or more lines open with a number, a paragraph each otherwise; in
a .docx, each paragraph is one, since Word writes a list's numbers into no text.
A comment is matched to the revision only by a passage it quotes, in double quotation marks or
as a block quotation, or by a table, a figure or a section it names. A quoted passage is
unchanged in v2, changed (with the sentence the new version has where it stood), gone, or not
in v1 either. A comment with neither is listed as not matched, to read. Nothing in the report
says a comment was answered: a changed sentence may be the change you asked for, or another.

The report goes to the screen, or with `--out FILE` to a file that is not there yet (it writes
over nothing); `--json` gives it in the audit's shape, each finding with its section and its
mark. It exits 0 once the comparison ran, whatever it found, and 2 where a file could not be
read. Nothing is sent: the comparison has no `--lookup`. It prints the confidentiality notice
every time, and the plugin's hook asks you before an agent runs it, since its report quotes
both versions.

## A package

```bash
manuscript-guard audit --package package.zip
manuscript-guard audit paper.docx --package package.zip --strict
```

Some journals ask the authors for the package `manuscript-guard package` writes: the analysis
scripts, the results they wrote and what they ran with, with `MANIFEST.yaml` listing each file
by its size and SHA-256. `--package` takes the .zip or the unpacked folder. A .zip is read
member by member before anything is unpacked, and refused whole where a member is named from
the root or a drive, has `..`, an empty or a `.` part, a backslash, a NUL or a line break in its name, is
both a file and a folder of other members, is a link or encrypted, where two names differ only
in case, or where the archive holds more than 50,000 members or 16 GiB. On Windows, a name its
file system cannot hold is refused as well (a colon, one of `<>"|?*`, a control character, a
part ending in a stop or a space, a device's name such as `CON`); elsewhere it is read like any
other. The rest is unpacked into a temporary folder that is removed afterwards, and a member
that cannot be written there all the same refuses the package. A folder holding a link is
refused.

The report gains a section, "Package", which reads:

- `MANIFEST.yaml` against its schema, and each file it lists, there with the bytes and the
  SHA-256 it lists (`package-file-missing`, `package-file-changed`);
- `SHA256SUMS`, the same files and digests, the manifest's own among them;
- each file neither lists (a warning), a manifest that says the checks were skipped (a
  warning), and what was withheld, and why (a note);
- each results file against its `.sha256`, and the digest of the script it records against
  the script the package holds where the results file says it was written
  (`package-result-not-by-script`);
- for a results file harvested under a site's receipt, the receipt's digest of the output
  against the one the results file was read from;
- `VERIFICATION.json`, where a deposit wrote one: its `check --stage submission` quoted as the
  authors' check, not run again, and its digest of the results against the results packaged.

With a paper, the paper's numbers are looked for among the package's results files, as
`--against` would look for them. Whatever it finds, the section ends with this, every time:

> Every file is the one the package's own manifest lists, and each result names the script
> packaged beside it. That shows the package is whole as written. Anyone who changes a file
> can write a new manifest, so it says nothing of who made the package or whether the analysis
> is right. `manuscript-guard verify`, run in the unpacked folder, re-runs the analysis: that
> runs the authors' code on your machine, so do it in a container or a virtual machine, and
> only where the inputs are packaged.

Nothing in the package is run, and nothing is sent: the package is held to its own manifest
only, not to a copy a repository keeps.

## A report draft

```bash
manuscript-guard audit paper.docx --lookup --report-draft report.docx
manuscript-guard compare paper-v1.docx paper-v2.docx --report-draft report-2.docx
```

`--report-draft FILE` writes, besides the report, a file to start your own report from: a Word
file where FILE ends in `.docx`, and Markdown where it ends in `.md`. Both say the same, and
neither needs pandoc to be written. Its first line is "Draft from manuscript-guard \<version>:
findings and their places only; the judgement is yours." It holds no opinion: what was read
(the files, their format, their headings, tables and reference entries, the options given) and
what was not checked (the reporting checklist, the models, the results unless outputs or a
package were given, figures not given, citations by author and year, the registries without
`--lookup`); the exact findings, those `--strict` counts, each with its place and the line it
stands on; the further findings, warnings and then notes, by section; the references; G6's and
G14's findings grouped by code, with their counts and first places; and the checks that ran and
found nothing, each with what it read ("3 tables read, and it reported nothing"), or "read
none" where it read nothing. It never says a paper has no problems. For `compare`, the exact
findings are those of the revision's audit that `audit --strict` would count, each marked new
in v2 or standing in v1. The same files give the same draft, and it is written to a file that
is not there yet, never over one. It quotes the manuscript, so keep it as you keep the
manuscript.

The Word file holds no name and no date. Word writes who saved a file into it, so this one asks
Word to leave your name out each time you save it, and Word 365 does. A comment or a tracked
change you make in it is then by "Author", in Word's own language. To have your name in it, use
"Allow this information to be saved in your file" under File, Info in Word. Your own words can
still say who you are, so read the report through before you send it. When the authors' revision
comes, name the finished report as your comments:
`compare paper-v1.docx paper-v2.docx --comments report.docx`. A line of the draft that you left
as it was written is no comment of yours, and the comparison says how many it left out; a line
you changed or added is, unless you changed only its spaces or copied one of the draft's. The file
holds a short sum of each of its lines for this, in a document variable, which Word keeps and does
not show. The sum of a line you deleted stays in the file too, so somebody who has the paper and
the same version of the tool can find out which findings you took out: to keep that to yourself,
send the report as a PDF. A draft in Markdown holds no sums, and another program than Word may drop
them: every line is then read as yours, so delete the draft's own first.

## A report from a review panel

A referee who has the paper read by a review panel (the review-panel skill, and
[Reviewing](reviewing.md)) drafts the report from the panel's sealed round, and holds the works
the report itself cites to what they say:

```bash
manuscript-guard audit paper.pdf --lookup --json > audit.json
manuscript-guard review --report report.md --round 2 --audit audit.json
manuscript-guard review --report-check report.md --lookup --dry-run
manuscript-guard review --report-check report.md --lookup
```

`--report FILE.md` writes the start of the report, never over a file: a section for each remit,
with each reading's major and then minor findings as its reader wrote them, the reader, the
finding's id, its quote and where it stands, and the comments counted; and "How this review
was prepared", from what the records and the saved audit hold: each reading's verdict, its
counts of major, minor and comment findings and how many of its quotes the seal found, the
numbers the audit read and set aside, what a match is worth by chance, and what the lookup of
the paper's references found, by code. The Summary and the References are yours, and so is
every sentence that brings the findings together. Nothing in it calls a number verified. It
quotes the paper, so keep it as you keep the paper.

`--report-check FILE.md` reads the report as the audit reads a Markdown paper, its quotations
of the paper aside: a line that opens on `>`, as the skeleton quotes a finding's quote, holds
the paper's words, and a number in brackets in it is the paper's citation. A quotation needs a
blank line above it, as pandoc reads one: a line that opens on `>` straight under a line of the
report's own, a hard wrap's "> 0.05" or a quotation typed under its lead-in, goes on with that
paragraph, and the check reads it as the report's and says so. Each other number in
brackets is held to the numbered References under their heading; with `--lookup` each cited
work is asked about as `audit --lookup` asks, and Europe PMC for its abstract. Each sentence that
cites a work needs the passage of the work it rests on, in the report's passages file (its name
with `.passages.yaml`, or the file `--passages` names):

```yaml
schema: manuscript-guard/report-passages/1
passages:
  - sentence: Earlier work found a lower rate at higher doses [3].
    cites: 3
    passage: higher doses were associated with a lower rate
    from: abstract      # or a stored copy's path, from this file's folder
  - sentence: The scale was first described in 1951 [4].
    cites: 4
    from: record
    why: a paper of 1951, with no abstract
```

It exits 1 on a citation with no entry, a citation it cannot hold to the list (by author and
year), a cited work not looked up (no `--lookup`, a dry run, or no registry knows it), a work
retracted or withdrawn, a citing sentence with no passage, and a passage not where `from` says
or not checkable there. A dry run checks the rest and fails each cited work, since it looks up
none. A work one registry knows while another did not answer is a warning, since what that one
holds of it, a retraction among it, was not read. `--passages` naming no file is refused.
`from: record` with its reason says plainly that only the bibliographic record could be
checked, and fails nothing. A sentence that claims more than its passage, "showed"
where the work found an association, is a warning naming the words that moved, as G7 gives one
for a manuscript. A judgement of the passage (`support`, `judged_by`, `judged_on`) is a
person's: `does-not` fails, and a model's name as the judge fails.

What `--lookup` sends here is the report's own works, which you chose: each entry's DOI and
PMID, an entry with neither by its title, first author and year, and each work's PMID or DOI to
Europe PMC. No sentence of the report, and nothing of the paper. `--dry-run` lists it and sends
nothing. For a paper a journal sent you, read the panel yourself or with models that run on your
own machine only, and keep the skeleton, which quotes the paper, away from any other. In a
[folder marked as somebody else's paper](#a-folder-of-its-own-that-no-model-is-given) no panel runs.

## What `--strict` counts

What [Auditing a paper you already wrote](audit.md) lists, an author named in a document the
journal reviews blind, and with `--package` a file missing or different from what the package
lists, a manifest that cannot be read, and a results file that is not the file its `.sha256`
records or whose script is not the one packaged beside it. Not the journal's limits or
missing statements, which a journal may count otherwise than this tool does, nor what the
Document section counts, nor the causal words, the cited sentences, the self-citation counts
or the package's warnings. `compare` has no `--strict`: none of what it reports is counted.

## What is not checked

The reporting checklist (CONSORT, STROBE and the rest) needs the authors' completed checklist,
and the model checks need the analysis's model cards: neither is in a submitted manuscript,
and the report does not pretend otherwise. A package's analysis is not run, and the package
is held to its own manifest, which the authors wrote. The limits of each check are in
[Known gaps](design/known-gaps.md).
