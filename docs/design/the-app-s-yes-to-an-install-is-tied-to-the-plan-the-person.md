# The app's yes to an install is tied to the plan the person saw

Part of stage E3 of the desktop app (DESIGN.md, "The desktop app follows the engine, which says
what it can do"): a `doctor` that asks before it installs. The app asks before it installs
anything (Basile, 2026-12-17). At a terminal `doctor --install` already asks: it shows what it
will run and waits for a typed yes. A command `serve` runs has nobody at its prompt, so there it
refused, and the app had no way to pass on a person's yes.

## Basile's answers of 2026-12-20

**The yes is tied to the plan.** `doctor --json` gives the plan a fingerprint, 16 hexadecimal
digits that stand for every command it would run and everything it would fetch. On the person's
yes the app gives it back, `doctor --install --agreed FINGERPRINT`. doctor makes the plan anew
and compares: where the two differ, nothing is installed, and the app shows the new plan and
asks again. `--agreed` is taken only in a command `serve` runs. At a terminal it is refused, and
the yes is typed as before. **Rejected: a plain `--yes`**, which would stand for a plan nobody
need have seen, and would do the same in any script.

**The person picks piece by piece.** Each program and each update can be ticked or left out, and
the yes covers just what was ticked. `--only KEY`, given once for each, narrows the plan to what
it names, at a terminal as in the app: `doctor --install --only pandoc`. **Rejected: one yes for
the whole plan**, under which a person who wants pandoc and not an update of R has to take both
or neither.

## What the build chose

**What can be picked is listed.** `doctor --json` gives `plan.choices`: each piece, the plugin
and manuscript-guard itself that `--install` can install or update on this machine, with what it
would do for that one alone and whether the plan has it when nothing is picked (`in_plan`, the
ticks to start from). A piece named by `--only` is planned whether the project needs it or not,
since the person asked for it, so an optional one can be added this way.

**The app asks doctor again for what was ticked.** The commands for several pieces are not each
piece's one after another: winget is given every missing package in one command. So after the
ticks the app runs `doctor --json --only ...`, shows that plan's commands, and takes the yes to
it. **Rejected: a fingerprint for each choice**, put together by the app, which would then have
to know how doctor groups them.

**The engine is not offered in the app.** The app brings its own engine, which its signed
releases update (Basile, 2026-12-17). In a command `serve` runs, manuscript-guard itself is in
neither the plan nor the choices, and `--only` refuses it. The plugin is offered: it belongs to
the person's Claude Code and not to the app.

**A job sees a program installed since `serve` started.** On Windows an installer adds its folder
to the PATH of programs started after it, and `serve` was started before. So a job's PATH is
`serve`'s, then the folders the registry's PATH has and `serve`'s lacks, as the daily update
already reads it (`doctor.daily.path_now`). What was found before is found where it was, since
the new folders come last. Elsewhere PATH is the shell's to set, and a package manager puts a
program in a folder already on it.

## What verifies it

`tests/test_doctor_agreed.py`, on a machine of the test's own where no package manager runs: a
yes installs the commands the person was shown; a yes to one plan is refused for another; a
fingerprint is refused at a terminal; an install with no yes is refused in a job; the engine is
never offered to the app; each choice's actions are those of the plan `--only` makes of it.
`tests/test_serve_jobs.py` holds the job's PATH.

## Limits, for Known gaps with the code

- A program that sets the variable `serve` sets can give the yes, as one that types at a
  terminal already can.
- The fingerprint stands for the commands, not for the versions a package manager then fetches.
- On Linux, `sudo` has no terminal to ask for a password at in a job, so apt's commands fail
  there unless `sudo` asks for none.
