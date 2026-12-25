# A cited work is held to newer evidence by fixed rules

The currency half of the reference-currency design (2026-11-04, its sections 2.2 to 2.6, all
seven of its decisions as recommended): has the cited work been overtaken? This part holds
the records, the rules and G7's reading of them, with no model and no network. The recorded
searches and their replay, the proposals as Word comments and the unattended run come after
it, each with the options of `references` it needs.

**The protocol.** A reader frames the claim as a question (F1), which picks a scale of the
hierarchy (F2). For the cited work and each candidate a search found, the reader fills fixed
fields, each with a quote of the work's stored abstract or text, word for word: R1 the level
on the scale, R2 whether the population, the exposure and the outcome are the `same`,
`different` or `unclear`, R3 whether it `supports` the sentence, `contradicts` it or
`neither`, R4 a synthesis's search end date. The rules (`currency/rules.py`, one pure
function) decide:

- K1: a candidate with no works record, retracted, withdrawn, under concern, or a preprint
  whose published version is known, is out. K2 the level, 1 the strongest; K3 `same` on all
  of R2; K4 recency, at the same or a stronger level; K5, for a sentence that quotes a
  number the literature ledger records from the cited work, the primary study only: no
  synthesis replaces it, at whatever level, since a number is cited from the study that
  measured it (`number-from-secondary-source`); a synthesis against the sentence may still be
  added. Basile chose this, "primary only", on 2026-11-04 (item 6 of round 1 of #499), over a
  primary study put first at one level only. The sentence quotes such a number where it
  binds a value the ledger, or attested.yaml, records from the cited work, `{{lit.key}}`, or
  writes its display as words of their own, the ledger read as `number-from-secondary-source`
  reads it (`lookups.values_quoted_from`); a year, another digit, or another work's value is
  not one.
- D1 `replace`: a candidate passes K1, is `same` on R2, does not contradict the sentence,
  and is at a stronger level, or at the same level with a search end date after the cited
  work's publication; dates compare at the finest precision both have, and equal there is
  not after. D2 `add`: it contradicts the sentence at the same or a stronger level. D3 `keep`
  otherwise. D4 `uncertain`: two readings disagree on the hierarchy, the scale or the cited
  work's level, or, for a candidate that passes K1, on what can change what the rules give:
  R2 always; where R2 is `same` on all three, whether the candidate is weaker than the
  cited work; for one that is not weaker, its level, which ranks it, and whether it
  contradicts the sentence; and at the cited work's level, not contradicting it, whether
  its search ended after the cited work was published. A weaker candidate's exact level or
  stance, `supports` against `neither`, and two search end dates on the same side of the
  publication may differ. A candidate one reading names and the other does not is a
  disagreement. Basile chose this on 2026-11-05 (item 3 of round 2 of #499). Before it,
  every field of every candidate was compared (#499 as opened), and then R2, the exact
  level and stance where R2 was `same`, and the raw search end date at the cited level
  (round 1), so that a weaker candidate read at two weaker levels still made a clear
  `replace` `uncertain`.

Settled here, where the design left it open: the rules decide nothing from one reading, so
that a change is proposed only where two agree, and a reading counts once, by its reader and
its number (a copy filed under another name is `currency-record-edited`). A reader's further
reading of an entry counts as one more, so one model read twice in two fresh contexts gives
two; a reading filed with `references --reading FILE --replaces N` corrects its reader's
reading N instead, and the gate, the rules, the cutoff and `check`'s summary all read it in
that one's place (`records.current`). The latest reading of each reader was the other choice,
and was not taken: it would have made one model read twice one reading. A replaced reading
stays filed and sealed; one edited is still `currency-record-edited`. `--reading` refuses a
reading any of whose quotes G7 would refuse, each named, so that one is not filed to fail:
a quote starts and ends at a word's edge, a hyphen-joined word whole, as a passage's does
(`quote_in`); a quote of a work nothing is stored of is filed, and G7 notes it unchecked
(found taking the athlete-leakage study through the loop, where a registry had turned a
dash into a hyphen). A candidate that
contradicts the sentence is added and never put in its citation's place, and where one
candidate gives `add` and another `replace`, the entry is `add`, since the contradiction is
what the author has to read first. The rule ids a decision records are `K1, K2, K3`, the D
rule, and `K4` or `K5` only where it decided: K5 where it set a synthesis aside, K4 where
recency chose or D1 rests on the date. No
decision is written, and none of the rules' is checked, while the works store holds no sound
record of the cited work or of a candidate a reading names: K1 would put such a candidate
out and write `keep` from an empty store (round 1 of #499).

**The hierarchy** is the Oxford 2011 Levels of Evidence (`data/evidence_hierarchies.yaml`),
seven scales after the table's questions (`frequency`, `diagnosis`, `prognosis`, `benefit`,
`harms-common`, `harms-rare`, `screening`), levels 1 to 5, and 1 to 4 where the table gives
a row no fifth (`frequency`, `prognosis`). The Centre's site grants no
licence to copy the table, so the file holds ids and descriptions in this project's own
words, with CEBM's citation for the table and its introductory document (ATTRIBUTION.md). A
project may name its own in paper.yaml, `references.hierarchy`, in the same shape.

**The records.** `literature/currency.yaml` holds one entry per citing sentence and work: a
stable id (`c1`, `c2` ...), the sentence, the key, the question, who marked it, the decision
(`action`, `candidate`, `rules`, `by`: `rules` or a person with `why`, `decided_on`) and the
answer to a proposed change (`accepted`, or `refused` with the person and the reason; its `by`
is a person, never `rules`). The dates are `decided_on` and `answered_on`, never a key `on`, which YAML reads as `true`. The
search, works and reading records live under `literature/currency/` and are the tool's,
each sealed by a digest; a reading is written once, numbered as its reader's next of the
entry, as a panel's reading is filed (its writer is copied, since nothing a gate imports may
import `panel/`). The works store is out of git by default: `references` writes its
`.gitignore`. A DOI is folded to lower case wherever a reading or a works record names a
work. An entry belongs to the sentence citing its work whose folded words are its own, as a
passage does, or, where none is, to the one citing it that holds most of them, half or more
(`NEAR`); with neither it is unplaced.

**Acceptance by citation** (design 2.5): an unanswered `replace` or `add`, or one refused only
by a reply in Word, counts as accepted,
and nothing is written, once a sentence matching the entry's words, the same or `NEAR`,
cites a key whose DOI or PMID in `references.bib` (`doi_of`, `pmid_of`) is the candidate's:
the author added the work to Zotero and ran `sync-bib`. Exact words first (Basile, round 4
of #499): the one sentence whose folded words are the entry's, citing the old work, the
candidate or both, is the entry's own; it accepts if and only if it cites the candidate, and
the entry is placed on it, so a `replace` done is not unplaced. Where two or more such
sentences cite either, none accepts. Only where no sentence has the entry's words does
`NEAR` decide: the sentence citing the old work that holds most of them is the entry's, and
accepts only by citing the candidate too, so a copy elsewhere that holds most of its words
and cites the candidate accepts nothing (rounds 2 and 3); failing that, the sentence citing
the candidate that holds most of them accepts, and the entry is placed on it.

**Scope.** The claims an entry marks, and each citing sentence of the main text or the
supplement, Markdown or LaTeX, that cites a work whose lookup record says a later version
came since or a preprint was published (`lookups.currency_facts`, what gives
`reference-updated` and `preprint-published`).

**The gate** reads the records only:

| Finding | When | Level |
|---|---|---|
| `currency-record-missing` | a claim in scope has no entry, or its entry no decision ("marked, not searched", "read once") | a note while drafting, a warning from internal-review, a failure at submission under `references.currency: required` |
| `currency-record-stale` | an entry's newest search is more than six months old | warning, failure at submission |
| `currency-record-edited` | a search, works, reading, reply or assessment record no longer matches its digest or its schema | fails from drafting |
| `currency-reading-invalid` | a sealed reading names a hierarchy, scale or level the hierarchy in force lacks, or another cited work | fails from drafting |
| `currency-quote-not-found` | a reading's quote is not in the work's stored abstract or text | fails from drafting |
| `currency-quote-unchecked` | nothing stored to look in, or no works store in this checkout | note |
| `currency-decision-mismatch` | an entry decided by `rules` says other than the rules give from its readings | fails from drafting |
| `currency-decision-not-human` | a decision's or an answer's `by` names a model | fails from drafting |
| `currency-change-unanswered` | a `replace` or `add` nobody answered | warning, failure at submission; a person's |
| `currency-uncertain`, `currency-entry-unplaced` | the readings disagree; no sentence matches | notes |
| `currency-candidate-retracted` | a work the decision keeps or proposes is retracted, by its works record | fails from drafting |
| `currency-reply-missing` | an answer from a reply in Word lacks the reply's sound record or an assessment of it as a refusal, or is not of the reply's day or of the proposal its comment showed | fails from drafting |
| `currency-reply-quote-not-found` | an answer from a reply gives a reason that is not its assessment's quote, whole and word for word in the reply | fails from drafting |
| `currency-reply-not-a-person` | an answer from a reply whose author is no person of authors.yaml, or is signed by another | fails from drafting; a person's |

`currency-reading-invalid` is a code the design did not list: a reading the rules cannot read
is neither edited nor a mismatch. `currency-decision-not-human` is the author's to answer, as
`currency-change-unanswered` is. The hook asks before an agent's edit changes a person's
decision or any answer, before `references --refuse`, and before `references --mark ... --id`
puts an entry a person decided or answered on another sentence, or puts one whose proposed
change nobody answered on a sentence citing the work it proposes, which would accept the
change (Basile, 2026-11-05); it asks too where currency.yaml or references.bib cannot be
read. `check`'s literature line says how many entries the rules decided and from whose
readings, and how many a person did.

**The command**, `references`: alone, a row per claim in scope; `--explain ID`, which
says how many readings are filed and what the rules give, and prints the readings' fields
and quotes only with `--readings`, since a reader runs it before reading and each reading is
made without the others: a work only a reading names is counted, not named, and where
`references.bib` gives the cited work no DOI or PMID, its id is the first reading's own, and
the cited work is named by its key (Basile, 2026-12-14); `--mark
"WORDS" @KEY` (with `--id`, an entry no sentence reads as put on the sentence again, `KEY`
the entry's work or the one it proposes); `--reading FILE`, which holds the
reading to its schema, the hierarchy and its entry, files it, and writes the rules' decision
once two are filed and the works store holds every work they name, leaving a person's
decision as it is and refusing a reading that would change a proposal a person answered;
`--refuse ID --why ... --as PERSON`, refused where the proposal is answered already.

**Proposals in Word** (design 2.5, PR 5; Basile, 2026-11-04 and 2026-11-05).
`references --comments` writes each proposal nobody answered and the manuscript has not
accepted as a Word comment on its citing sentence, in a copy for the authors built offline
into `build/currency/suggestions.docx` (and `-supplementary.docx` for one in the
supplement), as `review --suggestions` builds its own. Normal and submission builds carry no
tool comment, so blinding is untouched. A copy in which someone answered is itself copied
before the command writes it again (`build/kept.py`). A LaTeX manuscript is refused, and its listing still
works. The comment is by `manuscript-guard (references)`, never a person or a model, and
says what is proposed, the work (its DOI or PMID, title and year from its works record), the
decision's reason and rule ids, one quote of the first reading for each of R1 to R3, each cut
at 200 characters, and how to answer: cite the work to accept, reply to refuse. Nothing else
of the abstract.

The comment is written alone, with no tracked change (`tracked.Placement.comment_only`), over
the sentence's words as the build printed them (`currency/comments.anchor`): the sentence is
found once in its paragraph's source, read as Word shows it with each value and citation as
the build printed it (`roundtrip._read` with the marked build's extents), and those words are
found once in the printed paragraph, as typed or as pandoc typesets them. Only the comment's
two ends have to be in plain text: a field or a link may stand inside its range, which moves
no run. A sentence found twice, an unplaced entry, a paragraph the build does not mark, or a
works record missing, gets no comment, and the command lists each with the reason. `_check`
still holds the document to the build with every change accepted and every one rejected.

What the document records of its comments is a list in a property of its own,
`manuscript-guard-currency-<k>`, so that a version reading only `manuscript-guard-suggestions`
never refuses it: for each, the entry, a digest of the decision (action, candidate, rule
ids), the comment's author, a digest of its words as written, and the day. `import` knows a
currency comment by property, author and digest, so neither it nor a reply to it is filed as
a co-author's comment; a co-author's comment elsewhere is filed as before. Each reply is
filed, whatever becomes of the edits, under `literature/currency/replies/<id>.<n>.yaml`, as
Word kept it (the name Word gives its author, the date, the words), sealed by
`reply_sha256`, once: a reply filed already is not filed again. It decides nothing.

A reader (the agent through the word-roundtrip skill, a person, in PR 6 the models) records
what a reply says: `references --assess ID --reply N --says refuses|agrees|other --quote
"..." --as READER`, written once per reader and sealed by `assessment_sha256` beside the
reply, the quote held to the reply word for word and whole: a reply is short and to hand, so
its quote leaves nothing out (no `...`, `…` or `[...]`, which could make "I do not refuse
this" read "I do ... refuse this"), carries no `[sic]`, and has a letter or digit in it
(round 1 of #531). `refuses` makes the entry's answer
`refused`, `by` the replier as authors.yaml names them, `why` the quote, `answered_on` the
reply's date, with `reply` and `assessed_by` (the answer's schema gained the two). The
replier is a person of authors.yaml by full name, folded for case and composed form; a
model's name, a name no author has, or no name, is refused with nothing written, and the
listing says why. The hook asks before an agent runs `references --assess ... --says
refuses`. `agrees` answers nothing: the listing and `--explain` say "agreed in Word, not yet
cited". `other` is listed for the authors. A reply to a proposal that has changed since the
copy was written (another decision digest, or no proposal now) is filed and answers nothing,
and the listing says the proposal changed; a reply never changes an answer given already.
Accepted by citation and refused by a reply, in either order, the manuscript wins: where the
sentence cites the candidate first, the assessment is filed and no answer is written; where
the reply's refusal is the answer already, citing the candidate afterwards accepts the
proposal all the same (acceptance by citation passes over an answer from a reply, not a
person's own). Either way the listing shows the reply beside the acceptance. Room is
left for PR 6, where two assessments will have to agree: a reply takes one assessment per
reader.

G7 holds an answer from a reply to its records, each failing from drafting:
`currency-reply-missing` (the reply's sound record, or a sound assessment of it by
`assessed_by` as a refusal, is not there; or the answer's `answered_on` is not the reply's
day, or the reply's decision digest is not the entry's decision now),
`currency-reply-quote-not-found` (the answer's reason is not the assessment's quote, or not
in the reply word for word and whole), `currency-reply-not-a-person` (the replier is no
person of authors.yaml, or the answer is signed by another; the author's to answer). A reply
or assessment record that no longer reads as filed is `currency-record-edited`, with a hint
of its own kind: delete it and import the document again, or assess the reply again. Since
re-assessing is refused while the answer stands, and `--refuse` too, the reply codes' hints
say to take the answer away first, an edit the hook asks about. Because the gate holds the
reply to the decision digest, rule ids included, a reading after which the rules give the
same action and candidate from other rules is refused where the answer came from a reply, as
one that changes the proposal is: the reply refused the proposal its comment showed.

Each reply is known at import by its comment's id in Word as well as its words (`word_id`:
the `w14:paraId` of its first paragraph, by which Word ties it to its comment), so two
replies of the same words to one comment are two replies; and its words keep its paragraphs,
a line to each (`replies._paragraphed`; `tracked.comments_of`, which the panel's records
read, still joins them with a space).

## The searches are recorded, and run again as recorded

`references --search ID --terms "TERMS" --as WHO` runs every search of the protocol for one
entry and records each (design 2.2, sources S1 to S8). Basile settled four things on
2026-11-04 and 2026-11-05. The reader writes the terms: the agent through the
`literature-currency` skill, a model unattended, or a person, and `--as` names who, refused
when it names nobody. Nothing derives them from the sentence or from MeSH, and there is no
list of keywords anywhere. The terms are held to `search`'s rule for a query, one function
for both (`lookup/search.folded_query`): whitespace folded, at most 300 characters, so that
a sentence of the manuscript pasted in is refused. `--question` writes the entry's
`question` (F1), here and on `--mark`; it is kept in the entry and never sent. Every
candidate is read as supporting the sentence, contradicting it or neither (R3), and the
reader may add one query of its own aimed at contrary findings, `--against`, recorded as S8.
Each source keeps ten works at each step, or `references.search_limit` in `paper.yaml` (1 to
50), and the record keeps the source's own count beside them.

The steps, in order:

- **S1, forward from the cited work.** PubMed's "Update in" and "Comment in" links are read
  from the cited work's lookup record (schema 3) and not asked again; the record says which
  lookup record and of what date, and that date is its `searched_on`. The reviews OpenAlex
  lists as citing the work (`filter=cites:W…,type:review`, `sort=publication_date:desc`),
  after one request by DOI for its OpenAlex id, which the record then keeps, so a replay
  does not ask for it again. A cited work with no DOI is not asked of OpenAlex; one PubMed
  has no record of is not read there; each is recorded as `not asked`, with the reason. A
  claim whose cited work has no current lookup record is refused, and the author is told to
  run `lookup`.
- **S2, syntheses on the question.** PubMed with `systematic review[pt]`, Europe PMC with
  `PUB_TYPE:"systematic review"`. OpenAlex types no systematic review and is recorded as not
  asked, as `search` says it.
- **S3, primary studies since the cutoff.** The cutoff is the later of the cited work's
  publication date (its works record) and the newest search end date a filed reading gives
  for a synthesis an S2 search of the entry found (R4); before any reading, the cited work's
  date, so the steps do not wait on each other. Where the cited work's record could not be
  fetched and the store holds none with a date, S3 did not answer: no record is written
  and the run exits 1, rather than a "not asked" that a replay would never run again
  (round 1 of #530). A dry run says S3 is asked from the date the fetch, run first, gives.
  A date of any precision is asked from the
  first day it names, at each source's finest filter: PubMed `mindate` (`2019/03/01`),
  Europe PMC `FIRST_PDATE:[2019-03-01 TO 3000-12-31]`, OpenAlex `from_publication_date`.
  The record says the cutoff and what gave it. Syntheses are not filtered out; the rules
  deal with them.
- **S4, ongoing trials.** ClinicalTrials.gov API v2, `GET /api/v2/studies` with the terms as
  `query.term` and `filter.overallStatus` set to the statuses of a study under way
  (not yet recruiting, recruiting, enrolling by invitation, active and not recruiting),
  paced at the host's 1.2 seconds as the lookup of registrations is. Recorded as `pending`
  with the NCT numbers, never as candidates. The shape was read from a live answer on
  2026-11-05: `totalCount` with `countTotal=true`, and `studies[]`, each with
  `protocolSection.identificationModule.nctId`.
- **S5 and S6** are not run: grey literature and a semantic tool's suggestion are a reader's,
  filed by hand. **S7**, no candidate from memory, is the skill's rule.
- **S8**, with `--against`: the reader's query run as S2 and as S3.

**The records.** One for each step and source, `literature/currency/searches/<id>-<n>.yaml`,
numbered as the entry's next and written once, as a reading is; a name already taken is never
written over. Each holds the step (and for S8 the step it ran as), the source, its status
(`run`, `not asked` with the reason, or `pending` with the trials), the terms as sent and who
wrote them, the request as sent without its key or contact address, the filters, the cutoff,
the date, the source's count, the candidates by DOI or else PMID with the cited work left
out, and how many works came with neither, which no record can name. A source that did not
answer writes no record: a record of a search that did not happen would make the entry look
searched. The command says which, and exits 1. Only a search that was asked, `run` or
`pending`, counts as one: `currency-record-stale` reads its date, and "searched (n)" counts
it; a `not asked` record, filed the day of a run where nothing answered, freshens nothing
(round 1 of #530). A record whose name is not its entry and its number is
`currency-record-edited`, as a reading so named is: a copy keeps its seal. An entry no
sentence reads as is not searched for; the command says to put it back with `references
--mark ... --id` first.

**The works store** is filled for the cited work, first, and for every candidate: Europe PMC's
core record (the abstract, `pubTypeList`, `firstPublicationDate`, "Retraction in",
"Expression of concern in", "Preprint of"), Crossref where there is a DOI (its dates, the
notices that update the work, `is-preprint-of`), PubMed's ESummary where there is a PMID
(publication types, "Retracted Publication", the retraction and concern links), and
OpenAlex's `is_retracted` where there is a DOI. ESummary is asked 100 PMIDs at a time and
OpenAlex 50 DOIs. `publication_types` are PubMed's where it answered for a PMID, else Europe
PMC's; `published` is Crossref's date where there is a DOI: `issued`, the earlier of print and
online at the coarser's precision, or the finer of online and print where it agrees with
`issued` at `issued`'s precision (a print year 2019 and an online day 2019-06-03 give the
day), else online, print or posted; without a DOI, Europe PMC's first publication date.
A work known by its DOI alone is asked of PubMed by the PMID Europe PMC gives it, for its
types and links only. OpenAlex saying nothing of `is_retracted` is no answer, and a
preprint's `is-preprint-of` is read as a DOI or not at all; a record its schema refuses is
said, and the other works are still written (round 1 of #530). The cited work is asked of
PubMed by the PMID
its lookup found for its DOI (`pubmed_by_doi`), for its types only: that PMID is not written
among its identifiers. Any source saying retracted, withdrawn or under concern counts. A works
record is the one record written over, sealed afresh each time, since its facts change; but
only where every source asked answered and one knew the work. Where one did not answer, the
record held stays as it was, since a lookup that did not work says nothing, and never "not
retracted".

**Replay.** `--replay ID` runs the newest recorded search at each step and source again, with
the query, filters and cutoff as recorded (`replay_of` names the record), refreshes the works
records of the cited work and of everything found, and lists the works new since the last
run. A search recorded as not asked is not run again; `--search` frames them afresh. `--dry-run`
on either prints each request and sends and writes nothing.

**What leaves the machine:** the terms, and the identifiers of the cited work and of the
works found. The question is not sent, and no sentence of the manuscript is. The command's
help says so.
