# The profile of a file of the vault, and its synthetic copy (Task F, part 3)

The agent works on `data/synthetic/<label>`, a copy drawn from a profile of the real file. Basile's
decisions of 2026-10-29: the profile is computed in the author's script (`em.profile`), run by
`vault run` and released like any output (5a), so the rule that the script reads the data and
the tool never does holds, any format the author's reader opens can be profiled, and R gives the
same bytes; the copy's columns are drawn apart, with the data dictionary's rules across
variables enforced (6a); its rows are drawn from the released profile alone, never compared with
the data (7a); it is written as CSV or TSV only (8a).

## The profile: `em.profile`

`em.profile(table, name=LABEL, read_as={...}, dataset=None)` (`vault/profile.py`; `em$profile`
in `r/manuscriptguard/R/profile.R`) reads the table through `quality.Table` and the reading
rules `quality.py` and `quality.R` share, and writes `profiles/data/<LABEL>.profile.json`
(`manuscript-guard/data-profile/1`). m is `custodian.minimum_cell_count`, refused where
`paper.yaml` declares none. For each column, in order: its name, the type read (the
dictionary's where it has the column, `typed_by: dictionary`; else read from the values: a
number, a date, a date and time, a time, or text, in that order of trying) and what is given
of it (`kind`):

- **levels**: a binary, categorical or ordinal column, or one the dictionary does not type with
  at most 50 different values that is neither a date nor every value different. Each level of
  m rows or more is given with its count, in the dictionary's order and then by its text's code
  points; the rest are folded into `other`, how many levels and their rows.
- **number**, **date**, **time**: the rows read (`n`), the values that do not read as the type
  (`unread`, for a dictionary's type), and each of the 5th, 10th, 25th, 50th, 75th, 90th and
  95th centiles that has m rows strictly below it and m strictly above. A centile is the
  smallest value whose rows at or below it are the centile's share or more, so it is a value
  some row holds; dates are read and given to the month, times to the hour, and the m rows on
  each side are counted in those units. A number also gets a mean and SD from max(m, 3) rows
  (two values and their mean and SD are the two values), and the decimal places it is most
  often written to. No centile is the smallest or largest value: m ≥ 1 rows lie beyond each
  centile given. At a minimum of 1 nothing is held back, and with few rows the centiles, the
  mean and the SD together can give the smallest and largest values back.
- **withheld**: an identifier or a text, and a column the dictionary does not type whose
  values are all different or that holds more than 50 different values that are neither
  numbers nor dates. Only its missing values, and the pattern its values share where all of
  them, m or more, share one (`AA-99999`: 9 a digit, A and a a letter, ? another letter, the
  rest as written).

Each count is printed as itself, or `quality.held_back`'s "<m" from 1 to m−1, and a missing
share only from m. The counts of a column are the table's rows, which are printed: a table of
fewer rows than m is not profiled, since its rows would be a count below the minimum, and
behind a minimum of 2 "<2" is 1.

What a reader knows of a column is the model the code holds to (`vault/disclosure.py`), and
round 2 of the review asked for it written down as a list. Each field tells a reader:

- `rows`: the table's rows, m or more; every column's counts add up to it.
- a count printed (`missing`, `unread`, `n`, a level's `count`, `other.count`): itself. A
  count printed is nought or m or more.
- a count printed "<m": one to m − 1, since nought is printed as 0 (`custodian.HELD_LEAST`).
- a count `null` beside a "<m": a count that would have been printed, so m or more; and the
  smallest of them above nought, since one is held beside wherever a count is held behind
  the minimum, and of two alike the first. So it is at most each count printed after it, and
  under each printed before it.
- `levels` of a level: a count of m or more, by that name; no other value of the column has
  m rows.
- `other.levels` k: k values of 1 to m − 1 rows each, so `other.count` is k to k(m−1). It is
  said only beside a count c printed, where c is a whole number of m − 1 and k is neither c
  nor c/(m − 1). A k `null` beside a printed c then says only that k is one of those two, and
  each folded level one row or m − 1; beside a c that is no whole number of m − 1 it says
  nothing. Beside a held count, and in a column the dictionary codes, k is never said. It is
  chosen once holding beside is done: said of a count then held beside, it would say the count
  was a whole number of m − 1 (the oracle found this, behind 3: k said of a 6 then held
  narrowed it from 6 or 7 to 6, and the missing count to 2).
- where the dictionary lists the codes, the codes not given by name are the folded values, so
  each holds 0 to m − 1 rows, `other.count` at most their number times m − 1.
- `mean` and `sd`: printed only beside `n` printed, from max(m, 3) rows. A mean is a total
  over n, and of whole numbers, or of numbers to so many decimals, few n give a total that
  prints so: beside a held `n` it would give `n` back (the fix-only round: behind 5, 1 to 97
  and 100 with two blank print 49.5204, which only 98 whole numbers total to, and so the
  missing 2; the GRIM check of `stats/granularity.py`). So no mean says nothing of a held `n`.
  `decimals`, the places the values are most often written to, is kept: printed from m rows,
  so it says `n` is m or more, and none says fewer, and it is no total over n. The centiles
  are kept too: they are values at ranks, no total over n, and say what the next entry says.
- a centile: m values below it and m above, so `n` (or a date's or time's rows read) is at
  least the fewest rows that centile is given of (`fewest_rows`).
- `pattern`: m or more values, all of that shape; left out where saying so would give the
  missing count away (six rows, five identifiers: one missing).
- `held`: what the column printed would let a reader work a count out, whatever one count was
  held beside; the missing count is held too.

Every choice of what to print is made from what is printed, so that the choice tells no more
than the list. One count is held beside wherever one is held behind the minimum, whether or
not the rows would give it away; then, where a reader still works a count out
(`disclosure.unsafe`: a count not printed with one value, or the rows of a folded level), the
column is withheld. Round 2 asked for holding to go on to a fixed point instead; that is a
choice made from counts it then hides. In 15 rows of a 9, b 5 and one c, holding a and b
leaves a reader the tables where holding b alone had still given c away, a 9 or 6, and so b 5
and c 1 or 4. Round 2's other cases: of a 10, b 10 and 4 rows of c, a is held, at most 10, and
the rows give c; six levels of one row printed beside 6 gave each level's rows; a k left
unsaid only at m − 1 said the count was m − 1. Round 1's: 98, "<5" and "<5" of 100 rows are 1
and 1; four levels of one row folded are 4; eight rows of four in rare levels and four missing
leave each 4.

`tests/test_properties.py` holds this to no model of its own
(`test_no_count_a_profile_holds_back_is_one_value_in_every_table_it_could_be`): for tables of
up to 20 rows behind minimums of 2, 3 and 4, holding every shape the reviews found, it lists
each table a reader of a column could hold, puts each through the profile, keeps those whose
profile is the one printed, and requires each count not printed, and the rows of the folded
levels and of each code, to take two values among them. A number column's tables are its own
numbers where they are as many, and otherwise numbers that print its centiles and decimals
alike (whole, or to a place, each different, with values alike below or above the centiles
given); a printed mean such tables match only by luck, so a mean beside a held `n` fails it.
Behind 5 it lists tables of 24 rows. The pinned run of ten examples took 82 and 103 s in two runs on the
author's machine under CI's flags (`-n auto -m "not timing"`), the one test on one worker.

The design said to hold back the total; that
holds nothing here, because every column's counts add up to the same rows, and any column whose
counts are all printed gives them back (accepted in round 1; in round 2 Basile chose to keep
holding and model every bound a reader can infer, over merging small groups). `vault synthesize` reads a count held back as an even
share of what the rows leave.

The file's shape is for the copy: the delimiter, decimal mark, encoding, quoting and line ending
`read_as` says, and where it names `header_of`, the delimiter most often in that file's header
line, a byte-order mark and the line ending, read from the header and no further. A date format
in `read_as["dates"]` is of `%Y %m %d %H %M %S`, read exactly in both languages, and the copy
writes the column in it.

Numbers are written as C's `%.6g`, by a JSON writer of the profile's own in each language
(`profile.dumps`, `mg_profile_json`), so Python and R write the same bytes: the shared table in
`tests/data/profile`, read as text and as `read.csv` types it, and drawn tables of every kind
of column (`tests/test_r_profile.py`). The mean is summed with `math.fsum` in Python and R's
long-double `sum`, which could differ in a last bit that `%.6g` then rounds apart: no drawn
table has shown it.

`vault init` starts `analysis/00_profile.py`, or `.R` where `analysis/` holds more R scripts
than Python ones, and never writes over one. It reads the vault's folder from
`MANUSCRIPT_GUARD_VAULT`, which `vault run` (part 2) sets, refuses to run without it, reads each
CSV or TSV with the language's own reader and hands it to `em.profile` with `header_of`; a file
of another format gets a comment saying to read it as the analysis does, and that the copy needs
it exported to CSV inside the vault.

## The synthetic copy: `vault synthesize`

`vault synthesize [LABEL ...]` (`vault/synthesize.py`), every profile released by default,
reads the profile, `design/data_dictionary.yaml` and `profiles/data/<LABEL>.synthetic.yaml`
(`manuscript-guard/synthetic/1`: a seed, and the rows to draw, the profile's or 1000 where it
holds them back), written on first use from the system's random source and kept after. It reads
no data and no vault, so anyone may run it, the agent included; the shell guard lets it through.
A profile of a format other than CSV or TSV is refused, with the advice to export to CSV inside
the vault. Each value of a row, column by column:

- a level by the counts, "other" as a level named `other`, a missing value as one more cell;
- a number, date or time: missing at its rate, else the inverse of the distribution drawn
  straight between the centiles and continued straight beyond the outer two; a number with
  fewer than two centiles evenly about its mean (half-width √3 SD). With no mean either (its
  rows read held back, or too few), it is drawn without its distribution, from the seeded
  stream so that a row drawn again for a rule draws it again, and a note names the column and
  how: evenly within the dictionary's range where it gives both ends, else about its one
  centile, else as a value of its type, from 0 over a span of 100, or from its one declared
  end over that span, the note saying "from its one end" (a count below a maximum alone from
  nought at the lowest); clamped to whichever ends are declared, a count's rounded inwards
  (`min: 40.5` is 41), whole for a count or where it is written to no decimal place. A date
  with no centile is drawn within its range, or from its one end over ten years, stopping at
  the calendar's ends, the note saying "from its one end" as a number's does, or over ten
  years from 2000; a date and time's day and clock are drawn together, to the second, so that
  a range's clock holds. A date or time with one centile is drawn about it (six months, two
  hours), a time carried round midnight rather than piled on 00:00 or 23:59. A date is kept
  within the dictionary's range however it was drawn (the last round of #491), and each is
  written in the format the profile records, a date and time with a clock drawn.
  No column is written blank unless its profile says every row is missing;
  rounded to its decimal places, a count to a whole number from nought, and kept within the
  dictionary's range; a date's day and a date and time's clock from the fraction left;
- a withheld column: its pattern, one to a row for any number of rows, letters X and its
  digits, read as one number, the row's number, after a 9 where the rows leave a digit to spare
  (`AA-99999` gives `XX-90001`); where the pattern has no digit, or too few for the rows
  (`A999` beside 1000 rows), or there is none, `SYN` and the row's number; a number the row's
  number, a date from 2000-01-01.

A column the profile holds back (`held`) is drawn from the dictionary's codes where it lists
them, evenly, with nothing missing; an identifier the dictionary gives a `pattern` is put within
it, by the pattern's opening characters or one letter for all, and where none fits, a note names
the column. A row that breaks an order or unique rule of the dictionary whose variables are all
columns of the copy is drawn again, up to 1000 times, and then the copy is refused naming the rule; a
computed rule is the script's and is said not to be held. A variable that applies only where
another holds certain codes is left empty elsewhere. Only `random.Random(seed).random()` is drawn
from, and only exact arithmetic, `math.floor`, `math.sqrt` (correctly rounded) and Python's own
formatting turn it into text, so the same profile and seed give the same bytes:
`tests/data/profile/expected.synthetic.csv` holds every platform and Python version CI runs to
them, and a property holds it over drawn profiles. The copy is written in the profile's shape
with Python's `csv` writer, a byte-order mark first only where the profile says the file had
one. Every sum of floats is `math.fsum`, since Python 3.12 changed what `sum` gives of floats.
The profile records the dictionary's dataset it is of, and the copy reads only that dataset's
entries.
## Reading the vault in the analysis: `em.vault_input` (Task F, part 2)

`em.vault_input(label)` (`emit.py`; `em$vault_input` in `emit.R`, case for case) returns the
path the script reads, so that the script never knows where the data are. With
`MANUSCRIPT_GUARD_VAULT` set, as `vault run` sets it to the folder, it is the file at that
label in the folder, recorded after the other inputs as `{"path": "vault:<label>", sha256,
raw_sha256, bytes, "restricted": true, "vault": true}`, never by the folder's path; and the
fragment's provenance gets `vault: {run, released}`, the run's id from
`MANUSCRIPT_GUARD_VAULT_RUN` (null where the variable was set by hand) and `released: false`.
Otherwise it is `data/synthetic/<label>`, declared synthetic through `add_input`, and refused
with a `FileNotFoundError` that names `vault synthesize` where the copy is not there. A label
is a path inside the folder as `design/vault.yaml` registers it: no leading slash, no drive,
no backslash, no empty, `.` or `..` part (`vault.checked_label`, `mg_vault_label`).
`results.schema.json` has `vault` on an input and on the provenance. G1's freshness skips a
`vault:` input, and `restricted-input-tracked` does not ask git about one: it is outside the
project.

## Running on the real data: `vault run`

`vault run [SCRIPT...]` (`vault/person.py`, `vault/run.py`) refuses, with nothing read of the
vault, where standard input is not a terminal; the hook refuses it to an agent (part 1). Where
no script is named it runs each file directly in `analysis/` that a runner here knows
(`verify.RUNNERS`), by name; a helper in a folder below is read by them and not run. It lists
the scripts and every script of the project (`run.script_files`: by suffix, `run.SCRIPT_SUFFIXES`,
anywhere but `results/`, `data/`, `build/`, `approvals/` and `profiles/` at the root, a hidden
folder and a library of others' code, no link followed, round 1 of #490) whose
`source_digest` is not the one the run released last recorded, with `git diff <commit> --
<path>`, the commit being the project's at that run, or "read it whole" where no run was
released; then it asks y/N (`ask_at_terminal`; no `--yes`). It refuses where `vault check`'s
probe does not say readable from this process. A script named on the command line, the
files a runner reads first (`run.RUNNER_FILES`: `.Rprofile`, `.Renviron`, `_quarto.yml`,
`_quarto.yaml`, `renv/activate.R`) and every file of `_extensions/`, are listed and recorded
wherever they are, and so is compiled code a run can load (`run.COMPILED_SUFFIXES`: `.pyc`,
`.pyo`, `.pyd`, `.so`, `.dll`, `.dylib`). The copy is made first and the list is read from it
(`run.prepare`). Each changed script's version as the run released last ran it is written
from `git show --end-of-options <commit>:./<path>` run in the project's folder, so that a
project inside a larger repository gets its own file, under `<vault>/.runs/<run>/released/`
(`run.released_version`), the commit taken only where it is git's id, 40 or 64 hex
characters, and anything git or the disk refuses giving "read <copy> whole" (fix round 3);
and the line printed is `git diff --no-index <before> <copy>`, or "read <copy> whole" where
there is none, so that the person reads the bytes that run. Both the copy and the listing read
the project by one rule, `run._NOT_COPIED` (`build`, `.git` and `__pycache__` at any depth)
and no link or junction gone through (`run._copied_path`), so that a file the copy leaves out
is no change (fix round 2). `.lua` is a script's suffix, and `_metadata.yml` or
`_metadata.yaml` in any folder is listed. At the yes the project's scripts are digested again
(`run.differs`), and one that is not the copy's, changed, gone or new, refuses the run. A no,
a Ctrl-C or a refusal removes the copy (`run.discard`, in a `finally` until the run starts),
and `prepare` removes it on anything that ends it, a Ctrl-C during the copy included; once the
run has started, anything that ends it removes the copy and leaves `log.txt` and a `run.json`
saying it did not finish, with what was moved to the outbox before then, where that record can
be written: on a full disk the run's folder may hold no record at all, and `vault release` then
says there is no such run (round 2 and the fix rounds of #490). A run that ended, every script
finished or one failed, and whose `run.json` could not be written is removed in the same way
(`run.RecordUnwritten`): where every script finished, the terminal is told so and that the run
cannot be released, with what waits in its outbox, rather than that it stopped; where one
failed, which one, and that nothing was put in the outbox; a Ctrl-C during that write is
cleaned up alike and told as a stop; and the
summary says `unrecorded`; where the outbox of a stopped run cannot be listed, the terminal is
told that, not that what it moved waits there (the last round of #490). On a disk too full
for the summary as well, `last-run.json` is still the run before's, as after a second Ctrl-C.

The run's id is its UTC time, `YYYYMMDD-HHMMSS`, with `-2` and on where taken, and runs are
ordered by the time and then the number (`run.run_key`); no other word names a run's folder. The project is
copied into `<vault>/.runs/<run>/copy/<project>/`, a folder of its own whatever the project
is called, as `verify` copies it (`verify._skip`: no `.git`,
no `build/`), and no `__pycache__/`, so that no compiled file stands in for a script listed;
`results/` is emptied wholly, and each file's size and time written are taken; where the
project's `results/` is, or holds, a link or a junction, the run is refused before anything is
copied, since emptying it would follow the link, and a copy that cannot be made whole is
refused and removed. Python runs with `-B` and `PYTHONDONTWRITEBYTECODE=1`. The scripts
are run there in order with `MANUSCRIPT_GUARD_VAULT` and `MANUSCRIPT_GUARD_VAULT_RUN` set,
standard input closed, in a process group of their own, with no time limit: the person is at
the terminal and can stop it. Their standard output and error are copied as they come to the
terminal and to `<vault>/.runs/<run>/log.txt`. The run stops at the first script that exits
other than 0. Where every one finished, each file written or changed in the copy, but Python's
compiled files and a link, a junction or another reparse point the run made, is moved into
`<vault>/outbox/<run>/` at its path, and the walk goes through no link (round 1 of #490);
where one failed, nothing is, and the run is not one to release. A run stopped before its end
writes a summary saying `stopped`, the script it stopped in with no exit code, so that the
agent never reads the run before's as this one's; where it stopped while the outputs were
moved, what was moved before then waits in the outbox, `run.json` names it, the terminal is
told, and the release refuses the run as one that did not finish (fix rounds 4 and 5). The copy is then removed, and
`<vault>/.runs/<run>/run.json` keeps the run's id, time, commit, the project's scripts by
digest, the scripts run and what went to the outbox.

The summary the agent reads, `.manuscript-guard/vault/last-run.json`
(`manuscript-guard/vault-run/1`, `vault/summary.py`), is written at once (decision 9a) and is
the only file the run writes in the project. A `.py` script is run through a wrapper written
into the run's folder, which runs it with `runpy.run_path(..., run_name="__main__")`, its own
folder first on `sys.path` and `sys.argv` its path, and where it raises anything but
`SystemExit`, writes the frames of the traceback and a `KeyError`'s key where it is a string
into the run's folder, and the exception's class and module where the module holds the
class under its name and is `builtins` or a module whose file is outside the copy; then it
prints the traceback and exits 1. The script runs in the wrapper's process, so all the
wrapper writes is the script's to forge: it is read as untrusted, and held to the project's
scripts as the copy held them before anything ran (`run.source_texts`), never to what the run
wrote (round 1 of #490). A frame is kept where its file is one of them, its line within that
file's lines and its function `<module>` or the like or a word of that file. A class is named
only where it is a built-in exception, of a set the tool computes from `builtins` in its own
process (`summary.BUILTIN_EXCEPTIONS`), and the wrapper says its module is `builtins`. Any
other class gives `"exception": "not a builtin"`, with no name and no module. Nothing the
summary names is looked for or imported: importing a module a run names runs that module's
code in the tool (`test.autotest` runs CPython's tests), and in a virtual environment a run
can plant a module in site-packages (the fix round of #490); the key where it is exactly a column name of the data
dictionary or of a released profile (`profiles/data/*.profile.json`, `columns[].name`). An R
script's last `Calls:` line in its standard error, kept in this process only, gives the names
that are words of the project's scripts before the run, the last 20, as many as the frames. No message and no value is written. The summary is checked against its
schema before it is written, and where it does not hold, only each script's path and exit code
are.

## Releasing what a run wrote: `vault release`

`vault release RUN --as PERSON` (`vault/release.py`) refuses where standard input is not a
terminal, before anything is read, and refuses a run already released, one not finished
(saying, where files were moved before it stopped, that they wait in its outbox unreleased),
and an outbox holding a link. Who releases is the data custodian where `authors.yaml` names one
(`sign_offs.holder`, `is_holder`), else any author (`approvals.find_author`) (decision 10a).
The outbox is sorted: each `results/*.json` is a results file (its `.sha256` is written again
beside it); a path `harvest.yaml` names as an entry's output is a harvested output; the plan
the run's first results froze, `design/plan.frozen.yaml`, is the plan where it holds the keys
`freeze_plan` writes and no other, the project's plan text and its digest, a time, one of the
scripts run, and not `synthetic`, and the project has none yet; anything else is a file no
check reads, profiles under `profiles/data/` among them while part 3's checks are not built.

Each results file is checked against the results schema and read whole by
`deposit.counts.small_in` (values, table cells, model and variable cards); each table, but one
a model card made, by `custodian.recoverable` for a count held back that a total gives away,
a warning; each column but the first, the one that names the rows, for values all different
over at least the larger of the minimum and two rows, a warning. Each harvested output is read
by `harvest.receipt._counts_held`, as a site's receipt reads it, its refusals refusing the
release and no sign-off taking them, and every column of it for values all different. Small
counts in the results refuse unless the data custodian has signed off
`VAULT/custodian/small-counts/<run>`, whose digest is of the run, the minimum and the SHA-256
of every results file of the outbox, and whose findings name each results file holding such a
count and neither the count nor where it is: the sign-off is kept in the project whether or not
the release follows, and counts from one to the minimum could be found from a digest of them
by trying each (round 1 of #490); `sign --finding VAULT/...` reads the outbox to work it out.
Where `custodian.restricts_sending` is true, the release is refused until the data custodian
has signed off `VAULT/custodian/agent-reads-releases`, a statement bound to nothing but itself
(decision 11a): a released file is read by the agent, and through it by its provider, and
every release prints that line, at its start and its end.

The warnings are printed; each file no check reads is asked for one by one, and released only
where the person types its path (decision 12a); then the list of what goes in is shown and a
y/N asked. A file whose path in the project, or a folder above it, is a link or a junction
refuses the release, rather than be written through (round 1 of #490). The results go into
the project at their paths with `provenance.vault.released`
set true and their digest written again, the rest copied as they are, and
`approvals/vault-releases/<run>.json` (`manuscript-guard/vault-release/1`) records who released
it, their ORCID iD where `authors.yaml` gives one, the role, when, the run's time and commit,
the analysis sources by digest, the scripts run, the vault's labels and digests the results
read, each file released with its digest, size and kind, the warnings shown, and the sign-offs
it stood on. The outbox is left as it is.

## What G1 says of results from the vault

`gates/vault.py`, run by `check` and before `package`, reads each fragment with a `vault:`
input. A label `design/vault.yaml` does not register is `vault-input-unregistered`, and a
digest other than the registered one `vault-input-changed`, both failures at every stage. A
fragment no release record holds by its path and the SHA-256 of its bytes is
`vault-result-unreleased`, a warning before internal review and a failure from it
(`policy.BINDS_AT`, as `count-below-minimum`), saying whether a record holds another digest
for it (changed since), whether it says it was released, or neither (copied by hand, or a run
outside `vault run`). A record that breaks its schema, or whose name is not its run, is a G0
`schema-violation`. The codes route to the results-binding skill, the person's to act on.
The write guard puts to the person an agent's write or edit of any file under
`approvals/vault-releases/`, JSON as the records are, and the shell guard a command that
names that folder in either shell's spelling, as it puts an approval and a sign-off: a forged
record would make `vault run` say no script changed and let an edited fragment pass G1.

The receipt's `_run_entry` put the last 400 characters of the script's standard error into
its error, and a script run on data can print a row of them: it now says how the run ended and
not what it printed.
