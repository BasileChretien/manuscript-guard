# A reference is looked up once, and the answer is kept

Whether a cited work exists, is the work the entry describes, and still stands is a question
for the registries, and `check` must give the same answer offline in CI. So the question is
asked by a command of its own, `manuscript-guard lookup`, and the answer is written down:
one file per cited reference, `literature/lookups/<citekey>.yaml`, committed with the
paper. It holds the identifiers looked up, the digest of the `references.bib` entry they
came from, what each registry said, and the day it was asked. The pattern is the journal
profile's: retrieved, dated, and read as data. The gates read the record and never ask
anyone; `lookup` asks again only for a reference with no record, an entry changed since,
or an answer that did not come, and `--again` asks for all of them. `--dry-run` says what
would be asked and sends nothing.

A DOI is asked of Crossref, for the work's title, type, years (print, online, issued,
posted), container, volume, pages and article number, the notices that update it
(`updated-by`: retractions, corrections, expressions of concern, from the publisher and from
the Retraction Watch data Crossref carries), the notice it is (`update-to`), and the
published version a preprint became (`is-preprint-of`). It is asked of OpenAlex for its
`is_retracted`. Where Crossref does not know it, DataCite is asked, since a dataset's DOI is
registered there and not at Crossref; where neither knows it, the handle API of doi.org,
which every agency's DOIs pass through and which says only whether the DOI is registered. A
Crossref 404 alone proves nothing: JaLC, mEDRA and KISTI register DOIs Crossref never sees.
A PMID is asked of PubMed's ESummary on its own, and the record keeps the DOI PubMed holds
for it, so that a PMID naming another work than the entry's DOI can be seen. The DOI is
looked up as G7 reads it, undressed and in lower case. Since 2026-10-20 the record of a DOI
and of a PMID also keeps the work's authors as Crossref and PubMed list them (record
version 2); a record of version 1 is read as before, its authors not compared, and the next
`lookup` asks again for it.

A reference with neither a DOI nor a PMID is searched for by its title (`lookup/
unidentified`), since an invented reference usually carries no identifier and was until
then asked of nobody. PubMed is searched first with every searched word of the title in
its title field, `word[ti] AND ...`; where that finds no work of the title, a second time
with the first author in the first author's field, the cited year with one either side,
and any of the words: `family[1au] AND y0:y1[dp] AND (word[ti] OR ...)`. Crossref is
searched with `query.bibliographic` (the title's words, the first author's family name and
the year) and a filter to the cited year with one either side; OpenAlex with its `search`,
with a key, or without one while its free daily allowance has three searches' worth left.
The searched words are the title's with TeX and markup taken out, case and accents folded,
each once, words of one letter and the common ones (a list of 51) left out, at most twelve;
a British spelling stays as written, since the journal may have printed it so. Each search
keeps the works of its first ten answers that are at least half alike to the cited title
(below), with their titles, years, authors, DOI, PMID, type and notices, and the terms it
sent (`asked`), so that "no registry has it" can be read against what was asked. Nothing in
the search decides whether a work is the one cited; G7 does, offline. The search and the
rules G7 judges it by owe much to paper-preflight (`docs/adr/0002-verdicts-and-abstention.md`,
`docs/adr/0003-identifier-first-routing.md`, its rules REF003, REF010 to REF016 and
`docs/false-positives.md`; `ATTRIBUTION.md`).

Each answer ends `found`, `absent` or `unresolvable`. Only an answer in the shape the
service documents is either of the first two; a 429, a 500, a timeout, a redirect, or a 200
whose body is an error (`{"error": ...}` from the E-utilities, `"status": "failed"` from
Crossref) is unresolvable, with the reason, and never read as "not retracted". A 429's
`Retry-After` is obeyed once when it is 30 seconds or less. Requests to one host are at
least 0.2 s apart, and to NCBI 0.34 s, its limit without a key.

The shapes were checked on 2026-10-15 against each service's documentation and against live
answers: Crossref `/works/{doi}` (`status`, `message-type: work`, a 404 with a plain-text
body for an unknown DOI, `updated-by` and `update-to` entries holding `DOI`, `type`,
`source`, `updated`, a preprint's `relation.is-preprint-of`; a single record may be asked
5 times a second, 10 with a contact address, the limits Crossref's notice of 2026-07-21
kept from its change of 2025-12-01); OpenAlex
`/works/doi:{doi}` (`id`, `is_retracted`, `publication_year`, a 404 for an unknown DOI; a
key raises its daily allowance and is optional); DataCite `/dois/{doi}`
(`data.attributes.titles[].title`, `types.resourceTypeGeneral`, `publicationYear` as a
number, a 404); the doi.org handle API (`responseCode` 1 with HTTP 200, 100 with HTTP 404
for a handle that does not exist, 200 for a handle with no values); and ESummary in JSON
(`result.uids`, each PMID's `title`, `sortpubdate`, `pubtype`, `articleids`, and
`{"error": "cannot get document summary"}` under a PMID it does not know, with HTTP 200).
Crossref updates of the Retraction Watch kind write `expression-of-concern`, Crossmark's
own write `expression_of_concern`; the record reads both as one kind. Zotero flags retracted
items itself, from the same data, but Better BibTeX's JSON-RPC does not return the flag:
`item.search` gives CSL-JSON with no field for it (Better BibTeX 9.0.71, Zotero 9.0.6,
2026-10-15), so the lookup asks the registries and not Zotero.

The searches' shapes and habits were checked on 2026-10-20 against live answers:
- PubMed's ESearch (`esearchresult.count`, `idlist`, `errorlist.phrasesnotfound`,
  `warninglist.quotedphrasesnotfound`). A title sent as a quoted phrase, `"A method for
  estimating the probability of adverse drug reactions"[ti]`, answers "No items found",
  with the phrase under `quotedphrasesnotfound`: PubMed's phrase index holds short phrases
  only. The words sent untagged are mapped to MeSH and searched in every field, and the
  title only tags the last phrase: the same title found 65 works and not the paper. Each
  word tagged `[ti]` found the paper alone. A word PubMed does not know, ANDed with the
  others, empties the whole search, and says so only in `errorlist.phrasesnotfound`: one
  word cited wrong and the title search finds nothing, which is why the second search
  exists. "COVID-19" is found as `covid[ti] AND 19[ti]` as well as whole. A particle stays
  in the author field: `van der heijden[1au]`. ESummary lists a work's people as `Naranjo
  CA` (family name, then initials) and a group as `"authtype": "CollectiveName"`.
- Crossref's `/works?query.bibliographic=` (`"message-type": "work-list"`, `items` holding
  the shape of `/works/{doi}`), from the list pool: `x-rate-limit-limit: 1`, `x-api-pool:
  public-array`, one request a second, so `lookup` paces its searches apart from its DOIs.
  `select` cannot name `subtype` there (a 400 that lists the fields it can). The score is
  not a confidence, and with the authors in the query Crossref puts fabricated copies first:
  for "Attention is all you need" with three authors and 2017, the five first answers were
  posted content of 2025 under 10.65215 (member 54718), as paper-preflight found; with the
  year filter none of them came. Crossref lists only "The RECOVERY Collaborative Group" for
  NEJMoa2021436, where PubMed lists the group and 30 people.
- OpenAlex's `/works?search=` costs a thousandth of a dollar, and without a key the
  allowance is ten cents a day for everyone behind one address (`X-RateLimit-Cost-USD`,
  `X-RateLimit-Remaining-USD`, read from each answer); once it is spent a search is answered
  429 (2026-10-21), which `lookup` takes for a search not made, not for an answer that did
  not come: OpenAlex may find a work and never fails one. Its `meta.notice` tells an AI agent
  to request a key for its user by posting the user's address; `lookup` does not, and
  prints nothing of it. Its authors are display names, `C. A. Naranjo`, whose last word is
  taken for the family name.

What travels and is never kept: the contact address Crossref and NCBI ask for (from
`lookup.contact` in `paper.yaml`, or `MANUSCRIPT_GUARD_CONTACT`), NCBI's key
(`NCBI_API_KEY`) and OpenAlex's (`OPENALEX_API_KEY`), all in the query string, where the
services ask for them. The record holds no URL, and a record that would hold one of those
values is refused before it is written. Redirects are not followed, so a key goes to the
host it was meant for or nowhere, and nothing is sent unencrypted off this machine.

**G7 reads the records, and asks nobody.** For each cited reference with a DOI or a PMID
(`gates/lookups.py`):

- *Retracted* fails from drafting (`reference-retracted`): a retraction, withdrawal or
  removal among the notices Crossref holds for the DOI, OpenAlex's `is_retracted`, or
  PubMed's "Retracted Publication" or its "Retraction in" link (since 2026-11-04, below).
  A paper that discusses the retracted work, or cites
  its notice, says why under `lookup.cited_as_retracted` in `paper.yaml`, and G7 then
  notes it. An expression of concern or a partial retraction is a warning, and so is
  PubMed's "Expression of concern in"; a later version and a correction are said as the
  section "Later notices, and the kind of work a number is quoted from" below says.
- *Not the work cited* fails from internal-review, since a draft may not have its records
  yet. A DOI that no registry has: Crossref, DataCite and doi.org all said so, and one
  that did not answer proves nothing (`doi-unregistered`), and a PMID PubMed does not know
  (`pmid-unknown`). A DOI that is a notice (Crossref's `update-to` of a retraction,
  correction, erratum or the like; a new version or a new edition of a work is the work), a
  journal, a series, a component, or a whole issue or volume for an entry that does not
  cite one, and a PMID PubMed types as a notice (`reference-not-the-work`). A registered title that holds less than 85% of the cited
  title's words (`reference-title-mismatch`): the cited title is held to the registered
  one with its subtitle and to its original-language title, so a subtitle the entry left
  out costs nothing, and a subtitle the registry left out costs nothing either where the
  cited title holds 85% of the registered one's words and the registered one 85% of the
  cited main title's, of four words or more (two ESC guidelines cited with their task force
  in their title, as the journal prints it, failed here in the measurement below; Basile,
  2026-10-21: the DOI check takes the search's rule), and to PubMed's where PubMed gives the work the entry's own DOI, the
  English title of a paper Crossref registered in another language (round 1 of #253),
  once Crossref or DataCite has found the DOI: with neither, no title is compared; of
  Crossref's titles only the first is kept, so a further one is not compared; markup, TeX, case, accents and punctuation are folded (a tag or a
  command is part of the word it marks, `PM<sub>2.5</sub>` and `PM\textsubscript{2.5}`
  being "PM2.5", and an accent command keeps its letter, a dotless `\i` under it too), British
  spellings are read as American through G14's list, and no word is dropped for being
  short, since "CT" and "MRI" are the difference between two papers. A title mostly in
  another script than Latin is not compared. A cited year more than one off each of the
  print, online, issued and posted years (`reference-year-mismatch`). A PMID whose DOI at
  PubMed is not the entry's, or whose title is another (`pmid-names-another-work`).
- *The authors*, by family name only (`gates/authors`; Basile's four answers of
  2026-10-20). Every person the entry names must be on the work's list, and the first of
  them first on it; a name the registry lists and the entry does not is never said, since a
  list cut at six, "and others" and "et al." leave names out on purpose. A person counts as
  listed when Crossref's or PubMed's list has them, and as first when either puts them
  first. Where PubMed keeps no list of the work, a list every person of which the entry
  names, and shorter than the entry's, stops short, as Crossref's of a paper of three
  lists one (the measurement below), and the cited people after it are not said missing.
  None of the cited people on the lists fails from internal-review
  (`reference-authors-disjoint`): a real identifier or title with names made up is the
  usual shape of an invented reference (paper-preflight's REF010). The first not first, or
  some of the others on no list, is a warning (`reference-authors-differ`; REF011's
  shape): registries' lists have errors of their own. A group is never compared, on either
  side: a name braced whole in the .bib (`{World Health Organization}`), a registry's
  collective name, or a name holding a word only a group's has ("Collaborative Group",
  "Consortium"); and a list holding only a group says nothing of the people cited. Names
  are folded leniently: TeX, accents, case and apostrophes go, an umlaut is its
  transcription (ü and ue, ö and oe, ä and ae; ß and ss), and two names agree when their
  last words do or when the words of one, its particles aside, are all in the other's:
  "van der Berg" is "Berg", "García Márquez" is "García", "O'Brien" is "OBrien" (preflight's
  surname key). A cited family name is also found among a listed person's given names where
  those are two words or more and not initials: Crossref files George Davey Smith as given
  "George Davey", family "Smith", and a paper of the measurement below cites him as "Davey,
  SG". A list on which no cited person is found is read once more with family and given
  names the other way round, where the given name is a word, not initials. A work whose
  identifier names another title is not compared: its people are another work's.
- *A reference with no identifier* (`gates/searched`). A work a search found is the one
  cited when its title holds 85% of the cited title's words or more and the cited title
  holds 85% of the words of the work's main title (before a subtitle after a colon, a
  question mark or a dash, and without a "RETRACTED:" in front) or of its whole title, or,
  where the entry cites a subtitle the registry left out, when the cited title holds 85% of
  the registered one's words and the registered one 85% of the cited main title's, of four
  words or more (guidelines are printed with their task force in their title, and Crossref
  and PubMed leave it out); when one of its years is within one of the cited year; and
  when the cited first author is first on its list (where either side names no person, the
  authors are not compared). A full stop starts no subtitle: "Complementary Use of U.S.
  FDA's Adverse Event Reporting System …" is one title, and was cut at "U.S." until the
  measurement below found it. The rule is held both ways here, and
  one way for an identifier, because a search, unlike an identifier, finds every longer
  title that repeats the cited words: for "Dexamethasone in Hospitalized Patients with
  Covid-19" Crossref has "Faculty Opinions recommendation of Dexamethasone in Hospitalized
  Patients with Covid-19", and PubMed a dozen trials of tocilizumab with dexamethasone in
  their titles. A notice or an answer that repeats the title (a first word "Correction",
  "Erratum", "Comment", "Reply", "Re", "Letter" and the like, which the cited title does
  not start with; Crossref's `update-to`; PubMed's notice types) is never the work, nor a
  peer review, a grant, a component or a container, nor a DOI under 10.65215. Found, the
  work's DOI and PMID are offered in a note (`reference-found`), to be added in Zotero:
  nothing is written into the .bib, and once added the reference is checked by them. Its
  authors are compared, and a retraction, a withdrawal or a notice of concern it carries is
  said as for a reference with an identifier. A work of the title and the year whose first
  author is another person is the author check's: none of the cited people on PubMed's and
  Crossref's lists fails, and a list only OpenAlex keeps never fails, since its records can
  carry another work's details. No work of the title and the year fails from
  internal-review (`reference-not-found`), and only where it can be said: of an `@article`
  of 1966, when MEDLINE begins, to the year it was looked up, with PubMed and Crossref both
  asked and every registry asked answering. The message names the nearest work found, or
  the one of the title in another year. Anything else is a note listing each reference that
  could not be checked and why (`reference-unchecked`): a book, a report or a web page,
  which may be real and in no registry; a title too short to search for (fewer than three
  searched words), mostly in another script, or missing; a registry that did not answer. A
  real work no registry indexes, an internal report, a regional journal, a work cited by a
  translated title, is said so under `lookup.not_indexed` in `paper.yaml`, with the reason,
  and is neither searched for nor failed. The example's two references are invented, and
  its `paper.yaml` says so there.
- *Warnings*: a preprint published since or withdrawn, a volume or first page or article
  number that differs from Crossref's (`reference-details-differ`), pages that are a
  placeholder ("e000", "in press"), an entry changed since its lookup, the references with
  an identifier that were never looked up (one finding for all of them), and those looked
  up longer ago than `lookup.max_age_days` (365 by default). An answer that did not come is
  a note, and a lookup in which none came is a warning: nothing is known of that
  reference, retracted or not.
- *The record itself*: one whose `answers_sha256` no longer matches what it says fails from
  drafting (`lookup-record-edited`), since an edit by hand can take a retraction out; one
  dated in the future, one that is not a record, or one filed under another citekey fails
  from internal-review.

## Later notices, and the kind of work a number is quoted from

Since 2026-11-04 (Basile's design of that day, its section 2.1) a cited work is asked two more
questions, kept apart: has it been replaced or corrected since (currency), and is it the kind
of work a number should be quoted from (fitness). Both are read from registry facts in the
record and nothing else: no model, no score, and the age of a work alone is never a finding.
Each finding names the registry, the field and the day the record was looked up.

`lookup` writes records of version 3 (`manuscript-guard/lookup/3`). Beside what version 2
kept:

- PubMed's links from the work to later ones, from ESummary's `references` list: "Update in",
  "Erratum in", "Comment in", "Expression of concern in" and "Retraction in", each with the
  PMID it points to and PubMed's reference to that work (`links`). The links that point the
  other way ("Comment on", "Erratum for") are not kept. `search` reads the same list for its
  retractions, concerns and later versions through the same parser (`sources.links`), and
  says what it said before.
- For an entry with a DOI and no PMID, one exact ESearch for the DOI in PubMed's `[doi]` field
  (`"10.1056/NEJMoa2021436"[doi]` gave PMID 32678530 alone on 2026-11-04). Where it gives
  exactly one PMID and that PMID's record holds the DOI, the record keeps it with its ESummary
  in a block of its own (`sources.pubmed_by_doi`); no PMID is `absent`; several, or one whose
  record holds another DOI or none, is `refused`, with the reason, and none is kept. That block
  is read for publication types and links only, never by the checks of whether the entry names
  the work (title, year, authors, details, `pmid-names-another-work`, `reference-not-the-work`).
  `lookup --dry-run` counts the one or two requests each such DOI adds. `audit --lookup` does
  not ask it.
- Crossref's dates as far as it gives them (`dates`: "2021", "2021-03", "2021-03-14"), beside
  the years, for comparisons at the finest precision both sides have. A month or a day that is
  none ends the date there.

A record of version 2 is read as before, its authors compared, and the next `lookup` asks
again for it, "looked up before PubMed's links were kept".

G7 then says:

- `reference-updated`, a warning: Crossref's `updated-by` lists a new version or a new
  edition, or PubMed's record lists "Update in". Crossref's kinds of update are the twelve
  its Crossmark documentation lists ("Participating in Crossmark", read 2026-11-04).
- `reference-corrected`, a note: Crossref's `updated-by` lists a correction, a corrigendum,
  an erratum, an addendum or a clarification, or PubMed's record lists "Erratum in". Only
  `updated-by`: a DOI whose `update-to` names another work is the notice itself, which is
  `reference-not-the-work`. A retraction and a concern keep their own findings, which
  PubMed's "Retraction in" and "Expression of concern in" now also give.
- `number-from-secondary-source`: a value of the literature ledger (or of `attested.yaml`,
  where it names a citekey) quoted from a work by what PubMed's types say of it exactly. The
  types are read from the record of the entry's PMID, else from that of the PMID PubMed gives
  its DOI (`publication_types` in `gates/lookups.py`, which other checks read too), and
  NLM's generic types (Journal Article, English Abstract, Introductory Journal Article, the
  Research Support types; nlm.nih.gov/mesh/pubtypes.html, last reviewed 2026-07-01) are set
  aside: they say nothing of the kind of work. Where every other type is Editorial or
  Comment, a warning. Where every other type is Review, Editorial or Comment, Review among
  them, a note, which says that a work typed only as a review may be a systematic review
  indexed before PubMed had a type for one. Anything else says nothing: a letter, which may
  report data of its own; a guideline that reviews; a systematic review, a meta-analysis or a
  study of any design beside the others. Round 1 of #493 narrowed the rule to this from one
  that warned of every review, letter or comment not typed as a study or a synthesis, which
  warned of a research letter and of a guideline typed Practice Guideline and Review. One
  finding names every value quoted from one work, in the ledger. A record edited by hand, or
  looked up under other identifiers than the entry has now, types nothing.

## Measured on real papers, 2026-10-21

What G7 says of references was measured on published reference lists, in the way
paper-preflight measures its own (`evals/README.md` there): papers chosen mechanically,
every warning and failure judged by hand against the registries' records and the open web,
and the false alarms counted per 100 references. A finding is a false alarm where what it
says of the reference is untrue: the work exists, it is the one cited, its authors are the
ones cited. Network runs are by hand and never in CI; the scripts and the corpus stayed in
a scratch folder.

The corpus: for each of eight journals (Drug Saf, Pharmacoepidemiol Drug Saf, Clin
Epidemiol, Eur J Epidemiol, BMC Pharmacol Toxicol, Front Pharmacol, Br J Clin Pharmacol,
Clin Pharmacol Ther), the first two open-access research or review articles in PubMed
Central published in March or April 2025, in PMC's order, with 20 references or more: 16
papers, 740 references, their JATS converted to BibTeX (674 with a DOI, 668 with a PMID,
57 with neither, 14 of those journal articles). Each paper was run twice: as published,
and with every DOI and PMID taken out, so that all 740 were searched for by their titles.
`lookup` then `check --stage internal-review`: the searches with the queries this pull
request ends with, and `check` re-run offline after its last change to G7; OpenAlex's free allowance had been spent by the earlier runs, so it was asked for none
of them, and every verdict rests on PubMed and Crossref.

With the identifiers taken out, 683 of the 740 were found; every identifier offered was the
one the paper published (642 DOIs, 635 PMIDs) or a correction of it (3: a DOI of the wrong
article, a supplement's DOI, version 1 of an article cited by version 2's title), and 21 were
found without one being offered, the copy cited not told apart. 44 were not checked (books,
reports, web pages, short titles).

| | references | false alarms | per 100 | unclear | real problems |
|---|---|---|---|---|---|
| this check, as published | 740 | 5 (4 failures, 1 warning) | 0.68 | 3 | 1 |
| this check, identifiers taken out | 740 | 8 (7 failures, 1 warning) | 1.08 | 3 | 4 |
| G7's checks of an identifier, as published | 740 | 6 failures | 0.81 | 0 | 10 |
| all of G7's reference checks, as published | 740 | 11 (10 failures, 1 warning) | 1.49 | 3 | 11 |

What the false alarms of this check were: three real works in venues no registry indexes
(World J Pharm Sci, the Ethiopian Pharmaceutical Journal, a congress poster cited as an
article), each `reference-not-found` until `lookup.not_indexed` says so; three titles
typeset otherwise than the registry's, two "mRNA‐1,273" for mRNA-1273 and one with a word
broken by hyphenation, read as no registry having the work; George Davey Smith cited as
"Davey, SG" (`reference-authors-disjoint`); and a group's name holding "and" written without
braces, which BibTeX reads as two people (`reference-authors-differ`). The unclear three are
articles in small journals (Mediterranean J Pharm Pharm Sci, West Afr J Pharm, J Infertil
Reprod Biol) found neither in a registry nor on the open web. The real problems: a 2018
article cited as of 1982 (twice, from "Soc Sci Med (1982)" in the paper's own XML), a JAMA
article cited as Sci Eng Ethics 2004, and a one-author commentary cited with three more
authors from another paper. The identifier checks failed six times falsely, all from before
this pull request: the two "1,273" titles and the hyphenated one again, a title with its
series appended after a full stop, and two DOIs that are aliases of the one PubMed gives;
their ten real problems were wrong DOIs, years and PMIDs in the papers' lists. Their
`reference-details-differ` warnings (51) were not judged one by one: about a third are the
registries' formatting ("Volume 15", an e-locator, an article number against a page range),
the rest mostly the papers' own XML (first pages losing a digit, an issue for a page).

The first runs of this measurement changed the rules before these figures were taken: a
full stop no longer starts a subtitle (U.S. FDA), a subtitle the registry left out no
longer counts against the cited title, in the search and in the identifier check (two ESC
guidelines), a family name among the given names is found (Davey Smith filed as given
"George Davey"), a list Crossref cuts short is not names missing, a record naming nobody
gives way to one naming the first author (NEJM's letters filed under the article's title),
records differing in no identifier are one work, PubMed's stopwords are not searched for,
"Jørgensen" folds to plain letters, Crossref is sent the whole title, and an OpenAlex 429 is
a search not made. paper-preflight reports 0.79 false alarms per 100 references on
held-out arXiv papers with its own checks; the figures are not of the same thing.
