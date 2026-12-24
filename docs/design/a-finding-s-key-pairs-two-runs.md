# A finding's key pairs two runs

The author keeps a corpus of papers whose findings were judged true or false, and a pull
request is held to the true findings it loses. Pairing an old run's findings with a new
run's by their messages kept leaking: a message reworded, a line moved, a context window
shifted by one word, and a true finding read as lost. So every finding `check --json`,
`audit --json` and `compare --json` print carries a `key`, `gate|code|subject|digest`
(`keys.py`; Basile, 2026-11-19):

- **The subject comes from the gate**, because the context is a window of characters, not
  the sentence (`gates/vocabulary.context`). A number or a statistic as typed, its spaces,
  minus and point made one form; a short form and the part G14 reads it in, `HR@abstract`;
  a spelling's word, a notation's form, a name from the code; a G6 rule and the words it
  matched; the keys a G8 summary sentence binds; a reference entry's label; a compared
  fact as it was and is, `12.5→12.6`; a section as `parent/title`, its title as compare
  matches it after the title of the section it stands under. Two codes of gates the corpus
  does not otherwise key name one because their messages change while the finding stays
  (Basile, 2026-11-21, "Stable key first"; scheme 3): G3's `figure-colours-confused` and
  `figure-greyscale-confused`, one finding per figure per way of seeing whose message lists
  the pairs, are the figure's file from the project's root and the way,
  `figures/forest.svg@deuteranopia`; a path written outside the project that a link brings
  back inside is keyed by its resolved path from the root, `figures/f.svg@…`. One outside
  the project as written and as resolved is keyed by its name alone, `fig.svg@deuteranopia`,
  as before: a path climbing from the root to it would change with where the checkout sits
  where the manuscript names it by an absolute path, and would carry the author's folders
  (round 2 of #720). One figure inside the project is one sidecar and one file, so no two
  there share a key. The same colour check on the graphical abstract,
  `communicate check`'s COMM findings of those two codes, keys its file from the root the
  same way, `communication/graphical-abstract/concept-1.svg@deuteranopia`, and so changed
  key with them. BUILD's `tex-refused` is the file and the refusal's kind, a short fixed name
  the reader gives each place it refuses (`Refusal.kind`: `command`, `redefined`,
  `encoding`, `input-not-followed`, `makeatletter`, `conditional` and the rest),
  `manuscript/main.tex@encoding`, with the line it stands on for its sentence, so that two
  of one kind in one file are two keys.
- **The digest is of the sentence**, with its part, abstract, main or supplement: 12 hex
  characters of SHA-256 of `part|sentence`. The sentence is cut by a copy of the splitter
  frozen in `keys.py`, so that a pull request that changes the gates' splitter moves no
  key, and read in a normal form: NFKC and case folded, one minus, one quotation mark of
  each kind, no spaces, emphasis, soft hyphens or characters of no width, a line's hyphen
  joined. A moved line keeps it, and so does a re-wrapped paragraph, unless the re-wrap
  begins a line with what opens a block, `>`, `12. ` or `3) ` (Known gaps); an edited
  sentence moves it.
- **A paper-level code has no digest**, `-`: G14's short forms not defined, used before
  their definition or unused, one per form per scope; the spellings, the notation, the
  names from the code, a term avoided and G6's rates. Fixing a first use moves the finding
  to the next use, and it is the same finding.
- **A list keys as one thing**: G14's question on the short forms never defined and the
  audit's list of names from the code are `G14|abbreviation-undefined|-|-` and
  `G14|code-name-in-prose|-|-`, and each word under them keeps the key its warning has in
  `check`, so that the two commands give one key for one form.
- **An ordinal only within a sentence.** Two findings of one sentence with one subject are
  numbered by their offset, `t(29)=2.05#1` and `#2`. A number added in another sentence moves
  no key. Two identical sentences of one part have one digest, though, and the findings on
  one subject in both are numbered together, by their offsets, which `check` takes in
  different files (Known gaps). Keys still shared are the corpus tool's affair: it pairs only
  keys unique in both runs. `keys.shared` names two different findings that share a placed
  key.
- **A key, token or password in a subject is withheld** (scheme 4): a token in the prose
  that G14 takes for a name from the code is `G14|code-name-in-prose|[key withheld]
  ~79250a072c8c|-`, the digest of the subject after the mark, its spaces made one and the
  subject canonically normalised (NFC), nothing else folded, so that two tokens with no
  sentence keep two keys (`findings.Finding`); a finding copied keeps its subject as it was
  withheld. A key from the context is still the digest of what the gate quoted, the key with
  it, in `check` and, since 2026-12-24, in an audit's item made of the same finding, so no key
  of `check`'s made that way moved when it was made; a finding a gate rewords after it is
  made (the audit's escapes put back for Word, a count filled in) keeps the key of what it
  first said, where before it took the key of the words reworded. Only a finding whose text
  held a key is keyed so.
- **A code with no subject yet** falls back on a digest of its context, its message where
  it has none, each path the finding names and every folder above it left out whole and
  then any other absolute path, and says `"key_from": "context"`.
  `tests/test_finding_keys_source.py` reads the source: every finding, item and arithmetic
  disagreement made with a literal code and no subject has its code listed in
  `tests/test_finding_keys.py` with why, or its gate where the corpus never reads it, or
  where it is made where its caller keys it or its item names another code; a code made
  from a name is listed where it is made; and every note added to the audit's lists of what
  it read is a `Notice`, or made one where its file's notes are said.
  `tests/test_finding_keys.py` also runs the example, a paper with something for each family
  and the generated inputs of the `check` reading.

`keys.SCHEME` numbers the scheme the keys are made by, 1 for a commit without it: a pull
request that changes a key on purpose raises it, and `tools/corpus.py` reads it from each
run's commit (from #708): where a base's and a new run's differ it pairs their findings by
message, not by key, until the corpus is tied again (Basile, 2026-11-20).

The keys are in `--json` only: nothing an author reads changes. The differential reading
`finding keys` holds the audit's and compare's keys, and the reading `check` compares the
whole of `check --json`, so a pull request that moves a key says so in
`tests/data/differential_expected.yaml`. `tests/test_properties.py` holds that a re-wrap and
a moved line keep every key, another subject moves it, and the ordinal counts in its
sentence only, each beside a broken rule in `BROKEN`.
