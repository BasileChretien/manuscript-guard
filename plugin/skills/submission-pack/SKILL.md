---
name: submission-pack
description: Assemble everything a journal asks for and write the covering letter, and later check the publisher's proof against what was sent. Use when a manuscript is ready to submit, when check --stage submission is close to clean and you want to see what remains, when check reports declaration-missing, ai-use-model-unnamed, ai-use-not-stated or ai-use-undeclared, or when the journal's proof comes back.
---

# Assembling a submission

A submission is not one file. It is the manuscript, a title page carrying what the
manuscript deliberately omits, a CRediT statement, the declarations, the completed reporting
checklist, the figures in the publisher's format, and a covering letter.

Assembling that by hand at the end is where the last mistakes are made: the title page lists
an author who left two revisions ago, the funding statement contradicts the
acknowledgements, the checklist points at a section that was renamed. All of it but what the
letter argues is already recorded in the project, so `manuscript-guard submit` generates it
rather than asking you to write it twice.

```bash
manuscript-guard check --stage submission    # everything outstanding, in one list
manuscript-guard submit --offline            # assembles build/submission/
manuscript-guard submit --made               # makes none: says which pack is there, and if it is current
```

The pack will not assemble while the submission check fails. That is the point of having
the check: the pack is the version you send anywhere.

## What is generated, and from what

| File | Source |
|---|---|
| `manuscript.docx` | built from `manuscript/*.md` |
| `title-page.md` | `authors.yaml` and `paper.yaml` |
| `credit-statement.md` | the `credit` roles in `authors.yaml` |
| `declarations.md` | funding and competing interests, per author |
| `supplementary.docx` | built from `manuscript/supplementary/*.md`, when the project has any |
| `checklist-*.yaml`, `checklist-*.md` — or `scale-*.yaml` and `scale-*.md` where the project adopted an appraisal scale rather than a reporting checklist | the completed reporting checklists, as data and as a table to read |
| `abstract.txt` | the abstract as plain text, every number filled in, for the submission system's abstract box; not written for an abstract that cites or holds a footnote, a table or a figure |
| `response-to-reviewers.md`, `.docx` | the point-by-point response, when a revision round has been opened |
| `covering-letter.md`, `.docx` | `covering-letters/<journal>.md`, when the letter is written |
| `manuscript-marked-up.docx`, `supplementary-marked-up.docx` | at a revision: the revision with every change since the document the round kept shown as tracked changes (`-highlighted` with `submit --highlight`); left out, with the reason, where the round kept no document |
| `figures/` | the `.png`, `.pdf`, `.tif`, `.tiff` and `.eps` files in `figures/`; an `.svg` is not copied |
| `MANIFEST.yaml` | every file with its sha256; the version of manuscript-guard that checked it, the commit and whether the tree differed from it, when the journal profile and the checklists were read, every review finding left as it was, with the reason and who decided, and the main document with its format and whether the journal takes it |

The manifest matters more than it looks. Six months later, "which version did the journal
actually get" has no reliable answer without one.

Two things the generator will tell you rather than paper over. An author with no `credit`
roles produces a statement saying the roles are missing, because most journals now require
them. An author whose `competing_interests` field is empty is listed as having made no
declaration — an empty field is not a declaration of none, and journals ask per author.

## The statements every paper makes

Where no journal profile lists the statements the journal asks for, `check` asks for the
ones every paper makes: data availability, ethics, funding, competing interests, author
contributions, and AI use where the records show a model at work or `authors.yaml` declares
a tool (`declaration-missing`), in the main text or the supplement. Each is a heading or a
paragraph's label of its kind with words after it: a label over a comment or over "TO
CONFIRM" states nothing, and a short paragraph wholly in emphasis is a label too ("*No
competing interests.*"), so write a statement in plain text or after its label ("Competing
interests: none."). A heading with only a comment or a placeholder under it prints as a
heading alone, and is `section-empty`. Both are notes before drafting, warnings while
drafting and failures from internal review. Draft each from `authors.yaml` and ask the
authors, with your question tool, what no file records: the ethics committee and its
reference, or why none was needed;
where the data can be had. Never fill one in from a guess. Once a profile lists the journal's
statements, `missing-required-statement` asks for those instead.

## The AI-use statement

Where the journal asks how AI tools were used, the statement is the authors', and part of
its answer is on file: every reading a model made of the manuscript, the plan, a figure or a
cited work, a search's terms a model wrote, an appraisal a model proposed, and the wording of
a model's suggested edits that was taken. List it:

```bash
manuscript-guard review --ai-use    # each model at work, what it did and when; writes nothing
```

What no record shows, ask the author: did a tool help draft or edit the text, write
analysis code, translate, search the literature or make a figure? Then put their answer to them as
the command that writes it under `ai_use` in `authors.yaml`, in their name and with today's date:

```bash
manuscript-guard declare ai-use --as <the author who answers> \
  --tool "<the tool and its version>" --purpose drafting \
  --what "<what it did, and what the authors did with what it gave>"
```

Each use has its `--tool`, `--purpose` and `--what`, those declared before too; `--none` says
nothing was used beyond the records, and `--reviewed` that the authors reviewed what the tools
produced and answer for the paper, where the journal asks for that. Every word of it is the
author's: never fill one in, never edit `ai_use` yourself, and run the command only once they have
read it whole and said yes. Then offer the author the binding `{{statement.ai_use}}`: the build prints
the declared uses, what each model on record did, and a citation of manuscript-guard in its
version, and it follows the records when they change. Placing it is theirs, and so is writing
their own words instead: each model by the name the records hold, with its version and its
provider, what it did, and what the authors did with what it said; each declared use. The
citation's entry is `manuscript-guard cite`'s: an offline build adds it, and for a live build the
author adds it to Zotero under the key `manuscript-guard`. Put the statement where the journal's profile looks for it (its `kind: ai_use`
statement), or, where the journal asks for none, under a heading such as "Use of AI". `check`
holds it to the names: `ai-use-model-unnamed` lists each model or tool it leaves out, with
the spelling to use; a warning, and a failure at submission where the journal requires the
statement. A statement that says "no AI was used" while the records show a reading is that
finding. `ai-use-not-stated` is a note that the records show model use the manuscript states
nowhere, and `ai-use-undeclared` a note that the journal asks for the statement and
`authors.yaml` has no `ai_use`. Some journals ask for the statement in the covering letter
or the submission form too; `check` reads neither.

## The deposit the Data availability statement cites

Where the journal asks for the code and results in a repository, `manuscript-guard package`
writes them as one folder and a .zip, under `build/package/`: the scripts, the results and
their digests, the figure scripts, the plan, the literature ledger, the lockfiles, the
licence, and a README that says how to run it all again and what `manuscript-guard verify`
checks. Run `--dry-run` first and read what it leaves out. Code a script loads from outside
`analysis/` goes too where git tracks it, and one left out refuses the package.

```bash
manuscript-guard package --dry-run    # what would go in, what stays out, and why
manuscript-guard package              # writes build/package/<name>/ and <name>.zip
manuscript-guard verify --package build/package/<name>.zip   # run it from the package alone
```

It needs what only the author can say, each written by `manuscript-guard set package.<name>`:

- `licence`, the SPDX identifier of the licence the deposit is under, and a LICENSE file at
  the project's root. Ask the author which; do not choose one.
- `share`, the inputs the analysis read that may be deposited. An input declared synthetic
  goes without being listed; one declared restricted never goes. Ask the author about each
  other input: a data file is not shareable because it is in the folder.
- `request`, how someone obtains the inputs that are withheld, in the author's words.

Where the custodian's minimum cell count is declared, the package refuses while any results
file holds a count below it, in a value, a table cell or a model's counts, since the file is
deposited whole. Hold the count back in the analysis. Only the data custodian can sign the
exception off, and where the custodian restricts sending, only they can sign off the package
itself (`manuscript-guard sign --as <them> --finding PACKAGE/custodian/...`). Never run
`sign` for them.

`package` uploads nothing. Depositing is the author's act, and `manuscript-guard deposit`
sends only when they ask it to, with their token in the environment (docs/deposit.md):
`--reserve-doi` makes a Zenodo draft with its DOI reserved and, for a release, writes it
into `paper.yaml` as `package.doi` once they say yes; `--stage` sends the bundle to that
draft, or as a private OSF project; `--publish` publishes the draft. Where the hooks run,
they put the first two to the author and refuse `--publish` to you: it asks the author to
type the DOI at a terminal, and a published record cannot be deleted. Never pass `--yes` for them, and
never write `package.doi` or a file under `deposit/` yourself: the DOI is the repository's
answer, recorded in the receipt `deposit` writes. Where they deposit by hand instead, they reserve
the DOI at their repository, write it as `package.doi`, run `package` again so that the
README and CITATION.cff carry it, and upload the .zip.

`check` then says where neither the Data availability statement nor a Code availability
statement names that DOI (`package-doi-not-named`), and it fails at submission; where
`package.doi` is a test DOI of Zenodo's sandbox, 10.5072, which fails at every stage
(`package-doi-test-prefix`); and where it is not the DOI the release's receipt records
(`deposit-doi-differs`), a warning that fails at submission. Put `package.doi` right as the
receipt has it, with the author. A DOI reserved and not yet published, given as `package.doi`
or cited, is noted until submission and fails there (`deposit-unpublished`): the author
publishes it at a terminal, then `manuscript-guard lookup --again`. Never write the DOI into
a gap marker to pass `package-doi-not-named`; a marker names nothing.

## The covering letter

Ask the author whether the journal takes one. Then:

```bash
manuscript-guard covering-letter --begin    # writes covering-letters/<journal>.md
manuscript-guard covering-letter            # what is left in it, and what the journal asks of it
```

It writes what is on record (the title, who corresponds, the earlier papers to declare, the
confirmations) and leaves `[TO BE WRITTEN: ...]` where only the authors can speak. There is one
letter for each journal, and one for a revision: never copy one over another. A gap left
(`letter-gap`) or a number typed by hand (`letter-unbound-number`) stops the submission; write a
result as a binding. Ask the author what goes in each gap, and write it only in what they said:

1. **What the paper reports**, in two sentences a non-specialist editor can act on. The
   abstract's Conclusions is the wrong register; say what the reader will learn.
2. **Why this journal.** Not flattery — the actual reason. A recent paper it published that
   this speaks to, or the readership the finding matters for. An editor can tell the
   difference immediately.
3. **What is unusual, if anything.** A preprint, an overlapping submission, a dataset that
   cannot be shared, a conflict that needs declaring. Say it here rather than let it be
   discovered. Text reused from the authors' earlier papers is one such thing: each
   `recycled-methods-cited` note of `check` is a description to name here, with the paper
   it comes from, before the journal's similarity check shows it.
4. **The confirmations** the journal asks for, beyond the two it is begun with: ethics, where
   applicable. That all the authors approved is theirs to make true: each records their own
   approval with `manuscript-guard approve --as <author>`, and `submit` says who has not, or
   who approved a manuscript that has changed since. Never run `approve` for an author.

Do not summarise the abstract. The editor has it.

## Before you send

- Send the main document in a format the journal takes. Where the profile says
  (`submission: main_document:`) and the pack's is in none of them, `submit` says so, and
  `journal-checklist.md` carries it as an item to tick; G4 warns at submission
  (`main-document-format`). For a journal that takes a PDF, run `submit --latex`, which
  packs the PDF LaTeX makes with its source in latex/; or refresh the .docx's citations,
  save it as PDF from Word and send that, which the manifest's checksums do not cover.
- Read the pack, not the source. It is a different document once it is assembled.
- The submission check counts only where the copies of the cited works are, not in CI
  alone. A new project keeps `literature/sources/` out of git, so CI notes each quote,
  passage and earlier output it could not hold to its copy (`*-not-here`) and fails none of
  them: only the computer that holds the copies has checked them. Ask the user to run it
  there.
- Open the .docx and confirm the citations resolved and the figures are where you expect
  them, at the resolution the journal wants. `--offline` formats citations from
  `references.bib`, in the style given with `--csl`, or else the journal's style where
  `manuscript-guard style` keeps it, or else the default; without `--offline`, and with
  Zotero open, the document carries live Zotero fields.
- Check the journal profile's `notes` field. That is where the requirements no build can
  check were recorded — suggested reviewers, portal quirks, figure formats — and it exists
  because otherwise you rediscover them at 23:00 on the deadline.

## When the proof comes back

The journal typesets the document in the pack, and typesetting changes digits, signs,
decimal marks, table cells, references and affiliations. Hold the proof to what was sent:

```bash
manuscript-guard proof proof.pdf --out corrections.md
```

It lists each correction with its page and line, and names the binding a changed number
came from; then the copy-editor's changes, for you to accept or query; then what it could
not compare, a figure's picture and an equation, which still need reading by eye.
`corrections.md` is a numbered list to paste into your reply to the production office. The
tool sends nothing: the reply is the author's. A proof of a revision is compared with the
pack, so assemble the version the journal accepted first.
