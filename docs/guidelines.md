# The guidelines a study answers to

A study answers to more than its journal: the reporting guideline of its design, the
recommendations every medical journal follows, its registration, the norms on reusing one's
own text, the standards its methods are judged by, and the rules of whoever holds its data.
The table sums them up, and a section below sets out each row: where the guideline is read
from, what the check holds, and what it leaves to a reader.

| Guideline | What is checked | Gate |
|---|---|---|
| Reporting checklists: CONSORT 2025, SPIRIT 2025, STROBE, RECORD, RECORD-PE, PRISMA 2020, TRIPOD+AI, STARD 2015, CARE 2013, PROCESS 2023, SRQR 2014, COREQ, CHEERS 2022, ARRIVE 2.0, MDAR, SAGER 2022, READUS-PV, and SANRA for a narrative review | each item says where it is addressed, or why it does not apply; a warning where the study design declared has none of its guidelines, and where a guideline's authors have replaced it | G5 |
| The journal's instructions for authors | each rule quoted from the journal's stored page: limits, sections, required statements, the data availability statement against the data policy, artwork, the boxes beside the abstract | G4 |
| ICMJE's recommendations | tables and figures cited in the order of their first citation; an earlier output of the same data disclosed | G2, G8 |
| The study's registration, at ClinicalTrials.gov, the EU PAS register, OSF or ISRCTN | made before the study started, or said to be retrospective; each registered outcome reported in the registry's words and role, or its absence said | G12 |
| Text recycling (Text Recycling Research Project; COPE and BioMed Central) | passages shared with the authors' earlier papers, with the part of the paper each is in | G7 |
| Methods standards: the ENCePP Guide, target trial emulation, ROBINS-I, RoB 2, PROBAST+AI, ROBIS and others | a method taken from a similar study is appraised against one, and taken on a person's decision | G12 |
| The data custodian's rules | no count printed below the custodian's minimum; a restricted input never packaged | G2, `package` |

Two things hold for all of them. Each is read from its source, a document or a page kept in
the project, and never from memory: a checklist whose items are roughly right gives
confident coverage of the wrong things. And each is checked on every run, from the stage at
which it starts to matter ([stages](stages.md)), so that what a guideline asks is found
while there is time to do it rather than at submission. How much time that saves has not
been measured.

## Reporting checklists

The package ships a recipe for each of these, and no checklist itself, since each has its own
licence:

| Recipe | For |
|---|---|
| CONSORT (2025) | randomised controlled trials |
| SPIRIT-2025 | clinical trial protocols |
| STROBE | cohort, case-control and cross-sectional studies |
| RECORD, RECORD-PE | studies of routinely collected health data, and their pharmacoepidemiology; with STROBE |
| PRISMA-2020, PRISMA-2020-abstracts | systematic reviews, and their abstracts |
| TRIPOD+AI, TRIPOD+AI-abstracts (2024) | studies developing or evaluating a clinical prediction model |
| TRIPOD-development, TRIPOD-validation, TRIPOD-development-validation (2015) | the same, replaced by TRIPOD+AI |
| STARD-2015 | studies of diagnostic accuracy |
| CARE-2013 | case reports |
| PROCESS-2023 | case series in surgery |
| SRQR-2014 | qualitative research |
| COREQ | qualitative research by interviews and focus groups |
| CHEERS-2022 | health economic evaluations |
| ARRIVE-2.0 | in vivo animal experiments |
| MDAR | papers in the life sciences: their materials, design, analysis and reporting |
| SAGER-2022-human, SAGER-2022-other | how sex and gender are reported, in studies with human participants and in other studies (animals, cells, the applied sciences); beside the design's own guideline |
| READUS-PV, READUS-PV-abstracts | disproportionality analyses of spontaneous reports |
| SANRA (2019) | narrative reviews: a rating scale, which no reporting guideline covers |

```bash
manuscript-guard fetch STROBE --url <link> --save-url   # the guideline's own document, and its licence
manuscript-guard transcribe                             # the items, made from that document by its recipe
manuscript-guard checklist STROBE                       # the completion file to fill in
```

`paper.yaml` names the guideline (`reporting_guideline`) and the study's design
(`study_type`). G5 holds that every item of the checklist says where in the manuscript it is
addressed, or why it does not apply ("n/a" is not a reason), and warns where the place it
names is no heading of the manuscript.

An item answered with `where` also quotes the sentence there that addresses it, in `quote:`.
A heading alone is satisfied by any manuscript, since every paper has a Methods; the sentence
is what a reviewer checks. G5 looks for the quote under the heading `where` names, its
subsections included, in the main text and in the supplement, and in the caption of the table
or figure where `where` names one ("Table 1", "Figure S2"). Where `where` is `Title`, it looks
in the paper's title: for Markdown, `paper.yaml`'s `title`. Its `short_title` is printed too,
by the Word build as a subtitle under the title and by the submission as the running title,
but an item addressed in the title is addressed in the title alone, so quote the title. For
LaTeX, the one `\title{}` of the
main text TeX reads, as printed, without its `\thanks` or `\footnote`, or `paper.yaml`'s title
where no file sets one. Where TeX reads several `\title`s, in two files or in a conditional's
two branches, G5 names where each stands (`checklist-location-unknown`) and asks for one; it
does not guess which prints. It is found as G7 finds a passage
in a source: curly quotes, dashes, white space and case folded, whole words, and `...` for
words left out. Copy it from the Markdown with its bindings as written, or from the built
document with the values it prints:

```yaml
- id: '3'
  where: Methods
  quote: 'We analysed a synthetic spontaneous reporting database, generated on
    {{results.dataset.reports.extracted}}'
```

An item with no quote, or a quote of fewer than four words, is `checklist-quote-missing`; a
quote not there is `checklist-quote-not-found`, which names the heading searched and, where
the quote stands under another heading, that one, since `where` is then wrong. Both are notes
while drafting, warnings from internal review and failures at submission. An item excluded
with `not_applicable` quotes nothing. `manuscript-guard checklist` writes `quote: ''` beside
each new item's `where`, and keeps the quotes already written.

One item can be answered without opening the file:

```bash
manuscript-guard checklist STROBE --item 6a --quote 'the sentence that addresses it'
manuscript-guard checklist STROBE --item 6b --not-applicable 'no participants were matched'
manuscript-guard checklist STROBE --item 6b --take-back
```

`where` is found from the words: the section whose own text has them, the caption of a table or
figure, or the title. Where they stand in more than one place, `--where` says which. Nothing is
written, and the command exits 2, where the paper does not have the words, or not there, and where
the reason is "n/a" or its like. The rest of the file stays as it was typed, its comments with it.
A comment beside an answer that would be taken out is not taken out with it: the command stops, and
says to move the comment above the answer first.
`checklist --json` gives a program each item in the guideline's own words, its answer, and what
`check` says of it ([docs/serve.md](serve.md)).

G5 warns where a declared design has none of its
guidelines: a trial is reported with CONSORT, a cohort study with STROBE, RECORD or TARGET, a
case-control, cross-sectional or self-controlled study with STROBE or RECORD, a diagnostic
accuracy study with STARD, a case report with CARE, a descriptive case series with PROCESS
or Kempen, a qualitative study with SRQR, or COREQ for interviews and focus groups, a
disproportionality analysis with READUS-PV, a systematic review with PRISMA and a prediction model with TRIPOD;
`study_type: other` is a design none of these is. MDAR and SAGER belong to no one design, so
no design asks for them: a project that follows one names it in `reporting_guideline` beside
its design's guideline. It warns too when the manuscript says it
followed a guideline that `paper.yaml` does not name, and when a recipe records that the
guideline's authors replaced it, as TRIPOD 2015's recipes do for TRIPOD+AI.
TARGET and Kempen have no recipe yet.

A new edition of a guideline is a new recipe, and the items are made again from the new
document by `transcribe`; a generated checklist is never edited by hand, so it stays what
the published document says. A guideline with no recipe can have one written in the
project's own `profiles/reporting/recipes/` (the reporting-checklist skill says how).

G5 does not judge whether the sentence quoted does what the item asks: it checks that the
words are there. That is a reader's question, and the starter panel of a review round has a reporting-guideline
reviewer for it ([review panel](review-panel.md)).

## The journal's instructions for authors

A journal profile holds the journal's rules, each quoted from the journal's page as stored
in the project, and G4 holds the manuscript to them: the word limits, the required sections
and statements, the Data availability statement against the journal's data policy, the
figure files against its artwork rules, the boxes it prints beside the abstract, and the
citation style it names. A rule no gate can check is signed off by the corresponding
author. `journal --reread` reads the page again and shows which rules changed since it was
stored. A journal chosen from the shortlist is looked up in the NLM Catalog and DOAJ
(`lookup --journals`). [Journal profiles](journal-profiles.md) has the rest, and the
journal-profile skill chooses the journal with the author.

A statement the journal asks for on the use of AI in preparing the manuscript is a required
statement of its profile, held like the others. Nothing here writes it.

## ICMJE's recommendations

Two of them are checked. The main text's tables and figures are each cited, and numbered in
the order of their first citation (G2). And an earlier output of the same data, an abstract,
a preprint or an article, listed in `literature/related.yaml`, is held to this paper value
by value, and an overlap of data and authors that the manuscript does not disclose warns,
and fails at submission (G8).

## The study's registration

`paper.yaml` lists the study's registrations, and `lookup --registrations` asks
ClinicalTrials.gov, the EU PAS register, OSF or ISRCTN about each once, keeping the answer
in `design/registrations/`. G12 then holds that each is given in the manuscript, is known to
its registry, and was made before the study started and before the first results, or is
said to be retrospective; and that each registered outcome is quoted in the registry's words
and role, and reported as a planned result or its absence said under Deviations from the
plan (a warning until submission).

## Text recycling

The norms are the Text Recycling Research Project's best practices for researchers, and
COPE and BioMed Central's text recycling guidelines for editors: a standard description of a
method may be reused in the Methods where the earlier paper is cited, and overlap in the
results, discussion or conclusions is unlikely to be acceptable; the journal's policy
decides. G7 compares the manuscript with the stored copy of each earlier output of the same
authors that `literature/related.yaml` lists, on this machine, and names each passage of
twelve shared words or more with the part of the paper it is in: a note in Methods that cite
the output, in a statement the journal asks for, or where the output is a preprint, abstract
or protocol of this study, and elsewhere a warning from internal review. It reads only the
outputs listed, and is no search of other people's papers.

## Methods standards

Before the analysis, the methods of similar studies can be appraised in
`design/methods_review.yaml` against a published standard. Built in: the ENCePP Guide on
Methodological Standards in Pharmacoepidemiology, target trial emulation, ROBINS-I, ROBINS-E,
self-controlled case series methods, immortal time bias, READUS-PV, STROBE with its
explanation and elaboration, RECORD-PE, RoB 2, PROBAST+AI and ROBIS; a project can add its
own. G12 holds that each appraisal names its standard and the standard's domain, that each
decision to take a method is a person's (a model's name may not sign it), and that a method
taken is cited in the plan with its standard. The methods-review skill does the appraising
with the author.

## The data custodian's rules

Where `paper.yaml` declares the custodian's minimum cell count (`custodian:
minimum_cell_count`), G2 fails a bound count below it from internal review, and a count
held back ("<5") beside a sum the analysis declares that gives it away. An input the custodian keeps is not in git (G1),
`package` never packs it, and `deposit` runs the same checks before it stages anything. The
data can also be held in a folder the operating system keeps from the agent
([the vault](vault.md)). Whether a setup meets the custodian's terms is for the custodian to
say.

[Back to the README](../README.md)
