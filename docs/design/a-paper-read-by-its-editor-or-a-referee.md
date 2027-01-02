# A paper read by its editor or a referee

A journal sends its editors and referees manuscripts in confidence, and the publishers'
policies forbid putting one into an AI tool that does not keep it confidential. So the layer
for them is `audit` with reader options, which runs on the reader's machine with no model and
sends nothing unless asked (`--lookup` sends the reference list's DOIs and PMIDs), and no
skill reads the paper: the paper-audit skill tells an agent to stop on a paper the person
was sent to review or to handle, and to give them the commands (Basile, 2026-10-29, the
decisions of the editor and referee layer). The audit's report quotes the manuscript, so with
`--journal` or `--authors` (`auditing.READER_FLAGS`) the audit says on stderr that the report
is not to reach a model, and the shell guard asks the person before an agent runs it
(`hooks._reads_in_confidence`, read as the other asks are, in one invocation of the tool; a
tool that cannot ask refuses it).

**`--journal PROFILE`** is the editor's: the journal's profile, which the editor keeps, held to
the first paper named, the main document; every other paper is the rest of the submission,
named and not held to the limits. The paper is staged in a project made for it, as G6 and G14
are (`auditing.gates._stage`), with the profile copied in as its target journal, and G4 runs
there with `check_journal(records=False)`: the profile's age, the limits, the abstract found
and structured, the required sections and statements, and the data statement held to the
profile's data policy, its DOIs to the main document's own reference list as the audit's
census reads it, not a supplement's (round 2 of #478) (`check_data_statement(cited=...,
from_project=False)`), not to a references.bib the paper does not have, and not said cited or
not where no list was read (a LaTeX paper's `.bib`; round 1 of #478); and the boxes
(`check_boxes`, at the submission stage). The limits count the tables the paper types
itself, which `measure` does not, since it counts a table binding and an audited paper has
none: in Markdown and a converted .docx the four kinds of table pandoc reads, at the margin
or in a block quotation (`text.tables.count_tables`), and in LaTeX the captioned floats, as
before (round 1 of #478: six tables passed a limit of three). A table written in HTML, or a
table's rule seen and not read, one indented in a list item, puts the table limits under
"Not checked here", and the section then never says the paper is within every limit (round
2). What reads a project's records is not
run, and each is named under "Not checked here" (`gates.journal.FROM_RECORDS`, and the
graphical abstract): the quotes against the stored page, the corresponding author's sign-off
of the rules no gate checks, the CSL style, the figure files, the LaTeX class, and the
English paper.yaml declares. The profile's English is passed to G14 as `--english` would be,
unless `--english` is given, so the paper's spelling is held to the journal's. The rules no
gate checks are printed as a checklist with their quotes. An invalid profile refuses the
audit, exit 2, with the schema's errors. On a real project, `check_journal` runs as before:
`records` and `cited` change nothing where they are not given.

**The Document section** (`auditing.document`) reads each .docx given, when a reader option
is, from its XML exactly: each `w:ins` and `w:del` that holds text, each move once by the
named range it went to (Word 365 wraps each paragraph of a move in a `w:moveTo` of its own,
seen 2026-10-29), each comment,
each run whose own properties hide it, and each name in `dc:creator`, `cp:lastModifiedBy`, a
`w:author` and `word/people.xml`, with its field. A warning where there is any, and never
counted: some journals ask for a revision with its changes tracked (decision 8).

**`--authors FILE`** goes with `--journal`, whose profile says whether the review is blind.
Where it is double or triple, the build's blinding check is run on each document given, the
supplement as well as the main document, as it was sent (`auditing.journal.look_for_authors`
through `build.blinding`'s `docx_places`, `latex_places`, `deleted_text` and `found_in`), on a
Markdown paper's text, and on a LaTeX paper's tree and the pictures it places with
`\includegraphics`, not every picture in its folder (round 1 of #478). The reference list is
left out where the audit finds it (`audit.read_paper`, a LaTeX `thebibliography`): a blind
journal asks its authors to cite their own work in the third person, and the build's rule, a
paragraph styled "Bibliography", missed a list typed in Normal or EndNote's style and a
Markdown list (round 1 of #478). Each author named is counted by `--strict`, the one new
finding that is (decision 8: an exact fact, where the G4 limits are
not, since journals count words otherwise). The file is authors.yaml's shape, each author with
a given and a family name; the full schema of a project's authors.yaml is not asked of it.

Not offered, and why: a reporting checklist on a bare manuscript (G5 reads the authors'
completion file, and reading a manuscript for an item's presence is a heuristic), the model
checks (G15 reads model cards), reviewer suggestions (they would send the unpublished paper's
authors and topic to a registry, and a registry's author disambiguation would make "no
co-authorship found" a false assurance), and flags of predatory journals (no exact
authority). Later pull requests of the layer add `compare` for a revision, a package checked
against its own manifest, a report draft, and PDF manuscripts.

## What is claimed and what is cited (2026-10-30)

Three more readings for the reader who did not write the paper, each a reader option
(`READER_FLAGS`, so the notice and the hook cover them), none counted by `--strict`
(decision 8).

**`--design observational`** (`auditing.causal`). The reader declares the design; nothing
guesses it. Each sentence of the Abstract, the Discussion and the Conclusion is read for a
word of the causation rung of the claim ladder (`data/claim_strength.yaml`), that rung only
(decision 6): "reduced the risk" is the effect rung, which every descriptive "the incidence
increased" would set off. A sentence holding a hedge or a negation of the ladder's lists is
passed over, and so is one that carries a citation, since "X causes Y [12]" may cite a
trial. The rest warn, `causal-word-observational`. The Methods, the Results, the
Introduction and every other part are not read. Where a sentence stands is read as the
Abstract against Results reads it, each file by its own headings (`auditing.sentences.
placing`, the outermost heading that names a part deciding, a heading over the opening of
the paper naming none, `names_discussion` added beside `names_conclusion`). A heading that
names the Abstract always names it, whatever stands under it, as G8's `Walk` reads it, and
so does a "Summary" with a heading of a structured abstract under it (Background, Methods,
Findings, Interpretation and their like), as the Lancet titles one: every heading under
either is the Abstract's (round 1 of #482: an Abstract over a Background was read as a title
over the paper, and its Results were not read). A Markdown file's front matter is no body
text; its abstract, where it is a plain string, is read as the Abstract at its key's line,
and one that is a list or a mapping is said not to be read. A LaTeX file's
lines are placed through its printed view, a place in a part kept over one in none where
two printed lines share a `.tex` line, so the Abstract's last sentence on the line of
`\end{abstract}` stays the Abstract's. A sentence is cut as `claims` cuts one, on a
Markdown file as pandoc prints it (`claims.readable`), on a Word document's text with each
paragraph a block, and on a LaTeX file's printed view with each heading's command and the end
of its title as cuts. `claims` ends a sentence at a stop and a space, so a citation typed
directly after the stop, `.[3]`, `.[3-5]`, `.\cite{a}` or `.~\cite{a}`, read on into the next
sentence, which then passed as cited (round 1 of #482): there the sentence ends after the
citation, or the last of several typed together, unless the next word is in lower case
(`View._stop_cuts`). `claims` itself is unchanged, so `reworded` and `communicate` read as
before. Citations typed together with only spaces, ties or punctuation between, `[3] [4]`,
`[3]~[4]`, are one run, and the lower-case rule is the run's. An abbreviation's stop, "Smith
et al. [3] showed", "e.g. [4]", "cf.", "i.e.", "vs.", "Fig.", "ref.", ends no sentence
before a citation: the citation and the words after it stay with the sentence they are in;
and a citation typed after another stop is given to the sentence before only where the word
after it begins a sentence, in a capital or a figure (round 2 of #482). Headings are no
sentences of their part, nor are a Word document's footnotes and endnotes, which are read
after its body and placed in no part. A `\nocite` cites nothing in a sentence, and a
citation by author and year inside a comment is not read. The rows and the warnings follow
the files in the order given, a front matter's abstract before its body.

**`--cited FILE`** (`auditing.cited`). A row for each work each citation names: a number in
brackets held by number to a numbered list as G7's census holds it (`references.marker_spans`,
beside `markers_in`), and a LaTeX `\cite` and its kin held by key to the `thebibliography`;
the sentence, its line and section, the citation as typed, the entry as typed with its DOI
and PMID; with `--lookup` the registries' title, year and standing (`Looked.answers`, kept
beside what G7 already asked) and Europe PMC's abstract (decision 7), asked by the PMID, else
the DOI, through `lookup.search.europepmc_work`, the client `search` already uses, and kept
only under `--lookup-cache`; and an empty last column. A citation typed right after a
sentence's stop, on its line or the next with no blank line between, and in a Word document in
its paragraph, is that sentence's (`View._after_a_stop`); a heading has no stop. A citation by
author and year and a pandoc key are counted and not listed. The file is Markdown or HTML by
its suffix, never one already there (it may hold the referee's judgements), and stdout gives
counts only, since the file quotes the manuscript.

**Self-citation** (`auditing.selfcite`), with `--journal` and `--authors` or `--lookup`. For
each author, the references whose Crossref or PubMed record, or OpenAlex's of a conference paper
it found by its title with no DOI, lists a person of the same family
name, folded as G7 folds one (`gates.authors.same`), and the same first initial; and the
references whose record's journal is the profile's `name`, both folded (case, accents,
punctuation, "&", a leading "The"). Counts and the entries, never a ratio or a verdict. With
`--authors` and no `--lookup`, "not counted": the reference text is not read for names.

## A package held to its own manifest, and the report draft (2026-10-30)

**`--package PKG.zip|DIR`** (`auditing.package`, opened by `auditing.unpack`) reads the
package `manuscript-guard package` writes, which some journals ask authors for. The paper is
optional with it: alone, the package is read and nothing else. A .zip is opened as an untrusted
archive: every member is read from its central directory first, and the whole is refused,
nothing unpacked, on every system, where a member is named from the root or a drive (`/x`,
`C:x`), has `..`, an empty or a `.` part, a backslash, a NUL or a line break (any
`str.splitlines()` ends a line at, so that no name splits a line of SHA256SUMS) in its name, is both a file and
a folder of other members, is a symbolic link or encrypted, or shares its name with another
but for case, or where the archive holds more than 50,000 members or 16 GiB unpacked. A
backslash is refused everywhere though it is a plain character to POSIX: Windows reads it as a
separator, and so does `package`'s own reading of a path on any system (`plan.inside`), so one
name would be two paths. On Windows only, a name its file system cannot hold is refused too: a
colon, one of `<>"|?*`, a control character, a part ending in a stop or a space, a part kept
for a device (`COM¹` and spaces before the stop included, as Python's own reserved-name check
has them). Elsewhere those names are files like any other: a Linux project's `analysis/aux.R`
packages, and was refused on Linux (round 2 of #487). The members are then written into a new
temporary folder, each no larger than its entry says, a member the file system cannot hold all
the same refusing the package with a sentence (round 1 found one ending in an unexpected
error), and the folder is removed when the audit ends. A folder is
read where it is, and refused where it holds a link or a junction. The manifest is found at the
top or in the one folder there, as `package` zips it.

What is read: `MANIFEST.yaml` against its schema (`contracts/schemas/package.schema.json`,
which the writer's output is tested against); each file it lists, by its size and SHA-256; each
line of `SHA256SUMS`, its digest against the file and the manifest's, the manifest's own line
among them; the files neither lists; `checks: SKIPPED`; the withheld list, as notes; each
`results/*.json` (the folder the packaged `paper.yaml` names) against its `.sha256`, and its
`generated_by_sha256` against the script at `generated_by` in the package, by
`digests.source_digest_matches`, line endings left out as G1 leaves them; a harvested results
file's receipt, where the package holds it, by its digest and by the output digest of the run
its key names; and `VERIFICATION.json`, its `check` quoted as the authors' and its
`results_sha256` against `assurance.results_digest` of the packaged results. Its digests of the
manuscript and of the title page are of the authors' project, which a package need not hold,
and are said not to be recomputed. With a paper, the packaged results files are given to the
audit as `--against` would give them, beside any `--against` names.

`--strict` counts (decision 8): a listed file missing or with other bytes, a manifest that
cannot be read or is not of the schema (the check did not happen, as an unreadable paper does
not), a results file whose bytes are not those its `.sha256` records, and one whose script is
not the one packaged beside it. A script not in the package, a results file with no `.sha256`
or no digest of its script, an unlisted file, a missing `SHA256SUMS`, a skipped check and a
receipt or a `VERIFICATION.json` that disagrees are warnings: each may have a reason the
package states (a withheld file), and decision 8 names only the first kinds. The section ends,
every time, with the wording the design gave (`package.WORDING`): whole as written, nothing of
who made it, and `verify` runs the authors' code, in a container or a virtual machine, only
where the inputs are packaged. `verify` is never run, and nothing is sent: Zenodo's own
checksums by DOI are a later step (decision 11).

**`--report-draft FILE`** (`auditing.draft`), on `audit` and on `compare`, writes the
findings as the start of the reader's report. It is a function of the report: no clock, no
opinion, the same bytes from the same files. Its first line is `draft.FIRST`; then what was
read (the files and their format, the headings, tables, reference entries and numbers the
audit read, counted in `AuditReport.read`, the options given, files by their names) and what
was not checked (the reporting checklist, the models, the results without outputs, figures not
given, author-year citations, the registries without `--lookup`, the Abstract where it was not
compared, the journal's rules read from a project, and a package's analysis; a PDF's tables
join them with the PDF reader); the exact findings,
the items `--strict` counts, each with its place and context; the further findings, warnings
then notes, by section; the references (the census, G7's findings and standing, the
cited-sentences file and the self-citation counts); G6 and G14 grouped by gate, code and
severity, with their count and first three places; and the checks that ran and reported
nothing, each with what it read, "read none" where that was nothing. A check with any item is
left out of that last part, so it never says a paper is clean. For `compare`, the exact
findings are the items of v2's audit that `audit --strict` would count (`Comparison.exact`),
with their marks; the differences are the further findings, a part's "same" left out. The
file must end in `.md` or `.docx`, must not exist and must not be a file the command reads, and
is opened with mode "x". Both options are reader options (`READER_FLAGS`): the notice prints and
the hook asks.

**The draft as a Word file** (2026-12-30; `auditing.draft_word`). A referee who does not use
Markdown finishes the report in Word, so `.docx` is a second ending of the same option. The draft
is a list of paragraphs (`draft.Block`), and the Markdown and the Word file are both written from
it: the two say the same, and a part added to the draft is in both. The writer is the package's
own and asks no pandoc, since a referee may have none and the browser has none; the response
letter (`build.response`) goes through pandoc, because its answers are Markdown to be read, and
nothing in a draft is. A finding's words, and what it quotes of the paper, are set as they stand.
Only the draft's own sentences set a name between backticks apart, since between two backticks in
a finding there may be the paper's words. The file asks Word to leave out the name of whoever
saves it (`w:removePersonalInformation`), since a journal may promise its referees that nobody is
told who they are: Word 365 with a user name set, asked over COM to open, change and save one,
wrote no creator and an empty last editor. `--letter` and `review --report` stay Markdown.

The finished report is what a referee names as `--comments` when the revision comes, and most of
its lines are still the draft's. So the file holds a sum of each line it was made with, in a
document variable, and `compare` reads the lines that match none (`draft_word.not_the_draft_s`).
A style would not do: Word gives a new line the style of the one before, and the point a referee
types into the draft's list would be taken for the draft's. A line of which one sign was changed
is the referee's. The authors' letter is still held to the whole report, since it may answer a
line of the draft that was sent.

## The letter to the authors (2026-11-25)

An editor who returns a paper before review writes a letter, and the editor's report
(`auditing.editor`) already says what to ask the authors and what to look at first. So
`--letter FILE.md` (`auditing.letter`) drafts it from that report, with or without
`--editor`: the kinds of "Ask the authors" under "Please correct or answer before review",
and those of "Look at before you decide" under "Please check", introduced as points that
may be right as they stand (Basile, 2026-11-25, who chose to put them in, worded so, over
leaving them to the editor, and to build the letter on the editor's parts rather than on a
sorting of its own). The editor's report says each kind to the editor, a sign "there to steer
the review" among them; the letter says it to the authors, in a sentence of its own from
`data/letter.yaml`, which has one for every kind of the two parts and no other
(`tests/test_audit_letter.py`); a finding no kind names takes the one for any. Under each
kind stands each place, as the editor's report says it, and up to 200 characters of what
the finding quotes; a place in the journal's profile is left out, as the authors do not have
that file. It is a function of the report, as the report draft is, written by the same rule
(`draft.refused`, mode "x"), never to the report draft's file, and a reader option.

## What the text of a LaTeX version leaves out is said (2027-01-02)

The reader of LaTeX leaves a command it does not know out of the text, and prints its arguments.
So `compare` said "the same in both versions" of a section whose "We counted \total{} adults" had
gone from 412 to 421 in the preamble, and of one whose displayed formula had changed; and a model
that reads a paper on the person's computer was given "We counted adults".

Three ways were weighed. To print what each definition gives, in every view, changes what every
rule reads, and is not exact for each: it is a change of its own, measured on the corpus. To put
the command's name in the compared text would make `\total` a word of the authors', which a letter
never quotes. So the text stays as it was (a plain command is read since: the next section), and
beside it each section, table and caption is kept
with a mark where a command or a displayed formula stands (`comparing.commands`). Two that read the
same are the same only where what the marks stand for is the same too, in the same order.

What a command prints is worked out where that is exact (`text.latex.defined`): defined once, its
arguments in braces, and its body only text, other such commands, and the few of LaTeX's that print
their argument or nothing. Any other is given as typed, and a difference in what is typed counts.
A superscript is not exact, since the reader prints 10^3 as 103. Where a command is defined more
than once, the order counts: the last one is in force, and the order is the one LaTeX reads in, a
file where its `\input` stands and a package where it is loaded.

What a command prints is compared whole. The text round it is not: a quotation is compared without
its `*`, which Markdown types for emphasis, so the stars of two levels of significance, `\sig` for
`*` and `\sigg` for `**`, were the same.

An ordinary revision is no change. A colour, a highlight or a line under the new words prints its
argument and no more, so it counts nowhere: a paper sent with its new words in red would otherwise
have no section left that is the same. A line through words takes them back, and counts. A command
with another name that prints the same is the same, and so is one that is not read exactly and is
defined alike, unless it uses one that changed. In a displayed formula the spaces that print nothing
are passed over, and so are the colours; a bold or an underlined letter is another symbol. So a
command stands in a formula for its body with its fonts (`Commands.symbols`), and in a sentence for
its words: made bold, it is told where a formula uses it and nowhere else.

A formula is said to stand in another place where the words before it are others. What the commands
before it print counts too, but only where they are the same in both versions: one that changed is
said once, and moves no formula.

A command counts only where the reader would print it (`Reading.commands`), so that one that sizes a
picture changes no section. One in the unit of siunitx's `\SI` counts though the reader leaves the
unit out, since mg and µg read the same without it.

In the two texts that are read by a person or a model, the arguments of such a command are parted
by a space: `\ci{1.10}{1.83}` read "1.101.83". The model is given the command's name where it
stands, since "We counted adults" looks like the authors' fault, and is told what it stands for.
What the journal received (`respond --sent`) is read as before: a revision is held to it sentence
by sentence, and one that reads otherwise would be taken for a new one.

## A plain command is read as what it prints (2027-01-03)

A number that the authors typed in v1 and printed by a command in v2 read as gone, a letter that
quoted it quoted words v2 did not have, and a change in a command was a fact beside the text and
not one of its numbers. A model was given "We counted \total adults" and a note. Where what a
command prints is exact, it now stands in the text, for `compare` and for that model
(`comparing.plain`). `\total{}` is 412, and `\ci{1.10}{1.83}` is "(95% CI 1.10 to 1.83)". Any other
keeps its name, as before.

**Who reads it so.** The gates, `audit`, and the copy of what the journal received read a paper as
they did. The first plan was the printed text itself, for every reader. It was built and taken out.
A project keeps what it was given there: the sentence a passage was recorded for (G7), the copy a
round was opened from, the quotations of a letter. Each would read otherwise on the day of the
update, with no word of the paper changed, and be told as stale. `compare` and a model's reading
keep nothing.

**What is exact.** A command is read where all of this holds:

- The paper's own files define it, once, or each time alike.
- Each argument stands in braces, and prints once and in order. The words of an argument are then
  the paper's own where they are typed, with their line, and only what stands between is put in.
- What is left of its body is text, inline maths, other such commands, and the few of LaTeX's that
  print their argument, a sign or nothing. A result bound to the analysis, `\mg{...}`, is not: its
  value is not in the file. Nor is one that goes through more than sixty others, so that two that
  double each other cannot fill the memory.
- No hyphen or quotation mark of it touches another. TeX makes one dash of two.
- It stands in no formula and in no unit. A formula is compared and given as it is typed, and a unit
  is left out of the text.
- No line ends between it and what follows, unless a space prints there. TeX joins the two lines
  ("\total" and "adults" on the next make "412adults"), and each line of the text has to keep its
  place in the file.

**Spaces are TeX's.** The space after a command's name does not print: "\total adults" is
"412adults" on the page, and is given so, since the fault is the paper's. `\xspace` at the end of a
body puts a space where a word follows, by the package's own list. Where another of the paper's own
commands follows, the package looks at what that one prints: "\drug\com" is "warfarin, and" for a
`\com` that is ", and". A space that ends a body prints.

**What is compared.** The words a plain command prints are the text's, so they are compared as any
others, and the same words typed are the same. Its name is kept beside them: the change of a
definition is said once, by name, under the commands, whether its words are read or not. What a
command prints that is a sign alone, the stars of a level of significance, is compared beside the
text too, since a quotation is compared without its `*`.

**In a caption and a cell.** The reader gives these more as they are typed than it does a sentence:
"95\% of 1--2" keeps its backslash and its hyphens, and the accent of a name in a cell is lost.
Findings are keyed by that reading, so it stays. In a cell a plain command is read the same way, so
that the same words typed are the same. A caption is compared a second time by what it prints, each
of its commands followed to the end, and two that print the same are the same, however each was
typed. Where that is not known, as in a caption with a footnote's mark, it is compared as it is
read.

It was held to the page. 1,964 uses of 60 bodies were set by pdflatex and read back: of the 1,605
that are read, all but four are the page's to the letter. Those four are spaces inside a formula,
which the reader gives so when they are typed.
