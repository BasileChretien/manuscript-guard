# A command run through `serve` is the command line the terminal runs

Stage E2 of the desktop app (DESIGN.md, "The desktop app follows the engine, which says what it
can do"): any command run through `serve`, as a job, with its progress, its output as it comes,
cancelling it, its exit status and its `--json`. The stage is done when a test client runs a
whole project through `serve`. Stage 1 told a front end what each command takes; this stage
runs the command line a front end writes from a person's answers.

The rule the stage keeps is the one the app keeps everywhere: nothing the app does can be done
differently by the command line. So a job is that command line, run as the terminal runs it, in
a process of its own, and the tests compare the two.

## Basile's answers of 2026-12-19

Each was put to him in a question box with the recommended option first, and he chose that
option each time.

**One request per job.** The front end sends `run` with the command's name and the values from
its screen. The answer comes when the command ends: its exit status, the command line it ran,
and, where it was given `--json`, what it printed, parsed. What it prints comes before that, as
it comes, in notifications that name the request by its `id`; a cancel is JSON-RPC's own
`$/cancelRequest`, which vscode-jsonrpc sends and pygls receives, as stage 1's page expected.
`serve` keeps no table of jobs for a front end to ask about. **Rejected: a job id answered at
once**, with `cancel` and `jobs` requests and a notification when a job ends. The front end could
list what runs, but `serve` would keep a table of jobs, and its own cancel to write and test.

**A second job in a folder where one runs is refused.** The engine has no file locks, and two
commands in one project can write the same files: a check started while a build runs. So
`serve` answers the second with an error that names the job running there, and the front end
waits or asks the person. Jobs in different folders run side by side. **Rejected: running both**,
as two terminals would, leaving the clash to the front end. **Rejected: a queue**, in which the
second waits for the first: `serve` would keep a queue the front end cannot see.

**One hold on a paper, for `serve` and `mcp` alike.** Each knew its own jobs alone: a check from
each ran in one folder at once for 47 s, and neither was refused (measured on 2026-12-28). `hold.py`
takes a lock of the operating system's on a file named from the paper's folder, so that a program
that is killed frees it, and no file left behind holds a paper for ever. A tool waits for its place,
and asks first whether a command of the person's waits, which holds a second lock for that: so the
person goes before every tool that was waiting. A person's command is still refused where another of
theirs runs, in a second window too. Where an agent's tool runs, it waits for that one tool and says
so (`job/waiting`), and a cancel ends the wait: the person did not start the tool and may not know
of it, so an answer that "a job runs already" would have them press again until it has ended. That
one wait is no queue: nothing else can stand before it.

The locks are in the person's own folder. **Rejected: a lock in the paper's folder**, which git and
a cloud drive would carry to other computers, and which a tool that reads would write there.
**Rejected: AppData**, where the engine's other files are on Windows: the desktop app and Claude
Desktop are packages, and Windows gives each a copy of AppData of its own, so that each would lock
another file; and so for `XDG_STATE_HOME`, which an application in a sandbox is given of its own.
**Rejected: a file whose presence is the lock**, as the review panels' is (`record.py`): a program
that is killed leaves it, and a check would then wait for nobody.

**Nobody is at a job's prompt.** A few commands ask the person at the terminal before they act:
`review --run` before it sends a manuscript to a provider, `deposit` before it sends one to a
repository. A job's standard input is closed, as a script's is, so such a command refuses or
takes no, and says which flag says yes. The front end asks the person on its own screen, and
gives the flag only on their yes. The commands stay as they are. **Rejected: relaying the
question**, `serve` passing the command's question to the front end and the answer back. The
engine's own words would be shown, but each command that asks would have to learn to ask
through `serve`.

**Steps where a command says them.** `audit` and `compare` say each step as it starts
(`auditing.progress`), as the audit page draws them; a job passes those on, and every job passes
on its output a line at a time. **Rejected: steps for every long command** in this stage
(`check`, `build`, `import` and the rest). They come when their screens need them.

## What the build chose

These were not put to Basile: each has one choice that works, or one the code already makes.

**A process of its own.** A job runs `<serve's Python> -m manuscript_guard <line>`, in the folder
the request names. **Rejected: running the command inside `serve`.** `serve`'s standard output is
its channel to the front end, a command ends with `sys.exit` and sets what the module it imports
keeps, and a thread cannot be stopped.

**Stopped whole.** A cancel stops the command and every program it started, as the LaTeX build
stops latexmk (`build.latex`, step 9): on Windows the job runs in a job object, which ends every
process in it at once; elsewhere in a process group of its own. A process group does not hold a
program that starts a group of its own, as `verify` does for each script and the LaTeX build for
latexmk, so elsewhere a cancel also stops every process `ps` lists below the command. The job
object ends nothing when it is closed, so a program the command opened for the person, such as
the browser `report-issue` opens, stays open once the command has ended. The stop is at once,
not an interrupt the command could clean up after: a file it was writing may be left half
written, as when a terminal's command is killed.

**Also inside the app's package.** The desktop app is installed as a package (MSIX), and Windows
starts a program that is not the package's, such as Rscript, outside it, and takes it out of
every job object its parent was in. So a cancel ended the command's Python and answered that the
job was stopped, while R went on writing in the paper's folder; so it did after a crash of the
app. Seen on 2026-12-24 with a real R script. Basile chose the same day to have it put right in
the engine: each program that can run long is started by `process_tree.start`, in a job object
of its own that ends all that is in it when its last handle is closed. The program is made
suspended, put in the job and only then let run, so that nothing it starts is outside; the
command's process holds the only handle, and no program can inherit it. However that process
ends, a cancel, a limit, a crash or the Task Manager, the program ends with it. This holds for
the scripts `verify` runs, with `--receipt` and `--package` too, for those `vault run` runs, for
latexmk and for `doctor`'s installs, at the terminal as in the app. Where the command ends by itself, what a program that has ended left
running is left alone, as before: an update may finish once the program it replaces has ended.
The page opened in the browser and the daily update are not started so, since they are to
outlive the command. **Rejected: starting everything inside the package**, which Windows allows
(`PROCESS_CREATION_DESKTOP_APP_BREAKAWAY_DISABLE_PROCESS_TREE`): what R writes under `AppData`
would then be the package's own, so an R package the person installed from the app would not be
seen by RStudio, and would go when the app is removed. **Rejected: letting a program leave the
job where it asks to.** An MSYS program, as the shell of Rtools is, asks for every program it
starts wherever the job allows it, so what R compiles a package with would have left the job
(tried with Git's shell on 2026-12-24).

**The folder looked for in a thread.** Windows took 43 seconds to say that a computer that is off
has no such folder (measured on 2026-12-26), and `serve` answered nothing meanwhile, a cancel
included, since it looked on the loop that answers. It looks in a thread now, one for each name
being looked for, so that two runs that name one folder keep their order. A thread of its own
and not an executor's, which Python waits for before it ends. **Rejected: refusing a folder on
another computer by its name**, as `paths` in `paper.yaml` is (#1275): the person chose this
folder, and a paper on a laboratory's shared drive is an ordinary one.

**A limit.** No program the tool starts runs without one. A job is stopped after six hours,
unless the request gives its own `limit`, of up to seven days, the most `verify --timeout`
takes. A job stopped at its limit is answered with an error that says so.

**The steps on standard error.** A command run as a job has `MANUSCRIPT_GUARD_JOB` set, and
writes each step on standard error as a line of its own: the ASCII record separator, then the
step in JSON. `serve` takes those lines out of what it passes on. **Rejected: a pipe of its own
for the steps**, which on Windows means handing the child a handle by its number.

**No daily update.** At a terminal the first command of the day starts the daily update, which
installs and updates programs with no yes (Basile, 2026-12-12). The app asks before it installs
anything, and the engine in it arrives with the app's own release (Basile, 2026-12-17), so
neither `serve` nor a command it runs starts one (`daily.NOT_FROM`, `streams.in_a_job`). Until
2026-12-20 `serve` did, as it started.

**The environment.** `serve`'s own, as a terminal's would be, with `MANUSCRIPT_GUARD_JOB` added.
The command takes that variable out of its environment before it starts anything
(`streams.utf8_when_piped`, the first thing it does), then writes UTF-8 to its pipes whatever
`PYTHONIOENCODING` or `PYTHONUTF8` say, since `serve` reads what it prints as UTF-8, and says its
steps. So the programs the command starts, an analysis `verify` runs among them, see the
environment `serve` was started in, as at the terminal (on Windows, its PATH has since E3 the
folders of programs installed after that: DESIGN.md, "The app's yes to an install is tied to the
plan the person saw"). **Rejected: `PYTHONIOENCODING=utf-8` in
the job's environment** (round 3 of #1192): every program the command starts inherited it, and
an analysis that printed a character its own encoding lacked passed `verify` through `serve` and
failed it at the terminal. What the command's Python prints before then (a message of Python's
own while it loads the tool), and what a program it starts writes straight into its output, are
in their own encoding, as into a pipe at the terminal; `serve` reads a byte it cannot take as
UTF-8 as the replacement character. The job's Python is given `-P` from 3.11, so that `-m` does
not put the project's folder first on the module path, which the `manuscript-guard` script does
not do. It is an option of that Python's, not `PYTHONSAFEPATH` in the environment, which every
program the command starts would inherit: a script `verify` runs would no longer find the module
beside it (round 1 of #1192).

## The request

`run` takes `{"command", "values", "folder", "limit"}`. `values` are checked against the
command's arguments as the capabilities document gives them, and the command line is written
from them by `serve.arguments.command_line`, as a front end would write it. The answer is
`{"exit", "line", "json"}`. `job/output` notifications carry `{"id", "stream", "text"}` and
`job/step` notifications `{"id", "step", "done", "total"}`; where a tool an agent runs is waited
for, `job/waiting` comes first and `job/begun` once the command has started. The errors are -32602 for a request
that cannot be run, -32001 for a folder where a job runs, -32002 for a job stopped at its limit,
and -32800 for one cancelled, sent once the command and what it started have ended.
[serve.md](../serve.md) says it for a front end's author, with the cases where that answer comes
sooner.

## What verifies it

`tests/test_serve_jobs.py` starts `serve` as a process and speaks to it as the app will.

- The example project, checked, checked with `--json`, explained, built and asked what is next,
  each through `serve` in one copy and at the terminal in another: the same command line, exit
  status and output, the folder's name aside, and the same files built.
- An audit's steps come in order, with the count of references looked up, and none is in what
  the job or the terminal printed.
- A cancel, a limit and `exit` each stop `verify` with the program its script started. Stopping
  the command alone left that program running on Windows, and stopping its process group alone
  did on Linux: the three tests failed each time.
- A process that runs a script through `verify`, `vault run`, the LaTeX build or an install is
  ended by force, and the script and the program it started end; both went on before, but under
  the LaTeX build (`tests/test_process_tree.py`, which needs no package). What a program left
  running is left where the process ends by itself, and a browser and the daily update outlive
  it. No program is left suspended, or run twice, where the job cannot be made, the program
  cannot be put in it or let run, or Ctrl+C comes as it is started.
- A second job in a folder is refused with the first named, however the folder is written; a
  job in another folder runs beside it.
- One job from `mcp` and one from `serve` in a folder run one after the other, whichever came
  first; the person's goes before three tools that waited longer; and a program that is killed
  frees the paper (`tests/test_hold.py`).
- A request that cannot be run is refused with what is wrong with it.

## Limits, for Known gaps with the code

- A `serve` that is killed, not ended by `exit` or the end of its input, leaves its jobs running.
- The folder rule knows the folder a job runs in, not the paths its values name. It does not know
  a command typed at a terminal, another account or another computer that shares the folder, or
  the job that a killed `serve` left running.
- On Windows, a program the command starts before it is put in its job object is not stopped
  with it; it is put there as soon as it has started, before it has imported the tool.
- On Windows, what a program has a Windows service do for it is not stopped with it, and inside
  the app's package neither is a program that ends by itself, such as pandoc.
- Elsewhere, a program started between the moment `ps` lists the processes and the stop, or
  whose parent ended before the cancel, is not stopped with the job.
- Only `audit` and `compare` say steps.
