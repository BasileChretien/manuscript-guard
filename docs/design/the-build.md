# The build

The .docx is regenerated from Markdown every time and never edited or patched. That is what
makes a stale number impossible rather than merely unlikely: nothing is ever carried across
by hand, so there is nothing to forget.

Two modes, and the choice is a fact about the machine rather than a preference:

- **live** — pandoc with Better BibTeX's `zotero.lua`, which queries the running Zotero and
  writes real `ADDIN ZOTERO_ITEM CSL_CITATION` fields that Word's Zotero plugin adopts.
  Verified end to end: both bracketed `[@key]` and narrative `@key` produce fields, the
  latter only once `author-in-text: true` is set in the generated front matter, which is
  the second of the two chores the first pipeline test uncovered.
- **offline** — pandoc `--citeproc` against a committed `literature/references.bib` and a
  CSL style. Citations become formatted text rather than live fields. This is what a
  co-author without Zotero gets, and what CI builds with, and it is why the `.bib` is
  committed rather than exported on demand. `manuscript-guard sync-bib` rewrites the `.bib`
  from Zotero, containing exactly the keys the manuscript cites.

`zotero.lua` is fetched and cached under `build/.cache/` rather than vendored: it belongs to
Better BibTeX and tracks its behaviour, so a pinned copy would go stale.

After a live build the document is reopened and its Zotero fields counted, because the
filter fails quietly when Zotero is closed — the result looks fine until someone clicks
Refresh in Word and every citation vanishes.
The count is said with what a reader of that document sees: until Zotero refreshes the
fields in Word, placeholders for the citations and for the reference list. The build says to
build with `--offline` for anyone without Zotero (athlete-leakage-study A8: a live build went
to a co-author and showed "{Bibliography: in Word, open the Zotero tab and click Refresh}").
It writes no second copy: the author chooses which one to send.

CI installs the pandoc version pinned as `MANUSCRIPT_GUARD_REQUIRE_PANDOC` in
`.github/workflows/ci.yml`, and with that variable set the test suite refuses to start
unless that pandoc is on PATH. Until it did, no test job had pandoc: every test that needs
it skipped on every job, and none failed for want of it.

**Tables are emitted, not written.** `em.table(...)` puts a table in the results fragment,
`{{table.key}}` places it, and the build renders a pipe table. A hand-typed table is the
most reliable place for a stale number to survive: long, dull to re-read, never diffed. An
emitted table nothing places is a coverage failure, exactly like an unquoted value.

**Figures are placed, captions are prose.** `{{figure.key}}` resolves to the rendered file,
preferring raster or PDF over SVG because Word's SVG support is uneven and a journal's
production system is worse. The caption stays in the manuscript as ordinary prose, so it is
checked like prose and can carry bindings.

**A line of dashes opens no block.** Below the front matter, pandoc may read a line of
dashes with a line directly under it as the start of YAML metadata, when the lines under it
are a mapping, or of a table, and prints no heading from either. YAML there is merged over
the build's header with the later value winning, so a `title:` in it replaced paper.yaml's
on the title page; and the gates, reading prose, took the closing rule for a setext
underline, so `note: |` over an indented `Methods`, or `Methods` alone in a one-cell table,
under `## Results` headed the paragraph after, and `p < 0.001` in it passed as the alpha
chosen in advance. Both of pandoc's readers were modelled in the heading scan first, along
with what the build's bookmarks do to them, and two rounds of review each found the model
and the build printing different headings, the second round's worst caused by the first
round's fix. So the shape is refused instead (`rule-opens-a-block`), by `check` and by the
build.

The refusal first exempted the underline of a setext heading, and that exemption was a model
of its own. Four reviews each found titles the heading scan took and pandoc did not: a div's
fence, an HTML tag, LaTeX, a table's row, indented code, and a line continuing a paragraph,
a quotation or a list item (the first); a comment on the line above, which pandoc reads as
no break (the second); a table placeholder with spaces in its braces or after other text
(the third); and a comment after the underline, a comment whose last line looks like a
heading, a listing pandoc does not make, and an `===` underline pandoc does not read above
the title (the fourth, with four false passes through `check` and the build). The fourth
also found the rule's other side open: `# Methods` or a quotation over `---` and a blank
line is a setext heading to pandoc, made before the `#` heading or the quotation. So a line
of dashes now passes only between blank lines, where pandoc reads nothing but a thematic
break, and a heading is written with `#`. Nothing in `example/`, the scaffold or the skills
underlines a heading with dashes; `===` has no dashes to misread and is untouched. A line in
code, a comment or the front matter is not read, and a comment that closes on the line is
taken off in front of it, as pandoc reads on from its `-->`. The fifth review found pandoc
starting a block partway along a line, behind an HTML tag or comment, a TeX command, or a
list, definition or footnote marker, and reading the dashes after it as YAML; dashes ending
a line that opens with any run of such markers, block-level HTML tags (pandoc's list, and
the tags it takes for a block or inline as it finds them), comments, processing
instructions, or TeX commands with their groups, are refused wherever they stand, outside a
quotation, and so is the same after a comment that closes on the line. Three dashes at
least: two are an en dash, and a list item that is one opens nothing. Inline markup,
`m<sup>2</sup> ---` or `[drug]{.smallcaps} --`, starts no block and is prose (the sixth and
seventh reviews). The eighth found four more of pandoc's block tags (`applet`, `area`,
`frameset`, `isindex`), and the pattern reading one line more ways than one: a roman
numeral that was a letter too, a comment running on across later ones, a TeX command's
name stopping at any letter, and an optional argument that was a footnote's marker, so a
line of a few hundred markers took minutes. Each now reads a line one way, and the dashes
are split off from the end of the line before the rest is matched. The eighth round's fix
took every `[^` after a command for a footnote's marker, and the ninth found pandoc taking
`\newpage[^1]` whole, the YAML under it read. A bracket is a command's argument before its
groups, colon or not: `\newpage[^1]: ---` is the command and then text, no footnote's
marker. After a group a bracket is text, and `\vspace{1em}[^x] ---` opens no block; the
review of #65's fix-only round found it refused, and it passes now.

**The build asks pandoc.** Every shape in those refusals was found by a review, a round at a
time, and the fifth still found five that put another title on the title page, and shapes
no refusal of a single file can see: a comment the heading scan misreads, and a comment or
a fence carried from one file into the next. So before it writes the document, the build
reads it with pandoc (`build/reading.py`) and refuses (`MisreadError`, exit 1) when the
metadata of the whole text differs from that of the build's header alone, or when the
headings pandoc makes differ from those the gates read in the sources. Nothing there lists
shapes, so most shapes nobody has found yet are caught too. Each heading the gates read is
paired with the one at the same index in the same file with its values put in, and
compared by that title, so `{{results.dose}}mg` reads as `50mg`; a file whose headings
change in number or level when its values go in is refused (see Known gaps for values
that move one). A placeholder used to match any text instead, and the eighth review
found a title that was only a placeholder matching whatever heading pandoc made at its
level, so two misreads that cancelled passed. The titles are read by pandoc as well, each a
numbered paragraph of its own behind a lead made new each build: compared as written,
`$\beta_{1}$`, `HbA~1c~`, `&amp;`, a comment or a footnote in a title split into other words
than pandoc's, and the sixth review found each refused. One pandoc makes no paragraph of,
block HTML in it, is compared in its own words, where the seventh review found it switching
the check off for every heading of the document. Raw markup and footnotes print no words in
a heading. A heading in a quotation, a note or a figure is left out on both sides, the
gates reading none there by design; one in a list, a definition or a table is the
document's, and the seventh round's leaving those out too passed `1. # Results` with a
claim under it, which the gates read under the heading before (the eighth). Such a heading
matches none the gates read, and always refuses: the ninth review found `- # Methods`
standing in for a `# Methods` the gates misread straight under a line of text, the claim
between passing under the wrong heading. The header's metadata is read on its own: read
with the titles and the definitions they refer to, a footnote's definition holding a YAML
block set a title there too, and the whole text matched it (the eighth). The definitions
are copied from the text the gates do not take for code or a comment (`scannable`), and
when the header or the titles cannot be read on their own while the document can, the
build refuses (see Known gaps for a definition in a `<pre>`): the
ninth review found a commented-out footnote holding broken YAML failing that run, which
switched the check off. The lists are aligned, so a refusal names the heading, with the
file and line of one the gates read. Pandoc's reading is walked without recursion, and a
document nested too deep for Python's JSON reader, two thousand divs, is refused.

It costs two more runs of pandoc's reader a document, three with listings, and one on the
header, kept for the next document with the same header. It guards the document, not
`check`: a source the build refuses can still pass `check`, and a number a misread hides
from G2 without touching
metadata, headings or listings is not compared. A refused build removes the document the last one
left in build/, which is not this source's, so that it is not sent or packed; a refused
supplement fails `build` and `submit` like the paper, and `submit --document` refuses a pack
missing either, taking the supplement beside the document, or else the one in build/. A
supplement that does not build for another reason, open in Word for instance, is said by
`build`, which goes on, since the paper is what the author was making; and it stops `submit`
and the preprint `deposit`, which would send an earlier one, or none, as this text's. `submit`
refuses a document inside build/submission/ too, which the new pack replaces: the ninth
review found `--document build/submission/manuscript.docx` deleted before it was copied. Two
builds go without asking: `import`'s, since the document it rebuilds has already been sent,
and refusing there stranded it with the co-author holding it; and the annotated copy, marked
up for the author to read, whose marks the annotator has pandoc check as it makes them
(#76).

**The header comes from `paper.yaml`, and a manuscript's front matter prints nothing.** The
build strips every source file's YAML block and writes a header of its own with the title,
short title and keywords from `paper.yaml`. A `title:` in the manuscript is compared with
that one and a disagreement warned about (`two-titles`): by `check` at every stage, and by
`build` and `submit` before the document is made. It is read there as YAML reads it, and
the two are compared with their spaces and line breaks folded. An `abstract:` there is
refused,
by G2 and by the build alike (`front-matter-abstract`), as a block pandoc cannot read is
(`front-matter-unreadable`), and a subtitle, a summary, keywords or a short title there,
which pandoc could print and the build prints from nowhere, is a warning of both
(`front-matter-unprinted`). G2 reads the abstract, because pandoc prints one, and until 2026-09-26
the build dropped it without a word: the abstract was checked, then left out of the
document, and the word count, which follows the build, let a journal's abstract limit pass
on 0 words. It is refused rather than printed because everything else here already finds
an abstract by its heading: the word count, G4's structured-abstract headings, and the
paragraph identifiers the Word import maps edits back with. Printed from the header, each
would have needed a second place to look, and a co-author's edit to it in Word would have
had no source paragraph to go back to.

The abstract is found by reading the block as pandoc does, with the loader that decides
the block is front matter, and not with G2's reader, which finds a value by its key line.
Read G2's way, a quoted key (`"abstract":`), a quoted value opened on the key's line and
continued below it, or a flow mapping passed `check` and was dropped by the build, though
pandoc prints each of them; and `abstract: null` or `abstract: # to do` was refused,
though pandoc prints nothing for either. Merge keys are followed, because pandoc honours
them: an abstract merged in with `<<: *base` prints. A key is known by its text, as pandoc
knows it, so `"<<": *base` merges too, although PyYAML tags only a plain `<<` as a merge.
Each mapping is visited once, since a chain of mappings each merging the one before it
twice doubles the work of expanding them with each line, and 614 bytes of such front
matter once held `check` for 38 seconds. An abstract pandoc reads as empty is let through,
and so is a key named `abstract` inside another mapping, which pandoc does not take for
the abstract. Any other value, a number or `yes`, is refused rather than guessed about.
PyYAML's composer and pandoc 3.9 were compared on each of these spellings, and on a
duplicated key, where both keep the last.

## A document built offline is made with nothing fetched

pandoc asks the web by itself for two things: a picture named by a web address, where it writes a
Word file, and the style that a dependent citation style names, where it formats the citations and
finds no copy. So `build --offline` could reach the network, which its name denies and which a
front end had to say to the person (#1245).

- **Both are refused, and the build says what to do** (Basile, 2026-12-27). A picture: save it in
  the project and name it there, as for one on another computer. A style's parent: save it beside
  the style, under the name pandoc looks for. A document made without the picture, with a warning,
  could still be sent on with a figure missing. One made in pandoc's default style would not be in
  the style the person asked for by name.
- **They are refused before pandoc runs**, from pandoc's own reading of the text and from the
  places it looks for a style, so that the last Word file is left as it was. The text of a box that
  goes to a file of its own is read so too, before the paper is written. A supplement refused so is
  one that did not build, as for any other reason: `build` makes the paper and says it, and
  `submit` stops.
- **What those two do not see, pandoc is kept from asking for.** A bibliography's entry can place a
  picture, and an annotated copy's text can name a style in its metadata. The run is given an
  `http_proxy` that is no address: pandoc reads it before it opens a connection, stops there, and
  quotes it in what it prints, by which the build knows the refusal. `--sandbox`, pandoc's own
  option, was measured and is not the way: citeproc is a filter, which it does not limit, so the
  style was fetched all the same, and it hid the paper's own pictures from the Word writer.
- **It holds for each document built offline**: by `build --offline` and `submit --offline`, by
  either where a work is cited by its identifier, by `--latex`, by the preprint bundle of `deposit`
  and `sign`, by `references --comments` and `review --suggestions`, and for the paper in the
  co-authors' pages (`checker build`, `set stage`). A live build still fetches a picture, a box's
  too, and so does `import`, which compares the document that came back with one built again:
  without its picture a paragraph would read as changed.
- **With `--latex` it is TeX that stops at a picture on the web.** pandoc opens no picture to write
  LaTeX, so the build does not refuse one by name before it writes. TeX looks for a file of that
  name, finds none, and the build stops with the address ("LaTeX found no file"), with `--offline`
  or without.

## A Word file someone changed is kept

A co-author's sentence typed in `build/manuscript.docx` and saved was gone at the next build,
exit 0, with no word of it. A build now copies a file changed since it was built to a name of
its own before it writes over it or takes it away, says so with the `import` that reads the
copy, and goes on (Basile, 2026-12-25; the choice was between that and a build that stops until
the author decides). `build/kept.py` does it, for every Word file a build writes, and for the
two documents an author is asked to answer in Word, a round's suggestions and the reference
proposals, when their commands write them again.

The file is copied, and not renamed, so that at no moment is there neither: a build that stops
half way leaves the file as it was with a copy beside it, and the next build finds that copy by
its bytes and makes no second. A copy that cannot be made stops the build before that file is
written over. A build refused before it writes makes no copy, unless it takes away a file that
is out of date, as a marked-up copy or a paper pandoc misreads, and someone had changed it.

Changed is told from the file's bytes. The SHA-256 of what each build wrote is recorded in
`build/.cache/word-files.json` after the last step that touches the file, and not in
`.source.sha256`, which says which source a document was built from and answers another
question. While a build writes a file its entry says so, and one stopped there is not taken for
an edit: the next build says that it cannot tell. A refresh of the citations by Zotero changes
the bytes, so it counts as a change; to spare it would be to read the document and judge which
changes matter, and a wrong answer loses a sentence.

A file with no entry, built by an older version, is kept too, and the build says that it cannot
tell. One sign spares it. The last step of a build of the paper or its supplement adds one
member to the archive pandoc wrote, marked otherwise than pandoc marks its own. Word and
LibreOffice write the archive whole when they save, every member marked alike (Word 16 and
LibreOffice, looked at), so a file that still shows the difference was never saved.

Outside Windows nothing holds a document that Word has open. One saved after pandoc wrote it and
before the build is done with it stops the build, and is left as it was saved: it holds the old
text with the edit in it, so it is not to be stamped as current. The next build keeps it.

The sentence names `import --force` where the sources have changed since the file was built,
which is most often why there is a build: `import` refuses the copy without it.
