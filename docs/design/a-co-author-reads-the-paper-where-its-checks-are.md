# A co-author reads the paper where its checks are

A co-author was sent up to three files: the paper in Word (`build/manuscript.docx`), their
checker page (`checks/check-<name>.html`) and, where the author built one, the annotated copy
(`build/manuscript.annotated.docx`), whose numbers are coloured by what backs them. The checker
page showed each sentence it asked about on its own, with its section and its line, and the
co-author went back to Word to read the paragraph around it. Feedback Basile received on
2026-12-17 asked for the two in one file, and for a way to see what checks each part of the
text. A co-author reads a paper from the top; the questions belong where they read.

**Chosen: the paper inside the checker page** (Basile, 2026-12-17, the first of three
options). The page gains a view of the whole paper, which it opens on; the items one at a
time stay as the second view. Word stays where a co-author edits. `import` is what refuses a
hand-typed number or citation coming back, and a page that let a co-author rewrite the text
would be a way round it.

**Rejected: the checks in the Word document**, each item a comment on its sentence. A comment
holds no picture of a cited work's page with the passage outlined, nor a step of the code. An
answer would come back as a reply in free text, for a person to read and file, where the page
records one of the group's answers under the digest of what the co-author saw. And Word's
comments are already where a co-author's own remarks come from (`review/comments/`).

**Rejected: two files, linked.** The page could link each sentence to an HTML copy of the
paper beside it. That is cheaper, and it keeps the going back and forth the feedback was about.

## What the view shows

The paper as the build makes it: the Markdown pandoc is handed, every binding put in, the
tables and figures placed, the supplement after it under its own title. It is rendered once a
build, and every co-author's page carries the same rendering. Citations are printed as an
offline build prints them: by citeproc, from `literature/references.bib`, in the style
`build/manuscript.docx` was built in where it was built offline (pandoc's own where it was
given none), as the record that build writes for `import` says, so that `build`, `set stage`
and `checker build` draw the pages alike; for a copy built live or none at all, in the
journal's where `manuscript-guard style` keeps it, else in pandoc's own.
That holds also where the Word copy was built live, with Zotero's
fields; a work `references.bib` does not hold is printed as pandoc prints a key it cannot
find, and `build` says so. The figures are carried in the file,
as the page's other pictures are, so that it still opens offline with nothing beside it.

**Each number is marked by what backs it**, in the four tiers of the annotated copy: traced to
a result or a stored source, resting on a person's signed word, exempt by a rule (nobody
checked it), and a defect: bound to no source, or to words nothing checked, or to an attestation
nobody signed. The marks are the annotated copy's own (`annotate.py`), made
during the same substitution, so the page and the annotated copy cannot classify a number
differently. Selecting one shows its binding or the rule that classed it, what backs it and,
where it is exempt, that no one checked it. A number the annotated copy cannot mark in the
text, in code or an equation, is listed after the paper with the reason, as its appendix lists
it.

**Each item stands at its sentence.** A sentence the page asks about is marked where it is in
the paragraph; selecting it opens the item, with the same evidence and the same answers, beside
the text. Where the item stands is how to find it, not what it asks: it is left out of the
item's digest, as its line is ("The check a gate cannot make, and who can make it"), so an
answer keeps its meaning when the text above it moves. An item whose sentence cannot be marked,
because pandoc would read its paragraph differently with the mark, is listed with the reason,
and is still in the second view.

**Then what the rest rests on**: a sentence citing a work, with or without the passage the
project recorded as supporting it; a Methods paragraph, with the steps of the code it points at
and, where `code_links` is on, the script at its commit; a quotation, held to its stored source;
a figure, with its review record; and a sentence of the Results or Discussion that rests on
neither a result nor a citation, as `explain` lists them. That last mark says what nothing
checks, as the exempt tier does for a number.

These marks stand in the margin (Basile, 2026-12-18): a label beside each paragraph says what
its passages rest on, "cites 2, 1 passage", and selecting it outlines them and shows each one's
record beside the text. The text itself keeps only the numbers' colours and the questions'
underlines, which a co-author acts on; on a narrow screen the label stands at the paragraph's
start. A passage is marked once, by one span, for the questions asked about it and what it
rests on alike.

Beside a cited sentence's passage and a quotation is G7's word on it, found in the work's stored
copy or not, or not looked for and why; beside a passage, a person's judgement of it where one is
recorded (Basile, 2026-12-18). The judgement is left out on a page that asks its co-author about
that sentence: the question's evidence leaves it out so as not to give the answer before they
read, and the margin would give it all the same. G7's word is the stored copies' on the computer
that made the page, which a page made elsewhere may not share; such a page is written again, as
a change of the paper.

Beside a Methods paragraph, each step its text points at: where its code is, G9's word on the
text and the step, and, where `code_links` is on, the script at the commit the run recorded;
the code itself stays in the Methods question, so a page does not grow by every step's code
(Basile, 2026-12-18). Beside a figure, its review: the verdict, who and when, whether the
figure changed since or was never reviewed, and each check with what was seen (Basile,
2026-12-18). A code step read from a commit and not run is named by its commit and not
linked.

Beside a paragraph of the Results or the Discussion, the supplement's with the paper's, the
sentences in it that claim and rest on neither a result nor a citation, as G8 counts them, are
counted as "claims unchecked" in the amber of a number nobody checked, not in the red the
margin keeps for what is wrong or not found: G8 counts them as a note (Basile, 2026-12-18).
Selecting it says why nothing checks each: which of the two parts it is in and its claim
words, each word of the claim ladder with what it names and each word of the lists of
negations, hedges and limits by its list. It never says what the sentence claims: the lists
say nothing of what a word bears on ("no fewer than" negates nothing), and a sentence may deny
or question its claim in words no list holds ("failed to reduce", "it remains unclear
whether"). So a co-author knows the judgement is theirs
(Basile, 2026-12-18). No reader's verdict stands beside it: a review panel's interpretation
reading is not recorded sentence by sentence.

**What it does not show.** Not the gates: the AI-writing lint and the spelling check read every
sentence, and "read by G6 and G14" beside each line would tell a reader nothing. What a
co-author needs is what a part of the text rests on and whether someone has confirmed it. Nor
the open findings of `check` (Basile, 2026-12-17): they are the author's to fix, and a
co-author reading a draft would be reading the author's to-do list. A defect is still marked,
as the annotated copy marks it.

## The page follows the paper

Until now a page was written again only where what it asks, or shows beside its items, had
changed, or a release had changed the page around them. With the paper in it, a page whose
items are the same and whose paper is not is written again too (Basile, 2026-12-17): the page
and the Word copy a co-author holds then show the same text. `build` says of such a page that only the paper changed and nothing new is
asked. The answers given are kept, since the browser keeps them under the items' digests and
the person, and the answers file is matched to items, not to the page's text.

## A note on any paragraph

A co-author may attach a note to any paragraph of the view, not only to an item (Basile,
2026-12-17). `checker import` files it under `review/comments/` as a comment left in Word is
filed, and G11 holds it until the author answers it ("A co-author's comment is filed, and
answered"). A co-author who only reads and remarks then needs nothing but the page. Basile
chose, on 2026-12-18, the recommended answer to each of four questions:

- **Where a note starts.** A quiet "+ Note" in the margin beside each block, reached by the
  keyboard and by touch. Words selected in that block when it is pressed are what the note is
  on, as a Word comment's range is; with none, the whole block. Rejected: a note started from a
  selection alone, which a keyboard or a phone makes hard, and a note on a whole paragraph only.
- **What a note can be on.** Any block the view shows: a paragraph, a heading, a list item, a
  caption, a table, a quotation, a reference. Each is filed with its kind, as Word's comments
  are.
- **Where it is filed.** With the person's Word comments: one record per person and build
  (`review/comments/manuscript-<build>/<person>.yaml`, the supplement's under `supplementary-`),
  each note's key saying it came from the page (`page:` and its identifier), and G11 saying so
  of one unanswered ("made on the checker page"). Rejected: a record of the page's own, which
  would split one person's remarks on one draft in two.
- **What the co-author sees later.** Their own notes only. The browser keeps them, shows them
  at their blocks, and writes them all into every answers file saved. A page rebuilt places a
  note again only on a block that reads as it did, and lists the others with the words they
  were made on. The author's answers are not shown: they are in the record, which the
  co-author does not hold.

**How a note is placed.** The page carries what the paper was built from, the digest the Word
copy carries (`stamp_into`), and the build's record of its paragraphs, each identifier with
digests of its text and of the paragraphs around it, as the Word copy's round trip records
them (`roundtrip.paragraph_record`). In the view each paragraph the build tags carries its
identifier. A note on one names it; the answers file carries the record and the build, and each
note the build it was made on. `checker import` follows each identifier from that record to the
paragraph as it is now, by the rules `import` follows a Word copy's paragraphs by
(`roundtrip.numbering_of_record`): one that reads the same, or one it can follow past a
paragraph added or removed elsewhere. A note it can follow is filed with its file, line and the
paragraph's digest, by which G11 places it; one on a paragraph changed since is filed as not
matched, with the words it was made on. A note made on an earlier page, which the later one could
not place, keeps that page's build and is filed in that build's record, with no paragraph.
A page is written again for what its paper does not show too, such as results written again with
the same values, which the build's digest covers byte for byte. It was not, until an approval of
that build could be given on it ("A co-author approves the paper on their page"). The notes of the
page a co-author has are filed under the build it was written from, which can be an earlier one
than the Word copy's. A note on a block the build does not tag (a heading, a caption, a reference) is filed with its
kind and words, as a Word comment on one is; and as a Word comment, only a note on a paragraph
is placed by an identifier.

**Each note is filed once.** Its identifier is drawn at random in the browser, and `checker
import` looks for it in each of that person's records, whatever build it was filed under and
wherever the record now is: a later answers file that carries it again, from the same page or
from a later one that placed it again as of its own build, files nothing new and says it was
filed already, in the record that holds it. While a record that cannot be read names one of
the file's notes, whatever the record's name, whether that note is in it cannot be told, and no
note of the file is filed until it is put right (the import says which record). A broken
record that names none of them cannot hold one, and the notes are filed (Basile, 2026-12-18),
but for those its own build would put in it, which cannot be written to it, as a Word comment's
cannot. A note
reworded on the page since is said to read differently; the record keeps the words it was
filed with, sealed as a Word comment's are, and a note deleted on the page stays in the record,
as a comment deleted from a later Word copy does. The author answers it there.

**Kept apart from the answers.** The browser keeps the notes under the person and the first
page the project's register records (`checks/bundles.csv`), hashed, and not under the items as
it keeps the answers: a page rebuilt because the items changed keeps them. The register is
committed with the project and never rewritten, so the same paper built again in a moved
folder, or from another computer's copy, keeps them too, and another paper never shares them
(Basile, 2026-12-18, of four keys: the register's first row, a project identifier written to a
file of its own, the paper's title, and the page's place, left as it was). Nothing in the files
tells a copy of the folder from a move, so a new paper started from a copy of another's, its
register with it, shares that paper's notes (Known gaps).

A page also reads the notes kept under each other page the register records: two clones that
each built a page before their registers were merged kept them under their own first, and one
of them is no longer first. And it reads the notes a page of #1176 kept under its file's place,
where the register records a page at that file before it: a page of another project written to
the same file shares that key (Basile, 2026-12-18). Each key is made with the person the page
is for, so no one else's notes are read. It keeps what it finds under its own key, leaves it
where it was, for a page that keeps it there still, and remembers what it took and from which
key. A note taken and then deleted here is not taken again; one deleted on the page of the key
it was taken from is deleted here too, and one the page of another earlier key took and deleted
is not taken from a third (Basile, 2026-12-18, round 1 of #1180). A key taken away whole, as a
page of #1179 moved the notes, deletes nothing. The
answers file is `checking-answers/3`, which adds the notes, the build and the record of the
paragraphs to what `/2` wrote; `/1` and `/2` are still read. It is `/4` since an approval can be
in it ("A co-author approves the paper on their page").

## What the file carries, and what it lets through

**The whole unpublished paper**, beside the cited works' pages it already carried. The page's
notice says both, and the page stays out of git as before. `build` writes no page in CI or for
a LaTeX manuscript, and `checker` refuses a LaTeX manuscript, as now.

**Size.** The paper's text is counted first. Its figures are carried in the order they come
while together they take no more than 8 MB of the page and the page stays under the 24 MB it may
come to; a figure past either, one over the 4 MB a picture may be, or one in a form a browser
does not show without help (PDF, EPS, TIFF), is named with where to see it rather than carried.
The cited works' pages get what remains: they are drawn smaller, or left out and named, as
they are now. Where the paper's text alone would take a page over the limit, the page is
written without the view, and says why: no page that is written today is refused for it.

**Nothing in the text runs.** The view is pandoc's HTML of a document tree the toolkit cleans
first. Raw HTML and TeX are left out; a link is kept only to `https:`, `http:` or `mailto:`, or
to a place in the page; and of an element's attributes only those the view uses are kept. A
`<script>` written into a Markdown file, or an `onclick` in a span's attributes, then does
nothing in a co-author's browser. Every identifier pandoc writes is prefixed, so a heading such
as "Notes" cannot take the identifier of one of the page's own controls.

## What came back is looked at before it is recorded

An answers file is somebody else's text, and comes by e-mail. In a terminal the author who types
`checker import` has chosen to take it. In an app it is a file dropped on a window, and the person
has to be shown whose it is and what it says before they answer.

**A look and an import are one reading.** `checking/incoming.py` plans every file of an import
before the first is written, and `checker import` writes what was planned. `--dry-run` prints that
plan and stops. A look that read the files by itself would be a second reading to keep the same as
the first, and the one a person agreed to would not be the one that ran. The files are planned one
after another, each on what those before it would record, so an answer in two files of one person is
recorded with the first and is there already for the second, as when they are imported in turn. A
property holds the two to each other over generated files (`returned_files`).

**A yes is to what was shown.** The look gives a fingerprint of all it said: the files' digests, whose
they are, what becomes of each answer, which earlier answer of theirs it takes the place of, where
each note goes. `--agreed` with it records exactly that. Where a file was saved again, or the paper
edited or another file imported in between so that the import would do anything else, nothing is
recorded, and `--json` says what it would do now. A change that alters nothing of what was shown does
not stop it. The answer replaced is said because the last file imported counts, whichever was
written first: a yes to an older file, given before a newer one came in, would have undone the newer
answer unseen. Without `--agreed`, `checker import` records as it always did. Rejected: a file of what was agreed to, kept in the project between the two commands,
which would be one more thing to clean up and to trust.

**What a file says is printed on one line.** Its name, its titles and its notes are shown with their
line breaks as spaces and their control characters as `?`, as everywhere (`text/shown.py`). A
break in a name would otherwise begin a line that reads as the command's own, such as one that says
the file comes from a page made here. The object has them as they were written.

**How far the name can be trusted is said, not judged.** A file saved from a page made here holds that
page's token, and its name is the page's. One that names no page is recorded, as before, under the
name it gives, and `page` is then null. Neither shows that the person wrote the answers: the page can
be forwarded.

**An agent is still asked first.** The hook asks before any `checker import` an agent runs, a look
included: telling the two apart in a command line is one more thing to get wrong, for one question
saved.

## In what order

Four pull requests, each usable alone: the paper in the page with its numbers marked; the items
at their sentences; the other marks; the notes on any paragraph. The third is three (Basile,
2026-12-18): the literature, a cited sentence with its passages and quotations; the Methods and
the figures; and the sentences nothing checks. The first three change what a
co-author sees and nothing they send back. The fourth adds to the answers file, and `checker
import` reads it (the four choices of 2026-12-18 are above).
