# A reviewer's report is drafted from its round, and the works it cites are checked

Designed and built 2026-12-16. On 2026-12-15 Basile co-reviewed a colleague's unpublished
paper with the toolkit: `audit --lookup` on the PDFs, seven remits recorded by hand and sealed
(route A), and local Ollama models (route B). He then wrote the report by hand from the sealed
findings, and asked that every work the report itself cites be checked and listed under
numbered References. That was done by hand as well: Crossref and PubMed asked about each work,
each citing sentence read against the cited work's abstract, and `audit --lookup` run on the
report's Markdown. Reading the abstracts caught an overstatement in the draft: a sentence said
a cited paper "showed" more than its abstract supports. He asked for this way of writing a
review to be part of the package. Nothing of that paper or its review is in this repository:
every fixture is made up.

**Basile's answers** (question boxes, 2026-12-15):

| Question | Answer |
|---|---|
| 1. The command, and where the report goes | `review --report FILE.md`, a file the person names and never one already there (recommended) |
| 2. The report's references: a gate in `check`, or only in the new mode | only in the new mode, `review --report-check FILE.md` (recommended) |
| 3. How far citation support goes in this pull request | a passage for every citing sentence, now, held to the abstract or a stored copy (he chose this over the recommended table now and gate later) |
| 4. Where the audit's figures come from | a saved `audit --json`, named by `--audit` (recommended) |

## The skeleton

`manuscript-guard review --report FILE.md [--round N] [--audit AUDIT.json]` writes the start of
a report from the round's readings: the round given, or the last one with a panel. It reads
the readings the gate counts (`gates.review.filed_readings`), so a file the panel does not list
is not in it, as it is in no count of G11's. It writes:

- A first line saying the draft holds the panel's findings and what the toolkit holds of how the
  review was made, and that the prose bringing them together is the writer's.
- A Summary heading with nothing under it but a line saying it is the writer's.
- A section for each remit, in the panel's order, under its role (its id where it has none),
  with its remit in a line. Under it, each reading's major findings, then its minor ones, each
  with its text as the reader wrote it, the reader who raised it (a named reading's reader, or
  the record's `reviewed_by`), its id, the quote it gives and where it says it stands. The
  comments are counted and not listed: they include what a reader found done well, which is
  for the authors to keep, not for the report to ask.
- "How this review was prepared", from facts the toolkit holds and nothing else. The round, and
  for a round after the first whether its readers were kept from the earlier rounds' findings,
  which is what the panel's `blinded` records; never "blind", which an editor reads as whose
  names the readers saw (round 1 of #1114). A table of the
  readings: reader, remit, verdict, the counts of major, minor and comment findings, and the
  quotes the seal found (`gates.review.quotes_of`: anchored of all those checked), or "not
  sealed" where the reading carries no seal, or no longer reads as sealed. Then, where
  `--audit` names a saved `audit --json`, its counts: the numbers read and those set aside as
  conventions and references, whether they were compared with outputs and how many were found
  there, what a match is worth (the share of integers from 1 to 100 and from 1 to 1000, and of
  two-decimal numbers, that would match by chance, and its verdict), the reference list's
  entries, and what `--lookup` found of them, counted by the finding's code. Where no file is
  named, the section says the audit's figures were not given.
- A References heading, empty, with a line saying how the works the report cites are listed and
  checked.

Nothing in it calls a number verified, checked or correct: a finding is the reader's, a quote
was "found" by the seal, and a match is said with what it is worth. The prose of the report, the
summary and what brings the readers' findings together, stays with the person or agent writing
it, as `audit --report-draft` leaves it with the referee. The file is written once, never over
one (mode "x"), and nothing in it reads a clock, so the same round gives the same bytes. It is
refused where the file is there already, does not end `.md`, has no folder, or is a file the
command reads; where the round has no panel, or no reading the gate counts; and where `--audit`
names a file that is not an audit's JSON.

## The report's own references

`manuscript-guard review --report-check FILE.md [--passages FILE.yaml] [--lookup [--dry-run]
[--lookup-cache DIR]]` reads the report as the audit reads a Markdown paper (`audit.audit` with
`cited=True`): its reference list under a heading, told into entries by their numbers, each
entry's DOIs and PMIDs, and each citation in brackets with the sentence it stands in
(`auditing.cited`). With `--lookup`, each entry is asked about as `audit --lookup` asks
(`auditing.by_title.look_up_all`: a DOI or a PMID of the registries, an entry with neither by
its title in Crossref), and Europe PMC for each cited work's abstract (`auditing.cited.abstracts`),
kept only where `--lookup-cache` says. A line of a block quote, one that opens on `>` after any
spaces, is left out before the report is read, every line kept in its place (`check.unquoted`):
it holds the paper's words, as the skeleton quotes a finding's quote, and a number in brackets
in it, or an author and year, is the paper's citation, not the report's (round 1 of #1114). A
quotation opens where pandoc opens one (`blank_before_blockquote`, `check.quoted_lines`): at
the start, under a blank line, a heading, a rule or a fence, and goes on to a blank line. A line
opening on `>` under a line of a paragraph is that paragraph's, so a hard wrap's "> 0.05 [9]" in
the reviewer's own sentence is the report's citation, and the check says which lines it read
so (round 2 of #1114). A dry run checks all the rest and fails each cited work as not looked up, since it looks up none.
It is not a gate of `check`: the report is not the manuscript, and a referee's project need hold
no paper of the referee's own. It exits 1 where it finds one of these, and 0 otherwise:

- **a citation with no entry** (`report-citation-no-entry`): a number in brackets the list does
  not hold; and, as `report-citations-unread`, citations the reader could not hold to a list: a
  report that cites by number and has no numbered list under a heading, or cites by author and
  year, which is not read;
- **a cited work not looked up** (`report-reference-not-looked-up`): with no `--lookup`, or a dry
  run, every cited work; under `--lookup`, a work no registry asked knows, one whose registries
  did not answer, and an entry with no DOI or PMID whose title Crossref did not match to one work;
- **a cited work a registry marks retracted or withdrawn** (`report-reference-retracted`).

A work under an expression of concern is a warning (`report-reference-under-concern`), and so is
anything else a registry's record says against its entry, such as another title for its DOI,
said with the lookup's own words and severity (`report-reference-record`); one that is a failure
there is a failure here. A work one registry knows while another did not answer about it is a
warning (`report-reference-partly-looked-up`): what that registry holds of it, a retraction
among it, was not read. An entry the report never cites is a warning
(`report-entry-never-cited`).

## The passage behind each citing sentence

A reviewer who cites a work says what it found, and is held to that as an author is. Each
sentence that cites a work, with each work it cites, needs an entry in the report's passages
file: `--passages` names it, and by default it is the report's name with `.passages.yaml` for
`.md`, beside it. An entry, under `passages:` (schema `manuscript-guard/report-passages/1`):

```yaml
- sentence: Earlier work found the rate lower at higher doses [3].
  cites: 3                 # the entry's number in the report's References
  passage: higher doses were associated with a lower rate
  from: abstract           # or a stored copy's path, or record
  support: supports        # a person's reading, optional, with judged_by and judged_on
```

The sentence is matched on its words, folded as G7 folds a cited statement's
(`literature.passages.statement_words`) with each number in brackets taken out, so a work
cited beside it does not unhook it. `from` says where the passage was copied from, and that is
where it is looked for (`gates.quotations.words_in`, words left out marked `[...]`):

- `abstract`: the abstract Europe PMC holds for the entry's PMID or DOI, under `--lookup`;
- a path, from the passages file's folder: a stored copy (PDF, HTML, text), read as G7 reads a
  work's stored source (`literature.sources.read_source`); a copy under the project's
  `literature/` is named by its path;
- `record`, with `why`: only the bibliographic record could be checked, for instance a 1951
  paper with no abstract, or a formula that is not in its paper's abstract. The check says so
  plainly for the sentence, and fails nothing: a reviewer said why, in words a reader of the
  passages file can weigh. The work is still looked up.

It fails where a citing sentence has no entry for a work it cites (`report-passage-missing`),
where a passage is not in what `from` names (`report-passage-not-in-source`), and where it could
not be checked (`report-passage-unchecked`): no `--lookup`, Europe PMC holding no abstract, a
stored copy missing or unreadable. The way out of the last is a stored copy, or `from: record`
with its reason, not silence. A passage of fewer than four words is a warning, as a ledger
quote is, and so is one whose sentence the report no longer has (`report-passage-stale`). A
passages file that does not fit its schema fails, and nothing of it is read.

A passage found where it says, whose sentence the report holds, is compared with that sentence
as G7 compares a manuscript's: `claims.compare_pair(passage, sentence)`. A hedge, a limit or a
negation of the work's dropped, or a word moved up the ladder, is a warning
(`report-passage-claim-stronger`), and so is a move both ways (`report-passage-claim-moved`). That
is the reading which found the overstatement on 2026-12-15, and it is a warning, as every
claim-strength finding is (D2.1 of 2026-11-06): the words that moved are named, and whether the
sentence says more than the work is the writer's to decide. Only a person judges whether a
passage supports its sentence: `does-not` fails, `partly` is a warning, and a model's name as
`judged_by` fails (`report-judgement-not-human`), as in G7.

## What is sent, and the paper a journal sent

The report check sends nothing without `--lookup`. With it, it sends what `audit --lookup` sends
of a reference list: each entry's DOI and PMID, and for an entry with neither its title's words,
its first author's family name and its year; and each cited work's PMID or DOI to Europe PMC. Those
are the works the reviewer chose to cite, not the reviewed paper's. `--dry-run` lists every
request and sends nothing, and an agent runs it first and shows the person, and asks before the
real run, as for `audit --lookup`.

The skeleton quotes the reviewed paper, since each finding's quote is its words: it is kept as
the paper is kept, and the command says so on stderr. For a paper a journal sent the person to
referee, no text of it may leave the machine: the panel is read by local models only (route B
with Ollama models that run on this machine, never a cloud one), route A only by the person,
not by an agent whose model runs elsewhere, and no registry is asked anything built from the
paper. The review-panel skill and the paper-audit skill say so. The report's own lookups are not
built from the paper, so they may be run there too, once the person has read the dry run.

## Not done

- A citation by author and year in the report is not read (`report-citations-unread`): the
  report numbers its references, which is the form the toolkit can hold to a list.
- An abstract verifies only a passage that is in it. A passage from a work's body needs a stored
  copy, and `from: abstract` for words of the body fails, rightly.
- The skeleton reads one round. A review read across rounds is drafted from the last one, and an
  earlier round's findings are in that round's own report.
- Whether a cited work supports its sentence stays a person's reading; the check holds the
  passage to its source and the sentence to the passage's strength, and decides nothing more.
