# The AI-use statement names the models the records hold

More journals ask authors to say which AI tools they used and for what, and this toolkit is
one of those tools. Part of the answer is already on file: a reading by a model records the
provider and the model, and `import` records where a model's suggested wording was taken.
What no record holds, a model that drafted a paragraph, wrote analysis code or translated a
passage, the authors declare. G4 then holds the statement to both. Basile chose the three
terms on 2026-11-06: what the records cannot know is in a file the author fills in (D6.1),
the statement is matched by the model names the records hold (D6.2), and where the journal
asks for no statement, model use with none is a note (D6.3). He chose four more on
2026-11-07, from the options this design put to him: a reader written `provider/model` is a
model (D6.4); the statement names every model on record and every tool the authors declare
(D6.5); the authors' list is a block of `authors.yaml` (D6.6); and every kind of record
that can hold a model's work counts (D6.7), but for one since 2027-01-01, below.

## What the records show

**A model's work** is a record of one of these kinds whose author is a model. The question
put to Basile named the first four; round 1 of #579 found the other three, which D6.7's
"all model records" takes in.

| Record | Where it is filed | Who made it |
|---|---|---|
| a panel's reading of the manuscript | `review/round-<n>/` | `provenance`, `reader`, else `reviewed_by` |
| a design round's reading of the plan | `review/design/round-<n>/` | the same |
| a reading of a cited work for its currency | `literature/currency/readings/` | `provenance`, else `reader` |
| a reading of a reply in Word to a proposed change of reference | `literature/currency/replies/` | the same |
| a reading of a rendered figure | `figures/<name>.review.yaml` | `reviewed_by` |
| the terms of a recorded literature search | `literature/currency/searches/` | `terms_by` |
| an appraisal of a similar study's method against a published standard | `design/methods_review.yaml` | each appraisal's `proposed_by` |
| a conversation with the app's writing assistant (2026-12-28) | `ai-use/<day>-<name>.yaml` | `provider` and `model` |
| a reading of the journal's pages for its rules (2027-01-01), which the statement does not need | `profiles/journals/readings/<journal>/` | `provenance`, else `reader` |

**The one exception to D6.7** is the last row. A model that proposed the journal's rules was sent the
journal's public page and the type of article. It saw nothing of the paper and wrote nothing in it, so
the statement does not name it, and no gate asks for it (Basile, 2027-01-01, in [his answers on that
design](a-journal-s-rule-is-proposed-from-its-page-and-confirmed.md#what-basile-decided)). `review
--ai-use` lists it apart, so that an author whose journal wants it named can declare it. The exception
is one line, `NOT_NEEDED` in `gates/ai_use.py`.

Each of the others is use of a model in making the paper, and a journal that asks asks about all of it. A
record says a model made it in one of two ways. It has a `provenance` with a `model`, and a
`provider` where it gives one, as every reading the tool asked a provider for has; a
`provenance` with no `model` says nothing, and the record is read by its name alone. Or the
name of who made it is written `provider/model`, the form the review schema already gives a
model's reading (`openai/gpt-5.1`): no white space and at least one slash, the first part
the provider and the rest the model. A name written any other way, "Claude Code",
"claude-opus-5" or a person's, is read as a person's. The code's pull request changes the
review-panel, figure-review, literature-currency and methods-review skills, so that an
agent that does the work in the session names itself `<provider>/<model>`, with the name
its provider gives the model.

From each the check takes the provider; the model as it was asked for (`provenance.model`,
or the name after its provider); the model as the provider named it in its answer
(`model_reported`), where the record has it; the kind of record; its round or number and
its date, where it has them. Every round counts: a reading of an old draft was still a use.

**A model's wording taken** is a finding of a model reading whose `resolution` begins with
the words `import --apply` writes for an accepted suggestion, "Edited in Word as", or those
of one taken in the desktop app, "Edited in the text as". The edit
is the model's, what took it answered the finding, and both are on file. Nothing else is read
as taken: an edit the author copied into the source by hand, or accepted in Word or in the
app and answered in their own words, is not. The reading still counts, so what is taken changes
what the statement should say and not whether G4 passes.

A refused reply (`review/round-<n>/refused/`) is not read. The model was sent the
manuscript, but the reply is kept only until that reading is filed, and the model's filed
reading then counts. One never filed reached no record, and its file says that no check
counts it. That is a limit (below), not a judgement that it was no use.

## What the authors declare

The authors' list is a block of `authors.yaml`, the file the submission pack already makes
the title page and the declarations from. It is a new top-level key, and the schema, which
takes no key it does not name, gains it:

```yaml
ai_use:
  declared_by: Ada Lovelace       # a person of authors.yaml
  declared_on: 2026-11-07
  uses:
    - tool: Claude Opus 5         # as the statement names it
      provider: Anthropic         # optional
      purpose: drafting           # drafting, editing, translation, analysis-code,
                                  # literature, figures or other
      what: >-
        Suggested wording for the first draft of the Introduction; the authors rewrote
        every sentence.
```

`uses: []` under a name and a date says that the records are the whole of it. No `ai_use`
says nothing, and is not read as a declaration of none, as an empty `competing_interests`
is not. `purpose` is a fixed list so that a draft can group the uses as journals ask about
them, and `other` takes the rest, with `what` saying what it was. The block is the authors'
word: the check reads it and never writes it, and the skills ask the author for each use
rather than fill it in. `declare ai-use` writes it, in the name of the author who runs it
("An author declares the rest", below). A hook that logged what an agent edits was the other way to know
(D6.1), and it would work under one agent tool only, where this toolkit assumes none.

## How a statement names a model

By the names the records hold, not by the provider (D6.2). "OpenAI's model" and "ChatGPT"
name no model the records hold; "GPT-5.1" names `gpt-5.1`.

A name and the statement are read alike, as words and their parts, with upper and lower
case one:

- A **word** is a run of letters and digits. A point or a hyphen between two digits does
  not end it, so "4.5", "4-5" and "2.5-72b" are each one word; any other character does.
- A word's **parts** are what is left when it is cut between a letter and a digit and at
  each point or hyphen in it: `gpt4o` is "gpt", "4", "o", and "4.5" and "4-5" are each
  "4", "5". Providers write one version both ways (`claude-opus-4-5` for "Claude Opus
  4.5"), and they are read as one.
- The statement **names** the model where the name's parts stand in it in a row, from the
  first part of one of its words to the last part of one of its words, and where two
  digits the name joins with a point are in one word of the statement.

So `claude-opus-4-5` is named by "Claude Opus 4.5" and by "claude opus 4-5", and not by
"Claude 5 Opus" or "Claude Opus 4.5.1". `claude-opus-4` is not named by "Claude Opus 4.5",
`gpt-4` is not named by "GPT-4o", and `gpt-5` not by "GPT-5.1", since the name ends inside
a word of the statement there. `o3` is not named by "GPT-4o 3 times", since it would start
inside one, and `gpt-5.1` is not named by "GPT-5, 1", since the point's two digits are in
two words. Two digits a hyphen joins may stand apart, so that `qwen2.5-72b` is named by
"Qwen 2.5 72B".

Each model has several names, and the statement names it where it names any; the four
takings-away below combine, so `openrouter/anthropic/claude-opus-4-5-20251101` is named by
"Claude Opus 4.5":

- the name asked for and the name the provider reported;
- each without the provider, its last part after a slash: `openrouter/openai/gpt-5.1` is
  named by "GPT-5.1";
- each without a date stamped at its end, after a hyphen, an underscore, a point, a colon
  or an at sign: eight digits that begin `20` (`-20261001`), or four, two and two digits
  joined by hyphens that begin `20` (`-2026-10-01`);
- each without a final part `latest`, and without the tag after a colon that names a local
  model's build (`llama3.1:8b-instruct-q4_K_M` is named by "Llama 3.1").

A tool the authors declare is named by its `tool`, read in the same way.

## Where the statement is read

A profile names the statement as any required statement, with one key more:

```yaml
required_statements:
  - id: ai-use
    kind: ai_use
    pattern: '(?i)^#+\s*(use of (generative )?ai\b|declaration of (generative )?ai\b)'
    why: Name each AI tool, its version, and what it was used for.
```

`kind: ai_use` tells G4 to read what the pattern finds as well as find it. Today G4 only
asks whether a required statement's pattern matches the main text (`_check_statements`,
on `scannable(main_text)`, comments and fenced listings blanked). For an `ai_use` entry it
also cuts out what each match is in, from that same text:

- a match that starts on a heading's line, as G4's heading reader finds headings
  (`text.blocks.find_headings`, which `split_sections` reads), is a heading match, and
  takes that heading's own line and its section to the next heading of its level or above
  (`enclosed`), so `## Use of GPT-5.1` names `gpt-5.1`. A
  LaTeX manuscript's main text is its printed view, which writes each sectioning command
  as a `#` heading of its depth, so its levels are read the same way;
- any other match takes its paragraph: from the blank line before it to the blank line
  after it in the text as written, where a blanked comment's line is not blank, or to the
  start or end of the text.

The statement is every place cut out so, each read apart, so that no model is named across
two. A journal that wants the statement in the Acknowledgements, or the analysis in
the Methods and the writing in the Acknowledgements, says so in its pattern, and a model
named in either place is named.

With no such entry, or with no journal, the statement is the line and section of a heading of
the default kind, in the main text or in the supplement: a heading that holds a word for
the tool ("AI", "artificial intelligence", "generative", "language model", "LLM",
"chatbot") and a word for the statement ("use", "used", "using", "statement",
"declaration", "disclosure", "assisted", "assistance"), as "Use of AI", "AI disclosure" and
"Declaration of generative AI and AI-assisted technologies" do and "Generative models" and
"Language model performance" do not. Each word may be singular or plural.

## The findings

| Code | When | Severity |
|---|---|---|
| `ai-use-model-unnamed` | a statement is found, by the profile's `ai_use` entry or under a heading of the default kind, and a model the records hold or a tool the authors declare is not named in it | warning; a failure at submission where the statement was found by the profile's `ai_use` entry |
| `ai-use-not-stated` | the profile has no `ai_use` entry, there is no heading of the default kind in the main text or the supplement, and a model the records hold or a tool the authors declare is named nowhere in the manuscript, the supplement included | note (D6.3) |
| `ai-use-undeclared` | the profile has an `ai_use` entry and `authors.yaml` has no `ai_use` | note |
| `ai-use-record-damaged` | a record of a conversation with the writing assistant was cut short or changed since it was written, cannot be read, or is a later version's | a failure at submission |
| `missing-required-statement` | as today, for an `ai_use` entry too, its hint naming the models the records hold | a failure from internal review |

`ai-use-model-unnamed` is one finding for the statement as a whole, every place of it read
together, listing every model and tool it does not name, the spelling to use, and the
record each comes from. A statement that says "No AI tools were used" while a reading by
`gpt-5.1` is on file is this finding: what a statement says of a model is not read, only
whether it names it. Where the records show no model's work and the authors declare no
tool, there is nothing to name, and only `missing-required-statement` can be said of the
statement.

The check is one of its own in G4 (`gates/ai_use.py`), placed beside G4's others in the
list `check` runs, since the note has to run with no journal chosen. A LaTeX manuscript's
statement is read in the main text's printed view, as G4's required statements are. A paper
in no project has no records, so `audit` does not run it, and its journal report names it
among what G4 did not check there.

## The supplement

- A reading counts whatever files it read, the supplement's among them, and a wording taken
  in the supplement's document (`round-<n>-supplementary.docx`) counts as one taken in the
  paper's.
- A statement the profile requires is read in the main text, as every required statement
  is, because the journal reads it in the paper. One only in the supplement is no
  statement there (`missing-required-statement`), and where the names it lacks are found
  in the supplement, the hint says so.
- Where the profile has no `ai_use` entry, the default heading is looked for in the main
  text and the supplement alike, and a statement under one in the supplement is read as
  one in the main text is.
- With no statement, a model named anywhere in the manuscript is disclosed, so
  `ai-use-not-stated` reads the supplement too: a supplementary Methods that says the
  analysis code was written with a model's help is where that belongs.

## Drafting it

`manuscript-guard review --ai-use` prints what the records show and what the authors
declare, and writes nothing: each model with its provider and both spellings, what it did
(read the manuscript, the plan, a figure, a cited work or a reply; wrote a search's terms;
appraised a method), in which rounds and on which dates, and each finding whose wording
was taken; then each declared use. The submission-pack skill
runs it, asks the author for the uses no record can show, puts the `declare ai-use` that writes
their answer to them, and drafts the statement from both: every
model by the name the records hold, its provider, what it did, and what the authors did
with what it said. The statement goes where the profile's pattern looks. The journal-profile
skill writes the entry with `kind: ai_use` where the journal's page asks for the statement,
with the page's words under `quotes`, and the template's notes say so.

Considered and not built:

- **The statement written into the submission pack** beside `declarations.md`. Two
  statements could then disagree, and the editor reads the manuscript's.
- **A list of model families** to tell a model's free-text name from a person's. Model
  names change faster than a release, which is why no provider preset names a model either.
- **Reading what the statement says of each model.** Whether it names one is exact; what it
  says of one is a reading of prose this check does not need.

## Its limits

The code's pull request puts each of these under "Known gaps":

- A model's work recorded under a name not written `provider/model`, with no
  `provenance` that names the model, is read as a person's: "Claude Code", or a bare
  "claude-opus-5", as the example's seventeen review records and its figure review name
  their readers.
- A name that a longer name begins with, up to the end of a word, is named by it:
  "o3-mini" names `o3`, and "GPT-4o mini" names `gpt-4o`.
- Two digits a hyphen joins may stand in two words, so "Claude Opus 4, 5 times" names
  `claude-opus-4-5`; and a local model's tag may be left out, so "Llama 3.1 8B" names
  `llama3.1:70b`.
- A date stamp in any other form ("-0605", "-002") is part of the name.
- A letter before a version in the statement breaks the run of parts, so "Claude Opus
  v4.5" does not name `claude-opus-4-5`.
- Naming is all that is read, so "we did not use GPT-5.1" names `gpt-5.1`.
- With no `ai_use` entry, a heading of the default kind is the statement wherever it is: in
  a paper about language models, "Use of large language models for annotation" in the
  Methods is read as one.
- A wording the author took by hand is not counted as taken.
- A refused reply never filed is not counted, though the model was sent the manuscript.
- `ai_use` is the authors' word and is not signed. A hook puts an agent's edit of it to the
  person, and an editor or a shell command goes round the hook; nothing records what an
  agent did in a session.
- A tool declared by its product's name, "ChatGPT" or "Copilot", is held to that name;
  nothing maps a product to the model behind it.
- The covering letter and the journal's submission form, where some journals also ask for
  the statement, are not read.

## Tests

The reading of names reads text, so it is held over generated inputs: `tests/generated.py`
draws model names with versions written with a point or a hyphen, date stamps, `latest`,
local tags and provider prefixes, and statements that spell each in every way the rule
allows, beside near misses (another version, a longer number, another order, a word
between, a name that starts or ends inside a word, a point's digits in two words), one of
every kind in each example; `tests/readings.py` gains the reading, and
`tests/test_properties.py` the properties. Seven broken rules must each fail under a dozen
values of `MANUSCRIPT_GUARD_SEED`: one that drops the version, one that matches inside a
word, one that reads case, one that reads "4.5" and "4-5" as two versions, and, added in
round 1 of the code, one that keeps a date stamp, one that keeps the provider, and one that
lets a point's two digits stand in two words. The cutting
out of a section or a paragraph is held in Markdown and LaTeX, the split statement among
them. Each finding has its case in `tests/test_corruption.py`, its row in `docs/gates.md`
and its entry for `tests/test_policy.py`, and the supplement its own cases. `kind` has its
place in the journal schema, the template and the journal-profile skill; `ai_use` its place
in the authors schema and in what `init` writes; `review --ai-use` its place in
`docs/commands.md` and the tables of `tests/test_reads_nothing.py`; and the four skills
that now have an agent name itself `<provider>/<model>` say so where
`tests/test_plugin.py` reads them.

## The build writes the statement where the author places it (#805)

On a real study (the bisphosphonates paper, 25 and 26 November 2026) an agent wrote the statement
by hand from the records, and cited the toolkit by an entry of the author's with no version. Basile
chose, on 2026-11-26, a binding the author places, among that, a sentence `next` prints to paste
and a text inserted in the .docx alone: the text is in the source by reference, G4 holds it, and
the author writes their own words in its place at any time, which an agent's text in the manuscript
file would not be, and which `import` would read as an edit in the last.

`{{statement.ai_use}}` (`\mg{statement.ai_use}` in LaTeX) is a value of the namespace
(`statement.value_of`), made only where a file places it: each use `authors.yaml` declares, as "Claude
Opus 5 (Anthropic) was used for drafting the text: …", in the authors' words, one sentence for each
model on record with what its records say it did, and the sentence that cites the toolkit, in the
version that builds. Nothing is said that is not recorded: with no `ai_use` declared there is no
statement, whatever the records hold, since a reader would take the records for the whole, and G2
says why (`unresolved-binding`); with `uses: []` and no record it says that none was used, as the
declaration does. What the authors typed prints as typed: a citation or a binding in it is none.

The gates read it as they read a bound value. G2 counts no number in it; G4 reads the main text and
the supplement with it as it prints (`statement.printed_in`), so that the models it names are named;
G7 counts `manuscript-guard` as cited, by it or by the author, and where neither `references.bib` nor
Zotero holds the key, warns once (`toolkit-entry-missing`) in place of `citation-unresolved`, in a
Markdown manuscript, whose builds add the entry; in a LaTeX one, where nothing adds it, the key is
unresolved as any other. An entry `references.bib` holds in another version than the one that runs,
beside the statement that names the running one, is a warning (`toolkit-entry-outdated`). The
panel is sent it as it prints; the annotated copy marks it as written from the records.

What it says of the paper, its sentences without the one that names the toolkit's version, is in
the digest of what a built document says (`document_digest`), where a file of it binds it: a use declared
or a model's reading filed after a build makes the document stale and the approvals old, and an
upgrade of the toolkit does neither, nor makes a LaTeX values file stale (round 1 of #893). A
declared use that names no tool, or says in `what` nothing of what it did, makes no statement: left
out of it, it was a tool unsaid, and alone, a statement that none was used. `statement` is a
namespace of its own (`STATEMENT_NAMESPACE`): what it prints is bound and printed as a value, and
is no value of a communication's nor a statistic to G14.

`manuscript-guard cite` prints the entry of the version that runs, as BibTeX and CSL-JSON
(`software.py`). An offline build adds it to the bibliography where the key is cited and held by
nothing, from a file of its own under `build/.cache`, and says so, and the LaTeX `submit --latex`
writes from Markdown has it too; a live build cannot, and names the command; `sync-bib` writes it where Zotero holds none. The day of release is the one the version's
own release recorded in `data/release.json` (Basile, 2026-11-30), which each bump's `python
tools/r_version.py raise` writes, in UTC, and none is given otherwise.
CITATION.cff keeps no version.

## What the writing assistant did is recorded as it happens

The desktop app is to have an assistant that proposes changes to the text (`docs/design-0.2.md` of
its repository, rows E7, E11 and E15). Every other record of a model's work is a file somebody asked
for. A paragraph an assistant drafts goes into the text and leaves none, and what was said of it months
later was what the author remembered. So the engine keeps a record of each conversation, the eighth kind
(`ai_use_record.py`, `contracts/schemas/assistant-record.schema.json`), begun when the first message
goes out and added to when a person accepts or refuses a change. Neither the model nor the window
writes it.

**The changes, not the talk** (Basile, 2026-12-26). It holds the day, the provider, the model asked for
and each that answered; of each change accepted, the day, what it was for (drafting, editing or
translation, in the words a declaration has), its file and section, the text as the model proposed it,
and whether it was taken as proposed, in part or changed; and how many changes were refused. The
messages are nowhere in it, since co-authors open the paper's folder, and neither is a refused
change's text. A file outside the project is given by its name alone, and the computer that writes a
change by a digest.

**It is written before the text.** The accepted change is recorded with a mark, `unfinished`, that
holds the digests of the file before and after it, and what the person took in the place of which
passage; the text is written; the mark is taken off. Whenever the engine stops, no accepted change is
without its record. What a mark still there means is settled when the project is next opened ([The
person takes a change the assistant proposes](the-person-takes-a-change-the-assistant-proposes.md)). A
change whose text was not written is taken out while it has its mark, and no other ever is.

**A file is replaced whole, under a lock**, so that two writers lose nothing of each other's and a crash
leaves the record as it was. Each conversation has a file of its own, whose name holds no number: two
computers that share the folder would both take the next one.

**Half a record is not a record of less.** A YAML file cut at the end of a line still reads, with fewer
changes in it, and a statement made from that would leave the rest out. The digest at its end tells:
nothing is added to such a file and nothing is written over it, G4 fails on it at submission
(`ai-use-record-damaged`), the listing and the data name it, and no statement is made while it is there.
The model it still names is held to all the same. Where no copy of it is left, an author deletes it and
declares what the assistant did. One that is sealed and holds what this version does not know is a later
version's, and is said to be: co-authors do not all update on one day.

**What the statement says of it.** One clause for all the conversations with a model: "was used as a
writing assistant, for drafting the text and translation", or "with none of its text accepted". The
purposes are those of the changes that were accepted. A conversation with nothing accepted is said,
because a model answered it. One that nobody answered, the provider refusing the key or out of reach,
is a record and no use, as a refused reading that was never filed is none. How the changes were taken
is in the listing and the data, not in the statement.

**The model named is the one that answered** (2026-12-29, the review of #1321). For a reading the
name asked for is printed, and either name in the text is enough. A conversation can be asked for
`openrouter/auto`, which is no model, and be answered by two: the paper then named neither, and G4
was content with one of them. So each model that answered is a model on record of its own, with its
own sentence and the purposes of the changes it proposed, and the text is held to each. The name
asked for is printed where an answer gave none, and where the two are certainly one model's
(`model_names.one_model`): the same name, the provider left out, with a date or `latest` in one of them
at most, so that `claude-opus-5-6-20261101` and a reading by `claude-opus-5-6` stay one sentence.

Two copies of one conversation's record, which a synced folder makes where two computers wrote to it,
are one conversation: the listing and the data count each change once, by its name in the record.

The hooks refuse an agent's write to one, as to the other records: to a file with a record's name, and
to any other of the folder that says it is one, or would. What else an author keeps there is theirs.

## An author declares the rest

The desktop app has a page for the statement, whose reader opens no YAML file (E16 of its list,
2026-12-27). Until then `ai_use` was written by hand, and in practice by an agent: the
submission-pack skill told it to, under the author's name, and nothing put that to the author.

**What is on record, as data.** `review --ai-use --json` prints every kind of record there is with
the records in it, those with none too, so that a page draws its list from the document and a kind
added here is on it (`gates/ai_use.KINDS`); what is declared; the authors who may declare; the
statement as the paper prints it, or why there is none; and what to write in the text for it, with
the files that hold it already (`contracts/schemas/ai-use.schema.json`).

**The declaration, by a command.** `declare ai-use --as <author>` writes the block from its options:
`--tool`, `--purpose` and `--what` once for each use, in the same order, `--provider` where there is
one, or `--none`. The person is an author of `authors.yaml`, named there as `approve --as` names one,
and no model; the day is the day it runs. The block is written whole, because what an author
declares is that these are all: a use that was declared and is not given again is refused, and
taken out only with `--replace`. Every other line of the file stays, a comment inside the old
block moves above the new one, and the file is read back and refused where anything else of it
changed. A page asks with the fingerprint of what it showed: `--agreed` refuses where the records
or the declaration have changed since.

**What is typed in another form is somebody's word too.** Whoever writes the block by hand is the
likeliest to miss its form: `ai_use: We used ChatGPT for editing.`, a list of uses with no `uses`, a
`version` beside the tool. Only `uses` and `reviewed` were compared, so `declare --none` deleted
each of these with nothing said, and the paper then said that no AI tool was used (the review of
#1317). What is not read as a declaration is now given as YAML reads it
(`gates/ai_use.unread`): `declare` refuses, and with `--replace` says what it took out; the listing
and the data show it (`unread`); and the statement's reason no longer says that nothing is declared.

**It is the author's act.** The effect is `act`, as `approve`'s and `sign`'s are, so a front end
starts it for nobody. The hooks put to the person an agent's `declare` and an agent's edit of
`authors.yaml` that adds, changes or takes away `ai_use`, and refuse both where nobody can answer.
An agent may ask the author, and word the command from what they said; the author says yes to it.

**The authors answer for what the tools wrote**, where they say so. Elsevier asks that the
statement name the tool and its purpose and confirm that the authors reviewed and edited what it
gave and take full responsibility; other journals ask for the first two alone. `reviewed: true` in
the block (`--reviewed`) adds that sentence, where the statement names a tool, and without it the
statement says nothing of it: no journal's wording is put in an author's mouth.
