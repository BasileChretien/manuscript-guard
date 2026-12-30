# A finding quotes what it is about

The measurement below, "What the panel finds of the defects we know", gave a reader only the
paper's title and abstract, and that reader raised all four defects the example's first
panel had found, nearly always as major: 5.9 major findings a reading, against 1.8 and 1.7
from the readers of the whole paper. A finding raised is no evidence that the paper was
read. Nothing compared a finding with the manuscript: its `where` was free text, often
null, and a record kept the digests of the files read and none of their words. Item 1 of
the plan of 2026-11-06 is the answer, and Basile took its four decisions that day, and four
more on 2026-11-07, each as recommended.

**A finding gives `quote`**: at least four words copied from the manuscript, from the place
the finding is about, or, for something missing, the heading of the section where it
belongs. The prompt asks every reader of the manuscript for one, and `review_reply` takes
it, null or blank read as left out. The quote is the reader's, sealed with the reading
where it is given, so every record sealed before it keeps its seal and is read as before
(D1.4).

**It is looked for once, when the reading is filed** (D1.3), in what the reading read:
`review --run` in the manuscript as each model was sent it, file by file, with its values
and tables printed (`Material.texts`); `review --seal` in the files whose digests a reading
filed by hand carries, as they are written, front matter and comments out, and as the build
prints them, since a person may have read either. `review --record` writes no findings, so
a hand-filed reading's quotes are complete only when it is sealed, and are looked for then.
Where a file the reading carries has changed since its digest was taken, what it read is
not there to read again: no check is made, the seal is written all the same, and it says
so. Checking at `check` instead would read the text against the results of the day, which
the file digests do not cover: a model's quote of a number it was sent stops standing when
the analysis is run again.

**A quote is found as G7 finds a passage in a work's source** (`gates.quotations.words_in`,
which `literature/passages.py` uses too): white space, curly quotes, dashes and ligatures
folded by `normalise`, as whole words, so "nalysed" is no part of "analysed", and piece by
piece in order where words are left out with "...". Markdown's marks of emphasis and code,
a table's cell walls and a heading's hashes are no words, and are taken out of both sides
first (`anchoring.plain`), since a model is sent the Markdown and a person copies from
Word; and what pandoc prints otherwise than it is written is read as Word shows it, a
link as its text, `H~2~O` and `10^3^` as what they hold, `--` and `---` as a dash (round 1
of #581). **A quote anchors with four words or more, or as a heading's whole title**
(Basile, 2026-11-07): a word or two is found in any paper, and the example's abstract opens
its paragraphs with a bold "Methods." that is no heading. Of a quote with words left out,
only the pieces of two words or more count towards the four, since one word between
elisions is found in almost any paper too (Basile, by question box, round 1 of #581). A
heading is matched with its number ("2.1", "12", "S1.") and a closing stop set aside, a
year opening a title being part of it; a word of a heading is not its title. Words of a
script written without spaces are counted as G7 counts the words beside a value. **Two whole
cells of one row of a table or more anchor a quote too**, whatever their words (an author's
panel, 2026-12-15: a reading quoted "| <study> <year> | <design> |" from a pipe table, three
words, and the seal said it was not found; Basile, "Whole cells count"): with the bars or
ampersands between them, each piece between two must be a cell, and without them their words
must be the cells' together, in the row's order (`anchoring._whole_cells`). One cell, cells
of two rows and part of a cell do not. A quote too short for any of these is told so, "1 too
short (h6: 3 words, 4 needed)", by the seal and by `finding-unanchored`, rather than said not
to be found, and `review --run` counts them among the unanchored.

**What was found is kept**, as `quotes: {anchored: [...], unanchored: [...]}` at the end of
the record, before the seal, and sealed with it where given: a finding made anchored by
hand is `reading-altered`, and `review --seal` refuses a reading that already holds
`quotes`. A model must quote and a person may not (D1.2), so a model's finding with no
quote is unanchored, and filed: its reply is not refused, since nothing paid for is thrown
away for a missing field (Basile, 2026-11-07, as with an empty `edits`). A person's
finding with no quote is in neither list. G11 reads the lists of a reading whose seal holds,
never the text, and passes over any id that is no finding of it.

**Unanchored findings are counted apart and still answered** (D1.1). `check` gives
`review_findings_anchored` and `review_findings_unanchored`, and a reading with unanchored
findings is a note, `finding-unanchored`, naming them, at every stage: the reading is
sealed, so a warning would be one its author could never clear (Basile, 2026-11-07). An
open major finding that is unanchored says so, `[unanchored]`, and blocks a submission as
any other: an unanchored finding may still be right, and the author answers it. `review`
gives each reading's counts beside its findings, and `review --run` each reading's as it is
filed. A design round reads the plan, and its readers are not asked to quote: a quote one
gives is kept and sealed, and looked for nowhere (Basile, 2026-11-07; Known gaps).

**Measured, the quote does not answer the question that started it.** On 2026-11-08 (in
"What the panel finds of the defects we know") the blank reader quoted in every finding,
and all 48 of its major findings were anchored, on its abstract's sentences and heading: a
finding about something missing quotes the nearest words it was sent. Asking for the quote
lowered its count only from 5.9 to 5.3 major findings a reading, less than the spread
between its readings. A quote shows where
in the manuscript a finding points, which the grouping below needs; it is no evidence that
the reader read the part the finding is about.

**Where a quote points is kept, and `review` shows which readers point at one sentence.**
Findings of different readers that quote one sentence are put together without a model
(`quote_places.py`), and Basile took its five decisions on 2026-11-08, each as recommended:

- **The place is the sentence that holds the quote.** A quote that is a heading's whole
  title is at that heading. One across two sentences in a row is at both; one across three
  or more stands in the text and is placed nowhere. One whose words stand in two places, an
  abstract repeating a sentence of the Results, is at each. A sentence is cut as G8 cuts
  one (`claims.sentence_pieces`), and also at a heading's line, so the paragraph straight
  under a heading is no part of it, and in LaTeX at an environment's `\begin` and `\end`.
  A Markdown file is cut on G8's reading of it, a citation group filled whole, so that
  neither "[@a, p. 12]" nor a binding alone on its line ends a sentence (round 1 of #587),
  and the stop G8 blanks with an address or a citation's key, "(https://a.org/b)." or
  "@smith2020.", kept, so that it ends one (round 2; Known gaps has where it does not).
  Its section is the heading over it of the first level that has two headings or more in
  its file, so that a paper's title typed as the one heading over the rest is not the
  section of a sentence under them, and a subsection's sentence is its section's.
- **It is found when the reading is filed, and sealed.** `review --run` and `review --seal`
  find each anchored quote's places where they find the quote (D1.3), and keep them in
  `quotes.places`, each with its file, its section and the sentence as written, white space
  folded, its first 400 characters. `review --seal` looks in the files as the build prints
  them first, and as they are written only where the quote is not found there, so that a
  person's quote of a sentence and a model's are at one place where they can be. Found
  later, a place would be looked for in the results of the day, which no digest covers. A
  reading sealed before places were kept has none, and `review` says how many of a round's
  readings with anchored findings have none.
- **Readers are counted within one round**, each by name, a named reading's reader or else
  its `reviewed_by`: a model that read three remits is one reader, and two findings of one
  reader on one sentence count once.
- **It is shown and decides nothing.** `review` lists, under each round, the sentences two
  readers or more quote, with the number of readers, the sentence's opening, and each
  reader's findings by remit and id; then how many places one reader quoted, how many
  anchored findings stand in no one sentence or two, and how many readings were filed
  before places were kept. No gate reads `places`, and G11's counts and verdicts are those
  of a reading without them (a test holds that).
- **Each reading's sections are shown too**, as `quotes in: Abstract 5, Methods 1`, a
  finding once in each section its quote stands in. A reading sent the whole paper whose
  quotes all sit in the abstract stands out. That such a reading read less of the paper is
  not measured: the blank reader of 2026-11-08 quoted its abstract because it was sent
  nothing else (Known gaps).

- **As data, with where the words stand today** (R4 of the desktop app's release 0.3). `review
  --json` gives the rounds to a program that shows them, from the functions the printed text is
  made with (`review_told.py`). A place in a record is of the text its reader read, and a page
  that shows a finding beside the paper needs to know whether the sentence is still there. So each
  quote is looked for again in the text as it is, as `review --seal` looks, and the two answers
  are given apart, `filed` and `today`: the second is of the results of the day, which is why it
  is written nowhere. It says that the words stand or do not, and never that a finding is
  answered. No line is given, since the text is looked in as the build prints it. Who wrote a
  `resolution` is in no record, so it is not said; a name goes with `overridden` alone.

A group is of findings that point at one sentence, not of findings that say one thing: the
blank reader quoted the opening of its Results for nine findings on four defects, and
readers who raise one defect may each quote another sentence. The count says how many
readers looked at a sentence closely enough to quote it, and no more.
