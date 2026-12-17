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

As you type in a Markdown file, the server also reads its unsaved text with G2's pass over that
file, 300 ms after the last change: a number typed that no result holds, a binding misspelt or
malformed, a table written by hand. Those findings replace the ones the last run gave for that
file. The run's other findings stay, moved by the lines added or removed above them, until the
next save.

Each finding is one diagnostic. A failure is an Error, a warning a Warning, a note Information,
and a question to the author Information starting "Question:". Its code is the finding's code. Its
message is the finding's message, with the hint on the next line. Every file a finding names gets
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

The server reads one setting, `checkWhileTyping`, on by default. Send it in the client's
`initializationOptions`, or in the `manuscriptGuard` section of `workspace/didChangeConfiguration`
(`{"manuscriptGuard": {"checkWhileTyping": false}}`). Off, the findings wait for the save.

The command `manuscript-guard.check` (`workspace/executeCommand`) runs the check of the project of
the document it is given, or of every project open.

## Limits

- A finding has no end column, so the underline covers the word at its column, not all the
  finding is about.
- A LaTeX file is read on save only.
- As you type, only G2's pass over the file runs. Other findings for that file move with their
  lines and wait for the save.
- The reading as you type reads the results as they were when the last run ended or a watched file
  last changed.
- An input changed outside the editor, and outside `paper.yaml` and the results folder, is read at
  the next run.
- After the daily update, the reading as you type keeps the old version until the editor starts
  the server again, while each run uses the new one.
- On the first line of a file saved with a byte-order mark, `check` reads the mark as a character,
  so its reading of that line may differ from the reading as you type.
- There is no quick fix and no hover.
- The spare process of each open project holds about 90 MB of memory while it waits.

[Known gaps](design/known-gaps.md) holds each of these.
