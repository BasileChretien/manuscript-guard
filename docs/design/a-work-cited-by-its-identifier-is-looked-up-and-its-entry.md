# A work cited by its identifier is looked up, and its entry written from the answer

Designed 2026-12-16. Four of its pull requests are built: the reader with G7's checks of an
identifier key's form, the lookup of a DOI or PMID key with its written entry, the lookup of
an arXiv identifier or an ISBN, and the confirmation at submission; the build is not.
Zotero with Better BibTeX is the first thing a newcomer has to install, and without it the
build falls back to a
`references.bib` written by hand
(`docs/install.md`). Manubot (github.com/manubot/manubot, BSD-2-Clause Plus Patent) lets an
author cite `[@doi:10.1038/nature12373]` or `[@pmid:31978945]` and fetches the reference
itself. This design does the same here. The idea is Manubot's and no code is taken from it.
It is workstream A1 of the plan of 2026-12-15, which borrows from outside repositories to make
the toolkit easier to adopt. Every fact below about pandoc or an outside service was read on
2026-12-15, with pandoc 3.9.0.2 and the services' live answers.

**Basile's answers** (question boxes, 2026-12-15):

| Question | Answer |
|---|---|
| 1. Which identifiers | DOI, PMID, arXiv and ISBN, all four in the first code PRs (the recommendation was DOI and PMID first) |
| 2. A DOI that a plain key cuts short | pandoc's braces, `[@{doi:10.1016/S0140-6736(20)30183-5}]`, not Manubot's alias file |
| 3. A live build that cites an identifier key | citeproc formats every citation; Word's Zotero fields only where every key is Zotero's |
| 4. A DOI that resolves to the wrong paper | accepted while drafting; at submission each identifier key needs a stored passage or a title confirmed by a named author |
| 5. Where an ISBN is looked up | Open Library and Wikimedia's Citoid, both asked; found where they agree on the title |
| 6. Where an arXiv identifier is looked up | DataCite, under arXiv's DOI `10.48550/arXiv.<id>`; arXiv's own API only where DataCite does not know it yet |
| 7. How a person confirms a title | a co-author's answer on the reference's item in the co-author check (the question box said "correct", which is the checker's "ok"), or `manuscript-guard sign --as <author>` |
| 8. What writes the entry | `lookup` writes it into a block of `references.bib` kept for written entries; `sync-bib` keeps the block |
| 9. An ISBN one catalogue alone has, or whose titles disagree (2026-12-16) | its entry is written, from Open Library's record where it has one, and G7 says `isbn-unconfirmed` from internal review |

The design's one idea: `lookup` writes each identifier key's entry into `references.bib` under
that key. Everything that reads the file then works unchanged: G7, the offline build, the
LaTeX build, `submit`, the co-author check, and CI. About fifty modules read
`references.bib`, and none of them has to learn a second file.

## The key

An identifier key is a citation key made of a prefix and an identifier: `doi:`, `pmid:`,
`arxiv:` or `isbn:`, in any case, then the identifier. Examples:
`@doi:10.1002/pds.1001`, `@pmid:15317031`, `@arxiv:1706.03762v1`, `@isbn:978-0-262-03384-8`.
The key keeps the form it was typed in, in the text, in `references.bib` and in the co-author
check. Its lookup record's file name escapes it as `literature/lookups.py` escapes every key
(`file_name`: `:` as `%3a`, `/` as `%2f`). The identifier inside it is compared the
way the duplicates gate (`gates/duplicates.py`) compares one: a DOI without its resolver and in
lower case, a PMID without leading zeros, an ISBN-10 as the ISBN-13 it equals. An identifier
is well formed when it passes G7's offline checks (`gates/identifiers.py`): the shape of a
DOI, a PMID of digits, one of arXiv's two forms, an ISBN with the right check digit.

**What pandoc reads**, measured with `-t json` and `--citeproc`:
- `[@doi:10.1038/nature12373]` is one key, and a full stop after a narrative key is not part
  of it.
- `[@doi:10.1016/S0140-6736(20)30183-5]` is read as the key `doi:10.1016/S0140-6736`, and
  the rest is printed as text. Citeproc warns that the key is not found.
- `[@{doi:10.1016/S0140-6736(20)30183-5}]` is read as the whole key.
- Pandoc's BibTeX reader accepts an entry key that holds `:`, `/`, `(` and `)`. It reads
  none of the file where a key holds `%`, `#`, `~`, `\`, `{`, `}`, `,`, `"`, `<` or `>`
  (2026-12-17), so an identifier key holding one, a SICI DOI's `<` among them, is refused
  (`identifier-key-unreadable`) and `lookup` writes no entry under it (Basile, 2026-12-17).

So a DOI that holds a character which ends a plain key is cited in braces (answer 2). Only a
DOI can hold one: PMIDs, arXiv identifiers and ISBNs are made of digits, letters, dots,
slashes and hyphens.

**One reader.** A key's pattern is written again in many modules, `checking/produce.py`,
`zotero/citations.py`, `text/masking.py`, `gates/data_dates.py` and `roundtrip.py` among them,
and most of them read a plain key alone. The first PR puts the braced form in one place,
`text/citekeys.py`, beside the plain one; the modules that read a plain key take both from
there, each still ending a plain key where it did, and the PR's description lists them. `text/`
and not `zotero/`, because masking imports it and `zotero/__init__.py` loads the Zotero client.
A module that knows braces already keeps its own pattern where it differs for a reason: the
Word round trip reads more keys than the plain form, so that it keeps each cited key as the
author's when a paragraph comes back from Word, and it refuses a paragraph holding a key its
patterns miss. Masking blanks a braced key just as it blanks a plain one, so a DOI's digits are
never read as one of the manuscript's numbers (G1). This closes the Known gap "A braced
citation key is read as words"
(`tests/test_datasets.py::test_a_braced_citation_key_is_passed_over_as_a_plain_one_is`).
A LaTeX manuscript
cites with `\cite{doi:10.1038/nature12373}`. There the braces of `\cite` already delimit the
key, so nothing is cut.

## The lookup

`manuscript-guard lookup` plans every cited identifier key, whether or not it has an entry.
Today `plan()` (`lookup/run.py`) passes over a key that has no entry. An identifier key's
record goes in `literature/lookups/`, under its escaped name, like any other record. It is
bound to the identifier the key names, not to an entry, because the entry is written from the
record: the record's `entry_sha256` is the digest of that identifier alone, and its
`identifiers` are the key's. `lookup` asks again for it as for any record (`_stale` in
`lookup/run.py`): where there is none, where its identifiers are not the key's, where an
answer did not come last time, and with `--again`. A record older than
`lookup.max_age_days` is G7's warning (`lookup-stale`), and `lookup` does not ask again for
it unasked. A
second key that would share the record's file name on a system that does not tell upper case
from lower case is refused, as `lookup` refuses one today.

- **A DOI** is asked as an entry's DOI is today: Crossref and OpenAlex; DataCite where
  Crossref does not know it; doi.org where neither does. The entry is written from Crossref's
  record, or else from DataCite's. DataCite's record today keeps only a title, a type and a
  year, so it will also keep the creators, the publisher and container, and the related
  identifiers. A DOI that only doi.org knows (one registered with JaLC, mEDRA or KISTI) has no
  record to write an entry from.
- **A PMID** is asked of PubMed's ESummary, as an entry's PMID is today, and the entry is
  written from PubMed's answer. Where PubMed gives the work a DOI, that DOI is also asked of
  Crossref and OpenAlex, for the notices only. The entry carries the DOI too, and
  `pmid-names-another-work` compares PubMed's title with the one Crossref holds for that DOI.
- **An arXiv identifier** is asked of DataCite under `10.48550/arXiv.<id>`, without the
  version. DataCite's answer of 2026-12-15 for 1706.03762 gave the creators with family and
  given names apart, the title, `publicationYear` and the date of each version. For 1207.7214
  it gave `version` "2", and `relatedIdentifiers` named the published version as `IsVersionOf`
  `10.1016/j.physletb.2012.08.020`. Where DataCite does not know the identifier (a paper of the
  last day or two), arXiv's API is asked: `https://export.arxiv.org/api/query?id_list=<id>`. It
  answers in Atom XML, read with `safexml`, and for an identifier it does not know it answers
  HTTP 200 with `opensearch:totalResults` 0. arXiv asks clients to send one request every three
  seconds. On 2026-12-16 it answered HTTP 429 to a request four seconds after another, and
  answered again twenty seconds later; an answer that does not come leaves the key unwritten,
  and the next `lookup` asks again. The entry names the version cited, where the key names one.
  DataCite gives the date each version was submitted (`dates`, `Submitted`, with
  `dateInformation` `v1`, `v2`), and the entry is dated by the version cited, or by the first.
  A version above the last one DataCite knows writes no entry: DataCite registers a new version
  a day or two after arXiv, and the next `lookup` asks again.
- **An ISBN** is asked of Open Library,
  `https://openlibrary.org/api/books?bibkeys=ISBN:<isbn>&format=json&jscmd=data`, and of
  Citoid, `https://en.wikipedia.org/api/rest_v1/data/citation/mediawiki/<isbn>`. Open Library
  answers a JSON object keyed `ISBN:<isbn>`, with `title`, `authors[].name`,
  `publishers[].name`, `publish_places`, `publish_date` and `number_of_pages`. Citoid answers
  a list of Zotero items, each with `itemType`, `title`, `author` or `editor` as pairs of given
  and family names, `publisher`, `place`, `date`, `edition`, `ISBN` and the catalogue it was
  read from (`libraryCatalog`: the Library of Congress or K10plus, for instance). Neither
  catalogue is an authority. For the made-up ISBN 978-1-111-11111-3, Open Library answered a
  test record titled "Abhishek test" and Citoid an unrelated Routledge book. For the third
  edition of *Introduction to Algorithms*, Citoid listed Cormen as its editor. So an ISBN
  rests on both catalogues' word only where both have it and their titles agree by G7's rule:
  each holds 85% of the other's words, Open Library's title read with its subtitle and
  without. The entry is written from Open Library's record, and Citoid's fills in the place
  and the edition where the two agree. Where one catalogue alone has it, or their titles
  disagree, the entry is still written, from Open Library's record where it has one, and G7
  says `isbn-unconfirmed` (answer 9). For ISBNs neither holds (978-0-9999999-9-8 and
  979-12-99999-99-1, measured 2026-12-16), Open Library answered `{}` and Citoid HTTP 404 with
  `{"error": "Unable to retrieve data from ISBN <isbn>"}`; Citoid's 404 without that error is
  an answer that did not come. Google Books answered HTTP 429, with a daily quota of 0, to a
  request without a key, so it is not asked.

Each answer is `found`, `absent` or `unresolvable`, under the rules this page's sibling, "A
reference is looked up once, and the answer is kept", gives for the registries asked today.
Requests to one host are at least 0.2 s apart, and to arXiv 3 s apart. What is sent is the
identifier, with the User-Agent `manuscript-guard/<version>` and the project's address.
Wikimedia's policy asks for contact details there, and it gets the project's address, never
the author's. Crossref and NCBI get the contact address they get today. The record's schema
becomes version 4, for the new answers. A record of version 3 is read as before, and the
next `lookup` asks again for it, saying why (an entry in `OLDER`).

## The entry written

After the records, `lookup` writes the block of `references.bib` that holds the written entries,
between `@comment{manuscript-guard: the entries below are written by lookup from
literature/lookups; edit nothing here}` and `@comment{manuscript-guard: end of the written
entries}`. BibTeX, biber, pandoc and the project's own readers (`literature/bibfile.py`,
`gates/citations.py`) all pass over `@comment`. The block holds one entry for each cited
identifier key whose record has something to write from, under its key and in BibLaTeX, the
format `sync-bib` writes Zotero's entries in. Its type comes from the registry's type: a journal
article is `@article`, a book `@book`, a chapter `@incollection`, a proceedings paper
`@inproceedings`, a dataset `@dataset`, a preprint (Crossref's `posted-content`) `@online`,
anything else `@misc`. Pandoc's BibLaTeX reader (3.9.0.2, measured 2026-12-16) takes no type for
CSL's `article`, the type of a preprint, and reads `@misc` as no type at all; `@online` it reads
as a web page, which prints the title, the date and the DOI. DataCite's types
(`resourceTypeGeneral`) map the same way, and `Software` is `@software`, with its version, which
pandoc prints as "V. 1.2.0". An arXiv preprint is `@online` with `eprint` and
`eprinttype = {arxiv}`, which pandoc reads as a web page at `arxiv.org/abs/<eprint>`; and a book
cited by its ISBN is `@book`, with its edition as a number: "3rd ed" is 3, which Chicago prints
as "3rd ed.". Its values are escaped for LaTeX. Crossref's `<i>`, `<sub>` and `<sup>` become `\textit`,
`\textsubscript` and `\textsuperscript`, and other markup is taken out; a tilde and a circumflex
are written as accents on nothing, `\~{}` and `\^{}`, which pandoc prints as the character and
G7 reads as no word.

A title's case is the registry's, and its words are locked as Better BibTeX locks a Zotero
title's (Basile, 2026-12-16). Pandoc lowers every capital of an English title that braces
leave free, unless the word is all capitals or mixed case: `COVID-19 in the United Kingdom`
printed as "COVID-19 in the united kingdom". So in a title in sentence case, as PubMed always
gives one and Crossref often does, each word with a capital past the first word and past a
colon is locked, `in the {United} {Kingdom}`, and a style in sentence case prints the names
as they are. A title in Title Case is written unlocked, because which of its words are names
cannot be told: locked, it is what G7's `reference-title-locked` warns of
(`literature/title_case.locked_words`), and that test decides it.

The rest of the file is not touched. An author who wants an entry other than the registry's
(a title the publisher deposited in capitals, a missing accent) writes it by hand under the
same key, outside the block. `lookup` then writes no entry for that key, and G7 checks the
hand-written entry as any other, its typed title against the registry's included.

`sync-bib` asks Zotero only for the cited keys that are not identifier keys. Today it writes
the whole file from Zotero's answer. From now on it keeps the block as it stands, and it also
keeps every entry under an identifier key outside the block: the author's hand-written
entries, which Zotero does not hold. With no other key cited, it asks Zotero nothing and
leaves the file as it is.

## What G7 says

For an identifier key, G7 says what is wrong in place of `citation-unresolved`:

| Code | When | Binds from |
|---|---|---|
| `identifier-key-malformed` | the identifier fails G7's offline checks | drafting |
| `identifier-key-cut` | a plain DOI key runs on, with no space, into text a DOI can hold, such as `(20)30183-5`; the message gives the braced form | drafting |
| `identifier-key-not-looked-up` | no record, or one not as `lookup` wrote it for the key; the hint is `manuscript-guard lookup`, with `--again` for the second | drafting |
| `identifier-key-unwritten` | a record that cannot give an entry: no registry has the identifier, an answer did not come, or only doi.org knows the DOI | drafting |
| `identifier-entries-stale` | the block is not what the records write: edited by hand, or a record newer than the block. `lookup` writes it again, asking nobody whose record is current | drafting |
| `isbn-unconfirmed` | one catalogue alone has the ISBN, or the two give titles that disagree | internal-review |
| `identifier-key-unconfirmed` | an identifier key with a written entry and no confirmation (below) | submission |

The record checks G7 makes today apply to an identifier key as they do to an entry with that
identifier, because the written entry carries it: retraction, the notices, a DOI that is not
the work, a preprint published since (for arXiv, DataCite's `IsVersionOf`), a record past its
age. Its comparisons of title, year and authors also run, and always agree, because the entry
was written from the record they compare it with. That is the risk of answer 4: a real DOI
cited for a claim the work never made. A typed DOI with an invented title is the commonest
fabrication in references an AI drafts, and here no title is typed, so nothing can disagree.

**Confirmed at submission.** Each identifier key with a written entry needs one of three
things. While drafting and in internal review the finding is demoted. Until one of them
confirms the key, its message names the registered title, first author and year, so the
author sees at every `check` which work the identifier resolved to.
- A passage, in `literature/passages.yaml`, from a sentence that cites the key, found in the
  work's stored source ("A cited statement carries the passage that supports it"), or
  recorded where the copy is kept out of git and not on this computer, which G7 counts as
  unchecked rather than failed, as it does such a passage elsewhere (Basile, 2026-12-17).
  This is the strongest of the three: someone read the work.
- A co-author's answer "ok" on the key's reference item in the co-author check (reference
  items take the default answers of `checking/items.py`, "ok", "wrong" and "unsure";
  `checks/decisions.csv` keeps the latest answer of each person), given on the item as it now
  stands. The item's digest covers the entry's fields, so a lookup that changes the title
  makes the answer one about an earlier version.
- A sign-off, `manuscript-guard sign --as <author> --finding G7/identifier/<key>`, by any
  author `authors.yaml` names. It is bound to the key and to the registered title, first
  author and year ("A named person signs what an agent must not"). `sign` has taken only the
  people a role names until now; this finding takes any author. The hooks put an agent's
  `sign` to the person, as they do for every sign-off.

`next` sends the first five codes to `literature-verify`, and `identifier-key-unconfirmed` there
too, with its hint as the step: the agent may record a passage, and the hint names the
co-author check and the sign-off, which are people's.

## The build

A Markdown manuscript whose main text or supplement cites any identifier key, or names one in
a front matter's `nocite`, is built by citeproc, against `references.bib` and the journal's CSL style, whatever mode was asked
(answer 3). A plain `build` then builds as `build --offline` does, fetches no `zotero.lua`
and asks Zotero nothing, and says so in a note: `citations-by-citeproc`, "Word's Zotero
fields need every key to be Zotero's". So an author with no Zotero runs `build` and gets a
document. Neither document has two reference lists, and citeproc numbers the main text and
the supplement as the offline build does today. When every key is Zotero's, the live build
is unchanged.

A LaTeX build (a LaTeX manuscript, or `submit --latex`) copies `references.bib` with its
block, and BibTeX or biber reads the entries under their keys. Measured on 2026-12-17 under
MiKTeX (LaTeX of 2026-11-01, biber 2.24, the biblatex of 2026-11-29), with and without
hyperref: BibTeX through natbib reads a key holding `:`, `/`, `(` and `)`, and any other
character a DOI was tried with but `,`; biber refuses a key holding `(`, `)`, `'`, `"`, `=` or
`,`. A key pandoc cannot read is refused for every paper (`identifier-key-unreadable`), which
takes in `%`, `#`, `~`, `\`, `{`, `}`, `,` and `"`. Where biber reads references.bib, in a
document of a LaTeX manuscript whose own files load biblatex with biber, its default backend,
or in a Markdown one whose journal asks for biblatex, a key holding `(`, `)`, `'` or `=` is refused as well
(`identifier-key-latex`), with a hint to cite that work under a key of the author's own; so
are most Lancet DOIs (Basile, 2026-12-17: by engine). babel's French makes `:` an active
character, and natbib loaded after it stops at the first key holding one (Known gaps).
`tests/test_latex_identifier_keys.py` compiles these keys with the TeX on the machine, in
English and in French, and CI's LaTeX job installs babel's French, BibTeX's extras and
biber for it.

The example cites one real work by its DOI, with its record and written entry committed, and
`manuscript-guard build --offline` builds it. The work is open access under a licence that
lets the example store its text, so the example's passage confirms the key at submission.

## The pull requests

Each comes with its cases in `tests/test_corruption.py`, its rows in `docs/features.yaml`
(redrawn by `python tools/feature_map.py`), its Known gaps entries and its docs (`docs/
commands.md`, `docs/install.md`: Zotero becomes optional).

1. **The reader and G7** (#1108). The one key grammar, plain and braced; masking; the identifier keys
   recognised; `identifier-key-malformed` and `-cut`. Until the second, a well-formed
   identifier key with no entry is `citation-unresolved`, as any key with no entry is: the
   hint of `identifier-key-not-looked-up` names `manuscript-guard lookup`, which looks such
   a key up only from the second, so the code comes with it. The rule reads text,
   so it comes with generated inputs (`tests/generated.py`, `tests/readings.py`,
   `tests/test_properties.py`): identifier keys of each kind, plain and braced, in brackets
   and narrative, with the marks pandoc leaves out after them, cut DOIs, in Markdown and in
   LaTeX. Each has a `BROKEN` case that fails under a dozen seeds. The corpus gate runs,
   because `audit` reads pandoc keys in a real paper's text through the same pattern.
2. **The lookup and `sync-bib`**, in three pull requests, because one grew past what one
   review can read (Basile, 2026-12-16):
   - **2a, a DOI or PMID key.** The plan for them, the record bound to the identifier, the
     block and `sync-bib`; `identifier-key-not-looked-up`, `identifier-key-unwritten` and
     `identifier-entries-stale`. The record's schema is unchanged, so a DOI only DataCite
     knows is `identifier-key-unwritten` until 2b keeps DataCite's creators. Built.
   - **2b, an arXiv identifier or an ISBN.** DataCite's creators and relations; the arXiv,
     Open Library and Citoid clients, each tested against a server on a loopback port;
     `isbn-unconfirmed`; record schema 4. A DOI only DataCite knows gets its entry here.
     Built.
   - **2c, the confirmation at submission:** `identifier-key-unconfirmed`, `sign` for any
     author, the checker's answers. Built.
3. **The build and the example.** Citeproc whenever an identifier key is cited; the LaTeX
   keys; the example's DOI. Workstream A2 (links from each figure, table and number to its
   script) also edits `build/document.py`, and whichever of the two opens second merges main
   first.

## What it does not do

Each becomes a Known gaps entry in the PR that meets it.
- Manubot's other prefixes (`url:`, `wikidata:`, `pmcid:`) and its alias file are not read.
- A DOI only doi.org knows (JaLC, mEDRA, KISTI) gets no entry. Some Japanese journals
  register with JaLC alone, and JaLC's own API could be asked in a later PR.
- arXiv's withdrawal of a paper is not read: arXiv says it in a comment, not in a field.
- An ISBN names one edition in one format. Two catalogues that agree on a title do not show
  that the edition cited is the one read.
- A written entry prints the registry's title in the registry's case. A title deposited in
  Title Case is written unlocked, so a style in sentence case lowers its names with the rest.
  To print it otherwise, the author writes the entry by hand under the same key.
