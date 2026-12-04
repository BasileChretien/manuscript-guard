# The literature chain is verified, not trusted

Every ledger entry stores the value, the sentence that states it, and the source that
sentence came from. Two of the three are machine-checkable, and checking them verifies the
whole chain from manuscript to published sentence without anyone re-reading the paper:

1. **The quote must appear in the stored source.** If it does not, either the source was
   replaced or the quote was reconstructed from memory — which is how a number no paper
   contains ends up cited to one.
2. **The value must appear in the quote.** A sentence that does not state the number it is
   offered as evidence for is not evidence for it. In practice this catches quoting the
   sentence next to the one wanted.

Both pass a quote that is the value and nothing else: "2.6" is in the source and in itself,
and proves only that those digits are somewhere in the paper. So G7 warns
(`quote-too-short`) where a verified quote holds fewer than four words once the value is taken
out of it, a word being a run between spaces with a letter in it ("COVID-19" is one, "95%"
and "2.1-3.2" are not). The value stays verified.

Chinese, Japanese and Thai put no space between words, and a whole sentence of them was
counted as a word or two, so every quote in them was warned of. In those scripts a word is
counted for every two letters in a row of Han, Hiragana or Katakana and for every four of
Thai, Lao, Khmer or Myanmar, rounded down (`literature.sources.UNSPACED`); a stop of theirs
parts two runs, and a Latin word or a number among them is counted as it is between spaces.
Two, because segmented Chinese averages 1.6 to 1.7 characters a word (the PKU and MSR
corpora of the SIGHAN 2005 bakeoff) and Japanese, whose particles are words of one letter,
is as short; four, because the BEST 2009 corpus of Thai averages 3.6. Each size is rounded
up and each count down (to one word at the least, below), so that a quote of average words
is counted no longer than a reader would count it: a sentence passes, "報告オッズ比2.6"
(three words) and "2.6倍" (one) are still warned of. A quote of long words counts longer
(Known gaps). A run between spaces that holds a letter is still a word at the least, so
Chinese set with spaces around its numbers, "纳入 120 例, ROR 为 2.6", counts four words as
it always did. Lao, Khmer and Myanmar are written as Thai is and were not measured.

Comparison folds the differences that are not differences: curly quotes, dash widths,
ligatures, non-breaking spaces and line wrapping all differ between a quote copied from a
rendered page and the same sentence extracted from a PDF, and none of them change what was
written. A check whose failures are typographic noise gets switched off. A genuine
paraphrase still fails: dropping "drug-induced" from a quoted sentence is reported.

A quote that fails is often nearly there, and the finding says how
(`literature/placement.py`). The quote's words are looked for in the source in order, each
at most twelve words after the one before, a word split by a hyphen counting as one, from
any of its first three words. Where all are there, the finding names what stands between
two of them and on which line: numbers, which are most often line numbers or a column of
figures read into the sentence, or words, which are the quote's own omission or a column,
a footnote or a running header. Or it names the word split by a hyphen, or, where the
words stand together, the first place the punctuation or a symbol differs, "2·6" for "2.6".
A difference in white space alone beside punctuation, "drug-\ninduced", is not named; an
HTML entity is named as numbers or words; a word split at the edge of an interruption is
named by one half; nothing between two words is named where the first word was retyped or
a word is missing; a line number equal to the quote's next number is read as the later of
the two; and a PDF is read again for each quote that fails in it (round 1 of #301).
Where only some are there, it says how many, and the quote's next word against what the
source has in its place. The line is the file's own for a text file or a page, and is not
given for a PDF, whose lines are its reader's. This is said and decides nothing: the quote
fails until it is what the source says.

PDF text comes from poppler's `pdftotext` if present, then `pypdf` if importable, and
otherwise the entry is reported as unverifiable rather than passed. Neither is a hard
dependency: a toolkit that will not install without a PDF stack is a toolkit people do not
install. `pdftotext` is asked for UTF-8 and read as UTF-8 whatever the locale, and a
`pdftotext` that fails or gives nothing leaves the PDF to `pypdf`.

Each value ends in one of four verdicts, and the counts of `check` say how many in each:
`literature_verified`, `literature_unverifiable` (a source nothing can read),
`literature_failed` and `literature_attested`. Together they are `literature_values`. A value
with no stored source used to fit none of them. With `source_file: ""` both checks passed it
over, `check` added no finding, and the run read as though every value it had looked at was
verified. The schemas of both files now refuse a blank or all-space field (`source_file`,
`locator` and `quote` in the ledger; `source`, `locator`, `statement` and `attested_by`
in `attested.yaml`), and a value that reaches the gates without a source all the
same is `literature-source-missing` and counted as failed.

**An entry nothing cites is one note for its file, where only the cited works print.**
BibTeX, biblatex and pandoc's citeproc print the works a citation names and no other, unless
told to print them all, so an entry of `references.bib` nothing cites never reaches the paper.
On the tuning corpus at `main-c94aa0bcf`, a warning for each was 3,365 of `check`'s loud
findings in 31 reports, 1,982 of them in one LaTeX paper, and they buried the rest. Such
entries are now one note, `bib-entries-uncited`, which counts them among the file's entries,
says that the bibliography prints only the works cited, and lists their keys; its key names
the file (`G7|bib-entries-uncited|references.bib|-`), so it stays one finding however the
list grows (Basile, 2026-11-27, "One note per .bib"). Where the paper prints every entry,
each one nothing cites reaches the printed list, and is a warning of its own as before
(`gates/printed_entries.py`):

- in LaTeX, a `\nocite` whose keys, parted at commas, hold `*`, outside a comment, in any
  file the main text's or the supplement's document inputs. It is read in the file as typed,
  so one the reader records nowhere counts too: in a hook (`\AtBeginDocument{\nocite{*}}`),
  in a definition, or past a part the reader refuses. One the reader does record cites every
  entry, so none is uncited.
- in Markdown, a `nocite` whose text, or a string in whose list, holds `@*`, its own or
  merged in with `<<`, as pandoc reads it: in the front matter of a file under
  `manuscript/`, or in a YAML metadata block of its body (`masking.metadata_blocks`), which
  the build passes to pandoc as it stands (round 1 of #835).

The build strips each file's front matter and writes its own header from `paper.yaml`, so
it carries the `nocite` of the files that make up each document into that header: the main
text's files for the paper, the supplement's for the supplement. The strings are read with
G7's reader (`front_matter_said`), so the two agree on what a file declares, and written as
a list, each string read as pandoc reads it in its own header, which citeproc prints from.
Pandoc 3.9's LaTeX writer writes no `\nocite` for a list, so under natbib and biblatex they
are written as one string, parted by spaces. The offline Word build and the LaTeX output
print the works it names. Under natbib and biblatex, pandoc's default template writes the
`\nocite`, and the folder's `.bib` keeps the entries it names; a journal's own template
without the `nocite-ids` block prints none of them, and the build warns of it,
`nocite-not-in-template`, where the `nocite` asks for every entry or names a key the text
does not cite (a key the text cites prints from its citation). A key is read as the build
reads a citation (`zotero.find_citations`), and so is one pandoc 3.9 reads that that reader
does not, which opens with a digit or `_` or is braced, `@2019who`, `@_x`, `@{zeta.2001}`:
it is taken for a key the text does not cite. A braced key that holds a space, `@{a b}`, is
no citation to pandoc. `nocite-not-in-template` asks pandoc instead: its keys are those
pandoc gives a template under `nocite-ids`, less those cited in the body it writes, and it
names those the one `.bib`, cut to what both documents cite, leaves out. An offline
document that cites nothing gets the heading over its
reference list only where a `nocite` names a key or asks for every entry:
`references_heading.lua` runs before citeproc and heads the list whether citeproc fills it
or not. A live build cannot print them: Better BibTeX's `zotero.lua` does not read `nocite`,
and the bibliography field Zotero fills lists the works cited only. It warns, `nocite-not-live`,
of each file whose `nocite` asks for every entry or names a key the text does not cite, and
names `build --offline`. The plain build
`import` compares a live document with stands in for the live build, and leaves the works
out as it does, with no warning: its report is no one's to read, and the build that made the
document warned (Basile, 2026-11-28, "Offline and LaTeX; live warns").

A `\nocite{smith2019}`, or `nocite: '@smith2019'`, cites that key and asks for no other: the
key is cited, and the note goes on listing the rest. An entry cited only as typed text keeps
its own note, which says what `sync-bib` would do, and is not listed in the file's. The note
counts and lists entries alone: an `@string`, an `@preamble` or an `@comment` names no work,
and is neither in it nor warned of. In a LaTeX paper an entry two cited entries name in
`crossref`, or in biblatex's `xref`, is printed by BibTeX and biblatex (`min-crossrefs`,
`mincrossrefs` and `minxrefs`, 2 by default), keys matched without case, so where only the
works cited print it is left out of the note and not warned of; one a single cited entry
names stays in it. Where every entry prints, it is warned of like any other. Pandoc's
citeproc prints no such entry, so a Markdown paper's note lists it (round 1 of #835).

**A reference's identifiers are read offline.** Nothing read `references.bib` but for its
keys, so a DOI typed "1016/j.…" without its "10.", a PMID written "PMID: 12345678", an
ISBN with a check digit that does not add up, or an article with no journal reached the
reference list as they were. G7 now reads every entry of the committed file, cited or not,
through the same small reader the co-author items use (`literature/bibfile.py`): a DOI is
"10.", a registrant code, a slash and a suffix, once a scheme (`doi:`, `DOI `) or a
resolver (`https://doi.org/`, `www.doi.org/`, `dx.doi.org/`, with its scheme or without)
in front of it and a stop after it are taken off, so a legacy SICI DOI passes; a PMID is
digits, a PMCID "PMC" and digits; an ISBN-10 or -13 has the right check digit, however the
field parts its groups and holds several (`978 0 306 40615 7`, two parted by a space) and
whatever labels and qualifies them (`ISBN-13: ...`, `ISBN 13:`, `eISBN`, `(pbk.)` or
`pbk.`); an arXiv identifier one of its two forms; and an entry has the fields its type
needs in both formats a `.bib` file is written in: what BibTeX's standard styles require
(btxdoc) and BibLaTeX also requires (its manual, section 2.1.1), under either's name
(`journaltitle`, `date`). `sync-bib` writes BibLaTeX, which asks no publisher of a book
and no note of an unpublished work, so neither is required. An entry takes the fields it
lacks from the one its `crossref` names, the key matched exactly, as biber does: a book's
author for its chapter, its editor, publisher and date, and its title where biber puts it,
a book's, a collection's or proceedings' as the part's `booktitle`, a periodical's as the
article's `journaltitle`, never as the part's own title. Each fails from
internal-review (`identifier-malformed`, `reference-field-missing`), when the reference
list is first printed for others to read; while drafting, an entry can still be a
placeholder, and it is reported and deferred. Whether a DOI is registered, names the work
the entry describes, or was retracted is for a lookup that records what it found, and none
is made here.

**One work is cited under one key.** Two cited entries with the same DOI, PMID, PMCID or
ISBN are one work, and the reference list prints it twice, numbered twice; G7 caught one key
carried by two items in Zotero and not two keys for one work. Each identifier is compared as
it names the work (`gates/duplicates.py`): a DOI undressed and in lower case, a PMID without
leading noughts, a PMCID in capitals, an ISBN-10 as the ISBN-13 it is. Such a pair fails
from internal-review (`reference-duplicate`), as the other findings about the reference
list do. An ISBN names a book, and a chapter or a conference paper can carry its book's
ISBN or DOI, so a part of a book (`@incollection`, `@inbook`, `@inproceedings` and their
like) is compared by its title alone, and an ISBN is read only from a whole book, with its
volume. Two cited entries with the same title of four words or more and no identifier in
common are a warning (`reference-title-duplicate`): they may be one work, or a correction
and the paper it corrects.
