# How often a warning is wrong

manuscript-guard was run over real papers that nobody wrote for it, and the warnings it gave were judged true or false against each paper's text. This page gives, for each kind of warning, its code, the share judged false: how far an editor, a referee or an author can take a warning of that kind on trust. It counts warnings and failures only. A note or a question accuses nothing, and the notices that say how a paper was read say nothing about the paper.

Measured with manuscript-guard 0.2.524 (commit `5e6555da9`), in the corpus's run `main-5e6555da9`, on 146 papers, and counted on 2026-12-03. The verdicts read are 2,547 from the first judging and 1,899 from the later batches; left out: 19 verdicts on papers found after judging not to be manuscripts; 12 problems a judge noticed that no warning raised; 7 warnings a judge could not settle from the text. The page is drawn by `tools/false_alarms.py` from [its counts](false-alarms.yaml), which hold no paper's text, and is drawn again whenever a new run of main becomes the base of the corpus gate ([Measuring the gates on real papers](corpus.md)).

## In all

By command, `audit` first: it is the one an editor or a referee runs on a paper they did not write. `check` reads a paper brought into a project, and `compare` two versions of it.

| command | papers | warnings | in papers with a verdict | judged | false | share false | 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `audit` | all, 133 | 1,278 | 1,190 | 1,149 | 175 | 15% | 12% to 19% |
|  | Word, 51 |  | 522 | 507 | 44 | 8.6% | 5.9% to 12% |
|  | PDF, 45 |  | 337 | 333 | 84 | 25% | 18% to 33% |
|  | LaTeX, 28 |  | 301 | 279 | 43 | 15% | 9.9% to 20% |
|  | Markdown, 9 |  | 30 | 30 | 4 | 13% | 0% to 30% |
| `check` | all, 71 | 942 | 637 | 625 | 79 | 12% | 8.8% to 17% |
|  | Word, 45 |  | 390 | 382 | 40 | 10% | 7.4% to 14% |
|  | LaTeX, 26 |  | 247 | 243 | 39 | 16% | 8.4% to 25% |
| `compare` | all, 6 | 64 | 54 | 40 | 13 | 24% | 8.3% to 52% |
|  | LaTeX, 6 |  | 54 | 40 | 13 | 24% | 8.3% to 52% |

*Papers* are those with a judged warning from the command; *warnings*, all the command gave about the papers; *in papers with a verdict*, those of a code in a paper where a warning of that code was judged, which the share is of. The share weighs each paper's judged warnings of a code by all its warnings of that code, so a code that gives many warnings weighs much. `check`'s leave out the warnings every new project gives before anyone writes in it, an empty analysis plan say, which are about the project and not the paper.

## By code

A code's share is given where 10 or more of its warnings were judged, from 3 papers or more. What each code says is in [What is checked](gates.md) and [Auditing a paper](audit.md).

| code | given by | warnings | judged | false | share false | 95% interval | papers |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `G3/figure-colours-confused` | check | 95 | 95 | 16 | 17% | 4.7% to 38% | 9 (LaTeX 9) |
| `G6/ai-cadence` | audit, check | 71 | 39 | 3 | 7.7% | 0% to 20% | 27 (Word 18, PDF 2, LaTeX 5, Markdown 2) |
| `G6/ai-phrasing` | audit, check, compare | 156 | 156 | 34 | 22% | 11% to 34% | 53 (Word 21, PDF 19, LaTeX 12, Markdown 1) |
| `G6/vague-attribution` | audit, check | 20 | 12 | 5 | 42% | 9.1% to 77% | 9 (Word 3, PDF 2, LaTeX 4) |
| `G7/entries-not-told-apart` | audit | 21 | 21 | 2 | 9.5% | 0% to 29% | 21 (PDF 16, LaTeX 5) |
| `G7/entry-never-cited` | audit | 24 | 24 | 5 | 21% | 3.3% to 42% | 5 (Word 2, PDF 1, LaTeX 2) |
| `G7/novelty-unsearched` | check | 35 | 34 | 5 | 14% | 2.6% to 31% | 19 (Word 15, LaTeX 4) |
| `G14/abbreviation-redefined` | audit, check, compare | 547 | 535 | 58 | 11% | 6.0% to 17% | 72 (Word 30, PDF 22, LaTeX 18, Markdown 2) |
| `G14/abbreviation-unused` | audit, check, compare | 621 | 349 | 50 | 14% | 8.6% to 20% | 96 (Word 36, PDF 35, LaTeX 18, Markdown 7) |
| `G14/abbreviation-used-before-defined` | audit, check, compare | 172 | 155 | 28 | 18% | 9.7% to 28% | 36 (Word 22, LaTeX 13, Markdown 1) |
| `G14/code-name-in-prose` | check | 44 | 44 | 5 | 11% | 2.2% to 39% | 10 (Word 7, LaTeX 3) |
| `G14/notation-p-symbol` | audit, check | 23 | 23 | 2 | 8.7% | 0% to 27% | 12 (Word 11, PDF 1) |
| `G14/notation-sign-spacing` | audit, check | 50 | 44 | 2 | 4.4% | 0% to 15% | 23 (Word 16, PDF 7) |
| `G14/notation-unit` | audit, check, compare | 33 | 24 | 8 | 33% | 13% to 54% | 23 (Word 6, PDF 12, LaTeX 4, Markdown 1) |
| `G14/spelling-mixed` | audit, check | 24 | 14 | 3 | 21% | 0% to 48% | 14 (Word 10, PDF 4) |
| `G14/spelling-variant` | audit, check, compare | 181 | 174 | 20 | 11% | 5.4% to 19% | 54 (Word 22, PDF 18, LaTeX 12, Markdown 2) |
| `audit/does-not-fit` | audit | 16 | 16 | 0 | 0% | 0% to 19% | 8 (Word 4, PDF 4) |

## Codes with too few judged warnings

Fewer than 10 judged, or from fewer than 3 papers: too few to say what share is false.

| code | given by | warnings | judged | true | false | papers |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `G2/code-block-unread` | check | 1 | 1 | 1 | 0 | 1 |
| `G5/guideline-claimed-not-declared` | check | 5 | 5 | 4 | 1 | 5 |
| `G6/revision-residue` | audit, check | 5 | 3 | 1 | 2 | 2 |
| `G7/citation-beyond-list` | audit | 1 | 1 | 0 | 1 | 1 |
| `G8/p-decision-error` | check | 1 | 1 | 1 | 0 | 1 |
| `G8/p-inconsistent` | check | 5 | 5 | 5 | 0 | 4 |
| `G12/registration-undeclared` | check | 1 | 1 | 1 | 0 | 1 |
| `G14/notation-interval` | audit | 1 | 1 | 1 | 0 | 1 |
| `G14/notation-percent` | audit, check | 15 | 8 | 8 | 0 | 8 |
| `G14/notation-space-missing` | audit | 6 | 6 | 1 | 5 | 6 |
| `BUILD/tex-not-input` | check | 7 | 7 | 5 | 2 | 2 |
| `audit/sum-off` | audit | 3 | 3 | 3 | 0 | 2 |
| `compare/claim-moved` | compare | 2 | 2 | 0 | 2 | 1 |
| `compare/claim-stronger` | compare | 7 | 7 | 1 | 6 | 2 |
| `compare/claim-weaker` | compare | 4 | 4 | 2 | 2 | 2 |

4 other codes gave 87 warnings, none of them judged.

<details><summary>The codes, with their warnings</summary>

`G2/cited-out-of-order` 15, `G2/display-not-cited` 47, `G2/pointer-to-nothing` 8, `G9/analysis-not-in-methods` 17

</details>

## Papers held out from the tuning

The rules were changed, pull request by pull request, against the verdicts above, so on those papers they look better than they are. Another 48 papers are held out: they are measured at the end of a stage of the work only, never shown to whoever changes a rule, and joined to the tuning papers after three such measures. Their shares are given by command and format, not by code, which would show where to look.

Measure 2, with manuscript-guard 0.2.519 (commit `cbd6acacb`), in the run `main-cbd6acacb`:

| command | papers | warnings judged | false | share false | 95% interval |
| --- | --- | ---: | ---: | ---: | ---: |
| `audit` | all, 43 | 346 | 108 | 31% | 18% to 43% |
|  | Word, 11 | 71 | 10 | 14% | 4.5% to 29% |
|  | PDF, 12 | 124 | 41 | 33% | 20% to 42% |
|  | LaTeX, 14 | 132 | 54 | 41% | 10% to 62% |
|  | Markdown, 6 | 19 | 3 | 16% | 0% to 44% |
| `check` | all, 20 | 150 | 43 | 29% | 16% to 42% |
|  | Word, 9 | 34 | 8 | 24% | 3.2% to 52% |
|  | LaTeX, 11 | 116 | 35 | 30% | 13% to 46% |

## The papers

The tuning papers are openly licensed preprints and articles, most of them in English, found on PubMed Central 36, arXiv 32, PsyArXiv 16, Zenodo 15, SocArXiv 13, the Journal of Open Source Software 12, EdArXiv 11, OSF Preprints 6, SportRxiv 3, MetaArXiv 2. They stay out of this repository, since few of their licences allow passing them on. The held-out papers are given by format alone: a field or a source beside it could name the paper.

| format | tuning | held out |
| --- | ---: | ---: |
| Word | 57 | 13 |
| PDF | 45 | 13 |
| LaTeX | 32 | 14 |
| Markdown | 12 | 8 |

| field of the tuning papers | papers |
| --- | ---: |
| psychology | 19 |
| medicine | 18 |
| sociology | 15 |
| education | 12 |
| research software | 12 |
| biology | 7 |
| machine learning | 6 |
| multidisciplinary | 6 |
| public health | 5 |
| astrophysics of galaxies | 4 |
| econometrics | 4 |
| populations and evolution | 4 |
| applied statistics | 4 |
| research on research | 3 |
| nutrition | 3 |
| pharmacoepidemiology | 3 |
| sport science | 3 |
| ecology | 2 |
| pharmacology | 2 |
| agriculture | 1 |
| chemistry | 1 |
| statistical mechanics | 1 |
| computer science | 1 |
| information theory | 1 |
| general economics | 1 |
| theoretical economics | 1 |
| high-energy physics, theory | 1 |
| number theory | 1 |
| nursing | 1 |
| instrumentation and detectors | 1 |
| physics and society | 1 |
| tissues and organs | 1 |
| statistical methodology | 1 |

## What these shares do not measure

- **Warnings never given.** Only what the tool said was judged. A problem in a paper that no rule flagged is counted nowhere, so this page says nothing of how much the tool misses. The judges noted 12 such problems in passing, but they were not asked to look for them, and that number is no measure of what is missed.
- **Papers unlike these.** The papers above come from the fields and the sources listed, and most are in English. A field with notation of its own, another language or another kind of file may fare worse. `audit`'s share false on the held-out PDFs was 33%, against 25% on the tuning PDFs.
- **The same papers tuned on.** A share above is of the papers the rules were corrected against, and flatters them; the held-out shares show by how much.
- **Who judged.** Model judges, each given the paper's text and one written brief of what each code claims: in the first judging one judge for each field, and in the later batches two judges blind to each other, the findings they split on decided by the toolkit's author, who also read 20 of their agreements once. No editor judged them.
- **True but minor.** A warning judged true is one whose statement about the text holds. It may still not be worth an author's time.
- **A sample of each paper.** The first judging took at most ten warnings of each code in each report, spread through its list, and a paper's judged warnings stand for its others of the code. A code's warnings in a paper with none judged count among its warnings and not in its share.
- **The interval.** It is the wider of two: the papers drawn again 2,000 times with replacement, which allows for false alarms that cluster in a few papers, and Wilson's score interval at the share and the number judged, which still has a width where no judged warning was false. Both treat the papers as drawn at random from papers like them, which they were not.

## Drawing it again

```bash
python tools/corpus.py counts <run>      # docs/false-alarms.yaml, from the corpus
python tools/false_alarms.py             # this page and the README's line
```

The held-out section is counted again only at a measure of the held-out set, with `--heldout <folder> <run> --milestone <n>`; otherwise `counts` keeps it as it stands.
