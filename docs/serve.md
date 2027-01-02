# `manuscript-guard serve`: what the engine can do, for a front end

`manuscript-guard serve` tells a program that shows manuscript-guard to a person, such as the
desktop app, what this copy of the engine can do: every command with its arguments, every
gate, every feature and every finding code. A front end draws a screen for any command from
that description, so a command added to the engine can be used in the front end the day the
front end bundles that engine. And it holds the front end's own list of what it shows to the
engine's, so that a front end that has not caught up with an engine release fails its test.
The design is in DESIGN.md,
["The desktop app follows the engine, which says what it can do"](design/the-desktop-app-follows-the-engine-which-says-what-it-can-do.md).

It also runs a command as a job, the command line the terminal would run, and passes on what
the command prints as it comes ([A command run through `serve` is the command line the terminal
runs](design/a-command-run-through-serve-is-the-command-line-the-terminal.md)).
And it holds a conversation about the paper with a model the person chooses
([below](#the-assistant-assistantask-assistantturn-and-the-rest)).

## Starting it

```bash
pip install "manuscript-guard[editor]"     # pygls, which lsp needs too
python -m manuscript_guard serve
```

It needs the editor extra, as `lsp` does ([editor.md](editor.md)), and where the extra is missing it exits 2 and prints
the command that adds it to this copy. It reads no project, and starts in any folder.

It speaks JSON-RPC 2.0 over its standard input and output, in the frames of the Language
Server Protocol's base protocol: a `Content-Length` header, an empty line, then the message in
UTF-8. Nothing else is written to standard output; its log goes to standard error. There is no
network port. A client library for language servers, such as vscode-jsonrpc, speaks to it as
it is.

## The requests

| Request | `params` | Answer |
|---|---|---|
| `capabilities` | none | the capabilities document, below |
| `parity` | `{"map": <the front end's map>}` | `{"missing": [...], "unknown": [...]}`, below |
| `line` | `{"command", "values", "folder", "limit"}` | `{"line"}`, the command line `run` would run, with nothing run, below |
| `run` | `{"command", "values", "folder", "limit"}` | when the command has ended, `{"exit", "line", "json"}`, below |
| `text/files` | `{"folder"}` | `{"files", "left_out", "unread"}`, the files of the paper's text, [below](#the-papers-text-textfiles-textread-textreworded-textsave) |
| `text/read` | `{"folder", "file"}` | `{"file", "text", "digest"}`, what one says, below |
| `text/reworded` | `{"folder", "file", "text", "digest"}` | `{"file", "report"}`, what a text not saved yet changed besides the wording, below |
| `text/save` | `{"folder", "file", "text", "digest"}` | `{"file", "digest"}` once it is written, below |
| `letter/divide` | `{"text"}` | a journal's letter divided into its reviewers' points, [below](#a-journals-letter-letterdivide-letterenter) |
| `letter/enter` | `{"folder", "digest", "text", "divided", "round"}` | `{"file", "digest", "added", "kept"}` once its points are in the open round, below |
| `reading/finish` | `{"folder", "reading", "look"}` | `{"file", "filed", "findings", "not_printed"}` once a person's reading is filed and sealed, [below](#a-persons-reading-readingfinish) |
| `figure/finish` | `{"folder", "reading", "look"}` | `{"file", "filed", "earlier"}` once a person's reading of a figure is filed, [below](#a-persons-reading-of-a-figure-figurefinish) |
| `review/suggestions` | `{"folder", "round"}` | `{"suggestions", "proposals"}`, the wordings a round of the review asks for, each that can be put in held for the person's answer, [below](#the-wordings-a-round-asks-for-review) |
| `assistant/ask` | `{"folder", "model", "leave_out"}` | what the person is asked before anything is sent, [below](#the-assistant-assistantask-assistantturn-and-the-rest) |
| `assistant/ask-letter` | `{"folder", "model", "round"}` | the same for the journal's letter of one round |
| `assistant/begin` | `{"folder", "model"}` | `{"conversation"}`, its name in the requests below |
| `assistant/turn` | `{"conversation", "model", "said", "agreed", "leave_out", "letters", "keys"}` | how the turn ended, once it has |
| `assistant/stop` | `{"conversation"}` | `null`; the turn under way is then answered |
| `assistant/end` | `{"conversation"}` | `null` once its turn has ended and it is forgotten |
| `assistant/accept` | `{"proposal", "text", "digest", "words", "purpose"}` | `{"file", "digest", "text", "taken"}` once a change it proposed is in the text, [below](#a-change-the-assistant-proposes-assistantaccept-and-the-rest) |
| `assistant/refuse` | `{"proposal", "why", "by"}` | `null`; the change is not made. `why` and `by` are for a wording a reviewer asked for |
| `assistant/unfinished` | `{"folder"}` | what became of each change that was being written when an engine stopped, below |
| `assistant/settle` | `{"folder", "change", "is_in"}` | `null`; the person's word on one of these |
| `shutdown` | none | `null`; the next `exit` ends the process with 0 |
| `exit` (a notification) | none | the process ends: with 0 after `shutdown`, with 1 without |

A request may leave `params` out. A request the server does not answer gets the error
-32601, and a map of another shape the error -32602, whose message says where it differs.
The end of standard input ends the process with 0. `exit` and the end of standard input stop
every job still running first, as a cancel does.

## The capabilities document

Its schema is
[`capabilities.schema.json`](../src/manuscript_guard/contracts/schemas/capabilities.schema.json).
Each part is
read from where the engine keeps it. What a command may do and what each path is are written in
the engine beside its code, and its tests hold them to what the commands do.

- `version`: the number of the document's shape, which the schema's `$id` ends with. It is
  raised only when the shape changes so that a front end that read the old one would misread
  the new: a field removed or renamed, or its meaning changed. A field added does not raise
  it, and nor does a command, gate, feature or code added or removed. A front end given a
  number it does not know should say which engine it needs and draw nothing from the rest.
- `engine`: the engine's version.
- `groups`: the six groups `--help` lists the commands in, in order.
- `commands`: every command `--help` lists, in the order of its groups. Each has its `group`,
  whether it is one of the commands of every day (`daily`), its line of help, its
  description, its `arguments`, its `effects` and `undeclared` (what it may do beyond the paper's
  folder, below), its `output` (whether it takes `--json`, and the schemas of
  what it prints where they are written) and the `features` that name it.
- `gates`: each gate, with what it checks (`says`).
- `work_stages` and `features`: the stages and the entries of
  [`docs/features.yaml`](features.yaml), as written ([features.md](features.md)).
- `paper_stages`: the stages a paper moves through, from `design` to `submission`, with what
  each means. These are the stages `paper.yaml` declares, not those of `docs/features.yaml`.
- `codes`: every finding code the engine reports, those `audit` and `compare` give in their own
  reports among them. Each has the `gates` it is made under where
  the source says, as its findings name them: a gate of `gates`, or a step that is not one,
  such as `BUILD` for the build's findings, `audit` for an audit's or `compare` for a
  comparison's; the stage from which `check` fails it (`binds_at`), its `route`
  (the skill that answers it, the command's words after the program's name, and whose action it
  is: the agent's or the author's), and whether it asks nothing of anyone (`asks_nothing`). A
  code with no route that does not ask nothing asks something no skill and no command answers:
  show its message and its hint. Each finding of `check --json`, `audit --json`,
  `compare --json` and `build --json` has a `route` of its own, in the same shape: take that
  one. The route here is the code's in a project. An audited paper is in none, so an audit's
  finding goes to the `paper-audit` skill with no command; and a comparison, or an audit with an
  option for an editor or a referee, gives no finding a route, since the paper may have been
  sent in confidence and is for no agent to work on.
- `code_prefixes`: the starts of the codes made as the engine runs, such as `design-`, with
  their route.
- `tools`: the tools an AI agent may be given on a paper, those [`mcp`](mcp.md) gives. Each has its
  `title`, the `description` the model is given, the `command` it runs, the JSON Schema of the
  `arguments` a call may give, and whether it writes files the person asked for (`writes`) or may
  ask something outside this computer (`asks_the_web`). A front end reads them here to say what an
  assistant may do and what it did: `serve` runs a command with `run`, and no tool.
- `output_schemas`: the schemas the commands' `output` names, by file name.

### Arguments

A command's `arguments` are a JSON Schema object with one property for each argument, keyed by
the name the parser keeps it under (its `dest`). JSON Schema's own words say what each takes:
`type`, `enum`, `items`, `minItems`, `default`, `required` and `description`. These say the rest,
and what a number's limits are:

- `x-argv`: how the argument is written. `{"option": "--stage"}` is an option, always in full,
  since the engine takes no abbreviation; `{"position": 0}` is the first positional. An option
  written once for each of its values has `"each": true`, and a flag has `"sets"`, the value it
  gives when it is written.
- `x-kind`: what a string is, `path` or `text`, of which the front end checks nothing: the
  command does. A number of seconds has `seconds`.
- `minimum` and `maximum`: the limits the command holds a number to. `run` and `line` refuse a
  value past one, as a form may before the person says yes. A limit that depends on something
  else is the command's to say: `palettes --colours` takes no more than the palette named has,
  where that palette is a set of colours.
- `x-path`: what a path is, a list of `read` (a file that is read), `folder`, and `write` (a file
  to be written, which need not exist). Two of them mean the argument takes either: `audit`'s
  paper is a file or a folder. Every `path` has one. Where the engine gives none, let the person
  pick or type any path.
- `x-const`: for an option that can be given without its value, the value it then means.
- `x-default`: a default said in words where it is no value JSON holds. Most commands take the
  folder they run in as their project, and the document says so rather than giving the path
  of the folder `serve` was started in.
- `x-exclusive`, on the object: the arguments that cannot be given together.

`run` writes the command line from the values a person filled in, as
`manuscript_guard.serve.arguments.command_line` does: the options first, each that takes one
value as `--option=value`, then `--`, then the positionals.

### What a command may do: `effects`

Most commands read the paper's folder and write in it. `effects` lists what a command may do
beyond that, or in a person's name, so that a front end asks the person first:

| `kind` | The command may |
|---|---|
| `sends` | send a request to another computer. `says` tells what is sent and to whom, and it may be no more than the name of a file to fetch |
| `installs` | install or update programs, packages or an agent's skills on this computer |
| `act` | record or do, in a person's name, what only that person can: approve the manuscript, publish it. No assistant and no automatic run is to start it |
| `terminal` | wait for an answer typed at a terminal, or for a program at its other end. A job has neither, so there the command refuses or leaves that part undone |
| `runs` | run code that is not the engine's: the project's analysis scripts, whose own effects the engine cannot say |

```json
{"kind": "sends", "says": "Asks the CSL style repository, on GitHub, for ...",
 "when": [], "unless": [{"argument": "dry_run"}], "yes": null, "keys": false}
```

An effect applies to a run where every item of `when` holds and none of `unless` does. An item
holds where its `argument` is given: a flag that is on, or any value; where it has `among`, one of
those values. `yes` names the argument that gives the person's yes, where the command asks for one
itself: a front end asks on its own screen, showing `says`, and gives that argument only on their
yes. `keys` is true where it is done under a key of the person's, which `run` can be given
([below](#a-key-for-one-job-keys)). `doctor`'s is not a yes to `says` but to a plan the person has
seen: `agreed` takes that plan's fingerprint ([below](#asking-before-an-install-doctor)). So does
`confidential`'s, of the list of what would be deleted
([below](#deleting-somebody-elses-paper-confidential)), or of what would be read by which model
([below](#one-reading-of-somebody-elses-paper-confidential)).
`manuscript_guard.serve.declared.applying` works this out in Python.

- An effect listed may not happen. `lookup` sends nothing where every work was looked up
  already, and a live `build` fetches an image only where the manuscript names one by a web
  address. One not listed does not happen: `build --offline` lists none, and refuses a paper it
  would have to fetch something for.
- **What is not said is not "none".** `effects` is `null` for a command the engine has not said
  anything of, and `undeclared` lists the arguments it has not. Ask the person before running
  such a command, or one given such an argument, and before a `kind` you do not know. The
  engine's tests let neither into a release.
- They are the effects of a command run as a job. From a terminal, any command may also start
  the [daily update](install.md).
- What another program does by its own settings is not listed: Zotero, asked on this computer,
  syncs when it likes, and git, in a clone made without its older files, may fetch one from the
  project's own remote when it is asked for it.

## Running a command: `run`

```json
{"command": "check", "values": {"json": true}, "folder": "/papers/my-paper", "limit": 3600}
```

- `command`: a command of the capabilities document.
- `values`: the values of its arguments, keyed as its `arguments` key them, and checked against
  that schema. Left out, none is given. Among the several values of one option, one the command
  would read as an option, such as `--lookup`, is refused: what is run is what was asked for.
- `folder`: the folder the command runs in, as a terminal's would be; left out, the folder
  `serve` was started in. Relative paths among the values are read from it. Where the
  folder a request names is on a computer that is off, Windows takes most of a minute to say so:
  the request waits for that, a cancel ends its wait, and every other request is answered
  meanwhile.
- `limit`: the seconds the job may run, up to 604800 (seven days); left out, six hours.
- `keys`: a key of the person's, for this job alone ([below](#a-key-for-one-job-keys)); left out,
  none.

`serve` runs `<its own Python> -m manuscript_guard <the command line>` in that folder, with the
command's standard input closed. Nobody is at a prompt, as under a script: a command that would
ask the person, such as `review --run` before it sends a manuscript to a provider, refuses or
takes no, and says which flag says yes. A front end asks the person on its own screen and gives
the flag only on their yes.

The command has `serve`'s environment. On Windows its PATH also has, at the end, the folders that
installers have added since `serve` started, so a program installed meanwhile is found.

Neither `serve` nor a command it runs starts the [daily update](install.md), which installs and
updates programs with no yes: a front end asks first. One that also starts `lsp` sets
`MANUSCRIPT_GUARD_NO_UPDATES=1` for it.

While it runs, `serve` sends these notifications, each with the request's `id`:

- `job/output`, `{"id", "stream", "text"}`: what the command printed, `stream` being `stdout`
  or `stderr`, a line at a time with its line break, as it comes. A line longer than 65,536
  characters comes in pieces.
- `job/step`, `{"id", "step", "done", "total"}`: a step the command says as it starts, with how
  many of its items are done and of how many (both 0 for a step not counted). `audit` says
  `read`, `numbers`, `words`, `lookup` and `report`. `compare` says `versions`, `differences`,
  `before`, `after`, `letter`, `comments` and `written`, and within `before` and `after` the
  steps of the audit each runs. `build` says `check`, `write`, `supplement` where there is one,
  and `look-over`, which reads what was made; the build of a PDF and that of the annotated copy
  say the first two. `submit` says `check`, `write`, `supplement` where there is one, `marked-up`
  at a revision, `look-over` and `pack`; of a pack in LaTeX, all but `supplement` and `marked-up`.
  No other command says any yet.
- `job/waiting`, `{"id", "command"}`: the job has not started, because a tool that
  [`mcp`](mcp.md) gives an agent is running `command` in this paper. The job goes next, before any
  other tool. A front end says so, with its way to stop the job: a cancel ends the wait. The
  job's `limit` counts from its start.
- `job/begun`, `{"id"}`: a job that waited has started, so a front end stops saying that it waits.
  A job that did not wait sends none.

When the command has ended, the answer is `{"exit", "line", "json"}`: its exit status, the
command line it ran, after the program's name, and, where it was given `--json`, what it
printed, parsed (`null` otherwise, or where it printed no JSON). A front end can show `line` as
what the person would type at a terminal for the same result.

`line` takes what `run` takes and answers with the same `line` before anything is run, so that a
front end can show it beside the form as the person fills it in. It starts nothing and writes
nothing. What cannot be run (-32602 below) it refuses with the message `run` gives: an argument the
command needs and nobody has given yet, for instance. The line never has a key, so `keys` can be
left out of what `line` is asked. It answers while a job runs in the folder, where `run` refuses.
The line is a list, one item an argument; to show it as text, quote the items the way the person's
shell does.

The errors:

| Code | When |
|---|---|
| -32602 | `run` or `line` was asked for what cannot be run: a command that is not one, values its schema refuses, a folder that is not one or cannot be reached, a limit out of range, keys it does not use. The message says which |
| -32001 | a job runs in the folder already. `data` names it: `{"id", "command", "folder"}`. `id` is null where another `serve` runs it, for a second window |
| -32002 | the job ran past its limit and was stopped. `data` is `{"line"}` |
| -32003 | `text/save` and `text/reworded`: the file is no longer the one that was read, and nothing was saved or compared. `data` is `{"file", "digest"}`, [below](#the-papers-text-textfiles-textread-textreworded-textsave) |
| -32004 | `text/save` and `text/reworded`: the system does not let the file be read, or written, and nothing was saved or compared. `data` is `{"file"}` |
| -32006 | `assistant/ask`, `assistant/ask-letter`, `assistant/begin` and `assistant/turn`: the folder is [marked as somebody else's paper](refereeing.md#a-folder-of-its-own-that-no-model-is-given), and no assistant reads it, whatever model is named. `data` is `{"why": "confidential", "folder"}`, the folder being the marked one |
| -32800 | the job was cancelled, or the wait of a save |

Only one job runs in a paper at a time, whether this `serve`, another one or `mcp` started it: two
commands in one project can write the same files. A job is refused where a person's job runs, and
waits for an agent's tool. A command typed at a terminal is not seen. Jobs in different papers run
side by side.

What says that a paper is taken is a lock of the operating system's on a file of the person's own
folder, never of the paper's: `.manuscript-guard\holds` there on Windows, `Library/Application
Support/manuscript-guard/holds` on a Mac and `~/.local/state/manuscript-guard/holds` elsewhere, or
the folder that `MANUSCRIPT_GUARD_HOLDS` names, by its whole path. The lock ends with the program that has it, however
that ends. There are two small files a paper, named from the folder's path as a code, and nothing
takes them away. They hold the name of the command that runs, and nothing once it has ended. The name
of one that was killed stays there until the next command, and the paper is free all the same. Where
the system gives no lock, or names no home folder, jobs run as if there were none.

`$/cancelRequest` with the request's `id` stops the command and every program it started, at
once; the answer -32800 comes when they have ended, but for the cases under Limits. A file the
command was writing may be left half written, as when a command at a terminal is killed. A job
past its limit is stopped the same way. Programs a command left running when it ended on its
own, such as a browser it opened, are left as a terminal leaves them.

### A key for one job: `keys`

At a terminal the panel's keys are in the environment. A front end that keeps them itself, in the
system's own store, gives them to the job that uses them and leaves them out of `serve`'s
environment, which every job and every program a job starts can read:

```json
{"command": "review", "values": {"run": true, "yes": true}, "folder": "/papers/my-paper",
 "keys": [{"variable": "MISTRAL_API_KEY", "address": "https://api.mistral.ai/v1", "key": "..."}]}
```

- `variable` is the name the key is read from at a terminal, and `address` the one place it may be
  sent: the provider's `base_url`, letter for letter but for a slash at its end. `review --providers
  --json` gives both. The job uses it for a provider that has both, before a key of the same name in
  the environment, and sends it nowhere else. Moonshot's two services share a variable: give one
  key for each.
- They are taken only for a run one of whose effects says `keys`: `review --run`, without
  `--dry-run`. Given to any other, the request is refused with -32602.
- `serve` hands them to the job over its standard input. They are in no environment and on no
  command line, a program the job starts does not have them, and the next job has none.
- On Linux, give `serve` a socket for its standard input (`socketpair`), not a pipe. Any program
  of the same person can open a pipe there, at either end, and take a request before `serve` reads
  it. `serve` closes its own end to them and hands the keys on over a socket, and cannot close
  yours.
- They are taken from Python 3.11 on, and refused with -32602 before it: an older Python would run
  a `json.py` of the paper's folder inside the job.
- A provider that `paper.yaml` adds is at the address `paper.yaml` names, whoever wrote it. Keep a
  key with the address the person gave it for, and give the job that address. Where the paper now
  names another, the job does not use the key. It then has what the environment has, as at a
  terminal, or says that the variable is not set.
- `serve` never says one back. It is taken out of what the job prints, where
  `<SECRET:MISTRAL_API_KEY>` stands in its place, and out of `serve`'s log, its errors and the
  record of a crash. What is wrong with one is said by the variable's name. A value of fewer than
  six characters is not looked for: it is no provider's key, but the placeholder a server on the
  person's own machine asks for.

## The paper's text: `text/files`, `text/read`, `text/reworded`, `text/save`

A front end with an editor reads and saves the paper's text through these. It opens no file of it
by a path of its own, so what it may write is decided here. Each request takes the paper's
`folder`, as `run` does, and names a file as `text/files` lists it. They wait for no job, but for a
save while one writes the text.

**`text/files`** lists the files of the text, in the order they are printed, and then the covering
letter to the journal, where it is begun:

```json
{"files": [{"file": "manuscript/main.md", "part": "main", "format": "markdown", "digest": "9f2c…",
            "named_by": null}],
 "left_out": [{"file": "manuscript/tables/t1.md", "why": "analysis", "script": "analysis/02_tables.R"}],
 "unread": {"scripts": 0, "largest": []}}
```

- `part` is `main`, `supplement` or `letter`, and `format` is `markdown` or `latex`. The letter is
  the one of the next submission, in Markdown whatever the paper is, and no part of the paper: it is
  read, compared and saved as the other files are. `covering-letter --begin` writes it where there
  is none. Where no main file says
  which the paper is, as while a LaTeX one is gone or its `\documentclass` is being typed, the files
  of both are listed.
- A file is named by its path from the project's folder, with forward slashes. Where `paper.yaml`
  keeps the text outside that folder, the name begins as `paper.yaml` says it: `../text/main.md`, or
  a whole path. Give the name back as it came.
- `digest` is the SHA-256 of the file's bytes, or null where the file cannot be read. Ask again
  where something changed outside, and compare it with the one you hold.
- `left_out` are the files in the text's folder that are not to be edited, which the other
  requests refuse. `why` is `analysis` where a script of `analysis/` or `figures/` is seen to write
  the file: a statement of its own, in no function, condition or loop, writes it anew and gives its
  whole path in one string, `writeLines(tab, "manuscript/tables/t1.md")`, and the script names the
  file nowhere else, in a comment either: one that does may read it and write it back. The script's
  next run would write over what is typed there. A script of more than 200,000 characters, or one in
  Python that nests deeper than its parser goes, is not read for this and is only given in
  `named_by`. `why` is `link` where a link takes the file out of the text's folder, or out of the
  project where the text's folder is one above it.
- `named_by` is any other script that holds the file's name, in whatever words, or that copies files
  and names its folder; or null. It may write the file or only read it. Say so beside the file, with
  the script's name: where the script does write it, what is typed is lost at its next run. A script
  seen to write `main.md` or `main.tex` is given here too, since these two are never left out.
- How much is looked through has a limit, for each of these requests, since nothing can stop a
  look that has begun. A text's folder of more than 300,000 files and folders, of more than 1,000
  files of text or of more than 50 MB of text is refused (-32602) with what to do: the files of the
  paper's own format, or of both where no main file says which it is. So are
  `analysis/` and `figures/` where they hold more than 300,000 files and folders between them, and a
  `paper.yaml` of more than 200 kB. So is a device or a pipe in the place of `paper.yaml` or of a
  file of the text. The scripts are
  read from the smallest up, to 100 MB in all, and to less where the text has more than some forty
  files: one past that, a notebook full of pictures for instance, is not given in `named_by`. Past
  5 MB of scripts that name a file of the text, a script is only given there, and closes no file.
  `unread` says how many scripts were left so, and names the ten largest: say it to the person, since
  one of them may write a file that is listed as theirs. It is `{"scripts": 0, "largest": []}` for a
  paper of any usual size. A script that cannot be opened, because another program holds it for
  instance, is passed over and is not counted there.

**`text/read`** gives a file's text and its digest. The text has `\n` at the end of every line and
no byte-order mark, whatever the file has. A file that is not UTF-8 is refused (-32602), with what
is wrong with it.

**`text/reworded`** takes a text that is in no file yet, with the digest its file was read with, and
says what it changed besides the wording: a change somebody proposes, before the person takes it, or
what they have typed, before they save it. It writes nothing. `report` is what `manuscript-guard
reworded FILE --before COPY --json` prints once the text is saved, where `COPY` is the file as it was
read: `ok` is false where a binding, a citation or a typed number is gone, new or changed, and each
finding says which, and warns where a sentence claims more than it did.

- A finding's `line` is one of the text given, and null for what is gone, which stands on no line of
  it: show such a finding beside the text and not on a line. Where a message says "on line 3 before
  the edit", it counts the lines of the file as it was read.
- A file that changed since is refused as for a save (-32003), since the findings would be of
  somebody else's change. So is a LaTeX file (-32602), which the comparison does not read yet.
- Ask when the person stops typing, not at each key: a comparison that has begun is not stopped by a
  cancel, and a long text takes a second or more.

**`text/save`** takes the text back, with the digest it was read with, and answers with the new
one, to give at the next save.

- It writes only where the file on the disk is still the one with that digest. Where it is not,
  nothing is written and the error is -32003, whose `data` has the digest of what is there, or null
  where the file is gone. Read it again and show the person both.
- A text saved as it was read leaves the file the same, byte for byte, and does not write it. A
  line that stays where it was among the others keeps its line ending, and the file its byte-order
  mark; in a file of thousands of lines, one that is said very often may take the ending at its
  place. A line changed keeps the ending of the one it takes the place of, and a line added, or moved
  to another place, ends as the one before it.
- While a job of the paper writes the text (`bind` or `import` with `apply`, `setup apply`), a
  save waits for it, and is then held to the file as that job left it. A cancel ends the wait, and
  nothing is saved. A save waits for no other job: a check may run for minutes.
- A save that is being written is written to its end, whatever is cancelled, and its answer says
  that it was. `exit` and the end of standard input wait for it, and give up one that waits, or
  that still looks for its file: nothing is then written.
- The file is written beside the old one and put in its place, so a reader sees one or the other,
  whole. Where another program holds it, reading it and writing it are each tried for a fifth of a
  second. Then the error is -32004, as for a file its owner made read-only, or one with a second
  hard link: nothing is written, and the message says why.

The text of a request is in no log and in no message of an error.

## A journal's letter: `letter/divide`, `letter/enter`

**`letter/divide`** takes the text of a letter a person pasted, with no folder, and answers with
its division into points. `respond` with `letter` and `json` prints the same of a Word document, a
PDF or a text file. The schema of both is
[`letter.schema.json`](../src/manuscript_guard/contracts/schemas/letter.schema.json). Neither
writes anything: a front end shows the division, the person joins, splits or renames the points,
and only then do they go into the round, by `letter/enter`.

```json
{"schema": "manuscript-guard/letter/1", "source": {"file": null, "format": "pasted"},
 "screened": {"found": [], "unread": [], "more": 0, "notes": [], "said": []},
 "counts": {"lines": 3, "points": 1, "left_out": 1, "unsure": 0}, "doubts": [],
 "reviewers": [{"id": "reviewer-2", "named": "Referee #2", "points": 1}],
 "pieces": [
   {"kind": "left-out", "text": "Referee #2\n", "first": 1, "last": 1, "doubts": [],
    "why": "heading", "says": "a heading"},
   {"kind": "point", "text": "3. State the dose\nand the unit.\n", "first": 2, "last": 3,
    "doubts": [], "reviewer": "reviewer-2", "id": "2.3", "named": "Referee #2", "section": null,
    "number": "3", "label": "3. ", "comment": "State the dose\nand the unit."}]}
```

- **No line is lost.** `pieces` come in the letter's order, and their `text`s one after the other
  are the letter, each line ended by `\n`. Two points are joined by joining their texts, with what
  is between them, and one is split anywhere in its text.
- A piece may begin in the middle of a line, after "Reviewer 1: " for one. `first` and `last` are
  lines counted from 1, less the blank ones at either end.
- `why` a piece is no point: `opening`, `heading`, `closing`, `rule` (a line drawn across), or
  `form` (a question of the journal's form).
- `doubts` of a point, of a heading and of the letter say what could be otherwise, by a `code` that
  does not change and a sentence in English. A point with none was numbered by its reviewer, in
  order. Show the others to the person first.
- `id` is one to file an answer under, no two of a reviewer the same: `2.3`, `E1` for the editor,
  `2.minor.1` where two lists have a 1. `reviewer` is one a round takes.
- `screened` is what the letter hides, as `screen --json` says it of a file. Show it before the
  letter is given to an assistant.
- A letter past 4 MB or 50,000 lines is refused (-32602).

The text of a request is in no log and in no message of an error, and it is not kept.

**`letter/enter`** puts the points of a divided letter in a round, once the person has put the
division right, and answers with how many it added:

```json
{"file": "revision/round-1.yaml", "digest": "9f2c…", "added": 12, "kept": 0}
```

- `divided` is the object above with its `pieces` joined, split and renamed, and `text` the letter
  as it was given to be divided, or the `text`s of its first division one after the other. Pieces
  that are not the whole of it are refused, so that no line is lost on the way. Of `divided`, only
  `schema` and `pieces` are read, and of a point its `text`, `reviewer`, `id` and `label`, which
  is empty where the piece does not open on its number.
- `round` is the number of the round, or left out for the last one, which `respond` with `open`
  began. `digest` is the one `respond` with `json` gave of it: a round saved since is refused with
  -32003, as by `text/save`, and one the system does not let be written with -32004.
- A point the round has with the same words stays with its answer, and is counted in `kept`. One it
  has with other words is refused, and nothing is written.
- It is no job, since the values of one are a command line: other programs can read those, and
  Windows takes no line of more than 32,767 characters. The text of the letter is in no log and in
  no message of an error.

## A person's reading: `reading/finish`

It files what one person made of the paper as a reading of the review panel, whole, and seals it,
as `review --finished` does ([review-panel.md](review-panel.md)). `reading` is an object with the
schema
[`finished-reading.schema.json`](../src/manuscript_guard/contracts/schemas/finished-reading.schema.json):

```json
{"schema": "manuscript-guard/finished-reading/1", "round": 1, "reviewer": "statistics",
 "reader": "Ada Example", "manuscript_sha256": "9f2c…", "verdict": "minor-revision",
 "findings": [{"severity": "major", "quote": "a lower bound of the confidence interval",
               "finding": "Say which level."}]}
```

```json
{"file": "review/round-1/statistics.ada-example.yaml", "filed": true,
 "findings": [{"id": "r1-01", "quote": "found", "words": null}], "not_printed": null}
```

- `manuscript_sha256` is the one `review` with `json` gives. **Ask for it before you show the
  text**, and keep it with the reading. Where the text has changed since, the error is -32003 and
  nothing is filed: show the person what changed, and ask again once they have read it. The digest
  is of the manuscript's own files: a result that changed since, and the number the text prints of
  it, is not seen.
- `findings` come back in the order they were given. `quote` is `found`, `not-found`,
  `too-short`, with the number of its words in `words`, or null for a finding that quotes nothing.
  At least four words count, or a heading's title, or two whole cells of a table's row.
- `not_printed` says why the text could not be made as the build prints it, or is null. Where it is
  set, do not say of a quote that it is not in the text: one with a printed number could not be
  looked for.
- **A sealed reading cannot be put right.** With `look` true, the answer is the same with `filed`
  false, and nothing is written: ask so first, and let the person choose more words where a quote
  is too short.
- A reading is filed once. A second one by the same reader in the round is refused, and so are a
  round past the next one, and a reviewer on no panel with no `remit`, which says what they look
  at.
- The error for a reading of another form names the place, such as `findings/0/severity`, counted
  from 0. Where the system does not let the record be written, or another program is writing the
  panel, it is -32004.
- What the person wrote is in no log and in no message of an error, and no command line holds it.

## A person's reading of a figure: `figure/finish`

It files what one person saw in a figure as the record G10 reads, as `review --finished` does.
`review` with `figures` and `json` ([below](#the-figures-figures)) gives all there is to show:
the picture's files, its legend, and the seven questions. `reading` is an object with the schema
[`figure-reading.schema.json`](../src/manuscript_guard/contracts/schemas/figure-reading.schema.json):

```json
{"schema": "manuscript-guard/figure-reading/1", "figure": "figures/forest.svg",
 "content_sha256": "9f2c…", "reader": "Ada Example", "verdict": "pass",
 "checks": [{"id": "values-match-results", "ok": true, "note": "3.84 is in the table too."}],
 "findings": [{"severity": "warn", "message": "The legend does not say what the bars are."}]}
```

```json
{"file": "figures/forest.review.yaml", "filed": true,
 "earlier": "figures/forest.earlier-1.review.yaml"}
```

- `figure` is the `file` that `review` gave of it, and `content_sha256` the digest. **Ask for them
  before you show the picture**, and keep them with the reading. Where the figure has been drawn
  again since, the error is -32003 and nothing is filed. The digest is of the picture: a legend
  that changed since is not seen.
- `checks` answers all seven questions, one of which is shown above, each with what was seen in
  the person's own words. The question sent back as the answer is refused, and so is one left out.
- **Let nobody answer without looking.** The engine cannot tell. Show the picture beside each
  question, and fill in no answer yourself.
- A `fail` in `findings`, a question with `ok` false, or the verdict `concerns` stops the paper
  until the figure is put right and read again. The author answers a `warn` in the paper.
- **A figure can be read again, by anybody, and no reading is lost.** `check` goes by the newest.
  The one it had is kept in `earlier`, null where it had none, with the author's reply to it. The
  same reading sent twice is refused, and so is any while the figure's record is a form that
  somebody began and did not finish, or cannot be read: the message says which.
- `look` and the errors are those of `reading/finish`, and the person's words are kept from logs
  and messages in the same way.

## Asking before an install: `doctor`

`doctor --install` asks for a yes typed at a terminal, which a job does not have. A front end
asks the person itself, and gives their yes tied to the plan it showed them:

1. Run `doctor` with `{"json": true}`. `plan.choices` lists what can be installed or updated
   here, each with its `key`, its `name`, whether it is an `install` or an `update`, the
   `actions` it takes alone, and whether the plan has it when nothing is picked (`in_plan`).
   manuscript-guard itself is not among them, nor an update of the pypdf in its Python: a front
   end brings its own engine.
2. Let the person tick what they want, then run `doctor` with
   `{"json": true, "only": ["pandoc", "poppler"]}`, the keys they ticked. Show them
   `plan.commands`, `plan.updates`, `plan.r_code` and `plan.better_bibtex` of that answer: this
   is all that will be run or fetched.
3. On their yes, run `doctor` with
   `{"install": true, "only": ["pandoc", "poppler"], "agreed": "<plan.fingerprint>"}`.

doctor makes the plan anew, and where it is no longer the one the fingerprint stands for it
installs nothing, exits 2 and says so: ask it again and show the new plan. The yes is the
person's, so a front end's assistant is never to give it. `agreed` is taken only in a job: at a
terminal the yes is typed. An installer may show a window of its own, as Windows' question about
an administrator's rights.

## Asking before the panel sends: `review`

`review --run` asks for a yes typed at a terminal, which a job does not have. The manuscript is
unpublished, so a front end puts the question to the person itself, with what the engine says:

1. `review` with `{"providers": true, "json": true}` lists the providers there are here, each with
   where it is, the variable its key is read from, whether that is set, and its `terms`: who
   receives a request, what they keep of it, whether they train models on it, what can be asked
   of them, the pages that say so and the day those were read
   ([`review-providers.schema.json`](../src/manuscript_guard/contracts/schemas/review-providers.schema.json)).
   A provider the author added has no `terms`: only they know what they agreed to. `models`
   gives each model of the paper's list with where it goes, in a word (`goes`) and in words
   (`where`), and the `terms` of who reads it. `passed-on` is a model that the Ollama on this
   computer passes on, to its own servers unless `where` names another host. `not-known` is one
   that Ollama has not said it of, being off or not listing it: never show it as staying on this
   computer. Start Ollama and ask again.
2. `review` with `{"run": true, "dry_run": true, "json": true}` sends nothing and says what a run
   would send
   ([`review-sending.schema.json`](../src/manuscript_guard/contracts/schemas/review-sending.schema.json)).
   Show the person `sends` (the files, and what is never sent), `to` (each provider with its
   host, its `terms`, its calls and bytes), `size` and `reply`. `as_text` names a file that holds
   the requests as text, to read before they go. `goes` is `this-machine` for a server on this
   computer, `passed-on` where that server is known to hand the call to somebody else, and
   `not-known` where the Ollama there has not said. Where `stops` is not empty a run sends
   nothing, for the reason it gives; a call that is `not-known` is always one.
   A paper may come from somebody else, and its `paper.yaml` with it. Where `builtin` is false,
   `paper.yaml` chose the address and the variable: `set` there may be a token of the person's for
   something else, so ask them for the key rather than count on the environment. Where one
   of the paper's folders is outside its own, by `paths` in `paper.yaml` or by a link, or a link
   takes there the plan or what the panel writes, both this step and the next exit 2.
3. On their yes, run `review` with
   `{"run": true, "yes": true, "agreed": "<fingerprint>"}` and the job's `keys`
   ([above](#a-key-for-one-job-keys)). Give the same `one_each` and `design` as in step 2, and the
   `round` its document says.

The run makes the plan anew. Where a request or its address is no longer what the fingerprint
stands for, it sends nothing, exits 2 and says so: ask again and show the person what it says now.
Where every reading has been filed since, it says that there is nothing to send, as a dry run does.

The yes is the person's, so a front end's assistant is never to give `yes`.

The terms are what the providers' own pages said on the day given, for an account with no
agreement of its own. Show the day and the pages with them.

## The assistant: `assistant/ask`, `assistant/turn` and the rest

A conversation about one paper with one model, which reads the paper through tools and writes
nothing in it: a change it proposes is the person's to take. The capabilities document has it under
`assistant`: its requests, its tools with their titles and what each can give, and the names of its
schemas, which are under `output_schemas`.

**First, the question.** `assistant/ask` answers a document of `assistant-sending.schema.json`: the
provider, where what is sent goes, its terms, the kinds of things that may go, those left out and
why, and those the person can leave out. Show it, and ask. `holds`, beside a kind, says what it holds
that its name does not: the paper's holds the authors' names, the records of its reviews and the
co-authors' comments. Show that with the kind. Its `fingerprint` is what a yes is given
as, for that model and with that `leave_out`. It is null where `stops` says that nothing may be sent.
Nothing is sent by asking, but an Ollama on this computer is asked which models it has.

**Then the conversation.** `assistant/begin` gives it a name. It is refused with -32602 where
`stops` is not empty, and the message is what stops it.

```json
{"jsonrpc": "2.0", "id": 7, "method": "assistant/turn", "params": {
  "conversation": "5f0c...", "model": "anthropic/<model>", "said": "Are the Methods complete?",
  "agreed": "<the fingerprint>", "leave_out": [], "letters": [],
  "keys": [{"variable": "ANTHROPIC_API_KEY", "address": "https://api.anthropic.com/v1", "key": "..."}]}}
```

- `said` is what the person says. Null goes on where the last turn ended, where its answer said
  `waits`.
- `agreed` is the fingerprint the person said yes to, given with every turn. The engine works out
  again what the turn would send and holds the yes to it: where the provider, its address or its
  terms, the model, the kinds or what is said of them changed since, nothing is sent, and the turn
  ends `refused` with the kind `not-agreed`. Ask again then.
- `letters` holds `{"round", "agreed"}` for each round whose letter the person agreed to send, with
  the fingerprint of `assistant/ask-letter`. Give them with every turn too, since what was read is
  sent again. `check` and `next` quote the letter of each round given here, and leave out the findings
  that quote another's; their answer counts those in `left_out`, as it does those that quote a script
  where the code was left out.
- `keys` is as [for `run`](#a-key-for-one-job-keys): the variable and the address are `to.key.variable`
  and `to.base_url` of the question. It is used for this turn and let go. The environment's own is
  not used.

The answer is a document of `assistant-turn.schema.json`: `how` it ended, `why` in words, the
`steps` begun, the tokens `sent` and `received` as the provider counts them, and whether something
`waits` for an answer. A step that was stopped before its request went is counted too. A turn the
provider refused, or that the person stopped, is an answer too. One is `failed` with the kind
`record` where the record of the conversation cannot be written: then nothing goes out, and `why`
says what to put right. Its error is -32602 for a request or a paper that cannot be read, and -32001
while another turn of the same conversation is under way, with that one's `id` in `data`. Where the
folder has been marked as somebody else's paper since, it is -32006 before anything is sent, or a turn
that `failed` with the kind `confidential` where it had begun.

**Meanwhile** the server sends `assistant/event`, each with the turn's `id`, its `conversation` and
an `event`, described in `assistant-event.schema.json`:

| `event` | what it says |
|---|---|
| `words` | `text`, a piece of the answer, to add to the last one |
| `tool-asked` | the model asks for a `tool`, with what it is `given`; `call` names this call in the events below |
| `tool-waits` | the tool waits for the `command` that runs in the paper |
| `tool-begins` | it waits no more |
| `tool-answered` | `line`, what was read in a few words; `text`, all that the model is given of it; `failed`; `found`, what `screen` found in words somebody else wrote; and `proposal`, the change it proposes, or null |
| `counted` | the tokens of one request |

Show the words as plain text: a picture or a link in them could carry what the model read to another
address. Show `text` where the person opens a tool's line, since it is what left the computer.

`assistant/stop` ends the turn: no more is read of the answer, a tool that runs is stopped, and the
turn is answered `stopped`. `$/cancelRequest` of the turn does the same, with the error -32800 as its
answer. The conversation can go on after either. `assistant/end` stops a turn too, and forgets the
conversation. A conversation is held in memory alone, and ends with the process. That it took place
is written in the paper, in a file of `ai-use/`: the provider, the model asked for, those that
answered, and each change taken. Tell the person so before the first turn.

## A change the assistant proposes: `assistant/accept` and the rest

The assistant's tool `propose_edit` writes nothing. Its `tool-answered` event has the change as
`proposal`, a document of `assistant-proposal.schema.json`: the `file`, its `section`, the `passage` as
the file has it, the `words` to put there, `why` in the model's words, what it is for (`purpose`), and
`report`, what it changes besides the wording, which is `check`'s shape. Show the change in the text,
with each finding of the report above it. No tool answers one: `accept` is for the person's hand
alone, and the capabilities document lists it as an `act`.

`assistant/accept` puts it in the text and saves the file:

- `text` is the text in the editor and `digest` the one the file was read with, as for `text/save`. What
  the person typed and has not saved is saved with the change: say so on the button where there is any.
- `words` is the passage as it is to read, whole, and null for the change as it was proposed. To take it
  in part, join for each of its `parts` the side `now` where it is taken and `was` where it is not.
- `purpose` puts right what the change is for, and null leaves it.

It answers `assistant-accepted.schema.json`: the text and the digest to go on with, and whether the
change was taken as proposed, in part or in other words, which the engine works out and records. It
waits as a save does. Its errors:

| Code | What happened | What to do |
|---|---|---|
| -32003 | the file changed since it was read | as for a save |
| -32004 | the text or the record could not be written; neither was | show the message |
| -32005 | the change may not be made: `data.why` says which rule in a word, and `data.report` has the comparison where there is one | show the message; the proposal can still be answered |
| -32005, `data.why` is `gone` | it was answered already, or its conversation has ended | take it off the screen |
| -32001 | another window is writing a change in this paper | try again |

`assistant/refuse` leaves it out, and the record counts it and holds none of its words. A proposal is
held in memory until it is answered or its conversation ends.

**What was left.** A change is in the record before it is in the text, so an engine that is killed in
between leaves a mark. Ask `assistant/unfinished` when a paper is opened, before anything of the
assistant's is shown. It answers `assistant-unfinished.schema.json`:

- `settled`: how many had been written after all. Nothing to say.
- `offered`: those that had not, as proposals again, in the words the person had taken and with no
  `why`. Say that the engine stopped before they were written.
- `asks`: those whose file is neither what it was nor what it was to be. Ask of each whether it is in the
  text, and give the answer with `assistant/settle` and its `change`.
- `unread`: the files of those that could not be looked at, which wait for the next opening.

## The wordings a round asks for: `review`

`review` with `suggestions` and `json` gives each wording that a round's readers ask for, with where
its words stand in the text today, for a program that shows it at its place. It writes nothing and
builds nothing. `round` chooses the round, else it is the last, and is the one other argument it
takes. Its schema is
[`review-suggestions.schema.json`](../src/manuscript_guard/contracts/schemas/review-suggestions.schema.json).

```json
{"schema": "manuscript-guard/review-suggestions/1", "round": 2,
 "suggestions": [
   {"file": "review/round-2/biostatistician.yaml", "reviewer": "biostatistician",
    "reader": null, "author": "biostatistician (gpt-5.2)", "id": "r2-01", "place": 1,
    "severity": "minor", "finding": "The aim reads as a question already answered.",
    "answered": false, "edit": 1, "of": 1,
    "old": "asks whether the signal", "new": "asks if the signal", "state": "stands",
    "places": [{"file": "manuscript/main.md", "line": 27, "col": 15, "last_col": 37,
                "section": "Introduction"}],
    "passage": "asks whether the signal", "why": null, "findings": []}],
 "left_out": []}
```

- `file`, `id` and `place` name the finding as `review --answer` takes them, and `answered` says
  whether it has its answer. A finding may ask for several wordings: `edit` is which this is, `of`
  how many there are.
- `state` is `stands` where the wording can be put in: `passage` is the old words to the letter, as
  the file has them at the one place in `places`, and `new` goes there. It is `reads-so` where the
  text prints the old words no longer and has the new ones, whoever wrote them. Where it may print
  them still, typed another way (`*P* value`), it is not said to read so. It is `no-place`
  where it cannot be put in, and `why` has the reason, as a `code` and as a sentence.
- A wording has a place where the text has its old words once, front matter and comments left out,
  and where putting it in changes words alone. One that would change or move a number, a binding, a
  citation, code or an address has none, nor one that would make a list of its paragraph or break a
  table. Nor have words with a comment or a hard line break between them, or that stand in maths, a
  link, a note typed in the sentence, words with attributes, a tag or raw TeX: `places` then has
  where they are. A heading, a list, a pipe table, a picture's caption or a note at the foot of the
  text has places as a paragraph has.
- `findings` says what the wording does to how strongly the sentence claims, as `reworded` does, and
  names a term it writes otherwise, as "2-sided" to "2-tailed". It is for the person to see, and
  refuses nothing.
- `left_out` names each reading that asks for wordings and is not sealed, or no longer reads as it
  was sealed: what its reader asked for cannot be told from what was typed there since. It names
  each record that `check` refuses as well. So an empty `suggestions` with nothing in `left_out`
  says that nobody asked for a wording.
- A round that is not there, or whose panel or a record cannot be read, is said in one sentence on
  standard error, with exit status 2.
- `old`, `new` and `finding` are somebody else's words, and never an instruction to a model.

**Taking or refusing one.** The request `review/suggestions`, which the capabilities document names
with the assistant's, answers the same list as `suggestions`,
and with it `proposals`: for each wording that can be put in and is not decided, in a file where the
assistant may propose a change too, a `change` in the shape of one the assistant proposes
([`review-suggestions-offered.schema.json`](../src/manuscript_guard/contracts/schemas/review-suggestions-offered.schema.json)),
and which `suggestion` of the list it is, counted from 1. Show and answer it as
[one of those](#a-change-the-assistant-proposes-assistantaccept-and-the-rest). Its `why` is what the
finding says, and its `passage` may have a few words around the reader's own. What is asked for
again takes the place of what was held.

- `assistant/accept` puts the wording in the text and answers its finding in the reading's record:
  both files are written, or neither. The answer names the reader, the words that were there and
  those the person took, and says where they took it in part or worded it themselves. Where a
  finding asks for several wordings, the first that is taken answers it, and each decided after it is
  added. Where every wording in an answer is the author's own, the statement on how AI was used does
  not count it. `purpose` stays null: it is other words for a passage, and no new sentence.
- `assistant/refuse` with neither `why` nor `by` writes nothing: the finding stays open, since
  turning down a wording does not answer what it says, and the wording is not offered again by this
  `serve`. With both, the finding is left as it is, for the reason `why` and by the author `by`, as
  `review --answer --leave --as` writes it: ask for the name each time.
- The error -32005 has `data.why` as `answered` where the finding has its answer already, its record
  was changed since, or the name is no author's, and as `no-place` where the text changed so that
  the wording has no place where it was shown, as in a comment. The change waits on.

## How AI was used: `review` and `declare`

The AI-use statement is made from the records and from what an author declares that no record
shows, and there is none before an author has declared:

1. `review` with `{"ai_use": true, "json": true}` says what is on record and what is declared
   ([`ai-use.schema.json`](../src/manuscript_guard/contracts/schemas/ai-use.schema.json)). Draw the
   list from `kinds`: an engine may add one. Where `in_statement` is false the statement does not
   name that kind's models: show it apart. `statement.text` is the statement as the paper prints
   it, without the citation of the toolkit at its end; where it is null, `statement.why` says why,
   in English. `statement.placed_in` names the files that print it. Where there is none,
   `statement.written` is what goes in the text.
   A record of a conversation with the writing assistant says in `assistant` how many of its changes
   were accepted, how, and for what, and in `answered` which models answered, the names the statement
   gives; it is null for the other kinds. `damaged` names each such record that cannot be gone by:
   what the assistant did is then not known whole, and there is no statement, so do not say that
   nothing was used. Where `later` is true the record is whole and a later version's: do not call it
   damaged, ask for the engine to be updated.
   `unread` is what stands under `ai_use` and is not read as a declaration, as YAML reads it: a
   sentence, a use outside `uses`. Show it, and do not say that nothing is declared.
2. Ask the author, one of `authors`, for each use of a tool the list does not show, `purposes`
   being what it can be for. `declare` with `{"subject": "ai-use", "as_": "<author>", "tool": [...],
   "purpose": [...], "what": [...], "agreed": "<fingerprint>"}` writes it, the lists one item to a
   use in the same order and `provider` beside them, an empty text for a tool with none, or not at
   all; `{"none": true}` in their place says that there was nothing else. Give the uses declared
   before too, unless the author takes them out: one left out is refused without `"replace": true`.
   So is anything in `unread`: ask the author to give it as a use, then send `"replace": true` with
   the uses declared before, since it takes out all that is not given.
   `"reviewed": true` adds that the authors reviewed what the tools produced, edited it as needed
   and take full responsibility for the paper.

`declare` is an `act`: only the author's own click starts it. It exits 2 with nothing written
where the records or the declaration are no longer what the fingerprint stands for: show them again
and ask again.

## The reporting checklist: `checklist`

1. `checklist` with `{"json": true}` gives the guidelines paper.yaml names
   ([`checklist.schema.json`](../src/manuscript_guard/contracts/schemas/checklist.schema.json)): of
   each, its items in its own words (`text`), what the paper answers to each (`where` and `quote`,
   or `not_applicable`), what that comes to (`state`), and what `check` says of it at the paper's
   stage (`findings`). `findings` beside `checklists` is of which guidelines are named: one that the
   text says was followed and paper.yaml leaves out, for one. Show a guideline's `licence` with its
   items: some may not be passed on.
2. A list that is `not-retrieved` is not here yet. With `can_fetch`, `fetch` and then `transcribe`,
   each with `{"guideline": "<name>"}`, get it and read it: `fetch` is a `sends`, so ask first. Say
   which site is asked, by `download_url` (it can be an open archive and not the publisher), and
   show its `licence`: of a list that is not here, both are as its recipe has them. Where the
   download fails, `fetch` prints the name under which it looks for a file that a person saves.
   Without `can_fetch`, there is no recipe for it, and a person has to write one.
3. `checklist` with `{"guideline": "<name>", "item": "<id>", "quote": "<words>", "agreed":
   "<fingerprint>", "json": true}` writes the words that a person selected in the paper, as it is
   saved, for the answer to that item, with the place they stand in; with `not_applicable` in the
   place of `quote`, why the item does not apply; with `{"take_back": true}`, that it has no answer.
   It prints the same document, with that item alone as it then stands, and `written`: what was
   done, and the answer that was there before.

`fingerprint` is an item's own, and an answer to another item does not change it. The command exits
2 with nothing written where the item or its answer has changed since; where the paper does not have
the words, or has them in two places (give `where`: the sentence names both); and for a reason that
is none, such as "n/a". Whether the words do what the item asks is said by nobody but the person: do
not write an answer that they have not seen beside the item.

## An author's approval and a person's sign-off: `approve` and `sign`

Each is a person's own act, so each is asked for in two steps: what there is, as data, then their
yes with the fingerprint of what they were shown.

1. `approve` with `{"json": true}` says of each author where their approval stands (`state`): of the
   paper as it is, of an `earlier` version, or none
   ([`approve.schema.json`](../src/manuscript_guard/contracts/schemas/approve.schema.json)). It says
   what `submit` says once it has made the pack. `documents` says of each built document which
   version it was made from: show an author one that is `current`, and build again where none is,
   since `fingerprint` is of the paper's files and cannot tell that a page showed an old one. One that
   the paper no longer makes, as a supplement taken out of it, is not listed. Show
   `front` with it: the title page, who did what and the declarations, as `submit` prints them. An
   approval is of those too, and a document stays `current` where only the title has changed.
   `approve` with `{"as_": "<author>", "agreed": "<fingerprint>"}` then writes the approval.
   `came_by` is there where the author approved on their checker page, and `checker import` recorded
   it: say so beside their name.
2. `sign` with `{"json": true}` says what can be signed
   ([`sign.schema.json`](../src/manuscript_guard/contracts/schemas/sign.schema.json)): of each of
   `sign_offs`, why it needs a signature (`findings`, and `quotes` where the person judges the paper
   by a page's own words), `who` may give it, or why `nobody` may, and where the one there is stands
   (`state`). `sign` with `{"as_": "<person>", "finding": "<id>", "agreed": "<fingerprint>"}` writes
   it, with the `fingerprint` of that one: each has its own.
   `named_only` is what the list leaves out, being worked out from more than the paper: the package
   to deposit, a bundle, a release from the vault, what the assistant may send. `sign` with
   `{"json": true, "finding": "<id>"}` says one of those, with the id its own command gives. Do not
   say that nothing is left to sign without it.

Give `as_` the person's `as`, which names them and nobody else; where it is null, authors.yaml does
not tell them from another author, and they cannot approve or sign before it does. An address that two
authors give names neither, and each approval has a file of its own. `note` is what
they say with it. Both are an `act` without `json`: only the person's own click starts them. They
exit 2 with nothing written where what was shown has changed since: show it again and ask again. For
`sign`, that is so too where somebody else signed meanwhile. Without `agreed` they write what stands
when they run, as at a terminal.

## Deleting somebody else's paper: `confidential`

A paper a journal sent is kept
[in a folder of its own](refereeing.md#a-folder-of-its-own-that-no-model-is-given), and is deleted
once the review is sent. `confidential delete` asks for a yes typed at a terminal, which a job does
not have, so a front end asks the person itself:

1. Run `confidential` with `{"verb": "delete", "folder": "<folder>", "dry_run": true, "json": true}`
   ([`confidential-deletion.schema.json`](../src/manuscript_guard/contracts/schemas/confidential-deletion.schema.json)).
   Nothing is deleted. Show the person every one of `files`, what they put there themselves too, with
   `bytes`, and say that it is for good. Say what is not reached: the file that was copied in, a copy
   made elsewhere, a cloud drive's own history, a backup, and where `repository` is not null, that
   repository's commits. Say of every folder that if a model on this computer was given the paper,
   Ollama can keep what it read: on some Macs, on the disk for a day after its last use. An empty
   `readings` does not rule that out: a reading that was stopped or failed leaves no file.
2. On their yes, run it with
   `{"verb": "delete", "folder": "<folder>", "agreed": "<fingerprint>", "json": true}`.

It lists the folder again, and where a file came, went or was written since it deletes nothing,
exits 2 and says so: show the new list and ask again. It exits 1 where something could not be
deleted, often a file that is open in Word. `left` names it with the system's own reason, and it is
still marked: say which, and once it is closed begin again at 1, since the list is now another.
(Should a full disk keep the mark from going back, `left` names `confidential-paper.yaml` and why.)
Where the only one is `"."`, all that was in the folder is gone, and the folder stays, empty and with
no mark: a program is in it, or the person may not write in the folder above it. `why` says which, in
the system's words. Before the second step a front end closes what it has open there itself.

It is an `act`: only the person's own click starts it.

## One reading of somebody else's paper: `confidential`

A model that Ollama runs on this computer can read such a paper once
([refereeing.md](refereeing.md#one-reading-by-a-model-on-your-own-computer)). The command asks at a
terminal whether the journal allows it, so a front end asks that itself:

1. Run `confidential` with `{"verb": "read", "folder": "<folder>", "dry_run": true, "json": true}`
   ([`confidential-read.schema.json`](../src/manuscript_guard/contracts/schemas/confidential-read.schema.json)).
   Nothing is read by a model. `models` are those of this computer's Ollama, and `why` is null for
   each that can be used. Where none can, `silent` says why, or the list is empty. Choose none for the
   person, and remember none.
2. Run it again with `"model": "<name>"`. Show what would be read (`files`, `words`), what would not
   (`not_read`, `notes`), and where `to_a_model` is above 0, that so many places in the paper tell a
   model what to do. Say that Ollama can keep the text on the disk for a day, on some Macs. Then ask:
   "Many journals forbid this, or want to be asked first, even for a model on your own computer. Has
   this journal allowed it?"
3. On their yes, run it with `{"verb": "read", "folder": "<folder>", "model": "<name>", "agreed":
   "<fingerprint>", "json": true}`, and `minutes` where 60 is not enough. It may take all of them:
   cancel the job where the person stops it, and nothing is kept.

Exit 2 is that nothing was begun: the model does not run here, the paper is too long for it, or
something changed since it was shown. Standard error says which, and the person is asked again. With
exit 0 `reading` is the reading, which is kept at `kept` in the folder. With exit 1 `failed` says why
there is none, in a word and in a sentence. Where the word is `not-kept`, the file could not be
written, and `reading` has it all the same.

Say beside the points that a model is often wrong. What is in `apart` is not for use, and `why` says
why: show it apart or not at all.

`report_draft` writes the beginning of the person's report, `.md` or `.docx`, beside `model` or, without
it, from the newest reading in the folder: no model is then asked, so there is no question and no
`agreed`. Each paragraph of the model's begins with `[Model]`. `draft` is the file, or null where it
could not be written, which `failed` says (`no-draft`). A front end that writes one itself marks each
paragraph as the model's until the person has taken it over.

It is an `act`: only the person's own click starts it.

## What `check`, `audit` and `compare` print

Each has a schema, which the capabilities document gives with the command:
[`check.schema.json`](../src/manuscript_guard/contracts/schemas/check.schema.json),
[`audit.schema.json`](../src/manuscript_guard/contracts/schemas/audit.schema.json) and
[`compare.schema.json`](../src/manuscript_guard/contracts/schemas/compare.schema.json). A field added keeps a
schema's number, and one renamed or removed raises it, so take the schema from the engine you
started rather than keeping a copy. The three say a finding's `severity`, `path`, `line`, `key`,
`said` and `forms` alike, and differ in the rest:

- `check` names a file by its whole path, as the system writes it; `audit` and `compare` by the
  path they were given, with forward slashes.
- `check` says a question to the author with `"question": true`, and says nothing of it on any
  other finding. In `audit` and `compare` every finding has `question`, true or false.
- `audit` and `compare` answer in another shape where they have no report to give, a paper that
  cannot be read for one: `{"ok": false, "error": …, "details": […]}`, with exit status 2.
- `audit` ends with 2 as well where it cannot write a file it was asked for (`--pdf`,
  `--commented`, `--cited` and the like), and `json` is then the whole report, its findings
  included. `not_written` lists each such file with its `option`, its `path` and `why`; no report
  has it where every file was written. Show the findings, and say which file is missing.
- After exit status 2, of any of the three, `json` can be null: the reason is then in the `stderr`
  it wrote. It always is where `check` ends with 2.
- `audit` ends with exit status 0 whatever it found, unless it was given `--strict`. Read `ok`.
- `check --next` gives the findings and the next step from one run of the gates: its `next` is what
  `next --json` prints of the project checked, which
  [`next.schema.json`](../src/manuscript_guard/contracts/schemas/next.schema.json) describes.

## What `build` prints

`build --json` prints one object on every exit, 0, 1 or 2, and its sentences go to standard
error. Its schema is
[`build.schema.json`](../src/manuscript_guard/contracts/schemas/build.schema.json), which takes the
findings, the counts and the stage from `check`'s by reference: the capabilities document gives
both, and what shows a finding of `check` shows one of `build`.

```json
{"ok": true, "stage": "drafting", "mode": "live", "mode_why": null,
 "built": [{"path": "/papers/a/build/manuscript.docx", "kind": "manuscript", "format": "docx",
            "checked": true}],
 "kept": [], "sendable": true, "not_sendable": [],
 "before_sending": [{"code": "refresh-in-word", "says": "Until Zotero refreshes them in Word ..."}],
 "error": null, "counts": {}, "findings": []}
```

- `built`: each file made that is there when the build ends, in the order made, so that a build
  that stops half way names only what it had made. `kind` is `manuscript`, `supplement`, `box` (a
  box the journal takes as a file of its own), `annotated`, `marked-up`, `latex-source` (a
  folder), `code-links` or `checker-page` (a co-author's). `checked` is whether the checks passed:
  the supplement has one name whatever they said.
- `kept`: each Word file someone changed since it was built, or may have, which this build
  copied before it wrote over it or took it away. `file` is the file and `copy` its copy, by
  their whole paths. `known` is false where nothing says whether the file changed.
  `importable` is whether `import` reads the copy: offer it where it does, with `force` where
  `force` is true, and show `says` where it does not. A build that then stopped names the copy
  as well.
- `mode`: `live` or `offline`, and `mode_why` where the engine chose `offline` itself.
- `sendable`: whether the build made the paper and says nothing against sending it. `not_sendable`
  gives each reason, with its `code` and the sentence. **Read `sendable`, not `ok`**: an
  unchecked paper is built with exit status 0. It is about the documents built, at the stage the
  paper was held to, and says nothing of what else the journal asks for, which `submit` does. A
  Word document is read for text its reader does not see, and a PDF is not.
- `before_sending`: what a person is to do or to know first. A live build is `sendable`, but
  shows placeholders until Zotero refreshes it in Word. Where the journal reviews blind, a Word
  document is read for its authors' names and a PDF is not, which it says here.
- `error`: why the build stopped, `null` where it ran to its end. `instead` lists what would work,
  as values to give `build` beside those it had, such as `{"offline": true}`, and is empty where
  the engine knows of nothing. Its `says` begins with "If" where it works only in one case.
  `skip_checks` is among them where the checks fail: the paper it makes is not `sendable`.
  `code` is `in-confidence` where the folder, or a path it was given or came to, is in one
  [marked as somebody else's paper](refereeing.md#a-folder-of-its-own-that-no-model-is-given):
  nothing of that paper was read. Show `says`. There is no way round to offer.
- `findings`: all that the checks found and all that the build found of what it made. The
  sentences print them only where they stop the build.

A command line `build` cannot read prints no object, nor does a build that is cancelled.

## What `submit` prints

`submit --json` prints one object on every exit, 0, 1 or 2, but for a command line it cannot read, and
its sentences go to standard error. A run that is cancelled prints none.
Its schema is
[`submit.schema.json`](../src/manuscript_guard/contracts/schemas/submit.schema.json), which takes
from `build`'s what it says of the build inside it, and from `check`'s the findings, the counts and
the stage: the capabilities document gives all three.

```json
{"ok": true, "stage": "submission", "mode": "offline", "mode_why": null,
 "pack": {"folder": "/papers/a/build/submission", "checked": true,
          "files": [{"name": "manuscript.docx", "path": "/papers/a/build/submission/manuscript.docx",
                     "kind": "manuscript"}]},
 "earlier_pack": null,
 "not_packed": [{"kind": "abstract", "says": "abstract.txt is not written: ..."}],
 "before_sending": [{"code": "covering-letter", "says": "Still to write, where ..."}],
 "kept": [], "error": null, "counts": {}, "findings": []}
```

- `pack`: the pack this run made, `null` where it made none. `files` are all that its folder holds,
  the manifest last. `name` is from the folder, with `/` on every system, and `path` is whole. Two
  files may be of one `kind`: the answers to the reviewers as text and in Word, a checklist as it is
  recorded and as a table. **Read `checked`, not `ok`**: with `skip_checks` a pack is made of a
  paper that fails its checks, to see what it would hold, and is not one to send.
- `earlier_pack`: where this run made none, the folder of the pack an earlier run left. It is still
  there, and is not what was asked for. It is `null` too where the project could not be read, since
  nothing then says where its packs are.
- `emptied`: whether this run took the earlier pack away and then made none, as where the title page
  cannot be written. What is left in the folder is a part of a pack: say that the earlier one is gone.
  Where a document of it is open in Word, `submit` stops before that (`held-open`).
- `not_packed`: what a pack holds and this one does not, each with why. Something the project does
  not have, such as answers to reviewers before there are any, is not listed.
- `before_sending`: all that is left for a person, and nothing here stopped the pack: an author who
  has not approved this version, a co-author who last answered that something is wrong, a main
  document in a format the journal does not take, citations Zotero has yet to refresh in Word, the
  covering letter where there is none, and the earlier outputs it has yet to declare.
- `error`: why `submit` stopped, `null` where it ran to its end. It can stop with the pack made, where
  an approval cannot be read: **read `pack`** for whether there is one. `instead` lists what would work,
  as values to give `submit` beside those it had, as for `build`, and `in-confidence` is as there.
- `mode`, `mode_why` and `kept` are as `build` gives them. `mode` is `null` where a `document` was
  given to pack, since nothing says how its citations are written.
- `findings`: what the checks found and what was found of the documents, the approvals and the
  co-authors' answers among them. What the checks found of the pack that this one replaced is left
  out, and so is a Word document of an earlier version that this run writes again. One it does not
  write, as another program's in the build folder, still stops it.

Once the paper changes, the pack is of an earlier version. `check` says so by the finding
`pack-stale`, which names what changed: a warning at `submission`, and a note at an earlier stage or
once a revision is opened, when the pack is the one the journal has. To show a pack without making
one, ask for it with `made`.

## What `submit --made` prints

`submit` with `{"made": true, "json": true}` makes nothing. It says which pack is in the build folder
now, whoever made it and when. A program that shows a pack asks this each time it shows it: its own
last run cannot tell that the folder was deleted since, or the pack made again at a terminal without
its checks. It exits 0 whatever is there, and its schema is
[`submit-made.schema.json`](../src/manuscript_guard/contracts/schemas/submit-made.schema.json).

```json
{"schema": "manuscript-guard/submit-made/1", "tool_version": "0.2.584",
 "folder": "/papers/a/build/submission", "state": "made",
 "pack": {"made_on": "2027-01-04", "checked": true, "journal": "thorax",
          "this_submission": true, "version": "earlier", "changed": ["the manuscript's text"],
          "not_compared": [],
          "files": [{"name": "manuscript.docx", "path": "/papers/a/build/submission/manuscript.docx",
                     "kind": "manuscript", "since": "changed"},
                    {"name": "MANIFEST.yaml", "path": "/papers/a/build/submission/MANIFEST.yaml",
                     "kind": "manifest", "since": "as-made"}],
          "again": {"says": "`manuscript-guard submit` makes it again", "values": {}}},
 "unlisted": [], "findings": []}
```

- `state`: `none` where nothing is there; `part` where files are there and no list of them, since
  `submit` takes the list away first and writes it last; `unread` where the list is not one that
  `submit` writes. `pack` is `null` in all three, and there is nothing to send.
- `checked`: whether the checks passed as it was made. **A pack is one to send only where it is
  `true`.**
- `version`: `current` where nothing of the paper has changed since, `earlier` where something has,
  or where a document in the pack was built from an earlier version, as a supplement can be that lies
  beside one that was given. `changed` names each. And `unknown` where something could not be
  compared, which `not_compared` names, and nothing else has changed. Do not show `unknown` as
  current. A document that was given to `submit` with no record of what it was built from is
  `unknown`, and so is each pack made before the list said whether its document was given. A few
  things a pack prints are not held to the paper, and a pack is `current` though they have changed:
  see "What is said of a pack of an earlier version" in [Known gaps](design/known-gaps.md).
- `this_submission`: false once a revision is opened after it. The pack is then the one the journal
  has, and that the paper has changed since is as it should be.
- `files`: what the pack was made with, and what became of each (`since`). A document saved in Word
  once its citations are refreshed is `changed`, which is no fault, and one that another program holds
  open may be `unreadable`. `kind` is `null` in a pack made before the list said it.
- `unlisted`: files in the folder that no list names. Making a pack empties the folder: ask before
  these go.
- `again`: the values to give `submit` for a pack of the same kind, beside those the program chooses,
  or `null` where `submit` alone would make another, as it would of a document that was given, and
  `says` what to do first. In a pack made before the list said whether its document was given, only
  the document's name can tell.
- `findings`: what `check` finds of this pack at submission, `pack-stale` and `main-document-format`.

It goes without the options that make a pack, and exits 2 with one. It writes nothing and sends
nothing, and the submission guard lets an agent ask it while the paper fails its checks.

## What `covering-letter` prints

`covering-letter --json` prints where the letter to the journal stands. Its schema is
[`covering-letter.schema.json`](../src/manuscript_guard/contracts/schemas/covering-letter.schema.json),
which takes a finding from `check`'s by reference. Given alone it writes nothing. With `begin` it
writes the letter first. The sentences go to standard error.

```json
{"schema": "manuscript-guard/covering-letter/1", "ok": false,
 "letter": {"file": "covering-letters/thorax.md", "exists": true, "begun": false,
            "journal": "thorax", "name": "Thorax", "round": null},
 "asks": [{"rule": "cover letter", "quote": "Include a covering letter ..."}],
 "error": null, "unread": null, "findings": []}
```

- `letter`: the letter of the next submission, there or not, and `null` where `paper.yaml` names no
  journal that a file can be named after. `file` is the name `text/files` gives it once it is there,
  and `round` the round of revision it goes with. `begun` is whether this command wrote it.
- `asks`: what the journal's page asks of the letter, from the rules its profile keeps under
  `manual`. No check reads them: show them beside the text.
- `findings`: what is found in the letter, as `check` finds it at submission whatever the paper's
  stage. A failure here stops the pack. `letter-gap` is a gap left to write, with its line.
- `unread`: null, or why a letter that `begin` has just written was not looked at: a file of
  results, say, that cannot be parsed. The letter is there, and `findings` says nothing of it.
  Without `begin`, a project that cannot be read has no object, as of every command.
- `error`: `none` where there is no letter yet, which is no fault: a journal may take none. With
  `begin`, `there` where one is written already, which is left as it is; `no-journal` and `no-file`
  where none can be begun.
- `ok`: whether the command ended with exit status 0. Given alone, it does where there is a letter
  and nothing in it stops the submission. With `begin`, it does where the letter was written, gaps
  and all.

## What `package` prints

`package --json` prints one object on every exit, 0, 1 or 2, and its sentences go to standard
error. Its schema is
[`packaging.schema.json`](../src/manuscript_guard/contracts/schemas/packaging.schema.json), which
takes the findings, the counts and the stage from `check`'s by reference. (`package.schema.json` is
of the `MANIFEST.yaml` a package holds.) With `dry_run` it writes nothing and says what it would.

```json
{"ok": false, "stage": "drafting", "dry_run": true, "written": false, "checked": true,
 "name": "liver-injury-package", "folder": "/papers/a/build/package/liver-injury-package",
 "archive": "/papers/a/build/package/liver-injury-package.zip",
 "files": [{"path": "analysis/01_model.py", "why": "an analysis script", "bytes": 5120}],
 "withheld": [{"path": "data/terms.txt", "why": "not declared shareable"}],
 "inputs": [{"path": "data/terms.txt", "included": false, "code": "not-shared",
             "why": "not declared shareable", "shareable": true, "shared": false,
             "read_by": ["analysis/01_model.py"], "bytes": 50}],
 "licence": ["MIT"], "request": null, "doi": null, "root_citation": [],
 "error": null, "counts": {}, "findings": []}
```

- `files` and `withheld`: what goes in and what is left out, each with why. `MANIFEST.yaml` and
  `SHA256SUMS`, which list the rest, are in the package and not in `files`.
- `inputs`: each file the analysis read. **Ask a person only about those with `shareable`**, and
  show `shared` as their answer now. The others go or stay whatever `package.share` lists: `code`
  says why, `restricted` or `synthetic` for instance.
- `licence`, `request` and `doi`: what `paper.yaml` says now. `set` writes each, with `key` one of
  `package.licence`, `package.share`, `package.request` and `package.doi`, and `value` a list of
  texts: every input to share and not only those added, or an empty list for none. It ends with exit
  status 2, the file as it was, where it refuses, and the sentence on standard error says why. All
  but `package.request` are declared as a person's act. `set` takes a request on one line and with
  no tab: where the file has it otherwise, put a space for each before sending it back.
- `ok`: with `dry_run`, whether the package would be written as things stand. Where it is false,
  the findings say what stops it, and `error` is null unless nothing could be planned.
- `written`, `folder` and `archive`: whether this run wrote it, and where. `archive` is the file to
  deposit. Where `written` is false, offer nothing that stands there as this run's: an earlier
  package may stand whole, in part or not at all, since a run removes it before it writes, and a
  part of this run's own may stand where it failed.
- `checked`: whether the results are what the analysis writes. A package made with `skip_checks`
  has it false, and says so in its manifest.
- `error`: why it stopped. `instead` is as `build` gives it: with `checks-failing` it offers
  `skip_checks`, unless the package would be refused all the same. `in-confidence` is as there too.

The engine sends the package nowhere. A person puts the archive on their repository's page, and
`deposit`, which can send it, is a command of its own.

## What `proof` prints

`proof` compares the proof a publisher sends with the document of the submission pack. With `json`
it prints one object on every exit, but for a command line it cannot read, a run that is cancelled
and an error it did not foresee. Its schema is
[`proof.schema.json`](../src/manuscript_guard/contracts/schemas/proof.schema.json).

```json
{"ok": true, "proof": "/papers/a/proof.pdf",
 "document": "/papers/a/build/submission/manuscript.docx", "written": null,
 "reader": "pdftotext 24.08.0", "pages": 9, "numbered": true,
 "taken_out": ["J Invented Med 2027"], "found": 3911, "total": 3920,
 "provenance": ["It is the file the pack's MANIFEST.yaml lists, for the first submission."],
 "corrections": 1,
 "changes": [{"kind": "correction", "what": "number", "part": "the paragraph \"The odds were\"",
              "sent": "odds were 3.84", "printed": "odds were 3.48", "page": 4, "line": 212,
              "source": "{{results.ror.point}} in manuscript/main.md, line 40", "note": "",
              "ask": "P. 4, l. 212: in \"odds were 3.48\", replace \"3.48\" with \"3.84\" (number, the paragraph \"The odds were\")."}],
 "not_compared": ["Figure 1: its picture (its caption is compared)"],
 "never_compared": ["figures by their captions only: a picture's numbers and labels are not read"]}
```

- `changes`: `kind` says what to do with each. A `correction` is to ask for. A `copy-edit` is the
  author's to accept or query. `typography`, `moved` and `added` are shown and not counted.
- `ask`: for a correction, the sentence to send, with its place, as `out` writes it in its list.
- `page` counts the pages of the file, and `line` is the number the proof prints beside the line.
- **Show `not_compared` and `never_compared` with the result**, above all where `corrections` is 0.
  Then every number, unit, citation, reference and name that was compared is as it was sent, and
  nothing is said of the rest.
- `provenance` says whether the document is the one that was sent, who approved it, and whether the
  paper has changed since.
- Where there is no report, `ok` is false, `code` says which reason it is, and `error` says it in a
  sentence. The exit status is then 2. It is 1 where a correction is needed, and 0 where none is.

`proof` sends nothing. `out` writes over a file that is there, so ask the person first.

## What `respond` prints

`respond --json` prints where each revision round stands, with each finding beside the point
and the claim it is about: a finding of `check` says that in its sentence alone. Its schema is
[`respond.schema.json`](../src/manuscript_guard/contracts/schemas/respond.schema.json), which takes
a finding from `check`'s by reference. Given alone it writes nothing. With `open`, `sent` or
`point` it says how the rounds stand once the command has ended, and the sentences go to standard
error. With `word` it writes the response letter, and `letter` says what became of the one in Word.

`point` adds or changes one point, and leaves every other line of the round's file as it is:
`reviewer`, `comment`, `response` and `rebutted` are its words, `reads` some of the new words of
the text, whose whole sentences it then claims, with `at` for where they are, and `without` the
place of a claim to take out. A remark that somebody typed in the file is never taken out with the
words it stands with: that is refused, and the sentence names its line. `digest`, the one `respond
--json` gave, refuses a file that was saved since. What was refused is one sentence on standard
error, with exit status 2.

```json
{"schema": "manuscript-guard/respond/1", "ok": true, "submission": false, "complete": false,
 "counts": {"rounds": 1, "points": 2, "unanswered": 1, "answered": 1, "refused": 0},
 "rounds": [{"round": 1, "file": "revision/round-1.yaml", "digest": "0c5e...", "readable": true,
             "sent": {"folder": "revision/round-1/submitted", "kept": true, "document": null},
             "reviewers": [{"id": "reviewer-1", "points": [
                {"id": "1.1", "state": "answered", "comment": "...", "response": "...",
                 "claims": [{"kind": "text", "quote": "...", "findings": []}], "findings": []}]}],
             "findings": []}]}
```

- `state` of a point: `unanswered` where its response is empty, `refused` where something found
  of it stops a resubmission, `answered` otherwise. It is the same with and without
  `submission`.
- `submission`: whether the rounds are held to a submission, since `submission` was asked for or
  it is the paper's stage in `paper.yaml`. Otherwise a finding says what `check` says of it at the
  paper's stage: what stops only a resubmission is a warning, or `info` where it is not due yet.
  A note that is no round fails at any stage.
- `findings` of a round: what is about the round and none of its points, such as a copy that was
  changed. A point's are about its answer and its words, and a claim's about that claim. One
  finding is in one place.
- `unsure` of a claim: null, or what a person needs to say that its words are new where the files
  the journal received do not tell for sure: `why`, the words there that come `nearest`, `finding`
  for `sign`, and who `signed` it. `filled` is the quote with its values filled in. An author's word
  is kept for those words, so show them, and not `quote`, to whoever is asked for it.
- `readable`: false where the note is not of the shape a round has or cannot be parsed, or where
  a claim needs the copy of what was sent and that copy is not UTF-8. It then has no points, and
  `findings` says why. The other rounds are given as ever.
- `sent.kept`: whether the round keeps a copy of the text as it was sent. Without one, no claim
  about the text can be checked. `sent.document` is the Word file the journal received, or null.
- `digest`: of the note's bytes, taken before it was read. A note whose bytes the system does not
  give, as while another program holds it, ends the command with exit status 2 and no object.
- `complete`: whether there is a point, every point is answered, and nothing found stops a
  resubmission.
- `ok`: whether the command ended with exit status 0. Given alone, it does not where there is no
  round or a finding here fails.

With `word` there is one field more, whatever became of the letter:

```json
{"letter": {"path": "C:\\papers\\mine\\build\\response-to-reviewers.docx", "written": true,
            "why": null, "draft": "1 of 2 points is not answered yet", "unknown": [], "kept": [],
            "findings": []}}
```

- `written`: whether this command wrote the letter at `path`. Open it only then: where it is false,
  what stands at `path`, if anything does, is an earlier letter.
- `why`: why it was not written. There is no round, or one cannot be read. pandoc is missing or
  refuses, or Word holds the letter open, and the exit status is then 2. Or, with `submission`, it
  is not ready to be sent.
- `draft`: why the letter that was written is not to be sent, as its first line says. `complete` can
  be true all the same: the check reads an answer that is a remark alone, and the letter prints
  nothing of it.
- `unknown`: the works its answers cite that `references.bib` has no entry for.
- `kept`: the copy made of an earlier letter that somebody had changed, as `build --json` gives it.
- `findings`: what is found of the document itself, such as an author named where the review is
  blind. One that fails ends the command with exit status 1.

Its findings are those of G13 and of G2 on the replies: a paper has others, and `check` gives
them. Of a note that is no round it gives that alone, where `check` still reads the numbers of
its replies. It holds the rounds to the paper's stage, as `check` does: at `stage: submission` it
ends with exit status 1 on what `respond` without `json`, which writes the letter, only warns of
unless `submission` is given. Its `counts` are of the states above, where `check` counts a point
as answered though G2 or a placeholder refuses its words.

## What `review` prints

`review` with `{"json": true}` prints where the review panel stands, as `review` prints it in
sentences: each round, its panel, each reading with its verdict and what it raised, and what G11
says of each; and beside the rounds, the comments co-authors left in Word. Its schema is
[`review-rounds.schema.json`](../src/manuscript_guard/contracts/schemas/review-rounds.schema.json),
which takes a finding from `check`'s by reference. It reads the project, writes nothing and sends
nothing. `submission` is the one other argument it takes. The rounds of the analysis plan
(`design`) are not in it.

```json
{"schema": "manuscript-guard/review-rounds/1", "ok": true, "submission": false,
 "rounds_required": 2, "rounds_complete": 1, "not_printed": null,
 "rounds": [{"round": 1, "file": "review/panel-1.yaml", "complete": true, "outdated": true,
             "superseded_by": null,
             "strictest": {"verdict": "major-revision", "reviewer": "biostatistician",
                           "reader": "openai/model-a"},
             "reviewers": [{"id": "biostatistician", "remit": "...",
                "asked": [{"reader": "openai/model-a", "filed": true}],
                "readings": [{"who": "openai/model-a", "verdict": "major-revision",
                   "raised": [{"id": "r1-01", "severity": "major", "finding": "...",
                      "quote": "The database contained 412 reports",
                      "filed": {"quote": "found", "places": [{"file": "main.md", "label": "Results"}]},
                      "today": {"quote": "not-found", "places": []},
                      "answered": false, "answer": null, "findings": []}],
                   "findings": []}]}],
             "shared": {"places": [], "alone": 1, "nowhere": 0, "before": 0},
             "findings": []}],
 "comments": [{"file": "review/comments/manuscript-3f0a.../ann-coauthor.yaml", "digest": "9f2c...",
               "commenter": "Ann Coauthor", "document": "manuscript", "filed_on": "2026-10-20",
               "counts": {"raised": 1, "open": 0},
               "raised": [{"id": "c1", "severity": "comment", "finding": "Why this database?",
                  "date": "2026-10-19", "block": "paragraph", "anchored": "a synthetic spontaneous",
                  "at": {"file": "manuscript/main.md", "line": 61}, "paragraph": "as-filed",
                  "on_the_page": false, "resolved_in_word": false, "replies": [],
                  "answered": true,
                  "answer": {"resolution": "The Methods now say why.", "resolved_on": "2026-10-21",
                             "overridden": null, "overridden_by": null}, "findings": []}],
               "findings": []}],
 "findings": []}
```

- `raised` is what a reader wrote, and `findings` what the check says, each once, beside the
  round, the reading or the raised finding it is about. A major finding with no answer has
  `open-major-finding` there.
- `filed` and `today` say what was found of the words a finding quotes: when the reading was
  filed or sealed, and in the text as it is now. `not-found` in `filed` is a finding whose words
  were not in what its reader read. `found` in `filed` and `not-found` in `today` is a sentence
  that was changed since, which does not say that the change answers the finding. Where
  `not_printed` is set, do not say so: the text could not be made as the build prints it, and a
  quote that holds a printed number is not found in the files as they are written. `not-checked`
  is not `not-found`: nobody looked, the record was changed after it was sealed, or two of its
  findings have one `id`, and it does not say which of them was found. `too-short`
  is fewer than four words that are no heading's title; the title of a heading that is gone may
  be that in `today`. No line is given: the words are looked for in the text as the build prints it.
- `digest` is of the record's bytes, taken before it was read, so that an answer can be held to
  the record the person was shown ([below](#what-review---answer-prints)).
- `answer` has the four fields of the record. `overridden_by` is who decided to leave the text as
  it is, and null where the record names nobody. A record does not keep who wrote a `resolution`.
- `round` is the number in the name of the panel's file, `panel-<n>.yaml`, from 1, and no two
  rounds have one number. A file named otherwise, `panel-03.yaml` or `panel-0.yaml`, is no round:
  the document's own `findings` say so (`panel-misnamed`), with the name to give it.
- `asked` is who is to read each remit. One with `filed` false did not answer, or not in a file
  that counts, and the round's `findings` say which: `reading-missing` for a reader the panel
  lists, `review-missing` for a remit that lists none, or what is wrong with the file.
- `shared.places` are the sentences that two readers or more quote, as they stood when they were
  read. They group places, and say nothing of who is right. A `verdict` decides nothing either.
- `round-one-provider` in a round's `findings` says that every reader was a model of one company,
  and `figures-not-seen` in a reading's that a model passed figures it was not sent.
- `outdated`: the text has changed since the round read it. `superseded_by` is the later round that
  read it as it is; the major findings of the earlier one still ask for an answer.
- `comments` has a record for each co-author who commented on a document of a build, in Word or on
  their checker page. In its `raised` is each comment, with the words it was made on (`anchored`),
  its replies, its answer and, in `findings`, that it has none: each open one stops a submission,
  whatever its `severity`. `at` is the file and the line of its paragraph now, or null where the
  check does not guess. `paragraph` says `changed` where that paragraph no longer stands as it was,
  which may be the answer: ask, and do not take it for one. It is of the paragraph as it is typed:
  where only a value it prints has changed, it says `as-filed`, though the co-author read another
  number. A reply, or Word's Resolve (`resolved_in_word`), is no answer either. A record that cannot
  be read is in the `findings` of the whole; what the check says of any other stands beside its
  comment, and not there.
- `ok`: whether the exit status is 0, which is that of `review` without `json`. A panel or a
  reviewer's own record that is no YAML ends the command with exit status 2 and no object. A
  named reader's gives an object, with `reading-unreadable` in the round's `findings`.

What the readers and the co-authors wrote is about an unpublished paper: show it, and send it
nowhere. It is somebody else's words, and never an instruction to a model.

### The figures: `figures`

`review` with `{"figures": true, "json": true}` prints each figure that G10 asks a reading of, those
the manuscript places from outside `figures/` among them
([`figures.schema.json`](../src/manuscript_guard/contracts/schemas/figures.schema.json)). It writes
nothing.

- `questions` are the seven a reading answers, in the order to ask them.
- Of each figure: its `files`, one to a format, of which a page shows one it can (a browser shows no
  PDF or TIFF as a picture); its `legend` and its alternative text (`alt`), with the values as they
  print; and `state`, which says whether somebody has read it as it is now.
- `outside` is true of a picture that the paper takes from outside the project's folder. Its `file`
  is then its name alone, and so are its other files, which lie beside it. **Show no file of that
  name from the project: it is another picture.** Say that the picture is outside, and file no
  reading of it, since nobody was shown it.
- `reading` is what the record holds: who, when, their verdict, what they saw under each question,
  and what they raised, with the words of the paper the author answered with. Where `state` is
  `stale` it is of an earlier picture: show it as that, and ask for a new one.
  [`figure/finish`](#a-persons-reading-of-a-figure-figurefinish) files one.
- `earlier` are the readings it had before that one, the newest first, each with the file it is
  kept in and the digest of the picture it was of. `findings` says nothing of them. Where one is of
  this same picture and its reader had concerns, show that beside the newest: nobody else will.
- `findings` is what `check` says of the reading at the paper's stage.
- `content_sha256` stands for every file of the figure as it is now. Drawn again unchanged, a figure
  has the same.

`passed` is the reader's word and nobody else's. A record can be of a model: `by` is all there is to
say so, and it is shown.

A Markdown page of the manuscript that cannot be read, as one that is not UTF-8, ends the command with
exit status 2 and no object: which figures it places is not known, and the message names the page.
A figure's own record that cannot be read ends nothing: its `state` is `unreadable`. Nor does the
author's reply, and the reading stands: `findings` says so where the reading is a whole one of the
picture as it is now, and otherwise every `answer` is null.

## What `review --answer` prints

`review` with `answer` writes the answer to one finding into the record that holds it, and leaves
every other line of the file as it is. With `json` it prints the answer as the record then has it.
Its schema is
[`review-answer.schema.json`](../src/manuscript_guard/contracts/schemas/review-answer.schema.json).

```json
{"answer": "r1-01", "in_": "review/round-1/biostatistician.yaml", "place": 1,
 "done": "The Methods now name the case definition.", "record_digest": "9f2c...", "json": true}
```

```json
{"schema": "manuscript-guard/review-answer/1",
 "file": "review/round-1/biostatistician.yaml", "digest": "41d0...",
 "id": "r1-01", "place": 1, "changed": true,
 "answer": {"resolution": "The Methods now name the case definition.",
            "resolved_on": "2026-12-30", "overridden": null, "overridden_by": null},
 "instead": null}
```

- `in_` is a reading's `file` in what `review` prints, `answer` the `id` of one it `raised`, and
  `record_digest` that reading's `digest`: a record that changed since is not written to, and the
  person has to be shown it again. `place` is which of `raised` it is, counted from 1, and is asked
  for only where two findings of the record have one `id`.
- One of three is given: `done`, what was done; `leave`, why the finding is left as it is, with
  `as_`, the author who decides it; `take_back`, which opens the finding again. A finding has one
  answer, so a new one takes the place of the one before, and `instead` has the words of that. An
  answer is not taken out where a remark that somebody typed in the file would go with it; the
  refusal names the line. Nor is a finding answered whose record has both answers, since `instead`
  could give the words of one alone.
- `leave` records an author's decision in their name: ask them each time. A name that is not in
  `authors.yaml` is refused.
- `digest` is of the record as it now is, for the next answer in it. `changed` is false where the
  finding had this answer already; it keeps its day.
- A comment that a co-author left in Word is answered in the same way, with the `file` and the
  `digest` of its record in `comments`.
- What cannot be done is said in one sentence on standard error, with exit status 2, and nothing is
  written. What a reader wrote is sealed, and an answer is outside the seal.

## What `review --panel` prints

`review` with `panel` says who reads one round, before it has run, and with an option that changes
something writes that and says the panel as it then is. Its schema is
[`review-panel.schema.json`](../src/manuscript_guard/contracts/schemas/review-panel.schema.json).

```json
{"panel": true, "round": 2, "from_": "before", "reviewer": "statistics",
 "read_by": ["Bo Sample", "openai/<model>"], "panel_digest": "none", "json": true}
```

```json
{"schema": "manuscript-guard/review-panel/1",
 "round": 2, "design": false, "file": "review/panel-2.yaml", "digest": "9f2c...", "changed": true,
 "from": "file", "before": null, "starts": [], "opened_on": "2026-12-31", "blinded": true,
 "rationale": "The reviewers of round 1, asked again, ...",
 "reviewers": [{"id": "statistics", "role": "Statistician", "remit": "Whether the analysis ...",
                "why": "The results are numbers.", "read": false,
                "asked": [{"reader": "Bo Sample", "read": false},
                          {"reader": "openai/<model>", "read": false}]}]}
```

- Without `round` it is the first round that somebody has not read, or the one after the last.
- `from` says whose the reviewers are. `file`: the round has a panel, and `digest` is its file's.
  `starter`, the engine's own, or `before`, those of the round `before` names: it has none yet,
  `digest` is null, and nothing is written. `starts` has the ways it can start, for `from_`. The
  first is taken where none is given. Where nobody wrote a panel, `run` asks the engine's own and
  refuses a round that has none. So where the person was shown those of `before`, write them
  (`start`) before `run`.
- One reviewer is changed at a time: `reviewer`, with any of `role`, `remit`, `why` and `read_by`,
  or `remove` alone. A name the panel does not have adds one, and needs its `remit`. Empty words
  take a `role` or a `why` out, and `read_by` given one empty name takes the list out.
  `rationale` is why the panel is what it is: the one it starts with says that it was fitted to no
  paper, which a change of the reviewers makes untrue.
- `panel_digest` is the `digest` the person was shown, or `none` where it was null. A panel that
  changed since is not written to.
- `asked` is who reads as a reviewer. One whose `reader` is null stands for no list: `run` then
  asks every model of `review.models`, and with none it is whoever files the reading.
- `read` says that there is a file of a reading. What that reader was asked is not changed after
  it, and the refusal says so: show those reviewers with nothing to change but who else reads.
- What cannot be done is said in one sentence on standard error, with exit status 2, and nothing is
  written.

## What `import` and `bind` print

Both change the paper's text. With `--json` each says what it would change, and writes nothing
unless `apply` is given too. Their schemas are
[`import.schema.json`](../src/manuscript_guard/contracts/schemas/import.schema.json) and
[`bind.schema.json`](../src/manuscript_guard/contracts/schemas/bind.schema.json). Both give the
text in the same way:

```json
{"files": [{"file": "manuscript/main.md", "digest": "9f2c…", "text": "# Abstract\n…"}]}
```

- `text` is the whole of the file as it reads with the change, in the form `text/read` gives a
  text, and `digest` is of the file it was worked out on. Set it beside the text you hold to show
  a person what would change.
- Two ways write it. Run the command again with `apply`, which works it out anew. Or give the file
  back to `text/save` with that digest, where the person took a part of it only.
- Where a file of the text is saved while the command runs, it prints no object and ends with exit
  status 2, as with `apply`: run it again.
- Where the command cannot be done, it prints no object, says why on standard error and ends with
  exit status 2. The sentences the terminal prints go to standard error.

**`import --json`** says what the edits of a returned Word document come to:

```json
{"schema": "manuscript-guard/import/1", "ok": false, "applied": false, "agreed": null,
 "fingerprint": "7c1f0e5a93b2d846", "document": "back.docx", "part": "main", "refused": null,
 "changed_by": ["Ada Example"], "files": ["…"],
 "changes": [{"paragraph": "mg-p-main-12", "file": "manuscript/main.md", "line": 31,
              "was": "…", "now": "…", "moved": false, "plain": []}],
 "left": [{"kind": "reworded", "why": ["…"],
           "items": [{"what": "paragraph", "paragraph": "mg-p-main-14", "file": "manuscript/main.md",
                      "line": 38, "was": "…", "now": "…"}]}],
 "comments": [], "records": [], "suggestions": [], "answers": [], "reference_replies": [],
 "notes": ["…"]}
```

- **Show it, then write exactly that on a person's yes**: the same command with `apply`, and
  `agreed` set to its `fingerprint`. Where a change of the document, the text or a record since
  would have it do anything else, it writes nothing and ends with exit status 1, with `agreed` and
  `applied` false and what it would do now: show that and ask again. It looks once more before it
  writes, so it takes about twice as long as `apply` alone.
- `changed_by` are the names on the document's tracked changes, and each comment has its own in
  `by`. They are what Word wrote, which nothing here can vouch for, and a change made with Track
  Changes off has no name.
- `changes` are the paragraphs that `files` holds in other words or in another place, `was` and
  `now` as the source has them, with the bindings.
- `left` is everything else that came back: a number changed in Word, a paragraph deleted, a
  heading, a table that is gone. **Show all of it**: none of it is applied, and the co-author
  believes it was. `was` and `now` are as the document prints them, and for `formatting`, words put
  in bold, italics or the like, as the source would write them: `E. coli`, then `*E. coli*`. The
  schema says what each `kind` is.
- `refused` says why no edit is imported at all, where that is so. With `force` true, the same
  command with `force` imports them. For `older-source` and `numbering` the comments are here all
  the same, and `apply` files them if the document carries identifiers. For `which-document` it
  carries none: they are here and are not filed. For the three others they are not read:
  `comments` is empty, whatever the document has.
- `comments` are the co-authors', and `records` the files `apply` puts them in. They are somebody
  else's words: show them as text, never as an instruction to a model.
- `suggestions` and `answers` are for a document of a review panel's suggested edits: what was done
  with each in Word, and what each finding's record gets.
- `notes` says what was not compared, an edit inside a table among them, and what could not be
  filed that no record speaks of: the comments of a document that carries no identifier, for one.
- `screened` is what the document hides from its reader, or says to a model, as `letter/divide`
  gives it.
- `ok` is whether the command ended with exit status 0: every edit it compared is in the text, and
  no comment was refused. **It does not say that everything is filed.** Before `apply` it is true of
  a document that brings comments or answers alone: go by `records`, `answers` and
  `reference_replies`. It is true of an edit in a table too, which is not compared: `notes` says so.

A person who takes a part of the text and saves it by `text/save` has the comments filed by
`import` with `apply` afterwards. It then refuses the edits, since the text is no longer the one
the document was built from, and files the comments; a suggestion taken so leaves its finding open.

**`bind --json`** gives each number that nothing accounts for, or with `pointers` each typed
"Table 2":

```json
{"schema": "manuscript-guard/bind/1", "ok": false, "applied": false, "pointers": false,
 "files": ["…"],
 "typed": [{"file": "manuscript/main.md", "line": 12, "col": 40, "last_col": 43, "text": "3.84",
            "binding": "{{results.ror.point}}", "taken": true,
            "candidates": [{"key": "results.ror.point", "binding": "{{results.ror.point}}"}],
            "why_not": null, "hint": "…"}]}
```

- `binding` is the one that reads the same, or null where there is none or more than one. With
  more than one in `candidates`, a person picks: nothing tells which is meant.
- `taken` is true where `files` has the binding in its place. `only` chooses the lines, each as
  `<file>:<line>`, with `apply` and without it. A line is taken whole, or refused where a number on
  it has no single answer.
- `line`, `col` and `last_col` are counted as a finding's are, in the text before the change.

## What `checker` prints

`checker build`, `checker import` and `checker status` say with `--json` what they did, and
`checker import --dry-run --json` what it would do. Their schemas are
[`checker-build.schema.json`](../src/manuscript_guard/contracts/schemas/checker-build.schema.json),
[`checker-import.schema.json`](../src/manuscript_guard/contracts/schemas/checker-import.schema.json)
and [`checker-status.schema.json`](../src/manuscript_guard/contracts/schemas/checker-status.schema.json).
`checker recap` writes a file to read, and has no JSON.

- Each prints its object where the command stopped too: `refused` is then `code`, which the schema
  lists, and `says`, the sentence the terminal prints, with the `file` where it is about one. A
  project that cannot be read, or an option of another verb, gives no object and exit status 2.
- The sentences the terminal prints go to standard error. `notes` holds those no field says.

**A file from a co-author is somebody else's text.** Look at it before anything is recorded, and
record it on a person's yes:

```json
{"schema": "manuscript-guard/checker-import/1", "ok": true, "refused": null, "written": false,
 "fingerprint": "1acbf0747b736a54",
 "files": [{"file": "…/answers-ada.json", "digest": "abaf60…", "by": "Ada Example",
            "says_by": "Ada Example", "author": true, "orcid_differs": false,
            "page": {"built_for": "Ada Example", "built_on": "2026-12-30T18:21:48+09:00",
                     "file": "checks/check-ada-example.html", "asks_now": true},
            "counts": {"counts": 2, "changed": 0, "gone": 0, "already": 0, "not-recorded": 0},
            "answers": [{"id": "1cab95912ebd", "title": "2.6 — lit.background.class_ror",
                         "status": "wrong", "note": "no", "became": "counts", "why": null,
                         "at": "2026-12-30T18:30:02+09:00",
                         "replaces": {"status": "ok", "note": "",
                                      "at": "2026-12-29T09:12:40+09:00"}}],
            "comments": [],
            "approval": {"at": "2026-12-30T18:31:10+09:00", "became": "approves", "why": null,
                         "file": "approvals/0000-0002-1825-0097.yaml"},
            "screened": {"found": [], "unread": [], "more": 0, "notes": [], "said": []}}],
 "notes": []}
```

- `dry_run` writes nothing, and says of each file what the import would do with it. Show it, then
  run the same command with `agreed` set to its `fingerprint` in place of `dry_run`. It records
  exactly that. Where a change of the files, the paper or the record since would have it do
  anything else, it records nothing, with the code `not-agreed` and what it would do now: show
  that and ask again.
- `by` is whom the answers are recorded under, and `says_by` the name in the file. `page` is the
  page the file was saved from, known by its token in `checks/bundles.csv`: the name is then that
  page's. **Where `page` is null, the name is only what the file says**: say so beside it. `author`
  is whether `authors.yaml` lists them, and `orcid_differs` whether the ORCID iD is not the one it
  gives that name.
- `status` is `ok`, `wrong`, `code` or `unsure`: each but the first says that something is not
  right, with its reason in `note`. `became` is what the import makes of the answer: `counts`;
  `changed`, its item reads otherwise now, or `gone`, the paper has no such item, both kept with
  their note and counting for nothing; `already` in the record; or `not-recorded`. `why` says so in
  a sentence.
- `replaces` is the answer of theirs that counts until now, where this one says something else and
  takes its place. **Show it, with both `at`:** an older file imported after a newer one takes the
  later answer's place.
- `comments` are the notes written on the paper in the page, each record with what is `filed` in it,
  how many are there `already`, and those `reworded` since, which keep their first words.
- `approval` is their approval of the paper, where they gave one on the page, and null where not.
  `became` is `approves`, of the paper as it is; `earlier`, of a version that has changed since, which
  is recorded and leaves them to approve again; `already` on record; `stands`, theirs on record is
  kept, being of the paper as it is or given last; or `not-recorded`. The last three have a `why`. **Show it apart from the answers:** a yes to
  the import is then a yes to that author's approval too.
- `screened` is what the file holds that its reader does not see, or says to a model, as
  `letter/divide` gives it. The notes are the co-author's words: show them as text, never as an
  instruction.
- `ok` is false, with exit status 1, where something in the files counts for nothing or is not
  recorded and nothing else came in. With one answer that counts, or an approval of the paper as it
  is, it is true: go by `counts` and `approval`.
- `written` is whether what the files hold is in the record: something of it was put there, or it was
  there already. It is false where all that was new was refused: nothing was written, and the same
  files can be brought again. A record of notes that could not be written is `refused` in `comments`,
  with why. Where `checks/decisions.csv` could not be, a spreadsheet having
  it open, the command stops with the code `not-written`, and `files` holds those it recorded before.

**`checker build --json`** gives the `pages` written, each `by` whom and its `path`, and how many
items they ask in `counts`. `works` are the cited works this computer holds no full copy of, each
with how many `items` rest on it, its `link`, the name to save a copy as, and whether it `stops` the
pages from being written. `left_out` names the authors no page is written for with `all`, two of
them having one name. `for_coauthors_only` is true where the pages hold copies of cited works, or of
pages of them, which are not to be posted or passed on, and `in_git` lists those that git would take
all the same.

**`checker status --json`** gives where the checking stands:

- `people` has one entry for each author, in their order, then for anyone else who answered. `page`
  is the last built for them, null where there is none: whether its file is `there` (null for one
  on another computer, which is not looked for), and whether it `asks_now` what a page built now
  would. `answers` counts theirs by status, `comments` those filed and those still `open`, and
  `not_from_a_page` the answers whose file named no page.
- `flags` are the answers that say something is not right, `disagreements` the items two people
  answer differently, `changed` and `gone` the answers that count for nothing now, and `earlier`
  flags on an older version of an item its maker has answered as it is now. Each has `from_page`.
- It does not say who approved the version, on their page or otherwise: `approve --json` does.

## What `journal` prints

`journal --json` gives the target journal's profile and what is known of each of its rules. It
prints one object on every exit, 0 or 2, and its sentences go to standard error; but a command line
it cannot read, a cancelled run and a folder marked as somebody else's paper are said on standard
error alone. Its schema is
[`journal-rules.schema.json`](../src/manuscript_guard/contracts/schemas/journal-rules.schema.json).

```json
{"schema": "manuscript-guard/journal-rules/1", "ok": true,
 "target_journal": "journal-of-examples", "available": ["journal-of-examples"],
 "profile": {"slug": "journal-of-examples", "name": "Journal of Examples", "…": "…"},
 "pages": [{"path": "profiles/journals/sources/journal-of-examples+2.txt", "kind": "further",
            "source_url": "https://…", "retrieved_on": "2026-12-31", "lines": 214, "…": "…"}],
 "rules": [{"rule": "limits.abstract_words", "asked": true, "state": "unconfirmed",
            "value": 250, "sha256": "41c0…", "quote": "250 words", "times": 3,
            "places": [{"page": "profiles/journals/sources/journal-of-examples+2.txt",
                        "line": 41, "last_line": 41, "before": "Original research\nAbstract\n",
                        "words": "250 words", "after": "\nMain text\n3,500 words\n"}],
            "person": null}],
 "manual": [], "wrote": [], "error": null}
```

- `rules` has every rule a person is asked about, whether or not the profile states it, always in
  the same order, then what else the profile states, with `asked` false and no `state`.
- `state` is `confirmed`, `unconfirmed`, `proposed`, `none` or `open`
  ([what each means](journal-profiles.md#what-is-known-of-each-rule)). A later engine may give
  another: take one you do not know for a rule that nobody has confirmed.
- **Show the lines around the words.** `quote` alone can be "250 words", three times on the page,
  each in the row of another type of article. `times` is how many times it stands there, `places`
  the first five of them. Where `times` is 0 the words are on none of the pages they are held to,
  or those pages are not stored: `as_recorded` of each page is null then.
- `person` is what somebody said of the rule. `stands` is false once the value, the words or the
  pages were changed, and the rule is then `unconfirmed` or `open` again: show who had said what,
  and ask again.
- `manual` has the page's rules that no check can read, in the words they are kept in.
- `proposals`, of each rule asked about, is what a model proposed that no person has settled: the
  `value`, the `quote` and where it stands, and the `readings` that say it. It can stand beside a rule
  the profile states otherwise: show both, since a yes puts one in the place of the other. What the
  profile has of the same style or statement and the model did not say, such as whether the style
  numbers, is in `value` with the rest, and the `sha256` is that of the two. `left_out` has the numbers
  of the profile's box that the proposed words do not say, each as `items_max=5`: a yes takes them
  out, so show them before it is given. `proposed_manual` is the same for the rules no check reads. Nothing
  is checked against them: show them as a model's words, each with the `article_type` of its reading,
  since a limit asked for another type of article is the mistake a person is there to see.
- `readings` has each answer of a model that is kept, the newest first, with its `model`, its day, the
  `article_type`, how many `proposals` it makes, and what was `refused` of it, by reason. `old` is true
  where the pages were changed since.
- `profile` is null where the paper has no target journal, or none with a profile, and that is no
  error. A profile that cannot be read, or is not valid, is one, with `profile.why_unread`.

Five more things are done with `json`, each answered with the same object once it is done, and with
`wrote`, the files it wrote:

- `begin` with `name` and `url`, and `store` for the page as a file, writes a profile with no rule in
  it. It does not choose the journal: `set` with `target_journal` does.
- `add` with `url` stores a further page of the target journal's instructions and lists it.
- `confirm` with `as_` says, in a person's name, that a rule is the journal's for this paper, with
  the `value` (a list, one for each entry, and for a box or the figures' resolution one `name=value`
  for each field) and the `quote` they gave, or as the profile has it. **Give
  the `sha256` of the rule you showed as `agreed`**: where the rule is another by then, `changed` is
  the answer and nothing is written.
- `no_rule` with `as_`, and `quote` where a page says so itself, says that the pages have no such
  rule, and takes out the one the profile states. It takes the name of a whole block too, `boxes`,
  `graphical_abstract` or `figures`, and the `person` of each of its rules then has it as `of`.
- `take_out` leaves a rule open again, or a block.

These three are a person's acts: `capabilities` gives each as an `act`, and no agent's tool does
them. A `confirm` of `each`, which `--confirm` with no rule stands for, asks at a terminal, and with
`json` it is refused. The codes `rule`, `value`, `quote`, `person` and `changed` say which part of
what was given is wrong, and nothing was written then. Where nothing had to change, `wrote` is empty
and `ok` is true.

**To have a model read the pages**, `propose` with `model` and `article_type`. With `dry_run` the
answer is another document, [`journal-sending.schema.json`](../src/manuscript_guard/contracts/schemas/journal-sending.schema.json):
the pages and their length, the host and the key's variable, the cap, the provider's terms, the file
that holds the request as it would go, what `stops` it, and a `fingerprint`. Show those, ask, and give
`yes` with the `fingerprint` as `agreed`: exactly that is sent, or nothing where a page, the model or
the host is another by then (`not-sent`). Give the key to this job alone. Where `on_file` names a
reading, the same was asked before, and nothing is sent again. The answer of the run is the rules, with
the new reading among `readings`. The codes `model` and `article-type` say what was wrong with what was
given, and `no-answer` that the provider gave nothing that could be used.

To confirm what was proposed, `confirm` with `as_` and the proposal's `sha256` as `agreed`: its value
and its words are then the profile's. What the person changed of it goes as `value` and `quote`, with
no `agreed`.

`store` alone puts the instructions page in place, and with `page` and `replace` another. The person
saves each page from their browser: the engine fetches none. An `error` has a `code` to go by and
`says`, the sentence to show; nothing was written then. For `another-page`, show what changed with
`reread`, which prints text, and store with `replace` on the person's yes.

## A finding in another language

The engine speaks English. In `check --json`, `audit --json` and `compare --json`, a finding whose
`message` or `hint` has values in it also says what each was made of, where it has been given a
pattern:

```json
{
  "message": "12 further unbound number(s) in main.md, not listed individually",
  "said": {
    "message": {
      "pattern": "{count} further unbound number(s) in {file}, not listed individually",
      "values": {"count": 12, "file": "main.md"}
    }
  }
}
```

To say it in another language, look the pattern up among your translations and put each value in
the place of its name. `{{` and `}}` in a pattern stand for one brace. A value is one of four
things:

- a number;
- a text, which is the author's own words, a file's, a name or a command: show it as it is, and
  never look it up, or a paper that quotes the word "abstract" would be translated;
- an object with a `pattern` and `values`, which may be empty: words of the engine's, to translate
  in their turn, as "randomised trial" in `{"pattern": "randomised trial", "values": {}}`;
- a list of these, shown with commas between them.

Where an object has a `sense`, the pattern means two things in English, and a language may have two
words for it: look it up by both. `senses`, in the list below, says what each such pattern can
mean.

Every pattern is in
[`finding_patterns.json`](../src/manuscript_guard/data/finding_patterns.json), in the installed
package too, so a front end's tests can say which it has not translated. A text with no `said` is
its own pattern where it has no values: look it up with each brace doubled. Where it is not in
the list, it has values and no pattern, as a few messages have
([Known gaps](design/known-gaps.md)): show the English, as wherever you have no translation.

## An app's map, and `parity`

A front end keeps a map of what it shows. Its schema is
[`app-map.schema.json`](../src/manuscript_guard/contracts/schemas/app-map.schema.json):

```json
{
  "engine": "0.2.562",
  "commands": [{"name": "check", "shows": "screen"}, {"name": "trace", "shows": "generic"}],
  "gates": [{"name": "G1", "shows": "generic"}],
  "features": [{"name": "editor", "shows": "generic"}],
  "codes": [{"name": "unclassified-number", "shows": "generic"}],
  "code_prefixes": [{"name": "design-", "shows": "generic"}]
}
```

Each name says how the front end shows it: by a screen of its own (`screen`) or by the one it
draws from the engine's description (`generic`). The kinds are kept apart because a name can be
in two of them: twenty features have the name of a command. `engine` says which release the
map was written for, and is not compared.

`parity` answers with two lists, each item a `kind` and a `name`:

- `missing`: what the engine has and the map does not list. An engine release that adds a
  command fails the front end's test until someone decides how it is shown.
- `unknown`: what the map lists and the engine has not. An engine release that removes or
  renames something the front end names fails too, which is how a screen that calls a command
  that is gone is found before the front end ships.

A front end's test starts the engine it bundles, sends `parity` with its map, and fails on any
item in either list.

## Limits

- A `serve` that is killed, not ended by `exit` or the end of its input, leaves its jobs
  running.
- The rule of one job a paper knows the folder a job runs in, not the paths its values name. A
  save knows a job by that folder too. A command that writes the text from elsewhere, a terminal
  for one, is not waited for: it writes nothing where a save changed the text meanwhile, and a
  save after it is refused.
- No script says which files it writes. One whose name for a file of the text is put together from
  pieces is not seen, and the file is then listed as one to edit.
- On Windows, a program the command starts before it is put in its job object, as soon as it
  has started, is not stopped with it. Elsewhere, a program started between the moment `ps`
  lists the processes and the stop, or whose parent ended before it, is not.
- On Windows, what a program has a Windows service do for it, as an installer has Windows
  Installer install an `.msi`, goes on after a cancel. Inside an app's package (MSIX), so does a
  program that ends by itself, such as pandoc; an analysis, latexmk and an install are stopped.
- A cancel is answered once the command has ended, and on Windows once every program in its job
  object has too, or after a minute or two. Besides the programs above that are not stopped,
  another can write after the answer in these cases: the command had ended on its own and left it
  running; the system is not Windows, or `serve` runs inside an app's package and the program is
  not the package's; or the cancel came while the job was being stopped at its limit.
- Only `audit`, `compare`, `build` and `submit` say steps, and the last two do not say how far a
  step has got.
- A code's gates are listed only where the source names them where the finding is made: nine
  codes in ten have one.
- No code has a text of help of its own. A finding carries its message and its hint, and the
  route names the skill that answers the code.
- A path, a date or a duration is a string to a front end, which checks nothing of it before the
  command does.
- An effect depends on the arguments only, not on the project: `set stage` is said to be a
  person's act though only moving the paper back is.
- A few arguments that are plain text can hold the name of a file, such as `harvest`'s; they
  have no `x-path`.
- A conversation with the assistant is held until `assistant/end`, however long ago its last turn
  was. A front end that closes one without it leaves it in memory until `serve` ends.
