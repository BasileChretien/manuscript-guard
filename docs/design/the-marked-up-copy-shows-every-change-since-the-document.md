# The marked-up copy shows every change since the document sent

At resubmission a journal asks for the revised manuscript twice: clean, and with every change
since the last submission shown, as Word's tracked changes or highlighted. Made by hand, with
Word's Compare on two files the author has to find, it shows whatever those two files
differ by, and nobody checks that they are the two the journal and the revision hold. Basile
asked for it on 2026-10-21 and chose the four terms that day from the recommendations put to
him: the document the round kept as the one sent, an exact comparison of printed text, tracked
changes with highlights on request, and an option of `build` that `submit` uses too.

**What is compared.** The document the journal received against the revision as it is just
built, both as a reader sees them, block by block and word by word (`markedup`). A number the
analysis printed anew is a change like a word typed: the comparison is of what the two
documents print, never of the source, so a re-run shows where it changed the text, a table's
cells or the abstract, with nothing typed. A citation of a live build is a field, compared
by what it cites (`citationfields`) and by the words it shows: a document sent after Zotero
refreshed its fields, against a revision just built whose fields wait for a refresh, shows
every citation changed. Compared by what it cites alone, the copy took the revision's words
for both, read rejected as neither, and the check refused it (round 1 of #396). A citation of
an offline build is its printed words, so a reference added shows in the text and in the list,
and the numbers of a numeric style move as they do.

**The supplement is held to the paper's rules** (Basile, 2026-10-21). It is built as its own
document, and so it is kept by the round as its own document, compared by the same rules and
marked up as its own copy, `build/marked-up/supplementary.docx`: a re-run shows in it as in
the paper. `--since-supplement` names the supplement sent where the round kept none, and
where neither gives one the build says that the supplement is not marked up, and why.
`submit` packs it as `supplementary-marked-up.docx`.

**Which document was sent.** `respond --open` keeps it, beside the rendered text it already
kept, in `revision/round-<n>/submitted/`: the submission pack's document where that was built
from the manuscript as it stands, and otherwise the one in `build/` that was, the paper and
its supplement each. A document built from anything else is not what the journal received
by the round's own measure (open the round before revising), and none is kept: the command
says so, and where to put the file. `build --marked-up --since <file>` names the paper's for
a round that kept none. Not rebuilt from the round's rendered text, which every round has:
built with today's bibliography and figures, a reference corrected or a figure drawn again
since would not show as changed.

**How the two are lined up** (`markedup.align`). Blocks identical in print, their style and
numbering included, are paired first, as many of them as can be in order: a longest common
subsequence, found exactly (`align.common`, Hirschberg's division, after the ends the two
share). `difflib`, tried first, keeps the longest run it meets: on a generated revision in CI
it kept a moved paragraph in place and marked the six blocks it had passed as moved (round 1
of #396). What lies between two such pairs is paired
only where alike: two paragraphs that share more than half their words in order are one
paragraph edited, a table with a table of as many columns, a row with a row that shares a
cell, and in a cell its paragraphs in order whatever they say ("426" edited to "430"). What
is left was deleted or inserted, and a paragraph moved is one of each. Within a paragraph the
atoms are lined up the same way (`markedup.atoms`): a word, with the stops and commas inside
it, so that "3.84" and "41,200" are one; a space; a mark; a tab; a picture; a note's
reference; and, whole, a field, a link or an equation. An equation is compared by its
structure: each element of it, the values of its own properties and its text, its runs' Word
formatting left out, so that `x^2` made `x_2`, or an accent or a root taken off, is a change
(round 1 of #396: compared by its letters, it was none, and the check, which reads no inline
maths, passed the copy). A switch set as OMML reads it left out, off but for a phantom's
`show` and a delimiter's `grow`, is the switch left out; a box's `noBreak` is compared as
written (Known gaps). A short unchanged stretch between two
changes is taken into them, as diff-match-patch's clean-up does, where it holds no word or is
shorter than the change on each side; two numbers apart stay two changes.

**What is written** (`markedup.writer`). The copy is the revision's document with the changes
in it, every one by the author "Revision", which names nobody, dated the day it is made. Text
kept is the revision's runs. Text deleted is the sent document's runs, with their formatting,
in `w:del`, and what it points at is carried into the copy's package under names of its own:
a picture, the numbering of its list (a copy, so that a deleted item joins none of the
revision's lists), a style the revision lacks, a footnote. A link deleted is written as its
words. A word whose formatting alone changed keeps the revision's and records the old in
`w:rPrChange`, once for each part whose old runs differ in look, language or being hidden,
and Word's proofing mark and script hint are the first run's; a paragraph whose style or
numbering changed records the old in `w:pPrChange`,
a list's numbering compared by what it draws, since two builds number their lists in their
own order. A table of the same columns is merged row by row and cell by cell, a row added or
removed tracked as a row; a table of other columns, or whose cells span or merge, is replaced
whole, with an empty paragraph tracked as deleted between the two, because Word runs two
tables that touch into one. A footnote is merged word by word in its own part.

**Every copy is checked before it is kept** (`markedup.verify`). With every change accepted
it must read as the revision, and with every one rejected as the document sent, block by
block as `docxtext` reads any document, roles, tables and figures included, with each
footnote's text in the order the body refers to them. Rejecting is accepting the inverse
(every insertion read as a deletion, every deletion as an insertion, every change of
formatting the other way round), and accepting runs a paragraph whose mark was deleted into
the one after it, as Word does. A copy that does not read so raises, and nothing is written:
a copy that hid a change, or showed one never made, would be worse than none.

**Word 16, as seen over COM on 2026-10-21.** Copies were opened in Word of two pandoc
documents holding a re-run, a reworded sentence, a moved paragraph, a list item deleted, a
cell re-run and a row added, a footnote reworded, one added and one removed, a figure
replaced, a reference added, a heading made text and text made a heading, a link's address
changed, an inline and a display equation changed, a paragraph deleted before a table, a
table of other columns, a word made italic, and the document's last paragraphs deleted; and
of the example, after its analysis was run again with another seed (74 revisions). Each
opened without a repair. Accept All and Reject All, run on every story range as the button
does (the document's `Revisions` holds the main text only, and a footnote's change stayed),
left each reading as the revision and as the document sent, by the same reading the check
uses; the first copy and Word's two are in `tests/data/word/`. Word rewrote an equation
deleted whole as one deletion inside each of its runs, and read both.

One thing Word cannot do is take away a story's last paragraph mark. Given a document whose
last paragraph was deleted with its mark tracked as deleted, Accept All never returned, and
Word had to be stopped. So the last paragraph of a story the writer merges, the document's,
a cell's or a note's, keeps its mark untracked whatever became of it, and only its words are
tracked: the
paragraph is left empty where they go, and an empty paragraph reads as nothing
(`writer._last_mark_kept`).

**The highlighted copy** (`--highlight`), for a journal that asks for highlights: the tracked
copy, once checked, with what was inserted highlighted yellow, what was deleted struck
through, a change of formatting or style highlighted, and nothing tracked. A picture takes
neither a highlight nor a strike, so the paragraph it stands in is shaded: yellow where it is
new, red (`FFC7CE`) where it was taken out, and the old picture is kept. Round 1 of #396 found
the old one left out and the new one unmarked, so that a figure drawn again by a re-run
showed no change.

**What is written back, and what is not.** A part the writer read and did not change is
written back byte for byte; one it changed is written with every namespace it declared
declared again on its root. ElementTree declares only the namespaces an element uses, and a
part saved by Word, such as the styles of a journal's template, names others in
`mc:Ignorable`, which Word takes for a corrupt document where they are not declared (round 1
of #396). A part is compared by its tree, in ElementTree's names, which carry no prefix:
compared by ElementTree's writing of it, a part left alone read as changed once other
prefixes had been registered (round 2). And `build --marked-up` takes away the marked-up
copies an earlier run left in `build/marked-up/`, known by their property, before it checks
anything, so that a run that stops at the gates or fails leaves none of an older source to be
sent; a copy named with `--since` is refused before that, since it is the very file a run
would take away (round 2).

**The copy is never the manuscript.** It carries a property saying what it is and which
document it was compared with (`manuscript-guard-marked-up`: its form, the SHA-256 of the
document sent, the round), and none of the build's stamps, so nothing reads it as a build:
`import`, `respond --from` and `submit --document` refuse it by name, and `check` does not
hold it to the source, since it is written to `build/marked-up/` and not to `build/`. A blind
review's check reads it as it reads the document, deleted text included: a sentence that
named an author, taken out since, is in the copy, and the build says not to send it. `submit`
at a revision packs it beside the manuscript, `manuscript-marked-up.docx` (or
`-highlighted`), listed in the manifest with the rest; where no document sent is known, the
pack is assembled without it and says why.
