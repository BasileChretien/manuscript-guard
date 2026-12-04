# Outputs a script writes are harvested, and a site's run is a receipt (Task 3, PR 4)

Not every analysis will call the emitter. A script written before the project, a colleague's
SAS program, a pipeline that writes `estimates.csv`: their numbers were typed into the
manuscript or not used. `manuscript-guard harvest` takes such an output in as a results
fragment, so that the manuscript binds them as it binds emitted ones (docs/harvest.md). It is
configured in `harvest.yaml` at the project's root (`harvest.schema.json`), an entry to an
output: `key`, `output` (`.csv`, `.tsv` or `.json`), `script`, `inputs` (each `restricted` or
`synthetic` as the emitter takes them), and optionally `row_key`, `columns`, `digits` and
`receipt` (Basile, 2026-10-28: `harvest.yaml`, not a section of paper.yaml or flags alone).
`harvest OUTPUT --script S --input I… --key K` adds an entry at the end of the file, read
back to be the entries before and the new one, as `set` writes paper.yaml; a plain `harvest`
harvests every entry again. It never runs anything.

**The reading** (`harvest/read.py`) takes three shapes and refuses the rest: a CSV or TSV with
one header row, every row as wide; a JSON object of scalars, read as the two columns `name`
and `value`, which is the table a two-column CSV with `row_key: name` gives; and a JSON array
of records, with `row_key`. A nested value, `true`, `NaN`, a member written twice, a ragged
row, and two rows or columns whose names make one key part are refused, not flattened by a
guess. A cell is read as the emitter reads a display (`contracts.values._NUMERIC_DISPLAY`):
one number with at most a unit is a number, an integer where it has no point and no
exponent, its unit kept; a comparator before one ("<5") holds it back, and its value is
recorded as none; anything else is text. Its display is its own text, stripped, unless
`digits` is given: then the number to that many places, with the sign, the commas and the
unit it was written with, and refused where it would show as nought. A JSON number's display
is its text in the file, so "1.50" stays "1.50".

**The fragment** (`harvest/fragment.py`) goes through the Python emitter: each cell a value
`<key>.<row>.<column>`, each table cell composed from it, so that a harvested fragment is
held to the emitter's rules (a text cell carrying a number no gate can trace is refused, as
`em.value` refuses it) and G2 holds it on disk as it holds an emitted one. The cells are
intermediates (`quoted: false`) and the table, `table.<key>`, is quoted, as `em.table` is.
The provenance is the emitter's, the declared script with its digest now and the inputs as
the emitter writes them, so G1 applies to them unchanged, with the emitter's `session`
dropped (it is the Python that harvested, which ran nothing), and `harvested`: the output's
path, digests and size, the entry as `spec`, and `attribution: declared`.

**G1** (`gates/harvested.py`) adds `harvested-output-changed` and `harvested-output-missing`,
failing from `analysis` as `input-changed` and `input-missing` do; and `harvest-declared`, a
warning at every stage until `verify` reproduces the fragment or a receipt covers it, as the
author decided (2026-10-28: a warning, not a failure at submission). The reproducibility
block of `check` says how many harvested files are "declared", reproduced or receipted.
`verify` deletes the declared output in its scratch copy, runs the script, harvests what it
wrote by the recorded `spec`, and compares value by value; a script that writes no output is
`rerun-failed`. `build/verify.json` records each fragment it reproduced by its digest
(`fragments_reproduced`), which is what `harvest.standing` reads, so a fragment harvested
again after the run is declared again.

**A site's receipt** (`harvest/receipt.py`). Where the custodian keeps the data at their
site, the site runs `manuscript-guard verify --receipt SITE` (Basile, 2026-10-28: an option
of `verify`, not a command of its own): each entry naming the site is run in a scratch copy,
its output deleted first, and `receipts/<site>.receipt.json` (`manuscript-guard/receipt/1`)
is written, with the site, `ran_at`, the tool's version, each run's runner and its version,
the script's path and digest, its inputs by label (the path from the project's root) with
their digests and sizes, the lockfiles' digests, each output's digest and size, and the exit
code. Nothing is written where a run fails or writes no output, where an output holds a
count the custodian's minimum forbids (G2's rule, `custodian._small`), or where
`custodian.recoverable_cells` fails; what it warns of, a count a table's total row or header
gives away, is printed and the receipt written, as `deposit` warns (Basile, 2026-10-29,
after #469). A harvested output declares no sum, so in practice it only warns. The whole
output file is read for this, every column of it, each cell as written, since the whole file
leaves the site (round 1 of #471): a column the entry does not take in is held as a count
column, since nothing shows it is none. An entry's `counts` names the columns whose cells are
counts: the whole numbers of every other column are written `count: false` and are no counts
to G2 either. In a counted column, or anywhere without `counts`, a whole number written with
a point ("3.0", as pandas writes a column with a missing value) and a number held back
("<2") are written `count: true`, and G2 holds the display to the minimum, the bound of one
held back as the emitter's `display="<2"` is (round 1 of #471). So is text with a digit,
read as `deposit` reads a table cell (`count_in_cell`) and refused where no count can be
read from it, and in a column `counts` names a number with a unit, "2 patients" (round 2). An entry's `quoted: false` (`--not-quoted`) makes the table working
output, as the emitter's `quoted` does, and G2's `unplaced-table` says so in its hint
(Basile, 2026-10-29). At the centre,
`harvest` takes the output in only where it is the one the receipt covers, with the
receipt's inputs and its digest. G1 then fails `receipt-changed` (the receipt edited or
gone), `receipt-output-mismatch` (the output not the receipt's) and `script-newer` (the
script's digest not the one the site ran, in place of the centre's own check), and an input
not at the centre is a note, `input-at-site`. `verify` passes such a fragment over, "data
held at SITE; receipt of DATE": not re-run, never reproduced. Receipts are unsigned in this
pull request, a declaration like an attestation (Basile, 2026-10-28); signatures, through
`ssh-keygen -Y verify` against each site's allowed signers, come later.
