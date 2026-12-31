# A covering letter is begun with what is on record

The pack used to leave the covering letter out on purpose. It is the one part addressed to a
particular editor about a particular paper, and a generated one reads as one. That reason still
holds for what the letter argues. It does not hold for the rest of it: the title, the article
type, who corresponds, the earlier papers the work overlaps with and the confirmations are all on
record, and an author copying them by hand at the end gives last month's title, or the name of
the journal that refused the paper.

So the letter is a text of the project (Basile, 2026-12-30), and `manuscript-guard covering-letter
--begin` writes what is on record and nothing else. Where only the authors can speak it leaves a
marked gap, `[TO BE WRITTEN: ...]`: what the paper reports, and why this journal. He chose this over
a first draft of those two on 2026-12-31. A sentence that is there is a sentence nobody writes
again, and an editor has read the generated one before.

**One letter for each journal**, `covering-letters/<journal>.md`, named after the journal's profile.
A single letter edited for each journal in turn is how a paper reaches one editor with another
one's name on it, and it leaves no record of what the first was told. A revision sent back to the
same journal has a letter of its own, `<journal>-round-<n>.md`, since it says other things: that the
answers to the reviewers go with it, the number the journal gave the manuscript, and what changed
most. A round opened for another journal is not counted, as the new one has never seen the paper.
A letter that is there is never written over.

**It is read as the paper is.** `check` reads the letter of the next submission, by the rules the
paper's own text is held to: a number typed into it is bound to nothing (`letter-unbound-number`), a
binding no source answers would be printed as it is typed, and a gap left is a gap
(`letter-gap`). Each is a note while the paper is written and stops the pack at submission. No
letter at all stops nothing, since some journals take none: `submit` says so and names the command.
Three things are warnings, because the letter may be right to differ: it does not give the title the
paper has now, it does not name the journal, or it leaves out an earlier output the editor has to be
told of. A preprint often has the paper's own title, which the letter gives anyway: it is then named
where the letter says what it is, "a preprint: ...". A letter calls the paper itself an article, so for
an earlier article or report this has to begin a paragraph or a point of a list.

A gap is one for as long as the words it begins with stand there. G6's rule for a placeholder reads
one of a line or two in its brackets, and an author who answered inside them, at some length, had a
letter that passed and said "TO BE WRITTEN" to the editor (round 1 of #1365).

Some numbers in a letter are not results. What the letter repeats whole from the record, a postcode
in an affiliation or a year in the title, is the record's. The letter's own are the day it is dated,
where a line is that date and at most the place or "Date:" before it; a telephone number; and what the
journal calls the manuscript, after "manuscript number" or, where it has the shape journals give it
("JCE-D-26-00412", "bmjopen-2026-078123"), anywhere.

A telephone number is read by how it is built and by where it stands, and by no list of the shapes
countries give theirs (`text/telephones.py`). The word for one was enough at first, and hid both
results of "followed up by telephone. 312 (78.4%) answered". A list of shapes came next, and every
country it left out was a false alarm, "Tel: 912 345 678" among them (rounds 2 and 3 of #1365). So a
number of seven figures or more is one after the word, and with no word it is one from "+" (of nine
figures or more) or in the three groups of North America. An interval, a decimal, a date and a run of
years never are. Where a count is written the same ("1 234 567", "1200-1500"), the word has to stand as
in an address, "Tel:", and not in a sentence, "by telephone:".

A place in the review or in the paper, "Reviewer 2" or "line 120", is read as it is in the answers
to the reviewers. Any other number typed is reported, "3 figures" and "3,200 words" among them: a
count of the paper's own parts goes out of date as the title does.

**It is no part of the paper.** It counts in none of the journal's limits, it is in no package a
deposit holds, and no approval is of it. `submit` packs it twice, `covering-letter.md` and
`covering-letter.docx`, with every binding filled in; the Word document is made as the answers to
the reviewers are. It is not held to blind review, since it is for the editor, who knows the
authors. `check` says the pack is old once the letter has changed (`pack-stale`).

**Nobody else writes it.** The app shows the letter among the texts, to be read and saved, and a
model's proposal to it is refused. An agent edits it as it edits the manuscript, when the author
asks, and is told after the edit of a number it typed.

"All the authors have read the manuscript and approved its submission" is a sentence of the letter,
and what it claims is held to `approvals/`: `submit` says which author has not approved this
version. It does not stop the pack, as it did not before.
