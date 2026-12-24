# A key goes to one job, and into no environment

The desktop app keeps a person's key for a model provider in the store their system has for it, and
the engine read keys from the environment alone. `serve`'s environment is every job's, and a
job's is that of every program it starts, so a key given to `serve` reached the analysis
`verify` runs, which is anybody's code (the app's design of release 0.1, "What 0.1 needs from the
engine").

`run` takes `keys`, for that job alone. [serve.md](../serve.md) says it for a front end's author.

## The way it goes

**Over the job's standard input**, which `serve` then closes. The job reads it before anything else
(`streams.utf8_when_piped`) and holds it in `job_keys`, where `panel.providers` looks before the
environment. A program the job starts inherits nothing of it.

The key waits there while the job's Python starts. On Linux any program of the same person can open
a waiting pipe, at `/proc/<pid>/fd/0`, and read it first, so outside Windows that input is a socket,
which cannot be opened there. `serve`'s own input is whatever the front end made it. `serve` closes
its folder in `/proc` to other programs as it starts, and so does a job that is given a key
(`job_keys.close_to_others`), but a pipe can be opened at its other end too, in the front end's
folder. So serve.md asks a front end on Linux for a socket. The reviews of the pull request read a
key in each of these three ways before this. The desktop app's first release is for Windows, where
a process's pipes have no names another program can open.

**From Python 3.11 on.** `-m` puts the paper's folder first on the module path, and the `-P` that
stops it is 3.11's. On 3.10 a `json.py` in the folder would run in the process that holds the key, so
`run` refuses `keys` there, as `mcp` refuses to start.

- **Rejected: the job's own environment**, taken out of it as the job starts, as
  `MANUSCRIPT_GUARD_JOB` is. The variable is gone for what the job starts, but a system keeps the
  environment a process began with, and lets another program of the same person read it: on Linux in
  `/proc`, on Windows in the process's memory. An analysis that `verify` runs in one project could
  read the key of a panel that runs in another.
- **Rejected: a file** named to the job. It is a key on a disk, and one more thing to remove when a
  job is killed.
- **Rejected: an argument.** Every program can list command lines.

**Only for a run that uses one.** An effect of the capabilities document says `keys` where it is
done under a key of the person's, and `run` refuses `keys` for any other: `review --run` takes them,
its `--dry-run` and `verify` do not. So a front end that gives too much is told, and an analysis
cannot be given one by a mistake.

**To one address.** Each key comes with the address it is for, the provider's `base_url`, and the
job reads it for a provider at that address alone. A variable's name is not enough: Moonshot's two
services share one, and a co-author's `paper.yaml` can put a provider of its own, at any address,
under the variable of another it adds. The first version took a key by its variable, and the desktop
app's security review sent one key to two addresses with either paper. A front end cannot hold a key
to its address alone: it hands the key on, and the engine reads `paper.yaml` when the job runs.

## What it is kept out of

- **The log.** pygls writes the parameters of a request it refuses, and the whole of a message of
  another version. `keys` is wrapped as the message is read (`job_keys.Withheld`), in an object that
  prints as `<withheld>` and that JSON cannot write.
- **An error.** What is wrong with a key is said by its variable's name. A name that is no
  variable's is not repeated either: it may be the key.
- **What the job prints**, an error's own words among them. `serve` takes the key out of each line
  it passes on, whatever printed it, and out of the parts of a line too long to pass on whole.
- **The record of a crash**, by `diagnostics.scrub`, as it does for a key in the environment.
- **The files the panel writes**, which it always held to that ("A panel read by several
  providers").

## What verifies it

`tests/test_serve_keys.py` runs a panel through `serve` against a server on the same computer, that
quotes the key back in a reply, in an error and in a reply's id; has the tool fail with the key in
the error's message; and sends requests that are refused. Then it looks for any twelve characters
of the key in the command line and the environment of every program started, the log, the errors,
the frames, the crash's record and every file. A second test makes each of those leaks on purpose,
and expects each to be found. A third runs an analysis beside the panel that writes down every
environment it can read. A fourth gives the key for one address to a paper that puts another
provider under its variable, and nothing is sent. On Linux, another program tries to open the standard input of a job that
has not read its key yet, and both ends of `serve`'s, and reads a key from a plain pipe the same way.

## Limits

`serve` holds the key in its memory while the job runs, and the job until it ends. A program of the
same person that may read another's memory, or take a copy of its open files, can find it there, as
in any program that uses a key (Known gaps).
