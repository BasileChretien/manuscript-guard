# The corruption harness

The claim "no stale number" is worth exactly as much as the evidence that the gate catches
one. `tests/test_corruption.py` is therefore adversarial rather than illustrative.

Its headline test takes **every binding in the example manuscript, one at a time, and
replaces it with the literal value it currently resolves to** — then requires that
manuscript to fail. This is the hardest form of the problem, because at the moment of
corruption the number on the page is still *correct*; it is stale only in waiting. A
checker that compares numbers against a backing set passes every one of them. This one
fails every one, because in source a results-derived number may not be a literal at all.
As of the first build: 14 distinct bindings, 14 caught.

The rest of the harness covers the other routes a number goes wrong: a hand-edited results
file, changed or deleted input data, a modified analysis script, a typo in a binding, a
malformed binding, a declared value nothing quotes, a hand-authored table, an edited
figure, a figure script that stopped reading results, one quantity emitted under two names,
and near-miss conventions such as `p < 0.37` that a laxer allowlist would wave through.

**A check that read nothing says so.** A gate that passes having read nothing is the same
failure as one that misses a number, and it happened three ways at once: `audit --strict` of
an empty paper printed "0 numeric tokens" and exited 0; `bind` said "every number in the
manuscript is accounted for" of a folder with no Markdown in it; and a manuscript kept as
`.qmd`, under `_drafts/` or behind a mistyped `paths.manuscript` failed `check` only through
the results it left unquoted, 21 findings that named everything but the folder, and passed
at the design and analysis stages. Now `audit --strict` fails a paper it read no number in,
`bind` refuses a manuscript it cannot read (exit 2), and G2 reports `manuscript-empty`, one
G0 finding that names the folder, the pattern it read and what it found there instead, in
place of the unquoted results; it fails from the drafting stage. `tests/test_reads_nothing.py`
holds every gate and every subcommand in a table: what it reads, its count, and what it does
when it reads nothing, a finding, an exit code, or a written reason why nothing is fine. A
new gate or command is not in the table and fails that test until someone decides.
