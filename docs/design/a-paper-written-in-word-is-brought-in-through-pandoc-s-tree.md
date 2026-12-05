# A paper written in Word is brought in through pandoc's tree

The route the skills gave for moving a Word paper into a project was `pandoc paper.docx -t
markdown`. Tried on fifteen openly licensed Word papers (2026-10-23), it wrote tables of
seven as multiline tables, whose lines of dashes `check` refuses at every stage
(`rule-opens-a-block`), so those seven failed whole, and those of four more as grid tables; and each title page landed in the
text, names, affiliations and all. `init --from paper.docx` (Basile's choice, 2026-10-23)
has pandoc read the document into its JSON tree, with tracked changes accepted, changes
three things in the tree (`from_word.py`), and has pandoc write the rest as it would.

**Tables.** A table whose cells hold only paragraphs, line blocks, headings or quotations of
those is rewritten so that pandoc writes it as a pipe table: each cell's paragraphs and line
breaks joined with spaces, inside emphasis too but not inside a note; every column's width
left to its cells; a merged cell's text in its first row and column, the cells it covered
left empty; a second header row and the footer's rows made rows of the body. No text is
added or left out. Simple and multiline tables are switched off in the writer, so that a
table of one-line cells is a pipe table and any other a grid table, and the line is made
long enough that a table of more than nine columns is not written as raw HTML, which
pandoc's default of 72 columns did. Nothing else is padded to that line: every table's
widths are left to its cells, the text's and one in a cell or in the title page set aside
too, and a rule is pandoc's own, its line of 100,000 hyphens cut to 72 once it is written.
Only a line of exactly that many is cut, and none in a paper whose text holds a run as long:
a code block's line is written as it is, and a looser cut shortened one (round 4 of #732).
Known gaps has both limits. A table that
kept its Word columns' widths was spread over all 100,000 columns and a rule was 100,000
hyphens, so 22,000 characters of text came to 5.2 MB of Markdown and the audit timed out (the
robustness sweep of 2026-11-21). A rule written as raw Markdown instead stood on the line
under a plain paragraph or another rule, or over a plain paragraph, and read back as a
heading or a table (rounds 1 to 3 of #732): pandoc spaces its own rule from what is about
it. A table with anything else in a cell, a list, a table
or code, is left a grid table and named in what `init` prints. `check` reads a grid table's
rows as a table's (a line that starts with a pipe), and the audit does not read its cells.
The tree, not a Lua filter: the change is a function of pandoc's tree and is tested on trees
built by hand, without pandoc.

**Pictures** go to `manuscript/media/`, and each image points there from the project's root,
where the build runs pandoc. A picture pandoc saves elsewhere than its `media/` folder keeps
the rest of its path under `manuscript/media/`, so that no image points into the temporary
folder pandoc saved it in, which is deleted once the paper is read; an image pointing at a web
address is left as it is. Not `figures/`: every file there is taken for a figure an
analysis rendered, and a picture from Word would be reported as one with no text layer and
no review.

**The title page.** pandoc reads Word's Title, Subtitle, Author, Date and Abstract styles as
the document's metadata, and nothing else is taken as a title or a name: no line is judged
by its capitals or its place. The title goes to `paper.yaml` (where `--title` gives none),
as plain text. A Title paragraph that holds what plain text loses, a note, a superscript, a
link or a picture, goes into the comment as well, as it does when `--title` gives the title:
a note on the title is where a paper often names its funder or its corresponding author, and
taken as plain text it was written nowhere. A superscript at the title's end made of digits
or the usual signs (`*`, `†`, `‡`, `§`, `¶`, `‖`, `#`), several with commas between, is the mark of such a
note and is left out of the plain title, which kept its text and read "a fall1"; it stays in
the comment with the title, and `init` names it. A superscript inside the title, or of
anything else, "CD4^+^ T cells" or "Na^+^", is the title's. A unit's power at the end, "per
m^2^", is taken for a mark too, and named, for the author to put back. Each Author paragraph that is one name goes to `authors.yaml`, in a comment
over an entry whose given and family names are left empty, since which part is the family
name cannot be read from the name; one holding a comma, a semicolon, "and", a digit, a
superscript or a link is several names or carries a mark, and goes to the comment. The
abstract becomes `# Abstract`. pandoc puts the Abstract style in the metadata only when it
follows the Title, Author and Date paragraphs, and its own writer puts an "Abstract" title
paragraph in between, so an abstract is often read as text instead. What stands before the
first heading, with the metadata no file takes, is set aside in one HTML comment at the top
of `main.md`, where no gate reads it and the build prints nothing of it; a `-->` in it, which
pandoc leaves in code, is written `--&gt;`.

Before the first heading is not always a title page. Of the fifteen papers, six had no
paragraph in a heading style, one's first heading was an entry of its reference list, after
10,106 words, one's was an empty paragraph near the end, and one's an APA paper's "Method"
after its introduction (2,064 words). Set aside, each of those would have hidden the paper
from every gate. So the run is set aside only up to 600 words, which a title, a long author
list and a 300-word abstract stay under; the two title pages among the fifteen held 18 and
375 words. A longer run stays in the text, as does everything in a paper with no heading.

**Over nothing.** `init` keeps a file that is already there, and so would have kept a
`paper.yaml` or an `authors.yaml` while saying it wrote the Word paper's title and names into
them. `init --from` refuses before reading the paper where a manuscript is there. Once it has
read the paper, it refuses where `paper.yaml` is there and the Word title would go into it
(no `--title` given), and where `authors.yaml` is there and the paper's Author paragraphs
name someone; where nothing from the paper would go into the file, it keeps the file, as
plain `init` does. It refuses as well where a picture cannot be written: something already
at its path, a file where the project or one of its folders goes, or two pictures whose
paths differ only by case, which Windows and macOS take for one file. The pictures are
written after the rest of the project, and an error then left half a project. Each refusal
makes nothing.

Measured on the fifteen: the seven that failed now pass `check` at the stage `init` sets,
with 39 tables written as pipe tables and 2 left as grid tables (a numbered list in a cell,
and a layout table holding two others); five titles came from a Title paragraph, one of
them the journal's name; no
paper's Author style was used, three having put their authors in the Subtitle style; two
title pages were set aside, and three runs before the first heading were left in the text.
The three `.doc` papers are refused, with "save it as .docx".
