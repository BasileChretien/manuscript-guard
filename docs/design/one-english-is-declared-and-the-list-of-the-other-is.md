# One English is declared, and the list of the other is somebody else's

`paper.yaml` has always said `english_variant`, and nothing held the manuscript to it. A
paper written by several hands, or revised from a draft in the other spelling, has "colour"
on one page and "color" on the next. G14's third reading reports the words spelt the way
the paper's English does not spell them.

**The list comes from VarCon, and from the part of it that was checked.** VarCon (Kevin
Atkinson and Benjamin Titze) records, for each word English spells in more than one way,
which spelling American, British and Oxford usage prefer and which others each accepts.
`tools/derive_spelling_variants.py` cuts it down to `data/spelling_variants.tsv`: about
8,400 words, each with its kind and with what the other usage writes. The source file is
not in the repository. The script names it by its SHA-256 and refuses another, so the list
is a function of a pinned source and of a script that can be read, and it is never edited
by hand. VarCon marks the clusters it has verified against dictionaries and says the rest
held numerous errors. The first derivation took them all, and run on this repository's own
documentation it reported the "et" of "et al." as the American spelling of "aet", from a
line nobody had verified; "micelle" was the American spelling of "micellae" by the same
route. So a row comes from a verified cluster, or from another only for a correspondence
the spelling itself shows: a verb in `-ise` and its noun, and the combining forms British
spelling writes with a digraph, `haem-`, `-aemia`, `-rrhoea`. Without that second door
"haemodynamic" and "bacteraemia" would be missing, and four rows in ten come through it.
It is narrow because it let the same fault back in once. The letters of a form can be
another root's: `ped-` is the child's and also the soil's, and through `paed-` the first
review found "pedogenic", the soil's word in any English, given to American usage as a
spelling of "paedogenic"; through `amoeb-` a genus, *Entamoeba*, was respelt. For a
day both forms were taken out, and "pedodontics" and "amebiasis" passed in a British
paper. Basile chose on 2026-10-08 to keep the forms and name the words, each with its
reason in the script's table of exceptions: the seven of the soil and the six of the
two genera; then, after the review of that change, the British halves American usage
writes too, "amoebiasis" beside the "amoebic" VarCon verified for both and the
zoologist's "paedomorphosis", and a handful a line pairs wrongly. Thirty-five words
for two forms is what keeping them costs. `hem-` is also the root of "hemisphere", and
no line of VarCon makes that a spelling of anything, so it needs no entry.
ATTRIBUTION.md has VarCon's terms and how the derived file meets them.

**A variant in both usages is the spelling of neither.** VarCon gives "embedding" to
both and "imbedding" as a variant in British usage and a seldom-used one in American.
The first derivation called "imbedding" British, and a hundred words with it: "useable",
"liquify", "focussed". Where the two usages prefer the same spelling and the line tags
the word for both, it writes no row.

**A word is reported only where no line accepts it.** "meter" is the American spelling of
the unit and everybody's spelling of the instrument; "program" is British for software;
"practice" is the noun in both. Acceptance is gathered over every line a word stands on,
in every cluster, verified or not, so each of these is accepted in British usage and is
never reported there. That is the cautious side, and it costs the "meter" that should have
been a "metre".

**Science writes a few words one way everywhere, and the script says which.** VarCon
records general usage. IUPAC spells sulfur with an f in any English, British medicine
prescribes estradiol under its international name, "specialty" is its word for a branch of
practice and "rigor" its word for the sign; an American paper recruits by "flyer" and
ligates an "adaptor". The script leaves these out, each with its reason beside it, and
with them the few words a line of VarCon pairs wrongly: "pyrolyses" is the plural of
pyrolysis and no British verb. That list is meant to stay short: where a field writes a
word the list gives to the other usage, the project says so, one word to an entry, under
`language: accepted_spellings:`.

**A name keeps its spelling.** "World Health Organization" is written so in a British
paper and "Centre for Evidence-Based Medicine" in an American one. Only a word in lower
case is read, or one with a capital where a sentence, a heading, a list item or a table
cell opens. So the first word of a heading is read and the rest of one in title case is
not, and a name that opens a sentence is taken for a word. Both are in Known gaps.

**It is read where the manuscript speaks**, as the vocabulary is: the sentences and
headings of every file and of the supplement, not the reference list, not a quotation set
as a block, whose spelling is its author's, and nothing the masking hides.

**And not where the wording is somebody else's.** A contributions statement names its
roles as the CRediT taxonomy spells them, "Conceptualization" and "Visualization", and a
funding statement is the funder's sentence, "the Horizon 2020 research and innovation
programme". Read like the rest, the first gave a British paper in `-ise` a
`spelling-mixed` and the second gave an American one a finding for a word it may not
change. So the spelling is not read in the sections where G14 already reports no
undefined abbreviation: contributions, acknowledgements, funding, competing interests,
found by a word in their titles, with their subsections. The vocabulary is still read
there, since a term the author gave up is the author's wherever it stands. The price is
a slip of the author's own in an acknowledgement, which passes. This reading also
hides a little more, because markup is written in American: an HTML tag, so that
`<span style="color:red">` is no word of the paper; a block of attributes that holds a
key, `{fig-align="center"}`; and the label of a reference link. A LaTeX command is not
hidden: from `drafting` on, and where pandoc is installed, `check` fails a manuscript
that holds one, unless it is a macro's definition or a layout command, which it passes.
A word joined to a digit or to an underscore, `color2`, `tumor_size`, is a
variable's name; one that stands beside an `@`, or that a dot and a letter follow, is
part of an address or a file's name; and one that follows a backslash is a macro's name
or a folder's in a path. The second review found that last rule gone with the pattern
that hid LaTeX commands, and a macro named `center` read as a word.

**Three findings.** `spelling-variant` is one word in the other spelling: once for the
word, where it first stands, with how many times it is used and what to write. When the
other usage's spellings are five or more and are used more often than the paper's own, the
likelier mistake is the line in `paper.yaml`, and one `spelling-not-as-declared` at
`paper.yaml` takes the place of them all, with the twelve most used listed. `spelling-mixed` is for a British paper alone. British usage
takes `-ise` or `-ize`, Oxford's being `-ize`, and a paper takes one: the finding is given
once, at the first word in the ending used less, with both counts. An American paper has
no such choice, so an `-ise` there is a `spelling-variant`.

**All three are warnings at every stage.** A list cannot tell "Labor", the party, from
"labor", the word misspelt, and it is a list of general English.

A journal that insists on one English says so in its profile, and G4 already reports a
paper that declares the other. G14 holds the manuscript to what the paper declares.

**A paper may declare no English, and `init` declares none unless told** (Basile,
2026-10-23). `init` wrote `english_variant: en-GB` into every new project. Fourteen real
American papers were checked so, and seven were told they broke their declared spelling,
which nobody had declared. Now `english_variant` is optional in the schema, `init` writes it
only with `--english en-GB` or `--english en-US` (any other value is refused, and the values
it takes are read from the schema), and `Project.english_variant` is None where the line is
absent. Each reader of it has a rule for a paper that has not said:

- **G14** counts the words each English writes and the other does not, and holds the paper
  to the English of the more. Where they are level, the paper's English is that of the first
  such word met, as `spelling-mixed` keeps the ending met first when the two are level. An
  `-ize` both usages write counts for neither, and a paper with no word of either hears
  nothing. The words of the fewer are then each a `spelling-variant`, which says that
  `paper.yaml` declares no English and gives both counts; `spelling-mixed` reads the endings
  of a paper that is mostly British as it does those of a British one;
  `spelling-not-as-declared` is never given, since nothing was declared.
- **One word repeated does not decide it** (Basile, 2026-11-23, "Narrow rule"). In a paper
  whose words were American, "grey" ten times outvoted nine American words of eight kinds,
  and each of those was reported. Where the more are a single different word and the other
  English has three or more different words, the paper is in the other English, and the one
  word is the `spelling-variant`, whose message gives both counts. In counting different
  words (Basile, 2026-11-24), a word with -s, -es, -ed or -ing, or -ies or -ied for its "y",
  is that word, on both sides, so "color, colors, colored" is one, "grey, greys" one repeated
  and "speciality, specialities" one; and a word of the list's kind `ise` is none of the
  three: that kind is the set whose American spelling in `-ize` is also British. A `gb` word
  that ends in `-ise` is outside it and counts, since the American of "anaesthetised" is not
  British and "prize", the American of "prise", is another word. A form joins its
  word only where what the other usage writes joins too, which over the whole list leaves
  three forms apart ("esophaguses", "oesophaguses", "matts") and joins no two words; no form
  with a doubled consonant has its base on the list. A plain count of different
  words was measured and refused: it turned two other papers and lost 14 true findings. A
  declared English is not touched, and where the two are level there is no majority to
  overturn, so the first word still decides. `spelling_edits` respells nothing in such a
  paper, as in a level one: its count and its words disagree about its English, and the
  repeated word may be the field's ("grey matter"). A paper so held to British is read as a
  British one, its endings included; one so held to American has its `-ise` word as the stray.
- **The build** gives the document `lang: en`, English with no region. Pandoc writes `en`
  into the .docx (`w:lang` in its styles, `dc:language` in its properties). Word 16 reads it
  as English with no region (LanguageID 9) and proofs it with its American dictionary:
  checked on 2026-10-23, it marked "Colour" and not "color" in a document so built, as it
  does in one with no `lang` at all, which pandoc writes as `en-US`. In LaTeX pandoc loads
  babel's `english`. Citeproc takes CSL's `en-US` locale for `en`, and the live Zotero
  build names no locale, so `zotero_word.lua` writes `en-US`, CSL's default.
- **A dataset's date**, which the emitters print when the analysis runs, is written day,
  month, year ("1 March 2024"), as `written` writes it when given no English. That order is
  the one of the two that a reader in either English reads without stopping, and it was
  already what a paper that could not be read got. The R emitter reads the line of
  `paper.yaml` and, finding none, does the same. `dataset-date-english` holds a date to that
  order and says that `paper.yaml` declares no English.
- **The review panel** is told nothing of a variant: the line "English:" is left out.
- **G4** compares a journal's `english_variant` with the paper's only where the paper
  declares one. Where the journal's profile names an English and `paper.yaml` declares
  none, G4 says so in a note, `english-variant-undeclared`, which names the English the
  journal asks for and fails no stage (Basile, 2026-10-23). It reads no word of the
  manuscript: whether the paper is written in the journal's English is G14's count, and
  G14 holds it to the English of the more words, not to the journal's.
