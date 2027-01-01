# Working with co-authors

A co-author's part has two halves. They read and edit the manuscript in Word, and their
edits and comments come back into the source. And they answer, from a page of their own,
the question no gate can ask: whether a sentence says what its source says. This page has
both. The commands are listed in [Commands](commands.md#co-authors--review).

## Edits and comments in Word

The .docx is built from the Markdown source, so a co-author edits a copy. Commit the
manuscript as sent, build it (offline, with `--csl`, or live with Zotero fields), and send
`build/manuscript.docx`, and `build/supplementary.docx` if the supplement needs reading too.

```bash
manuscript-guard import edited.docx           # what would change, and the words each edit changed
manuscript-guard import edited.docx --apply   # merge the edits that are safe
```

`import` carries prose back and refuses what was generated: a paragraph where a number or a
citation changed is refused, since a binding replaced by the number it shows would pass
every check until the analysis changed, and the co-author's point is made at its source, in
the analysis or the ledger. A citation a co-author inserted with their own reference manager
is named, with its key where `references.bib` holds it, and not merged as text. A paragraph
moved in Word is moved in the source. Words that came back in italics, bold, a subscript or the
like, or without it, are listed as the source would write them (`*E. coli*`), for you to set there:
`import` takes words from Word and not how they are set. A LaTeX manuscript has no round trip yet:
`import` refuses it.

To have written exactly what you saw, take the `fingerprint` that `import --json` prints and give
it to `--apply` as `--agreed`. Where the document, the text or a record changed since so that it
would do anything else, nothing is written.

Where you save a file of the text while `--apply` runs, nothing is written and none of the
document's comments is filed: the command names the file and ends with 2. Run it again, with
`--force` since the text is no longer the one the document was built from. `bind --apply` and
`setup apply` stop in the same way, `setup` with 1, and are run again as they were.

### A file edited in `build/`

Send a copy, and save what comes back outside `build/`: the next build writes its own files
there. An edit made in one of them is not lost. Before it writes over a Word file that
changed since it was built, or takes one away, `build` copies it to a name no file has, and
goes on:

```
kept build/manuscript.edited-2026-12-25.docx: build/manuscript.docx had changed since it was
built (an edit, a comment, or a refresh of its citations by Zotero); `manuscript-guard import
build/manuscript.edited-2026-12-25.docx` shows its edits, and `--apply` brings them into the
sources
```

A refresh of the citations counts as a change: the file's bytes are what `build` compares.
Where it has no record of the file, as of one an older version built, it keeps a copy too and
says that it cannot tell; a paper or a supplement it can see no program has saved since is not
copied. `submit` and the preprint `deposit` do the same, and so do the supplement, a box's
file, the annotated copy, the marked-up copies and a file named with `-o`. `import` reads the
paper's copy and the supplement's, with `--force` where the sources have changed since, and the
others are kept for you to read: the build says which. No build writes
over a kept copy, `check` says nothing of one, and deleting it is yours to do. `review
--suggestions` and `references --comments` keep a copy of the document they write in the same
way: what was accepted, refused and answered in it is not lost when the command is run again.

Each Word comment is filed as a finding to answer, in `review/comments/`, and G11 holds it
until it has an answer ([comments a co-author left in Word](review-panel.md#comments-a-co-author-left-in-word)).

A review panel's findings can be answered in Word too. `review --suggestions --round <n>`
writes the edits a round's readings suggest into `build/suggestions/round-<n>.docx`, each as
a tracked change under its reader's name with its finding as a comment. The author accepts or
refuses each change in Word, and `import` of that document merges the accepted words and
writes each answer into the finding's record. The accepting and refusing are the author's.

`approve --as <author>` records an author's approval of the manuscript as it stands, title
page included; `submit` says who has not approved, or who approved a manuscript that has
changed since. It is the author's own act, and the plugin's hook puts it to you before an
agent runs it. A co-author with nothing installed approves [on their checker
page](#a-co-author-approves-on-their-page).

A revision round opened with `respond --open` keeps the document the journal received, and
the text of the paper as it was sent, which each revision the letter claims is checked
against. Open it before you revise. Where revising has begun, `respond --open --sent <file>`
opens it from the file the journal received, a Word document or the `.tex` that starts the
paper, given once more for a supplement sent as a file of its own. What a file prints does not
always say whether a sentence is new, as where only its citation's number differs: then an
author reads the two and signs that it is (`manuscript-guard sign`). Where the project as it
was then is still at hand, or a round opened by an older version kept no copy,
`respond --sent <folder>` takes the version sent from a folder that
holds the project as it was then, such as a checkout of that commit: with `--open` for a new
round, alone for one already open. The folder needs its `results/` and `literature/` as they
were too, which a checkout has only if they were committed: where a number the text prints is
not there, the command names it and writes nothing. `build --marked-up`
writes the revision, and its supplement, with every change since that document shown as
Word tracked changes, or highlighted with `--highlight`. `submit` packs it beside the
revision.

How far this has been run: on the one real manuscript so far, two rounds of edits made in
Word 16 as a co-author would make them were imported, by script rather than by a co-author.
The word-roundtrip skill has every case `import` refuses, and why.

## Each author's declarations

`authors.yaml` is the record of what each author declares: their grants under `funding`,
(`["None"]` where there were none), their interests under `competing_interests` ("None
declared." where there are none; an empty field is not a declaration of none), their CRediT
roles under `credit`, and, under `roles: ethics_lead:`, the ethics approval's reference as
`approval`. Ask each co-author for their own entries rather than copying the last paper's.

While one of these is empty or a placeholder, `check` asks for it in the question's exact
words (`author-question-open`: a note before drafting, a warning while the paper is drafted, a
failure from internal review), and `manuscript-guard next` puts the open questions before
everything else, for an agent to ask you rather than fill in.

G4 holds the manuscript's statements to the record. The funding statement gives each grant's
identifier, or the funder's name where the entry has no number; the competing interests
statement names each author who declares an interest, and says "None declared" only where
every record does; the approval's reference is in the Ethics statement, the Declarations or
the Methods; and an author contributions statement, where the paper has one, names each
author and each role recorded. Each is a warning while the paper is written and a failure at
submission, and the hint says whether to change the text or the record. Which author holds
which role is not checked ([Known gaps](design/known-gaps.md)).

## What no gate can check: the checker

Every gate asks whether a number is the number the analysis produced, or whether a quote is
really in the stored source. None can ask what a reader of that source asks: **does the
sentence say what the document says.** A value can be right, its quote can be right, and
the sentence around it can still name the wrong denominator, subgroup or year with every
check passing. On the first manuscript written with this toolkit, that is what happened, and
a co-author reading one item against one quote is what found it.

```bash
manuscript-guard checker build --all                    # one file per author, to send each
manuscript-guard checker import --answers a.json b.json # what they said, into checks/decisions.csv
manuscript-guard checker status                         # outstanding, stale, and who disagrees
manuscript-guard checker recap                          # who checked what, into checks/recap.md
```

You need not run it: `manuscript-guard build` writes the pages with the paper from the
internal-review stage on (or at any stage once the project has a `checks/` folder), and
`manuscript-guard set stage internal-review` writes them at once. A page is written again only
where it would ask, or show, something else than the one that is there, and the answers already
filed are kept. An unchecked build writes none, nor does one whose document is not to be sent,
one in CI or one of a LaTeX manuscript. Each page holds a token of its own: in a repository
others read, put `checks/check-*.html` in `.gitignore`.

`checker build` writes **one file**. It carries every item, the sentences each value appears in, and the
evidence rendered into the file itself: images as data URIs, tables and excerpts as data. It
opens by double-clicking, in any current browser, offline — nothing installed, no account, no
network,
and nothing sent anywhere by the page. The person presses a button and sends back the answers
file.

### The paper in the page

The page opens on the paper itself, as the build makes it, with its supplement after it under
its own title: every binding put in, the tables and figures placed, and the citations printed
by citeproc from `literature/references.bib`, in the style `build/manuscript.docx` was built
in where it was built offline (pandoc's own where it was given none), and otherwise, for a copy
built live or none at all, in the journal's where `manuscript-guard style` keeps it, else in
pandoc's own. Each number is marked in the annotated copy's four colours: traced to a result or
a stored source, resting on a person's signed word, exempt by a rule (nobody checked it), or a defect. Selecting one
says what backs it. A number no mark can go around, in code or an equation, is listed after the
paper with the reason. "Check item by item" shows the questions one at a time, as before; no
key records an answer while the paper is read. `check`'s findings are not shown: they are the
author's to fix.

Each sentence the page asks about is underlined where it stands: a value quoted from the
literature, a sentence that cites, and a Methods text, which holds the sentences in it. Selecting
one, or pressing Enter on it, opens its question beside the text, with the same evidence and the
same buttons as the second view, and the answer given there is the one the second view shows.
Where several questions ask about one passage, as a cited sentence inside a Methods paragraph
does, the passage's own comes first and the others are listed above it. The underline turns
solid once every question there is answered. A sentence is marked only where pandoc reads its
paragraph the same with the mark as without, and is found by the words its question holds, so a
question whose sentence has changed since the page was written, or whose paragraph a mark would
change, is listed after the paper with the reason, and is still in the second view. The
references and the authors ask about no sentence, and are answered there.

Beside each paragraph that cites a work, a label in the margin says what it rests on: how many
works it cites, how many passages the project recorded as supporting it, its quotations, and in
red how many of those G7 did not find in the work's stored copy. Selecting the label outlines
those sentences and shows, for each, the works it cites, each with the passage recorded for it
and its locator, or none, and each quotation it holds. Beside a passage and a quotation is G7's
word on it: found in the stored copy, not found, or not looked for, and why. Beside a passage
is also a person's judgement of it, where one is recorded, except on a page that asks its
co-author about that sentence, or about another the same passage is recorded for, so as not to
give them the answer before they read. G7's word is
that of the stored copies on the computer that made the page.

Beside each Methods paragraph, the label gives how many steps of the code its text points at,
or that it points at none; in red how many changed since and how many are not found; and how
many were never read, and how many scripts the run recorded no digest of, so that whether
they are the code that ran cannot be told. Its record lists each step: where its code is, and
G9's word on the text and the step, read against the code and as it was, changed since, not
yet read, or a step no run recorded; whether its script changed since the run; and, where
`code_links` is on, a link to the script at the commit the run recorded. Where `methods.lock`
cannot be read, the label says so in red and no step's word is given. The code itself is shown
in the Methods question, not here. Beside each figure G10 asks a review of, the label gives the
review's verdict, the checks that did not pass and the findings the reviewer recorded, or that
the figure changed since, was never reviewed, or has a review without every check one needs or
that cannot be read; its record holds who reviewed it and when, each check with what they saw,
and each finding. Beside a paragraph of the Results or the Discussion, the label counts in amber
the sentences that claim something and rest on neither a result nor a citation, the ones `check`
counts as a note and `explain` lists: nothing checks them. Selecting it says, for each, which of
the two parts it is in and its claim words: each word of the claim ladder with what it names
("increases", an effect), and each word of the lists of negations, hedges and limits ("not",
"may") as one. It does not say what the sentence claims, since a word may bear on another
clause and a sentence may deny its claim in words no list holds ("failed to reduce"): what
it claims, and whether that follows from the results the paper reports, is your own
judgement. On a
narrow screen the label stands at the start of its paragraph. A sentence whose mark would change how pandoc reads its
paragraph has none, and nothing is said of what it rests on.

The paper is made once a build, for every page, and follows the text: a page whose questions
are the same and whose paper is not is written again, and `build` says that nothing new is
asked. The answers already given are kept, in the browser and in the record, since both are
kept under the items, not the text. Making it takes pandoc; without pandoc, or where the
manuscript does not assemble, the pages are written without it, and `build` says why.

Nothing in the paper runs in the page. It is pandoc's HTML of a document tree the toolkit
cleans first: raw HTML and TeX are left out, a link is kept only to `https:`, `http:` or
`mailto:`, or to a place in the page, and no attribute the author wrote is kept. A figure is
carried in the file where it is a picture a browser shows (PNG, JPEG, GIF, WebP or SVG) under
4 MB, while the figures together come to no more than 8 MB; any other is named in its place,
and `build` says why. The paper is counted after the items and their evidence, and before the
cited works' pages, which are drawn in what is left; where the page could not hold it, the page
is written without it. So the file holds the whole unpublished paper: the page says so, and
asks that it be neither posted nor forwarded.

### A co-author approves on their page

Under the paper, an author's page shows what the journal is given in the authors' names: the title
page, who did what, and the declarations. Then it says how many of its questions have no answer
yet and how many they answered by saying that something needs changing, and offers one button: "I
have read this version, and it may be sent". They can approve with questions open; what is open
stays open, and `submit` goes on saying it. The approval goes in the answers file they send back.
They can take it back on the page, and no file they save after that holds it. Where they had saved
one that does, the name of the next ends in `-no-approval.json`. If they have sent you the one
that does, they write to you: delete their file under `approvals/`, and that answers file, which
would bring the approval back if you imported it again.

`checker import` records it in `approvals/`, as `approve` would, with the page it came by. If the
paper or the title page has changed since that page was made, it is recorded as an approval of the
version they read, and the import and `submit` both say that they have yet to approve the paper as
it is. An approval of an earlier version never takes the place of a later one of theirs. One in a
file that comes from no page made here is not recorded, since the name in it is only what the file
says: send them a page made here, or run `approve --as` once they have told you.

Only the page of an author in `authors.yaml` that carries the paper asks for it. Such a page is
written again whenever the paper, its results or the title page change, results written again
with the same values included, because an approval is of exactly those files.

A co-author can write a note on any paragraph, heading, list item, caption, table, quotation
or reference: "+ Note" stands in the margin beside each, shown where it is pointed at or
reached by the keyboard. Words selected in the block first are what the note is on; with none,
it is on the whole block. The browser keeps the notes, shows each at its block ("1 note"), and
puts them all in every answers file saved. A page written again keeps them, wherever the paper
is built, places each again
only where its text reads as it did, and lists the others after the paper with the words they
were made on; they are still sent.

**To see what a file says before it is recorded**, add `--dry-run` to `checker import`. It prints
whose the file is, whether it comes from a page made here or only says so, each answer that says
something is wrong, each that would take the place of an answer they gave before, what would
become of their approval, and what would be recorded and filed; and it writes nothing. The line
it ends on gives a fingerprint: with `--agreed` and it, the import records exactly what you saw,
or nothing where the file, the paper or the record changed in between so that it would do
anything else.

`checker import` files each note with that person's comments from Word on the same build
(`review/comments/manuscript-<build>/<person>.yaml`), as a comment from Word is filed, and says
how many it filed. A note on a paragraph the build tagged is placed by its file and line where
the paragraph can be followed to what it reads now, and filed as not matched where it has
changed since. G11 reports each until it is answered in the record, as from the checker page.
A note is filed once: an answers file that carries it again, from that page or a later one,
files nothing new, and says so where it has been reworded since; the record keeps what was filed, and a note deleted on the
page after it was filed stays there to be answered. While a record that cannot be read names
one of the notes, none of them is filed, and the import names the record to put right.

Start a new paper from the template, or delete its `checks/bundles.csv`, rather than copy
another paper's folder as it is: the register is what the notes are kept under, and a copy's
pages would show and send the other paper's.

What is asked is found from the project's own files: the values quoted from the literature with
the passage each came from, the sentences that cite something, with the passage of the cited
work recorded as supporting each where there is one, each Methods text beside the code of the
steps it points at (and each Methods paragraph pointing at none, as "no code is linked to this
text"), the references, and the authors. A Methods item is answered "Text matches the code",
"Text needs changing", "Code needs changing" or "Not sure".
A number transcribed from a table in a source document is not among them and cannot be — only
the project knows which row it came from — so a project that traces its own numbers adds them in
`checks/items.json`.

Where a cited work's PDF is stored, each value quoted from it and each sentence citing it shows
the page the recorded passage is on, as a picture with the passage outlined; where no passage is
recorded, or its words are not in the text the PDF gives (a scan's, a table's), the first page,
saying why. Poppler draws them ([installation](install.md)); without it the PDF itself is in the
file, opened at that page, and the item says why. A file is kept under 24 MB: the pages are drawn
smaller where they would pass it, those that still do not fit are left out and say so, and
`build` lists those works. The file holds only the works its own items cite, but it holds copies
of them, paywalled papers among them: it is for the co-authors only, as `build` and the page both
say, and it is kept out of git (a new project's `.gitignore` leaves `checks/check-*.html` out;
where a repository would take one in, `build` says so). What a page shows of a work is not in the
item's digest, so an answer stands whatever drew it.

Where the computer building the page holds no full copy of a work (nothing at all,
only its abstract, or a copy kept out of git on another computer), each sentence citing it and
each value quoted from it says so on its own item, and says whether any of the work's words are
shown: a co-author shown none of them has to find the work to answer. A copy counts where it is
under `literature/sources/` by the work's citation key, where a ledger entry citing the work
names it as its `source_file`, or where `literature/sources.yaml` records it as the work's. In
each of these places it counts in any kind `check` holds a quote to (text, Markdown, XML, JSON,
a file with no suffix, HTML, a PDF), and never as a table or a citation file (`.csv`, `.bib`,
`.nbib`, `.ris`) or a Word document. A `.json` file counts, a CSL-JSON record among them, since
`check` reads it and holds a quote to it. A file every ledger entry naming it reads at
`depth: abstract-only` is the work's abstract, whatever its name and whatever it now holds:
the depth is the ledger's.
`build` lists the works with none by group and citation key, each with its DOI link (as `next`
does, from internal review on, right before the step that writes the pages), with how many items
cite each and the name to save its PDF under (the key, each character other than an ASCII letter, a digit,
`_`, `.` or `-` written `_`, then `.pdf`: `müller2020` is saved as `m_ller2020.pdf`), so that
the author can store them first (`manuscript-guard sync-sources`, or the PDF saved under that
name) and build again. A paywalled one is saved through the author's own browser, with the
Zotero Connector, and `sync-sources` copies it from Zotero. What the page says of a missing copy is not in the item's digest, so
storing the copy afterwards asks nobody again.

No page is written while a cited work the pages ask about has neither a copy nor an exception
in `literature/exceptions.yaml` that a person signed (Basile, 2026-12-11): `build` lists those
works with their DOI links instead, and `check` reports them, a warning at internal review and
a failure at submission. An exception says why the document cannot be had, what stands in for
it (its stored abstract, a secondary work whose copy is stored, the author's own excerpt, or
nothing) and who says so; the page shows it in full beside the work, with the stand-in and
what `sync-sources` tried. [Every cited work is gathered, or its absence is
signed](design/every-cited-work-is-gathered-or-its-absence-signed.md) has the rules.

A group the project fills, it fills alone: one contributed item in a group means none of the
toolkit's are added to it, since the two are keyed differently and a co-author would otherwise
read the same value twice.

Every answer carries the digest of the item as its maker saw it. If the sentence or the value
moved after they looked, the answer does **not** count as agreement: their yes was about text
nobody has now, and the item is outstanding again. Each page carries the name it was built for
and a token whose digest `checks/bundles.csv` keeps, so a file that names a page and does not
match it is refused; one from no page this project built is recorded as claimed. `checks/decisions.csv` is append-only, because
"was this checked, by whom, and when" is a question asked months later, by whoever is answering a
reviewer.

`recap` writes `checks/recap.md`: each change a co-author asked for, in the manuscript with its
sentence or in the code with its steps, what is still open, the notes on versions of an item
that are gone, and a table of who verified each item. It is tamper-evident by a hash chain,
unsigned: its last section carries the head of a chain over `checks/decisions.csv`, and
`checker recap --check` makes it again and names the first line that differs, so a hand edit
of any line but the one naming the earlier recap (taken as the file gives it, and said to be
unverified), or a row of the record edited, deleted or moved, shows against a copy kept
elsewhere. Someone who can write the record and every copy can still rewrite both. `submit`
packs the tables as `coauthor-verification.md` and warns of each `wrong` or `code` still
open, until any later answer by the person who gave it, or an edit to the item, closes it;
it does not refuse.

What this gives you is a record of who looked, at what exactly, when, and what they said. It is
not a proof that they read it correctly, and nothing here checks their reading.

[Back to the README](../README.md)
