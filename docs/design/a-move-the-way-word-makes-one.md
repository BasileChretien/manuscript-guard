# A move, the way Word makes one

A review of the Word round trip reported that a paragraph cut and pasted with Track Changes
on came back as "deleted in Word, left in place here", with its pasted copy refused as a
split, and that the advice printed with both - delete it in the .md yourself, make the
addition in the .md - led an author to delete a paragraph full of bindings and retype it from
Word's copy, which has numbers where the source has bindings. Nothing was written to the
source; the advice did the damage.

Driving Word 365 over COM on the example's own build showed it was wider than that. Every
move test so far had moved the whole `<w:p>`, bookmark and all, which Word never does: the
identifier is an empty bookmark, and Word does not carry an empty bookmark with the text it
cuts. With Track Changes on it stays in the moved-from copy; without, it moves onto the next
paragraph. Text pasted or typed at the start of a paragraph goes in behind that paragraph's
bookmark, so the paragraph a move landed in front of lost its identifier to the moved one.
So no paragraph cut and pasted in Word had ever been moved: every one was refused, and two
paragraphs moved together, or one moved to the top of its section, were reported as a join.
Pressing Enter at the start of a paragraph reported that paragraph deleted. And pandoc's
reference document sets `w:doNotTrackMoves`, so with Track Changes on Word wrote a move as a
deletion and an unrelated insertion, and left out the one piece of markup that pairs the two
places.

What Word records is now read. The build removes `w:doNotTrackMoves`, and Word then names
each move, with the same name on the range it left and the range it arrived in. Where a move
took whole paragraphs, as many arriving as leaving, each identifier goes from the paragraph
it left to the paragraph it became; the move is applied from the text on disk, and a
rewording made after the move is merged like any other. A paragraph whose mark and text all
arrived, and which deleted nothing it was sent with, was not in the document as sent, so an
identifier at its start goes back to the paragraph after it: past a paragraph that arrived
and was deleted again, not past one deleted whole, and onto an empty line only for a
recorded move (text typed on the empty line a spacer such as `&nbsp;` renders as stays
refused as such).

What Word does not record is not guessed at. The first version of this change also recovered
moves made with Track Changes off, by matching whole paragraphs word for word. Three rounds
of independent review each found wrong writes in it, where `main` had refused: a paste
carrying a deleted paragraph's identifier merged as that paragraph, the moved text in the
source twice under "bindings intact"; a paragraph split with a moved one pasted between the
halves merged as its first sentence; a heading pasted with a paragraph replaced the one it
landed on. Each fix opened the next hole, because every identifier the text rules placed was
one fewer piece of new text for the split check to see. After the third round the recovery
by text was taken out. A move Word did not record is refused and named as a move - "moved in
Word, left in place here", with Word's copy shown and the advice to move it in the .md and
never retype it - and the skill asks co-authors to keep Track Changes on. Two exact rules
stayed: an identifier left on an empty line goes back to the next paragraph when that has
text and reads exactly as the identified one was sent (Enter without Track Changes; a line
holding only a symbol read as the empty line a `&nbsp;` spacer renders as, and took the
spacer's identifier), and an identifier on a heading, a caption or a reference entry is
taken off it (the last paragraph of a section, deleted without Track Changes, used to merge
the heading's text into itself, on `main` too).
Recognised by its text at first, a heading retitled in the same round was still merged -
"Study design", as Word's own saved file showed - so a paragraph's role is now read from its
style: a heading by its outline level, a caption or a reference entry by its style's name,
never by the id, which Word renames when it saves in another language (a Japanese Word saves
pandoc's `Heading1` as `1`). Three kinds of block keep their identifier all the same, since
reported deleted they would invite deleting a paragraph that is there: a paragraph restyled
as a heading in Word, its words mostly its own; a paragraph the heading before it was
joined into, which keeps the heading's style and is refused as a join - known by that
heading gone from the document and its text turned up in the block, as a join is known
anywhere, since the paragraph may have been reworded in the same round; and a paragraph
sent with the role it has, such as a note the source styles as a caption.

The checks that came out of the review rounds guard the tracked path as well:

- A paragraph that arrived with Track Changes on vouches for nothing beside it. The split
  check looks for new text beside a changed paragraph, and a moved paragraph pasted between
  the halves of a split, carrying its identifier, stood where the second half had. It
  vouches for nothing whatever it still holds: with its moved text deleted, or replaced by a
  symbol with no text, it was looked past as an empty line is, and the split merged as its
  first half. Only an arrived line that holds nothing, and carries no identifier or only
  those of paragraphs sent with no text - a `&nbsp;` or `<br>` spacer, or a line holding only
  maths or a picture - is looked past, as the empty line it is, and what lies beyond it
  decides. Enter pressed on a spacer reads as arrived, and treated as a paragraph that
  vouches for nothing it had the rewording beside it refused. A spacer and the paragraph
  under it cut together and pasted between the halves of a split are one move to Word, and
  treated as a neighbour, the spacer vouched for the split; looked past, the moved paragraph
  beyond it does not.
- Text on a line sent empty is new text. Delete pressed at the end of a split's second half
  takes in the spacer line under it, and the second half then carries the spacer's
  identifier: as a paragraph with an identifier, it vouched for the split, and the paragraph
  was merged as its first half, on `main` too. The cost: a rewording beside a spacer line
  that anything was typed on, or that an untracked deletion left its identifier on, is
  refused as a split with it, where `main` refused only the spacer line. With the neighbour
  shortened, that cannot be told from the join.
- A paragraph is refused when new body text without an identifier is made mostly of words
  it lost: four of them at least, in order. A split with a paragraph cut in between
  without Track Changes shows nothing else: Word keeps the identifier of every paragraph but
  the first of a cut, so the pasted paragraph stood beside the first half as if nothing had
  moved, and the first line of the cut, a spacer or an equation, landed without one. A
  sentence cut out and pasted as a paragraph of its own is the same loss. A heading, a
  caption or a reference entry is not weighed: Word gives a split's second half the body
  style, and a heading added in the same round, sharing "of hepatic injury" with a
  rewording that dropped it, had that rewording refused. Three words are never enough:
  "of" and "the" are often two of them. Words are compared as written, so a four-word
  second half that gained a capital, as a sentence of its own, is one word short: compared
  in any case, a body line "Reports of hepatic injury" refused the same rewording.
- A move is not applied in a section that gained text the document as sent did not have
  (a split's second half, a new paragraph, an edited heading or caption, which the report
  quotes), or that holds an identifier on text that is not its own: where its paragraphs now
  stand cannot be read with certainty. A paragraph moved in from another section standing
  beside the new text does not hide which section that is.
- A rewording that holds the whole of another paragraph is refused, and so is one that
  gained most of the words of a paragraph gone from its place, and an identifier on text
  that reads exactly as another paragraph, a heading or a caption did.
- The paragraph gone from its place is weighed as it printed at the build, not as the fresh
  build prints it, and every paragraph the document was sent with counts, compared or not,
  that did not come back with text of its own. Word 16 does not delete a cut paragraph's
  identifier with its text: it goes in front of the next paragraph's own, or stays on the
  line the cut emptied. Taken for the paragraph having come back, a paragraph cut and pasted
  onto the end of another was never looked for there, and the one it went into merged
  holding it, when the `.md` had reworded it since, or beside a paragraph it had reworded,
  which the identifier's block then read as a join with. So each identifier is read with
  the text it holds, from its bookmark to the next one's (`merge._held`, from
  `docxtext.Block.at`): Word keeps a joined paragraph's bookmark where its text began, and
  one left in front of another's holds nothing. A paragraph whose text is known came back
  where its identifier holds that text; one whose text is not known, where its identifier
  holds text that does not read exactly as another paragraph or a heading as the fresh build
  prints them (`merge._came_back_whole`). Read by the block instead, a paragraph deleted,
  joined or moved in front of one the author had reworded left two identifiers on text
  neither could be told to hold, the reworded one, standing there untouched, counted as gone,
  and every rewording that gained five words or a digit was refused. Where a bookmark's
  place is not known, as for one Word's tracked changes carried from another paragraph, only
  a paragraph whose text is known, and in the block, came back there. An identifier on a list
  item or a block quotation is taken off, as one on a heading is (`merge._off_headings`):
  the build gives neither one, and a lead-in sentence cut from before a list left its
  identifier on the first item, which, edited, merged over the lead-in. So is one on any
  other kind of block the build gives no identifier, read from the fresh build and not
  listed: the term of a tight definition list, a div with a style of its own, a code block.
  A block's kind is its style's name and what its numbering draws (`docxtext.Block.style`),
  never an id: Word 16 saved pandoc's `BodyText` as `a0` and its numberings 1000 and 1001
  as 1 and 2. An identifier stays on a block of such a kind only where that is the kind its
  own paragraph was built as. The second paragraph of a list item has an identifier and is
  numbered with no marker; kept on the item after it because some identified paragraph
  was numbered too, the item was written over it.
  Weighed as printed now, a paragraph that is only a value, printing 4000 at the build and
  re-run to 4100 since, cut and pasted onto the end of another, was nowhere in the words that
  one gained, and "...dates. 4000" merged, a number typed beside the binding that prints it;
  joined into "None." above it, "None. 4000" read as no join and merged the same way.
  Weighing only the paragraphs compared, a paragraph the `.md` reworded since the build,
  pasted into another, merged there with its old words, and the source had them twice. So
  in a document built from other inputs only a paragraph's words that touch none of its
  bindings and citations are taken as sent (`merge._as_sent`), and it is weighed as the
  fresh build prints it too, as before; either reading refuses. A word with a value in it
  is not taken: kept apart, the full stop in "4000." and the dash in "2.89–5.12" were words
  of their own, found nowhere among the words that came back, and a paragraph of values read
  as known. One that is not compared is read from a paragraph whose source reads now as its
  did then (`roundtrip.Numbering.same_text`). Where nothing it said is known - values alone,
  or a paragraph the `.md` changed or dropped - a rewording that gained five words in a row,
  or a word with a digit in it, is refused, since those words could be it; and a paragraph
  whose next as sent is such a one and did not come back is refused, as a join cannot be
  weighed. Five is the floor a paragraph pasted whole is looked for from. Refusing any
  rewording that gained a word held back every ordinary edit in the document once Word
  deleted a paragraph the author had also changed. A copy is looked for in the paragraphs as
  they came back too.
- A move is not applied in a section with a paragraph that is not compared standing between
  two of its paragraphs as returned. Such a paragraph has no slot, and stands between
  sections in the source; standing inside one in Word, a move passed it, and filling the
  slots put the moved paragraph on its other side: the author reworded Papa, the co-author
  moved Bravo above it, and Bravo was written below Papa.

A fourth round, on the tracked path alone, found the display-maths move above, the hidden
section, and a paragraph pasted onto the end of another merged with it while the report
advised keeping the vanished original: the text in the source twice. Each is refused now.
A document built before this change still asks Word not to record moves, and `import` says
so when one comes back, rather than naming a version the author has no way to check.

`tests/test_roundtrip.py` builds each case from the markup Word wrote, with a helper whose
documents read the same as Word's own saved files, checked block by block. The pattern is
the one this file keeps finding: the tests simulated what the code assumed an editor does,
not what the editor does.
