# Findings in the editor

`manuscript-guard lsp` is a language server: an editor starts it and is shown `check`'s findings
where they are, underlined in the text and listed with the editor's other problems. It speaks the
Language Server Protocol over its standard input and output, so an editor that starts a language
server from its settings can start it: Neovim, Helix, Emacs and others. VS Code and Positron start
it through the toolkit's extension (below). Zed starts one only from an extension, and the toolkit
has none for it.

## Install

The server needs the `editor` extra, which adds pygls. Install it into the copy of
manuscript-guard you already use:

```bash
pip install "manuscript-guard[editor]"      # or, with uv:
uv tool install "manuscript-guard[editor]"
```

Started without the extra, `manuscript-guard lsp` exits 2 and prints the command that adds it to
that copy, whether it was installed with pip, uv, pipx, as an editable checkout or run from a
source tree. [Installing and upgrading](install.md) has the rest.

## VS Code and Positron

The extension in `editors/vscode` starts the server and shows its findings. It is not yet on the
VS Code Marketplace or Open VSX. Build it from a checkout of this repository, with Node 22:

```bash
cd editors/vscode
npm ci && npm run compile && npm run package    # writes manuscript-guard.vsix
```

then install that file with the command "Extensions: Install from VSIX...". Positron takes the
same file.

It looks for the program in this order:

1. the setting `manuscriptGuard.command`, the program and its arguments before `lsp`. Only your
   user settings can hold it, not a workspace's `.vscode/settings.json`;
2. the Python environment chosen in the Python extension, or in Positron, run as `python -m
   manuscript_guard`, where manuscript-guard is installed there;
3. `manuscript-guard` on `PATH`;
4. where an Install below puts it, since that folder is often not on `PATH`: uv's tools folder
   (`uv tool dir --bin`), and `python -m manuscript_guard` with the Python on `PATH` (`py` on
   Windows, `python3` elsewhere).

The environment of step 2 may be one the workspace holds, such as its `.venv`, or one its
settings name (the Python extension's `python.defaultInterpreterPath`), and the extension then
runs manuscript-guard from it.

Where no copy is found, or the copy lacks the extra, a notification says so and offers an
Install button. The click runs the install command in a terminal you can see, and the server
starts once that command succeeds. The command is the one `lsp` printed for that copy. Where
there is no copy, it is the first of these that can run: pip in the environment of step 2, `uv
tool install`, then pip with the Python on `PATH`. A copy too old to have `lsp` is upgraded the
same way where the extension knows how it was installed; a `manuscript-guard` on `PATH` gets no
button, and `manuscript-guard doctor` names the command that updates it. A copy that is there
but cannot start the server is named, with the last line it wrote, and gets no button either.
Nothing is installed without the click.

The extension runs in a trusted workspace only, and not in a virtual one: the check runs git and
other programs in the project's folder, a repository's git configuration can name a program for
git to run, and the Python environment it runs may be the workspace's own. Its settings are `manuscriptGuard.command`, `manuscriptGuard.checkWhileTyping`
and `manuscriptGuard.trace.server`, which writes the messages to the output panel. Its commands
are "manuscript-guard: Check now", which checks the project of the file in front, and
"manuscript-guard: Restart server", which looks for the program again.

## Start it from another editor

The command is `manuscript-guard lsp`, and it accepts `--stdio`. Give it Markdown and LaTeX files.

Neovim (0.11 and later):

```lua
vim.lsp.config("manuscript_guard", {
  cmd = { "manuscript-guard", "lsp" },
  filetypes = { "markdown", "tex" },
  root_markers = { "paper.yaml" },
})
vim.lsp.enable("manuscript_guard")
```

Helix, in `languages.toml`:

```toml
[language-server.manuscript-guard]
command = "manuscript-guard"
args = ["lsp"]

[[language]]
name = "markdown"
language-servers = ["manuscript-guard"]
```

A language added this way replaces Helix's own list for Markdown, so name any other server it
should keep there too.

Emacs, with Eglot:

```elisp
(with-eval-after-load 'eglot
  (add-to-list 'eglot-server-programs
               '((markdown-mode latex-mode) . ("manuscript-guard" "lsp"))))
```

## What it shows, and when

The whole `check` runs when the server first sees a document of a project, after each save of a
file in it, and when `paper.yaml` or a file in the results folder changes on disk. So an analysis
run in a terminal, or `manuscript-guard set`, is seen without a save in the editor. Each run is a
new `check --json` process with the project's root as its folder. The editor shows it as work in
progress, ending with what `check` prints last: how many findings fail and how many warn, at
which stage. A project has one run at a time. A save during a run queues one more, and a run is
stopped after ten minutes.

Starting Python and importing the tool is about half of each run, so the server keeps a spare
process for each open project. It imports the tool and waits, and the next run goes in it. It
runs that one check and a new spare takes its place, so each run is still a process of its own
that keeps nothing from the last. A run that comes while the spare is still importing starts
its own process instead, and so does the first run after the daily update.

As you type, the server also reads the file's unsaved text with G2's pass over that file, 300 ms
after the last change: a number typed that no result holds, a binding misspelt or malformed, a
table written by hand. Those findings replace the ones the last run gave for that file. The
run's other findings stay, moved by the lines added or removed above them, until the next save.

A LaTeX file is read in its document, since its headings and its commands may be in another file:
what you type takes the place of the file's text, and the other files are read as they are saved.
Where the reader stops, at an environment you have not closed yet for one, nothing after that
place is read but the bindings, and the other findings there go. An error at that place says so
(`tex-unbalanced`, `tex-refused`), as `check` says it, until you close it.

Type `{{` in a Markdown file and the editor offers the results the text can use: each value by its
name with what it prints now, the tables and figures with their numbers, and the steps the Methods
point at. What you type next is searched for in the names and in what they print, so `{{3.84` finds
the odds ratio. Type `@` and it offers the works of `literature/references.bib`, searched by key,
author, year and title. A choice writes the whole binding or the whole key. In a LaTeX file the same
lists open in the braces of `\mg{}` and of a citation command. Where your editor does not open a
list by itself, use its key for completion.

Each finding is one diagnostic. A failure is an Error, a warning a Warning, a note Information,
and a question to the author Information starting "Question:". Its code is the finding's code. Its
message is the finding's message, with the hint on the next line. The underline runs from the first
of the words it is about to the last. Every file a finding names gets
its diagnostics, open or not, so the editor's list of problems holds the whole check. A finding of
no file, or of a folder, goes on the first line of `paper.yaml`.

The findings are held to the paper's stage as `check` holds them ([Stages](stages.md)). At
`analysis`, a number typed unbound is a note, and from `drafting` an error.

A file belongs to the project of the nearest `paper.yaml` above it. A workspace may hold several
projects, and each has its own runs. A file in no project gets nothing, and the server's log says
so once for each folder.

A run that ends in no report, for instance because `paper.yaml` does not parse, leaves the
diagnostics as they were. The editor shows the first line `check` wrote, and the server's log
holds the rest. While `paper.yaml` does not parse, or names a stage the tool does not know, the
reading as you type stops for that project.

## Settings

The server reads two settings, both on by default. Send them in the client's
`initializationOptions`, or in the `manuscriptGuard` section of `workspace/didChangeConfiguration`
(`{"manuscriptGuard": {"checkWhileTyping": false}}`).

- `checkWhileTyping`: off, the findings wait for the save.
- `wholeCheck`: off, the server starts no `check` and no spare process, for a front end that runs
  the check itself (below). With both off, the server shows no finding.

The command `manuscript-guard.check` (`workspace/executeCommand`) runs the check of the project of
the document it is given, or of every project open.

## For a front end of its own

What follows is for a program that starts the server and does more with it than an editor does, as
the desktop app does.

**One check for a save.** With `wholeCheck` off, the server gives, for each file of the text open,
what G2's pass says of its text as it is, from the moment it is opened, and of a LaTeX file what
stops its reader. `version` in `textDocument/publishDiagnostics` says which version of the text that
is. It gives nothing of a file that is not open. The command `manuscript-guard.check` runs nothing
and says so in the log. The rest comes from the front end's own `check --json`, which holds
what the reading gave of the same text too. A finding of the check is one of the reading's where the
code, the place and the message are the same: show the reading's, which follows what is typed. The
setting can change while the server runs: turned off, what the last check said is taken away, and
turned on, a check starts.

**Whether the text was read.** An empty list says that nothing was found, and as much of a text that
was not read. So, with `wholeCheck` off, the server sends `$/manuscript-guard/reading` right before
each list of an open file:

```json
{"textDocument": {"uri": "file:///…/main.md", "version": 7}, "read": false, "reason": "project",
 "why": "…/paper.yaml: cannot parse: …"}
```

- `read` says whether the list that follows is what was found in that version of the text. Where it is
  false, the list is empty, and no finding of the text is known.
- `reason` is for your program, and null where the text was read: `project` (`paper.yaml` does not
  parse, or the project does not read), `file` (it is not one of the files the paper's text is read
  from: a `.tex` beside a Markdown paper, or one that only a journal's class inputs), `off`
  (`checkWhileTyping` is off) or `failed` (the reading itself failed, and the log says so). `why`
  says it in words. A version of the toolkit up to 0.2.580 reads no LaTeX as it is typed, and says
  `latex` of it.
- `read` is true of a LaTeX file whose reader stops part of the way. Two codes tell of it, each on
  its finding's line; the list is not in the order of the text.
  - `tex-unbalanced` is always a stop. After it only the bindings are read, each found by its shape:
    a number or a table there is not known.
  - `tex-refused` may be a stop too. Or it is a block the reader skips, such as a conditional or
    `\makeatletter` to `\makeatother`, or an `\input` it cannot follow, and the rest of the file is
    read. Nothing in the list tells your program which: the message says it to the author, in its
    last line.
- A program that does not know the notification can ignore it, as the protocol has it for each whose
  name begins with `$/`. A version of the toolkit before it sends none.

What the reading takes besides the text, it reads again at each save of a file of the project, and
when `paper.yaml`, `authors.yaml`, a results file, or a file of the literature folder (`ledger.yaml`,
`attested.yaml`, `references.bib`) changes on disk. The server asks for these with
`client/registerCapability`, where your program says it takes that: send it
`workspace/didChangeWatchedFiles` when the program, or a command it started, writes one of them.

**What a diagnostic carries.** `data` holds the finding's `key`, its `gate` and its `route`, what
answers it, each as `check --json` gives it ([audit](audit.md) has the route). `check --json` gives
the place as `line`, `col` and `last_col`, from 1 and in characters, null where a finding names its
line alone. A byte-order mark at the start of the file is not counted, as no editor shows it.
The diagnostic's range is the same place, counted as the protocol counts.

**What the text can use.** The request `manuscript-guard/usable`, with
`{"textDocument": {"uri": "file:///…/main.md"}}`, answers with everything the lists above hold:

```json
{"results": [{"name": "results.ror.ci_low", "kind": "value", "written": "{{results.ror.ci_low}}",
              "shown": "2.89", "file": "results/01_disproportionality.json",
              "script": "analysis/01_disproportionality.py",
              "title": null, "unit": null, "role": null,
              "bounds": {"of": "results.ror.point", "end": "low", "level": "95%"}, "work": null}],
 "works": [{"name": "evans2001", "kind": "work", "written": "[@evans2001]",
            "shown": "Evans et al., 2001", "file": "literature/references.bib",
            "title": "Use of proportional reporting ratios"}],
 "why": null}
```

- `written` is what to put in the text, as that document's format writes it, and `shown` what the
  reader sees there now. A work is shown by its authors and year, whatever the journal's style
  prints for a citation.
- `kind` is `value`, `table`, `figure`, `pointer` (`{{ref.table.key}}`, "Table 2"), `number`
  (`{{num.table.key}}`, "2"), `step` (`{{method.key}}`, which prints nothing) or `statement`. A
  table or a figure is placed whole, and its `shown` is its number, or null where the text does not
  place it yet. A figure whose file name no binding can write, `forest-plot.png` for one, is not
  listed: give the file a name of small letters, digits and `_` that starts with a letter.
- `file` is the file that gave it and `script` the one that wrote that file, where one did. `role`
  is what the analysis said a value is (`parameter`, `software`, `dictionary`, `dataset`), `bounds`
  the value it is an end of, and `work` the citation key of a value taken from the literature.
- It is read when it is asked for, from the files as they are saved. `why` says why both lists are
  empty where the project does not read.

## Limits

- The underline stays on one line: words that go on to the next are underlined to the end of the
  first. A finding whose place in its line is not known underlines the line's text, or the word at
  its first column.
- A table or a figure placed since the last save has no number in the lists yet.
- The works offered are those of `references.bib`. One that is only in Zotero is offered once
  `manuscript-guard sync-bib` or `lookup` has written it there.
- As you type, only G2's pass over the file runs, and the LaTeX reader. Other findings for that
  file move with their lines and wait for the save.
- While you type in one LaTeX file, the others are read as they are saved: a heading renamed in
  `main.tex` counts in a file it inputs once `main.tex` is saved.
- The reading as you type reads the results as they were when the last run ended or a watched file
  last changed.
- An input changed outside the editor, and outside `paper.yaml` and the results folder, is read at
  the next run. With `wholeCheck` off, one the server asked for is read at once, and any other at the
  next save.
- After the daily update, the reading as you type keeps the old version until the editor starts
  the server again, while each run uses the new one.
- On the first line of a file saved with a byte-order mark, `check` reads the mark as a character,
  so its reading of that line may differ from the reading as you type, and the column it prints in
  the terminal is one higher than the one `check --json` and the editor give.
- There is no quick fix and no hover.
- A list opens wherever `{{` or `@` is typed, in a comment too.
- The spare process of each open project holds about 90 MB of memory while it waits.

[Known gaps](design/known-gaps.md) holds each of these.
