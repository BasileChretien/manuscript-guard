# The editor shows `check`'s findings, on save and as the author types

An author who writes in VS Code or Positron without an agent sees what `check` found only
when they run it in a terminal and read its list. `manuscript-guard lsp` is a language server
that shows the same findings in the editor: underlined where they are, and listed in the
Problems panel. A small VS Code extension starts it, and Positron runs that extension as it
is. Other editors with a language client (Neovim, Helix, Zed) start the server themselves.
The model is Vale's language server, vale-ls (MIT), and the server is written with pygls
(Apache-2.0). Basile made the eight choices below on 2026-12-16, each the one recommended to
him.

**The command.** `manuscript-guard lsp` speaks the Language Server Protocol over its standard
input and output. It accepts `--stdio`, which vscode-languageclient adds, and has no other
transport. pygls is in a new optional extra, `[editor]`, and the runtime dependencies stay
PyYAML and jsonschema. The command imports pygls inside its function, and
`tests/test_lazy_imports.py` adds pygls and lsprotocol to `NOT_AT_START`. Where pygls is
missing, the command exits 2 and says which command installs it for the way this copy was
installed: with `uv tool`, `uv pip`, pipx or pip, as an editable install, or run from a source
tree. `doctor` already works that out (`versions.own()`).
The command is in the Checking & Audit group. Like any other command, it starts the daily
update (`doctor.daily`). After an update, each check run uses the new version, since each run is
a new process. The server itself, and with it the reading while typing, keeps the version it
started with until the editor starts it again, as an open agent session does.

**Two readings.** The server reads at two moments (Basile, 2026-12-16).

The whole `check` runs when the server first sees a document of a project, and after each save
of a file in that project. It also runs when a watched file changes on disk: `paper.yaml`, or a
file in the results folder that `paths:` names. An analysis run in a terminal writes its results
without a save in the editor, and `manuscript-guard set` writes `paper.yaml` the same way. When
`paper.yaml` changes and parses, the server sets the watch again from its `paths:`; otherwise the
watch stays as it was. The run is
`<python> -m manuscript_guard check --json <root>`, a child process with the project's root as
its folder, where `<python>` is the server's own interpreter (Basile, 2026-12-16). It reads the
JSON the GitHub Action's report reads (`ci_report`). A gate that crashes or runs long cannot
take the server down, and the server keeps answering while the author types.

The child process also keeps the editor's results from going stale. A server that ran the
gates in its own process for hours would keep some answers from its first run: Zotero's
library and whether Zotero answered (`zotero.client`, cached per process) and which pdftotext
it chose (`pdf_program`). The cost is the imports on each run. For #1104, on 2026-12-16, on a
loaded machine, they took about 3 s of CPU, out of about 20 s for a whole `check` of the
example. That was a measurement, five rounds alternating with the old code. A check run this
way takes kept digests and kept PDF text, as `check` does (`cached=True`). A save that changed
only the manuscript therefore reads no large input and no stored PDF again. The run also writes
`last-check.json`, which the hooks read, as `check` does.

**A warm spare.** C2's profile of `check` (#1137) found about half of each run in starting
Python and importing the tool. So the server keeps a spare for each open project (Basile,
2026-12-17): a child, `<python> -m manuscript_guard.editor.spare <root>`. It imports every
module of the package and every name a module puts off (`_lazy.load_all`), says `ready` on its
standard error, and waits for one line on its standard input. Told `check`, it enters the
project's folder and runs `check --json` with the command line `python -m manuscript_guard`
would give it, and with the null device as its standard input. A spare runs one check, so each
run is still a process of its own that keeps nothing from the last: only its imports were done
before it was needed. Nothing a check keeps is read at import. Zotero's library, whether Zotero
answered and the pdftotext chosen are read at their first use, after the word.

The first run of a project starts its own process, and the project's first spare beside it. A
run in the spare starts the next spare once it has ended, so that the two do not share the
processor. A run that finds the spare still importing starts its own process and keeps the spare
for the next run, so no run waits for a spare's imports. A spare that ended before its run is
said in the server's log, and replaced; one that ended unseen as it waited, and wrote nothing
after the word, hands its run to a new process. Every installer writes the package's
`__init__.py` again, or removes it: where it changed since a spare started, the spare runs
nothing and the run starts its own process, so the first run after the daily update uses the
new version. A spare waits in the folder the package is installed in, not the project's, so
that on Windows the project's folder can be moved while the editor is open. When the editor
shuts the server down, the server stops its spares and reads their pipes to the end. A server
that ends otherwise closes their standard input, and a spare ends on that too.

Measured on 2026-12-17 on a copy of the example, in five pairs alternating on a loaded
machine: a run in a new process took 15.8 s (median) from the ask to its report, and a run
in a warm spare 6.7 s from the word, with the same findings in each pair. A waiting spare
held 92 to 94 MB.

A project has one run at a time. A save during a run queues one more, and several saves queue
one, so nothing is killed (Basile, 2026-12-16). A run that has not finished after ten minutes
is stopped and the author is told, since no program the tool starts may run without a limit.
The editor shows each run as LSP work-done progress. It ends with what `check` prints last:
how many findings fail and how many warn, at which stage.

As the author types, in Markdown, the server reads the unsaved text of that one file. It starts
300 ms after the last change, which is vale-ls's default, and publishes nothing for a version
of the document already replaced (vale-ls's `schedule_lint`, read on 2026-12-16). The reading is
G2's pass over one file. The after-edit hook's reading is not used, because the two disagree:
the hook classifies each number by itself (`Classifier.classify`), while G2 classifies it under
the headings above it (`classify_under`). G2 takes `p < 0.05` under Methods as the threshold
the author chose, and the same characters in Results as a finding. The hook's reading would
show a mark that the next save then takes away.

The server PR splits G2's pass over one file out of `check_numbers`, so that it takes the text
and the path it is given. `check` calls it on each file as now, and the server calls it on the
unsaved text. The pass also adds to what `check_numbers` gathers across files:
- the keys each file binds (`referenced`), which `_prose_as_value` and `_coverage` read;
- each binding with its sentence (`sentenced`), which `quoted_whole`, `labelled` and
  `data_dates` read;
- the counts in `totals`, which give the counts `check` reports and decide `manuscript-empty`,
  and which make `project-exemption` together with `by_project`.

The split returns these to `check_numbers` with the file's findings. The split must change
nothing `check` reports, which the `check` reading of `tests/test_differential.py` and the
corruption harness hold. The server loads the namespace and the reference list this pass reads
when it starts, when a check run ends, and when a watched file changes (`paper.yaml` or a
results file).

The reading's findings go through the stage policy as `check`'s do (`policy.apply_stage`), at
the stage `check` resolves from `paper.yaml`. Without it, a number typed in a project at
`design` or `analysis` would be an Error while typing and Information after the save, since
`unclassified-number` binds from `drafting`. The server reads the stage at the same moments as
the namespace. Because `paper.yaml` is watched, a stage written with `manuscript-guard set
stage` counts at once, before the check run it starts has ended.

While `paper.yaml` does not read, or names a stage the tool does not know, the reading while
typing stops for that project, as if `checkWhileTyping` were off, and the check run says what is
wrong.

A setting, `checkWhileTyping`, on by default, turns this reading off.

**A LaTeX file is read in its document (E5 of the desktop app's design for 0.2, 2026-12-28).** It
was read on save only at first. It cannot be read by itself: `p < 0.05` in a file input under
`\section{Methods}` is under Methods, and a command one file defines is used in another. So the
document is read whole again at each pause, by the reader `check` uses (`read_document`), with
the text typed in the place of the file's and every other file as it is saved. Of 59 papers from
arXiv, on a loaded computer, the reading took 0.8 seconds in the middle and 4.8 for the longest,
of 188,000 characters. Most of that is G2's pass, which the same text in Markdown takes too: 2.2
seconds against 2.9, for one with 2,400 numbers. What is read is then what `check` would say of the file if it were saved now, and
`tests/test_lsp_latex.py` holds the two equal for each kind of file.

The reader stops where an environment, a group or maths is left open, and that is how most
LaTeX looks while it is typed. G2 then says nothing of what follows, and an empty list there
reads as a text with nothing to find. So the reading says what stops the reader too, in the
words and at the place `check` says it (`BUILD`). **Rejected: G2's pass alone**, as in Markdown,
under which the findings below an open environment go with nothing to say why. **Rejected:
keeping what the last whole reading said of the lines below**, which would show, as what was
found in this text, findings of another.

**Where a finding is shown.** Each finding of `check --json` becomes one diagnostic:

- Its severity: a failure is an Error, a warning a Warning, and a note Information. A question
  to the author (`"question": true`) is Information, and its message starts "Question:".
- `source` is `manuscript-guard` and `code` is the finding's code. The message is the finding's
  message, then its hint on a line of its own, as the CI annotation puts it. `data` holds the
  finding's key, its gate and its route, what answers it, as `check --json` gives them.
- `--json` counts lines and columns from 1, and a column in characters. LSP counts from 0, and a
  column in UTF-16 units unless the client offers UTF-32 (position encodings, LSP 3.17). VS Code
  offers only UTF-16. The server converts each column using the text of its line, so a character
  outside the Basic Multilingual Plane counts as two units. `check` reads a file as plain UTF-8
  (`read_text`), so a byte-order mark at its start is the first character of its first line,
  while VS Code leaves it out of the document. So `columns.py` leaves it out of the columns of
  such a line, and a finding at the mark itself is at the first character. The server did that for
  itself until another front end showed "190 " for "4190" (2026-12-28). **Rejected: a word in the
  report that the file has a mark**, which each reader of `--json` would have to know and act on.
  No key moves: none is made of a column.
- The underline runs from the first of the words a finding is about to the last, as
  `check --json` gives them (`col` and `last_col`, `columns.py`). A gate says where its words
  stand (`span`), and the columns are made of that in one place, for both. A finding whose
  words are not placed is not guessed at. With a first column alone, the underline runs to the
  end of the word there: it stops at white space, and a trailing comma, semicolon, colon, full
  stop or closing bracket is left out. With none, it covers the line's text. A finding with
  no line goes on the first line of its file. A finding with no path, or
  whose path is a folder, goes on the first line of `paper.yaml`, with the folder named at the
  start of the message (`journal-profile-missing` has no path, for instance). A relative path is
  read from the project's root.
- Every file a finding names gets its diagnostics, whether it is open or not, so the Problems
  panel lists the whole check. A file that had diagnostics after the last run and has none now
  gets an empty list.
- VS Code shows a diagnostic's message as plain text, so a sentence a finding quotes cannot
  become a link. `Finding` withholds a key or a token as soon as it is made.

An open document may have been edited since it was saved. Its diagnostics are then the check's
for that file, without the findings G2's pass over one file gave on the text the check read,
together with that pass's findings on the unsaved text. The two are matched one for one by
gate, code, line, column and message, since another check gives some of the same codes: G2's
pointers give `unresolved-binding` of a `{{ref...}}` (round 1 of #1132). The check's findings are moved by the lines added or removed above
them since the save. A finding on a line that was edited stays on that line until the next save.
With the reading while typing off, the check's findings for the file all stand, moved the same
way. Once the document is saved and that save's run has ended, the check's findings alone stand.

**A front end that checks by itself.** The desktop app runs one check after a save and shows
it on the project's page and in the text. A server that ran its own would make it two, of some
seven to sixteen seconds each. So a setting, `wholeCheck`, leaves the check to the front end.
The server then starts no process, a spare included, and gives what it reads itself: G2's pass
over each Markdown file open, all of it and from the open on, since no check of its own has
said that part first. What that pass takes from the project was read again after each run, and
with no run a value just recorded in the ledger went on being said to be missing (round 1 of
#1292). So it is read again at each save, and when `authors.yaml` or a file of the literature
folder changes, which the server then watches too. **Rejected: the server handed the front
end's report**, to go on merging the two readings as above. The front end holds that report
already, and would have sent it back to be given it a second time. It puts the two together as
the server does, by the code, the place and the message. Not by the key: that of a sentence which stands in two files is numbered over both.

**Whether the text was read.** An empty list said the same of a text with nothing to find and of
one that was not read, `paper.yaml` having a mistake for instance, and the front end said that
nothing was found. So `$/manuscript-guard/reading` goes right before each list of an open file and
says which it is. It goes to no editor that leaves the check to the server, whose list is the
check's. **Rejected: a member of our own in `publishDiagnostics`**, which the protocol does not
provide for, where it lets a client ignore any notification so named.

**What the text can use** (`usable.py`). A page that shows `{{results.ror.point}}` as 3.84 needs
what each binding prints, and "put a result here" needs the list to choose from. A front end
that read `results/` by itself would have a rule of its own on what a value is called and how it
prints. The engine gives the list, with the way each is written, and `lsp` offers the same one as
the author types. Nothing of it is kept between two requests: on the example it takes a tenth of
a second to read (2026-12-26), and a list kept would go stale with each run of the analysis.

**A run that does not end in a report.** `check` may exit 2, or print something that is not
its JSON, for example when `paper.yaml` does not parse. The diagnostics then stay as the last
run left them. The editor shows one message, the first line `check` wrote to standard error, and
the server's log (VS Code's Output panel) holds the rest.

**Projects.** A file belongs to the project of the nearest `paper.yaml` above it, which
`contracts.find_root` finds, as the hooks do. A workspace may hold several projects, and each
has its own runs. The repository's own `example/` is one of them. A file in no project gets
nothing, and the server's log says so once for each folder.

**The extension.** It lives in this repository, in `editors/vscode/` (Basile, 2026-12-16). It is
written in TypeScript with vscode-languageclient (MIT), starts the server, and does nothing the
server can do. It looks for the program in this order (Basile, 2026-12-16):

1. The `manuscriptGuard.command` setting. Its scope is `machine`, so a cloned repository's
   `.vscode/settings.json` cannot point it at another program.
2. The Python environment chosen in the Python extension, or in Positron, run as `python -m
   manuscript_guard lsp`, if manuscript-guard is installed there. Neither the Python extension
   nor Positron is required.
3. `manuscript-guard` on `PATH`.

Some things stop the server from starting: no copy of manuscript-guard is found, the copy lacks
the `[editor]` extra, or it is too old to have `lsp`. A notification then names what is missing
and offers an Install button. The click runs an install command in a terminal the author can
see, and restarts the server once that command succeeds. Nothing is installed without the click
(Basile, 2026-12-16). Where a copy is found, the command is the one `lsp` printed for the way
that copy was installed. Where none is found, the extension uses the first of these that exists:

- `<python> -m pip install "manuscript-guard[editor]"` in the environment of step 2;
- `uv tool install "manuscript-guard[editor]"`, where uv is on `PATH`;
- the same pip command with the `python` on `PATH`.

The extension declares that it does not run in an untrusted workspace
(`capabilities.untrustedWorkspaces.supported: false`), or in a virtual one. The check runs git
and other programs in the project's folder, and a repository's git configuration can name a
program for git to run. It starts when the workspace holds a `paper.yaml`, or when a Markdown or
LaTeX file opens. Its settings are `manuscriptGuard.command`, `manuscriptGuard.checkWhileTyping`
and the language client's `manuscriptGuard.trace.server`. It adds two commands: "Check now",
which runs the check of the project of the file in front, and "Restart server". Positron
installs VS Code extensions from Open VSX, and takes the same `.vsix`.

The extension has a version of its own, raised when it changes, as the R package's is (#807;
Basile, 2026-12-16). Its version is the toolkit release in which `editors/vscode` last changed.
A pull request that changes the extension records it as changed and waiting. The coordinator's
version pull request already runs `python tools/r_version.py raise`, and that command gives the
extension its number too, so the release steps stay the same. A test holds the extension to the
version released or the change recorded, as `tests/test_r_package.py` holds the R package.

**Tests of the server.** The tests start `python -m manuscript_guard lsp` as a process. They
speak to it over its standard input and output through a small client written in the tests
(Content-Length frames), so they check what an editor receives. pygls joins the `dev` extra. On
a copy of the example:

- Opening `main.md` gives no Error, since the example passes `check` at its stage.
- Each fault below gives its diagnostic once saved. The corruption harness seeds the first three:
  - a binding replaced with its value (G2, at that line and column), in the main text and in a
    supplementary file;
  - a results file edited by hand (G1, on that file, with no save in the editor: the watched
    folder starts the run);
  - a hand-written table row (`hand-authored-table`);
  - a `target_journal` with no profile (`journal-profile-missing`, on the first line of
    `paper.yaml`).
- A number typed into an open document gives its diagnostic before any save. With
  `checkWhileTyping` off, it gives none until the save. A reading for a replaced version is not
  published.
- For each manuscript file of the example, in the main text and in the supplement, the reading of
  its saved text gives the findings that `check --json` gives for that file from G2's pass, with
  the same codes, severities, lines, columns and messages. The test first asserts that no such
  file starts with a byte-order mark, since `check` reads a mark as a character of the first line
  (see the limits below).
- A save during a run queues exactly one more run and stops none.
- A character outside the Basic Multilingual Plane before a number moves its column by two
  UTF-16 units. A file saved with a byte-order mark has the diagnostics of its first line at
  the columns the editor shows, and a finding at the mark itself lands on the first character.
- Without pygls, `lsp` exits 2 and names the install command. `cli` imports neither pygls nor
  lsprotocol at start.
- `tests/test_policy.py` holds the reading while typing to the stage. At `analysis`, a number
  typed unbound is Information; at `drafting`, it is an Error.

The command gets its rows in `docs/commands.md`, `docs/features.yaml` (redrawn with `python
tools/feature_map.py`), `tests/test_cli.py` and `tests/test_docs.py`. In
`tests/test_reads_nothing.py` it gets two rows:
- a `COMMANDS` row saying that `lsp` reads the editor's messages and that a file in no project
  gets nothing, which the log says. The row has no `exits`, since that test would run the
  command, and a server waits on its input;
- a `LATEX` row saying it `reads` a LaTeX manuscript.

**Tests of the extension.** One CI job runs `npm ci`, compiles the TypeScript and packages the
`.vsix`, and no editor is downloaded (Basile, 2026-12-16). A Python test reads
`editors/vscode/package.json`. It checks that `manuscriptGuard.command` has machine scope, that
untrusted and virtual workspaces are not supported, that the licence is MIT, and that the
version is the one recorded. The guarantees are the server's, and the server's tests hold them.

**Documentation.** `docs/editor.md` explains the server for any editor (VS Code, Positron,
Neovim, Helix, Zed): how to install it with its extra, what it shows and when, its settings and
its limits. The README and the `lsp` row of `docs/commands.md` link to it.
`editors/vscode/README.md` is the page the VS Code Marketplace and Open VSX show. It is short:
install, settings, and a link to `docs/editor.md` (Basile, 2026-12-16).

**Publishing is Basile's.** The repository writes nothing to the VS Code Marketplace or to Open
VSX, and CI holds no token for either. The extension pull request asks him for the publisher
name that `package.json` needs. It also drafts the steps for him to take from his own accounts:
a publisher on the Marketplace and `vsce publish`, a namespace on Open VSX and `ovsx publish`.
A workflow that publishes a release could come later, with his tokens as secrets, if he asks.

**Limits, for Known gaps with the code.**

- A finding has no end column, so the underline covers the word at its column and not all the
  finding is about.
- While the author types in one LaTeX file, the others are read as they are saved.
- While the author types, only G2's pass over the file runs. Other findings for that file move by
  lines and wait for the save.
- The pass while typing reads the namespace loaded when the last check ended, or when a watched
  file last changed.
- On the first line of a file saved with a byte-order mark, `check` reads the mark as a
  character, in front of a `---` or a `#` for instance. Its reading of that line may therefore
  differ from the reading while typing, which never sees the mark.
- An input changed outside the editor and outside the watched folders is read at the next run, or,
  where the front end runs the check itself, at the next save.
- After the daily update, the reading while typing keeps the old version until the editor starts
  the server again, while each check run uses the new one.
- There is no quick fix and no hover.
- A spare waiting holds about 90 MB of memory for each open project.

**Not in this design.** A hover that shows a binding's value and the script that made it, from
the records the A2 page reads. Quick fixes. Clients packaged for other editors.

**The order of the work.** This page comes first. Then the server: the command, the split of
G2's pass, the tests and the rows, and `docs/editor.md`. Then the extension: `editors/vscode/`,
its CI job, its manifest test, its README, its version, and the publishing steps for Basile.
Workstream C2 (profiling `check`) may also change what `check` runs. Whichever of the two pull
requests opens second merges `main` first.
