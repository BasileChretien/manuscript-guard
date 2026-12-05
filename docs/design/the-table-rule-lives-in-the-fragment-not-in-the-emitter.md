# The table rule lives in the fragment, not in the emitter

"Tables are emitted, not written" was, for a while, a check inside the Python emitter and
nowhere else. That is a guarantee with a hole the size of a language: a rule enforced in one
emitter is a rule an author steps around by switching to another, and the results fragment
is supposed to be the contract. It was also unverifiable after the fact — edit a fragment,
re-sign it, and the cell was never looked at again.

The rule now lives in `tables.py` and runs twice. At emit time it raises, naming the call
just made, because a message about the line you are writing is worth more than a finding two
commands later. In G2 it reports findings about whatever is on disk, whoever wrote it. One
implementation, so the two cannot drift.

That required the fragment to say which cells the emitter produced, because a composed cell
and a typed one are the same characters by the time anyone reads the file. The `composed`
block records the cell, the literal part of its template, and the displays derived for it.
Plain numeric cells are recorded the same way: only the emitter knew it had formatted them,
and the tempting shortcut — let the gate accept any cell that is a single number — waves
through a 9999 typed straight into the file.

The block is a record, not a licence. Its literal text is still checked, so adding a
`composed` entry beside a typed cell does not launder it; three corruption tests do exactly
that and are caught.

With the rule off the emitter, the R package could grow `table()`, `cell()` and
`code_list()` without weakening anything, and a test asserts that the same table written in
both languages produces the same `tables` and `code_lists` blocks. It found a divergence on
its first run: R had no branch for comparator displays, so `<0.001` — a p-value too small to
state — was legal in Python and an error in R. The R function carrying a docstring promising
to mirror the Python one had been wrong for as long as it had existed, which is what such a
promise is worth without a test that exercises both on the same input.
