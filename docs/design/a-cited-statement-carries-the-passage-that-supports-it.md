# A cited statement carries the passage that supports it

The ledger holds the sentence of the source that states each number taken from it, and G7
holds the two together. A sentence that cites a work for what it says, with no number in it,
carried nothing a machine could check: the co-author's item showed the sentence and the
reference, and whether the work says it was answered from memory by whoever was asked.
CFD-Paper-Agent (github.com/Xiuyiw/CFD-SCIPaper-Agent) keeps claim-specific excerpts with
locators and support decisions for the same reason; here the excerpt is held to the stored
source.

`literature/passages.yaml` holds, for a sentence that cites a work and that work, the passage
of it that supports the sentence, copied from the stored source, and where it stands; and,
where a person has read it against the sentence, their judgement: `support` (`supports`,
`partly` or `does-not`), `judged_by` and `judged_on`. A file of its own, not value-less
entries in the ledger, whose every rule (the value in the quote, a quote too short, the
`lit.` namespace) would need an exception for them (Basile, 2026-10-20).

**A passage belongs to its sentence by the words.** An entry names its sentence by its words
and its work by the citation key, never by a file or a line, for the reason the checker's
digest leaves the line out ("What the digest covers"): a manuscript gains and loses lines
every day, and a sentence moved to the Discussion, or to the supplement, says what it said.
The words are compared folded (`statement_words`): each citation group taken out, as
`zotero/citations.py` reads one, so that a work cited beside it or a page number changed
leaves the passage where it was; typography and white space as the ledger's quotes are
folded; case; a space before a closing mark; and a final stop. A narrative citation is a word
of the sentence and stays. A sentence reworded, or no longer citing the work, leaves its
passage stale, since a passage chosen for other words need not support these, and a
co-author must not be shown it as though it did. G7 notes a stale passage (`passage-stale`),
naming as the sentence it may now be the one citing the same work that shares the most of
its words, where one shares half or more. That share decides what the note says and nothing
else.

**Each passage is looked for in its work's stored files** (`stored_files`), each read once a
run, with `quoted_in`: words left out, `[...]` or an ellipsis, and a word marked `[sic]`,
read as for a quotation in the prose. One in none of them fails from drafting
(`passage-not-in-source`), with what `placement.py` says of how near it came where the work
has one readable file and the passage leaves nothing out. One whose work has no stored copy,
or none that can be read, is a warning (`passage-unchecked`), and one of fewer than four
words is a warning (`passage-too-short`), as a ledger quote is.

**What is counted.** A cited statement is a sentence that cites, cut as the co-author's items
are (`cited_sentences`, which both read), once in a file; it carries a passage where one of
the works it cites has a passage that belongs to it. G7 counts both (`cited_statements`,
`cited_statements_with_passage`) and the passages by what it found of them. The statements
that carry none are one note while drafting and one warning from internal-review, never a
failure (Basile, 2026-10-20): a citation of the software used, or of where a method comes
from, needs no passage, and a gate that failed a paper for one would be switched off. `check`
gives the count under the literature it assures. `manuscript-guard passages` lists each
statement with the works it cites, their stored files and their passages as G7 finds them,
`--missing` those with none, for an agent drafting them; it writes nothing.

**Only a person judges a passage.** An agent may draft a passage from the stored source;
whether it supports the sentence is a reader's judgement, which the checker puts to the
co-authors and the entry records for the author. A model's name may not sign it
(`judgement-not-human`, from drafting, as for `attested_by`). `does-not` fails from
internal-review, since a draft others read should not hold a sentence a person judged its
source does not support, and `partly` is a warning. A judgement of a stale passage was of
words the manuscript no longer has: the stale note says so, and nothing else is said of it.
The plugin's write guard puts to the person an agent's edit after which the judged entries
are not the ones the file held before, word for word in their sentence, work, passage,
judgement, judge and date: a judge named, the words under a standing judgement changed, or a
judgement taken away, which would otherwise clear a `does-not` unasked (round 1 of #374). A
locator or a note changed beside it is not put to them. A Codex patch holds only the lines it
changes, so one to a file that holds a judgement outside a comment is put to the person, and
refused where the tool cannot ask. A passage that is all elision, `[...]`, holds no word to
look for and is not in its source.

**A sentence claims no more than its passage** (item 2 of the plan of 2026-11-06). A
sentence citing a work can drift from the work's strength: the work says "was associated
with", the sentence says "increases". Both are recorded, so each passage found in its
work, whose sentence the manuscript still has, is compared with that sentence as `communicate
check` compares a communication with the paper: `claims.compare_pair(passage, sentence)`,
the two read whole. A hedge, a limit or a negation of the work's dropped, a negation new, or
a word moved up the ladder is a warning (`passage-claim-stronger`), and so is a move both
ways (`passage-claim-moved`); a sentence `compare_pair` reads as claiming less than its work
says nothing. Each names the words that moved and stands on each sentence the passage belongs
to. It is a warning at every stage, like
every other claim-strength finding (D2.1), and a person's judgement is read as before and
does not change it (D2.2). A passage not found in its work fails already, one unchecked is
not yet known to be the work's words, and a stale one belongs to no sentence: none of them is
compared.

**What a co-author is shown.** The checker's item for a cited sentence shows each passage
that belongs to it, with its locator in the caption, as evidence whose words are in the
digest: a passage replaced after a co-author read it leaves their answer about one they never
saw, and the item is outstanding again. Neither what G7 found of it nor the author's
judgement is shown or digested. The first depends on the PDF reader of the machine that
built the page, which a digest must not; the second would tell a co-author the answer before
they read.
