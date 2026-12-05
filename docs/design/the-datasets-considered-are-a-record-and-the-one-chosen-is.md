# The datasets considered are a record, and the one chosen is held to it

A project chose its data before anything in the toolkit spoke: the custodian's rules were
declared in `paper.yaml` once someone remembered them, the plan named a source in its own
words, and the Data availability statement was written at the end from memory. What the
choice rested on, which datasets could answer the question, how each is reached, at what
cost and delay, on what terms, was nowhere. A source chosen for its variables and found
afterwards to take nine months and a committee, or to forbid a count below eleven, costs a
project its schedule or a table, and both were on the custodian's page before the choice.

`design/data_sources.yaml` is that record, written with the author by the data-sources skill
and modelled on the journal shortlist (Basile, 2026-10-21, question box, every option as
recommended and the plan check besides). It is held to a schema
(`contracts/schemas/data-sources.schema.json`): the question and what the data must hold,
stated by the author first, with their name and the date; the candidates, each with its
custodian, what it covers (the variables by the names `design/data_dictionary.yaml` gives,
where the project keeps one; nothing reads the dictionary, so neither depends on the other),
its route (`open-download`, `registration`, `application`, `data-use-agreement`, `authors`,
`commercial-licence`), its cost, delay and terms; the ranking, the decision and who made it,
the reasons for the candidates rejected, the messages drafted for the author to send, and
what came of each request. The skill searches catalogues and custodians' pages, proposes, and
drafts; it never chooses, applies, accepts terms or sends.

**Each access claim has its source.** A claim names the fields it is the evidence for
(`about:`) and carries either the page's words, its URL, the date it was read and the page
stored as text in `design/data_sources/pages/`, or the person who said it and when, from a
call or a letter. G12 holds a quote to its stored page as G4 holds a journal profile's
(`_on_page`: folded for case, spacing and typography, and not part of a longer word or
number), and says a quote that is not there (`data-source-quote-not-on-page`), a page not
stored (`data-source-page-not-stored`), and the fields of a candidate's `access:` and
`terms:` that no claim names (`data-source-unsourced`). A chosen source whose route is not
known is said (`data-source-route-unknown`): the choice was to be made with it known. An id
named where no candidate has it (`data-source-unknown`), one given twice
(`data-source-id-repeated`), a model named where a person states, chooses or sends
(`data-source-not-a-person`, by G7's list of names) and a record out of shape
(`data-sources-schema`) are warnings; a record with no decision is a note
(`data-source-undecided`), since nothing is then held to it.

**The choice is held to the rest of the paper.** Three things read it, each built in the
first pull request as Basile chose:

* `paper.yaml`'s `custodian:`. G2's small-count check reads the minimum only from there, and
  `review --run`'s refusal reads `restricts_sending` only from there, so a rule the record
  holds for a chosen source and `paper.yaml` lacks is a check that never runs.
  `custodian-rule-undeclared` says so, for the largest minimum among the chosen sources and
  for any of them that forbids sending; a minimum smaller than the record's is not the
  custodian's. It is the one finding here that fails: a warning while the paper is written,
  a failure from `internal-review`, the stage at which `count-below-minimum` fails. The gate
  is told the stage and gives the severity itself, since a failure demoted before its stage
  is a note, and this is to be seen from the start.
* The plan. Its Population or Data source section, subsections included, names a chosen
  source by its name, another name or an identifier, or G12 warns (`plan-source-unnamed`).
  A plan without the section is `plan-section-missing`'s.
* The Data availability statement, in G4: it names each chosen source, or a cited dataset's
  DOI names it (`data-statement-source-unnamed`), and it does not say the data are had on
  request where anyone may download them, nor that they are publicly available where
  somebody decides access (`data-statement-route-differs`). The statement is read sentence
  by sentence for "on request" and "from the corresponding author", and for "publicly",
  "openly" or "freely" available and their like. A warning rests on a strict reading: the
  phrase, with no denial anywhere before it in its sentence ("not", "cannot", "never",
  "neither", "nor", "no", "none", "nothing", "without", "-n't"; "at no cost" and "no-cost" deny
  nothing). Three rounds of review each found a denial that a clause boundary or a window of
  words cut off, "are not, however, publicly available" (round 1), "generated no new data,
  and the archive is publicly available" (round 2), "None of the claims, prescriptions, and
  records are publicly available" (round 3), and each was a warning given wrongly; read
  strictly, a denial of something else silences the phrase too, a warning missed; a denial
  in other words, or after the phrase, still warns (Known gaps). A sentence is said of the sources it names; one that names none and
  speaks of data is said of every chosen source, where all are reached one way. A statement
  that speaks of an open source as openly available at all, denied or not, is taken to ask
  for something else, the analysis files or the code, when it also says "on request": that
  reading is lenient, because it excuses a warning. Read wherever a source is chosen, with or
  without a journal profile's data policy, and not in a LaTeX manuscript until G4 reads one.

All of it but the custodian rule is a warning, as the shortlist's are: what a record says is
the author's and the custodian's to settle, and a gate that blocked on a quote would block on
a page that moved. The reading of the statement is held over generated inputs: every
phrasing, denied and not, under an open and a restricted source, and every rendering of a
source's name, in drawn text (`tests/test_properties.py`); the limits are in Known gaps.

**The datasets the analysis declares are held to it too**, built once `dataset()` and the
record were both on main, as Basile chose on 2026-10-21. A dataset's name is the id of its
source in the record, and G12 warns where a fragment's `datasets` block names one that is
none of the ids under `decision.chosen` (`dataset-not-chosen`). The finding names the
dataset and the ids chosen, and says whether the record rejected it or considered it and
chose another. The name compared is the one the block records, not the results key, which
writes the record's hyphen as an underscore; a name that differs from a chosen id only there
is told the id as the record writes it. It is a warning: either the analysis read another
source than the one decided on, or the two name one source differently, and which of them
changes is the author's to say. A record with no decision, or one its schema refuses, holds
nothing to it, and G12's other findings say why. Each name is said once, at the first
fragment that declares it.
