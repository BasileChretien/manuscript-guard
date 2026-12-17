# Measuring the gates on a corpus of real papers

The test suite holds each rule to the cases it was written for. It cannot say how often a
finding is right on papers nobody wrote for it. For that the tool is run over real papers,
a person judges each finding true or false, and every later build is measured against
those verdicts. `tools/corpus.py` does the running, the measuring and the gate, and
`tools/reading.py` measures what the audit reads of a PDF (What is read of a PDF, below).
They are for people working on manuscript-guard, not for authors of a paper.

The corpus stays out of the repository: real papers seldom have a licence that allows
copying them, and the verdicts quote their text. The tool finds it through the variable
`MANUSCRIPT_GUARD_CORPUS`, or `--corpus`.

## The corpus folder

```
corpus/<slug>/meta.json      where the paper came from, and which files are which
corpus/<slug>/files/         the paper as downloaded
report/packets/<name>.json   the findings that were judged, with the text they were judged by
report/judged/<name>.json    the verdicts
report/packets/<batch>.json  a batch of findings with no verdict, written by `unjudged` (below)
report/judges/<batch>/a.json, b.json   the two judges' verdicts on a batch
report/judged/<batch>.json   the verdicts the two judges agreed on, written by `agree`
report/judged/<batch>-disagreements.md   the rest, numbered, for the author
report/judged/<batch>-sample.md   20 agreements drawn at random, for the author to look at once
report/judged/<batch>-author.json   the author's answers on the disagreements
report/ledger.yaml           the author's decisions that re-judge a finding (below)
report/ties.yaml             each judged finding's key in a keyed run, written once by `tie`
report/ties-ambiguous.md     the judged findings `tie` left for the author to settle
report/ties-decided.yaml     the author's ties of those, read over ties.yaml
report/ties-untied.md        the judged findings no rule ties, which the matcher pairs
runs/<run>/<slug>/<report>.json   one run of one build: audit, audit-pdf, check, compare
builds/<sha9>/               a venv for each commit run, named by its sha's first nine characters
```

`meta.json` names the paper's `slug`, its `format` (`docx`, `pdf`, `latex` or `markdown`) and
its `main` file under `files/`, and may name a `pdf` of the same paper and a `v1`, an earlier version,
which `compare` sets beside the main file. Every paper is audited; a Word or LaTeX paper is
made into a project and checked as well, and of a PDF `run` writes pdftotext's text beside
the run's reports (`paper.txt`, `-enc UTF-8 -layout`) for the judges, where pdftotext is on
`PATH`. Keep the SHA-256 of each file there too, so a paper fetched again can be told from
another. A slug is its folder's name, in letters, digits,
`.`, `_` and `-`. A paper found not to be a manuscript after its findings were judged carries
`removed` (below).

Give the corpus folder its own git repository, if any, never a remote, and this
`.gitignore`:

```
corpus/*/files/
runs/
builds/
__pycache__/
CLAUDE.local.md
.claude/
*.log
```

The papers are other people's work, whose licences seldom allow passing them on, and each is
fetched again from its `meta.json` and checked against its SHA-256; runs and builds are made
again from a commit. The tool refuses a corpus folder inside the manuscript-guard checkout,
or inside the main working tree of the repository where the checkout is a git worktree, and
writes nothing there: `run` writes under the corpus's `runs/` and `builds/`, `unjudged` and
`agree` under its `report/`, and
`measure` and `gate` write to standard output or to the `--out` and `--json` paths given,
which may not be inside the checkout either, since their lists quote the papers. The only
files it writes inside the checkout are the false-alarm page's counts and the editor's
records, which quote nothing (The false-alarm page, below).

A packet is a list of papers, each with its `slug`, the `text` a judge reads, and `reports`:
for each of `audit`, `audit-pdf`, `check` and `compare`, the `findings` as that report's
`--json` gave them, and `totals`, the number of findings of each `gate/code` in that report
before any were left out of the sample. A verdict is `{slug, report, index, verdict}`, where `index` is the
finding's place in that report's list and `verdict` is `true`, `false` or `unclear`; any other
fields (`kind`, `why`, `useful`) are kept for people. Only true and false verdicts are counted.

### A paper removed after judging

A paper that turns out not to belong in the corpus, a data readme say, leaves it by a line in
its `meta.json` (Basile, 2026-11-23):

```json
"removed": {"by": "the author", "date": "2026-11-23", "why": "a data readme, not a manuscript"}
```

All three are required, each in words, and nothing else may stand there; a `removed` that
does not say them is refused, and so is a `meta.json` that cannot be read, since its paper
would pass for one still in. The verdict files are not edited. From then on:

- `run` does not run the paper and `unjudged` does not pack it. A run folder that already
  holds it is fine, and what it holds stays there.
- `measure`, `gate` and `tie` leave out its verdicts, the first ones and a batch's, on both
  sides of a gate, so that its loss can neither block a run nor flatter one. Its findings in a
  run count nowhere, among the warnings no judged finding accounts for and the gate's count of
  new findings included.
- The Markdown and the JSON of `measure`, `gate` and `tie` say so: the verdicts left out gain
  the reason `paper removed after judging` with its count, and `removed` lists each paper's
  slug, `by`, `date`, `why` and number of verdicts left out. Where no paper is removed, the
  JSON has no `removed`, and `tie`'s no `skipped`.
- No other paper's pairing moves: what tells a finding from others of its code is still read
  over every packet, the removed paper's too.
- A tie the author decided on its findings stays in `report/ties-decided.yaml`. Its form is
  checked with the rest of the file, and it is then set aside: it need not name a judged
  finding or a key of the ties' run, and it pairs nothing. A decision of the ledger that named
  only its findings shows `matched: 0`.
- Where the only verdicts left are a removed paper's, `measure` and `gate` refuse, having
  nothing to measure, and `unjudged` packs as it does for a corpus judged for the first time.

`agree` still reads a batch packed before the removal, since the two judges' files answer to
the packet, and `report/judged/<batch>.json` keeps the removed paper's agreements, which the
measure leaves out. Where `agree` runs after the removal, what goes before the author does not
hold the paper: `-disagreements.md` and `-sample.md` omit it, it takes no place in the draw of
20, and each file says how many verdicts it left out for that reason. Files `agree` wrote
before the removal keep the paper, and an answer the author gives on it is dropped when the
verdicts are read.

Where a removal is undone after `agree` ran while it was in force, delete the batch's three
files, `report/judged/<batch>.json`, `<batch>-disagreements.md` and `<batch>-sample.md`, and
run `agree` again. Otherwise a finding the two judges split on stands in no verdict file, and
`unjudged` counts it as packed.

The papers are downloaded files. The tool runs nothing with its working folder inside
`corpus/`, gives every command a time limit, and runs the build under `python -I`, which
imports nothing from the working folder or from `PYTHONPATH`.

## Judging

Run a build, put a sample of each code's findings for each paper in a packet, and give the
packets to judges with what each gate claims, from [What is checked](gates.md) and
[Auditing a paper](audit.md). A finding is true when what it says of the text holds, and
false when it does not or when its premise fails under the field's own conventions. Judges
who do not know which build gave a finding judge it more fairly. The verdicts are never
changed afterwards; a later decision goes in the ledger.

The first packets hold a sample of each code's findings. The findings no verdict accounts for
are judged since by two judges, in batches (Basile, 2026-11-21):

```bash
python tools/corpus.py unjudged 2947d2bac --name stock-2947d2bac
python tools/corpus.py agree stock-2947d2bac
```

`unjudged <run> --name <batch>` pairs the judged set with the run as `measure` does, with the
ledger and the ties, and writes `report/packets/<batch>.json`: every warning and failure of
the run that no judged finding accounts for, of a code not settled. A code is settled where
10 or more of its judged findings are loud in the run, reported or elsewhere, and 0.9 of them
or more are true; `--min-judged` and `--settled` change the two numbers. As the harness that
wrote the first packets did, it leaves out the check findings whose gate, code and message
the same paper's audit gave, and those of the codes every new project gives
(`EXPECTED_IN_NEW_PROJECT` in `tools/corpus_judging.py`). With `--base <run>` it takes
instead, of every code, those whose key is not loud in the base run's same paper and report:
what a pull request's run adds. Both runs must key by one scheme. In a corpus that holds no
verdict yet, a held-out set judged for the first time, no code is settled and every loud
finding is packed, less the same check findings. `--base` too leaves out
the harness's check findings, the audit's repeats and the codes every new project gives.
Either way it leaves out a finding whose key a batch packet of the run's scheme holds in the
same paper and report, and says how many: its verdicts may be waiting for the author, and
packed again it would be counted twice.

A batch's packet is laid out as the first ones, and each paper names its `batch`, which marks
the packet as a batch's, and its `run`, the run's `folder` and its key `scheme` too. Each
finding is as the run gave it, its `key` with it, and a G3 finding lists the `figure_files` of the run's project (under `figures/` and `manuscript/`) that its
message names, or all of them where it names none, so that a judge can look at the image. The
`text` is the run's own `main.md` of a Word paper, the LaTeX source, a Markdown paper's own
file, or the text pdftotext made of a PDF beside a run's reports; nothing is run on the
paper. `unjudged` prints the count
by code. It never overwrites a packet, and refuses a batch name that a verdict file already
has (`report/judged/<name>.json` or `<name>-author.json`), since that file would then be read
against the batch's packet.

Two judges then judge the batch apart, blind to each other and to the build, with the same
brief and the same packet. Each writes a list of verdicts in the format above, indexed into
the batch's packet, as `report/judges/<batch>/a.json` or `b.json`. `agree <batch>` refuses a
finding of the packet that either judge left out or judged twice, and writes, overwriting
none of them:

- `report/judged/<batch>.json`: the findings both judged true, or both false, with each
  judge's `kind`, `why` and `useful` (`why_a`, `why_b`, ...) and `"judges": 2`. These count
  as judged.
- `report/judged/<batch>-disagreements.md`: every finding the two judged differently or
  either judged unclear, numbered so that the author can answer by number, each with its
  paper and report, its code, its message and sentence, and both verdicts with their reasons.
  His answers go in `report/judged/<batch>-author.json`, a list of verdicts, each with `by`,
  `date` and `source`.
- `report/judged/<batch>-sample.md`: 20 agreements, or all of them where there are fewer,
  drawn with `random.Random(<batch>)`, so the same each time. After the first batch the
  author looks at them once.

A batch's verdicts are read against its own packet, `<batch>.json` and `<batch>-author.json`
against `report/packets/<batch>.json`, since the same slug, report and index stand in the
first packets for another finding; the first verdicts are read by slug as before. A batch's
verdict is paired by the key its finding carries, with no tie, where the run measured keys by
the packet's scheme, its count held to the batch's run (at the gate's new run, to the base,
where that keys so too); in a run of another scheme, by the key `tie` tied it to where the
ties hold one (Pairing by key, below), as a first verdict is; otherwise by the matcher. The
batch's run is found at its `folder`, else at `runs/<run>`; where neither is there, the count
is held to the run measured. A finding goes to one judged verdict (Basile, 2026-12-03,
"Measure PR, then redraw"): every verdict paired by a key, the first verdicts' and every
batch's, is paired before any is paired by the matcher, so that a finding a key holds, a list
a key takes whole among them, is out of every set's matcher. Each verdict paired by a key
keeps its own fate, so that a gate sees each one's loss; where two hold one finding by a key
that stands once in the run, the finding is counted once ("Count once, fates kept"): for a
true verdict before a false one ("True first"), and among those that agree, the one read
first, the first verdicts before the batches and the batches in the order of their names.
The other's row says which holds it (`held_by`), and what counts findings leaves it out: the
measure's tables, its lists of true findings gone and false ones still loud, the codes a
batch is packed by, and `counts`; what says how verdicts were paired, and what the ledger
did, counts it, as a verdict. A key family's, and a key the run
repeats, are shared as before. By the matcher the first verdicts are paired before a
batch's, so that no batch's matcher changes their fates; `counts` refuses a run where judged
warnings outnumber the run's (The false-alarm page, below), which two verdicts on one finding
made. A ledger's matcher re-judges a batch's verdict
as it does a first one; a ledger's `findings`, by slug, report and index, name first verdicts,
and with `batch: <its name>` beside them a batch's verdict, never the first verdict at its place. A finding
named that is no judged verdict, a place or a batch mistyped, re-judges nothing and is not
refused; the measure's list of decisions says so, as `matched: 0`.

The stock of the codes not settled is judged once. After that, each pull request's gate says
how many loud findings of its run have a key not loud in the base run and no verdict, and the
`unjudged ... --base ...` command that packs them for two judges.

## Running a build

```bash
export MANUSCRIPT_GUARD_CORPUS=/path/to/corpus
python tools/corpus.py run origin/main --name main-7bda66a5e
python tools/corpus.py run feat/my-branch          # runs/<its sha's first nine characters>
```

`run` installs manuscript-guard at that commit into `builds/<sha9>/`, from `git archive` of
this checkout and not editable, and runs on each paper `audit --json`, `audit --json` of the
PDF, `compare --json` against version 1, and `check --json` in a project made with
`init --from` (Word) or `init --latex`. Each step has ten minutes; a step already run for
the same commit is not run again, so a run stopped halfway goes on where it stopped. A run's
folder holds one commit: `run.json` and each paper's `steps.json` name it, and a run under a
name another commit's run already has is refused, so that a gate never reads reports of a
commit other than the one named. Without `--name`, the run is named by its commit. `--only`
takes slugs, `--jobs` the number of papers at a time.

## The four states

`measure <run>` puts each judged finding in one state:

- **reported**: a finding of the same gate and code that is the same one, as a warning or a
  failure;
- **asked**: that finding as a note or a question, or a question at the same line of the
  same file that names what the old one was about;
- **elsewhere**: another code's warning or failure at the same line of the same file that
  names what the old one was about, or for G14 another code's finding about the same short
  form (a question about it counts as asked);
- **gone**: none of those.

The same one is found one to one within each paper's report, each step for every judged
finding before the next: the same message at the same place, the same context at the same
place, the same message and context, the same message, the same context, and last the same
word at the same place or in the same part of the paper, the Abstract, the main text or the
supplement, as the message names it. The word is what the finding is about: its short form;
else a test statistic with its value as typed, "t(29) = 2.05", "F(2, 55) = 0.62",
"chi-squared(1) = 3.84" or "z = 2.10", its spacing, its minus and its point (a dot or a middle
dot) free, or failing that the P it states, never its degrees of freedom alone; else its first
words in quotes; else its first number of two characters or more. Where another finding of
the code has the same context, among the judged ones or the new ones, a context counts only
where the new message names that word, and not at all where the finding names none, since two
findings of one sentence share a context; a context no other shares is the finding's own,
whatever its counts now, unless the two name different short forms or names. A finding that
lists forms must list the old one's. A finding that lists forms,
as G14's one question does, gives each form once. Where a judged finding was the only one of
its code in its report (`totals`) and its word tells it from the others of its code in the
packets ("%" stands in every `notation-percent`, so it does not), it is found again in the
only finding of its code in the new report that names the word, wherever that stands. A new
finding taken by one judged finding is taken by no other, and a question or warning at the
same line keeps a finding only where it names its word, is of another code, and no judged
finding took it. The same file is the same path inside the paper's folder or its project.

A finding a later build says under another code at another line, as a note, reads as gone,
and a person reading the list has to see that it is not lost ([DESIGN.md](../DESIGN.md),
"Known gaps").

The report gives verdict by state, then the same with the reading notices apart, the
precision of the paper's findings still loud (reported or elsewhere), each code with the
precision of what it reports, the true findings gone, and the false ones still loud.
`--json` writes the same, finding by finding.

### Reading notices

Some findings say how the tool read the paper, not what the paper says: a part not read, or
how one was read. Losing one is not losing a finding about the paper, and they are counted
apart. These are the codes:

| Code | What it says |
| --- | --- |
| `abbreviations-passed-over` | the short forms left undefined that the audit passed over, by its list |
| `abstract-not-compared` | the Abstract was not set against the Results, and why |
| `causal-words-not-read` | a file whose causal words were not read |
| `displays-not-compared` | the tables or figures of two versions were not compared |
| `document-unreadable` | a document the audit could not read |
| `headings-read` | how the headings of a paper with none in a heading style were found |
| `lookup-missing` | cited works never looked up in a registry |
| `no-headings` | a paper with no heading, read as one text |
| `not-audited` | a part read as the reference list, or a PDF's lines placed in no section |
| `nothing-read` | the audit read no number |
| `passed-over` | a file that no paper inputs, not read |
| `reference-unchecked` | cited works with no DOI or PMID that could not be checked |
| `script-not-read` | prose in a script the gates do not read |
| `statements-without-passage` | cited statements with no recorded passage of a work they cite |
| `table-not-read` | a table whose cells were not read |
| `tables-read-as-prose` | tables read as prose in both versions |
| `tex-refused` | LaTeX the reader refused |
| `tex-words-not-read` | LaTeX words G14 does not read |
| `unreadable` | lines not read as LaTeX, or a file not read |
| `version-not-numbered` | a version whose tables or figures could not be numbered |

## Pairing by key

Every finding `check --json`, `audit --json` and `compare --json` give carries a `key`,
`gate|code|subject|digest` ([DESIGN.md](../DESIGN.md), "A finding's key pairs two runs"). Where
both runs carry keys, a judged finding is paired by its key alone (Basile, 2026-11-19), and
its message, its line and its context play no part:

- **reported**: its key stands in the new run at a warning or a failure;
- **asked**: its key stands as a note or a question, or a question lists a form under it;
- **elsewhere**: another code's warning or failure has its subject and its digest, or a
  `successor` of the ledger applies;
- **gone**: none of those.

Only a key unique in both runs pairs as it is. Where a key stands more than once in either
run, it keeps its judged findings only where its count did not fall from the base to the new
run; where it fell, every judged finding under it is gone, since which one went cannot be
told, unless none is left and it stands elsewhere. `measure` and `gate` list the judged findings under a repeated key, and those paired by a
key made from the context (`"key_from": "context"`, a code that names no subject yet), apart.
Where either run has no keys, as every run before #706 has none, a judged finding is paired by
the matcher above, as before.

Two limits come with the rules as decided. A paper-level key has the digest `-`, so a lost
finding of such a code reads elsewhere from another paper-level code about its subject, a
lost `abbreviation-undefined|HR@main|-` from an `abbreviation-unused|HR@main|-`, though the two
say opposite things. And the count rule holds a key's count to the base, and the base's to the
run of the ties: where that run is neither the base nor the new run, a key that stands twice
there and once in both of them reads gone at the base and kept in the new run, and is listed
as back though nothing came back; and where a held count hides one finding of a key going and
another coming, it reads kept.

Keys have a scheme: the package's `keys.py` names it, `SCHEME = 2` from #709 on, the first
change to the keys made on purpose, and a commit whose `keys.py` names none keys by scheme 1.
`run` records each run's scheme in its `run.json`, read from the commit's text with git and
never by importing a build; a run made before that has it read from the commit it recorded.
Ties made in a run of one scheme pair runs of that scheme only: `gate` pairs by key only where
the base, the new run and the ties share one scheme, and otherwise pairs the whole gate by the
matcher and says "keys changed scheme (1 → 2): paired by message; tie again after this
merges"; `measure` does the same for a run of another scheme. After a pull request that
raises the scheme merges, run the corpus at main and tie again against that run, with the
ties of the scheme before still in `report/ties.yaml`: `tie` keeps their keys where they
stand (Keys kept from the ties before, below).

The judged findings come from a run with no keys, so they are tied to keys, once for each scheme:

```bash
python tools/corpus.py run origin/main --name keyed-<sha9>
python tools/corpus.py tie main-2235bfe54 keyed-<sha9>
```

`tie` pairs each judged finding with a finding of the keyed run, a run of a build with keys on
the same papers, by the matcher above, and ties it to that finding's key only where the
pairing is one to one, of the same gate and code, by the same message or the same context at
its place, with no other candidate so and a key the keyed run does not repeat. Exact rules
tie more (Basile, 2026-11-20), and never where a key the keyed run repeats would be tied
alone:

- **A finding with no line** ties to the keyed finding of its gate and code with the same
  message in the same file, where that message is the only one of its code so in the
  paper's report in both runs.
- **A short form** whose candidate is a list naming it, whatever the pass that found it,
  ties to the list's entry for it in the same scope (`HR@main`), where that entry is the
  only one so and the form and scope are the only ones of its code so in the judged run;
  never where the form stands in two scopes and the judged message names neither.
- **A key family**: a judged finding whose candidates all share one key once the subject's
  ordinal is taken off (`xxxx#1` to `xxxx#4`), or all carry one repeated key, ties to that
  family, `family: true`. The count rule then reads the family's count: where it falls from
  the base, every judged finding tied to it is gone. Never where the candidates differ by
  more than the ordinal.
- **Twins of one verdict**: judged findings of one report alike in gate, code, message and
  place, of one verdict, with as many distinct candidate keys as there are of them, tie one
  to one, the candidates in order of their place (of their keys where one has no column) and
  the judged findings in order of index. Their verdict is one, so the order changes no
  measure. Never where their verdicts or their numbers differ.

A batch's verdicts carry keys of their run's scheme, so after a raise of the scheme they too
are tied (Basile, 2026-11-21): the same `tie` ties the verdicts of each batch whose packet
keys by another scheme than the keyed run, by the same rules, the batch's own run (found as
`measure` finds it, at the packet's `folder`, else at `runs/<run>`) standing for the judged
run. A batch whose run is at neither is left untied, its verdicts for the matcher, and `tie`
says so, on the console and in `report/ties-untied.md`, its verdicts counted with the
batches'. A batch of the keyed run's own scheme is not tied: its verdicts are paired by the
keys they carry, as before.

### Keys kept from the ties before

A raise of the scheme changes some keys, seldom most, while the findings' messages go on
changing with the rules: tied again by message alone, a judged finding whose finding now says
otherwise is left untied, though its key still stands, and every gate then reads it gone at
the base. So a judged finding the passes leave untied is tied to the first of these keys
that stands once in the keyed run (Basile, 2026-12-03, "Earlier tie, then own key" and
"Passes first, keys fill gaps"):

1. the key `report/ties.yaml` tied it to, the ties `tie` replaces: a first verdict's where
   those ties were made from the same judged run, a batch's where its packet still names the
   run and scheme they were made from, and either only where the passes, run again on the
   judged findings as they are now against the run those ties were made in, still tie it to
   that key; never a key family's. A batch packed again under its name holds at an index
   another finding, which the passes tie to another key, whatever it shares with the first:
   its code, its message at another place, its form in another part of the paper;
2. for a batch's verdict, the key it carries from its own run.

The tie says `earlier tie` or `own key`. The passes come first: a tie of theirs stands, and
no judged finding keeps a key they tied another to. Never a key whose subject carries an
ordinal (`xxxx#2`), which moves when a finding of the same subject is added to its sentence
and may then name another finding. Where two judged findings of one report would keep one
key, neither does. A key that stands twice is kept by no one. A tie made so depends on the
ties it replaced, which the corpus's git keeps.

A key kept so is not held at the next `tie`: the passes did not tie the judged finding in
the run it was kept in, which is why it was kept, and they do not when run there again. The
judged finding is then tied by the passes or by its batch's own key, or left untied.

Measured on the corpus at `main-5e6555da9`, tied again from the scheme-3 ties: 1489 first
verdicts tied where the passes alone tie 1430, 59 by their earlier tie, and more of each
batch's; of the true findings, 1601 reported and 126 gone where the passes alone give 1578
and 148, and 22 of the 23 true findings the passes alone left gone, each still in the run,
reported again.

Each tie goes to `report/ties.yaml`, `{slug, report, index, key, how}` and `family` for a
family, under the name of the keyed run; a batch's under `batches`, by the batch's name, with
the batch's `judged_run` and `scheme`. They are kept in the one file because they are made in
the one keyed run, of one scheme, by one command: `measure` and `gate` read a batch's ties
where they read the first ones, only where every run measured keys by the ties' scheme, and
refuse a batch's ties where its packet now names another run or scheme than the ones they
were made from. Only those two are compared: a batch packed again under its name from the
same run at the same scheme passes, and its old ties would apply at the new packet's
indices, so such a batch is tied again before `measure` or `gate`. A judged finding no rule settles, with several candidates or a repeated key,
goes to `report/ties-ambiguous.md` with its verdict, its message and the candidates' keys and
messages, a batch's verdict with its batch's name first and the run it was judged in named
above, the counts of the first verdicts and the batches' apart, for the author to decide by
hand. A decision goes in `report/ties-decided.yaml`, a list of `{slug, report, index, key, by,
date}`, `batch` too for a batch's verdict, the key null where no keyed finding is the judged
one (it then reads gone in a keyed run) and `family: true` for a key family; `measure` and
`gate` read it over the ties, and refuse a decision whose judged finding is not one of the
judged set, whose key is not in the run of the ties, or that names a batch of the ties' own
scheme, whose verdicts are paired by the keys they carry.
The rest, with no candidate, a candidate another judged finding took, a weaker pass or a
finding of another code, go to `report/ties-untied.md` and stay for the matcher.
`tie` changes no verdict and no decision of the ledger. `measure` and `gate` read the ties for
a keyed run: a tied finding is paired by its key, its count held to the one in the run the
ties were made in (`measure`) or in the base (`gate`), and an untied one by the matcher, among
the findings no key took.

## The ledger

`report/ledger.yaml` holds the author's decisions that change what a finding should be:

```yaml
decisions:
  - id: placement-marker-no-slot
    date: 2026-11-11
    by: the author
    what: "[INSERT FIGURE 2]" is a placement marker, not an unfilled placeholder
    source: DESIGN.md, "A placement marker is no slot"
    rejudge:
      verdict: "false"
      findings:                       # by key ...
        - {slug: pdf-socio-A3, report: audit, index: 3}
      match:                          # ... or by a matcher on the judged finding
        - {gate: G6, code: model-artefact, message: '\[INSERT FIGURE \d+\]'}
  - id: abstract-question-successor
    date: 2026-11-16
    by: the author
    what: the audit asks where no Abstract or no Results is found
    source: "#697"
    successor:
      from: audit/abstract-not-compared
      to: [audit/question-no-abstract, audit/question-no-results]
      scope: paper
  - id: entry-cited-by-nothing
    date: 2026-11-25
    by: the author
    what: the text cites nothing by number, so no entry of its list is cited
    source: "#782"
    accepted:
      findings:
        - {slug: docx-example-1, report: audit, index: 14}
  - id: abstract-ends-at-keywords
    date: 2026-11-25
    by: the author
    what: a PDF's Abstract ends at its Keywords line, so its short forms are the main text's
    source: "#783"
    moved:
      findings:
        - {slug: pdf-example-2, report: audit-pdf, index: 6,
           to: "G14|abbreviation-unused|ABC@main|-", scheme: 2}
```

Each decision has an `id`, a `date`, who made it (`by`), one line on `what` it decides, its
`source` (a pull request or a section of DESIGN.md), and one of four kinds:

- A `rejudge` gives the findings it names a new verdict, by key or by a matcher of `gate`,
  `code`, `slug`, `report` and a regular expression on the `message`; the verdict file is
  left as it was.
- A `successor` says that a finding about the whole paper was replaced: where the finding is
  gone and the same paper's same report has one of the codes in `to`, it counts as asked by
  the matcher, and as elsewhere by key.
- An `accepted` decision names judged findings whose loss the author accepts, under
  `findings` as a `rejudge` names them: `slug`, `report`, `index`, and `batch` for a batch's
  verdict. The verdict stays as it is, and `measure` counts the finding in its state as
  before, gone where it is gone. The gate does not fail on such a loss and lists it apart.
- A `moved` decision names, for each judged finding, the key of the finding that carries it
  now (`to`, `gate|code|subject|digest`) and that key's scheme (`scheme`, as `keys.py`'s
  `SCHEME` and the run's `run.json` give it). In a run that keys by that scheme, where the
  judged finding is otherwise gone and the same paper's same report holds a finding with
  that key, the judged finding takes that finding's state: reported where it is a warning or
  a failure of the judged finding's gate and code, elsewhere where it is one of another code,
  asked where it is a note, a question, or a form a question lists. That finding is then
  accounted for by the judged one: it is counted neither among the warnings no judged
  finding accounts for nor among the gate's findings with no verdict. In a run of another
  scheme, or where no finding of the report has the key, or where another judged finding
  took it, it moves nothing. A finding with no forms is taken whole. A list of forms is
  taken whole where a judged finding was paired with it by its own key, by the matcher, by
  a successor or as elsewhere, or a move named its own key: then no move goes to it, by its
  own key or by a form. Otherwise it is taken form by form, by the key of each: a form
  another judged finding was paired with by its key, or an earlier move took, carries no
  move, nor does the list's own key once any of its forms is taken, and its other forms stay
  open.

A decision names one kind and no other key; a finding named twice in one decision, an
index that is not an integer as YAML writes one (`2.0`, `"7"`, `2.5` and `true` are not), a
`to` that is no key with all four parts, or a scheme that is no whole number from 1 is
refused. A place mistyped
names no judged finding, so it accepts or moves nothing, and `measure` says so: its list of
decisions gives each one's `kind`, the judged findings it `matched` (those it re-judges,
accepts or moves, wherever they stand), those whose verdict it `changed`, those its
`successor` kept, and those it `moved` in the run. A decision is the author's, with its
source; the ledger is never written to say that a finding the tool stopped giving was wrong
because the tool stopped giving it.
An `accepted` decision says the loss is right for that paper, and a `moved` one that the
finding is still given, under another key.

## The gate

```bash
python tools/corpus.py gate main-7bda66a5e 1a2b3c4d5 --out "$MANUSCRIPT_GUARD_CORPUS/runs/1a2b3c4d5/gate.md"
```

`gate <base-run> <new-run>` puts every judged finding in its state at both, with the ledger
applied, and exits with 1 when a finding judged true, about the paper, is kept at the base
(reported, asked or elsewhere) and gone in the new run. A finding the ledger re-judges false
is not true any more, and one a successor covers is kept (asked by the matcher, elsewhere by
key), so neither blocks; one a `moved` decision moves has the state of the finding that
carries it. A loss an `accepted` decision names blocks nothing either: it is listed apart,
"lost, accepted by" the decision's id, and the verdict, passing or failing, says how many
the ledger accepts. It lists the judged findings a move placed in either run, saying in
which (base, new or both), so that a base state a move made shows beside a loss; and
without failing the true findings that came back, those reported before and asked now, the
reading notices that changed, the false findings that became loud, and, by code, the
warnings and failures that no judged finding accounts for at either run. Below them it
counts the loud findings of the new run with no verdict whose key is not loud in the base,
less the harness's check findings and those a batch holds already, and gives the
`unjudged ... --base ...` command that packs them for two judges (Judging, above). The count
is that command's selection, the new run measured as `unjudged` measures it, so it is the
number the command packs. The Markdown folds the long lists, so it can go in a pull request's
description. Written to a file or a pipe it is UTF-8 whatever the console's encoding; a
terminal gets it as text.

A pull request that changes a rule reading text runs `run` on its commit and `gate` against
main's run. A true finding lost blocks it, unless the author's decision in the ledger covers
it.

## The false-alarm page

[How often a warning is wrong](false-alarms.md) gives, for each code, the share of its
warnings judged false on the corpus, so that an editor or a publisher can see what a warning
of each kind is worth. It is drawn in two steps, so that the repository holds counts and
never the papers' text:

```bash
python tools/corpus.py counts main-8f4629a2f    # docs/false-alarms.yaml
python tools/false_alarms.py                   # docs/false-alarms.md and the README's line
```

`counts <run>` measures the run as `measure` does, with the ledger and the ties, and writes
`docs/false-alarms.yaml` and the editor's records (below), the two files the tool writes
inside the checkout. The first holds, for
each paper of the run, its slug, format, field and source as its `meta.json` gives them; the
warnings and failures about the paper the run gave, by report and code; and for each paper,
report and code where a judged finding stands reported under its own code, the warnings of
that code there and how many of the judged ones are true and false. A note, a question, a
judged finding asked, elsewhere or gone, and a reading notice count in none of it. No
finding's message, context or sentence is read into it, and the file is checked to hold
nothing else before it is written (`false_alarms.check`), as `tests/test_false_alarms.py`
checks the committed one.

`tools/false_alarms.py` draws from the counts alone (Basile, 2026-11-25):

- A code's share is weighted: each paper's judged warnings of a code stand for all its
  warnings of that code in that report, since the first packets judged ten at most.
- Its 95% interval is the wider of two: the papers resampled 2,000 times, seeded by their
  counts, and Wilson's score interval at the share and the number judged.
- A share is given from 10 judged warnings from 3 papers, the bar of the rule that lowers a
  code's severity by its precision; a code under it gets its counts and no share.
- `audit` comes first, then `check` and `compare`, and the README's Status quotes `audit`'s
  share and `check`'s.

`tests/test_false_alarms.py` fails while the page or the README's line differs from what the
script draws. The counts, the editor's records, the page and the line are counted and drawn
again, in a pull request of those four alone, whenever a new run of main becomes the gate's
base. The records are in the package, so a version bump follows that pull request.

**The editor's records.** `counts` writes `src/manuscript_guard/data/finding_records.json`
too, from the same run and verdicts, for `audit --editor` to read (`auditing.editor`). It
holds, for each kind of finding of the editor's report, how many of its judged findings were
right, in how many papers, and the share right, weighted as a page's share is; a share is
shown from the page's bar, and the report says so in one sentence
([refereeing.md](refereeing.md)). It is of kinds and not of codes, so a code the report parts
is counted in each of its kinds: the rule and severity of the run's finding a judged finding
is matched to say which. A judged finding counts only under its own code, since a question of
another code that names the same form says nothing of the first. A finding given as a warning
or a failure counts in the kind's warnings; a note or a question, in its notes, a question
that lists forms as many times as it lists. A kind the audit warns of, in any paper, is counted
in its warnings alone, and one it only notes or asks in its notes, whatever `check` says of it;
one the run's audits give in no form, in its judged warnings or, with none, its judged notes.
The page leaves the notes out.
`--records FILE` says where to write it; with an `--out` other than the page's own counts it
goes beside that file. Inside the checkout the counts go to the page's file alone and the
records to the package's. `tests/test_false_alarms.py` holds the committed records to the
page's counts for each kind the audit warns of whose codes no other kind shares, the same run
included, and to counts only.

The held-out set is counted only at a milestone, with `--heldout <folder> <run> --milestone
<n>`, and `counts` keeps its section as it stands otherwise. Its papers are numbered and given
by format alone, since a field or a source beside it could name a paper, and its rows name
their report and no code, which would show a builder where to look.

## What is read of a PDF

The measures above say how often a finding is right. They cannot say what the audit never
read: a reference list it did not find, entries it did not tell apart, a DOI it did not see.
`tools/reading.py` measures that for PDFs, with the publisher's own XML of the same paper as
the answer key, so that no judge and no model is needed (Basile, 2026-12-02). It measures
reading only: it judges no finding and changes no gate.

### The papers

PubMed Central keeps each open-access article's PDF beside its XML (JATS), in its public
bucket `pmc-oa-opendata`. The papers are drawn there at random, a PMC id at a time, so that
each reference style comes in the share the literature has it and the order of the work can
follow how many papers a style reaches: published 2016-2026, under a Creative Commons
licence, not an author manuscript or a scan, with a body and five references or more. They
live in a folder of their own outside the repository, named by `MANUSCRIPT_GUARD_READING` or
`--folder`, never pushed:

```
papers/<slug>/meta.json        its PMC id, DOI, licence, and each file's URL and SHA-256
papers/<slug>/files/paper.pdf  the PDF, and paper.xml its XML
texts/<slug>/<reader>-<order>.txt   the PDF's text by each pdftotext, written by `run`
runs/<run>/run.json            the commit and the pdftotext versions of a run
runs/<run>/<slug>.json         what that build's audit read of the PDF
builds/<sha9>/                 a venv for each commit run
```

The first draw holds 300 papers: 200 open, which the work looks at, and 100 held out in a
folder of their own, scored at milestones with totals alone. A folder with a file named
`HELD-OUT` at its root is scored so: `score` gives its totals and nothing by style, by
journal or by paper, and refuses `--json`. No paper of the corpus, of a held-out set or of
the robustness pool is drawn, and none of these papers goes into another set.

```bash
export MANUSCRIPT_GUARD_READING=/path/to/the/folder
python tools/reading.py run origin/main --name main-<sha9>
python tools/reading.py score main-<sha9> --out score.md --json score.json
python tools/reading.py score <new-run> --base main-<sha9>
```

`run` installs the commit as `corpus.py run` does, writes each PDF's text with every
pdftotext there is (the one on `PATH`, and poppler's where `MANUSCRIPT_GUARD_POPPLER` names
it), in its layout order and its drawing order, and asks the build what its audit reads of
each PDF: `tools/reading_probe.py`, run by the build's own Python under `-I`, calls the
functions `audit` calls on a PDF and writes what they read. A file whose SHA-256 is not the
one its `meta.json` gives is not read. `score` writes Markdown to standard output or `--out`,
and each paper's counts to `--json`; neither may be inside the checkout.

### The key

`tools/reading_key.py` reads the XML with no entity declared, expanded or fetched: a file
that declares one, names one XML does not define, or holds an internal subset is refused.
The key holds the reference list's entries (each one's label, first author, title, journal,
year, volume, first page, DOI and PMID, and a `mixed-citation`'s own wording), the titles of
the Abstract's and the body's and back matter's sections, the numbered tables and figures
("Table S1" and "Figure A2" are not), and the entries the text cites, a range's inner ones
with them, with how the citations are set: in brackets, raised, in parentheses or by name.
A sub-article's entries and sections are not the article's.

The key also holds the article's words by where the XML keeps them. The Abstract is the first
one no `abstract-type` names (a graphical abstract, highlights and a plain-language summary
are not the paper's own), its title and its sections' titles with it. The text is the
paper's own Abstracts, its body, its back matter and its tables and figures, less its
reference list and its boxes ("Key points", "Strengths and limitations of this study", which
JAMA and BMJ Open keep in the body); its tables' cells are kept apart as well, row by row
and each cell alone. The rest are kept apart: the front matter (the title, the
authors as a page prints their names, their affiliations, the address for correspondence, an
element or a note, the notes the publisher writes such as "Edited by" or "Present address",
the licence, the dates, the keywords), the statements the front matter holds (the other notes,
such as a conflict of interest or a contribution, the funding, the notes, PLOS's custom
fields), the boxes, the reference list, and a decision letter or a response.

Then everything the PDF does not print is dropped (`tools/reading_printed.py`), since PMC
adds a DOI and a PMID to most entries and many journals print neither. What is printed is
read from pdftotext's own texts, every reader and order, never from what the audit made of
them, with the lines that stand at the edge of three pages or more taken out. An entry is
found by its title, by the start of its own wording, by its DOI, or by its first author with
its volume and first page within sixty words, each compared as letters and digits alone, in
lower case and without accents, so that a title wrapped at a hyphen is found. Its year, its
volume, its first page, its PMID and its author are looked for from where the entry before it
was found (its title, say) to where the one after was, so a value an entry leaves out can be
found in its neighbour's; the author is looked for as letters, so a short name such as Li is
found inside a longer word. A section's title is printed where it stands alone on a line or two, its
number off, or opens a line that goes on (run in); a table's or a figure's where its label
opens a line. The Abstract is printed where half of its words stand in one of the texts in
the same order, three words in a row at a time (below).

The same texts give the paper's style, read from where an entry's parts stand: the number in
front of it ("1.", "[1]", "1", "apart" on the line above, or "none"), the order of its parts
(A author, Y year, T title, J journal, V volume, P first page) and what stands between them
after the title, its words as `w`, its numbers as `#` and an issue in brackets left out:
`1. A T J Y V P (J.Y;V:P)` is Vancouver's, `none A Y T J V P (J,V,P)` an author-year style,
`apart A T J V P Y` Nature's. The style is the one most of its entries have.

### The scores

`tools/reading_score.py` counts, so that papers add up:

- **The list**: found (the audit cut one), read whole (90% of the entries printed stand in
  it, by one of their marks, or by their author with their volume and first page within sixty
  words after), and its entries told apart; and in a list the PDF numbers, each entry told
  apart whose XML gives its number, numbered as printed.
- **An entry told apart**: one entry of the audit's holds it and no other entry of the key.
  An entry the audit read holds one of the key's where it holds its printed title, the start
  of its wording or its printed DOI, or else its author, volume and first page; a title
  inside another's ("Walking speed" in "Walking speed and frailty") is the longer one's.
  Two of the key's in one entry are "merged", one over two entries "split". Last, an entry of
  the audit's with the key's number that holds its first author and its year holds it: an
  entry whose XML gives no first page (PLoS ONE's), or whose title the audit's text holds
  otherwise than the page.
- **DOIs and PMIDs**: read anywhere in the list, and read with their own entry.
- **Titles**, in entries told apart, of the works whose title `audit --lookup` searches for
  (a journal article, a book, a chapter or a conference paper, as the XML's
  `publication-type` names it; a web page or a report it is right to leave alone): read right
  (equal as letters and digits), right only among the longer readings the look-up tries,
  read wrong, not read, or not whole in the entry's text as the audit read it. The year and
  the first author are scored where a title was read. A title is read as `audit --lookup`
  reads one to search for it, whatever identifiers the entry holds.
- **Sections**: each title of the article's own level the PDF prints, found among the
  audit's headings, and apart those the audit has a name for (`auditing.pdf.HEADINGS`).
- **Tables and figures**: each numbered one the PDF prints, found among the legends G2 reads.
- **Citations**: where the text cites by bracketed number and the list numbers its entries,
  each entry cited, found among the bracketed numbers the audit reads.
- **Words read as the text**: of the words G14 reads as the paper's text (its Abstract, an
  Abstract beside it and its main text; not the title page, the reference list, a table or a
  figure, a running line, a keywords line or a statement run in, where no short form is
  owed its definition, or a line it passes over as a maths font read wrongly), those the
  XML's text does not hold. A word is held where it stands in
  three words in a row that the XML holds in the same order, compared as tokens of letters
  and digits, folded as above, with a word broken at a line's end by a hyphen made one; only
  runs of four words or more not held are counted, so that a word the PDF breaks otherwise
  than the XML spells it, a symbol or a formula's letters are not. This is where a
  publisher's sidebar, a box, a licence or a reference list read as the text shows.
- **Words passed over**: the words of the lines G14 passes over as a maths font read wrongly
  (`gates.language`), and of them those the XML's text holds, which is what passing over costs.
- **Words taken out**: the words the audit takes out of what G6 and G14 read as the
  publisher's matter (`auditing.pdf_layout`), and of them those the XML's text holds, which is
  what taking them out costs.
- **Tables**: of the words read as the text, those that the XML holds only in a table's cells,
  in runs of four words or more that the text less its tables' cells does not hold, which is
  where a table the audit did not find shows; and in each paragraph of a display, each two
  words side by side that cells hold, and of them those that no one cell holds side by side,
  which is where the audit read two of a table's cells as one.
- **The Abstract**: its words read under the audit's Abstract, where the PDF prints it, and
  the words read under the audit's Abstract that are not the Abstract's, each counted as
  above. An Abstract the audit missed, or one that runs on into the Introduction or takes in
  the page's sidebar, shows here.

Where something was read wrong or not at all, the paper's causes say why, each a phrase of
its own that counts across papers: no list and the audit's note; the entries not told apart
and why ("its first line holds no number", with how the PDF numbers them; "a number skipped:
a DOI or a link wrapped onto a line that opens with digits"; "an entry's number alone on its
line"); an entry merged or split; a DOI held back whole where it ends a line its entry goes on
after, cut short at a line's end and held back, cut short at a line's end and looked up as one
that may run on, cut short within its line, run on, or printed and not read, with how it
stands in the list ("zero-width spaces inside it", "a space or a line's end inside it", "not
in the list read"); a title not read because the entry was not sorted as a work with a title
or was sorted as a web page, not whole in the entry's text, or read as part of the title, the
title less a word or two before it (which the XML may tag as the title's), the title and
more, or other words; a section named and not found, with how the page prints it: alone on
its line, letter-spaced, after a number and a bar, its words run together, or run in; each run
of words read as the text that the XML's text does not hold, as a maths font read wrongly
where most of its words stand on lines that hold two or more of the characters such a font
gives (a control character, or one of ð, Þ, ½, æ and Æ, which stand for brackets), and
otherwise with where the XML holds most of it: a box, a statement the XML keeps in its front matter, the XML's front matter, the XML's
reference list, a text apart in the XML, or nowhere in the XML (a page's banner, a "how to
cite" line, the words inside a figure); each stretch of the Abstract's words not read under
the Abstract, with where it was read (on the title page, as the main text, as another
Abstract, as a table or a figure, as the reference list, as a running line, as a keywords line
or a statement, on a line passed over as a maths font read wrongly, as the publisher's
matter, or not at all); and each run read under the Abstract that is not the
Abstract's, with where the XML holds it, its text among the places.

`score` gives the totals, the share of the XML's DOIs, PMIDs and titles the PDFs do not
print (of the titles, those of twelve letters or more with no formula), then the same counts by style, by publisher and by journal, every cause by the number
of papers it reaches (the order in which mending them reaches the most papers), the causes by
style with how often each stands and in how many papers, the most common ways the parts after
a title are set, and last the causes of what is read as the text by the papers they reach:
these reach most papers, so they are kept out of the other tables. `--base <run>` sets a run's totals beside another's. A pull request that
changes how a PDF is read gives the two in its description, the open set's alone.

### What it does not measure

- Only PDFs, and only PubMed Central's: journals that deposit there, in the share they do.
  Preprints, manuscripts as submitted and other formats are not measured.
- The key is the publisher's, and it can be wrong: a Frontiers entry tags an author's name as
  part of its title, an element-citation holds no punctuation. A title the PDF prints otherwise
  than its XML tags it is dropped from the titles, and one tagged with more or less than the
  page prints reads as read wrong.
- A value whose text pdftotext garbles is dropped as not printed, so a reader failing on a
  PDF's text layer is not counted against the audit.
- A title in a formula and a title shorter than twelve letters are not found by their
  title. An entry citing more than one work is found and scored by its first work alone.
- The style is read from entries whose author, title, journal, volume and first page were all
  found; a paper with none such has its style "not read".
- The sections are those of the article's own level; a structured Abstract's and the
  subsections' are not scored. A title that opens a longer line counts as printed (run in),
  so "Results showed ..." keeps a Results section in the key that the page may not print.
- The words read as the text are those G14 reads for its short forms; what G6 reads is not
  scored. Words the XML's text holds and the audit reads in the wrong part, a table's cells as
  sentences, are not counted, and a box the XML keeps as a paragraph of its body is its text.
- A PDF's texts are written once for each reader's name and order and kept: a run after
  pdftotext is upgraded reads the old texts while its `run.json` names the new version.
  Delete `texts/` to read them again.
