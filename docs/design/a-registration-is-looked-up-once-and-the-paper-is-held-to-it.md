# A registration is looked up once, and the paper is held to it

A registration is the plan made public before the study: what it will measure, in whom, and
how. Outcome switching is the paper then reporting something else, with nothing said: a
registered primary outcome dropped or reported as secondary, a secondary one promoted, an
outcome nobody registered reported as though it had been. COMPare followed the 67 trials
five general medical journals published over six weeks of 2015, and found outcomes other
than those prespecified, with nothing said, in 58 of them (Goldacre and colleagues,
Trials, 2019). Observational studies registered in the EU PAS register, on
ClinicalTrials.gov or on OSF are open to it in the same way. A registration made
after the study started, or after its first results, registered nothing in advance. Until
this, a registration number was a structural token to G2 (`data/structural.yaml`) and
nothing more.

**The registry is asked once, and the answer kept.** The pattern is the lookup's. `paper.yaml`
lists the registrations under `registration`, each by its identifier, and `manuscript-guard
lookup --registrations` asks each one's registry and writes what it said to
`design/registrations/<id>.yaml`: the registered date, the study's actual start and the start
of its analysis where the registry gives them, its type and design, each field of the record
under the registry's own label (outcomes among them, with their role where the registry keeps
primary and secondary apart), the day it was asked, and an `answers_sha256` that catches an
edit by hand (`registration-record-edited`, failing from drafting). Asked again are a
registration with no record, one whose answer did not come, and one whose record was edited;
`--again` asks for all, and `--dry-run` sends nothing. Nothing of the manuscript is sent: the
identifier is the whole of each request. G12 reads the records, and asks nobody.

Which registries, as Basile chose on 2026-10-21, and the shapes they answered in that day:

- **ClinicalTrials.gov**, API v2 (2.0.5), `/studies/{nctId}?fields=protocolSection&
  markupFormat=legacy`, which gives the descriptions as plain text where the default is
  Markdown with its characters escaped, and a 120 kB answer where the whole record with its
  results is 2 MB. The registered date is `statusModule.studyFirstSubmitDate`; the start is
  `startDateStruct.date` where its `type` is `ACTUAL`, a day or a month; the outcomes are
  `outcomesModule.primaryOutcomes`, `secondaryOutcomes` and `otherOutcomes`, each with a
  `measure`, a `description` and a `timeFrame`. Its OpenAPI document gives the identifier as
  `^[Nn][Cc][Tt]0*[1-9]\d{0,7}$`, so `NCT123` is answered as NCT00000123: only NCT and eight
  digits is taken as an identifier, and an answer for another study than the one asked is
  no answer. An unknown study is a 404 with "NCT number … not found" as plain text; an alias
  is a 301 to the study it stands for, and is said, not followed. The API serves no earlier
  version of a record: the history the site shows is behind `/api/int/`, which answered 403.
- **OSF Registries**, API v2, `/registrations/{guid}/`, JSON:API: `date_registered`, the
  answers in `registration_responses` keyed by the template's question ids, which
  `/schemas/registrations/{id}/schema_blocks/` names (each `question-label` block's text
  labels the inputs after it), and `original_response` and `latest_response`, which differ
  where the registration was updated; `/schema_responses/{id}/` gives what each version said,
  and the later one's `revision_justification`. A 404 or a 410 is a registration OSF does
  not hold, a 401 or 403 one it does not show. A question whose label names an outcome, an
  endpoint or a dependent variable is kept as the registration's outcomes. 44 templates were
  listed that day, one of them the joint ISPE and ISPOR "Real World Evidence Recommended
  Minimum Study Registration Template".
- **ISRCTN**, its query API, `/api/query/format/default?q=<id>`, in XML
  (`http://www.67bricks.com/isrctn`): `allTrials@totalCount`, each `fullTrial/trial` with its
  `isrctn@dateAssigned`, `primaryOutcome`, `secondaryOutcome`, `recruitmentStart` and
  `primaryStudyDesign`. The trial is the one whose number is the one asked, among those the
  query answers. Its single-trial path, `/api/trial/<id>/format/default`, answers an unknown
  number with HTTP 500 and a web page, and is not used. Parsed by `safexml`, which refuses a
  document type declaration.
- **The EU PAS register**, now the HMA-EMA Catalogue of real-world data studies, has no API:
  it is a Drupal 11 site, a `?_format=json` is redirected back to the page, and its export of
  search results is a server-side batch that needs a session. So its pages are read, by the
  labels and classes they carried that day, which the module's docstring lists. `/study/<n>`
  answers 302 to `/node/<k>/administrative-details` for the study whose Study ID is `<n>`,
  and 404 for one it does not have. A number of the catalogue's own scheme, begun in 2024
  (EUPAS1000000417), is its Study ID; an older one is not (EUPAS11379 is Study ID 23396), and
  is found by the catalogue's search, whose results link `/study/<n>`. The page a number is
  read from has to give that number, or it is another study's. The registered date is the
  page's "First published"; the starts are the actual start of data collection and of data
  analysis, each a `<time datetime>`; the outcomes are the methodological page's "Outcomes"
  field, which holds primary and secondary as one text. A page without its title, its date or
  its number is not of the shape read, and the answer is `unresolvable`, never read as the
  study having none. The site is asked at most once a second, and its `robots.txt` was read:
  it closes `/search/`, with the slash, and not the study pages.
- **Not asked.** PROSPERO's record page is a script that reads an internal API
  (`/PROSPERO/api/record/view/?code=`), which answers "header value undefined" without a
  `prospero-auth-token` header that the page makes from the clock; that header is the
  registry's choice of who reads its API, and it is not made here. The WHO ICTRP's web
  service is for partners under an agreement, with its costs recovered. A registration with
  either, or with ANZCTR, DRKS, jRCT and the rest, has a record copied by hand
  (`source: by-hand`, `copied_by`, `copied_on`, no digest): G12 holds it as it holds any other
  and notes once that what it says is that person's word (`registration-by-hand`). `lookup`
  never writes over a record copied by hand, nor over one it cannot read.

**What G12 holds a paper to** (`gates/registration.py`), each registration in turn:

- *That there is one to hold it to.* A study `paper.yaml` names a trial with no registration
  fails from internal-review (`registration-missing`). Where none is listed and the
  manuscript gives an NCT, ISRCTN, EU PAS or PROSPERO number, that is a warning
  (`registration-undeclared`): it may be this study's or another's, and only the author can
  say. Where one is listed, the other identifiers the manuscript gives are taken to be other
  studies', as they are in a review.
- *That it is the registration the paper says.* An identifier whose shape names no registry
  and that names none under `registry` (`registration-id-malformed`), one the manuscript
  does not give (`registration-not-in-manuscript`), one with no record
  (`registration-not-looked-up`), and one the registry does not know (`registration-unknown`)
  fail from internal-review, as a cited work the registries do not know does. A record that
  is not one, that is another registration's or that is dated in the future fails from
  internal-review too. An answer that did not come is a warning, and nothing else is said of
  that registration: nothing is known of it.
- *That it was made in advance.* The registered date is held to the study's actual start and
  the actual start of its data analysis, as the registry gives them, and to the day the first
  results were written, which is `frozen_at` of `design/plan.frozen.yaml`. First results
  written from synthetic inputs only, a dry run on simulated data, date nothing of the study:
  both emitters mark such a copy `synthetic: true`, and a registration after it is a note
  (`registration-after-dry-run`), as Basile chose in round 1 of #390. Two dates are
  compared as far as the less precise goes, so a study registered on 27 April that started in
  April may have started after it and is not said to have; a start dated after the day the
  registry was asked is a plan, and is not compared. A registration after any of them
  (`registration-late`) warns, and fails at submission unless `paper.yaml` gives the reason
  under `retrospective` and the manuscript says the study was registered retrospectively
  ("retrospectively registered", "registered retrospectively", "retrospective
  registration", "registration was retrospective", a line break between the words allowed,
  and never "registry": "a retrospective registry-based cohort" says nothing of the
  registration, round 1 of #390); then it is a note. With the reason and not the words, it is
  `registration-retrospective-unsaid`.
- *That it is the study.* A registry's interventional study for a paper whose `study_type` is
  observational, or the other way round, is `registration-design-differs`; a withdrawn
  registration is `registration-withdrawn`.
- *That the outcomes are the registered ones.* Under each registration the author quotes each
  outcome the registry holds, `registered`, in its words, with the `role` it has there and the
  planned result that reports it, `reported_as`, written as the plan's Planned results write a
  key. A quote is held word for word to the record: to a field of its role where the registry
  keeps them apart, to the fields of outcomes where it has them and to any field where it has
  none, and to the first version of an OSF registration updated since. Case, spacing, line
  breaks, compatibility forms, dashes and quotation marks are folded and nothing else. Not
  found, it is `registration-outcome-not-registered`, or `registration-outcome-added-later`
  where only the later version has it; found in the other role, `registration-outcome-role-
  changed` (a registered secondary reported as primary, or a registered primary as
  secondary; ClinicalTrials.gov's other pre-specified outcomes count as secondary ones); with no `reported_as`, the outcome is not reported, and the plan's Deviations
  section has to quote the same words (`registration-outcome-dropped`); with a key the plan
  does not list, `registration-outcome-unplanned`; with one that emits nothing quoted,
  `registration-outcome-unreported`. A change the Deviations section names by the result's
  key, as it names a planned result it drops, stands each of these down. No quote at all is
  `registration-outcomes-undeclared`.
- *That nothing registered is left out.* Where the registry lists its outcomes apart, each
  primary one has to be quoted (`registration-primary-unquoted`), and the others not quoted
  are one warning (`registration-secondary-unquoted`): a trial may register thirty, and
  report some elsewhere. A quote stands for one registered outcome only, assigned so that as
  many are covered as can be: one vague quote found in five primary outcomes covers one. Where
  the registry gives its outcomes as one text, as the EU PAS register and OSF do, neither the
  role of a quote nor whether every outcome is quoted can be read, and G12 says so once
  (`registration-roles-unchecked`).

Each finding of the last four kinds warns while the paper is drafted and fails at submission,
as Basile decided: a draft can still change, and a paper sent with a switched outcome not said
is the failure this is for. Three are less: `registration-secondary-unquoted` is a warning at
every stage, and `registration-roles-unchecked` and `registration-after-dry-run` are notes.

**What it does not decide.** That the words quoted mean the outcome the paper measures, that
the population, the exposure and the analysis are the registered ones, and that a reason given
for a change is a good one: these are the co-authors' and the panel's, read against the record
kept. A remit for the panel and the co-author checker's items that put the record beside the
Methods are the next step, not yet built.
