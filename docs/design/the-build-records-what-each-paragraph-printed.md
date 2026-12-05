# The build records what each paragraph printed

`import` compares the returned document with a fresh build of the source. That is what the
co-author had only while the source and its results stand as they did, and the author goes
on working while a draft is out. Three reviews in a row found the same thing under
different names: what a paragraph deleted in Word had said, once the `.md` changed it;
what a value printed before the analysis was re-run; which caption stood under a sentence.
Each was guessed at, by a rule that refused too much (#116's five words or a digit, which
held back five of twenty ordinary sessions) or wrote the wrong thing (a caption over the
sentence above it, #120). The record written in #56 and #93 keeps hashes of the source,
which say whether a paragraph changed and never what it said.

So the build writes down what it printed. After pandoc has made a document, the build reads
it as `import` will read it when it comes back (`docxtext.blocks`) and writes every block,
in order, to `build/records/<name>.json` (`roundtrip.write_printed`):

- a paragraph with its identifier, its text as printed, values and citations as they
  print, and its kind (`Block.style`, `Block.role`);
- a heading, caption, list item, quotation or any other text without an identifier, the
  same way without one;
- a table, a figure or a displayed equation as a marker with no text, and the digest that
  tells it from the others of its kind (`Block.key`), so that the import can say whether
  it is still there;
- the source stamp of the build, so that the record serves no document built from other
  sources, and which of the build's two documents it describes, the paper or the
  supplement, since both carry the same stamp.

The name is the SHA-256 of the file's bytes, and the document carries that name in one
property (`manuscript-guard-printed`) and none of the text. `import` uses a record only if
the file's bytes hash to the name the document carries, its stamp is the document's, it
describes the document being imported, and it has the shape a build writes
(`roundtrip.read_printed`). The name comes from a returned document, which anyone may have
written, so only 64 hexadecimal digits are taken for one; and bytes that hash to that name
say they are the file named, not that a build wrote it. A record written by hand with a
list for an identifier ended the import in a traceback, and the supplement's record passed
for the paper's. So every value must be of the type written, with nothing there that is not
written, and anything else is not this document's record: the import says so and goes on
without it.

**Where it lives, and why not in the document.** The first plan was to put the text beside
the hashes, in the document's properties. Measured on `example/`, whose main text is 751
words in 32 blocks: the text as JSON is 6.5 kB, a hash for each word 4.3 kB, a hash for
each run of five words 5.2 kB. Shingles are no smaller than the text and cannot answer what
is asked: "most of its words, in order" is counted over words, and "reads exactly as" needs
the text. A hash for each word is undone with a dictionary. That left the text, and text
in a document's properties stays there through everything a co-author deletes before
sending the file on. So the record is a file beside the build and the document names it.
It is the paper's own text and nothing else, it is on the disk that already holds the
source and `build/manuscript.md`, and `init` puts `build/` in `.gitignore`, so it is not
committed and not sent. The supplement's record is its own file (2.1 kB on the example).

**What that costs.** The record is on the machine that built the document. Imported
anywhere else, or after `build/` was cleaned, the document is read by the rules it was
read by before, and the import says so in one line that names the file it looked for. A
build never removes a record: a document sent last week must still import exactly after
ten rebuilds. A build that prints the same text names the same record, so the folder grows
by one small file for each build that printed something new, a few kilobytes each. They
are safe to delete; a document whose record is deleted is one built before the record.
`import` builds the source twice to compare with, into a scratch folder, and records
neither. A record already there is left alone only where it holds the bytes it is named
for: one cut short is written again by the next build of the same text. Each writer writes
under a temporary name of its own and renames it into place, so two builds at once do not
meet on one file. A build that cannot write the record still makes the document, warns
(`record-not-written`), and has the document name the record all the same, so that its
import says which file it looked for and did not find.

**What the import reads from it** (`merge.plan_import`, `printed`):

- What every paragraph the document was sent with said, compared or not, re-run since or
  not. A paragraph gone from its place is looked for by those words and no others, so
  #116's five-word rule is not asked, and a paragraph printing a re-run value is no longer
  taken for one that gained a number (`_took_vanished`, `_swallowed`, counted from what the
  paragraph printed and not from the fresh build).
- Whether an identifier came back on its own paragraph (`_came_back_whole`): it holds what
  the paragraph printed, or it does not. A sentence typed where a cut paragraph stood, or
  after its identifier once Backspace had joined the emptied line onto the paragraph
  before, is not that paragraph, and the paste of its old text elsewhere is refused.
- What stood beside each paragraph (`_gone_beside`, `_off_as_sent`), read with where the
  identifier's bookmark sits in its block (`docxtext.Block.at`). Word puts what is typed or
  pasted at a bookmark after it, so the text in front of an identifier is never its
  paragraph's. Each place below was made in Word 16 over COM before it was written down.
  - *Behind other text.* The paragraph's text deleted and Backspace pressed on the emptied
    line, its identifier is at the end of the block above. Holding no text there, the
    paragraph is gone, whatever was done to that block. Holding text ("Funding", three
    Backspaces and "ers" leaves "Fund", the bookmark, "ers"), that text was typed after the
    join, or is the paragraph's with the block above run into it and edited. No reading of
    it is one paragraph reworded, so nothing is written: the join is reported where the
    block above came back whole (`_took_in`), and the paragraph is refused otherwise.
  - *At the start of its block.* The block is the paragraph, or text without an identifier
    that stood beside it and is gone as it was. Under it: deleted, a paragraph leaves its
    identifier on the block after its own, past any table, figure or equation deleted with
    it. Above it: its line joined up and the block above selected whole and typed over, the
    bookmark is in front of what was typed. Where one of these is gone,
    the kind and the words decide, and what they cannot decide is refused and not reported
    deleted: the caption under a deleted sentence that reads like it, a block of the
    paragraph's own kind reworded past most of its words. A block of another kind than the
    paragraph's that does not read like it is weighed against text of that kind gone from
    anywhere in the document too: a heading cut and pasted onto the line the paragraph's
    text was deleted from, and retitled there, is that heading, as main reads it by its
    style.
  - *At the start of its block, with nothing beside the paragraph gone.* The block is the
    paragraph, or a new block typed where its identifier slid: the paragraph deleted whole,
    then a heading typed in front of the next one, which goes after the bookmark and takes
    that heading's style. Nothing the document was sent with is gone, and it is byte for
    byte the paragraph given a heading's style and rewritten. One reading has to give, and
    the one that writes a heading's text over a deleted paragraph gives: the block is read
    as `main` reads it (`_off_headings`). Of a kind the build gives no identifier, and not
    reading like the paragraph, it is not the paragraph, which is reported deleted. So a
    paragraph restyled as a heading, a list item or a quotation and rewritten past most of
    its words is reported deleted with the record as without it. Of the paragraph's own
    kind, or reading like the paragraph, it is the paragraph.

  The first version read only the text under a paragraph, up to the next table, figure or
  equation, and took a block for the paragraph where nothing there was gone. Round 1 of
  #121's review joined an emptied line up to the heading above and retitled it: "Funders"
  was written over "This work received no funding.", which main reports deleted. Round 2
  deleted "Reporting follows the checklist..." and typed "Reporting" as a new heading in
  front of "Results": with nothing gone, "there is nothing else for it to be" made the new
  heading the paragraph, and the source line became `Reporting`.
- A block refused because it cannot be told from its paragraph is no new text beside the
  paragraphs around it: a rewording in the one before it or after it merges, as on main.

A document without the record keeps every rule it had (`_off_headings`, `_as_sent`,
`_took_unknown`). `tests/test_ordinary_sessions.py` holds the sessions the reviews of #116,
#119 and #120 measured against main, 102 of them, so that the next change is measured by
the suite and not by a script in a scratch folder. With the record, six of them merge
something main held back and none holds back anything main merged; without it, all 102
read as on main. (Four more merged at first, each a paragraph given a heading's, a list
item's, a quotation's or a term's properties and rewritten. They are the same bytes as the
new heading of round 2 above, and are held back again, as on main.)

That was true of the 102 and said without that limit. None of their four papers has a block
of a paragraph's own kind, and none joins an emptied line up, so they could see neither the
refusal the record adds nor the heading written over a paragraph. Round 1 of #121's review
added a fifth paper, with a line block, the text after a displayed equation and a div with
no style, each between two paragraphs, and 23 sessions. Of the 125, with the record: six
merge something main held back; four hold back a rewording main merges, each a paragraph
rewritten past most of its words beside a block of its own kind deleted in the same round
(see Known gaps); four write nothing where main writes a block's text over a deleted
paragraph; and 111 read as on main. Under the first version of this change, ten of the 23
failed.
