---
name: reporting-checklist
description: Retrieve a reporting guideline's official checklist (STROBE, CONSORT, PRISMA, RECORD, SPIRIT, TRIPOD, ARRIVE and others) and record it so the build can check that every item is addressed, each answer quoting the sentence that addresses it. Use when check reports checklist-not-retrieved, checklist-quote-missing or checklist-quote-not-found, or when adopting a new guideline.
---

# Retrieving a reporting checklist

**No checklist text ships with manuscript-guard, and none should be written from memory.**
Item text that is approximately right produces confident coverage of the wrong things, which
is worse than having no checklist at all, and it would be an odd thing to put inside a
toolkit whose whole argument is that approximately right is not good enough.

What ships is a *recipe* for each guideline: where its items sit in the guideline's own
document. The document is downloaded on request, the recipe reads the items out of it, and
every item is checked to appear verbatim in it. The profile is then a function of the
published checklist, and it can be checked against the original the same way a literature
quote can be checked against its source.

## 1. Get the official document

Recipes ship for STROBE, RECORD, RECORD-PE, CONSORT, SPIRIT-2025, PRISMA-2020,
PRISMA-2020-abstracts, READUS-PV, READUS-PV-abstracts, TRIPOD-development,
TRIPOD-validation, TRIPOD-development-validation, TRIPOD+AI, TRIPOD+AI-abstracts, STARD-2015,
CARE-2013, PROCESS-2023, SRQR-2014, COREQ, CHEERS-2022, ARRIVE-2.0, MDAR,
SAGER-2022-human, SAGER-2022-other and SANRA. Name the guideline in
`paper.yaml` as the recipe is named (`reporting_guideline: [STROBE]`, a list). Extensions hold
only their own items. RECORD adds to STROBE, so a study that follows RECORD lists both, and
RECORD-PE adds to RECORD, so one that follows it lists STROBE, RECORD and RECORD-PE.
MDAR and SAGER sit beside a design's guideline rather than in place of it: a life-sciences
paper may list ARRIVE-2.0 and MDAR, and SAGER has one checklist for studies with human
participants (SAGER-2022-human) and one for the rest (SAGER-2022-other). Their items carry the
numbers SAGER prints; MDAR prints none, so its identifiers are its recipe's (M1 to M7, D1 to
D6, A1 to A4, R1, by section).

**SANRA is the one that is not a reporting guideline**, and its own paper says so: it is the
scale an editor or a reviewer scores a narrative review with. It is there because a narrative
review has no reporting guideline — PRISMA is for systematic reviews — and because its six items
are a fair account of what such a review has to do. So write the Methods to claim the narrower
thing: that the manuscript answers SANRA's six items, not that it followed a reporting standard.
Its profile records `kind: scale`, the submission pack presents it as a completed appraisal
scale rather than as a checklist, and the scoring is left to the editor or reviewer who does it.

A scale is also read differently, and its profile says so: a Word table's items are verified
verbatim, a column-laid-out PDF's by their opening clause, and a scale's not at all, because
they are read line by line from the form and there is nothing else to compare them with. What
the reader offers instead is its own rules, stated in `reporting/scale.py`: what is read on each
page, what each line becomes, and what is counted. What those rules refuse and what they let
through follows from them, and the cases worth knowing are pinned in the tests DESIGN.md's Known
gaps names — among them what a one-page form reaches in silence where its recipe states both
counts, a wrapped title or a wrapped first statement, which is why a new form's first profile is
read against the published form by eye. That entry also says which cases are pinned by nothing.

```bash
manuscript-guard fetch STROBE
```

That downloads the guideline's own document into `profiles/reporting/sources/` in the
project, prints the licence before it starts, and checks the file against the checksum the
recipe records. It is a download, so tell the author which guideline and which site before
you run it. READUS-PV, CARE 2013 and PROCESS 2023 are licensed for non-commercial use only,
CARE 2013 and PROCESS 2023 with no derivatives either, and the command says so. SRQR
2014's items are read from its paper's supplement, whose every page says the Association of
American Medical Colleges holds its copyright and prohibits its reproduction: the author
downloads it and uses it, and the profile made from it is never shared. Nor is COREQ's: its
checklist states no licence.

- TRIPOD+AI has no checklist file better than its statement paper, so its recipes read the
  paper's tables from the full text Europe PMC serves, and `fetch` downloads that XML. The
  recipe says which table it read (`read_from`), and checks a digest of the table's rows,
  not of the file, which Europe PMC can regenerate. TRIPOD+AI replaced TRIPOD 2015, as its
  authors say, and `check` warns `guideline-superseded` when `paper.yaml` names a TRIPOD
  2015 checklist: name TRIPOD+AI unless the journal asks for the old one.
- If the recipe records no download address, `fetch` says so. Open the guideline's page,
  save the file into `profiles/reporting/sources/` yourself, or pass
  `--url <direct link> --save-url` to record the address for next time.
- If the checksum does not match, the published checklist may have been revised, and the
  recipe's column layout may no longer fit it. Read what changed before going on.
- If the checklist is only available as a scanned table or an image, say so and ask the user
  for a copy they can read. Do not reconstruct it.

## 2. Transcribe the items

```bash
manuscript-guard transcribe STROBE
```

That builds `profiles/reporting/STROBE.yaml` from the stored document. It keeps the
guideline's own item numbering, including sub-letters like `6a`, because that is what
journals and reviewers refer to, and for a checklist it fails if an item cannot be found
verbatim in the document; for a scale, where that check does not exist, it fails on a line it
cannot place — within the limits `scale.py`'s rules set, and not on a line those rules place
wrongly. Name the guideline: with no name
the command tries every recipe. The profile records how thoroughly it was verified, which
differs. A Word table lets every item's full
text be checked, and a PDF laid out in columns only each item's opening clause. MDAR's, SAGER's
and COREQ's tables are read from where each word sits on the page, which needs poppler's
`pdftotext` (Xpdf's is refused). COREQ's items are looked for in a second reading; MDAR's and
SAGER's text is checked against nothing else: the profile says so, so read a new profile
against the published checklist once.

**Do not write or edit the profile by hand.** It is generated, the write guard refuses edits
to `profiles/reporting/*.yaml` where the hooks run, and a hand-edited profile is no longer a
function of the published checklist. If an item is wrong, the recipe is. A recipe in the
project at `profiles/reporting/recipes/STROBE.recipe.yaml` takes precedence over the shipped
one and is the one file in that directory you may edit. Then run `transcribe` again.
`--allow-changed` transcribes a document whose checksum no longer matches the recipe. Use it
only after reading what changed.

**A guideline with no recipe.** Write one at `profiles/reporting/recipes/<NAME>.recipe.yaml`,
starting from the shipped recipe whose document looks most like yours:

```bash
python -c "from manuscript_guard.paths import SHIPPED_RECIPES; print(SHIPPED_RECIPES)"
```

That needs the Python that has manuscript-guard installed. Under pipx, run
`pip show -f manuscript-guard` through `pipx runpip manuscript-guard`, and it lists the same
files.

A recipe names the document and says which table and columns hold each item's number, topic
and text. Its `meta` block needs `name`, `source_url`, `retrieved_on` and `licence`, and
should carry the address and checksum of the copy it was written against. Save the document
into `profiles/reporting/sources/` and run `transcribe <NAME>`. A recipe that does not fit
the document fails, where a wrong one would have produced a plausible wrong transcription.

## 3. Answer it

```bash
manuscript-guard checklist STROBE     # writes reporting/STROBE.yaml, one row per item
manuscript-guard check
```

Every item then needs either a `where` — the section that addresses it, checked against
the manuscript's real headings — or a `not_applicable` reason. **"n/a" is rejected.** The
gate wants a reason a reviewer could read: *"no interventions were assigned"*, not a tick.

Re-running `checklist` after a guideline revision preserves the answers already given and
adds only the new items.

## 4. Quote the sentence that addresses each item

A heading alone is satisfied by any manuscript, since every paper has a Methods. So each item
answered with `where` also carries `quote:`, the sentence (or four words or more of it) that
addresses the item, and `check` looks for it under that heading, subsections and the
supplement included, or in the caption of the table or figure `where` names ("Table 1"). An
item addressed in the title (STROBE 1a, READUS-PV 1a and 1b) has `where: Title`, and its quote
is held to the title the document prints: `paper.yaml`'s for Markdown, the one `\title{}`
for LaTeX (where there are several, `check` asks to keep one). A
missing quote, or one not there, is a warning from internal review and a failure at
submission (`checklist-quote-missing`, `checklist-quote-not-found`).

For each item, in order:

1. Read the item's text in the profile and the section `where` names.
2. **Propose the sentence** that addresses the item, copied from the manuscript as it is
   written, bindings included (`{{results.n_reports}}`), or from the built document with its
   values. Show it to the author beside the item's text.
3. **Write it as `quote:` only once the author agrees**, by hand or with `manuscript-guard
   checklist STROBE --item 6a --quote '...'`, which finds `where` and writes nothing if the paper
   does not have the words. The author decides whether the sentence does what the item asks; the
   gate only checks that the words are there.
4. **Never invent a quote**, reword one to fit the item, or quote a sentence that only comes
   near it. Where no sentence addresses the item, tell the author the item is not addressed
   yet and what it asks for, and leave `quote:` empty: the warning is then true, and it is the
   reminder.

Where `check` says a quote stands under another heading, `where` is the part that is wrong:
point it at that heading, or quote the sentence under `where` that addresses the item.

## Which guideline for which design

Where `paper.yaml` names the design (`study_type`), G5 says when none of its guidelines is
declared. The table is the one G12 reads the plan's sections from
(`src/manuscript_guard/data/study_types.yaml`), read on each guideline's own page on
2026-10-15. An extension counts for its base: RECORD and RECORD-PE for STROBE, TRIPOD+AI for
TRIPOD. A paper whose `study_type` is `other` is held to no guideline by its design, as one
that names none: choose the guideline that fits it with the author.

| study_type | the paper | the protocol |
|---|---|---|
| trial | CONSORT | SPIRIT |
| cohort | STROBE, RECORD, TARGET (a target trial emulated) | |
| case-control | STROBE, RECORD | |
| cross-sectional | STROBE, RECORD | |
| diagnostic-accuracy | STARD | |
| case-report | CARE | |
| case-series | PROCESS (written for surgery), or Kempen (no recipe yet) | |
| self-controlled | STROBE, RECORD (no guideline is written for the design) | |
| qualitative | SRQR, or COREQ for interviews and focus groups | |
| disproportionality | READUS-PV | |
| systematic-review | PRISMA | PRISMA-P |
| prediction-model | TRIPOD | |

## Why this is worth doing early

A reporting checklist filled in the night before submission is filled in backwards, by
searching the manuscript for something that could count as each item. Filled in while
writing, it does the opposite: it tells you what is missing while there is still time to
add it. That is the entire value of the instrument, and it is lost by doing it last.
