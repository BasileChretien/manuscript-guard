# The data are held to the dictionary, and what they held is a result

Every number in a paper traced back to the analysis, and nothing said what the data the
analysis read held: an age of 150, a code the dictionary does not list, a reaction dated
before the drug, the same report twice. A reader of the Methods could not tell whether
anyone had looked, and RECORD asks for the data cleaning methods (item 12.2). The principle
of the feasibility counts holds here: the author's script reads the data, never the tool.
The tool supplies the checks and holds the counts to the text.

**The checks run in the author's script, and publish counts.** `em.check_data(table)` in
Python, `em$check_data(table)` in R, reads `design/data_dictionary.yaml` through the loader
`check` uses (`contracts/dictionary.py`), runs the checks each entry asks for on the
variables the table has a column for, and emits each count under `quality.`:
`quality.rows`, then `quality.<variable>.missing` for every variable and, as its entry
asks, `wrong_type`, `out_of_range`, `not_allowed`, `not_matching`, `outside_period` and
`not_applicable`, then `quality.rule.<rule>` for each rule. No value of a row leaves the
script. A table is a data frame, a mapping of columns, or a list of rows as `csv.DictReader`
gives them; a dictionary that lists datasets is checked one table at a time, and the rows
are `quality.rows.<dataset>`. A variable with no column is not checked, and G16 names it.
A name a key cannot hold, a capital or a dot, is written in lower case with an underscore,
and two names that would share a key are refused. The function returns the rows each count
counted, so that the script leaves out the ones it means to and the count the Methods bind
is the count of what it left out.

**A rule is built in, or the script's own.** An `order` rule (each date no later than the
next, or each number no greater) and a `unique` rule (no two rows with the same values of
these) are checked by the emitter over the variables of one table. Anything else, a man
recorded as pregnant, a death before the first prescription, is declared by name with what
it says (`computed: true`) and found by the script, which hands the emitter one truth value
for each row. There is no expression language in the dictionary (Basile, 2026-10-21): two
parsers, one for each emitter, would have to agree on every expression, and the script
already has a language both sides of the comparison can read.

**A value is read one way in both languages.** What missing is (blank, NA, or one of the
variable's `missing` codes), what a number is (a number, or a text in decimal notation),
what a date is (a day of the calendar written `YYYY-MM-DD`, or a date), how a value is
written as text to be compared with a code (a whole number as its digits, any other to
fifteen significant digits, a truth value as "true" or "false"): each is written once, in
`quality.py`, and the R emitter's `quality.R` follows it. R reads the dictionary as the
loader does, too: the yaml package reads a plain `Y` or `n` as a truth value, where PyYAML
keeps the letter, and is told to keep it (round 1 of #389). `tests/data/quality` holds a
dictionary, a table that breaks every check at least once and the rows each count must
find, and both emitters are held to it, reading the table as text and as their own reader
types it; each way of reading a value is compared between the two languages text by text.

**None is a result the manuscript must quote,** since a dictionary of forty variables gives
two hundred counts. A count from one to below the data custodian's minimum
(`custodian.minimum_cell_count`) is printed "<5", so that the Methods can bind it and G2
passes it (Basile, 2026-10-21); the value itself stays in the results, as every count's
does. The dictionary is an input of the run: edited, it makes the counts `input-changed`,
and G1 already says so.

**G16 names what is missing from the chain.** It is silent where the project keeps no
dictionary. From the analysis stage it warns of a variable the analysis declares or a model
reads that has no entry (`not-in-dictionary`); of a dictionary nothing was checked against
(`quality-not-run`); and of an entry or a rule no count covers (`entry-unchecked`,
`rule-unchecked`). From drafting it warns where there are counts and neither the Methods
nor the supplement binds one (`quality-not-reported`). All but the first fail at
submission (Basile, 2026-10-21). A fault the checks find in the data is never a finding:
it is a count, which the paper reports and the author decides about. A dictionary that does
not read is G12's `dictionary-invalid`, and G16 says nothing of it.

The example checks its simulated reports against a dictionary of its nine variables,
the two the model reads derived first, and its Methods bind three of the counts: the rows
checked, the duplicates and the missing age groups, the last two nought, since the data
were simulated whole.

**At the design stage the counts are feasibility counts.** Checking the extract against the
dictionary counts each planned variable's missing values and the duplicates, which is what
the feasibility script counts. A result under `quality.` quiets `feasibility-not-run` as
one under `feasibility.` does, and a design round reads and is sent both: the digest of
what it read covers them, and the request lists them under their own heading. A reading
made before any data was checked stays current when the analysis checks its data later,
since it read none of those counts: it is compared with the plan's digest with them and
without them (round 1 of #389: each such reading was said to be of a changed plan).
