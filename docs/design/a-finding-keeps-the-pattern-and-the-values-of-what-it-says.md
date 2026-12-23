# A finding keeps the pattern and the values of what it says

Part of stage E3 of the desktop app (DESIGN.md, "The desktop app follows the engine, which says
what it can do"). The app will speak Japanese, Simplified Chinese and French, and the engine
speaks English. The stage is done when a finding can be translated without reading its message.

## Basile's answer of 2026-12-20

**A pattern and values.** A message with values in it is written as a pattern and the values by
name, and the English is made from them:

```python
say("{count} further unbound number(s) in {file}, not listed individually",
    count=loose - PER_FILE_CAP, file=path.name)
```

A translation is looked up by the pattern, and the values are put in it. What the commands print
does not change, nor do the findings' keys (`keys.SCHEME`). The package is converted area by
area, over several pull requests, with a test that counts what is left. **Rejected: one message
for each finding code**, since many codes are said in several ways. **Rejected: translating the
printed English**, which has the values in it already.

## What the build chose

**A string that remembers.** `say` returns a `Said` (`said.py`), a string with its `pattern` and
its `values`. A gate, a hook, the language server and the audit's page use it as the text it was,
so a site is converted alone. A sentence added to a `Said` with `+` is plain text again, which
the count then shows.

**A pattern is words and places.** `{name}` stands for a value and `{{` for a brace, with no
format and no conversion in it, so a front end fills one in with a single replacement in any
language. A value is a number, a text as it is shown, a sentence of its own made by `say`, for
words a translation has to change too ("its 95% interval"), or a list of these. Words that change
with a number are two patterns, "1 such file is" and "{count} such files are", since many
languages do not make a plural with a letter.

**`check --json` gives them beside the text.** A finding made with `say` has `said`, with the
`pattern` and the `values` of its `message`, its `hint` or both. A text with no values has none:
it is its own pattern, its braces doubled. A text with values and no pattern yet has none either,
and is not in the list below. The text stays where it was.

**The list is derived.** `tools/finding_patterns.py` reads the source and writes every pattern to
`data/finding_patterns.json`, as `tools/finding_codes.py` writes the codes. A translator works
from it, and a front end can tell what has no translation yet, and shows the English there.

**What is left is counted by file.** `tests/data/findings_left.json` holds how many messages and
hints of each file have no pattern yet. A test fails where a file has more than it says, and the
tool lowers a count and never raises one. A finding made new is so written with `say` from its
first day. A finding made again with other words, by `dataclasses.replace`, is counted as a new
one is, and one given through a helper of another file as one given to `Finding`. A call is of
the class or the function its own file defines or imports with `from`, under that name or
another, and of no other of the package's by that name; one made through a module imported
whole (`import ... as q`, then `q.Question(...)`) is still read by its name alone. A class made
from a finding's, as `Question` is from `Finding`, takes its message where that one does. So
what `import` says of a paragraph it leaves as it was (`merge.Refusal`, which holds no code) and
the questions `setup` asks are not counted: neither is a finding. What is put after a message,
"[not due until drafting]", has the message as a value: with its own pattern where it was made
by `say`, and otherwise as a text, which a front end looks up in the list as it does a whole
message (rounds 1 and 2 of #1204).

**The audit's notes keep theirs.** What the audit says of the files it read, such as where it
found the reference list or why it passed a file over, is a `keys.Notice`: a sentence that knows
the file or the part it is about, which its key names. It keeps the pattern and the values it was
made with, and `audit --json` gives them as it does a finding's. Its key is made of that file or
part and of no word of the sentence, so no key moved. A key withheld from the sentence is withheld
from the values, and the note still knows what it is about; the audit's item made of the note
withholds a key from its subject too, as a finding does. A `Notice(...)` given a text with no
pattern is counted among what is left, as a message is, and none is.

**A change in the values keeps the pattern.** A key or token in what a finding says is withheld,
and a hint's binding is spelled `\mg{...}` for a LaTeX manuscript. `said.reworded` makes such a
change in the values and checks that the text it gives is the text the change gives. Where they
differ, as for a password that shows only in the whole sentence, the text is kept and the pattern
and the values are dropped. So no value says what the text withholds.

## What verifies it

`tests/test_said.py`: the sentence is the English it was; a copy and a pickle keep it whole;
`--json` gains `said` and changes nowhere else, the key included; a token is withheld from the
values, nested and listed too. `tests/test_finding_patterns.py`: the list is what the source
gives, each call of `say` is given the values its pattern names, and no file has more left than
before. The suite holds the printed text and the keys, as it did.

## The order of the work

First the sentence, the list and the count, with the checks on numbers and results (G2, and G0 on
the results files). Second, G7's findings on the works cited. Where several things are wrong
with one reference, `said.in_turn` joins them with a semicolon, each keeping its own pattern;
`said.anded` puts "and" between names, and between clauses such as "has a later version". Third,
the registration, earlier papers, the newest evidence, and the results against their inputs.
Fourth, the review of the plan, of similar studies and of the manuscript, with the statistical
models and the Methods against the code; `said.ored` puts "or" between names. Fifth, what a
journal and a reporting guideline ask for (G4, G5), with the paper's declarations; a reason the
journal's profile gives in its own words stays a text. Sixth, the data: their sources, dictionary,
quality, dates and custodian, and the data availability statement with the deposit's DOI. Seventh,
`audit` and `compare` give `said` too, with what the audit's report says in its own words, of a
package and of a place in a PDF or a Word file, "page 3, line 12". An audit says a gate's finding
in its own settings: the pattern stays where only the values change, the paper's name for the
staged file's, and where the words change the text is given alone (`said.reworded`). Eighth, the
Abstract: its questions to the author, the notes on the answers given, and where the Abstract and
the Results disagree. Then the other gates, the rest of the audit (the arithmetic, the reference
list, the registration) and of compare, and what is said of a paper's settings and records, until
the count is empty.
