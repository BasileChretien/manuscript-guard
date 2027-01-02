# A co-author's comment is filed, and answered

`import` used to print each Word comment and keep nothing. The skill said "Recording them is
the reader's job", and a comment nobody transcribed was lost to every check: G11 counted the
findings of panel readings, and a co-author's "this contradicts Table 2" in the margin of a
returned document was in no record at all. The idea of keeping it came from PairTeX, a
review layer for LaTeX projects that records each human comment as a structured,
commit-stamped file an agent then applies. Its HTML surface does not fit a toolkit whose
co-authors use Word; its record does.

So `import --apply` files each comment as a finding (`filed_comments`), and the dry run says
where each would go. The author decided four things on 2026-10-20:

- **A record kind of its own**, `review/comments/<document>-<build>/<commenter>.yaml`
  (`comments.schema.json`), outside every panel round. A comment is about a place in one
  build; a reading answers a remit, is about the manuscript as it stands, goes stale with it,
  and counts toward a round. Filed into a round, a co-author's notes would have left the
  round incomplete until the co-author had a remit, and stale at the first `import --apply`,
  which changes the manuscript.
- **Every unanswered comment binds at submission, whatever its severity**
  (`comment-unanswered`, `gates/comments.py`): a warning while the paper is written, a
  failure in `check --submission`. One line of `resolution` or `overridden` answers it,
  typed there or written by `review --answer`, which takes a comment as it takes a finding.
  `review --json` gives a program each comment with where its paragraph is now
  (`comments_told.py`), from the same reading as the gate's, and says of each open one what the
  gate says of it.
- **A comment is filed as `comment`**, and its severity is the author's to change.
- **A thread resolved in Word is filed open**, marked `resolved_in_word`. Word records that
  it was resolved and neither who did it nor why, and either side can click it.

A finding holds the comment word for word, or nothing for a comment that is a picture
alone, which is filed too. It holds its date, and the replies to it, which Word keeps
as comments of their own tied to it by `w15:paraIdParent` in `commentsExtended.xml`. It holds
the words the comment's range covers and the kind of block the range starts in. Where the
import vouches for the paragraph's identifier, as it must before it merges an edit there and
as `respond --open` must before it anchors a point, it holds the identifier the paragraph
has now and a digest of its source. G11 finds the paragraph by that text, as G13 finds a
reviewer's, and says when the manuscript no longer holds it: "[the paragraph has changed
since]". That is said, and answers nothing.

The finding says where the comment is as the author finds it. It named the paragraph by
its identifier, "on a paragraph mg-p-maincbb16c-34", which is in no file the author opens,
and the words it was made on were in the context line only. It names the file and the line
the paragraph starts on now, in the comment's own document, the paper or its supplement:
the one paragraph with the digest filed with the comment, which has moved where it is not
the one the identifier names; else, where the commented
words stand once in the document's body (front matter left out, read across line breaks),
the paragraph the identifier names if they are in it, or the line they are on. Two
paragraphs of one document that read the same, and words that
stand twice, a heading "Results" beside an abstract's "Results.", are not guessed between
(round 1 of #511, where the first of them was named): the words are quoted, 'on a heading,
at the words "Results"', and the identifier is never shown. The identifier does not choose
between two such paragraphs: it is a position, and names the first once enough is written above
it. Nor is a paragraph that was reworded beside its copy told from one that moved there: the one
the identifier names is taken for a rewording where most of its words are the copy's, in the same
order, and not for the few that were commented on, which its neighbour can hold (review of #1355).
Nor is text with no paragraph in the source placed by its words, the title above all: the words
are quoted. A table's are looked for in the rows typed in the text, and not in the prose, since
one of the analysis is put in by its name.

**A comment is known again by the id Word keeps through a save.** Word renumbers `w:id`
each time it saves: in Word 16 on 2026-10-20, a comment added above four others moved each
of their ids, while their `w16cid:durableId` and `w14:paraId` stayed. Keyed on `w:id`, a copy
saved again would have filed every comment a second time. Where Word wrote no durable id the
key is the paragraph id, and where there is neither, the author, date and words. A later
copy adds what is new: a comment, a reply, Word's Resolve.

**A comment is filed when the edits are not.** The rewording of the paragraph it is on may
be refused, and so may the whole document: built from another manuscript and imported
without `--force`, or numbered by other rules. The second was the common way to lose a
comment, since the author re-sends a fresh build and the old copy's comments went nowhere;
they were not even printed. Such a comment has an identifier only where its paragraph still
reads as it did at the build, and is marked `unmatched` where it does not. It is not filed
where the identifiers cannot say whether the document is the paper or its supplement: it is
printed, and the import says it is not filed.

**The record is sealed**, `words_sha256`, over what the commenter wrote: the commenter, the
document and its build, each finding's words, place and replies, and the list of findings.
Severity and the answers are the author's and stay out of it. A comment reworded into one
that needs nothing, deleted, or moved to another paragraph or person is `comments-altered`,
and `import` adds nothing to that record, since adding would seal the change. `import` writes
a record again when it adds to it, keeping every value; it will not write over a record that
holds a YAML comment, which that would drop, found as a `#` outside every scalar of the
file's own composing.

Not filed: a review panel's own comments in a document of its suggested edits, and the
replies to them, which are that panel's findings and their answers (#367); and a journal
reviewer's comment already a point of a revision round, word for word under the reviewer id
`respond --open --from` gives it, which G13 holds to its answer.

The records are internal. No build reads `review/`, and the submission manifest lists only
the panel's overrides (`gates.review.overrides`); a test builds a pack with a comment filed
and looks for the commenter's name and words in every file of it. The words are stored as
written, and shown through `text.shown.printable`, in `import`'s output and in G11's report
alike.
