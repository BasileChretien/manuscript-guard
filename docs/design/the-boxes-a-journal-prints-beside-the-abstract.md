# The boxes a journal prints beside the abstract

Journals print short texts beside the abstract: Elsevier's highlights, JAMA's key points, the
Lancet's research in context, a plain-language summary. Each comes with rules a desk editor
holds a submission to (three to five items, 85 characters each, the headings Question,
Findings and Meaning) and nothing held them. The profile now records each box the page asks
for under `boxes:`, as data like the rest: its id, the heading it goes under (a regular
expression, searched in the title as printed), the LaTeX environment that writes it, whether
it is required, its item and word limits, the headings it carries, and whether the journal
takes it as a file of its own. Each box is one rule of the page, quoted under `boxes.<id>`.
Each number of a box above 1, and each of a graphical abstract's lines, is held to its quote as
a limit's is (`journal-limit-not-in-quote`, naming the box's field): an `item_max_chars` typed
58 for the page's 85 otherwise passed, since the quote was on the page. A graphical abstract's
number that is not whole (`max_file_mb: 2.5`) is held to its digits, "2.5", "2.50" or "2,5",
whatever its size, since a page cannot write it as "a" or "no", though not to a comma before
three digits ("2,500"), which separates thousands; its `aspect_ratio` to both its parts in
their order, with a colon, a multiplication sign, an x, a slash or "by" between them, and not
inside a longer ratio or a date, so that "5:2" and "1:16:9" do not state 16:9 (rounds 1 and 2
of #464). A block's own `retrieved_on` is held to its age as the instructions' is
(`journal-profile-stale`, naming the block and, where it gives no address, its page). A
reread refuses only a block that may name a page of its own and that the schema refuses
(`boxes: 3`); the rest of a profile the schema refuses is read again as before (round 2 of
#464: round 1 refused the whole profile). Two blocks that
name one page with two digests have the one that is not the page's said. A `quotes` key for a
block the profile does not have is held to the instructions page, as before blocks named
pages of their own.

A box, the graphical abstract and the sharing policy may each name a page of their own
(`page_file`, with its `page_sha256`), where the journal gives them apart from its
instructions: an artwork guide, a self-archiving policy. Their quotes are then held to that
page and no other, and `journal --reread <file> --page <page_file>` reads that page again on
its own. Kept in the instructions page's file, a policy's text read as removed each time the
instructions page was read again (Basile, 2026-10-28).

G4 reads the boxes of the main text (`text/boxes.py`) and holds each to its rules
(`gates/journal_boxes.py`): `box-missing`, `box-items`, `box-item-long`, `box-over-limit` and
`box-headings-missing`. In Markdown a box is the section under its heading; in LaTeX its
environment, or a section under its heading, a chapter's or a part's among them, which runs
to the next heading of its level or above or to an abstract, whatever the box's level (round 1
of #464: a LaTeX abstract after a box was read as its last items). An item is a line of the
box's list, run on over the lines after it, or, where the box has no list, a paragraph: what
prints as one. A list nested in an item is that item's text: in Markdown an item whose mark
is indented as far as the open item's text, as CommonMark and pandoc place it, whatever the
list's own indentation; in LaTeX an `\item` inside a list environment nested in the box's
list (round 1 of #464: "- A" over "  - a1" counted two items). After a blank line a line is
the open item's only where it is indented to the item's text, else a paragraph after the
list, and a thematic break (`- - -`, `***`) is no item. In LaTeX an itemize's or an
enumerate's label (`\item[--]`) is the item's mark and not its text, a description's term
is, and a list's options (`\begin{itemize}[noitemsep]`) print nothing, read so in the box's
reader and not in the mask the other gates share (round 2 of #464). A heading the box must carry
is found as words of its own: "meaningful" does not carry "Meaning". It is
measured as printed, a binding as its value's display, a comment and a listing passed over,
Markdown's marks and LaTeX's commands off. Each finding warns until submission and fails there
where the box is required, as the author decided (2026-10-28): a box is written last, and a
draft without one is the ordinary state. A box written only in the supplement is not the box,
and `box-missing` says where it is. A heading that is no regular expression fails from
internal review (`box-heading-invalid`), as the profile's other errors do.

A box the journal takes as a file of its own (`file: separate`) is built as one
(`build/apart.py`; the author's answers, 2026-12-10). The cut is made inside `build_document`,
in every build: the manuscript a co-author reads is the one that is sent, and `import`, whose
reference is the same build, leaves the box alone in the source. The section goes from the
text as built and from the text as written alike, so the build's reading of pandoc compares
the same sections. The box's file is made with the manuscript's reference document, carries
the build's stamp, and is held to the blind and hidden-text checks; the submission pack takes
it from beside the document. A box that places a display or cites a work is refused, since
its numbers and its reference list would be the manuscript's. The build asks of the box's file
what it asks of the manuscript, whether pandoc reads it as the gates do, before it writes either
(`apart.misread`): the box is out of the text pandoc is asked about, and `highlights.docx` was
written without the words between two signs. A macro defined outside the box is not applied in its
file, so a box that uses one is refused, though `check`, which reads the manuscript whole, passes.

A LaTeX manuscript's box, and a Markdown manuscript's built with `--latex`, are set apart
too (`build/apart_latex.py`; Basile, 2026-12-14). The box goes whole, its environment from
`\begin` to past `\end` or its heading's command and all under it, as `check` reads it. It
is cut from the build's copy in `build/latex/`, its lines left blank so that LaTeX names an
error at the manuscript's line, and from the submission folder's `manuscript.tex`; the
author's files keep it. Its own document is the manuscript's preamble and the box, inside
the environments it is written in, since a class may print it only there (Elsevier's
`elsarticle` keeps its `highlights` for the end of the `frontmatter`, and a document of the
environment alone has no page). It is compiled beside the manuscript, given as
`build/<id>.pdf` and packed with its source, `<id>.tex`. Such a box also may not hold a
cross-reference or a reference list, whose numbers and entries are the manuscript's, a
command that acts on the whole manuscript (`\maketitle`, `\twocolumn`, `\linenumbers`,
`\mainmatter`, `\printindex`), which the manuscript would lose, an environment it opens or
closes alone, or another box set apart, which would print in its file and in none of its
own. A box in a file input ends where TeX stops reading the file, at the end of the line of
an `\endinput`, which the file keeps and the box's document leaves out. An `\endinput` that
ends a package `filecontents` writes, or that stands under a condition, stops nothing: the
reader works out no condition, and a file guarded against a second input is read whole, as
TeX reads it the first time. arXiv compiles one document a submission, so the
archive `deposit` makes for it leaves the box out and says so.

The profile also records two blocks no gate reads yet, so that the profile is filled once from
the page: `graphical_abstract` (required or asked for, its size, aspect, formats and limits,
each line a rule quoted under `graphical_abstract.<name>`) and `sharing` (for each version of
the paper, where it may be shared, after how long, under which licence and with which
statement, quoted under `sharing.<version>`). A required graphical abstract is only noted
(`graphical-abstract-missing`) while `communication/graphical-abstract/` does not exist: the
`communicate` commands make it there and hold it to these rules. `communicate check` holds
what a text uploads to the `sharing:` block (below); without one, as the author decided
(2026-10-28), a link to the DOI is allowed and an upload refused. The policy is the journal's own page, never Sherpa
Romeo, which needs a key, and nothing in the toolkit is paid or keyed.
