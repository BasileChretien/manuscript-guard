# A quotation in the prose is in its source

G7 checks the ledger's quotes against the stored sources. A quotation written into a sentence
of the manuscript was checked against nothing, and a misremembered one reads as checked. Now
each quotation of four words or more, in straight or curly double marks, is looked for in the
stored source of every work cited in the sentences it spans, with the ledger's `contains()`
where it leaves nothing out:
a quotation of two sentences ends in the one that cites. The sentences are cut as the
co-author's items are. Where it is in none of those sources, G7 warns
(`quotation-not-in-source`); where none of the cited works has a source that can be read, a
note says it could not be checked (`quotation-unchecked`). Page numbers are not compared: a
PDF's page index is not the page printed on it. Every stored file of a work is looked in, its
full text in each form kept and its abstract, `<key>.abstract.txt` as the literature skill
files it; and where the writer left words out, `[...]`, `…` or `...`, or marked one `[sic]`,
each piece either side is looked for, in the order quoted (round 1 of #282: the first file
alone was read, and the whole quotation was looked for, so both were said to be absent).
