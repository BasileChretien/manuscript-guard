"""`manuscript-guard doctor`: its arguments, and what it does with them.

`cli.build_parser` calls `add_doctor` beside the setup commands, and the command's function
is taken from `cli` by name when it runs, as theirs are (`cli_setup`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cmd_doctor(args: argparse.Namespace) -> int:
    """Each program outside Python, found or not, what it unlocks, and how to get what the
    project needs. Exit 0 where nothing it needs is missing, 1 where something is; with
    `--install`, what `install.install` returns."""
    from manuscript_guard import doctor
    from manuscript_guard.doctor import choosing, say, versions
    from manuscript_guard.doctor import install as installing
    from manuscript_guard.doctor.conda import conda_forge_latest
    from manuscript_guard.doctor.planning import conda_forge_helps
    from manuscript_guard.doctor.probe import _r
    from manuscript_guard.streams import in_a_job

    job, only = in_a_job(), tuple(dict.fromkeys(args.only))
    refused = _refused(args, job)
    if refused:
        print(f"manuscript-guard doctor: {refused}", file=sys.stderr)
        return 2
    machine = doctor.here()
    project = doctor.read_project(args.path)
    seen = doctor.in_project(doctor.look(machine), project)
    latest = versions.check(machine, seen, renv=project.renv)
    # conda-forge is asked whether it has manuscript-guard only where its package would bring
    # what is missing: before it has, pixi's line would fail (Basile, 2026-12-17). Not where the
    # person picked what they want, nor for the app, which has its own copy.
    forge = (not only and not job and conda_forge_helps(seen, project)
             and conda_forge_latest(machine) is not None)  # fmt: skip
    can = choosing.offered(latest, job)
    planned = doctor.plan(seen, project, machine.system, machine.which, can,
                          conda_forge=forge, only=only)  # fmt: skip
    stands = choosing.fingerprint(planned)
    if args.agreed is not None and args.agreed != stands:
        print("manuscript-guard doctor: what it would do here is not what was agreed to, so "
              "nothing was installed; ask it again with --json, and show the person that plan",
              file=sys.stderr)  # fmt: skip
        return 2
    from manuscript_guard.doctor.daily import notice

    daily = notice()
    if args.json:
        picks = choosing.choices(seen, project, machine, can, choosing.keys(job))
        print(say.as_json(seen, project, planned, latest, daily, picks, stands))
        return 1 if say.lacking(seen, project) else 0
    print(say.text(seen, project, planned, latest))
    if daily:
        print(f"\n{daily}")
    if not args.install:
        return 1 if say.lacking(seen, project) else 0

    def find_rscript() -> str | None:
        return _r(doctor.here(), quick=True)[0].path

    def recheck() -> dict:
        again = doctor.here()
        return versions.check(again, doctor.in_project(doctor.look(again), project),
                              renv=project.renv)  # fmt: skip

    return installing.install(planned, home=machine.home, find_rscript=find_rscript,
                              recheck=recheck, agreed=args.agreed is not None)


def _refused(args: argparse.Namespace, job: bool) -> str | None:
    """Why these arguments do not go together, or not here; None where they do. `job`: the
    command is one `serve` runs, where nobody can type a yes."""
    from manuscript_guard.doctor import choosing

    if args.install and args.json:
        return ("--install asks at a terminal, and --json is for reading; give one of them")
    if args.agreed is not None and not args.install:
        return "--agreed goes with --install"
    if args.agreed is not None and not job:
        return ("--agreed is for an app that runs this through `serve` and has asked the person "
                "itself; at a terminal, --install asks you to type yes")  # fmt: skip
    if args.install and job and args.agreed is None:
        return ("nobody can type a yes here: show the person the plan `--json` gives and, on "
                "their yes, give its fingerprint to --agreed")  # fmt: skip
    known = choosing.keys(job)
    strange = [key for key in args.only if key not in known]
    if strange:
        return f"--only does not take {', '.join(strange)} here; it takes: {', '.join(known)}"
    return None


def add_doctor(sub: argparse._SubParsersAction) -> None:
    from manuscript_guard import cli

    doctor = sub.add_parser(
        "doctor",
        help="say which programs outside Python this machine has (pandoc, Zotero and Better "
        "BibTeX, poppler, R, LaTeX...), what each unlocks, the one command that installs "
        "what the project lacks, and which have a newer version",
        description="Looks for each program and extension manuscript-guard can use, says "
        "what each unlocks and what happens without it, and which the project at PATH needs "
        "(outside a project, which a project may need). Then it gives one command for this "
        "system's package manager (winget, Homebrew or apt) that installs every missing "
        "piece it can, and a link and a sentence for each step only you can take: the Zotero "
        "Connector from your browser's store, Better BibTeX from Zotero's Plugins window. "
        "It says which programs have a newer version, manuscript-guard and its plugin among "
        "them, as each one's package manager sees it, and the commands that update them, a "
        "line each. "
        "With --install it shows what it will do, asks you to type yes at the terminal, then "
        "does it, and fetches Better BibTeX's file for you to drop on that window. It "
        "installs and updates nothing without that yes, and with no terminal to ask at it "
        "refuses (docs/install.md).",
    )
    doctor.add_argument("path", nargs="?", type=Path, default=Path.cwd(),
                        help="the project, or any folder (default: the one you are in)")
    doctor.add_argument("--install", action="store_true",
                        help="after a yes typed at the terminal, run the command it gives "
                        "and the updates, install R's packages and fetch Better BibTeX's "
                        "file")  # fmt: skip
    doctor.add_argument("--only", action="append", default=[], metavar="KEY",
                        help="only this one, needed here or not: pandoc, poppler, r, ... (each "
                        "key is in --json's `choices`); give it once for each")  # fmt: skip
    doctor.add_argument("--agreed", metavar="FINGERPRINT", default=None,
                        help="for an app that runs --install through `serve`: the fingerprint "
                        "--json gave the plan its person has said yes to, in place of the yes "
                        "typed at a terminal, where it is refused")  # fmt: skip
    doctor.add_argument("--json", action="store_true",
                        help="as JSON (schema manuscript-guard/doctor/1)")
    doctor.set_defaults(func=cli.cmd_doctor)
