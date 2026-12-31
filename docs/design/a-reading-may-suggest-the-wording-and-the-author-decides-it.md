# A reading may suggest the wording, and the author decides it in Word

Basile asked on 2026-10-20 whether the panel's readers could make their changes the way a
co-author does, as Word tracked changes the author accepts or refuses. They can, for prose,
and only where the change is placed exactly. Four terms were his, chosen that day from the
recommendations put to him: the edit is found by its words and not by a paragraph's
identifier, every model reading is offered edits, the command is `review --suggestions`, and
a refused edit is answered only by a reply in Word.

**An edit belongs to a finding, and is the reader's.** A finding may carry `edits`, each the
manuscript's words as they stand (`old`) and the words to put in their place (`new`), and
ten at most are written from a reading. The reply schema takes them, null and an empty list
read as left out, as null is for `where` and `ask`. They are optional, so a reply is not
refused for one that cannot be placed: one that is empty, or past the ten, is dropped when
the document is made, and said to be (round 1 of #367 found the empty list, which the prompt
invites, refusing the whole paid reading). A design round's reader is not offered them,
and a design reply that carries some is refused, since what it read was the plan. They are
sealed with the reading where a finding has them (`SEALED_WHERE_GIVEN`), so every record
sealed before edits existed keeps its seal, and an edit changed after filing is
`reading-altered`: Word shows it under the reader's name. A reading written by hand or by an
agent in the session carries them the same way, before `review --seal`.

**The words say where, and only once.** A model is sent the manuscript as the build prints
it, with no identifiers, so an edit cannot name a paragraph; it names its words. They have
to be found exactly once in the manuscript's prose, front matter and comments left out,
inside one paragraph that carries an identifier, and exactly once in that paragraph as the
build printed it. Pandoc's typesetting is read as what it is, a straight quote finding a
curly one and `--` an en dash, and a space a line break or a no-break space; the words are
whole words, so "the" is not found in "other". Words found twice are not placed by choosing
one: the reader is told to quote more of them. A generated property holds the finding to
every run of words, typed and printed (`test_an_edit_s_words_are_found_where_they_stand_typed_or_printed_and_nowhere_else`).

**Prose only, by the rule `reworded` applies.** An edit holds no character Markdown reads as
markup, so it can open no binding, citation, emphasis or link; its words lie inside no
binding, citation, code, link, footnote or other inline construct; and the paragraph before
and after it gives `reworded.compare` nothing to say of a binding, a citation or a typed
number. An edit that changes "2 x 2" to "3 x 2" is a finding, not a tracked change.

**What is accepted is written where its words were, or is not offered.** `import` merges a
rewording from Word by writing the words that changed where the source has them, found by
comparing Word's text with what the build printed; where an edit meets emphasis or code
other than from inside it, that span is written from Word's text, which holds no markup,
and a link in the edited stretch refuses the paragraph (see "Two details are
load-bearing"). An accepted suggestion is not merged so. Its words are known, from
the sealed record, and so is where they were found, so `import` writes the new words there
and touches nothing else (`suggestions.write_in`); see "An accepted suggestion is written,
then the rest is merged" below. `review --suggestions` offers an edit only where that write
holds: written into the source, the paragraph reads as Word shows it with the edit accepted
(`roundtrip._reads_as`, the reading the merge holds its own result to), and the file still
marks it as a paragraph of its own under its identifier (`_stays_marked`, by `tag`'s own
reading of blocks). Two edits of the same words are both dropped; one that would not hold
with the edits before it in its paragraph written too is dropped. Each dropped edit is listed
with its reason and stays a finding.

**The document is the build, with the changes in it.** `review --suggestions --round N` builds
the document offline, as `build --offline` does, into `build/suggestions/round-N.docx` (and
`round-N-supplementary.docx` where an edit is in the supplement). Not into `build/` itself:
`check` holds every document there to the source, and this one is stale the moment an
accepted edit is imported. The build's own record of what it printed is written as every
build's is, and the document names it, so `import` reads it as exactly as the document a
co-author is sent. `tracked.write` then makes each edit in the runs pandoc wrote: the old words
moved into `w:del`, the new ones in a `w:ins` with the first old run's formatting, both under
the reader's name, a comment over them holding the finding, and a bookmark `mg-s-<n>` around
them. Only runs that hold nothing but text are edited: never inside a field, a link or a
symbol, nor across a bookmark the build placed. The file is kept only if, read with every
change rejected, it is the build character for character, and read with every change
accepted, it is the build with each edit made.

The author answers in that very file, so a round written again does not cost what was decided
in it: a document changed since it was written is copied first, as a build copies an edited
paper ([The build](the-build.md)). The sentence that says so names the `import` that reads the
copy, and says to decide the changes still open in it first, since `import` refuses it until
then.

What the document records of its suggestions is in its properties, split as the paragraph
record is: each suggestion's number, round, reviewer, reader, finding and author, and
digests of its old words, its new words and its comment. Never the words: a document's
properties stay with it through everything an author deletes before sending it on.

**Word 16, as seen over COM on 2026-10-20.** Each change appears as a revision by the reader's
name, accepted or rejected one at a time or with Accept All and Reject All. The bookmark and
the comment stay through either, around what is left: the new words once accepted, the old
once rejected. Accepting the deletion and rejecting the insertion leaves nothing inside the
bookmark, and Word removes the bookmark, the comment and its mark. A reply is a comment of
its own over the same words, which `word/commentsExtended.xml` ties to the comment it
answers (`w15:paraIdParent`), under the name Word has for the person replying. Word merges
runs and renumbers comments when it saves; nothing here reads either.

**`import` refuses an undecided suggestion, and answers what was decided.** It reads every
tracked change as accepted, and read so, a suggestion nobody looked at would merge. So a
document that records suggestions is refused, with nothing written, while it holds a change
under one of their authors. Changes by anybody else are read as they always were. Once all
are decided, the text inside each bookmark is the new words (accepted), the old (refused),
other words (typed in after deciding), or the bookmark is gone. The panel's own comments are
its findings, already in the records, and are not listed as a co-author's; nor are the
replies to them, which are said with the suggestions. With `--apply`, each finding is
answered in its record (`record.answer_finding`, which adds the lines after the finding's
last and changes nothing else in the file):

- an accepted edit is the finding's `resolution`, dated, naming the words, once `import` has
  merged its paragraph with the new words in it; refused beside it in the same finding, the
  other edits are named as refused;
- a finding whose edits were all refused is `overridden` by the author's reply in Word,
  `overridden_by` the reply's author, and with no reply it stays open: turning down a
  wording does not answer what the finding says, and G11 asks for a reason;
- a finding with an edit changed in Word or gone, one answered already, or one whose record
  no longer holds the edit the document was made from or no longer reads as sealed, is left
  to the author, with the reason.

The answers are outside the seal, so the reading stays sealed.

**A program that has the text is told where each wording stands in it.** The desktop app shows a
suggested wording at its place, and needs no Word document for that. `review --suggestions --json`
(`suggestions_told.py`) gives each edit of a round's sealed readings with the one place where its
words stand today, or the reason there is none, and builds and writes nothing.

The rule is the text's own and not Word's. A tracked change has to be in a paragraph that comes
back from Word, once in the document as printed, and ten of a reading are written. None of that
binds a text: a heading, an item of a list and a cell of a pipe table are places, and every edit is
told. What keeps an edit out is what keeps out a change the assistant proposes
(`serve/changes.py`): it is more than words, by `reworded` and by `verbatim`. Here two numbers that
change places are more than words too, though the assistant's own change is only told of them: a
reader who asks for a wording asks for no other result. Reasons more came from trying it. Longer
words in a grid table make pandoc print the table as one cell, and in a table of spaces they are
cut between two columns, so neither is a place. An edit that would make a list or a caption of its
paragraph has none, as in Word. And its words are not written over a comment, a hard line break,
maths, a link, a note typed in the sentence, a tag or raw TeX, by the rule for a Word document
(`suggestions._in_the_way`): the text is searched with its comments blanked, so "asks whether" is
found across one, and the passage a program was told to replace held the authors' remark. Two
things differ from that rule. A picture's caption is a place, since readers word captions anew and
no Word document has to bring this one back. An environment of TeX is none in all its lines, which
that rule never meets, as the build gives such a block no identifier. A name written otherwise,
"2-sided" as "2-tailed", is told and refuses nothing. A first version refused it as it refuses a
number that moves, and a language edit often asks for no more than that.

An edit whose old words are gone and whose new ones are there once is told as `reads-so`, and never
as accepted: somebody may have written the same. Gone means from what the text prints. "P value" is
not in the text as typed where it says `*P* value`, and the edit had read as taken while the words
still printed. So the letters and figures alone are compared, in their order (`still_printed.py`):
in the text as typed, and without its citations, notes, addresses, tags and TeX, each with its
bindings as typed and as a reader was sent them, "Table 2" included. A first rule read each sign as
pandoc prints it. It missed a quotation's `>`, a curly quote, a caption and a note one after the
other, and there would have been a next. What is taken out has to print nowhere, so a note's words
are read below the text, a caption that names a work is no citation, and "<LOD" with a later ">" is
no tag. In doubt the words print: an edit wrongly said to be taken
hides an open finding, and one wrongly said to have no place hides nothing. Old words that stand
only within the new ones are not counted, so "patients, who" taken as "patients who" reads so.
Where the new words are in several places and the old in none, nothing is said of them, since "if"
is in every text.

The paragraph is compared before the whole text is, since a list of forty edits took half a minute
on a paper of 47,000 characters and takes two seconds so. What the paragraph shows is the answer
only where it is no more than how strongly a sentence claims; anything else is read again in the
whole text. A generated property holds the two to one answer
(`test_a_paragraph_and_the_whole_text_say_the_same_of_a_wording`).

**There it is taken or refused as the assistant's changes are.** `review/suggestions`
(`serve/suggested.py`) holds a change for each edit that has a place, and `assistant/accept` and
`assistant/refuse` answer it: one way to show a change, one rule for what may be taken, and no
tool of a model's that takes one. Accepting is the answer, as in Word: the finding's `resolution`
says "Edited in the text as ... suggested", with the words the person took, and the statement on
how AI was used counts it by those first words (`answering/taken.py`). An answer in which every
wording is the author's own begins "Edited in the text after what ... suggested" and is not counted:
no words of the reader's were taken. Refusing answers only with a reason and the author who gives
it, which is Basile's rule for a refused edit (2026-10-20).

The passage is looked for in the text to the letter, as the assistant's is, and then held to the
place the reader's words have there today: its sentence may have gone into a comment since the
list was made, and the finding would have had an answer for words the paper does not print.

The text and the record are put in place one after the other, the text first, and the first is put
back where the second cannot be written. The assistant's changes go the other way, the record first
with a mark that an engine killed in between leaves. Here none is needed: killed in between, the
wording is in the text and its finding open, the list says `reads-so`, and the person answers the
finding. A record that says a wording was taken which is in no file would be worse.

A finding with several edits is answered by the first that is taken. The rest can still be
decided, and are added to that one answer. `import` refuses a Word document with an edit undecided,
since there they come all at once. Rejected: a field of the record for each edit's own state. It
would put the same thing in two places, in every record's schema.

Rejected: to give a place for each of several occurrences and let the reader's words be put in the
first. Rejected as well: to say of a reading that is not sealed what it asks for, with a warning
beside it. Its words are shown under the reader's name, and nobody can tell that they are theirs.
