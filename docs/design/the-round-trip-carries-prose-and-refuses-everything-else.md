# The round trip carries prose, and refuses everything else

"The document is a build artefact and never edited" is the right rule and, on its own,
unusable. Co-authors edit in Word — senior ones especially — and "please learn Markdown" is
not a thing anyone gets to say. So the round trip has to exist, and the only real question
is what it is allowed to carry.

Converting a built document back shows what is at stake. `{{results.ror.point}}` returns as
`3.84`, `[@fictionalClassSignal2019]` returns as "(Fictional and Fictional 2021)", and an
emitted table returns as ordinary text. A naive import would replace every binding with the
literal it currently renders to — turning a checked manuscript into an unchecked one that
still *passes*, because the literals match what the analysis said at that moment. It would
fail silently, months later, the first time the analysis changed. That is worse than having
no round trip at all.

So prose comes back and generated things do not. A hunk that removes or alters a published
value is refused and told what it was: "'3.84' comes from results.ror.point. Change the
analysis, not the document." Rewording *around* a number is fine, because the value survives
the edit; only a hunk that drops it is refused. Comments become findings to answer, since a
co-author's comment is the most valuable thing in the returned file.

Three things make it safe rather than clever. Both sides of the comparison are read the
same way: the document as it was sent is rebuilt from the source and read by the same parser
as the document that came back, so what remains is the edit and not pandoc's formatting
habits. A returned document must carry the digest of the source it was built from — stored
*inside* the `.docx` as a custom property, because a sidecar cannot survive being emailed —
and a mismatch is refused as a merge conflict rather than resolved. And a paragraph whose
identity the identifier cannot vouch for is left alone: splicing an edit into the wrong
paragraph is the failure this command must not have.

**A move needs no content from Word at all**, and that is the one thing the round trip can
do perfectly. Each source paragraph is tagged with an invisible identifier before
substitution — `[]{#mg-p-main-12}`, which pandoc emits as a Word bookmark: invisible, and
surviving an edit. This paragraph used to add "travelling with the paragraph when somebody
cuts and pastes it". Word does not carry it; "A move, the way Word makes one" below says
what it does instead and how the move is read anyway. When the document comes back, the
identifiers say exactly which paragraph is which, so a move is a reordering of text already
on disk rather than anything imported. That makes it safe for
precisely the paragraphs the content merge has to refuse: a paragraph solid with bindings
can be moved without a binding going anywhere near Word.

**Only a paragraph carries an identifier.** The marker first went in front of every block
that was not a heading, a fence or a lone placeholder, and in front of a list it stopped
being a list: pandoc read `[]{#mg-p-a-1}- item one` as a paragraph, so every bulleted and
numbered list in a manuscript reached Word as one run-on line with its dashes and numbers in
it, and a block quote became a paragraph opening with ">". Nothing reported it, because
nothing looked at the document. Line blocks, grid and multiline tables, rules, footnote
definitions and lone images (which stopped being figures) broke the same way. The marker
could instead have gone inside the first list item, where pandoc still parses the list —
and that was rejected, for the same reason a pipe table and a definition list are refused a
marker even though they survive one: the bookmark then sits in *one* Word paragraph (the
first item, the first cell, the term) while it names the *whole* source block, and `import`
splices the returned paragraph over the block it names. A co-author's edit to the first
item would have replaced the list with that item. That was not hypothetical: a paragraph
closing a fenced div without a blank line (`Inner paragraph.\n:::`), a list item's
continuation followed directly by a nested list or the next item, a paragraph with a LaTeX
environment opening on its second line, and a paragraph with display math in it were each
marked as one block, and `import --apply` deleted the `:::`, flattened the items into the
paragraph, deleted the environment's opening and first row, or deleted the equation and the
sentence after it — and exited 0. The last is invisible to pandoc's reader, which keeps
`$$...$$` inside the paragraph; its Word writer gives the equation a paragraph of its own and
the bookmark stays on the words before it. So a block is marked only when the whole of it
becomes one paragraph, and `tests/test_pandoc_agreement.py` asks pandoc directly, of both its
reader and the .docx it writes, for each construct in its table, whether that holds.

Four review rounds each found another structure a marker could slip inside, the last a
multiline table with its caption straight under it, where the marker became a bookmark on
one cell and `import --apply` deleted the rest of the row from the source. So `import`
also refuses the identity outright where it can never be right: a bookmark inside a table
cell is ignored when a document is read back. A cell is never a source block, every build
before this change put a bookmark in each pipe table's first cell, and a construct the
patterns miss could put one there again. Lists and quotes cost their identifiers, and their edits are counted as
unexamined rather than merged; see Known gaps.

An identifier is positional, though: the file and the block's place in it once the front
matter is stripped. So it means something only under the rules that assigned it, and those
rules change. The front-matter reading changed in plugin release 0.2.13. After that, a
document built before the change and imported after it had every identifier a block out of
step: `import --apply` wrote three paragraphs' text over three others and printed "merged 3
reworded paragraph(s), bindings intact". A review round's anchors went the same way, and G13
compared the wrong paragraph and passed. The same happened, with no change of rules, to a
document forced in after a paragraph was added to the source above the one a co-author
edited: `--force` said to check every hunk, and the plan showed what each edit became,
never which paragraph it replaced.

So the document now records what each identifier named: for each of its paragraphs, in its
order, a short hash of the source text and one of the block before it, beside the source
digest (`roundtrip.PARAGRAPHS_PROPERTY`, split across properties short of the 255
characters Word may cut one to). The block before is there because text alone cannot tell
two paragraphs apart that read the same, and a paper repeats "Not applicable." under one
declaration after another: with one more added above them since the build, the first one's
identifier named the new one, read the same, and a co-author's ethics approval went under
"Consent to participate". A paragraph whose text is found once in its file, then and now,
needs only its text to match; one that repeats needs the block before it to match too.

The record also hashes the blocks without an identifier around each paragraph, up to the
paragraphs on either side (`roundtrip._beside_of`, `Numbering.beside_changed`). That covers
headings, captions, tables, comments and link definitions, and a heading written straight
above the paragraph with no blank line, which shares its block and sits outside the text
hash. It reaches across files, in the order the build prints them (`printed_order`), since
the main text's files are one document: the heading opening the next file stands directly
under the last paragraph of this one in Word.

A heading run into a paragraph in Word is recognised by the heading beside the paragraph
having vanished while its text turned up in it, and the heading looked at is the one in the
source now. When one of those blocks changed since the build, that is not the heading the
co-author ran in: one renamed or removed, one past a comment Word does not show, a table's
caption, which pandoc prints above the table. The run-in then merged, "MethodsPapa..." under
a heading the file no longer has. So a rewording is not merged into a paragraph with a block
without an identifier around it changed since the build. A paragraph reworded beside it
counts for nothing, as no heading can have stood where a paragraph stands. Nor, in a
document built from other inputs than are on disk, is a rewording merged into a paragraph
beside a heading or caption missing from the returned document. Its source can be unchanged
and its text not, with a value or a citation in it: "Results in 4000 reports", run in, was
typed into prose where a binding now prints 4100.

`import` compares, moves and merges only the paragraphs whose identifier passes that test,
or that are followed (below), and names the rest as not compared, whether they came back or
not; `respond --open` keeps a comment's anchor only on such a paragraph. It does not matter
why an identifier came to name other text, a source edited since, a release that numbers or
tags paragraphs by other rules: each is caught the same way, one paragraph at a time. What
is left out still counts for what
is compared beside it. A paragraph joined in Word to one left out is refused as a join, as
is one whose next paragraph as sent is left out and did not come back, which a join retyped
across the boundary looks like: merged as a rewording, either put the other paragraph's
words in the source twice. A paragraph the document carried with no identifier, which has
one now - a list item made a paragraph since the build, or a block a later release tags - is
not in its record and so never compared; it is weighed as a join into the paragraph before
it, by its text, as main weighs every paragraph. Left out, the co-author's join of it into
that paragraph merged as a rewording, exited 0, and put its text in the source twice. A
document that records nothing has no order as sent, and the one paragraph it can leave out
without trusting the rest less, a value it may never have carried, is weighed the same way.
A number for the rules was tried first and had to be bumped by every change to them; three
reviews each found a change that would not have.

**A paragraph whose identifier shifted is followed where nothing beside it changed.** One
paragraph added to the source since the build, or removed, moves every identifier below it
by a block, and refused, every co-author edit below it had to be carried over by hand. So an
identifier that no longer names its paragraph is followed to the one that does
(`roundtrip._followed`) when what stood around the paragraph at the build stands around it
now: its whole record - its text, the block before it, the blocks without an identifier on
either side up to the next paragraphs - and the text of those two paragraphs, before and
after it as the build prints the document, across files. The record holds nothing of the
paragraphs beside, and `import` weighs a join against the paragraph after: with one added
there since the build, the join was weighed against text the co-author never had. That
window has to be found once in its file then and now, and the paragraphs compared have to
keep their order, or a move the author made reads as the co-author moving the paragraph
back. The paragraph directly beside what changed is not followed, and nothing is in a
document built before the record held the blocks beside each paragraph.

#84 tried this first on the record as it was, which hashed the text from the marker on and
the block before, and looked past each kind of block a co-author never had to find the
heading run into a paragraph or the paragraph joined to it: past an added paragraph, then a
list, a quotation or a sub-heading, then a table or an equation. Each of three rounds of
review found the next kind. The fourth found two that no such looking could reach: a heading
written straight above the paragraph with no blank line, outside every hash, renamed or
removed since; and a heading holding a value re-run since the build, whose source had not
changed while what it printed had. The window above answers the first. For the second, a
followed paragraph is treated as one in a document built from other inputs, whatever the
stamp says, since its record vouches for the source around it and not for what that
printed: its rewording is refused beside a heading or caption missing from the returned
document, and when its next paragraph as sent did not come back. "None." joined in Word with
a value paragraph printing 4000 then and 4100 now read as a rewording, not a join, and
"None. 4000" merged, a number typed beside the binding that prints it. A rewording of the
paragraph before a followed one that did not come back is refused too: main left the
followed one out of the comparison, and refused that rewording for it.

A followed paragraph is read under the identifier it has now: the returned document is
renamed, not the source. The identifier it has now can be carried in the returned document
by another paragraph, one not followed, since the paragraphs moved: that one is read under a
name no paragraph has (`roundtrip.named_now`). Read under its own, with the followed
paragraph deleted in Word, its rewording merged into the followed one. `respond --open`
anchors a comment on a followed paragraph at the identifier it has now, which is what G13
looks up.

The paragraph directly below what changed is never followed, and so not compared, and the
first review of #114 found what that did beside the paragraphs that are. Cut and pasted into
a followed paragraph in Word, it was not looked for, since the paste checks weighed only the
paragraphs compared: its words went into the source twice, or, as a value, were typed as a
number beside the binding that prints it. A followed paragraph moved in Word above it was
written below it. And a value re-run since the build, pasted into a followed paragraph, was
weighed as it prints now. Main did each of these beside a paragraph the author had reworded,
and the fixes are main's (#116, #119):
- a paragraph the document was sent with that did not come back with text of its own is
  looked for, one not compared by a paragraph whose source reads now as its did then;
- a paragraph's bindings and citations are not taken to print as they did, and a followed
  paragraph's are treated so too;
- a move past a paragraph not compared is withheld.

The fix-only review found the first rule still missed what Word 16 does. A cut paragraph's
identifier stays in front of the next paragraph's own, or on the emptied line, and the
paragraph counted as having come back. #119 counts it as gone wherever the text its
identifier holds, from its bookmark to the next one's, is not its own
(`merge._came_back_whole`). That also covers a followed value whose identifier slid onto a
paragraph not compared, which had read as a join. Where each bookmark sits is read under
the names the returned document is read under (`roundtrip.named_now`): under the old ones,
a block holding a followed identifier or a renamed one could not say whose text either
held, and a paragraph standing there untouched counted as gone.

A document from before paragraphs were recorded is refused only where it matters, which
can only be judged against the text it was built from. If anything it was built from has
changed since, it is refused, whatever is passed. If not, it is refused when a file it
carries numbers differently under the front-matter rule of releases up to 0.2.12, or of
those from 0.2.13 until 0.2.47, which stripped a header pandoc prints. A release that only
tags fewer blocks needs nothing more: 0.2.45 stopped tagging lists and quotations, kept
every other block's number, and the identifiers an older document carries on them are named
as not compared. One that tags more does: 0.2.49 gave a paragraph that is only a value an
identifier, which an older document may or may not carry. Such a paragraph is compared if
the document carries it, and named if not.

A review round needs nothing of the kind, because G13 no longer compares by identifier. The
round keeps a hash of the text of every paragraph as submitted, and the paragraph a reviewer
commented on counts as unrevised while the manuscript still holds that exact text: in any
block, or in any run of a block's lines between the headings and markers inside it, with
whole-line HTML comments left out. Compared by identifier, it broke without any change of
rules as well: a paragraph added above the anchor during the revision pointed it at a
neighbour, and a paragraph nobody touched passed as revised.

Two details earned themselves. Only the paragraphs outside the stable backbone are reported,
because moving one paragraph shifts every paragraph after it and saying "fifteen moved" is
true and useless. And a move and a rewording are applied together. The identifier makes
them separate questions (where does this paragraph go, what does it now say), but both
answers are written to the same file, and the first version wrote them one after the other:
it reordered the file, then spliced each rewording in at the offset it had recorded *before*
the reorder. A co-author who moved one paragraph and reworded another produced
`{{lit.agency.withdrawnWhether the signal extends...`: a binding cut in half, a sentence
gone, the edit lost. (An earlier draft of this section said a moved paragraph was "excluded
from the content diff". Nothing excluded it; with identifiers nothing needs to.) The import
is now planned first, from one reading of each document, and written in one pass from one
snapshot of the offsets: every paragraph slot receives the paragraph that now belongs
there, reworded if it was.

The slots are counted per *section*, the stretch between two headings, tables or figures -
or, since lists and quotations stopped carrying identifiers, anything else without one - and
not per file. A heading is not a slot, so filling a file's slots in the returned order
let a paragraph moved from the Discussion to the Introduction push one paragraph out of
every section in between, each into the next, with "reordered 1 paragraph(s)" printed and
the tests comparing `sorted(...)` and seeing nothing. Import cannot change how many
paragraphs a section holds, so a move past a heading, table or figure is reported and
refused, like one into another file. What is out of place is found by keeping the largest
set of paragraphs whose sections read in order, with the headings as the document was sent
held fixed; the order diff only breaks ties. Judging only the paragraphs the diff called
moved missed a paragraph dragged to just below the next heading, which keeps its place among
the paragraphs, and blamed a neighbour when the diff preferred it. The file-level check
before that reported the single paragraph of a one-paragraph file as moved into another
file when nothing had moved at all.

A slot's text is not all that decides whether its paragraph can be found again: `tag` reads
what surrounds a block too. A footnote is marked, and prints as text, when an indented block
below it would run into it; swapped in Word with the paragraph above it, it landed over a
plain paragraph, became a note again, and the next build printed nothing of it in the body,
while `import` said it had reordered a paragraph. A `-->` typed into a paragraph can close
a `<!--` left open above it, and pandoc then reads both, and all between, as one comment. So
before anything is written, each file is worked out as it would be written and read the way
`tag` reads it, and a paragraph that would not come out marked - at the place the splice
put it, with the text written - is withdrawn, one kind of cause at a time: its rewording is
refused, or the moves in its section are held (see "Closed since").


Some paragraphs of source are more, or less, than the paragraph Word shows, and no move may
refill their slots. An HTML comment with a blank line in it is two paragraphs of source: the
first reaches Word as an empty line, the second does not reach it at all. Filled like any
other slot, the first half moved and the second stayed, and a paragraph dragged below the
empty line that ends the example's Methods was written inside the comment and vanished from
the next build. A `:::` or a code fence written directly under a paragraph belongs to that
paragraph's source but not to its Word text, so it travelled with the paragraph, and a
rewording deleted it: the div then ran to the end of the document. Five kinds of paragraph
are now held in place, each a section of its own, so a move past one is reported like a move
past a heading:

- one that never reaches Word;
- one that opens a comment it does not close, or whose raw markup runs on into the next;
- one that renders nothing;
- one with a line directly under it that opens or closes something else: a `:::` or code
  fence, an HTML block tag such as `</div>`, `\begin` or `\end`, a definition, or a heading's
  underline;
- one that Word shows as more than one paragraph: with untagged text before the next
  paragraph of its section, or with display maths in its source, which Word sets apart
  even when the paragraph ends its section.

None of them takes a rewording. A held paragraph the co-author drags past two paragraphs or
more, or past a heading, is reported by name, like any other paragraph that left its
section. The first version made it an anonymous anchor, so a held paragraph dragged past a
heading was dropped with "nothing came back"; the second weighed it above all other
paragraphs together, so dragged to the top of the Methods it had the four paragraphs it
passed reported instead. It now outweighs one paragraph and not two. Whether a paragraph
reaches Word in parts is still judged within the sections the source has. Judged within the
finer sections that holding creates, a one-line comment after a definition list hid the
split, and a rewording of the term deleted the definition. Whether a paragraph opens a
comment or holds display maths is read with its code spans and closed comments set aside,
so `$$` or `<!--` inside backticks holds nothing. Searched for as written, they held a
paragraph that explained them in inline code. The rewording's own scan of inline markup was
tried next and set aside too much: it took `` `glmer` from $$…$$ `nlme`{.r} `` for one code
span, and `~~ $$x$$ ~~` for struck-through text, so display maths went unseen and the first
part of such a paragraph was moved without its equation. Setting aside too little only
holds a paragraph that could have moved: `$$` inside a footnote does. A backtick escaped with
a backslash opens no code span; taken for one, it swallowed the `$$` or `<!--` up to the next
real code span. Escapes are read as pairs, so the backtick after an escaped backslash still
opens one: refused after any backslash, the closing backtick of `\\` then `` `data` ``
opened a false span of its own. Nor does a backtick just before an opener stop it. That
backtick is an escaped one, as in `` \``onset` ``, or one of a run that never closes, and
pandoc opens a span on a run's last backtick, as in ``` ``crude'' ratio came from `ror ```.
Stopped, the real span's closer was taken for an opener, and the false span it began hid
the `<!--` after it: a paragraph swapped in the Introduction was written inside the
comment, exit 0. Display maths was also read from the document as sent, an equation directly
after a paragraph being taken for part of it, however its source was written. That rule went
once no paragraph with `$$` anywhere in it carried an identifier: it then found only an
equation standing on its own, or a list item or quotation holding only maths, which Word
also shows as an equation, and it held the paragraph above for nothing, refusing its
rewording and a swap with the paragraph before it. And a held paragraph whose only change is
a no-break space pandoc put in and Word's editor took out again has nothing to merge, as an
ordinary one has not; it was refused instead. That is decided only for a source with no
no-break space of its own and no binding or citation: asked of every paragraph, the check
dropped a co-author's change to one the author had written, with "nothing came back". An
author can write one as `\ `, as the character, or as an entity pandoc reads,
`&NonBreakingSpace;` and `&#0160;` included. It is also decided only when no new text stands
beside the paragraph. Only the part carrying the identifier is compared, so when the part
after an equation had been reworded, skipping the paragraph dropped that rewording.

Headings and captions are matched between the two documents as a sequence, not one text at
a time. With two "Outcome" subheadings, matching by text alone, first come first served,
made the second stand in for the first once the first was renamed or deleted. The second
was then reported as having moved, and a real move in the same document went unnamed. A
text the sequence leaves exactly one copy of on each side is then paired too, which is how
a dragged heading is still found: paired only when its text was unique in the whole paper,
a dragged "Outcome" with another "Outcome" elsewhere was paired with nothing, and the drag
went unreported.

A table or a figure is a boundary only if it can be found again in the returned document.
They were matched by position, both kinds together, and only while their total was
unchanged, so a co-author who deleted one table or pasted in any picture switched every
boundary off, and a paragraph dragged below a figure came back as "nothing came back". Each
is now matched within its own kind by what it holds: a table by its text, a figure by the
bytes of its picture, because Word renumbers and renames the part a picture is stored in
every time it saves. What is left is paired by place, within the stretch between the same
two headings, captions or matched tables and figures, when that stretch holds as many of
the kind in both documents. Paired by position anywhere in the document, a table deleted
from the Results and another pasted into the Funding were taken for one table, and the
deletion went unreported. One that cannot be found is reported and makes the command exit
1, because a move past it cannot be seen. A heading, table or figure that is found but came
back somewhere else is reported too. It had been the anchor the ordering dropped, which
named nothing. When the paragraphs without an identifier all came back, only reordered, one
of them out of place is named with them, as having come back in a different order. Named in
both reports, a swap of two list items was said twice, each report naming its own share of
the items, and a list item was called a heading. The closing note on what import could not
look at counts a figure or equation that went missing or moved as a change outside a table:
it had said that nothing outside a table changed, beside the report that a figure could not
be found. A display equation is a block of the same kind, known by its text. Word
keeps it as OMML, whose text is not `w:t`, so it was read as an empty paragraph: dragged
into another section or deleted, it came back as "nothing came back".

**Rewording a paragraph that quotes a number now works too.** A source paragraph is prose
and protected tokens in alternation: bindings, and citations in the forms pandoc reads,
`[@key]`, `[see @key, p. 4]`, `[@key, p. 3 [emphasis added]]`, a narrative `@key` and `@key
[p. 33]`, with any key pandoc reads: `@2019who`, `@_key`, `@Élodie2020` and `@{10.1000/xyz}`
as well as `@smith2020`, and none straight after a full stop, where pandoc reads none. A
narrative key takes the bracket group after it, with or without a space and across a line
break, because pandoc reads `@key[p. 3]` as a key and its locator and `@a [see @b]` as one
citation; a group followed by `(` or `{` is a link or a span instead. A binding inside a
citation is part of it, and nothing in code, an autolink or a link's address is a citation.
Each of these was once split or found where pandoc finds none, and marking then broke the
paragraph for good. A key left in the prose all the same refuses the paragraph, since Word's
text holds the citation's rendering and not the key. Where each token's rendering begins and
ends is not worked out. It is read from a second build of the same source in which every
token has a Word bookmark around it, written as raw OpenXML that pandoc passes through. So
nothing about how a number or a citation renders has to be known, which is what makes
citations work: their rendering depends on a CSL style this code never sees. The first
marking was a `[token]{#id}` span, and a span adds brackets: beside an unbalanced one, as in
"Scores in [low, high) … [@key]", pandoc paired them differently, the text still read the
same, the extent lost its first character, and a rewording wrote the `[` twice. A bracketed
citation is found by bracket balance - a group with a key at its own level - and not by a
pattern: one that started at the first `[` made the prose "[low, high) were rescaled as in"
part of a citation, and one that could not contain `[` protected nothing in `[@key, p. 3
[emphasis added]]`.

It used to be worked out, and the working was wrong in both directions. The source's prose
was flattened and searched for in the rendered text, and the tokens were whatever lay
between. Pandoc typesets prose (`drug's` reaches Word as `drug’s`, `--` as a dash), so every
paragraph with a binding and an apostrophe was refused. And a short piece of prose could be
found inside a token: in "(Smith et al. 2020)." ending a paragraph the final "." was found
after "al", and a rewording merged as `[@smith2020]. 2020).`; in "(Smith and Jones 2020)
and (Lee 2021)" the " and " was found inside the first citation, so a co-author's edit to
the citation merged as prose. A narrative `@key` was not protected at all, and came back as
the plain text "Smith (2020)". The marked build costs a second run of pandoc per import.

Those rendered forms are then found in the returned text by aligning the two word by word,
with a number counting as one word. The first version searched for each as a substring,
from the start of the paragraph: '3.84' was found inside '13.84' and merged as
`1{{results.ror.point}}`, and in "Table 1 shows 1 events" the binding landed on the table
number. Now each token must come back whole, in order, inside a stretch of words the
co-author left alone. Any dash or mathematical symbol typed directly in front of a value
counts as changing it: a list of the four obvious signs missed the en dash Word's
AutoCorrect makes of a hyphen, and "–3.84" merged as a negative ratio. If one does not, the co-author changed a number or a citation, and the paragraph is refused
naming each one: "'3.84' comes from results.ror.point", as this section promised long
before the command did it. Otherwise the text between them is the new wording, and the
paragraph is rebuilt from the *source's* tokens and the *co-author's* words. Alignment is
monotonic, so a paragraph quoting two values that render the same string pairs them up in
order rather than matching both to the first occurrence — the same collision that `bind`
refuses to guess at.

Two details are load-bearing. Prose is only ever compared with rendered prose: a returned
segment with the same segment of the build, character for character but for layout
whitespace, since both are Word's text and Word changes no character nobody typed. Quotes
were once compared as quotes, and a co-author turning ‘em the right way round left a segment
that read as untouched: the correction was dropped with nothing reported. And an unchanged
segment is rebuilt from the source rather than from Word. Word text is read as plain
`<w:t>` runs, the price of using the bookmark as identity, and an edited segment used to be
written from it whole: one word changed in "**Background.** Fictional described ... from
{{results.a}}" lost the bold of the untouched lead-in, and every straight apostrophe of
the segment came back as Word's curly one, so a diff showed changes nobody made. A segment
is usually from the paragraph's first word to its first value. Now only the words that
changed are written (`rewording.rewritten`). The segment as the build printed it and as it
came back are compared word by word, and the source is lined up with what was printed
character by character, through what each source character shows in Word; a straight
quote is a curly one there, `--` an en dash, a run of spaces a run. Each run of changed
words is written where its words are in the source, and every other character is kept.
Words changed inside emphasis are written inside it. An edit that meets emphasis, code, an
escape or an entity other than from inside its text, words typed where a span opens or
closes or a change across one end, cannot be placed by Word's text, which does not say
whether the new words are inside: that span is written from Word's text with the edit, and
code is written so whatever the edit in it, since words written from Word's text would be
escaped inside it. The dry run lists what lost emphasis or code so ("written as Word's
plain text"); an escape or an entity written so prints as it did. Where kept text could
read otherwise beside the edit - a straight quote of the source pandoc may pair, markup a
deletion brings up against other text, a tag a `<` before the edit could open (Known gaps
lists them) - where the segment cannot be lined up with what was printed, or where the
merged paragraph does not read back as Word's text, the segment is written from Word's
text whole, as below, and listed too where it held emphasis, code or a straight quote. A
paragraph whose prose has a bare brace is written so throughout. An edited segment written
so keeps Word's quotes as they are: straightening them all for pandoc to curl again turned
„ein Signal“ into “ein Signal” and the ’90s into ‘90s. One is straightened. A straight `'`
kept from the source can open a quotation that closes in the edited segment, and pandoc,
finding nothing straight to close it, prints it as an apostrophe: "’a ratio of 3.84’". The
read-back check below compares quotes as quotes and cannot see that, so the segment's first
closing `’` is written straight, as the source had it; a segment written word by word is
not tried while a quote stands open.

Losing bold is a cost; losing a footnote is a corruption. Word's text holds nothing of an
HTML comment, a footnote, an equation or raw TeX; it holds a link's words without the
address, and `10^9^/L` as "109/L". Rebuilt from that text, a paragraph lost them, and only
footnotes and links were caught. The source is now read the way Word shows it, construct
by construct, and an edited stretch of prose that holds one of them refuses the paragraph
and names it: "the edited text carries an HTML comment and a footnote". A stretch the
co-author left alone is rebuilt from the source, so a footnote before a binding survives an
edit after it. Emphasis or code wrapped around a binding is refused the same way, because
each side holds a delimiter whose partner is on the other, and rebuilding one side left the
other unpaired, printed as literal asterisks. So is code holding what pandoc typesets in
prose, a `--`, a `...` or a quote: rebuilt from Word's text it was prose, and `--offline`
printed as "–offline" and `<!--` as "<!–". Escaping those characters would print Word's
text as it is, but a `--` a co-author typed with AutoCorrect off would then print as `--`
and not as the dash pandoc makes of it, which is what they meant. Other code merges as
text, and prints the same without its formatting, but for the no-break space pandoc puts
after an abbreviation it knows: `e.g. x` in code comes back with one after "e.g.". An edit
that deleted the code leaves nothing to typeset, and merges.

The paragraph is read whole, with each binding filled in as digits, because what a stretch
is depends on its neighbours: `*{{results.x}}*` is italics around a number, and
`US$5–US${{results.hi}}` is a price range, not an equation. Read one stretch at a time,
neither was either.

Word's text is literal, and the source is Markdown, so every character in what comes back
that Markdown could read as markup is escaped, its edges read with the binding or citation
that will stand beside them: `(see Table 2)` typed straight after a citation's `]` was a
link. `CYP2D6\*4` is shown in Word as `CYP2D6*4`; written back bare it opened italics, and a
co-author's `@admin` became a citation and a typed `{{results.x}}` a binding. A `(` straight
after any `]` is escaped, because the `]` may close a `[` of the source's own, in a stretch
kept as it was. A `{` typed before a binding is written `&lbrace;`: escaped as `\{`, it
joined the binding's own braces into `{{{results.x}}`, which `check` refuses as malformed,
and `&#123;` put a 123 into the prose for G2 to refuse. A `]` typed straight before a
binding or a citation is escaped too, whatever follows it: the build fills a value in as it
is, and one that opened with `(` became a link's address. Two other ways
were tried and beaten in review. Refusing every escape refused most of a paper converted
from Word by pandoc, which escapes by habit. Escaping only what this module's reading took
for markup trusted a reading that is close to pandoc's and not the same: `<LLOQ in mg/L and
>` is a tag to pandoc, was text to it, and the words were deleted at the next build.
Escaping never depends on that reading now. A backslash before punctuation does not change
what pandoc prints, except before a quote, a hyphen or a full stop, which it would stop
typesetting; those are escaped only where they open a paragraph as a list would (`1990.`,
`- `), and there nothing is typeset.

The writer and the tagger have to read an opening the same way. The tagger judges a block by
pandoc's rules, and the writer kept a short list of its own: `B) the ratio was...`, `IV.
The`, `| The` and `Table: The` merged as typed, pandoc made a list, a line block or a caption
of them at the next build, `tag` gave the paragraph no identifier, and its next edit in Word
was dropped with nothing reported. The writer now asks the tagger's own reading of a
numbered list and a caption, so "E. coli" stays a sentence and "IV. The" is escaped, and the
property is tested as it is meant: whatever the merge writes from Word, pandoc reads as one
paragraph and `tag` names it, read alone, under a paragraph and under a table - or the merge
is refused, and says why. That is a property of what the writer writes, not of every merge: a
stretch kept from the source can take a shape of its own once the stretch before it is
reworded, as a lone `:` on a paragraph's third line does when the first two are joined. That
is caught by #69's check, which works the file out as `apply_plan` would write it and reads
it as `tag` does. The tagger, for its
part, took any HTML tag it did not know for a block and counted an escaped brace. Pandoc
reads a tag it does not know as inline and `\{` as a brace, so "Concentrations <LLOQ and
>ULOQ were excluded." lost its identifier when the tagger learned pandoc's blocks. Its block
tags are pandoc's own lists now, HTML's and the DocBook and EPUB ones pandoc also reads in
markdown, checked by a test that asks pandoc about each tag where it stands. A first version
held HTML's list alone, measured rather than read from pandoc's source, and marked a table
row under a line holding `<example>`. And `import` escapes a `}` as well as a `{`, so the
braces a co-author types never look like half of a TeX group. Only unescaped braces count,
so a pair split across a binding - one brace kept from the source bare, its partner edited
in Word and written escaped - no longer pairs, and that rewording is refused rather than
merged into a paragraph the next build could not name. `main` before #72 wrote a `}` from
Word bare and merged many of these; the round-3 review of #72 counted 212 in a differential
of 4,174 brace-heavy rewordings. #90 tried writing Word's half bare again where the source's
own stretch had a bare brace, and each of three review rounds found a shape where the bare
brace completed what pandoc reads as attributes, the paragraph printing wrong while `check`
passed: `{{results.x}}{.y}` printed a value shown as `[pooled]` as "pooled", `]{.c}`
closing a `[` kept from the source dropped the brackets and braces, and a `}` closing a
kept `{` straight after a `]` or a link, `[a [b] c]{k={{results.x}}}`, dropped the value.
`_reads_as` reads spans, links and values too simply to see any of these, so the half from
Word stays escaped and the rewording is refused (see Known gaps).

Then the rebuilt paragraph is read back the way Word should show it, and must read as what
the co-author wrote, or the merge is refused. That check uses the same reading, so it
catches what this module can see - a delimiter left unpaired, a span stretched over new
words - and not where the reading and pandoc disagree. Its tokens must be the source's, each
read as before and none touching the next. Counting them was not enough. An edit deleting a
space made `[@a][@b]` a link and `cohort.@key` no citation at all. One deleting "and " made
`@a [@b]` one citation, and one leaving `@a:{{results.x}}` gave pandoc the key `a:3.84`.
Each still had as many tokens, and the build printed a raw key or a garbled citation. The
reading takes a binding for digits, so what a value does beside a key is checked apart: a
value that opens with `[`, left after a narrative key with only spaces, a tab or one line
break between them, is the key's locator to pandoc, and "(2019) [pooled]" printed as "(2019,
pooled)". Only for a key without a locator of its own: pandoc takes one, so `@key [p. 3]
[pooled]` prints the value as it is, and a key that has its `]` is not read on into what
follows. A no-break space between them makes no locator either. The check was once broader
than pandoc on both counts, and refused edits that printed as Word showed them. Every edited
stretch has one more backstop, for what the list does not name: if its source, read as Word
should show it, is not what the build printed of that stretch, something in it never reached
Word as text, and the rewording is refused rather than rebuilt from what did. `[Methods]`, a
link to the heading, was rebuilt as the word "Methods", and `<LLOQ in mg/L and >`, a tag to
pandoc, was deleted. At first only a paragraph without bindings had this check. With
bindings, looking for the source's prose in the build did that work, and when marked extents
replaced that search the check went with it.

Two shapes of paragraph have no single Word paragraph to merge from. Display maths splits
one: pandoc renders "Before $$y = z$$ after." as three Word paragraphs, only the first
carrying the identifier, and a rewording of that first part replaced the whole source
paragraph with it. Such a paragraph is refused, recognised by the `$$` and, more generally,
by anything untagged standing between two paragraphs of one section in the document as
sent. A paragraph with display maths is no longer given an identifier at all, so its edits
are counted as unexamined; the refusal still guards a document built before that. And a paragraph that renders nothing - the example's HTML comment reaches Word as an
empty line - has nowhere to put text typed there: merged, it replaced the comment's first
half, and the second half built into the Methods. Text typed on such a line is refused.

A paragraph cut down to its number is still a paragraph. `tag` gave no identifier to
anything that was only a placeholder, because that is how a table or a figure is written,
and it did not ask which kind. A co-author who deleted everything but `3.84` merged as
`{{results.ror.point}}` alone, `check` passed, and the next build left that paragraph
without a bookmark: its next edit in Word was skipped with "nothing came back". Now only a
table, a figure, or a misspelt placeholder that `check` refuses goes without one when it
stands alone. A rewording that would leave nothing but one of those is refused and named,
because merged it would build with no identifier, and no later edit could come back to it.
A table cannot get that far in practice, since pandoc makes a table of the whole paragraph
it stands in; a misspelt placeholder in a document built with `--skip-checks` can.

**The identifier marks where a paragraph starts, not where it ends.** Word keeps a
paragraph's bookmark at its start, so a split leaves the first half carrying it and the
second half anonymous, and merging "the paragraph" replaced the whole source paragraph with
its first sentence. A join puts two identifiers in one paragraph, and the first used to
absorb the second while the second was reported deleted and left in place, so its text was
in the source twice. Neither is guessed at now. A tagged paragraph touching text the sent
document did not have may have been split, and a rewording of it is refused; a paragraph
carrying two identifiers, or one that took in a run of a vanished neighbour's words (a join
made by selecting across the boundary deletes the second bookmark), is reported as a join
and nothing in it is applied.

The returned document is parsed, not searched. `<w:t[^>]*>` also matches `<w:tab/>`,
`<w:tabs>` and `<w:textAlignment/>`, and the lazy match then ran on to the next `</w:t>`: a
paragraph with a tab in it merged `</w:r><w:r><w:t xml:space="preserve">` into the source.
A paragraph's text is its `w:t` elements read with every tracked change accepted, so a
paragraph deleted with Track Changes on is reported as deleted. It used to come back empty
and be refused as "a number or a citation changed".

No text box is read, and no AlternateContent fallback, which repeats its choice. So a
character Word writes only in a fallback is read from the choice: an emoji inserted in Word
can be a `w16se:symEx` in the choice, with the character as text only in the fallback. The
document attached to pandoc issue 11113, saved by Word 16, holds six emoji written that
way. Read as nothing, an emoji the author inserted never came back ("nothing came back: the
document matches the manuscript on disk"), and one already in the source read as deleted:
`--apply` took it out and reported a reworded paragraph. Word 16 did not write that form for
an emoji set as text or typed through its COM interface, nor on saving a built document
holding one, untouched or edited beside it (verified 2026-09-25), so which way of inserting
one produces it is not known here.

A character is read as the font it is in draws it (`wordfonts`). Insert > Symbol with the
Symbol font writes no text but `<w:sym w:font="Symbol" w:char="F0B1"/>`, for every character
of the font, and text typed in the Symbol font is in that font's encoding: an `m`, or the
private-use U+F06D, drawn as μ. Read as nothing, an inserted ± was dropped and the rest of
the edit merged without it ("no funding ± none." became "no funding none."), a μ in "5 μg"
merged as "5 g", and a minus put before a bound number came back as "nothing came back";
read as written, a μ typed in the font read as "5 mg". The Symbol font is read through
Adobe's encoding as the Unicode Consortium publishes it, less 0xA0, € in Adobe's later
Symbol font: the Symbol font Windows ships has no glyph there. Which font draws a character is
decided as Word decides it, and each rule was checked against Word 16, whose own text
reports a character the Symbol font draws as U+F0xx (verified 2026-09-25): `ascii` draws
ASCII and `hAnsi` the rest of Latin; `w:hint="eastAsia"` sends ±, °, × and twenty other
Latin-1 characters, and the symbol range U+F000-U+F0FF, to the East Asian font; a font comes
from the run, else its character style, else its paragraph style, else the defaults, or from
the theme where a `...Theme` attribute names one. `w16se:symEx` names its own font and is
read in it the same way.

What has no text is not given one: a Wingdings character (in 1,813 Word files on the
author's machine, all 382 `w:sym` were Wingdings or Wingdings 2 check boxes and arrows, and
Word's AutoCorrect turns `:)` and `-->` into such a symbol, its entries being formatted
ones), a piece of a tall bracket, or a Symbol code with no glyph. Typed in another symbol
font it is the same: `J` and `ü` typed in Wingdings or Webdings are saved as that text, and
Word reports them as U+F04A and U+F0FC, its smiley and check mark (Word 16); read as written,
"no funding J." went into the source. Word marks a symbol font in the document's font table
with `w:charset w:val="02"`: Symbol, Wingdings and Webdings, not Segoe MDL2 Assets, whose `J`
is a J.

A paragraph that came back holding a character with no text is refused and the character
named ("Wingdings character F04A"), even with nothing else edited: merged, the rest of the
edit landed without it. So is Symbol-font text whose font comes from a style, the
defaults or the theme, with its own reason: it is read, but a style's font is not taken
as exact. A private-use character that
another font draws - a symbol font's code, or an icon font's such as Segoe MDL2 Assets - is
kept as the character it is, and named without the font, with a reason of its own: the source
would keep it, but the build draws it in the body font. The source can hold one pasted from
an old document, and dropped from the text, or named after a body font the co-author
changed, it put its paragraph beyond merging. What the document as sent held already is not
the co-author's and is not refused; each is counted, not each kind, since a second of a code
the paragraph held already was merged. The author chose refusing over reading these as
nothing or as a space, on 2026-09-25. A paragraph without an identifier, only listed when it
changed, is compared the same way and listed with each such thing named, "Funding
[Wingdings character F04A]": by its text alone, a heading that gained a smiley typed in
Wingdings read as unchanged, and import said the document matched the manuscript. A heading
holding one that came back in another place is named the same way, or the report named it
twice, once as out of place and once in the new order.

**A page that shows an import needs the text it would write, not the sentences about it**
(2026-12-29, E6 of the desktop app's design for 0.2). `import --json` and `bind --json` give each
file as it would read, whole, with the digest of the file it was worked out on. The app already
sets two versions of a text side by side for a person to choose from, and saves one against a
digest: so a change of the engine's is shown and taken as any other is. **Rejected: a list of
edits by their offsets.** Two paragraphs that changed places are then two edits that make sense
only together, and a page that applied one of them would print a paragraph twice.

What is left is given with it, each thing with its kind, its reason and its words, since a page
that showed only what merged would hide a correction its author believes was made. Each reason has
one home, `import_told.WHY`, which the terminal prints from; and the suite holds every import it
runs, whatever the test is about, to the sentences it printed (`tests/held_json.py`).

**A yes to an import is to what was shown, as it is for a co-author's answers** (2027-01-01, R9 of
the desktop app's design for 0.3). A page shows what a document brings, a person says yes, and in
between a file may be saved, a comment filed or the document sent again. So `import --json` gives a
fingerprint of all it would do, with the document it read, and `--apply --agreed <fingerprint>`
looks once more and writes only where that gives the same one. What is written is then held to the
document and the text that this last look read. **Rejected: to plan once and write from the
plan.** An import writes in three places, the replies to reference proposals, the text with the
comments, and a finding's answer, each worked out as the one before is done; one plan for all of
them would be a second way to import. The price is that the comparison is built twice.
Not agreed is a field, `agreed`, and no new reason in `refused`: a front end holds that list, and a
value it does not know raises the schema's number.

`changed_by` gives the names on the tracked changes, so that a page can say whose a document is
before anything of it is written. They are Word's word, and nothing here can hold them to anything:
a co-author's page carries a token that its build recorded, and a document of Word's has none.
