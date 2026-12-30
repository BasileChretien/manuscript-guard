# Compliance is data, not code

Neither a journal profile nor a reporting checklist is compiled into the tool. Both are
YAML retrieved from the source that owns them and stamped with the date it was read, and
the reasoning is the same in each case.

**Journal guidelines change without announcement.** A limit hard-coded in the tool would
eventually be wrong, and wrong *silently* — the worst kind. Profiles state only what the
journal's page actually says; an absent limit is not checked, because a guessed one
produces confident failures about a rule that does not exist. A profile over a year old
warns. Switching journals after a rejection means writing a second profile and reading the
resulting failure list, which is the reformatting job itemised.

**A required statement counts where it prints as one.** A profile's statement patterns, and
a structured abstract's required headings, are searched with HTML comments and fenced code
blanked (`scannable`). A comment prints nothing, and a listing prints its lines as code, not
as a declaration. `# Funding` is a heading in Markdown and a comment in R and Python, and
inside either it met the funding statement of a paper that had none. A statement written in
a fenced block therefore does not count, and no journal takes one written as code. The
blanking is close to what pandoc prints but not the same; where they differ is under Known
gaps.

**Checklists are transcribed from their official documents, never written from memory.**
Item text that is approximately right produces confident coverage of the wrong things, and
approximately-right official wording inside a toolkit whose whole argument is that
approximately right is not good enough would undermine the thing being built.

So a checklist is a **recipe plus a document**. The recipe says where the items sit — which
table, which columns, how sub-items are written — and `manuscript-guard transcribe` turns
the guideline's own file into a profile. The transcription is a deterministic function of
the document and the recipe: re-run it and you get the same profile; run it against a
revised checklist and the diff is the revision. Every item is then verified to appear
verbatim in the document, using the same comparison the literature ledger uses for a quote.

Seventeen checklists have recipes: STROBE (34 items), RECORD (13), RECORD-PE (15), CONSORT
(41), SPIRIT 2025 (53), PRISMA 2020 (42) and its abstracts checklist (12), READUS-PV (32)
and its abstracts checklist (12), TRIPOD in its three variants (31 development, 31
validation, 37 both), TRIPOD+AI (52) and its abstracts checklist (13), STARD 2015 (34),
CHEERS 2022 (28) and ARRIVE 2.0 (21). TRIPOD+AI and CHEERS 2022 are read from tables of
their statement papers, as Europe PMC serves their full text: no checklist file of
TRIPOD+AI is better than its paper, and the file CHEERS's publisher offers did not answer
an automated download. Each recipe says which it read (`read_from`), and records a digest
of the table's rows rather than of the file. The three TRIPOD 2015
recipes record that TRIPOD+AI replaced them (`superseded_by`), and G5 warns a project that
names one. An eighteenth recipe is not a checklist: SANRA (6
items), the scale an editor or a reviewer scores a narrative review with, which exists because
no reporting guideline covers a narrative review and the first manuscript written with this
toolkit is one. A scale's profile says `kind: scale`, and the submission pack presents it as a
scale rather than as a completed reporting checklist, because those are different claims. READUS-PV is the guideline for disproportionality
analyses of spontaneous reports, and is more directly applicable to signal-detection work
than STROBE.

Three more were added on 2026-11-12: MDAR (18 items), for papers in the life sciences, and the
two tables of the EASE SAGER checklist of 2022, for reporting sex and gender (18 items for
studies with human participants, 13 for other studies). Neither belongs to a design, so
`study_types.yaml` names neither, and a project lists them beside its design's guideline.

**The repository ships recipes, not transcribed text.** Licences were read on 2026-08-03 and
are recorded per recipe and in [ATTRIBUTION.md](../../ATTRIBUTION.md). The picture settles the
design: RECORD is explicitly CC BY, STROBE and ARRIVE are CC BY through their statement
papers, **READUS-PV is CC BY-NC**, and four state no reuse licence at all. A repository
shipping their text would have to satisfy the strictest of them, and one of them is
non-commercial.

**Fetching is not redistributing.** When the tool downloads from the publisher's own URL
because the user asked it to, the user obtains the document exactly as they would by
clicking the link, and the project distributes nothing. That is the structure:
`manuscript-guard fetch` retrieves, `transcribe` builds the profile locally, and both the
documents and the generated profiles are gitignored.

Three decisions follow from it:

- **Never during `pip install`.** Installs run offline in CI and sandboxes, network
  side-effects break reproducible builds, and a silent download means nobody reads the
  terms. Fetching is an explicit command.
- **The licence is printed before the download**, not filed away afterwards.
- **The document is checksummed against the recipe.** A recipe encodes which table and which
  columns hold the items, so a silently revised checklist would otherwise produce a
  plausible wrong transcription. A mismatch stops the build and names the source URL;
  `--allow-changed` overrides it deliberately.

A uniform "never redistribute" rule is kept even for the CC BY ones. Per-guideline
judgements have to be re-made whenever a guideline is revised or a new one is added, and one
command is a small price for never having to reason about it again.

A guideline named in `paper.yaml` with no retrieved checklist **fails loudly** rather than
passing quietly.

The example carries an openly invented journal and checklist, labelled as such in both
files, exactly as it carries invented literature sources.

## What the verification caught

Writing the transcriber and trusting it would have been the obvious mistake. Verification
caught two parser bugs that produced plausible, wrong output:

- **Continuation rows were read as section headings.** STROBE writes item 1 as two rows, the
  second with only the text cell filled. Treating that as a heading dropped every sub-item:
  the first run produced 22 items where the document has 34 rows, and looked right, because
  STROBE does have 22 numbered items.
- **Multi-item cells were truncated.** RECORD packs three extension items into one cell
  ("RECORD 6.1: … 6.2: … 6.3: …"). Reading only the first gave 8 items instead of 13.

A third bug was found by verification failing on correct transcriptions: `document_text`
joined Word runs with spaces, and Word splits runs mid-word, so "study's" became "study 's"
and true quotes looked false.

## Not every checklist can be verified equally

ARRIVE 2.0 publishes no Word checklist. Both its sets are printed side by side on one page
of a PDF, so there is no table to read — only a visual grid, recovered by cutting the page
at the column boundary and each column into topic, number and text sub-columns. The page is
asked for in UTF-8 and decoded strictly: one `pdftotext` cannot give in UTF-8 is refused,
not transcribed with a letter replaced.

That path cannot support the same verification. Topic words wrap into the left margin of
continuation lines and land *between* an item's own text fragments, so an item's full text
is genuinely not contiguous in the page however correct the extraction. Only each item's
**opening clause** is verified, which still catches a mis-cut column or an item attributed
to the wrong number, but not a wrongly assembled tail.

Rather than let that pass unmarked, every profile now records a `verification` field, and
ARRIVE's says `opening clause only (column-laid-out PDF)`. Two different guarantees should
not look identical in the output.

MDAR and SAGER are Word tables saved as PDFs, and neither the table reader nor the column
reader can read them. SAGER centres each item's number against its text, so a two-line item's
number has a line of its own and one item's last line runs straight into the next item's
first; MDAR prints no numbers, and only the bold of a title, which `pdftotext` does not report,
sets it apart from its text. The rows reader (`reporting/rows.py`) reads both from where each
word sits, as poppler's `pdftotext -bbox` gives it: a SAGER number takes the run of lines
centred on it, and an MDAR row runs from its title, which the recipe lists as printed, to the
next. What holds the reading is the item count the recipe states and, for MDAR, one form box
to a row. Nothing compares the text with another reading of the page, and the profile says
that. When the recipes were written, each item of the three profiles was found, in order, in
poppler's `-layout` text of the same pages, cut to the text column.

COREQ's checklist is a third such table, in the PDF EQUATOR links to on Wiley's site: a topic,
its number, a guide question and a box for the page. Each number stands on the first line of
its row, so it is centred on nothing, and the headings stand in the topics' own column, where
a topic longer than its question also ends, so a line of that column alone can be either. The
rows reader's `top-id` rule (Basile, 2026-11-29, "New row rule in pdf-rows") runs a row from
its number to the next number or heading, over the page break COREQ's item 23 crosses, and
tells a heading from the end of a topic by the recipe's `sections`, found in order. Its check
is stronger than its neighbours': each item's topic, number and text must follow one another
in the same pages read in the file's own order (`pdftotext -raw`), in which COREQ's table
stands row by row. That order owes nothing to where the words sit, so a question set against
another's topic is not found in it, nor is a heading the recipe left out, which the reader
takes for the end of a topic and which the file sets after the row and not before its number.
The profile claims the check only where every item passed it. The recipe is named `COREQ`, as
the design names it, so that a project that declared COREQ before it had a recipe finds its
checklist (Basile, 2026-11-29).

SRQR 2014's items are not a table. The paper's own list of them is in the article, which is
not open; its supplement, at the publisher's link the article prints, sets out the twenty-one
items again in Appendix 2 as paragraphs of running text, each opening "Item" and its number,
then its name, a colon and its text, and each followed by an explanation and examples, under
six headings in capitals. The paragraphs reader (`reporting/paragraphs.py`; Basile,
2026-11-28, "New pdf-paragraphs format") reads `pdftotext -layout` line by line, with the
running head and foot the recipe names taken out: a heading is a line equal to one of the
recipe's `sections`, found in its order, and an item runs from its label to the line before
the first that begins with the recipe's `ends_at`, "Explanation:"; what lies between is passed
over. The numbers run from one without a gap, and the count is the recipe's. Each item is
then looked for in the same pages read without `-layout`, and the profile claims that check
only where every item passed it. Both builds of `pdftotext` read the same items: Xpdf's
`-layout` sets no blank line between two lines where poppler's sets one, and blank lines are
not read.

Two smaller decisions fell out of this:

- **`reporting_guideline` is no longer a closed enumeration.** Guidelines are revised,
  extensions appear, and a schema refusing CHEERS or SQUIRE would be wrong about the world
  rather than about the project.
- **"n/a" is rejected as a reason.** A checklist item excluded needs a reason a reviewer
  could read — "no interventions were assigned" — because a reviewer does read this file.

## An answer quotes the sentence that addresses it

`where: Methods` satisfied every item of every checklist, since every paper has a Methods. In
the IICARus randomised trial (Hair, Macleod and Sena, Res Integr Peer Rev 2019;4:12,
doi:10.1186/s41073-019-0069-3), asking authors to complete an ARRIVE checklist changed
nothing: of 1,689 PLOS ONE manuscripts randomised, none of those accepted for publication
(762) met the checklist in full, in either arm. The checklist file is not the reporting; the
sentence is. SciScore finds such sentences with a classifier.
Here a person, or an agent the author checks, names the sentence in `quote:`, and G5 checks
that it is there (`gates/checklist_quotes.py`).

- **Where.** Under each heading `where` names, matched as G5 already matched one (a heading
  in `where` or `where` in a heading, whatever case), that heading's section with its
  subsections, in the main text or the supplement, each read as the build prints it: its
  files joined in `printed_order`, `main.md` first and the rest by name, so that a section
  carries on into the next file (round 1 of #651). Where `where` names a table or a figure
  ("Table 1", "Figure S2", "eTable 1", read whole by G2's pointer pattern), in that display's
  caption too: a legend typed as a paragraph that opens with its pointer, and the caption of
  a table the analysis emits with one, placed once by its binding in a document whose tables
  the build numbers (`display_numbers`), under that number. A `where` that names a display
  with one of these captions is a place, and `checklist-location-unknown` is not said of it;
  a table emitted with no caption, placed twice, or in a document that also places a table
  by hand or sends its tables as files has none, and is still said to be no heading.
- **How.** As a review finding's quote is found in the manuscript (`anchoring.py`), which is
  as G7 finds a passage in a work's source (`words_in`): typography, white space and case
  folded, whole words, pieces in order around `...`, Markdown's marks of emphasis and code
  out of both sides. No second folding was written. Each section is read twice, as written
  and as the build prints it (each value binding its display, an anchor nothing, through
  `figure_alt.printed_alt`), and a quote matches one reading whole: an author copies either
  from the source or from the .docx, and a quote half of each is copied from neither.
  Comments and front matter print nothing and are read as nothing. A quote holds four words
  or more (`QUOTE_WORDS`), or it is no quote.
- **Strictness (Basile, 2026-11-12).** An answered item with no quote, a quote under four
  words (`checklist-quote-missing`), and a quote not under its heading
  (`checklist-quote-not-found`) are notes while drafting, warnings from internal review and
  failures at submission. The not-found message names the headings searched, the quote's
  first words and, where the words stand under another heading, that one, since `where` is
  then wrong. An item excluded with `not_applicable` quotes nothing. `checklist` writes
  `quote: ''` beside each new item's `where` and keeps what is written.
- **LaTeX.** The two documents as they print in Markdown (`printed_document`, the quoting
  view), whose headings G5 already read; their captions are not read for a `where` that
  names a display (Known gaps).
- **One answer is written by a command** (`checklist --item`, `checklist_answer.py`), so that a
  program can take the sentence a person selects. It holds the answer to what G5 holds it to before
  it writes, and refuses what `check` would then say is not so: the file has no use for an answer
  that is known to be wrong. It finds `where` from the words, in the smallest place that has them,
  and refuses rather than chooses where there are two. The file is edited as `respond --point` edits
  a round's: the lines of that answer, and no other. A program gives back the item's `fingerprint`,
  which is of the published item and the answer it had, so that an answer given meanwhile is not
  written over; the paper's text is not in it, since the words are looked for in the text as it is
  when they are written.
- **What a program shows is what G5 found** (`checklist --json`, `checklist_told.py`): one function
  judges an item (`gates.reporting.read_checklist`), and both the gate and the data read it.

**What the Data availability statement says is the journal's rule, not the tool's.** G4 found
the statement's heading and read nothing under it. Publishers differ on what it must hold:
Springer Nature asks that data which cannot be shared openly say why, PLOS accepts "on
request" only for data that cannot be public and holds a paper until its identifiers come
(both pages read 2026-10-15), and this toolkit's own example names no identifier at all. A
universal rule would be wrong for most of them. So a profile records its journal's policy in
`data_availability`, with the page and the day it was read: the phrasings the journal does
not accept, each with what makes it acceptable (`unless`, a reason or a route), whether a
persistent identifier is required, and the journal's own forms for an article with no data.
G4 reads the statement against them and fails what the journal does not accept, from
internal review. Two warnings follow wherever a profile records a policy: storage that is
neither persistent nor archived, a shared drive or a repository on a code host linked bare
(a release, a tag or a commit is a fixed version), and a dataset DOI that the reference list
does not cite, since data a paper rests on are cited like any other source.
