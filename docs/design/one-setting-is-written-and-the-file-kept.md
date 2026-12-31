# One setting is written, and the file kept

Eleven settings of `paper.yaml` are choices an author makes as the work goes on: `stage`,
`target_journal`, `english_variant`, `reporting_guideline`, `study_type`, `code_links`,
`review.models`, and the four that say what a deposit is, `package.licence`, `package.share`,
`package.request` and `package.doi`. Each used to be made by editing the file, which an agent does
by rewriting it, and a YAML library that loads the file and dumps it back drops every comment in it: what each
setting means, why each convention was added, the stage ladder `init` writes out.
`manuscript-guard set <key> <value…>` writes one of them and keeps every other byte
(`paper_edit.py`). It edits the text in one of three ways:

- the key is at the top level: the characters of its value are replaced, and a comment after
  it on the line stays. A list written one entry to a line, as the example's guidelines are,
  is written again in the same layout, its entries' indent and dash kept; an empty list is
  `[]` on the key's line;
- it is not, and exactly one line at the left margin reads `# key: …`, the commented example
  `init` leaves: that line becomes the setting, and a note after the value on that line
  stays, as it does for a setting. A line of that shape inside a quoted value is no comment
  and is passed over, and where there are two `set` cannot tell which was meant and leaves
  both;
- otherwise the key is added at the end of the file, with its line ending.

`review.models` and the settings of `package`, the keys under another, are replaced as the others
are, or added on a line of their own under `review:` or `package:`, or with that line at the end of
the file. A commented example of one is left. The first is what the desktop app writes when a person
picks who reads the panel, and the others what its page on the data and the code asks (R16 of its
needs, 2026-12-30).

`package.request` is sentences, and a person writes sentences over several lines, folded under `>`
or not. That one value is replaced by `set` however many lines it is on: all of them go, a `#` among
them being a word and no comment, and the comment beside the `>` stays, as do the blank lines after.

The result is then read back. It must be the settings the file held with that one key
changed, and the schema must find nothing in it that it did not find before; a file that
failed the schema elsewhere is still written, since that is `check`'s to report. Only then is
the file replaced, through a file beside it, given the old file's mode, and a rename; a
failure to write is said in a sentence, and the old file stands. A `paper.yaml` its owner
made read-only is refused first, on every system. A `paper.yaml` that is a
symbolic link, or has a second hard link, is refused: the rename would put a file of its own
in its place and leave the file it shares its text with as it was. Where a commented example
stands inside another setting's block, made a setting it would end that block: the read-back
says so, and the key is added at the end instead. What an edit of one place cannot be trusted
with is refused before any of this, and the file is left as it was: settings written as one
mapping between braces, an anchor or an alias anywhere in the file (an edit of one place can
change another through them), a key written twice in any mapping (YAML keeps the second, and
which was meant is not for `set` to guess), a value over several lines other than such a
list, a list with a comment or a blank line among its entries, which would be lost, and a
character PyYAML takes for the end of a line where `set` and an editor see none (U+0085,
U+2028, U+2029), which makes the lines `set` counts other than the lines YAML reads.

The value is checked first, and paper.yaml is read only once it passes: a stage
`policy.STAGES` names, an English `scaffold.ENGLISHES` names, a study type of the schema's,
and a journal whose profile the project or the toolkit holds or that
`journals/shortlist.yaml` gives one of its candidates as its `profile` (those files are read
for it; paper.yaml is not). A guideline is any name: its checklist is retrieved after it is
declared, and `checklist-not-retrieved` says so. Given no guideline, the list is emptied, and so
is that of the models. A model is one the panel could be read by, `provider/model` of a provider
that is built in or that this paper.yaml adds under `review.providers`, and not two that would be
filed under one name. `review.providers` is read for it, so where an entry there cannot be used no
model is set until it is put right; the list can still be emptied. A
name a reader would type as other than text is written between single quotation marks: what
PyYAML, a YAML 1.1 reader, resolves to a number, a date or a yes or no (`yes`, `2024`,
`1_000`), what the YAML 1.2 core schema's patterns do (`1e3`, `0o17`, `.inf`, `.nan`), and
the YAML 1.1 booleans in any case (`y`, `N`, `On`), since another tool may read the file by
those.

The settings of a deposit are held to what they name (`deposit/settings.py`). A licence is an
identifier of the SPDX License List, written as the list writes it, or a `LicenseRef-` of one's own.
An input is one that the results say an analysis read, and neither one it declared restricted, under
any name of the same file, nor one outside the project: `package` holds such an input back all the
same, and here it is refused before it is written. While a results file is not read none is added,
since that file may declare it restricted. A request says something: it holds a letter or a digit. A
DOI is taken from the link a repository's page gives, and a test DOI is refused, as `deposit`
refuses to write one.

Three of these changes can make a failing check pass with nothing fixed, and each is put to
the author (Basile, 2026-10-28: moving the stage back is allowed, with the hook asking
first). `set stage` to an earlier stage lists every finding that starts to fail after the
new stage, up to the old one, as not due. `set reporting_guideline` without a guideline the
paper declares now, the list emptied included, stops asking for that guideline's checklist,
and its findings go. `set target_journal` to another journal than the one declared drops the
old journal's limits and required statements, which the paper was failing or meeting. Where
an agent runs one of them, the submission guard answers "ask", and refuses it where the agent
tool cannot ask, as it does for `approve` (`set_guard.py`). Moving the stage on, adding a
guideline and choosing the first journal only add to what is checked, so they are not asked.
Nor are the English and the study type: a change of either is a change of what is asked,
G14's spelling or G12's sections, more than a release from it (Known gaps). Nor are the models:
no check passes for them, listing one sends nothing, and each sending is put to the author.
The reason names those listed now as certain only where the command opens with its one `review`,
and nothing nested in it or beside it could `set` others first; else it says that they may change.

Three more are put to the author for another reason: only they can say it. `set package.share` with
an input the paper does not list now lets a part of the data into what a repository publishes; `set
package.licence` declares terms that a published deposit keeps, and the tool chooses none; and `set
package.doi` writes the repository's answer, which an agent's own edit of the file is asked for too
(`guard_rules.py`), so that `set` is no way round it. The first of each is asked as well as a
change. Listing fewer inputs lets nothing out, and how to ask for the rest is a sentence the author
reads, so neither is asked.

The guard reads the command as text, and where it cannot say what a `set` would change, it
asks: that is the guarantee, since a guard that let a command through when unsure could be
stepped round by writing it another way. Two rounds of review each found another way of
writing a command that an earlier guard misread, one that took words apart and followed what
it understood (`2>&1` after the value, `bash -c`, `xargs`, a PowerShell expression,
`env -C`, a quoted `'set'`). So it asks by default, as the import refuses where it cannot
merge exactly. A command that holds a word naming the tool, the word `set` and one of the
six keys, anywhere and inside quotation marks too, is asked, unless the guard reads all of
it exactly: plain `cd`, `chdir`, `pushd`, `Set-Location` or `sl` steps to one folder each,
joined by `&&` or `;`; then the tool by one of its names (`manuscript-guard`, `mguard`, the
`.exe`, `python -m manuscript_guard.cli`, each with a plain folder before it); `set`, the key,
plain values and at most one `--path`; then nothing but `>` or `>>` after any descriptor's
number to a plain file, or `2>&1`, and never to a file named `paper.yaml` or `authors.yaml`.
The shell's own `set`, with options alone, is not that word where the command opens with it, alone
or after steps into a folder: `set -e; manuscript-guard check --stage drafting` is not asked.
A plain word holds letters, digits and `. _ / : + -`, and no quotation mark, no backslash and
no sign a shell expands; a folder, of a `cd` or of `--path`, may hold a backslash on Windows,
never one before a space, and never begins with `-` or `+`, so `cd -` and `pushd +1` are
asked. After a `;` the guard reads the project of the
folder a failed `cd` leaves too, where `set` would find one. Only then is the project read,
and the command let through where it moves the stage on or keeps it, adds guidelines, or
sets a first journal or the same one. Everything else is asked: another command before or
after it, `||`, a subshell, braces, a substitution, a variable, `--`, an option it does not
know, a value that is no stage, no project found, a `paper.yaml` it cannot read. A
`paper.yaml` that declares no stage is at `drafting`, the default.

`tests/test_set.py` sets each key from absent, from its commented example and from a value,
holds each refusal to a file left byte for byte, and each case of the guard to its answer.
A property of its own sets the four settings of a deposit in files that hold them in every form,
how to ask over several lines among them, and holds every other line and every comment to what it
was. A rule that loses the comment beside the `>` fails it, and so does one that takes the blank
lines after.
`tests/test_properties.py` sets each key in pairs of generated files, between which each key
is in every form (absent, commented, plain, quoted, empty, a list one entry to a line or
between brackets), one file in CRLF with a byte-order mark and the other in LF with spaces at
the ends of its lines, each with a block scalar, comments and blank lines in random places,
and lookalikes of the key (a citekey under `lookup: not_indexed:`, an indented comment, a
commented line inside a quoted title, the commented example beside a setting). The file reads
back as it should, every comment is there as often as it was, and the lines that changed,
their endings compared, are one run of the key's own: its line at the margin and the
entries below it, up to the next line at the margin. Three broken rules fail it, one that
takes the comment above the key with it, one that rewrites the first line naming the key, as
a regular expression would, and one that takes the spaces off the end of another list's
entries; two more fail the property of refusals, which asks each refusal for its own reason,
by letting an anchor or a key written twice through.
