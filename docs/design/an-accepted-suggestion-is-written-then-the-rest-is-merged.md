# An accepted suggestion is written, then the rest is merged

The first version offered an edit only where `import`'s merge would bring it back exactly,
and that merge rebuilds an edited stretch from Word's text. So an edit in a stretch that
also held emphasis, code or a link was dropped: in a Results paragraph with an italic *P*,
or an Introduction paragraph with no value in it and *E. coli* anywhere, that was every
edit. Basile chose on 2026-10-20, from the options put to him, how an accepted suggestion
and the author's own edits in the same paragraph come back together, and that an edit
inside emphasis is offered.

**The suggestion first, exactly.** For each paragraph holding a suggestion the author
accepted (its bookmark `mg-s-<n>` holds the new words, `tracked.decided`), `import` takes the
words from the sealed record, held to the document's digests of the new words and the
comment, as the answer to the finding is. It finds the old words once in the paragraph's
source and once in what the build printed, and the printed ones are the ones the document
recorded a digest of. They lie outside every binding, citation and inline construct, and
across no hard line break, which writing them would delete. The new words go into the
source there, and into the printed text, and each value's place in that is moved along by
the difference. Written, the paragraph has to be a change of words to `reworded` and read as
Word shows it. Emphasis beside the words stays as the source has it, and emphasis around
them goes round the new words: Word gives an insertion the formatting of the run it
replaces, so the author saw them so when accepting.

**Then the rest, by the usual rules.** Whatever else the author changed in that paragraph is
merged by `roundtrip.align` against the source and the printed text with the suggestions
already in them (`merge.plan_import`, `accepted`). A stretch the author left alone is kept
from that source, markup and all, as for any rewording; a stretch the author edited is
rebuilt from Word's text, as for any rewording. So the suggestion never costs markup, and the
author's own edits cost what they cost on main. Where the author changed nothing else, the
merge gives back the written source exactly. Every check `import` makes of a merge is made of
this one too, the identifier test of `_identified` among them.

**Where the words cannot be written, the paragraph is refused.** Old words no longer found
once (the source changed since the document was made, imported with `--force`), printed
words that are not the document's (the record's old words changed and sealed again), a
record that is gone, values and citations with no place (the marked build could not be
read), or a write that would not read as Word shows it: the whole paragraph is
refused, with the reason, and the finding stays open. Merging it from Word's text instead
would be the merge this design exists to avoid, and could flatten the markup the edit was
offered beside. A suggestion refused in Word, or whose bookmark holds other words, writes
nothing: Word's text there is merged as the author's own, and the finding is left to them as
before.

Considered and not built: refusing any paragraph that holds an accepted suggestion and
anything else changed, so that nothing is ever composed. It costs the author's other edits
in that paragraph, which would have to be made again in the .md, and it protects nothing the
composed merge does not: what the author's edit flattens there, it flattens on main.
