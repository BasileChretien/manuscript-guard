# A paper's numbers are matched to an output's rows, a group at a time

Designed 2026-11-25, not built. Basile asked on 2026-11-25 what would make the toolkit one
that authors want to use when their only experience of AI is ChatGPT, their statistics are
limited and research is not yet their trade. One answer was to compare a paper with the output
of the program its numbers came from: SPSS, jamovi, Stata, GraphPad, a spreadsheet. He asked
how that could work when every such file has its own columns, named by whoever made it. This
section is the answer. It and the next were read twice by an Opus agent: against main at
8f4629a2f before Basile answered their questions (seven findings, three of them blocking), and
over the fixes and his answers (seven, one blocking). All were taken in. Nothing here is built
before Basile says to start.

**Basile's answers** (question boxes, 2026-11-25; each the recommendation):

| Question | Answer |
|---|---|
| 1. Which groups are matched | those the audit reads today, and also a count with its share and a mean with its SD written in prose, each by a reader of its own, in a later pull request |
| 2. When a group is "one number off" | for groups of three or more numbers only |
| 3. What `--strict` counts | neither "apart" nor "one number off", until both are measured on real papers |
| 4. Transforms | two, each named on the match: a per cent against a proportion times 100, and an estimate with its interval against their logarithms |
| 5. A text file's lines | each line of a .txt or .log is a row, and the report says so |

## Why `--against` cannot just read more formats

`load_backing` in `audit.py` reads every number of every output into one set of texts: a CSV's
rows are joined into one line, a JSON document's keys and values listed. A number of the paper
is backed where each of its parts (`parts_of`), normalised, is in that set. Nothing is rounded,
so an output that prints 1.8213 does not back a paper's 1.82, and a spreadsheet is named among
the files not read. "Auditing existing papers, and saying what the audit is worth" (above)
records what such a set was measured to be worth in this project's predecessor: with the
analysis outputs as the backing set, 100% of integers up to 100 and 97% up to 1000 already
matched, and of fifteen deliberately corrupted headline numbers it caught none.

Reading .xlsx or an SPSS export into the same set would add files to a test that is weak by
construction. What the set throws away is which numbers stand together. A program prints an
estimate, its interval and its P on one row, and a paper prints them in one phrase; neither
has to say what its columns are called for the two to be compared.

## The rules

1. **A group is matched with one row, or it is not matched.** A group is a set of numbers the
   paper prints together. The audit reads two kinds of group in prose today: an estimate with
   its interval and the P that follows it ("OR 1.8, 95% CI 1.2 to 2.7, P = 0.004",
   `stats/intervals.py`), and a test statistic with its degrees of freedom and its P
   (`stats/reported.py`). It reads a count with its share in a table's cells, and in prose only
   where both counts are written ("12 of 40 (30%)", `stats/shares.py`); and a mean with its SD
   only in the table rows the auditor names (`stats/granularity.py`, `auditing/skew.py`). A
   count with its share written alone in prose ("52 (31.7%)") and a mean with its SD in prose
   have no reader yet (answer 1). A group is matched where each of its numbers is a cell of its
   own on the same row of the same table, in any columns.
2. **No column's meaning is read.** Headers are anyone's, so the rule never asks what a column
   is called or which one holds the lower bound. The words of the row (its label, its table's
   title or its sheet) are shown beside the match, so that a reader sees at a glance that the
   odds ratio for the sessions came from the row for age.
3. **A printed number matches the cells that round to it** at its own number of places: 1.8
   matches any cell from 1.75 to 1.85, both ends included, since programs round a half either
   way. A P printed with a sign, as the audit already keeps it (`stats/reported.py`), matches
   the cells on that side of its bound: "P < 0.001" matches R's 2e-16 and SPSS's .000, which
   SPSS prints for a P under 0.0005, and a group whose P is printed so is matched on its correct
   row rather than reported with one number off. A cell that carries a sign itself, as jamovi
   prints "< .001", is a bound: it matches a P printed with the same sign that follows from it
   (under "<", a bound no smaller than the cell's; under ">", one no larger), and a P printed
   exactly that falls on the cell's side.
4. **What a match is worth is measured for groups as it is for numbers.** For each shape of
   group the paper holds (three numbers at one decimal place and one at three, say), the share
   of a fixed grid of such groups that some row of the given outputs would match. The grid is
   fixed, as `measure_discrimination`'s is, so the figure is the same on every run. It falls
   where rows are long, as a row of raw data is.
5. **The set stays for a number no group holds.** A count on its own ("164 took part") is
   compared as today, with today's measure beside it. The groups come first in the report.

## What it reports

- Matched: the group and its row: the file, the sheet or table, the row's number and its
  words. Listed in `--details` and on the page; not a finding.
- Apart: each number of a group is somewhere in the outputs, and no row holds them all. The
  set would have passed it.
- One number off: a group of three or more numbers all but one of which stand on one row,
  with no row holding them all: the row, and the number that differs ("2.7 here; 2.37 on that
  row"). Not said of a pair, where one number matching by chance is common.
- Not in the outputs: as today.

Neither "apart" nor "one number off" counts for `--strict` until both are measured on
real papers (answer 3), as #710 sets a code's severity in the audit by its precision on
real papers.

## Readers

A reader turns an output file into tables of cells, each a value with its place, and does
nothing else. No reader decides what a cell means.

- CSV and TSV: one table, kept as rows rather than joined.
- JSON: a list of objects is a table, one row for each object. In a results fragment, each
  bound `em.interval` writes names its estimate (`bounds`, `bound`), and its `level` where one is
  given or set as the emitter's `ci_level`; every level of an estimate's intervals names the
  same estimate (the example writes a 95% and a 90% interval on `ror.point`). So a fragment's
  rows are grouped by `bounds` and `level`: one row for each level, bounds with no level making
  one, with the estimate on each. Every other value is a row of its own. A fragment
  links no P to its estimate, so against a fragment a group's P is looked for among its values,
  as a number no group holds is, and does not count towards "one number off".
- .xlsx: each sheet a table, read from the workbook's XML through `safexml`, as a .docx is
  read. A cell's stored value is read, not its displayed one, and rule 3 rounds it.
- HTML: each table, titled by its caption or by the heading before it.
- Text (.txt, .log): each line is a row, and the report says that its rows are lines
  (answer 5).
- Not read: SPSS's .spv, jamovi's .omv, Stata's .smcl and GraphPad's .pzfx, until each
  format is read from its publisher's documentation. Each is named as not read, with the export
  that is.

## How we will know it works

- The measurement that sank the set, repeated. A fixture paper and its outputs, each
  headline number corrupted in turn, in three ways: a digit changed, the group taken from the
  next row, one bound of an interval taken from another row. Counted: how many the groups
  catch, and how many the set does. Recorded in this section, and each way of corrupting held
  in `tests/test_corruption.py`.
- Generated inputs. `tests/generated.py` draws outputs whose columns are shuffled, renamed
  and padded with rows and columns of other numbers, and papers whose P values are printed with
  a sign; `tests/readings.py` gains a reading of what the audit matches, so that the
  old-against-new job compares it; a property holds that a group is matched wherever its row
  is; and a broken matcher (one that ignores rows) is added to `BROKEN` in
  `tests/test_properties.py` and to `CHANGED` in `tests/test_differential.py`, and fails under
  a dozen seeds.
- Real papers with their outputs. The corpus holds papers, not their outputs. A set of
  published papers whose program output is deposited beside them (at OSF, or in a journal's
  supplement) is still to be found; until it is, false alarms are measured on the example and
  the fixtures only, and this section says so.
- The matching reads text, so its pull request runs the corpus gate.

## Pull requests, in order

1. Readers. Output files become tables of cells (CSV and TSV kept as rows, JSON lists of
   objects, .xlsx, HTML); the set is filled from the cells as it is today, so nothing an audit
   reports changes but the files it can read. The page takes the same files.
2. Groups. The matching, "apart" and "one number off", the measure by shape, and their
   section first among the comparisons.
3. Readers for a count with its share and a mean with its SD written in prose (answer 1),
   each reading text, with its own generated inputs and its own run of the corpus gate.
4. Transforms: a per cent against a proportion times 100, and an estimate with its interval
   against their logarithms, each named on the match (answer 4).
5. A text file's lines as rows (answer 5).

## Not verified

- What SPSS's and jamovi's exports to HTML and .xlsx hold, and whether they keep a table's
  title; that jamovi prints a P under 0.001 as "< .001"; that Stata's printed tables put a
  term's estimate, interval and P on one line.
- That enough published papers deposit their program output for a measure of false alarms.
