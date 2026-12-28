# Structure

## The toolkit repository

```
manuscript-guard/
  src/manuscript_guard/
    contracts/     # schemas for results, ledger, authors, paper
    gates/         # one module per gate; deterministic, no LLM
                   #   includes journal.py and reporting.py: the guideline checkers
    build/         # md -> docx/pdf, zotero.lua, CSL, tables, figures
    zotero/        # BBT JSON-RPC client, citation-key pinning checks
    panel/         # model providers: the review panel's, the app's assistant's; no gate imports it
    literature/    # stored sources, quote and value verification
    reporting/     # recipe-driven checklist transcription
    text/          # masking, tokenising, placeholders, docx and code readers
    data/          # the shipped convention, structural and term rules
    profiles/      # shipped, read-only: checklist recipes, journal profiles
    paths.py       # what is shipped vs what a project writes; see the note below
  r/manuscriptguard/   # mg_emitter() -> results fragment with provenance
  .claude-plugin/   # marketplace.json: the repository is its own plugin marketplace
  plugin/
    skills/  hooks/
  profiles/        # the *workspace*, not shipped data: downloaded guideline documents
    reporting/     #   and the profiles transcribed from them. Gitignored.
  example/         # synthetic pharmacovigilance study: demo and test fixture
  tests/
```

The two `profiles/` directories are not a duplication. Shipped and read-only data travels
inside the package so a wheel carries it; documents a user downloads and profiles built from
them are written into the project being worked on, never into `site-packages`. Keeping both
in one root-level directory is what made `manuscript-guard fetch` fail on every installed
copy — see the note under "What an adversarial review found".

## What it scaffolds into a paper project

```
<paper>/
  paper.yaml            # target journal, English variant, reporting guideline
  authors.yaml          # author block, CRediT roles, funding, competing interests
  analysis/             # R or Python; its only output of record is results.json
  results/results.json  # machine-written, never hand-edited, provenance-stamped
  literature/
    sources/            # PDFs and abstracts, filed by citation key
    ledger.yaml         # verified extracted values, each keyed and quoted
  manuscript/*.md       # prose with {{results.x}} / {{lit.y}} and [@citekey]
  manuscript/supplementary/*.md   # the same, built as its own document
  figures/              # scripts that may read results.json and nothing else
  build/                # docx/pdf artifacts, gitignored
  AGENTS.md             # the rules of the project, for any agent working in it
```

`AGENTS.md` is there because the skills and the hooks reach an agent only where they were
installed, and several agent tools read that one file at a project's root on their own. It
holds what the guarantee rests on, on one short page: machine-written files are not edited,
`check` runs before a build, and nobody but `check` decides that the manuscript is clean. It
is worded to hold in any project at any time, because it is written once: a finding is never
typed, though a convention, a pointer, a label or a name is; `check` decides for the stage
the project declares; and for how to install the skills it points to the README without
saying what the README holds for which tool. Where it does not hold, Known gaps says so. It
names no agent tool. Like every file of the scaffold it is never written over an existing
one; where a repository already has an `AGENTS.md` that does not mention the toolkit, `init`
prints the rules to add, because an agent there would otherwise read rules that say nothing
of `results/`. It is advice to the reader and enforces nothing: the gates do that. Run where a
`paper.yaml` already was, `init` names each file and folder it made, if any, and points to
`manuscript-guard next`, which reads where the project stands; it used to end, there too, on
the advice for a project's first day: describe the authors, then write a first analysis.

`manuscript/supplementary/` is read by every gate that reads prose — a fabricated number in a
supplementary table is still fabricated, and a supplement nobody checks is the obvious place
to put one — and excluded from the two places that mean the main text specifically: the
journal's word and display-item limits, and the count the title page declares to the editor.
It builds as `supplementary.docx` and reaches the pack as its own file. A directory rather
than a declaration, matching how figures and results already work, and because a heading can
be renamed without anyone noticing what left the submission.

A document of its own also comes back from a co-author on its own. `import` compared every
returned document with a fresh build of the paper, so an edited `supplementary.docx` reported
every paragraph of the paper as deleted in Word and applied none of its own edits. The source
stamp cannot tell the two documents apart: both are built from the same sources and carry
the same one. The paragraph identifiers can, because each names its source file. A document
whose identifiers all come from `manuscript/supplementary/` is compared with a fresh build of
the supplement, and one whose identifiers all come from the paper with a build of the paper.
One carrying both is refused: neither build accounts for it. Word drops the identifier of a
single paragraph it pastes, so only two or more paragraphs pasted across bring one along. A
document carrying none is refused too when the project has a supplement, since it could be
either. Whether there is a supplement is read from the source files: a supplement of
headings and tables carries no identifier, and read from the identifiers it was taken for no
supplement, so its document was compared with the paper.

`authors.yaml` is structured rather than prose because journals want more than name and
affiliation: CRediT roles per author, corresponding-author contact block, equal-
contribution groups, ORCID, funding and competing interests. One validated file fills the
title page, the declarations section and the submission form, and the submission gate
refuses to build while a required field is empty. A human-readable Markdown version is
rendered from it.
