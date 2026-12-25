# The desktop app follows the engine, which says what it can do

On 2026-12-17 Basile chose to build a free, open-source desktop app that covers every stage
of a paper, from starting the project to answering the reviewers and auditing other people's
papers. A feasibility study had recommended a narrower app, for verification only; he
answered "Keep full scope". He added a rule that shapes everything below: "The desktop app
must be based on the engine. Engine developments must be followed by the desktop app." So
the engine is not frozen while the app is built. The app reads what the engine can do from
the engine itself, and a test fails when the app has not caught up.

This page sets out the app's stages in order, then the first one in detail. The first stage
lives in this repository, because it is part of the engine.

## What was decided on 2026-12-17, and is not asked again

Basile answered eight questions that day, each the recommended option except the scope:

- **Two repositories.** `manuscript-guard serve` and everything the engine promises go in
  this repository, with tests. The app (its shell, screens, packaging, signing and
  translations) goes in a new repository, `manuscript-guard-desktop`, which pins released
  engines. Creating that repository is his to do.
- **Claude.** Subscribers use their own Claude Code with the plugin and an MCP server, while
  the app shows the project. Inside the app, Claude is used with an API key only. He writes to
  Anthropic about launching `claude` from the app.
- **The assistant.** For users with an API key or a local model, a built-in assistant with a
  closed list of tools and no shell, which proposes edits as diffs, on any provider. Coding
  agents, through the Agent Client Protocol, write analysis code only.
- **Installs.** The app asks before it installs anything, and engine updates arrive as signed
  app releases. The command line keeps its daily update with no question.
- **Signing.** A Microsoft Store MSIX for the alpha, unsigned builds for testers only, then
  SignPath once there are users. Windows first; macOS and Linux at 1.0.
- **Literature review** is built here, on PubMed, Europe PMC, OpenAlex and Crossref and the
  engine's quote checks, without PaperQA2.
- **The engine keeps developing**, and the app follows each release: a bot opens a pull
  request in the app's repository for each engine release, and app releases are batched.

## The rule that holds the stages together

Every stage pairs work a model can help with and a record the engine checks: the model
drafts, the engine verifies, and the person decides. A stage whose record the engine cannot
check yet ships labelled "assisted, not verified", never as verified.

So the engine's half of a stage comes first. Where a stage needs something the engine does
not have (screening records for a literature review, for instance), it is built here, with a
gate and with tests, before the app has a screen for it. The app's screens show what the
engine decided and put the person's questions to them. No rule of the app decides whether a
manuscript is clean, and nothing the app does can be done differently by the command line,
the hooks or CI.

## The stages, in order

The engine stages are pull requests to this repository. The app releases are releases of
`manuscript-guard-desktop`, each usable on its own.

| Stage | What it adds | What verifies it | Done when |
|---|---|---|---|
| **E1** (this page) | `serve`, which answers a `capabilities` request and checks an app's map against it | The capabilities document is held to `--help`, `docs/gates.md`, `docs/features.yaml` and the codes the source reports | A map that lacks one command, gate, feature or code fails |
| **E2** | Any command run through `serve`, as a job: its progress, its output as it comes, cancelling it, its exit status and its `--json` | The job runs the same command line the terminal would; the tests compare the two | A test client runs a whole project through `serve` |
| **E3** | Findings that carry their values apart from their message; a `doctor` that asks before it installs; the MCP server | The findings' keys stay as they are (`keys.SCHEME`); the CLI's daily update is unchanged | A finding can be translated without reading its message |
| **0.1** Audit and check | The shell and installer on Windows; a screen for any command, drawn from its arguments; a findings view; audit, check, build; providers; the parity test and the bot | Every gate, as now | Ten people who do not program check or audit a paper without help |
| **0.2** Write and respond | An editor that talks to `lsp`; the built-in assistant; the reviewer-response workspace; the AI-use log | `lsp`, the guard's hooks, `reworded`, G13 | An assistant cannot write a machine-written file or claim a change it did not make |
| **0.3** Review and submit | Panel and referee workspaces, the co-author reading view, the submission checklist | G11, approvals bound to what was read, `sign` | A panel round and a submission pack made from the app alone |
| **0.4** Start and analyse | A wizard over `setup`; the plan drafted and held by G12; a run panel; coding agents on the vault's synthetic copy | G12, G1, the vault | A project goes from question to bound results, and no agent reads the real data |
| **0.5** Literature review | First here: the search strategy recorded, duplicates removed, two readers screening, extraction quoting its source, PRISMA counts as bound values. Then its workspace | The quote-in-source gate, and the gate the screening records get | A small review's flow-diagram counts are bound values |
| **0.6** Other languages | The app in Japanese, Simplified Chinese and French; findings translated from their values (E3) | The parity test, extended to the translations | Testers working in Japanese and in Chinese do the tasks of 0.1 to 0.3 |
| **1.0** | macOS and Linux | The same tests on each system | |

The study estimated 24 to 30 months to 1.0 for one person working with Claude Code, with the
engine still developing. That is an estimate, not a measurement.

## Stage 1: the engine says what it can do

The app draws a screen for any command from that command's arguments, and a findings view
for any finding. For that it needs, from the engine it bundles, every command with its
arguments, every gate, every feature and every finding code. Stage 1 gives it that, and gives
the app's repository the test that fails when the app's map lacks one of them.

### `serve`, beside `lsp`

There is no `serve` command yet. The nearest piece is `lsp`, the language server of
2026-12-16 (#1130, #1132, #1141), which an editor starts.

**Chosen: a new command, `serve`, and `lsp` left as it is** (Basile, 2026-12-19). `lsp`'s
contract is the Language Server Protocol's: it waits for an editor's `initialize`, keeps the
documents the editor opens, and publishes diagnostics. What the app asks for (what the
engine can do now; jobs, findings and settings later) is none of that, and its contract is
this project's to version. The VS Code extension would carry requests it never sends if they
were added to `lsp`. The app's editor (0.2) starts `lsp` the way the VS Code extension does,
and the app starts `serve` for everything else.

The two share what they can. `serve` is written on pygls's JSON-RPC server
(`pygls.server.JsonRPCServer`, which pygls's `LanguageServer` is built on; read in pygls 3.0.0
on 2026-12-19), with the same framing as `lsp`. It needs the `[editor]` extra, as `lsp` does,
and says which command installs it where it is missing (`cli_editor.install_command`).
`JsonRPCServer` gives the framing, the dispatch to a handler for each method, and a request
cancelled by the client (`$/cancelRequest`), which E2's jobs need. The rest is `serve`'s own.
pygls's bare protocol needs every message to carry `params`: tried in pygls 3.0.0 on
2026-12-19, a request without them, which JSON-RPC 2.0 allows, failed in its reader and got no
answer at all. So `serve`'s protocol reads a message without `params` as one whose `params`
are empty, and otherwise reads them as pygls does, so that a cancel still finds its `id`.
`shutdown` and `exit`, and for E2 the reports of work in progress, are pygls's only for a
language server (`LanguageServerProtocol`), and `serve` writes its own.

**Rejected: `serve` on the standard library alone.** It would need no extra, but the framing,
the dispatch and, for E2, cancelling would be this project's to write and test as well.

**Rejected: `lsp` extended with the app's requests.** One process fewer, but the app's
contract would be bound to an editor's `initialize` and to the documents it opens, and the
VS Code extension would carry requests it never sends.

### The channel

**Chosen** (Basile, 2026-12-19): JSON-RPC 2.0 over the command's standard input and output, in
Content-Length frames, the base protocol of LSP. Nothing else is printed to standard output;
the log goes to standard error. There is no network port. The app starts
`<its Python> -m manuscript_guard serve`. One client library in the app (vscode-jsonrpc, MIT)
then speaks to both `lsp` and `serve`, and the tests reuse the framing of
`tests/lsp_client.py`.

**Rejected: one JSON message a line**, as MCP's standard-input transport does. It is easier to
read by hand, and it would be a second framing beside `lsp`'s. **Rejected: HTTP on a loopback
port.** Any HTTP tool could call it, but it needs a port, a random token and a check of each
request's origin against DNS rebinding and cross-site requests, none of which a pipe needs.

Stage 1 answers four messages:

- `capabilities`, with no parameters: the document below.
- `parity`, with an app's map: what the map lacks and what it names that the engine does
  not have.
- `shutdown`, then the notification `exit`, which ends the process. The end of standard input
  ends it too.

### The capabilities document

Each part is read from where the engine already keeps it. Nothing in the document is written
by hand.

- **`version`** is the number of the document's shape (below), and **`engine`** the
  package's version.
- **`commands`**: every command `--help` lists, which is every command but `hook`, as
  `docs/commands.md` lists them. For each: its group and whether it is one of the daily
  commands (`cli.COMMAND_GROUPS`, `cli.DAILY_COMMANDS`); its line of help and its
  description; its arguments as a JSON Schema; how each argument is written on the command
  line; its output; and the features that name it.
- **`groups`**: the six groups, in order.
- **`gates`**: the gates `docs/gates.md` lists, read as `tests/test_docs.py` reads them (each
  gate module's `GATE`), with the words `gates.GATES` gives them. G0, which
  `gates/formats.py` declares, has no words there, and takes them from the first line of that
  module's docstring: G0 stays out of `gates.GATES`, whose length the audit's PDFs print as the
  number of gates.
- **`features`** and **`work_stages`**: the entries and the stages of `docs/features.yaml`,
  as written.
- **`paper_stages`**: the stages a paper moves through (`policy.STAGES`), with what each means
  (`policy.DESCRIPTIONS`). These are not the stages of `docs/features.yaml`, and the two keep
  their own names in the document.
- **`codes`**: every finding code the package reports. For each, the gates the source makes it
  under where it names them, the stage from which it fails (`policy.binds_at`), and the route
  `next` gives it: the skill that answers it, the command that does the work and whose action
  it is (`guide.routes`). The codes made at run time are listed by the start they are made
  with; there is one today, `design-`.
- **`output_schemas`**: the JSON Schemas, from `contracts/schemas/`, of the outputs the
  commands name. `check`, `audit` and `compare` have theirs since 0.1 of the app needed them. The
  test suite holds to its schema every report its tests have the three write in the test's own
  process, the timed tests aside (`tests/held_json.py`), so a field added is one the schema
  names. The other two shapes, a package read alone and a refusal, are held in
  `tests/test_output_schemas.py`. `build` has one since the app's Build screen: which files it
  made, whether the paper may be sent and why not, and why it stopped. It takes a finding from
  `check`'s schema by reference, so that the two cannot differ. It decides nothing: the functions
  that print a build's sentences tell the same to `build_told.py`, and the suite holds each build
  its tests run to what it printed, so that none says a paper may be sent where its text says
  not to.

**Arguments.** Each command's arguments become one JSON Schema object, with a property for
each argument argparse holds, keyed by its `dest`, and `--help` left out. A flag
(`store_true`) is a boolean. An argument given more than once (`append`, `extend`) or taking
several values (`nargs`) is an array. A fixed list of values (`choices`) is an `enum`. `type=int`
is an integer; a path, a duration (`_seconds`) and anything else are strings, and the document
says which. `required` and `description` come from argparse, and so does `default` where it is
a value JSON can hold. Many commands take the current folder as the default of their `path`,
which argparse reads when the parser is built: the document says the default is the folder
the command runs in, and gives no path. The options argparse holds apart (four groups today)
are listed, so that a screen holds them apart too. Each property says how the argument is
written: its option in full (the parser takes no abbreviation, `cli._Parser`) or its place
among the positionals.

A test draws command lines from the parser as it is at the head, with
`sample_command_lines` of `tests/test_cli.py`: for each command, its shortest line, then that
line with each option or optional positional added, in every spelling and with every value of
a fixed list. The sampler gives an option of a type of its own a value of that type: today it
gives `verify --timeout` the `x` it gives any text, which `_seconds` refuses, and no test had
parsed that line. For each line of a command the document lists, it parses the line, writes the
values back into a command line by what the document says of each argument, and parses that
to the same values. A command or an option added later is drawn the same day. The 218 lines
`tests/test_cli.py` recorded at 40dcb675 hold 38 commands as they were then, and would not
see one.

**Output.** Eighteen commands take `--json` today. The document names, for each, the schema
its output follows where one exists, and says where none does. A table in the module holds
this, and a test holds every command with a `--json` option to a row of it.

**`docs/features.yaml` in the wheel.** The wheel does not carry `docs/` today. It would take
`docs/features.yaml` as it takes the skills, by `force-include` into
`manuscript_guard/data/features.yaml`; in a checkout the package reads it from `docs/`, as
`skillcopy.shipped` finds the skills. CI's check of the wheel's files
(`.github/scripts/check_wheel_files.py`) lists it beside the skills among the files taken in
from outside the package. The file keeps its one home.

**The codes.** The engine has no list of its codes while it runs. The only list
is the walk of the source in `tests/test_guide.py` (`reported_codes`): it reads each value
given as a finding's `code`, each code the stage policy lists, and the codes the review gate's
seal makes. On 2026-12-19 it found 763 codes and one start of a code made at run time, and took
27 s on this machine. That is too slow for each start of the app, and it needs the source as
text. **Chosen** (Basile, 2026-12-19): the walk moves into `tools/finding_codes.py`, which
writes `src/manuscript_guard/data/finding_codes.json`; `tests/test_guide.py` imports the walk
from there; and a test walks the source again and compares the file byte for byte, as the other
derived files are held. The walk records codes and nothing else today. It is extended to note
the gate a finding is made under, where the call that makes it names the gate: as written text,
as a name bound to text in its module or imported from another module of the package, or through
a helper of the same module that is handed the code. A gate worked out as the code runs is not
noted. As built, 691 of 765 codes have a gate; following the imports found two codes the walk
had missed, the audit's questions `question-number-only-in` and `question-background-unsourced`.
Since 2026-12-25 it also reads the code of each item of the report `audit` or `compare` prints,
which it did not: about 100 more. It says where one is given in a way it does not follow
(`Walk.unread`, which a test holds empty), and each of those reports written in the test
suite is held to the list. A pull request that adds a
code then runs that command, and the test's message names it, as `python tools/feature_map.py`
is named for a feature.

**Rejected: the walk at run time.** No pull request would need the extra command, but the
first request would take about 27 s, a walk that reads names through variables would move into
the package, and it would need the source installed as text. **Rejected: a registry of the
codes in the source**, each declared once in a table the findings use. It would hold best in
the long run, and it is a change to all 763 codes at once.

The engine has no text of help for each code. A finding carries its own message and hint,
which the findings view shows, and the route names the skill that answers the code. A sentence
for each of 763 codes is not part of stage 1.

### The version of the document

**Chosen** (Basile, 2026-12-19): `version` is an integer, raised only when the document's shape
changes so that an app that read the old shape would misread the new one: a field removed or
renamed, or its meaning changed. A field added does not raise it. A command, gate, feature or
code added or removed is content, not shape, and the parity test is what reads it. The
document's schema is `contracts/schemas/capabilities.schema.json`. A test keeps the schema's
digest beside the number, so that a change to the schema is a decision: raise the number, or
record the new digest under the same number when only a field was added. An app given a
number it does not know says which engine it needs and draws nothing from the document.

**Rejected: a major and a minor number**, the minor raised for a field added. It says a little
more, and it is one more thing each pull request has to get right. **Rejected: the engine's
version alone.** The app would have to know which of the engine's releases changed the shape.

### The parity rule

**Chosen** (Basile, 2026-12-19): the rule lives in the engine. The app's repository keeps its
map, a JSON file with one list for each kind: commands, gates, features, codes and starts of
codes. Each name says how the app shows it: by a screen of its own (`screen`) or by the screen
drawn from the engine's description (`generic`). The kinds are kept apart because a name can
be in two of them: twenty features have the name of a command (`check`, `search`, `audit` and
others). Its schema is `contracts/schemas/app-map.schema.json`. `parity` answers with two
lists, each item a kind and a name:

- `missing`: what the engine has and the map does not list. An engine release that adds a
  command fails the app's test until someone decides how the app shows it.
- `unknown`: what the map lists and the engine no longer has. An engine release that renames
  or removes something the app names fails too, which is how a screen that calls a command
  that is gone is found before the app ships.

The app's test starts the engine it bundles, sends `parity` with its map, and fails on any
item in either list. The rule, and the case that shows it fails, are tested here. A second test
in the app's repository, which checks each call a screen of its own makes against the engine's
schemas, comes with 0.1 and is not part of this stage.

**Rejected: the rule in the app's repository**, written in TypeScript against the document.
The engine would publish the document alone, and the rule and the case that shows it fails
would wait for a repository that does not exist yet.

### What stage 1 adds to the repository

- `serve`, its row in `docs/commands.md` (Checking & Audit, after `lsp`), an entry in
  `docs/features.yaml` (stage `check`, beside the editor's) with the map redrawn, and
  `docs/serve.md`, which says what the requests and the document hold for anyone writing a
  front end.
- The derived codes file and its tool; `docs/features.yaml` in the wheel; the two schemas.
- Tests, starting `serve` as a process and speaking to it as the app will:
  - `capabilities` lists exactly the commands `--help` lists, the gates `docs/gates.md` lists,
    the entries of `docs/features.yaml` and the codes of the derived file, and the document
    follows its schema;
  - the command lines written back from the document parse to the values of the lines
    drawn from the parser at the head;
  - `parity` with the document's own map is empty. With one command, one gate, one feature,
    one code and the start `design-` taken out, `missing` names exactly those five; the
    command taken out is one whose name is also a feature's, which stays in the map. With an
    invented name added, `unknown` names it. These are the failing cases;
  - without pygls, `serve` exits 2 and names the install command, and `cli` imports neither
    pygls nor lsprotocol at start (`tests/test_lazy_imports.py`);
  - two rows in `tests/test_reads_nothing.py`, as `lsp` has: one in `COMMANDS`, with no
    `exits`, since the command waits on its input, and one in `LATEX`, where it reads no
    manuscript.
- `tests/test_docs.py`, `tests/test_features.py` and `tests/test_cli.py` pass with the rows
  added.

### Limits, for Known gaps with the code

- A code's gates are listed only where the source names them where the finding is made.
- A code `audit` or `compare` gives directly to an item of its own report, and not to a finding
  or to a helper handed the code, is not listed.
- No code has help text of its own.
- In stage 1 `serve` describes the commands and runs none of them. That is E2.
- A path, a date or a duration is a string to the screen, which checks nothing about it
  before the command does.
- A code made at run time is listed by the start it is made with.

## The app's shell

The shell belongs to the app's repository. It was asked with stage 1 because the client of
`serve` follows from it. **Chosen** (Basile, 2026-12-19): Tauri 2, with a TypeScript web
interface, and the Python engine as a process the shell starts. On Windows, Tauri uses
WebView2, which ships with Windows 10 and 11, so there is no browser engine to bundle. Its
messages between window and shell are refused unless a capabilities file allows them, and its
updater checks a signature that cannot be turned off. The project's web pages (the audit page,
the landing page, the reading view) are web interfaces already. The costs are a little Rust,
and WebKitGTK on Linux, which lags.

**Rejected: Electron.** It gives the same Chromium on every system and mature updaters, for
an installer the study estimated 80 to 150 MB larger (not measured), and it needs more
hardening. **Rejected: PySide6.** It keeps everything in Python, but the web pages would be
written again, and showing HTML needs QtWebEngine, which brings back a browser engine and its
licence notices.

## Basile's answers of 2026-12-19

Each was put to him in a question box with the recommended option first, and he chose that
option each time:

1. The app's shell: Tauri 2 with a TypeScript web interface.
2. A new command, `serve`, on pygls, with `lsp` left as it is.
3. JSON-RPC 2.0 in Content-Length frames over standard input and output.
4. The codes in a derived file, written by a tool and held by a test.
5. The document's shape numbered, and the number raised only for a change an app would misread.
6. The parity rule in the engine, as a request of `serve`.

## Basile's answer of 2026-12-24: the joined run

The app shows a project's findings and its next step together, and ran `check` and then `next`,
each of which runs every gate: about 50 seconds for both on the example. He was asked in a
question box what the joined run is called, and chose the recommended option, **`check --next`**.
`check`'s object gains one field, `next`, which holds what `next --json` prints, and the exit
stays `check`'s. The answer is made by the reader `next` itself uses, on the run `check` has made
(`guide.reading.of_run`), so a test can hold the two to the same words.

**Rejected: `next --findings`.** `next` exits 0 whatever it found, so a script could not tell a
pass from a failure by it. **Rejected: a command of its own**, a third one to learn and to keep in
step with the two.

## Not in this design

Running commands through `serve` (E2). Findings carrying their values, the `doctor` that asks,
and the MCP server (E3). Anything of the app's repository: the shell's code, the screens, the
packaging, the signing, the map itself and the bot.

## Which Python runs the analysis: Basile's answer of 2026-12-24

`verify` ran a Python script with the Python manuscript-guard runs in. In the app that is the one
it carries, and after `pipx install` one of its own: neither has the packages an analysis uses.
`--python PATH` names one for a run and `MANUSCRIPT_GUARD_PYTHON` for the machine, as `--rscript`
and `MANUSCRIPT_GUARD_RSCRIPT` name the R. He was asked in a question box which Python runs where
nobody names one, and chose the recommended option: **the project's `.venv`**, and the same Python
as before where there is none. He was told the cost: someone whose `.venv` is not the analysis's
sees `verify` fail until they name the right Python, and the failure says how.

Two commands take a Python that is named and look for no `.venv`. `verify --package` runs a
package somebody else may have made, and a Python that came in it is a program of theirs. `vault
run` shows the person each script that changed before it reads the data, and lists nothing of a
hidden folder, so an environment made there by an agent would run on the real data unseen. Both
refuse a Python named that is inside the package or the project, and one named by less than its
whole path, which is looked for from the current folder. `vault run` prints the program it will
run before it asks.

## The order of the work

This page first. Then stage 1, in one pull request: the codes tool and its file,
`docs/features.yaml` in the wheel, the two schemas, the capabilities module, `serve` with
`capabilities` and `parity`, the tests and the rows, and `docs/serve.md`. Then the app's
repository, once Basile has made it, with its map written from the first document `serve`
gives.
