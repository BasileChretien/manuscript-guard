# An invented paper, audited

> **The paper on this page is invented.** Its drugs, its database, its people and its results
> are made up, and mistakes were put into it on purpose. Nothing here is evidence about any
> real drug or study.

This page shows what `manuscript-guard audit` said of a paper written the way most papers
are: by hand, in Word, from the files an analysis saved. Eleven mistakes were put into it.
The audit was run on the Word file and on the PDF Word made of it, then again once the
mistakes were corrected. The page says which mistakes it found, which it missed, and what
else it said, right or wrong.

> **Not yet read by the toolkit's author.** The verdicts are those of the agent that built
> the paper. This note goes when he has read them.

## What it shows, and what it does not

- **It shows what each check does on a whole paper.** It does not say how often the audit
  finds mistakes in real papers. The people who put the mistakes in also wrote the tool, and
  chose eight of the eleven knowing the audit looks for their kind. What `audit` gets wrong
  on real papers is measured on [146 published papers](false-alarms.md), and the
  [Status](../README.md#status) section says what has run on real ones.
- **The outputs here hold every result the paper reports,** so a number typed wrong is in no
  output. A real analysis rarely saves everything the paper prints. Then correct numbers are
  in no output too, and a mistake is one line among many.

## The paper and its files

*Exemplamine and falls needing hospital care in adults aged 65 years or over: an
active-comparator, new-user cohort study*, by "the manuscript-guard project", an invented
example with no real authors. Exemplamine and comparadol are invented drugs. Its title page
and running header say it is invented.

- [`analysis.py`](showcase/analysis.py) draws the cohort from a seeded random generator,
  analyses it, and saves six tables to [`results/`](showcase/results) and the figure to
  [`figures/`](showcase/figures).
- [`paper/submitted.md`](showcase/paper/submitted.md) is the paper as first sent, written by
  hand from those tables, with the mistakes in it. [`paper/build.py`](showcase/paper/build.py)
  lists each correction, writes [`corrected.md`](showcase/paper/corrected.md), and builds each
  version as a Word file and a PDF: pandoc makes the Word file, and Word adds the running
  header, removes the personal information it keeps in a file, and saves the PDF.
- The four files audited: [`submitted.docx`](showcase/paper/submitted.docx),
  [`submitted.pdf`](showcase/paper/submitted.pdf),
  [`corrected.docx`](showcase/paper/corrected.docx) and
  [`corrected.pdf`](showcase/paper/corrected.pdf).

`tests/test_showcase.py` holds the audit of the Word file to this page: it finds mistakes 1
to 6 and the P rounded twice, and none of them in the corrected file. Mistakes 7 and 8 need
`--lookup`, which a test does not run.

## How it was audited

With manuscript-guard 0.2.557, on 17 December 2026, from `docs/showcase/`:

```bash
manuscript-guard audit paper/submitted.docx --against results/ --whole-numbers "Adherence score" --lookup
```

`--whole-numbers` names the row of Table 3, whose scores are whole numbers, so that each mean
in it is held to its n. `--lookup` asks Crossref and OpenAlex about each reference.

The PDF was read twice, by two programs called `pdftotext`, because `audit` reads a PDF
through whichever is first on the PATH:

- **Xpdf 4.00,** the copy Git for Windows installs;
- **poppler 26.09.0,** the one Linux, macOS and conda install.

In both runs `MANUSCRIPT_GUARD_POPPLER` named poppler's, which rebuilds the lines into
paragraphs for the checks of the writing (G6, G14). The six reports are as `audit` printed
them:

| | Word | PDF, Xpdf | PDF, poppler |
|:--|:--|:--|:--|
| As first sent | [report](showcase/reports/submitted-docx.txt) | [report](showcase/reports/submitted-pdf-xpdf.txt) | [report](showcase/reports/submitted-pdf-poppler.txt) |
| Corrected | [report](showcase/reports/corrected-docx.txt) | [report](showcase/reports/corrected-pdf-xpdf.txt) | [report](showcase/reports/corrected-pdf-poppler.txt) |

## The planted mistakes

| # | The mistake | Word | PDF, Xpdf | PDF, poppler |
|:--|:--|:--|:--|:--|
| 1 | The Abstract kept an earlier run's adjusted risk ratio, 1.52 (95% CI 1.17 to 1.97), where the Results give 1.47 (1.13 to 1.90) | Found: in no output, and not where the paper reports its results | Found, the same | Flagged, read as "ratio1.52", but so is the corrected 1.47 |
| 2 | The crude risk ratio typed as 1.35, for 1.53 | Found: in no output, and its interval lopsided around it | Found, the same | Found by its lopsided interval |
| 3 | "94 of 663 (12.4%)", where 94 of 663 is 14.2% | Found: in no output, and not the share of its count | Found, the same | Flagged in no output only, read as "663(12.4%)exemplamine", but so is the corrected 14.2% |
| 4 | Table 1: 338 former smokers taking comparadol, for 383 | Found: in no output, and 338 of 1,120 is not 34.2% | In part: in no output only, since a PDF's tables are read as lines of text | In part: in no output only, and past the 40 numbers the report prints |
| 5 | P = 0.011 beside χ²(1) = 2.54, for 0.11 | Found: in no output, and not the P the statistic gives | Found, the same | Found by the arithmetic |
| 6 | Table 3: a mean score of 5.64 for 13 people, for 5.46 | Found: in no output, and no 13 whole numbers have that mean | In part: in no output only | Flagged in no output only, read as "5.64(1.56", past the 40 printed, but so is the corrected 5.46 |
| 7 | Reference 4's DOI is another paper's, by the same author | Found, with `--lookup` | Found, the same | Flagged, but so is the corrected DOI, its title read without spaces |
| 8 | Reference 1 was retracted in 2020 | Found, with `--lookup` | Found, the same | Found, the same |
| 9 | The E-value cited to Greenland and Robins, a paper on another method | Missed | Missed | Missed |
| 10 | The Methods and Table 2's note say the estimate was adjusted for diabetes and an earlier fall; the analysis adjusted for age group and sex only | Missed | Missed | Missed |
| 11 | The key inside Figure 1 gives the two groups' names the wrong way round | Missed | Missed | Missed |

On 7, the report itself says how far to trust such a note: on 100 published papers, 1 of
the 6 judged was right, since most gave a title in translation.

In the poppler column, "flagged, but so is the corrected" means the audit of the corrected
file listed the right value the same way, so the finding did not tell the mistake from its
correction. Read by poppler, only the arithmetic (2, 5), the retraction lookup (8) and the
list of numbers in no output for 4 did.

The last three are out of the audit's reach. It does not read the works a paper cites, so it
cannot tell that a source is the wrong one; `--cited FILE` lists each citation beside its
sentence, with the work's abstract under `--lookup`, for a reader to judge. It does not read
the analysis code, so it cannot hold the Methods to what was done. It does not see inside a
figure's picture.

## A mistake nobody planted

The Results give P = 0.002 beside χ²(1) = 10.10. The analysis saved 0.0015, which is
0.00148 rounded to four places, and the paper rounded that again. To three places the P is
0.001. The audit's arithmetic found it in all three readings, by working the P out from the
statistic. Its check against the outputs counted the same 0.002 as a rounding of 0.0015,
which it is, though not of the P itself. The corrected version gives 0.001.

## What else it said, and whether it was right

Of the Word file as first sent:

- **12 numbers in no output that are not mistakes:** 2019 twice, 2022, 2023 and the 31 of 31
  December; the 12 of "12 months" six times; and the 28 people the questionnaire reached.
  Right to list: no output holds them, and `--strict` counts them. A reader checks each and
  moves on.
- **"χ²(1" twice among the numbers in no output.** These are the tests' degrees of freedom,
  read as values. A false alarm, written as `chi-square(1)` or `χ2(1)` as well.
- **2023, in the Abstract, not where the paper reports its results.** True as read: the
  Methods give first dispensings up to 31 December 2022 and 12 months of follow-up, which
  end in 2023, but never write 2023. A reader checks it and moves on.
- **"CI" never defined.** True: the paper uses it without spelling it out. A fair question,
  which `--known CI` answers for readers who know it.

Both readings of the PDF said the same, and added:

- **"MR, SS, TD, AN" asked about as short forms never defined.** They are the initials of
  reference 1's authors. A false alarm.
- **In the corrected PDF only: "STROBE is used here, and defined later".** STROBE is never
  spelled out in the text, so the question is fair, but the "definition" it found is in the
  title of reference 3. The same sentence in the first PDF drew nothing.

The reading by poppler also said 65 numbers were in no output, not 22. In many of its lines the
spaces between words are lost ("in94of 663(12.4%)exemplamine", "1,783new"), so numbers come
out joined to words and match nothing, and the share in mistake 3 is never read as one. Its
check of the Abstract against the Results lost "for12months" and "in14.2%" the same way. This
is a defect in how `audit` reads a PDF Word makes, not a mistake in the paper; poppler's own
default reading keeps the spaces.

## After the corrections

- **Word:** nothing in the arithmetic, nothing in the references, 14 numbers in no output
  (the dates, the months, the 28, the two "χ²(1"), 2023 in the Abstract, and the question on
  "CI".
- **PDF, Xpdf:** the same, with STROBE, and the initials of the authors of references 2 and 3
  (JL, DB, DG, SJ, PC, JP) asked about as short forms.
- **PDF, poppler:** what Xpdf said, and what the lost spaces gave: 63 numbers in no output,
  the corrected values of mistakes 1, 2, 3, 5 and 6 among them; 5 numbers of the Abstract not
  where the paper reports its results, the corrected estimate among them; and entry 4 again
  said to have another work's DOI.

## Making it again

```bash
cd docs/showcase
python analysis.py           # needs numpy and matplotlib
python paper/build.py        # needs pandoc, and Word on Windows with pywin32
```

With the same versions of numpy and matplotlib, `analysis.py` writes the same files on every
run. `build.py` writes new Word files and PDFs each time.
