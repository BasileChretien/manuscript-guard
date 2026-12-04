# An effect claimed on a case report, a letter or a comment is noted

The fitness half of the reference-currency design (2026-11-04, its section 2.1): is this kind
of work suitable for what the sentence uses it for? A case report shows that something
happened to one patient; an editorial, a letter or a comment says what someone thinks.
None of them can show that one thing affects or causes another. G7 notes
(`effect-claim-weak-source`, `gates/weak_sources.py`) a cited sentence when all of these
hold:

- it cites one or more works, as `gates.passages.citing_documents` reads them: the main text
  and `manuscript/supplementary/`, Markdown or LaTeX;
- it holds a word that `claims.py` places on the effect or the causation rung of its ladder
  (`data/claim_strength.yaml`), read on that one sentence as `auditing/causal.py` reads one:
  both rungs here, since "increased the risk", cited to a case report, claims an effect it
  cannot show;
- it holds none of the hedges that list names: "may cause" says what a case report can
  support;
- every work it cites has PubMed publication types in its lookup record
  (`sources.pubmed.pubtypes` of `literature/lookups/<citekey>.yaml`, the record's digest as
  `lookup` wrote it), and each work's types, once the types that say nothing of the evidence
  are set aside, are case reports, editorials, letters or comments only.

Both sets are written out in the module. `WEAK` is PubMed's "Case Reports", "Editorial",
"Letter" and "Comment". `GENERIC`, set aside before a work is read, is "Journal Article",
"English Abstract" and the "Research Support, ..." types: what every article is, a
language, and who paid. Any other type, a trial, a review, an observational study, makes the
work one that may show an effect. A work with generic types only is not weak.

A work whose types are not known silences the sentence: no record, a record changed by hand,
a record of a DOI or PMID the `references.bib` entry no longer has (judged as G7's lookup
checks judge it), no PMID, or PubMed silent. An unknown work beside a letter may be the trial that shows the
effect. A negation does not silence it: "X did not reduce Y", cited to a letter only, claims
as much about an effect as "X reduced Y".

It is a note at every stage and never more, because the words are read from a list, which
is not an exact reading of what a sentence claims. The note names the sentence (at the line
its paragraph starts on, as G7's other checks of a cited sentence do), each word of the two
rungs with its rung, and each cited work with its types and the day its record was written.
The finding is the registry's fact and the rule; no model reads anything.

The types are read by a private reader of the module. The registry-facts pull request, built
at the same time, adds a public `publication_types(record)` to `gates/lookups.py` that also
reads a PMID PubMed gives for a DOI; whichever of the two merges second switches the reader
to it.
