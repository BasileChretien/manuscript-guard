# The response to the reviewers is a document full of unchecked claims

Every other gate checks the manuscript. G13 checks the letter that goes with it.

A point-by-point response is made almost entirely of statements about the paper: "we have
revised the Methods", "the analysis has been rerun", "Table 2 now reports the counts". Each
is a claim nobody verifies. The journal cannot see the diff, and the authors wrote it from
memory at the end of a long revision. **The commonest failure is not dishonesty — it is a
response written before the change, and the change then made differently, or not at all.**

So a revision round records the manuscript as the journal received it, a digest of each file
and a copy, and each response names what changed because of it. A claim that a file was
revised is checked against whether that file prints anything it did not print when it went
out; a claim about a results key, against whether the key exists. A point with neither a change nor a recorded rebuttal is
unanswered — "Done." names nothing and can be checked against nothing.

When the points come from a document this tool built, the anchor comes with them. A Word
comment records which paragraph it marks, and paired with the invisible paragraph
identifiers that turns "reviewer 2 said something about the Methods" into a point that knows
where it applies — so the round also stores a per-paragraph baseline, and a response claiming
a revision can be asked the tighter question. A file differing is satisfied by any change
anywhere in it, and a paper's Methods is one file.

The baseline is the whole mechanism, which is why `respond --open` says so: open the round
before revising, or the baseline is of the revised text.

**A claim on a file is held to the text, not to its bytes (2026-12-26).** The digests were
compared, so one blank line at the end of `main.md` met "we have revised the manuscript",
and so did nothing at all once a digest in the round's note was edited by hand. The file as
it prints now, its values in, is compared with the copy the round keeps of it
(`text/layout.py`): in pieces, each paragraph, heading, list item and table row as its
words, each line of a listing as it stands. Blank lines, spaces at a line's end, line ends, a
line wrapped at another word and a comment are layout, the wrap that leaves `>` or `2019.`
at a line's start too, since pandoc lets neither interrupt a paragraph
(`blocks.lines_going_on`), in a note as in the text. So are the length of a table's rule and
a comment that holds a listing. A word, a mark of emphasis, a
paragraph moved, taken out or parted in two is a revision, since a reader sees it; pandoc
reads each of the 25 edits of `tests/test_sent_copy.py` the same way, line breaks taken for
spaces. A result computed again
under a binding the text keeps is one too, where the bytes said that nothing had changed. A
table or a figure is placed by the text and not held in it: it is claimed as `results` or
`figure`.

**The note and the copy are held to each other.** The note records the digest of each text
file of the copy (`submitted_copy`), and one digest of all it says of the manuscript sent
(`submitted_sha256`); a copy edited or lost, or a digest typed over, is
`submitted-copy-altered`. It warns during the revision and fails at submission, as the rest
of G13. As with every seal here, it catches an edit made without care. The write hook
refuses an agent both: the copy, and those lines of the note, while the points stay an
agent's to write. The Word document beside the copy is held by neither, since an author may
be asked to put it there, and no claim is checked against it.

**A round an older version opened must not turn red with no way out.** Three answers of
Basile's (2026-12-26). One with no copy, or none of the file named, cannot say whether a
claim is true: each is named in a warning, `claimed-change-unchecked` or
`quoted-text-unchecked`, and does not block, except where the file's bytes are the ones
sent. One whose copy contradicts the claim fails, though it may be honest: the skill said
to open a round late and paste in the digests of the version sent, which left a copy of the
revised text, and an honest claim there looks exactly like the two false ones above. And the
way out is a command: `respond --sent <folder>` takes the project as it was sent, in a
folder of its own, only if every manuscript file there has the digest the round records, and
writes the copy and the record of it, each other line of the note as it was typed. The folder
must fill each value its text prints, since a checkout without its `results/` made a copy
that was read with today's values (2026-12-27); and each paragraph's digest in the note must
be that of the paragraph there, since the record is sealed again. Neither is put right by
guess: the command says what is missing or differs, and writes nothing, for any round. With
`--open` it opens a round from that folder, which is what the skill says now to do once
revising has begun; there nothing says that the folder is the version sent, and the author's
word is taken, as it is for the manuscript as it stands. It is not taken for the project itself
(2026-12-30): who gives a folder says that the paper has moved on since, and by another name of
it, a link or a drive of the network, a person gave the paper as it was that day. The system says
whether two names are of one folder, and no program that calls this one can.

**A reasoned rebuttal is a complete answer.** Disagreeing with a reviewer is often the right
thing to do and is not the same as ignoring them — the same bargain as `overridden` on an
internal finding. What is enforced is that the reason exists and is not blank, and the
response document prints it in the author's own words rather than inventing agreement.

Severity follows the internal panel: an author part-way through a revision must still be
able to build something to read, so ordinary work warns and a resubmission fails.

**A page that shows a round needs to know which point a finding is about** (2026-12-28). A
finding says it in a sentence, which a program should not have to read. `respond --json` gives
the round, its points and their claims with what is found beside each. It decides nothing: it
is G13's own reading and G2's of the replies, the same findings `check` gives, each once. A
point's state is worked out as at submission whether or not the round is held to it, so that a
page does not turn a point red on the day of the resubmission for something that was wrong all
along. A claim that cannot be checked, in a round with no copy, leaves its point answered, as
it leaves the resubmission free. A round whose note or copy cannot be read stops G13, and is
one more round of the object, with what G13 says and no points: for one note typed wrong, a page
had nothing to show of any round (2027-01-02).

**A point is written one at a time, and the file stays the authors'** (2026-12-28). The round's
file holds the letter, and authors write in it: remarks between the points, words wrapped as
they like. A program that loads it, changes a point and writes it back drops the remarks and
lays every answer out again. `respond --point` replaces the lines of what changes and no other,
reads the result back, and writes nothing unless it is what was there with that one change
(`answering/points.py`). An anchor, a key written twice or a point between braces is refused,
since an edit there could reach another point; and so is a comment among the words to replace,
which would go with them and nothing would say so (review of #1338). A comment that stands with
what is taken out, a reason, a claim or a whole point, went with it at first, as right for most.
Since 2026-12-31 that is refused too, and its line named: whoever takes words out has said which,
and has said nothing of the comment. `--digest` refuses a file that was saved since it was read.

`--reads` takes the words a person selected and writes the claim: the whole sentences they stand
in, the title, the heading or the cell, with the heading above as the section
(`answering/claim.py`). It cuts only where a sentence does end, and G13 wherever one may: an
initial's stop, in "read by J. Smith", ends none for a sentence written to be sent, and may end
one for a rule that is to refuse no honest quote. So may the stop of a title or a month, "Dr.
Smith", "Dec. 2021": their list is read by `--reads`, and by the comparison with a file that was
sent (below), and not by that rule, for which "They had MS. 12 women fell." would be one
sentence. And a stop before a plain word in small letters ends none, "(age, sex, etc.) were
adjusted for": a quote with a sentence too many is honest, and one cut short is not. A value is
quoted as its binding, so that the letter follows a result that changes later; and a sentence
that opens or ends on a value, a unit such as "kg/m^2^", a citation, a work named or a link is
quoted with it, though G13 reads no word there (review of #1338). Its end is told by what does
not print, a note's mark, an attribute, a comment or a picture, since a list of what does was
never whole (two reviews of #1338 each found signs it lacked). The number of a LaTeX
cross-reference is in the compiled paper alone: its sentence is refused until it is given whole,
as it prints, and is then shown with dots where the numbers go. Words that stand in two places
are refused until one is named, and words the text does not read are refused, since no claim is
to be of a change still to be made. It does not say whether the words are new: the claim is
written, and G13 refuses it, as it would one typed by hand.

**A round can be opened from the file that was sent** (2026-12-29). An author who opens the
round after revising needs the version sent, and the folder it was made from is often gone or
was never under version control, while the document the journal received is in an email.
`respond --open --sent <file>` takes it, a Word document or a LaTeX paper with the files it
inputs, and a second one for a supplement. The round keeps its text, as `compare` reads it, in
the same folder and under the same digests, and names the files (`submitted_from`).

A file holds what the paper printed and the manuscript holds its source, so a quote cannot be
looked for word for word: a citation is `[@smith2020]` in one and "(4)" in the other. The two
are compared by their words and numbers (`gates/as_sent.py`), and there are three answers. The
sentence was there: `quoted-text-not-new`. A word or a number of it was not: it is new. Or all
that differs may be print, a citation, a formula, the number of a table, a sign or a space, and
then nothing in the two texts can settle it: a citation's number moves when a work is added
before it. To call it new would let a false claim through, and to call it old would refuse a
true one. So it is `quoted-text-unsure`, which shows the sentence that comes nearest, and an
author says that theirs is new. The same is said of words that stood within a longer sentence, a
new heading's or those of a sentence cut short, its first number among them; of a sentence of
the supplement where the paper was given alone; and of any where some of a LaTeX file could not
be read. A paper that inputs a file that is not beside it is refused, since each sentence of
that file would be taken for new.

Of a LaTeX file the round keeps two texts, a page break between them: what it prints, and the
file as it is typed with its commands taken out. What prints is read, its captions and cells
among it, and still leaves out a note under a table, a unit, or a macro of the authors' own,
with nothing to say so: an old sentence with one in it passed as new (first round of review).
The second text is asked only of a sentence the first does not hold. Where it has the words, or
a command in the place of some, the sentence is unsure, and never told to be old, since what a
command prints is not known. A command stands there by its name, and one mark stands between two
values of a command, "1 to 2", and after a value, for its unit; an address stands as it is typed.
A citation behind a sentence's stop, "in men.[4] The", is of that sentence and no word of the next
one: it is taken off both, the quote and the file's sentence. A number that no bracket sets apart,
"40 patients were seen", is the sentence's own, and the point of "P < .05" is no stop.

On 52 real papers in LaTeX, of 1,040 sentences unchanged none is new, and of as many with one
word changed 20 are unsure, nearly all for their formulas, and none is old.

The author's word is a sign-off, `manuscript-guard sign`, as for the identifier of a work cited
(Basile, 2026-12-29). It could have been a field of the round's file, and an agent writes that
file: a word that settles a finding would then be one an agent could type. A sign-off names a
person and a day, any author may give it, the hook puts an agent's attempt to the person, and
it is of that sentence against that copy, so it lapses where either changes. `respond --json`
gives who signed, for a page to print beside the claim that it rests on their word.

A claim that a *file* of the manuscript was revised cannot be checked there, since a document
does not say which file its words were in. It warns and does not block, as in a round with no
copy: that a sentence was taken out can be claimed in no other way.

**The letter is checked like the manuscript.** It goes to the journal with the paper, and
`response` and `rebutted` were printed in it word for word: "the adjusted OR is now 2.31
(95% CI 1.40 to 3.80)" typed into a reply went out unchecked, the core rule with a hole in a
document we send. G2 now reads the authors' own words in each round, the `note` of each
change as well (round 1 of #266), as it reads prose, in a
section of their own, so the Methods' conventions, an alpha among them, do not pass a
reply's "p < 0.001". A reply binds its results with `{{results.<key>}}` and `{{lit.<key>}}`,
which the letter fills in; a typed one is `reply-unbound-number`, which fails at submission,
since the letter is written while the analysis is run again. A number after a word that names
a place, "lines 120-125", "Reviewer 2", "comment 1.3", "page 4", is that place, and no binding
could give it. The letter prints no figure and no table, so `{{figure.forest}}` in an answer
went out with its braces: G13 finds it, as `response-leak`, in what is quoted too. The
reviewer's `comment` is the reviewer's, and is not read.

A reply that says the text "now reads" something names it as a `text` entry in `changed`,
with the `quote` and, where the reply says where, the `section`. Parsing "now reads" out of
the prose was the alternative, and it would have missed every other wording. The quote is
looked for in the manuscript as it renders now; in the section named, found by its heading;
and not in the copy of the manuscript as the journal received it, which `respond --open`
writes beside the round, rendered, in `revision/round-<N>/submitted/`. Digests could not
say whether a sentence was already there. A copy, not the commit: CI clones one commit
deep, and a round may be opened from a tree with changes not yet committed. A quote is
compared as a sentence, not as Markdown: comments, the marks of emphasis and code, and the
wrapping of lines are left out on both sides, and a binding in the quote is filled in.

It is held to the whole of a sentence, a title, a heading or a table cell (2026-12-28,
`quoted-text-in-part`). Three words of a new sentence are in the paper and not in what the
journal received, as the sentence is, and passed; and "adjusted for age" was taken as what
the paper reads where it reads "not adjusted for age". The stop, a citation at either end and
a note's mark may be left out: they are no words of the sentence. The finding's hint gives the
whole to quote. Where a round has no copy of what was sent, a quote is not held to this either:
nothing about it blocks.

The rule asks what stands against the quote, not where each sentence of the paper ends
(`gates/whole.py`). The first version cut the text where `claims.sentences` does, and refused a
whole sentence in more than fifteen ordinary layouts: under a heading with no blank line, after
"**Results:**", in a picture's caption with a width, after "@smith2020.", beside a note typed in
the text, in a table with no outer bars, in Japanese (review of #1312). Each layout nobody had
thought of was one more honest quote refused, and a refusal stops a resubmission. So a quote is
in part only where another word stands against it with nothing between them that may part two
sentences: a stop, a label, the end of a heading's line, a cell's edge, a block's. A label is
looked for wherever a sentence may start, "Methods: " in the middle of an abstract's one
paragraph too, by the shape of it and not by a list of names. A note written in its place parts
what stands before it from what stands after. An abbreviation's stop parts nothing before what is
no capital ("5 mg i.v. or placebo"), nor one before its number ("Fig. S2"). What this cannot
place passes, and Known gaps says what does. A
LaTeX list's items are set apart in the view a quote is looked for in, since an item often ends
on no stop.

What else must not reach a journal in a reply: G6's artefacts (all but the assistant's
register, since "Certainly, we have revised the Methods" opens many a reply); the tool's
name; a gate with one of its finding codes; a place in the source files, `main.md:120`,
which the journal never sees; the marker `[AUTHOR: ...]` that the `reviewer-response` skill
writes where the author still has to supply something; and the template's own text in a
`comment`. Each warns during the revision and fails at submission, as the rest of G13.

**A letter is divided for a person to correct, and says where it guessed (2026-12-28).** A
journal's letter reached a round by hand: one comment copied at a time, an id typed for each.
`respond --letter` divides it, and `letter/divide` a text pasted into a front end (`letters/`).
Journals write letters in too many shapes for a division that is always right, and a remark that
was dropped is one the authors never answer. So two things are held, over generated letters too.
No line is lost: the letter becomes pieces in its own order, each a point or something left out
with its reason, and the pieces joined are the letter. And nothing is guessed in silence: where
a cut could have gone another way, the piece says so by a code and a sentence. A point carries no
doubt only where its reviewer numbered it and the numbers follow one another.

No model reads the letter, which is confidential and written by others. It is screened first, for
what it hides and for words to a model, and what is found comes before the points. Nothing is
written either: a round begins once a person has seen the points, joined, split and renamed them.

What they made of it then goes into the round at once, with `respond --divided`, or `letter/enter`
from a front end, which keeps the letter off the command line of a job. The pieces are
given back and not the comments, so that nobody types a reviewer's words: a comment is its piece
without the number, and with the letter given as well the pieces together have to be it. A point
the round has with the same words stays with its answer, so a letter may be given again when a
second one comes or a piece was missed; with other words it is refused, since the answer there may
be to those.

What marks a point is what a letter's reader goes by: a line that names a reviewer or an editor, a
line that names a part of the remarks ("Minor comments"), and a number that follows the one before
it. A number is read among the others and not alone, since a line may wrap at "12." or hold a list
of its own. So is a name, a heading or a closing: "R4.2.1 and later" under "fitted using" is a
version's, "best." under "the model that fits" ends a sentence and no letter, and "3. Typos" is
the third point where it stands after the second. Where "1. Major comments" stands above, "2. Minor
comments" is the next part and no point; a "2." that could be either says so. An editor the remarks
are written to, "Comments to the editor", has not written them. A Word list's numbers are not in its
text, so they are counted as Word counts them. A PDF is read as its page is laid out: in reading
order, one of the two pdftotext programs makes a line of a whole paragraph, and the numbers that
begin a line are then inside one. The names are known in ten languages (`letters/words.py`); in
another, the letter's points are given to one reviewer, with the doubt that says so.

An id is one a person finds again in the letter: `2.3`, or the number as the journal wrote it where
it names the reviewer (`R2.3`), and `2.minor.1` where two lists of one reviewer have a 1.

**The Word letter says in itself that it is not ready (2026-12-29).** Journals take the response as
a file, and co-authors read it before that, so `respond --word` writes the letter as a Word
document from the same parts as the one in Markdown (`build/response.py`). Such a file is sent on
by people who never saw what the command printed. So one with a point unanswered, or an answer the
check refuses, opens with "Draft, not to be sent" and the count, and has a mark at each such point,
in red. With `--submission` it is not written, and one written earlier is taken away. `submit` puts
one in its pack beside the Markdown, written as the pack is made; one that is not ready, in a pack
made with `--skip-checks`, is left out and the command says why. It goes to the reviewers, so it is
held to what a built paper is: where the review is blind it names none of the authors, and it holds
nothing its reader does not see. What a comment pasted from a browser holds of that is taken out.
A reviewer who names an author, to ask for a work of theirs, does not stop it: the words are not the
authors' to change, and the command and the pack say that the name is in a reviewer's comment. A
comment is known by its words as well as its look, so an answer set in the look of one is still the
authors'.

The reviewers' words are set as they were typed, and nothing in them is read as Markdown, HTML or a
formula: they are the journal's, and "p<0.05 *in both*" would lose its asterisks, or its end. A
line the letter wrapped goes on, and an item of a list keeps its own line. The answers are the
authors' Markdown, read each on its own, so that a listing or a division one leaves open does not
take in the next comment. pandoc drops from a Word file what it takes for its own, a LaTeX command
or "<LOD and >", with no word said; there it is printed as it was typed. Only a tag that is one and
nothing more goes, and a remark, `<!-- ask Ann -->`. An answer that is such a remark alone prints
nothing, though the check reads its file and finds an answer: it gets the mark of a point with none.
So does a reason for not making a change, which is judged without the words the letter opens it with.

`respond --word --json` says what became of the letter (`letter`): where it is, or why there is
none, why it is a draft, and the copy kept of one somebody had changed. A program had the sentences
alone for that, and would have put the path together by a rule of its own. The field is there
whatever became of the letter, with no round and where pandoc is missing too, so that its absence
says one thing, an engine that does not know it. `written` is of this command: without
`--submission` an earlier letter is left where it stands.

A citation prints its authors and its year whatever the journal's style, and the works cited are
listed at the end. Under a numbered style the letter would count from 1, and give a work another
number than the paper does.
