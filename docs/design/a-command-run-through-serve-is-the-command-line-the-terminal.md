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
`job/step` notifications `{"id", "step", "done", "total"}`. The errors are -32602 for a request
that cannot be run, -32001 for a folder where a job runs, -32002 for a job stopped at its limit,
and -32800 for one cancelled, sent once the command and what it started have ended.
[serve.md](../serve.md) says it for a front end's author.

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
- A second job in a folder is refused with the first named, however the folder is written; a
  job in another folder runs beside it.
- A request that cannot be run is refused with what is wrong with it.

## Limits, for Known gaps with the code

- A `serve` that is killed, not ended by `exit` or the end of its input, leaves its jobs running.
- The folder rule knows the folder a job runs in, not the paths its values name.
- On Windows, a program the command starts before it is put in its job object is not stopped
  with it; it is put there as soon as it has started, before it has imported the tool.
- Elsewhere, a program started between the moment `ps` lists the processes and the stop, or
  whose parent ended before the cancel, is not stopped with the job.
- Only `audit` and `compare` say steps.
