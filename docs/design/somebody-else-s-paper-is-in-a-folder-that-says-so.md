# Somebody else's paper is in a folder that says so

Designed 2026-12-30, and built. A journal sends a paper in confidence, and publishers forbid giving
it to an AI tool that does not keep it so. Basile decided on 2026-12-30, for release 0.3 of the
desktop app, that each such paper has a folder of its own, and that only a model on this computer
may read it. This page is the engine's half (R2 of the app's list): the mark, what each command does
where it finds one, and the deletion. The model on this computer is R3, a page of its own.

**Why it is needed.** Today nothing marks such a paper. The hook asks before an agent runs
`compare`, or `audit` with an option for a referee, and the paper-audit skill tells the agent to
stop. Tried on 2026-12-30, on a paper with an invented word, in a folder with no `paper.yaml`:
the tool `audit_paper` of `mcp` takes it, and what `audit` and `compare` print holds the word. A
folder of no paper is let through on purpose (`agent_tools.folder.Folder.holds_its_paper`), and
that is exactly where a paper that was received stands.

## The mark

**A file in the folder, `confidential-paper.yaml`.** It goes where the folder goes: moved,
renamed, copied to another computer. A list kept in the person's own settings would lose the
folder at its first move, and a key in `paper.yaml` would make a project of it. It is no hidden
file, so whoever opens the folder sees it, and its first lines say in words what it means.

**That the file is there is the mark, and not what it holds.** An empty one marks, and so does
one that is no YAML, one a later version wrote, a folder of that name and a link that leads
nowhere. Its content is for finding the versions (below), and nothing else depends on it.

**It is looked for from each file upwards, to the top of the drive**, past any `paper.yaml` and
any `.git`. It is looked for from the path as it was given, and again from where its links lead:
a link in a project that leads into a marked folder is stopped, and so is a file that a link in a
marked folder leads to.

**Where it cannot be told, a model gets nothing.** Only "no such file" means that a folder has no
mark. Any other answer of the system stops what was for a model, and the reason is given. A
person's own command goes on. The hook on a shell command goes on too, and it alone: it fires on
every command of everybody who has the plugin, and what it may not look into, the command it
guards may not read either. It waits 15 seconds for the disk at most, and looks at no path of
another computer (`//host/…`), which an address without its `https:` looks like.

One module holds all of this, `confidential.py`, and nothing else looks for the file.

## Four places read it, so that no command has to remember

A rule that each command has to follow is one that the next command forgets. So the mark is read
where everything passes, and each place is tested with the others taken away.

1. **The command line** (`cli.main`), before a command starts: the folder it works in, and each
   text it is given, looked at as a path would be, so that no argument has to be known for one. A
   short list names the commands that go on in a marked folder. A command that is not on it is
   refused, so a new one is refused until somebody puts it there. The refusal is on standard error,
   with `--json` too, as each refusal before a command starts is. `find_root` finds no project in a
   marked folder either, so what works on a project without the command line stops as well.
2. **A watch on every file that is opened and every folder that is listed**, in a process that
   reads for a model: the one of a tool of `mcp` or of the assistant, and `review --run`. A file in
   a marked folder is not opened, and the folder is not listed, whichever line of code asks for it,
   and the command ends with exit 2 and the reason. A file's name is often the paper's title or its
   authors', so a list of names alone would give it away. The watch is Python's own audit hook, and
   what it raises is no `Exception`, so that no handler on the way takes it for a file that cannot
   be read. The watch is what holds where a command is given a folder above the marked one, or
   where a setting of `paper.yaml` leads into it. A file that is moved or linked is looked at like
   one that is opened, and a folder is looked at once for each run.
3. **The two ways out.** Only `panel.client` and `panel.assistant.streaming` open a connection to
   a provider. Each looks again, just before it sends, and before it tries again: the mark may have
   been made since. A call has to be given the folders its text was read from.
4. **The hooks**, for what is no command of ours: `cat`, `pdftotext`, a script.

**No refusal names a file of the folder.** It names the marked folder, as it was given.

Tried on 2026-12-30 with a short watch: `audit` of a Word, Markdown, LaTeX and PDF file and of the
folder, `compare` and `screen` each stopped at the first file, and the invented word was in nothing
they printed. What a program we start opens by itself, the watch does not see. `pdftotext` is one,
and the PDF was stopped because our own code opens it first. So the watch also reads what each
program is given (on Windows one line, to be taken apart as the system does), and a test holds
that no reading rests on the program alone. A library that opens files in C is not seen either:
`lxml.etree.parse` raises nothing. The engine has none today, since `pypdf`, the one reader of
documents that is not ours, opens them in Python. The same test holds this, on the list of the
packages the engine imports: a new one that reads files has to be looked at first.

**Who reads what a command prints.** `mcp` and the assistant say to the command they start that a
model does (`MANUSCRIPT_GUARD_JOB=model`), and `serve` says in the same variable that it is a job
of its own, which a person reads. Where neither is said, the command looks for the variables an agent tool sets
in its own shell: `CLAUDECODE` and `AI_AGENT`, both seen in Claude Code, and the one of Codex that
`lookup` reads already. Another tool's is added when it has been seen. So a command that such
an agent types refuses even where no hook runs, and one of an agent that sets none of them is taken
for a person's.

## What each does in a marked folder, or with a file of one

| What | For a person | For a model |
| --- | --- | --- |
| `confidential` (below) | does its work | `start` alone, which prints none of the paper |
| `audit`, `compare`, `screen` | as today, and the notice about models each time | refused |
| `review --run`, with `--dry-run` too | refused, whatever model is named, one on this computer too | refused |
| the assistant in `serve`: `ask`, `ask-letter`, `begin`, `turn` | refused, with a reason the app can tell from the others | - |
| `mcp` | - | starts, and answers each call with the refusal: a server that does not start shows no reason |
| `init`, `setup` | refused; `init --from` a file of one too, which would take the paper out from under its mark | refused |
| all that work on a project: `check`, `read`, `explain`, `bind`, `build`, `submit` and the rest, with the requests of `serve` about a text | refused: there is no project there, or there should be none | refused |
| `report-issue --about` | refused: its text is for a public page | refused |
| `doctor`, `stages`, `palettes` and others that read no paper and need no project | as today | as today |
| a shell command sent from it, or that names a path in it | - | refused by the hook |
| an edit in it | - | refused by the hook |
| a session that starts in it | - | told what the folder is, and to open nothing |

**The hook refuses, and does not ask.** It asks today because the paper may be the person's own.
Here they have said that it is not.

**A failure of ours is recorded without its message.** `crashes` keeps a record outside the folder,
and a message can quote a line of the paper. In a marked folder the record has the error's type and
its place in our code.

**`audit --lookup` stays as it is**: it asks registries and no model, it is off unless it is asked
for, and `--dry-run` lists what it would send.

**An agent's own tool for reading files is not ours.** A hook on it would start Python at each read,
for everybody (decided for the vault on 2026-10-30). `start` writes a rule for Claude Code in the
folder, `.claude/settings.json`, which refuses its file tools there, and prints the rule that
would do so for sessions that start elsewhere. The skills `paper-audit`, `review-panel` and `guide`
say what the file's name means, and that `confidential start` is what to offer where somebody says
that a journal sent them a paper.

## A paper inside a project

- **`confidential start` makes no folder inside a project.** A session, an agent's tools and a
  commit all work on a project's whole folder. In a git repository that is no project it goes on,
  and says that a commit would carry the paper, and that deleting it would not reach the commit.
- **A marked folder that was moved into a project keeps its mark.** The project is worked on as
  before. A file of the marked folder is refused to each of its commands. A tool given a folder
  above it stops, and does not skip it: a report that left it out would be read as whole.
- **A `paper.yaml` inside a marked folder changes nothing.** The mark wins, and the commands of a
  project are refused.
- **No command takes the mark away.** Somebody who marked their own paper deletes the file by hand.
  An agent that tries is stopped by the hook.

## Its folder, and what is in it

`manuscript-guard confidential` has four verbs. Each has `--json`.

- **`start FOLDER PAPER...`** makes the folder, writes the mark first, and copies the paper in with
  its supplements. The folder must be new or empty: it is what `delete` will take away, so it holds
  nothing that was there before. It says that the file it copied is still where it was.
- **`add FOLDER --version FILE...`**, `--letter FILE`, `--comments FILE`: the next version, the
  authors' letter that came with it, the person's comments on the version before. Each may come
  alone, the comments before the next version does. A file that is in the folder already is listed
  where it stands, and by the name it has there, given in other capitals or through a link too. It
  writes over nothing, and takes back what it copied where it cannot go on; the list is put in the
  place of the one before in one step, so that the mark is always there. What another `add`, or the
  person, puts there meanwhile stays as it is, and a list that was changed meanwhile is not replaced.
- Neither copies in a file named `confidential-paper.yaml` or `paper.yaml`: it would mark the version's
  own folder, or make a project of it, and `delete` takes neither away.
- **`show FOLDER`**: since when it is kept, its versions, what goes with each, and what else is there.
- **`delete FOLDER`**: below.

The mark's file lists the versions in order, each with its files, its letter and the comments on it:

```yaml
schema: manuscript-guard/confidential/1
since: 2026-12-30
versions:
  - files: [version-1/paper.docx, version-1/supplement.docx]
    comments: version-1/my-comments.docx
  - files: [version-2/paper.docx]
    letter: version-2/response.docx
```

So `audit FOLDER` reads the newest version, and `compare FOLDER` the last two, with the letter and
the comments between them (`confidential_reading.py`). What is given by hand goes before what is
listed. A listed file that is gone is named, and nothing is guessed in its place. Where the list
cannot be read, the folder is still marked, and the files are to be named by hand; with `--json` the
reason is given as data. `compare` takes the first file of each version for the paper, and names the
others as not read.

What is made from the paper, a report or a copy with comments, is written where the option says, as
elsewhere. Outside the folder the command says that the copy has no mark and stays when the folder
is deleted, and it says so too where what it read was a folder above the marked one. (Designed first
with the folder as the place where no path is given. Each of these options takes a path, and one
that may go without would take the folder after it for its own.)

## Deleting it

`confidential delete FOLDER` lists every file that would go, those the person put there too, with
their number and size, and asks at the terminal. `--dry-run --json` gives the list with its
fingerprint, and `--agreed` deletes exactly that: if a file came, went or was written since, nothing
is deleted. The same holds at the terminal, for what changes before the yes
(`confidential_delete.py`).

- Only a folder that has the mark itself, not one below it, and not a link to one. Never one that
  holds a project, a git repository (one with no working copy too) or another marked folder: it says
  which. Nor the person's home folder or one above it, however its path is written, should somebody
  have put a mark there by hand.
- A link in it is removed and not followed, and so is a junction of Windows.
- The rule for Claude Code goes when nothing else is left, and then the mark. Where a file cannot be
  deleted, open in Word for instance, the command names what is left and ends with exit 1, and what is
  left is still marked, with that rule. So is a file that came while the others went: where the rule
  was gone by then, or the mark too, it is put back. Two things keep the rule out: settings that came
  and cannot be read, which are left as they are, and a link in their place. A mark that cannot be put
  back, on a full disk for instance, is named with what is left. An empty folder that stays, because
  a terminal of Windows is in it or the folder above it is not the person's to write in, is named
  too: nothing marks it, and nothing of the paper is in it but its name.
- A file may have a second name elsewhere (a hard link), which stays, and stays read-only where it is.
  A disk of Windows that cannot delete the one and leave the other as it is keeps both, and says so.
- For good, and not to the bin. It says what it cannot reach: the file that was copied, a copy made
  elsewhere, a cloud drive's own history, a backup, and a commit where the folder is in a git
  repository.

The hook asks before an agent runs `delete`, and says that it is the person's to run, where it
cannot tell from the command which folder is meant: one in a variable. So it does where the verb is
in a variable, or in a list in Python. A variable counts where the verb can stand, after the options,
and not further on: a search for the command's name, or a message that has it, deletes nothing. Where
it can tell the folder, it refuses.

The fingerprint is made of each path, its size and when it was last written, and not of what the files
hold: Word keeps a file beside an open document that nothing else may read.

## What it does not stop

- A copy made by hand somewhere else. It has no mark.
- An agent tool that has neither our hooks nor the rule, or a Claude Code session that starts
  elsewhere and opens the file with its own tool.
- A shell command that reads a whole folder above the marked one, `grep -r` or `ls -R`. The hook
  looks upwards from each path a command names, and does not search what is below it.
- The name of the folder itself, which is in every path to it. `start` and `show` say so, and to
  give it one that says nothing of the paper.
- A program that indexes or copies the folder: an editor, a cloud drive. The app says so for
  OneDrive.
- A person who pastes the text. And somebody who sets out to get past it: like the vault's guard,
  this one is against an agent's ordinary commands.

## How it is tested

- **Every command of the parser and every tool of an agent**, from their own lists, run for a model
  on a paper with an invented word, which is also in the name of a file and of a folder below the
  marked one: in the marked folder, given a file of it, a link into it, and the folder above it. The
  word is in no answer, a refusal included. A command the table does not have fails the test.
- **Each of the four places alone**, the other three taken away, still stops what is its own to stop.
- **The watch on each kind of file**, a PDF among them, which is stopped before `pdftotext` starts.
- **The ways out are counted.** A stand-in takes the place of the provider, for each way of starting
  a run or a turn, with the mark made before it and between the yes and the sending: no request.
  With the mark made in the middle of a run of several calls: no further one.
- **Each form of the mark** named above, and a folder whose mark cannot be looked at.
- **Deletion** on a folder with a link, a Windows junction, an open file, and a list that changed
  after it was shown.

## In three pull requests

1. The mark, `start` and `show`, the four places, the hooks, the skills and the page for referees.
2. `add`, and `audit` and `compare` that find their files.
3. `delete`.

The first is the one that keeps the paper from a model, and the other two add no way to one.

## Decided by Basile

On 2026-12-30, each as it was recommended.

1. **Claude Code's own reading of a file, in a session that starts elsewhere.** The rule is
   printed, and the person adds it if they use Claude Code. A hook on every read would hold it for
   all who have the plugin, and would slow each read for all of them.
2. **An existing folder cannot be marked.** Only a new one, since deleting it must never
   take something that was there before. The cost: who has begun already copies the files in.
3. **A paper in no marked folder, through `mcp`.** The tools `audit_paper` and
   `compare_versions` say in their description that they are not for a paper a journal sent, since what
   they answer goes to the model's provider. Refusing every paper outside a project would stop those
   who audit their own.
