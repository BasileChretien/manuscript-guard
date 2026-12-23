# A review's flow diagram is counted from its records

A systematic review prints a flow diagram: how many records the searches brought, how many
were duplicates, how many were screened, how many reports were read in full, and how many
studies are in the review. Those numbers are usually added up by hand at the end, from a
spreadsheet, a reference manager and memory. Nothing holds them to what was done, and the
only check anyone can make is whether they add up.

This is the engine's half of the desktop app's literature-review stage (0.5 in DESIGN.md,
"The desktop app follows the engine, which says what it can do"). The stage is done when a
small review's flow-diagram counts are bound values. The rule of that page holds here: a
model may help with the work, the engine checks the record, and the person decides.

Nothing on this page is built. It settles what to build and in what order, and not when. That
is a decision of its own, under "When it is built" at the end: the search log now, the rest
later.

## What there is to build on

- Searches. `references` records a search as it was sent, with its date, its count and the
  works it kept, sealed (`currency/records.py`). It keeps ten works, enough for one claim. A
  review keeps every record.
- Topics. `literature/topics.yaml` lists what the paper means to cover (`gates/topics.py`).
  Its page names a search log and the screening rules held to the topics as what comes next, and
  both are taken in here.
- Quotes. The ledger holds a value to its quotation and the quotation to the stored source,
  and `record value` refuses an entry G7 would fail.
- Flows. `em.flow` records a flow's stages and exclusions as results, and G8 holds their
  arithmetic. The counts are still the script's to work out.
- The checklist. The recipe for PRISMA 2020 asks where each item is addressed.
- Files from outside. `screen` reads one for text hidden from its reader and for words
  addressed to a model.

## What other tools keep

Read on 2026-12-23, each from its own page or repository. No code was taken from any of them.

| Source | Licence | What this design takes from it |
|---|---|---|
| PRISMA 2020, its explanation (doi:10.1136/bmj.n160) | CC BY 4.0 | the boxes; the unit changes from records to reports to studies; one primary reason for each report excluded; how many people screened, and whether apart; automation reported apart from people |
| PRISMA-S (doi:10.1186/s13643-020-01542-z) | CC BY 4.0 | the fields of a search: database and platform, strategy exactly as run, limits, filters, last date, records from each source, how duplicates were removed |
| Cochrane Handbook, chapters 4 and 5 | free to read, not to copy | one person may screen titles, two people decide on the full text; at the title stage, numbers of exclusions and no reasons; searches run again within 12 months of publication |
| The joint position of Cochrane, Campbell, JBI and CEE on AI (doi:10.1186/s13750-025-00374-5) | CC BY 4.0 | the authors answer for any use of AI, justify it and report it; it says AI as a second reader could lower the risk of missing a study where one person screens |
| PRISMA2020 (R) | MIT | the names of the boxes, in the table the package draws from |
| ASReview | Apache 2.0 | what it exports: a column `included` of 1, 0 or blank, or a label in the notes of a RIS file |
| Rayyan | a service, not open | its export puts each member's decision and reasons in the notes column; its help pages give examples and no specification |
| ASySD, CiteSource, revtools, synthesisr (R) | GPL-3 | ideas only: ASySD's evaluation (doi:10.1186/s12915-023-01686-z) found works wrongly merged because a publisher gave one DOI to a set of conference abstracts |
| rispy (Python) | MIT | nothing: the package has two dependencies, and a RIS file is a list of tagged lines |

## What a review keeps

```
literature/
  searches.yaml                       the searches: what is asked, where, and why (people)
  searches/<search>-<n>.yaml          one run of a search, sealed (the tool)
  searches/exports/                   what each run brought, as it came; out of git
  selection.yaml                      criteria, readers, rules (people)
  selection/records.csv               every record of every run, one a row (the tool)
  selection/duplicates.csv            which records are one, who or what says so
  selection/readers/<reader>.csv      one reader's decisions
  selection/settled.csv               how each disagreement ended (a person)
  selection/reports.csv               for each report: its key, its study, whether it was had
  extraction/<report>.<reader>.yaml   what one reader took from one report, each value quoted
results/selection.json                the counts, written by the tool
```

What people write once is YAML, as elsewhere in a project. What has a row for each record is
CSV: a review has thousands, a spreadsheet opens it, and git shows a changed decision as one
changed line. **Rejected: one YAML file for all of it**, slow to read at that size and unsafe
for two people to edit at once. **Rejected: a database file**, which git cannot compare and a
co-author cannot open. The app may keep one as a cache, for a queue or a search box, as long as
it can be made again from these files.

The exports hold abstracts, which are the publishers' text. They stay out of git by default,
as the works store of `references` does, and each run's record keeps their digests. The table
of records holds bibliographic facts only (identifiers, title, authors, year, journal) and is
committed. A clone without the exports can work out every count, and cannot screen.

The command is `selection`, PRISMA's word. `review` is the panel's here, and `screen` reads a
document for hidden text. A search is filed with `record search`, beside `record value`, because
any paper may keep its searches and only a review selects studies.

## A search is recorded so that it can be run again

```yaml
schema: manuscript-guard/searches/1
searches:
  - id: pubmed
    source: PubMed
    platform: NCBI
    kind: database            # database, register, website, organisation, citation, contact
    asked_by: tool            # or hand
    strategy: |
      (lithium[tiab] OR "lithium carbonate"[mh]) AND "kidney injury"[tiab]
    limits: {languages: [en, fr], why: the team reads these two}
    written_by: Ada Example
    checked_by: Ben Example
```

A run is a file of its own: the strategy as sent, the day, how many records the source said
it had, the files that came with their digests, and how many records were read from them. The
same strategy run again is the next run of the same search, so an update has its own date and
the first run stays on file.

- **The tool runs PubMed, Europe PMC and OpenAlex** and keeps every record. It asks for the
  count first, and takes the whole set or nothing. On 2026-12-23 PubMed's search gave no more
  than the first 9,999 records of a query, and OpenAlex's help said that its free key is needed
  past the first page of a long answer. A search over what a source gives is refused, and the
  message says to split it by year or to export it by hand. The keys and the contact address
  are the user's own, asked for and never assumed, and no record keeps them, as with `lookup`.
- **Crossref runs no search.** Its search matches citation strings, so a topic finds little
  there (DESIGN.md, "A reference is proposed from a registry, and chosen by the author"). It
  gives the missing identifier of a record another source brought.
- **A person files every other search**: Embase, Scopus, Web of Science, a trial register, a
  website. They paste the strategy as run, give the count the database showed and the files
  it exported (RIS, PubMed's format, or CSV with its columns named). The tool cannot run these
  again. A person can, from what is written.
- **The count on the screen is held to the file.** Databases limit how many records one
  export may hold, and a file cut short is easy to miss. A run whose files hold fewer records
  than the source said it had is `search-count-mismatch`.

`topics.yaml` then names its searches by id, and a topic no strategy names is reported. The
records of `references` stay as they are: they answer one claim, and keep ten works.

## Duplicates are linked, and nothing is deleted

Every record stays in the table. `duplicates.csv` says which are the same report, a pair a
row, with the rule or the person that says so. Undoing a merge is a row that says the pair is
`apart`, signed by a person, and it outranks a rule. The counts follow, since they are worked
out from the rows each time. A record that comes back this way has been read by nobody, and is
listed as still to be read.

The tool links two records by itself in two cases:

1. They have the same DOI or the same PMID, no other identifier says otherwise, and their
   titles agree. The title is asked for because one DOI can cover a set of abstracts.
2. One has no identifier, and the title of four words or more, the year, the first author and
   the journal or first page are all the same.

Anything near that is a pair put to a person: one identifier with two titles, one title with
two years. A preprint and the article it became are two reports, not duplicates, as they are
in `search`.

**Rejected: a score with a threshold**, which links more by itself and cannot say why.
**Rejected: a person's yes for every pair.** A search of five databases can give thousands of
exact pairs, and a yes given thousands of times is not read.

Several reports of one study are a different thing. They are read apart and share a `study`
in `reports.csv`.

## Two readers, and what each decided

`selection.yaml` holds the reasons for exclusion in the order they are asked, the readers, and
how many must read each record:

```yaml
schema: manuscript-guard/selection/1
criteria:
  - {id: population, excludes: not adults}
  - {id: design, excludes: no comparison group}
readers:
  ada: {person: Ada Example}
  ben: {person: Ben Example}
  first-pass: {model: provider/model, instructions: selection/first-pass.md}
titles: {each: 2, by: [ada, first-pass]}
full_text: {each: 2, by: [ada, ben]}
extraction: {each: 1, by: [ada]}
disagreements: discussed, then decided by Cara Example
```

- **Each reader has a file.** A row is a record, the stage (`title` or `full-text`), the
  decision, the reason and the date. A change of mind is a further row, and the first stays.
  The file is written by `selection take`, which refuses a date or an id a spreadsheet rewrote.
- At the title stage a reader says include, exclude or unsure. Unsure goes on to the full
  text, as include does. A record leaves when everyone who had to read it excluded it. A
  reason is optional, since only the number is reported.
- At the full text a reader says include, exclude, awaiting (more information is needed)
  or ongoing. An exclusion names one reason, the first criterion the report fails. Two readers
  who exclude for different reasons disagree.
- **A disagreement is settled by a person**, in `settled.csv`: the decision, the reason, whether
  by discussion or by a third reader, who and when. The readers' own rows are left alone, so
  that agreement is counted on what each said first.
- **Readers work apart.** `selection sheet` writes a reader's next records with their
  abstracts, in an order of that reader's own, and shows nothing of what anyone else decided.
  `selection take` reads the sheet back. Disagreements are listed only once a record has all
  its readings.
- **The criteria a decision was made under are kept** with it, as a digest. When they change
  after screening began, `check` says how many decisions were made under the old ones, until a
  person writes under `amended` what changed and why those stand.

### Whether a model may be a reader

**Chosen: yes, beside a person** (Basile, 2026-12-23). At the title stage a model may be one of
the two, and never the only one. A person reads every record as well, a person settles each
disagreement, and everyone who reads the full text is a person. The model is named as
`provider/model`, the form G4's AI-use check already reads, so the paper has to name it. The
counts say how often it agreed with the person, and how many of the reports finally included it
had excluded.

**Rejected: a model on the full texts too.** It would let one person finish a review alone, and
Cochrane asks for two people there. **Rejected: a model's opinion shown and never counted**,
the safest and the most work. **Rejected: a model that excludes alone**, whose mistakes nobody
would see.

The engine calls no model for this. An agent, or the app's assistant, reads a sheet and gives
it back, and `selection take` treats it as it treats anyone's. The app's feasibility study of
2026-12-17 asked for three things here, and the design takes them in:

- What a model is given comes from outside, so it is first read for hidden text and for words
  addressed to a model, by the reader `screen` has. `selection sheet` does this to each abstract
  of a model's sheet, and extraction to each stored file. A record with either is held back and
  named. A person lets it through, or another person reads it. Each abstract is read by itself,
  since `screen` stops at 4 MB of a text file and an export can be longer.
- A model is measured before its reading is called more than a suggestion. Here a person reads
  every record too, so each review measures its own model on all of them. The app calls the
  model's reading a suggestion, and shows it to nobody who has still to read the record.
- A local model may go first, and a paid one read only what it was unsure of. Together they are
  one reader. Its entry names both, and each row says which of them decided.

### Whether one person is enough

**Chosen: what the review declares** (Basile, 2026-12-23). The review says one reader or two for
each stage, and `check` holds the records to it. PRISMA asks authors to say how many screened,
and does not ask for two. One person alone on the full text is a warning at every stage of the
paper and never a failure, since Cochrane asks for two people there and a student working
alone still has to be able to submit.

**Rejected: two on the full texts, or two at both stages, as a failure at submission.** Either
would stop a person who works alone and says so.

### Whether a rule may remove records nobody reads

**Chosen: yes, signed and sampled** (Basile, 2026-12-23). A rule is a list of words looked for in
the title and the abstract. A person signs it. The records it removes are listed with the
rule, and counted in PRISMA's box for automation tools. Before the rule counts, a person reads
a sample of them drawn at random: 100, or all of them where there are fewer, unless the review
asks for more. A record wrongly removed goes back to be read, and the person changes the rule or
signs it again knowing the number, which is a value the paper can bind.

**Rejected: signed with no sample**, since nothing would measure how often a rule is wrong.
**Rejected: rules that only sort the records**, which lose nothing and leave a person to read
every one of ten thousand.

Each rule is held to `topics.yaml`. A removing rule that holds a topic's own word is reported,
with the records it alone removed. That is how one topic was half lost in the review that page
tells of.

## What is taken from each study quotes its source

`selection.yaml` lists the items to extract. Each reader's file for a report gives, for each
item, the value, the stored file, where in it, and the words that state it. They are checked by
G7 with the ledger's own rules and codes: the quotation is in the source, and the value is in
the quotation. An item the report does not give is written `not_reported`, with who looked, so
that a blank is never read as "not reported".

The values join the `lit.` names, as `lit.extracted.<report>.<item>`. The manuscript binds them
and the analysis reads them with `em.literature`, as it reads the ledger's. A second function
in both emitters, `em.extracted(<item>)`, gives one item for every study, for a meta-analysis.

Where two people extract apart, each has a file, and an item they give differently is named
until a person settles it.

**Rejected: more entries in `ledger.yaml`.** It holds what the paper quotes from other work,
by a key somebody chose. An extraction is a table of studies by items, with gaps to report.
**Rejected: a spreadsheet with a column of quotes.** A quotation runs over lines and holds
commas and quote marks, and spreadsheets change dates and numbers on opening.

**Chosen: a person confirms every value used** (Basile, 2026-12-23). The quote check shows that
the words are in the source. It cannot show that they are the right words: a true quotation can
be of the other group, or of another time. So where a model extracted a value, a person
confirms it if the paper prints it or the analysis reads it, and one left unconfirmed fails at
submission. A value nobody uses can wait.

**Rejected: every value extracted, used or not**, which is more to confirm for no gain to the
paper. **Rejected: a random sample**, which leaves wrong values in the analysis. **Rejected: the
quote check alone.**

## How each count is worked out

`selection counts` reads the records and writes `results/selection.json`. Each count is a
result with a name, bound as any other (`{{results.selection.screened}}`), and the two columns
of the diagram are written as flows, which G8 holds to their arithmetic.

| Value | PRISMA's box | Worked out as |
|---|---|---|
| `selection.from.<search>` | records identified, by source | the distinct records its runs brought; one that comes back in a later run of the same search counts once |
| `selection.databases`, `selection.registers` | records identified | the sums of those, by kind |
| `selection.duplicates` | duplicate records removed | records less groups of linked records |
| `selection.by_rule` | ineligible by automation tools | groups a signed rule removed |
| `selection.screened` | records screened | the groups left |
| `selection.excluded_titles` | records excluded | those excluded at the title stage, as settled |
| `selection.sought` | reports sought for retrieval | screened less excluded |
| `selection.not_retrieved` | reports not retrieved | reports a person says could not be had |
| `selection.assessed` | reports assessed | sought less not retrieved |
| `selection.excluded.<reason>` | reports excluded, by reason | those excluded on the full text, by their one reason |
| `selection.awaiting`, `selection.ongoing` | (said beside the diagram) | reports with that decision |
| `selection.other.…` | the second column | the same, for websites, organisations, citation searching and contacts |
| `selection.reports` | reports of included studies | reports included, of both columns |
| `selection.studies` | studies included | the distinct studies of those reports |

Two rules keep the arithmetic exact. A report found while reading another enters as a record
of a citation search, so one record always leads to one report. A record found both in a
database and another way is counted in the database's column. The template's second column has
no box for it, nor for a record left out on its title, so each is a value of its own,
`selection.other.already_found` and `selection.other.excluded_titles`, to be said under the
diagram.

The readers' agreement is written too, at each stage: how many records they disagreed on, and
Cohen's kappa.

**Chosen: a results file the tool writes.** Every number of a paper comes from a file a machine
wrote, a figure's script may read nothing else, and G8 already reads flows there. The file
names no script, since none made it; it names the records with their digests, as a harvested
one names its output. `check` works the counts out again from the records at each run and
compares, so a count that is out of date fails whatever the digests say.

**Rejected: a namespace of its own**, `{{selection.screened}}`, worked out as the paper is
read. It could never be out of date, but figures and G8 could not read it, and a count in the
text would change without anybody running anything. **Rejected: a function of the emitter**,
as the data dictionary's counts have. Those run in the author's script because only it may
read the data. Nothing here is restricted, and one implementation cannot disagree with
another.

## Which gate, and what fails when

The search log is G7's, which reads topics and novelty and now their searches. So are the
quotes of an extraction. The rest is a new gate, **G17**, the selection of studies: silent where
a project has no `selection.yaml`, as G16 is without a dictionary. **Rejected: all of it in
G7**, which holds what the paper cites. How the studies were chosen is another question, and a
reader of `check` should see it answered apart.

As with topics, what is unfinished is a note before drafting, a warning from drafting and a
failure at submission. What is false fails from drafting.

| What | Finding | Fails |
|---|---|---|
| a run of a search changed since it was sealed | `search-record-edited` | from drafting |
| the table of records is not what the runs brought | `selection-record-edited` | from drafting |
| a model named where only a person may decide | `selection-not-human` | from drafting |
| the counts are not what the records give | `selection-counts-stale` | from analysis, as G1's do |
| an export holds fewer records than the source said | `search-count-mismatch` | at submission |
| records with fewer readings than declared | `selection-unread` | at submission |
| a disagreement nobody settled | `selection-unsettled` | at submission |
| a report excluded with no reason | `selection-reason-missing` | at submission |
| the counts are in neither the text nor a figure | `selection-not-reported` | at submission |
| an included report the paper does not cite | `selection-included-uncited` | at submission |
| a rule unsigned, unsampled, or holding a topic's word | `selection-rule-…` | at submission |
| an item neither extracted nor said to be not reported | `extraction-missing` | at submission |
| a value a model took, used and not confirmed | `extraction-unconfirmed` | at submission |
| one person alone on the full texts | `selection-one-reader` | never, a warning |
| the newest run of a search over 12 months old | `search-old` | never, a warning |
| decisions made under criteria changed since | `selection-criteria-changed` | never, a warning |
| a systematic review that keeps no such records | `selection-not-kept` | never, a warning |

The last follows Basile's answer on topics: a review is asked for the record, and a team that
screens elsewhere is not stopped.

The write hook puts to the person an agent's edit of `settled.csv`, of a reader's file that is a
person's, of a pair said to be apart, of a rule's signature, of a confirmation and of a record
let through to a model. The MCP server gets no tool that does any of these.

## What leaves the machine

The strategies, to the registries the tool asks, and the identifiers of records Crossref is
asked about. No title or abstract is sent by the engine. An agent that reads a sheet sends it
to its own provider, as it does every file it reads.

## Limits

These go to Known gaps with the code that has them.

- That two readers worked apart is what they declare. The sheets hide each other's decisions;
  the files are in one folder.
- A person's name is not proof that a person read anything.
- `screen` finds the ways of hiding text that it knows. An abstract that passes it may still
  hold another.
- A search run by hand is as true as the person who filed it. The tool can count the file and
  cannot ask the database.
- The tool's own searches do not come back the same: registries add, correct and withdraw
  records. A second run says what is new, not what the first one missed.
- A pair neither linked nor proposed stays two records, and is screened twice.
- A sample with no mistake in it does not clear a rule. None wrong in 100 still allows about 3
  in 100 of what the rule removed.
- A strategy is held to the topics by their words. Whether it is a good strategy is for the
  person who checks it.
- "Two reviewers independently screened" in the Methods is words, and no gate compares it with
  the readers declared.
- An updated review's box for the studies of the version before it is a value from the ledger,
  quoted from that version.

## Basile's answers of 2026-12-23

Each was put to him in a question box with the recommended option first, and he chose that
option each time. In the words of the option he chose:

1. May an AI model be one of the two readers of titles and abstracts? "Yes, beside a person".
2. How many readers should `check` ask for? "What the review declares".
3. May a word rule remove records that nobody then reads? "Yes, signed and sampled".
4. What must a person confirm of the values a model extracted? "Every value used".
5. When should the stage be built? "Search log now, rest later".

The other choices on this page were settled without him, each where a rule of the project or
the practice of the field already gave the answer.

## Not in this design

- The synthesis, which is the analysis's, and the certainty of the evidence.
- Risk of bias, which gets a design of its own once extraction exists. The study proposes forms
  kept as profiles, as reporting checklists are, and the extraction files could hold the
  answers: one for each report and reader, with the words it rests on. The forms' terms come
  first. RoB 2 and ROBINS-I are under CC BY-NC-ND 4.0, the page of the Newcastle-Ottawa Scale
  says all rights reserved, and JBI's names no licence (read on 2026-12-23). So a profile would
  be made on the user's machine from the form they fetched, as `transcribe` does, and never
  shipped.
- Drawing the diagram. A figure script draws it from the results, as every figure is drawn.
- Ranking records by a trained model, and stopping before all are read. Cochrane advised
  against stopping that way as of mid-2023, for want of tested rules. Records ranked in ASReview
  can still be brought in.
- Translation, and full texts fetched past what `sync-sources` does now.
- The app's screens, its jobs and its estimate of what a model will cost. A sheet holds as many
  records as are asked for, so a job can stop between two sheets, and its cost can be worked
  out before the first is sent.

## The order of the pull requests

1. The search log, by hand: `searches.yaml`, `record search`, a run and its sealed record, the
   readers of RIS, PubMed's format and CSV, the counts held to the files, and topics that name
   their searches by id. In G7, with `search-record-edited` and `search-count-mismatch`. It
   needs nothing of what follows, and serves any paper that lists its topics.
2. The tool's own searches: PubMed, Europe PMC and OpenAlex in full, a run again, and
   Crossref for a missing identifier.
3. Records and duplicates: the table, the two rules, the pairs put to a person, `apart`.
4. Selection: criteria, readers, sheets, decisions, settling, and G17.
5. The counts: `results/selection.json`, the flows, and a small invented review in the tests
   whose counts were worked out by hand. The stage is done here, and the app's workspace can
   start.
6. Rules that remove, held to the topics, with their sample.
7. Extraction, with `em.extracted` in Python and R.
8. Decisions made elsewhere: ASReview's and Rayyan's exports and any CSV with its columns
   named, and a sheet written as RIS for those tools.
9. Tables for the supplement: the strategies as run (PRISMA item 7), and the reports excluded
   on the full text with their reasons (item 16b).

1 to 5 follow one another. After 5, the rest can be built side by side. Each brings its part of
a skill, its entry in `docs/features.yaml`, its failures in `tests/test_corruption.py`, and what
it draws in `tests/generated.py`. The property that matters most is drawn from 3 on: every
record ends in exactly one box, and a merge undone gives back the counts there were before it.

## When it is built

The feasibility study put the whole stage at 3 to 4 months, the app's screens included. It
advised deciding again after the app's release 0.2, before building any of it, if nobody
outside the author's circle used the app by then.

**Chosen: the search log now, the rest later** (Basile, 2026-12-23). Pull request 1 is built now,
because it serves papers that are not reviews. The other eight are decided on after release
0.2, or sooner if a review team from outside asks for them. Whoever takes them up reads this
page again first: the limits of the registries and the tools in the table are as they were on
2026-12-23.

**Rejected: nothing before 0.2**, the study's own advice, which costs nothing and leaves the
topics without their search log. **Rejected: the first five now and the screens later**, the
most work before anyone has asked for it.
