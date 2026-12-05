# A fence is a line pandoc reads as one

The fence reader split lines with Python's `splitlines`, which also breaks at a vertical
tab, a form feed, U+001C to U+001E, U+0085, U+2028 and U+2029, and it took a closing
fence's surroundings off with `str.strip`, which removes every Unicode space. Pandoc breaks
a line at a newline alone and deletes a carriage return wherever it stands, so `found\rit.`
prints as `foundit.`. So `We found it.`, a form feed and three backticks opened a listing to
the gates that pandoc never made, and every gate stopped reading at it. A YAML block in
there escaped the `rule-opens-a-block` refusal, and its `title:` replaced paper.yaml's.

Asking pandoc about every fence line turned up more of the same. Pandoc closes a fence on up
to three spaces, the run, and nothing after it but spaces and tabs; a tab or a no-break
space in front, or a no-break space after, makes a line inside the listing, where the gates
closed on it and paired their next fence with the one after it, taking the prose between.
Pandoc opens one on an optional language word and an optional `{attributes}`, then spaces
and tabs, or a raw `{=format}`. A word ends at Haskell's idea of a space, which takes in
the no-break space and U+3000 but not U+0085 or U+2028, and holds no backtick or brace. The
attributes are `#id`, `.class`, `key=value` and `-`, read in that order, the first that
fits kept; a class and a key start with a letter as `str.isalpha` has it, the Unicode
categories of Haskell's `isAlpha`, where `\w` would have taken a superscript digit for one.

That much is read. The rest was modelled once and review found it wrong eight ways, the
worst new: `{r setup}`, an R Markdown chunk header, opens nothing in pandoc, which prints
the chunk as inline code running to its closer; the gates, rejecting the opener as pandoc
does, took the closer for an opener and read to the next chunk, hiding the prose between.
Pandoc also opens a backtick fence under a line of text but not a tilde one or an indented
one, and reads attributes on over lines while none is blank. So a fence is read only in its
plain form, a listing opened at the margin under a blank line, the first line or another
listing's closer, outside any comment or raw block, with its word and attributes on the
opening line, and closed; any other line starting with three backticks or tildes, behind
up to three spaces, behind a list marker, or behind whitespace other than spaces or a
zero-width mark, is refused (`unclear-fence`), by `check` and by the build, and `audit
--strict` fails on one in a Markdown paper. The second
review found why the margin: in a list item pandoc takes the item's indentation off before
it looks for the closer, and closed a listing the gates read on through the prose after it;
and why raw blocks: inside a comment, a `<pre>` or a TeX environment a fence is raw text to
pandoc, which the gates paired with a later one. A comment or raw block is taken as open
from its opening to its closing mark, outside listings, so an arrow `-->` in a Mermaid
listing refuses nothing. A listing a comment holds whole, with no `-->` on its lines, so
that the comment closes after its closer, is the comment's and is not refused: pandoc
prints none of it where it sees the comment, and the gates mask both. The review of the
sixth round's fixes found it refused, and a listing commented out while an author decided
failed `check` and the build, `--skip-checks` too, where #65 built it. The comment is the
gates' reading, which a stray backtick fools, so such a listing must also be one pandoc
reads as the gates do if the comment is not there: opened at the margin, and apart from
the line above, or a backtick fence straight under the `<!--` line, itself apart. Let be in
a list item, behind a comment only the gates saw, it was code to the gates up to the last
closer, ended early for pandoc, and the claim after it printed unread (the second round of
review of those fixes). Let be under any line of text, a backtick fence under a
footnote's line or a longer list item's was taken into the note or the item by pandoc and
ended at an indented closer, with the same result (the third round). Past three spaces pandoc
reads indented code or a list item's listing, and the gates read the lines as text: its
numbers are read, the safe side, but a `<!--` in it is read as a comment's, and hides the
prose after it up to the next `-->`, as the sixth review found (see the comment gap in
Known gaps). Refused on purpose, though pandoc opens them: a fence straight under a
heading, a list item's text, a `:::` line or a comment, and a line of text that opens with
backticks. `tests/test_pandoc_agreement.py` asks pandoc about 128 fenced shapes: the old
reader got 63 wrong; now 120 agree, the 8 that do not are refused, and 65 are refused in
all.

Raw blocks come in more shapes than a refusal can list (a `\newcommand` group, an HTML
attribute over blank lines), so the build compares too (`build/reading.py`, beside the
metadata and the headings): every listing the gates read in the sources must be, where it
stands, a code block pandoc makes, or a raw block for `{=format}`. A line of its own is put
first in each listing of the copy pandoc reads, and must come back once, first in its
block, and each listing is paired in order with the one the gates read in the source files,
at the same index in the same file with its values put in. Its lines must be the lines as
written, each placeholder standing for text within its own line: compared built to built
alone, a value holding a fence ended a listing early and the lines after it printed as
prose (the sixth review). The third review found why position and not lines: a listing the
gates read inside a TeX group, masking the claim after it, passed for a copy of its lines
in an indented block, and a comment holding them did as well, pandoc making every comment a
raw block. The fourth found why that line is made new each build: fixed, it could be typed,
and a copy of it in a listing pandoc did make passed for the one it did not. The sixth
found the line itself changing the reading: a caption over a listing opening with dashes
is a table to pandoc, and a line put first made it a code block, so the metadata and
headings after it went unread. The metadata and headings are read from the text without
the lines, and the reading with them must be that reading once they are taken off. A
listing `check` lets be because a comment holds it whole may come back inside a comment
pandoc reads, once, instead of opening a code block: the comment is the gates' reading of
where comments are, which a stray backtick can fool, and a listing in a comment pandoc does
not see must still be code. Code pandoc makes that the gates read as prose, an indented
listing, is not refused.

In `check`, a comment or raw block closes only on its own mark: a `-->` closed a `<pre>`,
and `\end{center}` a comment. One of the same name opened inside it is counted, as pandoc
counts it, except a `<script>`, which pandoc does not count; and `<?` followed by a letter,
`<?php` or `<?xml`, opens raw text to `?>`, where `<? marks a query` is text (the fifth
review found both refusing listings pandoc makes). Marks in a code span, `<pre-x>`, and
`<!-->` open nothing, and neither does a `<pre>` or `<?php` behind text on its line, though
pandoc does open one there when its closer follows (see Known gaps); a backtick behind a
backslash opens no span, and a line whose backticks do not pair blanks none, its span
perhaps closing on the next. The scans are linear: the widest closer still to come is read
from the end once, so an opener with none is passed over at once, where a run of narrowing
openers each used to read to the end; code spans are paired run by run in one pass, where a
pattern retried from every backtick of a run, and a line of 20,000 took seven seconds; and
every mark on a line is found in one pass, where a raw block's closer and another of its
name were searched for from each mark to the end of the line, and a line of 300,000
characters inside a `<pre>` took eighteen seconds (the fifth).

The manuscript is read with `read_text`, which makes a lone carriage return a newline
before the gates or the build see it; the reader agrees with pandoc either way. The front
matter is split with `splitlines` still, in the masking and in the build's title check, and
that is right: pandoc's YAML breaks a line at U+0085, U+2028 and U+2029 as well, and
refuses the document outright over a vertical tab, a form feed or U+001C.
