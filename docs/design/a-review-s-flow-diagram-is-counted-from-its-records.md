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

The search log is built, as far as a person files each search ([searches](../searches.md)).
Nothing else here is. The page settles what to build and in what order, and not when. That is a
decision of its own, under "When it is built" at the end: the search log now, the rest later.

## What there is to build on

- Searches. `references` records a search as it was sent, with its date, its count and the
  works it kept, sealed (`currency/records.py`). It keeps ten works, enough for one claim. A
  review keeps every record.
- Topics. `literature/topics.yaml` lists what the paper means to cover (`gates/topics.py`).
  Its page names what comes next. The search log is taken in here, and so are screening rules
  held to the topics. One part of the second is left out: a topic that no including rule
  matches. A rule here only removes, and what no rule removes is read by somebody.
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
  searches/<search>-<n>.csv           the rows that run gave, a record a row (the tool)
  searches/exports/                   what each run brought, as it came; out of git
  selection.yaml                      criteria, readers, rules (people)
  selection/records.csv               each record of each search, made from the runs' rows
  selection/duplicates.csv            which records are one, who or what says so
  selection/removed.csv               what each rule removed, the sample, what a person said of it
  selection/readers/<reader>.csv      one reader's decisions
  selection/settled.csv               how each disagreement ended (a person)
  selection/reports.csv               each report: its id, key and study, whether it was had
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
as the works store of `references` does, and each run's record keeps their digests. A clone
without the exports can work out every count, and cannot screen.

The rows read from them hold bibliographic facts only and are committed, beside the run's
record. They have nine columns: `number` (the source's own for the record), `doi`, `pmid`,
`title`, `authors`, `year`, `journal`, `volume` and `first_page`. The record seals what the
columns say, row by row, and not the bytes of the file, so new line endings are no edit.
`records.csv` is made from these rows, with the runs that brought each record and its fields as
the first of them gave them. So to count, no later release has to read an old export again.

Searches, readers, reasons, rules and the items to extract have ids of lowercase letters,
digits and underscores, because they become parts of a result's key. A citation key may hold
capitals and hyphens. So `reports.csv` gives each report an id of that form, made from its key,
and refuses two that come out the same.

The command is `selection`, PRISMA's word. `review` is the panel's here, and `screen` reads a
document for hidden text. A search is filed with `record search`, beside `record value`, because
any paper may keep its searches and only a review selects studies. It takes `--search` (the id),
`--file` for each export, `--records` (the count the source showed), `--on` (the day), `--as`
(who ran it) and `--why`. `--citekey` and `--locator` are for the other two kinds alone.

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
the first run stays on file. A record the second run brings again, known by the source's own
number for it, is the row already there. Where a source gives no number it is a new row, and is
linked as a duplicate like any other.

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
  export may hold, and a file cut short is easy to miss. A run whose files hold more records
  or fewer than the source said it had is `search-count-mismatch`, unless the person who filed
  it says why, by name. A database that drops duplicates as it exports is one such reason.
  `record search` refuses such a run until it is given `--why`, as `record value` refuses what
  G7 would fail, so the finding is for a record written any other way.

A search with no `asked_by` was run by hand. Until the tool can ask, `hand` is the only value the
schema takes.

`topics.yaml` keeps its form, and gains two places for a search's id. `nothing_found.searches`
takes one where it takes a query written out, and both are valid. A topic may also say
`searches: [pubmed]`, for a search meant to find it without naming it, as a search for every
cause of an injury does.

Where the paper keeps `searches.yaml`, a topic that is covered or still open, that no strategy
names and that names no search, is `topic-not-searched`: in a review at the stages that finding
has now, in any other paper a warning and never a failure, since such a paper may cover a topic
from what its authors know. A topic said to be `nothing_found` is held to its own searches, as it
was before: where none of them names it the finding fails at submission in any paper, for such a
paper says that it searched. An id there counts once that search has a run on file, and where its
strategy names the topic or the topic's `searches` has it.

An id that `searches.yaml` does not have is a fault of the list (G0), which hides none of the
list's other findings. The records of `references` stay as they are: they answer one claim, and
keep ten works.

## Duplicates are linked, and nothing is deleted

Every record stays in the table. `duplicates.csv` says which are the same report, a pair a
row, with the rule or the person that says so. Records joined by such rows are a group, and a
group is one report. Undoing a merge is a row that says the pair is `apart`, signed by a
person. It outranks a rule's row, and of two that people signed on one pair the later stands.
The counts follow, since they are worked out from the rows each time.

The tool links two records by itself in two cases, when a run's records are added:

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

A link can be made or undone after its records were read:

- A reading stays with the record it was made on, and a group has the readings of all its
  records. A record split off keeps its own, and waits to be read only where it has too few.
- One reader's two readings of a group count once. A model that read both records of a pair is
  still one reader, and the group waits for a person.
- A group whose records were decided differently, or excluded for different reasons, is a
  disagreement, settled as any other is, also where one reader decided both.
- Two groups may each have a row in `reports.csv` when they are linked. A person says in
  `settled.csv` which row stands, and until then the report is unsettled at its full text.
- What a person settled names the records it was settled for. It covers their readings while
  they are in one group, until a later line names the same records or more. If the link is
  undone, it no longer holds.
- Two records signed apart are never in one group, by any chain of links. A person who splits a
  group says which records go to which side, and the tool writes a row for each pair across the
  two. A rule makes no link that would join them again, and puts the pair to a person. Where
  rows written by hand still join them, no count is worked out until a person says which row is
  wrong (`selection-links-contradict`).

A link made and then undone, with nothing read in between, gives back the counts there were.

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
  first_pass: {model: provider/model, instructions: selection/first_pass.md}
titles: {each: 2, by: [ada, first_pass]}
full_text: {each: 2, by: [ada, ben]}
extraction: {each: 1, by: [ada]}
disagreements: discussed, then decided by Cara Example
```

- **Each reader has a file.** A row is a record, the stage (`title` or `full-text`), the
  decision, the reason and the date. A change of mind is a further row, and the first stays.
  The file is written by `selection take`, which refuses a date or an id a spreadsheet rewrote.
- At the title stage a reader says include, exclude or unsure. Unsure goes on to the full
  text, as include does, so those two are no disagreement. Exclude against either of them is
  one. A record leaves in two cases. Either as many different readers as declared have read it,
  a person among them, and all exclude it, or a person settled it as excluded. A reason is
  optional, since only the number is reported.
- At the full text a reader says include, exclude, awaiting (more information is needed)
  or ongoing. An exclusion names one reason, the first criterion the report fails. Two readers
  whose decisions differ disagree, and so do two who exclude for different reasons. Where one
  of them left the reason out, the reason given is the report's.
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
disagreement, and everyone who reads the full text is a person. The counts say how often the
model agreed with the person, and how many of the reports finally included it had excluded.

The model is named as `provider/model`, and the paper has to name it. G4's AI-use check knows
that form, but reads a closed list of records, and neither `selection.yaml` nor an extraction
file is in it. It is taught the first with the selection and the second with the extraction.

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

`removed.csv` keeps in git what each rule matched, a row for each record and rule: whether a
reader had decided on it already, whether the sample drew it, who read it then, and whether it
stays out or goes back. A rule removes only what no reader had decided on, and a group only
where it removed every record in it. Reading the sample is not a reading of the title stage. A
clone without the abstracts counts from that list. With them, `check` matches the rule again and
compares the two lists of matches, which nothing read or sent back since can change. The sample
is drawn among the records removed, by the digests of the rule and its list: `check` can redraw it.

**Rejected: signed with no sample**, since nothing would measure how often a rule is wrong.
**Rejected: rules that only sort the records**, which lose nothing and leave a person to read
every one of ten thousand.

Each rule is held to `topics.yaml`. One that holds a topic's own word is reported, with the
records it alone removed, since that is how one topic was half lost in the review that page
tells of. It passes once a person has read all of those, or has written beside the rule why it
stands, with their name: a review of lithium may well remove "lithium battery".

## What is taken from each study quotes its source

`selection.yaml` lists the items to extract. Each reader's file for a report gives, for each
item, the value, the stored file, where in it, and the words that state it. They are checked by
G7 with the ledger's own rules and codes: the quotation is in the source, and the value is in
the quotation. An item the report does not give is written `not_reported`, with who looked, so
that a blank is never read as "not reported".

The values join the `lit.` names, as `lit.extracted.<report>.<item>`, by the report's id. The
manuscript binds them and the analysis reads them with `em.literature`, as it reads the
ledger's. A second function in both emitters, `em.extracted(<item>)`, gives one item for every
study, for a meta-analysis.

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
submission. A value nobody uses can wait. G2 warns of a `lit.` value that nothing quotes or
reads, and passes over these.

**Rejected: every value extracted, used or not**, which is more to confirm for no gain to the
paper. **Rejected: a random sample**, which leaves wrong values in the analysis. **Rejected: the
quote check alone.**

## How each count is worked out

`selection counts` reads the records and writes `results/selection.json`. Each count is a
result with a name, bound as any other (`{{results.selection.screened}}`). The commands that
change the records write it again, so only an edit by hand leaves it out of date.

| Value | PRISMA's box | Worked out as |
|---|---|---|
| `selection.from.<search>` | records identified, by source | the rows of that search; one brought again by a later run is one row |
| `selection.databases`, `selection.registers` | records identified | the sums of those, by kind; `selection.identified` is the two together |
| `selection.duplicates` | duplicate records removed | the rows of this column less its groups |
| `selection.by_rule` | ineligible by automation tools | groups a signed and sampled rule removed and no person sent back |
| `selection.screened` | records screened | the groups left |
| `selection.excluded_titles` | records excluded | those that left at the title stage |
| `selection.sought` | reports sought for retrieval | those that go on |
| `selection.not_retrieved` | reports not retrieved | reports a person says could not be had |
| `selection.assessed` | reports assessed | sought less not retrieved |
| `selection.excluded.<reason>` | reports excluded, by reason | those excluded on the full text, by their one reason |
| `selection.excluded_no_reason` | none | those excluded on the full text with no reason given |
| `selection.awaiting`, `selection.ongoing` | (said beside the diagram) | reports with that decision |
| `selection.titles_unread`, `selection.titles_unsettled`, `selection.full_text_unread`, `selection.full_text_unsettled` | none | what still waits to be read, or settled, at that stage |
| `selection.included` | none | reports included from this column |
| `selection.other.…` | the second column | the same, for websites, organisations, citation searching and contacts |
| `selection.other.already_found` | none | the rows of the second column whose group has a record of the first |
| `selection.other.duplicates` | none | the rows of the second column not already found, less its groups |
| `selection.reports` | reports of included studies | those included from both columns |
| `selection.studies` | studies included | the distinct studies of those reports; one with no study named is its own |

A group is in the first column if a database or a register brought any of its records. A
report found while reading another enters as a record of a citation search, so a group always
leads to one report. The template has no box for what the second column had already found, for
its duplicates, its rules or the titles it left out. Each is a value, to be said under the
diagram.

Each column is a flow, which G8 holds to its arithmetic: identified, screened, sought,
assessed, included. The boxes are asked in the diagram's order, and a group takes the first
that fits, so it is never in two and never in none. Everything that leaves at a step is among
its exclusions, with what still waits there. At the last step that is the reasons, no reason,
awaiting, ongoing, unread and unsettled. So the arithmetic holds at every moment of the work,
and work that is only unfinished fails nothing in G8. `selection-unread`, `selection-unsettled`
and `selection-reason-missing` ask for it at submission, when those counts have to be 0.
Awaiting and ongoing may stay.

Every value of the file is written `quoted: false`. G2 fails from drafting each quoted result
that no text binds, and a review that draws its counts in a figure would fail once for each.
The text can bind them all the same, and `selection-not-reported` asks that they are printed
somewhere.

The readers' agreement is written too, at each stage and for each two readers: how many groups
both read, on how many they differed, and Cohen's kappa where it is defined. It is counted on
what each said first, at the title stage as exclude against the rest, and at the full text on
the decision without its reason.

### A worked example

An invented review, with two readers at each stage. Its counts were worked out by hand, and it is
the test of the pull request that counts. `pubmed` brought P1 to P6, and three months later the
same six and P7. `embase` brought E1 to E5, and a citation search C1 to C4. A rule removed P4, E3
and E4, and a person read all three, since there are fewer than 100.

| Group | What happened | Where it ends |
|---|---|---|
| P1, E1 | linked by their DOI; include from both readers, at both stages | included |
| P2, C1 | linked by their DOI, across the columns; include and unsure, then include from both | included, and C1 was already found |
| P3, E2 | read before they were linked: P3 went on and E2 was excluded; a person linked them, and settled that the report goes on; both then excluded it for its design | excluded, design |
| P4 | removed by the rule, and left out by the person who read it | removed by a rule |
| E3 | the same | removed by a rule |
| E4 | removed by the rule and sent back; both send it on; one of the two has read its full text | full text unread |
| P5 | exclude from both | excluded on its title |
| P6 | exclude and include, settled as excluded | excluded on its title |
| P7 | goes on; awaiting from both | awaiting |
| E5 | goes on, and could not be had | not retrieved |
| C2 | exclude from both | excluded on its title |
| C3, C4 | linked by their DOI; include from both, at both stages; another report of the study in P1 | included |

| Step | Databases | Other ways |
|---|---|---|
| identified | 7 + 5 = 12 | 4 |
| leave before reading | 2 duplicates, 2 by a rule | 1 already found, 1 duplicate |
| screened | 8 | 2 |
| leave on their title | 2 | 1 |
| sought | 6 | 1 |
| not retrieved | 1 | 0 |
| assessed | 5 | 1 |
| leave on the full text | 1 for its design, 1 awaiting, 1 unread | 0 |
| included | 2 | 1 |

That is 3 reports of 2 studies. G8 finds nothing wrong. At submission `selection-unread` fails,
for E4.

If a person now signs P3 and E2 apart, what was settled for the two no longer holds. There is 1
duplicate, 9 are screened, 3 leave on their title and 6 are still sought, as if the two had
never been linked.

### The file the counts are in

**Chosen: a results file the tool writes.** Every number of a paper comes from a file a machine
wrote, a figure's script may read nothing else, and G8 already reads flows there. No script made
this one. The schema asks every results file for its script (`generated_by`), a harvested one
too, and G1 fails from analysis where that script is not there. So the file has a form of
provenance of its own, which says that the tool counted it and lists the records it counted. The
schema, G1 and every other reader of `generated_by` learn that form in the same pull request:
`verify`, `impact`, the links to the code, the package and the deposit among them. In place of
G1's digests, `check` works the counts out again from the records at each run and compares.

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
| a run of a search, or its rows, changed since it was sealed | `search-record-edited` | from drafting |
| the table of records is not what the runs' rows give | `selection-record-edited` | from drafting |
| a model named where only a person may decide | `selection-not-human` | from drafting |
| rows that join two records signed apart | `selection-links-contradict` | from drafting |
| the counts are not what the records give | `selection-counts-stale` | from analysis, as G1's do |
| an export holds more records or fewer than the source said, and nobody says why | `search-count-mismatch` | at submission |
| a topic covered or open that no strategy names, which names no search | `topic-not-searched` | at submission in a review, elsewhere never |
| a topic said to be not found, by searches that do not name it or never ran | `topic-not-searched` | at submission |
| records with fewer readings than declared | `selection-unread` | at submission |
| a disagreement nobody settled | `selection-unsettled` | at submission |
| a report excluded with no reason | `selection-reason-missing` | at submission |
| the counts are in neither the text nor a figure | `selection-not-reported` | at submission |
| an included report the paper does not cite | `selection-included-uncited` | at submission |
| a rule unsigned or unsampled, or holding a topic's word and not yet answered for | `selection-rule-…` | at submission |
| an item neither extracted nor said to be not reported | `extraction-missing` | at submission |
| a value a model took, used and not confirmed | `extraction-unconfirmed` | at submission |
| one person alone on the full texts | `selection-one-reader` | never, a warning |
| the newest run of a search over 12 months old | `search-old` | never, a warning |
| decisions made under criteria changed since | `selection-criteria-changed` | never, a warning |
| a systematic review that keeps no such records | `selection-not-kept` | never, a warning |

The last follows Basile's answer on topics: a review is asked for the record, and a team that
screens elsewhere is not stopped.

The write hook puts to the person an agent's edit of `settled.csv`, of `reports.csv`, of a
reader's file that is a person's, of a pair said to be apart, of a rule's signature or of what
was said of its sample, of a confirmation, and of a record let through to a model. The MCP
server gets no tool that does any of these.

## What leaves the machine

The strategies, to the registries the tool asks, and the identifiers of records Crossref is
asked about. No title or abstract is sent by the engine. An agent that reads a sheet sends it
to its own provider, as it does every file it reads.

## Limits

These go to Known gaps with the code that has them.

- That two readers worked apart is what they declare. The sheets hide each other's decisions;
  the files are in one folder.
- A person's name is not proof that a person read anything. An agent can give back a person's
  sheet, and `selection take` cannot tell who filled it in.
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

1. (Built.) The search log, by hand: `searches.yaml`, `record search`, a run's sealed record and
   its rows, the readers of RIS, PubMed's format and CSV, the counts held to the files, and topics
   that name their searches by id. In G7, with `search-record-edited`, `search-count-mismatch`
   and more for `topic-not-searched` to say. It needs nothing of what follows, and serves any
   paper that lists its topics.
2. The tool's own searches: PubMed, Europe PMC and OpenAlex in full, a run again, and
   Crossref for a missing identifier.
3. Records and duplicates: the table, the two rules, the pairs put to a person, `apart`.
4. Selection: criteria, readers, sheets, decisions, settling, and G17. G4 reads the models of
   `selection.yaml`.
5. The counts: `results/selection.json`, the form of provenance it needs in the schema, G1 and
   the other readers of `generated_by`, the two flows, and the worked example as a test, its
   `removed.csv` written by hand until 6 makes one. The stage is done here, and the app's
   workspace can start.
6. Rules that remove, held to the topics, with `removed.csv` and their sample.
7. Extraction, with `em.extracted` in Python and R. G4 reads the models of its files.
8. Decisions made elsewhere: ASReview's and Rayyan's exports and any CSV with its columns
   named, and a sheet written as RIS for those tools.
9. Tables for the supplement: the strategies as run (PRISMA item 7), and the reports excluded
   on the full text with their reasons (item 16b).

1 to 5 follow one another. After 5, the rest can be built side by side. Each brings its part of
a skill, its entry in `docs/features.yaml`, its failures in `tests/test_corruption.py`, and what
it draws in `tests/generated.py`. Two properties matter most, and are drawn from 3 on as far as
the code then goes: every record ends in exactly one box, and a link undone gives back the
counts there were before it.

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
