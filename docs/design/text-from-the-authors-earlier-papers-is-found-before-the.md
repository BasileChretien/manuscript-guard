# Text from the authors' earlier papers is found before the journal finds it

A journal puts each submission through a similarity check (Crossref Similarity Check, which
iThenticate runs), and the editor reads a report of every run of words the manuscript shares
with a published paper, the authors' own papers among them. Reusing one's own words in a new
paper is text recycling, and its norms are published:

- The Text Recycling Research Project, *Text Recycling: Best Practices for Researchers*,
  version 1.1, April 2021 (textrecycling.org, CC BY 4.0). Recycling is most defensible in the
  Methods, where a standard description kept as it was lets a reader see where two studies
  differ. It is disclosed, to the editor in the covering letter and to readers in the paper. A
  synonym put in to hide it is no rewriting. The venue's policy and the publisher's contract
  decide what is allowed, and the guide sets no number of words.
- COPE's text recycling guidelines for editors, written with BioMed Central's editors.
  Overlap in the Methods may be appropriate when the earlier article is cited; undisclosed
  overlap, or overlap in the results, discussion or conclusions, is unlikely to be acceptable;
  the editor judges each case by how much is reused, where, and whether its source is
  acknowledged. Harriman and Patel give the same reasons in *BMC Medicine* 2014;12:148
  (doi:10.1186/s12916-014-0148-8).

So G7 runs that check before the journal does, on this machine and on the authors' own
copies. Basile chose its four parts on 2026-10-21.

**Which papers.** The earlier outputs `literature/related.yaml` lists, the one list G8 holds
the paper's numbers to ("An earlier output of the same data is held to this paper"), each that shares authors with this paper (`shares:
[authors]`); text recycling is the reuse of one's own words, and an output of the same data
by others is not compared here. Its citation key names the stored copy,
`literature/sources/<citekey>.*`, kept and read as a cited work's source is, out of git by
default; an earlier paper the manuscript does not cite still has a key and a copy. Basile
chose a shared list over a second one in `paper.yaml`, which this check first proposed.
Nothing is looked up. An author's ORCID iD could list their works, but this makes no registry
call, and the list is the record. A copy is read here and sent nowhere, to a model provider
least of all.

A preprint, an abstract, a protocol or a thesis of this same study (`kind: preprint`,
`abstract`, `protocol` or `thesis`, with `study` among what it shares) is an earlier form of this paper, and the
manuscript repeats much of it. The TRRP counts reuse of one's own preprint or poster as
commonly accepted where it is disclosed, the journal's preprint policy decides, and a results
paper is expected to repeat its own protocol's methods. So it is compared like any other, and
reported once, however much the manuscript repeats: `recycled-earlier-version`, a note at the
output's line of the list, with the number of passages and words and where the first stands
(Basile, 2026-10-21; the protocol in round 1 of the review, where it warned once for each
paragraph of the Methods that did not cite it).

**How it compares.** By words. A word is a run of letters and digits in lower case. A hyphen,
an en dash or an apostrophe inside it joins its parts, and so does a hyphen at the end of a
line, so that "drug-induced" set as "drug-\ninduced" in a PDF, and "pharmaco-\nvigilance"
broken by the PDF's hyphenation, are one word each. A number is no word, and neither are the
digits at the end of a word, which is where a PDF leaves a reference's number ("risk12",
"risk²"); so a binding, a reference's number and a count the new paper updated are no
difference. A ligature is its letters. A run of eight words that the earlier paper has in the
same order marks its words shared. Shared words that stand together are one passage, and so
are two runs at most three words apart here whose places in the earlier paper are at most four
apart, so that a word changed for another does not cut the sentence in two. A passage of
twelve shared words or more is reported. "Adjusted for age and sex" is five words and never a
run; a sentence of the Discussion repeated with one word changed, eight words or more from
either end, is a passage of every other word in it. A word changed nearer an end leaves the
words beyond it in no run, so they are not counted (round 1 of the review).

A PDF is read in reading order, `pdftotext` without `-layout`, where the literature chain
reads it laid out to find a quote. Laid out, each line of a page of two columns holds a line
of each column, and every sentence of the left column is cut by the right one. pypdf is the
fallback, as it is for the chain.

**The supplement is compared as the main text is** (Basile, 2026-10-21: supplementary
material is held to the same rules). Every Markdown file under `manuscript/supplementary/`
is read with the rest, as every gate that reads the manuscript reads it; a LaTeX manuscript
is not read by this check yet, and G7 says so (`not-read-in-latex`). The supplement's
headings name its parts as the main text's do: a title that is a supplement's name for a part
and nothing else, "Supplementary discussion", "Supplemental results", JAMA's "eResults", is
that part (round 7 of the review: they named none). Only the whole title: "Online discussion
forums" or "eConsent" names no part (round 8: a prefix taken off any heading read "Online
discussion forums" under the Methods as the Discussion, which unnamed the Methods). Its Supplementary Methods are the Methods: a
description reused there with its source cited in the paragraph is a note, and one that does
not cite it warns from internal-review. A similarity check reads the supplement as it reads
the paper.

**What is not compared.** The front matter, where an abstract already fails
(`front-matter-abstract`) and the build prints nothing; the headings, which are also a bound
no passage crosses; listings, tables and comments; and the reference list, which a similarity
check is asked to leave out.

**The statements a journal asks for are compared, and noted.** Funding and the funder's role,
competing interests, acknowledgements, data and code availability, ethics and consent, patient
and public involvement, the authors' contributions (CRediT), transparency, the use of
generative AI, the abbreviations: these are the same from one paper to the next, a journal
expects them to be, and a warning of each would bury the ones that matter. A passage under a
statement's heading is `recycled-statement`, a note at every stage. A statement's heading is
known by its whole title, which names one statement or several and nothing else: "Funding",
"Data availability statement", "Ethics approval and consent to participate", "Conflicts of
interest/Competing interests", "Funding, competing interests, and data availability",
"CRediT author statement" (the heading the submission pack writes). It is a statement's
wherever it stands, at the end, under the Methods, the Discussion or the abstract, except
under the Results, whose themes may be named so ("Data sharing", "Consent") and are the
Results' own. A title that only opens with such words is the paper's own matter: "Funding
sources of the included trials", "Data sharing in pharmacovigilance".

Four rounds of the review went into this, and Basile chose the note on 2026-10-21. Read by
the part of the paper over it, "Ethics approval" under the Methods was the Methods', and its
standard words warned (round 1). The statements were then set apart, not compared, and every
heading read wrong hid recycled text: a heading of the Results read by its first words (round
2), a commentary's title (round 3), a theme of the Results named as a statement is (round 4);
and every statement title missing from the list warned (rounds 3 and 4). Compared and noted,
a heading read wrong turns a warning into a note at worst, and hides nothing. A statement's
heading is not counted as a part of the paper when a heading over several parts is taken for
a title over the paper, so that the Methods over "Statistical methods" and "Ethics approval"
stay the Methods (round 2), and the conclusions are counted with the Discussion, so that the
Discussion over "Interpretation" and "Conclusions" stays the Discussion (round 4).

Words in quotation marks, straight or curly, double or single, or in a block
quotation, are quoted and not recycled. A passage is recycled text where twelve of its words
or more stand outside quotation marks, and a quotation (`recycled-quotation`, a note) where as
many stand inside them.

**What a passage is told.** Its part of the paper is the one the outermost heading over it
names: the Introduction, the Methods, the Results, the Discussion, the conclusions or the
abstract, named as the other gates name them, the Methods being the sections
`methods_sections` takes for them. A heading over headings that name two parts or more is a
title over the paper and names none.

- In the Methods, where the passage's paragraph cites the earlier paper:
  `recycled-methods-cited`, a note at every stage, which says to mention it in the covering
  letter.
- In a statement the journal asks for: `recycled-statement`, a note at every stage.
- Anywhere else: `recycled-text`, a note while drafting and a warning from internal-review,
  never a failure. In the Methods with no citation in the paragraph, it says to cite the paper
  there or write the passage afresh; in the Results, the Discussion, the conclusions or the
  abstract, to write it afresh; in the Introduction or under no heading that names a part,
  that the journal decides.
- An earlier output with no citation key, or no copy that can be read:
  `earlier-output-not-compared`, a note at its line of the list.

Never a failure, because the journal's policy decides and neither guide forbids anything
outright. A journal profile may state that policy as `text_recycling:`, with the page's words
under `quotes.text_recycling`, which G4 holds to the stored page as it holds every rule's
quote; each `recycled-text` and `recycled-methods-cited` finding then gives those words. The
notes of a quotation, of an earlier form of the study and of an output not compared do not,
since none of them asks the author to change the text.

Each finding gives the manuscript's lines, how many words are shared, the part of the paper,
and where the earlier paper has the passage: the page of a PDF, which is the PDF's own count
and not the number printed on it, or the line of a text file or of a page saved as HTML.
`check` counts `earlier_outputs_compared` and `recycled_passages`.
