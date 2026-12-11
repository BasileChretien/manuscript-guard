# A sentence that rests on neither a result nor a citation

A sentence of the Results that gives a result binds it, and G1 and G2 hold it to the
analysis. A sentence that reports what others found cites them, and G7 holds the citation to
the work and, through its passage, to the words that support it. What is left is the authors'
own reading of their results: "the association probably reflects confounding by
indication", "use increases the risk in older patients". Nothing pointed a reader at it.
Mitchener and colleagues' evaluation of Kosmos, an automated scientist, is the reason to: of
102 statements taken from three of its reports, expert scientists judged 85.5% of those
based on its data analysis accurate and 82.1% of those based on the literature, but 57.9% of
those that interpreted the two together (arXiv 2511.02824, section 2.1; DOI
10.48550/arXiv.2511.02824, looked up with `lookup` on 2026-11-07, which OpenAlex and
DataCite answered).

So G8 counts them (`interpretation-sentences`, `gates/interpretation.py`, item 10 of the
borrowed checks): each sentence of the Results and the Discussion, the main text's and the
supplement's, that holds a word of the claim ladder (`data/claim_strength.yaml`, read as
`claims.py` reads a sentence) and neither a binding nor a citation. A note for each file
that has one says how many, of how many sentences there that claim, at the line of the first.
It is a note at every stage and never a warning (Basile, D10.1 of 2026-11-06): these
sentences are the paper's argument, and many of them are right. `manuscript-guard explain
<file>` lists those of a file after its numbers, each at its line, and the review-panel
skill's interpretation remit sends the list to a reader who says whether each follows from
the results the paper reports. No command or flag was added for it: the list is what
`explain` prints, and the remit carries it, since a model read by route B is sent the
manuscript with its bindings filled in and cannot tell which sentence has one.

The sections are found as G8 finds them for a summary (`reported.Walk`): the Results as
`summary-claim-stronger` reads them, and the Discussion as the text under a heading that names
it, outside the abstract, a box and a conclusion. A Limitations under the Discussion is the
Discussion's, and one of its own is not. The Abstract and a conclusion are left out, since
G8 holds them to the Results already (D10.2). In the supplement the innermost heading that
names its Methods, its Results or its Discussion decides, and "eDiscussion" or
"Supplementary discussion" is read as "eResults" or "Supplementary results" is. A hedge, a
limit or a negation with no word of the ladder claims nothing to count, and a heading is no
sentence. A binding of a result, of a value from the literature or of a display's number is
something to rest on; an anchor of the Methods, which points at the code, is not.

A paper with headings none of which names its Results or its Discussion, a narrative review
laid out under headings of its own, has no sentence read. Nothing was said of it at first,
so its reader of the interpretation was sent no list and nobody knew why; a note on the
paper's first file now says so (`interpretation-unread`, Drug_Japan D46), and the remit says
to build the list by hand. A paper with no headings at all, which is not laid out yet, has
no note.
