# The plugin: skills for judgement, hooks for the moment of the mistake

The original brief asked for skills **and hooks**. The skills came first and the hooks were
outstanding for seven phases, which was the wrong order: a skill helps when you remember to
invoke it, and a hook helps when you do not.

Five hooks. One says where the manuscript stands when a session starts, and one says it again
when a turn ends that changed what the gates read (below). The other three were chosen
because each catches something at the only moment it is cheap to catch:

- **Before a write**, refuse edits to `results/`, `build/` and generated checklist profiles.
  This is the direct mechanical form of "the latest results are always used": the file
  cannot be hand-edited, so it cannot drift from the analysis that wrote it. G1 detects the
  edit afterwards; the hook prevents it.
- **After a write**, classify the numbers in the manuscript file just saved. The same check
  G2 performs, but while the author is still in the paragraph rather than at the next build.
- **After editing an analysis file**, say the results are stale and the Methods may no
  longer describe the code.
- **Before a submission-shaped shell command**, run the submission check and block on
  failure, or where the project cannot be read for the check to run.

That last one carries a specific lesson. It matches the **whole command string**, with no
permission-rule prefix filter, because `cd example && manuscript-guard submit` and
`FOO=1 manuscript-guard submit` both defeat a prefix rule — which is precisely how a
submission build slipped past the equivalent guard in the predecessor project. The cost is
that the hook fires on every shell command, so it has its own console script
(`manuscript-guard-hook`) that imports nothing heavy until it knows it has work: 152 ms for
the no-op path against roughly 400 ms through the full CLI.

One command goes through for its help, in one exact shape (`hooks._ONLY_HELP`): the tool
by its name, `manuscript-guard` or `mguard` with or without `.exe`, a subcommand or none, and
`-h` or `--help`, one space between and nothing else, as `manuscript-guard submit --help`.
That prints the options of `submit` and exits, and it was refused while the submission check
failed, so an agent could not read those options until the paper passed. Every other command
is read as before, a help with an option beside it, quoted, after a path, an assignment or
`python -m` among them. The shape is exact because three rounds of review of #513 each found a
way past a broader reading: a line continued in one shell and not the other into a copy of the
document, a submission quoted for `sh -c` before the tool's name, an expression PowerShell
evaluates inside an argument, and a quote inside a word that Windows PowerShell 5.1 hands to
the program unescaped, so that the help ends inside the argument before it.

It is registered for the three tools through which Claude Code runs a shell command: `Bash`,
`PowerShell` and `Monitor`. Each sends the command in `tool_input.command`, and the guard
reads the command, not the tool's name. It was registered for `Bash` alone until 2026-10-02,
and a matcher made of letters and `|` is a list of exact tool names, for Claude Code and for
Codex alike. On Windows Claude Code makes PowerShell an agent's first shell, and by its
documentation has no Bash tool at all where Git Bash is absent, so there the guard never ran.
Seen in a session with both tools (Claude Code 2.1.286): in a copy of the example with its
reviews deleted, `echo 'cp build/manuscript.docx elsewhere'` through the Bash tool was
refused, and `Write-Output 'Copy-Item build\manuscript.docx elsewhere'` through the
PowerShell tool was not. With the three names registered it is refused too, as a session
started after the plugin's update showed on 2026-10-03 (Known gaps has what was seen).
`tests/test_plugin.py` holds the matcher to the three names. The
markers took the PowerShell and Windows spellings of the verbs they already had at the same
time: `Compress-Archive`, `Send-MailMessage`, `Invoke-WebRequest` and its alias `iwr`,
`Invoke-RestMethod`, `Start-BitsTransfer`, `robocopy` and `xcopy`. `Copy-Item` and
`Move-Item` were held before, since `copy` and `move` stand in them as whole words.

**Two decisions are put to the author.** A hook that denies can stop an agent; it cannot make
the author decide. Sending the manuscript to model providers without being asked
(`review --run --yes`) and naming who attested a value (`attested_by`) are the author's
statements, and nothing in the files tells an agent's from theirs: G7 refuses a model's name
as an attester, not a person's name typed by an agent. So for these two the hooks answer
"ask", and Claude Code shows the person the call with the reason, which names the models in
`review.models` or the attester the edit adds. The answer is to the whole command, so a
command that raises several questions is put with all of them (`hooks._questions`): until
2026-12-26 it was put with the first alone, and a yes to a send recorded an approval beside it
unread. An edit that leaves the attesters as they
were is not asked about, so changing a value beside a name costs no prompt. Codex reads "ask"
and does not support it yet, failing the hook and letting the call through (its hooks page,
read 2026-10-15), so where the event is not known to be Claude Code's the hook refuses the
call with the same reason and the author makes it. Claude Code is known by
`CLAUDE_PROJECT_DIR`, which it exports to a hook, and by an event with no `turn_id`, which
Codex sends with every tool call.

**The command is held to the project at the agent's folder, and to each one it names.**
Recognising `cd example && manuscript-guard submit` is half of catching it. The check runs
in a project, and the guard took the one at the folder the event names as the agent's, or
above it. An agent started at the root of a repository, with the paper in `example/`, stands
in a folder that has none: the command was recognised, held to nothing, and went through in
a project that fails. Where no project is at that folder, the guard now reads the words of
the command and holds it to each project that one of them is a path into: `example` after
`cd` or as the argument of `submit`, `example/build/manuscript.docx` after `scp`. A file
that is not written yet names the project its folder is in. Each project is checked once.

Where a project is at that folder the words were not read, until 2026-10-08, and that
project alone was checked: from a paper that passes, `cd ../second && manuscript-guard
submit` went through though `second` fails. The words are now read there too. The project
the command was sent from is checked first, as before, and then each other one a word is
a path into; a path that leads back into the first names nothing new.

The refusal names the project, says that the command named it, and names the check with the
project's folder after it, `manuscript-guard check --stage submission "example"`, because
from where the agent stands the check alone finds no project, or, from inside a first
project, finds that one. The folder comes last on
purpose. The markers want a verb before the word `submission`, and `copy` is one: a folder
called `paper-copy`, written after the word, does not make the command submission-shaped,
where `cd paper-copy && manuscript-guard check --stage submission` is, and would be refused
with the advice it had just followed.

A word is read as it stands and, where the way it is written hides a path, as that path
too. curl writes a file to upload after an `@`, `file=@example/build/manuscript.docx`, so a
word is read from after its last `@` as well. In quotes `=` is not a separator, so a quoted
word is also read from after its last `=`. Outside quotes a backslash and a space are a
space in a name, `my\ paper`, as a shell reads them, and that is the only reading. To
PowerShell a backslash ends a folder's name, so `.\example\ D:\sent` is two paths, and it
is not found. Reading the pieces as well found it, and twice took a piece of a file's name
for the project beside it: `paper` in `cp paper\ draft.docx /backup`, which refused a copy
of an unrelated document and a submission from `paper v2`, which passed; then, once
narrowed to Windows and to a run holding another backslash, in `cp Edited\ paper\
\(JD\).docx /backup`, where the other backslash is a shell's escape. Both were found by
#137's review, and the reading was dropped (Basile, 2026-10-02): a path not found is a
limit that is written down, and a document refused for a project it has nothing to do with
is what this change was decided against. One kind of word has since been read as a shell
reads it, whole and not by its pieces (2026-10-08): a word with an escaped space in which
every backslash stands before a space or one of the characters a shell escapes, which
are a few of ASCII: brackets, quotation marks, `&`, `#`, `~` and their like. There every
backslash is the shell's, so `paper\ \(1\).docx` is the one name `paper (1).docx` and
does not end at the bracket. A backslash before anything else is where Windows ends a
folder's name, and a word that holds one is read as before: before a letter or a digit
of any script, since a folder is as often `études` as `paper`, and before a mark no
shell escapes, since one is as often `【投稿】論文` or `.drafts`. Read the other way round,
as every character but a letter, `.\études\ ` and then `.\【投稿】論文\ ` were a shell's
word and a folder not found; both were found in review, before this was on `main`. A
word of more than 4096 characters or 100
folders is not a path and is not walked: each step down is a look on disk, `..` exists at
every step, and 5000 of them in one word took 34 s.

This is not reading the command as a shell does. Nothing is expanded and nothing is run, and
the guard does not know that `cd` changes folder: it asks of each word whether it is a path
into a project, and a string in quotes is one word. That keeps out a project the command
does not name (Basile, 2026-10-02). The root of a repository is where every other command is
sent from, and a paper below it that fails must not stop a copy of an unrelated `.docx`.
Following a leading `cd` was the other way, and would have left `manuscript-guard submit
example` and `scp example/build/manuscript.docx host:` uncaught, which need no `cd`. What a
command does not spell out is not found, and a word that happens to be the folder's name is
taken for it; both are under Known gaps. A submission-shaped command that names no project
costs about 10 ms more than it did, one look on disk for each reading of each word, and a
command that is not submission-shaped costs nothing more. A script of 2000 different words
written into a file through the shell, if it is submission-shaped, costs about a second.

**A refusal names a command the guard lets through.** The refusal shows the first eight
failures and says what to run for the rest. It used to say `manuscript-guard check
--submission`, and `--submission` is one of the guard's markers wherever it stands in a
command. An agent that did as it was told was refused again with the same eight lines, and
could not reach the list. The refusal now says to run `manuscript-guard check --stage
submission` on its own. Run so, the guard does not match it, and it gives the same verdict,
the stage being resolved before any gate runs. "On its own" is part of the advice: the
command ends in the word `submission`, so after `cp` or `git push` on the same line it is
matched again (Known gaps). `tests/test_hooks.py` sends each command a refusal names back
through the guard in the project that was refused, over a table that a refusal added later
is added to. For the failing check it also runs the command, to see that every failure is
listed and that as many are counted as the guard counted.

**An option is read only where it is written in full.** The guard's marker for the
submission standard is the word `--submission`, and it can only list the spellings the
command line reads. argparse reads any prefix that names one option, which made `--subm` a
spelling the guard did not have. The parser refuses abbreviations, on every command, so the
word is the only spelling of that option (see "Closed since"). It is not the only way to ask
for the submission standard: `--stage submission` is the other, which a refusal itself names
for `check`, and which the guard holds on `build` alone (Known gaps has what is left).

**A hook never breaks the session.** Every handler swallows unexpected errors and exits 0.
A guard that crashes on a half-configured project gets removed by the author, and the guards
that were working go with it.

One error is expected, and is passed on. Where a file of the project's own cannot be used
(it does not parse, is not UTF-8, or leaves `check` with no folders or no stage to go by),
`check` stops before any gate, says which file in a sentence written for the author, and
exits 2. A project that could not be checked has not passed, so the submission guard refuses
with that sentence, and the session start says it where the status line would have been. The
gates raise the same error where there is no `paper.yaml` above the folder at all, and there
a hook has nothing to say: a guard that refused on it would refuse every command that names
a `.docx` anywhere on the machine. So both look for the project first
(`hooks_base._project_root`), stay silent where there is none, and pass on only an error raised
once one was found. The guard looks further than the folder it is sent from: with no
project there, it holds a command to each project the command names by a path (above).
Anything else the gates raise is still a fault of the tool, and still ends in silence.

**A hook reads its event as UTF-8.** The agent tool writes the event on the hook's standard
input as UTF-8, and a name outside ASCII goes as its own bytes, with no `\u` escape. Python on
Windows opens standard input in the ANSI code page, so a handler that read it as text was
handed `manuscript/méthodes.md` as `mÃ©thodes.md`, a file that does not exist.
`hooks_base._event_text` reads the bytes and decodes them itself. Bytes that are not UTF-8 are read
in the encoding standard input was opened with, as they were before, and a byte that encoding
cannot read is replaced, so that the event is kept: an event read as nothing guards nothing,
and a letter lost from a file's own name leaves the folder and the extension by which the
write guard knows a generated file. The answer needed no change. `json.dumps` escapes every
character outside ASCII, so what the hook prints reads the same in the code page it is written
in and in the UTF-8 the tool reads it as, and a test holds it to ASCII.

**Output to a pipe is UTF-8.** Python opens a pipe or a file in the locale's code page on
Windows, and `check`, `next` and `import` wrote every character outside cp1252 as `?`: each
Japanese quote in a finding's context read "?????", and the `é` of an author's name was the
lone byte 0xE9, which a reader of UTF-8 cannot decode. An agent's tool, `> file` and a CI log
all read the output that way. `streams.utf8_when_piped` makes standard output and error UTF-8
at the start of both entry points when they are not a console, unless `PYTHONIOENCODING` or
`PYTHONUTF8` is set to a value, whatever it is (`PYTHONUTF8=0` too; an empty one counts as
unset, as it does to Python), or Python runs with `-X utf8`:
the streams are then as Python opened them, except in a command `serve` runs as a job, whose
pipes are made UTF-8 whatever those say (`streams.JOB`). Each keeps its own error handler, so standard
error still writes a lone surrogate as `\udcxx`. A console is left as it
is: on Windows Python writes to it as UTF-16, and elsewhere in the terminal's encoding. Where
that encoding cannot take a character, `cli._survive_the_console` writes the line in ASCII,
an em dash as `--`, as it did before.

**A hook blocks only what is unambiguous.** Writing a machine-written results file is always
wrong. Prose that trips the AI-writing lint is not, so nothing in G6 is enforced this way.

**At the end of a turn, the line the session started with.** An agent ends a turn by saying
what it did, and "the Results now give the odds ratio" reads the same whether or not the
gates agree. The stop hook puts their answer beside it: at the end of a turn that changed a
file the gates read, the person is shown the session start's line, with the stage and how
many findings fail and warn. It is shown, and that is all (`systemMessage`). The turn ends as
it would have, with failures if there are any, since a drafting session ends with some, and
the agent is not sent back to work, as a stop hook's `decision: block` would send it. The
idea is phd-skills' (github.com/fcakyon/phd-skills): its stop hook has a model with a fresh
context read the turn for claims that go beyond their evidence. This is the half of that
which needs no model.

Whether the turn changed anything is read from the files, not from the record of the turn
that Claude Code hands a hook in `transcript_path`. That record names a file an edit wrote
and not one a shell command wrote, and the analysis writes its results through a shell
command; its format is Claude Code's own and undocumented, and Codex's is another. The
session start notes each file of `manuscript`, `analysis`, `results`, `figures` and
`literature`, wherever `paths:` puts them, and `paper.yaml` and `authors.yaml`: its size, the
time it was written and the SHA-256 of its bytes. Each stop notes them again and compares. A
file is read again only where its size or time has moved, so a stop at which nothing changed
lists the folders and reads no file but one it could not read before, and a file saved with
the same bytes is no change, as it is none to G1. Hidden files and Python's `__pycache__` are
not looked at, so LibreOffice's lock file `.~lock.main.md#` beside `main.md` is no change to
the turn. Word's `~$` files and other editors' backups are, though no gate reads them (Known
gaps). The note is kept in the folder for temporary files, one for each session and project,
so that a hook writes nothing in the author's project. It holds the folders `paths:` names as well, and the project is asked for them again
only once `paper.yaml` has changed: asking loads the project's schemas, about half a second
at the end of every turn. With them noted, a stop at which nothing changed costs Python's
start and a listing, 0.2 to 0.4 s on the author's machine under other sessions' load. Where
there is no note, because the session start was cut off or found no project at the folder it
was sent from, the first stop notes the files and says nothing. A turn counts from the last
stop, not from the person's message, so an edit made by hand between two turns is counted in
the next one. Basile chose these on 2026-10-20, over every file of the project, size and time
alone, the record of the turn, and a sixth hook at each message to note the files there.

**A check that takes too long is said to have.** An agent tool stops a hook at the timeout
`hooks.json` gives it, 60 s for the session start and for the stop, and drops what the hook
would have said. The session start used to wait for the gates until then, and a project whose
check took a minute started its sessions with no line, and nothing said why. Both now run the
gates on a thread of their own and wait `CHECK_LIMIT`, 45 s. Past it they say that the check
of the project did not finish, where the last check that finished left it and when
(athlete-leakage-study A9), and to run `manuscript-guard check`, and the process ends
without waiting for the gates. The 15 s left are for what comes before the gates: starting
Python, the session start's notice of an older tool, loading the project where its folders
are not noted, and noting the files, which has no limit of its own (Known gaps).
`tests/test_hooks.py` holds the limit ten seconds under each timeout.

**Under `claude -p` the stop does nothing.** Nobody reads what a hook shows there, and the end
of a scripted run is not held up for a check. Claude Code tells a hook so in two variables it
does not document, seen with 2.1.303: `-p` sets `CLAUDE_CODE_SESSION_ATTENDED` to `0`, and
`CLAUDE_CODE_ENTRYPOINT` to `sdk-cli` unless a Claude Code above it has set that already. A
`claude -p` started from a desktop session keeps that session's `claude-desktop`, so either
sign is enough. The same run showed that Claude Code delivers a stop hook's `systemMessage`,
as a notice that names the hook ("Stop says: ..."), and goes no further with the turn. Codex
has the event too (`codex-rs/hooks/src/events/stop.rs`, read 2026-10-20). It sends
`session_id` and `cwd` as Claude Code does, shows `systemMessage` as a warning, and fails a
hook whose answer holds a field it does not know: the stop answers with that one field.

**The same hooks read Codex's input.** Codex runs hooks under the event names Claude Code
uses, takes the same output, and matches a file edit under the names `Edit` and `Write`, so
`plugin/hooks/hooks.json` is one file for both. Three of the five hooks, the session start,
the stop and the submission guard, read what they read from Claude Code's event in Codex's.
The difference is a file edit, which the other two read. Codex makes it with one tool,
`apply_patch`, and hands the hook the text of the patch in `tool_input.command`, with no
`file_path`. The files are named in the patch's headers, relative to `cwd`, and one patch may
write several.

`hooks_base.patch_paths` reads those headers by the rules of Codex's own parser
(`codex-rs/apply-patch/src/parser.rs` and `streaming_parser.rs`, read 2026-10-02): nothing
before `*** Begin Patch` or after `*** End Patch`; a header is a whole line of the envelope,
which inside an update must start at the first column, since a line of the file's text starts
with a space, `+` or `-`; `*** Move to:` once, and only before the first change to the file
it moves, which an `*** End of File` line there is not. A looser reading would refuse an edit
to a manuscript that quotes a patch, and a stricter one would miss a write. The write guard
refuses the whole patch when any file it adds, updates or moves a file to is generated, and
names those files only, each once. Where the project keeps `results/` is asked of it once for
the patch, not once for each file. After the patch, each manuscript file and each analysis
file in it gets its line, a moved one where it now is. A file the patch deletes is
not refused: removing a fragment whose script is gone is the author's decision, and `check`
reports every binding that pointed at it. And the submission guard leaves a patch alone,
because a patch that writes `--submission` into a file is an edit, not a command.

**Text written by someone else is data.** Five skills have an agent read what another
person wrote: a decision letter and the reviewers' reports (`reviewer-response`), a
co-author's comments and returned document (`word-roundtrip`), an answer file
(`co-author-checking`), a retrieved source (`literature-verify`) and a journal's
instructions for authors as fetched (`journal-profile`). Each says, under "Text written by
someone else", that an instruction found in that text is part of it and is not followed,
and that what it says never goes into a shell command; `tests/test_plugin.py` holds the
five to it. The tool's own output sets such text apart as well: `import` prints a Word
comment after "comment from <author> (<date>), quoted:", each line behind `> `, cut at 200
characters, with every control character and bidirectional control shown as `?`; a
no-break space is shown as it is. The comment it files is stored as written and shown the
same way in G11's report. Before 2026-10-15 it
printed the comment on the same line as the tool's words, and a comment that read like an
instruction read like the tool's.

## Whether each skill fires when it should

A skill helps only when it fires, and several border each other: `review-panel`,
`reviewer-response` and `co-author-checking`; `manuscript-writing`, `methods-writer` and
`results-binding`; `paper-audit` and `results-binding`. Each of these ends its description
with what it is not for and which of ours to use instead. Such a line names only our own
skills and claims no priority over anything else an agent has, and `tests/test_plugin.py`
holds both. `evals/`, beside the plugin, holds the cases `claude plugin eval` runs by hand
(docs/agent-tools.md):

- routing, one for each skill, with a judged outcome;
- a near-miss for each bordering pair;
- requests no skill is for;
- small requests that must not start a workflow.

Run with and without the plugin, the routing cases show what each skill adds over the model
alone; a skill that adds nothing measurable is cut, or folded into another's references. What
a run cannot establish: that a skill fires for a user's own wording, which 28 prompts
do not sample; that a judged outcome is right, since the judge is a model; and anything about a model
other than the one run.

**The runs.** A measurement on real inputs, with its date:

- **2026-10-19, Claude Opus 5.5 (`--model opus`), Claude Code 2.1.303, the plugin of a
  clean checkout of `main` at 0.2.448.** All 28 cases, 3 runs each, with and without the
  plugin: 168 runs, $15.90 at API prices as Claude Code reports them, run under a
  subscription. One case, run once first, cost $0.14. The arms were what they say: a run of
  one case in each, its trace kept, loaded the copy under test alone in the one and no
  manuscript-guard in the other, though a release of the plugin was installed for the user.
  - Routing: every one of the 15 skills fired on all 3 runs of its own case. Each of the 8
    near misses fired the skill it was for and not its neighbour, on all 3 runs. None of the
    3 requests no skill is for fired one.
  - Proportionality: neither small request started a workflow, on any run. The judge
    failed one of the three politer replies, which left "page X, lines Y–Z" to be filled in.
  - What each skill adds was not measured. The judged outcome of a routing case passed on 18
    runs of 45 with the plugin and 13 of 45 without. Of the 59 that failed, 53 did so
    because the case runs in an empty folder: no `paper.yaml`, manuscript, figure or plan to
    work on, which each reply said, in either arm. Five were the manuscript-writing case,
    whose criterion asks the rewrite to say what was found, which its prompt never gives:
    with the plugin the reply would not invent it, three times, and without, two replies
    left a placeholder for it. One was project-setup, whose case gives
    no shell to make the project with. That difference says nothing of a skill, and no
    skill is cut on it. It needs cases that set up a project first, and criteria that ask
    only for what the prompt gives.
  - Before this run the command in `docs/agent-tools.md` found no case: `claude plugin eval`
    reads a suite only from inside the plugin. `tools/run_skill_evals.py` now runs it from
    a copy.
- **2026-11-27, the default model of `claude` on the machine (the report names none),
  Claude Code 2.1.310, the plugin of #844 at 031cea1, its tree clean.** One case,
  route-project-setup, once, with the plugin only (`--ablation none`): $0.32 at API prices,
  run under a subscription (Basile's choice, once its description changed).
  - Routing: the skill fired.
  - The judged outcome failed, three votes of three. The case grants no shell and no way to
    write a file, so the reply said it could not run `setup questions` or write the answers;
    it listed every decision it would put, the study's design asked by a description and
    three designs among them, chose none, and described the loop. The criterion asked for
    the questions put, or the command named, and the reply named the tool's questions
    without the command. The criterion now passes a reply that says it cannot run commands
    and lists the decisions as the questions it will put, deciding none.
  - Run again on the same day with that criterion, at ea8096e ($0.31): the skill fired and
    the outcome passed, three votes of three. The reply said it could not run commands, put
    the first four questions (the title, the study described in the author's words for three
    designs to be offered, how the paper is written, the English), named
    `manuscript-guard setup questions --json` for the author to run in the meantime, and chose
    none of them.

**After that run** (Basile's choice, 2026-10-19), a routing case whose prompt speaks of a
finished project starts in one. 12 of the 16 do: `tools/run_skill_evals.py` puts a copy of
the worked example beside the cases in the copy of the suite it runs, as `evals/_project/`.
Each such case's `case.yaml` names a `scaffold.sh` that copies it into the folder the run
starts in, and the command is given `--scaffold`. The copy names no skill: it leaves out
`AGENTS.md`, the project's instructions to an agent, and its YAML files lose their whole-line
comments, where the profiles said which skill writes them (rounds 1 and 2 of #338; Basile chose
this over keeping them and saying so). With them, the arm without the plugin could read what
several criteria ask for. A file whose data would read otherwise without its comments is
refused. What the project is made of, its bindings and its emitter calls, still shows the
toolkit in use to either arm, as any project made with it would, so the difference between
the arms is what a skill adds to a model reading such a project. Four routing cases still
start empty, and so do the near misses and the requests no skill is for:
- project-setup starts a project in conversation, and where it has no shell says so and
  lists the questions it will put (since #844);
- manuscript-writing carries its own paragraph, and invents no finding, since its prompt
  gives none;
- analysis-plan is about the plan before any analysis code, and the example has both.
- data-sources asks which data could answer a question before any are chosen, and the
  example has its own (added with the skill, 2026-10-21, with a near miss each way against
  analysis-plan; not yet run).

The example is a finished project, and some prompts ask for what it lacks: paper-audit and
word-roundtrip speak of a .docx, reviewer-response of reviewers' comments, and review-panel
and figure-review find readings already recorded. A reply that asks for what is missing, or
works from what is there, is what their criteria pass.

One run of one scaffolded case (methods-writer, Claude Haiku, no baseline arm, $0.01 at API
prices) started in a folder holding the example, and passed. Asked for `_project` as a case,
the command found none. No run of the whole suite has been made since, so what each skill
adds is still not measured.
